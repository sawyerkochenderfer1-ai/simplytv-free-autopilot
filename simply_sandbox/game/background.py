"""Procedural menu background.

Drawn entirely in Python (no external art, no AI images). It reuses the visual
language of the splash screen: a fan of hard-edged grayscale triangles sharing
one apex near the bottom-left, over a dark vertical gradient, finished with a
soft centre glow and a vignette.

Everything is rendered at 4x and downsampled, which anti-aliases the polygon
edges and turns the glow into a genuinely smooth falloff instead of visible
stair-steps. The surface is generated once at startup and then just blitted,
so it costs nothing per frame.
"""

import pygame

# Far edge of each ray of the fan, as fractions of the canvas.
_RIM = [
    (0.00, 0.24),
    (0.18, 0.00),
    (0.44, 0.00),
    (0.70, 0.00),
    (0.94, 0.00),
    (1.00, 0.26),
    (1.00, 0.64),
    (1.00, 1.00),
]

# Dark, low-contrast grays: the background must stay behind the logo.
_GRAYS = [46, 34, 26, 20, 30, 40, 50]

_APEX = (0.04, 1.02)


def _vertical_gradient(size, top, bottom, bands=256):
    """Smooth vertical gradient.

    Built as a tiny 1 x `bands` strip and smoothscaled up. Interpolating a
    small strip is dramatically cheaper than touching every output row, and
    the result is visually identical for a linear ramp.
    """
    w, h = size
    n = min(bands, max(2, h))
    strip = pygame.Surface((1, n)).convert()
    for y in range(n):
        t = y / (n - 1)
        strip.set_at((0, y), (
            round(top[0] + (bottom[0] - top[0]) * t),
            round(top[1] + (bottom[1] - top[1]) * t),
            round(top[2] + (bottom[2] - top[2]) * t),
        ))
    return pygame.transform.smoothscale(strip, (w, h))


def _soft_glow(size, radius_frac=0.62, alpha=64):
    """Round, smooth centre glow.

    Drawn as concentric circles into a small surface whose alpha rises toward
    the middle, then smoothscaled up - the upscale interpolates the steps away.
    """
    w, h = size
    sw, sh = 96, 96
    small = pygame.Surface((sw, sh), pygame.SRCALPHA)
    cx, cy = sw / 2.0, sh / 2.0
    max_r = min(sw, sh) * radius_frac

    steps = 48
    for i in range(steps, 0, -1):
        t = i / steps                      # 1.0 at the rim, →0 at the centre
        r = max_r * t
        a = int(alpha * (1.0 - t) ** 2.0)
        if a <= 0:
            continue
        pygame.draw.circle(small, (255, 255, 255, a), (int(cx), int(cy)), int(r))

    return pygame.transform.smoothscale(small, (w, h))


def _vignette(size, strength=150):
    """Darkened corners, smooth all the way in."""
    w, h = size
    sw, sh = 96, 96
    small = pygame.Surface((sw, sh), pygame.SRCALPHA)
    small.fill((0, 0, 0, strength))

    cx, cy = sw / 2.0, sh / 2.0
    max_r = min(sw, sh) * 0.78
    steps = 48
    # punch a soft hole in the middle by writing progressively lower alpha
    for i in range(steps, 0, -1):
        t = i / steps
        r = max_r * t
        a = int(strength * t ** 1.7)
        pygame.draw.circle(small, (0, 0, 0, a), (int(cx), int(cy)), int(r))

    return pygame.transform.smoothscale(small, (w, h))


def build_background(size):
    """Return a fully drawn menu background Surface."""
    w, h = size
    ss = 2                                   # supersample for clean edges
    bw, bh = w * ss, h * ss

    surf = _vertical_gradient((bw, bh), (34, 36, 43), (12, 13, 17)).convert()

    # --- grayscale triangle fan --------------------------------------- #
    apex = (int(_APEX[0] * bw), int(_APEX[1] * bh))
    pts = [(int(x * bw), int(y * bh)) for x, y in _RIM]
    for i in range(len(pts) - 1):
        g = _GRAYS[i % len(_GRAYS)]
        pygame.draw.polygon(surf, (g, g, g), [apex, pts[i], pts[i + 1]])
    pygame.draw.polygon(surf, (52, 52, 56), [apex, pts[-1], (bw, bh), (apex[0], bh)])
    pygame.draw.polygon(surf, (44, 44, 48), [apex, pts[0], (0, bh)])

    surf = pygame.transform.smoothscale(surf, (w, h))

    # --- centre glow so the logo has something to sit on --------------- #
    glow = _soft_glow((w, h), radius_frac=0.60, alpha=58)
    surf.blit(glow, (0, 0))

    # --- vignette ------------------------------------------------------ #
    surf.blit(_vignette((w, h), strength=150), (0, 0))
    return surf.convert()
