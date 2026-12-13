# ArcadeFlight

One fullscreen menu for flight, space and mech games, from arcade boards to today's PC, for **any flight setup: a single stick, stick + throttle (HOTAS)
or two sticks (HOSAS), with or without pedals, with or without force feedback**. It is the sister app of
[ArcadeRacers](https://github.com/Monkee-code/ArcadeRacers) and is made from its launcher. No games, ROMs, emulators or
game pictures are included.

Status: the controls setup and the files it writes are tested with simulated devices, not yet with real sticks.

## Using it

| Key | Does |
|---|---|
| Arrows | browse |
| Page Up / Page Down | change system |
| Enter | start |
| Esc | Menu; hold it for 1.5 s to quit a game (MAME quits as soon as you press it) |
| F2 / F11 | set up controls / fullscreen |

**Menu > Set up controls** asks what you fly with, then for one control at a time: stick left, stick forward, throttle,
rudder, trigger, the other buttons, and two buttons that quit a game. Enter skips what you don't have. The answers are
kept in `controls.json`, each with its device, so a HOTAS and pedals on three USB plugs work, plugged in in any order.
Two sticks of the same model can only be told apart by their order: if they swap, use Menu > Swap the two identical sticks.

Just before a game starts the launcher passes that layout on:

- **MAME**: it writes `Emulators/MAME/ctrlr/arcadeflight.cfg` (your stick is joystick 1) and starts MAME with it.
  What you change for one game in MAME's own menu (Tab) still wins.
- **Supermodel**: it sets the Star Wars Trilogy lever in the Global section of `Config/Supermodel.ini`.
- **Consoles, DOS and the Atari**: your controls become that machine's gamepad, flight stick or two sticks, written in
  the emulator's own format (DuckStation, PCSX2, Flycast, Ymir, ares, DOSBox Staging). Stella and Altirra only read keys,
  so the launcher presses those while the game is in front.
- **PC ports** that only know gamepads see your stick as one. The others have their own controls menus.

The details of each game say what it is best flown with, what else works, which controls it uses and whether it has
force feedback.

**CRT filter** (Menu, on by default) gives games from the CRT era that picture: CRT-Royale for arcade boards and
consoles (ares' own, or ReShade's for the other emulators), DOSBox Staging's shaders of the CGA, EGA, VGA and Tandy
monitors, and the composite television look of Stella and Altirra. Vector games keep their clean lines.

**Steam and GOG** are the only external game sources. Enter opens the installed edition or its store page. Choose a store under Menu > Version.

The Menu can reverse the **Y axis** and the **throttle** per game.

**Force feedback** is off until you set Menu > Force feedback stick: yes. Star Wars Trilogy then gets Supermodel's own
force feedback, and games without any get a centring spring held by the launcher, at a strength you set per game.

## launcher.json

Games, versions, emulators and updates, with paths relative to the folder. It works as in ArcadeRacers, plus:

| Where | Key | Means |
|---|---|---|
| emulator | `input` | how it is told about your controls: `mame`, `supermodel`, or a writer in `padmap.py` |
| emulator, game | `crt` | its CRT filter: `{"dll": "dxgi.dll", "lines": 240}` for ReShade, `true` for an emulator's own, `false` for none |
| emulator | `rom_ext` | one extension or a list, tried in order |
| emulator | `ffb_args` | added when you have a force feedback stick |
| game | `axes` | the analogue controls it has: `x`, `y`, `throttle`, `rudder` |
| game | `flip` | axes reversed unless you change it in the Menu |
| game | `setup` | what to fly it with, where `axes` don't tell: `best`, `also`, `uses`, `needs`, `ffb` |
| game | `pad` | which part of its gamepad each control moves; on a PC port: give it your stick as a gamepad |
| game | `opts` | what its emulator must know: the console, the controller type, a DOS game's settings |
| game | `fill` | a port that only opens in a window: the launcher makes that window fill the screen |
| game | `keys` | for keyboard-only games: the key of each control |
| game | `link` | a store's game instead of an exe: `steam://rungameid/359320` (Steam) or gog://5 (GOG) |
| game | `disc` | a CD image (.iso, from the exe's folder) Windows mounts while the game runs and unmounts after, for a game that asks for its CD |
| game | `press` | a button in the game's own start window that the launcher presses, like `&START` |
| game | `ini` | settings written before it starts: `{"file": "settings.ini", "section": "Settings", "values": {"Joystick": 1}}`; other lines stay as they are |
| game | `rom` | may hold `*`: any region or disc set |
| game | `romset` | the file that holds its ROM, for a clone inside its parent's set |

Additional local games with app-relative paths go in `local-games.json` beside it, with the same fields.

## Source

On Windows, run `build.cmd` from a checkout with Python installed. The build creates the launcher icon locally.
Copy the resulting executable and _internal folder from dist/ArcadeFlight beside launcher.json.
Supply your own game files, emulators, BIOS files and optional shaders. Keep machine-specific entries in local-games.json.
The MIT license covers the launcher. Third-party notices are in licenses/.


`flight_launcher.py` is ArcadeRacers' launcher with keyboard browsing; `sticks.py` learns your controls and tells the
arcade emulators, `padmap.py` the others, and `crt.py` places the CRT filter. `updater.py`,
`mods.py`, `artwork.py` and `spring.py` are the same files as in ArcadeRacers, so a fix goes to both.
`build.cmd` builds the exe; `python -m unittest` runs the tests. MIT licence.
