"""Host-side tests for Designer Graph IR lowering with a minimal API double."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL" / "DSL"))

import lowering  # noqa: E402
from lowering import (  # noqa: E402
    DESIGNER_ERRORS,
    DesignerGraphLowerer,
    GraphLoweringError,
    MAX_GENERATED_NODES,
)


class _Value:
    @classmethod
    def sNew(cls, value):
        return _StoredValue(value)


class _StoredValue:
    def __init__(self, value: object) -> None:
        self._value = value

    def get(self) -> object:
        return self._value


class _Vector:
    def __init__(self, *components: object) -> None:
        self.components = components


class _Node:
    _next_identifier = 1

    def __init__(self, definition: str) -> None:
        self.definition = definition
        self.identifier = f"node-{_Node._next_identifier}"
        _Node._next_identifier += 1
        self.description = ""
        self.connections: list[tuple[str, str]] = []
        self.values: dict[str, object] = {}
        self.annotations: dict[str, str] = {}

    def getIdentifier(self) -> str:
        return self.identifier

    def setAnnotationPropertyValueFromId(self, property_id: str, value: object) -> None:
        self.annotations[property_id] = value.get()

    def getAnnotationPropertyValueFromId(self, property_id: str) -> object:
        text = self.annotations.get(property_id)
        return _StoredValue(text) if text is not None else None

    def setDescription(self, description: str) -> None:
        self.description = description

    def getDescription(self) -> str:
        return self.description

    def setPosition(self, position: object) -> None:
        self.position = position

    def getPosition(self) -> object:
        return self.position

    def newPropertyConnectionFromId(self, source: str, target: "_Node", destination: str) -> None:
        target.connections.append((source, destination))

    def setInputPropertyValueFromId(self, property_id: str, value: object) -> None:
        self.values[property_id] = value

    def getInputPropertyValueFromId(self, property_id: str) -> object:
        return self.values.get(property_id)

    def getDefinition(self):
        return None


class _Definition:
    def __init__(self, identifier: str) -> None:
        self._identifier = identifier

    def getId(self) -> str:
        return self._identifier


class _HandAuthoredNode(_Node):
    def getDefinition(self):
        return _Definition(self.definition)


class _FailingPositionNode(_Node):
    def setPosition(self, position: object) -> None:
        raise RuntimeError("position rejected")


class _Graph:
    def __init__(self, node_type: type[_Node] = _Node) -> None:
        self.nodes: list[_Node] = []
        self.output: _Node | None = None
        self._node_type = node_type

    def newNode(self, definition: str) -> _Node:
        node = self._node_type(definition)
        self.nodes.append(node)
        return node

    def getNodes(self) -> list[_Node]:
        return list(self.nodes)

    def setOutputNode(self, node: _Node, is_output: bool) -> None:
        if is_output:
            self.output = node
        elif self.output is node:
            self.output = None

    def getOutputNode(self) -> _Node | None:
        return self.output

    def deleteNode(self, node: _Node) -> None:
        self.nodes.remove(node)


class _FailingPositionGraph(_Graph):
    def newNode(self, definition: str) -> _Node:
        node = _FailingPositionNode(definition)
        self.nodes.append(node)
        return node


class _FailingDeleteGraph(_Graph):
    def __init__(self) -> None:
        super().__init__()
        self.protected: _Node | None = None

    def deleteNode(self, node: _Node) -> None:
        if node is self.protected:
            raise RuntimeError("old node cannot be removed")
        super().deleteNode(node)


class _Api:
    SDValueBool = _Value
    SDValueString = _Value
    SDValueFloat = _Value
    SDValueInt = _Value
    SDValueFloat2 = _Value
    SDValueFloat3 = _Value
    SDValueFloat4 = _Value
    SDValueInt2 = _Value
    SDValueInt3 = _Value
    SDValueInt4 = _Value
    float2 = _Vector
    float3 = _Vector
    float4 = _Vector
    int2 = _Vector
    int3 = _Vector
    int4 = _Vector


class _Sd:
    api = _Api()


class GraphLoweringTests(unittest.TestCase):
    def test_lowers_state_and_control_flow_nodes_with_probed_ports(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 5,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.0"},
                {"id": 1, "kind": "Set", "type": "float", "inputs": [0], "identifier": "counter"},
                {"id": 2, "kind": "IsDefined", "type": "bool", "inputs": [], "identifier": "counter"},
                {"id": 3, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"},
                {"id": 4, "kind": "While", "type": "float", "inputs": [1, 2, 3], "max_iterations": "-1"},
                {"id": 5, "kind": "Sequence", "type": "float", "inputs": [1, 4]},
            ],
        }

        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        by_definition = {node.definition: node for node in graph.nodes}
        set_node = by_definition["sbs::function::set"]
        self.assertEqual(set_node.values["__constant__"].get(), "counter")
        self.assertEqual([port for _source, port in set_node.connections], ["value"])
        isdefined = by_definition["sbs::function::isdefined"]
        self.assertEqual(isdefined.values["__constant__"].get(), "counter")
        self.assertEqual(isdefined.connections, [])
        loop = by_definition["sbs::function::while"]
        self.assertEqual([port for _source, port in loop.connections], ["init", "cond", "loop"])
        self.assertEqual(loop.values["__constant__"].get(), -1)
        sequence = by_definition["sbs::function::sequence"]
        self.assertEqual([port for _source, port in sequence.connections], ["seqin", "seqlast"])

    def test_rejects_malformed_state_and_control_flow_ir(self) -> None:
        invalid_nodes = [
            {"id": 0, "kind": "Set", "type": "float", "inputs": [], "identifier": "counter"},
            {"id": 0, "kind": "IsDefined", "type": "bool", "inputs": [], "identifier": ""},
            {"id": 0, "kind": "Sequence", "type": "float", "inputs": []},
            {"id": 0, "kind": "While", "type": "float", "inputs": [], "max_iterations": "dynamic"},
        ]
        for node in invalid_nodes:
            with self.subTest(kind=node["kind"]):
                with self.assertRaises(GraphLoweringError):
                    DesignerGraphLowerer(_Sd(), _Graph()).lower({"output": 0, "nodes": [node]})

    def test_lowers_probed_designer_math_definitions_and_ports(self) -> None:
        cases = {
            "sin": ("sin", ("a",)),
            "cos": ("cos", ("a",)),
            "tan": ("tan", ("a",)),
            "exp": ("exp", ("a",)),
            "log": ("log", ("a",)),
            "log2": ("log2", ("a",)),
            "pow2": ("pow2", ("a",)),
            "atan2": ("atan2", ("a",)),
            "cartesian": ("cartesian", ("rho", "theta")),
            "rand": ("rand", ("a",)),
        }
        for name, (definition, ports) in cases.items():
            with self.subTest(name=name):
                graph = _Graph()
                input_count = len(ports)
                nodes = [
                    {"id": index, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"}
                    for index in range(input_count)
                ]
                if name == "atan2":
                    nodes = [
                        {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"},
                        {"id": 1, "kind": "Constant", "type": "float", "inputs": [], "value": "2.0"},
                        {"id": 2, "kind": "VectorCompose", "type": "float2", "inputs": [0, 1]},
                    ]
                    function_inputs = [2]
                    function_id = 3
                    output_type = "float"
                else:
                    function_inputs = list(range(input_count))
                    function_id = input_count
                    output_type = "float2" if name == "cartesian" else "float"
                nodes.append({
                    "id": function_id,
                    "kind": "Function",
                    "type": output_type,
                    "inputs": function_inputs,
                    "name": name,
                })
                DesignerGraphLowerer(_Sd(), graph).lower({"output": function_id, "nodes": nodes})
                target = next(node for node in graph.nodes if node.definition == f"sbs::function::{definition}")
                self.assertEqual(
                    tuple(destination for _source, destination in target.connections),
                    ports,
                )

    def test_lowers_scalar_float_to_the_designer_float1_constant(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0]},
            ],
        }

        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        self.assertEqual(graph.output.definition, "sbs::function::const_float1")

    def test_generated_node_description_preserves_source_location(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5", "line": 3, "column": 7},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0], "line": 4, "column": 1},
            ],
        }

        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        self.assertIn(
            "origin=0 line=3 column=7",
            DesignerGraphLowerer._read_marker_text(graph.nodes[0]),
        )

    def test_generated_nodes_store_the_marker_in_the_sgid_annotation(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5", "line": 3, "column": 7},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0], "line": 4, "column": 1},
            ],
        }

        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        for node in graph.nodes:
            self.assertIn("DSL generated node", node.annotations["SGID"])
        self.assertIn("origin=0 line=3 column=7", graph.nodes[0].annotations["SGID"])

    def test_recompile_finds_nodes_marked_only_through_the_annotation(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0]},
            ],
        }
        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)
        first_generation = list(graph.nodes)
        for node in first_generation:
            node.description = ""

        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        self.assertEqual(len(graph.nodes), len(first_generation))
        for node in first_generation:
            self.assertNotIn(node, graph.nodes)

    def test_lowering_fails_closed_when_nodes_cannot_be_tracked(self) -> None:
        class _UntrackableNode(_Node):
            def getIdentifier(self) -> str:
                return ""

            def setAnnotationPropertyValueFromId(self, property_id: str, value: object) -> None:
                raise TypeError("annotation unsupported")

            def getAnnotationPropertyValueFromId(self, property_id: str) -> object:
                return None

            def setDescription(self, description: str) -> None:
                raise AttributeError("no description support")

            def getDescription(self) -> str:
                return ""

        graph = _Graph(node_type=_UntrackableNode)
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0]},
            ],
        }

        with self.assertRaises(GraphLoweringError):
            DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        self.assertEqual(graph.nodes, [])
        self.assertIsNone(graph.output)

    def test_base_exception_style_designer_failures_are_tolerated(self) -> None:
        class FakeDesignerError(BaseException):
            pass

        class _RaisingAnnotationNode(_Node):
            def setAnnotationPropertyValueFromId(self, property_id: str, value: object) -> None:
                raise FakeDesignerError("ItemNotFound")

        graph = _Graph(node_type=_RaisingAnnotationNode)
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0]},
            ],
        }

        with mock.patch.object(lowering, "DESIGNER_ERRORS", (*DESIGNER_ERRORS, FakeDesignerError)):
            count = DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        self.assertGreaterEqual(count, 1)
        self.assertTrue(graph.nodes)

    def test_designer_errors_include_the_attribute_and_type_fallbacks(self) -> None:
        self.assertIn(AttributeError, DESIGNER_ERRORS)
        self.assertIn(TypeError, DESIGNER_ERRORS)

    def test_refresh_registers_the_live_api_exception(self) -> None:
        class FakeAPIException(BaseException):
            pass

        fake_sd = type("FakeSd", (), {"api": type("FakeApi", (), {"APIException": FakeAPIException})})

        try:
            lowering.refresh_designer_errors(fake_sd)
            self.assertIn(FakeAPIException, lowering.DESIGNER_ERRORS)
        finally:
            lowering.DESIGNER_ERRORS = tuple(
                error for error in lowering.DESIGNER_ERRORS if error is not FakeAPIException
            )

        self.assertNotIn(FakeAPIException, lowering.DESIGNER_ERRORS)

    def test_identifier_map_records_created_nodes_for_tracking(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5", "line": 3, "column": 7},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0], "line": 4, "column": 1},
            ],
        }

        lowerer = DesignerGraphLowerer(_Sd(), graph)
        lowerer.lower(graph_ir)

        node_map = lowerer.node_map()
        self.assertEqual(len(node_map), len(graph.nodes))
        for node in graph.nodes:
            entry = node_map[node.identifier]
            self.assertIn("line", entry)
            self.assertIn("column", entry)

    def test_identifier_map_records_layout_position(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0]},
            ],
        }

        lowerer = DesignerGraphLowerer(_Sd(), graph)
        lowerer.lower(graph_ir)

        entry = next(iter(lowerer.node_map().values()))
        self.assertIn("position", entry)
        self.assertEqual(set(entry["position"]), {"x", "y"})

    def test_layout_debug_includes_unmarked_graph_nodes(self) -> None:
        import importlib

        package_root = ROOT / "designer_plugin" / "DSL"
        if str(package_root) not in sys.path:
            sys.path.insert(0, str(package_root))
        module = importlib.import_module("DSL.layout_debug")
        graph = _Graph()
        hand_authored = _Node("sbs::function::add")
        hand_authored.setPosition(type("Position", (), {"x": 120.0, "y": 240.0})())
        graph.nodes.append(hand_authored)

        report = module.build_report(graph)

        self.assertEqual(report["graph_nodes"], 1)
        self.assertEqual(report["created_nodes"], 0)
        self.assertEqual(report["nodes"][0]["position"], (120.0, 240.0))

    def test_layout_debug_overlap_identifies_nodes(self) -> None:
        import importlib

        package_root = ROOT / "designer_plugin" / "DSL"
        if str(package_root) not in sys.path:
            sys.path.insert(0, str(package_root))
        module = importlib.import_module("DSL.layout_debug")
        graph = _Graph()
        first = _HandAuthoredNode("sbs::function::add")
        second = _HandAuthoredNode("sbs::function::mul")
        first.setPosition(type("Position", (), {"x": 0.0, "y": 0.0})())
        second.setPosition(type("Position", (), {"x": 0.0, "y": 0.0})())
        graph.nodes.extend((first, second))

        overlaps = module.build_report(graph)["suspected_overlaps"]

        self.assertEqual(len(overlaps), 1)
        self.assertEqual(overlaps[0]["a"]["identifier"], first.identifier)
        self.assertEqual(overlaps[0]["a"]["definition"], "sbs::function::add")
        self.assertEqual(overlaps[0]["b"]["identifier"], second.identifier)
        self.assertEqual(overlaps[0]["b"]["definition"], "sbs::function::mul")

    def test_single_consumer_constants_are_placed_next_to_their_consumer(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 6,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5", "line": 4, "column": 1},
                {"id": 1, "kind": "Input", "type": "float2", "inputs": [], "function": "get_float2", "identifier": "$pos", "line": 1, "column": 1},
                {"id": 2, "kind": "Constant", "type": "int", "inputs": [], "value": "0"},
                {"id": 3, "kind": "Sample", "type": "float4", "inputs": [1, 2, 2], "color": True, "line": 2, "column": 1},
                {"id": 4, "kind": "Swizzle", "type": "float3", "inputs": [3], "pattern": "xyz", "line": 2, "column": 1},
                {"id": 5, "kind": "VectorCompose", "type": "float4", "inputs": [4, 0], "line": 4, "column": 1},
                {"id": 6, "kind": "Output", "type": "float4", "inputs": [5], "line": 4, "column": 1},
            ],
        }

        lowerer = DesignerGraphLowerer(_Sd(), graph)
        lowerer.lower(graph_ir)

        # The alpha constant belongs to the return statement cluster and must
        # occupy the column immediately left of its consumer, never the
        # input statement's column.
        constant_x = lowerer._positions[0][0]
        compose_x = lowerer._positions[5][0]
        self.assertEqual(constant_x, compose_x - 620.0)
        input_x = lowerer._positions[1][0]
        self.assertNotEqual(constant_x, input_x)

    def test_layout_keeps_same_column_nodes_vertically_separated(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 5,
            "nodes": [
                {"id": 0, "kind": "Input", "type": "float2", "inputs": [], "function": "get_float2", "identifier": "$pos"},
                {"id": 1, "kind": "Constant", "type": "int", "inputs": [], "value": "0"},
                {"id": 2, "kind": "Sample", "type": "float4", "inputs": [0, 1, 1], "color": True},
                {"id": 3, "kind": "Sample", "type": "float", "inputs": [0, 1, 1], "color": False},
                {"id": 4, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 5, "kind": "Output", "type": "float4", "inputs": [2]},
            ],
        }

        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        positions = {}
        for node in graph.nodes:
            position = getattr(node, "position", None)
            if position is not None:
                positions.setdefault(round(position.components[0]), []).append(position.components[1])
        for column, ys in positions.items():
            ordered = sorted(ys)
            for first, second in zip(ordered, ordered[1:]):
                self.assertGreaterEqual(second - first, 400.0)
        graph = _Graph()
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5", "line": 3, "column": 7},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0], "line": 4, "column": 1},
            ],
        }

        lowerer = DesignerGraphLowerer(_Sd(), graph)
        lowerer.lower(graph_ir)

        node_map = lowerer.node_map()
        self.assertEqual(len(node_map), len(graph.nodes))
        for node in graph.nodes:
            entry = node_map[node.identifier]
            self.assertIn("line", entry)
            self.assertIn("column", entry)

    def test_recompile_replaces_nodes_tracked_through_known_identifiers(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0]},
            ],
        }
        first = DesignerGraphLowerer(_Sd(), graph)
        first.lower(graph_ir)
        known = set(first.node_map())
        for node in graph.nodes:
            node.annotations.clear()
            node.description = ""
        stale_count = len(graph.nodes)

        second = DesignerGraphLowerer(_Sd(), graph, known_identifiers=known)
        second.lower(graph_ir)

        self.assertEqual(len(graph.nodes), stale_count)
        self.assertTrue(known)

    def test_generates_nodes_connections_and_replaces_only_prior_dsl_nodes(self) -> None:
        graph = _Graph()
        retained = graph.newNode("sbs::function::const_float1")
        prior = graph.newNode("sbs::function::const_float1")
        prior.setDescription("DSL generated node 0")
        graph_ir = {
            "output": 7,
            "nodes": [
                {"id": 0, "kind": "Input", "type": "float2", "inputs": [], "function": "get_float2", "identifier": "$pos"},
                {"id": 1, "kind": "Constant", "type": "int", "inputs": [], "value": "0"},
                {"id": 2, "kind": "Constant", "type": "int", "inputs": [], "value": "0"},
                {"id": 3, "kind": "Sample", "type": "float4", "inputs": [0, 1, 2], "color": True},
                {"id": 4, "kind": "Swizzle", "type": "float3", "inputs": [3], "pattern": "xyz"},
                {"id": 5, "kind": "Swizzle", "type": "float", "inputs": [3], "pattern": "x"},
                {"id": 6, "kind": "VectorCompose", "type": "float4", "inputs": [4, 5], "line": 1, "column": 1},
                {"id": 7, "kind": "Output", "type": "float4", "inputs": [6]},
            ],
        }

        count = DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        self.assertGreaterEqual(count, 5)
        self.assertIn(retained, graph.nodes)
        self.assertNotIn(prior, graph.nodes)
        self.assertEqual(graph.output.definition, "sbs::function::vector4")
        self.assertIn("sbs::function::samplecol", [node.definition for node in graph.nodes])

    def test_recompile_never_deletes_unmarked_hand_authored_matching_nodes(self) -> None:
        graph = _Graph()
        retained = _HandAuthoredNode("sbs::function::const_float1")
        graph.nodes.append(retained)
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0]},
            ],
        }
        lowerer = DesignerGraphLowerer(_Sd(), graph)
        lowerer.lower(graph_ir)
        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)
        self.assertIn(retained, graph.nodes)

    def test_rejects_dynamic_sampling_parameters_before_mutating_the_graph(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 2,
            "nodes": [
                {"id": 0, "kind": "Input", "type": "float2", "inputs": [], "function": "get_float2", "identifier": "$pos"},
                {"id": 1, "kind": "Input", "type": "int", "inputs": [], "function": "get_int", "identifier": "$index"},
                {"id": 2, "kind": "Sample", "type": "float", "inputs": [0, 1, 1], "color": False},
            ],
        }

        with self.assertRaises(GraphLoweringError):
            DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        self.assertEqual(graph.nodes, [])

    def test_recompile_replaces_all_prior_plugin_nodes(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0]},
            ],
        }
        lowerer = DesignerGraphLowerer(_Sd(), graph)
        first_count = lowerer.lower(graph_ir)
        second_count = DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)
        self.assertEqual(first_count, second_count)
        self.assertEqual(len(graph.nodes), second_count)

    def test_node_limit_rejects_before_mutating_graph(self) -> None:
        graph = _Graph()
        retained = graph.newNode("sbs::function::const_float1")
        graph_ir = {
            "output": MAX_GENERATED_NODES,
            "nodes": [
                {"id": index, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"}
                for index in range(MAX_GENERATED_NODES + 1)
            ],
        }

        with self.assertRaises(GraphLoweringError):
            DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        self.assertEqual(graph.nodes, [retained])

    def test_layout_failure_keeps_previous_dsl_nodes(self) -> None:
        graph = _FailingPositionGraph()
        prior = _Node("sbs::function::const_float1")
        prior.setDescription("DSL generated node origin=0")
        graph.nodes.append(prior)
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0]},
            ],
        }

        with self.assertRaises(GraphLoweringError):
            DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        self.assertEqual(graph.nodes, [prior])

    def test_failed_replacement_restores_the_previous_output_node(self) -> None:
        graph = _FailingDeleteGraph()
        prior = graph.newNode("sbs::function::const_float1")
        prior.setDescription("DSL generated node origin=0")
        graph.protected = prior
        graph.setOutputNode(prior, True)
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0]},
            ],
        }

        with self.assertRaises(GraphLoweringError):
            DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        self.assertEqual(graph.output, prior)
        self.assertEqual(graph.nodes, [prior])

    def test_custom_dollar_input_names_are_normalized_for_designer(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 1,
            "nodes": [
                {"id": 0, "kind": "Input", "type": "float", "inputs": [], "function": "get_float", "identifier": "$strength"},
                {"id": 1, "kind": "Output", "type": "float", "inputs": [0]},
            ],
        }
        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)
        self.assertEqual(graph.nodes[0].values["__constant__"].get(), "strength")

    def test_layout_assigns_distinct_positions_by_dependency_depth(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 3,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 1, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"},
                {"id": 2, "kind": "BinaryOperation", "type": "float", "inputs": [0, 1], "operator": "Add"},
                {"id": 3, "kind": "Output", "type": "float", "inputs": [2]},
            ],
        }
        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)
        positions = {(node.position.components if hasattr(node.position, "components") else node.position) for node in graph.nodes}
        self.assertEqual(len(positions), len(graph.nodes))

    def test_layout_does_not_reuse_the_same_coordinate_between_dependency_levels(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 3,
            "nodes": [
                {"id": 0, "kind": "Input", "type": "float", "inputs": [], "function": "get_float", "identifier": "value", "line": 1},
                {"id": 1, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0", "line": 2},
                {"id": 2, "kind": "BinaryOperation", "type": "float", "inputs": [0, 1], "operator": "Add", "line": 3},
                {"id": 3, "kind": "Output", "type": "float", "inputs": [2], "line": 4},
            ],
        }

        lowerer = DesignerGraphLowerer(_Sd(), graph)
        lowerer.lower(graph_ir)

        positions = list(lowerer._positions.values())
        self.assertEqual(len(positions), len(set(positions)))

    def test_layout_places_upper_port_source_above_lower_port_source(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 5,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 1, "kind": "Input", "type": "float2", "inputs": [], "function": "get_float2", "identifier": "$pos"},
                {"id": 2, "kind": "Constant", "type": "int", "inputs": [], "value": "0"},
                {"id": 3, "kind": "Sample", "type": "float4", "inputs": [1, 2, 2], "color": True},
                {"id": 4, "kind": "ScalarMultiplication", "type": "float4", "inputs": [3, 0]},
                {"id": 5, "kind": "Output", "type": "float4", "inputs": [4]},
            ],
        }
        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)
        by_definition = {node.definition.rsplit("::", 1)[-1]: node for node in graph.nodes}
        self.assertLess(by_definition["samplecol"].position.components[1], by_definition["const_float1"].position.components[1])

    def test_layout_keeps_swizzle_and_negation_chain_horizontal(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 3,
            "nodes": [
                {"id": 0, "kind": "Input", "type": "float4", "inputs": [], "function": "get_float4", "identifier": "color"},
                {"id": 1, "kind": "Swizzle", "type": "float3", "inputs": [0], "pattern": "xyz"},
                {"id": 2, "kind": "UnaryOperation", "type": "float3", "inputs": [1], "operator": "Negate"},
                {"id": 3, "kind": "Output", "type": "float3", "inputs": [2]},
            ],
        }

        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        ys = [node.position.components[1] for node in graph.nodes]
        self.assertEqual(ys, [ys[0]] * len(ys))

    def test_layout_places_binary_a_input_above_b_input(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 3,
            "nodes": [
                {"id": 0, "kind": "Input", "type": "float", "inputs": [], "function": "get_float", "identifier": "numerator"},
                {"id": 1, "kind": "Input", "type": "float", "inputs": [], "function": "get_float", "identifier": "denominator"},
                {"id": 2, "kind": "BinaryOperation", "type": "float", "inputs": [0, 1], "operator": "Divide"},
                {"id": 3, "kind": "Output", "type": "float", "inputs": [2]},
            ],
        }

        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)

        by_constant = {
            node.values["__constant__"].get(): node
            for node in graph.nodes
            if node.definition == "sbs::function::get_float1"
        }
        self.assertLess(
            by_constant["numerator"].position.components[1],
            by_constant["denominator"].position.components[1],
        )

    def test_shared_node_does_not_follow_multiple_consumer_layouts(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 6,
            "nodes": [
                {"id": 0, "kind": "Input", "type": "float", "inputs": [], "function": "get_float", "identifier": "value", "line": 1},
                {"id": 1, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0", "line": 2},
                {"id": 2, "kind": "BinaryOperation", "type": "float", "inputs": [0, 1], "operator": "Add", "line": 3},
                {"id": 3, "kind": "UnaryOperation", "type": "float", "inputs": [2], "operator": "Negate", "line": 4},
                {"id": 4, "kind": "BinaryOperation", "type": "float", "inputs": [2, 1], "operator": "Multiply", "line": 5},
                {"id": 5, "kind": "BinaryOperation", "type": "float", "inputs": [3, 4], "operator": "Add", "line": 6},
                {"id": 6, "kind": "Output", "type": "float", "inputs": [5]},
            ],
        }

        lowerer = DesignerGraphLowerer(_Sd(), graph)
        lowerer.lower(graph_ir)

        baseline_ir = {
            "output": 3,
            "nodes": graph_ir["nodes"][:4],
        }
        baseline = DesignerGraphLowerer(_Sd(), _Graph())
        baseline.lower(baseline_ir)

        self.assertEqual(lowerer._positions[2][1], baseline._positions[2][1])
        self.assertLess(lowerer._positions[2][0], lowerer._positions[3][0])
        self.assertLess(lowerer._positions[2][0], lowerer._positions[4][0])

    def test_decode_snorm_helpers_flow_left_to_right(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 3,
            "nodes": [
                {"id": 0, "kind": "Input", "type": "float3", "inputs": [], "function": "get_float3", "identifier": "$normal"},
                {"id": 1, "kind": "Function", "type": "float3", "inputs": [0], "name": "decode_snorm"},
                {"id": 2, "kind": "Constant", "type": "float", "inputs": [], "value": "0.5"},
                {"id": 3, "kind": "Output", "type": "float3", "inputs": [1]},
            ],
        }

        lowerer = DesignerGraphLowerer(_Sd(), graph)
        lowerer.lower(graph_ir)

        helpers = [
            node for node, origin in lowerer._created_origins
            if origin == 1 and node.definition != "sbs::function::sub"
        ]
        xs = [node.position.components[0] for node in helpers]
        self.assertEqual(xs, sorted(xs))
        positions = [node.position.components for node in graph.nodes]
        self.assertEqual(len(positions), len(set(positions)))

    def test_matrix_expansion_container_is_skipped_after_rust_row_expansion(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 12,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"},
                {"id": 1, "kind": "Constant", "type": "float", "inputs": [], "value": "0.0"},
                {"id": 2, "kind": "Constant", "type": "float", "inputs": [], "value": "0.0"},
                {"id": 3, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"},
                {"id": 4, "kind": "MatrixExpansion", "type": "float2x2", "inputs": [0, 1, 2, 3]},
                {"id": 5, "kind": "Constant", "type": "float", "inputs": [], "value": "2.0"},
                {"id": 6, "kind": "Constant", "type": "float", "inputs": [], "value": "3.0"},
                {"id": 7, "kind": "VectorCompose", "type": "float2", "inputs": [5, 6]},
                {"id": 8, "kind": "VectorCompose", "type": "float2", "inputs": [0, 1]},
                {"id": 9, "kind": "Dot", "type": "float", "inputs": [8, 7]},
                {"id": 10, "kind": "VectorCompose", "type": "float2", "inputs": [2, 3]},
                {"id": 11, "kind": "Dot", "type": "float", "inputs": [10, 7]},
                {"id": 12, "kind": "Output", "type": "float", "inputs": [9]},
            ],
        }
        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)
        self.assertNotIn("sbs::function::float2x2", [node.definition for node in graph.nodes])
        self.assertIn("sbs::function::dot", [node.definition for node in graph.nodes])

    def test_lowers_ternary_graph_ir_to_designer_ifelse_ports(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 4,
            "nodes": [
                {"id": 0, "kind": "Input", "type": "bool", "inputs": [], "function": "get_bool", "identifier": "enabled"},
                {"id": 1, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"},
                {"id": 2, "kind": "Constant", "type": "float", "inputs": [], "value": "0.0"},
                {"id": 3, "kind": "Conditional", "type": "float", "inputs": [0, 1, 2]},
                {"id": 4, "kind": "Output", "type": "float", "inputs": [3]},
            ],
        }
        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)
        conditional = next(node for node in graph.nodes if node.definition == "sbs::function::ifelse")
        self.assertEqual([destination for _source, destination in conditional.connections], ["condition", "ifpath", "elsepath"])

    def test_collapses_literal_vector_constructor_to_one_designer_constant(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 4,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"},
                {"id": 1, "kind": "Constant", "type": "float", "inputs": [], "value": "2.0"},
                {"id": 2, "kind": "Constant", "type": "float", "inputs": [], "value": "3.0"},
                {"id": 3, "kind": "VectorCompose", "type": "float3", "inputs": [0, 1, 2]},
                {"id": 4, "kind": "Output", "type": "float4", "inputs": [3]},
            ],
        }
        # The output type is intentionally not validated by Python lowering;
        # this isolates the Designer-node optimization from Rust semantics.
        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)
        self.assertEqual([node.definition for node in graph.nodes], ["sbs::function::const_float3"])
        self.assertEqual(graph.output.values["__constant__"].get().components, (1.0, 2.0, 3.0))

    def test_matrix_rows_collapse_to_vector_constants(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 23,
            "nodes": [
                {"id": 0, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"},
                {"id": 1, "kind": "Constant", "type": "float", "inputs": [], "value": "0.0"},
                {"id": 2, "kind": "Constant", "type": "float", "inputs": [], "value": "0.0"},
                {"id": 3, "kind": "Constant", "type": "float", "inputs": [], "value": "0.0"},
                {"id": 4, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"},
                {"id": 5, "kind": "Constant", "type": "float", "inputs": [], "value": "0.0"},
                {"id": 6, "kind": "Constant", "type": "float", "inputs": [], "value": "0.0"},
                {"id": 7, "kind": "Constant", "type": "float", "inputs": [], "value": "0.0"},
                {"id": 8, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"},
                {"id": 9, "kind": "MatrixExpansion", "type": "float3x3", "inputs": list(range(9))},
                {"id": 10, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"},
                {"id": 11, "kind": "Constant", "type": "float", "inputs": [], "value": "2.0"},
                {"id": 12, "kind": "Constant", "type": "float", "inputs": [], "value": "3.0"},
                {"id": 13, "kind": "VectorCompose", "type": "float3", "inputs": [10, 11, 12]},
                {"id": 14, "kind": "VectorCompose", "type": "float3", "inputs": [0, 1, 2]},
                {"id": 15, "kind": "Dot", "type": "float", "inputs": [14, 13]},
                {"id": 16, "kind": "VectorCompose", "type": "float3", "inputs": [3, 4, 5]},
                {"id": 17, "kind": "Dot", "type": "float", "inputs": [16, 13]},
                {"id": 18, "kind": "VectorCompose", "type": "float3", "inputs": [6, 7, 8]},
                {"id": 19, "kind": "Dot", "type": "float", "inputs": [18, 13]},
                {"id": 20, "kind": "VectorCompose", "type": "float3", "inputs": [15, 17, 19]},
                {"id": 21, "kind": "Constant", "type": "float", "inputs": [], "value": "1.0"},
                {"id": 22, "kind": "VectorCompose", "type": "float4", "inputs": [20, 21]},
                {"id": 23, "kind": "Output", "type": "float4", "inputs": [22]},
            ],
        }
        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)
        definitions = [node.definition for node in graph.nodes]
        self.assertEqual(definitions.count("sbs::function::const_float3"), 4)
        self.assertEqual(definitions.count("sbs::function::dot"), 3)
        self.assertEqual(definitions.count("sbs::function::const_float1"), 1)

    def test_vector_constructor_zero_fills_missing_components(self) -> None:
        graph = _Graph()
        graph_ir = {
            "output": 4,
            "nodes": [
                {"id": 0, "kind": "Input", "type": "float", "inputs": [], "function": "get_float", "identifier": "x"},
                {"id": 1, "kind": "Input", "type": "float", "inputs": [], "function": "get_float", "identifier": "y"},
                {"id": 2, "kind": "Input", "type": "float", "inputs": [], "function": "get_float", "identifier": "z"},
                {"id": 3, "kind": "VectorCompose", "type": "float4", "inputs": [0, 1, 2]},
                {"id": 4, "kind": "Output", "type": "float4", "inputs": [3]},
            ],
        }
        DesignerGraphLowerer(_Sd(), graph).lower(graph_ir)
        definitions = [node.definition for node in graph.nodes]
        self.assertIn("sbs::function::const_float1", definitions)
        self.assertIn("sbs::function::vector4", definitions)
        self.assertTrue(all(hasattr(node, "position") for node in graph.nodes))


if __name__ == "__main__":
    unittest.main()
