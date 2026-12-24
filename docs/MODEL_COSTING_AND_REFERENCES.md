# SwaraSRT — Model Costing, Limits & Official References

> Last verified: **December 24, 2026**  
> Purpose: Executive / engineering cost breakdown for running **SwaraSRT** in MVP (zero-cost) mode vs. production (SLA-backed) mode, with official vendor documentation and pricing links.

---

## 1. Executive Summary

| Mode | Monthly API Cost (MVP / Demo) | Best For | Key Trade-off |
| --- | --- | --- | --- |
| **Current Default (Zero-Cost Stack)** | **\$0 / month** | Demos, internal tools, prototyping, hackathons | Unofficial TTS endpoint (`edge-tts`) has no SLA; Wikipedia/Openverse photos vary in modern stock style |
| **Recommended Free-Key Upgrade** | **\$0 / month** | YouTube creators, small teams, vibrant social reels | Free Pexels/Pixabay keys deliver 4K modern stock photos; still uses `edge-tts` for free TTS |
| **Production SLA Stack** | **~\$15 / 1M chars** (after `500k` free/mo) | Commercial SaaS, enterprise localization, guaranteed uptime | Official Azure AI Speech SLA + commercial licenses + optional paid translation API |

> **Cost Note:** All audio alignment, dead-air trimming, exact-frame MP4 video rendering, animated/steady word-highlight subtitles, brand watermarking, thumbnail generation, and caching run **100% locally on CPU** via `FFmpeg`, `Pillow`, and `NumPy` at **\$0 per render**.

---

## 2. Component-by-Component Model & API Costing

### A. Text-to-Speech (Neural Voices — 10 Indian Languages, 21 Voices)

| Model / Service | Cost | Free Tier / Quota | SLA & Commercial Terms | Official Reference |
| --- | --- | --- | --- | --- |
| **`edge-tts`** *(currently used)* | **\$0 (Free)** | No published fixed quota (subject to throttling) | Unofficial wrapper over Microsoft Edge Read Aloud; **no SLA** — recommended for MVP/demo only | [rany2/edge-tts (GitHub)](https://github.com/rany2/edge-tts) |
| **Azure AI Speech — Neural (F0)** *(drop-in prod upgrade)* | **\$0 (Free)** | **500,000 characters / month** (renews monthly, does not expire) | Official Microsoft Cloud API | [Azure Speech Pricing](https://azure.microsoft.com/pricing/details/cognitive-services/speech-services/) |
| **Azure AI Speech — Neural (S0)** *(pay-as-you-go)* | **\$15.00 / 1M characters** | Charged after 500k free/mo | Official SLA, enterprise compliance | [Azure Speech Pricing](https://azure.microsoft.com/pricing/details/cognitive-services/speech-services/) |
| **Azure AI Speech — Neural HD** *(optional premium)* | **\$22.00 / 1M characters** | — | Official SLA, highest expressiveness | [Azure Speech Pricing](https://azure.microsoft.com/pricing/details/cognitive-services/speech-services/) |
| **Azure AI Speech — Commitment Tiers** *(high volume)* | Down to **\$6.00 / 1M characters** | Monthly pre-committed blocks | Official SLA, lowest unit cost | [Azure Speech Pricing](https://azure.microsoft.com/pricing/details/cognitive-services/speech-services/) |

**Supported Indian Neural Locales (10 locales / 21 voices):**  
`te-IN` (Shruti F, Mohan M) · `hi-IN` (Swara F, Madhur M) · `ta-IN` (Pallavi F, Valluvar M) · `kn-IN` (Sapna F, Gagan M) · `ml-IN` (Sobhana F, Midhun M) · `bn-IN` (Tanishaa F, Bashkar M) · `mr-IN` (Aarohi F, Manohar M) · `gu-IN` (Dhwani F, Niranjan M) · `ur-IN` (Gul F, Salman M) · `en-IN` (Neerja F, Neerja Expressive F, Prabhat M).

---

### B. SRT Translation (1 Source SRT → Up to 10 Indian Languages)

| Service / Engine | Cost | Free Tier / Quota | Notes | Official Reference |
| --- | --- | --- | --- | --- |
| **Google Translate GTX + MyMemory fallback** *(currently used)* | **\$0 (Free)** | Unofficial public endpoint; cached locally by SHA-256 | Zero API key; sentence-context translation preserves grammar & tech terms (`Linux`, `CPU`, `DGX`, etc.) | [MyMemory Translation API](https://mymemory.translated.net/doc/spec.php) |
| **Azure AI Translator** *(optional prod upgrade)* | Paid per char | **2M chars / month free (F0)** | Official SLA for commercial localization pipelines | [Azure Translator Pricing](https://azure.microsoft.com/pricing/details/translator/) |

---

### C. Visual Media Search & Thumbnail Sources (Video Generator)

| Provider | Cost | Free Tier / Rate Limit | Quality & Status | Official Reference |
| --- | --- | --- | --- | --- |
| **Pexels API** *(recommended)* | **\$0 (Free)** | **200 req/hr · 20,000 req/mo** (no paid tier; higher limits available on approval) | Modern 4K stock photos (portrait & landscape); requires visible attribution to Pexels | [Pexels API Docs](https://www.pexels.com/api/) |
| **Pixabay API** *(recommended)* | **\$0 (Free)** | **100 req/min** (commercial & non-commercial allowed) | Modern HD stock photography; cache results per guidelines | [Pixabay API Docs](https://pixabay.com/api/docs/) |
| **Wikipedia PageImages API** *(built-in zero-key)* | **\$0 (Free)** | Public rate-limited; descriptive `User-Agent` required | High factual accuracy; archival/encyclopedia style (filtered for color photos) | [MediaWiki Action API](https://www.mediawiki.org/wiki/API:Main_page) |
| **Openverse API** *(built-in zero-key)* | **\$0 (Free)** | Public Creative Commons index; rate-limited anonymously | Wide CC photo catalog; auto-deduplicated per video | [Openverse API Docs](https://api.openverse.org/v1/) |
| **Google Custom Search JSON API** *(legacy optional)* | **\$0** up to 100/day, then **\$5 / 1,000 queries** (max 10k/day) | **Closed to new customers; shuts down January 1, 2027** | Legacy only — prefer **Pexels** or **Pixabay** for new setups | [Google Custom Search JSON API](https://developers.google.com/custom-search/v1/overview) |
| **Pollinations.ai** *(optional AI fallback)* | Free / rate-limited (`402` on heavy anonymous use) | Dynamic per-IP limits | Auto-falls back to stock/Wikipedia/graphic when throttled | [Pollinations.ai](https://pollinations.ai/) |
| **Custom Upload / Swap Photo** *(built-in)* | **\$0 (Local)** | Unlimited | Upload any JPG/PNG/WEBP directly per clip (e.g., Canva, Gemini, ChatGPT, or camera shots) | Built into SwaraSRT UI |

> **Important Update:** Google's Custom Search JSON API is **closed to new customers** and scheduled to sunset on **January 1, 2027**. Use **Pexels** or **Pixabay** free API keys (saved locally in browser `localStorage`) for reliable modern 4K stock imagery.

---

### D. Local Processing, Audio/Video Sync & Rendering Engine

| Component | Cost | Role in SwaraSRT | Official Reference |
| --- | --- | --- | --- |
| **FastAPI + Uvicorn** | **\$0 (MIT)** | Async API server, SSE real-time progress streaming, static UI | [FastAPI Docs](https://fastapi.tiangolo.com/) |
| **FFmpeg** (`imageio-ffmpeg` bundled) | **\$0 (LGPL/GPL)** | Exact duration probing, `silenceremove`, `atempo` elastic sync, lossless `-c:v copy` MP4 mux, H.264/AAC encoding | [FFmpeg Official Docs](https://ffmpeg.org/documentation.html) |
| **Pillow + NumPy** | **\$0 (HPND / BSD)** | Steady word/phrase/karaoke subtitle strips, background-free brand text, thumbnails, B&W/diagram filtering, PCM speech-energy envelope alignment | [Pillow Docs](https://pillow.readthedocs.io/) · [NumPy Docs](https://numpy.org/doc/) |
| **SHA-256 Disk + RAM Cache** | **\$0 (Local)** | Eliminates repeat TTS, translation, and image calls (`0%` extra cost on re-renders) | Local `.cache/` directory |

---

## 3. Real-World Monthly Cost Estimator

Assumptions based on actual project sample files:
- **Short social video (`AI_For_All_3min_en.srt`):** ~**2,650 characters** (~3 min, 42 cues, 424 words)
- **Long explainer (`What_is_Linux_GI_Ventures_te.srt`):** ~**8,000 characters** (~8m 40s, 135 cues)

| Usage Scenario | Est. TTS Characters / Mo | Current Stack (`edge-tts` + Free APIs) | Production Stack (Azure S0 Neural + Free Pexels/Pixabay) |
| --- | --- | --- | --- |
| **10 short videos** (1 language) | ~26,500 chars | **\$0.00** | **\$0.00** *(within 500k free tier)* |
| **50 short videos** (1 language) | ~132,500 chars | **\$0.00** | **\$0.00** *(within 500k free tier)* |
| **50 long videos** (1 language) | ~400,000 chars | **\$0.00** | **\$0.00** *(within 500k free tier)* |
| **200 short videos** (1 language) | ~530,000 chars | **\$0.00** | **\$0.45 / mo** *(30k overage × \$15/1M)* |
| **50 short videos × 10 Indian languages** | ~1,325,000 chars | **\$0.00** | **\$12.38 / mo** *(825k overage × \$15/1M)* |
| **200 long videos × 10 Indian languages** | ~16,000,000 chars | **\$0.00** | **~\$232.50 / mo** *(or lower with Azure Commitment Tiers down to \$6/1M)* |

*Note: Local SHA-256 caching reduces repeat synthesis and translation cost to **\$0.00** when regenerating videos, adjusting colors/branding, or tweaking speed/sync settings.*

---

## 4. Recommended Cost-Optimization Practices in SwaraSRT

1. **Always keep SHA-256 caching enabled:** Re-rendering a video with a new thumbnail, brand name, background color, or highlight style never re-bills TTS or translation.
2. **Use `edge-tts` for drafts, Azure Speech S0 for final commercial masters:** Draft timing and A/B Male/Female voice selection are free; switch only final high-value exports to SLA-backed Azure Neural voices when going commercial.
3. **Add free Pexels & Pixabay keys in the UI:** Eliminates archival Wikipedia photos and keeps stock imagery at **\$0 / month** with clear licensing.
4. **Self-host rendering via Docker:** Avoids paid cloud transcoding APIs (like Creatomate/Shotstack) — every MP4 render uses local `FFmpeg` at **\$0 per minute of video**.
5. **Prefer `Continuous Flow` + automatic silence trimming:** Saves unnecessary pause inflation on slower Indian voices (e.g., Gujarati `gu-IN-DhwaniNeural` saved **110.4s** of dead silence in live testing without speeding up natural speech).

---

## 5. Official Repository & Container References

- **Excel Costing Workbook (Laptop / DGX Spark / DGX H100 / B200):** [docs/SwaraSRT_Costing_and_Official_References.xlsx](./SwaraSRT_Costing_and_Official_References.xlsx)
- **GitHub Source Code:** [sivamohanbabu/telugu-srt-voice-studio](https://github.com/sivamohanbabu/telugu-srt-voice-studio)
- **Docker Hub Image:** [veludurthi/swarasrt](https://hub.docker.com/r/veludurthi/swarasrt)
- **Architecture Diagrams:** [docs/ARCHITECTURE.md](./ARCHITECTURE.md)
- **Live Demo & Sharing Guide:** [docs/DEMO_GUIDE.md](./DEMO_GUIDE.md)
