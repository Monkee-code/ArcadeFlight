"""Tests for the flight part: learning the controls on any mix of sticks, handing them to MAME and Supermodel, and the
shipped game list. Fake devices stand in for real ones. Run: .venv\\Scripts\\python -m unittest
"""
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ["SDL_VIDEODRIVER"] = "dummy"
import flight_launcher as fl  # noqa: E402
import sticks  # noqa: E402
import updater  # noqa: E402

pygame = fl.pygame


class FakeJoy:
    def __init__(self, iid, guid, name=None, axes=0, buttons=12, rest=None):
        self.iid, self.guid, self.name = iid, guid, name or f"Fake {guid}"
        self.axes = list(rest) if rest else [0.0] * axes
        self.buttons = [False] * buttons

    def get_instance_id(self): return self.iid
    def get_guid(self): return self.guid
    def get_name(self): return self.name
    def get_numaxes(self): return len(self.axes)
    def get_numbuttons(self): return len(self.buttons)
    def get_numhats(self): return 0
    def get_axis(self, i): return self.axes[i]
    def get_button(self, i): return self.buttons[i]


def pads_of(*joys):
    pads = sticks.Pads()
    for j in joys:
        pads.by_iid[j.iid] = j
    return pads


def emu(name, *items, id=None):
    return {"name": name, "id": id or f"id-{name}", "items": list(items)}


class Walk:
    """Plays the walk-through: push an axis or press a button, then let go."""

    def __init__(self, pads, setup):
        self.L = sticks.Learner(pads, setup)

    def axis(self, joy, i, value, stays=False):
        rest = joy.axes[i]
        joy.axes[i] = value
        self.L.update(0.05)
        if not stays:
            joy.axes[i] = rest
        for _ in range(40):
            if self.L.phase != "release":
                break
            self.L.update(0.05)

    def press(self, joy, *buttons):
        for b in buttons:
            joy.buttons[b] = True
        self.L.update(0.05)
        for b in buttons:
            joy.buttons[b] = False
        self.L.update(0.05)

    def skip(self, n=1):
        for _ in range(n):
            self.L.skip()

    def result(self):
        assert self.L.done, self.L.current
        return self.L.result(sticks.load_controls(Path("nothing.json")))


def port(xml, kind):
    root = ET.fromstring(xml)
    return next((p.find("newseq").text for p in root.iter("port") if p.get("type") == kind), None)


class LearnTests(unittest.TestCase):
    def test_single_stick(self):
        joy = FakeJoy(1, "g1", axes=4)
        w = Walk(pads_of(joy), "single")
        w.axis(joy, 0, -1.0)
        w.axis(joy, 1, -1.0)
        w.axis(joy, 3, -1.0, stays=True)  # a slider stays forward; the time limit moves on
        w.axis(joy, 2, -1.0)  # twist
        w.press(joy, 0)
        w.press(joy, 1)
        w.skip(7)
        c = w.result()
        self.assertEqual([c["axes"][r]["index"] for r in sticks.ROLES], [0, 1, 3, 2])
        self.assertEqual(c["buttons"]["fire2"]["index"], 1)
        self.assertEqual(len(sticks.used_devices(c)), 1)
        xml = sticks.mame_ctrlr(c, [emu("Fake g1", "XAXIS", "YAXIS", "RZAXIS", "SLIDER1")])
        self.assertEqual(port(xml, "P1_AD_STICK_X"), "JOYCODE_1_XAXIS")
        self.assertEqual(port(xml, "P1_AD_STICK_Y"), "JOYCODE_1_YAXIS")
        self.assertEqual(port(xml, "P1_AD_STICK_Z"), "JOYCODE_1_SLIDER1_REVERSE")  # forward counts down on this one
        self.assertEqual(port(xml, "P2_AD_STICK_X"), "JOYCODE_1_RZAXIS")

    def test_a_stick_with_nothing_else(self):
        joy = FakeJoy(1, "g1", axes=2, buttons=2)
        w = Walk(pads_of(joy), "single")
        w.axis(joy, 0, -1.0)
        w.axis(joy, 1, -1.0)
        w.skip(2)
        w.press(joy, 0)
        w.skip(8)
        c = w.result()
        xml = sticks.mame_ctrlr(c, [emu("Fake g1", "XAXIS", "YAXIS")])
        self.assertIsNone(port(xml, "P1_AD_STICK_Z"))  # MAME's own default stays
        self.assertIn("KEYCODE_LCONTROL", port(xml, "P1_BUTTON1"))

    def hotas(self):
        pedals = FakeJoy(1, "p", "Pedals", rest=[-1.0, -1.0, 0.0], buttons=0)
        throttle = FakeJoy(2, "t", "Throttle", rest=[1.0, 0.0])
        stick = FakeJoy(3, "s", "Stick", axes=3)
        return pedals, throttle, stick

    def learn_hotas(self, pads, pedals, throttle, stick):
        w = Walk(pads, "hotas")
        w.axis(stick, 0, -1.0)
        w.axis(stick, 1, -1.0)
        w.axis(throttle, 0, -1.0, stays=True)
        w.axis(pedals, 2, -1.0)
        for b in range(6):
            w.press(stick, b)
        w.press(throttle, 5)
        w.press(throttle, 6)
        stick.buttons[0] = throttle.buttons[1] = True
        w.L.update(0.05)
        stick.buttons[0] = throttle.buttons[1] = False
        w.L.update(0.05)
        return w.result()

    def test_hotas_with_pedals_on_three_devices(self):
        pedals, throttle, stick = self.hotas()
        pads = pads_of(pedals, throttle, stick)
        c = self.learn_hotas(pads, pedals, throttle, stick)
        self.assertEqual([k[1] for k in sticks.used_devices(c)], ["Stick", "Throttle", "Pedals"])
        self.assertEqual(len(c["quit"]), 2)
        xml = sticks.mame_ctrlr(c, [emu("Pedals", "XAXIS", "YAXIS", "RZAXIS", id="a&b"), emu("Throttle", "ZAXIS", "RZAXIS"),
                                    emu("Stick", "XAXIS", "YAXIS", "RZAXIS")])
        maps = {m.get("controller"): m.get("device") for m in ET.fromstring(xml).iter("mapdevice")}
        self.assertEqual(maps, {"JOYCODE_1": "id-Stick", "JOYCODE_2": "id-Throttle", "JOYCODE_3": "a&b"})
        self.assertEqual(port(xml, "P1_AD_STICK_Z"), "JOYCODE_2_ZAXIS_REVERSE")
        self.assertEqual(port(xml, "P2_AD_STICK_X"), "JOYCODE_3_RZAXIS")
        self.assertEqual(port(xml, "START1"), "KEYCODE_1 OR JOYCODE_2_BUTTON6")

    def test_plugged_in_another_order_and_unplugged(self):
        pedals, throttle, stick = self.hotas()
        c = self.learn_hotas(pads_of(pedals, throttle, stick), pedals, throttle, stick)
        again = pads_of(stick, pedals, throttle)
        self.assertIs(again.find(c["axes"]["throttle"]), throttle)
        stick.buttons[0] = throttle.buttons[1] = True
        self.assertTrue(all(again.is_down(b) for b in c["quit"]))
        again.remove(throttle.iid)
        self.assertIsNone(again.find(c["axes"]["throttle"]))
        self.assertFalse(all(again.is_down(b) for b in c["quit"]))
        xml = sticks.mame_ctrlr(c, [emu("Stick", "XAXIS", "YAXIS")])  # flies on without the throttle
        self.assertEqual(port(xml, "P1_AD_STICK_X"), "JOYCODE_1_XAXIS")
        self.assertIsNone(port(xml, "P1_AD_STICK_Z"))

    def test_two_sticks_of_one_model(self):
        left, right = FakeJoy(1, "s", "Gladiator", axes=3), FakeJoy(2, "s", "Gladiator", axes=3)
        w = Walk(pads_of(left, right), "hosas")
        w.axis(right, 0, -1.0)
        w.axis(right, 1, -1.0)
        w.axis(left, 1, -1.0)
        w.axis(left, 0, -1.0)
        w.press(right, 0)
        w.skip(8)
        c = w.result()
        self.assertEqual((c["axes"]["x"]["nth"], c["axes"]["throttle"]["nth"]), (1, 0))
        devs = [emu("Gladiator", "XAXIS", "YAXIS", id="one"), emu("Gladiator", "XAXIS", "YAXIS", id="two")]
        xml = sticks.mame_ctrlr(c, devs)
        self.assertEqual([m.get("device") for m in ET.fromstring(xml).iter("mapdevice")], ["two", "one"])
        self.assertEqual(port(xml, "P1_AD_STICK_Z"), "JOYCODE_2_YAXIS_REVERSE")
        self.assertTrue(sticks.twins(c))
        sticks.swap_twins(c)
        self.assertEqual([m.get("device") for m in ET.fromstring(sticks.mame_ctrlr(c, devs)).iter("mapdevice")], ["one", "two"])

    def test_one_button_does_not_make_a_quit_combo(self):
        joy = FakeJoy(1, "g1", axes=2)
        w = Walk(pads_of(joy), "single")
        w.skip(len(w.L.steps) - 1)
        w.press(joy, 3)
        self.assertFalse(w.L.done)
        w.press(joy, 3, 4)
        self.assertTrue(w.L.done)


def simple_controls(**more):
    d = {"guid": "g", "name": "Stick", "nth": 0}
    c = sticks.load_controls(Path("nothing.json"))
    c["axes"] = {"x": {"kind": "axis", **d, "index": 0, "sign": -1}, "y": {"kind": "axis", **d, "index": 1, "sign": -1},
                 "throttle": {"kind": "axis", **d, "index": 2, "sign": 1}}
    c["buttons"] = {"fire": {"kind": "button", **d, "index": 0}, "fire2": {"kind": "button", **d, "index": 14}}
    c.update(more)
    return c


STICK = [emu("Other pad", "XAXIS"), emu("Stick", "XAXIS", "YAXIS", "ZAXIS", "HAT1UP", "HAT1DOWN")]


class HandOverTests(unittest.TestCase):
    def test_turning_an_axis_round_for_one_game(self):
        xml = sticks.mame_ctrlr(simple_controls(), STICK, ("y", "throttle"))
        self.assertEqual(port(xml, "P1_AD_STICK_Y"), "JOYCODE_1_YAXIS_REVERSE")
        self.assertEqual(port(xml, "P1_AD_STICK_Z"), "JOYCODE_1_ZAXIS_REVERSE")
        self.assertEqual(port(xml, "P1_AD_STICK_X"), "JOYCODE_1_XAXIS")

    def test_digital_games_use_the_stick_and_its_hat(self):
        xml = sticks.mame_ctrlr(simple_controls(), STICK)
        self.assertEqual(port(xml, "P1_JOYSTICK_LEFT"), "KEYCODE_LEFT OR JOYCODE_1_XAXIS_NEG_SWITCH")
        self.assertEqual(port(xml, "P1_JOYSTICK_UP"), "KEYCODE_UP OR JOYCODE_1_YAXIS_NEG_SWITCH OR JOYCODE_1_HAT1UP")

    def test_supermodel(self):
        keys = sticks.supermodel_keys(simple_controls(), STICK, ("y",))
        self.assertEqual(keys["InputAnalogJoyX"], "JOY2_XAXIS")
        self.assertEqual(keys["InputAnalogJoyY"], "JOY2_YAXIS_INV")
        self.assertEqual(keys["InputAnalogJoyTrigger"], "KEY_A,JOY2_BUTTON1")
        self.assertNotIn("InputAnalogJoyEvent", keys)  # button 15: Supermodel stops at 12

    def test_only_the_named_ini_keys_change(self):
        old = "; mine\n[ Global ]\nInputAnalogJoyX = JOY_XAXIS\nOther = 1\n\n[ scud ]\nInputAnalogJoyX = KEEP\n"
        new = sticks.set_ini_keys(old, "Global", {"InputAnalogJoyX": "JOY2_XAXIS", "New": "2"})
        self.assertEqual(new, "; mine\n[ Global ]\nInputAnalogJoyX = JOY2_XAXIS\nOther = 1\nNew = 2\n\n[ scud ]\nInputAnalogJoyX = KEEP\n")
        self.assertEqual(sticks.set_ini_keys(new, "Global", {"New": "2"}), new)

    def test_nothing_is_written_before_the_controls_are_set_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "mame.exe"
            self.assertEqual(sticks.prepare("mame", exe, "gloc", sticks.load_controls(Path("no")), []), [])
            self.assertEqual(list(Path(tmp).iterdir()), [])
            args = sticks.prepare("mame", exe, "gloc", simple_controls(), STICK)
            self.assertTrue((Path(tmp) / "ctrlr" / "arcadeflight.cfg").is_file())
            self.assertEqual(args[-2:], ["-ctrlr", "arcadeflight"])

    def test_names_that_differ_a_little_still_match(self):
        self.assertEqual(sticks.match_device(("g", "Thrustmaster T.16000M", 0), [emu("Pad"), emu("T.16000M")]), 1)
        self.assertIsNone(sticks.match_device(("g", "Stick", 1), [emu("Stick")]))

    def test_mames_own_list(self):
        self.assertEqual(sticks.parse_mame_devices("Stick\tid 1\tXAXIS,BUTTON1\n\nbroken\n"),
                         [{"name": "Stick", "id": "id 1", "items": ["XAXIS", "BUTTON1"]}])


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    def setUp(self):
        self.app = fl.App(headless=True)
        self.app.pads = pads_of(FakeJoy(1, "g", "Stick", axes=3))
        self.app.controls = simple_controls()
        self.app.flips, self.app.springs, self.app.builds = {}, {}, {}
        p = mock.patch.object(fl.artwork, "key_down", side_effect=lambda vk: self.esc)
        self.esc = False
        p.start()
        self.addCleanup(p.stop)

    def select(self, gid):
        self.app.tab = 0
        self.app.sel[0] = [g.id for g in self.app.tab_games()].index(gid)
        return self.app.current_game()

    def key(self, k, up=True):
        self.app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k))
        if up:
            self.app.handle_event(pygame.event.Event(pygame.KEYUP, key=k))
        self.app.update(0.01)

    def labels(self):
        return [l for l, _ in self.app.menu_items()]

    def test_the_keyboard_browses_and_the_stick_does_not(self):
        self.app.tab, self.app.sel = 0, {}
        self.app.pads.devices()[0].axes[0] = 1.0
        self.app.update(1)
        self.assertEqual(self.app.sel.get(0, 0), 0)
        self.key(pygame.K_RIGHT)
        self.assertEqual(self.app.sel[0], 1)
        self.key(pygame.K_PAGEDOWN)
        self.assertEqual(self.app.tab, 1)
        self.key(pygame.K_ESCAPE)
        self.assertEqual(self.app.state, "menu")

    def test_a_held_enter_starts_once(self):
        with mock.patch.object(self.app, "launch") as launch:
            for _ in range(3):  # Windows repeats a held key
                self.key(pygame.K_RETURN, up=False)
            self.assertEqual(launch.call_count, 1)

    def start(self, gid):
        g = self.select(gid)
        plan = fl.LaunchPlan(["x/mame.exe", "rom", "-rompath", "r"], Path("."), None, None)
        started = []
        with mock.patch.object(fl, "plan_launch", return_value=plan), \
                mock.patch.object(fl.App, "emulator_devices", return_value=STICK), \
                mock.patch.object(fl.sticks, "prepare", side_effect=lambda *a: started.append(a) or ["-ctrlr", "c"]), \
                mock.patch.object(fl.subprocess, "Popen",
                                  side_effect=lambda cmd, cwd, env: started.append(cmd) or SimpleNamespace(poll=lambda: None, pid=1, wait=lambda timeout: 0)):
            self.app.launch(g)
        return started

    def test_holding_esc_quits_and_does_not_open_the_menu(self):
        self.start("galaga")
        self.assertEqual(self.app.state, "running")
        with mock.patch.object(fl, "kill_tree") as kill:
            self.esc = True
            self.app.update(1.0)
            self.assertFalse(kill.called)
            self.app.update(1.0)
            self.assertTrue(kill.called)
        self.assertEqual(self.app.state, "browse")
        self.key(pygame.K_ESCAPE, up=False)  # still held from quitting
        self.assertEqual(self.app.state, "browse")
        self.esc = False
        self.app.update(0.01)
        self.app.handle_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_ESCAPE))
        self.key(pygame.K_ESCAPE)
        self.assertEqual(self.app.state, "menu")

    def test_two_held_buttons_quit_too(self):
        joy = self.app.pads.devices()[0]
        self.app.controls["quit"] = [{"kind": "button", **self.app.pads.identity(joy), "index": i} for i in (2, 3)]
        self.start("galaga")
        with mock.patch.object(fl, "kill_tree") as kill:
            joy.buttons[2] = True
            self.app.update(3.0)
            self.assertFalse(kill.called)
            joy.buttons[3] = True
            self.app.update(3.0)
            self.assertTrue(kill.called)

    def test_the_game_gets_the_layout_and_its_own_flips(self):
        g = self.select("gloc")
        self.assertIn("Y axis: normal", self.labels())
        self.assertIn("Throttle: normal", self.labels())
        self.app.toggle_flip(g, "y")
        self.assertIn("Y axis: reversed", self.labels())
        prepared, cmd = self.start("gloc")
        self.assertEqual((prepared[0], prepared[2], prepared[5]), ("mame", "gloc", ("y",)))
        self.assertEqual(cmd[-2:], ["-ctrlr", "c"])
        self.app.toggle_flip(g, "y")
        self.assertEqual(self.app.flips, {})
        self.select("galaga")  # a joystick game has no axis to turn round
        self.assertNotIn("Y axis: normal", self.labels())

    def test_force_feedback_only_when_you_say_so(self):
        self.select("gloc")
        self.assertFalse([l for l in self.labels() if l.startswith("Centring spring")])
        self.start("gloc")
        self.assertEqual(self.app.run_spring, 0)
        self.app.game_ended(False)
        self.assertNotIn("-force-feedback", self.start("swtrilgy")[-1])
        self.app.game_ended(False)
        self.app.toggle_ffb()
        self.select("gloc")
        self.assertIn("Centring spring: 40%", self.labels())
        self.start("gloc")
        self.assertEqual(self.app.run_spring, 40)
        self.app.game_ended(False)
        self.assertEqual(self.start("swtrilgy")[-1][-1], "-force-feedback")
        self.assertEqual(self.app.run_spring, 0)  # the game's own force feedback, so no spring on top
        self.app.game_ended(False)

    def test_the_setup_screens_by_keyboard(self):
        app = self.app
        app.start_learn()
        self.assertIsNone(app.learner)
        self.key(pygame.K_DOWN)
        self.key(pygame.K_RETURN)
        self.assertEqual(app.learner.setup, "hotas")
        app.draw(0.01)
        joy = app.pads.devices()[0]
        joy.axes[0] = -1.0
        app.update(0.05)
        app.draw(0.01)
        joy.axes[0] = 0.0
        app.update(0.05)
        for _ in range(len(app.learner.steps) - 1):
            self.key(pygame.K_RETURN)
        self.assertEqual(app.state, "browse")
        self.assertEqual((app.controls["setup"], list(app.controls["axes"])), ("hotas", ["x"]))

    def test_cancelling_or_pressing_nothing_keeps_the_controls(self):
        before = dict(self.app.controls)
        self.app.start_learn()
        self.key(pygame.K_ESCAPE)
        self.assertEqual((self.app.state, self.app.controls), ("browse", before))
        self.app.start_learn()
        self.key(pygame.K_RETURN)
        for _ in range(len(self.app.learner.steps)):
            self.key(pygame.K_RETURN)
        self.assertEqual((self.app.state, self.app.controls), ("browse", before))

    def test_mame_is_asked_once_per_set_of_devices(self):
        ready = fl.LaunchPlan(["x/mame.exe", "rom", "-rompath", "r"], Path("."), None, None)
        with mock.patch.object(fl, "plan_launch", return_value=ready), \
                mock.patch.object(fl.sticks, "mame_devices", return_value=STICK) as ask:
            self.app.emulator_devices()
            self.app.emulator_devices()
            self.assertEqual(ask.call_count, 1)
            self.app.pads.by_iid[9] = FakeJoy(9, "t", "Throttle", axes=1)
            self.app.emulator_devices()
            self.assertEqual(ask.call_count, 2)


class ShippedListTests(unittest.TestCase):
    def setUp(self):
        self.cfg = fl.load_config(fl.CONFIG_PATH)

    def test_every_version_is_well_formed(self):
        ids = [g.id for g in self.cfg.games]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(self.cfg.games), 83)
        systems = {s["id"] for s in self.cfg.systems}
        sources = {u["id"] for u in self.cfg.updates}
        for g in self.cfg.games:
            self.assertIn(g.system, systems)
            for vid, _, e in fl.game_versions(g, self.cfg.emulators):
                self.assertIn(e.ffb, fl.FFB_LABELS, f"{g.id} {vid}")
                self.assertTrue(set(e.axes or []) <= set(sticks.ROLES))
                self.assertTrue(e.source is None or e.source in sources)
                self.assertTrue(e.emulator is None or e.emulator in self.cfg.emulators)
                self.assertFalse(e.exe and Path(e.exe).is_absolute())
        for u in self.cfg.updates:
            updater.Source.from_dict(u)

    def test_a_port_inherits_nothing_of_the_emulator_version(self):
        g = next(g for g in self.cfg.games if g.id == "aburner2")
        v = {vid: e for vid, _, e in fl.game_versions(g, self.cfg.emulators)}["recomp"]
        self.assertEqual((v.emulator, v.rom, v.axes), (None, None, None))

    def test_7z_and_zip_sets_and_a_clone_in_its_parents_file(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fl, "APP_DIR", Path(tmp)):
            for f in ("Emulators/MAME/mame.exe", "ROMs/mame/gloc.7z", "ROMs/mame/starblad.zip"):
                (Path(tmp) / f).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / f).write_bytes(b"")
            by = {g.id: g for g in self.cfg.games}
            self.assertTrue(fl.plan_launch(by["gloc"], self.cfg.emulators).ready)
            self.assertTrue(fl.plan_launch(by["starblad"], self.cfg.emulators).ready)
            r360 = {vid: e for vid, _, e in fl.game_versions(by["gloc"], self.cfg.emulators)}["r360"]
            plan = fl.plan_launch(r360, self.cfg.emulators)
            self.assertTrue(plan.ready)
            self.assertEqual(plan.cmd[1], "glocr360")
            self.assertIn("galaga.zip", fl.plan_launch(by["galaga"], self.cfg.emulators).problem)


if __name__ == "__main__":
    unittest.main()
