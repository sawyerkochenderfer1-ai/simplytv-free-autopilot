"""The Controls menu: one page per context, and a picture of a pad.

WHY THIS EXISTS
---------------
Beta 20261125-01 printed the driving keys along the bottom of the HUD, every
frame, forever. That is fine for a prototype and wrong for a game: the
controls should be there when you want them and gone when you do not, and
"which button locks the door" should not require squinting at a line of text
under your own speedometer.

So the HUD keeps only what changes moment to moment - speed, gear, revs,
where the next Jerk is coming from - and everything static moved here: three
pages of keys and pad buttons, laid out from the same `bindings` table the
input layer reads.

The pad illustration is the user's own artwork, used where a picture of a
controller is genuinely more useful than a list: the ladder of buttons at the
bottom right is drawn FROM the bindings, so the diagram can never disagree
with the sheet above it.
"""

import pygame

from ..controls import BINDINGS, PAGES, PAD_GLYPH, PAD_NAME
from .. import config

COL_PANEL = (12, 14, 20)
COL_EDGE = (92, 128, 186)
COL_TITLE = (240, 244, 252)
COL_TEXT = (206, 212, 226)
COL_DIM = (138, 146, 164)
COL_ACCENT = (255, 214, 92)
COL_KEY = (52, 58, 74)
COL_KEY_EDGE = (120, 128, 148)
COL_PAD = (60, 96, 150)
COL_PAD_EDGE = (130, 168, 220)


def _load_pad_art(size):
    """The user's controller illustration, scaled to fit."""
    path = config.ASSETS / "xbox_controller.png"
    try:
        art = pygame.image.load(str(path)).convert_alpha()
    except Exception:
        return None
    w, h = art.get_size()
    scale = min(size[0] / w, size[1] / h)
    if scale <= 0:
        return None
    return pygame.transform.smoothscale(
        art, (max(1, int(w * scale)), max(1, int(h * scale))))


class ControlsMenu:
    """Full-screen sheet: a tab per page, a list per tab, a pad beside it."""

    PAD_BOX = (352, 300)     # the illustration's area in the panel

    def __init__(self, size, font, font_small, font_tiny):
        self.size = size
        self.font = font
        self.font_small = font_small
        self.font_tiny = font_tiny
        self.open = False
        self.page = 0
        self.mouse = (0, 0)
        self._tabs = []
        self._art = None
        self._art_size = None
        self.scroll = 0.0

    # ------------------------------------------------------------------
    def show(self, page=None):
        self.open = True
        if page is not None:
            self.page = max(0, min(len(PAGES) - 1, page))

    def hide(self):
        self.open = False

    # ------------------------------------------------------------------
    def handle_event(self, ev, sandbox=None):
        if not self.open:
            return False
        if ev.type == pygame.KEYDOWN:
            if ev.key in (pygame.K_ESCAPE, pygame.K_F1, pygame.K_RETURN):
                self.open = False
                return True
            if ev.key in (pygame.K_LEFT, pygame.K_a):
                self.page = (self.page - 1) % len(PAGES)
                return True
            if ev.key in (pygame.K_RIGHT, pygame.K_d):
                self.page = (self.page + 1) % len(PAGES)
                return True
            if ev.key == pygame.K_1:
                self.page = 0
                return True
            if ev.key == pygame.K_2:
                self.page = min(1, len(PAGES) - 1)
                return True
            if ev.key == pygame.K_3:
                self.page = min(2, len(PAGES) - 1)
                return True
            return True
        if ev.type == pygame.MOUSEMOTION:
            self.mouse = ev.pos
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            self.mouse = ev.pos
            for idx, rect in self._tabs:
                if rect.collidepoint(ev.pos):
                    self.page = idx
                    return True
            return True
        return True

    # ------------------------------------------------------------------
    def _layout(self):
        w, h = self.size
        panel_w = min(1120, w - 96)
        panel_h = min(600, h - 96)
        panel = pygame.Rect((w - panel_w) // 2, (h - panel_h) // 2,
                           panel_w, panel_h)
        return panel

    def _tab_rects(self, panel):
        rects = []
        x = panel.x + 30
        y = panel.y + 74
        for i, name in enumerate(PAGES):
            label = f"{i + 1}. {name}"
            tw = self.font_small.size(label)[0] + 34
            rects.append((i, pygame.Rect(x, y, tw, 34)))
            x += tw + 10
        self._tabs = rects
        return rects

    # ------------------------------------------------------------------
    def draw(self, surface, pad=None):
        if not self.open:
            return
        w, h = self.size
        veil = pygame.Surface((w, h), pygame.SRCALPHA)
        veil.fill((5, 7, 11, 216))
        surface.blit(veil, (0, 0))

        panel = self._layout()
        box = pygame.Surface(panel.size, pygame.SRCALPHA)
        pygame.draw.rect(box, (*COL_PANEL, 246), box.get_rect(),
                         border_radius=18)
        pygame.draw.rect(box, (*COL_EDGE, 150), box.get_rect(), width=1,
                         border_radius=18)
        surface.blit(box, panel.topleft)

        title = self.font.render("Controls", True, COL_TITLE)
        surface.blit(title, (panel.x + 30, panel.y + 22))
        sub = self.font_tiny.render(
            "F1 or ESC closes   -   left / right changes page", True, COL_DIM)
        surface.blit(sub, (panel.x + 34 + title.get_width() + 18,
                           panel.y + 32))

        for i, rect in self._tab_rects(panel):
            hot = rect.collidepoint(self.mouse)
            active = (i == self.page)
            fill = (58, 88, 138) if active else (
                (40, 46, 60) if hot else (28, 32, 42))
            surf = pygame.Surface(rect.size, pygame.SRCALPHA)
            pygame.draw.rect(surf, (*fill, 232), surf.get_rect(),
                             border_radius=8)
            if active:
                pygame.draw.rect(surf, (*COL_ACCENT, 180), surf.get_rect(),
                                 width=1, border_radius=8)
            surface.blit(surf, rect)
            col = COL_TITLE if active else COL_TEXT
            lab = self.font_small.render(f"{i + 1}. {PAGES[i]}", True, col)
            surface.blit(lab, lab.get_rect(center=rect.center))

        # ---- the sheet -------------------------------------------------
        page = PAGES[self.page]
        rows = [b for b in BINDINGS if b.page == page]
        list_x = panel.x + 30
        list_w = panel.width - 30 - self.PAD_BOX[0] - 56
        y = panel.y + 132
        row_h = 38
        surface.blit(self.font_tiny.render("KEYBOARD", True, COL_DIM),
                     (list_x, y - 20))
        surface.blit(self.font_tiny.render("XBOX PAD", True, COL_DIM),
                     (list_x + list_w - 74, y - 20))
        for b in rows:
            if y + row_h > panel.bottom - 76:
                break
            row = pygame.Rect(list_x, y, list_w, row_h - 4)
            bg = pygame.Surface(row.size, pygame.SRCALPHA)
            pygame.draw.rect(bg, (22, 26, 34, 190), bg.get_rect(),
                             border_radius=7)
            surface.blit(bg, row)

            # ---- label, and the note under it ---------------------------
            # The note goes BELOW the label, not beside it. Beside it was
            # the obvious layout and it collided with the keycaps on every
            # row whose label was more than a few characters long, because
            # a note and a key column are competing for the same pixels.
            lab = self.font_small.render(b.label, True, COL_TEXT)
            surface.blit(lab, (row.x + 12, row.y + 3))
            if b.note:
                note = self.font_tiny.render(b.note, True, COL_DIM)
                surface.blit(note, (row.x + 12, row.y + 21))

            # ---- key column --------------------------------------------
            kx = row.right - 176
            if b.keys:
                txt = self.font_tiny.render(b.key_text, True, COL_TITLE)
                cap = pygame.Rect(kx - txt.get_width() - 14,
                                  row.centery - 11,
                                  txt.get_width() + 14, 22)
                cap = cap.clamp(row)
                cap_s = pygame.Surface(cap.size, pygame.SRCALPHA)
                pygame.draw.rect(cap_s, (*COL_KEY, 245), cap_s.get_rect(),
                                 border_radius=4)
                pygame.draw.rect(cap_s, (*COL_KEY_EDGE, 200), cap_s.get_rect(),
                                 width=1, border_radius=4)
                surface.blit(cap_s, cap)
                surface.blit(txt, txt.get_rect(center=cap.center))

            # ---- pad column --------------------------------------------
            gx = row.right - 74
            for name in b.pad:
                self._draw_glyph(surface, name, gx, row.centery)
                gx += 46
            y += row_h

        self._draw_pad_panel(surface, panel, pad)

        foot = self.font_tiny.render(
            "Keyboard and pad both work at the same time - whatever you touch "
            "last is what drives.", True, COL_DIM)
        surface.blit(foot, (panel.x + 30, panel.bottom - 40))

    # ------------------------------------------------------------------
    def _draw_glyph(self, surface, name, x, cy):
        """One pad button, coloured the way an Xbox pad colours it."""
        label, colour = PAD_GLYPH.get(name, (name, (0.6, 0.6, 0.6)))
        col = tuple(int(c * 255) for c in colour)
        size = 34 if len(label) <= 2 else 46
        rect = pygame.Rect(x, cy - 14, size, 28)
        surf = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.ellipse(surf, (*col, 255), surf.get_rect())
        pygame.draw.ellipse(surf, (24, 26, 32, 220), surf.get_rect(),
                            width=2)
        surface.blit(surf, rect)
        txt = self.font_tiny.render(label, True, (250, 250, 252))
        surface.blit(txt, txt.get_rect(center=rect.center))

    # ------------------------------------------------------------------
    def _draw_pad_panel(self, surface, panel, pad):
        """The controller illustration, plus a live 'connected' lamp."""
        pw, ph = self.PAD_BOX
        box = pygame.Rect(panel.right - pw - 30, panel.y + 136, pw, ph)
        card = pygame.Surface(box.size, pygame.SRCALPHA)
        pygame.draw.rect(card, (18, 21, 28, 210), card.get_rect(),
                         border_radius=12)
        pygame.draw.rect(card, (*COL_EDGE, 110), card.get_rect(), width=1,
                         border_radius=12)
        surface.blit(card, box.topleft)

        if self._art is None or self._art_size != box.size:
            self._art = _load_pad_art((box.width - 24, box.height - 78))
            self._art_size = box.size
        if self._art is not None:
            surface.blit(self._art, self._art.get_rect(
                midtop=(box.centerx, box.y + 10)))

        name = self.font_small.render(PAD_NAME, True, COL_TITLE)
        surface.blit(name, name.get_rect(midtop=(box.centerx,
                                                 box.bottom - 62)))
        connected = bool(pad is not None and pad.state.connected)
        lamp = (0.35, 0.86, 0.45) if connected else (0.85, 0.55, 0.20)
        dot = (int(lamp[0] * 255), int(lamp[1] * 255), int(lamp[2] * 255))
        pygame.draw.circle(surface, dot, (box.centerx - 44,
                                          box.bottom - 36), 6)
        status = ("Connected - " + (pad.state.name or "controller")
                  if connected else "Not connected - plug one in any time")
        st = self.font_tiny.render(status, True, COL_TEXT if connected
                                   else COL_DIM)
        surface.blit(st, (box.centerx - 32, box.bottom - 44))
