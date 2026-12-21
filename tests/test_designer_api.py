"""Tests for Designer API operations that must preserve the active graph."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL"))

from DSL.designer_api import DesignerApi, InputProbeError, OutputTypeProbeError  # noqa: E402


class _FunctionGraph:
    pass


class _Api:
    SDSBSFunctionGraph = _FunctionGraph

    class SDPropertyCategory:
        Input = "input"

    class SDValueString:
        @classmethod
        def sNew(cls, value: str) -> "_Value":
            return _Value(value)


class _Sd:
    api = _Api()


class _Property:
    def __init__(self, identifier: str, values: tuple[str, ...] = ()) -> None:
        self.identifier = identifier
        self.values = values

    def getId(self) -> str:
        return self.identifier

    def getType(self) -> "_EnumType":
        return _EnumType(self.values)


class _EnumType:
    def __init__(self, values: tuple[str, ...]) -> None:
        self.values = values

    def getValueIds(self) -> tuple[str, ...]:
        return self.values


class _Value:
    def __init__(self, value: str) -> None:
        self.value = value

    def get(self) -> str:
        return self.value


class _Node:
    _next_identifier = 0

    def __init__(self, definition: str) -> None:
        self.definition = definition
        _Node._next_identifier += 1
        self.identifier = f"node-{_Node._next_identifier}"
        self.property_graphs: dict[str, object] = {}
        self.annotations: dict[str, _Value] = {}
        self.values: dict[str, _Value] = {}
        self.existing = False

    def getIdentifier(self) -> str:
        return self.identifier

    def getDefinition(self) -> "_Definition":
        return _Definition(self.definition)

    def getProperties(self, category: str) -> tuple[_Property, ...]:
        return tuple(_Property(identifier) for identifier in self.property_graphs) if category == "input" else ()

    def getPropertyGraph(self, property_definition: _Property) -> object | None:
        return self.property_graphs.get(property_definition.getId())

    def setAnnotationPropertyValueFromId(self, property_id: str, value: _Value) -> None:
        self.annotations[property_id] = value

    def getAnnotationPropertyValueFromId(self, property_id: str) -> _Value | None:
        return self.annotations.get(property_id)

    def setInputPropertyValueFromId(self, property_id: str, value: _Value) -> None:
        self.values[property_id] = value

    def getInputPropertyValueFromId(self, property_id: str) -> _Value | None:
        return self.values.get(property_id)


class _Definition:
    def __init__(self, identifier: str) -> None:
        self.identifier = identifier

    def getId(self) -> str:
        return self.identifier

    def getLabel(self) -> str:
        return self.identifier


class _Graph:
    def __init__(self, allowed_definitions: set[str], float2_candidates: tuple[str, ...] = (), url: str = "pkg:///function") -> None:
        self.allowed_definitions = allowed_definitions
        self.url = url
        self.package = _Package(self)
        self.nodes: list[_Node] = []
        self.output: _Node | None = None

    def newNode(self, definition: str) -> _Node:
        node = _Node(definition)
        if definition == "sbs::function::get_float2":
            node.setInputPropertyValueFromId("__constant__", _Value("$size"))
        self.nodes.append(node)
        return node

    def setOutputNode(self, node: _Node, is_output: bool) -> None:
        if is_output and node.definition not in self.allowed_definitions:
            raise RuntimeError("output type rejected")
        if is_output:
            self.output = node
        elif self.output is node:
            self.output = None

    def getOutputNode(self) -> _Node | None:
        return self.output

    def deleteNode(self, node: _Node) -> None:
        self.nodes.remove(node)

    def getNodes(self) -> list[_Node]:
        return list(self.nodes)

    def getNodeDefinitions(self) -> tuple[_Definition, ...]:
        return (_Definition("sbs::function::get_float2"),)

    def getUrl(self) -> str:
        return self.url

    def getIdentifier(self) -> str:
        return self.url.rsplit("/", 1)[-1]

    def getPackage(self) -> "_Package":
        return self.package


class _Package:
    def __init__(self, function_graph: _Graph) -> None:
        self.function_graph = function_graph
        self.resources: list[object] = []

    def getChildrenResources(self, _recursive: bool) -> list[object]:
        return self.resources


class _PluralOutputGraph(_Graph):
    getOutputNode = None

    def getOutputNodes(self) -> list[_Node]:
        return [self.output] if self.output is not None else []


class _WrappedOutputGraph(_Graph):
    def __init__(self, allowed_definitions: set[str]) -> None:
        super().__init__(allowed_definitions)
        self._nodes_by_definition: dict[str, _Node] = {}

    def newNode(self, definition: str) -> _Node:
        node = super().newNode(definition)
        self._nodes_by_definition[definition] = node
        return node

    def getOutputNode(self) -> _Node | None:
        if self.output is None:
            return None
        wrapper = _Node(self.output.definition)
        wrapper.identifier = self.output.identifier
        return wrapper

    def setOutputNode(self, node: _Node, is_output: bool) -> None:
        if is_output:
            node = self._nodes_by_definition.get(node.definition, node)
        super().setOutputNode(node, is_output)


class _SilentRejectGraph(_Graph):
    def setOutputNode(self, node: _Node, is_output: bool) -> None:
        if is_output and node.definition != "sbs::function::const_float2":
            return
        super().setOutputNode(node, is_output)


class DesignerApiTests(unittest.TestCase):
    def test_output_type_probe_restores_original_output_and_removes_candidates(self) -> None:
        graph = _Graph({"sbs::function::add", "sbs::function::const_float1", "sbs::function::const_float4"})
        original = graph.newNode("sbs::function::add")
        graph.setOutputNode(original, True)

        output_types = DesignerApi(_Sd(), None, None).allowed_output_types(graph)

        self.assertEqual(output_types, ("float", "float4"))
        self.assertIs(graph.getOutputNode(), original)
        self.assertEqual(graph.nodes, [original])

    def test_sampling_available_for_host_contexts(self) -> None:
        self.assertTrue(DesignerApi.sampling_available_for_host("sbs::compositing::pixelprocessor.perpixel"))
        self.assertTrue(DesignerApi.sampling_available_for_host("sbs::compositing::valueprocessor.function"))
        self.assertTrue(
            DesignerApi.sampling_available_for_host(
                "sbs::compositing::fxmaps.background -> sbs::fxmap::quadrant.position"
            )
        )
        self.assertFalse(DesignerApi.sampling_available_for_host("sbs::compositing::fxmaps.background"))
        self.assertFalse(DesignerApi.sampling_available_for_host("sbs::compositing::transformation.offset"))

    def test_function_input_capabilities_read_host_without_adding_nodes(self) -> None:
        graph = _Graph({"sbs::function::add", "sbs::function::samplecol"})
        original = graph.newNode("sbs::function::add")
        graph.setOutputNode(original, True)
        api = DesignerApi(_Sd(), None, None)
        api.function_graph_host_context = lambda _graph: {"kind": "pixel_processor"}
        self.assertEqual(api.function_input_capabilities(graph), (True, True))
        self.assertIs(graph.getOutputNode(), original)
        self.assertEqual(graph.nodes, [original])

    def test_function_input_capabilities_do_not_depend_on_sample_node_definition(self) -> None:
        graph = _Graph({"sbs::function::add"})
        original = graph.newNode("sbs::function::add")
        graph.setOutputNode(original, True)
        api = DesignerApi(_Sd(), None, None)
        api.function_graph_host_context = lambda _graph: {"kind": "value_processor"}
        self.assertEqual(api.function_input_capabilities(graph), (False, True))
        self.assertIs(graph.getOutputNode(), original)
        self.assertEqual(graph.nodes, [original])

    def test_output_type_probe_supports_plural_output_reader(self) -> None:
        graph = _PluralOutputGraph({"sbs::function::add", "sbs::function::const_float1"})
        original = graph.newNode("sbs::function::add")
        graph.setOutputNode(original, True)

        self.assertEqual(DesignerApi(_Sd(), None, None).allowed_output_types(graph), ("float",))
        self.assertIs(graph.output, original)

    def test_output_type_probe_uses_successful_set_operation_not_wrapper_identity(self) -> None:
        graph = _WrappedOutputGraph({"sbs::function::add", "sbs::function::const_float1"})
        original = graph.newNode("sbs::function::add")
        graph.setOutputNode(original, True)

        self.assertEqual(DesignerApi(_Sd(), None, None).allowed_output_types(graph), ("float",))
        self.assertIs(graph.output, original)

    def test_output_type_probe_detects_silent_set_output_rejection(self) -> None:
        graph = _SilentRejectGraph({"sbs::function::add", "sbs::function::const_float2"})
        original = graph.newNode("sbs::function::add")
        graph.setOutputNode(original, True)
        candidate = graph.newNode("sbs::function::const_float2")

        graph.setOutputNode(candidate, True)
        self.assertTrue(DesignerApi.output_type_probe_succeeded(graph, candidate))
        graph.setOutputNode(original, True)
        rejected = graph.newNode("sbs::function::const_float1")
        graph.setOutputNode(rejected, True)
        self.assertFalse(DesignerApi.output_type_probe_succeeded(graph, rejected))

    def test_output_type_probe_explains_missing_output_reader(self) -> None:
        graph = _Graph({"sbs::function::add"})
        graph.getOutputNode = None

        with self.assertRaisesRegex(OutputTypeProbeError, "getOutputNode"):
            DesignerApi(_Sd(), None, None).allowed_output_types(graph)

    def test_pos_context_probe_recognizes_pixel_processor_host(self) -> None:
        graph = _Graph(set())
        graph.newNode("sbs::function::add")
        host_graph = _Graph(set(), url="pkg:///host")
        host_graph.package = graph.package
        host_node = host_graph.newNode("sbs::compositing::pixelprocessor")
        host_node.property_graphs["perpixel"] = graph
        graph.package.resources.append(host_graph)
        api = DesignerApi(_Sd(), None, None)
        trace: list[str] = []

        self.assertEqual(
            api.function_graph_pos_context(graph, trace.append),
            (True, "sbs::compositing::pixelprocessor.perpixel"),
        )
        self.assertTrue(any("package resources: 1" in line for line in trace))
        self.assertTrue(any("id=function" in line for line in trace))
        self.assertTrue(any("label=sbs::compositing::pixelprocessor" in line for line in trace))
        self.assertTrue(any("marker found=True" in line for line in trace))

    def test_pos_context_probe_recognizes_empty_function_graph(self) -> None:
        graph = _Graph(set())
        host_graph = _Graph(set(), url="pkg:///host")
        host_graph.package = graph.package
        host_node = host_graph.newNode("sbs::compositing::pixelprocessor")
        host_node.property_graphs["perpixel"] = graph
        graph.package.resources.append(host_graph)

        self.assertEqual(
            DesignerApi(_Sd(), None, None).function_graph_pos_context(graph),
            (True, "sbs::compositing::pixelprocessor.perpixel"),
        )

    def test_owner_key_distinguishes_function_properties_in_one_reused_view(self) -> None:
        """The UI child view can be shared, but its owning node is distinct."""
        first = _Graph(set(), url="")
        second = _Graph(set(), url="")
        host_graph = _Graph(set(), url="pkg:///host")
        host_graph.package = first.package
        second.package = first.package
        first_host = host_graph.newNode("sbs::compositing::pixelprocessor")
        second_host = host_graph.newNode("sbs::compositing::pixelprocessor")
        first_host.property_graphs["perpixel"] = first
        second_host.property_graphs["perpixel"] = second
        first.package.resources.append(host_graph)

        api = DesignerApi(_Sd(), None, None)
        first_key = api.graph_key(first)
        second_key = api.graph_key(second)

        self.assertTrue(first_key.startswith("owner:"))
        self.assertTrue(second_key.startswith("owner:"))
        self.assertNotEqual(first_key, second_key)

    def test_owner_key_survives_function_graph_wrapper_recreation(self) -> None:
        target = _Graph(set(), url="")
        target.mHandle = 904
        wrapper = _Graph(set(), url="")
        wrapper.mHandle = 904
        host_graph = _Graph(set(), url="pkg:///host")
        host_graph.package = target.package
        wrapper.package = target.package
        host = host_graph.newNode("sbs::compositing::pixelprocessor")
        host.property_graphs["perpixel"] = target
        target.package.resources.append(host_graph)

        api = DesignerApi(_Sd(), None, None)
        self.assertEqual(api.graph_key(target), api.graph_key(wrapper))

    def test_pos_context_probe_rejects_non_pixel_host(self) -> None:
        graph = _Graph(set())
        graph.newNode("sbs::function::add")
        host_graph = _Graph(set(), url="pkg:///host")
        host_graph.package = graph.package
        host_node = host_graph.newNode("sbs::compositing::uniform")
        host_node.property_graphs["outputcolor"] = graph
        graph.package.resources.append(host_graph)

        self.assertEqual(
            DesignerApi(_Sd(), None, None).function_graph_pos_context(graph),
            (False, "sbs::compositing::uniform.outputcolor"),
        )

    def test_pos_context_probe_rejects_value_processor_host(self) -> None:
        graph = _Graph(set())
        graph.newNode("sbs::function::add")
        host_graph = _Graph(set(), url="pkg:///host")
        host_graph.package = graph.package
        host_node = host_graph.newNode("sbs::compositing::valueprocessor")
        host_node.property_graphs["function"] = graph
        graph.package.resources.append(host_graph)

        self.assertEqual(
            DesignerApi(_Sd(), None, None).function_graph_pos_context(graph),
            (False, "sbs::compositing::valueprocessor.function"),
        )

    def test_pos_context_probe_rejects_other_pixel_processor_property(self) -> None:
        graph = _Graph(set())
        graph.newNode("sbs::function::add")
        host_graph = _Graph(set(), url="pkg:///host")
        host_graph.package = graph.package
        host_node = host_graph.newNode("sbs::compositing::pixelprocessor")
        host_node.property_graphs["input"] = graph
        graph.package.resources.append(host_graph)

        self.assertEqual(
            DesignerApi(_Sd(), None, None).function_graph_pos_context(graph),
            (False, "sbs::compositing::pixelprocessor.input"),
        )

    def test_pos_context_probe_recognizes_nested_fxmap_quadrant_function(self) -> None:
        graph = _Graph(set())
        graph.newNode("sbs::function::add")
        fxmap_graph = _Graph(set(), url="pkg:///host")
        fxmap_graph.package = graph.package
        fxmap_node = fxmap_graph.newNode("sbs::compositing::fxmaps")
        outer_function = _Graph(set(), url="pkg:///outer")
        quadrant = outer_function.newNode("sbs::fxmap::quadrant")
        quadrant.property_graphs["position"] = graph
        fxmap_node.property_graphs["background"] = outer_function
        graph.package.resources.append(fxmap_graph)

        self.assertEqual(
            DesignerApi(_Sd(), None, None).function_graph_pos_context(graph),
            (True, "sbs::compositing::fxmaps.background -> sbs::fxmap::quadrant.position"),
        )

    def test_pos_context_probe_does_not_match_another_function_graph_with_same_url(self) -> None:
        graph = _Graph(set(), url="pkg:///shared")
        graph.newNode("sbs::function::get_float2")
        other_graph = _Graph(set(), url="pkg:///shared")
        host_graph = _Graph(set(), url="pkg:///host")
        host_graph.package = graph.package
        host_node = host_graph.newNode("sbs::compositing::pixelprocessor")
        host_node.property_graphs["perpixel"] = other_graph
        graph.package.resources.append(host_graph)

        with self.assertRaisesRegex(InputProbeError, "Unable to find"):
            DesignerApi(_Sd(), None, None).function_graph_pos_context(graph)


if __name__ == "__main__":
    unittest.main()
