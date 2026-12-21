use serde_json::Value;

const MAX_GENERATED_NODES: usize = 4096;

pub fn validate_graph_ir_json(graph_ir_json: &str) -> Result<(), String> {
    let graph: Value = serde_json::from_str(graph_ir_json)
        .map_err(|_| "Compiler did not return a valid Graph IR payload.".to_owned())?;
    let object = graph
        .as_object()
        .ok_or_else(|| "Compiler did not return a valid Graph IR payload.".to_owned())?;
    let nodes = object
        .get("nodes")
        .and_then(Value::as_array)
        .ok_or_else(|| "Compiler did not return a valid Graph IR payload.".to_owned())?;
    if nodes.len() > MAX_GENERATED_NODES {
        return Err(format!(
            "Graph IR contains {} nodes; the limit is {}.",
            nodes.len(),
            MAX_GENERATED_NODES
        ));
    }
    let output = object
        .get("output")
        .and_then(Value::as_u64)
        .ok_or_else(|| "Graph IR does not reference a valid output node.".to_owned())?
        as usize;
    if output >= nodes.len() {
        return Err("Graph IR does not reference a valid output node.".to_owned());
    }
    for (index, node) in nodes.iter().enumerate() {
        let object = node.as_object().ok_or_else(|| {
            "Graph IR contains malformed or duplicate node identifiers.".to_owned()
        })?;
        if object.get("id").and_then(Value::as_u64) != Some(index as u64) {
            return Err("Graph IR nodes must be ordered by contiguous identifiers.".to_owned());
        }
        let kind = object
            .get("kind")
            .and_then(Value::as_str)
            .ok_or_else(|| format!("Graph IR node {index} has unsupported kind 'None'."))?;
        if !matches!(
            kind,
            "Constant"
                | "Input"
                | "Function"
                | "Set"
                | "IsDefined"
                | "Sequence"
                | "While"
                | "BinaryOperation"
                | "UnaryOperation"
                | "Conditional"
                | "ScalarMultiplication"
                | "Swizzle"
                | "VectorCompose"
                | "MatrixExpansion"
                | "ConvertIntToFloat"
                | "Sample"
                | "Dot"
                | "Output"
        ) {
            return Err(format!(
                "Graph IR node {index} has unsupported kind '{kind}'."
            ));
        }
        let inputs = object
            .get("inputs")
            .and_then(Value::as_array)
            .ok_or_else(|| format!("Graph IR node {index} has an invalid input reference."))?;
        if inputs
            .iter()
            .any(|input| input.as_u64().is_none_or(|input| input as usize >= index))
        {
            return Err(format!(
                "Graph IR node {index} is not topologically ordered."
            ));
        }
        match kind {
            "Input"
                if !matches!(
                    object.get("function").and_then(Value::as_str),
                    Some(
                        "get_bool"
                            | "get_int"
                            | "get_int2"
                            | "get_int3"
                            | "get_int4"
                            | "get_float"
                            | "get_float2"
                            | "get_float3"
                            | "get_float4"
                            | "get_string"
                    )
                ) =>
            {
                return Err(format!(
                    "Unsupported Designer input function '{:?}'.",
                    object.get("function")
                ))
            }
            "Function"
                if !matches!(
                    object.get("name").and_then(Value::as_str),
                    Some(
                        "decode_snorm"
                            | "abs"
                            | "min"
                            | "max"
                            | "pow"
                            | "pow2"
                            | "sqrt"
                            | "floor"
                            | "ceil"
                            | "sin"
                            | "cos"
                            | "tan"
                            | "exp"
                            | "log"
                            | "log2"
                            | "atan2"
                            | "cartesian"
                            | "rand"
                    )
                ) =>
            {
                return Err(format!(
                    "Unsupported Designer function '{:?}'.",
                    object.get("name")
                ))
            }
            "BinaryOperation"
                if !matches!(
                    object.get("operator").and_then(Value::as_str),
                    Some(
                        "Add"
                            | "Subtract"
                            | "Multiply"
                            | "Divide"
                            | "Modulo"
                            | "Less"
                            | "LessEqual"
                            | "Greater"
                            | "GreaterEqual"
                            | "Equal"
                            | "NotEqual"
                            | "And"
                            | "Or"
                    )
                ) =>
            {
                return Err(format!(
                    "Graph IR node {index} has unsupported binary operator."
                ))
            }
            "UnaryOperation"
                if !matches!(
                    object.get("operator").and_then(Value::as_str),
                    Some("Negate" | "Not")
                ) =>
            {
                return Err(format!(
                    "Graph IR node {index} has unsupported unary operator."
                ))
            }
            "Conditional" if inputs.len() != 3 => {
                return Err("Conditional nodes require condition, if, and else inputs.".to_owned())
            }
            "Set"
                if inputs.len() != 1
                    || object
                        .get("identifier")
                        .and_then(Value::as_str)
                        .is_none_or(str::is_empty) =>
            {
                return Err("Set nodes require one input and a non-empty identifier.".to_owned())
            }
            "IsDefined"
                if !inputs.is_empty()
                    || object
                        .get("identifier")
                        .and_then(Value::as_str)
                        .is_none_or(str::is_empty) =>
            {
                return Err(
                    "IsDefined nodes require no inputs and a non-empty identifier.".to_owned(),
                )
            }
            "Sequence" if inputs.len() != 2 => {
                return Err("Sequence nodes require first and last inputs.".to_owned())
            }
            "While"
                if inputs.len() != 3
                    || object
                        .get("max_iterations")
                        .and_then(Value::as_str)
                        .and_then(|value| value.parse::<i64>().ok())
                        .is_none() =>
            {
                return Err(
                    "While nodes require init, condition, loop inputs and a literal iteration limit."
                        .to_owned(),
                )
            }
            "Sample" if inputs.len() != 3 => {
                return Err(
                    "Sampling requires position, input index, and filtering arguments.".to_owned(),
                )
            }
            "Output" if inputs.len() != 1 => {
                return Err("Output nodes require exactly one input.".to_owned())
            }
            _ => {}
        }
    }
    Ok(())
}

pub fn plan_large_layout_json(layout_json: &str) -> Result<String, String> {
    let nodes: Vec<Value> = serde_json::from_str(layout_json)
        .map_err(|_| "Invalid Designer layout payload.".to_owned())?;
    let mut by_id = std::collections::BTreeMap::new();
    for node in nodes {
        let id = node
            .get("id")
            .and_then(Value::as_i64)
            .ok_or_else(|| "Layout node is missing an id.".to_owned())?;
        by_id.insert(id, node);
    }
    let mut depths = std::collections::BTreeMap::new();
    for id in by_id.keys().copied().collect::<Vec<_>>() {
        layout_depth(id, &by_id, &mut depths)?;
    }
    let mut layers: std::collections::BTreeMap<i64, Vec<i64>> = std::collections::BTreeMap::new();
    for (id, node) in &by_id {
        if node.get("kind").and_then(Value::as_str) != Some("Output") {
            layers.entry(depths[id]).or_default().push(*id);
        }
    }
    let mut positions = serde_json::Map::new();
    for (depth, mut ids) in layers {
        ids.sort_unstable();
        for (row, id) in ids.into_iter().enumerate() {
            positions.insert(
                id.to_string(),
                serde_json::json!({"x": depth as f64 * 400.0, "y": row as f64 * 260.0}),
            );
        }
    }
    serde_json::to_string(&Value::Object(positions))
        .map_err(|_| "Unable to encode Designer layout plan.".to_owned())
}

fn layout_depth(
    id: i64,
    nodes: &std::collections::BTreeMap<i64, Value>,
    depths: &mut std::collections::BTreeMap<i64, i64>,
) -> Result<i64, String> {
    if let Some(depth) = depths.get(&id) {
        return Ok(*depth);
    }
    let node = nodes
        .get(&id)
        .ok_or_else(|| "Layout references an unknown node.".to_owned())?;
    let depth = if let Some(parent) = node.get("synthetic_parent").and_then(Value::as_i64) {
        0.max(layout_depth(parent, nodes, depths)? - 1)
    } else {
        let inputs = node
            .get("inputs")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default();
        let input_depths: Result<Vec<i64>, String> = inputs
            .into_iter()
            .filter_map(|input| input.as_i64())
            .filter(|input| nodes.contains_key(input))
            .map(|input| layout_depth(input, nodes, depths))
            .collect();
        input_depths?.into_iter().max().map_or(0, |depth| depth + 1)
    };
    depths.insert(id, depth);
    Ok(depth)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_a_valid_graph_and_rejects_bad_topology() {
        assert!(validate_graph_ir_json(r#"{"output":1,"nodes":[{"id":0,"kind":"Constant","inputs":[]},{"id":1,"kind":"Output","inputs":[0]}]}"#).is_ok());
        assert_eq!(
            validate_graph_ir_json(
                r#"{"output":0,"nodes":[{"id":0,"kind":"Output","inputs":[0]}]}"#
            )
            .unwrap_err(),
            "Graph IR node 0 is not topologically ordered."
        );
    }

    #[test]
    fn validates_state_and_control_flow_node_payloads() {
        let valid = r#"{"output":5,"nodes":[{"id":0,"kind":"Constant","inputs":[]},{"id":1,"kind":"Set","inputs":[0],"identifier":"counter"},{"id":2,"kind":"IsDefined","inputs":[],"identifier":"counter"},{"id":3,"kind":"Constant","inputs":[]},{"id":4,"kind":"While","inputs":[1,2,3],"max_iterations":"-1"},{"id":5,"kind":"Sequence","inputs":[1,4]}]}"#;
        assert!(validate_graph_ir_json(valid).is_ok());
        let invalid = r#"{"output":1,"nodes":[{"id":0,"kind":"Constant","inputs":[]},{"id":1,"kind":"While","inputs":[0],"max_iterations":"dynamic"}]}"#;
        assert_eq!(
            validate_graph_ir_json(invalid).unwrap_err(),
            "While nodes require init, condition, loop inputs and a literal iteration limit."
        );
    }

    #[test]
    fn plans_a_stable_large_graph_grid() {
        let plan = plan_large_layout_json(r#"[{"id":0,"kind":"Constant","inputs":[]},{"id":1,"kind":"UnaryOperation","inputs":[0]},{"id":2,"kind":"Output","inputs":[1]}]"#).unwrap();
        assert_eq!(
            serde_json::from_str::<Value>(&plan).unwrap(),
            serde_json::json!({"0":{"x":0.0,"y":0.0},"1":{"x":400.0,"y":0.0}})
        );
    }
}
