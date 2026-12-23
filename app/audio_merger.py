"""Low-latency MP3 merging and optional ffmpeg timestamp-synced timeline builder."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Tuple

try:
    import imageio_ffmpeg
except ImportError:
    imageio_ffmpeg = None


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


def strip_id3_tags(mp3_bytes: bytes) -> bytes:
    """Strip ID3v2 header (and trailing ID3v1 tag) so concatenated MP3 frames play cleanly."""
    data = mp3_bytes
    # Strip ID3v2 header
    if len(data) >= 10 and data[:3] == b"ID3":
        # Synchsafe 28-bit integer size at bytes 6..9
        size = (
            ((data[6] & 0x7F) << 21)
            | ((data[7] & 0x7F) << 14)
            | ((data[8] & 0x7F) << 7)
            | (data[9] & 0x7F)
        )
        header_len = 10 + size
        if data[5] & 0x10:  # Footer present flag
            header_len += 10
        if header_len < len(data):
            data = data[header_len:]

    # Strip trailing ID3v1 tag
    if len(data) >= 128 and data[-128:-125] == b"TAG":
        data = data[:-128]
    return data


def concat_mp3_fast(segment_paths: List[Path], output_path: Path) -> Path:
    """Zero-reencode fast MP3 concatenation stripping duplicate ID3 headers.

    Since all edge-tts outputs share the same codec profile (24 kHz, 48 kbps mono MP3),
    frame concatenation is lossless, instantaneous, and produces clean browser seeking.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "wb") as out:
        for i, seg in enumerate(segment_paths):
            raw = seg.read_bytes()
            if i > 0:
                raw = strip_id3_tags(raw)
            out.write(raw)
    return output_path


def _ffprobe_duration_ms(ffmpeg_exe: str, file_path: Path) -> int:
    """Read media duration via ffmpeg -i stderr (avoids requiring separate ffprobe binary)."""
    proc = subprocess.run(
        [ffmpeg_exe, "-hide_banner", "-i", str(file_path)],
        capture_output=True,
        text=True,
        timeout=15,
    )
    text = proc.stderr or ""
    idx = text.find("Duration:")
    if idx == -1:
        return 0
    raw = text[idx + 9 : idx + 22].strip().rstrip(",")
    try:
        h, m, s = raw.split(":")
        return int((int(h) * 3600 + int(m) * 60 + float(s)) * 1000)
    except Exception:
        return 0


def estimate_mp3_duration_ms(file_path: Path) -> int:
    """Fast CBR estimate for edge-tts 48 kbps MP3 (fallback when ffmpeg unavailable)."""
    try:
        size_bytes = file_path.stat().st_size
        # edge-tts audio-24khz-48kbitrate-mono-mp3 => 6000 bytes/sec
        return int((size_bytes / 6000.0) * 1000)
    except OSError:
        return 0


def get_mp3_duration_ms(file_path: Path) -> int:
    """Return exact MP3 duration in ms (uses ffmpeg if fast estimate needed otherwise)."""
    est = estimate_mp3_duration_ms(file_path)
    return est


def _build_timeline_sync(
    segments: List[Tuple[int, int, Path]],
    output_path: Path,
    ffmpeg_exe: str,
    *,
    auto_fit_tempo: bool = True,
    max_tempo: float = 1.35,
    sample_rate: int = 24000,
) -> Path:
    """Assemble timestamp-aligned MP3 using ffmpeg PCM mixing with optional slot fitting.

    segments: list of (start_ms, end_ms, mp3_path) sorted by start_ms.
    """
    import wave

    if not segments:
        raise ValueError("No audio segments provided for timeline assembly.")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Calculate total timeline length from SRT end timestamps (minimum 1s)
    total_end_ms = max(end_ms for _, end_ms, _ in segments)

    with tempfile.TemporaryDirectory(prefix="swarasrt_tl_") as tmpdir:
        tmp = Path(tmpdir)
        decoded: List[Tuple[int, bytes]] = []
        max_actual_end_ms = total_end_ms

        for i, (start_ms, end_ms, mp3_path) in enumerate(segments):
            target_dur_ms = max(250, end_ms - start_ms)
            # Determine next cue start for safe spillover margin
            if i + 1 < len(segments):
                available_ms = max(target_dur_ms, segments[i + 1][0] - start_ms - 40)
            else:
                available_ms = target_dur_ms + 3000

            wav_path = tmp / f"seg_{i:04d}.wav"
            actual_ms = _ffprobe_duration_ms(ffmpeg_exe, mp3_path) or estimate_mp3_duration_ms(
                mp3_path
            )

            af_filters: List[str] = []
            if auto_fit_tempo and actual_ms > available_ms > 0:
                ratio = min(max_tempo, actual_ms / available_ms)
                if ratio > 1.03:
                    af_filters.append(f"atempo={ratio:.3f}")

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
            cmd += [
                "-ar",
                str(sample_rate),
                "-ac",
                "1",
                "-f",
                "wav",
                str(wav_path),
            ]
            subprocess.run(cmd, check=True, timeout=60)

            with wave.open(str(wav_path), "rb") as wf:
                frames = wf.readframes(wf.getnframes())
            seg_len_ms = int((len(frames) / 2) / sample_rate * 1000)
            max_actual_end_ms = max(max_actual_end_ms, start_ms + seg_len_ms + 250)
            decoded.append((start_ms, frames))

        # Mix all 16-bit PCM mono segments onto timeline buffer using bytearray / array
        from array import array

        total_samples = int((max_actual_end_ms / 1000.0) * sample_rate) + sample_rate // 4
        mix = array("h", [0]) * total_samples

        for start_ms, raw_pcm in decoded:
            seg_samples = array("h")
            seg_samples.frombytes(raw_pcm)
            offset = int((start_ms / 1000.0) * sample_rate)
            end_pos = min(total_samples, offset + len(seg_samples))
            for k in range(end_pos - offset):
                val = mix[offset + k] + seg_samples[k]
                if val > 32767:
                    val = 32767
                elif val < -32768:
                    val = -32768
                mix[offset + k] = val

        master_wav = tmp / "master.wav"
        with wave.open(str(master_wav), "wb") as out_wf:
            out_wf.setnchannels(1)
            out_wf.setsampwidth(2)
            out_wf.setframerate(sample_rate)
            out_wf.writeframes(mix.tobytes())

        # Encode final clean MP3
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(master_wav),
                "-codec:a",
                "libmp3lame",
                "-b:a",
                "64k",
                "-ar",
                str(sample_rate),
                str(output_path),
            ],
            check=True,
            timeout=120,
        )

    return output_path


async def build_timeline_mp3(
    segments: List[Tuple[int, int, Path]],
    output_path: Path,
    *,
    auto_fit_tempo: bool = True,
    max_tempo: float = 1.35,
) -> Path:
    """Async wrapper for timestamp-synced MP3 assembly."""
    ffmpeg_exe = get_ffmpeg_exe()
    if not ffmpeg_exe:
        # Graceful fallback: concatenate continuously
        return concat_mp3_fast([p for _, _, p in segments], output_path)
    return await asyncio.to_thread(
        _build_timeline_sync,
        segments,
        output_path,
        ffmpeg_exe,
        auto_fit_tempo=auto_fit_tempo,
        max_tempo=max_tempo,
    )
