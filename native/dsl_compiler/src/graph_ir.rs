use std::collections::HashMap;

use crate::ast::{BinaryOperator, Expression, ExpressionKind, Program, Statement, UnaryOperator};
use crate::diagnostic::{Diagnostic, Span};
use crate::semantics::{SemanticResult, Type};

pub type NodeId = u32;

#[derive(Clone, Debug, PartialEq)]
pub struct GraphIr {
    pub nodes: Vec<Node>,
    pub output: NodeId,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Node {
    pub id: NodeId,
    pub type_: Type,
    pub inputs: Vec<NodeId>,
    pub kind: NodeKind,
    pub source: Span,
}

#[derive(Clone, Debug, PartialEq)]
pub enum NodeKind {
    Constant {
        value: String,
    },
    Input {
        function: String,
        identifier: String,
    },
    Function {
        name: String,
    },
    Set {
        identifier: String,
    },
    IsDefined {
        identifier: String,
    },
    Sequence,
    While {
        max_iterations: String,
    },
    BinaryOperation {
        operator: BinaryOperator,
    },
    UnaryOperation {
        operator: UnaryOperator,
    },
    Conditional,
    ScalarMultiplication,
    Swizzle {
        pattern: String,
    },
    VectorCompose,
    MatrixExpansion,
    ConvertIntToFloat,
    Sample {
        color: bool,
    },
    Dot,
    Output,
}

pub fn lower(program: &Program, semantics: &SemanticResult) -> Result<GraphIr, Diagnostic> {
    Lowerer::new(&semantics.expression_types).lower(program)
}

struct Lowerer<'a> {
    expression_types: &'a HashMap<Span, Type>,
    variables: HashMap<String, NodeId>,
    nodes: Vec<Node>,
    output: Option<NodeId>,
}

impl<'a> Lowerer<'a> {
    fn new(expression_types: &'a HashMap<Span, Type>) -> Self {
        Self {
            expression_types,
            variables: HashMap::new(),
            nodes: Vec::new(),
            output: None,
        }
    }

    fn lower(mut self, program: &Program) -> Result<GraphIr, Diagnostic> {
        for statement in &program.statements {
            match statement {
                Statement::VariableDeclaration {
                    type_name,
                    name,
                    initializer,
                    ..
                } => {
                    let declared_type = declared_type(type_name, initializer.span)?;
                    let mut value = self.lower_expression(initializer)?;
                    let initializer_type = self.type_of(initializer)?;
                    if declared_type != initializer_type {
                        value = self.convert_if_needed(
                            value,
                            initializer_type,
                            declared_type,
                            initializer.span,
                        )?;
                    }
                    self.variables.insert(name.clone(), value);
                }
                Statement::Return { expression, span } => {
                    let value = self.lower_expression(expression)?;
                    let type_ = self.type_of(expression)?;
                    self.output = Some(self.push(NodeKind::Output, type_, vec![value], *span));
                }
            }
        }
        let output = self.output.ok_or_else(|| {
            Diagnostic::error(
                "DSL1401",
                "Cannot lower a program without an output.",
                "Return a supported DSL value expression.",
                program_span(program),
            )
        })?;
        Ok(GraphIr {
            nodes: self.nodes,
            output,
        })
    }

    fn lower_expression(&mut self, expression: &Expression) -> Result<NodeId, Diagnostic> {
        let type_ = self.type_of(expression)?;
        match &expression.kind {
            ExpressionKind::Bool(value) => Ok(self.push(
                NodeKind::Constant {
                    value: value.to_string(),
                },
                type_,
                vec![],
                expression.span,
            )),
            ExpressionKind::Integer(value) | ExpressionKind::Float(value) => Ok(self.push(
                NodeKind::Constant {
                    value: value.clone(),
                },
                type_,
                vec![],
                expression.span,
            )),
            ExpressionKind::String(value) => Ok(self.push(
                NodeKind::Constant {
                    value: value.clone(),
                },
                type_,
                vec![],
                expression.span,
            )),
            ExpressionKind::Identifier(name) => {
                self.variables.get(name).copied().ok_or_else(|| {
                    Diagnostic::error(
                        "DSL1402",
                        format!("No Graph IR value exists for '{name}'."),
                        "Declare the variable before using it.",
                        expression.span,
                    )
                })
            }
            ExpressionKind::Call { callee, arguments } => {
                self.lower_call(callee, arguments, expression, type_)
            }
            ExpressionKind::Member {
                expression: base,
                member,
            } => {
                let base = self.lower_expression(base)?;
                Ok(self.push(
                    NodeKind::Swizzle {
                        pattern: member.clone(),
                    },
                    type_,
                    vec![base],
                    expression.span,
                ))
            }
            ExpressionKind::Unary {
                operator,
                expression: operand,
            } => {
                let operand = self.lower_expression(operand)?;
                Ok(self.push(
                    NodeKind::UnaryOperation {
                        operator: *operator,
                    },
                    type_,
                    vec![operand],
                    expression.span,
                ))
            }
            ExpressionKind::Binary {
                operator,
                left,
                right,
            } => self.lower_binary(*operator, left, right, expression, type_),
            ExpressionKind::Conditional {
                condition,
                when_true,
                when_false,
            } => {
                let condition_id = self.lower_expression(condition)?;
                let true_type = self.type_of(when_true)?;
                let false_type = self.type_of(when_false)?;
                let mut true_id = self.lower_expression(when_true)?;
                let mut false_id = self.lower_expression(when_false)?;
                if true_type != type_ {
                    true_id = self.convert_if_needed(true_id, true_type, type_, when_true.span)?;
                }
                if false_type != type_ {
                    false_id =
                        self.convert_if_needed(false_id, false_type, type_, when_false.span)?;
                }
                Ok(self.push(
                    NodeKind::Conditional,
                    type_,
                    vec![condition_id, true_id, false_id],
                    expression.span,
                ))
            }
        }
    }

    fn lower_call(
        &mut self,
        callee: &str,
        arguments: &[Expression],
        expression: &Expression,
        type_: Type,
    ) -> Result<NodeId, Diagnostic> {
        if callee.starts_with("get_") {
            let identifier = match arguments.first().map(|argument| &argument.kind) {
                Some(ExpressionKind::String(value)) => value.clone(),
                _ => String::new(),
            };
            return Ok(self.push(
                NodeKind::Input {
                    function: callee.into(),
                    identifier,
                },
                type_,
                vec![],
                expression.span,
            ));
        }
        if callee == "isdefined" {
            return Ok(self.push(
                NodeKind::IsDefined {
                    identifier: string_literal(&arguments[0]),
                },
                type_,
                vec![],
                expression.span,
            ));
        }
        if callee == "set" {
            let value = self.lower_expression(&arguments[0])?;
            return Ok(self.push(
                NodeKind::Set {
                    identifier: string_literal(&arguments[1]),
                },
                type_,
                vec![value],
                expression.span,
            ));
        }
        if callee == "sequence" {
            let first = self.lower_expression(&arguments[0])?;
            let last = self.lower_expression(&arguments[1])?;
            return Ok(self.push(
                NodeKind::Sequence,
                type_,
                vec![first, last],
                expression.span,
            ));
        }
        if callee == "while" {
            let init = self.lower_expression(&arguments[0])?;
            let condition = self.lower_expression(&arguments[1])?;
            let loop_body = self.lower_expression(&arguments[2])?;
            return Ok(self.push(
                NodeKind::While {
                    max_iterations: integer_literal(&arguments[3]),
                },
                type_,
                vec![init, condition, loop_body],
                expression.span,
            ));
        }
        let is_float_constructor =
            matches!(type_, Type::Float(2..=4)) && matches!(callee, "float2" | "float3" | "float4");
        let mut inputs = Vec::with_capacity(arguments.len());
        for argument in arguments {
            // Designer has native float-vector constants. Keep integer literals in a float
            // constructor as float constants instead of materializing int -> float nodes.
            let input = if is_float_constructor {
                match &argument.kind {
                    ExpressionKind::Integer(value) => self.push(
                        NodeKind::Constant {
                            value: value.clone(),
                        },
                        Type::Float(1),
                        vec![],
                        argument.span,
                    ),
                    _ => self.lower_expression(argument)?,
                }
            } else {
                self.lower_expression(argument)?
            };
            inputs.push(input);
        }
        if is_float_constructor {
            for (index, argument) in arguments.iter().enumerate() {
                let argument_type = self.type_of(argument)?;
                if !matches!(argument.kind, ExpressionKind::Integer(_)) {
                    if let Type::Int(dimension) = argument_type {
                        inputs[index] = self.convert_if_needed(
                            inputs[index],
                            argument_type,
                            Type::Float(dimension),
                            argument.span,
                        )?;
                    }
                }
            }
        }
        let kind = match callee {
            "sample_gray" => NodeKind::Sample { color: false },
            "sample_color" => NodeKind::Sample { color: true },
            "dot" => NodeKind::Dot,
            "to_float" | "to_float2" | "to_float3" | "to_float4" => NodeKind::ConvertIntToFloat,
            "int2" | "int3" | "int4" | "float2" | "float3" | "float4" => NodeKind::VectorCompose,
            "float2x2" | "float3x3" | "float4x4" => NodeKind::MatrixExpansion,
            _ => NodeKind::Function {
                name: callee.into(),
            },
        };
        if matches!(
            callee,
            "abs"
                | "min"
                | "max"
                | "pow"
                | "sqrt"
                | "floor"
                | "ceil"
                | "clamp"
                | "saturate"
                | "lerp"
                | "rsqrt"
                | "frac"
                | "sign"
                | "step"
                | "smoothstep"
                | "length"
                | "distance"
                | "normalize"
                | "cross"
                | "reflect"
                | "radians"
                | "degrees"
                | "rcp"
                | "mad"
        ) {
            return self.lower_expanded_function(callee, inputs, type_, expression.span);
        }
        Ok(self.push(kind, type_, inputs, expression.span))
    }

    fn lower_expanded_function(
        &mut self,
        callee: &str,
        inputs: Vec<NodeId>,
        type_: Type,
        span: Span,
    ) -> Result<NodeId, Diagnostic> {
        if matches!(type_, Type::Float(2..=4))
            && matches!(
                callee,
                "abs"
                    | "min"
                    | "max"
                    | "pow"
                    | "sqrt"
                    | "floor"
                    | "ceil"
                    | "clamp"
                    | "saturate"
                    | "rsqrt"
                    | "frac"
                    | "sign"
                    | "step"
                    | "smoothstep"
                    | "radians"
                    | "degrees"
                    | "rcp"
                    | "mad"
            )
        {
            let dimension = match type_ {
                Type::Float(dimension) => dimension,
                _ => unreachable!(),
            };
            let components = (0..dimension)
                .map(|index| {
                    let scalar_inputs = inputs
                        .iter()
                        .map(|input| self.component(*input, index, span))
                        .collect();
                    self.lower_expanded_function(callee, scalar_inputs, Type::Float(1), span)
                })
                .collect::<Result<Vec<_>, _>>()?;
            return Ok(self.push(NodeKind::VectorCompose, type_, components, span));
        }
        match callee {
            "abs" | "min" | "max" | "pow" | "sqrt" | "floor" | "ceil" => Ok(self.push(
                NodeKind::Function {
                    name: callee.into(),
                },
                type_,
                inputs,
                span,
            )),
            "clamp" => {
                let maximum = self.push(
                    NodeKind::Function { name: "min".into() },
                    Type::Float(1),
                    vec![inputs[0], inputs[2]],
                    span,
                );
                Ok(self.push(
                    NodeKind::Function { name: "max".into() },
                    Type::Float(1),
                    vec![maximum, inputs[1]],
                    span,
                ))
            }
            "saturate" => {
                let zero = self.constant_float("0.0", span);
                let one = self.constant_float("1.0", span);
                self.lower_expanded_function(
                    "clamp",
                    vec![inputs[0], zero, one],
                    Type::Float(1),
                    span,
                )
            }
            "lerp" => {
                let delta = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Subtract,
                    },
                    type_,
                    vec![inputs[1], inputs[0]],
                    span,
                );
                let scaled = if matches!(type_, Type::Float(2..=4)) {
                    self.push(
                        NodeKind::ScalarMultiplication,
                        type_,
                        vec![delta, inputs[2]],
                        span,
                    )
                } else {
                    self.push(
                        NodeKind::BinaryOperation {
                            operator: BinaryOperator::Multiply,
                        },
                        type_,
                        vec![delta, inputs[2]],
                        span,
                    )
                };
                Ok(self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Add,
                    },
                    type_,
                    vec![inputs[0], scaled],
                    span,
                ))
            }
            "rsqrt" => {
                let square_root = self.push(
                    NodeKind::Function {
                        name: "sqrt".into(),
                    },
                    Type::Float(1),
                    vec![inputs[0]],
                    span,
                );
                let one = self.constant_float("1.0", span);
                Ok(self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Divide,
                    },
                    Type::Float(1),
                    vec![one, square_root],
                    span,
                ))
            }
            "frac" => {
                let integral = self.push(
                    NodeKind::Function {
                        name: "floor".into(),
                    },
                    Type::Float(1),
                    vec![inputs[0]],
                    span,
                );
                Ok(self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Subtract,
                    },
                    Type::Float(1),
                    vec![inputs[0], integral],
                    span,
                ))
            }
            "sign" => {
                let zero = self.constant_float("0.0", span);
                let one = self.constant_float("1.0", span);
                let negative_one = self.constant_float("-1.0", span);
                let positive = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Greater,
                    },
                    Type::Bool,
                    vec![inputs[0], zero],
                    span,
                );
                let negative = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Less,
                    },
                    Type::Bool,
                    vec![inputs[0], zero],
                    span,
                );
                let signed = self.push(
                    NodeKind::Conditional,
                    Type::Float(1),
                    vec![negative, negative_one, zero],
                    span,
                );
                Ok(self.push(
                    NodeKind::Conditional,
                    type_,
                    vec![positive, one, signed],
                    span,
                ))
            }
            "step" => {
                let zero = self.constant_float("0.0", span);
                let one = self.constant_float("1.0", span);
                let below = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Less,
                    },
                    Type::Bool,
                    vec![inputs[1], inputs[0]],
                    span,
                );
                Ok(self.push(NodeKind::Conditional, type_, vec![below, zero, one], span))
            }
            "smoothstep" => {
                let zero = self.constant_float("0.0", span);
                let one = self.constant_float("1.0", span);
                let numerator = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Subtract,
                    },
                    Type::Float(1),
                    vec![inputs[2], inputs[0]],
                    span,
                );
                let denominator = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Subtract,
                    },
                    Type::Float(1),
                    vec![inputs[1], inputs[0]],
                    span,
                );
                let raw_t = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Divide,
                    },
                    Type::Float(1),
                    vec![numerator, denominator],
                    span,
                );
                let low = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Greater,
                    },
                    Type::Bool,
                    vec![raw_t, zero],
                    span,
                );
                let high = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Less,
                    },
                    Type::Bool,
                    vec![raw_t, one],
                    span,
                );
                let clamped = self.push(
                    NodeKind::Conditional,
                    Type::Float(1),
                    vec![low, raw_t, zero],
                    span,
                );
                let t = self.push(
                    NodeKind::Conditional,
                    Type::Float(1),
                    vec![high, clamped, one],
                    span,
                );
                let two = self.constant_float("2.0", span);
                let three = self.constant_float("3.0", span);
                let t2 = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Multiply,
                    },
                    Type::Float(1),
                    vec![t, t],
                    span,
                );
                let twice_t = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Multiply,
                    },
                    Type::Float(1),
                    vec![two, t],
                    span,
                );
                let inner = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Subtract,
                    },
                    Type::Float(1),
                    vec![three, twice_t],
                    span,
                );
                Ok(self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Multiply,
                    },
                    Type::Float(1),
                    vec![t2, inner],
                    span,
                ))
            }
            "length" => {
                let dot = self.push(
                    NodeKind::Dot,
                    Type::Float(1),
                    vec![inputs[0], inputs[0]],
                    span,
                );
                Ok(self.push(
                    NodeKind::Function {
                        name: "sqrt".into(),
                    },
                    Type::Float(1),
                    vec![dot],
                    span,
                ))
            }
            "distance" => {
                let input_type = self.nodes[inputs[0] as usize].type_;
                let delta = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Subtract,
                    },
                    input_type,
                    vec![inputs[0], inputs[1]],
                    span,
                );
                let dot = self.push(NodeKind::Dot, Type::Float(1), vec![delta, delta], span);
                Ok(self.push(
                    NodeKind::Function {
                        name: "sqrt".into(),
                    },
                    Type::Float(1),
                    vec![dot],
                    span,
                ))
            }
            "normalize" => {
                let dot = self.push(
                    NodeKind::Dot,
                    Type::Float(1),
                    vec![inputs[0], inputs[0]],
                    span,
                );
                let inverse =
                    self.lower_expanded_function("rsqrt", vec![dot], Type::Float(1), span)?;
                Ok(self.push(
                    NodeKind::ScalarMultiplication,
                    type_,
                    vec![inputs[0], inverse],
                    span,
                ))
            }
            "cross" => {
                let x = self.cross_component(inputs[0], inputs[1], "y", "z", span);
                let y = self.cross_component(inputs[0], inputs[1], "z", "x", span);
                let z = self.cross_component(inputs[0], inputs[1], "x", "y", span);
                Ok(self.push(NodeKind::VectorCompose, Type::Float(3), vec![x, y, z], span))
            }
            "reflect" => {
                let dot = self.push(
                    NodeKind::Dot,
                    Type::Float(1),
                    vec![inputs[1], inputs[0]],
                    span,
                );
                let two = self.constant_float("2.0", span);
                let scale = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Multiply,
                    },
                    Type::Float(1),
                    vec![two, dot],
                    span,
                );
                let scaled = self.push(
                    NodeKind::ScalarMultiplication,
                    type_,
                    vec![inputs[1], scale],
                    span,
                );
                Ok(self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Subtract,
                    },
                    type_,
                    vec![inputs[0], scaled],
                    span,
                ))
            }
            "radians" => {
                let factor = self.constant_float("0.017453292519943295", span);
                Ok(self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Multiply,
                    },
                    type_,
                    vec![inputs[0], factor],
                    span,
                ))
            }
            "degrees" => {
                let factor = self.constant_float("57.29577951308232", span);
                Ok(self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Multiply,
                    },
                    type_,
                    vec![inputs[0], factor],
                    span,
                ))
            }
            "rcp" => {
                let one = self.constant_float("1.0", span);
                Ok(self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Divide,
                    },
                    type_,
                    vec![one, inputs[0]],
                    span,
                ))
            }
            "mad" => {
                let product = self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Multiply,
                    },
                    type_,
                    vec![inputs[0], inputs[1]],
                    span,
                );
                Ok(self.push(
                    NodeKind::BinaryOperation {
                        operator: BinaryOperator::Add,
                    },
                    type_,
                    vec![product, inputs[2]],
                    span,
                ))
            }
            _ => unreachable!(),
        }
    }

    fn constant_float(&mut self, value: &str, span: Span) -> NodeId {
        self.push(
            NodeKind::Constant {
                value: value.into(),
            },
            Type::Float(1),
            vec![],
            span,
        )
    }

    fn cross_component(
        &mut self,
        left: NodeId,
        right: NodeId,
        left_name: &str,
        right_name: &str,
        span: Span,
    ) -> NodeId {
        let component_index = |name| match name {
            "x" => 0,
            "y" => 1,
            "z" => 2,
            _ => unreachable!(),
        };
        let a = self.component(left, component_index(left_name), span);
        let b = self.component(right, component_index(right_name), span);
        let product_a = self.push(
            NodeKind::BinaryOperation {
                operator: BinaryOperator::Multiply,
            },
            Type::Float(1),
            vec![a, b],
            span,
        );
        let opposite = match (left_name, right_name) {
            ("y", "z") => ("z", "y"),
            ("z", "x") => ("x", "z"),
            _ => ("y", "x"),
        };
        let c = self.component(left, component_index(opposite.0), span);
        let d = self.component(right, component_index(opposite.1), span);
        let product_b = self.push(
            NodeKind::BinaryOperation {
                operator: BinaryOperator::Multiply,
            },
            Type::Float(1),
            vec![c, d],
            span,
        );
        self.push(
            NodeKind::BinaryOperation {
                operator: BinaryOperator::Subtract,
            },
            Type::Float(1),
            vec![product_a, product_b],
            span,
        )
    }

    fn component(&mut self, input: NodeId, index: u8, span: Span) -> NodeId {
        let node = self.nodes[input as usize].clone();
        if let NodeKind::VectorCompose = node.kind {
            if node.inputs.len() == 1 && type_dimension(node.type_) > 1 {
                return node.inputs[0];
            }
            let mut offset = 0;
            for component in node.inputs {
                let width = type_dimension(self.nodes[component as usize].type_);
                if index < offset + width {
                    if width == 1 {
                        return component;
                    }
                    return self.push(
                        NodeKind::Swizzle {
                            pattern: component_name(index - offset).into(),
                        },
                        Type::Float(1),
                        vec![component],
                        span,
                    );
                }
                offset += width;
            }
            return self.constant_float("0.0", span);
        }
        self.push(
            NodeKind::Swizzle {
                pattern: component_name(index).into(),
            },
            Type::Float(1),
            vec![input],
            span,
        )
    }

    fn lower_binary(
        &mut self,
        operator: BinaryOperator,
        left: &Expression,
        right: &Expression,
        expression: &Expression,
        type_: Type,
    ) -> Result<NodeId, Diagnostic> {
        let left_type = self.type_of(left)?;
        let right_type = self.type_of(right)?;
        let mut left_id = self.lower_expression(left)?;
        let mut right_id = self.lower_expression(right)?;
        if let (Type::Matrix(rows, columns), Type::Float(dimension)) = (left_type, right_type) {
            if columns != dimension {
                return Err(Diagnostic::error(
                    "DSL1407",
                    "Matrix columns do not match the vector dimension.",
                    "Use a vector with the same dimension as the matrix columns.",
                    expression.span,
                ));
            }
            let matrix_inputs = self.nodes[left_id as usize].inputs.clone();
            let mut row_results = Vec::with_capacity(rows as usize);
            for row in 0..rows as usize {
                let start = row * columns as usize;
                let row_inputs = matrix_inputs[start..start + columns as usize].to_vec();
                let row_vector = self.push(
                    NodeKind::VectorCompose,
                    Type::Float(columns),
                    row_inputs,
                    expression.span,
                );
                row_results.push(self.push(
                    NodeKind::Dot,
                    Type::Float(1),
                    vec![row_vector, right_id],
                    expression.span,
                ));
            }
            if rows == 1 {
                return Ok(row_results[0]);
            }
            return Ok(self.push(
                NodeKind::VectorCompose,
                Type::Float(rows),
                row_results,
                expression.span,
            ));
        }
        if left_type != right_type && same_dimension_numeric(left_type, right_type) {
            left_id = self.convert_if_needed(left_id, left_type, type_, left.span)?;
            right_id = self.convert_if_needed(right_id, right_type, type_, right.span)?;
        }
        if operator == BinaryOperator::Multiply {
            if is_float_vector(left_type) && right_type == Type::Float(1) {
                return Ok(self.push(
                    NodeKind::ScalarMultiplication,
                    type_,
                    vec![left_id, right_id],
                    expression.span,
                ));
            }
            if left_type == Type::Float(1) && is_float_vector(right_type) {
                return Ok(self.push(
                    NodeKind::ScalarMultiplication,
                    type_,
                    vec![right_id, left_id],
                    expression.span,
                ));
            }
        }
        Ok(self.push(
            NodeKind::BinaryOperation { operator },
            type_,
            vec![left_id, right_id],
            expression.span,
        ))
    }

    fn convert_if_needed(
        &mut self,
        input: NodeId,
        source: Type,
        target: Type,
        span: Span,
    ) -> Result<NodeId, Diagnostic> {
        if source == target {
            return Ok(input);
        }
        if matches!((source, target), (Type::Int(a), Type::Float(b)) if a == b) {
            return Ok(self.push(NodeKind::ConvertIntToFloat, target, vec![input], span));
        }
        Err(Diagnostic::error(
            "DSL1404",
            format!(
                "Cannot lower conversion from {} to {}.",
                source.name(),
                target.name()
            ),
            "Use a supported explicit numeric conversion.",
            span,
        ))
    }

    fn type_of(&self, expression: &Expression) -> Result<Type, Diagnostic> {
        self.expression_types
            .get(&expression.span)
            .copied()
            .ok_or_else(|| {
                Diagnostic::error(
                    "DSL1405",
                    "Missing semantic type for expression.",
                    "Run semantic analysis before Graph IR lowering.",
                    expression.span,
                )
            })
    }

    fn push(&mut self, kind: NodeKind, type_: Type, inputs: Vec<NodeId>, source: Span) -> NodeId {
        let id = self.nodes.len() as NodeId;
        self.nodes.push(Node {
            id,
            type_,
            inputs,
            kind,
            source,
        });
        id
    }
}

fn declared_type(name: &str, span: Span) -> Result<Type, Diagnostic> {
    match name {
        "bool" => Ok(Type::Bool),
        "int" => Ok(Type::Int(1)),
        "int2" => Ok(Type::Int(2)),
        "int3" => Ok(Type::Int(3)),
        "int4" => Ok(Type::Int(4)),
        "float" => Ok(Type::Float(1)),
        "float2" => Ok(Type::Float(2)),
        "float3" => Ok(Type::Float(3)),
        "float4" => Ok(Type::Float(4)),
        "float2x2" => Ok(Type::Matrix(2, 2)),
        "float3x3" => Ok(Type::Matrix(3, 3)),
        "float4x4" => Ok(Type::Matrix(4, 4)),
        "string" => Ok(Type::String),
        _ => Err(Diagnostic::error(
            "DSL1406",
            format!("Unknown declared type '{name}'."),
            "Use a supported DSL type.",
            span,
        )),
    }
}

fn same_dimension_numeric(left: Type, right: Type) -> bool {
    matches!((left, right), (Type::Int(a), Type::Float(b)) | (Type::Float(a), Type::Int(b)) if a == b)
}

fn is_float_vector(type_: Type) -> bool {
    matches!(type_, Type::Float(2..=4))
}

fn component_name(index: u8) -> &'static str {
    match index {
        0 => "x",
        1 => "y",
        2 => "z",
        3 => "w",
        _ => unreachable!(),
    }
}

fn type_dimension(type_: Type) -> u8 {
    match type_ {
        Type::Int(dimension) | Type::Float(dimension) => dimension,
        _ => 1,
    }
}

fn program_span(program: &Program) -> Span {
    program
        .statements
        .first()
        .map(|statement| match statement {
            Statement::VariableDeclaration { span, .. } | Statement::Return { span, .. } => *span,
        })
        .unwrap_or(Span {
            start: crate::diagnostic::Position { line: 1, column: 1 },
            end: crate::diagnostic::Position { line: 1, column: 1 },
        })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::parser::parse;
    use crate::semantics::analyze;

    #[test]
    fn lowers_sampling_swizzle_vector_compose_and_output_deterministically() {
        let program = parse(
            "float2 uv = get_float2(\"$pos\"); float4 color = sample_color(uv, 0, 0); float3 rgb = color.xyz; return float4(rgb, color.x);",
        )
        .unwrap();
        let semantics = analyze(&program);
        let graph = lower(&program, &semantics).unwrap();
        assert_eq!(graph.output, graph.nodes.last().unwrap().id);
        assert!(graph
            .nodes
            .iter()
            .any(|node| matches!(node.kind, NodeKind::Input { .. })));
        assert!(graph
            .nodes
            .iter()
            .any(|node| matches!(node.kind, NodeKind::Sample { color: true })));
        assert!(graph
            .nodes
            .iter()
            .any(|node| matches!(node.kind, NodeKind::Swizzle { .. })));
        assert!(graph
            .nodes
            .iter()
            .any(|node| matches!(node.kind, NodeKind::VectorCompose)));
        assert!(graph
            .nodes
            .iter()
            .enumerate()
            .all(|(index, node)| node.id == index as NodeId));
    }

    #[test]
    fn normalizes_scalar_vector_multiplication_and_converts_int_vectors() {
        let program = parse(
            "int3 integers = int3(1, 2, 3); float scalar = 0.5; float3 value = scalar * float3(1.0, 1.0, 1.0) * integers; return float4(value, 1.0);",
        )
        .unwrap();
        let semantics = analyze(&program);
        let graph = lower(&program, &semantics).unwrap();
        assert!(graph
            .nodes
            .iter()
            .any(|node| matches!(node.kind, NodeKind::ScalarMultiplication)));
        assert!(graph
            .nodes
            .iter()
            .any(|node| matches!(node.kind, NodeKind::ConvertIntToFloat)));
    }

    #[test]
    fn preserves_constant_output_graph_ir_snapshot() {
        let program = parse("float value = 0.5; return value;").unwrap();
        let semantics = analyze(&program);
        let graph = lower(&program, &semantics).unwrap();
        let snapshot = graph
            .nodes
            .iter()
            .map(|node| format!("{}:{:?}:{}", node.id, node.kind, node.type_.name()))
            .collect::<Vec<_>>()
            .join("\n");

        assert_eq!(
            snapshot,
            "0:Constant { value: \"0.5\" }:float\n1:Output:float"
        );
        assert_eq!(graph.output, 1);
    }

    #[test]
    fn expands_matrix_vector_multiply_into_row_dots() {
        let program = parse(
            "float2x2 matrix = float2x2(1.0, 0.0, 0.0, 1.0); float2 value = matrix * float2(2.0, 3.0); return float4(value, 0.0, 1.0);",
        )
        .unwrap();
        let semantics = analyze(&program);
        let graph = lower(&program, &semantics).unwrap();
        assert_eq!(
            graph
                .nodes
                .iter()
                .filter(|node| matches!(node.kind, NodeKind::MatrixExpansion))
                .count(),
            1
        );
        assert_eq!(
            graph
                .nodes
                .iter()
                .filter(|node| matches!(node.kind, NodeKind::Dot))
                .count(),
            2
        );
        assert!(graph.nodes.iter().any(|node| {
            matches!(node.kind, NodeKind::VectorCompose) && node.type_ == Type::Float(2)
        }));
    }

    #[test]
    fn keeps_integer_literals_as_float_constants_in_float_vector_constructors() {
        let program = parse("float3 value = float3(1, 2, 3); return float4(value, 1.0);").unwrap();
        let semantics = analyze(&program);
        let graph = lower(&program, &semantics).unwrap();
        assert_eq!(
            graph
                .nodes
                .iter()
                .filter(|node| matches!(node.kind, NodeKind::ConvertIntToFloat))
                .count(),
            0
        );
        assert!(!graph.nodes.iter().any(|node| node.type_ == Type::Int(1)));
    }

    #[test]
    fn converts_integer_variables_but_not_literals_in_float_vector_constructors() {
        let program =
            parse("int a = 2; float3 value = float3(a, 2, 3); return float4(value, 1.0);").unwrap();
        let semantics = analyze(&program);
        let graph = lower(&program, &semantics).unwrap();
        assert_eq!(
            graph
                .nodes
                .iter()
                .filter(|node| matches!(node.kind, NodeKind::ConvertIntToFloat))
                .count(),
            1
        );
        assert_eq!(
            graph
                .nodes
                .iter()
                .filter(|node| node.type_ == Type::Int(1))
                .count(),
            1
        );
    }

    #[test]
    fn lowers_ternary_expressions_to_a_conditional_node() {
        let program = parse(
            "bool enabled = get_bool(\"enabled\"); float value = enabled ? 1.0 : 0.0; return value;",
        )
        .unwrap();
        let semantics = analyze(&program);
        let graph = lower(&program, &semantics).unwrap();
        assert!(graph
            .nodes
            .iter()
            .any(|node| matches!(node.kind, NodeKind::Conditional)));
    }

    #[test]
    fn expands_hlsl_helpers_without_function_package_nodes() {
        let program = parse(
            "float3 a = float3(1.0, 0.0, 0.0); float3 b = float3(0.0, 1.0, 0.0); float3 value = normalize(cross(a, b)); float amount = distance(a, b); float3 result = reflect(value, b) * rcp(amount); return float4(result, 1.0);",
        ).unwrap();
        let semantics = analyze(&program);
        assert!(!semantics.has_errors(), "{:?}", semantics.diagnostics);
        let graph = lower(&program, &semantics).unwrap();
        let forbidden = ["normalize", "cross", "distance", "reflect", "rcp"];
        assert!(!graph.nodes.iter().any(|node| matches!(&node.kind, NodeKind::Function { name } if forbidden.contains(&name.as_str()))));
        assert!(graph.nodes.iter().any(|node| node.kind == NodeKind::Dot));
        assert!(graph
            .nodes
            .iter()
            .any(|node| matches!(node.kind, NodeKind::VectorCompose)));
    }

    #[test]
    fn preserves_probed_designer_math_as_native_function_nodes() {
        let program = parse(
            "float2 polar = cartesian(1.0, 0.5); float2 waves = sin(polar) + cos(polar) + tan(polar); float2 curves = exp(waves) + log(float2(1.0)) + log2(float2(2.0)) + pow2(waves); float angle = atan2(curves); return angle + rand(1.0);",
        )
        .unwrap();
        let semantics = analyze(&program);
        assert!(!semantics.has_errors(), "{:?}", semantics.diagnostics);
        let graph = lower(&program, &semantics).unwrap();
        let expected = [
            "cartesian",
            "sin",
            "cos",
            "tan",
            "exp",
            "log",
            "log2",
            "pow2",
            "atan2",
            "rand",
        ];
        for name in expected {
            assert!(graph.nodes.iter().any(
                |node| matches!(&node.kind, NodeKind::Function { name: actual } if actual == name)
            ));
        }
        assert!(graph.nodes.iter().any(|node| {
            matches!(&node.kind, NodeKind::Function { name } if name == "cartesian")
                && node.type_ == Type::Float(2)
        }));
        assert!(graph.nodes.iter().any(|node| {
            matches!(&node.kind, NodeKind::Function { name } if name == "atan2")
                && node.type_ == Type::Float(1)
        }));
    }

    #[test]
    fn lowers_state_and_control_flow_configuration_into_dedicated_nodes() {
        let program = parse(
            "float init = set(0.0, \"counter\"); bool defined = isdefined(\"counter\"); float body = set(get_float(\"counter\") + 1.0, \"counter\"); float looped = while(init, get_float(\"counter\") >= 4.0, body, -1); return sequence(defined, looped);",
        )
        .unwrap();
        let semantics = analyze(&program);
        assert!(!semantics.has_errors(), "{:?}", semantics.diagnostics);
        let graph = lower(&program, &semantics).unwrap();
        assert_eq!(
            graph
                .nodes
                .iter()
                .filter(|node| matches!(&node.kind, NodeKind::Set { identifier } if identifier == "counter"))
                .count(),
            2
        );
        assert!(graph.nodes.iter().any(|node| {
            matches!(&node.kind, NodeKind::IsDefined { identifier } if identifier == "counter")
                && node.inputs.is_empty()
        }));
        assert!(graph.nodes.iter().any(|node| {
            matches!(&node.kind, NodeKind::While { max_iterations } if max_iterations == "-1")
                && node.inputs.len() == 3
                && node.type_ == Type::Float(1)
        }));
        assert!(graph.nodes.iter().any(|node| {
            matches!(node.kind, NodeKind::Sequence)
                && node.inputs.len() == 2
                && node.type_ == Type::Float(1)
        }));
        assert!(!graph.nodes.iter().any(|node| {
            matches!(&node.kind, NodeKind::Constant { value } if value == "counter" || value == "-1")
        }));
    }
}

fn string_literal(expression: &Expression) -> String {
    match &expression.kind {
        ExpressionKind::String(value) => value.clone(),
        _ => unreachable!("semantic analysis requires a string literal"),
    }
}

fn integer_literal(expression: &Expression) -> String {
    match &expression.kind {
        ExpressionKind::Integer(value) => value.clone(),
        ExpressionKind::Unary {
            operator: UnaryOperator::Negate,
            expression,
        } => match &expression.kind {
            ExpressionKind::Integer(value) => format!("-{value}"),
            _ => unreachable!("semantic analysis requires an integer literal"),
        },
        _ => unreachable!("semantic analysis requires an integer literal"),
    }
}
