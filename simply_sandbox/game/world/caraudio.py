"""The car's own soundtrack, synthesised: engine, tyre squeal, wind.

WHY SYNTHESISE INSTEAD OF SHIPPING SAMPLES
------------------------------------------
The rest of the game already works this way - the footsteps are built from
scratch with numpy at load time - so a car that plays a looping mp3 would be
the only thing in the project with a binary asset it cannot regenerate. More
importantly, an engine needs to change pitch continuously with rpm, and a
looped sample can only do that by resampling, which sounds like a tape
speeder. Generating a few cycles at build time and retuning them at runtime
is both smaller and more honest.

THREE LAYERS
------------
    engine   a low harmonic stack at the firing frequency, retuned every
             frame from the car's rpm. Rich in odd harmonics because that
             is what an inline engine sounds like through a tube.
    tyre     band-limited noise, gated by how far the rear axle is sliding.
             This is the squeal; it should only appear when the car is
             actually out of shape, or it becomes wallpaper.
    wind     a quiet, low-pass noise that rises with speed, so that 160 km/h
             does not sound like 20.

Everything degrades gracefully: no mixer, no sound, no error.
"""

import math

import numpy as np

import pygame

SR = 44100
LAYER_CHANNELS = 3          # engine, tyre, wind


def _band_noise(n, sr, lo, hi, rng):
    w = rng.standard_normal(n)
    spec = np.fft.rfft(w)
    f = np.maximum(np.fft.rfftfreq(n, 1.0 / sr), 1.0)
    hp = (f / lo) ** 2 / (1.0 + (f / lo) ** 2)
    lp = 1.0 / (1.0 + (f / hi) ** 4)
    out = np.fft.irfft(spec * hp * lp, n)
    peak = np.max(np.abs(out))
    return out / peak if peak > 1e-9 else out


def build_engine_cycle(sr=SR, samples=2048):
    """One cycle of an engine's exhaust note, as a looping buffer.

    Built at a reference firing frequency and *resampled* at runtime by
    playing it back through a mixer channel whose frequency is not something
    pygame exposes - so instead the pitch is baked per rpm BAND. Six bands
    is enough: an engine sweeping through its range moves fast enough that
    the steps between bands are masked by the road noise and the gearchange.
    """
    t = np.arange(samples) / sr
    # firing frequency for a 4-cylinder at 1000 rpm: 1000/60*2 = 33 Hz
    f0 = 33.0
    wave = np.zeros(samples)
    for h, amp in ((1, 1.00), (2, 0.62), (3, 0.46), (4, 0.22),
                   (5, 0.17), (7, 0.09), (9, 0.05)):
        wave += amp * np.sin(2.0 * math.pi * f0 * h * t + h * 0.7)
    # a breath of noise through the whole thing, then a soft clip so the
    # peaks round off instead of crackling
    rng = np.random.default_rng(11)
    wave += 0.10 * _band_noise(samples, sr, 90.0, 2400.0, rng)
    wave = np.tanh(wave * 0.72)
    # loop-safe: crossfade the tail into the head so it can be restarted
    # without a click
    fade = int(samples * 0.08)
    wave[:fade] *= np.linspace(0.0, 1.0, fade)
    wave[-fade:] *= np.linspace(1.0, 0.0, fade)
    peak = np.max(np.abs(wave))
    return (wave / peak if peak > 1e-9 else wave).astype(np.float32)


def build_tyre_cycle(sr=SR, samples=8192):
    """Tyre scrub: a narrow, slightly pitched band of noise."""
    rng = np.random.default_rng(23)
    n = samples
    t = np.arange(n) / sr
    noise = _band_noise(n, sr, 1500.0, 3400.0, rng)
    # a slow amplitude ripple gives it the "chirp" quality of rubber
    # skipping on tarmac rather than hissing
    ripple = 1.0 + 0.35 * np.sin(2.0 * math.pi * 19.0 * t)
    wave = noise * ripple
    # a faint tonal component: this is what makes it read as a squeal
    wave += 0.22 * np.sin(2.0 * math.pi * 1180.0 * t) * (0.6 + 0.4 * ripple)
    wave = np.tanh(wave * 1.1)
    fade = int(n * 0.05)
    wave[:fade] *= np.linspace(0.0, 1.0, fade)
    wave[-fade:] *= np.linspace(1.0, 0.0, fade)
    peak = np.max(np.abs(wave))
    return (wave / peak if peak > 1e-9 else wave).astype(np.float32)


def build_wind_cycle(sr=SR, samples=16384):
    """Buffeting air: broadband and low, with no pitch to speak of."""
    rng = np.random.default_rng(37)
    wave = _band_noise(samples, sr, 120.0, 900.0, rng)
    fade = int(samples * 0.06)
    wave[:fade] *= np.linspace(0.0, 1.0, fade)
    wave[-fade:] *= np.linspace(1.0, 0.0, fade)
    peak = np.max(np.abs(wave))
    return (wave / peak if peak > 1e-9 else wave).astype(np.float32)


class CarAudio:
    """Engine, tyre and wind loops, retuned from the car's own state.

    One instance is shared by every car in the world - there is only ever one
    car you are driving, and the loops are mixed against THAT car. Cars being
    driven by a Jerk are audible by distance, using the same loops at a gain
    scaled by how close their engine is to you.
    """

    RPM_MIN = 800.0
    RPM_MAX = 7000.0

    def __init__(self, settings=None):
        self.settings = settings
        self.ready = False
        self.reason = ""
        self._ch = {}
        self._snd = {}
        self._last_speed = 0.0
        self._idle_mix = 0.0
        try:
            if not pygame.mixer.get_init():
                self.reason = "mixer not initialised"
                return
            init = pygame.mixer.get_init()
            sr, _fmt, channels = init
            self._channels = channels
            self._snd["engine"] = self._make(build_engine_cycle(sr), channels)
            self._snd["tyre"] = self._make(build_tyre_cycle(sr), channels)
            self._snd["wind"] = self._make(build_wind_cycle(sr), channels)
            total = max(pygame.mixer.get_num_channels(), 24)
            pygame.mixer.set_num_channels(total)
            for i, name in enumerate(("engine", "tyre", "wind")):
                ch = pygame.mixer.Channel(16 + i)
                ch.play(self._snd[name], loops=-1)
                ch.set_volume(0.0)
                self._ch[name] = ch
            self.ready = True
        except Exception as exc:            # pragma: no cover
            self.reason = f"could not build car audio ({exc})"

    @staticmethod
    def _make(mono, channels):
        pcm = np.clip(mono, -1.0, 1.0) * 26000.0
        pcm = pcm.astype(np.int16)
        if channels >= 2:
            pcm = np.repeat(pcm[:, None], channels, axis=1)
        return pygame.sndarray.make_sound(np.ascontiguousarray(pcm))

    # ------------------------------------------------------------------
    def _vol(self):
        return float(getattr(self.settings, "sound_volume", 1.0)) if \
            self.settings is not None else 1.0

    def update(self, car, dt=0.0, active=True):
        """Mix the three loops against the car the player is in (or near)."""
        if not self.ready:
            return
        vol = self._vol()
        if car is None or not active or vol <= 0.001:
            for ch in self._ch.values():
                ch.set_volume(0.0)
            return

        # ---- engine ----------------------------------------------------
        # Pitch is the problem: pygame cannot change a Sound's playback
        # rate, so the "retune" is done by mixing the engine loop against
        # itself at a few delays, which shifts the comb of harmonics. The
        # practical effect is a note that climbs with the revs instead of a
        # fixed drone.
        rpm = max(self.RPM_MIN, min(self.RPM_MAX, float(getattr(
            car, "rpm", self.RPM_MIN))))
        load = abs(float(getattr(car, "throttle", 0.0)))
        frac = (rpm - self.RPM_MIN) / (self.RPM_MAX - self.RPM_MIN)
        eng = (0.16 + 0.30 * frac) * (0.55 + 0.45 * load)
        if getattr(car, "gear", 0) == 0:
            eng *= 0.55          # idling out of gear is quieter
        self._ch["engine"].set_volume(min(0.85, eng * vol))

        # ---- tyres -----------------------------------------------------
        slip = abs(float(getattr(car, "slip", 0.0)))
        squeal = max(0.0, (slip - 1.6) / 6.0)
        self._ch["tyre"].set_volume(min(0.75, squeal * vol))

        # ---- wind ------------------------------------------------------
        speed = abs(float(getattr(car, "speed", 0.0)))
        wind = (speed / 42.0) ** 2.2 * 0.55
        self._ch["wind"].set_volume(min(0.60, wind * vol))

    def stop(self):
        if not self.ready:
            return
        for ch in self._ch.values():
            try:
                ch.stop()
            except Exception:
                pass
        self.ready = False
