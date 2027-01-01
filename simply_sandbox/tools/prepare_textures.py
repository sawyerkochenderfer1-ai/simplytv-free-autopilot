"""Prepare the AI-generated textures for use in the game.

The raw generated images are ~1250px and ~3 MB each, which is far heavier than
this game needs - especially on a machine with no dedicated GPU, where every
texture fetch costs CPU time. This script:

    1. Resizes to a power-of-two (512 by default) so mipmapping is exact.
    2. Makes the tiling textures genuinely seamless. The generator was asked
       for seamless output but does not guarantee it, so edges are blended
       with an offset cross-fade and the result is verified by measuring the
       wrap seam.
    3. Adds two procedural room textures (concrete floor, painted wall) that
       could not be generated - the image quota ran out - drawn with NumPy.
    4. Writes optimised PNGs back into assets/textures/.

    python3 tools/prepare_textures.py
"""

import pathlib
import sys

import numpy as np
from PIL import Image, ImageFilter

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEX = ROOT / "assets" / "textures"

SIZE = 512
SCREEN_SIZE = (512, 384)          # the TV screen is 4:3, not square

# textures that must tile; the TV screen deliberately does not
TILING = [
    "wood_crate", "metal_barrel", "rubber_ball", "stone_pillar",
    "brushed_metal", "cone_plastic", "plank_wood", "painted_metal_red",
    "scifi_panel",
]
NON_TILING = ["screen_static"]


# ----------------------------------------------------------------- helpers
def seam_error(arr):
    """Mean absolute difference across the wrap edges (0 = perfect tile)."""
    a = arr.astype(np.float32)
    lr = np.abs(a[:, 0] - a[:, -1]).mean()
    tb = np.abs(a[0, :] - a[-1, :]).mean()
    return (lr + tb) / 2.0


def make_seamless(img, blend=0.18):
    """Offset the image by half, then cross-fade the visible cross-shaped seam.

    Rolling by half puts the original outer edges through the middle. Blending
    a soft band over that cross removes the join, and because the new outer
    edges were previously interior pixels they already match, so the result
    tiles.
    """
    a = np.asarray(img.convert("RGB")).astype(np.float32)
    h, w = a.shape[:2]

    rolled = np.roll(np.roll(a, h // 2, axis=0), w // 2, axis=1)

    bw = max(4, int(w * blend))
    bh = max(4, int(h * blend))

    # horizontal ramp centred on the vertical seam
    ramp_x = np.ones(w, np.float32)
    x0, x1 = w // 2 - bw, w // 2 + bw
    ramp_x[x0:x1] = np.abs(np.linspace(-1.0, 1.0, x1 - x0))
    ramp_x = ramp_x[None, :, None]

    ramp_y = np.ones(h, np.float32)
    y0, y1 = h // 2 - bh, h // 2 + bh
    ramp_y[y0:y1] = np.abs(np.linspace(-1.0, 1.0, y1 - y0))
    ramp_y = ramp_y[:, None, None]

    # mirrored copy supplies plausible pixels inside the blend band
    mirror = rolled[:, ::-1][::-1, :]
    weight = np.minimum(ramp_x, ramp_y)
    out = rolled * weight + mirror * (1.0 - weight)

    blurred = np.asarray(
        Image.fromarray(out.astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(1.1))).astype(np.float32)
    edge = 1.0 - weight
    out = out * (1.0 - edge * 0.65) + blurred * (edge * 0.65)

    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


# ------------------------------------------------------- procedural extras
def procedural_concrete(size=SIZE, seed=7):
    """Polished concrete floor - generated in Python (image quota exhausted)."""
    rng = np.random.default_rng(seed)
    base = np.full((size, size), 0.44, np.float32)

    for octave, amp in ((16, 0.022), (32, 0.016), (64, 0.012), (128, 0.008)):
        n = rng.random((octave, octave)).astype(np.float32)
        n = np.asarray(Image.fromarray((n * 255).astype(np.uint8))
                       .resize((size, size), Image.BICUBIC)) / 255.0
        base += (n - 0.5) * amp

    # fine aggregate speckle
    speck = rng.random((size, size)).astype(np.float32)
    base += (speck - 0.5) * 0.035

    # faint trowel swirls (kept subtle so the floor stays flat-looking)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    base += np.sin(xx / size * 24.0 + np.sin(yy / size * 13.0) * 2.0) * 0.004

    g = np.clip(base, 0, 1)
    rgb = np.dstack([g * 1.00, g * 1.005, g * 1.02])
    return Image.fromarray((np.clip(rgb, 0, 1) * 255).astype(np.uint8))


def procedural_wall(size=SIZE, seed=13):
    """Painted interior wall - very low contrast so it stays a background."""
    rng = np.random.default_rng(seed)
    base = np.full((size, size), 0.62, np.float32)

    for octave, amp in ((6, 0.028), (14, 0.016), (40, 0.008)):
        n = rng.random((octave, octave)).astype(np.float32)
        n = np.asarray(Image.fromarray((n * 255).astype(np.uint8))
                       .resize((size, size), Image.BICUBIC)) / 255.0
        base += (n - 0.5) * amp

    base += (rng.random((size, size)).astype(np.float32) - 0.5) * 0.012
    g = np.clip(base, 0, 1)
    rgb = np.dstack([g * 1.01, g * 1.005, g * 0.995])
    return Image.fromarray((np.clip(rgb, 0, 1) * 255).astype(np.uint8))


# -------------------------------------------------------------------- main
def main():
    TEX.mkdir(parents=True, exist_ok=True)
    print(f"{'texture':<22} {'before':>12} {'after':>10} {'seam':>14}")

    for name in TILING:
        path = TEX / f"{name}.png"
        if not path.exists():
            print(f"{name:<22} MISSING - skipped")
            continue
        before = path.stat().st_size
        img = Image.open(path).convert("RGB").resize((SIZE, SIZE), Image.LANCZOS)

        raw = seam_error(np.asarray(img))
        img = make_seamless(img)
        new = seam_error(np.asarray(img))

        img.save(path, optimize=True)
        after = path.stat().st_size
        print(f"{name:<22} {before/1024:9.0f}kB {after/1024:8.0f}kB "
              f"{raw:6.2f} -> {new:5.2f}")

    for name in NON_TILING:
        path = TEX / f"{name}.png"
        if not path.exists():
            continue
        before = path.stat().st_size
        img = Image.open(path).convert("RGB").resize(SCREEN_SIZE, Image.LANCZOS)
        img.save(path, optimize=True)
        print(f"{name:<22} {before/1024:9.0f}kB "
              f"{path.stat().st_size/1024:8.0f}kB {'(no tile)':>14}")

    for name, fn in (("concrete_floor", procedural_concrete),
                     ("wall_panel", procedural_wall)):
        path = TEX / f"{name}.png"
        img = make_seamless(fn())
        img.save(path, optimize=True)
        print(f"{name:<22} {'procedural':>9}  {path.stat().st_size/1024:8.0f}kB "
              f"{seam_error(np.asarray(img)):>13.2f}")

    total = sum(p.stat().st_size for p in TEX.glob("*.png"))
    print(f"\ntotal texture payload: {total/1024/1024:.2f} MB")


if __name__ == "__main__":
    sys.exit(main())
