use std::collections::HashMap;

use crate::ast::{BinaryOperator, Expression, ExpressionKind, Program, Statement, UnaryOperator};
use crate::diagnostic::{Diagnostic, Severity, Span};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Type {
    Bool,
    Int(u8),
    Float(u8),
    Matrix(u8, u8),
    String,
}

impl Type {
    pub fn name(self) -> String {
        match self {
            Self::Bool => "bool".into(),
            Self::Int(1) => "int".into(),
            Self::Int(dimension) => format!("int{dimension}"),
            Self::Float(1) => "float".into(),
            Self::Float(dimension) => format!("float{dimension}"),
            Self::Matrix(rows, columns) => format!("float{rows}x{columns}"),
            Self::String => "string".into(),
        }
    }

    fn numeric_dimension(self) -> Option<u8> {
        match self {
            Self::Int(dimension) | Self::Float(dimension) => Some(dimension),
            _ => None,
        }
    }

    fn is_numeric(self) -> bool {
        self.numeric_dimension().is_some()
    }

    fn is_float(self) -> bool {
        matches!(self, Self::Float(_))
    }
}

pub struct SemanticResult {
    pub diagnostics: Vec<Diagnostic>,
    pub output_type: Option<Type>,
    pub expression_types: HashMap<Span, Type>,
}

impl SemanticResult {
    pub fn has_errors(&self) -> bool {
        self.diagnostics
            .iter()
            .any(|diagnostic| diagnostic.severity == Severity::Error)
    }
}

pub fn analyze(program: &Program) -> SemanticResult {
    Analyzer::default().analyze(program)
}

#[derive(Default)]
struct Analyzer {
    variables: HashMap<String, Variable>,
    diagnostics: Vec<Diagnostic>,
    output_type: Option<Type>,
    return_seen: bool,
    expression_types: HashMap<Span, Type>,
}

struct Variable {
    type_: Type,
    declared_at: Span,
    used: bool,
}

impl Analyzer {
    fn analyze(mut self, program: &Program) -> SemanticResult {
        for statement in &program.statements {
            self.analyze_statement(statement);
        }
        if !self.return_seen {
            self.error(
                "DSL1311",
                "Program must contain one return statement.",
                "Return a supported DSL value expression.",
                Span {
                    start: crate::diagnostic::Position { line: 1, column: 1 },
                    end: crate::diagnostic::Position { line: 1, column: 1 },
                },
            );
        }
        for (name, variable) in &self.variables {
            if !variable.used {
                self.diagnostics.push(Diagnostic {
                    code: "DSL2001",
                    severity: Severity::Info,
                    message: format!("Variable '{name}' is declared but never used."),
                    suggestion: "Use the variable or remove its declaration.".into(),
                    span: variable.declared_at,
                });
            }
        }
        SemanticResult {
            diagnostics: self.diagnostics,
            output_type: self.output_type,
            expression_types: self.expression_types,
        }
    }

    fn analyze_statement(&mut self, statement: &Statement) {
        match statement {
            Statement::VariableDeclaration {
                type_name,
                name,
                initializer,
                span,
            } => {
                let Some(declared_type) = parse_type(type_name) else {
                    self.error(
                        "DSL1312",
                        format!("Unsupported declared type '{type_name}'."),
                        "Use a documented DSL type.",
                        *span,
                    );
                    return;
                };
                if self.variables.contains_key(name) {
                    self.error(
                        "DSL1310",
                        format!("Variable '{name}' is already declared."),
                        "Use a distinct variable name.",
                        *span,
                    );
                    return;
                }
                if let Some(initializer_type) = self.analyze_expression(initializer) {
                    if !is_assignable(declared_type, initializer_type) {
                        self.error(
                            "DSL1305",
                            format!(
                                "Cannot initialize {} with {}.",
                                declared_type.name(),
                                initializer_type.name()
                            ),
                            "Use the declared type or an explicit conversion.",
                            initializer.span,
                        );
                    }
                }
                self.variables.insert(
                    name.clone(),
                    Variable {
                        type_: declared_type,
                        declared_at: *span,
                        used: false,
                    },
                );
            }
            Statement::Return { expression, span } => {
                if self.return_seen {
                    self.error(
                        "DSL1313",
                        "Only one return statement is supported.",
                        "Combine output expressions into one return statement.",
                        *span,
                    );
                    return;
                }
                self.return_seen = true;
                let Some(type_) = self.analyze_expression(expression) else {
                    return;
                };
                self.output_type = Some(type_);
            }
        }
    }

    fn analyze_expression(&mut self, expression: &Expression) -> Option<Type> {
        let result = match &expression.kind {
            ExpressionKind::Bool(_) => Some(Type::Bool),
            ExpressionKind::Integer(_) => Some(Type::Int(1)),
            ExpressionKind::Float(_) => Some(Type::Float(1)),
            ExpressionKind::String(_) => Some(Type::String),
            ExpressionKind::Identifier(name) => {
                if let Some(variable) = self.variables.get_mut(name) {
                    variable.used = true;
                    Some(variable.type_)
                } else {
                    self.error(
                        "DSL1302",
                        format!("Undefined variable '{name}'."),
                        "Declare the variable before using it.",
                        expression.span,
                    );
                    None
                }
            }
            ExpressionKind::Call { callee, arguments } => {
                self.analyze_call(callee, arguments, expression.span)
            }
            ExpressionKind::Member {
                expression: base,
                member,
            } => {
                let base_type = self.analyze_expression(base)?;
                self.analyze_swizzle(base_type, member, expression.span)
            }
            ExpressionKind::Unary {
                operator,
                expression: operand,
            } => {
                let operand_type = self.analyze_expression(operand)?;
                match operator {
                    UnaryOperator::Negate if operand_type.is_numeric() => Some(operand_type),
                    UnaryOperator::Not if operand_type == Type::Bool => Some(Type::Bool),
                    UnaryOperator::Negate => {
                        self.error(
                            "DSL1306",
                            format!("Unary '-' cannot be applied to {}.", operand_type.name()),
                            "Use unary '-' only with int or float values.",
                            expression.span,
                        );
                        None
                    }
                    UnaryOperator::Not => {
                        self.error(
                            "DSL1306",
                            format!("Unary '!' cannot be applied to {}.", operand_type.name()),
                            "Use unary '!' only with bool values.",
                            expression.span,
                        );
                        None
                    }
                }
            }
            ExpressionKind::Binary {
                operator,
                left,
                right,
            } => {
                let left_type = self.analyze_expression(left)?;
                let right_type = self.analyze_expression(right)?;
                self.analyze_binary(*operator, left_type, right_type, expression.span)
            }
            ExpressionKind::Conditional {
                condition,
                when_true,
                when_false,
            } => {
                let condition_type = self.analyze_expression(condition)?;
                if condition_type != Type::Bool {
                    self.error(
                        "DSL1308",
                        format!(
                            "Conditional condition must be bool, found {}.",
                            condition_type.name()
                        ),
                        "Use a boolean comparison or bool variable before '?'.",
                        condition.span,
                    );
                    return None;
                }
                let true_type = self.analyze_expression(when_true)?;
                let false_type = self.analyze_expression(when_false)?;
                if true_type == false_type {
                    Some(true_type)
                } else if let Some(type_) = compatible_numeric_type(true_type, false_type) {
                    Some(type_)
                } else {
                    self.error(
                        "DSL1308",
                        format!(
                            "Conditional branches have incompatible types {} and {}.",
                            true_type.name(),
                            false_type.name()
                        ),
                        "Return compatible types from both branches.",
                        expression.span,
                    );
                    None
                }
            }
        };
        if let Some(type_) = result {
            self.expression_types.insert(expression.span, type_);
        }
        result
    }

    fn analyze_call(&mut self, callee: &str, arguments: &[Expression], span: Span) -> Option<Type> {
        if let Some(type_) = constructor_type(callee) {
            return self.analyze_constructor(type_, arguments, span);
        }
        let argument_types: Option<Vec<_>> = arguments
            .iter()
            .map(|argument| self.analyze_expression(argument))
            .collect();
        let argument_types = argument_types?;
        let Some(signature) = builtin_signature(callee) else {
            self.error(
                "DSL1303",
                format!("Unknown function '{callee}'."),
                "Call a documented DSL built-in function.",
                span,
            );
            return None;
        };
        if !signature.accepts(&argument_types) {
            self.error(
                "DSL1304",
                format!("Invalid arguments for {callee}."),
                signature.suggestion(),
                span,
            );
            return None;
        }
        if matches!(
            &signature,
            BuiltinSignature::SampleGray | BuiltinSignature::SampleColor
        ) && (!is_design_time_integer(&arguments[1]) || !is_design_time_integer(&arguments[2]))
        {
            self.error(
                "DSL1315",
                format!(
                    "{callee} input_index and filtering must be compile-time integer literals."
                ),
                "Use literal integer values for input_index and filtering; graph inputs cannot drive Designer sampling settings.",
                span,
            );
            return None;
        }
        let variable_name = match callee {
            "set" => arguments.get(1),
            "isdefined" => arguments.first(),
            _ => None,
        };
        if variable_name.is_some_and(|argument| !is_string_literal(argument)) {
            self.error(
                "DSL1316",
                format!("{callee} variable name must be a non-empty string literal."),
                "Write the variable name directly in quotes so Designer can store it as a node property.",
                span,
            );
            return None;
        }
        if callee == "while" && !is_design_time_integer(&arguments[3]) {
            self.error(
                "DSL1316",
                "while max_iterations must be a compile-time integer literal.",
                "Use an integer such as 32, or -1 to disable the iteration limit.",
                span,
            );
            return None;
        }
        Some(signature.return_type(&argument_types))
    }

    fn analyze_constructor(
        &mut self,
        target_type: Type,
        arguments: &[Expression],
        span: Span,
    ) -> Option<Type> {
        let argument_types: Option<Vec<_>> = arguments
            .iter()
            .map(|argument| self.analyze_expression(argument))
            .collect();
        let argument_types = argument_types?;
        if let Type::Matrix(rows, columns) = target_type {
            let expected = rows as usize * columns as usize;
            if argument_types.len() != expected
                || argument_types.iter().any(|type_| *type_ != Type::Float(1))
            {
                self.error(
                    "DSL1314",
                    format!("{} constructor requires {expected} float scalar arguments.", target_type.name()),
                    "Provide matrix elements in row-major order as float literals or scalar expressions.",
                    span,
                );
                return None;
            }
            return Some(target_type);
        }
        let Some(target_dimension) = target_type.numeric_dimension() else {
            return None;
        };
        let mut supplied_dimension = 0;
        for argument_type in argument_types {
            let Some(dimension) = argument_type.numeric_dimension() else {
                self.error(
                    "DSL1304",
                    format!(
                        "{} constructors accept only numeric arguments.",
                        target_type.name()
                    ),
                    "Pass int or float scalar/vector expressions.",
                    span,
                );
                return None;
            };
            if target_type.is_float() || argument_type == Type::Int(dimension) {
                supplied_dimension += dimension;
            } else {
                self.error(
                    "DSL1304",
                    format!(
                        "{} constructors cannot convert {}.",
                        target_type.name(),
                        argument_type.name()
                    ),
                    "Use matching numeric component types.",
                    span,
                );
                return None;
            }
        }
        if supplied_dimension == 0 || supplied_dimension > target_dimension {
            self.error(
                "DSL1304",
                format!(
                    "{} constructor receives {supplied_dimension} components.",
                    target_type.name()
                ),
                format!("Provide between 1 and {target_dimension} numeric components."),
                span,
            );
            return None;
        }
        Some(target_type)
    }

    fn analyze_swizzle(&mut self, base_type: Type, member: &str, span: Span) -> Option<Type> {
        let Some(base_dimension) = base_type.numeric_dimension() else {
            self.error(
                "DSL1309",
                format!("Cannot swizzle {}.", base_type.name()),
                "Use .xyzw or .rgba on an int or float vector.",
                span,
            );
            return None;
        };
        if base_dimension == 1 || member.is_empty() || member.len() > 4 {
            self.error(
                "DSL1309",
                "Swizzle length must be between 1 and 4 on a vector.",
                "Use a valid vector swizzle such as .x, .xyz or .rgba.",
                span,
            );
            return None;
        }
        let uses_xyzw = member
            .chars()
            .all(|component| matches!(component, 'x' | 'y' | 'z' | 'w'));
        let uses_rgba = member
            .chars()
            .all(|component| matches!(component, 'r' | 'g' | 'b' | 'a'));
        if !uses_xyzw && !uses_rgba {
            self.error(
                "DSL1309",
                format!("Invalid or mixed swizzle '.{member}'."),
                "Use either .xyzw or .rgba components without mixing styles.",
                span,
            );
            return None;
        }
        let highest_component = member
            .chars()
            .map(|component| match component {
                'x' | 'r' => 1,
                'y' | 'g' => 2,
                'z' | 'b' => 3,
                'w' | 'a' => 4,
                _ => unreachable!(),
            })
            .max()
            .expect("validated swizzle must contain a component");
        if highest_component > base_dimension {
            self.error(
                "DSL1309",
                format!(
                    "Swizzle '.{member}' exceeds {} dimensions.",
                    base_type.name()
                ),
                "Select only components present on the source vector.",
                span,
            );
            return None;
        }
        Some(match base_type {
            Type::Int(_) => Type::Int(member.len() as u8),
            Type::Float(_) => Type::Float(member.len() as u8),
            _ => unreachable!(),
        })
    }

    fn analyze_binary(
        &mut self,
        operator: BinaryOperator,
        left: Type,
        right: Type,
        span: Span,
    ) -> Option<Type> {
        match operator {
            BinaryOperator::And | BinaryOperator::Or => {
                if left == Type::Bool && right == Type::Bool {
                    Some(Type::Bool)
                } else {
                    self.binary_error(
                        operator,
                        left,
                        right,
                        "Use bool operands with && and ||.",
                        span,
                    )
                }
            }
            BinaryOperator::Equal
            | BinaryOperator::NotEqual
            | BinaryOperator::Less
            | BinaryOperator::LessEqual
            | BinaryOperator::Greater
            | BinaryOperator::GreaterEqual => {
                if left == right || compatible_numeric_type(left, right).is_some() {
                    Some(Type::Bool)
                } else {
                    self.binary_error(
                        operator,
                        left,
                        right,
                        "Compare compatible operand types.",
                        span,
                    )
                }
            }
            BinaryOperator::Multiply => {
                if let (Type::Matrix(rows, columns), Type::Float(dimension)) = (left, right) {
                    if columns == dimension {
                        Some(Type::Float(rows))
                    } else {
                        self.binary_error(
                            operator,
                            left,
                            right,
                            "Matrix columns must match the vector dimension.",
                            span,
                        )
                    }
                } else if left == right && left.is_numeric() {
                    Some(left)
                } else if let Some(type_) = compatible_numeric_type(left, right) {
                    Some(type_)
                } else if matches!((left, right), (Type::Float(dimension), Type::Float(1)) if dimension > 1)
                {
                    Some(left)
                } else if matches!((left, right), (Type::Float(1), Type::Float(dimension)) if dimension > 1)
                {
                    Some(right)
                } else {
                    self.binary_error(
                        operator,
                        left,
                        right,
                        "Multiply matching numeric types or a float vector by a float scalar.",
                        span,
                    )
                }
            }
            _ => {
                if left == right && left.is_numeric() {
                    Some(left)
                } else if let Some(type_) = compatible_numeric_type(left, right) {
                    Some(type_)
                } else {
                    self.binary_error(
                        operator,
                        left,
                        right,
                        "Use matching numeric dimensions and compatible base types.",
                        span,
                    )
                }
            }
        }
    }

    fn binary_error(
        &mut self,
        operator: BinaryOperator,
        left: Type,
        right: Type,
        suggestion: &str,
        span: Span,
    ) -> Option<Type> {
        self.error(
            "DSL1307",
            format!(
                "Operator {} cannot combine {} and {}.",
                operator_name(operator),
                left.name(),
                right.name()
            ),
            suggestion,
            span,
        );
        None
    }

    fn error(
        &mut self,
        code: &'static str,
        message: impl Into<String>,
        suggestion: impl Into<String>,
        span: Span,
    ) {
        self.diagnostics
            .push(Diagnostic::error(code, message, suggestion, span));
    }
}

enum BuiltinSignature {
    Input(Type),
    SampleGray,
    SampleColor,
    DecodeSnorm,
    Dot,
    UnaryMath,
    ScalarUnary,
    Atan2,
    Cartesian,
    Set,
    IsDefined,
    Sequence,
    While,
    MinMax,
    Clamp,
    Lerp,
    Pow,
    SameUnary,
    SameBinary,
    SameTernary,
    VectorLength,
    VectorDistance,
    Normalize,
    Cross,
    Reflect,
    Convert { source: Type, target: Type },
}

impl BuiltinSignature {
    fn accepts(&self, arguments: &[Type]) -> bool {
        match self {
            Self::Input(_) => arguments == [Type::String],
            Self::SampleGray | Self::SampleColor => {
                arguments == [Type::Float(2), Type::Int(1), Type::Int(1)]
            }
            Self::DecodeSnorm => matches!(arguments, [Type::Float(1..=4)]),
            Self::Dot => {
                matches!(
                    arguments,
                    [Type::Float(2..=4), Type::Float(2..=4)] | [Type::Int(2..=4), Type::Int(2..=4)]
                ) && arguments[0] == arguments[1]
            }
            Self::UnaryMath => matches!(arguments, [Type::Float(1..=4)]),
            Self::ScalarUnary => arguments == [Type::Float(1)],
            Self::Atan2 => arguments == [Type::Float(2)],
            Self::Cartesian => arguments == [Type::Float(1), Type::Float(1)],
            Self::Set => {
                arguments.len() == 2
                    && is_designer_runtime_type(arguments[0])
                    && arguments[1] == Type::String
            }
            Self::IsDefined => arguments == [Type::String],
            Self::Sequence => {
                arguments.len() == 2 && arguments.iter().copied().all(is_designer_runtime_type)
            }
            Self::While => {
                arguments.len() == 4
                    && is_designer_runtime_type(arguments[0])
                    && arguments[0] == arguments[2]
                    && arguments[1] == Type::Bool
                    && arguments[3] == Type::Int(1)
            }
            Self::MinMax => {
                matches!(arguments, [Type::Float(1..=4), Type::Float(1..=4)])
                    && arguments[0] == arguments[1]
            }
            Self::Clamp => {
                matches!(
                    arguments,
                    [Type::Float(1..=4), Type::Float(1..=4), Type::Float(1..=4)]
                ) && arguments[0] == arguments[1]
                    && arguments[1] == arguments[2]
            }
            Self::Lerp => {
                matches!(
                    arguments,
                    [Type::Float(1..=4), Type::Float(1..=4), Type::Float(1)]
                ) && arguments[0] == arguments[1]
            }
            Self::Pow => {
                matches!(arguments, [Type::Float(1..=4), Type::Float(1..=4)])
                    && arguments[0] == arguments[1]
            }
            Self::SameUnary => matches!(arguments, [Type::Float(1..=4)]),
            Self::SameBinary => {
                matches!(arguments, [Type::Float(1..=4), Type::Float(1..=4)])
                    && arguments[0] == arguments[1]
            }
            Self::SameTernary => {
                matches!(
                    arguments,
                    [Type::Float(1..=4), Type::Float(1..=4), Type::Float(1..=4)]
                ) && arguments[0] == arguments[1]
                    && arguments[1] == arguments[2]
            }
            Self::VectorLength => matches!(arguments, [Type::Float(2..=4)]),
            Self::VectorDistance => {
                matches!(arguments, [Type::Float(2..=4), Type::Float(2..=4)])
                    && arguments[0] == arguments[1]
            }
            Self::Normalize => matches!(arguments, [Type::Float(2..=4)]),
            Self::Cross => arguments == [Type::Float(3), Type::Float(3)],
            Self::Reflect => {
                matches!(arguments, [Type::Float(2..=4), Type::Float(2..=4)])
                    && arguments[0] == arguments[1]
            }
            Self::Convert { source, .. } => arguments == [*source],
        }
    }

    fn return_type(&self, arguments: &[Type]) -> Type {
        match self {
            Self::Input(type_) | Self::Convert { target: type_, .. } => *type_,
            Self::SampleGray => Type::Float(1),
            Self::SampleColor => Type::Float(4),
            Self::DecodeSnorm => arguments[0],
            Self::Dot => match arguments[0] {
                Type::Float(_) => Type::Float(1),
                Type::Int(_) => Type::Int(1),
                _ => unreachable!(),
            },
            Self::UnaryMath | Self::ScalarUnary | Self::MinMax | Self::Clamp | Self::Pow => {
                arguments[0]
            }
            Self::Atan2 => Type::Float(1),
            Self::Cartesian => Type::Float(2),
            Self::Set => arguments[0],
            Self::IsDefined => Type::Bool,
            Self::Sequence => arguments[1],
            Self::While => arguments[0],
            Self::Lerp => arguments[0],
            Self::SameUnary
            | Self::SameBinary
            | Self::SameTernary
            | Self::Normalize
            | Self::Cross
            | Self::Reflect => arguments[0],
            Self::VectorLength | Self::VectorDistance => Type::Float(1),
        }
    }

    fn suggestion(&self) -> &'static str {
        match self {
            Self::Input(_) => "Pass one string input identifier, for example an input path.",
            Self::SampleGray => "Use sample_gray(float2_uv, int_input_index, int_filtering).",
            Self::SampleColor => "Use sample_color(float2_uv, int_input_index, int_filtering).",
            Self::DecodeSnorm => "Pass a float scalar or float vector to decode_snorm.",
            Self::Dot => "Pass two vectors with the same numeric type and dimension to dot.",
            Self::UnaryMath => "Pass one float scalar or float vector.",
            Self::ScalarUnary => "Pass one float scalar.",
            Self::Atan2 => "Pass one float2 containing the two atan2 components.",
            Self::Cartesian => "Pass float scalar rho and theta values.",
            Self::Set => "Pass a supported value followed by a string literal variable name.",
            Self::IsDefined => "Pass a string literal variable name.",
            Self::Sequence => "Pass the expression to evaluate first and the value to return last.",
            Self::While => {
                "Pass matching init and loop-body values, a bool exit condition, and a literal integer iteration limit."
            }
            Self::MinMax => "Pass two float values with the same dimension.",
            Self::Clamp => "Pass three float values with the same dimension.",
            Self::Lerp => "Pass two same-type float values and a float scalar factor.",
            Self::Pow => "Pass two float values with the same dimension.",
            Self::SameUnary => "Pass one float scalar or float vector.",
            Self::SameBinary => "Pass two float values with the same dimension.",
            Self::SameTernary => "Pass three float values with the same dimension.",
            Self::VectorLength => "Pass one float2, float3, or float4 vector.",
            Self::VectorDistance => "Pass two float vectors with the same dimension.",
            Self::Normalize => "Pass one float2, float3, or float4 vector.",
            Self::Cross => "Pass two float3 vectors.",
            Self::Reflect => "Pass two float vectors with the same dimension.",
            Self::Convert { .. } => "Pass an int value with the matching vector dimension.",
        }
    }
}

fn builtin_signature(name: &str) -> Option<BuiltinSignature> {
    let input_type = match name {
        "get_bool" => Some(Type::Bool),
        "get_int" => Some(Type::Int(1)),
        "get_int2" => Some(Type::Int(2)),
        "get_int3" => Some(Type::Int(3)),
        "get_int4" => Some(Type::Int(4)),
        "get_float" => Some(Type::Float(1)),
        "get_float2" => Some(Type::Float(2)),
        "get_float3" => Some(Type::Float(3)),
        "get_float4" => Some(Type::Float(4)),
        "get_string" => Some(Type::String),
        _ => None,
    };
    if let Some(return_type) = input_type {
        return Some(BuiltinSignature::Input(return_type));
    }
    match name {
        "sample_gray" => Some(BuiltinSignature::SampleGray),
        "sample_color" => Some(BuiltinSignature::SampleColor),
        "decode_snorm" => Some(BuiltinSignature::DecodeSnorm),
        "dot" => Some(BuiltinSignature::Dot),
        "abs" => Some(BuiltinSignature::UnaryMath),
        "min" => Some(BuiltinSignature::MinMax),
        "max" => Some(BuiltinSignature::MinMax),
        "clamp" => Some(BuiltinSignature::Clamp),
        "saturate" => Some(BuiltinSignature::UnaryMath),
        "lerp" => Some(BuiltinSignature::Lerp),
        "pow" => Some(BuiltinSignature::Pow),
        "pow2" => Some(BuiltinSignature::UnaryMath),
        "sqrt" => Some(BuiltinSignature::UnaryMath),
        "rsqrt" => Some(BuiltinSignature::UnaryMath),
        "floor" => Some(BuiltinSignature::UnaryMath),
        "ceil" => Some(BuiltinSignature::UnaryMath),
        "frac" => Some(BuiltinSignature::UnaryMath),
        "sign" => Some(BuiltinSignature::SameUnary),
        "step" => Some(BuiltinSignature::SameBinary),
        "smoothstep" => Some(BuiltinSignature::SameTernary),
        "length" => Some(BuiltinSignature::VectorLength),
        "distance" => Some(BuiltinSignature::VectorDistance),
        "normalize" => Some(BuiltinSignature::Normalize),
        "cross" => Some(BuiltinSignature::Cross),
        "reflect" => Some(BuiltinSignature::Reflect),
        "radians" => Some(BuiltinSignature::SameUnary),
        "degrees" => Some(BuiltinSignature::SameUnary),
        "rcp" => Some(BuiltinSignature::SameUnary),
        "mad" => Some(BuiltinSignature::SameTernary),
        "sin" => Some(BuiltinSignature::UnaryMath),
        "cos" => Some(BuiltinSignature::UnaryMath),
        "tan" => Some(BuiltinSignature::UnaryMath),
        "exp" => Some(BuiltinSignature::UnaryMath),
        "log" => Some(BuiltinSignature::UnaryMath),
        "log2" => Some(BuiltinSignature::UnaryMath),
        "atan2" => Some(BuiltinSignature::Atan2),
        "cartesian" => Some(BuiltinSignature::Cartesian),
        "rand" => Some(BuiltinSignature::ScalarUnary),
        "set" => Some(BuiltinSignature::Set),
        "isdefined" => Some(BuiltinSignature::IsDefined),
        "sequence" => Some(BuiltinSignature::Sequence),
        "while" => Some(BuiltinSignature::While),
        "to_float" => conversion_signature(Type::Int(1), Type::Float(1)),
        "to_float2" => conversion_signature(Type::Int(2), Type::Float(2)),
        "to_float3" => conversion_signature(Type::Int(3), Type::Float(3)),
        "to_float4" => conversion_signature(Type::Int(4), Type::Float(4)),
        _ => None,
    }
}

fn conversion_signature(source: Type, target: Type) -> Option<BuiltinSignature> {
    Some(BuiltinSignature::Convert { source, target })
}

fn parse_type(name: &str) -> Option<Type> {
    match name {
        "bool" => Some(Type::Bool),
        "int" => Some(Type::Int(1)),
        "int2" => Some(Type::Int(2)),
        "int3" => Some(Type::Int(3)),
        "int4" => Some(Type::Int(4)),
        "float" => Some(Type::Float(1)),
        "float2" => Some(Type::Float(2)),
        "float3" => Some(Type::Float(3)),
        "float4" => Some(Type::Float(4)),
        "float2x2" => Some(Type::Matrix(2, 2)),
        "float3x3" => Some(Type::Matrix(3, 3)),
        "float4x4" => Some(Type::Matrix(4, 4)),
        "string" => Some(Type::String),
        _ => None,
    }
}

fn constructor_type(name: &str) -> Option<Type> {
    match name {
        "int2" => Some(Type::Int(2)),
        "int3" => Some(Type::Int(3)),
        "int4" => Some(Type::Int(4)),
        "float2" => Some(Type::Float(2)),
        "float3" => Some(Type::Float(3)),
        "float4" => Some(Type::Float(4)),
        "float2x2" => Some(Type::Matrix(2, 2)),
        "float3x3" => Some(Type::Matrix(3, 3)),
        "float4x4" => Some(Type::Matrix(4, 4)),
        _ => None,
    }
}

fn is_assignable(target: Type, source: Type) -> bool {
    target == source || compatible_numeric_type(target, source) == Some(target)
}

fn compatible_numeric_type(left: Type, right: Type) -> Option<Type> {
    let left_dimension = left.numeric_dimension()?;
    let right_dimension = right.numeric_dimension()?;
    if left_dimension != right_dimension {
        return None;
    }
    match (left, right) {
        (Type::Float(dimension), Type::Int(_)) | (Type::Int(_), Type::Float(dimension)) => {
            Some(Type::Float(dimension))
        }
        _ => None,
    }
}

fn is_design_time_integer(expression: &Expression) -> bool {
    matches!(&expression.kind, ExpressionKind::Integer(_))
        || matches!(
            &expression.kind,
            ExpressionKind::Unary {
                operator: UnaryOperator::Negate,
                expression
            } if matches!(expression.kind, ExpressionKind::Integer(_))
        )
}

fn is_string_literal(expression: &Expression) -> bool {
    matches!(&expression.kind, ExpressionKind::String(value) if !value.is_empty())
}

fn is_designer_runtime_type(type_: Type) -> bool {
    matches!(
        type_,
        Type::Bool | Type::Int(_) | Type::Float(_) | Type::String
    )
}

fn operator_name(operator: BinaryOperator) -> &'static str {
    match operator {
        BinaryOperator::Add => "+",
        BinaryOperator::Subtract => "-",
        BinaryOperator::Multiply => "*",
        BinaryOperator::Divide => "/",
        BinaryOperator::Modulo => "%",
        BinaryOperator::Less => "<",
        BinaryOperator::LessEqual => "<=",
        BinaryOperator::Greater => ">",
        BinaryOperator::GreaterEqual => ">=",
        BinaryOperator::Equal => "==",
        BinaryOperator::NotEqual => "!=",
        BinaryOperator::And => "&&",
        BinaryOperator::Or => "||",
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::parser::parse;

    #[test]
    fn accepts_inputs_sampling_swizzles_and_float4_output() {
        let result = analyze(
            &parse(
                "float2 uv = get_float2(\"$pos\");\nfloat4 color = sample_color(uv, 0, 0);\nfloat3 rgb = color.xyz;\nreturn float4(rgb, color.x);",
            )
            .unwrap(),
        );
        assert!(!result.has_errors());
        assert_eq!(result.output_type, Some(Type::Float(4)));
    }

    #[test]
    fn accepts_scalar_vector_multiplication_and_int_conversion() {
        let result = analyze(
            &parse(
                "int3 source = int3(1, 2, 3);\nfloat3 value = float3(1.0, 1.0, 1.0) * source;\nfloat scale = 0.5;\nreturn float4(scale * value, 1.0);",
            )
            .unwrap(),
        );
        assert!(!result.has_errors());
    }

    #[test]
    fn rejects_invalid_output_and_mixed_swizzle() {
        let result = analyze(
            &parse("float4 color = float4(1.0); float3 rgb = color.xr; return rgb;").unwrap(),
        );
        assert!(result
            .diagnostics
            .iter()
            .any(|diagnostic| diagnostic.code == "DSL1309"));
    }

    #[test]
    fn accepts_supported_non_float4_return_types() {
        let result = analyze(&parse("float3 value = float3(1.0); return value;").unwrap());
        assert!(!result
            .diagnostics
            .iter()
            .any(|diagnostic| diagnostic.code == "DSL1311"));
        assert!(!result.has_errors());
        assert_eq!(result.output_type, Some(Type::Float(3)));
    }

    #[test]
    fn reports_undefined_variables_and_unused_declarations() {
        let result = analyze(&parse("float unused = 1.0; return missing;").unwrap());
        assert!(result
            .diagnostics
            .iter()
            .any(|diagnostic| diagnostic.code == "DSL1302"));
        assert!(result
            .diagnostics
            .iter()
            .any(|diagnostic| diagnostic.code == "DSL2001"));
    }

    #[test]
    fn accepts_supported_scalar_and_vector_numeric_operations() {
        let result = analyze(
            &parse(
                "float scalar = 1.0 + 2.0;\nint3 integers = int3(1, 2, 3);\nint3 integer_product = integers * integers;\nfloat3 vector = float3(1.0, 1.0, 1.0);\nfloat3 same_type = vector + vector;\nfloat3 vector_scalar = vector * scalar;\nfloat3 scalar_vector = scalar * vector;\nfloat3 converted = vector * integers;\nreturn float4(converted, 1.0);",
            )
            .unwrap(),
        );
        assert!(!result.has_errors());
        assert_eq!(result.output_type, Some(Type::Float(4)));
    }

    #[test]
    fn accepts_common_hlsl_math_functions() {
        let result = analyze(
            &parse(
                "float3 value = float3(-0.25, 0.25, 0.75); float3 magnitude = abs(value); float3 low = min(magnitude, float3(0.5)); float3 high = max(low, float3(0.1)); float3 bounded = clamp(high, float3(0.0), float3(1.0)); float3 shaped = pow(sqrt(bounded), float3(1.2)); float3 blended = lerp(bounded, shaped, 0.5); float3 rounded = floor(blended) + ceil(blended) + frac(blended) + rsqrt(float3(1.0)); return float4(saturate(rounded), 1.0);",
            )
            .unwrap(),
        );
        assert!(!result.has_errors(), "{:?}", result.diagnostics);
        assert_eq!(result.output_type, Some(Type::Float(4)));
    }

    #[test]
    fn accepts_probed_designer_math_functions() {
        let result = analyze(
            &parse(
                "float2 polar = cartesian(1.0, 0.5); float2 waves = sin(polar) + cos(polar) + tan(polar); float2 curves = exp(waves) + log(float2(1.0)) + log2(float2(2.0)) + pow2(waves); float angle = atan2(curves); return angle + rand(1.0);",
            )
            .unwrap(),
        );
        assert!(!result.has_errors(), "{:?}", result.diagnostics);
        assert_eq!(result.output_type, Some(Type::Float(1)));
    }

    #[test]
    fn rejects_invalid_probed_designer_math_arguments() {
        for source in [
            "return atan2(float3(1.0));",
            "return cartesian(float2(1.0), 1.0);",
            "return rand(float2(1.0));",
        ] {
            let result = analyze(&parse(source).unwrap());
            assert!(
                result
                    .diagnostics
                    .iter()
                    .any(|diagnostic| diagnostic.code == "DSL1304"),
                "source={source:?}, diagnostics={:?}",
                result.diagnostics
            );
        }
    }

    #[test]
    fn accepts_state_and_control_flow_builtins() {
        let result = analyze(
            &parse(
                "float init = set(0.0, \"counter\"); bool defined = isdefined(\"counter\"); float body = set(get_float(\"counter\") + 1.0, \"counter\"); float looped = while(init, get_float(\"counter\") >= 4.0, body, 32); return sequence(defined, looped);",
            )
            .unwrap(),
        );
        assert!(!result.has_errors(), "{:?}", result.diagnostics);
        assert_eq!(result.output_type, Some(Type::Float(1)));

        let unlimited = analyze(
            &parse(
                "float init = set(0.0, \"counter\"); float body = set(get_float(\"counter\") + 1.0, \"counter\"); return while(init, get_float(\"counter\") >= 4.0, body, -1);",
            )
            .unwrap(),
        );
        assert!(!unlimited.has_errors(), "{:?}", unlimited.diagnostics);
    }

    #[test]
    fn rejects_dynamic_state_configuration_and_mismatched_while_values() {
        for source in [
            "string name = \"counter\"; return set(0.0, name);",
            "string name = \"counter\"; return isdefined(name);",
            "int limit = 32; return while(0.0, true, 1.0, limit);",
            "return while(0.0, true, float2(1.0), 32);",
        ] {
            let result = analyze(&parse(source).unwrap());
            assert!(result.has_errors(), "source={source:?}");
        }
    }

    #[test]
    fn rejects_mismatched_math_function_arguments() {
        let result = analyze(
            &parse("float2 left = float2(1.0); float3 right = float3(1.0); float3 value = min(left, right); return value;").unwrap(),
        );
        assert!(result
            .diagnostics
            .iter()
            .any(|diagnostic| diagnostic.code == "DSL1304"));
    }

    #[test]
    fn accepts_expanded_hlsl_helper_functions() {
        let result = analyze(
            &parse(
                "float3 a = float3(1.0, 0.0, 0.0); float3 b = float3(0.0, 1.0, 0.0); float angle = radians(180.0); float3 signed = sign(a - b); float3 stepped = step(float3(0.5), signed); float3 smooth = smoothstep(float3(0.0), float3(1.0), stepped); float magnitude = length(smooth); float separation = distance(a, b); float3 normal = normalize(float3(3.0, 4.0, 0.0)); float3 perpendicular = cross(a, b); float3 reflected = reflect(a, b); float reciprocal = rcp(4.0); float combined = mad(angle, reciprocal, magnitude + separation); return float4(normal + perpendicular + reflected * combined, 1.0);",
            )
            .unwrap(),
        );
        assert!(!result.has_errors(), "{:?}", result.diagnostics);
        assert_eq!(result.output_type, Some(Type::Float(4)));
    }

    #[test]
    fn rejects_mismatched_vector_dimensions_and_dot_arguments() {
        let dimensions = analyze(
            &parse(
                "float2 left = float2(1.0); float3 right = float3(1.0); float3 result = left + right; return float4(1.0);",
            )
            .unwrap(),
        );
        assert!(dimensions
            .diagnostics
            .iter()
            .any(|diagnostic| diagnostic.code == "DSL1307"));

        let dot = analyze(
            &parse(
                "float2 left = float2(1.0); float3 right = float3(1.0); float value = dot(left, right); return value;",
            )
            .unwrap(),
        );
        assert!(dot
            .diagnostics
            .iter()
            .any(|diagnostic| diagnostic.code == "DSL1304"));
    }

    #[test]
    fn accepts_matrix_vector_macro_multiplication() {
        let result = analyze(
            &parse(
                "float3x3 basis = float3x3(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0); float3 value = basis * float3(1.0, 2.0, 3.0); return float4(value, 1.0);",
            )
            .unwrap(),
        );
        assert!(!result.has_errors(), "{:?}", result.diagnostics);
        assert_eq!(result.output_type, Some(Type::Float(4)));
    }

    #[test]
    fn rejects_matrix_constructor_with_wrong_element_count() {
        let result =
            analyze(&parse("float2x2 basis = float2x2(1.0, 0.0); return float4(1.0);").unwrap());
        assert!(result
            .diagnostics
            .iter()
            .any(|diagnostic| diagnostic.code == "DSL1314"));
    }

    #[test]
    fn rejects_dynamic_sampling_configuration() {
        let result = analyze(
            &parse(
                "float2 uv = get_float2(\"$pos\"); int index = get_int(\"index\"); return sample_gray(uv, index, 0);",
            )
            .unwrap(),
        );
        assert!(result
            .diagnostics
            .iter()
            .any(|diagnostic| diagnostic.code == "DSL1315"));
    }
}
