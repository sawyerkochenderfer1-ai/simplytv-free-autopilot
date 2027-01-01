"""A text command line for the sandbox.

Press / or ` while playing to open the input bar at the bottom of the
screen; Enter runs the command, ESC drops it. While the bar is open it
swallows every key and click, so typing never swings the view, spawns
props or feeds the menus. `help` prints the command list.
"""

import pygame


class Console:
    BAR_H = 36

    def __init__(self, font):
        self.font = font
        self.open = False
        self.text = ""

    def handle_event(self, ev, on_run):
        """Consume everything; Enter runs the line, ESC cancels it."""
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                self.open = False
            elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                on_run(self.text.strip())
                self.open = False
            elif ev.key == pygame.K_BACKSPACE:
                self.text = self.text[:-1]
            elif ev.key == pygame.K_TAB:
                pass
            else:
                ch = ev.unicode or ""
                if ch.isprintable() and len(self.text) < 64:
                    self.text += ch
            return True
        if ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP,
                       pygame.MOUSEMOTION):
            return True
        return True

    def draw(self, surface, size):
        if not self.open:
            return
        w, h = size
        bar = pygame.Surface((w, self.BAR_H), pygame.SRCALPHA)
        bar.fill((10, 12, 16, 225))
        surface.blit(bar, (0, h - self.BAR_H))
        pygame.draw.line(surface, (96, 132, 190), (0, h - self.BAR_H),
                         (w, h - self.BAR_H))
        t = self.font.render("> " + self.text + "_", True, (232, 238, 248))
        surface.blit(t, (12, h - self.BAR_H + 9))
