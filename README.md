# vyom-voice

Ultra-tiny, **zero-frontend, zero-cloning, offline Hindi + English TTS** built for **Claude Code, CodeVyom, OpenCode, Codex CLI**, and other AI coding agents — designed to run comfortably inside **≤ 500 MB free RAM**.

- **1 runtime dependency:** `sherpa-onnx>=1.12.0,<2.0.0` (1.x includes built-in `espeak-ng`; no PyTorch, no Electron, no React, no FastAPI, no Pydantic, no separate OS install).
- **Ready-to-use preset voices:** 2 Hindi + 2 English (plus 1 optional Hindi male), downloaded on demand so this Git repo stays tiny.
- **Lazy single-model cache + idle auto-unload:** Keeps **at most 1 voice model** in RAM (~100–250 MB active), unloads previous voice *before* loading the next, and drops back to **~25–45 MB idle** after 60 seconds.
- **Auto language detection:** Devanagari text automatically uses Hindi (`hi-priyamvada`); English text uses English (`en-lessac`) when `voice="auto"`.
- **Three built-in integrations:**
  - Zero-dep **MCP server (`stdio`)** (`speak`, `synthesize_wav`, `list_voices`, `unload_model`)
  - **CLI + coding-agent hook** (`vyom-voice speak`, `vyom-voice save`, `vyom-voice hook`)
  - Zero-dep **OpenAI-compatible HTTP API** (`POST /v1/audio/speech` on `127.0.0.1:3900`)

---

## RAM & Disk Footprint (Measured)

Measured on Windows (Python 3.12, `sherpa-onnx 1.13.8`, `num_threads=1`):

| Mode | Measured RAM | Speed / Notes |
| :--- | :--- | :--- |
| Idle (before loading model) | **18.8 MB** | Default startup footprint |
| Idle (after 60s auto-unload) | **51.9–61.9 MB** | Drops model automatically |
| Active short alert (5–25s, 1 thread) | **~215–305 MB peak** | ~4× faster than real-time (`RTF ~0.25x`) |
| Active long audio (1.84 min / 110s Hindi, 427 words) | **358.6 MB active** (peak **480 MB** cold / **526 MB** warm) | **~27–28s** generation (~**30s** for a full 2-min audio!) |
| Core bundle (2 Hindi + 2 English) | — | ~256 MB download (~310 MB unpacked; all 5 voices = ~387 MB) |

> **OS note:** This runs inside a **500 MB free RAM budget** on low-end PCs, Linux SBCs, Raspberry Pi, or 512 MB VPS instances. (A full Windows 10/11 OS itself needs more RAM than 500 MB.)

---

## Preset Voices

| Voice ID | Language | Gender | Archive Size | License Note |
| :--- | :--- | :--- | :--- | :--- |
| `hi-pratham` *(default HI)* | Hindi (`hi`) | Male | ~64.1 MB (77.4 MB unpacked) | AI4Bharat indicnlp_corpus — CC BY-NC-SA 4.0 (non-commercial) |
| `hi-rohan` | Hindi (`hi`) | Male | ~64.1 MB (77.2 MB unpacked) | IITM IndicTTS / fine-tuned from `lessac` (non-commercial) |
| `hi-priyamvada` | Hindi (`hi`) | Female | ~64.1 MB (77.4 MB unpacked) | AI4Bharat indicnlp_corpus — CC BY-NC-SA 4.0 (non-commercial) |
| `en-lessac` *(default EN)* | English (`en`) | Female | ~64.1 MB (77.4 MB unpacked) | Lessac Blizzard 2013 (research / non-commercial) |
| `en-ryan` | English (`en`) | Male | ~64.1 MB (77.4 MB unpacked) | RyanSpeech — CC BY-NC-SA 4.0 (non-commercial) |

> **Licensing transparency:** The `vyom-voice` **codebase** is **MIT licensed**. Downloaded voice models come from `k2-fsa/sherpa-onnx` (`rhasspy/piper-voices`) and carry their own upstream dataset licenses (several are non-commercial). For commercial distribution, drop in your own commercial-safe Piper `.onnx` models — see [`custom-voice/README.md`](custom-voice/README.md).

**Aliases:** `auto`, `hi`/`hindi`/`hi-male`/`onyx` → `hi-pratham`, `hi-female`/`nova` → `hi-priyamvada`, `rohan` → `hi-rohan`, `en`/`english`/`en-female`/`alloy` → `en-lessac`, `en-male`/`echo` → `en-ryan`.

---

## Quick Start

```bash
git clone <your-repo-url> vyom-voice
cd vyom-voice
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux / macOS:      source .venv/bin/activate
pip install -e .
```

Download the 4 core voices (2 Hindi + 2 English), or pick just what you need:

```bash
# Core 4 voices (~256 MB download total):
vyom-voice download

# Or only 1 Hindi + 1 English for smallest disk usage:
vyom-voice download hi-priyamvada en-lessac

# Check setup:
vyom-voice doctor
vyom-voice list
```

Speak or save WAV:

```bash
vyom-voice speak "नमस्ते! काम पूरा हो गया है।"
vyom-voice speak "All tests passed successfully." --voice en-ryan
vyom-voice save "Build failed on line 42." -o alert.wav --voice auto

# Delivery styles (0 extra model RAM, pure stdlib DSP + neural VITS tuning):
#   natural        (default) - single-pass, zero tremor/kanpan (VITS 0.25/0.22, speed 1.18,
#                              compact pauses max 70 ms, 85 Hz HPF, 4 kHz de-grain, -11.5 dBFS active RMS)
#   conversational           - gentle cadence splits (VITS 0.33/0.25, speed 1.15)
#   warm                     - tight pauses + smooth broadcast EQ
#   dramatic                 - punchy Reels/motivation delivery (-12 dBFS RMS)
#   neutral                  - raw unmodified Piper output
vyom-voice save "एक कड़वी सच्चाई बताऊँ? सही समय नहीं होता।" -o talk.wav
```

> **Honest limit of `--style dramatic`:** Pure lightweight DSP adds natural pauses, pacing variation, subtle breath intake cues, and warm broadcast tone with **zero extra RAM/deps** — it noticeably improves flat TTS, **but it cannot invent true human acting/emotion** (crying, laughing, deep pitch drama). For true expressive acting in Hindi reels, use a larger GPU neural model such as `VoxCPM2`, `Chatterbox-Multilingual-hi`, or `IndicF5`.

---

## Connect to AI Coding Tools

### 1. Claude Code (MCP + optional Stop hook)
See [`examples/claude-code.json`](examples/claude-code.json). Add to your MCP config:

```json
{
  "mcpServers": {
    "vyom-voice": {
      "command": "vyom-voice",
      "args": ["mcp"]
    }
  }
}
```

Or use the **Stop hook** to automatically speak short markdown-cleaned summaries when Claude finishes a turn:

```bash
vyom-voice hook --voice auto --max-chars 240
```

### 2. OpenCode
See [`examples/opencode.json`](examples/opencode.json).

### 3. Codex CLI
See [`examples/codex.toml`](examples/codex.toml).

### 4. CodeVyom / Any OpenAI-Compatible Client
Run the lightweight stdlib HTTP server (loopback only by default):

```bash
vyom-voice serve --host 127.0.0.1 --port 3900
```

Call `POST http://127.0.0.1:3900/v1/audio/speech`:

```json
{
  "model": "vyom-voice-piper",
  "input": "नमस्ते, CodeVyom तैयार है!",
  "voice": "auto",
  "speed": 1.0,
  "response_format": "wav"
}
```

Optional auth if exposing beyond `127.0.0.1`: pass `--api-key <secret>` or set `VYOM_VOICE_API_KEY`.

---

## Environment Variables

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `VYOM_VOICE_MODELS_DIR` | `./models` (or `~/.vyom-voice/models`) | Where voice model folders live |
| `VYOM_VOICE_IDLE_SECONDS` | `60` | Idle time before unloading model from RAM (`0` = never) |
| `VYOM_VOICE_THREADS` | `1` | CPU inference threads (`1` keeps memory lowest) |
| `VYOM_VOICE_API_KEY` | unset | Optional Bearer token for `vyom-voice serve` |

---

## Run Tests

```bash
python -m unittest discover -s tests -v
```

---

## Adding Custom Voices Later
See [`custom-voice/README.md`](custom-voice/README.md) for how to generate a dataset with a cloning teacher model on GPU/Colab, fine-tune a ~60 MB Piper `.onnx` voice, and drop it into `models/` with zero code changes.
