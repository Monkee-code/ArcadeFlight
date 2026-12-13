"""Tests for what ArcadeFlight shares with ArcadeRacers: starting games, updates, mods, pictures, the spring.
The flight controls have their own in test_flight.py. Run both: .venv\\Scripts\\python -m unittest
"""
import os
import sys
import tempfile
import types
import json
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from dataclasses import replace

os.environ["SDL_VIDEODRIVER"] = "dummy"
import artwork  # noqa: E402
import mods  # noqa: E402
import spring as spring_mod  # noqa: E402
import updater  # noqa: E402
import flight_launcher as wl  # noqa: E402


class BrowseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wl.pygame.init()
        cls.app = wl.App(headless=True)

    def setUp(self):
        self.app.state, self.app.tab, self.app.sel, self.app.first_row = "browse", 0, {}, {}
        self.app.view = "grid"

    def test_grid_moves_by_rows_and_scrolls(self):
        app = self.app
        n = len(app.tab_games())
        app.browse_action("down")
        self.assertEqual(app.sel[0], wl.COLS)
        for _ in range(3):
            app.browse_action("down")
        self.assertEqual(app.sel[0], 4 * wl.COLS)
        self.assertEqual(app.first_row[0], 4 - wl.ROWS_VISIBLE + 1)  # scrolled to keep it in view
        app.browse_action("up")
        self.assertEqual(app.sel[0], 3 * wl.COLS)
        app.sel[0] = n - 2
        app.browse_action("right")
        app.browse_action("right")  # steering wraps from the last game to the first
        self.assertEqual(app.sel[0], 0)
        self.assertEqual(app.first_row[0], 0)

    def test_down_into_a_shorter_last_row_goes_to_the_last_game(self):
        app = self.app
        games = list(app.config.games)
        n = 2 * wl.COLS + 2  # a last row of 2 under two full rows
        app.config.games = games[:n]
        try:
            app.sel[0] = 2 * wl.COLS - 1  # end of the row above the last
            app.browse_action("down")
            self.assertEqual(app.sel[0], n - 1)
        finally:
            app.config.games = games

    def test_carousel_uses_up_down_for_systems(self):
        app = self.app
        app.toggle_view()
        self.assertEqual(app.view, "carousel")
        app.browse_action("down")
        self.assertEqual(app.tab, 1)
        app.browse_action("up")
        self.assertEqual(app.tab, 0)
        app.toggle_view()
        self.assertEqual(app.view, "grid")


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "roms").mkdir()
        from unittest.mock import patch
        self.enterContext(patch.object(wl, "APP_DIR", self.tmp))
        self.exe = self.tmp / "Supermodel.exe"
        self.exe.write_bytes(b"")
        self.emus = {"supermodel": {"name": "Supermodel", "exe": str(self.exe), "romdir": "roms",
                                    "check_rom": True, "args": ["{rom_file}", "-fullscreen"]}}

    def test_ready_when_exe_and_rom_exist(self):
        (self.tmp / "roms" / "scud.zip").write_bytes(b"")
        g = wl.Game(id="scud", title="Scud Race", system="model3", emulator="supermodel", rom="scud")
        p = wl.plan_launch(g, self.emus)
        self.assertTrue(p.ready, p.problem)
        self.assertEqual(p.cmd, [str(self.exe), str(self.tmp / "roms" / "scud.zip"), "-fullscreen"])
        self.assertEqual(p.cwd, self.tmp)

    def test_extra_args_follow_the_emulators(self):
        (self.tmp / "roms" / "scud.zip").write_bytes(b"")
        g = wl.Game(id="scud", title="Scud Race", system="model3", emulator="supermodel", rom="scud",
                    extra_args=["-ffb-scud-enhanced", "-game={rom}"])
        self.assertEqual(wl.plan_launch(g, self.emus).cmd[2:], ["-fullscreen", "-ffb-scud-enhanced", "-game=scud"])

    def test_missing_rom_and_missing_exe(self):
        g = wl.Game(id="eca", title="ECA", system="model3", emulator="supermodel", rom="eca")
        plan = wl.plan_launch(g, self.emus)
        self.assertIn("Missing eca.zip: put it in", plan.problem)
        self.assertEqual([n for n, _ in plan.missing], ["eca.zip"])
        self.emus["supermodel"]["exe"] = str(self.tmp / "nope.exe")
        self.assertIn("Supermodel not found", wl.plan_launch(g, self.emus).problem)

    def test_port_without_exe_offers_its_page(self):
        g = wl.Game(id="rush", title="Rush", system="pc", exe="", url="https://example.invalid/")
        p = wl.plan_launch(g, self.emus)
        self.assertFalse(p.ready)
        self.assertEqual(p.url, "https://example.invalid/")


class TeknoParrotPathTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.games = self.tmp / "ROMs" / "teknoparrot"
        (self.games / "Rally & Co [TP]" / "Rally").mkdir(parents=True)
        (self.games / "Rally & Co [TP]" / "Rally" / "Rally.exe").write_bytes(b"")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_moved_game_path_is_found_again(self):
        prof = self.tmp / "SR3.xml"
        prof.write_bytes(b"\xef\xbb\xbf<GameProfile>\r\n  <GamePath>Q:\\Old Place\\roms\\Rally &amp; Co [TP]\\Rally\\Rally.exe</GamePath>\r\n"
                         b"  <Other>Q:\\Nowhere\\x.dll</Other>\r\n</GameProfile>")
        changes = wl.fix_profile_paths(prof, self.games)
        self.assertEqual(len(changes), 1)
        raw = prof.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))  # BOM kept
        text = raw.decode("utf-8-sig")
        self.assertIn(f"<GamePath>{self.games}\\Rally &amp; Co [TP]\\Rally\\Rally.exe</GamePath>", text)
        self.assertIn("<Other>Q:\\Nowhere\\x.dll</Other>", text)  # nothing to find: left alone
        self.assertIn("\r\n", text)
        self.assertEqual(wl.fix_profile_paths(prof, self.games), [])  # second run: nothing to do

    def test_scan_folders_point_at_the_games_folder(self):
        st = self.tmp / "ParrotData.xml"
        st.write_text("<ParrotData><RomScanDirectories><string>Q:\\Gone</string></RomScanDirectories><X/></ParrotData>",
                      encoding="utf-8")
        self.assertTrue(wl.fix_scan_dirs(st, self.games))
        self.assertIn(f"<RomScanDirectories><string>{self.games}</string></RomScanDirectories><X/>", st.read_text("utf-8"))
        self.assertEqual(wl.fix_scan_dirs(st, self.games), [])


def make_zip(path: Path, files: dict) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.app = Path(tempfile.mkdtemp())
        self.emu = self.app / "Emulators" / "Emu"
        (self.emu / "Config").mkdir(parents=True)
        (self.emu / "emu.exe").write_bytes(b"old exe")
        (self.emu / "same.txt").write_bytes(b"same")
        (self.emu / "Config" / "emu.ini").write_bytes(b"[ Global ]\r\nVolume = 30\r\n")
        self.state = self.app / "updates.json"
        self.state.write_text(json.dumps({"emu": {"tag": "v1"}}), encoding="utf-8")
        self.src = {"id": "emu", "name": "Emu", "repo": "someone/emu", "asset": r"windows\.zip$",
                    "dir": "Emulators/Emu", "keep": ["Config/emu.ini"], "merge_ini": ["Config/emu.ini"],
                    "skip": ["*.cmd"]}
        self.zip = make_zip(self.app / "release.zip", {
            "emu-v2/emu.exe": b"new exe", "emu-v2/same.txt": b"same", "emu-v2/Run.cmd": b"x",
            "emu-v2/Config/new.xml": b"<games/>",
            "emu-v2/Config/emu.ini": "[ Global ]\nVolume = 100\nFFB = true\n\n; the new game\n[ scud ]\nDrift = 100\n"})
        self.fetched = []

    def releases(self, tag="v2"):
        return lambda url: [
            {"tag_name": "v3-beta", "prerelease": True, "assets": [{"name": "emu-windows.zip", "size": 1,
                                                                   "browser_download_url": "beta"}]},
            {"tag_name": tag, "prerelease": False, "assets": [
                {"name": "emu-linux.tar.gz", "size": 1, "browser_download_url": "linux"},
                {"name": "emu-windows.zip", "size": self.zip.stat().st_size, "browser_download_url": "win"}]}]

    def fetch(self, url, dest, size=0, progress=None):
        self.fetched.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.zip.read_bytes())

    def run_updates(self, tag="v2"):
        return updater.run_updates([self.src], self.app, self.state, get_json=self.releases(tag), fetch=self.fetch)

    def test_new_release_is_laid_over_the_folder(self):
        (r,) = self.run_updates()
        self.assertEqual(r.action, "updated", r.detail)
        self.assertEqual(self.fetched, ["win"])  # not the pre-release, not the Linux build
        self.assertEqual((self.emu / "emu.exe").read_bytes(), b"new exe")
        self.assertEqual((self.emu / "Config" / "new.xml").read_bytes(), b"<games/>")
        self.assertFalse((self.emu / "Run.cmd").exists())
        ini = (self.emu / "Config" / "emu.ini").read_bytes().decode()
        self.assertIn("Volume = 30", ini)  # yours kept
        self.assertNotIn("Volume = 100", ini)
        self.assertIn("FFB = true", ini)  # the new key, in its section
        self.assertLess(ini.index("FFB = true"), ini.index("[ scud ]"))
        self.assertIn("; the new game\r\n[ scud ]\r\nDrift = 100\r\n", ini)
        backup = self.app / "Updates" / "backup" / "emu" / "v1"
        self.assertEqual((backup / "emu.exe").read_bytes(), b"old exe")
        self.assertIn("Volume = 30", (backup / "Config" / "emu.ini").read_text())
        self.assertFalse((backup / "same.txt").exists())
        self.assertEqual(json.loads(self.state.read_text())["emu"]["tag"], "v2")
        self.assertFalse((self.app / "Updates" / "downloads" / "emu-windows.zip").exists())
        (again,) = self.run_updates()
        self.assertEqual(again.action, "current")
        self.assertEqual(self.fetched, ["win"])

    def test_failure_puts_back_what_was_changed(self):
        (self.emu / "same.txt").unlink()
        (self.emu / "same.txt").mkdir()  # a folder where the release has a file: copying it fails
        (r,) = self.run_updates()
        self.assertEqual(r.action, "failed")
        self.assertEqual((self.emu / "emu.exe").read_bytes(), b"old exe")
        self.assertFalse((self.emu / "Config" / "new.xml").exists())
        self.assertEqual(json.loads(self.state.read_text())["emu"]["tag"], "v1")

    def test_an_emulator_that_is_not_there_is_never_downloaded_unasked(self):
        self.src.update(dir="Emulators/NotHere")  # mode "auto"
        (r,) = self.run_updates()
        self.assertEqual((r.action, self.fetched), ("not installed", []))

    def test_only_if_installed(self):
        self.src.update(dir="PC/Port", only_if_installed=True)
        (r,) = self.run_updates()
        self.assertEqual(r.action, "not installed")
        (self.app / "PC" / "Port").mkdir(parents=True)
        (self.app / "PC" / "Port" / "port.exe").write_bytes(b"x")
        self.state.write_text("{}", encoding="utf-8")
        (r,) = self.run_updates()
        self.assertEqual(r.action, "adopted")  # recorded, nothing downloaded
        self.assertEqual(self.fetched, [])
        (r,) = self.run_updates("v3")
        self.assertEqual(r.action, "updated")

    def test_offline_is_quiet(self):
        def offline(url):
            raise OSError("no network")
        (r,) = updater.run_updates([self.src], self.app, self.state, get_json=offline, fetch=self.fetch)
        self.assertEqual(r.action, "failed")
        self.assertIn("reach GitHub", r.detail)

    def test_merge_ini_without_news_changes_nothing(self):
        mine = "; mine\n[ A ]\nX = 1\n\n[ B ]\nY = 2\n"
        self.assertEqual(updater.merge_ini(mine, "[ A ]\nX = 5\n[ B ]\nY = 9\n"), mine)

    def test_shipped_update_sources_are_valid(self):
        cfg = wl.load_config()
        ids = [u["id"] for u in cfg.updates]
        self.assertEqual(len(ids), len(set(ids)))
        for u in cfg.updates:
            src = updater.Source.from_dict(u)
            self.assertRegex(src.repo, r"^[\w.-]+/[\w.-]+$")
            __import__("re").compile(src.asset)

    def test_ask_mode_reports_and_force_installs(self):
        self.src["mode"] = "ask"
        (r,) = self.run_updates()
        self.assertEqual((r.action, r.old_tag, r.new_tag), ("available", "v1", "v2"))
        self.assertEqual(self.fetched, [])
        self.assertEqual((self.emu / "emu.exe").read_bytes(), b"old exe")
        (r,) = updater.run_updates([self.src], self.app, self.state, get_json=self.releases(), fetch=self.fetch,
                                   force=True)
        self.assertEqual(r.action, "updated")
        self.assertEqual((self.emu / "emu.exe").read_bytes(), b"new exe")

    def test_fresh_install_copies_the_roms_in(self):
        rom = self.app / "ROMs" / "model3" / "scud.zip"
        rom.parent.mkdir(parents=True)
        rom.write_bytes(b"rom")
        self.src.update(dir="PC/Port", mode="ask", exe="emu.exe", needs=[{"from": "ROMs/model3/scud.zip", "to": "scud.zip"}])
        src = updater.Source.from_dict(self.src)
        state = {}
        r = updater.apply(src, updater.latest_release(src, self.releases()), self.app, state, fetch=self.fetch)
        self.assertEqual(r.action, "installed", r.detail)
        self.assertEqual((self.app / "PC" / "Port" / "scud.zip").read_bytes(), b"rom")
        self.assertEqual(state["emu"]["tag"], "v2")

    def test_a_copy_found_installed_is_dated_by_its_exe(self):
        import os
        port = self.app / "PC" / "Port"
        port.mkdir(parents=True)
        (port / "emu.exe").write_bytes(b"x")
        built = __import__("datetime").datetime(2026, 11, 7, 22, 0).timestamp()
        os.utime(port / "emu.exe", (built, built))
        self.src.update(dir="PC/Port", mode="ask", exe="emu.exe")
        self.state.write_text("{}", encoding="utf-8")
        rels = [{"tag_name": t, "published_at": d, "assets": [{"name": "emu-windows.zip", "size": 1,
                                                                 "browser_download_url": t}]}
                for t, d in (("0.0.17", "2026-11-30T01:00:00Z"), ("0.0.16", "2026-11-07T21:39:37Z"),
                             ("0.0.15", "2026-11-01T02:00:00Z"))]
        (r,) = updater.run_updates([self.src], self.app, self.state, get_json=lambda url: rels, fetch=self.fetch)
        self.assertEqual((r.action, r.old_tag, r.new_tag), ("available", "0.0.16", "0.0.17"))
        self.assertEqual(json.loads(self.state.read_text())["emu"]["tag"], "0.0.16")

    def test_the_exe_checksum_beats_the_date(self):
        import zlib
        exe = self.app / "port.exe"
        exe.write_bytes(b"build 17")
        now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        rels = [updater.Release(t, "p.zip", t, 10, (now - __import__("datetime").timedelta(hours=h)).isoformat())
                for t, h in (("0.0.17", 1), ("0.0.16", 3))]
        crcs = {"0.0.17": zlib.crc32(b"build 17"), "0.0.16": 1}
        self.assertEqual(updater.guess_installed(rels, exe, lambda r, name: crcs[r.tag]).tag, "0.0.17")
        self.assertEqual(updater.guess_installed(rels, exe, lambda r, name: None).tag, "0.0.16")  # by date

    def test_nicolauncher_compares_commits(self):
        game = self.app / "PC" / "Nico" / "projects" / "sr2"
        (game / "save" / "update").mkdir(parents=True)
        (game / "save" / "update" / "version.txt").write_text("abc1234def\nmore\n", encoding="utf-8")
        src = updater.Source.from_dict(dict(id="sr2", name="SR2", kind="nicolauncher", repo="a/b",
                                            dir="PC/Nico/projects/sr2", version_file="save/update/version.txt",
                                            launcher="PC/Nico/NicoLauncher.exe", mode="ask"))
        same = updater.check(src, self.app, {}, get_json=lambda url: {"sha": "abc1234def" + "0" * 30})
        self.assertEqual(same.action, "current")
        newer = updater.check(src, self.app, {}, get_json=lambda url: {"sha": "fff" + "0" * 37})
        self.assertEqual((newer.action, newer.old_tag, newer.new_tag), ("available", "abc1234", "fff0000"))
        started = []
        r = updater.apply(src, newer.release, self.app, {}, launch=lambda cmd, **kw: started.append(cmd))
        self.assertEqual(r.action, "failed")  # no NicoLauncher.exe
        (self.app / "PC" / "Nico" / "NicoLauncher.exe").write_bytes(b"")
        r = updater.apply(src, newer.release, self.app, {}, launch=lambda cmd, **kw: started.append(cmd))
        self.assertEqual(r.action, "started")
        self.assertTrue(started[0][0].endswith("NicoLauncher.exe"))


    def test_a_build_tool_with_a_json_record(self):
        d = self.app / "PC" / "S3"
        (d / ".super3dx").mkdir(parents=True)
        (d / ".super3dx" / "update.json").write_text(json.dumps({"commit": "8172c69abc"}), encoding="utf-8")
        src = updater.Source.from_dict(dict(id="s3", name="S3", kind="build", repo="a/b", dir="PC/S3",
                                            version_file=".super3dx/update.json", version_key="commit",
                                            launcher="PC/S3/setup.bat", mode="ask"))
        self.assertEqual(updater.check(src, self.app, {}, get_json=lambda u: {"sha": "8172c69abc" + "0" * 30}).action,
                         "current")
        self.assertEqual(updater.check(src, self.app, {}, get_json=lambda u: {"sha": "1" * 40}).action, "available")

    def test_a_web_page_source(self):
        d = self.app / "PC" / "R" / "share" / "doc"
        d.mkdir(parents=True)
        (d / "README.txt").write_text("Release 0.7.1 includes the following changes:", encoding="utf-8")
        (self.app / "PC" / "R" / "bin").mkdir()
        (self.app / "PC" / "R" / "bin" / "r.exe").write_bytes(b"")
        src = updater.Source.from_dict(dict(id="r", name="R", kind="web", repo="x/y", dir="PC/R", exe="bin/r.exe",
                                            page="https://example.invalid/", mode="ask",
                                            page_regex=r"r-(\d+\.\d+(?:\.\d+)?)-windows",
                                            version_file="share/doc/README.txt",
                                            version_regex=r"Release (\d+\.\d+(?:\.\d+)?) includes"))
        page = lambda new: (lambda url: f'<a href="/r-{new}-windows.exe"> <a href="/r-0.6.0-windows.exe">')
        self.assertEqual(updater.check(src, self.app, {}, get_text=page("0.7.1")).action, "current")
        r = updater.check(src, self.app, {}, get_text=page("0.10.0"))
        self.assertEqual((r.action, r.old_tag, r.new_tag), ("available", "0.7.1", "0.10.0"))
        opened = []
        self.assertEqual(updater.apply(src, r.release, self.app, {}, opener=opened.append).action, "started")
        self.assertEqual(opened, ["https://example.invalid/"])


class ModsTests(unittest.TestCase):
    REL = "https://api.github.com/repos/a/game/releases/latest"

    def setUp(self):
        self.app = Path(tempfile.mkdtemp())
        self.game = self.app / "PC" / "Game"
        (self.game / "Mods" / "Maps" / "ENNA").mkdir(parents=True)
        (self.game / "Mods" / "Maps" / "ENNA" / "course.id").write_text("old")
        (self.game / "data").mkdir()
        (self.game / "data" / "version.txt").write_text("0.3.95-community-replays.68\n")
        (self.game / "game.exe").write_bytes(b"")
        self.src = updater.Source.from_dict(dict(
            id="g", name="Game", repo="a/game", dir="PC/Game", mode="ask", exe="game.exe", only_if_installed=True,
            asset=r"-Windows-x64\.zip$", version_file="data/version.txt", self_update="Choose Update in the game",
            mods={"dir": "Mods/Maps", "asset": r"^Track-(.+)\.zip$", "gamebanana": 7}))
        self.sums = "aaa  Track-ENNA.zip\nbbb  Track-HAKONE.zip\n"

    def get_json(self, url):
        if url == self.REL:
            return {"assets": [{"name": n, "browser_download_url": "rel/" + n, "size": 10}
                               for n in ("Track-ENNA.zip", "Track-HAKONE.zip", "SHA256SUMS.txt")]}
        if "/Mod/Index" in url:
            return {"_aRecords": [{"_idRow": 1, "_sModelName": "Mod", "_sName": "Enna (GB)"},
                                  {"_idRow": 2, "_sModelName": "Mod", "_sName": "Akina Snow"}]}
        if "/Mod/1/" in url:
            return {"_aFiles": [{"_idRow": 11, "_sFile": "enna.zip", "_nFilesize": 5, "_sDownloadUrl": "gb/11"}]}
        if "/Mod/2/" in url:
            return {"_aFiles": [{"_idRow": 21, "_sFile": "akina.zip", "_nFilesize": 5, "_sDownloadUrl": "gb/21",
                                 "_sMd5Checksum": "m1"}]}
        if "/releases" in url:
            return [{"tag_name": "v0.3.95-community-replays.69", "assets": [
                {"name": "G-0.3.95.69-Windows-x64.zip", "browser_download_url": "x", "size": 1}]}]
        raise AssertionError(url)

    def listing(self, url, size):
        self.listed.append(url)
        return {"gb/11": ["Mods/Maps/ENNA/course.id"], "gb/21": ["Mods/Maps/AKINA_SNOW/course.id",
                                                                 "Mods/Maps/AKINA_SNOW/road.bin"]}[url]

    def check(self, state):
        self.listed = []
        return mods.check(self.src, self.app, state, self.get_json, lambda url: self.sums, self.listing)

    def test_finds_new_mods_and_adopts_what_is_there(self):
        state = {}
        st = self.check(state)
        self.assertEqual(st.installed, ["ENNA"])
        self.assertEqual([(m.folder, m.origin) for m in st.new], [("AKINA_SNOW", "gamebanana"), ("HAKONE", "release")])
        self.assertEqual(state["mods:g"]["installed"]["ENNA"]["ver"], "aaa")  # the release's, not GameBanana's
        self.assertEqual(self.check(state).updates, [])
        self.assertEqual(self.listed, [])  # GameBanana zips are listed once
        self.sums = "ccc  Track-ENNA.zip\n"
        self.assertEqual([m.folder for m in self.check(state).updates], ["ENNA"])
        real = self.get_json
        self.get_json = lambda url: (_ for _ in ()).throw(OSError("403")) if url == self.REL else real(url)
        st = self.check(state)  # GitHub refuses: GameBanana's ENNA is not taken for an update of the release's
        self.assertEqual((st.updates, bool(st.failed)), ([], True))

    def test_installs_from_either_layout(self):
        state = {}
        st = self.check(state)

        def fetch(url, dest, size, progress):
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(dest, "w") as z:
                if url == "gb/21":
                    z.writestr("Mods/Maps/AKINA_SNOW/course.id", "12")
                else:
                    z.writestr("HAKONE/course.id", "13")

        for m in st.new:
            mods.install(m, self.src, self.app, state, fetch=fetch)
        maps = self.game / "Mods" / "Maps"
        self.assertEqual(sorted(p.name for p in maps.iterdir()), ["AKINA_SNOW", "ENNA", "HAKONE"])
        self.assertEqual((maps / "AKINA_SNOW" / "course.id").read_text(), "12")
        self.assertEqual(self.check(state).new, [])
        self.sums = "ccc  Track-ENNA.zip\nbbb  Track-HAKONE.zip\n"
        enna = self.check(state).updates[0]
        mods.install(enna, self.src, self.app, state,
                     fetch=lambda url, dest, size, progress: zipfile.ZipFile(dest, "w").writestr("ENNA/course.id", "new"))
        self.assertEqual((maps / "ENNA" / "course.id").read_text(), "new")
        self.assertEqual(self.check(state).updates, [])

    def test_game_version_from_its_file_and_updated_in_the_game(self):
        r = updater.check(self.src, self.app, {}, get_json=self.get_json)
        self.assertEqual((r.action, r.old_tag), ("available", "0.3.95-community-replays.68"))
        started = []
        r = updater.apply(self.src, r.release, self.app, {}, launch=lambda cmd, cwd: started.append(cmd))
        self.assertEqual((r.action, r.detail), ("started", "Choose Update in the game"))
        self.assertEqual(started, [[str(self.game / "game.exe")]])
        (self.game / "data" / "version.txt").write_text("0.3.95-community-replays.69")
        self.assertEqual(updater.check(self.src, self.app, {}, get_json=self.get_json).action, "current")


class MultiplayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wl.pygame.init()
        cls.app = wl.App(headless=True)

    def tearDown(self):
        self.app.builds = {}


    def test_teknoparrot_online_from_its_profile(self):
        root = Path(tempfile.mkdtemp())
        (root / "TP" / "GameProfiles").mkdir(parents=True)
        (root / "TP" / "GameProfiles" / "A.xml").write_text("<GameProfile><HasTpoSupport>true</HasTpoSupport>")
        (root / "TP" / "GameProfiles" / "B.xml").write_text("<GameProfile><HasTpoSupport>false</HasTpoSupport>")
        emus = {"teknoparrot": {"exe": "TP/TeknoParrotUi.exe"}}
        with mock.patch.object(wl, "APP_DIR", root):
            a = wl.Game(id="a", title="A", system="teknoparrot", emulator="teknoparrot", rom="A.xml")
            b = wl.Game(id="b", title="B", system="teknoparrot", emulator="teknoparrot", rom="B.xml")
            self.assertEqual(wl.multiplayer_of(a, emus), {"online": "TeknoParrot Online"})
            self.assertEqual(wl.multiplayer_of(b, emus), {})
            mine = replace(b, multiplayer={"local": "LAN"})
            self.assertEqual(wl.multiplayer_of(mine, emus), {"local": "LAN"})  # what launcher.json says comes first


class PortRomTests(unittest.TestCase):
    """A port's own ROM files, as its project lists them."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "Port" / "roms").mkdir(parents=True)
        (self.root / "Port" / "game.exe").write_bytes(b"")
        self.patch = mock.patch.object(wl, "APP_DIR", self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def game(self, roms):
        return wl.Game(id="g", title="G", system="pc", exe="Port/game.exe", url="https://example.org", roms=roms)

    def test_names_what_is_missing_and_where_it_goes(self):
        (self.root / "Port" / "roms" / "raverace.zip").write_bytes(b"")
        plan = wl.plan_launch(self.game([{"file": "roms/raverace.zip", "what": "Rave Racer"},
                                         {"file": "roms/namcoc74.zip", "what": "the C74 program"},
                                         {"file": "roms/extra.zip", "what": "adds a track", "optional": True}]),
                              {})
        self.assertFalse(plan.ready)
        self.assertEqual(plan.missing, [("namcoc74.zip", "the C74 program")])
        self.assertEqual(plan.problem, "Missing namcoc74.zip: put it in Port/roms")
        self.assertEqual(plan.optional, [("extra.zip", "adds a track")])

    def test_either_file_will_do_and_optional_ones_do_not_stop_it(self):
        (self.root / "Port" / "roms" / "b.chd").write_bytes(b"")
        plan = wl.plan_launch(self.game([{"file": "roms/a.chd|roms/b.chd", "what": "the disc"},
                                         {"file": "roms/extra.zip", "what": "adds a track", "optional": True},
                                         {"what": "asked for by its own setup", "check": False}]), {})
        self.assertTrue(plan.ready)
        self.assertEqual(plan.optional, [("extra.zip", "adds a track")])
        both = wl.plan_launch(self.game([{"file": "roms/x.chd|roms/y.chd", "what": "the disc"}]), {})
        self.assertEqual(both.missing, [("x.chd or y.chd", "the disc")])

    def test_a_port_not_installed_says_what_it_will_need(self):
        g = replace(self.game([{"what": "your srally2.zip", "check": False}]), exe="Port/missing.exe")
        self.assertEqual(wl.plan_launch(g, {}).needs, ["your srally2.zip"])


class FakeProc:
    def __init__(self):
        self.pid, self.code = 4242, None

    def poll(self):
        return self.code


class CaptureStopTests(unittest.TestCase):
    """Capture title screens with a pretend game: it can always be stopped, and nothing waits on the game."""

    @classmethod
    def setUpClass(cls):
        wl.pygame.init()

    def setUp(self):
        self.app = wl.App(headless=True)
        self.app.headless = False  # as on the real screen, but no window is touched
        self.app.set_window_visible = lambda v: None
        self.games = self.app.config.games[:2]
        for g in self.games:  # as if installed
            self.app.plans[g.id] = mock.Mock(ready=True, link=None)
        self.esc, self.killed, self.procs, self.shot = False, [], [], None
        self.grab_waits = None
        test = self

        def popen(cmd, cwd=None, env=None):
            p = FakeProc()
            test.procs.append(p)
            return p

        def grab(pid):
            if test.grab_waits:
                test.grab_waits.wait(5)
            return test.shot

        def kill(pid):
            test.killed.append(pid)
            for p in test.procs:
                p.code = 1

        patches = [mock.patch.object(wl.artwork, "key_down", lambda vk: test.esc),
                   mock.patch.object(wl.artwork, "kill_tree_async", kill),
                   mock.patch.object(wl.artwork, "capture_process", grab),
                   mock.patch.object(wl.subprocess, "Popen", popen),
                   mock.patch.object(wl, "prepare_launch", lambda plan: None),
                   mock.patch.object(wl.App, "start_command", lambda s, g, eg, plan: (["game.exe"], {})),
                   mock.patch.object(wl.os, "name", "nt")]
        for pt in patches:
            pt.start()
            self.addCleanup(pt.stop)
        self.app.config.settings["capture_seconds"] = 5
        self.app.start_capture(self.games)
        self.assertEqual(self.app.state, "capture")

    def run_for(self, seconds, actions=()):
        for _ in range(int(seconds * 10)):
            if self.app.state != "capture":
                return
            self.app.update_capture(0.1, list(actions))

    def test_esc_stops_while_a_game_is_in_front(self):
        self.run_for(4)  # the gap, then the first game starts
        self.assertEqual(len(self.procs), 1)
        self.esc = True
        self.run_for(1)
        self.assertEqual(self.killed, [4242])
        self.assertEqual(self.app.state, "browse")
        self.assertEqual(len(self.procs), 1)  # the second game never started

    def test_esc_held_from_before_does_not_stop_it(self):
        self.esc = True
        self.app.capture["esc"] = True
        self.run_for(4)
        self.assertEqual(self.app.state, "capture")

    def test_the_menu_button_stops_it_between_games(self):
        self.run_for(1, ["back"])
        self.assertEqual((self.app.state, self.procs), ("browse", []))

    def test_a_window_that_does_not_answer_is_closed_and_the_run_goes_on(self):
        import threading as th
        self.grab_waits = th.Event()  # the grab hangs
        self.run_for(3 + 5 + 1)
        self.assertEqual(self.app.capture["phase"], "grab")
        self.run_for(wl.App.CAPTURE_GRAB_LIMIT + 1)
        self.assertEqual(self.killed, [4242])  # closed, and the launcher kept going meanwhile
        self.run_for(4)
        self.assertEqual(len(self.procs), 2)  # on to the next game
        self.grab_waits.set()

    def test_a_picture_is_saved(self):
        self.shot = (64, 64, bytes([200]) * (64 * 64 * 4))
        saved = []
        self.app.save_capture = lambda g, shot: saved.append(g.id)
        self.run_for(30)
        self.assertEqual(saved, [g.id for g in self.games])
        self.assertEqual(self.app.state, "browse")

class FakeSDL:
    """Stands in for SDL2's haptic calls; records what the launcher asked of the wheel."""
    def __init__(self, names=(b"Wheel",), caps=1 << 7):
        self.names, self.caps, self.calls, self.coeff = list(names), caps, [], None

    def SDL_InitSubSystem(self, f): return 0
    def SDL_NumHaptics(self): return len(self.names)
    def SDL_HapticName(self, i): return self.names[i]
    def SDL_HapticOpen(self, i): self.calls.append(("open", i)); return 1000 + i
    def SDL_HapticQuery(self, h): return self.caps
    def SDL_HapticNewEffect(self, h, e): return 0
    def SDL_HapticUpdateEffect(self, h, eid, e):
        self.coeff = e._obj.condition.right_coeff[0]; self.calls.append(("update", self.coeff))
    def SDL_HapticRunEffect(self, h, eid, n): self.calls.append(("run",))
    def SDL_HapticStopAll(self, h): self.calls.append(("stop",))
    def SDL_HapticClose(self, h): self.calls.append(("close",))


class SpringTests(unittest.TestCase):
    def test_holds_and_lets_go(self):
        sdl = FakeSDL()
        sp = spring_mod.Spring(sdl=sdl)
        sp.set(0.5)
        sp.set(0.5)  # nothing new to tell the wheel
        sp.set(1.0)
        sp.set(0)
        self.assertEqual(sdl.calls, [("open", 0), ("update", 16384), ("run",), ("update", 32767), ("stop",), ("close",)])

    def test_picks_the_named_wheel_and_gives_up_quietly(self):
        sdl = FakeSDL(names=(b"Xbox pad", b"Logitech G29"))
        spring_mod.Spring("g29", sdl=sdl).set(0.4)
        self.assertEqual(sdl.calls[0], ("open", 1))
        sdl = FakeSDL(caps=0)  # a pad that only rumbles
        sp = spring_mod.Spring(sdl=sdl)
        sp.set(0.4)
        sp.set(0.6)
        self.assertTrue(sp.failed)
        self.assertEqual([c[0] for c in sdl.calls], ["open", "close"])  # tried once, not every frame

    def test_the_effect_is_laid_out_like_sdls(self):
        import ctypes
        self.assertEqual(ctypes.sizeof(spring_mod._Condition), 68)
        self.assertEqual(spring_mod._Condition.length.offset, 20)
        self.assertEqual(spring_mod._Condition.right_coeff.offset, 42)

    def test_mame_spring_args(self):
        self.assertEqual(wl.mame_spring_args(48), ["-ffb_gain", "80", "-ffb_spring", "0"])  # as before
        self.assertEqual(wl.mame_spring_args(30), ["-ffb_gain", "50", "-ffb_spring", "0"])
        self.assertEqual(wl.mame_spring_args(0), ["-ffb_gain", "0", "-ffb_spring", "0"])
        self.assertEqual(wl.mame_spring_args(80), ["-ffb_gain", "100", "-ffb_spring", "80"])


class ArtworkTests(unittest.TestCase):
    def setUp(self):
        self.art = Path(tempfile.mkdtemp())

    def test_your_own_picture_then_captured_then_libretro(self):
        self.assertIsNone(artwork.find_art(self.art, "scud"))
        (self.art / "libretro").mkdir()
        (self.art / "libretro" / "scud.png").write_bytes(b"x")
        self.assertEqual(artwork.find_art(self.art, "scud").parent.name, "libretro")
        (self.art / "captured").mkdir()
        (self.art / "captured" / "scud.png").write_bytes(b"x")
        self.assertEqual(artwork.find_art(self.art, "scud").parent.name, "captured")
        (self.art / "scud.jpg").write_bytes(b"x")
        self.assertEqual(artwork.find_art(self.art, "scud"), self.art / "scud.jpg")
        # the Menu's Pictures choice
        self.assertIsNone(artwork.find_art(self.art, "scud", "titles"))
        self.assertEqual(artwork.find_art(self.art, "scud", "downloaded").parent.name, "libretro")
        self.assertEqual(artwork.find_art(self.art, "scud", "captured").parent.name, "captured")
        self.assertIsNone(artwork.find_art(self.art, "daytona", "captured"))  # none of that kind: its title card

    def test_libretro_tries_titles_then_snaps_then_flyers(self):
        asked = []

        def fetch(url):
            asked.append(url)
            return artwork.PNG + b"snap" if "Named_Snaps" in url else None

        out = artwork.download_libretro(self.art, "cruisn", ["MAME/Cruis'n USA (rev L4.1)"], fetch)
        self.assertEqual(out.read_bytes(), artwork.PNG + b"snap")
        self.assertEqual(asked[0], "https://raw.githubusercontent.com/libretro-thumbnails/MAME/master/Named_Titles/"
                                   "Cruis%27n%20USA%20%28rev%20L4.1%29.png")
        self.assertEqual(len(asked), 2)
        self.assertIsNone(artwork.download_libretro(self.art, "x", ["MAME/Nothing"], lambda url: None))

    def test_black_screens_are_not_kept(self):
        self.assertTrue(artwork.mostly_black(bytes(4 * 640 * 480)))
        self.assertFalse(artwork.mostly_black(bytes([200, 120, 40, 255]) * (640 * 480)))


if __name__ == "__main__":
    sys.exit(unittest.main())
