"""In-game pause menu.

Pressing ESC in Sandbox used to dump you straight back to the main menu,
which meant there was no way to change anything without abandoning what you
had built. This is a proper pause: the world freezes, the mouse comes back,
and you get Resume / Settings / Exit.

It draws onto the HUD overlay surface rather than the display, because in
Sandbox the window is an OpenGL context and pygame cannot blit to it
directly. Everything here is plain 2D drawing into that surface, which the
overlay then uploads as a texture - so the pause menu costs one extra dirty
band and nothing else.

The settings page carries the graphics preset, the "ignored by NPCs" toggle
and a sound volume slider. Changes apply immediately and are written to
settings.json when the menu closes, so they survive a restart.
"""

import pygame

from .. import config
from ..settings import (LEVELS, MENU_STYLES, MENU_STYLE_LABELS,
                        FACE_STYLES, FACE_STYLE_LABELS, FACE_LEGACY_V1,
                        NPC_RIG_TYPES, NPC_RIG_LABELS, NPC_RIG_CURRENT,
                        NPC_RIG_LEGACY_V1)
from .sandbox import MAP_LABELS, MAP_ORDER, MAP_ROOM

PAGE_ROOT = "root"
PAGE_SETTINGS = "settings"
PAGE_LEGACY = "legacy"

# palette, kept close to the main menu so the two feel like one game
COL_PANEL = (14, 16, 22)
COL_EDGE = (96, 132, 190)
COL_TITLE = (238, 242, 250)
COL_TEXT = (214, 220, 232)
COL_DIM = (150, 158, 176)
COL_ACCENT = (255, 214, 92)
COL_BTN = (44, 66, 104)
COL_BTN_HOT = (68, 104, 160)
COL_TRACK = (40, 46, 60)


class Row:
    """One interactive line: a button, a toggle or a slider."""

    __slots__ = ("kind", "key", "label", "rect", "hot")

    def __init__(self, kind, key, label):
        self.kind = kind
        self.key = key
        self.label = label
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.hot = False


class PauseMenu:
    WIDTH = 560
    ROW_H = 46
    GAP = 10

    def __init__(self, size, font, font_small, font_tiny):
        self.size = size
        self.font = font
        self.font_small = font_small
        self.font_tiny = font_tiny

        self.open = False
        self.page = PAGE_ROOT
        self.rows = []
        self.mouse = (0, 0)
        self.dragging = None          # slider being dragged, if any
        self.result = None            # "resume" / "exit" for the caller
        self.restart_note = False     # preset needs a restart to fully apply

    # ------------------------------------------------------------ state
    def show(self):
        self.open = True
        self.page = PAGE_ROOT
        self.result = None
        self.dragging = None
        self.restart_note = False

    def hide(self):
        self.open = False
        self.dragging = None

    # ----------------------------------------------------------- layout
    def _layout(self, settings):
        """Rebuild the row list for the current page."""
        rows = []
        if self.page == PAGE_ROOT:
            rows.append(Row("button", "resume", "Resume"))
            rows.append(Row("button", "controls", "Controls"))
            rows.append(Row("button", "settings", "Settings"))
            rows.append(Row("button", "exit", "Exit to Main Menu"))
        elif self.page == PAGE_SETTINGS:
            rows.append(Row("cycle", "graphics", "Graphics"))
            rows.append(Row("cycle", "map", "Map"))
            rows.append(Row("toggle", "ignored", "Ignored by NPCs"))
            rows.append(Row("toggle", "violence", "Violence"))
            rows.append(Row("toggle", "invincibility", "Invincibility"))
            rows.append(Row("toggle", "infstamina", "Infinite Stamina"))
            rows.append(Row("toggle", "night", "Night"))
            rows.append(Row("slider", "volume", "Sound Volume"))
            rows.append(Row("button", "legacy", "Legacy"))
            rows.append(Row("button", "back", "Back"))
        else:
            rows.append(Row("cycle", "menu_style", "Menu style"))
            rows.append(Row("cycle", "face_style", "NPC face"))
            rows.append(Row("cycle", "npc_rig", "NPC rig"))
            rows.append(Row("button", "back_settings", "Back to Settings"))

        w, h = self.size
        total = len(rows) * self.ROW_H + (len(rows) - 1) * self.GAP
        top = (h - total) // 2 + 26
        x = (w - self.WIDTH) // 2
        for i, r in enumerate(rows):
            r.rect = pygame.Rect(x, top + i * (self.ROW_H + self.GAP),
                                 self.WIDTH, self.ROW_H)
            r.hot = r.rect.collidepoint(self.mouse)
        self.rows = rows
        return rows

    def _slider_track(self, rect):
        """The draggable part of a slider row."""
        return pygame.Rect(rect.x + 250, rect.centery - 5,
                           rect.width - 250 - 92, 10)

    # ----------------------------------------------------------- events
    def handle_event(self, ev, settings, sandbox):
        """Returns True if the event was consumed by the menu."""
        if not self.open:
            return False

        if ev.type == pygame.MOUSEMOTION:
            self.mouse = ev.pos
            if self.dragging is not None:
                self._drag(ev.pos, settings, sandbox)
            return True

        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            self.dragging = None
            return True

        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                if self.page == PAGE_LEGACY:
                    self.page = PAGE_SETTINGS
                elif self.page == PAGE_SETTINGS:
                    self.page = PAGE_ROOT
                else:
                    self.result = "resume"
                return True
            return True

        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            self.mouse = ev.pos
            for r in self._layout(settings):
                if not r.rect.collidepoint(ev.pos):
                    continue
                if r.kind == "slider":
                    self.dragging = r.key
                    self._drag(ev.pos, settings, sandbox)
                else:
                    self._activate(r, settings, sandbox)
                return True
            return True

        # swallow everything else so the world cannot be driven while paused
        return True

    def _activate(self, row, settings, sandbox):
        if row.key == "resume":
            self.result = "resume"
        elif row.key == "controls":
            # Hand off to the app: the sheet is a full layer above the pause
            # menu, so it cannot be a page of it.
            self.result = "controls"
        elif row.key == "settings":
            self.page = PAGE_SETTINGS
        elif row.key == "exit":
            self.result = "exit"
        elif row.key == "legacy":
            self.page = PAGE_LEGACY
        elif row.key == "back_settings":
            self.page = PAGE_SETTINGS
        elif row.key == "back":
            self.page = PAGE_ROOT
        elif row.key == "graphics":
            settings.cycle(1)
            settings.save()
            if sandbox is not None:
                sandbox.apply_graphics()
                self.restart_note = sandbox.graphics_needs_restart()
        elif row.key == "map":
            # Cycle to the next map and swap the world on the spot.
            # Sandbox.set_map rebuilds the room and its stock NPCs while
            # keeping meshes, textures and baked icons, so the switch is
            # near-instant and the pause menu stays open over the new map.
            if sandbox is not None and hasattr(sandbox, "set_map"):
                cur = getattr(sandbox, "map_name", MAP_ROOM)
                try:
                    idx = MAP_ORDER.index(cur)
                except ValueError:
                    idx = -1
                nxt = MAP_ORDER[(idx + 1) % len(MAP_ORDER)]
                sandbox.set_map(nxt)
                sandbox.notify(f"Map: {MAP_LABELS[nxt]}")
        elif row.key == "menu_style":
            cur = getattr(settings, "menu_style", MENU_STYLES[0])
            try:
                idx = MENU_STYLES.index(cur)
            except ValueError:
                idx = -1
            settings.menu_style = MENU_STYLES[(idx + 1) % len(MENU_STYLES)]
            settings.save()
            if sandbox is not None:
                sandbox.notify("Menu style: "
                               + MENU_STYLE_LABELS[settings.menu_style]
                               + " (next menu)")
        elif row.key == "face_style":
            cur = getattr(settings, "face_style", FACE_STYLES[0])
            try:
                idx = FACE_STYLES.index(cur)
            except ValueError:
                idx = -1
            settings.face_style = FACE_STYLES[(idx + 1) % len(FACE_STYLES)]
            if (settings.face_style != FACE_LEGACY_V1
                    and settings.npc_rig == NPC_RIG_LEGACY_V1):
                settings.npc_rig = NPC_RIG_CURRENT
            settings.save()
            if sandbox is not None:
                sandbox.notify("NPC face: "
                               + FACE_STYLE_LABELS[settings.face_style])
                if hasattr(sandbox, "refresh_spawn_icons"):
                    sandbox.refresh_spawn_icons()
        elif row.key == "npc_rig":
            cur = getattr(settings, "npc_rig", NPC_RIG_TYPES[0])
            try:
                idx = NPC_RIG_TYPES.index(cur)
            except ValueError:
                idx = -1
            settings.npc_rig = NPC_RIG_TYPES[(idx + 1) % len(NPC_RIG_TYPES)]
            if settings.npc_rig == NPC_RIG_LEGACY_V1:
                settings.face_style = FACE_LEGACY_V1
            settings.save()
            if sandbox is not None:
                sandbox.notify("NPC rig: "
                               + NPC_RIG_LABELS[settings.npc_rig])
                if hasattr(sandbox, "refresh_spawn_icons"):
                    sandbox.refresh_spawn_icons()
        elif row.key == "ignored":
            settings.ignored_by_npcs = not getattr(settings,
                                                   "ignored_by_npcs", False)
            settings.save()
        elif row.key == "violence":
            # Turning violence off has to take effect immediately, not at the
            # next spawn: any fight already in progress is broken up and the
            # combatants dusted off. Sandbox.set_violence does that.
            settings.violence = not getattr(settings, "violence", False)
            settings.save()
            if sandbox is not None and hasattr(sandbox, "set_violence"):
                sandbox.set_violence(settings.violence)
        elif row.key == "invincibility":
            settings.invincibility = not getattr(settings, "invincibility",
                                                 False)
            settings.save()
            if sandbox is not None:
                sandbox.notify("Invincibility "
                               + ("ON" if settings.invincibility else "OFF"))
        elif row.key == "night":
            settings.night = not getattr(settings, "night", False)
            settings.save()
            if sandbox is not None:
                sandbox.notify("Night " + ("ON" if settings.night else "OFF"))
        elif row.key == "infstamina":
            settings.infinite_stamina = not getattr(settings,
                                                    "infinite_stamina", False)
            settings.save()
            if sandbox is not None:
                sandbox.notify("Infinite stamina "
                               + ("ON" if settings.infinite_stamina
                                  else "OFF"))

    def _drag(self, pos, settings, sandbox):
        for r in self.rows:
            if r.key != self.dragging:
                continue
            track = self._slider_track(r.rect)
            t = (pos[0] - track.x) / max(1, track.width)
            settings.sound_volume = max(0.0, min(1.0, t))
            if sandbox is not None:
                sandbox.apply_volume()
            return

    # ------------------------------------------------------------- draw
    def draw(self, surface, settings, sandbox=None):
        if not self.open:
            return

        w, h = self.size
        rows = self._layout(settings)

        # dim the world behind the menu
        veil = pygame.Surface((w, h), pygame.SRCALPHA)
        veil.fill((6, 8, 12, 168))
        surface.blit(veil, (0, 0))

        # panel
        pad = 34
        first, last = rows[0].rect, rows[-1].rect
        panel = pygame.Rect(first.x - pad, first.y - 96,
                            self.WIDTH + pad * 2,
                            (last.bottom - first.y) + 96 + pad)
        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        pygame.draw.rect(box, (*COL_PANEL, 238), box.get_rect(),
                         border_radius=16)
        pygame.draw.rect(box, (*COL_EDGE, 150), box.get_rect(), width=1,
                         border_radius=16)
        surface.blit(box, panel.topleft)

        title = ("Paused" if self.page == PAGE_ROOT else
                 "Legacy" if self.page == PAGE_LEGACY else "Settings")
        t = self.font.render(title, True, COL_TITLE)
        surface.blit(t, t.get_rect(midtop=(w // 2, panel.y + 26)))
        rule = pygame.Surface((self.WIDTH, 2), pygame.SRCALPHA)
        rule.fill((*COL_ACCENT, 120))
        surface.blit(rule, (first.x, panel.y + 76))

        for r in rows:
            if r.kind == "button":
                self._draw_button(surface, r)
            elif r.kind == "cycle":
                if r.key == "map":
                    name = MAP_LABELS.get(
                        getattr(sandbox, "map_name", MAP_ROOM), "Unknown")
                    self._draw_value(surface, r, name)
                elif r.key == "menu_style":
                    self._draw_value(
                        surface, r,
                        MENU_STYLE_LABELS.get(settings.menu_style,
                                              str(settings.menu_style)))
                elif r.key == "face_style":
                    self._draw_value(
                        surface, r,
                        FACE_STYLE_LABELS.get(settings.face_style,
                                              str(settings.face_style)))
                elif r.key == "npc_rig":
                    self._draw_value(
                        surface, r,
                        NPC_RIG_LABELS.get(settings.npc_rig,
                                           str(settings.npc_rig)))
                else:
                    self._draw_value(surface, r, settings.level)
            elif r.kind == "toggle":
                # each toggle row reads the setting named by its own key
                attr = {"ignored": "ignored_by_npcs",
                        "violence": "violence"}.get(r.key, r.key)
                on = bool(getattr(settings, attr, False))
                self._draw_value(surface, r, "ON" if on else "OFF",
                                 accent=on)
            elif r.kind == "slider":
                self._draw_slider(surface, r, settings)

        hint = ("ESC resumes" if self.page == PAGE_ROOT
                else "ESC goes back")
        s = self.font_tiny.render(hint, True, COL_DIM)
        surface.blit(s, s.get_rect(midtop=(w // 2, panel.bottom + 10)))

        if self.page == PAGE_SETTINGS and self.restart_note:
            n = self.font_tiny.render(
                "Anti-aliasing and resolution scaling apply on restart",
                True, COL_ACCENT)
            surface.blit(n, n.get_rect(midtop=(w // 2, panel.bottom + 30)))

    def _draw_button(self, surface, row):
        col = COL_BTN_HOT if row.hot else COL_BTN
        surf = pygame.Surface(row.rect.size, pygame.SRCALPHA)
        pygame.draw.rect(surf, (*col, 226), surf.get_rect(), border_radius=10)
        pygame.draw.rect(surf, (*COL_EDGE, 170), surf.get_rect(), width=1,
                         border_radius=10)
        label = self.font_small.render(row.label, True, COL_TITLE)
        surf.blit(label, label.get_rect(center=surf.get_rect().center))
        surface.blit(surf, row.rect)

    def _draw_row_bg(self, surface, row):
        surf = pygame.Surface(row.rect.size, pygame.SRCALPHA)
        fill = (34, 40, 54, 210) if row.hot else (26, 30, 40, 190)
        pygame.draw.rect(surf, fill, surf.get_rect(), border_radius=10)
        pygame.draw.rect(surf, (*COL_EDGE, 90), surf.get_rect(), width=1,
                         border_radius=10)
        surface.blit(surf, row.rect)

    def _draw_value(self, surface, row, value, accent=False):
        self._draw_row_bg(surface, row)
        label = self.font_small.render(row.label, True, COL_TEXT)
        surface.blit(label, (row.rect.x + 22,
                             row.rect.centery - label.get_height() // 2))
        col = COL_ACCENT if accent or row.hot else COL_TITLE
        val = self.font_small.render(str(value), True, col)
        surface.blit(val, (row.rect.right - 22 - val.get_width(),
                           row.rect.centery - val.get_height() // 2))

    def _draw_slider(self, surface, row, settings):
        self._draw_row_bg(surface, row)
        label = self.font_small.render(row.label, True, COL_TEXT)
        surface.blit(label, (row.rect.x + 22,
                             row.rect.centery - label.get_height() // 2))

        track = self._slider_track(row.rect)
        v = settings.clamped_volume()
        pygame.draw.rect(surface, COL_TRACK, track, border_radius=5)
        filled = pygame.Rect(track.x, track.y, int(track.width * v),
                             track.height)
        pygame.draw.rect(surface, COL_ACCENT, filled, border_radius=5)

        knob = (track.x + int(track.width * v), track.centery)
        pygame.draw.circle(surface, (250, 250, 252), knob, 10)
        pygame.draw.circle(surface, COL_EDGE, knob, 10, 1)

        pct = self.font_small.render(f"{int(round(v * 100))}%", True,
                                     COL_TITLE)
        surface.blit(pct, (row.rect.right - 22 - pct.get_width(),
                           row.rect.centery - pct.get_height() // 2))
