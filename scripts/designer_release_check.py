"""创建真实 Designer 验收记录；只有逐项附证据通过，发布检查才成功。"""

import argparse
import hashlib
import json
from pathlib import Path
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "version_format": "Designer 16.0.3 安装含 Git 后缀的四段版本，清单、关于页及原生模块加载正常",
    "repeat_open": "同一函数图连续点击 DSL 10 次，仅一个标签",
    "a_b_a": "HSL>Hue、Pixel processor 来回 10 次，草稿和身份不串图",
    "copy_node": "复制宿主节点后分别打开 DSL，身份分离且原图不变",
    "marker_undo": "删除源码 Frame、撤销/重做、重新点击 DSL，身份可恢复或明确阻止",
    "reopen_package": "保存并关闭重开工程，新标签有效，旧失效标签不能写图",
    "unsaved_packages": "两个未保存工程中同名图身份互不冲突",
    "deleted_host": "删除宿主节点，原标签提示失效，草稿可以手动复制",
    "compile_race": "同图手动、内置 Agent、外部 MCP 交错提交，重复任务被拒绝",
    "revision_conflict": "编译期间修改目标草稿，旧结果不得写图",
    "agent_target": "Agent 运行期间切换 DSL 标签被阻止，停止后可切换",
    "mcp_target": "Designer 显示 B、DSL 显示 A，指定 A 的 MCP 只修改 A",
    "cancel": "取消待执行任务，迟到的编译结果不得写图",
    "support_report": "日志面板可复制编译诊断；更多菜单不含诊断报告、批量导出或取消编译入口",
    "builtin_batch": "本次新增节点全部在 Designer 验证端口、类型和结果；无新增时注明",
    "preview_scope": "确认 MCP 未把编译成功当作图像验证，记录宿主输出读取能力",
}


def validate(report: dict, package: Path) -> list[str]:
    errors = []
    actual_hash = hashlib.sha256(package.read_bytes()).hexdigest()
    if report.get("package_sha256") != actual_hash:
        errors.append("安装包已变化，必须重新验收当前包。")
    if not str(report.get("designer_version", "")).strip():
        errors.append("缺少真实 Designer 版本。")
    for key, description in CASES.items():
        item = report.get("cases", {}).get(key, {})
        if item.get("status") != "passed" or not str(item.get("evidence", "")).strip():
            errors.append(f"未完成或缺少证据：{description}")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("init", "check"))
    parser.add_argument("report", type=Path)
    parser.add_argument("--package", type=Path, default=ROOT / "dist/DSL.sdplugin")
    args = parser.parse_args()
    if args.mode == "init":
        report = {"schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
                  "designer_version": "", "package_sha256": hashlib.sha256(args.package.read_bytes()).hexdigest(),
                  "cases": {key: {"description": text, "status": "pending", "evidence": ""} for key, text in CASES.items()}}
        # Never overwrite an existing acceptance record.
        with args.report.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
        print(f"已创建待验收记录：{args.report}")
        return 0
    errors = validate(json.loads(args.report.read_text(encoding="utf-8")), args.package)
    print("\n".join(errors) if errors else "当前安装包真实 Designer 验收记录完整。")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
