"""First-person punch hand.

The player's right fist as a viewmodel, made of THE SAME HAND the NPCs
have: the BizarRig blocky build (box palm, three flat slab fingers with
two-segment curl joints, one opposed thumb) in the same near-white skin
with the same shading tones, wound into a closed fist - wearing a black
fingerless glove (black palm/back/cuff and thumb base, bare fingers and
thumb tip).

The digit geometry is a direct port of bizarrig._arm's hand block and
bizarrig._fingers - same constants, same joint angles - re-aimed through
FRAME (rig hand space -> wrist space: digits +Z, palm -Y, thumb -X).
That map is a reflection, so the caller must draw with face culling off
(the parts are boxes; only winding would notice).

THE ARM IS ATTACHED, not a floating prop: two bare NPC arm boxes (the
same upper/forearm segments bizarrig._arm draws) run from the wrist back
to a shoulder anchored beside and slightly behind the camera, so the
limb always leaves the frame at its owner's body and never shows a
loose end in mid-air. A short two-bone solve bends the elbow down; the
shoulder drives forward as the punch extends, like a real boxer's.
"""

import math

import numpy as np

from . import mathutil as m
from .bizarrig import (
    ARM_LOWER, ARM_UPPER, ARM_W, CANON_HEIGHT, FINGER_D, FINGER_LEN,
    FINGER_SEG1, FINGER_SEG2, FINGER_W, FINGER_X, HAND_S, JOINT_OVERLAP,
    KNUCKLE1_MAX, KNUCKLE2_MAX, PALM_D, T_ARM, T_HAND, THUMB_D, THUMB_SEG1,
    THUMB_SEG2, THUMB_W,
)

# _draw_human colours parts as SKIN * tone - same skin, same tones, so the
# viewmodel hand matches the NPCs' hands exactly under the same lighting.
SKIN = (0.96, 0.96, 0.95)
SKIN_HAND = tuple(c * T_HAND for c in SKIN)
SKIN_TIP = tuple(c * T_HAND * 0.94 for c in SKIN)      # distal segments
SKIN_ARM = tuple(c * T_ARM for c in SKIN)

# black fingerless glove
GLOVE = (0.11, 0.11, 0.13)
GLOVE_EDGE = (0.06, 0.06, 0.07)

FIST_CURL = 95.0        # degrees; saturates both knuckle caps: a closed fist
VIEW_SCALE = 1.80 / CANON_HEIGHT     # the stature every NPC is drawn at

# rig hand space -> wrist space (+Z punch direction, +Y up, +X screen right,
# thumb at -X on a right hand held palm-down: back of the fist faces the eye)
FRAME = m.identity()
FRAME[:3, 0] = (1.0, 0.0, 0.0)
FRAME[:3, 1] = (0.0, 0.0, -1.0)     # rig +Y (wrist) -> -Z (back toward you)
FRAME[:3, 2] = (0.0, -1.0, 0.0)     # rig +Z (palm)  -> -Y (palm faces down)

# the player's right shoulder, in eye space (right, up, fwd): beside the
# head, low, and a touch behind the camera plane - where the body is.
SHOULDER = (0.32, -0.44, -0.06)


def _lerp(a, b, k):
    return a + (b - a) * k


def _smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def _norm(v):
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else v


class PunchHand:
    """The player's gloved right fist as a first-person viewmodel."""

    PUNCH_TIME = 0.34          # seconds for one full swing
    CONTACT = 0.42             # anim fraction at which the fist lands

    # home pose: lower-right of the view, cocked in toward the crosshair
    HOME_X, HOME_Y, HOME_Z = 0.235, -0.185, 0.38

    def __init__(self):
        self.time = 0.0
        self.parts = self._build()
        # the NPC arm bones (upper -> elbow -> forearm), stretched only if
        # the solve runs out of reach
        self.bone_up = ARM_UPPER * VIEW_SCALE
        self.bone_fore = ARM_LOWER * VIEW_SCALE
        self.w_up = ARM_W * VIEW_SCALE
        self.w_fore = ARM_W * 0.82 * VIEW_SCALE

    # ----------------------------------------------------------- geometry
    def _build(self):
        """Part list: (mesh_key, local_matrix, colour) - in rig hand space.

        A port of BizarRig's hand block with the glove painted over it:
        every box, offset and curl angle below is the NPCs', only the
        colours say "fingerless glove" instead of bare skin.
        """
        parts = []

        def add(sx, sy, sz, x, y, z, pre=None, colour=GLOVE):
            local = m.translate((x, y, z))
            if pre is not None:
                local = local @ pre
            local = local @ m.scale((sx, sy, sz))
            parts.append(("box", local, colour))

        curl = FIST_CURL
        k1 = min(curl * 0.95, KNUCKLE1_MAX)
        k2 = min(curl * 1.05, KNUCKLE2_MAX)
        sign = -1.0                        # the right hand: thumb at -X

        # black glove cuff at the wrist
        add(HAND_S * 1.14, 0.045, PALM_D * 1.3,
            0.0, HAND_S * 0.5 + 0.02, 0.0, colour=GLOVE_EDGE)

        # the palm slab - BizarRig's HAND_S cube - is the glove body
        add(HAND_S, HAND_S, PALM_D, 0.0, 0.0, 0.0, colour=GLOVE)

        # three flat fingers off the palm's far edge (bizarrig._fingers),
        # bare skin: that is what makes the glove fingerless
        for x, ln in zip(FINGER_X, FINGER_LEN):
            root = (m.translate((x, -HAND_S * 0.5 + JOINT_OVERLAP, 0.0))
                    @ m.rotate_x(-k1))
            parts.append(("box", root @ m.translate((0.0, -FINGER_SEG1 * ln * 0.5, 0.0))
                          @ m.scale((FINGER_W, FINGER_SEG1 * ln, FINGER_D)),
                          SKIN_HAND))
            mid = (root
                   @ m.translate((0.0, -FINGER_SEG1 * ln + JOINT_OVERLAP, 0.0))
                   @ m.rotate_x(-k2))
            parts.append(("box", mid @ m.translate((0.0, -FINGER_SEG2 * ln * 0.5, 0.0))
                          @ m.scale((FINGER_W * 0.94, FINGER_SEG2 * ln,
                                     FINGER_D * 0.94)),
                          SKIN_TIP))

        # opposed thumb: black at the base (the glove reaches it), bare tip
        thumb = (m.translate((HAND_S * 0.5 * sign, -HAND_S * 0.16,
                              PALM_D * 0.18))
                 @ m.rotate_z(56.0 * sign)
                 @ m.rotate_x(-34.0 - min(curl * 0.60, 55.0)))
        parts.append(("box", thumb @ m.translate((0.0, -THUMB_SEG1 * 0.5, 0.0))
                      @ m.scale((THUMB_W, THUMB_SEG1, THUMB_D)), GLOVE))
        tip = (thumb
               @ m.translate((0.0, -THUMB_SEG1 + JOINT_OVERLAP, 0.0))
               @ m.rotate_x(-min(curl * 0.80, 70.0)))
        parts.append(("box", tip @ m.translate((0.0, -THUMB_SEG2 * 0.5, 0.0))
                      @ m.scale((THUMB_W * 0.94, THUMB_SEG2, THUMB_D * 0.94)),
                      SKIN_TIP))
        return parts

    # ------------------------------------------------------------- pose
    def _pose(self, phase):
        """(dx, dy, dz, yaw, pitch) offsets from the home pose."""
        bob_y = 0.005 * math.sin(self.time * 1.8)
        bob_x = 0.004 * math.sin(self.time * 1.1)
        if phase is None:                      # idle: loose guard
            return bob_x, bob_y, 0.0, -18.0, 8.0
        if phase < 0.22:                       # wind up: pull back and cock
            k = _smooth(phase / 0.22)
            return (0.022 * k + bob_x, 0.008 * k + bob_y, -0.055 * k,
                    -18.0 + 6.0 * k, 8.0 - 3.0 * k)
        if phase < 0.46:                       # extend: snap toward the aim
            k = (phase - 0.22) / 0.24
            e = 1.0 - (1.0 - k) ** 2
            return (_lerp(0.022, -0.11, e), _lerp(0.008, 0.10, e),
                    _lerp(-0.055, 0.40, e),
                    _lerp(-12.0, -5.0, e), _lerp(5.0, 3.0, e))
        k = _smooth((phase - 0.46) / 0.54)     # recover: settle home
        return (_lerp(-0.11, 0.0, k) + bob_x, _lerp(0.10, 0.0, k) + bob_y,
                _lerp(0.40, 0.0, k),
                _lerp(-5.0, -18.0, k), _lerp(3.0, 8.0, k))

    def _shoulder(self, phase):
        """The shoulder's (dx, dy, dz) from SHOULDER: it punches too.

        Cocked back through the windup, driven forward - and a touch up
        and in - as the fist extends, exactly as a real shoulder rides a
        straight. Keeping it near the camera plane is also what guarantees
        the arm's root end never shows inside the frame.
        """
        if phase is None:
            return 0.0, 0.0, 0.0
        if phase < 0.22:
            k = _smooth(phase / 0.22)
            return 0.010 * k, 0.0, -0.030 * k
        if phase < 0.46:
            k = (phase - 0.22) / 0.24
            e = 1.0 - (1.0 - k) ** 2
            return (_lerp(0.010, -0.020, e), _lerp(0.0, 0.025, e),
                    _lerp(-0.030, 0.300, e))
        k = _smooth((phase - 0.46) / 0.54)
        return (_lerp(-0.020, 0.0, k), _lerp(0.025, 0.0, k),
                _lerp(0.300, 0.0, k))

    # ------------------------------------------------------------- draw
    def draw(self, renderer, meshes, eye, right, up, fwd, phase):
        """Draw the fist and its attached arm against the camera. `phase`
        is None at rest, otherwise 0..1 through the punch animation."""
        dx, dy, dz, yaw, pitch = self._pose(phase)
        wrist = (eye + right * (self.HOME_X + dx)
                 + up * (self.HOME_Y + dy)
                 + fwd * (self.HOME_Z + dz))
        sdx, sdy, sdz = self._shoulder(phase)
        shoulder = (eye + right * (SHOULDER[0] + sdx)
                    + up * (SHOULDER[1] + sdy)
                    + fwd * (SHOULDER[2] + sdz))

        # arm first, so the glove cuff covers the forearm's end
        self._draw_arm(renderer, meshes, shoulder, wrist)

        root = (m.identity()
                @ m.translate(wrist) @ _basis_cols(right, up, fwd)
                @ m.rotate_y(yaw) @ m.rotate_x(pitch)
                @ FRAME @ m.scale((VIEW_SCALE,) * 3))
        for key, local, colour in self.parts:
            renderer.draw(meshes.get(key, meshes["box"]), root @ local, colour)

    def _draw_arm(self, renderer, meshes, shoulder, wrist):
        """Two bare NPC arm boxes: shoulder -> elbow -> wrist."""
        l1, l2 = self.bone_up, self.bone_fore
        d_vec = wrist - shoulder
        d = float(np.linalg.norm(d_vec))
        if d < 1e-4:
            return
        if d > (l1 + l2) * 0.99:               # barely out of reach: stretch
            k = d / ((l1 + l2) * 0.99)
            l1, l2 = l1 * k, l2 * k
        u = d_vec / d
        a = (l1 * l1 - l2 * l2 + d * d) / (2.0 * d)    # shoulder -> elbow foot
        h_sq = l1 * l1 - a * a
        h = math.sqrt(h_sq) if h_sq > 0.0 else 0.0
        # elbow hangs below the shoulder-wrist line
        hint = np.array((0.0, -1.0, 0.0))
        perp = hint - u * float(np.dot(hint, u))
        if float(np.linalg.norm(perp)) < 1e-4:
            perp = np.array((1.0, 0.0, 0.0)) - u * u[0]
        perp = _norm(perp)
        elbow = shoulder + u * a + perp * h

        _bone(renderer, meshes, shoulder, elbow, self.w_up, SKIN_ARM)
        _bone(renderer, meshes, elbow, wrist, self.w_fore, SKIN_ARM)


def _bone(renderer, meshes, joint, end, width, colour):
    """One box from `joint` to `end`, NPC arm style (local -Y along the
    bone, square cross-section so forearm roll never shows)."""
    vec = end - joint
    length = float(np.linalg.norm(vec))
    if length < 1e-4:
        return
    y = -vec / length
    tmp = np.array((1.0, 0.0, 0.0)) if abs(y[0]) < 0.9 else np.array((0.0, 1.0, 0.0))
    x = _norm(np.cross(tmp, y))
    z = np.cross(x, y)      # right-handed: mirrored bases flip the shading
    basis = m.identity()
    basis[:3, 0] = x
    basis[:3, 1] = y
    basis[:3, 2] = z
    mat = (m.translate(tuple(joint)) @ basis
           @ m.translate((0.0, -length * 0.5, 0.0))
           @ m.scale((width, length, width)))
    renderer.draw(meshes.get("box", meshes["box"]), mat, colour)


def _basis_cols(x, y, z):
    out = m.identity()
    out[:3, 0] = x
    out[:3, 1] = y
    out[:3, 2] = z
    return out
