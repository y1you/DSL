"""使用临时 Git 仓库及假原生构建验证发行流程，不触及实际版本或安装包。"""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from scripts import release_plugin as release
from scripts.designer_release_check import CASES

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("pwsh")


@unittest.skipUnless(POWERSHELL and shutil.which("git"), "需要 PowerShell 7 和 Git")
class ReleasePackagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dsl-release-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "repo"
        self.root.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Local Release Test")
        self.git("config", "user.email", "release-test@example.invalid")
        self.git("config", "core.autocrlf", "false")
        (self.root / ".gitignore").write_text("/dist/\n*.pyd\n.env\n", encoding="utf8")
        (self.root / release.MANIFEST).parent.mkdir(parents=True)
        release.write_json(self.root / release.MANIFEST, {"version": "0.1.0", "min_designer_version": "16.0.3"})
        module = self.root / "designer_plugin/DSL/DSL"
        (module / "native").mkdir(parents=True)
        (module / "__init__.py").write_text("# committed plugin\n", encoding="utf8")
        (self.root / "scripts").mkdir()
        shutil.copyfile(ROOT / "scripts/package-plugin.ps1", self.root / "scripts/package-plugin.ps1")
        for name in ["release_plugin.py", "designer_release_check.py"]:
            shutil.copyfile(ROOT / "scripts" / name, self.root / "scripts" / name)
        # Native compilation is the only stub: the real packager runs on this
        # isolated snapshot and verifies the binary/manifest it was given.
        (self.root / "scripts/build-native.ps1").write_text("# mocked native build\n", encoding="utf8")
        self.notes = Path(self.temp.name) / "变更.md"
        self.notes.write_text("- 修复版本检测与安装包构建。\n", encoding="utf8")
        self.real_run = subprocess.run

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args], stderr=subprocess.PIPE).decode().strip()

    def commit(self):
        self.git("add", ".")
        self.git("-c", "commit.gpgsign=false", "commit", "-qm", "fixture")

    def ready(self):
        release.prepare(self.root, self.notes, test=True)
        self.commit()

    def native_build(self, command, **kwargs):
        if any(str(arg).endswith("build-native.ps1") for arg in command):
            snapshot = Path(kwargs["cwd"])
            self.assertFalse((snapshot / ".env").exists())
            module = snapshot / "designer_plugin/DSL/DSL/native"
            module.mkdir(exist_ok=True)
            native = b"fresh native fixture"
            (module / "dsl_compiler.pyd").write_bytes(native)
            release.write_json(module / "native_manifest.json", {
                "module": "dsl_compiler.pyd", "sha256": hashlib.sha256(native).hexdigest(),
                "plugin_version": release.read_json(snapshot / release.MANIFEST)["version"],
                "python_version": "3.13", "native_api_version": 1,
            })
            return subprocess.CompletedProcess(command, 0)
        return self.real_run(command, **kwargs)

    def candidate(self):
        with patch.object(release.subprocess, "run", side_effect=self.native_build):
            return release.build_candidate(self.root, sys.executable, "cargo", POWERSHELL)

    def acceptance(self, candidate, passed=True):
        path = self.root / "dist/acceptance.json"
        release.write_json(path, {
            "designer_version": "16.0.3 build fixture",
            "package_sha256": hashlib.sha256((candidate / "DSL.sdplugin").read_bytes()).hexdigest(),
            "cases": {key: {"status": "passed" if passed else "pending", "evidence": "测试夹具，非真实验收"} for key in CASES},
        })
        return path

    def test_prepare_increments_from_baseline_and_keeps_major(self):
        self.assertEqual(release.prepare(self.root, self.notes, True), "0.1.1")
        self.assertEqual(release.prepare(self.root, self.notes, False), "0.2.0")
        self.assertEqual(release.prepare(self.root, self.notes, True), "0.2.1")
        self.assertIn("修复版本", (self.root / release.NOTES).read_text(encoding="utf8"))

    def test_powershell_entry_prepares_and_default_candidate_blocks_dirty_tree(self):
        result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(self.root / "scripts/package-plugin.ps1"),
                                 "-Mode", "Prepare", "-TestBuild", "-NotesFile", str(self.notes),
                                 "-DesignerPython", sys.executable], capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf8", errors="replace"))
        self.assertEqual(release.read_json(self.root / release.MANIFEST)["version"], "0.1.1")
        result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(self.root / "scripts/package-plugin.ps1"),
                                 "-DesignerPython", sys.executable], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "dist").exists())

    def test_candidate_rejects_dirty_and_untracked_source(self):
        self.ready()
        source = self.root / "designer_plugin/DSL/DSL/__init__.py"
        source.write_text("# changed\n", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "未提交"):
            self.candidate()
        self.git("checkout", "--", str(source))
        (self.root / "untracked.py").write_text("# new code\n", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "未提交"):
            self.candidate()

    def test_committed_snapshot_versions_archive_and_no_overwrite(self):
        self.ready()
        (self.root / ".env").write_text("LOCAL_ONLY=fixture\n", encoding="utf8")
        (self.root / "designer_plugin/DSL/DSL/native/dsl_compiler.pyd").write_bytes(b"stale native")
        candidate = self.candidate()
        commit = self.git("rev-parse", "HEAD")
        version = "0.1.1." + self.git("rev-parse", "--short=7", "HEAD")
        self.assertEqual(candidate.name, version)
        self.assertEqual(release.read_json(self.root / release.MANIFEST)["version"], "0.1.1")
        self.assertEqual(self.git("status", "--porcelain"), "")
        with zipfile.ZipFile(candidate / "DSL.sdplugin") as archive:
            self.assertEqual(archive.read("DSL/DSL/native/dsl_compiler.pyd"), b"fresh native fixture")
            self.assertFalse(any(".env" in name for name in archive.namelist()))
        report = self.acceptance(candidate, False)
        with self.assertRaisesRegex(ValueError, "未完成"):
            release.archive_release(self.root, report)
        report = self.acceptance(candidate)
        destination = release.archive_release(self.root, report)
        self.assertEqual((destination / "DSL.sdplugin").read_bytes(), (candidate / "DSL.sdplugin").read_bytes())
        self.assertIn(commit, (destination / "更新内容.md").read_text(encoding="utf8"))
        self.assertTrue((destination / "Designer验收.json").is_file())
        with self.assertRaisesRegex(ValueError, "禁止覆盖"):
            release.archive_release(self.root, report)
        with self.assertRaisesRegex(ValueError, "不覆盖"):
            self.candidate()

    def test_release_rejects_modified_package_and_mismatched_acceptance(self):
        self.ready()
        candidate = self.candidate()
        report = self.acceptance(candidate)
        acceptance = release.read_json(report)
        acceptance["package_sha256"] = "0" * 64
        release.write_json(report, acceptance)
        with self.assertRaisesRegex(ValueError, "安装包已变化"):
            release.archive_release(self.root, report)
        with (candidate / "DSL.sdplugin").open("ab") as stream:
            stream.write(b"modified")
        with self.assertRaisesRegex(ValueError, "哈希不匹配"):
            release.archive_release(self.root, report)

    def test_failed_build_is_not_archived(self):
        self.ready()
        with patch.object(release.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "native build")):
            with self.assertRaises(subprocess.CalledProcessError):
                release.build_candidate(self.root, sys.executable, "cargo", POWERSHELL)
        self.assertFalse((self.root / "dist/release").exists())
        self.assertFalse((self.root / "dist/candidates").exists())

    def test_local_packager_rejects_sensitive_files(self):
        self.ready()
        private = self.root / "designer_plugin/DSL/DSL/.env"
        private.write_text("NOT_A_REAL_SECRET=fixture\n", encoding="utf8")
        # Stage the native fixture so the actual secret-file guard is reached.
        self.native_build(["build-native.ps1"], cwd=self.root)
        result = subprocess.run([POWERSHELL, "-NoProfile", "-File", str(self.root / "scripts/package-plugin.ps1"),
                                 "-Mode", "Local"], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Refusing to package", result.stderr)
        self.assertFalse((self.root / "dist/DSL.sdplugin").exists())


if __name__ == "__main__":
    unittest.main()
