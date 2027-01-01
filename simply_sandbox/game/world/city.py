"""The City map - work in progress.

A second world alongside the original Gray Walled Room. Right now it holds
one finished building, the SimplyMart convenience store, on a block of
pavement and road.

Design notes
------------
* The store is ENTERABLE. Its front wall has a real door gap, and the
  interior is a proper room with shelves, a counter, a chiller and a floor
  of its own.

* The roof is drawn only when the camera is OUTSIDE. Standing inside a
  closed box with a ceiling on a renderer with no shadows makes the
  interior pitch dark and unreadable, and a fixed cutaway looks broken from
  the wrong angle. Hiding it on entry is the cheap, reliable answer, and it
  is what most third-person sandbox games actually do.

* Collision is real. `colliders()` returns the walls as AABBs with a GAP
  where the doorway is, so the player walks in through the door and not
  through the glass.

* The map is bounded like the old room so the existing NPC clamp
  (`room.half`) keeps working unchanged. The city bounds are simply larger.

Everything is drawn from the same unit meshes as the props, so no new
shaders or mesh types are needed.
"""

import numpy as np

from . import mathutil as m
from . import props as propmodels
from .entities import AABB

# ---------------------------------------------------------------- palette
ROAD = (0.20, 0.21, 0.24)
ROAD_LINE = (0.78, 0.74, 0.52)
PAVEMENT = (0.52, 0.52, 0.55)
KERB = (0.62, 0.62, 0.64)
GRASS = (0.24, 0.56, 0.25)

WALL = (0.90, 0.88, 0.83)          # warm off-white store wall
WALL_TRIM = (0.72, 0.20, 0.22)     # brand red band
FLOOR_IN = (0.80, 0.79, 0.77)
CEILING = (0.86, 0.86, 0.88)
GLASS = (0.62, 0.78, 0.84)
FRAME = (0.30, 0.31, 0.34)
SHELF = (0.58, 0.60, 0.64)
SHELF_TOP = (0.48, 0.50, 0.54)
COUNTER = (0.66, 0.52, 0.34)
COUNTER_TOP = (0.34, 0.30, 0.28)
CHILLER = (0.44, 0.62, 0.70)
CHILLER_GLASS = (0.68, 0.84, 0.90)
AWNING = (0.74, 0.18, 0.20)
AWNING_STRIPE = (0.95, 0.94, 0.90)
LIGHT = (1.0, 0.98, 0.90)

# Stock colours, so the shelves are not empty gray boxes.
STOCK = [(0.86, 0.32, 0.26), (0.94, 0.72, 0.24), (0.36, 0.62, 0.86),
         (0.42, 0.72, 0.42), (0.88, 0.52, 0.72), (0.96, 0.90, 0.72)]


class Store:
    """The SimplyMart. Axis-aligned, centred on `origin`, facing +Z.

    The front wall (+Z) has a doorway gap; everything else is solid.
    """

    # Footprint and heights, in metres.
    W = 14.0                # width  (X)
    D = 11.0                # depth  (Z)
    H = 4.2                 # interior height
    T = 0.30                # wall thickness

    DOOR_W = 2.6            # doorway opening
    DOOR_OFF = 3.1          # doorway centre, offset +X from the middle

    def __init__(self, origin=(0.0, 0.0, 0.0)):
        self.origin = np.asarray(origin, dtype=np.float32)

    # ------------------------------------------------------------ helpers
    @property
    def door_centre(self):
        """World position of the middle of the doorway."""
        return self.origin + np.array([self.DOOR_OFF, 0.0, self.D / 2.0],
                                      np.float32)

    def inside_point(self, dx=0.0, dz=-2.5):
        return self.origin + np.array([dx, 0.0, dz], np.float32)

    # --- waypoints an NPC uses to shop here -----------------------------
    # Kept on the building, not in the AI, so the route is defined by the
    # thing it describes: move a shelf and the shoppers follow it.
    @property
    def approach_point(self):
        """On the pavement, straight out from the door."""
        return self.door_centre + np.array([0.0, 0.0, 2.2], np.float32)

    @property
    def entry_point(self):
        """Just inside the threshold, clear of the door frame."""
        return self.door_centre + np.array([0.0, 0.0, -1.6], np.float32)

    # The clear corridor across the front of the shop, between the door and
    # the ends of the shelving. Everything inside is reached from here, so
    # a shopper never tries to cut diagonally through a gondola.
    SPINE_Z = 3.9
    # Aisle centre lines. The right-hand gap is left out on purpose: the
    # counter shares that x range, so walking down it would jam.
    LANES = (-3.0, 0.0)

    @property
    def queue_point(self):
        """Customer side of the counter - the door side, off the spine."""
        return self.origin + np.array([4.6, 0.0, 2.95], np.float32)

    @property
    def staff_point(self):
        """Where the cashier stands: behind the counter, facing the door."""
        return self.origin + np.array([4.6, 0.0, 0.95], np.float32)

    def spine_point(self, x):
        """Point on the front corridor at a given local x."""
        return self.origin + np.array([x, 0.0, self.SPINE_Z], np.float32)

    def browse_points(self):
        """Spots in the aisles where a shopper can stand and look."""
        pts = []
        for ax in self.LANES:
            for dz in (0.9, -1.1, -3.0, -3.5):
                pts.append(self.origin + np.array([ax, 0.0, dz], np.float32))
        return [p for p in pts if self.contains(p, margin=0.7)]

    def route_to(self, dest):
        """Waypoints from the doorway area to `dest`, via the front corridor.

        Straight-line steering strands a shopper against the side of a
        shelf, and full pathfinding is far more machinery than one shop
        needs. Two legs - along the corridor, then down the aisle - is
        enough for this floor plan.
        """
        dest = np.asarray(dest, np.float32)
        local_x = float(dest[0] - self.origin[0])
        return [self.spine_point(local_x), dest]

    def contains(self, pos, margin=0.0):
        """True if a world position is inside the shop floor."""
        p = np.asarray(pos, np.float32) - self.origin
        return (abs(float(p[0])) < self.W / 2.0 - margin
                and abs(float(p[2])) < self.D / 2.0 - margin)

    # --------------------------------------------------------- collision
    def colliders(self):
        """Solid parts of the building, as AABBs.

        The front wall is emitted as TWO boxes with a gap between them, so
        the doorway is genuinely open - no trigger volumes, no scripting,
        the player simply cannot walk through the glass but can walk
        through the hole.
        """
        ox, _, oz = self.origin
        hw, hd = self.W / 2.0, self.D / 2.0
        t, h = self.T, self.H
        out = []

        # back wall (-Z)
        out.append(AABB((ox, h / 2, oz - hd - t / 2), (self.W + t * 2, h, t)))
        # side walls
        out.append(AABB((ox - hw - t / 2, h / 2, oz), (t, h, self.D + t * 2)))
        out.append(AABB((ox + hw + t / 2, h / 2, oz), (t, h, self.D + t * 2)))

        # front wall (+Z), split around the doorway
        door_lo = self.DOOR_OFF - self.DOOR_W / 2.0
        door_hi = self.DOOR_OFF + self.DOOR_W / 2.0
        left_w = (door_lo + hw)
        if left_w > 0.01:
            out.append(AABB((ox - hw + left_w / 2, h / 2, oz + hd + t / 2),
                            (left_w, h, t)))
        right_w = (hw - door_hi)
        if right_w > 0.01:
            out.append(AABB((ox + hw - right_w / 2, h / 2, oz + hd + t / 2),
                            (right_w, h, t)))
        # lintel over the door, so you cannot jump through the top
        out.append(AABB((ox + self.DOOR_OFF, h - 0.55, oz + hd + t / 2),
                        (self.DOOR_W, 1.1, t)))

        # ---- interior furniture ---------------------------------------
        for (cx, cy, cz), (sx, sy, sz) in self._furniture_boxes():
            out.append(AABB((ox + cx, cy, oz + cz), (sx, sy, sz)))
        return out

    def _furniture_boxes(self):
        """((centre), (size)) for everything solid inside, store-local."""
        boxes = []
        # three aisles of shelving, running along Z
        for ax in (-4.4, -1.5, 1.4):
            boxes.append(((ax, 0.85, -1.1), (1.1, 1.7, 5.4)))
        # counter, right of the door as you walk in
        boxes.append(((4.6, 0.55, 1.9), (3.4, 1.1, 1.2)))
        # chiller cabinets along the back wall
        boxes.append(((-1.2, 1.05, -4.6), (7.6, 2.1, 0.9)))
        return boxes

    # -------------------------------------------------------------- draw
    def draw(self, renderer, meshes, textures, camera_pos, logo_tex=None):
        """Draw the store. The roof is skipped when the camera is inside."""
        box = meshes["box"]
        ox, oy, oz = self.origin
        hw, hd = self.W / 2.0, self.D / 2.0
        t, h = self.T, self.H
        wall_tex = textures.get("wall_panel")

        def d(mat, col, tex=None, unlit=False):
            renderer.draw(box, mat, col, texture=tex, unlit=unlit)

        def at(cx, cy, cz, sx, sy, sz):
            return (m.translate((ox + cx, oy + cy, oz + cz))
                    @ m.scale((sx, sy, sz)))

        # ---- shop floor ------------------------------------------------
        # Sits just proud of the street paving apron (whose top is 0.12)
        # so the interior reads as its own clean floor, not as tarmac.
        d(at(0, 0.08, 0, self.W, 0.16, self.D), FLOOR_IN,
          textures.get("concrete_floor"))

        # ---- walls -----------------------------------------------------
        d(at(0, h / 2, -hd - t / 2, self.W + t * 2, h, t), WALL, wall_tex)
        d(at(-hw - t / 2, h / 2, 0, t, h, self.D + t * 2), WALL, wall_tex)
        d(at(hw + t / 2, h / 2, 0, t, h, self.D + t * 2), WALL, wall_tex)

        # front wall: two piers, a lintel, and glazing in the left bay
        door_lo = self.DOOR_OFF - self.DOOR_W / 2.0
        door_hi = self.DOOR_OFF + self.DOOR_W / 2.0
        left_w = door_lo + hw
        right_w = hw - door_hi
        if left_w > 0.01:
            # low sill + glass + head, so the left bay reads as a shopfront
            d(at(-hw + left_w / 2, 0.35, hd + t / 2, left_w, 0.7, t),
              WALL, wall_tex)
            d(at(-hw + left_w / 2, h - 0.4, hd + t / 2, left_w, 0.8, t),
              WALL, wall_tex)
            d(at(-hw + left_w / 2, (h - 0.8 + 0.7) / 2 + 0.0,
                 hd + t / 2, left_w, h - 1.5, t * 0.35), GLASS)
            # mullions
            for i in range(1, 4):
                mx = -hw + left_w * (i / 4.0)
                d(at(mx, (h - 0.8 + 0.7) / 2, hd + t / 2, 0.10, h - 1.5,
                     t * 0.55), FRAME)
        if right_w > 0.01:
            d(at(hw - right_w / 2, h / 2, hd + t / 2, right_w, h, t),
              WALL, wall_tex)
        d(at(self.DOOR_OFF, h - 0.55, hd + t / 2, self.DOOR_W, 1.1, t),
          WALL, wall_tex)
        # door frame uprights
        for sx in (-1, 1):
            d(at(self.DOOR_OFF + sx * (self.DOOR_W / 2), (h - 1.1) / 2,
                 hd + t / 2, 0.14, h - 1.1, t * 1.05), FRAME)

        # brand band across the top of the facade
        d(at(0, h + 0.22, hd + t / 2, self.W + t * 2, 0.44, t * 1.1),
          WALL_TRIM)

        # ---- awning over the frontage ---------------------------------
        stripes = 9
        sw = (self.W + 0.6) / stripes
        for i in range(stripes):
            cx = -(self.W + 0.6) / 2 + sw * (i + 0.5)
            col = AWNING if i % 2 == 0 else AWNING_STRIPE
            d((m.translate((ox + cx, oy + h - 0.42, oz + hd + 0.95))
               @ m.rotate_x(-18.0) @ m.scale((sw, 0.09, 1.9))), col)
        for sx in (-1, 1):
            d(at(sx * (self.W / 2 - 0.2), h - 0.95, hd + 1.7, 0.09, 1.9,
                 0.09), FRAME)

        # ---- the sign --------------------------------------------------
        # Mounted clear ABOVE the awning and the brand band, on two posts,
        # so nothing overlaps the "OPEN 24 HOURS" ribbon.
        sign_w = 5.2
        sign_h = sign_w * 0.62
        sign_cy = h + 0.44 + sign_h / 2.0 + 0.35
        for sx in (-1, 1):
            d(at(sx * sign_w * 0.34, h + 0.40, hd + t + 0.02,
                 0.12, 0.80, 0.12), FRAME)
        if logo_tex is not None and "quad" in meshes:
            renderer.draw(
                meshes["quad"],
                m.translate((ox, oy + sign_cy, oz + hd + t + 0.06))
                @ m.scale((sign_w, sign_h, 1.0)),
                (1, 1, 1), texture=logo_tex, unlit=True)
        else:
            d(at(0, sign_cy, hd + t + 0.02, sign_w, sign_h, 0.10), WALL_TRIM)

        # ---- interior fittings ----------------------------------------
        self._draw_interior(d, at, meshes, renderer)

        # ---- roof, only from outside ----------------------------------
        # Drawn last and conditionally: inside a lightless box the ceiling
        # kills all readability, so it is simply omitted while the camera
        # is within the footprint.
        cam = np.asarray(camera_pos, np.float32)
        if not self.contains(cam, margin=-0.6):
            d(at(0, h + t / 2, 0, self.W + t * 2, t, self.D + t * 2),
              CEILING, wall_tex)
        else:
            # a thin soffit line so there is still a visual "lid" overhead
            d(at(0, h + t / 2, 0, self.W + t * 2, 0.04, self.D + t * 2),
              CEILING)

    def _draw_interior(self, d, at, meshes, renderer):
        """Shelves, stock, counter, chiller and ceiling lights."""
        # ---- shelving aisles ------------------------------------------
        for ai, ax in enumerate((-4.4, -1.5, 1.4)):
            # gondola body, slightly narrower than the collider so the
            # stock that sits on its faces is not swallowed by it
            d(at(ax, 0.85, -1.1, 0.86, 1.7, 5.4), SHELF)
            d(at(ax, 1.72, -1.1, 1.24, 0.08, 5.5), SHELF_TOP)
            # visible shelf decks on both faces
            for tier, ty in enumerate((0.36, 0.86, 1.34)):
                for sx in (-1, 1):
                    d(at(ax + sx * 0.40, ty, -1.1, 0.40, 0.05, 5.3),
                      SHELF_TOP)
            # stock: boxes standing ON the decks, proud of the shelf face
            for tier, ty in enumerate((0.36, 0.86, 1.34)):
                for j in range(9):
                    cz = -3.6 + j * 0.62
                    col = STOCK[(ai * 3 + tier + j) % len(STOCK)]
                    for sx in (-1, 1):
                        d(at(ax + sx * 0.44, ty + 0.20, cz,
                             0.30, 0.34, 0.42), col)

        # ---- counter ---------------------------------------------------
        d(at(4.6, 0.55, 1.9, 3.4, 1.1, 1.2), COUNTER)
        d(at(4.6, 1.13, 1.9, 3.6, 0.10, 1.4), COUNTER_TOP)
        # a till
        d(at(5.4, 1.34, 1.9, 0.55, 0.32, 0.45), FRAME)
        d(at(5.4, 1.52, 1.75, 0.50, 0.06, 0.30), (0.55, 0.75, 0.60))

        # ---- chillers along the back -----------------------------------
        # cabinet carcass sits BEHIND the glass; stock goes in the gap
        d(at(-1.2, 1.05, -4.78, 7.6, 2.1, 0.54), CHILLER)
        for i in range(4):
            cx = -4.4 + i * 2.1
            for tier in range(3):
                d(at(cx, 0.42 + tier * 0.55, -4.62,
                     1.6, 0.05, 0.62), SHELF_TOP)
                for j in range(4):
                    col = STOCK[(i + tier + j) % len(STOCK)]
                    d(at(cx - 0.6 + j * 0.4, 0.60 + tier * 0.55, -4.62,
                         0.26, 0.32, 0.42), col)
            # glass drawn last, in front, so the stock shows through it
            d(at(cx, 1.10, -4.34, 1.75, 1.75, 0.05), CHILLER_GLASS)

        # ---- ceiling strip lights --------------------------------------
        for lx in (-3.5, 0.0, 3.5):
            d(at(lx, self.H - 0.12, -0.8, 0.55, 0.08, 6.5), LIGHT,
              unlit=True)


class City:
    """The City map: ground plane, road, pavement and the store.

    Presents the same interface the Sandbox already expects from Room -
    `size`, `half`, `thickness`, `colliders()` - so NPC clamping and player
    collision work with no changes on their side.
    """

    NAME = "City (W.I.P.)"

    def __init__(self, width=110.0, height=24.0, depth=110.0,
                 thickness=1.0):
        self.size = np.array([width, height, depth], dtype=np.float32)
        self.half = self.size / 2.0
        self.thickness = thickness
        # Set back from the road, facing +Z toward the pavement.
        self.store = Store(origin=(-6.0, 0.0, -12.0))
        # Drop the player on the pavement in front of the shop, looking at
        # it, rather than at the world origin out in the middle of the road.
        self.player_spawn = (-2.9, 0.0, -2.0)
        # (centre z, depth) of the road, so anything that needs to put a
        # vehicle ON the tarmac - the spawn menu, the Jerk's getaway -
        # does not have to guess at geometry that lives down in build().
        self.road_centre = (8.0, 12.0)

    # --------------------------------------------------------- collision
    def colliders(self):
        w, h, d = self.size
        t = self.thickness
        hw, hd = w / 2.0, d / 2.0
        out = [
            AABB((0, -t / 2, 0), (w + t * 2, t, d + t * 2)),          # ground
            # invisible perimeter, so nobody walks off the edge of the map
            AABB((0, h / 2, -hd - t / 2), (w + t * 2, h, t)),
            AABB((0, h / 2, hd + t / 2), (w + t * 2, h, t)),
            AABB((-hw - t / 2, h / 2, 0), (t, h, d + t * 2)),
            AABB((hw + t / 2, h / 2, 0), (t, h, d + t * 2)),
        ]
        out += self.store.colliders()
        return out

    # -------------------------------------------------------------- draw
    def draw(self, renderer, meshes, textures, camera_pos, logo_tex=None):
        box = meshes["box"]
        w, _, d = self.size

        def d_(mat, col, tex=None, unlit=False):
            renderer.draw(box, mat, col, texture=tex, unlit=unlit)

        # ground
        d_(m.translate((0, -0.03, 0)) @ m.scale((w, 0.06, d)), GRASS)
        # road running along X
        d_(m.translate((0, 0.0, 8.0)) @ m.scale((w, 0.08, 12.0)), ROAD,
           textures.get("concrete_floor"))
        # centre line
        for i in range(int(w // 4)):
            cx = -w / 2 + 2.0 + i * 4.0
            d_(m.translate((cx, 0.05, 8.0)) @ m.scale((2.0, 0.02, 0.28)),
               ROAD_LINE)
        # pavement: runs from the kerb back past the store's front wall so
        # the shop sits on paving, not on grass
        s = self.store
        front_z = float(s.origin[2]) + s.D / 2.0 + s.T
        pave_far = front_z - 1.2          # tuck under the facade a little
        pave_near = 1.9                   # meets the kerb
        pave_d = pave_near - pave_far
        d_(m.translate((0, 0.06, (pave_near + pave_far) / 2.0))
           @ m.scale((w, 0.12, pave_d)), PAVEMENT,
           textures.get("concrete_floor"))
        # a paved apron under and around the store footprint
        d_(m.translate((float(s.origin[0]), 0.06, float(s.origin[2])))
           @ m.scale((s.W + 5.0, 0.12, s.D + 4.0)), PAVEMENT,
           textures.get("concrete_floor"))
        # kerb
        d_(m.translate((0, 0.10, 2.1)) @ m.scale((w, 0.20, 0.4)), KERB)

        # Authored roadside billboards: examples of the same detailed prop
        # available from the spawn menu, placed far enough from the road to
        # keep the pavement and sight lines clear.
        for pos, yaw, design in [
                ((18.0, 0.0, -7.0), -18.0, "billboard_city"),
                ((-28.0, 0.0, 15.5), 165.0, "billboard_simplymart")]:
            root = m.translate(pos) @ m.rotate_y(yaw)
            for mesh_key, local, colour, tex_key in propmodels.build_billboard(
                    (6.0, 4.4, 0.36), design):
                mesh = meshes.get(mesh_key, box)
                tex = textures.get(tex_key) if tex_key else None
                renderer.draw(mesh, root @ local, colour, texture=tex)

        self.store.draw(renderer, meshes, textures, camera_pos, logo_tex)
