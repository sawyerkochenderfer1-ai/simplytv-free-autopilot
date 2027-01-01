"""Xbox controller support, with no controller required.

WHAT THIS IS FOR
----------------
The game is playable with a keyboard and mouse and always will be, but a
sandbox of this shape wants a pad: analogue steering and triggers are worth
more here than they are in most games, and a car you can only drive with
binary keys skips a whole range of speed. So this module makes a pad a
first-class input, not a bolt-on: every frame it produces an ordinary
`PadState` that the sandbox reads, and the keyboard path is untouched
alongside it.

WHY `pygame._sdl2.controller` AND NOT `pygame.joystick`
-------------------------------------------------------
SDL's controller API ships a mapping database, so an Xbox pad reports
"RT", "A", "LS" rather than "axis 5 +, button 0". That means the bindings
table in bindings.py can name the buttons the same way a player would, and
a pad that follows the standard layout - Xbox, and most pads that pretend
to be one - works without a per-device mapping.

RUMBLE
------
One note per thing worth feeling: a crash, a punch landing, a window
smashing. It is fire-and-forget and silently skipped if the pad has no
motors, because a *lack* of rumble must never be an error path.

NO PAD, NO PROBLEM
------------------
Every method here is safe to call with no controller attached. `state` is
always a valid (zeroed) PadState, so gameplay code never checks for `.pad is
None`; it just reads zeroes and the keyboard drives everything.
"""

import math

import pygame

try:
    from pygame._sdl2 import controller as sdl_controller
except Exception:                       # pragma: no cover - very old SDL
    sdl_controller = None


# SDL controller button names, exactly as the mapping database reports them
BTN_A = "a"
BTN_B = "b"
BTN_X = "x"
BTN_Y = "y"
BTN_BACK = "back"
BTN_GUIDE = "guide"
BTN_START = "start"
BTN_LS = "leftstick"
BTN_RS = "rightstick"
BTN_LB = "leftshoulder"
BTN_RB = "rightshoulder"
BTN_DPUP = "dpup"
BTN_DPDOWN = "dpdown"
BTN_DPLEFT = "dpleft"
BTN_DPRIGHT = "dpright"

STICK_DEAD = 0.14        # below this a stick reads as centred
TRIGGER_DEAD = 0.04
LOOK_RATE = 2.6          # degrees per second per unit of stick
LOOK_SPEED_MAX = 165.0   # degrees/second at full deflection


class PadState:
    """One frame of controller input, in a shape the game can read.

    Everything is already deadzoned and normalised, so the consumers do not
    repeat the same three bugs. `pressed` is edge-triggered: True only on
    the frame the button went down, which is what makes a menu feel right
    and what stops a held A from re-triggering an action every frame.
    """

    __slots__ = ("lx", "ly", "rx", "ry", "lt", "rt", "held", "pressed",
                 "released", "connected", "name", "trig_pressed")

    def __init__(self):
        self.lx = self.ly = self.rx = self.ry = 0.0
        self.lt = self.rt = 0.0
        self.held = set()
        self.pressed = set()
        self.released = set()
        # Triggers are AXES, not buttons, so an edge on them has to be
        # computed by hand: `trig_pressed` is the frame a trigger crossed
        # its press threshold. Without this, "pull RT to punch" is either
        # impossible or fires every frame you hold it.
        self.trig_pressed = set()
        self.connected = False
        self.name = ""

    # ---- convenience reads ------------------------------------------
    @property
    def move(self):
        """Left stick as (forward, right) with a square deadzone applied.

        Not a radial deadzone: walking into a wall and wanting to slide
        along it reads better when the axis you are not pushing is exactly
        zero, and diagonal walking at full stick is not this game's problem.
        """
        return self.ly, self.lx

    def held_any(self, *names):
        return any(n in self.held for n in names)

    def hit(self, *names):
        if any(n in self.pressed for n in names):
            return True
        return any(n in self.trig_pressed for n in names)


def _dead(v, dead):
    if abs(v) < dead:
        return 0.0
    # rescale the live band to 0..1 so fine control just outside the
    # deadzone does not feel like it fell off a cliff
    return math.copysign((abs(v) - dead) / (1.0 - dead), v)


class GamePad:
    """Finds, reads and rumbles an Xbox-style controller."""

    def __init__(self):
        self.ctrl = None
        self.available = sdl_controller is not None
        self.rumble_ok = False
        self._prev = set()
        self._trig_prev = {}
        self.state = PadState()
        self._look_yaw = 0.0
        self._look_pitch = 0.0
        self.enabled = True
        try:
            if self.available:
                sdl_controller.init()
        except Exception:
            self.available = False

    # ------------------------------------------------------------------
    def scan(self):
        """Look for a pad. Called at startup and on hot-plug events."""
        if not self.available:
            return False
        try:
            n = sdl_controller.get_count()
        except Exception:
            self.available = False
            return False
        if n <= 0:
            self.ctrl = None
            self.state.connected = False
            return False
        if self.ctrl is not None and getattr(self.ctrl, "attached", False):
            return True
        try:
            self.ctrl = sdl_controller.Controller(0)
            self.state.connected = True
            self.state.name = self.ctrl.name or "Controller"
            # A pad with no motors raises on rumble; find out once, now,
            # rather than on the first crash.
            try:
                self.ctrl.rumble(0.0, 0.0, 1)
                self.rumble_ok = True
            except Exception:
                self.rumble_ok = False
            return True
        except Exception:
            self.ctrl = None
            self.state.connected = False
            return False

    @property
    def connected(self):
        return self.ctrl is not None and bool(getattr(self.ctrl, "attached",
                                                      False))

    # ------------------------------------------------------------------
    def poll(self):
        """Read the pad into a fresh PadState. Always safe to call."""
        st = PadState()
        st.name = self.state.name
        if not self.enabled:
            self.state = st
            return st
        if self.ctrl is None or not getattr(self.ctrl, "attached", False):
            self.scan()
        if self.ctrl is None:
            self.state = st
            return st

        try:
            st.lx = _dead(float(self.ctrl.get_axis(0)), STICK_DEAD)
            st.ly = -_dead(float(self.ctrl.get_axis(1)), STICK_DEAD)
            st.rx = _dead(float(self.ctrl.get_axis(2)), STICK_DEAD)
            st.ry = -_dead(float(self.ctrl.get_axis(3)), STICK_DEAD)
            st.lt = _trigger(self.ctrl, 4)
            st.rt = _trigger(self.ctrl, 5)
            names = (BTN_A, BTN_B, BTN_X, BTN_Y, BTN_BACK, BTN_START,
                     BTN_LB, BTN_RB, BTN_LS, BTN_RS,
                     BTN_DPUP, BTN_DPDOWN, BTN_DPLEFT, BTN_DPRIGHT)
            now = {n for n in names if self._down(self.ctrl, _SDL_BTN[n])}
        except Exception:
            # a pad unplugged mid-frame lands here, not in the except above
            self.ctrl = None
            st.connected = False
            self.state = st
            self._prev = set()
            return st

        st.held = now
        st.pressed = now - self._prev
        st.released = self._prev - now
        st.connected = True

        # trigger edges, against the previous frame's analogue values
        for name, val in (("lefttrigger", st.lt), ("righttrigger", st.rt)):
            was = self._trig_prev.get(name, 0.0)
            if val > 0.45 >= was:
                st.trig_pressed.add(name)
            self._trig_prev[name] = val

        self._prev = now
        self.state = st
        return st

    # ------------------------------------------------------------------
    @staticmethod
    def _down(ctrl, sdl_name):
        const = getattr(sdl_controller, "CONTROLLER_BUTTON_" + sdl_name, None)
        if const is None:
            return False
        try:
            return bool(ctrl.get_button(const))
        except Exception:
            return False

    # ------------------------------------------------------------------
    def look(self, dt):
        """Right stick as a look delta in (yaw, pitch) degrees this frame.

        Cached so both the on-foot camera and the driving view can consume
        it in the same frame without doubling the rate - whichever runs
        first in a frame gets the value, and the other is on a different
        code path anyway (you are either in the car or you are not).
        """
        st = self.state
        if not st.connected:
            self._look_yaw = self._look_pitch = 0.0
            return 0.0, 0.0
        # cubic response: gentle near centre, quick at the edge, which is
        # what makes a stick usable for looking without a sensitivity slider
        yaw = LOOK_SPEED_MAX * (st.rx ** 3)
        pitch = LOOK_SPEED_MAX * (st.ry ** 3)
        self._look_yaw = yaw * dt
        self._look_pitch = pitch * dt
        return self._look_yaw, self._look_pitch

    # ------------------------------------------------------------------
    def rumble(self, low, high, ms):
        """Fire-and-forget. Silent when there is no pad or no motors."""
        if not (self.ctrl and self.rumble_ok):
            return
        try:
            self.ctrl.rumble(max(0.0, min(1.0, low)),
                             max(0.0, min(1.0, high)), int(ms))
        except Exception:
            self.rumble_ok = False

    def stop(self):
        if self.ctrl and self.rumble_ok:
            try:
                self.ctrl.stop_rumble()
            except Exception:
                pass


def _trigger(ctrl, axis_id):
    """SDL reports triggers as -1..1 with the rest position at -1."""
    try:
        raw = float(ctrl.get_axis(axis_id))
    except Exception:
        return 0.0
    v = (raw + 1.0) * 0.5
    if v < TRIGGER_DEAD:
        return 0.0
    return min(1.0, (v - TRIGGER_DEAD) / (1.0 - TRIGGER_DEAD))


# SDL's own button ordinals, from SDL_gamecontroller.h. They are stable
# across versions, which is why they can be written out rather than probed.
_SDL_BTN = {
    BTN_A: "A", BTN_B: "B", BTN_X: "X", BTN_Y: "Y",
    BTN_BACK: "BACK", BTN_GUIDE: "GUIDE", BTN_START: "START",
    BTN_LS: "LEFTSTICK", BTN_RS: "RIGHTSTICK",
    BTN_LB: "LEFTSHOULDER", BTN_RB: "RIGHTSHOULDER",
    BTN_DPUP: "DPAD_UP", BTN_DPDOWN: "DPAD_DOWN",
    BTN_DPLEFT: "DPAD_LEFT", BTN_DPRIGHT: "DPAD_RIGHT",
}
