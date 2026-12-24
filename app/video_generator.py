"""YouTube-Quality Script/SRT + Audio -> Exact-Frame MP4 Video Generator for SwaraSRT.

Features:
  - Rock-steady, YouTube-quality subtitles (ZERO bouncing/up-and-down jitter!)
  - Active WORD-BY-WORD highlighting with user-selectable pill background color
  - User-selectable video background color (White #FFFFFF default, or any custom hex)
  - User-selectable brand name watermark (Top Right / Top Left / Bottom Right / Hidden)
  - ZERO scene numbers or frame watermarks inside the rendered video
  - Universal social-media presets: 16:9 YouTube (1080p/720p), 9:16 Reels/Shorts/TikTok,
    1:1 Instagram/LinkedIn Square, 4:5 Instagram Portrait Feed (H.264 + yuv420p + AAC + faststart)
  - Real relevant web images via ZERO-KEY Wikipedia PageImages + Openverse CC APIs,
    optional official Google Custom Search JSON API (GOOGLE_CSE_API_KEY + GOOGLE_CSE_ID),
    optional best-effort Pollinations.ai, and clean minimal graphic fallback.
  - Exact integer frame alignment: sum(scene.frame_count) == round(duration_s * fps).
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import math
import os
import re
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import quote

import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

from .audio_merger import get_ffmpeg_exe, probe_media_info
from .srt_parser import Cue, format_duration_precise

OPENVERSE_API = "https://api.openverse.org/v1/images/"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
PEXELS_API = "https://api.pexels.com/v1/search"
PIXABAY_API = "https://pixabay.com/api/"
GOOGLE_CSE_API = "https://customsearch.googleapis.com/customsearch/v1"
POLLINATIONS_API = "https://image.pollinations.ai/prompt/"
USER_AGENT = "SwaraSRTStudio/3.2 (https://github.com/sivamohanbabu/telugu-srt-voice-studio) httpx"

STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "into", "your", "their",
    "there", "about", "which", "when", "what", "where", "while", "have", "has",
    "will", "would", "could", "should", "been", "being", "were", "also", "very",
    "more", "most", "some", "many", "such", "than", "then", "them", "they",
    "here", "just", "like", "over", "each", "make", "made", "only", "can", "are",
    "but", "not", "all", "our", "out", "you", "who", "how", "why", "its", "his",
    "her", "one", "two", "new", "use", "uses", "using", "used", "even", "much", "every",
    "across", "today", "now", "well", "good", "help", "helps", "helping", "better",
    "faster", "smart", "create", "creates", "tools", "tool", "connect", "connects",
    "future", "analyze", "build", "builds", "world", "worldwide", "real", "modern",
    "digital", "interactive", "care", "child", "children", "learn", "learning",
    "lessons", "lesson", "project", "projects", "people", "work", "ways", "things",
    "need", "gives", "show", "shows", "become", "becomes", "around", "through",
    "within", "during", "between", "great", "best", "easy", "fast", "high", "low",
    "telugu", "hindi", "tamil", "kannada", "malayalam", "bengali", "marathi",
    "gujarati", "urdu", "english", "india", "indian", "native", "language", "languages",
}

VISUAL_BIGRAMS = [
    "artificial intelligence", "machine learning", "deep learning", "neural network",
    "medical imaging", "computer vision", "computer science", "computer lab",
    "data science", "data center", "cloud computing", "quantum computing",
    "cyber security", "software engineering", "operating system", "open source",
    "linux kernel", "virtual reality", "augmented reality", "solar energy",
    "renewable energy", "electric vehicle", "climate change", "space exploration",
    "stock market", "digital marketing", "online education", "smart classroom",
    "blood pressure", "heart disease", "brain scan", "cancer research",
    "genetic engineering", "agricultural technology", "smart city", "supply chain",
    "natural language", "voice assistant", "robotic surgery", "autonomous vehicle",
    "high speed", "wireless network", "optical fiber", "blockchain technology",
    "education technology", "interactive whiteboard", "medical scan", "mri scan",
]

JUNK_IMAGE_TERMS = (
    "logo", "icon", "flag", "coat of arms", "coat_of_arms", "emblem", "seal",
    "stamp", "signature", "diagram", "chart", "graph", "flowchart", "schematic",
    "map", "poster", "checklist", "worksheet", "invoice", "screenshot",
    "infographic", "symbol", "badge", "banner", "commons-logo", "wikimedia-logo",
    "wikipedia-logo", "disambig", "brochure", "newspaper", "book cover",
)
_JUNK_RX = re.compile(
    r"(?:^|[^a-z0-9])(" + "|".join(re.escape(t) for t in JUNK_IMAGE_TERMS) + r")(?:$|[^a-z0-9])",
    re.IGNORECASE,
)

RESOLUTIONS: Dict[str, Tuple[int, int]] = {
    "720p": (1280, 720),       # 16:9 YouTube HD
    "1080p": (1920, 1080),     # 16:9 YouTube / LinkedIn Full HD
    "shorts": (1080, 1920),    # 9:16 Reels / Shorts / TikTok
    "square": (1080, 1080),    # 1:1 Instagram / LinkedIn Square
    "portrait": (1080, 1350),  # 4:5 Instagram Portrait Feed
}


@dataclass
class SceneSpec:
    index: int
    start_ms: int
    end_ms: int
    start_frame: int
    end_frame: int
    frame_count: int
    text: str
    keywords: str
    prompt: str
    headline: str = ""
    custom_image_id: str = ""
    selected_image_url: str = ""
    cue_count: int = 1
    provider_used: str = ""
    cache_hit: bool = False
    image_bytes: int = 0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["start_formatted"] = format_duration_precise(self.start_ms)
        d["end_formatted"] = format_duration_precise(self.end_ms)
        d["duration_ms"] = max(0, self.end_ms - self.start_ms)
        return d


def google_cse_configured() -> bool:
    return bool(os.getenv("GOOGLE_CSE_API_KEY", "").strip() and os.getenv("GOOGLE_CSE_ID", "").strip())


def _has_non_ascii(text: str) -> bool:
    return any(ord(ch) > 127 for ch in text)


def _parse_hex_color(value: str, fallback: Tuple[int, int, int]) -> Tuple[int, int, int]:
    s = (value or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return fallback


def _relative_luminance(rgb: Tuple[int, int, int]) -> float:
    return (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255.0


def _contrast_text_color(bg_rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
    return (9, 9, 11) if _relative_luminance(bg_rgb) > 0.58 else (255, 255, 255)


def _extract_keywords(english_text: str, max_words: int = 2) -> str:
    """Extract the most specific, visually searchable topic concept/keywords."""
    lower = (english_text or "").lower()
    # 1. Highest precision: match concrete domain bigrams first
    for bg in VISUAL_BIGRAMS:
        if bg in lower:
            return bg

    # 2. Fallback: select top concrete nouns (skip verbs/fillers/generic adjectives)
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", lower)
    seen = set()
    candidates: List[str] = []
    for w in tokens:
        if w in STOPWORDS or w in seen:
            continue
        # Skip common English verb/adverb endings unless it's a strong noun
        if w.endswith(("ing", "ly", "ize", "ise")) and len(w) > 6 and w not in {"imaging", "learning", "teaching", "coding", "gaming", "mining", "farming", "nursing", "building", "computing", "engineering", "training", "marketing", "banking", "cooking"}:
            continue
        seen.add(w)
        candidates.append(w)

    if not candidates:
        return "technology classroom"

    # Prefer longer specific nouns (e.g., 'microscope', 'hospital', 'classroom', 'computers')
    picked = sorted(candidates[:6], key=lambda x: (-min(len(x), 12), candidates.index(x)))[:max_words]
    # Keep original sentence order among the picked words for natural search phrasing
    picked.sort(key=lambda x: candidates.index(x))
    return " ".join(picked)


def build_scene_plan(
    cues: List[Cue],
    total_duration_ms: Optional[int] = None,
    num_scenes: int = 0,
    fps: int = 25,
) -> Tuple[List[SceneSpec], int, int]:
    """Group cues into exact-frame visual scenes summing to round(total_duration_ms/1000 * fps)."""
    fps = max(12, min(60, int(fps)))
    if not cues:
        dur_ms = int(total_duration_ms or 10_000)
        cues = [Cue(index=1, start_ms=0, end_ms=dur_ms, text="Visual story")]

    srt_end = max(c.end_ms for c in cues)
    dur_ms = max(1000, int(total_duration_ms or srt_end))
    total_frames = max(fps, round((dur_ms / 1000.0) * fps))

    if num_scenes <= 0:
        num_scenes = max(3, min(12, round(dur_ms / 18_000)))
    num_scenes = max(1, min(20, int(num_scenes)))
    num_scenes = min(num_scenes, max(1, dur_ms // 1000))

    raw_frames = [total_frames // num_scenes] * num_scenes
    remainder = total_frames - sum(raw_frames)
    for i in range(remainder):
        raw_frames[i] += 1

    scenes: List[SceneSpec] = []
    f_cursor = 0
    for i in range(num_scenes):
        fc = raw_frames[i]
        s_frame = f_cursor
        e_frame = f_cursor + fc
        f_cursor = e_frame

        s_ms = round((s_frame / fps) * 1000)
        e_ms = dur_ms if i == num_scenes - 1 else round((e_frame / fps) * 1000)

        matched = [
            c for c in cues
            if s_ms <= ((c.start_ms + c.end_ms) / 2.0) < e_ms
            or (i == num_scenes - 1 and s_ms <= ((c.start_ms + c.end_ms) / 2.0) <= e_ms)
        ]
        if not matched:
            mid = (s_ms + e_ms) / 2.0
            nearest = min(cues, key=lambda c: abs(((c.start_ms + c.end_ms) / 2.0) - mid))
            matched = [nearest]

        combined_text = " ".join(c.text.strip() for c in matched if c.text.strip())
        snippet = combined_text[:280].strip()
        kw = _extract_keywords(snippet)
        headline = kw.title()
        prompt = f"clean editorial photograph, {kw}, bright modern lighting, sharp focus, no text, no watermark"
        scenes.append(
            SceneSpec(
                index=i + 1,
                start_ms=s_ms,
                end_ms=e_ms,
                start_frame=s_frame,
                end_frame=e_frame,
                frame_count=fc,
                text=snippet,
                keywords=kw,
                prompt=prompt,
                headline=headline,
                cue_count=len(matched),
            )
        )

    return scenes, total_frames, dur_ms


def _load_font(size: int, bold: bool = False, prefer_indic: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates: List[Path] = []
    win_fonts = Path(r"C:\Windows\Fonts")
    if prefer_indic:
        candidates += [win_fonts / "Nirmala.ttc", win_fonts / "NirmalaB.ttf", win_fonts / "seguisym.ttf"]
    if bold:
        candidates += [win_fonts / "segoeuib.ttf", win_fonts / "arialbd.ttf", Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")]
    candidates += [
        win_fonts / "segoeui.ttf",
        win_fonts / "arial.ttf",
        win_fonts / "Nirmala.ttc",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
    ]
    for p in candidates:
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _is_junk_candidate(url: str, title: str, query: str) -> bool:
    u = (url or "").lower()
    t = (title or "").lower()
    q = (query or "").lower()
    if any(u.endswith(ext) or f"{ext}?" in u for ext in (".svg", ".pdf", ".tif", ".tiff", ".gif")):
        return True
    # Only check filename stem (not host 'wikimedia.org') + article title with word boundaries!
    fname = u.split("?")[0].rsplit("/", 1)[-1]
    combined = f"{fname} {t}"
    for m in _JUNK_RX.finditer(combined):
        if m.group(1).lower() not in q:
            return True
    return False


def _score_candidate(url: str, title: str, width: int, height: int, query: str) -> float:
    """Rank photo candidates by keyword relevance, HD resolution, aspect ratio, and JPEG photo signal."""
    q_words = [w for w in (query or "").lower().split() if len(w) >= 3]
    text = f"{(title or '').lower()} {(url or '').lower()}"
    score = 0.0
    for w in q_words:
        if w in (title or "").lower():
            score += 40.0
        elif w in text:
            score += 20.0
    if width >= 1200:
        score += 22.0
    elif width >= 900:
        score += 14.0
    elif width >= 700:
        score += 6.0
    if ".jpg" in (url or "").lower() or ".jpeg" in (url or "").lower():
        score += 12.0
    if width and height:
        ratio = width / max(1, height)
        if 1.15 <= ratio <= 1.95:
            score += 10.0
        elif ratio > 2.4 or ratio < 0.45:
            score -= 40.0
    return score


def _is_real_photo_not_doc(raw_bytes: bytes) -> bool:
    """Fast NumPy check rejecting scanned text pages, 1940s B&W archival photos, and flat box diagrams."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as im:
            small = im.convert("RGB").resize((96, 64))
            arr = np.asarray(small, dtype=np.float32)
            lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
            sat = np.max(arr, axis=2) - np.min(arr, axis=2)
            # Reject scanned white checklists/PDFs
            white_frac = float(np.mean((lum > 232.0) & (sat < 18.0)))
            if white_frac > 0.62:
                return False
            # Reject flat black-bordered cropped diagrams
            black_frac = float(np.mean(lum < 14.0))
            if black_frac > 0.30:
                return False
            # Reject 1940s/archival grayscale or monochrome photos (allow slightly moody color)
            if float(np.mean(sat)) < 14.0:
                return False
            # Reject flat vector graphics / solid color blocks (low unique color richness)
            quant = (arr // 24).astype(np.int32)
            uniq_colors = len(np.unique(quant[:, :, 0] * 121 + quant[:, :, 1] * 11 + quant[:, :, 2]))
            if uniq_colors < 35:
                return False
            # Reject flat solid colors
            if float(np.std(lum)) < 18.0:
                return False
        return True
    except Exception:
        return False


def _fit_and_save_jpeg(raw_bytes: bytes, target_w: int, target_h: int, out_path: Path) -> bool:
    try:
        if not _is_real_photo_not_doc(raw_bytes):
            return False
        with Image.open(io.BytesIO(raw_bytes)) as im:
            im = im.convert("RGB")
            if im.width < 560 or im.height < 360:
                return False
            fitted = ImageOps.fit(im, (target_w, target_h), method=Image.Resampling.LANCZOS)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            fitted.save(out_path, format="JPEG", quality=92)
        return True
    except Exception:
        return False


def render_clean_graphic_card(
    target_w: int,
    target_h: int,
    bg_rgb: Tuple[int, int, int],
    accent_rgb: Tuple[int, int, int],
    out_path: Path,
) -> Path:
    """Clean minimal geometric visual placeholder matching user's selected colors (no text, no scene #)."""
    is_light = _relative_luminance(bg_rgb) > 0.55
    card_bg = (max(0, bg_rgb[0] - 8), max(0, bg_rgb[1] - 8), max(0, bg_rgb[2] - 6)) if is_light else (min(255, bg_rgb[0] + 18), min(255, bg_rgb[1] + 20), min(255, bg_rgb[2] + 26))
    dot_col = (203, 213, 225) if is_light else (71, 85, 105)
    soft = (
        int(accent_rgb[0] * 0.14 + card_bg[0] * 0.86),
        int(accent_rgb[1] * 0.14 + card_bg[1] * 0.86),
        int(accent_rgb[2] * 0.14 + card_bg[2] * 0.86),
    )

    img = Image.new("RGB", (target_w, target_h), card_bg)
    draw = ImageDraw.Draw(img)
    step = max(32, min(target_w, target_h) // 12)
    for gx in range(step, target_w, step):
        for gy in range(step, target_h, step):
            draw.ellipse([gx - 2, gy - 2, gx + 2, gy + 2], fill=dot_col)

    cx, cy = target_w // 2, target_h // 2
    r1 = int(min(target_w, target_h) * 0.32)
    r2 = int(min(target_w, target_h) * 0.21)
    draw.ellipse([cx - r1, cy - r1, cx + r1, cy + r1], fill=soft, outline=accent_rgb, width=4)
    draw.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], outline=accent_rgb, width=5)

    bar_count = 7
    bw = max(8, r2 // 6)
    gap = bw
    bx0 = cx - (bar_count * bw + (bar_count - 1) * gap) // 2
    for i, frac in enumerate([0.35, 0.72, 0.52, 0.96, 0.64, 0.80, 0.42]):
        bh = int(r2 * 1.05 * frac)
        x = bx0 + i * (bw + gap)
        draw.rounded_rectangle([x, cy - bh // 2, x + bw, cy + bh // 2], radius=bw // 2, fill=accent_rgb)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="JPEG", quality=92)
    return out_path


def _prepare_youtube_layout(width: int, height: int) -> dict:
    """Clean, rock-steady YouTube-grade framing: photo centerpiece above + steady subtitle band below."""
    is_vertical = height > width
    is_square = width == height

    if is_vertical:
        pad_x = int(width * 0.055)
        photo_w = width - 2 * pad_x
        photo_h = int(height * 0.52)
        photo_x = pad_x
        photo_y = int(height * 0.13)
        sub_h = int(height * 0.22)
        sub_y = photo_y + photo_h + int(height * 0.04)
        sub_font_size = 44
    elif is_square:
        pad_x = int(width * 0.06)
        photo_w = width - 2 * pad_x
        photo_h = int(height * 0.58)
        photo_x = pad_x
        photo_y = int(height * 0.10)
        sub_h = int(height * 0.22)
        sub_y = photo_y + photo_h + int(height * 0.03)
        sub_font_size = 38
    else:
        # 16:9 YouTube Standard: spacious rounded photo center-top + crisp steady subtitle lane below
        pad_x = int(width * 0.07)
        photo_w = width - 2 * pad_x
        photo_h = int(height * 0.64)
        photo_x = pad_x
        photo_y = int(height * 0.095)
        sub_h = int(height * 0.19)
        sub_y = photo_y + photo_h + int(height * 0.025)
        sub_font_size = max(28, int(height * 0.046))

    return {
        "photo_x": photo_x,
        "photo_y": photo_y,
        "photo_w": photo_w,
        "photo_h": photo_h,
        "sub_x": 0,
        "sub_y": sub_y,
        "sub_w": width,
        "sub_h": sub_h,
        "sub_font_size": sub_font_size,
    }


# ---------- Word-by-Word Steady Subtitle Engine ----------

def _chunk_words_into_pages(words: List[str], max_words_per_page: int = 8) -> List[List[str]]:
    if len(words) <= max_words_per_page:
        return [words]
    pages: List[List[str]] = []
    for i in range(0, len(words), max_words_per_page):
        pages.append(words[i : i + max_words_per_page])
    return pages


def _extract_speech_regions_ms(
    ffmpeg: str,
    audio_path: Path,
    total_duration_ms: int,
    frame_ms: int = 20,
) -> List[Tuple[int, int]]:
    """Decode audio to lightweight 8kHz mono PCM and detect active speech spans (ms)."""
    try:
        sr = 8000
        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error",
            "-i", str(audio_path),
            "-ac", "1", "-ar", str(sr),
            "-f", "s16le", "-",
        ]
        proc = subprocess.run(cmd, capture_output=True)
        if proc.returncode != 0 or not proc.stdout:
            return [(0, total_duration_ms)]
        samples = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32)
        if samples.size < sr // 10:
            return [(0, total_duration_ms)]
        win = max(1, int(sr * (frame_ms / 1000.0)))
        n_win = samples.size // win
        if n_win < 2:
            return [(0, total_duration_ms)]
        blocks = samples[: n_win * win].reshape(n_win, win)
        rms = np.sqrt(np.mean(blocks * blocks, axis=1))
        peak = float(np.percentile(rms, 95)) if rms.size else 0.0
        if peak < 15.0:
            return [(0, total_duration_ms)]
        thresh = max(12.0, peak * 0.10)
        voiced = rms >= thresh

        # Bridge tiny intra-word gaps (< 120ms)
        bridge = max(1, int(120 / frame_ms))
        closed = voiced.copy()
        last_on = -9999
        for i in range(n_win):
            if voiced[i]:
                if 0 < (i - last_on) <= bridge:
                    closed[last_on : i + 1] = True
                last_on = i

        regions: List[Tuple[int, int]] = []
        in_seg = False
        s_idx = 0
        for i, v in enumerate(closed):
            if v and not in_seg:
                in_seg = True
                s_idx = i
            elif not v and in_seg:
                in_seg = False
                regions.append((s_idx * frame_ms, min(total_duration_ms, i * frame_ms)))
        if in_seg:
            regions.append((s_idx * frame_ms, total_duration_ms))
        return regions or [(0, total_duration_ms)]
    except Exception:
        return [(0, total_duration_ms)]


def _word_weight(word: str) -> float:
    """Smooth sqrt-based speech duration weighting preventing tiny words from flashing under 250ms."""
    clean = re.sub(r"[^\w]", "", word, flags=re.UNICODE)
    base = 1.6 + math.sqrt(max(1.0, float(len(clean)))) * 0.9
    if word.endswith((".", "!", "?", "।")):
        base += 1.2
    elif word.endswith((",", ";", ":")):
        base += 0.6
    return base


def _build_subtitle_segments(
    cues: List[Cue],
    total_duration_ms: int,
    fps: int = 25,
    max_words_per_page: int = 8,
    speech_regions: Optional[List[Tuple[int, int]]] = None,
    highlight_style: str = "word",
) -> List[dict]:
    """Build frame-exact steady word/phrase/karaoke highlight states locked to [0, total_frames] with ZERO drift."""
    total_frames = max(1, round((total_duration_ms / 1000.0) * fps))
    ordered = sorted(
        [c for c in cues if (c.text or "").strip()],
        key=lambda c: (c.start_ms, c.end_ms),
    )
    if not ordered:
        return [{"words": [], "active_start": -1, "active_end": -1, "start_frame": 0, "end_frame": total_frames, "start_ms": 0, "end_ms": total_duration_ms}]

    min_word_frames = max(6, round(fps * 0.28))  # 280ms human-readable floor
    segments: List[dict] = []
    f_cursor = 0

    for cue in ordered:
        raw_start_ms = max(0, min(total_duration_ms, cue.start_ms))
        raw_end_ms = max(raw_start_ms + 80, min(total_duration_ms, cue.end_ms))

        # Tightly snap cue window to actual speech energy inside [raw_start_ms, raw_end_ms] when audio is present
        c_start_ms, c_end_ms = raw_start_ms, raw_end_ms
        if speech_regions:
            overlaps = [
                (max(raw_start_ms, rs), min(raw_end_ms, re_))
                for rs, re_ in speech_regions
                if re_ > raw_start_ms and rs < raw_end_ms
            ]
            if overlaps:
                snapped_s = overlaps[0][0]
                snapped_e = overlaps[-1][1]
                if snapped_e - snapped_s >= 350:
                    c_start_ms, c_end_ms = snapped_s, snapped_e

        c_start_f = max(f_cursor, min(total_frames - 1, round((c_start_ms / 1000.0) * fps)))
        c_end_f = max(c_start_f + 1, min(total_frames, round((c_end_ms / 1000.0) * fps)))
        if c_start_f >= total_frames:
            break
        if c_start_f > f_cursor:
            segments.append({
                "words": [],
                "active_start": -1,
                "active_end": -1,
                "start_frame": f_cursor,
                "end_frame": c_start_f,
                "start_ms": round((f_cursor / fps) * 1000),
                "end_ms": round((c_start_f / fps) * 1000),
            })

        words = [w for w in cue.text.strip().split() if w]
        if not words:
            f_cursor = c_end_f
            continue

        cue_frames = c_end_f - c_start_f
        pages = _chunk_words_into_pages(words, max_words_per_page=max_words_per_page)

        # In phrase mode (or if cue is unusually dense), group 2-3 words per highlight step
        group_size = 1
        if highlight_style == "phrase":
            group_size = 2 if len(words) <= 6 else 3
        elif (cue_frames / max(1, len(words))) < min_word_frames:
            # Automatically slow down overly frantic lines into smooth 2-word steps
            group_size = 2 if len(words) >= 4 else 1

        # Build step tuples (page_words, active_start, active_end, step_weight)
        steps: List[Tuple[List[str], int, int, float]] = []
        for page_words in pages:
            w_weights = [_word_weight(w) for w in page_words]
            if group_size > 1 and highlight_style != "karaoke":
                for gs in range(0, len(page_words), group_size):
                    ge = min(len(page_words) - 1, gs + group_size - 1)
                    steps.append((page_words, gs, ge, sum(w_weights[gs : ge + 1])))
            elif highlight_style == "karaoke":
                # Progressive smooth fill from word 0..idx (zero jumpy blinking!)
                if group_size > 1:
                    for gs in range(0, len(page_words), group_size):
                        ge = min(len(page_words) - 1, gs + group_size - 1)
                        steps.append((page_words, 0, ge, sum(w_weights[gs : ge + 1])))
                else:
                    for local_idx in range(len(page_words)):
                        steps.append((page_words, 0, local_idx, w_weights[local_idx]))
            else:
                for local_idx in range(len(page_words)):
                    steps.append((page_words, local_idx, local_idx, w_weights[local_idx]))

        total_w = sum(st[3] for st in steps) or 1.0
        eff_min_f = min(min_word_frames, max(2, cue_frames // max(1, len(steps))))
        f_cur = c_start_f
        for s_idx, (pw, a_start, a_end, sw) in enumerate(steps):
            rem = len(steps) - s_idx - 1
            if s_idx == len(steps) - 1:
                wf = c_end_f - f_cur
            else:
                ideal = round((sw / total_w) * cue_frames)
                max_allowed = max(1, (c_end_f - f_cur) - rem * eff_min_f)
                wf = max(eff_min_f, min(max_allowed, ideal))
            f_end = min(c_end_f, f_cur + wf)
            if f_end > f_cur:
                segments.append({
                    "words": pw,
                    "active_start": a_start,
                    "active_end": a_end,
                    "start_frame": f_cur,
                    "end_frame": f_end,
                    "start_ms": round((f_cur / fps) * 1000),
                    "end_ms": round((f_end / fps) * 1000),
                })
            f_cur = f_end
        f_cursor = c_end_f

    if f_cursor < total_frames:
        segments.append({
            "words": [],
            "active_start": -1,
            "active_end": -1,
            "start_frame": f_cursor,
            "end_frame": total_frames,
            "start_ms": round((f_cursor / fps) * 1000),
            "end_ms": total_duration_ms,
        })

    fixed = [s for s in segments if s["end_frame"] > s["start_frame"]]
    if not fixed:
        return [{"words": [], "active_start": -1, "active_end": -1, "start_frame": 0, "end_frame": total_frames, "start_ms": 0, "end_ms": total_duration_ms}]
    fixed[0]["start_frame"] = 0
    fixed[-1]["end_frame"] = total_frames
    fixed[0]["start_ms"] = 0
    fixed[-1]["end_ms"] = total_duration_ms
    return fixed


def _render_subtitle_strip_png(
    words: List[str],
    active_start: int,
    active_end: int,
    strip_w: int,
    strip_h: int,
    font_size: int,
    bg_rgb: Tuple[int, int, int],
    text_rgb: Tuple[int, int, int],
    highlight_rgb: Tuple[int, int, int],
    out_path: Path,
) -> Path:
    """Render one crisp, rock-steady YouTube subtitle strip PNG with active word(s)/karaoke span highlighted."""
    img = Image.new("RGBA", (strip_w, strip_h), (0, 0, 0, 0))
    if not words:
        img.save(out_path, format="PNG")
        return out_path

    draw = ImageDraw.Draw(img)
    full_text = " ".join(words)
    has_indic = _has_non_ascii(full_text)
    font = _load_font(font_size, bold=True, prefer_indic=has_indic)
    active_text_rgb = _contrast_text_color(highlight_rgb)

    max_line_w = int(strip_w * 0.86)
    space_w = int(font_size * 0.30)
    pad_x = max(10, int(font_size * 0.28))
    pad_y = max(5, int(font_size * 0.14))

    word_widths: List[int] = []
    for w in words:
        bb = draw.textbbox((0, 0), w, font=font)
        word_widths.append(max(8, bb[2] - bb[0]))

    lines: List[List[int]] = [[]]
    cur_w = 0
    for idx, ww in enumerate(word_widths):
        add_w = ww + (space_w if lines[-1] else 0)
        if lines[-1] and (cur_w + add_w > max_line_w):
            lines.append([idx])
            cur_w = ww
        else:
            lines[-1].append(idx)
            cur_w += add_w

    lines = lines[:2]
    line_h = int(font_size * 1.48)
    total_text_h = line_h * len(lines)
    y_start = max(6, (strip_h - total_text_h) // 2)

    is_bg_light = _relative_luminance(bg_rgb) > 0.55
    inactive_fill = (*text_rgb, 185) if is_bg_light else (*text_rgb, 200)

    for ln_idx, idxs in enumerate(lines):
        row_w = sum(word_widths[i] for i in idxs) + space_w * max(0, len(idxs) - 1)
        x_cur = max(16, (strip_w - row_w) // 2)
        y_top = y_start + ln_idx * line_h

        # Compute positions first so contiguous highlighted spans merge into one silky pill!
        positions: List[Tuple[int, int, int]] = []
        tx = x_cur
        for i in idxs:
            positions.append((i, tx, word_widths[i]))
            tx += word_widths[i] + space_w

        active_on_line = [(x, w) for i, x, w in positions if active_start <= i <= active_end]
        if active_on_line:
            pill_l = active_on_line[0][0] - pad_x
            pill_r = active_on_line[-1][0] + active_on_line[-1][1] + pad_x
            draw.rounded_rectangle(
                [pill_l, y_top - pad_y, pill_r, y_top + font_size + pad_y + 4],
                radius=max(8, int(font_size * 0.26)),
                fill=(*highlight_rgb, 255),
            )

        for i, x, _ in positions:
            is_act = active_start <= i <= active_end
            draw.text((x, y_top), words[i], fill=((*active_text_rgb, 255) if is_act else inactive_fill), font=font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


def _render_brand_overlay_png(
    brand_name: str,
    brand_position: str,
    width: int,
    height: int,
    bg_rgb: Tuple[int, int, int],
    accent_rgb: Tuple[int, int, int],
    out_path: Path,
) -> Path:
    """Render clean, background-free creator/brand typography watermark (no pill, no border, no box)."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    clean = (brand_name or "").strip()
    if not clean or brand_position == "none":
        img.save(out_path, format="PNG")
        return out_path

    draw = ImageDraw.Draw(img)
    font_size = max(18, int(min(width, height) * 0.031))
    font = _load_font(font_size, bold=True, prefer_indic=_has_non_ascii(clean))
    bb = draw.textbbox((0, 0), clean, font=font)
    tw = bb[2] - bb[0]
    th = bb[3] - bb[1]

    margin_x = int(width * 0.05)
    margin_y = int(height * 0.034)
    if brand_position == "top_left":
        x0, y0 = margin_x, margin_y
    elif brand_position == "bottom_right":
        x0, y0 = width - tw - margin_x, height - th - int(height * 0.045)
    else:  # top_right
        x0, y0 = width - tw - margin_x, margin_y

    is_light = _relative_luminance(bg_rgb) > 0.55
    txt_col = (9, 9, 11, 225) if is_light else (255, 255, 255, 235)
    draw.text((x0, y0), clean, fill=txt_col, font=font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


def generate_video_thumbnail(
    photo_path: Path,
    title: str,
    brand_name: str,
    bg_color: str,
    text_color: str,
    highlight_color: str,
    out_path: Path,
    style: str = "split",
    width: int = 1280,
    height: int = 720,
) -> Path:
    """Generate a crisp, high-CTR YouTube-ready thumbnail (1280x720 or custom ratio, zero scene #)."""
    bg_rgb = _parse_hex_color(bg_color, (255, 255, 255))
    hl_rgb = _parse_hex_color(highlight_color, (250, 204, 21))
    txt_rgb = _parse_hex_color(text_color, _contrast_text_color(bg_rgb)) if text_color.strip() else _contrast_text_color(bg_rgb)
    hl_txt_rgb = _contrast_text_color(hl_rgb)

    clean_title = (title or "Featured Video").strip()[:80]
    has_indic = _has_non_ascii(clean_title)
    words = clean_title.split()

    canvas = Image.new("RGBA", (width, height), (*bg_rgb, 255))
    draw = ImageDraw.Draw(canvas)

    with Image.open(photo_path) as raw:
        enhanced = ImageEnhance.Color(ImageEnhance.Contrast(raw.convert("RGB")).enhance(1.12)).enhance(1.14)

        if style == "full_bleed":
            bg_img = ImageOps.fit(enhanced, (width, height), method=Image.Resampling.LANCZOS).convert("RGBA")
            # Dark readability gradient from left/bottom
            scrim = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            sd = ImageDraw.Draw(scrim)
            for y in range(int(height * 0.35), height):
                alpha = int(215 * ((y - height * 0.35) / (height * 0.65)))
                sd.line([(0, y), (width, y)], fill=(9, 9, 11, alpha))
            canvas = Image.alpha_composite(bg_img, scrim)
            draw = ImageDraw.Draw(canvas)
            txt_rgb = (255, 255, 255)
            pad_x = int(width * 0.06)
            max_tw = width - 2 * pad_x
            f_size = max(54, int(min(width, height) * 0.115))
            font = _load_font(f_size, bold=True, prefer_indic=has_indic)
            y_base = int(height * 0.58)
        elif style == "minimal_white":
            # Crisp pure white editorial card with centered photo & big bold headline
            pad_x = int(width * 0.07)
            photo_w = width - 2 * pad_x
            photo_h = int(height * 0.54)
            photo_y = int(height * 0.10)
            fitted = ImageOps.fit(enhanced, (photo_w, photo_h), method=Image.Resampling.LANCZOS)
            mask = Image.new("L", (photo_w, photo_h), 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, photo_w - 1, photo_h - 1], radius=24, fill=255)
            card = Image.new("RGBA", (photo_w, photo_h), (0, 0, 0, 0))
            card.paste(fitted, (0, 0), mask)
            canvas.alpha_composite(card, (pad_x, photo_y))
            max_tw = width - 2 * pad_x
            f_size = max(44, int(min(width, height) * 0.082))
            font = _load_font(f_size, bold=True, prefer_indic=has_indic)
            y_base = photo_y + photo_h + int(height * 0.05)
        else:
            # Default "split": high-impact YouTube split (big punchy text left, vibrant rounded photo right)
            pad_x = int(width * 0.055)
            photo_w = int(width * 0.48)
            photo_h = int(height * 0.80)
            photo_x = width - pad_x - photo_w
            photo_y = (height - photo_h) // 2
            fitted = ImageOps.fit(enhanced, (photo_w, photo_h), method=Image.Resampling.LANCZOS)
            mask = Image.new("L", (photo_w, photo_h), 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, photo_w - 1, photo_h - 1], radius=28, fill=255)
            card = Image.new("RGBA", (photo_w, photo_h), (0, 0, 0, 0))
            card.paste(fitted, (0, 0), mask)
            canvas.alpha_composite(card, (photo_x, photo_y))
            draw.rectangle([0, 0, width, max(10, height // 64)], fill=(*hl_rgb, 255))
            max_tw = photo_x - pad_x - int(width * 0.035)
            f_size = max(48, int(min(width, height) * 0.095))
            font = _load_font(f_size, bold=True, prefer_indic=has_indic)
            y_base = int(height * 0.25)

    # Wrap headline into max 3 punchy lines, highlighting the FIRST line/phrase with the user's pill color!
    space_w = int(f_size * 0.26)
    lines: List[List[str]] = [[]]
    cur_w = 0
    for w in words:
        bb = draw.textbbox((0, 0), w, font=font)
        ww = bb[2] - bb[0]
        if lines[-1] and (cur_w + ww + space_w > max_tw):
            if len(lines) >= 3:
                break
            lines.append([w])
            cur_w = ww
        else:
            lines[-1].append(w)
            cur_w += ww + (space_w if len(lines[-1]) > 1 else 0)

    line_h = int(f_size * 1.30)
    y = y_base
    for li, l_words in enumerate(lines):
        if not l_words:
            continue
        row_txt = " ".join(l_words)
        bb = draw.textbbox((0, 0), row_txt, font=font)
        rw = bb[2] - bb[0]
        x = (width - rw) // 2 if style == "minimal_white" else pad_x
        if li == 0:
            draw.rounded_rectangle(
                [x - 16, y - 6, x + rw + 18, y + f_size + 14],
                radius=14,
                fill=(*hl_rgb, 255),
            )
            draw.text((x, y), row_txt, fill=(*hl_txt_rgb, 255), font=font)
        else:
            draw.text((x, y), row_txt, fill=(*txt_rgb, 255), font=font)
        y += line_h

    # Add brand badge cleanly if supplied
    if (brand_name or "").strip():
        tmp_brand = out_path.parent / f".brand_{out_path.stem}.png"
        _render_brand_overlay_png(brand_name, "top_left" if style == "split" else "top_right", width, height, bg_rgb if style != "full_bleed" else (9, 9, 11), hl_rgb, tmp_brand)
        if tmp_brand.exists():
            with Image.open(tmp_brand) as bp:
                canvas.alpha_composite(bp.convert("RGBA"), (0, 0))
            tmp_brand.unlink(missing_ok=True)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, format="JPEG", quality=93)
    return out_path


# ---------- Free Real Web Image Providers ----------

async def _fetch_wikipedia_image(
    client: httpx.AsyncClient,
    query: str,
    target_w: int,
    target_h: int,
    used_urls: set,
    url_lock: asyncio.Lock,
    out_path: Path,
) -> bool:
    words = [w for w in (query or "").split() if len(w) >= 3]
    attempts: List[str] = []
    if words:
        attempts.append(" ".join(words[:2]))
        if len(words) > 2:
            attempts.append(" ".join(words[:3]))
        attempts.append(words[0])
    seen_q = set()
    uniq = [q for q in attempts if not (q in seen_q or seen_q.add(q))]

    for q in uniq:
        try:
            r = await client.get(
                WIKIPEDIA_API,
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": q,
                    "gsrlimit": 10,
                    "prop": "pageimages",
                    "piprop": "thumbnail",
                    "pithumbsize": 1600,
                    "format": "json",
                },
                headers={"User-Agent": USER_AGENT},
                timeout=5.5,
            )
            if r.status_code != 200:
                continue
            pages = list(r.json().get("query", {}).get("pages", {}).values())
            scored: List[Tuple[float, str]] = []
            for p in pages:
                th = p.get("thumbnail") or {}
                url = th.get("source") or ""
                title = p.get("title") or ""
                w = int(th.get("width") or 0)
                h = int(th.get("height") or 0)
                if not url or w < 640 or h < 380:
                    continue
                if _is_junk_candidate(url, title, q):
                    continue
                sc = _score_candidate(url, title, w, h, q) - float(p.get("index", 10)) * 2.0
                scored.append((sc, url))
            scored.sort(key=lambda x: x[0], reverse=True)

            for _, url in scored[:5]:
                async with url_lock:
                    if url in used_urls:
                        continue
                    used_urls.add(url)
                try:
                    ir = await client.get(url, headers={"User-Agent": USER_AGENT}, timeout=6.0, follow_redirects=True)
                    if ir.status_code == 200 and ir.headers.get("content-type", "").startswith("image/") and len(ir.content) > 12000:
                        if _fit_and_save_jpeg(ir.content, target_w, target_h, out_path):
                            return True
                except Exception:
                    continue
        except Exception:
            continue
    return False


async def _fetch_google_cse_image(
    client: httpx.AsyncClient,
    query: str,
    target_w: int,
    target_h: int,
    used_urls: set,
    url_lock: asyncio.Lock,
    out_path: Path,
) -> bool:
    api_key = os.getenv("GOOGLE_CSE_API_KEY", "").strip()
    cse_id = os.getenv("GOOGLE_CSE_ID", "").strip()
    if not api_key or not cse_id:
        return False
    try:
        r = await client.get(
            GOOGLE_CSE_API,
            params={"key": api_key, "cx": cse_id, "q": query, "searchType": "image", "num": 6, "safe": "active", "imgType": "photo"},
            timeout=12.0,
        )
        if r.status_code != 200:
            return False
        for item in r.json().get("items", []):
            url = item.get("link") or ""
            if not url:
                continue
            async with url_lock:
                if url in used_urls:
                    continue
                used_urls.add(url)
            try:
                ir = await client.get(url, headers={"User-Agent": USER_AGENT}, timeout=10.0, follow_redirects=True)
                if ir.status_code == 200 and ir.headers.get("content-type", "").startswith("image/") and len(ir.content) > 6000:
                    if _fit_and_save_jpeg(ir.content, target_w, target_h, out_path):
                        return True
            except Exception:
                continue
    except Exception:
        pass
    return False


async def _fetch_openverse_image(
    client: httpx.AsyncClient,
    query: str,
    target_w: int,
    target_h: int,
    used_urls: set,
    url_lock: asyncio.Lock,
    out_path: Path,
) -> bool:
    aspect = "tall" if target_h > target_w else "wide"
    words = [w for w in (query or "").split() if len(w) >= 3]
    attempts: List[str] = []
    if words:
        attempts.append(" ".join(words[:2]))
        if len(words) >= 1:
            attempts.append(words[0])
    seen_q = set()
    uniq = [q for q in attempts if not (q in seen_q or seen_q.add(q))]

    for q in uniq:
        try:
            r = await client.get(
                OPENVERSE_API,
                params={"q": q, "page_size": 12, "aspect_ratio": aspect, "mature": "false", "size": "large"},
                headers={"User-Agent": USER_AGENT},
                timeout=5.5,
            )
            if r.status_code != 200:
                continue
            scored: List[Tuple[float, str]] = []
            for item in r.json().get("results", []):
                url = item.get("url") or ""
                title = item.get("title") or ""
                w = int(item.get("width") or 0)
                h = int(item.get("height") or 0)
                if not url or w < 720 or h < 420:
                    continue
                if _is_junk_candidate(url, title, q):
                    continue
                scored.append((_score_candidate(url, title, w, h, q), url))
            scored.sort(key=lambda x: x[0], reverse=True)

            for _, url in scored[:5]:
                async with url_lock:
                    if url in used_urls:
                        continue
                    used_urls.add(url)
                try:
                    ir = await client.get(url, headers={"User-Agent": USER_AGENT}, timeout=6.0, follow_redirects=True)
                    if ir.status_code == 200 and ir.headers.get("content-type", "").startswith("image/") and len(ir.content) > 15000:
                        if _fit_and_save_jpeg(ir.content, target_w, target_h, out_path):
                            return True
                except Exception:
                    continue
        except Exception:
            continue
    return False


async def _fetch_pollinations_image(
    client: httpx.AsyncClient,
    prompt: str,
    target_w: int,
    target_h: int,
    seed: int,
    out_path: Path,
) -> bool:
    url = f"{POLLINATIONS_API}{quote(prompt[:240], safe='')}"
    try:
        r = await client.get(
            url,
            params={"width": min(target_w, 1024), "height": min(target_h, 768), "nologo": "true", "seed": seed},
            headers={"User-Agent": USER_AGENT},
            timeout=18.0,
            follow_redirects=True,
        )
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/") and len(r.content) > 8000:
            return _fit_and_save_jpeg(r.content, target_w, target_h, out_path)
    except Exception:
        pass
    return False


async def _fetch_pexels_image(
    client: httpx.AsyncClient,
    query: str,
    target_w: int,
    target_h: int,
    used_urls: set,
    url_lock: asyncio.Lock,
    out_path: Path,
    api_key: str = "",
) -> bool:
    key = (api_key or os.getenv("PEXELS_API_KEY", "")).strip()
    if not key:
        return False
    orient = "portrait" if target_h > target_w else ("square" if target_h == target_w else "landscape")
    try:
        r = await client.get(
            PEXELS_API,
            params={"query": query, "per_page": 10, "orientation": orient},
            headers={"Authorization": key, "User-Agent": USER_AGENT},
            timeout=6.0,
        )
        if r.status_code != 200:
            return False
        for photo in r.json().get("photos", []):
            src = photo.get("src") or {}
            url = src.get("large2x") or src.get("large") or src.get("original") or ""
            if not url:
                continue
            async with url_lock:
                if url in used_urls:
                    continue
                used_urls.add(url)
            try:
                ir = await client.get(url, headers={"User-Agent": USER_AGENT}, timeout=6.5, follow_redirects=True)
                if ir.status_code == 200 and ir.headers.get("content-type", "").startswith("image/") and len(ir.content) > 15000:
                    if _fit_and_save_jpeg(ir.content, target_w, target_h, out_path):
                        return True
            except Exception:
                continue
    except Exception:
        pass
    return False


async def _fetch_pixabay_image(
    client: httpx.AsyncClient,
    query: str,
    target_w: int,
    target_h: int,
    used_urls: set,
    url_lock: asyncio.Lock,
    out_path: Path,
    api_key: str = "",
) -> bool:
    key = (api_key or os.getenv("PIXABAY_API_KEY", "")).strip()
    if not key:
        return False
    orient = "vertical" if target_h > target_w else ("horizontal" if target_w > target_h else "all")
    try:
        r = await client.get(
            PIXABAY_API,
            params={"key": key, "q": query, "image_type": "photo", "orientation": orient, "safesearch": "true", "per_page": 10},
            headers={"User-Agent": USER_AGENT},
            timeout=6.0,
        )
        if r.status_code != 200:
            return False
        for hit in r.json().get("hits", []):
            url = hit.get("largeImageURL") or hit.get("webformatURL") or ""
            if not url:
                continue
            async with url_lock:
                if url in used_urls:
                    continue
                used_urls.add(url)
            try:
                ir = await client.get(url, headers={"User-Agent": USER_AGENT}, timeout=6.5, follow_redirects=True)
                if ir.status_code == 200 and ir.headers.get("content-type", "").startswith("image/") and len(ir.content) > 15000:
                    if _fit_and_save_jpeg(ir.content, target_w, target_h, out_path):
                        return True
            except Exception:
                continue
    except Exception:
        pass
    return False


async def search_photo_candidates(
    query: str,
    resolution: str = "720p",
    pexels_key: str = "",
    pixabay_key: str = "",
    google_key: str = "",
    google_cx: str = "",
    limit: int = 8,
) -> List[dict]:
    """Return modern HD photo candidates for interactive 1-click user selection per clip."""
    w, h = RESOLUTIONS.get(resolution, RESOLUTIONS["720p"])
    px_key = (pexels_key or os.getenv("PEXELS_API_KEY", "")).strip()
    pb_key = (pixabay_key or os.getenv("PIXABAY_API_KEY", "")).strip()
    g_key = (google_key or os.getenv("GOOGLE_CSE_API_KEY", "")).strip()
    g_cx = (google_cx or os.getenv("GOOGLE_CSE_ID", "")).strip()
    candidates: List[dict] = []

    async with httpx.AsyncClient(timeout=6.0) as client:
        tasks = []
        if px_key:
            orient = "portrait" if h > w else ("square" if h == w else "landscape")
            tasks.append(("pexels", client.get(PEXELS_API, params={"query": query, "per_page": 6, "orientation": orient}, headers={"Authorization": px_key, "User-Agent": USER_AGENT})))
        if pb_key:
            orient = "vertical" if h > w else ("horizontal" if w > h else "all")
            tasks.append(("pixabay", client.get(PIXABAY_API, params={"key": pb_key, "q": query, "image_type": "photo", "orientation": orient, "safesearch": "true", "per_page": 6}, headers={"User-Agent": USER_AGENT})))
        if g_key and g_cx:
            tasks.append(("google_cse", client.get(GOOGLE_CSE_API, params={"key": g_key, "cx": g_cx, "q": query, "searchType": "image", "num": 6, "safe": "active", "imgType": "photo"})))
        # Always include zero-key Wikipedia & Openverse fallbacks
        tasks.append(("wikipedia", client.get(WIKIPEDIA_API, params={"action": "query", "generator": "search", "gsrsearch": query, "gsrlimit": 8, "prop": "pageimages", "piprop": "thumbnail", "pithumbsize": 1280, "format": "json"}, headers={"User-Agent": USER_AGENT})))
        tasks.append(("openverse", client.get(OPENVERSE_API, params={"q": query, "page_size": 8, "aspect_ratio": "tall" if h > w else "wide", "mature": "false"}, headers={"User-Agent": USER_AGENT})))

        results = await asyncio.gather(*(t[1] for t in tasks), return_exceptions=True)
        for (src_name, _), resp in zip(tasks, results):
            if isinstance(resp, Exception) or resp.status_code != 200:
                continue
            try:
                data = resp.json()
                if src_name == "pexels":
                    for ph in data.get("photos", []):
                        s = ph.get("src") or {}
                        u = s.get("large2x") or s.get("large") or ""
                        if u:
                            candidates.append({"url": u, "thumb_url": s.get("medium") or u, "title": ph.get("alt") or query, "source": "pexels", "width": ph.get("width", 0), "height": ph.get("height", 0)})
                elif src_name == "pixabay":
                    for hit in data.get("hits", []):
                        u = hit.get("largeImageURL") or hit.get("webformatURL") or ""
                        if u:
                            candidates.append({"url": u, "thumb_url": hit.get("webformatURL") or u, "title": hit.get("tags") or query, "source": "pixabay", "width": hit.get("imageWidth", 0), "height": hit.get("imageHeight", 0)})
                elif src_name == "google_cse":
                    for it in data.get("items", []):
                        u = it.get("link") or ""
                        if u:
                            candidates.append({"url": u, "thumb_url": (it.get("image") or {}).get("thumbnailLink") or u, "title": it.get("title") or query, "source": "google_cse", "width": (it.get("image") or {}).get("width", 0), "height": (it.get("image") or {}).get("height", 0)})
                elif src_name == "wikipedia":
                    for p in sorted(data.get("query", {}).get("pages", {}).values(), key=lambda x: x.get("index", 99)):
                        th = p.get("thumbnail") or {}
                        u = th.get("source") or ""
                        title = p.get("title") or ""
                        if u and not _is_junk_candidate(u, title, query) and (th.get("width") or 0) >= 500:
                            candidates.append({"url": u, "thumb_url": u, "title": title, "source": "wikipedia", "width": th.get("width", 0), "height": th.get("height", 0)})
                elif src_name == "openverse":
                    for it in data.get("results", []):
                        u = it.get("url") or ""
                        title = it.get("title") or ""
                        if u and not _is_junk_candidate(u, title, query) and (it.get("width") or 0) >= 500:
                            candidates.append({"url": u, "thumb_url": it.get("thumbnail") or u, "title": title, "source": "openverse", "width": it.get("width", 0), "height": it.get("height", 0)})
            except Exception:
                continue

    # Deduplicate by URL and return top N
    seen = set()
    uniq = []
    for c in candidates:
        if c["url"] in seen:
            continue
        seen.add(c["url"])
        uniq.append(c)
        if len(uniq) >= limit:
            break
    return uniq


async def fetch_scene_photo(
    client: httpx.AsyncClient,
    scene: SceneSpec,
    provider: str,
    target_w: int,
    target_h: int,
    bg_rgb: Tuple[int, int, int],
    accent_rgb: Tuple[int, int, int],
    cache_dir: Path,
    used_urls: set,
    url_lock: asyncio.Lock,
    custom_uploads: Optional[Dict[str, Path]] = None,
    pexels_key: str = "",
    pixabay_key: str = "",
) -> Tuple[Path, str, bool]:
    # 1. Highest priority: user's own uploaded image for this clip!
    if scene.custom_image_id and custom_uploads and scene.custom_image_id in custom_uploads:
        up_p = custom_uploads[scene.custom_image_id]
        if up_p.exists():
            dest = cache_dir / f"custom_{scene.custom_image_id}_{target_w}x{target_h}.jpg"
            if dest.exists() or _fit_and_save_jpeg(up_p.read_bytes(), target_w, target_h, dest):
                return dest, "custom", True

    # 2. Second priority: user-selected photo URL from the interactive Swap Photo picker!
    if scene.selected_image_url:
        u_hash = hashlib.sha256(f"sel|{target_w}x{target_h}|{scene.selected_image_url}".encode("utf-8")).hexdigest()[:20]
        sel_dest = cache_dir / f"{u_hash}.jpg"
        if sel_dest.exists() and sel_dest.stat().st_size > 4000:
            return sel_dest, "selected", True
        try:
            ir = await client.get(scene.selected_image_url, headers={"User-Agent": USER_AGENT}, timeout=8.0, follow_redirects=True)
            if ir.status_code == 200 and ir.headers.get("content-type", "").startswith("image/"):
                with Image.open(io.BytesIO(ir.content)) as im:
                    ImageOps.fit(im.convert("RGB"), (target_w, target_h), method=Image.Resampling.LANCZOS).save(sel_dest, format="JPEG", quality=92)
                return sel_dest, "selected", False
        except Exception:
            pass

    bg_hex = f"{bg_rgb[0]:02x}{bg_rgb[1]:02x}{bg_rgb[2]:02x}"
    ac_hex = f"{accent_rgb[0]:02x}{accent_rgb[1]:02x}{accent_rgb[2]:02x}"
    has_stock = bool((pexels_key or os.getenv("PEXELS_API_KEY", "")).strip() or (pixabay_key or os.getenv("PIXABAY_API_KEY", "")).strip())
    key_raw = f"v7|{provider}|{int(has_stock)}|{target_w}x{target_h}|{bg_hex}|{ac_hex}|{scene.keywords}|{scene.index}"
    digest = hashlib.sha256(key_raw.encode("utf-8")).hexdigest()[:20]
    cached_path = cache_dir / f"{digest}.jpg"
    meta_path = cache_dir / f"{digest}.src"

    if provider != "slides" and cached_path.exists() and cached_path.stat().st_size > 4000:
        used = meta_path.read_text(encoding="utf-8").strip() if meta_path.exists() else ""
        if used and used != "clean-graphic":
            return cached_path, used, True

    used_provider = "clean-graphic"
    ok = False

    if provider == "pexels":
        ok = await _fetch_pexels_image(client, scene.keywords, target_w, target_h, used_urls, url_lock, cached_path, pexels_key)
        used_provider = "pexels" if ok else ""
    elif provider == "pixabay":
        ok = await _fetch_pixabay_image(client, scene.keywords, target_w, target_h, used_urls, url_lock, cached_path, pixabay_key)
        used_provider = "pixabay" if ok else ""
    elif provider == "google_cse":
        ok = await _fetch_google_cse_image(client, scene.keywords, target_w, target_h, used_urls, url_lock, cached_path)
        used_provider = "google_cse" if ok else ""
    elif provider == "ai":
        ok = await _fetch_pollinations_image(client, scene.prompt, target_w, target_h, scene.index * 17 + 7, cached_path)
        used_provider = "pollinations" if ok else ""
    elif provider == "openverse":
        ok = await _fetch_openverse_image(client, scene.keywords, target_w, target_h, used_urls, url_lock, cached_path)
        used_provider = "openverse" if ok else ""
    elif provider == "wikipedia":
        ok = await _fetch_wikipedia_image(client, scene.keywords, target_w, target_h, used_urls, url_lock, cached_path)
        used_provider = "wikipedia" if ok else ""

    # Smart Auto waterfall: Pexels -> Pixabay -> Google CSE -> Wikipedia (color-only) -> Openverse -> White Graphic
    if not ok and provider != "slides":
        if not ok and (pexels_key or os.getenv("PEXELS_API_KEY", "").strip()):
            ok = await _fetch_pexels_image(client, scene.keywords, target_w, target_h, used_urls, url_lock, cached_path, pexels_key)
            used_provider = "pexels" if ok else ""
        if not ok and (pixabay_key or os.getenv("PIXABAY_API_KEY", "").strip()):
            ok = await _fetch_pixabay_image(client, scene.keywords, target_w, target_h, used_urls, url_lock, cached_path, pixabay_key)
            used_provider = "pixabay" if ok else ""
        if not ok and google_cse_configured():
            ok = await _fetch_google_cse_image(client, scene.keywords, target_w, target_h, used_urls, url_lock, cached_path)
            used_provider = "google_cse" if ok else ""
        if not ok:
            wiki_tmp = cache_dir / f"{digest}_w.jpg"
            ov_tmp = cache_dir / f"{digest}_o.jpg"
            res_w, res_o = await asyncio.gather(
                _fetch_wikipedia_image(client, scene.keywords, target_w, target_h, used_urls, url_lock, wiki_tmp),
                _fetch_openverse_image(client, scene.keywords, target_w, target_h, used_urls, url_lock, ov_tmp),
                return_exceptions=True,
            )
            if (res_w is True) and wiki_tmp.exists():
                wiki_tmp.replace(cached_path)
                ov_tmp.unlink(missing_ok=True)
                ok = True
                used_provider = "wikipedia"
            elif (res_o is True) and ov_tmp.exists():
                ov_tmp.replace(cached_path)
                wiki_tmp.unlink(missing_ok=True)
                ok = True
                used_provider = "openverse"
            else:
                wiki_tmp.unlink(missing_ok=True)
                ov_tmp.unlink(missing_ok=True)

    if not ok:
        await asyncio.to_thread(render_clean_graphic_card, target_w, target_h, bg_rgb, accent_rgb, cached_path)
        used_provider = "clean-graphic"
        try:
            meta_path.write_text(used_provider, encoding="utf-8")
        except OSError:
            pass
        return cached_path, used_provider, False

    try:
        meta_path.write_text(used_provider, encoding="utf-8")
    except OSError:
        pass
    return cached_path, used_provider, False


def _save_preview_thumbnail(
    photo_path: Path,
    sample_sub_png: Optional[Path],
    brand_png: Path,
    layout: dict,
    width: int,
    height: int,
    bg_rgb: Tuple[int, int, int],
    out_jpg: Path,
) -> Path:
    """Save a crisp preview frame of the YouTube-style scene with rounded photo, brand badge & sample highlight."""
    canvas = Image.new("RGBA", (width, height), (*bg_rgb, 255))
    with Image.open(photo_path) as raw:
        im = ImageOps.fit(raw.convert("RGB"), (layout["photo_w"], layout["photo_h"]), method=Image.Resampling.LANCZOS)
    mask = Image.new("L", (layout["photo_w"], layout["photo_h"]), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, layout["photo_w"] - 1, layout["photo_h"] - 1], radius=22, fill=255)
    card = Image.new("RGBA", (layout["photo_w"], layout["photo_h"]), (0, 0, 0, 0))
    card.paste(im, (0, 0), mask)
    canvas.alpha_composite(card, (layout["photo_x"], layout["photo_y"]))

    if sample_sub_png and sample_sub_png.exists():
        with Image.open(sample_sub_png) as sp:
            canvas.alpha_composite(sp.convert("RGBA"), (layout["sub_x"], layout["sub_y"]))
    if brand_png.exists():
        with Image.open(brand_png) as bp:
            canvas.alpha_composite(bp.convert("RGBA"), (0, 0))

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_jpg, format="JPEG", quality=90)
    return out_jpg


def _render_photo_scene_clip(
    ffmpeg: str,
    photo_path: Path,
    layout: dict,
    out_mp4: Path,
    frame_count: int,
    width: int,
    height: int,
    fps: int,
    bg_hex: str,
    motion: str,
    zoom_in: bool,
    mask_png: Path,
) -> None:
    """Render clean steady background + rounded photo clip (exact frame_count, zero text bounce)."""
    dur_s = frame_count / float(fps)
    pw, ph = layout["photo_w"], layout["photo_h"]
    px, py = layout["photo_x"], layout["photo_y"]

    if motion == "ken_burns" and frame_count >= fps:
        step = 0.05 / max(1, frame_count)
        z_expr = f"min(1.0+{step:.6f}*on\\,1.05)" if zoom_in else f"max(1.05-{step:.6f}*on\\,1.0)"
        up_w = (int(pw * 1.25) // 2) * 2
        up_h = (int(ph * 1.25) // 2) * 2
        photo_chain = (
            f"[1:v]scale={up_w}:{up_h},"
            f"zoompan=z='{z_expr}':d={frame_count}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={pw}x{ph}:fps={fps},"
            f"setsar=1[p_anim]"
        )
    else:
        photo_chain = f"[1:v]scale={pw}:{ph},setsar=1[p_anim]"

    fg = (
        f"{photo_chain};"
        f"[0:v][p_anim]overlay=x={px}:y={py}:shortest=1[v1];"
        f"[v1][2:v]overlay=x={px}:y={py}:shortest=1,format=yuv420p[vout]"
    )
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"color=c={bg_hex}:s={width}x{height}:r={fps}:d={dur_s:.6f}",
        "-loop", "1", "-framerate", str(fps), "-i", str(photo_path),
        "-loop", "1", "-framerate", str(fps), "-i", str(mask_png),
        "-filter_complex", fg,
        "-map", "[vout]",
        "-frames:v", str(frame_count),
        "-r", str(fps),
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-threads", "2",
        "-pix_fmt", "yuv420p",
        "-an",
        str(out_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"Scene clip render failed: {proc.stderr.strip()[:300]}")


def _assemble_youtube_mp4(
    ffmpeg: str,
    clip_paths: List[Path],
    sub_concat_file: Path,
    brand_png: Path,
    layout: dict,
    audio_path: Optional[Path],
    out_mp4: Path,
    total_duration_ms: int,
    target_frames: int,
    fps: int,
    highlight_rgb: Tuple[int, int, int],
    width: int,
    height: int,
    work_dir: Path,
) -> dict:
    """Concatenate scene photo clips + overlay steady word-highlight subtitles + brand badge + audio."""
    list_file = work_dir / "concat.txt"
    lines = [f"file '{str(cp.resolve()).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for cp in clip_paths]
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    bg_mp4 = work_dir / "bg_scenes.mp4"
    p1 = subprocess.run(
        [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(bg_mp4)],
        capture_output=True, text=True,
    )
    if p1.returncode != 0 or not bg_mp4.exists():
        raise RuntimeError(f"Scene concat failed: {p1.stderr.strip()[:300]}")

    dur_s = total_duration_ms / 1000.0
    acc_hex = f"0x{highlight_rgb[0]:02x}{highlight_rgb[1]:02x}{highlight_rgb[2]:02x}"
    prog_h = max(5, height // 140)
    sub_y = layout["sub_y"]

    # Composite frame-exact steady word-highlight subtitle track + crisp brand badge + subtle top timeline bar
    fg = (
        f"[1:v]fps={fps},setpts=PTS-STARTPTS[sub];"
        f"[0:v][sub]overlay=x=0:y={sub_y}:eof_action=pass[v1];"
        f"[v1][2:v]overlay=x=0:y=0:shortest=1[v2];"
        f"[v2]drawbox=x=0:y=0:w='iw*(t/{max(0.5, dur_s):.4f})':h={prog_h}:color={acc_hex}:t=fill,"
        f"format=yuv420p[vout]"
    )

    if audio_path and audio_path.exists():
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(bg_mp4),
            "-f", "concat", "-safe", "0", "-i", str(sub_concat_file),
            "-loop", "1", "-framerate", str(fps), "-i", str(brand_png),
            "-i", str(audio_path),
            "-filter_complex", fg,
            "-map", "[vout]", "-map", "3:a:0",
            "-af", f"apad=whole_dur={dur_s:.3f},atrim=0:{dur_s:.3f},asetpts=PTS-STARTPTS",
            "-frames:v", str(target_frames),
            "-r", str(fps),
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-threads", "0",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-movflags", "+faststart",
            str(out_mp4),
        ]
    else:
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(bg_mp4),
            "-f", "concat", "-safe", "0", "-i", str(sub_concat_file),
            "-loop", "1", "-framerate", str(fps), "-i", str(brand_png),
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-filter_complex", fg,
            "-map", "[vout]", "-map", "3:a:0",
            "-frames:v", str(target_frames),
            "-r", str(fps),
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-threads", "0",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k", "-ar", "44100", "-ac", "2",
            "-shortest", "-movflags", "+faststart",
            str(out_mp4),
        ]

    p2 = subprocess.run(cmd, capture_output=True, text=True)
    if p2.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"Final MP4 assembly failed: {p2.stderr.strip()[:400]}")
    return probe_media_info(out_mp4)


async def generate_video_from_scenes(
    scenes: List[SceneSpec],
    audio_path: Optional[Path],
    out_mp4: Path,
    work_dir: Path,
    cache_dir: Path,
    provider: str = "auto",
    resolution: str = "720p",
    fps: int = 25,
    motion: str = "ken_burns",
    bg_color: str = "#ffffff",
    text_color: str = "",
    highlight_color: str = "#2563eb",
    highlight_style: str = "karaoke",
    brand_name: str = "",
    brand_position: str = "top_right",
    thumbnail_title: str = "",
    thumbnail_style: str = "split",
    burn_captions: bool = True,
    cues: Optional[List[Cue]] = None,
    custom_uploads: Optional[Dict[str, Path]] = None,
    pexels_key: str = "",
    pixabay_key: str = "",
    on_progress: Optional[Callable[[dict], None]] = None,
) -> dict:
    """Fetch real images and render YouTube-quality steady word-highlight exact-frame MP4."""
    ffmpeg = get_ffmpeg_exe()
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not available on this server.")

    t0 = time.perf_counter()
    width, height = RESOLUTIONS.get(resolution, RESOLUTIONS["720p"])
    fps = max(12, min(60, int(fps)))
    work_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    bg_rgb = _parse_hex_color(bg_color, (255, 255, 255))
    highlight_rgb = _parse_hex_color(highlight_color, (37, 99, 235))
    text_rgb = _parse_hex_color(text_color, _contrast_text_color(bg_rgb)) if text_color.strip() else _contrast_text_color(bg_rgb)
    bg_hex = f"0x{bg_rgb[0]:02x}{bg_rgb[1]:02x}{bg_rgb[2]:02x}"

    layout = _prepare_youtube_layout(width, height)
    target_frames = sum(s.frame_count for s in scenes)
    target_duration_ms = round((target_frames / float(fps)) * 1000)

    # Pre-bake clean rounded-corner mask matching user's exact selected background color
    mask_png = work_dir / "photo_corner_mask.png"
    mask_canvas = Image.new("RGBA", (layout["photo_w"], layout["photo_h"]), (*bg_rgb, 255))
    inv_alpha = Image.new("L", (layout["photo_w"], layout["photo_h"]), 255)
    ImageDraw.Draw(inv_alpha).rounded_rectangle([0, 0, layout["photo_w"] - 1, layout["photo_h"] - 1], radius=22, fill=0)
    mask_canvas.putalpha(inv_alpha)
    mask_canvas.save(mask_png, format="PNG")

    # Render creator brand badge once
    brand_png = work_dir / "brand_badge.png"
    await asyncio.to_thread(
        _render_brand_overlay_png, brand_name, brand_position, width, height, bg_rgb, highlight_rgb, brand_png
    )

    # 1. Run subtitle PNG rendering + HD photo fetching SIMULTANEOUSLY for minimum latency!
    sub_dir = work_dir / "subs"
    sub_dir.mkdir(parents=True, exist_ok=True)
    sub_cues = cues if cues else [
        Cue(index=sc.index, start_ms=sc.start_ms, end_ms=sc.end_ms, text=sc.text)
        for sc in scenes
    ]
    speech_regions: Optional[List[Tuple[int, int]]] = None
    if audio_path and audio_path.exists():
        speech_regions = await asyncio.to_thread(_extract_speech_regions_ms, ffmpeg, audio_path, target_duration_ms)

    max_w_page = 6 if (height > width) else 9
    if burn_captions:
        sub_segs = _build_subtitle_segments(
            sub_cues,
            target_duration_ms,
            fps=fps,
            max_words_per_page=max_w_page,
            speech_regions=speech_regions,
            highlight_style=highlight_style,
        )
    else:
        sub_segs = [{"words": [], "active_start": -1, "active_end": -1, "start_frame": 0, "end_frame": target_frames, "start_ms": 0, "end_ms": target_duration_ms}]

    sample_sub_per_scene: Dict[int, Path] = {}
    sub_png_paths: List[Path] = []
    sub_sem = asyncio.Semaphore(8)

    async def build_sub_pngs() -> Path:
        async def make_one(idx: int, seg: dict) -> Path:
            sp = sub_dir / f"w_{idx:04d}.png"
            async with sub_sem:
                await asyncio.to_thread(
                    _render_subtitle_strip_png,
                    seg["words"],
                    seg["active_start"],
                    seg["active_end"],
                    layout["sub_w"],
                    layout["sub_h"],
                    layout["sub_font_size"],
                    bg_rgb,
                    text_rgb,
                    highlight_rgb,
                    sp,
                )
            return sp

        paths = await asyncio.gather(*(make_one(i, s) for i, s in enumerate(sub_segs)))
        sub_png_paths.extend(paths)
        lines: List[str] = []
        last_png: Optional[Path] = None
        for sp, seg in zip(paths, sub_segs):
            seg_frames = max(1, seg["end_frame"] - seg["start_frame"])
            dur_s = seg_frames / float(fps)
            safe_p = str(sp.resolve()).replace("'", "'\\''")
            lines.append(f"file '{safe_p}'")
            lines.append(f"duration {dur_s:.6f}")
            last_png = sp
            if seg["words"]:
                mid_ms = (seg["start_ms"] + seg["end_ms"]) // 2
                for sc in scenes:
                    if sc.index not in sample_sub_per_scene and sc.start_ms <= mid_ms <= sc.end_ms:
                        sample_sub_per_scene[sc.index] = sp
        if last_png is not None:
            safe_last = str(last_png.resolve()).replace("'", "'\\''")
            lines.append(f"file '{safe_last}'")
        cf = work_dir / "sub_concat.txt"
        cf.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return cf

    # 2. Fetch/generate HD scene photos concurrently with keep-alive pool
    sem = asyncio.Semaphore(8)
    used_urls: set = set()
    url_lock = asyncio.Lock()
    photo_paths: Dict[int, Path] = {}
    preview_paths: Dict[int, Path] = {}
    cache_hits = 0
    first_image_ms: Optional[float] = None
    completed_imgs = 0

    async def fetch_all_photos() -> None:
        nonlocal cache_hits, first_image_ms, completed_imgs
        limits = httpx.Limits(max_connections=16, max_keepalive_connections=12)
        async with httpx.AsyncClient(limits=limits) as client:
            async def do_img(sc: SceneSpec):
                nonlocal cache_hits, first_image_ms, completed_imgs
                async with sem:
                    p, used_p, hit = await fetch_scene_photo(
                        client,
                        sc,
                        provider,
                        layout["photo_w"],
                        layout["photo_h"],
                        bg_rgb,
                        highlight_rgb,
                        cache_dir,
                        used_urls,
                        url_lock,
                        custom_uploads=custom_uploads,
                        pexels_key=pexels_key,
                        pixabay_key=pixabay_key,
                    )
                    sc.provider_used = used_p
                    sc.cache_hit = hit
                    sc.image_bytes = p.stat().st_size if p.exists() else 0
                    if hit:
                        cache_hits += 1
                    if first_image_ms is None:
                        first_image_ms = (time.perf_counter() - t0) * 1000.0
                    photo_paths[sc.index] = p
                    completed_imgs += 1
                    if on_progress:
                        on_progress({
                            "stage": "images",
                            "done_scenes": completed_imgs,
                            "total_scenes": len(scenes),
                            "cache_hits": cache_hits,
                            "first_image_ms": round(first_image_ms, 1),
                            "scene_index": sc.index,
                            "provider_used": used_p,
                        })

            await asyncio.gather(*(do_img(sc) for sc in scenes))

    # Overlap subtitle PNG creation AND HD web photo search simultaneously!
    sub_concat_file, _ = await asyncio.gather(build_sub_pngs(), fetch_all_photos())

    # Save crisp scene gallery thumbnails in parallel now that both photos & sample subs exist
    async def make_prev(sc: SceneSpec):
        prev_jpg = work_dir / f"s{sc.index:02d}_preview.jpg"
        await asyncio.to_thread(
            _save_preview_thumbnail,
            photo_paths[sc.index],
            sample_sub_per_scene.get(sc.index),
            brand_png,
            layout,
            width,
            height,
            bg_rgb,
            prev_jpg,
        )
        preview_paths[sc.index] = prev_jpg

    await asyncio.gather(*(make_prev(sc) for sc in scenes))

    # 3. Render photo scene clips concurrently without CPU thread thrashing
    enc_sem = asyncio.Semaphore(2)
    done_clips = 0
    clip_paths_map: Dict[int, Path] = {}

    async def render_one(idx: int, sc: SceneSpec):
        nonlocal done_clips
        clip_p = work_dir / f"clip_{sc.index:02d}.mp4"
        async with enc_sem:
            await asyncio.to_thread(
                _render_photo_scene_clip,
                ffmpeg,
                photo_paths[sc.index],
                layout,
                clip_p,
                sc.frame_count,
                width,
                height,
                fps,
                bg_hex,
                motion,
                idx % 2 == 0,
                mask_png,
            )
        clip_paths_map[sc.index] = clip_p
        done_clips += 1
        if on_progress:
            on_progress({
                "stage": "rendering",
                "done_scenes": done_clips,
                "total_scenes": len(scenes),
                "cache_hits": cache_hits,
                "first_image_ms": round(first_image_ms or 0.0, 1),
            })

    await asyncio.gather(*(render_one(idx, sc) for idx, sc in enumerate(scenes)))
    clip_paths = [clip_paths_map[sc.index] for sc in scenes]

    # 4. Assemble final YouTube-quality MP4 with steady word-highlight subtitles + brand badge + audio
    if on_progress:
        on_progress({
            "stage": "muxing",
            "done_scenes": len(scenes),
            "total_scenes": len(scenes),
            "cache_hits": cache_hits,
            "first_image_ms": round(first_image_ms or 0.0, 1),
        })

    info = await asyncio.to_thread(
        _assemble_youtube_mp4,
        ffmpeg,
        clip_paths,
        sub_concat_file,
        brand_png,
        layout,
        audio_path,
        out_mp4,
        target_duration_ms,
        target_frames,
        fps,
        highlight_rgb,
        width,
        height,
        work_dir,
    )

    # 5. Automatically generate a high-impact YouTube thumbnail using the best fetched real photo!
    best_scene = next(
        (sc for sc in scenes if sc.provider_used not in ("", "clean-graphic") and sc.index in photo_paths),
        scenes[0],
    )
    thumb_path = out_mp4.with_name(f"{out_mp4.stem}_thumbnail.jpg")
    thumb_title_eff = (thumbnail_title or "").strip() or best_scene.headline or best_scene.keywords.title()
    thumb_w, thumb_h = (1280, 720) if width >= height else (1080, 1920)
    await asyncio.to_thread(
        generate_video_thumbnail,
        photo_paths[best_scene.index],
        thumb_title_eff,
        brand_name,
        bg_color,
        text_color,
        highlight_color,
        thumb_path,
        thumbnail_style if thumbnail_style in ("split", "full_bleed", "minimal_white") else "split",
        thumb_w,
        thumb_h,
    )

    out_ms = int(info.get("duration_ms", 0))
    actual_frames = round((out_ms / 1000.0) * fps) if out_ms else target_frames
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    return {
        "width": width,
        "height": height,
        "fps": fps,
        "target_frames": target_frames,
        "actual_frames": actual_frames,
        "frame_drift": actual_frames - target_frames,
        "target_duration_ms": target_duration_ms,
        "output_duration_ms": out_ms,
        "output_duration_formatted": format_duration_precise(out_ms),
        "target_duration_formatted": format_duration_precise(target_duration_ms),
        "output_bytes": out_mp4.stat().st_size if out_mp4.exists() else 0,
        "word_states": sum(1 for s in sub_segs if s["words"]),
        "speech_aligned": bool(speech_regions),
        "thumbnail_path": str(thumb_path),
        "thumbnail_photo_path": str(photo_paths[best_scene.index]),
        "thumbnail_title": thumb_title_eff,
        "thumbnail_style": thumbnail_style,
        "cache_hits": cache_hits,
        "cache_hit_pct": round((cache_hits / len(scenes)) * 100, 1) if scenes else 0.0,
        "first_image_ms": round(first_image_ms or elapsed_ms, 1),
        "elapsed_ms": elapsed_ms,
        "scene_images": {str(sc.index): str(preview_paths[sc.index]) for sc in scenes},
        "providers_summary": {
            p: sum(1 for sc in scenes if sc.provider_used == p)
            for p in {sc.provider_used for sc in scenes if sc.provider_used}
        },
    }
