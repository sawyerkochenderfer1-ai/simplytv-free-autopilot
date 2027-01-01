"""The driveable car: one car, three kinds of driver.

WHY A PROP AND NOT AN ENTITY
----------------------------
The game already has exactly one way of animating an object: a `Prop` with
a position, a velocity, a yaw and a resting flag. The car reuses all of it
- look-at picking, nudging, removal, the prop cache - and adds the parts
that are genuinely new in one place instead of spreading them through the
sandbox:

    * longitudinal + lateral tyre model with handbrake, so it accelerates,
      steers, slides and stops like a car rather than a walking player;
    * a seated/standing state machine for whoever is inside, which works
      the same for you, for a Jerk, and for nobody;
    * a driver-door lock that a Jerk can yank open from the outside;
    * the steering AI a Jerk uses to hunt people down in it;
    * the animation clock for the wheels, both doors, body lean and lights.

WHAT LIVES WHERE
----------------
The car owns its own motion. The Sandbox owns the world (NPCs, props,
colliders) and therefore does the run-overs, feeds the car its colliders
each frame, and draws it. Nothing in here imports the Sandbox; the sandbox
hands everything in.

THE CAR IS ALWAYS ON
--------------------
There is no key-turn ignition to fumble: a car sitting in the sandbox is
ready to drive, because that is more fun and less friction. The only thing
you cannot do is get into a car somebody else is already driving.

WHO IS ALLOWED IN
-----------------
    driver is None          -> anybody: seat the player if it is them
                               asking, or a Jerk if it has claimed it
    driver == "player"      -> the player can hop back in; a Jerk must
                               first throw them out
    driver == a Jerk        -> only that Jerk is in it
"""

import math
import random

import numpy as np

from . import mathutil as m
from .entities import AABB


class CarDriver:
    """A Jerk behind the wheel. One instance per car per Jerk, worked once.

    It is deliberately not a second AI system: it only produces a
    throttle, a steer and a brake each frame - exactly what the player's
    keys produce - so the car cannot tell who is driving. That is what
    makes a Jerk at the wheel just as lethal as you are.
    """

    def __init__(self, jerk):
        self.jerk = jerk
        self.target = None          # world point it is heading for
        self.retarget = 0.0         # seconds until it picks again
        self.circle = None          # (centre, radius, direction) for laps
        self.circle_t = 0.0
        self.stuck = 0.0            # seconds spent wedged against something
        self.reverse_t = 0.0        # >0 while it backs out of a jam
        self.victim = None          # NPC it got out to chase on foot
        self.chase_t = 0.0

    # ------------------------------------------------------------------
    def pick_target(self, car, room):
        """Where to drive next. Most of the time: at somebody."""
        half = np.asarray(room.half, np.float32) if room is not None \
            else np.array([40.0, 9.0, 40.0], np.float32)
        hx = float(half[0]) - 7.0
        hz = float(half[2]) - 7.0
        self.retarget = random.uniform(2.4, 4.2)
        self.circle = None
        self.circle_t = 0.0
        self.target = np.array([random.uniform(-hx, hx), 0.0,
                                random.uniform(-hz, hz)], np.float32)

        # sometimes drive laps instead, so a long session is not all
        # straight lines into walls
        if random.random() < 0.28 and hx > 10.0 and hz > 10.0:
            r = random.uniform(9.0, 15.0)
            cx = random.uniform(-hx + r, hx - r)
            cz = random.uniform(-hz + r, hz - r)
            self.circle = (np.array([cx, 0.0, cz], np.float32), r,
                           1.0 if random.random() < 0.5 else -1.0)
            self.circle_t = random.uniform(5.0, 8.0)

    # ------------------------------------------------------------------
    def update(self, car, room, npcs, dt):
        """Returns (throttle, steer, brake, handbrake)."""
        # ---- a passenger that made it out is chased on foot -------------
        if self.victim is not None:
            return self._foot_chase(car, dt)

        if self.target is None or self.retarget <= 0.0:
            self.pick_target(car, room)
        self.retarget -= dt

        # ---- aim at the nearest person, not just the waypoint -----------
        goal = self.target
        victim = self._nearest_victim(car, npcs)
        if victim is not None:
            vp = np.asarray(victim.pos, np.float32)
            vv = np.asarray(getattr(victim, "vel", np.zeros(3)), np.float32)
            lead = vp + vv * 0.35
            if car._dist_to(lead) < 30.0:
                goal = lead

        # ---- laps -------------------------------------------------------
        if self.circle is not None:
            c, r, d = self.circle
            self.circle_t -= dt
            if self.circle_t <= 0.0:
                self.circle = None
                self.target = None
                self.retarget = 0.0
            else:
                p = car.pos
                to_c = np.array([p[0] - c[0], 0.0, p[2] - c[2]], np.float32)
                ang = math.atan2(to_c[2], to_c[0]) + d * 0.55
                goal = c + np.array([math.cos(ang) * r, 0.0,
                                     math.sin(ang) * r], np.float32)

        # ---- steering ---------------------------------------------------
        to = np.asarray(goal, np.float32) - car.pos
        to[1] = 0.0
        dist = float(np.linalg.norm(to))
        if dist < 1e-4:
            return 0.0, 0.0, 0.4, False
        want = math.degrees(math.atan2(to[2], to[0]))
        off = m.shortest_angle(car.yaw, want)        # + means turn left
        steer = m.clamp(off / 38.0, -1.0, 1.0)

        # ---- the speed it wants -----------------------------------------
        want_speed = car.CRUISE
        if abs(off) > 14.0:
            want_speed *= m.clamp(1.0 - (abs(off) - 14.0) / 95.0, 0.30, 1.0)
        if dist < 9.0 and victim is None:
            want_speed = min(want_speed, max(4.0, dist * 0.9))
        if victim is not None:
            want_speed = max(want_speed, 6.5)

        speed = car.speed
        throttle = m.clamp((want_speed - speed) / 6.0, -1.0, 1.0)
        brake = 0.0
        if speed > want_speed + 2.0:
            throttle = 0.0
            brake = m.clamp((speed - want_speed) / 6.0, 0.0, 1.0)
        if abs(off) > 105.0 and speed > 3.0:
            # facing completely the wrong way: back up while turning
            throttle, brake = -0.7, 0.0

        # ---- unstick: ram, back out, try again --------------------------
        if abs(speed) < 0.6 and abs(throttle) > 0.3:
            self.stuck += dt
        else:
            self.stuck = max(0.0, self.stuck - dt * 2.0)
        if self.reverse_t > 0.0:
            self.reverse_t -= dt
            throttle, brake = -1.0, 0.0
            steer = -steer
        elif self.stuck > 1.2:
            self.reverse_t = random.uniform(0.9, 1.6)
            self.stuck = 0.0
            self.target = None
            self.retarget = 0.0

        # let the wheel drift now and then, like someone who does not
        # especially care whether they crash
        if random.random() < dt * 0.45:
            self.retarget = 0.0

        return throttle, steer, brake, False

    # ------------------------------------------------------------------
    @staticmethod
    def _nearest_victim(car, npcs):
        """Closest standing person in front of the car, within reach."""
        best, best_d = None, 30.0
        nose = np.asarray(car.pos, np.float32) + car.forward * 3.0
        for o in npcs:
            if getattr(o, "defeated", False) or not getattr(o, "alive", True):
                continue
            # a Jerk does not run over other Jerks - they are colleagues
            if getattr(o, "hostile", False):
                continue
            d = float(np.linalg.norm((np.asarray(o.pos, np.float32) - nose)[[0, 2]]))
            if d < best_d:
                best, best_d = o, d
        return best

    # ------------------------------------------------------------------
    def _foot_chase(self, car, dt):
        """Out of the car, hunting the person it just threw out."""
        v = self.victim
        self.chase_t -= dt
        j = self.jerk
        if (v is None or getattr(v, "defeated", False)
                or not getattr(v, "alive", True) or self.chase_t <= 0.0
                or j is not None and not getattr(j, "alive", True)):
            self.victim = None
            car.foot_driver = None
            if j is not None:
                j.state = j.STATE_HUNT
                j.state_timer = 6.0
            return 0.0, 0.0, 0.0, True

        j = v._player_ref if getattr(v, "is_player_ref", False) else j
        return 0.0, 0.0, 0.0, True


class Car:
    """The Sedan. One instance is spawned, driven, crashed and abandoned."""

    # ---- keys the driver uses ------------------------------------------
    # These are also handed to the spawn menu as its command hints, so the
    # HUD and the car can never drift apart.
    KEY_UP = "W"
    KEY_DOWN = "S"
    KEY_LEFT = "A"
    KEY_RIGHT = "D"
    KEY_HANDBRAKE = "SPACE"
    KEY_EXIT = "F"
    KEY_HORN = "H"

    # ---- dimensions, metres --------------------------------------------
    SIZE = (1.92, 1.34, 4.42)        # width, height, length
    HALF = (0.92, 0.62, 2.16)        # collision half-extents, a hair tighter
    WHEELBASE = 2.65

    # ---- performance ----------------------------------------------------
    # These are a whole class of car up from where they started. The old
    # numbers made a shopping trolley: 24 m/s flat out, one binary grip
    # figure, no gears, and a handbrake that only ever scrubbed speed. A
    # sedan you can throw at a bend wants a power curve, a torque split,
    # a gearbox with a redline, and a rear axle that will step out.
    CRUISE = 13.0            # the AI's preferred speed, m/s
    ENGINE_ACCEL = 8.2       # m/s^2 at the wheels in first
    BRAKE_ACCEL = 19.0       # a modern car pulls ~1.9 g on good tyres
    REVERSE_MAX = 7.5        # m/s backwards
    MAX_SPEED = 47.0         # 169 km/h, top of fifth
    DRAG = 0.00022           # quadratic drag: trims the very top end
    ROLLING = 0.55           # constant rolling resistance, m/s^2
    ENGINE_BRAKE = 2.2
    STEP_UP = 0.30           # ledges this tall get rolled over, not into
    HIT_MIN = 3.6            # forward speed that starts hurting people

    # ---- steering --------------------------------------------------------
    # Lock shrinks with speed, which is what stops a 47 m/s car from being
    # undriveable: at walking pace the wheels turn 34 degrees, at top speed
    # they turn about 7. It is the same trick every arcade racer uses and it
    # is invisible when it is tuned right.
    STEER_MAX = 34.0         # degrees of lock at a standstill
    STEER_MAX_FAST = 7.2     # degrees of lock at MAX_SPEED
    STEER_RATE = 7.4         # how fast the front wheels turn in
    STEER_RETURN = 9.5       # and how fast they centre when you let go
    WHEELBASE = 2.65

    # ---- tyre model ------------------------------------------------------
    # Front and rear are separate now. The front pair is where the steering
    # happens and it is always the grippier end (that is how a front-wheel
    # drive saloon is set up); the rear is what breaks away under a
    # handbrake, which is what makes a handbrake TURN the car instead of
    # just slowing it.
    GRIP_FRONT = 8.6         # lateral grip, per second
    GRIP_REAR = 7.6
    GRIP_REAR_HANDBRAKE = 1.05
    SLIP_OVERSTEER = 0.55    # how much sideways slip the rear tolerates

    # ---- gearbox ---------------------------------------------------------
    # Nothing shifts for you at the top end otherwise: a single-engine-curve
    # car accelerates to a wall and stops. Five ratios, a final drive and a
    # redline is enough to make the speedo mean something.
    # Chosen so that the redline in top gear IS the top speed, rather than
    # having a second, invisible speed limiter fight the gearbox: at 6800 rpm
    # in 5th the car is doing exactly MAX_SPEED, and each lower gear covers a
    # sensible band. That is why this is a tall final drive and not a real
    # saloon's 3.4 - the ratios are doing the job a taller 6th would.
    GEARS = (3.55, 2.30, 1.62, 1.22, 0.98)
    FINAL_DRIVE = 5.10
    WHEEL_R = 0.33
    REDLINE = 6800.0         # rpm
    IDLE_RPM = 850.0
    UPSHIFT_RPM = 6250.0
    DOWNSHIFT_RPM = 2100.0
    SHIFT_TIME = 0.26        # seconds of no drive while it changes

    # ---- weight transfer -------------------------------------------------
    # Stops the body from being a rigid slab on the road: dive under
    # braking, squat under power, roll into the outside of a turn.
    SUSPENSION = 5.2         # stiffness of the cosmetic body springs
    SUSPENSION_DAMP = 7.4

    # ---- driver interaction --------------------------------------------
    EXIT_SIDE = 1.55         # how far out the door you land
    SEAT_H = 0.51            # hip height above the road when seated
    SEAT_EYE_H = 1.24        # the player's eye, seated and beltless
    THROW_FORCE = 9.0

    def __init__(self, position, yaw=0.0):
        self.kind = "car"
        self.pos = np.array([position[0], 0.0, position[2]], np.float32)
        self.size = np.array(self.SIZE, np.float32)
        self.colour = (0.10, 0.35, 0.62)
        self.mesh_name = "box"
        self.yaw = float(yaw) % 360.0
        self.speed = 0.0            # signed, m/s along the car's nose
        self.slip = 0.0             # sideways speed at the rear, m/s
        self.vel = np.zeros(3, np.float32)
        self.spin = 0.0
        self.mass = 900.0
        self.dynamic = True
        self.resting = False

        # ---- who is in it ----------------------------------------------
        self.driver = None          # None / "player" / a Jerk
        self.driver_entered = 0.0
        self.ai = None              # CarDriver, made when a Jerk takes it
        self.foot_chase = None      # (jerk, victim, seconds) after a throw

        # ---- controls: player keys or the AI, same channel -------------
        self.throttle = 0.0         # -1..1
        self.steer = 0.0            # -1..1, + = left
        self.brake = 0.0            # 0..1
        self.handbrake = False
        self.remote = False         # driven by code this frame, not keys

        # ---- doors ------------------------------------------------------
        self.door_open = 0.0        # 0 shut .. 1 fully swung
        self.door_goal = 0.0
        # `door_locked` is the DRIVER's door only, and it is a real lock:
        # it gates getting in from outside, and it is the whole reason a
        # Jerk has to break a window instead of opening the door.
        self.door_locked = False
        self.window_broken = False  # driver's window, once a Jerk is done
        self.rattle_t = 0.0         # >0 while a Jerk hauls on the handle
        self.stage = None           # approach/rattle/smash/yank/drive
        self.stage_t = 0.0

        # ---- safety ------------------------------------------------------
        # The airbag is the one upgrade that changes how the car FEELS to be
        # in rather than how it drives: it turns a 100 km/h wall into a
        # survivable mistake instead of an instant knockout, and it is gone
        # afterwards, so the second crash is the one that hurts.
        self.airbags = True
        self.airbag_deployed = False
        self.airbag_t = 0.0         # >0 while the bag is inflating/out
        self.seatbelt = True        # off means the bag will not save you

        # ---- gearbox -----------------------------------------------------
        # Starts in first, out of gear while stopped. `rpm` is what the
        # tachometer and the engine note both read, so they can never
        # disagree about how hard the car is working.
        self.gear = 1
        self.rpm = self.IDLE_RPM
        self.shift_t = 0.0
        self.drive_force = 0.0      # 0..1, what the gearbox is passing on

        # ---- tyre slip, for smoke and for the steering feel --------------
        self.slip_front = 0.0
        self.slip_rear = 0.0
        self.slide_t = 0.0          # >0 while the rear is away

        # ---- animation --------------------------------------------------
        self.wheel_spin = 0.0       # degrees, accumulated from the ground
        self.steer_angle = 0.0      # visual front-wheel angle
        self.body_roll = 0.0
        self.body_pitch = 0.0
        self.roll_vel = 0.0
        self.pitch_vel = 0.0
        self.honk_t = 0.0
        self.braking_light = 0.0
        self.was_forward = 1.0      # +1 last time it moved forward, -1 back

        # ---- bookkeeping ------------------------------------------------
        self.just_hit = 0.0         # >0 for a moment after a collision
        self.impact = 0.0
        self.last_speed = 0.0
        self.hit_cooldowns = {}     # id(npc) -> seconds until it can be hit

    # ================================================================== #
    #  geometry helpers
    # ================================================================== #
    @property
    def aabb(self):
        """World AABB, sized to the car's current heading."""
        c, s = math.cos(math.radians(self.yaw)), math.sin(math.radians(self.yaw))
        ex = abs(c) * self.HALF[0] + abs(s) * self.HALF[2]
        ez = abs(s) * self.HALF[0] + abs(c) * self.HALF[2]
        return AABB((self.pos[0], self.HALF[1], self.pos[2]),
                    (ex * 2.0, self.HALF[1] * 2.0, ez * 2.0))

    @property
    def forward(self):
        a = math.radians(self.yaw)
        return np.array([math.cos(a), 0.0, math.sin(a)], np.float32)

    @property
    def right(self):
        """The car's own right-hand side, in world space.

        The model is drawn with rotate_y(90 - yaw); that rotation sends the
        model's +X to (cos(90-yaw), 0, -sin(90-yaw)) = (sin yaw, 0, -cos yaw).
        In this engine's handedness that is the driver's LEFT, which is
        where a left-hand-drive car's wheel belongs, so `right` is its
        negation and `driver_side` is +X itself.
        """
        a = math.radians(self.yaw)
        return np.array([-math.sin(a), 0.0, math.cos(a)], np.float32)

    @property
    def driver_side(self):
        """The car's left: where the wheel and the driver's door are."""
        a = math.radians(self.yaw)
        return np.array([math.sin(a), 0.0, -math.cos(a)], np.float32)

    @property
    def seat_pos(self):
        """Eye position of the driver: behind the wheel, looking out.

        The eye has to sit BEHIND the dashboard, not in it. The dash is
        the front of the cabin at about z = +0.55 in body terms, so an eye
        at +0.10 was inside the fascia with the windscreen a hand's width
        from the nose. Pulled back to -0.18 and lifted to 1.24, which is
        where somebody actually sits when they are driving this car.
        """
        # `forward` is the car's NOSE direction, and the cabin sits BEHIND
        # the windscreen - so the seat is a NEGATIVE way down the forward
        # axis. A positive offset here put the driver's eye under the
        # bonnet, looking out over the engine.
        return (self.pos + self.forward * -0.55 + self.driver_side * 0.34
                + np.array([0.0, self.SEAT_EYE_H, 0.0], np.float32))

    @property
    def seat_root(self):
        """Where a seated body's ROOT goes: hips on the cushion, feet down."""
        return (self.pos + self.forward * -0.55 + self.driver_side * 0.34
                + np.array([0.0, Car.SEAT_H, 0.0], np.float32))

    def driver_door_pos(self):
        """World centre of the driver door, just outside the panel."""
        return (self.pos + self.driver_side * 1.30 + self.forward * 0.28
                + np.array([0.0, 0.70, 0.0], np.float32))

    def exit_point(self):
        """Where a player stepping out of the driver door lands."""
        return self.pos + self.driver_side * self.EXIT_SIDE \
            + self.forward * 0.1

    def throw_point(self):
        """Where a Jerk's yank deposits the driver: on their back, clear."""
        return self.pos + self.driver_side * 2.2 + self.forward * 0.9

    def _dist_to(self, point):
        return float(np.linalg.norm((np.asarray(point, np.float32)
                                     - self.pos)[[0, 2]]))

    def contains_point(self, point, pad=1.2):
        d = np.asarray(point, np.float32) - self.pos
        f = float(np.dot(d[[0, 2]], self.forward[[0, 2]]))
        r = float(np.dot(d[[0, 2]], self.right[[0, 2]]))
        return abs(f) <= self.HALF[2] + pad and abs(r) <= self.HALF[0] + pad

    def behind_seat(self, eye_pos):
        """Is a point inside the bodywork, behind the windscreen?"""
        d = np.asarray(eye_pos, np.float32) - self.pos
        f = float(np.dot(d[[0, 2]], self.forward[[0, 2]]))
        r = float(np.dot(d[[0, 2]], self.right[[0, 2]]))
        return (-1.9 <= f <= 0.55) and abs(r) <= 0.95 and d[1] < 1.62

    # ================================================================== #
    #  who gets in / out
    # ================================================================== #
    @property
    def occupied(self):
        return self.driver is not None

    @property
    def free_for_player(self):
        return self.driver is None or self.driver == "player"

    @property
    def jerk_driving(self):
        return self.driver is not None and self.driver != "player"

    def seat_player(self):
        """Take the wheel. The car is running; there is nothing to turn on."""
        self.driver = "player"
        self.driver_entered = 0.0
        self.throttle = self.steer = self.brake = 0.0
        self.handbrake = False
        self.ai = None
        self.stage = None
        self.stage_t = 0.0
        self.door_goal = 0.0
        # You pull the door shut behind you and it locks: the default
        # state of a car you are driving. L unlocks it, which is the only
        # thing that decides whether a Jerk can yank the handle.
        self.door_locked = True
        self.foot_chase = None
        self.speed = m.clamp(self.speed, -1.5, 1.5)   # a gentle roll

    def seat_jerk(self, jerk, ai=None):
        """A Jerk drops into the seat and slams the door."""
        self.driver = jerk
        self.driver_entered = 0.0
        self.ai = ai or CarDriver(jerk)
        self.ai.victim = None
        self.stage = None
        self.stage_t = 0.0
        self.foot_chase = None
        self.door_goal = 0.0
        self.door_locked = True     # it is HIS car now
        # He is not hidden: he is IN the car, in the driver's seat, and
        # the whole point of the smoked glass is that you can watch him
        # through it. `driving_car` is what puts him into the seated pose.
        jerk.visible = True
        jerk.driving_car = self
        jerk.vel[:] = 0.0
        jerk.state = jerk.STATE_HUNT
        jerk.state_timer = 60.0
        self.handbrake = False
        self.speed = m.clamp(self.speed, -1.5, 1.5)

    def leave_jerk(self, side=1.0):
        """Get a Jerk out beside the car; returns it so the sandbox can fix it."""
        j = self.driver
        self.driver = None
        self.ai = None
        if j is not None and not isinstance(j, str):
            off = self.right * (1.7 * side) + self.forward * 0.8
            j.pos = np.array([self.pos[0] + off[0], 0.0,
                              self.pos[2] + off[2]], np.float32)
            j.vel[:] = 0.0
            j.visible = True
        self.throttle = self.steer = self.brake = 0.0
        self.handbrake = True
        self.door_locked = False
        return j

    # ================================================================== #
    #  physics
    # ================================================================== #
    def update(self, dt, colliders=(), room=None):
        """One physics tick. The sandbox feeds it the world's colliders."""
        dt = min(max(dt, 1e-4), 0.05)
        self.driver_entered += dt
        self.rattle_t = max(0.0, self.rattle_t - dt)
        if self.airbag_t > 0.0:
            self.airbag_t = max(0.0, self.airbag_t - dt * 0.62)

        # ---- door animation ---------------------------------------------
        self.door_open = m.smooth_to(self.door_open, self.door_goal,
                                     6.4 if self.door_goal > self.door_open
                                     else 9.0, dt)
        if self.door_open > 0.997:
            self.door_open = 1.0
        if self.door_open < 0.003:
            self.door_open = 0.0

        # ---- gearbox first: it decides how much torque reaches the road --
        self._update_gearbox(dt)

        # ---- longitudinal ----------------------------------------------
        v = self.speed
        accel = 0.0
        # Drive is limited by gear and shift. Both pedals are analogue:
        # `throttle` and `brake` are 0..1 from a pad trigger or 0/1 from a
        # key, and the car cannot tell which it was handed.
        if self.throttle > 0.0:
            # No hard speed clamp here any more: the redline in top gear
            # decides the top speed, and drag trims the last few km/h, which
            # is what makes the car feel like it runs out of breath rather
            # than hitting an invisible wall.
            accel += self.ENGINE_ACCEL * self.drive_force * self.throttle
        elif self.throttle < 0.0:
            if v > 0.4:
                accel -= self.BRAKE_ACCEL * min(1.0, -self.throttle)
            else:
                accel += self.ENGINE_ACCEL * 0.55 * self.throttle
        if self.brake > 0.0 and abs(v) > 0.06:
            accel -= math.copysign(self.BRAKE_ACCEL * self.brake, v)
        if self.handbrake and abs(v) > 0.06:
            accel -= math.copysign(self.BRAKE_ACCEL * 0.72, v)
        if self.handbrake and abs(v) <= 0.06:
            v = 0.0
        if (abs(self.throttle) < 0.02 and self.brake < 0.02
                and not self.handbrake and abs(v) > 0.04):
            accel -= math.copysign(self.ENGINE_BRAKE, v)
        # Two resistances, not one: rolling is constant and dominates at low
        # speed, drag is quadratic and is what actually sets the top speed.
        accel -= math.copysign(self.ROLLING + self.DRAG * v * v, v)

        v += accel * dt
        if self.brake > 0.0 and v * self.speed < 0.0:
            v = 0.0        # brakes stop you; they do not reverse you
        v = m.clamp(v, -self.REVERSE_MAX, self.MAX_SPEED)
        if abs(v) < 0.03 and abs(self.throttle) < 0.02:
            v = 0.0
        self.speed = v

        # ---- steering ---------------------------------------------------
        # Speed-sensitive lock: the wheels turn less the faster you go, so
        # a top-speed car is not a spinning top with a steering wheel.
        fast = m.clamp(abs(v) / self.MAX_SPEED, 0.0, 1.0)
        lock = self.STEER_MAX + (self.STEER_MAX_FAST - self.STEER_MAX) * \
            (fast ** 0.72)
        rate = self.STEER_RATE if abs(self.steer) > 0.05 else self.STEER_RETURN
        self.steer_angle = m.smooth_to(self.steer_angle,
                                       self.steer * lock, rate, dt)
        # A handbrake turn is the handbrake LOOSENING the rear axle, not a
        # brake that happens to be on: allowing a little extra yaw while it
        # is held is what lets the back swing round.
        turn_boost = 1.0
        if self.handbrake and abs(v) > 4.0:
            turn_boost = 1.55
        if abs(v) > 0.15:
            yaw_rate = (v / self.WHEELBASE) * math.tan(
                math.radians(self.steer_angle)) * turn_boost
            self.yaw = (self.yaw + math.degrees(yaw_rate) * dt) % 360.0

        # ---- tyres scrub off sideways motion ---------------------------
        # The rear grip is what lets go under a handbrake, so the car slews
        # before it stops rather than staying glued and slowing down.
        grip_rear = (self.GRIP_REAR_HANDBRAKE if self.handbrake
                     else self.GRIP_REAR)
        grip_front = self.GRIP_FRONT
        want = self.forward * v
        old = np.asarray(self.vel, np.float32)
        # project the old velocity onto the car's own axes so front and rear
        # can be damped differently: the forward axis always follows, the
        # lateral axis is the one that decides whether the car slides
        fwd = self.forward
        right = self.right
        f_old = float(np.dot(old, fwd))
        r_old = float(np.dot(old, right))
        # forward component snaps quickly (wheels roll); lateral is tyres
        f_new = f_old + (v - f_old) * (1.0 - math.exp(-9.0 * dt))
        lat_grip = (grip_front + grip_rear) * 0.5
        r_new = r_old * math.exp(-lat_grip * dt)
        self.slip = r_new
        self.slip_front = abs(r_old) * 0.5
        self.slip_rear = abs(r_old)
        self.vel = (fwd * f_new + right * r_new).astype(np.float32)
        move = self.vel * dt

        # ---- how far out of shape the car is ---------------------------
        slid = abs(self.slip)
        if slid > 2.2:
            self.slide_t = max(self.slide_t, 0.22)
        else:
            self.slide_t = max(0.0, self.slide_t - dt)

        # ---- integrate, sliding off walls and up kerbs ------------------
        self.just_hit = max(0.0, self.just_hit - dt)
        for axis in (0, 2):
            step = float(move[axis])
            if abs(step) < 1e-7:
                continue
            trial = self.pos.copy()
            trial[axis] += step
            if not self._blocked(trial, colliders):
                self.pos[axis] = trial[axis]
                continue
            lifted = trial.copy()
            lifted[1] += self.STEP_UP
            if not self._blocked(lifted, colliders):
                self.pos[axis] = lifted[axis]
                continue
            speed_hit = abs(v)
            self.pos[axis] -= step * 0.55
            self.vel[axis] = -self.vel[axis] * 0.16
            self.speed = v * (0.18 if speed_hit > 3.0 else 0.0)
            if speed_hit > 3.0:
                self.just_hit = 0.35
                self.impact = speed_hit

        # ---- room bounds -------------------------------------------------
        # A hard STOP at the wall, not a soft one. The City is a long strip
        # and a car at 160 km/h reaches its end in a few seconds; a boundary
        # that only multiplied speed by 0.4 let it roll out past the map,
        # where the chase camera followed it into empty sky.
        #
        # It is deliberately NOT a crash. The map edge is an invisible
        # boundary of the sandbox, not a wall you can see and avoid, so
        # treating it as an impact meant a long straight run punished the
        # player for reaching the end of the street - with the airbag, and
        # then without it. It stops the car and says nothing.
        if room is not None:
            half = np.asarray(room.half, np.float32)
            half_extent = (self.HALF[0], self.HALF[2])
            for i, ax in enumerate((0, 2)):
                # Each axis uses ITS OWN half-extent of the car. This used
                # the length (HALF[2]) on both, which pulled the invisible
                # boundary 1.24 m inside the real wall on the width axis -
                # the car stopped dead in open floor while still 2.4 m short
                # of the wall, which looked like a phantom collider.
                lim = float(half[ax]) - half_extent[i] - 0.25
                if self.pos[ax] > lim:
                    self.pos[ax] = lim
                    self.speed = 0.0
                    self.vel[ax] = 0.0
                elif self.pos[ax] < -lim:
                    self.pos[ax] = -lim
                    self.speed = 0.0
                    self.vel[ax] = 0.0

        # ---- cosmetic: wheels, lean, lights -------------------------------
        if abs(v) > 0.02:
            self.was_forward = 1.0 if v >= 0.0 else -1.0
        self.wheel_spin = (self.wheel_spin
                           + (v * dt * 57.2958 / 0.33) * self.was_forward) % 360.0
        target_roll = -self.steer_angle / self.STEER_MAX * m.clamp(
            abs(v) / 12.0, 0.0, 1.0) * 4.2
        target_pitch = m.clamp(accel * -0.24, -3.2, 3.2)
        self.roll_vel += (target_roll - self.body_roll) * 26.0 * dt
        self.roll_vel *= math.exp(-9.0 * dt)
        self.body_roll += self.roll_vel * dt
        self.pitch_vel += (target_pitch - self.body_pitch) * 22.0 * dt
        self.pitch_vel *= math.exp(-9.0 * dt)
        self.body_pitch += self.pitch_vel * dt
        self.braking_light = 1.0 if (
            self.brake > 0.05
            or (self.throttle < -0.1 and v > 0.4)
            or self.handbrake) else 0.0
        self.honk_t = max(0.0, self.honk_t - dt)
        self.last_speed = v

        # hit cooldowns tick down here, not in the sandbox: there is one
        # clock per car and this is it
        for key in list(self.hit_cooldowns):
            self.hit_cooldowns[key] -= dt
            if self.hit_cooldowns[key] <= 0.0:
                del self.hit_cooldowns[key]

    # ================================================================== #
    #  gearbox
    # ================================================================== #
    def _update_gearbox(self, dt):
        """Pick a gear, move the tacho, and decide how much torque gets out.

        The ratios are the interesting part. Road speed maps to engine speed
        through the selected ratio and the final drive:

            rpm = v / (wheel circumference) * 60 * ratio * final

        which is all a tacho needs. What it BUYS the game is a car that
        accelerates hard off the line, pulls through the middle and runs out
        of revs at the top of fifth - a single engine curve just ramps to a
        wall. And because the ratio changes what the note is, the audio and
        the dashboard can both read `rpm` and stay honest.
        """
        v = abs(self.speed)
        if self.shift_t > 0.0:
            self.shift_t = max(0.0, self.shift_t - dt)
            self.drive_force = 0.0          # clutch is out
            return

        # reverse and neutral do not use the ratios
        if self.speed < -0.25:
            self.gear = -1
            target = self.IDLE_RPM + v * 145.0
            self.rpm = m.smooth_to(self.rpm, min(target, self.REDLINE * 0.8),
                                   8.0, dt)
            self.drive_force = 0.55
            return
        if v < 0.35 and abs(self.throttle) < 0.02:
            self.gear = 0                    # idling at a standstill
            self.rpm = m.smooth_to(self.rpm, self.IDLE_RPM, 5.0, dt)
            self.drive_force = 0.0
            return

        if self.gear < 1:
            self.gear = 1
        ratio = self.GEARS[self.gear - 1]
        self.rpm = max(self.IDLE_RPM, v / (2.0 * math.pi * self.WHEEL_R)
                       * 60.0 * ratio * self.FINAL_DRIVE)

        # ---- shift up -------------------------------------------------
        if self.rpm > self.UPSHIFT_RPM and self.gear < len(self.GEARS):
            self.gear += 1
            self.shift_t = self.SHIFT_TIME
            return
        # ---- shift down ------------------------------------------------
        # Only shift down when the next gear would not immediately put it
        # back over the top, which is what stops it hunting on a hill.
        if self.gear > 1 and self.rpm < self.DOWNSHIFT_RPM:
            lower = self.GEARS[self.gear - 2]
            next_rpm = (v / (2.0 * math.pi * self.WHEEL_R) * 60.0
                        * lower * self.FINAL_DRIVE)
            if next_rpm < self.UPSHIFT_RPM * 0.92:
                self.gear -= 1
                self.shift_t = self.SHIFT_TIME
                return

        # ---- torque curve ---------------------------------------------
        # Roughly bell-shaped against the rev range: gutless at idle, fat in
        # the middle, tailing off towards the redline. Normalised so first
        # gear at the bottom of the band gives close to full acceleration.
        frac = m.clamp((self.rpm - self.IDLE_RPM)
                       / (self.REDLINE - self.IDLE_RPM), 0.0, 1.0)
        torque = 0.42 + 0.88 * math.sin(math.pi * min(1.0, frac * 1.06))
        # Wheel force follows the engine torque times the total reduction,
        # normalised against first gear so 1.0 is "as hard as this car can
        # ever pull". That is why it accelerates off the line and then runs
        # out of puff - exactly the way the ratios say it should.
        reduction = ratio / self.GEARS[0]
        self.drive_force = m.clamp(torque * reduction, 0.02, 1.0)

    def gear_changed(self):
        """True for a moment after each shift, for the sound and the HUD."""
        return self.shift_t > 0.0

    def _blocked(self, pos, colliders):
        lo, hi = self._bounds(pos)
        for c in colliders:
            if m.aabb_overlap(lo, hi, c.min, c.max):
                if c.max[1] - float(pos[1]) < 0.44:
                    continue              # kerbs and lids, not walls
                return True
        return False

    def _bounds(self, pos):
        c, s = math.cos(math.radians(self.yaw)), math.sin(math.radians(self.yaw))
        ex = abs(c) * self.HALF[0] + abs(s) * self.HALF[2]
        ez = abs(s) * self.HALF[0] + abs(c) * self.HALF[2]
        lo = np.array([pos[0] - ex, 0.14, pos[2] - ez], np.float32)
        hi = np.array([pos[0] + ex, self.HALF[1] * 2.0, pos[2] + ez],
                      np.float32)
        return lo, hi

    # ================================================================== #
    #  the driver door: yanked open from the outside, slammed from inside
    # ================================================================== #
    def open_driver_door(self):
        self.door_goal = 1.0

    def lock_driver_door(self):
        """Slam the door and lock it - the player is staying in."""
        self.door_goal = 0.0
        self.door_locked = True

    def set_door_locked(self, locked):
        """Lock or unlock the driver's door. Returns the new state.

        Locking a door that is standing open shuts it first - you cannot
        lock a door you have left swinging, and a lock you can set on an
        open door would be a lock that does nothing.
        """
        self.door_locked = bool(locked)
        if self.door_locked:
            self.door_goal = 0.0
        return self.door_locked

    def deploy_airbag(self):
        """Fire the driver's airbag. Returns False if already gone.

        A bag is a one-shot: once it has gone off it hangs limp and cannot
        deploy a second time, which is exactly why the SECOND crash at speed
        is the one that ends the run.
        """
        if self.airbag_deployed:
            return False
        self.airbag_deployed = True
        self.airbag_t = 1.0
        return True

    def crash_absorb(self, severity):
        """How much of a crash this car takes for you, 0..1.

        Returns the fraction of the damage the occupant KEEPS - so a lower
        number is better, and the belt and an unspent airbag both lower it.

        The subtlety that was nearly shipped as a bug: "the bag has fired"
        and "the bag is available" are different questions. A bag that has
        already gone off offers no protection at all, so a spent car must
        score WORSE than one that is about to fire - otherwise the first
        crash makes the car SAFER, which is exactly backwards.
        """
        keep = 1.0
        if self.seatbelt:
            keep *= 0.62
        if not self.airbag_deployed:
            keep *= 0.45              # an airbag is about to eat this crash
        elif self.airbag_t > 0.0:
            keep *= 0.50              # it is out right now and still absorbing
        # a spent bag with the belt on lands at 0.62: survivable at low
        # speed, not at high
        return m.clamp(keep, 0.0, 1.0)

    def smash_driver_window(self):
        """Put an elbow through the driver's window. The door stays locked.

        This is the answer to a locked door: it does not open, and the
        Jerk does not need it to. Returns False if the glass is already
        gone, so the caller only fires the sound once.
        """
        if self.window_broken:
            return False
        self.window_broken = True
        return True

    # ================================================================== #
    #  what it can do to people
    # ================================================================== #
    def forward_speed(self):
        return float(np.dot(self.vel, self.forward))

    def sweep_points(self, n=9):
        """Points down the car's centre line, for run-overs and look-at."""
        f = self.forward
        out = []
        for i in range(n):
            t = -self.HALF[2] * 0.9 + (self.HALF[2] * 1.8) * (i / (n - 1.0))
            out.append(self.pos + f * t)
        return out
