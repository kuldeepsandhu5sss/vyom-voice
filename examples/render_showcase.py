"""Generate a fresh Hindi showcase voiceover and mix it with original royalty-free
cinematic ambient background music + automatic voice ducking (100% Python stdlib).

Usage:
    python examples/render_showcase.py
"""

from __future__ import annotations

import array
import io
import math
import wave
from pathlib import Path

from vyom_voice.engine import VoiceEngine, encode_wav_bytes
from vyom_voice.expressive import rms_dbfs

SHOWCASE_SCRIPT = (
    "ज़्यादातर लोग सपने देखते रह जाते हैं, क्योंकि वो हर काम परफेक्ट होने का इंतज़ार करते हैं। "
    "सच ये है, कि परफेक्ट कुछ भी नहीं होता, सिर्फ शुरुआत होती है। "
    "आज तुम्हारे पास जो समय है, जो छोटा सा लैपटॉप है, जो अधूरा आईडिया है, वही तुम्हारा सबसे बड़ा हथियार है। "
    "रोज़ बस एक घंटा ख़ुद पर लगाओ, छह महीने बाद तुम्हें ख़ुद अपनी रफ़्तार पर यक़ीन नहीं होगा। "
    "तो सोचना बंद करो, और आज ही पहला कदम उठाओ। "
    "व्योम वॉइस के साथ, ये तुम्हारा नया सफ़र है।"
)

# Warm motivational chord progression: Am -> F -> C -> G (MIDI note numbers)
CHORDS = [
    (45, [57, 60, 64, 67]),  # Am7 (bass A2, pad A3 C4 E4 G4)
    (41, [53, 57, 60, 64]),  # Fmaj7 (bass F2, pad F3 A3 C4 E4)
    (36, [48, 55, 60, 64]),  # Cmaj (bass C2, pad C3 G3 C4 E4)
    (43, [55, 59, 62, 67]),  # G (bass G2, pad G3 B3 D4 G4)
]


def _midi_hz(note: float) -> float:
    return 440.0 * (2.0 ** ((note - 69.0) / 12.0))


def compose_cinematic_bed(total_samples: int, sample_rate: int) -> array.array:
    """Compose a warm, original, royalty-free cinematic ambient pad + soft felt-piano bed."""
    music = array.array("f", [0.0] * total_samples)
    chord_dur_s = 4.2
    chord_len = int(chord_dur_s * sample_rate)
    cross_len = int(0.85 * sample_rate)
    note_step = chord_len // 4  # Soft arpeggio pulse (4 gentle notes per bar)

    two_pi = 2.0 * math.pi
    inv_sr = 1.0 / sample_rate

    # Pre-render chords with smooth overlap so chord changes feel seamless & emotional.
    num_chords = (total_samples // max(1, chord_len - cross_len)) + 2
    for c_idx in range(num_chords):
        start = c_idx * (chord_len - cross_len)
        if start >= total_samples:
            break
        end = min(total_samples, start + chord_len)
        seg_len = end - start
        bass_midi, pad_midis = CHORDS[c_idx % len(CHORDS)]
        bass_hz = _midi_hz(bass_midi)
        pad_hz = [_midi_hz(m) for m in pad_midis]

        # Build swell-in/swell-out chord pad + soft heartbeat sub + felt piano arpeggio
        for j in range(seg_len):
            t_local = j * inv_sr
            # Smooth raised-cosine crossfade envelope
            if j < cross_len:
                env = 0.5 * (1.0 - math.cos(math.pi * j / cross_len))
            elif j > chord_len - cross_len:
                rem = chord_len - j
                env = 0.5 * (1.0 - math.cos(math.pi * rem / cross_len))
            else:
                env = 1.0

            # Gentle breathing pad (detuned dual-sine + soft warm 2nd harmonic)
            lfo = 0.88 + 0.12 * math.sin(two_pi * 0.22 * t_local)
            pad = 0.0
            for k, hz in enumerate(pad_hz):
                det = 0.30 if k % 2 == 0 else -0.30
                w = two_pi * hz * t_local
                w_det = two_pi * (hz + det) * t_local
                pad += 0.5 * math.sin(w) + 0.35 * math.sin(w_det) + 0.10 * math.sin(2.0 * w)
            pad *= (0.14 / len(pad_hz)) * lfo

            # Deep warm bass foundation
            bass = (0.11 * math.sin(two_pi * bass_hz * t_local) + 0.03 * math.sin(two_pi * 2.0 * bass_hz * t_local))

            # Subtle cinematic sub pulse right at the start of each chord
            sub_pulse = 0.0
            if t_local < 0.8:
                sub_env = math.exp(-t_local * 5.2) * (1.0 - math.exp(-t_local * 80.0))
                sub_freq = 52.0 + 18.0 * math.exp(-t_local * 14.0)
                sub_pulse = 0.13 * sub_env * math.sin(two_pi * sub_freq * t_local)

            # Soft felt-piano / pluck arpeggio (delicate, warm, zero harshness)
            arp = 0.0
            step_idx = j // note_step
            if step_idx < 4:
                nt = (j - step_idx * note_step) * inv_sr
                nhz = pad_hz[step_idx % len(pad_hz)] * 2.0  # One octave higher, airy bell tone
                n_env = math.exp(-nt * 2.4) * (1.0 - math.exp(-nt * 95.0))
                arp = 0.048 * n_env * (
                    math.sin(two_pi * nhz * nt) + 0.16 * math.sin(two_pi * 2.0 * nhz * nt) * math.exp(-nt * 5.0)
                )

            music[start + j] += (pad + bass + sub_pulse + arp) * env

    # Simple warm one-pole low-pass (~2.8 kHz) so music sits smoothly behind vocals
    alpha = math.exp(-two_pi * 2800.0 * inv_sr)
    prev = 0.0
    for i in range(total_samples):
        val = (1.0 - alpha) * music[i] + alpha * prev
        prev = val
        music[i] = val

    # Fade in (1.1s) and smooth cinematic fade out (2.8s)
    fi = min(total_samples // 3, int(1.1 * sample_rate))
    fo = min(total_samples // 2, int(2.8 * sample_rate))
    for i in range(fi):
        music[i] *= 0.5 * (1.0 - math.cos(math.pi * i / fi))
    for i in range(fo):
        music[total_samples - 1 - i] *= 0.5 * (1.0 - math.cos(math.pi * i / fo))

    # Normalize bed nicely to peak 0.85 before ducking
    peak = max((abs(v) for v in music), default=0.0)
    if peak > 1e-6:
        scale = 0.85 / peak
        for i in range(total_samples):
            music[i] *= scale
    return music


def mix_voice_and_music(
    voice_samples: array.array,
    sample_rate: int,
    intro_s: float = 1.2,
    outro_s: float = 2.6,
    music_idle_gain: float = 0.36,
    music_duck_gain: float = 0.12,
    ceiling: float = 0.98,
) -> tuple[array.array, array.array]:
    """Mix voice over cinematic bed using smooth sidechain-style auto-ducking."""
    intro_n = int(intro_s * sample_rate)
    outro_n = int(outro_s * sample_rate)
    total_n = intro_n + len(voice_samples) + outro_n

    bed = compose_cinematic_bed(total_n, sample_rate)
    mixed = array.array("f", [0.0] * total_n)

    # Smooth voice activity follower for natural ducking (no abrupt pumping)
    atk = math.exp(-1.0 / max(1.0, sample_rate * 0.08))
    rel = math.exp(-1.0 / max(1.0, sample_rate * 0.45))
    env = 0.0

    for i in range(total_n):
        v = voice_samples[i - intro_n] if intro_n <= i < intro_n + len(voice_samples) else 0.0
        av = abs(v)
        coeff = atk if av > env else rel
        env = coeff * env + (1.0 - coeff) * av

        # Smoothly duck music whenever voice is active
        duck_amount = min(1.0, env / 0.045)
        m_gain = music_idle_gain * (1.0 - duck_amount) + music_duck_gain * duck_amount
        s = v + bed[i] * m_gain

        # Transparent top-only soft knee to prevent harsh clipping
        knee = ceiling * 0.84
        span = ceiling - knee
        as_ = abs(s)
        if as_ > knee and span > 1e-6:
            shaped = knee + span * math.tanh((as_ - knee) / span)
            s = shaped if s >= 0.0 else -shaped
        mixed[i] = max(-ceiling, min(ceiling, s))

    return mixed, bed


def main() -> None:
    out_dir = Path(__file__).resolve().parent.parent
    engine = VoiceEngine(idle_seconds=0, num_threads=1)
    voice_wav, sr, used_voice = engine.synthesize(SHOWCASE_SCRIPT, voice="auto")
    engine.unload()

    with wave.open(io.BytesIO(voice_wav), "rb") as wf:
        pcm = array.array("h")
        pcm.frombytes(wf.readframes(wf.getnframes()))
    voice_floats = array.array("f", (x / 32767.0 for x in pcm))

    mixed, bed = mix_voice_and_music(voice_floats, sr)

    dry_path = out_dir / "vyom_showcase_voice_only.wav"
    music_path = out_dir / "vyom_showcase_music_only.wav"
    final_path = out_dir / "vyom_final_showcase.wav"

    dry_path.write_bytes(voice_wav)
    music_path.write_bytes(encode_wav_bytes(bed, sr))
    final_path.write_bytes(encode_wav_bytes(mixed, sr))

    print(f"VOICE: {used_voice} ({sr} Hz)")
    print(f"DRY:   {dry_path.name} | {len(voice_floats)/sr:.2f}s | RMS={rms_dbfs(voice_floats):.1f} dBFS | peak={max(abs(x) for x in voice_floats):.2f}")
    print(f"MUSIC: {music_path.name} | {len(bed)/sr:.2f}s | RMS={rms_dbfs(bed):.1f} dBFS | peak={max(abs(x) for x in bed):.2f}")
    print(f"FINAL: {final_path.name} | {len(mixed)/sr:.2f}s | RMS={rms_dbfs(mixed):.1f} dBFS | peak={max(abs(x) for x in mixed):.2f}")


if __name__ == "__main__":
    main()
