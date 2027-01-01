"""First-person player controller.

WASD to walk, Space to jump, mouse-drag to look, right click to interact.

The player is a capsule approximated by an axis-aligned box for collision.
The body is never drawn - the camera sits at eye height inside it, so the
player is invisible in first person, as requested.
"""

import math

import numpy as np

from . import mathutil as m

EYE_HEIGHT = 1.68
PLAYER_RADIUS = 0.34
PLAYER_HEIGHT = 1.82

WALK_SPEED = 4.6
SPRINT_SPEED = 7.6
ACCEL = 52.0
FRICTION = 11.0
AIR_CONTROL = 0.28

GRAVITY = -19.6
JUMP_SPEED = 6.6

# Knockback decays on its own curve, separate from ordinary movement.
# Survive Bizar used the same idea (kb_vx / kb_vz with an exp decay), so the
# convention is carried over here.
KNOCK_DAMP = 3.4

# ---- vitals, shown on the HUD --------------------------------------------
MAX_HEALTH = 100.0
MAX_STAMINA = 100.0
STAMINA_DRAIN = 22.0        # per second of sprinting
STAMINA_REGEN = 16.0        # per second while not sprinting
EXHAUSTED_CLEAR = 25.0      # recover this much before sprinting unlocks
HEALTH_REGEN = 3.0          # per second after a quiet spell
HEALTH_REGEN_AFTER = 6.0    # seconds without taking damage
KNOCKOUT_TIME = 3.2         # seconds flat on the floor at zero health
REVIVE_HEALTH = 50.0        # what you get back up with
HIT_FLASH = 0.45            # seconds of red (or gold) edge flash per hit

MOUSE_SENS = 0.14
PITCH_LIMIT = 89.0


class Player:
    def __init__(self, position=(0.0, 0.0, 0.0), yaw=0.0, pitch=0.0):
        self.pos = np.array(position, dtype=np.float32)
        self.vel = np.zeros(3, dtype=np.float32)
        self.yaw = float(yaw)
        self.pitch = float(pitch)
        self.on_ground = False

        # External impulses (an NPC shoving you) live here rather than in
        # self.vel. Ordinary movement rewrites vel every frame from the WASD
        # wish vector, so anything written straight into it is erased before
        # it can move you. Keeping the shove separate lets it decay on its own
        # terms while you stay in control of your own walking.
        self.knock = np.zeros(3, dtype=np.float32)
        self.shove_timer = 0.0          # brief stagger window, for feedback

        # ---- vitals ------------------------------------------------------
        # Health and stamina, read by the HUD. The two cheat flags are
        # refreshed from the Settings page every frame by the Sandbox - the
        # player itself does not know where they come from.
        self.health = MAX_HEALTH
        self.stamina = MAX_STAMINA
        self.since_damage = 999.0
        self.exhausted = False          # sprint locked until stamina recovers
        self.invincible = False         # hits land, damage does not
        self.infinite_stamina = False
        self.downed = False             # knocked out at zero health
        self.down_timer = 0.0
        self.just_downed = False        # one-shot flags for the Sandbox
        self.just_revived = False
        self.hurt_flash = 0.0           # red edge flash on taking a hit
        self.hit_blocked = 0.0          # gold flash: hit absorbed, no damage
        self.view_height = EYE_HEIGHT   # sinks toward the floor when downed
        self.last_attacker = None

    # ------------------------------------------------------------- view
    @property
    def eye(self):
        return self.pos + np.array([0.0, self.view_height, 0.0],
                                  dtype=np.float32)

    @property
    def alive(self):
        """Same contract as Human.alive - False while knocked out."""
        return not self.downed

    @property
    def forward(self):
        return m.yaw_pitch_to_dir(self.yaw, self.pitch)

    @property
    def forward_flat(self):
        return m.normalise(m.yaw_pitch_to_dir(self.yaw, 0.0))

    @property
    def right_flat(self):
        return m.normalise(np.cross(self.forward_flat, np.array([0, 1, 0], np.float32)))

    # ------------------------------------------------------- knockback
    def apply_knock(self, direction, force=7.0, lift=0.0):
        """Shove the player. `direction` is a world vector; y is ignored."""
        d = np.array([direction[0], 0.0, direction[2]], dtype=np.float32)
        n = float(np.linalg.norm(d))
        if n < 1e-5:
            return
        self.knock += d / n * float(force)
        if lift > 0.0:
            self.vel[1] = max(self.vel[1], float(lift))
            self.on_ground = False
        self.shove_timer = max(self.shove_timer, 0.45)

    # ------------------------------------------------------------- damage
    def take_hit(self, damage, attacker=None):
        """Absorb a punch or a bullet. Returns True if this one put us down.

        The same contract as Human.take_hit, so the NPCs' combat code can
        treat the player as just another opponent - the Jerk's punches land
        here without knowing they are not hitting another NPC.

        Invincibility absorbs the hit: the swing still connects (you are
        still shoved and the gold flash still fires), the health simply
        does not move.
        """
        if self.downed:
            return False
        self.last_attacker = attacker
        self.hurt_flash = HIT_FLASH
        # a landed hit shoves you away from whoever threw it
        if attacker is not None and hasattr(attacker, "pos"):
            self.apply_knock(self.pos - attacker.pos, force=3.2, lift=0.45)
        else:
            self.shove_timer = max(self.shove_timer, 0.3)
        if self.invincible:
            self.hit_blocked = HIT_FLASH
            return False
        self.health = max(0.0, self.health - float(damage))
        self.since_damage = 0.0
        if self.health <= 0.0:
            self.knock_down()
            return True
        return False

    def knock_down(self):
        """Beaten unconscious. You stay down a moment, then get back up.

        Deliberately not the NPC's permanent defeat: this is a sandbox, so
        the player is only ever temporarily out of the round.
        """
        if self.downed:
            return
        self.downed = True
        self.just_downed = True
        self.down_timer = KNOCKOUT_TIME
        self.health = 0.0
        self.knock[:] = 0.0
        self.vel[:] = 0.0

    def look(self, dx, dy, sensitivity=MOUSE_SENS):
        self.yaw += dx * sensitivity
        self.pitch = m.clamp(self.pitch - dy * sensitivity, -PITCH_LIMIT, PITCH_LIMIT)
        self.yaw %= 360.0

    # -------------------------------------------------------- collision
    def _bounds(self, pos):
        half = np.array([PLAYER_RADIUS, 0.0, PLAYER_RADIUS], dtype=np.float32)
        lo = pos - half
        hi = pos + half
        lo[1] = pos[1]
        hi[1] = pos[1] + PLAYER_HEIGHT
        return lo, hi

    def _collides(self, pos, colliders):
        lo, hi = self._bounds(pos)
        for c in colliders:
            if m.aabb_overlap(lo, hi, c.min, c.max):
                return True
        return False

    def _resolve_axis(self, axis, delta, colliders):
        """Move along one axis, cancelling the move if it would tunnel."""
        if abs(delta) < 1e-6:
            return
        candidate = self.pos.copy()
        candidate[axis] += delta
        if not self._collides(candidate, colliders):
            self.pos = candidate
            return

        # step up small ledges when moving horizontally
        if axis in (0, 2):
            stepped = candidate.copy()
            stepped[1] += 0.55
            if not self._collides(stepped, colliders):
                lowered = stepped.copy()
                for _ in range(11):
                    trial = lowered.copy()
                    trial[1] -= 0.05
                    if self._collides(trial, colliders):
                        break
                    lowered = trial
                self.pos = lowered
                return

        self.vel[axis] = 0.0
        if axis == 1 and delta < 0:
            self.on_ground = True

    # ------------------------------------------------------------ update
    def update(self, dt, wish_dir, jump, sprint, colliders):
        dt = min(dt, 0.05)                      # clamp so a hitch can't tunnel

        self.hurt_flash = max(0.0, self.hurt_flash - dt)
        self.hit_blocked = max(0.0, self.hit_blocked - dt)
        self.since_damage += dt

        # ---- knocked out: flat on the floor until the timer runs out -----
        if self.downed:
            self.down_timer -= dt
            self.view_height = m.smooth_to(self.view_height, 0.45, 9.0, dt)
            self.knock[:] = 0.0
            self.vel[:] = 0.0
            if self.down_timer <= 0.0:
                self.downed = False
                self.just_revived = True
                self.health = REVIVE_HEALTH
                self.since_damage = 0.0
            return

        self.view_height = m.smooth_to(self.view_height, EYE_HEIGHT, 7.0, dt)

        # ---- vitals ------------------------------------------------------
        # Health trickles back after a quiet spell. Sprinting spends stamina;
        # running it dry locks sprint out until it has recovered a bit.
        if self.since_damage >= HEALTH_REGEN_AFTER and self.health > 0.0:
            self.health = min(MAX_HEALTH, self.health + HEALTH_REGEN * dt)
        if self.infinite_stamina:
            self.stamina = MAX_STAMINA
            self.exhausted = False
        elif self.exhausted and self.stamina >= EXHAUSTED_CLEAR:
            self.exhausted = False

        wish = np.array([wish_dir[0], 0.0, wish_dir[2]], dtype=np.float32)
        moving = float(np.linalg.norm(wish)) > 1e-5
        if sprint and not self.exhausted and self.stamina > 0.0 and moving:
            self.stamina = max(0.0, self.stamina - STAMINA_DRAIN * dt)
            if self.stamina <= 0.0:
                self.exhausted = True
                sprint = False
        elif not self.infinite_stamina:
            self.stamina = min(MAX_STAMINA, self.stamina + STAMINA_REGEN * dt)

        speed = SPRINT_SPEED if sprint else WALK_SPEED
        if moving:
            wish = m.normalise(wish) * speed

        control = 1.0 if self.on_ground else AIR_CONTROL
        horiz = np.array([self.vel[0], 0.0, self.vel[2]], dtype=np.float32)
        horiz += (wish - horiz) * min(1.0, ACCEL * control * dt / max(speed, 1e-3))

        if self.on_ground and np.linalg.norm(wish) < 1e-5:
            damp = max(0.0, 1.0 - FRICTION * dt)
            horiz *= damp

        self.vel[0], self.vel[2] = horiz[0], horiz[2]

        if self.shove_timer > 0.0:
            self.shove_timer = max(0.0, self.shove_timer - dt)

        if jump and self.on_ground:
            self.vel[1] = JUMP_SPEED
            self.on_ground = False

        self.vel[1] += GRAVITY * dt

        # Knockback is applied to the MOVE, not to self.vel.
        #
        # self.vel is recomputed every frame from the wish vector, so a shove
        # written into it is erased immediately. But feeding it back in also
        # fails: `horiz` reads self.vel at the top of the next frame, so the
        # shove would compound into itself and accelerate without limit. That
        # bug turned a 9.5 m/s barge into a 60 m/s catapult.
        #
        # Keeping the impulse in its own vector and only adding it at the
        # integration step means it pushes exactly once per frame, decays on
        # its own curve, and never contaminates the walking model.
        was_ground = self.on_ground
        self.on_ground = False
        self._resolve_axis(0, float((self.vel[0] + self.knock[0]) * dt),
                           colliders)
        self._resolve_axis(2, float((self.vel[2] + self.knock[2]) * dt),
                           colliders)
        self._resolve_axis(1, float(self.vel[1] * dt), colliders)

        if float(np.linalg.norm(self.knock)) > 0.05:
            self.knock *= math.exp(-KNOCK_DAMP * dt)
        else:
            self.knock[:] = 0.0

        # keep the flag stable when walking along the floor
        if not self.on_ground and was_ground and abs(self.vel[1]) < 1e-3:
            probe = self.pos.copy()
            probe[1] -= 0.06
            if self._collides(probe, colliders):
                self.on_ground = True
