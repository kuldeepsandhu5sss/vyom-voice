"""Generate all 14 official vyom-voice showcase samples (dry + with music) into samples/.

Uses the exact SHOWCASE_SCRIPT and mix_voice_and_music settings from vyom_final_showcase.wav,
with pure Gurmukhi Punjabi for diljot-vyom / simrat-vyom and natural English for emma-vyom / jack-vyom.
"""

from __future__ import annotations

import array
import io
import wave
from pathlib import Path

from render_showcase import SHOWCASE_SCRIPT, mix_voice_and_music
from vyom_voice.engine import VoiceEngine, encode_wav_bytes
from vyom_voice.expressive import rms_dbfs

OFFICIAL_SCRIPTS = {
    "hi": SHOWCASE_SCRIPT,
    "pa": (
        "ਜ਼ਿਆਦਾਤਰ ਲੋਕ ਸੁਪਨੇ ਵੇਖਦੇ ਰਹਿ ਜਾਂਦੇ ਨੇ, ਕਿਉਂਕਿ ਉਹ ਹਰ ਕੰਮ ਦੇ ਪਰਫੈਕਟ ਹੋਣ ਦਾ ਇੰਤਜ਼ਾਰ ਕਰਦੇ ਨੇ। "
        "ਸੱਚ ਤਾਂ ਇਹ ਹੈ ਕਿ ਪਰਫੈਕਟ ਕੁਝ ਵੀ ਨਹੀਂ ਹੁੰਦਾ, ਸਿਰਫ਼ ਸ਼ੁਰੂਆਤ ਹੁੰਦੀ ਹੈ। "
        "ਅੱਜ ਤੁਹਾਡੇ ਕੋਲ ਜੋ ਸਮਾਂ ਹੈ, ਜੋ ਛੋਟਾ ਜਿਹਾ ਲੈਪਟਾਪ ਹੈ, ਜੋ ਅਧੂਰਾ ਆਈਡੀਆ ਹੈ, ਉਹੀ ਤੁਹਾਡਾ ਸਭ ਤੋਂ ਵੱਡਾ ਹਥਿਆਰ ਹੈ। "
        "ਰੋਜ਼ ਬੱਸ ਇੱਕ ਘੰਟਾ ਖ਼ੁਦ 'ਤੇ ਲਾਓ। "
        "ਛੇ ਮਹੀਨੇ ਬਾਅਦ ਤੁਹਾਨੂੰ ਖ਼ੁਦ ਆਪਣੀ ਰਫ਼ਤਾਰ 'ਤੇ ਯਕੀਨ ਨਹੀਂ ਹੋਵੇਗਾ। "
        "ਸੋ, ਸੋਚਣਾ ਬੰਦ ਕਰੋ ਅਤੇ ਅੱਜ ਹੀ ਪਹਿਲਾ ਕਦਮ ਚੁੱਕੋ। "
        "ਵਿਯੋਮ ਵੌਇਸ ਦੇ ਨਾਲ, ਇਹ ਤੁਹਾਡਾ ਨਵਾਂ ਸਫ਼ਰ ਹੈ।"
    ),
    "en": (
        "Most people keep dreaming, because they wait for everything to be perfect. "
        "The truth is, nothing is ever perfect, there is only starting. "
        "The time you have today, the small laptop in front of you, the unfinished idea, that is your biggest weapon. "
        "Just give yourself one hour every single day, and six months from now you will not believe your own speed. "
        "So stop overthinking, and take the first step today. "
        "With Vyom Voice, this is your new journey."
    ),
}

SAMPLE_VOICES = [
    ("deep-vyom", "hi"),
    ("deepanshi-vyom", "hi"),
    ("veer-vyom", "hi"),
    ("diljot-vyom", "pa"),
    ("simrat-vyom", "pa"),
    ("emma-vyom", "en"),
    ("jack-vyom", "en"),
]


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    samples_dir = root / "samples"
    samples_dir.mkdir(parents=True, exist_ok=True)

    # Remove obsolete renamed sample files if present
    for old_wav in samples_dir.glob("aria-vyom_*.wav"):
        old_wav.unlink()
    for old_wav in samples_dir.glob("arjun-vyom_*.wav"):
        old_wav.unlink()

    engine = VoiceEngine(idle_seconds=0, num_threads=1)
    total_bytes = 0

    for voice_id, lang in SAMPLE_VOICES:
        text = OFFICIAL_SCRIPTS[lang]
        voice_wav, sr, used = engine.synthesize(text, voice=voice_id)

        dry_path = samples_dir / f"{voice_id}_dry.wav"
        dry_path.write_bytes(voice_wav)

        with wave.open(io.BytesIO(voice_wav), "rb") as wf:
            pcm = array.array("h")
            pcm.frombytes(wf.readframes(wf.getnframes()))
        voice_floats = array.array("f", (x / 32767.0 for x in pcm))

        # Exact mix settings from vyom_final_showcase.wav
        mixed, _ = mix_voice_and_music(
            voice_floats,
            sr,
            intro_s=1.2,
            outro_s=2.6,
            music_idle_gain=0.36,
            music_duck_gain=0.12,
        )
        music_path = samples_dir / f"{voice_id}_music.wav"
        music_bytes = encode_wav_bytes(mixed, sr)
        music_path.write_bytes(music_bytes)

        total_bytes += len(voice_wav) + len(music_bytes)
        print(
            f"[ok] {used:<15s} ({lang}) | dry={len(voice_wav)//1024:4d} KB "
            f"({len(voice_floats)/sr:5.2f}s, {rms_dbfs(voice_floats):.1f} dBFS) | "
            f"music={len(music_bytes)//1024:4d} KB ({len(mixed)/sr:5.2f}s, {rms_dbfs(mixed):.1f} dBFS)"
        )

    engine.unload()
    print(f"TOTAL samples/ size: {total_bytes / (1024 * 1024):.2f} MB (14 WAV files)")


if __name__ == "__main__":
    main()
