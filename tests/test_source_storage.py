"""Tests for graph-scoped DSL source persistence."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL" / "DSL"))

from source_storage import (  # noqa: E402
    FRAME_TITLE,
    _FRAME_POSITION,
    load_source,
    load_state,
    save_node_map,
    save_source,
)


class _Frame:
    def __init__(self, title: str = "", description: str = "") -> None:
        self.title = title
        self.description = description

    def getTitle(self) -> str:
        return self.title

    def setTitle(self, title: str) -> None:
        self.title = title

    def getDescription(self) -> str:
        return self.description

    def setDescription(self, description: str) -> None:
        self.description = description

    def setPosition(self, position: object) -> None:
        self.position = position

    def setSize(self, size: object) -> None:
        self.size = size


class _Graph:
    def __init__(self, objects: list[object] | None = None) -> None:
        self.objects = objects or []
        self._nodes: list[object] = []

    def getNodes(self) -> list[object]:
        return list(self._nodes)

    def getGraphObjects(self) -> list[object]:
        return self.objects

    def deleteGraphObject(self, graph_object: object) -> None:
        self.objects.remove(graph_object)


class _FrameFactory:
    @staticmethod
    def sNew(graph: _Graph) -> _Frame:
        frame = _Frame()
        graph.objects.append(frame)
        return frame


class _Vector:
    def __init__(self, *components: float) -> None:
        self.components = components


class _Api:
    SDGraphObjectFrame = _FrameFactory
    float2 = _Vector
    sdbasetypes = type("_BaseTypes", (), {"float2": _Vector})


class SourceStorageTests(unittest.TestCase):
    def test_creates_and_restores_the_plugin_owned_frame(self) -> None:
        graph = _Graph([_Frame("User Frame", "keep")])
        source = 'float value = 0.5;\nreturn value;\n'

        save_source(_Api(), graph, source)

        self.assertEqual(load_source(graph), source)
        self.assertEqual(len(graph.objects), 2)
        self.assertEqual(graph.objects[0].getDescription(), "keep")
        self.assertEqual(graph.objects[1].getTitle(), FRAME_TITLE)
        self.assertEqual(graph.objects[1].position.components, _FRAME_POSITION)
        self.assertLess(_FRAME_POSITION[0], 0)

    def test_updates_the_existing_plugin_frame_without_creating_duplicates(self) -> None:
        graph = _Graph()
        save_source(_Api(), graph, "return 0.5;")
        save_source(_Api(), graph, "return 1.0;")

        self.assertEqual(len(graph.objects), 1)
        self.assertEqual(load_source(graph), "return 1.0;")

    def test_invalid_or_unrelated_frames_are_not_loaded(self) -> None:
        graph = _Graph([_Frame(FRAME_TITLE, "not a DSL payload")])
        self.assertIsNone(load_source(graph))

    def test_removes_only_duplicate_managed_frames(self) -> None:
        first = _Frame(FRAME_TITLE, 'DSL_SOURCE_V1:{"source":"return 0.5;"}')
        duplicate = _Frame(FRAME_TITLE, 'DSL_SOURCE_V1:{"source":"return 1.0;"}')
        user_frame = _Frame(FRAME_TITLE, "user-authored content")
        graph = _Graph([first, duplicate, user_frame])

        save_source(_Api(), graph, "return 0.75;")

        self.assertEqual(len(graph.objects), 2)
        self.assertIn(first, graph.objects)
        self.assertIn(user_frame, graph.objects)
        self.assertEqual(load_source(graph), "return 0.75;")

    def test_load_skips_an_invalid_managed_duplicate(self) -> None:
        invalid = _Frame(FRAME_TITLE, "DSL_SOURCE_V1:not-json")
        valid = _Frame(FRAME_TITLE, 'DSL_SOURCE_V1:{"source":"return 0.5;"}')
        graph = _Graph([invalid, valid])

        self.assertEqual(load_source(graph), "return 0.5;")

    def test_persists_last_successful_source_and_graph_ir(self) -> None:
        graph = _Graph()
        graph_ir = {"output": 1, "nodes": [{"id": 0, "kind": "Constant"}]}

        save_source(
            _Api(),
            graph,
            "return value;",
            last_successful_source="return 0.5;",
            graph_ir=graph_ir,
        )

        self.assertEqual(
            load_state(graph),
            {
                "source": "return value;",
                "last_successful_source": "return 0.5;",
                "last_graph_ir": graph_ir,
            },
        )

    def test_persists_visible_agent_session_without_reasoning(self) -> None:
        graph = _Graph()
        session = [
            {"role": "You", "content": "Adjust the normal.", "style": "user"},
            {"role": "Agent", "content": "Updated the DSL.", "style": "agent"},
        ]
        history = [
            {"role": "user", "content": "Adjust the normal."},
            {"role": "assistant", "content": "Updated the DSL."},
        ]

        save_source(
            _Api(),
            graph,
            "return value;",
            state_update={"agent_session": session, "agent_history": history},
        )

        self.assertEqual(load_state(graph)["agent_session"], session)
        self.assertEqual(load_state(graph)["agent_history"], history)
        self.assertNotIn("reasoning", json.dumps(load_state(graph)["agent_session"]))

    def test_node_map_roundtrip_drops_dead_identifiers(self) -> None:
        graph = _Graph()

        class _LiveNode:
            def getIdentifier(self) -> str:
                return "live-node"

        graph._nodes.append(_LiveNode())
        save_source(_Api(), graph, "return 0.5;")
        save_node_map(
            _Api(),
            graph,
            {
                "live-node": {"origin": 0, "line": 3, "column": 7},
                "removed-node": {"origin": 1, "line": 4, "column": 1},
            },
        )

        state = load_state(graph)

        self.assertEqual(state["source"], "return 0.5;")
        self.assertEqual(
            state["node_map"],
            {"live-node": {"origin": 0, "line": 3, "column": 7}},
        )
