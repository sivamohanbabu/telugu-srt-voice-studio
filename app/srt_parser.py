"""Robust SRT parser, text normalizer, smart chunker, and serializer."""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import List, Tuple

TIMESTAMP_RE = re.compile(
    r"^\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
)
HTML_TAG_RE = re.compile(r"<[^>]+>")
ASS_TAG_RE = re.compile(r"\{\\[^}]+\}")
MULTISPACE_RE = re.compile(r"\s+")
SENTENCE_SPLIT_RE = re.compile(r"([.।?!;:\u0964\u0965]+|\s*—\s*)")
ZWNJ = "\u200c"
ZWJ = "\u200d"
BOM = "\ufeff"


@dataclass
class Cue:
    index: int
    start_ms: int
    end_ms: int
    text: str
    voice: str | None = None

    @property
    def duration_ms(self) -> int:
        return max(0, self.end_ms - self.start_ms)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["start_ts"] = ms_to_srt_timestamp(self.start_ms)
        data["end_ts"] = ms_to_srt_timestamp(self.end_ms)
        data["duration_ms"] = self.duration_ms
        return data


@dataclass
class TextChunk:
    chunk_index: int
    text: str
    start_ms: int
    end_ms: int
    cue_indices: List[int]
    voice: str | None = None


def _to_ms(hours: str, minutes: str, seconds: str, millis: str) -> int:
    ms_padded = millis.ljust(3, "0")[:3]
    return (
        int(hours) * 3_600_000
        + int(minutes) * 60_000
        + int(seconds) * 1_000
        + int(ms_padded)
    )


def ms_to_srt_timestamp(ms: int) -> str:
    ms = max(0, int(ms))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def clean_subtitle_text(
    text: str,
    *,
    strip_tags: bool = True,
    normalize_zwnj: bool = True,
) -> str:
    """Clean subtitle text while preserving all Indic/Urdu scripts and English technical terms."""
    if not text:
        return ""

    cleaned = text.replace(BOM, "")
    if strip_tags:
        cleaned = HTML_TAG_RE.sub(" ", cleaned)
        cleaned = ASS_TAG_RE.sub(" ", cleaned)

    # Replace newlines inside a single cue with spaces
    cleaned = cleaned.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")

    if normalize_zwnj:
        # Remove zero-width non-joiner between Latin/ASCII word and Indic/Urdu suffix
        # (e.g., "Platform\u200cకు" -> "Platform కు") so TTS pronounces the English
        # term and native suffix cleanly instead of dropping the English token.
        cleaned = re.sub(
            rf"([A-Za-z0-9])\s*{ZWNJ}+\s*([\u0600-\u06FF\u0900-\u0DFF])",
            r"\1 \2",
            cleaned,
        )
        cleaned = cleaned.replace(ZWNJ, "").replace(ZWJ, "")

    cleaned = MULTISPACE_RE.sub(" ", cleaned).strip()
    return cleaned


def parse_srt(content: str, *, normalize_zwnj: bool = True) -> List[Cue]:
    """Parse SRT content into structured Cue objects. Handles BOM, CRLF, missing indices."""
    normalized = content.replace(BOM, "").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n{2,}", normalized.strip())
    cues: List[Cue] = []
    auto_idx = 1

    for block in blocks:
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue

        ts_line_idx = -1
        ts_match = None
        for idx, ln in enumerate(lines[:3]):
            m = TIMESTAMP_RE.match(ln)
            if m:
                ts_line_idx = idx
                ts_match = m
                break

        if ts_match is None:
            continue

        cue_index = auto_idx
        if ts_line_idx > 0 and lines[0].isdigit():
            cue_index = int(lines[0])

        start_ms = _to_ms(*ts_match.groups()[:4])
        end_ms = _to_ms(*ts_match.groups()[4:])
        if end_ms < start_ms:
            end_ms = start_ms

        raw_text = " ".join(lines[ts_line_idx + 1 :])
        text = clean_subtitle_text(raw_text, normalize_zwnj=normalize_zwnj)
        if not text:
            continue

        cues.append(Cue(index=cue_index, start_ms=start_ms, end_ms=end_ms, text=text))
        auto_idx = cue_index + 1

    cues.sort(key=lambda c: (c.start_ms, c.index))
    return cues


def serialize_srt(cues: List[Cue]) -> str:
    """Serialize Cue objects back into a clean standard SRT file."""
    parts = []
    for i, cue in enumerate(cues, start=1):
        start_ts = ms_to_srt_timestamp(cue.start_ms)
        end_ts = ms_to_srt_timestamp(cue.end_ms)
        parts.append(f"{i}\n{start_ts} --> {end_ts}\n{cue.text.strip()}")
    return "\n\n".join(parts) + ("\n" if parts else "")


def split_long_text(text: str, max_chars: int) -> List[str]:
    """Split an overly long text segment at natural sentence/punctuation boundaries."""
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []

    tokens = SENTENCE_SPLIT_RE.split(text)
    pieces: List[str] = []
    buf = ""
    for tok in tokens:
        if not tok:
            continue
        if len(buf) + len(tok) <= max_chars:
            buf += tok
        else:
            if buf.strip():
                pieces.append(buf.strip())
            if len(tok) <= max_chars:
                buf = tok
            else:
                # Word-level fallback for very long unpunctuated spans
                words = tok.split(" ")
                wbuf = ""
                for w in words:
                    candidate = f"{wbuf} {w}".strip()
                    if len(candidate) <= max_chars:
                        wbuf = candidate
                    else:
                        if wbuf:
                            pieces.append(wbuf)
                        wbuf = w
                buf = wbuf
    if buf.strip():
        pieces.append(buf.strip())
    return pieces


def build_continuous_chunks(
    cues: List[Cue],
    *,
    default_voice: str,
    max_chars: int = 850,
    pause_split_ms: int = 2200,
) -> List[TextChunk]:
    """Group consecutive cues into optimal TTS chunks for fast parallel synthesis & natural prosody.

    Splits when:
      - adding the next cue exceeds max_chars, OR
      - the voice override changes, OR
      - there is a natural long pause (> pause_split_ms) between cues, AND
      - prefers splitting at sentence-ending punctuation for natural intonation.
    """
    chunks: List[TextChunk] = []
    current_texts: List[str] = []
    current_indices: List[int] = []
    current_len = 0
    current_voice: str | None = None
    chunk_start = 0
    chunk_end = 0
    prev_end: int | None = None

    def flush() -> None:
        nonlocal current_texts, current_indices, current_len, chunk_start, chunk_end
        if not current_texts:
            return
        joined = " ".join(current_texts).strip()
        for sub in split_long_text(joined, max_chars):
            chunks.append(
                TextChunk(
                    chunk_index=len(chunks),
                    text=sub,
                    start_ms=chunk_start,
                    end_ms=chunk_end,
                    cue_indices=list(current_indices),
                    voice=current_voice or default_voice,
                )
            )
        current_texts = []
        current_indices = []
        current_len = 0

    for cue in cues:
        eff_voice = cue.voice or default_voice
        gap_ms = (cue.start_ms - prev_end) if prev_end is not None else 0
        voice_changed = current_voice is not None and eff_voice != current_voice
        too_long = current_len > 0 and (current_len + 1 + len(cue.text) > max_chars)
        big_pause = current_len > 0 and gap_ms >= pause_split_ms

        if voice_changed or too_long or big_pause:
            flush()

        if not current_texts:
            chunk_start = cue.start_ms
            current_voice = eff_voice

        current_texts.append(cue.text)
        current_indices.append(cue.index)
        current_len += len(cue.text) + 1
        chunk_end = max(chunk_end, cue.end_ms)
        prev_end = cue.end_ms

        # Early soft-split when chunk is already substantial and lands on sentence end
        if current_len >= int(max_chars * 0.72) and cue.text.rstrip().endswith(
            (".", "?", "!", "।")
        ):
            flush()

    flush()
    return chunks


def summarize_cues(cues: List[Cue]) -> dict:
    """Compute quick statistics about a parsed SRT."""
    if not cues:
        return {
            "cue_count": 0,
            "total_chars": 0,
            "total_words": 0,
            "duration_ms": 0,
            "duration_formatted": "00:00",
        }
    total_chars = sum(len(c.text) for c in cues)
    total_words = sum(len(c.text.split()) for c in cues)
    duration_ms = max(c.end_ms for c in cues)
    mins, secs = divmod(duration_ms // 1000, 60)
    hrs, mins = divmod(mins, 60)
    fmt = f"{hrs:d}:{mins:02d}:{secs:02d}" if hrs else f"{mins:02d}:{secs:02d}"
    return {
        "cue_count": len(cues),
        "total_chars": total_chars,
        "total_words": total_words,
        "duration_ms": duration_ms,
        "duration_formatted": fmt,
    }


def parse_srt_summary(content: str, *, normalize_zwnj: bool = True) -> Tuple[List[Cue], dict]:
    cues = parse_srt(content, normalize_zwnj=normalize_zwnj)
    return cues, summarize_cues(cues)


def format_duration_precise(ms: int) -> str:
    """Format milliseconds as HH:MM:SS.mmm (or MM:SS.mmm under 1 hour)."""
    ms = max(0, int(round(ms)))
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1_000)
    if hrs:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}.{millis:03d}"
    return f"{mins:02d}:{secs:02d}.{millis:03d}"


def parse_duration_string(raw: str) -> int | None:
    """Parse duration like '08:40', '08:40.500', '00:08:40,250', or '520.5' into milliseconds."""
    s = (raw or "").strip().replace(",", ".")
    if not s:
        return None
    parts = s.split(":")
    try:
        if len(parts) == 1:
            sec = float(parts[0])
            return max(0, int(round(sec * 1000)))
        if len(parts) == 2:
            m, sec = int(parts[0]), float(parts[1])
            return max(0, int(round((m * 60 + sec) * 1000)))
        if len(parts) == 3:
            h, m, sec = int(parts[0]), int(parts[1]), float(parts[2])
            return max(0, int(round((h * 3600 + m * 60 + sec) * 1000)))
    except ValueError:
        return None
    return None


def scale_cues_to_duration(
    cues: List[Cue],
    target_duration_ms: int,
    *,
    preserve_lead_in: bool = True,
) -> List[Cue]:
    """Proportionally scale cue timestamps so the SRT spans the target video/custom duration.

    Guarantees non-negative, non-overlapping timestamps strictly within [0, target_duration_ms].
    """
    if not cues or target_duration_ms <= 0:
        return cues

    src_start = cues[0].start_ms if preserve_lead_in else 0
    src_end = max(c.end_ms for c in cues)
    if src_end <= 0:
        return cues

    # If preserving lead-in and lead-in is already >= target, fall back to full proportional scale
    if preserve_lead_in and src_start < target_duration_ms and src_end > src_start:
        src_span = src_end - src_start
        dst_span = max(1, target_duration_ms - src_start)
        scaled: List[Cue] = []
        for c in cues:
            ns = src_start + int(round(((c.start_ms - src_start) / src_span) * dst_span))
            ne = src_start + int(round(((c.end_ms - src_start) / src_span) * dst_span))
            ne = max(ns + 120, ne)
            scaled.append(Cue(index=c.index, start_ms=ns, end_ms=ne, text=c.text, voice=c.voice))
    else:
        ratio = target_duration_ms / src_end
        scaled = []
        for c in cues:
            ns = int(round(c.start_ms * ratio))
            ne = int(round(c.end_ms * ratio))
            ne = max(ns + 120, ne)
            scaled.append(Cue(index=c.index, start_ms=ns, end_ms=ne, text=c.text, voice=c.voice))

    # Clamp & enforce monotonic non-overlapping bounds
    for i, c in enumerate(scaled):
        c.start_ms = max(0, min(c.start_ms, max(0, target_duration_ms - 100)))
        c.end_ms = max(c.start_ms + 80, min(c.end_ms, target_duration_ms))
        if i > 0 and c.start_ms < scaled[i - 1].end_ms:
            c.start_ms = scaled[i - 1].end_ms
            c.end_ms = max(c.start_ms + 50, min(c.end_ms, target_duration_ms))
            if c.start_ms > c.end_ms:
                c.start_ms = c.end_ms

    return scaled


_SCRIPT_RANGES = [
    ("te-IN", 0x0C00, 0x0C7F),  # Telugu
    ("gu-IN", 0x0A80, 0x0AFF),  # Gujarati
    ("kn-IN", 0x0C80, 0x0CFF),  # Kannada
    ("ta-IN", 0x0B80, 0x0BFF),  # Tamil
    ("ml-IN", 0x0D00, 0x0D7F),  # Malayalam
    ("bn-IN", 0x0980, 0x09FF),  # Bengali
    ("ur-IN", 0x0600, 0x06FF),  # Arabic/Urdu
]

_MARATHI_MARKERS = re.compile(
    r"(आहे|आहेत|नाही|तुम्ही|आम्ही|आणि|किंवा|झाले|मध्ये|करायचे|तुमची|तुमच्या|माहिती|यामुळे|कसे)"
)


def detect_locale_from_text(text: str) -> str:
    """Detect Indian locale (one of the 10 supported *-IN codes) from Unicode script distribution."""
    if not text:
        return "en-IN"
    counts = {loc: 0 for loc, _, _ in _SCRIPT_RANGES}
    devanagari = 0
    latin = 0
    for ch in text:
        cp = ord(ch)
        if 0x0900 <= cp <= 0x097F:
            devanagari += 1
        elif (0x0041 <= cp <= 0x005A) or (0x0061 <= cp <= 0x007A):
            latin += 1
        else:
            for loc, lo, hi in _SCRIPT_RANGES:
                if lo <= cp <= hi:
                    counts[loc] += 1
                    break

    best_loc = max(counts, key=counts.get)
    best_count = counts[best_loc]
    if best_count >= devanagari and best_count >= 5:
        return best_loc
    if devanagari >= 5:
        return "mr-IN" if _MARATHI_MARKERS.search(text) else "hi-IN"
    if best_count > 0 and best_count >= latin * 0.2:
        return best_loc
    if devanagari > 0 and devanagari >= latin * 0.2:
        return "mr-IN" if _MARATHI_MARKERS.search(text) else "hi-IN"
    return "en-IN"


