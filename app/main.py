"""FastAPI server for SwaraSRT — Low-Latency Telugu SRT & Video Sync Voice Studio."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
import zipfile
from pathlib import Path
from typing import Dict, List, Literal, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .audio_merger import (
    build_timeline_mp3,
    concat_mp3_fast,
    embed_audio_into_video,
    estimate_mp3_duration_ms,
    fit_mp3_to_duration,
    get_exact_duration_ms,
    get_ffmpeg_exe,
    mux_video_with_audio,
    probe_media_info,
)
from .srt_parser import (
    Cue,
    TextChunk,
    build_continuous_chunks,
    clean_subtitle_text,
    format_duration_precise,
    parse_duration_string,
    parse_srt_summary,
    scale_cues_to_duration,
    serialize_srt,
    summarize_cues,
)
from .translator import SRTTranslator
from .tts_engine import (
    INDIAN_LANGUAGES,
    INDIAN_VOICES,
    TELUGU_VOICES,
    TTSEngine,
    VOICE_IDS,
    get_dual_voice_pair,
    get_voice_meta,
)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
SAMPLES_DIR = BASE_DIR / "samples"
CACHE_DIR = BASE_DIR / ".cache" / "tts"
TRANS_CACHE_DIR = BASE_DIR / ".cache" / "translations"
OUTPUT_DIR = BASE_DIR / "outputs"
UPLOAD_DIR = BASE_DIR / ".cache" / "videos"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
ALLOWED_AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus"}
EMBEDDED_VIDEOS: Dict[str, tuple[Path, str]] = {}

app = FastAPI(
    title="SwaraSRT — Telugu SRT to Voice Studio",
    description="Ultra-low-latency, concurrent Telugu SRT-to-Speech generator with exact video/SRT duration sync.",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

engine = TTSEngine(cache_dir=CACHE_DIR)
translator = SRTTranslator(cache_dir=TRANS_CACHE_DIR)
TRANSLATIONS: Dict[str, dict] = {}


# ---------- In-memory registries (MVP) ----------

class VideoAsset:
    def __init__(self, video_id: str, filename: str, path: Path, info: dict, size_bytes: int) -> None:
        self.video_id = video_id
        self.filename = filename
        self.path = path
        self.info = info
        self.size_bytes = size_bytes

    def to_dict(self) -> dict:
        return {
            "video_id": self.video_id,
            "filename": self.filename,
            "duration_ms": self.info.get("duration_ms", 0),
            "duration_formatted": format_duration_precise(self.info.get("duration_ms", 0)),
            "width": self.info.get("width"),
            "height": self.info.get("height"),
            "fps": self.info.get("fps"),
            "has_audio": self.info.get("has_audio", False),
            "size_bytes": self.size_bytes,
            "preview_url": f"/api/videos/{self.video_id}",
        }


VIDEOS: Dict[str, VideoAsset] = {}


class JobState:
    def __init__(self, job_id: str, total_chunks: int, voice: str, mode: str, title: str) -> None:
        self.job_id = job_id
        self.title = title
        self.voice = voice
        self.mode = mode
        self.status: Literal["queued", "running", "merging", "muxing", "done", "error"] = "queued"
        self.total_chunks = total_chunks
        self.completed_chunks = 0
        self.cache_hits = 0
        self.total_bytes = 0
        self.started_at = time.perf_counter()
        self.first_audio_ms: Optional[float] = None
        self.finished_ms: Optional[float] = None
        self.output_files: Dict[str, Path] = {}
        self.muxed_videos: Dict[str, Path] = {}
        self.synced_srt_path: Optional[Path] = None
        self.sync_reports: Dict[str, dict] = {}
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
        primary_report = self.sync_reports.get(self.voice) or next(
            iter(self.sync_reports.values()), None
        )
        primary_path = self.output_files.get(self.voice) or next(
            iter(self.output_files.values()), None
        )
        if primary_report and primary_report.get("output_duration_ms"):
            audio_duration_ms = primary_report["output_duration_ms"]
        else:
            audio_duration_ms = (
                estimate_mp3_duration_ms(primary_path)
                if primary_path and primary_path.exists()
                else 0
            )

        compact_report = None
        if primary_report:
            compact_report = {
                k: v for k, v in primary_report.items() if k != "synced_cues"
            }
            compact_report["target_formatted"] = format_duration_precise(
                primary_report.get("target_duration_ms", 0)
            )
            compact_report["output_formatted"] = format_duration_precise(
                primary_report.get("output_duration_ms", 0)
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
            "muxed_voices": list(self.muxed_videos.keys()),
            "has_synced_srt": bool(self.synced_srt_path and self.synced_srt_path.exists()),
            "sync_report": compact_report,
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


class BatchItemState:
    def __init__(self, item_id: str, locale: str, lang_name: str, title: str, voice_ids: List[str], total_chunks: int) -> None:
        self.item_id = item_id
        self.locale = locale
        self.lang_name = lang_name
        self.title = title
        self.voice_ids = voice_ids
        self.total_chunks = total_chunks
        self.completed_chunks = 0
        self.cache_hits = 0
        self.status: Literal["queued", "running", "merging", "muxing", "done", "error"] = "queued"
        self.started_at: Optional[float] = None
        self.finished_ms: Optional[float] = None
        self.output_files: Dict[str, Path] = {}
        self.muxed_videos: Dict[str, Path] = {}
        self.synced_srt_path: Optional[Path] = None
        self.error: Optional[str] = None

    def snapshot(self) -> dict:
        pct = round((self.completed_chunks / self.total_chunks) * 100, 1) if self.total_chunks else 0.0
        elapsed = (
            self.finished_ms
            if self.finished_ms is not None
            else ((time.perf_counter() - self.started_at) * 1000.0 if self.started_at else 0.0)
        )
        return {
            "item_id": self.item_id,
            "locale": self.locale,
            "lang_name": self.lang_name,
            "title": self.title,
            "voice_ids": self.voice_ids,
            "status": self.status,
            "total_chunks": self.total_chunks,
            "completed_chunks": self.completed_chunks,
            "progress_pct": pct,
            "cache_hits": self.cache_hits,
            "elapsed_ms": round(elapsed, 1),
            "output_voices": list(self.output_files.keys()),
            "muxed_voices": list(self.muxed_videos.keys()),
            "has_synced_srt": bool(self.synced_srt_path and self.synced_srt_path.exists()),
            "error": self.error,
        }


class BatchJobState:
    def __init__(self, batch_id: str, items: List[BatchItemState]) -> None:
        self.batch_id = batch_id
        self.items: Dict[str, BatchItemState] = {it.item_id: it for it in items}
        self.order: List[str] = [it.item_id for it in items]
        self.status: Literal["queued", "running", "done", "error"] = "queued"
        self.started_at = time.perf_counter()
        self.finished_ms: Optional[float] = None
        self.subscribers: List[asyncio.Queue] = []

    def snapshot(self) -> dict:
        total_chunks = sum(it.total_chunks for it in self.items.values())
        done_chunks = sum(it.completed_chunks for it in self.items.values())
        cache_hits = sum(it.cache_hits for it in self.items.values())
        pct = round((done_chunks / total_chunks) * 100, 1) if total_chunks else 0.0
        elapsed = (
            self.finished_ms
            if self.finished_ms is not None
            else (time.perf_counter() - self.started_at) * 1000.0
        )
        return {
            "batch_id": self.batch_id,
            "status": self.status,
            "total_items": len(self.order),
            "done_items": sum(1 for it in self.items.values() if it.status == "done"),
            "error_items": sum(1 for it in self.items.values() if it.status == "error"),
            "total_chunks": total_chunks,
            "completed_chunks": done_chunks,
            "progress_pct": pct,
            "cache_hits": cache_hits,
            "elapsed_ms": round(elapsed, 1),
            "items": [self.items[iid].snapshot() for iid in self.order],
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
BATCH_JOBS: Dict[str, BatchJobState] = {}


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


class ScaleSrtRequest(BaseModel):
    cues: List[CuePayload]
    target_duration_ms: Optional[int] = Field(default=None, ge=500)
    target_duration_str: Optional[str] = None
    preserve_lead_in: bool = True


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
    strict_slot: bool = False
    fit_short_cues: bool = False
    max_tempo: float = Field(default=1.32, ge=1.05, le=2.5)
    video_id: Optional[str] = None
    target_duration_ms: Optional[int] = Field(default=None, ge=500)
    scale_srt_to_target: bool = False
    mux_video: bool = True
    bg_audio_volume: float = Field(default=0.0, ge=0.0, le=1.0)


class BatchItemRequest(BaseModel):
    locale: str
    title: str = "subtitle"
    voice: str
    dual_voice: bool = False
    srt_content: str


class BatchSynthesizeRequest(BaseModel):
    items: List[BatchItemRequest]
    mode: Literal["continuous", "timeline"] = "continuous"
    rate_percent: int = Field(default=0, ge=-50, le=80)
    pitch_hz: int = Field(default=0, ge=-40, le=40)
    volume_percent: int = Field(default=0, ge=-40, le=40)
    global_concurrency: int = Field(default=10, ge=1, le=16)
    max_chars_per_chunk: int = Field(default=850, ge=250, le=2000)
    normalize_zwnj: bool = True
    auto_fit_tempo: bool = True
    strict_slot: bool = False
    max_tempo: float = Field(default=1.32, ge=1.05, le=2.5)
    video_id: Optional[str] = None
    scale_srt_to_target: bool = False
    mux_video: bool = False
    bg_audio_volume: float = Field(default=0.0, ge=0.0, le=1.0)


class TranslateSrtRequest(BaseModel):
    title: str = "translated"
    srt_content: str
    source_locale: str = "auto"
    target_locales: List[str]
    preserve_terms: List[str] = Field(default_factory=list)
    normalize_zwnj: bool = True
    video_id: Optional[str] = None
    scale_to_video: bool = True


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
        "languages": len(INDIAN_LANGUAGES),
        "voices": len(INDIAN_VOICES),
        "cache": engine.cache_stats(),
        "uploaded_videos": len(VIDEOS),
    }


@app.get("/api/voices")
async def list_voices(locale: Optional[str] = Query(default=None)) -> dict:
    voices = (
        [v for v in INDIAN_VOICES if v["locale"] == locale]
        if locale
        else INDIAN_VOICES
    )
    return {
        "default_locale": "te-IN",
        "languages": INDIAN_LANGUAGES,
        "voices": voices,
    }


# ---------- Video Upload & Exact Duration Sync ----------

@app.post("/api/upload-video")
async def upload_video(file: UploadFile = File(...)) -> dict:
    """Stream uploaded video to disk and calculate exact duration, resolution, and fps."""
    orig_name = file.filename or "video.mp4"
    ext = Path(orig_name).suffix.lower() or ".mp4"
    if ext not in ALLOWED_VIDEO_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported video format '{ext}'. Supported: {', '.join(sorted(ALLOWED_VIDEO_EXTS))}",
        )

    video_id = uuid.uuid4().hex[:12]
    dest_path = UPLOAD_DIR / f"{video_id}{ext}"
    total_bytes = 0

    with open(dest_path, "wb") as out:
        while True:
            chunk = await file.read(2 * 1024 * 1024)  # 2 MB stream chunks
            if not chunk:
                break
            out.write(chunk)
            total_bytes += len(chunk)

    if total_bytes < 1024:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Uploaded video file is empty or invalid.")

    info = await asyncio.to_thread(probe_media_info, dest_path)
    if info["duration_ms"] <= 0:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail="Could not determine video duration. Ensure the file is a valid video.",
        )

    asset = VideoAsset(
        video_id=video_id,
        filename=orig_name,
        path=dest_path,
        info=info,
        size_bytes=total_bytes,
    )
    VIDEOS[video_id] = asset
    return asset.to_dict()


@app.get("/api/videos/{video_id}")
async def serve_video(video_id: str) -> FileResponse:
    asset = VIDEOS.get(video_id)
    if not asset or not asset.path.exists():
        raise HTTPException(status_code=404, detail="Video not found.")
    media_map = {
        ".mp4": "video/mp4",
        ".m4v": "video/mp4",
        ".webm": "video/webm",
        ".mov": "video/quicktime",
        ".mkv": "video/x-matroska",
        ".avi": "video/x-msvideo",
    }
    mt = media_map.get(asset.path.suffix.lower(), "video/mp4")
    return FileResponse(asset.path, media_type=mt, filename=asset.filename)


@app.delete("/api/videos/{video_id}")
async def delete_video(video_id: str) -> dict:
    asset = VIDEOS.pop(video_id, None)
    if asset and asset.path.exists():
        try:
            asset.path.unlink()
        except OSError:
            pass
    return {"deleted": bool(asset)}


@app.post("/api/embed-audio-video")
async def api_embed_audio_video(
    video: UploadFile = File(...),
    audio: UploadFile = File(...),
    fit_mode: Literal["pad_trim", "atempo", "shortest"] = Form(default="pad_trim"),
    bg_volume: float = Form(default=0.0),
    new_volume: float = Form(default=1.0),
) -> dict:
    """Upload any video + any audio file and embed the audio cleanly into an MP4."""
    v_name = video.filename or "video.mp4"
    a_name = audio.filename or "audio.mp3"
    v_ext = Path(v_name).suffix.lower() or ".mp4"
    a_ext = Path(a_name).suffix.lower() or ".mp3"
    if v_ext not in ALLOWED_VIDEO_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported video format '{v_ext}'. Supported: {', '.join(sorted(ALLOWED_VIDEO_EXTS))}",
        )
    if a_ext not in ALLOWED_AUDIO_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio format '{a_ext}'. Supported: {', '.join(sorted(ALLOWED_AUDIO_EXTS))}",
        )

    embed_id = uuid.uuid4().hex[:12]
    v_path = UPLOAD_DIR / f"embed_{embed_id}_v{v_ext}"
    a_path = UPLOAD_DIR / f"embed_{embed_id}_a{a_ext}"
    safe_stem = _safe_filename(v_name)
    out_name = f"{safe_stem}_embedded.mp4"
    out_path = OUTPUT_DIR / f"embed_{embed_id}_{out_name}"

    try:
        v_bytes = 0
        with open(v_path, "wb") as vf:
            while chunk := await video.read(2 * 1024 * 1024):
                vf.write(chunk)
                v_bytes += len(chunk)

        a_bytes = 0
        with open(a_path, "wb") as af:
            while chunk := await audio.read(2 * 1024 * 1024):
                af.write(chunk)
                a_bytes += len(chunk)

        if v_bytes < 512 or a_bytes < 128:
            raise HTTPException(status_code=400, detail="Video or audio file is empty.")

        _, report = await embed_audio_into_video(
            v_path,
            a_path,
            out_path,
            fit_mode=fit_mode,
            bg_volume=max(0.0, min(1.0, bg_volume)),
            new_volume=max(0.1, min(2.0, new_volume)),
        )
    except HTTPException:
        raise
    except Exception as exc:
        out_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Failed to embed audio into video: {exc}")
    finally:
        v_path.unlink(missing_ok=True)
        a_path.unlink(missing_ok=True)

    EMBEDDED_VIDEOS[embed_id] = (out_path, out_name)
    return {
        "embed_id": embed_id,
        "filename": out_name,
        "preview_url": f"/api/embedded/{embed_id}",
        "download_url": f"/api/embedded/{embed_id}?download=true",
        "video_duration_formatted": format_duration_precise(report["video_duration_ms"]),
        "audio_duration_formatted": format_duration_precise(report["audio_duration_ms"]),
        "output_duration_formatted": format_duration_precise(report["output_duration_ms"]),
        **report,
    }


@app.get("/api/embedded/{embed_id}")
async def serve_embedded_video(
    embed_id: str,
    download: bool = Query(default=False),
) -> FileResponse:
    item = EMBEDDED_VIDEOS.get(embed_id)
    if not item:
        raise HTTPException(status_code=404, detail="Embedded video not found.")
    path, out_name = item
    if not path.exists():
        raise HTTPException(status_code=404, detail="Embedded video file missing.")
    headers = {"Content-Disposition": f'attachment; filename="{out_name}"'} if download else {}
    return FileResponse(path, media_type="video/mp4", filename=out_name, headers=headers)


@app.post("/api/scale-srt")
async def api_scale_srt(req: ScaleSrtRequest) -> dict:
    """Proportionally scale SRT cue timestamps to match exact video or custom target duration."""
    target_ms = req.target_duration_ms
    if not target_ms and req.target_duration_str:
        target_ms = parse_duration_string(req.target_duration_str)
    if not target_ms or target_ms < 500:
        raise HTTPException(status_code=400, detail="Provide a valid target duration (at least 0.5s).")

    cues = [
        Cue(
            index=c.index,
            start_ms=c.start_ms,
            end_ms=max(c.start_ms, c.end_ms),
            text=c.text,
            voice=c.voice,
        )
        for c in req.cues
    ]
    if not cues:
        raise HTTPException(status_code=400, detail="No cues to scale.")

    scaled = scale_cues_to_duration(
        cues,
        target_ms,
        preserve_lead_in=req.preserve_lead_in,
    )
    summary = summarize_cues(scaled)
    summary["duration_precise"] = format_duration_precise(summary["duration_ms"])
    return {
        "target_duration_ms": target_ms,
        "target_formatted": format_duration_precise(target_ms),
        "summary": summary,
        "cues": [c.to_dict() for c in scaled],
    }


# ---------- SRT Parsing & Export ----------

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
    summary["duration_precise"] = format_duration_precise(summary["duration_ms"])
    return {
        "filename": file.filename or "uploaded.srt",
        "summary": summary,
        "cues": [c.to_dict() for c in cues],
    }


@app.post("/api/parse-text")
async def api_parse_text(req: ParseTextRequest) -> dict:
    cues, summary = parse_srt_summary(req.content, normalize_zwnj=req.normalize_zwnj)
    if not cues:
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

    summary["duration_precise"] = format_duration_precise(summary["duration_ms"])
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
    summary["duration_precise"] = format_duration_precise(summary["duration_ms"])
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


# ---------- Instant Audition & Streaming ----------

@app.get("/api/preview")
async def preview_voice(
    voice: str = Query(default="te-IN-ShrutiNeural"),
    rate_percent: int = Query(default=0, ge=-50, le=80),
    pitch_hz: int = Query(default=0, ge=-40, le=40),
    volume_percent: int = Query(default=0, ge=-40, le=40),
) -> StreamingResponse:
    voice_meta = get_voice_meta(voice)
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


# ---------- Concurrent Synthesis & Exact Sync Jobs ----------

@app.post("/api/jobs")
async def create_job(req: SynthesizeRequest) -> dict:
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

    video_asset = VIDEOS.get(req.video_id) if req.video_id else None
    locked_target_ms: Optional[int] = req.target_duration_ms
    if not locked_target_ms and video_asset:
        locked_target_ms = video_asset.info.get("duration_ms") or None

    if req.scale_srt_to_target and locked_target_ms:
        cues = scale_cues_to_duration(cues, locked_target_ms, preserve_lead_in=True)

    primary_voice = req.voice if req.voice in VOICE_IDS else INDIAN_VOICES[0]["id"]
    target_voices = get_dual_voice_pair(primary_voice) if req.dual_voice else [primary_voice]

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
                chunk_text_map = {ch.chunk_index: ch.text for ch in chunks}
                chunk_idx_map = {
                    ch.chunk_index: (ch.cue_indices[0] if ch.cue_indices else ch.chunk_index + 1)
                    for ch in chunks
                }

                def on_done(res, _done_count, _total_count, _vid=vid) -> None:
                    job.completed_chunks += 1
                    if res.cache_hit:
                        job.cache_hits += 1
                    job.total_bytes += res.size_bytes
                    if job.first_audio_ms is None:
                        job.first_audio_ms = (time.perf_counter() - job.started_at) * 1000.0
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

                vmeta = get_voice_meta(vid)
                voice_tag = f"{vmeta['gender'].lower()}_{vmeta['name'].replace(' ', '_')}"
                out_path = OUTPUT_DIR / f"{job_id}_{safe_title}_{voice_tag}.mp3"

                if req.mode == "timeline":
                    segs = [
                        {
                            "index": chunk_idx_map.get(r.chunk_index, r.chunk_index + 1),
                            "start_ms": r.start_ms,
                            "end_ms": r.end_ms,
                            "path": r.path,
                            "text": chunk_text_map.get(r.chunk_index, ""),
                            "voice": r.voice,
                        }
                        for r in results
                    ]
                    _, report = await build_timeline_mp3(
                        segs,
                        out_path,
                        auto_fit_tempo=req.auto_fit_tempo,
                        fit_short_cues=req.fit_short_cues,
                        strict_slot=req.strict_slot,
                        max_tempo=req.max_tempo,
                        target_duration_ms=locked_target_ms,
                    )
                else:
                    if locked_target_ms:
                        raw_out = OUTPUT_DIR / f"{job_id}_{safe_title}_{voice_tag}_raw.mp3"
                        await asyncio.to_thread(
                            concat_mp3_fast,
                            [r.path for r in results],
                            raw_out,
                        )
                        _, report = await fit_mp3_to_duration(
                            raw_out,
                            out_path,
                            locked_target_ms,
                            max_tempo=req.max_tempo,
                        )
                        raw_out.unlink(missing_ok=True)
                    else:
                        await asyncio.to_thread(
                            concat_mp3_fast,
                            [r.path for r in results],
                            out_path,
                        )
                        exact_ms = await asyncio.to_thread(get_exact_duration_ms, out_path)
                        srt_end = max(c.end_ms for c in cues)
                        report = {
                            "target_duration_ms": srt_end,
                            "output_duration_ms": exact_ms,
                            "drift_ms": exact_ms - srt_end,
                            "global_tempo": 1.0,
                            "cues_fitted": 0,
                            "cues_overflow": 0,
                            "synced_cues": [],
                        }

                job.output_files[vid] = out_path
                job.sync_reports[vid] = report

                # Save synced SRT matched to primary voice exact timeline
                if vid == primary_voice:
                    srt_out = OUTPUT_DIR / f"{job_id}_{safe_title}_synced.srt"
                    if report.get("synced_cues"):
                        synced_objs = [
                            Cue(
                                index=sc["index"],
                                start_ms=sc["start_ms"],
                                end_ms=sc["end_ms"],
                                text=sc["text"],
                                voice=sc.get("voice"),
                            )
                            for sc in report["synced_cues"]
                        ]
                    elif report.get("output_duration_ms"):
                        synced_objs = scale_cues_to_duration(
                            cues, report["output_duration_ms"], preserve_lead_in=True
                        )
                    else:
                        synced_objs = cues
                    srt_out.write_text(serialize_srt(synced_objs), encoding="utf-8")
                    job.synced_srt_path = srt_out

                # Instant stream-copy muxing with uploaded video if requested
                if req.mux_video and video_asset and video_asset.path.exists():
                    job.status = "muxing"
                    job.publish("progress", job.snapshot())
                    mp4_out = OUTPUT_DIR / f"{job_id}_{safe_title}_{voice_tag}_synced.mp4"
                    await mux_video_with_audio(
                        video_asset.path,
                        out_path,
                        mp4_out,
                        bg_volume=req.bg_audio_volume,
                        target_duration_ms=locked_target_ms,
                    )
                    job.muxed_videos[vid] = mp4_out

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
        "target_duration_ms": locked_target_ms,
    }


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str) -> dict:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job.snapshot()


@app.get("/api/jobs/{job_id}/events")
async def stream_job_events(job_id: str) -> StreamingResponse:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")

    queue: asyncio.Queue = asyncio.Queue(maxsize=256)
    job.subscribers.append(queue)

    async def event_gen():
        snap = job.snapshot()
        init_event = (
            "done" if snap["status"] == "done" else ("error" if snap["status"] == "error" else "progress")
        )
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

    vmeta = get_voice_meta(vid)
    voice_tag = f"{vmeta['gender'].lower()}_{vmeta['name'].replace(' ', '_')}"
    dl_name = f"{job.title}_{voice_tag}.mp3"
    headers = {"Content-Disposition": f'attachment; filename="{dl_name}"'} if download else {}
    return FileResponse(path, media_type="audio/mpeg", filename=dl_name, headers=headers)


@app.get("/api/jobs/{job_id}/video")
async def get_job_video(
    job_id: str,
    voice: Optional[str] = Query(default=None),
    download: bool = Query(default=False),
) -> FileResponse:
    job = JOBS.get(job_id)
    if not job or job.status != "done":
        raise HTTPException(status_code=404, detail="Completed job not found.")

    vid = voice if (voice and voice in job.muxed_videos) else job.voice
    path = job.muxed_videos.get(vid) or next(iter(job.muxed_videos.values()), None)
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail="Muxed video not available for this job.")

    vmeta = get_voice_meta(vid)
    voice_tag = f"{vmeta['gender'].lower()}_{vmeta['name'].replace(' ', '_')}"
    dl_name = f"{job.title}_{voice_tag}_synced.mp4"
    headers = {"Content-Disposition": f'attachment; filename="{dl_name}"'} if download else {}
    return FileResponse(path, media_type="video/mp4", filename=dl_name, headers=headers)


@app.get("/api/jobs/{job_id}/synced-srt")
async def get_synced_srt(job_id: str) -> FileResponse:
    job = JOBS.get(job_id)
    if not job or job.status != "done":
        raise HTTPException(status_code=404, detail="Completed job not found.")
    if not job.synced_srt_path or not job.synced_srt_path.exists():
        raise HTTPException(status_code=404, detail="Synced SRT not found.")
    return FileResponse(
        job.synced_srt_path,
        media_type="text/plain; charset=utf-8",
        filename=f"{job.title}_synced.srt",
        headers={"Content-Disposition": f'attachment; filename="{job.title}_synced.srt"'},
    )


@app.get("/api/jobs/{job_id}/sync-report")
async def get_sync_report(job_id: str, voice: Optional[str] = Query(default=None)) -> dict:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    vid = voice if (voice and voice in job.sync_reports) else job.voice
    rep = job.sync_reports.get(vid) or next(iter(job.sync_reports.values()), None)
    if not rep:
        return {"job_id": job_id, "sync_report": None}
    return {"job_id": job_id, "voice": vid, "sync_report": rep}


@app.get("/api/jobs/{job_id}/bundle")
async def download_job_bundle(job_id: str) -> FileResponse:
    job = JOBS.get(job_id)
    if not job or job.status != "done":
        raise HTTPException(status_code=404, detail="Completed job not found.")

    zip_path = OUTPUT_DIR / f"{job_id}_{job.title}_bundle.zip"
    if not zip_path.exists():
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
            for vid, p in job.output_files.items():
                if p.exists():
                    vm = get_voice_meta(vid)
                    tag = f"{vm['gender'].lower()}_{vm['name'].replace(' ', '_')}"
                    zf.write(p, arcname=f"{job.title}_{tag}.mp3")
            for vid, vp in job.muxed_videos.items():
                if vp.exists():
                    vm = get_voice_meta(vid)
                    tag = f"{vm['gender'].lower()}_{vm['name'].replace(' ', '_')}"
                    zf.write(vp, arcname=f"{job.title}_{tag}_synced.mp4")
            if job.synced_srt_path and job.synced_srt_path.exists():
                zf.write(job.synced_srt_path, arcname=f"{job.title}_synced.srt")
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"{job.title}_synced_bundle.zip",
    )


@app.delete("/api/cache")
async def clear_cache() -> JSONResponse:
    removed = engine.clear_cache()
    return JSONResponse({"removed_files": removed, "cache": engine.cache_stats()})


# ---------- Parallel Multi-Language Batch Synthesis ----------

@app.post("/api/batch-jobs")
async def create_batch_job(req: BatchSynthesizeRequest) -> dict:
    """Run multiple languages & SRT files simultaneously using one shared async worker pool."""
    if not req.items:
        raise HTTPException(status_code=400, detail="Add at least one language SRT item to batch generate.")

    video_asset = VIDEOS.get(req.video_id) if req.video_id else None
    locked_target_ms = (video_asset.info.get("duration_ms") or None) if video_asset else None
    lang_lookup = {l["locale"]: l["name"] for l in INDIAN_LANGUAGES}

    prepared: List[tuple[BatchItemState, List[Cue], Dict[str, List[TextChunk]]]] = []
    for raw_item in req.items:
        cues, _ = parse_srt_summary(raw_item.srt_content, normalize_zwnj=req.normalize_zwnj)
        if not cues:
            raise HTTPException(
                status_code=400,
                detail=f"No valid subtitle cues found in SRT for {raw_item.locale} ({raw_item.title}).",
            )
        if req.scale_srt_to_target and locked_target_ms:
            cues = scale_cues_to_duration(cues, locked_target_ms, preserve_lead_in=True)

        primary_voice = raw_item.voice if raw_item.voice in VOICE_IDS else INDIAN_VOICES[0]["id"]
        target_voices = get_dual_voice_pair(primary_voice) if raw_item.dual_voice else [primary_voice]
        plans: Dict[str, List[TextChunk]] = {}
        total_chunks = 0
        for vid in target_voices:
            plan_cues = [Cue(c.index, c.start_ms, c.end_ms, c.text, vid) for c in cues]
            chs = _make_chunks(plan_cues, vid, req.mode, req.max_chars_per_chunk)
            plans[vid] = chs
            total_chunks += len(chs)

        item_id = uuid.uuid4().hex[:10]
        vmeta = get_voice_meta(primary_voice)
        locale = raw_item.locale if raw_item.locale in lang_lookup else vmeta["locale"]
        st = BatchItemState(
            item_id=item_id,
            locale=locale,
            lang_name=lang_lookup.get(locale, locale),
            title=_safe_filename(raw_item.title),
            voice_ids=target_voices,
            total_chunks=total_chunks,
        )
        prepared.append((st, cues, plans))

    batch_id = uuid.uuid4().hex[:12]
    batch = BatchJobState(batch_id=batch_id, items=[p[0] for p in prepared])
    BATCH_JOBS[batch_id] = batch

    # ONE shared semaphore across ALL languages maximizes speed without hitting edge-tts throttles
    global_sem = asyncio.Semaphore(max(1, min(16, req.global_concurrency)))

    async def run_item(st: BatchItemState, cues: List[Cue], plans: Dict[str, List[TextChunk]]) -> None:
        st.started_at = time.perf_counter()
        st.status = "running"
        batch.publish("progress", batch.snapshot())
        try:
            for vid, chunks in plans.items():
                chunk_text_map = {ch.chunk_index: ch.text for ch in chunks}
                chunk_idx_map = {
                    ch.chunk_index: (ch.cue_indices[0] if ch.cue_indices else ch.chunk_index + 1)
                    for ch in chunks
                }
                results = []

                async def synth_one(ch: TextChunk):
                    async with global_sem:
                        path, hit, lat_ms, sz = await engine.synthesize_to_file(
                            ch.text,
                            vid,
                            rate_percent=req.rate_percent,
                            pitch_hz=req.pitch_hz,
                            volume_percent=req.volume_percent,
                        )
                        st.completed_chunks += 1
                        if hit:
                            st.cache_hits += 1
                        batch.publish("progress", batch.snapshot())
                        return {
                            "chunk_index": ch.chunk_index,
                            "start_ms": ch.start_ms,
                            "end_ms": ch.end_ms,
                            "path": path,
                            "voice": vid,
                        }

                results = await asyncio.gather(*(synth_one(ch) for ch in chunks))
                results.sort(key=lambda r: r["chunk_index"])

                st.status = "merging"
                batch.publish("progress", batch.snapshot())

                vmeta = get_voice_meta(vid)
                vtag = f"{st.locale}_{vmeta['gender'].lower()}_{vmeta['name'].replace(' ', '_')}"
                out_path = OUTPUT_DIR / f"batch_{batch_id}_{st.item_id}_{vtag}.mp3"

                if req.mode == "timeline":
                    segs = [
                        {
                            "index": chunk_idx_map.get(r["chunk_index"], r["chunk_index"] + 1),
                            "start_ms": r["start_ms"],
                            "end_ms": r["end_ms"],
                            "path": r["path"],
                            "text": chunk_text_map.get(r["chunk_index"], ""),
                            "voice": r["voice"],
                        }
                        for r in results
                    ]
                    _, report = await build_timeline_mp3(
                        segs,
                        out_path,
                        auto_fit_tempo=req.auto_fit_tempo,
                        strict_slot=req.strict_slot,
                        max_tempo=req.max_tempo,
                        target_duration_ms=locked_target_ms,
                    )
                else:
                    if locked_target_ms:
                        raw_out = OUTPUT_DIR / f"batch_{batch_id}_{st.item_id}_{vtag}_raw.mp3"
                        await asyncio.to_thread(concat_mp3_fast, [r["path"] for r in results], raw_out)
                        _, report = await fit_mp3_to_duration(
                            raw_out, out_path, locked_target_ms, max_tempo=req.max_tempo
                        )
                        raw_out.unlink(missing_ok=True)
                    else:
                        await asyncio.to_thread(concat_mp3_fast, [r["path"] for r in results], out_path)
                        report = {}

                st.output_files[vid] = out_path

                # Write matching synced SRT for first voice of each language
                if vid == st.voice_ids[0]:
                    srt_out = OUTPUT_DIR / f"batch_{batch_id}_{st.item_id}_{st.locale}_synced.srt"
                    if report.get("synced_cues"):
                        s_cues = [
                            Cue(sc["index"], sc["start_ms"], sc["end_ms"], sc["text"], sc.get("voice"))
                            for sc in report["synced_cues"]
                        ]
                    elif report.get("output_duration_ms"):
                        s_cues = scale_cues_to_duration(cues, report["output_duration_ms"], preserve_lead_in=True)
                    else:
                        s_cues = cues
                    srt_out.write_text(serialize_srt(s_cues), encoding="utf-8")
                    st.synced_srt_path = srt_out

                if req.mux_video and video_asset and video_asset.path.exists():
                    st.status = "muxing"
                    batch.publish("progress", batch.snapshot())
                    mp4_out = OUTPUT_DIR / f"batch_{batch_id}_{st.item_id}_{vtag}_synced.mp4"
                    await mux_video_with_audio(
                        video_asset.path,
                        out_path,
                        mp4_out,
                        bg_volume=req.bg_audio_volume,
                        target_duration_ms=locked_target_ms,
                    )
                    st.muxed_videos[vid] = mp4_out

            st.finished_ms = (time.perf_counter() - st.started_at) * 1000.0
            st.status = "done"
            batch.publish("progress", batch.snapshot())
        except Exception as exc:
            st.error = str(exc)
            st.finished_ms = (time.perf_counter() - st.started_at) * 1000.0
            st.status = "error"
            batch.publish("progress", batch.snapshot())

    async def batch_runner() -> None:
        batch.status = "running"
        batch.publish("progress", batch.snapshot())
        await asyncio.gather(*(run_item(st, cues, plans) for st, cues, plans in prepared))
        batch.finished_ms = (time.perf_counter() - batch.started_at) * 1000.0
        any_ok = any(it.status == "done" for it in batch.items.values())
        batch.status = "done" if any_ok else "error"
        batch.publish("done" if any_ok else "error", batch.snapshot())

    asyncio.create_task(batch_runner())
    return batch.snapshot()


@app.get("/api/batch-jobs/{batch_id}")
async def get_batch_job(batch_id: str) -> dict:
    batch = BATCH_JOBS.get(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch job not found.")
    return batch.snapshot()


# ---------- Multi-Language SRT Translator (1 SRT -> All Indian SRTs) ----------

@app.post("/api/translate-srt")
async def api_translate_srt(req: TranslateSrtRequest) -> dict:
    """Translate a single SRT file into multiple Indian language SRT files preserving exact timestamps."""
    cues, summary = parse_srt_summary(req.srt_content, normalize_zwnj=req.normalize_zwnj)
    if not cues:
        # Also accept plain text lines (auto-assign sequential timestamps)
        lines = [
            clean_subtitle_text(ln, normalize_zwnj=req.normalize_zwnj)
            for ln in req.srt_content.splitlines()
            if ln.strip()
        ]
        if not lines:
            raise HTTPException(status_code=400, detail="No valid subtitle cues or text found in the source input.")
        cursor = 0
        cues = []
        for idx, line in enumerate(lines, start=1):
            est_ms = max(2500, min(12000, len(line) * 75))
            cues.append(Cue(index=idx, start_ms=cursor, end_ms=cursor + est_ms, text=line))
            cursor += est_ms + 300
        summary = summarize_cues(cues)

    # Align translated SRTs automatically to exact uploaded video length when present
    video_asset = VIDEOS.get(req.video_id) if req.video_id else None
    locked_video_ms: Optional[int] = None
    if req.scale_to_video and video_asset and video_asset.info.get("duration_ms", 0) > 0:
        locked_video_ms = int(video_asset.info["duration_ms"])
        cues = scale_cues_to_duration(cues, locked_video_ms, preserve_lead_in=True)

    valid_locales = {l["locale"]: l for l in INDIAN_LANGUAGES}
    targets = [loc for loc in req.target_locales if loc in valid_locales]
    if not targets:
        raise HTTPException(status_code=400, detail="Select at least one target Indian language.")

    t0 = time.perf_counter()
    results = await translator.translate_to_many(
        cues,
        req.source_locale,
        targets,
        preserve_terms=req.preserve_terms,
        concurrency=4,
    )
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    trans_id = uuid.uuid4().hex[:12]
    safe_stem = _safe_filename(req.title)
    files_map: Dict[str, tuple[Path, str]] = {}
    items_out: List[dict] = []

    for loc in targets:
        _tcues, srt_text, stats = results[loc]
        short = loc.split("-")[0]
        fname = f"{safe_stem}_{short}.srt"
        out_path = OUTPUT_DIR / f"tr_{trans_id}_{fname}"
        out_path.write_text(srt_text, encoding="utf-8")
        files_map[loc] = (out_path, fname)
        items_out.append(
            {
                "locale": loc,
                "lang_name": valid_locales[loc]["name"],
                "native_name": valid_locales[loc]["native_name"],
                "filename": fname,
                "cue_count": len(_tcues),
                "cache_hits": stats.get("cache_hits", 0),
                "srt_content": srt_text,
                "download_url": f"/api/translations/{trans_id}/srt/{loc}",
            }
        )

    TRANSLATIONS[trans_id] = {"title": safe_stem, "files": files_map}
    return {
        "trans_id": trans_id,
        "source_locale": req.source_locale,
        "source_cues": len(cues),
        "video_locked_ms": locked_video_ms,
        "video_locked_formatted": format_duration_precise(locked_video_ms) if locked_video_ms else None,
        "elapsed_ms": elapsed_ms,
        "zip_url": f"/api/translations/{trans_id}/zip",
        "items": items_out,
    }


@app.get("/api/translations/{trans_id}/srt/{locale}")
async def download_translated_srt(trans_id: str, locale: str) -> FileResponse:
    rec = TRANSLATIONS.get(trans_id)
    if not rec or locale not in rec["files"]:
        raise HTTPException(status_code=404, detail="Translated SRT not found.")
    path, fname = rec["files"][locale]
    if not path.exists():
        raise HTTPException(status_code=404, detail="Translated SRT file missing.")
    return FileResponse(
        path,
        media_type="text/plain; charset=utf-8",
        filename=fname,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/translations/{trans_id}/zip")
async def download_translated_srt_zip(trans_id: str) -> FileResponse:
    rec = TRANSLATIONS.get(trans_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Translation batch not found.")
    zip_path = OUTPUT_DIR / f"tr_{trans_id}_{rec['title']}_all_srts.zip"
    if not zip_path.exists():
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
            for loc, (p, fname) in rec["files"].items():
                if p.exists():
                    zf.write(p, arcname=fname)
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"{rec['title']}_indian_srts.zip",
    )


@app.get("/api/batch-jobs/{batch_id}/events")
async def stream_batch_events(batch_id: str) -> StreamingResponse:
    batch = BATCH_JOBS.get(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch job not found.")
    queue: asyncio.Queue = asyncio.Queue(maxsize=256)
    batch.subscribers.append(queue)

    async def event_gen():
        snap = batch.snapshot()
        init_ev = "done" if snap["status"] == "done" else ("error" if snap["status"] == "error" else "progress")
        yield f"event: {init_ev}\ndata: {json.dumps(snap, ensure_ascii=False)}\n\n"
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
                    yield ": ping\n\n"
        finally:
            if queue in batch.subscribers:
                batch.subscribers.remove(queue)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.get("/api/batch-jobs/{batch_id}/item/{item_id}/audio")
async def get_batch_item_audio(
    batch_id: str,
    item_id: str,
    voice: Optional[str] = Query(default=None),
) -> FileResponse:
    batch = BATCH_JOBS.get(batch_id)
    if not batch or item_id not in batch.items:
        raise HTTPException(status_code=404, detail="Batch item not found.")
    st = batch.items[item_id]
    vid = voice if (voice and voice in st.output_files) else (st.voice_ids[0] if st.voice_ids else "")
    p = st.output_files.get(vid)
    if not p or not p.exists():
        raise HTTPException(status_code=404, detail="Audio not ready yet.")
    vm = get_voice_meta(vid)
    fname = f"{st.locale}_{st.title}_{vm['gender'].lower()}_{vm['name'].replace(' ', '_')}.mp3"
    return FileResponse(p, media_type="audio/mpeg", filename=fname, headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.get("/api/batch-jobs/{batch_id}/item/{item_id}/synced-srt")
async def get_batch_item_srt(batch_id: str, item_id: str) -> FileResponse:
    batch = BATCH_JOBS.get(batch_id)
    if not batch or item_id not in batch.items:
        raise HTTPException(status_code=404, detail="Batch item not found.")
    st = batch.items[item_id]
    if not st.synced_srt_path or not st.synced_srt_path.exists():
        raise HTTPException(status_code=404, detail="Synced SRT not ready yet.")
    fname = f"{st.locale}_{st.title}_synced.srt"
    return FileResponse(st.synced_srt_path, media_type="text/plain; charset=utf-8", filename=fname, headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.get("/api/batch-jobs/{batch_id}/bundle")
async def download_batch_bundle(batch_id: str) -> FileResponse:
    batch = BATCH_JOBS.get(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch job not found.")
    zip_path = OUTPUT_DIR / f"batch_{batch_id}_all_languages.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
        for iid in batch.order:
            st = batch.items[iid]
            for vid, p in st.output_files.items():
                if p.exists():
                    vm = get_voice_meta(vid)
                    arc = f"{st.locale}/{st.title}_{vm['gender'].lower()}_{vm['name'].replace(' ', '_')}.mp3"
                    zf.write(p, arcname=arc)
            for vid, vp in st.muxed_videos.items():
                if vp.exists():
                    vm = get_voice_meta(vid)
                    arc = f"{st.locale}/{st.title}_{vm['gender'].lower()}_{vm['name'].replace(' ', '_')}_synced.mp4"
                    zf.write(vp, arcname=arc)
            if st.synced_srt_path and st.synced_srt_path.exists():
                zf.write(st.synced_srt_path, arcname=f"{st.locale}/{st.title}_synced.srt")
    return FileResponse(zip_path, media_type="application/zip", filename=f"swarasrt_batch_{batch_id}.zip")


@app.middleware("http")
async def disable_static_cache(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


# Serve static frontend
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
