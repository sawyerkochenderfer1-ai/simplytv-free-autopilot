"""Procedural 2D menu backdrops - one per NPC.

Drawn entirely in Python with pygame primitives. No external art, no AI
images, and deliberately NO 3D: these are flat, graphic, poster-like
backgrounds that the pre-rendered NPC cut-out is composited over.

They follow the visual language already established in background.py -
hard-edged shapes over a vertical gradient, finished with a glow and a
vignette, everything drawn at 2x and downsampled so the polygon edges
anti-alias.

Each backdrop says something about its NPC before you have read a word:

    human    calm blue daylight, an orderly skyline
    weirdo   a lurid sunset, everything tilted and clashing
    jerk     harsh red shards driving in from the edges
    police   cold navy, a disciplined starburst and clean bands

The NPC cut-outs themselves are rendered once by tools/make_menu_npcs.py
and shipped as PNGs with alpha; nothing here touches the 3D renderer.
"""

import math
import random

import pygame

KINDS = ("human", "weirdo", "jerk", "police")

# (sky top, sky bottom, ground near, ground far, accent)
PALETTES = {
    "human":  ((38, 74, 122), (129, 168, 200), (34, 38, 46), (58, 66, 78),
               (222, 205, 152)),
    "weirdo": ((74, 30, 96), (236, 132, 74), (38, 26, 44), (74, 44, 58),
               (250, 186, 66)),
    "jerk":   ((62, 12, 16), (146, 30, 24), (28, 18, 18), (56, 28, 26),
               (226, 62, 48)),
    "police": ((10, 20, 52), (30, 74, 140), (16, 20, 32), (30, 40, 62),
               (92, 158, 246)),
}


# ------------------------------------------------------------ helpers
def _vgrad(size, top, bottom, bands=192):
    """Smooth vertical gradient, built small and scaled up."""
    w, h = size
    n = min(bands, max(2, h))
    strip = pygame.Surface((1, n)).convert()
    for y in range(n):
        t = y / (n - 1)
        strip.set_at((0, y), (round(top[0] + (bottom[0] - top[0]) * t),
                              round(top[1] + (bottom[1] - top[1]) * t),
                              round(top[2] + (bottom[2] - top[2]) * t)))
    return pygame.transform.smoothscale(strip, (w, h))


def _glow(size, cx, cy, radius, colour, alpha=110, steps=40):
    """Soft radial glow, drawn small then smoothscaled."""
    w, h = size
    sw = sh = 128
    small = pygame.Surface((sw, sh), pygame.SRCALPHA)
    px, py = cx * sw, cy * sh
    r_max = radius * min(sw, sh)
    for i in range(steps, 0, -1):
        t = i / steps
        a = int(alpha * (1.0 - t) ** 2.2)
        if a <= 0:
            continue
        pygame.draw.circle(small, (*colour, a), (int(px), int(py)),
                           max(1, int(r_max * t)))
    return pygame.transform.smoothscale(small, (w, h))


def _vignette(size, strength=140):
    w, h = size
    sw = sh = 96
    small = pygame.Surface((sw, sh), pygame.SRCALPHA)
    small.fill((0, 0, 0, strength))
    cx, cy = sw / 2.0, sh / 2.0
    r_max = min(sw, sh) * 0.80
    for i in range(48, 0, -1):
        t = i / 48
        pygame.draw.circle(small, (0, 0, 0, int(strength * t ** 1.7)),
                           (int(cx), int(cy)), int(r_max * t))
    return pygame.transform.smoothscale(small, (w, h))


def _ground(surf, size, horizon, near, far):
    """Flat ground: a gradient from the horizon down to the bottom edge."""
    w, h = size
    gh = h - horizon
    if gh <= 0:
        return
    surf.blit(_vgrad((w, gh), far, near), (0, horizon))


def _floor_shadow(surf, size, cx, cy, rx, ry, alpha=120):
    """A soft ellipse for the NPC to stand on, so it is not floating."""
    w, h = size
    sw = sh = 128
    small = pygame.Surface((sw, sh), pygame.SRCALPHA)
    for i in range(28, 0, -1):
        t = i / 28
        a = int(alpha * (1.0 - t) ** 1.7)
        if a <= 0:
            continue
        pygame.draw.ellipse(
            small, (0, 0, 0, a),
            pygame.Rect(sw / 2 - (sw * 0.46) * t, sh / 2 - (sh * 0.30) * t,
                        (sw * 0.92) * t, (sh * 0.60) * t))
    blob = pygame.transform.smoothscale(small, (int(rx * 2), int(ry * 2)))
    surf.blit(blob, (int(cx - rx), int(cy - ry)))


# --------------------------------------------------------- the four sets
def _draw_human(surf, size, pal, rng):
    """Orderly city skyline under a clear sky. Nothing is wrong here."""
    w, h = size
    top, bottom, near, far, accent = pal
    horizon = int(h * 0.64)

    # a low sun, off to the left so it does not sit behind the NPC
    surf.blit(_glow(size, 0.24, 0.42, 0.55, (255, 236, 190), 90),
              (0, 0))
    pygame.draw.circle(surf, (250, 240, 214),
                       (int(w * 0.24), int(h * 0.42)), int(h * 0.045))

    # far skyline: pale, hazy
    far_col = (int(far[0] * 0.86 + 40), int(far[1] * 0.86 + 44),
               int(far[2] * 0.86 + 52))
    x = -40
    while x < w + 40:
        bw = rng.randint(int(w * 0.05), int(w * 0.11))
        bh = rng.randint(int(h * 0.06), int(h * 0.20))
        pygame.draw.rect(surf, far_col, (x, horizon - bh, bw, bh))
        x += bw + rng.randint(4, 18)

    # near skyline: darker, taller, with lit windows
    x = -60
    while x < w + 60:
        bw = rng.randint(int(w * 0.06), int(w * 0.13))
        bh = rng.randint(int(h * 0.12), int(h * 0.34))
        col = (near[0] + rng.randint(0, 10), near[1] + rng.randint(0, 12),
               near[2] + rng.randint(0, 16))
        pygame.draw.rect(surf, col, (x, horizon - bh, bw, bh))
        # windows
        for wy in range(horizon - bh + 12, horizon - 14, 22):
            for wx in range(x + 10, x + bw - 10, 20):
                if rng.random() < 0.34:
                    pygame.draw.rect(surf, accent, (wx, wy, 7, 10))
        x += bw + rng.randint(10, 30)

    _ground(surf, size, horizon, near, far)


def _draw_weirdo(surf, size, pal, rng):
    """Everything tilted, clashing and slightly wrong."""
    w, h = size
    top, bottom, near, far, accent = pal
    horizon = int(h * 0.66)

    # a big lurid sun disc, low
    surf.blit(_glow(size, 0.30, 0.52, 0.62, (255, 176, 96), 120), (0, 0))
    pygame.draw.circle(surf, (255, 206, 126),
                       (int(w * 0.30), int(h * 0.52)), int(h * 0.10))

    # wonky rays fanning from the sun - none of them quite even
    cx, cy = w * 0.30, h * 0.52
    for i in range(13):
        a0 = math.radians(i * 27.7 + rng.uniform(-6, 6))
        a1 = a0 + math.radians(rng.uniform(5.0, 11.0))
        r = w * 1.2
        pygame.draw.polygon(
            surf, (255, 168, 84, 0) if False else (250, 158, 78),
            [(cx, cy),
             (cx + math.cos(a0) * r, cy + math.sin(a0) * r),
             (cx + math.cos(a1) * r, cy + math.sin(a1) * r)])

    # re-glow over the rays to soften them
    surf.blit(_glow(size, 0.30, 0.52, 0.50, (255, 196, 120), 90), (0, 0))

    # a scatter of leaning 2D cones along the horizon
    for i in range(11):
        bx = int(w * (0.04 + i * 0.092) + rng.randint(-14, 14))
        by = horizon + rng.randint(-6, 26)
        ch = rng.randint(int(h * 0.05), int(h * 0.11))
        cw = int(ch * 0.62)
        tilt = math.radians(rng.uniform(-26, 26))
        tipx = bx + math.sin(tilt) * ch
        tipy = by - math.cos(tilt) * ch
        pygame.draw.polygon(surf, (222, 74, 40),
                            [(bx - cw // 2, by), (bx + cw // 2, by),
                             (tipx, tipy)])
        # the white band, as a small quad across the middle
        mx, my = (bx + tipx) / 2.0, (by + tipy) / 2.0
        bwid = cw * 0.52
        pygame.draw.polygon(surf, (238, 238, 240),
                            [(mx - bwid / 2, my - 3), (mx + bwid / 2, my - 3),
                             (mx + bwid / 2 * 0.8, my + 5),
                             (mx - bwid / 2 * 0.8, my + 5)])

    _ground(surf, size, horizon, near, far)

    # confetti of tiny tilted squares, because why not
    for _ in range(90):
        x = rng.randint(0, w)
        y = rng.randint(int(h * 0.10), int(h * 0.62))
        s = rng.randint(3, 9)
        col = rng.choice([(250, 186, 66), (232, 96, 72), (150, 92, 190),
                          (250, 240, 220)])
        box = pygame.Surface((s, s), pygame.SRCALPHA)
        box.fill((*col, rng.randint(90, 190)))
        surf.blit(pygame.transform.rotate(box, rng.uniform(0, 90)), (x, y))


def _draw_jerk(surf, size, pal, rng):
    """Aggressive red shards driving in from the edges."""
    w, h = size
    top, bottom, near, far, accent = pal
    horizon = int(h * 0.70)

    # hard diagonal shards from the upper left, in the splash-screen idiom
    apex = (int(-w * 0.10), int(h * 1.05))
    rim = [(0.00, 0.34), (0.16, 0.00), (0.40, 0.00), (0.66, 0.00),
           (0.90, 0.00), (1.00, 0.22), (1.00, 0.58), (1.00, 1.00)]
    shades = [(84, 16, 18), (58, 10, 12), (104, 22, 20), (44, 8, 10),
              (72, 14, 16), (92, 18, 18), (52, 10, 12)]
    pts = [(int(x * w), int(y * h)) for x, y in rim]
    for i in range(len(pts) - 1):
        pygame.draw.polygon(surf, shades[i % len(shades)],
                            [apex, pts[i], pts[i + 1]])

    # a hot core behind where the NPC stands, so the silhouette reads
    surf.blit(_glow(size, 0.62, 0.46, 0.66, (196, 40, 30), 110), (0, 0))

    # chain-link uprights: thin vertical bars along the horizon
    for i in range(15):
        x = int(w * (0.02 + i * 0.070))
        pygame.draw.rect(surf, (22, 12, 12), (x, horizon - int(h * 0.22),
                                              max(2, int(w * 0.004)),
                                              int(h * 0.22)))
    pygame.draw.rect(surf, (34, 18, 17),
                     (0, horizon - int(h * 0.035), w, int(h * 0.035)))

    # warning chevrons along the barricade
    for i in range(9):
        x = int(w * (0.03 + i * 0.115))
        y = horizon - int(h * 0.018)
        s = int(h * 0.022)
        pygame.draw.polygon(surf, accent,
                            [(x, y + s), (x + s, y - s), (x + s * 1.7, y - s),
                             (x + s * 0.7, y + s)])

    _ground(surf, size, horizon, near, far)


def _draw_police(surf, size, pal, rng):
    """Cold, orderly, official: a disciplined starburst and clean bands."""
    w, h = size
    top, bottom, near, far, accent = pal
    horizon = int(h * 0.68)

    # even starburst - the opposite of the Weirdo's wonky one
    cx, cy = w * 0.56, h * 0.40
    for i in range(24):
        a0 = math.radians(i * 15.0)
        a1 = a0 + math.radians(7.2)
        r = w * 1.25
        pygame.draw.polygon(surf, (24, 52, 104),
                            [(cx, cy),
                             (cx + math.cos(a0) * r, cy + math.sin(a0) * r),
                             (cx + math.cos(a1) * r, cy + math.sin(a1) * r)])
    surf.blit(_glow(size, 0.56, 0.40, 0.58, (70, 130, 220), 120), (0, 0))

    # three crisp horizontal bands, like hazard tape
    for i, frac in enumerate((0.235, 0.275, 0.315)):
        band = pygame.Surface((w, max(2, int(h * 0.011))), pygame.SRCALPHA)
        band.fill((*accent, 150 - i * 34))
        surf.blit(band, (0, int(h * frac)))

    # a row of bollards receding along the horizon
    for i in range(15):
        x = int(w * (0.015 + i * 0.070))
        bh = int(h * 0.075)
        bw = max(3, int(w * 0.009))
        pygame.draw.rect(surf, (206, 212, 222), (x, horizon - bh, bw, bh))
        pygame.draw.rect(surf, accent, (x, horizon - bh, bw,
                                        max(2, int(bh * 0.16))))

    _ground(surf, size, horizon, near, far)

    # a painted line across the ground
    pygame.draw.rect(surf, (196, 204, 216),
                     (0, horizon + int(h * 0.10), w, max(2, int(h * 0.008))))


_BUILDERS = {
    "human": _draw_human,
    "weirdo": _draw_weirdo,
    "jerk": _draw_jerk,
    "police": _draw_police,
}


def build_backdrop(kind, size, seed=None, shadow_at=None):
    """Return a finished backdrop Surface for `kind`.

    Drawn at 2x and downsampled, exactly as background.py does, so the
    hard polygon edges come out anti-aliased.

    `shadow_at` is an optional (x_frac, y_frac) for the contact shadow the
    NPC stands on.
    """
    if kind not in _BUILDERS:
        kind = "human"
    w, h = size
    ss = 2
    big = (w * ss, h * ss)
    rng = random.Random(hash(kind) & 0xFFFF if seed is None else seed)

    pal = PALETTES[kind]
    surf = _vgrad(big, pal[0], pal[1]).convert()
    _BUILDERS[kind](surf, big, pal, rng)

    surf = pygame.transform.smoothscale(surf, (w, h))

    if shadow_at is not None:
        _floor_shadow(surf, (w, h), shadow_at[0] * w, shadow_at[1] * h,
                      w * 0.115, h * 0.030, alpha=150)

    surf.blit(_vignette((w, h), strength=126), (0, 0))
    return surf.convert()
