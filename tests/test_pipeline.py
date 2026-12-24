"""Automated tests for SwaraSRT parser, chunker, cache, MP3 concatenation, and FastAPI routes."""

from pathlib import Path
from fastapi.testclient import TestClient

from app.audio_merger import (
    build_atempo_filter,
    concat_mp3_fast,
    get_ffmpeg_exe,
    mux_video_with_audio,
    probe_media_info,
    strip_id3_tags,
)
from app.main import app
from app.srt_parser import (
    build_continuous_chunks,
    clean_subtitle_text,
    format_duration_precise,
    ms_to_srt_timestamp,
    parse_duration_string,
    parse_srt_summary,
    scale_cues_to_duration,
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
    vdata = r_voices.json()
    assert len(vdata["languages"]) == 10
    assert len(vdata["voices"]) == 21
    assert vdata["default_locale"] == "te-IN"
    ids = {v["id"] for v in vdata["voices"]}
    assert {"te-IN-ShrutiNeural", "te-IN-MohanNeural", "hi-IN-SwaraNeural", "ta-IN-PallaviNeural", "en-IN-NeerjaNeural"}.issubset(ids)

    r_te = client.get("/api/voices?locale=te-IN")
    assert r_te.status_code == 200
    assert {v["id"] for v in r_te.json()["voices"]} == {"te-IN-ShrutiNeural", "te-IN-MohanNeural"}

    from app.tts_engine import get_dual_voice_pair
    assert set(get_dual_voice_pair("hi-IN-SwaraNeural")) == {"hi-IN-SwaraNeural", "hi-IN-MadhurNeural"}
    assert set(get_dual_voice_pair("ta-IN-ValluvarNeural")) == {"ta-IN-PallaviNeural", "ta-IN-ValluvarNeural"}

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

    r_scale = client.post(
        "/api/scale-srt",
        json={"cues": demo["cues"][:10], "target_duration_str": "01:00.000"},
    )
    assert r_scale.status_code == 200
    scaled_data = r_scale.json()
    assert scaled_data["target_duration_ms"] == 60_000
    assert scaled_data["cues"][-1]["end_ms"] <= 60_000


def test_scale_and_duration_helpers():
    assert parse_duration_string("08:40.500") == 520_500
    assert parse_duration_string("01:02:03,250") == 3_723_250
    assert parse_duration_string("45.2") == 45_200
    assert format_duration_precise(520_500) == "08:40.500"
    assert "atempo=2.0" in build_atempo_filter(2.8)
    assert "atempo=0.5" in build_atempo_filter(0.35)

    content = SAMPLE_SRT.read_text(encoding="utf-8-sig")
    cues, _ = parse_srt_summary(content)
    scaled_up = scale_cues_to_duration(cues, 600_000, preserve_lead_in=True)
    assert scaled_up[0].start_ms == cues[0].start_ms
    assert scaled_up[-1].end_ms == 600_000
    assert all(
        scaled_up[i].start_ms >= scaled_up[i - 1].end_ms
        for i in range(1, len(scaled_up))
    )

    scaled_down = scale_cues_to_duration(cues, 240_000, preserve_lead_in=False)
    assert scaled_down[-1].end_ms <= 240_000


def test_video_upload_exact_sync_and_mux(tmp_path: Path):
    import asyncio
    import subprocess
    from app.audio_merger import build_timeline_mp3

    ff = get_ffmpeg_exe()
    if not ff:
        return

    # 1. Generate a 6-second synthetic MP4 video with a sine audio track
    src_video = tmp_path / "sample.mp4"
    subprocess.run(
        [
            ff, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=0x101828:s=320x180:d=6:r=25",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
            str(src_video),
        ],
        check=True,
        timeout=30,
    )

    # 2. Upload via FastAPI and verify exact probed duration
    client = TestClient(app)
    r_up = client.post(
        "/api/upload-video",
        files={"file": ("sample.mp4", src_video.read_bytes(), "video/mp4")},
    )
    assert r_up.status_code == 200
    up = r_up.json()
    assert abs(up["duration_ms"] - 6000) <= 120
    assert up["width"] == 320 and up["height"] == 180
    assert up["has_audio"] is True

    # 3. Synthesize 2 short dummy MP3 tone clips & build exact 6000ms synced timeline
    clip_a = tmp_path / "a.mp3"
    clip_b = tmp_path / "b.mp3"
    subprocess.run(
        [ff, "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "sine=frequency=520:duration=1.8",
         "-ar", "24000", "-ac", "1", "-b:a", "48k", str(clip_a)],
        check=True,
    )
    subprocess.run(
        [ff, "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "sine=frequency=660:duration=2.4",
         "-ar", "24000", "-ac", "1", "-b:a", "48k", str(clip_b)],
        check=True,
    )

    out_mp3 = tmp_path / "synced.mp3"
    segs = [
        {"index": 1, "start_ms": 500, "end_ms": 2300, "path": clip_a, "text": "ఒకటి", "voice": "te-IN-ShrutiNeural"},
        {"index": 2, "start_ms": 3000, "end_ms": 4800, "path": clip_b, "text": "రెండు", "voice": "te-IN-ShrutiNeural"},
    ]
    _, report = asyncio.run(
        build_timeline_mp3(
            segs,
            out_mp3,
            auto_fit_tempo=True,
            strict_slot=True,
            target_duration_ms=up["duration_ms"],
        )
    )
    assert abs(report["output_duration_ms"] - up["duration_ms"]) <= 80
    assert report["cues_fitted"] == 1  # clip_b (2.4s) fitted into 1.8s slot!

    # 4. Mux synced audio back into MP4 with ducked background audio
    out_mp4 = tmp_path / "final_synced.mp4"
    asyncio.run(
        mux_video_with_audio(
            src_video,
            out_mp3,
            out_mp4,
            bg_volume=0.15,
            target_duration_ms=up["duration_ms"],
        )
    )
    final_info = probe_media_info(out_mp4)
    assert abs(final_info["duration_ms"] - up["duration_ms"]) <= 120
    assert final_info["has_audio"] is True

    # Cleanup uploaded video
    client.delete(f"/api/videos/{up['video_id']}")


def test_silence_trim_and_elastic_phrase_sync(tmp_path: Path):
    import asyncio
    import subprocess
    import wave
    import numpy as np
    from app.audio_merger import build_timeline_mp3, trim_pcm_silence

    # 1. Verify silence trimming removes leading & trailing dead air cleanly
    sr = 24000
    lead = np.zeros(int(0.25 * sr), dtype=np.int16)
    tone = (np.sin(2 * np.pi * 440 * np.arange(int(0.5 * sr)) / sr) * 12000).astype(np.int16)
    trail = np.zeros(int(0.25 * sr), dtype=np.int16)
    pcm = np.concatenate([lead, tone, trail]).tobytes()
    trimmed_bytes, trimmed_ms = trim_pcm_silence(pcm, sample_rate=sr, pad_ms=20)
    assert 430 <= trimmed_ms <= 490
    assert 500 <= (len(trimmed_bytes) / 2 / sr * 1000) <= 580

    # 2. Verify elastic phrase sync shares slack instead of spiking cue 1!
    ff = get_ffmpeg_exe()
    if not ff:
        return
    c1 = tmp_path / "c1.mp3"
    c2 = tmp_path / "c2.mp3"
    for p, dur in ((c1, 2.8), (c2, 1.4)):
        subprocess.run(
            [ff, "-y", "-hide_banner", "-loglevel", "error",
             "-f", "lavfi", "-i", f"sine=frequency=500:duration={dur}",
             "-ar", "24000", "-ac", "1", "-b:a", "48k", str(p)],
            check=True,
        )
    out = tmp_path / "elastic.mp3"
    segs = [
        {"index": 1, "start_ms": 1000, "end_ms": 2600, "path": c1, "text": "ఒకటి", "voice": "te-IN-ShrutiNeural"},
        {"index": 2, "start_ms": 2600, "end_ms": 5000, "path": c2, "text": "రెండు", "voice": "te-IN-ShrutiNeural"},
    ]
    _, rep = asyncio.run(
        build_timeline_mp3(segs, out, auto_fit_tempo=True, strict_slot=False, max_tempo=1.32, target_duration_ms=5200)
    )
    # Without elastic grouping, cue 1 would be 2.8 / 1.6 = 1.75x!
    # With elastic grouping across [1.0s, 5.18s], both share one smooth tempo (~1.02x)!
    assert rep["max_tempo_used"] <= 1.15
    assert rep["cues_overflow"] == 0
    assert abs(rep["drift_ms"]) <= 80


def test_embed_audio_into_video(tmp_path: Path):
    import subprocess

    ff = get_ffmpeg_exe()
    if not ff:
        return

    src_video = tmp_path / "vid.mp4"
    src_audio = tmp_path / "new_voice.mp3"
    subprocess.run(
        [
            ff, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=0x1e293b:s=320x180:d=5:r=25",
            "-f", "lavfi", "-i", "sine=frequency=330:duration=5",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
            str(src_video),
        ],
        check=True,
    )
    subprocess.run(
        [
            ff, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=660:duration=3",
            "-ar", "24000", "-ac", "1", "-b:a", "48k",
            str(src_audio),
        ],
        check=True,
    )

    client = TestClient(app)
    r = client.post(
        "/api/embed-audio-video",
        files={
            "video": ("vid.mp4", src_video.read_bytes(), "video/mp4"),
            "audio": ("new_voice.mp3", src_audio.read_bytes(), "audio/mpeg"),
        },
        data={"fit_mode": "pad_trim", "bg_volume": "0.2", "new_volume": "1.0"},
    )
    assert r.status_code == 200
    data = r.json()
    assert abs(data["output_duration_ms"] - data["video_duration_ms"]) <= 120
    assert data["output_bytes"] > 1000

    r_dl = client.get(data["preview_url"])
    assert r_dl.status_code == 200
    assert r_dl.headers["content-type"] == "video/mp4"

    # Also test atempo mode
    r2 = client.post(
        "/api/embed-audio-video",
        files={
            "video": ("vid.mp4", src_video.read_bytes(), "video/mp4"),
            "audio": ("new_voice.mp3", src_audio.read_bytes(), "audio/mpeg"),
        },
        data={"fit_mode": "atempo", "bg_volume": "0.0", "new_volume": "1.1"},
    )
    assert r2.status_code == 200
    assert r2.json()["tempo_used"] < 0.75


def test_multi_language_batch_job(tmp_path: Path):
    import io
    import time
    import zipfile
    import app.main as main_mod

    fake_mp3 = tmp_path / "fake.mp3"
    # Valid minimal MPEG-1 Layer III silence frame repeated
    fake_mp3.write_bytes(b"\xff\xfb\x50\x00" + b"\x00" * 2044)

    orig_fn = main_mod.engine.synthesize_to_file

    async def fake_synth(text, voice, **kwargs):
        return fake_mp3, True, 1.0, fake_mp3.stat().st_size

    main_mod.engine.synthesize_to_file = fake_synth
    try:
        with TestClient(app) as client:
            srt_te = "1\n00:00:00,000 --> 00:00:02,000\nనమస్కారం!\n"
            srt_hi = "1\n00:00:00,000 --> 00:00:02,000\nनमस्ते!\n"
            srt_ta = "1\n00:00:00,000 --> 00:00:02,000\nவணக்கம்!\n"

            r = client.post(
                "/api/batch-jobs",
                json={
                    "items": [
                        {"locale": "te-IN", "title": "lesson_te.srt", "voice": "te-IN-ShrutiNeural", "dual_voice": False, "srt_content": srt_te},
                        {"locale": "hi-IN", "title": "lesson_hi.srt", "voice": "hi-IN-SwaraNeural", "dual_voice": True, "srt_content": srt_hi},
                        {"locale": "ta-IN", "title": "lesson_ta.srt", "voice": "ta-IN-PallaviNeural", "dual_voice": False, "srt_content": srt_ta},
                    ],
                    "mode": "continuous",
                    "global_concurrency": 6,
                },
            )
            assert r.status_code == 200
            batch_id = r.json()["batch_id"]

            snap = None
            for _ in range(40):
                snap = client.get(f"/api/batch-jobs/{batch_id}").json()
                if snap["status"] in ("done", "error"):
                    break
                time.sleep(0.05)

            assert snap["status"] == "done", f"Unexpected snap: {snap}"
            assert snap["done_items"] == 3
            assert snap["error_items"] == 0

            hi_item = next(it for it in snap["items"] if it["locale"] == "hi-IN")
            assert set(hi_item["output_voices"]) == {"hi-IN-SwaraNeural", "hi-IN-MadhurNeural"}

            ra = client.get(f"/api/batch-jobs/{batch_id}/item/{hi_item['item_id']}/audio?voice=hi-IN-SwaraNeural")
            assert ra.status_code == 200
            rs = client.get(f"/api/batch-jobs/{batch_id}/item/{hi_item['item_id']}/synced-srt")
            assert rs.status_code == 200 and "नमस्ते" in rs.text

            rz = client.get(f"/api/batch-jobs/{batch_id}/bundle")
            assert rz.status_code == 200
            with zipfile.ZipFile(io.BytesIO(rz.content)) as zf:
                names = zf.namelist()
            assert any(n.startswith("te-IN/") and n.endswith(".mp3") for n in names)
            assert any(n.startswith("hi-IN/") and "Swara" in n for n in names)
            assert any(n.startswith("hi-IN/") and "Madhur" in n for n in names)
            assert any(n.startswith("ta-IN/") and n.endswith(".mp3") for n in names)
            assert sum(1 for n in names if n.endswith("_synced.srt")) == 3
    finally:
        main_mod.engine.synthesize_to_file = orig_fn


def test_srt_translator_unit(tmp_path: Path):
    import io
    import zipfile
    import app.main as main_mod
    from app.translator import (
        _group_cues_into_sentences,
        _project_sentence_to_cues,
        _protect_terms,
        _restore_terms,
        polish_indic_text,
    )
    from app.srt_parser import Cue as SrtCue

    # Term protection & restoration
    prot, mp = _protect_terms("Introduction to Linux and DGX OS", ["Linux", "DGX OS", "DGX"])
    assert "Linux" not in prot and "DGX OS" not in prot
    assert _restore_terms(prot, mp) == "Introduction to Linux and DGX OS"

    # Native Telugu ZWNJ preserved inside words, Latin+Telugu ZWNJ turned into clean space
    polished = polish_indic_text("Linux\u200cకు మరియు సాఫ్ట్\u200cవేర్ , హార్డ్\u200cవేర్.", "te-IN")
    assert "Linux కు" in polished
    assert "సాఫ్ట్\u200cవేర్" in polished
    assert "హార్డ్\u200cవేర్" in polished
    assert " ," not in polished

    # Sentence grouping merges fragmented English cues until period
    frag = [
        SrtCue(1, 0, 2000, "What do a small home router,"),
        SrtCue(2, 2000, 4000, "and a supercomputer have in common?"),
        SrtCue(3, 5000, 7000, "They run Linux."),
    ]
    grps = _group_cues_into_sentences(frag)
    assert len(grps) == 2 and len(grps[0]) == 2 and len(grps[1]) == 1
    proj = _project_sentence_to_cues("చిన్న హోమ్ రూటర్, సూపర్ కంప్యూటర్లకు ఉమ్మడిగా ఏమి ఉంది?", grps[0])
    assert len(proj) == 2 and all(proj)
    assert " ".join(proj) == "చిన్న హోమ్ రూటర్, సూపర్ కంప్యూటర్లకు ఉమ్మడిగా ఏమి ఉంది?"

    # API test with mocked translator to verify exact timestamps + ZIP
    orig_fn = main_mod.translator.translate_to_many

    async def fake_many(cues, src, targets, preserve_terms=None, concurrency=4):
        from app.srt_parser import Cue, serialize_srt
        out = {}
        for loc in targets:
            tcues = [Cue(c.index, c.start_ms, c.end_ms, f"[{loc}] {c.text}") for c in cues]
            out[loc] = (tcues, serialize_srt(tcues), {"target_locale": loc, "cache_hits": 0, "total_cues": len(cues)})
        return out

    main_mod.translator.translate_to_many = fake_many
    try:
        client = TestClient(app)
        srt_src = "1\n00:00:00,600 --> 00:00:03,933\nWelcome to Linux.\n\n2\n00:00:04,233 --> 00:00:07,377\nLet us begin.\n"
        r = client.post(
            "/api/translate-srt",
            json={
                "title": "intro_en.srt",
                "srt_content": srt_src,
                "source_locale": "en-IN",
                "target_locales": ["te-IN", "hi-IN", "ta-IN"],
                "preserve_terms": ["Linux"],
            },
        )
        assert r.status_code == 200
        data = r.json()
        assert data["source_cues"] == 2
        assert len(data["items"]) == 3
        for it in data["items"]:
            assert "00:00:00,600 --> 00:00:03,933" in it["srt_content"]
            assert "00:00:04,233 --> 00:00:07,377" in it["srt_content"]

        # Verify individual download & ZIP
        r1 = client.get(data["items"][0]["download_url"])
        assert r1.status_code == 200
        rz = client.get(data["zip_url"])
        assert rz.status_code == 200
        with zipfile.ZipFile(io.BytesIO(rz.content)) as zf:
            names = zf.namelist()
        assert len(names) == 3
        assert all(n.endswith(".srt") for n in names)
    finally:
        main_mod.translator.translate_to_many = orig_fn


def test_exact_frame_video_generator(tmp_path: Path):
    import asyncio
    import json
    import subprocess
    from app.srt_parser import Cue
    from app.video_generator import build_scene_plan, generate_video_from_scenes

    ff = get_ffmpeg_exe()
    if not ff:
        return

    # 1. Verify exact integer frame math: sum(frame_count) == round(dur_s * fps)
    cues = [
        Cue(1, 0, 2000, "Artificial intelligence helps students learn faster."),
        Cue(2, 2000, 4000, "Doctors use smart tools to analyze scans."),
        Cue(3, 4000, 6000, "Teachers create interactive lessons in every language."),
    ]
    scenes, total_frames, dur_ms = build_scene_plan(cues, total_duration_ms=6000, num_scenes=3, fps=25)
    assert total_frames == 150
    assert dur_ms == 6000
    assert sum(s.frame_count for s in scenes) == 150
    assert scenes[0].start_frame == 0 and scenes[-1].end_frame == 150

    # 2. Render exact-frame MP4 offline using storyboard slides + synthetic audio
    audio_p = tmp_path / "voice.mp3"
    subprocess.run(
        [
            ff, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
            "-ar", "24000", "-ac", "1", "-b:a", "48k", str(audio_p),
        ],
        check=True,
    )
    out_mp4 = tmp_path / "gen.mp4"
    rep = asyncio.run(
        generate_video_from_scenes(
            scenes=scenes,
            audio_path=audio_p,
            out_mp4=out_mp4,
            work_dir=tmp_path / "work",
            cache_dir=tmp_path / "cache",
            provider="slides",
            resolution="720p",
            fps=25,
            motion="ken_burns",
            bg_color="#ffffff",
            highlight_color="#facc15",
            brand_name="SwaraSRT Studio",
            brand_position="top_right",
            burn_captions=True,
            cues=cues,
        )
    )
    assert out_mp4.exists() and rep["output_bytes"] > 5000
    assert rep["target_frames"] == 150
    assert abs(rep["frame_drift"]) <= 2
    assert rep["fps"] == 25
    assert rep["word_states"] >= 15
    assert rep["speech_aligned"] is True
    tp = Path(rep["thumbnail_path"])
    assert tp.exists() and tp.stat().st_size > 5000


def test_multi_srt_one_video_zip(tmp_path: Path):
    import io
    import subprocess
    import time
    import zipfile
    import app.main as main_mod

    ff = get_ffmpeg_exe()
    if not ff:
        return

    src_video = tmp_path / "shared.mp4"
    fake_mp3 = tmp_path / "voice.mp3"
    subprocess.run(
        [
            ff, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=0xffffff:s=320x180:d=3:r=25",
            "-f", "lavfi", "-i", "sine=frequency=330:duration=3",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
            str(src_video),
        ],
        check=True,
    )
    subprocess.run(
        [
            ff, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=520:duration=3",
            "-ar", "24000", "-ac", "1", "-b:a", "48k",
            str(fake_mp3),
        ],
        check=True,
    )

    orig_fn = main_mod.engine.synthesize_to_file

    async def fake_synth(text, voice, **kwargs):
        return fake_mp3, True, 1.0, fake_mp3.stat().st_size

    main_mod.engine.synthesize_to_file = fake_synth
    try:
        with TestClient(app) as client:
            up = client.post(
                "/api/upload-video",
                files={"file": ("shared.mp4", src_video.read_bytes(), "video/mp4")},
            )
            assert up.status_code == 200
            vid_id = up.json()["video_id"]

            r = client.post(
                "/api/batch-jobs",
                json={
                    "items": [
                        {"locale": "te-IN", "title": "demo_te.srt", "voice": "te-IN-ShrutiNeural", "dual_voice": False, "srt_content": "1\n00:00:00,000 --> 00:00:03,000\nనమస్కారం!\n"},
                        {"locale": "hi-IN", "title": "demo_hi.srt", "voice": "hi-IN-SwaraNeural", "dual_voice": False, "srt_content": "1\n00:00:00,000 --> 00:00:03,000\nनमस्ते!\n"},
                    ],
                    "mode": "continuous",
                    "global_concurrency": 4,
                    "video_id": vid_id,
                    "mux_video": True,
                },
            )
            assert r.status_code == 200
            batch_id = r.json()["batch_id"]

            snap = None
            for _ in range(80):
                snap = client.get(f"/api/batch-jobs/{batch_id}").json()
                if snap["status"] in ("done", "error"):
                    break
                time.sleep(0.1)

            assert snap["status"] == "done", f"Unexpected snap: {snap}"
            assert snap["video_count"] == 2

            # Verify individual MP4 endpoint
            it0 = snap["items"][0]
            rv = client.get(f"/api/batch-jobs/{batch_id}/item/{it0['item_id']}/video")
            assert rv.status_code == 200 and rv.headers["content-type"] == "video/mp4"

            # Verify videos_only ZIP contains ONLY the 2 MP4s
            rz_v = client.get(f"/api/batch-jobs/{batch_id}/bundle?videos_only=true")
            assert rz_v.status_code == 200
            with zipfile.ZipFile(io.BytesIO(rz_v.content)) as zf:
                vnames = zf.namelist()
            assert len(vnames) == 2 and all(n.endswith("_synced.mp4") for n in vnames)
            assert any(n.startswith("te-IN/") for n in vnames) and any(n.startswith("hi-IN/") for n in vnames)

            # Verify full bundle ZIP contains MP3 + MP4 + SRT
            rz_all = client.get(f"/api/batch-jobs/{batch_id}/bundle")
            assert rz_all.status_code == 200
            with zipfile.ZipFile(io.BytesIO(rz_all.content)) as zf:
                anames = zf.namelist()
            assert sum(1 for n in anames if n.endswith(".mp4")) == 2
            assert sum(1 for n in anames if n.endswith(".mp3")) == 2
            assert sum(1 for n in anames if n.endswith("_synced.srt")) == 2

            client.delete(f"/api/videos/{vid_id}")
    finally:
        main_mod.engine.synthesize_to_file = orig_fn

    # 3. Verify API /api/video-gen/plan endpoint
    client = TestClient(app)
    srt_txt = (
        "1\n00:00:00,000 --> 00:00:03,000\nAI transforms education.\n\n"
        "2\n00:00:03,000 --> 00:00:06,000\nLearning in Indian languages.\n"
    )
    rp = client.post("/api/video-gen/plan", json={"srt_content": srt_txt, "num_scenes": 2, "fps": 25})
    assert rp.status_code == 200
    pdata = rp.json()
    assert pdata["total_frames"] == 150
    assert len(pdata["scenes"]) == 2


def test_multilingual_detect_and_per_language_sync_profiles():
    import numpy as np
    from app.srt_parser import detect_locale_from_text
    from app.tts_engine import get_language_sync_profile
    from app.audio_merger import compact_internal_silences_pcm

    assert detect_locale_from_text("నమస్కారం! ఇది తెలుగు టెస్ట్.") == "te-IN"
    assert detect_locale_from_text("नमस्ते! मैं आपकी मदद करने के लिए तैयार हूँ।") == "hi-IN"
    assert detect_locale_from_text("नमस्कार! तुम्ही कसे आहात आणि हे काम झाले आहे.") == "mr-IN"
    assert detect_locale_from_text("வணக்கம்! இது தமிழ் சோதனை.") == "ta-IN"
    assert detect_locale_from_text("ನಮಸ್ಕಾರ! ಇದು ಕನ್ನಡ ಪರೀಕ್ಷೆ.") == "kn-IN"
    assert detect_locale_from_text("നമസ്കാരം! ഇത് മലയാളം പരീക്ഷണമാണ്.") == "ml-IN"
    assert detect_locale_from_text("নমস্কার! এটি বাংলা পরীক্ষা।") == "bn-IN"
    assert detect_locale_from_text("નમસ્તે! આ ગુજરાતી પરીક્ષણ છે.") == "gu-IN"
    assert detect_locale_from_text("السلام علیکم! یہ اردو ٹیسٹ ہے۔") == "ur-IN"
    assert detect_locale_from_text("Welcome to Linux and open source systems.") == "en-IN"

    # Telugu must stay completely untouched; Gujarati uses native neural rate + breath-preserving pauses!
    te = get_language_sync_profile("te-IN")
    gu = get_language_sync_profile("gu-IN")
    en = get_language_sync_profile("en-IN")
    assert te["compact_internal_ms"] == 0 and te["continuous_trim_edges"] is False
    assert te.get("native_rate_offset", 0) == 0
    assert gu["compact_internal_ms"] == 0 and gu["continuous_trim_edges"] is True
    assert gu.get("native_rate_offset", 0) == 25
    assert gu["max_borrow_ms"] == 200
    assert gu["split_gap_ms"] == 250
    assert en["continuous_trim_edges"] is True and en.get("native_rate_offset", 0) == 0

    # Verify compact_internal_silences_pcm trims long dead internal silence safely
    sr = 24000
    tone = (np.sin(2 * np.pi * 440 * np.arange(int(0.3 * sr)) / sr) * 10000).astype(np.int16)
    big_gap = np.zeros(int(0.8 * sr), dtype=np.int16)
    raw = np.concatenate([tone, big_gap, tone]).tobytes()
    comp, trimmed_ms = compact_internal_silences_pcm(raw, sample_rate=sr, max_pause_ms=300, keep_pause_ms=160)
    assert 580 <= trimmed_ms <= 680
    assert len(comp) < len(raw)

    # Verify /api/voices exposes sync_profile for every language
    client = TestClient(app)
    vdata = client.get("/api/voices").json()
    assert all("sync_profile" in l for l in vdata["languages"])
    assert any(l["locale"] == "ur-IN" and l["sync_profile"]["direction"] == "rtl" for l in vdata["languages"])



