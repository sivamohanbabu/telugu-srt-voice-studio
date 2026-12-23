"""Low-latency MP3 merging, exact-duration ffmpeg timeline sync, media probe & video muxing."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import tempfile
import wave
from array import array
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    import imageio_ffmpeg
except ImportError:
    imageio_ffmpeg = None

try:
    import numpy as np
except ImportError:
    np = None

DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
VIDEO_RES_RE = re.compile(r"Video:.*?(\d{2,5})x(\d{2,5})")
VIDEO_FPS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*fps")


def get_ffmpeg_exe() -> str | None:
    """Locate system ffmpeg or bundled imageio-ffmpeg binary."""
    system_ff = shutil.which("ffmpeg")
    if system_ff:
        return system_ff
    if imageio_ffmpeg is not None:
        try:
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and os.path.isfile(exe):
                return exe
        except Exception:
            return None
    return None


def probe_media_info(file_path: Path) -> dict:
    """Probe exact duration (ms), resolution, fps, and audio presence using ffmpeg -i."""
    ffmpeg_exe = get_ffmpeg_exe()
    if not ffmpeg_exe or not file_path.exists():
        return {
            "duration_ms": 0,
            "width": None,
            "height": None,
            "fps": None,
            "has_audio": False,
        }
    proc = subprocess.run(
        [ffmpeg_exe, "-hide_banner", "-i", str(file_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    stderr = proc.stderr or ""

    duration_ms = 0
    m_dur = DURATION_RE.search(stderr)
    if m_dur:
        h, m, s = int(m_dur.group(1)), int(m_dur.group(2)), float(m_dur.group(3))
        duration_ms = int(round((h * 3600 + m * 60 + s) * 1000))

    width = height = None
    m_res = VIDEO_RES_RE.search(stderr)
    if m_res:
        width, height = int(m_res.group(1)), int(m_res.group(2))

    fps = None
    m_fps = VIDEO_FPS_RE.search(stderr)
    if m_fps:
        try:
            fps = round(float(m_fps.group(1)), 2)
        except ValueError:
            fps = None

    has_audio = "Audio:" in stderr
    return {
        "duration_ms": duration_ms,
        "width": width,
        "height": height,
        "fps": fps,
        "has_audio": has_audio,
    }


def get_exact_duration_ms(file_path: Path) -> int:
    """Return exact audio/video duration in ms via ffmpeg, falling back to CBR MP3 estimate."""
    ffmpeg_exe = get_ffmpeg_exe()
    if ffmpeg_exe and file_path.exists():
        dur = probe_media_info(file_path)["duration_ms"]
        if dur > 0:
            return dur
    return estimate_mp3_duration_ms(file_path)


def strip_id3_tags(mp3_bytes: bytes) -> bytes:
    """Strip ID3v2 header (and trailing ID3v1 tag) so concatenated MP3 frames play cleanly."""
    data = mp3_bytes
    if len(data) >= 10 and data[:3] == b"ID3":
        size = (
            ((data[6] & 0x7F) << 21)
            | ((data[7] & 0x7F) << 14)
            | ((data[8] & 0x7F) << 7)
            | (data[9] & 0x7F)
        )
        header_len = 10 + size
        if data[5] & 0x10:
            header_len += 10
        if header_len < len(data):
            data = data[header_len:]

    if len(data) >= 128 and data[-128:-125] == b"TAG":
        data = data[:-128]
    return data


def concat_mp3_fast(segment_paths: List[Path], output_path: Path) -> Path:
    """Zero-reencode fast MP3 concatenation stripping duplicate ID3 headers."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "wb") as out:
        for i, seg in enumerate(segment_paths):
            raw = seg.read_bytes()
            if i > 0:
                raw = strip_id3_tags(raw)
            out.write(raw)
    return output_path


def estimate_mp3_duration_ms(file_path: Path) -> int:
    """Fast CBR estimate for edge-tts 48 kbps MP3 (fallback when ffmpeg unavailable)."""
    try:
        size_bytes = file_path.stat().st_size
        return int((size_bytes / 6000.0) * 1000)
    except OSError:
        return 0


def build_atempo_filter(ratio: float) -> str:
    """Build valid chained ffmpeg atempo filter string for any ratio > 0."""
    ratio = max(0.25, min(4.0, float(ratio)))
    parts: List[str] = []
    remaining = ratio
    while remaining > 2.0:
        parts.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5:
        parts.append("atempo=0.5")
        remaining /= 0.5
    parts.append(f"atempo={remaining:.4f}")
    return ",".join(parts)


def _ffprobe_duration_ms(ffmpeg_exe: str, file_path: Path) -> int:
    proc = subprocess.run(
        [ffmpeg_exe, "-hide_banner", "-i", str(file_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    m_dur = DURATION_RE.search(proc.stderr or "")
    if not m_dur:
        return 0
    h, m, s = int(m_dur.group(1)), int(m_dur.group(2)), float(m_dur.group(3))
    return int(round((h * 3600 + m * 60 + s) * 1000))


def _fit_continuous_duration_sync(
    input_mp3: Path,
    output_mp3: Path,
    ffmpeg_exe: str,
    target_duration_ms: int,
    max_tempo: float = 1.6,
    min_tempo: float = 0.72,
    sample_rate: int = 24000,
) -> Tuple[Path, dict]:
    """Adjust a continuous narration MP3 to match exact target_duration_ms (atempo + pad/trim)."""
    actual_ms = _ffprobe_duration_ms(ffmpeg_exe, input_mp3) or estimate_mp3_duration_ms(input_mp3)
    target_sec = max(0.2, target_duration_ms / 1000.0)
    tempo = 1.0
    filters: List[str] = []

    if actual_ms > 0 and target_duration_ms > 0:
        raw_ratio = actual_ms / target_duration_ms
        if raw_ratio > 1.015:
            tempo = min(max_tempo, raw_ratio)
            filters.append(build_atempo_filter(tempo))
        elif raw_ratio < 0.985 and raw_ratio >= min_tempo:
            tempo = max(min_tempo, raw_ratio)
            filters.append(build_atempo_filter(tempo))

    # Always pad or trim precisely to target_duration_ms
    filters.append(f"apad=whole_dur={target_sec:.4f}")
    filters.append(f"atrim=0:{target_sec:.4f}")

    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(input_mp3),
            "-filter:a",
            ",".join(filters),
            "-codec:a",
            "libmp3lame",
            "-b:a",
            "64k",
            "-ar",
            str(sample_rate),
            str(output_mp3),
        ],
        check=True,
        timeout=180,
    )
    out_ms = _ffprobe_duration_ms(ffmpeg_exe, output_mp3) or target_duration_ms
    return output_mp3, {
        "target_duration_ms": target_duration_ms,
        "output_duration_ms": out_ms,
        "raw_audio_ms": actual_ms,
        "drift_ms": out_ms - target_duration_ms,
        "global_tempo": round(tempo, 3),
        "cues_fitted": 0,
        "cues_overflow": 0,
        "synced_cues": [],
    }


async def fit_mp3_to_duration(
    input_mp3: Path,
    output_mp3: Path,
    target_duration_ms: int,
    *,
    max_tempo: float = 1.6,
    min_tempo: float = 0.72,
) -> Tuple[Path, dict]:
    ffmpeg_exe = get_ffmpeg_exe()
    if not ffmpeg_exe:
        shutil.copyfile(input_mp3, output_mp3)
        est = estimate_mp3_duration_ms(output_mp3)
        return output_mp3, {
            "target_duration_ms": target_duration_ms,
            "output_duration_ms": est,
            "drift_ms": est - target_duration_ms,
            "global_tempo": 1.0,
            "cues_fitted": 0,
            "cues_overflow": 0,
            "synced_cues": [],
        }
    return await asyncio.to_thread(
        _fit_continuous_duration_sync,
        input_mp3,
        output_mp3,
        ffmpeg_exe,
        target_duration_ms,
        max_tempo,
        min_tempo,
    )


def _build_timeline_sync(
    segments: List[dict],
    output_path: Path,
    ffmpeg_exe: str,
    *,
    auto_fit_tempo: bool = True,
    fit_short_cues: bool = False,
    strict_slot: bool = False,
    max_tempo: float = 1.75,
    min_tempo: float = 0.85,
    target_duration_ms: Optional[int] = None,
    sample_rate: int = 24000,
) -> Tuple[Path, dict]:
    """Assemble sample-accurate timestamp-synced MP3 locked to target_duration_ms.

    Each item in segments: {"index", "start_ms", "end_ms", "path", "text", "voice"}
    """
    if not segments:
        raise ValueError("No audio segments provided for timeline assembly.")

    segments = sorted(segments, key=lambda s: (s["start_ms"], s["index"]))
    output_path.parent.mkdir(parents=True, exist_ok=True)

    srt_end_ms = max(s["end_ms"] for s in segments)
    locked_total_ms = int(target_duration_ms) if (target_duration_ms and target_duration_ms > 0) else None
    buffer_end_ms = locked_total_ms if locked_total_ms else (srt_end_ms + 250)

    cues_fitted = 0
    cues_overflow = 0
    synced_cues: List[dict] = []

    with tempfile.TemporaryDirectory(prefix="swarasrt_tl_") as tmpdir:
        tmp = Path(tmpdir)
        decoded: List[Tuple[int, bytes]] = []
        max_actual_end_ms = buffer_end_ms

        for i, seg in enumerate(segments):
            start_ms = int(seg["start_ms"])
            end_ms = int(seg["end_ms"])
            mp3_path: Path = seg["path"]

            slot_dur_ms = max(180, end_ms - start_ms)
            if strict_slot:
                available_ms = slot_dur_ms
            elif i + 1 < len(segments):
                next_start = int(segments[i + 1]["start_ms"])
                available_ms = max(slot_dur_ms, next_start - start_ms - 40)
            elif locked_total_ms:
                available_ms = max(200, locked_total_ms - start_ms - 20)
            else:
                available_ms = slot_dur_ms + 2500

            # Never spill past locked target video duration
            if locked_total_ms:
                rem_ms = max(120, locked_total_ms - start_ms)
                available_ms = min(available_ms, rem_ms)

            actual_ms = _ffprobe_duration_ms(ffmpeg_exe, mp3_path) or estimate_mp3_duration_ms(mp3_path)
            tempo_applied = 1.0
            overflow = False
            af_filters: List[str] = []

            if auto_fit_tempo and actual_ms > available_ms > 0:
                needed = actual_ms / available_ms
                if needed > 1.02:
                    tempo_applied = min(max_tempo, needed)
                    if needed > max_tempo:
                        overflow = True
                        cues_overflow += 1
                    cues_fitted += 1
                    af_filters.append(build_atempo_filter(tempo_applied))
            elif fit_short_cues and 0 < actual_ms < slot_dur_ms * 0.92:
                needed = actual_ms / slot_dur_ms
                tempo_applied = max(min_tempo, needed)
                if tempo_applied < 0.98:
                    cues_fitted += 1
                    af_filters.append(build_atempo_filter(tempo_applied))

            wav_path = tmp / f"seg_{i:04d}.wav"
            cmd = [
                ffmpeg_exe,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(mp3_path),
            ]
            if af_filters:
                cmd += ["-filter:a", ",".join(af_filters)]
            cmd += ["-ar", str(sample_rate), "-ac", "1", "-f", "wav", str(wav_path)]
            subprocess.run(cmd, check=True, timeout=60)

            with wave.open(str(wav_path), "rb") as wf:
                raw_pcm = wf.readframes(wf.getnframes())

            seg_len_ms = int(round((len(raw_pcm) / 2) / sample_rate * 1000))
            actual_end_ms = start_ms + seg_len_ms
            if locked_total_ms:
                actual_end_ms = min(actual_end_ms, locked_total_ms)
            else:
                max_actual_end_ms = max(max_actual_end_ms, actual_end_ms + 120)

            decoded.append((start_ms, raw_pcm))
            synced_cues.append(
                {
                    "index": seg["index"],
                    "start_ms": start_ms,
                    "end_ms": max(start_ms + 80, actual_end_ms),
                    "original_end_ms": end_ms,
                    "raw_duration_ms": actual_ms,
                    "fitted_duration_ms": seg_len_ms,
                    "tempo": round(tempo_applied, 3),
                    "overflow": overflow,
                    "text": seg["text"],
                    "voice": seg["voice"],
                }
            )

        final_samples = int(round((max_actual_end_ms / 1000.0) * sample_rate))
        if final_samples <= 0:
            final_samples = sample_rate

        master_wav = tmp / "master.wav"
        if np is not None:
            mix = np.zeros(final_samples, dtype=np.int32)
            for start_ms, raw_pcm in decoded:
                if not raw_pcm:
                    continue
                offset = int(round((start_ms / 1000.0) * sample_rate))
                if offset >= final_samples:
                    continue
                seg_arr = np.frombuffer(raw_pcm, dtype=np.int16)
                end_pos = min(final_samples, offset + seg_arr.shape[0])
                count = end_pos - offset
                mix[offset:end_pos] += seg_arr[:count]
            np.clip(mix, -32768, 32767, out=mix)
            pcm_bytes = mix.astype(np.int16).tobytes()
        else:
            mix_arr = array("h", [0]) * final_samples
            for start_ms, raw_pcm in decoded:
                offset = int(round((start_ms / 1000.0) * sample_rate))
                if offset >= final_samples:
                    continue
                seg_samples = array("h")
                seg_samples.frombytes(raw_pcm)
                end_pos = min(final_samples, offset + len(seg_samples))
                for k in range(end_pos - offset):
                    val = mix_arr[offset + k] + seg_samples[k]
                    mix_arr[offset + k] = 32767 if val > 32767 else (-32768 if val < -32768 else val)
            pcm_bytes = mix_arr.tobytes()

        with wave.open(str(master_wav), "wb") as out_wf:
            out_wf.setnchannels(1)
            out_wf.setsampwidth(2)
            out_wf.setframerate(sample_rate)
            out_wf.writeframes(pcm_bytes)

        encode_cmd = [
            ffmpeg_exe,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(master_wav),
        ]
        if locked_total_ms:
            target_sec = locked_total_ms / 1000.0
            encode_cmd += ["-filter:a", f"apad=whole_dur={target_sec:.4f},atrim=0:{target_sec:.4f}"]
        encode_cmd += [
            "-codec:a",
            "libmp3lame",
            "-b:a",
            "64k",
            "-ar",
            str(sample_rate),
            str(output_path),
        ]
        subprocess.run(encode_cmd, check=True, timeout=180)

    out_ms = _ffprobe_duration_ms(ffmpeg_exe, output_path) or max_actual_end_ms
    final_target = locked_total_ms if locked_total_ms else srt_end_ms
    return output_path, {
        "target_duration_ms": final_target,
        "output_duration_ms": out_ms,
        "drift_ms": out_ms - final_target,
        "global_tempo": 1.0,
        "cues_fitted": cues_fitted,
        "cues_overflow": cues_overflow,
        "synced_cues": synced_cues,
    }


async def build_timeline_mp3(
    segments: List[dict],
    output_path: Path,
    *,
    auto_fit_tempo: bool = True,
    fit_short_cues: bool = False,
    strict_slot: bool = False,
    max_tempo: float = 1.75,
    min_tempo: float = 0.85,
    target_duration_ms: Optional[int] = None,
) -> Tuple[Path, dict]:
    """Async wrapper for exact-duration timestamp-synced MP3 assembly."""
    ffmpeg_exe = get_ffmpeg_exe()
    if not ffmpeg_exe:
        concat_mp3_fast([s["path"] for s in segments], output_path)
        est = estimate_mp3_duration_ms(output_path)
        final_target = target_duration_ms or (max(s["end_ms"] for s in segments) if segments else est)
        return output_path, {
            "target_duration_ms": final_target,
            "output_duration_ms": est,
            "drift_ms": est - final_target,
            "global_tempo": 1.0,
            "cues_fitted": 0,
            "cues_overflow": 0,
            "synced_cues": [],
        }
    return await asyncio.to_thread(
        _build_timeline_sync,
        segments,
        output_path,
        ffmpeg_exe,
        auto_fit_tempo=auto_fit_tempo,
        fit_short_cues=fit_short_cues,
        strict_slot=strict_slot,
        max_tempo=max_tempo,
        min_tempo=min_tempo,
        target_duration_ms=target_duration_ms,
    )


def _mux_video_sync(
    video_path: Path,
    voice_mp3: Path,
    output_mp4: Path,
    ffmpeg_exe: str,
    *,
    bg_volume: float = 0.0,
    target_duration_ms: Optional[int] = None,
) -> Path:
    """Instant stream-copy video muxing (-c:v copy) with optional ducked original audio bed."""
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    info = probe_media_info(video_path)
    dur_ms = target_duration_ms or info["duration_ms"]
    dur_sec = (dur_ms / 1000.0) if dur_ms > 0 else None

    cmd = [
        ffmpeg_exe,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-i",
        str(voice_mp3),
    ]

    if bg_volume > 0.005 and info["has_audio"]:
        vol = max(0.0, min(1.0, float(bg_volume)))
        fc = (
            f"[0:a]volume={vol:.3f}[bg];"
            f"[1:a]volume=1.0[vo];"
            f"[bg][vo]amix=inputs=2:duration=first:dropout_transition=0[aout]"
        )
        cmd += ["-filter_complex", fc, "-map", "0:v:0", "-map", "[aout]"]
    else:
        cmd += ["-map", "0:v:0", "-map", "1:a:0"]

    cmd += [
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
    ]
    if dur_sec:
        cmd += ["-t", f"{dur_sec:.4f}"]
    else:
        cmd += ["-shortest"]

    cmd.append(str(output_mp4))
    subprocess.run(cmd, check=True, timeout=300)
    return output_mp4


async def mux_video_with_audio(
    video_path: Path,
    voice_mp3: Path,
    output_mp4: Path,
    *,
    bg_volume: float = 0.0,
    target_duration_ms: Optional[int] = None,
) -> Path:
    ffmpeg_exe = get_ffmpeg_exe()
    if not ffmpeg_exe:
        raise RuntimeError("ffmpeg is required for video muxing.")
    return await asyncio.to_thread(
        _mux_video_sync,
        video_path,
        voice_mp3,
        output_mp4,
        ffmpeg_exe,
        bg_volume=bg_volume,
        target_duration_ms=target_duration_ms,
    )
