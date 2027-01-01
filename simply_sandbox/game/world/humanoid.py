"""Realistic, fully-limbed humanoid.

The old NPC was a stack of unarticulated primitives - a tube per leg, a tube
per arm, a box torso. This module replaces that with a proper skeleton:

    pelvis
      spine -> chest -> neck -> head
        clavicle L/R -> upper arm -> forearm -> hand (+ 5 fingers, thumb)
      thigh L/R -> shin -> foot -> toe

Every joint is a real transform, so limbs bend at the elbow, knee and ankle
instead of pivoting rigidly from the hip and shoulder. Bones are drawn with
tapered capsules (thicker at the muscle belly, narrow at the joints) and the
joints themselves get spheres, so the surface stays continuous when a limb
folds.

Proportions follow standard artistic canon - roughly 7.5 heads tall, arm span
about equal to height, elbow at navel height, wrist at crotch height.

Per the concept, the character still has NO nose, ears, hair or clothes;
Legacy v1 pairs this rig only with the static `normalperson.png` face.
"Realistic" here means anatomy and articulation, not extra features.
"""

import math

import numpy as np

from . import mathutil as m

# ------------------------------------------------------------- proportions
# All measurements are in metres for a 1.80 m figure and are scaled by
# `height` at draw time.
CANON_HEIGHT = 1.8844   # measured height of the assembled rig

HEAD_R = 0.130              # head radius
NECK_LEN = 0.068
NECK_R = 0.062

CHEST_W, CHEST_H, CHEST_D = 0.372, 0.335, 0.222
WAIST_W, WAIST_H, WAIST_D = 0.300, 0.215, 0.198
PELVIS_W, PELVIS_H, PELVIS_D = 0.330, 0.205, 0.212

SHOULDER_Y = 1.5095          # height of the shoulder joint
SHOULDER_X = 0.183          # half the shoulder width
UPPER_ARM = 0.295
FOREARM = 0.255
HAND_LEN = 0.095

HIP_Y = 1.0095
HIP_X = 0.092
THIGH = 0.435
SHIN = 0.415
ANKLE_Y = 0.098
FOOT_LEN = 0.262
FOOT_W = 0.108

# limb thicknesses (radius at each end)
R_UPPERARM_TOP, R_UPPERARM_BOT = 0.070, 0.056
R_FOREARM_TOP, R_FOREARM_BOT = 0.058, 0.044
R_THIGH_TOP, R_THIGH_BOT = 0.104, 0.076
R_SHIN_TOP, R_SHIN_BOT = 0.076, 0.052


# Cross-sections of the trunk, bottom (hips) to top (shoulders), in a unit
# space that the rig scales into place. Each entry is
# (y, half-width, half-depth, squareness). Lofting one surface through these
# gives a seamless ribcage -> waist -> pelvis transition.
TORSO_SECTIONS = [
    (0.000, 0.400, 0.290, 0.35),   # under the hips
    (0.075, 0.470, 0.330, 0.45),   # hip / pelvic crest
    (0.180, 0.455, 0.315, 0.40),
    (0.300, 0.395, 0.285, 0.30),   # waist - narrowest point
    (0.420, 0.410, 0.300, 0.35),
    (0.560, 0.470, 0.330, 0.50),   # lower ribcage
    (0.700, 0.510, 0.345, 0.60),
    (0.840, 0.535, 0.340, 0.68),   # upper chest
    (0.940, 0.500, 0.315, 0.60),   # shoulder shelf
    (1.000, 0.400, 0.265, 0.45),   # base of the neck
]


class Pose:
    """Joint angles, in degrees, for one frame of animation."""

    __slots__ = (
        "spine_bend", "spine_twist", "chest_bend",
        "head_pitch", "head_yaw",
        "shoulder_l", "shoulder_r",          # (pitch, yaw, roll)
        "elbow_l", "elbow_r",
        "wrist_l", "wrist_r",
        "hip_l", "hip_r",                    # (pitch, yaw, roll)
        "knee_l", "knee_r",
        "ankle_l", "ankle_r",
        "pelvis_y", "pelvis_roll", "pelvis_yaw",
        "finger_curl",
        # how far each forearm is folded back toward the shoulder (0..1).
        # 0 is a straight arm; 1 brings the fist up near the shoulder, which
        # is the difference between "pushing a wheel" and "holding one".
        "arm_fold_l", "arm_fold_r",
    )

    def __init__(self):
        self.spine_bend = 0.0
        self.spine_twist = 0.0
        self.chest_bend = 0.0
        self.head_pitch = 0.0
        self.head_yaw = 0.0
        # Shoulder ROLL. Negative swings the arm outward, away from the
        # body. It used to be +6, which tucked the arms IN across the hips -
        # once the hands grew fingers those fingers passed straight through
        # the thighs on every stride. See walk_pose for the measurements.
        self.shoulder_l = [0.0, 0.0, -4.0]
        self.shoulder_r = [0.0, 0.0, -4.0]
        self.elbow_l = 0.0
        self.elbow_r = 0.0
        self.wrist_l = 0.0
        self.wrist_r = 0.0
        self.hip_l = [0.0, 0.0, 0.0]
        self.hip_r = [0.0, 0.0, 0.0]
        self.knee_l = 0.0
        self.knee_r = 0.0
        self.ankle_l = 0.0
        self.ankle_r = 0.0
        self.pelvis_y = 0.0
        self.pelvis_roll = 0.0
        self.pelvis_yaw = 0.0
        self.finger_curl = 12.0
        self.arm_fold_l = 0.0
        self.arm_fold_r = 0.0


def sit_pose(t=0.0, pose=None):
    """Seated at a steering wheel: thighs forward, knees bent, hands on rim.

    The rig's bones are rigid capsule chains, so a seated body cannot be
    made by dropping the pelvis alone - the legs would still hang straight
    down through the seat. This pose folds them properly:

        hips      swung forward ~92 deg (thighs horizontal)
        knees     flexed ~88 deg  (shins down to the pedals)
        spine     leaned back a touch, which is also where the seat back is

    The arms come forward to the wheel, and `arm_fold` (applied at draw
    time by the rig) folds the forearms back so the grip lands in front of
    the chest instead of out past the windscreen. A slow idle rock and a
    breathing chest keep it from reading as a mannequin.
    """
    p = pose or Pose()
    br = math.sin(t * 1.7)

    p.spine_bend = 7.0 + br * 1.2
    p.chest_bend = 2.0 + br * 0.8
    p.head_pitch = 1.5 - br * 0.7
    p.pelvis_y = -0.01
    p.pelvis_roll = math.sin(t * 0.55) * 0.9

    # legs: out in front, feet on the pedals
    # The knees end up around 58 degrees, not 90: the rig's feet have to
    # land on the car's floor pan about 0.50 m below the hips, and an
    # 88-degree knee put them straight through it onto the road.
    p.hip_l = [90.0, 3.0, -5.0]
    p.hip_r = [90.0, -3.0, 5.0]
    p.knee_l = 56.0
    p.knee_r = 60.0
    p.ankle_l = 10.0
    p.ankle_r = 4.0

    # arms: forward to the wheel, folded at the elbow, fists closed on it
    p.shoulder_l = [44.0 + br * 0.8, 2.0, -13.0]
    p.shoulder_r = [44.0 - br * 0.8, -2.0, -13.0]
    p.elbow_l = 8.0
    p.elbow_r = 8.0
    p.wrist_l = -10.0
    p.wrist_r = -10.0
    p.arm_fold_l = 0.62 + br * 0.01
    p.arm_fold_r = 0.62 - br * 0.01
    p.finger_curl = 74.0
    return p


def walk_pose(phase, speed01, pose=None):
    """A believable walk cycle.

    Sign conventions (model faces +Z):
        hip pitch     positive = thigh swings FORWARD
        knee          positive = heel comes UP and BACK (flexion only)
        shoulder pitch positive = arm swings FORWARD
        elbow         positive = forearm folds FORWARD

    Gait timing follows a real stride. Each leg spends ~60% of the cycle in
    stance (foot planted, leg straight, body passing over it) and ~40% in
    swing (knee folds to lift the foot clear, then the shin extends into the
    next heel strike). Keeping knee flexion near zero through stance is what
    stops the walk looking like a goofy crouch-march.
    """
    p = pose or Pose()
    s = max(0.0, min(1.0, speed01))
    if s <= 0.001:
        return p

    for side, offset in (("l", 0.0), ("r", math.pi)):
        ph = (phase + offset) % math.tau
        t = ph / math.tau                      # 0..1 through this leg's cycle

        # ---- thigh: smooth fore/aft swing --------------------------------
        thigh = math.sin(ph) * 24.0

        # ---- knee: flex only during swing --------------------------------
        # stance 0.00-0.60, swing 0.60-1.00
        if t < 0.60:
            # tiny loading flex just after heel strike, else nearly straight
            knee = 6.0 * math.sin(t / 0.60 * math.pi) ** 2
        else:
            # fold hard to clear the ground, then extend for heel strike
            u = (t - 0.60) / 0.40
            knee = math.sin(u * math.pi) ** 0.8 * 62.0
            knee *= (1.0 - 0.55 * max(0.0, (u - 0.62) / 0.38))
        knee = max(2.0, knee)

        # ---- ankle: heel strike -> flat -> toe off ------------------------
        if t < 0.12:
            ankle = -8.0 * (1.0 - t / 0.12)        # toes up at heel strike
        elif t < 0.45:
            ankle = 2.0
        elif t < 0.62:
            ankle = 16.0 * (t - 0.45) / 0.17       # push off
        else:
            u = (t - 0.62) / 0.38
            ankle = 16.0 * (1.0 - u) - 6.0 * u     # relax, toes up to clear

        getattr(p, f"hip_{side}")[0] = thigh * s
        setattr(p, f"knee_{side}", knee * s)
        setattr(p, f"ankle_{side}", ankle * s)

    # ---- pelvis: bob twice per stride, list toward the swinging leg -------
    p.pelvis_y = (-abs(math.sin(phase)) * 0.022 + 0.010) * s
    p.pelvis_roll = -math.sin(phase) * 3.2 * s
    p.pelvis_yaw = math.sin(phase) * 4.0 * s

    # ---- spine counter-rotates against the pelvis -------------------------
    p.spine_twist = -math.sin(phase) * 5.0 * s
    p.spine_bend = 2.0 * s
    p.chest_bend = -1.0 * s

    # ---- arms counter-swing against the legs ------------------------------
    sw = math.sin(phase)
    p.shoulder_l[0] = -sw * 20.0 * s
    p.shoulder_r[0] = sw * 20.0 * s
    # Arms hang OUTWARD, clear of the swinging thighs. The original +6 rolled
    # them inward over the hips; measured with oriented-box tests across the
    # whole cycle the fingers penetrated the thigh by 8.0 cm. Rolling out
    # instead clears by 2.2 cm at -8 and 4.6 cm at -10, so -10 is used for a
    # margin that survives the extra sway a fast walk adds.
    p.shoulder_l[2] = -10.0 + 1.5 * s
    p.shoulder_r[2] = -10.0 + 1.5 * s
    # elbows keep a soft bend, folding a little more on the forward swing
    p.elbow_l = (16.0 + max(0.0, -sw) * 18.0) * s + 8.0
    p.elbow_r = (16.0 + max(0.0, sw) * 18.0) * s + 8.0
    p.wrist_l = -sw * 4.0 * s
    p.wrist_r = sw * 4.0 * s

    p.head_pitch = math.sin(phase * 2.0) * 0.8 * s
    return p


def run_pose(phase, intensity, pose=None, playful=False):
    """A distinct run cycle with flight, knee drive and a forward lean.

    `phase` remains distance-driven like the walk, so faster movement speeds
    up the stride without the feet skating. `playful` keeps tag runs buoyant
    and upright; a fleeing or chasing NPC leans into the sprint instead.
    """
    p = pose or Pose()
    s = max(0.0, min(1.0, intensity))
    if s <= 0.001:
        return p

    stance = 0.45
    knee_peak = 76.0 if playful else 92.0
    hip_range = 31.0 if playful else 37.0
    for side, offset in (("l", 0.0), ("r", math.pi)):
        ph = (phase + offset) % math.tau
        t = ph / math.tau
        if t < stance:
            u = t / stance
            knee = 5.0 + 8.0 * math.sin(u * math.pi) ** 2
            ankle = -7.0 + 18.0 * u
        else:
            u = (t - stance) / (1.0 - stance)
            knee = max(2.0, math.sin(u * math.pi) ** 0.76 * knee_peak)
            ankle = 17.0 * math.sin(u * math.pi) - 10.0 * u
        setattr(p, f"hip_{side}", [math.sin(ph) * hip_range * s,
                                    0.0, 0.0])
        setattr(p, f"knee_{side}", knee * s)
        setattr(p, f"ankle_{side}", ankle * s)

    sw = math.sin(phase)
    bounce = max(0.0, math.sin(phase * 2.0))
    p.pelvis_y = (0.008 + bounce * (0.024 if playful else 0.032)) * s
    p.pelvis_roll = -sw * (3.8 if playful else 4.8) * s
    p.pelvis_yaw = sw * 5.5 * s
    p.spine_bend = -(6.0 if playful else 13.0) * s
    p.chest_bend = (1.0 if playful else 4.0) * s
    p.spine_twist = -sw * 6.5 * s

    arm_range = 34.0 if playful else 42.0
    p.shoulder_l[0] = -sw * arm_range * s
    p.shoulder_r[0] = sw * arm_range * s
    p.shoulder_l[2] = -10.0 + 1.0 * s
    p.shoulder_r[2] = -10.0 + 1.0 * s
    p.elbow_l = (30.0 + max(0.0, -sw) * 26.0) * s + 5.0
    p.elbow_r = (30.0 + max(0.0, sw) * 26.0) * s + 5.0
    p.wrist_l = -sw * 7.0 * s
    p.wrist_r = sw * 7.0 * s
    p.head_pitch = (-(3.0 if playful else 5.0)
                    + math.sin(phase * 2.0) * 1.3) * s
    p.head_yaw = math.sin(phase) * 1.6 * s
    p.finger_curl = 16.0 if playful else 24.0
    return p


def blend_pose(a, b, weight):
    """Blend two complete joint poses without snapping at a gait change."""
    k = max(0.0, min(1.0, weight))
    p = Pose()
    for name in Pose.__slots__:
        av, bv = getattr(a, name), getattr(b, name)
        if isinstance(av, (list, tuple)):
            setattr(p, name, [x + (y - x) * k for x, y in zip(av, bv)])
        else:
            setattr(p, name, av + (bv - av) * k)
    return p


def idle_pose(t, breathe=1.0, pose=None):
    """Standing idle: breath, settling weight, and small asymmetric fidgets."""
    p = pose or Pose()
    breath = math.sin(t * 1.55 + 0.15) * breathe
    weight = math.sin(t * 0.63 + 0.9)
    settle = math.sin(t * 0.91 + 2.0)

    # The ribcage rises on the inhale while the head subtly counterbalances;
    # a much slower hip shift prevents the rest of the body from feeling
    # mechanically locked to the breathing rhythm.
    p.spine_bend = 1.4 + breath * 0.95 + weight * 0.35
    p.chest_bend = breath * 1.10 + math.sin(t * 0.47) * 0.35
    p.spine_twist = math.sin(t * 0.37 + 0.5) * 1.0 + settle * 0.35
    p.head_pitch = -breath * 0.72 + math.sin(t * 0.74 + 1.7) * 0.45
    p.head_yaw = math.sin(t * 0.41 + 0.3) * 1.8
    p.pelvis_y = breath * 0.005 + max(0.0, weight) * 0.003
    p.pelvis_roll = weight * 1.8
    p.pelvis_yaw = math.sin(t * 0.36 + 1.1) * 1.2

    # Each arm settles on its own timing. The elbows stay soft, wrists relax,
    # and the hands make tiny adjustments instead of holding a frozen pose.
    sway = math.sin(t * 0.70 + 0.2) * 2.0
    p.shoulder_l[0] = sway * 0.45 + math.sin(t * 0.52) * 0.8
    p.shoulder_r[0] = -sway * 0.40 + math.sin(t * 0.57 + 1.4) * 0.7
    p.shoulder_l[1] = math.sin(t * 0.43 + 0.8) * 1.2
    p.shoulder_r[1] = -math.sin(t * 0.39 + 0.2) * 1.0
    p.shoulder_l[2] = -9.0 + breath * 0.65
    p.shoulder_r[2] = -9.0 + math.sin(t * 1.6 + 1.1) * 0.6
    p.elbow_l = 11.5 + breath * 1.5 + max(0.0, settle) * 1.4
    p.elbow_r = 12.0 + math.sin(t * 1.4 + 1.0) * 1.3
    p.wrist_l = math.sin(t * 0.8 + 0.4) * 1.4
    p.wrist_r = math.sin(t * 0.73 + 2.1) * 1.5

    p.hip_l[0] = 1.0 + weight * 1.2
    p.hip_r[0] = -1.0 - weight * 0.7
    p.hip_l[2] = -0.5 + weight * 0.5
    p.hip_r[2] = 0.5 - weight * 0.4
    p.knee_l = 3.0 + max(0.0, weight) * 2.0
    p.knee_r = 4.0 + max(0.0, -weight) * 1.5
    p.ankle_l = math.sin(t * 0.58 + 1.2) * 0.6
    p.ankle_r = math.sin(t * 0.62 + 0.1) * 0.55
    p.finger_curl = 15.0 + breath * 2.0 + max(0.0, settle) * 1.2
    return p


class HumanoidRig:
    """Builds the world matrices for every body part from a Pose.

    Returns a flat list of (mesh_key, matrix, colour_scale) so the caller can
    draw them without knowing anything about the skeleton.
    """

    def __init__(self, height=1.80):
        self.scale = height / CANON_HEIGHT
        self.HEAD_S = HEAD_R * 2.0
        self.head_size = (HEAD_R * 2.0, HEAD_R * 2.20, HEAD_R * 2.06)
        self.CHEST_W, self.CHEST_H, self.CHEST_D = CHEST_W, CHEST_H, CHEST_D
        self.head_matrix = m.identity()
        self.head_radius = HEAD_R * self.scale
        self.joints = {}
        self.regions = []

    # ------------------------------------------------------------------ #
    def build(self, root, pose, detail=2):
        """`root` places the figure in the world (translate @ rotate_y)."""
        s = self.scale
        parts = []
        self.joints = {}
        self.regions = []

        def add(mesh, mat, tone=1.0, region=None):
            parts.append((mesh, mat, tone))
            self.regions.append(region)

        S = m.scale((s, s, s))
        base = root @ S

        # ---------------- pelvis / spine ------------------------------- #
        pelvis = (base
                  @ m.translate((0.0, HIP_Y + pose.pelvis_y, 0.0))
                  @ m.rotate_y(pose.pelvis_yaw)
                  @ m.rotate_z(pose.pelvis_roll))

        # --- trunk -----------------------------------------------------
        # One lofted surface from hips to shoulders. Because it is a single
        # mesh there is no seam or hollow anywhere along the body, and the
        # shading runs smoothly across the whole trunk.
        TRUNK_BOTTOM = -PELVIS_H * 0.62
        TRUNK_TOP = WAIST_H * 0.80 + CHEST_H * 0.86
        trunk_h = TRUNK_TOP - TRUNK_BOTTOM

        spine = (pelvis
                 @ m.translate((0.0, TRUNK_BOTTOM, 0.0))
                 @ m.rotate_x(-pose.spine_bend * 0.22)
                 @ m.rotate_y(pose.spine_twist * 0.5))
        # the loft spans y 0..1 (bottom-anchored), so no re-centring is
        # needed: scaling by trunk_h grows it upward from the hips.
        add("torso", spine
            @ m.scale((CHEST_W * 1.02, trunk_h, CHEST_D * 1.06)),
            region="chest")

        # frames the arms/head still hang from
        waist = (pelvis
                 @ m.translate((0.0, PELVIS_H * 0.30, 0.0))
                 @ m.rotate_x(-pose.spine_bend * 0.45)
                 @ m.rotate_y(pose.spine_twist * 0.5))
        chest = (waist
                 @ m.translate((0.0, WAIST_H * 0.80, 0.0))
                 @ m.rotate_x(-pose.chest_bend * 0.6)
                 @ m.rotate_y(pose.spine_twist * 0.5))

        # shoulder yoke fills the gap between the deltoids
        add("capsule_x",
            chest @ m.translate((0.0, CHEST_H * 0.80, 0.0))
            @ m.scale((SHOULDER_X * 2.0, 0.062, 0.062)),
            region="chest")

        # ---------------- neck + head ---------------------------------- #
        # head yaw is negated for the same reason as in bizarrig.py: the
        # figure is rooted with rotate_y(90 - yaw), so +head_yaw would
        # otherwise turn the head away from the target.
        neck = (chest
                @ m.translate((0.0, CHEST_H * 0.92, 0.0))
                @ m.rotate_y(-pose.head_yaw * 0.35)
                @ m.rotate_x(-pose.head_pitch * 0.4))
        add("capsule", neck @ m.translate((0.0, NECK_LEN * 0.5, 0.0))
            @ m.scale((NECK_R * 2.0, NECK_LEN + NECK_R, NECK_R * 2.0)))

        head_pivot = (neck
                      @ m.translate((0.0, NECK_LEN, 0.0))
                      @ m.rotate_y(-pose.head_yaw * 0.65)
                      @ m.rotate_x(-pose.head_pitch * 0.6))
        head = head_pivot @ m.translate((0.0, HEAD_R * 0.94, 0.0))
        # slightly ovoid skull, a touch deeper than wide
        head_mat = head @ m.scale((HEAD_R * 2.0, HEAD_R * 2.20, HEAD_R * 2.06))
        add("sphere", head_mat)
        # jaw/chin mass so the head is not a bare ball
        add("sphere", head @ m.translate((0.0, -HEAD_R * 0.62, HEAD_R * 0.16))
            @ m.scale((HEAD_R * 1.52, HEAD_R * 1.00, HEAD_R * 1.62)))

        self.head_matrix = head
        self.head_radius = HEAD_R * s
        self.joints.update({"pelvis": pelvis, "chest": chest, "head": head})

        # ---------------- arms ----------------------------------------- #
        for side, sign in (("l", 1.0), ("r", -1.0)):
            sh = getattr(pose, f"shoulder_{side}")
            elbow = getattr(pose, f"elbow_{side}")
            wrist = getattr(pose, f"wrist_{side}")

            clav = (chest
                    @ m.translate((SHOULDER_X * 0.42 * sign, CHEST_H * 0.78, 0.0)))
            add("sphere", clav @ m.translate((SHOULDER_X * 0.30 * sign, 0, 0))
                @ m.scale((0.088, 0.082, 0.088)), 1.0, region="upperarm")

            shoulder = (chest
                        @ m.translate((SHOULDER_X * sign, SHOULDER_Y - HIP_Y
                                       - PELVIS_H * 0.52 - WAIST_H * 0.86, 0.0))
                        @ m.rotate_z(-sh[2] * sign)
                        @ m.rotate_y(sh[1] * sign)
                        @ m.rotate_x(-sh[0]))   # +pitch = swing forward

            add("sphere", shoulder @ m.scale((0.098, 0.098, 0.098)),
                region="upperarm")
            add("capsule",
                shoulder @ m.translate((0.0, -UPPER_ARM * 0.5, 0.0))
                @ m.scale((R_UPPERARM_TOP * 2.0, UPPER_ARM, R_UPPERARM_TOP * 2.0)),
                1.0, region="upperarm")

            # elbow flexes FORWARD: rotate_x(-e) sends the tip to +Z, in
            # front of a model that faces +Z. Using +e bent it backwards.
            # `arm_fold` folds the forearm back toward the shoulder on top
            # of that, and the wrist comes with it - used by sit_pose so a
            # driver's hands land on the wheel instead of past the bonnet.
            fold = getattr(pose, f"arm_fold_{side}", 0.0)
            elbow_j = shoulder @ m.translate((0.0, -UPPER_ARM, 0.0)) \
                @ m.rotate_x(-(elbow + fold * 104.0))
            add("sphere", elbow_j @ m.scale((0.062, 0.062, 0.062)),
                region="upperarm")
            add("capsule",
                elbow_j @ m.translate((0.0, -FOREARM * 0.5, 0.0))
                @ m.scale((R_FOREARM_TOP * 2.0, FOREARM, R_FOREARM_TOP * 2.0)))

            wrist_j = elbow_j @ m.translate((0.0, -FOREARM, 0.0)) \
                @ m.rotate_x(wrist * 0.5) @ m.rotate_z(-wrist * 0.4 * sign)
            add("sphere", wrist_j @ m.scale((0.044, 0.044, 0.044)))

            # palm
            palm = wrist_j @ m.translate((0.0, -HAND_LEN * 0.42, 0.0))
            self.joints[f"hand_{side}"] = palm
            add("rbox", palm @ m.scale((0.048, HAND_LEN * 0.86, 0.082)),
                region="hand")

            if detail >= 1:
                self._add_fingers(add, palm, sign, pose.finger_curl, detail)

        # ---------------- legs ------------------------------------------ #
        for side, sign in (("l", 1.0), ("r", -1.0)):
            hip = getattr(pose, f"hip_{side}")
            knee = getattr(pose, f"knee_{side}")
            ankle = getattr(pose, f"ankle_{side}")

            hip_j = (pelvis
                     @ m.translate((HIP_X * sign, -PELVIS_H * 0.30, 0.0))
                     @ m.rotate_z(-hip[2] * sign)
                     @ m.rotate_y(hip[1] * sign)
                     @ m.rotate_x(-hip[0]))   # +pitch = swing forward

            add("sphere", hip_j @ m.scale((0.108, 0.104, 0.108)),
                region="thigh")
            add("capsule",
                hip_j @ m.translate((0.0, -THIGH * 0.5, 0.0))
                @ m.scale((R_THIGH_TOP * 2.0, THIGH, R_THIGH_TOP * 2.0)),
                region="thigh")

            # knee flexes BACKWARD: rotate_x(+k) sends the tip to -Z, which
            # is behind a model that faces +Z. Using -k hyperextended the leg.
            knee_j = hip_j @ m.translate((0.0, -THIGH, 0.0)) @ m.rotate_x(knee)
            add("sphere", knee_j @ m.scale((0.078, 0.076, 0.080)),
                region="shin")
            add("capsule",
                knee_j @ m.translate((0.0, -SHIN * 0.5, 0.0))
                @ m.scale((R_SHIN_TOP * 2.0, SHIN, R_SHIN_TOP * 2.0)),
                region="shin")

            ankle_j = knee_j @ m.translate((0.0, -SHIN, 0.0)) @ m.rotate_x(-ankle)
            add("sphere", ankle_j @ m.scale((0.052, 0.052, 0.052)),
                region="foot")

            # foot: heel block + forefoot + toe, so it reads as a real foot
            # foot: heel ball behind the ankle, sole slab running forward,
            # slightly tapered toe box. Sits flat on the floor.
            # foot: heel ball behind the ankle, sole slab running forward,
            # tapered toe box. The sole sits on y=0 when standing.
            sole = 0.036
            foot = ankle_j @ m.translate((0.0, -ANKLE_Y + sole, 0.0))
            add("rbox", foot @ m.translate((0.0, 0.0, FOOT_LEN * 0.14))
                @ m.scale((FOOT_W * 1.06, sole * 2.0, FOOT_LEN * 0.88)),
                region="foot")
            add("rbox", foot @ m.translate((0.0, -0.004, FOOT_LEN * 0.44))
                @ m.scale((FOOT_W * 0.95, sole * 1.5, FOOT_LEN * 0.36)),
                region="foot")
            add("sphere", foot @ m.translate((0.0, 0.014, -FOOT_LEN * 0.24))
                @ m.scale((FOOT_W * 1.04, 0.092, 0.100)), region="foot")

        return parts

    # ------------------------------------------------------------------ #
    def _add_fingers(self, add, palm, sign, curl, detail):
        """Four fingers plus an opposed thumb, each with two segments."""
        seg = 0.030
        spread = (-0.018, -0.006, 0.006, 0.018)
        lengths = (0.86, 1.0, 0.96, 0.78)      # index..little

        for i, (z, ln) in enumerate(zip(spread, lengths)):
            root = (palm
                    @ m.translate((0.0, -0.042, z * 2.4))
                    @ m.rotate_x(curl * 0.9))
            add("capsule", root @ m.translate((0.0, -seg * ln * 0.5, 0.0))
                @ m.scale((0.019, seg * ln, 0.019)))

            if detail >= 2:
                mid = root @ m.translate((0.0, -seg * ln, 0.0)) \
                    @ m.rotate_x(curl * 1.15)
                add("capsule", mid @ m.translate((0.0, -seg * ln * 0.42, 0.0))
                    @ m.scale((0.016, seg * ln * 0.84, 0.016)))

        thumb = (palm
                 @ m.translate((0.006 * sign, -0.006, -0.040))
                 @ m.rotate_z(52.0 * sign)
                 @ m.rotate_x(curl * 0.5))
        add("capsule", thumb @ m.translate((0.0, -0.024, 0.0))
            @ m.scale((0.022, 0.050, 0.022)))
        if detail >= 2:
            tip = thumb @ m.translate((0.0, -0.048, 0.0)) @ m.rotate_x(curl * 0.7)
            add("capsule", tip @ m.translate((0.0, -0.018, 0.0))
                @ m.scale((0.019, 0.040, 0.019)))
