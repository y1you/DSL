"""Dump a Designer DSL graph layout report.

Run this file with Designer's embedded Python while a DSL function graph is
active. It writes a JSON report next to the script and prints the same path.
The script intentionally uses only the public objects already used by the
plugin; it does not mutate the graph.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any


from .source_storage import FRAME_TITLE, _PAYLOAD_PREFIX, load_state


MARKER_RE = re.compile(r"DSL generated node origin=(\-?\d+)(?: line=(\d+) column=(\d+))?")
NODE_GAP_X = 300.0
NODE_GAP_Y = 300.0
EDGE_MIN_DX = 100.0


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _coordinates(value: Any) -> tuple[float, float] | None:
    """Read Designer vectors and host-test tuple-like values."""
    for x_value, y_value in (
        (getattr(value, "x", None), getattr(value, "y", None)),
        (getattr(value, "getX", lambda: None)(), getattr(value, "getY", lambda: None)()),
    ):
        x = _number(x_value)
        y = _number(y_value)
        if x is not None and y is not None:
            return (x, y)
    components = getattr(value, "components", None)
    if components is not None:
        try:
            x = _number(components[0])
            y = _number(components[1])
            if x is not None and y is not None:
                return (x, y)
        except (IndexError, KeyError, TypeError):
            pass
    try:
        x = _number(value[0])
        y = _number(value[1])
        return (x, y) if x is not None and y is not None else None
    except (IndexError, KeyError, TypeError):
        return None


def _position(node: Any) -> tuple[float, float] | None:
    try:
        position = node.getPosition()
        return _coordinates(position)
    except BaseException:
        pass
    try:
        position = getattr(node, "position")
        return _coordinates(position)
    except BaseException:
        return None


def _position_error(node: Any) -> str:
    try:
        node.getPosition()
    except BaseException as error:
        return f"getPosition failed: {type(error).__name__}: {error}"
    return "position object did not expose numeric x/y or components[0:2]"


def _stored_position(node_map: dict[str, Any], identifier: str | None) -> tuple[float, float] | None:
    entry = node_map.get(identifier or "")
    if not isinstance(entry, dict):
        return None
    position = entry.get("position")
    if not isinstance(position, dict):
        return None
    x = _number(position.get("x"))
    y = _number(position.get("y"))
    return (x, y) if x is not None and y is not None else None


def _marker(node: Any) -> str:
    try:
        value = node.getAnnotationPropertyValueFromId("SGID")
        if value is not None:
            text = str(value.get() or "")
            if "DSL generated node" in text:
                return text
    except BaseException:
        pass
    try:
        return str(node.getDescription() or "")
    except BaseException:
        return ""


def _identifier(node: Any) -> str | None:
    try:
        value = node.getIdentifier()
        return str(value) if value is not None else None
    except BaseException:
        return None


def _definition(node: Any) -> str:
    try:
        definition = node.getDefinition()
        return str(definition.getId()) if definition is not None else ""
    except BaseException:
        return ""


def _value_text(value: Any) -> str | None:
    try:
        raw = value.get() if hasattr(value, "get") else value
        return str(raw) if raw is not None else None
    except BaseException:
        return None


def _input_properties(node: Any) -> list[dict[str, Any]]:
    """Enumerate the actual input properties exposed by Designer's definition."""
    try:
        from sd.api.sdproperty import SDPropertyCategory  # type: ignore[import-not-found]
        definition = node.getDefinition()
        properties = definition.getProperties(SDPropertyCategory.Input)
    except BaseException as error:
        return [{"error": f"property enumeration failed: {type(error).__name__}: {error}"}]
    result = []
    for prop in properties:
        try:
            prop_id = str(prop.getId())
            value = node.getInputPropertyValueFromId(prop_id)
            prop_type = prop.getType()
            result.append(
                {
                    "id": prop_id,
                    "label": str(prop.getLabel() or ""),
                    "type": str(prop_type.getId()) if hasattr(prop_type, "getId") else str(prop_type),
                    "value": _value_text(value),
                }
            )
        except BaseException as error:
            result.append({"error": f"property read failed: {type(error).__name__}: {error}"})
    return result


def _graph_output(graph: Any) -> dict[str, Any] | None:
    try:
        node = graph.getOutputNode()
    except BaseException as error:
        return {"error": f"getOutputNode failed: {type(error).__name__}: {error}"}
    if node is None:
        return None
    return {"identifier": _identifier(node), "definition": _definition(node)}


def _graph_input_properties(graph: Any) -> list[dict[str, Any]]:
    """Report graph-level input properties without mutating the graph."""
    try:
        from sd.api.sdproperty import SDPropertyCategory  # type: ignore[import-not-found]
        properties = graph.getProperties(SDPropertyCategory.Input)
    except BaseException as error:
        return [{"error": f"graph input enumeration failed: {type(error).__name__}: {error}"}]
    result = []
    for prop in properties:
        try:
            prop_id = str(prop.getId())
            value = graph.getPropertyValue(prop)
            result.append(
                {
                    "id": prop_id,
                    "label": str(prop.getLabel() or ""),
                    "type": str(prop.getType()),
                    "value": _value_text(value),
                }
            )
        except BaseException as error:
            result.append({"error": f"graph input read failed: {type(error).__name__}: {error}"})
    return result


def _frame_report(graph: Any) -> list[dict[str, Any]]:
    result = []
    try:
        objects = graph.getGraphObjects()
    except BaseException:
        return result
    for graph_object in objects:
        try:
            title = str(graph_object.getTitle() or "")
            description = str(graph_object.getDescription() or "")
            if title != FRAME_TITLE and not description.startswith(_PAYLOAD_PREFIX):
                continue
            position = graph_object.getPosition()
            size = graph_object.getSize()
            result.append(
                {
                    "title": title,
                    "managed": description.startswith(_PAYLOAD_PREFIX),
                    "position": {"x": _number(position.x), "y": _number(position.y)},
                    "size": {"x": _number(size.x), "y": _number(size.y)},
                }
            )
        except BaseException:
            continue
    return result


def _location(marker: str, node_map: dict[str, Any], identifier: str | None) -> dict[str, int] | None:
    mapped = node_map.get(identifier or "")
    if isinstance(mapped, dict) and "line" in mapped and "column" in mapped:
        return {"line": int(mapped["line"]), "column": int(mapped["column"])}
    match = MARKER_RE.search(marker)
    if match is None or match.group(2) is None:
        return None
    return {"line": int(match.group(2)), "column": int(match.group(3))}


def _edge_crossings(nodes: dict[int, dict[str, Any]], ir_nodes: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    edges = []
    for target_id, ir_node in ir_nodes.items():
        target = nodes.get(target_id)
        if target is None:
            continue
        for input_id in ir_node.get("inputs", ()):
            source = nodes.get(input_id)
            if source is None:
                continue
            edges.append((input_id, target_id, source["position"], target["position"]))
    crossings = []
    for index, first in enumerate(edges):
        a_source, a_target, a1, a2 = first
        for b_source, b_target, b1, b2 in edges[index + 1 :]:
            if len({a_source, a_target, b_source, b_target}) < 4:
                continue
            if abs(a1[0] - b1[0]) < 1 or abs(a2[0] - b2[0]) < 1:
                continue
            if max(a1[0], a2[0]) >= min(b1[0], b2[0]) and max(b1[0], b2[0]) >= min(a1[0], a2[0]):
                continue
            if (a1[1] - b1[1]) * (a2[1] - b2[1]) < 0:
                crossings.append({"edge_a": [a_source, a_target], "edge_b": [b_source, b_target]})
    return crossings


def _port_order_violations(
    nodes: dict[int, dict[str, Any]], ir_nodes: dict[int, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Find multi-input IR nodes whose source rows are reversed."""
    result = []
    for target_id, ir_node in ir_nodes.items():
        inputs = list(ir_node.get("inputs", ()))
        if len(inputs) < 2 or target_id not in nodes or any(source not in nodes for source in inputs):
            continue
        source_rows = [nodes[source]["position"][1] for source in inputs]
        for index, row in enumerate(source_rows[:-1]):
            if row > source_rows[index + 1]:
                result.append(
                    {
                        "target": target_id,
                        "kind": ir_node.get("kind"),
                        "inputs": inputs,
                        "source_rows": source_rows,
                    }
                )
                break
    return result


def _horizontal_chain_deviations(
    nodes: dict[int, dict[str, Any]], ir_nodes: dict[int, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Report visible drift in unbranched one-input chains."""
    consumers: dict[int, int] = {}
    for ir_node in ir_nodes.values():
        for source_id in ir_node.get("inputs", ()):
            consumers[source_id] = consumers.get(source_id, 0) + 1
    result = []
    for target_id, ir_node in ir_nodes.items():
        inputs = list(ir_node.get("inputs", ()))
        if len(inputs) != 1 or target_id not in nodes or inputs[0] not in nodes:
            continue
        source_id = inputs[0]
        if consumers.get(source_id) != 1:
            continue
        delta_y = nodes[target_id]["position"][1] - nodes[source_id]["position"][1]
        if abs(delta_y) > 1.0:
            result.append({"source": source_id, "target": target_id, "dy": delta_y})
    return result


def build_report(graph: Any) -> dict[str, Any]:
    try:
        state = load_state(graph)
    except BaseException:
        state = {}
    graph_ir_value = state.get("last_graph_ir")
    graph_ir: dict[str, Any] = graph_ir_value if isinstance(graph_ir_value, dict) else {}
    node_map_value = state.get("node_map")
    node_map: dict[str, Any] = node_map_value if isinstance(node_map_value, dict) else {}
    ir_nodes = {int(node["id"]): node for node in graph_ir.get("nodes", ()) if isinstance(node, dict) and "id" in node}
    nodes: dict[str, dict[str, Any]] = {}
    origin_nodes: dict[int, list[dict[str, Any]]] = {}
    markerless_nodes = 0
    mapped_nodes = 0
    position_read_failures = 0
    default_position_nodes = 0
    try:
        graph_nodes = graph.getNodes()
    except BaseException:
        graph_nodes = ()
    for node in graph_nodes:
        marker = _marker(node)
        generated = "DSL generated node" in marker
        identifier = _identifier(node)
        mapped = identifier is not None and identifier in node_map
        generated = generated or mapped
        if mapped:
            mapped_nodes += 1
        if not generated:
            markerless_nodes += 1
        position = _position(node)
        position_source = "live_api"
        if position is None:
            position = _stored_position(node_map, identifier)
            position_source = "stored_layout"
            if position is None:
                position_read_failures += 1
        default_position = position == (0.0, 0.0) and not generated
        if default_position:
            default_position_nodes += 1
        match = MARKER_RE.search(marker) if "DSL generated node" in marker else None
        origin = int(match.group(1)) if match else None
        record = {
            "origin": origin,
            "identifier": identifier,
            "definition": _definition(node),
            "marker": marker,
            "location": _location(marker, node_map, identifier),
            "position": position,
            "position_source": position_source,
            "generated": generated,
            "default_position": default_position,
            "expected_position": _stored_position(node_map, identifier),
            "input_properties": _input_properties(node) if _definition(node).startswith("sbs::function::get_") else [],
        }
        expected = record["expected_position"]
        if expected is not None and position is not None:
            record["position_delta"] = [position[0] - expected[0], position[1] - expected[1]]
        if position is None:
            record["position_error"] = _position_error(node)
            position_read_failures += 1
        key = identifier or f"graph-node:{len(nodes)}"
        nodes[key] = record
        if origin is not None:
            origin_nodes.setdefault(origin, []).append(record)

    overlaps = []
    node_values = [node for node in nodes.values() if node["position"] is not None]
    for index, first in enumerate(node_values):
        for second in node_values[index + 1 :]:
            dx = abs(first["position"][0] - second["position"][0])
            dy = abs(first["position"][1] - second["position"][1])
            if dx < NODE_GAP_X and dy < NODE_GAP_Y:
                overlaps.append(
                    {
                        "a": {
                            "origin": first["origin"],
                            "identifier": first["identifier"],
                            "definition": first["definition"],
                            "position": first["position"],
                        },
                        "b": {
                            "origin": second["origin"],
                            "identifier": second["identifier"],
                            "definition": second["definition"],
                            "position": second["position"],
                        },
                        "dx": dx,
                        "dy": dy,
                    }
                )

    backward = []
    representative_nodes = {
        origin: next((record for record in records if record["position"] is not None), records[0])
        for origin, records in origin_nodes.items()
    }
    representative_nodes = {
        origin: record for origin, record in representative_nodes.items() if record["position"] is not None
    }
    for target_id, ir_node in ir_nodes.items():
        if target_id not in representative_nodes:
            continue
        for source_id in ir_node.get("inputs", ()):
            if source_id not in representative_nodes:
                continue
            dx = representative_nodes[target_id]["position"][0] - representative_nodes[source_id]["position"][0]
            if dx < EDGE_MIN_DX:
                backward.append({"source": source_id, "target": target_id, "dx": dx})

    columns: dict[str, list[str | None]] = {}
    for node in node_values:
        columns.setdefault(str(round(node["position"][0], 3)), []).append(node["identifier"])
    for identifiers in columns.values():
        identifiers.sort(key=lambda identifier: next(
            node["position"][1] for node in node_values if node["identifier"] == identifier
        ))

    representative_edges = {
        origin: record for origin, record in representative_nodes.items()
    }
    crossings = _edge_crossings(representative_edges, ir_nodes)
    port_order = _port_order_violations(representative_edges, ir_nodes)
    horizontal_deviations = _horizontal_chain_deviations(representative_edges, ir_nodes)

    return {
        "tool": "DSL graph layout debug",
        "version": 1,
        "graph_ir_nodes": len(ir_nodes),
        "graph_nodes": len(nodes),
        "created_nodes": sum(node["generated"] for node in nodes.values()),
        "position_bounds": {
            "min_x": min((node["position"][0] for node in node_values), default=None),
            "max_x": max((node["position"][0] for node in node_values), default=None),
            "min_y": min((node["position"][1] for node in node_values), default=None),
            "max_y": max((node["position"][1] for node in node_values), default=None),
        },
        "frames": _frame_report(graph),
        "graph_output": _graph_output(graph),
        "graph_input_properties": _graph_input_properties(graph),
        "columns": columns,
        "nodes": sorted(
            node_values,
            key=lambda node: (
                node["position"][0],
                node["position"][1],
                node["origin"] if node["origin"] is not None else -1,
            ),
        ),
        "nodes_without_position": [
            node for node in nodes.values() if node["position"] is None
        ],
        "origin_groups": {
            str(origin): [node["identifier"] for node in records]
            for origin, records in sorted(origin_nodes.items())
            if len(records) > 1
        },
        "edges": [
            {"source": source, "target": target}
            for target, ir_node in ir_nodes.items()
            for source in ir_node.get("inputs", ())
            if source in representative_edges and target in representative_edges
        ],
        "suspected_overlaps": overlaps,
        "backward_edges": backward,
        "edge_crossing_candidates": crossings,
        "port_order_violations": port_order,
        "horizontal_chain_deviations": horizontal_deviations,
        "quality": {
            "overlaps": len(overlaps),
            "backward_edges": len(backward),
            "edge_crossings": len(crossings),
            "port_order_violations": len(port_order),
            "horizontal_chain_deviations": len(horizontal_deviations),
        },
        "state_keys": sorted(state),
        "warnings": [
            warning
            for warning in (
                "No managed DSL frame or last_graph_ir found." if not ir_nodes else "",
                "No marked or mapped DSL nodes found in the current graph." if not origin_nodes and not mapped_nodes else "",
                f"{markerless_nodes} non-DSL graph nodes included." if markerless_nodes else "",
                f"{position_read_failures} marked nodes have no readable or stored position." if position_read_failures else "",
                f"{default_position_nodes} unmarked nodes are at the default position (0, 0)." if default_position_nodes else "",
                "Some IR nodes have no created Designer node." if set(ir_nodes) - set(representative_nodes) else "",
            )
            if warning
        ],
    }


def write_report(graph: Any, output: Path) -> dict[str, Any]:
    """Build and persist a report without modifying the Designer graph."""
    report = build_report(graph)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    import sd  # type: ignore

    application = sd.getContext().getSDApplication()
    graph = application.getUIMgr().getCurrentGraph()
    output = Path(__file__).with_name("dsl_graph_layout_debug.json")
    report = write_report(graph, output)
    print(json.dumps({
        "report": str(output),
        "created_nodes": report["created_nodes"],
        "overlaps": len(report["suspected_overlaps"]),
        "backward_edges": len(report["backward_edges"]),
        "crossing_candidates": len(report["edge_crossing_candidates"]),
        "position_bounds": report["position_bounds"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
