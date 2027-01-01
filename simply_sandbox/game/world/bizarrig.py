"""The Survive Bizar player model, ported to Simply Sandbox.

Survive Bizar drew its characters with `draw_humanoid(spec, pose, face_tex)` -
a blocky, readable rig assembled from axis-aligned cubes:

    pelvis
      chest (lower + upper slab)
        neck -> head
        arm L/R : upper -> elbow -> lower -> hand
      leg L/R  : upper -> knee  -> lower -> shoe

This module reproduces that build with the same proportions, the same joint
order and the same silhouette, but expressed as matrices for Simply Sandbox's
shader pipeline instead of immediate-mode `glPushMatrix` calls.

Three things had to change on the way across:

1.  NO CLOTHES. Survive Bizar's spec carries per-garment colours - `c_chest`,
    `c_leg`, `c_shoe`, `c_sleeve`. Simply Sandbox's character has no clothes
    and white skin, so every part is skin-toned and the shoe blocks are kept
    only as the shape of a bare foot. The `tone` channel supplies the faint
    shading that stops the silhouette flattening out.

2.  HEIGHT. The original rig measures 2.06 m from sole to crown. It is scaled
    to whatever height the caller asks for (1.80 m here), measured rather than
    guessed - see CANON_HEIGHT.

3.  POSE COMPATIBILITY. It consumes the existing `Pose` object, so the walk
    cycle, the idle breathing and the head-tracking in entities.py all drive
    it unchanged. Survive Bizar's flat `(swing, bend)` tuples map onto the
    richer joint set: hip/shoulder pitch, knee, elbow, ankle, wrist.

Sign conventions are inherited from humanoid.py and must not be "fixed":
the model faces +Z, so rotate_x(+angle) swings a downward-pointing bone
BACKWARD. Hence hip/shoulder pitch uses rotate_x(-pitch), knee uses
rotate_x(+knee), elbow and ankle use rotate_x(-angle).
"""

from . import mathutil as m

# ---------------------------------------------------- ported proportions
# Survive Bizar PLAYER_SPEC, metres, before height normalisation.
PELVIS_W, PELVIS_H, PELVIS_D = 0.46, 0.20, 0.26
CHEST_W, CHEST_H, CHEST_D = 0.56, 0.52, 0.28
NECK_H = 0.07
HEAD_S = 0.26                  # head cube is HEAD_S wide, HEAD_S*1.12 tall

ARM_W = 0.14
ARM_UPPER = 0.40
ARM_LOWER = 0.36
HAND_S = 0.17
PALM_D = HAND_S * 0.72

# ------------------------------------------------------------------ hand
# Three block fingers on the end of the palm plus one opposed thumb on the
# side, in the blocky style of Peter Dunbar from Your Boyfriend: long, flat,
# slab-like digits rather than tapered tubes. Every part is a box.
#
# Each finger occupies exactly a third of the palm's width. Three thirds tile
# the palm edge to edge with NO gap, so the pitch is the true third and the
# drawn width is 94% of it - that leaves a hairline seam so the fingers read
# as three digits instead of fusing into one slab.
FINGER_PITCH = HAND_S / 3.0                  # 33.3% of the palm
FINGER_W = FINGER_PITCH * 0.94               # drawn width, leaves a seam
FINGER_D = PALM_D * 0.48                     # flat: depth well under the palm's
FINGER_X = (-FINGER_PITCH, 0.0, FINGER_PITCH)
FINGER_LEN = (0.94, 1.00, 0.88)              # middle finger longest
FINGER_SEG1 = 0.100                          # proximal segment
FINGER_SEG2 = 0.076                          # distal segment

THUMB_W = FINGER_PITCH * 1.06                # a touch chunkier than a finger
THUMB_D = PALM_D * 0.50
THUMB_SEG1 = 0.086
THUMB_SEG2 = 0.062

# Real knuckles stop near 90 degrees, and a box hinged end-to-end opens a
# wedge gap equal to its bend angle. Unclamped, a curl of 95 drove the second
# joint to 119 degrees and the finger visibly came apart, so both joints are
# capped and consecutive segments overlap slightly at the pivot.
KNUCKLE1_MAX = 88.0
KNUCKLE2_MAX = 92.0
JOINT_OVERLAP = 0.010

LEG_W = 0.19
LEG_UPPER = 0.42
LEG_LOWER = 0.42

# spec_hip_height() from the original
HIP_Y = LEG_UPPER + LEG_LOWER + 0.14 + PELVIS_H * 0.5      # 1.08

# Crown height above the floor, derived exactly as the original stacked it:
#   torso origin = HIP_Y + PELVIS_H/2
#   head centre  = torso origin + CHEST_H + NECK_H + HEAD_S*0.55
#   crown        = head centre + HEAD_S*1.12/2
_TORSO_Y = HIP_Y + PELVIS_H * 0.5
_HEAD_CY = _TORSO_Y + CHEST_H + NECK_H + HEAD_S * 0.55
CANON_HEIGHT = _HEAD_CY + HEAD_S * 1.12 * 0.5              # 2.0586

# Shading tones. Skin is one colour; these keep adjacent blocks from merging
# into a single flat mass under soft lighting.
T_PELVIS = 0.94
T_CHEST = 1.0
T_MIDRIFF = 0.96
T_NECK = 0.92
T_HEAD = 1.0
T_ARM = 0.97
T_HAND = 0.90
T_LEG = 0.95
T_FOOT = 0.88


class BizarRig:
    """Builds world matrices for the ported Survive Bizar player model.

    Drop-in replacement for HumanoidRig: same `build(root, pose, detail)`
    signature, same `head_matrix` / `head_radius` attributes.
    """

    # ------------------------------------------------------------------ #
    #  age profiles
    # ------------------------------------------------------------------ #
    # A child is NOT a shrunken adult. Scaling the adult figure down keeps
    # its 7.07-head ratio and just yields a very small grown-up, which is
    # the classic mistake. Real proportions shift with age: the head keeps
    # more of its size while the legs lose the most, so hip height falls
    # from 52.5% of stature to about 45%.
    #
    # Each profile gives a stature and how many head-heights tall the figure
    # is; everything else is derived so the numbers stay readable and the
    # figure always closes exactly on its stated stature.
    #
    # The head's 1.12 height:width aspect is IDENTICAL in every profile.
    # face.py lays its strokes out in head-local UV space and was authored
    # for that aspect - changing it would distort every expression.
    AGES = {
        # name        stature  heads  hip%   chest_w chest_d  arm_w  leg_w
        "adult":    (1.8000,  7.07,  0.525,  0.560,  0.280,  0.140, 0.190),
        "teen":     (1.4500,  6.50,  0.495,  0.400,  0.212,  0.108, 0.148),
        "child":    (1.2200,  6.00,  0.470,  0.330,  0.180,  0.092, 0.126),
        "toddler":  (0.9800,  5.00,  0.445,  0.285,  0.160,  0.082, 0.112),
    }

    def __init__(self, height=1.80, age="adult"):
        self.age = age if age in self.AGES else "adult"
        if self.age == "adult":
            # Unchanged path: the adult keeps the exact ported constants and
            # the original height-normalising scale, so nothing about the
            # existing model shifts by even a float.
            self._adult_constants()
            self.scale = height / CANON_HEIGHT
        else:
            self._age_constants(self.age)
            # constants are already in metres for that stature
            self.scale = 1.0
        # Joint matrices published after each build() so callers can hang
        # things off the skeleton - a police cap on the head, a vest on the
        # chest, a pistol in the hand. Nothing in the rig itself reads them;
        # they exist purely so attachments track the animation for free.
        self.joints = {}
        self.head_matrix = m.identity()
        self.head_radius = self.HEAD_S * 0.5 * self.scale
        # the face rig needs the head's box dimensions, not a radius
        self.head_size = (self.HEAD_S, self.HEAD_S * 1.12, self.HEAD_S)

    # ------------------------------------------------------------------ #
    def _adult_constants(self):
        """The ported Survive Bizar spec, verbatim."""
        self.PELVIS_W, self.PELVIS_H, self.PELVIS_D = PELVIS_W, PELVIS_H, PELVIS_D
        self.CHEST_W, self.CHEST_H, self.CHEST_D = CHEST_W, CHEST_H, CHEST_D
        self.NECK_H = NECK_H
        self.HEAD_S = HEAD_S
        self.ARM_W, self.ARM_UPPER, self.ARM_LOWER = ARM_W, ARM_UPPER, ARM_LOWER
        self.HAND_S, self.PALM_D = HAND_S, PALM_D
        self.LEG_W, self.LEG_UPPER, self.LEG_LOWER = LEG_W, LEG_UPPER, LEG_LOWER
        self.HIP_Y = HIP_Y
        self.FINGER_PITCH, self.FINGER_W = FINGER_PITCH, FINGER_W
        self.FINGER_D, self.FINGER_X = FINGER_D, FINGER_X
        self.FINGER_SEG1, self.FINGER_SEG2 = FINGER_SEG1, FINGER_SEG2
        self.THUMB_W, self.THUMB_D = THUMB_W, THUMB_D
        self.THUMB_SEG1, self.THUMB_SEG2 = THUMB_SEG1, THUMB_SEG2
        self.JOINT_OVERLAP = JOINT_OVERLAP

    def _age_constants(self, age):
        """Derive a full constant set for a younger figure, in metres."""
        stature, heads, hip_frac, chest_w, chest_d, arm_w, leg_w = \
            self.AGES[age]

        head_h = stature / heads
        self.HEAD_S = head_h / 1.12          # aspect preserved, see AGES
        self.CHEST_W, self.CHEST_D = chest_w, chest_d
        self.ARM_W, self.LEG_W = arm_w, leg_w

        self.PELVIS_D = chest_d * 0.945
        self.PELVIS_W = chest_w * 0.905
        self.PELVIS_H = self.PELVIS_D * 0.77
        self.NECK_H = stature * 0.0345
        foot_h = stature * 0.0605

        hip_y = hip_frac * stature
        self.HIP_Y = hip_y
        legs = hip_y - foot_h - self.PELVIS_H * 0.5
        self.LEG_UPPER = self.LEG_LOWER = legs * 0.5

        # chest height is whatever closes the stack exactly on `stature`
        torso_y = hip_y + self.PELVIS_H * 0.5
        self.CHEST_H = (stature - torso_y - self.NECK_H
                        - self.HEAD_S * 0.55 - self.HEAD_S * 1.12 * 0.5)

        self.ARM_UPPER = stature * 0.170
        self.ARM_LOWER = stature * 0.153
        # Hands stay proportionally LARGE on a young figure - shrinking them
        # with the arm makes the child read as a doll rather than a person.
        self.HAND_S = stature * 0.0918
        self.PALM_D = self.HAND_S * 0.72

        self.FINGER_PITCH = self.HAND_S / 3.0
        self.FINGER_W = self.FINGER_PITCH * 0.94
        self.FINGER_D = self.PALM_D * 0.48
        self.FINGER_X = (-self.FINGER_PITCH, 0.0, self.FINGER_PITCH)
        self.FINGER_SEG1 = self.HAND_S * 0.59
        self.FINGER_SEG2 = self.HAND_S * 0.45
        self.THUMB_W = self.FINGER_PITCH * 1.06
        self.THUMB_D = self.PALM_D * 0.50
        self.THUMB_SEG1 = self.HAND_S * 0.51
        self.THUMB_SEG2 = self.HAND_S * 0.37
        self.JOINT_OVERLAP = JOINT_OVERLAP * (stature / 1.80)

    # ------------------------------------------------------------------ #
    def build(self, root, pose, detail=2):
        s = self.scale
        parts = []

        # Parts are tagged with the body region they belong to. Clothing is
        # then applied by RECOLOURING these parts rather than by drawing a
        # second shell over them - overlapping shells z-fight into diagonal
        # hatching as soon as the figure is more than a few metres away, and
        # no amount of margin fixes it on a software rasteriser.
        self.regions = []

        def add(mesh, mat, tone=1.0, region=None):
            parts.append((mesh, mat, tone))
            self.regions.append(region)

        base = root @ m.scale((s, s, s))

        # ------------------------------------------------- pelvis / hips
        pelvis = (base
                  @ m.translate((0.0, self.HIP_Y + pose.pelvis_y, 0.0))
                  @ m.rotate_y(pose.pelvis_yaw)
                  @ m.rotate_z(pose.pelvis_roll))

        add("box", pelvis @ m.scale((self.PELVIS_W, self.PELVIS_H, self.PELVIS_D)), T_PELVIS, region="pelvis")
        self.joints["pelvis"] = pelvis

        # ------------------------------------------------------ the legs
        hip_x = self.PELVIS_W * 0.5 - self.LEG_W * 0.5 + 0.02
        for side, sign in (("l", 1.0), ("r", -1.0)):
            hip = getattr(pose, f"hip_{side}")
            knee = getattr(pose, f"knee_{side}")
            ankle = getattr(pose, f"ankle_{side}")
            self._leg(add, pelvis, hip_x * sign, hip, knee, ankle, sign,
                      side=side)

        # ----------------------------------------------- torso and above
        torso = (pelvis
                 @ m.translate((0.0, self.PELVIS_H * 0.5, 0.0))
                 @ m.rotate_x(-pose.spine_bend * 0.35)
                 @ m.rotate_z(pose.pelvis_roll * -0.25)
                 @ m.rotate_y(pose.spine_twist))

        # midriff slab, then the chest slab on top of it
        add("box", torso @ m.translate((0.0, self.CHEST_H * 0.18, 0.0))
            @ m.scale((self.CHEST_W * 0.82, self.CHEST_H * 0.42, self.CHEST_D * 0.85)),
            T_MIDRIFF, region="midriff")

        chest = torso @ m.rotate_x(-pose.chest_bend * 0.5)
        add("box", chest @ m.translate((0.0, self.CHEST_H * 0.62, 0.0))
            @ m.scale((self.CHEST_W, self.CHEST_H * 0.78, self.CHEST_D)), T_CHEST,
            region="chest")
        self.joints["torso"] = torso
        self.joints["chest"] = chest

        # ------------------------------------------------------ the arms
        shoulder_y = self.CHEST_H * 0.92
        shoulder_x = self.CHEST_W * 0.5 + self.ARM_W * 0.5 + 0.015
        for side, sign in (("l", 1.0), ("r", -1.0)):
            sh = getattr(pose, f"shoulder_{side}")
            elbow = getattr(pose, f"elbow_{side}")
            wrist = getattr(pose, f"wrist_{side}")
            self._arm(add, chest, shoulder_x * sign, shoulder_y,
                      sh, elbow, wrist, sign, detail,
                      getattr(pose, "finger_curl", 0.0), side=side)

        # ------------------------------------------------- neck and head
        add("box", chest @ m.translate((0.0, self.CHEST_H + self.NECK_H * 0.5, 0.0))
            @ m.scale((self.HEAD_S * 0.45, self.NECK_H + 0.04, self.HEAD_S * 0.45)), T_NECK)

        # Head yaw is NEGATED. The figure is placed in the world with
        # rotate_y(90 - yaw), so the composed rotation is (90 - yaw + h):
        # a positive h therefore swings the head toward DECREASING world
        # yaw, i.e. away from a target the caller measured as being at a
        # larger yaw. Callers supply "+yaw = turn toward the target", which
        # matches the pitch convention, so the flip belongs here rather than
        # in every caller.
        head = (chest
                @ m.translate((0.0, self.CHEST_H + self.NECK_H + self.HEAD_S * 0.55, 0.0))
                @ m.rotate_y(-pose.head_yaw)
                @ m.rotate_x(-pose.head_pitch))

        add("box", head @ m.scale((self.HEAD_S, self.HEAD_S * 1.12, self.HEAD_S)), T_HEAD)

        self.head_matrix = head
        self.joints["head"] = head
        self.head_radius = self.HEAD_S * 0.5 * s
        return parts

    # ------------------------------------------------------------------ #
    def _leg(self, add, pelvis, x_off, hip, knee, ankle, sign, side=None):
        """upper -> knee -> lower -> foot, exactly as draw_leg stacked it."""
        hip_j = (pelvis
                 @ m.translate((x_off, -self.PELVIS_H * 0.40, 0.0))
                 @ m.rotate_z(-hip[2] * sign)
                 @ m.rotate_y(hip[1] * sign)
                 @ m.rotate_x(-hip[0]))

        add("box", hip_j @ m.translate((0.0, -self.LEG_UPPER * 0.5, 0.0))
            @ m.scale((self.LEG_W, self.LEG_UPPER, self.LEG_W)), T_LEG, region="thigh")

        knee_j = hip_j @ m.translate((0.0, -self.LEG_UPPER, 0.0)) @ m.rotate_x(knee)
        add("box", knee_j @ m.translate((0.0, -self.LEG_LOWER * 0.5, 0.0))
            @ m.scale((self.LEG_W * 0.85, self.LEG_LOWER, self.LEG_W * 0.85)), T_LEG,
            region="shin")

        # bare foot: the original's shoe block, skin-toned
        ankle_j = (knee_j @ m.translate((0.0, -self.LEG_LOWER, 0.0))
                   @ m.rotate_x(-ankle))
        # Foot depth is chosen so the sole rests exactly on y=0 when the
        # figure stands: ankle_j sits 0.16 above the floor, the block is
        # 0.16 tall, so its centre must be 0.08 below the ankle.
        add("box", ankle_j @ m.translate((0.0, -0.08, self.LEG_W * 0.35))
            @ m.scale((self.LEG_W, 0.16, self.LEG_W * 1.8)), T_FOOT, region="foot")

        if side is not None:
            self.joints[f"hip_{side}"] = hip_j
            self.joints[f"knee_{side}"] = knee_j
            self.joints[f"ankle_{side}"] = ankle_j

    # ------------------------------------------------------------------ #
    def _arm(self, add, chest, x_off, y_off, sh, elbow, wrist, sign, detail,
             curl=0.0, side=None):
        """upper -> elbow -> lower -> hand, as draw_arm stacked it."""
        shoulder = (chest
                    @ m.translate((x_off, y_off, 0.0))
                    @ m.rotate_z(-sh[2] * sign)
                    @ m.rotate_y(sh[1] * sign)
                    @ m.rotate_x(-sh[0]))

        add("box", shoulder @ m.translate((0.0, -self.ARM_UPPER * 0.5, 0.0))
            @ m.scale((self.ARM_W, self.ARM_UPPER, self.ARM_W)), T_ARM, region="upperarm")

        elbow_j = (shoulder @ m.translate((0.0, -self.ARM_UPPER, 0.0))
                   @ m.rotate_x(-max(0.0, elbow)))
        add("box", elbow_j @ m.translate((0.0, -self.ARM_LOWER * 0.5, 0.0))
            @ m.scale((self.ARM_W * 0.82, self.ARM_LOWER, self.ARM_W * 0.82)), T_ARM)

        if side is not None:
            self.joints[f"shoulder_{side}"] = shoulder
            self.joints[f"elbow_{side}"] = elbow_j

        # FOREARM ROLL. Without this the palms face front (an anatomically
        # supinated arm - the pose you make asking for change), and the
        # fingers splay left-to-right across the body, which reads as
        # unnatural on a standing figure. A relaxed arm is pronated: the
        # palm faces INWARD toward the thigh, the flat of the hand lies in
        # the side plane and the thumb points forward.
        #
        # Rolling the `hand` matrix rather than the finger block turns the
        # palm slab AND every digit together, so the hand stays internally
        # consistent and _fingers() needs no change.
        #
        # Sign: rotate_y(-90) maps local +X to +Z, so the left hand
        # (sign=+1) whose thumb sits at +X needs -90 to bring the thumb
        # forward; the right needs +90. rotate_y(-90 * sign) does both.
        hand = (elbow_j
                @ m.translate((0.0, -self.ARM_LOWER - self.HAND_S * 0.4, 0.0))
                @ m.rotate_x(wrist * 0.5)
                @ m.rotate_y(-90.0 * sign))
        add("box", hand @ m.scale((self.HAND_S, self.HAND_S, self.PALM_D), ),
            T_HAND, region="hand")
        if side is not None:
            self.joints[f"hand_{side}"] = hand

        if detail >= 1:
            self._fingers(add, hand, sign, curl, detail)

    # ------------------------------------------------------------------ #
    def _fingers(self, add, hand, sign, curl, detail):
        """3 block fingers off the end of the palm + 1 opposed thumb.

        `curl` is pose.finger_curl in degrees, which the animation layer
        already drives (talking gestures, the shove, idle breathing).

        SIGNS: -Y runs away from the elbow, so digits extend along -Y. The
        model faces +Z and rotate_x(+a) swings a downward bone BACKWARD, so
        closing the hand needs NEGATIVE rotation - otherwise the fingers
        hinge away from the palm, which is what the first draft did.

        `detail` 1 draws one segment per digit (8 parts a pair of hands),
        detail 2 draws both (16). Below that the caller skips fingers
        entirely - at Very Low the whole hand is a couple of pixels.
        """
        k1 = min(curl * 0.95, KNUCKLE1_MAX)
        k2 = min(curl * 1.05, KNUCKLE2_MAX)

        for x, ln in zip(self.FINGER_X, FINGER_LEN):
            root = (hand
                    @ m.translate((x, -self.HAND_S * 0.5 + self.JOINT_OVERLAP, 0.0))
                    @ m.rotate_x(-k1))
            add("box", root @ m.translate((0.0, -self.FINGER_SEG1 * ln * 0.5, 0.0))
                @ m.scale((self.FINGER_W, self.FINGER_SEG1 * ln, self.FINGER_D)),
                T_HAND, region="finger_base")

            if detail >= 2:
                mid = (root
                       @ m.translate((0.0, -self.FINGER_SEG1 * ln + self.JOINT_OVERLAP,
                                      0.0))
                       @ m.rotate_x(-k2))
                add("box",
                    mid @ m.translate((0.0, -self.FINGER_SEG2 * ln * 0.5, 0.0))
                    @ m.scale((self.FINGER_W * 0.94, self.FINGER_SEG2 * ln,
                               self.FINGER_D * 0.94)), T_HAND * 0.94,
                    region="fingertip")

        # thumb: rooted on the palm's side face, swung out and angled forward
        # so it opposes the fingers instead of lying flat against the block
        thumb = (hand
                 @ m.translate((self.HAND_S * 0.5 * sign, -self.HAND_S * 0.16,
                                self.PALM_D * 0.18))
                 @ m.rotate_z(56.0 * sign)
                 @ m.rotate_x(-34.0 - min(curl * 0.60, 55.0)))
        add("box", thumb @ m.translate((0.0, -self.THUMB_SEG1 * 0.5, 0.0))
            @ m.scale((self.THUMB_W, self.THUMB_SEG1, self.THUMB_D)),
            T_HAND, region="finger_base")

        if detail >= 2:
            tip = (thumb
                   @ m.translate((0.0, -self.THUMB_SEG1 + self.JOINT_OVERLAP, 0.0))
                   @ m.rotate_x(-min(curl * 0.80, 70.0)))
            add("box", tip @ m.translate((0.0, -self.THUMB_SEG2 * 0.5, 0.0))
                @ m.scale((self.THUMB_W * 0.94, self.THUMB_SEG2, self.THUMB_D * 0.94)),
                T_HAND * 0.94)
