"""Graph-scoped DSL source storage backed by a dedicated Designer Frame."""

from __future__ import annotations

import json
from typing import Any

try:
    from .compiler import native_decode_persisted_state
except ImportError:
    try:
        from compiler import native_decode_persisted_state
    except ImportError:
        native_decode_persisted_state = None


FRAME_TITLE = "DSL Source (managed)"
_PAYLOAD_PREFIX = "DSL_SOURCE_V1:"
_FRAME_POSITION = (-1300.0, -800.0)
_FRAME_SIZE = (900.0, 1200.0)


def load_source(graph: Any) -> str | None:
    """Read the current DSL source from the plugin-owned Frame."""
    return load_state(graph).get("source")


def load_state(graph: Any) -> dict[str, Any]:
    """Read persisted editor state, accepting older source-only payloads."""
    for frame in _managed_frames(graph):
        state = _decode_state(frame.getDescription())
        if state is not None:
            return state
    return {}


def load_node_map(graph: Any) -> dict[str, dict[str, Any]]:
    """Read the identifier-to-source-location map of generated nodes."""
    return load_state(graph).get("node_map") or {}


def save_node_map(api: Any, graph: Any, node_map: dict[str, dict[str, Any]]) -> None:
    """Merge generated-node tracking entries into the plugin-owned Frame."""
    merged = dict(load_node_map(graph))
    merged.update(node_map)
    live_identifiers = set()
    for node in graph.getNodes():
        try:
            identifier = node.getIdentifier()
        except BaseException:
            continue
        if identifier is not None:
            live_identifiers.add(str(identifier))
    state_update = {"node_map": {key: value for key, value in merged.items() if key in live_identifiers}}
    save_source(api, graph, load_source(graph) or "", graph_ir=None, state_update=state_update)


def save_source(
    api: Any,
    graph: Any,
    source: str,
    *,
    last_successful_source: str | None = None,
    graph_ir: dict[str, Any] | None = None,
    state_update: dict[str, Any] | None = None,
) -> None:
    """Create/update the unique plugin-owned Frame without touching other Frames."""
    managed_frames = _managed_frames(graph)
    if managed_frames:
        frame = managed_frames[0]
    else:
        frame = api.SDGraphObjectFrame.sNew(graph)
        frame.setTitle(FRAME_TITLE)
    state = _decode_state(frame.getDescription()) or {}
    # UI identity metadata is independent of Rust's validated source schema.
    # Keep it when saving source, node maps, compiled IR or Agent history.
    try:
        identity = json.loads(frame.getDescription()[len(_PAYLOAD_PREFIX):]).get("graph_identity")
    except (ValueError, TypeError, AttributeError):
        identity = None
    if isinstance(identity, str):
        state["graph_identity"] = identity
    state["source"] = source
    if last_successful_source is not None:
        state["last_successful_source"] = last_successful_source
    if graph_ir is not None:
        state["last_graph_ir"] = graph_ir
    if state_update:
        state.update(state_update)
    payload = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    frame.setDescription(_PAYLOAD_PREFIX + payload)
    base_types = getattr(api, "sdbasetypes", api)
    try:
        frame.setPosition(base_types.float2(*_FRAME_POSITION))
    except BaseException:
        pass
    try:
        frame.setSize(base_types.float2(*_FRAME_SIZE))
    except BaseException:
        pass
    for duplicate in managed_frames[1:]:
        graph.deleteGraphObject(duplicate)


def _managed_frames(graph: Any) -> list[Any]:
    frames: list[Any] = []
    for graph_object in graph.getGraphObjects():
        try:
            description = graph_object.getDescription()
            if graph_object.getTitle() == FRAME_TITLE and isinstance(description, str) and description.startswith(_PAYLOAD_PREFIX):
                frames.append(graph_object)
        except BaseException:
            continue
    return frames


def _decode_state(description: Any) -> dict[str, Any] | None:
    if not isinstance(description, str) or not description.startswith(_PAYLOAD_PREFIX):
        return None
    if native_decode_persisted_state is None:
        return None
    native_state = native_decode_persisted_state(description)
    return native_state or None
