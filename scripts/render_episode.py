"""Render one AI-written SimplyTV short through the real Human-model game scene.

Input: JSON manifest at SIMPLYTV_MANIFEST. Output: silent captioned VP9 WebM.
The staged set stays the Gray-walled Room; no prototype music is used.
"""
import os
os.environ.setdefault("SDL_VIDEODRIVER", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import json
import math
import re
import sys
from pathlib import Path

import cv2
import numpy as np
import pygame
from PIL import Image, ImageDraw, ImageFont
from OpenGL.GL import (GL_PACK_ALIGNMENT, GL_RGB, GL_UNSIGNED_BYTE,
                       glFinish, glPixelStorei, glReadPixels)

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("SIMPLY_SANDBOX_ROOT", HERE.parent / "simply_sandbox")).resolve()
sys.path.insert(0, str(ROOT))
OUT = Path(os.environ.get("SIMPLYTV_OUTPUT", "/tmp/simplytv_episode.webm"))
MANIFEST_PATH = Path(os.environ.get("SIMPLYTV_MANIFEST", "/tmp/simplytv_manifest.json"))
WIDTH, HEIGHT, FPS = 854, 480, 24
OVERLAY_WIDTH, OVERLAY_HEIGHT = 960, 540

with MANIFEST_PATH.open("r", encoding="utf-8") as f:
    MANIFEST = json.load(f)
PROGRAM_TITLE = str(MANIFEST.get("title") or "A SimplyTV Original").strip()[:60]
PROGRAM_LOGLINE = str(MANIFEST.get("logline") or "A new story in the Gray-walled Room.").strip()[:100]
PROGRAM_PROP = str(MANIFEST.get("prop") or "none").strip().lower()

# Scene tuple: start, end, angle label, camera setup, speaker, dialogue,
# Mara gaze, Eli gaze, facial expression.
LINE_RE = re.compile(r"^\((Mara|Eli)\)\s+\[([^\]]+)\]\s+\{([^}]+)\}\s+(.+)$", re.I)

def _gaze_target(cue, has_prop):
    text = cue.lower()
    if any(word in text for word in ("floor", "ground", "mark", "down")):
        return "floor"
    if any(word in text for word in ("door", "doorway", "left", "off-left")):
        return "offleft"
    if any(word in text for word in ("right", "offscreen", "window", "distance")):
        return "offright"
    if has_prop and any(word in text for word in ("prop", "object", "ball", "crate", "bench", "screen", "lamp", "cone", "plank")):
        return "ball"
    return "partner"

def _shot_for(angle, speaker, has_prop):
    text = angle.upper()
    if "INSERT" in text or "DETAIL" in text or "POV" in text:
        return "ball" if has_prop else ("mara" if speaker == "MARA" else "eli")
    if "OVER-THE-SHOULDER" in text or "OTS" in text:
        return "mara_ots" if speaker == "ELI" else "eli_ots"
    if "LOW ANGLE" in text:
        return "low"
    if "HIGH ANGLE" in text or "BIRD" in text:
        return "high"
    if "CLOSE-UP" in text or "CLOSE UP" in text or "PROFILE" in text:
        return "mara" if speaker == "MARA" else "eli"
    return "wide"

def _build_scenes(script):
    if not isinstance(script, str):
        raise ValueError("Manifest script must be text.")
    parsed = []
    for raw in script.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        match = LINE_RE.match(raw)
        if not match:
            raise ValueError(f"Script line does not match the production format: {raw[:100]}")
        name, expression, angle, dialogue = match.groups()
        speaker = name.upper()
        parsed.append((speaker, expression.strip(), angle.strip().upper(), dialogue.strip()))
    if not 6 <= len(parsed) <= 12:
        raise ValueError("Episode must contain 6 to 12 valid dialogue beats.")

    has_prop = PROGRAM_PROP not in ("", "none", "null")
    scenes = [(0.0, 2.6, "WIDE TWO-SHOT", "title", "", "", "partner", "partner", "")]
    t = 2.6
    for speaker, expression, angle, dialogue in parsed:
        # Give longer lines a little more screen time while keeping the episode compact.
        duration = max(2.7, min(4.3, 2.45 + len(dialogue) / 55.0))
        end = t + duration
        shot = _shot_for(angle, speaker, has_prop)
        cues = expression.split(";", 1)
        face = cues[0].strip()
        target = cues[1].strip() if len(cues) > 1 else "partner"
        gaze = _gaze_target(target, has_prop)
        mara_gaze = gaze if speaker == "MARA" else "partner"
        eli_gaze = gaze if speaker == "ELI" else "partner"
        scenes.append((t, end, angle, shot, speaker, dialogue, mara_gaze, eli_gaze, face))
        t = end
    end_start = t
    scenes.append((end_start, end_start + 2.8, "END CARD", "end", "", "", "partner", "partner", ""))
    return scenes, end_start + 2.8

SCENES, DURATION = _build_scenes(MANIFEST.get("script", ""))


def _load_fonts():
    base = ROOT / "assets" / "fonts"
    return {
        "brand": ImageFont.truetype(str(base / "Poppins-SemiBold.ttf"), 18),
        "title": ImageFont.truetype(str(base / "Poppins-SemiBold.ttf"), 40),
        "tag": ImageFont.truetype(str(base / "Poppins-Regular.ttf"), 14),
        "speaker": ImageFont.truetype(str(base / "Poppins-SemiBold.ttf"), 15),
        "subtitle": ImageFont.truetype(str(base / "Poppins-Regular.ttf"), 19),
        "micro": ImageFont.truetype(str(base / "Poppins-Regular.ttf"), 12),
    }


def _centered(draw, xy, text, font, fill):
    box = draw.textbbox((0, 0), text, font=font)
    draw.text((xy[0] - (box[2]-box[0])/2, xy[1] - (box[3]-box[1])/2 - box[1]),
              text, font=font, fill=fill)


def _overlay(rgb, t, scene, fonts):
    image = Image.fromarray(rgb, "RGB").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    # Draw the caption/UI layout on a 960x540 design canvas, then downscale the
    # transparent layer to the 480p output so text and boxes keep their layout.
    layer = Image.new("RGBA", (OVERLAY_WIDTH, OVERLAY_HEIGHT), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rectangle((0, 0, OVERLAY_WIDTH, 44), fill=(12, 18, 22, 175))
    d.text((26, 10), "SIMPLYTV", font=fonts["brand"], fill=(248, 246, 238, 255))
    d.text((142, 14), "SIMPLYTV ORIGINAL  /  THE GRAY ROOM", font=fonts["micro"], fill=(177, 196, 186, 255))
    d.rounded_rectangle((OVERLAY_WIDTH-153, 10, OVERLAY_WIDTH-25, 34), radius=12, fill=(53, 110, 96, 225))
    _centered(d, (OVERLAY_WIDTH-89, 22), "NEW EPISODE", fonts["micro"], (247, 243, 226, 255))

    if scene == "title":
        d.rounded_rectangle((154, 166, 806, 352), radius=16,
                            fill=(12, 18, 22, 205), outline=(150, 193, 175, 105), width=1)
        _centered(d, (480, 211), "SIMPLYTV PRESENTS", fonts["tag"], (173, 215, 191, 255))
        title_font = fonts["title"]
        if len(PROGRAM_TITLE) > 26:
            title_font = ImageFont.truetype(str(ROOT / "assets/fonts/Poppins-SemiBold.ttf"), 31)
        _centered(d, (480, 267), PROGRAM_TITLE, title_font, (252, 249, 239, 255))
        _centered(d, (480, 318), PROGRAM_LOGLINE[:80], fonts["tag"], (210, 218, 207, 255))
    elif scene == "end":
        d.rectangle((0, 44, OVERLAY_WIDTH, OVERLAY_HEIGHT), fill=(10, 16, 19, 185))
        _centered(d, (480, 205), "SIMPLYTV", fonts["title"], (248, 246, 238, 255))
        d.rounded_rectangle((400, 244, 560, 247), radius=2, fill=(116, 187, 151, 255))
        _centered(d, (480, 294), "A NEW STORY, BACK-TO-BACK", fonts["tag"], (178, 214, 187, 255))
        _centered(d, (480, 325), PROGRAM_TITLE, fonts["tag"], (222, 223, 212, 255))
        _centered(d, (480, 376), "Silent · captioned · made in the Gray Room", fonts["micro"], (161, 184, 171, 255))
    elif scene == "dialogue":
        d.rounded_rectangle((92, 410, 868, 510), radius=11,
                            fill=(9, 15, 18, 220), outline=(160, 196, 174, 78), width=1)
        d.text((116, 425), SCENES[_current_scene][4], font=fonts["speaker"], fill=(165, 218, 184, 255))
        words = SCENES[_current_scene][5].split()
        lines, line = [], ""
        for word in words:
            candidate = (line + " " + word).strip()
            if d.textbbox((0, 0), candidate, font=fonts["subtitle"])[2] > 724 and line:
                lines.append(line)
                line = word
            else:
                line = candidate
        if line:
            lines.append(line)
        for j, line in enumerate(lines[:2]):
            d.text((116, 454 + j*26), line, font=fonts["subtitle"], fill=(250, 248, 239, 255))

    if scene != "end":
        label = SCENES[_current_scene][2]
        d.rounded_rectangle((26, OVERLAY_HEIGHT-43, 212, OVERLAY_HEIGHT-17), radius=12, fill=(11, 19, 22, 190))
        d.text((39, OVERLAY_HEIGHT-38), "CAM  /  " + label[:20], font=fonts["micro"], fill=(194, 211, 197, 255))
        if scene != "title":
            d.rounded_rectangle((238, OVERLAY_HEIGHT-35, OVERLAY_WIDTH-25, OVERLAY_HEIGHT-32), radius=2, fill=(245, 241, 226, 52))
            elapsed = max(0.0, min(1.0, t / DURATION))
            d.rounded_rectangle((238, OVERLAY_HEIGHT-35, 238 + int((OVERLAY_WIDTH-263)*elapsed), OVERLAY_HEIGHT-32), radius=2,
                                fill=(132, 204, 161, 230))
    if layer.size != (WIDTH, HEIGHT):
        layer = layer.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    return Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB")


def _camera_for(sb, shot):
    if shot in ("wide", "title", "end"):
        eye, target = np.array([0.0, 2.10, 8.3], np.float32), np.array([0.0, 0.88, 0.0], np.float32)
    elif shot == "mara":
        eye, target = np.array([0.15, 1.82, 4.45], np.float32), np.array([-1.12, 1.13, 0.02], np.float32)
    elif shot == "eli":
        eye, target = np.array([-0.15, 1.82, 4.45], np.float32), np.array([1.12, 1.13, 0.02], np.float32)
    elif shot == "ball":
        eye, target = np.array([-0.62, 1.12, 2.38], np.float32), np.array([0.0, 0.36, 0.0], np.float32)
    elif shot == "mara_ots":
        eye, target = np.array([-2.45, 1.78, 3.85], np.float32), np.array([0.90, 1.14, 0.0], np.float32)
    elif shot == "eli_ots":
        eye, target = np.array([2.45, 1.78, 3.85], np.float32), np.array([-0.90, 1.14, 0.0], np.float32)
    elif shot == "low":
        eye, target = np.array([0.0, 0.72, 5.0], np.float32), np.array([0.0, 1.0, 0.0], np.float32)
    else:  # high angle
        eye, target = np.array([0.0, 3.4, 5.8], np.float32), np.array([0.0, 0.8, 0.0], np.float32)
    sb.cam_override = (eye, target)
    sb.player.pos[:] = eye - np.array([0.0, 1.68, 0.0], np.float32)
    dv = target - eye
    sb.player.yaw = math.degrees(math.atan2(float(dv[2]), float(dv[0])))
    sb.player.pitch = math.degrees(math.atan2(float(dv[1]), math.hypot(float(dv[0]), float(dv[2]))))


class _LookTarget:
    def __init__(self, pos, eye=None):
        self.pos = np.asarray(pos, dtype=np.float32).copy()
        self.eye = np.asarray(eye if eye is not None else pos, dtype=np.float32).copy()


def _focus_for(which, self_npc, other_npc, prop, t):
    if which == "partner":
        return _LookTarget(other_npc.pos, other_npc.head_pos)
    safe_pos = self_npc.pos + np.array([0.0, 0.0, 4.0], np.float32)
    if which == "ball":
        eye = prop.pos + np.array([0.0, 0.08, 0.0], np.float32) if prop is not None else np.array([0.0, 0.18, 0.0], np.float32)
        return _LookTarget(safe_pos, eye)
    if which == "floor":
        return _LookTarget(safe_pos, np.array([0.0, 0.18, 0.0], np.float32))
    if which == "offright":
        return _LookTarget(safe_pos, np.array([5.4, 1.25, 0.3], np.float32))
    if which == "offleft":
        return _LookTarget(safe_pos, np.array([-5.4, 1.25, 0.3], np.float32))
    return _LookTarget(other_npc.pos, other_npc.head_pos)


def _ball_x_at(t):
    keys = ((0.0, 0.62), (5.9, 0.62), (9.3, -0.76), (13.0, 0.64),
            (17.2, -0.30), (20.1, 0.26), (23.6, 0.08), (26.6, 0.0), (40.0, 0.0))
    for (ta, xa), (tb, xb) in zip(keys, keys[1:]):
        if ta <= t <= tb:
            u = (t - ta) / max(1e-6, tb - ta)
            ease = u*u*(3.0-2.0*u)
            overshoot = 0.075 * math.sin(math.pi*u) * (1.0-u)
            return xa + (xb-xa)*ease + math.copysign(overshoot, xb-xa)
    return 0.0


def _mood(expression):
    text = expression.lower()
    if any(word in text for word in ("angry", "frustrat", "annoy", "furious")): return -0.22
    if any(word in text for word in ("sad", "worried", "afraid", "nervous", "scared")): return -0.12
    if any(word in text for word in ("amused", "smil", "warm", "delighted", "confident", "curious")): return 0.30
    if any(word in text for word in ("surpris", "startled", "shocked")): return 0.18
    return 0.10


def main():
    from game.app import Game
    from game.settings import FACE_CURRENT, NPC_RIG_CURRENT
    from game.world.entities import Human, Prop
    from game.world.sandbox import PROP_DEFS

    game = Game()
    game.settings.msaa = 0
    game.settings.quality = 2
    game.settings.render_scale = 1.0
    game.settings.fov = 48.0
    game.settings.face_style = FACE_CURRENT
    game.settings.npc_rig = NPC_RIG_CURRENT
    game.settings.night = False
    game.enter_sandbox("room")
    sb = game.sandbox
    sb.settings.fov = 48.0
    sb.settings.render_scale = 1.0

    mara = Human((-1.25, 0.0, 0.0), name="Mara", age=Human.AGE_ADULT)
    eli = Human((1.25, 0.0, 0.0), name="Eli", age=Human.AGE_ADULT)
    mara.yaw, eli.yaw = 64.0, 116.0
    for npc in (mara, eli):
        npc.mood = 0.12
        npc.mood_target = 0.12
        npc.face.mouth_smile = 0.12

    prop = None
    if PROGRAM_PROP not in ("", "none", "null") and PROGRAM_PROP in PROP_DEFS:
        size, colour, mesh = PROP_DEFS[PROGRAM_PROP]
        prop = Prop(PROGRAM_PROP, (0.0, size[1]*0.5, 0.0), size, colour, mesh,
                    mass=0.25, dynamic=False)
        prop.spin = 0.0
    sb.humans = [mara, eli]
    sb.props = [prop] if prop is not None else []
    sb.cam_override = None
    sb.third_person = False

    writer = cv2.VideoWriter(str(OUT), cv2.VideoWriter_fourcc(*"VP90"), FPS, (WIDTH, HEIGHT))
    if not writer.isOpened():
        raise RuntimeError("OpenCV could not open VP9 WebM writer")
    fonts = _load_fonts()
    global _current_scene
    _current_scene = 0
    glPixelStorei(GL_PACK_ALIGNMENT, 1)
    total_frames = round(DURATION * FPS)
    dt = 1.0 / FPS
    try:
        for frame in range(total_frames):
            t = frame / FPS
            scene_i = max(i for i, row in enumerate(SCENES) if row[0] <= t)
            _current_scene = scene_i
            start, end, angle, shot, speaker, line, mara_gaze, eli_gaze, expression = SCENES[scene_i]
            _camera_for(sb, shot)
            if prop is not None and PROGRAM_PROP == "ball":
                old_x = float(prop.pos[0])
                prop.pos[:] = (_ball_x_at(t), prop.size[1]*0.5, 0.0)
                prop.yaw += (float(prop.pos[0]) - old_x) * 118.0
            focus_by_label = {
                "MARA": _focus_for(mara_gaze, mara, eli, prop, t),
                "ELI": _focus_for(eli_gaze, eli, mara, prop, t),
            }
            for npc, label, gaze in ((mara, "MARA", mara_gaze), (eli, "ELI", eli_gaze)):
                npc.idle_time += dt
                active = bool(speaker and speaker == label)
                npc.state = npc.STATE_TALK if active else npc.STATE_LOOK
                npc.say_timer = max(0.0, end - t) if active else 0.0
                npc.say_duration = max(0.25, end - start)
                mood = _mood(expression) if active else 0.14
                npc.mood_target = mood
                npc.face.mouth_smile = max(-0.22, min(0.35, mood))
                npc.vel[:] = 0.0
                npc._animate(dt, focus_by_label[label])
                pulse = math.sin((t-start) * 2.2) if active else math.sin(t*0.9 + (0 if label == "MARA" else 1.4))
                npc.pose.head_pitch += pulse * (1.4 if active else 0.8)
                if active:
                    npc.pose.spine_twist += math.sin((t-start)*1.3) * 1.2

            sb.draw(game.screen)
            glFinish()
            raw = glReadPixels(0, 0, game.screen.get_width(), game.screen.get_height(), GL_RGB, GL_UNSIGNED_BYTE)
            rgb = np.frombuffer(raw, np.uint8).reshape(game.screen.get_height(), game.screen.get_width(), 3)[::-1]
            overlay_mode = "end" if shot == "end" else "title" if shot == "title" else "dialogue"
            final = _overlay(rgb.copy(), t, overlay_mode, fonts)
            writer.write(cv2.cvtColor(np.asarray(final), cv2.COLOR_RGB2BGR))
            pygame.display.flip()
            if frame % 120 == 0:
                print(f"Rendered {frame}/{total_frames} frames ({t:.1f}s)", flush=True)
    finally:
        writer.release()
        sb.destroy()
        pygame.quit()
    print(f"Saved {OUT} ({DURATION:.1f}s, {WIDTH}x{HEIGHT}, {FPS}fps)")


if __name__ == "__main__":
    main()
