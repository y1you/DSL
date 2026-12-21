"""Owner names must come from SDK labels and UUID matches, not node content."""

from types import SimpleNamespace
import unittest

from tests.test_graph_identity import Graph, Frame
from DSL.designer_api import DesignerApi
from DSL.graph_parameters import GraphParameterError


class Function(Graph):
    def __init__(self, state, package, nodes=None):
        super().__init__(state)
        self.package = package
        self.nodes = nodes if nodes is not None else []

    def getPackage(self): return self.package
    def getNodes(self): return self.nodes


class Property:
    def __init__(self, identifier, label):
        self.identifier, self.label = identifier, label

    def getId(self): return self.identifier
    def getLabel(self): return self.label


class Node:
    def __init__(self, definition, label, prop, state, package, node_id="node-1",
                 child=None, referenced=None):
        self.definition, self.label, self.prop = definition, label, prop
        self.state, self.package, self.node_id = state, package, node_id
        self.child = child
        self.referenced = referenced

    def getDefinition(self):
        return SimpleNamespace(getId=lambda: self.definition, getLabel=lambda: self.label)

    def getIdentifier(self): return self.node_id
    def getProperties(self, category): return [self.prop]
    def getPropertyGraph(self, prop): return self.child or Function(self.state, self.package)
    def getReferencedResource(self): return self.referenced


class SDSBSFxMapGraph(Function):
    def getClassName(self): return "SDSBSFxMapGraph"


class GraphHostLabelTests(unittest.TestCase):
    def setUp(self):
        self.nodes = []
        self.extra_resources = []
        self.package = SimpleNamespace(getChildrenResources=lambda recursive: [
            SimpleNamespace(getNodes=lambda: self.nodes, getIdentifier=lambda: "Substance_graph"),
            *self.extra_resources])
        self.api = DesignerApi(SimpleNamespace(api=SimpleNamespace(
            SDGraphObjectFrame=Frame, SDPropertyCategory=SimpleNamespace(Input="input"))), None, None)

    def graph(self):
        graph = Function([], self.package)
        self.api.ensure_editor_graph_key(graph)
        return graph

    def parameter_parent(self, identifier, nodes):
        class CompGraph:
            def getNodes(self): return nodes
            def getIdentifier(self): return identifier
        self.api._sd.api.SDSBSCompGraph = CompGraph
        return CompGraph()

    def test_parameter_owner_resolves_parent_not_active_graph_or_label(self):
        target = self.graph()
        nodes = [Node("sbs::compositing::pixelprocessor", "Pixel processor", Property("perpixel", "Per pixel"),
                      target.state, self.package)]
        parent = self.parameter_parent("ParametersParent", nodes)
        self.package.getChildrenResources = lambda recursive: [parent]
        self.assertIs(self.api.graph_parameter_owner(target), parent)

    def test_parameter_owner_survives_nested_fxmap_and_duplicate_resource_scan(self):
        target = self.graph()
        internal = SDSBSFxMapGraph([], self.package, [Node("sbs::fxmap::quadrant", "Quadrant", Property("pattern", "Pattern"),
                                                        target.state, self.package)])
        parent = self.parameter_parent("Parent", [Node("sbs::compositing::fxmaps", "FX-Map", Property("seed", "Seed"),
                                                       [], self.package, referenced=internal)])
        self.package.getChildrenResources = lambda recursive: [parent, internal]
        self.assertIs(self.api.graph_parameter_owner(target), parent)

    def test_parameter_owner_rejects_standalone_and_multiple_parents(self):
        target = self.graph()
        with self.assertRaises(GraphParameterError): self.api.graph_parameter_owner(target)
        nodes = [Node("sbs::compositing::hsl", "HSL", Property("hue", "Hue"), target.state, self.package)]
        parent = self.parameter_parent("Parent", nodes)
        other = type(parent)()
        self.package.getChildrenResources = lambda recursive: [parent, other]
        with self.assertRaises(GraphParameterError) as caught: self.api.graph_parameter_owner(target)
        self.assertEqual(caught.exception.code, "parameter_owner_unresolved")

    def test_parameter_owner_does_not_accept_incomplete_parent_scan(self):
        target = self.graph()
        nodes = [Node("sbs::compositing::hsl", "HSL", Property("hue", "Hue"), target.state, self.package)]
        parent = self.parameter_parent("Parent", nodes)
        other = type(parent)()
        other.getNodes = lambda: (_ for _ in ()).throw(RuntimeError("Unreadable graph"))
        self.package.getChildrenResources = lambda recursive: [parent, other]
        with self.assertRaises(GraphParameterError): self.api.graph_parameter_owner(target)

    def test_hsl_hue_uses_display_labels_across_fresh_sdk_wrappers(self):
        graph = self.graph()
        self.nodes.append(Node("sbs::compositing::hsl", "HSL", Property("hue", "Hue"), graph.state, self.package))
        self.assertEqual(self.api.function_graph_host_label(graph), "HSL>Hue")

    def test_pixel_processor_primary_function_omits_perpixel(self):
        graph = self.graph()
        self.nodes.append(Node("sbs::compositing::pixelprocessor", "Pixel processor", Property("perpixel", "Per pixel"), graph.state, self.package))
        self.assertEqual(self.api.function_graph_host_label(graph), "Pixel processor")
        self.nodes[0].prop = Property("seed", "Random seed")
        self.assertEqual(self.api.function_graph_host_label(graph), "Pixel processor>Random seed")

    def test_expected_inputs_follow_persisted_host_routes_without_graph_mutation(self):
        standalone = self.graph()
        pixel = self.graph()
        value = self.graph()
        fxmap_external = self.graph()
        fxmap_internal = self.graph()
        fxmap_iterate = self.graph()
        fxmap_switch = self.graph()
        self.nodes.extend([
            Node("sbs::compositing::pixelprocessor", "Pixel processor",
                 Property("perpixel", "Per pixel"), pixel.state, self.package, "pixel"),
            Node("sbs::compositing::valueprocessor", "Value processor",
                 Property("function", "Function"), value.state, self.package, "value"),
            Node("sbs::compositing::fxmaps", "FX-Map",
                 Property("background", "Background"), fxmap_external.state, self.package, "fxmap"),
        ])
        quadrant = Node("sbs::fxmap::quadrant", "Quadrant", Property("pattern", "Pattern"),
                        fxmap_internal.state, self.package, "quadrant")
        iterate = Node("sbs::fxmap::iterate", "Iterate", Property("rotation", "Rotation"),
                       fxmap_iterate.state, self.package, "iterate")
        switch = Node("sbs::fxmap::switch", "Switch", Property("switch", "Switch"),
                      fxmap_switch.state, self.package, "switch")
        self.extra_resources.append(SDSBSFxMapGraph([], self.package, [quadrant, iterate, switch]))
        before = {id(graph): len(graph.state) for graph in
                  (standalone, pixel, value, fxmap_external, fxmap_internal, fxmap_iterate, fxmap_switch)}
        expected = (
            (standalone, (False, False)),
            (pixel, (True, True)),
            (value, (False, True)),
            (fxmap_external, (False, False)),
            (fxmap_internal, (True, True)),
            (fxmap_iterate, (True, True)),
            (fxmap_switch, (True, True)),
        )
        for graph, capabilities in expected:
            with self.subTest(capabilities=capabilities, graph=id(graph)):
                self.assertEqual(self.api.function_input_capabilities(graph), capabilities)
                self.assertEqual(len(graph.state), before[id(graph)])

    def test_internal_fxmap_inputs_follow_property_and_referenced_graph_routes(self):
        for node_name in ("iterate", "switch"):
            for route in ("property", "reference"):
                with self.subTest(node=node_name, route=route):
                    self.nodes.clear()
                    target = self.graph()
                    internal_node = Node(f"sbs::fxmap::{node_name}", node_name,
                                         Property("value", "Value"), target.state,
                                         self.package, "internal-node")
                    internal = SDSBSFxMapGraph([], self.package, [internal_node])
                    self.nodes.append(Node(
                        "sbs::compositing::fxmaps", "FX-Map",
                        Property("background", "Background"), [], self.package, "fxmap",
                        child=internal if route == "property" else None,
                        referenced=internal if route == "reference" else None,
                    ))
                    before = list(target.state)
                    self.assertEqual(self.api.function_input_capabilities(target), (True, True))
                    self.assertEqual(self.api.function_graph_host_context(target)["kind"], "fxmap_internal")
                    self.assertEqual(target.state, before)

    def test_two_processors_use_owner_node_identifiers(self):
        first, second = self.graph(), self.graph()
        self.nodes.extend([
            Node("sbs::compositing::pixelprocessor", "Pixel processor",
                 Property("perpixel", "Per pixel"), first.state, self.package, "pixel-1"),
            Node("sbs::compositing::pixelprocessor", "Pixel processor",
                 Property("perpixel", "Per pixel"), second.state, self.package, "pixel-2"),
        ])
        self.assertEqual(self.api.function_graph_host_label(first), "Pixel processor")
        self.assertEqual(self.api.function_graph_host_label(second), "Pixel processor")

    def test_value_processor_omits_primary_function_property(self):
        graph = self.graph()
        self.nodes.append(Node("sbs::compositing::valueprocessor", "Value processor",
                               Property("function", "Value processor function"), graph.state,
                               self.package, "value-1"))
        self.assertEqual(self.api.function_graph_host_label(graph), "Value processor")

    def test_nested_fxmap_route_survives_unreadable_intermediate_identity(self):
        target = self.graph()
        quadrant = Node("sbs::fxmap::quadrant", "Quadrant", Property("pattern", "Pattern"),
                        target.state, self.package, "quadrant-1")

        class Intermediate(Function):
            def getGraphObjects(self):
                raise RuntimeError("FX-Map internal graph does not expose frames")

        internal = Intermediate([], self.package, [quadrant])
        self.nodes.append(Node("sbs::compositing::fxmaps", "FX-Map",
                               Property("background", "Background"), [], self.package,
                               "fxmap-1", child=internal))
        self.assertEqual(self.api.function_graph_host_label(target),
                         "FX-Map>Quadrant>Pattern")

    def test_fxmap_resource_is_scanned_without_property_graph_link(self):
        target = self.graph()
        quadrant = Node("sbs::fxmap::quadrant", "Quadrant", Property("pattern", "Pattern"),
                        target.state, self.package, "quadrant-1")
        fxmap = SDSBSFxMapGraph([], self.package, [quadrant])
        self.extra_resources.append(fxmap)
        self.assertEqual(self.api.function_graph_host_label(target), "FX-Map>Quadrant>Pattern")

    def test_fxmap_node_referenced_resource_is_scanned(self):
        target = self.graph()
        quadrant = Node("sbs::fxmap::quadrant", "Quadrant", Property("pattern", "Pattern"),
                        target.state, self.package, "quadrant-1")
        fxmap = SDSBSFxMapGraph([], self.package, [quadrant])
        self.nodes.append(Node("sbs::compositing::fxmaps", "FX-Map",
                               Property("randomseed", "Random seed"), [], self.package,
                               "fxmap-1", referenced=fxmap))
        self.assertEqual(self.api.function_graph_host_label(target), "FX-Map>Quadrant>Pattern")

    def test_same_fxmap_resource_seen_twice_has_one_owner(self):
        target = self.graph()
        quadrant = Node("sbs::fxmap::quadrant", "Quadrant", Property("pattern", "Pattern"),
                        target.state, self.package, "quadrant-1")
        fxmap = SDSBSFxMapGraph([], self.package, [quadrant])
        self.extra_resources.append(fxmap)
        self.nodes.append(Node("sbs::compositing::fxmaps", "FX-Map",
                               Property("randomseed", "Random seed"), [], self.package,
                               "fxmap-1", referenced=fxmap))
        self.assertEqual(self.api.function_graph_host_label(target), "FX-Map>Quadrant>Pattern")

    def test_host_label_uses_same_native_graph_when_child_cannot_read_frame(self):
        target = self.graph()

        class ChildView(Function):
            def getGraphObjects(self):
                raise RuntimeError("property view does not expose frames")

        child_view = ChildView(target.state, self.package)
        child_view.mHandle = target.mHandle
        self.nodes.append(Node("sbs::compositing::hsl", "HSL", Property("hue", "Hue"),
                               target.state, self.package, child=child_view))
        self.assertEqual(self.api.function_graph_host_label(target), "HSL>Hue")

    def test_empty_graphs_in_identical_nodes_are_matched_only_by_identity(self):
        first, second = self.graph(), self.graph()
        self.nodes.extend([
            Node("sbs::compositing::hsl", "HSL", Property("hue", "Hue"), first.state, self.package, "a"),
            Node("sbs::compositing::hsl", "HSL", Property("saturation", "Saturation"), second.state, self.package, "b"),
        ])
        self.assertEqual(self.api.function_graph_host_label(first), "HSL>Hue")
        self.assertEqual(self.api.function_graph_host_label(second), "HSL>Saturation")

    def test_ambiguous_or_unavailable_host_is_not_guessed(self):
        graph = self.graph()
        self.assertIsNone(self.api.function_graph_host_label(graph))
        for node_id in ("a", "b"):
            self.nodes.append(Node("sbs::compositing::hsl", "HSL", Property("hue", "Hue"), graph.state, self.package, node_id))
        self.assertIsNone(self.api.function_graph_host_label(graph))

    def test_labels_refresh_after_display_name_change(self):
        graph = self.graph()
        node = Node("sbs::compositing::hsl", "HSL", Property("hue", "Hue"), graph.state, self.package)
        self.nodes.append(node)
        self.assertEqual(self.api.function_graph_host_label(graph), "HSL>Hue")
        node.prop.label = "色相"
        self.assertEqual(self.api.function_graph_host_label(graph), "HSL>色相")

    def test_known_host_deletion_and_package_close_invalidate_target(self):
        graph = self.graph()
        self.package.getUID = lambda: "package-a"
        opened = [self.package]
        self.api._sd.getContext = lambda: SimpleNamespace(getSDApplication=lambda: SimpleNamespace(
            getPackageMgr=lambda: SimpleNamespace(getUserPackages=lambda: opened)))
        self.nodes.append(Node("sbs::compositing::hsl", "HSL", Property("hue", "Hue"), graph.state, self.package))
        self.assertEqual(self.api.function_graph_host_label(graph), "HSL>Hue")
        key = self.api.graph_key(graph)
        self.assertTrue(self.api.graph_health(graph, key)["available"])
        self.nodes.clear()
        self.assertFalse(self.api.graph_health(graph, key)["available"])
        opened.clear()
        self.assertIn("工程已关闭", self.api.graph_health(graph, key)["reason"])


if __name__ == "__main__":
    unittest.main()
