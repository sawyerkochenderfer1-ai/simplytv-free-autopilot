"""Recorded voice lines with viseme-accurate lip-sync.

An NPC line is TWO pieces of data, and the mouth is driven by both:

1. THE RECORDING - a small wav in assets/voice/. At load time its amplitude
   envelope is measured (20 ms RMS windows, peak-normalised), so the jaw
   opens and shuts on the actual recorded rhythm, not an approximation.
   Silence in the recording closes the mouth, full stop.

2. THE TEXT - converted to a chain of VISEMES: the mouth SHAPES that
   distinguishable speech is made of. English spelling is mapped through
   digraph-aware rules ("oo" rounds, "ay" flattens, "p/b/m" close the
   lips, "f/v" narrow them...) and the chain is stretched to exactly the
   recording's duration, weighted so vowels hold longer than consonants.

Each frame the utterance reports (open, width): the viseme's shape scaled
by the envelope at that instant. `mouth_open` alone cannot pronounce
anything - it is the width channel that separates "ee" from "oo" - so the
face rig gets both. Lines with no recording fall back to the silent
syllable babble in entities.py, so nothing breaks as the bank grows.

Lip-sync fidelity note: the envelope gates the shape (amp <= 0.045 closes
the mouth), and the shape itself is smoothed at 26/s - fast enough to
track syllables, slow enough not to alias on 20 ms envelope steps.
"""

import random
import wave

import numpy as np

import pygame

from .. import config
from .mathutil import smooth_to

# ------------------------------------------------------------------ visemes
# viseme -> (mouth_open, mouth_width). Open is jaw drop; width is the
# corner stretch (>1 spreads, <1 rounds/purses).
VIS_PARAMS = {
    "SIL": (0.00, 1.00),   # silence / rest
    "P":   (0.03, 1.00),   # p b m - lips pressed shut
    "T":   (0.18, 0.96),   # t d n s z l c k g h ... - narrow slit
    "F":   (0.12, 1.04),   # f v - lower lip under the teeth
    "E":   (0.38, 1.05),   # mid vowel (eh, er, uh)
    "I":   (0.32, 1.12),   # ee - spread wide and flat
    "A":   (0.80, 1.00),   # open jaw (ah, a in "cat")
    "O":   (0.58, 0.86),   # rounded (aw, or)
    "U":   (0.34, 0.78),   # oo / w - tight round
}

# Rough relative durations: vowels hold, consonants clip.
WEIGHTS = {"SIL": 0.9, "P": 1.0, "T": 1.0, "F": 1.0,
           "E": 1.7, "I": 1.7, "A": 1.8, "O": 1.7, "U": 1.6}

# Digraphs take priority over single letters (checked longest-first).
DIGRAPHS = {
    "th": "T", "sh": "T", "ch": "T", "ck": "T",
    "wh": "U",
    "ee": "I", "ea": "I", "oo": "U",
    "ou": "A", "ow": "A", "ay": "E", "ai": "E",
    "ar": "A", "or": "O", "er": "E", "ur": "E", "ir": "E",
    "aw": "O", "au": "O", "gh": "SIL",
}

SINGLE = {
    "a": "A", "e": "E", "i": "I", "o": "O", "u": "U",
    "p": "P", "b": "P", "m": "P",
    "t": "T", "d": "T", "n": "T", "s": "T", "z": "T",
    "c": "T", "k": "T", "g": "T", "l": "T", "j": "T",
    "x": "T", "q": "T", "h": "T", "r": "E",
    "f": "F", "v": "F",
    "w": "U", "y": "I",
}

# Which recorded lines exist. Text (normalised) -> wav stem in assets/voice.
# Keys are in normalise() form: lowercased, single spaces, no end stop.
STEMS = {
    "oh! hello there": "cit_hello_1",
    "hi! nice sandbox, isn't it": "cit_hello_2",
    "i was just wandering around": "cit_idle",
    "ow! hey, watch it": "cit_pain",
    "get away from me": "cit_fear",
    "help! i'm getting out of here": "cit_flee",
    "watch it, buddy": "cit_angry",
    "come here": "jerk_taunt_1",
    "you want to go": "jerk_taunt_2",
    "get out of my way": "jerk_taunt_3",
}

ENV_WINDOW = 0.020           # seconds per envelope sample
GATE = 0.045                 # below this amplitude the mouth is shut


def normalise(text):
    """Key form of a line: lowercased, collapsed spaces, no end stop."""
    return " ".join(text.lower().split()).rstrip(".!?,;:")


def visemes_for(text):
    """Text -> list of viseme keys. Digraph-aware, pauses included."""
    out = []
    s = text.lower()
    i = 0
    while i < len(s):
        ch = s[i]
        if ch.isspace():
            i += 1
            if not out or out[-1] != "SIL":
                out.append("SIL")
            continue
        if not ch.isalnum():
            # punctuation is a breath / beat
            out.append("SIL")
            i += 1
            continue
        two = s[i:i + 2]
        if two in DIGRAPHS:
            v = DIGRAPHS[two]
            i += 2
        else:
            v = SINGLE.get(ch)
            i += 1
        if v is None:            # digits and oddities: neutral schwa
            v = "E"
        if v != "SIL" or not out or out[-1] != "SIL":
            out.append(v)
    # never start or end on a dead beat
    while out and out[0] == "SIL":
        out.pop(0)
    while out and out[-1] == "SIL":
        out.pop()
    return out or ["SIL"]


class Line:
    """One recorded line: its sound, its envelope and its viseme timeline."""

    def __init__(self, path, text):
        self.text = text
        with wave.open(str(path), "rb") as w:
            sr = w.getframerate()
            ch = w.getnchannels()
            sw = w.getsampwidth()
            raw = w.readframes(w.getnframes())
            n = w.getnframes()
        self.duration = max(0.05, n / float(sr))

        if sw == 2:
            a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        elif sw == 1:
            a = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32)
                 - 128.0) / 128.0
        else:
            raise ValueError(f"unsupported sample width {sw}")
        if ch == 2:
            a = a.reshape(-1, 2).mean(axis=1)

        win = max(1, int(sr * ENV_WINDOW))
        m = (len(a) // win) * win
        if m == 0:
            self.env = np.zeros(1, dtype=np.float32)
        else:
            rms = np.sqrt((a[:m].reshape(-1, win) ** 2).mean(axis=1))
            peak = float(rms.max()) or 1.0
            self.env = np.minimum(1.5, rms / peak * 1.25).astype(np.float32)

        # stretch the viseme chain over the recording
        vis = visemes_for(text)
        ws = np.array([WEIGHTS[v] for v in vis], dtype=np.float64)
        self.vis = vis
        self.cum = np.cumsum(ws) / ws.sum() * self.duration

    def _amp(self, t):
        idx = int(t / ENV_WINDOW)
        idx = max(0, min(idx, len(self.env) - 1))
        return float(self.env[idx])

    def shape_at(self, t):
        """(mouth_open, mouth_width) at time t, gated by the envelope."""
        amp = self._amp(t)
        if amp <= GATE:
            return 0.0, 1.0
        i = int(np.searchsorted(self.cum, t, side="right"))
        i = max(0, min(i, len(self.vis) - 1))
        o, w = VIS_PARAMS[self.vis[i]]
        o *= 0.35 + 0.65 * min(1.0, amp * 1.15)
        return o, w

    def dur_tail(self):
        """Playback length plus a beat of closed-mouth settle."""
        return self.duration + 0.12


class Utterance:
    """An in-flight line on one NPC. advance() returns True when done."""

    def __init__(self, line):
        self.line = line
        self.t = 0.0
        self.o = 0.0
        self.w = 1.0

    def advance(self, dt):
        self.t += dt
        o, w = self.line.shape_at(self.t)
        self.o = smooth_to(self.o, o, 40.0, dt)
        self.w = smooth_to(self.w, w, 14.0, dt)
        return self.t >= self.line.dur_tail()

    @property
    def open(self):
        return self.o

    @property
    def width(self):
        return self.w


class Bank:
    """Lazily loads recordings; get(text) -> (Sound, Line) or None."""

    def __init__(self):
        self._cache = {}
        self.ok = True

    def get(self, text):
        if not self.ok:
            return None
        stem = STEMS.get(normalise(text))
        if stem is None:
            return None
        if stem in self._cache:
            return self._cache[stem]
        try:
            path = config.ASSETS / "voice" / f"{stem}.wav"
            if not path.exists():
                return None
            snd = pygame.mixer.Sound(str(path))
            line = Line(path, text)
            entry = (snd, line)
            self._cache[stem] = entry
            return entry
        except Exception:
            self.ok = False
            return None

    def random_recorded(self, texts):
        """A random text from `texts` that has a recording, else None."""
        picks = [t for t in texts if normalise(t) in STEMS]
        return random.choice(picks) if picks else None
