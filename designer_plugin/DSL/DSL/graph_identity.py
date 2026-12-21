"""Graph identity independent of Designer's transient API handles.

Only explicit editor opening calls ensure(); read_key() never mutates a graph.
All callers must run on Designer's main thread.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

from .source_storage import FRAME_TITLE, _PAYLOAD_PREFIX, _FRAME_POSITION, _FRAME_SIZE

TITLE = "DSL Graph Identity (managed)"
PREFIX = "DSL_GRAPH_ID_V1:"
IDENTITY_FIELD = "graph_identity"


class GraphIdentityError(RuntimeError):
    pass


def _marker(graph: Any) -> tuple[Any, str] | None:
    matches = []
    legacy = []
    for item in graph.getGraphObjects() or ():
        # Graph pins/comments do not expose a frame title.
        if not callable(getattr(item, "getTitle", None)):
            continue
        title = item.getTitle()
        if title not in (TITLE, FRAME_TITLE):
            continue
        description = item.getDescription()
        if title == FRAME_TITLE:
            if not isinstance(description, str) or not description.startswith(_PAYLOAD_PREFIX):
                continue
            raw = _source_payload(item).get(IDENTITY_FIELD)
            if raw is None:
                continue
        else:
            if not isinstance(description, str) or not description.startswith(PREFIX):
                raise GraphIdentityError("DSL 图身份标记已损坏。")
            raw = description[len(PREFIX):]
        try:
            value = str(UUID(str(raw)))
        except (ValueError, TypeError) as error:
            raise GraphIdentityError("DSL 图身份标记 UUID 无效。") from error
        (matches if title == FRAME_TITLE else legacy).append((item, value))
    if len(matches) > 1 or len(legacy) > 1:
        raise GraphIdentityError("图中存在多个 DSL 身份标记，无法唯一识别目标图。")
    if matches and legacy and matches[0][1] != legacy[0][1]:
        raise GraphIdentityError("源码 Frame 与旧身份 Frame 的 UUID 冲突，已停止迁移。")
    matches = matches or legacy
    return matches[0] if matches else None


def _source_payload(frame: Any) -> dict[str, Any]:
    try:
        payload = json.loads(frame.getDescription()[len(_PAYLOAD_PREFIX):])
        if isinstance(payload, dict):
            return payload
    except (ValueError, TypeError):
        pass
    raise GraphIdentityError("DSL Source Frame 数据无效，不能覆盖现有内容。")


def _write_identity(frame: Any, token: str) -> None:
    payload = _source_payload(frame)
    payload[IDENTITY_FIELD] = token
    frame.setDescription(_PAYLOAD_PREFIX + json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def _prepare_source_frame(api: Any, graph: Any, marker: tuple[Any, str] | None) -> Any:
    frames = [item for item in graph.getGraphObjects() or ()
              if callable(getattr(item, "getTitle", None)) and item.getTitle() == FRAME_TITLE]
    if len(frames) > 1:
        raise GraphIdentityError("存在多个 DSL Source Frame，已停止身份迁移。")
    legacy = marker[0] if marker and marker[0].getTitle() == TITLE else None
    if frames:
        frame = frames[0]
        _source_payload(frame)  # Validate before any mutation.
    elif legacy is not None:
        # Reuse the old frame itself rather than creating a second frame.
        frame = legacy
        frame.setDescription(_PAYLOAD_PREFIX + json.dumps({IDENTITY_FIELD: marker[1]}))
        frame.setTitle(FRAME_TITLE)
        legacy = None
    else:
        frame = api.SDGraphObjectFrame.sNew(graph)
        frame.setTitle(FRAME_TITLE)
        frame.setDescription(_PAYLOAD_PREFIX + "{}")
    if marker:
        _write_identity(frame, marker[1])
        if read_key(graph) != "marker:" + marker[1]:
            raise GraphIdentityError("身份迁移读回失败，保留旧 Frame。")
    # Remove only the recognized old marker, after the source marker is durable.
    old_frames = [item for item in graph.getGraphObjects() or ()
                  if callable(getattr(item, "getTitle", None)) and item.getTitle() == TITLE]
    for old in old_frames:
        graph.deleteGraphObject(old)
    if not frames:
        base = getattr(api, "sdbasetypes", api)
        try:
            frame.setPosition(base.float2(*_FRAME_POSITION))
            frame.setSize(base.float2(*_FRAME_SIZE))
        except (AttributeError, TypeError):
            pass
    return frame


def read_key(graph: Any) -> str | None:
    marker = _marker(graph)
    return "marker:" + marker[1] if marker else None


class GraphIdentityRegistry:
    def __init__(self, api: Any) -> None:
        self._api = api
        self._graphs: dict[str, Any] = {}

    def ensure(self, graph: Any) -> str:
        """Resolve shared wrappers and copied markers by observable read-back.

        A copied graph also copies its UUID. Temporarily change the candidate's
        marker and read the previous graph reference: only the *same graph*
        observes the change. Restore the UUID for that graph, or keep a fresh
        UUID for a copy. No handle equality or node-content comparison is used.
        """
        try:
            marker = _marker(graph)
            original = marker[1] if marker else None
            frame = _prepare_source_frame(self._api, graph, marker)
            candidate_key = "marker:" + original if original else None
            candidates = (
                {candidate_key: self._graphs[candidate_key]}
                if candidate_key in self._graphs else (self._graphs if not original else {})
            )
            token = str(uuid4())
            selected_key = candidate_key or "marker:" + token
            if candidates:
                _write_identity(frame, token)
                try:
                    for previous_key, previous_graph in candidates.items():
                        if read_key(previous_graph) == "marker:" + token:
                            selected_key = previous_key
                            break
                    else:
                        selected_key = "marker:" + token
                except Exception:
                    # An expired reference is not evidence of a different graph.
                    _write_identity(frame, original or token)
                    raise GraphIdentityError("旧图引用无法读取，请关闭 DSL 编辑器并重新加载插件后再试。")
            _write_identity(frame, selected_key.removeprefix("marker:"))
            if read_key(graph) != selected_key:
                raise GraphIdentityError("Designer 未保留 DSL 图身份标记；已停止新增标签。")
            self._graphs[selected_key] = graph
            return selected_key
        except GraphIdentityError:
            raise
        except Exception as error:
            raise GraphIdentityError(f"无法读取或写入 DSL 图身份标记：{error}") from error
