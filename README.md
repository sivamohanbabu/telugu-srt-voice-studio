# SwaraSRT (`స్వర SRT`) — Low-Latency Telugu SRT to Voice Studio

A fast, interactive MVP web studio that converts **Telugu `.srt` subtitle files** into natural neural speech with **Female (`te-IN-ShrutiNeural`)** and **Male (`te-IN-MohanNeural`)** voices — engineered for **low latency**, **concurrent throughput**, and **instant voice switching**.

## UI Preview

![SwaraSRT Studio UI](docs/images/ui-screenshot.png)

## Documentation & Stakeholder Sharing

- **[Hardware & Model Costing Workbook (Excel `.xlsx`)](docs/SwaraSRT_Costing_and_Official_References.xlsx)** — 5-sheet formula-driven comparison across **Local Laptop**, **NVIDIA DGX Spark (128GB)**, **DGX H100**, and **DGX B200** (USD & INR) + 40 clickable official Microsoft/NVIDIA/API links.
- **[Model Costing & Official References](docs/MODEL_COSTING_AND_REFERENCES.md)** — \$0 MVP stack vs. Azure AI Speech production pricing, Pexels/Pixabay/Openverse/Wikipedia/Google CSE limits, monthly cost estimator, and official vendor links.
- **[Live Demo & Stakeholder Sharing Guide](docs/DEMO_GUIDE.md)** — ready-to-share announcement blurb, 5–10 min live demo script, verified benchmarks, and quick-start commands.
- **[System Architecture & Diagrams](docs/ARCHITECTURE.md)** — end-to-end SVGs and Mermaid flowcharts.

## Why It's Much Faster & More Efficient

Compared to a sequential Colab notebook loop (`await asyncio.sleep(1)` per chunk):

| Improvement | Legacy Sequential Script | **SwaraSRT Studio** |
|---|---|---|
| **Synthesis Execution** | Sequential loop + 1s delay | Concurrent async worker pool (`asyncio.Semaphore`, 1–10×) |
| **Time to First Audio (TTFA)** | Wait for entire 8+ min file | **Live Chunk 1 preview** & streaming `/api/stream-cue` |
| **Voice Switching & Re-runs** | Re-synthesizes everything | **SHA-256 disk + memory cache** (changed cues only) |
| **MP3 Assembly** | Raw binary append | ID3-header-safe lossless frame concat + optional **ffmpeg timestamp-synced timeline** |
| **Telugu + English Terms** | Raw text (ZWNJ glitches) | Smart ZWNJ normalization (`Platform‌కు` → `Platform కు`) |
| **Interactivity** | Run notebook cells | Drag-and-drop SRT, inline editor, live waveform, A/B voice switcher, SSE progress |

## Features

- **Instant Male / Female Voice Selector** with one-click voice audition (`Shruti` & `Mohan`)
- **Dual-Voice A/B Comparison Mode**: generate both tracks and switch mid-sentence without losing playback position
- **Two Synthesis Modes**:
  - **Continuous Flow** *(fastest)*: groups cues at natural sentence boundaries and synthesizes chunks in parallel
  - **SRT Time-Synced**: locks every cue to its exact SRT timestamp using `ffmpeg` (bundled via `imageio-ffmpeg`) with optional `atempo` slot fitting
- **Real-Time SSE Progress & Telemetry**: live TTFA, elapsed time, cache hit %, chunk latency chips, and output size
- **Interactive Cue Editor**: drag-and-drop upload, paste raw SRT or plain Telugu lines, inline editing, per-cue voice override (`Auto` / `F` / `M`), search filter, and instant **▶ Stream** per cue
- **Built-in Demo**: includes `samples/What_is_Linux_GI_Ventures_te.srt` (135 Telugu cues, ~8m40s)
- **Prosody Controls**: speaking rate, pitch, volume, parallel workers, and ZWNJ normalization
- **Exact Video Upload & Duration Sync**: upload `.mp4`, `.mov`, `.mkv`, `.webm`, `.m4v`, or `.avi` (or type a custom `MM:SS.mmm` target length) to auto-detect exact duration, resolution, and fps via `ffmpeg`
- **Match SRT Length**: proportionally scale all SRT timestamps to fit the uploaded video or custom duration (`POST /api/scale-srt`) with zero overlaps
- **Sample-Accurate Slot Fitting & Audit**: `atempo` tempo fitting (strict or gap-aware) + exact silence padding/trimming locked to `target_duration_ms`, plus a live **Exact Sync Audit** banner (`Target`, `Output Audio`, `Δ ms`, fitted cues)
- **Instant MP4 Video Muxing**: stream-copy (`-c:v copy`) the synced Telugu voiceover directly into the uploaded video with optional ducked original background audio (`0%–50%`)
- **Synced Video Preview Player**: live muted video preview synced with Telugu playback, live overlaid captions, and instant Male/Female A/B switching
- **Multi-Language Batch Studio (Parallel)**: upload separate `.srt` files for any or all **10 Indian languages** at once (smart bulk filename auto-matching for `*_te.srt`, `*_hi.srt`, `*_ta.srt`, etc.), choose Female/Male or **F+M** per language, synthesize through one shared global worker pool (`6×` / `10×` / `14×`), track live per-language SSE progress, and download all MP3s + synced SRTs + optional muxed MP4s in one organized **ZIP**
- **Embed Audio into Video**: standalone lossless `-c:v copy` muxer to combine any video with any new audio file
- **Clean Exports**: download MP3, **Synced SRT**, **Muxed MP4**, or full **Bundle ZIP**

## System Architecture

See the full engineering breakdown in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

![SwaraSRT System Architecture](docs/images/system-architecture.svg)

### Exact Video & SRT Sync Pipeline

![SwaraSRT Exact Video and SRT Sync Pipeline](docs/images/sync-pipeline.svg)

### Low-Latency Streaming & SHA-256 Caching

![SwaraSRT Low-Latency Streaming and SHA-256 Caching](docs/images/caching-latency-flow.svg)

### Step-by-Step Process (Mermaid)

```mermaid
flowchart LR
    A["1. Select Language & Voice (10 Locales / 21 Voices)"] --> B["2. Upload SRT or Video"]
    B --> C["3. Parse & ZWNJ Clean"]
    C --> D["4. Parallel TTS + SHA-256 Cache"]
    D --> E["5. Silence Trim & Elastic Sync"]
    E --> F["6. Download MP3 / Synced SRT / Muxed MP4"]
```

For full Mermaid diagrams (SRT workflow, exact sync pipeline, Embed Audio into Video, sequence diagram, and Docker Hub pipeline), see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#4-step-by-step-process-diagrams-mermaid).

## Quick Start

```bash
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Or on Windows, double-click **`run.bat`**. Then open `http://127.0.0.1:8000` in your browser and click **Load Demo SRT**.

## Running Tests

```bash
pytest -q
```

## API Endpoints

- `GET /api/health` — server health, ffmpeg availability, cache stats
- `GET /api/voices` — available Telugu neural voices
- `POST /api/parse-srt` — upload `.srt` file and parse into structured cues
- `POST /api/parse-text` — parse pasted SRT or plain Telugu lines
- `GET /api/demo-srt` — load the bundled Linux Telugu demo SRT
- `GET /api/preview` — stream instant Male/Female audition sample
- `POST /api/stream-cue` — low-latency live audio stream for a single cue
- `POST /api/jobs` — start concurrent batch synthesis job
- `GET /api/jobs/{job_id}/events` — SSE live progress & telemetry stream
- `GET /api/jobs/{job_id}/chunk/{index}` — early playback for finished chunks
- `POST /api/upload-video` — stream upload video and probe exact duration, resolution & fps
- `GET /api/videos/{video_id}` — stream uploaded video preview
- `DELETE /api/videos/{video_id}` — remove uploaded video
- `POST /api/scale-srt` — proportionally scale SRT cues to exact target duration
- `GET /api/jobs/{job_id}/audio` — stream or download final MP3
- `GET /api/jobs/{job_id}/video` — stream or download muxed MP4 with synced Telugu audio
- `GET /api/jobs/{job_id}/synced-srt` — download exact-duration verified SRT
- `GET /api/jobs/{job_id}/sync-report` — inspect exact per-cue duration & tempo fit audit
- `GET /api/jobs/{job_id}/bundle` — download MP3 + muxed MP4 + synced SRT ZIP archive
- `POST /api/export-srt` — export edited/cleaned SRT
- `DELETE /api/cache` — clear local TTS cache

## Project Structure

```text
telugu-srt-voice-studio/
├── app/
│   ├── main.py          # FastAPI REST, SSE & streaming endpoints
│   ├── srt_parser.py    # SRT parser, ZWNJ normalizer, smart chunker
│   ├── tts_engine.py    # Concurrent edge-tts engine + SHA-256 cache
│   └── audio_merger.py  # Lossless ID3-safe MP3 concat & ffmpeg timeline builder
├── static/
│   ├── index.html       # Responsive studio interface
│   ├── styles.css       # Dark obsidian studio theme
│   └── app.js           # SSE progress, Web Audio visualizer, cue sync
├── samples/
│   └── What_is_Linux_GI_Ventures_te.srt
├── tests/
│   └── test_pipeline.py
├── Dockerfile
├── requirements.txt
└── run.bat
```

## Free Cloud Deployment

### Option 1: Render (Free Docker Web Service — No Credit Card)
This repo includes [render.yaml](render.yaml) and a `${PORT:-8000}`-ready [Dockerfile](Dockerfile).

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/sivamohanbabu/telugu-srt-voice-studio)

1. Click **Deploy to Render** above and sign in with GitHub (`sivamohanbabu`).
2. Render automatically reads `render.yaml`, builds the Docker image, and gives you a live public `https://swarasrt-*.onrender.com` URL. *(Free tier sleeps after 15 min idle and wakes in ~30–60s.)*

### Option 2: Koyeb (Free Container from Docker Hub)
1. Sign in at https://app.koyeb.com → **Create Service** → **Docker**.
2. Image: `docker.io/veludurthi/swarasrt:latest` · Port: `8000` · Health check: `/api/health`.
3. Select the **Free** instance and click **Deploy**.

## Docker

Pull and run the official prebuilt image from [Docker Hub](https://hub.docker.com/r/veludurthi/swarasrt):

```bash
docker pull veludurthi/swarasrt:latest
docker run --rm -p 8000:8000 veludurthi/swarasrt:latest
```

Then open `http://127.0.0.1:8000`. Or build locally from source:

```bash
docker build -t veludurthi/swarasrt:latest .
docker run --rm -p 8000:8000 veludurthi/swarasrt:latest
```

## License

MIT
