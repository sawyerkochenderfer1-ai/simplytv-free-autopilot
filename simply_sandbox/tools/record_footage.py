#!/usr/bin/env python3
"""Record footage of the title screen and the sign-breaking main menu.

Runs the game headless (SDL's offscreen video driver + Mesa), plays it
with scripted input, grabs every presented frame and writes an MP4 plus
the stills.

    python3 tools/record_footage.py [--out DIR]

The script plays the real game: it skips the intro, idles on the title
screen, opens the menu, breaks the logo sign with a barrel, then breaks
each of the revealed menu signs - showing that Sandbox opens map select
and Graphics opens settings.
"""

import os
import sys
import threading
import time

import cv2
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np            # noqa: E402
import pygame                 # noqa: E402

OUT = (Path(sys.argv[sys.argv.index("--out") + 1])
       if "--out" in sys.argv else ROOT.parent.parent / "footage")


class Recorder:
    """Grabs the presented frame on every display.flip(), streaming to disk.

    Frames go straight into the video writer: holding a 25s capture at
    1280x720 in RAM costs well over a gigabyte and takes the whole
    machine down.
    """

    def __init__(self, out_path, fps=30):
        import cv2
        self.fps = fps
        self.writer = cv2.VideoWriter(
            str(out_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (1280, 720))
        self.written = 0
        self.t0 = time.perf_counter()
        self.t_last = 0.0
        self.mouse = (640, 300)
        self.still_req = None
        self.stills = {}

    def _emit(self, frame, t):
        # fixed-rate output: repeat the frame enough times to cover the
        # real time elapsed since the previous one, so playback speed
        # matches reality whatever the render rate was
        n = max(1, int(round((t - self.t_last) * self.fps)))
        for _ in range(n):
            self.writer.write(frame)
            self.written += 1
        self.t_last = t

    def grab(self):
        surf = pygame.display.get_surface()
        if surf is None:
            return
        w, h = surf.get_size()
        if surf.get_flags() & pygame.OPENGL:
            from OpenGL.GL import (GL_PACK_ALIGNMENT, GL_RGB, GL_UNSIGNED_BYTE,
                                   glPixelStorei, glReadPixels)
            glPixelStorei(GL_PACK_ALIGNMENT, 1)
            data = glReadPixels(0, 0, w, h, GL_RGB, GL_UNSIGNED_BYTE)
            arr = np.frombuffer(data, np.uint8).reshape(h, w, 3)[::-1]
        else:
            arr = pygame.surfarray.array3d(surf).transpose(1, 0, 2)
        bgr = np.ascontiguousarray(arr[:, :, ::-1])
        t = time.perf_counter() - self.t0
        self._emit(bgr, t)
        if self.still_req:
            self.stills[self.still_req] = bgr.copy()
            print(f"[{t:6.2f}s] still '{self.still_req}' captured "
                  f"(game.state={getattr(game, 'state', '?')})", flush=True)
            self.still_req = None

    def close(self):
        self.writer.release()
        print(f"video frames written: {self.written} ({self.t_last:.1f}s)")


rec = None
game = None


def write_stills(stills, out_dir):
    import cv2
    for name, img in stills.items():
        p = out_dir / f"{name}.png"
        cv2.imwrite(str(p), img)
        print(f"wrote {p}")


# --------------------------------------------------------------- driver
def wait(cond, timeout=30, what=""):
    t0 = time.time()
    while not cond():
        if time.time() - t0 > timeout:
            raise TimeoutError(f"timed out waiting for {what or cond}")
        time.sleep(0.02)


def hold(seconds):
    time.sleep(seconds)


def post_click(pos=None):
    pos = pos or rec.mouse
    pygame.event.post(pygame.event.Event(
        pygame.MOUSEBUTTONDOWN, {"pos": pos, "button": 1}))
    pygame.event.post(pygame.event.Event(
        pygame.MOUSEBUTTONUP, {"pos": pos, "button": 1}))


def post_key(key):
    pygame.event.post(pygame.event.Event(
        pygame.KEYDOWN, {"key": key, "mod": 0}))


def post_motion(pos):
    pygame.event.post(pygame.event.Event(
        pygame.MOUSEMOTION, {"pos": pos, "rel": (0, 0), "buttons": (0, 0, 0)}))


def move_to(name, seconds=0.5):
    """Tween the crossbar onto a sign (it tracks the mouse, so aim twice)."""
    target = None
    t0 = time.time()
    while time.time() - t0 < 5.0:
        md = getattr(game, "menu3d", None)
        if md is not None and md.ok:
            target = md.screen_of(name)
            if target is not None:
                break
        time.sleep(0.02)
    if target is None:
        return
    start = rec.mouse
    steps = max(2, int(seconds * 30))
    for i in range(1, steps + 1):
        k = i / steps
        pos = (int(start[0] + (target[0] - start[0]) * k),
               int(start[1] + (target[1] - start[1]) * k))
        rec.mouse = pos
        post_motion(pos)
        time.sleep(seconds / steps)
    # one settle pass with the camera already moved
    md = game.menu3d
    target = md.screen_of(name) or target
    rec.mouse = (int(target[0]), int(target[1]))
    post_motion(rec.mouse)


def drive():
    try:
        labels = ("Story", "Sandbox", "Graphics")

        # skip the intro video
        wait(lambda: game.state == "intro", 30, "intro")
        hold(0.5)
        post_click((640, 360))
        post_click((640, 360))

        # the title: the sign drops in on its chains and settles
        wait(lambda: getattr(game, "menu3d", None) is not None
             and game.menu3d.ok, 30, "3d menu")
        wait(lambda: game.menu3d.t > 3.4, 30, "drop-in")
        rec.still_req = "title_screen"

        # aim at the logo sign and break it
        move_to("logo", 0.7)
        hold(0.8)
        rec.still_req = "aim_logo"
        post_click()
        wait(lambda: game.menu3d.logo_broken, 6, "logo break")
        hold(0.1)
        rec.still_req = "sign_break"
        hold(1.4)
        rec.still_req = "revealed"
        hold(1.2)
        rec.still_req = "main_menu"
        hold(0.5)

        # Story is disabled: it only breaks
        move_to(labels[0], 0.5)
        hold(0.6)
        post_click()
        wait(lambda: game.menu3d.signs[labels[0]].broken, 6, "story break")
        hold(1.6)

        # Sandbox: it breaks AND opens map select
        move_to(labels[1], 0.5)
        hold(0.6)
        post_click()
        wait(lambda: game.state == "mapselect", 8, "map select")
        hold(0.4)
        rec.still_req = "map_select"
        hold(1.8)
        post_key(pygame.K_ESCAPE)

        # Graphics: it breaks AND opens settings
        wait(lambda: game.state == "menu", 8, "back to menu")
        hold(1.2)
        move_to(labels[2], 0.5)
        hold(0.6)
        post_click()
        wait(lambda: game.state == "settings", 8, "settings")
        hold(0.4)
        rec.still_req = "settings"
        hold(1.8)
        post_key(pygame.K_ESCAPE)

        # one last look at the smashed menu
        wait(lambda: game.state == "menu", 8, "menu again")
        hold(2.4)
    except Exception:
        import traceback
        traceback.print_exc()
    finally:
        game.running = False


def main():
    global game, rec
    OUT.mkdir(parents=True, exist_ok=True)

    from game.app import Game

    game = Game()
    rec = Recorder(OUT / "title_screen_and_main_menu.mp4")

    # capture every presented frame; keep the pointer where the script is
    real_flip = pygame.display.flip

    def flip():
        try:
            rec.grab()
        except Exception:
            import traceback
            traceback.print_exc()
        real_flip()

    pygame.display.flip = flip
    pygame.mouse.get_pos = lambda: rec.mouse

    driver = threading.Thread(target=drive, daemon=True)
    driver.start()
    game.run()
    driver.join(timeout=5)
    rec.close()
    write_stills(rec.stills, OUT)
    print("done")


if __name__ == "__main__":
    main()
