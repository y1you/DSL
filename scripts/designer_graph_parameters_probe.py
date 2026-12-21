"""在 Designer Python 控制台运行：用独立临时工程检查 Graph Parameters API。"""

from __future__ import annotations

import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    import sd
    from sd.api.sbs.sdsbscompgraph import SDSBSCompGraph

    sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL"))
    from DSL.graph_parameters import GraphParameters, PARAMETER_TYPES, parameter_spec

    app = sd.getContext().getSDApplication()
    manager = app.getPackageMgr()
    package = manager.newUserPackage()
    report = {"Designer版本": app.getVersion(), "测试范围": "独立临时工程，不读写当前用户图", "通过": False}
    failure = None
    try:
        graph = SDSBSCompGraph.sNew(package)
        graph.setIdentifier("DSL_Graph_Parameters_API_Probe")
        boundary = GraphParameters(sd.api)
        boundary.create(graph, parameter_spec("enabled", "bool", True, label="启用", group="验证"))
        numeric = boundary.create(graph, parameter_spec(
            "strength", "float", 0.5, min=0.0, max=1.0, clamp=True, step=0.05,
            visible_if="input.enabled", label="强度", group="验证/基础"))
        report["完整字段读回"] = numeric["created"]
        report["字段实际类型"] = numeric["created"]["annotation_types"]
        checked = []
        for kind in PARAMETER_TYPES:
            default = True if kind == "bool" else "测试文字" if kind == "string" else (
                list(range(int(kind[-1]))) if kind[-1:] in ("2", "3", "4") else 1)
            result = boundary.create(graph, parameter_spec("probe_" + kind, kind, default))
            checked.append({"类型": kind, "默认值读回": result["created"]["default_value"]})
        report["类型检查"] = checked
        report["通过"] = True
    except Exception as error:
        failure = error
        report["错误"] = {"code": getattr(error, "code", "sdk_probe_failed"), "message": str(error),
                          "details": getattr(error, "details", None)}
    finally:
        manager.unloadUserPackage(package)
        output = ROOT / "dist" / "graph-parameters-api-probe.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Graph Parameters API 检查{'通过' if report['通过'] else '失败'}；报告：{output}")
    if failure is not None:
        raise RuntimeError("Graph Parameters 实机 API 检查失败，详见报告。") from failure


if __name__ == "__main__":
    main()
