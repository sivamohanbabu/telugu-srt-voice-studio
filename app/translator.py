"""Sentence-context, timestamp-preserving SRT translator for all 10 Indian languages.

Why sentence-context beats cue-by-cue SRT translation (especially for Telugu, Hindi, Tamil, etc.):
  English is SVO while Indian languages are SOV. When one English sentence is split across
  2-4 subtitle cues, translating each cue alone breaks verbs, pronouns, and word order
  (e.g., "sits between..." -> "కూర్చునే సాఫ్ట్‌వేర్" or "...will / do on DGX" -> "చేయండి").

This engine:
  1. Groups consecutive SRT cues into COMPLETE sentences (until . ? ! or long pause >= 1.2s).
  2. Translates each complete sentence with full grammatical context (Google GTX + MyMemory fallback).
  3. Protects technical/brand terms (Linux, DGX, Ubuntu, CPU, RAM...) so they stay intact.
  4. Projects each translated sentence cleanly back onto the original cue timestamps at natural
     punctuation/word boundaries — preserving 100% EXACT cue count and timings.
  5. Normalizes ZWNJ/suffix spacing for crisp TTS pronunciation in Telugu & all Indic scripts.
  6. Caches full sentences on disk via SHA-256 (tr_v2) for instant repeat runs.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import httpx

from .srt_parser import Cue, serialize_srt

LOCALE_TO_LANG: Dict[str, str] = {
    "auto": "auto",
    "te-IN": "te",
    "hi-IN": "hi",
    "ta-IN": "ta",
    "kn-IN": "kn",
    "ml-IN": "ml",
    "bn-IN": "bn",
    "mr-IN": "mr",
    "gu-IN": "gu",
    "ur-IN": "ur",
    "en-IN": "en",
}

GTX_URL = "https://translate.googleapis.com/translate_a/single"
MYMEMORY_URL = "https://api.mymemory.translated.net/get"
SEPARATOR_LINE = "[[[SWT_SEP]]]"
SENTENCE_END_RE = re.compile(r"""[.?!।\u0964\u0965]["')\]”’]*\s*$""")
MULTISPACE_RE = re.compile(r"\s+")
ZWNJ = "\u200c"
ZWJ = "\u200d"


def _cache_key(text: str, src: str, tgt: str) -> str:
    payload = f"tr_v4|{src}|{tgt}|{text.strip()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _protect_terms(text: str, terms: List[str]) -> Tuple[str, List[Tuple[str, str]]]:
    """Replace technical terms with neutral tokens so MT doesn't mangle them."""
    if not terms:
        return text, []
    protected = text
    mapping: List[Tuple[str, str]] = []
    for term in sorted({t.strip() for t in terms if t.strip()}, key=len, reverse=True):
        rx = re.compile(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])")
        if rx.search(protected):
            token = f"ZXQ{len(mapping)}QXZ"
            protected = rx.sub(token, protected)
            mapping.append((token, term))
    return protected, mapping


def _restore_terms(text: str, mapping: List[Tuple[str, str]]) -> str:
    out = text
    for token, term in mapping:
        # Handle occasional spaces inserted by MT inside token
        num = re.search(r"\d+", token)
        if num:
            flex = rf"Z\s*X\s*Q\s*{num.group(0)}\s*Q\s*X\s*Z"
            out = re.sub(flex, term, out, flags=re.IGNORECASE)
        else:
            out = re.sub(re.escape(token), term, out, flags=re.IGNORECASE)
    return out


def polish_indic_text(text: str, target_locale: str) -> str:
    """Clean MT punctuation artifacts while preserving proper Indic ZWNJ conjuncts."""
    out = (text or "")
    # Clean accidental separator leaks
    out = re.sub(r"\[\[\[?\s*SWT_SEP\s*\]?\]\]", " ", out, flags=re.IGNORECASE)
    # Remove stray spaces before punctuation (including Devanagari danda & Urdu comma)
    out = re.sub(r"\s+([,.;:?!।॥،؟])", r"\1", out)
    # Ensure a single space after sentence/clause punctuation when directly followed by a letter
    out = re.sub(r"([,;।॥])([^\s\d\"')\]”’])", r"\1 \2", out)
    # Convert ZWNJ ONLY between Latin word and Indic suffix (e.g. "Linux\u200cకు" -> "Linux కు")
    # while KEEPING native ZWNJ inside words like "సాఫ్ట్‌వేర్", "హార్డ్‌వేర్", "సిస్టమ్‌లో"!
    if target_locale != "en-IN":
        out = re.sub(
            rf"([A-Za-z0-9])\s*{ZWNJ}*([\u0600-\u06FF\u0900-\u0DFF])",
            r"\1 \2",
            out,
        )
    # Normalize whitespace
    out = MULTISPACE_RE.sub(" ", out).strip()
    return out


def _group_cues_into_sentences(
    cues: List[Cue],
    *,
    max_cues_per_group: int = 5,
    max_chars_per_group: int = 380,
    pause_split_ms: int = 1200,
) -> List[List[Cue]]:
    """Group consecutive fragmented subtitle cues into complete grammatical sentences."""
    if not cues:
        return []

    groups: List[List[Cue]] = []
    cur: List[Cue] = []
    cur_chars = 0

    for i, cue in enumerate(cues):
        cur.append(cue)
        cur_chars += len(cue.text) + 1

        next_cue = cues[i + 1] if i + 1 < len(cues) else None
        gap_ms = (next_cue.start_ms - cue.end_ms) if next_cue else 99_999
        ends_sentence = bool(SENTENCE_END_RE.search(cue.text.strip()))
        # Also split when next cue starts with a clear numbered question/section marker
        next_starts_new = bool(
            next_cue
            and re.match(r"^(Question\s+\d+|Answers?:|Let's\s|Now\s+let|So\s+which)", next_cue.text.strip(), re.I)
        )

        if (
            ends_sentence
            or gap_ms >= pause_split_ms
            or len(cur) >= max_cues_per_group
            or cur_chars >= max_chars_per_group
            or next_starts_new
            or next_cue is None
        ):
            groups.append(cur)
            cur = []
            cur_chars = 0

    return groups


# Short dangling connectors to avoid stranding at the very end of a subtitle cue
DANGLING_WORDS = {
    # English
    "a", "an", "the", "and", "or", "but", "of", "to", "in", "on", "for", "with", "that", "which", "will",
    # Telugu
    "ఒక", "మరియు", "లేదా", "కానీ", "అనే", "అని", "ఈ", "ఆ",
    # Hindi / Marathi
    "एक", "और", "या", "लेकिन", "का", "की", "के", "में", "पर", "को", "से", "कि", "आणि", "किंवा",
    # Tamil / Kannada / Malayalam
    "ஒரு", "மற்றும்", "அல்லது", "ಆದರೆ", "ಮತ್ತು", "ಅಥವಾ", "ഒരു", "എന്ന", "കൂടി",
}


def _project_sentence_to_cues(translated: str, group: List[Cue]) -> List[str]:
    """Split a translated full sentence cleanly across `len(group)` cue slots without dangling words."""
    k = len(group)
    if k == 1:
        return [translated.strip()]

    words = translated.strip().split()
    if not words:
        return [""] * k
    if len(words) <= k:
        return [words[i] if i < len(words) else "" for i in range(k)]

    # Weight each original cue by blended character length & duration share
    char_weights = [max(1, len(c.text.strip())) for c in group]
    dur_weights = [max(250, c.end_ms - c.start_ms) for c in group]
    c_sum = sum(char_weights)
    d_sum = sum(dur_weights)
    weights = [0.55 * (cw / c_sum) + 0.45 * (dw / d_sum) for cw, dw in zip(char_weights, dur_weights)]

    cuts: List[int] = [0]
    cum = 0.0
    for i in range(k - 1):
        cum += weights[i]
        ideal = int(round(cum * len(words)))
        min_pos = cuts[-1] + 1
        max_pos = len(words) - (k - 1 - i)
        ideal = max(min_pos, min(max_pos, ideal))

        best = ideal
        best_score = -99.0
        lo = max(min_pos, ideal - 2)
        hi = min(max_pos, ideal + 2)
        for pos in range(lo, hi + 1):
            prev_word = words[pos - 1]
            punct_bonus = 2.4 if re.search(r"[,;:—–\-।॥.?!،؟]$", prev_word) else 0.0
            bare_prev = re.sub(r"[,.;:?!।॥،؟\"'()]+$", "", prev_word).lower()
            dangle_penalty = -1.6 if bare_prev in DANGLING_WORDS else 0.0
            dist_penalty = abs(pos - ideal) * 0.45
            score = punct_bonus + dangle_penalty - dist_penalty
            if score > best_score:
                best_score = score
                best = pos
        cuts.append(best)
    cuts.append(len(words))

    pieces = [" ".join(words[cuts[i] : cuts[i + 1]]).strip() for i in range(k)]
    return pieces


class SRTTranslator:
    """Async sentence-context SRT translator with disk caching & exact timestamp preservation."""

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _cache_path(self, key: str) -> Path:
        sub = self.cache_dir / key[:2]
        sub.mkdir(parents=True, exist_ok=True)
        return sub / f"{key}.json"

    def _read_cache(self, text: str, src: str, tgt: str) -> Optional[str]:
        p = self._cache_path(_cache_key(text, src, tgt))
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8")).get("t")
            except Exception:
                return None
        return None

    def _write_cache(self, text: str, src: str, tgt: str, translated: str) -> None:
        p = self._cache_path(_cache_key(text, src, tgt))
        tmp = p.with_suffix(".part")
        try:
            tmp.write_text(json.dumps({"t": translated}, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, p)
        except OSError:
            pass

    async def _gtx_translate(
        self, client: httpx.AsyncClient, text: str, src: str, tgt: str
    ) -> str:
        params = {"client": "gtx", "sl": src, "tl": tgt, "dt": "t", "q": text}
        r = await client.get(GTX_URL, params=params, timeout=20.0)
        r.raise_for_status()
        data = r.json()
        if not data or not data[0]:
            raise RuntimeError("Empty translation payload from GTX")
        return "".join(part[0] for part in data[0] if part and part[0])

    async def _mymemory_translate(
        self, client: httpx.AsyncClient, text: str, src: str, tgt: str
    ) -> str:
        pair_src = "en" if src == "auto" else src
        params = {"q": text, "langpair": f"{pair_src}|{tgt}"}
        r = await client.get(MYMEMORY_URL, params=params, timeout=20.0)
        r.raise_for_status()
        data = r.json()
        translated = (data.get("responseData") or {}).get("translatedText")
        if not translated:
            raise RuntimeError("Empty response from MyMemory")
        return translated

    async def _translate_one_raw(
        self, client: httpx.AsyncClient, text: str, src: str, tgt: str
    ) -> str:
        for attempt in range(2):
            try:
                return (await self._gtx_translate(client, text, src, tgt)).strip()
            except Exception:
                await asyncio.sleep(0.3 * (attempt + 1))
        return (await self._mymemory_translate(client, text, src, tgt)).strip()

    async def translate_cues(
        self,
        cues: List[Cue],
        source_locale: str,
        target_locale: str,
        *,
        preserve_terms: Optional[List[str]] = None,
        max_batch_chars: int = 1600,
    ) -> Tuple[List[Cue], dict]:
        """Translate cues using FULL sentence context, then project cleanly back onto cue timings."""
        src = LOCALE_TO_LANG.get(source_locale, source_locale.split("-")[0] or "auto")
        tgt = LOCALE_TO_LANG.get(target_locale, target_locale.split("-")[0])

        if src == tgt and src != "auto":
            return [
                Cue(c.index, c.start_ms, c.end_ms, c.text, c.voice) for c in cues
            ], {
                "target_locale": target_locale,
                "cache_hits": len(cues),
                "total_cues": len(cues),
                "sentence_groups": len(cues),
            }

        terms = preserve_terms or []
        groups = _group_cues_into_sentences(cues)
        group_texts = [
            MULTISPACE_RE.sub(" ", " ".join(c.text.strip() for c in grp)).strip()
            for grp in groups
        ]

        group_results: List[Optional[str]] = [None] * len(groups)
        cache_hits = 0
        misses: List[Tuple[int, str, List[Tuple[str, str]]]] = []

        for g_idx, g_text in enumerate(group_texts):
            if not g_text:
                group_results[g_idx] = ""
                continue
            cached = self._read_cache(g_text, src, tgt)
            if cached is not None:
                group_results[g_idx] = cached
                cache_hits += len(groups[g_idx])
            else:
                prot, mp = _protect_terms(g_text, terms)
                misses.append((g_idx, prot, mp))

        if misses:
            async with httpx.AsyncClient(
                headers={"User-Agent": "Mozilla/5.0 (compatible; SwaraSRT/2.0)"}
            ) as client:
                batches: List[List[Tuple[int, str, List[Tuple[str, str]]]]] = []
                cur: List[Tuple[int, str, List[Tuple[str, str]]]] = []
                cur_len = 0
                for item in misses:
                    add_len = len(item[1]) + len(SEPARATOR_LINE) + 2
                    if cur and cur_len + add_len > max_batch_chars:
                        batches.append(cur)
                        cur = []
                        cur_len = 0
                    cur.append(item)
                    cur_len += add_len
                if cur:
                    batches.append(cur)

                for batch in batches:
                    if len(batch) == 1:
                        g_idx, prot, mp = batch[0]
                        raw_tr = await self._translate_one_raw(client, prot, src, tgt)
                        tr = polish_indic_text(_restore_terms(raw_tr, mp), target_locale)
                        group_results[g_idx] = tr
                        self._write_cache(group_texts[g_idx], src, tgt, tr)
                        continue

                    joined = f"\n{SEPARATOR_LINE}\n".join(item[1] for item in batch)
                    try:
                        tr_joined = await self._gtx_translate(client, joined, src, tgt)
                        parts = re.split(r"\s*\[\[\[\s*SWT_SEP\s*\]\]\]\s*", tr_joined)
                        if len(parts) == len(batch):
                            for (g_idx, _prot, mp), part in zip(batch, parts):
                                tr = polish_indic_text(_restore_terms(part.strip(), mp), target_locale)
                                group_results[g_idx] = tr
                                self._write_cache(group_texts[g_idx], src, tgt, tr)
                            continue
                    except Exception:
                        pass

                    # Safe per-sentence fallback
                    for g_idx, prot, mp in batch:
                        raw_tr = await self._translate_one_raw(client, prot, src, tgt)
                        tr = polish_indic_text(_restore_terms(raw_tr, mp), target_locale)
                        group_results[g_idx] = tr
                        self._write_cache(group_texts[g_idx], src, tgt, tr)

        # Project each full translated sentence back onto its original cue timestamps
        translated_cues: List[Cue] = []
        for g_idx, grp in enumerate(groups):
            full_tr = group_results[g_idx] if group_results[g_idx] is not None else group_texts[g_idx]
            split_texts = _project_sentence_to_cues(full_tr, grp)
            for cue, piece in zip(grp, split_texts):
                translated_cues.append(
                    Cue(
                        index=cue.index,
                        start_ms=cue.start_ms,
                        end_ms=cue.end_ms,
                        text=piece,
                        voice=None,
                    )
                )

        return translated_cues, {
            "target_locale": target_locale,
            "cache_hits": cache_hits,
            "total_cues": len(cues),
            "sentence_groups": len(groups),
        }

    async def translate_to_many(
        self,
        cues: List[Cue],
        source_locale: str,
        target_locales: List[str],
        *,
        preserve_terms: Optional[List[str]] = None,
        concurrency: int = 4,
    ) -> Dict[str, Tuple[List[Cue], str, dict]]:
        """Translate one SRT into multiple Indian languages concurrently with sentence context."""
        sem = asyncio.Semaphore(max(1, min(6, concurrency)))
        out: Dict[str, Tuple[List[Cue], str, dict]] = {}

        async def worker(loc: str) -> None:
            async with sem:
                tcues, stats = await self.translate_cues(
                    cues, source_locale, loc, preserve_terms=preserve_terms
                )
                srt_text = serialize_srt(tcues)
                out[loc] = (tcues, srt_text, stats)

        await asyncio.gather(*(worker(loc) for loc in target_locales))
        return out
