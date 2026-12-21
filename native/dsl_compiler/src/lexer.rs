use crate::diagnostic::{Diagnostic, Position, Span};

#[derive(Clone, Debug, PartialEq)]
pub struct Token {
    pub kind: TokenKind,
    pub span: Span,
}

#[derive(Clone, Debug, PartialEq)]
pub enum TokenKind {
    Name(String),
    Integer(String),
    Float(String),
    String(String),
    Bool(bool),
    Return,
    LeftParen,
    RightParen,
    LeftBrace,
    RightBrace,
    Comma,
    Semicolon,
    Dot,
    Question,
    Colon,
    Assign,
    Plus,
    Minus,
    Star,
    Slash,
    Percent,
    Bang,
    EqualEqual,
    BangEqual,
    Less,
    LessEqual,
    Greater,
    GreaterEqual,
    AndAnd,
    OrOr,
    End,
}

pub fn lex(source: &str) -> Result<Vec<Token>, Diagnostic> {
    Lexer::new(source).lex()
}

struct Lexer {
    characters: Vec<char>,
    index: usize,
    position: Position,
}

impl Lexer {
    fn new(source: &str) -> Self {
        Self {
            characters: source.chars().collect(),
            index: 0,
            position: Position { line: 1, column: 1 },
        }
    }

    fn lex(mut self) -> Result<Vec<Token>, Diagnostic> {
        let mut tokens = Vec::new();
        while let Some(character) = self.peek() {
            if character.is_whitespace() {
                self.advance();
                continue;
            }

            let start = self.position;
            let kind = match character {
                'a'..='z' | 'A'..='Z' | '_' => self.read_name(),
                '0'..='9' => self.read_number()?,
                '.' if self.peek_next().is_some_and(|next| next.is_ascii_digit()) => {
                    self.read_number()?
                }
                '"' => self.read_string()?,
                '(' => self.single(TokenKind::LeftParen),
                ')' => self.single(TokenKind::RightParen),
                '{' => self.single(TokenKind::LeftBrace),
                '}' => self.single(TokenKind::RightBrace),
                ',' => self.single(TokenKind::Comma),
                ';' => self.single(TokenKind::Semicolon),
                '.' => self.single(TokenKind::Dot),
                '?' => self.single(TokenKind::Question),
                ':' => self.single(TokenKind::Colon),
                '+' => self.single(TokenKind::Plus),
                '-' => self.single(TokenKind::Minus),
                '*' => self.single(TokenKind::Star),
                '%' => self.single(TokenKind::Percent),
                '=' => self.paired('=', TokenKind::EqualEqual, TokenKind::Assign),
                '!' => self.paired('=', TokenKind::BangEqual, TokenKind::Bang),
                '<' => self.paired('=', TokenKind::LessEqual, TokenKind::Less),
                '>' => self.paired('=', TokenKind::GreaterEqual, TokenKind::Greater),
                '&' => self.require_pair('&', TokenKind::AndAnd, "&&")?,
                '|' => self.require_pair('|', TokenKind::OrOr, "||")?,
                '/' => {
                    self.advance();
                    if self.match_character('/') {
                        self.skip_line_comment();
                        continue;
                    }
                    if self.match_character('*') {
                        self.skip_block_comment(start)?;
                        continue;
                    }
                    TokenKind::Slash
                }
                _ => {
                    return Err(Diagnostic::error(
                        "DSL1101",
                        format!("Unexpected character '{character}'."),
                        "Use only DSL operators and punctuation.",
                        Span {
                            start,
                            end: self.next_position(character),
                        },
                    ));
                }
            };
            tokens.push(Token {
                kind,
                span: Span {
                    start,
                    end: self.position,
                },
            });
        }
        let end = Span {
            start: self.position,
            end: self.position,
        };
        tokens.push(Token {
            kind: TokenKind::End,
            span: end,
        });
        Ok(tokens)
    }

    fn peek(&self) -> Option<char> {
        self.characters.get(self.index).copied()
    }

    fn peek_next(&self) -> Option<char> {
        self.characters.get(self.index + 1).copied()
    }

    fn advance(&mut self) -> Option<char> {
        let character = self.peek()?;
        self.index += 1;
        self.position = self.next_position(character);
        Some(character)
    }

    fn next_position(&self, character: char) -> Position {
        if character == '\n' {
            Position {
                line: self.position.line + 1,
                column: 1,
            }
        } else {
            Position {
                line: self.position.line,
                column: self.position.column + 1,
            }
        }
    }

    fn match_character(&mut self, expected: char) -> bool {
        if self.peek() == Some(expected) {
            self.advance();
            true
        } else {
            false
        }
    }

    fn single(&mut self, kind: TokenKind) -> TokenKind {
        self.advance();
        kind
    }

    fn paired(&mut self, expected: char, paired: TokenKind, single: TokenKind) -> TokenKind {
        self.advance();
        if self.match_character(expected) {
            paired
        } else {
            single
        }
    }

    fn require_pair(
        &mut self,
        expected: char,
        kind: TokenKind,
        operator: &str,
    ) -> Result<TokenKind, Diagnostic> {
        let start = self.position;
        self.advance();
        if self.match_character(expected) {
            Ok(kind)
        } else {
            Err(Diagnostic::error(
                "DSL1103",
                format!("Expected '{operator}' operator."),
                format!("Use '{operator}' for logical expressions."),
                Span {
                    start,
                    end: self.position,
                },
            ))
        }
    }

    fn read_name(&mut self) -> TokenKind {
        let mut value = String::new();
        while self
            .peek()
            .is_some_and(|character| character.is_ascii_alphanumeric() || character == '_')
        {
            value.push(self.advance().expect("name character must exist"));
        }
        match value.as_str() {
            "return" => TokenKind::Return,
            "true" => TokenKind::Bool(true),
            "false" => TokenKind::Bool(false),
            _ => TokenKind::Name(value),
        }
    }

    fn read_number(&mut self) -> Result<TokenKind, Diagnostic> {
        let mut value = String::new();
        let mut is_float = false;
        if self.peek() == Some('.') {
            is_float = true;
            value.push(self.advance().expect("decimal point must exist"));
        }
        while self
            .peek()
            .is_some_and(|character| character.is_ascii_digit())
        {
            value.push(self.advance().expect("digit must exist"));
        }
        if !is_float && self.peek() == Some('.') {
            is_float = true;
            value.push(self.advance().expect("decimal point must exist"));
            while self
                .peek()
                .is_some_and(|character| character.is_ascii_digit())
            {
                value.push(self.advance().expect("digit must exist"));
            }
        }
        if self
            .peek()
            .is_some_and(|character| character == 'e' || character == 'E')
        {
            is_float = true;
            value.push(self.advance().expect("exponent marker must exist"));
            if self
                .peek()
                .is_some_and(|character| character == '+' || character == '-')
            {
                value.push(self.advance().expect("exponent sign must exist"));
            }
            let exponent_start = self.position;
            let mut has_exponent_digit = false;
            while self
                .peek()
                .is_some_and(|character| character.is_ascii_digit())
            {
                has_exponent_digit = true;
                value.push(self.advance().expect("exponent digit must exist"));
            }
            if !has_exponent_digit {
                return Err(Diagnostic::error(
                    "DSL1104",
                    "A numeric exponent requires at least one digit.",
                    "Add digits after the exponent marker.",
                    Span {
                        start: exponent_start,
                        end: self.position,
                    },
                ));
            }
        }
        Ok(if is_float {
            TokenKind::Float(value)
        } else {
            TokenKind::Integer(value)
        })
    }

    fn read_string(&mut self) -> Result<TokenKind, Diagnostic> {
        let start = self.position;
        self.advance();
        let mut value = String::new();
        while let Some(character) = self.peek() {
            if character == '"' {
                self.advance();
                return Ok(TokenKind::String(value));
            }
            if character == '\n' {
                break;
            }
            if character == '\\' {
                self.advance();
                let escaped = self.peek().ok_or_else(|| {
                    Diagnostic::error(
                        "DSL1102",
                        "Unterminated string literal.",
                        "Close the string with a double quote.",
                        Span {
                            start,
                            end: self.position,
                        },
                    )
                })?;
                let translated = match escaped {
                    'n' => '\n',
                    'r' => '\r',
                    't' => '\t',
                    '"' => '"',
                    '\\' => '\\',
                    other => other,
                };
                value.push(translated);
                self.advance();
                continue;
            }
            value.push(character);
            self.advance();
        }
        Err(Diagnostic::error(
            "DSL1102",
            "Unterminated string literal.",
            "Close the string with a double quote.",
            Span {
                start,
                end: self.position,
            },
        ))
    }

    fn skip_line_comment(&mut self) {
        while self.peek().is_some_and(|character| character != '\n') {
            self.advance();
        }
    }

    fn skip_block_comment(&mut self, start: Position) -> Result<(), Diagnostic> {
        while let Some(character) = self.advance() {
            if character == '*' && self.match_character('/') {
                return Ok(());
            }
        }
        Err(Diagnostic::error(
            "DSL1105",
            "Unterminated block comment.",
            "Close the comment with */.",
            Span {
                start,
                end: self.position,
            },
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lexes_comments_strings_and_locations() {
        let tokens = lex("// a comment\nstring name = \"x\\n\"; /* done */ return true;").unwrap();
        assert_eq!(tokens[0].kind, TokenKind::Name("string".into()));
        assert_eq!(tokens[0].span.start, Position { line: 2, column: 1 });
        assert_eq!(tokens[3].kind, TokenKind::String("x\n".into()));
        assert_eq!(tokens[5].kind, TokenKind::Return);
        assert_eq!(tokens[6].kind, TokenKind::Bool(true));
    }

    #[test]
    fn rejects_single_logical_operator() {
        let diagnostic = lex("bool result = true & false;").unwrap_err();
        assert_eq!(diagnostic.code, "DSL1103");
        assert_eq!(
            diagnostic.span.start,
            Position {
                line: 1,
                column: 20
            }
        );
    }
}
