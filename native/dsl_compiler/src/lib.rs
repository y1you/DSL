mod agent_service;
mod ast;
mod designer_graph_service;
mod diagnostic;
mod editor_service;
mod graph_ir;
mod language_service;
mod lexer;
mod parser;
mod semantics;
mod storage_service;

use ast::{BinaryOperator, UnaryOperator};
use diagnostic::{Diagnostic, Severity, Span};
use graph_ir::{GraphIr, NodeKind};
use pyo3::prelude::*;
use pyo3::types::{PyAny, PyDict, PyList};

const MAX_GRAPH_NODES: usize = 4096;
const MAX_GRAPH_DEPTH: usize = 256;
const MAX_MATRIX_MACROS: usize = 64;
const PORT_AWARE_LAYOUT_NODE_LIMIT: usize = 512;

#[pyfunction]
fn compile(py: Python<'_>, source: &str, _context: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    if source.trim().is_empty() {
        return failure(
            py,
            Diagnostic {
                code: "DSL1001",
                severity: Severity::Error,
                message: "Source cannot be empty.".into(),
                suggestion: "Declare a value and return a supported DSL value expression.".into(),
                span: Span {
                    start: diagnostic::Position { line: 1, column: 1 },
                    end: diagnostic::Position { line: 1, column: 1 },
                },
            },
        );
    }

    if let Err(diagnostic) = parser::parse(source) {
        return failure(py, diagnostic);
    }

    let program = parser::parse(source).expect("source was parsed successfully above");
    let semantic_result = semantics::analyze(&program);
    if semantic_result.has_errors() {
        return response(py, false, semantic_result.diagnostics, None);
    }

    let graph = match graph_ir::lower(&program, &semantic_result) {
        Ok(graph) => graph,
        Err(diagnostic) => return failure(py, diagnostic),
    };

    if graph.nodes.len() > MAX_GRAPH_NODES {
        return failure(
            py,
            Diagnostic::error(
                "DSL1501",
                format!(
                    "Graph IR contains {} nodes; the limit is {}.",
                    graph.nodes.len(),
                    MAX_GRAPH_NODES
                ),
                "Reduce the expression size or split the graph into smaller functions.",
                Span {
                    start: diagnostic::Position { line: 1, column: 1 },
                    end: diagnostic::Position { line: 1, column: 1 },
                },
            ),
        );
    }

    let graph_depth = graph_depth(&graph);
    if graph_depth > MAX_GRAPH_DEPTH {
        return failure(
            py,
            Diagnostic::error(
                "DSL1502",
                format!("Graph IR depth is {graph_depth}; the limit is {MAX_GRAPH_DEPTH}."),
                "Split the expression into smaller function graphs.",
                Span {
                    start: diagnostic::Position { line: 1, column: 1 },
                    end: diagnostic::Position { line: 1, column: 1 },
                },
            ),
        );
    }

    let mut diagnostics = semantic_result.diagnostics;
    let conversion_count = graph
        .nodes
        .iter()
        .filter(|node| matches!(node.kind, NodeKind::ConvertIntToFloat))
        .count();
    if conversion_count > 0 {
        diagnostics.push(Diagnostic::info(
            "DSL9010",
            format!("Inserted {conversion_count} explicit integer-to-float conversion node(s)."),
            "Use to_float, to_float2, to_float3, or to_float4 for an explicit conversion.",
            Span {
                start: diagnostic::Position { line: 1, column: 1 },
                end: diagnostic::Position { line: 1, column: 1 },
            },
        ));
    }
    let matrix_count = graph
        .nodes
        .iter()
        .filter(|node| matches!(node.kind, NodeKind::MatrixExpansion))
        .count();
    if matrix_count > MAX_MATRIX_MACROS {
        return failure(
            py,
            Diagnostic::error(
                "DSL1503",
                format!(
                    "Source contains {matrix_count} matrix macros; the limit is {MAX_MATRIX_MACROS}."
                ),
                "Split matrix work across smaller function graphs.",
                Span {
                    start: diagnostic::Position { line: 1, column: 1 },
                    end: diagnostic::Position { line: 1, column: 1 },
                },
            ),
        );
    }
    if matrix_count > 0 {
        diagnostics.push(Diagnostic::info(
            "DSL9020",
            format!(
                "Expanded {matrix_count} compile-time matrix macro(s) into vector and dot nodes."
            ),
            "Matrix values are compile-time containers; no native Designer matrix node is created.",
            Span {
                start: diagnostic::Position { line: 1, column: 1 },
                end: diagnostic::Position { line: 1, column: 1 },
            },
        ));
    }
    if graph.nodes.len() > PORT_AWARE_LAYOUT_NODE_LIMIT {
        diagnostics.push(Diagnostic::warning(
            "DSL9011",
            format!(
                "Graph has {} nodes; Designer will use stable grid layout instead of port-aware layout.",
                graph.nodes.len()
            ),
            "Split the graph if detailed port-aware positioning is required.",
            Span {
                start: diagnostic::Position { line: 1, column: 1 },
                end: diagnostic::Position { line: 1, column: 1 },
            },
        ));
    }
    let output_type = semantic_result
        .output_type
        .expect("valid semantic result must include an output type");
    diagnostics.push(Diagnostic::info(
            "DSL9002",
            format!(
                "Syntax, semantic analysis, and Graph IR generation succeeded; output type is {} with {} nodes.",
                output_type.name(),
                graph.nodes.len()
            ),
            "The Designer backend can now lower the returned Graph IR.",
            Span {
                start: diagnostic::Position { line: 1, column: 1 },
                end: diagnostic::Position { line: 1, column: 1 },
            },
        ));
    response(py, true, diagnostics, Some(graph))
}

#[pyfunction]
fn diagnose(py: Python<'_>, source: &str, context: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    compile(py, source, context)
}

#[pyfunction]
fn get_language_metadata(py: Python<'_>) -> PyResult<Py<PyAny>> {
    let metadata = PyDict::new(py);
    let limits = PyDict::new(py);
    limits.set_item("max_graph_nodes", MAX_GRAPH_NODES)?;
    limits.set_item("max_graph_depth", MAX_GRAPH_DEPTH)?;
    limits.set_item("max_matrix_macros", MAX_MATRIX_MACROS)?;
    metadata.set_item("compiler_limits", limits)?;
    metadata.set_item("types", language_service::TYPE_NAMES)?;
    metadata.set_item("keywords", language_service::KEYWORDS)?;
    metadata.set_item("designer_variables", language_service::DESIGNER_VARIABLES)?;
    metadata.set_item(
        "builtins",
        language_service::BUILTINS
            .into_iter()
            .chain(language_service::CONVERSION_BUILTINS)
            .collect::<Vec<_>>(),
    )?;
    let builtin_signatures = PyList::empty(py);
    for (
        name,
        signature,
        return_type,
        description,
        designer_definition,
        input_properties,
        supports_vectors,
        value_range,
    ) in [
        (
            "get_bool",
            "get_bool(name: string)",
            "bool",
            "Reads a boolean function-graph input.",
            Some("get_bool"),
            vec!["__constant__: string"],
            false,
            None,
        ),
        (
            "get_int",
            "get_int(name: string)",
            "int",
            "Reads an integer function-graph input.",
            Some("get_integer1"),
            vec!["__constant__: string"],
            false,
            None,
        ),
        (
            "get_int2",
            "get_int2(name: string)",
            "int2",
            "Reads an integer-vector function-graph input.",
            Some("get_integer2"),
            vec!["__constant__: string"],
            true,
            None,
        ),
        (
            "get_int3",
            "get_int3(name: string)",
            "int3",
            "Reads an integer-vector function-graph input.",
            Some("get_integer3"),
            vec!["__constant__: string"],
            true,
            None,
        ),
        (
            "get_int4",
            "get_int4(name: string)",
            "int4",
            "Reads an integer-vector function-graph input.",
            Some("get_integer4"),
            vec!["__constant__: string"],
            true,
            None,
        ),
        (
            "get_float",
            "get_float(name: string)",
            "float",
            "Reads a floating-point function-graph input.",
            Some("get_float1"),
            vec!["__constant__: string"],
            false,
            None,
        ),
        (
            "get_float2",
            "get_float2(name: string)",
            "float2",
            "Reads a float2 input; use $pos for pixel coordinates.",
            Some("get_float2"),
            vec!["__constant__: string"],
            true,
            None,
        ),
        (
            "get_float3",
            "get_float3(name: string)",
            "float3",
            "Reads a float3 function-graph input.",
            Some("get_float3"),
            vec!["__constant__: string"],
            true,
            None,
        ),
        (
            "get_float4",
            "get_float4(name: string)",
            "float4",
            "Reads a float4 function-graph input.",
            Some("get_float4"),
            vec!["__constant__: string"],
            true,
            None,
        ),
        (
            "get_string",
            "get_string(name: string)",
            "string",
            "Reads a string function-graph input.",
            Some("get_string"),
            vec!["__constant__: string"],
            false,
            None,
        ),
        (
            "sample_gray",
            "sample_gray(uv: float2, input_index: int, filtering: int)",
            "float",
            "Samples a grayscale input in the [0, 1] range.",
            Some("samplelum"),
            vec![
                "a: float2",
                "input: constant int",
                "filtering: constant int",
            ],
            false,
            Some("[0, 1]"),
        ),
        (
            "sample_color",
            "sample_color(uv: float2, input_index: int, filtering: int)",
            "float4",
            "Samples a color input in the [0, 1] range.",
            Some("samplecol"),
            vec![
                "a: float2",
                "input: constant int",
                "filtering: constant int",
            ],
            true,
            Some("[0, 1]"),
        ),
        (
            "decode_snorm",
            "decode_snorm(value: floatN)",
            "same type",
            "Converts [0, 1] values to [-1, 1].",
            None,
            vec!["a: floatN"],
            true,
            Some("[-1, 1]"),
        ),
        (
            "dot",
            "dot(left: numericN, right: same type)",
            "numeric",
            "Returns the dot product of equally sized vectors.",
            Some("dot"),
            vec!["a: numericN", "b: same type"],
            true,
            None,
        ),
        (
            "abs",
            "abs(value: floatN)",
            "same type",
            "Returns the absolute value of a float scalar or vector.",
            Some("abs"),
            vec!["a: floatN"],
            true,
            None,
        ),
        (
            "min",
            "min(left: floatN, right: same type)",
            "same type",
            "Returns the component-wise minimum of two float values.",
            Some("min"),
            vec!["a: floatN", "b: same type"],
            true,
            None,
        ),
        (
            "max",
            "max(left: floatN, right: same type)",
            "same type",
            "Returns the component-wise maximum of two float values.",
            Some("max"),
            vec!["a: floatN", "b: same type"],
            true,
            None,
        ),
        (
            "clamp",
            "clamp(value: floatN, minimum: same type, maximum: same type)",
            "same type",
            "Expands component-wise to min and max operations.",
            None,
            vec!["value: floatN", "minimum: same type", "maximum: same type"],
            true,
            None,
        ),
        (
            "saturate",
            "saturate(value: floatN)",
            "same type",
            "Expands component-wise to clamp values to the [0, 1] range.",
            None,
            vec!["value: floatN"],
            true,
            Some("[0, 1]"),
        ),
        (
            "lerp",
            "lerp(left: floatN, right: same type, factor: float)",
            "same type",
            "Expands to left + (right - left) * factor.",
            None,
            vec!["left: floatN", "right: same type", "factor: float"],
            true,
            None,
        ),
        (
            "pow",
            "pow(value: floatN, exponent: same type)",
            "same type",
            "Raises each component to the corresponding exponent.",
            Some("pow"),
            vec!["a: floatN", "b: same type"],
            true,
            None,
        ),
        (
            "pow2",
            "pow2(value: floatN)",
            "same type",
            "Returns 2 raised to each input component.",
            Some("pow2"),
            vec!["a: floatN"],
            true,
            None,
        ),
        (
            "sqrt",
            "sqrt(value: floatN)",
            "same type",
            "Returns the square root component-wise.",
            Some("sqrt"),
            vec!["a: floatN"],
            true,
            None,
        ),
        (
            "rsqrt",
            "rsqrt(value: floatN)",
            "same type",
            "Expands component-wise to 1 / sqrt(value).",
            None,
            vec!["value: floatN"],
            true,
            None,
        ),
        (
            "floor",
            "floor(value: floatN)",
            "same type",
            "Rounds each component down to the nearest integer.",
            Some("floor"),
            vec!["a: floatN"],
            true,
            None,
        ),
        (
            "ceil",
            "ceil(value: floatN)",
            "same type",
            "Rounds each component up to the nearest integer.",
            Some("ceil"),
            vec!["a: floatN"],
            true,
            None,
        ),
        (
            "frac",
            "frac(value: floatN)",
            "same type",
            "Expands component-wise to value - floor(value).",
            None,
            vec!["value: floatN"],
            true,
            Some("[0, 1)"),
        ),
        (
            "sign",
            "sign(value: floatN)",
            "same type",
            "Returns -1, 0, or 1 for each component.",
            None,
            vec!["value: floatN"],
            true,
            Some("[-1, 1]"),
        ),
        (
            "step",
            "step(edge: floatN, value: same type)",
            "same type",
            "Returns 0 below the edge and 1 otherwise, component-wise.",
            None,
            vec!["edge: floatN", "value: same type"],
            true,
            Some("{0, 1}"),
        ),
        (
            "smoothstep",
            "smoothstep(minimum: floatN, maximum: same type, value: same type)",
            "same type",
            "Returns a clamped cubic interpolation component-wise.",
            None,
            vec!["minimum: floatN", "maximum: same type", "value: same type"],
            true,
            Some("[0, 1]"),
        ),
        (
            "length",
            "length(value: float2 | float3 | float4)",
            "float",
            "Returns the Euclidean vector length using dot and sqrt.",
            None,
            vec!["value: floatN"],
            true,
            Some("[0, +inf)"),
        ),
        (
            "distance",
            "distance(left: floatN, right: same type)",
            "float",
            "Returns the Euclidean distance between equal-size vectors.",
            None,
            vec!["left: floatN", "right: same type"],
            true,
            Some("[0, +inf)"),
        ),
        (
            "normalize",
            "normalize(value: float2 | float3 | float4)",
            "same type",
            "Returns value * rsqrt(dot(value, value)).",
            None,
            vec!["value: floatN"],
            true,
            None,
        ),
        (
            "cross",
            "cross(left: float3, right: float3)",
            "float3",
            "Returns the cross product expanded into scalar operations.",
            None,
            vec!["left: float3", "right: float3"],
            true,
            None,
        ),
        (
            "reflect",
            "reflect(incident: floatN, normal: same type)",
            "same type",
            "Returns incident - 2 * dot(normal, incident) * normal.",
            None,
            vec!["incident: floatN", "normal: same type"],
            true,
            None,
        ),
        (
            "radians",
            "radians(value: floatN)",
            "same type",
            "Converts degrees to radians component-wise.",
            None,
            vec!["value: floatN"],
            true,
            None,
        ),
        (
            "degrees",
            "degrees(value: floatN)",
            "same type",
            "Converts radians to degrees component-wise.",
            None,
            vec!["value: floatN"],
            true,
            None,
        ),
        (
            "rcp",
            "rcp(value: floatN)",
            "same type",
            "Returns 1 / value component-wise.",
            None,
            vec!["value: floatN"],
            true,
            None,
        ),
        (
            "mad",
            "mad(left: floatN, right: same type, addend: same type)",
            "same type",
            "Returns left * right + addend component-wise.",
            None,
            vec!["left: floatN", "right: same type", "addend: same type"],
            true,
            None,
        ),
        (
            "sin",
            "sin(value: floatN)",
            "same type",
            "Returns the sine of each input component in radians.",
            Some("sin"),
            vec!["a: floatN"],
            true,
            None,
        ),
        (
            "cos",
            "cos(value: floatN)",
            "same type",
            "Returns the cosine of each input component in radians.",
            Some("cos"),
            vec!["a: floatN"],
            true,
            None,
        ),
        (
            "tan",
            "tan(value: floatN)",
            "same type",
            "Returns the tangent of each input component in radians.",
            Some("tan"),
            vec!["a: floatN"],
            true,
            None,
        ),
        (
            "exp",
            "exp(value: floatN)",
            "same type",
            "Returns e raised to each input component.",
            Some("exp"),
            vec!["a: floatN"],
            true,
            None,
        ),
        (
            "log",
            "log(value: floatN)",
            "same type",
            "Returns the natural logarithm of each input component.",
            Some("log"),
            vec!["a: floatN"],
            true,
            None,
        ),
        (
            "log2",
            "log2(value: floatN)",
            "same type",
            "Returns the base-2 logarithm of each input component.",
            Some("log2"),
            vec!["a: floatN"],
            true,
            None,
        ),
        (
            "atan2",
            "atan2(vector: float2)",
            "float",
            "Returns the vector angle from the horizontal in radians.",
            Some("atan2"),
            vec!["a: float2"],
            true,
            None,
        ),
        (
            "cartesian",
            "cartesian(rho: float, theta: float)",
            "float2",
            "Converts polar distance and angle in radians to Cartesian coordinates.",
            Some("cartesian"),
            vec!["rho: float", "theta: float"],
            false,
            None,
        ),
        (
            "rand",
            "rand(maximum: float)",
            "float",
            "Returns a random value between zero and the input value.",
            Some("rand"),
            vec!["a: float"],
            false,
            None,
        ),
        (
            "set",
            "set(value: T, name: string)",
            "T",
            "Stores a value in a named Designer context variable and returns that value.",
            Some("set"),
            vec!["value: T", "__constant__: literal string"],
            true,
            None,
        ),
        (
            "isdefined",
            "isdefined(name: string)",
            "bool",
            "Checks whether a named variable exists in the current Designer context.",
            Some("isdefined"),
            vec!["__constant__: literal string"],
            false,
            None,
        ),
        (
            "sequence",
            "sequence(first: any, last: T)",
            "T",
            "Evaluates first before last, then returns the last value.",
            Some("sequence"),
            vec!["seqin: any", "seqlast: T"],
            true,
            None,
        ),
        (
            "while",
            "while(init: T, exit_condition: bool, loop_body: T, max_iterations: int)",
            "T",
            "Runs init once, then evaluates the exit condition and loop body until exit.",
            Some("while"),
            vec![
                "init: T",
                "cond: bool",
                "loop: T",
                "__constant__: literal int",
            ],
            true,
            None,
        ),
        (
            "to_float",
            "to_float(value: int)",
            "float",
            "Converts an integer scalar to float.",
            Some("tofloat"),
            vec!["a: int"],
            false,
            None,
        ),
        (
            "to_float2",
            "to_float2(value: int2)",
            "float2",
            "Converts an integer vector to float2.",
            Some("tofloat2"),
            vec!["a: int2"],
            true,
            None,
        ),
        (
            "to_float3",
            "to_float3(value: int3)",
            "float3",
            "Converts an integer vector to float3.",
            Some("tofloat3"),
            vec!["a: int3"],
            true,
            None,
        ),
        (
            "to_float4",
            "to_float4(value: int4)",
            "float4",
            "Converts an integer vector to float4.",
            Some("tofloat4"),
            vec!["a: int4"],
            true,
            None,
        ),
    ] {
        let builtin = PyDict::new(py);
        builtin.set_item("name", name)?;
        builtin.set_item("signature", signature)?;
        builtin.set_item("return_type", return_type)?;
        builtin.set_item("description", description)?;
        builtin.set_item("designer_definition", designer_definition)?;
        builtin.set_item("input_properties", input_properties)?;
        builtin.set_item("output_property", "unique_filter_output")?;
        builtin.set_item("supports_vectors", supports_vectors)?;
        builtin.set_item("value_range", value_range)?;
        builtin_signatures.append(builtin)?;
    }
    metadata.set_item("builtin_signatures", builtin_signatures)?;
    Ok(metadata.into_any().unbind())
}

#[pyfunction]
fn format_source(source: &str) -> String {
    language_service::format_source(source)
}

#[pyfunction]
fn completion_candidates(source: &str, prefix: &str) -> Vec<String> {
    language_service::completion_candidates(source, prefix)
}

#[pyfunction]
fn declared_symbols(py: Python<'_>, source: &str) -> PyResult<Py<PyAny>> {
    let symbols = PyList::empty(py);
    for (name, type_name, line) in language_service::declared_symbols(source) {
        symbols.append((name, type_name, line))?;
    }
    Ok(symbols.into_any().unbind())
}

#[pyfunction]
fn agent_chat_completions_url(base_url: &str) -> PyResult<String> {
    agent_service::chat_completions_url(base_url).map_err(pyo3::exceptions::PyValueError::new_err)
}

#[pyfunction]
fn agent_models_url(base_url: &str) -> PyResult<String> {
    agent_service::models_url(base_url).map_err(pyo3::exceptions::PyValueError::new_err)
}

#[pyfunction]
fn extract_single_dsl_block(response: &str) -> Option<String> {
    agent_service::extract_dsl_source(response)
}

#[pyfunction]
fn texture_sample_slots(source: &str) -> Vec<u32> {
    agent_service::texture_sample_slots(source)
}

#[pyfunction]
fn texture_slot_assumption_line(source: &str) -> Option<String> {
    agent_service::texture_slot_assumption_line(source)
}

#[pyfunction]
fn missing_texture_slot_assumptions(source: &str, slots: Vec<u32>) -> Vec<u32> {
    agent_service::missing_texture_slot_assumptions(source, &slots)
}

#[pyfunction]
fn decode_persisted_dsl_state(description: &str) -> Option<String> {
    storage_service::decode_state_json(description)
}

#[pyfunction]
fn validate_designer_graph_ir(graph_ir_json: &str) -> PyResult<()> {
    designer_graph_service::validate_graph_ir_json(graph_ir_json)
        .map_err(pyo3::exceptions::PyValueError::new_err)
}

#[pyfunction]
fn plan_large_designer_layout(layout_json: &str) -> PyResult<String> {
    designer_graph_service::plan_large_layout_json(layout_json)
        .map_err(pyo3::exceptions::PyValueError::new_err)
}

#[pyfunction]
fn editor_identifier_ranges(source: &str, identifier: &str) -> Vec<(usize, usize)> {
    editor_service::identifier_ranges(source, identifier)
}

#[pyfunction]
fn editor_matching_bracket(source: &str, start_utf16: usize) -> Option<usize> {
    editor_service::matching_bracket(source, start_utf16)
}

#[pyfunction]
fn editor_is_identifier(value: &str, allow_dollar: bool) -> bool {
    editor_service::is_identifier(value, allow_dollar)
}

fn graph_depth(graph: &GraphIr) -> usize {
    let mut depths = vec![0usize; graph.nodes.len()];
    for node in &graph.nodes {
        let depth = node
            .inputs
            .iter()
            .map(|input| depths[*input as usize] + 1)
            .max()
            .unwrap_or(0);
        depths[node.id as usize] = depth;
    }
    depths.into_iter().max().unwrap_or(0)
}

fn failure(py: Python<'_>, diagnostic: Diagnostic) -> PyResult<Py<PyAny>> {
    response(py, false, vec![diagnostic], None)
}

fn response(
    py: Python<'_>,
    success: bool,
    diagnostics: Vec<Diagnostic>,
    graph: Option<GraphIr>,
) -> PyResult<Py<PyAny>> {
    let response = PyDict::new(py);
    let python_diagnostics = PyList::empty(py);
    for diagnostic in diagnostics {
        let python_diagnostic = PyDict::new(py);
        python_diagnostic.set_item("code", diagnostic.code)?;
        python_diagnostic.set_item("severity", diagnostic.severity.as_str())?;
        python_diagnostic.set_item("message", diagnostic.message)?;
        python_diagnostic.set_item("suggestion", diagnostic.suggestion)?;
        python_diagnostic.set_item("line", diagnostic.span.start.line)?;
        python_diagnostic.set_item("column", diagnostic.span.start.column)?;
        python_diagnostics.append(python_diagnostic)?;
    }
    response.set_item("success", success)?;
    response.set_item("diagnostics", python_diagnostics)?;
    if let Some(graph) = graph {
        response.set_item("graph_ir", graph_to_python(py, graph)?)?;
    }
    Ok(response.into_any().unbind())
}

fn graph_to_python(py: Python<'_>, graph: GraphIr) -> PyResult<Py<PyAny>> {
    let result = PyDict::new(py);
    let nodes = PyList::empty(py);
    for node in graph.nodes {
        let value = PyDict::new(py);
        value.set_item("id", node.id)?;
        value.set_item("type", node.type_.name())?;
        value.set_item("inputs", node.inputs)?;
        value.set_item("line", node.source.start.line)?;
        value.set_item("column", node.source.start.column)?;
        match node.kind {
            NodeKind::Constant { value: constant } => {
                value.set_item("kind", "Constant")?;
                value.set_item("value", constant)?;
            }
            NodeKind::Input {
                function,
                identifier,
            } => {
                value.set_item("kind", "Input")?;
                value.set_item("function", function)?;
                value.set_item("identifier", identifier)?;
            }
            NodeKind::Function { name } => {
                value.set_item("kind", "Function")?;
                value.set_item("name", name)?;
            }
            NodeKind::Set { identifier } => {
                value.set_item("kind", "Set")?;
                value.set_item("identifier", identifier)?;
            }
            NodeKind::IsDefined { identifier } => {
                value.set_item("kind", "IsDefined")?;
                value.set_item("identifier", identifier)?;
            }
            NodeKind::Sequence => value.set_item("kind", "Sequence")?,
            NodeKind::While { max_iterations } => {
                value.set_item("kind", "While")?;
                value.set_item("max_iterations", max_iterations)?;
            }
            NodeKind::BinaryOperation { operator } => {
                value.set_item("kind", "BinaryOperation")?;
                value.set_item("operator", binary_operator_name(operator))?;
            }
            NodeKind::UnaryOperation { operator } => {
                value.set_item("kind", "UnaryOperation")?;
                value.set_item("operator", unary_operator_name(operator))?;
            }
            NodeKind::Conditional => value.set_item("kind", "Conditional")?,
            NodeKind::ScalarMultiplication => value.set_item("kind", "ScalarMultiplication")?,
            NodeKind::Swizzle { pattern } => {
                value.set_item("kind", "Swizzle")?;
                value.set_item("pattern", pattern)?;
            }
            NodeKind::VectorCompose => value.set_item("kind", "VectorCompose")?,
            NodeKind::MatrixExpansion => value.set_item("kind", "MatrixExpansion")?,
            NodeKind::ConvertIntToFloat => value.set_item("kind", "ConvertIntToFloat")?,
            NodeKind::Sample { color } => {
                value.set_item("kind", "Sample")?;
                value.set_item("color", color)?;
            }
            NodeKind::Dot => value.set_item("kind", "Dot")?,
            NodeKind::Output => value.set_item("kind", "Output")?,
        }
        nodes.append(value)?;
    }
    result.set_item("nodes", nodes)?;
    result.set_item("output", graph.output)?;
    Ok(result.into_any().unbind())
}

fn binary_operator_name(operator: BinaryOperator) -> &'static str {
    match operator {
        BinaryOperator::Add => "Add",
        BinaryOperator::Subtract => "Subtract",
        BinaryOperator::Multiply => "Multiply",
        BinaryOperator::Divide => "Divide",
        BinaryOperator::Modulo => "Modulo",
        BinaryOperator::Less => "Less",
        BinaryOperator::LessEqual => "LessEqual",
        BinaryOperator::Greater => "Greater",
        BinaryOperator::GreaterEqual => "GreaterEqual",
        BinaryOperator::Equal => "Equal",
        BinaryOperator::NotEqual => "NotEqual",
        BinaryOperator::And => "And",
        BinaryOperator::Or => "Or",
    }
}

fn unary_operator_name(operator: UnaryOperator) -> &'static str {
    match operator {
        UnaryOperator::Negate => "Negate",
        UnaryOperator::Not => "Not",
    }
}

#[pymodule]
fn dsl_compiler(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(compile, module)?)?;
    module.add_function(wrap_pyfunction!(diagnose, module)?)?;
    module.add_function(wrap_pyfunction!(get_language_metadata, module)?)?;
    module.add_function(wrap_pyfunction!(format_source, module)?)?;
    module.add_function(wrap_pyfunction!(completion_candidates, module)?)?;
    module.add_function(wrap_pyfunction!(declared_symbols, module)?)?;
    module.add_function(wrap_pyfunction!(agent_chat_completions_url, module)?)?;
    module.add_function(wrap_pyfunction!(agent_models_url, module)?)?;
    module.add_function(wrap_pyfunction!(extract_single_dsl_block, module)?)?;
    module.add_function(wrap_pyfunction!(texture_sample_slots, module)?)?;
    module.add_function(wrap_pyfunction!(texture_slot_assumption_line, module)?)?;
    module.add_function(wrap_pyfunction!(missing_texture_slot_assumptions, module)?)?;
    module.add_function(wrap_pyfunction!(decode_persisted_dsl_state, module)?)?;
    module.add_function(wrap_pyfunction!(validate_designer_graph_ir, module)?)?;
    module.add_function(wrap_pyfunction!(plan_large_designer_layout, module)?)?;
    module.add_function(wrap_pyfunction!(editor_identifier_ranges, module)?)?;
    module.add_function(wrap_pyfunction!(editor_matching_bracket, module)?)?;
    module.add_function(wrap_pyfunction!(editor_is_identifier, module)?)?;
    Ok(())
}
