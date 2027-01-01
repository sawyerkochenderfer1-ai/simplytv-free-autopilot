"""Central configuration for Simply Sandbox."""

from pathlib import Path

# ----------------------------------------------------------------- paths
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

FONT_DIR = ASSETS / "fonts"

LOGO_FILE = ASSETS / "logo.png"
INTRO_FILE = ASSETS / "intro.mp4"
SPLASH_FILE = ASSETS / "splash_screen.png"
MUSIC_FILE = ASSETS / "main_menu_music.mp3"

# ----------------------------------------------------------------- window
WINDOW_SIZE = (1280, 720)
WINDOW_TITLE = "Simply Sandbox"
FPS = 60

# ----------------------------------------------------------------- splash
# The splash screen is only shown if loading actually takes a noticeable
# amount of time. If everything loads faster than this, the splash never
# appears at all and the game jumps straight to the intro.
SPLASH_THRESHOLD = 0.12      # seconds before we bother showing the splash
SPLASH_MIN_TIME = 0.90       # once shown, keep it up at least this long
SPLASH_FADE = 0.30           # fade in / out time for the splash

# Set > 0 to fake a slow load and preview the splash screen.
# Useful later when the game has real assets to stream in.
LOADING_SIMULATION_SECONDS = 0.0

# ----------------------------------------------------------------- intro
INTRO_SKIPPABLE = True       # click anywhere on the video to skip

# ----------------------------------------------------------------- audio
MUSIC_VOLUME = 0.75

# --- footsteps -------------------------------------------------------------
# Synthesised at load time; no sound files ship with the game.
FOOTSTEP_VOLUME = 0.55       # your own steps (never distance-attenuated)
FOOTSTEP_NPC_VOLUME = 0.85   # an NPC's steps at zero distance
FOOTSTEP_MAX_DIST = 26.0     # metres; past this an NPC is silent
FOOTSTEP_REF_DIST = 2.6      # metres; falloff reference for the 1/(1+d) law
MUSIC_FADE_IN_MS = 800       # gentle fade as the intro begins

# ----------------------------------------------------------------- theme
COL_TEXT = (238, 240, 245)
COL_TEXT_DIM = (176, 180, 190)
COL_DISABLED_FILL = (62, 66, 76)
COL_DISABLED_EDGE = (96, 101, 113)
COL_DISABLED_TEXT = (138, 143, 154)

PROMPT_TEXT = "PRESS ANY KEY TO CONTINUE"

# ----------------------------------------------------------------- game
MOUSE_SENSITIVITY = 0.14
SANDBOX_BG = (0.13, 0.14, 0.16)
