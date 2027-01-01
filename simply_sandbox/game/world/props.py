"""Detailed prop models.

Every spawnable used to be ONE primitive - a crate was a cube, a go-kart was a
red box. This module replaces each with a multi-part assembly built from the
same unit meshes the humanoid uses, so props have frames, rims, legs, wheels,
barrels and screens instead of being featureless blocks.

Each builder returns a list of parts:

    (mesh_key, local_matrix, colour, texture_key or None)

`local_matrix` is in the prop's own space, where the prop stands on y=0 and is
sized in metres. The caller multiplies by the prop's world transform, so
nothing here needs to know where the object is.

Textures are referenced by key and resolved by the sandbox; a part with
texture None just uses its flat colour.
"""

import math

from . import mathutil as m

# ------------------------------------------------------------- palettes
WOOD = (0.74, 0.56, 0.34)
WOOD_DARK = (0.46, 0.33, 0.19)
METAL = (0.55, 0.57, 0.62)
METAL_DARK = (0.28, 0.30, 0.34)
RUBBER = (0.11, 0.11, 0.13)
GLASS = (0.55, 0.72, 0.82)
ORANGE = (0.95, 0.42, 0.10)
WHITE = (0.92, 0.93, 0.95)
RED = (0.78, 0.14, 0.16)
TEAL = (0.20, 0.62, 0.68)
GLOW = (0.45, 0.95, 1.00)
PURPLE = (0.52, 0.36, 0.78)


def _box(parts, pos, size, colour, tex=None, yaw=0.0, mesh="box"):
    mat = m.translate(pos)
    if yaw:
        mat = mat @ m.rotate_y(yaw)
    parts.append((mesh, mat @ m.scale(size), colour, tex))


def _cyl(parts, pos, size, colour, tex=None, yaw=0.0, roll=0.0, pitch=0.0):
    mat = m.translate(pos)
    if yaw:
        mat = mat @ m.rotate_y(yaw)
    if roll:
        mat = mat @ m.rotate_z(roll)
    if pitch:
        mat = mat @ m.rotate_x(pitch)
    parts.append(("cyl", mat @ m.scale(size), colour, tex))


def _sph(parts, pos, size, colour, tex=None):
    parts.append(("sphere", m.translate(pos) @ m.scale(size), colour, tex))


# =========================================================== the builders
def build_crate(size):
    """Planked crate with a corner frame and diagonal braces."""
    w, h, d = size
    p = []
    t = 0.055
    _box(p, (0, h / 2, 0), (w - t * 2, h - t * 2, d - t * 2), WOOD, "wood_crate")
    # vertical corner posts
    for sx in (-1, 1):
        for sz in (-1, 1):
            _box(p, (sx * (w / 2 - t / 2), h / 2, sz * (d / 2 - t / 2)),
                 (t * 1.6, h, t * 1.6), WOOD_DARK)
    # top and bottom rails on all four sides
    for y in (t / 2, h - t / 2):
        for sz in (-1, 1):
            _box(p, (0, y, sz * (d / 2 - t / 2)), (w, t * 1.5, t * 1.6), WOOD_DARK)
        for sx in (-1, 1):
            _box(p, (sx * (w / 2 - t / 2), y, 0), (t * 1.6, t * 1.5, d), WOOD_DARK)
    # diagonal brace on the two long faces
    for sz in (-1, 1):
        parts_mat = (m.translate((0, h / 2, sz * (d / 2 - t * 0.4)))
                     @ m.rotate_z(38.0)
                     @ m.scale((t * 1.3, math.hypot(w, h) * 0.92, t * 0.9)))
        p.append(("box", parts_mat, WOOD_DARK, None))
    return p


def build_barrel(size):
    """Ribbed steel drum with rolled top and bottom hoops."""
    w, h, d = size
    p = []
    _cyl(p, (0, h / 2, 0), (w, h * 0.98, d), (0.72, 0.76, 0.82), "metal_barrel")
    # hoops
    for fy in (0.12, 0.5, 0.88):
        _cyl(p, (0, h * fy, 0), (w * 1.06, h * 0.06, d * 1.06), METAL_DARK)
    # rims
    for fy in (0.015, 0.985):
        _cyl(p, (0, h * fy, 0), (w * 1.03, h * 0.035, d * 1.03), METAL)
    # bung on the lid
    _cyl(p, (w * 0.22, h * 1.0, 0), (w * 0.16, h * 0.035, d * 0.16), METAL_DARK)
    return p


def build_ball(size):
    """Rubber ball with a raised moulding seam.

    The seam is a thin torus-like band sitting just PROUD of the sphere. An
    earlier version used a disc of the same radius, which intersected the
    sphere exactly and read as a hollow hemisphere.
    """
    w, h, d = size
    p = []
    _sph(p, (0, h / 2, 0), (w, h, d), WHITE, "rubber_ball")
    # a flattened sphere, not a cylinder: a cylinder's flat end-caps read as
    # the open rim of a bowl when they sit flush with the ball's equator
    _sph(p, (0, h / 2, 0), (w * 1.015, h * 0.06, d * 1.015), (0.60, 0.15, 0.17))
    # a few dimples so it is not a bare ball
    for i in range(5):
        a = i / 5 * math.tau
        _sph(p, (math.cos(a) * w * 0.34, h * 0.72, math.sin(a) * d * 0.34),
             (w * 0.10, h * 0.10, d * 0.10), (0.66, 0.18, 0.20))
    return p


def build_plank(size):
    """Sawn board with two nail heads at each end."""
    w, h, d = size
    p = []
    _box(p, (0, h / 2, 0), (w, h, d), WHITE, "plank_wood")
    for sx in (-1, 1):
        for sz in (-1, 1):
            _cyl(p, (sx * w * 0.42, h * 1.02, sz * d * 0.26),
                 (0.035, h * 0.35, 0.035), METAL_DARK)
    return p


# --------------------------------------------------------- traffic cone
# The cone used to be seven stacked cylinders of decreasing radius, which
# read as a wedding cake: a visible lip and a hard shadow line at every
# step. A real cone is ONE smooth tapered surface, so it is lofted - the
# same technique the torso already uses (see renderer.make_loft).
#
# The two meshes below are registered by the sandbox as "cone_body" and
# "cone_band"; both are unit-height, unit-radius, so the builder scales
# them to whatever size the prop (or a Weirdo's hat) needs.

CONE_TIP = 0.055          # tip radius as a fraction of the base
CONE_BOW = 0.16           # slight outward bow; 0 would be a witch's hat
CONE_BAND = (0.30, 0.50)  # where the reflective sleeve sits, 0..1 up


def cone_sections(n=22):
    """Silhouette of a traffic cone, bottom to top, for make_loft."""
    out = []
    for i in range(n + 1):
        f = i / n
        r = 1.0 + (CONE_TIP - 1.0) * f + math.sin(f * math.pi) * CONE_BOW
        # round the last rings in so the tip is domed, not a cut-off stub
        if f > 0.93:
            k = (f - 0.93) / 0.07
            r *= math.sqrt(max(0.0, 1.0 - k * k))
        out.append((f, r, r, 0.0))
    return out


def cone_band_sections(n=6, swell=1.012):
    """The reflective sleeve: same taper, a hair fatter so it cannot
    z-fight against the body it sits on."""
    y0, y1 = CONE_BAND
    out = []
    for i in range(n + 1):
        f = y0 + (y1 - y0) * (i / n)
        r = (1.0 + (CONE_TIP - 1.0) * f
             + math.sin(f * math.pi) * CONE_BOW) * swell
        out.append((f, r, r, 0.0))
    return out


def build_cone(size, base=True):
    """Traffic cone: square base, one lofted tapered body, reflective band.

    `base=False` drops the square footing - used when a Weirdo is wearing
    the cone as a hat, where the slab becomes the brim and is scaled
    separately.
    """
    w, h, d = size
    p = []
    if base:
        _box(p, (0, h * 0.016, 0), (w * 1.62, h * 0.032, d * 1.62),
             (0.15, 0.15, 0.17))
        _box(p, (0, h * 0.046, 0), (w * 1.50, h * 0.030, d * 1.50),
             ORANGE, "cone_plastic")
    # The body is narrower than the slab it stands on, or it overhangs its
    # own footing and looks like it is melting off the plate.
    body = m.translate((0, h * 0.058, 0)) @ m.scale((w * 0.54, h * 1.02,
                                                     d * 0.54))
    p.append(("cone_body", body, ORANGE, "cone_plastic"))
    p.append(("cone_band", body, WHITE, None))
    return p


def build_lamp(size):
    """Lamp post with a weighted base, fluted column and a glowing head."""
    w, h, d = size
    p = []
    _cyl(p, (0, h * 0.02, 0), (w * 4.2, h * 0.04, d * 4.2), METAL_DARK)
    _cyl(p, (0, h * 0.05, 0), (w * 3.0, h * 0.03, d * 3.0), METAL_DARK)
    _cyl(p, (0, h * 0.5, 0), (w, h * 0.92, d), METAL, "brushed_metal")
    # collar
    _cyl(p, (0, h * 0.94, 0), (w * 1.5, h * 0.02, d * 1.5), METAL_DARK)
    # lantern
    _box(p, (0, h * 1.00, 0), (w * 2.6, h * 0.075, d * 2.6), METAL_DARK)
    p.append(("sphere",
              m.translate((0, h * 0.985, 0)) @ m.scale((w * 2.1, h * 0.06, d * 2.1)),
              (1.0, 0.94, 0.72), None))
    _box(p, (0, h * 1.045, 0), (w * 2.9, h * 0.02, d * 2.9), METAL_DARK)
    return p


def build_bench(size):
    """Park bench: slatted seat and back on cast iron legs."""
    w, h, d = size
    p = []
    slat = d * 0.24
    for i, z in enumerate((-0.36, -0.06, 0.24)):
        _box(p, (0, h * 0.92, z * d), (w * 0.96, h * 0.10, slat),
             WHITE, "plank_wood")
    # back rest
    for i, y in enumerate((1.35, 1.62)):
        _box(p, (0, h * y, d * 0.40), (w * 0.96, h * 0.11, slat * 0.55),
             WHITE, "plank_wood")
    # legs and arm frame
    for sx in (-1, 1):
        x = sx * w * 0.42
        _box(p, (x, h * 0.44, -d * 0.22), (w * 0.05, h * 0.88, d * 0.10), METAL_DARK)
        _box(p, (x, h * 0.44, d * 0.30), (w * 0.05, h * 0.88, d * 0.10), METAL_DARK)
        _box(p, (x, h * 0.90, d * 0.05), (w * 0.05, h * 0.10, d * 0.80), METAL_DARK)
        _box(p, (x, h * 1.30, d * 0.42), (w * 0.05, h * 0.80, d * 0.09), METAL_DARK)
    return p


def build_pillar(size):
    """Classical column: base, fluted shaft, capital."""
    w, h, d = size
    p = []
    _box(p, (0, h * 0.035, 0), (w * 1.45, h * 0.07, d * 1.45), WHITE, "stone_pillar")
    _cyl(p, (0, h * 0.09, 0), (w * 1.22, h * 0.05, d * 1.22), WHITE, "stone_pillar")
    _cyl(p, (0, h * 0.52, 0), (w, h * 0.80, d), WHITE, "stone_pillar")
    # flutes
    for i in range(10):
        a = i / 10 * math.tau
        _cyl(p, (math.cos(a) * w * 0.49, h * 0.52, math.sin(a) * d * 0.49),
             (w * 0.10, h * 0.79, d * 0.10), (0.80, 0.80, 0.82))
    _cyl(p, (0, h * 0.925, 0), (w * 1.20, h * 0.05, d * 1.20), WHITE, "stone_pillar")
    _box(p, (0, h * 0.968, 0), (w * 1.45, h * 0.045, d * 1.45), WHITE, "stone_pillar")
    return p


def build_ramp(size):
    """A real sloped wedge: stepped risers under a single tilted deck.

    `size` is the collision box; the visible ramp climbs from the front edge
    to a peak about 2.2x that height at the back, so it reads as something you
    could actually drive up rather than a flat slab.
    """
    w, h, d = size
    peak = h * 2.2
    p = []

    # stepped supporting risers form the triangular profile
    steps = 12
    for i in range(steps):
        f = (i + 0.5) / steps
        col_h = peak * f
        seg_d = d / steps
        # narrower than the deck and lighter, so the sloping top face stays
        # the thing you actually read
        shade = 0.55 + 0.35 * f
        _box(p, (0, col_h * 0.5, -d / 2 + seg_d * (i + 0.5)),
             (w * 0.80, col_h, seg_d * 1.02),
             tuple(c * shade for c in METAL))

    # the sloping deck itself, one tilted slab
    slope = math.degrees(math.atan2(peak, d))
    deck_len = math.hypot(peak, d)
    p.append(("box",
              m.translate((0, peak * 0.5, 0))
              @ m.rotate_x(-slope)
              @ m.scale((w, h * 0.30, deck_len)),
              (0.92, 0.93, 0.95), "brushed_metal"))

    # side rails following the slope
    for sx in (-1, 1):
        p.append(("box",
                  m.translate((sx * w * 0.52, peak * 0.5 + h * 0.16, 0))
                  @ m.rotate_x(-slope)
                  @ m.scale((w * 0.05, h * 0.5, deck_len)),
                  METAL_DARK, None))
    return p


def build_tv(size):
    """Television: bezel, screen, stand and a little aerial."""
    w, h, d = size
    p = []
    _box(p, (0, h * 0.06, 0), (w * 0.42, h * 0.12, d * 2.2), METAL_DARK)
    _box(p, (0, h * 0.16, 0), (w * 0.16, h * 0.12, d * 0.8), METAL_DARK)
    _box(p, (0, h * 0.62, 0), (w, h * 0.82, d), (0.15, 0.16, 0.19))
    # screen slightly proud of the bezel so it never z-fights
    p.append(("box",
              m.translate((0, h * 0.64, d * 0.52)) @ m.scale((w * 0.86, h * 0.66, d * 0.06)),
              WHITE, "screen_static"))
    _box(p, (w * 0.40, h * 0.30, d * 0.52), (w * 0.10, h * 0.10, d * 0.08),
         (0.30, 0.32, 0.36))
    for sx in (-1, 1):
        mat = (m.translate((sx * w * 0.22, h * 1.03, -d * 0.2))
               @ m.rotate_z(sx * 32.0)
               @ m.scale((0.022, h * 0.55, 0.022)))
        p.append(("cyl", mat, METAL, None))
    return p


def build_cannon(size):
    """Field cannon: barrel on a carriage with two spoked wheels."""
    w, h, d = size
    p = []
    _cyl(p, (0, h * 0.62, d * 0.06), (w * 0.42, d * 0.95, w * 0.42),
         METAL_DARK, "brushed_metal", pitch=90.0)
    _cyl(p, (0, h * 0.62, d * 0.52), (w * 0.50, d * 0.10, w * 0.50),
         METAL, pitch=90.0)
    _cyl(p, (0, h * 0.62, -d * 0.40), (w * 0.52, d * 0.16, w * 0.52),
         METAL, pitch=90.0)
    _box(p, (0, h * 0.34, -d * 0.05), (w * 0.62, h * 0.28, d * 0.75),
         WOOD_DARK, "wood_crate")
    _box(p, (0, h * 0.16, -d * 0.55), (w * 0.30, h * 0.14, d * 0.55), WOOD_DARK)
    for sx in (-1, 1):
        _cyl(p, (sx * w * 0.52, h * 0.30, d * 0.05),
             (h * 0.58, w * 0.10, h * 0.58), WOOD_DARK, roll=90.0)
        _cyl(p, (sx * w * 0.52, h * 0.30, d * 0.05),
             (h * 0.20, w * 0.13, h * 0.20), METAL_DARK, roll=90.0)
        for i in range(6):
            a = i / 6 * math.tau
            mat = (m.translate((sx * w * 0.52, h * 0.30, d * 0.05))
                   @ m.rotate_z(90.0) @ m.rotate_y(math.degrees(a))
                   @ m.translate((0, 0, h * 0.14))
                   @ m.scale((0.03, w * 0.09, h * 0.28)))
            p.append(("box", mat, WOOD_DARK, None))
    return p


def build_blaster(size):
    """Sci-fi blaster: body, grip, barrel, glowing coil."""
    w, h, d = size
    p = []
    _box(p, (0, h * 0.62, 0), (w * 0.72, h * 0.52, d * 0.72), TEAL, "scifi_panel")
    _box(p, (0, h * 0.42, -d * 0.22), (w * 0.42, h * 0.62, d * 0.24), METAL_DARK)
    _cyl(p, (0, h * 0.70, d * 0.52), (w * 0.30, d * 0.62, w * 0.30),
         METAL_DARK, pitch=90.0)
    for i in range(3):
        p.append(("cyl",
                  m.translate((0, h * 0.70, d * (0.30 + i * 0.16)))
                  @ m.rotate_x(90.0)
                  @ m.scale((w * 0.42, d * 0.05, w * 0.42)),
                  GLOW, None))
    _box(p, (0, h * 0.95, -d * 0.02), (w * 0.16, h * 0.14, d * 0.42), METAL)
    return p


def build_pistol(size):
    """A police sidearm lying on the floor: slide, grip, trigger guard."""
    w, h, d = size
    p = []
    _box(p, (0, h * 0.62, 0), (w * 0.62, h * 0.42, d * 0.86), METAL_DARK)
    _box(p, (0, h * 0.30, -d * 0.26), (w * 0.54, h * 0.62, d * 0.24),
         METAL_DARK)
    _box(p, (0, h * 0.86, d * 0.10), (w * 0.40, h * 0.20, d * 0.60), METAL)
    _box(p, (0, h * 0.44, -d * 0.10), (w * 0.30, h * 0.16, d * 0.16), METAL)
    return p


def build_gravgun(size):
    """Gravity gun: forked prongs around a floating orb."""
    w, h, d = size
    p = []
    _box(p, (0, h * 0.58, -d * 0.06), (w * 0.62, h * 0.46, d * 0.60),
         PURPLE, "scifi_panel")
    _box(p, (0, h * 0.34, -d * 0.30), (w * 0.36, h * 0.60, d * 0.22), METAL_DARK)
    for sx in (-1, 1):
        for sy in (-1, 1):
            mat = (m.translate((sx * w * 0.26, h * (0.58 + sy * 0.16), d * 0.34))
                   @ m.rotate_x(-16.0 * sy)
                   @ m.scale((w * 0.10, d * 0.60, w * 0.10)))
            p.append(("cyl", m.translate((sx * w * 0.26, h * (0.58 + sy * 0.16), d * 0.34))
                      @ m.rotate_x(90.0 - 16.0 * sy)
                      @ m.scale((w * 0.10, d * 0.58, w * 0.10)),
                      METAL, None))
    p.append(("sphere",
              m.translate((0, h * 0.58, d * 0.46)) @ m.scale((w * 0.30, w * 0.30, w * 0.30)),
              GLOW, None))
    return p


def build_kart(size):
    """Go-kart: chassis, nose cone, seat, roll bar, steering wheel, 4 tyres."""
    w, h, d = size
    p = []
    _box(p, (0, h * 0.32, 0), (w * 0.72, h * 0.20, d * 0.86), WHITE,
         "painted_metal_red")
    _box(p, (0, h * 0.30, d * 0.46), (w * 0.46, h * 0.16, d * 0.22), RED)
    _box(p, (0, h * 0.24, d * 0.60), (w * 0.30, h * 0.10, d * 0.14), RED)
    # side pods
    for sx in (-1, 1):
        _box(p, (sx * w * 0.42, h * 0.30, -d * 0.02),
             (w * 0.16, h * 0.22, d * 0.46), WHITE, "painted_metal_red")
    # seat
    _box(p, (0, h * 0.46, -d * 0.10), (w * 0.42, h * 0.10, d * 0.30), (0.12, 0.12, 0.14))
    _box(p, (0, h * 0.62, -d * 0.24), (w * 0.42, h * 0.34, d * 0.10), (0.12, 0.12, 0.14))
    # steering column + wheel
    p.append(("cyl", m.translate((0, h * 0.56, d * 0.22)) @ m.rotate_x(30.0)
              @ m.scale((0.03, h * 0.34, 0.03)), METAL_DARK, None))
    p.append(("cyl", m.translate((0, h * 0.70, d * 0.31)) @ m.rotate_x(60.0)
              @ m.scale((w * 0.30, 0.035, w * 0.30)), (0.10, 0.10, 0.12), None))
    # roll bar
    for sx in (-1, 1):
        p.append(("cyl", m.translate((sx * w * 0.26, h * 0.72, -d * 0.30))
                  @ m.scale((0.035, h * 0.52, 0.035)), METAL, None))
    _box(p, (0, h * 0.97, -d * 0.30), (w * 0.56, 0.035, 0.035), METAL)
    # engine
    _box(p, (0, h * 0.44, -d * 0.44), (w * 0.30, h * 0.24, d * 0.16), METAL_DARK)
    p.append(("cyl", m.translate((w * 0.16, h * 0.60, -d * 0.46)) @ m.rotate_x(90.0)
              @ m.scale((0.045, d * 0.22, 0.045)), METAL, None))
    # wheels
    for sx in (-1, 1):
        for sz, r in ((0.42, 0.30), (-0.38, 0.34)):
            _cyl(p, (sx * w * 0.52, h * r, d * sz),
                 (h * r * 1.9, w * 0.16, h * r * 1.9), RUBBER, roll=90.0)
            _cyl(p, (sx * w * 0.52, h * r, d * sz),
                 (h * r * 0.9, w * 0.17, h * r * 0.9), (0.78, 0.79, 0.82), roll=90.0)
    return p


# ---- the car ------------------------------------------------------------
# The Sedan: one geometry size, shared by the prop definition, the icon
# framing and the collision box so they can never drift apart.
SIZE_CAR = (1.92, 1.40, 4.48)
CAR_AXLE_Z = 1.36          # how far the axles sit fore and aft of centre
CAR_WHEEL_R = 0.335        # tyre radius
CAR_TUB_Y = 0.34           # underside of the body shell
CAR_DOOR_Y = 0.96          # waistline: where both doors are hinged
CAR_DOOR_Z = 4.45 * 0.125 - 0.02   # front edge of the door opening

CAR_BODY = (0.075, 0.30, 0.58)        # deep metallic blue
CAR_BODY_DK = (0.07, 0.22, 0.42)      # skirts and shadow panels
CAR_GLASS = (0.12, 0.16, 0.22)        # smoked glazing
CAR_TRIM = (0.10, 0.11, 0.13)         # bumpers, tyres, seals
CAR_CHROME = (0.90, 0.92, 0.96)
CAR_LAMP_F = (1.0, 0.95, 0.72)
CAR_LAMP_R = (0.92, 0.16, 0.14)
CAR_PLATE = (0.90, 0.90, 0.86)
CAR_LENS = (1.00, 1.00, 1.00)       # clear lens over the projector
CAR_AMBER = (0.98, 0.55, 0.09)      # indicators
CAR_REVERSE = (0.94, 0.94, 0.90)
CAR_DRL = (1.00, 1.00, 1.00)        # cold white running light
CAR_BRAKE = (1.00, 0.22, 0.14)
CAR_DISC = (0.34, 0.35, 0.38)       # brake disc face
CAR_CALIPER = (0.78, 0.20, 0.14)    # red calipers, because of course
CAR_CARBON = (0.10, 0.105, 0.115)   # splitter, diffuser


def build_car(size=None):
    """The Sedan - a real driveable car.

    Authored in the car's own body frame: +Z out of the bonnet, +X to the
    car's left, y = 0 on the road under the tyres. Everything is metres, so
    the world matrix is only ever translate @ rotate_y.

    The body is built as PANELS, not a solid block: sill, floor, a front
    block and a rear block, and a greenhouse that is nothing but a roof and
    four pillars. That is deliberate - the cabin is hollow, so the driver is
    really in there and you can see him through the side windows. A solid
    body would swallow him alive.

    The shell does NOT include the wheels or the doors: those are separate
    assemblies (car_wheel / car_door) so they can spin and swing, and the
    live car is composed from them each frame by Sandbox._draw_car. For a
    single static car - the spawn-menu icon - use build_car_full(), which
    adds them at rest.

    `size` is accepted and ignored: every other builder takes one and
    `build()` passes it, but a car is a car - its dimensions are SIZE_CAR.
    """
    W, H, L = SIZE_CAR
    hw = W * 0.5
    p = []
    BODY, DK, TRIM = CAR_BODY, CAR_BODY_DK, CAR_TRIM
    CHROME = CAR_CHROME

    # ---- the sill -----------------------------------------------------
    # Two things here, and the difference matters: a thin FLOOR PAN at
    # shin height, which the driver's feet rest on, and a deep ROCKER
    # SKIN down the outside of it. The rocker is what closes the car from
    # the side, so the footwell behind it is never visible as a hole -
    # while a solid block of body at this height would swallow his legs.
    _box(p, (0, 0.085, -0.30), (W * 0.84, 0.09, 2.30), (0.13, 0.14, 0.16))
    for sx in (-1, 1):
        # Rocker skin: BODY colour, because a dark slab down here read as
        # a hole in the side of the car from any distance. It runs only
        # between the axles, which is what leaves both arches open.
        _box(p, (sx * (hw - 0.030), 0.285, 0.0),
             (0.085, 0.35, 2.34), BODY)
        # and the rub strip along its bottom edge
        _box(p, (sx * (hw - 0.020), 0.128, 0.0),
             (0.075, 0.070, 2.34), DK)

    # ---- flank skins: close the footwell along both outer edges -------
    # From below the beltline down, and only outside the footwell, so the
    # car is solid to look at from the side while the seats stay open.
    for sx in (-1, 1):
        # between the door's leading edge and the front arch
        _box(p, (sx * (hw - 0.026), 0.695, 0.775),
             (0.062, 0.59, 0.46), BODY)
        # and behind the rear arch, under the tail
        _box(p, (sx * (hw - 0.026), 0.695, -1.90),
             (0.062, 0.59, 0.34), BODY)

    # ---- front block: the bonnet and engine bay ------------------------
    # Its bottom edge sits above the wheel centres, which is what leaves
    # the front arch open around the tyre.
    _box(p, (0, 0.805, 1.315), (W, 0.37, 1.53), BODY)
    # The bonnet is THREE stacked plates, each shorter and lower than the
    # last, so the line falls towards the nose instead of running flat to
    # the grille. A flat slab on the front of a car this size is the one
    # thing that makes it read as a van, and no amount of lamps fixes it.
    _box(p, (0, 1.000, 1.240), (W * 0.960, 0.042, 1.34), BODY)
    _box(p, (0, 0.972, 1.760), (W * 0.945, 0.040, 0.42), BODY)
    _box(p, (0, 0.940, 1.985), (W * 0.930, 0.038, 0.30), BODY)
    # the nose, sloping down to the grille
    _box(p, (0, 0.792, L * 0.451), (W * 0.97, 0.20, 0.16), BODY)
    # a shut line down each wing, and the two bonnet vents
    for sx in (-1, 1):
        _box(p, (sx * W * 0.435, 0.960, 1.55), (0.018, 0.030, 1.02), DK)
        _box(p, (sx * W * 0.190, 0.985, 1.60), (W * 0.135, 0.026, 0.30), DK)

    # ---- rear block: the boot -----------------------------------------
    _box(p, (0, 0.805, -1.72), (W, 0.37, 0.68), BODY)
    _box(p, (0, 0.995, -1.72), (W * 0.955, 0.045, 0.64), BODY)  # boot lid
    # fire wall and rear bulkhead close the footwell front and back, so
    # nobody can see daylight through the car along its own axis
    _box(p, (0, 0.62, 0.545), (W * 0.99, 0.76, 0.055), DK)
    _box(p, (0, 0.62, -0.855), (W * 0.99, 0.76, 0.055), DK)

    # ---- rear quarters: the panel under the quarter window -------------
    for sx in (-1, 1):
        # quarter panel: from the back of the door to the rear arch
        _box(p, (sx * (hw - 0.028), 0.66, -0.835),
             (0.070, 0.78, 0.34), BODY)
        # and the haunch that closes the car behind the rear arch
        _box(p, (sx * (hw - 0.028), 0.66, -1.845),
             (0.070, 0.78, 0.37), BODY)

    # ---- greenhouse: a roof on four pillars, and not one gram more -----
    cab_w = W * 0.90
    cab_y0, roof_y = 0.96, 1.42
    cab_z1, cab_z0 = 0.68, -1.34
    # roof panel
    _box(p, (0, roof_y + 0.025, (cab_z0 + cab_z1) / 2.0),
         (cab_w, 0.05, cab_z1 - cab_z0), BODY)
    # A, B and C pillars, mirror image each side
    for sx in (-1, 1):
        _box(p, (sx * cab_w * 0.475, (cab_y0 + roof_y) / 2.0, cab_z1 - 0.05),
             (0.075, roof_y - cab_y0, 0.10), BODY)                 # A
        _box(p, (sx * cab_w * 0.475, (cab_y0 + roof_y) / 2.0, -0.87),
             (0.070, roof_y - cab_y0, 0.085), DK)                  # B
        _box(p, (sx * cab_w * 0.475, (cab_y0 + roof_y) / 2.0, cab_z0 + 0.05),
             (0.075, roof_y - cab_y0, 0.11), BODY)                 # C
        # cant rail: the roof edge along the top of the glass
        _box(p, (sx * cab_w * 0.472, roof_y - 0.03, (cab_z0 + cab_z1) / 2.0),
             (0.065, 0.075, cab_z1 - cab_z0), BODY)
        # beltline, below the glass, above the doors
        _box(p, (sx * cab_w * 0.478, cab_y0 + 0.03,
                 (cab_z0 + cab_z1) / 2.0),
             (0.055, 0.06, cab_z1 - cab_z0), DK)

    # ---- glazing: proud of the openings, and translucent ---------------
    # The alpha is what lets you see the driver through the windscreen,
    # which is most of the point of a car you can get thrown out of.
    def pane(mat):
        p.append(("quad", mat, CAR_GLASS, None, 0.58))

    # windscreen, raked back from the scuttle to the roof
    pane(m.translate((0, 1.185, cab_z1 - 0.005))
         @ m.rotate_x(-24.0) @ m.scale((cab_w * 0.90, 0.46, 1.0)))
    # rear screen, raked the other way
    pane(m.translate((0, 1.185, cab_z0 + 0.005))
         @ m.rotate_x(21.0) @ m.rotate_y(180.0)
         @ m.scale((cab_w * 0.88, 0.42, 1.0)))
    # rear quarter glass: the front side window belongs to the door
    for sx in (-1, 1):
        pane(m.translate((sx * cab_w * 0.489, 1.175, -1.10))
             @ m.rotate_y(90.0) @ m.scale((0.44, 0.36, 1.0)))

    # ---- the cabin: dash, wheel, seats, console ------------------------
    # Without these the driver's-eye view is a windscreen floating in front
    # of a bonnet, with nothing to say you are in a car at all. They are
    # also what the Jerk is sitting behind when you watch him through the
    # glass, so they have to be real geometry, not a HUD overlay.
    SEAT = (0.19, 0.20, 0.23)          # upholstery
    DASH = (0.15, 0.16, 0.19)

    # dashboard: a shelf across the whole cabin under the windscreen. It
    # has to sit BELOW the driver's eyeline (1.24) or it blocks the road.
    # The dash top lands at 0.955 with the eye at 1.24: a 0.29 m drop over
    # 0.85 m of reach, so it fills the bottom ~19 degrees of the screen and
    # the road beyond is clear. Anything taller and the shelf eats the view.
    _box(p, (0, 0.900, 0.470), (W * 0.88, 0.11, 0.32), DASH)
    _box(p, (0, 0.855, 0.415), (W * 0.86, 0.06, 0.26), DASH)
    # centre console between the seats
    _box(p, (0, 0.60, -0.28), (0.26, 0.22, 0.78), DASH)

    # two front seats: cushion and backrest, and the driver's wheel
    for sx in (-1, 1):
        _box(p, (sx * 0.34, 0.535, -0.30), (0.46, 0.13, 0.50), SEAT)
        _box(p, (sx * 0.34, 0.775, -0.60), (0.46, 0.48, 0.14), SEAT)
        # headrest, so a driver seen through the glass has something behind
        _box(p, (sx * 0.34, 1.045, -0.625), (0.28, 0.20, 0.11), SEAT)

    # ---- gear lever and handbrake, on the console ----------------------
    # Without these the interior reads as a bench with a wheel bolted to
    # it. Every car you have ever sat in has these two levers exactly
    # where your left hand and your right hand fall.
    _cyl(p, (0, 0.735, -0.245), (0.048, 0.20, 0.048), DASH)      # gaiter
    _sph(p, (0, 0.845, -0.245), (0.075, 0.062, 0.075), CAR_CHROME)  # knob
    _box(p, (0.0, 0.700, -0.470), (0.075, 0.045, 0.075), DASH)    # boot
    _cyl(p, (0.0, 0.745, -0.560), (0.038, 0.24, 0.038), DASH,
         pitch=22.0)                                             # handbrake
    _box(p, (0.0, 0.800, -0.660), (0.070, 0.055, 0.075), CAR_CHROME)

    # ---- pedals: two, angled, in the footwell ------------------------
    for px_, ped_col in ((-0.09, CAR_CHROME), (0.10, CAR_CHROME)):
        _box(p, (0.34 + px_, 0.395, 0.190), (0.085, 0.022, 0.130),
             ped_col, yaw=0.0)

    # steering wheel: a ring in the plane facing the driver, on a column
    # The ring is built in the XY plane and then tipped back toward the
    # driver, which is why each segment carries its own rotate about Z.
    # Sits at x = the driver's own centre line, y just under the eyeline.
    wheel_r = 0.165
    wheel_x, wheel_y, wheel_z = 0.34, 0.975, 0.335
    for i in range(16):
        a = i / 16.0 * math.tau
        p.append(("box",
                  m.translate((wheel_x + math.cos(a) * wheel_r,
                               wheel_y + math.sin(a) * wheel_r, wheel_z))
                  @ m.rotate_z(math.degrees(a))
                  @ m.scale((0.062, 0.028, 0.030)), DASH, None))
    _cyl(p, (wheel_x, wheel_y, wheel_z), (0.105, 0.030, 0.105), DASH,
         pitch=90.0)
    _cyl(p, (wheel_x, wheel_y - 0.10, wheel_z - 0.12), (0.048, 0.22, 0.048),
         DASH, pitch=60.0)
    # rear bench, visible through the back glass
    _box(p, (0, 0.545, -1.05), (W * 0.78, 0.13, 0.46), SEAT)
    _box(p, (0, 0.775, -1.28), (W * 0.78, 0.44, 0.13), SEAT)

    # ---- bumpers, grille, lamps, plates --------------------------------
    _box(p, (0, 0.60, L * 0.463), (W * 0.99, 0.22, 0.15), TRIM)
    _box(p, (0, 0.60, -L * 0.463), (W * 0.99, 0.22, 0.15), TRIM)
    # ---- the face: a real one, not a rectangle --------------------------
    # Grille frame, a black mesh inset, and a chrome bar across it. Then
    # two headlamp pods per side: a big projector lens in a dark housing,
    # a clear lens over it, and a thin strip of daytime running light along
    # the top edge. The lamps are the single biggest change to how the car
    # reads from the front, because they are the only part that is
    # genuinely bright.
    _box(p, (0, 0.815, L * 0.470), (W * 0.40, 0.175, 0.055), TRIM)
    _box(p, (0, 0.815, L * 0.474), (W * 0.345, 0.130, 0.035),
         (0.055, 0.06, 0.07))
    _box(p, (0, 0.815, L * 0.478), (W * 0.375, 0.030, 0.030), CAR_CHROME)
    for sx in (-1, 1):
        # A modern car's lamp units are WIDE and sit at the very corners
        # of the nose - that is what gives a front end its "face". This one
        # is a swept housing running outboard from the grille to the corner,
        # with a projector at each end of it.
        _box(p, (sx * W * 0.352, 0.862, L * 0.472), (W * 0.275, 0.115, 0.050),
             (0.055, 0.060, 0.072))
        for inner in (0.0, 1.0):
            lx = sx * W * (0.245 + 0.225 * inner)
            _cyl(p, (lx, 0.862, L * 0.478), (0.105, 0.040, 0.105),
                 CAR_LAMP_F, pitch=90.0)
            _cyl(p, (lx, 0.862, L * 0.486), (0.118, 0.020, 0.118),
                 CAR_LENS, pitch=90.0)
        # cold white running light, a thin bar right across the top of it
        _box(p, (sx * W * 0.352, 0.928, L * 0.478), (W * 0.285, 0.020, 0.020),
             CAR_DRL)
        # amber indicator at the outer corner, wrapping the wing
        _box(p, (sx * W * 0.470, 0.856, L * 0.462), (0.050, 0.070, 0.055),
             CAR_AMBER)
        # ---- tail lamps: a red bar with a clear reversing lamp under it --
        _box(p, (sx * W * 0.335, 0.865, -L * 0.468), (W * 0.215, 0.105, 0.050),
             CAR_LAMP_R)
        _box(p, (sx * W * 0.335, 0.925, -L * 0.470), (W * 0.205, 0.026, 0.040),
             (0.55, 0.10, 0.09))
        _box(p, (sx * W * 0.235, 0.795, -L * 0.470), (W * 0.075, 0.045, 0.034),
             CAR_REVERSE)
        # ---- mirrors: a real shell on a short stalk ---------------------
        _box(p, (sx * (hw + 0.055), 1.045, cab_z1 - 0.075),
             (0.135, 0.090, 0.115), BODY)
        _box(p, (sx * (hw + 0.098), 1.045, cab_z1 - 0.075),
             (0.020, 0.075, 0.085), (0.16, 0.17, 0.19))   # mirror glass
        _box(p, (sx * (hw + 0.005), 1.010, cab_z1 - 0.075),
             (0.075, 0.035, 0.055), TRIM)                  # stalk
        # ---- side detail: rub strip and a chrome window surround -------
        _box(p, (sx * (hw + 0.002), 0.700, 0.0), (0.022, 0.045, 1.92), DK)
        _box(p, (sx * (hw + 0.001), 0.955, (cab_z0 + cab_z1) / 2.0),
             (0.018, 0.022, 2.02), CAR_CHROME)
    _box(p, (0, 0.52, L * 0.472), (0.44, 0.13, 0.02), CAR_PLATE)
    _box(p, (0, 0.52, -L * 0.472), (0.44, 0.13, 0.02), CAR_PLATE)

    # ---- aero kit -------------------------------------------------------
    # A car this size with no skirts looks like it is hovering. These also
    # do real work on the layout: the splitter and diffuser give the nose
    # and tail a wider visual footprint than the cabin, which is what makes
    # the proportions read as wide and low rather than tall and narrow.
    CARBON = CAR_CARBON
    # front splitter, proud of the bumper and kicking out past the body
    _box(p, (0, 0.415, L * 0.492), (W * 1.03, 0.045, 0.20), CARBON)
    _box(p, (0, 0.445, L * 0.470), (W * 0.94, 0.055, 0.09), CARBON)
    for sx in (-1, 1):
        # canards on the corners
        _box(p, (sx * W * 0.475, 0.470, L * 0.478),
             (W * 0.10, 0.026, 0.075), CARBON, yaw=sx * 12.0)
        # side skirts, tucked under the rocker and running wheel to wheel
        _box(p, (sx * (hw - 0.012), 0.232, 0.0),
             (0.085, 0.10, 2.62), CARBON)
    # rear diffuser with three fins
    _box(p, (0, 0.375, -L * 0.484), (W * 0.94, 0.085, 0.22), CARBON)
    for i in (-1, 0, 1):
        _box(p, (i * W * 0.245, 0.345, -L * 0.492),
             (0.030, 0.13, 0.20), (0.16, 0.165, 0.175))
    # boot lip spoiler on two short pedestals
    for sx in (-1, 1):
        _box(p, (sx * W * 0.285, 1.045, -1.905), (0.065, 0.075, 0.10), CARBON)
    _box(p, (0, 1.086, -1.930), (W * 0.70, 0.036, 0.26), BODY)
    _box(p, (0, 1.086, -2.052), (W * 0.70, 0.030, 0.022), CARBON)
    # roof: a shark-fin antenna and a pair of low rails
    for sx in (-1, 1):
        _box(p, (sx * cab_w * 0.34, roof_y + 0.062, -0.95),
             (0.045, 0.038, 0.95), (0.16, 0.17, 0.19))
    # a roof spoiler over the rear screen, which breaks the boxy silhouette
    _box(p, (0, roof_y + 0.045, cab_z0 + 0.02),
         (cab_w * 0.92, 0.045, 0.16), BODY)
    _box(p, (0, roof_y + 0.078, -1.055), (0.055, 0.085, 0.175), DK)

    # ---- details: exhausts, fuel cap -----------------------------------
    # twin round tips, which is the cheapest way to look like it has a
    # bigger engine than it does
    for sx in (-1, 1):
        _cyl(p, (sx * W * 0.30, 0.400, -L * 0.492), (0.075, 0.10, 0.075),
             CAR_CHROME, pitch=90.0)
        _cyl(p, (sx * W * 0.30, 0.400, -L * 0.500), (0.052, 0.02, 0.052),
             (0.05, 0.05, 0.06), pitch=90.0)
    _cyl(p, (-hw + 0.010, 0.845, -1.45), (0.125, 0.02, 0.125), CAR_CHROME,
         roll=90.0)
    _cyl(p, (-hw + 0.014, 0.845, -1.45), (0.100, 0.024, 0.100),
         (0.12, 0.13, 0.15), roll=90.0)

    # ---- arch liners: dark wells so the tyres sit IN the body ---------
    # Without these the wheels read as discs stuck to a slab. The liner is
    # just a dark box tucked inboard of each tyre, reaching from the
    # rocker up past the top of the wheel.
    for sx in (-1, 1):
        for sz in (CAR_AXLE_Z, -CAR_AXLE_Z):
            # A liner only INSIDE the tyre's own footprint: any wider and
            # it shows past the wheel in side view as a black panel, which
            # is exactly what the arch is meant to avoid.
            _box(p, (sx * (hw - 0.150), 0.40, sz),
                 (0.055, 0.44, 0.50), (0.135, 0.142, 0.158))
            # a lip over the top of the arch, in body colour
            _box(p, (sx * (hw - 0.020), 0.795, sz),
                 (0.075, 0.075, 0.90), BODY)

    return p


def build_car_full(size=None):
    """The whole car in one static part list: shell, wheels and doors shut.

    The spawn menu and the icon baker draw a prop with one call, so they
    need the complete car rather than the fourteen separate assemblies the
    live sandbox animates. Nothing else uses this: in the world the wheels
    spin and the doors swing, so `Sandbox._draw_car` composes the parts
    itself from build_car / car_wheel / car_door.
    """
    W, H, L = SIZE_CAR
    hw = W * 0.5
    p = list(build_car())
    for sx, sz in ((1, CAR_AXLE_Z), (-1, CAR_AXLE_Z),
                   (1, -CAR_AXLE_Z), (-1, -CAR_AXLE_Z)):
        root = m.translate((sx * (hw - 0.075), CAR_WHEEL_R, sz))
        p.extend(car_wheel(root, sx))
    for sx in (-1, 1):
        p.extend(car_door(m.translate((sx * hw, CAR_DOOR_Y, CAR_DOOR_Z)), sx))
    return p


def car_wheel(root, side):
    """One tyre, its alloy rim and spokes, spun about the axle at `root`.

    The wheel is authored around y=0 with its axle along X: the `side`
    argument (+1 left, -1 right) aims the rim face out of the car, and
    the whole thing is then spun about X by the caller, which is why it
    reads as rolling rather than sliding.

    Three layers now instead of two: a tyre with a squared shoulder, a
    DISHED rim whose face sits well inside the tyre's outer edge, and a
    brake disc with a red caliper behind the spokes - so the wheel has
    depth instead of reading as a grey disc with a hole in it. The caliper
    is deliberately not spun: it is bolted to the hub carrier, so the
    caller draws it separately (see `car_caliper`).
    """
    RIM = (0.74, 0.755, 0.79)       # alloy face
    TYRE = (0.065, 0.066, 0.074)
    WELL = (0.055, 0.058, 0.070)    # shadowed barrel behind the spokes
    HUB = (0.20, 0.21, 0.235)
    R = CAR_WHEEL_R * 2.0           # tyre diameter
    out = []

    # ---- tyre ----------------------------------------------------------
    _cyl(out, (0, 0, 0), (R, 0.235, R), TYRE, roll=90.0)
    # squared-off shoulders: a slightly wider, slightly shorter ring at each
    # face, so the profile is not a rounded donut
    for sx in (-1, 1):
        _cyl(out, (sx * side * 0.106, 0, 0), (R * 0.97, 0.030, R * 0.97),
             TYRE, roll=90.0)
    # ---- barrel and dish -----------------------------------------------
    _cyl(out, (side * 0.030, 0, 0), (R * 0.66, 0.13, R * 0.66), WELL,
         roll=90.0)
    # The alloy face sits INBOARD of the tyre's outer face, which is what
    # gives a wheel depth from anything but dead side-on.
    _cyl(out, (side * 0.082, 0, 0), (R * 0.735, 0.045, R * 0.735), RIM,
         roll=90.0)
    _cyl(out, (side * 0.098, 0, 0), (R * 0.50, 0.030, R * 0.50), WELL,
         roll=90.0)
    _cyl(out, (side * 0.108, 0, 0), (0.105, 0.040, 0.105), RIM, roll=90.0)
    # ---- five spokes ----------------------------------------------------
    for i in range(5):
        a = i / 5.0 * math.tau + 0.31
        out.append(("box",
                    m.translate((side * 0.103, math.cos(a) * R * 0.20,
                                 math.sin(a) * R * 0.20))
                    @ m.rotate_x(math.degrees(a))
                    @ m.scale((0.034, 0.055, R * 0.44)), RIM, None))
    # ---- brake disc (spins with the wheel, so it belongs here) ----------
    _cyl(out, (side * 0.045, 0, 0), (R * 0.56, 0.024, R * 0.56), CAR_DISC,
         roll=90.0)
    return [(mk, root @ local, col, tex, *extra)
            for mk, local, col, tex, *extra in out]


def car_caliper(root, side, spin=0.0):
    """The brake caliper: bolted to the hub, so it does NOT spin.

    Drawn at the wheel's position but without the wheel's rotation, and
    offset round the disc to sit behind the axle like a real one. It is a
    small detail that does a disproportionate amount of work: a wheel with
    a caliper behind it reads as a wheel somebody thought about.
    """
    R = CAR_WHEEL_R * 2.0
    out = []
    # Sits just inboard of the spokes but OUTBOARD of the disc face, at the
    # trailing edge of the disc where a real one is. Anything deeper and the
    # spokes hide it completely, which is the same as not drawing it.
    out.append(("box",
                m.translate((side * 0.086, -R * 0.26, -R * 0.14))
                @ m.rotate_x(-34.0)
                @ m.scale((0.062, R * 0.34, R * 0.22)), CAR_CALIPER, None))
    return out


def car_door(root, side, broken=False):
    """One door, hinged along its leading edge at `root`.

    `root` is the hinge itself: the waistline, at the front of the door
    opening. Everything below is expressed relative to it, so the skin
    hangs downward and backwards, the window frame rises above the
    waistline, and one rotation about y swings the lot out over the road.

    The window is a FRAME with glass in it, not a panel: the driver's
    shoulder and head have to be visible through it.

    `broken` leaves the glass OUT of that frame, and scatters what is left
    of it along the bottom of the opening as a few jagged shards. A Jerk
    that has put his elbow through the driver's window leaves the car in
    exactly that state for the rest of the session.
    """
    L = SIZE_CAR[2]
    span = L * 0.27                       # front-to-back length of the door
    glass_h = 0.35
    out = []
    BODY, DK = CAR_BODY, CAR_BODY_DK

    # outer skin, waistline down to the rocker, proud of the sill
    _box(out, (side * 0.010, -0.250, -span * 0.5),
         (0.055, 0.50, span * 1.01), BODY)
    # and its rub strip along the bottom, matching the rocker's
    _box(out, (side * 0.018, -0.470, -span * 0.5),
         (0.045, 0.070, span * 1.01), DK)
    # beltline trim, and the handle just under it
    _box(out, (side * 0.022, -0.004, -span * 0.5),
         (0.035, 0.05, span * 0.99), DK)
    _box(out, (side * 0.032, -0.085, -span * 0.80),
         (0.030, 0.045, 0.18), CAR_CHROME)

    # window frame: top rail, trailing pillar, and the leading edge
    _box(out, (side * 0.012, glass_h + 0.030, -span * 0.5),
         (0.040, 0.06, span * 0.96), BODY)
    _box(out, (side * 0.012, glass_h * 0.5, -span * 0.965),
         (0.040, glass_h + 0.06, 0.075), BODY)
    _box(out, (side * 0.012, glass_h * 0.5, -0.035),
         (0.040, glass_h + 0.06, 0.070), BODY)

    # the glass itself, filling the frame - or, once it is broken, the
    # shards left standing in the bottom of the opening
    if not broken:
        out.append(("quad", m.translate((side * 0.030, glass_h * 0.5 + 0.03,
                                         -span * 0.5))
                    @ m.rotate_y(90.0)
                    @ m.scale((span * 0.86, glass_h, 1.0)),
                    CAR_GLASS, None, 0.58))
    else:
        SHARD = (0.52, 0.60, 0.68)
        # a ragged line of spikes standing in the sill, tallest in the
        # middle where the elbow went through
        import random as _random
        rng = _random.Random(7)          # same shards every rebuild
        n = 7
        for i in range(n):
            t = (i + 0.5) / n
            h = 0.035 + 0.075 * (1.0 - abs(t - 0.45) * 1.7)
            h = max(0.028, h)
            out.append(("box",
                        m.translate((side * 0.028,
                                     0.028 + h * 0.5,
                                     -span * t))
                        @ m.rotate_y(rng.uniform(-16.0, 16.0))
                        @ m.scale((0.018, h * 2.0, 0.032)),
                        SHARD, None))

    # inner card, so the door is not paper-thin when it swings
    _box(out, (side * -0.030, -0.22, -span * 0.5),
         (0.035, 0.38, span * 0.94), (0.14, 0.15, 0.17))
    # ...and the things that make a door read as a door from two metres:
    # a grab handle, a window switch pod and a speaker grille
    _box(out, (side * -0.055, -0.130, -span * 0.62),
         (0.045, 0.045, 0.30), (0.22, 0.225, 0.245))
    _box(out, (side * -0.055, -0.095, -span * 0.20),
         (0.048, 0.035, 0.14), CAR_CHROME)
    _cyl(out, (side * -0.052, -0.375, -span * 0.30),
         (0.185, 0.028, 0.185), (0.09, 0.095, 0.11), roll=90.0)
    _cyl(out, (side * -0.062, -0.375, -span * 0.30),
         (0.115, 0.020, 0.115), (0.20, 0.21, 0.225), roll=90.0)
    # hinge barrel
    _cyl(out, (side * -0.014, -0.01, 0.0), (0.042, 0.40, 0.042), CAR_TRIM)
    return [(mk, root @ local, col, tex, *extra)
            for mk, local, col, tex, *extra in out]


def car_headlight_beam(root, side, flicker=1.0, night=False):
    """One headlight beam: a long, low wedge of light on the road.

    This is not a light. The renderer has no deferred lighting pass and no
    per-object lights, and adding one for a car would make every material in
    the world pay for it. What it IS is a cheap, convincing stand-in: quads
    lying just above the road surface, fanning out from each lamp, unlit so
    they stay bright when the world around them is dark.

    It is drawn TWICE - a soft wide wedge, and a brighter narrow core down
    the middle of it. One flat wedge at one alpha reads as a faint grey
    triangle; two overlapping ones with a hot centre read as a beam, because
    that is how a real beam falls off.
    """
    W, H, L = SIZE_CAR
    hw = W * 0.5
    out = []
    near, far = 0.9, 13.0
    SEGS = 7
    # The pool is a trapezoid, not a triangle: an apex at the lamp produces a
    # visible hard point on the road right at the bumper, where a real beam
    # has already spread a little.
    for layer in (0, 1):
        # layer 0: the wide, soft spill.  layer 1: the hot core.
        near_w = 0.62 if layer == 0 else 0.34
        far_w = 3.45 if layer == 0 else 1.55
        gain = 0.42 if layer == 0 else 0.50
        y = 0.030 if layer == 0 else 0.045     # core sits a hair above
        for i in range(SEGS):
            t0 = i / SEGS
            t1 = (i + 1) / SEGS
            z0, z1 = near + (far - near) * t0, near + (far - near) * t1
            w0 = near_w + (far_w - near_w) * t0
            w1 = near_w + (far_w - near_w) * t1
            mid_z = (z0 + z1) * 0.5
            seg_w = (w0 + w1) * 0.5
            # beams are much more visible at night, which is the whole point
            # of having them; in daylight they are a bright patch of road
            scale = 1.0 if night else 0.55
            alpha = (gain * (1.0 - t0) ** 1.35 + 0.015) * flicker * scale
            out.append(("quad",
                        m.translate((side * (hw - 0.36), y, mid_z))
                        @ m.rotate_x(-90.0)
                        @ m.scale((seg_w, z1 - z0, 1.0)),
                        (1.0, 0.97, 0.86), None, alpha))
    # a bright pool right under the nose, where the beam leaves the lamp
    out.append(("quad",
                m.translate((side * (hw - 0.36), 0.050, 1.55))
                @ m.rotate_x(-90.0)
                @ m.scale((1.05, 1.5, 1.0)),
                (1.0, 0.98, 0.90), None,
                (0.50 if night else 0.26) * flicker))
    return out


def car_airbag(root, amount=1.0):
    """The steering-wheel airbag, as a soft white balloon over the column.

    `amount` is 0..1 - it snaps out fast and deflates slowly, so the caller
    passes how far through its life the bag is and gets a shape that grows
    then sags rather than a sphere that appears and vanishes.
    """
    k = max(0.0, min(1.0, float(amount)))
    if k <= 0.001:
        return []
    # inflate in the first 15%, then settle
    grow = min(1.0, k / 0.15)
    sag = 1.0 - max(0.0, (k - 0.55)) * 0.55
    r = 0.34 * grow * sag
    return [("sphere",
             m.translate((0.0, 0.16 - (1.0 - grow) * 0.18, 0.10))
             @ m.scale((r, r * 0.86, r)),
             (0.95, 0.95, 0.93), None)]


def build_hoverpad(size):
    """Hover pad: ring deck, glowing underside, floating core."""
    w, h, d = size
    p = []
    _cyl(p, (0, h * 0.62, 0), (w, h * 0.42, d), TEAL, "scifi_panel")
    _cyl(p, (0, h * 0.88, 0), (w * 0.86, h * 0.18, d * 0.86), (0.16, 0.20, 0.24))
    _cyl(p, (0, h * 0.30, 0), (w * 0.94, h * 0.22, d * 0.94), GLOW)
    _cyl(p, (0, h * 0.12, 0), (w * 0.62, h * 0.16, d * 0.62), GLOW)
    for i in range(6):
        a = i / 6 * math.tau
        _box(p, (math.cos(a) * w * 0.44, h * 0.95, math.sin(a) * d * 0.44),
             (w * 0.10, h * 0.14, d * 0.10), METAL, yaw=math.degrees(-a))
    p.append(("sphere", m.translate((0, h * 1.15, 0))
              @ m.scale((w * 0.20, w * 0.20, w * 0.20)), GLOW, None))
    return p


def build_billboard(size, texture_key="billboard_blank"):
    """Roadside billboard with two steel legs, framed textured face and lights."""
    w, h, d = size
    p = []
    # splayed steel supports and concrete feet
    for sx in (-1, 1):
        x = sx * w * 0.30
        _box(p, (x, 0.10, 0), (w * 0.10, 0.20, d * 2.6), (0.30, 0.31, 0.34))
        _box(p, (x, h * 0.40, 0), (w * 0.055, h * 0.78, d * 0.60), METAL_DARK)
        _box(p, (x, h * 0.78, 0), (w * 0.08, h * 0.06, d * 0.9), METAL)
    # deep black casing, inner trim and the front/back display faces
    _box(p, (0, h * 0.73, 0), (w, h * 0.50, d), (0.08, 0.09, 0.11))
    _box(p, (0, h * 0.73, d * 0.51), (w * 0.95, h * 0.44, d * 0.04),
         (1.0, 1.0, 1.0), texture_key, mesh="quad")
    _box(p, (0, h * 0.73, -d * 0.51), (w * 0.95, h * 0.44, d * 0.04),
         (1.0, 1.0, 1.0), texture_key, yaw=180, mesh="quad")
    # top cap and three small down-lights
    _box(p, (0, h * 0.995, 0), (w * 1.02, h * 0.035, d * 1.25), METAL_DARK)
    for x in (-w * 0.32, 0, w * 0.32):
        _box(p, (x, h * 0.965, d * 0.78), (w * 0.08, h * 0.025, d * 0.24), METAL)
        _box(p, (x, h * 0.945, d * 0.83), (w * 0.06, h * 0.012, d * 0.08), GLOW)
    return p


BUILDERS = {
    "crate": build_crate,
    "barrel": build_barrel,
    "ball": build_ball,
    "plank": build_plank,
    "cone": build_cone,
    "lamp": build_lamp,
    "bench": build_bench,
    "pillar": build_pillar,
    "ramp": build_ramp,
    "tv": build_tv,
    "cannon": build_cannon,
    "blaster": build_blaster,
    "pistol": build_pistol,
    "gravgun": build_gravgun,
    "kart": build_kart,
    "hoverpad": build_hoverpad,
    "car": build_car_full,
}


def build(kind, size):
    """Return the part list for `kind`, or None if it has no detailed model."""
    if kind.startswith("billboard_"):
        return build_billboard(size, kind)
    fn = BUILDERS.get(kind)
    return fn(size) if fn else None
