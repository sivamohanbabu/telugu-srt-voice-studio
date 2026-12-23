"""FastAPI server for SwaraSRT — Low-Latency Telugu SRT to Voice Studio."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
import zipfile
from pathlib import Path
from typing import Dict, List, Literal, Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .audio_merger import (
    build_timeline_mp3,
    concat_mp3_fast,
    estimate_mp3_duration_ms,
    get_ffmpeg_exe,
)
from .srt_parser import (
    Cue,
    TextChunk,
    build_continuous_chunks,
    clean_subtitle_text,
    parse_srt,
    parse_srt_summary,
    serialize_srt,
    summarize_cues,
)
from .tts_engine import TELUGU_VOICES, TTSEngine, VOICE_IDS

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
SAMPLES_DIR = BASE_DIR / "samples"
CACHE_DIR = BASE_DIR / ".cache" / "tts"
OUTPUT_DIR = BASE_DIR / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(
    title="SwaraSRT — Telugu SRT to Voice Studio",
    description="Ultra-low-latency, concurrent Telugu SRT-to-Speech generator with Male & Female neural voices.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

engine = TTSEngine(cache_dir=CACHE_DIR)


# ---------- In-memory job registry (MVP) ----------

class JobState:
    def __init__(self, job_id: str, total_chunks: int, voice: str, mode: str, title: str) -> None:
        self.job_id = job_id
        self.title = title
        self.voice = voice
        self.mode = mode
        self.status: Literal["queued", "running", "merging", "done", "error"] = "queued"
        self.total_chunks = total_chunks
        self.completed_chunks = 0
        self.cache_hits = 0
        self.total_bytes = 0
        self.started_at = time.perf_counter()
        self.first_audio_ms: Optional[float] = None
        self.finished_ms: Optional[float] = None
        self.output_files: Dict[str, Path] = {}  # voice_id -> merged mp3 path
        self.chunk_files: Dict[int, Path] = {}
        self.chunk_timings: List[dict] = []
        self.error: Optional[str] = None
        self.subscribers: List[asyncio.Queue] = []

    def snapshot(self) -> dict:
        elapsed_ms = (
            self.finished_ms
            if self.finished_ms is not None
            else (time.perf_counter() - self.started_at) * 1000.0
        )
        pct = (
            round((self.completed_chunks / self.total_chunks) * 100, 1)
            if self.total_chunks > 0
            else 0.0
        )
        hit_rate = (
            round((self.cache_hits / self.completed_chunks) * 100, 1)
            if self.completed_chunks > 0
            else 0.0
        )
        primary_path = next(iter(self.output_files.values()), None)
        audio_duration_ms = (
            estimate_mp3_duration_ms(primary_path)
            if primary_path and primary_path.exists()
            else 0
        )
        return {
            "job_id": self.job_id,
            "title": self.title,
            "voice": self.voice,
            "mode": self.mode,
            "status": self.status,
            "total_chunks": self.total_chunks,
            "completed_chunks": self.completed_chunks,
            "progress_pct": pct,
            "cache_hits": self.cache_hits,
            "cache_hit_pct": hit_rate,
            "total_bytes": self.total_bytes,
            "elapsed_ms": round(elapsed_ms, 1),
            "first_audio_ms": round(self.first_audio_ms, 1) if self.first_audio_ms else None,
            "audio_duration_ms": audio_duration_ms,
            "first_chunk_ready": 0 in self.chunk_files,
            "ready_chunk_indices": sorted(self.chunk_files.keys()),
            "output_voices": list(self.output_files.keys()),
            "error": self.error,
        }

    def publish(self, event: str, payload: dict) -> None:
        msg = f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        dead: List[asyncio.Queue] = []
        for q in self.subscribers:
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            if q in self.subscribers:
                self.subscribers.remove(q)


JOBS: Dict[str, JobState] = {}


# ---------- Request Models ----------

class CuePayload(BaseModel):
    index: int
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    text: str
    voice: Optional[str] = None


class ParseTextRequest(BaseModel):
    content: str
    normalize_zwnj: bool = True


class SynthesizeRequest(BaseModel):
    title: str = "telugu_audio"
    cues: List[CuePayload]
    voice: str = "te-IN-ShrutiNeural"
    mode: Literal["continuous", "timeline"] = "continuous"
    dual_voice: bool = False
    rate_percent: int = Field(default=0, ge=-50, le=80)
    pitch_hz: int = Field(default=0, ge=-40, le=40)
    volume_percent: int = Field(default=0, ge=-40, le=40)
    concurrency: int = Field(default=6, ge=1, le=10)
    max_chars_per_chunk: int = Field(default=850, ge=250, le=2000)
    normalize_zwnj: bool = True
    auto_fit_tempo: bool = True


class StreamCueRequest(BaseModel):
    text: str
    voice: str = "te-IN-ShrutiNeural"
    rate_percent: int = Field(default=0, ge=-50, le=80)
    pitch_hz: int = Field(default=0, ge=-40, le=40)
    volume_percent: int = Field(default=0, ge=-40, le=40)
    normalize_zwnj: bool = True


class ExportSrtRequest(BaseModel):
    cues: List[CuePayload]


# ---------- Helpers ----------

def _safe_filename(name: str) -> str:
    stem = Path(name).stem
    keep = "".join(ch if (ch.isalnum() or ch in ("-", "_")) else "_" for ch in stem)
    keep = keep.strip("_") or "telugu_audio"
    return keep[:64]


def _make_chunks(
    cues: List[Cue],
    voice: str,
    mode: str,
    max_chars: int,
) -> List[TextChunk]:
    if mode == "timeline":
        return [
            TextChunk(
                chunk_index=i,
                text=c.text,
                start_ms=c.start_ms,
                end_ms=c.end_ms,
                cue_indices=[c.index],
                voice=c.voice or voice,
            )
            for i, c in enumerate(cues)
        ]
    return build_continuous_chunks(cues, default_voice=voice, max_chars=max_chars)


# ---------- API Routes ----------

@app.get("/api/health")
async def health() -> dict:
    return {
        "status": "ok",
        "ffmpeg_available": get_ffmpeg_exe() is not None,
        "voices": len(TELUGU_VOICES),
        "cache": engine.cache_stats(),
    }


@app.get("/api/voices")
async def list_voices() -> dict:
    return {"voices": TELUGU_VOICES}


@app.post("/api/parse-srt")
async def api_parse_srt(
    file: UploadFile = File(...),
    normalize_zwnj: bool = Query(default=True),
) -> dict:
    raw = await file.read()
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw.decode("utf-16", errors="replace")

    cues, summary = parse_srt_summary(content, normalize_zwnj=normalize_zwnj)
    if not cues:
        raise HTTPException(status_code=400, detail="No valid subtitle cues found in the SRT file.")
    return {
        "filename": file.filename or "uploaded.srt",
        "summary": summary,
        "cues": [c.to_dict() for c in cues],
    }


@app.post("/api/parse-text")
async def api_parse_text(req: ParseTextRequest) -> dict:
    cues, summary = parse_srt_summary(req.content, normalize_zwnj=req.normalize_zwnj)
    if not cues:
        # Fallback: treat plain Telugu text lines as sequential cues (~4s each)
        lines = [
            clean_subtitle_text(ln, normalize_zwnj=req.normalize_zwnj)
            for ln in req.content.splitlines()
            if ln.strip()
        ]
        if not lines:
            raise HTTPException(status_code=400, detail="Please enter valid SRT or Telugu text.")
        cursor = 0
        cues = []
        for idx, line in enumerate(lines, start=1):
            est_ms = max(2500, min(12000, len(line) * 75))
            cues.append(Cue(index=idx, start_ms=cursor, end_ms=cursor + est_ms, text=line))
            cursor += est_ms + 300
        summary = summarize_cues(cues)

    return {
        "filename": "pasted_script.srt",
        "summary": summary,
        "cues": [c.to_dict() for c in cues],
    }


@app.get("/api/demo-srt")
async def api_demo_srt(normalize_zwnj: bool = Query(default=True)) -> dict:
    demo_path = SAMPLES_DIR / "What_is_Linux_GI_Ventures_te.srt"
    if not demo_path.exists():
        raise HTTPException(status_code=404, detail="Demo SRT file not found.")
    content = demo_path.read_text(encoding="utf-8-sig")
    cues, summary = parse_srt_summary(content, normalize_zwnj=normalize_zwnj)
    return {
        "filename": demo_path.name,
        "summary": summary,
        "cues": [c.to_dict() for c in cues],
    }


@app.post("/api/export-srt")
async def api_export_srt(req: ExportSrtRequest) -> Response:
    cues = [
        Cue(index=c.index, start_ms=c.start_ms, end_ms=c.end_ms, text=c.text, voice=c.voice)
        for c in req.cues
    ]
    srt_text = serialize_srt(cues)
    return Response(
        content=srt_text.encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="cleaned_telugu.srt"'},
    )


@app.get("/api/preview")
async def preview_voice(
    voice: str = Query(default="te-IN-ShrutiNeural"),
    rate_percent: int = Query(default=0, ge=-50, le=80),
    pitch_hz: int = Query(default=0, ge=-40, le=40),
    volume_percent: int = Query(default=0, ge=-40, le=40),
) -> StreamingResponse:
    """Instant voice audition sample (streams directly & caches)."""
    voice_meta = next((v for v in TELUGU_VOICES if v["id"] == voice), TELUGU_VOICES[0])
    return StreamingResponse(
        engine.stream_audio_bytes(
            voice_meta["sample_text"],
            voice_meta["id"],
            rate_percent=rate_percent,
            pitch_hz=pitch_hz,
            volume_percent=volume_percent,
        ),
        media_type="audio/mpeg",
        headers={"Cache-Control": "no-store", "X-Voice-Id": voice_meta["id"]},
    )


@app.post("/api/stream-cue")
async def stream_cue(req: StreamCueRequest) -> StreamingResponse:
    """Ultra-low-latency streaming audio for a single cue or custom Telugu snippet."""
    cleaned = clean_subtitle_text(req.text, normalize_zwnj=req.normalize_zwnj)
    if not cleaned:
        raise HTTPException(status_code=400, detail="Text is empty.")
    voice = req.voice if req.voice in VOICE_IDS else TELUGU_VOICES[0]["id"]
    return StreamingResponse(
        engine.stream_audio_bytes(
            cleaned,
            voice,
            rate_percent=req.rate_percent,
            pitch_hz=req.pitch_hz,
            volume_percent=req.volume_percent,
        ),
        media_type="audio/mpeg",
        headers={"Cache-Control": "no-store", "X-Voice-Id": voice},
    )


@app.post("/api/jobs")
async def create_job(req: SynthesizeRequest) -> dict:
    """Start an asynchronous concurrent TTS synthesis job and return job metadata."""
    cues: List[Cue] = []
    for c in req.cues:
        cleaned = clean_subtitle_text(c.text, normalize_zwnj=req.normalize_zwnj)
        if not cleaned:
            continue
        voice_override = c.voice if (c.voice and c.voice in VOICE_IDS) else None
        cues.append(
            Cue(
                index=c.index,
                start_ms=c.start_ms,
                end_ms=max(c.start_ms, c.end_ms),
                text=cleaned,
                voice=voice_override,
            )
        )

    if not cues:
        raise HTTPException(status_code=400, detail="No non-empty cues to synthesize.")

    primary_voice = req.voice if req.voice in VOICE_IDS else TELUGU_VOICES[0]["id"]
    target_voices = [v["id"] for v in TELUGU_VOICES] if req.dual_voice else [primary_voice]

    # Build chunk plans per target voice
    plans: Dict[str, List[TextChunk]] = {}
    total_chunks = 0
    for vid in target_voices:
        plan_cues = (
            [Cue(c.index, c.start_ms, c.end_ms, c.text, vid) for c in cues]
            if req.dual_voice
            else cues
        )
        chunks = _make_chunks(plan_cues, vid, req.mode, req.max_chars_per_chunk)
        plans[vid] = chunks
        total_chunks += len(chunks)

    job_id = uuid.uuid4().hex[:12]
    safe_title = _safe_filename(req.title)
    job = JobState(
        job_id=job_id,
        total_chunks=total_chunks,
        voice=primary_voice,
        mode=req.mode,
        title=safe_title,
    )
    JOBS[job_id] = job

    async def runner() -> None:
        job.status = "running"
        job.publish("progress", job.snapshot())
        try:
            for vid in target_voices:
                chunks = plans[vid]
                # Store voice results in order
                def on_done(res, _done_count, _total_count, _vid=vid) -> None:
                    job.completed_chunks += 1
                    if res.cache_hit:
                        job.cache_hits += 1
                    job.total_bytes += res.size_bytes
                    if job.first_audio_ms is None:
                        job.first_audio_ms = (time.perf_counter() - job.started_at) * 1000.0
                    # Expose chunk audio immediately for primary voice
                    if _vid == primary_voice:
                        job.chunk_files[res.chunk_index] = res.path
                    job.chunk_timings.append(
                        {
                            "voice": _vid,
                            "chunk_index": res.chunk_index,
                            "cache_hit": res.cache_hit,
                            "latency_ms": round(res.latency_ms, 1),
                            "size_bytes": res.size_bytes,
                        }
                    )
                    job.publish(
                        "progress",
                        {
                            **job.snapshot(),
                            "last_chunk": {
                                "voice": _vid,
                                "chunk_index": res.chunk_index,
                                "cache_hit": res.cache_hit,
                                "latency_ms": round(res.latency_ms, 1),
                            },
                        },
                    )

                results = await engine.synthesize_chunks_parallel(
                    chunks,
                    vid,
                    concurrency=req.concurrency,
                    rate_percent=req.rate_percent,
                    pitch_hz=req.pitch_hz,
                    volume_percent=req.volume_percent,
                    on_chunk_done=on_done,
                )
                results.sort(key=lambda r: r.chunk_index)

                job.status = "merging"
                job.publish("progress", job.snapshot())

                voice_tag = "female" if "Shruti" in vid else "male"
                out_path = OUTPUT_DIR / f"{job_id}_{safe_title}_{voice_tag}.mp3"

                if req.mode == "timeline":
                    segs = [(r.start_ms, r.end_ms, r.path) for r in results]
                    await build_timeline_mp3(
                        segs,
                        out_path,
                        auto_fit_tempo=req.auto_fit_tempo,
                    )
                else:
                    await asyncio.to_thread(
                        concat_mp3_fast,
                        [r.path for r in results],
                        out_path,
                    )
                job.output_files[vid] = out_path
                job.status = "running"

            job.finished_ms = (time.perf_counter() - job.started_at) * 1000.0
            job.status = "done"
            job.publish("done", job.snapshot())
        except Exception as exc:
            job.error = str(exc)
            job.finished_ms = (time.perf_counter() - job.started_at) * 1000.0
            job.status = "error"
            job.publish("error", job.snapshot())

    asyncio.create_task(runner())

    return {
        "job_id": job_id,
        "status": job.status,
        "total_chunks": total_chunks,
        "target_voices": target_voices,
        "mode": req.mode,
    }


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str) -> dict:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job.snapshot()


@app.get("/api/jobs/{job_id}/events")
async def stream_job_events(job_id: str) -> StreamingResponse:
    """Server-Sent Events stream pushing real-time chunk progress & latency metrics."""
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    queue: asyncio.Queue = asyncio.Queue(maxsize=256)
    job.subscribers.append(queue)

    async def event_gen():
        # Push current snapshot immediately
        snap = job.snapshot()
        init_event = "done" if snap["status"] == "done" else ("error" if snap["status"] == "error" else "progress")
        yield f"event: {init_event}\ndata: {json.dumps(snap, ensure_ascii=False)}\n\n"
        if snap["status"] in ("done", "error"):
            return
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield msg
                    if msg.startswith("event: done") or msg.startswith("event: error"):
                        break
                except asyncio.TimeoutError:
                    # Keep-alive heartbeat
                    yield ": ping\n\n"
        finally:
            if queue in job.subscribers:
                job.subscribers.remove(queue)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/jobs/{job_id}/chunk/{chunk_index}")
async def get_job_chunk(job_id: str, chunk_index: int) -> FileResponse:
    """Serve an individual synthesized chunk immediately while the rest of the job runs."""
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    path = job.chunk_files.get(chunk_index)
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail="Chunk not ready yet.")
    return FileResponse(path, media_type="audio/mpeg", filename=f"chunk_{chunk_index}.mp3")


@app.get("/api/jobs/{job_id}/audio")
async def get_job_audio(
    job_id: str,
    voice: Optional[str] = Query(default=None),
    download: bool = Query(default=False),
) -> FileResponse:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job.status != "done":
        raise HTTPException(status_code=409, detail="Audio is still being generated.")

    vid = voice if (voice and voice in job.output_files) else job.voice
    path = job.output_files.get(vid) or next(iter(job.output_files.values()), None)
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail="Output audio file not found.")

    voice_tag = "female" if "Shruti" in vid else "male"
    dl_name = f"{job.title}_{voice_tag}.mp3"
    headers = {}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{dl_name}"'
    return FileResponse(path, media_type="audio/mpeg", filename=dl_name, headers=headers)


@app.get("/api/jobs/{job_id}/bundle")
async def download_job_bundle(job_id: str) -> FileResponse:
    """Download both Male & Female MP3 tracks packaged in a ZIP archive."""
    job = JOBS.get(job_id)
    if not job or job.status != "done":
        raise HTTPException(status_code=404, detail="Completed job not found.")

    zip_path = OUTPUT_DIR / f"{job_id}_{job.title}_voices.zip"
    if not zip_path.exists():
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
            for vid, p in job.output_files.items():
                if p.exists():
                    tag = "female_Shruti" if "Shruti" in vid else "male_Mohan"
                    zf.write(p, arcname=f"{job.title}_{tag}.mp3")
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"{job.title}_male_and_female.zip",
    )


@app.delete("/api/cache")
async def clear_cache() -> JSONResponse:
    removed = engine.clear_cache()
    return JSONResponse({"removed_files": removed, "cache": engine.cache_stats()})


# Serve static frontend
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
