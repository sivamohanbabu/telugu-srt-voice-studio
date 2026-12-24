"""Low-latency MP3 merging, silence-trimmed elastic timeline sync, media probe & video muxing."""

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


def trim_pcm_silence(
    raw_pcm: bytes,
    sample_rate: int = 24000,
    threshold: int = 220,
    pad_ms: int = 25,
    fade_ms: int = 8,
) -> Tuple[bytes, int]:
    """Trim artificial leading/trailing silence added by edge-tts while avoiding clipped edges.

    Returns (trimmed_pcm_bytes, trimmed_silence_ms).
    """
    if not raw_pcm:
        return raw_pcm, 0

    pad_samples = int(round((pad_ms / 1000.0) * sample_rate))
    fade_samples = int(round((fade_ms / 1000.0) * sample_rate))

    if np is not None:
        arr = np.frombuffer(raw_pcm, dtype=np.int16)
        orig_len = arr.shape[0]
        if orig_len == 0:
            return raw_pcm, 0
        nonzero = np.where(np.abs(arr) > threshold)[0]
        if nonzero.size == 0:
            return raw_pcm, 0
        start = max(0, int(nonzero[0]) - pad_samples)
        end = min(orig_len, int(nonzero[-1]) + 1 + pad_samples)
        trimmed = arr[start:end].astype(np.float32)
        if fade_samples > 1 and trimmed.shape[0] > fade_samples * 2:
            ramp = np.linspace(0.0, 1.0, fade_samples, dtype=np.float32)
            trimmed[:fade_samples] *= ramp
            trimmed[-fade_samples:] *= ramp[::-1]
        trimmed_ms = int(round(((orig_len - (end - start)) / sample_rate) * 1000))
        return np.clip(trimmed, -32768, 32767).astype(np.int16).tobytes(), max(0, trimmed_ms)

    # Pure-Python fallback
    samples = array("h")
    samples.frombytes(raw_pcm)
    orig_len = len(samples)
    if orig_len == 0:
        return raw_pcm, 0
    first = next((i for i, v in enumerate(samples) if abs(v) > threshold), None)
    if first is None:
        return raw_pcm, 0
    last = next((i for i in range(orig_len - 1, -1, -1) if abs(samples[i]) > threshold), orig_len - 1)
    start = max(0, first - pad_samples)
    end = min(orig_len, last + 1 + pad_samples)
    sliced = samples[start:end]
    trimmed_ms = int(round(((orig_len - len(sliced)) / sample_rate) * 1000))
    return sliced.tobytes(), max(0, trimmed_ms)


def compact_internal_silences_pcm(
    raw_pcm: bytes,
    sample_rate: int = 24000,
    threshold: int = 220,
    max_pause_ms: int = 340,
    keep_pause_ms: int = 160,
    fade_ms: int = 6,
) -> Tuple[bytes, int]:
    """Gently shorten overly long internal dead-air pauses WITHOUT changing speaking speed or pitch.

    Only invoked when a locale's sync profile explicitly enables `compact_internal_ms > 0`
    (e.g. Gujarati/English/Hindi where edge-tts injects long silent pauses). Disabled (0) for Telugu.
    """
    if not raw_pcm or max_pause_ms <= 0 or np is None:
        return raw_pcm, 0

    arr = np.frombuffer(raw_pcm, dtype=np.int16)
    orig_len = arr.shape[0]
    if orig_len < int(sample_rate * 0.4):
        return raw_pcm, 0

    win = max(1, int(sample_rate * 0.02))  # 20ms frame
    n_win = orig_len // win
    if n_win < 5:
        return raw_pcm, 0

    frames = arr[: n_win * win].reshape(n_win, win)
    silent = np.max(np.abs(frames), axis=1) <= threshold
    max_sil_wins = max(2, int(round(max_pause_ms / 20.0)))
    keep_sil_wins = max(1, int(round(keep_pause_ms / 20.0)))

    keep_chunks: List[np.ndarray] = []
    trimmed_samples = 0
    i = 0
    while i < n_win:
        if not silent[i]:
            j = i
            while j < n_win and not silent[j]:
                j += 1
            keep_chunks.append(arr[i * win : j * win])
            i = j
        else:
            j = i
            while j < n_win and silent[j]:
                j += 1
            run = j - i
            if run > max_sil_wins:
                half = max(1, keep_sil_wins // 2)
                keep_chunks.append(arr[i * win : (i + half) * win])
                rem = keep_sil_wins - half
                if rem > 0:
                    keep_chunks.append(arr[(j - rem) * win : j * win])
                trimmed_samples += (run - keep_sil_wins) * win
            else:
                keep_chunks.append(arr[i * win : j * win])
            i = j

    rem_start = n_win * win
    if rem_start < orig_len:
        keep_chunks.append(arr[rem_start:])

    if trimmed_samples == 0:
        return raw_pcm, 0

    out = np.concatenate(keep_chunks).astype(np.int16)
    trimmed_ms = int(round((trimmed_samples / sample_rate) * 1000))
    return out.tobytes(), max(0, trimmed_ms)


def _decode_mp3_to_pcm(
    ffmpeg_exe: str,
    mp3_path: Path,
    wav_path: Path,
    sample_rate: int = 24000,
    tempo: float = 1.0,
) -> bytes:
    cmd = [
        ffmpeg_exe,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(mp3_path),
    ]
    if abs(tempo - 1.0) > 0.015:
        cmd += ["-filter:a", build_atempo_filter(tempo)]
    cmd += ["-ar", str(sample_rate), "-ac", "1", "-f", "wav", str(wav_path)]
    subprocess.run(cmd, check=True, timeout=60)
    with wave.open(str(wav_path), "rb") as wf:
        return wf.readframes(wf.getnframes())


def _apply_tempo_to_pcm(
    ffmpeg_exe: str,
    pcm_bytes: bytes,
    tmp_dir: Path,
    tag: str,
    tempo: float,
    sample_rate: int = 24000,
) -> bytes:
    """Apply smooth ffmpeg atempo to an already-trimmed PCM buffer."""
    if abs(tempo - 1.0) <= 0.015 or not pcm_bytes:
        return pcm_bytes
    in_wav = tmp_dir / f"{tag}_in.wav"
    out_wav = tmp_dir / f"{tag}_out.wav"
    with wave.open(str(in_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(in_wav),
            "-filter:a",
            build_atempo_filter(tempo),
            "-ar",
            str(sample_rate),
            "-ac",
            "1",
            "-f",
            "wav",
            str(out_wav),
        ],
        check=True,
        timeout=60,
    )
    with wave.open(str(out_wav), "rb") as wf:
        out_bytes = wf.readframes(wf.getnframes())
    in_wav.unlink(missing_ok=True)
    out_wav.unlink(missing_ok=True)
    return out_bytes


def _fit_continuous_duration_sync(
    input_mp3: Path,
    output_mp3: Path,
    ffmpeg_exe: str,
    target_duration_ms: int,
    max_tempo: float = 1.35,
    min_tempo: float = 0.85,
    sample_rate: int = 24000,
    sync_profile: Optional[dict] = None,
) -> Tuple[Path, dict]:
    """Adjust a continuous narration MP3 to match exact target_duration_ms (per-locale safe)."""
    prof = sync_profile or {}
    silence_trimmed_ms = 0
    work_input = input_mp3
    tmp_ctx: Optional[tempfile.TemporaryDirectory] = None

    try:
        # Per-locale dead-air cleanup ONLY for locales with continuous_trim_edges=True
        # (Telugu te-IN & Tamil ta-IN keep continuous_trim_edges=False so they stay untouched!).
        if prof.get("continuous_trim_edges"):
            tmp_ctx = tempfile.TemporaryDirectory(prefix="swarasrt_cf_")
            tmp_dir = Path(tmp_ctx.name)
            raw_wav = tmp_dir / "raw.wav"
            raw_pcm = _decode_mp3_to_pcm(ffmpeg_exe, input_mp3, raw_wav, sample_rate=sample_rate)
            thresh = int(prof.get("trim_threshold", 220))
            pad_ms = int(prof.get("trim_pad_ms", 22))
            trimmed_pcm, edge_ms = trim_pcm_silence(
                raw_pcm, sample_rate=sample_rate, threshold=thresh, pad_ms=pad_ms
            )
            silence_trimmed_ms += edge_ms
            compact_ms = int(prof.get("continuous_compact_ms", prof.get("compact_internal_ms", 0)) or 0)
            if compact_ms > 0:
                trimmed_pcm, int_ms = compact_internal_silences_pcm(
                    trimmed_pcm,
                    sample_rate=sample_rate,
                    threshold=thresh,
                    max_pause_ms=compact_ms,
                    keep_pause_ms=max(140, compact_ms // 2),
                )
                silence_trimmed_ms += int_ms
            if silence_trimmed_ms > 80 and trimmed_pcm:
                clean_wav = tmp_dir / "clean.wav"
                with wave.open(str(clean_wav), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(sample_rate)
                    wf.writeframes(trimmed_pcm)
                work_input = clean_wav

        actual_ms = _ffprobe_duration_ms(ffmpeg_exe, work_input) or estimate_mp3_duration_ms(work_input)
        target_sec = max(0.2, target_duration_ms / 1000.0)
        tempo = 1.0
        filters: List[str] = []

        eff_max_tempo = float(max_tempo)
        if prof.get("continuous_trim_edges") and actual_ms > target_duration_ms > 0:
            # Allow slightly more headroom only if STILL overflowing after dead-air compaction
            # so slower voices like Gujarati finish cleanly instead of cutting off mid-sentence.
            raw_ratio = actual_ms / target_duration_ms
            if raw_ratio > eff_max_tempo:
                eff_max_tempo = min(1.55, max(eff_max_tempo, raw_ratio))

        if actual_ms > 0 and target_duration_ms > 0:
            raw_ratio = actual_ms / target_duration_ms
            if raw_ratio > 1.015:
                tempo = min(eff_max_tempo, raw_ratio)
                filters.append(build_atempo_filter(tempo))
            elif raw_ratio < 0.985 and raw_ratio >= min_tempo:
                tempo = max(min_tempo, raw_ratio)
                filters.append(build_atempo_filter(tempo))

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
                str(work_input),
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
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()

    out_ms = _ffprobe_duration_ms(ffmpeg_exe, output_mp3) or target_duration_ms
    return output_mp3, {
        "target_duration_ms": target_duration_ms,
        "output_duration_ms": out_ms,
        "raw_audio_ms": actual_ms + silence_trimmed_ms,
        "clean_audio_ms": actual_ms,
        "drift_ms": out_ms - target_duration_ms,
        "global_tempo": round(tempo, 3),
        "max_tempo_used": round(tempo, 3),
        "avg_tempo_used": round(tempo, 3),
        "silence_trimmed_ms": silence_trimmed_ms,
        "cues_fitted": 0,
        "cues_overflow": 1 if (actual_ms > target_duration_ms * eff_max_tempo * 1.02) else 0,
        "synced_cues": [],
    }


async def fit_mp3_to_duration(
    input_mp3: Path,
    output_mp3: Path,
    target_duration_ms: int,
    *,
    max_tempo: float = 1.35,
    min_tempo: float = 0.85,
    sync_profile: Optional[dict] = None,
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
            "max_tempo_used": 1.0,
            "avg_tempo_used": 1.0,
            "silence_trimmed_ms": 0,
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
        24000,
        sync_profile,
    )


def _build_phrase_groups(items: List[dict], split_gap_ms: int = 1000) -> List[List[dict]]:
    """Group consecutive cues separated by short pauses so tempo stays smooth & uniform."""
    if not items:
        return []
    groups: List[List[dict]] = [[items[0]]]
    for prev, cur in zip(items, items[1:]):
        gap = cur["start_ms"] - prev["end_ms"]
        if gap >= split_gap_ms:
            groups.append([cur])
        else:
            groups[-1].append(cur)
    return groups


def _build_timeline_sync(
    segments: List[dict],
    output_path: Path,
    ffmpeg_exe: str,
    *,
    auto_fit_tempo: bool = True,
    fit_short_cues: bool = False,
    strict_slot: bool = False,
    max_tempo: float = 1.32,
    min_tempo: float = 0.90,
    target_duration_ms: Optional[int] = None,
    sample_rate: int = 24000,
    sync_profile: Optional[dict] = None,
) -> Tuple[Path, dict]:
    """Assemble natural, silence-trimmed, elastic-synced MP3 locked to target_duration_ms.

    Why this sounds dramatically better than naive per-cue tempo fitting:
      1. Trims artificial dead air edge-tts adds per locale profile (without touching Telugu!).
      2. Optionally compacts long internal dead-air pauses ONLY on locales whose profile sets
         `compact_internal_ms > 0` (e.g. Gujarati/English/Hindi), keeping speech speed natural.
      3. In elastic mode (default, strict_slot=False), groups consecutive cues separated by
         < split_gap_ms and guarantees strictly non-overlapping placement (zero negative gaps!).
    """
    if not segments:
        raise ValueError("No audio segments provided for timeline assembly.")

    prof = sync_profile or {}
    trim_threshold = int(prof.get("trim_threshold", 220))
    trim_pad_ms = int(prof.get("trim_pad_ms", 25))
    compact_internal_ms = int(prof.get("compact_internal_ms", 0) or 0)
    split_gap_ms = int(prof.get("split_gap_ms", 1000))
    min_gap_ms = int(prof.get("min_gap_ms", 40))
    max_borrow_ms = int(prof.get("max_borrow_ms", 1400))

    segments = sorted(segments, key=lambda s: (s["start_ms"], s["index"]))
    output_path.parent.mkdir(parents=True, exist_ok=True)

    srt_end_ms = max(s["end_ms"] for s in segments)
    locked_total_ms = int(target_duration_ms) if (target_duration_ms and target_duration_ms > 0) else None
    buffer_end_ms = locked_total_ms if locked_total_ms else (srt_end_ms + 250)

    cues_fitted = 0
    cues_overflow = 0
    silence_trimmed_total_ms = 0
    synced_cues: List[dict] = []
    placed_pcm: List[Tuple[int, bytes]] = []
    tempos_used: List[float] = []
    max_actual_end_ms = buffer_end_ms

    with tempfile.TemporaryDirectory(prefix="swarasrt_tl_") as tmpdir:
        tmp = Path(tmpdir)

        # Step 1: Decode and trim dead leading/trailing silence (per-locale calibrated)
        decoded_items: List[dict] = []
        for i, seg in enumerate(segments):
            wav_path = tmp / f"raw_{i:04d}.wav"
            raw_pcm = _decode_mp3_to_pcm(ffmpeg_exe, seg["path"], wav_path, sample_rate=sample_rate)
            raw_ms = int(round((len(raw_pcm) / 2) / sample_rate * 1000))
            trimmed_pcm, trimmed_ms = trim_pcm_silence(
                raw_pcm,
                sample_rate=sample_rate,
                threshold=trim_threshold,
                pad_ms=trim_pad_ms,
            )
            silence_trimmed_total_ms += trimmed_ms
            if compact_internal_ms > 0:
                trimmed_pcm, int_trimmed_ms = compact_internal_silences_pcm(
                    trimmed_pcm,
                    sample_rate=sample_rate,
                    threshold=trim_threshold,
                    max_pause_ms=compact_internal_ms,
                    keep_pause_ms=max(140, compact_internal_ms // 2),
                )
                silence_trimmed_total_ms += int_trimmed_ms
            speech_ms = int(round((len(trimmed_pcm) / 2) / sample_rate * 1000))
            decoded_items.append(
                {
                    **seg,
                    "order": i,
                    "pcm": trimmed_pcm,
                    "raw_ms": raw_ms,
                    "speech_ms": speech_ms,
                }
            )
            wav_path.unlink(missing_ok=True)

        # Step 2A: Strict per-cue mode (hard cue end times)
        if strict_slot:
            for i, item in enumerate(decoded_items):
                start_ms = int(item["start_ms"])
                end_ms = int(item["end_ms"])
                slot_dur_ms = max(180, end_ms - start_ms)
                available_ms = (
                    min(slot_dur_ms, max(120, locked_total_ms - start_ms))
                    if locked_total_ms
                    else slot_dur_ms
                )
                speech_ms = item["speech_ms"]
                tempo_applied = 1.0
                overflow = False

                if auto_fit_tempo and speech_ms > available_ms > 0:
                    needed = speech_ms / available_ms
                    if needed > 1.02:
                        tempo_applied = min(max_tempo, needed)
                        if needed > max_tempo:
                            overflow = True
                            cues_overflow += 1
                        cues_fitted += 1
                elif fit_short_cues and 0 < speech_ms < slot_dur_ms * 0.90:
                    tempo_applied = max(min_tempo, speech_ms / slot_dur_ms)
                    if tempo_applied < 0.98:
                        cues_fitted += 1

                final_pcm = _apply_tempo_to_pcm(
                    ffmpeg_exe, item["pcm"], tmp, f"s_{i:04d}", tempo_applied, sample_rate
                )
                final_ms = int(round((len(final_pcm) / 2) / sample_rate * 1000))
                actual_end_ms = min(start_ms + final_ms, locked_total_ms) if locked_total_ms else (start_ms + final_ms)
                max_actual_end_ms = max(max_actual_end_ms, actual_end_ms + 100)
                placed_pcm.append((start_ms, final_pcm))
                tempos_used.append(tempo_applied)
                synced_cues.append(
                    {
                        "index": item["index"],
                        "start_ms": start_ms,
                        "end_ms": max(start_ms + 80, actual_end_ms),
                        "original_end_ms": end_ms,
                        "raw_duration_ms": item["raw_ms"],
                        "fitted_duration_ms": final_ms,
                        "tempo": round(tempo_applied, 3),
                        "overflow": overflow,
                        "text": item["text"],
                        "voice": item["voice"],
                    }
                )
        else:
            # Step 2B: Elastic phrase-group sync (smooth natural cadence, ZERO overlaps!)
            groups = _build_phrase_groups(decoded_items, split_gap_ms=split_gap_ms)
            prev_group_end_ms = 0

            for g_idx, grp in enumerate(groups):
                # Enforce non-overlapping start relative to previous phrase group's actual end
                raw_group_start_ms = int(grp[0]["start_ms"])
                group_start_ms = (
                    max(raw_group_start_ms, prev_group_end_ms + min_gap_ms)
                    if g_idx > 0
                    else raw_group_start_ms
                )
                if g_idx + 1 < len(groups):
                    next_start_ms = int(groups[g_idx + 1][0]["start_ms"])
                    group_end_limit_ms = max(group_start_ms + 250, next_start_ms - min_gap_ms)
                elif locked_total_ms:
                    group_end_limit_ms = max(group_start_ms + 250, locked_total_ms - 20)
                else:
                    group_end_limit_ms = max(int(grp[-1]["end_ms"]) + 2000, group_start_ms + sum(x["speech_ms"] for x in grp) + 1000)

                if locked_total_ms:
                    group_end_limit_ms = min(group_end_limit_ms, locked_total_ms - 10)

                total_speech_ms = sum(x["speech_ms"] for x in grp)
                # Natural micro-pauses between consecutive cues in the same phrase
                inter_gaps = [
                    max(0, min(int(grp[k + 1]["start_ms"]) - int(grp[k]["end_ms"]), 180))
                    for k in range(len(grp) - 1)
                ]
                breath_total_ms = sum(inter_gaps)
                avail_ms = max(250, group_end_limit_ms - group_start_ms)

                # If speech fits naturally with original gaps, keep pure 1.00x!
                if total_speech_ms + breath_total_ms <= avail_ms:
                    group_tempo = 1.0
                    effective_start_ms = group_start_ms
                    effective_gaps = inter_gaps
                else:
                    # First compress inter-cue gaps gently (to a soft breath >= min_gap_ms)
                    tight_gaps = [min(g, 60) if g > min_gap_ms else min_gap_ms for g in inter_gaps]
                    tight_breath = sum(tight_gaps)
                    needed_speech_ms = total_speech_ms + tight_breath

                    effective_start_ms = group_start_ms
                    # If still tight AND preceded by a big silent gap (>700ms), gently pull start earlier
                    # (never earlier than prev_group_end_ms + min_gap_ms so cues NEVER overlap!)
                    earliest_allowed = (prev_group_end_ms + min_gap_ms) if g_idx > 0 else 0
                    idle_before_ms = max(0, group_start_ms - prev_group_end_ms - 350)
                    if auto_fit_tempo and needed_speech_ms > avail_ms and idle_before_ms > 250:
                        shortfall_ms = needed_speech_ms - avail_ms
                        borrow_ms = min(shortfall_ms, int(idle_before_ms * 0.6), max_borrow_ms)
                        effective_start_ms = max(earliest_allowed, group_start_ms - borrow_ms)
                        avail_ms = max(250, group_end_limit_ms - effective_start_ms)

                    # Now compute ONE smooth uniform tempo across the entire phrase group
                    eff_avail_for_speech = max(200, avail_ms - tight_breath)
                    if auto_fit_tempo and total_speech_ms > eff_avail_for_speech:
                        raw_ratio = total_speech_ms / eff_avail_for_speech
                        group_tempo = min(max_tempo, max(1.0, raw_ratio))
                    else:
                        group_tempo = 1.0
                    effective_gaps = tight_gaps

                # Place every cue smoothly inside the group
                cursor_ms = effective_start_ms
                for k, item in enumerate(grp):
                    # When group_tempo == 1.0 and cue's original start is later than cursor, honor original SRT start!
                    if group_tempo == 1.0 and int(item["start_ms"]) > cursor_ms:
                        cursor_ms = int(item["start_ms"])

                    overflow = False
                    if group_tempo > 1.02:
                        cues_fitted += 1
                    needed_check = (total_speech_ms / max(200, avail_ms - sum(effective_gaps))) if auto_fit_tempo else 1.0
                    if needed_check > max_tempo:
                        overflow = True
                        cues_overflow += 1

                    final_pcm = _apply_tempo_to_pcm(
                        ffmpeg_exe,
                        item["pcm"],
                        tmp,
                        f"g{g_idx}_{k}",
                        group_tempo,
                        sample_rate,
                    )
                    final_ms = int(round((len(final_pcm) / 2) / sample_rate * 1000))
                    cue_start = cursor_ms
                    cue_end = cue_start + final_ms
                    if locked_total_ms and cue_end > locked_total_ms:
                        cue_end = locked_total_ms
                    max_actual_end_ms = max(max_actual_end_ms, cue_end + 80)

                    placed_pcm.append((cue_start, final_pcm))
                    tempos_used.append(group_tempo)
                    synced_cues.append(
                        {
                            "index": item["index"],
                            "start_ms": cue_start,
                            "end_ms": max(cue_start + 80, cue_end),
                            "original_end_ms": int(item["end_ms"]),
                            "raw_duration_ms": item["raw_ms"],
                            "fitted_duration_ms": final_ms,
                            "tempo": round(group_tempo, 3),
                            "overflow": overflow,
                            "text": item["text"],
                            "voice": item["voice"],
                        }
                    )

                    gap_after = effective_gaps[k] if k < len(effective_gaps) else 0
                    cursor_ms = cue_end + gap_after

                prev_group_end_ms = cursor_ms

        final_samples = int(round((max_actual_end_ms / 1000.0) * sample_rate))
        if final_samples <= 0:
            final_samples = sample_rate

        master_wav = tmp / "master.wav"
        if np is not None:
            mix = np.zeros(final_samples, dtype=np.int32)
            for start_ms, raw_pcm in placed_pcm:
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
            for start_ms, raw_pcm in placed_pcm:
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
    max_t = round(max(tempos_used), 3) if tempos_used else 1.0
    avg_t = round(sum(tempos_used) / len(tempos_used), 3) if tempos_used else 1.0
    return output_path, {
        "target_duration_ms": final_target,
        "output_duration_ms": out_ms,
        "drift_ms": out_ms - final_target,
        "global_tempo": 1.0,
        "max_tempo_used": max_t,
        "avg_tempo_used": avg_t,
        "silence_trimmed_ms": silence_trimmed_total_ms,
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
    max_tempo: float = 1.32,
    min_tempo: float = 0.90,
    target_duration_ms: Optional[int] = None,
    sync_profile: Optional[dict] = None,
) -> Tuple[Path, dict]:
    """Async wrapper for natural silence-trimmed elastic timestamp-synced MP3 assembly."""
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
            "max_tempo_used": 1.0,
            "avg_tempo_used": 1.0,
            "silence_trimmed_ms": 0,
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
        sync_profile=sync_profile,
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


def _embed_audio_sync(
    video_path: Path,
    audio_path: Path,
    output_mp4: Path,
    ffmpeg_exe: str,
    *,
    fit_mode: str = "pad_trim",
    bg_volume: float = 0.0,
    new_volume: float = 1.0,
) -> Tuple[Path, dict]:
    """Embed any audio file into any video file via instant -c:v copy muxing."""
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    v_info = probe_media_info(video_path)
    a_info = probe_media_info(audio_path)
    v_ms = v_info["duration_ms"]
    a_ms = a_info["duration_ms"]
    if v_ms <= 0:
        raise ValueError("Could not determine video duration.")
    if a_ms <= 0:
        raise ValueError("Could not determine audio duration.")

    v_sec = v_ms / 1000.0
    bg_vol = max(0.0, min(1.0, float(bg_volume)))
    new_vol = max(0.1, min(2.0, float(new_volume)))
    tempo_used = 1.0

    new_chain: List[str] = [f"volume={new_vol:.3f}"]
    if fit_mode == "atempo" and a_ms > 0 and v_ms > 0:
        ratio = a_ms / v_ms
        if abs(ratio - 1.0) > 0.015:
            tempo_used = max(0.6, min(1.8, ratio))
            new_chain.append(build_atempo_filter(tempo_used))
        new_chain.append(f"apad=whole_dur={v_sec:.4f}")
        new_chain.append(f"atrim=0:{v_sec:.4f}")
    elif fit_mode == "pad_trim":
        new_chain.append(f"apad=whole_dur={v_sec:.4f}")
        new_chain.append(f"atrim=0:{v_sec:.4f}")

    cmd = [
        ffmpeg_exe,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-i",
        str(audio_path),
    ]

    vo_filter = ",".join(new_chain)
    if bg_vol > 0.005 and v_info["has_audio"]:
        dur_mode = "shortest" if fit_mode == "shortest" else "first"
        fc = (
            f"[0:a]volume={bg_vol:.3f}[bg];"
            f"[1:a]{vo_filter}[vo];"
            f"[bg][vo]amix=inputs=2:duration={dur_mode}:dropout_transition=0[aout]"
        )
        cmd += ["-filter_complex", fc, "-map", "0:v:0", "-map", "[aout]"]
    else:
        fc = f"[1:a]{vo_filter}[aout]"
        cmd += ["-filter_complex", fc, "-map", "0:v:0", "-map", "[aout]"]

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
    if fit_mode == "shortest":
        cmd += ["-shortest"]
    else:
        cmd += ["-t", f"{v_sec:.4f}"]

    cmd.append(str(output_mp4))
    subprocess.run(cmd, check=True, timeout=300)

    out_info = probe_media_info(output_mp4)
    return output_mp4, {
        "video_duration_ms": v_ms,
        "audio_duration_ms": a_ms,
        "output_duration_ms": out_info["duration_ms"] or v_ms,
        "drift_ms": (out_info["duration_ms"] or v_ms) - v_ms,
        "tempo_used": round(tempo_used, 3),
        "fit_mode": fit_mode,
        "bg_volume": bg_vol,
        "new_volume": new_vol,
        "width": out_info.get("width") or v_info.get("width"),
        "height": out_info.get("height") or v_info.get("height"),
        "output_bytes": output_mp4.stat().st_size,
    }


async def embed_audio_into_video(
    video_path: Path,
    audio_path: Path,
    output_mp4: Path,
    *,
    fit_mode: str = "pad_trim",
    bg_volume: float = 0.0,
    new_volume: float = 1.0,
) -> Tuple[Path, dict]:
    ffmpeg_exe = get_ffmpeg_exe()
    if not ffmpeg_exe:
        raise RuntimeError("ffmpeg is required to embed audio into video.")
    return await asyncio.to_thread(
        _embed_audio_sync,
        video_path,
        audio_path,
        output_mp4,
        ffmpeg_exe,
        fit_mode=fit_mode,
        bg_volume=bg_volume,
        new_volume=new_volume,
    )
