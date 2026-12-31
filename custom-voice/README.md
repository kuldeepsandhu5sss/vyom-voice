# Custom Voice Drop-In Guide (Teacher → Student Pipeline)

`vyom-voice` does **not** include voice cloning at runtime because cloning models need **2–8+ GB RAM/VRAM**. Instead, you can train a tiny **~60 MB Piper VITS `.onnx`** voice once on a GPU (e.g. Google Colab) and drop it into `models/`.

> **Consent Rule:** Only use your own voice or a voice where you have explicit written permission from the speaker. Do not distribute cloned voices of other people.

## Why 1–2 Short Audio Clips Aren't Enough Directly
- A 10–30 second clip only works with heavy zero-shot cloning models (`VoxCPM2`, `IndicF5`, `OmniVoice`).
- A tiny ~60 MB Piper `.onnx` model needs **hundreds to thousands of clean transcribed sentences** (typically 30 minutes to a few hours of clean speech when fine-tuning).

## Two-Step Shortcut (Colab / GPU)
1. **Teacher (Generate Dataset):** Run a commercial-friendly cloning model such as **`OpenBMB/VoxCPM` (`VoxCPM2`, Apache-2.0)** using your 1–2 clean reference clips to synthesize 500–2,000 Hindi or English sentences. Because you generate them from text, you already have exact transcripts.
2. **Student (Fine-Tune Piper VITS → Export ONNX):** Fine-tune from a matching Piper Hindi/English checkpoint (`rhasspy/piper1-gpl` / Piper training guide), export to `<my-voice>.onnx` with `sherpa-onnx` metadata, and include `tokens.txt` + `espeak-ng-data/`.

> **Raw PyTorch Piper export tip:** `sherpa-onnx` expects these 7 `metadata_props` keys embedded in the `.onnx` file (missing tags cause load failures): `model_type=vits`, `comment=piper`, `language=Hindi` (or `English`), `voice=hi` (or `en`), `has_espeak=1`, `n_speakers=1`, and `sample_rate=22050`.

## Dropping It Into `vyom-voice`
Place your exported folder directly under `models/`:

```text
models/
└── my-hindi-voice/
    ├── my-hindi-voice.onnx
    ├── tokens.txt
    └── espeak-ng-data/   # Optional if models/espeak-ng-data/ already exists
```

Then run (zero code changes needed!):

```bash
vyom-voice list
vyom-voice speak "नमस्ते, यह मेरी कस्टम आवाज़ है।" --voice my-hindi-voice
```
