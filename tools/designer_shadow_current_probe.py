r"""只读复制当前函数图所在工程，在临时副本中计算宿主纹理。

在 Designer Python Editor 中运行。原工程只调用 saveCopyOfPackageAs，不插入节点；
临时副本中的 Output 节点在卸载副本前删除。报告和 PNG 写入系统临时目录。
"""

from __future__ import annotations

import json
import runpy
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any


def _error(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"


def probe() -> dict[str, Any]:
    import sd
    from PySide6.QtCore import Qt
    from sd.api.qtforpythonuimgrwrapper import QtForPythonUIMgrWrapper
    from sd.api.sdproperty import SDPropertyCategory
    from sd.api.sdvaluetexture import SDValueTexture

    helper = runpy.run_path(str(Path(__file__).with_name("designer_preview_probe.py")))
    find_hosts = helper["find_hosts"]
    class_name = helper["_class_name"]
    marker = helper["_marker"]

    app = sd.getContext().getSDApplication()
    ui = app.getQtForPythonUIMgr()
    graph = ui.getCurrentGraph()
    graph_type = class_name(graph)
    if graph_type not in {"SDSBSFunctionGraph", "SDSBSCompGraph"}:
        return {"status": "unsupported_current_graph", "graph_type": graph_type}
    package = graph.getPackage()
    categories = (
        SDPropertyCategory.Input, SDPropertyCategory.Output, SDPropertyCategory.Annotation
    )
    if graph_type == "SDSBSFunctionGraph":
        if not marker(graph):
            return {"status": "managed_identity_missing", "hint": "Open the DSL tab for this graph first."}
        original_matches, warnings = find_hosts(package, graph, categories)
        if len(original_matches) != 1:
            return {"status": "original_host_not_unique", "host_count": len(original_matches),
                    "warnings": warnings}
        original_root = original_matches[0]["root"]
        original_host = original_matches[0]["host_node"]
    else:
        selected = tuple(ui.getCurrentGraphSelectedNodes() or ())
        if len(selected) == 1:
            original_host = selected[0]
        elif not selected:
            candidates = [
                node for node in tuple(graph.getNodes() or ())
                if node.getDefinition().getId() == "sbs::compositing::pixelprocessor"
            ]
            if len(candidates) == 1:
                original_host = candidates[0]
            else:
                previous_report = Path(tempfile.gettempdir()) / "dsl_preview_probe" / "latest.json"
                previous_host = ""
                if previous_report.is_file():
                    try:
                        previous_host = str(json.loads(previous_report.read_text(encoding="utf-8"))
                                            .get("host_node", "")).rpartition("#")[2]
                    except (OSError, ValueError):
                        pass
                verified = [node for node in candidates
                            if str(node.getIdentifier()) == previous_host]
                if len(verified) != 1:
                    return {"status": "host_not_unique", "selected_count": 0,
                            "pixel_processor_candidates": [node.getIdentifier() for node in candidates],
                            "previous_probe_host_id": previous_host}
                original_host = verified[0]
        else:
            return {"status": "select_one_host_node", "selected_count": len(selected)}
        original_root = graph
    manager = app.getPackageMgr()
    result: dict[str, Any] = {
        "current_graph_type": graph_type,
        "original_host_definition": original_host.getDefinition().getId(),
        "original_host_identifier": original_host.getIdentifier(),
        "original_root_identifier": original_root.getIdentifier(),
        "original_package_modified_before": package.isModified(),
        "original_root_node_count_before": len(tuple(original_root.getNodes() or ())),
        "current_graph_node_count_before": len(tuple(graph.getNodes() or ())),
    }
    temp_dir = Path(tempfile.gettempdir()) / "dsl_preview_probe"
    temp_dir.mkdir(parents=True, exist_ok=True)
    copy_path = temp_dir / f"current-shadow-{uuid.uuid4().hex}.sbs"
    copy_package = None
    try:
        started = time.perf_counter()
        manager.saveCopyOfPackageAs(package, str(copy_path))
        result["copy_ms"] = round((time.perf_counter() - started) * 1000, 1)
        result["copy_bytes"] = copy_path.stat().st_size
        result["original_package_modified_after_copy"] = package.isModified()
        result["original_root_node_count_after_copy"] = len(tuple(original_root.getNodes() or ()))
        result["current_graph_node_count_after_copy"] = len(tuple(graph.getNodes() or ()))

        copy_package = manager.loadUserPackage(str(copy_path), False, False)
        if copy_package is None:
            result["status"] = "copy_not_loaded"
            return result
        result["same_package_handle"] = copy_package.mHandle == package.mHandle
        if result["same_package_handle"]:
            result["status"] = "copy_reused_original"
            return result
        if graph_type == "SDSBSFunctionGraph":
            clone_matches, clone_warnings = find_hosts(copy_package, graph, categories)
            result["clone_host_count"] = len(clone_matches)
            result["clone_warnings"] = clone_warnings
        else:
            clone_matches = []
            for resource in tuple(copy_package.getChildrenResources(True) or ()):
                if class_name(resource) != "SDSBSCompGraph":
                    continue
                if resource.getIdentifier() != original_root.getIdentifier():
                    continue
                for candidate in tuple(resource.getNodes() or ()):
                    if (candidate.getIdentifier() == original_host.getIdentifier()
                            and candidate.getDefinition().getId()
                            == original_host.getDefinition().getId()):
                        clone_matches.append({"root": resource, "host_node": candidate})
            result["clone_host_count"] = len(clone_matches)
        if len(clone_matches) != 1:
            result["status"] = "clone_host_not_unique"
            return result

        clone_root = clone_matches[0]["root"]
        clone_host = clone_matches[0]["host_node"]
        result["clone_host_definition"] = clone_host.getDefinition().getId()
        result["clone_host_identifier"] = clone_host.getIdentifier()
        if (result["clone_host_definition"] != result["original_host_definition"]
                or result["clone_host_identifier"] != result["original_host_identifier"]):
            result["status"] = "clone_host_identity_mismatch"
            return result
        outputs = tuple(clone_host.getProperties(SDPropertyCategory.Output) or ())
        result["clone_output_ports"] = [prop.getId() for prop in outputs]
        if not outputs:
            result["status"] = "clone_host_has_no_output"
            return result

        temporary_output = clone_root.newNode("sbs::compositing::output")
        try:
            clone_host.newPropertyConnectionFromId(
                outputs[0].getId(), temporary_output, "inputNodeOutput"
            )
            result["clone_graph_output_count"] = len(tuple(clone_root.getOutputNodes() or ()))
            started = time.perf_counter()
            clone_root.compute()
            result["compute_ms"] = round((time.perf_counter() - started) * 1000, 1)
            value = clone_host.getPropertyValue(outputs[0])
            result["clone_value_type"] = type(value).__name__ if value is not None else None
            if not isinstance(value, SDValueTexture):
                result["status"] = "clone_output_not_texture"
                return result
            texture = value.get()
            if texture is None:
                result["status"] = "clone_texture_missing"
                return result
            size = texture.getSize()
            result["clone_texture_size"] = [int(size.x), int(size.y)]
            image = QtForPythonUIMgrWrapper.convertSDTextureToQImage(texture)
            if image.isNull():
                result["status"] = "clone_image_conversion_failed"
                return result
            image = image.scaled(512, 512, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            png_path = temp_dir / f"current-shadow-preview-{int(time.time() * 1000)}.png"
            if not image.save(str(png_path), "PNG"):
                result["status"] = "clone_png_save_failed"
                return result
            result["preview_png"] = str(png_path)
            result["status"] = "preview_ready"
            return result
        finally:
            clone_root.deleteNode(temporary_output)
            result["clone_graph_output_count_after_delete"] = len(
                tuple(clone_root.getOutputNodes() or ())
            )
    except Exception as error:
        result["status"] = "probe_failed"
        result["error"] = _error(error)
        return result
    finally:
        if copy_package is not None and not result.get("same_package_handle", False):
            try:
                manager.unloadUserPackage(copy_package)
                result["copy_unloaded"] = True
            except Exception as error:
                result["copy_unloaded"] = False
                result["copy_unload_error"] = _error(error)
        if result.get("copy_unloaded", True) and copy_path.is_file():
            try:
                copy_path.unlink()
                result["copy_file_removed"] = True
            except Exception as error:
                result["copy_file_removed"] = False
                result["copy_file_remove_error"] = _error(error)
        try:
            result["original_package_modified_after_probe"] = package.isModified()
            result["original_root_node_count_after_probe"] = len(tuple(original_root.getNodes() or ()))
            result["current_graph_node_count_after_probe"] = len(tuple(graph.getNodes() or ()))
        except Exception as error:
            result["original_postcheck_error"] = _error(error)


if __name__ == "__main__":
    try:
        report = probe()
    except Exception as error:
        report = {"status": "probe_failed", "error": _error(error)}
    target = Path(tempfile.gettempdir()) / "dsl_preview_probe" / "current_shadow_sdk.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[DSL Current Shadow Probe] " + str(target))
    print(json.dumps(report, ensure_ascii=False, indent=2))
