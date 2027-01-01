"""Record a gameplay session for the alpha-test footage.

Drives the full game headlessly (same offscreen recipe as
record_footage.py) through this story:

    intro -> 3D menu -> break the logo sign -> click Sandbox ->
    Gray Room -> sprint (stamina drops) -> Tab spawn menu -> spawn a
    Jerk from the Characters tab -> get beaten up -> knocked out ->
    invincibility ON -> get up -> same beating, no damage.

NPCs are spawned through the spawn menu only, so the recording opens
the Tab menu and clicks the Jerk tile.

Run from the project root:  python3 tools/record_gameplay.py
Writes gameplay.mp4 and key stills into ../footage/.
"""

import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import pygame

import record_footage as rf          # reuses the streaming Recorder

OUT = ROOT.parent.parent / "footage"

rec = None
game = None


class _Keys:
    """Stand-in for pygame.key.get_pressed(), driven by the script."""

    def __init__(self):
        self.down = set()

    def __getitem__(self, key):
        return 1 if key in self.down else 0


KEYS = _Keys()


def wait(cond, timeout=10.0, label="condition"):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        if cond():
            return
        time.sleep(0.05)
    raise TimeoutError(f"timed out waiting for {label}")


def hold(seconds):
    time.sleep(seconds)


def post_click(pos=None):
    p = tuple(int(v) for v in (pos if pos is not None else rec.mouse))
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN,
                                        {"pos": p, "button": 1}))
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONUP,
                                        {"pos": p, "button": 1}))


def post_key(key):
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN,
                                        {"key": key, "mod": 0}))
    pygame.event.post(pygame.event.Event(pygame.KEYUP,
                                        {"key": key, "mod": 0}))


def post_motion(pos):
    pygame.event.post(pygame.event.Event(pygame.MOUSEMOTION,
                                        {"pos": tuple(int(v) for v in pos),
                                         "rel": (0, 0), "buttons": (0, 0, 0)}))


def spawn_jerk_via_menu():
    """The spawn menu is the only way to bring an NPC in.

    TAB opens it, the Characters tab filters to NPCs, and clicking the
    Jerk tile spawns one straight away. ESC closes the panel again.
    """
    from game.world.sandbox import ITEMS

    post_key(pygame.K_TAB)
    wait(lambda: game.sandbox.show_menu, 5, "spawn menu open")
    hold(0.6)
    menu = game.sandbox.spawn_menu
    menu._layout(game.sandbox.size)
    cat = [r for r, cid in menu._cat_rects if cid == "npc"][0]
    post_motion(cat.center)
    hold(0.3)
    post_click(cat.center)
    hold(0.6)
    menu._layout(game.sandbox.size)
    jerk_idx = [i for i, it in enumerate(ITEMS) if it[0] == "jerk"][0]
    tile = [r for r, i in menu._rects if i == jerk_idx][0]
    post_motion(tile.center)          # hover glow for the still
    hold(0.35)
    rec.still_req = "spawn_menu"
    post_click(tile.center)
    hold(0.5)
    post_key(pygame.K_ESCAPE)         # close the menu
    wait(lambda: not game.sandbox.show_menu, 5, "menu closed")
    hold(0.4)
    rec.still_req = "jerk_spawn"


def drive():
    try:
        from game.world.sandbox import MAP_ROOM

        # ---- through the sign menu into the Gray Room ------------------
        wait(lambda: game.state == "intro", 30, "intro")
        hold(0.5)
        post_click((640, 360))
        wait(lambda: game.state == "menu" and getattr(game, "menu3d", None)
             and game.menu3d.ok, 30, "menu")
        wait(lambda: game.menu3d.t > 3.2, 30, "drop-in")
        hold(0.4)

        # the logo sign hides the menu signs - break it first
        game.menu3d.set_mouse(game.menu3d.screen_of("logo"))
        hold(0.5)
        post_click(game.menu3d.screen_of("logo"))
        wait(lambda: game.menu3d.logo_broken, 8, "logo break")
        hold(1.8)

        # Sandbox sign: breaks AND opens Map Select
        post_click(game.menu3d.screen_of("Sandbox"))
        wait(lambda: game.state == "mapselect", 10, "map select")
        hold(1.0)
        rect = [r for n, r in game._map_cards() if n == MAP_ROOM][0]
        post_click(rect.center)
        wait(lambda: game.state == "sandbox" and game.sandbox is not None,
             20, "sandbox")
        # the recording owns the cheat arc: start clean, whatever the
        # settings file on disk says
        game.settings.invincibility = False
        game.settings.infinite_stamina = False
        game.settings.save()
        hold(1.4)
        rec.still_req = "hud_full"

        # ---- sprint: the stamina bar spends itself ---------------------
        KEYS.down.add(pygame.K_LSHIFT)
        KEYS.down.add(pygame.K_w)
        hold(1.9)
        rec.still_req = "sprint"
        KEYS.down.clear()
        hold(2.3)                       # stamina recovers

        # ---- a Jerk from the spawn menu, and take the beating ----------
        spawn_jerk_via_menu()
        wait(lambda: game.sandbox.player.health < 99.5, 10, "first hit")
        hold(1.0)
        rec.still_req = "beating"
        wait(lambda: game.sandbox.player.downed, 15, "knockdown")
        hold(0.9)
        rec.still_req = "knockout"

        # ---- invincibility ON before getting up ------------------------
        game.settings.invincibility = True
        game.settings.save()
        game.sandbox.notify("Invincibility ON")
        hp_at = game.sandbox.player.health
        wait(lambda: not game.sandbox.player.downed, 8, "revive")
        hold(0.6)
        rec.still_req = "invincible_on"
        hold(4.4)                       # the Jerk keeps swinging
        rec.still_req = "no_damage"
        hp_now = game.sandbox.player.health
        print(f"[gameplay] health with invincibility: {hp_at:.0f} -> "
              f"{hp_now:.0f} (must not drop)")
        hold(1.4)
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
    rf.game = game                     # for the Recorder's status prints
    rec = rf.Recorder(OUT / "gameplay.mp4")
    rf.rec = rec

    # controllable keyboard + look-gain
    pygame.key.get_pressed = lambda: KEYS
    pygame.key.get_mods = lambda: 0
    pygame.mouse.get_pressed = lambda: (0, 0, 0)
    pygame.event.get_grab = lambda: True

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
    rf.write_stills(rec.stills, OUT)
    print("done")


if __name__ == "__main__":
    main()
