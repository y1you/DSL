use crate::ast::{BinaryOperator, Expression, ExpressionKind, Program, Statement, UnaryOperator};
use crate::diagnostic::{Diagnostic, Span};
use crate::lexer::{lex, Token, TokenKind};

const TYPE_NAMES: [&str; 13] = [
    "bool", "int", "int2", "int3", "int4", "float", "float2", "float3", "float4", "float2x2",
    "float3x3", "float4x4", "string",
];

pub fn parse(source: &str) -> Result<Program, Diagnostic> {
    let tokens = lex(source)?;
    Parser::new(tokens).parse_program()
}

struct Parser {
    tokens: Vec<Token>,
    index: usize,
}

impl Parser {
    fn new(tokens: Vec<Token>) -> Self {
        Self { tokens, index: 0 }
    }

    fn parse_program(mut self) -> Result<Program, Diagnostic> {
        let mut statements = Vec::new();
        while !self.check(|kind| matches!(kind, TokenKind::End)) {
            statements.push(self.parse_statement()?);
        }
        Ok(Program { statements })
    }

    fn parse_statement(&mut self) -> Result<Statement, Diagnostic> {
        if matches!(&self.peek().kind, TokenKind::Name(name) if name == "if") {
            return Err(self.error_here(
                "DSL1214",
                "Statement-level if blocks are not supported yet.",
                "Use a conditional expression: condition ? when_true : when_false.",
            ));
        }
        if self.check(|kind| matches!(kind, TokenKind::Return)) {
            let start = self.advance().span;
            let expression = self.parse_expression()?;
            let end = self.expect_simple(
                |kind| matches!(kind, TokenKind::Semicolon),
                "DSL1202",
                "Expected ';' after return expression.",
                "End return statements with a semicolon.",
            )?;
            return Ok(Statement::Return {
                expression,
                span: start.join(end.span),
            });
        }

        let type_name = match &self.peek().kind {
            TokenKind::Name(name) if is_type_name(name) => name.clone(),
            _ => {
                return Err(self.error_here(
                    "DSL1201",
                    "Expected a typed variable declaration or return statement.",
                    "Start declarations with a supported DSL type.",
                ));
            }
        };
        let start = self.advance().span;
        let (name, _) = self.expect_name(
            "DSL1203",
            "Expected a variable name after the type.",
            "Use an identifier such as result.",
        )?;
        self.expect_simple(
            |kind| matches!(kind, TokenKind::Assign),
            "DSL1204",
            "Expected '=' after the variable name.",
            "Initialize declared variables with an expression.",
        )?;
        let initializer = self.parse_expression()?;
        let end = self.expect_simple(
            |kind| matches!(kind, TokenKind::Semicolon),
            "DSL1205",
            "Expected ';' after variable declaration.",
            "End declarations with a semicolon.",
        )?;
        Ok(Statement::VariableDeclaration {
            type_name,
            name,
            initializer,
            span: start.join(end.span),
        })
    }

    fn parse_expression(&mut self) -> Result<Expression, Diagnostic> {
        self.parse_conditional()
    }

    fn parse_conditional(&mut self) -> Result<Expression, Diagnostic> {
        let condition = self.parse_or()?;
        if !self.check(|kind| matches!(kind, TokenKind::Question)) {
            return Ok(condition);
        }
        self.advance();
        let when_true = self.parse_expression()?;
        self.expect_simple(
            |kind| matches!(kind, TokenKind::Colon),
            "DSL1206",
            "Expected ':' in conditional expression.",
            "Provide both the true and false expressions.",
        )?;
        let when_false = self.parse_conditional()?;
        let span = condition.span.join(when_false.span);
        Ok(Expression {
            kind: ExpressionKind::Conditional {
                condition: Box::new(condition),
                when_true: Box::new(when_true),
                when_false: Box::new(when_false),
            },
            span,
        })
    }

    fn parse_or(&mut self) -> Result<Expression, Diagnostic> {
        self.parse_binary(Self::parse_and, |kind| match kind {
            TokenKind::OrOr => Some(BinaryOperator::Or),
            _ => None,
        })
    }

    fn parse_and(&mut self) -> Result<Expression, Diagnostic> {
        self.parse_binary(Self::parse_equality, |kind| match kind {
            TokenKind::AndAnd => Some(BinaryOperator::And),
            _ => None,
        })
    }

    fn parse_equality(&mut self) -> Result<Expression, Diagnostic> {
        self.parse_binary(Self::parse_comparison, |kind| match kind {
            TokenKind::EqualEqual => Some(BinaryOperator::Equal),
            TokenKind::BangEqual => Some(BinaryOperator::NotEqual),
            _ => None,
        })
    }

    fn parse_comparison(&mut self) -> Result<Expression, Diagnostic> {
        self.parse_binary(Self::parse_term, |kind| match kind {
            TokenKind::Less => Some(BinaryOperator::Less),
            TokenKind::LessEqual => Some(BinaryOperator::LessEqual),
            TokenKind::Greater => Some(BinaryOperator::Greater),
            TokenKind::GreaterEqual => Some(BinaryOperator::GreaterEqual),
            _ => None,
        })
    }

    fn parse_term(&mut self) -> Result<Expression, Diagnostic> {
        self.parse_binary(Self::parse_factor, |kind| match kind {
            TokenKind::Plus => Some(BinaryOperator::Add),
            TokenKind::Minus => Some(BinaryOperator::Subtract),
            _ => None,
        })
    }

    fn parse_factor(&mut self) -> Result<Expression, Diagnostic> {
        self.parse_binary(Self::parse_unary, |kind| match kind {
            TokenKind::Star => Some(BinaryOperator::Multiply),
            TokenKind::Slash => Some(BinaryOperator::Divide),
            TokenKind::Percent => Some(BinaryOperator::Modulo),
            _ => None,
        })
    }

    fn parse_binary(
        &mut self,
        next: fn(&mut Self) -> Result<Expression, Diagnostic>,
        operator: fn(&TokenKind) -> Option<BinaryOperator>,
    ) -> Result<Expression, Diagnostic> {
        let mut expression = next(self)?;
        while let Some(binary_operator) = operator(&self.peek().kind) {
            self.advance();
            let right = next(self)?;
            let span = expression.span.join(right.span);
            expression = Expression {
                kind: ExpressionKind::Binary {
                    operator: binary_operator,
                    left: Box::new(expression),
                    right: Box::new(right),
                },
                span,
            };
        }
        Ok(expression)
    }

    fn parse_unary(&mut self) -> Result<Expression, Diagnostic> {
        let operator = match self.peek().kind {
            TokenKind::Minus => Some(UnaryOperator::Negate),
            TokenKind::Bang => Some(UnaryOperator::Not),
            _ => None,
        };
        if let Some(operator) = operator {
            let start = self.advance().span;
            let expression = self.parse_unary()?;
            let span = start.join(expression.span);
            return Ok(Expression {
                kind: ExpressionKind::Unary {
                    operator,
                    expression: Box::new(expression),
                },
                span,
            });
        }
        self.parse_postfix()
    }

    fn parse_postfix(&mut self) -> Result<Expression, Diagnostic> {
        let mut expression = self.parse_primary()?;
        while self.check(|kind| matches!(kind, TokenKind::Dot)) {
            self.advance();
            let (member, member_token) = self.expect_name(
                "DSL1207",
                "Expected a component name after '.'.",
                "Use a swizzle such as .x, .xy or .rgba.",
            )?;
            let span = expression.span.join(member_token.span);
            expression = Expression {
                kind: ExpressionKind::Member {
                    expression: Box::new(expression),
                    member,
                },
                span,
            };
        }
        Ok(expression)
    }

    fn parse_primary(&mut self) -> Result<Expression, Diagnostic> {
        let token = self.advance();
        let span = token.span;
        match token.kind {
            TokenKind::Bool(value) => Ok(Expression {
                kind: ExpressionKind::Bool(value),
                span,
            }),
            TokenKind::Integer(value) => Ok(Expression {
                kind: ExpressionKind::Integer(value),
                span,
            }),
            TokenKind::Float(value) => Ok(Expression {
                kind: ExpressionKind::Float(value),
                span,
            }),
            TokenKind::String(value) => Ok(Expression {
                kind: ExpressionKind::String(value),
                span,
            }),
            TokenKind::Name(name) => self.parse_name_expression(name, span),
            TokenKind::LeftParen => {
                let expression = self.parse_expression()?;
                self.expect_simple(
                    |kind| matches!(kind, TokenKind::RightParen),
                    "DSL1208",
                    "Expected ')' after expression.",
                    "Close the parenthesized expression.",
                )?;
                Ok(expression)
            }
            _ => Err(Diagnostic::error(
                "DSL1209",
                "Expected an expression.",
                "Use a literal, variable, function call or parenthesized expression.",
                span,
            )),
        }
    }

    fn parse_name_expression(
        &mut self,
        name: String,
        start: Span,
    ) -> Result<Expression, Diagnostic> {
        if !self.check(|kind| matches!(kind, TokenKind::LeftParen)) {
            return Ok(Expression {
                kind: ExpressionKind::Identifier(name),
                span: start,
            });
        }
        self.advance();
        let mut arguments = Vec::new();
        if !self.check(|kind| matches!(kind, TokenKind::RightParen)) {
            loop {
                arguments.push(self.parse_expression()?);
                if !self.check(|kind| matches!(kind, TokenKind::Comma)) {
                    break;
                }
                self.advance();
            }
        }
        let end = self.expect_simple(
            |kind| matches!(kind, TokenKind::RightParen),
            "DSL1210",
            "Expected ')' after function arguments.",
            "Separate arguments with commas and close the call.",
        )?;
        Ok(Expression {
            kind: ExpressionKind::Call {
                callee: name,
                arguments,
            },
            span: start.join(end.span),
        })
    }

    fn expect_name(
        &mut self,
        code: &'static str,
        message: &'static str,
        suggestion: &'static str,
    ) -> Result<(String, Token), Diagnostic> {
        let token = self.advance();
        if let TokenKind::Name(name) = token.kind.clone() {
            Ok((name, token))
        } else {
            Err(Diagnostic::error(code, message, suggestion, token.span))
        }
    }

    fn expect_simple(
        &mut self,
        predicate: impl Fn(&TokenKind) -> bool,
        code: &'static str,
        message: &'static str,
        suggestion: &'static str,
    ) -> Result<Token, Diagnostic> {
        if predicate(&self.peek().kind) {
            Ok(self.advance())
        } else {
            Err(self.error_here(code, message, suggestion))
        }
    }

    fn check(&self, predicate: impl Fn(&TokenKind) -> bool) -> bool {
        predicate(&self.peek().kind)
    }

    fn peek(&self) -> &Token {
        &self.tokens[self.index]
    }

    fn advance(&mut self) -> Token {
        let token = self.tokens[self.index].clone();
        if !matches!(token.kind, TokenKind::End) {
            self.index += 1;
        }
        token
    }

    fn error_here(
        &self,
        code: &'static str,
        message: &'static str,
        suggestion: &'static str,
    ) -> Diagnostic {
        Diagnostic::error(code, message, suggestion, self.peek().span)
    }
}

fn is_type_name(name: &str) -> bool {
    TYPE_NAMES.contains(&name)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::diagnostic::Position;

    #[test]
    fn parses_declarations_calls_swizzles_and_return() {
        let program = parse(
            "float4 color = sample_color(get_float2(\"$pos\"), 0, 0);\nfloat3 rgb = color.xyz;\nreturn float4(rgb, color.x);",
        )
        .unwrap();
        assert_eq!(program.statements.len(), 3);
        let Statement::VariableDeclaration { initializer, .. } = &program.statements[1] else {
            panic!("expected a declaration");
        };
        assert!(
            matches!(initializer.kind, ExpressionKind::Member { ref member, .. } if member == "xyz")
        );
        let Statement::Return { expression, .. } = &program.statements[2] else {
            panic!("expected return");
        };
        assert!(
            matches!(expression.kind, ExpressionKind::Call { ref callee, .. } if callee == "float4")
        );
    }

    #[test]
    fn honors_binary_precedence_and_conditional_associativity() {
        let program =
            parse("float value = 1.0 + 2.0 * 3.0; return value > 0.0 ? value : 0.0;").unwrap();
        let Statement::VariableDeclaration { initializer, .. } = &program.statements[0] else {
            panic!("expected a declaration");
        };
        assert!(
            matches!(initializer.kind, ExpressionKind::Binary { operator: BinaryOperator::Add, ref right, .. } if matches!(right.kind, ExpressionKind::Binary { operator: BinaryOperator::Multiply, .. }))
        );
        let Statement::Return { expression, .. } = &program.statements[1] else {
            panic!("expected return");
        };
        assert!(matches!(
            expression.kind,
            ExpressionKind::Conditional { .. }
        ));
    }

    #[test]
    fn reports_statement_errors_at_the_correct_location() {
        let diagnostic = parse("float value = 1.0\nreturn value;").unwrap_err();
        assert_eq!(diagnostic.code, "DSL1205");
        assert_eq!(diagnostic.span.start, Position { line: 2, column: 1 });
    }

    #[test]
    fn preserves_deterministic_ast_snapshot_for_matrix_macro_source() {
        let program =
            parse("float2x2 m = float2x2(1.0, 0.0, 0.0, 1.0); return float4(1.0);").unwrap();
        let snapshot = format!("{:?}", program);
        assert!(snapshot.contains("type_name: \"float2x2\""));
        assert!(snapshot.contains("callee: \"float2x2\""));
        assert!(snapshot.contains("callee: \"float4\""));
    }
}
