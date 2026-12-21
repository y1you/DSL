r"""Read-only Designer Python Editor probe for a hosted function's computed output.

Run inside Designer with a DSL function graph active, or select one host node
in a Substance graph::

    import runpy; runpy.run_path(r"C:\src\DSL\tools\designer_preview_probe.py", run_name="__main__")

The probe never changes a graph or saves a package. It may write a temporary PNG.
"""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path
from typing import Any


SOURCE_TITLE = "DSL Source (managed)"
SOURCE_PREFIX = "DSL_SOURCE_V1:"


def _class_name(value: Any) -> str:
    try:
        return str(value.getClassName())
    except Exception:
        return type(value).__name__


def _handle(value: Any) -> Any:
    return getattr(value, "mHandle", None)


def _marker(value: Any) -> str | None:
    try:
        objects = value.getGraphObjects() or ()
    except Exception:
        return None
    for item in objects:
        try:
            if item.getTitle() != SOURCE_TITLE:
                continue
            description = item.getDescription()
            if not description.startswith(SOURCE_PREFIX):
                continue
            marker = json.loads(description[len(SOURCE_PREFIX):]).get("graph_identity")
            return str(marker) if marker else None
        except Exception:
            continue
    return None


def _same_graph(left: Any, right: Any) -> bool:
    if left is right:
        return True
    left_marker, right_marker = _marker(left), _marker(right)
    if left_marker and right_marker:
        return left_marker == right_marker
    left_handle, right_handle = _handle(left), _handle(right)
    return left_handle is not None and left_handle == right_handle


def _node_text(node: Any) -> str:
    try:
        return f"{node.getDefinition().getId()}#{node.getIdentifier()}"
    except Exception:
        return f"{_class_name(node)}#{_handle(node)}"


def _graph_debug(graph: Any) -> dict[str, Any]:
    result = {"class": _class_name(graph), "handle": str(_handle(graph)), "marker": _marker(graph)}
    for method, field in (("getUrl", "url"), ("getIdentifier", "identifier")):
        try:
            result[field] = str(getattr(graph, method)())
        except Exception:
            pass
    try:
        result["nodes"] = len(tuple(graph.getNodes() or ()))
    except Exception:
        pass
    try:
        result["graph_object_titles"] = [str(item.getTitle()) for item in graph.getGraphObjects() or ()
                                         if callable(getattr(item, "getTitle", None))][:12]
    except Exception:
        pass
    return result


def find_hosts(package: Any, target: Any, categories: tuple[Any, ...],
               diagnostics: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """Locate the outer Substance graph and node that own a function graph."""
    matches: list[dict[str, Any]] = []
    warnings: list[str] = []
    budget = 4096
    if diagnostics is not None:
        diagnostics["target"] = _graph_debug(target)
        diagnostics["candidate_function_graphs"] = []

    def visit(graph: Any, root: Any, root_node: Any | None, path: tuple[str, ...],
              ancestors: frozenset[Any]) -> None:
        nonlocal budget
        identity = _handle(graph) or id(graph)
        if identity in ancestors:
            return
        if budget <= 0 or len(path) > 48:
            warnings.append("宿主扫描达到安全上限；结果可能不完整。")
            return
        budget -= 1
        ancestors = ancestors | {identity}
        try:
            nodes = tuple(graph.getNodes() or ())
        except Exception as error:
            warnings.append(f"无法读取 {' > '.join(path) or '根图'} 的节点：{error}")
            return
        for node in nodes:
            node_path = (*path, _node_text(node))
            top_node = root_node or node
            for category in categories:
                try:
                    properties = tuple(node.getProperties(category) or ())
                except Exception:
                    continue
                for prop in properties:
                    try:
                        child = node.getPropertyGraph(prop)
                    except Exception:
                        continue
                    if child is None:
                        continue
                    child_path = (*node_path, str(prop.getId()))
                    if diagnostics is not None and _class_name(child) == "SDSBSFunctionGraph":
                        candidates = diagnostics["candidate_function_graphs"]
                        if len(candidates) < 16:
                            candidates.append({**_graph_debug(child), "path": " > ".join(child_path)})
                    if _same_graph(child, target):
                        matches.append({"root": root, "host_node": top_node, "path": child_path})
                    else:
                        visit(child, root, top_node, child_path, ancestors)
            try:
                referenced = node.getReferencedResource()
            except Exception:
                referenced = None
            if referenced is not None and _class_name(referenced) == "SDSBSFxMapGraph":
                visit(referenced, root, top_node, (*node_path, "FX-Map"), ancestors)

    try:
        resources = tuple(package.getChildrenResources(True) or ())
    except Exception as error:
        return [], [f"无法列出工程资源：{error}"]
    if diagnostics is not None:
        diagnostics["resource_types"] = [_class_name(resource) for resource in resources][:50]
    for resource in resources:
        if _class_name(resource) == "SDSBSCompGraph":
            visit(resource, resource, None, (), frozenset())
    unique: dict[tuple[Any, Any, tuple[str, ...]], dict[str, Any]] = {}
    for match in matches:
        key = (_handle(match["root"]) or id(match["root"]),
               _handle(match["host_node"]) or id(match["host_node"]), match["path"])
        unique[key] = match
    return list(unique.values()), warnings


def _plain_value(value: Any) -> Any:
    try:
        raw = value.get()
    except Exception as error:
        return {"error": str(error)}
    if isinstance(raw, (bool, int, float, str)) or raw is None:
        return raw
    fields = {axis: getattr(raw, axis) for axis in "xyzw" if hasattr(raw, axis)}
    return fields if fields else str(raw)


def probe() -> dict[str, Any]:
    import sd
    from sd.api.sdproperty import SDPropertyCategory
    from sd.api.sdvaluetexture import SDValueTexture
    from sd.api.qtforpythonuimgrwrapper import QtForPythonUIMgrWrapper
    from PySide6.QtCore import Qt

    app = sd.getContext().getSDApplication()
    ui = app.getQtForPythonUIMgr()
    graph = ui.getCurrentGraph()
    if graph is None:
        return {"status": "no_active_graph"}
    graph_type = _class_name(graph)
    if graph_type not in {"SDSBSFunctionGraph", "SDSBSCompGraph"}:
        return {"status": "not_function_graph", "graph_type": _class_name(graph)}
    package = graph.getPackage()
    if graph_type == "SDSBSCompGraph":
        selected = tuple(ui.getCurrentGraphSelectedNodes() or ())
        if len(selected) != 1:
            return {"status": "select_one_host_node", "selected_count": len(selected)}
        root, host_node = graph, selected[0]
        host_path, warnings = _node_text(host_node), []
    else:
        categories = (SDPropertyCategory.Input, SDPropertyCategory.Output,
                      SDPropertyCategory.Annotation)
        diagnostics: dict[str, Any] = {}
        matches, warnings = find_hosts(package, graph, categories, diagnostics)
        if len(matches) != 1:
            return {"status": "host_not_unique", "host_count": len(matches),
                    "paths": [" > ".join(match["path"]) for match in matches],
                    "warnings": warnings, "diagnostics": diagnostics}
        match = matches[0]
        root, host_node = match["root"], match["host_node"]
        host_path = " > ".join(match["path"])
    modified_before = package.isModified()
    started = time.perf_counter()
    root.compute()
    compute_ms = round((time.perf_counter() - started) * 1000, 1)
    graph_output_count = len(tuple(root.getOutputNodes() or ()))
    outputs = []
    for prop in host_node.getProperties(SDPropertyCategory.Output) or ():
        item: dict[str, Any] = {"port_id": str(prop.getId())}
        try:
            item["connection_count"] = len(tuple(host_node.getPropertyConnections(prop) or ()))
            value = host_node.getPropertyValue(prop)
            if value is None:
                item["status"] = "no_computed_value"
            elif isinstance(value, SDValueTexture):
                texture = value.get()
                if texture is None:
                    item["status"] = "no_texture"
                else:
                    size = texture.getSize()
                    item.update({"kind": "texture", "width": int(size.x),
                                 "height": int(size.y), "pixel_format": str(texture.getPixelFormat())})
                    image = QtForPythonUIMgrWrapper.convertSDTextureToQImage(texture)
                    if image.isNull():
                        item["status"] = "image_conversion_failed"
                    else:
                        thumbnail = image.scaled(512, 512, Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation)
                        target_dir = Path(tempfile.gettempdir()) / "dsl_preview_probe"
                        target_dir.mkdir(parents=True, exist_ok=True)
                        target_file = target_dir / f"{int(time.time() * 1000)}_{len(outputs)}.png"
                        if not thumbnail.save(str(target_file), "PNG"):
                            item["status"] = "png_save_failed"
                        else:
                            item.update({"status": "ok", "thumbnail": str(target_file)})
            else:
                item.update({"kind": _class_name(value), "value": _plain_value(value),
                             "status": "ok"})
        except Exception as error:
            item.update({"status": "read_failed", "error": f"{type(error).__name__}: {error}"})
        outputs.append(item)
    disconnected = not graph_output_count or not any(
        item.get("connection_count", 0) for item in outputs
    )
    return {"status": "ok", "host_path": host_path,
            "host_node": _node_text(host_node), "compute_ms": compute_ms,
            "graph_output_count": graph_output_count,
            "freshness": (
                "node_value_may_be_cached; use View in 2D View to force this isolated node"
                if disconnected else "graph_compute_requested; verify output ancestry"
            ),
            "package_modified_before": modified_before,
            "package_modified_after": package.isModified(),
            "outputs": outputs, "warnings": warnings}


if __name__ == "__main__":
    try:
        report = probe()
    except Exception as error:
        report = {
            "status": "probe_failed", "error": f"{type(error).__name__}: {error}"
        }
    report["captured_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    report_dir = Path(tempfile.gettempdir()) / "dsl_preview_probe"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_file = report_dir / "latest.json"
    report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[DSL Preview Probe] " + str(report_file))
    print(json.dumps(report, ensure_ascii=False, indent=2))
