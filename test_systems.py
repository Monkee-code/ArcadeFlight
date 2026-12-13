"""Tests for consoles, DOS and PC games: the stick as each program wants it, the CRT filter, the setup text, Steam links
and finding discs. Run: .venv\\Scripts\\python -m unittest
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ["SDL_VIDEODRIVER"] = "dummy"
import crt  # noqa: E402
import flight_launcher as fl  # noqa: E402
import padmap  # noqa: E402
import sticks  # noqa: E402

GUID = "030000004f0400000a04000000000000"


def axis(i, sign, guid=GUID, name="Stick"):
    return {"guid": guid, "name": name, "nth": 0, "kind": "axis", "index": i, "sign": sign}


def button(i, guid=GUID, name="Stick"):
    return {"guid": guid, "name": name, "nth": 0, "kind": "button", "index": i}


CONTROLS = {"axes": {"x": axis(0, -1), "y": axis(1, -1), "throttle": axis(2, -1)},
            "buttons": {"fire": button(0), "start": button(7)}, "setup": "hotas", "quit": [], "ffb": False}
ORDER = [sticks.key_of(axis(0, -1))]


class PadTests(unittest.TestCase):
    def test_stick_throttle_and_buttons_become_a_pad(self):
        pad = padmap.virtual_pad(CONTROLS)
        self.assertEqual([pad[p][0]["sign"] for p in ("lx-", "lx+", "ly-", "ly+")], [-1, 1, -1, 1])
        self.assertEqual(pad["r2"][0]["index"], 2)
        self.assertEqual(pad["a"][0]["index"], 0)

    def test_a_flipped_axis_swaps_its_ends(self):
        pad = padmap.virtual_pad(CONTROLS, flip=("y",))
        self.assertEqual((pad["ly-"][0]["sign"], pad["ly+"][0]["sign"]), (1, -1))

    def test_stick_as_directional_pad_too(self):
        pad = padmap.virtual_pad(CONTROLS, {"stick": "ld"})
        self.assertTrue(any(b["kind"] == "axis" for b in pad["dl"]))
        self.assertIn("lx-", pad)
        self.assertNotIn("lx-", padmap.virtual_pad(CONTROLS, {"stick": "d"}))

    def test_the_stick_as_a_gamepad_for_ports(self):
        line = padmap.gamepad_env(padmap.virtual_pad(CONTROLS))["SDL_GAMECONTROLLERCONFIG"]
        self.assertTrue(line.startswith(GUID[:4] + "0000" + GUID[8:] + ",Stick,"))
        for part in ("a:b0", "-leftx:-a0", "+leftx:+a0", "righttrigger:-a2", "platform:Windows"):
            self.assertIn(part, line)

    def test_no_sticks_no_gamepad(self):
        self.assertEqual(padmap.gamepad_env(padmap.virtual_pad({"axes": {}, "buttons": {}})), {})

    def test_playstation_binds_keep_the_keyboard(self):
        binds = padmap.ps_binds(padmap.virtual_pad(CONTROLS), ORDER, "")
        self.assertEqual(binds["Cross"], ["Keyboard/Z", "SDL-0/Button0"])
        self.assertEqual(binds["LLeft"], ["SDL-0/-Axis0"])


class FileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_set_ini_changes_only_its_keys(self):
        f = self.dir / "a.ini"
        f.write_text("[One]\nkeep = 1\nset = old\n\n[Two]\nset = other\n", encoding="utf-8")
        padmap.set_ini(f, "One", {"set": ["a", "b"]})
        self.assertEqual(f.read_text(encoding="utf-8"), "[One]\nkeep = 1\nset = a\nset = b\n\n[Two]\nset = other\n")

    def test_a_dos_game_starts_another_way_with_a_stick(self):
        opts = {"dir": "F19", "machine": "tandy", "cycles": 900, "run": ["keys"], "run_stick": ["stick"], "crt": True}
        self.assertIn("\nkeys\nexit", padmap.dosbox_conf(opts, False))
        text = padmap.dosbox_conf(opts, True)
        for part in ("\nstick\nexit", "shader = crt-auto-machine", "machine = tandy", 'mount c "../../ROMs/dos/F19"'):
            self.assertIn(part, text)
        self.assertIn("shader = sharp", padmap.dosbox_conf({**opts, "crt": False}, False))

    def test_crt_filter_comes_and_goes_and_leaves_other_dlls_alone(self):
        shade, exe = self.dir / "ReShade", self.dir / "Emu"
        shade.mkdir()
        exe.mkdir()
        (shade / "ReShade64.dll").write_bytes(b"..crosire..")
        c = {"dll": "dxgi.dll", "lines": 240}
        self.assertTrue(crt.apply(exe, shade, c, True, 1440))
        self.assertIn("scanline_thickness=6", (exe / crt.PRESET).read_text(encoding="utf-8"))
        self.assertFalse(crt.apply(exe, shade, c, False, 1440))
        self.assertFalse((exe / "dxgi.dll").exists())
        (exe / "dxgi.dll").write_bytes(b"somebody else's")
        self.assertFalse(crt.apply(exe, shade, c, True, 1440))
        self.assertEqual((exe / "dxgi.dll").read_bytes(), b"somebody else's")

    def test_a_disc_is_found_in_its_own_folder_whatever_its_region(self):
        d = self.dir / "Colony Wars III - Red Sun (USA)"
        d.mkdir()
        (d / "Colony Wars III - Red Sun (USA).cue").write_bytes(b"")
        self.assertEqual(fl.find_rom([self.dir], "Colony Wars*Red Sun*", [".cue", ".chd"]).parent, d)
        self.assertEqual(fl.find_rom([self.dir], d.name, [".cue"]).parent, d)
        self.assertIsNone(fl.find_rom([self.dir], "Star Ixiom*", [".cue"]))
        self.assertEqual(fl.file_hint("Colony Wars*Red Sun*"), "Colony Wars ... Red Sun")

    def test_games_of_this_pc_come_from_their_own_file(self):
        (self.dir / "launcher.json").write_text(json.dumps({"games": [{"id": "a", "title": "A", "system": "s"}]}))
        (self.dir / "local-games.json").write_text(json.dumps({"games": [{"id": "b", "title": "B", "system": "s"}]}))
        self.assertEqual([g.id for g in fl.load_config(self.dir / "launcher.json").games], ["a", "b"])
        (self.dir / "local-games.json").write_text("broken")
        with mock.patch.object(fl, "log"):
            self.assertEqual([g.id for g in fl.load_config(self.dir / "launcher.json").games], ["a"])


class ListTests(unittest.TestCase):
    def setUp(self):
        self.cfg = fl.load_config(fl.CONFIG_PATH)
        self.by = {g.id: g for g in self.cfg.games}

    def versions(self, id):
        return {vid: e for vid, _, e in fl.game_versions(self.by[id], self.cfg.emulators)}

    def test_an_emulator_version_inherits_nothing_of_a_port(self):
        v = self.versions("ac2")["duckstation"]
        self.assertEqual((v.exe, v.args, v.emulator), (None, None, "duckstation"))

    def test_console_games_have_what_their_emulator_needs(self):
        for g in self.cfg.games:
            for vid, _, e in fl.game_versions(g, self.cfg.emulators):
                kind = self.cfg.emulators.get(e.emulator or "", {}).get("input")
                if kind == "ares":
                    self.assertIn(e.opts["system"], padmap.ARES, f"{g.id} {vid}")
                if kind == "dosbox":
                    self.assertTrue(e.opts["dir"] and e.opts["run"], f"{g.id} {vid}")
                if kind not in (None, "mame", "supermodel"):
                    self.assertIn(kind, padmap.KINDS)

    def test_every_version_says_what_to_fly_it_with(self):
        for g in self.cfg.games:
            for vid, _, e in fl.game_versions(g, self.cfg.emulators):
                rows = dict(fl.setup_lines(e, self.cfg.emulators))
                self.assertTrue({"Best with", "Uses", "Force feedback"} < set(rows) and all(rows.values()), f"{g.id} {vid}")
                self.assertLessEqual(len(rows), 4, f"{g.id} {vid}: more than the screen has room for")
        self.assertIn("HOSAS", dict(fl.setup_lines(self.by["voot"], self.cfg.emulators))["Best with"])
        self.assertIn("HOTAS with pedals", dict(fl.setup_lines(self.by["airco22b"], self.cfg.emulators))["Best with"])

    def test_vector_games_have_no_scan_lines(self):
        self.assertIsNone(fl.crt_of(self.by["starwars"], self.cfg.emulators))
        self.assertEqual(fl.crt_of(self.by["gloc"], self.cfg.emulators)["dll"], "opengl32.dll")
        self.assertEqual(fl.crt_of(self.by["f19"], self.cfg.emulators), {})

    def test_port_cache_moves_with_the_app(self):
        app = mock.Mock(controls={"ffb": False})
        app.set_crt.return_value = ([], {}, False)
        app.hand_over_controls.return_value = ([], {})
        original = os.environ.get("LOCALAPPDATA")
        with tempfile.TemporaryDirectory() as root:
            plan = fl.LaunchPlan(["Macross_VF_X2_Recompiled.exe"], Path(root), None, None)
            game = self.by["macrossvfx2"]
            _, env = fl.App.start_command(app, game, game, plan)
            self.assertEqual(Path(env["LOCALAPPDATA"]), Path(root) / "userdata")
            self.assertTrue(Path(env["LOCALAPPDATA"]).is_dir())
            self.assertEqual(original, os.environ.get("LOCALAPPDATA"))

    def test_options_come_before_the_games_file(self):
        app = mock.Mock(config=self.cfg, controls={**CONTROLS, "ffb": False})
        app.set_crt.return_value = ([], {"A": "1"}, True)
        app.hand_over_controls.return_value = (["--option"], {"B": "2"})
        app.emulator_input.return_value = "ares"
        plan = fl.LaunchPlan(["ares.exe", "game.nes"], Path("."), None, None)
        cmd, env = fl.App.start_command(app, self.by["topgun"], self.by["topgun"], plan)
        self.assertEqual(cmd, ["ares.exe", "--option", "game.nes"])
        self.assertEqual((env["A"], env["B"]), ("1", "2"))


class DiscSetTests(unittest.TestCase):
    def test_a_list_of_discs_comes_before_its_first_disc(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "G (Disc 1)").mkdir()
            (t / "G (Disc 1)" / "G (Disc 1).cue").touch()
            self.assertEqual(fl.find_rom([t], "G*", [".cue", ".m3u"]).name, "G (Disc 1).cue")
            (t / "G.m3u").touch()
            self.assertEqual(fl.find_rom([t], "G*", [".cue", ".m3u"]).name, "G.m3u")


class IniTests(unittest.TestCase):
    def test_sets_only_those_keys(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "settings.ini"
            p.write_bytes(b"[Settings]\r\nJoystick=0\r\nPlayerName=\"x\"\r\n[freecam]\r\nJoystick=0\r\n")
            self.assertTrue(fl.set_ini(p, "settings", {"Joystick": 1, "FullScreenMode": 1}))
            self.assertEqual(p.read_text(encoding="latin-1").splitlines(),
                             ["[Settings]", "Joystick=1", 'PlayerName="x"', "FullScreenMode=1", "[freecam]", "Joystick=0"])
            self.assertFalse(fl.set_ini(p, "Settings", {"Joystick": 1}))

    def test_new_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.ini"
            fl.set_ini(p, "S", {"A": 1})
            self.assertEqual(p.read_text(encoding="latin-1").splitlines(), ["[S]", "A=1"])

    def test_listed_games_with_a_disc_check_for_it(self):
        g = next(g for g in fl.load_config().games if g.id == "mechwarrior3")
        self.assertTrue(g.disc and any(r["file"] == g.disc for r in g.roms))


class LinkTests(unittest.TestCase):
    def setUp(self):
        fl.pygame.init()
        with mock.patch.object(fl.App, "load_state"):
            self.app = fl.App(headless=True)
        self.app.save_state = lambda: None
        self.game = next(g for g in self.app.config.games if g.id == "elite")
        self.app.plans[self.game.id] = fl.plan_launch(self.game, self.app.config.emulators)

    def start(self, installed):
        with mock.patch.object(fl, "steam_installed", return_value=installed), \
                mock.patch.object(fl.os, "startfile", create=True) as opened, \
                mock.patch.object(fl.App, "current_game", return_value=self.game, create=True):
            self.app.launch(self.game)
        self.assertIsNone(self.app.proc)
        return opened.call_args[0][0]

    def test_steam_starts_an_installed_game_and_shows_the_page_of_another(self):
        self.assertEqual(self.start(True), "steam://rungameid/359320")
        self.assertEqual(self.start(False), "steam://store/359320")

    def test_a_gog_game_starts_from_its_own_folder(self):
        self.game = next(g for g in self.app.config.games if g.id == "freespace2")
        self.app.builds[self.game.id] = "gog"
        with mock.patch.object(fl, "gog_game", return_value={"exe": "E:/x/fs2.exe", "args": "-a", "dir": "E:/x"}), \
                mock.patch.object(fl.os, "startfile", create=True) as opened:
            self.app.launch(self.game)
            opened.assert_called_once_with("E:/x/fs2.exe", "open", "-a", "E:/x")
        with mock.patch.object(fl, "gog_game", return_value=None), mock.patch.object(fl.os, "startfile", create=True) as opened:
            self.app.launch(self.game)
            opened.assert_called_once_with("goggalaxy://openGameView/5")

    def test_the_store_that_has_the_game_is_used(self):
        game = next(g for g in self.app.config.games if g.id == "freespace2")
        for steam, gog, used in ((True, True, "main"), (False, True, "gog"), (False, False, "main")):
            with mock.patch.object(fl, "steam_installed", return_value=steam), \
                    mock.patch.object(fl, "gog_game", return_value={} if gog else None):
                self.app.refresh_plans()
                self.assertEqual(self.app.version_of(game), used)
                self.assertEqual(self.app.plans[game.id].installed, steam or gog)

    def test_only_store_game_links_are_allowed(self):
        for link in ("gog://invalid", "steam://install/5", "steam://rungameid/5?extra"):
            self.game.link = link
            self.assertFalse(fl.plan_launch(self.game, {}).ready)

    def test_external_game_paths_are_rejected(self):
        self.game.link = None
        self.game.exe = "../External/game.exe"
        self.assertIn("Copy the game", fl.plan_launch(self.game, {}).problem)

    def test_a_windowed_port_fills_the_screen_in_its_first_minute_only(self):
        self.app.proc, self.app.fill_time = mock.Mock(pid=1), 60.0
        with mock.patch.object(fl.artwork, "process_tree", return_value={1}), \
                mock.patch.object(fl.artwork, "game_window", return_value=77), \
                mock.patch.object(fl.screen, "fill") as fill:
            for _ in range(700):
                self.app.fill_screen(0.1)
            self.assertIn(fill.call_count, (60, 61))
            fill.assert_called_with(77)
            self.app.proc, calls = None, fill.call_count
            self.app.fill_time = 60.0
            self.app.fill_screen(2)
            self.assertEqual(fill.call_count, calls)

    def test_links_are_never_captured(self):
        self.app.headless = False
        with mock.patch.object(self.app, "busy", return_value=False):
            self.app.start_capture([self.game])
        self.assertIsNone(self.app.capture)


if __name__ == "__main__":
    unittest.main()
