"""One table of what everything does, and on which device.

WHY THIS IS ONE FILE
--------------------
The Controls menu and the input layer are the same information seen twice.
Before this, the keys were written out by hand in a HUD string, in the help
text, and in the event handler - three places to forget. Here every action
has one entry, the menu renders that entry, and the keyboard squash in
`game/world/input.py` reads its key lists from it as well.

`VERBS` is the internal name used by the sandbox logic. `label` is what the
player reads. `keys` are pygame key constants, `pad` is the Xbox button name
in SDL terms. A button missing from `pad` simply has no controller binding.
"""

# ---- page order in the Controls menu --------------------------------
PAGES = ("On Foot", "Driving", "Camera & Spawning")

# ---- the pad glyphs the game knows about ----------------------------
# Drawn by the Controls menu, and used as the canonical button names.
PAD_NAME = "Xbox Controller"

PAD_GLYPH = {
    "A": ("A", (0.24, 0.66, 0.20)),      # green
    "B": ("B", (0.78, 0.16, 0.14)),      # red
    "X": ("X", (0.16, 0.36, 0.74)),      # blue
    "Y": ("Y", (0.90, 0.76, 0.16)),      # yellow
    "LB": ("LB", (0.62, 0.64, 0.68)),
    "RB": ("RB", (0.62, 0.64, 0.68)),
    "LT": ("LT", (0.62, 0.64, 0.68)),
    "RT": ("RT", (0.62, 0.64, 0.68)),
    "LS": ("LS", (0.40, 0.42, 0.46)),
    "RS": ("RS", (0.40, 0.42, 0.46)),
    "DPAD": ("D-PAD", (0.40, 0.42, 0.46)),
    "START": ("START", (0.62, 0.64, 0.68)),
    "BACK": ("BACK", (0.62, 0.64, 0.68)),
    "XBOX": ("XBOX", (0.46, 0.72, 0.34)),
}


class Binding:
    """One line of the controls sheet."""

    __slots__ = ("verb", "label", "page", "keys", "pad", "note")

    def __init__(self, verb, label, page, keys=(), pad=(), note=""):
        self.verb = verb
        self.label = label
        self.page = page
        self.keys = tuple(keys)
        self.pad = tuple(pad)
        self.note = note

    @property
    def key_text(self):
        return " / ".join(key_label(k) for k in self.keys)


# ---- how a pygame key constant should read on screen ----------------
import pygame as _pygame

_KEY_TEXT = {
    _pygame.K_w: "W", _pygame.K_a: "A", _pygame.K_s: "S", _pygame.K_d: "D",
    _pygame.K_e: "E", _pygame.K_f: "F", _pygame.K_l: "L", _pygame.K_h: "H",
    _pygame.K_c: "C", _pygame.K_r: "R", _pygame.K_x: "X", _pygame.K_v: "V",
    _pygame.K_g: "G", _pygame.K_j: "J", _pygame.K_p: "P", _pygame.K_q: "Q",
    _pygame.K_TAB: "TAB", _pygame.K_ESCAPE: "ESC", _pygame.K_SPACE: "SPACE",
    _pygame.K_LSHIFT: "SHIFT", _pygame.K_RSHIFT: "SHIFT",
    _pygame.K_UP: "UP", _pygame.K_DOWN: "DOWN", _pygame.K_LEFT: "LEFT",
    _pygame.K_RIGHT: "RIGHT", _pygame.K_RETURN: "ENTER",
    _pygame.K_BACKSPACE: "BACKSPACE", _pygame.K_1: "1",
    _pygame.K_SLASH: "/", _pygame.K_BACKQUOTE: "`",
    _pygame.K_F1: "F1",
}


def key_label(key):
    """Readable name for a pygame key, even one nobody wrote down.

    A binding table is supposed to be the source of truth, so a key that is
    missing from the pretty-name map must degrade to *something* legible
    rather than crashing the menu - and `pygame.key.name` is exactly that.
    """
    if key in _KEY_TEXT:
        return _KEY_TEXT[key]
    try:
        return _pygame.key.name(key).upper()
    except Exception:
        return str(key)

# ---- the sheet ------------------------------------------------------
F = PAGES[0]      # On Foot
D = PAGES[1]      # Driving
K = PAGES[2]      # Camera & Spawning

BINDINGS = (
    # ---------------------------------------------------------- on foot
    Binding("walk", "Move", F,
            (_pygame.K_w, _pygame.K_a, _pygame.K_s, _pygame.K_d), ("LS",),
            "Left stick walks, same as WASD"),
    Binding("sprint", "Sprint", F,
            (_pygame.K_LSHIFT,), ("LB",), "Hold - spends stamina"),
    Binding("jump", "Jump", F, (_pygame.K_SPACE,), ("A",)),
    Binding("look", "Look around", F, (), ("RS",),
            "Right stick, or drag the mouse"),
    Binding("punch", "Punch", F, (_pygame.K_v,), ("RT",),
            "Violence must be ON"),
    Binding("interact", "Talk / interact", F, (), ("X",),
            "Right mouse button or X"),

    # ---------------------------------------------------------- driving
    Binding("throttle", "Throttle", D, (_pygame.K_w,), ("RT",),
            "Right trigger is analogue - squeeze for part throttle"),
    Binding("brake", "Brake & reverse", D, (_pygame.K_s,), ("LT",)),
    Binding("steer", "Steer", D, (_pygame.K_a, _pygame.K_d), ("LS",),
            "Analogue steering, scaled by speed"),
    Binding("handbrake", "Handbrake", D, (_pygame.K_SPACE,), ("B",),
            "Drops the rear, scrubs speed"),
    Binding("horn", "Horn", D, (_pygame.K_h,), ("RS",),
            "Push the right stick in"),
    Binding("lock", "Lock / unlock door", D, (_pygame.K_l,), ("Y",),
            "Locks it behind you when you sit down"),
    Binding("exitcar", "Get out", D, (_pygame.K_f,), ("X",)),
    Binding("dashcam", "Look around the cabin", D, (), ("RS",),
            "Right stick sweeps the view, spring back"),
    Binding("eject", "Eject", D, (_pygame.K_TAB,), ("BACK",),
            "Violence ON only - launches you out"),

    # ------------------------------------------------ camera & spawning
    Binding("spawn", "Spawn selected item", K, (), ("X",),
            "Left mouse button, or X"),
    Binding("cycle", "Cycle items", K, (_pygame.K_q, _pygame.K_e), ("LB", "RB")),
    Binding("spawnmenu", "Spawn menu", K, (_pygame.K_TAB,), ("BACK",)),
    Binding("thirdperson", "Third-person camera", K, (_pygame.K_c,), ("DPAD",),
            "Down on the D-pad"),
    Binding("remove", "Remove looked-at thing", K, (_pygame.K_r,), ()),
    Binding("clear", "Clear everything spawned", K, (_pygame.K_x,), ()),
    Binding("selectnpc", "Select Human / Jerk / Police", K,
            (_pygame.K_g, _pygame.K_j, _pygame.K_p), ()),
    Binding("console", "Command line", K, (_pygame.K_SLASH,), ()),
    Binding("pause", "Pause menu", K, (_pygame.K_ESCAPE,), ("START",)),
    Binding("controls", "This controls sheet", K, (_pygame.K_F1,), ()),
)

VERBS = {b.verb: b for b in BINDINGS}


def binding_for(verb):
    return VERBS.get(verb)


def glyphs_for(verb):
    """The pad buttons for a verb, e.g. ("RT",)."""
    b = VERBS.get(verb)
    return b.pad if b else ()


def key_text_for(verb):
    b = VERBS.get(verb)
    return b.key_text if b else ""
