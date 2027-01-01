"""The Drunko: an ordinary person who is unmistakably drunk.

He is a stock Human - same body, same face rig, same routines - with a
drunk layered on top:

  * a slow, weaving walk: the heading wobbles on a slow sine while he
    moves, so his path snakes instead of running straight;
  * a constant standing sway (pelvis roll, hunched spine, lolling head)
    so even idle he cannot hold still;
  * the occasional stumble - a brief lurch that grabs the pelvis and
    chest and bleeds his speed off;
  * a drunk face: heavy uneven lids, a loose fixed grin, a wandering
    unfocused gaze and a slack jaw.

The can he carries is drawn by Sandbox._draw_drunko_kit; nothing here
touches the stock face rig.

He is spawnable only from the command line - he is not in the spawn
menu and never spawns on his own.
"""

import math
import random

from .entities import Human


class Drunko(Human):
    """A normal person who has had a few too many."""

    is_drunko = True

    GREETINGS = [
        "Hey, you ever notice the floor is very level?",
        "I was just taking the scenic route in a straight line.",
        "Everything's fine. The room is doing a gentle sway.",
        "Want to hear a joke? I forgot the middle part.",
        "I came in for a little wander and lost track of time.",
        "This place has excellent corners. Very steady corners.",
        "I think I left my balance somewhere over there.",
        "Hey! I was just about to say hello.",
        "The lights look friendlier from this side.",
        "I'm walking carefully. Mostly carefully.",
        "Do you know where I parked my afternoon?",
        "I could use a nice, slow lap around the room.",
    ]
    FOLLOWUPS = [
        "That sounds right. Give or take a little.",
        "I was listening. The room got a bit wobbly.",
        "We should sit down before we finish that thought.",
        "I have a reply somewhere. It'll turn up.",
        "Let's take the long way. It's a short long way.",
        "You're making a lot of sense. I think.",
        "One step at a time. That's my whole plan.",
        "I meant to say something clever there.",
        "Everything is under control, give or take.",
        "I'll remember that after a little rest.",
        "That was funnier the first time I heard it.",
        "No hurry. The room isn't going anywhere.",
    ]

    def __init__(self, position, name="Drunko", age=None):
        super().__init__(position, name=name,
                         age=age if age is not None else Human.AGE_ADULT)
        # a few too many: he shuffles rather than walks
        self.speed *= 0.62
        self.drunk_t = random.uniform(0.0, 9.0)
        self.stumble_t = 0.0
        self.next_stumble = random.uniform(3.0, 7.0)
        # each Drunko sways at his own rhythm
        self._sway_hz = random.uniform(1.3, 1.9)
        self._weave = random.uniform(36.0, 55.0)

    def update(self, dt, room, player, props, ignore_player=False, **kw):
        super().update(dt, room, player, props,
                       ignore_player=ignore_player, **kw)
        self._animate_drunk_layer(dt)

    def _animate_drunk_layer(self, dt):
        """Add the Drunko's sway, balance corrections and face layer.

        Kept separate from the shared Human pose so tests and capture tools
        can drive this character's secondary motion without running AI.
        """
        self.drunk_t += dt
        t = self.drunk_t
        if self.state in (self.STATE_DOWN, self.STATE_PINNED):
            return

        # ---- weaving path ------------------------------------------------
        # Nudge the heading on a slow sine while moving: the walk snakes.
        if self.speed01 > 0.05:
            self.yaw = (self.yaw
                        + math.sin(t * 2.1) * self._weave * dt) % 360.0

        # ---- stumbles ------------------------------------------------------
        self.next_stumble -= dt
        if self.next_stumble <= 0.0:
            self.stumble_t = 0.9
            self.next_stumble = random.uniform(5.0, 11.0)
        if self.stumble_t > 0.0:
            self.stumble_t -= dt
            k = max(0.0, self.stumble_t / 0.9)
            hit = (0.9 - self.stumble_t) / 0.9
            lurch = math.sin(hit * 7.0) * k
            recover = math.sin(hit * math.pi) * k
            # A stumble is caught with the whole body: one shoulder drops,
            # the hips cant, and a bent knee/ankle scramble under the weight.
            self.pose.pelvis_roll += 14.0 * lurch
            self.pose.chest_bend += 12.0 * k
            self.pose.spine_twist += 7.0 * lurch
            self.pose.head_pitch += 8.0 * k
            self.pose.head_yaw += 9.0 * lurch
            self.pose.shoulder_l[0] -= 13.0 * recover
            self.pose.shoulder_r[0] += 18.0 * recover
            self.pose.shoulder_l[2] -= 8.0 * k
            self.pose.shoulder_r[2] -= 13.0 * k
            self.pose.elbow_l += 14.0 * k
            self.pose.elbow_r += 22.0 * k
            self.pose.hip_l[0] -= 11.0 * recover
            self.pose.hip_r[0] += 8.0 * recover
            self.pose.knee_l += 12.0 * k
            self.pose.ankle_r -= 7.0 * recover
            self.vel[0] *= 0.6
            self.vel[2] *= 0.6

        # ---- constant sway -------------------------------------------------
        sway = math.sin(t * self._sway_hz)
        counter = math.sin(t * 0.83 + 1.7)
        self.pose.pelvis_roll += 4.2 * sway
        self.pose.pelvis_yaw += 2.5 * math.sin(t * 0.58 + 0.5)
        self.pose.spine_bend += 4.0 + 1.8 * math.sin(t * 0.9)
        self.pose.spine_twist += 5.0 * math.sin(t * 1.1)
        self.pose.chest_bend += 1.2 * math.sin(t * 0.74 + 0.2)
        self.pose.head_yaw += 9.0 * math.sin(t * 0.7)
        self.pose.head_pitch += 3.5 * math.sin(t * 1.3)
        # The loose arms counterbalance the sway at a different tempo. One
        # shoulder hangs lower; the hands lag slightly behind the torso.
        self.pose.shoulder_l[0] += 4.5 * counter
        self.pose.shoulder_r[0] -= 6.0 * counter
        self.pose.shoulder_l[2] += -4.0 + 2.5 * math.sin(t * 1.5)
        self.pose.shoulder_r[2] += -6.0 + 4.0 * math.sin(t * 1.9)
        self.pose.elbow_l += 4.0 + 4.0 * max(0.0, sway)
        self.pose.elbow_r += 6.0 + 5.0 * max(0.0, -sway)
        self.pose.wrist_l += 4.0 * math.sin(t * 1.3 + 0.8)
        self.pose.wrist_r -= 5.0 * math.sin(t * 1.7 + 1.1)

        # ---- the drunk face ------------------------------------------------
        f = self.face
        # heavy lids, uneven - one eye sleepier than the other
        f.blink_l = max(f.blink_l, 0.42 + 0.08 * math.sin(t * 0.8))
        f.blink_r = max(f.blink_r, 0.50 + 0.08 * math.sin(t * 0.8 + 1.2))
        # a loose grin he cannot wipe off, jaw a little slack
        f.mouth_smile = 0.45 + 0.15 * math.sin(t * 0.5)
        f.mouth_open = max(f.mouth_open, 0.10 + 0.05 * math.sin(t * 1.7))
        # unfocused: the gaze wanders on its own slow orbit
        f.gaze_x = 0.35 * math.sin(t * 0.4)
        f.gaze_y = 0.15 * math.sin(t * 0.31 + 0.7)
