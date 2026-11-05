from __future__ import annotations

import getpass
import json
import os
import plistlib
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any, List, Optional

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import sweep  # noqa: E402


def _make_app(bundle_path: Path, bundle_id: str, name: str, display_name: Optional[str] = None) -> None:
    plist_path = bundle_path / "Contents" / "Info.plist"
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "CFBundleIdentifier": bundle_id,
        "CFBundleName": name,
    }
    if display_name:
        data["CFBundleDisplayName"] = display_name
    with plist_path.open("wb") as fh:
        plistlib.dump(data, fh)


def _write_bytes(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


class TestVdfAndSteam(unittest.TestCase):
    def test_parse_vdf_nested_comments_and_escapes(self) -> None:
        raw = r'''
        // Valve KeyValues comment
        "libraryfolders"
        {
            "0"
            {
                "path"      "/Volumes/Games/SteamLibrary"
                "label"     "Main \"Fast\" Drive"
                "apps"
                {
                    "440"   "123456"
                    "730"   "987654"
                }
            }
        }
        '''
        parsed = sweep.parse_vdf(raw)
        lib0 = parsed["libraryfolders"]["0"]
        self.assertEqual(lib0["path"], "/Volumes/Games/SteamLibrary")
        self.assertEqual(lib0["label"], 'Main "Fast" Drive')
        self.assertIn("440", lib0["apps"])
        self.assertIn("730", lib0["apps"])

    def test_steam_multi_library_fallback_unmounted_and_orphans(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            steam_root = home / "Library" / "Application Support" / "Steam"
            mounted_lib = root / "mounted_lib"
            unmounted_lib = root / "does_not_exist_drive"

            # Put libraryfolders.vdf in config/ fallback (not steamapps/)
            vdf_path = steam_root / "config" / "libraryfolders.vdf"
            vdf_path.parent.mkdir(parents=True, exist_ok=True)
            vdf_path.write_text(
                f'''
                "libraryfolders"
                {{
                    "0"
                    {{
                        "path" "{mounted_lib}"
                        "apps"
                        {{
                            "100" "1000"
                        }}
                    }}
                    "1"
                    {{
                        "path" "{unmounted_lib}"
                        "apps"
                        {{
                            "200" "2000"
                        }}
                    }}
                }}
                ''',
                encoding="utf-8",
            )

            # Mounted library manifest for app 100
            sa = mounted_lib / "steamapps"
            sa.mkdir(parents=True, exist_ok=True)
            (sa / "appmanifest_100.acf").write_text(
                '''
                "AppState"
                {
                    "appid" "100"
                    "name" "Active Game"
                    "installdir" "ActiveGame"
                    "SizeOnDisk" "1024"
                    "StateFlags" "4"
                }
                ''',
                encoding="utf-8",
            )

            # Active dir, orphaned game dir, shared runtime dir
            _write_bytes(sa / "common" / "ActiveGame" / "game.bin", 4096)
            _write_bytes(sa / "common" / "DeletedGame" / "old.bin", 8192)
            _write_bytes(sa / "common" / "Steamworks Shared" / "redist.bin", 4096)

            # Workshop, shadercache, downloading orphans
            _write_bytes(sa / "workshop" / "content" / "100" / "mod.pak", 1024)
            _write_bytes(sa / "workshop" / "content" / "999" / "orphan.pak", 4096)
            _write_bytes(sa / "shadercache" / "999" / "shader.bin", 4096)
            _write_bytes(sa / "downloading" / "888" / "partial.bin", 4096)

            # Userdata: 100 (installed), 200 (on unmounted drive -> must NOT be orphaned),
            # 999 (orphaned -> MUST be verify, never safe), config (ignored non-numeric)
            ud = steam_root / "userdata" / "55512"
            _write_bytes(ud / "100" / "save.dat", 1024)
            _write_bytes(ud / "200" / "save.dat", 1024)
            _write_bytes(ud / "999" / "local_save.dat", 4096)
            _write_bytes(ud / "config" / "localconfig.vdf", 1024)

            cfg = sweep.SweepConfig(
                home=home,
                categories=["steam"],
                min_mb=0,
                use_mdfind=False,
            )
            findings, _skipped, notes = sweep.scan_steam(cfg)

            # Unmounted library noted, not treated as orphan
            self.assertTrue(any("unmounted" in n.lower() for n in notes))

            by_name = {f.name: f for f in findings}
            self.assertNotIn("common/ActiveGame", by_name)
            self.assertEqual(by_name["common/DeletedGame"].safety, sweep.SAFETY_SAFE)
            self.assertEqual(by_name["common/Steamworks Shared"].safety, sweep.SAFETY_VERIFY)
            self.assertEqual(by_name["workshop/999"].safety, sweep.SAFETY_SAFE)
            self.assertEqual(by_name["shadercache/999"].safety, sweep.SAFETY_SAFE)
            self.assertEqual(by_name["downloading/888"].safety, sweep.SAFETY_SAFE)

            # Userdata 999 must be verify and redact steam_id by default
            self.assertIn("userdata/999", by_name)
            self.assertEqual(by_name["userdata/999"].safety, sweep.SAFETY_VERIFY)
            self.assertIn("userdata/<steam_id>/999", by_name["userdata/999"].path)
            self.assertNotIn("55512", by_name["userdata/999"].path)

            # App 200 on unmounted drive must NOT be flagged as orphaned userdata
            self.assertNotIn("userdata/200", by_name)
            self.assertNotIn("userdata/100", by_name)


class TestAppRegistryAndOrphans(unittest.TestCase):
    def test_registry_matching_containers_and_logic_garageband_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            apps_dir = root / "Applications"
            sys_app_support = root / "SystemLibrary" / "Application Support"
            users_shared = root / "Shared"

            # Installed apps: Vendor Foo, Logic Pro, and a nested app
            _make_app(apps_dir / "FooApp.app", "com.vendor.foo", "FooApp")
            _make_app(apps_dir / "Logic Pro.app", "com.apple.logic10", "Logic Pro")
            _make_app(apps_dir / "Utilities" / "HelperTool.app", "org.example.helper", "HelperTool")

            lib = home / "Library"
            # Active container (must NOT be deep-walked!)
            active_container = lib / "Containers" / "com.vendor.foo" / "Data" / "secret.bin"
            _write_bytes(active_container, 4096)

            # App extension container (matches installed com.vendor.foo.*) -> installed, not orphan
            _write_bytes(lib / "Containers" / "com.vendor.foo.ShareExtension" / "Data" / "a.bin", 4096)

            # Group Container with Team ID + vendor prefix -> verify (never safe)
            _write_bytes(lib / "Group Containers" / "ABCD123456.com.vendor.other" / "x.bin", 4096)

            # Group Container with exact installed bundle ID -> installed, skipped
            _write_bytes(lib / "Group Containers" / "group.com.vendor.foo" / "x.bin", 4096)

            # Unmatched reverse-DNS container -> safe (with containermanagerd note)
            _write_bytes(lib / "Containers" / "com.deleted.oldapp" / "Data" / "cache.bin", 8192)

            # ByHost preference for installed app vs orphaned app
            _write_bytes(lib / "Preferences" / "ByHost" / "com.vendor.foo.12345678-1234-1234-1234-1234567890AB.plist", 512)
            _write_bytes(lib / "Preferences" / "ByHost" / "com.deleted.oldapp.12345678-1234-1234-1234-1234567890AB.plist", 512)

            # Human-named directory in Application Support -> verify (never blindly safe)
            _write_bytes(lib / "Application Support" / "SomeCliTool" / "db.bin", 4096)

            # GarageBand shared Instrument Library vs exclusive Learn to Play / ChordTrainer
            _write_bytes(sys_app_support / "GarageBand" / "Instrument Library" / "patch.exs", 8192)
            _write_bytes(sys_app_support / "GarageBand" / "Learn to Play" / "lesson1.band", 4096)
            _write_bytes(sys_app_support / "GarageBand" / "ChordTrainer" / "chords.dat", 4096)

            # Track which paths walk_disk_usage is called on
            walked_paths: List[Path] = []
            real_walk = sweep.walk_disk_usage

            def spy_walk(path: Path, **kwargs: Any) -> sweep.WalkResult:
                walked_paths.append(path)
                return real_walk(path, **kwargs)

            cfg = sweep.SweepConfig(
                home=home,
                app_roots=[apps_dir],
                system_library_app_support=sys_app_support,
                users_shared=users_shared,
                categories=["apps"],
                min_mb=0,
                use_mdfind=False,
            )
            registry = sweep.discover_installed_apps(cfg)
            self.assertIn("com.vendor.foo", registry.bundle_ids)
            self.assertIn("org.example.helper", registry.bundle_ids)
            self.assertIn("com.apple.logic10", registry.bundle_ids)

            orig = sweep.walk_disk_usage
            try:
                sweep.walk_disk_usage = spy_walk  # type: ignore[assignment]
                findings, _skipped, _notes = sweep.scan_apps(cfg, registry)
            finally:
                sweep.walk_disk_usage = orig  # type: ignore[assignment]

            # Active container and extension container were NEVER deep-walked
            for wp in walked_paths:
                self.assertNotIn("com.vendor.foo", str(wp))

            by_name = {f.name: f for f in findings}
            self.assertEqual(by_name["Containers/com.deleted.oldapp"].safety, sweep.SAFETY_SAFE)
            self.assertIn("Data/", by_name["Containers/com.deleted.oldapp"].reason)
            self.assertEqual(by_name["Group Containers/ABCD123456.com.vendor.other"].safety, sweep.SAFETY_VERIFY)
            self.assertNotIn("Group Containers/group.com.vendor.foo", by_name)
            self.assertNotIn("Preferences/ByHost/com.vendor.foo.12345678-1234-1234-1234-1234567890AB.plist", by_name)
            self.assertEqual(
                by_name["Preferences/ByHost/com.deleted.oldapp.12345678-1234-1234-1234-1234567890AB.plist"].safety,
                sweep.SAFETY_SAFE,
            )
            self.assertEqual(by_name["Application Support/SomeCliTool"].safety, sweep.SAFETY_VERIFY)

            # Logic Pro + GarageBand guard
            self.assertEqual(by_name["GarageBand/Instrument Library"].safety, sweep.SAFETY_PROTECTED)
            self.assertEqual(by_name["GarageBand/Learn to Play"].safety, sweep.SAFETY_SAFE)
            self.assertEqual(by_name["GarageBand/ChordTrainer"].safety, sweep.SAFETY_SAFE)

    def test_installers_opt_in_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            _write_bytes(home / "Downloads" / "SampleInstaller.dmg", 4096)

            # Default categories exclude installers
            cfg_default = sweep.SweepConfig(home=home, min_mb=0, use_mdfind=False)
            self.assertNotIn("installers", cfg_default.categories)

            # Explicit opt-in includes installers as verify
            cfg_opt_in = sweep.SweepConfig(home=home, categories=["installers"], min_mb=0, use_mdfind=False)
            findings, _skipped, _notes = sweep.scan_installers(cfg_opt_in)
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0].safety, sweep.SAFETY_VERIFY)
            self.assertEqual(findings[0].name, "SampleInstaller.dmg")


class TestXcodeSimctlAndReadOnlyInvariant(unittest.TestCase):
    def test_simctl_fallback_readonly_verbs_and_no_volumes_walk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            apps_dir = root / "Applications"

            # Create two fake Xcode bundles (Xcode_16.app and Xcode-beta.app)
            simctl_old = apps_dir / "Xcode_16.app" / "Contents" / "Developer" / "usr" / "bin" / "simctl"
            simctl_new = apps_dir / "Xcode-beta.app" / "Contents" / "Developer" / "usr" / "bin" / "simctl"
            _write_bytes(simctl_old, 10)
            _write_bytes(simctl_new, 10)
            os.utime(apps_dir / "Xcode_16.app", (1000, 1000))
            os.utime(apps_dir / "Xcode-beta.app", (2000, 2000))

            # Fake CoreSimulator Volumes/Images (must NEVER be walked) + Caches (walked)
            _write_bytes(root / "CoreSimulator" / "Volumes" / "iOS_18" / "big.img", 8192)
            _write_bytes(root / "CoreSimulator" / "Images" / "img.dmg", 8192)
            sys_caches = root / "CoreSimulator" / "Caches"
            _write_bytes(sys_caches / "dyld" / "cache.bin", 4096)

            recorded_cmds: List[List[str]] = []

            def fake_runner(cmd: List[str], **kwargs: Any) -> subprocess.CompletedProcess:
                recorded_cmds.append(list(cmd))
                self.assertEqual(kwargs.get("stdin"), subprocess.DEVNULL)
                self.assertIsNotNone(kwargs.get("timeout"))
                self.assertIs(kwargs.get("check"), False)

                if cmd[:2] == ["xcode-select", "-p"]:
                    # Simulate CommandLineTools (no simctl inside)
                    return subprocess.CompletedProcess(cmd, 0, stdout="/Library/Developer/CommandLineTools\n", stderr="")

                if "simctl" in cmd[0]:
                    # Enforce read-only invariant: only `list` verbs allowed
                    joined = " ".join(cmd[1:])
                    for forbidden in ("delete", "erase", "boot", "shutdown", "create", "install", "uninstall"):
                        self.assertNotIn(forbidden, joined)
                    self.assertIn("list", cmd[1:])

                    if cmd[1:4] == ["runtime", "list", "-j"]:
                        payload = {
                            "UUID-BUNDLED": {
                                "identifier": "UUID-BUNDLED",
                                "version": "18.0",
                                "build": "22A1",
                                "kind": "Bundled with Xcode",
                                "deletable": False,
                                "sizeBytes": 5_000_000_000,
                                "state": "Ready",
                                "runtimeIdentifier": "com.apple.CoreSimulator.SimRuntime.iOS-18-0",
                            },
                            "UUID-OLD": {
                                "identifier": "UUID-OLD",
                                "version": "17.2",
                                "build": "21C1",
                                "kind": "Patchable Cryptex Disk Image",
                                "deletable": True,
                                "sizeBytes": 7_000_000_000,
                                "state": "Ready",
                                "runtimeIdentifier": "com.apple.CoreSimulator.SimRuntime.iOS-17-2",
                            },
                        }
                        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")

                    if cmd[1:5] == ["list", "devices", "unavailable", "-j"]:
                        payload = {
                            "devices": {
                                "com.apple.CoreSimulator.SimRuntime.iOS-16-4": [
                                    {"udid": "DEV-1", "name": "iPhone 14", "state": "Shutdown", "isAvailable": False}
                                ]
                            }
                        }
                        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")

                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="unexpected")

            walked_paths: List[Path] = []
            real_walk = sweep.walk_disk_usage

            def spy_walk(path: Path, **kwargs: Any) -> sweep.WalkResult:
                walked_paths.append(path)
                return real_walk(path, **kwargs)

            cfg = sweep.SweepConfig(
                home=home,
                xcode_glob_root=apps_dir,
                system_coresimulator_caches=sys_caches,
                categories=["xcode"],
                min_mb=0,
                use_mdfind=False,
                runner=fake_runner,
            )

            orig = sweep.walk_disk_usage
            try:
                sweep.walk_disk_usage = spy_walk  # type: ignore[assignment]
                findings, _skipped, _notes = sweep.scan_xcode(cfg)
            finally:
                sweep.walk_disk_usage = orig  # type: ignore[assignment]

            # Must have resolved newest Xcode-beta.app fallback
            simctl_cmds = [c for c in recorded_cmds if "simctl" in c[0]]
            self.assertEqual(len(simctl_cmds), 2)
            self.assertTrue(simctl_cmds[0][0].startswith(str(apps_dir / "Xcode-beta.app")))

            # Volumes and Images must NEVER be walked
            for wp in walked_paths:
                self.assertNotIn("Volumes", wp.parts)
                self.assertNotIn("Images", wp.parts)

            by_name = {f.name: f for f in findings}
            self.assertEqual(by_name["Runtime iOS 18.0 (22A1)"].safety, sweep.SAFETY_PROTECTED)
            self.assertEqual(by_name["Runtime iOS 18.0 (22A1)"].size_bytes, 5_000_000_000)
            self.assertEqual(by_name["Runtime iOS 17.2 (21C1)"].safety, sweep.SAFETY_VERIFY)
            self.assertEqual(by_name["Unavailable Simulator Devices (1)"].safety, sweep.SAFETY_SAFE)
            self.assertIn("simctl delete unavailable", by_name["Unavailable Simulator Devices (1)"].reason)


class TestDiskWalkerPrivacyAndScratch(unittest.TestCase):
    def test_walker_hardlink_symlink_budget_and_permission_resilience(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "scan"
            target.mkdir()
            f1 = target / "file1.bin"
            _write_bytes(f1, 8192)

            # Hardlink should not double-count size
            f2 = target / "file1_hardlink.bin"
            os.link(f1, f2)

            # Symlink to outside directory should not be traversed
            outside = root / "outside"
            _write_bytes(outside / "huge.bin", 65536)
            os.symlink(outside, target / "link_out")

            res = sweep.walk_disk_usage(target)
            single = sweep.walk_disk_usage(f1)
            self.assertEqual(res.size_bytes, single.size_bytes)
            self.assertFalse(res.partial)

            # Entry budget triggers partial=True
            for i in range(10):
                _write_bytes(target / f"extra_{i}.bin", 128)
            res_budget = sweep.walk_disk_usage(target, max_entries=3)
            self.assertTrue(res_budget.partial)

            # PermissionError increments tcc_skipped without crashing
            locked = target / "locked_dir"
            locked.mkdir()
            _write_bytes(locked / "hidden.bin", 1024)
            os.chmod(locked, 0o000)
            try:
                res_perm = sweep.walk_disk_usage(target)
                self.assertGreaterEqual(res_perm.tcc_skipped, 1)
            finally:
                os.chmod(locked, 0o755)

    def test_component_safe_redaction_never_mangles_common_words(self) -> None:
        # Synthetic username "app" must NOT mangle "Application Support" or "steamapps"
        synthetic_home = Path("/Users") / "app"
        sample = str(synthetic_home / "Library" / "Application Support" / "Steam" / "userdata" / "123456" / "440")
        redacted = sweep.redact_path(sample, home=synthetic_home, username="app", redact_home=True)
        self.assertEqual(redacted, "~/Library/Application Support/Steam/userdata/<steam_id>/440")

        # Non-home path containing "app" as substring must stay intact
        other = "/Library/Application Support/steamapps/common"
        self.assertEqual(
            sweep.redact_path(other, home=synthetic_home, username="app", redact_home=True),
            other,
        )

        # Brain UUID redaction when redact_home=True
        brain_path = str(synthetic_home / ".gemini" / "antigravity" / "brain" / "12345678-aaaa-bbbb-cccc-1234567890ab" / "scratch")
        self.assertEqual(
            sweep.redact_path(brain_path, home=synthetic_home, username="app", redact_home=True),
            "~/.gemini/antigravity/brain/<id>/scratch",
        )

    def test_agent_scratch_zero_filenames_and_24h_active_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            now = 1_700_000_000.0

            active_dir = home / ".gemini" / "antigravity" / "brain" / "aaaaaaaa-1111-2222-3333-444444444444" / "scratch"
            old_dir = home / ".gemini" / "antigravity" / "brain" / "bbbbbbbb-1111-2222-3333-444444444444" / "scratch"

            secret_active = active_dir / "TOP_SECRET_PRIVATE_FILENAME_ACTIVE.txt"
            secret_old = old_dir / "TOP_SECRET_PRIVATE_FILENAME_OLD.txt"
            _write_bytes(secret_active, 4096)
            _write_bytes(secret_old, 4096)

            # Active modified 1 hour ago; old modified 48 hours ago
            os.utime(secret_active, (now - 3600, now - 3600))
            os.utime(active_dir, (now - 3600, now - 3600))
            os.utime(secret_old, (now - 48 * 3600, now - 48 * 3600))
            os.utime(old_dir, (now - 48 * 3600, now - 48 * 3600))

            cfg = sweep.SweepConfig(
                home=home,
                categories=["scratch"],
                min_mb=0,
                redact_home=True,
                use_mdfind=False,
                now=now,
            )
            report = sweep.run_sweep(cfg)
            md = sweep.render_markdown(report)
            js = sweep.render_json(report)

            # Zero inner filenames leaked in Markdown or JSON
            for forbidden in ("TOP_SECRET_PRIVATE_FILENAME_ACTIVE", "TOP_SECRET_PRIVATE_FILENAME_OLD"):
                self.assertNotIn(forbidden, md)
                self.assertNotIn(forbidden, js)

            # Active (< 24h) is protected; old (>= 24h) is verify
            safeties = sorted(f.safety for f in report.findings)
            self.assertEqual(safeties, [sweep.SAFETY_PROTECTED, sweep.SAFETY_VERIFY])


class TestZeroPiiAndRepoCleanliness(unittest.TestCase):
    def test_zero_pii_no_bytecode_and_valid_skill_metadata(self) -> None:
        current_user = getpass.getuser()
        home_str = str(Path.home())
        hostname = socket.gethostname()
        host_short = hostname.split(".")[0]

        allowed_users_tokens = {"Shared", "<you>", "<user>", "<username>"}
        users_path_re = re.compile(r"/Users/([A-Za-z0-9._<>-]+)")
        steam64_re = re.compile(r"\b7656119\d{10}\b")
        user_token_re = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(current_user)}(?![A-Za-z0-9_])")

        # Check repo cleanliness: no __pycache__, *.pyc, .DS_Store, or scan logs/reports
        for p in SKILL_ROOT.rglob("*"):
            self.assertNotEqual(p.name, "__pycache__", f"Forbidden __pycache__ at {p}")
            self.assertNotEqual(p.name, ".DS_Store", f"Forbidden .DS_Store at {p}")
            self.assertNotIn(p.suffix, {".pyc", ".pyo", ".log"}, f"Forbidden artifact {p}")
            self.assertFalse(p.name.endswith(".report.json"), f"Forbidden report {p}")

            if p.is_file():
                content = p.read_text(encoding="utf-8", errors="ignore")
                self.assertNotIn(home_str, content, f"Home path leaked in {p}")
                self.assertIsNone(user_token_re.search(content), f"Username token leaked in {p}")
                if len(hostname) >= 4:
                    self.assertNotIn(hostname, content, f"Hostname leaked in {p}")
                if len(host_short) >= 4 and host_short.lower() not in {"localhost", "macos"}:
                    host_re = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(host_short)}(?![A-Za-z0-9_])")
                    self.assertIsNone(host_re.search(content), f"Short hostname leaked in {p}")
                self.assertIsNone(steam64_re.search(content), f"Concrete Steam64 ID leaked in {p}")

                for match in users_path_re.finditer(content):
                    token = match.group(1)
                    self.assertIn(
                        token,
                        allowed_users_tokens,
                        f"Non-placeholder /Users/{token} found in {p}",
                    )

        # Validate SKILL.md YAML frontmatter and relative markdown links
        skill_md = SKILL_ROOT / "SKILL.md"
        self.assertTrue(skill_md.is_file(), "SKILL.md missing")
        text = skill_md.read_text(encoding="utf-8")
        fm_match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
        self.assertIsNotNone(fm_match, "SKILL.md missing YAML frontmatter")
        fm = fm_match.group(1)  # type: ignore[union-attr]
        self.assertRegex(fm, r"(?m)^name:\s*macos-disk-sweep\s*$")
        self.assertRegex(fm, r"(?m)^description:\s*.+$")

        # Every relative markdown link in SKILL.md and README.md must resolve
        link_re = re.compile(r"\[[^\]]+\]\((\./[^)#]+)\)")
        for md_file in (skill_md, SKILL_ROOT / "README.md"):
            self.assertTrue(md_file.is_file(), f"{md_file.name} missing")
            md_text = md_file.read_text(encoding="utf-8")
            for m in link_re.finditer(md_text):
                target = (md_file.parent / m.group(1)).resolve()
                self.assertTrue(target.exists(), f"Broken relative link {m.group(1)} in {md_file.name}")


if __name__ == "__main__":
    unittest.main()
