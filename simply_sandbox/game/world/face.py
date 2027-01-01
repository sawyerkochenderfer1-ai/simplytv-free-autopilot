"""Animated face geometry, plus the preserved Legacy v1 static-face path.

`FaceRig` is Legacy v2, the animated face used before the age-specific
profiles. `AgeFaceRig(version="legacy_v3")` preserves the 20261220-01 face.
Current uses `face_current.ExpressiveAgeFaceRig`: animated dark-gray lids,
more eye-shape range, and stronger whole-face response to mood, attention,
and speech.

Legacy v1 is the static `assets/normalperson.png` decal and is drawn by the
world renderer; it deliberately does not animate.

`normalperson.png` used to be pasted onto the front of the head as a flat
texture decal. A decal can only ever do one thing: sit there. Swapping it for
a second image gives you a flipbook, not a face.

So the drawing was measured instead. Every ink stroke in the 512x512 scan was
isolated as a connected component and reduced to numbers:

    component            what it is        measurement
    -------------------  ----------------  --------------------------------
    #1  552 px           left eyebrow      line, tilt +23.9 deg
    #2  543 px           right eyebrow     line, tilt -24.3 deg
    #4  2870 px          left eye outline  4 corners + inner overshoot
    #3  2870 px          right eye outline 4 corners + inner overshoot
    #5  1130 px          left pupil        0.090 x 0.211, 91% filled
    #6  1224 px          right pupil       0.094 x 0.219, 91% filled
    #7  1633 px          mouth             parabola, half-width 0.584

Those numbers are the constants below, in a face-local UV space where the
image spans -1..+1 on both axes with +Y up. The rig rebuilds each stroke from
its control points EVERY FRAME, so the strokes are not pictures of a face -
they are the face, and moving a control point moves the ink.

That is what makes it a rig rather than a sprite sheet:

    blink        the top lid descends toward the bottom lid, the side bars
                 shorten to follow it, and the pupil is squashed and clipped
    gaze         the pupils slide inside the eye frame, independently of
                 where the head is pointing
    brows        raise, lower and tilt about their own centres, so the face
                 can look surprised, neutral or annoyed
    mouth        a chain of segments sampled off a parametric curve; the
                 curvature term goes smile -> flat -> frown, and opening it
                 splits the single line into an upper and a lower lip

Nothing here is pre-baked. Every parameter is continuous, so expressions
blend into one another instead of popping between frames.

Per the concept the character still has NO nose, ears, hair or clothes.
"""

import math
from copy import deepcopy

from . import mathutil as m

# --------------------------------------------------------------- measured
# Face-local UV: -1..+1 across the original 512x512 drawing, +Y up.

# Eyebrows: (outer end, inner end). Both inner ends sit HIGHER than the
# outer ends, which is what gives the drawing its slightly quizzical look.
BROW_L = ((-0.699, 0.719), (-0.304, 0.894))
BROW_R = ((0.602, 0.715), (0.215, 0.890))
BROW_TH = 0.039

# Eye outlines. The drawing is an open quadrilateral whose inner edge
# overshoots below the bottom corner - a hand-drawn flourish that is kept
# because removing it stops the face looking like the concept.
#           top-outer          top-inner         bot-inner        bot-outer
EYE_L = {"to": (-0.707, 0.566), "ti": (-0.309, 0.672),
         "bi": (-0.336, -0.031), "bo": (-0.719, -0.043),
         "tail": (-0.332, -0.203)}
EYE_R = {"to": (0.602, 0.570), "ti": (0.203, 0.676),
         "bi": (0.230, -0.027), "bo": (0.613, -0.039),
         "tail": (0.227, -0.199)}
EYE_TH = 0.034

# Pupils: tall narrow blocks, roughly centred in each eye.
PUPIL_L = {"c": (-0.513, 0.272), "w": 0.090, "h": 0.211}
PUPIL_R = {"c": (0.411, 0.260), "w": 0.094, "h": 0.219}

# Mouth: symmetrised parabola. y = self.MOUTH_Y + self.MOUTH_RISE * t^2, t in -1..1.
MOUTH_HALF_W = 0.584
MOUTH_Y = -0.768
MOUTH_RISE = 0.253
MOUTH_TH = 0.043

INK = (0.05, 0.05, 0.06)
EYELID_DARK = (0.22, 0.23, 0.25)  # charcoal gray, distinct from the black ink

# The original AgeFaceRig profiles are preserved as Legacy v3 (the
# 20261220-01 face design). Current keeps the same age silhouettes as its
# starting point, then adds articulated dark-gray eyelids and a much wider
# expressive range. Coordinates use the same -1..+1 face-local UV space.
AGE_FACE_PROFILES = {
    "adult": {
        "brow_l": ((-0.68, 0.76), (-0.27, 0.76)),
        "brow_r": ((0.68, 0.76), (0.27, 0.76)),
        "brow_th": 0.040,
        "eye_l": {"to": (-0.72, 0.48), "ti": (-0.29, 0.49),
                  "bi": (-0.29, -0.43), "bo": (-0.69, -0.43),
                  "tail": (-0.28, -0.61)},
        "eye_r": {"to": (0.72, 0.48), "ti": (0.29, 0.49),
                  "bi": (0.29, -0.43), "bo": (0.69, -0.43),
                  "tail": (0.28, -0.61)},
        "eye_th": 0.036,
        "pupil_l": {"c": (-0.49, 0.02), "w": 0.14, "h": 0.29},
        "pupil_r": {"c": (0.49, 0.02), "w": 0.14, "h": 0.29},
        "mouth_half_w": 0.58, "mouth_y": -0.79,
        "mouth_rise": 0.018, "mouth_th": 0.043,
    },
    "teen": {
        "brow_l": ((-0.66, 0.75), (-0.27, 0.75)),
        "brow_r": ((0.66, 0.75), (0.27, 0.75)),
        "brow_th": 0.038,
        "eye_l": {"to": (-0.70, 0.46), "ti": (-0.28, 0.47),
                  "bi": (-0.29, -0.42), "bo": (-0.67, -0.42),
                  "tail": (-0.28, -0.55)},
        "eye_r": {"to": (0.70, 0.46), "ti": (0.28, 0.47),
                  "bi": (0.29, -0.42), "bo": (0.67, -0.42),
                  "tail": (0.28, -0.55)},
        "eye_th": 0.035,
        "pupil_l": {"c": (-0.48, 0.02), "w": 0.13, "h": 0.27},
        "pupil_r": {"c": (0.48, 0.02), "w": 0.13, "h": 0.27},
        "mouth_half_w": 0.51, "mouth_y": -0.79,
        "mouth_rise": 0.022, "mouth_th": 0.041,
    },
    "child": {
        "brow_l": ((-0.62, 0.72), (-0.24, 0.72)),
        "brow_r": ((0.62, 0.72), (0.24, 0.72)),
        "brow_th": 0.039,
        "eye_l": {"to": (-0.67, 0.43), "ti": (-0.25, 0.44),
                  "bi": (-0.26, -0.47), "bo": (-0.64, -0.47),
                  "tail": (-0.25, -0.57)},
        "eye_r": {"to": (0.67, 0.43), "ti": (0.25, 0.44),
                  "bi": (0.26, -0.47), "bo": (0.64, -0.47),
                  "tail": (0.25, -0.57)},
        "eye_th": 0.037,
        "pupil_l": {"c": (-0.46, -0.03), "w": 0.18, "h": 0.39},
        "pupil_r": {"c": (0.46, -0.03), "w": 0.18, "h": 0.39},
        "mouth_half_w": 0.39, "mouth_y": -0.81,
        "mouth_rise": 0.024, "mouth_th": 0.043,
    },
    "toddler": {
        "brow_l": ((-0.55, 0.68), (-0.23, 0.68)),
        "brow_r": ((0.55, 0.68), (0.23, 0.68)),
        "brow_th": 0.038,
        "eye_l": {"to": (-0.63, 0.37), "ti": (-0.23, 0.37),
                  "bi": (-0.23, -0.54), "bo": (-0.63, -0.54),
                  "tail": (-0.23, -0.54)},
        "eye_r": {"to": (0.63, 0.37), "ti": (0.23, 0.37),
                  "bi": (0.23, -0.54), "bo": (0.63, -0.54),
                  "tail": (0.23, -0.54)},
        "eye_th": 0.040,
        "pupil_l": {"c": (-0.43, -0.08), "w": 0.23, "h": 0.60},
        "pupil_r": {"c": (0.43, -0.08), "w": 0.23, "h": 0.60},
        "mouth_half_w": 0.18, "mouth_y": -0.82,
        "mouth_rise": 0.012, "mouth_th": 0.043,
    },
}


def _current_face_profiles():
    """Create the current age-shaped proportions used beneath the -03 rig."""
    profiles = deepcopy(AGE_FACE_PROFILES)
    for profile in profiles.values():
        for side in ("l", "r"):
            eye = profile[f"eye_{side}"]
            cy = sum(eye[key][1] for key in ("to", "ti", "bi", "bo")) / 4.0
            for key in ("to", "ti", "bi", "bo", "tail"):
                x, y = eye[key]
                eye[key] = (x, cy + (y - cy) * 0.70)
        for side in ("l", "r"):
            profile[f"pupil_{side}"]["h"] *= 0.78
    return profiles


CURRENT_AGE_FACE_PROFILES = _current_face_profiles()

# The mouth interior, seen through the aperture between the lips.
CAVITY = (0.10, 0.035, 0.045)   # dark, warm mouth cavity
TOOTH  = (0.93, 0.925, 0.88)
TONGUE = (0.66, 0.30, 0.34)


# ------------------------------------------------------------------ pose
class FacePose:
    """Continuous expression parameters. All default to the drawn face."""

    __slots__ = (
        "blink_l", "blink_r",
        "brow_raise_l", "brow_raise_r", "brow_tilt_l", "brow_tilt_r",
        "gaze_x", "gaze_y", "pupil_scale",
        "eye_open_l", "eye_open_r",
        "mouth_open", "mouth_smile", "mouth_width",
    )

    def __init__(self):
        self.blink_l = 0.0          # 0 open .. 1 shut
        self.blink_r = 0.0
        self.brow_raise_l = 0.0     # UV units, + is up
        self.brow_raise_r = 0.0
        self.brow_tilt_l = 0.0      # degrees, + lifts the inner end
        self.brow_tilt_r = 0.0
        self.gaze_x = 0.0           # -1..1 within the eye frame
        self.gaze_y = 0.0
        self.pupil_scale = 1.0
        self.eye_open_l = 0.0       # -1 squint .. +1 wide, per eye
        self.eye_open_r = 0.0
        self.mouth_open = 0.0       # 0 closed .. 1 wide
        self.mouth_smile = 1.0      # -1 frown .. 0 flat .. 1 as drawn
        self.mouth_width = 1.0

    def blink(self, v):
        self.blink_l = self.blink_r = v


# ------------------------------------------------------------- utilities
def _lerp2(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _rot2(p, c, deg):
    r = math.radians(deg)
    ca, sa = math.cos(r), math.sin(r)
    dx, dy = p[0] - c[0], p[1] - c[1]
    return (c[0] + dx * ca - dy * sa, c[1] + dx * sa + dy * ca)


class FaceRig:
    """Turns a FacePose into a list of (mesh_key, matrix, colour) strokes.

    Everything is emitted in the head's local space, so the caller just
    passes the head matrix straight through.
    """

    def __init__(self, head_w=0.26, head_h=0.29, head_d=0.26):
        # uv=1 maps to 0.47 of the head width, leaving a small margin so the
        # ink never wraps around the edge of the skull.
        self.sc = head_w * 0.47
        self.cy = head_h * 0.04           # nudge the whole face up slightly
        self.z = head_d * 0.5 + 0.004     # sit proud of the front plane
        self.zt = 0.012                   # ink thickness, into/out of the face

        # The mouth interior z-stack, metres proud of the face plane
        # (zf). The lips span [-0.002, +0.010], which fully encloses the
        # cavity [+0.0005, +0.0055], the tongue [+0.00425, +0.00675] and
        # the teeth [+0.00525, +0.00775]: every interior layer stays
        # behind the ink strokes, so nothing can stick out past the lips
        # at a grazing angle, and a closed mouth shows none of it.
        self.zf = head_d * 0.5
        self.z_cavity = self.zf + 0.0030
        self.z_tongue = self.zf + 0.0055
        self.z_teeth = self.zf + 0.0065
        self.t_cavity = 0.0050
        self.t_thin = 0.0025

        # The measured strokes, copied onto the instance so a subclass can
        # give a character a different FACE without a different RIG. All the
        # animation below reads these, so an override animates for free.
        self.BROW_L, self.BROW_R, self.BROW_TH = BROW_L, BROW_R, BROW_TH
        self.EYE_L, self.EYE_R, self.EYE_TH = EYE_L, EYE_R, EYE_TH
        self.PUPIL_L, self.PUPIL_R = PUPIL_L, PUPIL_R
        self.MOUTH_HALF_W, self.MOUTH_Y = MOUTH_HALF_W, MOUTH_Y
        self.MOUTH_RISE, self.MOUTH_TH = MOUTH_RISE, MOUTH_TH
        self.has_brows = True
        self.lid_color = None
        self.expressive_eyes = False

    # -------------------------------------------------------------- ink
    def _pt(self, uv):
        """Face-local UV -> head-local metres."""
        return (uv[0] * self.sc, uv[1] * self.sc + self.cy)

    def _bar(self, a, b, th, z=None):
        """A straight face stroke between two UV points."""
        ax, ay = self._pt(a)
        bx, by = self._pt(b)
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        if length < 1e-6:
            return None
        ang = math.degrees(math.atan2(dy, dx))
        t = th * self.sc
        return (m.translate(((ax + bx) * 0.5, (ay + by) * 0.5,
                             self.z if z is None else z))
                @ m.rotate_z(ang)
                @ m.scale((length + t, t, self.zt)))

    def _block(self, centre, w, h):
        """A filled ink block (used for the pupils)."""
        cx, cy = self._pt(centre)
        return (m.translate((cx, cy, self.z))
                @ m.scale((w * self.sc, h * self.sc, self.zt)))

    def _lid_panel(self, open_outer, open_inner, lid_outer, lid_inner):
        """Flat charcoal lid skin between the open eye and moving lid."""
        dx = open_inner[0] - open_outer[0]
        dy = open_inner[1] - open_outer[1]
        length = math.hypot(dx, dy)
        if length < 1e-6:
            return None
        # Unit normal pointing down into the eye, independent of eye side.
        nx, ny = dy / length, -dx / length
        if ny > 0.0:
            nx, ny = -nx, -ny
        top = ((open_outer[0] + open_inner[0]) * 0.5,
               (open_outer[1] + open_inner[1]) * 0.5)
        lid = ((lid_outer[0] + lid_inner[0]) * 0.5,
               (lid_outer[1] + lid_inner[1]) * 0.5)
        drop = (lid[0] - top[0]) * nx + (lid[1] - top[1]) * ny
        depth = abs(drop)
        if depth < 0.010:
            return None
        cx = (top[0] + lid[0]) * 0.5 * self.sc
        cy = (top[1] + lid[1]) * 0.5 * self.sc + self.cy
        angle = math.degrees(math.atan2(dy, dx))
        z = self.z + self.zt * 0.62
        return (m.translate((cx, cy, z))
                @ m.rotate_z(angle)
                @ m.scale((length * self.sc + 0.002,
                           depth * self.sc + 0.002,
                           self.zt * 0.32)))

    # ------------------------------------------------------------ build
    def build(self, head_mat, fp, detail=2):
        parts = []

        def add(local, colour=INK):
            if local is not None:
                parts.append(("box", head_mat @ local, colour))

        if self.has_brows:
            self._brows(add, fp)
        self._eye(add, self.EYE_L, self.PUPIL_L, fp.blink_l,
                  fp.brow_raise_l, fp, +1.0)
        self._eye(add, self.EYE_R, self.PUPIL_R, fp.blink_r,
                  fp.brow_raise_r, fp, -1.0)
        self._mouth(add, fp, detail, parts, head_mat)
        return parts

    # ------------------------------------------------------------ brows
    def _brows(self, add, fp):
        for spec, raise_, tilt, sign in (
                (self.BROW_L, fp.brow_raise_l, fp.brow_tilt_l, +1.0),
                (self.BROW_R, fp.brow_raise_r, fp.brow_tilt_r, -1.0)):
            outer, inner = spec
            outer = (outer[0], outer[1] + raise_)
            inner = (inner[0], inner[1] + raise_)
            # tilt about the brow's own centre; +tilt lifts the INNER end,
            # so a negative tilt is the classic angry inward slope.
            c = ((outer[0] + inner[0]) * 0.5, (outer[1] + inner[1]) * 0.5)
            outer = _rot2(outer, c, -tilt * sign)
            inner = _rot2(inner, c, -tilt * sign)
            add(self._bar(outer, inner, self.BROW_TH))

    # -------------------------------------------------------------- eyes
    def _eye(self, add, eye, pupil, blink, brow_raise, fp, sign):
        to, ti = eye["to"], eye["ti"]
        bi, bo = eye["bi"], eye["bo"]
        tail = eye["tail"]
        lid_colour = self.lid_color
        if self.expressive_eyes:
            eye_open = m.clamp(
                fp.eye_open_l if sign > 0.0 else fp.eye_open_r, -1.0, 1.0)
            # Emotion changes the whole eye aperture, not just the pupils:
            # surprise lifts the top and lowers the bottom; a squint draws
            # both lids together. The Legacy rigs leave this at their source
            # control points and keep their historic appearance.
            to = (to[0], to[1] + 0.12 * eye_open)
            ti = (ti[0], ti[1] + 0.12 * eye_open)
            bi = (bi[0], bi[1] - 0.055 * eye_open)
            bo = (bo[0], bo[1] - 0.055 * eye_open)
            tail = (tail[0], tail[1] - 0.025 * eye_open)

        # ---- fully shut: one relaxed lid and a soft charcoal crease -----
        if blink >= 0.995:
            mid = 0.5
            closed_o = _lerp2(to, bo, mid)
            closed_i = _lerp2(ti, bi, mid)
            if lid_colour is not None:
                add(self._lid_panel(to, ti, closed_o, closed_i), lid_colour)
            # a slight downward sag at the outer end sells it as relaxed
            o = (closed_o[0], closed_o[1] - 0.012)
            z = self.z + self.zt * 0.88 if lid_colour is not None else None
            add(self._bar(o, closed_i, self.EYE_TH * 1.15, z=z),
                lid_colour if lid_colour is not None else INK)
            add(self._bar(closed_i, (tail[0], closed_i[1] - 0.004),
                          self.EYE_TH, z=z),
                lid_colour if lid_colour is not None else INK)
            return

        # The lid descends toward the bottom edge. 0.86 rather than 1.0 so a
        # full blink still leaves the closed lash line slightly above the
        # lower lid, the way a real closed eye reads.
        lid = max(0.0, min(1.0, blink)) * 0.86
        to_l = _lerp2(to, bo, lid)
        ti_l = _lerp2(ti, bi, lid)
        edge_colour = lid_colour if lid_colour is not None else INK

        add(self._bar(to_l, ti_l, self.EYE_TH), edge_colour)  # upper lid
        add(self._bar(bo, bi, self.EYE_TH), edge_colour)      # lower lid
        add(self._bar(to_l, bo, self.EYE_TH))                 # outer corner
        add(self._bar(ti_l, tail, self.EYE_TH))               # inner edge

        # ---- pupil ----------------------------------------------------
        open01 = 1.0 - max(0.0, min(1.0, blink))
        if open01 > 0.02:
            cx, cy = pupil["c"]
            pw = pupil["w"] * fp.pupil_scale
            ph = pupil["h"] * fp.pupil_scale
            if self.expressive_eyes:
                cy += eye_open * 0.025

            # gaze travel is limited by how much room is left inside the frame
            span_x = (abs(ti[0] - to[0]) - pw) * 0.5
            span_y = (abs(to[1] - bo[1]) - ph) * 0.5
            cx += fp.gaze_x * max(0.0, span_x) * 0.72
            cy += fp.gaze_y * max(0.0, span_y) * 0.72

            # the closing lid crops the pupil from above
            lid_y = to_l[1] + (ti_l[1] - to_l[1]) * 0.5
            top = cy + ph * 0.5
            if top > lid_y:
                ph = max(0.0, ph - (top - lid_y))
                cy = lid_y - ph * 0.5
            if ph > 0.004:
                add(self._block((cx, cy), pw, ph))

        # Current's moving upper lid is a dark-gray skin panel, drawn in
        # front of the pupil so it visibly covers the eye as it closes.
        if lid_colour is not None:
            add(self._lid_panel(to, ti, to_l, ti_l), lid_colour)
            add(self._bar(to_l, ti_l, self.EYE_TH * 1.08,
                          z=self.z + self.zt * 0.90), lid_colour)

    # ------------------------------------------------------------- mouth
    def _mouth(self, add, fp, detail, parts=None, head_mat=None):
        segs = 14 if detail >= 2 else (9 if detail == 1 else 5)
        half = self.MOUTH_HALF_W * fp.mouth_width
        rise = self.MOUTH_RISE * fp.mouth_smile
        op = max(0.0, min(1.0, fp.mouth_open))

        def curve(t):
            return self.MOUTH_Y + rise * t * t

        # A closed mouth is one stroke. Opening it separates the line into an
        # upper and a lower lip, both bowing away from the original curve, so
        # the aperture is widest at the centre and pinches shut at the
        # corners - exactly how a real mouth opens.
        if op < 0.02:
            pts = [(t := -1.0 + 2.0 * i / segs, curve(t)) for i in range(segs + 1)]
            for i in range(segs):
                a = (pts[i][0] * half, pts[i][1])
                b = (pts[i + 1][0] * half, pts[i + 1][1])
                add(self._bar(a, b, self.MOUTH_TH))
            return

        up, lo = [], []
        for i in range(segs + 1):
            t = -1.0 + 2.0 * i / segs
            bow = (1.0 - t * t)
            y = curve(t)
            up.append((t * half, y + op * 0.105 * bow))
            lo.append((t * half, y - op * 0.165 * bow))
        for i in range(segs):
            add(self._bar(up[i], up[i + 1], self.MOUTH_TH))
            add(self._bar(lo[i], lo[i + 1], self.MOUTH_TH))

        # Behind the two lip lines there has to be a mouth. Without this
        # an open mouth shows bare head skin between the strokes.
        if parts is not None and head_mat is not None:
            self._mouth_inside(parts, head_mat, up, lo, op)

    def _mouth_inside(self, parts, head_mat, up, lo, op):
        """Cavity, teeth and tongue, layered behind the lips.

        Every layer is a chain of slightly overlapping boxes following
        the lip curves, so the interior matches the aperture whatever
        the smile, width and openness - and each box is wide and tall
        enough to tuck UNDER the lip strokes, while the z-stack keeps
        it behind them. At idle lip-parting the cavity is completely
        covered and nothing changes on screen; as the jaw drops the
        dark slit opens, teeth emerge from behind the upper and lower
        lip, and the tongue appears in the gap. This is what the
        lip-sync will animate against.
        """
        segs = len(up) - 1
        sc = self.sc

        def emit(cx_uv, cy_uv, w_uv, h_uv, ang, z, t, colour):
            if w_uv <= 0.0 or h_uv * sc < 0.0016:
                return
            parts.append(("box",
                          head_mat
                          @ m.translate((cx_uv * sc, cy_uv * sc + self.cy, z))
                          @ m.rotate_z(ang)
                          @ m.scale((w_uv * sc, h_uv * sc, t)),
                          colour))

        th = self.MOUTH_TH
        for i in range(segs):
            t0 = -1.0 + 2.0 * i / segs
            t1 = -1.0 + 2.0 * (i + 1) / segs
            tm = 0.5 * (t0 + t1)
            x0, x1 = up[i][0], up[i + 1][0]
            cx = 0.5 * (x0 + x1)
            w = abs(x1 - x0) + th * 0.9          # overlap the neighbours
            top = 0.5 * (up[i][1] + up[i + 1][1])
            bot = 0.5 * (lo[i][1] + lo[i + 1][1])
            ap = top - bot                        # local aperture, UV
            ang = math.degrees(math.atan2(up[i + 1][1] - up[i][1], x1 - x0))

            # cavity: aperture plus a lip of overlap top and bottom
            emit(cx, 0.5 * (top + bot), w, ap + th, ang,
                 self.z_cavity, self.t_cavity, CAVITY)

            # teeth hang from the lips - fully hidden behind them at a
            # small parting, emerging as the mouth opens. The middle
            # span only; teeth do not reach the corners.
            if abs(tm) <= 0.72 and ap > 0.05:
                ht = min(0.46 * ap, 0.055)
                emit(cx, top - ht * 0.5, w * 0.92, ht, ang,
                     self.z_teeth, self.t_thin, TOOTH)
                hb = ht * 0.62
                emit(cx, bot + hb * 0.5, w * 0.92, hb, ang,
                     self.z_teeth, self.t_thin, TOOTH)

        # the tongue rests on the lower lip, only once there is room
        if op > 0.30:
            mid = len(up) // 2
            y0, top0 = lo[mid][1], up[mid][1]
            ht = min(0.42 * (top0 - y0), 0.085)
            emit(0.0, y0 + ht * 0.5, up[-1][0] * 0.80, ht, 0.0,
                 self.z_tongue, self.t_thin, TONGUE)


class AgeFaceRig(FaceRig):
    """Age-specific profile with FaceRig's continuous animation.

    ``version='legacy_v3'`` keeps the exact -01 profile. The -03 Current
    renderer uses ``ExpressiveAgeFaceRig`` as its newer face design.
    """

    def __init__(self, head_w=0.26, head_h=0.29, head_d=0.26,
                 age="adult", version="current"):
        super().__init__(head_w, head_h, head_d)
        self.age = age if age in AGE_FACE_PROFILES else "adult"
        self.version = ("legacy_v3" if version == "legacy_v3" else "current")
        profiles = (AGE_FACE_PROFILES if self.version == "legacy_v3"
                    else CURRENT_AGE_FACE_PROFILES)
        profile = profiles[self.age]
        self.BROW_L = profile["brow_l"]
        self.BROW_R = profile["brow_r"]
        self.BROW_TH = profile["brow_th"]
        self.EYE_L = profile["eye_l"]
        self.EYE_R = profile["eye_r"]
        self.EYE_TH = profile["eye_th"]
        self.PUPIL_L = profile["pupil_l"]
        self.PUPIL_R = profile["pupil_r"]
        self.MOUTH_HALF_W = profile["mouth_half_w"]
        self.MOUTH_Y = profile["mouth_y"]
        self.MOUTH_RISE = profile["mouth_rise"]
        self.MOUTH_TH = profile["mouth_th"]
