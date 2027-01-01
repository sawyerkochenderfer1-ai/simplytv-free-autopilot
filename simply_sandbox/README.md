## Simply Sandbox Beta Test Build 20261221-01

### NPC animation pass

- Reworked the shared idle cycle with a more natural breath, small weight
  transfers, and independent head, wrist, shoulder, and knee motion.
- Added a distance-driven run cycle with stronger knee lift, compact arm pump,
  forward lean, torso counter-rotation, and eased transitions from walking.
  Fleeing, pursuit, weapon-fetching, and tag states use the appropriate run
  style rather than simply accelerating the walk.
- Kept character identities distinct while improving secondary motion:
  Drunko catches his balance with reactive arms and legs; the Shopkeeper gives
  a restrained conversational gesture; and Weirdo's five panic gaits are more
  controlled while remaining unmistakably odd.
- `tools/record_npc_animations.py` renders a labelled looping GIF through the
  real Sandbox OpenGL renderer.

### Carry-forward

- Based on Beta Test Build 20261220-03. Earlier source and archives remain
  unchanged.

## Simply Sandbox Beta Test Build 20261220-03

### Current expressive faces

- **Current** introduces a new face design: articulated dark-gray eyelids,
  independently expressive eye openings, and stronger changes across brows,
  gaze, pupils, and mouth. The animated features respond to mood, attention,
  fear, and speech. See `game/world/face_current.py` and `game/world/face.py`.
- Legacy v1 (the static `normalperson.png` from the Aug 11, 2026 prototypes),
  Legacy v2 (the preceding animated `FaceRig`), and Legacy v3 (the face from
  build 20261220-01) remain available and unchanged.
- Current continues to use the age-shaped Bizar NPC rig. Legacy v1 still uses
  `humanoid.py` and is paired only with its static Legacy v1 face. The Legacy
  settings continue to include menu style, face version, and NPC rig type.

### Age-aware NPC dialogue

- Adult, Teen, Child, and Toddler each have distinct greeting, follow-up,
  fear, and pain dialogue pools. The same age-specific voice is used for
  ambient chatter and direct interactions.
- Police, Jerk, Weirdo, Shopkeeper, and Drunko also have larger role-specific
  line pools layered onto the age dialogue. Unrecorded lines use the existing
  silent speech animation; the original recorded lines are retained.

### Carry-forward behavior

- 3D-rendered NPC spawn portraits and the text-only Human age selector remain.
- This build is based on -02; earlier source and archives remain unchanged.

## Simply Sandbox Beta Test Build 20261220-02 (historical)

### Current NPC faces and Legacy choices

- **Current** is the age-specific animated face from -01 with shorter eye
  openings and pupils, while preserving blink, gaze, expression, and speech.
- **Legacy v1 face:** static, non-animated `assets/normalperson.png`, used by
  the earliest prototypes (Aug 11, 2026).
- **Legacy v2 face:** the animated `FaceRig` that immediately preceded v3.
- **Legacy v3 face:** the exact age-specific animated face rig introduced in
  Beta Test Build 20261220-01.
- **NPC rig choices:** Current uses the age-shaped Bizar rig; Legacy v1 uses
  the existing `humanoid.py` rig and is paired only with the Legacy v1 face.
- The Legacy group holds **Menu style**, **NPC face version**, and **NPC rig
  type** in Graphics Settings and the in-game pause menu.

### NPC portraits and Human age selector

- NPC spawn-menu portraits are rendered from the 3D character rigs into an
  off-screen OpenGL target, not flat 2D portrait art.
- Human age choices are text-only: **Random age**, **Adult**, **Teen**,
  **Child**, and **Toddler**. Random uses the existing weighted distribution.
- This build is based on -01; the earlier archive and source remain unchanged.

## Simply Sandbox Beta Test Build 20261220-01

### Age-specific faces and spawning

- NPCs use age-specific base faces by default, based on the supplied Adult and
  Toddler sketch. Teen and Child faces bridge those designs. Blink, gaze,
  expression and speech animation remain active.
- Face and menu compatibility choices are grouped in the **Legacy** settings
  section. It contains menu style, NPC face version, and NPC rig type; these
  options are saved between launches and are available in Graphics Settings
  and the in-game pause menu.
- The spawn menu has one **Human** entry. Select it, choose **Random age**,
  **Adult**, **Teen**, **Child**, or **Toddler** in the footer, close the menu
  with **TAB** or **ESC**, then click in the world to spawn. Random uses the
  existing weighted age distribution.
- Adult NPC tiles use stylized portrait illustrations. The existing 3D
  thumbnails for Teen, Child, and Toddler are retained in the Human age picker.
- This build carries forward the user-tested Radeon/OpenGL renderer patch and
  keeps the earlier build archives unchanged.

## The car, the Controls sheet and the pad (Beta Test Build 20261125-02)

### The Sedan, rebuilt

- **New proportions.** The body is wider and lower - 1.92 m across, 1.40 m
  tall, 4.48 m long (it was a noticeably narrower, taller car). Widened
  arches, a two-plane bonnet, a shoulder crease down the flank and a raked
  rear screen; the glasshouse is now a hollow cabin you can see into.
- **Full lighting package.** Twin round projectors per side behind clear
  lenses, a DRL bar under each lamp, amber indicators at the corners, and a
  wrapped tail lamp cluster with separate reversing lamps. At night the low
  beams put a real two-layer wedge of light on the road ahead plus a pool at
  the nose - the old single flat wedge read as faint grey and lit nothing.
- **Aero.** Front splitter, side skirts, a boot-lip spoiler and a rear
  diffuser, all part of the shell rather than stuck-on boxes.
- **Interior.** Gear lever with a gate, handbrake, pedals, door cards, a
  rear-view mirror and a dashboard that sits below the eyeline so you can
  still see the road.
- **Wheels.** Dished five-spoke alloys with brake discs behind them and red
  calipers, visible through the spokes. Front wheels steer; all four spin and
  lock under the handbrake.
- **The driving model.** A five-speed gearbox on a torque curve: shifts come
  at about 43 / 66 / 94 / 125 km/h, top speed around 160 km/h at 6,400 rpm.
  Both pedals are analogue - a quarter squeeze of the trigger gives a quarter
  of the torque, which is why the car corners differently fed in gently than
  it does flat out. Tyres grip with a slip model: the tail steps out under
  power and comes round under the handbrake, and the steering weights up.
- **Crash damage with an airbag and a seatbelt in it.** A hard enough impact
  fires the airbag and the bag absorbs the hit - once. A spent bag is worse
  than no bag at all, because the car has already given up its crash
  structure; a player with no seatbelt takes half again the damage. The
  numbers are on the readout, and the HUD says "No airbag left - that one is
  on you" so nobody has to guess.
- **Feedback.** Tyre smoke when the tyres slip, dust when a car leaves the
  tarmac, glass when a window goes, sparks when steel meets steel, and a
  synthesised engine with a gearbox-driven note, tyre scrub and wind that
  rise with speed.

### Controls live in their own sheet

- **No more permanent key hints on the HUD.** Everything that used to be
  listed along the bottom of the screen is now in a **Controls** sheet:
  press **F1** on foot or in a car, or open it from the pause menu. It has
  three pages - *On Foot*, *Driving* and *Camera & Spawning* - paged with
  the arrow keys, and it draws each binding next to the **Xbox controller**
  art so the keyboard and the pad are side by side.

### Playable with an Xbox controller

- On foot: left stick walks, right stick looks, A jumps, X interacts, RT
  punches, Y locks the nearest car, LB/RB cycle items, START pauses.
- Driving: RT throttle and LT brake are **analogue** (a partly squeezed
  trigger is a partly open throttle), the left stick steers, B is the
  handbrake, A the horn, X gets out, Y locks the door, BACK ejects at speed.
  The right stick looks around without letting go of the steering.
- In the menus: d-pad and left stick move, A selects, B backs out. The pad
  is detected at launch and on the fly - plugging one in mid-session works,
  and unplugging it hands control straight back to the keyboard.

## Door locks (Beta Test Build 20261125-01)

- **The driver's door locks.** Press **L** behind the wheel to lock or
  unlock it, and **L** again on foot when you are standing next to the car.
  Sitting down locks it behind you; getting out leaves it unlocked. The HUD
  lamp shows which it is, and a locked car says so on the crosshair, on the
  "get in" prompt, and when you try to open it.
- **A lock is a lock in both directions.** A locked door refuses to open for
  you as well - press L to unlock before climbing in. It is a choice, not a
  decoration, and it has a cost: with the door locked you are one elbow away
  from losing the window instead.
- **A locked door changes what a Jerk has to do.** With Violence ON and
  Ignored by NPCs OFF, an unlocked car is taken the way it always was: run
  to the door, yank it open, throw the player out, drive off. Against a
  **locked** door there is an extra beat - the Jerk hauls on the handle and
  gets nowhere, you watch the door shake and the HUD warn that he is trying
  the handle, and then he puts his elbow through the driver's window. The
  glass shatters, stays shattered for the rest of the session, and he
  reaches through it to pop the handle and drag you out.
- **Unlocking mid-rattle still saves the window.** If you unlock while he
  is hauling on the handle, the door opens normally and the glass survives.
  The lock buys you a moment, and a moment is enough if you use it.
- With Violence OFF, or Ignored by NPCs ON, a locked door changes nothing at
  all: Jerks take no interest in cars and behave like any other Human.

## Driveable cars (Beta Test Build 20261123-01)

- **A car you can actually drive.** The Sedan is in the spawn menu under
  Vehicles. Walk up to it, press E or right-click, and you are behind the
  wheel: W/S for throttle and brake, A/D to steer, SPACE for the handbrake,
  H for the horn, F to get out, C for the chase camera.
- The car is a real vehicle, not a prop that slides: engine torque and
  drag, a brake, a steering rack with a wheelbase, and tyres that scrub off
  sideways motion. It leans on its springs in corners and dips under
  braking, the wheels spin and the front pair steers, and both front doors
  swing on their hinges.
- **Smoked glass you can see through.** The windscreen and windows are
  translucent for real, so the driver is visible through them - including
  when that driver is a Jerk who has just taken your car.
- **People get out of the way.** With Violence OFF every pedestrian spots
  a moving car in good time and always clears it - you cannot run anyone
  over. With Violence ON they still usually get clear, but they take a
  beat to notice and some of them freeze, so hitting somebody stays a real
  possibility rather than a scripted one.
- **Jerks steal cars.** With Violence ON and Ignored by NPCs OFF, a Jerk
  will run to your driver door, yank it open, throw you out onto the road
  and drive off in your car with the doors locked. Once it has a car it
  drives it badly and deliberately: it aims at people, never brakes for
  them, and does not care what it hits. With Violence OFF, or Ignored by
  NPCs ON, Jerks take no interest in cars at all and behave like any other
  Human.
- Pedestrians and Jerks riding in a car keep their full face, lip-sync and
  blinking, and are posed sitting rather than standing.
- HUD: a speedometer with gear and door-lock lamp while driving, a "get
  in" prompt when one is in reach on foot.

## BLOOD N' GUTZ easter egg (Beta Test Build 20260927-03)

- On the Classic 2D title screen, clicking the Simply Sandbox logo five times
  reveals BLOOD N' GUTZ: the red-tinted March 2026 prototype identity.
- The easter egg lasts for the current session and does not alter the 3D menu.

## Third-person view (Beta Test Build 20260927-02)

- Press C to toggle between first-person and a collision-aware chase camera.
- Third-person renders the player with the complete Human NPC rig and matching
  idle/walk animation, a Jerk-inspired face, and black fingerless gloves.
- The first-person fist is hidden in third-person; HUD, interaction, combat,
  movement and all existing features continue to work unchanged.

## Performance pass (Beta Test Build 20260927-01)

- Humanoid parts with compatible mesh/material state are submitted as GPU
  instances. Models, colours, textures, animation and lighting are unchanged,
  while crowded scenes require far fewer Python/OpenGL calls.
- View and projection matrices are combined once per frame instead of once per
  vertex in the shader.
- Redundant texture, VAO and uniform state changes are cached per frame.
- NPCs safely behind the camera or beyond the far plane skip rig/render work;
  visible NPCs are unchanged.
- A repeatable 25-adult Gray Walled Room test improved from 14.7 to 20.5
  uncapped FPS in the software/offscreen test environment (about 40%).

# Simply Sandbox

A small sandbox game where you can break, place, and mess around with props.

## Running the game

1. Install Python 3.10 or newer.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Start the game:

```bash
python main.py
```

## Title screen and main menu (3D, default)

After the intro the game drops straight into the title - the Gray Room
stage where a big **Simply Sandbox** sign swings in over your head on
chains with a **BREAK THE SIGN** plate under it. The title screen IS the
menu:

- The pointer is a **3D crossbar**. Signs lean out toward it when you
  hover (with a tick), and it glows hot over anything breakable.
- **Clicking throws a barrel from your pointer** at whatever it hit. The
  smash flashes, thumps the camera, bursts splinters and wood dust, and
  breaks the sign in half - the halves keep hanging from their corner
  bolts and splay open, revealing the menu signs behind:
  - **Story** - breaks only (Story mode is disabled).
  - **Sandbox** - breaks and opens Map Select.
  - **Graphics** - breaks and opens Settings.
- Broken signs stay active: aim at the pieces and click to fire another
  barrel and open the page again.
- The stage breathes: signs sway on their chains, dust motes drift
  through the light, and every impact rattles the chains.

Settings > **Menu style** switches to the Classic 2D menu at any time.

## HUD, player vitals and getting beaten up (20260925-02)

- **HUD**: health and stamina bars with live values (top-left), status
  chips for the game rules currently in force (top-right: INVINCIBLE,
  INF STAMINA, VIOLENCE, IGNORED), a red screen-wash and border when you
  are hurt, a gold frame when a hit is absorbed, and a **KNOCKED OUT**
  overlay when you go down.
- **Player vitals**: 100 health, 100 stamina. Sprinting (Shift) spends
  stamina; run it dry and you are exhausted until it climbs back over 25.
  Health recovers on its own if you go untouched for 6 seconds. Being
  beaten down drops you to floor level for a few seconds and you get
  back up at 50 health.
- **Settings (pause menu)** gains two toggles: **Invincibility** and
  **Infinite Stamina**.
- **Jerk vs the player**: with Violence ON and Ignored by NPCs OFF, a
  spawned Jerk picks you as its victim, runs you down and punches you
  out. With Invincibility ON the Jerk still lays into you - every punch
  lands with the full shove and gold absorb-flash - but you take no
  damage at all.
- **Punching (V)**: with Violence ON you can punch whoever is under the
  crosshair. The first-person fist is the NPCs' own hand - the same
  blocky build and skin as every Normal Person - closed into a fist in
  a black fingerless glove (bare fingers, bare forearm). It winds up,
  snaps out and recovers like a real swing. Victims flinch
  and then behave like people: some fight back, some run.

## Controls

### Title / main menu
- Move pointer with the mouse; left click throws a barrel.
- ESC quits to the desktop.

### Sandbox
- Left mouse button: spawn/place the selected item in the world.
- Right mouse button: interact (talk to a Human, nudge a prop).
- Tab: spawn menu. Clicking a tile SELECTS it; the item is spawned by
  the next click out in the world after leaving the menu. A click
  outside the open menu just closes it.
- Q/E or mouse wheel: cycle items. 1-0 (Shift for the second page):
  pick by number. G / J / P: select a Human / Jerk / Police Officer.
- V: punch the person under the crosshair (Violence on). Your right
  hand - a normal hand in a black fingerless glove - throws a real
  punch in view; people you hit fight back or bolt, just like people.
- In a car: W/S throttle & brake, A/D steer, Space handbrake, F to get
  out, H horn, E to switch seat, and **L to lock or unlock the door**.
  On foot, L does the same for the car you are standing next to.
- R: remove the thing you are looking at. X: clear everything spawned.
- F: flashlight.
- W/A/S/D move, Shift (hold) sprint - spends stamina and locks out
  while exhausted, Space jump, drag the mouse to look around.
- / or `: command line. Type `help` for the command list.
- ESC: pause menu (Settings, map switch, quit to menu).

### Settings
- `Graphics` and `Menu style` have four and two buttons each.
- Arrow keys/Enter or the mouse both work.
- ESC: back.

### Story
- The logo sign breaks, but Story mode is disabled.

## Recording footage

A scripted headless playthrough (intro -> title drop-in -> sign break ->
revealed menu -> Map Select -> Settings) can be captured without a
display:

```bash
python tools/record_footage.py
```

It writes `title_screen_and_main_menu.mp4` and key stills to `footage/`.

A gameplay session (HUD vitals, sprinting, a spawned Jerk beating the
player down, knockout, and invincibility taking the damage out of it)
can be captured the same way:

```bash
python tools/record_gameplay.py
```

It writes `gameplay.mp4` and key stills to `footage/`. This one drives
the live game, so run it with Violence ON and Ignored by NPCs OFF in
your settings (the script turns Invincibility on mid-session).

## Maps

The Sandbox page lists two spaces:

- Gray Walled Room (the default)
- City (W.I.P.)

Older pre-alpha builds listed extra spaces ("White Room", "Original");
neither exists and every list in the game and here now matches the two
real maps.

## Spawn menu, commands and fixes (20260926-02)

- The Tab spawn menu selects instead of spawning: click a tile to
  select it, leave the menu, and the next click in the world places
  it - characters included. A click outside the open menu closes it.
- A command line ( / or ` ) was added. `help` lists everything:
  spawn / select any menu item, clear, remove, map room|city, and the
  violence / invincibility / stamina toggles.
- G / J / P now really select a Human / Jerk / Police Officer, as the
  hint bar always claimed.
- Spawns no longer land inside each other: placing several things in
  a row walks the new one out to the nearest clear spot (no more
  Humans face-down on a crate).

## Final Alpha polish

- Removed the obsolete black footer bar from the 3D title screen.
- Corrected the upside-down BREAK THE SIGN plate.
- Added an ALPHA badge to the main logo sign.
- Simplified the spawn menu to Custom Billboard and Random Billboard.
  Custom accepts player text; Random accepts a design name or `random`.

## Spawnable billboards (20260926-04)

- Added nine billboard choices to the Props tab: a blank custom-text board
  plus SimplyMart, Simply Sandbox, City, caution, pizza, arcade, space and
  transit designs. Each uses a detailed framed, double-sided model with
  steel supports, concrete feet and down-lights.
- Spawning the custom board opens a text prompt. Entered text is wrapped and
  rendered onto that individual billboard.
- Two authored billboards now appear beside the road in the City map.

## Dogpoop graphics preset (20260926-04)

- Added a new preset below Very Low. It uses quarter-resolution 3D, the
  shortest playable draw distance, minimum geometry, no MSAA, no shadows,
  no VSync, and low-resolution video decoding. HUD and menus stay at full
  resolution so the game remains playable.

## The Drunko (20260926-03)

- A new NPC: an ordinary person who has clearly had a few too many.
  Same body and face as anyone else, but with an amber can in hand,
  heavy uneven lids, a loose grin and a wandering
  gaze. He sways when standing, weaves when walking, stumbles now and
  then, and shuffles at about half speed.
- He is spawnable ONLY from the command line: `spawn drunko`. He is
  not in the spawn menu and never spawns on his own.

## Mouth interior and corrections (20260926-01)

- NPCs now have a real mouth INSIDE the head: opening it reveals a dark
  cavity, upper and lower teeth and a tongue, all shaped to the
  aperture between the lips. A closed mouth is unchanged - one ink
  stroke - and none of the interior is ever visible from outside.
  This is the groundwork for lip-synced voice lines.
- The space list is corrected: there is no White Room; it is City
  (W.I.P.).
- Credit correction: Sawyer Kochenderfer.

## Voice lines and lip sync (20260926-01)

- Normal People and the Jerk now speak with RECORDED voice lines:
  greetings when you right-click to talk, pain and fear shouts when
  they get hurt or panic, and Jerk taunts when one comes for you.
  The matching subtitle shows who is speaking and the line.
- The lips sync to the recording, not to a canned loop. Each wav is
  analysed into an amplitude envelope: the jaw opens with the audio's
  loudness and shuts in its pauses. A per-word viseme chain shapes
  the mouth for the sounds actually being spoken - "ee" spreads wide,
  "oo" rounds narrow, "m/p/b" press the lips together - so the line
  is enunciated on the face as well as heard.
- Volume fades with distance, and any line without a recording (or a
  muted game) falls back to the old silent babble so the face still
  moves.

## Credits

Created by Sawyer Kochenderfer.
2D menu font: Poppins by Indian Type Foundry.
