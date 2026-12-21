r"""在 Designer Python Editor 中验证普通节点能否临时作为图输出计算。

仅创建一个未保存的临时工程和 Uniform Color 节点，不读取或改动用户工程。
运行后结果写入系统临时目录的 dsl_preview_probe/auto_preview_sdk.json。
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path


def run() -> dict:
    import sd
    from sd.api.sbs.sdsbscompgraph import SDSBSCompGraph
    from sd.api.sdproperty import SDPropertyCategory
    from sd.api.sdvaluetexture import SDValueTexture

    app = sd.getContext().getSDApplication()
    manager = app.getPackageMgr()
    package = manager.newUserPackage()
    result: dict = {"package_is_temporary": True}
    try:
        graph = SDSBSCompGraph.sNew(package)
        node = graph.newNode("sbs::compositing::uniform")
        result["initial_graph_outputs"] = len(tuple(graph.getOutputNodes() or ()))
        output = tuple(node.getProperties(SDPropertyCategory.Output) or ())
        result["node_output_ports"] = [prop.getId() for prop in output]
        if not output:
            return {**result, "status": "no_node_output"}
        try:
            graph.setOutputNode(node, True)
            result["marked_graph_outputs"] = len(tuple(graph.getOutputNodes() or ()))
            graph.compute()
            value = node.getPropertyValue(output[0])
            result["computed_value_type"] = type(value).__name__ if value is not None else None
            if isinstance(value, SDValueTexture):
                texture = value.get()
                if texture is not None:
                    size = texture.getSize()
                    result["texture_size"] = [int(size.x), int(size.y)]
            result["status"] = "computed" if value is not None else "no_computed_value"
        except Exception as error:
            result["status"] = "sdk_rejected"
            result["error"] = f"{type(error).__name__}: {error}"
        finally:
            try:
                graph.setOutputNode(node, False)
                result["final_graph_outputs"] = len(tuple(graph.getOutputNodes() or ()))
            except Exception as error:
                result["restore_error"] = f"{type(error).__name__}: {error}"
        temporary_output = None
        try:
            temporary_output = graph.newNode("sbs::compositing::output")
            node.newPropertyConnectionFromId(output[0].getId(), temporary_output, "inputNodeOutput")
            result["connected_graph_outputs"] = len(tuple(graph.getOutputNodes() or ()))
            graph.compute()
            value = node.getPropertyValue(output[0])
            result["connected_value_type"] = type(value).__name__ if value is not None else None
            if isinstance(value, SDValueTexture):
                texture = value.get()
                if texture is not None:
                    size = texture.getSize()
                    result["connected_texture_size"] = [int(size.x), int(size.y)]
            result["connected_status"] = "computed" if value is not None else "no_computed_value"
        except Exception as error:
            result["connected_status"] = "sdk_rejected"
            result["connected_error"] = f"{type(error).__name__}: {error}"
        finally:
            if temporary_output is not None:
                try:
                    graph.deleteNode(temporary_output)
                    result["after_delete_graph_outputs"] = len(tuple(graph.getOutputNodes() or ()))
                except Exception as error:
                    result["delete_error"] = f"{type(error).__name__}: {error}"
        return result
    finally:
        try:
            manager.unloadUserPackage(package)
            result["temporary_package_unloaded"] = True
        except Exception as error:
            result["temporary_package_unloaded"] = False
            result["unload_error"] = f"{type(error).__name__}: {error}"


if __name__ == "__main__":
    try:
        report = run()
    except Exception as error:
        report = {"status": "probe_failed", "error": f"{type(error).__name__}: {error}"}
    target = Path(tempfile.gettempdir()) / "dsl_preview_probe" / "auto_preview_sdk.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[DSL Auto Preview Probe] " + str(target))
    print(json.dumps(report, ensure_ascii=False, indent=2))
