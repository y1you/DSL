"""Parameter API boundary: typed values, actual annotations, readback and rollback."""

from __future__ import annotations

import ctypes
import math
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "designer_plugin/DSL"))
from DSL.graph_parameters import GraphParameterError, GraphParameters, PARAMETER_TYPES, parameter_spec
from DSL.designer_api import DesignerApi
from DSL.mcp_service import DslMcpController, source_revision
from DSL.mcp_bridge import McpBridgeError


class Value:
    def __init__(self, kind, value): self.kind, self.value = kind, value
    def get(self): return self.value
    def getType(self): return SimpleNamespace(getId=lambda: self.kind)


class Property:
    def __init__(self, identifier, kind, readonly=False):
        self.identifier, self.kind, self.readonly = identifier, kind, readonly
    def getId(self): return self.identifier
    def getType(self): return SimpleNamespace(getId=lambda: self.kind)
    def isReadOnly(self): return self.readonly


def sdk_api():
    api = SimpleNamespace(SDPropertyCategory=SimpleNamespace(Input="input", Annotation="annotation"), sdbasetypes=SimpleNamespace())
    for kind in PARAMETER_TYPES:
        setattr(api, "SDType" + kind.capitalize(), SimpleNamespace(sNew=lambda k=kind: k))
        def new(value, k=kind):
            if k.startswith("float"):
                value = [ctypes.c_float(v).value for v in value] if isinstance(value, list) else ctypes.c_float(value).value
            return Value(k, value)
        setattr(api, "SDValue" + kind.capitalize(), SimpleNamespace(sNew=new))
        if kind[-1:] in ("2", "3", "4"):
            setattr(api.sdbasetypes, kind, lambda *v: list(v))
    return api


class ParameterGraph:
    def __init__(self, identifier="Parent"):
        self.identifier, self.props, self.values, self.annotations = identifier, {}, {}, {}
        self.extra_annotations = {"visible_if": "string", "label": "string", "group": "string"}
        self.fail_field = None
        self.ignore_field = None
        self.fail_delete = False
    def getIdentifier(self): return self.identifier
    def getUrl(self): return "pkg:///" + self.identifier
    def getProperties(self, category): return list(self.props.values())
    def getPropertyFromId(self, identifier, category): return self.props.get(identifier)
    def newProperty(self, identifier, kind, category):
        prop = Property(identifier, kind)
        self.props[identifier] = prop
        self.annotations[identifier] = {}
        return prop
    def getPropertyAnnotations(self, prop):
        types = dict(self.extra_annotations)
        if prop.kind.startswith(("int", "float")):
            types.update({"min": "int" if prop.kind.startswith("int") else "float", "max": "float", "step": "float", "clamp": "bool"})
        return [Property(name, kind) for name, kind in types.items()]
    def setPropertyAnnotationValueFromId(self, prop, name, value):
        if name == self.fail_field: raise RuntimeError("SDK rejected annotation")
        if name != self.ignore_field: self.annotations[prop.identifier][name] = value
    def getPropertyAnnotationValueFromId(self, prop, name): return self.annotations[prop.identifier].get(name)
    def setPropertyValue(self, prop, value): self.values[prop.identifier] = value
    def getPropertyValue(self, prop): return self.values.get(prop.identifier)
    def deleteProperty(self, prop):
        if self.fail_delete: raise RuntimeError("SDK could not remove parameter")
        self.props.pop(prop.identifier)
        self.values.pop(prop.identifier, None)
        self.annotations.pop(prop.identifier)


class GraphParameterTests(unittest.TestCase):
    def setUp(self):
        self.graph = ParameterGraph()
        self.boundary = GraphParameters(sdk_api())

    def test_all_requested_fields_and_float32_readback(self):
        spec = parameter_spec("strength", "float", 0.3, min=0.0, max=1.0, clamp=True, step=0.05,
                              visible_if="input.enabled", label="强度", group="效果/基础")
        before = self.boundary.read(self.graph)
        result = self.boundary.create(self.graph, spec)
        self.assertEqual(result["target"]["identifier"], "Parent")
        self.assertNotEqual(result["parameters_revision"], before["parameters_revision"])
        self.assertAlmostEqual(result["created"]["default_value"], 0.3)
        for name in ("identifier", "type", "min", "max", "clamp", "visible_if", "label", "group"):
            self.assertEqual(result["created"][name], spec[name])
        self.assertEqual(self.graph.annotations["strength"]["clamp"].kind, "bool")

    def test_documented_types_and_vector_defaults(self):
        for kind in PARAMETER_TYPES:
            default = True if kind == "bool" else "文本" if kind == "string" else (
                list(range(int(kind[-1]))) if kind[-1:] in ("2", "3", "4") else 1)
            with self.subTest(kind=kind):
                result = self.boundary.create(self.graph, parameter_spec("p_" + kind, kind, default))
                self.assertEqual(result["created"]["type"], kind)
                self.assertEqual(result["created"]["default_value"], default)

    def test_annotation_value_uses_queried_sdk_type(self):
        result = self.boundary.create(self.graph, parameter_spec("count", "int", 2, min=0, max=9, step=1))
        self.assertEqual(self.graph.annotations["count"]["min"].kind, "int")
        self.assertEqual(self.graph.annotations["count"]["max"].kind, "float")
        self.assertEqual(result["created"]["step"], 1)

    def test_opaque_image_inputs_do_not_block_creation(self):
        self.graph.newProperty("image", "texture", "input")
        result = self.boundary.create(self.graph, parameter_spec("strength", "float", 0.5))
        opaque = next(item for item in result["parameters"] if item["identifier"] == "image")
        self.assertFalse(opaque["readable"])
        self.assertEqual(result["created"]["identifier"], "strength")

    def test_duplicate_never_overwrites_existing_default(self):
        self.boundary.create(self.graph, parameter_spec("strength", "float", 0.5))
        with self.assertRaises(GraphParameterError) as caught:
            self.boundary.create(self.graph, parameter_spec("strength", "int", 8))
        self.assertEqual(caught.exception.code, "parameter_exists")
        self.assertEqual(self.graph.values["strength"].get(), 0.5)

    def test_missing_annotation_is_rejected_and_new_property_removed(self):
        self.graph.extra_annotations.pop("visible_if")
        with self.assertRaises(GraphParameterError) as caught:
            self.boundary.create(self.graph, parameter_spec("strength", "float", 0.5, visible_if="input.enabled"))
        self.assertEqual(caught.exception.code, "unsupported_parameter_annotation")
        self.assertEqual(self.graph.props, {})

    def test_api_failure_and_silent_write_failure_roll_back(self):
        for failure in ("fail_field", "ignore_field"):
            with self.subTest(failure=failure):
                setattr(self.graph, failure, "label")
                with self.assertRaises(GraphParameterError):
                    self.boundary.create(self.graph, parameter_spec("strength", "float", 0.5, label="强度"))
                self.assertEqual(self.graph.props, {})
                setattr(self.graph, failure, None)

    def test_rollback_failure_is_reported_truthfully(self):
        self.graph.fail_field, self.graph.fail_delete = "label", True
        with self.assertRaises(GraphParameterError) as caught:
            self.boundary.create(self.graph, parameter_spec("strength", "float", 0.5, label="强度"))
        self.assertEqual(caught.exception.code, "parameter_rollback_failed")
        self.assertIn("strength", self.graph.props)

    def test_invalid_values_cannot_reach_mutation(self):
        cases = [
            ("$pos", "float", 0, {}), ("bad id", "float", 0, {}), ("p", "texture", 0, {}),
            ("p", "float", math.inf, {}), ("p", "float", 10 ** 1000, {}),
            ("p", "int", True, {}), ("p", "int", 2 ** 31, {}),
            ("p", "float3", [1, 2], {}), ("p", "bool", 1, {}),
            ("p", "float", 1, {"min": 2, "max": 1}),
            ("p", "float", 1, {"step": 0}), ("p", "float", 1, {"clamp": "true"}),
            ("p", "float", 2, {"min": 0, "max": 1, "clamp": True}),
            ("p", "string", "x", {"min": 0}), ("p", "int", 1, {"step": 0.5}),
        ]
        for identifier, kind, default, annotations in cases:
            with self.subTest(identifier=identifier, kind=kind, annotations=annotations):
                with self.assertRaises(GraphParameterError):
                    parameter_spec(identifier, kind, default, **annotations)
        self.assertEqual(self.graph.props, {})


class ControllerParameterTests(unittest.TestCase):
    def setUp(self):
        self.first, self.second = SimpleNamespace(key="first", source="return 1.0;"), SimpleNamespace(key="second", source="return 2.0;")
        self.owner, self.other_owner = ParameterGraph(), ParameterGraph("Other")
        self.boundary = GraphParameters(sdk_api())
        self.api = SimpleNamespace(
            graph_key=lambda graph: graph.key, graph_parameter_owner=lambda graph: self.owner,
            read_graph_parameters=self.boundary.read, create_graph_parameter=self.boundary.create,
            _same_graph=DesignerApi._same_graph,
        )
        self.controller = DslMcpController(self.api, None, lambda work: None)
        self.record = self.controller.register_graph(self.first)
    def create(self, request_id="create-1", revision=None, **annotations):
        revision = revision or self.controller.graph_parameters(self.record.graph_id)["parameters_revision"]
        return self.controller.create_graph_parameter(self.record.graph_id, "strength", "float", 0.5, revision, request_id, **annotations)

    def test_parent_target_and_idempotent_retry_after_revision_changes(self):
        before = self.controller.graph_parameters(self.record.graph_id)
        result = self.create(revision=before["parameters_revision"], label="强度")
        self.assertEqual(result["target"]["identifier"], "Parent")
        self.assertEqual(self.create(revision=before["parameters_revision"], label="强度"), result)
        self.assertEqual(len(self.owner.props), 1)
        self.assertEqual(self.first.source, "return 1.0;")
        with self.assertRaises(McpBridgeError) as caught:
            self.create(revision=before["parameters_revision"], label="其他")
        self.assertEqual(caught.exception.code, "request_id_conflict")

    def test_stale_revision_stops_before_mutation(self):
        with self.assertRaises(McpBridgeError) as caught:
            self.create(revision="old-revision")
        self.assertEqual(caught.exception.code, "parameters_revision_conflict")
        self.assertEqual(self.owner.props, {})

    def test_sibling_compilation_blocks_shared_parent_only(self):
        sibling = self.controller.register_graph(self.second)
        self.controller._jobs["sibling-job"] = SimpleNamespace(graph_id=sibling.graph_id, state="compiling")
        with self.assertRaises(McpBridgeError) as caught:
            self.create()
        self.assertEqual(caught.exception.code, "graph_busy")
        self.assertEqual(self.owner.props, {})
        self.api.graph_parameter_owner = lambda graph: self.owner if graph is self.first else self.other_owner
        self.assertIn("created", self.create())

    def test_unknown_graph_changed_identity_and_closed_service_reject(self):
        with self.assertRaises(McpBridgeError):
            self.controller.graph_parameters("unknown")
        self.first.key = "changed"
        with self.assertRaises(McpBridgeError) as caught: self.create()
        self.assertEqual(caught.exception.code, "graph_identity_changed")
        self.first.key = "first"
        self.controller.close()
        with self.assertRaises(McpBridgeError) as caught: self.create()
        self.assertEqual(caught.exception.code, "service_closed")
