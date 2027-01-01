"""The 3D main menu - the Gray Room, with signs to break.

The menu is set inside the Gray Walled Room, the sandbox's own map. A big
hanging sign carrying the game's logo DROPS INTO PLACE on its chains when
the menu is shown - it falls, jerks taut and swings, but it stays hanging.
A small plate reading "BREAK THE SIGN" hangs beneath it.

The pointer is a crossbar. Clicking a sign throws a barrel at it FROM the
click point: the barrel tumbles in, smashes the sign in half and bounces
away. The two halves keep hanging from their chains and splay apart from
their remaining bolts, revealing the three menu signs hidden behind -
"Story", "Sandbox" and "Graphics", the button labels, painted in the
buttons' own colours.

Every sign works the same way: click it and a barrel breaks it in half.
Breaking a menu sign also fires its action (Story is disabled and only
breaks). Broken signs stay clickable - more barrels, more swinging - so
the menu can never dead-end.

All of it is real geometry in the renderer's world space: the room, the
signs, the chains, the barrels and the splinters.
"""

import math
import random

import numpy as np
import pygame

from . import config
from .ui import load_font, render_tracked
from .world import mathutil as m

# ------------------------------------------------------------------ room
# Exactly the Gray Walled Room the sandbox builds (entities.Room defaults,
# sandbox.GRAY_* palette).
ROOM_W, ROOM_H, ROOM_D = 46.0, 9.0, 46.0
ROOM_T = 1.0
GRAY_WALL = (0.52, 0.53, 0.57)
GRAY_FLOOR = (0.36, 0.37, 0.40)
GRAY_CEIL = (0.60, 0.61, 0.64)

# ----------------------------------------------------------------- layout
# The camera stands where a player would, looking slightly up at the sign.
EYE = (0.0, 2.75, 7.6)
LOOK = (0.0, 3.9, -0.8)

# The logo sign hangs from the ceiling at the front of the stage.
SIGN_W, SIGN_H, SIGN_T = 8.4, 3.65, 0.10
SIGN_X, SIGN_Y, SIGN_Z = 0.0, 4.15, 0.0

# The menu signs hide behind it and are revealed when it breaks. Placed
# tight and high so the broken halves, dangling from their outer bolts,
# frame them instead of covering them.
MENU_W, MENU_H = 2.3, 1.5
MENU_Y, MENU_Z = 4.6, -2.2
MENU_X = (-2.5, 0.0, 2.5)

# The "BREAK THE SIGN" plate hangs below the logo sign on short ropes.
PLATE_W, PLATE_H, PLATE_T = 3.6, 0.95, 0.06
PLATE_Y = 1.375
ROPE_DROP = 0.5

CHAIN_R = 0.030
ROPE_R = 0.018
METAL = (0.20, 0.21, 0.24)
ROPE_COL = (0.42, 0.33, 0.22)

GRAVITY = 9.8
DROP_H = 2.75              # how far the hero sign falls on its chains
DROP_H_MENU = 2.3

BARREL_SIZE = (0.8, 1.1, 0.8)
FLY_TIME = 0.26            # seconds from click to impact

# How far past plumb the broken halves lean open, in degrees. Pure physics
# would hang them at atan2(w/4, h/2); a touch more opens the reveal.
CANT_EXTRA_DEG = 17.0

# --------------------------------------------------------------- game feel
# Impact camera thump, white flash at the smash, hover lean, drifting dust.
SHAKE_DECAY = 1.9            # shake amplitude lost per second
FLASH_DECAY = 3.6
HOVER_LEAN = 0.20            # metres a hovered sign leans toward the camera
MOTES = 18                   # dust motes drifting through the stage light


# ------------------------------------------------------- mesh builders
def make_half_box(x_from, x_to, h, d, u_from, u_to):
    """One vertical half of a sign board.

    The box spans x in [x_from, x_to], y in [-h, 0] and z in [-d/2, d/2],
    so the top-outer corner of the half sits at the origin - which is where
    its chain bolt is. U runs u_from -> u_to across x, so each half shows
    its own half of the sign texture and the picture joins seamlessly at
    the split when the halves hang together.
    """
    y0, y1 = -h, 0.0
    z0, z1 = -d / 2.0, d / 2.0
    span = (x_to - x_from) or 1.0

    def u(x):
        return u_from + (u_to - u_from) * (x - x_from) / span

    verts, idx = [], []

    def face(corners, n, uvs):
        base = len(verts)
        for c, uv in zip(corners, uvs):
            verts.append([*c, *n, *uv])
        idx.extend([base, base + 1, base + 2, base, base + 2, base + 3])

    # front (+Z): texture right way up, left edge of the half at u_from
    face([(x_from, y0, z1), (x_to, y0, z1), (x_to, y1, z1), (x_from, y1, z1)],
         (0, 0, 1),
         [(u(x_from), 1), (u(x_to), 1), (u(x_to), 0), (u(x_from), 0)])
    # back (-Z): U mirrored so the wordmark still reads from behind
    face([(x_to, y0, z0), (x_from, y0, z0), (x_from, y1, z0), (x_to, y1, z0)],
         (0, 0, -1),
         [(u(x_to), 1), (u(x_from), 1), (u(x_from), 0), (u(x_to), 0)])
    # +X side
    face([(x_to, y0, z1), (x_to, y0, z0), (x_to, y1, z0), (x_to, y1, z1)],
         (1, 0, 0),
         [(u_from, 1), (u_to, 1), (u_to, 0), (u_from, 0)])
    # -X side (the sawn split edge on a left half)
    face([(x_from, y0, z0), (x_from, y0, z1), (x_from, y1, z1),
          (x_from, y1, z0)],
         (-1, 0, 0),
         [(u_to, 1), (u_from, 1), (u_from, 0), (u_to, 0)])
    # top (y=0), where the bolt goes
    face([(x_from, y1, z1), (x_to, y1, z1), (x_to, y1, z0), (x_from, y1, z0)],
         (0, 1, 0),
         [(u_from, 0), (u_to, 0), (u_to, 1), (u_from, 1)])
    # bottom
    face([(x_from, y0, z0), (x_to, y0, z0), (x_to, y0, z1), (x_from, y0, z1)],
         (0, -1, 0),
         [(u_from, 0), (u_to, 0), (u_to, 1), (u_from, 1)])
    return verts, idx


def seg_matrix(p0, p1, r):
    """Model matrix turning the unit Y-cylinder into a rod from p0 to p1."""
    p0 = np.asarray(p0, dtype=np.float64)
    p1 = np.asarray(p1, dtype=np.float64)
    d = p1 - p0
    ln = float(np.linalg.norm(d))
    if ln < 1e-6:
        return m.identity()
    y = d / ln
    tmp = (np.array([0.0, 0.0, 1.0]) if abs(y[2]) < 0.9
           else np.array([1.0, 0.0, 0.0]))
    x = np.cross(tmp, y)
    x /= max(1e-9, float(np.linalg.norm(x)))
    z = np.cross(x, y)
    mat = m.identity()
    mat[:3, 0] = x * (2.0 * r)
    mat[:3, 1] = y * ln
    mat[:3, 2] = z * (2.0 * r)
    mat[:3, 3] = (p0 + p1) * 0.5
    return mat.astype(np.float32)


def bezier(p0, pm, p1, t):
    k = 1.0 - t
    return (k * k) * p0 + (2.0 * k * t) * pm + (t * t) * p1


# ------------------------------------------------------------ sign art
def _screws(surf, inset=26, r=9):
    w, h = surf.get_size()
    for x, y in ((inset, inset), (w - inset, inset),
                 (inset, h - inset), (w - inset, h - inset)):
        pygame.draw.circle(surf, (148, 152, 162), (x, y), r)
        pygame.draw.circle(surf, (84, 88, 98), (x, y), r, 2)
        pygame.draw.circle(surf, (58, 60, 68), (x, y), max(1, r // 3))


def _wood_base(w, h):
    """The primed board stock every sign is painted on."""
    surf = pygame.Surface((w, h)).convert()
    path = config.ASSETS / "textures" / "plank_wood.png"
    try:
        tex = pygame.image.load(str(path)).convert()
        surf = pygame.transform.smoothscale(tex, (w, h))
    except pygame.error:
        surf.fill((120, 112, 108))
    # warm the board up a little so it reads as timber
    tint = pygame.Surface((w, h), pygame.SRCALPHA)
    tint.fill((96, 70, 40, 46))
    surf.blit(tint, (0, 0))
    # frame: dark edge, inner highlight
    pygame.draw.rect(surf, (52, 44, 38), surf.get_rect(), 10)
    pygame.draw.rect(surf, (150, 138, 122), surf.get_rect().inflate(-18, -18),
                     2)
    return surf


def _fit_font(text, target_w, size0=120, bold=True, tracking=4):
    size = size0
    while size > 18:
        font = load_font(size, bold=bold)
        s = render_tracked(text, font, (255, 255, 255), tracking)
        if s.get_width() <= target_w:
            return font
        size -= 4
    return load_font(size, bold=bold)


def _label_plate(w, h, label, enabled):
    """A menu sign face: wood stock, a button-coloured plate, the label."""
    surf = _wood_base(w, h)
    plate = surf.get_rect().inflate(-36, -34)
    if enabled:
        fill, edge, txt = (48, 78, 124), (120, 166, 224), (238, 242, 250)
    else:
        fill, edge, txt = (62, 66, 76), (96, 101, 113), (138, 143, 154)
    pygame.draw.rect(surf, fill, plate, border_radius=26)
    pygame.draw.rect(surf, edge, plate, width=5, border_radius=26)
    font = _fit_font(label, plate.width - 110, size0=110, tracking=4)
    text = render_tracked(label, font, txt, 4)
    surf.blit(text, text.get_rect(center=plate.center))
    _screws(surf)
    return surf


def _alpha_badge(surface, rect, large=False):
    """Stamp the pre-release channel clearly onto a sign face."""
    size = 34 if large else 24
    font = pygame.font.Font(str(config.FONT_DIR / "Poppins-SemiBold.ttf"), size)
    text = font.render("ALPHA", True, (20, 22, 28))
    pad_x, pad_y = (18, 8) if large else (12, 5)
    badge = pygame.Rect(0, 0, text.get_width() + pad_x * 2,
                        text.get_height() + pad_y * 2)
    badge.bottomright = (rect.right - 18, rect.bottom - 14)
    pygame.draw.rect(surface, (255, 214, 92), badge, border_radius=8)
    pygame.draw.rect(surface, (255, 238, 164), badge, width=2, border_radius=8)
    surface.blit(text, text.get_rect(center=badge.center))


def _logo_face(w, h):
    """The hero sign face: wood stock, a dark plate, the game's logo."""
    surf = _wood_base(w, h)
    plate = surf.get_rect().inflate(-40, -36)
    pygame.draw.rect(surf, (22, 24, 30), plate, border_radius=32)
    pygame.draw.rect(surf, (92, 97, 110), plate, width=5, border_radius=32)
    try:
        logo = pygame.image.load(str(config.LOGO_FILE)).convert_alpha()
        tw = int(plate.width * 0.82)
        sc = tw / logo.get_width()
        logo = pygame.transform.smoothscale(
            logo, (tw, max(1, int(logo.get_height() * sc))))
        surf.blit(logo, logo.get_rect(center=plate.center))
    except pygame.error:
        pass
    _alpha_badge(surf, plate, large=True)
    _screws(surf, inset=30, r=10)
    return surf


def _plate_face(w, h):
    """The little "BREAK THE SIGN" hanging plate."""
    surf = _wood_base(w, h)
    plate = surf.get_rect().inflate(-24, -20)
    pygame.draw.rect(surf, (26, 28, 34), plate, border_radius=18)
    pygame.draw.rect(surf, (96, 101, 113), plate, width=4, border_radius=18)
    font = _fit_font("BREAK THE SIGN", plate.width - 40, size0=90, tracking=10)
    text = render_tracked("BREAK THE SIGN", font, (238, 240, 245), 10)
    surf.blit(text, text.get_rect(center=plate.center))
    # The hanging plate mesh's V axis is opposite the hero sign's. Flip the
    # authored face once here so it reads upright in world space.
    return pygame.transform.flip(surf, False, True)


# ------------------------------------------------------------- HangingSign
class HangingSign:
    """One sign board on two chains, splittable into two hanging halves.

    Each half's local space has its origin on the top-outer corner where
    the chain bolt is, so "hanging from one corner after it breaks" is
    just a rotation about the origin. While the sign is whole both halves
    share the swing angle and phi is zero, so they read as one board.
    """

    def __init__(self, mesh_l, mesh_r, tex, w, h, t,
                 x, y, z, drop_h, label=None, enabled=True, can_break=True,
                 phase=0.0):
        self.mesh_l = mesh_l
        self.mesh_r = mesh_r
        self.tex = tex
        self.w, self.h, self.t = w, h, t
        self.x, self.y, self.z = x, y, z
        self.drop_h = drop_h
        self.label = label
        self.enabled = enabled
        self.can_break = can_break
        self.phase = phase

        self.chain = ROOM_H - (y + h / 2.0)      # bolt line to the ceiling
        self.pend_l = self.chain + h / 2.0       # pivot line to the centre

        self.released = False
        self.y_off = drop_h
        self.vy = 0.0
        self.theta = 0.0                          # swing: forward/back
        self.dtheta = 0.0
        self.phi = 0.0                            # in-plane cant (broken)
        self.dphi = 0.0
        self.broken = False
        self.phi_rest = 0.0
        self.hover = False
        self.lean = 0.0                 # hover lean toward the camera
        self.snapped = False            # the chains have jerked taut

    # ------------------------------------------------------------- model
    def _bolt_root(self, side):
        """Bolt space for one half: side=-1 (left) or +1 (right).

        Each half swings from its OWN chain, at the outer top corner of
        the board - the left bolt is at x - w/2, the right at x + w/2.
        Both pivot lines run along X through the ceiling, so an intact
        sign still swings as one piece.
        """
        ax = self.x + side * self.w / 2.0
        return (m.translate((ax, ROOM_H + self.y_off, self.z))
                @ m.rotate_x(math.degrees(self.theta))
                @ m.translate((0.0, -self.chain, 0.0)))

    def model_l(self):
        return (self._bolt_root(-1) @ m.rotate_z(math.degrees(self.phi))
                @ m.translate((0.0, 0.0, self.lean)))

    def model_r(self):
        return (self._bolt_root(1) @ m.rotate_z(math.degrees(-self.phi))
                @ m.translate((0.0, 0.0, self.lean)))

    def bolt_l(self):
        return m.transform_points(self.model_l(), [(0, 0, 0)])[0]

    def bolt_r(self):
        return m.transform_points(self.model_r(), [(0, 0, 0)])[0]

    def centre_root(self):
        """Sign-centred space (whole board) - for the plate and its ropes."""
        return (m.translate((self.x, ROOM_H + self.y_off, self.z))
                @ m.rotate_x(math.degrees(self.theta))
                @ m.translate((0.0, -self.pend_l, 0.0)))

    # ----------------------------------------------------------- update
    def update(self, dt, t):
        self.lean = m.smooth_to(self.lean, HOVER_LEAN if self.hover else 0.0,
                                8.0, dt)
        if not self.released:
            self.y_off = self.drop_h
            return
        if self.y_off > 0.0:
            self.vy -= GRAVITY * dt
            self.y_off += self.vy * dt
            if self.y_off <= 0.0:
                # the chains snap taut: the fall becomes a big swing
                self.y_off = 0.0
                self.dtheta += -self.vy / self.pend_l * 0.85
                self.vy = 0.0
                self.snapped = True
            return

        # damped pendulum, with a whisper of idle sway once settled
        self.dtheta += (-(GRAVITY / self.pend_l) * math.sin(self.theta)
                        - 0.50 * self.dtheta) * dt
        idle = math.radians(2.2) * math.sin(0.42 * t + self.phase)
        self.dtheta += (idle - self.theta) * 0.30 * dt
        self.theta += self.dtheta * dt

        if self.broken:
            self.dphi += (-26.0 * (self.phi - self.phi_rest)
                          - 2.6 * self.dphi) * dt
            self.phi += self.dphi * dt

    def release(self):
        self.released = True
        self.y_off = self.drop_h
        self.vy = 0.0
        self.theta = math.radians(random.uniform(-3.5, 3.5))
        self.dtheta = 0.0

    def break_now(self, kick=1.0):
        if self.broken or not self.can_break:
            return False
        self.broken = True
        # each half cantilevers off its own bolt until its centre of mass
        # hangs plumb below that bolt - then a touch further, so the pair
        # leans clearly open and the signs behind are fully revealed.
        # Negative phi cants the left half clockwise, and model_r()
        # mirrors it for the right half.
        plumb = math.atan2(self.w / 4.0, self.h / 2.0)
        self.phi_rest = -(plumb + math.radians(CANT_EXTRA_DEG))
        self.phi = 0.0
        self.dphi = -(3.2 + random.uniform(0.0, 1.0)) * kick
        self.dtheta += 0.85 * kick
        return True

    def whack(self, kick=1.0):
        self.dtheta += 0.55 * kick
        if self.broken:
            self.dphi += -(0.9 + random.uniform(0.0, 0.6)) * kick

    # -------------------------------------------------------------- draw
    def draw(self, renderer):
        tint = (1.10, 1.08, 1.02) if self.hover else (1.0, 1.0, 1.0)
        renderer.draw(self.mesh_l, self.model_l(), tint, texture=self.tex)
        renderer.draw(self.mesh_r, self.model_r(), tint, texture=self.tex)

    def draw_chains(self, renderer, cyl):
        bl, br = self.bolt_l(), self.bolt_r()
        al = (self.x - self.w / 2.0, ROOM_H, self.z)
        ar = (self.x + self.w / 2.0, ROOM_H, self.z)
        renderer.draw(cyl, seg_matrix(al, bl, CHAIN_R), METAL)
        renderer.draw(cyl, seg_matrix(ar, br, CHAIN_R), METAL)
        # the bolts themselves
        for b in (bl, br):
            renderer.draw(cyl, m.translate(b) @ m.rotate_x(90.0)
                          @ m.scale((0.10, 0.16, 0.10)), (0.55, 0.57, 0.62))


# ------------------------------------------------------------ HangPlate
class HangPlate:
    """The "BREAK THE SIGN" plate: rides the logo sign, then falls off."""

    def __init__(self, mesh, tex, sign):
        self.mesh = mesh
        self.tex = tex
        self.sign = sign
        self.attached = True
        self.pos = np.zeros(3, np.float32)
        self.vel = np.zeros(3, np.float32)
        self.ang = 0.0
        self.ang_v = 0.0
        self.pitch = 0.0
        self.pitch_v = 0.0
        self.rest = False
        self.landed = False            # has touched the floor at least once
        self.just_landed = False       # one-shot flag for the thud

    def _attached_model(self):
        drop = -(self.sign.h / 2.0 + ROPE_DROP + PLATE_H / 2.0)
        return self.sign.centre_root() @ m.translate((0.0, drop, 0.0))

    def model(self):
        if self.attached:
            return self._attached_model()
        return (m.translate(self.pos)
                @ m.rotate_z(math.degrees(self.ang))
                @ m.rotate_x(math.degrees(self.pitch)))

    def drop(self):
        if not self.attached:
            return
        self.pos = np.array(m.transform_points(self._attached_model(),
                                               [(0, 0, 0)])[0], np.float32)
        self.attached = False
        self.vel = np.array([random.uniform(-0.5, 0.5), -0.4,
                             random.uniform(0.2, 0.8)], np.float32)
        self.ang_v = random.uniform(-3.0, 3.0)
        self.pitch_v = random.uniform(2.0, 5.0)

    def whack(self):
        if self.attached:
            self.sign.whack(0.5)
        else:
            self.vel += np.array([random.uniform(-0.8, 0.8), 1.6,
                                  random.uniform(-0.5, 1.2)], np.float32)
            self.ang_v += random.uniform(-4.0, 4.0)
            self.rest = False

    def update(self, dt):
        if self.attached:
            return
        if self.rest:
            self.pitch = m.smooth_to(self.pitch, -math.pi / 2.0, 6.0, dt)
            return
        self.vel[1] -= GRAVITY * dt
        self.pos = self.pos + self.vel * dt
        self.ang += self.ang_v * dt
        self.pitch += self.pitch_v * dt
        floor = 0.06
        if self.pos[1] <= floor:
            self.pos[1] = floor
            if not self.landed:
                self.landed = True
                self.just_landed = True
            if abs(self.vel[1]) > 0.8:
                self.vel[1] = -self.vel[1] * 0.30
                self.vel[0] *= 0.6
                self.vel[2] *= 0.6
                self.ang_v *= 0.5
                self.pitch_v *= 0.4
            else:
                self.vel[:] = 0.0
                self.ang_v *= 0.1
                self.pitch_v = 0.0
                if abs(self.ang_v) < 0.2:
                    self.rest = True

    def ropes(self):
        if not self.attached:
            return []
        root = self.sign.centre_root()
        out = []
        top = -(self.sign.h / 2.0 + ROPE_DROP)
        for sx in (-1.15, 1.15):
            p0 = m.transform_points(root,
                                    [(sx, -self.sign.h / 2.0, 0.0)])[0]
            p1 = m.transform_points(root, [(sx, top, 0.0)])[0]
            out.append((p0, p1))
        return out


# ------------------------------------------------------------- particles
class Splinter:
    def __init__(self, pos, vel, size, colour):
        self.pos = np.array(pos, np.float32)
        self.vel = np.array(vel, np.float32)
        self.size = size
        self.colour = colour
        self.ang = (random.uniform(0, 6.28), random.uniform(0, 6.28))
        self.ang_v = (random.uniform(-9, 9), random.uniform(-9, 9))
        self.life = random.uniform(1.8, 3.0)

    def update(self, dt):
        self.life -= dt
        self.vel[1] -= GRAVITY * dt
        self.pos = self.pos + self.vel * dt
        self.ang = (self.ang[0] + self.ang_v[0] * dt,
                    self.ang[1] + self.ang_v[1] * dt)
        if self.pos[1] < self.size[1] * 0.5:
            self.pos[1] = self.size[1] * 0.5
            if abs(self.vel[1]) > 0.4:
                self.vel[1] = -self.vel[1] * 0.3
                self.vel[0] *= 0.6
                self.vel[2] *= 0.6
            else:
                self.vel[:] *= 0.0
                self.ang_v = (0.0, 0.0)

    @property
    def alpha(self):
        return max(0.0, min(1.0, self.life / 0.6))


class Dust:
    """A pale puff of wood dust, blooming out from a smash."""

    def __init__(self, pos, scale=1.0):
        self.pos = np.array(pos, np.float32) + np.array(
            [random.uniform(-0.1, 0.1), random.uniform(-0.1, 0.1),
             random.uniform(-0.05, 0.15)], np.float32)
        self.vel = np.array([random.uniform(-0.9, 0.9),
                             random.uniform(0.1, 0.8),
                             random.uniform(0.3, 1.4)], np.float32)
        self.size = random.uniform(0.05, 0.10) * scale
        self.grow = random.uniform(0.35, 0.7) * scale
        self.life = random.uniform(0.5, 1.0)
        self.max_life = self.life

    def update(self, dt):
        self.life -= dt
        self.vel *= (1.0 - 1.6 * dt)
        self.vel[1] += 0.25 * dt
        self.pos = self.pos + self.vel * dt
        self.size += self.grow * dt

    @property
    def alpha(self):
        return max(0.0, self.life / self.max_life) * 0.34


class Barrel:
    """A thrown barrel: bezier in, ricochet out, then tumble to a stop."""

    def __init__(self, p0, target, on_hit):
        self.p0 = np.array(p0, np.float32)
        self.p1 = np.array(target, np.float32)
        self.mid = (self.p0 + self.p1) * 0.5 + np.array([0.0, 0.6, 0.0],
                                                        np.float32)
        self.on_hit = on_hit
        self.t = 0.0
        self.flying = True
        self.pos = self.p0.copy()
        self.vel = np.zeros(3, np.float32)
        self.ang = np.zeros(2, np.float32)
        self.ang_v = np.array([random.uniform(6, 13), random.uniform(6, 13)],
                              np.float32)
        self.rest = False
        self.fade = 1.0

    @property
    def hit_point(self):
        return self.p1

    def update(self, dt):
        if self.flying:
            self.t += dt / FLY_TIME
            if self.t >= 1.0:
                self.t = 1.0
                self.pos = self.p1.copy()
                self.flying = False
                back = m.normalise(self.p1 - self.p0)
                kick = np.array([random.uniform(-1.6, 1.6), 2.6,
                                 random.uniform(0.4, 1.2)], np.float32)
                self.vel = (-back * np.array([1.6, 1.2, 2.2], np.float32)
                            + kick).astype(np.float32)
                if self.on_hit:
                    self.on_hit(self)
                    self.on_hit = None
                return
            self.pos = bezier(self.p0, self.mid, self.p1,
                              self.t).astype(np.float32)
        elif not self.rest:
            self.vel[1] -= GRAVITY * dt
            self.pos = self.pos + self.vel * dt
            # never ricochet into the camera standing at z = 8.8
            if self.pos[2] > 7.2:
                self.pos[2] = 7.2
                self.vel[2] = -abs(self.vel[2]) * 0.5
            floor = BARREL_SIZE[1] * 0.5
            if self.pos[1] < floor:
                self.pos[1] = floor
                if abs(self.vel[1]) > 1.0:
                    self.vel[1] = -self.vel[1] * 0.34
                    self.vel[0] *= 0.7
                    self.vel[2] *= 0.7
                    self.ang_v *= 0.7
                else:
                    self.vel[0] *= 0.90
                    self.vel[2] *= 0.90
                    self.vel[1] = 0.0
                    self.ang_v *= 0.88
                    if (abs(self.vel[0]) + abs(self.vel[2]) < 0.08
                            and abs(self.ang_v[0]) + abs(self.ang_v[1]) < 0.3):
                        self.rest = True
        self.ang = self.ang + self.ang_v * dt


# ---------------------------------------------------------------- Menu3D
class Menu3D:
    """Owns the menu's GL resources and the whole sign-breaking stage."""

    def __init__(self, size, labels=("Story", "Sandbox", "Graphics"),
                 enabled=(False, True, True), fov=75.0, volume=1.0):
        self.size = size
        self.labels = tuple(labels)
        self.enabled = tuple(enabled)
        self.fov = float(fov)
        self.ok = False
        self.interactive = True
        self.mouse = (size[0] * 0.5, size[1] * 0.5)
        self.t = 0.0
        self.hover_id = None
        self._actions = []
        self._pending = None           # (action, seconds left to admire)
        self._dying_barrels = []

        # game feel: impact shake and flash, dust, motes, sound
        self.volume = float(volume)
        self.shake = 0.0
        self.flash = 0.0
        self.dust = []
        self.motes = []
        self._snapped_seen = set()
        self._hover_prev = None
        self._sounds = {}
        self._vignette = None

        self.meshes = {}
        self.textures = {}
        self.signs = {}                # id -> HangingSign
        self.plate = None
        self.barrels = []
        self.splinters = []
        self._view = None
        self._proj = None
        self._eye = None
        self._forward = None
        self._right = None
        self._up = None

        # drop-in choreography: menu signs fall first, the hero lands last
        self._release_at = {}
        self._build()

    # ------------------------------------------------------------ setup
    def _build(self):
        try:
            from OpenGL.GL import glGenTextures        # noqa: F401
            from .world.renderer import (Mesh, load_texture, make_box,
                                         make_cylinder)
            from .world.props import build_barrel
        except Exception:
            return
        try:
            self.meshes["box"] = Mesh(*make_box(1, 1, 1))
            self.meshes["cyl"] = Mesh(*make_cylinder(0.5, 1.0, 12))

            # sign halves - one pair for the hero, one pair shared by the
            # three menu signs
            hw = SIGN_W / 2.0
            self.meshes["hero_l"] = Mesh(*make_half_box(0, hw, SIGN_H, SIGN_T,
                                                        0.0, 0.5))
            self.meshes["hero_r"] = Mesh(*make_half_box(-hw, 0, SIGN_H, SIGN_T,
                                                        0.5, 1.0))
            mw = MENU_W / 2.0
            self.meshes["menu_l"] = Mesh(*make_half_box(0, mw, MENU_H, 0.08,
                                                        0.0, 0.5))
            self.meshes["menu_r"] = Mesh(*make_half_box(-mw, 0, MENU_H, 0.08,
                                                        0.5, 1.0))
            self.meshes["plate"] = Mesh(*make_box(PLATE_W, PLATE_H, PLATE_T))

            # textures: room stock, barrel stock, and every sign face
            self.textures["wall"] = load_texture(
                config.ASSETS / "textures" / "wall_panel.png")
            self.textures["floor"] = load_texture(
                config.ASSETS / "textures" / "concrete_floor.png")
            self.textures["barrel"] = load_texture(
                config.ASSETS / "textures" / "metal_barrel.png")

            self.textures["hero"] = self._surface_tex(_logo_face(1024, 448))
            self.textures["plate"] = self._surface_tex(_plate_face(768, 214))
            for lab, en in zip(self.labels, self.enabled):
                self.textures[lab] = self._surface_tex(
                    _label_plate(512, 300, lab, en))

            # the signs themselves
            self.signs["logo"] = HangingSign(
                self.meshes["hero_l"], self.meshes["hero_r"],
                self.textures["hero"], SIGN_W, SIGN_H, SIGN_T,
                SIGN_X, SIGN_Y, SIGN_Z, DROP_H, phase=0.0)
            for x, lab, en, i in zip(MENU_X, self.labels, self.enabled,
                                     range(3)):
                self.signs[lab] = HangingSign(
                    self.meshes["menu_l"], self.meshes["menu_r"],
                    self.textures[lab], MENU_W, MENU_H, 0.08,
                    x, MENU_Y, MENU_Z, DROP_H_MENU,
                    label=lab, enabled=en, can_break=True,
                    phase=1.3 + 0.9 * i)
            self.plate = HangPlate(self.meshes["plate"], self.textures["plate"],
                                   self.signs["logo"])

            # barrel part list, exactly as the sandbox builds it
            self._barrel_parts = build_barrel(BARREL_SIZE)

            # release schedule (seconds after the menu appears)
            self._release_at = {
                self.labels[0]: 0.05, self.labels[1]: 0.18,
                self.labels[2]: 0.31, "logo": 0.55,
            }

            # a slow drift of dust motes through the stage light, and the
            # vignette that pools the corners in shadow
            self.motes = [
                [np.array([random.uniform(-6.5, 6.5), random.uniform(1.0, 6.5),
                           random.uniform(-3.5, 3.5)], np.float32),
                 random.uniform(0.2, 0.5), random.uniform(0.0, 6.28)]
                for _ in range(MOTES)]
            self._vignette = self._make_vignette(self.size)
            self.ok = True
        except Exception as exc:
            print(f"[menu3d] build failed: {exc}")
            self.ok = False

    @staticmethod
    def _surface_tex(surf):
        from OpenGL.GL import (GL_CLAMP_TO_EDGE, GL_LINEAR, GL_RGBA,
                               GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER,
                               GL_TEXTURE_MIN_FILTER, GL_TEXTURE_WRAP_S,
                               GL_TEXTURE_WRAP_T, GL_UNSIGNED_BYTE,
                               glBindTexture, glGenTextures, glTexImage2D,
                               glTexParameteri)
        surf = surf.convert_alpha()
        w, h = surf.get_size()
        data = pygame.image.tobytes(surf, "RGBA", False)
        tex = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, tex)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, w, h, 0, GL_RGBA,
                     GL_UNSIGNED_BYTE, data)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        return tex

    @staticmethod
    def _make_vignette(size):
        """A soft dark vignette, pooled in the corners of the frame."""
        w, h = size
        vw, vh = max(2, w // 2), max(2, h // 2)
        ys, xs = np.mgrid[0:vh, 0:vw]
        rx = (xs / vw - 0.5) * 2.0
        ry = (ys / vh - 0.5) * 2.0
        r = np.sqrt(rx * rx * 1.05 + ry * ry)
        a = np.clip((r - 0.62) / 0.55, 0.0, 1.0) ** 1.5
        arr = np.zeros((vh, vw, 4), np.uint8)
        arr[:, :, 3] = (a * 150).astype(np.uint8)
        surf = pygame.image.frombuffer(arr.tobytes(), (vw, vh), "RGBA")
        try:
            surf = surf.convert_alpha()
        except pygame.error:
            pass
        return pygame.transform.smoothscale(surf, (w, h))

    def _play(self, name, vol=1.0):
        """One-shot procedural SFX from assets/sfx - silent when no mixer."""
        if self.volume <= 0.0:
            return
        try:
            import pygame.mixer as mixer
            if not mixer.get_init():
                return
            snd = self._sounds.get(name)
            if snd is None:
                path = config.ASSETS / "sfx" / f"{name}.wav"
                if not path.exists():
                    self._sounds[name] = False
                    return
                snd = mixer.Sound(str(path))
                self._sounds[name] = snd
            if snd:
                snd.set_volume(max(0.0, min(1.0, vol * self.volume)))
                snd.play()
        except Exception:
            pass

    def destroy(self):
        from OpenGL.GL import glDeleteTextures
        for tex in self.textures.values():
            try:
                glDeleteTextures(1, [tex])
            except Exception:
                pass
        self.textures.clear()
        for mesh in self.meshes.values():
            try:
                mesh.destroy()
            except Exception:
                pass
        self.meshes.clear()
        self.ok = False

    # ----------------------------------------------------------- camera
    def set_mouse(self, pos):
        self.mouse = pos

    def _update_camera(self):
        w, h = self.size
        nx = (self.mouse[0] / max(1, w)) - 0.5
        ny = (self.mouse[1] / max(1, h)) - 0.5
        # a slow idle drift keeps the stage breathing; impacts shake it
        drift_x = 0.07 * math.sin(self.t * 0.31)
        drift_y = 0.05 * math.sin(self.t * 0.23 + 1.3)
        j = self.shake
        eye = np.array(
            [EYE[0] + nx * 0.55 + drift_x + random.uniform(-j, j) * 0.12,
             EYE[1] - ny * 0.22 + drift_y + random.uniform(-j, j) * 0.12,
             EYE[2] + random.uniform(-j, j) * 0.06],
            np.float32)
        look = np.array(LOOK, np.float32)
        aspect = w / float(h)
        self._eye = eye
        self._view = m.look_at(eye, look)
        self._proj = m.perspective(self.fov, aspect, 0.08, 200.0)
        self._forward = m.normalise(look - eye)
        self._right = m.normalise(np.cross(self._forward,
                                           np.array([0, 1, 0], np.float32)))
        self._up = np.cross(self._right, self._forward)

    def _ray(self, pos):
        """World-space ray through a screen pixel."""
        w, h = self.size
        ndc_x = 2.0 * pos[0] / w - 1.0
        ndc_y = 1.0 - 2.0 * pos[1] / h
        tan_half = math.tan(math.radians(self.fov) / 2.0)
        aspect = w / float(h)
        d = (self._forward
             + self._right * (ndc_x * tan_half * aspect)
             + self._up * (ndc_y * tan_half))
        return self._eye, m.normalise(d)

    def screen_of(self, name):
        """Where a sign sits on screen right now, in pixels."""
        if self._view is None or self._proj is None:
            return None
        if name == "logo":
            p = (self.signs["logo"].x, self.signs["logo"].y + 0.2,
                 self.signs["logo"].z)
        elif name == "plate":
            p = (0.0, PLATE_Y, SIGN_Z)
        elif name in self.signs:
            s = self.signs[name]
            p = (s.x, s.y, s.z)
        else:
            return None
        pv = np.array([p[0], p[1], p[2], 1.0], np.float32)
        c = self._proj @ (self._view @ pv)
        if abs(c[3]) < 1e-6:
            return None
        ndc = c[:3] / c[3]
        w, h = self.size
        return ((ndc[0] * 0.5 + 0.5) * w, (0.5 - ndc[1] * 0.5) * h)

    # ---------------------------------------------------------- picking
    def _targets(self):
        """(tag, model, bmin, bmax) for everything pickable."""
        out = []
        for sid, s in self.signs.items():
            if sid != "logo" and not self.signs["logo"].broken:
                continue                        # hidden behind the hero sign
            hw = s.w / 2.0
            out.append((("sign", sid), s.model_l(),
                        np.array([0.0, -s.h, -s.t / 2.0]),
                        np.array([hw, 0.0, s.t / 2.0])))
            out.append((("sign", sid), s.model_r(),
                        np.array([-hw, -s.h, -s.t / 2.0]),
                        np.array([0.0, 0.0, s.t / 2.0])))
        if self.plate is not None:
            out.append((("plate", "plate"), self.plate.model(),
                        np.array([-PLATE_W / 2.0, -PLATE_H / 2.0,
                                  -PLATE_T / 2.0]),
                        np.array([PLATE_W / 2.0, PLATE_H / 2.0,
                                  PLATE_T / 2.0])))
        return out

    def _pick(self, pos):
        """Nearest target under the cursor: (tag, hit point) or None."""
        if self._view is None:
            return None
        origin, dirv = self._ray(pos)
        best = None
        for tag, model, bmin, bmax in self._targets():
            inv = np.linalg.inv(model)
            o = m.transform_points(inv, [origin])[0]
            d = inv[:3, :3] @ dirv
            tmin, tmax = -1e9, 1e9
            ok = True
            for a in range(3):
                if abs(d[a]) < 1e-9:
                    if o[a] < bmin[a] or o[a] > bmax[a]:
                        ok = False
                        break
                    continue
                t0 = (bmin[a] - o[a]) / d[a]
                t1 = (bmax[a] - o[a]) / d[a]
                if t0 > t1:
                    t0, t1 = t1, t0
                tmin = max(tmin, t0)
                tmax = min(tmax, t1)
                if tmin > tmax:
                    ok = False
                    break
            if not ok or tmax < 0.0:
                continue
            t_hit = tmin if tmin > 0.0 else tmax
            if t_hit < 0.0:
                continue
            if best is None or t_hit < best[0]:
                hit_world = m.transform_points(model, [o + d * t_hit])[0]
                best = (t_hit, tag, hit_world)
        return (best[1], best[2]) if best else None

    # -------------------------------------------------------- interaction
    def throw_at(self, pos):
        """Click: lob a barrel from the click point at whatever it hit."""
        if not self.ok or not self.interactive:
            return
        picked = self._pick(pos)
        if picked is None:
            return
        tag, hit = picked
        origin, dirv = self._ray(pos)
        p0 = origin + dirv * 2.1

        if tag[0] == "sign":
            sign = self.signs[tag[1]]

            def on_hit(barrel, sign=sign):
                self._impact(sign, barrel.hit_point)
        else:
            def on_hit(barrel):
                self.plate.whack()
                self._splinters(barrel.hit_point, 5, big=False)

        self.barrels.append(Barrel(p0, hit, on_hit))
        self._play("whoosh", 0.45)
        while len(self.barrels) + len(self._dying_barrels) > 8:
            if self.barrels:
                self._dying_barrels.append(self.barrels.pop(0))
            elif self._dying_barrels:
                self._dying_barrels.pop(0)
            else:
                break

    def _impact(self, sign, point):
        broke = sign.break_now()
        if broke:
            if sign is self.signs["logo"]:
                self.plate.drop()
                # the reveal: rattle the newly freed menu signs as well
                for s in self.signs.values():
                    if s is not sign:
                        s.whack(0.3)
                self.flash = 1.0
                self._kick(0.45)
                self._play("crack", 1.0)
                self._play("chain", 0.55)
                self._dust(point, 16)
            else:
                self.flash = 0.75
                self._kick(0.32)
                self._play("crack", 0.85)
                self._play("chain", 0.4)
                self._dust(point, 12)
            if sign.label is not None and sign.enabled:
                # watch the break for a beat before the next screen opens
                self._pending = (sign.label, 0.75)
            self._splinters(point, 22 if sign is self.signs["logo"] else 14,
                            big=True)
        else:
            sign.whack()
            self.flash = 0.22
            self._kick(0.10)
            self._play("thud", 0.7)
            self._splinters(point, 6, big=False)
            self._dust(point, 5)

    def _dust(self, point, n):
        for _ in range(n):
            self.dust.append(Dust(point))
        if len(self.dust) > 80:
            self.dust = self.dust[-80:]

    def _kick(self, amount):
        self.shake = min(0.6, self.shake + amount)

    def _splinters(self, point, n, big=True):
        woods = [(0.85, 0.72, 0.50), (0.62, 0.47, 0.30), (0.45, 0.33, 0.20),
                 (0.75, 0.62, 0.42)]
        for _ in range(n):
            vel = np.array([random.uniform(-3.4, 3.4),
                            random.uniform(0.5, 3.4),
                            random.uniform(1.0, 4.5)], np.float32)
            size = np.array(
                [random.uniform(0.10, 0.30) if big
                 else random.uniform(0.05, 0.14),
                 random.uniform(0.03, 0.08),
                 random.uniform(0.03, 0.08)], np.float32)
            self.splinters.append(
                Splinter(point, vel, size, random.choice(woods)))
        if len(self.splinters) > 60:
            self.splinters = self.splinters[-60:]

    def pop_action(self):
        """The menu action earned by a break, once its moment has passed."""
        if self._pending is not None:
            act, left = self._pending
            if left <= 0.0:
                self._pending = None
                return act
        return None

    @property
    def logo_broken(self):
        return self.signs["logo"].broken

    @property
    def hover_active(self):
        return self.hover_id is not None

    # ----------------------------------------------------------- update
    def update(self, dt, fov=None):
        if fov is not None:
            self.fov = float(fov)
        self.t += dt
        self._update_camera()

        for sid, when in self._release_at.items():
            s = self.signs.get(sid)
            if s is not None and not s.released and self.t >= when:
                s.release()

        for s in self.signs.values():
            s.update(dt, self.t)
            if s.snapped and id(s) not in self._snapped_seen:
                # chains jerking taut as each sign lands
                self._snapped_seen.add(id(s))
                self._play("chain", 0.45)
                self._play("thud", 0.35)
                self._kick(0.05 if s is self.signs["logo"] else 0.03)
        if self.plate is not None:
            self.plate.update(dt)
            if getattr(self.plate, "just_landed", False):
                self.plate.just_landed = False
                self._play("thud", 0.55)
                self._kick(0.06)

        for b in self.barrels + self._dying_barrels:
            b.update(dt)
        for b in self._dying_barrels:
            b.fade = max(0.0, b.fade - dt * 2.0)
        self._dying_barrels = [b for b in self._dying_barrels if b.fade > 0.02]

        for sp in self.splinters:
            sp.update(dt)
        self.splinters = [sp for sp in self.splinters if sp.life > 0.0]

        for du in self.dust:
            du.update(dt)
        self.dust = [du for du in self.dust if du.life > 0.0]
        for mo in self.motes:
            mo[2] += dt * 0.25
            mo[0][0] += math.sin(mo[2]) * 0.004
            mo[0][1] += math.cos(mo[2] * 0.7) * 0.003

        if self._pending is not None:
            self._pending = (self._pending[0], self._pending[1] - dt)

        self.shake = max(0.0, self.shake - SHAKE_DECAY * dt)
        self.flash = max(0.0, self.flash - FLASH_DECAY * dt)

        # hover: lean the sign out toward the pointer, tick on first touch
        self.hover_id = None
        if self.interactive:
            picked = self._pick(self.mouse)
            if picked is not None:
                self.hover_id = picked[0]
        for sid, s in self.signs.items():
            s.hover = (self.hover_id == ("sign", sid))
        if (self.hover_id is not None and self.hover_id != self._hover_prev
                and self.hover_id[0] == "sign"):
            self.signs[self.hover_id[1]].whack(0.10)
            self._play("tick", 0.3)
        self._hover_prev = self.hover_id

    # ------------------------------------------------------------- draw
    def _draw_room(self, renderer):
        box = self.meshes["box"]
        w, hh, d, t = ROOM_W, ROOM_H, ROOM_D, ROOM_T
        floor_tex = self.textures["floor"]
        wall_tex = self.textures["wall"]
        renderer.draw(box, m.translate((0, -t / 2, 0)) @ m.scale((w, t, d)),
                      GRAY_FLOOR, texture=floor_tex)
        renderer.draw(box, m.translate((0, hh + t / 2, 0)) @ m.scale((w, t, d)),
                      GRAY_CEIL, texture=wall_tex)
        renderer.draw(box,
                      m.translate((0, hh / 2, -d / 2 - t / 2))
                      @ m.scale((w, hh, t)), GRAY_WALL, texture=wall_tex)
        renderer.draw(box,
                      m.translate((0, hh / 2, d / 2 + t / 2))
                      @ m.scale((w, hh, t)), GRAY_WALL, texture=wall_tex)
        renderer.draw(box,
                      m.translate((-w / 2 - t / 2, hh / 2, 0))
                      @ m.scale((t, hh, d)), GRAY_WALL, texture=wall_tex)
        renderer.draw(box,
                      m.translate((w / 2 + t / 2, hh / 2, 0))
                      @ m.scale((t, hh, d)), GRAY_WALL, texture=wall_tex)

    def _draw_barrel(self, renderer, barrel):
        root = (m.translate(barrel.pos)
                @ m.rotate_z(math.degrees(barrel.ang[0]))
                @ m.rotate_x(math.degrees(barrel.ang[1]))
                @ m.translate((0.0, -BARREL_SIZE[1] / 2.0, 0.0)))
        for mesh_key, local, colour, tex_key in self._barrel_parts:
            mesh = self.meshes.get(mesh_key, self.meshes["box"])
            tex = self.textures.get(tex_key) if tex_key else None
            renderer.draw(mesh, root @ local, colour, texture=tex,
                          alpha=barrel.fade)

    def draw(self, renderer, quality=1, fov=None):
        if not self.ok:
            return False
        from OpenGL.GL import (GL_COLOR_BUFFER_BIT, GL_DEPTH_BUFFER_BIT,
                               GL_DEPTH_TEST, glClear, glClearColor,
                               glEnable)
        if fov is not None:
            self.fov = float(fov)
        glClearColor(0.07, 0.075, 0.09, 1.0)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glEnable(GL_DEPTH_TEST)
        renderer.begin(self._view, self._proj, self._eye, quality=quality)

        self._draw_room(renderer)

        cyl = self.meshes["cyl"]
        # the menu signs hide behind the hero until it is broken
        for lab in self.labels:
            s = self.signs[lab]
            s.draw(renderer)
            s.draw_chains(renderer, cyl)

        hero = self.signs["logo"]
        hero.draw(renderer)
        hero.draw_chains(renderer, cyl)

        if self.plate is not None:
            renderer.draw(self.meshes["plate"], self.plate.model(),
                          (1, 1, 1), texture=self.plate.tex)
            for p0, p1 in self.plate.ropes():
                renderer.draw(cyl, seg_matrix(p0, p1, ROPE_R), ROPE_COL)

        for b in self.barrels + self._dying_barrels:
            self._draw_barrel(renderer, b)

        box = self.meshes["box"]
        for sp in self.splinters:
            model = (m.translate(sp.pos)
                     @ m.rotate_z(math.degrees(sp.ang[0]))
                     @ m.rotate_x(math.degrees(sp.ang[1]))
                     @ m.scale(sp.size))
            renderer.draw(box, model, sp.colour, alpha=sp.alpha)
        for du in self.dust:
            renderer.draw(box, m.translate(du.pos)
                          @ m.scale((du.size, du.size, du.size)),
                          (0.78, 0.76, 0.72), alpha=du.alpha)
        for mo in self.motes:
            renderer.draw(box, m.translate(mo[0])
                          @ m.scale((0.03, 0.03, 0.03)),
                          (0.85, 0.82, 0.72), alpha=0.12)
        return True

    # ----------------------------------------------------------- chrome
    def draw_chrome(self, surface, note="", font_tiny=None):
        """Vignette and impact flash - the signs are the
        buttons now, so there is nothing else to draw."""
        w, h = self.size
        if self._vignette is not None:
            surface.blit(self._vignette, (0, 0))
        if self.flash > 0.01:
            f = pygame.Surface((w, h), pygame.SRCALPHA)
            f.fill((255, 250, 240, int(self.flash * 120)))
            surface.blit(f, (0, 0))
        # No footer panel: the old opaque black strip was a leftover from
        # the pre-sign menu. Keep only the unobtrusive graphics readout.
        if note and font_tiny is not None:
            n = font_tiny.render(note, True, (150, 155, 166))
            surface.blit(n, (24, h - 30))

    def draw_crossbar(self, surface, hot=None):
        """The pointer: a crossbar reticle, hot when it is over a sign."""
        if hot is None:
            hot = self.hover_active
        x, y = int(self.mouse[0]), int(self.mouse[1])
        col = (255, 236, 140, 235) if hot else (238, 240, 245, 225)
        edge = (10, 11, 14, 200)
        gap = 5
        reach = 15 if hot else 13
        segs = [((x - reach, y), (x - gap, y)), ((x + gap, y), (x + reach, y)),
                ((x, y - reach), (x, y - gap)), ((x, y + gap), (x, y + reach))]
        for a, b in segs:
            pygame.draw.line(surface, edge, a, b, 5)
        for a, b in segs:
            pygame.draw.line(surface, col, a, b, 2)
