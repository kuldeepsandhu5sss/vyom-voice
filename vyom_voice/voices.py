"""Branded vyom-voice registry (Hindi, Punjabi, English), auto-detect, and custom drop-in discovery."""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_GURMUKHI_RE = re.compile(r"[\u0A00-\u0A7F]")
# Exclude shared Indic danda punctuation (। U+0964, ॥ U+0965) used in both Hindi and Punjabi.
_DEVANAGARI_RE = re.compile(r"[\u0900-\u0963\u0966-\u097F]")
_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")

_RELEASE_BASE = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models"
)
PUNJABI_HF_REPO = "sulabhkatiyar/indic-tiny-tts-punjabi"
PUNJABI_STORAGE_NAME = "punjabi-vyom"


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
    engine: str = "piper"
    speaker: str = ""
    storage_name: str = ""
    custom: bool = False


PRESET_VOICES: Dict[str, VoiceSpec] = {
    "deep-vyom": VoiceSpec(
        id="deep-vyom",
        name="Deep Vyom (Hindi Male, Default)",
        language="hi",
        gender="male",
        archive="vits-piper-hi_IN-pratham-medium.tar.bz2",
        url=f"{_RELEASE_BASE}/vits-piper-hi_IN-pratham-medium.tar.bz2",
        default=True,
        notes="Most natural Hindi male voice (22.05 kHz, medium, Piper VITS).",
        license_note="AI4Bharat indicnlp_corpus — CC BY-NC-SA 4.0 (non-commercial).",
    ),
    "deepanshi-vyom": VoiceSpec(
        id="deepanshi-vyom",
        name="Deepanshi Vyom (Hindi Female)",
        language="hi",
        gender="female",
        archive="vits-piper-hi_IN-priyamvada-medium.tar.bz2",
        url=f"{_RELEASE_BASE}/vits-piper-hi_IN-priyamvada-medium.tar.bz2",
        default=True,
        notes="Clear Hindi female voice (22.05 kHz, medium, Piper VITS).",
        license_note="AI4Bharat indicnlp_corpus — CC BY-NC-SA 4.0 (non-commercial).",
    ),
    "veer-vyom": VoiceSpec(
        id="veer-vyom",
        name="Veer Vyom (Hindi Male, Alternate)",
        language="hi",
        gender="male",
        archive="vits-piper-hi_IN-rohan-medium.tar.bz2",
        url=f"{_RELEASE_BASE}/vits-piper-hi_IN-rohan-medium.tar.bz2",
        default=False,
        notes="Alternate Hindi male voice (22.05 kHz, medium, Piper VITS).",
        license_note="IITM IndicTTS / fine-tuned from lessac — non-commercial.",
    ),
    "diljot-vyom": VoiceSpec(
        id="diljot-vyom",
        name="Diljot Vyom (Punjabi Male, Default)",
        language="pa",
        gender="male",
        archive="",
        url=f"https://huggingface.co/{PUNJABI_HF_REPO}",
        default=True,
        notes="Gurmukhi Punjabi male voice (24 kHz, 22.5M ONNX Runtime).",
        license_note="CC-BY-4.0 (weights, credit AI4Bharat Rasa) + MIT (code/Vocos).",
        engine="indic_tiny_onnx",
        speaker="male",
        storage_name=PUNJABI_STORAGE_NAME,
    ),
    "simrat-vyom": VoiceSpec(
        id="simrat-vyom",
        name="Simrat Vyom (Punjabi Female)",
        language="pa",
        gender="female",
        archive="",
        url=f"https://huggingface.co/{PUNJABI_HF_REPO}",
        default=True,
        notes="Gurmukhi Punjabi female voice (24 kHz, 22.5M ONNX Runtime).",
        license_note="CC-BY-4.0 (weights, credit AI4Bharat Rasa) + MIT (code/Vocos).",
        engine="indic_tiny_onnx",
        speaker="female",
        storage_name=PUNJABI_STORAGE_NAME,
    ),
    "emma-vyom": VoiceSpec(
        id="emma-vyom",
        name="Emma Vyom (English US Female, Default)",
        language="en",
        gender="female",
        archive="vits-piper-en_US-lessac-medium.tar.bz2",
        url=f"{_RELEASE_BASE}/vits-piper-en_US-lessac-medium.tar.bz2",
        default=True,
        notes="Crisp US English female voice (22.05 kHz, medium, Piper VITS).",
        license_note="Lessac Blizzard 2013 corpus — research/non-commercial use only.",
    ),
    "jack-vyom": VoiceSpec(
        id="jack-vyom",
        name="Jack Vyom (English US Male)",
        language="en",
        gender="male",
        archive="vits-piper-en_US-ryan-medium.tar.bz2",
        url=f"{_RELEASE_BASE}/vits-piper-en_US-ryan-medium.tar.bz2",
        default=True,
        notes="Clear US English male voice (22.05 kHz, medium, Piper VITS).",
        license_note="RyanSpeech dataset — CC BY-NC-SA 4.0 (non-commercial).",
    ),
}

DEFAULT_HINDI_VOICE = "deep-vyom"
DEFAULT_PUNJABI_VOICE = "diljot-vyom"
DEFAULT_ENGLISH_VOICE = "emma-vyom"

PUNJABI_SCRIPT_RULE = (
    "Punjabi voices (diljot-vyom / simrat-vyom) require pure Punjabi written in "
    "Gurmukhi script (ਪੰਜਾਬੀ, e.g., 'ਸਤ ਸ੍ਰੀ ਅਕਾਲ'). Please translate Hindi/Devanagari "
    "or Romanized Punjabi into pure Gurmukhi Punjabi first so the voice sounds natural."
)

_LANG_DEFAULTS = {
    "hi": DEFAULT_HINDI_VOICE,
    "pa": DEFAULT_PUNJABI_VOICE,
    "en": DEFAULT_ENGLISH_VOICE,
}

VOICE_ALIASES: Dict[str, str] = {
    # Hindi friendly + legacy aliases
    "hi": "deep-vyom",
    "hindi": "deep-vyom",
    "hi-male": "deep-vyom",
    "hi-pratham": "deep-vyom",
    "pratham": "deep-vyom",
    "deep": "deep-vyom",
    "hi-female": "deepanshi-vyom",
    "hi-priyamvada": "deepanshi-vyom",
    "priyamvada": "deepanshi-vyom",
    "deepanshi": "deepanshi-vyom",
    "hi-rohan": "veer-vyom",
    "rohan": "veer-vyom",
    "veer": "veer-vyom",
    # Punjabi friendly aliases
    "pa": "diljot-vyom",
    "punjabi": "diljot-vyom",
    "pa-male": "diljot-vyom",
    "diljot": "diljot-vyom",
    "pa-female": "simrat-vyom",
    "simrat": "simrat-vyom",
    # English friendly + legacy aliases
    "en": "emma-vyom",
    "english": "emma-vyom",
    "en-female": "emma-vyom",
    "en-lessac": "emma-vyom",
    "lessac": "emma-vyom",
    "emma": "emma-vyom",
    "aria-vyom": "emma-vyom",
    "aria": "emma-vyom",
    "en-male": "jack-vyom",
    "en-ryan": "jack-vyom",
    "ryan": "jack-vyom",
    "jack": "jack-vyom",
    "arjun-vyom": "jack-vyom",
    "arjun": "jack-vyom",
    # OpenAI TTS compatibility aliases
    "alloy": "emma-vyom",
    "echo": "jack-vyom",
    "nova": "deepanshi-vyom",
    "onyx": "deep-vyom",
}


def _is_writable_dir(path: Path) -> bool:
    """Verify directory is actually writable (reliable on Windows where os.access lies)."""
    if not path.is_dir():
        return False
    try:
        with tempfile.NamedTemporaryFile(dir=path, prefix=".vyom-write-test-"):
            return True
    except OSError:
        return False


def get_models_dir(override: Optional[str | os.PathLike[str]] = None) -> Path:
    """Resolve a writable models directory cleanly for both repo checkouts and pip installs."""
    if override is not None:
        return Path(override).expanduser().resolve()
    env_dir = os.environ.get("VYOM_VOICE_MODELS_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    repo_candidate = Path(__file__).resolve().parent.parent / "models"
    if repo_candidate.is_dir() and _is_writable_dir(repo_candidate):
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
    """Detect Punjabi (Gurmukhi), Hindi (Devanagari), or default to English."""
    if _GURMUKHI_RE.search(text):
        return "pa"
    if _DEVANAGARI_RE.search(text):
        return "hi"
    return "en"


def validate_punjabi_script(text: str) -> None:
    """Enforce pure Gurmukhi script for Punjabi voices so pronunciation stays natural."""
    if _DEVANAGARI_RE.search(text) or not _GURMUKHI_RE.search(text):
        raise ValueError(PUNJABI_SCRIPT_RULE)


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


def is_indic_tiny_installed(model_dir: Path) -> bool:
    """Check whether pure-ONNX indic-tiny-tts runtime + graphs are present."""
    required = (
        model_dir / "config.json",
        model_dir / "onnx" / "text_encoder.onnx",
        model_dir / "onnx" / "flow_decoder.onnx",
        model_dir / "onnx" / "vocoder.onnx",
        model_dir / "onnx" / "onnx_manifest.json",
        model_dir / "indic_tiny_tts" / "__init__.py",
    )
    return all(p.is_file() for p in required)


def get_voice_dir(voice_id: str, models_dir: Optional[Path] = None) -> Path:
    """Return the safe resolved storage directory path for a voice inside models_dir."""
    base = get_models_dir(models_dir)
    safe_id = validate_voice_id(voice_id)
    folder_name = safe_id
    if safe_id in PRESET_VOICES and PRESET_VOICES[safe_id].storage_name:
        folder_name = PRESET_VOICES[safe_id].storage_name
    candidate = (base / folder_name).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise ValueError(f"Voice path escapes models directory: {voice_id!r}") from exc
    return candidate


def is_voice_installed(spec: VoiceSpec, models_dir: Optional[Path] = None) -> bool:
    vdir = get_voice_dir(spec.id, models_dir)
    if spec.engine == "indic_tiny_onnx":
        return is_indic_tiny_installed(vdir)
    return find_model_files(vdir) is not None


def discover_custom_voices(models_dir: Path) -> Dict[str, VoiceSpec]:
    """Scan models_dir for user-dropped custom Piper VITS model folders."""
    custom: Dict[str, VoiceSpec] = {}
    if not models_dir.is_dir():
        return custom
    reserved = set(PRESET_VOICES.keys()) | {
        v.storage_name for v in PRESET_VOICES.values() if v.storage_name
    } | {"espeak-ng-data"}
    for entry in sorted(models_dir.iterdir()):
        if not entry.is_dir() or entry.name in reserved:
            continue
        if not _SAFE_ID_RE.match(entry.name):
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


def resolve_voice(
    voice: str,
    text: str = "",
    models_dir: Optional[Path] = None,
) -> Tuple[VoiceSpec, Path]:
    """Resolve 'auto', an alias, branded ID, or custom folder to (VoiceSpec, storage_dir)."""
    base = get_models_dir(models_dir)
    raw = (voice or "auto").strip().lower()
    if raw == "auto":
        lang = detect_language(text)
        preferred_id = _LANG_DEFAULTS[lang]
        preferred = PRESET_VOICES[preferred_id]
        if is_voice_installed(preferred, base):
            return preferred, get_voice_dir(preferred.id, base)
        for spec in list_all_voices(base):
            if spec.language == lang and is_voice_installed(spec, base):
                return spec, get_voice_dir(spec.id, base)
        for fallback_id in (DEFAULT_HINDI_VOICE, DEFAULT_ENGLISH_VOICE, DEFAULT_PUNJABI_VOICE):
            fb = PRESET_VOICES[fallback_id]
            if is_voice_installed(fb, base):
                return fb, get_voice_dir(fb.id, base)
        for spec in list_all_voices(base):
            if is_voice_installed(spec, base):
                return spec, get_voice_dir(spec.id, base)
        raise FileNotFoundError(
            f"No voice models installed in {base}. Run: vyom-voice download"
        )

    canonical = VOICE_ALIASES.get(raw, raw)
    safe_id = validate_voice_id(canonical)
    if safe_id in PRESET_VOICES:
        spec = PRESET_VOICES[safe_id]
        return spec, get_voice_dir(safe_id, base)
    custom = discover_custom_voices(base)
    if safe_id in custom:
        return custom[safe_id], get_voice_dir(safe_id, base)
    available = ", ".join(v.id for v in list_all_voices(base))
    raise ValueError(f"Unknown voice {voice!r}. Available voices: {available}")
