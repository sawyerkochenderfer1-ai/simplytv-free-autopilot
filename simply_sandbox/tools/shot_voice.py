"""Voice-line proof shots: NPCs frozen mid-word, subtitle on screen.

Same pinned close-up rig as shot_mouth.py (fixed world spots, auto-framed
with a cavity probe). Then a recorded line is queued on the NPC and the
still is taken the moment the lip-sync drives the mouth widest - so the
picture shows the viseme the audio is actually on, with the subtitle the
sandbox posted for the line.

Run from the project root:  python3 tools/shot_voice.py
Writes npc_speaking_citizen.png / npc_speaking_jerk.png into ../footage/.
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

import numpy as np
import pygame

import record_footage as rf
import record_gameplay as rg

OUT = ROOT.parent.parent / "footage"

NPC_AT = np.array([0.0, 0.0, 10.5], dtype=np.float32)
CAM_AT = np.array([0.0, 0.0, 11.12], dtype=np.float32)
def m_clamp(v, lo, hi):
    return max(lo, min(hi, v))


PX_PER_DEG = 10.5                # measured: raising pitch drops the subject
PITCH = {"v": 0.0}


def drive():
    try:
        from game.world.sandbox import MAP_ROOM
        from game.world.face import FacePose

        # ---- to the sandbox ---------------------------------------------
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
        rg.hold(1.0)

        sb = rg.game.sandbox
        p = sb.player
        sb.humans.clear()

        state = {"npc": None, "trigger": None, "hold_face": None}

        def apply():
            npc = state["npc"]
            if npc is None:
                return
            trig = state["trigger"]
            if (trig is not None and rg.rec.still_req is None
                    and npc.face.mouth_open > trig[1]):
                rg.rec.still_req = trig[0]   # grab THIS frame at flip
                state["trigger"] = None
                state["snap"] = (npc.pos.copy(), npc.yaw, npc.viseme,
                                 npc.viseme_w, p.pos.copy(), p.yaw,
                                 p.pitch, getattr(npc, "state", "?"),
                                 rg.game.sandbox is sb,
                                 npc in sb.humans, len(sb.humans),
                                 npc in getattr(rg.game.sandbox, "humans",
                                                 []),
                                 getattr(p, "health", -1),
                                 npc.speaking, npc.say_timer,
                                 npc.face.mouth_open, npc.fear)
            npc.pos = NPC_AT.copy()
            npc.yaw = 90.0                # face +Z: at the camera, lit
            # Fleeing/hunting NPCs steer their HEAD away from the pin;
            # zero it so the face always meets the lens in the stills.
            npc.pose.head_yaw = 0.0
            npc.pose.head_pitch = 0.0
            npc.head_yaw_off = 0.0
            if state["hold_face"] is not None:
                npc.face = state["hold_face"]
            elif not npc.speaking:
                fp = FacePose()
                npc.face = fp
            p.pos = CAM_AT.copy()
            p.yaw = -90.0                 # look toward -Z, at the face
            p.pitch = PITCH["v"]

        real_draw = sb.draw

        def draw(screen):
            apply()
            real_draw(screen)

        sb.draw = draw

        def frame_and_shoot(spawn, line, still, threshold):
            sb.humans.clear()
            sb.utterances.clear()
            npc = spawn()
            state["npc"] = npc
            rg.wait(lambda: npc in sb.humans, 5, "npc spawned")
            rg.hold(3.0)                  # spawn-in

            # auto-frame on a wide-open probe mouth. The forced pose has
            # to survive the per-frame pin, so it travels through state.
            fp = FacePose()
            fp.mouth_open = 1.0
            state["hold_face"] = fp
            rg.hold(0.9)
            rg.rec.still_req = "_probe"
            rg.hold(0.5)
            state["hold_face"] = None
            probe = rg.rec.stills.pop("_probe", None)
            if probe is not None:
                img = probe.astype(np.int32)
                b, g, r = img[..., 0], img[..., 1], img[..., 2]
                cavity = ((np.maximum(np.maximum(r, g), b) < 70)
                          & (r - g > 6))
                band = np.zeros_like(cavity)
                band[150:680, 300:980] = True
                cavity &= band
                n = int(cavity.sum())
                if 40 < n < 4000:
                    cy = float(np.nonzero(cavity)[0].mean())
                    PITCH["v"] -= m_clamp((cy - 380.0) / PX_PER_DEG,
                                          -3.0, 3.0)
                    print(f"DBG probe: cavity {int(cavity.sum())}px "
                          f"cy {cy:.0f} -> pitch {PITCH['v']:.2f}")
                else:
                    print(f"DBG probe: no cavity found "
                          f"({int(cavity.sum())}px) - pitch unchanged")

            # queue the recorded line and grab the widest moment
            npc.voice_cd = 0.0
            npc.request_voice(line)
            rg.wait(lambda: npc.speaking, 3, "speech started")
            print(f"DBG subtitle: {sb.dialogue!r} ({sb.dialogue_name})")
            peak = [0.0]

            def loud():
                peak[0] = max(peak[0], npc.viseme)
                return False

            import threading as _th
            _th.Thread(target=lambda: (rg.hold(2.4), loud()),
                       daemon=True).start()

            state["trigger"] = (still, threshold)
            try:
                rg.wait(lambda: state["trigger"] is None, 2.5,
                        "viseme peak")
            except Exception:
                print(f"DBG no frame over {threshold}; peak was "
                      f"{peak[0]:.2f} - shooting anyway")
                state["trigger"] = None
                rg.rec.still_req = still
            rg.wait(lambda: rg.rec.still_req is None, 2, "grab")
            rg.hold(0.2)
            snap = state.get("snap")
            if snap:
                print(f"DBG {still} SNAPSHOT npc.pos={np.round(snap[0],2)} "
                      f"yaw={snap[1]:.0f} viseme={snap[2]:.2f} "
                      f"viseme_w={snap[3]:.2f} cam={np.round(snap[4],2)} "
                      f"cam_yaw={snap[5]:.0f} pitch={snap[6]:.2f} "
                      f"state={snap[7]} sb_is_current={snap[8]} "
                      f"in_sb_humans={snap[9]} n_humans={snap[10]} "
                      f"in_game_sb={snap[11]} player_hp={snap[12]:.0f} "
                      f"speaking={snap[13]} say_timer={snap[14]:.2f} "
                      f"face_open={snap[15]:.2f} fear={snap[16]:.2f}")
            rg.hold(2.5)                  # let the line finish

        from game.world.entities import Human
        frame_and_shoot(
            lambda: sb.spawn_human(NPC_AT.copy(), age="adult"),
            "Help! I'm getting out of here!",
            "npc_speaking_citizen", 0.55)
        # Violence off for the jerk still: a mid-punch lunge hides the
        # face behind the arms. The line is force-queued either way, so
        # the proof is the calm face lip-syncing it with the subtitle up.
        sb.settings.violence = False
        sb.set_violence(False)
        frame_and_shoot(
            lambda: sb.spawn_jerk(NPC_AT.copy()),
            "Come here!",
            "npc_speaking_jerk", 0.25)
        sb.settings.violence = True
        sb.set_violence(True)

        rg.hold(0.5)
    except Exception:
        import traceback
        traceback.print_exc()
    finally:
        rg.game.running = False


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    from game.app import Game

    rg.game = Game()
    rg.rec = rf.Recorder(OUT / "npc_voice_shots.mp4")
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
    rf.write_stills(rg.rec.stills, OUT)
    print("done")


if __name__ == "__main__":
    main()
