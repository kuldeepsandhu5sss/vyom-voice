"""Preset Hindi + English voice registry, auto-detection, and drop-in discovery."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")

_RELEASE_BASE = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models"
)


@dataclass(frozen=True)
class VoiceSpec:
    id: str
    name: str
    language: str
    gender: str
    archive: str
    url: str
    default: bool
    notes: str
    license_note: str
    custom: bool = False


PRESET_VOICES: Dict[str, VoiceSpec] = {
    "hi-priyamvada": VoiceSpec(
        id="hi-priyamvada",
        name="Priyamvada (Hindi Female)",
        language="hi",
        gender="female",
        archive="vits-piper-hi_IN-priyamvada-medium.tar.bz2",
        url=f"{_RELEASE_BASE}/vits-piper-hi_IN-priyamvada-medium.tar.bz2",
        default=True,
        notes="Clear, natural Hindi female voice (22.05 kHz, medium).",
        license_note="AI4Bharat indicnlp_corpus — CC BY-NC-SA 4.0 (non-commercial).",
    ),
    "hi-rohan": VoiceSpec(
        id="hi-rohan",
        name="Rohan (Hindi Male)",
        language="hi",
        gender="male",
        archive="vits-piper-hi_IN-rohan-medium.tar.bz2",
        url=f"{_RELEASE_BASE}/vits-piper-hi_IN-rohan-medium.tar.bz2",
        default=True,
        notes="Natural Hindi male voice (22.05 kHz, medium).",
        license_note="IITM IndicTTS / fine-tuned from lessac — check upstream MODEL_CARD (non-commercial).",
    ),
    "en-lessac": VoiceSpec(
        id="en-lessac",
        name="Lessac (English US Female)",
        language="en",
        gender="female",
        archive="vits-piper-en_US-lessac-medium.tar.bz2",
        url=f"{_RELEASE_BASE}/vits-piper-en_US-lessac-medium.tar.bz2",
        default=True,
        notes="Crisp US English female voice (22.05 kHz, medium).",
        license_note="Lessac Blizzard 2013 corpus — research/non-commercial use only.",
    ),
    "en-ryan": VoiceSpec(
        id="en-ryan",
        name="Ryan (English US Male)",
        language="en",
        gender="male",
        archive="vits-piper-en_US-ryan-medium.tar.bz2",
        url=f"{_RELEASE_BASE}/vits-piper-en_US-ryan-medium.tar.bz2",
        default=True,
        notes="Clear US English male voice (22.05 kHz, medium).",
        license_note="RyanSpeech dataset — CC BY-NC-SA 4.0 (non-commercial).",
    ),
    "hi-pratham": VoiceSpec(
        id="hi-pratham",
        name="Pratham (Hindi Male, Default)",
        language="hi",
        gender="male",
        archive="vits-piper-hi_IN-pratham-medium.tar.bz2",
        url=f"{_RELEASE_BASE}/vits-piper-hi_IN-pratham-medium.tar.bz2",
        default=True,
        notes="Most natural conversational Hindi male voice (22.05 kHz, medium).",
        license_note="AI4Bharat indicnlp_corpus — CC BY-NC-SA 4.0 (non-commercial).",
    ),
}

DEFAULT_HINDI_VOICE = "hi-pratham"
DEFAULT_ENGLISH_VOICE = "en-lessac"

VOICE_ALIASES: Dict[str, str] = {
    "hi": "hi-pratham",
    "hindi": "hi-pratham",
    "hi-female": "hi-priyamvada",
    "hi-male": "hi-pratham",
    "priyamvada": "hi-priyamvada",
    "rohan": "hi-rohan",
    "pratham": "hi-pratham",
    "en": "en-lessac",
    "english": "en-lessac",
    "en-female": "en-lessac",
    "en-male": "en-ryan",
    "lessac": "en-lessac",
    "ryan": "en-ryan",
    # OpenAI TTS compatibility aliases
    "alloy": "en-lessac",
    "nova": "hi-priyamvada",
    "echo": "en-ryan",
    "onyx": "hi-pratham",
}


def get_models_dir(override: Optional[str | os.PathLike[str]] = None) -> Path:
    """Resolve the models directory cleanly for both repo checkouts and pip installs."""
    if override is not None:
        return Path(override).expanduser().resolve()
    env_dir = os.environ.get("VYOM_VOICE_MODELS_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    repo_candidate = Path(__file__).resolve().parent.parent / "models"
    if repo_candidate.is_dir():
        return repo_candidate
    return (Path.home() / ".vyom-voice" / "models").resolve()


def validate_voice_id(voice_id: str) -> str:
    """Reject empty or path-traversal voice identifiers."""
    cleaned = voice_id.strip()
    if not _SAFE_ID_RE.match(cleaned):
        raise ValueError(
            f"Invalid voice ID {voice_id!r}. Use only letters, numbers, '-' or '_'."
        )
    return cleaned


def detect_language(text: str) -> str:
    """Detect Hindi when Devanagari script is present; otherwise default to English."""
    return "hi" if _DEVANAGARI_RE.search(text) else "en"


def find_model_files(voice_dir: Path) -> Optional[Tuple[Path, Path, Path]]:
    """Return (onnx_path, tokens_path, espeak_data_dir) if voice_dir is a valid Piper model."""
    if not voice_dir.is_dir():
        return None
    onnx_files = sorted(voice_dir.glob("*.onnx"))
    tokens_path = voice_dir / "tokens.txt"
    data_dir = voice_dir / "espeak-ng-data"
    if not data_dir.is_dir():
        shared = voice_dir.parent / "espeak-ng-data"
        if shared.is_dir():
            data_dir = shared
    if not onnx_files or not tokens_path.is_file() or not data_dir.is_dir():
        return None
    return (onnx_files[0], tokens_path, data_dir)


def discover_custom_voices(models_dir: Path) -> Dict[str, VoiceSpec]:
    """Scan models_dir for user-dropped custom Piper VITS model folders."""
    custom: Dict[str, VoiceSpec] = {}
    if not models_dir.is_dir():
        return custom
    for entry in sorted(models_dir.iterdir()):
        if not entry.is_dir() or entry.name in PRESET_VOICES:
            continue
        if entry.name == "espeak-ng-data" or not _SAFE_ID_RE.match(entry.name):
            continue
        if find_model_files(entry) is None:
            continue
        custom[entry.name] = VoiceSpec(
            id=entry.name,
            name=f"{entry.name} (Custom Drop-In)",
            language="custom",
            gender="unknown",
            archive="",
            url="",
            default=False,
            notes="User-provided Piper VITS ONNX model.",
            license_note="User-provided model.",
            custom=True,
        )
    return custom


def list_all_voices(models_dir: Optional[Path] = None) -> List[VoiceSpec]:
    """Return all preset voices plus any discovered custom drop-in voices."""
    target = get_models_dir(models_dir)
    voices = list(PRESET_VOICES.values())
    voices.extend(discover_custom_voices(target).values())
    return voices


def get_voice_dir(voice_id: str, models_dir: Optional[Path] = None) -> Path:
    """Return the safe resolved directory path for a voice inside models_dir."""
    base = get_models_dir(models_dir)
    safe_id = validate_voice_id(voice_id)
    candidate = (base / safe_id).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise ValueError(f"Voice path escapes models directory: {voice_id!r}") from exc
    return candidate


def resolve_voice(
    voice: str,
    text: str = "",
    models_dir: Optional[Path] = None,
) -> Tuple[VoiceSpec, Path]:
    """Resolve 'auto', an alias, preset ID, or custom folder to (VoiceSpec, voice_dir)."""
    base = get_models_dir(models_dir)
    raw = (voice or "auto").strip().lower()
    if raw == "auto":
        lang = detect_language(text)
        preferred = DEFAULT_HINDI_VOICE if lang == "hi" else DEFAULT_ENGLISH_VOICE
        alt = DEFAULT_ENGLISH_VOICE if lang == "hi" else DEFAULT_HINDI_VOICE
        if find_model_files(get_voice_dir(preferred, base)) is not None:
            return PRESET_VOICES[preferred], get_voice_dir(preferred, base)
        # Fallback to another installed voice matching the detected language
        for spec in list_all_voices(base):
            if spec.language == lang and find_model_files(get_voice_dir(spec.id, base)) is not None:
                return spec, get_voice_dir(spec.id, base)
        # Fallback to any installed preset
        if find_model_files(get_voice_dir(alt, base)) is not None:
            return PRESET_VOICES[alt], get_voice_dir(alt, base)
        for spec in list_all_voices(base):
            if find_model_files(get_voice_dir(spec.id, base)) is not None:
                return spec, get_voice_dir(spec.id, base)
        raise FileNotFoundError(
            f"No voice models installed in {base}. Run: vyom-voice download"
        )

    canonical = VOICE_ALIASES.get(raw, raw)
    safe_id = validate_voice_id(canonical)
    if safe_id in PRESET_VOICES:
        return PRESET_VOICES[safe_id], get_voice_dir(safe_id, base)
    custom = discover_custom_voices(base)
    if safe_id in custom:
        return custom[safe_id], get_voice_dir(safe_id, base)
    available = ", ".join(v.id for v in list_all_voices(base))
    raise ValueError(f"Unknown voice {voice!r}. Available voices: {available}")
