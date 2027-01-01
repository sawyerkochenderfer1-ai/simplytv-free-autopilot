"""Weirdos: the odd human.

A Weirdo looks like an ordinary Human and lives an ordinary human life. Two
things set it apart:

  * its face is stuck in a permanently strange expression, and
  * when a Jerk comes near, it runs away very, VERY weirdly.

That is the whole feature. It is not a stronger Human or a weaker Jerk - it
has the same health, the same speed and the same routine as anybody else.

Everything here is a pure function of the Weirdo's personal `seed`, so:

  * two Weirdos standing together are reliably different, and
  * one Weirdo is the SAME every frame of its life - the face does not
    flicker between expressions from one tick to the next.

`face.py` is untouched: a Weirdo is an ordinary face rig held in a very
un-ordinary configuration. The one thing the stock rig cannot express is a
divergent stare (a single `gaze_x` drives both pupils), so `face_overrides`
returns per-eye values which `Sandbox._draw_face` applies when present.
"""

import math
import random

# NOTE ON THE MULTIPLIER
# ----------------------
# 65537, not one of the big Knuth-style constants. Those correlate badly on
# the small consecutive seeds NPCs actually get: with 2654435761, seeds 1-6
# produced only two distinct kinds. 65537 yields every kind inside the first
# handful of seeds and stays even over thousands. Measured, not guessed.
_MULT = 65537

FACE_KINDS = ("wall_eyed", "delighted", "lopsided", "vacant",
              "suspicious", "gurning", "furious_grin")

RUN_KINDS = ("kite", "marionette", "gallop", "swimmer", "windmill")

# Roughly one Weirdo in three wears a traffic cone, so it stays a surprise
# rather than becoming the uniform.
CONE_CHANCE = 0.34


def _rng(seed, salt):
    return random.Random(seed * _MULT + salt)


def face_kind(seed):
    r = _rng(seed, 3)
    return FACE_KINDS[r.randrange(len(FACE_KINDS))]


def run_kind(seed):
    r = _rng(seed, 29)
    return RUN_KINDS[r.randrange(len(RUN_KINDS))]


def wears_cone(seed):
    return _rng(seed, 61).random() < CONE_CHANCE


# ===================================================================== #
#  the face
# ===================================================================== #
def apply_face(f, seed, t=0.0):
    """Stamp a Weirdo's permanent expression onto FacePose `f`.

    `t` is the NPC's idle_time: it only ever adds a slow drift or tremble,
    never a change of expression.
    """
    kind = face_kind(seed)
    r = _rng(seed, 3)
    r.randrange(len(FACE_KINDS))          # keep the stream aligned

    def j(lo, hi):
        return r.uniform(lo, hi)

    if kind == "wall_eyed":
        f.pupil_scale = j(1.3, 1.7)
        f.brow_raise_l, f.brow_raise_r = j(0.18, 0.32), j(-0.22, -0.08)
        f.brow_tilt_l, f.brow_tilt_r = j(28, 44), j(-22, -8)
        f.mouth_open, f.mouth_smile = j(0.35, 0.7), j(0.7, 1.0)
        f.mouth_width = j(0.55, 0.75)

    elif kind == "delighted":
        f.pupil_scale = j(0.35, 0.55)
        raise_ = j(0.28, 0.40)
        f.brow_raise_l = f.brow_raise_r = raise_
        tilt = j(34, 46)
        f.brow_tilt_l = f.brow_tilt_r = tilt
        f.gaze_y = j(0.7, 1.0)
        f.mouth_open, f.mouth_smile = j(0.8, 1.0), 1.0
        f.mouth_width = j(1.25, 1.45)

    elif kind == "lopsided":
        shut_left = r.random() < 0.5
        f.blink_l = j(0.88, 0.97) if shut_left else 0.0
        f.blink_r = 0.0 if shut_left else j(0.88, 0.97)
        f.pupil_scale = j(1.5, 1.9)
        a, b = j(-0.22, -0.10), j(0.28, 0.42)
        ta, tb = j(-40, -26), j(36, 50)
        if shut_left:
            f.brow_raise_l, f.brow_raise_r = a, b
            f.brow_tilt_l, f.brow_tilt_r = ta, tb
        else:
            f.brow_raise_l, f.brow_raise_r = b, a
            f.brow_tilt_l, f.brow_tilt_r = tb, ta
        f.gaze_x = j(-1.0, -0.8) if shut_left else j(0.8, 1.0)
        f.mouth_smile, f.mouth_width = j(-0.7, -0.4), j(0.5, 0.65)
        f.mouth_open = j(0.2, 0.4)

    elif kind == "vacant":
        f.pupil_scale = j(0.22, 0.34)
        f.brow_raise_l, f.brow_raise_r = j(0.32, 0.42), j(0.30, 0.40)
        f.brow_tilt_l, f.brow_tilt_r = j(2, 10), j(1, 8)
        f.gaze_x, f.gaze_y = j(0.7, 1.0), j(-0.6, -0.35)
        f.mouth_open, f.mouth_smile = j(0.85, 1.0), j(-0.2, 0.1)
        f.mouth_width = j(0.42, 0.55)

    elif kind == "suspicious":
        f.blink_l, f.blink_r = j(0.55, 0.72), j(0.55, 0.72)
        f.pupil_scale = j(1.1, 1.4)
        f.brow_raise_l = f.brow_raise_r = j(-0.26, -0.16)
        f.brow_tilt_l = f.brow_tilt_r = j(-30, -18)
        f.gaze_x = j(-1.0, 1.0)
        f.mouth_smile, f.mouth_width = j(-0.5, -0.2), j(0.40, 0.52)
        f.mouth_open = j(0.0, 0.12)

    elif kind == "gurning":
        f.pupil_scale = j(1.6, 2.0)
        f.brow_raise_l, f.brow_raise_r = j(0.20, 0.34), j(0.20, 0.34)
        f.brow_tilt_l, f.brow_tilt_r = j(-14, 12), j(-14, 12)
        f.gaze_y = j(-0.3, 0.4)
        f.mouth_open, f.mouth_smile = j(0.9, 1.0), j(-1.0, -0.6)
        f.mouth_width = j(1.35, 1.5)

    else:   # furious_grin - murder above the nose, delight below it
        bias = j(-1.0, 1.0)
        tremble = math.sin(t * 9.0 + seed) * 0.35 + math.sin(t * 5.3) * 0.2
        # brow_tilt POSITIVE drops the inner ends into the angry V. (The
        # comment in face.py claims the opposite; the geometry and the
        # Jerk's own ANGRY_TILT=+42 both say positive. See below.)
        tilt = 62.0
        # The rotation alone already pushes the inner end down into the eye
        # outline, so the brow HEIGHT is solved from the tilt to hold a
        # small constant clearance. Dialling both by hand buries the brow
        # inside the eye. Fit to measurements at 40/52/64 degrees.
        lift = -0.0081 + (tilt - 40.0) * 0.00325
        f.brow_tilt_l = tilt * (1.0 + 0.10 * bias) + tremble
        f.brow_tilt_r = tilt * (1.0 - 0.10 * bias) - tremble
        f.brow_raise_l = lift + 0.012 * bias
        f.brow_raise_r = lift - 0.012 * bias
        f.blink_l = f.blink_r = 0.0
        f.pupil_scale = 0.36 + j(-0.04, 0.04)
        f.gaze_x = j(-0.05, 0.05)
        f.gaze_y = 0.10
        f.mouth_smile = 1.35
        f.mouth_width = 1.48 + j(-0.03, 0.03)
        f.mouth_open = 0.72

    return f


def face_overrides(seed, t=0.0):
    """Per-eye gaze/pupil, or None if this Weirdo does not need them.

    Only the wall-eyed and furious kinds need the two eyes to disagree;
    everything else is expressible with the stock single-gaze FacePose.
    """
    kind = face_kind(seed)
    r = _rng(seed, 97)

    if kind == "wall_eyed":
        return dict(gaze_l=-1.0, gaze_r=1.0,
                    gaze_y_l=r.uniform(0.6, 1.0),
                    gaze_y_r=r.uniform(-0.9, -0.5),
                    pupil_l=r.uniform(1.7, 2.1),
                    pupil_r=r.uniform(0.6, 0.9))

    if kind == "furious_grin":
        b = r.uniform(-1.0, 1.0)
        base = 0.36
        return dict(gaze_l=r.uniform(-0.06, 0.06),
                    gaze_r=r.uniform(-0.06, 0.06),
                    gaze_y_l=0.10 + 0.05 * b,
                    gaze_y_r=0.10 - 0.05 * b,
                    pupil_l=base * (1.0 + 0.16 * b),
                    pupil_r=base * (1.0 - 0.16 * b))

    return None


# ===================================================================== #
#  the very weird run
# ===================================================================== #
def apply_run(p, seed, phase):
    """Overwrite Pose `p` with this Weirdo's personal panic run.

    Two rules keep these from becoming a pile of clipping limbs:
      * arms are rolled OUTWARD before being raised, so they pass beside
        the skull rather than through it;
      * the stance foot stays under the hips, so nobody sinks through
        the floor.

    Sign convention, verified against the rig: NEGATIVE spine_bend leans
    FORWARD, positive leans BACK.
    """
    kind = run_kind(seed)
    r = _rng(seed, 29)
    r.randrange(len(RUN_KINDS))            # keep the stream aligned

    ph = phase * r.uniform(0.85, 1.25)     # personal tempo
    s_, c = math.sin(ph), math.cos(ph)
    s2 = math.sin(ph * 2.0)
    swing_l, swing_r = max(0.0, s_), max(0.0, -s_)

    p.finger_curl = r.uniform(2.0, 18.0)

    if kind == "kite":
        # Still leans into the absurd "kite" silhouette, but the head and
        # arms now stay in a controllable range instead of shooting behind
        # the shoulders.
        p.spine_bend = 11.0 + s2 * 3.0
        p.head_pitch = 8.0 + s2 * 4.0
        p.head_yaw = s_ * 17.0
        p.shoulder_l = [-88.0 + s_ * 18.0, 0.0, -52.0]
        p.shoulder_r = [-88.0 - s_ * 18.0, 0.0, -52.0]
        p.elbow_l = 20.0 + swing_l * 30.0
        p.elbow_r = 20.0 + swing_r * 30.0
        knee = 92.0

    elif kind == "marionette":
        p.spine_bend = -1.0
        p.head_pitch = -4.0 + s2 * 9.0
        p.head_yaw = s2 * 23.0
        p.shoulder_l = [-7.0, 0.0, -68.0 + c * 8.0]
        p.shoulder_r = [-7.0, 0.0, -68.0 - c * 8.0]
        p.elbow_l = p.elbow_r = 70.0
        p.wrist_l, p.wrist_r = s_ * 34.0, -s_ * 34.0
        knee = 98.0

    elif kind == "gallop":
        p.spine_bend = -27.0 + s2 * 5.0
        p.chest_bend = -7.0
        p.head_pitch = 19.0
        p.shoulder_l = [62.0 + s_ * 14.0, 0.0, -26.0]
        p.shoulder_r = [62.0 - s_ * 14.0, 0.0, -26.0]
        p.elbow_l = p.elbow_r = 28.0
        knee = 84.0

    elif kind == "swimmer":
        p.spine_bend = 5.0
        p.head_yaw = s_ * 28.0
        p.head_pitch = s2 * 8.0
        a = math.sin(ph * 0.5) * 132.0
        b = math.sin(ph * 0.5 + math.pi) * 132.0
        p.shoulder_l = [-a, 0.0, -44.0]
        p.shoulder_r = [-b, 0.0, -44.0]
        p.elbow_l = p.elbow_r = 18.0
        knee = 78.0

    else:   # windmill
        p.spine_bend = 7.0
        p.spine_twist = s_ * 27.0
        p.head_yaw = -s_ * 24.0
        p.head_pitch = s2 * 11.0
        a = (ph * 2.0) % math.tau
        sweep = math.degrees(math.sin(a)) * 1.1 - 28.0
        p.shoulder_l = [sweep, 0.0, -46.0]
        p.shoulder_r = [sweep, 0.0, -46.0]
        p.elbow_l = p.elbow_r = 16.0
        knee = 82.0

    knee *= r.uniform(0.90, 1.10)
    p.hip_l = [52.0 * swing_l - 5.0, 0.0, -8.0]
    p.hip_r = [52.0 * swing_r - 5.0, 0.0, 8.0]
    p.knee_l = 5.0 + swing_l * knee
    p.knee_r = 5.0 + swing_r * knee
    p.ankle_l = -19.0 * swing_l
    p.ankle_r = -19.0 * swing_r
    p.pelvis_y = abs(s_) * r.uniform(0.020, 0.038)
    p.pelvis_roll = s_ * r.uniform(5.0, 11.0)
    p.pelvis_yaw = -s_ * r.uniform(7.0, 15.0)
    return p


# ===================================================================== #
#  the cone hat
# ===================================================================== #
def cone_hat_matrix(head_matrix, head_s, seed=0):
    """Where the cone sits on the skull, in head-local space.

    Worn tipped back and slightly askew - a Weirdo would not put it on
    straight - but only slightly: at a steeper angle the square base swings
    down across the eyes and hides the face, which is the whole point of
    the character. The base is KEPT: a real traffic cone has one, and it
    reads as the brim of a dunce cap.
    """
    from . import mathutil as m
    r = _rng(seed, 131)
    kw = head_s * 1.30            # slim: a fat cone reads as a party hat
    kh = head_s * 1.95
    lean_z = -13.0 + r.uniform(-5.0, 5.0)
    lean_x = 7.0 + r.uniform(-3.0, 3.0)
    return (head_matrix
            @ m.translate((0.010, head_s * 0.52, -0.004))
            @ m.rotate_z(lean_z * 0.45)
            @ m.rotate_x(lean_x * 0.5)
            @ m.scale((kw, kh, kw)))
