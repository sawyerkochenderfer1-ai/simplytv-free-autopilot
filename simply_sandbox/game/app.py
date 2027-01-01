"""Simply Sandbox - application shell and state machine.

Flow
----
    LOADING  -> assets are loaded on a worker thread.
                The splash screen is shown ONLY if loading is slow enough to
                need it (see config.SPLASH_THRESHOLD).

    INTRO    -> intro.mp4 plays. The menu music starts here and keeps playing
                into the menu. Click anywhere to skip.

    MENU     -> the title IS the menu: the logo sign drops in on its
                chains with "BREAK THE SIGN" under it. One barrel later
                it snaps in half and the hanging menu signs are revealed
                behind it - Story (disabled), Sandbox, Graphics.

    MAPSELECT-> picking Sandbox lands here first: choose the Gray Walled
                Room (the default) or the City before the world loads.

    SANDBOX  -> the 3D game. The window is recreated with an OpenGL context
                and the music stops. The map can also be swapped at any
                time from the pause menu's settings page.
"""

import threading
import time

import pygame

from . import config
from .audio import MusicPlayer
from .background import build_background
from .settings import (LEVELS, MENU_2D, MENU_3D, MENU_STYLES,
                       MENU_STYLE_LABELS, FACE_STYLES, FACE_STYLE_LABELS,
                       NPC_RIG_TYPES, NPC_RIG_LABELS,
                       FACE_LEGACY_V1, NPC_RIG_CURRENT,
                       NPC_RIG_LEGACY_V1, GraphicsSettings)
from .ui import Button, load_font, render_text
from .video import VideoPlayer

LOADING, INTRO, MENU, SETTINGS, MAPSELECT, SANDBOX = (
    "loading", "intro", "menu", "settings", "mapselect", "sandbox")


class AssetLoader:
    """Loads assets on a background thread so the splash can animate."""

    def __init__(self, screen_size):
        self.screen_size = screen_size
        self.done = False
        self.logo = None
        self.background = None
        self.error = None
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        try:
            if config.LOADING_SIMULATION_SECONDS > 0:
                time.sleep(config.LOADING_SIMULATION_SECONDS)

            self.background = build_background(self.screen_size)

            if config.LOGO_FILE.exists():
                logo = pygame.image.load(str(config.LOGO_FILE)).convert_alpha()
                sw, _ = self.screen_size
                target = int(sw * 0.62)
                scale = target / logo.get_width()
                self.logo = pygame.transform.smoothscale(
                    logo, (target, max(1, int(logo.get_height() * scale))))
        except Exception as exc:                       # pragma: no cover
            self.error = exc
        finally:
            self.done = True


class Game:
    def __init__(self):
        pygame.init()
        self.music = MusicPlayer()
        self.music.init()

        self.settings = GraphicsSettings.load()

        self.screen = pygame.display.set_mode(config.WINDOW_SIZE)
        pygame.display.set_caption(config.WINDOW_TITLE)
        self.gl_mode = False
        self.clock = pygame.time.Clock()
        self.size = self.screen.get_size()

        self.font_title = load_font(30)
        self.font_button = load_font(25)
        self.font_small = load_font(19, bold=False)
        self.font_tiny = load_font(16, bold=False)

        self.state = LOADING
        self.running = True

        self.loader = AssetLoader(self.size)
        self.loader.start()
        self.load_started = time.perf_counter()
        self.splash_image = None
        self.splash_shown_at = None
        self.splash_alpha = 0.0
        self.splash_fading_out = False

        self.logo = None
        self.background = None
        self.video = None
        self.sandbox = None
        self.pause = None   # built with the sandbox, needs the GL-mode size
        self.pad = None     # GamePad, created on the first sandbox entry
        self.controls = None

        self.buttons = [
            Button("Story", self.font_button, enabled=False),
            Button("Sandbox", self.font_button, enabled=True),
            Button("Graphics", self.font_button, enabled=True),
        ]
        self.menu_fade = 0.0
        # Classic-menu easter egg: five direct logo clicks reveal the game's
        # March 2026 prototype identity for the rest of this session.
        self.classic_logo_clicks = 0
        self.blood_n_gutz = False
        self._blood_logo = None

        # 3D menu. Built lazily the first time the menu is shown, and only
        # if a GL context could be created; menu_3d_failed latches so a
        # driver that cannot do it is not retried every frame.
        self.menu3d = None
        self.menu_overlay = None
        self.menu_renderer = None
        self.menu_3d_failed = False
        self.menu_hover = -1

        # Map-select page. The tiny preview thumbnails are plain pygame
        # drawing, built once and cached.
        self._thumb_cache = {}

    # ------------------------------------------------------------------ #
    #  splash / loading
    # ------------------------------------------------------------------ #
    def _maybe_show_splash(self):
        if self.splash_shown_at is not None:
            return
        if time.perf_counter() - self.load_started < config.SPLASH_THRESHOLD:
            return
        if config.SPLASH_FILE.exists():
            img = pygame.image.load(str(config.SPLASH_FILE)).convert()
            self.splash_image = pygame.transform.smoothscale(img, self.size)
        self.splash_shown_at = time.perf_counter()

    def _splash_can_close(self):
        if self.splash_shown_at is None:
            return True
        return (time.perf_counter() - self.splash_shown_at) >= config.SPLASH_MIN_TIME

    def update_loading(self, dt):
        self._maybe_show_splash()
        if self.splash_image is not None:
            if not self.splash_fading_out:
                self.splash_alpha = min(1.0, self.splash_alpha + dt / config.SPLASH_FADE)
            else:
                self.splash_alpha = max(0.0, self.splash_alpha - dt / config.SPLASH_FADE)

        if self.loader.done and self._splash_can_close():
            if self.splash_image is None:
                self._finish_loading()
            else:
                self.splash_fading_out = True
                if self.splash_alpha <= 0.0:
                    self._finish_loading()

    def _finish_loading(self):
        self.logo = self.loader.logo
        self.background = self.loader.background or build_background(self.size)
        self.enter_intro()

    def draw_loading(self):
        self.screen.fill((0, 0, 0))
        if self.splash_image is not None and self.splash_alpha > 0:
            img = self.splash_image.copy()
            img.set_alpha(int(255 * self.splash_alpha))
            self.screen.blit(img, (0, 0))

    # ------------------------------------------------------------------ #
    #  intro
    # ------------------------------------------------------------------ #
    def enter_intro(self):
        self.music.start()
        # decode resolution follows the graphics preset, so a CPU-only
        # machine does not have to rescale 1080p every frame
        self.video = VideoPlayer(config.INTRO_FILE, self.size,
                                 max_width=self.settings.video_width)
        if self.video.available:
            self.video.start()
            self.state = INTRO
        else:
            self.state = MENU

    def update_intro(self, dt):
        if self.video is None:
            self.state = MENU
            return
        self.video.update()
        if self.video.finished:
            self.end_intro()

    def end_intro(self):
        if self.video:
            self.video.close()
            self.video = None
        self.state = MENU

    def draw_intro(self):
        if self.video is None:
            self.menu_fade = 1.0
            self.draw_menu()
            return
        self.video.draw(self.screen)

    # ------------------------------------------------------------------ #
    #  menus
    # ------------------------------------------------------------------ #
    # ------------------------------------------------------------- 3D menu
    def want_3d_menu(self):
        return (getattr(self.settings, "menu_style", MENU_3D) == MENU_3D
                and not self.menu_3d_failed)

    def _ensure_gl_menu(self):
        """Bring up a GL context + 3D menu. False means fall back to 2D.

        The menu has always run in a plain (non-GL) window, with the GL
        context created only when entering the sandbox. The 3D menu needs
        one up front, so the display is recreated here - and if anything at
        all goes wrong we drop back to the classic 2D menu rather than
        failing to show a menu.
        """
        if self.menu3d is not None and self.menu3d.ok:
            return True
        if self.menu_3d_failed:
            return False
        try:
            if not self.gl_mode:
                pygame.display.quit()
                pygame.display.init()
                pygame.display.gl_set_attribute(pygame.GL_DEPTH_SIZE, 24)
                pygame.display.gl_set_attribute(
                    pygame.GL_CONTEXT_MAJOR_VERSION, 3)
                pygame.display.gl_set_attribute(
                    pygame.GL_CONTEXT_MINOR_VERSION, 3)
                pygame.display.gl_set_attribute(
                    pygame.GL_CONTEXT_PROFILE_MASK,
                    pygame.GL_CONTEXT_PROFILE_CORE)
                self.screen = pygame.display.set_mode(
                    config.WINDOW_SIZE, pygame.OPENGL | pygame.DOUBLEBUF)
                pygame.display.set_caption(config.WINDOW_TITLE)
                self.gl_mode = True
                self.size = self.screen.get_size()

            from .world.renderer import Renderer
            from .world.overlay import Overlay
            from .menu3d import Menu3D

            if self.menu_renderer is None:
                self.menu_renderer = Renderer(quality=self.settings.quality)
            if self.menu_overlay is None:
                self.menu_overlay = Overlay(self.size)
            self.menu3d = Menu3D(self.size, self.MENU_LABELS,
                                 self.MENU_ENABLED, fov=self.settings.fov,
                                 volume=getattr(self.settings,
                                                "sound_volume", 1.0))
            if not self.menu3d.ok:
                raise RuntimeError("Menu3D failed to build")
            # The pointer is a crossbar drawn by the menu, not the OS arrow.
            pygame.mouse.set_visible(False)
            return True
        except Exception as exc:
            print(f"[menu] 3D menu unavailable ({exc}); using Classic 2D")
            self.menu_3d_failed = True
            self._teardown_gl_menu(to_2d=True)
            return False

    def _teardown_gl_menu(self, to_2d=False):
        """Release the menu's GL objects; optionally return to a 2D window."""
        for obj in (self.menu3d, self.menu_overlay):
            if obj is not None:
                try:
                    obj.destroy()
                except Exception:
                    pass
        self.menu3d = None
        self.menu_overlay = None
        self.menu_renderer = None
        if to_2d and self.gl_mode:
            try:
                pygame.display.quit()
                pygame.display.init()
                self.screen = pygame.display.set_mode(config.WINDOW_SIZE)
                pygame.display.set_caption(config.WINDOW_TITLE)
                self.gl_mode = False
                self.size = self.screen.get_size()
                pygame.mouse.set_visible(True)
            except pygame.error:
                pass

    MENU_LABELS = ("Story", "Sandbox", "Graphics")
    MENU_ENABLED = (False, True, True)

    def draw_menu_3d(self, dt):
        """The Gray Room sign stage + the bottom bar."""
        self.menu3d.set_mouse(pygame.mouse.get_pos())
        self.menu3d.interactive = True
        self.menu3d.update(dt, fov=self.settings.fov)
        self.menu3d.draw(self.menu_renderer, quality=self.settings.quality,
                         fov=self.settings.fov)
        self.menu_overlay.begin()
        self.menu3d.draw_chrome(
            self.menu_overlay.surface, note=f"Graphics: {self.settings.level}",
            font_tiny=self.font_tiny)
        self.menu3d.draw_crossbar(self.menu_overlay.surface)
        self.menu_overlay.end()
        # A broken menu sign fires its action once the break has had its
        # moment - the signs ARE the buttons now.
        action = self.menu3d.pop_action()
        if action == "Sandbox":
            self.state = MAPSELECT
        elif action == "Graphics":
            self.state = SETTINGS

    def _logo_center(self):
        w, h = self.size
        return (w // 2, int(h * 0.30))

    def _classic_logo_rect(self):
        if self.logo is None:
            return pygame.Rect(0, 0, 0, 0)
        return self.logo.get_rect(center=self._logo_center())

    def _blood_logo_surface(self):
        """The rough red wordmark from the March 2026 prototype."""
        if self._blood_logo is not None:
            return self._blood_logo
        w = max(620, self.logo.get_width() if self.logo else 620)
        h = max(190, self.logo.get_height() if self.logo else 190)
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        font = pygame.font.Font(str(config.FONT_DIR / "Poppins-SemiBold.ttf"), 76)
        text = font.render("BLOOD N' GUTZ", True, (220, 18, 24))
        # Black offset plus layered crimson gives the intentionally brutal,
        # handmade prototype-title treatment without adding a new asset.
        shadow = font.render("BLOOD N' GUTZ", True, (34, 3, 6))
        centre = (w // 2, h // 2 - 4)
        surf.blit(shadow, shadow.get_rect(center=(centre[0] + 5, centre[1] + 7)))
        surf.blit(text, text.get_rect(center=centre))
        # restrained drips hanging from selected letters
        baseline = centre[1] + text.get_height() // 2 - 4
        for x, ln, thick in ((w*.22,28,7),(w*.39,17,5),(w*.58,35,8),(w*.76,22,6)):
            pygame.draw.line(surf, (174, 8, 14), (int(x), baseline),
                             (int(x), baseline + ln), thick)
            pygame.draw.circle(surf, (174, 8, 14),
                               (int(x), baseline + ln), max(2, thick//2))
        self._blood_logo = surf
        return surf

    def draw_common(self):
        if self.background:
            self.screen.blit(self.background, (0, 0))
        else:
            self.screen.fill((18, 20, 24))
        if self.blood_n_gutz:
            # Strong red wash over the original classic backdrop.
            tint = pygame.Surface(self.size, pygame.SRCALPHA)
            tint.fill((164, 0, 8, 172))
            self.screen.blit(tint, (0, 0))
            logo = self._blood_logo_surface()
            self.screen.blit(logo, logo.get_rect(center=self._logo_center()))
        elif self.logo:
            self.screen.blit(self.logo, self._classic_logo_rect())

    def _menu_layout(self):
        w, h = self.size
        gap = 26
        bw = self.buttons[0].size[0]
        total = bw * len(self.buttons) + gap * (len(self.buttons) - 1)
        x = w // 2 - total // 2 + bw // 2
        y = int(h * 0.72)
        spots = []
        for _ in self.buttons:
            spots.append((x, y))
            x += bw + gap
        return spots

    def draw_menu(self):
        self.draw_common()
        w, h = self.size
        alpha = int(255 * min(1.0, self.menu_fade))
        for b, spot in zip(self.buttons, self._menu_layout()):
            b.draw(self.screen, spot, alpha=alpha)

        note = render_text(f"Graphics: {self.settings.level}", self.font_tiny,
                           config.COL_TEXT_DIM, tracking=1)
        note.set_alpha(alpha)
        self.screen.blit(note, note.get_rect(center=(w // 2, int(h * 0.82))))

    # ---------------------------------------------------------- settings
    def _settings_rows(self):
        w, h = self.size
        # The classic page stacks under the logo, so quality sits low. The
        # 3D page has the whole screen, so it goes high with Menu style
        # beneath it - otherwise the two rows read in the wrong order.
        y0 = int(h * 0.35) if self.want_3d_menu() else int(h * 0.57)
        bw, gap = 132, 10
        total = len(LEVELS) * bw + (len(LEVELS) - 1) * gap
        x0 = w // 2 - total // 2
        return [(lvl, pygame.Rect(x0 + i * (bw + gap), y0, bw, 52))
                for i, lvl in enumerate(LEVELS)]

    def _legacy_panel(self):
        """Bounds for the Legacy settings group on either menu background."""
        w, h = self.size
        panel_w = min(960, max(320, w - 40))
        panel_x = (w - panel_w) // 2
        row_h = max(30, min(42, int(h * 0.044)))
        row_gap = max(8, int(h * 0.018))
        # The Classic 2D menu has a large logo above its content; keep the
        # options lower there, and use the freed upper half on the 3D page.
        y0 = int(h * (0.53 if self.want_3d_menu() else 0.75))
        header_h = 34
        panel = pygame.Rect(panel_x, y0 - header_h, panel_w,
                            header_h + 3 * row_h + 2 * row_gap + 12)
        return panel, y0, row_h, row_gap

    def _legacy_option_rows(self):
        """(setting, value, rect) for the three Legacy selector rows."""
        panel, y0, row_h, row_gap = self._legacy_panel()
        label_w = max(155, min(250, int(panel.width * 0.28)))
        options_left = panel.left + label_w + 12
        options_right = panel.right - 14
        rows = (
            ("menu_style", MENU_STYLES, MENU_STYLE_LABELS),
            ("face_style", FACE_STYLES, FACE_STYLE_LABELS),
            ("npc_rig", NPC_RIG_TYPES, NPC_RIG_LABELS),
        )
        result = []
        for row_i, (setting, values, labels) in enumerate(rows):
            gap_x = max(5, int(panel.width * 0.008))
            bw = max(1, (options_right - options_left
                         - gap_x * (len(values) - 1)) // len(values))
            total = bw * len(values) + gap_x * (len(values) - 1)
            x0 = options_right - total
            y = y0 + row_i * (row_h + row_gap)
            for i, value in enumerate(values):
                result.append((setting, value,
                               pygame.Rect(x0 + i * (bw + gap_x), y,
                                           bw, row_h)))
        return result

    def _draw_settings_body(self, surface):
        """Draw menu, face-version, and NPC-rig selectors in Legacy."""
        panel, y0, row_h, row_gap = self._legacy_panel()
        shade = pygame.Surface(panel.size, pygame.SRCALPHA)
        pygame.draw.rect(shade, (12, 15, 22, 155), shade.get_rect(),
                         border_radius=12)
        pygame.draw.rect(shade, (104, 124, 154, 210), shade.get_rect(),
                         width=1, border_radius=12)
        surface.blit(shade, panel)

        cap = render_text("LEGACY", self.font_tiny,
                          (194, 205, 224), tracking=2)
        surface.blit(cap, (panel.x + 16, panel.y + 8))
        hint = self.font_tiny.render(
            "Legacy v1 NPC rig pairs only with Legacy v1 face", True,
            (148, 158, 176))
        surface.blit(hint, (panel.right - hint.get_width() - 16,
                            panel.y + 9))

        row_names = {
            "menu_style": "Menu style",
            "face_style": "NPC face",
            "npc_rig": "NPC rig",
        }
        row_y = {
            setting: y0 + i * (row_h + row_gap)
            for i, setting in enumerate(row_names)
        }
        for setting, label in row_names.items():
            text = self.font_small.render(label, True, (218, 224, 234))
            area = pygame.Rect(panel.x + 16, row_y[setting],
                               max(1, int(panel.width * 0.26)), row_h)
            surface.blit(text, text.get_rect(midleft=(area.left,
                                                       area.centery)))

        for setting, value, rect in self._legacy_option_rows():
            selected = getattr(self.settings, setting, None) == value
            fill = (58, 96, 150, 235) if selected else (45, 50, 61, 220)
            edge = (140, 185, 242, 235) if selected else (91, 101, 118, 220)
            button = pygame.Surface(rect.size, pygame.SRCALPHA)
            pygame.draw.rect(button, fill, button.get_rect(), border_radius=8)
            pygame.draw.rect(button, edge, button.get_rect(), width=1,
                             border_radius=8)
            labels = (MENU_STYLE_LABELS if setting == "menu_style" else
                      FACE_STYLE_LABELS if setting == "face_style" else
                      NPC_RIG_LABELS)
            color = (255, 255, 255) if selected else (181, 188, 201)
            font = self.font_small if rect.width >= 92 else self.font_tiny
            text = font.render(labels[value], True, color)
            if text.get_width() > rect.width - 8:
                text = self.font_tiny.render(labels[value], True, color)
            button.blit(text, text.get_rect(center=button.get_rect().center))
            surface.blit(button, rect)

    def draw_settings_3d(self, dt):
        """Settings drawn over a dimmed 3D menu."""
        self.menu3d.set_mouse(pygame.mouse.get_pos())
        self.menu3d.interactive = False
        self.menu3d.update(dt, fov=self.settings.fov)
        self.menu3d.draw(self.menu_renderer, quality=self.settings.quality,
                         fov=self.settings.fov)
        self.menu_overlay.begin()
        surf = self.menu_overlay.surface
        w, h = self.size
        dim = pygame.Surface((w, h), pygame.SRCALPHA)
        dim.fill((10, 11, 14, 200))
        surf.blit(dim, (0, 0))

        title = render_text("GRAPHICS SETTINGS", self.font_title,
                            config.COL_TEXT, tracking=3)
        surf.blit(title, title.get_rect(center=(w // 2, int(h * 0.17))))

        for lvl, rect in self._settings_rows():
            sel = (lvl == self.settings.level)
            s = pygame.Surface(rect.size, pygame.SRCALPHA)
            r = s.get_rect()
            fill = (58, 96, 150) if sel else (58, 62, 72)
            edge = (128, 176, 236) if sel else (96, 101, 113)
            pygame.draw.rect(s, (*fill, 220), r, border_radius=10)
            pygame.draw.rect(s, (*edge, 230), r, width=1, border_radius=10)
            lab = self.font_small.render(
                lvl, True, (255, 255, 255) if sel else (170, 175, 186))
            s.blit(lab, lab.get_rect(center=r.center))
            surf.blit(s, rect)
        cap = render_text("Quality", self.font_tiny, config.COL_TEXT_DIM,
                          tracking=1)
        rows = self._settings_rows()
        surf.blit(cap, (rows[0][1].x, rows[0][1].y - 26))

        self._draw_settings_body(surf)

        hint = render_text("ESC or BACKSPACE to go back", self.font_tiny,
                           (150, 155, 166), tracking=1)
        surf.blit(hint, hint.get_rect(center=(w // 2, int(h * 0.88))))
        self.menu3d.draw_crossbar(surf, hot=False)
        self.menu_overlay.end()

    def draw_settings(self):
        self.draw_common()
        w, h = self.size

        title = render_text("GRAPHICS SETTINGS", self.font_title,
                            config.COL_TEXT, tracking=3)
        self.screen.blit(title, title.get_rect(center=(w // 2, int(h * 0.53))))

        for lvl, rect in self._settings_rows():
            sel = (lvl == self.settings.level)
            surf = pygame.Surface(rect.size, pygame.SRCALPHA)
            r = surf.get_rect()
            fill = (58, 96, 150) if sel else (58, 62, 72)
            edge = (128, 176, 236) if sel else (96, 101, 113)
            pygame.draw.rect(surf, (*fill, 208), r, border_radius=10)
            pygame.draw.rect(surf, (*edge, 220), r, width=1, border_radius=10)
            label = self.font_small.render(
                lvl, True, (255, 255, 255) if sel else (170, 175, 186))
            surf.blit(label, label.get_rect(center=r.center))
            self.screen.blit(surf, rect)

        self._draw_settings_body(self.screen)

        s = self.settings
        rs = f"{int(s.render_scale * 100)}%"
        detail = (f"render distance {int(s.far)} m     MSAA x{s.msaa}     "
                  f"FOV {int(s.fov)}     detail {s.sphere_segs}     "
                  f"resolution {rs}")
        d = render_text(detail, self.font_tiny, config.COL_TEXT_DIM, tracking=1)
        self.screen.blit(d, d.get_rect(center=(w // 2, int(h * 0.68))))

        back = render_text("ESC / BACKSPACE to return", self.font_tiny,
                           config.COL_TEXT_DIM, tracking=1)
        self.screen.blit(back, back.get_rect(center=(w // 2, int(h * 0.97))))

    # ------------------------------------------------------------------ #
    #  map select
    # ------------------------------------------------------------------ #
    # One card per map. Wide enough for a thumbnail and two lines of text,
    # and sized so both cards plus the title fit under the logo even in the
    # classic 2D menu, where the logo keeps its menu position.
    MAP_CARD_W = 640
    MAP_CARD_H = 96
    MAP_CARD_GAP = 14

    def _map_cards_top(self):
        """Where the card stack starts. The 3D page has the whole screen;
        the classic page has to clear the logo, which stays at 0.30."""
        h = self.size[1]
        return int(h * 0.30) if self.want_3d_menu() else int(h * 0.585)

    def _map_cards(self):
        """(map name, rect) pairs for the current layout, in menu order."""
        from .world.sandbox import MAP_ORDER
        w = self.size[0]
        x = (w - self.MAP_CARD_W) // 2
        top = self._map_cards_top()
        return [(name, pygame.Rect(
                    x, top + i * (self.MAP_CARD_H + self.MAP_CARD_GAP),
                    self.MAP_CARD_W, self.MAP_CARD_H))
                for i, name in enumerate(MAP_ORDER)]

    @staticmethod
    def _wrap_text(font, text, max_w):
        """Greedy word-wrap, measured with the font that will render it."""
        lines, cur = [], ""
        for word in text.split():
            trial = (cur + " " + word).strip()
            if not cur or font.size(trial)[0] <= max_w:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        return lines

    def _map_thumb(self, name):
        """A small stylised preview of the map, drawn once and cached."""
        cached = self._thumb_cache.get(name)
        if cached is not None:
            return cached
        from .world.sandbox import MAP_CITY
        tw, th = 150, 84
        s = pygame.Surface((tw, th), pygame.SRCALPHA)
        if name == MAP_CITY:
            self._thumb_city(s)
        else:
            self._thumb_room(s)
        self._thumb_cache[name] = s
        return s

    @staticmethod
    def _thumb_room(s):
        """Looking into the gray box: four sloping walls and a back wall."""
        tw, th = s.get_size()
        inner = pygame.Rect(36, 21, 78, 42)        # the far wall
        bl, br = inner.bottomleft, inner.bottomright
        tl, tr = inner.topleft, inner.topright
        pygame.draw.polygon(s, (184, 184, 190), [(0, 0), (tw, 0), tr, tl])
        pygame.draw.polygon(s, (110, 112, 118),
                            [(0, th), (tw, th), br, bl])
        pygame.draw.polygon(s, (148, 148, 154), [(0, 0), tl, bl, (0, th)])
        pygame.draw.polygon(s, (148, 148, 154), [(tw, 0), tr, br, (tw, th)])
        pygame.draw.rect(s, (160, 160, 166), inner)
        pygame.draw.rect(s, (70, 72, 78), inner, 1)

    @staticmethod
    def _thumb_city(s):
        """Storefront on the pavement, kerb, and the road beyond."""
        tw, th = s.get_size()
        s.fill((108, 158, 208))                                  # blue sky
        pygame.draw.rect(s, (62, 148, 62), (0, 32, tw, 12))      # grass
        pygame.draw.rect(s, (228, 224, 212), (34, 12, 82, 32))  # facade
        pygame.draw.rect(s, (184, 52, 56), (34, 12, 82, 5))     # brand band
        pygame.draw.rect(s, (18, 20, 24), (72, 26, 14, 18))     # door
        for wx in (44, 92):                                     # windows
            pygame.draw.rect(s, (128, 164, 176), (wx, 24, 18, 12))
        for i in range(6):                                      # awning
            col = (188, 46, 50) if i % 2 == 0 else (240, 238, 230)
            pygame.draw.rect(s, col, (34 + i * 14, 17, 14, 4))
        pygame.draw.rect(s, (132, 132, 140), (0, 44, tw, 12))   # pavement
        pygame.draw.rect(s, (162, 162, 168), (0, 56, tw, 2))    # kerb
        pygame.draw.rect(s, (52, 54, 60), (0, 58, tw, th - 58))  # road
        for x in range(4, tw, 22):                              # dashes
            pygame.draw.rect(s, (198, 188, 132), (x, 70, 11, 2))

    def _draw_map_card(self, surface, name, rect, hot):
        from .world.sandbox import MAP_BLURBS, MAP_LABELS, MAP_ROOM
        surf = pygame.Surface(rect.size, pygame.SRCALPHA)
        r = surf.get_rect()
        fill = (56, 88, 138) if hot else (38, 43, 56)
        edge = (140, 186, 244) if hot else (96, 101, 113)
        pygame.draw.rect(surf, (*fill, 232), r, border_radius=12)
        pygame.draw.rect(surf, (*edge, 235), r,
                         width=2 if hot else 1, border_radius=12)

        thumb = self._map_thumb(name)
        surf.blit(thumb, (16, (rect.height - thumb.get_height()) // 2))

        tx = 16 + thumb.get_width() + 18
        title_col = (255, 255, 255) if hot else (232, 236, 244)
        title = self.font_small.render(MAP_LABELS[name], True, title_col)
        surf.blit(title, (tx, 16))
        for i, line in enumerate(self._wrap_text(
                self.font_tiny, MAP_BLURBS[name], rect.width - tx - 22)):
            blurb = self.font_tiny.render(line, True, (168, 174, 188))
            surf.blit(blurb, (tx, 42 + i * 20))

        if name == MAP_ROOM:
            # The room is where the game has always started - mark it so.
            chip = self.font_tiny.render("DEFAULT", True, (255, 214, 92))
            cs = pygame.Surface((chip.get_width() + 16,
                                 chip.get_height() + 8), pygame.SRCALPHA)
            pygame.draw.rect(cs, (20, 22, 28, 215), cs.get_rect(),
                             border_radius=7)
            pygame.draw.rect(cs, (255, 214, 92, 140), cs.get_rect(),
                             width=1, border_radius=7)
            cs.blit(chip, (8, 4))
            surf.blit(cs, (rect.width - cs.get_width() - 14, 12))

        surface.blit(surf, rect)

    def _draw_map_cards(self, surface):
        mouse = pygame.mouse.get_pos()
        for name, rect in self._map_cards():
            self._draw_map_card(surface, name, rect, rect.collidepoint(mouse))

    def draw_mapselect(self):
        """The classic 2D map-select page: logo stays, cards below it."""
        self.draw_common()
        w, h = self.size
        title = render_text("CHOOSE A MAP", self.font_title,
                            config.COL_TEXT, tracking=3)
        self.screen.blit(title, title.get_rect(center=(w // 2,
                                                       int(h * 0.515))))
        self._draw_map_cards(self.screen)
        back = render_text("ESC goes back", self.font_tiny,
                           config.COL_TEXT_DIM, tracking=1)
        self.screen.blit(back, back.get_rect(center=(w // 2,
                                                     int(h * 0.92))))

    def draw_mapselect_3d(self, dt):
        """Map select over a dimmed 3D menu, same pattern as settings."""
        self.menu3d.set_mouse(pygame.mouse.get_pos())
        self.menu3d.interactive = False
        self.menu3d.update(dt, fov=self.settings.fov)
        self.menu3d.draw(self.menu_renderer, quality=self.settings.quality,
                         fov=self.settings.fov)
        self.menu_overlay.begin()
        surf = self.menu_overlay.surface
        w, h = self.size
        dim = pygame.Surface((w, h), pygame.SRCALPHA)
        dim.fill((10, 11, 14, 200))
        surf.blit(dim, (0, 0))

        title = render_text("CHOOSE A MAP", self.font_title,
                            config.COL_TEXT, tracking=3)
        surf.blit(title, title.get_rect(center=(w // 2, int(h * 0.17))))

        self._draw_map_cards(surf)

        hint = render_text("ESC goes back", self.font_tiny,
                           (150, 155, 166), tracking=1)
        surf.blit(hint, hint.get_rect(center=(w // 2, int(h * 0.88))))
        self.menu3d.draw_crossbar(surf, hot=False)
        self.menu_overlay.end()

    # ------------------------------------------------------------------ #
    #  sandbox
    # ------------------------------------------------------------------ #
    def enter_sandbox(self, map_name=None):
        """Switch to an OpenGL context and build the 3D world."""
        from .world.sandbox import MAP_LABELS, MAP_ROOM, Sandbox

        if map_name not in MAP_LABELS:
            map_name = MAP_ROOM

        # The menu owns GL objects of its own, and set_mode() below throws
        # the context away - so they must be dropped first or they would be
        # leaked handles pointing into a dead context.
        self._teardown_gl_menu()

        self.music.stop()                     # music stops when Sandbox starts

        s = self.settings
        flags = pygame.OPENGL | pygame.DOUBLEBUF

        # Not every driver can give us the sample count a preset asks for -
        # plenty of integrated and software stacks top out at 4x, and asking
        # for 8x makes set_mode raise rather than quietly downgrade. Walk down
        # the ladder until one works so choosing Ultra can never hard-fail.
        ladder = [s.msaa] + [n for n in (4, 2, 0) if n < s.msaa]
        last_error = None
        for samples in ladder:
            pygame.display.quit()
            pygame.display.init()
            if samples:
                pygame.display.gl_set_attribute(
                    pygame.GL_MULTISAMPLEBUFFERS, 1)
                pygame.display.gl_set_attribute(
                    pygame.GL_MULTISAMPLESAMPLES, samples)
            pygame.display.gl_set_attribute(pygame.GL_DEPTH_SIZE, 24)
            pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
            pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
            pygame.display.gl_set_attribute(
                pygame.GL_CONTEXT_PROFILE_MASK,
                pygame.GL_CONTEXT_PROFILE_CORE)
            try:
                self.screen = pygame.display.set_mode(config.WINDOW_SIZE,
                                                      flags)
                if samples != s.msaa:
                    print(f"[graphics] {s.msaa}x MSAA unavailable, "
                          f"using {samples}x")
                break
            except pygame.error as exc:
                last_error = exc
        else:
            raise last_error
        pygame.display.set_caption(
            f"{config.WINDOW_TITLE}  -  {MAP_LABELS[map_name]}")
        self.gl_mode = True
        self.size = self.screen.get_size()

        self.sandbox = Sandbox(self.size, self.settings,
                               self.font_small, self.font_tiny,
                               map_name=map_name)

        # HUD is drawn to this surface then uploaded as a textured overlay
        from .world.overlay import Overlay
        self.overlay = Overlay(self.size)

        from .world.pausemenu import PauseMenu
        self.pause = PauseMenu(self.size, self.font_title,
                               self.font_button, self.font_tiny)

        # The pad belongs to the app, not the sandbox: it has to survive a
        # map change, and the pause menu wants to read it even while the
        # world is frozen. The sandbox gets a reference and reads a snapshot.
        from .controls import GamePad
        if self.pad is None:
            self.pad = GamePad()
            self.pad.scan()
        self.sandbox.pad = self.pad

        from .world.controlsmenu import ControlsMenu
        self.controls = ControlsMenu(self.size, self.font_title,
                                     self.font_button, self.font_tiny)

        pygame.event.set_grab(True)
        pygame.mouse.set_visible(False)
        self.state = SANDBOX

    def pause_sandbox(self):
        """Freeze the world and show the pause menu.

        The GL context and the whole sandbox stay alive - only the update
        step is skipped - so resuming is instant and nothing you built is
        lost. The mouse is released so you can actually click the menu.
        """
        self.pause.show()
        pygame.event.set_grab(False)
        pygame.mouse.set_visible(True)

    def open_controls(self, page=None):
        """Raise the Controls sheet and give the mouse back to the player."""
        if self.controls is None:
            return
        self.controls.show(page)
        pygame.event.set_grab(False)
        pygame.mouse.set_visible(True)
        # anything the world was holding down must not stay held while the
        # sheet is up, or the car drives itself behind the menu
        if self.sandbox is not None:
            self.sandbox.release_input()

    def close_controls(self):
        if self.controls is None:
            return
        self.controls.hide()
        pygame.event.set_grab(True)
        pygame.mouse.set_visible(False)
        pygame.mouse.get_rel()

    def resume_sandbox(self):
        self.pause.hide()
        self.settings.save()
        if self.sandbox is not None:
            self.sandbox.apply_volume()
        pygame.event.set_grab(True)
        pygame.mouse.set_visible(False)
        # Swallow the look-delta built up while the cursor was free, or the
        # view would snap the moment play resumes.
        pygame.mouse.get_rel()

    def leave_sandbox(self):
        """Tear the GL context down and go back to the 2D menu."""
        if self.sandbox:
            self.sandbox.destroy()
            self.sandbox = None
        self.overlay = None

        pygame.event.set_grab(False)
        pygame.mouse.set_visible(True)

        pygame.display.quit()
        pygame.display.init()
        self.screen = pygame.display.set_mode(config.WINDOW_SIZE)
        pygame.display.set_caption(config.WINDOW_TITLE)
        self.gl_mode = False
        self.size = self.screen.get_size()

        # surfaces were bound to the old display; rebuild them
        self.background = build_background(self.size)
        if config.LOGO_FILE.exists():
            logo = pygame.image.load(str(config.LOGO_FILE)).convert_alpha()
            target = int(self.size[0] * 0.62)
            sc = target / logo.get_width()
            self.logo = pygame.transform.smoothscale(
                logo, (target, int(logo.get_height() * sc)))

        self.music.start()
        self.state = MENU
        self.menu_fade = 1.0
        # a different face than last time
        self.menu3d = None

    # ------------------------------------------------------------------ #
    #  events
    # ------------------------------------------------------------------ #
    def handle_event(self, ev):
        if ev.type == pygame.QUIT:
            self.running = False
            return

        if self.state == SANDBOX:
            # The Controls sheet is a modal layer of its own, above the world
            # and below nothing: while it is up, it eats every event.
            if self.controls is not None and self.controls.open:
                self.controls.handle_event(ev, self.sandbox)
                if not self.controls.open:
                    # If the pause menu is still up underneath, the mouse
                    # must stay free - grabbing it here would trap the cursor
                    # in a paused game with a clickable menu on screen.
                    if self.pause is not None and self.pause.open:
                        pygame.mouse.set_visible(True)
                        pygame.event.set_grab(False)
                    else:
                        pygame.event.set_grab(True)
                        pygame.mouse.set_visible(False)
                        pygame.mouse.get_rel()
                return

            # While paused the menu eats every event, so the world cannot be
            # walked, spawned into or looked around behind the overlay.
            if self.pause.open:
                self.pause.handle_event(ev, self.settings, self.sandbox)
                if self.pause.result == "resume":
                    self.resume_sandbox()
                elif self.pause.result == "controls":
                    # the sheet sits ABOVE the pause menu: the world stays
                    # frozen behind it and closing it lands you back on pause
                    self.pause.result = None
                    self.open_controls(0)
                elif self.pause.result == "exit":
                    self.settings.save()
                    self.pause.hide()
                    self.leave_sandbox()
                return

            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_F1:
                self.open_controls()
                return
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                # ESC backs out one layer at a time: it shuts the spawn menu
                # if that is open, and only reaches the pause menu once the
                # player is actually looking at the world again.
                if getattr(self.sandbox, "show_menu", False):
                    self.sandbox.set_menu(False)
                    return
                self.pause_sandbox()
                return
            self.sandbox.handle_event(ev)
            return

        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            if self.state in (SETTINGS, MAPSELECT):
                self.settings.save()
                self.state = MENU
            else:
                self.running = False
            return

        if self.state == INTRO:
            if config.INTRO_SKIPPABLE and ev.type == pygame.MOUSEBUTTONDOWN:
                self.end_intro()
            return

        if self.state == MAPSELECT:
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_BACKSPACE:
                self.state = MENU
                return
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                for name, rect in self._map_cards():
                    if rect.collidepoint(ev.pos):
                        self.enter_sandbox(name)
                        return
            return

        if self.state == MENU:
            # The 3D menu IS the Gray Room: the hanging signs are the
            # buttons. Click one and a barrel breaks it - which also fires
            # its action (Story is disabled and only breaks).
            if self.menu3d is not None and self.want_3d_menu():
                if ev.type == pygame.MOUSEMOTION:
                    self.menu3d.set_mouse(ev.pos)
                    return
                if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    self.menu3d.throw_at(ev.pos)
                    return
                return

            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                if self._classic_logo_rect().collidepoint(ev.pos):
                    self.classic_logo_clicks += 1
                    if self.classic_logo_clicks >= 5:
                        self.blood_n_gutz = True
                    return
                for b, spot in zip(self.buttons, self._menu_layout()):
                    if b.handle_click(ev.pos):
                        if b.label == "Sandbox":
                            self.state = MAPSELECT
                        elif b.label == "Graphics":
                            self.state = SETTINGS
                        return
            return

        if self.state == SETTINGS:
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_BACKSPACE:
                self.settings.save()
                self.state = MENU
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                for lvl, rect in self._settings_rows():
                    if rect.collidepoint(ev.pos):
                        self.settings.level = lvl
                        self.settings.save()
                        return
                for setting, value, rect in self._legacy_option_rows():
                    if not rect.collidepoint(ev.pos):
                        continue
                    if setting == "menu_style":
                        if value == getattr(self.settings, "menu_style", MENU_3D):
                            return
                        self.settings.menu_style = value
                        self.settings.save()
                        # Switching style changes which window we need: the
                        # 3D menu wants a GL context, the classic one does not.
                        if value == MENU_2D:
                            self._teardown_gl_menu(to_2d=True)
                        else:
                            self.menu_3d_failed = False
                            self._ensure_gl_menu()
                    elif setting == "face_style":
                        self.settings.face_style = value
                        # The original rig was designed around a static face.
                        # Choosing any animated face moves back to the current
                        # NPC rig rather than leaving an invalid combination.
                        if (value != FACE_LEGACY_V1
                                and self.settings.npc_rig == NPC_RIG_LEGACY_V1):
                            self.settings.npc_rig = NPC_RIG_CURRENT
                        self.settings.save()
                    elif setting == "npc_rig":
                        self.settings.npc_rig = value
                        if value == NPC_RIG_LEGACY_V1:
                            self.settings.face_style = FACE_LEGACY_V1
                        self.settings.save()
                    return
            return

    # ------------------------------------------------------------------ #
    def frame(self, dt):
        """Draw one SANDBOX frame: world, then HUD, then the pause veil.

        Split out of run() so the capture tools (tools/record_car.py) can
        pump the real game one frame at a time without duplicating how the
        sandbox is drawn. This is the same code path the player gets.
        """
        paused = self.pause.open
        sheet = self.controls is not None and self.controls.open
        if not paused and not sheet:
            self.sandbox.update(dt)
        # The world is still redrawn while paused: it is a live frozen
        # frame under the menu, not a screenshot.
        self.sandbox.draw(self.screen)
        self.overlay.begin()
        if sheet:
            self.sandbox.draw_hud(self.overlay.surface)
            self.controls.draw(self.overlay.surface, self.pad)
        elif paused:
            self.pause.draw(self.overlay.surface, self.settings, self.sandbox)
        else:
            self.sandbox.draw_hud(self.overlay.surface)
        self.overlay.end()

    def run(self):
        while self.running:
            dt = self.clock.tick(config.FPS) / 1000.0

            for ev in pygame.event.get():
                # hot-plug: a pad plugged in mid-session starts working
                # without a restart
                if ev.type in (getattr(pygame, "JOYDEVICEADDED", -1),
                               getattr(pygame, "JOYDEVICEREMOVED", -2)) \
                        and self.pad is not None:
                    self.pad.scan()
                self.handle_event(ev)
                if not self.running:
                    break
            if not self.running:
                break

            if self.pad is not None:
                self.pad.poll()
                if self.state == SANDBOX:
                    # START opens the pause menu, and pad-driven menus need the
                    # same edges the keyboard gets
                    st = self.pad.state
                    if st.hit("start"):
                        if self.controls is not None and self.controls.open:
                            self.close_controls()
                        elif self.pause is not None and self.pause.open:
                            self.resume_sandbox()
                        else:
                            self.pause_sandbox()

            if self.state != SANDBOX:
                self.music.ensure_looping()

            if self.state == LOADING:
                self.update_loading(dt)
                self.draw_loading()
            elif self.state == INTRO:
                self.update_intro(dt)
                self.draw_intro()
            elif self.state == MENU:
                self.menu_fade = min(1.0, self.menu_fade + dt * 2.6)
                if self.want_3d_menu() and self._ensure_gl_menu():
                    self.draw_menu_3d(dt)
                else:
                    self.draw_menu()
            elif self.state == SETTINGS:
                if self.want_3d_menu() and self._ensure_gl_menu():
                    self.draw_settings_3d(dt)
                else:
                    self.draw_settings()
            elif self.state == MAPSELECT:
                if self.want_3d_menu() and self._ensure_gl_menu():
                    self.draw_mapselect_3d(dt)
                else:
                    self.draw_mapselect()
            elif self.state == SANDBOX:
                self.frame(dt)

            pygame.display.flip()

        if self.video:
            self.video.close()
        if self.sandbox:
            self.sandbox.destroy()
        pygame.quit()


def main():
    Game().run()
