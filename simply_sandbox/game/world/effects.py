"""Cheap, permanent particle effects: tyre smoke, glass, sparks, dust.

WHY A FIXED POOL AND NOT A SPAWNER
----------------------------------
These are the only dynamic draw calls in the game whose count is set by the
player rather than by the map, so the cost has to be bounded by construction.
There is ONE pool of N particles; emitting when it is full overwrites the
oldest, which is both the cheapest possible policy and the right one
artistically - old smoke is the smoke you can afford to lose.

Each particle is drawn as a single unlit, alpha-blended quad with its own
rotation, so a puff of smoke is a handful of draws rather than a mesh. That
is what keeps it affordable on the software renderer this game targets.

WHAT IS EMITTED, AND BY WHOM
----------------------------
The sandbox decides when the world earns an effect - a tyre breaking
traction, a window going out, a car hitting a wall - and hands the pool
positions and velocities. The pool owns nothing about the game and knows
nothing about cars.
"""

import math
import random

import numpy as np

from . import mathutil as m

# ---- kinds ------------------------------------------------------------
SMOKE = "smoke"
GLASS = "glass"
SPARK = "spark"
DUST = "dust"

_MAX = 220


class Particle:
    __slots__ = ("pos", "vel", "life", "max_life", "size", "kind",
                 "colour", "spin", "angle")

    def __init__(self):
        self.pos = np.zeros(3, np.float32)
        self.vel = np.zeros(3, np.float32)
        self.life = 0.0
        self.max_life = 1.0
        self.size = 0.3
        self.kind = SMOKE
        self.colour = (1.0, 1.0, 1.0)
        self.angle = 0.0
        self.spin = 0.0


class Effects:
    """A fixed pool of fading quads."""

    def __init__(self, limit=_MAX):
        self.limit = limit
        self.parts = [Particle() for _ in range(limit)]
        self._next = 0

    # ------------------------------------------------------------------
    def _take(self):
        """Round-robin: the oldest particle is the one that gives way."""
        p = self.parts[self._next]
        self._next = (self._next + 1) % self.limit
        return p

    # ------------------------------------------------------------------
    def smoke(self, pos, vel=None, n=1, size=0.55, life=0.85,
              colour=(0.80, 0.80, 0.83)):
        for _ in range(n):
            p = self._take()
            p.kind = SMOKE
            p.pos = np.array(pos, np.float32) + np.array(
                [random.uniform(-0.22, 0.22), random.uniform(0.0, 0.16),
                 random.uniform(-0.22, 0.22)], np.float32)
            v = np.zeros(3, np.float32) if vel is None else \
                np.array(vel, np.float32).copy()
            p.vel = v + np.array([random.uniform(-0.7, 0.7),
                                  random.uniform(0.45, 1.5),
                                  random.uniform(-0.7, 0.7)], np.float32)
            p.max_life = p.life = life * random.uniform(0.75, 1.25)
            p.size = size * random.uniform(0.7, 1.35)
            p.colour = tuple(colour)
            p.angle = random.uniform(0.0, 360.0)
            p.spin = random.uniform(-70.0, 70.0)

    # ------------------------------------------------------------------
    def glass(self, pos, n=10, colour=(0.62, 0.72, 0.82)):
        """Shards: small, fast, gravity-bound, and they bounce once."""
        for _ in range(n):
            p = self._take()
            p.kind = GLASS
            p.pos = np.array(pos, np.float32)
            ang = random.uniform(0.0, math.tau)
            spd = random.uniform(1.4, 5.2)
            p.vel = np.array([math.cos(ang) * spd,
                              random.uniform(0.8, 4.2),
                              math.sin(ang) * spd], np.float32)
            p.max_life = p.life = random.uniform(0.7, 1.5)
            p.size = random.uniform(0.045, 0.11)
            p.colour = colour
            p.angle = random.uniform(0.0, 360.0)
            p.spin = random.uniform(-420.0, 420.0)

    # ------------------------------------------------------------------
    def spark(self, pos, vel=None, n=6):
        for _ in range(n):
            p = self._take()
            p.kind = SPARK
            p.pos = np.array(pos, np.float32)
            v = np.zeros(3, np.float32) if vel is None else \
                np.array(vel, np.float32)
            p.vel = v + np.array([random.uniform(-3.5, 3.5),
                                  random.uniform(0.6, 3.4),
                                  random.uniform(-3.5, 3.5)], np.float32)
            p.max_life = p.life = random.uniform(0.16, 0.42)
            p.size = random.uniform(0.030, 0.065)
            p.colour = (1.0, 0.72, 0.30)
            p.angle = 0.0
            p.spin = 0.0

    # ------------------------------------------------------------------
    def dust(self, pos, n=4):
        self.smoke(pos, n=n, size=0.42, life=0.55,
                   colour=(0.52, 0.50, 0.46))

    # ------------------------------------------------------------------
    def update(self, dt):
        if dt <= 0.0:
            return
        for p in self.parts:
            if p.life <= 0.0:
                continue
            p.life -= dt
            if p.life <= 0.0:
                p.life = 0.0
                continue
            p.vel[1] -= (7.8 if p.kind in (GLASS, SPARK) else -0.55) * dt
            p.pos += p.vel * dt
            p.angle += p.spin * dt
            # smoke rises and slows; shards hit the floor and stop
            if p.kind == SMOKE:
                p.vel *= math.exp(-1.9 * dt)
                p.size += dt * 0.55
            elif p.kind in (GLASS, SPARK) and p.pos[1] < 0.03:
                p.pos[1] = 0.03
                p.vel[1] = -p.vel[1] * 0.24
                p.vel[0] *= 0.55
                p.vel[2] *= 0.55
                if abs(p.vel[1]) < 0.35:
                    p.vel[:] = 0.0

    # ------------------------------------------------------------------
    def draw(self, renderer, meshes):
        """Draw the live particles.

        Deliberately drawn back-to-front by distance from nothing in
        particular: these are small and additive-ish, and sorting 200 quads
        per frame would cost more than the artefacts it removes. They are
        alpha-blended with depth-test on and depth-write off, which is what
        keeps them from punching holes in each other.
        """
        # NOT quad_glass: that mesh carries a baked-in per-vertex alpha of
        # 0.62 for window glass, and the shader multiplies it into the
        # particle's own alpha. Every puff came out at ~60% of the opacity it
        # asked for, which is why the smoke could never be seen.
        quad = meshes.get("quad") or meshes.get("quad_glass")
        if quad is None:
            return
        for p in self.parts:
            if p.life <= 0.0:
                continue
            k = p.life / max(1e-4, p.max_life)
            if p.kind == SMOKE:
                # `k` is 1.0 at birth and 0 at death, so the fade-in has to
                # be driven by (1 - k): a puff that appears at full opacity
                # on its first frame pops. The old term was (1 - k) * 12,
                # which is exactly ZERO on the first frame - so every
                # particle was invisible when it spawned and only became
                # opaque a frame later. Tyre smoke is emitted at the rear
                # axle and the car drives away from it immediately, so by
                # its second frame the puff was already behind the camera.
                # That is why the smoke never appeared in any shot.
                born = min(1.0, (1.0 - k) * 6.0)
                # A quad tilted 52 degrees is seen almost edge-on from a
                # camera only 1.7 m off the ground, so its SCREEN area is a
                # fraction of its world area. Between that and a 0.2 opacity
                # the cloud measured a few hundred changed pixels in a
                # 1280x720 frame - technically drawn, completely invisible.
                # Opaque enough now to read against tarmac, and bigger.
                alpha = 0.92 * (k ** 0.55) * max(born, 0.5)
                if alpha <= 0.01:
                    continue
                size = p.size * (1.0 + 1.05 * (1.0 - k))
            elif p.kind == GLASS:
                alpha = 0.86 * min(1.0, k * 2.2)
                size = p.size
            elif p.kind == SPARK:
                alpha = 0.95 * k
                size = p.size * (0.5 + k)
            else:
                alpha = 0.5 * k
                size = p.size
            model = (m.translate(tuple(float(v) for v in p.pos))
                     @ m.rotate_y(p.angle)
                     @ m.rotate_x(52.0)
                     @ m.scale((size, size, size)))
            renderer.draw(quad, model, p.colour, unlit=True, alpha=alpha)

    # ------------------------------------------------------------------
    def clear(self):
        for p in self.parts:
            p.life = 0.0

    def live(self):
        return sum(1 for p in self.parts if p.life > 0.0)
