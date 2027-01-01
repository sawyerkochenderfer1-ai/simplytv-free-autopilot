"""Small UI helpers: fonts, pulsing prompt text, and menu buttons."""

import math

import pygame

from . import config


def load_font(size, bold=True):
    """Load the UI typeface: Poppins, a clean geometric sans.

    The font is bundled in assets/fonts/ so the UI looks identical on every
    machine rather than depending on whatever happens to be installed.

    Fall back order if the bundled file is ever missing:
      1. bundled Poppins (SemiBold for headings, Regular for body)
      2. a modern sans installed on the system - explicitly NOT Arial
      3. pygame's built-in default
    """
    if not pygame.font.get_init():
        pygame.font.init()

    weight = "SemiBold" if bold else "Regular"
    bundled = config.FONT_DIR / f"Poppins-{weight}.ttf"
    if bundled.exists():
        try:
            return pygame.font.Font(str(bundled), size)
        except (OSError, pygame.error):
            pass

    for name in ("poppins", "montserrat", "inter", "notosans",
                 "segoeui", "roboto", "dejavusans"):
        path = pygame.font.match_font(name, bold=bold)
        if path:
            try:
                return pygame.font.Font(path, size)
            except (OSError, pygame.error):
                continue

    return pygame.font.Font(None, size)


def render_tracked(text, font, colour, tracking=0):
    """Render text with extra letter-spacing.

    Wide tracking on short uppercase labels is a staple of modern game UI and
    stops "PRESS ANY KEY TO CONTINUE" from looking cramped.
    """
    if tracking <= 0:
        return font.render(text, True, colour)

    glyphs = [font.render(ch, True, colour) for ch in text]
    width = sum(g.get_width() for g in glyphs) + tracking * (len(glyphs) - 1)
    height = font.get_height()
    surf = pygame.Surface((max(1, width), height), pygame.SRCALPHA)
    x = 0
    for g in glyphs:
        surf.blit(g, (x, 0))
        x += g.get_width() + tracking
    return surf


def render_text(text, font, colour, shadow=(0, 0, 0, 170), offset=2,
                tracking=0):
    """Text with a soft drop shadow so it stays readable on any background."""
    base = render_tracked(text, font, colour, tracking)
    if shadow is None:
        return base
    surf = pygame.Surface(
        (base.get_width() + offset, base.get_height() + offset), pygame.SRCALPHA)
    sh = render_tracked(text, font, shadow[:3], tracking)
    sh.set_alpha(shadow[3] if len(shadow) > 3 else 255)
    surf.blit(sh, (offset, offset))
    surf.blit(base, (0, 0))
    return surf


class PulsePrompt:
    """"PRESS ANY KEY TO CONTINUE" - gently breathing opacity."""

    def __init__(self, text, font, tracking=4):
        self.surface = render_text(text, font, config.COL_TEXT,
                                   tracking=tracking)
        self.t = 0.0

    def update(self, dt):
        self.t += dt

    def draw(self, screen, center):
        # ease between ~45% and 100% opacity
        a = 0.5 + 0.5 * math.sin(self.t * 2.6)
        alpha = int(115 + 140 * a)
        surf = self.surface.copy()
        surf.set_alpha(alpha)
        screen.blit(surf, surf.get_rect(center=center))


class Button:
    """A menu button.

    `enabled` is False for now: Story and Sandbox are shown greyed out and
    ignore all input until the modes actually exist.
    """

    def __init__(self, label, font, size=(300, 74), enabled=False):
        self.label = label
        self.font = font
        self.size = size
        self.enabled = enabled
        self.rect = pygame.Rect(0, 0, *size)

    def draw(self, screen, center, alpha=255):
        self.rect = pygame.Rect(0, 0, *self.size)
        self.rect.center = center

        surf = pygame.Surface(self.size, pygame.SRCALPHA)
        r = surf.get_rect()

        if self.enabled:
            fill, edge, text_col = (58, 96, 150), (128, 176, 236), config.COL_TEXT
        else:
            fill = config.COL_DISABLED_FILL
            edge = config.COL_DISABLED_EDGE
            text_col = config.COL_DISABLED_TEXT

        radius = 10
        pygame.draw.rect(surf, (*fill, 188), r, border_radius=radius)
        pygame.draw.rect(surf, (*edge, 210), r, width=1, border_radius=radius)

        label = render_tracked(self.label, self.font, text_col, tracking=1)
        surf.blit(label, label.get_rect(center=r.center))

        if not self.enabled:
            # darken to reinforce "not available yet".
            # Plain alpha blit: BLEND_RGBA_ADD would *brighten* the button.
            veil = pygame.Surface(self.size, pygame.SRCALPHA)
            pygame.draw.rect(veil, (10, 11, 14, 96),
                             veil.get_rect(), border_radius=radius)
            surf.blit(veil, (0, 0))

        if alpha < 255:
            surf.set_alpha(alpha)
        screen.blit(surf, self.rect)

    def handle_click(self, pos):
        """Disabled buttons swallow the click and do nothing."""
        if not self.enabled:
            return False
        return self.rect.collidepoint(pos)
