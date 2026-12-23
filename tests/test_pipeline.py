"""Automated tests for SwaraSRT parser, chunker, cache, MP3 concatenation, and FastAPI routes."""

from pathlib import Path
from fastapi.testclient import TestClient

from app.audio_merger import concat_mp3_fast, strip_id3_tags
from app.main import app
from app.srt_parser import (
    build_continuous_chunks,
    clean_subtitle_text,
    ms_to_srt_timestamp,
    parse_srt_summary,
    serialize_srt,
)
from app.tts_engine import cache_key_for, format_pitch, format_rate, format_volume

SAMPLE_SRT = Path(__file__).resolve().parent.parent / "samples" / "What_is_Linux_GI_Ventures_te.srt"


def test_clean_zwnj_preserves_english_and_telugu():
    raw = "Global Infoventure\nPlatform\u200cకు స్వాగతం. <i>Linux</i> system\u200cపై నడుస్తుంది."
    cleaned = clean_subtitle_text(raw, normalize_zwnj=True)
    assert "Platform కు" in cleaned
    assert "system పై" in cleaned
    assert "<i>" not in cleaned
    assert "\u200c" not in cleaned


def test_parse_demo_srt_and_chunking():
    assert SAMPLE_SRT.exists(), "Demo SRT should be bundled"
    content = SAMPLE_SRT.read_text(encoding="utf-8-sig")
    cues, summary = parse_srt_summary(content, normalize_zwnj=True)
    assert summary["cue_count"] == 135
    assert summary["duration_ms"] > 500_000
    assert cues[0].start_ms == 600
    assert "స్వాగతం" in cues[0].text
    assert "Global Infoventure" in cues[0].text

    chunks = build_continuous_chunks(cues, default_voice="te-IN-ShrutiNeural", max_chars=850)
    assert 5 <= len(chunks) <= 25
    assert all(ch.text.strip() for ch in chunks)
    assert all(ch.voice == "te-IN-ShrutiNeural" for ch in chunks)


def test_roundtrip_serialize_srt():
    content = SAMPLE_SRT.read_text(encoding="utf-8-sig")
    cues, _ = parse_srt_summary(content)
    exported = serialize_srt(cues[:5])
    reparsed, summary = parse_srt_summary(exported)
    assert summary["cue_count"] == 5
    assert reparsed[0].start_ms == cues[0].start_ms
    assert ms_to_srt_timestamp(cues[0].start_ms) == "00:00:00,600"


def test_voice_override_forces_chunk_split():
    sample = """1
00:00:00,000 --> 00:00:02,000
నమస్కారం.

2
00:00:02,100 --> 00:00:04,000
నేను మోహన్.
"""
    cues, _ = parse_srt_summary(sample)
    cues[0].voice = "te-IN-ShrutiNeural"
    cues[1].voice = "te-IN-MohanNeural"
    chunks = build_continuous_chunks(cues, default_voice="te-IN-ShrutiNeural", max_chars=850)
    assert len(chunks) == 2
    assert chunks[0].voice == "te-IN-ShrutiNeural"
    assert chunks[1].voice == "te-IN-MohanNeural"


def test_cache_key_and_prosody_formatting():
    k1 = cache_key_for("హలో", "te-IN-ShrutiNeural", "+0%", "+0Hz", "+0%")
    k2 = cache_key_for("హలో", "te-IN-MohanNeural", "+0%", "+0Hz", "+0%")
    k3 = cache_key_for("హలో", "te-IN-ShrutiNeural", "+10%", "+0Hz", "+0%")
    assert k1 != k2 and k1 != k3
    assert format_rate(15) == "+15%"
    assert format_pitch(-5) == "-5Hz"
    assert format_volume(0) == "+0%"


def test_strip_id3_and_concat(tmp_path: Path):
    # Minimal fake ID3v2 header of 10-byte payload
    id3_header = b"ID3\x03\x00\x00\x00\x00\x00\x0a" + (b"\x00" * 10)
    frame_a = b"\xff\xfb\x50\x00" + b"AAAA"
    frame_b = b"\xff\xfb\x50\x00" + b"BBBB"
    p1 = tmp_path / "c1.mp3"
    p2 = tmp_path / "c2.mp3"
    out = tmp_path / "merged.mp3"
    p1.write_bytes(id3_header + frame_a)
    p2.write_bytes(id3_header + frame_b + b"TAG" + b"\x00" * 125)

    assert strip_id3_tags(p2.read_bytes()) == frame_b
    concat_mp3_fast([p1, p2], out)
    assert out.read_bytes() == id3_header + frame_a + frame_b


def test_api_endpoints():
    client = TestClient(app)

    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "SwaraSRT" in r_home.text

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_voices = client.get("/api/voices")
    assert r_voices.status_code == 200
    ids = {v["id"] for v in r_voices.json()["voices"]}
    assert ids == {"te-IN-ShrutiNeural", "te-IN-MohanNeural"}

    r_demo = client.get("/api/demo-srt")
    assert r_demo.status_code == 200
    demo = r_demo.json()
    assert demo["summary"]["cue_count"] == 135

    r_upload = client.post(
        "/api/parse-srt",
        files={"file": ("test.srt", SAMPLE_SRT.read_bytes(), "text/plain")},
    )
    assert r_upload.status_code == 200
    assert r_upload.json()["summary"]["cue_count"] == 135

    r_paste = client.post("/api/parse-text", json={"content": "నమస్కారం!\nఇది తెలుగు టెస్ట్."})
    assert r_paste.status_code == 200
    assert r_paste.json()["summary"]["cue_count"] == 2

    r_export = client.post("/api/export-srt", json={"cues": demo["cues"][:3]})
    assert r_export.status_code == 200
    assert "-->" in r_export.text
