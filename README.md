# SwaraSRT (`స్వర SRT`) — Low-Latency Telugu SRT to Voice Studio

A fast, interactive MVP web studio that converts **Telugu `.srt` subtitle files** into natural neural speech with **Female (`te-IN-ShrutiNeural`)** and **Male (`te-IN-MohanNeural`)** voices — engineered for **low latency**, **concurrent throughput**, and **instant voice switching**.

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
- **Clean Exports**: download MP3, download both voices as ZIP, or export cleaned SRT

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
- `GET /api/jobs/{job_id}/audio` — stream or download final MP3
- `GET /api/jobs/{job_id}/bundle` — download Male + Female ZIP archive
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

## Docker

```bash
docker build -t swarasrt .
docker run -p 8000:8000 swarasrt
```

## License

MIT
