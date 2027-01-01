"""Procedural footstep audio with distance falloff.

No sound files are shipped with the game - the same rule the rest of the
project follows - so the footsteps are synthesised from scratch with numpy at
load time and handed to the mixer as pygame Sound objects.

WHAT A FOOTSTEP ACTUALLY IS
---------------------------
A single step is three overlapping events, not one noise burst:

    thump   a low, fast-decaying body resonance (~90-130 Hz) - the mass of
            the person arriving on the floor
    body    a mid band of filtered noise (~300-1400 Hz) - the slap of the
            sole spreading across the concrete
    scuff   a brief, quiet high band - skin sliding the last centimetre

These characters are BAREFOOT. Per the concept they have no clothes and no
shoes, so there is deliberately very little high-frequency click: a bare sole
on concrete is a dull slap, not the sharp tick of a hard shoe. The scuff layer
is kept low and short for exactly that reason.

Noise is shaped in the frequency domain (rfft -> multiply by a response curve
-> irfft) rather than with a time-domain filter, which keeps the whole bank
vectorised and avoids pulling in scipy for a load-time task.

Several randomised variants of each step are generated and picked from at
random, with a small pitch offset per play, because a single sample repeating
every half-stride is the thing that makes game footsteps sound fake.

DISTANCE
--------
Human footsteps are attenuated by how far the NPC is from the player, using an
inverse-distance law windowed to reach exactly zero at MAX_DIST:

    gain = REF / (REF + d)  *  (1 - (d / MAX_DIST)^2)

The first term is the physical falloff; the second guarantees the sound fades
out smoothly instead of being cut off mid-step at the audible limit. Steps are
also panned across the stereo field by where the NPC is relative to the way
the player is facing, using a constant-power law so a source crossing in front
of you does not dip in loudness as it passes.

The player's own footsteps are not attenuated - they are at your feet - and
stay centred.

Everything degrades gracefully: if there is no audio device, no mixer, or the
mixer is running at an unexpected format, the game keeps running in silence.
"""

import math
import random

import numpy as np

# ------------------------------------------------------------------ tuning
try:                                   # tunable from config.py
    from .. import config as _cfg
    MAX_DIST = float(getattr(_cfg, "FOOTSTEP_MAX_DIST", 26.0))
    REF_DIST = float(getattr(_cfg, "FOOTSTEP_REF_DIST", 2.6))
except Exception:                      # pragma: no cover
    MAX_DIST = 26.0
    REF_DIST = 2.6
N_VARIANTS = 6           # distinct synthesised steps per kind
FOOT_CHANNELS = 8        # mixer channels reserved for footsteps

PLAYER_STRIDE = 0.86     # metres of travel per walking step
PLAYER_STRIDE_SPRINT = 1.15
WALK_REF = 4.6           # player.WALK_SPEED - stride is PLAYER_STRIDE here
SPRINT_REF = 7.6         # player.SPRINT_SPEED - stride is _SPRINT here


def m_clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)
# Guard against a frame hitch dumping several steps at once. This must stay
# BELOW the shortest real cadence or it silently throttles the sprint: at
# 7.6 m/s with a 1.15 m stride a step falls every 0.151 s, so a 0.17 s floor
# stretched the sprint stride to an incorrect 1.29 m.
MIN_STEP_INTERVAL = 0.085


def _shaped_noise(n, sr, lo, hi, rng):
    """White noise shaped into a band, done in the frequency domain."""
    w = rng.standard_normal(n)
    spec = np.fft.rfft(w)
    f = np.fft.rfftfreq(n, 1.0 / sr)
    f = np.maximum(f, 1.0)
    # 2-pole highpass at `lo` times 2-pole lowpass at `hi`
    hp = (f / lo) ** 2 / (1.0 + (f / lo) ** 2)
    lp = 1.0 / (1.0 + (f / hi) ** 4)
    out = np.fft.irfft(spec * hp * lp, n)
    peak = np.max(np.abs(out))
    return out / peak if peak > 1e-9 else out


def _env(n, sr, attack, decay, power=1.0):
    """Fast-attack, exponential-decay amplitude envelope."""
    t = np.arange(n) / sr
    a = np.clip(t / max(attack, 1e-5), 0.0, 1.0)
    d = np.exp(-t / max(decay, 1e-5))
    return (a * d) ** power


def _one_step(sr, rng, heavy=False):
    """Synthesise a single barefoot step on concrete."""
    dur = 0.20 if not heavy else 0.30
    n = int(sr * dur)
    t = np.arange(n) / sr

    # --- low body thump -------------------------------------------------
    f0 = rng.uniform(78.0, 145.0) * (0.82 if heavy else 1.0)
    # slight downward pitch glide as the mass settles
    phase = 2 * np.pi * (f0 * t - 0.5 * rng.uniform(14.0, 40.0) * t * t)
    thump_decay = rng.uniform(0.040, 0.075) * (1.5 if heavy else 1.0)
    thump = np.sin(phase) * _env(n, sr, rng.uniform(0.0010, 0.0026),
                                 thump_decay)

    # --- mid slap of the sole -------------------------------------------
    body = _shaped_noise(n, sr, rng.uniform(220.0, 430.0),
                         rng.uniform(900.0, 1900.0), rng)
    body *= _env(n, sr, 0.0012, rng.uniform(0.028, 0.075))

    # --- faint skin scuff (bare feet: quiet and brief) -------------------
    scuff = _shaped_noise(n, sr, rng.uniform(1800.0, 2800.0),
                          rng.uniform(6000.0, 9000.0), rng)
    scuff *= _env(n, sr, 0.0008, rng.uniform(0.008, 0.026))

    # Per-variant balance. Real steps differ mostly in how much is thump
    # versus slap - a flat-footed stamp against a light toe-first step - so
    # the layer weights are randomised, not just their contents.
    w_thump = rng.uniform(0.62, 1.00)
    w_body = rng.uniform(0.30, 0.68) * (1.22 if heavy else 1.0)
    w_scuff = rng.uniform(0.045, 0.150)

    mix = (w_thump * thump
           + w_body * body
           + w_scuff * scuff)

    # tail fade so the buffer never ends on a discontinuity (a click)
    fade = int(sr * 0.012)
    if fade < n:
        mix[-fade:] *= np.linspace(1.0, 0.0, fade)

    peak = np.max(np.abs(mix))
    if peak > 1e-9:
        mix /= peak
    return mix.astype(np.float32)


def _distinct_steps(sr, rng, count, heavy=False, limit=0.60, tries=40):
    """Generate `count` steps, rejecting any that sound like one already kept.

    Randomising the synthesis parameters usually produces distinct samples,
    but "usually" is not a guarantee: two draws can land on a similar
    fundamental and correlate strongly, and a pair of near-identical steps
    alternating is exactly what makes footsteps sound looped. So each
    candidate is correlated against the ones already accepted over its onset
    - where the ear judges a hit - and re-rolled if it is too close.
    """
    kept = []
    for _ in range(count):
        best = None
        best_score = 2.0
        for _ in range(tries):
            cand = _one_step(sr, rng, heavy)
            if not kept:
                best, best_score = cand, 0.0
                break
            n = min(2000, len(cand), min(len(k) for k in kept))
            score = max(abs(float(np.corrcoef(cand[:n], k[:n])[0, 1]))
                        for k in kept)
            if score < best_score:
                best, best_score = cand, score
            if score < limit:
                best, best_score = cand, score
                break
        kept.append(best)
    return kept


class FootstepBank:
    """Synthesised step samples, ready to play."""

    def __init__(self, seed=20260811):
        self.ready = False
        self.reason = ""
        self.steps = []
        self.lands = []
        self._chan = []
        self._next = 0

        try:
            import pygame
        except Exception as exc:            # pragma: no cover
            self.reason = f"pygame unavailable ({exc})"
            return

        init = pygame.mixer.get_init()
        if not init:
            self.reason = "mixer not initialised"
            return
        sr, _fmt, channels = init

        rng = np.random.default_rng(seed)
        try:
            for mono in _distinct_steps(sr, rng, N_VARIANTS):
                self.steps.append(self._make(pygame, mono, channels))
            for mono in _distinct_steps(sr, rng, 2, heavy=True):
                self.lands.append(self._make(pygame, mono, channels))
        except Exception as exc:            # pragma: no cover
            self.reason = f"could not build samples ({exc})"
            return

        # Reserve a block of channels so footsteps never fight anything else
        # for a slot. pygame.mixer.music is a separate stream and unaffected.
        try:
            total = max(pygame.mixer.get_num_channels(), FOOT_CHANNELS + 8)
            pygame.mixer.set_num_channels(total)
            self._chan = [pygame.mixer.Channel(i) for i in range(FOOT_CHANNELS)]
        except Exception as exc:            # pragma: no cover
            self.reason = f"could not reserve channels ({exc})"
            return

        self.ready = True

    @staticmethod
    def _make(pygame, mono, channels):
        """float32 mono -> pygame Sound at the mixer's channel count."""
        pcm = np.clip(mono, -1.0, 1.0)
        pcm = (pcm * 26000.0).astype(np.int16)
        if channels >= 2:
            pcm = np.repeat(pcm[:, None], channels, axis=1)
        return pygame.sndarray.make_sound(np.ascontiguousarray(pcm))

    # ------------------------------------------------------------------ #
    def play(self, kind, gain, pan=0.0):
        """Play a step. `gain` 0..1, `pan` -1 (left) .. +1 (right)."""
        if not self.ready or gain <= 0.006:
            return
        bank = self.lands if kind == "land" else self.steps
        snd = bank[random.randrange(len(bank))]

        # constant-power pan: a source crossing in front does not dip
        theta = (np.clip(pan, -1.0, 1.0) + 1.0) * (math.pi / 4.0)
        left = gain * math.cos(theta)
        right = gain * math.sin(theta)

        # round-robin the reserved channels so a new step never cuts off the
        # one before it mid-decay
        for _ in range(len(self._chan)):
            ch = self._chan[self._next]
            self._next = (self._next + 1) % len(self._chan)
            if not ch.get_busy():
                ch.play(snd)
                ch.set_volume(left, right)
                return
        # everything busy: reuse the oldest slot rather than dropping the step
        ch = self._chan[self._next]
        self._next = (self._next + 1) % len(self._chan)
        ch.play(snd)
        ch.set_volume(left, right)


def distance_gain(dist):
    """Inverse-distance falloff, windowed to hit exactly zero at MAX_DIST."""
    if dist >= MAX_DIST:
        return 0.0
    near = REF_DIST / (REF_DIST + max(0.0, dist))
    window = 1.0 - (dist / MAX_DIST) ** 2
    return float(near * window)


class FootstepAudio:
    """Turns player and NPC movement into positioned footstep sounds."""

    # seconds off the ground before touching down counts as a landing
    AIR_THRESHOLD = 0.12

    def __init__(self, volume=0.55, npc_volume=0.85):
        self.bank = FootstepBank()
        self.volume = volume
        self.npc_volume = npc_volume

        self._travel = 0.0
        self._since_step = 0.0
        self._air_time = 0.0

    @property
    def ready(self):
        return self.bank.ready

    @property
    def reason(self):
        return self.bank.reason

    # ------------------------------------------------------------------ #
    def update(self, dt, player, humans):
        if not self.bank.ready:
            return
        self._since_step += dt
        self._player_steps(dt, player)
        for h in humans:
            self._human_steps(h, player)

    # ------------------------------------------------------------------ #
    def _player_steps(self, dt, player):
        """Your own steps: paced by distance travelled, centred, unattenuated.

        Distance-based rather than time-based so the cadence automatically
        matches how fast you are actually moving, including while
        decelerating, and never drifts out of step with the ground.
        """
        speed = float(np.linalg.norm(player.vel[[0, 2]]))
        grounded = player.on_ground

        # The collision resolver clears on_ground for a frame or two when you
        # start walking - the horizontal move happens before the downward
        # probe re-establishes contact. Treating every such blip as a landing
        # fired four thuds for one jump, so airborne time has to exceed a
        # threshold before a landing counts. This is the same "coyote time"
        # idea used for forgiving jump input, applied to the audio.
        if grounded:
            was_airborne = self._air_time >= self.AIR_THRESHOLD
            self._air_time = 0.0
            if was_airborne:
                self.bank.play("land", self.volume * 0.9, 0.0)
                self._travel = 0.0
                self._since_step = 0.0
        else:
            self._air_time += dt

        if not grounded or speed < 0.6:
            # standing still slowly unwinds the accumulator so the next step
            # lands early rather than after a full stride
            self._travel *= max(0.0, 1.0 - 3.0 * dt)
            return

        # Stride grows with speed rather than switching at a threshold: a
        # hard cutover made the cadence jump discontinuously as you crossed
        # it, and measured the wrong stride while still accelerating.
        t = m_clamp((speed - WALK_REF) / max(1e-3, SPRINT_REF - WALK_REF),
                    0.0, 1.0)
        stride = PLAYER_STRIDE + (PLAYER_STRIDE_SPRINT - PLAYER_STRIDE) * t

        self._travel += speed * dt
        if self._travel >= stride and self._since_step >= MIN_STEP_INTERVAL:
            self._travel -= stride
            self._since_step = 0.0
            # a little level variation so consecutive steps are not identical
            g = self.volume * random.uniform(0.86, 1.0) * (1.0 + 0.18 * t)
            self.bank.play("step", min(1.0, g), random.uniform(-0.12, 0.12))

    # ------------------------------------------------------------------ #
    def _human_steps(self, human, player):
        """NPC steps, triggered by the animation's own gait phase.

        The walk cycle already advances with distance travelled, so consuming
        its foot-strike events means the sound lands exactly when the foot
        does - no separate timer to drift out of sync with the feet you can
        see.
        """
        foot = getattr(human, "step_event", None)
        if not foot:
            return
        human.step_event = None

        to = human.pos - player.pos
        dist = float(np.linalg.norm(to))
        gain = distance_gain(dist) * self.npc_volume
        if gain <= 0.006:
            return

        # pan by which side of the player's facing the NPC is on
        pan = 0.0
        if dist > 1e-3:
            right = player.right_flat
            pan = float(np.dot(to / dist, right))

        gain *= random.uniform(0.88, 1.0)
        self.bank.play("step", min(1.0, gain), pan)
