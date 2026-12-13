"""Your sticks for everything that isn't MAME or Supermodel.

Consoles and old computers knew a gamepad, a joystick or keys. virtual_pad() turns the learned layout (sticks.py) into
one pad: which control moves which of its sticks, triggers and buttons, with a game's "pad" in launcher.json to change
that. Each program then gets it in its own format just before it starts:
  duckstation, pcsx2, flycast, ares, dosbox   the sticks themselves, every device you use
  gamepad                                      (SDL programs that only take gamepads) your stick as one, by environment
  keys                                         (programs that only read the keyboard) the launcher presses the keys
A pad's parts: lx- lx+ ly- ly+ (left stick; - is left and up), rx- rx+ ry- ry+, du dd dl dr (directional pad), a b x y
(bottom, right, left, top), l1 r1 l2 r2, start, select.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from sticks import key_of

BUTTONS = {"fire": "a", "fire2": "b", "fire3": "x", "fire4": "y", "fire5": "r1", "fire6": "l1",
           "start": "start", "coin": "select"}
HATS = {"du": (0, 1), "dd": (0, -1), "dl": (-1, 0), "dr": (1, 0)}
OPPOSITE = {"-": "+", "+": "-"}


def virtual_pad(controls: dict, pad: dict | None = None, flip: tuple = ()) -> dict:
    """{part: [binding]}; an axis binding's "sign" is the way to push it for that part.
    pad: {"stick": "l", "r", "d" or "ld", "throttle": [forward, back], "rudder": [left, right], "buttons": {"fire": "r1"}}."""
    pad = pad or {}
    out: dict = {}

    def add(part, b, sign=None):
        if part and b:
            out.setdefault(part, []).append({**b, **({"sign": sign} if sign is not None else {})})

    ways = {}
    for role, parts in (("x", ("x-", "x+")), ("y", ("y-", "y+"))):
        ways[role] = [tuple(s + p for s in pad.get("stick", "l") if s in "lr") for p in parts]
    digital = {"x": ("dl", "dr"), "y": ("du", "dd")}
    for role in ("x", "y"):
        if b := controls["axes"].get(role):
            sign = b["sign"] * (-1 if role in flip else 1)  # learned to the left and forward
            for i, s in enumerate((sign, -sign)):
                for part in ways[role][i]:
                    add(part, b, s)
                if "d" in pad.get("stick", "l"):
                    add(digital[role][i], b, s)
    for role, default in (("throttle", ["r2", "l2"]), ("rudder", ["rx-", "rx+"])):
        if b := controls["axes"].get(role):
            sign = b["sign"] * (-1 if role in flip else 1)  # learned forward, and left
            for part, s in zip(pad.get(role, default) or [], (sign, -sign)):
                add(part, b, s)
    buttons = {**BUTTONS, **(pad.get("buttons") or {})}
    for role, part in buttons.items():
        b = controls["buttons"].get(role)
        for p in part if isinstance(part, list) else [part]:
            add(p, b)
    stick = controls["axes"].get("x")
    if stick:  # the stick's hat is the directional pad
        for part, value in HATS.items():
            add(part, {"guid": stick.get("guid"), "name": stick.get("name"), "nth": stick.get("nth", 0),
                       "kind": "hat", "index": 0, "value": list(value)})
    return out


# ---------------------------------------------------------------------------
# Files


def set_ini(path: Path, section: str, values: dict) -> None:
    """Set keys of one [section]; a list writes the key once per value. Everything else stays."""
    text = path.read_text(encoding="utf-8-sig", errors="replace") if path.is_file() else ""
    lines = text.splitlines()
    head = f"[{section}]".lower()
    start = next((i for i, l in enumerate(lines) if l.strip().lower() == head), None)
    if start is None:
        lines += ([""] if lines else []) + [f"[{section}]"]
        start = len(lines) - 1
    end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
    names = {k.lower() for k in values}
    body = [l for l in lines[start + 1:end] if l.split("=", 1)[0].strip().lower() not in names]
    while body and not body[-1].strip():
        body.pop()
    for k, v in values.items():
        body += [f"{k} = {x}" for x in (v if isinstance(v, (list, tuple)) else [v])]
    new = "\n".join(lines[:start + 1] + body + ([""] if end < len(lines) else []) + lines[end:]) + "\n"
    if new != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(new, encoding="utf-8")


def vid_pid(guid: str) -> tuple | None:
    """USB maker and product from an SDL GUID."""
    try:
        raw = bytes.fromhex(guid)
    except ValueError:
        return None
    vid, pid = int.from_bytes(raw[4:6], "little"), int.from_bytes(raw[8:10], "little")
    return (vid, pid) if len(raw) == 16 and vid else None


def as_joysticks(order: list) -> dict:
    """Environment that keeps SDL from treating your sticks as gamepads, so their axes and buttons keep their numbers."""
    ids = [v for k in order if (v := vid_pid(k[0] or ""))]
    if not ids:
        return {}
    text = ",".join(f"0x{v:04x}/0x{p:04x}" for v, p in dict.fromkeys(ids))
    return {"SDL_GAMECONTROLLER_IGNORE_DEVICES": text}


def gamepad_env(pad: dict) -> dict:
    """SDL_GAMECONTROLLERCONFIG: each of your devices as a gamepad, for programs that take nothing else."""
    names = {"a": "a", "b": "b", "x": "x", "y": "y", "l1": "leftshoulder", "r1": "rightshoulder", "l2": "lefttrigger",
             "r2": "righttrigger", "start": "start", "select": "back", "du": "dpup", "dd": "dpdown", "dl": "dpleft",
             "dr": "dpright", "lx-": "-leftx", "lx+": "+leftx", "ly-": "-lefty", "ly+": "+lefty", "rx-": "-rightx",
             "rx+": "+rightx", "ry-": "-righty", "ry+": "+righty"}
    devices: dict = {}
    for part, sources in pad.items():
        for b in sources:
            if b["kind"] == "button":
                v = f"b{b['index']}"
            elif b["kind"] == "hat":
                v = f"h{b['index']}.{ {(0, 1): 1, (1, 0): 2, (0, -1): 4, (-1, 0): 8}[tuple(b['value'])] }"
            else:
                v = f"{'+' if b['sign'] > 0 else '-'}a{b['index']}"
            items = devices.setdefault((b.get("guid") or "", b.get("name") or "Joystick"), {})
            items.setdefault(names[part], v)  # a gamepad part has one source
    lines = []
    for (guid, name), items in devices.items():
        if len(guid) == 32:
            guid = guid[:4] + "0000" + guid[8:]  # without the name's checksum: SDL2 and SDL3 may disagree on names
            lines.append(",".join([guid, re.sub(r"[,\n]", " ", name), *(f"{k}:{v}" for k, v in items.items()),
                                   "platform:Windows"]) + ",")
    return {"SDL_GAMECONTROLLERCONFIG": "\n".join(lines)} if lines else {}


def sdl_number(b: dict, order: list) -> int | None:
    k = key_of(b)
    return order.index(k) if k in order else None


# ---------------------------------------------------------------------------
# DuckStation and PCSX2: "SDL-<device>/<control>", plus keys and an ordinary gamepad that always work

PS_PARTS = {"du": "Up", "dd": "Down", "dl": "Left", "dr": "Right", "a": "Cross", "b": "Circle", "x": "Square",
            "y": "Triangle", "l1": "L1", "r1": "R1", "l2": "L2", "r2": "R2", "start": "Start", "select": "Select",
            "lx-": "LLeft", "lx+": "LRight", "ly-": "LUp", "ly+": "LDown", "rx-": "RLeft", "rx+": "RRight",
            "ry-": "RUp", "ry+": "RDown"}
PS_KEYS = {"du": "Up", "dd": "Down", "dl": "Left", "dr": "Right", "a": "Z", "b": "X", "x": "A", "y": "S", "l1": "Q",
           "r1": "W", "l2": "E", "r2": "R", "start": "Return", "select": "Backspace"}


def ps_binds(pad: dict, order: list, joy: str) -> dict:
    """joy: how the program writes a plain joystick's controls: "" (DuckStation: Axis0) or "Joy" (PCSX2: JoyAxis0)."""
    side = {(0, 1): "North", (0, -1): "South", (-1, 0): "West", (1, 0): "East"}
    out = {}
    for part, name in PS_PARTS.items():
        found = [f"Keyboard/{PS_KEYS[part]}"] if part in PS_KEYS else []
        for b in pad.get(part, []):
            n = sdl_number(b, order)
            if n is None:
                continue
            if b["kind"] == "button":
                found.append(f"SDL-{n}/{joy}Button{b['index']}")
            elif b["kind"] == "hat":
                found.append(f"SDL-{n}/Hat{b['index']}{side[tuple(b['value'])]}")
            else:
                found.append(f"SDL-{n}/{'+' if b['sign'] > 0 else '-'}{joy}Axis{b['index']}")
        if found:
            out[name] = found
    return out


def duckstation(exe_dir: Path, pad: dict, order: list, opts: dict) -> list:
    """opts: "controller": AnalogJoystick (Sony's flight stick) or AnalogController."""
    ini = exe_dir / "settings.ini"
    set_ini(ini, "Main", {"SetupWizardIncomplete": "false", "ConfirmPowerOff": "false", "SaveStateOnExit": "false",
                          "StartFullscreen": "true"})
    set_ini(ini, "AutoUpdater", {"CheckAtStartup": "false"})
    set_ini(ini, "InputSources", {"SDL": "true", "DInput": "false", "XInput": "false"})
    set_ini(ini, "BIOS", {"SearchDirectory": "bios"})
    set_ini(ini, "GPU", {"Renderer": "D3D11", "ResolutionScale": 1 if opts.get("crt") else 4})
    set_ini(ini, "GameList", {"RecursivePaths": "../../ROMs/psx"})
    kind = opts.get("controller", "AnalogController")
    set_ini(ini, "Pad1", {**{v: [] for v in PS_PARTS.values()}, "Type": kind, **ps_binds(pad, order, ""),
                          **({"ForceAnalogOnReset": "true", "AnalogDPadInDigitalMode": "true"}
                             if kind == "AnalogController" else {})})
    set_ini(ini, "Pad2", {"Type": "None"})
    return []


def pcsx2(exe_dir: Path, pad: dict, order: list, opts: dict) -> list:
    ini = exe_dir / "inis" / "PCSX2.ini"
    set_ini(ini, "UI", {"SettingsVersion": 1, "SetupWizardIncomplete": "false", "ConfirmShutdown": "false",
                        "StartFullscreen": "true", "HideMouseCursor": "true"})
    set_ini(ini, "AutoUpdater", {"CheckAtStartup": "false"})
    set_ini(ini, "InputSources", {"Keyboard": "true", "Mouse": "true", "SDL": "true", "DInput": "false",
                                  "XInput": "false"})
    set_ini(ini, "EmuCore/GS", {"Renderer": 3, "upscale_multiplier": 1 if opts.get("crt") else 3})
    set_ini(ini, "Pad1", {**{v: [] for v in PS_PARTS.values()}, "Type": "DualShock2", **ps_binds(pad, order, "Joy")})
    set_ini(ini, "Pad2", {"Type": "None"})
    return []


# ---------------------------------------------------------------------------
# Flycast: one mapping file per device name, all devices on port A

FLYCAST = {"a": "btn_a", "b": "btn_b", "x": "btn_x", "y": "btn_y", "start": "btn_start", "du": "btn_dpad1_up",
           "dd": "btn_dpad1_down", "dl": "btn_dpad1_left", "dr": "btn_dpad1_right", "l2": "btn_trigger_left",
           "r2": "btn_trigger_right", "lx-": "btn_analog_left", "lx+": "btn_analog_right", "ly-": "btn_analog_up",
           "ly+": "btn_analog_down", "rx-": "axis2_left", "rx+": "axis2_right", "ry-": "axis2_up", "ry+": "axis2_down",
           "l1": "btn_c", "r1": "btn_z"}
# Sega's Twin Stick for Virtual-On: two 8-way sticks, a trigger and a turbo button on each
FLYCAST_TWIN = {**FLYCAST, "lx-": "btn_dpad1_left", "lx+": "btn_dpad1_right", "ly-": "btn_dpad1_up",
                "ly+": "btn_dpad1_down", "rx-": "btn_dpad2_left", "rx+": "btn_dpad2_right", "ry-": "btn_dpad2_up",
                "ry+": "btn_dpad2_down"}
FLYCAST_DEVICES = {"controller": 0, "twinstick": 8}


def flycast(exe_dir: Path, pad: dict, order: list, opts: dict) -> list:
    kind = opts.get("controller", "controller")
    names = FLYCAST_TWIN if kind == "twinstick" else FLYCAST
    cfg = exe_dir / "emu.cfg"
    set_ini(cfg, "input", {"device1": FLYCAST_DEVICES[kind], "device1.1": 1, "device1.2": 10, "device2": 10,
                           **{f"maple_sdl_joystick_{i}": 0 for i in range(8)}})
    set_ini(cfg, "config", {"pvr.rend": 2, "rend.Resolution": 480 if opts.get("crt") else 1440,
                            "Dreamcast.HideLegacyNaomiRoms": "yes"})
    set_ini(cfg, "window", {"fullscreen": "yes"})
    files: dict = {}
    hat = {(0, 1): 0, (0, -1): 1, (-1, 0): 2, (1, 0): 3}
    for part, sources in pad.items():
        if part not in names:
            continue
        for b in sources:
            digital, analog = files.setdefault(b.get("name") or "", ([], []))
            if b["kind"] == "axis":
                analog.append(f"{b['index']}{'+' if b['sign'] > 0 else '-'}:{names[part]}")
            else:
                code = b["index"] if b["kind"] == "button" else ((b["index"] + 1) << 8) + hat[tuple(b["value"])]
                digital.append(f"{code}:{names[part]}")
    folder = exe_dir / "mappings"
    for name, (digital, analog) in files.items():
        if not name:
            continue
        folder.mkdir(exist_ok=True)
        rows = ["[analog]", *(f"bind{i} = {v}" for i, v in enumerate(analog)), "", "[digital]",
                *(f"bind{i} = {v}" for i, v in enumerate(digital)), "", "[emulator]", "dead_zone = 5",
                f"mapping_name = {name}", "rumble_power = 100", "version = 4", ""]
        safe = re.sub(r'[\\/:*?"<>|]', "-", name)
        (folder / f"SDL_{safe}.cfg").write_text("\n".join(rows), encoding="utf-8")
    return []


# ---------------------------------------------------------------------------
# ares: everything on its command line; a stick by its SDL GUID, the keyboard by its own numbers

_ARES_KEYS = (["Escape"] + [f"F{i}" for i in range(1, 13)] + ["PrintScreen", "ScrollLock", "Tilde"] +
              [f"Num{i}" for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 0)] + ["Dash", "Equal", "Backspace", "Insert", "Delete",
              "Home", "End", "PageUp", "PageDown"] + [chr(65 + i) for i in range(26)] + ["LeftBracket", "RightBracket",
              "Backslash", "Semicolon", "Apostrophe", "Comma", "Period", "Slash"] +
              [f"Keypad{i}" for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 0)] + ["Point", "Enter", "Add", "Subtract", "Multiply",
              "Divide", "CapsLock", "Up", "Down", "Left", "Right", "Tab", "Return", "Spacebar"])
_DPAD = {"du": "Up", "dd": "Down", "dl": "Left", "dr": "Right"}
ARES = {  # system: (settings path, {pad part: the console's button})
    "Famicom": ("Famicom/Input/Controller.Port.1/Gamepad", {"a": "B", "b": "A", "x": "A", "select": "Select", "start": "Start"}),
    "Super Famicom": ("SuperFamicom/Input/Controller.Port.1/Gamepad",
                      {"a": "B", "b": "A", "x": "Y", "y": "X", "l1": "L", "r1": "R", "select": "Select", "start": "Start"}),
    "Master System": ("MasterSystem/Input/Controller.Port.1/Gamepad", {"a": "1", "b": "2", "x": "2"}),
    "Mega Drive": ("MegaDrive/Input/Controller.Port.1/Fighting.Pad",
                   {"x": "A", "a": "B", "b": "C", "y": "X", "l1": "Y", "r1": "Z", "select": "Mode", "start": "Start"}),
    "Mega 32X": ("Mega32X/Input/Controller.Port.1/Fighting.Pad",
                 {"x": "A", "a": "B", "b": "C", "y": "X", "l1": "Y", "r1": "Z", "select": "Mode", "start": "Start"}),
}
_STICK_AS_DPAD = {"ly-": "du", "ly+": "dd", "lx-": "dl", "lx+": "dr"}


def ares(exe_dir: Path, pad: dict, order: list, opts: dict) -> list:
    """opts: "system" (as in ARES), "crt" (shader on)."""
    system = opts["system"]
    path, buttons = ARES[system]
    keys = {"a": "Z", "b": "X", "x": "A", "y": "S", "l1": "Q", "r1": "W", "start": "Return", "select": "Backspace"}
    want: dict = {}

    def key(name):
        return f"0x1/0/{_ARES_KEYS.index(name)}"

    for part, name in _DPAD.items():
        want[name] = [key(name)]
    for part, name in buttons.items():
        want.setdefault(name, []).append(key(keys[part]))
    for part, sources in pad.items():
        part = _STICK_AS_DPAD.get(part, part)
        name = _DPAD.get(part) or buttons.get(part)
        if not name:
            continue
        for b in sources:
            dev = f"{b.get('guid')}/{b.get('nth', 0)}"
            if b["kind"] == "button":
                v = f"{dev}/3/{b['index']}"
            elif b["kind"] == "hat":
                x, y = b["value"]
                v = f"{dev}/1/{b['index'] * 2 + (1 if y else 0)}/{'Lo' if x < 0 or y > 0 else 'Hi'}"
            else:
                v = f"{dev}/0/{b['index']}/{'Hi' if b['sign'] > 0 else 'Lo'}"
            if len(want[name]) < 3:  # ares keeps three per button
                want[name].append(v)
    out = ["--system", system, "--pseudofullscreen", "--kiosk", "--setting", "Input/Driver=SDL", "--setting",
           "Input/Defocus=Allow", "--setting", "Boot/Prefer=NTSC-U", "--setting", "Video/Driver=OpenGL 3.2"]
    if opts.get("crt"):
        out += ["--shader", "crt/crt-royale", "--setting", "Video/Output=Scale", "--setting", "Video/Overscan=false"]
    else:
        out += ["--shader", "None"]
    for name, found in want.items():
        out += ["--setting", f"{path}/{name}={';'.join((found + ['', ''])[:3])}"]
    if system == "Master System":  # its Start is the console's Pause button
        start = [key("Return")] + [f"{b.get('guid')}/{b.get('nth', 0)}/3/{b['index']}" for b in pad.get("start", [])
                                   if b["kind"] == "button"]
        out += ["--setting", f"MasterSystem/Input/Master.System/Controls/Pause={';'.join((start + ['', ''])[:3])}"]
    return out


# ---------------------------------------------------------------------------
# DOSBox Staging: a mapper file. Two emulated joysticks, as two game-port sticks were: the second one's Y is the
# throttle and its X the pedals (what CH and Thrustmaster did)


def dosbox_map(controls: dict, order: list, keyboard: str, flip: tuple = ()) -> str:
    binds: dict = {}

    def stick(b):
        n = sdl_number(b, order)
        return f"stick_{n}" if n is not None and n < 2 else None  # it opens two devices

    for role, event in (("x", "jaxis_0_0"), ("y", "jaxis_0_1"), ("rudder", "jaxis_1_0"), ("throttle", "jaxis_1_1")):
        b = controls["axes"].get(role)
        if b and (s := stick(b)):
            sign = b["sign"] * (-1 if role in flip else 1)
            for way, sg in (("-", sign), ("+", -sign)):  # learned left and forward: the low end
                binds.setdefault(event + way, []).append(f"{s} axis {b['index']} {1 if sg > 0 else 0}")
    for role, event in (("fire", "jbutton_0_0"), ("fire2", "jbutton_0_1"), ("fire3", "jbutton_1_0"),
                        ("fire4", "jbutton_1_1")):
        b = controls["buttons"].get(role)
        if b and b["kind"] == "button" and (s := stick(b)):
            binds.setdefault(event, []).append(f"{s} button {b['index']}")
    lines = [re.sub(r'\s*"stick_[^"]*"', "", l).rstrip() for l in keyboard.splitlines()
             if l.strip() and not l.startswith("j")]
    lines += [event + "".join(f' "{v}"' for v in found) for event, found in binds.items()]
    return "\n".join(lines) + "\n"


def dosbox_conf(opts: dict, stick: bool) -> str:
    """A DOS game's settings. opts: "dir" (under ROMs/dos), "machine", "cycles", "memory", "run" and, when the game is
    started another way with a joystick, "run_stick"."""
    run = opts.get("run_stick") if stick and opts.get("run_stick") else opts.get("run", [])
    return "\n".join([
        "# Written by ArcadeFlight before each game",
        "[sdl]", "fullscreen = true", "pause_when_inactive = false", "",
        "[dosbox]", "startup_verbosity = quiet", f"machine = {opts.get('machine', 'svga_s3')}",
        f"memsize = {opts.get('memory', 16)}", "",
        "# The monitor the game was made for: CGA, EGA, VGA or a Tandy's, as DOSBox Staging draws each of them",
        "[render]", "aspect = auto", f"shader = {'crt-auto-machine' if opts.get('crt') else 'sharp'}", "",
        "[cpu]", f"cpu_cycles = {opts.get('cycles', 'auto')}", "",
        "[joystick]", f"joysticktype = {'2axis' if stick else 'auto'}", "timed = false", "deadzone = 3", "",
        "[autoexec]", "@echo off", f'mount c "../../ROMs/dos/{opts["dir"]}"', "c:", *run, "exit", ""])


def dosbox(exe_dir: Path, controls: dict, order: list, flip: tuple, opts: dict) -> list:
    """The whole command line: this game's settings file, and your sticks as the PC's two game-port joysticks."""
    template = exe_dir / "resources" / "mapperfiles" / "xbox" / "abreed.map"
    stick = bool(controls["axes"].get("x")) and template.is_file()
    (exe_dir / "ArcadeFlight.conf").write_text(dosbox_conf(opts, stick), encoding="utf-8", newline="\n")
    args = ["--noprimaryconf", "--nolocalconf", "--conf", "ArcadeFlight.conf"]
    if stick:
        (exe_dir / "ArcadeFlight.map").write_text(
            dosbox_map(controls, order, template.read_text(encoding="utf-8", errors="replace"), flip), encoding="utf-8")
        args += ["--set", f"mapperfile={exe_dir / 'ArcadeFlight.map'}"]
    return args


# ---------------------------------------------------------------------------
# Ymir (Saturn): your stick comes as a gamepad; a game made for Sega's Mission Stick gets one


def ymir(exe_dir: Path, pad: dict, order: list, opts: dict) -> list:
    """opts: "controller": MissionStick (stick and throttle, both analogue), AnalogPad or ControlPad."""
    toml = exe_dir / "Ymir.toml"
    kind = opts.get("controller", "ControlPad")
    # Ymir fills in what it doesn't find here
    set_ini(toml, "General", {"CheckForUpdates": "false", "PauseWhenUnfocused": "false",
                              "EnableDiscordPresence": "false"})
    set_ini(toml, "Input.Port1", {"PeripheralType": f"'{kind}'"})
    set_ini(toml, "System", {"PreferredRegionOrder": "[ 'NorthAmerica', 'Japan' ]"})
    set_ini(toml, "Video", {"ForceAspectRatio": "true", "ForcedAspect": "'4:3'"})
    return ["-p", str(exe_dir), "-f"]


# ---------------------------------------------------------------------------
# Atari: both programs read keys (launcher.json's "keys"), and draw the picture an Atari gave on a television


def stella(exe_dir: Path, pad: dict, order: list, opts: dict) -> list:
    """The 2600's own TV look: composite video, scan lines, an aperture mask and phosphor."""
    tv = ["-tv.filter", "3", "-tv.scanlines", "40", "-tv.scanmask", "aperture", "-tv.phosphor", "autoon"]
    return ["-baseinappdir", "-fullscreen", "1", "-confirmexit", "0", "-autopause", "0", "-exitlauncher", "0",
            *(tv if opts.get("crt") else ["-tv.filter", "0", "-tv.scanlines", "0"])]


ALTIRRA = r"User\Software\virtualdub.org\Altirra"


def altirra(exe_dir: Path, pad: dict, order: list, opts: dict) -> list:
    """The 8-bit Ataris' own look: NTSC artifact colours (games drew with them), scan lines, a mask and bloom."""
    ini, crt = exe_dir / "Altirra.ini", bool(opts.get("crt"))
    quoted = lambda values: {f'"{k}"': v for k, v in values.items()}
    set_ini(ini, ALTIRRA, quoted({"ShownSetupWizard": 1}))
    set_ini(ini, ALTIRRA + r"\Profiles\00000000", quoted({
        "Input: Active map names": '"Arrow Keys -> Joystick (port 1)"', "Pause when inactive": 0,
        "Display: Show indicators": 0, "GTIA: Artifacting mode": 3 if crt else 1, "GTIA: Scanlines": int(crt),
        "ScreenFX: Bloom enable": int(crt), "ScreenFX: Screen mask type": '"aperture_grille"' if crt else '"none"'}))
    return ["/portable", "/f"]


# ---------------------------------------------------------------------------
# Keys: scan codes, as a real keyboard sends them (0x100: the extended ones)

SCAN = {**{c: s for c, s in zip("1234567890", range(0x02, 0x0C))}, **{c: 0x10 + i for i, c in enumerate("QWERTYUIOP")},
        **{c: 0x1E + i for i, c in enumerate("ASDFGHJKL")}, **{c: 0x2C + i for i, c in enumerate("ZXCVBNM")},
        **{f"F{i}": 0x3A + i for i in range(1, 11)}, "ENTER": 0x1C, "SPACE": 0x39, "TAB": 0x0F, "LCTRL": 0x1D,
        "LSHIFT": 0x2A, "RSHIFT": 0x36, "LALT": 0x38, "RCTRL": 0x11D, "BACKSPACE": 0x0E, "UP": 0x148, "DOWN": 0x150,
        "LEFT": 0x14B, "RIGHT": 0x14D, "MINUS": 0x0C, "EQUALS": 0x0D, "COMMA": 0x33, "PERIOD": 0x34, "KPPLUS": 0x4E,
        "KPMINUS": 0x4A, "KP8": 0x48, "KP2": 0x50, "KP4": 0x4B, "KP6": 0x4D, "KP5": 0x4C, "KP0": 0x52, "BACKTICK": 0x29}
AXIS_ON, AXIS_OFF = 0.35, 0.25
KEY_PARTS = {"left": ("x", 1), "right": ("x", -1), "up": ("y", 1), "down": ("y", -1), "throttle_up": ("throttle", 1),
             "throttle_down": ("throttle", -1), "rudder_left": ("rudder", 1), "rudder_right": ("rudder", -1)}


def send_key(scan: int, down: bool) -> None:
    import ctypes
    u = ctypes.windll.user32
    u.keybd_event(u.MapVirtualKeyW(scan & 0xFF | (0xE000 if scan & 0x100 else 0), 3), scan & 0xFF,
                  (1 if scan & 0x100 else 0) | (0 if down else 2), 0)


class KeySender:
    """Holds the keys a game wants while your stick is over; keys: {"left": "LEFT", "fire": "Z", ...}."""

    def __init__(self, keys: dict, controls: dict, flip: tuple = (), send=send_key):
        self.keys = {part: SCAN[k.upper()] for part, k in keys.items() if k.upper() in SCAN}
        self.controls, self.flip, self.send = controls, flip, send
        self.parts_down: set = set()
        self.down: set = set()

    def wanted(self, pads) -> set:
        """The parts held now. An axis lets go a little later than it took, so it doesn't chatter at the edge."""
        out = set()
        for part in self.keys:
            if part in KEY_PARTS:
                role, way = KEY_PARTS[part]
                b = self.controls["axes"].get(role)
                js = pads.find(b) if b else None
                if js is not None and b["index"] < js.get_numaxes():
                    v = js.get_axis(b["index"]) * b["sign"] * way * (-1 if role in self.flip else 1)
                    if v > (AXIS_OFF if part in self.parts_down else AXIS_ON):
                        out.add(part)
                if role in ("x", "y") and js is not None and js.get_numhats():
                    hx, hy = js.get_hat(0)
                    if {"left": hx < 0, "right": hx > 0, "up": hy > 0, "down": hy < 0}[part]:
                        out.add(part)
            else:
                b = self.controls["buttons"].get(part)
                if b and pads.is_down(b):
                    out.add(part)
        return out

    def update(self, pads, in_front: bool) -> None:
        self.parts_down = self.wanted(pads) if in_front else set()
        want = {self.keys[p] for p in self.parts_down}
        for s in self.down - want:
            self.send(s, False)
        for s in want - self.down:
            self.send(s, True)
        self.down = want

    def release(self) -> None:
        for s in self.down:
            self.send(s, False)
        self.down, self.parts_down = set(), set()


# ---------------------------------------------------------------------------

WRITERS = {"duckstation": duckstation, "pcsx2": pcsx2, "flycast": flycast, "ares": ares, "stella": stella,
           "altirra": altirra, "ymir": ymir}

KINDS = {*WRITERS, "dosbox", "gamepad"}


def prepare(kind: str, exe: Path, controls: dict, order: list, pad_opts: dict | None, opts: dict, flip: tuple = ()) -> tuple:
    """Hand the layout to the program about to start: (arguments to add, environment to add)."""
    pad = virtual_pad(controls, pad_opts, flip)
    if kind in WRITERS:
        env = gamepad_env(pad) if kind == "ymir" else as_joysticks(order)
        return WRITERS[kind](exe.parent, pad, order, opts), env
    if kind == "dosbox":
        return dosbox(exe.parent, controls, order, flip, opts), {}
    if kind == "gamepad":
        return [], gamepad_env(pad)
    return [], {}
