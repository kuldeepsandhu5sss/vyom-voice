"""Lightweight stdlib-only expressive prosody, silence trimming, and broadcast loudness engine.

Fixes the three biggest reasons raw Piper TTS sounds robotic:
1. Awkward "atak-atak" pauses -> trims Piper's hidden leading/trailing dead air
   and replaces it with tight, natural human-paced gaps.
2. Thin ("patli") tone -> adds fuller chest/body low-shelf warmth, cuts boxy
   low-mids, and boosts crisp vocal presence.
3. Quiet / flat volume -> applies gentle envelope compression + RMS loudness
   leveling (Reels/YouTube voiceover target ~-15 dBFS RMS) with a clean limiter.

NOTE: Zero extra dependencies, pure stdlib `array('f')`, minimal RAM.
"""

from __future__ import annotations

import array
from collections import deque
import math
import random
import re
from dataclasses import dataclass
from typing import List, Literal, Sequence

StyleName = Literal[
    "auto",
    "neutral",
    "natural",
    "warm",
    "conversational",
    "dramatic",
    "motivational",
    "bollywood_dramatic",
    "bold_reel",
    "sad",
]
DIRECTOR_STYLES = ("motivational", "bollywood_dramatic", "bold_reel", "sad")
VALID_STYLES = (
    "auto",
    "neutral",
    "natural",
    "warm",
    "conversational",
    "dramatic",
    "motivational",
    "bollywood_dramatic",
    "bold_reel",
    "sad",
)

# Zero-bloat local Auto-Director presets (Piper VITS + studio DSP approximations).
# NOTE: Piper VITS cannot consume free-text prompts like Indic Parler-TTS; these
# presets map detected/requested mood to verified tremor-free VITS + EQ recipes.
DIRECTOR_PROFILES: dict[str, dict[str, object]] = {
    "motivational": {
        "speed": 1.12,
        "noise_scale": 0.30,
        "noise_scale_w": 0.24,
        "min_pause_ms": 75.0,
        "max_pause_ms": 75.0,
        "short_ratio": 0.48,
        "hpf_hz": 72.0,
        "low_shelf": (145.0, 2.2),
        "mid_warm": (240.0, 1.0, 1.1),
        "mud_cut": (430.0, -0.8, 1.3),
        "presence": (3100.0, 1.4, 1.2),
        "degrain": (4600.0, -0.9, 1.8),
        "target_rms_db": -11.4,
        "ceiling": 0.96,
    },
    "bollywood_dramatic": {
        "speed": 1.02,
        "noise_scale": 0.36,
        "noise_scale_w": 0.28,
        "min_pause_ms": 110.0,
        "max_pause_ms": 145.0,
        "short_ratio": 0.68,
        "hpf_hz": 55.0,
        "low_shelf": (110.0, 4.2),
        "mid_warm": (205.0, 2.2, 1.0),
        "mud_cut": (390.0, -1.2, 1.3),
        "presence": (2850.0, 1.2, 1.1),
        "degrain": (4400.0, -1.2, 1.7),
        "target_rms_db": -11.6,
        "ceiling": 0.96,
    },
    "bold_reel": {
        "speed": 1.22,
        "noise_scale": 0.28,
        "noise_scale_w": 0.20,
        "min_pause_ms": 55.0,
        "max_pause_ms": 55.0,
        "short_ratio": 0.38,
        "hpf_hz": 82.0,
        "low_shelf": (155.0, 1.8),
        "mid_warm": (260.0, 0.7, 1.2),
        "mud_cut": (440.0, -0.9, 1.4),
        "presence": (2700.0, 2.0, 1.2),
        "degrain": (4200.0, -0.8, 1.8),
        "air_shelf": (5800.0, 1.2),
        "target_rms_db": -10.8,
        "ceiling": 0.96,
    },
    "sad": {
        "speed": 1.01,
        "noise_scale": 0.32,
        "noise_scale_w": 0.26,
        "min_pause_ms": 110.0,
        "max_pause_ms": 165.0,
        "short_ratio": 0.72,
        "hpf_hz": 60.0,
        "low_shelf": (125.0, 3.0),
        "mid_warm": (220.0, 1.4, 1.0),
        "mud_cut": (410.0, -0.9, 1.2),
        "presence": (2600.0, 0.4, 1.1),
        "degrain": (3800.0, -1.4, 1.6),
        "air_shelf": (5600.0, -0.8),
        "target_rms_db": -13.2,
        "ceiling": 0.94,
    },
}

_SAD_KEYWORDS = (
    "अकेला", "अकेलापन", "ख़ामोशी", "खामोशी", "टूटने", "टूट गया", "रोने", "आँसू", "आंसू",
    "दर्द", "तन्हा", "अलविदा", "खो दिया", "थक गया", "माफ़",
    "ਇਕੱਲਾ", "ਇਕੱਲਾਪਣ", "ਟੁੱਟਣ", "ਰੋਣ", "ਦਰਦ", "ਹੰਝੂ", "ਚੁੱਪ", "ਥੱਕ",
    "akela", "akelapan", "dard", "khamoshi", "toot", "tanha", "rona",
    "lonely", "alone", "heartbreak", "pain", "tears", "crying", "missing you", "empty", "tired of",
)
_BOLLYWOOD_KEYWORDS = (
    "इतिहास", "तूफ़ान", "तूफान", "तक़दीर", "तकदीर", "किस्मत", "कसम", "जंग", "आग",
    "अंजाम", "ख़तरा", "खतरा", "ललकार", "शहंशाह", "कहानी शुरू",
    "ਤੂਫ਼ਾਨ", "ਤਕਦੀਰ", "ਕਿਸਮਤ", "ਜੰਗ", "ਅੱਗ", "ਇਤਿਹਾਸ",
    "toofan", "takdeer", "taqdeer", "kismat", "qismat", "itihas", "jung",
    "destiny", "storm", "legend", "empire", "unstoppable", "blood", "battle", "rise from",
)
_MOTIVATIONAL_KEYWORDS = (
    "सपने", "मेहनत", "ताक़त", "ताकत", "मंज़िल", "मंजिल", "शुरुआत", "पहला कदम", "हिम्मत",
    "हथियार", "जीत", "यक़ीन", "यकीन", "मज़बूत", "मजबूत", "कामयाबी", "सफ़र", "सफर", "कोशिश",
    "ਮਿਹਨਤ", "ਤਾਕਤ", "ਮੰਜ਼ਿਲ", "ਸ਼ੁਰੂਆਤ", "ਹਿੰਮਤ", "ਜਿੱਤ", "ਮਜ਼ਬੂਤ", "ਸਫ਼ਰ", "ਕਾਮਯਾਬੀ",
    "mehnat", "sapne", "himmat", "manzil", "shuruat", "kamyabi", "taqat", "safar", "jeet",
    "never give up", "discipline", "consistency", "believe in", "your dream", "first step",
    "keep going", "success", "work hard", "focus on", "grow stronger",
)
_BOLD_REEL_KEYWORDS = (
    "सेव कर", "शेयर कर", "फॉलो कर", "सच्चाई बताऊँ", "सच्चाई बताऊं", "ध्यान से सुनो",
    "रुक जाओ", "सच ये है", "एक सच", "ये गलती",
    "ਸੇਵ ਕਰ", "ਸ਼ੇਅਰ ਕਰ", "ਸੱਚ ਇਹ", "ਧਿਆਨ ਨਾਲ ਸੁਣ", "ਰੁਕੋ",
    "save kar", "share kar", "follow kar", "sach ye hai", "suno", "ruko",
    "save this", "stop scrolling", "hard truth", "listen closely", "watch this", "secret:", "fact:",
)
_TECHNICAL_KEYWORDS = (
    "build", "commit", "git", "test", "tests", "passed", "failed", "error", "warning",
    "deploy", "merged", "branch", "pull request", "file saved", "server", "api", "json",
    "फ़ाइल", "टेस्ट", "कोड", "सर्वर", "बिल्ड", "एरर",
)


def detect_style(text: str) -> StyleName:
    """Tiny zero-dependency script Auto-Director (<1 KB RAM).

    Classifies Hindi (Devanagari), Punjabi (Gurmukhi), Hinglish, or English text into
    one of the supported delivery styles. Technical/coding alerts and neutral text
    safely fall back to 'natural'.
    """
    raw = (text or "").strip()
    if not raw:
        return "natural"
    low = raw.lower()

    # Keep coding-agent summaries crisp & distraction-free.
    tech_hits = sum(1 for kw in _TECHNICAL_KEYWORDS if kw in low)
    scores: dict[str, int] = {
        "sad": sum(2 for kw in _SAD_KEYWORDS if kw in low),
        "bollywood_dramatic": sum(2 for kw in _BOLLYWOOD_KEYWORDS if kw in low),
        "motivational": sum(2 for kw in _MOTIVATIONAL_KEYWORDS if kw in low),
        "bold_reel": sum(2 for kw in _BOLD_REEL_KEYWORDS if kw in low),
    }

    if tech_hits >= 1 and max(scores.values()) <= 2:
        return "natural"

    # Subtle punctuation cues (only nudge when content already signals mood/hook).
    if "…" in raw or "..." in raw:
        if scores["sad"] > 0:
            scores["sad"] += 1
        elif scores["bollywood_dramatic"] > 0:
            scores["bollywood_dramatic"] += 1
    if "!" in raw and len(raw) <= 140:
        if scores["bold_reel"] > 0:
            scores["bold_reel"] += 1
        elif scores["motivational"] > 0:
            scores["motivational"] += 1

    best_style, best_score = max(scores.items(), key=lambda kv: kv[1])
    if best_score < 2:
        return "natural"
    return best_style  # type: ignore[return-value]


def resolve_style(text: str, style: str | None = "natural") -> StyleName:
    """Normalize explicit style or auto-select via detect_style() when style='auto'."""
    norm = normalize_style(style)
    if norm == "auto":
        return detect_style(text)
    return norm


def vits_expressiveness(style: StyleName) -> tuple[float, float]:
    """Return (noise_scale, noise_scale_w) for Piper VITS prosody & vocal stability.

    Lower noise_scale removes latent vocal tremor/shimmer ("kanpan");
    lower noise_scale_w prevents stretched vowels and loose syllable gaps.
    """
    if style in DIRECTOR_PROFILES:
        prof = DIRECTOR_PROFILES[style]
        return (float(prof["noise_scale"]), float(prof["noise_scale_w"]))  # type: ignore[arg-type]
    if style in ("natural", "auto"):
        return (0.25, 0.22)
    if style == "conversational":
        return (0.33, 0.25)
    if style == "dramatic":
        return (0.45, 0.30)
    if style == "warm":
        return (0.33, 0.25)
    return (0.667, 0.80)


DEFAULT_STYLE_SPEED: dict[str, float] = {
    "auto": 1.18,
    "natural": 1.18,
    "conversational": 1.15,
    "warm": 1.10,
    "dramatic": 1.12,
    "neutral": 1.00,
    "motivational": 1.12,
    "bollywood_dramatic": 1.02,
    "bold_reel": 1.22,
    "sad": 1.01,
}

# Split on sentence boundaries; keep mid-sentence clauses flowing naturally.
_SENTENCE_SPLIT_RE = re.compile(r"([।.?!\n]+)")
_CLAUSE_SPLIT_RE = re.compile(r"([।.?!…—\n]+)")
_QUOTE_CLEAN_RE = re.compile(r"[\"'“”‘’]+")
_SPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class Beat:
    """One spoken phrase with tight prosody hints derived from punctuation & role."""

    text: str
    speed_mult: float
    gain_db: float
    pause_after_s: float
    breath_before: bool
    role: str


def normalize_style(style: str | None) -> StyleName:
    raw = (style or "neutral").strip().lower()
    if raw not in VALID_STYLES:
        raise ValueError(
            f"Unknown style {style!r}. Valid styles: {', '.join(VALID_STYLES)}"
        )
    return raw  # type: ignore[return-value]


def _clean_clause_text(text: str) -> str:
    cleaned = _QUOTE_CLEAN_RE.sub("", text)
    cleaned = cleaned.replace("—", ", ").replace("…", ", ")
    cleaned = _SPACE_RE.sub(" ", cleaned).strip(" ,;:-")
    return cleaned


def plan_beats(text: str, base_speed: float = 1.0, style: StyleName = "dramatic") -> List[Beat]:
    """Split text into flowing spoken units with tight, human-like pauses."""
    raw = (text or "").strip()
    if not raw:
        return []

    if style == "warm":
        # Keep sentences intact so flow is seamless with minimal crisp pauses.
        parts = _SENTENCE_SPLIT_RE.split(raw)
        beats: List[Beat] = []
        i = 0
        while i < len(parts):
            chunk = _clean_clause_text(parts[i])
            delim = parts[i + 1] if i + 1 < len(parts) else ""
            i += 2
            if not chunk:
                continue
            pause = 0.24 if ("?" in delim or "!" in delim) else 0.18
            punct = "?" if "?" in delim else "!" if "!" in delim else "।" if "।" in delim else "." if "." in delim else ""
            beats.append(
                Beat(
                    text=chunk + punct,
                    speed_mult=1.0,
                    gain_db=0.0,
                    pause_after_s=pause,
                    breath_before=False,
                    role="warm",
                )
            )
        if beats:
            beats[-1] = Beat(
                text=beats[-1].text,
                speed_mult=1.0,
                gain_db=0.0,
                pause_after_s=0.0,
                breath_before=False,
                role="warm",
            )
        return beats

    if style in ("conversational", "natural"):
        # Friend-to-friend explaining cadence: relaxed flow, intimate hook,
        # grounded key insight, warm smiling close — minimal pauses, no announcer hype.
        parts = _SENTENCE_SPLIT_RE.split(raw)
        raw_items: List[tuple[str, str]] = []
        i = 0
        while i < len(parts):
            chunk = _clean_clause_text(parts[i])
            delim = parts[i + 1] if i + 1 < len(parts) else ""
            i += 2
            if chunk:
                raw_items.append((chunk, delim))

        beats = []
        total = len(raw_items)
        for idx, (chunk, delim) in enumerate(raw_items):
            is_first = idx == 0
            is_last = idx == total - 1
            word_count = len(chunk.split())

            if "?" in delim:
                role = "hook_friend"
                speed_mult = 0.96
                gain_db = -0.6  # Slight lean-in softness, like talking to a friend
                pause = 0.28
                spoken = f"{chunk}?"
            elif "!" in delim:
                role = "realization"
                speed_mult = 1.02
                gain_db = 0.8
                pause = 0.22
                spoken = f"{chunk}!"
            elif is_last and word_count <= 12:
                role = "warm_close"
                speed_mult = 0.94
                gain_db = 0.2
                pause = 0.0
                spoken = chunk + ("।" if "।" in delim else "." if "." in delim else "")
            elif is_first:
                role = "opening_friend"
                speed_mult = 0.97
                gain_db = -0.2
                pause = 0.20
                spoken = chunk + ("।" if "।" in delim else "." if "." in delim else "")
            elif idx == total // 2:
                role = "key_insight"
                speed_mult = 0.99
                gain_db = 0.9
                pause = 0.22
                spoken = chunk + ("।" if "।" in delim else "." if "." in delim else "")
            elif word_count <= 9:
                role = "point"
                speed_mult = 0.98
                gain_db = 0.4
                pause = 0.20
                spoken = chunk + ("।" if "।" in delim else "." if "." in delim else "")
            else:
                role = "explain"
                speed_mult = 1.01
                gain_db = 0.0
                pause = 0.17
                spoken = chunk + ("।" if "।" in delim else "." if "." in delim else "")

            # At most one super-subtle breath right before the central turn/insight.
            breath_before = not is_first and idx == max(2, total // 2) and word_count >= 6
            beats.append(
                Beat(
                    text=spoken,
                    speed_mult=speed_mult,
                    gain_db=gain_db,
                    pause_after_s=0.0 if is_last else pause,
                    breath_before=breath_before,
                    role=role,
                )
            )
        return beats

    # Dramatic / Reels flow: keep sentences continuous, avoid choppy mid-line stops.
    parts = _SENTENCE_SPLIT_RE.split(raw)
    raw_items: List[tuple[str, str]] = []
    i = 0
    while i < len(parts):
        chunk = _clean_clause_text(parts[i])
        delim = parts[i + 1] if i + 1 < len(parts) else ""
        i += 2
        if chunk:
            raw_items.append((chunk, delim))

    beats = []
    total = len(raw_items)
    for idx, (chunk, delim) in enumerate(raw_items):
        is_first = idx == 0
        is_last = idx == total - 1
        word_count = len(chunk.split())

        if "?" in delim:
            role = "hook_question"
            speed_mult = 0.96
            gain_db = 0.9
            pause = 0.34
            spoken = f"{chunk}?"
        elif "!" in delim:
            role = "emphasis"
            speed_mult = 1.04
            gain_db = 1.4
            pause = 0.24
            spoken = f"{chunk}!"
        elif "…" in delim or "—" in delim:
            role = "suspense"
            speed_mult = 1.01
            gain_db = 0.0
            pause = 0.14  # Tight continuation — never awkward stop!
            spoken = f"{chunk},"
        elif is_last and word_count <= 12:
            role = "closing"
            speed_mult = 0.94
            gain_db = 0.8
            pause = 0.0
            spoken = chunk + ("।" if "।" in delim else "." if "." in delim else "")
        elif is_first:
            role = "opening"
            speed_mult = 0.98
            gain_db = 0.6
            pause = 0.20
            spoken = chunk + ("।" if "।" in delim else "." if "." in delim else "")
        elif word_count <= 8:
            role = "punch"
            speed_mult = 0.99
            gain_db = 1.0
            pause = 0.22
            spoken = chunk + ("।" if "।" in delim else "." if "." in delim else "")
        else:
            role = "narrative"
            speed_mult = 1.03
            gain_db = 0.2
            pause = 0.18
            spoken = chunk + ("।" if "।" in delim else "." if "." in delim else "")

        # Very restrained breath cue: tucked right before major scene shifts only.
        prev_pause = beats[-1].pause_after_s if beats else 0.0
        breath_before = (
            not is_first
            and prev_pause >= 0.22
            and word_count >= 7
            and role in ("narrative", "closing")
        )
        beats.append(
            Beat(
                text=spoken,
                speed_mult=speed_mult,
                gain_db=gain_db,
                pause_after_s=0.0 if is_last else pause,
                breath_before=breath_before,
                role=role,
            )
        )

    return beats


def trim_silence(
    samples: Sequence[float],
    sample_rate: int,
    threshold: float = 0.012,
    keep_lead_ms: float = 20.0,
    keep_tail_ms: float = 35.0,
) -> array.array:
    """Strip Piper's hidden leading/trailing dead air so clauses flow without stutter."""
    n = len(samples)
    if n == 0:
        return array.array("f")
    first = 0
    while first < n and abs(samples[first]) < threshold:
        first += 1
    if first >= n:
        return array.array("f")
    last = n - 1
    while last > first and abs(samples[last]) < threshold:
        last -= 1

    lead = int(sample_rate * keep_lead_ms / 1000.0)
    tail = int(sample_rate * keep_tail_ms / 1000.0)
    start = max(0, first - lead)
    end = min(n, last + 1 + tail)
    return array.array("f", (float(samples[i]) for i in range(start, end)))


def compact_pauses(
    samples: Sequence[float],
    sample_rate: int,
    silence_threshold: float = 0.010,
    min_pause_ms: float = 75.0,
    short_ratio: float = 0.55,
    max_pause_ms: float = 190.0,
    fade_ms: float = 8.0,
) -> array.array:
    """Shorten dead-air gaps between words and sentences without touching speech.

    - Leaves consonant closures (< 75 ms) completely untouched.
    - Compacts short word/comma pauses (75-300 ms) to `short_ratio` (min 45 ms).
    - Caps longer sentence pauses at `max_pause_ms` with smooth cosine crossfade.
    """
    n = len(samples)
    if n == 0:
        return array.array("f")
    src = samples if isinstance(samples, array.array) and samples.typecode == "f" else array.array("f", (float(s) for s in samples))

    min_pause = int(sample_rate * min_pause_ms / 1000.0)
    min_keep = int(sample_rate * 45.0 / 1000.0)
    max_keep = int(sample_rate * max_pause_ms / 1000.0)
    fade_n = max(1, int(sample_rate * fade_ms / 1000.0))

    # Measure RMS in 5 ms hops to reliably distinguish true dead air from soft fricatives.
    hop = max(1, int(sample_rate * 0.005))
    num_frames = (n + hop - 1) // hop
    is_silent = [False] * num_frames
    thresh_sq = silence_threshold * silence_threshold
    for f in range(num_frames):
        s0 = f * hop
        s1 = min(n, s0 + hop)
        acc = 0.0
        for i in range(s0, s1):
            v = src[i]
            acc += v * v
        is_silent[f] = (acc / (s1 - s0)) < thresh_sq

    out = array.array("f")
    f = 0
    while f < num_frames:
        if not is_silent[f]:
            s0 = f * hop
            f_end = f + 1
            while f_end < num_frames and not is_silent[f_end]:
                f_end += 1
            s1 = min(n, f_end * hop)
            out.extend(src[s0:s1])
            f = f_end
            continue

        s0 = f * hop
        f_end = f + 1
        while f_end < num_frames and is_silent[f_end]:
            f_end += 1
        s1 = min(n, f_end * hop)
        gap_len = s1 - s0
        f = f_end

        # Only compact internal pauses (keep closures untouched)
        if gap_len < min_pause:
            out.extend(src[s0:s1])
            continue

        target_len = min(max_keep, max(min_keep, int(gap_len * short_ratio)))
        if target_len >= gap_len:
            out.extend(src[s0:s1])
            continue

        # Keep half of target from start of gap + half from end of gap with smooth crossfade.
        half_a = target_len // 2
        half_b = target_len - half_a
        out.extend(src[s0 : s0 + half_a])
        fade_len = min(fade_n, half_a, half_b)
        tail_start = s1 - half_b
        # Apply gentle crossfade over the splice region.
        out_len = len(out)
        for k in range(fade_len):
            w = 0.5 * (1.0 - math.cos(math.pi * (k + 1) / (fade_len + 1)))
            out[out_len - fade_len + k] = (
                out[out_len - fade_len + k] * (1.0 - w) + src[tail_start + k] * w
            )
        out.extend(src[tail_start + fade_len : s1])

    return out


def apply_fade(
    samples: Sequence[float], sample_rate: int, fade_ms: float = 10.0
) -> array.array:
    """Apply smooth cosine fade-in/fade-out using compact float32 array."""
    out = samples if isinstance(samples, array.array) and samples.typecode == "f" else array.array("f", (float(s) for s in samples))
    n = len(out)
    fade_len = min(n // 2, int(sample_rate * fade_ms / 1000.0))
    if fade_len <= 1:
        return out
    for i in range(fade_len):
        w = 0.5 * (1.0 - math.cos(math.pi * i / fade_len))
        out[i] *= w
        out[n - 1 - i] *= w
    return out


def synth_soft_breath(
    sample_rate: int,
    duration_s: float = 0.16,
    amplitude: float = 0.045,
    seed: int = 7,
) -> array.array:
    """Generate a quick, subtle warm inhale breath tucked inside a tight pause."""
    n = max(1, int(sample_rate * duration_s))
    rng = random.Random(seed)

    lp1_prev = 0.0
    lp2_prev = 0.0
    hp_prev_x = 0.0
    hp_prev_y = 0.0
    alpha_lp = math.exp(-2.0 * math.pi * 1650.0 / sample_rate)
    alpha_hp = math.exp(-2.0 * math.pi * 420.0 / sample_rate)

    out = array.array("f")
    peak = 0.0
    for i in range(n):
        white = rng.uniform(-1.0, 1.0)
        hp = alpha_hp * (hp_prev_y + white - hp_prev_x)
        hp_prev_x = white
        hp_prev_y = hp
        lp1 = (1.0 - alpha_lp) * hp + alpha_lp * lp1_prev
        lp1_prev = lp1
        lp2 = (1.0 - alpha_lp) * lp1 + alpha_lp * lp2_prev
        lp2_prev = lp2

        t = i / max(1, n - 1)
        if t < 0.35:
            env = math.sin(0.5 * math.pi * (t / 0.35)) ** 1.3
        else:
            env = math.cos(0.5 * math.pi * ((t - 0.35) / 0.65)) ** 2.1

        val = lp2 * env
        out.append(val)
        av = abs(val)
        if av > peak:
            peak = av

    if peak > 1e-6:
        scale = amplitude / peak
        for i in range(n):
            out[i] *= scale
    return out


class _Biquad:
    """Minimal Direct Form I biquad filter (pure stdlib math)."""

    def __init__(self, b0: float, b1: float, b2: float, a0: float, a1: float, a2: float) -> None:
        self.b0 = b0 / a0
        self.b1 = b1 / a0
        self.b2 = b2 / a0
        self.a1 = a1 / a0
        self.a2 = a2 / a0
        self.x1 = 0.0
        self.x2 = 0.0
        self.y1 = 0.0
        self.y2 = 0.0

    def process(self, x: float) -> float:
        y = self.b0 * x + self.b1 * self.x1 + self.b2 * self.x2 - self.a1 * self.y1 - self.a2 * self.y2
        self.x2 = self.x1
        self.x1 = x
        self.y2 = self.y1
        self.y1 = y
        return y


def _peaking_eq(freq: float, sample_rate: int, q: float, gain_db: float) -> _Biquad:
    a = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * freq / sample_rate
    alpha = math.sin(w0) / (2.0 * q)
    cos_w0 = math.cos(w0)
    return _Biquad(
        1.0 + alpha * a,
        -2.0 * cos_w0,
        1.0 - alpha * a,
        1.0 + alpha / a,
        -2.0 * cos_w0,
        1.0 - alpha / a,
    )


def _highpass(freq: float, sample_rate: int, q: float = 0.707) -> _Biquad:
    w0 = 2.0 * math.pi * freq / sample_rate
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q)
    return _Biquad(
        (1.0 + cos_w0) * 0.5,
        -(1.0 + cos_w0),
        (1.0 + cos_w0) * 0.5,
        1.0 + alpha,
        -2.0 * cos_w0,
        1.0 - alpha,
    )


def _low_shelf(freq: float, sample_rate: int, gain_db: float, slope: float = 0.9) -> _Biquad:
    a = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * freq / sample_rate
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / 2.0 * math.sqrt((a + 1.0 / a) * (1.0 / slope - 1.0) + 2.0)
    two_sqrt_a_alpha = 2.0 * math.sqrt(a) * alpha
    return _Biquad(
        a * ((a + 1.0) - (a - 1.0) * cos_w0 + two_sqrt_a_alpha),
        2.0 * a * ((a - 1.0) - (a + 1.0) * cos_w0),
        a * ((a + 1.0) - (a - 1.0) * cos_w0 - two_sqrt_a_alpha),
        (a + 1.0) + (a - 1.0) * cos_w0 + two_sqrt_a_alpha,
        -2.0 * ((a - 1.0) + (a + 1.0) * cos_w0),
        (a + 1.0) + (a - 1.0) * cos_w0 - two_sqrt_a_alpha,
    )


def _high_shelf(freq: float, sample_rate: int, gain_db: float, slope: float = 1.0) -> _Biquad:
    a = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * freq / sample_rate
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / 2.0 * math.sqrt((a + 1.0 / a) * (1.0 / slope - 1.0) + 2.0)
    two_sqrt_a_alpha = 2.0 * math.sqrt(a) * alpha
    return _Biquad(
        a * ((a + 1.0) + (a - 1.0) * cos_w0 + two_sqrt_a_alpha),
        -2.0 * a * ((a - 1.0) + (a + 1.0) * cos_w0),
        a * ((a + 1.0) + (a - 1.0) * cos_w0 - two_sqrt_a_alpha),
        (a + 1.0) - (a - 1.0) * cos_w0 + two_sqrt_a_alpha,
        2.0 * ((a - 1.0) - (a + 1.0) * cos_w0),
        (a + 1.0) - (a - 1.0) * cos_w0 - two_sqrt_a_alpha,
    )


def _apply_studio_room(
    samples: array.array, sample_rate: int, wet: float = 0.045
) -> array.array:
    """Add very subtle close-mic studio ambience so speech stays crisp and upfront."""
    n = len(samples)
    if n == 0 or wet <= 0.0:
        return samples
    d1 = max(1, int(sample_rate * 0.017))
    d2 = max(1, int(sample_rate * 0.031))
    lp_alpha = math.exp(-2.0 * math.pi * 2400.0 / sample_rate)
    lp_prev = 0.0
    dry = 1.0 - wet * 0.25

    out = array.array("f", [0.0] * n)
    for i in range(n):
        refl = 0.0
        if i >= d1:
            refl += samples[i - d1] * 0.62
        if i >= d2:
            refl += samples[i - d2] * 0.34
        lp = (1.0 - lp_alpha) * refl + lp_alpha * lp_prev
        lp_prev = lp
        out[i] = samples[i] * dry + lp * wet
    return out


def rms_dbfs(samples: Sequence[float]) -> float:
    """Compute RMS loudness in dBFS."""
    n = len(samples)
    if n == 0:
        return -96.0
    acc = sum(float(s) * float(s) for s in samples)
    rms = math.sqrt(acc / n)
    if rms < 1e-6:
        return -96.0
    return round(20.0 * math.log10(rms), 2)


def _compress_and_level(
    samples: array.array,
    sample_rate: int,
    target_rms_db: float = -15.0,
    ceiling: float = 0.95,
    use_compression: bool = True,
) -> array.array:
    """Level speech to target RMS; optionally keep full natural dynamics without squashing."""
    n = len(samples)
    if n == 0:
        return samples

    sq_sum = 0.0
    active_n = 0
    for s in samples:
        if abs(s) > 0.015:
            sq_sum += s * s
            active_n += 1
    if active_n == 0:
        return samples

    active_rms = math.sqrt(sq_sum / active_n)
    desired_rms = 10.0 ** (target_rms_db / 20.0)
    makeup = max(0.25, min(10.0, desired_rms / max(1e-6, active_rms)))

    if not use_compression:
        # Linear gain preserves micro-dynamics; soft knee only catches rare top spikes
        # above 0.85 so voices get cleanly louder without pumping or kanpan.
        out = array.array("f", [0.0] * n)
        knee = ceiling * 0.76
        span = ceiling - knee
        for i, s in enumerate(samples):
            v = s * makeup
            av = abs(v)
            if av > knee and span > 1e-6:
                shaped = knee + span * math.tanh((av - knee) / span)
                v = shaped if v >= 0.0 else -shaped
            out[i] = v
        peak = max((abs(v) for v in out), default=0.0)
        if peak > ceiling:
            scale = ceiling / peak
            for i in range(n):
                out[i] *= scale
        return out

    # Smooth follower compressor + transparent tanh peak ceiling.
    attack = math.exp(-1.0 / max(1.0, sample_rate * 0.008))
    release = math.exp(-1.0 / max(1.0, sample_rate * 0.085))
    env = 0.0
    thresh = 0.48
    ratio = 2.6
    out = array.array("f", [0.0] * n)
    for i in range(n):
        x = samples[i] * makeup
        ax = abs(x)
        coeff = attack if ax > env else release
        env = coeff * env + (1.0 - coeff) * ax
        if env > thresh:
            gain = (thresh + (env - thresh) / ratio) / env
        else:
            gain = 1.0
        y = x * gain
        if abs(y) > ceiling * 0.85:
            y = ceiling * math.tanh(y / ceiling)
        if y > ceiling:
            y = ceiling
        elif y < -ceiling:
            y = -ceiling
        out[i] = y
    peak = max((abs(v) for v in out), default=0.0)
    if peak > 1e-6:
        norm = ceiling / peak
        for i in range(n):
            out[i] *= norm
    return out


def apply_punjabi_chain(
    samples: Sequence[float], sample_rate: int, speaker: str = "female"
) -> array.array:
    """Zero-distortion mastering chain for Punjabi (diljot-vyom / simrat-vyom).

    'female' (simrat-vyom) keeps its approved settings untouched.
    'male' (diljot-vyom) gets deeper bass, chest weight, grit smoothing, and
    a smooth lookahead-style peak limiter so it is fuller, louder, and crack-free.
    """
    n = len(samples)
    if n == 0:
        return array.array("f")

    if speaker == "male":
        hp = _highpass(50.0, sample_rate)
        bass = _low_shelf(135.0, sample_rate, gain_db=6.5)               # Deep heavy male bass
        chest = _peaking_eq(220.0, sample_rate, q=0.85, gain_db=3.2)     # Thick chest body (not "patli")
        throat = _peaking_eq(340.0, sample_rate, q=1.0, gain_db=1.5)     # Relaxed lower-throat fullness
        nasal_cut = _peaking_eq(1250.0, sample_rate, q=1.3, gain_db=-1.8)
        harsh_cut = _peaking_eq(2800.0, sample_rate, q=1.1, gain_db=-1.2)
        grain = _peaking_eq(4200.0, sample_rate, q=1.5, gain_db=-2.0)    # Remove Vocos grit/crackle
        top_soft = _high_shelf(5600.0, sample_rate, gain_db=-1.6)
        processed = array.array("f", [0.0] * n)
        for i, s in enumerate(samples):
            x = hp.process(float(s))
            x = bass.process(x)
            x = chest.process(x)
            x = throat.process(x)
            x = nasal_cut.process(x)
            x = harsh_cut.process(x)
            x = grain.process(x)
            processed[i] = top_soft.process(x)

        # Smooth active RMS lift + true lookahead-smoothed gain envelope (zero crackle!)
        sq_sum = 0.0
        active_n = 0
        for s in processed:
            if abs(s) > 0.008:
                sq_sum += s * s
                active_n += 1
        if active_n == 0:
            return processed
        active_rms = math.sqrt(sq_sum / active_n)
        desired_rms = 10.0 ** (-12.5 / 20.0)
        makeup = min(8.0, desired_rms / max(1e-6, active_rms))

        ceiling = 0.93
        scaled = array.array("f", (s * makeup for s in processed))
        # Short 4 ms moving-window peak envelope -> smooth gain curve (no 0-ms clicks!)
        lookahead = max(1, int(sample_rate * 0.004))
        rel = math.exp(-1.0 / max(1.0, sample_rate * 0.16))
        atk = math.exp(-1.0 / max(1.0, sample_rate * 0.003))
        env = 0.0
        out = array.array("f", [0.0] * n)
        # Pre-compute forward peak in small chunks for fast O(n) execution
        from collections import deque
        dq: deque[int] = deque()
        for i in range(min(lookahead, n)):
            val = abs(scaled[i])
            while dq and abs(scaled[dq[-1]]) <= val:
                dq.pop()
            dq.append(i)
        for i in range(n):
            j = i + lookahead
            if j < n:
                val = abs(scaled[j])
                while dq and abs(scaled[dq[-1]]) <= val:
                    dq.pop()
                dq.append(j)
            while dq and dq[0] < i:
                dq.popleft()
            target_env = abs(scaled[dq[0]]) if dq else abs(scaled[i])
            coeff = atk if target_env > env else rel
            env = coeff * env + (1.0 - coeff) * target_env
            g = (ceiling / env) if env > ceiling else 1.0
            y = scaled[i] * g
            if y > ceiling:
                y = ceiling
            elif y < -ceiling:
                y = -ceiling
            out[i] = y
        return out

    # Approved female (simrat-vyom) settings — untouched!
    hp = _highpass(55.0, sample_rate)
    bass = _low_shelf(150.0, sample_rate, gain_db=4.8)
    throat = _peaking_eq(260.0, sample_rate, q=0.9, gain_db=2.0)
    nasal_cut = _peaking_eq(1250.0, sample_rate, q=1.4, gain_db=-1.5)
    grain = _peaking_eq(3900.0, sample_rate, q=1.6, gain_db=-1.4)
    top_soft = _high_shelf(5500.0, sample_rate, gain_db=-1.2)
    processed = array.array("f", [0.0] * n)
    for i, s in enumerate(samples):
        x = hp.process(float(s))
        x = bass.process(x)
        x = throat.process(x)
        x = nasal_cut.process(x)
        x = grain.process(x)
        processed[i] = top_soft.process(x)

    sq_sum = 0.0
    active_n = 0
    for s in processed:
        if abs(s) > 0.008:
            sq_sum += s * s
            active_n += 1
    if active_n == 0:
        return processed
    active_rms = math.sqrt(sq_sum / active_n)
    desired_rms = 10.0 ** (-14.0 / 20.0)
    makeup = min(6.0, desired_rms / max(1e-6, active_rms))

    ceiling = 0.90
    rel = math.exp(-1.0 / max(1.0, sample_rate * 0.14))
    env = 0.0
    for i in range(n):
        x = processed[i] * makeup
        ax = abs(x)
        env = max(ax, env * rel + ax * (1.0 - rel)) if ax > env else env * rel + ax * (1.0 - rel)
        g = (ceiling / env) if env > ceiling else 1.0
        y = x * g
        if y > ceiling:
            y = ceiling
        elif y < -ceiling:
            y = -ceiling
        processed[i] = y
    return processed


def apply_warmth_chain(
    samples: Sequence[float],
    sample_rate: int,
    style: StyleName = "dramatic",
) -> array.array:
    """Broadcast voiceover chain:
    - Sub-rumble cut (70 Hz)
    - Low-shelf chest thickness (155 Hz) + body warmth (250 Hz) -> fixes "patli" voice!
    - Boxy mud dip (480 Hz)
    - Crisp vocal clarity presence (2.7 kHz) + air (5.2 kHz)
    - Minimal close-mic room ambience (dramatic only)
    - Active RMS loudness leveling + soft limiter -> loud, full, clear, zero clipping!
    """
    n = len(samples)
    if n == 0:
        return array.array("f")

    if style == "natural":
        # Winning clean zero-tremor preset:
        # 85 Hz rumble cut + subtle chest warmth + mild mud dip + 4 kHz vocoder de-grain.
        # Uncompressed linear gain to -15.5 dBFS active RMS (ceiling 0.94):
        # louder & crisp while preserving clean natural dynamics with zero kanpan.
        hp = _highpass(85.0, sample_rate)
        low_body = _low_shelf(160.0, sample_rate, gain_db=1.0)
        mud = _peaking_eq(450.0, sample_rate, q=1.2, gain_db=-0.5)
        grain = _peaking_eq(4000.0, sample_rate, q=1.8, gain_db=-1.0)
        processed = array.array("f", [0.0] * n)
        for i, s in enumerate(samples):
            processed[i] = grain.process(mud.process(low_body.process(hp.process(float(s)))))
        return _compress_and_level(
            processed, sample_rate, target_rms_db=-11.5, ceiling=0.98, use_compression=False
        )

    if style == "dramatic":
        shelf_db = 4.0
        body_db = 2.2
        mud_cut_db = -1.4
        presence_db = 2.2
        air_db = 1.8
        room_wet = 0.04
        target_rms_db = -12.0
    elif style == "conversational":
        # Close-mic natural human voice: warm & full without booming, crisp without harshness.
        shelf_db = 2.2
        body_db = 1.2
        mud_cut_db = -1.0
        presence_db = 1.0
        air_db = 0.6
        room_wet = 0.015
        target_rms_db = -15.5
    else:
        shelf_db = 2.4
        body_db = 1.2
        mud_cut_db = -0.8
        presence_db = 1.2
        air_db = 0.8
        room_wet = 0.0
        target_rms_db = -16.0

    hp = _highpass(70.0, sample_rate)
    low_body = _low_shelf(155.0, sample_rate, gain_db=shelf_db)
    warm_body = _peaking_eq(250.0, sample_rate, q=0.95, gain_db=body_db)
    mud = _peaking_eq(480.0, sample_rate, q=1.35, gain_db=mud_cut_db)
    presence = _peaking_eq(2700.0, sample_rate, q=1.1, gain_db=presence_db)
    air = _high_shelf(5200.0, sample_rate, gain_db=air_db)

    processed = array.array("f", [0.0] * n)
    for i, s in enumerate(samples):
        x = hp.process(float(s))
        x = low_body.process(x)
        x = warm_body.process(x)
        x = mud.process(x)
        x = presence.process(x)
        processed[i] = air.process(x)

    if room_wet > 0.0:
        processed = _apply_studio_room(processed, sample_rate, wet=room_wet)

    return _compress_and_level(processed, sample_rate, target_rms_db=target_rms_db, ceiling=0.95)


def lookahead_limit(
    samples: Sequence[float],
    sample_rate: int,
    ceiling: float = 0.96,
    look_ms: float = 4.0,
    rel_ms: float = 115.0,
) -> array.array:
    """O(n) monotonic-deque lookahead peak limiter (zero tanh distortion, zero clipping)."""
    n = len(samples)
    if n == 0:
        return array.array("f")
    src = (
        samples
        if isinstance(samples, array.array) and samples.typecode == "f"
        else array.array("f", (float(s) for s in samples))
    )
    look = max(1, int(sample_rate * look_ms / 1000.0))
    rel = math.exp(-1.0 / max(1.0, sample_rate * rel_ms / 1000.0))
    dq: deque[tuple[int, float]] = deque()
    out = array.array("f", [0.0] * n)

    def push(idx: int) -> None:
        v = abs(src[idx])
        while dq and dq[-1][1] <= v:
            dq.pop()
        dq.append((idx, v))

    for j in range(min(look, n)):
        push(j)
    env = 1.0
    for i in range(n):
        hi = i + look
        if hi < n:
            push(hi)
        while dq and dq[0][0] < i:
            dq.popleft()
        pk = dq[0][1] if dq else 0.0
        target = (ceiling / pk) if pk > ceiling else 1.0
        env = target if target < env else (rel * env + (1.0 - rel) * target)
        y = src[i] * env
        out[i] = ceiling if y > ceiling else (-ceiling if y < -ceiling else y)
    return out


def apply_director_chain(
    samples: Sequence[float],
    sample_rate: int,
    style: StyleName,
    bass_extra_db: float = 0.0,
) -> array.array:
    """Apply a verified studio DSP preset from DIRECTOR_PROFILES (pure stdlib)."""
    n = len(samples)
    if n == 0:
        return array.array("f")
    cfg = DIRECTOR_PROFILES[style]
    hp = _highpass(float(cfg["hpf_hz"]), sample_rate)  # type: ignore[arg-type]
    ls_f, ls_db = cfg["low_shelf"]  # type: ignore[misc]
    ls = _low_shelf(float(ls_f), sample_rate, gain_db=float(ls_db) + bass_extra_db)
    mw_f, mw_db, mw_q = cfg["mid_warm"]  # type: ignore[misc]
    mw = _peaking_eq(float(mw_f), sample_rate, q=float(mw_q), gain_db=float(mw_db) + bass_extra_db * 0.35)
    mc_f, mc_db, mc_q = cfg["mud_cut"]  # type: ignore[misc]
    mc = _peaking_eq(float(mc_f), sample_rate, q=float(mc_q), gain_db=float(mc_db))
    pr_f, pr_db, pr_q = cfg["presence"]  # type: ignore[misc]
    pr = _peaking_eq(float(pr_f), sample_rate, q=float(pr_q), gain_db=float(pr_db))
    dg_f, dg_db, dg_q = cfg["degrain"]  # type: ignore[misc]
    dg = _peaking_eq(float(dg_f), sample_rate, q=float(dg_q), gain_db=float(dg_db))
    air = None
    if "air_shelf" in cfg:
        af, adb = cfg["air_shelf"]  # type: ignore[misc]
        air = _high_shelf(float(af), sample_rate, gain_db=float(adb))

    processed = array.array("f", [0.0] * n)
    for i, s in enumerate(samples):
        x = dg.process(pr.process(mc.process(mw.process(ls.process(hp.process(float(s)))))))
        processed[i] = air.process(x) if air is not None else x

    sq_sum = 0.0
    active_n = 0
    for s in processed:
        if abs(s) > 0.015:
            sq_sum += s * s
            active_n += 1
    if active_n == 0:
        return processed
    active_rms = math.sqrt(sq_sum / active_n)
    desired_rms = 10.0 ** (float(cfg["target_rms_db"]) / 20.0)  # type: ignore[arg-type]
    makeup = min(10.0, desired_rms / max(1e-6, active_rms))
    for i in range(n):
        processed[i] *= makeup
    return lookahead_limit(processed, sample_rate, ceiling=float(cfg["ceiling"]))  # type: ignore[arg-type]


def gain_scale(db: float) -> float:
    return 10.0 ** (db / 20.0)


def float_to_pcm16_bytes(samples: Sequence[float]) -> bytes:
    pcm = array.array("h")
    for s in samples:
        if s > 1.0:
            s = 1.0
        elif s < -1.0:
            s = -1.0
        pcm.append(int(s * 32767.0))
    return pcm.tobytes()
