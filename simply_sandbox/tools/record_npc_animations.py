"""Render a short in-engine preview of the 20261221-01 NPC animation pass.

Run from the project root:
    python3 tools/record_npc_animations.py

The capture uses the real OpenGL Sandbox renderer and real NPC pose code,
then writes a labelled looping GIF next to this project folder.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import math
from pathlib import Path

import numpy as np
import pygame
from OpenGL.GL import (GL_PACK_ALIGNMENT, GL_RGB, GL_UNSIGNED_BYTE,
                       glFinish, glPixelStorei, glReadPixels)
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(ROOT))

from game.app import Game
from game.settings import FACE_CURRENT, NPC_RIG_CURRENT
from game.world.drunko import Drunko
from game.world.entities import Human, Jerk, Police, Weirdo
from game.world.shopkeeper import Shopkeeper

OUT = ROOT.parent / "Simply_Sandbox_Beta_Test_Build_20261221-01_NPC_Animations.gif"
FPS = 12.5
FRAMES = 66
DT = 1.0 / FPS
WIDTH = 960
HEIGHT = 540


def _fonts():
    regular = ROOT / "assets/fonts/Poppins-Regular.ttf"
    semibold = ROOT / "assets/fonts/Poppins-SemiBold.ttf"
    return (ImageFont.truetype(str(regular), 18),
            ImageFont.truetype(str(semibold), 20),
            ImageFont.truetype(str(regular), 13))


def _label_frame(rgb, fonts, t):
    image = Image.fromarray(rgb, "RGB").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    image = image.convert("RGBA")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    # Restrained title and footer bands keep the real game render visible.
    d.rectangle((0, 0, WIDTH, 45), fill=(12, 15, 21, 208))
    d.rectangle((0, HEIGHT - 58, WIDTH, HEIGHT), fill=(12, 15, 21, 220))
    regular, semi, small = fonts
    d.text((24, 8), "SIMPLY SANDBOX  /  NPC MOTION PASS", font=semi,
           fill=(245, 247, 250, 255))
    d.text((WIDTH - 239, 13), "BETA 20261221-01", font=small,
           fill=(168, 205, 228, 255))
    d.line((24, 45, WIDTH - 24, 45), fill=(85, 174, 211, 190), width=2)

    actors = [
        ("Human", "WALK", 0),
        ("Jerk", "SPRINT", 1),
        ("Police", "RUN", 2),
        ("Weirdo", "PANIC", 3),
        ("Drunko", "STUMBLE", 4),
        ("Shopkeeper", "GESTURE", 5),
    ]
    world_x = [-4.10, -2.46, -0.82, 0.82, 2.46, 4.10]
    # Camera is centred on the lineup; use the perspective projection to put
    # captions under each model rather than spreading them evenly by guess.
    tan_v = math.tan(math.radians(48.0) / 2.0)
    aspect = WIDTH / HEIGHT
    depth = 6.70
    half_width = depth * tan_v * aspect
    for (name, action, _), x in zip(actors, world_x):
        cx = int(WIDTH * (0.5 + x / (2.0 * half_width)))
        name_box = d.textbbox((0, 0), name, font=regular)
        action_box = d.textbbox((0, 0), action, font=small)
        name_w = name_box[2] - name_box[0]
        action_w = action_box[2] - action_box[0]
        d.text((cx - name_w // 2, HEIGHT - 54), name, font=regular,
               fill=(245, 247, 250, 255))
        d.text((cx - action_w // 2, HEIGHT - 31), action, font=small,
               fill=(120, 198, 226, 255))
    # Progress tick: a subtle moving accent makes the loop's time progression
    # legible without adding a UI element from the game itself.
    bar_l, bar_r = 24, WIDTH - 24
    d.rounded_rectangle((bar_l, HEIGHT - 5, bar_r, HEIGHT - 2), radius=2,
                        fill=(48, 58, 68, 220))
    px = int(bar_l + (bar_r - bar_l) * (t % (FRAMES * DT)) / (FRAMES * DT))
    d.rounded_rectangle((bar_l, HEIGHT - 5, max(bar_l + 3, px), HEIGHT - 2),
                        radius=2, fill=(95, 190, 224, 255))
    return Image.alpha_composite(image, overlay).convert("RGB")


def _pose_step(npc, player, dt):
    """Advance only animation state; keep the showcase lineup in place."""
    # `_animate` is the exact production pose/face composer. The AI and root
    # movement stay paused so the six characters remain framed as a gallery.
    npc.idle_time += dt
    npc._animate(dt, player)
    if isinstance(npc, Drunko):
        npc._animate_drunk_layer(dt)


def main():
    game = Game()
    game.settings.msaa = 0
    game.settings.fov = 48.0
    game.settings.render_scale = 1.0
    game.settings.night = False
    game.settings.face_style = FACE_CURRENT
    game.settings.npc_rig = NPC_RIG_CURRENT
    game.enter_sandbox("room")
    sb = game.sandbox

    # A controlled gallery: shared Human, hostile Jerk, officer, Weirdo,
    # Drunko and cashier, each showing a distinct movement/gesture layer.
    xs = (-4.10, -2.46, -0.82, 0.82, 2.46, 4.10)
    actors = [
        Human((xs[0], 0, 0), name="Human"),
        Jerk((xs[1], 0, 0)),
        Police((xs[2], 0, 0)),
        Weirdo((xs[3], 0, 0)),
        Drunko((xs[4], 0, 0)),
        Shopkeeper((xs[5], 0, 0)),
    ]
    states = (Human.STATE_WANDER, Human.STATE_HUNT, Human.STATE_FETCH,
              Human.STATE_FLEE, Human.STATE_WANDER, Human.STATE_TALK)
    speeds = (1.35, 3.65, 3.45, 4.0, 0.78, 0.0)
    for i, (npc, state, speed) in enumerate(zip(actors, states, speeds)):
        npc.pos[:] = (xs[i], 0.0, 0.0)
        npc.yaw = 90.0                    # face the showcase camera (+Z)
        npc.state = state
        npc.vel[:] = (0.0, 0.0, speed)
        npc.idle_time = i * 0.73           # de-synchronise the cycles
        if isinstance(npc, Drunko):
            npc.next_stumble = 1.15       # include a visible recovery beat
        if isinstance(npc, Weirdo):
            npc._animate_face(0.0, sb.player)

    sb.humans = actors
    sb.props = []
    sb.player.pos[:] = (0.0, 0.0, 7.25)
    sb.player.yaw = -90.0
    sb.player.pitch = -0.07
    sb.cam_override = (np.array((0.0, 1.85, 7.25), dtype=np.float32),
                       np.array((0.0, 0.92, 0.0), dtype=np.float32))
    sb.third_person = False
    sb.settings.fov = 48.0

    width, height = game.screen.get_size()
    frames = []
    fonts = _fonts()
    glPixelStorei(GL_PACK_ALIGNMENT, 1)
    try:
        for i in range(FRAMES):
            t = i * DT
            for npc in actors:
                _pose_step(npc, sb.player, DT)
            sb.draw(game.screen)
            glFinish()
            raw = glReadPixels(0, 0, width, height, GL_RGB, GL_UNSIGNED_BYTE)
            rgb = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)[::-1]
            frames.append(_label_frame(rgb.copy(), fonts, t))
            pygame.display.flip()
        OUT.parent.mkdir(parents=True, exist_ok=True)
        frames[0].save(OUT, save_all=True, append_images=frames[1:],
                       duration=round(1000 / FPS), loop=0, optimize=True,
                       disposal=2)
        print(f"Saved {OUT} ({len(frames)} frames, {WIDTH}x{HEIGHT}, "
              f"{len(frames) / FPS:.1f}s)")
    finally:
        sb.destroy()
        pygame.quit()


if __name__ == "__main__":
    main()
