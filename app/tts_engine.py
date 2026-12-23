"""Async low-latency Telugu TTS engine powered by edge-tts with concurrent workers & caching."""

from __future__ import annotations

import asyncio
import hashlib
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator, Callable, Dict, List, Optional

import edge_tts

from .srt_parser import TextChunk

# Verified high-quality Telugu neural voices available via edge-tts
TELUGU_VOICES: List[dict] = [
    {
        "id": "te-IN-ShrutiNeural",
        "name": "Shruti",
        "telugu_name": "శ్రుతి",
        "gender": "Female",
        "locale": "te-IN",
        "style": "Warm, clear & expressive",
        "best_for": "E-learning, narration & tutorials",
        "sample_text": "నమస్కారం! నేను శ్రుతి. మీ తెలుగు SRT ఫైల్‌ను వేగంగా మరియు సహజమైన స్వరంతో ఆడియోగా మార్చడానికి నేను సిద్ధంగా ఉన్నాను.",
    },
    {
        "id": "te-IN-MohanNeural",
        "name": "Mohan",
        "telugu_name": "మోహన్",
        "gender": "Male",
        "locale": "te-IN",
        "style": "Deep, crisp & professional",
        "best_for": "Tech courses, documentaries & explainers",
        "sample_text": "నమస్కారం! నేను మోహన్. తక్కువ లేటెన్సీతో స్పష్టమైన తెలుగు వాయిస్ ఓవర్‌ను రూపొందించడానికి నేను సిద్ధంగా ఉన్నాను.",
    },
]

VOICE_IDS = {v["id"] for v in TELUGU_VOICES}


def format_rate(rate_percent: int) -> str:
    val = max(-50, min(100, int(rate_percent)))
    return f"{val:+d}%"


def format_pitch(pitch_hz: int) -> str:
    val = max(-50, min(50, int(pitch_hz)))
    return f"{val:+d}Hz"


def format_volume(volume_percent: int) -> str:
    val = max(-50, min(50, int(volume_percent)))
    return f"{val:+d}%"


def cache_key_for(text: str, voice: str, rate: str, pitch: str, volume: str) -> str:
    payload = f"v1|{voice}|{rate}|{pitch}|{volume}|{text.strip()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


@dataclass
class SynthesisResult:
    chunk_index: int
    path: Path
    cache_hit: bool
    latency_ms: float
    size_bytes: int
    voice: str
    start_ms: int
    end_ms: int
    cue_indices: List[int] = field(default_factory=list)


class TTSEngine:
    """Concurrent edge-tts engine with content-addressed disk cache & retry/backoff."""

    def __init__(self, cache_dir: Path, max_memory_items: int = 128) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._mem_cache: Dict[str, bytes] = {}
        self._max_memory_items = max_memory_items
        self._inflight: Dict[str, asyncio.Lock] = {}

    def _cache_path(self, key: str) -> Path:
        # Shard by first 2 chars for clean filesystem scaling
        sub = self.cache_dir / key[:2]
        sub.mkdir(parents=True, exist_ok=True)
        return sub / f"{key}.mp3"

    def _remember(self, key: str, data: bytes) -> None:
        if len(data) > 512_000:  # Don't pin huge blobs in RAM
            return
        if len(self._mem_cache) >= self._max_memory_items:
            oldest = next(iter(self._mem_cache))
            self._mem_cache.pop(oldest, None)
        self._mem_cache[key] = data

    def _get_lock(self, key: str) -> asyncio.Lock:
        lock = self._inflight.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._inflight[key] = lock
        return lock

    def clear_cache(self) -> int:
        """Delete cached MP3 files and clear memory cache."""
        removed = 0
        self._mem_cache.clear()
        for p in self.cache_dir.rglob("*.mp3"):
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
        return removed

    def cache_stats(self) -> dict:
        files = list(self.cache_dir.rglob("*.mp3"))
        total_bytes = sum(f.stat().st_size for f in files if f.exists())
        return {
            "cached_segments": len(files),
            "cache_size_mb": round(total_bytes / (1024 * 1024), 2),
            "memory_entries": len(self._mem_cache),
        }

    async def synthesize_to_file(
        self,
        text: str,
        voice: str,
        *,
        rate_percent: int = 0,
        pitch_hz: int = 0,
        volume_percent: int = 0,
        retries: int = 3,
    ) -> tuple[Path, bool, float, int]:
        """Synthesize text (or return cached file). Returns (path, cache_hit, latency_ms, size_bytes)."""
        if voice not in VOICE_IDS:
            voice = TELUGU_VOICES[0]["id"]

        rate = format_rate(rate_percent)
        pitch = format_pitch(pitch_hz)
        volume = format_volume(volume_percent)
        key = cache_key_for(text, voice, rate, pitch, volume)
        path = self._cache_path(key)

        t0 = time.perf_counter()
        if path.exists() and path.stat().st_size > 200:
            return path, True, (time.perf_counter() - t0) * 1000.0, path.stat().st_size

        # Deduplicate concurrent identical requests
        lock = self._get_lock(key)
        async with lock:
            if path.exists() and path.stat().st_size > 200:
                return path, True, (time.perf_counter() - t0) * 1000.0, path.stat().st_size

            last_err: Exception | None = None
            tmp_path = path.with_suffix(".part")
            for attempt in range(retries):
                try:
                    comm = edge_tts.Communicate(
                        text=text,
                        voice=voice,
                        rate=rate,
                        pitch=pitch,
                        volume=volume,
                    )
                    buf = bytearray()
                    async for msg in comm.stream():
                        if msg.get("type") == "audio":
                            buf.extend(msg["data"])
                    if len(buf) < 128:
                        raise RuntimeError("Empty audio received from edge-tts")

                    data = bytes(buf)
                    tmp_path.write_bytes(data)
                    os.replace(tmp_path, path)
                    self._remember(key, data)
                    latency_ms = (time.perf_counter() - t0) * 1000.0
                    return path, False, latency_ms, len(data)
                except Exception as exc:
                    last_err = exc
                    if tmp_path.exists():
                        try:
                            tmp_path.unlink()
                        except OSError:
                            pass
                    if attempt + 1 < retries:
                        await asyncio.sleep(0.35 * (2**attempt))

            raise RuntimeError(f"TTS synthesis failed after {retries} attempts: {last_err}")

    async def stream_audio_bytes(
        self,
        text: str,
        voice: str,
        *,
        rate_percent: int = 0,
        pitch_hz: int = 0,
        volume_percent: int = 0,
    ) -> AsyncIterator[bytes]:
        """Yield MP3 bytes immediately for ultra-low-latency live cue preview & sample audition."""
        if voice not in VOICE_IDS:
            voice = TELUGU_VOICES[0]["id"]

        rate = format_rate(rate_percent)
        pitch = format_pitch(pitch_hz)
        volume = format_volume(volume_percent)
        key = cache_key_for(text, voice, rate, pitch, volume)

        # 1. Instant RAM hit
        cached = self._mem_cache.get(key)
        if cached:
            yield cached
            return

        # 2. Instant disk hit
        path = self._cache_path(key)
        if path.exists() and path.stat().st_size > 200:
            data = path.read_bytes()
            self._remember(key, data)
            yield data
            return

        # 3. Live pass-through streaming while populating cache
        comm = edge_tts.Communicate(
            text=text,
            voice=voice,
            rate=rate,
            pitch=pitch,
            volume=volume,
        )
        buf = bytearray()
        async for msg in comm.stream():
            if msg.get("type") == "audio":
                chunk = msg["data"]
                buf.extend(chunk)
                yield chunk

        if len(buf) >= 128:
            data = bytes(buf)
            tmp = path.with_suffix(".part")
            try:
                tmp.write_bytes(data)
                os.replace(tmp, path)
                self._remember(key, data)
            except OSError:
                pass

    async def synthesize_chunks_parallel(
        self,
        chunks: List[TextChunk],
        default_voice: str,
        *,
        concurrency: int = 6,
        rate_percent: int = 0,
        pitch_hz: int = 0,
        volume_percent: int = 0,
        on_chunk_done: Optional[Callable[[SynthesisResult, int, int], None]] = None,
    ) -> List[SynthesisResult]:
        """Synthesize many chunks concurrently using a bounded worker semaphore."""
        sem = asyncio.Semaphore(max(1, min(10, concurrency)))
        total = len(chunks)
        completed = 0
        results: List[Optional[SynthesisResult]] = [None] * total

        async def worker(ch: TextChunk) -> None:
            nonlocal completed
            async with sem:
                voice = ch.voice or default_voice
                path, hit, latency_ms, size_bytes = await self.synthesize_to_file(
                    ch.text,
                    voice,
                    rate_percent=rate_percent,
                    pitch_hz=pitch_hz,
                    volume_percent=volume_percent,
                )
                res = SynthesisResult(
                    chunk_index=ch.chunk_index,
                    path=path,
                    cache_hit=hit,
                    latency_ms=latency_ms,
                    size_bytes=size_bytes,
                    voice=voice,
                    start_ms=ch.start_ms,
                    end_ms=ch.end_ms,
                    cue_indices=ch.cue_indices,
                )
                results[ch.chunk_index] = res
                completed += 1
                if on_chunk_done is not None:
                    on_chunk_done(res, completed, total)

        await asyncio.gather(*(worker(c) for c in chunks))
        return [r for r in results if r is not None]
