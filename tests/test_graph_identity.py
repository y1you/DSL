"""Regression: fresh handles, shared backing graph, A/B/A and cloned frames."""

import copy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "designer_plugin/DSL"))
from DSL.graph_identity import GraphIdentityError, GraphIdentityRegistry, read_key, TITLE, PREFIX
from DSL.source_storage import FRAME_TITLE, _PAYLOAD_PREFIX, save_source
from DSL.designer_api import DesignerApi


class Frame:
    def __init__(self, state):
        self.state = state

    def getTitle(self): return self.state.get("title", "")
    def setTitle(self, value): self.state["title"] = value
    def getDescription(self): return self.state.get("description", "")
    def setDescription(self, value): self.state["description"] = value

    @staticmethod
    def sNew(graph):
        state = {}
        graph.state.append(state)
        return Frame(state)


class Graph:
    next_handle = 0

    def __init__(self, state):
        Graph.next_handle += 1
        self.mHandle = Graph.next_handle
        self.state = state

    def getGraphObjects(self): return [Frame(state) for state in self.state]
    def deleteGraphObject(self, frame): self.state.remove(frame.state)
    def getIdentifier(self): return ""
    def getUrl(self): return ""


class GraphIdentityTests(unittest.TestCase):
    def setUp(self):
        self.api = SimpleNamespace(SDGraphObjectFrame=Frame)
        self.registry = GraphIdentityRegistry(self.api)

    def test_repeated_clicks_and_a_b_a_with_fresh_handles_and_no_nodes(self):
        first, second = [], []
        keys = [self.registry.ensure(Graph(state)) for state in (first, first, second, first, second, first)]
        self.assertEqual(keys, [keys[0], keys[0], keys[2], keys[0], keys[2], keys[0]])
        self.assertNotEqual(keys[0], keys[2])
        self.assertEqual((len(first), len(second)), (1, 1))
        self.assertEqual(first[0]["title"], FRAME_TITLE)

    def test_migrates_legacy_frame_in_place(self):
        token = "4b1ceadf-4a40-4a46-8ddf-56b61d2b3a63"
        state = [{"title": TITLE, "description": PREFIX + token}]
        self.assertEqual(self.registry.ensure(Graph(state)), "marker:" + token)
        self.assertEqual(len(state), 1)
        self.assertEqual(state[0]["title"], FRAME_TITLE)

    def test_migration_preserves_source_ir_history_and_unrelated_frames(self):
        token = "4b1ceadf-4a40-4a46-8ddf-56b61d2b3a63"
        payload = {"source": "return 0.4;", "last_graph_ir": {"nodes": []},
                   "agent_history": [{"role": "user", "content": "wood"}]}
        state = [{"title": TITLE, "description": PREFIX + token},
                 {"title": FRAME_TITLE, "description": _PAYLOAD_PREFIX + json.dumps(payload)},
                 {"title": "User frame", "description": "keep"}]
        key = self.registry.ensure(Graph(state))
        self.assertEqual(key, "marker:" + token)
        self.assertEqual(len(state), 2)
        self.registry.ensure(Graph(state))  # Includes the temporary identity write/read.
        result = json.loads(state[0]["description"][len(_PAYLOAD_PREFIX):])
        self.assertEqual(result, {**payload, "graph_identity": token})
        self.assertEqual(state[1], {"title": "User frame", "description": "keep"})

    def test_saving_source_keeps_identity_even_when_native_decoder_filters_it(self):
        from unittest.mock import patch
        state = []
        graph = Graph(state)
        key = self.registry.ensure(graph)
        with patch("DSL.source_storage.native_decode_persisted_state", return_value={"source": "old"}):
            save_source(self.api, graph, "return 0.6;")
        self.assertEqual(read_key(Graph(state)), key)
        self.assertEqual(self.registry.ensure(Graph(state)), key)
        self.assertEqual(json.loads(state[0]["description"][len(_PAYLOAD_PREFIX):])["source"], "return 0.6;")

    def test_invalid_source_frame_is_not_overwritten_or_deleted(self):
        state = [{"title": FRAME_TITLE, "description": _PAYLOAD_PREFIX + "broken"}]
        original = copy.deepcopy(state)
        with self.assertRaises(GraphIdentityError):
            self.registry.ensure(Graph(state))
        self.assertEqual(state, original)

    def test_copied_graph_gets_its_own_identity_without_changing_original(self):
        first = []
        first_key = self.registry.ensure(Graph(first))
        clone = copy.deepcopy(first)
        clone_key = self.registry.ensure(Graph(clone))
        self.assertNotEqual(clone_key, first_key)
        self.assertEqual(read_key(Graph(first)), first_key)
        self.assertEqual(self.registry.ensure(Graph(clone)), clone_key)
        self.assertEqual(self.registry.ensure(Graph(first)), first_key)

    def test_deleted_marker_recovers_existing_tab_key(self):
        state = []
        key = self.registry.ensure(Graph(state))
        state.clear()
        self.assertEqual(self.registry.ensure(Graph(state)), key)

    def test_read_only_lookup_does_not_create_marker(self):
        state = []
        self.assertIsNone(read_key(Graph(state)))
        self.assertEqual(state, [])

    def test_editor_and_read_only_api_use_the_same_key(self):
        api = DesignerApi(SimpleNamespace(api=self.api), None, None)
        state = []
        key = api.ensure_editor_graph_key(Graph(state))
        self.assertEqual(api.graph_key(Graph(state)), key)

    def test_read_failure_blocks_identity_instead_of_using_new_handle(self):
        class Unreadable(Graph):
            def getGraphObjects(self): raise RuntimeError("invalid handle")
        with self.assertRaisesRegex(GraphIdentityError, "invalid handle"):
            self.registry.ensure(Unreadable([]))

    def test_expired_cached_wrapper_does_not_merge_or_duplicate_tab(self):
        state = []
        old = Graph(state)
        key = self.registry.ensure(old)
        old.getGraphObjects = lambda: (_ for _ in ()).throw(RuntimeError("expired"))
        with self.assertRaisesRegex(GraphIdentityError, "旧图引用"):
            self.registry.ensure(Graph(state))
        self.assertEqual(read_key(Graph(state)), key)


if __name__ == "__main__":
    unittest.main()
