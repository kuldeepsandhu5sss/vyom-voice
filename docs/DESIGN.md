# vyom-voice Design

## Goal
An ultra-tiny, headless, offline Hindi + English Text-to-Speech (TTS) engine built specifically for AI coding agents — **Claude Code**, **CodeVyom**, **OpenCode**, **Codex CLI**, and similar tools — targeting systems with **≤ 500 MB free RAM**.

## Non-Goals (By Design)
- **No frontend / GUI / Electron / React.**
- **No voice cloning** (cloning models require 2–8 GB+ memory).
- **No PyTorch, FastAPI, Pydantic, or heavy runtime frameworks.**
- **No bundled multi-hundred-MB model weights inside Git.** Voices are downloaded on demand via `vyom-voice download`.

## Constraints & RAM Budget
- **Single runtime dependency:** `sherpa-onnx` (bundles `espeak-ng-data` inside model archives — zero extra OS installs).
- **Idle RAM:** ~25–45 MB (after idle auto-unload drops the loaded ONNX model).
- **Active RAM (1 voice loaded):** ~100–250 MB using single-threaded CPU inference (`num_threads=1` by default, configurable via `VYOM_VOICE_THREADS`).
- **One model in RAM at a time:** Switching voices explicitly destroys the previous `OfflineTts` instance and triggers `gc.collect()` before loading the next voice.
- **Idle auto-unload:** Configurable (`VYOM_VOICE_IDLE_SECONDS`, default `60` seconds). `0` disables auto-unload.
- **Payload safety:** Max input length `5000` chars; HTTP request body cap `64 KB`; speed clamped to `[0.5, 2.0]`.

## Approaches Considered
1. **`sherpa-onnx` + Piper VITS (Chosen):** 100–250 MB active RAM, bundled `espeak-ng-data`, zero PyTorch, clean MIT wrapper license, ready-made Hindi (`priyamvada`, `rohan`, `pratham`) + English (`lessac`, `ryan`) models.
2. **`kokoro-onnx` INT8 (`Kokoro-82M`):** More expressive prosody, but ~300–500 MB active RAM (tight on 500 MB systems) and requires installing `espeak-ng` separately.
3. **Forking `debpalash/VoiceStudio` directly:** Tightly coupled to Electron/PyTorch/FastAPI and carries AGPL-3.0 obligations; stripping it down costs more effort than building cleanly with `sherpa-onnx`.

## Architecture
- `vyom_voice/voices.py` — Branded `-vyom` voice registry (Hindi: `deep-vyom`, `deepanshi-vyom`, `veer-vyom`; Punjabi: `diljot-vyom`, `simrat-vyom`; English: `emma-vyom`, `jack-vyom`), script-based auto-detect (Gurmukhi/Devanagari/Latin), `validate_punjabi_script()` enforcement, and custom Piper drop-in scanner.
- `vyom_voice/downloader.py` — Safe HTTPS downloader for both Piper `tar.bz2` archives (`filter="data"` + path check) and pure-ONNX Punjabi files (`sulabhkatiyar/indic-tiny-tts-punjabi`, zero PyTorch weights).
- `vyom_voice/expressive.py` — Pure stdlib DSP (`array('f')`): silence trimming, dead-air pause compaction, VITS noise/speed presets, Hindi/English `natural` zero-tremor chain, dedicated Punjabi `male`/`female` warm chains with transparent spike limiting (`clipped=0`).
- `vyom_voice/engine.py` — Thread-safe lazy single-model cache (`sherpa-onnx` for HI/EN, `onnxruntime` for PA), idle auto-unload timer, stdlib 16-bit PCM WAV writer, and safe OS playback (never `shell=True`).
- `vyom_voice/mcp_server.py` — Zero-dependency JSON-RPC 2.0 MCP server over `stdio` exposing `speak`, `synthesize_wav`, `list_voices`, and `unload_model` (embeds the pure-Gurmukhi Punjabi rule in tool schemas).
- `vyom_voice/http_server.py` — Zero-dependency stdlib `ThreadingHTTPServer` bound strictly to `127.0.0.1` by default, exposing `GET /health`, `GET /v1/models`, `GET /v1/voices`, and OpenAI-compatible `POST /v1/audio/speech` with optional `VYOM_VOICE_API_KEY` Bearer auth.
- `vyom_voice/cli.py` — Entry point (`vyom-voice`): `speak`, `save`, `list`, `download`, `remove`, `mcp`, `serve`, `hook`, `doctor`.

## Custom Voices (Future Drop-In)
Users can place any fine-tuned Piper VITS `.onnx` folder (containing `<name>.onnx`, `tokens.txt`, and `espeak-ng-data/`) under `models/<voice-id>/`, and `vyom-voice` automatically discovers and uses it with zero code changes. See `custom-voice/README.md` for the Teacher → Student workflow.

## Security Decisions
- Loopback-only HTTP bind by default (`127.0.0.1`).
- Optional Bearer token auth via `hmac.compare_digest` (`--api-key` or `VYOM_VOICE_API_KEY`).
- Strict voice ID validation against registry / safe directory names (no path traversal).
- Safe tar extraction rejecting absolute paths, `..` traversal, symlinks/hardlinks outside destination.
- Never invoke shell commands with `shell=True`.
