# SwaraSRT — System Architecture

SwaraSRT is engineered for **low-latency**, **natural-sounding**, and **sample-accurate** Telugu SRT-to-Voice generation with exact video duration synchronization.

---

## 1. High-Level System Architecture

![SwaraSRT System Architecture](images/system-architecture.svg)

### Layer Breakdown

| Layer | Files | Responsibilities |
|---|---|---|
| **Client (Web Studio)** | `static/index.html`, `static/styles.css`, `static/app.js` | Zero-build vanilla ES modules, clean white/black/blue UI with Telugu button labels, drag-and-drop SRT & video upload, inline cue editor, Canvas Web Audio waveform player, live SSE chunk map, synced video preview with A/B voice switching. |
| **API Gateway** | `app/main.py` | FastAPI async server serving REST routes, Server-Sent Events (`GET /api/jobs/{id}/events`), low-latency MP3 pass-through streaming (`POST /api/stream-cue`, `GET /api/preview`), range-request video preview (`GET /api/videos/{id}`), and artifact downloads. |
| **SRT Parser & Chunker** | `app/srt_parser.py` | UTF-8/UTF-16 BOM-safe SRT parsing, HTML/ASS tag stripping, ZWNJ normalization (`Platform‌కు` → `Platform కు`), smart sentence/voice-override chunking, and proportional timestamp scaling (`scale_cues_to_duration`). |
| **Concurrent TTS Engine** | `app/tts_engine.py` | Async worker pool (`asyncio.Semaphore(1–10)`) calling Microsoft `edge-tts` (`te-IN-ShrutiNeural` Female, `te-IN-MohanNeural` Male) with exponential backoff retry, per-key `asyncio.Lock` deduplication, pass-through streaming, and sharded SHA-256 RAM+Disk caching. |
| **Audio Sync & Video Muxer** | `app/audio_merger.py` | Lossless ID3-safe MP3 frame concatenation (fast continuous mode), `trim_pcm_silence()` dead-air removal, elastic phrase-group tempo scheduling via chained `ffmpeg` `atempo`, NumPy int32 sample-accurate timeline mixing, and instant `-c:v copy` MP4 muxing with optional ducked background audio. |

---

## 2. Exact Video & SRT Sync Pipeline

![SwaraSRT Exact Video and SRT Sync Pipeline](images/sync-pipeline.svg)

### Why Elastic Sync Sounds Natural

1. **Silence Trimming:** `edge-tts` pads every individual cue with ~`200 ms` leading + `150–300 ms` trailing dead air (`44–51 s` wasted across 135 cues). `trim_pcm_silence()` removes that dead air with a `25 ms` safety pad and `8 ms` linear fade-in/out so syllables never clip.
2. **Elastic Phrase Grouping:** Consecutive cues separated by `< 1.0 s` share one phrase window. When a tight cue runs long, slack is borrowed from trailing pauses (and large preceding idle gaps when available), applying **one smooth uniform `atempo` ratio** across the phrase instead of erratic spikes.
3. **Sample-Accurate Video Lock:** All cues are mixed onto a 24 kHz mono PCM timeline via NumPy and trimmed/padded to the exact uploaded video duration (`Δ -3 ms` on the 135-cue demo).
4. **Instant MP4 Muxing:** Muxes the synced Telugu voiceover into the uploaded video using `-c:v copy` (no video re-encoding) with optional ducked original background audio (`0%–50%`).

---

## 3. Low-Latency Streaming & SHA-256 Caching Flow

![SwaraSRT Low-Latency Streaming and SHA-256 Caching Flow](images/caching-latency-flow.svg)

### Measured Benchmarks (`What_is_Linux_GI_Ventures_te.srt` — 135 Cues, `08:39.923`)

| Scenario | TTFA | Total Time | Cache Hit | Max / Avg Tempo |
|---|---|---|---|---|
| **Cold Batch (SRT Time-Synced)** | `1.16 s` | `47.19 s` | `0%` | `1.217× / 1.107×` |
| **Warm Re-Run (100% Cached)** | `4 ms` | `21.91 s` | `100%` | `1.217× / 1.107×` |
| **Smoke Test (2 Chunks, Cached)** | `1.9 ms` | `1.9 ms` | `100%` | `1.000×` |
| **Locked Video Duration Drift** | — | — | — | `Δ -3 ms` (`0` overlaps) |
