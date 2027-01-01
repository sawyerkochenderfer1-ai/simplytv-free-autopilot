"""Behavior checks + stills for the 02 build's menu/console changes.

Asserts, in-game:
  * menu tile click selects but does NOT spawn
  * a click outside the open menu closes it without spawning
  * the next world click spawns the selected thing (prop and NPC)
  * G selects Human
  * the console runs `spawn shopkeeper` (hidden: notify never names him)
  * `help` lists commands but never the shopkeeper

Stills: cmd_spawnmenu.png, cmd_console.png, cmd_keeper.png
Run from the project root:  python3 tools/shot_cmds.py
"""

import os
import sys
import threading
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pygame

import record_footage as rf
import record_gameplay as rg

OUT = ROOT.parent.parent / "footage"

RESULTS = []


def check(name, cond):
    RESULTS.append((name, bool(cond)))
    print(f"CHK {name}: {'PASS' if cond else 'FAIL'}")


def post_char(ch):
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN,
                                         {"key": 0, "unicode": ch, "mod": 0}))
    pygame.event.post(pygame.event.Event(pygame.KEYUP,
                                         {"key": 0, "unicode": ch, "mod": 0}))


def post_type(text):
    for ch in text:
        post_char(ch)
        rg.hold(0.03)


def drive():
    try:
        from game.world.sandbox import MAP_ROOM, ITEMS

        rg.wait(lambda: rg.game.state == "intro", 30, "intro")
        rg.hold(0.5)
        rg.post_click((640, 360))
        rg.wait(lambda: rg.game.state == "menu" and getattr(rg.game, "menu3d",
                                                            None)
                and rg.game.menu3d.ok, 30, "menu")
        rg.wait(lambda: rg.game.menu3d.t > 3.2, 30, "drop-in")
        rg.hold(0.4)
        rg.game.menu3d.set_mouse(rg.game.menu3d.screen_of("logo"))
        rg.hold(0.5)
        rg.post_click(rg.game.menu3d.screen_of("logo"))
        rg.wait(lambda: rg.game.menu3d.logo_broken, 8, "logo break")
        rg.hold(1.8)
        rg.post_click(rg.game.menu3d.screen_of("Sandbox"))
        rg.wait(lambda: rg.game.state == "mapselect", 10, "map select")
        rg.hold(1.0)
        rect = [r for n, r in rg.game._map_cards() if n == MAP_ROOM][0]
        rg.post_click(rect.center)
        rg.wait(lambda: rg.game.state == "sandbox" and rg.game.sandbox,
                20, "sandbox")
        rg.hold(1.5)
        sb = rg.game.sandbox

        crate = [i for i, (k, _, _) in enumerate(ITEMS)
                 if k == "crate"][0]
        human = [i for i, (k, _, _) in enumerate(ITEMS)
                 if k == "human"][0]

        # ---- menu click selects, does not spawn --------------------------
        rg.post_key(pygame.K_TAB)
        rg.hold(0.6)
        rects = dict((i, r) for r, i in sb.spawn_menu._rects)
        check("menu open", sb.show_menu)
        n_props0, n_hum0 = len(sb.props), len(sb.humans)
        rg.post_click(rects[crate].center)
        rg.hold(0.4)
        check("tile click selects", sb.selected == crate)
        check("tile click does not spawn", len(sb.props) == n_props0)
        check("menu still open", sb.show_menu)
        rg.rec.still_req = "cmd_spawnmenu"
        rg.hold(0.4)

        # ---- outside click closes without spawning -----------------------
        rg.post_click((60, 690))
        rg.hold(0.4)
        check("outside click closes menu", not sb.show_menu)
        check("outside click does not spawn", len(sb.props) == n_props0)

        # ---- next world click spawns the selection -----------------------
        rg.post_click((640, 360))
        rg.hold(0.5)
        check("world click spawns crate", len(sb.props) == n_props0 + 1)

        # ---- select an NPC in the menu, spawn with a world click ---------
        rg.post_key(pygame.K_TAB)
        rg.hold(0.5)
        rects = dict((i, r) for r, i in sb.spawn_menu._rects)
        rg.post_click(rects[human].center)
        rg.hold(0.3)
        rg.post_key(pygame.K_TAB)      # close via TAB
        rg.hold(0.4)
        check("human selected", sb.selected == human)
        rg.post_click((640, 360))
        rg.hold(0.6)
        check("world click spawns human", len(sb.humans) == n_hum0 + 1)

        # ---- G selects human ----------------------------------------------
        rg.post_key(pygame.K_g)
        rg.hold(0.3)
        check("G selects human", sb.selected == human)

        # ---- console: help never names the shopkeeper ---------------------
        rg.post_key(pygame.K_SLASH)
        rg.hold(0.3)
        check("console open", sb.console.open)
        post_type("help")
        rg.post_key(pygame.K_RETURN)
        rg.hold(0.3)
        check("help lists spawn", "spawn <item>" in sb.hud_message)
        check("help hides shopkeeper",
              "hopkeeper" not in sb.hud_message)

        # ---- console: hidden shopkeeper spawn ------------------------------
        n_hum1 = len(sb.humans)
        rg.post_key(pygame.K_SLASH)
        rg.hold(0.3)
        post_type("spawn shopkeeper")
        rg.rec.still_req = "cmd_console"
        rg.hold(0.3)
        rg.post_key(pygame.K_RETURN)
        rg.hold(0.8)
        keepers = [h for h in sb.humans if getattr(h, "is_shopkeeper", False)]
        check("shopkeeper spawned", len(keepers) == 1)
        check("humans +1", len(sb.humans) == n_hum1 + 1)
        check("notify hides shopkeeper", "hopkeeper" not in sb.hud_message)
        rg.hold(1.2)
        rg.rec.still_req = "cmd_keeper"
        rg.hold(0.4)
    except Exception:
        import traceback
        traceback.print_exc()
    finally:
        rg.game.running = False


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    from game.app import Game

    rg.game = Game()
    rg.rec = rf.Recorder(OUT / "cmd_checks.mp4")
    rf.game = rg.game
    rf.rec = rg.rec

    pygame.key.get_pressed = lambda: rg.KEYS
    pygame.key.get_mods = lambda: 0
    pygame.mouse.get_pressed = lambda: (0, 0, 0)
    pygame.event.get_grab = lambda: True

    real_flip = pygame.display.flip

    def flip():
        try:
            rg.rec.grab()
        except Exception:
            import traceback
            traceback.print_exc()
        real_flip()

    pygame.display.flip = flip
    pygame.mouse.get_pos = lambda: rg.rec.mouse

    driver = threading.Thread(target=drive, daemon=True)
    driver.start()
    rg.game.run()
    driver.join(timeout=5)
    rg.rec.close()
    rg.rec.stills.pop("_probe", None)
    rf.write_stills(rg.rec.stills, OUT)
    bad = [n for n, ok in RESULTS if not ok]
    print("done -", "ALL PASS" if not bad else f"FAILURES: {bad}")


if __name__ == "__main__":
    main()
