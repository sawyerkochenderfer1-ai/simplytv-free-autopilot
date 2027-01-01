"""Sandbox mode - the actual 3D game.

Pick a map on the way in - the Gray Walled Room (the default) or the City -
then walk around in first person, spawn things, and talk to Human NPCs.
The map can also be swapped at any time from the pause menu.

Controls
--------
    WASD              walk
    Shift             sprint
    Space             jump
    drag mouse        look around
    right click       interact  (talk to a Human, nudge a prop)
    left click        place the selected item in the world
    Q / E             cycle to the previous / next item
    mouse wheel       cycle items
    1-9               pick items 1-9
    0                 pick item 10
    SHIFT + 1-9 / 0   pick items 11-16
    F                 flashlight
    V                 punch the person under the crosshair (Violence on)
    R                 remove the thing you are looking at
    X                 clear everything you spawned
    G / J / P         select a Human / Jerk / Police Officer
    TAB               toggle the spawn menu - clicking a tile SELECTS
                      it; the spawn happens on the next world click
    / or `            open the command line (type help for commands)
    ESC               pause menu (Resume / Settings / Exit)
"""

import math
import random

import numpy as np
import pygame
from OpenGL.GL import *

from .. import config
from . import mathutil as m
from .entities import AABB, Human, Jerk, Police, Prop, Room, Weirdo
from .player import Player
from . import props as propmodels
from .handview import PunchHand
from .bizarrig import BizarRig
from .spawnmenu import SpawnMenu
from .console import Console
from .spawnicons import IconBaker
from .face import AgeFaceRig, FacePose, FaceRig
from .face_current import ExpressiveAgeFaceRig
from ..settings import (FACE_CURRENT, FACE_LEGACY_V1, FACE_LEGACY_V2,
                        FACE_LEGACY_V3, NPC_RIG_CURRENT,
                        NPC_RIG_LEGACY_V1)
from .vehicle import Car, CarDriver
from .effects import Effects
from .caraudio import CarAudio
from .voice import Bank as VoiceBank, Utterance
from .footsteps import FootstepAudio
from .humanoid import HumanoidRig, Pose, idle_pose, walk_pose
from .renderer import (Mesh, Renderer, load_texture, make_box, make_capsule,
                       make_cylinder, make_loft, make_quad,
                       make_rounded_box, make_sphere)

# ------------------------------------------------------------------- maps
# The maps the game ships with, in menu order. "room" is the original Gray
# Walled Room and stays the default; "city" is the work-in-progress City.
# These are module-level (not just Sandbox class attributes) so the menus
# can list, label and cycle the maps without constructing a Sandbox.
MAP_ROOM = "room"
MAP_CITY = "city"
MAP_ORDER = (MAP_ROOM, MAP_CITY)
MAP_LABELS = {
    MAP_ROOM: "Gray Walled Room",
    MAP_CITY: "City (W.I.P.)",
}
MAP_BLURBS = {
    MAP_ROOM: "The original sandbox: one big gray room, two greeters,"
              " and everything you can spawn.",
    MAP_CITY: "A street, pavement and the SimplyMart convenience store."
              " Work in progress.",
}

# ---------------------------------------------------------------- palette
GRAY_WALL = (0.62, 0.62, 0.64)
GRAY_FLOOR = (0.44, 0.45, 0.47)
GRAY_CEIL = (0.72, 0.72, 0.74)
SKIN = (0.96, 0.96, 0.95)

# every spawnable item: (key, label, category)
ITEMS = [
    ("human",     "Human",          "npc"),
    ("weirdo",    "Weirdo (NPC)",   "npc"),
    ("jerk",      "Jerk (NPC)",     "npc"),
    ("police",    "Police Officer", "npc"),
    ("billboard_blank", "Custom Billboard", "prop"),
    ("billboard_random", "Random Billboard", "prop"),
    ("crate",     "Wooden Crate",   "prop"),
    ("barrel",    "Barrel",         "prop"),
    ("ball",      "Bouncy Ball",    "prop"),
    ("plank",     "Plank",          "prop"),
    ("cone",      "Traffic Cone",   "prop"),
    ("lamp",      "Lamp Post",      "prop"),
    ("bench",     "Bench",          "prop"),
    ("pillar",    "Pillar",         "prop"),
    ("ramp",      "Ramp",           "prop"),
    ("tv",        "Television",     "prop"),
    ("cannon",    "Cannon",         "weapon"),
    ("blaster",   "Blaster",        "weapon"),
    ("gravgun",   "Gravity Gun",    "weapon"),
    ("kart",      "Go-Kart",        "vehicle"),
    ("hoverpad",  "Hover Pad",      "vehicle"),
    ("car",       "Sedan (Driveable)", "vehicle"),
]

PROP_DEFS = {
    #             size                 colour                mesh
    "billboard_blank": ((6.0, 4.4, 0.36), (0.16, 0.17, 0.20), "box"),
    "billboard_random": ((6.0, 4.4, 0.36), (0.16, 0.17, 0.20), "box"),
    "billboard_simplymart": ((6.0, 4.4, 0.36), (0.16, 0.17, 0.20), "box"),
    "billboard_sandbox": ((6.0, 4.4, 0.36), (0.16, 0.17, 0.20), "box"),
    "billboard_city": ((6.0, 4.4, 0.36), (0.16, 0.17, 0.20), "box"),
    "billboard_caution": ((6.0, 4.4, 0.36), (0.16, 0.17, 0.20), "box"),
    "billboard_pizza": ((6.0, 4.4, 0.36), (0.16, 0.17, 0.20), "box"),
    "billboard_arcade": ((6.0, 4.4, 0.36), (0.16, 0.17, 0.20), "box"),
    "billboard_space": ((6.0, 4.4, 0.36), (0.16, 0.17, 0.20), "box"),
    "billboard_transit": ((6.0, 4.4, 0.36), (0.16, 0.17, 0.20), "box"),
    "crate":   ((0.9, 0.9, 0.9),   (0.68, 0.48, 0.26), "box"),
    "barrel":  ((0.8, 1.1, 0.8),   (0.40, 0.46, 0.58), "cyl"),
    "ball":    ((0.7, 0.7, 0.7),   (0.86, 0.30, 0.32), "sphere"),
    "plank":   ((2.4, 0.16, 0.5),  (0.72, 0.58, 0.38), "box"),
    "cone":    ((0.6, 0.85, 0.6),  (0.92, 0.44, 0.16), "cyl"),
    "lamp":    ((0.22, 3.0, 0.22), (0.34, 0.36, 0.40), "cyl"),
    "bench":   ((2.0, 0.5, 0.7),   (0.55, 0.42, 0.30), "box"),
    "pillar":  ((0.8, 3.4, 0.8),   (0.70, 0.70, 0.72), "cyl"),
    "ramp":    ((2.6, 0.3, 1.6),   (0.52, 0.54, 0.58), "box"),
    "tv":      ((1.2, 0.8, 0.2),   (0.16, 0.17, 0.20), "box"),
    "cannon":  ((1.0, 0.7, 1.6),   (0.28, 0.30, 0.34), "cyl"),
    "blaster": ((0.5, 0.3, 1.0),   (0.30, 0.62, 0.78), "box"),
    "gravgun": ((0.5, 0.4, 1.0),   (0.46, 0.34, 0.70), "box"),
    # a dropped police sidearm, small enough to read as a pistol on the floor
    "pistol":  ((0.22, 0.16, 0.42), (0.10, 0.11, 0.13), "box"),
    "kart":    ((1.5, 0.7, 2.3),   (0.82, 0.22, 0.24), "box"),
    "hoverpad": ((1.8, 0.25, 1.8), (0.24, 0.66, 0.72), "cyl"),
    # the Sedan: dimensions live in props.SIZE_CAR so the shell, the
    # collision box and the icon can never disagree
    "car":     (propmodels.SIZE_CAR, (0.10, 0.35, 0.62), "box"),
}


class _SeatedPlayer:
    """The player as NPCs see them while they are at the wheel.

    One object reused every frame; everything in it either forwards to the
    real player or describes the car. It exists so that the Jerk's hunt,
    the punch collision and the pointer look all keep working on a driver
    without any of them needing to know what a car is.
    """

    is_player_ref = True
    alive = True
    downed = False

    def __init__(self):
        self.pos = np.zeros(3, np.float32)
        self.eye = np.zeros(3, np.float32)
        self.vel = np.zeros(3, np.float32)
        self.car = None
        self.real = None

    def take_hit(self, damage, attacker=None):
        if self.real is not None:
            return self.real.take_hit(damage, attacker)
        return False

    def apply_knock(self, direction, force=7.0, lift=0.0):
        if self.car is not None:
            d = np.asarray(direction, np.float32)
            self.car.vel += d * min(float(force), 5.0) * 0.25


_SEATED_PLAYER = _SeatedPlayer()


class Sandbox:
    """Owns the 3D world, the player, and everything in it."""

    # The maps the sandbox can host (see the module-level MAP_* constants).
    # The map is chosen with the `map_name` argument - the main menu asks
    # for one before entering - and can be changed at any time from the
    # pause menu via set_map.
    MAP_ROOM = MAP_ROOM
    MAP_CITY = MAP_CITY

    def __init__(self, screen_size, settings, font_small, font_tiny,
                 map_name=MAP_ROOM):
        self.size = screen_size
        self.settings = settings
        self.font_small = font_small
        self.font_tiny = font_tiny

        self.map_name = map_name
        self.room = self._build_map(map_name)
        self.static_colliders = self.room.colliders()

        spawn = getattr(self.room, "player_spawn", (0.0, 0.0, 12.0))
        self.player = Player(position=spawn, yaw=-90.0)
        self.third_person = False
        self.third_person_distance = 4.6
        # A fixed (eye, target) pair that overrides the camera entirely. Used
        # by the recorder for beauty shots of the car: the ordinary cameras
        # are all bolted to the player or to the car, so there is no way to
        # stand beside a parked car and look at it without also moving the
        # player there (and dragging the fist viewmodel into the frame).
        self.cam_override = None
        self.avatar = Jerk(np.asarray(spawn, dtype=np.float32).copy(),
                           name="Player")
        self.avatar.is_player_avatar = True
        self.avatar.hostile = False
        self.avatar.mood = self.avatar.mood_target = -1.0
        self.avatar._animate_face(0.0, self.player)
        self._avatar_time = 0.0
        self.humans = []
        self.props = []

        self.selected = 0
        self.show_menu = False

        # ---- the car ----------------------------------------------------
        # `driver_car` is the Sedan the player is sitting in, or None. The
        # player entity keeps existing while seated - it is the camera - it
        # is simply teleported to the seat and its own walking is skipped.
        self.driver_car = None
        self.shake_mag = 0.0
        self._shake_t = 0.0
        self.cam_roll = 0.0
        self.car_ai_jerk = None

        # the player's gloved fist (first-person viewmodel) and its swing
        self.hand = PunchHand()
        self.punch_t = 0.0            # remaining swing time; 0 = idle
        self.punch_fired = True       # damage lands once per swing
        self.PUNCH_REACH = 1.3        # metres to the target's surface
        self.PUNCH_DAMAGE = (13.0, 21.0)
        self._sfx_cache = {}
        self._sfx_ok = True
        # The spawn menu is a mouse-driven icon browser (spawnmenu.py).
        # NPC bust portraits and prop thumbnails are baked once at the end of
        # construction, after the rigs, meshes and textures exist. Human age
        # choices are text-only.
        self.spawn_menu = SpawnMenu(ITEMS, (font_small, font_small,
                                            font_tiny))
        self.console = Console(font_small)
        self.billboard_edit = None
        self.billboard_mode = None
        self.flashlight = False
        self.mouse_held = False

        self.hud_message = ""
        self.hud_timer = 0.0
        self.dialogue = ""
        self.dialogue_name = ""
        self.dialogue_timer = 0.0
        # recorded voice lines: bank of wavs + in-flight utterances per NPC
        self.voice_bank = VoiceBank()
        self.utterances = {}

        self.renderer = Renderer(quality=settings.quality)
        self._lowres = None
        self._lowres_size = screen_size
        # MSAA level the context was actually created with - not the level
        # the current preset asks for, which can change while running.
        try:
            self._window_samples = int(glGetIntegerv(GL_SAMPLES))
        except Exception:
            self._window_samples = 0
        self._prop_cache = {}
        self._build_lowres_target()
        self._build_meshes()
        self._load_textures()

        # Bake one picture per spawnable item. Done here, after the meshes
        # and textures exist, and never again - it is an FBO round-trip per
        # item, cheap once and far too costly per frame.
        self.refresh_spawn_icons()

        # Whoever the map comes with. The Gray Walled Room gets its two
        # greeters; the City gets its shopkeeper and a couple of passers-by.
        # These coordinates used to be hard-coded here, which would have put
        # the greeters in the middle of the City's road.
        self.populate_map()

    # ------------------------------------------------------------- setup
    def refresh_spawn_icons(self):
        """Rebake 3D NPC portraits after a Legacy rig/face selection changes."""
        try:
            self.spawn_menu.icons = IconBaker(self).bake_all(ITEMS, PROP_DEFS)
        except Exception:
            self.spawn_menu.icons = {}

    def _build_meshes(self):
        s = self.settings
        # unit primitives - every part is a unit shape scaled by its matrix
        # Dogpoop uses the coarsest still-valid generated meshes.
        seg = max(6, s.cyl_segs)
        rings = max(4, s.sphere_rings)
        cap_rings = 3 if s.quality <= 0 else (4 if s.quality == 1 else 6)

        cap_v, cap_i = make_capsule(0.5, 0.5, 1.0, seg, cap_rings)
        rbox_v, rbox_i = make_rounded_box(1, 1, 1, max(10, seg),
                                          max(8, rings // 2 + 4))

        self.meshes = {
            "box": Mesh(*make_box(1, 1, 1)),
            "sphere": Mesh(*make_sphere(0.5, s.sphere_segs, s.sphere_rings)),
            "cyl": Mesh(*make_cylinder(0.5, 1.0, s.cyl_segs)),
            "quad": Mesh(*make_quad(1, 1)),
            "capsule": Mesh(cap_v, cap_i),
            "rbox": Mesh(rbox_v, rbox_i),
        }
        # One quad whose vertices are 60% opaque: the car's glazing. The
        # alpha lives on the mesh (see Renderer.draw), so every glass panel
        # in the world is a single alpha-blended draw with no state changes.
        self.meshes["quad_glass"] = Mesh(*make_quad(1, 1))
        self.meshes["quad_glass"].set_alpha(0.62)

        # a capsule lying along X (rotated at build time), for the yoke
        import numpy as _np
        rot = m.rotate_z(90.0)
        xv = _np.asarray(cap_v, dtype=_np.float32).reshape(-1, 8)
        pos = m.transform_points(rot, xv[:, 0:3])
        nrm = m.transform_normals(rot, xv[:, 3:6])
        xcap = _np.hstack([pos, nrm, xv[:, 6:8]])
        self.meshes["capsule_x"] = Mesh(xcap, cap_i)

        # one continuous lofted torso, so the trunk has no seams
        from .humanoid import TORSO_SECTIONS
        self.meshes["torso"] = Mesh(*make_loft(TORSO_SECTIONS, max(14, seg)))

        # The traffic cone is lofted for the same reason: stacked discs
        # gave it a stepped "wedding cake" silhouette. Unit sized, so the
        # prop builder (and a Weirdo's hat) can scale it freely.
        from .props import cone_sections, cone_band_sections
        self.meshes["cone_body"] = Mesh(*make_loft(cone_sections(),
                                                   max(20, seg * 2)))
        self.meshes["cone_band"] = Mesh(*make_loft(cone_band_sections(),
                                                   max(20, seg * 2)))

        # Current NPCs use the age-shaped Bizar rig and the -03 expressive
        # face. The Legacy panel keeps three earlier face generations: v1 is
        # the original static image, v2 the preceding FaceRig, and v3 the
        # age-specific face from build 20261220-01.
        self.rigs = {}
        self.legacy_v1_rigs = {}
        self.face_rigs = {}          # Current: -03 expressive face
        self.legacy_face_rigs = {}   # Legacy v2: pre-v3 animated face
        self.v3_face_rigs = {}       # Legacy v3: exact face from -01
        for _age in BizarRig.AGES:
            _rig = BizarRig(height=Human.HEIGHT, age=_age)
            self.rigs[_age] = _rig
            self.face_rigs[_age] = ExpressiveAgeFaceRig(
                *_rig.head_size, age=_age)
            self.legacy_face_rigs[_age] = FaceRig(*_rig.head_size)
            self.v3_face_rigs[_age] = AgeFaceRig(
                *_rig.head_size, age=_age, version=FACE_LEGACY_V3)
            self.legacy_v1_rigs[_age] = HumanoidRig(
                height=Human.AGES[_age]["height"])

        # Default bindings: the adult Current rig and face. Per-NPC drawing
        # swaps these references for each age and the selected Legacy style.
        self.rig = self.rigs[Human.AGE_ADULT]
        self.face_rig = self.face_rigs[Human.AGE_ADULT]

        # Footsteps are synthesised at load time (no sound files ship with
        # the game) and attenuated by how far each NPC is from the player.
        self.footsteps = FootstepAudio(
            volume=getattr(config, "FOOTSTEP_VOLUME", 0.55),
            npc_volume=getattr(config, "FOOTSTEP_NPC_VOLUME", 0.85))

        # ---- car subsystems -------------------------------------------
        # Three things the car needs that are not physics: something to
        # throw off the tyres, something to play, and something to tell you
        # what the pedals are doing. They own their own state and are
        # driven from the car code below.
        self.effects = Effects()
        self.car_audio = CarAudio(self.settings)
        self._smoke_t = 0.0
        self.pad = None            # set by the app; None keeps it keyboard-only
        self.controls_open = False
        self._controls_page = 0
        self.apply_volume()
        # finger detail scales with the graphics preset
        self.human_detail = 0 if s.quality <= 0 else (1 if s.quality == 1 else 2)

    def _build_lowres_target(self):
        """Off-screen colour+depth target for reduced-resolution rendering."""
        rs = getattr(self.settings, "render_scale", 1.0)
        if rs >= 0.999:
            return
        # A *scaled* glBlitFramebuffer into a multisampled buffer is illegal
        # in GL, and the window's MSAA is fixed when the context is created.
        # This only bites when the preset is lowered from the pause menu
        # (e.g. Ultra -> Very Low) since the low-res presets ask for no MSAA
        # at launch. Rather than crash, stay at full resolution until the
        # game is restarted with the new preset.
        if getattr(self, "_window_samples", 0) > 0:
            return
        w, h = self.size
        rw, rh = max(1, int(w * rs)), max(1, int(h * rs))
        self._lowres_size = (rw, rh)

        fbo = glGenFramebuffers(1)
        glBindFramebuffer(GL_FRAMEBUFFER, fbo)

        col = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, col)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB8, rw, rh, 0, GL_RGB,
                     GL_UNSIGNED_BYTE, None)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                               GL_TEXTURE_2D, col, 0)

        dep = glGenRenderbuffers(1)
        glBindRenderbuffer(GL_RENDERBUFFER, dep)
        glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, rw, rh)
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
                                  GL_RENDERBUFFER, dep)

        if glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE:
            self._lowres = fbo
            self._lowres_tex = col
            self._lowres_dep = dep
        else:
            self._lowres = None
        glBindFramebuffer(GL_FRAMEBUFFER, 0)

    TEXTURE_FILES = {
        "wood_crate": "wood_crate.png",
        "metal_barrel": "metal_barrel.png",
        "rubber_ball": "rubber_ball.png",
        "stone_pillar": "stone_pillar.png",
        "brushed_metal": "brushed_metal.png",
        "cone_plastic": "cone_plastic.png",
        "plank_wood": "plank_wood.png",
        "painted_metal_red": "painted_metal_red.png",
        "scifi_panel": "scifi_panel.png",
        "screen_static": "screen_static.png",
        "concrete_floor": "concrete_floor.png",
        "wall_panel": "wall_panel.png",
        "billboard_blank": "../billboards/blank.png",
        "billboard_simplymart": "../billboards/simplymart.png",
        "billboard_sandbox": "../billboards/sandbox.png",
        "billboard_city": "../billboards/city.png",
        "billboard_caution": "../billboards/caution.png",
        "billboard_pizza": "../billboards/pizza.png",
        "billboard_arcade": "../billboards/arcade.png",
        "billboard_space": "../billboards/space.png",
        "billboard_transit": "../billboards/transit.png",
    }

    def _load_textures(self):
        # AI-generated material textures, resized and made seamless by
        # tools/prepare_textures.py
        self.textures = {}
        tex_dir = config.ASSETS / "textures"
        for key, fname in self.TEXTURE_FILES.items():
            path = tex_dir / fname
            if path.exists():
                try:
                    self.textures[key] = load_texture(path)
                except Exception:
                    pass

        # Legacy v1 is the original non-animated normalperson.png face.
        # Key the white paper out so the ink sits directly on the head.
        face_path = config.ASSETS / "normalperson.png"
        if face_path.exists():
            try:
                self.textures["legacy_face_v1"] = load_texture(
                    face_path, key_white=True, white_cutoff=232)
            except Exception:
                pass

        # Shop signage. Kept out of TEXTURE_FILES because it is not a tiling
        # material and lives under assets/store/, not assets/textures/.
        self.store_logo_tex = None
        logo_path = config.ASSETS / "store" / "logo_simplymart.png"
        if logo_path.exists():
            try:
                self.store_logo_tex = load_texture(logo_path)
            except Exception:
                pass

    def apply_graphics(self):
        """Re-apply the graphics preset to a running sandbox.

        FOV, draw distance and the shader quality flag are read fresh every
        frame, so those need nothing. Mesh tessellation and the reduced
        resolution target are built once, so changing the preset from the
        pause menu has to rebuild them - otherwise switching Very Low to
        Ultra would keep the coarse meshes until you restarted the game.
        """
        rs = getattr(self.settings, "render_scale", 1.0)
        rw = max(1, int(self.size[0] * rs))
        rh = max(1, int(self.size[1] * rs))
        if (self._lowres is None) != (rs >= 0.999) or \
                (self._lowres is not None and self._lowres_size != (rw, rh)):
            self._destroy_lowres_target()
            self._build_lowres_target()

        self._build_meshes()
        self._prop_cache.clear()
        self.renderer.quality = self.settings.quality

    def graphics_needs_restart(self):
        """True if part of the preset cannot take effect until a restart.

        MSAA is baked into the GL context, and the reduced-resolution path
        needs a non-multisampled window, so both are reported to the player
        instead of silently doing nothing.
        """
        s = self.settings
        if int(getattr(s, "msaa", 0)) != int(self._window_samples):
            return True
        if getattr(s, "render_scale", 1.0) < 0.999 and self._lowres is None:
            return True
        return False

    def _destroy_lowres_target(self):
        if self._lowres is None:
            return
        try:
            glDeleteFramebuffers(1, [self._lowres])
            glDeleteTextures([self._lowres_tex])
            glDeleteRenderbuffers(1, [self._lowres_dep])
        except Exception:
            pass
        self._lowres = None
        self._lowres_size = self.size

    def apply_volume(self):
        """Push the settings volume into the footstep mixer.

        Base levels stay in config.py; the slider scales them, so the
        relationship between your own steps and an NPC's is preserved at
        every volume.
        """
        v = self.settings.clamped_volume() \
            if hasattr(self.settings, "clamped_volume") else 1.0
        self.footsteps.volume = getattr(config, "FOOTSTEP_VOLUME", 0.55) * v
        self.footsteps.npc_volume = \
            getattr(config, "FOOTSTEP_NPC_VOLUME", 0.85) * v

    def destroy(self):
        for mesh in self.meshes.values():
            mesh.destroy()

    # ------------------------------------------------------------ spawns
    def spawn_human(self, pos=None, age=None):
        """Spawn a human. `age=None` randomises it (adults most likely)."""
        if pos is None:
            pos = self.player.pos + self.player.forward_flat * 3.0
        h = Human(np.array([pos[0], 0.0, pos[2]], dtype=np.float32), age=age)
        # Hand over the world straight away rather than waiting for the
        # first update(): code that spawns an NPC and immediately tells it
        # to do something (tools, tests, populate_map) would otherwise find
        # it has no store and no colliders yet.
        h.static_colliders = self.static_colliders
        h.store = getattr(self.room, "store", None)
        self.humans.append(h)
        return h

    # ------------------------------------------------------------- maps
    def _build_map(self, name):
        """Construct a map object. Both present the same interface."""
        if name == self.MAP_CITY:
            from .city import City
            return City()
        return Room(46.0, 9.0, 46.0)

    def set_map(self, name):
        """Swap the world at runtime, clearing whatever was in the old one.

        Kept separate from __init__ so the map can be changed without
        rebuilding meshes, textures and the baked spawn icons - those are
        map-independent and take most of the load time.
        """
        if name == getattr(self, "map_name", None):
            return
        self.map_name = name
        self.room = self._build_map(name)
        self.static_colliders = self.room.colliders()
        self.humans.clear()
        self.props.clear()
        spawn = getattr(self.room, "player_spawn", (0.0, 0.0, 12.0))
        self.player.pos[:] = spawn
        self.player.vel[:] = 0.0
        self.populate_map()

    def populate_map(self):
        """Place the NPCs a map comes with."""
        store = getattr(self.room, "store", None)
        if store is None:
            # Gray Walled Room: a couple of Humans to greet the player.
            self.spawn_human(np.array([3.0, 0.0, -2.0], dtype=np.float32))
            self.spawn_human(np.array([-4.0, 0.0, -5.0], dtype=np.float32))
            return None

        keeper = self.spawn_shopkeeper(store.staff_point)
        # Face down the shop, toward the door and the customer side of the
        # counter.
        keeper.yaw = 90.0
        keeper.home_yaw = 90.0
        # A few people already out on the pavement, so the street is not
        # deserted and the shop gets used without the player doing anything.
        #
        # They are spawned well clear of the player: an NPC inside
        # NOTICE_DIST (4.2 m) locks into the LOOK state and stares instead
        # of getting on with its life, which stopped anyone ever shopping.
        ax, az = float(store.approach_point[0]), float(store.approach_point[2])
        for dx, dz in ((-9.0, 2.0), (7.5, 1.2), (-13.0, 4.5), (12.0, 4.0)):
            self.spawn_human(np.array([ax + dx, 0.0, az + dz],
                                      dtype=np.float32))
        return keeper

    def spawn_shopkeeper(self, pos=None):
        """Spawn the SimplyMart cashier. He stays where he is put."""
        from .shopkeeper import Shopkeeper
        if pos is None:
            pos = self.player.pos + self.player.forward_flat * 3.0
        k = Shopkeeper(np.array([pos[0], 0.0, pos[2]], dtype=np.float32))
        self.humans.append(k)
        return k

    def spawn_drunko(self, pos=None):
        """Spawn a Drunko. Command-line only - never in the menu."""
        from .drunko import Drunko
        if pos is None:
            pos = self.player.pos + self.player.forward_flat * 3.0
        d = Drunko(np.array([pos[0], 0.0, pos[2]], dtype=np.float32))
        self.humans.append(d)
        return d

    def spawn_police(self, pos=None):
        """Spawn an officer. Same list as everyone else - see spawn_jerk."""
        if pos is None:
            pos = self.player.pos + self.player.forward_flat * 3.0
        o = Police(np.array([pos[0], 0.0, pos[2]], dtype=np.float32))
        self.humans.append(o)
        return o

    def spawn_weirdo(self, pos=None):
        """Spawn a Weirdo. Same list as everyone else - see spawn_jerk."""
        if pos is None:
            pos = self.player.pos + self.player.forward_flat * 3.0
        w = Weirdo(np.array([pos[0], 0.0, pos[2]], dtype=np.float32))
        self.humans.append(w)
        return w

    def spawn_jerk(self, pos=None):
        """Spawn the hostile NPC variant.

        Jerks live in the same `humans` list as everyone else - they are the
        same kind of thing, and keeping one list means the AI, the footstep
        mixer and the renderer all treat them identically without special
        cases.
        """
        if pos is None:
            pos = self.player.pos + self.player.forward_flat * 3.0
        j = Jerk(np.array([pos[0], 0.0, pos[2]], dtype=np.float32))
        self.humans.append(j)
        return j

    def set_violence(self, on):
        """Apply the violence toggle to NPCs already in the world.

        Switching it off mid-brawl has to stop the brawl, otherwise the
        fighters would stay locked in their combat states until something
        else interrupted them.
        """
        if on:
            return
        for h in self.humans:
            if getattr(h, "defeated", False):
                continue          # the fallen stay fallen - defeat is final
            h.health = h.max_health
            h.fear = 0.0
            h.punch_anim = 0.0
            h.has_gun = False
            h.gun_drawn = 0.0
            h.pinned_by = None
            h.pinning = None
            h.pin_time = 0.0
            if h.state in h.COMBAT_STATES:
                h._combat_reset()

    def spawn_prop(self, kind, pos=None):
        if kind not in PROP_DEFS:
            return None
        if kind == "car":
            return self.spawn_car(pos)
        size, colour, mesh = PROP_DEFS[kind]
        if pos is None:
            # place it just in front of the player and a little below eye
            # level, so it settles inside interact range and in view
            fwd = self.player.forward
            pos = self.player.eye + fwd * 2.4
            pos[1] = max(size[1] / 2.0 + 0.05, self.player.pos[1] + 1.1)
        p = Prop(kind, pos, size, colour, mesh)
        p.vel = self.player.forward.astype(np.float32) * 1.1
        self.props.append(p)
        if kind in ("billboard_blank", "billboard_random"):
            self.billboard_edit = p
            self.billboard_mode = "text" if kind == "billboard_blank" else "design"
            self.console.open = True
            self.console.text = ""
            if self.billboard_mode == "text":
                self.notify("Type billboard text, then press Enter")
            else:
                self.notify("Design: random, mart, sandbox, city, caution, pizza, arcade, space, transit")
        return p

    # ------------------------------------------------------------- the car
    def _car_spawn_spot(self):
        """Where a Sedan dropped from the menu should land.

        On the City's road if there is one - a car belongs on the tarmac,
        not on the shop floor. Otherwise just in front of the player.
        """
        road = getattr(self.room, "road_centre", None)
        if road is not None:
            rz, rdepth = float(road[0]), float(road[1])
            # a couple of metres into the near lane, level with the player
            return np.array([float(self.player.pos[0]),
                             0.0,
                             rz - rdepth * 0.25], np.float32)
        return self.player.pos + self.player.forward_flat * 4.6

    def _car_spawn_candidates(self, spot):
        """`spot`, then walk back toward the player, then out to each side.

        Yields candidate positions in order of preference. The caller takes
        the first one that is not inside a wall. A car is 4.4 m long, so
        the ring is wide enough that one of these is almost always clear.
        """
        yield np.asarray(spot, np.float32)
        back = np.asarray(self.player.pos, np.float32) - spot
        back[1] = 0.0
        n = float(np.linalg.norm(back))
        if n > 1e-3:
            back = back / n
            for f in (0.35, 0.7, 1.0):
                yield (spot + back * 4.6 * f).astype(np.float32)
        right = self.player.right_flat
        for d in (4.0, -4.0, 8.0, -8.0):
            yield (spot + right * d).astype(np.float32)

    def spawn_car(self, pos=None, yaw=None):
        """Put a Sedan in the world. It is driveable the moment it lands.

        There is exactly one kind of car, and it is a Car rather than a
        Prop: same interface (pos/size/yaw/aabb/update) so everything that
        already walks the prop list - picking, removal, clearing - keeps
        working, but with a real tyre model and a driver seat.
        """
        if pos is None:
            spot = self._car_spawn_spot()
        else:
            spot = np.asarray(pos, np.float32)
        # If you are not looking anywhere in particular, the car faces away
        # from you - which is what you want when you walk round to the door.
        if yaw is None:
            yaw = self.player.yaw + 180.0
        # Never drop it on top of an existing car: two Sedans in the same
        # spot is the one thing the engine has no answer for.
        for p in self.props:
            if getattr(p, "kind", "") == "car" and \
                    float(np.linalg.norm((p.pos - spot)[[0, 2]])) < 3.2:
                spot = spot + self.player.right_flat * 3.6
                break
        # ...and never inside a wall, which is what the old 4.6 m straight
        # ahead did whenever the player was facing a shopfront. Try the
        # preferred spot, then walk it back toward the player, then fan out
        # to either side.
        if self.static_colliders:
            probe = Car(spot, yaw=yaw)
            for candidate in self._car_spawn_candidates(spot):
                probe.pos[:] = candidate
                if not probe._blocked(candidate, self.static_colliders):
                    spot = candidate
                    break
        car = Car(spot, yaw=yaw)
        car.door_locked = False
        self.props.append(car)
        self.notify("Sedan spawned - L locks the door, E gets in")
        return car

    def car_near_player(self, reach=4.2):
        """Nearest car whose driver door you could plausibly reach."""
        best, best_d = None, reach
        for p in self.props:
            if getattr(p, "kind", "") != "car":
                continue
            d = float(np.linalg.norm((p.driver_door_pos() - self.player.pos)[[0, 2]]))
            if d < best_d:
                best, best_d = p, d
        return best

    def driving_car(self):
        """The car whose seat you are currently sitting in, or None."""
        for p in self.props:
            if getattr(p, "kind", "") == "car" and p.driver == "player":
                return p
        return None

    def enter_car(self, car=None):
        """Sit in the driver's seat and take the wheel.

        Deliberately frictionless: there is no key, no ignition, no
        cutscene. Looking at the door and pressing E puts you behind the
        wheel and the keys start working, because a sandbox should not ask
        you to find the keys first.
        """
        if self.show_menu or self.console.open:
            return False
        if car is None:
            car = self.car_near_player()
        if car is None:
            self.notify("No car to get into")
            return False
        if car.jerk_driving:
            self.notify("The Jerk is in the driver's seat")
            return False
        if car.driver == "player":
            return False
        # A locked door is locked to you too. L opens it - that is the
        # whole point of a lock being a choice rather than a decoration.
        if car.door_locked:
            self.notify("Driver door is locked - press L to unlock")
            self._play("tick", 0.4)
            return False
        car.seat_player()
        self.driver_car = car
        self.hud_message = ""
        self.notify("Driving - WASD drive, SPACE handbrake, F to get out")
        self._play("tick", 0.5)
        return True

    def eject_from_car(self, car=None):
        """Throw yourself out of a moving car.

        It is a stupid thing to do and it should feel like one: you keep the
        car's velocity, you get a shove upward, and the landing costs you
        health in proportion to how fast you were going. With Violence OFF
        nothing can steal the car, so the eject is the only reason to leave
        a moving one; with it ON it is a way out of a car you have lost the
        fight for.
        """
        if car is None:
            car = self.driving_car()
        if car is None:
            return False
        speed = abs(float(car.speed))
        if speed < 3.0:
            return self.exit_car(car)
        spot = car.exit_point()
        car.driver = None
        car.ai = None
        car.door_goal = 1.0
        car.door_locked = False
        car.handbrake = False
        car.throttle = 0.0
        car.steer = 0.0
        car.remote = False
        self.driver_car = None
        p = self.player
        p.pos[:] = np.array([spot[0], 0.0, spot[2]], np.float32)
        p.view_height = 1.68
        p.vel[:] = car.vel.copy()
        p.vel[1] = max(4.2, speed * 0.30)
        p.on_ground = False
        out = car.driver_side.copy()
        p.apply_knock(out, force=3.4 + speed * 0.16, lift=0.0)
        dmg = m.clamp((speed - 6.0) * 1.5, 0.0, 42.0)
        if dmg > 0.5:
            p.take_hit(dmg, attacker=None)
        self.shake(min(0.5, speed / 26.0))
        self._play("whoosh", 0.8)
        self._play("thud", 0.55)
        self.notify("You bailed out!")
        if self.pad is not None:
            self.pad.rumble(0.7, 0.5, 200)
        return True

    def exit_car(self, car=None):
        """Step out of the driver's door and stand beside the car."""
        if car is None:
            car = self.driving_car()
        if car is None:
            return False
        spot = car.exit_point()
        # and stay clear of the bodywork, whatever the car is doing
        car.driver = None
        car.door_goal = 1.0
        car.door_locked = False
        car.throttle = car.steer = car.brake = 0.0
        car.handbrake = True
        car.speed = 0.0
        car.ai = None
        self.driver_car = None
        self.player.pos[:] = np.array([spot[0], 0.0, spot[2]], np.float32)
        self.player.vel[:] = 0.0
        self.player.view_height = 1.68
        self.notify("Out of the car")
        self._play("tick", 0.45)
        return True

    def throw_player_out(self, car, jerk=None, by_hand=True):
        """A Jerk yanks the door open and throws the player out of the seat.

        The shove is the game's own knockback, so the player tumbles the
        way any shoved player tumbles. Invincibility is untouched by this:
        being thrown is not damage, it is an invitation to leave.
        """
        spot = car.throw_point()
        car.driver = None
        car.door_goal = 1.0
        car.door_locked = False
        self.driver_car = None
        p = self.player
        p.pos[:] = np.array([spot[0], 0.0, spot[2]], np.float32)
        p.vel[:] = 0.0
        p.view_height = 1.68
        away = spot - car.pos
        away[1] = 0.0
        if float(np.linalg.norm(away)) < 1e-3:
            away = car.right.copy()
        p.apply_knock(away, force=Car.THROW_FORCE, lift=2.6)
        self._play("thud", 0.9)
        self.shake(0.45)
        self.notify("A Jerk threw you out of the car and stole it!")
        self.speak("Jerk", "Get out. I'm driving.")
        car.stage = None
        car.stage_t = 0.0

        # The Jerk gets in the moment you leave the seat.
        if jerk is not None and not getattr(jerk, "defeated", False):
            car.seat_jerk(jerk)
            car.door_goal = 1.0
        return True

    def place_selected(self):
        """Left click in the world: place whatever the menu selected.

        The spawn menu only SELECTS; the click out here is what brings
        the thing in, character or prop alike.
        """
        self.spawn_selected()

    def spawn_selected(self):
        self.spawn_index(self.selected)

    def _free_spot(self):
        """Nearest clear point ahead of the player.

        Dropping two spawns on the same spot put the second one inside
        the first - a Human landing face-down on a crate. Walk the aim
        line out until nothing spawned overlaps the point.
        """
        f = self.player.forward_flat
        base = self.player.pos
        for d in (3.0, 3.8, 4.6, 5.4, 2.2):
            p = base + f * d
            if all(float(np.linalg.norm(pr.pos[[0, 2]] - p[[0, 2]])) >= 1.2
                   for pr in self.props) and \
               all(float(np.linalg.norm(hu.pos[[0, 2]] - p[[0, 2]])) >= 0.8
                   for hu in self.humans):
                return p
        return base + f * 3.0

    def spawn_index(self, idx, age_override=None):
        key, label, cat = ITEMS[idx]
        spot = self._free_spot()
        if key == "human":
            choice = (age_override if age_override is not None else
                      getattr(self.spawn_menu, "human_age_choice", "random"))
            if choice not in ("random", *Human.AGES):
                choice = "random"
            age = None if choice == "random" else choice
            self.spawn_human(age=age, pos=spot)
            label = ("Human (Random Age)" if age is None else
                     f"Human ({age.title()})")
        elif key == "weirdo":
            self.spawn_weirdo(pos=spot)
        elif key == "jerk":
            self.spawn_jerk(pos=spot)
        elif key == "police":
            self.spawn_police(pos=spot)
        else:
            size, _c, _m = PROP_DEFS[key]
            drop = spot.copy()
            drop[1] = size[1] / 2.0 + 0.8
            self.spawn_prop(key, drop)
        self.notify(f"Spawned {label}")

    def clear_spawns(self):
        n = len(self.props) + max(0, len(self.humans))
        self.props.clear()
        self.humans.clear()
        self.notify(f"Cleared {n} object(s)")

    # -------------------------------------------------------------- HUD
    def notify(self, text, seconds=2.2):
        self.hud_message = text
        self.hud_timer = seconds

    def speak(self, name, text, seconds=4.0):
        self.dialogue_name = name
        self.dialogue = text
        self.dialogue_timer = seconds

    # ---------------------------------------------------------- picking
    def _ray_hit(self, max_dist=6.5):
        """What is the player looking at? Returns ('human'|'prop', obj, dist)."""
        origin = self.player.eye
        direction = self.player.forward
        best = (None, None, max_dist)

        for h in self.humans:
            hit = self._ray_aabb(origin, direction, h.aabb)
            if hit is not None and hit < best[2]:
                best = ("human", h, hit)
        for p in self.props:
            hit = self._ray_aabb(origin, direction, p.aabb)
            if hit is not None and hit < best[2]:
                kind = "car" if getattr(p, "kind", "") == "car" else "prop"
                best = (kind, p, hit)
        return best

    @staticmethod
    def _ray_aabb(origin, direction, box):
        # guard against division by zero for axis-aligned rays
        safe = np.where(np.abs(direction) < 1e-8, 1e-8, direction)
        inv = 1.0 / safe
        t1 = (box.min - origin) * inv
        t2 = (box.max - origin) * inv
        tmin = float(np.max(np.minimum(t1, t2)))
        tmax = float(np.min(np.maximum(t1, t2)))
        if tmax < max(tmin, 0.0):
            return None
        return tmin if tmin > 0 else None

    def try_punch(self):
        """Throw a swing at whatever the crosshair is covering.

        Only with Violence on - it is the one rule the punch obeys. The
        fist flies either way; damage and bad feelings land only if there
        is somebody in reach at the contact moment.
        """
        if self.show_menu or self.punch_t > 0.0:
            return
        if not bool(getattr(self.settings, "violence", False)):
            self.notify("Violence is toggled off")
            return
        self.punch_t = PunchHand.PUNCH_TIME
        self.punch_fired = False
        self._play("whoosh", 0.5)

    def _land_punch(self):
        """The fist connects: hurt whoever is under the crosshair."""
        kind, obj, dist = self._ray_hit(max_dist=self.PUNCH_REACH)
        if kind != "human" or not obj.alive:
            return
        put_down = obj.take_hit(random.uniform(*self.PUNCH_DAMAGE),
                                self.player)
        self._play("thud", 0.8)
        if put_down or not obj.alive:
            obj.provoked_player = None      # beaten for good: full reset
            return
        # They know exactly who hit them. A punch is a direct provocation,
        # so even with "Ignored by NPCs" on the victim remembers the player
        # long enough to fight back or run - take_hit already picks which.
        obj.provoked_player = self.player

    def _play(self, name, vol=1.0):
        """One-shot sfx; silent in every failure case."""
        try:
            if not self._sfx_ok or not pygame.mixer.get_init():
                return
            snd = self._sfx_cache.get(name)
            if snd is None:
                path = config.ASSETS / "sfx" / f"{name}.wav"
                if not path.exists():
                    self._sfx_ok = False
                    return
                snd = pygame.mixer.Sound(str(path))
                self._sfx_cache[name] = snd
            snd.set_volume(max(0.0, min(1.0, vol * float(
                getattr(self.settings, "sound_volume", 1.0)))))
            snd.play()
        except Exception:
            self._sfx_ok = False

    # ------------------------------------------------------------- voice
    def _service_voice(self, dt):
        """Play queued lines and push their lip-sync onto the speakers.

        NPCs only REQUEST lines (entities.request_voice); everything with
        a clock or a mixer lives here: distance volume, subtitles, and
        writing the utterance's (open, width) onto the face each frame.
        """
        for hu in list(self.utterances):
            if hu not in self.humans or not hu.alive:
                hu.speaking = False
                self.utterances.pop(hu, None)
                continue
            ut = self.utterances[hu]
            if ut.advance(dt):
                hu.speaking = False
                hu.viseme = 0.0
                hu.viseme_w = 1.0
                self.utterances.pop(hu, None)
            else:
                hu.viseme = ut.open
                hu.viseme_w = ut.width

        audible = (float(getattr(self.settings, "sound_volume", 1.0)) > 0.0
                   and pygame.mixer.get_init())
        for hu in self.humans:
            req = hu.voice_req
            if req is None:
                continue
            hu.voice_req = None
            if not audible or hu in self.utterances:
                continue                      # stays a silent babble line
            entry = self.voice_bank.get(req)
            if entry is None:
                continue                      # line not recorded (yet)
            snd, line = entry
            d = float(np.linalg.norm(hu.pos - self.player.pos))
            vol = max(0.0, min(1.0, 1.25 - d / 14.0))
            if vol <= 0.02:
                continue                      # too far to hear
            snd.set_volume(vol * float(
                getattr(self.settings, "sound_volume", 1.0)))
            snd.play()
            hu.speaking = True
            hu.say_timer = 0.0                # the jaw belongs to the words
            self.utterances[hu] = Utterance(line)
            self.speak(hu.name, line.text, max(2.5, line.duration + 0.8))

    def interact(self):
        """Right click - or E, which is the same act on the keyboard."""
        if self.driver_car is not None:
            self.exit_car()
            return
        kind, obj, dist = self._ray_hit()
        if kind == "car":
            self._interact_car(obj)
            return
        if kind == "human":
            line = obj.interact(self.player.pos)
            seconds = max(4.0, getattr(obj, "say_duration", 4.0))
            self.speak(obj.name, line, seconds)
            return
        if kind == "prop":
            obj.push(self.player.forward, force=7.5)
            self.notify(f"Nudged {obj.kind}")
            return
        self.notify("Nothing to interact with")

    def toggle_car_lock(self, car):
        """Lock or unlock the driver's door, and say which you did.

        This is the player's side of the only car rule a lock affects: a
        locked door cannot be yanked open from outside, so a Jerk has to
        break the window instead - which makes noise, takes time, and
        leaves you a window down for the rest of the session.
        """
        if car is None:
            return False
        if car.jerk_driving:
            self.notify("The Jerk has the keys")
            return False
        locked = car.set_door_locked(not car.door_locked)
        self._play("tick", 0.5)
        if locked:
            self.notify("Driver door locked")
        else:
            self.notify("Driver door unlocked")
        return locked

    def _interact_car(self, car):
        """One context-sensitive verb: get in, get out, or get an answer."""
        if car.driver == "player":
            self.exit_car(car)
        elif car.jerk_driving:
            self.notify("The Jerk is in the driver's seat")
        elif car.driver is not None:
            self.notify("Somebody is already driving")
        else:
            self.enter_car(car)

    def remove_looked_at(self):
        kind, obj, _ = self._ray_hit(max_dist=8.0)
        if kind == "human":
            self.humans.remove(obj)
            self.notify("Removed Human")
        elif kind == "prop":
            self.props.remove(obj)
            self.notify(f"Removed {obj.kind}")
        else:
            self.notify("Nothing there")

    BILLBOARD_DESIGNS = {
        "mart": "billboard_simplymart", "simplymart": "billboard_simplymart",
        "sandbox": "billboard_sandbox", "city": "billboard_city",
        "caution": "billboard_caution", "warning": "billboard_caution",
        "pizza": "billboard_pizza", "arcade": "billboard_arcade",
        "space": "billboard_space", "transit": "billboard_transit",
    }

    def _finish_billboard_design(self, text):
        """Apply a named design, or choose uniformly when blank/random."""
        import random
        p = self.billboard_edit
        self.billboard_edit = None
        self.billboard_mode = None
        if p is None:
            return
        choice = text.strip().lower()
        if choice in ("", "random"):
            key = random.choice(sorted(set(self.BILLBOARD_DESIGNS.values())))
        else:
            key = self.BILLBOARD_DESIGNS.get(choice)
            if key is None:
                key = random.choice(sorted(set(self.BILLBOARD_DESIGNS.values())))
                self.notify(f"Unknown design; chose {key.removeprefix('billboard_')}")
        p.billboard_texture = key
        self.notify(f"Billboard design: {key.removeprefix('billboard_')}")

    def _finish_billboard_text(self, text):
        """Turn entered text into a unique live texture for the blank board."""
        p = self.billboard_edit
        self.billboard_edit = None
        self.billboard_mode = None
        if p is None:
            return
        text = (text.strip() or "YOUR MESSAGE HERE")[:64]
        surf = pygame.Surface((1024, 384), pygame.SRCALPHA)
        surf.fill((238, 235, 223, 255))
        pygame.draw.rect(surf, (36, 40, 48), surf.get_rect(), 18)
        words, lines, line = text.split(), [], ""
        font = pygame.font.Font(str(config.FONT_DIR / "Poppins-SemiBold.ttf"), 72)
        for word in words:
            trial = (line + " " + word).strip()
            if font.size(trial)[0] > 900 and line:
                lines.append(line); line = word
            else:
                line = trial
        if line: lines.append(line)
        lines = lines[:3]
        y = 192 - len(lines) * 46
        for line in lines:
            img = font.render(line, True, (29, 35, 46))
            if img.get_width() > 900:
                img = pygame.transform.smoothscale(img, (900, img.get_height()))
            surf.blit(img, img.get_rect(center=(512, y)))
            y += 92
        key = f"billboard_custom_{id(p)}"
        from .renderer import load_texture_surface
        self.textures[key] = load_texture_surface(surf)
        p.billboard_texture = key
        self._prop_cache.pop((p.kind, tuple(round(float(v), 4) for v in p.size)), None)
        self.notify(f"Billboard text set: {text}")

    # --------------------------------------------------------- commands
    def run_command(self, text):
        """Execute one console line; unknown words get a nudge."""
        if not text:
            return
        parts = text.split()
        cmd = parts[0].lower()
        arg = " ".join(parts[1:]).lower().strip()
        if cmd == "help":
            self.notify("help | spawn <item>|drunko|car [lock|unlock] | select <item> | "
                        "car enter|exit | clear | remove | map room|city "
                        "| violence on|off | invincible on|off "
                        "| stamina on|off")
        elif cmd == "select":
            idx = self._item_index(arg)
            if idx is None:
                self.notify("No such item")
            else:
                self.selected = idx
                self.notify(f"Selected {ITEMS[idx][1]}")
        elif cmd == "spawn":
            if arg in ("shopkeeper", "keeper", "cashier"):
                self.spawn_shopkeeper()
                self.notify("Spawned")
                return
            if arg == "drunko":
                self.spawn_drunko()
                self.notify("Spawned Drunko")
                return
            idx = self._item_index(arg)
            if idx is None:
                self.notify("No such item")
            else:
                self.spawn_index(idx)
        elif cmd == "car":
            if arg in ("enter", "getin", "drive"):
                self.enter_car()
            elif arg in ("exit", "getout", "leave"):
                self.exit_car()
            elif arg in ("lock", "unlock"):
                car = self.driver_car or self.car_near_player(reach=5.0)
                if car is None:
                    self.notify("No car in reach")
                else:
                    car.set_door_locked(arg == "lock")
                    self.notify(f"Driver door {'locked' if arg == 'lock' else 'unlocked'}")
            else:
                self.spawn_car()
        elif cmd == "clear":
            self.clear_spawns()
        elif cmd == "remove":
            self.remove_looked_at()
        elif cmd == "map":
            if arg in ("room", "gray", "grey"):
                self.set_map(self.MAP_ROOM)
            elif arg == "city":
                self.set_map(self.MAP_CITY)
            else:
                self.notify("Maps: room, city")
        elif cmd == "violence":
            self.settings.violence = arg == "on"
            self.set_violence(self.settings.violence)
            self.notify(f"Violence {'on' if arg == 'on' else 'off'}")
        elif cmd == "invincible":
            self.settings.invincibility = arg == "on"
            self.notify(f"Invincibility {'on' if arg == 'on' else 'off'}")
        elif cmd == "stamina":
            self.settings.infinite_stamina = arg == "on"
            self.notify(f"Infinite stamina {'on' if arg == 'on' else 'off'}")
        else:
            self.notify("Unknown command - type help")

    def _item_index(self, arg):
        from .spawnmenu import DISPLAY_NAMES
        for i, (k, label, _c) in enumerate(ITEMS):
            if arg in (k, label.lower(), DISPLAY_NAMES.get(k, label).lower()):
                return i
        return None

    # ------------------------------------------------------------ events
    def _menu_pick(self, idx):
        """A tile was clicked: select it. The world click does the spawn."""
        self.selected = idx
        key, label, _cat = ITEMS[idx]
        if key == "human":
            self.notify("Choose Human age below, press TAB, then click to spawn")
        else:
            self.notify(f"Selected {label} - click in the world to place")

    def _select_key(self, key):
        for i, (k, label, _c) in enumerate(ITEMS):
            if k == key:
                self.selected = i
                self.notify(label)
                return

    def set_menu(self, is_open):
        """Open/close the spawn menu and hand the mouse back and forth.

        While the menu is up the pointer has to be free to move over the
        tiles, so the capture that drives mouse-look is released. Closing it
        re-captures, which also stops the panel's own click from being read
        as a look-drag on the next frame.
        """
        self.show_menu = bool(is_open)
        self.spawn_menu.open = self.show_menu
        if self.show_menu:
            self.spawn_menu.mouse = pygame.mouse.get_pos()
        try:
            pygame.event.set_grab(not self.show_menu)
            pygame.mouse.set_visible(False)
            # Drop the delta built up while the pointer was free, or the view
            # snaps the instant the menu closes.
            pygame.mouse.get_rel()
        except Exception:
            pass

    def handle_event(self, ev):
        # The command line swallows everything while open, so typing never
        # swings the view, spawns props or feeds the menus.
        if self.console.open:
            if self.billboard_edit is not None:
                callback = (self._finish_billboard_text if self.billboard_mode == "text"
                            else self._finish_billboard_design)
            else:
                callback = self.run_command
            self.console.handle_event(ev, callback)
            return

        # The menu sits in front of the world: while it is open it gets first
        # refusal on every event, so clicks land on tiles instead of spawning
        # props into the room behind the panel.
        if self.show_menu:
            if self.spawn_menu.handle_event(ev, self.size, self._menu_pick):
                if not self.spawn_menu.open:
                    self.set_menu(False)
                return
            if not self.spawn_menu.open:
                self.set_menu(False)
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                # A left click that missed every tile closes the panel.
                # The spawn itself is the NEXT click, out in the world.
                self.set_menu(False)
                return

        if ev.type == pygame.MOUSEMOTION:
            buttons = pygame.mouse.get_pressed()
            grabbed = pygame.event.get_grab()
            # look by dragging (or freely when the mouse is captured)
            if grabbed or buttons[0] or buttons[2]:
                dx, dy = ev.rel
                self.player.look(dx, dy)

        elif ev.type == pygame.MOUSEBUTTONDOWN:
            if ev.button == 1:
                self.place_selected()
            elif ev.button == 3:
                self.interact()
            elif ev.button == 4:
                self.selected = (self.selected - 1) % len(ITEMS)
            elif ev.button == 5:
                self.selected = (self.selected + 1) % len(ITEMS)

        elif ev.type == pygame.KEYDOWN:
            # ---- behind the wheel: only the car's own keys --------------
            if self.driver_car is not None:
                if ev.key in (pygame.K_f, pygame.K_e, pygame.K_RETURN):
                    self.exit_car()
                elif ev.key == pygame.K_l:
                    self.toggle_car_lock(self.driver_car)
                elif ev.key == pygame.K_h:
                    self._honk(self.driver_car)
                elif ev.key == pygame.K_c:
                    self.third_person = not self.third_person
                    self.notify("Third-person view" if self.third_person
                                else "First-person view")
                elif ev.key == pygame.K_TAB:
                    self.set_menu(not self.show_menu)
                elif ev.key in (pygame.K_SLASH, pygame.K_BACKQUOTE):
                    self.console.open = True
                    self.console.text = ""
                return
            if ev.key == pygame.K_e:
                kind, obj, _d = self._ray_hit(max_dist=4.5)
                if kind == "car":
                    self._interact_car(obj)
            elif ev.key == pygame.K_f:
                car = self.car_near_player(reach=3.4)
                if car is not None and car.free_for_player:
                    self.enter_car(car)
                else:
                    self.flashlight = not self.flashlight
                    self.notify(f"Flashlight {'on' if self.flashlight else 'off'}")
            elif ev.key == pygame.K_l:
                car = self.car_near_player(reach=3.6)
                if car is not None and not car.jerk_driving:
                    self.toggle_car_lock(car)
            elif ev.key == pygame.K_h:
                car = self.car_near_player(reach=3.4)
                if car is not None:
                    self._honk(car)
            elif ev.key == pygame.K_v:
                self.try_punch()
            elif ev.key == pygame.K_r:
                self.remove_looked_at()
            elif ev.key == pygame.K_x:
                self.clear_spawns()
            elif ev.key == pygame.K_c:
                self.third_person = not self.third_person
                self.notify("Third-person view" if self.third_person else "First-person view")
            elif ev.key == pygame.K_TAB:
                self.set_menu(not self.show_menu)
            elif ev.key in (pygame.K_SLASH, pygame.K_BACKQUOTE):
                self.console.open = True
                self.console.text = ""
            elif ev.key == pygame.K_g:
                self._select_key("human")
            elif ev.key == pygame.K_j:
                self._select_key("jerk")
            elif ev.key == pygame.K_p:
                self._select_key("police")
            elif ev.key == pygame.K_q:
                self.selected = (self.selected - 1) % len(ITEMS)
                self.notify(ITEMS[self.selected][1])
            elif ev.key == pygame.K_e:
                self.selected = (self.selected + 1) % len(ITEMS)
                self.notify(ITEMS[self.selected][1])
            elif pygame.K_1 <= ev.key <= pygame.K_9 or ev.key == pygame.K_0:
                # Number row selects within the current page of 10. A normal
                # keyboard has no keys past 0, so items 11+ were unreachable:
                # 0 is treated as the tenth slot and SHIFT jumps to the second
                # page, which keeps every item selectable by keyboard.
                digit = 9 if ev.key == pygame.K_0 else ev.key - pygame.K_1
                page = 1 if (pygame.key.get_mods() & pygame.KMOD_SHIFT) else 0
                idx = page * 10 + digit
                if idx < len(ITEMS):
                    self.selected = idx
                    self.notify(ITEMS[idx][1])

    def _update_player_avatar(self, dt):
        """Mirror controller movement onto the visible third-person body."""
        av = self.avatar
        av.pos = self.player.pos.copy()
        av.yaw = self.player.yaw
        self._avatar_time += dt
        speed = float(np.linalg.norm(self.player.vel[[0, 2]]))
        if speed > 0.12:
            self._avatar_time += dt * speed * 2.2
            av.pose = walk_pose(self._avatar_time, min(1.0, speed / 4.6))
        else:
            av.pose = idle_pose(self._avatar_time)
        # Keep the Jerk-inspired hard brows and near-flat smug mouth without
        # running any hostile AI on the player's cosmetic body.
        av.mood = av.mood_target = -1.0
        av._animate_face(dt, self.player)

    def _third_person_eye(self):
        """Shoulder-height chase camera, pulled forward by world geometry.

        Behind the wheel this becomes a proper chase camera instead: it hangs
        off the back of the CAR, not off the invisible player body sitting in
        the driver's seat, and it looks where the car is going. A walking
        camera bolted to a seat 0.55 m behind the windscreen ends up inside
        the rear bench, which is what the first version did.
        """
        car = self.driver_car
        if car is not None:
            return self._chase_eye(car)

        target = self.player.pos + np.array([0.0, 1.35, 0.0], np.float32)
        back = -self.player.forward_flat * self.third_person_distance
        desired = target + back + np.array([0.0, 1.35, 0.0], np.float32)
        safe = target + np.array([0.0, 0.25, 0.0], np.float32)
        # March from the avatar toward the desired camera. The last clear
        # sample keeps walls from cutting between camera and player.
        for t in np.linspace(0.12, 1.0, 12):
            pt = target + (desired - target) * float(t)
            blocked = any(np.all(pt >= c.min - 0.12) and
                          np.all(pt <= c.max + 0.12)
                          for c in self.static_colliders)
            if blocked:
                break
            safe = pt
        return safe, target

    def _camera_inside_car(self, car):
        """True when the current camera is inside this car's glasshouse.

        Glass is skipped only for the car the eye is actually sitting in.
        Any other camera - chase, third person, a fixed beauty shot - is
        outside it and sees the glazing like every other car on the street.
        """
        if self.cam_override is not None:
            eye, target = self.cam_override
            # Keep a fixed camera inside the map, same as the chase camera:
            # the Gray Walled Room is a shell of thin boxes, and an eye put
            # outside it renders the inside of the wall (a flat grey void)
            # instead of the room.
            if self.room is not None:
                half = np.asarray(self.room.half, np.float32)
                lim = np.array([half[0] - 0.6, max(0.4, half[1] - 0.6),
                                half[2] - 0.6], np.float32)
                eye = np.clip(np.asarray(eye, np.float32), -lim, lim)
                self.cam_override = (eye, target)
            dx = float(eye[0]) - float(car.pos[0])
            dz = float(eye[2]) - float(car.pos[2])
            dy = float(eye[1])
            return (dx * dx + dz * dz) < 2.6 and 0.0 < dy < 1.9
        if self.driver_car is car:
            return not self.third_person
        return False

    def _chase_eye(self, car):
        """Chase camera behind a moving car.

        Distance and height both grow with speed, so it hangs back at 160 km/h
        and closes in when you are parking - the standard trick, and it is
        what keeps the car readable in frame at any speed. The look-at point
        is well ahead of the car, so the road you are about to hit fills the
        middle of the screen rather than the boot lid.
        """
        speed = abs(float(getattr(car, "speed", 0.0)))
        k = m.clamp(speed / 40.0, 0.0, 1.0)
        dist = 6.2 + 3.4 * k
        height = 2.5 + 0.95 * k
        # yaw offset from the right stick lets you look out of the side
        # without the camera losing the car
        yaw = math.radians(car.yaw + getattr(self, "cam_yaw_offset", 0.0))
        fwd = np.array([math.cos(yaw), 0.0, math.sin(yaw)], np.float32)
        target = car.pos + np.array([0.0, 0.95, 0.0], np.float32)
        desired = (car.pos - fwd * dist
                   + np.array([0.0, height, 0.0], np.float32))
        # keep it out of walls, same march the walking camera uses
        safe = desired
        for t in np.linspace(0.3, 1.0, 10):
            pt = target + (desired - target) * float(t)
            blocked = any(np.all(pt >= c.min - 0.15) and
                          np.all(pt <= c.max + 0.15)
                          for c in self.static_colliders)
            if blocked:
                break
            safe = pt
        # look further down the road the faster you are going
        ahead = car.pos + fwd * (7.0 + 9.0 * k) \
            + np.array([0.0, 0.55, 0.0], np.float32)
        # ...and keep the camera ITSELF inside the room. The march above only
        # avoids solid geometry; the map boundary is not a collider, so a car
        # parked against the end of the City put the eye outside the world
        # and the frame became sky.
        if self.room is not None:
            half = np.asarray(self.room.half, np.float32)
            for ax in (0, 2):
                lim = float(half[ax]) - 0.9
                safe[ax] = float(m.clamp(safe[ax], -lim, lim))
        return safe, ahead

    # ------------------------------------------------------------ update
    def update(self, dt):
        keys = pygame.key.get_pressed()
        if self.driver_car is not None:
            self._update_driving(dt, keys)
            return

        wish = np.zeros(3, dtype=np.float32)
        f = self.player.forward_flat
        r = self.player.right_flat
        if keys[pygame.K_w]:
            wish += f
        if keys[pygame.K_s]:
            wish -= f
        if keys[pygame.K_d]:
            wish += r
        if keys[pygame.K_a]:
            wish -= r

        jump = keys[pygame.K_SPACE]
        sprint = keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]

        # ---- the pad, mixed on top of the keys ----------------------
        # Analogue first and then OR'd with the keys, so both can drive at
        # once: the stick does not fight WASD, it adds to it. The weird
        # scaling (1 - |along|) is what keeps a diagonal from walking
        # 1.41x faster than a straight line on a square-deadzone stick.
        pad = self._pad_state()
        if pad is not None:
            ly, lx = pad.move
            if lx or ly:
                wish = wish + f * ly + r * lx
                mag = float(np.linalg.norm(wish[[0, 2]]))
                if mag > 1.0:
                    wish[[0, 2]] /= mag
            jump = jump or pad.hit("a")
            sprint = sprint or pad.held_any("leftshoulder")
            # look with the right stick
            dyaw, dpitch = self._pad_look(dt)
            if dyaw or dpitch:
                self.player.yaw += dyaw
                self.player.pitch = m.clamp(self.player.pitch + dpitch,
                                            -85.0, 85.0)
            # actions, edge-triggered
            if pad.hit("x"):
                self.interact()
            if pad.hit("righttrigger"):
                self.try_punch()
            if pad.hit("y"):
                car = self.car_near_player(reach=3.6)
                if car is not None and not car.jerk_driving:
                    self.toggle_car_lock(car)
                else:
                    self.notify("No car within reach")
            if pad.hit("leftshoulder") or pad.hit("rightshoulder"):
                step = -1 if pad.hit("leftshoulder") else 1
                self.selected = (self.selected + step) % len(ITEMS)
                self.notify(ITEMS[self.selected][1])

        colliders = list(self.static_colliders)
        # A car is solid to you on foot: you can walk into it, not through
        # it. While you are INSIDE one it must not be, or the seat you are
        # sitting in would count as a wall against your own camera.
        for p in self.props:
            if getattr(p, "kind", "") == "car":
                colliders.append(p.aabb)
            elif p.resting:
                colliders.append(p.aabb)

        self.player.update(dt, wish, jump, sprint, colliders)
        self._update_player_avatar(dt)

        for p in self.props:
            if getattr(p, "kind", "") == "car":
                self._step_car(p, dt, None)
            else:
                p.update(dt, self.room, self.props)
        violence = bool(getattr(self.settings, "violence", False))

        # player cheats come straight from the Settings page
        self.player.invincible = bool(getattr(self.settings, "invincibility",
                                              False))
        self.player.infinite_stamina = bool(getattr(self.settings,
                                                    "infinite_stamina",
                                                    False))
        if getattr(self.player, "just_downed", False):
            self.player.just_downed = False
            self.notify("Knocked out - back on your feet soon")
        if getattr(self.player, "just_revived", False):
            self.player.just_revived = False
            self.notify("Back up - watch yourself")

        # swing clock: the fist lands mid-animation, like an NPC's punch
        self.hand.time += dt
        if self.punch_t > 0.0:
            self.punch_t = max(0.0, self.punch_t - dt)
            phase = 1.0 - self.punch_t / PunchHand.PUNCH_TIME
            if not self.punch_fired and phase >= PunchHand.CONTACT:
                self.punch_fired = True
                self._land_punch()

        # Weapons are world objects, so the hand-off between NPCs has to be
        # brokered here - entities cannot see the prop list. Each frame:
        # tell every Jerk where the nearest dropped gun is, so its AI can
        # decide to go for it.
        if violence:
            loose = [p for p in self.props
                     if p.kind == "pistol" and not getattr(p, "claimed", False)]
            for h in self.humans:
                if getattr(h, "hostile", False) and h.alive and not h.has_gun \
                        and h.driving_car is None:
                    if loose:
                        h.loose_gun = min(
                            loose, key=lambda g: float(np.linalg.norm(
                                (g.pos - h.pos)[[0, 2]])))
                    else:
                        h.loose_gun = None

        self._update_car_world(dt, violence)
        seen = self._player_for_npcs()

        store = getattr(self.room, "store", None)
        for h in self.humans:
            # NPCs collide with the same world geometry the player does,
            # so they walk round walls and in through doorways.
            h.static_colliders = self.static_colliders
            # On a map with a shop, ordinary NPCs will occasionally go and
            # use it. The shopkeeper works there, so he is never a customer.
            if not getattr(h, "is_shopkeeper", False):
                h.store = store
            h.update(dt, self.room, seen, self.props,
                     ignore_player=getattr(self.settings, "ignored_by_npcs",
                                           False),
                     npcs=self.humans, violence=violence)
            # a driver rides where the car is, not where they think they are
            if getattr(h, "driving_car", None) is not None:
                car = h.driving_car
                h.pos = np.array([car.seat_root[0], 0.0, car.seat_root[2]],
                                 np.float32)
                h.yaw = car.yaw % 360.0

        self._service_weapons(violence)

        self.footsteps.update(dt, self.player, self.humans)
        self._service_voice(dt)

        # particles keep falling whether or not you are in a car; the car
        # audio fades out because there is no car to listen to
        self.effects.update(dt)
        self.car_audio.update(None, dt, active=False)
        if self.pad is not None:
            self.pad.poll()

        if self.hud_timer > 0:
            self.hud_timer -= dt
            if self.hud_timer <= 0:
                self.hud_message = ""
        if self.dialogue_timer > 0:
            self.dialogue_timer -= dt
            if self.dialogue_timer <= 0:
                self.dialogue = ""

    # ================================================================== #
    #  driving
    # ================================================================== #
    def _update_driving(self, dt, keys):
        """A frame spent behind the wheel of a Sedan.

        The world keeps living: props fall, NPCs wander, Jerks scheme. The
        only difference is that the PLAYER's controls now go to the car
        instead of the legs, and the camera is bolted to the seat.
        """
        car = self.driver_car
        if car is None or car.driver != "player":
            self.driver_car = None
            return

        # ---- controls ---------------------------------------------------
        up = bool(keys[pygame.K_w] or keys[pygame.K_UP])
        down = bool(keys[pygame.K_s] or keys[pygame.K_DOWN])
        left = bool(keys[pygame.K_a] or keys[pygame.K_LEFT])
        right = bool(keys[pygame.K_d] or keys[pygame.K_RIGHT])
        car.remote = True

        # ---- pedals: analogue if a pad is there, binary if not --------
        pad = self._pad_state()
        throttle = (1.0 if up else 0.0) + (-1.0 if down else 0.0)
        brake = 0.0
        steer_key = (1.0 if left else 0.0) + (-1.0 if right else 0.0)
        steer = steer_key
        handbrake = bool(keys[pygame.K_SPACE])
        if pad is not None and pad.connected:
            # Triggers are the whole reason to support a pad in this game: a
            # squeeze gives you a quarter of the engine's torque, and a car
            # you can feed in gently corners very differently to one you can
            # only drive flat-out.
            if pad.rt > 0.02:
                throttle = max(throttle, pad.rt)
            if pad.lt > 0.02:
                brake = pad.lt
                if pad.lt > 0.5:
                    throttle = min(throttle, 0.0)
            if abs(pad.lx) > 0.02:
                steer = pad.lx
            handbrake = handbrake or pad.held_any("b")
            # the right stick sweeps the view without letting go of the wheel
            dyaw, dpitch = self._pad_look(dt)
            if dyaw:
                self.cam_yaw_offset = m.clamp(
                    getattr(self, "cam_yaw_offset", 0.0) + dyaw, -105.0, 105.0)
            if dpitch:
                self.player.pitch = m.clamp(self.player.pitch + dpitch,
                                            -55.0, 55.0)

        car.throttle = m.clamp(throttle, -1.0, 1.0)
        car.brake = m.clamp(brake, 0.0, 1.0)
        car.steer = m.smooth_to(car.steer, m.clamp(steer, -1.0, 1.0),
                                12.0, dt)
        car.handbrake = handbrake

        # ---- pad buttons: one action each, edge-triggered ---------------
        # Edge-triggered matters: Y held down should lock the door once, not
        # sixty times a second, and X should get you out and leave you out.
        if pad is not None and pad.connected:
            if pad.hit("y"):
                self.toggle_car_lock(car)
            if pad.hit("x"):
                self.exit_car(car)
                return
            if pad.hit("rightstick"):
                self._honk(car)
            if pad.hit("back"):
                self.eject_from_car(car)
                return

        # the look-around offset springs back to centre when you let go,
        # so the camera always returns to where you are actually pointing
        off = getattr(self, "cam_yaw_offset", 0.0)
        if abs(off) > 0.05:
            self.cam_yaw_offset = m.smooth_to(off, 0.0, 3.6, dt)

        # ---- the car itself ---------------------------------------------
        self._step_car(car, dt, self.player)

        # ---- the camera rides in the seat -------------------------------
        self.player.pos[:] = np.array([car.seat_pos[0], 0.0,
                                       car.seat_pos[2]], np.float32)
        self.player.vel[:] = 0.0
        car.yaw = car.yaw % 360.0
        # staying in your own lane: the body is locked to the car's heading,
        # plus whatever the right stick has swept - the offset springs back,
        # so a glance over your shoulder costs you nothing but the glance
        self.player.yaw = (car.yaw + getattr(self, "cam_yaw_offset", 0.0)) \
            % 360.0
        self.player.pitch = m.smooth_to(self.player.pitch,
                                        m.clamp(self.player.pitch, -55, 55),
                                        8.0, dt)
        self.cam_roll = m.smooth_to(self.cam_roll, car.body_roll, 10.0, dt)
        self.player.view_height = 1.16
        self.player.health = max(self.player.health, 0.0)

        # driving is neither exhausting nor healing
        self.player.stamina = min(100.0, self.player.stamina + 22.0 * dt)
        self.player.exhausted = False
        self.player.on_ground = True
        self.hand.time += dt
        self.punch_t = 0.0

        # ---- the car's own presentation ---------------------------------
        # Tyre smoke is emitted from the REAR wheels, because that is the
        # axle that breaks away; a handbrake slide therefore lays two lines
        # of smoke from the back while the front stays planted.
        self._car_presentation(car, dt)
        self.car_audio.update(car, dt, active=True)

        # ---- the rest of the world carries on ---------------------------
        violence = bool(getattr(self.settings, "violence", False))
        for p in self.props:
            if getattr(p, "kind", "") == "car":
                if p is not car:
                    self._step_car(p, dt, None)
            else:
                p.update(dt, self.room, self.props)
        self.player.invincible = bool(getattr(self.settings, "invincibility",
                                              False))
        self.player.infinite_stamina = bool(getattr(self.settings,
                                                    "infinite_stamina", False))

        self._update_car_world(dt, violence)
        seen = self._player_for_npcs()
        store = getattr(self.room, "store", None)
        for h in self.humans:
            h.static_colliders = self.static_colliders
            if not getattr(h, "is_shopkeeper", False):
                h.store = store
            h.update(dt, self.room, seen, self.props,
                     ignore_player=getattr(self.settings, "ignored_by_npcs",
                                           False),
                     npcs=self.humans, violence=violence)
            if getattr(h, "driving_car", None) is not None:
                h.pos = np.array([h.driving_car.seat_root[0], 0.0,
                                  h.driving_car.seat_root[2]], np.float32)
                h.yaw = h.driving_car.yaw % 360.0
        self._service_weapons(violence)
        self.footsteps.update(dt, self.player, self.humans)
        self._service_voice(dt)
        self.effects.update(dt)
        if self.pad is not None:
            self.pad.poll()

        if self.hud_timer > 0:
            self.hud_timer -= dt
            if self.hud_timer <= 0:
                self.hud_message = ""
        if self.dialogue_timer > 0:
            self.dialogue_timer -= dt
            if self.dialogue_timer <= 0:
                self.dialogue = ""

    def _car_presentation(self, car, dt):
        """Smoke, and the audio bookkeeping, for a car being driven.

        Kept apart from the physics so that a headless test can step the car
        without needing a mixer, and so the emission rules (how much slip is
        enough slip) live in one readable place.
        """
        slip = abs(getattr(car, "slip", 0.0))
        sliding = slip > 2.0 or (car.handbrake and abs(car.speed) > 3.0)
        if sliding:
            # emit on a cadence rather than every frame, or 60 particles a
            # second turn a corner into a fog bank
            self._smoke_t -= dt
            if self._smoke_t <= 0.0:
                self._smoke_t = 0.045
                hw = propmodels.SIZE_CAR[1] * 0.5 - 0.075
                for sx in (-1, 1):
                    spot = (car.pos - car.forward * propmodels.CAR_AXLE_Z
                            + car.driver_side * (sx * hw))
                    spot = np.array([spot[0], 0.16, spot[2]], np.float32)
                    self.effects.smoke(
                        spot, vel=tuple(float(v) for v in -car.vel * 0.12),
                        n=1, size=0.44, life=0.80)
        else:
            self._smoke_t = 0.0

    def _step_car(self, car, dt, rider):
        """Physics + the sandbox's half of the car contract.

        Everything the car cannot see happens here: the world's colliders,
        the NPCs it can run over, and - when you are the one driving - the
        person who gets to jump out of the way. `rider` is the Player when
        the player is at the wheel, else None.
        """
        if car.driver == "player":
            car.remote = True
        colliders = [c for c in self.static_colliders]
        was = car.impact
        car.update(dt, colliders=colliders, room=self.room)
        car.remote = False

        # ---- the moment of impact -------------------------------------
        # A crash is the one thing in the game that can take the wheel off
        # you, so it is worth doing properly: sparks and dust at the contact
        # point, then - if it was hard enough - the airbag, and damage that
        # the bag and the belt have already taken most of.
        if car.just_hit > 0.0 and car.impact > 6.0 and car.impact >= was:
            self.shake(min(0.5, car.impact / 30.0))
            if car.impact > 9.0:
                self._play("crack", 0.5)
            nose = car.pos + car.forward * (car.HALF[2] * 0.9)
            self.effects.spark(
                (nose[0], 0.55, nose[2]),
                vel=tuple(float(v) for v in (-car.forward * car.impact * 0.18)),
                n=int(m.clamp(car.impact * 0.7, 3, 11)))
            self.effects.dust((nose[0], 0.3, nose[2]), n=4)
            if car.driver == "player" and car.impact > 11.0:
                self._crash_the_player(car, car.impact)
        if car.honk_t > 0.0 and car.honk_t > 0.24:
            self._play("tick", 0.6)

    def _crash_the_player(self, car, severity):
        """A hard crash in a car you are driving, with an airbag in it.

        Damage is scaled off the impact speed and then cut down by whatever
        the car's safety kit can absorb. That ordering matters: it means the
        airbag is a real saving on the first crash and completely absent on
        the second, which is the story the HUD then tells you.
        """
        absorb = car.crash_absorb(severity)
        dmg = m.clamp((severity - 6.0) * 3.4 * absorb, 0.0, 78.0)
        if dmg <= 0.4:
            return
        fired = car.deploy_airbag()
        if fired:
            self._play("whoosh", 0.85)
            self.shake(0.42)
            self.notify("Airbag!" if absorb < 0.5
                        else "Airbag deployed - that one would have hurt")
            if self.pad is not None:
                self.pad.rumble(0.85, 0.55, 260)
            self.effects.smoke(
                tuple(float(v) for v in car.seat_pos), n=14,
                size=0.30, life=1.5, colour=(0.94, 0.94, 0.92))
        else:
            if self.pad is not None:
                self.pad.rumble(1.0, 0.7, 320)
            self.notify("No airbag left - that one is on you")
        self.player.take_hit(dmg, attacker=None)

    def shake(self, amount):
        self.shake_mag = max(self.shake_mag, float(amount))

    def _honk(self, car):
        """The horn. Everyone within earshot flinches, nobody is amused."""
        car.honk_t = 0.35
        self._play("tick", 0.55)
        self.notify("Honk!")
        for h in self.humans:
            if h.driving_car is None and car._dist_to(h.pos) < 9.0 \
                    and h.alive and not getattr(h, "defeated", False):
                h.mood_target = -1.0
                if h.state in (h.STATE_IDLE, h.STATE_WANDER, h.STATE_LOOK):
                    h.state = h.STATE_FLEE if abs(car.speed) > 2.0 \
                        else h.STATE_LOOK
                    if h.state == h.STATE_FLEE:
                        h.state_timer = 1.2

    # ================================================================== #
    #  the car in the world: run-overs, dodging, the Jerk takeover
    # ================================================================== #
    # ================================================================== #
    #  controller plumbing
    # ================================================================== #
    def _pad_state(self):
        """The pad's state for this frame, or None if there is no pad.

        Reading through one method keeps every caller honest about the None
        case, and means the headless capture tools - which have no pad at
        all - exercise exactly the same code path as a player without one.
        """
        pad = getattr(self, "pad", None)
        if pad is None:
            return None
        st = getattr(pad, "state", None)
        if st is None or not st.connected:
            return None
        return st

    def _pad_look(self, dt):
        """Right-stick look delta in degrees, clamped to something sane."""
        pad = getattr(self, "pad", None)
        if pad is None:
            return 0.0, 0.0
        try:
            return pad.look(dt)
        except Exception:
            return 0.0, 0.0

    def release_input(self):
        """Let go of everything - the car included.

        Called when a menu takes the screen, because a key that was held when
        the menu came up stays 'down' as far as the world is concerned, and a
        car left at full throttle behind a paused game is a surprise nobody
        wants on resume.
        """
        car = self.driver_car
        if car is not None:
            car.throttle = 0.0
            car.steer = 0.0
            car.brake = 0.0
            car.handbrake = True
        self.cam_yaw_offset = 0.0

    def _player_for_npcs(self):
        """What NPCs are allowed to see: you, or the car you are sitting in.

        While you are driving you are a car, not a pedestrian: a Jerk needs
        something to run at, a punch needs a target, and the seat itself is
        a terrible place for either. This one object forwards all of that
        to the real player, so nothing downstream needs to know about cars.
        """
        car = self.driver_car
        if car is None:
            return self.player

        seated = _SEATED_PLAYER
        seated.pos = np.array([car.pos[0], 0.0, car.pos[2]], np.float32)
        seated.eye = seated.pos + np.array([0.0, 1.1, 0.0], np.float32)
        seated.vel = car.vel
        seated.car = car
        seated.real = self.player
        return seated

    def _update_car_world(self, dt, violence):
        """All the car-vs-people rules, in one place, in one order.

        1. Each person is told which car is worth running from. With
           Violence OFF that is every moving car; with it ON it is only
           civilian cars, because the Jerk-driven ones are deliberately
           not on the list. That one line is what makes "with Violence ON
           they may not move in time" true as a rule, not a dice roll.
        2. A person touched by moving bodywork takes the hit.
        3. Jerks with designs on a driver door are serviced.
        """
        ignored = bool(getattr(self.settings, "ignored_by_npcs", False))
        cars = [p for p in self.props if getattr(p, "kind", "") == "car"]

        # ---- 1. who is dodging what ------------------------------------
        for h in self.humans:
            h.react_car = None
            # People dodge differently depending on the violence setting:
            # an instant, never-fumbled sidestep without it, a hesitation
            # and a chance of freezing with it. entities.py owns that rule;
            # this is the one line that tells it which world it is in.
            h._violence_seen = violence
            if (h.driving_car is not None or h.defeated or not h.alive
                    or h.state in (h.STATE_PINNED, h.STATE_PIN)):
                continue
            nearest, nd = None, 16.0
            for car in cars:
                # A Jerk at the wheel is actively trying to hit people.
                # Only the violence-off world is allowed to see that.
                if car.jerk_driving and violence:
                    continue
                if abs(car.speed) < 1.2:
                    continue
                d = float(np.linalg.norm((car.pos - h.pos)[[0, 2]]))
                if d < nd:
                    nearest, nd = car, d
            h.react_car = nearest

        # ---- 2. run people over ----------------------------------------
        for car in cars:
            self._car_hit_people(car, dt, violence)

        # ---- 3. Jerks and the driver door ------------------------------
        self._service_jerk_car(dt, violence, ignored)

    def _car_hit_people(self, car, dt, violence):
        """Anything the moving bodywork touches gets run over.

        A hit only counts above HIT_MIN m/s - idling into somebody is a
        nudge, a full-speed impact is a bad afternoon. Everybody gets a
        moment of immunity afterwards so one pass is one hit, not sixty.
        """
        fwd_speed = car.forward_speed()
        if fwd_speed < Car.HIT_MIN:
            return
        points = car.sweep_points(7)
        for h in list(self.humans):
            if h.defeated or not h.alive or h.driving_car is not None:
                continue
            key = id(h)
            if key in car.hit_cooldowns:
                continue
            if not any(float(np.linalg.norm((pt - h.pos)[[0, 2]])) < 1.0
                       for pt in points):
                continue
            car.hit_cooldowns[key] = 1.2
            dmg = 24.0 + fwd_speed * 4.2
            put_down = h.take_hit(dmg, car)
            h.pos += car.forward * 0.8
            self._play("thud", 0.9)
            self.shake(min(0.55, 0.20 + fwd_speed / 38.0))
            if put_down:
                self.notify("Ran somebody over")
            if h.state not in h.COMBAT_STATES:
                h.state = h.STATE_FLEE
                h.state_timer = 6.0
                h.fear = 1.0
                # NOT `opponent = car`: everything in entities.py that
                # reads .opponent assumes a Human - .alive, .state, the
                # combat matrix - and a Car has none of it. A car is not
                # somebody you square up to; it is a thing you run from.
                # `fear` alone gives that without any of the combat code.
                h.opponent = None
            car.speed *= 0.88      # a body is not a wall, but you feel it

    def _service_jerk_car(self, dt, violence, ignored):
        """Decision-making for Jerks around cars.

        A. Violence OFF, or Ignored by NPCs ON:
               Jerks do nothing whatsoever with cars. A car they were
               driving is handed back and the Jerk walks off and lives a
               perfectly ordinary life, exactly like any other Human.
        B. Violence ON + Ignored OFF, and a Jerk has claimed the seat:
               It drives. Badly, at people, without braking.
        C. ...and the player is sitting in a car it can reach:
               It runs to the driver door, yanks it open and throws you
               out, then drives off in your car.
        D. Never while you are both inside the same car: the seat you are
           in is the one it wants, and it cannot want it while driving it.
        """
        cars = [p for p in self.props if getattr(p, "kind", "") == "car"]

        # ---- A. the off switch ------------------------------------------
        if not violence or ignored:
            for car in cars:
                if car.jerk_driving:
                    j = car.leave_jerk()
                    if j is not None:
                        j.driving_car = None
                        j._combat_reset()
                    car.stage = None
            self.car_ai_jerk = None
            return

        # ---- B. anybody already driving ---------------------------------
        for car in cars:
            if not car.jerk_driving:
                continue
            jerk = car.driver
            jerk.driving_car = car
            if car.ai is None or car.ai.jerk is not jerk:
                car.ai = CarDriver(jerk)
            thr, steer, brake, hb = car.ai.update(car, self.room,
                                                  self.humans, dt)
            car.throttle = thr
            car.steer = steer
            car.brake = brake
            car.handbrake = hb
            car.remote = True
            self.car_ai_jerk = jerk
            if car.door_locked and car.door_open < 0.02:
                car.stage = None

        # ---- C. a car the player is sitting in ------------------------
        # A car the player is sitting in always qualifies. An empty car
        # only does while the player is on foot - a parked car across the
        # room is not a threat until it starts moving.
        if self.driver_car is not None:
            self._advance_jerk_takeover(self.driver_car, dt)
        else:
            for car in cars:
                if car.occupied:
                    continue
                if car.stage is None:
                    if not any(car._dist_to(h.pos) < 30.0
                               for h in self.humans
                               if getattr(h, "hostile", False) and h.alive
                               and getattr(h, "driving_car", None) is None):
                        continue
                    car.stage = "approach"
                    car.stage_t = 0.0
                self._advance_jerk_takeover(car, dt)

    def _advance_jerk_takeover(self, car, dt):
        """Run to the door, get it open, throw the driver out, take the wheel.

        Shared by the player's car and any empty one. How the door gets
        open depends entirely on the lock, and that is the point of the
        lock:

            unlocked   approach -> yank        -> throw/drive -> drive
            locked     approach -> rattle -> smash -> yank -> throw/drive
                                                          -> drive

        A locked door is never opened by the handle. The Jerk hauls on it
        for a moment, gets nowhere, and puts his elbow through the window
        instead. Once the glass is gone the lock is irrelevant: he reaches
        in, pops the handle from the inside and throws you out.
        """
        candidates = [h for h in self.humans
                      if getattr(h, "hostile", False) and h.alive
                      and getattr(h, "driving_car", None) is None]
        if not candidates:
            car.stage = None
            return
        jerk = min(candidates, key=lambda h: car._dist_to(h.pos))
        door = car.driver_door_pos()

        if car.stage in (None, "approach"):
            car.stage = "approach"
            car.stage_t += dt
            gap = float(np.linalg.norm((jerk.pos - car.pos)[[0, 2]]))
            if gap > 1.45:
                d = door - jerk.pos
                d[1] = 0.0
                d = m.normalise(d)
                step = jerk.FIGHT_SPEED * 1.1
                jerk.vel[0], jerk.vel[2] = d[0] * step, d[2] * step
                jerk.pos[0] += jerk.vel[0] * dt
                jerk.pos[2] += jerk.vel[2] * dt
                jerk.face_towards(door, dt, rate=320.0)
                jerk.state = jerk.STATE_HUNT
            else:
                jerk.vel[:] = 0.0
                # He has arrived. What happens next is decided by the lock.
                car.stage = "rattle" if car.door_locked else "yank"
                car.stage_t = 0.0
                if car.door_locked:
                    self.speak("Jerk", random.choice(
                        ("Open it.", "Unlock it.", "Open the door.")))
                    self._play("tick", 0.5)
                else:
                    self.speak("Jerk", random.choice(
                        ("That's a nice car.", "Out. Now.", "My turn.")))
                    self._play("tick", 0.5)
            if car.stage_t > 16.0:
                car.stage = None
            return

        if car.stage == "rattle":
            # ---- hauling on a locked handle, getting nowhere -----------
            car.stage_t += dt
            jerk.vel[:] = 0.0
            jerk.face_towards(door, dt, rate=420.0)
            car.rattle_t = 0.12          # the door shakes; it does not open
            # He only rattles it for a moment. The glass goes at 0.85 s, or
            # sooner if he gets impatient - and never if the player unlocks
            # it mid-rattle, which is a real save and should feel like one.
            if not car.door_locked:
                car.stage = "yank"
                car.stage_t = 0.0
                self.speak("Jerk", random.choice(
                    ("That's a nice car.", "Out. Now.", "My turn.")))
                return
            if car.stage_t > 0.85:
                car.stage = "smash"
                car.stage_t = 0.0
                self._play("crack", 0.9)
                self.speak("Jerk", random.choice(
                    ("Have it your way.", "Fine.", "I knocked.")))
            return

        if car.stage == "smash":
            # ---- elbow through the driver's window ---------------------
            car.stage_t += dt
            jerk.vel[:] = 0.0
            jerk.face_towards(door, dt, rate=420.0)
            car.rattle_t = 0.0
            if car.smash_driver_window():
                # glass everywhere; the car loses its driver's window for
                # good, which is visible from inside and out
                self.shake(0.30)
                self.notify("A Jerk smashed your window!")
                door = car.driver_door_pos()
                self.effects.glass((door[0], 1.10, door[2]), n=16)
                self.effects.smoke((door[0], 1.05, door[2]), n=4,
                                   size=0.28, life=0.5,
                                   colour=(0.72, 0.78, 0.84))
                if self.pad is not None:
                    self.pad.rumble(0.55, 0.85, 220)
            if car.stage_t > 0.45:
                car.stage = "yank"
                car.stage_t = 0.0
            return

        if car.stage == "yank":
            car.stage_t += dt
            # The handle still does nothing on a locked door - he is
            # reaching through the window he just broke and popping it
            # from the inside. Unlock first, then the door opens.
            if car.door_locked and car.window_broken:
                car.door_locked = False
            car.open_driver_door()
            if car.door_open >= 0.55 or car.stage_t > 1.8:
                if car.driver == "player":
                    self.throw_player_out(car, jerk)
                else:
                    car.seat_jerk(jerk)
                    car.open_driver_door()
                car.stage = "drive"
                car.stage_t = 0.0
            return

        if car.stage == "drive":
            car.stage_t += dt
            # the new driver pulls the door shut - unless it is the player's
            # car being stolen, in which case the door swings behind it
            if car.door_open < 0.06 or car.stage_t > 2.5:
                car.lock_driver_door()
                car.stage = None

    # ------------------------------------------------------------- draw
    def _service_weapons(self, violence):
        """Drop guns from the fallen, and hand them to whoever picks one up.

        Kept out of the entities because it is the one part of combat that
        mutates the world's prop list, which only the Sandbox owns.
        """
        # ---- drops ------------------------------------------------------
        for h in self.humans:
            if not getattr(h, "wants_drop", False):
                continue
            h.wants_drop = False
            h.has_gun = False
            h.gun_drawn = 0.0
            # lay it on the floor beside the body
            off = np.array([math.cos(math.radians(h.yaw + 70.0)), 0.0,
                            math.sin(math.radians(h.yaw + 70.0))], np.float32)
            pos = h.pos + off * 0.55
            size, colour, mesh = PROP_DEFS["pistol"]
            p = Prop("pistol", np.array([pos[0], size[1] * 0.5 + 0.02,
                                         pos[2]], np.float32),
                     size, colour, mesh)
            self.props.append(p)
            self.notify("Officer down - sidearm dropped")

        if not violence:
            return

        # ---- pickups ----------------------------------------------------
        for h in self.humans:
            if not getattr(h, "pickup_ready", False):
                continue
            h.pickup_ready = False
            gun = getattr(h, "loose_gun", None)
            if gun is None or gun not in self.props or h.has_gun:
                continue
            self.props.remove(gun)
            h.has_gun = True
            h.gun_drawn = 0.0
            h.loose_gun = None
            h.state = h.STATE_SHOOT
            h.opponent = None            # re-pick now that anyone is fair game
            self.notify("The Jerk picked up the pistol!")

    def draw(self, screen):
        s = self.settings
        w, h = self.size
        # draw() has no dt of its own, so the shake clock advances at the
        # nominal frame rate. It only drives a sine, so the exact step does
        # not matter; what matters is that it advances at all.
        self._shake_t += 1.0 / 60.0
        dt = 1.0 / 60.0
        # Render the 3D view at a reduced resolution on weak machines. With
        # software rendering the cost is dominated by fragments, so halving
        # the resolution is close to a 4x saving. The framebuffer is then
        # stretched back over the window by glBlitFramebuffer.
        rs = getattr(s, "render_scale", 1.0)
        if rs < 0.999 and self._lowres is not None:
            rw, rh = self._lowres_size
            glBindFramebuffer(GL_FRAMEBUFFER, self._lowres)
            glViewport(0, 0, rw, rh)
        else:
            glViewport(0, 0, w, h)
        # The City's horizon is open, so the clear colour IS its sky; the
        # sealed Gray Walled Room never shows it and keeps the old charcoal.
        night = bool(getattr(s, "night", False))
        if night:
            # Night is a clear colour and a shader uniform, not a lighting
            # system: the sun term is scaled down and the ambient cooled, so
            # every surface in the world dims together and the only genuinely
            # bright things left are the lamps.
            glClearColor(0.035, 0.045, 0.075, 1.0)
        elif self.map_name == self.MAP_CITY:
            glClearColor(0.35, 0.56, 0.86, 1.0)
        else:
            glClearColor(0.13, 0.14, 0.16, 1.0)
        # The depth mask must be ON to clear depth. GL silently ignores
        # glClear(GL_DEPTH_BUFFER_BIT) while it is off, and the previous
        # frame can leave it off: a translucent surface drawn last (window
        # glass, a particle, a smoke puff) switches it off and nothing
        # switches it back until renderer.begin() resets it - which runs
        # AFTER this clear. The result was a frame that kept the previous
        # depth buffer, so the ground and every other far surface failed
        # their depth test and the world showed through as bare sky.
        #
        # In first person this was masked by the punch-hand viewmodel,
        # which cleared depth with a hand-drawn GL_DEPTH_BUFFER_BIT of its
        # own; the moment a third-person or fixed camera skipped the hand,
        # the bug appeared.
        glDepthMask(GL_TRUE)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glEnable(GL_DEPTH_TEST)

        proj = m.perspective(s.fov, w / max(1, h), 0.08, s.far)
        if self.cam_override is not None:
            eye, target = self.cam_override
            view = m.look_at(eye, target)
        elif self.third_person:
            eye, target = self._third_person_eye()
            view = m.look_at(eye, target)
        else:
            eye = self.player.eye
            # a crash rattles the camera - one decaying offset, no spring
            if self.shake_mag > 0.002:
                self.shake_mag *= math.exp(-9.0 * dt)
                jx = math.sin(self._shake_t * 71.0) * self.shake_mag * 0.16
                jy = math.sin(self._shake_t * 53.0 + 1.3) * self.shake_mag * 0.12
                eye = eye + self.player.right_flat * jx \
                    + np.array([0.0, jy, 0.0], np.float32)
            else:
                self.shake_mag = 0.0
            target = eye + self.player.forward
            if abs(self.cam_roll) > 0.05:
                up = (math.sin(math.radians(self.cam_roll)),
                      math.cos(math.radians(self.cam_roll)), 0.0)
                view = m.look_at(eye, target, up=up)
            else:
                view = m.look_at(eye, target)
        # tell the renderer the mask is on, so its state cache does not
        # think it still has to switch it (it would be right either way,
        # but a stale "off" costs a redundant call on every frame)
        self.renderer._depth_mask = True
        self.renderer.begin(view, proj, eye, quality=s.quality,
                            night=night)

        self._draw_room()
        for p in self.props:
            if getattr(p, "kind", "") == "car":
                self._draw_car(p)
            else:
                self._draw_prop(p)
        # particles last among the world draws: they are alpha-blended and
        # depth-write-off, so anything opaque behind them must already be in
        # the depth buffer for them to fade against
        self.effects.draw(self.renderer, self.meshes)

        # Humanoids are assemblies of many repeated meshes. Queue their
        # opaque parts and submit compatible pieces with instanced draws;
        # matrices, colours and final pixels are unchanged.
        self.renderer.start_batch()
        # The avatar belongs to a camera that is attached to the player. With
        # a fixed camera (the recorder's beauty shots) it stands wherever the
        # player happens to be - very often between the lens and the subject,
        # filling the frame with a pale body-shaped veil.
        if (self.third_person and self.driver_car is None
                and self.cam_override is None):
            self._draw_human(self.avatar)
        for hm in self.humans:
            if getattr(hm, "visible", True) and self._human_visible(hm, eye):
                self._draw_human(hm)
        self.renderer.flush_batch()

        if rs < 0.999 and self._lowres is not None:
            rw, rh = self._lowres_size
            glBindFramebuffer(GL_READ_FRAMEBUFFER, self._lowres)
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, 0)
            glBlitFramebuffer(0, 0, rw, rh, 0, 0, w, h,
                              GL_COLOR_BUFFER_BIT, GL_LINEAR)
            glBindFramebuffer(GL_FRAMEBUFFER, 0)
            glViewport(0, 0, w, h)

        # the fist is a first-person viewmodel; third-person shows the
        # player's full articulated body instead, and while driving both
        # hands are on the wheel.
        if (not self.third_person and self.driver_car is None
                and self.cam_override is None):
            self._draw_punch_hand()

    def _draw_punch_hand(self):
        """The player's gloved fist, drawn against the camera."""
        glClear(GL_DEPTH_BUFFER_BIT)
        # the hand frame maps the NPCs' rig hand through a reflection, so
        # drop backface culling for these few boxes (see handview.FRAME)
        glDisable(GL_CULL_FACE)
        phase = None
        if self.punch_t > 0.0:
            phase = 1.0 - self.punch_t / PunchHand.PUNCH_TIME
        eye = self.player.eye
        fwd = self.player.forward
        right = m.normalise(np.cross(fwd,
                                     np.array([0.0, 1.0, 0.0], np.float32)))
        up = m.normalise(np.cross(right, fwd))
        self.hand.draw(self.renderer, self.meshes, eye, right, up, fwd, phase)
        glEnable(GL_CULL_FACE)

    def _draw_room(self):
        # A map that draws itself (the City) does so; the Gray Walled Room
        # is drawn by the code below, unchanged.
        if hasattr(self.room, "draw"):
            self.room.draw(self.renderer, self.meshes, self.textures,
                           self.player.eye, self.store_logo_tex)
            return

        box = self.meshes["box"]
        w, hh, d = self.room.size
        t = self.room.thickness

        floor_tex = self.textures.get("concrete_floor")
        wall_tex = self.textures.get("wall_panel")

        # floor / ceiling
        self.renderer.draw(box, m.translate((0, -t / 2, 0)) @ m.scale((w, t, d)),
                           GRAY_FLOOR, texture=floor_tex)
        self.renderer.draw(box, m.translate((0, hh + t / 2, 0)) @ m.scale((w, t, d)),
                           GRAY_CEIL, texture=wall_tex)
        # four walls
        self.renderer.draw(box,
                           m.translate((0, hh / 2, -d / 2 - t / 2)) @ m.scale((w, hh, t)),
                           GRAY_WALL, texture=wall_tex)
        self.renderer.draw(box,
                           m.translate((0, hh / 2, d / 2 + t / 2)) @ m.scale((w, hh, t)),
                           GRAY_WALL, texture=wall_tex)
        self.renderer.draw(box,
                           m.translate((-w / 2 - t / 2, hh / 2, 0)) @ m.scale((t, hh, d)),
                           GRAY_WALL, texture=wall_tex)
        self.renderer.draw(box,
                           m.translate((w / 2 + t / 2, hh / 2, 0)) @ m.scale((t, hh, d)),
                           GRAY_WALL, texture=wall_tex)

    def _draw_car(self, car):
        """The Sedan: shell, spinning wheels, hinged doors, and its driver.

        Geometry is authored in the car's own frame with y=0 on the road,
        so the root is a plain translate @ rotate_y - no scale anywhere -
        and the shell can lean on its springs over the wheels without the
        wheels leaning with it.
        """
        # Same convention as _draw_human: world yaw uses
        # dir = (cos, 0, sin), the model's nose is its own +Z, and
        # rotate_y maps +Z to (sin d, 0, cos d). So d = 90 - yaw puts the
        # nose on the car's physics heading. rotate_y(-yaw), which this
        # used to do, put the car 90 degrees across its own velocity.
        root = (m.translate((car.pos[0], 0.0, car.pos[2]))
                @ m.rotate_y(90.0 - car.yaw))
        # lean and pitch pivot about the middle of the car, at axle height
        body = (root @ m.translate((0.0, 0.42, 0.0))
                @ m.rotate_x(car.body_pitch) @ m.rotate_z(car.body_roll)
                @ m.translate((0.0, -0.42, 0.0)))

        L = propmodels.SIZE_CAR[2]
        hw = propmodels.SIZE_CAR[1] * 0.5
        door_angle = 62.0 * car.door_open

        # Looking out through your OWN windscreen should not tint the world
        # blue: from the driver's seat the glass is a few centimetres from
        # the camera and covers the entire frame, so at 58% opacity it
        # turns the whole screen into a wash. Everybody else's car keeps
        # its glazing - that is how you see the Jerk through it.
        #
        # The test is "is the camera inside this car", not "am I driving
        # it". The two differ whenever the view comes from somewhere the
        # driver is not: a chase camera hung off the tail (where the glass
        # is in shot, correctly, from outside) and a fixed camera pointed at
        # the car from across the street, which used to be washed blue by
        # the windscreen of a car its owner was sitting in.
        own_car = self._camera_inside_car(car)

        def emit(group, matrix=m.identity()):
            # parts are (mesh, matrix, colour, texture) or the car's
            # five-field form with a per-part alpha on the end
            for part in group:
                mesh_key, local, colour, tex_key = part[:4]
                alpha = part[4] if len(part) > 4 else 1.0
                if own_car and float(alpha) < 0.999:
                    continue
                mesh = self.meshes.get(mesh_key, self.meshes["box"])
                tex = self.textures.get(tex_key) if tex_key else None
                if mesh_key == "quad" and float(alpha) < 0.999:
                    mesh = self.meshes.get("quad_glass", mesh)
                self.renderer.draw(mesh, matrix @ local, colour, texture=tex,
                                   alpha=alpha)

        # ---- shell ------------------------------------------------------
        emit(propmodels.build_car(), body)

        # ---- doors: one assembly each, swung out on its hinge -----------
        # The shell never contains the doors, so there is exactly one of
        # each: shut at door_open == 0, hanging over the road at 1.
        #
        # A locked door that somebody is hauling on shakes a few
        # centimetres rather than opening, which is how you can see from
        # outside that the handle is not doing anything.
        rattle = 0.0
        if car.rattle_t > 0.0:
            rattle = math.sin(self._shake_t * 47.0) * 0.045
        for side in (1, -1):
            hinge = body @ m.translate((side * hw,
                                        propmodels.CAR_DOOR_Y,
                                        propmodels.CAR_DOOR_Z))
            # the driver's side is the car's LEFT, which is side +1
            shake = rattle if (side == 1 and car.rattle_t > 0.0) else 0.0
            swung = hinge @ m.rotate_y(-side * door_angle)
            if abs(shake) > 1e-4:
                swung = swung @ m.translate((0.0, 0.0, shake))
            emit(propmodels.car_door(
                swung, side,
                broken=(car.window_broken and side == 1)))

        # ---- wheels: spin, and the front pair steers --------------------
        for sx, sz, front in ((1, propmodels.CAR_AXLE_Z, True),
                              (-1, propmodels.CAR_AXLE_Z, True),
                              (1, -propmodels.CAR_AXLE_Z, False),
                              (-1, -propmodels.CAR_AXLE_Z, False)):
            hub = body @ m.translate((sx * (hw - 0.075),
                                      propmodels.CAR_WHEEL_R, sz))
            wheel_root = hub
            if front:
                wheel_root = wheel_root @ m.rotate_y(-car.steer_angle)
            # The caliper is bolted to the hub, not the wheel: it turns with
            # the steering but must NOT spin with the tyre, so it gets the
            # hub matrix and is drawn before the spin is applied.
            for part in propmodels.car_caliper(hub, sx):
                mesh_key, local, colour, tex_key = part[:4]
                self.renderer.draw(self.meshes.get(mesh_key, self.meshes["box"]),
                                   local, colour,
                                   texture=self.textures.get(tex_key)
                                   if tex_key else None)
            wheel_root = wheel_root @ m.rotate_x(car.wheel_spin)
            emit(propmodels.car_wheel(wheel_root, sx))

        # ---- headlights: the beams on the road -------------------------
        # Drawn before the shell so they lie UNDER the car rather than
        # across it, and unlit so they stay bright when night is on.
        if getattr(car, "headlights", True):
            flick = 1.0
            if getattr(car, "just_hit", 0.0) > 0.0:
                flick = 0.65 + 0.35 * math.sin(self._shake_t * 61.0)
            night_now = bool(getattr(self.settings, "night", False))
            for side in (1, -1):
                for part in propmodels.car_headlight_beam(
                        root, side, flick, night=night_now):
                    mesh_key, local, colour, tex_key = part[:4]
                    alpha = part[4] if len(part) > 4 else 1.0
                    self.renderer.draw(
                        self.meshes.get(mesh_key, self.meshes["quad"]),
                        local, colour, unlit=True, alpha=alpha)

        # ---- brake lamps: they light up, they are not just red ----------
        if car.braking_light > 0.05:
            lamp = self.font_small  # (unused; kept for readability)
            for sx in (-1, 1):
                glow = body @ m.translate((sx * propmodels.SIZE_CAR[0] * 0.335,
                                           0.865,
                                           -propmodels.SIZE_CAR[2] * 0.494))
                self.renderer.draw(self.meshes.get("quad", self.meshes["box"]),
                                   glow @ m.scale((0.36, 0.15, 1.0)),
                                   (1.0, 0.16, 0.10), unlit=True,
                                   alpha=0.55 * car.braking_light)

        # ---- the airbag, if it has gone off ---------------------------
        if getattr(car, "airbag_t", 0.0) > 0.0 or \
                getattr(car, "airbag_deployed", False):
            k = max(0.0, min(1.0, getattr(car, "airbag_t", 0.0)))
            # the bag lives in the driver's eye-line, just behind the wheel
            bag_root = (body @ m.translate((0.34, 0.975, 0.335))
                        @ m.rotate_x(-18.0))
            for mesh_key, local, colour, tex_key in \
                    propmodels.car_airbag(bag_root, k):
                self.renderer.draw(self.meshes.get(mesh_key,
                                                   self.meshes["sphere"]),
                                   local, colour)

        # ---- whoever is in the seat ------------------------------------
        # Not the player: the camera IS the player, and the sandbox body
        # has no hands on the wheel. A Jerk driver is a normal NPC, drawn
        # by the ordinary pipeline, so its face and lip-sync still work.
        if car.jerk_driving:
            j = car.driver
            if getattr(j, "visible", True) and getattr(j, "alive", True):
                # seat_root is where a seated rig's hips go; the body is
                # already folded into sit_pose by Human._animate
                j.pos = np.array([car.seat_root[0], 0.0, car.seat_root[2]],
                                 np.float32)
                j.yaw = car.yaw % 360.0
                self._draw_human(j)

    def _draw_prop(self, p):
        """Draw a prop using its detailed multi-part model when it has one."""
        if p.kind in ("billboard_blank", "billboard_random") and hasattr(p, "billboard_texture"):
            parts = propmodels.build_billboard(tuple(float(v) for v in p.size), p.billboard_texture)
        else:
            parts = self._prop_parts(p.kind, p.size)
        if parts is None:
            mesh = self.meshes.get(p.mesh_name, self.meshes["box"])
            model = (m.translate(p.pos) @ m.rotate_y(p.yaw) @ m.scale(p.size))
            self.renderer.draw(mesh, model, p.colour)
            return

        # the detailed models are authored standing on y=0, so drop the
        # prop's centre-origin position down by half its height
        root = (m.translate((p.pos[0], p.pos[1] - p.size[1] / 2.0, p.pos[2]))
                @ m.rotate_y(p.yaw))
        for mesh_key, local, colour, tex_key in parts:
            mesh = self.meshes.get(mesh_key, self.meshes["box"])
            tex = self.textures.get(tex_key) if tex_key else None
            self.renderer.draw(mesh, root @ local, colour, texture=tex)

    def _prop_parts(self, kind, size):
        """Build and cache the part list for a prop kind.

        Parts come back as 4-tuples, or 5-tuples when the builder asked
        for translucency; the fifth number is folded into the mesh name
        here ("quad" -> "quad_glass") so every draw downstream keeps its
        simple (mesh, matrix, colour, texture) shape.
        """
        key = (kind, tuple(round(float(v), 4) for v in size))
        if key in self._prop_cache:
            return self._prop_cache[key]
        raw = propmodels.build(kind, tuple(float(v) for v in size))
        parts = []
        for part in raw:
            if len(part) == 5:
                mesh_key, local, colour, tex_key, alpha = part
                if float(alpha) < 0.999 and mesh_key == "quad":
                    mesh_key = "quad_glass"
                parts.append((mesh_key, local, colour, tex_key))
            else:
                parts.append(part)
        self._prop_cache[key] = parts
        return parts

    def _human_visible(self, hu, eye):
        """Conservative whole-NPC rejection outside the camera's view.

        This only skips characters safely behind the camera or beyond the
        configured far plane. It changes no visible geometry and avoids all
        rig, face and draw-call work for NPCs that cannot contribute pixels.
        """
        delta = hu.pos - eye
        dist2 = float(np.dot(delta, delta))
        far = float(getattr(self.settings, "far", 140.0)) + 3.0
        if dist2 > far * far:
            return False
        # Keep a generous two-metre margin so a limb can never pop at the
        # camera plane while its root is just behind the viewer.
        return float(np.dot(delta, self.player.forward)) > -2.0

    def _draw_human(self, hu):
        """Draw a fully articulated humanoid using the selected Legacy set."""
        age = getattr(hu, "age", Human.AGE_ADULT)
        rig_style = getattr(self.settings, "npc_rig", NPC_RIG_CURRENT)
        legacy_rig = rig_style == NPC_RIG_LEGACY_V1
        rig_bank = self.legacy_v1_rigs if legacy_rig else self.rigs
        self.rig = rig_bank.get(age, rig_bank[Human.AGE_ADULT])

        # Legacy v1 HumanoidRig was built around the original static face; it
        # cannot be paired with a later animated face. Enforce that here as
        # well as in the settings UI so direct settings edits stay valid.
        face_style = (FACE_LEGACY_V1 if legacy_rig else
                      getattr(self.settings, "face_style", FACE_CURRENT))
        self.active_face_style = face_style
        face_banks = {
            FACE_LEGACY_V2: self.legacy_face_rigs,
            FACE_LEGACY_V3: self.v3_face_rigs,
            FACE_CURRENT: self.face_rigs,
        }
        face_bank = face_banks.get(face_style, self.face_rigs)
        self.face_rig = face_bank.get(age, face_bank[Human.AGE_ADULT])

        # World yaw uses dir = (cos y, 0, sin y); the model's face points down
        # its own +Z. rotate_y maps +Z to (sin d, 0, cos d), so d = 90 - yaw
        # makes the model face the direction the NPC is actually looking.
        root = m.translate(hu.pos) @ m.rotate_y(90.0 - hu.yaw)

        # A knocked-out NPC is tipped onto its back. The pose alone cannot do
        # this - no joint rotates the whole body - so the root is rolled over
        # and dropped to floor level. The tip eases in over the first moment
        # of the fall rather than snapping flat.
        down = getattr(hu, "state", "") == getattr(hu, "STATE_DOWN", "down")

        # Someone being restrained is face DOWN on the floor, not standing
        # up being hugged. Tip them forward onto their front over the same
        # short window the officer takes to force them down.
        if getattr(hu, "state", "") == getattr(hu, "STATE_PINNED", "pinned"):
            k = m.clamp(getattr(hu, "pin_down", 0.0), 0.0, 1.0)
            k = k * k * (3.0 - 2.0 * k)
            # The rotation pivots about the FEET, so the body swings down
            # and forward; a big extra -Y drop on top of that buried it
            # under the floor. Only a small lift is needed to keep the torso
            # clear once it is horizontal.
            root = (root
                    @ m.translate((0.0, 0.11 * k, 0.10 * k))
                    @ m.rotate_x(74.0 * k))

        if down:
            fall = 1.0
            dt_left = getattr(hu, "down_timer", 0.0)
            # measured against the duration THIS knockdown actually rolled -
            # the range is random, so a fixed constant here made `elapsed`
            # negative and the body never tipped over at all.
            total = getattr(hu, "down_total", 0.0) or dt_left
            elapsed = max(0.0, total - dt_left)
            if elapsed < 0.45:
                fall = elapsed / 0.45
                fall = fall * fall * (3.0 - 2.0 * fall)
            root = (root
                    @ m.translate((0.0, 0.10 * fall, 0.0))
                    @ m.rotate_x(-86.0 * fall)
                    @ m.translate((0.0, -0.02 * fall, 0.0)))

        parts = self.rig.build(root, hu.pose, detail=self.human_detail)

        # Clothing is a RECOLOUR of the body parts, not a shell drawn over
        # them. Two coplanar surfaces z-fight into diagonal hatching at any
        # distance on a software rasteriser, and widening the shell does not
        # help because it is the flat end caps that fight. Tinting the part
        # itself cannot fight anything - there is only ever one surface.
        palette = self._uniform_palette(hu)
        regions = getattr(self.rig, "regions", None)

        for i, (mesh_key, mat, tone) in enumerate(parts):
            mesh = self.meshes.get(mesh_key, self.meshes["sphere"])
            base = SKIN
            if palette is not None and regions is not None and i < len(regions):
                base = palette.get(regions[i], SKIN)
            col = base if tone == 1.0 else tuple(c * tone for c in base)
            self.renderer.draw(mesh, mat, col)

        if getattr(hu, "is_police", False):
            self._draw_uniform(hu)
        if getattr(hu, "has_gun", False):
            self._draw_gun(hu)
        if getattr(hu, "wears_cone", False):
            self._draw_cone_hat(hu)
        if getattr(hu, "is_shopkeeper", False):
            self._draw_shopkeeper_kit(hu)
        if getattr(hu, "is_drunko", False):
            self._draw_drunko_kit(hu)

        self._draw_face(hu)

    # ---------------------------------------------------------- uniform
    # Police kit, hung off the skeleton's published joint matrices so it
    # tracks the animation for free - the cap turns with the head, the vest
    # bends with the chest. Nothing here touches the rig itself.
    # A police blue that stays clearly BLUE against the grey room and the
    # near-black trousers - a darker navy read as "black shirt" under the
    # room's soft lighting, which defeated the point.
    UNI_SHIRT = (0.20, 0.33, 0.60)
    UNI_SHIRT_DK = (0.16, 0.26, 0.48)     # sleeves, a shade down for depth
    UNI_NAVY = (0.15, 0.18, 0.30)
    UNI_BLACK = (0.055, 0.06, 0.075)      # trousers and boots
    UNI_DARK = (0.09, 0.10, 0.16)
    UNI_VEST = (0.13, 0.15, 0.21)
    UNI_TRIM = (0.72, 0.76, 0.86)
    UNI_BADGE = (0.90, 0.76, 0.24)
    GUN_BODY = (0.10, 0.11, 0.13)
    GUN_FLASH = (1.0, 0.86, 0.42)

    # How far the clothing sits proud of the limb underneath. Depth
    # precision falls off with distance, so a shell that clears the body by
    # a hair up close is coplanar with it at 12 m - which is what striped
    # the uniform black-and-white when an officer walked away from camera.
    # These margins are absolute metres, not ratios, so a thin limb gets the
    # same real clearance as a thick one.
    UNI_GAP = 0.022
    # ...and the garment is pulled IN along the limb's own axis by this
    # much at each end. Widening alone was not enough: the end caps still
    # sat within a hair of the limb's caps and it was those coplanar caps
    # that hatched, not the sides.
    UNI_SHORTEN = 0.055

    def _uniform_palette(self, hu):
        """Per-region colours for a clothed NPC, or None if unclothed."""
        if getattr(hu, "is_shopkeeper", False):
            from . import shopkeeper as sk
            return sk.palette()
        if getattr(hu, "is_player_avatar", False):
            # Fingerless gloves: only the palm/back-of-hand block is black;
            # every finger segment stays exposed skin, with no finger pouch.
            return {"hand": (0.035, 0.038, 0.045)}
        if not getattr(hu, "is_police", False):
            return None
        return {
            "chest": self.UNI_SHIRT,
            "midriff": self.UNI_SHIRT,
            "upperarm": self.UNI_SHIRT,
            "pelvis": self.UNI_BLACK,
            "thigh": self.UNI_BLACK,
            "shin": self.UNI_BLACK,
            "foot": self.UNI_BLACK,
        }

    def _draw_uniform(self, hu):
        box = self.meshes["box"]
        gap = self.UNI_GAP
        j = getattr(self.rig, "joints", {})
        chest = j.get("chest")
        head = j.get("head")
        pelvis = j.get("pelvis")
        s = self.rig.scale
        draw = self.renderer.draw

        if chest is not None:
            # The shirt itself is a recolour of the chest and midriff slabs
            # (see _uniform_palette); only the vest and its hardware are
            # real geometry, and those stand well proud of the body.
            # Ballistic vest: narrower and shorter than the shirt so blue
            # shows at the shoulders and waist - at full width it swallowed
            # the shirt and the officer just looked like a dark torso.
            # the vest is a second layer OVER the shirt, so it needs twice
            # the clearance or the two shells fight each other at range
            draw(box, chest @ m.translate((0.0, 0.52 * 0.60, 0.0))
                 @ m.scale((0.455, 0.52 * 0.58, 0.28 + gap * 2.6)),
                 self.UNI_VEST)
            # side straps, so the vest reads as worn OVER the shirt
            for sx in (-0.238, 0.238):
                draw(box, chest @ m.translate((sx, 0.52 * 0.60, 0.0))
                     @ m.scale((0.035, 0.52 * 0.34, 0.28 + gap * 2.2)),
                     self.UNI_DARK)
            # shoulder straps
            for sx in (-0.20, 0.20):
                draw(box, chest @ m.translate((sx, 0.52 * 0.90, 0.0))
                     @ m.scale((0.10, 0.045, 0.28 + gap * 3.0)),
                     self.UNI_DARK)
            # badge on the wearer's left breast, on the vest face
            draw(box, chest @ m.translate((0.13, 0.52 * 0.72,
                                          0.155 + gap * 1.6))
                 @ m.scale((0.070, 0.070, 0.02)), self.UNI_BADGE)
            # collar
            draw(box, chest @ m.translate((0.0, 0.52 * 0.99, 0.0))
                 @ m.scale((0.30, 0.05, 0.30)), self.UNI_DARK)

        # Sleeves, trousers and boots are handled by the recolour above;
        # only genuinely proud items are drawn as geometry from here.

        if pelvis is not None:
            # duty belt
            draw(box, pelvis @ m.translate((0.0, 0.02, 0.0))
                 @ m.scale((0.46 + gap * 2.2, 0.085, 0.26 + gap * 2.2)),
                 self.UNI_DARK)
            draw(box, pelvis @ m.translate((0.0, 0.02, 0.146))
                 @ m.scale((0.10, 0.075, 0.02)), self.UNI_TRIM)
            # holster on the right hip - empty once the gun is out
            if not getattr(hu, "has_gun", False):
                draw(box, pelvis @ m.translate((-0.25, -0.07, 0.02))
                     @ m.scale((0.075, 0.16, 0.10)), self.UNI_DARK)

        if head is not None:
            # peaked cap: crown, brim, band
            draw(box, head @ m.translate((0.0, 0.155, 0.0))
                 @ m.scale((0.272, 0.075, 0.272)), self.UNI_NAVY)
            draw(box, head @ m.translate((0.0, 0.122, 0.0))
                 @ m.scale((0.278, 0.030, 0.278)), self.UNI_DARK)
            draw(box, head @ m.translate((0.0, 0.118, 0.145))
                 @ m.scale((0.250, 0.022, 0.115)), self.UNI_DARK)
            draw(box, head @ m.translate((0.0, 0.163, 0.129))
                 @ m.scale((0.070, 0.045, 0.016)), self.UNI_BADGE)

    def _draw_gun(self, hu):
        """A sidearm in the right hand, plus the muzzle flash when it fires."""
        box = self.meshes["box"]
        j = getattr(self.rig, "joints", {})
        hand = j.get("hand_r")
        if hand is None:
            return
        draw = self.renderer.draw
        # The hand's local -Y runs down the arm and +Z out of the palm, so
        # the slide lies along Z and the grip hangs under it.
        grip = hand @ m.translate((0.0, -0.06, 0.05))
        draw(box, grip @ m.scale((0.05, 0.14, 0.06)), self.GUN_BODY)
        draw(box, grip @ m.translate((0.0, 0.085, 0.075))
             @ m.scale((0.055, 0.062, 0.235)), self.GUN_BODY)
        draw(box, grip @ m.translate((0.0, 0.055, 0.045))
             @ m.scale((0.04, 0.05, 0.06)), self.UNI_DARK)
        if getattr(hu, "muzzle_flash", 0.0) > 0.0:
            draw(box, grip @ m.translate((0.0, 0.085, 0.235))
                 @ m.scale((0.10, 0.10, 0.10)), self.GUN_FLASH, unlit=True)

    def _draw_static_face(self, head):
        """Draw Legacy v1's original, non-animated normalperson.png face."""
        tex = self.textures.get("legacy_face_v1")
        if tex is None:
            return
        head_w, head_h, head_d = getattr(
            self.rig, "head_size", (0.26, 0.29, 0.26))
        face = (head
                @ m.translate((0.0, head_h * 0.025, head_d * 0.5 + 0.007))
                @ m.scale((head_w * 0.96, head_h * 0.96, 1.0)))
        self.renderer.draw(self.meshes["quad"], face, (1.0, 1.0, 1.0),
                           texture=tex, unlit=True)

    def _draw_face(self, hu):
        """Draw the selected static or animated face on the current rig."""
        head = self.rig.head_matrix
        if getattr(self, "active_face_style", FACE_CURRENT) == FACE_LEGACY_V1:
            self._draw_static_face(head)
            return
        strokes = None

        # A Weirdo can ask for each eye to be aimed separately. FacePose has
        # ONE gaze_x driving both pupils, which cannot express a divergent
        # stare, so the rig's per-eye builder is called directly rather than
        # widening FacePose for a single character. Everyone else takes the
        # normal path untouched.
        ov = hu.face_overrides() if hasattr(hu, "face_overrides") else None
        if ov:
            strokes = self._face_strokes_per_eye(head, hu.face, ov)

        # In Legacy v2, preserve the Shopkeeper's bespoke earlier expression.
        # The other styles use the selected face generation like the rest of
        # the cast while keeping his hat, clothes, and personality.
        if (strokes is None and getattr(hu, "is_shopkeeper", False)
                and getattr(self, "active_face_style", FACE_CURRENT)
                == FACE_LEGACY_V2):
            strokes = self._shopkeeper_face_rig().build(
                head, hu.face, self.human_detail)

        if strokes is None:
            strokes = self.face_rig.build(head, hu.face, self.human_detail)

        for mesh_key, mat, col in strokes:
            self.renderer.draw(self.meshes[mesh_key], mat, col, unlit=True)

    def _face_strokes_per_eye(self, head, fp, ov):
        """face_rig.build(), but with per-eye gaze and pupil overrides."""
        from .face import INK
        rig = self.face_rig
        out = []

        def add(local, colour=INK):
            if local is not None:
                out.append(("box", head @ local, colour))

        def variant(gx, gy, ps):
            v = FacePose()
            for slot in fp.__slots__:
                setattr(v, slot, getattr(fp, slot))
            if gx is not None:
                v.gaze_x = gx
            if gy is not None:
                v.gaze_y = gy
            if ps is not None:
                v.pupil_scale = ps
            return v

        rig._brows(add, fp)
        rig._eye(add, rig.EYE_L, rig.PUPIL_L, fp.blink_l, fp.brow_raise_l,
                 variant(ov.get("gaze_l"), ov.get("gaze_y_l"),
                         ov.get("pupil_l")), +1.0)
        rig._eye(add, rig.EYE_R, rig.PUPIL_R, fp.blink_r, fp.brow_raise_r,
                 variant(ov.get("gaze_r"), ov.get("gaze_y_r"),
                         ov.get("pupil_r")), -1.0)
        rig._mouth(add, fp, self.human_detail, out, head)
        return out

    def _shopkeeper_face_rig(self):
        """Lazily built, one per adult head size - it never changes."""
        rig = getattr(self, "_sk_face_rig", None)
        if rig is None:
            from .shopkeeper import ShopkeeperFaceRig
            adult = self.rigs[Human.AGE_ADULT]
            rig = ShopkeeperFaceRig(*adult.head_size)
            self._sk_face_rig = rig
        return rig

    def _draw_shopkeeper_kit(self, hu):
        """Top hat, bow tie and shirt front for the cashier."""
        from . import shopkeeper as sk
        rig = self.rig
        hat = sk.hat_matrix(rig.head_matrix, rig.HEAD_S)
        for mesh_key, local, colour in sk.build_hat(rig.HEAD_S):
            self.renderer.draw(self.meshes.get(mesh_key, self.meshes["box"]),
                               hat @ local, colour)
        for mesh_key, mat, colour in sk.build_torso_kit(rig):
            self.renderer.draw(self.meshes.get(mesh_key, self.meshes["box"]),
                               mat, colour)

    def _draw_drunko_kit(self, hu):
        """Draw the can carried by the Drunko."""
        box = self.meshes["box"]
        hand = getattr(self.rig, "joints", {}).get("hand_r")
        if hand is not None:
            self.renderer.draw(box,
                               hand @ m.translate((0.0, -0.08, 0.04))
                               @ m.scale((0.06, 0.12, 0.06)),
                               (0.76, 0.46, 0.12))

    def _draw_cone_hat(self, hu):
        """The traffic cone a Weirdo wears as a dunce cap.

        Entities own no geometry, so the hat lives here. It is the same
        lofted cone as the spawnable prop, base slab and all - the slab
        reads as the brim.
        """
        from . import weirdo as weirdomod
        rig = self.rig
        mat = weirdomod.cone_hat_matrix(rig.head_matrix, rig.HEAD_S,
                                        getattr(hu, "weirdo_seed", 0))
        for mesh_key, local, colour, tex_key in propmodels.build_cone(
                (1.0, 1.0, 1.0)):
            tex = self.textures.get(tex_key) if tex_key else None
            self.renderer.draw(self.meshes.get(mesh_key, self.meshes["box"]),
                               mat @ local, colour, texture=tex)


    # -------------------------------------------------------------- HUD
    def draw_hud(self, surface):
        """2D overlay drawn after the 3D pass."""
        w, h = self.size
        cx, cy = w // 2, h // 2

        # ---- vitals: health and stamina ---------------------------------
        self._draw_vitals(surface)

        # ---- status pips: which game rules are currently bent -----------
        self._draw_status_pips(surface)

        # taking a hit washes the frame; an absorbed hit flashes gold
        flash = getattr(self.player, "hurt_flash", 0.0)
        if flash > 0.01:
            wash = pygame.Surface((w, h), pygame.SRCALPHA)
            wash.fill((198, 24, 20, int(flash * 70)))
            surface.blit(wash, (0, 0))
            frame = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.rect(frame, (210, 30, 24, int(flash * 170)),
                             frame.get_rect(), width=14)
            surface.blit(frame, (0, 0))
        blocked = getattr(self.player, "hit_blocked", 0.0)
        if blocked > 0.01:
            frame = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.rect(frame, (255, 214, 92, int(blocked * 150)),
                             frame.get_rect(), width=10)
            surface.blit(frame, (0, 0))

        # knocked out: the view is already down at floor level
        if getattr(self.player, "downed", False):
            veil = pygame.Surface((w, h), pygame.SRCALPHA)
            veil.fill((8, 6, 8, 150))
            surface.blit(veil, (0, 0))
            tag = self.font_small.render("KNOCKED OUT", True, (232, 84, 64))
            sub = self.font_tiny.render("Getting back up...", True,
                                        (188, 194, 206))
            surface.blit(tag, tag.get_rect(center=(cx, cy - 26)))
            surface.blit(sub, sub.get_rect(center=(cx, cy + 6)))

        # ---- the car: prompts, dashboard, and what it is doing ----------
        self._draw_car_hud(surface, w, h)

        # crosshair
        kind, obj, _ = self._ray_hit()
        col = (255, 236, 140) if kind else (235, 238, 245)
        pygame.draw.circle(surface, (*col, 210), (cx, cy), 3, 1)
        pygame.draw.line(surface, (*col, 150), (cx - 9, cy), (cx - 4, cy))
        pygame.draw.line(surface, (*col, 150), (cx + 4, cy), (cx + 9, cy))
        pygame.draw.line(surface, (*col, 150), (cx, cy - 9), (cx, cy - 4))
        pygame.draw.line(surface, (*col, 150), (cx, cy + 4), (cx, cy + 9))

        # selected item; the Human tile carries its chosen age variant.
        key, label, cat = ITEMS[self.selected]
        if key == "human":
            choice = getattr(self.spawn_menu, "human_age_choice", "random")
            age_label = ("Random age" if choice == "random" else
                         choice.title())
            label = f"Human · {age_label}"
        chip = self.font_small.render(f"{self.selected + 1}. {label}", True,
                                      (240, 243, 248))
        pad = 10
        box = pygame.Rect(16, h - chip.get_height() - pad * 2 - 16,
                          chip.get_width() + pad * 2, chip.get_height() + pad * 2)
        panel = pygame.Surface(box.size, pygame.SRCALPHA)
        panel.fill((14, 16, 20, 170))
        surface.blit(panel, box.topleft)
        surface.blit(chip, (box.x + pad, box.y + pad))

        # The controls used to be printed along here every single frame. They
        # live in the Controls sheet now (F1, or the pause menu), so all that
        # is left is a one-line reminder of where to find them.
        hint = self.font_tiny.render(
            "F1  -  controls      TAB  -  spawn menu      ESC  -  pause",
            True, (150, 158, 174))
        surface.blit(hint, (16, box.y - hint.get_height() - 6))

        # looking-at label
        if self.driver_car is not None:
            pass
        elif kind == "human":
            tag = self.font_small.render("Human  -  right click to talk", True,
                                         (255, 240, 170))
            surface.blit(tag, tag.get_rect(center=(cx, cy + 96)))
        elif kind == "car":
            car_hit = obj
            if car_hit.free_for_player and car_hit.door_locked:
                line, col = "Sedan  -  locked, L to unlock", (232, 180, 96)
            elif car_hit.free_for_player:
                line, col = "Sedan  -  right click or E to drive", (150, 220, 240)
            elif car_hit.jerk_driving:
                line, col = "Sedan  -  a Jerk is driving", (236, 120, 96)
            else:
                line, col = "Sedan  -  occupied", (200, 206, 218)
            if car_hit.window_broken:
                line += "   (window out)"
            tag = self.font_small.render(line, True, col)
            surface.blit(tag, tag.get_rect(center=(cx, cy + 96)))
        elif kind == "prop":
            tag = self.font_tiny.render(f"{obj.kind}  -  right click to nudge",
                                        True, (226, 230, 238))
            surface.blit(tag, tag.get_rect(center=(cx, cy + 96)))

        # notifications
        if self.hud_message:
            msg = self.font_small.render(self.hud_message, True, (238, 242, 250))
            r = msg.get_rect(center=(cx, 46))
            bg = pygame.Surface((r.width + 24, r.height + 14), pygame.SRCALPHA)
            bg.fill((14, 16, 20, 165))
            surface.blit(bg, (r.x - 12, r.y - 7))
            surface.blit(msg, r)

        # NPC dialogue
        if self.dialogue:
            name = self.font_small.render(self.dialogue_name, True, (255, 226, 132))
            line = self.font_small.render(self.dialogue, True, (240, 244, 250))
            bw = max(name.get_width(), line.get_width()) + 32
            bh = name.get_height() + line.get_height() + 26
            bx, by = cx - bw // 2, h - bh - 96
            bg = pygame.Surface((bw, bh), pygame.SRCALPHA)
            bg.fill((12, 14, 18, 196))
            pygame.draw.rect(bg, (120, 126, 140, 190), bg.get_rect(), 1,
                             border_radius=8)
            surface.blit(bg, (bx, by))
            surface.blit(name, (bx + 16, by + 9))
            surface.blit(line, (bx + 16, by + 11 + name.get_height()))

        if self.show_menu:
            self._draw_spawn_menu(surface)
        self.console.draw(surface, self.size)

    # ------------------------------------------------------------- car HUD
    def _draw_car_hud(self, surface, w, h):
        """Everything the HUD owes the car.

        On foot: a prompt when a car is in reach, and a warning line when
        one is coming at you. Driving: a speedometer, the gear, a door-lock
        lamp and the controls. All of it is drawn last-ish so it reads over
        whatever the crosshair tags are saying.
        """
        car = self.driver_car
        if car is None:
            near = self.car_near_player(reach=3.6)
            if near is not None and near.free_for_player:
                if near.door_locked:
                    text = "Locked  -  L to unlock and get in"
                else:
                    text = "E / right-click  -  get in   |   L  -  lock"
                tag = self.font_small.render(text, True, (255, 236, 150))
                bg = pygame.Surface((tag.get_width() + 26,
                                     tag.get_height() + 14), pygame.SRCALPHA)
                bg.fill((12, 14, 18, 180))
                bx = w // 2 - bg.get_width() // 2
                by = h - 190
                surface.blit(bg, (bx, by))
                surface.blit(tag, (bx + 13, by + 7))
            elif near is not None and near.jerk_driving:
                tag = self.font_small.render(
                    "A Jerk is driving this car", True, (236, 120, 96))
                surface.blit(tag, tag.get_rect(center=(w // 2, h - 178)))
            return

        # ---- while driving ------------------------------------------
        speed = abs(car.speed)
        kmh = speed * 3.6
        # Sits above the item chip and the hint bar, both of which are
        # anchored to the bottom-left; at h-130 the speedo printed straight
        # through them.
        panel = pygame.Surface((286, 118), pygame.SRCALPHA)
        panel.fill((10, 12, 16, 232))
        pygame.draw.rect(panel, (96, 132, 190, 170), panel.get_rect(),
                         width=1, border_radius=10)
        right = w - 24 - 286
        top = h - 216
        surface.blit(panel, (right, top))
        # The sandbox only receives font_small and font_tiny. The speedo
        # wants one bigger than both, so scale font_small up rather than
        # reintroducing a font the caller never passes in (`font_title`
        # belongs to the app's menus, not to the world).
        px, py = right + 12, top + 6
        big_text = self.font_small.render(f"{kmh:3.0f}", True,
                                         (240, 246, 255))
        big = pygame.transform.scale_by(big_text, 2.4)
        surface.blit(big, (px, py))
        unit = self.font_tiny.render("km/h", True, (176, 184, 198))
        surface.blit(unit, (px + big.get_width() + 6, py + 28))
        # ---- gear indicator ------------------------------------------
        gear_num = int(getattr(car, "gear", 0))
        if gear_num < 0:
            gear, gcol = "R", (236, 120, 96)
        elif gear_num == 0:
            gear, gcol = "N", (200, 206, 218)
        else:
            gear, gcol = str(gear_num), (255, 236, 150)
        surface.blit(self.font_small.render(gear, True, gcol),
                     (px, py + 44))

        # ---- rev counter ---------------------------------------------
        # A tachometer reads the gearbox, and the gearbox now exists, so it
        # earns its space: the bar fills as the engine pulls and flashes
        # when it hits the limiter, which is your cue to shift... or, since
        # this car shifts itself, a cue that you are out of acceleration.
        rpm = float(getattr(car, "rpm", 0.0))
        Redline = float(getattr(car, "REDLINE", 6800.0))
        frac = max(0.0, min(1.0, rpm / max(1.0, Redline)))
        bar_x, bar_y, bar_w, bar_h = px + 22, py + 48, 96, 9
        pygame.draw.rect(surface, (30, 34, 44), (bar_x, bar_y, bar_w, bar_h),
                         border_radius=3)
        live = int(bar_w * frac)
        if live > 0:
            if frac > 0.88:
                rcol = (250, 90, 70) if int(self._shake_t * 12) % 2 else \
                    (255, 150, 90)
            elif frac > 0.66:
                rcol = (255, 200, 90)
            else:
                rcol = (130, 200, 160)
            pygame.draw.rect(surface, rcol, (bar_x, bar_y, live, bar_h),
                             border_radius=3)
        # shift tick marks at each gear's upshift point
        for mark in (0.30, 0.55, 0.78, 0.92):
            mx = bar_x + int(bar_w * mark)
            pygame.draw.line(surface, (70, 76, 92), (mx, bar_y),
                             (mx, bar_y + bar_h), 1)
        surface.blit(self.font_tiny.render(f"{rpm / 1000.0:4.1f}k",
                                           True, (150, 158, 176)),
                     (bar_x + bar_w + 6, bar_y - 3))

        # ---- lock state ---------------------------------------------
        lock = "LOCKED" if car.door_locked else "UNLOCKED"
        lcol = (150, 210, 160) if car.door_locked else (232, 180, 96)
        surface.blit(self.font_tiny.render(lock, True, lcol),
                     (px, py + 62))

        # ---- the window: gone is a state worth knowing about ----------
        if car.window_broken:
            wtag = self.font_tiny.render("WINDOW OUT", True, (228, 138, 112))
            surface.blit(wtag, (px + 58, py + 62))
            # ...and a line UNDER the speedo, because it changes the plan:
            # a broken window means the lock is no longer a defence
            note = self.font_tiny.render(
                "Your window is out - the lock will not stop another Jerk",
                True, (228, 138, 112))
            nb = pygame.Surface((note.get_width() + 20,
                                 note.get_height() + 12), pygame.SRCALPHA)
            nb.fill((28, 10, 8, 220))
            pygame.draw.rect(nb, (150, 70, 56, 190), nb.get_rect(),
                             width=1, border_radius=7)
            # ABOVE the speedo panel. Below it, the note runs into the
            # bottom-left hint bar on a 1280-wide screen, and a warning
            # that is printed over another line of text is not a warning.
            nb_rect = nb.get_rect(bottomright=(right + 286, top - 8))
            surface.blit(nb, nb_rect)
            surface.blit(note, (nb_rect.x + 10, nb_rect.y + 6))

        # ---- a Jerk at the handle, and what he is about to do ---------
        stage = getattr(car, "stage", None)
        if stage in ("rattle", "smash"):
            warn = ("He is trying the handle..." if stage == "rattle"
                    else "He is through the window!")
            wcol = (255, 214, 92) if stage == "rattle" else (236, 108, 84)
            wt = self.font_small.render(warn, True, wcol)
            wb = pygame.Surface((wt.get_width() + 26, wt.get_height() + 14),
                                pygame.SRCALPHA)
            wb.fill((18, 10, 10, 210))
            pygame.draw.rect(wb, (*wcol, 150), wb.get_rect(), width=1,
                             border_radius=8)
            surface.blit(wb, wb.get_rect(center=(w // 2, h - 300)))
            surface.blit(wt, wt.get_rect(center=(w // 2, h - 300)))

        # No key list here any more: the speedo cluster already carries the
        # gear, the lock and the window, and the keys are in the Controls
        # sheet. A dashboard should look like a dashboard.

        if car.honk_t > 0.0:
            hn = self.font_small.render("HONK", True, (255, 214, 92))
            surface.blit(hn, hn.get_rect(center=(w // 2, h - 250)))

    # ----------------------------------------------------------- vitals
    def _draw_vitals(self, surface):
        """Health and stamina bars, top-left."""
        x, y = 24, 24
        w_bar, h_hp, h_sta = 264, 22, 14

        def bar(by, bh, frac, fill, label, value):
            frac = max(0.0, min(1.0, frac))
            bg = pygame.Surface((w_bar, bh), pygame.SRCALPHA)
            bg.fill((12, 14, 18, 190))
            pygame.draw.rect(bg, (70, 76, 90, 210), bg.get_rect(),
                             width=1, border_radius=6)
            surface.blit(bg, (x, by))
            if frac > 0.0:
                fw = max(2, int((w_bar - 4) * frac))
                f = pygame.Surface((fw, bh - 4), pygame.SRCALPHA)
                f.fill((*fill, 232))
                surface.blit(f, (x + 2, by + 2))
            lab = self.font_tiny.render(label, True, (226, 230, 238))
            surface.blit(lab, (x + 8, by + max(0, (bh - lab.get_height()) // 2)))
            val = self.font_tiny.render(value, True, (238, 242, 250))
            surface.blit(val, (x + w_bar - val.get_width() - 8,
                               by + max(0, (bh - val.get_height()) // 2)))

        p = self.player
        hp = max(0.0, float(getattr(p, "health", 100.0)))
        sta = max(0.0, float(getattr(p, "stamina", 100.0)))
        low = hp <= 30.0
        hp_col = (214, 58, 48) if low else (206, 74, 58)
        bar(y, h_hp, hp / 100.0, hp_col, "HP", f"{int(round(hp))}")
        bar(y + h_hp + 8, h_sta, sta / 100.0, (222, 178, 66), "STAMINA",
            f"{int(round(sta))}")

    def _draw_status_pips(self, surface):
        """Small chips for the game rules that are currently in force."""
        chips = []
        if getattr(self.settings, "invincibility", False):
            chips.append(("INVINCIBLE", (255, 214, 92)))
        if getattr(self.settings, "infinite_stamina", False):
            chips.append(("INF STAMINA", (255, 214, 92)))
        if getattr(self.settings, "violence", False):
            chips.append(("VIOLENCE", (150, 158, 176)))
        if getattr(self.settings, "ignored_by_npcs", False):
            chips.append(("IGNORED", (150, 158, 176)))
        if not chips:
            return
        x = self.size[0] - 24
        for text, col in reversed(chips):
            lab = self.font_tiny.render(text, True, col)
            bw = lab.get_width() + 18
            bh = lab.get_height() + 10
            x -= bw
            box = pygame.Surface((bw, bh), pygame.SRCALPHA)
            box.fill((12, 14, 18, 175))
            pygame.draw.rect(box, (*col, 120), box.get_rect(), width=1,
                             border_radius=6)
            surface.blit(box, (x, 24))
            surface.blit(lab, (x + 9, 24 + 5))
            x -= 8

    def _draw_spawn_menu(self, surface):
        """Draw the icon browser and its pointer.

        All the layout lives in spawnmenu.py; this just hands over the HUD
        surface and the current selection. The pointer is drawn by hand
        because the hardware cursor stays hidden over the GL window.
        """
        self.spawn_menu.draw(surface, self.size, self.selected)
        self.spawn_menu.draw_cursor(surface)
