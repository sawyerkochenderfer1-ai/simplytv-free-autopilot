"""The spawn menu: a mouse-driven, icon-based item browser.

Replaces the old two-column text list that could only be driven by Q/E and
the number row. This one is pointed at with the mouse, sorts items into
categories down the left, and shows each item as a picture of itself rather
than a name and a keystroke.

NPC portraits and real prop renders are prepared by spawnicons.py; Human
age choices are text-only. This module only lays items out and handles input.

The panel is drawn onto the HUD overlay surface, which is plain 2D pygame,
because in Sandbox the window is an OpenGL context and surfaces cannot be
blitted to it directly. Everything below is therefore ordinary surface
drawing; the overlay uploads the result.
"""

import pygame

# category id -> (label, sort order). "all" is synthesised, not stored on the
# items, and is listed first so there is always a flat A-Z view available.
CATEGORY_LABELS = [
    ("all", "All A-Z"),
    ("npc", "Characters"),
    ("prop", "Props"),
    ("weapon", "Weapons"),
    ("vehicle", "Vehicles"),
]

COL_PANEL = (14, 16, 22)
COL_EDGE = (96, 132, 190)
COL_TITLE = (240, 244, 252)
COL_TEXT = (206, 213, 227)
COL_DIM = (140, 148, 166)
COL_ACCENT = (255, 214, 92)
COL_TILE = (26, 30, 40)
COL_TILE_HOT = (44, 62, 92)
COL_TILE_SEL = (58, 96, 150)
COL_SIDE_HOT = (34, 40, 54)

# A few labels carry a parenthetical that is redundant once the item is
# sitting under a "Characters" tab with a picture of itself next to it.
DISPLAY_NAMES = {"human": "Human", "jerk": "Jerk", "crate": "Crate"}

AGE_CHOICES = (
    ("random", "Random age"),
    ("adult", "Adult"),
    ("teen", "Teen"),
    ("child", "Child"),
    ("toddler", "Toddler"),
)


CAT_TINT = {
    "npc": (255, 226, 132),
    "weapon": (245, 176, 160),
    "vehicle": (168, 220, 236),
    "prop": (206, 213, 227),
}


class SpawnMenu:
    PANEL_W = 880
    SIDE_W = 172
    TILE_W = 118
    TILE_H = 112
    PAD = 14
    HEAD_H = 58
    FOOT_H = 62
    # the rail needs this much room no matter how few items are showing
    MIN_BODY = len(CATEGORY_LABELS) * 42 + 16

    def __init__(self, items, fonts):
        self.items = items
        self.font_title, self.font, self.font_small = fonts
        self.open = False
        self.category = "all"
        self.mouse = (0, 0)
        self.icons = {}
        self.hover = None           # index into the visible list
        self._rects = []            # (rect, item_index) for the current view
        self._cat_rects = []        # (rect, category id)
        self._age_rects = []        # (rect, age choice) when Human is selected
        self.selected_idx = 0
        self.human_age_choice = "random"
        self.scroll = 0

    # ------------------------------------------------------------ data
    def name_of(self, idx):
        """The name shown on the tile - which is also what A-Z sorts on."""
        key, label, _ = self.items[idx]
        return DISPLAY_NAMES.get(key, label)

    def visible(self):
        """Item indices for the current category.

        "All A-Z" is a genuine alphabetical sort by label rather than the
        declaration order, so it is useful for finding something by name.
        Every other tab keeps the authored order, which groups related props.
        """
        if self.category == "all":
            # sort on the displayed name, so the order matches what is read
            return sorted(range(len(self.items)),
                          key=lambda i: self.name_of(i).lower())
        return [i for i, it in enumerate(self.items) if it[2] == self.category]

    def counts(self):
        out = {"all": len(self.items)}
        for _, _, cat in self.items:
            out[cat] = out.get(cat, 0) + 1
        return out

    # ---------------------------------------------------------- layout
    def _layout(self, size):
        """Place the panel, the rail and the tiles.

        The panel height follows the current category rather than being
        fixed, so a short tab like Vehicles does not leave half the box
        empty. It is clamped so it always fits the window and always leaves
        room for the category rail.
        """
        w, h = size
        grid_w = self.PANEL_W - self.SIDE_W - self.PAD
        per_row = max(1, (grid_w - self.PAD) // (self.TILE_W + self.PAD))
        n = len(self.visible())
        rows = max(1, (n + per_row - 1) // per_row)

        body = rows * (self.TILE_H + self.PAD) + self.PAD
        body = max(body, self.MIN_BODY)
        panel_h = self.HEAD_H + body + self.FOOT_H
        panel_h = min(panel_h, h - 80)
        self._panel_h = panel_h

        px = (w - self.PANEL_W) // 2
        py = (h - panel_h) // 2
        panel = pygame.Rect(px, py, self.PANEL_W, panel_h)

        self._cat_rects = []
        cy = panel.y + 62
        for cid, label in CATEGORY_LABELS:
            r = pygame.Rect(panel.x + 12, cy, self.SIDE_W - 20, 38)
            self._cat_rects.append((r, cid))
            cy += 42

        grid_x = panel.x + self.SIDE_W
        grid_y = panel.y + self.HEAD_H

        self._rects = []
        for k, idx in enumerate(self.visible()):
            c, r = k % per_row, k // per_row
            x = grid_x + self.PAD + c * (self.TILE_W + self.PAD)
            y = grid_y + self.PAD + r * (self.TILE_H + self.PAD) - self.scroll
            self._rects.append(
                (pygame.Rect(x, y, self.TILE_W, self.TILE_H), idx))

        self._age_rects = []
        if (0 <= self.selected_idx < len(self.items)
                and self.items[self.selected_idx][0] == "human"):
            age_x = grid_x + 112
            age_y = panel.bottom - self.FOOT_H + 12
            age_h, age_gap = 38, 4
            age_widths = {"random": 130, "adult": 76, "teen": 76,
                          "child": 76, "toddler": 100}
            for value, _label in AGE_CHOICES:
                age_w = age_widths[value]
                self._age_rects.append((
                    pygame.Rect(age_x, age_y, age_w, age_h), value))
                age_x += age_w + age_gap
        return panel, grid_x, grid_y, per_row

    def _max_scroll(self, size):
        panel, gx, gy, per_row = self._layout(size)
        n = len(self.visible())
        rows = (n + per_row - 1) // per_row
        content = rows * (self.TILE_H + self.PAD) + self.PAD
        view = panel.bottom - gy - self.FOOT_H
        return max(0, content - view)

    # ---------------------------------------------------------- events
    def handle_event(self, ev, size, on_pick):
        """Returns True if the menu consumed the event."""
        if not self.open:
            return False

        if ev.type == pygame.MOUSEMOTION:
            self.mouse = ev.pos
            return True

        if ev.type == pygame.MOUSEBUTTONDOWN:
            self.mouse = getattr(ev, "pos", self.mouse)
            if ev.button == 4:
                self.scroll = max(0, self.scroll - 48)
                return True
            if ev.button == 5:
                self.scroll = min(self._max_scroll(size), self.scroll + 48)
                return True
            if ev.button != 1:
                return True

            self._layout(size)
            for r, cid in self._cat_rects:
                if r.collidepoint(self.mouse):
                    if cid != self.category:
                        self.category = cid
                        self.scroll = 0
                    return True
            for r, age in self._age_rects:
                if r.collidepoint(self.mouse):
                    self.human_age_choice = age
                    return True
            panel, gx, gy, _ = self._layout(size)
            clip = pygame.Rect(gx, gy, self.PANEL_W - self.SIDE_W,
                               panel.bottom - gy - self.FOOT_H)
            for r, idx in self._rects:
                if r.collidepoint(self.mouse) and clip.colliderect(r):
                    self.selected_idx = idx
                    on_pick(idx)
                    return True
            # A left click outside the panel falls through: the sandbox
            # closes the menu on it, and the spawn is the next world click.
            return bool(panel.collidepoint(self.mouse))

        if ev.type == pygame.KEYDOWN:
            if ev.key in (pygame.K_TAB, pygame.K_ESCAPE):
                self.open = False
                return True
            # let the number row and Q/E fall through to the sandbox
            return False

        return True

    # ------------------------------------------------------------ draw
    def draw(self, surface, size, selected):
        if not self.open:
            return
        self.selected_idx = selected
        panel, gx, gy, per_row = self._layout(size)
        counts = self.counts()

        # dim the world so the menu reads as modal
        veil = pygame.Surface(size, pygame.SRCALPHA)
        veil.fill((6, 8, 12, 120))
        surface.blit(veil, (0, 0))

        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        pygame.draw.rect(box, (*COL_PANEL, 242), box.get_rect(),
                         border_radius=14)
        pygame.draw.rect(box, (*COL_EDGE, 150), box.get_rect(), width=1,
                         border_radius=14)
        surface.blit(box, panel.topleft)

        t = self.font_title.render("SPAWN", True, COL_TITLE)
        surface.blit(t, (panel.x + 20, panel.y + 18))
        hint = self.font_small.render(
            "click to select · Human age below · TAB or ESC to close",
            True, COL_DIM)
        surface.blit(hint, (panel.right - hint.get_width() - 20,
                            panel.y + 24))

        rule = pygame.Surface((panel.width - 40, 1), pygame.SRCALPHA)
        rule.fill((*COL_EDGE, 90))
        surface.blit(rule, (panel.x + 20, panel.y + 50))

        # ---- category rail --------------------------------------------
        for r, cid in self._cat_rects:
            label = dict(CATEGORY_LABELS)[cid]
            on = (cid == self.category)
            hot = r.collidepoint(self.mouse)
            if on or hot:
                chip = pygame.Surface(r.size, pygame.SRCALPHA)
                chip.fill((0, 0, 0, 0))
                pygame.draw.rect(chip, (*(COL_TILE_SEL if on
                                          else COL_SIDE_HOT), 235),
                                 chip.get_rect(), border_radius=8)
                surface.blit(chip, r.topleft)
            if on:
                bar = pygame.Surface((3, r.height - 12), pygame.SRCALPHA)
                bar.fill(COL_ACCENT)
                surface.blit(bar, (r.x + 3, r.y + 6))
            col = COL_TITLE if on else (COL_TEXT if hot else COL_DIM)
            s = self.font.render(label, True, col)
            surface.blit(s, (r.x + 14, r.centery - s.get_height() // 2))
            n = self.font_small.render(str(counts.get(cid, 0)), True,
                                       COL_ACCENT if on else COL_DIM)
            surface.blit(n, (r.right - n.get_width() - 10,
                             r.centery - n.get_height() // 2))

        sep = pygame.Surface((1, panel.height - self.HEAD_H - 16),
                             pygame.SRCALPHA)
        sep.fill((*COL_EDGE, 70))
        surface.blit(sep, (panel.x + self.SIDE_W - 4, panel.y + self.HEAD_H))

        # ---- item grid -------------------------------------------------
        clip = pygame.Rect(gx, gy, self.PANEL_W - self.SIDE_W,
                           panel.bottom - gy - self.FOOT_H)
        old_clip = surface.get_clip()
        surface.set_clip(clip)

        self.hover = None
        for r, idx in self._rects:
            if not clip.colliderect(r):
                continue
            key, label, cat = self.items[idx]
            hot = r.collidepoint(self.mouse) and clip.collidepoint(self.mouse)
            sel = (idx == selected)
            if hot:
                self.hover = idx

            fill = COL_TILE_SEL if sel else (COL_TILE_HOT if hot else COL_TILE)
            tile = pygame.Surface(r.size, pygame.SRCALPHA)
            pygame.draw.rect(tile, (*fill, 240), tile.get_rect(),
                             border_radius=10)
            edge = COL_ACCENT if sel else (COL_EDGE if hot else (60, 68, 84))
            pygame.draw.rect(tile, (*edge, 220 if (sel or hot) else 120),
                             tile.get_rect(), width=2 if sel else 1,
                             border_radius=10)
            surface.blit(tile, r.topleft)

            icon = self.icons.get(key)
            if icon is not None:
                iw = self.TILE_H - 32
                sc = pygame.transform.smoothscale(icon, (iw, iw))
                surface.blit(sc, (r.centerx - iw // 2, r.y + 5))
            else:
                ph = self.font.render("?", True, COL_DIM)
                surface.blit(ph, (r.centerx - ph.get_width() // 2,
                                  r.y + 28))

            # name, shrunk to fit the tile
            name = self.name_of(idx)
            s = self.font_small.render(name, True,
                                       COL_TITLE if (sel or hot) else COL_TEXT)
            while s.get_width() > r.width - 10 and len(name) > 4:
                name = name[:-1]
                s = self.font_small.render(name + "…", True,
                                           COL_TITLE if (sel or hot)
                                           else COL_TEXT)
            surface.blit(s, (r.centerx - s.get_width() // 2,
                             r.bottom - s.get_height() - 5))

            if self.category == "all":
                dot = CAT_TINT.get(cat, COL_DIM)
                pygame.draw.circle(surface, dot, (r.right - 9, r.y + 9), 3)

        surface.set_clip(old_clip)

        # ---- scrollbar --------------------------------------------------
        mx = self._max_scroll(size)
        if mx > 0:
            track = pygame.Rect(panel.right - 9, gy + 6, 4,
                                clip.height - 12)
            pygame.draw.rect(surface, (40, 46, 60), track, border_radius=2)
            frac = clip.height / float(clip.height + mx)
            kh = max(24, int(track.height * frac))
            ky = track.y + int((track.height - kh) *
                               (self.scroll / float(mx)))
            pygame.draw.rect(surface, COL_EDGE,
                             pygame.Rect(track.x, ky, 4, kh), border_radius=2)

        # ---- footer: selected item or Human age picker -----------------
        footer_top = panel.bottom - self.FOOT_H
        pygame.draw.line(surface, (96, 132, 190, 70),
                         (panel.x + self.SIDE_W + 8, footer_top),
                         (panel.right - 14, footer_top), 1)
        if self._age_rects:
            title = self.font_small.render("Human age:", True, COL_ACCENT)
            surface.blit(title, (panel.x + self.SIDE_W + 10,
                                 footer_top + self.FOOT_H // 2
                                 - title.get_height() // 2))
            labels = dict(AGE_CHOICES)
            for rect, age in self._age_rects:
                active = age == self.human_age_choice
                fill = COL_TILE_SEL if active else (30, 35, 46)
                edge = COL_ACCENT if active else (60, 68, 84)
                pill = pygame.Surface(rect.size, pygame.SRCALPHA)
                pygame.draw.rect(pill, (*fill, 245), pill.get_rect(),
                                 border_radius=7)
                pygame.draw.rect(pill, (*edge, 220), pill.get_rect(),
                                 width=1, border_radius=7)
                label = self.font_small.render(
                    labels[age], True, COL_TITLE if active else COL_TEXT)
                pill.blit(label, label.get_rect(center=pill.get_rect().center))
                surface.blit(pill, rect.topleft)
        else:
            cur = (self.name_of(selected)
                   if 0 <= selected < len(self.items) else "-")
            shown = self.name_of(self.hover) if self.hover is not None else cur
            f = self.font_small.render(
                f"selected: {cur}" if self.hover is None else f"{shown}",
                True, COL_ACCENT if self.hover is not None else COL_DIM)
            surface.blit(f, (panel.x + self.SIDE_W + 8,
                             footer_top + self.FOOT_H // 2
                             - f.get_height() // 2))

    # --------------------------------------------------------- pointer
    def draw_cursor(self, surface):
        """A soft pointer, since the hardware cursor stays hidden in GL."""
        if not self.open:
            return
        x, y = self.mouse
        pygame.draw.polygon(surface, (12, 14, 20),
                            [(x, y), (x, y + 17), (x + 5, y + 13),
                             (x + 9, y + 20), (x + 12, y + 18),
                             (x + 8, y + 12), (x + 14, y + 12)])
        pygame.draw.polygon(surface, (245, 248, 255),
                            [(x + 1, y + 2), (x + 1, y + 14), (x + 5, y + 11),
                             (x + 8, y + 17), (x + 10, y + 16),
                             (x + 7, y + 10), (x + 11, y + 10)])
