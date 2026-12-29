"""Unit tests for vyom-voice (pure stdlib unittest, no extra deps)."""

from __future__ import annotations

import io
import json
import tarfile
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import wave
from pathlib import Path
from types import SimpleNamespace

from vyom_voice.cli import _extract_hook_text
from vyom_voice.downloader import _safe_extract_tar
from vyom_voice.engine import (
    MAX_TEXT_CHARS,
    VoiceEngine,
    clamp_speed,
    clean_for_speech,
    encode_wav_bytes,
    validate_text,
)
from vyom_voice.expressive import (
    apply_warmth_chain,
    compact_pauses,
    normalize_style,
    plan_beats,
    rms_dbfs,
    synth_soft_breath,
    trim_silence,
    vits_expressiveness,
)
from vyom_voice.http_server import create_server
from vyom_voice.mcp_server import handle_request
from vyom_voice.voices import (
    detect_language,
    discover_custom_voices,
    resolve_voice,
    validate_punjabi_script,
    validate_voice_id,
)


def _create_fake_voice(models_dir: Path, voice_id: str) -> Path:
    vdir = models_dir / voice_id
    (vdir / "espeak-ng-data").mkdir(parents=True, exist_ok=True)
    (vdir / f"{voice_id}.onnx").write_bytes(b"fake-onnx")
    (vdir / "tokens.txt").write_text("a 0\n", encoding="utf-8")
    return vdir


class FakeTts:
    def __init__(self, voice_id: str) -> None:
        self.voice_id = voice_id
        self.calls = []

    def generate(self, text: str, sid: int = 0, speed: float = 1.0):
        self.calls.append((text, sid, speed))
        return SimpleNamespace(samples=[0.0, 0.25, -0.25, 0.5, -0.5], sample_rate=22050)


class VoicesTests(unittest.TestCase):
    def test_detect_language(self) -> None:
        self.assertEqual(detect_language("ਸਤ ਸ੍ਰੀ ਅਕਾਲ"), "pa")
        self.assertEqual(detect_language("नमस्ते दोस्त"), "hi")
        self.assertEqual(detect_language("Build done: काम पूरा हुआ"), "hi")
        self.assertEqual(detect_language("Build passed cleanly"), "en")

    def test_validate_voice_id_rejects_traversal(self) -> None:
        for bad in ("", "../etc", "a/b", "..\\foo", ".hidden", "voice with space"):
            with self.assertRaises(ValueError):
                validate_voice_id(bad)
        self.assertEqual(validate_voice_id("deep-vyom"), "deep-vyom")
        self.assertEqual(validate_voice_id("diljot-vyom"), "diljot-vyom")
        self.assertEqual(validate_voice_id("my_voice_1"), "my_voice_1")

    def test_auto_and_custom_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _create_fake_voice(base, "deep-vyom")
            _create_fake_voice(base, "deepanshi-vyom")
            _create_fake_voice(base, "emma-vyom")
            _create_fake_voice(base, "custom-narrator")

            spec_hi, _ = resolve_voice("auto", "नमस्ते", base)
            spec_en, _ = resolve_voice("auto", "Hello world", base)
            spec_alias, _ = resolve_voice("nova", "", base)
            spec_legacy, _ = resolve_voice("hi-pratham", "", base)
            spec_pa_m, _ = resolve_voice("diljot-vyom", "", base)
            spec_pa_f, _ = resolve_voice("simrat-vyom", "", base)
            spec_jack, _ = resolve_voice("jack-vyom", "", base)
            spec_custom, _ = resolve_voice("custom-narrator", "", base)

            self.assertEqual(spec_hi.id, "deep-vyom")
            self.assertEqual(spec_en.id, "emma-vyom")
            self.assertEqual(spec_alias.id, "deepanshi-vyom")
            self.assertEqual(spec_legacy.id, "deep-vyom")
            self.assertEqual(spec_jack.id, "jack-vyom")
            self.assertEqual((spec_pa_m.id, spec_pa_m.speaker), ("diljot-vyom", "male"))
            self.assertEqual((spec_pa_f.id, spec_pa_f.speaker), ("simrat-vyom", "female"))
            self.assertTrue(spec_custom.custom)
            self.assertIn("custom-narrator", discover_custom_voices(base))

    def test_punjabi_script_rule_enforcement(self) -> None:
        # Pure Gurmukhi passes (even with English tech term inside)
        validate_punjabi_script("ਸਤ ਸ੍ਰੀ ਅਕਾਲ! ਅੱਜ ਮੌਸਮ ਬਹੁਤ ਵਧੀਆ ਹੈ।")
        validate_punjabi_script("ਸਤ ਸ੍ਰੀ ਅਕਾਲ, build pass ਹੋ ਗਿਆ।")
        # Hindi Devanagari or Romanized Punjabi MUST be rejected with guidance
        with self.assertRaises(ValueError) as ctx_hi:
            validate_punjabi_script("नमस्ते दोस्त, कैसे हो?")
        self.assertIn("Gurmukhi", str(ctx_hi.exception))
        with self.assertRaises(ValueError) as ctx_rom:
            validate_punjabi_script("Sat sri akal veer ki haal hai")
        self.assertIn("Gurmukhi", str(ctx_rom.exception))


class EngineTests(unittest.TestCase):
    def test_helpers(self) -> None:
        self.assertEqual(clamp_speed(0.1), 0.5)
        self.assertEqual(clamp_speed(9.0), 2.0)
        self.assertEqual(validate_text("  hi  "), "hi")
        with self.assertRaises(ValueError):
            validate_text("   ")
        with self.assertRaises(ValueError):
            validate_text("x" * (MAX_TEXT_CHARS + 1))

        cleaned = clean_for_speech("Done! ```python\nprint(1)\n``` See [docs](https://x.y) `foo`.")
        self.assertNotIn("print(1)", cleaned)
        self.assertNotIn("https://x.y", cleaned)
        self.assertIn("docs", cleaned)
        self.assertIn("foo", cleaned)

    def test_encode_wav_bytes_valid_pcm(self) -> None:
        wav_data = encode_wav_bytes([0.0, 1.5, -1.5, 0.5], 22050)
        with wave.open(io.BytesIO(wav_data), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertEqual(wf.getframerate(), 22050)
            self.assertEqual(wf.getnframes(), 4)

    def test_single_model_cache_and_idle_unload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _create_fake_voice(base, "deepanshi-vyom")
            _create_fake_voice(base, "emma-vyom")
            loaded = []

            def loader(onnx_path: Path, tokens_path: Path, data_dir: Path, threads: int):
                inst = FakeTts(onnx_path.stem)
                loaded.append((onnx_path.stem, threads))
                return inst

            engine = VoiceEngine(
                models_dir=base, idle_seconds=0.35, num_threads=1, loader=loader
            )
            _, sr, v1 = engine.synthesize("नमस्ते", voice="auto")
            self.assertEqual((sr, v1), (22050, "deepanshi-vyom"))
            self.assertEqual(engine.status()["loaded_voice"], "deepanshi-vyom")

            # Same voice reuses loaded model
            engine.synthesize("फिर से नमस्ते", voice="deepanshi-vyom")
            self.assertEqual(len(loaded), 1)

            # Switching replaces the single cached model
            _, _, v2 = engine.synthesize("Hello", voice="emma-vyom")
            self.assertEqual(v2, "emma-vyom")
            self.assertEqual(len(loaded), 2)
            self.assertEqual(engine.status()["loaded_voice"], "emma-vyom")

            # Idle auto-unload drops model from RAM
            time.sleep(0.60)
            self.assertIsNone(engine.status()["loaded_voice"])


class DownloaderSecurityTests(unittest.TestCase):
    def test_safe_extract_rejects_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "bad.tar.bz2"
            with tarfile.open(archive, "w:bz2") as tf:
                payload = b"evil"
                info = tarfile.TarInfo(name="../escape.txt")
                info.size = len(payload)
                tf.addfile(info, io.BytesIO(payload))
            dest = root / "dest"
            dest.mkdir()
            with self.assertRaises(ValueError):
                _safe_extract_tar(archive, dest)


class ProtocolTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        _create_fake_voice(self.base, "deepanshi-vyom")
        _create_fake_voice(self.base, "emma-vyom")
        self.engine = VoiceEngine(
            models_dir=self.base,
            idle_seconds=0,
            loader=lambda o, t, d, n: FakeTts(o.stem),
        )

    def tearDown(self) -> None:
        self.engine.unload()
        self._tmp.cleanup()

    def test_hook_text_extraction(self) -> None:
        self.assertEqual(
            _extract_hook_text('{"last_assistant_message": "Tests passed!"}'),
            "Tests passed!",
        )
        self.assertEqual(_extract_hook_text("Plain alert"), "Plain alert")
        self.assertEqual(_extract_hook_text('{"other": 1}'), "")

    def test_mcp_jsonrpc_lifecycle(self) -> None:
        init = handle_request(
            self.engine,
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        )
        self.assertEqual(init["result"]["serverInfo"]["name"], "vyom-voice")

        notif = handle_request(
            self.engine, {"jsonrpc": "2.0", "method": "notifications/initialized"}
        )
        self.assertIsNone(notif)

        tools = handle_request(
            self.engine, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
        )
        names = [t["name"] for t in tools["result"]["tools"]]
        self.assertIn("speak", names)
        self.assertIn("synthesize_wav", names)

        out_wav = self.base / "mcp_out.wav"
        call = handle_request(
            self.engine,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "synthesize_wav",
                    "arguments": {"text": "नमस्ते", "output_path": str(out_wav)},
                },
            },
        )
        self.assertFalse(call["result"]["isError"])
        self.assertTrue(out_wav.is_file())

    def test_http_server_auth_and_speech(self) -> None:
        server = create_server(
            self.engine, host="127.0.0.1", port=0, api_key="secret-token"
        )
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            # /health stays unauthenticated for probes
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health") as resp:
                self.assertEqual(resp.status, 200)

            # /v1/audio/speech rejects missing bearer token
            req_unauth = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/audio/speech",
                data=json.dumps({"input": "Hello"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_unauth)
            self.assertEqual(ctx.exception.code, 401)

            # Valid request returns audio/wav
            req_ok = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/audio/speech",
                data=json.dumps({"input": "नमस्ते", "voice": "auto"}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer secret-token",
                },
                method="POST",
            )
            with urllib.request.urlopen(req_ok) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers["Content-Type"], "audio/wav")
                self.assertEqual(resp.headers["X-Vyom-Voice"], "deepanshi-vyom")
                self.assertTrue(resp.read().startswith(b"RIFF"))

            # Rejects non-wav format cleanly
            req_mp3 = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/audio/speech",
                data=json.dumps({"input": "hi", "response_format": "mp3"}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer secret-token",
                },
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx2:
                urllib.request.urlopen(req_mp3)
            self.assertEqual(ctx2.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()


class ExpressiveTests(unittest.TestCase):
    def test_normalize_style(self) -> None:
        self.assertEqual(normalize_style("neutral"), "neutral")
        self.assertEqual(normalize_style("NATURAL"), "natural")
        self.assertEqual(normalize_style("CONVERSATIONAL"), "conversational")
        self.assertEqual(normalize_style("DRAMATIC"), "dramatic")
        self.assertEqual(normalize_style("warm"), "warm")
        self.assertEqual(vits_expressiveness("natural"), (0.25, 0.22))
        self.assertEqual(vits_expressiveness("conversational"), (0.33, 0.25))
        with self.assertRaises(ValueError):
            normalize_style("opera")

    def test_natural_style_uses_single_pass_clean_chain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _create_fake_voice(base, "deep-vyom")
            tts_box = []

            def loader(o, t, d, n):
                inst = FakeTts(o.stem)
                tts_box.append(inst)
                return inst

            engine = VoiceEngine(models_dir=base, idle_seconds=0, loader=loader)
            wav_bytes, sr, vid = engine.synthesize(
                "एक सच्चाई बताऊँ? सही समय नहीं होता।",
                voice="auto",
            )
            self.assertEqual((sr, vid), (22050, "deep-vyom"))
            self.assertTrue(wav_bytes.startswith(b"RIFF"))
            # Single-pass: exactly 1 TTS generate call at default 1.18 speed
            self.assertEqual(len(tts_box[0].calls), 1)
            self.assertAlmostEqual(tts_box[0].calls[0][2], 1.18, places=2)

    def test_conversational_beats_friend_cadence(self) -> None:
        script = (
            "एक कड़वी सच्चाई बताऊँ? सही समय जैसी कोई चीज़ होती ही नहीं। "
            "हम बस इंतज़ार करते रहते हैं। उन्होंने पहला कदम उठा लिया। "
            "शुरुआत अभी करो। बात सही लगी हो तो सेव कर लेना।"
        )
        beats = plan_beats(script, style="conversational")
        self.assertEqual(len(beats), 6)
        self.assertEqual(beats[0].role, "hook_friend")
        self.assertLess(beats[0].gain_db, 0.0)
        self.assertEqual(beats[-1].role, "warm_close")
        self.assertEqual(beats[-1].pause_after_s, 0.0)

    def test_plan_beats_hindi_and_roles(self) -> None:
        script = (
            "एक कड़वी सच्चाई बताऊँ? 'सही समय' जैसी कोई चीज़ होती ही नहीं। "
            "हम इंतज़ार करते रहते हैं—तब शुरुआत करेंगे। शुरुआत अभी करो!"
        )
        beats = plan_beats(script, style="dramatic")
        self.assertGreaterEqual(len(beats), 4)
        self.assertEqual(beats[0].role, "hook_question")
        self.assertGreaterEqual(beats[0].pause_after_s, 0.30)
        self.assertLessEqual(beats[0].pause_after_s, 0.40)
        self.assertEqual(beats[-1].pause_after_s, 0.0)

    def test_trim_silence_and_loudness_leveling(self) -> None:
        padded = [0.0] * 4000 + [0.2, -0.2] * 500 + [0.0] * 5000
        trimmed = trim_silence(padded, 22050, threshold=0.012, keep_lead_ms=20.0, keep_tail_ms=35.0)
        self.assertLess(len(trimmed), 3000)
        self.assertGreater(len(trimmed), 1000)

        quiet = [0.05, -0.05] * 2000
        loud = apply_warmth_chain(quiet, 22050, style="dramatic")
        self.assertGreater(rms_dbfs(loud), rms_dbfs(quiet) + 4.0)
        self.assertLessEqual(max(abs(x) for x in loud), 0.96)

    def test_compact_pauses_shortens_dead_air_only(self) -> None:
        sr = 22050
        word = [0.25, -0.25] * 2000  # ~181 ms speech
        closure = [0.0] * int(sr * 0.04)  # 40 ms consonant closure (untouched)
        long_gap = [0.0] * int(sr * 0.50)  # 500 ms pause (capped <= ~195 ms)
        clip = word + closure + word + long_gap + word
        compacted = compact_pauses(clip, sr, min_pause_ms=75.0, short_ratio=0.55, max_pause_ms=190.0)
        self.assertLess(len(compacted), len(clip) - int(sr * 0.25))
        self.assertGreater(len(compacted), len(word) * 3 + len(closure))

    def test_breath_and_warmth_dsp_bounds(self) -> None:
        breath = synth_soft_breath(22050, duration_s=0.16, amplitude=0.045)
        self.assertGreater(len(breath), 3000)
        self.assertLessEqual(max(abs(x) for x in breath), 0.046)
        self.assertGreater(max(abs(x) for x in breath), 0.02)

        warmed = apply_warmth_chain([0.0, 0.2, -0.3, 0.5, -0.4] * 200, 22050, style="dramatic")
        self.assertEqual(len(warmed), 1000)
        self.assertLessEqual(max(abs(x) for x in warmed), 0.96)
        self.assertTrue(all(x == x for x in warmed))  # No NaNs

    def test_engine_dramatic_style_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _create_fake_voice(base, "deepanshi-vyom")
            engine = VoiceEngine(
                models_dir=base,
                idle_seconds=0,
                loader=lambda o, t, d, n: FakeTts(o.stem),
            )
            wav_bytes, sr, vid = engine.synthesize(
                "एक सच्चाई बताऊँ? सही समय नहीं होता। अभी शुरू करो।",
                voice="auto",
                speed=1.0,
                style="dramatic",
            )
            self.assertEqual((sr, vid), (22050, "deepanshi-vyom"))
            self.assertTrue(wav_bytes.startswith(b"RIFF"))
            self.assertGreater(len(wav_bytes), 20000)


if __name__ == "__main__":
    unittest.main()
