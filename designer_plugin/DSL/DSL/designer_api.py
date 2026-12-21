"""Small compatibility boundary around Designer's version-dependent API."""

from __future__ import annotations

import re
import json
from collections.abc import Callable
from typing import Any

from .lowering import DESIGNER_ERRORS, DesignerGraphLowerer
from .graph_identity import GraphIdentityRegistry, read_key
from .source_storage import load_node_map, load_source, load_state, save_node_map, save_source


class OutputTypeProbeError(RuntimeError):
    """The current Designer API cannot safely probe the function output type."""


class InputProbeError(RuntimeError):
    """The current Designer API cannot probe a function Get-node input."""



_MARKER_ANNOTATION = "SGID"
_OUTPUT_TYPE_DEFINITIONS = (
    ("bool", "const_bool"),
    ("int", "const_int1"),
    ("int2", "const_int2"),
    ("int3", "const_int3"),
    ("int4", "const_int4"),
    ("float", "const_float1"),
    ("float2", "const_float2"),
    ("float3", "const_float3"),
    ("float4", "const_float4"),
    ("string", "const_string"),
)


class DesignerApi:
    """Provides only the Designer operations required by the early UI shell."""

    def __init__(self, sd_module: Any, ui_manager: Any, qt_ui_manager: Any) -> None:
        self._sd = sd_module
        self._ui_manager = ui_manager
        self._qt_ui_manager = qt_ui_manager
        self._graph_identity_registry = GraphIdentityRegistry(sd_module.api)
        self._known_hosted_keys: set[str] = set()

    def current_graph(self) -> Any:
        return self._ui_manager.getCurrentGraph()

    def selected_graph_nodes(self) -> tuple[Any, ...]:
        """Return the current graph selection without relying on graph-view callbacks."""
        try:
            selection = self._ui_manager.getCurrentGraphSelectedNodes()
            return tuple(selection) if selection is not None else ()
        except DESIGNER_ERRORS:
            return ()

    @staticmethod
    def _node_marker_text(node: Any) -> str:
        """Read the DSL marker from the SGID annotation, falling back to description."""
        try:
            value = node.getAnnotationPropertyValueFromId("SGID")
            if value is not None:
                text = str(value.get() or "")
                if "DSL generated node" in text:
                    return text
        except DESIGNER_ERRORS:
            pass
        try:
            return str(node.getDescription() or "")
        except DESIGNER_ERRORS:
            return ""

    @classmethod
    def source_location_for_node(
        cls,
        node: Any,
        node_map: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, int] | None:
        """Decode the source location stored on a DSL-generated Designer node."""
        if node_map:
            try:
                identifier = node.getIdentifier()
            except DESIGNER_ERRORS:
                identifier = None
            entry = node_map.get(str(identifier)) if identifier is not None else None
            if isinstance(entry, dict) and "line" in entry and "column" in entry:
                return {"line": int(entry["line"]), "column": int(entry["column"])}
        match = re.search(
            r"DSL generated node origin=\d+ line=(\d+) column=(\d+)",
            cls._node_marker_text(node),
        )
        if match is None:
            return None
        return {"line": int(match.group(1)), "column": int(match.group(2))}

    def load_graph_node_map(self, graph: Any) -> dict[str, dict[str, Any]]:
        return load_node_map(graph)

    def compatibility_report(self) -> dict[str, Any]:
        """Probe version-sensitive Designer APIs without mutating the graph."""
        api = getattr(self._sd, "api", None)
        checks = {
            "SDSBSFunctionGraph": hasattr(api, "SDSBSFunctionGraph"),
            "SDGraphObjectFrame": hasattr(api, "SDGraphObjectFrame"),
            "graph_view_callback": hasattr(self._qt_ui_manager, "registerGraphViewCreatedCallback"),
            "graph_view_toolbar": hasattr(self._qt_ui_manager, "addToolbarToGraphView"),
            "main_window": hasattr(self._qt_ui_manager, "getMainWindow"),
        }
        missing = [name for name, available in checks.items() if not available]
        return {
            "designer_api": getattr(api, "__name__", "sd.api") if api is not None else "missing",
            "checks": checks,
            "compatible": not missing,
            "missing": missing,
        }

    def compatibility_diagnostics(self) -> tuple[str, ...]:
        report = self.compatibility_report()
        if report["compatible"]:
            return ("Designer API compatibility check passed.",)
        return (
            "Designer API compatibility check failed: "
            + ", ".join(report["missing"])
            + ". Update Designer or inspect the plugin API boundary.",
        )

    def is_function_graph(self, graph: Any) -> bool:
        return isinstance(graph, self._sd.api.SDSBSFunctionGraph)

    def graph_type_label(self, graph: Any) -> str:
        """Label only graph kinds the public Designer API can prove."""
        if self.is_function_graph(graph):
            # SDSBSFunctionGraph exposes no public reverse link to its owner.
            return "Graph: Function Graph (host unavailable via SDK)"
        return f"Graph: {type(graph).__name__}"

    @staticmethod
    def _output_node(graph: Any) -> Any:
        """Read the single function output across Designer API versions."""
        getter = getattr(graph, "getOutputNode", None)
        if getter is not None:
            return getter()
        getter = getattr(graph, "getOutputNodes", None)
        if getter is None:
            raise OutputTypeProbeError("Designer exposes neither getOutputNode() nor getOutputNodes().")
        nodes = tuple(getter() or ())
        if len(nodes) > 1:
            raise OutputTypeProbeError("Designer reported multiple output nodes for a function graph.")
        return nodes[0] if nodes else None

    def begin_output_type_probe(self, graph: Any) -> Any:
        """Validate that probing can restore the original function output."""
        if not all(hasattr(graph, method) for method in ("newNode", "setOutputNode", "deleteNode")):
            raise OutputTypeProbeError("Designer graph mutation API is incomplete.")
        try:
            return self._output_node(graph)
        except BaseException as error:
            if isinstance(error, OutputTypeProbeError):
                raise
            raise OutputTypeProbeError(f"Unable to read the current output node: {error}") from error

    @staticmethod
    def output_type_definitions() -> tuple[tuple[str, str], ...]:
        return _OUTPUT_TYPE_DEFINITIONS

    @staticmethod
    def create_output_type_probe_node(graph: Any, definition: str) -> Any:
        """Create a temporary output node; caller sets and later removes it."""
        return graph.newNode(f"sbs::function::{definition}")

    @staticmethod
    def set_output_type_probe_node(graph: Any, node: Any) -> None:
        graph.setOutputNode(node, True)

    @classmethod
    def output_type_probe_succeeded(cls, graph: Any, node: Any) -> bool:
        """Confirm that Designer really switched output, including silent failures."""
        current = cls._output_node(graph)
        if current is node:
            return True
        try:
            current_id = current.getIdentifier() if current is not None else None
            node_id = node.getIdentifier() if node is not None else None
        except BaseException:
            return False
        return current_id is not None and node_id is not None and str(current_id) == str(node_id)

    @staticmethod
    def remove_output_type_probe_node(graph: Any, node: Any) -> None:
        try:
            graph.setOutputNode(node, False)
        except BaseException:
            pass
        graph.deleteNode(node)

    @staticmethod
    def restore_output_type_probe(graph: Any, previous_output: Any) -> None:
        if previous_output is not None:
            graph.setOutputNode(previous_output, True)

    def allowed_output_types(self, graph: Any) -> tuple[str, ...]:
        """Synchronously probe output types for callers without a visible UI."""
        previous_output = self.begin_output_type_probe(graph)
        allowed: list[str] = []
        try:
            for type_name, definition in self.output_type_definitions():
                candidate = None
                try:
                    candidate = self.create_output_type_probe_node(graph, definition)
                    self.set_output_type_probe_node(graph, candidate)
                    if self.output_type_probe_succeeded(graph, candidate):
                        allowed.append(type_name)
                except BaseException:
                    pass
                finally:
                    if candidate is not None:
                        try:
                            self.remove_output_type_probe_node(graph, candidate)
                        except BaseException:
                            pass
        finally:
            self.restore_output_type_probe(graph, previous_output)
        return tuple(allowed)

    def function_input_capabilities(self, graph: Any) -> tuple[bool, bool]:
        """Read the graph's verified host route; never insert probe nodes."""
        context = self.function_graph_host_context(graph)
        kind = context["kind"] if context is not None else "function_graph"
        return {
            "fxmap_internal": (True, True),
            "fxmap_external": (False, False),
            "value_processor": (False, True),
            "pixel_processor": (True, True),
            "function_graph": (False, False),
        }[kind]

    def function_graph_pos_context(
        self,
        graph: Any,
        trace: Callable[[str], None] | None = None,
    ) -> tuple[bool, str]:
        """Resolve a function graph's host with a marker that survives wrapper changes."""
        def log(message: str) -> None:
            if trace is not None:
                trace(message)

        category = getattr(self._sd.api, "SDPropertyCategory", None)
        if category is None:
            category = getattr(getattr(self._sd.api, "sdproperty", None), "SDPropertyCategory", None)
        if category is None:
            raise InputProbeError("Designer does not expose SDPropertyCategory.")
        property_categories = tuple(
            getattr(category, name)
            for name in ("Input", "Output", "Annotation")
            if hasattr(category, name)
        )
        try:
            graph_nodes = tuple(graph.getNodes() or ())
            marker_id = str(graph_nodes[0].getIdentifier()) if graph_nodes else None
        except BaseException as error:
            raise InputProbeError(f"Unable to inspect function graph nodes: {error}") from error
        if marker_id is not None:
            log(f"marker node: existing node={marker_id}")
        log(
            "target graph nodes: "
            + ", ".join(self._node_summary(node) for node in graph_nodes)
        )
        log(f"target graph: {self._graph_identity(graph)}")
        try:
            resources = tuple(graph.getPackage().getChildrenResources(True) or ())
        except BaseException as error:
            raise InputProbeError(f"Unable to enumerate graphs in this function's package: {error}") from error
        log(f"package resources: {len(resources)}")
        hosts: list[list[tuple[str, str]]] = []
        visited_graphs: set[object] = set()

        def inspect_property_graph(property_graph: Any, path: list[tuple[str, str]]) -> None:
            graph_identity = getattr(property_graph, "mHandle", None) or id(property_graph)
            if graph_identity in visited_graphs:
                return
            visited_graphs.add(graph_identity)
            try:
                property_nodes = tuple(property_graph.getNodes() or ())
            except BaseException as error:
                log(f"property path {self._host_path(path)}: getNodes failed: {error}")
                return
            property_node_ids = ", ".join(self._node_summary(candidate) for candidate in property_nodes)
            direct_match = self._same_graph(graph, property_graph)
            marker_found = marker_id is not None and any(
                str(candidate.getIdentifier()) == marker_id for candidate in property_nodes
            )
            log(
                f"property path {self._host_path(path)}: nodes=[{property_node_ids}]; "
                f"direct match={direct_match}; marker found={marker_found}"
            )
            if direct_match or marker_found:
                hosts.append(path)
            for function_node in property_nodes:
                for nested_category in property_categories:
                    try:
                        nested_definition = str(function_node.getDefinition().getId())
                        nested_properties = tuple(function_node.getProperties(nested_category) or ())
                    except BaseException:
                        continue
                    for nested_property in nested_properties:
                        try:
                            nested_graph = function_node.getPropertyGraph(nested_property)
                            if nested_graph is not None:
                                inspect_property_graph(
                                    nested_graph,
                                    [*path, (nested_definition, str(nested_property.getId()))],
                                )
                        except BaseException:
                            continue

        for resource_index, resource in enumerate(resources):
            get_nodes = getattr(resource, "getNodes", None)
            if not callable(get_nodes):
                log(f"resource {resource_index}: skipped ({self._graph_identity(resource)}; no getNodes)")
                continue
            try:
                raw_nodes = get_nodes()
                nodes = tuple(raw_nodes) if raw_nodes is not None else ()
            except BaseException as error:
                log(f"resource {resource_index}: getNodes failed: {error}")
                continue
            log(f"resource {resource_index}: {self._graph_identity(resource)}; nodes={len(nodes)}")
            for node in nodes:
                try:
                    properties = tuple(
                        (nested_category, property_definition)
                        for nested_category in property_categories
                        for property_definition in (node.getProperties(nested_category) or ())
                    )
                    definition = node.getDefinition()
                    definition_id = str(definition.getId())
                    definition_label = str(definition.getLabel())
                    node_id = str(node.getIdentifier())
                except BaseException as error:
                    log(f"node: unable to read definition or inputs: {error}")
                    continue
                log(
                    f"node {node_id}: definition={definition_id}, label={definition_label}; "
                    f"input properties={len(properties)}"
                )
                for property_category, property_definition in properties:
                    try:
                        property_graph = node.getPropertyGraph(property_definition)
                        property_id = str(property_definition.getId())
                        if property_graph is None:
                            continue
                        inspect_property_graph(
                            property_graph,
                            [(definition_id, property_id)],
                        )
                    except BaseException as error:
                        log(f"node {node_id}: unable to inspect property graph: {error}")
                        continue
        if not hosts:
            raise InputProbeError("Unable to find this function graph in any node property graph.")
        pos_hosts = {("sbs::compositing::pixelprocessor", "perpixel")}
        for path in hosts:
            root = path[0]
            fxmap_internal = root[0] == "sbs::compositing::fxmaps" and len(path) > 1
            if root in pos_hosts or fxmap_internal:
                return True, self._host_path(path)
        return False, ", ".join(self._host_path(path) for path in hosts)

    def function_graph_owner_key(self, graph: Any) -> str | None:
        """Return a durable key for an embedded Function Graph.

        Designer reuses a single Function Graph child view while the user
        moves between node properties.  That view ID is therefore *not* a
        graph identity.  The public SDK does expose the owning package's
        resources, each node instance identifier and each property graph, so
        use that owner route when it can be resolved unambiguously.

        A route is intentionally returned only when exactly one property graph
        matches.  Falling back to the regular resource identity is safer than
        silently merging two graphs when an SDK version cannot prove ownership.
        """
        category = getattr(self._sd.api, "SDPropertyCategory", None)
        if category is None:
            category = getattr(getattr(self._sd.api, "sdproperty", None), "SDPropertyCategory", None)
        if category is None:
            return None
        property_categories = tuple(
            getattr(category, name)
            for name in ("Input", "Output", "Annotation")
            if hasattr(category, name)
        )
        if not property_categories:
            return None
        try:
            graph_nodes = tuple(graph.getNodes() or ())
            marker_id = str(graph_nodes[0].getIdentifier()) if graph_nodes else None
            package = graph.getPackage()
            resources = tuple(package.getChildrenResources(True) or ())
        except BaseException:
            return None

        matches: set[tuple[str, ...]] = set()
        visited_graphs: set[object] = set()

        def node_token(node: Any, index: int) -> str:
            try:
                identifier = str(node.getIdentifier() or "")
                if identifier:
                    return identifier
            except BaseException:
                pass
            try:
                definition = str(node.getDefinition().getId() or "")
            except BaseException:
                definition = "<definition unavailable>"
            return f"index:{index}:{definition}"

        def inspect_property_graph(property_graph: Any, route: tuple[str, ...]) -> None:
            graph_identity = getattr(property_graph, "mHandle", None)
            if graph_identity is None:
                graph_identity = id(property_graph)
            if graph_identity in visited_graphs:
                return
            visited_graphs.add(graph_identity)
            try:
                property_nodes = tuple(property_graph.getNodes() or ())
            except BaseException:
                return
            direct_match = self._same_graph(graph, property_graph)
            marker_found = marker_id is not None and any(
                str(candidate.getIdentifier()) == marker_id for candidate in property_nodes
            )
            if direct_match or marker_found:
                matches.add(route)
            for function_index, function_node in enumerate(property_nodes):
                function_token = node_token(function_node, function_index)
                for nested_category in property_categories:
                    try:
                        nested_properties = tuple(function_node.getProperties(nested_category) or ())
                    except BaseException:
                        continue
                    for nested_property in nested_properties:
                        try:
                            nested_graph = function_node.getPropertyGraph(nested_property)
                            property_id = str(nested_property.getId())
                        except BaseException:
                            continue
                        if nested_graph is not None:
                            inspect_property_graph(
                                nested_graph,
                                (*route, f"node:{function_token}", f"property:{property_id}"),
                            )

        for resource_index, resource in enumerate(resources):
            get_nodes = getattr(resource, "getNodes", None)
            if not callable(get_nodes):
                continue
            try:
                nodes = tuple(get_nodes() or ())
            except BaseException:
                continue
            resource_token = self._resource_token(resource, resource_index)
            for node_index, node in enumerate(nodes):
                owner_node_token = node_token(node, node_index)
                for property_category in property_categories:
                    try:
                        properties = tuple(node.getProperties(property_category) or ())
                    except BaseException:
                        continue
                    for property_definition in properties:
                        try:
                            property_graph = node.getPropertyGraph(property_definition)
                            property_id = str(property_definition.getId())
                        except BaseException:
                            continue
                        if property_graph is not None:
                            inspect_property_graph(
                                property_graph,
                                (
                                    f"resource:{resource_token}",
                                    f"node:{owner_node_token}",
                                    f"property:{property_id}",
                                ),
                            )
        if len(matches) != 1:
            return None
        package_token = self._package_token(package)
        return "owner:" + json.dumps(
            {"package": package_token, "route": next(iter(matches))},
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )

    @staticmethod
    def sampling_available_for_host(host: str) -> bool:
        """Apply the host-context rule for sample nodes."""
        if "sbs::compositing::pixelprocessor.perpixel" in host:
            return True
        if "sbs::compositing::valueprocessor.function" in host:
            return True
        if "sbs::compositing::fxmaps." not in host:
            return False
        # FX-Map's outer parameter functions do not expose sampling. The
        # nested function graphs owned by its internal nodes do.
        return " -> " in host

    def function_graph_host_context(self, graph: Any) -> dict[str, Any] | None:
        details: dict[str, Any] = {}
        return details if self.function_graph_host_label(graph, details=details) is not None else None

    def function_graph_host_label(self, graph: Any, trace: list[str] | None = None,
                                  details: dict[str, Any] | None = None,
                                  parameter_owners: list[Any] | None = None) -> str | None:
        """Read the owner route and labels by matching the persisted UUID.

        Labels are presentation only; they never participate in tab identity.
        A nested property's missing identity marker must not stop traversal;
        within one scan, its exact native graph handle can identify a child.
        """
        def log(message: str) -> None:
            if trace is not None and len(trace) < 100:
                trace.append(message)

        try:
            target = read_key(graph)
            if target is None:
                log("target has no DSL identity marker")
                return None
            resources = tuple(graph.getPackage().getChildrenResources(True) or ())
        except Exception as error:
            log(f"target/package unavailable: {type(error).__name__}: {error}")
            return None
        log(f"package resources={len(resources)}; target={target}")
        category = getattr(self._sd.api, "SDPropertyCategory", None)
        if category is None:
            category = getattr(getattr(self._sd.api, "sdproperty", None), "SDPropertyCategory", None)
        categories = tuple(getattr(category, name) for name in ("Input", "Output", "Annotation")
                           if hasattr(category, name))
        matches: dict[tuple[object, str], dict[str, Any]] = {}
        parameter_matches: dict[object, Any] = {}
        comp_graph_type = getattr(self._sd.api, "SDSBSCompGraph", ())
        remaining = 4096
        complete = True

        def label(obj: Any, fallback: str) -> str:
            try:
                return str(obj.getLabel() or fallback)
            except Exception:
                return fallback

        def is_fxmap_graph(resource: Any) -> bool:
            # The SDK exposes the internal FX-Map as SDSBSFxMapGraph, a
            # separate SDGraph resource rather than an ordinary property graph.
            try:
                return resource.getClassName() == "SDSBSFxMapGraph"
            except Exception:
                return type(resource).__name__ == "SDSBSFxMapGraph"

        def route_label(resource: Any, steps: tuple[tuple[str, str, str, str, str], ...]) -> str:
            fxmap_path = is_fxmap_graph(resource) or any(
                definition_id == "sbs::compositing::fxmaps"
                for definition_id, _, _, _, _ in steps
            )
            parts: list[str] = []
            if fxmap_path:
                parts.append("FX-Map")
            for index, (definition_id, node_label, prop_id, prop_label, node_id) in enumerate(steps):
                if definition_id != "sbs::compositing::fxmaps":
                    parts.append(node_label)
                primary_function = (
                    definition_id == "sbs::compositing::pixelprocessor" and prop_id == "perpixel"
                ) or (
                    definition_id == "sbs::compositing::valueprocessor" and prop_id == "function"
                )
                fxmap_container = definition_id == "sbs::compositing::fxmaps" and (
                    index < len(steps) - 1 or not prop_id
                )
                if not primary_function and not fxmap_container:
                    parts.append(prop_label)
            return ">".join(parts)

        def visit(owner_graph: Any, resource: Any,
                  steps: tuple[tuple[str, str, str, str, str], ...],
                  route: tuple[str, ...], depth: int,
                  ancestors: frozenset[object] = frozenset(),
                  parameter_graph: Any = None) -> None:
            nonlocal remaining, complete
            if depth > 24 or remaining <= 0:
                complete = False
                return
            identity = getattr(owner_graph, "mHandle", None)
            identity = identity if identity is not None else id(owner_graph)
            if identity in ancestors:
                return
            ancestors = ancestors | {identity}
            remaining -= 1
            try:
                nodes = tuple(owner_graph.getNodes() or ())
            except Exception as error:
                log(f"resource route {'/'.join(route)} getNodes failed: {type(error).__name__}: {error}")
                if parameter_owners is not None and parameter_graph is not None:
                    complete = False
                return
            if is_fxmap_graph(owner_graph):
                log(f"FX-Map resource route {'/'.join(route)} nodes={len(nodes)}")
            for index, node in enumerate(nodes):
                try:
                    definition = node.getDefinition()
                    definition_id = str(definition.getId())
                    node_id = str(node.getIdentifier() or index)
                    node_label = label(definition, definition_id.rsplit("::", 1)[-1])
                except Exception:
                    if parameter_owners is not None and parameter_graph is not None:
                        complete = False
                    continue
                for group in categories:
                    try:
                        properties = tuple(node.getProperties(group) or ())
                    except Exception:
                        if parameter_owners is not None and parameter_graph is not None:
                            complete = False
                        continue
                    for prop in properties:
                        try:
                            child = node.getPropertyGraph(prop)
                            if child is None:
                                continue
                            prop_id = str(prop.getId())
                        except Exception:
                            continue
                        child_steps = (*steps, (definition_id, node_label, prop_id,
                                                label(prop, prop_id), node_id))
                        child_route = (*route, node_id, str(group), prop_id)
                        try:
                            child_key = read_key(child)
                        except Exception:
                            child_key = None
                        if child_key == target or (
                            child_key is None and self._same_graph(graph, child)
                        ):
                            if parameter_graph is not None:
                                root_handle = getattr(parameter_graph, "mHandle", None)
                                parameter_matches[root_handle if root_handle is not None else id(parameter_graph)] = parameter_graph
                            owner_identity = getattr(node, "mHandle", None)
                            matched_label = route_label(resource, child_steps)
                            root_definition, _, root_property, _, _ = child_steps[0]
                            fxmap_internal = is_fxmap_graph(resource) or (
                                root_definition == "sbs::compositing::fxmaps" and len(child_steps) > 1
                            )
                            if fxmap_internal:
                                kind = "fxmap_internal"
                            elif root_definition == "sbs::compositing::fxmaps":
                                kind = "fxmap_external"
                            elif root_definition == "sbs::compositing::pixelprocessor" and root_property == "perpixel":
                                kind = "pixel_processor"
                            elif root_definition == "sbs::compositing::valueprocessor" and root_property == "function":
                                kind = "value_processor"
                            else:
                                kind = "function_graph"
                            matches[(owner_identity if owner_identity is not None else id(node), prop_id)] = {
                                "label": matched_label,
                                "kind": kind,
                                "route": tuple((definition_id, property_id)
                                               for definition_id, _, property_id, _, _ in child_steps),
                            }
                            log(f"matched {'/'.join(child_route)} -> {matched_label}")
                        else:
                            visit(child, resource, child_steps, child_route, depth + 1, ancestors, parameter_graph)

                if definition_id == "sbs::compositing::fxmaps":
                    # FX-Map nodes can expose their internal graph as a
                    # referenced SDSBSFxMapGraph instead of a property graph.
                    try:
                        referenced = node.getReferencedResource()
                    except Exception:
                        if parameter_owners is not None and parameter_graph is not None:
                            complete = False
                        referenced = None
                    if referenced is not None and is_fxmap_graph(referenced):
                        log(f"FX-Map node {node_id} exposes referenced SDSBSFxMapGraph")
                        reference_steps = (*steps, (definition_id, node_label, "", "", node_id))
                        visit(referenced, referenced, reference_steps,
                              (*route, node_id, "reference"), depth + 1, ancestors, parameter_graph)

        for index, resource in enumerate(resources):
            visit(resource, resource, (), (str(index),), 0,
                  parameter_graph=resource if isinstance(resource, comp_graph_type) else None)
        if not complete:
            return None  # An incomplete scan cannot prove a unique owner.
        if parameter_owners is not None:
            parameter_owners.extend(parameter_matches.values())
        if len(matches) == 1:
            self._known_hosted_keys.add(target)
            context = next(iter(matches.values()))
            if details is not None:
                details.update(context)
            return str(context["label"])
        log(f"owner matches={len(matches)}; scan_complete={complete}")
        return None

    def graph_parameter_owner(self, graph: Any) -> Any:
        """Resolve the owning Substance graph by the existing UUID/handle traversal."""
        from .graph_parameters import GraphParameterError
        owners: list[Any] = []
        self.function_graph_host_label(graph, parameter_owners=owners)
        if len(owners) != 1:
            raise GraphParameterError("parameter_owner_unresolved",
                                      "Cannot prove one owning Substance graph; standalone or ambiguous function graphs are unsupported.")
        return owners[0]

    def read_graph_parameters(self, owner: Any) -> dict[str, Any]:
        from .graph_parameters import GraphParameters
        return GraphParameters(self._sd.api).read(owner)

    def create_graph_parameter(self, owner: Any, spec: dict[str, Any]) -> dict[str, Any]:
        from .graph_parameters import GraphParameters
        return GraphParameters(self._sd.api).create(owner, spec)

    def graph_health(self, graph: Any, expected_key: str) -> dict[str, Any]:
        """Check only a registered graph, never open/switch/create tabs."""
        try:
            if read_key(graph) != expected_key:
                raise RuntimeError("图身份已改变或源码 Frame 已删除，请重新打开该图的 DSL。")
            graph.getNodes()
            package_uid = graph.getPackage().getUID()
            application = self._sd.getContext().getSDApplication()
            packages = application.getPackageMgr().getUserPackages()
            if not any(item.getUID() == package_uid for item in packages):
                raise RuntimeError("工程已关闭。")
            if expected_key in self._known_hosted_keys and self.function_graph_host_label(graph) is None:
                raise RuntimeError("宿主节点已删除或无法确认宿主。")
            return {"available": True, "reason": ""}
        except Exception as error:
            return {"available": False, "reason": str(error)}

    def designer_version(self) -> str:
        try:
            return str(self._sd.getContext().getSDApplication().getVersion())
        except Exception:
            return "unavailable"

    @staticmethod
    def _same_graph(first: Any, second: Any) -> bool:
        """Compare SDK graph wrappers without treating shared URLs as identity."""
        if first is second:
            return True
        first_handle = getattr(first, "mHandle", None)
        second_handle = getattr(second, "mHandle", None)
        return first_handle is not None and first_handle == second_handle

    @staticmethod
    def _graph_identity(graph: Any) -> str:
        if graph is None:
            return "none"
        handle = getattr(graph, "mHandle", None)
        try:
            url = graph.getUrl()
        except BaseException:
            url = "<unavailable>"
        try:
            identifier = graph.getIdentifier()
        except BaseException:
            identifier = "<unavailable>"
        return f"type={type(graph).__name__}, id={identifier}, handle={handle!r}, url={url}"

    @staticmethod
    def _node_summary(node: Any) -> str:
        try:
            identifier = str(node.getIdentifier())
        except BaseException:
            identifier = "<id unavailable>"
        try:
            definition = str(node.getDefinition().getId())
        except BaseException:
            definition = "<definition unavailable>"
        return f"{identifier}:{definition}"

    @staticmethod
    def _host_path(path: list[tuple[str, str]]) -> str:
        return " -> ".join(f"{definition_id}.{property_id}" for definition_id, property_id in path)

    @staticmethod
    def _resource_token(resource: Any, index: int) -> str:
        for getter_name in ("getUrl", "getIdentifier", "getFilePath"):
            getter = getattr(resource, getter_name, None)
            if not callable(getter):
                continue
            try:
                value = str(getter() or "")
            except BaseException:
                continue
            if value:
                return value
        return f"index:{index}"

    @staticmethod
    def _package_token(package: Any) -> str:
        for getter_name in ("getUID", "getFilePath"):
            getter = getattr(package, getter_name, None)
            if not callable(getter):
                continue
            try:
                value = str(getter() or "")
            except BaseException:
                continue
            if value:
                return value
        return "<package identity unavailable>"

    def _string_value(self, text: str) -> Any:
        factory = getattr(self._sd.api, "SDValueString", None)
        if factory is None:
            factory = getattr(getattr(self._sd.api, "sdvalue", None), "SDValueString", None)
        if factory is None:
            raise InputProbeError("Designer does not expose SDValueString.")
        return factory.sNew(text)

    @staticmethod
    def _annotation_text(node: Any, property_id: str) -> str | None:
        value = node.getAnnotationPropertyValueFromId(property_id)
        if value is None:
            return None
        raw = value.get() if hasattr(value, "get") else value
        return str(raw) if raw is not None else None

    @staticmethod
    def _input_text(node: Any, property_id: str) -> str | None:
        try:
            value = node.getInputPropertyValueFromId(property_id)
        except BaseException:
            return None
        if value is None:
            return None
        raw = value.get() if hasattr(value, "get") else value
        return str(raw) if raw is not None else None

    def unregister_callback(self, callback_id: int) -> None:
        self._qt_ui_manager.unregisterCallback(callback_id)

    def lower_graph_ir(self, graph: Any, graph_ir: dict[str, Any]) -> int:
        known = set(load_node_map(graph))
        lowerer = DesignerGraphLowerer(self._sd, graph, known_identifiers=known)
        count = lowerer.lower(graph_ir)
        node_map = lowerer.node_map()
        if node_map:
            save_node_map(self._sd.api, graph, node_map)
        return count

    def main_window(self) -> Any:
        return self._qt_ui_manager.getMainWindow()

    def graph_key(self, graph: Any) -> str:
        """Return an identity stable across SDK wrapper instances.

        ``SDUIMgr.getCurrentGraph()`` and
        ``getGraphFromGraphViewID()`` can return separate Python wrappers for
        the same resource.  Their native handles are not a durable resource
        identity across all Designer API paths, so use the documented resource
        URL first.  Function-graph identifiers are often empty, therefore a
        handle is only a last-resort identity when the SDK cannot expose a URL.
        """
        if callable(getattr(graph, "getGraphObjects", None)):
            marker_key = read_key(graph)
            if marker_key:
                return marker_key
        owner_key = self.function_graph_owner_key(graph)
        if owner_key is not None:
            return owner_key

        for getter, label in (
            (getattr(graph, "getUrl", None), "url"),
            (getattr(graph, "getIdentifier", None), "id"),
        ):
            if callable(getter):
                try:
                    value = str(getter() or "")
                    if value:
                        if label == "url":
                            return f"url:{value}"
                        identifier = value
                        break
                except BaseException:
                    pass
        else:
            identifier = ""

        if identifier:
            package_path = ""
            owner_getter = getattr(graph, "getPackage", None)
            if callable(owner_getter):
                try:
                    owner = owner_getter()
                    package_path = str(getattr(owner, "getFilePath", lambda: "")() or "")
                except BaseException:
                    pass
            return f"package:{package_path}|id:{identifier}" if package_path else f"id:{identifier}"

        handle = getattr(graph, "mHandle", None)
        if handle is not None:
            return f"handle:{handle}"
        return f"object:{id(graph)}"

    def ensure_editor_graph_key(self, graph: Any) -> str:
        """Called only on explicit DSL opening; never fall back to API handles."""
        return self._graph_identity_registry.ensure(graph)

    def mcp_graph_key(self, graph: Any) -> str | None:
        """Read-only MCP routing must never use transient handle/owner guesses."""
        return read_key(graph)

    def load_graph_source(self, graph: Any) -> str | None:
        return load_source(graph)

    def load_graph_state(self, graph: Any) -> dict[str, Any]:
        return load_state(graph)

    def save_graph_source(
        self,
        graph: Any,
        source: str,
        *,
        last_successful_source: str | None = None,
        graph_ir: dict[str, Any] | None = None,
        agent_session: list[dict[str, str]] | None = None,
        agent_history: list[dict[str, str]] | None = None,
    ) -> None:
        save_source(
            self._sd.api,
            graph,
            source,
            last_successful_source=last_successful_source,
            graph_ir=graph_ir,
            state_update={
                key: value
                for key, value in (("agent_session", agent_session), ("agent_history", agent_history))
                if value is not None
            }
            or None,
        )
