r"""在 Designer Python Editor 中验证临时工程副本能否独立计算纹理。

只新建测试工程和系统临时目录内的 .sbs 副本；不读取或修改用户工程。
结果写入系统临时目录的 dsl_preview_probe/shadow_preview_sdk.json。
"""

from __future__ import annotations

import json
import tempfile
import uuid
from pathlib import Path


def _describe_error(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"


def run() -> dict:
    import sd
    from sd.api.sbs.sdsbscompgraph import SDSBSCompGraph
    from sd.api.sdproperty import SDPropertyCategory
    from sd.api.sdvaluetexture import SDValueTexture

    manager = sd.getContext().getSDApplication().getPackageMgr()
    source_package = manager.newUserPackage()
    result: dict = {"source_is_temporary": True}
    clone_package = None
    copy_path = Path(tempfile.gettempdir()) / "dsl_preview_probe" / (
        f"shadow-preview-{uuid.uuid4().hex}.sbs"
    )
    try:
        source_graph = SDSBSCompGraph.sNew(source_package)
        source_node = source_graph.newNode("sbs::compositing::uniform")
        result["source_modified_before_copy"] = source_package.isModified()
        result["source_path_before_copy"] = source_package.getFilePath()
        result["source_node_count_before_copy"] = len(tuple(source_graph.getNodes() or ()))

        try:
            copy_path.parent.mkdir(parents=True, exist_ok=True)
            manager.saveCopyOfPackageAs(source_package, str(copy_path))
            result["copy_saved"] = copy_path.is_file()
            result["source_modified_after_copy"] = source_package.isModified()
            result["source_path_after_copy"] = source_package.getFilePath()
            result["source_node_count_after_copy"] = len(tuple(source_graph.getNodes() or ()))

            clone_package = manager.loadUserPackage(str(copy_path), False, False)
            result["copy_loaded"] = clone_package is not None
            result["same_package_handle"] = (
                clone_package.mHandle == source_package.mHandle
            )
            if result["same_package_handle"]:
                result["status"] = "copy_reused_source_package"
                return result
            clone_graphs = [
                resource
                for resource in tuple(clone_package.getChildrenResources(True) or ())
                if isinstance(resource, SDSBSCompGraph)
            ]
            result["copy_graph_count"] = len(clone_graphs)
            if len(clone_graphs) != 1:
                result["status"] = "unexpected_graph_count"
                return result

            clone_graph = clone_graphs[0]
            clone_nodes = tuple(clone_graph.getNodes() or ())
            result["copy_initial_node_count"] = len(clone_nodes)
            if len(clone_nodes) != 1:
                result["status"] = "unexpected_node_count"
                return result

            clone_node = clone_nodes[0]
            output_ports = tuple(clone_node.getProperties(SDPropertyCategory.Output) or ())
            if not output_ports:
                result["status"] = "no_output_port"
                return result
            temporary_output = clone_graph.newNode("sbs::compositing::output")
            try:
                clone_node.newPropertyConnectionFromId(
                    output_ports[0].getId(), temporary_output, "inputNodeOutput"
                )
                result["copy_graph_outputs"] = len(
                    tuple(clone_graph.getOutputNodes() or ())
                )
                clone_graph.compute()
                value = clone_node.getPropertyValue(output_ports[0])
                result["copy_value_type"] = type(value).__name__ if value is not None else None
                if isinstance(value, SDValueTexture):
                    texture = value.get()
                    if texture is not None:
                        size = texture.getSize()
                        result["copy_texture_size"] = [int(size.x), int(size.y)]
            finally:
                clone_graph.deleteNode(temporary_output)

            result["source_node_count_after_compute"] = len(
                tuple(source_graph.getNodes() or ())
            )
            result["source_modified_after_compute"] = source_package.isModified()
            source_outputs = tuple(source_node.getProperties(SDPropertyCategory.Output) or ())
            source_value = source_node.getPropertyValue(source_outputs[0])
            result["source_value_type_after_compute"] = (
                type(source_value).__name__ if source_value is not None else None
            )
            result["status"] = "copy_computed" if isinstance(value, SDValueTexture) else "copy_no_texture"
        except Exception as error:
            result["status"] = "copy_failed"
            result["error"] = _describe_error(error)
        return result
    finally:
        if clone_package is not None and not result.get("same_package_handle", False):
            try:
                manager.unloadUserPackage(clone_package)
                result["copy_unloaded"] = True
            except Exception as error:
                result["copy_unloaded"] = False
                result["copy_unload_error"] = _describe_error(error)
        try:
            manager.unloadUserPackage(source_package)
            result["source_unloaded"] = True
        except Exception as error:
            result["source_unloaded"] = False
            result["source_unload_error"] = _describe_error(error)
        if result.get("copy_unloaded", True) and copy_path.is_file():
            try:
                copy_path.unlink()
                result["copy_file_removed"] = True
            except Exception as error:
                result["copy_file_removed"] = False
                result["copy_file_remove_error"] = _describe_error(error)


if __name__ == "__main__":
    try:
        report = run()
    except Exception as error:
        report = {"status": "probe_failed", "error": _describe_error(error)}
    target = Path(tempfile.gettempdir()) / "dsl_preview_probe" / "shadow_preview_sdk.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[DSL Shadow Preview Probe] " + str(target))
    print(json.dumps(report, ensure_ascii=False, indent=2))
