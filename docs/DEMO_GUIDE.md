# SwaraSRT — Live Demo & Stakeholder Sharing Guide

> **SwaraSRT** turns any `.srt` subtitle file or plain-text script into **studio-synced audio across 10 Indian languages (21 neural voices)**, **multi-language translated SRTs**, **losslessly muxed MP4 videos**, and **YouTube/Shorts-ready branded videos with steady word/phrase/karaoke subtitles & auto-generated thumbnails** — all at **\$0 API cost** in MVP mode.

---

## 1. Quick Links (Shareable)

- **GitHub Repository:** [https://github.com/sivamohanbabu/telugu-srt-voice-studio](https://github.com/sivamohanbabu/telugu-srt-voice-studio)
- **Docker Hub Image:** [https://hub.docker.com/r/veludurthi/swarasrt](https://hub.docker.com/r/veludurthi/swarasrt)
- **Model Costing & Official References:** [docs/MODEL_COSTING_AND_REFERENCES.md](./MODEL_COSTING_AND_REFERENCES.md)
- **System Architecture & Diagrams:** [docs/ARCHITECTURE.md](./ARCHITECTURE.md)
- **Sample 3-Minute English Script:** [samples/AI_For_All_3min_en.srt](../samples/AI_For_All_3min_en.srt) *(42 cues · 424 words · exact `03:00.000`)*
- **Sample 8m 40s Telugu Script:** [samples/What_is_Linux_GI_Ventures_te.srt](../samples/What_is_Linux_GI_Ventures_te.srt) *(135 cues · `08:39.923`)*

---

## 2. End-to-End Pipeline Snapshot

```mermaid
flowchart LR
    A["1 SRT / Script / Video"] --> B["SRT Translator<br/>(10 Indian Languages)"]
    A --> C["Single & Batch<br/>Neural Voice Studio<br/>(21 Male/Female Voices)"]
    B --> C
    C --> D["Silence Trim + Exact<br/>Video-Length Sync<br/>(0 ms Drift Target)"]
    D --> E["Lossless MP4 Mux<br/>(-c:v copy + Ducking)"]
    A --> F["YouTube/Shorts<br/>Video Generator<br/>(Steady Highlight + Brand)"]
    C --> F
    F --> G["MP4 + 1280×720<br/>Auto Thumbnail"]
```

---

## 3. Ready-to-Share Announcement (Copy/Paste for Slack, Teams, WhatsApp, or Email)

> **Demo Ready: SwaraSRT — Multilingual Indian Voice & Video Studio**  
> We built **SwaraSRT**, a fast, interactive web studio that converts one SRT/script into:  
> 1. **Natural Male & Female Neural Audio** across **10 Indian languages (21 voices)** — Telugu, Hindi, Tamil, Kannada, Malayalam, Bengali, Marathi, Gujarati, Urdu, and Indian English.  
> 2. **1 SRT → All 10 Indian Language SRTs** with sentence-context translation, tech-term locking (`Linux`, `CPU`, `AI`), and 1-click send to parallel Batch Audio.  
> 3. **Exact Video-Length Sync & MP4 Muxing** (auto-removes excess dead silence on slower voices like Gujarati so audio never truncates or lags behind video).  
> 4. **YouTube & Reels/Shorts Video Generator** with steady word/phrase/karaoke subtitle highlights, custom colors, background-free creator branding, interactive photo picker (`Pexels`/`Pixabay`/Upload/Wikipedia), exact frames (`Δ +0f`), and auto-generated thumbnails.  
> 5. **Live Experiment Timer, 6-Metric KPI Strip & Benchmark History Log** across every operation.  
>  
> **Cost:** \$0/month for MVP/demos (optional Azure Speech SLA path documented for production).  
> **Repo:** https://github.com/sivamohanbabu/telugu-srt-voice-studio  
> **Costing & Official Docs:** https://github.com/sivamohanbabu/telugu-srt-voice-studio/blob/main/docs/MODEL_COSTING_AND_REFERENCES.md

---

## 4. How to Run the Demo (2 Minutes)

### Option A: Local Python (Latest `v3.2` — Recommended for Full Live Demo)
```powershell
git clone https://github.com/sivamohanbabu/telugu-srt-voice-studio.git
cd telugu-srt-voice-studio
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```
Open **`http://127.0.0.1:8001/`** (press `Ctrl + Shift + R` if refreshing an older cached tab).

### Option B: Docker Hub (Quick Container Demo)
```bash
docker pull veludurthi/swarasrt:latest
docker run -p 8000:8000 veludurthi/swarasrt:latest
```
Open **`http://localhost:8000/`** (or `http://127.0.0.1:8000/` on Windows).  
*(Note: rebuild/push a new tag after pulling the latest `v3.2` commits if you want Batch Studio, Translator, Telemetry, and Video Generator inside the container image.)*

---

## 5. Step-by-Step Live Demo Script (5–10 Minutes)

### Act 1 — Single SRT → Natural Indian Neural Voice *(1.5 min)*
1. Click **Load Demo SRT** (`What_is_Linux_GI_Ventures_te.srt`, 135 Telugu cues).
2. Point out the left-rail dropdowns: **1. Indian Language** (all 10 locales) and **2. Voice Profile** (21 neural voices with **▶ Sample** audition).
3. Toggle **Generate both Male & Female** for instant A/B comparison.
4. Click **Generate Telugu Audio** and watch:
   - The **Experiment Timer Bar** ticking live (`0.00s` → final time).
   - **First Audio (TTFA)** updating as Chunk 1 finishes so you can click **▶ Preview Chunk 1 Live** before the full file finishes.
   - All **6 KPIs** (`Cues`, `SRT Duration`, `First Audio (TTFA)`, `Total Synth Time`, `Cache Hit`, `Output Size`).

### Act 2 — Exact Video-Length Sync & MP4 Mux *(1.5 min)*
1. Upload a sample video in **Optional: Upload video for exact length sync & MP4 mux** (auto-detects duration in milliseconds, resolution, and fps).
2. Note how SwaraSRT handles slower voices like **Gujarati (`gu-IN-DhwaniNeural`)**: automatic dead-air trimming (`silenceremove`) removes long artificial pauses *before* applying smooth `atempo` so zero words are cut off and audio stays locked to the video.
3. Click **Muxed MP4** to preview/download the lossless `-c:v copy` video with optional background audio ducking.

### Act 3 — 1 SRT → All 10 Indian Languages + Parallel Batch *(2 min)*
1. Scroll to **SRT Translator (1 SRT → All Indian Languages)**.
2. Click **Choose SRT** and pick `samples/AI_For_All_3min_en.srt` (or click **Paste Script**).
3. Check **Telugu**, **Hindi**, **Tamil**, **Kannada** (or **Select All**) and click **Translate to Selected Languages**.
   - Emphasize **sentence-context translation** (fixes SVO → SOV Telugu grammar) and **Preserve Terms** (`Linux`, `CPU`, `AI`).
4. Click **Send All to Batch Audio →** to auto-populate **Multi-Language Batch Studio**, select voices & `F+M` per language, set **Global Parallel Workers** (`10× Fast`), and click **Generate All Selected Languages**.
5. Grab **Download All (ZIP)** containing every language's MP3s & synced SRTs.

### Act 4 — YouTube / Reels / Shorts Video Generator & Auto Thumbnail *(2 min)*
1. Scroll to **Script / SRT + Audio → YouTube-Style Video Generator**.
2. Load `AI_For_All_3min_en.srt` (or paste 4 short lines) and click **Use Last Audio** (enables **speech-energy audio-locked word highlighting**).
3. Show the studio controls:
   - **Social Media Format:** `1280×720`, `1920×1080`, `1080×1920 (9:16 Reels/Shorts/TikTok)`, `1080×1080 (1:1)`, `1080×1350 (4:5)`.
   - **Custom Colors:** Video Background Color, Active Word Highlight swatch (e.g., **YouTube Yellow `#facc15`**), auto-contrasting text.
   - **Highlight Style / Pace:** **Smooth Fill (Calm · Pro)** *(default karaoke)*, **Phrase Pill (2–3 Words)**, or **Single Word (Balanced)**.
   - **Brand Name (Watermark):** type a creator/channel name — renders cleanly with **zero background box, border, or dot**.
   - *(Tip for vibrant 4K stock photos during the demo: expand **Optional: Add Free Pexels / Pixabay API Key** and paste a free key from `pexels.com/api`.)*
4. Click **1. Build Scene Plan** → demonstrate **`⇄ Swap Photo`** (visual picker) and **`↑ Upload Photo`** per clip.
5. Click **2. Generate Images & Render MP4** → point out **`EXACT FRAMES` (`Δ +0f`)**, the background-free brand text, steady highlight pill, and the **Generated Thumbnail** panel (edit headline, switch **YouTube Split / Full-Bleed / Minimal White**, click **Regenerate Thumbnail**, and **Download Thumbnail (JPG)**).

### Act 5 — Live Telemetry & Run Log *(30 sec)*
1. Scroll back to the top **Experiment Timer Bar** and click **Run Log (`N`)**.
2. Walk stakeholders through the side-by-side benchmark table comparing latency, TTFA, cache hit %, and output size across every step of the demo.

---

## 6. Verified Engineering Benchmarks

| Capability | Verified Result |
| --- | --- |
| **Automated Test Suite (`tests/test_pipeline.py`)** | **14 / 14 passed** (parsing, ZWNJ, cache, concat, video sync/mux, elastic trim, embed MP4, batch studio, translator, exact-frame video & thumbnail) |
| **Frame-Exact Video Sync (`1280×720 @ 25 fps`)** | **`EXACT FRAMES · 454/454` (`Δ +0f`)** in **`13.18s`** (`3.00s` TTFA) with 4 distinct HD photos |
| **Smooth Highlight Pacing (`AI_For_All_3min_en.srt`, `180s`)** | **`0` flashes `< 0.25s`** (fixed down from `155` flashes in early linear weighting); `karaoke` min `0.28s`, `phrase` median `1.04s` |
| **Gujarati Slow-Voice Sync (`e9940c5cb93a`, `522.9s` video)** | Dead-air removal trimmed **`110.4s`** of silence on the existing MP3 and raised continuous safety fit so zero speech is truncated; verified `drift_ms: 0` on `1.60×` synthetic overflow test |
| **Sentence-Context SRT Translation (135 cues × 4 langs)** | Completed in **`12.99s`** with exact timestamps preserved |

---

## 7. Official Reference Links

| Resource | URL |
| --- | --- |
| **SwaraSRT GitHub** | [https://github.com/sivamohanbabu/telugu-srt-voice-studio](https://github.com/sivamohanbabu/telugu-srt-voice-studio) |
| **SwaraSRT Docker Hub** | [https://hub.docker.com/r/veludurthi/swarasrt](https://hub.docker.com/r/veludurthi/swarasrt) |
| **`edge-tts` (Free Neural TTS)** | [https://github.com/rany2/edge-tts](https://github.com/rany2/edge-tts) |
| **Azure AI Speech Pricing (Prod TTS)** | [https://azure.microsoft.com/pricing/details/cognitive-services/speech-services/](https://azure.microsoft.com/pricing/details/cognitive-services/speech-services/) |
| **Azure AI Translator Pricing** | [https://azure.microsoft.com/pricing/details/translator/](https://azure.microsoft.com/pricing/details/translator/) |
| **Pexels API (Free 4K Stock Photos)** | [https://www.pexels.com/api/](https://www.pexels.com/api/) |
| **Pixabay API (Free HD Stock Photos)** | [https://pixabay.com/api/docs/](https://pixabay.com/api/docs/) |
| **Openverse API (Creative Commons)** | [https://api.openverse.org/v1/](https://api.openverse.org/v1/) |
| **MediaWiki Action API (Wikipedia)** | [https://www.mediawiki.org/wiki/API:Main_page](https://www.mediawiki.org/wiki/API:Main_page) |
| **Google Custom Search JSON API** *(sunsets Jan 1, 2027)* | [https://developers.google.com/custom-search/v1/overview](https://developers.google.com/custom-search/v1/overview) |
| **FFmpeg Documentation** | [https://ffmpeg.org/documentation.html](https://ffmpeg.org/documentation.html) |
| **FastAPI Documentation** | [https://fastapi.tiangolo.com/](https://fastapi.tiangolo.com/) |
