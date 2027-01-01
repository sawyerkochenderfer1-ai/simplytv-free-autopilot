#!/usr/bin/env python3
"""Record footage for Beta Test Build 20261125-02.

Runs the real game headless and drives it with BOTH inputs - scripted keys for
the walking shots, and a fake Xbox pad for the controller shots - so what the
video shows is the actual input path, not a simulation of it.

    python3 tools/record_car2.py [--out DIR]

The script:

  1. the new car, from every angle: nose, side, tail, three-quarter
  2. the gearbox: first through fifth, on the road, with the tacho climbing
  3. brake lights, then a handbrake slide with tyre smoke
  4. night, with the headlights doing the work
  5. a crash: airbag, and what it saves you
  6. the Controls sheet, all three pages
  7. the pad, driving the car
  8. the Jerk and the locked door, unchanged from 20261125-01
"""

import math
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np            # noqa: E402
import pygame                 # noqa: E402

OUT = (Path(sys.argv[sys.argv.index("--out") + 1])
       if "--out" in sys.argv else ROOT.parent.parent / "footage")

FPS = 30.0


class Recorder:
    def __init__(self, out_path, fps=FPS):
        import cv2
        self.fps = fps
        self.writer = cv2.VideoWriter(
            str(out_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (1280, 720))
        self.written = 0
        self.t0 = time.perf_counter()
        self.t_last = 0.0
        self.stills = {}
        self.still_req = None

    def grab(self):
        surf = pygame.display.get_surface()
        if surf is None:
            return
        w, h = surf.get_size()
        from OpenGL.GL import (GL_PACK_ALIGNMENT, GL_RGB, GL_UNSIGNED_BYTE,
                               glPixelStorei, glReadPixels)
        glPixelStorei(GL_PACK_ALIGNMENT, 1)
        data = glReadPixels(0, 0, w, h, GL_RGB, GL_UNSIGNED_BYTE)
        arr = np.frombuffer(data, np.uint8).reshape(h, w, 3)[::-1]
        bgr = np.ascontiguousarray(arr[:, :, ::-1])
        t = time.perf_counter() - self.t0
        n = max(1, int(round((t - self.t_last) * self.fps)))
        for _ in range(n):
            self.writer.write(bgr)
            self.written += 1
        self.t_last = t
        if self.still_req:
            self.stills[self.still_req] = bgr.copy()
            print(f"[{t:6.2f}s] still '{self.still_req}'", flush=True)
            self.still_req = None

    def close(self):
        self.writer.release()
        print(f"video frames written: {self.written} ({self.t_last:.1f}s)")


class ScriptedKeys:
    def __init__(self):
        self.down = set()

    def __call__(self, *a, **k):
        return self

    def __getitem__(self, key):
        return key in self.down

    def press(self, *keys):
        self.down.update(keys)

    def release(self, *keys):
        self.down.difference_update(keys)

    def clear(self):
        self.down.clear()


class FakePad:
    """A controller the game cannot tell from a real one.

    Same surface GamePad exposes, so the sandbox's controller code path runs
    for real: analogue triggers, stick steering, button edges, rumble calls.
    """

    def __init__(self):
        from game.controls.gamepad import PadState
        self.state = PadState()
        self.state.connected = True
        self.state.name = "Xbox Controller"
        self.enabled = True
        self.rumbles = []

    def scan(self):
        return True

    def poll(self):
        return self.state

    def look(self, dt):
        return (self.state.rx * 165.0 * dt, self.state.ry * 165.0 * dt)

    def rumble(self, lo, hi, ms):
        self.rumbles.append((lo, hi, ms))

    def reset(self):
        st = self.state
        st.lx = st.ly = st.rx = st.ry = st.lt = st.rt = 0.0
        st.held = set()
        st.pressed = set()
        st.released = set()
        st.trig_pressed = set()


rec = None
game = None
keys = None
pad = None


def step(seconds, keys_down=(), pad_kw=None):
    keys.clear()
    keys.press(*keys_down)
    if pad is not None:
        pad.reset()
        for k, v in (pad_kw or {}).items():
            setattr(pad.state, k, v)
    n = int(round(seconds * FPS))
    for _ in range(n):
        game.frame(1.0 / FPS)
        rec.grab()
        if pad is not None:
            # edge sets are per-frame
            pad.state.pressed = set()
            pad.state.trig_pressed = set()


def heal():
    """Undo the consequence of a crash between scenes.

    A real collision empties the health bar and knocks the player out, and
    the knock-out draws a red veil over the WHOLE screen - HUD included.
    On a shoot that veil then sits over every following scene, which is how
    a car-upgrade video ended up looking like it was shot through a red
    filter. Each crash scene is a separate beat, so the player is put back
    together before the next one.
    """
    sb = game.sandbox
    sb.player.health = 100.0
    sb.player.downed = False
    sb.player.hurt_flash = 0.0
    sb.player.hit_blocked = 0.0
    if getattr(sb.player, "down_timer", 0.0):
        sb.player.down_timer = 0.0


def still(name):
    """Grab the next frame as a named still.

    Deliberately does NOT go through step(): step() clears the held keys
    first, so taking a still in the middle of a run released the throttle
    and every later frame of that run was a car coasting to a stop. Here the
    simulation simply advances one frame with whatever is already held.
    """
    rec.still_req = name
    game.frame(1.0 / FPS)
    rec.grab()


def look_at(eye, target):
    eye = np.asarray(eye, np.float32)
    target = np.asarray(target, np.float32)
    game.sandbox.player.pos[:] = np.array([eye[0], eye[1] - 1.68, eye[2]],
                                          np.float32)
    game.sandbox.player.view_height = 1.68
    d = target - eye
    game.sandbox.player.yaw = math.degrees(math.atan2(float(d[2]), float(d[0])))
    game.sandbox.player.pitch = math.degrees(
        math.asin(float(d[1]) / float(np.linalg.norm(d))))


def main():
    global rec, game, keys, pad
    import cv2

    pygame.init()
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
    pygame.display.gl_set_attribute(
        pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)
    pygame.display.set_mode((1280, 720), pygame.OPENGL | pygame.DOUBLEBUF)

    from game.app import Game
    from game.world.entities import Jerk
    from game.world.sandbox import MAP_CITY

    OUT.mkdir(parents=True, exist_ok=True)
    rec = Recorder(OUT / "simply_sandbox_car_upgrade.mp4")
    keys = ScriptedKeys()
    pygame.key.get_pressed = keys

    print("booting...", flush=True)
    game = Game()
    game.enter_sandbox(map_name=MAP_CITY)
    sb = game.sandbox
    pad = FakePad()
    sb.pad = pad
    game.pad = pad

    car = sb.spawn_car()
    car.pos[:] = np.array([-2.9, 0.0, 8.0], np.float32)
    car.yaw = 0.0
    c = np.array(car.pos, np.float32)

    # ---- 1. the car itself -----------------------------------------
    # Shot in THIRD PERSON. In first person the player's own fist is a
    # viewmodel clamped to the camera and it sits in the bottom-right corner
    # of every frame - fine in play, but it is a black slab across every
    # beauty shot of the car. Third person also draws the player's full body
    # and skips the fist entirely.
    sb.third_person = True

    def beauty(eye_off, tgt_off, name, hold=1.0):
        """Frame the car from a fixed camera, independent of the player."""
        sb.cam_override = (c + np.asarray(eye_off, np.float32),
                           c + np.asarray(tgt_off, np.float32))
        step(hold)
        still(name)

    beauty((3.9, 1.75, 4.6), (0.0, 0.70, 0.2), "01_new_car_front", 1.2)
    beauty((6.2, 1.15, 0.0), (0.0, 0.74, 0.0), "02_side_profile")
    beauty((-3.9, 1.85, -4.8), (0.0, 0.70, 0.0), "03_rear_three_quarter")
    beauty((3.1, 0.80, 3.3), (0.0, 0.55, 0.6), "04_headlights_and_splitter")
    sb.cam_override = None
    sb.third_person = False

    # ---- 2. the gearbox --------------------------------------------
    # The City's road gives about 100 m from the west wall to the east one,
    # which is enough to reach 3rd from a standstill and no more. Rather than
    # film a car pinned against a wall reading 0 km/h, 1st-3rd are shot from
    # a standstill and 4th-5th from a rolling start - a real upshift either
    # way, and the speedometer tells the truth in every frame.
    sb.enter_car(car)
    car.set_door_locked(True)

    def run_from(x, speed_kmh=0.0, gear=1):
        car.pos[:] = np.array([x, 0.0, 8.0], np.float32)
        car.yaw = 0.0
        car.speed = speed_kmh / 3.6
        car.gear = gear
        car.pos[1] = 0.0

    # 1st through 3rd: one standing start, shot as each ratio comes up. The
    # car reaches 3rd at about 66 km/h after 4 s and has ~60 m of road left.
    run_from(-49.0)
    keys.clear()
    keys.press(pygame.K_w)
    for gear_wanted in (2, 3):
        for _ in range(int(5.0 * FPS)):
            game.frame(1.0 / FPS)
            rec.grab()
            if car.gear >= gear_wanted:
                break
        still(f"0{4 + gear_wanted}_gear_{gear_wanted}")
        print(f"  gear {gear_wanted} at {car.speed * 3.6:.0f} km/h",
              flush=True)
    keys.clear()

    # 4th and 5th from a rolling start, low enough that they actually shift
    # before the far kerb: 4th comes in around 92 km/h, 5th around 132.
    for gear_wanted, start_kmh, start_gear in ((4, 70.0, 3), (5, 118.0, 4)):
        run_from(-49.0, start_kmh, start_gear)
        keys.clear()
        keys.press(pygame.K_w)
        for _ in range(int(4.5 * FPS)):
            game.frame(1.0 / FPS)
            rec.grab()
            if car.gear >= gear_wanted:
                break
        still(f"0{4 + gear_wanted}_gear_{gear_wanted}")
        print(f"  gear {gear_wanted} at {car.speed * 3.6:.0f} km/h",
              flush=True)
    keys.clear()
    step(0.5, keys_down=(pygame.K_s,))
    still("09a_brake_lights")
    step(1.2, keys_down=(pygame.K_s,))

    # ---- 3. a handbrake slide, with smoke ---------------------------
    # Shot on the City road with a fixed camera standing on the pavement,
    # close to the car. A chase camera swings INTO its own subject through
    # a handbrake turn, and the Gray Walled Room is featureless grey, so
    # neither sells the smoke.
    heal()
    car.pos[:] = np.array([-16.0, 0.0, 8.0], np.float32)
    car.yaw = 0.0
    car.speed = 0.0
    car.gear = 1
    sb.third_person = False

    def track(off_eye, off_tgt):
        """A side-on camera that FOLLOWS the car.

        A fixed camera loses the car the moment it accelerates: three
        seconds of full throttle is 40 m down the road and the subject has
        left the frame. This one rides alongside instead.
        """
        sb.cam_override = (
            car.pos + np.asarray(off_eye, np.float32),
            car.pos + np.asarray(off_tgt, np.float32))

    # rolling alongside while it builds speed
    keys.clear()
    keys.press(pygame.K_w)
    for _ in range(int(3.0 * FPS)):
        track((-5.5, 2.9, 11.0), (0.0, 0.65, 0.0))
        game.frame(1.0 / FPS)
        rec.grab()
    # handbrake + full lock, camera now slightly behind the slide
    keys.clear()
    keys.press(pygame.K_a, pygame.K_SPACE)
    peak = 0
    shot_at = int(0.5 * FPS)
    # Both stills are taken INSIDE the slide: tyre smoke only lives about
    # 1.5 s, so asking for the frame after the loop had finished gave an
    # empty road and a car already rolled to a stop.
    smoke_shot = int(1.0 * FPS)
    for i in range(int(1.9 * FPS)):
        track((-6.5, 3.1, 9.5), (0.0, 0.65, 0.0))
        game.frame(1.0 / FPS)
        rec.grab()
        peak = max(peak, sb.effects.live())
        if i == shot_at:
            still("10_handbrake_slide")
            print(f"  slide still at {abs(car.speed) * 3.6:.0f} km/h, "
                  f"{sb.effects.live()} particles", flush=True)
        elif i == smoke_shot:
            # The smoke is emitted at the rear axle and STAYS THERE while the
            # car drives out of it, so a camera locked to the car frames an
            # empty road. Aim between the two: car on one side, its own tyre
            # smoke hanging where it slid on the other.
            live = [q for q in sb.effects.parts if q.life > 0.0]
            puff = (np.mean([q.pos for q in live], axis=0) if live
                    else car.pos.copy())
            mid = (car.pos + puff) * 0.5
            sb.cam_override = (
                mid + np.array([-1.5, 4.2, 12.5], np.float32),
                mid + np.array([1.0, 0.5, -1.5], np.float32))
            still("11_tyre_smoke")
            print(f"  smoke still at {sb.effects.live()} particles",
                  flush=True)
    print("particles at peak of slide:", peak, flush=True)
    track((-7.0, 3.3, 10.5), (0.0, 0.65, 0.0))
    still("12_slide_from_outside")
    sb.cam_override = None
    keys.clear()

    # ---- 4. night ---------------------------------------------------
    sb.settings.night = True
    car.pos[:] = np.array([-30.0, 0.0, 8.0], np.float32)
    car.yaw = 0.0
    car.speed = 0.0
    car.gear = 1
    keys.clear()
    keys.press(pygame.K_w)
    for _ in range(int(1.8 * FPS)):
        game.frame(1.0 / FPS)
        rec.grab()
    # From OUTSIDE and to the side: a chase camera at night shows a black
    # windscreen and very little else, and the whole point of this scene is
    # the beams on the road.
    sb.cam_override = (
        np.array([car.pos[0] - 2.0, 2.35, car.pos[2] + 6.4], np.float32),
        np.array([car.pos[0] + 9.0, 0.30, car.pos[2] - 0.4], np.float32))
    step(0.5)
    still("13_night_driving")

    # close on the nose, beams filling the road
    sb.cam_override = (
        np.array([car.pos[0] + 1.7, 1.20, car.pos[2] + 5.2], np.float32),
        np.array([car.pos[0] + 13.0, 0.14, car.pos[2] + 0.9], np.float32))
    step(0.4)
    still("14_night_headlights")
    sb.cam_override = None
    sb.settings.night = False
    keys.clear()

    # ---- 5. the crash, and the airbag --------------------------------
    # Repair the car first: this is a fresh 20 m/s hit into a wall, not a
    # continuation of whatever happened above.
    car.airbag_deployed = False
    car.airbag_t = 0.0
    heal()
    sb.enter_car(car)
    car.pos[:] = np.array([-34.0, 0.0, 8.0], np.float32)
    car.yaw = 0.0
    car.speed = 19.0
    from game.world.entities import AABB
    wall = AABB((-20.0, 1.2, 8.0), (0.8, 2.4, 7.0))
    sb.static_colliders.append(wall)
    keys.clear()
    keys.press(pygame.K_w)
    for i in range(int(1.6 * FPS)):
        game.frame(1.0 / FPS)
        rec.grab()
        if car.airbag_deployed and i > 0:
            break
    # Look at the wreck from outside: from the driver's seat the airbag is
    # a white sphere in your face, and a knocked-out player is behind a
    # red veil that would sit over every later scene.
    sb.cam_override = (
        np.array([car.pos[0] + 4.6, 2.15, car.pos[2] + 5.4], np.float32),
        car.pos + np.array([0.0, 0.85, 0.0], np.float32))
    step(0.6)
    still("15_crash_airbag")
    print("crash: airbag", car.airbag_deployed, "hp",
          round(sb.player.health), flush=True)
    sb.static_colliders.remove(wall)
    keys.clear()
    keys.press(pygame.K_s)
    step(1.4)
    still("16_after_the_crash")
    sb.cam_override = None
    keys.clear()

    # ---- 5b. put the player back together ---------------------------
    # The crash above is a real one: it empties the health bar and knocks
    # the player out, which draws a red veil over EVERYTHING afterwards.
    # The remaining scenes are about menus and the pad, not the injuries,
    # so the player is healed and stood back up before they are shot.
    if sb.driver_car is not None:
        sb.exit_car(sb.driver_car)
    heal()
    sb.player.pos[:] = np.array([-2.9, 0.0, 4.0], np.float32)
    sb.player.yaw = 90.0
    sb.player.pitch = 0.0
    sb.third_person = False
    sb.cam_override = None
    step(0.4)

    # ---- 6. the Controls sheet --------------------------------------
    keys.clear()
    for page, name in ((0, "17_controls_on_foot"),
                       (1, "18_controls_driving"),
                       (2, "19_controls_camera")):
        game.open_controls(page)
        for _ in range(4):
            game.frame(1.0 / FPS)
            rec.grab()
        still(name)
    game.close_controls()
    step(0.4)

    # ---- 7. the pad --------------------------------------------------
    sb.exit_car(car)
    car.pos[:] = np.array([-44.0, 0.0, 8.0], np.float32)
    car.yaw = 0.0
    car.speed = 0.0
    car.gear = 0
    sb.enter_car(car)
    pad.state.rt = 1.0                      # analogue throttle
    for _ in range(int(2.6 * FPS)):
        game.frame(1.0 / FPS)
        rec.grab()
    still("20_pad_throttle")
    pad.state.rt = 0.7
    pad.state.lx = 1.0                      # stick steering
    for _ in range(int(1.2 * FPS)):
        game.frame(1.0 / FPS)
        rec.grab()
    still("21_pad_steering")
    pad.reset()

    # the pad's Y button locks the door
    pad.state.pressed = {"y"}
    game.frame(1.0 / FPS)
    rec.grab()
    pad.state.pressed = set()
    still("22_pad_locked")

    # ---- 8. the Jerk and the locked door -----------------------------
    # Shot in third person from the pavement: the player is thrown out of
    # the car at the end, and a first-person camera follows them up into
    # empty sky with its own fist in the corner of the frame - which is
    # exactly what the last three stills used to be.
    sb.settings.violence = True
    sb.settings.ignored_by_npcs = False
    heal()
    car.set_door_locked(True)
    car.stage = None
    car.pos[:] = np.array([-12.0, 0.0, 8.0], np.float32)
    car.yaw = 0.0
    car.speed = 0.0
    car.gear = 0
    sb.player.pos[:] = np.array([-12.0, 0.0, 3.0], np.float32)
    sb.player.yaw = 0.0
    sb.player.pitch = 0.0
    sb.third_person = True
    foe = Jerk(np.array([car.pos[0] + 4.5, 0.0, car.pos[2]], np.float32))
    foe.hostile = True
    sb.humans.append(foe)
    saw_rattle = saw_smash = False
    pad.reset()
    for _ in range(int(9.0 * FPS)):
        game.frame(1.0 / FPS)
        rec.grab()
        if car.stage == "rattle" and not saw_rattle:
            saw_rattle = True
            sb.cam_override = (
                np.array([car.pos[0] + 1.5, 2.4, car.pos[2] + 7.5],
                         np.float32),
                np.array([car.pos[0] + 3.0, 1.0, car.pos[2]], np.float32))
            still("23_he_tries_the_handle")
        if car.stage == "smash" and not saw_smash:
            saw_smash = True
            still("24_window_goes")
        if car.jerk_driving:
            break
    print("lock rule intact: rattle", saw_rattle, "smash", saw_smash,
          "glass out", car.window_broken, flush=True)
    for _ in range(int(1.6 * FPS)):
        game.frame(1.0 / FPS)
        rec.grab()
    sb.cam_override = (
        np.array([car.pos[0] - 7.5, 2.5, car.pos[2] + 5.5], np.float32),
        car.pos + np.array([0.0, 0.8, 0.0], np.float32))
    still("25_jerk_drives_off")

    rec.close()
    for name, img in rec.stills.items():
        p = OUT / f"{name}.png"
        cv2.imwrite(str(p), img)
        print("wrote", p)
    print("done")


if __name__ == "__main__":
    main()
