"""World entities: colliders, spawnable props, and the NPCs.

Two NPC types exist: the ordinary `Human`, and the `Jerk` - a hostile variant
that hunts humans down and fights them. Everything else here is inert
scenery/props the player can spawn and knock around.

The fighting is deliberately built on ONE shared mechanism living on `Human`
(states, hit points, the punch animation, the knockdown), rather than a
separate combat system bolted onto the Jerk. Both sides therefore brawl with
exactly the same rules, which is what lets a human win a fight it chose to
take, and lets a Jerk lose one.

Violence is opt-in. When it is switched off the Jerk keeps its face and its
model but never enters a combat state - it inherits plain human behaviour
instead, so the world still populates the same way.
"""

import math
import random

import numpy as np

from . import mathutil as m
from . import weirdo
from .face import FacePose
from .dialogue import AGE_DIALOGUE
from .humanoid import Pose, blend_pose, idle_pose, run_pose, walk_pose


class AABB:
    """Axis-aligned box used for all collision in the sandbox."""

    __slots__ = ("min", "max")

    def __init__(self, centre, size):
        c = np.asarray(centre, dtype=np.float32)
        h = np.asarray(size, dtype=np.float32) / 2.0
        self.min = c - h
        self.max = c + h

    @property
    def centre(self):
        return (self.min + self.max) / 2.0

    @property
    def size(self):
        return self.max - self.min


# --------------------------------------------------------------- props
class Prop:
    """A spawnable object. Simple gravity + floor/wall response."""

    def __init__(self, kind, position, size, colour, mesh_name,
                 mass=1.0, dynamic=True):
        self.kind = kind
        self.pos = np.array(position, dtype=np.float32)
        self.size = np.array(size, dtype=np.float32)
        self.colour = colour
        self.mesh_name = mesh_name
        self.vel = np.zeros(3, dtype=np.float32)
        self.spin = random.uniform(-40, 40)
        self.yaw = random.uniform(0, 360)
        self.mass = mass
        self.dynamic = dynamic
        self.resting = False

    @property
    def aabb(self):
        return AABB(self.pos, self.size)

    def update(self, dt, room, props):
        if not self.dynamic or self.resting:
            return
        self.vel[1] += -19.6 * dt
        self.pos += self.vel * dt
        self.yaw += self.spin * dt

        half = self.size / 2.0
        # floor - always clamp so nothing can sink through
        if self.pos[1] - half[1] <= 0.0:
            self.pos[1] = float(half[1])
            if abs(self.vel[1]) < 1.4:
                self.vel[:] = self.vel * 0.4
                self.vel[1] = 0.0
                self.spin *= 0.4
                if np.linalg.norm(self.vel) < 0.12:
                    self.resting = True
                    self.spin = 0.0
            else:
                self.vel[1] = -self.vel[1] * 0.34
                self.vel[0] *= 0.82
                self.vel[2] *= 0.82

        # walls
        lim = room.half - half[[0, 1, 2]]
        for ax in (0, 2):
            if self.pos[ax] > lim[ax]:
                self.pos[ax] = lim[ax]
                self.vel[ax] = -self.vel[ax] * 0.42
            elif self.pos[ax] < -lim[ax]:
                self.pos[ax] = -lim[ax]
                self.vel[ax] = -self.vel[ax] * 0.42

    def push(self, direction, force=6.0):
        self.resting = False
        self.vel += np.asarray(direction, dtype=np.float32) * force
        self.vel[1] = max(self.vel[1], 2.2)
        self.spin = random.uniform(-220, 220)


# ------------------------------------------------------------------ NPC
class _AbsentPlayer:
    """Stand-in used when "ignored by NPCs" is on.

    Parked far outside the room, so every distance test an NPC performs -
    noticing, personal space, gaze, shoving - naturally answers "nobody
    there" without any of them needing to know the option exists.
    """

    __slots__ = ("pos", "eye", "vel")

    def __init__(self):
        self.pos = np.array([0.0, 0.0, 1.0e6], dtype=np.float32)
        self.eye = np.array([0.0, 1.68, 1.0e6], dtype=np.float32)
        self.vel = np.zeros(3, dtype=np.float32)

    def apply_knock(self, direction, force=7.0, lift=0.0):
        return None


_ABSENT_PLAYER = _AbsentPlayer()


class Human:
    """The one NPC type.

    Humanoid, built from primitives - no nose, ears, hair or clothes, matching
    the concept. Current faces are animated geometry; only Legacy v1 maps the
    static `normalperson.png` reference onto the front of the head.

    The AI is a small state machine: IDLE -> WANDER -> (player nearby) LOOK ->
    TALK when interacted with. It wanders the room, avoids walls, turns to
    face the player when close, and responds to right-click interaction.
    """

    STATE_IDLE = "idle"
    STATE_WANDER = "wander"
    STATE_LOOK = "look"
    STATE_TALK = "talk"
    # --- combat states, shared with the Jerk ---------------------------
    STATE_FLEE = "flee"        # panicking, running from a hostile
    STATE_FIGHT = "fight"      # squaring up and throwing punches
    STATE_HUNT = "hunt"        # closing on a chosen victim (Jerk only)
    STATE_DOWN = "down"        # beaten, lying on the floor - permanent
    STATE_SHOOT = "shoot"      # standing off and firing a gun
    STATE_PIN = "pin"          # restraining someone (non-lethal takedown)
    STATE_PINNED = "pinned"    # being restrained
    STATE_FETCH = "fetch"      # running to a dropped weapon to pick it up
    STATE_TAG_IT = "tag_it"    # chasing a playmate in a game of tag
    STATE_TAG_RUN = "tag_run"  # being chased in a game of tag
    # --- shopping, used when the map has a store ------------------------
    STATE_SHOP = "shop"        # walking to / round / out of a shop

    COMBAT_STATES = (STATE_FLEE, STATE_FIGHT, STATE_HUNT, STATE_DOWN,
                     STATE_SHOOT, STATE_PIN, STATE_PINNED, STATE_FETCH)
    PLAY_STATES = (STATE_TAG_IT, STATE_TAG_RUN)

    # ---- tag ------------------------------------------------------------
    # A game the little ones start among themselves. It is not combat: it
    # runs on its own timers, breaks up the moment anything dangerous
    # happens, and nobody is ever hurt by it.
    TAG_RANGE = 9.0          # how far a child will look for a playmate
    TAG_TOUCH = 0.95         # close enough to tag
    TAG_SPEED = 1.55         # multiplier on walk speed while playing
    TAG_MIN = 6.0            # seconds before a chaser gives up
    TAG_MAX = 16.0
    TAG_COOLDOWN = (4.0, 11.0)   # rest between games
    TAG_CHANCE = 0.35        # per-second odds an idle child starts one

    # Whether this NPC still runs its combat brain when violence is OFF.
    # Only the police do, because restraint is the non-violent resolution.
    acts_without_violence = False

    # Class-level defaults so every NPC can be asked these without a guard.
    is_police = False
    hostile = False

    GREETINGS = [
        "Oh! Hello there.",
        "Hi! Nice sandbox, isn't it?",
        "You built all this?",
        "I was just wandering around.",
        "Hey! Didn't see you there.",
        "This room is pretty big.",
        "Do you ever wonder why we have no noses?",
        "I like it here. It's simple.",
    ]
    FOLLOWUPS = [
        "Anything else?",
        "Still here!",
        "I'm listening.",
        "Go on...",
        "That's interesting.",
        "Hmm.",
    ]

    # Spoken when terrified / fleeing. Recorded bank may cover a subset;
    # unrecorded lines keep the silent babble.
    FEAR_LINES = ("Get away from me!", "Help! I'm getting out of here!")
    ANGER_LINE = "Watch it, buddy!"
    PAIN_LINE = "Ow! Hey, watch it!"
    TAUNTS = ()                    # Jerks override

    def request_voice(self, text, cooldown=4.0):
        """Queue a recorded line; the sandbox plays it and drives the jaw."""
        if self.speaking or self.voice_req is not None:
            return
        if self.voice_cd > 0.0:
            return
        self.voice_req = text
        self.voice_cd = cooldown

    HEIGHT = 1.80        # matches BizarRig(height=1.80)

    # ---- ages -----------------------------------------------------------
    # Humans spawn at one of four ages. The body comes from BizarRig.AGES;
    # these are the behavioural consequences of being that size.
    #
    #   height      how tall, for collision and the camera
    #   speed       metres/sec when walking
    #   health      children bruise easily; a teen is nearly an adult
    #   fight       may a Jerk be fought back? toddlers and children never do
    #   sluggish    1.0 = full-speed brawler. A teen swings slowly and weakly
    #               - they will try, but they are outmatched.
    #   plays       joins in games of tag
    AGE_ADULT = "adult"
    AGE_TEEN = "teen"
    AGE_CHILD = "child"
    AGE_TODDLER = "toddler"

    AGES = {
        AGE_ADULT:   dict(height=1.80, speed=1.70, health=100.0,
                          fight=True, sluggish=1.00, plays=False, agility=1.00),
        AGE_TEEN:    dict(height=1.45, speed=1.85, health=74.0,
                          fight=True, sluggish=0.55, plays=False, agility=1.02),
        AGE_CHILD:   dict(height=1.22, speed=1.95, health=48.0,
                          fight=False, sluggish=0.0, plays=True, agility=0.97),
        AGE_TODDLER: dict(height=0.98, speed=1.35, health=34.0,
                          fight=False, sluggish=0.0, plays=True, agility=0.72),
    }
    YOUNG_AGES = (AGE_TEEN, AGE_CHILD, AGE_TODDLER)

    # ---- attention ------------------------------------------------------
    # How a person actually looks at something: the eyes get there first,
    # the neck follows, and the whole body only turns when the neck runs out
    # of room. Each stage is slower than the one before it.
    NOTICE_DIST = 4.2        # metres - close enough to be worth noticing
    NOTICE_DELAY = (0.35, 1.30)   # seconds of "haven't clocked you yet"
    EYE_RATE = 20.0          # fastest - flick
    HEAD_RATE = 5.0          # slower - the neck
    BODY_RATE = 105.0        # degrees/sec, and only when it has to
    HEAD_YAW_LIMIT = 62.0    # how far the neck can crane
    BODY_COMFORT = 46.0      # past this the neck is straining, so turn
    # Collision stops the player at ~0.65 m head-on and ~0.78 m side-on, so
    # the scowl has to be fully wound up by then or it can never actually be
    # seen. The ramp is measured against those reachable distances, not a
    # theoretical zero.
    PERSONAL_SPACE = 1.00    # metres - inside this is uncomfortably close
    CROWDED_FULL = 0.70      # metres - by here they are properly annoyed

    # ---- brawling -------------------------------------------------------
    # One shared rule set for everyone who throws a punch. A fight is a
    # trade: each side swings on its own cooldown and each landed hit takes
    # a bite out of the other's health, so who wins depends on the rolls and
    # on who started with the advantage - it is not predetermined.
    MAX_HEALTH = 100.0
    PUNCH_RANGE = 1.35       # metres - close enough to reach
    PUNCH_DAMAGE = (11.0, 19.0)
    PUNCH_INTERVAL = (0.55, 0.95)   # seconds between swings
    PUNCH_ANIM = 0.34        # how long one swing takes
    PUNCH_CONNECT = 0.14     # seconds into the swing that the hit lands
    HIT_FLINCH = 0.22        # stagger time after taking one
    FIGHT_SPEED = 3.1        # closing speed in a brawl
    FLEE_SPEED = 4.3         # blind panic is faster than a jog
    # Defeat is PERMANENT. A downed NPC never gets up, never revives and
    # never respawns for the rest of the round - the only way to clear the
    # bodies is X (clear) or removing them individually. DOWN_TIME is kept
    # only to drive the fall animation's timing.
    DOWN_TIME = (7.0, 12.0)
    FIGHT_BACK_CHANCE = 0.5  # a cornered human's odds of choosing to fight

    # ---- firearms -------------------------------------------------------
    # A gun is a stand-off weapon: it out-ranges fists by a mile, which is
    # what makes an armed Jerk a genuine escalation rather than a reskin.
    GUN_RANGE = 16.0
    GUN_DAMAGE = (26.0, 38.0)
    GUN_INTERVAL = (0.85, 1.45)   # seconds between shots
    GUN_DRAW_TIME = 0.55          # how long raising the weapon takes
    GUN_ACCURACY = 0.78           # fraction of shots that connect
    GUN_STANDOFF = 5.0            # preferred distance to hold when armed

    # ---- restraint (violence off) ---------------------------------------
    PIN_RANGE = 1.25
    PIN_DURATION = 2.2            # seconds of wrestling before it takes

    # Crowd them for this long and they stop scowling and start shoving.
    SHOVE_AFTER = 5.0        # seconds of sustained intrusion
    SHOVE_FORCE = 9.5        # horizontal impulse
    SHOVE_LIFT = 2.1         # a little vertical, so it reads as a real barge
    SHOVE_COOLDOWN = 1.6     # seconds before they will do it again

    def __init__(self, position, name="Human", age=None):
        self.pos = np.array(position, dtype=np.float32)
        self.pos[1] = 0.0
        self.vel = np.zeros(3, dtype=np.float32)
        self.yaw = random.uniform(0, 360)

        # ---- age -------------------------------------------------------
        # `age=None` means randomise. Adults are the common case, so the
        # weighting keeps a crowd looking like a crowd rather than a creche.
        if age is None:
            age = random.choices(
                (self.AGE_ADULT, self.AGE_TEEN, self.AGE_CHILD,
                 self.AGE_TODDLER), weights=(0.55, 0.15, 0.20, 0.10))[0]
        self.age = age if age in self.AGES else self.AGE_ADULT
        prof = self.AGES[self.age]
        self.height = prof["height"]
        self.can_fight = prof["fight"]
        self.sluggish = prof["sluggish"]
        self.plays_tag = prof["plays"]
        self.is_young = self.age in self.YOUNG_AGES

        self.name = name if name != "Human" else self._age_name()

        # shopping trip bookkeeping (unused until a map provides a store)
        self.shop_stage = None
        self.shop_pause = 0.0
        self.shop_items = 0
        self.shop_legs = []

        self.state = self.STATE_IDLE
        self.state_timer = random.uniform(0.5, 2.0)
        self.target = None
        self.speed = prof["speed"]

        self.say = ""
        self.say_timer = 0.0
        self.say_duration = 4.0
        self.talk_count = 0
        # ---- recorded voice lines (game/world/voice.py drives the rest) --
        self.voice_req = None      # line text waiting for the sandbox
        self.speaking = False      # a recording is playing right now
        self.viseme_w = 1.0        # mouth WIDTH channel (ee vs oo)
        self.voice_cd = 0.0        # throttle between spoken lines
        self.blink = 0.0

        # --- animation state ---------------------------------------------
        # gait_phase advances with DISTANCE TRAVELLED, not with time, so the
        # feet stay in sync with the ground however fast the NPC walks.
        self.gait_phase = random.uniform(0, math.tau)
        self.idle_time = random.uniform(0, 10.0)
        # Set to "l"/"r" on the frame a foot plants, consumed by the audio
        # layer. Driving sound off the same phase the legs are drawn from is
        # what keeps the sound landing with the visible foot.
        self.step_event = None
        self.speed01 = 0.0
        self.run01 = 0.0
        self.pose = Pose()
        self.head_yaw_off = 0.0
        self.head_pitch_off = 0.0

        # --- facial animation state ---------------------------------------
        # The face is a rig, not a picture, so it needs its own continuous
        # state: where the eyes are looking, how open the mouth is, and a
        # slowly-drifting mood that keeps the brows from being frozen.
        self.face = FacePose()
        self.blink_speed = 1.0
        self.gaze_x = 0.0
        self.gaze_y = 0.0
        self.gaze_target = (0.0, 0.0)
        self.gaze_timer = random.uniform(0.4, 2.0)
        self.mouth_open = 0.0
        self.viseme = 0.0
        self.mood = 0.0              # -1 annoyed .. 0 neutral .. +1 pleased
        self.mood_target = 0.0
        self.brow_raise = 0.0

        # --- attention state ----------------------------------------------
        # notice_timer counts down the beat between the player entering range
        # and this NPC actually reacting, so a room full of humans does not
        # snap round in perfect unison.
        self.notice_timer = 0.0
        self.aware = False
        self.crowded = 0.0           # 0..1, how invaded their space feels
        self.crowd_time = 0.0        # seconds spent being crowded
        self.shove_cooldown = 0.0
        self.shove_anim = 0.0        # >0 while the arms are thrusting out

        # --- combat state ---------------------------------------------------
        # Everyone carries these, hostile or not: an ordinary human needs
        # health because it can be attacked, and needs the punch timers
        # because it may decide to fight back.
        self.hostile = False         # True on the Jerk (see below)
        self.health = prof["health"]
        self.opponent = None         # who we are fighting or running from
        self.punch_cooldown = 0.0
        self.punch_anim = 0.0        # >0 while a fist is travelling
        self.punch_hand = "r"
        self.punch_landed = False    # this swing has already been resolved
        self.flinch = 0.0            # >0 while reeling from a hit
        self.down_timer = 0.0        # drives the fall animation only
        self.down_total = 0.0        # what down_timer started at
        self.defeated = False        # PERMANENT once set - never cleared
        self.restrained = False      # defeated by restraint, not by force
        self.death_time = 0.0        # seconds spent lying there
        self.fear = 0.0              # 0..1, drives the terrified face
        self.combat_decision = None  # "fight" / "flee", chosen once per chase

        # --- firearms and restraint ----------------------------------------
        # Carried here rather than on Police/Jerk because a dropped gun can
        # change hands: the Jerk that picks one up needs the same fields the
        # officer had, and the draw code should not care who is holding it.
        self.has_gun = False
        self.gun_drawn = 0.0         # 0 holstered .. 1 raised and aimed
        self.aim_yaw = 0.0           # where the gun is pointing, degrees
        self.shoot_cooldown = 0.0
        self.muzzle_flash = 0.0      # >0 for a frame or two after firing
        self.wants_drop = False      # set on defeat, consumed by Sandbox
        self.pinned_by = None        # officer currently restraining us
        self.pinning = None          # who we are restraining
        self.pin_time = 0.0
        self.pin_down = 0.0          # 0..1 how far forced to the floor
        self.pickup_ready = False    # standing on a gun, waiting for pickup

        # --- tag ---------------------------------------------------------
        self.playmate = None
        self.tag_timer = 0.0
        self.tag_cooldown = random.uniform(*self.TAG_COOLDOWN)
        self.recoil = 0.0            # >0 for the kick after each shot
        self.holster_reach = 0.0     # 0..1 hand travelling to the hip
        self.scan_phase = random.uniform(0.0, math.tau)  # idle head sweep
        self.brace = 0.0             # 0..1 blend into a braced firing stance
        self.loose_gun = None        # nearest dropped gun, set by Sandbox

        # --- sitting in the driver's seat -----------------------------------
        # The car is the ONLY thing in the world that can take an NPC out
        # of the frame without defeating them, so it gets its own flag. A
        # driver is still in `humans`, still updated and still drawn - just
        # not at their own position. They are pinned to the seat, they do
        # not fight, and a Jerk at the wheel is driven by the car's AI.
        self.driving_car = None
        self.visible = True
        # The car a human is running from, if any. Set by the Sandbox, read
        # by _update_vehicle_flee - people react to a car BEFORE it hits
        # them, which is the entire difference between the two Violence
        # outcomes.
        self.react_car = None
        self.car_dodge = 0.0         # 0..1 how hard this person is bolting
        self.car_dodge_t = 0.0
        self._dodge_react = None     # seconds before they notice a car
        self._dodge_froze = False    # noticed it, legs will not answer
        self._violence_seen = True   # last violence flag the sandbox sent

    # ------------------------------------------------------------ helpers
    def _age_name(self):
        return {self.AGE_ADULT: "Human", self.AGE_TEEN: "Teen",
                self.AGE_CHILD: "Child",
                self.AGE_TODDLER: "Toddler"}[self.age]

    def dialogue_lines(self, category):
        """Return age-specific lines plus this NPC type's role lines.

        Base Humans get only their age's voice. Named NPC types layer their
        own vocabulary on top, while their age bank still contributes the
        cadence and word choices appropriate to their age.
        """
        bank = AGE_DIALOGUE.get(self.age, AGE_DIALOGUE[self.AGE_ADULT])
        lines = ([] if category == "pain"
                 else list(bank.get(category, ())))
        attr = {
            "greetings": "GREETINGS",
            "followups": "FOLLOWUPS",
            "fear": "FEAR_LINES",
            "taunts": "TAUNTS",
        }.get(category)
        if attr is not None and type(self) is not Human:
            lines.extend(type(self).__dict__.get(attr, ()))
        if category == "pain":
            lines.extend(bank.get("pain", ()))
            pain = getattr(self, "PAIN_LINE", None)
            if pain and self.age == self.AGE_ADULT:
                lines.append(pain)
            lines.extend(type(self).__dict__.get("PAIN_LINES", ()))
        # Stable de-duplication keeps a role line from appearing twice if it
        # was also added to its age bank for voice-recording compatibility.
        return tuple(dict.fromkeys(str(line) for line in lines if line))

    @property
    def max_health(self):
        """Age-adjusted, so a toddler is not as tough as a grown adult.

        Subclasses that set their own MAX_HEALTH (Police, Jerk) are always
        adults and keep that value.
        """
        if type(self).MAX_HEALTH != Human.MAX_HEALTH:
            return type(self).MAX_HEALTH
        return self.AGES[self.age]["health"]

    @property
    def aabb(self):
        # Sized from THIS NPC's height - a toddler must not carry an adult's
        # hitbox around, or it would be shoved and shot at from thin air.
        h = self.height
        k = h / Human.HEIGHT
        return AABB(self.pos + np.array([0, h / 2, 0], np.float32),
                    (0.88 * k, h, 0.62 * k))

    @property
    def head_pos(self):
        # 1.66 m of the adult's 1.80 m - i.e. eye/head level, not the crown.
        return self.pos + np.array([0.0, self.height * 0.922, 0.0],
                                   dtype=np.float32)

    def _pick_target(self, room):
        margin = 2.2
        for _ in range(12):
            cand = np.array([
                random.uniform(-room.half[0] + margin, room.half[0] - margin),
                0.0,
                random.uniform(-room.half[2] + margin, room.half[2] - margin),
            ], dtype=np.float32)
            # Don't pick a spot inside a wall or a shelf, or the NPC will
            # spend the whole wander state grinding against it.
            if not self._blocked_at(cand):
                self.target = cand
                return
        self.target = cand

    # ----------------------------------------------------------- shopping
    # A shop is only scenery until somebody uses it. This is the smallest
    # routine that reads as real custom: walk up, go in through the door,
    # look at a couple of things, pay, leave. It is driven off waypoints
    # published by the building, so the AI knows nothing about geometry.
    #
    # `store` is set by the sandbox when the map has one. With no store the
    # NPC never enters this state and behaves exactly as it always did.
    store = None
    # Rolled once each time a wander ENDS, which is only about 23 times in
    # four minutes - not once per frame. At the 0.006 this started as, an
    # NPC went shopping roughly once every half hour, i.e. never. 0.12 gives
    # a trip every ~90s per person, so a small crowd keeps the shop busy
    # without everyone stampeding for the door at once.
    SHOP_CHANCE = 0.12
    SHOP_REACH = 0.75          # close enough to call a waypoint reached
    SHOP_BROWSE = (2.5, 6.0)   # seconds spent at a shelf
    SHOP_PAY = (2.0, 4.0)      # seconds at the till

    def begin_shopping(self):
        """Start a trip to the shop. Returns False if there is nowhere to go."""
        if self.store is None:
            return False
        self.state = self.STATE_SHOP
        self.state_timer = 90.0            # hard cap so a trip can't wedge
        self.shop_stage = "approach"
        self.shop_pause = 0.0
        self.shop_items = random.randint(1, 3)
        self.shop_legs = []
        self.target = np.array(self.store.approach_point, np.float32)
        return True

    def _shop_goto(self, store, dest, routed=True):
        """Head for `dest`, optionally via the shop's internal corridor."""
        legs = list(store.route_to(dest)) if routed else [np.asarray(dest)]
        self.shop_legs = [np.asarray(p, np.float32) for p in legs]
        self.target = self.shop_legs.pop(0)

    def _shop_arrived(self):
        d = self.target - self.pos
        d[1] = 0.0
        return float(np.linalg.norm(d)) < self.SHOP_REACH

    def _update_shopping(self, dt):
        store = self.store
        if store is None:
            self.state = self.STATE_IDLE
            self.state_timer = 1.0
            return

        # standing still for a moment: browsing a shelf or paying
        if self.shop_pause > 0.0:
            self.shop_pause -= dt
            self.vel[:] = 0.0
            return

        if self.target is None or self._shop_arrived():
            # Finish the current route before choosing what to do next.
            if getattr(self, "shop_legs", None):
                self.target = self.shop_legs.pop(0)
            else:
                self._shop_next_stage(store)

        if self.target is None:
            return
        d = self.target - self.pos
        d[1] = 0.0
        n = float(np.linalg.norm(d))
        if n < 1e-4:
            self.vel[:] = 0.0
            return
        step = (d / n) * self.speed
        self.vel[0], self.vel[2] = step[0], step[2]
        self.face_towards(self.target, dt, rate=200.0)

        # Give up gracefully rather than grind on a wall for ever.
        if self.state_timer <= 0.0:
            self.state = self.STATE_IDLE
            self.state_timer = 2.0
            self.shop_stage = None
            self.vel[:] = 0.0

    def _shop_next_stage(self, store):
        """Advance the trip: approach -> in -> browse xN -> pay -> out."""
        stage = getattr(self, "shop_stage", None)
        if stage == "approach":
            self.shop_stage = "enter"
            self.target = np.array(store.entry_point, np.float32)
        elif stage == "enter":
            self.shop_stage = "browse"
            self._shop_goto(store, self._pick_browse(store))
        elif stage == "browse":
            self.shop_pause = random.uniform(*self.SHOP_BROWSE)
            self.shop_items -= 1
            if self.shop_items > 0:
                self._shop_goto(store, self._pick_browse(store))
            else:
                self.shop_stage = "pay"
                self._shop_goto(store, store.queue_point)
        elif stage == "pay":
            self.shop_pause = random.uniform(*self.SHOP_PAY)
            self.shop_stage = "leave"
            self._shop_goto(store, store.entry_point)
        elif stage == "leave":
            self.shop_stage = "outside"
            self.shop_legs = []
            self.target = np.array(store.approach_point, np.float32)
        else:
            # done - back to ordinary life, out on the pavement
            self.state = self.STATE_IDLE
            self.state_timer = random.uniform(1.0, 3.0)
            self.shop_stage = None
            self.target = None
            self.vel[:] = 0.0

    def _pick_browse(self, store):
        pts = store.browse_points()
        if not pts:
            return np.array(store.entry_point, np.float32)
        return np.array(random.choice(pts), np.float32)

    # ------------------------------------------------- static collision
    # NPCs used to walk straight through walls and props because nothing
    # ever handed them the world's colliders. `static_colliders` is set by
    # the sandbox each frame; when it is empty the behaviour is exactly as
    # it was before, so the original room is unaffected.
    static_colliders = ()
    BODY_R = 0.34

    def _blocked_at(self, pos):
        """Is this NPC's body volume in a solid at `pos`?"""
        cols = self.static_colliders
        if not len(cols):
            return False
        r = self.BODY_R
        # Feet lifted clear of the ground slab, head at shoulder height:
        # low kerbs and floor plates must not read as walls.
        lo = np.array([pos[0] - r, pos[1] + 0.55, pos[2] - r], np.float32)
        hi = np.array([pos[0] + r, pos[1] + self.height * 0.92,
                       pos[2] + r], np.float32)
        for c in cols:
            if m.aabb_overlap(lo, hi, c.min, c.max):
                return True
        return False

    def _step_xz(self, dx, dz):
        """Move in XZ, sliding along anything solid instead of entering it."""
        if not len(self.static_colliders):
            self.pos[0] += dx
            self.pos[2] += dz
            return
        # Axis at a time, so a blocked X still allows the Z part of the
        # move: that is what produces sliding along a wall and lets an NPC
        # feel its way through a doorway.
        if abs(dx) > 1e-6:
            trial = self.pos.copy()
            trial[0] += dx
            if not self._blocked_at(trial):
                self.pos[0] = trial[0]
            else:
                self.blocked_timer = getattr(self, "blocked_timer", 0.0) + 1.0
        if abs(dz) > 1e-6:
            trial = self.pos.copy()
            trial[2] += dz
            if not self._blocked_at(trial):
                self.pos[2] = trial[2]
            else:
                self.blocked_timer = getattr(self, "blocked_timer", 0.0) + 1.0

    def face_towards(self, point, dt, rate=260.0):
        d = np.array(point, dtype=np.float32) - self.pos
        d[1] = 0.0
        if np.linalg.norm(d) < 1e-4:
            return
        want = math.degrees(math.atan2(d[2], d[0]))
        diff = (want - self.yaw + 180.0) % 360.0 - 180.0
        step = m.clamp(diff, -rate * dt, rate * dt)
        self.yaw = (self.yaw + step) % 360.0

    def _turn_body_if_needed(self, player, dt):
        """Turn the torso only when the neck cannot cover the angle.

        People do not pivot to face everything they look at. The eyes go
        first, then the head, and the body stays put until the neck is
        genuinely straining - then it swings round and the neck relaxes back
        toward centre.

        The check is against where the player actually is versus where the
        body is pointing. Inside BODY_COMFORT the head handles it alone; past
        that the body rotates just enough to bring the target back inside
        comfort, so it settles instead of hunting.
        """
        d = player.pos - self.pos
        d[1] = 0.0
        if float(np.linalg.norm(d)) < 1e-4:
            return

        want = math.degrees(math.atan2(d[2], d[0]))
        off = m.shortest_angle(self.yaw, want)      # how far off the body is

        if abs(off) <= self.BODY_COMFORT:
            return                                  # neck can cover it

        # rotate only the excess, so the body stops as soon as the target is
        # back within a comfortable neck angle
        excess = abs(off) - self.BODY_COMFORT
        step = min(excess, self.BODY_RATE * dt)
        self.yaw = (self.yaw + math.copysign(step, off)) % 360.0

    # -------------------------------------------------------------- talk
    def interact(self, player_pos):
        greetings = self.dialogue_lines("greetings")
        followups = self.dialogue_lines("followups")
        self.state = self.STATE_TALK
        line = (random.choice(greetings) if self.talk_count == 0
                else random.choice(followups + greetings))
        self.talk_count += 1
        # Give longer lines enough time to read and speak without lingering
        # so long that a new interaction feels unresponsive.
        duration = max(4.0, min(7.0, 2.8 + len(line) / 18.0))
        self.state_timer = duration
        self.say = line
        self.say_duration = duration
        self.say_timer = duration
        self.request_voice(line, cooldown=2.0)
        # Being spoken to is a pleasant surprise: the brows lift, eyes open,
        # then the whole expression eases into the NPC's conversational mood.
        self.mood_target = 0.85
        self.brow_raise = 0.16
        return line

    # ------------------------------------------------------------ update
    def update(self, dt, room, player, props, ignore_player=False,
               npcs=(), violence=False):
        """Advance one frame.

        `ignore_player` is the pause-menu option: the NPC carries on with its
        own life and behaves as though the player simply is not there. It is
        implemented by swapping in a stand-in placed far away rather than by
        branching through every behaviour, so there is no chance of one code
        path forgetting to check the flag.

        `npcs` is everyone else in the room, needed because fighting is the
        one behaviour that involves another NPC rather than the player.
        `violence` is the global toggle: with it off, no one ever enters a
        combat state, so a Jerk simply lives an ordinary human life.
        """
        # A defeated NPC is scenery. It does not wander, notice, talk, or
        # react to the violence toggle being switched off - death is the one
        # state that outlives the setting that caused it.
        if self.defeated:
            self.vel[:] = 0.0
            self.down_timer = max(0.0, self.down_timer - dt)
            self.death_time += dt
            self._animate(dt, player)
            return

        # ---- behind the wheel -------------------------------------------
        # A driver is furniture as far as the rest of this file is
        # concerned: the car decides where they are, what they are doing
        # and even whether they are drawn. Here we only keep the clock, the
        # hands and the face alive, so the head still turns and the mouth
        # still moves. The sandbox parks `pos` at the seat every frame.
        if self.driving_car is not None:
            self.vel[:] = 0.0
            self.idle_time += dt
            self.blink = max(0.0, self.blink - dt * self.blink_speed)
            if self.blink <= 0.0 and random.random() < dt * 0.38:
                self.blink = random.uniform(0.10, 0.17)
                self.blink_speed = random.uniform(0.85, 1.25)
            self._player_ref = player
            car = self.driving_car
            want = math.degrees(math.atan2(
                float(car.forward[2]), float(car.forward[0])))
            self.yaw = want % 360.0
            self.state = self.STATE_HUNT
            self.state_timer = 60.0
            self._animate(dt, player)
            return

        if ignore_player:
            player = _ABSENT_PLAYER
            if self.state in (self.STATE_LOOK, self.STATE_TALK):
                self.state = self.STATE_IDLE
                self.state_timer = random.uniform(0.5, 2.0)
            self.say = ""
            self.say_timer = 0.0

        # Who the player is THIS frame: the real one, or the absent
        # stand-in. Combat targeting reads this, which is what makes
        # "ignored by NPCs" stop a Jerk from coming after you.
        self._player_ref = player

        self.idle_time += dt
        self.blink = max(0.0, self.blink - dt * self.blink_speed)
        if self.blink <= 0.0 and random.random() < dt * 0.38:
            # vary the duration so two NPCs never blink in lockstep
            self.blink = random.uniform(0.10, 0.17)
            self.blink_speed = random.uniform(0.85, 1.25)

        if self.say_timer > 0.0:
            self.say_timer -= dt
            if self.say_timer <= 0.0:
                self.say = ""
                self.mood_target = 0.25

        # ---- when to speak a recorded line ---------------------------------
        # Pain has its own trigger (take_hit). Here: terror on the run,
        # taunts while hunting, a snapped-back retort while fighting back,
        # and the occasional idle mutter when the player is nearby.
        if self.voice_cd > 0.0:
            self.voice_cd -= dt
        if (self.alive and not self.speaking and self.voice_req is None
                and self.voice_cd <= 0.0):
            if self.fear > 0.55 and self.state == self.STATE_FLEE:
                self.request_voice(random.choice(self.dialogue_lines("fear")),
                                   cooldown=6.0)
            elif self.state in (self.STATE_HUNT, self.STATE_FIGHT):
                taunts = self.dialogue_lines("taunts")
                if taunts:
                    self.request_voice(random.choice(taunts),
                                       cooldown=5.0)
                else:
                    self.request_voice(self.ANGER_LINE, cooldown=6.0)
            elif (self.state == self.STATE_IDLE and not violence
                    and random.random() < 0.35 * dt):
                # rare idle chatter toward a nearby player
                try:
                    d = float(np.linalg.norm(player.pos - self.pos))
                except Exception:
                    d = 99.0
                if d < 7.0:
                    self.request_voice(
                        random.choice(self.dialogue_lines("greetings")),
                        cooldown=12.0)

        # ---- combat first -------------------------------------------------
        # Fighting outranks everything else: someone throwing punches is not
        # also going to stop and chat. With violence disabled this whole
        # branch is skipped and any lingering combat state is dropped, which
        # is what makes the Jerk fall back to plain human behaviour.
        # Police are the exception: restraining a Jerk is not violence, so
        # they stay active even with the setting off. Everyone else stands
        # down completely.
        # ...and anyone actually BEING restrained must keep running their
        # combat step too, or with violence off the person the officer is
        # holding would skip straight past it, stay standing, and get reset
        # out of the state on the very next line.
        if (violence or self.acts_without_violence
                or self.state == self.STATE_PINNED):
            self._choose_hostile_target(npcs, violence)
            if self._update_combat(dt, room, npcs):
                lim = room.half - np.array([0.6, 0.0, 0.6], dtype=np.float32)
                self.pos[0] = m.clamp(self.pos[0], -lim[0], lim[0])
                self.pos[2] = m.clamp(self.pos[2], -lim[2], lim[2])
                self._personal_space(dt, player)
                self._animate(dt, player)
                return
        elif (self.state in self.COMBAT_STATES and not self.defeated
                and self.state != self.STATE_PINNED):
            self.health = self.max_health
            self.fear = 0.0
            self._combat_reset()

        # ---- getting out of the road ---------------------------------
        # A car coming at you outranks walking, noticing and shopping, but
        # NOT fighting: someone mid-brawl has other problems. It runs on
        # `react_car`, which the sandbox sets only for cars the person is
        # meant to see (see Sandbox._update_car_world), so this is exactly
        # as fast and as reliable as the Violence setting has decided.
        if self.react_car is not None and self._update_vehicle_dodge(dt):
            self._personal_space(dt, player)
            self._animate(dt, player)
            return
        self.car_dodge = max(0.0, self.car_dodge - dt * 1.6)

        # ---- play ----------------------------------------------------
        # Only toddlers and children play tag, and only when nothing
        # frightening is happening. It runs after combat and before the
        # ordinary idle/wander machine, so a game of tag replaces pottering
        # about rather than competing with it.
        if self.plays_tag and self._update_tag(dt, room, npcs, player):
            lim = room.half - np.array([0.6, 0.0, 0.6], dtype=np.float32)
            self.pos[0] = m.clamp(self.pos[0], -lim[0], lim[0])
            self.pos[2] = m.clamp(self.pos[2], -lim[2], lim[2])
            self._animate(dt, player)
            return

        to_player = player.pos - self.pos
        to_player[1] = 0.0
        dist = float(np.linalg.norm(to_player))

        self.state_timer -= dt

        if self.state == self.STATE_TALK:
            self._turn_body_if_needed(player, dt)
            self.vel[:] = 0.0
            if self.state_timer <= 0.0:
                self.state = self.STATE_LOOK
                self.state_timer = 2.0

        elif self.state == self.STATE_LOOK:
            self._turn_body_if_needed(player, dt)
            self.vel[:] = 0.0
            if dist > 6.5 or self.state_timer <= 0.0:
                self.state = self.STATE_WANDER
                self.state_timer = random.uniform(4.0, 9.0)
                self._pick_target(room)

        else:
            # Notice the player after a beat, not the instant they cross the
            # line. Snapping round the moment someone enters a radius is the
            # tell that gives away a state machine - and with several NPCs
            # about they all did it on the same frame. The delay is randomised
            # per sighting, so a group reacts raggedly, the way people do.
            # Someone on an errand does not stop dead to stare at a passer-by.
            # Without this, walking near the player mid-trip switched the NPC
            # to LOOK and the shopping state machine was abandoned where it
            # stood - the shop was never reached and the NPC never recovered.
            if self.state == self.STATE_SHOP:
                pass
            elif dist < self.NOTICE_DIST:
                if self.notice_timer <= 0.0:
                    self.notice_timer = random.uniform(*self.NOTICE_DELAY)
                else:
                    self.notice_timer -= dt
                    if self.notice_timer <= 0.0:
                        self.state = self.STATE_LOOK
                        self.state_timer = 2.5
                        self.notice_timer = 0.0
            elif self.state == self.STATE_IDLE:
                self.notice_timer = 0.0
                if self.state_timer <= 0.0:
                    self.state = self.STATE_WANDER
                    self.state_timer = random.uniform(5.0, 10.0)
                    self._pick_target(room)
            elif self.state == self.STATE_WANDER:
                if self.target is None:
                    self._pick_target(room)
                d = self.target - self.pos
                d[1] = 0.0
                if np.linalg.norm(d) < 0.55 or self.state_timer <= 0.0:
                    # Finished a wander: occasionally go and buy something
                    # instead of just standing about again.
                    if (self.store is not None
                            and random.random() < self.SHOP_CHANCE
                            and self.begin_shopping()):
                        pass
                    else:
                        self.state = self.STATE_IDLE
                        self.state_timer = random.uniform(1.5, 4.0)
                        self.vel[:] = 0.0
                else:
                    step = m.normalise(d) * self.speed
                    self.vel[0], self.vel[2] = step[0], step[2]
                    self.face_towards(self.target, dt, rate=180.0)

        if self.state == self.STATE_SHOP:
            self._update_shopping(dt)

        if self.state in (self.STATE_IDLE, self.STATE_WANDER,
                          self.STATE_SHOP):
            self._step_xz(self.vel[0] * dt, self.vel[2] * dt)

        # stay inside the room
        lim = room.half - np.array([0.6, 0.0, 0.6], dtype=np.float32)
        self.pos[0] = m.clamp(self.pos[0], -lim[0], lim[0])
        self.pos[2] = m.clamp(self.pos[2], -lim[2], lim[2])

        self._personal_space(dt, player)
        self._animate(dt, player)


    # ------------------------------------------------------- cars and roads
    # People behave completely differently around a moving car depending on
    # one setting, and that difference is meant to be legible from the
    # pavement:
    #
    #   Violence OFF  - EVERYBODY leaves the road, immediately, always.
    #                   No hesitation, no dice, no one gets clipped. This
    #                   is not luck: the dodge is simply triggered half a
    #                   car-length earlier and at double the speed.
    #   Violence ON   - they react at the last possible moment, and the
    #                   ones who were mid-argument, mid-shop or just plain
    #                   slow may not make it. The car is what does the
    #                   damage; this is only whether they got clear.
    CAR_DODGE_DIST = 13.0
    CAR_FREEZE_CHANCE = 0.30     # violence ON: how often the legs fail
    CAR_DODGE_SPEED = 1.9       # multiplier on flee_speed while dodging

    def _car_is_a_threat(self, car):
        """Should this person be moving for that car right now?"""
        if car is None or getattr(car, "kind", "") != "car":
            return False
        # only a car that is actually coming this way
        d = np.asarray(car.pos, np.float32) - self.pos
        d[1] = 0.0
        dist = float(np.linalg.norm(d))
        if dist > self.CAR_DODGE_DIST:
            return False
        heading = np.asarray(car.forward, np.float32)
        if dist > 0.5:
            closing = float(np.dot(heading, -d / dist))
        else:
            closing = 1.0
        speed = abs(float(car.speed))
        return closing > 0.25 and speed > 1.2

    def _update_vehicle_dodge(self, dt):
        """Step out of the road. Returns True if it owns this frame.

        Whether they manage it is a function of the VIOLENCE setting, and
        that is the entire point of this hook:

          violence OFF  they always see it coming and always get clear.
                        Nobody is ever run over. Instant reaction, never
                        fumbled, and they run hard.

          violence ON   most of them get clear - people do look before
                        they cross - but they take a beat to notice and
                        some of them freeze. That is where the run-overs
                        come from, and it stays a real risk rather than a
                        scripted one.
        """
        car = self.react_car
        if car is None or self.driving_car is not None:
            self.react_car = None
            self._reset_dodge()
            return False
        if not self._car_is_a_threat(car):
            self._reset_dodge()
            return False

        violence = bool(self._violence_seen)

        # ---- reaction: a hesitation before the legs do anything --------
        # Rolled once per car, then held. Violence off is always zero.
        if self._dodge_react is None:
            self._dodge_react = (0.0 if not violence
                                 else random.uniform(0.08, 0.40))
            self._dodge_froze = (violence
                                 and random.random() < self.CAR_FREEZE_CHANCE)

        if self._dodge_react > 0.0:
            self._dodge_react -= dt
            # Not noticed yet: they carry on about their business, which
            # is exactly how somebody ends up under a bumper.
            self.car_dodge = min(1.0, self.car_dodge + dt * 4.0)
            self.mood_target = -0.6
            return False

        if self._dodge_froze:
            # Seen it, legs will not answer. Arms up, going nowhere.
            self.face_towards(car.pos, dt, rate=300.0)
            self.vel[0] = self.vel[2] = 0.0
            self.car_dodge = min(1.0, self.car_dodge + dt * 4.0)
            self.mood_target = -0.6
            return True

        d = np.asarray(car.pos, np.float32) - self.pos
        d[1] = 0.0
        dist = float(np.linalg.norm(d))
        if dist < 1e-4:
            return False
        heading = np.asarray(car.forward, np.float32)

        # Sidestep across the car's nose, toward whichever wing is closer.
        # `lateral` is their offset along the car's own right-hand vector;
        # they run for the nearer side, and a little down the road as well
        # so a last-second dodge clears the nose rather than matching pace.
        lateral = float(np.dot(d, np.array(
            [-heading[2], 0.0, heading[0]], np.float32)))
        away = np.array([heading[2], 0.0, -heading[0]], np.float32)
        if lateral < 0.0:
            away = -away
        away = m.normalise(away + heading * 0.18)

        # Violence off runs noticeably faster: they are never run over, so
        # the sidestep has to out-run the car's closing speed every time.
        pace = 1.30 if violence else 1.85
        base = self.flee_speed * 1.55 * self.CAR_DODGE_SPEED * 0.72 * pace
        urgency = m.clamp(1.0 - dist / self.CAR_DODGE_DIST, 0.0, 1.0)
        speed = base * (0.55 + urgency * 1.15)
        step = away * speed
        self.vel[0], self.vel[2] = step[0], step[2]
        self.face_towards(self.pos + away, dt, rate=420.0)

        # run, don't stroll: keep clear of walls by sliding, which
        # _step_xz already does
        self._step_xz(self.vel[0] * dt, self.vel[2] * dt)

        # `car_dodge` drives the "arms up" look in _animate, without ever
        # touching self.fear - fear means "a Jerk is on me" everywhere else
        # in this file, and a person is not terrified of a hatchback.
        self.car_dodge = min(1.0, self.car_dodge + dt * 4.0)
        self.mood_target = -0.6
        return True

    def _reset_dodge(self):
        """Forget this car, so the next one gets a fresh reaction roll."""
        self._dodge_react = None
        self._dodge_froze = False

    # ---------------------------------------------------------------- play
    def _threat_scan(self, npcs):
        """Nearest reason to stop playing, or None.

        Tag stops the moment it stops being safe: this child is already
        frightened or has an opponent, or there is a hostile / an ongoing
        fight within sight.
        """
        if self.fear > 0.05 or self.opponent is not None:
            return self
        for o in npcs:
            if o is self or getattr(o, "defeated", False):
                continue
            d = float(np.linalg.norm((o.pos - self.pos)[[0, 2]]))
            if d > self.TAG_RANGE * 1.6:
                continue
            if getattr(o, "hostile", False) or o.state in self.COMBAT_STATES:
                return o
        return None

    SCARE_DIST = 12.0        # how far off the young notice a hostile

    def _nearest_hostile(self, npcs):
        """Nearest live hostile within scaring distance, or None."""
        best, best_d = None, self.SCARE_DIST
        for o in npcs:
            if o is self or getattr(o, "defeated", False):
                continue
            if not (getattr(o, "hostile", False)
                    or o.state in (self.STATE_HUNT, self.STATE_FIGHT,
                                   self.STATE_SHOOT)):
                continue
            if getattr(o, "is_police", False):
                continue          # an officer is not a threat to a child
            d = float(np.linalg.norm((o.pos - self.pos)[[0, 2]]))
            if d < best_d:
                best, best_d = o, d
        return best

    def _find_playmate(self, npcs):
        """Pick the nearest child or toddler who is free to play."""
        best, best_d = None, self.TAG_RANGE
        for o in npcs:
            if (o is self or not getattr(o, "plays_tag", False)
                    or getattr(o, "defeated", False)):
                continue
            if o.state in self.COMBAT_STATES or o.state == self.STATE_DOWN:
                continue
            if o.playmate is not None or o.tag_cooldown > 0.0:
                continue
            d = float(np.linalg.norm((o.pos - self.pos)[[0, 2]]))
            if d < best_d:
                best, best_d = o, d
        return best

    def _end_tag(self, rest=True):
        """Leave the game, tidily, for both parties."""
        mate = self.playmate
        self.playmate = None
        self.tag_timer = 0.0
        if rest:
            self.tag_cooldown = random.uniform(*self.TAG_COOLDOWN)
        if self.state in self.PLAY_STATES:
            self.state = self.STATE_IDLE
            self.state_timer = random.uniform(0.8, 2.2)
            self.vel[:] = 0.0
        if mate is not None and mate.playmate is self:
            mate.playmate = None
            mate.tag_timer = 0.0
            if rest:
                mate.tag_cooldown = random.uniform(*mate.TAG_COOLDOWN)
            if mate.state in mate.PLAY_STATES:
                mate.state = mate.STATE_IDLE
                mate.state_timer = random.uniform(0.8, 2.2)
                mate.vel[:] = 0.0

    def _update_tag(self, dt, room, npcs, player):
        """Run the game of tag. Returns True if it owned this frame.

        This is deliberately NOT built on the combat machinery: it has its
        own timers, it can never hurt anybody, and any sign of danger ends
        it immediately. It is a children's game, not a fight with a friendly
        name.
        """
        playing = self.state in self.PLAY_STATES

        # Danger always wins.
        if self._threat_scan(npcs) is not None:
            if playing:
                self._end_tag(rest=True)
            return False

        if self.tag_cooldown > 0.0:
            self.tag_cooldown -= dt

        if not playing:
            # Start one? Only from a quiet moment, and only sometimes, so a
            # roomful of children does not erupt into tag all at once.
            if (self.tag_cooldown > 0.0
                    or self.state not in (self.STATE_IDLE, self.STATE_WANDER)
                    or random.random() > self.TAG_CHANCE * dt):
                return False
            mate = self._find_playmate(npcs)
            if mate is None:
                return False
            # Whoever started it is "it".
            self.playmate = mate
            mate.playmate = self
            self.state = self.STATE_TAG_IT
            mate.state = mate.STATE_TAG_RUN
            self.tag_timer = mate.tag_timer = random.uniform(self.TAG_MIN,
                                                             self.TAG_MAX)
            self.say = random.choice(("Tag!", "You're it!", "Can't catch me!"))
            self.say_timer = 1.6
            self.mood_target = 1.0
            mate.mood_target = 1.0
            return True

        mate = self.playmate
        if (mate is None or mate.defeated
                or mate.state not in mate.PLAY_STATES
                or mate.playmate is not self):
            self._end_tag(rest=False)
            return False

        self.tag_timer = max(0.0, self.tag_timer - dt)
        if self.tag_timer <= 0.0:          # played long enough
            self._end_tag(rest=True)
            return False

        d = mate.pos - self.pos
        d[1] = 0.0
        dist = float(np.linalg.norm(d))
        speed = self.speed * self.TAG_SPEED

        if self.state == self.STATE_TAG_IT:
            if dist <= self.TAG_TOUCH:
                # Tagged - swap roles and keep going.
                self.state = self.STATE_TAG_RUN
                mate.state = mate.STATE_TAG_IT
                mate.say = random.choice(("Got you!", "Tag!", "You're it!"))
                mate.say_timer = 1.5
                self.vel[:] = 0.0
                # brief grace so they do not tag each other back instantly
                self.tag_timer = mate.tag_timer = max(2.5, self.tag_timer)
                mate.punch_cooldown = 0.0
                return True
            step = m.normalise(d) * speed
            self.face_towards(mate.pos, dt, rate=260.0)
        else:
            # Run away, but stay in the room and roughly near the game.
            away = -m.normalise(d) if dist > 0.01 else np.array(
                [1.0, 0.0, 0.0], dtype=np.float32)
            lim = room.half - np.array([2.0, 0.0, 2.0], dtype=np.float32)
            for ax in (0, 2):
                if self.pos[ax] > lim[ax] and away[ax] > 0.0:
                    away[ax] = -away[ax]
                elif self.pos[ax] < -lim[ax] and away[ax] < 0.0:
                    away[ax] = -away[ax]
            # a little weave, so it reads as dodging rather than a straight line
            ang = math.sin(self.idle_time * 2.3) * 0.45
            ca, sa = math.cos(ang), math.sin(ang)
            away = np.array([away[0] * ca - away[2] * sa, 0.0,
                             away[0] * sa + away[2] * ca], dtype=np.float32)
            step = m.normalise(away) * (speed * 0.94)
            self.face_towards(self.pos + step, dt, rate=260.0)

        self.vel[0], self.vel[2] = step[0], step[2]
        self.pos[0] += self.vel[0] * dt
        self.pos[2] += self.vel[2] * dt
        return True

    # ------------------------------------------------------------- combat
    @property
    def alive(self):
        return not self.defeated

    @property
    def fighting(self):
        return self.state in (self.STATE_FIGHT, self.STATE_HUNT)

    def decide_response(self):
        """Fight or flee? Decided once per chase, then stuck to.

        Age is the deciding factor. A toddler or a child NEVER squares up to
        a Jerk - they run, every time. A teen may try, but see `sluggish`:
        they swing slowly and weakly, so trying is usually brave rather than
        wise. Only an adult is an even match.
        """
        if self.combat_decision is not None:
            return self.combat_decision
        if not self.can_fight:
            self.combat_decision = "flee"
        else:
            chance = self.FIGHT_BACK_CHANCE
            if self.age == self.AGE_TEEN:
                chance *= 0.65        # braver than sensible, but not often
            self.combat_decision = ("fight" if random.random() < chance
                                    else "flee")
        return self.combat_decision

    def restrain(self):
        """Non-lethal takedown: face-down, out of the round, unhurt.

        Shares the permanent-defeat machinery with knock_down() so the rest
        of the game only has to test one flag - but `restrained` records
        that nobody was actually hurt, which is what keeps the violence-off
        path genuinely non-violent.
        """
        if self.defeated:
            return
        self.restrained = True
        self.knock_down()
        self.health = max(1.0, self.max_health * 0.5)

    def _combat_reset(self):
        """Drop out of combat and go back to ordinary life."""
        self.pin_down = 0.0
        self.opponent = None
        self.combat_decision = None
        self.punch_anim = 0.0
        self.punch_landed = False
        self.state = self.STATE_IDLE
        self.state_timer = random.uniform(0.6, 1.8)
        self.vel[:] = 0.0

    def take_hit(self, damage, attacker):
        """Absorb a punch. Returns True if this one put us down.

        A human that has not yet made up its mind gets to make it here: being
        hit is exactly the moment you decide whether to run or swing back.
        That is why the choice is random but sticky - flip-flopping every
        frame would look like indecision rather than either instinct.
        """
        if not self.alive:
            return False

        self.health -= float(damage)
        self.flinch = self.HIT_FLINCH
        self.mood = -1.0
        self.mood_target = -0.9
        pain_lines = self.dialogue_lines("pain")
        self.request_voice(random.choice(pain_lines), cooldown=3.5)

        if self.health <= 0.0:
            self.knock_down()
            return True

        # react to being attacked
        # A CAR is not an opponent. Everything downstream of .opponent -
        # _update_combat, decide_response, the pin/fight matrix - assumes
        # a Human with .alive, .state and .pos, and a Car is none of that.
        # Being hit by one sets the fear directly instead (see
        # Sandbox._car_hit_people), which is the same reaction without
        # walking into code that would crash on it.
        if attacker is not None and attacker is not self \
                and getattr(attacker, "kind", "") != "car":
            self.opponent = attacker
            if not self.hostile and self.combat_decision is None:
                self.decide_response()
            if self.hostile or self.combat_decision == "fight":
                self.state = self.STATE_FIGHT
            else:
                self.state = self.STATE_FLEE
            self.state_timer = 6.0
        return False

    def knock_down(self):
        """Beaten for good: collapse and stay collapsed.

        This is a one-way door. `defeated` is what everything else tests -
        targeting skips them, the renderer lays them out flat and shuts their
        eyes, and nothing ever clears it. They are scenery from here on.
        """
        if self.defeated:
            return
        self.health = 0.0
        self.defeated = True
        self.state = self.STATE_DOWN
        self.down_timer = random.uniform(*self.DOWN_TIME)
        # remembered so the renderer can tell how far through the fall we are
        self.down_total = self.down_timer
        self.death_time = 0.0
        self.vel[:] = 0.0
        self.opponent = None
        self.combat_decision = None
        self.punch_anim = 0.0
        self.say = ""
        self.say_timer = 0.0
        self.fear = 0.0
        # a defeated officer lets go of their weapon (see Sandbox.update)
        if getattr(self, "has_gun", False):
            self.wants_drop = True

    @property
    def flee_speed(self):
        """Panic speed, scaled by age.

        A child is light and nimble and very nearly keeps an adult's pace;
        a toddler simply cannot, which is why they are the ones who need
        somebody else to intervene.
        """
        return self.FLEE_SPEED * self.AGES[self.age].get("agility", 1.0)

    @property
    def punch_power(self):
        """0..1 - how hard and how often this NPC can swing.

        A teen fights sluggishly: `sluggish` is below 1, which both slows
        the swing down and takes the sting out of it. Anyone who cannot
        fight at all never gets here.
        """
        sl = getattr(self, "sluggish", 1.0)
        return sl if 0.0 < sl < 1.0 else 1.0

    def throw_punch(self):
        """Start a swing. The damage is applied mid-animation, not now."""
        p = self.punch_power
        self.punch_anim = self.PUNCH_ANIM / max(0.35, p)   # slower windup
        self.punch_landed = False
        self.punch_hand = "l" if self.punch_hand == "r" else "r"
        lo, hi = self.PUNCH_INTERVAL
        self.punch_cooldown = random.uniform(lo, hi) / max(0.35, p)

    def _choose_hostile_target(self, npcs, violence=True):
        """Base humans never start fights. Jerk and Police override this."""
        return

    def fire_at(self, foe):
        """Squeeze off one round. Not every shot connects."""
        self.shoot_cooldown = random.uniform(*self.GUN_INTERVAL)
        self.muzzle_flash = 0.09
        self.recoil = 1.0
        if foe is None or not foe.alive:
            return
        if random.random() <= self.GUN_ACCURACY:
            foe.take_hit(random.uniform(*self.GUN_DAMAGE), self)

    def _gun_logic(self, dt, foe, gap):
        """Hold at range and shoot. Returns True if the gun handled us.

        An armed NPC does not walk into fist range - it backs off to
        GUN_STANDOFF and fires from there, which is what makes picking up a
        weapon feel like an upgrade rather than a cosmetic change.
        """
        self.gun_drawn = min(1.0, self.gun_drawn + dt / self.GUN_DRAW_TIME)
        self.shoot_cooldown = max(0.0, self.shoot_cooldown - dt)

        d = foe.pos - self.pos
        d[1] = 0.0
        if gap > 1e-4:
            self.aim_yaw = math.degrees(math.atan2(d[2], d[0]))
        self.face_towards(foe.pos, dt, rate=280.0)

        if gap > self.GUN_RANGE:
            step = m.normalise(d) * self.FIGHT_SPEED
            self.vel[0], self.vel[2] = step[0], step[2]
        elif gap < self.GUN_STANDOFF * 0.72:
            step = -m.normalise(d) * (self.FIGHT_SPEED * 0.7)
            self.vel[0], self.vel[2] = step[0], step[2]
        else:
            self.vel[:] = 0.0

        self.pos[0] += self.vel[0] * dt
        self.pos[2] += self.vel[2] * dt

        self.state = self.STATE_SHOOT
        if (self.gun_drawn >= 1.0 and self.shoot_cooldown <= 0.0
                and gap <= self.GUN_RANGE and self.flinch <= 0.0):
            self.fire_at(foe)
        return True

    def _update_combat(self, dt, room, npcs):
        """Run one frame of fighting, fleeing, hunting or lying down.

        Returns True if this NPC handled its own movement here, so the normal
        wander/idle machine should be skipped for the frame.
        """
        self.flinch = max(0.0, self.flinch - dt)
        self.punch_cooldown = max(0.0, self.punch_cooldown - dt)
        self.muzzle_flash = max(0.0, self.muzzle_flash - dt)
        self.recoil = max(0.0, self.recoil - dt * 3.4)
        if not self.has_gun:
            self.gun_drawn = max(0.0, self.gun_drawn - dt * 2.5)

        # ---- resolve a swing already in flight --------------------------
        if self.punch_anim > 0.0:
            was = self.punch_anim
            self.punch_anim = max(0.0, self.punch_anim - dt)
            elapsed = self.PUNCH_ANIM - self.punch_anim
            if (not self.punch_landed
                    and elapsed >= self.PUNCH_CONNECT
                    and was > 0.0):
                self.punch_landed = True
                foe = self.opponent
                if foe is not None and foe.alive:
                    gap = float(np.linalg.norm((foe.pos - self.pos)[[0, 2]]))
                    if gap <= self.PUNCH_RANGE * 1.25:
                        dmg = random.uniform(*self.PUNCH_DAMAGE)
                        foe.take_hit(dmg * self.punch_power, self)

        # ---- defeated: inert, permanently ---------------------------------
        # No timer runs this back to standing. down_timer still counts so the
        # renderer knows how far through the collapse we are, but reaching
        # zero does nothing.
        if self.state == self.STATE_DOWN or self.defeated:
            self.vel[:] = 0.0
            self.down_timer = max(0.0, self.down_timer - dt)
            self.death_time += dt
            return True

        # ---- running for a dropped weapon ---------------------------------
        if self.state == self.STATE_FETCH:
            gun = self.loose_gun
            if self.has_gun or gun is None:
                self._combat_reset()
                return True
            gp = np.asarray(gun.pos, np.float32)
            d = gp - self.pos
            d[1] = 0.0
            gap = float(np.linalg.norm(d))
            self.state_timer -= dt
            if self.state_timer <= 0.0:
                self._combat_reset()
                return True
            if gap <= 1.05:
                # Picking it up is the Sandbox's job (it owns the prop list);
                # this just flags that we are on top of it.
                self.pickup_ready = True
                self.vel[:] = 0.0
                return True
            step = m.normalise(d) * self.FIGHT_SPEED
            self.vel[0], self.vel[2] = step[0], step[2]
            self.pos[0] += self.vel[0] * dt
            self.pos[2] += self.vel[2] * dt
            self.face_towards(gp, dt, rate=300.0)
            return True

        # ---- being restrained ---------------------------------------------
        # Handled before the opponent bookkeeping below: the person being
        # held has no opponent of their own, so the "no foe -> stand down"
        # rule would knock them straight back out of this state and they
        # would stay standing while an officer wrestled thin air.
        if self.state == self.STATE_PINNED:
            self.vel[:] = 0.0
            self.pin_down = min(1.0, self.pin_down + dt * 2.6)
            if self.pinned_by is None or not self.pinned_by.alive:
                self.pinned_by = None
                self._combat_reset()
            return True

        # forget a dead or vanished opponent (the player is not in the NPC
        # list but is a legitimate opponent - only drop them if they are
        # downed, or if they are not the current player reference either)
        foe = self.opponent
        if foe is not None and (not foe.alive
                                or (foe not in npcs
                                    and foe is not getattr(self,
                                                           "_player_ref",
                                                           None)
                                    and foe is not getattr(self,
                                                           "provoked_player",
                                                           None))):
            self.opponent = None
            foe = None
            if self.state in (self.STATE_FIGHT, self.STATE_FLEE):
                self._combat_reset()

        # ---- the young scare easily ------------------------------------
        # A child does not wait to be singled out. Anyone who cannot fight
        # bolts as soon as a hostile comes near, which is why a Jerk walking
        # into a group of them scatters the whole group rather than picking
        # one off while the rest carry on playing.
        if not self.can_fight and self.state not in (self.STATE_DOWN,
                                                     self.STATE_PINNED):
            scare = self._nearest_hostile(npcs)
            if scare is not None:
                self.opponent = scare
                self.combat_decision = "flee"
                if self.state != self.STATE_FLEE:
                    self.state = self.STATE_FLEE
                    self.state_timer = random.uniform(4.0, 7.0)
                    self._end_tag(rest=True)
                else:
                    self.state_timer = max(self.state_timer, 2.0)
                foe = scare

        # SHOOT and PINNED belong here too: leaving them out meant an armed
        # NPC fell straight through to the wander code and never fired.
        if self.state not in (self.STATE_FIGHT, self.STATE_FLEE,
                              self.STATE_HUNT, self.STATE_SHOOT,
                              self.STATE_PINNED):
            return False

        if foe is None:
            self._combat_reset()
            return False

        to_foe = foe.pos - self.pos
        to_foe[1] = 0.0
        gap = float(np.linalg.norm(to_foe))

        # ---- running away ------------------------------------------------
        if self.state == self.STATE_FLEE:
            self.fear = min(1.0, self.fear + dt * 3.0)
            self.state_timer -= dt
            # Escaped, or the chase fizzled out
            if gap > 11.0 or self.state_timer <= 0.0:
                self.fear = 0.0
                self._combat_reset()
                return True
            away = -m.normalise(to_foe) if gap > 1e-4 else np.array(
                [1.0, 0.0, 0.0], np.float32)
            # steer along the wall instead of cowering into a corner
            lim = room.half - np.array([2.0, 0.0, 2.0], np.float32)
            if abs(self.pos[0] + away[0]) > lim[0]:
                away[0] *= -0.35
            if abs(self.pos[2] + away[2]) > lim[2]:
                away[2] *= -0.35
            away = m.normalise(away)
            step = away * self.flee_speed
            self.vel[0], self.vel[2] = step[0], step[2]
            self.pos[0] += self.vel[0] * dt
            self.pos[2] += self.vel[2] * dt
            self.face_towards(self.pos + away, dt, rate=300.0)
            return True

        # ---- armed: stand off and shoot ----------------------------------
        if self.has_gun:
            return self._gun_logic(dt, foe, gap)

        # ---- hunting / brawling ------------------------------------------
        self.fear = max(0.0, self.fear - dt * 2.0)
        self.face_towards(foe.pos, dt, rate=300.0)

        if gap > self.PUNCH_RANGE:
            # close the distance
            step = m.normalise(to_foe) * self.FIGHT_SPEED
            self.vel[0], self.vel[2] = step[0], step[2]
            self.pos[0] += self.vel[0] * dt
            self.pos[2] += self.vel[2] * dt
            if self.state == self.STATE_HUNT and gap < self.PUNCH_RANGE * 1.6:
                self.state = self.STATE_FIGHT
        else:
            # in range: stop and swing
            self.vel[:] = 0.0
            self.state = self.STATE_FIGHT
            if self.punch_cooldown <= 0.0 and self.flinch <= 0.0 \
                    and self.punch_anim <= 0.0:
                self.throw_punch()
                # a human that gets stuck in commits to the fight
                if (not self.hostile
                        and getattr(foe, "opponent", None) is None
                        and foe in npcs):
                    foe.opponent = self
        return True

    # ------------------------------------------------------ personal space
    def _personal_space(self, dt, player):
        """Scowl at someone standing too close - then shove them off.

        `crowded` (0..1) drives the face and is computed in _animate. This
        method handles the escalation: how LONG the intrusion has lasted, and
        what happens when patience runs out.

        The timer only accumulates while they are genuinely being crowded, and
        it drains when the player backs off, so five seconds means five
        seconds of actually standing in their face - not five seconds of
        loitering vaguely nearby.
        """
        self.shove_cooldown = max(0.0, self.shove_cooldown - dt)
        self.shove_anim = max(0.0, self.shove_anim - dt)

        if self.crowded > 0.55:
            self.crowd_time += dt
        else:
            # forget about it roughly twice as fast as it built up
            self.crowd_time = max(0.0, self.crowd_time - dt * 2.0)

        if (self.crowd_time >= self.SHOVE_AFTER
                and self.shove_cooldown <= 0.0):
            self.shove(player)

    def shove(self, player):
        """Barge the player away. Returns True if the shove landed."""
        away = player.pos - self.pos
        away[1] = 0.0
        if float(np.linalg.norm(away)) < 1e-4:
            # exactly overlapping: shove them out along our own facing
            away = np.array([math.cos(math.radians(self.yaw)), 0.0,
                             math.sin(math.radians(self.yaw))], np.float32)

        if not hasattr(player, "apply_knock"):
            return False

        player.apply_knock(away, force=self.SHOVE_FORCE, lift=self.SHOVE_LIFT)

        self.crowd_time = 0.0
        self.shove_cooldown = self.SHOVE_COOLDOWN
        self.shove_anim = 0.45
        # they are not pleased about it
        self.mood = -1.0
        self.mood_target = -0.85
        self.state = self.STATE_LOOK
        self.state_timer = max(self.state_timer, 2.0)
        return True

    # -------------------------------------------------------------- pose
    def _animate(self, dt, player):
        """Blend between idle and walk, and aim the head at what matters."""
        # ---- seated: a completely different pose, and worth returning on
        # It has to happen BEFORE the walk cycle is blended in, or the legs
        # would drive themselves straight back down through the seat.
        if self.driving_car is not None:
            from .humanoid import sit_pose
            pose = sit_pose(self.idle_time)
            # The rig is built for a pelvis at standing height, so sitting
            # means dropping the whole body toward the cushion. The legs in
            # sit_pose are horizontal, so now they fall inside the car
            # instead of hanging through the floor.
            pose.pelvis_y = -0.47
            self.speed01 = 0.0
            self.run01 = 0.0
            self.gait_phase = 0.0
            self.step_event = None
            # a driver glances about, and looks at you when you are close
            try:
                d = float(np.linalg.norm(player.pos - self.pos))
            except Exception:
                d = 99.0
            if d < 8.0:
                look = player.pos - self.head_pos
                if float(np.linalg.norm(look)) > 1e-3:
                    want = math.degrees(math.atan2(look[2], look[0]))
                    pose.head_yaw = m.clamp(m.shortest_angle(self.yaw, want),
                                            -self.HEAD_YAW_LIMIT,
                                            self.HEAD_YAW_LIMIT)
            else:
                pose.head_yaw = math.sin(self.idle_time * 0.6) * 16.0
            self.pose = pose
            self._animate_face(dt, player)
            return

        speed = float(np.linalg.norm(self.vel[[0, 2]]))
        target01 = m.clamp(speed / max(self.speed, 1e-3), 0.0, 1.0)
        self.speed01 = m.smooth_to(self.speed01, target01, 9.0, dt)

        # phase advances with distance so the feet never skate. The running
        # stride covers more ground than a walk; lengthen the gait smoothly
        # with the run blend so a sprint does not turn into frantic steps.
        stride = 1.34 + 1.06 * self.run01   # metres per full cycle
        prev_phase = self.gait_phase
        if speed > 0.02:
            self.gait_phase += (speed * dt / stride) * math.tau
        else:
            self.gait_phase += dt * 1.1     # slow idle weight-shift
        self.gait_phase %= math.tau

        # --- foot strikes ---------------------------------------------
        # In walk_pose the left leg begins its stance (heel down) at phase 0
        # and the right leg is half a cycle behind it, so a strike happens
        # whenever the phase sweeps past 0 or pi. Only report them while
        # actually walking - the idle weight-shift is not a step.
        self.step_event = None
        if speed > 0.25:
            travelled = (self.gait_phase - prev_phase) % math.tau
            for mark, side in ((0.0, "l"), (math.pi, "r")):
                if ((mark - prev_phase) % math.tau) <= travelled:
                    self.step_event = side
                    break

        pose = idle_pose(self.idle_time)
        if self.speed01 > 0.002:
            pose = walk_pose(self.gait_phase, self.speed01, pose)

        # A jog or sprint has a different rhythm from a fast walk: stronger
        # knee drive, a clear flight phase, compact arm pump and torso lean.
        # Keep the blend distance-driven, then ease it in and out so a chase
        # never snaps from idle directly into a running silhouette.
        run_states = (self.STATE_FLEE, self.STATE_HUNT, self.STATE_FETCH,
                      self.STATE_TAG_IT, self.STATE_TAG_RUN)
        is_running = self.state in run_states
        playful_run = self.state in self.PLAY_STATES
        if is_running:
            threshold = self.speed * (0.68 if playful_run else 0.82)
            run_target = m.clamp((speed - threshold)
                                 / max(self.speed * 0.90, 0.65), 0.0, 1.0)
        else:
            run_target = 0.0
        self.run01 = m.smooth_to(self.run01, run_target, 8.0, dt)
        if self.run01 > 0.002:
            running = run_pose(self.gait_phase,
                               max(0.35, self.speed01),
                               playful=playful_run)
            pose = blend_pose(pose, running, self.run01)

        # ---- knocked out: collapse onto the floor -------------------------
        # spine_bend alone cannot lie a body down, so the whole root is
        # tipped over by the renderer (see Sandbox._draw_human). Here we just
        # go limp: arms down, legs slightly splayed, head lolling.
        if self.state == self.STATE_DOWN:
            pose.shoulder_l = [10.0, 0.0, -34.0]
            pose.shoulder_r = [10.0, 0.0, -34.0]
            pose.elbow_l = 18.0
            pose.elbow_r = 22.0
            pose.hip_l = [8.0, 0.0, -7.0]
            pose.hip_r = [-6.0, 0.0, 7.0]
            pose.knee_l = 16.0
            pose.knee_r = 9.0
            pose.head_pitch = 14.0
            pose.head_yaw = 12.0
            pose.finger_curl = 26.0
            self.pose = pose
            self._animate_face(dt, player)
            return

        # look at the player when aware of them
        want_yaw = want_pitch = 0.0
        if self.state in (self.STATE_LOOK, self.STATE_TALK):
            to_p = player.eye - self.head_pos
            dist = float(np.linalg.norm(to_p))
            if dist > 1e-3:
                want = math.degrees(math.atan2(to_p[2], to_p[0]))
                want_yaw = m.clamp(m.shortest_angle(self.yaw, want),
                                   -self.HEAD_YAW_LIMIT, self.HEAD_YAW_LIMIT)
                want_pitch = m.clamp(
                    math.degrees(math.asin(m.clamp(to_p[1] / dist, -1, 1))),
                    -26.0, 32.0)

        # The neck is the middle of the three speeds: slower than the eyes
        # (EYE_RATE, applied to the gaze below) and faster than the body
        # (BODY_RATE). Keeping them ordered is what makes the look read as
        # eyes-then-head-then-shoulders rather than one rigid swivel.
        self.head_yaw_off = m.smooth_to(self.head_yaw_off, want_yaw,
                                        self.HEAD_RATE, dt)
        self.head_pitch_off = m.smooth_to(self.head_pitch_off, want_pitch,
                                          self.HEAD_RATE, dt)
        pose.head_yaw += self.head_yaw_off
        pose.head_pitch += self.head_pitch_off

        # small gesture while talking
        if self.state == self.STATE_TALK:
            g = math.sin(self.idle_time * 5.2)
            pose.elbow_r += 26.0 + g * 16.0
            pose.shoulder_r[0] += -18.0 + g * 8.0
            # Shoulder roll is NEGATIVE-outward. This used to add +10, which
            # rolled the gesturing arm back in over the hip and clipped the
            # fingers into the thigh by 1 cm at the middle of the swing.
            # Rolling further OUT keeps the gesture open and clear.
            pose.shoulder_r[2] -= 6.0
            pose.finger_curl += 10.0 + g * 8.0

        # ---- guard and punches -------------------------------------------
        # A brawler holds their fists up between swings; the swing itself is
        # one arm driving forward while the other stays cocked. Same sign
        # convention as the shove below: POSITIVE shoulder pitch swings the
        # arm to +Z, which is forwards, at whoever we are hitting.
        if self.state in (self.STATE_FIGHT, self.STATE_HUNT):
            guard = 1.0 if self.state == self.STATE_FIGHT else 0.55
            pose.shoulder_l[0] += 34.0 * guard
            pose.shoulder_r[0] += 34.0 * guard
            pose.elbow_l += 84.0 * guard
            pose.elbow_r += 84.0 * guard
            pose.finger_curl = 88.0          # fists, not open hands
            pose.spine_bend -= 5.0 * guard

        # ---- drawing, aiming and firing a sidearm --------------------------
        # An officer with a gun was previously just the default idle with a
        # pistol glued to one hand: no draw, no aim, no recoil, nothing. The
        # whole sequence is built here.
        #
        # SIGNS: positive shoulder pitch swings the arm to +Z (forwards, at
        # the target); negative shoulder roll swings it outward from the body.
        if self.has_gun or self.gun_drawn > 0.01:
            g = m.clamp(self.gun_drawn, 0.0, 1.0)

            # 1. THE DRAW. The first third of the draw is the hand dropping
            #    to the hip and crossing the body to the holster; only then
            #    does the arm come up. Blending straight to the aim pose
            #    skipped the draw entirely and the gun just appeared.
            reach = m.clamp(g / 0.34, 0.0, 1.0)
            lift = m.clamp((g - 0.34) / 0.66, 0.0, 1.0)
            ease = lift * lift * (3.0 - 2.0 * lift)

            # hand dives to the right hip, then swings up to the aim line
            pose.shoulder_r[0] += m.lerp(-14.0, 76.0, ease) * reach
            pose.shoulder_r[2] += m.lerp(-22.0, 4.0, ease) * reach
            pose.elbow_r = m.lerp(pose.elbow_r + 62.0 * reach,
                                  12.0, ease)
            pose.finger_curl = max(pose.finger_curl, 74.0 * reach)

            # 2. THE SUPPORT HAND. A trained shooter brings the off hand up
            #    to meet the gun rather than leaving it swinging.
            pose.shoulder_l[0] += 58.0 * ease
            pose.shoulder_l[2] += 26.0 * ease      # inward, across the chest
            pose.elbow_l += 66.0 * ease
            pose.finger_curl = max(pose.finger_curl, 70.0 * ease)

            # 3. THE STANCE. Bladed to the target, weight forward, head
            #    dipped to the sights.
            self.brace = m.smooth_to(self.brace, ease, 6.0, dt)
            pose.spine_twist += 13.0 * self.brace
            pose.spine_bend -= 6.0 * self.brace
            pose.chest_bend += 4.0 * self.brace
            pose.head_pitch += 5.0 * self.brace
            pose.hip_l[1] += 9.0 * self.brace
            pose.hip_r[1] += 9.0 * self.brace
            pose.knee_l += 7.0 * self.brace
            pose.knee_r += 4.0 * self.brace

            # 4. AIM SWAY, so a held aim is never perfectly still
            if g > 0.9:
                sway = math.sin(self.idle_time * 2.3) * 1.5
                bob = math.sin(self.idle_time * 1.7 + 1.1) * 1.1
                pose.shoulder_r[0] += bob
                pose.shoulder_l[0] += bob
                pose.spine_twist += sway * 0.4
                pose.head_yaw += sway * 0.3

            # 5. RECOIL. A sharp kick up and back, decaying over ~0.3 s -
            #    this is what makes a shot read as a shot.
            if self.recoil > 0.0:
                r = self.recoil * self.recoil      # snappy front, soft tail
                pose.shoulder_r[0] -= 26.0 * r
                pose.shoulder_l[0] -= 18.0 * r
                pose.elbow_r += 20.0 * r
                pose.elbow_l += 14.0 * r
                pose.spine_bend += 7.0 * r
                pose.head_pitch -= 4.0 * r
                pose.spine_twist -= 5.0 * r
        else:
            self.brace = m.smooth_to(self.brace, 0.0, 5.0, dt)

        # ---- restraining someone (the non-lethal takedown) -----------------
        # The officer crouches over the pinned figure, arms down and forward,
        # holding them against the floor - and shifts their weight while they
        # do it, so it reads as active effort rather than a frozen crouch.
        if self.state == self.STATE_PIN and getattr(self, "pin_time", 0.0) > 0.0:
            # Reach full crouch quickly - the officer is down on them almost
            # at once, then holds. Ramping across the whole PIN_DURATION left
            # them standing bolt upright for most of the takedown.
            k = m.clamp(self.pin_time / 0.45, 0.0, 1.0)
            k = k * k * (3.0 - 2.0 * k)
            work = math.sin(self.idle_time * 7.5) * (1.0 - k * 0.5)
            pose.spine_bend += 44.0 * k
            pose.chest_bend += 16.0 * k
            pose.head_pitch += 26.0 * k
            pose.hip_l[0] += 34.0 * k
            pose.hip_r[0] += 18.0 * k
            pose.knee_l += 62.0 * k
            pose.knee_r += 30.0 * k
            pose.pelvis_y -= 0.20 * k
            # Arms reach DOWN and forward onto the person underneath. The
            # crouch already pitches the whole torso ~44 deg forward, so a
            # big positive shoulder pitch on top of that threw both arms up
            # over the officer's head. A small forward pitch is all that is
            # wanted; the torso lean does the rest.
            for sh, el in (("l", "l"), ("r", "r")):
                s_ = getattr(pose, f"shoulder_{sh}")
                s_[0] += (16.0 + work * 5.0) * k
                s_[2] += 12.0 * k
                setattr(pose, f"elbow_{el}",
                        getattr(pose, f"elbow_{el}") + (34.0 + work * 8.0) * k)
            pose.finger_curl = max(pose.finger_curl, 62.0 * k)

        # ---- being restrained ----------------------------------------------
        # Face down, arms wrenched behind the back, still struggling.
        if self.state == self.STATE_PINNED:
            buck = math.sin(self.idle_time * 5.5) * 4.0
            pose.spine_bend += 62.0
            pose.chest_bend += 12.0
            pose.head_pitch += 18.0 + buck * 0.5
            pose.head_yaw += math.sin(self.idle_time * 3.1) * 12.0
            pose.hip_l[0] += 26.0
            pose.hip_r[0] += 20.0
            pose.knee_l += 46.0 + buck
            pose.knee_r += 38.0 - buck
            pose.pelvis_y -= 0.30
            pose.shoulder_l[0] -= 48.0
            pose.shoulder_r[0] -= 48.0
            pose.shoulder_l[2] += 30.0
            pose.shoulder_r[2] += 30.0
            pose.elbow_l += 74.0 + buck
            pose.elbow_r += 74.0 - buck
            pose.finger_curl = max(pose.finger_curl, 48.0)

        # ---- running for a dropped weapon ----------------------------------
        # Arms pumping, leaning into the sprint, eyes on the prize.
        if self.state == self.STATE_FETCH:
            pose.spine_bend -= 12.0
            pose.head_pitch += 9.0
            pose.shoulder_l[2] -= 6.0
            pose.shoulder_r[2] -= 6.0
            pose.elbow_l += 34.0
            pose.elbow_r += 34.0
            pose.finger_curl = max(pose.finger_curl, 40.0)

        # ---- on patrol: scanning the room ----------------------------------
        # An idle officer used to stand as blank as a civilian. Give them a
        # slow head sweep and a shifting stance so they look like they are
        # watching the room rather than waiting to be told what to do.
        if (self.is_police and not self.defeated
                and self.state in (self.STATE_IDLE, self.STATE_WANDER)):
            self.scan_phase += dt * 0.55
            sweep = math.sin(self.scan_phase)
            pose.head_yaw += sweep * 26.0
            pose.head_pitch += math.sin(self.scan_phase * 0.7) * 3.5
            pose.spine_twist += sweep * 4.0
            # hands rest near the belt, thumbs hooked - a classic idle
            if self.speed01 < 0.25:
                settle = 1.0 - m.clamp(self.speed01 / 0.25, 0.0, 1.0)
                pose.shoulder_l[0] += 12.0 * settle
                pose.shoulder_r[0] += 12.0 * settle
                pose.shoulder_l[2] += 7.0 * settle
                pose.shoulder_r[2] += 7.0 * settle
                pose.elbow_l += 46.0 * settle
                pose.elbow_r += 46.0 * settle
                pose.finger_curl = max(pose.finger_curl, 34.0 * settle)

        if self.punch_anim > 0.0:
            span = self.PUNCH_ANIM / max(0.35, self.punch_power)
            t = 1.0 - (self.punch_anim / span)              # 0 -> 1
            ext = (math.sin(min(1.0, t / 0.38) * math.pi * 0.5)
                   if t < 0.38 else max(0.0, 1.0 - (t - 0.38) / 0.62))
            if self.punch_hand == "l":
                pose.shoulder_l[0] += 62.0 * ext
                pose.shoulder_l[2] += 10.0 * ext
                pose.elbow_l = max(0.0, pose.elbow_l - 78.0 * ext)
                pose.spine_twist += 9.0 * ext
            else:
                pose.shoulder_r[0] += 62.0 * ext
                pose.shoulder_r[2] += 10.0 * ext
                pose.elbow_r = max(0.0, pose.elbow_r - 78.0 * ext)
                pose.spine_twist -= 9.0 * ext
            pose.finger_curl = 92.0

        # ---- flinch: recoil from a hit taken ------------------------------
        if self.flinch > 0.0:
            k = self.flinch / self.HIT_FLINCH
            pose.spine_bend += 9.0 * k
            pose.head_pitch += 7.0 * k

        # ---- hands up: getting out of the road ---------------------------
        # Not the full terrified flail - a shove-off, shoulders up, one arm
        # out toward the car. It is the difference between "a monster is
        # after me" and "look out, that idiot is reversing".
        if self.car_dodge > 0.01 and self.fear <= 0.01:
            cd = m.clamp(self.car_dodge, 0.0, 1.0)
            pose.shoulder_l[0] += 62.0 * cd
            pose.shoulder_r[0] += 78.0 * cd
            pose.shoulder_l[2] -= 26.0 * cd
            pose.shoulder_r[2] -= 30.0 * cd
            pose.elbow_l += 46.0 * cd
            pose.elbow_r += 58.0 * cd
            pose.spine_bend -= 7.0 * cd
            pose.head_pitch -= 6.0 * cd
            pose.finger_curl = max(pose.finger_curl, 30.0 * cd)

        # ---- terror: arms up, running scared ------------------------------
        if self.fear > 0.01 and self.state == self.STATE_FLEE:
            fr = self.fear
            wob = math.sin(self.idle_time * 13.0)
            pose.shoulder_l[0] += 96.0 * fr
            pose.shoulder_r[0] += 96.0 * fr
            pose.shoulder_l[2] -= 22.0 * fr
            pose.shoulder_r[2] -= 22.0 * fr
            pose.elbow_l += (58.0 + wob * 14.0) * fr
            pose.elbow_r += (58.0 - wob * 14.0) * fr
            pose.spine_bend -= 6.0 * fr
            pose.finger_curl = max(pose.finger_curl, 34.0 * fr)

        # the shove itself: both arms punch forward, then recoil
        #
        # SIGNS: the model faces +Z and the rig applies rotate_x(-pitch) to
        # the shoulder, so a POSITIVE shoulder pitch swings the arms to +Z -
        # forwards, at the player. This block used to use -74, which threw
        # both arms out behind the NPC while the player still flew backwards.
        # Same for the lean: spine_bend is positive-backwards here, so
        # leaning into the push is negative. Measured, not guessed:
        # +74 puts the hands at z=+0.70, -74 at z=-0.70.
        if self.shove_anim > 0.0:
            t = 1.0 - (self.shove_anim / 0.45)          # 0 -> 1 through it
            # fast thrust out, slower return
            ext = math.sin(min(1.0, t / 0.32) * math.pi * 0.5) \
                if t < 0.32 else max(0.0, 1.0 - (t - 0.32) / 0.68)
            pose.shoulder_l[0] += 74.0 * ext
            pose.shoulder_r[0] += 74.0 * ext
            pose.shoulder_l[2] += 16.0 * ext
            pose.shoulder_r[2] += 16.0 * ext
            pose.elbow_l = max(0.0, pose.elbow_l - 34.0 * ext)
            pose.elbow_r = max(0.0, pose.elbow_r - 34.0 * ext)
            pose.finger_curl = max(0.0, pose.finger_curl - 12.0 * ext)
            pose.spine_bend -= 7.0 * ext                # lean into it

        self.pose = pose
        self._animate_face(dt, player)

    # ------------------------------------------------------- facial rig
    def _animate_face(self, dt, player):
        """Drive the rigged face.

        Nothing here selects a picture. Every value is continuous and is fed
        straight into the face rig's control points, so expressions blend
        rather than pop.
        """
        f = self.face

        # ---- blink -------------------------------------------------------
        # A real blink is fast down, slower up. self.blink counts DOWN from
        # its start value, so the first ~35% of the remaining time is the
        # closing phase and the rest is the reopen.
        if self.blink > 0.0:
            dur = max(1e-3, 0.14)
            t = 1.0 - m.clamp(self.blink / dur, 0.0, 1.0)   # 0..1 through it
            if t < 0.35:
                v = t / 0.35
            else:
                v = 1.0 - (t - 0.35) / 0.65
            shut = m.clamp(v, 0.0, 1.0) ** 0.7
        else:
            shut = 0.0
        # eyes never quite fully shut while actively talking to someone
        f.blink_l = f.blink_r = shut

        # ---- gaze --------------------------------------------------------
        # When aware of the player the eyes lock on; otherwise they saccade
        # around every second or two, which is what sells a face as alive.
        self.aware = self.state in (self.STATE_LOOK, self.STATE_TALK)
        self.gaze_timer -= dt
        if self.state in (self.STATE_LOOK, self.STATE_TALK):
            to_p = player.eye - self.head_pos
            dist = float(np.linalg.norm(to_p))
            if dist > 1e-3:
                # residual angle the neck could not cover, converted to a
                # fraction of the eye's travel
                want = math.degrees(math.atan2(to_p[2], to_p[0]))
                resid = m.shortest_angle(self.yaw + self.head_yaw_off, want)
                self.gaze_target = (m.clamp(resid / 30.0, -1.0, 1.0),
                                    m.clamp(self.head_pitch_off / -26.0,
                                            -1.0, 1.0) * 0.5)
            if self.gaze_timer <= 0.0:
                self.gaze_timer = random.uniform(0.7, 1.6)
        elif self.gaze_timer <= 0.0:
            self.gaze_timer = random.uniform(0.6, 2.2)
            self.gaze_target = (random.uniform(-0.85, 0.85),
                                random.uniform(-0.5, 0.55))

        # Eyes are the fastest of the three - a saccade is near-instant, and
        # it is what makes the NPC feel like it clocked you before it moved.
        rate = self.EYE_RATE if self.aware else 11.0
        self.gaze_x = m.smooth_to(self.gaze_x, self.gaze_target[0], rate, dt)
        self.gaze_y = m.smooth_to(self.gaze_y, self.gaze_target[1], rate, dt)
        f.gaze_x, f.gaze_y = self.gaze_x, self.gaze_y

        # pupils dilate slightly when engaged, and narrow into a glare when
        # the mood turns sour
        want_pupil = 1.12 if self.state == self.STATE_TALK else 1.0
        want_pupil += min(0.0, self.mood) * 0.18
        f.pupil_scale = m.smooth_to(f.pupil_scale, want_pupil, 3.0, dt)

        # ---- mouth -------------------------------------------------------
        # Speech is driven by layered oscillators rather than a canned loop,
        # so the jaw rhythm never repeats exactly. Amplitude tapers at the
        # start and end of the line so it does not begin or end mid-syllable.
        if self.speaking:
            # A RECORDING is playing: the sandbox voice engine has already
            # written viseme (open) and viseme_w (width) from the audio's
            # envelope and the line's viseme chain. No babble, no idle
            # parting - the mouth belongs to the words.
            f.mouth_open = self.viseme
            f.mouth_width = self.viseme_w
        else:
            if self.say_timer > 0.0:
                t = self.idle_time
                syl = (0.55 + 0.45 * math.sin(t * 17.0)) * \
                      (0.60 + 0.40 * math.sin(t * 9.3 + 1.7))
                env = min(1.0, self.say_timer / 0.35,
                          (self.say_duration - self.say_timer) / 0.25)
                self.viseme = m.smooth_to(
                    self.viseme, max(0.0, syl) * max(0.0, env), 22.0, dt)
            else:
                self.viseme = m.smooth_to(self.viseme, 0.0, 12.0, dt)

            # a slight idle parting of the lips, so the mouth is never a
            # dead line
            idle_mouth = 0.04 + 0.03 * math.sin(self.idle_time * 1.3)
            f.mouth_open = max(self.viseme * 0.85, idle_mouth)

        # ---- personal space ----------------------------------------------
        # Standing too close is read as an intrusion. `crowded` ramps up the
        # closer the player gets inside PERSONAL_SPACE and decays once they
        # back off, so the scowl arrives and leaves smoothly rather than
        # flicking on at a hard threshold.
        gap = float(np.linalg.norm((player.pos - self.pos)[[0, 2]]))
        span = max(self.PERSONAL_SPACE - self.CROWDED_FULL, 1e-3)
        invade = m.clamp((self.PERSONAL_SPACE - gap) / span, 0.0, 1.0)
        # rises quickly when crowded, relaxes slowly afterwards
        self.crowded = m.smooth_to(self.crowded, invade,
                                   4.5 if invade > self.crowded else 1.1, dt)

        # ---- mood: brows and smile ---------------------------------------
        if self.state == self.STATE_WANDER and random.random() < dt * 0.15:
            self.mood_target = random.uniform(-0.35, 0.7)
        self.mood = m.smooth_to(self.mood, self.mood_target, 1.8, dt)
        # being crowded overrides whatever mood they were drifting through
        if self.crowded > 0.01:
            self.mood = min(self.mood, 1.0 - 2.0 * self.crowded)
        # a brawl sours the mood regardless of what it was drifting toward
        if self.state in (self.STATE_FIGHT, self.STATE_HUNT):
            self.mood = min(self.mood, -0.85)
        # ...and some faces are permanently sour (the Jerk)
        self.mood = min(self.mood, self.mood_ceiling())
        self.brow_raise = m.smooth_to(self.brow_raise, 0.0, 1.2, dt)

        # An angry brow does TWO things, and doing only the first is what
        # made this face read as offended rather than angry:
        #
        #   1. It slopes down toward the nose. But the drawn brows already
        #      slope the other way - the scan measures +24 deg with the inner
        #      ends HIGH - so the tilt has to cancel that before it achieves
        #      anything. The old 13 deg left a net of +11 deg, still inner-
        #      ends-up, which is the universal sad/worried shape. 42 deg
        #      lands at a net -16 deg: a real angry V.
        #
        #   2. It drops toward the eye. Rotation alone pivots about the
        #      brow's midpoint, so as the inner end swings down the outer end
        #      swings UP and the brow drifts off the top of the face. The
        #      extra lowering keeps it pressed down where anger puts it.
        ANGRY_TILT = 42.0
        ANGRY_DROP = 0.06

        anger = -min(0.0, self.mood)              # 0 .. 1
        base = (self.brow_raise
                + max(0.0, self.mood) * 0.05
                - anger * ANGRY_DROP)
        # asymmetry keeps the face from looking like a mask
        f.brow_raise_l = base + math.sin(self.idle_time * 0.9) * 0.012
        f.brow_raise_r = base + math.sin(self.idle_time * 0.9 + 2.1) * 0.012
        tilt = anger * ANGRY_TILT                 # negative mood -> inward
        f.brow_tilt_l = tilt
        f.brow_tilt_r = tilt

        # The mouth has to travel further on the angry side than the old
        # 0.5 gain allowed: at mood -1 it only reached +0.05, a flat line,
        # so the brows were doing all the work alone. Anger now pulls the
        # curve properly negative into a frown, matching the brows.
        if self.mood >= 0.0:
            f.mouth_smile = m.clamp(0.55 + self.mood * 0.5, -1.0, 1.35)
        else:
            f.mouth_smile = m.clamp(0.55 + self.mood * 1.45, -1.0, 1.35)
        if not self.speaking:
            # While talking, the viseme engine owns mouth_width (ee vs
            # oo); re-writing it here flattened every spoken line.
            f.mouth_width = 1.0 + max(0.0, self.mood) * 0.06

        # ---- defeated: eyes shut, face slack ------------------------------
        # The "closed eye texture" for a rigged face is the lid driven fully
        # down: FaceRig already lays the upper lid onto the lower one at
        # blink=1 and drops the pupil entirely, which is exactly the closed
        # eye. Held permanently, and overriding everything above.
        if self.defeated:
            f.blink_l = f.blink_r = 1.0
            f.brow_raise_l = f.brow_raise_r = -0.012
            f.brow_tilt_l = f.brow_tilt_r = 0.0
            f.gaze_x = f.gaze_y = 0.0
            f.pupil_scale = 1.0
            f.mouth_open = 0.16
            f.mouth_smile = -0.10
            f.mouth_width = 0.98
            return

        # ---- terror ------------------------------------------------------
        # Fear is not just "very sad". The brows go UP and together, the eyes
        # go wide (a negative blink opens the lids past their drawn rest),
        # the pupils shrink and the mouth hangs open. Applied last so it
        # overrides the mood shaping above.
        if self.fear > 0.01:
            fr = m.clamp(self.fear, 0.0, 1.0)
            f.brow_raise_l += 0.075 * fr
            f.brow_raise_r += 0.075 * fr
            f.brow_tilt_l = m.lerp(f.brow_tilt_l, -34.0, fr)
            f.brow_tilt_r = m.lerp(f.brow_tilt_r, -34.0, fr)
            # The rig clamps blink to 0..1, so eyes cannot open wider than
            # drawn; the most fear can do is stop them blinking shut, and let
            # the shrunken pupils and raised brows carry the expression.
            f.blink_l *= (1.0 - fr)
            f.blink_r *= (1.0 - fr)
            f.pupil_scale = m.lerp(f.pupil_scale, 0.62, fr)
            f.mouth_open = max(f.mouth_open, 0.55 * fr)
            f.mouth_smile = m.lerp(f.mouth_smile, -0.85, fr)
            f.mouth_width = m.lerp(f.mouth_width, 0.86, fr)

        # The -03 Current face can change the actual eye aperture as well as
        # its brow and pupils. Happy attention opens the eyes, anger gently
        # narrows them, and fear raises the lids wide; small left/right
        # offsets keep the face from settling into a symmetrical mask.
        positive = max(0.0, self.mood)
        negative = max(0.0, -self.mood)
        attention = 0.18 if self.state in (self.STATE_LOOK, self.STATE_TALK) else 0.0
        speech_energy = (0.055 * (0.5 + 0.5 * math.sin(self.idle_time * 5.1))
                         if self.state == self.STATE_TALK or self.speaking else 0.0)
        base_open = (positive * 0.12 + attention + speech_energy
                     - negative * 0.38 + m.clamp(self.fear, 0.0, 1.0) * 0.92)
        asym_l = math.sin(self.idle_time * 1.17) * 0.075
        asym_r = math.sin(self.idle_time * 1.17 + 1.4) * 0.075
        f.eye_open_l = m.smooth_to(
            f.eye_open_l, m.clamp(base_open + asym_l, -0.75, 1.0), 5.5, dt)
        f.eye_open_r = m.smooth_to(
            f.eye_open_r, m.clamp(base_open + asym_r, -0.75, 1.0), 5.5, dt)

    def mood_ceiling(self):
        """Highest mood this NPC can reach. The Jerk pins it low."""
        return 1.0

    @property
    def moving(self):
        return float(np.linalg.norm(self.vel[[0, 2]])) > 0.15


class Police(Human):
    """An officer who exists to deal with Jerks.

    Civilians are invisible to it: an officer walks past a crowd of humans
    without a glance and only reacts to a Jerk. That single rule is what
    makes them read as police rather than as a second flavour of brawler.

    HOW THEY DEAL WITH IT DEPENDS ON THE VIOLENCE SETTING
    -----------------------------------------------------
    Violence OFF - they chase the Jerk down and restrain it: a wrestling
    beat, then the Jerk is pinned on the floor and out of the round. Nobody
    is hurt and no weapon is ever drawn.

    Violence ON - they either close and brawl, or draw the sidearm and shoot
    from a distance. Which one is decided once, per officer, when it first
    engages, so an individual officer behaves consistently instead of
    flip-flopping mid-fight.

    The uniform (cap, vest, belt, boots) is real geometry drawn over the
    standard body by Sandbox._draw_uniform - the face itself is the ordinary
    human face, exactly as specified.
    """

    MAX_HEALTH = 155.0
    PUNCH_DAMAGE = (13.0, 21.0)
    PUNCH_INTERVAL = (0.50, 0.85)
    FIGHT_SPEED = 3.5
    TARGET_RANGE = 34.0

    # Odds an officer resolves an incident with the sidearm rather than
    # fists, when violence is enabled.
    DRAW_CHANCE = 0.55

    is_police = True
    acts_without_violence = True

    GREETINGS = [
        "Everything all right here?",
        "Move along, please.",
        "We've had reports.",
        "Stay back, please.",
        "Nothing to see here.",
        "Officer on patrol. Need any help?",
        "All quiet on this side of the room.",
        "Just doing a quick safety check.",
        "Keep the walkway clear, please.",
        "Have you seen anything unusual?",
        "I'm keeping an eye on the area.",
        "Looks calm enough for now.",
        "If you need help, just call out.",
        "Take it easy and give everyone space.",
        "I'm here to keep things from getting out of hand.",
        "Everything in order over here?",
    ]
    FOLLOWUPS = [
        "Keep it moving.",
        "Noted.",
        "Mm-hm.",
        "Stand clear.",
        "Thanks. I'll make a note of that.",
        "All right. Carry on, please.",
        "I'll check that out in a moment.",
        "Stay where I can see you.",
        "Good. Let's keep it that way.",
        "I appreciate the update.",
        "That's all I needed to know.",
        "Please keep the path open.",
        "I'll be nearby if you need me.",
        "Understood. Stay safe.",
        "Okay, back to my patrol.",
    ]

    def __init__(self, position, name="Officer"):
        # Officers are always adults - no child police.
        super().__init__(position, name=name, age=Human.AGE_ADULT)
        self.is_police = True
        self.health = self.MAX_HEALTH
        self.carries_gun = True      # has a holstered sidearm
        self.engage_style = None     # "melee" / "gun", decided on engaging
        self.mood = 0.1
        self.mood_target = 0.1

    # --------------------------------------------------------- targeting
    def _choose_hostile_target(self, npcs, violence=True):
        """Only ever interested in Jerks."""
        if not self.alive:
            return

        foe = self.opponent
        if foe is not None and foe.alive and foe in npcs \
                and getattr(foe, "hostile", False):
            return

        best = None
        best_d = self.TARGET_RANGE
        for other in npcs:
            if other is self or not other.alive:
                continue
            if not getattr(other, "hostile", False):
                continue                     # civilians are not our problem
            if other.state == self.STATE_PINNED:
                continue                     # already dealt with
            d = float(np.linalg.norm((other.pos - self.pos)[[0, 2]]))
            if d < best_d:
                best, best_d = other, d

        if best is None:
            if self.state in self.COMBAT_STATES and self.state != self.STATE_DOWN:
                self._combat_reset()
            self.opponent = None
            self.engage_style = None
            if self.has_gun:
                self.gun_drawn = 0.0
            return

        self.opponent = best

        if not violence:
            # Non-lethal: run them down and restrain them.
            self.engage_style = "pin"
            self.has_gun = False
            self.state = self.STATE_PIN
        else:
            if self.engage_style is None:
                self.engage_style = ("gun"
                                     if (self.carries_gun
                                         and random.random() < self.DRAW_CHANCE)
                                     else "melee")
            if self.engage_style == "gun":
                self.has_gun = True
                self.state = self.STATE_SHOOT
            else:
                self.state = (self.STATE_FIGHT if best_d <= self.PUNCH_RANGE
                              else self.STATE_HUNT)
        self.state_timer = 45.0

        # The Jerk fights back against whoever is on it, but only once armed
        # will it actively choose an officer as a target.
        if best.opponent is None and best.has_gun:
            best.opponent = self

    # ------------------------------------------------------------ pinning
    def _update_combat(self, dt, room, npcs):
        """Add the restraint branch, then defer to the shared combat code."""
        if self.state == self.STATE_PIN and self.alive:
            foe = self.opponent
            if foe is None or not foe.alive:
                self.pinning = None
                self.pin_time = 0.0
                self._combat_reset()
                return True

            d = foe.pos - self.pos
            d[1] = 0.0
            gap = float(np.linalg.norm(d))
            self.face_towards(foe.pos, dt, rate=300.0)

            if gap > self.PIN_RANGE:
                # still closing
                self.pin_time = 0.0
                step = m.normalise(d) * self.FIGHT_SPEED
                self.vel[0], self.vel[2] = step[0], step[2]
                self.pos[0] += self.vel[0] * dt
                self.pos[2] += self.vel[2] * dt
            else:
                # on top of them: wrestle, then hold them down
                self.vel[:] = 0.0
                self.pin_time += dt
                self.pinning = foe
                foe.pinned_by = self
                foe.state = self.STATE_PINNED
                foe.vel[:] = 0.0
                if self.pin_time >= self.PIN_DURATION:
                    foe.restrain()
            return True

        return super()._update_combat(dt, room, npcs)


class Jerk(Human):
    """A hostile NPC that picks fights with the humans.

    Everything about the body is a plain Human - same rig, same height, same
    walk - so the only things that identify a Jerk on sight are the face and
    what it does. That is deliberate: it reads as "one of them, but nasty"
    rather than as a different species.

    THE FACE
    --------
    The expression is pinned to match work/angry_ingame.png: hard V-shaped
    brows and a mouth that is very nearly a straight line, with the faintest
    upturn - the look of someone enjoying this. It is not a texture swap.
    The face is a rig, so the shape is produced by holding the mood pinned at
    full anger (which drives the brow tilt and drop) and then overriding the
    mouth back up to almost-flat, because plain anger alone pulls it into a
    frown and the reference is not frowning.

    THE BEHAVIOUR
    -------------
    Find the nearest living human, run at it, punch it until it goes down,
    then immediately pick the next nearest and repeat - until someone puts
    the Jerk down instead. Humans get a say in this: each one decides, on
    being targeted, whether to run or to swing back, and a human that fights
    can win, because both sides use the identical punch/health rules.

    With the global violence setting off, `update()` never runs the combat
    branch at all, so a Jerk just wanders and chats like anyone else. It
    keeps the angry face - it is still a jerk, it is simply not throwing
    hands.
    """

    # Shouted while hunting or squaring up. All three are recorded.
    TAUNTS = ("Come here!", "You want to go?", "Get out of my way.")

    # A Jerk is built for this: it hits harder and recovers faster than the
    # people it picks on, so an unarmed human that stands and fights is an
    # underdog rather than an even match - but not a guaranteed loser.
    MAX_HEALTH = 135.0
    PUNCH_DAMAGE = (14.0, 23.0)
    PUNCH_INTERVAL = (0.45, 0.75)
    FIGHT_SPEED = 3.6
    DOWN_TIME = (9.0, 14.0)

    # How far a Jerk will look for someone to hurt. The room is 46 m across,
    # so this covers all of it - they are not subtle.
    TARGET_RANGE = 40.0
    # ...and how far it will detour to grab a gun off the floor.
    GUN_SEEK_RANGE = 26.0

    # The reference face's mouth: essentially a straight line with the
    # faintest smile in it. 0.0 would be dead flat, 1.0 the drawn grin.
    # Calibrated, not guessed: rendered head-on and measured against
    # work/angry_ingame.png, whose mouth bows -2.85 px from ends to centre.
    # 0.06 reproduces -2.78 px; the old 0.14 bowed -6.65 px, far too curved.
    SMUG_MOUTH = 0.06

    GREETINGS = [
        "What are you looking at?",
        "Move.",
        "Yeah? And?",
        "Don't.",
        "You want to go?",
        "Get out of my way.",
        "This is your idea of fun?",
        "Don't stand so close.",
        "I was having a quiet moment.",
        "You always ask this many questions?",
        "Pick a direction and walk.",
        "I don't need a tour, thanks.",
        "Try not to make a mess of things.",
        "If you have a point, get to it.",
        "That all you wanted?",
        "Keep your plans to yourself.",
        "I was here first, just so you know.",
        "Go on, then. I'm listening.",
    ]
    FOLLOWUPS = [
        "Still here, then.",
        "Fascinating.",
        "Are you done?",
        "Whatever.",
        "I heard you the first time.",
        "That's not my problem.",
        "You can stop explaining now.",
        "I said what I said.",
        "Don't expect me to clap.",
        "Fine. What's your next big idea?",
        "I can wait longer than you can.",
        "That supposed to impress me?",
        "We're finished here.",
        "You always this persistent?",
        "Try asking someone else.",
        "I'll decide if I care later.",
    ]

    def __init__(self, position, name="Jerk"):
        # Jerks are always adults - that is rather the point of them.
        super().__init__(position, name=name, age=Human.AGE_ADULT)
        self.hostile = True
        self.health = self.MAX_HEALTH
        # start out already scowling rather than easing into it
        self.mood = -1.0
        self.mood_target = -1.0
        self.target_cooldown = 0.0
        # Set by the Sandbox each frame to the nearest unclaimed dropped gun,
        # because entities cannot see the prop list themselves.
        self.loose_gun = None

    # ------------------------------------------------------------- face
    def mood_ceiling(self):
        """Permanently furious - the mood can never drift back up."""
        return -1.0

    def _animate_face(self, dt, player):
        super()._animate_face(dt, player)
        f = self.face
        # Anger alone drags the mouth into a frown; the reference is a nearly
        # straight line with a slight upturn, so put it back. Fear (which a
        # Jerk only shows if it is losing badly) is allowed to override it.
        if self.fear <= 0.01:
            f.mouth_smile = self.SMUG_MOUTH
            f.mouth_width = 1.04

    # --------------------------------------------------------- targeting
    def _choose_hostile_target(self, npcs, violence=True):
        """Lock onto the nearest living human, and re-target when it drops.

        Only non-hostile NPCs are considered, so Jerks never fight each
        other - a room full of them would otherwise brawl amongst themselves
        and never get round to the humans.

        The PLAYER is the preferred victim whenever they are really there:
        with violence on (which is what runs this method at all) and
        "ignored by NPCs" off (which keeps the real player in the frame
        rather than the absent stand-in), a spawned Jerk comes for you.
        """
        if not self.alive:
            return

        # A dropped firearm outranks everything. Getting to it turns a
        # fist-fighter into a shooter, so it is worth breaking off for.
        if not self.has_gun and self.loose_gun is not None:
            gun_pos = np.asarray(self.loose_gun.pos, np.float32)
            gap = float(np.linalg.norm((gun_pos - self.pos)[[0, 2]]))
            if gap < self.GUN_SEEK_RANGE:
                self.state = self.STATE_FETCH
                self.state_timer = 20.0
                return

        foe = self.opponent
        player = getattr(self, "_player_ref", None)
        if foe is not None and foe.alive and (foe in npcs or foe is player
                or foe is getattr(self, "provoked_player", None)):
            return                       # current victim is still standing

        # Unarmed, a Jerk only picks on civilians - an officer is a fight it
        # would lose. Armed, it will take on anyone, police included.
        best = None
        best_d = self.TARGET_RANGE
        if (player is not None and hasattr(player, "take_hit")
                and player.alive):
            d = float(np.linalg.norm((player.pos - self.pos)[[0, 2]]))
            if d < best_d:
                best, best_d = player, d
        if best is None:
            for other in npcs:
                if other is self or not other.alive:
                    continue
                if getattr(other, "hostile", False):
                    continue                 # never fight another Jerk
                if getattr(other, "is_police", False) and not self.has_gun:
                    continue                 # outgunned; leave them alone
                d = float(np.linalg.norm((other.pos - self.pos)[[0, 2]]))
                if d < best_d:
                    best, best_d = other, d

        if best is None:
            # nobody left to pick on - stand down and wander
            if self.state in (self.STATE_HUNT, self.STATE_FIGHT):
                self._combat_reset()
            self.opponent = None
            return

        self.opponent = best
        if self.has_gun:
            self.state = self.STATE_SHOOT
        else:
            self.state = (self.STATE_FIGHT if best_d <= self.PUNCH_RANGE
                          else self.STATE_HUNT)
        self.state_timer = 30.0

        # The victim notices it is being hunted and makes its choice: bolt,
        # or stand and fight. Decided once per chase, then stuck to. (The
        # player has no say in this - you just get hit.)
        if best in npcs:
            if best.combat_decision is None:
                best.decide_response()
            if best.state not in (self.STATE_DOWN,) and not best.defeated:
                best.opponent = self
                if getattr(best, "is_police", False):
                    best.state = self.STATE_HUNT      # officers always engage
                else:
                    best.state = (self.STATE_FIGHT
                                  if best.combat_decision == "fight"
                                  else self.STATE_FLEE)
                best.state_timer = 8.0


class Weirdo(Human):
    """An odd human. That is the entire pitch.

    A Weirdo has a Human's health, speed, routine and personal space. It
    wanders, it notices the player, it can be shoved and knocked down. The
    only two differences:

      * its face is stuck in one permanently strange expression, chosen
        from its seed and held for life; and
      * when a Jerk comes near it runs away VERY weirdly - each Weirdo has
        its own silly gait out of weirdo.RUN_KINDS.

    It never fights. Like a child it always flees, but unlike a child it is
    a fully grown adult who simply does not deal with danger normally.

    Roughly one in three also wears a traffic cone as a dunce cap; that is
    drawn by Sandbox._draw_cone_hat, since entities own no geometry.
    """

    # Weirdos are always adults - a "weird child" is just a child.
    GREETINGS = [
        "The ceiling and I have reached an agreement.",
        "I was counting the quiet parts. There are seven.",
        "Do you hear that? Never mind, it stopped.",
        "I put my thought down somewhere around here.",
        "This room feels larger when nobody measures it.",
        "I have a question, but it walked away.",
        "The floor seems unusually certain of itself.",
        "I was just explaining something to the wall.",
        "Have you met the corner over there? Very polite.",
        "I think the lights know what time it is.",
        "Good evening, unless the clock changed again.",
        "I came in here to remember something.",
    ]
    FOLLOWUPS = [
        "That is almost exactly what the chair said.",
        "I'll ask the corner and get back to you.",
        "It makes sense if you tilt your head a little.",
        "I knew the answer, but it has gone quiet.",
        "Let's leave that thought where we found it.",
        "The room agrees. I can tell by the echo.",
        "That's a very interesting shape for a question.",
        "I should write that down on something imaginary.",
        "We may have to ask the ceiling.",
        "I think I understand. Or I understand the idea of it.",
        "The silence is nodding along.",
        "I will remember that after I forget it.",
    ]

    def __init__(self, position, name="Weirdo"):
        super().__init__(position, name=name, age=Human.AGE_ADULT)
        # Personal seed: everything odd about this individual derives from
        # it, so the same Weirdo looks and moves the same every frame.
        self.weirdo_seed = random.randrange(1, 1_000_000)
        self.face_kind = weirdo.face_kind(self.weirdo_seed)
        self.run_kind = weirdo.run_kind(self.weirdo_seed)
        self.wears_cone = weirdo.wears_cone(self.weirdo_seed)
        self.is_weirdo = True

        # Never fights back - see decide_response() on Human.
        self.can_fight = False

        # A Weirdo does not play tag; it is an adult, just an odd one.
        self.plays_tag = False

    # ------------------------------------------------------------- face
    def _animate_face(self, dt, player):
        """Hold the permanent expression.

        The base implementation is still run first so blinking, gaze
        tracking and speech all keep working; the Weirdo's expression is
        then stamped over the top. `idle_time` only ever drives a slow
        tremble - it never changes which expression is showing.
        """
        super()._animate_face(dt, player)
        weirdo.apply_face(self.face, self.weirdo_seed, self.idle_time)

    def face_overrides(self):
        """Per-eye gaze/pupil for the kinds that need a divergent stare."""
        return weirdo.face_overrides(self.weirdo_seed, self.idle_time)

    # -------------------------------------------------------------- run
    @property
    def running_weird(self):
        """True while it should be doing the silly run.

        Only while actually fleeing - a Weirdo strolling around town walks
        like anybody else, which is what makes the panic funny.
        """
        return self.state == self.STATE_FLEE and not self.defeated

    def _animate(self, dt, player):
        super()._animate(dt, player)
        if self.running_weird:
            weirdo.apply_run(self.pose, self.weirdo_seed, self.gait_phase)


class Room:
    """The big gray room the player spawns into."""

    def __init__(self, width=46.0, height=9.0, depth=46.0, thickness=1.0):
        self.size = np.array([width, height, depth], dtype=np.float32)
        self.half = self.size / 2.0
        self.thickness = thickness

    def colliders(self):
        w, h, d = self.size
        t = self.thickness
        hw, hd = w / 2.0, d / 2.0
        return [
            AABB((0, -t / 2, 0), (w + t * 2, t, d + t * 2)),          # floor
            AABB((0, h + t / 2, 0), (w + t * 2, t, d + t * 2)),       # ceiling
            AABB((0, h / 2, -hd - t / 2), (w + t * 2, h, t)),         # -Z wall
            AABB((0, h / 2, hd + t / 2), (w + t * 2, h, t)),          # +Z wall
            AABB((-hw - t / 2, h / 2, 0), (t, h, d + t * 2)),         # -X wall
            AABB((hw + t / 2, h / 2, 0), (t, h, d + t * 2)),          # +X wall
        ]
