"""Lazy single-model sherpa-onnx TTS engine with idle auto-unload and stdlib WAV output."""

from __future__ import annotations

import array
import gc
import io
import os
import platform
import re
import shutil
import subprocess
import tempfile
import threading
import wave
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from .expressive import (
    DEFAULT_STYLE_SPEED,
    DIRECTOR_PROFILES,
    DIRECTOR_STYLES,
    VALID_STYLES,
    apply_director_chain,
    apply_fade,
    apply_punjabi_chain,
    apply_warmth_chain,
    compact_pauses,
    gain_scale,
    plan_beats,
    resolve_style,
    synth_soft_breath,
    trim_silence,
    vits_expressiveness,
)
from .voices import (
    find_model_files,
    get_models_dir,
    is_indic_tiny_installed,
    is_voice_installed,
    list_all_voices,
    resolve_voice,
    validate_punjabi_script,
)

MAX_TEXT_CHARS = 5000
MIN_SPEED = 0.5
MAX_SPEED = 2.0

_CODE_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_PUNCT_RE = re.compile(r"[#*_>~]+")
_MULTI_SPACE_RE = re.compile(r"\s+")


def clamp_speed(speed: float) -> float:
    return max(MIN_SPEED, min(MAX_SPEED, float(speed)))


def validate_text(text: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        raise ValueError("Text cannot be empty.")
    if len(cleaned) > MAX_TEXT_CHARS:
        raise ValueError(
            f"Text too long ({len(cleaned)} chars). Maximum allowed is {MAX_TEXT_CHARS} chars."
        )
    return cleaned


def clean_for_speech(text: str, max_chars: int = 280) -> str:
    """Strip markdown/code fences so AI agent outputs sound clean when spoken aloud."""
    out = _CODE_BLOCK_RE.sub(" code block omitted. ", text or "")
    out = _MD_LINK_RE.sub(r"\1", out)
    out = _INLINE_CODE_RE.sub(r"\1", out)
    out = _MD_PUNCT_RE.sub(" ", out)
    out = _MULTI_SPACE_RE.sub(" ", out).strip()
    if max_chars > 0 and len(out) > max_chars:
        cut = out[:max_chars].rsplit(" ", 1)[0].strip()
        out = (cut or out[:max_chars]).rstrip(".,;:") + "..."
    return out


def encode_wav_bytes(samples: Any, sample_rate: int) -> bytes:
    """Encode float [-1.0, 1.0] samples to 16-bit mono PCM WAV without numpy/soundfile."""
    pcm = array.array("h")
    for s in samples:
        if s > 1.0:
            s = 1.0
        elif s < -1.0:
            s = -1.0
        pcm.append(int(s * 32767.0))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def detect_audio_player() -> str:
    """Return the platform audio playback mechanism name."""
    system = platform.system()
    if system == "Windows":
        return "winsound"
    if system == "Darwin" and shutil.which("afplay"):
        return "afplay"
    for cmd in ("paplay", "aplay", "pw-play", "ffplay"):
        if shutil.which(cmd):
            return cmd
    return "none"


def play_wav_file(path: Path) -> None:
    """Play a WAV file safely using native OS tooling (never shell=True)."""
    system = platform.system()
    if system == "Windows":
        import winsound

        winsound.PlaySound(str(path), winsound.SND_FILENAME)
        return

    player = detect_audio_player()
    if player == "none":
        raise RuntimeError(
            "No audio player found. Install paplay, aplay, pw-play, or ffplay, "
            "or use `vyom-voice save` to write a WAV file."
        )
    if player == "ffplay":
        cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(path)]
    else:
        cmd = [player, str(path)]
    subprocess.run(cmd, check=True)


def _default_sherpa_loader(
    onnx_path: Path,
    tokens_path: Path,
    data_dir: Path,
    num_threads: int,
    noise_scale: float = 0.667,
    noise_scale_w: float = 0.80,
) -> Any:
    try:
        import sherpa_onnx
    except ImportError as exc:
        raise RuntimeError(
            "sherpa-onnx is not installed. Run: pip install 'sherpa-onnx>=1.12.0,<2.0.0'"
        ) from exc

    config = sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(
            vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                model=str(onnx_path),
                tokens=str(tokens_path),
                data_dir=str(data_dir),
                noise_scale=float(noise_scale),
                noise_scale_w=float(noise_scale_w),
            ),
            provider="cpu",
            num_threads=num_threads,
        )
    )
    return sherpa_onnx.OfflineTts(config)


def _default_indic_tiny_loader(model_dir: Path, num_threads: int) -> Any:
    import sys

    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "Punjabi voices (diljot-vyom / simrat-vyom) require onnxruntime and numpy. "
            'Run: pip install -e ".[punjabi]"'
        ) from exc

    dir_str = str(model_dir)
    if dir_str not in sys.path:
        sys.path.insert(0, dir_str)
    from indic_tiny_tts import TinyTTSOnnx

    return TinyTTSOnnx.from_pretrained(dir_str, threads=num_threads)


class VoiceEngine:
    """Thread-safe TTS engine keeping at most one ONNX model in RAM at a time."""

    def __init__(
        self,
        models_dir: Optional[Path] = None,
        idle_seconds: Optional[float] = None,
        num_threads: Optional[int] = None,
        loader: Optional[Callable[[Path, Path, Path, int], Any]] = None,
    ) -> None:
        self.models_dir = get_models_dir(models_dir)
        env_idle = os.environ.get("VYOM_VOICE_IDLE_SECONDS", "60")
        env_threads = os.environ.get("VYOM_VOICE_THREADS", "1")
        self.idle_seconds = float(idle_seconds if idle_seconds is not None else env_idle)
        self.num_threads = max(1, int(num_threads if num_threads is not None else env_threads))
        self._loader = loader or _default_sherpa_loader
        self._lock = threading.Lock()
        self._tts: Any = None
        self._loaded_voice_id: Optional[str] = None
        self._loaded_key: Optional[tuple[str, float, float]] = None
        self._last_style: Optional[str] = None
        self._timer: Optional[threading.Timer] = None

    def _cancel_timer_locked(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _arm_timer_locked(self) -> None:
        self._cancel_timer_locked()
        if self.idle_seconds > 0:
            timer = threading.Timer(self.idle_seconds, self.unload)
            timer.daemon = True
            self._timer = timer
            timer.start()

    def unload(self) -> bool:
        """Explicitly free the loaded model from RAM. Returns True if one was loaded."""
        with self._lock:
            self._cancel_timer_locked()
            was_loaded = self._tts is not None
            self._tts = None
            self._loaded_voice_id = None
            self._loaded_key = None
        if was_loaded:
            gc.collect()
        return was_loaded

    def _missing_voice_error(self, voice_id: str, voice_dir: Path) -> FileNotFoundError:
        installed = [
            spec.id for spec in list_all_voices(self.models_dir) if is_voice_installed(spec, self.models_dir)
        ]
        avail = f" Installed voices available now: {', '.join(installed)}." if installed else " No voice models installed yet."
        return FileNotFoundError(
            f"Voice model {voice_id!r} is not installed in {voice_dir}.{avail} "
            f"Run: vyom-voice download {voice_id}"
        )

    def _ensure_loaded_locked(
        self,
        voice_id: str,
        voice_dir: Path,
        noise_scale: float = 0.667,
        noise_scale_w: float = 0.80,
    ) -> Any:
        cache_key = (voice_id, round(noise_scale, 3), round(noise_scale_w, 3))
        if self._tts is not None and self._loaded_key == cache_key:
            return self._tts
        files = find_model_files(voice_dir)
        if files is None:
            raise self._missing_voice_error(voice_id, voice_dir)
        # Release previous model BEFORE loading the new one to avoid peak RAM doubling.
        if self._tts is not None:
            self._tts = None
            self._loaded_voice_id = None
            self._loaded_key = None
            gc.collect()
        onnx_path, tokens_path, data_dir = files
        if self._loader is _default_sherpa_loader:
            self._tts = _default_sherpa_loader(
                onnx_path, tokens_path, data_dir, self.num_threads, noise_scale, noise_scale_w
            )
        else:
            self._tts = self._loader(onnx_path, tokens_path, data_dir, self.num_threads)
        self._loaded_voice_id = voice_id
        self._loaded_key = cache_key
        return self._tts

    def _ensure_indic_loaded_locked(self, voice_id: str, model_dir: Path) -> Any:
        # Both diljot-vyom & simrat-vyom share the single loaded punjabi-vyom runtime.
        cache_key = ("indic_tiny_onnx", 0.0, 0.0)
        if self._tts is not None and self._loaded_key == cache_key:
            self._loaded_voice_id = voice_id
            return self._tts
        if not is_indic_tiny_installed(model_dir):
            raise self._missing_voice_error(voice_id, model_dir)
        if self._tts is not None:
            self._tts = None
            self._loaded_voice_id = None
            self._loaded_key = None
            gc.collect()
        self._tts = _default_indic_tiny_loader(model_dir, self.num_threads)
        self._loaded_voice_id = voice_id
        self._loaded_key = cache_key
        return self._tts

    def synthesize(
        self,
        text: str,
        voice: str = "auto",
        speed: Optional[float] = None,
        style: str = "natural",
    ) -> Tuple[bytes, int, str]:
        """Synthesize text to 16-bit mono WAV bytes.

        style: 'natural' (default locked clean chain), 'auto' (zero-bloat local
               Auto-Director picking mood from script), 'motivational',
               'bollywood_dramatic', 'bold_reel', 'sad', 'neutral', 'warm',
               'conversational', or 'dramatic'.
        """
        cleaned = validate_text(text)
        mode = resolve_style(cleaned, style)
        raw_speed = DEFAULT_STYLE_SPEED[mode] if speed is None else float(speed)
        spd = clamp_speed(raw_speed)
        spec, voice_dir = resolve_voice(voice, cleaned, self.models_dir)
        noise_scale, noise_scale_w = vits_expressiveness(mode)
        with self._lock:
            self._last_style = mode
            self._cancel_timer_locked()
            if spec.engine == "indic_tiny_onnx":
                validate_punjabi_script(cleaned)
                tts = self._ensure_indic_loaded_locked(spec.id, voice_dir)
                # Dedicated Punjabi tuning (Hindi/English stay completely untouched):
                # - NO internal compact_pauses splicing -> 100% uninterrupted natural word flow
                # - temperature=0.25 + 16 Euler ODE steps -> much less kanpan/vibration, clean consonants
                # - Clean outer silence trim only + heavier deeper apply_punjabi_chain
                # - Strip stray ASCII apostrophes (e.g. 'ਤੇ -> ਤੇ) that trip char-level tokenizer
                pa_text = cleaned.replace("'", "").replace("’", "")
                if mode == "neutral":
                    tts.n_timesteps = 4
                    tts.temperature = 0.667
                    tts.pause_s = 0.15
                    pa_speed = spd if speed is not None else 1.0
                else:
                    pa_speed_map = {
                        "sad": 0.91,
                        "bollywood_dramatic": 0.90,
                        "motivational": 0.98,
                        "bold_reel": 1.03,
                    }
                    tts.n_timesteps = 16
                    tts.temperature = 0.18 if spec.speaker == "male" else 0.22
                    tts.pause_s = 0.14 if mode in ("sad", "bollywood_dramatic") else 0.11
                    pa_speed = spd if speed is not None else pa_speed_map.get(mode, 0.96)
                raw_wav = tts.synthesize(pa_text, voice=spec.speaker, speed=pa_speed, seed=42)
                sr = int(tts.sample_rate)
                samples = [float(x) for x in raw_wav]
                if not samples or sr <= 0:
                    raise RuntimeError(
                        f"Punjabi engine returned empty audio for voice {spec.id!r}."
                    )
                if mode == "neutral":
                    wav_bytes = encode_wav_bytes(samples, sr)
                else:
                    trimmed = trim_silence(samples, sr, threshold=0.005, keep_lead_ms=35.0, keep_tail_ms=65.0)
                    # Only shrink giant 0.3-1.4s model voids; NEVER touch <140 ms word closures!
                    tightened = compact_pauses(
                        trimmed,
                        sr,
                        silence_threshold=0.008,
                        min_pause_ms=140.0,
                        short_ratio=0.72,
                        max_pause_ms=240.0,
                        fade_ms=14.0,
                    )
                    faded = apply_fade(tightened, sr, fade_ms=12.0)
                    cleaned_audio = apply_punjabi_chain(faded, sr, speaker=spec.speaker)
                    wav_bytes = encode_wav_bytes(cleaned_audio, sr)
                self._arm_timer_locked()
                return wav_bytes, sr, spec.id
            tts = self._ensure_loaded_locked(
                spec.id, voice_dir, noise_scale=noise_scale, noise_scale_w=noise_scale_w
            )
            if mode in ("neutral", "natural") or mode in DIRECTOR_STYLES:
                audio = tts.generate(cleaned, sid=0, speed=spd)
                if not audio.samples or int(audio.sample_rate) <= 0:
                    raise RuntimeError(
                        f"TTS engine returned empty audio for voice {spec.id!r}. "
                        "Verify sherpa-onnx is pinned to <2.0.0 (built-in espeak-ng frontend)."
                    )
                sr = int(audio.sample_rate)
                if mode == "neutral":
                    wav_bytes = encode_wav_bytes(audio.samples, sr)
                elif mode == "natural":
                    trimmed = trim_silence(audio.samples, sr, threshold=0.012, keep_lead_ms=20.0, keep_tail_ms=40.0)
                    tightened = compact_pauses(
                        trimmed,
                        sr,
                        silence_threshold=0.010,
                        min_pause_ms=70.0,
                        short_ratio=0.45,
                        max_pause_ms=70.0,
                    )
                    faded = apply_fade(tightened, sr, fade_ms=10.0)
                    cleaned_audio = apply_warmth_chain(faded, sr, style="natural")
                    wav_bytes = encode_wav_bytes(cleaned_audio, sr)
                else:
                    prof = DIRECTOR_PROFILES[mode]
                    trimmed = trim_silence(audio.samples, sr, threshold=0.012, keep_lead_ms=20.0, keep_tail_ms=40.0)
                    tightened = compact_pauses(
                        trimmed,
                        sr,
                        silence_threshold=0.010,
                        min_pause_ms=float(prof["min_pause_ms"]),  # type: ignore[arg-type]
                        short_ratio=float(prof["short_ratio"]),    # type: ignore[arg-type]
                        max_pause_ms=float(prof["max_pause_ms"]),  # type: ignore[arg-type]
                    )
                    faded = apply_fade(tightened, sr, fade_ms=10.0)
                    cleaned_audio = apply_director_chain(faded, sr, style=mode)
                    wav_bytes = encode_wav_bytes(cleaned_audio, sr)
            else:
                beats = plan_beats(cleaned, base_speed=spd, style=mode)
                if not beats:
                    raise ValueError("Text produced no speakable clauses.")
                speech_segments: list[tuple[list[float], float, bool]] = []
                sr = 0
                for idx, beat in enumerate(beats):
                    beat_speed = clamp_speed(spd * beat.speed_mult)
                    audio = tts.generate(beat.text, sid=0, speed=beat_speed)
                    if not audio.samples or int(audio.sample_rate) <= 0:
                        continue
                    sr = int(audio.sample_rate)
                    g = gain_scale(beat.gain_db)
                    trimmed = trim_silence(audio.samples, sr, threshold=0.012, keep_lead_ms=20.0, keep_tail_ms=35.0)
                    if not trimmed:
                        continue
                    for j in range(len(trimmed)):
                        trimmed[j] *= g
                    seg = apply_fade(trimmed, sr, fade_ms=10.0)
                    speech_segments.append((seg, beat.pause_after_s, beat.breath_before))
                if not speech_segments or sr <= 0:
                    raise RuntimeError(
                        f"TTS engine returned empty audio for voice {spec.id!r}. "
                        "Verify sherpa-onnx is pinned to <2.0.0 (built-in espeak-ng frontend)."
                    )
                # Use compact float32 array buffers so dramatic scripts stay well under 500 MB RAM.
                flat_speech = array.array("f")
                offsets: list[tuple[int, int, float, bool]] = []
                for seg, pause_s, breath_before in speech_segments:
                    start = len(flat_speech)
                    flat_speech.extend(seg)
                    offsets.append((start, len(flat_speech), pause_s, breath_before))
                warm_speech = apply_warmth_chain(flat_speech, sr, style=mode)
                del flat_speech

                final_samples = array.array("f")
                for idx, (start, end, pause_s, breath_before) in enumerate(offsets):
                    use_breath = breath_before and mode != "natural"
                    if use_breath:
                        breath = synth_soft_breath(sr, duration_s=0.16, amplitude=0.045, seed=idx + 11)
                        final_samples.extend(breath)
                        final_samples.extend(array.array("f", [0.0] * int(sr * 0.03)))
                    final_samples.extend(warm_speech[start:end])
                    if pause_s > 0:
                        next_breath = (
                            mode != "natural"
                            and idx + 1 < len(offsets)
                            and offsets[idx + 1][3]
                        )
                        gap_s = max(0.05, pause_s - (0.19 if next_breath else 0.0))
                        final_samples.extend(array.array("f", [0.0] * int(sr * gap_s)))
                wav_bytes = encode_wav_bytes(final_samples, sr)
            self._arm_timer_locked()
        return wav_bytes, sr, spec.id

    def save_wav(
        self,
        text: str,
        output_path: str | Path,
        voice: str = "auto",
        speed: Optional[float] = None,
        style: str = "natural",
    ) -> Tuple[Path, int, str]:
        """Synthesize text and write WAV to output_path."""
        wav_bytes, sr, used_voice = self.synthesize(
            text, voice=voice, speed=speed, style=style
        )
        out = Path(output_path).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(wav_bytes)
        return out, sr, used_voice

    def speak(
        self,
        text: str,
        voice: str = "auto",
        speed: Optional[float] = None,
        style: str = "natural",
    ) -> Tuple[int, str]:
        """Synthesize text and play it aloud immediately."""
        wav_bytes, sr, used_voice = self.synthesize(
            text, voice=voice, speed=speed, style=style
        )
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tf.write(wav_bytes)
                tmp_path = Path(tf.name)
            play_wav_file(tmp_path)
        finally:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
        return sr, used_voice

    def status(self) -> Dict[str, Any]:
        with self._lock:
            loaded = self._loaded_voice_id
            last_style = self._last_style
        return {
            "loaded_voice": loaded,
            "last_style": last_style,
            "idle_seconds": self.idle_seconds,
            "num_threads": self.num_threads,
            "models_dir": str(self.models_dir),
            "audio_player": detect_audio_player(),
        }
