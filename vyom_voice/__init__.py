"""vyom-voice: Ultra-tiny offline Hindi + English TTS for AI coding agents."""

__version__ = "0.1.0"

from .engine import VoiceEngine
from .voices import PRESET_VOICES, VoiceSpec, get_models_dir, list_all_voices

__all__ = [
    "__version__",
    "PRESET_VOICES",
    "VoiceEngine",
    "VoiceSpec",
    "get_models_dir",
    "list_all_voices",
]
