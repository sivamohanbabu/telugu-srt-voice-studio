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

---

## 4. Step-by-Step Process Diagrams (Mermaid)

### 4.1 End-to-End SRT to Voice Workflow

```mermaid
flowchart TD
    A["1. Open SwaraSRT Studio (localhost:8000)"] --> B["2. Choose Indian Language (10 Locales)"]
    B --> C["3. Choose Voice Profile (21 Neural Voices)"]
    C --> D["4. Upload .SRT / Paste Script / Load Demo SRT"]
    D --> E["5. Parse & Normalize Text (UTF-8/16, ZWNJ Fix)"]
    E --> F{"6. Optional: Video Uploaded?"}
    F -- Yes --> G["Probe Exact Video Duration via ffmpeg"]
    G --> H["Optional: Scale SRT Timestamps to Video Length"]
    F -- No --> I["Use Original SRT Timestamps"]
    H --> J{"7. Select Synthesis Mode"}
    I --> J
    J -- "Continuous Flow (Fastest)" --> K["Group Cues into Natural Sentence Chunks"]
    J -- "SRT Time-Synced (Exact)" --> L["Synthesize Individual Cues"]
    K --> M["8. Async Worker Pool (Semaphore 1-10 + SHA-256 Cache)"]
    L --> M
    M --> N["9. Live SSE Progress + Early Chunk 1 Playback"]
    N --> O{"Mode?"}
    O -- Continuous --> P["ID3-Safe Lossless MP3 Concat"]
    O -- Time-Synced --> Q["Trim Dead Air + Elastic Phrase Sync + NumPy Mix"]
    P --> R["10. Output MP3 + Verified Synced SRT"]
    Q --> R
    R --> S{"Video Attached?"}
    S -- Yes --> T["Instant Stream-Copy Mux (-c:v copy) -> MP4"]
    S -- No --> U["Play / A-B Compare / Download"]
    T --> U
```

### 4.2 Exact Timing & Silence-Trimmed Sync Pipeline

```mermaid
flowchart LR
    S1["1. Raw edge-tts MP3 (200ms lead + 180ms trail air)"] --> S2["2. ffmpeg Decode (24 kHz Mono PCM)"]
    S2 --> S3["3. trim_pcm_silence (25ms pad + 8ms fade)"]
    S3 --> S4["4. Elastic Phrase Grouping (gap < 1.0s)"]
    S4 --> S5["5. Uniform ffmpeg atempo (default cap 1.32x)"]
    S5 --> S6["6. NumPy Sample-Accurate Mix (apad + atrim)"]
    S6 --> S7["7. Exact Output MP3 + Synced SRT (drift -3ms)"]
```

### 4.3 Standalone Embed Audio into Video Process

```mermaid
flowchart TD
    V1["1. Upload Any Video (MP4, MOV, MKV, WebM, AVI)"] --> V3["3. Probe Both Durations via ffmpeg"]
    V2["2. Upload Any Audio (MP3, WAV, M4A, AAC, OGG, FLAC)"] --> V3
    V3 --> V4{"4. Choose Length Sync Mode"}
    V4 -- "pad_trim" --> V5["Pad Silence or Trim to Exact Video Length"]
    V4 -- "atempo" --> V6["Smoothly Adjust Audio Speed to Fit Video"]
    V4 -- "shortest" --> V7["Stop Output When Shorter Stream Ends"]
    V5 --> V8["5. Mix Optional Original Audio Bed (0-100%) + New Volume"]
    V6 --> V8
    V7 --> V8
    V8 --> V9["6. Lossless Video Mux (-c:v copy, AAC 128k)"]
    V9 --> V10["7. Inline MP4 Preview + One-Click Download"]
```

### 4.4 Low-Latency Request & Caching Sequence

```mermaid
sequenceDiagram
    participant U as User Browser
    participant API as FastAPI (main.py)
    participant E as TTSEngine (tts_engine.py)
    participant C as SHA-256 Cache (RAM + Disk)
    participant T as Microsoft edge-tts (WSS)

    U->>API: POST /api/jobs (SRT cues, voice, prosody)
    API-->>U: Return job_id immediately
    U->>API: GET /api/jobs/{id}/events (SSE)
    loop For each chunk (up to 6 concurrent)
        E->>C: Check sha256(voice, rate, pitch, volume, text)
        alt Cache Hit
            C-->>E: Return cached MP3 (~2-4ms)
        else Cache Miss
            E->>T: WebSocket synthesis stream
            T-->>E: Neural MP3 audio bytes
            E->>C: Save to RAM LRU + .cache/tts/
        end
        API-->>U: SSE progress + latency chip
    end
    API-->>U: SSE done (output MP3, synced SRT, optional MP4)
```

### 4.5 Build, Test & Run With Docker Hub

```mermaid
flowchart LR
    D1["1. Build Image (docker build)"] --> D2["2. Test #1 Local Container (6/6 Checks)"]
    D2 --> D3["3. Push to Docker Hub (veludurthi/swarasrt:v1.2 & latest)"]
    D3 --> D4["4. Fresh Pull From Docker Hub"]
    D4 --> D5["5. Test #2 Clean Pull PORT=7860 (6/6 Checks)"]
    D5 --> D6["6. Run Locally (http://localhost:8000) or Cloud ($PORT)"]
```

