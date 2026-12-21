"""发行编排：准备基版本、从已提交源码构建候选包、验收后归档。"""

import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

try:
    from .designer_release_check import validate
except ImportError:
    from designer_release_check import validate

MANIFEST = Path("designer_plugin/DSL/pluginInfo.json")
NOTES = Path("docs/RELEASE_NOTES.md")
BASELINE = (0, 1, 0)
VERSION = re.compile(r"(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})(?:\.[0-9a-f]{7,40})?\Z")


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.PIPE).decode("utf-8").replace("\r\n", "\n").strip()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def base_version(value):
    match = VERSION.fullmatch(value)
    if not match:
        raise ValueError("插件版本格式无效。")
    return tuple(map(int, match.groups()))


def prepare(root, notes, test=False):
    if notes is None or not notes.is_file():
        raise ValueError("Prepare 需要 -NotesFile，内容应为本次实际变更的中文说明。")
    content = notes.read_text(encoding="utf-8-sig").strip()
    if not content or not re.search(r"[\u4e00-\u9fff]", content):
        raise ValueError("更新说明不能为空，并应包含中文实际变更说明。")
    metadata = read_json(root / MANIFEST)
    major, minor, patch = max(base_version(metadata["version"]), BASELINE)
    version = f"{major}.{minor}.{patch + 1}" if test else f"{major}.{minor + 1}.0"
    metadata["version"] = version
    write_json(root / MANIFEST, metadata)
    (root / NOTES).parent.mkdir(parents=True, exist_ok=True)
    (root / NOTES).write_text(f"# DSL {version}\n\n{content}\n", encoding="utf-8")
    print(f"已准备{'测试' if test else '发行'}基版本 {version}，请检查清单和 {NOTES}。")
    print("请先提交 Git，再进行 release。提交本次源码、版本及更新说明后运行 Candidate；不要再次运行 Prepare。")
    return version


def committed_release(root):
    print("请先提交 Git，再进行 release。正在核查待发行源码是否已提交。", flush=True)
    if git(root, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("工作树含未提交或未跟踪文件；请提交待发行源码后重试。")
    commit = git(root, "rev-parse", "HEAD")
    short = git(root, "rev-parse", "--short=7", "HEAD")
    metadata = json.loads(git(root, "show", f"{commit}:{MANIFEST.as_posix()}"))
    base = metadata["version"]
    if len(base.split(".")) != 3 or base_version(base) < BASELINE:
        raise ValueError("请先运行 Prepare，提交三段基版本（不在工作树写入提交后缀）。")
    notes = git(root, "show", f"{commit}:{NOTES.as_posix()}")
    if not notes.startswith(f"# DSL {base}\n\n") or not notes.split("\n\n", 1)[1].strip():
        raise ValueError("已提交的中文更新说明与基版本不一致，请重新准备。")
    return commit, f"{base}.{short}", notes


def candidate_dir(root, version):
    return root / "dist/candidates" / version


def verify_package(package, version):
    with zipfile.ZipFile(package) as archive:
        metadata = json.loads(archive.read("DSL/pluginInfo.json"))
        integrity = json.loads(archive.read("DSL/DSL/native/native_manifest.json"))
        native = archive.read("DSL/DSL/native/dsl_compiler.pyd")
        if metadata["version"] != version or integrity["plugin_version"] != version:
            raise ValueError("包内插件/原生清单版本与发行版本不一致。")
        if integrity.get("native_api_version") != 1 or integrity.get("python_version") != "3.13":
            raise ValueError("包内原生 API 或 Python ABI 不符合 Designer 16.0.3。")
        if hashlib.sha256(native).hexdigest() != integrity["sha256"].lower():
            raise ValueError("包内原生模块哈希不匹配。")


def build_candidate(root, python, cargo, powershell):
    commit, version, notes = committed_release(root)
    destination = candidate_dir(root, version)
    if destination.exists() or (root / "dist/release" / version).exists():
        raise ValueError("该版本候选包或发行归档已存在，不覆盖；请使用已存在的候选包验收。")
    # Only tracked, committed source is exported. Local .env/data and stale .pyd
    # files never enter the snapshot; build-native must produce a fresh module.
    with tempfile.TemporaryDirectory(prefix="DSL-release-") as temp:
        snapshot = Path(temp) / "source"
        snapshot.mkdir()
        archive_data = subprocess.check_output(["git", "-C", str(root), "archive", "--format=zip", commit])
        with zipfile.ZipFile(io.BytesIO(archive_data)) as archive:
            for item in archive.infolist():
                target = (snapshot / item.filename).resolve()
                if not target.is_relative_to(snapshot) or (item.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError("源码快照含不安全路径或符号链接。")
            archive.extractall(snapshot)
        metadata = read_json(snapshot / MANIFEST)
        metadata["version"] = version
        write_json(snapshot / MANIFEST, metadata)
        subprocess.run([powershell, "-NoProfile", "-File", str(snapshot / "scripts/build-native.ps1"),
                        "-DesignerPython", str(python), "-Cargo", str(cargo)], cwd=snapshot, check=True)
        subprocess.run([powershell, "-NoProfile", "-File", str(snapshot / "scripts/package-plugin.ps1"),
                        "-Mode", "Local"], cwd=snapshot, check=True)
        package = snapshot / "dist/DSL.sdplugin"
        verify_package(package, version)
        # Refuse races where HEAD or source changed during the build.
        if committed_release(root)[:2] != (commit, version):
            raise ValueError("构建期间 Git 提交发生变化；候选包不予保存。")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".candidate-", dir=destination.parent) as stage:
            staged = Path(stage) / version
            staged.mkdir()
            shutil.copyfile(package, staged / "DSL.sdplugin")
            digest = hashlib.sha256(package.read_bytes()).hexdigest()
            write_json(staged / "candidate.json", {"version": version, "commit": commit, "sha256": digest})
            (staged / "更新内容.md").write_text(
                f"# DSL {version}\n\nGit 提交：`{commit}`\n\n安装包 SHA-256：`{digest}`\n\n"
                + notes.split("\n\n", 1)[1] + "\n", encoding="utf-8")
            staged.rename(destination)
    print(f"候选包：{destination / 'DSL.sdplugin'}。在 Designer 16.0.3 验收此包后执行 Release 归档。")
    return destination


def archive_release(root, acceptance):
    commit, version, _ = committed_release(root)
    candidate = candidate_dir(root, version)
    package = candidate / "DSL.sdplugin"
    metadata = read_json(candidate / "candidate.json")
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    if metadata != {"version": version, "commit": commit, "sha256": digest}:
        raise ValueError("候选包来源或哈希不匹配，请不要修改候选包。")
    verify_package(package, version)
    if acceptance is None or not acceptance.is_file():
        raise ValueError("Release 需要 -AcceptanceReport 指向该候选包的 Designer 实机验收记录。")
    report = read_json(acceptance)
    errors = validate(report, package)
    if not str(report.get("designer_version", "")).startswith("16.0.3"):
        errors.append("当前发行需 Designer 16.0.3 实机验收。")
    if errors:
        raise ValueError("\n".join(errors))
    destination = root / "dist/release" / version
    if destination.exists():
        raise ValueError("发行归档已存在，禁止覆盖。")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".archive-", dir=destination.parent) as stage:
        staged = Path(stage) / version
        staged.mkdir()
        shutil.copyfile(package, staged / "DSL.sdplugin")
        # Generate notes from the committed source, never a mutable candidate note.
        committed_notes = git(root, "show", f"{commit}:{NOTES.as_posix()}").split("\n\n", 1)[1]
        (staged / "更新内容.md").write_text(
            f"# DSL {version}\n\nGit 提交：`{commit}`\n\n安装包 SHA-256：`{digest}`\n\n"
            f"归档时间（UTC）：{datetime.now(timezone.utc).isoformat()}\n\n"
            "验收记录已通过脚本完整性检查，证据由实机测试者提供；归档不等于公开发布。\n\n"
            + committed_notes + "\n", encoding="utf-8")
        write_json(staged / "Designer验收.json", report)
        staged.rename(destination)
    print(f"已归档：{destination}。")
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "candidate", "release"])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--notes", type=Path)
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--acceptance", type=Path)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--cargo", default="cargo")
    parser.add_argument("--powershell", default="pwsh")
    args = parser.parse_args()
    try:
        root = args.root.resolve()
        if args.mode != "prepare" and (args.test or args.notes):
            raise ValueError("-TestBuild 与 -NotesFile 仅用于 Prepare；提交后沿用准备好的基版本。")
        if args.mode == "prepare":
            prepare(root, args.notes, args.test)
        elif args.mode == "candidate":
            build_candidate(root, args.python, args.cargo, args.powershell)
        else:
            archive_release(root, args.acceptance)
        return 0
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        print(f"发行步骤停止：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
