"""The SimplyMart cashier - hat, bow tie, and a 5% streak of odd.

Concept (7 April 2026): a tall black top hat with a wide brim, a black
tailcoat-ish jacket over a lighter shirt, a black bow tie, beige trousers
and black shoes. Square eyes and a broad closed smile. The drawing has him
turned slightly to his right; in game he faces straight ahead, because he
stands behind a counter.

What he IS
----------
He is a `Human` first. He talks, blinks, tracks the player with his eyes,
and is knocked about by exactly the same physics as anybody else. That is
the 95%.

The other 5% is deliberately small and deliberately NOT psychic. A future
Psychic NPC will do the staring, the floating and the knowing-what-you-did;
this one must never look like a draft of it. So his oddness is limited to:

  * a resting expression a touch too pleased - the smile from the concept,
    held a little wider and longer than a normal human holds one;
  * rare, brief "tells": a slow blink out of sync, a small head tilt, a
    momentary too-wide grin. Each lasts under a second and then he is a
    shopkeeper again.

He does NOT wander. A cashier who strolls off mid-transaction is not a
cashier, so he is pinned behind the till and turns to face whoever is at
the counter.
"""

import math
import random

import numpy as np

from . import mathutil as m
from .entities import Human
from .face import FaceRig

# --------------------------------------------------------------- the face
# He has the ORDINARY human face. Only two strokes differ, and they are the
# two that carry the character:
#
#   * the brows are angry - sloping DOWN toward the nose, the opposite of
#     the normal face's quizzical lift - and sit slightly higher on the
#     forehead;
#   * the mouth is a wide grin.
#
# Everything else - the eye outlines, the tall pupils, the ink weight - is
# inherited from face.py unchanged, so he plainly reads as one of the same
# people rather than a different species.

# Normal brows run outer-LOW to inner-HIGH. These are flipped (outer high,
# inner low) to scowl, then the whole pair is lifted by BROW_LIFT.
_BROW_LIFT = 0.075
SK_BROW_L = ((-0.699, 0.845 + _BROW_LIFT), (-0.304, 0.690 + _BROW_LIFT))
SK_BROW_R = ((0.602, 0.845 + _BROW_LIFT), (0.215, 0.690 + _BROW_LIFT))
SK_BROW_TH = 0.044                 # a touch heavier, so the scowl reads

# The grin: the normal mouth curve, widened and given a little more lift.
SK_MOUTH_HALF_W = 0.815            # normal is 0.584
SK_MOUTH_Y = -0.735
SK_MOUTH_RISE = 0.300              # normal is 0.253


class ShopkeeperFaceRig(FaceRig):
    """The cashier's face: the standard rig, with angry brows and a grin.

    Only the brow and mouth constants are replaced. Every animation path -
    blink, gaze, brow raise/tilt, mouth open/smile/width - is inherited
    untouched, so his face animates exactly as richly as anybody else's.
    """

    def __init__(self, head_w=0.26, head_h=0.29, head_d=0.26):
        super().__init__(head_w, head_h, head_d)
        self.BROW_L, self.BROW_R = SK_BROW_L, SK_BROW_R
        self.BROW_TH = SK_BROW_TH
        self.MOUTH_HALF_W = SK_MOUTH_HALF_W
        self.MOUTH_Y = SK_MOUTH_Y
        self.MOUTH_RISE = SK_MOUTH_RISE

# ------------------------------------------------------------- palette
HAT = (0.075, 0.075, 0.085)         # near-black, not pure black
HAT_BAND = (0.940, 0.935, 0.920)    # white band above the brim
JACKET = (0.115, 0.115, 0.130)
SHIRT = (0.855, 0.845, 0.825)       # the pale panel under the jacket
TIE = (0.070, 0.070, 0.080)
TROUSER = (0.780, 0.720, 0.560)     # beige, per the note
SHOE = (0.055, 0.055, 0.065)


class Shopkeeper(Human):
    """The cashier behind the SimplyMart counter."""

    # He stands still, so he is never given a wander target.
    STATIONARY = True

    GREETINGS = [
        "Morning.",
        "Take your time.",
        "Everything all right?",
        "Just the one?",
        "We never close.",
        "Back again.",
        "Welcome in. The shelves are easy to browse.",
        "I can help you find something if you like.",
        "Quiet shift so far. How about you?",
        "The door's open; come on in.",
        "Need a minute to look around?",
        "The lights stay on all night here.",
        "I think you'll find what you need.",
        "There's always something new on the shelf.",
        "No rush. I'll be right here.",
        "Good to see a familiar face.",
        "The shop is calm at this hour.",
        "Let me know when you're ready.",
    ]
    FOLLOWUPS = [
        "Mm.",
        "Take care now.",
        "Right you are.",
        "That'll be all, then.",
        "Anything else while you're here?",
        "I'll keep the counter clear for you.",
        "Good choice. That one gets around.",
        "You know where to find me.",
        "Take your time; there's no queue.",
        "I'll be here when you get back.",
        "That should do nicely.",
        "All right, I'll leave you to it.",
        "Don't forget to check the other shelf.",
        "Pleasure doing business with you.",
        "Mind the door on your way out.",
        "Come back whenever you like.",
    ]

    # --- the 5% ---------------------------------------------------------
    # Odd moments are rare and short. TELL_EVERY is the average gap in
    # seconds between them; the exact wait is randomised so he never ticks.
    TELL_EVERY = (9.0, 22.0)
    TELL_LEN = (0.45, 1.05)
    SMILE_BASE = 1.16          # resting smile, slightly past a human's 1.0
    SMILE_WIDTH = 1.10

    def __init__(self, position, name="Shopkeeper"):
        super().__init__(position, name=name, age=Human.AGE_ADULT)
        self.is_shopkeeper = True
        # He works here; he is not a customer.
        self.store = None
        self.can_fight = False
        self.plays_tag = False
        self.wears_cone = False

        self.home_pos = np.array(position, dtype=np.float32)
        self.home_yaw = self.yaw

        self.tell_wait = random.uniform(*self.TELL_EVERY)
        self.tell_timer = 0.0
        self.tell_kind = None
        self._tell_seed = random.randrange(1, 1_000_000)

    # ------------------------------------------------------------ AI
    def _pick_target(self, room):
        """Never wander off - he has a till to mind.

        The wander state expects a real target and subtracts it from the
        position, so handing back None crashes it. Instead he is given his
        own post: he is always "already there", so he immediately finishes
        wandering and stands still.
        """
        self.target = self.home_pos.copy()

    def update(self, dt, room, player, props, ignore_player=False,
               npcs=(), violence=False):
        super().update(dt, room, player, props,
                       ignore_player=ignore_player, npcs=npcs,
                       violence=violence)

        # Stay put. He can be shoved, but he drifts back to his spot rather
        # than being permanently displaced by a customer walking into him.
        if self.state not in (self.STATE_DOWN, self.STATE_PINNED):
            back = self.home_pos - self.pos
            back[1] = 0.0
            d = float(np.linalg.norm(back))
            if d > 0.02:
                self.pos[[0, 2]] += (back[[0, 2]] / d) * min(d, 0.9 * dt)

        self._update_tell(dt)

    def _update_tell(self, dt):
        """Run the occasional half-second of strangeness."""
        if self.tell_timer > 0.0:
            self.tell_timer -= dt
            if self.tell_timer <= 0.0:
                self.tell_kind = None
                self.tell_wait = random.uniform(*self.TELL_EVERY)
            return
        self.tell_wait -= dt
        if self.tell_wait <= 0.0:
            self.tell_kind = random.choice(("slow_blink", "tilt", "grin"))
            self.tell_timer = random.uniform(*self.TELL_LEN)
            self.tell_len = self.tell_timer

    # ---------------------------------------------------------- face
    def _animate_face(self, dt, player):
        super()._animate_face(dt, player)
        f = self.face

        # Resting: the concept's broad closed smile, held a shade wider than
        # a normal human's. This is most of the character.
        f.mouth_smile = max(f.mouth_smile, self.SMILE_BASE)
        f.mouth_width = max(f.mouth_width, self.SMILE_WIDTH)

        if self.tell_kind is None:
            return

        # k: 0 -> 1 -> 0 over the life of the tell, so every quirk eases in
        # and out instead of snapping on for a frame.
        total = max(1e-3, getattr(self, "tell_len", 0.6))
        k = 1.0 - abs((self.tell_timer / total) * 2.0 - 1.0)
        k = k * k * (3.0 - 2.0 * k)

        if self.tell_kind == "slow_blink":
            # Both lids come down far slower than a real blink. Unsettling
            # precisely because it is the ordinary action done wrong.
            f.blink_l = max(f.blink_l, k * 0.95)
            f.blink_r = max(f.blink_r, k * 0.95)
        elif self.tell_kind == "tilt":
            f.brow_tilt_l += 16.0 * k
            f.brow_tilt_r -= 12.0 * k
            f.brow_raise_l += 0.10 * k
        elif self.tell_kind == "grin":
            f.mouth_width = max(f.mouth_width, self.SMILE_WIDTH + 0.30 * k)
            f.mouth_smile = max(f.mouth_smile, self.SMILE_BASE + 0.22 * k)
            f.pupil_scale = min(f.pupil_scale, 1.0 - 0.22 * k)

    def _animate(self, dt, player):
        super()._animate(dt, player)

        # Cashier-specific secondary motion: a settled, lightly asymmetrical
        # stance at rest, then an open-palmed, restrained service gesture
        # when speaking. The base Human already drives the right-hand gesture;
        # this off-beat left-hand response keeps him from mirroring it.
        if self.state not in (self.STATE_DOWN, self.STATE_PINNED):
            t = self.idle_time + self._tell_seed * 0.000013
            weight = math.sin(t * 0.48 + 0.6)
            self.pose.pelvis_roll += 1.1 * weight
            self.pose.pelvis_yaw += 0.7 * math.sin(t * 0.35)
            self.pose.chest_bend += 0.45 * math.sin(t * 0.72 + 0.4)
            if self.state == self.STATE_TALK:
                greet = math.sin(t * 3.8 + 0.4)
                self.pose.shoulder_l[0] += 9.0 + greet * 7.0
                self.pose.shoulder_l[2] += 5.0
                self.pose.elbow_l += 17.0 + max(0.0, greet) * 12.0
                self.pose.wrist_l += -8.0 + greet * 6.0
                self.pose.finger_curl = min(self.pose.finger_curl, 10.0)
                self.pose.head_pitch += 1.5 + math.sin(t * 2.4) * 2.0

        if self.tell_kind != "tilt" or self.tell_timer <= 0.0:
            return
        total = max(1e-3, getattr(self, "tell_len", 0.6))
        k = 1.0 - abs((self.tell_timer / total) * 2.0 - 1.0)
        k = k * k * (3.0 - 2.0 * k)
        # A small sideways head cant. There is no head_roll on the rig, so
        # this is done with yaw + pitch, which reads as a curious cock of
        # the head rather than a stiff turn.
        self.pose.head_yaw += 9.0 * k
        self.pose.head_pitch += 5.0 * k


# ------------------------------------------------------------- clothing
def palette():
    """Per-region colours, in the same form Sandbox._uniform_palette uses."""
    return {
        "chest": JACKET,
        "midriff": JACKET,
        "upperarm": JACKET,
        "pelvis": TROUSER,
        "thigh": TROUSER,
        "shin": TROUSER,
        "foot": SHOE,
    }


def hat_matrix(head_matrix, head_s):
    """Where the top hat sits. Straight, not askew - he is not a Weirdo."""
    return head_matrix @ m.translate((0.0, head_s * 0.62, 0.0))


def build_hat(head_s):
    """(mesh_key, local_matrix, colour) pieces for the top hat.

    Brim plus stovepipe plus band, matching the concept: a WIDE flat brim
    and a tall crown roughly as high as the head itself.
    """
    # Proportions read off the concept: the crown is about as tall as the
    # head, and the brim overhangs the skull by roughly a third of a head
    # each side. An earlier pass had the brim at 1.62 head-widths, which
    # rendered as a flying saucer that swallowed the face.
    brim_r = head_s * 0.95
    crown_r = head_s * 0.62
    crown_h = head_s * 1.55

    return [
        ("cyl", m.translate((0.0, 0.0, 0.0))
         @ m.scale((brim_r * 2.0, head_s * 0.065, brim_r * 2.0)), HAT),
        ("cyl", m.translate((0.0, crown_h * 0.5 + head_s * 0.02, 0.0))
         @ m.scale((crown_r * 2.0, crown_h, crown_r * 2.0)), HAT),
        # White band just above the brim. Pushed out to 1.07x the crown
        # radius: at 1.06 the two cylinders are close enough to z-fight
        # into speckle at distance on a software rasteriser.
        ("cyl", m.translate((0.0, head_s * 0.155, 0.0))
         @ m.scale((crown_r * 2.14, head_s * 0.26, crown_r * 2.14)),
         HAT_BAND),
    ]


def build_torso_kit(rig):
    """Bow tie and shirt panel, hung off the rig's chest joint.

    Returned as (mesh_key, world_matrix, colour). The jacket itself is a
    recolour (see `palette`); only these two need real geometry, because
    they are shapes the body does not already have.
    """
    chest = rig.joints.get("chest")
    if chest is None:
        return []
    # NOTE: the joint matrices already carry rig.scale, so everything here
    # is in UNSCALED rig units. Multiplying by rig.scale again shrank the
    # tie to nothing and buried it inside the chest.
    cw, ch_, cd = rig.CHEST_W, rig.CHEST_H, rig.CHEST_D
    out = []

    # Shirt panel: a pale strip down the middle of the jacket, exactly as
    # in the drawing where the coat opens over a lighter front. Pushed a
    # touch proud of the chest face so it cannot z-fight with it.
    out.append(("box", chest
                @ m.translate((0.0, ch_ * 0.30, cd * 0.5 + 0.004))
                @ m.scale((cw * 0.30, ch_ * 0.62, 0.010)), SHIRT))

    # Bow tie, at the base of the neck, sitting on top of the shirt strip.
    knot = chest @ m.translate((0.0, ch_ * 0.615, cd * 0.5 + 0.012))
    out.append(("box", knot @ m.scale((0.040, 0.040, 0.026)), TIE))
    for sx in (-1.0, 1.0):
        out.append(("box", knot
                    @ m.translate((sx * 0.065, 0.0, 0.0))
                    @ m.rotate_z(sx * 16.0)
                    @ m.scale((0.090, 0.070, 0.022)), TIE))
    return out
