"""Graphics settings.

Six presets. Medium is the default, as requested. The chosen preset drives
render distance, geometry detail, shader features, MSAA and vsync.

The setting is remembered between runs in settings.json next to the game.
"""

import json
from pathlib import Path

DOGPOOP, VERY_LOW, LOW, MEDIUM, HIGH, ULTRA = (
    "Dogpoop", "Very Low", "Low", "Medium", "High", "Ultra")
LEVELS = [DOGPOOP, VERY_LOW, LOW, MEDIUM, HIGH, ULTRA]

DEFAULT_LEVEL = MEDIUM

_SETTINGS_FILE = Path(__file__).resolve().parent.parent / "settings.json"

# ---- main-menu presentation -------------------------------------------
MENU_2D, MENU_3D = "2d", "3d"
MENU_STYLES = (MENU_2D, MENU_3D)
MENU_STYLE_LABELS = {MENU_2D: "Classic 2D", MENU_3D: "3D"}

# Compatibility and historical appearance selectors live together in the
# Legacy settings section. Current is the default; v1/v2/v3 are preserved
# prototype styles that can be selected for comparison.
FACE_CURRENT = "current"
FACE_LEGACY_V1 = "legacy_v1"
FACE_LEGACY_V2 = "legacy_v2"
FACE_LEGACY_V3 = "legacy_v3"
FACE_STYLES = (FACE_CURRENT, FACE_LEGACY_V1,
               FACE_LEGACY_V2, FACE_LEGACY_V3)
FACE_STYLE_LABELS = {
    FACE_CURRENT: "Current",
    FACE_LEGACY_V1: "Legacy v1",
    FACE_LEGACY_V2: "Legacy v2",
    FACE_LEGACY_V3: "Legacy v3",
}

NPC_RIG_CURRENT = "current"
NPC_RIG_LEGACY_V1 = "legacy_v1"
NPC_RIG_TYPES = (NPC_RIG_CURRENT, NPC_RIG_LEGACY_V1)
NPC_RIG_LABELS = {
    NPC_RIG_CURRENT: "Current",
    NPC_RIG_LEGACY_V1: "Legacy v1",
}


class GraphicsSettings:
    """Preset -> concrete knobs the engine reads."""

    PRESETS = {
        # Absolute minimum while remaining playable: quarter-resolution 3D,
        # shortest useful draw distance, no MSAA/vsync/shadows, and the
        # coarsest safe primitive meshes. The HUD stays full resolution so
        # controls, menus and status text remain readable.
        DOGPOOP: dict(
            quality=-1, msaa=0, fov=65.0, far=36.0,
            sphere_segs=6, sphere_rings=4, cyl_segs=6,
            shadows=False, vsync=False, render_scale=0.25,
            video_width=640,
        ),
        # For machines with no dedicated GPU: software rendering has to draw
        # every pixel on the CPU, so this preset cuts geometry, shader work
        # and render distance hard, and renders the 3D view at half
        # resolution before stretching it to the window.
        VERY_LOW: dict(
            quality=0, msaa=0, fov=68.0, far=60.0,
            sphere_segs=8, sphere_rings=6, cyl_segs=8,
            shadows=False, vsync=False, render_scale=0.5,
            video_width=960,
        ),
        LOW: dict(
            quality=0, msaa=0, fov=70.0, far=90.0,
            sphere_segs=10, sphere_rings=7, cyl_segs=10,
            shadows=False, vsync=False, render_scale=0.75,
            video_width=1280,
        ),
        MEDIUM: dict(
            quality=1, msaa=2, fov=75.0, far=140.0,
            sphere_segs=18, sphere_rings=12, cyl_segs=16,
            shadows=True, vsync=True, render_scale=1.0,
            video_width=1280,
        ),
        HIGH: dict(
            quality=2, msaa=4, fov=78.0, far=200.0,
            sphere_segs=26, sphere_rings=18, cyl_segs=24,
            shadows=True, vsync=True, render_scale=1.0,
            video_width=1920,
        ),
        ULTRA: dict(
            quality=3, msaa=8, fov=80.0, far=280.0,
            sphere_segs=36, sphere_rings=24, cyl_segs=32,
            shadows=True, vsync=True, render_scale=1.0,
            video_width=1920,
        ),
    }

    def __init__(self, level=DEFAULT_LEVEL):
        self.level = level if level in LEVELS else DEFAULT_LEVEL
        # Gameplay / audio options set from the pause menu. These live
        # alongside the graphics preset so one file remembers everything.
        self.ignored_by_npcs = False
        self.sound_volume = 0.8
        # Global violence switch. With this off, Jerks still spawn and still
        # look furious, but never enter a combat state - they fall back to
        # ordinary human behaviour. Off by default: the game does not start
        # fights unless you ask it to.
        self.violence = False
        # Player cheats, toggled from the Settings page next to the two
        # above. Invincibility leaves every hit landing but takes no damage;
        # infinite stamina keeps the sprint gauge full.
        self.invincibility = False
        self.infinite_stamina = False
        # Main-menu presentation. "3d" is the new extruded-logo menu over a
        # procedural backdrop; "2d" is the original flat menu, kept as a
        # real option AND as the fallback if a driver will not give us a
        # GL context at startup.
        self.menu_style = MENU_3D
        # Appearance defaults to the current age-specific face and current
        # Bizar rig. Historical variants are available under Legacy settings.
        self.face_style = FACE_CURRENT
        self.npc_rig = NPC_RIG_CURRENT

    # ---------------------------------------------------------------- #
    def clamped_volume(self):
        v = float(self.__dict__.get("sound_volume", 0.8))
        return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)

    @property
    def legacy_faces(self):
        """Backward-compatible alias for the former animated-face toggle."""
        return self.face_style != FACE_CURRENT

    @legacy_faces.setter
    def legacy_faces(self, enabled):
        # Existing settings.json files may still have only this boolean.
        self.face_style = FACE_LEGACY_V2 if enabled else FACE_CURRENT

    # ---------------------------------------------------------------- #
    def __getattr__(self, item):
        preset = GraphicsSettings.PRESETS[self.__dict__.get("level", DEFAULT_LEVEL)]
        if item in preset:
            return preset[item]
        raise AttributeError(item)

    # ---- car lighting ---------------------------------------------------
    # The headlights are always on. Whether that MATTERS is this flag: with
    # night on, the world is dimmed and the beams become the only thing you
    # can see the road by; with it off, they are just bright lamps.
    night = False

    def cycle(self, step=1):
        i = (LEVELS.index(self.level) + step) % len(LEVELS)
        self.level = LEVELS[i]
        return self.level

    # ------------------------------------------------------- persistence
    def save(self):
        # The original articulated rig was authored for the Legacy v1 static
        # face. Keep the persisted combination valid even for callers outside
        # the menu UI.
        if self.npc_rig == NPC_RIG_LEGACY_V1:
            self.face_style = FACE_LEGACY_V1
        try:
            _SETTINGS_FILE.write_text(json.dumps({
                "graphics": self.level,
                "ignored_by_npcs": bool(self.__dict__.get("ignored_by_npcs",
                                                          False)),
                "sound_volume": self.clamped_volume(),
                "violence": bool(self.__dict__.get("violence", False)),
                "invincibility": bool(self.__dict__.get("invincibility",
                                                        False)),
                "infinite_stamina": bool(self.__dict__.get("infinite_stamina",
                                                           False)),
                "menu_style": self.__dict__.get("menu_style", MENU_3D),
                "face_style": self.face_style,
                "npc_rig": self.npc_rig,
                # Keep the old boolean for older builds that read settings.json.
                "legacy_faces": bool(self.legacy_faces),
                "night": bool(self.__dict__.get("night", False)),
            }, indent=2))
        except OSError:
            pass

    @classmethod
    def load(cls):
        try:
            data = json.loads(_SETTINGS_FILE.read_text())
        except (OSError, ValueError):
            return cls(DEFAULT_LEVEL)

        s = cls(data.get("graphics", DEFAULT_LEVEL))
        s.ignored_by_npcs = bool(data.get("ignored_by_npcs", False))
        s.violence = bool(data.get("violence", False))
        s.invincibility = bool(data.get("invincibility", False))
        s.infinite_stamina = bool(data.get("infinite_stamina", False))
        s.night = bool(data.get("night", False))
        style = data.get("menu_style", MENU_3D)
        s.menu_style = style if style in MENU_STYLES else MENU_3D
        face_style = data.get("face_style")
        if face_style in FACE_STYLES:
            s.face_style = face_style
        elif bool(data.get("legacy_faces", False)):
            # Migrate the -01 toggle to the original animated face.
            s.face_style = FACE_LEGACY_V2
        else:
            s.face_style = FACE_CURRENT
        npc_rig = data.get("npc_rig", NPC_RIG_CURRENT)
        s.npc_rig = npc_rig if npc_rig in NPC_RIG_TYPES else NPC_RIG_CURRENT
        if s.npc_rig == NPC_RIG_LEGACY_V1:
            s.face_style = FACE_LEGACY_V1
        try:
            s.sound_volume = float(data.get("sound_volume", 0.8))
        except (TypeError, ValueError):
            s.sound_volume = 0.8
        return s
