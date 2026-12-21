"""Lower compiler Graph IR into native Substance Designer function nodes."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

try:
    from .compiler import native_large_designer_layout, native_validate_designer_graph_ir
except ImportError:
    from compiler import native_large_designer_layout, native_validate_designer_graph_ir

try:
    from .source_storage import FRAME_TITLE, _FRAME_POSITION, _FRAME_SIZE
except ImportError:
    from source_storage import FRAME_TITLE, _FRAME_POSITION, _FRAME_SIZE


def _designer_exception_types() -> tuple[type[BaseException], ...]:
    """Designer's APIException derives from BaseException, not Exception."""
    types: list[type[BaseException]] = [AttributeError, TypeError]
    try:
        from sd.api import APIException  # type: ignore[import-not-found]

        types.append(APIException)
    except ImportError:
        pass
    return tuple(types)


DESIGNER_ERRORS = _designer_exception_types()


def refresh_designer_errors(sd_module: Any) -> None:
    """Register the live APIException type once the sd package is loaded."""
    global DESIGNER_ERRORS
    candidate = getattr(getattr(sd_module, "api", None), "APIException", None)
    if (
        isinstance(candidate, type)
        and issubclass(candidate, BaseException)
        and candidate not in DESIGNER_ERRORS
    ):
        DESIGNER_ERRORS = (*DESIGNER_ERRORS, candidate)

_MARKER = "DSL generated node"
_MARKER_ANNOTATION = "SGID"
MAX_GENERATED_NODES = 4096
MAX_PORT_AWARE_LAYOUT_NODES = 512
MIN_LAYOUT_NODE_GAP_Y = 400.0
_OUTPUT_PROPERTY = "unique_filter_output"
_BINARY_DEFINITIONS = {
    "Add": "add",
    "Subtract": "sub",
    "Multiply": "mul",
    "Divide": "div",
    "Modulo": "mod",
    "Less": "lr",
    "LessEqual": "lreq",
    "Greater": "gt",
    "GreaterEqual": "gteq",
    "Equal": "eq",
    "NotEqual": "noteq",
    "And": "and",
    "Or": "or",
}
_UNARY_DEFINITIONS = {"Negate": "neg", "Not": "not"}
_MATH_FUNCTIONS = {
    "abs": "abs",
    "min": "min",
    "max": "max",
    "pow": "pow",
    "pow2": "pow2",
    "sqrt": "sqrt",
    "floor": "floor",
    "ceil": "ceil",
    "sin": "sin",
    "cos": "cos",
    "tan": "tan",
    "exp": "exp",
    "log": "log",
    "log2": "log2",
    "atan2": "atan2",
    "cartesian": "cartesian",
    "rand": "rand",
}
_INPUT_DEFINITIONS = {
    "get_bool": "get_bool",
    "get_int": "get_integer1",
    "get_int2": "get_integer2",
    "get_int3": "get_integer3",
    "get_int4": "get_integer4",
    "get_float": "get_float1",
    "get_float2": "get_float2",
    "get_float3": "get_float3",
    "get_float4": "get_float4",
    "get_string": "get_string",
}
_BUILTIN_VARIABLES = {
    "$time", "$pos", "$sizelog2", "$size", "$physicalsize",
    "$normalformat", "$tiling", "$pixelratio", "$uvtile",
}
class GraphLoweringError(RuntimeError):
    """An actionable failure while translating Graph IR to Designer nodes."""

    code = "DSL3001"
    suggestion = "Check the generated Graph IR and Designer node definitions."

    def __init__(self, message: str, *, code: str = "DSL3001", suggestion: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        if suggestion is not None:
            self.suggestion = suggestion


class DesignerGraphLowerer:
    """Creates a replacement set of plugin-owned function nodes."""

    def __init__(
        self,
        sd_module: Any,
        graph: Any,
        known_identifiers: frozenset[str] | set[str] | None = None,
    ) -> None:
        self._api = sd_module.api
        self._graph = graph
        self._known_identifiers = frozenset(known_identifiers or ())
        self._created: list[Any] = []
        self._nodes: dict[int, Any] = {}
        self._ir_nodes: dict[int, dict[str, Any]] = {}
        self._skipped: set[int] = set()
        self._constant_vectors: dict[int, list[Any]] = {}
        self._depth_cache: dict[int, int] = {}
        self._depth_rows: dict[int, int] = {}
        self._created_origins: list[tuple[Any, int]] = []
        self._positions: dict[int, tuple[float, float]] = {}
        self._synthetic_parents: dict[int, int] = {}
        self._node_map: dict[str, dict[str, Any]] = {}
        self._node_ids_by_object: dict[int, int] = {}
        # Object identities remain valid while lowering. Keep the destination
        # property too: a plain edge cannot distinguish the upper ``a`` port
        # from the lower ``b`` port of a function node.
        self._node_edges: list[tuple[int, int, str]] = []
        self._input_variables: list[tuple[Any, str]] = []

    def lower(self, graph_ir: dict[str, Any]) -> int:
        ordered_nodes = self._validate(graph_ir)
        previous_nodes = self._generated_nodes()
        previous_output = self._output_node()
        try:
            for node in ordered_nodes:
                if node["id"] in self._skipped:
                    continue
                lowered = self._lower_node(node)
                self._nodes[node["id"]] = lowered
                # Output is an IR alias for the producer, not a Designer node.
                # Retain the producer's identity so it is not laid out twice.
                if node["kind"] != "Output":
                    temporary_id = self._node_ids_by_object.get(id(lowered))
                    if temporary_id is not None and temporary_id != node["id"]:
                        self._nodes.pop(temporary_id, None)
                        self._ir_nodes.pop(temporary_id, None)
                        self._synthetic_parents.pop(temporary_id, None)
                    self._node_ids_by_object[id(lowered)] = node["id"]
            output = self._nodes[graph_ir["output"]]
            self._graph.setOutputNode(output, True)
            if len(ordered_nodes) <= MAX_PORT_AWARE_LAYOUT_NODES:
                self._apply_layout()
            else:
                self._apply_large_graph_layout()
            self._record_layout_positions()
            if previous_nodes:
                self._delete_nodes(previous_nodes)
                remaining = {id(node) for node in self._graph.getNodes()}
                if any(id(node) in remaining for node in previous_nodes):
                    raise GraphLoweringError("Designer did not remove the previous DSL nodes.")
            # Deleting the previous generation can cause Designer to refresh
            # graph geometry. Reapply the complete layout only after every
            # structural graph mutation has finished.
            self._write_all_positions()
            self._rewrite_input_variables()
            self._position_source_frame()
        except BaseException as error:
            self._delete_nodes(reversed(self._created))
            if previous_output is not None:
                try:
                    self._graph.setOutputNode(previous_output, True)
                except BaseException:
                    pass
            if isinstance(error, GraphLoweringError):
                raise
            raise GraphLoweringError(f"Designer refused generated nodes: {error}") from error

        return len(self._created)

    def node_map(self) -> dict[str, dict[str, Any]]:
        """Identifier-to-source-location entries for the nodes created this run."""
        return dict(self._node_map)

    def _record_layout_positions(self) -> None:
        """Persist the exact coordinates assigned during lowering for diagnostics."""
        for node_id, position in self._positions.items():
            identifier = self._node_identifier(self._nodes.get(node_id)) if node_id in self._nodes else None
            if identifier is None:
                continue
            entry = self._node_map.setdefault(identifier, {"origin": node_id})
            entry["position"] = {"x": float(position[0]), "y": float(position[1])}

    def _generated_nodes(self) -> list[Any]:
        result = []
        for node in self._graph.getNodes():
            try:
                marker = self._read_marker_text(node)
                if _MARKER in marker:
                    result.append(node)
                    continue
                identifier = self._node_identifier(node)
                if identifier is not None and identifier in self._known_identifiers:
                    result.append(node)
            except DESIGNER_ERRORS:
                continue
        return result

    def _output_node(self) -> Any | None:
        """Read the prior output when the installed Designer version exposes it."""
        try:
            return self._graph.getOutputNode()
        except DESIGNER_ERRORS:
            return None

    def _validate(self, graph_ir: dict[str, Any]) -> list[dict[str, Any]]:
        native_error = native_validate_designer_graph_ir(graph_ir)
        if native_error:
            raise GraphLoweringError(native_error)
        if not isinstance(graph_ir, dict) or not isinstance(graph_ir.get("nodes"), list):
            raise GraphLoweringError("Compiler did not return a valid Graph IR payload.")
        nodes = graph_ir["nodes"]
        if len(nodes) > MAX_GENERATED_NODES:
            raise GraphLoweringError(
                f"Graph IR contains {len(nodes)} nodes; the limit is {MAX_GENERATED_NODES}."
            )
        self._ir_nodes = {node.get("id"): node for node in nodes if isinstance(node, dict)}
        self._depth_cache.clear()
        self._depth_rows.clear()
        self._constant_vectors.clear()
        self._synthetic_parents.clear()
        if len(self._ir_nodes) != len(nodes):
            raise GraphLoweringError("Graph IR contains malformed or duplicate node identifiers.")
        if graph_ir.get("output") not in self._ir_nodes:
            raise GraphLoweringError("Graph IR does not reference a valid output node.")

        supported = {
            "Constant",
            "Input",
            "Function",
            "Set",
            "IsDefined",
            "Sequence",
            "While",
            "BinaryOperation",
            "UnaryOperation",
            "Conditional",
            "ScalarMultiplication",
            "Swizzle",
            "VectorCompose",
            "MatrixExpansion",
            "ConvertIntToFloat",
            "Sample",
            "Dot",
            "Output",
        }
        for index, node in enumerate(nodes):
            if node.get("id") != index:
                raise GraphLoweringError("Graph IR nodes must be ordered by contiguous identifiers.")
            kind = node.get("kind")
            if kind not in supported:
                raise GraphLoweringError(f"Graph IR node {index} has unsupported kind '{kind}'.")
            inputs = node.get("inputs")
            if not isinstance(inputs, list) or any(input_id not in self._ir_nodes for input_id in inputs):
                raise GraphLoweringError(f"Graph IR node {index} has an invalid input reference.")
            if any(input_id >= index for input_id in inputs):
                raise GraphLoweringError(f"Graph IR node {index} is not topologically ordered.")
            if kind == "Input" and node.get("function") not in _INPUT_DEFINITIONS:
                raise GraphLoweringError(f"Unsupported Designer input function '{node.get('function')}'.")
            if kind == "Function" and node.get("name") not in (*_MATH_FUNCTIONS, "decode_snorm"):
                raise GraphLoweringError(f"Unsupported Designer function '{node.get('name')}'.")
            if kind == "BinaryOperation" and node.get("operator") not in _BINARY_DEFINITIONS:
                raise GraphLoweringError(f"Unsupported binary operator '{node.get('operator')}'.")
            if kind == "UnaryOperation" and node.get("operator") not in _UNARY_DEFINITIONS:
                raise GraphLoweringError(f"Unsupported unary operator '{node.get('operator')}'.")
            if kind == "Conditional" and len(node["inputs"]) != 3:
                raise GraphLoweringError("Conditional nodes require condition, if, and else inputs.")
            if kind == "Set" and (
                len(node["inputs"]) != 1 or not isinstance(node.get("identifier"), str)
                or not node["identifier"]
            ):
                raise GraphLoweringError("Set nodes require one input and a non-empty identifier.")
            if kind == "IsDefined" and (
                node["inputs"] or not isinstance(node.get("identifier"), str)
                or not node["identifier"]
            ):
                raise GraphLoweringError("IsDefined nodes require no inputs and a non-empty identifier.")
            if kind == "Sequence" and len(node["inputs"]) != 2:
                raise GraphLoweringError("Sequence nodes require first and last inputs.")
            if kind == "While":
                if len(node["inputs"]) != 3:
                    raise GraphLoweringError("While nodes require init, condition, and loop inputs.")
                try:
                    int(node["max_iterations"])
                except (KeyError, TypeError, ValueError) as error:
                    raise GraphLoweringError(
                        "While nodes require a literal integer iteration limit."
                    ) from error
            if kind == "Sample":
                self._sample_parameters(node)
            if kind == "VectorCompose":
                self._vector_components(node)
        input_uses = {node_id: [] for node_id in self._ir_nodes}
        for node in nodes:
            for input_index, input_id in enumerate(node["inputs"]):
                input_uses[input_id].append((node, input_index))
        self._skipped = {
            node_id
            for node_id, uses in input_uses.items()
            if uses
            and self._ir_nodes[node_id]["kind"] == "Constant"
            and all(use[0]["kind"] == "Sample" and use[1] in (1, 2) for use in uses)
        }
        # Matrix literals are compile-time containers. Rust expands every
        # matrix-vector multiply into VectorCompose and Dot nodes, so no
        # native Designer matrix node should be created.
        self._skipped.update(
            node_id for node_id, node in self._ir_nodes.items()
            if node.get("kind") == "MatrixExpansion"
        )
        self._collect_constant_vectors(input_uses)
        reachable = set()
        pending = [graph_ir["output"]]
        while pending:
            node_id = pending.pop()
            if node_id in reachable:
                continue
            reachable.add(node_id)
            pending.extend(self._ir_nodes[node_id].get("inputs", ()))
        self._skipped.update(node_id for node_id in self._ir_nodes if node_id not in reachable)
        return nodes

    def _collect_constant_vectors(self, input_uses: dict[int, list[tuple[dict[str, Any], int]]]) -> None:
        """Collapse literal vector constructors into Designer vector constants.

        The compiler keeps scalar components in Graph IR to preserve source
        mapping and make macro expansion inspectable. Designer does not need
        those intermediate nodes when every component is a literal.
        """
        for node_id, node in self._ir_nodes.items():
            if node.get("kind") != "VectorCompose":
                continue
            values = self._literal_vector_values(node)
            if values is not None:
                self._constant_vectors[node_id] = values

        for node_id, uses in input_uses.items():
            if not uses or self._ir_nodes[node_id].get("kind") != "Constant":
                continue
            if all(
                target.get("kind") == "MatrixExpansion"
                or target.get("id") in self._constant_vectors
                for target, _ in uses
            ):
                self._skipped.add(node_id)

        # Do not materialize a literal vector when every consumer immediately
        # expands it into scalar math. The scalar literals are recovered by
        # _component(), so this avoids a redundant const_floatN node.

    def _literal_vector_values(self, node: dict[str, Any]) -> list[Any] | None:
        target_dimension = self._dimension(node["type"])
        values: list[Any] = []
        for input_id in node["inputs"]:
            input_node = self._ir_nodes[input_id]
            if input_node.get("kind") != "Constant" or self._dimension(input_node["type"]) != 1:
                return None
            values.append(input_node["value"])
        if len(values) == 1:
            values *= target_dimension
        if len(values) < target_dimension:
            values.extend("0" for _ in range(target_dimension - len(values)))
        if len(values) != target_dimension:
            return None
        return values

    def _lower_node(self, node: dict[str, Any]) -> Any:
        kind = node["kind"]
        if kind == "Constant":
            return self._constant_node(node["type"], node["value"], node["id"])
        if kind == "Input":
            result = self._new_node(_INPUT_DEFINITIONS[node["function"]], node["id"])
            identifier = self._designer_identifier(node["identifier"])
            self._set_input_variable(result, identifier)
            self._input_variables.append((result, identifier))
            return result
        if kind == "Function":
            if node["name"] == "decode_snorm":
                return self._decode_snorm(node)
            return self._math_function(node)
        if kind == "Set":
            result = self._new_node("set", node["id"])
            self._connect(node["inputs"][0], result, "value")
            self._set_value(result, "__constant__", "string", node["identifier"])
            return result
        if kind == "IsDefined":
            result = self._new_node("isdefined", node["id"])
            self._set_value(result, "__constant__", "string", node["identifier"])
            return result
        if kind == "Sequence":
            result = self._new_node("sequence", node["id"])
            self._connect(node["inputs"][0], result, "seqin")
            self._connect(node["inputs"][1], result, "seqlast")
            return result
        if kind == "While":
            result = self._new_node("while", node["id"])
            self._connect(node["inputs"][0], result, "init")
            self._connect(node["inputs"][1], result, "cond")
            self._connect(node["inputs"][2], result, "loop")
            self._set_value(result, "__constant__", "int", node["max_iterations"])
            return result
        if kind == "BinaryOperation":
            result = self._new_node(_BINARY_DEFINITIONS[node["operator"]], node["id"])
            self._connect(node["inputs"][0], result, "a")
            self._connect(node["inputs"][1], result, "b")
            return result
        if kind == "UnaryOperation":
            result = self._new_node(_UNARY_DEFINITIONS[node["operator"]], node["id"])
            self._connect(node["inputs"][0], result, "a")
            return result
        if kind == "Conditional":
            result = self._new_node("ifelse", node["id"])
            self._connect(node["inputs"][0], result, "condition")
            self._connect(node["inputs"][1], result, "ifpath")
            self._connect(node["inputs"][2], result, "elsepath")
            return result
        if kind == "ScalarMultiplication":
            result = self._new_node("mulscalar", node["id"])
            self._connect(node["inputs"][0], result, "a")
            self._connect(node["inputs"][1], result, "scalar")
            return result
        if kind == "Swizzle":
            return self._swizzle(node)
        if kind == "VectorCompose":
            return self._compose_vector(node)
        if kind == "ConvertIntToFloat":
            dimension = self._dimension(node["type"])
            result = self._new_node(f"tofloat{'' if dimension == 1 else dimension}", node["id"])
            self._connect(node["inputs"][0], result, "value")
            return result
        if kind == "Sample":
            result = self._new_node("samplecol" if node["color"] else "samplelum", node["id"])
            self._connect(node["inputs"][0], result, "pos")
            index, filtering = self._sample_parameters(node)
            self._set_value(result, "__constant__", "int2", [index, filtering])
            return result
        if kind == "Dot":
            result = self._new_node("dot", node["id"])
            self._connect(node["inputs"][0], result, "a")
            self._connect(node["inputs"][1], result, "b")
            return result
        if kind == "Output":
            return self._nodes[node["inputs"][0]]
        raise GraphLoweringError(f"Unhandled Graph IR kind '{kind}'.")

    def _swizzle(self, node: dict[str, Any]) -> Any:
        pattern = node["pattern"]
        type_name = node["type"]
        dimension = self._dimension(type_name)
        definition = f"{'i' if type_name.startswith('int') else ''}swizzle{dimension}"
        result = self._new_node(definition, node["id"])
        self._connect(node["inputs"][0], result, "vector")
        indices = [{"x": 0, "r": 0, "y": 1, "g": 1, "z": 2, "b": 2, "w": 3, "a": 3}[component] for component in pattern]
        self._set_value(result, "__constant__", f"int{'' if dimension == 1 else dimension}", indices if dimension > 1 else indices[0])
        return result

    def _compose_vector(self, node: dict[str, Any]) -> Any:
        literal_values = self._constant_vectors.get(node["id"])
        if literal_values is not None:
            return self._constant_node(node["type"], literal_values, node["id"])
        components = self._vector_components(node)
        if len(components) == 1 and self._dimension(self._ir_nodes[components[0]]["type"]) == 1:
            components *= self._dimension(node["type"])
        supplied = sum(self._dimension(self._ir_nodes[input_id]["type"]) for input_id in components)
        target = self._dimension(node["type"])
        while supplied < target:
            components.append(self._zero_component(node["type"], node["id"]))
            supplied += 1
        return self._build_vector(node["type"], components, node["id"])

    def _zero_component(self, type_name: str, origin_id: int) -> int:
        is_int = type_name.startswith("int")
        node = self._constant_node("int" if is_int else "float", "0", origin_id)
        return self._register_synthetic(node, is_int, 1, parent_id=origin_id)

    def _build_vector(self, type_name: str, inputs: list[int], origin_id: int) -> Any:
        target_dimension = self._dimension(type_name)
        if len(inputs) == 1 and self._dimension(self._ir_nodes[inputs[0]]["type"]) == target_dimension:
            return self._nodes[inputs[0]]
        component_total = sum(self._dimension(self._ir_nodes[input_id]["type"]) for input_id in inputs)
        if component_total != target_dimension:
            raise GraphLoweringError(f"Cannot compose {type_name} from {component_total} components.")
        if len(inputs) == 2:
            return self._vector_node(type_name, inputs[0], inputs[1], origin_id)

        split = len(inputs) - 1
        prefix = self._build_vector(self._type_name(type_name.startswith("int"), component_total - self._dimension(self._ir_nodes[inputs[-1]]["type"])), inputs[:split], origin_id)
        prefix_id = self._register_synthetic(
            prefix,
            type_name.startswith("int"),
            component_total - self._dimension(self._ir_nodes[inputs[-1]]["type"]),
            parent_id=origin_id,
        )
        return self._vector_node(type_name, prefix_id, inputs[-1], origin_id)

    def _vector_node(self, type_name: str, first_input: int, second_input: int, origin_id: int) -> Any:
        dimension = self._dimension(type_name)
        definition = f"{'ivector' if type_name.startswith('int') else 'vector'}{dimension}"
        result = self._new_node(definition, origin_id)
        self._connect(first_input, result, "componentsin")
        self._connect(second_input, result, "componentslast")
        return result

    def _register_synthetic(
        self, node: Any, is_int: bool, dimension: int, *, parent_id: int | None = None
    ) -> int:
        node_id = self._node_ids_by_object[id(node)]
        self._ir_nodes[node_id]["type"] = self._type_name(is_int, dimension)
        if parent_id is not None:
            self._synthetic_parents[node_id] = parent_id
        return node_id

    def _decode_snorm(self, node: dict[str, Any]) -> Any:
        input_id = node["inputs"][0]
        type_name = node["type"]
        dimension = self._dimension(type_name)
        two = self._constant_node("float", "2.0", node["id"])
        if dimension == 1:
            multiplied = self._new_node("mul", node["id"])
            self._connect(input_id, multiplied, "a")
            self._connect_node(two, multiplied, "b")
        else:
            multiplied = self._new_node("mulscalar", node["id"])
            self._connect(input_id, multiplied, "a")
            self._connect_node(two, multiplied, "scalar")
        one = self._constant_node(type_name, [1.0] * dimension if dimension > 1 else "1.0", node["id"])
        result = self._new_node("sub", node["id"])
        self._connect_node(multiplied, result, "a")
        self._connect_node(one, result, "b")
        return result

    def _math_function(self, node: dict[str, Any]) -> Any:
        name = node["name"]
        result = self._new_node(_MATH_FUNCTIONS[name], node["id"])
        ports = {
            "abs": ("a",),
            "min": ("a", "b"),
            "max": ("a", "b"),
            "pow": ("a", "b"),
            "pow2": ("a",),
            "sqrt": ("a",),
            "floor": ("a",),
            "ceil": ("a",),
            "sin": ("a",),
            "cos": ("a",),
            "tan": ("a",),
            "exp": ("a",),
            "log": ("a",),
            "log2": ("a",),
            "atan2": ("a",),
            "cartesian": ("rho", "theta"),
            "rand": ("a",),
        }[name]
        for input_id, port in zip(node["inputs"], ports):
            self._connect(input_id, result, port)
        return result

    def _sample_parameters(self, node: dict[str, Any]) -> tuple[int, int]:
        if len(node["inputs"]) != 3:
            raise GraphLoweringError("Sampling requires position, input index, and filtering arguments.")
        return (
            self._integer_constant(node["inputs"][1]),
            self._integer_constant(node["inputs"][2]),
        )

    def _integer_constant(self, node_id: int) -> int:
        node = self._ir_nodes[node_id]
        if node.get("kind") != "Constant" or node.get("type") != "int":
            raise GraphLoweringError("Sampling input index and filtering must be integer constants.")
        return int(node["value"])

    def _vector_components(self, node: dict[str, Any]) -> list[int]:
        components = list(node["inputs"])
        supplied = sum(self._dimension(self._ir_nodes[input_id]["type"]) for input_id in components)
        target = self._dimension(node["type"])
        if 0 < supplied <= target:
            return components
        raise GraphLoweringError(f"Cannot compose {node['type']} from {supplied} components.")

    def _constant_node(self, type_name: str, value: Any, origin_id: int) -> Any:
        if type_name == "float":
            definition = "const_float1"
        elif type_name == "int":
            definition = "const_int1"
        else:
            definition = f"const_{type_name}"
        result = self._new_node(definition, origin_id)
        self._set_value(result, "__constant__", type_name, value)
        return result

    def _new_node(self, definition_suffix: str, origin_id: int) -> Any:
        node = self._graph.newNode(f"sbs::function::{definition_suffix}")
        self._created.append(node)
        self._created_origins.append((node, origin_id))
        # Helper nodes do not have a Graph IR id. Give every created object a
        # temporary id so it enters the same layout graph as normal nodes.
        layout_id = -len(self._created)
        self._nodes[layout_id] = node
        self._node_ids_by_object[id(node)] = layout_id
        self._ir_nodes[layout_id] = {
            "id": layout_id,
            "kind": "Synthetic",
            "type": "float",
        }
        self._synthetic_parents[layout_id] = origin_id
        origin = self._ir_nodes.get(origin_id, {})
        line = origin.get("line")
        column = origin.get("column")
        location = f" line={line} column={column}" if line is not None and column is not None else ""
        self._apply_marker(node, f"{_MARKER} origin={origin_id}{location}")
        identifier = self._node_identifier(node)
        if identifier is None:
            if _MARKER not in self._read_marker_text(node):
                raise GraphLoweringError(
                    f"Cannot track the generated node '{definition_suffix}': "
                    "Designer exposes neither its identifier nor an ownership marker.",
                    suggestion="Update Substance Designer or report the missing node identifier support.",
                )
        else:
            entry: dict[str, Any] = {"origin": origin_id}
            if line is not None and column is not None:
                entry["line"] = int(line)
                entry["column"] = int(column)
            self._node_map[str(identifier)] = entry
        return node

    @staticmethod
    def _node_identifier(node: Any) -> str | None:
        try:
            identifier = node.getIdentifier()
        except DESIGNER_ERRORS:
            return None
        text = str(identifier) if identifier is not None else ""
        return text or None

    def _string_value(self, text: str) -> Any:
        factory = getattr(self._api, "SDValueString", None)
        if factory is None:
            factory = getattr(getattr(self._api, "sdvalue", None), "SDValueString", None)
        if factory is None:
            return None
        try:
            return factory.sNew(text)
        except DESIGNER_ERRORS:
            return None

    def _apply_marker(self, node: Any, text: str) -> None:
        """Best effort: SGID annotation or description. Tracking relies on identifiers."""
        value = self._string_value(text)
        if value is not None:
            try:
                node.setAnnotationPropertyValueFromId(_MARKER_ANNOTATION, value)
                return
            except BaseException:
                pass
        try:
            node.setDescription(text)
        except BaseException:
            pass

    @staticmethod
    def _read_marker_text(node: Any) -> str:
        try:
            value = node.getAnnotationPropertyValueFromId(_MARKER_ANNOTATION)
            if value is not None:
                return str(value.get() or "")
        except DESIGNER_ERRORS:
            pass
        try:
            return str(node.getDescription() or "")
        except DESIGNER_ERRORS:
            return ""

    def _apply_layout(self) -> None:
        """Statement-clustered layout: every source statement becomes a compact
        mini pyramid; clusters are arranged in a reading-order grid."""
        self._positions.clear()
        self._depth_rows.clear()
        nodes = [node for node in self._ir_nodes.values() if node.get("id", -1) >= 0]
        output_id = max((node_id for node_id, node in self._ir_nodes.items() if node.get("kind") == "Output"), default=None)
        consumers_by_id: dict[int, list[int]] = {}
        for target in nodes:
            for input_id in target.get("inputs", ()):
                consumers_by_id.setdefault(input_id, []).append(target["id"])

        y_constraints: dict[int, list[float]] = {}
        y_values: dict[int, float] = {output_id: 0.0} if output_id is not None else {}
        # Propagate port anchors once through the already-topological IR. The
        # previous relaxation appended the same constraints on every pass,
        # causing Y coordinates to drift indefinitely on fan-out graphs.
        for target in sorted(nodes, key=lambda item: item["id"], reverse=True):
            target_id = target["id"]
            if target_id not in y_values:
                continue
            for input_index, source_id in enumerate(target.get("inputs", ())):
                # A shared value is a branch root. Its own placement must not
                # be pulled around by every later consumer's port geometry.
                if len(consumers_by_id.get(source_id, ())) > 1:
                    continue
                desired = y_values[target_id] + self._port_offset(target, input_index)
                y_constraints.setdefault(source_id, []).append(desired)
                y_values[source_id] = sum(y_constraints[source_id]) / len(y_constraints[source_id])
        for node_id, parent_id in self._synthetic_parents.items():
            y_values[node_id] = y_values.get(parent_id, 0.0) + 120.0

        created_objects = {id(node) for node in self._created}
        neighbors: dict[int, set[int]] = {}
        for node_id, node in self._ir_nodes.items():
            for input_id in node.get("inputs", ()):
                if input_id in self._ir_nodes and input_id not in self._skipped:
                    neighbors.setdefault(node_id, set()).add(input_id)
                    neighbors.setdefault(input_id, set()).add(node_id)

        clusters: dict[object, list[int]] = {}
        for node_id, node in self._nodes.items():
            if id(node) not in created_objects:
                continue
            if self._ir_nodes.get(node_id, {}).get("kind") == "Output":
                continue
            clusters.setdefault(self._node_line(node_id), []).append(node_id)

        ordered_keys = sorted((key for key in clusters if key is not None))
        if None in clusters:
            ordered_keys.append(None)

        # Assign clusters to levels with ALAP (as-late-as-possible) scheduling:
        # every statement sits directly left of its consumers, so chains never
        # span more than one level band and no edge skips a band.
        cluster_of_node = {
            node_id: key for key in ordered_keys for node_id in clusters[key]
        }
        cluster_consumers: dict[object, set[object]] = {key: set() for key in ordered_keys}
        cluster_layout_consumers: dict[object, set[object]] = {key: set() for key in ordered_keys}
        for node_id, node in self._ir_nodes.items():
            consumer_cluster = cluster_of_node.get(node_id)
            if consumer_cluster is None:
                continue
            for input_id in node.get("inputs", ()):
                producer_cluster = cluster_of_node.get(input_id)
                if producer_cluster is not None and producer_cluster != consumer_cluster:
                    cluster_consumers[producer_cluster].add(consumer_cluster)
                    if len(consumers_by_id.get(input_id, ())) == 1:
                        cluster_layout_consumers[producer_cluster].add(consumer_cluster)

        # ordered_keys follows statement order, which is a topological order
        # (variables are defined before use); reversed, every consumer is done.
        cluster_levels: dict[object, int] = {}
        for key in reversed(ordered_keys):
            consumer_levels = [
                cluster_levels[consumer]
                for consumer in cluster_consumers[key]
                if consumer in cluster_levels
            ]
            cluster_levels[key] = (min(consumer_levels) - 1) if consumer_levels else 0
        shallowest = min(cluster_levels.values(), default=0)
        if shallowest < 0:
            for key in cluster_levels:
                cluster_levels[key] -= shallowest

        level_rows: dict[int, list[object]] = {}
        for key in ordered_keys:
            level_rows.setdefault(cluster_levels[key], []).append(key)
        ordered_keys = [
            key
            for level in sorted(level_rows)
            for key in sorted(level_rows[level], key=lambda item: (item is None, item if item is not None else 0))
        ]

        local_layouts = {
            key: self._layout_region(clusters[key], neighbors, y_values)
            for key in ordered_keys
        }

        # Arrange clusters as vertical stacks grouped by dependency level:
        # every cross-cluster edge flows strictly left-to-right.
        cluster_extents = {
            key: (
                min((y for _, y in local_layouts[key].values()), default=0.0),
                max((y for _, y in local_layouts[key].values()), default=0.0),
                max((x for x, _ in local_layouts[key].values()), default=0.0),
            )
            for key in ordered_keys
        }
        statement_order = {key: index for index, key in enumerate(ordered_keys)}
        # Keep dependency columns compact while leaving enough room for the
        # widest ordinary node cluster.
        gap_x = 450.0
        gap_y = 500.0
        cluster_y: dict[object, float] = {}
        level_order: dict[int, list[object]] = {}
        for level in sorted(set(cluster_levels.values())):
            level_order[level] = [
                key for key in ordered_keys if cluster_levels[key] == level
            ]

        def repack_levels() -> None:
            """Anchor clusters to port-derived Y, then resolve local collisions."""
            for level in sorted(level_order):
                keys = level_order[level]
                desired: dict[object, float] = {}
                for key in keys:
                    layout = local_layouts[key]
                    local_center = sum(y for _, y in layout.values()) / max(len(layout), 1)
                    source_values = [y_values.get(node_id, 0.0) for node_id in layout]
                    desired[key] = (
                        sum(source_values) / len(source_values) - local_center
                        if source_values else -local_center
                    )
                cursor: float | None = None
                for key in sorted(keys, key=lambda item: (desired[item], statement_order[item])):
                    min_y, max_y, _ = cluster_extents[key]
                    candidate = desired[key]
                    if cursor is not None:
                        candidate = max(candidate, cursor - min_y)
                    cluster_y[key] = candidate
                    cursor = candidate + max_y + gap_y

        # Order sibling statement clusters by the vertical centers of the
        # clusters they feed. This reduces crossings between independent
        # expressions while preserving source order as a stable tie-breaker.
        repack_levels()
        for _ in range(6):
            for level in sorted(level_order, reverse=True):
                keys = level_order[level]

                def target_y(key: object) -> float:
                    targets = [
                        cluster_y[other]
                        for other in cluster_layout_consumers[key]
                        if other in cluster_y
                    ]
                    sources = [
                        cluster_y[other]
                        for other in ordered_keys
                        if key in cluster_layout_consumers[other] and other in cluster_y
                    ]
                    values = targets or sources
                    return sum(values) / len(values) if values else float(statement_order[key])

                level_order[level] = sorted(
                    keys,
                    key=lambda key: (target_y(key), statement_order[key]),
                )
            repack_levels()

        # Columns are independent horizontal lanes. Resolve only actual
        # adjacent-lane collisions; do not stack complete levels globally.
        column_widths = {
            level: max(cluster_extents[key][2] for key in keys)
            for level, keys in level_order.items()
        }
        column_x: dict[int, float] = {}
        x_cursor = 0.0
        for level in sorted(column_widths):
            column_x[level] = x_cursor
            x_cursor += column_widths[level] + gap_x

        for _ in range(8):
            moved = False
            for left_level, right_level in zip(sorted(column_x), sorted(column_x)[1:]):
                left_keys = level_order[left_level]
                right_keys = level_order[right_level]
                for right_key in right_keys:
                    right_min_y, right_max_y, right_width = cluster_extents[right_key]
                    right_x = column_x[right_level] + (column_widths[right_level] - right_width) / 2.0
                    for left_key in left_keys:
                        left_min_y, left_max_y, left_width = cluster_extents[left_key]
                        left_x = column_x[left_level] + (column_widths[left_level] - left_width) / 2.0
                        if abs(right_x - left_x) >= gap_x:
                            continue
                        left_top = cluster_y[left_key] + left_min_y
                        left_bottom = cluster_y[left_key] + left_max_y
                        right_top = cluster_y[right_key] + right_min_y
                        right_bottom = cluster_y[right_key] + right_max_y
                        if right_top < left_bottom and left_top < right_bottom:
                            cluster_y[right_key] = left_bottom + gap_y - right_min_y
                            moved = True
            if not moved:
                break

        x_offset = 0.0
        for level in sorted(set(cluster_levels.values())):
            level_keys = level_order[level]
            column_width = max(cluster_extents[key][2] for key in level_keys)
            for key in level_keys:
                layout = local_layouts[key]
                min_y, _, cluster_width = cluster_extents[key]
                for node_id, (local_x, local_y) in layout.items():
                    self._positions[node_id] = (
                        x_offset + local_x,
                        cluster_y[key] + (local_y - min_y),
                    )
            x_offset += column_width + gap_x

        # A cluster can share an X column with another level because its local
        # layout starts at x=0. Resolve collisions at cluster granularity so
        # an entire source statement moves together instead of creating a
        # vertical waterfall one node at a time.
        placed_clusters: dict[object, list[int]] = {}
        for node_id in self._positions:
            placed_clusters.setdefault(cluster_of_node.get(node_id), []).append(node_id)
        by_x: dict[float, dict[object, list[int]]] = {}
        for node_id, (node_x, _node_y) in self._positions.items():
            cluster = cluster_of_node.get(node_id)
            by_x.setdefault(round(node_x, 3), {}).setdefault(cluster, []).append(node_id)
        for groups in by_x.values():
            extents = []
            for cluster, node_ids in groups.items():
                if cluster is None:
                    continue
                extents.append((min(self._positions[node_id][1] for node_id in node_ids), cluster, node_ids))
            extents.sort()
            previous_bottom: float | None = None
            for top, cluster, node_ids in extents:
                bottom = max(self._positions[node_id][1] for node_id in node_ids)
                shift = 0.0 if previous_bottom is None else max(0.0, previous_bottom + 500.0 - top)
                if shift:
                    for node_id in placed_clusters[cluster]:
                        node_x, node_y = self._positions[node_id]
                        self._positions[node_id] = (node_x, node_y + shift)
                    bottom += shift
                previous_bottom = bottom
        self._align_connected_ports()
        self._position_unmapped_created_nodes()
        self._separate_same_x_positions()
        self._straighten_linear_chains()
        for node_id, position in self._positions.items():
            self._set_node_position(self._nodes[node_id], position)

    def _align_connected_ports(self) -> None:
        """Keep sources for one function node in the same top-to-bottom order
        as its input ports after statement-cluster packing."""
        port_rows = {
            "condition": -120.0,
            "a": -100.0,
            "componentsin": -100.0,
            "ifpath": 0.0,
            "b": 100.0,
            "scalar": 100.0,
            "componentslast": 100.0,
            "elsepath": 120.0,
        }
        incoming: dict[int, list[tuple[int, str]]] = {}
        for source_object, target_object, property_id in self._node_edges:
            source_id = self._node_ids_by_object.get(source_object)
            target_id = self._node_ids_by_object.get(target_object)
            if source_id in self._positions and target_id in self._positions:
                incoming.setdefault(target_id, []).append((source_id, property_id))
        for target_id, edges in incoming.items():
            target_x, target_y = self._positions[target_id]
            sources = [
                (source_id, property_id)
                for source_id, property_id in edges
                if self._positions[source_id][0] < target_x and property_id in port_rows
            ]
            if len(sources) < 2:
                continue
            # Only adjust a vertical source lane. Different columns are already
            # handled by the layered layout and moving them would create bends.
            columns = {self._positions[source_id][0] for source_id, _ in sources}
            if len(columns) != 1:
                continue
            for source_id, property_id in sources:
                source_x, _source_y = self._positions[source_id]
                self._positions[source_id] = (source_x, target_y + port_rows[property_id])

    def _straighten_linear_chains(self) -> None:
        """Make unbranched one-input chains visually horizontal.

        A barycenter pass is useful for branches, but it can leave a small
        vertical drift on chains such as ``sample -> swizzle -> neg``. Only
        nodes with exactly one incoming and one outgoing layout edge are
        adjusted, so branch and merge geometry remains controlled by ports.
        """
        incoming: dict[int, list[int]] = {}
        outgoing: dict[int, list[int]] = {}
        for source_object, target_object, _property_id in self._node_edges:
            source_id = self._node_ids_by_object.get(source_object)
            target_id = self._node_ids_by_object.get(target_object)
            if source_id not in self._positions or target_id not in self._positions:
                continue
            outgoing.setdefault(source_id, []).append(target_id)
            incoming.setdefault(target_id, []).append(source_id)

        visited: set[int] = set()
        for node_id in self._positions:
            if node_id in visited:
                continue
            if len(incoming.get(node_id, ())) == 1 and len(outgoing.get(node_id, ())) == 1:
                continue
            chain = [node_id]
            cursor = node_id
            while len(outgoing.get(cursor, ())) == 1:
                next_id = outgoing[cursor][0]
                if len(incoming.get(next_id, ())) != 1 or next_id in chain:
                    break
                chain.append(next_id)
                cursor = next_id
            if len(chain) < 2:
                visited.update(chain)
                continue
            visited.update(chain)
            y = sorted(self._positions[item][1] for item in chain)[len(chain) // 2]
            for item in chain:
                x, _old_y = self._positions[item]
                self._positions[item] = (x, y)

    def _separate_same_x_positions(self) -> None:
        """Resolve intra-cluster nodes that share a column and Y coordinate."""
        by_x: dict[float, list[int]] = {}
        for node_id, (x, _y) in self._positions.items():
            by_x.setdefault(round(x, 3), []).append(node_id)
        for node_ids in by_x.values():
            node_ids.sort(key=lambda node_id: (self._positions[node_id][1], node_id))
            previous_y: float | None = None
            for node_id in node_ids:
                x, y = self._positions[node_id]
                if previous_y is not None and y < previous_y + MIN_LAYOUT_NODE_GAP_Y:
                    y = previous_y + MIN_LAYOUT_NODE_GAP_Y
                    self._positions[node_id] = (x, y)
                previous_y = y

    def _write_all_positions(self) -> None:
        for node_id, position in self._positions.items():
            self._set_node_position(self._nodes[node_id], position)

    def _rewrite_input_variables(self) -> None:
        for node, identifier in self._input_variables:
            self._set_input_variable(node, identifier)

    def _position_unmapped_created_nodes(self) -> None:
        """Place lowering-created helper nodes that have no standalone IR id."""
        positioned_objects = {id(self._nodes[node_id]) for node_id in self._positions}
        origin_positions = {
            node_id: position
            for node_id, position in self._positions.items()
            if node_id >= 0
        }
        helpers_by_origin: dict[int, list[Any]] = {}
        for node, origin_id in self._created_origins:
            if id(node) not in positioned_objects:
                helpers_by_origin.setdefault(origin_id, []).append(node)
        for origin_id, helpers in helpers_by_origin.items():
            base_x, base_y = origin_positions.get(origin_id, (0.0, 0.0))
            for row, node in enumerate(helpers):
                position = self._helper_position(node, positioned_objects, base_x, base_y, row)
                synthetic_id = -len(self._positions) - 1
                while synthetic_id in self._positions:
                    synthetic_id -= 1
                self._positions[synthetic_id] = position
                self._nodes[synthetic_id] = node
                positioned_objects.add(id(node))

    def _helper_position(
        self,
        node: Any,
        positioned_objects: set[int],
        fallback_x: float,
        fallback_y: float,
        row: int,
    ) -> tuple[float, float]:
        """Place a helper immediately left of its real Designer consumers."""
        positions_by_object = {
            id(self._nodes[node_id]): position
            for node_id, position in self._positions.items()
        }
        visiting: set[int] = set()

        def downstream(object_id: int) -> tuple[tuple[float, float], int] | None:
            if object_id in positions_by_object:
                return positions_by_object[object_id], 0
            if object_id in visiting:
                return None
            visiting.add(object_id)
            targets = [target for source, target, _property_id in self._node_edges if source == object_id]
            candidates = [result for target in targets if (result := downstream(target)) is not None]
            visiting.remove(object_id)
            if not candidates:
                return None
            target_position, distance = min(candidates, key=lambda result: result[0][0])
            return target_position, distance + 1

        result = downstream(id(node))
        if result is not None:
            target_position, distance = result
            return (
                target_position[0] - 620.0 * distance,
                target_position[1] + row * MIN_LAYOUT_NODE_GAP_Y,
            )
        return (fallback_x - 620.0, fallback_y + row * MIN_LAYOUT_NODE_GAP_Y)


    def _node_line(self, node_id: int) -> object:
        """Source statement line a generated node belongs to (synthetics follow
        their parent)."""
        line = self._ir_nodes.get(node_id, {}).get("line")
        if line is not None:
            return line
        parent = self._synthetic_parents.get(node_id)
        if parent is not None:
            return self._node_line(parent)
        return None

    def _layout_region(
        self,
        region_ids: list[int],
        neighbors: dict[int, set[int]],
        y_values: dict[int, float],
    ) -> dict[int, tuple[float, float]]:
        """Compact layered pyramid for one statement, in local coordinates."""
        region = set(region_ids)
        positions: dict[int, tuple[float, float]] = {}

        def region_inputs(node_id: int) -> list[int]:
            target_object = id(self._nodes[node_id])
            return [
                self._node_ids_by_object[source_object]
                for source_object, target, _property_id in self._node_edges
                if target == target_object
                and source_object in self._node_ids_by_object
                and self._node_ids_by_object[source_object] in region
            ]

        # region_ids follow node creation order, which is a topological order:
        # every input already has its depth when its consumer is visited.
        depth: dict[int, int] = {}
        for node_id in region_ids:
            best = 0
            for input_id in region_inputs(node_id):
                if input_id in region:
                    best = max(best, depth.get(input_id, 0) + 1)
            depth[node_id] = best

        consumers: dict[int, list[int]] = {}
        for node_id in region_ids:
            for input_id in region_inputs(node_id):
                if input_id in region:
                    consumers.setdefault(input_id, []).append(node_id)
        columns_map = dict(depth)
        for detached_id, consumer_ids in consumers.items():
            node = self._ir_nodes.get(detached_id, {})
            is_detached = node.get("kind") == "Constant" or detached_id < 0
            if not is_detached or len(consumer_ids) != 1:
                continue
            consumer = consumer_ids[0]
            columns_map[detached_id] = max(0, columns_map.get(consumer, 1) - 1)

        layers: dict[int, list[int]] = {}
        for node_id in region_ids:
            if self._ir_nodes.get(node_id, {}).get("kind") == "Output":
                continue
            layers.setdefault(columns_map.get(node_id, 0), []).append(node_id)
        for layer in layers.values():
            layer.sort(key=lambda node_id: (y_values.get(node_id, 0.0), node_id))

        def pack_column(column: int, ordered_ids: list[int]) -> None:
            y = 0.0
            for node_id in ordered_ids:
                positions[node_id] = (float(column * 620), y)
                # Designer node heights vary by definition; leave enough room
                # for the tallest function nodes and their port labels.
                y += 500.0

        for column, layer in sorted(layers.items()):
            pack_column(column, layer)

        node_columns = {node_id: column for column, layer in layers.items() for node_id in layer}

        def consumer_port_offset(source_id: int, target_id: int) -> float:
            source_object = id(self._nodes[source_id])
            target_object = id(self._nodes[target_id])
            property_id = next(
                (
                    port
                    for source, target, port in self._node_edges
                    if source == source_object and target == target_object
                ),
                "",
            )
            # Function graph ports are listed top-to-bottom in this order.
            # Unknown ports remain centered instead of guessing an API order.
            return {
                "a": -100.0,
                "componentsin": -100.0,
                "condition": -120.0,
                "ifpath": 0.0,
                "b": 100.0,
                "scalar": 100.0,
                "componentslast": 100.0,
                "elsepath": 120.0,
            }.get(property_id, 0.0)

        def barycenter(node_id: int) -> float:
            my_column = node_columns.get(node_id)
            values = []
            for other in region_inputs(node_id):
                if other in positions and abs(node_columns.get(other, my_column) - my_column) <= 1:
                    values.append(positions[other][1])
            for other in consumers.get(node_id, ()):
                if other in positions and abs(node_columns.get(other, my_column) - my_column) <= 1:
                    values.append(positions[other][1] + consumer_port_offset(node_id, other))
            if values:
                return sum(values) / len(values)
            return y_values.get(node_id, 0.0)

        for iteration in range(8):
            column_order = sorted(layers) if iteration % 2 == 0 else sorted(layers, reverse=True)
            for column in column_order:
                layers[column].sort(key=barycenter)
                pack_column(column, layers[column])

        adjacent_edges: dict[int, set[tuple[int, int]]] = {}
        for right_id in region_ids:
            right_column = node_columns.get(right_id)
            for left_id in region_inputs(right_id):
                if left_id not in region:
                    continue
                left_column = node_columns.get(left_id)
                if right_column is not None and left_column is not None and right_column - left_column == 1:
                    adjacent_edges.setdefault(left_column, set()).add((left_id, right_id))

        def pair_crossings(left_ids: list[int], right_ids: list[int], edge_set: set[tuple[int, int]]) -> int:
            ranks = {node_id: index for index, node_id in enumerate(right_ids)}
            sequence = [
                ranks[right_id]
                for left_id in left_ids
                for right_id in right_ids
                if (left_id, right_id) in edge_set
            ]
            inversions = 0
            for index, value in enumerate(sequence):
                for later in sequence[index + 1 :]:
                    if later < value:
                        inversions += 1
            return inversions

        def sift_side(fixed_ids: list[int], moving_ids: list[int], edge_set: set[tuple[int, int]]) -> list[int]:
            best = list(moving_ids)
            best_count = pair_crossings(fixed_ids, best, edge_set)
            for index in range(len(moving_ids)):
                base = best.copy()
                node_id = base.pop(index)
                for position in range(len(base) + 1):
                    if position == index:
                        continue
                    trial = base.copy()
                    trial.insert(position, node_id)
                    count = pair_crossings(fixed_ids, trial, edge_set)
                    if count < best_count:
                        best_count = count
                        best = trial
            return best

        for column in sorted(adjacent_edges):
            edge_set = adjacent_edges[column]
            if not edge_set or column + 1 not in layers:
                continue
            for _ in range(4):
                layers[column + 1] = sift_side(layers[column], layers[column + 1], edge_set)
                pack_column(column + 1, layers[column + 1])
                layers[column] = sift_side(layers[column + 1], layers[column], {(r, l) for l, r in edge_set})
                pack_column(column, layers[column])

        for layer in layers.values():
            if len(layer) < 2:
                continue
            ys = sorted(positions[node_id][1] for node_id in layer)
            delta = -ys[len(ys) // 2]
            if delta:
                for node_id in layer:
                    x, y = positions[node_id]
                    positions[node_id] = (x, y + delta)
        return positions

    def _apply_large_graph_layout(self) -> None:
        """Use a bounded stable grid when port-aware relaxation would be expensive."""
        self._positions.clear()
        layout_nodes = []
        for node_id in self._nodes:
            node = dict(self._ir_nodes.get(node_id, {}))
            node["id"] = node_id
            node["synthetic_parent"] = self._synthetic_parents.get(node_id)
            layout_nodes.append(node)
        native_positions = native_large_designer_layout(layout_nodes)
        if native_positions is not None:
            self._positions.update(native_positions)
            self._separate_same_x_positions()
            for node_id, position in self._positions.items():
                self._set_node_position(self._nodes[node_id], position)
            return
        layers: dict[int, list[int]] = {}
        for node_id, node in self._nodes.items():
            if self._ir_nodes.get(node_id, {}).get("kind") != "Output":
                layers.setdefault(self._node_depth(node_id), []).append(node_id)
        for depth, layer in sorted(layers.items()):
            for row, node_id in enumerate(sorted(layer)):
                position = (float(depth * 400), float(row * 260))
                self._positions[node_id] = position
        self._separate_same_x_positions()
        for node_id, position in self._positions.items():
            self._set_node_position(self._nodes[node_id], position)

    @staticmethod
    def _median(values: list[int]) -> float:
        if not values:
            return 0.0
        values = sorted(values)
        middle = len(values) // 2
        if len(values) % 2:
            return float(values[middle])
        return (values[middle - 1] + values[middle]) / 2.0

    def _barycenter(self, node_id: int) -> float:
        positions = [
            self._positions[input_id][1]
            for input_id in self._ir_nodes.get(node_id, {}).get("inputs", ())
            if input_id in self._positions
        ]
        return sum(positions) / len(positions) if positions else 0.0

    @staticmethod
    def _port_offset(node: dict[str, Any], input_index: int) -> float:
        kind = node.get("kind")
        if kind in {"BinaryOperation", "ScalarMultiplication", "Dot"}:
            return -100.0 if input_index == 0 else 100.0
        if kind == "Conditional":
            return (-120.0, 0.0, 120.0)[input_index]
        if kind == "VectorCompose":
            return -80.0 if input_index == 0 else 80.0
        return 0.0

    def _position_value(self, position: tuple[float, float]) -> Any:
        base_types = getattr(self._api, "sdbasetypes", self._api)
        return base_types.float2(*position)

    @staticmethod
    def _read_position_value(value: Any) -> tuple[float, float] | None:
        for x_value, y_value in (
            (getattr(value, "x", None), getattr(value, "y", None)),
            (getattr(value, "getX", lambda: None)(), getattr(value, "getY", lambda: None)()),
        ):
            try:
                result = (float(x_value), float(y_value))
            except (TypeError, ValueError):
                continue
            return result
        components = getattr(value, "components", None)
        if components is not None:
            try:
                return (float(components[0]), float(components[1]))
            except (IndexError, KeyError, TypeError, ValueError):
                pass
        try:
            return (float(value[0]), float(value[1]))
        except (IndexError, KeyError, TypeError, ValueError):
            return None

    def _set_node_position(self, node: Any, position: tuple[float, float]) -> None:
        """Write and verify coordinates so Designer defaults cannot go unnoticed."""
        node.setPosition(self._position_value(position))
        get_position = getattr(node, "getPosition", None)
        if not callable(get_position):
            return
        actual = self._read_position_value(get_position())
        if actual is None or abs(actual[0] - position[0]) > 0.01 or abs(actual[1] - position[1]) > 0.01:
            identifier = self._node_identifier(node) or "<unknown>"
            raise RuntimeError(
                f"Designer did not retain position ({position[0]}, {position[1]}) "
                f"for generated node {identifier}; read back {actual}."
            )

    def _position_source_frame(self) -> None:
        base_types = getattr(self._api, "sdbasetypes", self._api)
        try:
            graph_objects = self._graph.getGraphObjects()
        except DESIGNER_ERRORS:
            return
        for graph_object in graph_objects:
            try:
                if graph_object.getTitle() != FRAME_TITLE:
                    continue
                if not str(graph_object.getDescription() or "").startswith("DSL_SOURCE_V1:"):
                    continue
                graph_object.setPosition(base_types.float2(*_FRAME_POSITION))
                graph_object.setSize(base_types.float2(*_FRAME_SIZE))
            except DESIGNER_ERRORS:
                continue

    def _connect(self, source_id: int, target: Any, property_id: str) -> None:
        self._connect_node(self._nodes[source_id], target, property_id)

    def _connect_node(self, source: Any, target: Any, property_id: str) -> None:
        source.newPropertyConnectionFromId(_OUTPUT_PROPERTY, target, property_id)
        self._node_edges.append((id(source), id(target), property_id))

    def _set_value(self, node: Any, property_id: str, type_name: str, value: Any) -> None:
        node.setInputPropertyValueFromId(property_id, self._value(type_name, value))

    def _set_input_variable(self, node: Any, identifier: str) -> None:
        """Set the function Get variable payload used by Designer's function.sbs."""
        value = self._value("string", identifier)
        property_id = "__constant__"
        try:
            node.setInputPropertyValueFromId(property_id, value)
            if self._read_input_variable(node, property_id) == identifier:
                return
        except DESIGNER_ERRORS:
            pass
        definition = self._definition_id(node)
        raise GraphLoweringError(
            f"Designer did not retain variable name '{identifier}' in Get property '{property_id}' for {definition}.",
            suggestion="Inspect the Get node property metadata and graph input parameters.",
        )

    @staticmethod
    def _read_input_variable(node: Any, property_id: str) -> str | None:
        try:
            value = node.getInputPropertyValueFromId(property_id)
            if value is None:
                return None
            raw = value.get() if hasattr(value, "get") else value
            return str(raw) if raw is not None else None
        except DESIGNER_ERRORS:
            return None

    @staticmethod
    def _definition_id(node: Any) -> str:
        try:
            definition = node.getDefinition()
            return str(definition.getId()) if definition is not None else "<unknown>"
        except DESIGNER_ERRORS:
            return "<unknown>"

    def _value(self, type_name: str, value: Any) -> Any:
        if type_name == "bool":
            return self._api.SDValueBool.sNew(value is True or value == "true")
        if type_name == "string":
            return self._api.SDValueString.sNew(str(value))
        if type_name == "float":
            return self._api.SDValueFloat.sNew(float(value))
        if type_name == "int":
            return self._api.SDValueInt.sNew(int(value))
        is_int = type_name.startswith("int")
        dimension = self._dimension(type_name)
        components = value if isinstance(value, list) else [value] * dimension
        if len(components) != dimension:
            raise GraphLoweringError(f"Expected {dimension} components for {type_name}.")
        components = [int(component) if is_int else float(component) for component in components]
        base_types = getattr(self._api, "sdbasetypes", self._api)
        base_type = getattr(base_types, type_name)(*components)
        class_name = f"SDValue{'Int' if is_int else 'Float'}{dimension}"
        return getattr(self._api, class_name).sNew(base_type)

    @staticmethod
    def _verify_input_identifier(node: Any, identifier: str) -> None:
        try:
            value = node.getInputPropertyValueFromId("__constant__")
        except DESIGNER_ERRORS as error:
            raise GraphLoweringError(
                f"Designer refused reading back the Get-node variable name '{identifier}': {error}."
            ) from error
        if value is None or value.get() != identifier:
            raise GraphLoweringError(
                f"Designer did not retain the Get-node variable name '{identifier}'."
            )

    @staticmethod
    def _designer_identifier(identifier: str) -> str:
        """Designer custom graph inputs use bare names; `$` is reserved for built-ins."""
        if identifier.startswith("$") and identifier not in _BUILTIN_VARIABLES:
            return identifier[1:]
        return identifier

    def _delete_nodes(self, nodes: Iterable[Any]) -> None:
        for node in nodes:
            try:
                # Designer may refuse to remove the active output node until it is unset.
                self._graph.setOutputNode(node, False)
            except BaseException:
                pass
            self._graph.deleteNode(node)

    def _position(self, index: int) -> Any:
        base_types = getattr(self._api, "sdbasetypes", self._api)
        depth = self._node_depth(index)
        node = self._ir_nodes.get(index, {})
        input_positions = [self._positions[input_id] for input_id in node.get("inputs", ()) if input_id in self._positions]
        if input_positions:
            y = sum(position[1] for position in input_positions) / len(input_positions)
        else:
            row = self._depth_rows.get(depth, 0)
            self._depth_rows[depth] = row + 1
            y = float(row * 170)
        while (float(depth * 300), y) in self._positions.values():
            y += 170.0
        position = (float(depth * 300), y)
        self._positions[index] = position
        return base_types.float2(*position)

    def _node_depth(self, node_id: int) -> int:
        if node_id in self._depth_cache:
            return self._depth_cache[node_id]
        if node_id in self._synthetic_parents:
            depth = max(0, self._node_depth(self._synthetic_parents[node_id]) - 1)
            self._depth_cache[node_id] = depth
            return depth
        node = self._ir_nodes.get(node_id)
        inputs = [
            input_id
            for input_id in node.get("inputs", ()) if input_id in self._ir_nodes and input_id not in self._skipped
        ] if node else []
        if not inputs:
            depth = 0
        else:
            depth = 1 + max(self._node_depth(input_id) for input_id in inputs)
        self._depth_cache[node_id] = depth
        return depth

    @staticmethod
    def _dimension(type_name: str) -> int:
        return int(type_name[-1]) if type_name[-1] in "234" else 1

    @staticmethod
    def _type_name(is_int: bool, dimension: int) -> str:
        return f"{'int' if is_int else 'float'}{'' if dimension == 1 else dimension}"
