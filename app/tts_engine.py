"""Async low-latency Indian Neural TTS engine powered by edge-tts with concurrent workers & caching."""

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

# All 10 verified Indian locales supported by edge-tts (21 neural voices total)
INDIAN_LANGUAGES: List[dict] = [
    {
        "locale": "te-IN",
        "name": "Telugu",
        "native_name": "తెలుగు",
        "sample_text": "నమస్కారం! మీ SRT ఫైల్‌ను వేగంగా మరియు సహజమైన స్వరంతో ఆడియోగా మార్చడానికి నేను సిద్ధంగా ఉన్నాను.",
    },
    {
        "locale": "hi-IN",
        "name": "Hindi",
        "native_name": "हिन्दी",
        "sample_text": "नमस्ते! मैं आपकी SRT फ़ाइल को तेज़ और प्राकृतिक आवाज़ में ऑडियो बनाने के लिए तैयार हूँ।",
    },
    {
        "locale": "ta-IN",
        "name": "Tamil",
        "native_name": "தமிழ்",
        "sample_text": "வணக்கம்! உங்கள் SRT கோப்பை விரைவாகவும் இயல்பான குரலுடனும் ஆடியோவாக மாற்ற நான் தயாராக உள்ளேன்.",
    },
    {
        "locale": "kn-IN",
        "name": "Kannada",
        "native_name": "ಕನ್ನಡ",
        "sample_text": "ನಮಸ್ಕಾರ! ನಿಮ್ಮ SRT ಫೈಲ್ ಅನ್ನು ವೇಗವಾಗಿ ಮತ್ತು ಸಹಜ ಧ್ವನಿಯಲ್ಲಿ ಆಡಿಯೋ ಆಗಿ ಪರಿವರ್ತಿಸಲು ನಾನು ಸಿದ್ಧನಾಗಿದ್ದೇನೆ.",
    },
    {
        "locale": "ml-IN",
        "name": "Malayalam",
        "native_name": "മലയാളം",
        "sample_text": "നമസ്കാരം! നിങ്ങളുടെ SRT ഫയൽ വേഗത്തിലും സ്വാഭാവിക ശബ്ദത്തിലും ഓഡിയോയാക്കാൻ ഞാൻ തയ്യാറാണ്.",
    },
    {
        "locale": "bn-IN",
        "name": "Bengali",
        "native_name": "বাংলা",
        "sample_text": "নমস্কার! আপনার SRT ফাইলটিকে দ্রুত এবং স্বাভাবিক কণ্ঠে অডিওতে রূপান্তর করতে আমি প্রস্তুত।",
    },
    {
        "locale": "mr-IN",
        "name": "Marathi",
        "native_name": "मराठी",
        "sample_text": "नमस्कार! तुमची SRT फाईल जलद आणि नैसर्गिक आवाजात ऑडिओमध्ये रूपांतरित करण्यासाठी मी तयार आहे.",
    },
    {
        "locale": "gu-IN",
        "name": "Gujarati",
        "native_name": "ગુજરાતી",
        "sample_text": "નમસ્તે! તમારી SRT ફાઇલને ઝડપથી અને કુદરતી અવાજમાં ઑડિયોમાં રૂપાંતરિત કરવા હું તૈયાર છું.",
    },
    {
        "locale": "ur-IN",
        "name": "Urdu",
        "native_name": "اردو",
        "sample_text": "السلام علیکم! میں آپ کی SRT فائل کو تیزی اور قدرتی آواز کے ساتھ آڈیو میں تبدیل کرنے کے لیے تیار ہوں۔",
    },
    {
        "locale": "en-IN",
        "name": "English (India)",
        "native_name": "Indian English",
        "sample_text": "Hello! I am ready to convert your subtitle script into clear, natural speech with low latency.",
    },
]

LANGUAGE_MAP: Dict[str, dict] = {lang["locale"]: lang for lang in INDIAN_LANGUAGES}

# Independent per-language sync & pacing profiles calibrated from live edge-tts benchmarks.
# Modifying one locale (e.g. Gujarati dead-air compaction) NEVER affects Telugu or English!
LANGUAGE_SYNC_PROFILES: Dict[str, dict] = {
    "te-IN": {
        "base_rate_percent": 0,
        "default_max_tempo": 1.22,
        "min_tempo": 0.90,
        "trim_threshold": 220,
        "trim_pad_ms": 25,
        "compact_internal_ms": 0,        # Preserve natural Telugu pauses untouched!
        "continuous_trim_edges": False,  # Do NOT aggressively strip Telugu continuous flow
        "split_gap_ms": 1000,
        "min_gap_ms": 40,
        "direction": "ltr",
        "natural_cps": 12.1,
        "default_cue_text": "కొత్త తెలుగు వాక్యం ఇక్కడ టైప్ చేయండి.",
    },
    "en-IN": {
        "base_rate_percent": 0,
        "default_max_tempo": 1.18,
        "min_tempo": 0.92,
        "trim_threshold": 200,
        "trim_pad_ms": 22,
        "compact_internal_ms": 420,      # Only trim long artificial internal pauses > 420ms
        "continuous_trim_edges": True,   # Removes ~25s/min of edge-tts dead air -> stays ~1.00x!
        "split_gap_ms": 950,
        "min_gap_ms": 40,
        "direction": "ltr",
        "natural_cps": 13.4,
        "default_cue_text": "Type a new English subtitle sentence here.",
    },
    "gu-IN": {
        "base_rate_percent": 0,
        "native_rate_offset": 25,        # Gujarati-only: edge-tts Dhwani/Niranjan speak ~25% slower natively
        "default_max_tempo": 1.28,       # Lets dense cues absorb overflow without cascading later cues
        "min_tempo": 0.92,
        "trim_threshold": 240,
        "trim_pad_ms": 22,
        "compact_internal_ms": 0,        # Disabled in Timeline: preserve natural Gujarati breaths & rhythm!
        "continuous_compact_ms": 650,    # Flow-only: trim dead multi-sentence gaps >650ms to 325ms
        "continuous_trim_edges": True,   # Trim edge-tts's 1-5.5s trailing dead air
        "split_gap_ms": 250,             # Tight anchoring -> median start drift +9ms, p90 +559ms, 0 overlaps!
        "max_borrow_ms": 200,            # Keep cues locked tightly to video transitions
        "min_gap_ms": 40,
        "direction": "ltr",
        "natural_cps": 11.2,
        "default_cue_text": "અહીં નવું ગુજરાતી વાક્ય લખો.",
    },
    "hi-IN": {
        "base_rate_percent": 0,
        "default_max_tempo": 1.28,
        "min_tempo": 0.90,
        "trim_threshold": 220,
        "trim_pad_ms": 22,
        "compact_internal_ms": 360,
        "continuous_trim_edges": True,
        "split_gap_ms": 1000,
        "min_gap_ms": 40,
        "direction": "ltr",
        "natural_cps": 11.4,
        "default_cue_text": "यहाँ नया हिन्दी वाक्य लिखें।",
    },
    "ta-IN": {
        "base_rate_percent": 0,
        "default_max_tempo": 1.26,
        "min_tempo": 0.90,
        "trim_threshold": 220,
        "trim_pad_ms": 25,
        "compact_internal_ms": 0,
        "continuous_trim_edges": False,
        "split_gap_ms": 1000,
        "min_gap_ms": 40,
        "direction": "ltr",
        "natural_cps": 11.6,
        "default_cue_text": "இங்கே புதிய தமிழ் வாக்கியத்தை எழுதவும்.",
    },
    "kn-IN": {
        "base_rate_percent": 0,
        "default_max_tempo": 1.24,
        "min_tempo": 0.90,
        "trim_threshold": 220,
        "trim_pad_ms": 22,
        "compact_internal_ms": 380,
        "continuous_trim_edges": True,
        "split_gap_ms": 1000,
        "min_gap_ms": 40,
        "direction": "ltr",
        "natural_cps": 13.2,
        "default_cue_text": "ಇಲ್ಲಿ ಹೊಸ ಕನ್ನಡ ವಾಕ್ಯವನ್ನು ಬರೆಯಿರಿ.",
    },
    "ml-IN": {
        "base_rate_percent": 0,
        "default_max_tempo": 1.20,
        "min_tempo": 0.92,
        "trim_threshold": 220,
        "trim_pad_ms": 22,
        "compact_internal_ms": 420,
        "continuous_trim_edges": True,
        "split_gap_ms": 950,
        "min_gap_ms": 40,
        "direction": "ltr",
        "natural_cps": 13.7,
        "default_cue_text": "ഇവിടെ പുതിയ മലയാളം വാക്യം ടൈപ്പ് ചെയ്യുക.",
    },
    "bn-IN": {
        "base_rate_percent": 0,
        "default_max_tempo": 1.22,
        "min_tempo": 0.90,
        "trim_threshold": 220,
        "trim_pad_ms": 22,
        "compact_internal_ms": 400,
        "continuous_trim_edges": True,
        "split_gap_ms": 1000,
        "min_gap_ms": 40,
        "direction": "ltr",
        "natural_cps": 13.1,
        "default_cue_text": "এখানে নতুন বাংলা বাক্য লিখুন।",
    },
    "mr-IN": {
        "base_rate_percent": 0,
        "default_max_tempo": 1.26,
        "min_tempo": 0.90,
        "trim_threshold": 220,
        "trim_pad_ms": 22,
        "compact_internal_ms": 380,
        "continuous_trim_edges": True,
        "split_gap_ms": 1000,
        "min_gap_ms": 40,
        "direction": "ltr",
        "natural_cps": 11.6,
        "default_cue_text": "येथे नवीन मराठी वाक्य लिहा.",
    },
    "ur-IN": {
        "base_rate_percent": 0,
        "default_max_tempo": 1.24,
        "min_tempo": 0.90,
        "trim_threshold": 220,
        "trim_pad_ms": 22,
        "compact_internal_ms": 380,
        "continuous_trim_edges": True,
        "split_gap_ms": 1000,
        "min_gap_ms": 40,
        "direction": "rtl",
        "natural_cps": 12.2,
        "default_cue_text": "یہاں نیا اردو جملہ لکھیں۔",
    },
}


def get_language_sync_profile(locale: str) -> dict:
    """Return an independent copy of the calibrated sync profile for a locale."""
    return dict(LANGUAGE_SYNC_PROFILES.get(locale) or LANGUAGE_SYNC_PROFILES["te-IN"])

# All 21 verified Indian neural voices from edge-tts
INDIAN_VOICES: List[dict] = [
    # Telugu
    {
        "id": "te-IN-ShrutiNeural",
        "name": "Shruti",
        "native_name": "శ్రుతి",
        "gender": "Female",
        "locale": "te-IN",
        "style": "Warm, clear & expressive",
        "sample_text": "నమస్కారం! నేను శ్రుతి. మీ తెలుగు SRT ఫైల్‌ను వేగంగా మరియు సహజమైన స్వరంతో ఆడియోగా మార్చడానికి నేను సిద్ధంగా ఉన్నాను.",
    },
    {
        "id": "te-IN-MohanNeural",
        "name": "Mohan",
        "native_name": "మోహన్",
        "gender": "Male",
        "locale": "te-IN",
        "style": "Deep, crisp & professional",
        "sample_text": "నమస్కారం! నేను మోహన్. తక్కువ లేటెన్సీతో స్పష్టమైన తెలుగు వాయిస్ ఓవర్‌ను రూపొందించడానికి నేను సిద్ధంగా ఉన్నాను.",
    },
    # Hindi
    {
        "id": "hi-IN-SwaraNeural",
        "name": "Swara",
        "native_name": "स्वरा",
        "gender": "Female",
        "locale": "hi-IN",
        "style": "Clear, natural & smooth",
        "sample_text": "नमस्ते! मैं स्वरा हूँ। आपकी हिन्दी SRT फ़ाइल को स्पष्ट और प्राकृतिक आवाज़ में बदलने के लिए तैयार हूँ।",
    },
    {
        "id": "hi-IN-MadhurNeural",
        "name": "Madhur",
        "native_name": "मधुर",
        "gender": "Male",
        "locale": "hi-IN",
        "style": "Warm, confident & steady",
        "sample_text": "नमस्ते! मैं मधुर हूँ। आपकी हिन्दी स्क्रिप्ट को तेज़ और स्पष्ट ऑडियो में बदलने के लिए तैयार हूँ।",
    },
    # Tamil
    {
        "id": "ta-IN-PallaviNeural",
        "name": "Pallavi",
        "native_name": "பல்லவி",
        "gender": "Female",
        "locale": "ta-IN",
        "style": "Clear, gentle & articulate",
        "sample_text": "வணக்கம்! நான் பல்லவி. உங்கள் தமிழ் SRT கோப்பை இயல்பான குரலுடன் ஆடியோவாக மாற்ற தயாராக உள்ளேன்.",
    },
    {
        "id": "ta-IN-ValluvarNeural",
        "name": "Valluvar",
        "native_name": "வள்ளுவர்",
        "gender": "Male",
        "locale": "ta-IN",
        "style": "Deep, crisp & authoritative",
        "sample_text": "வணக்கம்! நான் வள்ளுவர். தெளிவான தமிழ் குரல் பதிவை விரைவாக உருவாக்க நான் தயாராக உள்ளேன்.",
    },
    # Kannada
    {
        "id": "kn-IN-SapnaNeural",
        "name": "Sapna",
        "native_name": "ಸಪ್ನಾ",
        "gender": "Female",
        "locale": "kn-IN",
        "style": "Clear, bright & friendly",
        "sample_text": "ನಮಸ್ಕಾರ! ನಾನು ಸಪ್ನಾ. ನಿಮ್ಮ ಕನ್ನಡ SRT ಫೈಲ್ ಅನ್ನು ಸಹಜ ಧ್ವನಿಯಲ್ಲಿ ಆಡಿಯೋ ಆಗಿ ಮಾಡಲು ಸಿದ್ಧಳಾಗಿದ್ದೇನೆ.",
    },
    {
        "id": "kn-IN-GaganNeural",
        "name": "Gagan",
        "native_name": "ಗಗನ್",
        "gender": "Male",
        "locale": "kn-IN",
        "style": "Steady, crisp & professional",
        "sample_text": "ನಮಸ್ಕಾರ! ನಾನು ಗಗನ್. ನಿಮ್ಮ ಕನ್ನಡ ಸ್ಕ್ರಿಪ್ಟ್ ಅನ್ನು ಸ್ಪಷ್ಟ ಆಡಿಯೋ ಆಗಿ ಪರಿವರ್ತಿಸಲು ಸಿದ್ಧನಾಗಿದ್ದೇನೆ.",
    },
    # Malayalam
    {
        "id": "ml-IN-SobhanaNeural",
        "name": "Sobhana",
        "native_name": "ശോഭന",
        "gender": "Female",
        "locale": "ml-IN",
        "style": "Smooth, clear & warm",
        "sample_text": "നമസ്കാരം! ഞാൻ ശോഭന. നിങ്ങളുടെ മലയാളം SRT ഫയൽ സ്വാഭാവിക ശബ്ദത്തിൽ ഓഡിയോയാക്കാൻ തയ്യാറാണ്.",
    },
    {
        "id": "ml-IN-MidhunNeural",
        "name": "Midhun",
        "native_name": "മിഥുൻ",
        "gender": "Male",
        "locale": "ml-IN",
        "style": "Clear, poised & balanced",
        "sample_text": "നമസ്കാരം! ഞാൻ മിഥുൻ. വ്യക്തമായ മലയാളം വോയിസ് ഓവർ വേഗത്തിൽ തയ്യാറാക്കാൻ ഞാൻ തയ്യാറാണ്.",
    },
    # Bengali
    {
        "id": "bn-IN-TanishaaNeural",
        "name": "Tanishaa",
        "native_name": "তানিশা",
        "gender": "Female",
        "locale": "bn-IN",
        "style": "Expressive, soft & natural",
        "sample_text": "নমস্কার! আমি তানিশা। আপনার বাংলা SRT ফাইলটিকে স্বাভাবিক কণ্ঠে অডিওতে রূপান্তর করতে প্রস্তুত।",
    },
    {
        "id": "bn-IN-BashkarNeural",
        "name": "Bashkar",
        "native_name": "ভাস্কর",
        "gender": "Male",
        "locale": "bn-IN",
        "style": "Rich, clear & steady",
        "sample_text": "নমস্কার! আমি ভাস্কর। আপনার বাংলা স্ক্রিপ্ট থেকে স্পষ্ট অডিও তৈরি করতে আমি প্রস্তুত।",
    },
    # Marathi
    {
        "id": "mr-IN-AarohiNeural",
        "name": "Aarohi",
        "native_name": "आरोही",
        "gender": "Female",
        "locale": "mr-IN",
        "style": "Warm, clear & natural",
        "sample_text": "नमस्कार! मी आरोही. तुमची मराठी SRT फाईल नैसर्गिक आवाजात ऑडिओमध्ये रूपांतरित करण्यासाठी तयार आहे.",
    },
    {
        "id": "mr-IN-ManoharNeural",
        "name": "Manohar",
        "native_name": "मनोहर",
        "gender": "Male",
        "locale": "mr-IN",
        "style": "Deep, crisp & professional",
        "sample_text": "नमस्कार! मी मनोहर. तुमच्या मराठी स्क्रिप्टसाठी स्पष्ट व्हॉईसओव्हर तयार करण्यासाठी मी तयार आहे.",
    },
    # Gujarati
    {
        "id": "gu-IN-DhwaniNeural",
        "name": "Dhwani",
        "native_name": "ધ્વનિ",
        "gender": "Female",
        "locale": "gu-IN",
        "style": "Clear, pleasant & lively",
        "sample_text": "નમસ્તે! હું ધ્વનિ છું. તમારી ગુજરાતી SRT ફાઇલને કુદરતી અવાજમાં ઑડિયોમાં ફેરવવા તૈયાર છું.",
    },
    {
        "id": "gu-IN-NiranjanNeural",
        "name": "Niranjan",
        "native_name": "નિરંજન",
        "gender": "Male",
        "locale": "gu-IN",
        "style": "Warm, clear & steady",
        "sample_text": "નમસ્તે! હું નિરંજન છું. તમારી ગુજરાતી સ્ક્રિપ્ટ માટે સ્પષ્ટ ઑડિયો બનાવવા તૈયાર છું.",
    },
    # Urdu (India)
    {
        "id": "ur-IN-GulNeural",
        "name": "Gul",
        "native_name": "گل",
        "gender": "Female",
        "locale": "ur-IN",
        "style": "Graceful, clear & natural",
        "sample_text": "السلام علیکم! میں گل ہوں۔ آپ کی اردو SRT فائل کو قدرتی آواز میں آڈیو بنانے کے لیے تیار ہوں۔",
    },
    {
        "id": "ur-IN-SalmanNeural",
        "name": "Salman",
        "native_name": "سلمان",
        "gender": "Male",
        "locale": "ur-IN",
        "style": "Deep, clear & refined",
        "sample_text": "السلام علیکم! میں سلمان ہوں۔ آپ کے اردو اسکرپٹ کے لیے صاف اور واضح آڈیو بنانے کے لیے تیار ہوں۔",
    },
    # English (India)
    {
        "id": "en-IN-NeerjaNeural",
        "name": "Neerja",
        "native_name": "English (IN)",
        "gender": "Female",
        "locale": "en-IN",
        "style": "Clear, polished & natural",
        "sample_text": "Hello! I am Neerja. Ready to convert your subtitle script into crisp, natural Indian English audio.",
    },
    {
        "id": "en-IN-NeerjaExpressiveNeural",
        "name": "Neerja Expressive",
        "native_name": "Preview",
        "gender": "Female",
        "locale": "en-IN",
        "style": "Expressive & engaging (Preview)",
        "sample_text": "Hello! I am Neerja Expressive. Let us bring your video script to life with warm, dynamic narration!",
    },
    {
        "id": "en-IN-PrabhatNeural",
        "name": "Prabhat",
        "native_name": "English (IN)",
        "gender": "Male",
        "locale": "en-IN",
        "style": "Crisp, steady & professional",
        "sample_text": "Hello! I am Prabhat. Ready to generate fast, clear, timestamp-synced voiceover for your videos.",
    },
]

# Backward-compatible alias
TELUGU_VOICES = [v for v in INDIAN_VOICES if v["locale"] == "te-IN"]
VOICE_MAP: Dict[str, dict] = {v["id"]: v for v in INDIAN_VOICES}
VOICE_IDS = set(VOICE_MAP.keys())


def get_voice_meta(voice_id: str) -> dict:
    return VOICE_MAP.get(voice_id) or INDIAN_VOICES[0]


def get_dual_voice_pair(primary_voice_id: str) -> List[str]:
    """Return one Female + one Male voice from the same Indian language for A/B comparison."""
    meta = get_voice_meta(primary_voice_id)
    locale_voices = [v for v in INDIAN_VOICES if v["locale"] == meta["locale"]]
    female = next((v["id"] for v in locale_voices if v["gender"] == "Female"), None)
    male = next((v["id"] for v in locale_voices if v["gender"] == "Male"), None)
    pair: List[str] = []
    if primary_voice_id in (female, male):
        other = male if primary_voice_id == female else female
        pair.append(primary_voice_id)
        if other:
            pair.append(other)
    else:
        if female:
            pair.append(female)
        if male:
            pair.append(male)
    return pair or [meta["id"]]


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
        sub = self.cache_dir / key[:2]
        sub.mkdir(parents=True, exist_ok=True)
        return sub / f"{key}.mp3"

    def _remember(self, key: str, data: bytes) -> None:
        if len(data) > 512_000:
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
        if voice not in VOICE_IDS:
            voice = INDIAN_VOICES[0]["id"]

        rate = format_rate(rate_percent)
        pitch = format_pitch(pitch_hz)
        volume = format_volume(volume_percent)
        key = cache_key_for(text, voice, rate, pitch, volume)
        path = self._cache_path(key)

        t0 = time.perf_counter()
        if path.exists() and path.stat().st_size > 200:
            return path, True, (time.perf_counter() - t0) * 1000.0, path.stat().st_size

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
        if voice not in VOICE_IDS:
            voice = INDIAN_VOICES[0]["id"]

        rate = format_rate(rate_percent)
        pitch = format_pitch(pitch_hz)
        volume = format_volume(volume_percent)
        key = cache_key_for(text, voice, rate, pitch, volume)

        cached = self._mem_cache.get(key)
        if cached:
            yield cached
            return

        path = self._cache_path(key)
        if path.exists() and path.stat().st_size > 200:
            data = path.read_bytes()
            self._remember(key, data)
            yield data
            return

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
