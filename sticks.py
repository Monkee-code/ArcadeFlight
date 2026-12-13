"""Flight controls: which devices you fly with, learned once, and how each emulator is told about them.

Any mix works: one stick, stick + throttle (HOTAS), two sticks (HOSAS), with or without pedals. Every control is kept
as device + axis or button in controls.json. A device is known by its SDL GUID, its name and, for two of the same
model, which of them it is, so it doesn't matter what else is plugged in or in which order different models appear.
Just before a game starts, the emulator gets that layout in its own format (MAME: a controller file; Supermodel: its
Supermodel.ini). The menu itself is used from the keyboard.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from xml.sax.saxutils import quoteattr

SETUPS = {
    "single": "Single stick",
    "hotas": "Stick + throttle (HOTAS)",
    "hosas": "Two sticks (HOSAS)",
}
ROLES = ("x", "y", "throttle", "rudder")
BUTTONS = ("fire", "fire2", "fire3", "fire4", "fire5", "fire6", "start", "coin")

_RUDDER_HOTAS = ("rudder", "Push the LEFT pedal, or twist the stick left", "Enter skips it if you have neither.")
_COMMON = [
    ("fire", "Pull the TRIGGER", "Fire, or guns."),
    ("fire2", "Press the button for the 2nd WEAPON", "Missiles, bombs."),
    ("fire3", "Press a 3rd button", "Enter skips it."),
    ("fire4", "Press a 4th button", "Enter skips it."),
    ("fire5", "Press a 5th button", "For the bigger console and PC games. Enter skips it."),
    ("fire6", "Press a 6th button", "Enter skips it."),
    ("start", "Press the button for START", "Enter skips it: key 1 still works."),
    ("coin", "Press the button for COIN", "Enter skips it: key 5 still works."),
    ("quit", "Hold TWO buttons that QUIT a game, then let go", "Enter skips it: holding Esc always works."),
]
STEPS = {
    "single": [
        ("x", "Push the stick LEFT", "Then let it come back to the centre."),
        ("y", "Push the stick FORWARD", "Away from you."),
        ("throttle", "Push the stick's throttle slider FORWARD", "Enter skips it if it has none."),
        ("rudder", "Twist the stick LEFT", "Or push the left pedal. Enter skips it."),
    ] + _COMMON,
    "hotas": [
        ("x", "Push the stick LEFT", "Then let it come back to the centre."),
        ("y", "Push the stick FORWARD", "Away from you."),
        ("throttle", "Push the THROTTLE forward", "All the way."),
        _RUDDER_HOTAS,
    ] + _COMMON,
    "hosas": [
        ("x", "Push your MAIN stick LEFT", "The one you steer with. Then let it come back."),
        ("y", "Push your MAIN stick FORWARD", "Away from you."),
        ("throttle", "Push the OTHER stick FORWARD", "It becomes the throttle."),
        ("rudder", "Push the OTHER stick LEFT", "Or twist it, or push the left pedal. Enter skips it."),
    ] + _COMMON,
}


# ---------------------------------------------------------------------------
# Devices


class Pads:
    """The open joysticks, and what each learned control reads."""

    def __init__(self):
        self.by_iid: dict = {}

    def open_all(self):
        import pygame
        for i in range(pygame.joystick.get_count()):
            self.add(i)

    def add(self, device_index: int):
        import pygame
        try:
            js = pygame.joystick.Joystick(device_index)
        except pygame.error:
            return
        self.by_iid.setdefault(js.get_instance_id(), js)

    def remove(self, iid):
        self.by_iid.pop(iid, None)

    def devices(self) -> list:
        return list(self.by_iid.values())

    def identity(self, js) -> dict:
        """What a control remembers of its device: "nth" tells two of the same model apart."""
        same = [d for d in self.devices() if d.get_guid() == js.get_guid()]
        return {"guid": js.get_guid(), "name": js.get_name(), "nth": same.index(js)}

    def find(self, b: dict):
        """The device of a learned control; None while it's unplugged. By GUID, else by name (another USB mode or
        driver can change the GUID)."""
        found = ([d for d in self.devices() if d.get_guid() == b.get("guid")]
                 or [d for d in self.devices() if d.get_name() == b.get("name")])
        n = b.get("nth", 0)
        return found[n] if n < len(found) else None

    def is_down(self, b: dict) -> bool:
        js = self.find(b)
        if js is None:
            return False
        if b["kind"] == "button":
            return b["index"] < js.get_numbuttons() and bool(js.get_button(b["index"]))
        if b["kind"] == "hat" and b["index"] < js.get_numhats():
            return list(js.get_hat(b["index"])) == list(b["value"])
        return False


def describe(b: dict | None) -> str:
    if not b:
        return "-"
    if b["kind"] == "button":
        return f"Button {b['index'] + 1}"
    if b["kind"] == "hat":
        return "Hat " + {(0, 1): "up", (0, -1): "down", (-1, 0): "left", (1, 0): "right"}.get(tuple(b["value"]), "")
    return f"Axis {b['index'] + 1}"


# ---------------------------------------------------------------------------
# controls.json


def load_controls(path: Path) -> dict:
    try:
        c = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        c = {}
    if not isinstance(c, dict):
        c = {}
    if c.get("setup") not in SETUPS:
        c["setup"] = "single"
    for k in ("axes", "buttons"):
        if not isinstance(c.get(k), dict):
            c[k] = {}
    c["quit"] = c.get("quit") or []
    c["ffb"] = bool(c.get("ffb"))
    return c


def save_controls(path: Path, controls: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(controls, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def key_of(b: dict) -> tuple:
    return (b.get("guid"), b.get("name"), b.get("nth", 0))


def used_devices(controls: dict) -> list:
    """Every device the layout uses, the stick first: [(guid, name, nth)]."""
    out = []
    for b in [controls["axes"].get(r) for r in ROLES] + [controls["buttons"].get(r) for r in BUTTONS]:
        if b and key_of(b) not in out:
            out.append(key_of(b))
    return out


def twins(controls: dict) -> bool:
    """Two sticks of one model: nothing but their order tells them apart, so the Menu can swap them."""
    guids = [g for g, _, _ in used_devices(controls)]
    return len(set(guids)) < len(guids)


def swap_twins(controls: dict) -> None:
    guids = [g for g, _, _ in used_devices(controls)]
    for b in [*controls["axes"].values(), *controls["buttons"].values(), *controls["quit"]]:
        if guids.count(b.get("guid")) > 1 and b.get("nth", 0) in (0, 1):
            b["nth"] = 1 - b.get("nth", 0)


class Learner:
    """Controls setup, one step per control. Enter skips a step, which leaves that control unset."""

    AXIS_MOVE = 0.55

    def __init__(self, pads: Pads, setup: str):
        self.pads, self.setup = pads, setup
        self.steps = STEPS[setup]
        self.step = 0
        self.axes: dict = {}
        self.buttons: dict = {}
        self.quit: list = []
        self.done = False
        self.last = ""
        self._begin()

    @property
    def current(self) -> tuple:
        return self.steps[min(self.step, len(self.steps) - 1)]

    def _begin(self):
        self.phase = "wait"
        self.pending = None
        self.release_left = 0.0
        self.held_max: list = []
        self.base: dict = {}
        self.base_down: set = set()
        for js in self.pads.devices():
            iid = js.get_instance_id()
            for a in range(js.get_numaxes()):
                self.base[(iid, a)] = js.get_axis(a)
            self.base_down |= {(iid, b) for b in range(js.get_numbuttons()) if js.get_button(b)}

    def skip(self):
        self.last = "skipped"
        self._advance()

    def _advance(self):
        self.step += 1
        if self.step >= len(self.steps):
            self.done = True
        else:
            self._begin()

    def _held(self) -> list:
        out = []
        for js in self.pads.devices():
            for b in range(js.get_numbuttons()):
                if js.get_button(b) and (js.get_instance_id(), b) not in self.base_down:
                    out.append({"kind": "button", **self.pads.identity(js), "index": b})
        return out

    def _moved(self):
        """The axis pushed furthest: a twist or a second axis that moves along a little doesn't win."""
        taken = {(key_of(b), b["index"]) for b in self.axes.values()}
        best, far = None, self.AXIS_MOVE
        for js in self.pads.devices():
            ident = self.pads.identity(js)
            for a in range(js.get_numaxes()):
                d = js.get_axis(a) - self.base.get((js.get_instance_id(), a), js.get_axis(a))
                if abs(d) > far and (key_of(ident), a) not in taken:
                    best, far = {"kind": "axis", **ident, "index": a, "sign": 1 if d > 0 else -1}, abs(d)
        return best

    def update(self, dt: float):
        if self.done:
            return
        role = self.current[0]
        if self.phase == "release":
            self.release_left -= dt
            p = self.pending
            js = self.pads.find(p)
            away = js is not None and (
                self.pads.is_down(p) if p["kind"] == "button"
                # a throttle stays where you leave it: the time limit moves on
                else abs(js.get_axis(p["index"]) - p["base"]) > 0.2)
            if not away or self.release_left <= 0:
                p.pop("base", None)
                self._advance()
            return
        if role == "quit":
            held = self._held()
            if len(held) > len(self.held_max):
                self.held_max = held
            elif not held and self.held_max:
                if len(self.held_max) >= 2:
                    self.quit = self.held_max
                    self._advance()
                else:
                    self.held_max = []  # one button would quit games by accident
            return
        if role in ROLES:
            got = self._moved()
            if got:
                js = self.pads.find(got)
                got["base"] = self.base[(js.get_instance_id(), got["index"])]
                self.axes[role] = got
        else:
            got = next(iter(self._held()), None)
            if got:
                self.buttons[role] = got
        if got:
            self.last = f"{describe(got)} on {got['name']}"
            self.pending, self.phase, self.release_left = got, "release", 1.5

    def result(self, old: dict) -> dict:
        """The learned layout; what isn't part of the walk-through (force feedback) stays as it was."""
        for b in self.axes.values():
            b.pop("base", None)
        return {**old, "setup": self.setup, "axes": self.axes, "buttons": self.buttons, "quit": self.quit}


# ---------------------------------------------------------------------------
# MAME

MAME_AXES = ["XAXIS", "YAXIS", "ZAXIS", "RXAXIS", "RYAXIS", "RZAXIS", "SLIDER1", "SLIDER2"]
CTRLR = "arcadeflight"

_DEVICES_LUA = """
local out = io.open(os.getenv("ARCADEFLIGHT_OUT"), "w")
local joys = manager.machine.input.device_classes["joystick"]
if joys then
  local order = {}
  for i in pairs(joys.devices) do order[#order + 1] = i end
  table.sort(order)
  for _, i in ipairs(order) do
    local d = joys.devices[i]
    local items = {}
    for _, it in pairs(d.items) do items[#items + 1] = it.token end
    out:write(d.name, "\\t", d.id, "\\t", table.concat(items, ","), "\\n")
  end
end
out:close()
manager.machine:exit()
"""


def parse_mame_devices(text: str) -> list:
    out = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            out.append({"name": parts[0], "id": parts[1], "items": [t for t in parts[2].split(",") if t]})
    return out


def mame_devices(exe: Path, rompath: str, rom: str, timeout: float = 40) -> list:
    """The joysticks as MAME names them: [{"name", "id", "items"}], in its own order. MAME starts for a moment
    without picture or sound to tell."""
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "devices.lua").write_text(_DEVICES_LUA, encoding="utf-8")
        out = t / "devices.txt"
        subprocess.run([str(exe), rom, "-rompath", rompath, "-video", "none", "-sound", "none", "-skip_gameinfo",
                        "-noreadconfig", "-seconds_to_run", "5", "-autoboot_script", str(t / "devices.lua"),
                        "-autoboot_delay", "0", "-cfg_directory", str(t / "cfg"), "-nvram_directory", str(t / "nv")],
                       cwd=str(exe.parent), env={**os.environ, "ARCADEFLIGHT_OUT": str(out)}, timeout=timeout,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return parse_mame_devices(out.read_text(encoding="utf-8", errors="replace")) if out.is_file() else []


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def match_device(key: tuple, emu_devices: list) -> int | None:
    """Where an emulator's list has this device: same name (one may hold the other), then which one of that model."""
    _, name, nth = key
    n = _plain(name)
    same = [i for i, d in enumerate(emu_devices) if _plain(d["name"]) == n]
    if not same and n:
        same = [i for i, d in enumerate(emu_devices) if _plain(d["name"]) and
                (n in _plain(d["name"]) or _plain(d["name"]) in n)]
    return same[nth] if nth < len(same) else None


def axis_name(index: int, items: list) -> str | None:
    """SDL counts the axes a device has, in DirectInput's order; the emulator names them."""
    present = [a for a in MAME_AXES if a in items] or MAME_AXES
    return present[index] if index < len(present) else None


def mame_ctrlr(controls: dict, devices: list, flip: tuple = ()) -> str:
    """The controller file: your devices as JOYCODE_1, 2, ... (stick first), and each control on its axis or button.
    flip: the axes turned round for this game ("y", "throttle", ...)."""
    number, maps = {}, []
    for k in used_devices(controls):
        i = match_device(k, devices)
        if i is not None:
            number[k] = (len(number) + 1, devices[i])
            maps.append((devices[i]["id"], len(number)))

    def axis(role: str):
        b = controls["axes"].get(role)
        if not b or key_of(b) not in number:
            return None
        n, d = number[key_of(b)]
        a = axis_name(b["index"], d["items"])
        # x and rudder were learned to the left, y and throttle forward. MAME wants right and back to count up, and
        # forward on the throttle to count up.
        up = -b["sign"] if role != "throttle" else b["sign"]
        if role in flip:
            up = -up
        return (f"JOYCODE_{n}_{a}", up > 0) if a else None

    def button(role: str):
        b = controls["buttons"].get(role)
        return f"JOYCODE_{number[key_of(b)][0]}_BUTTON{b['index'] + 1}" if b and key_of(b) in number else None

    ports = []

    def analog(kind: str, role: str):
        if a := axis(role):
            code, up = a
            ports.append((kind, code + ("" if up else "_REVERSE")))

    analog("P1_AD_STICK_X", "x")
    analog("P1_AD_STICK_Y", "y")
    analog("P1_AD_STICK_Z", "throttle")
    analog("P1_PEDAL", "throttle")
    analog("P2_AD_STICK_X", "rudder")  # Steel Talons' rudder
    stick = controls["axes"].get("x")
    hats = []
    if stick and key_of(stick) in number:
        n, d = number[key_of(stick)]
        hats = [(n, t) for t in d["items"] if t.startswith("HAT1")]
    for role, low, high in (("x", "LEFT", "RIGHT"), ("y", "UP", "DOWN")):
        if a := axis(role):
            code, up = a
            if role in flip and role == "y":  # an inverted Y is for flying, not for steering a ship up the screen
                up = not up
            for word, side in ((low, "NEG" if up else "POS"), (high, "POS" if up else "NEG")):
                seq = [f"KEYCODE_{word}", f"{code}_{side}_SWITCH"]
                seq += [f"JOYCODE_{n}_{t}" for n, t in hats if t[4:].startswith(word[0])]
                ports.append((f"P1_JOYSTICK_{word}", " OR ".join(seq)))
    for role, kind, key in (("fire", "P1_BUTTON1", "KEYCODE_LCONTROL"), ("fire2", "P1_BUTTON2", "KEYCODE_LALT"),
                            ("fire3", "P1_BUTTON3", "KEYCODE_SPACE"), ("fire4", "P1_BUTTON4", "KEYCODE_LSHIFT"),
                            ("fire5", "P1_BUTTON5", "KEYCODE_Z"), ("fire6", "P1_BUTTON6", "KEYCODE_X"),
                            ("start", "START1", "KEYCODE_1"), ("coin", "COIN1", "KEYCODE_5")):
        if b := button(role):
            ports.append((kind, f"{key} OR {b}"))

    lines = ['<?xml version="1.0"?>', "<!-- Written by ArcadeFlight before each game: Menu > Set up controls -->",
             '<mameconfig version="10">', '  <system name="default">', "    <input>"]
    lines += [f'      <mapdevice device={quoteattr(i)} controller="JOYCODE_{n}" />' for i, n in maps]
    for kind, seq in ports:
        lines.append(f'      <port type="{kind}"><newseq type="standard">{seq}</newseq></port>')
    return "\n".join(lines + ["    </input>", "  </system>", "</mameconfig>", ""])


# ---------------------------------------------------------------------------
# Supermodel


def supermodel_keys(controls: dict, devices: list, flip: tuple = ()) -> dict:
    """Supermodel's names for the same layout, for the Star Wars Trilogy lever; the keyboard keeps working."""
    def where(b):
        i = match_device(key_of(b), devices) if b else None
        return (i + 1, devices[i]) if i is not None else None

    out = {}
    for role, name in (("x", "InputAnalogJoyX"), ("y", "InputAnalogJoyY")):
        b = controls["axes"].get(role)
        if w := where(b):
            a = axis_name(b["index"], w[1]["items"])
            up = (-b["sign"] > 0) != (role in flip)
            if a and a.endswith("AXIS"):
                out[name] = f"JOY{w[0]}_{a}" + ("" if up else "_INV")
    for role, name, key in (("fire", "InputAnalogJoyTrigger", "KEY_A"), ("fire2", "InputAnalogJoyEvent", "KEY_S"),
                            ("fire3", "InputAnalogJoyTrigger2", "KEY_D"),
                            ("start", "InputStart1", "KEY_1"), ("coin", "InputCoin1", "KEY_3")):
        b = controls["buttons"].get(role)
        if (w := where(b)) and b["index"] < 12:  # Supermodel stops at button 12
            out[name] = f"{key},JOY{w[0]}_BUTTON{b['index'] + 1}"
    return out


def set_ini_keys(text: str, section: str, keys: dict) -> str:
    """Set keys in one [ section ] of an ini file and leave every other line as it is."""
    lines = text.splitlines()
    head = re.compile(r"^\s*\[\s*(.*?)\s*\]")
    start = next((i for i, l in enumerate(lines) if (m := head.match(l)) and m.group(1).lower() == section.lower()), None)
    if start is None:
        return "\n".join(lines + ["", f"[ {section} ]", "", *(f"{k} = {v}" for k, v in keys.items())]) + "\n"
    end = next((i for i in range(start + 1, len(lines)) if head.match(lines[i])), len(lines))
    left = dict(keys)
    for i in range(start + 1, end):
        k = lines[i].split("=", 1)[0].strip()
        if "=" in lines[i] and k in left:
            lines[i] = f"{k} = {left.pop(k)}"
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    lines[end:end] = [f"{k} = {v}" for k, v in left.items()]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------


def prepare(kind: str | None, exe: Path, rom: str, controls: dict, devices: list, flip: tuple = ()) -> list:
    """Hand the layout to the emulator about to start. Returns the arguments to add to its command line."""
    if not controls["axes"] and not controls["buttons"]:
        return []  # never set up: the emulator's own settings
    if kind == "mame":
        folder = exe.parent / "ctrlr"
        folder.mkdir(exist_ok=True)
        (folder / f"{CTRLR}.cfg").write_text(mame_ctrlr(controls, devices, flip), encoding="utf-8")
        return ["-ctrlrpath", str(folder), "-ctrlr", CTRLR]
    if kind == "supermodel":
        ini = exe.parent / "Config" / "Supermodel.ini"
        keys = supermodel_keys(controls, devices, flip)
        if keys and ini.is_file():
            old = ini.read_text(encoding="utf-8", errors="replace")
            new = set_ini_keys(old, "Global", keys)  # it reads input mappings nowhere else
            if new != old:
                ini.write_text(new, encoding="utf-8")
    return []
