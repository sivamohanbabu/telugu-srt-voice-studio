"""Fast, accurate, timestamp-preserving SRT translator for all 10 Indian languages.

Uses Google Translate's neural GTX endpoint (via httpx async) with:
  - Batched multi-cue packing (~15x fewer HTTP calls than cue-by-cue)
  - Strict line-count verification with automatic per-cue retry fallback
  - Automatic MyMemory fallback if rate-limited
  - Optional technical-term preservation (keeps terms like Linux, DGX, API intact)
  - SHA-256 disk caching (.cache/translations/) for near-instant repeat runs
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

# Map SwaraSRT Indian locale codes -> ISO translation codes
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


def _cache_key(text: str, src: str, tgt: str) -> str:
    payload = f"tr_v1|{src}|{tgt}|{text.strip()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _protect_terms(text: str, terms: List[str]) -> Tuple[str, List[Tuple[str, str]]]:
    """Replace technical terms with neutral tokens so MT doesn't transliterate/mangle them."""
    if not terms:
        return text, []
    protected = text
    mapping: List[Tuple[str, str]] = []
    # Match longer terms first so "DGX OS" protects before "DGX"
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
        out = re.sub(re.escape(token), term, out, flags=re.IGNORECASE)
    return out


class SRTTranslator:
    """Async concurrent SRT translator with disk caching and exact cue-count guarantees."""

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
        params = {
            "client": "gtx",
            "sl": src,
            "tl": tgt,
            "dt": "t",
            "q": text,
        }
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
        # Fallback to MyMemory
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
        """Translate a list of Cue objects while preserving exact timestamps & cue count."""
        src = LOCALE_TO_LANG.get(source_locale, source_locale.split("-")[0] or "auto")
        tgt = LOCALE_TO_LANG.get(target_locale, target_locale.split("-")[0])

        # Same language shortcut
        if src == tgt and src != "auto":
            return [
                Cue(c.index, c.start_ms, c.end_ms, c.text, c.voice) for c in cues
            ], {"target_locale": target_locale, "cache_hits": len(cues), "total_cues": len(cues)}

        terms = preserve_terms or []
        results: List[Optional[str]] = [None] * len(cues)
        cache_hits = 0
        misses: List[Tuple[int, str, List[Tuple[str, str]]]] = []

        for i, c in enumerate(cues):
            cleaned = c.text.strip()
            if not cleaned:
                results[i] = ""
                continue
            cached = self._read_cache(cleaned, src, tgt)
            if cached is not None:
                results[i] = cached
                cache_hits += 1
            else:
                prot, mp = _protect_terms(cleaned, terms)
                misses.append((i, prot, mp))

        if misses:
            async with httpx.AsyncClient(
                headers={"User-Agent": "Mozilla/5.0 (compatible; SwaraSRT/1.3)"}
            ) as client:
                # Pack uncached cues into batches using a distinctive line separator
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
                        idx, prot, mp = batch[0]
                        tr = _restore_terms(await self._translate_one_raw(client, prot, src, tgt), mp)
                        results[idx] = tr
                        self._write_cache(cues[idx].text.strip(), src, tgt, tr)
                        continue

                    joined = f"\n{SEPARATOR_LINE}\n".join(item[1] for item in batch)
                    try:
                        tr_joined = await self._gtx_translate(client, joined, src, tgt)
                        # Split flexibly in case spaces appeared around brackets
                        parts = re.split(r"\s*\[\[\[\s*SWT_SEP\s*\]\]\]\s*", tr_joined)
                        if len(parts) == len(batch):
                            for (idx, _prot, mp), part in zip(batch, parts):
                                restored = _restore_terms(part.strip(), mp)
                                results[idx] = restored
                                self._write_cache(cues[idx].text.strip(), src, tgt, restored)
                            continue
                    except Exception:
                        pass

                    # Safe per-cue fallback guarantees 100% exact timestamp alignment
                    for idx, prot, mp in batch:
                        tr = _restore_terms(await self._translate_one_raw(client, prot, src, tgt), mp)
                        results[idx] = tr
                        self._write_cache(cues[idx].text.strip(), src, tgt, tr)

        translated_cues = [
            Cue(
                index=c.index,
                start_ms=c.start_ms,
                end_ms=c.end_ms,
                text=(results[i] if results[i] is not None else c.text).strip(),
                voice=None,
            )
            for i, c in enumerate(cues)
        ]
        return translated_cues, {
            "target_locale": target_locale,
            "cache_hits": cache_hits,
            "total_cues": len(cues),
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
        """Translate one SRT into multiple Indian languages concurrently."""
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
