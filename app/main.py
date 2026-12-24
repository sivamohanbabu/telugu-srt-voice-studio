"""FastAPI server for SwaraSRT — Low-Latency Multilingual Indian SRT & Video Sync Voice Studio."""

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
    detect_locale_from_text,
    format_duration_precise,
    parse_duration_string,
    parse_srt_summary,
    scale_cues_to_duration,
    serialize_srt,
    summarize_cues,
)
from .translator import SRTTranslator
from .video_generator import (
    SceneSpec,
    _extract_keywords,
    _has_non_ascii,
    build_scene_plan,
    generate_video_from_scenes,
    generate_video_thumbnail,
    google_cse_configured,
    search_photo_candidates,
)
from .tts_engine import (
    INDIAN_LANGUAGES,
    INDIAN_VOICES,
    TELUGU_VOICES,
    TTSEngine,
    VOICE_IDS,
    get_dual_voice_pair,
    get_language_sync_profile,
    get_voice_meta,
)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
SAMPLES_DIR = BASE_DIR / "samples"
CACHE_DIR = BASE_DIR / ".cache" / "tts"
TRANS_CACHE_DIR = BASE_DIR / ".cache" / "translations"
VGEN_CACHE_DIR = BASE_DIR / ".cache" / "video_scenes"
OUTPUT_DIR = BASE_DIR / "outputs"
UPLOAD_DIR = BASE_DIR / ".cache" / "videos"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
VGEN_CACHE_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
ALLOWED_AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus"}
EMBEDDED_VIDEOS: Dict[str, tuple[Path, str]] = {}

app = FastAPI(
    title="SwaraSRT — Multilingual Indian SRT to Voice Studio",
    description="Ultra-low-latency, concurrent 10-language Indian SRT-to-Speech studio with per-language calibrated video/SRT sync.",
    version="3.4.0",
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
VGEN_JOBS: Dict[str, dict] = {}
CUSTOM_SCENE_IMAGES: Dict[str, Path] = {}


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
    def __init__(
        self,
        item_id: str,
        locale: str,
        lang_name: str,
        title: str,
        voice_ids: List[str],
        total_chunks: int,
        cue_count: int = 0,
        duration_ms: int = 0,
    ) -> None:
        self.item_id = item_id
        self.locale = locale
        self.lang_name = lang_name
        self.title = title
        self.voice_ids = voice_ids
        self.total_chunks = total_chunks
        self.cue_count = cue_count
        self.duration_ms = duration_ms
        self.completed_chunks = 0
        self.cache_hits = 0
        self.total_bytes = 0
        self.status: Literal["queued", "running", "merging", "muxing", "done", "error"] = "queued"
        self.started_at: Optional[float] = None
        self.finished_ms: Optional[float] = None
        self.output_files: Dict[str, Path] = {}
        self.muxed_videos: Dict[str, Path] = {}
        self.synced_srt_path: Optional[Path] = None
        self.sync_summary: Optional[dict] = None
        self.mode: str = "timeline"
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
            "cue_count": self.cue_count,
            "duration_ms": self.duration_ms,
            "total_chunks": self.total_chunks,
            "completed_chunks": self.completed_chunks,
            "progress_pct": pct,
            "cache_hits": self.cache_hits,
            "total_bytes": self.total_bytes,
            "elapsed_ms": round(elapsed, 1),
            "output_voices": list(self.output_files.keys()),
            "muxed_voices": list(self.muxed_videos.keys()),
            "has_synced_srt": bool(self.synced_srt_path and self.synced_srt_path.exists()),
            "mode": self.mode,
            "sync_report": self.sync_summary,
            "error": self.error,
        }


class BatchJobState:
    def __init__(self, batch_id: str, items: List[BatchItemState]) -> None:
        self.batch_id = batch_id
        self.items: Dict[str, BatchItemState] = {it.item_id: it for it in items}
        self.order: List[str] = [it.item_id for it in items]
        self.status: Literal["queued", "running", "done", "error"] = "queued"
        self.started_at = time.perf_counter()
        self.first_audio_ms: Optional[float] = None
        self.finished_ms: Optional[float] = None
        self.subscribers: List[asyncio.Queue] = []

    def snapshot(self) -> dict:
        total_chunks = sum(it.total_chunks for it in self.items.values())
        done_chunks = sum(it.completed_chunks for it in self.items.values())
        cache_hits = sum(it.cache_hits for it in self.items.values())
        total_bytes = sum(it.total_bytes for it in self.items.values())
        video_count = sum(len(it.muxed_videos) for it in self.items.values())
        total_cues = sum(it.cue_count for it in self.items.values())
        max_duration_ms = max((it.duration_ms for it in self.items.values()), default=0)
        hit_pct = round((cache_hits / done_chunks) * 100, 1) if done_chunks else 0.0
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
            "total_cues": total_cues,
            "duration_ms": max_duration_ms,
            "duration_formatted": format_duration_precise(max_duration_ms),
            "total_chunks": total_chunks,
            "completed_chunks": done_chunks,
            "progress_pct": pct,
            "cache_hits": cache_hits,
            "cache_hit_pct": hit_pct,
            "total_bytes": total_bytes,
            "video_count": video_count,
            "first_audio_ms": round(self.first_audio_ms, 1) if self.first_audio_ms is not None else None,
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
    title: str = "swarasrt_audio"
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
    max_tempo: Optional[float] = Field(default=None, ge=1.05, le=2.5)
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
    mode: Optional[Literal["continuous", "timeline"]] = None
    rate_percent: Optional[int] = Field(default=None, ge=-50, le=80)
    max_tempo: Optional[float] = Field(default=None, ge=1.05, le=2.5)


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
    max_tempo: Optional[float] = Field(default=None, ge=1.05, le=2.5)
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


class VideoPlanRequest(BaseModel):
    srt_content: str = ""
    num_scenes: int = Field(default=0, ge=0, le=20)
    fps: int = Field(default=25, ge=12, le=60)
    target_duration_ms: Optional[int] = Field(default=None, ge=1000)
    job_id: Optional[str] = None
    voice: Optional[str] = None
    normalize_zwnj: bool = True


class PhotoSearchRequest(BaseModel):
    query: str
    resolution: str = "720p"
    pexels_key: str = ""
    pixabay_key: str = ""
    limit: int = 8


class ThumbnailRegenRequest(BaseModel):
    title: str = ""
    style: Literal["split", "full_bleed", "minimal_white"] = "split"
    bg_color: Optional[str] = None
    text_color: Optional[str] = None
    highlight_color: Optional[str] = None
    brand_name: Optional[str] = None


class ExportSrtRequest(BaseModel):
    cues: List[CuePayload]


# ---------- Helpers ----------

def _safe_filename(name: str) -> str:
    stem = Path(name).stem
    keep = "".join(ch if (ch.isalnum() or ch in ("-", "_")) else "_" for ch in stem)
    keep = keep.strip("_") or "swarasrt_audio"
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
    langs_with_profiles = [
        {**lang, "sync_profile": get_language_sync_profile(lang["locale"])}
        for lang in INDIAN_LANGUAGES
    ]
    return {
        "default_locale": "te-IN",
        "languages": langs_with_profiles,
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
    t0 = time.perf_counter()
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
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "embed_id": embed_id,
        "filename": out_name,
        "elapsed_ms": elapsed_ms,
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
    sample_txt = " ".join(c.text for c in cues[:20])
    return {
        "filename": file.filename or "uploaded.srt",
        "detected_locale": detect_locale_from_text(sample_txt),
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
            raise HTTPException(status_code=400, detail="Please enter valid SRT or subtitle script text.")
        cursor = 0
        cues = []
        for idx, line in enumerate(lines, start=1):
            est_ms = max(2500, min(12000, len(line) * 75))
            cues.append(Cue(index=idx, start_ms=cursor, end_ms=cursor + est_ms, text=line))
            cursor += est_ms + 300
        summary = summarize_cues(cues)

    summary["duration_precise"] = format_duration_precise(summary["duration_ms"])
    sample_txt = " ".join(c.text for c in cues[:20])
    return {
        "filename": "pasted_script.srt",
        "detected_locale": detect_locale_from_text(sample_txt),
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
        headers={"Content-Disposition": 'attachment; filename="cleaned_subtitles.srt"'},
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

                vmeta = get_voice_meta(vid)
                v_locale = vmeta["locale"]
                sync_prof = get_language_sync_profile(v_locale)
                eff_rate = max(-50, min(80, int(req.rate_percent) + int(sync_prof.get("native_rate_offset", 0))))
                eff_max_tempo = float(req.max_tempo) if req.max_tempo is not None else float(sync_prof["default_max_tempo"])
                eff_min_tempo = float(sync_prof.get("min_tempo", 0.90))
                results = await engine.synthesize_chunks_parallel(
                    chunks,
                    vid,
                    concurrency=req.concurrency,
                    rate_percent=eff_rate,
                    pitch_hz=req.pitch_hz,
                    volume_percent=req.volume_percent,
                    on_chunk_done=on_done,
                )
                results.sort(key=lambda r: r.chunk_index)

                job.status = "merging"
                job.publish("progress", job.snapshot())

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
                        max_tempo=eff_max_tempo,
                        min_tempo=eff_min_tempo,
                        target_duration_ms=locked_target_ms,
                        sync_profile=sync_prof,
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
                            max_tempo=eff_max_tempo,
                            min_tempo=eff_min_tempo,
                            sync_profile=sync_prof,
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
                            "max_tempo_used": 1.0,
                            "avg_tempo_used": 1.0,
                            "silence_trimmed_ms": 0,
                            "cues_fitted": 0,
                            "cues_overflow": 0,
                            "synced_cues": [],
                        }
                report["locale"] = v_locale
                report["mode"] = req.mode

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

    prepared: List[tuple[BatchItemState, List[Cue], Dict[str, List[TextChunk]], dict]] = []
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
        vmeta = get_voice_meta(primary_voice)
        # Prefer explicit valid locale, else auto-detect from script text if mismatched
        locale = raw_item.locale if raw_item.locale in lang_lookup else vmeta["locale"]
        sync_prof = get_language_sync_profile(locale)

        item_mode = raw_item.mode or req.mode
        item_rate = raw_item.rate_percent if raw_item.rate_percent is not None else req.rate_percent
        item_max_tempo = (
            float(raw_item.max_tempo)
            if raw_item.max_tempo is not None
            else (float(req.max_tempo) if req.max_tempo is not None else float(sync_prof["default_max_tempo"]))
        )

        target_voices = get_dual_voice_pair(primary_voice) if raw_item.dual_voice else [primary_voice]
        plans: Dict[str, List[TextChunk]] = {}
        total_chunks = 0
        for vid in target_voices:
            plan_cues = [Cue(c.index, c.start_ms, c.end_ms, c.text, vid) for c in cues]
            chs = _make_chunks(plan_cues, vid, item_mode, req.max_chars_per_chunk)
            plans[vid] = chs
            total_chunks += len(chs)

        item_id = uuid.uuid4().hex[:10]
        item_dur_ms = max((c.end_ms for c in cues), default=0)
        st = BatchItemState(
            item_id=item_id,
            locale=locale,
            lang_name=lang_lookup.get(locale, locale),
            title=_safe_filename(raw_item.title),
            voice_ids=target_voices,
            total_chunks=total_chunks,
            cue_count=len(cues),
            duration_ms=item_dur_ms,
        )
        st.mode = item_mode
        item_cfg = {
            "mode": item_mode,
            "rate_percent": int(item_rate),
            "max_tempo": item_max_tempo,
            "min_tempo": float(sync_prof.get("min_tempo", 0.90)),
            "sync_profile": sync_prof,
        }
        prepared.append((st, cues, plans, item_cfg))

    batch_id = uuid.uuid4().hex[:12]
    batch = BatchJobState(batch_id=batch_id, items=[p[0] for p in prepared])
    BATCH_JOBS[batch_id] = batch

    # ONE shared semaphore across ALL languages maximizes speed without hitting edge-tts throttles
    global_sem = asyncio.Semaphore(max(1, min(16, req.global_concurrency)))

    async def run_item(st: BatchItemState, cues: List[Cue], plans: Dict[str, List[TextChunk]], item_cfg: dict) -> None:
        st.started_at = time.perf_counter()
        st.status = "running"
        batch.publish("progress", batch.snapshot())
        item_mode = item_cfg["mode"]
        item_rate = item_cfg["rate_percent"]
        item_max_tempo = item_cfg["max_tempo"]
        item_min_tempo = item_cfg["min_tempo"]
        item_prof = item_cfg["sync_profile"]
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
                        eff_item_rate = max(-50, min(80, int(item_rate) + int(item_prof.get("native_rate_offset", 0))))
                        path, hit, lat_ms, sz = await engine.synthesize_to_file(
                            ch.text,
                            vid,
                            rate_percent=eff_item_rate,
                            pitch_hz=req.pitch_hz,
                            volume_percent=req.volume_percent,
                        )
                        st.completed_chunks += 1
                        st.total_bytes += sz
                        if hit:
                            st.cache_hits += 1
                        if batch.first_audio_ms is None:
                            batch.first_audio_ms = (time.perf_counter() - batch.started_at) * 1000.0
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

                if item_mode == "timeline":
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
                        max_tempo=item_max_tempo,
                        min_tempo=item_min_tempo,
                        target_duration_ms=locked_target_ms,
                        sync_profile=item_prof,
                    )
                else:
                    if locked_target_ms:
                        raw_out = OUTPUT_DIR / f"batch_{batch_id}_{st.item_id}_{vtag}_raw.mp3"
                        await asyncio.to_thread(concat_mp3_fast, [r["path"] for r in results], raw_out)
                        _, report = await fit_mp3_to_duration(
                            raw_out,
                            out_path,
                            locked_target_ms,
                            max_tempo=item_max_tempo,
                            min_tempo=item_min_tempo,
                            sync_profile=item_prof,
                        )
                        raw_out.unlink(missing_ok=True)
                    else:
                        await asyncio.to_thread(concat_mp3_fast, [r["path"] for r in results], out_path)
                        report = {}

                st.output_files[vid] = out_path

                # Write matching synced SRT & capture compact per-language sync report
                if vid == st.voice_ids[0]:
                    if report:
                        st.sync_summary = {
                            "mode": item_mode,
                            "rate_percent": item_rate,
                            "max_tempo_cap": round(item_max_tempo, 2),
                            "max_tempo_used": report.get("max_tempo_used", 1.0),
                            "avg_tempo_used": report.get("avg_tempo_used", 1.0),
                            "silence_trimmed_ms": report.get("silence_trimmed_ms", 0),
                            "drift_ms": report.get("drift_ms", 0),
                            "cues_overflow": report.get("cues_overflow", 0),
                        }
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
                    if mp4_out.exists():
                        st.total_bytes += mp4_out.stat().st_size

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
        await asyncio.gather(*(run_item(st, cues, plans, item_cfg) for st, cues, plans, item_cfg in prepared))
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

    source_duration_ms = max((c.end_ms for c in cues), default=0)
    total_translated_cues = 0
    total_cache_hits = 0
    total_output_bytes = 0

    for loc in targets:
        _tcues, srt_text, stats = results[loc]
        short = loc.split("-")[0]
        fname = f"{safe_stem}_{short}.srt"
        out_path = OUTPUT_DIR / f"tr_{trans_id}_{fname}"
        srt_bytes = srt_text.encode("utf-8")
        out_path.write_bytes(srt_bytes)
        files_map[loc] = (out_path, fname)
        c_hits = int(stats.get("cache_hits", 0))
        total_translated_cues += len(_tcues)
        total_cache_hits += c_hits
        total_output_bytes += len(srt_bytes)
        items_out.append(
            {
                "locale": loc,
                "lang_name": valid_locales[loc]["name"],
                "native_name": valid_locales[loc]["native_name"],
                "filename": fname,
                "cue_count": len(_tcues),
                "cache_hits": c_hits,
                "size_bytes": len(srt_bytes),
                "srt_content": srt_text,
                "download_url": f"/api/translations/{trans_id}/srt/{loc}",
            }
        )

    cache_hit_pct = (
        round((total_cache_hits / total_translated_cues) * 100, 1)
        if total_translated_cues > 0
        else 0.0
    )
    TRANSLATIONS[trans_id] = {"title": safe_stem, "files": files_map}
    return {
        "trans_id": trans_id,
        "source_locale": req.source_locale,
        "source_cues": len(cues),
        "source_duration_ms": source_duration_ms,
        "source_duration_formatted": format_duration_precise(source_duration_ms),
        "total_translated_cues": total_translated_cues,
        "total_cache_hits": total_cache_hits,
        "cache_hit_pct": cache_hit_pct,
        "total_output_bytes": total_output_bytes,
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


@app.get("/api/batch-jobs/{batch_id}/item/{item_id}/video")
async def get_batch_item_video(
    batch_id: str,
    item_id: str,
    voice: Optional[str] = Query(default=None),
) -> FileResponse:
    batch = BATCH_JOBS.get(batch_id)
    if not batch or item_id not in batch.items:
        raise HTTPException(status_code=404, detail="Batch item not found.")
    st = batch.items[item_id]
    vid = voice if (voice and voice in st.muxed_videos) else next(iter(st.muxed_videos.keys()), "")
    vp = st.muxed_videos.get(vid)
    if not vp or not vp.exists():
        raise HTTPException(status_code=404, detail="Synced MP4 not ready yet.")
    vm = get_voice_meta(vid)
    fname = f"{st.locale}_{st.title}_{vm['gender'].lower()}_{vm['name'].replace(' ', '_')}_synced.mp4"
    return FileResponse(vp, media_type="video/mp4", filename=fname, headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.get("/api/batch-jobs/{batch_id}/bundle")
async def download_batch_bundle(
    batch_id: str,
    videos_only: bool = Query(default=False),
) -> FileResponse:
    batch = BATCH_JOBS.get(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch job not found.")
    suffix = "videos_only" if videos_only else "all_languages"
    zip_path = OUTPUT_DIR / f"batch_{batch_id}_{suffix}.zip"
    dl_name = f"swarasrt_videos_{batch_id}.zip" if videos_only else f"swarasrt_batch_{batch_id}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
        for iid in batch.order:
            st = batch.items[iid]
            if not videos_only:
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
            if not videos_only and st.synced_srt_path and st.synced_srt_path.exists():
                zf.write(st.synced_srt_path, arcname=f"{st.locale}/{st.title}_synced.srt")
    return FileResponse(zip_path, media_type="application/zip", filename=dl_name)


# ---------- Free Script/SRT + Audio -> Exact-Frame Video Generator ----------

@app.post("/api/video-gen/plan")
async def api_video_gen_plan(req: VideoPlanRequest) -> dict:
    """Build an exact-frame visual scene plan from an SRT or plain text script."""
    cues: List[Cue] = []
    if req.srt_content.strip():
        cues, _ = parse_srt_summary(req.srt_content, normalize_zwnj=req.normalize_zwnj)
        if not cues:
            lines = [
                clean_subtitle_text(ln, normalize_zwnj=req.normalize_zwnj)
                for ln in req.srt_content.splitlines()
                if ln.strip()
            ]
            cursor = 0
            for idx, ln in enumerate(lines, start=1):
                est_ms = max(2500, min(10000, len(ln) * 75))
                cues.append(Cue(index=idx, start_ms=cursor, end_ms=cursor + est_ms, text=ln))
                cursor += est_ms + 250

    locked_ms = req.target_duration_ms
    if not locked_ms and req.job_id and req.job_id in JOBS:
        job = JOBS[req.job_id]
        vid = req.voice if (req.voice and req.voice in job.output_files) else job.voice
        ap = job.output_files.get(vid) or next(iter(job.output_files.values()), None)
        if ap and ap.exists():
            locked_ms = await asyncio.to_thread(get_exact_duration_ms, ap)

    if not cues and not locked_ms:
        raise HTTPException(status_code=400, detail="Provide an SRT/script or an audio duration.")

    scenes, total_frames, dur_ms = build_scene_plan(
        cues,
        total_duration_ms=locked_ms,
        num_scenes=req.num_scenes,
        fps=req.fps,
    )

    # Translate non-ASCII (e.g. Telugu/Hindi) scene snippets to English keywords for spot-on imagery
    need_en = [sc for sc in scenes if _has_non_ascii(sc.text) and len(sc.keywords.split()) < 3]
    if need_en:
        try:
            mini_cues = [
                Cue(index=sc.index, start_ms=sc.start_ms, end_ms=sc.end_ms, text=sc.text[:180])
                for sc in need_en
            ]
            en_cues, _ = await translator.translate_cues(mini_cues, "auto", "en-IN", preserve_terms=[])
            en_map = {c.index: c.text for c in en_cues}
            for sc in need_en:
                en_txt = en_map.get(sc.index, "")
                if en_txt:
                    kw = _extract_keywords(en_txt)
                    sc.keywords = kw
                    sc.prompt = f"clean editorial photograph, {kw}, modern lighting, sharp focus, no text, no watermark"
        except Exception:
            pass

    return {
        "fps": req.fps,
        "total_frames": total_frames,
        "total_duration_ms": dur_ms,
        "total_duration_formatted": format_duration_precise(dur_ms),
        "scene_count": len(scenes),
        "google_cse_configured": google_cse_configured(),
        "scenes": [s.to_dict() for s in scenes],
    }


@app.post("/api/video-gen/search-photos")
async def api_video_gen_search_photos(req: PhotoSearchRequest) -> dict:
    """Return selectable HD stock photo candidates for any scene/clip."""
    q = (req.query or "").strip()
    if not q:
        raise HTTPException(status_code=400, detail="Enter keywords to search photos.")
    items = await search_photo_candidates(
        query=q,
        resolution=req.resolution,
        pexels_key=req.pexels_key,
        pixabay_key=req.pixabay_key,
        limit=max(1, min(12, req.limit)),
    )
    return {"query": q, "count": len(items), "candidates": items}


@app.post("/api/video-gen/upload-scene-image")
async def api_video_gen_upload_scene_image(file: UploadFile = File(...)) -> dict:
    """Upload a custom image file to use inside any specific video clip."""
    ext = Path(file.filename or "image.jpg").suffix.lower() or ".jpg"
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise HTTPException(status_code=400, detail="Unsupported image format. Use JPG, PNG, or WEBP.")
    image_id = uuid.uuid4().hex[:12]
    dest = VGEN_CACHE_DIR / f"up_{image_id}{ext}"
    data = await file.read()
    if len(data) < 512:
        raise HTTPException(status_code=400, detail="Uploaded image file is empty.")
    dest.write_bytes(data)
    CUSTOM_SCENE_IMAGES[image_id] = dest
    return {
        "image_id": image_id,
        "filename": file.filename or f"custom{ext}",
        "preview_url": f"/api/video-gen/custom-image/{image_id}",
    }


@app.get("/api/video-gen/custom-image/{image_id}")
async def api_video_gen_serve_custom_image(image_id: str) -> FileResponse:
    p = CUSTOM_SCENE_IMAGES.get(image_id)
    if not p or not p.exists():
        raise HTTPException(status_code=404, detail="Custom image not found.")
    return FileResponse(p)


@app.post("/api/video-gen/render")
async def api_video_gen_render(
    scenes_json: str = Form(...),
    srt_content: str = Form(default=""),
    title: str = Form(default="swarasrt_video"),
    provider: Literal["auto", "pexels", "pixabay", "wikipedia", "openverse", "google_cse", "ai", "slides"] = Form(default="auto"),
    pexels_key: str = Form(default=""),
    pixabay_key: str = Form(default=""),
    resolution: Literal["720p", "1080p", "shorts", "square", "portrait"] = Form(default="720p"),
    fps: int = Form(default=25),
    motion: Literal["ken_burns", "static"] = Form(default="ken_burns"),
    bg_color: str = Form(default="#ffffff"),
    text_color: str = Form(default=""),
    highlight_color: str = Form(default="#2563eb"),
    highlight_style: Literal["karaoke", "phrase", "word"] = Form(default="karaoke"),
    brand_name: str = Form(default=""),
    brand_position: Literal["top_right", "top_left", "bottom_right", "none"] = Form(default="top_right"),
    thumbnail_title: str = Form(default=""),
    thumbnail_style: Literal["split", "full_bleed", "minimal_white"] = Form(default="split"),
    burn_captions: bool = Form(default=True),
    normalize_zwnj: bool = Form(default=True),
    job_id: str = Form(default=""),
    voice: str = Form(default=""),
    audio: Optional[UploadFile] = File(default=None),
) -> dict:
    """Fetch/generate relevant scene images and render an exact-frame MP4 video."""
    try:
        raw_scenes = json.loads(scenes_json)
        if not isinstance(raw_scenes, list) or not raw_scenes:
            raise ValueError("Empty scenes list")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid scenes_json: {exc}")

    fps = max(12, min(60, int(fps)))
    vgen_id = uuid.uuid4().hex[:12]
    work_dir = UPLOAD_DIR / f"vgen_{vgen_id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = _safe_filename(title)
    out_mp4 = OUTPUT_DIR / f"vgen_{vgen_id}_{safe_stem}.mp4"

    # Resolve audio track: uploaded file > active SwaraSRT job audio > silent
    audio_path: Optional[Path] = None
    if audio and audio.filename:
        a_ext = Path(audio.filename).suffix.lower() or ".mp3"
        if a_ext not in ALLOWED_AUDIO_EXTS:
            raise HTTPException(status_code=400, detail=f"Unsupported audio format '{a_ext}'.")
        audio_path = work_dir / f"input_audio{a_ext}"
        with open(audio_path, "wb") as af:
            while chunk := await audio.read(2 * 1024 * 1024):
                af.write(chunk)
        if audio_path.stat().st_size < 128:
            audio_path.unlink(missing_ok=True)
            audio_path = None
    elif job_id and job_id in JOBS:
        job = JOBS[job_id]
        vid = voice if (voice and voice in job.output_files) else job.voice
        cand = job.output_files.get(vid) or next(iter(job.output_files.values()), None)
        if cand and cand.exists():
            audio_path = cand

    # Build SceneSpec objects & lock frame counts strictly to audio duration if an audio file is present
    scenes: List[SceneSpec] = []
    for i, rs in enumerate(raw_scenes, start=1):
        s_ms = int(rs.get("start_ms", 0))
        e_ms = max(s_ms + 500, int(rs.get("end_ms", s_ms + 5000)))
        fc = max(1, int(rs.get("frame_count", round(((e_ms - s_ms) / 1000.0) * fps))))
        scenes.append(
            SceneSpec(
                index=i,
                start_ms=s_ms,
                end_ms=e_ms,
                start_frame=int(rs.get("start_frame", 0)),
                end_frame=int(rs.get("end_frame", fc)),
                frame_count=fc,
                text=str(rs.get("text", "")),
                keywords=str(rs.get("keywords", "technology education")),
                prompt=str(rs.get("prompt", "clean editorial photograph, technology, bright modern lighting, no text")),
                headline=str(rs.get("headline", "")),
                custom_image_id=str(rs.get("custom_image_id", "")),
                selected_image_url=str(rs.get("selected_image_url", "")),
                cue_count=int(rs.get("cue_count", 1)),
            )
        )

    # Parse exact subtitle cues for real word-by-word highlight timing
    sub_cues: List[Cue] = []
    if srt_content.strip():
        sub_cues, _ = parse_srt_summary(srt_content, normalize_zwnj=normalize_zwnj)
        if not sub_cues:
            lines = [
                clean_subtitle_text(ln, normalize_zwnj=normalize_zwnj)
                for ln in srt_content.splitlines()
                if ln.strip()
            ]
            cursor = 0
            for idx, ln in enumerate(lines, start=1):
                est_ms = max(2500, min(10000, len(ln) * 75))
                sub_cues.append(Cue(index=idx, start_ms=cursor, end_ms=cursor + est_ms, text=ln))
                cursor += est_ms + 250

    if audio_path and audio_path.exists():
        exact_audio_ms = await asyncio.to_thread(get_exact_duration_ms, audio_path)
        if exact_audio_ms > 500:
            target_total_frames = max(fps, round((exact_audio_ms / 1000.0) * fps))
            orig_total = max(1, sum(s.frame_count for s in scenes))
            scaled = [max(1, round((s.frame_count / orig_total) * target_total_frames)) for s in scenes]
            diff = target_total_frames - sum(scaled)
            scaled[-1] = max(1, scaled[-1] + diff)
            cur_f = 0
            for sc, fc in zip(scenes, scaled):
                sc.start_frame = cur_f
                sc.end_frame = cur_f + fc
                sc.frame_count = fc
                sc.start_ms = round((sc.start_frame / fps) * 1000)
                sc.end_ms = round((sc.end_frame / fps) * 1000)
                cur_f += fc
            if sub_cues:
                cues_end = max((c.end_ms for c in sub_cues), default=0)
                if abs(cues_end - exact_audio_ms) > 250:
                    sub_cues = scale_cues_to_duration(sub_cues, exact_audio_ms, preserve_lead_in=True)

    total_frames = sum(s.frame_count for s in scenes)
    state_rec = {
        "vgen_id": vgen_id,
        "status": "queued",
        "stage": "queued",
        "progress_pct": 0.0,
        "done_scenes": 0,
        "total_scenes": len(scenes),
        "total_frames": total_frames,
        "fps": fps,
        "cache_hits": 0,
        "first_image_ms": None,
        "out_mp4": str(out_mp4),
        "filename": f"{safe_stem}_generated.mp4",
        "thumb_filename": f"{safe_stem}_thumbnail.jpg",
        "thumbnail_path": "",
        "thumbnail_photo_path": "",
        "thumb_meta": {
            "bg_color": bg_color,
            "text_color": text_color,
            "highlight_color": highlight_color,
            "brand_name": brand_name,
            "width": 1280 if resolution in ("720p", "1080p", "square") else 1080,
            "height": 720 if resolution in ("720p", "1080p", "square") else 1920,
        },
        "scene_images": {},
        "report": None,
        "error": None,
        "subscribers": [],
        "started_at": time.perf_counter(),
    }
    VGEN_JOBS[vgen_id] = state_rec

    def publish(ev: str) -> None:
        snap = {
            k: v for k, v in state_rec.items()
            if k not in ("subscribers", "out_mp4", "scene_images", "started_at")
        }
        snap["elapsed_ms"] = (
            state_rec["report"]["elapsed_ms"]
            if state_rec["report"]
            else round((time.perf_counter() - state_rec["started_at"]) * 1000.0, 1)
        )
        msg = f"event: {ev}\ndata: {json.dumps(snap, ensure_ascii=False)}\n\n"
        for q in list(state_rec["subscribers"]):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                state_rec["subscribers"].remove(q)

    async def runner() -> None:
        state_rec["status"] = "running"
        state_rec["stage"] = "images"
        publish("progress")

        def on_prog(p: dict) -> None:
            state_rec["stage"] = p["stage"]
            state_rec["done_scenes"] = p["done_scenes"]
            state_rec["cache_hits"] = p.get("cache_hits", 0)
            if p.get("first_image_ms"):
                state_rec["first_image_ms"] = p["first_image_ms"]
            n = max(1, p["total_scenes"])
            if p["stage"] == "images":
                state_rec["progress_pct"] = round((p["done_scenes"] / n) * 45.0, 1)
            elif p["stage"] == "rendering":
                state_rec["progress_pct"] = round(45.0 + (p["done_scenes"] / n) * 45.0, 1)
            else:
                state_rec["progress_pct"] = 95.0
            publish("progress")

        try:
            report = await generate_video_from_scenes(
                scenes=scenes,
                audio_path=audio_path,
                out_mp4=out_mp4,
                work_dir=work_dir,
                cache_dir=VGEN_CACHE_DIR,
                provider=provider,
                resolution=resolution,
                fps=fps,
                motion=motion,
                bg_color=bg_color,
                text_color=text_color,
                highlight_color=highlight_color,
                highlight_style=highlight_style,
                brand_name=brand_name,
                brand_position=brand_position,
                thumbnail_title=thumbnail_title,
                thumbnail_style=thumbnail_style,
                burn_captions=burn_captions,
                cues=sub_cues if sub_cues else None,
                custom_uploads=CUSTOM_SCENE_IMAGES,
                pexels_key=pexels_key,
                pixabay_key=pixabay_key,
                on_progress=on_prog,
            )
            state_rec["scene_images"] = report.pop("scene_images", {})
            state_rec["thumbnail_path"] = report.pop("thumbnail_path", "")
            state_rec["thumbnail_photo_path"] = report.pop("thumbnail_photo_path", "")
            report["preview_url"] = f"/api/video-gen/{vgen_id}/video"
            report["download_url"] = f"/api/video-gen/{vgen_id}/video?download=true"
            report["thumbnail_url"] = f"/api/video-gen/{vgen_id}/thumbnail"
            report["thumbnail_download_url"] = f"/api/video-gen/{vgen_id}/thumbnail?download=true"
            report["thumb_filename"] = state_rec["thumb_filename"]
            report["filename"] = state_rec["filename"]
            report["scenes"] = [
                {
                    **sc.to_dict(),
                    "image_url": f"/api/video-gen/{vgen_id}/scene/{sc.index}",
                }
                for sc in scenes
            ]
            state_rec["report"] = report
            state_rec["progress_pct"] = 100.0
            state_rec["status"] = "done"
            state_rec["stage"] = "done"
            publish("done")
        except Exception as exc:
            state_rec["error"] = str(exc)
            state_rec["status"] = "error"
            state_rec["stage"] = "error"
            publish("error")

    asyncio.create_task(runner())
    return {
        "vgen_id": vgen_id,
        "status": "queued",
        "total_scenes": len(scenes),
        "total_frames": total_frames,
        "fps": fps,
    }


@app.get("/api/video-gen/{vgen_id}/events")
async def stream_video_gen_events(vgen_id: str) -> StreamingResponse:
    rec = VGEN_JOBS.get(vgen_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Video generation job not found.")
    queue: asyncio.Queue = asyncio.Queue(maxsize=128)
    rec["subscribers"].append(queue)

    async def gen():
        snap = {
            k: v for k, v in rec.items()
            if k not in ("subscribers", "out_mp4", "scene_images", "started_at")
        }
        snap["elapsed_ms"] = (
            rec["report"]["elapsed_ms"]
            if rec["report"]
            else round((time.perf_counter() - rec["started_at"]) * 1000.0, 1)
        )
        ev0 = "done" if rec["status"] == "done" else ("error" if rec["status"] == "error" else "progress")
        yield f"event: {ev0}\ndata: {json.dumps(snap, ensure_ascii=False)}\n\n"
        if rec["status"] in ("done", "error"):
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
            if queue in rec["subscribers"]:
                rec["subscribers"].remove(queue)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.get("/api/video-gen/{vgen_id}/video")
async def serve_generated_video(vgen_id: str, download: bool = Query(default=False)) -> FileResponse:
    rec = VGEN_JOBS.get(vgen_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Generated video not found.")
    p = Path(rec["out_mp4"])
    if not p.exists():
        raise HTTPException(status_code=404, detail="Generated video file missing.")
    headers = {"Content-Disposition": f'attachment; filename="{rec["filename"]}"'} if download else {}
    return FileResponse(p, media_type="video/mp4", filename=rec["filename"], headers=headers)


@app.get("/api/video-gen/{vgen_id}/scene/{scene_idx}")
async def serve_scene_image(vgen_id: str, scene_idx: int) -> FileResponse:
    rec = VGEN_JOBS.get(vgen_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Video generation job not found.")
    p_str = rec["scene_images"].get(str(scene_idx))
    if not p_str or not Path(p_str).exists():
        raise HTTPException(status_code=404, detail="Scene image not found.")
    return FileResponse(p_str, media_type="image/jpeg")


@app.get("/api/video-gen/{vgen_id}/thumbnail")
async def serve_generated_thumbnail(vgen_id: str, download: bool = Query(default=False)) -> FileResponse:
    rec = VGEN_JOBS.get(vgen_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Generated thumbnail not found.")
    tp = rec.get("thumbnail_path", "")
    if not tp or not Path(tp).exists():
        raise HTTPException(status_code=404, detail="Thumbnail file missing.")
    fname = rec.get("thumb_filename", "thumbnail.jpg")
    headers = {"Content-Disposition": f'attachment; filename="{fname}"'} if download else {}
    return FileResponse(tp, media_type="image/jpeg", filename=fname, headers=headers)


@app.post("/api/video-gen/{vgen_id}/thumbnail")
async def regenerate_generated_thumbnail(vgen_id: str, req: ThumbnailRegenRequest) -> dict:
    rec = VGEN_JOBS.get(vgen_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Video generation job not found.")
    photo_p = rec.get("thumbnail_photo_path", "")
    tp = rec.get("thumbnail_path", "")
    if not photo_p or not Path(photo_p).exists() or not tp:
        raise HTTPException(status_code=404, detail="Base photo not available for thumbnail regeneration.")

    meta = rec.get("thumb_meta", {})
    title = (req.title or (rec.get("report") or {}).get("thumbnail_title") or "Featured Video").strip()
    bg = req.bg_color if req.bg_color is not None else meta.get("bg_color", "#ffffff")
    txt = req.text_color if req.text_color is not None else meta.get("text_color", "")
    hl = req.highlight_color if req.highlight_color is not None else meta.get("highlight_color", "#facc15")
    brand = req.brand_name if req.brand_name is not None else meta.get("brand_name", "")
    tw = int(meta.get("width", 1280))
    th = int(meta.get("height", 720))

    await asyncio.to_thread(
        generate_video_thumbnail,
        Path(photo_p),
        title,
        brand,
        bg,
        txt,
        hl,
        Path(tp),
        req.style,
        tw,
        th,
    )
    if rec.get("report"):
        rec["report"]["thumbnail_title"] = title
        rec["report"]["thumbnail_style"] = req.style
    return {
        "thumbnail_url": f"/api/video-gen/{vgen_id}/thumbnail",
        "thumbnail_download_url": f"/api/video-gen/{vgen_id}/thumbnail?download=true",
        "title": title,
        "style": req.style,
    }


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
