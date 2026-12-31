# vyom-voice

Ultra-tiny, **zero-frontend, zero-cloning, offline Hindi + Punjabi + English TTS** built for **Claude Code, CodeVyom, OpenCode, Codex CLI**, and other AI coding agents — designed to run comfortably inside **≤ 500 MB free RAM**.

- **Zero PyTorch, zero Electron, zero React, zero FastAPI:**
  - Core Hindi + English uses only `sherpa-onnx>=1.12.0,<2.0.0` (built-in `espeak-ng`, zero extra OS install).
  - Optional Punjabi uses lightweight `onnxruntime` + `numpy`.
- **7 branded ready-to-use voices:** Hindi (`deep-vyom`, `deepanshi-vyom`, `veer-vyom`), Punjabi (`diljot-vyom`, `simrat-vyom`), and English (`emma-vyom`, `jack-vyom`) — downloaded on demand so Git stays lean.
- **Auto language detection:** Gurmukhi → `diljot-vyom` (Punjabi), Devanagari → `deep-vyom` (Hindi), Latin → `emma-vyom` (English).
- **Automatic Punjabi script rule:** When an AI agent requests `diljot-vyom` or `simrat-vyom`, both the MCP schema and runtime engine require **pure Punjabi in Gurmukhi script (`ਪੰਜਾਬੀ`)** — rejecting Devanagari or Romanized Punjabi with clear guidance so pronunciation stays natural.
- **Single-model lazy cache + idle auto-unload:** keeps **at most 1 model** in RAM, unloads the previous model *before* loading the next, and drops back to **~52–62 MB idle** after 60 seconds.
- **3 built-in integrations:** zero-dep **MCP server (`stdio`)**, **CLI + agent hook**, and zero-dep **OpenAI-compatible HTTP API** (`POST /v1/audio/speech`).

---

## Official Showcase Voice Samples (Play Inline — Dry & With Music)

> **Instant Play/Pause Web Player:** [`https://kuldeepsandhu5sss.github.io/vyom-voice/`](https://kuldeepsandhu5sss.github.io/vyom-voice/) *(enable GitHub Pages: `Settings → Pages → main / (root)`)*

All 14 samples include **animated waveform `.mp4` previews** (play in-browser on GitHub without downloading!) plus raw **`.wav`** files using the exact official showcase script and original royalty-free cinematic bed (`Am7 → Fmaj7 → C → G`, `intro=1.2s`, `outro=2.6s`, smooth sidechain auto-ducking).

| Voice ID | Language | Gender | Without Music (Dry) | With Music |
| :--- | :--- | :--- | :--- | :--- |
| **`deep-vyom`** *(default HI)* | Hindi (`hi`) | Male | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#deep-vyom) · [mp4](samples/video/deep-vyom_dry.mp4) · [wav](samples/deep-vyom_dry.wav) | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#deep-vyom) · [mp4](samples/video/deep-vyom_music.mp4) · [wav](samples/deep-vyom_music.wav) |
| **`deepanshi-vyom`** | Hindi (`hi`) | Female | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#deepanshi-vyom) · [mp4](samples/video/deepanshi-vyom_dry.mp4) · [wav](samples/deepanshi-vyom_dry.wav) | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#deepanshi-vyom) · [mp4](samples/video/deepanshi-vyom_music.mp4) · [wav](samples/deepanshi-vyom_music.wav) |
| **`veer-vyom`** *(alt HI)* | Hindi (`hi`) | Male | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#veer-vyom) · [mp4](samples/video/veer-vyom_dry.mp4) · [wav](samples/veer-vyom_dry.wav) | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#veer-vyom) · [mp4](samples/video/veer-vyom_music.mp4) · [wav](samples/veer-vyom_music.wav) |
| **`diljot-vyom`** *(default PA)* | Punjabi (`pa`) | Male | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#diljot-vyom) · [mp4](samples/video/diljot-vyom_dry.mp4) · [wav](samples/diljot-vyom_dry.wav) | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#diljot-vyom) · [mp4](samples/video/diljot-vyom_music.mp4) · [wav](samples/diljot-vyom_music.wav) |
| **`simrat-vyom`** | Punjabi (`pa`) | Female | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#simrat-vyom) · [mp4](samples/video/simrat-vyom_dry.mp4) · [wav](samples/simrat-vyom_dry.wav) | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#simrat-vyom) · [mp4](samples/video/simrat-vyom_music.mp4) · [wav](samples/simrat-vyom_music.wav) |
| **`emma-vyom`** *(default EN)* | English (`en`) | Female | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#emma-vyom) · [mp4](samples/video/emma-vyom_dry.mp4) · [wav](samples/emma-vyom_dry.wav) | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#emma-vyom) · [mp4](samples/video/emma-vyom_music.mp4) · [wav](samples/emma-vyom_music.wav) |
| **`jack-vyom`** | English (`en`) | Male | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#jack-vyom) · [mp4](samples/video/jack-vyom_dry.mp4) · [wav](samples/jack-vyom_dry.wav) | [▶ Play](https://kuldeepsandhu5sss.github.io/vyom-voice/#jack-vyom) · [mp4](samples/video/jack-vyom_music.mp4) · [wav](samples/jack-vyom_music.wav) |

*(Note: GitHub strips HTML `<audio>` tags inside `README.md`. To embed Play/Pause bars directly on the README page itself — just like major TTS repos — drag any `.mp4` from `samples/video/` into GitHub's README web editor; GitHub auto-uploads it to `user-attachments` as an inline `<video>` player!)*

### Official Showcase Scripts
- **Hindi (`deep-vyom`, `deepanshi-vyom`, `veer-vyom`):**
  > ज़्यादातर लोग सपने देखते रह जाते हैं, क्योंकि वो हर काम परफेक्ट होने का इंतज़ार करते हैं। सच ये है, कि परफेक्ट कुछ भी नहीं होता, सिर्फ शुरुआत होती है। आज तुम्हारे पास जो समय है, जो छोटा सा लैपटॉप है, जो अधूरा आईडिया है, वही तुम्हारा सबसे बड़ा हथियार है। रोज़ बस एक घंटा ख़ुद पर लगाओ, छह महीने बाद तुम्हें ख़ुद अपनी रफ़्तार पर यक़ीन नहीं होगा। तो सोचना बंद करो, और आज ही पहला कदम उठाओ। व्योम वॉइस के साथ, ये तुम्हारा नया सफ़र है।
- **Punjabi (`diljot-vyom`, `simrat-vyom` — Pure Gurmukhi):**
  > ਜ਼ਿਆਦਾਤਰ ਲੋਕ ਸੁਪਨੇ ਵੇਖਦੇ ਰਹਿ ਜਾਂਦੇ ਨੇ, ਕਿਉਂਕਿ ਉਹ ਹਰ ਕੰਮ ਦੇ ਪਰਫੈਕਟ ਹੋਣ ਦਾ ਇੰਤਜ਼ਾਰ ਕਰਦੇ ਨੇ। ਸੱਚ ਤਾਂ ਇਹ ਹੈ ਕਿ ਪਰਫੈਕਟ ਕੁਝ ਵੀ ਨਹੀਂ ਹੁੰਦਾ, ਸਿਰਫ਼ ਸ਼ੁਰੂਆਤ ਹੁੰਦੀ ਹੈ। ਅੱਜ ਤੁਹਾਡੇ ਕੋਲ ਜੋ ਸਮਾਂ ਹੈ, ਜੋ ਛੋਟਾ ਜਿਹਾ ਲੈਪਟਾਪ ਹੈ, ਜੋ ਅਧੂਰਾ ਆਈਡੀਆ ਹੈ, ਉਹੀ ਤੁਹਾਡਾ ਸਭ ਤੋਂ ਵੱਡਾ ਹਥਿਆਰ ਹੈ। ਰੋਜ਼ ਬੱਸ ਇੱਕ ਘੰਟਾ ਖ਼ੁਦ 'ਤੇ ਲਾਓ। ਛੇ ਮਹੀਨੇ ਬਾਅਦ ਤੁਹਾਨੂੰ ਖ਼ੁਦ ਆਪਣੀ ਰਫ਼ਤਾਰ 'ਤੇ ਯਕੀਨ ਨਹੀਂ ਹੋਵੇਗਾ। ਸੋ, ਸੋਚਣਾ ਬੰਦ ਕਰੋ ਅਤੇ ਅੱਜ ਹੀ ਪਹਿਲਾ ਕਦਮ ਚੁੱਕੋ। ਵਿਯੋਮ ਵੌਇਸ ਦੇ ਨਾਲ, ਇਹ ਤੁਹਾਡਾ ਨਵਾਂ ਸਫ਼ਰ ਹੈ।
- **English (`emma-vyom`, `jack-vyom`):**
  > Most people keep dreaming, because they wait for everything to be perfect. The truth is, nothing is ever perfect, there is only starting. The time you have today, the small laptop in front of you, the unfinished idea, that is your biggest weapon. Just give yourself one hour every single day, and six months from now you will not believe your own speed. So stop overthinking, and take the first step today. With Vyom Voice, this is your new journey.

---

## Rule for AI Agents (Punjabi Voices)

> **Always send pure Punjabi in Gurmukhi script (`ਪੰਜਾਬੀ`)** when calling `diljot-vyom` or `simrat-vyom`. Both the MCP tool schema and `VoiceEngine.synthesize()` reject Devanagari or Romanized Punjabi with an explicit instruction so AI agents translate first and pronunciation stays natural.

---

## Voices, Tuning, Sizes & Licenses

| Voice ID | Engine | Tuning Summary | Disk (Unpacked) | Upstream License |
| :--- | :--- | :--- | :--- | :--- |
| `deep-vyom` *(HI male, default)* | `sherpa-onnx` (Piper) | Single-pass, VITS `0.25/0.22`, speed `1.18`, max pause `70 ms`, `4 kHz` de-grain | 77.4 MB | AI4Bharat `indicnlp_corpus` — CC BY-NC-SA 4.0 |
| `deepanshi-vyom` *(HI female)* | `sherpa-onnx` (Piper) | Same clean `natural` preset | 77.4 MB | AI4Bharat `indicnlp_corpus` — CC BY-NC-SA 4.0 |
| `veer-vyom` *(HI male, alt)* | `sherpa-onnx` (Piper) | Same clean `natural` preset | 77.2 MB | IITM IndicTTS / fine-tuned from `lessac` (NC) |
| `diljot-vyom` *(PA male, default)* | `onnxruntime` (`indic-tiny-tts`) | `16` ODE steps, temp `0.18`, speed `0.96`, deep bass EQ, `4 ms` lookahead limiter (`clipped=0`) | ~95.5 MB shared (`punjabi-vyom/`) | **CC-BY-4.0** (weights, credit AI4Bharat Rasa) + **MIT** (code/Vocos) |
| `simrat-vyom` *(PA female)* | `onnxruntime` (`indic-tiny-tts`) | `16` ODE steps, temp `0.22`, speed `0.96`, warm bass EQ, transparent limiter (`clipped=0`) | shared with `diljot-vyom` | **CC-BY-4.0** (weights, credit AI4Bharat Rasa) + **MIT** (code/Vocos) |
| `emma-vyom` *(EN female, default)* | `sherpa-onnx` (Piper) | Same clean `natural` preset | 77.4 MB | Lessac Blizzard 2013 (research / NC) |
| `jack-vyom` *(EN male)* | `sherpa-onnx` (Piper) | Same clean `natural` preset | 77.4 MB | RyanSpeech — CC BY-NC-SA 4.0 |

> **Licensing note:** The `vyom-voice` **codebase** is **MIT licensed**. Downloaded weights carry their own upstream licenses above. For custom commercial-safe Piper `.onnx` voices, see [`custom-voice/README.md`](custom-voice/README.md).

**Aliases:** `auto`, `hi`/`hindi`/`hi-male`/`deep`/`onyx` → `deep-vyom`, `hi-female`/`deepanshi`/`nova` → `deepanshi-vyom`, `veer` → `veer-vyom`, `pa`/`punjabi`/`pa-male`/`diljot` → `diljot-vyom`, `pa-female`/`simrat` → `simrat-vyom`, `en`/`english`/`en-female`/`emma`/`aria-vyom`/`alloy` → `emma-vyom`, `en-male`/`jack`/`arjun-vyom`/`echo` → `jack-vyom`.

---

## Measured RAM & Speed Benchmark

Measured on Windows (Python 3.12, `sherpa-onnx 1.13.8`, `deep-vyom`, `num_threads=1`, `style="natural"`):

| Mode | Measured RAM | Speed / Notes |
| :--- | :--- | :--- |
| Idle (before loading model) | **18.8 MB** | Default startup footprint |
| Idle (after 60s auto-unload) | **51.9–61.9 MB** | Model freed automatically |
| Active short alert (5–25s) | **~215–305 MB peak** | ~4× faster than real-time (`RTF ~0.25x`) |
| Active long audio (1.84 min / 110s Hindi, 427 words) | **358.6 MB active** (peak **480 MB** cold / **526 MB** warm) | **~27–28s** generation (~**30s** for a full 2-min audio!) |

---

## Quick Start & All Commands

### 1. Install (One-Line from GitHub or Local Clone)
```bash
# Direct one-line install from GitHub (Hindi + English):
pip install "git+https://github.com/kuldeepsandhu5sss/vyom-voice.git"

# Direct one-line install WITH Punjabi (diljot-vyom & simrat-vyom, no PyTorch):
pip install "vyom-voice[punjabi] @ git+https://github.com/kuldeepsandhu5sss/vyom-voice.git"

# OR clone locally for development:
git clone https://github.com/kuldeepsandhu5sss/vyom-voice.git
cd vyom-voice
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux / macOS:      source .venv/bin/activate
pip install -e ".[punjabi]"
```

### 1.5 One-Second Auto Setup (CodeVyom, Claude Code, OpenCode, Antigravity, Codex, Cursor, Windsurf, VS Code)
```bash
# Auto-detect installed agents on this machine and wire vyom-voice MCP safely (creates .bak backups):
vyom-voice setup auto

# Or set up a specific agent instantly:
vyom-voice setup codevyom
vyom-voice setup claude-code
vyom-voice setup opencode
vyom-voice setup antigravity          # works for both Antigravity & Antigravity IDE
vyom-voice setup codex
vyom-voice setup cursor
vyom-voice setup windsurf
vyom-voice setup vscode               # writes workspace .vscode/mcp.json
vyom-voice setup all                  # all global user-level configs

# Preview without writing or print snippet directly:
vyom-voice setup antigravity --dry-run
vyom-voice setup codevyom --print
```

*(Note: If `Scripts/` is not on your Windows `PATH`, run `python -m vyom_voice setup auto` — `setup` automatically writes the exact full interpreter/executable path into each agent config!)*

### 2. Download & Manage Voices
```bash
vyom-voice download                   # Default bundle (HI + PA + EN)
vyom-voice download --all             # All 7 voices including veer-vyom
vyom-voice download deep-vyom emma-vyom
vyom-voice download diljot-vyom       # Installs shared model for diljot-vyom & simrat-vyom
vyom-voice list                       # Show all voices + disk size + install status
vyom-voice list --json                # Machine-readable JSON for AI agents (1-call lookup)
vyom-voice remove veer-vyom           # Delete a downloaded voice
vyom-voice doctor                     # Check Python, sherpa-onnx, audio player, disk
```

### 3. Speak & Save WAV
```bash
# Auto language detection (Devanagari -> deep-vyom, Gurmukhi -> diljot-vyom, English -> emma-vyom)
vyom-voice speak "नमस्ते! काम पूरा हो गया है।"
vyom-voice speak "ਸਤ ਸ੍ਰੀ ਅਕਾਲ! ਕੰਮ ਪੂਰਾ ਹੋ ਗਿਆ।"
vyom-voice speak "All tests passed successfully."

# Explicit voice & WAV output
vyom-voice speak "Build failed on line 42." --voice jack-vyom
vyom-voice save "नमस्ते दोस्त!" -o hello.wav --voice deepanshi-vyom
vyom-voice save "ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ ਦੋਸਤੋ!" -o pa.wav --voice simrat-vyom

# Delivery styles:
#   natural (default), auto (Zero-bloat Auto-Director picks mood from script!),
#   motivational, bollywood_dramatic, bold_reel, sad, conversational, warm, dramatic, neutral
vyom-voice save "मेहनत और हिम्मत से सपने पूरे करो!" -o motivate.wav --voice deep-vyom --style auto
vyom-voice save "एक कड़वी सच्चाई बताऊँ?" -o hook.wav --voice deep-vyom --style bold_reel
```

### 4. AI Coding Tool Integrations

**Claude Code** — copy [`examples/claude-code.json`](examples/claude-code.json):
```json
{
  "mcpServers": {
    "vyom-voice": {
      "command": "vyom-voice",
      "args": ["mcp"]
    }
  },
  "hooks": {
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "vyom-voice hook --voice auto --max-chars 240"
          }
        ]
      }
    ]
  }
}
```

**Ready-to-copy templates:** [`examples/codevyom.json`](examples/codevyom.json) · [`examples/claude-code.json`](examples/claude-code.json) · [`examples/opencode.json`](examples/opencode.json) · [`examples/antigravity.json`](examples/antigravity.json) · [`examples/codex.toml`](examples/codex.toml) · [`examples/cursor.json`](examples/cursor.json) · [`examples/windsurf.json`](examples/windsurf.json) · [`examples/vscode-mcp.json`](examples/vscode-mcp.json)

**Windows download note:** `vyom-voice download` prefers built-in `curl.exe -4` on Windows (avoids IPv6 hangs that stall `urllib` ~10× slower) with HTTPS-only redirects, stall detection, and automatic fallback to `urllib`. Non-admin / read-only installs automatically store models in `~/.vyom-voice/models`.

**CodeVyom / Any OpenAI-Compatible Client:**
```bash
vyom-voice serve --host 127.0.0.1 --port 3900
# Optional auth when exposing beyond localhost:
vyom-voice serve --host 0.0.0.0 --port 3900 --api-key "YOUR_SECRET"
```
```bash
curl -X POST http://127.0.0.1:3900/v1/audio/speech \
  -H "Content-Type: application/json" \
  -d '{"model":"vyom-voice-piper","input":"नमस्ते, CodeVyom तैयार है!","voice":"auto","response_format":"wav"}' \
  --output reply.wav
```

### 5. Environment Variables
| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `VYOM_VOICE_MODELS_DIR` | `./models` (or `~/.vyom-voice/models`) | Voice model folder |
| `VYOM_VOICE_IDLE_SECONDS` | `60` | Idle seconds before unloading model from RAM (`0` = keep loaded) |
| `VYOM_VOICE_THREADS` | `1` | CPU inference threads (`1` keeps memory lowest) |
| `VYOM_VOICE_API_KEY` | unset | Optional Bearer token for `vyom-voice serve` |

### 6. Regenerate Samples & Run Tests
```bash
# Regenerate all 14 official dry + with-music samples under samples/
python examples/generate_samples.py

# Render a custom Hindi script with original royalty-free cinematic music
python examples/render_showcase.py

# Run full unit test suite
python -m unittest discover -s tests -v
```
