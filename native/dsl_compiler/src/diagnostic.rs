#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub struct Position {
    pub line: usize,
    pub column: usize,
}

#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub struct Span {
    pub start: Position,
    pub end: Position,
}

impl Span {
    pub fn join(self, other: Self) -> Self {
        Self {
            start: self.start,
            end: other.end,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Severity {
    Error,
    Warning,
    Info,
}

impl Severity {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Error => "Error",
            Self::Warning => "Warning",
            Self::Info => "Info",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Diagnostic {
    pub code: &'static str,
    pub severity: Severity,
    pub message: String,
    pub suggestion: String,
    pub span: Span,
}

impl Diagnostic {
    pub fn error(
        code: &'static str,
        message: impl Into<String>,
        suggestion: impl Into<String>,
        span: Span,
    ) -> Self {
        Self {
            code,
            severity: Severity::Error,
            message: message.into(),
            suggestion: suggestion.into(),
            span,
        }
    }

    pub fn info(
        code: &'static str,
        message: impl Into<String>,
        suggestion: impl Into<String>,
        span: Span,
    ) -> Self {
        Self {
            code,
            severity: Severity::Info,
            message: message.into(),
            suggestion: suggestion.into(),
            span,
        }
    }

    pub fn warning(
        code: &'static str,
        message: impl Into<String>,
        suggestion: impl Into<String>,
        span: Span,
    ) -> Self {
        Self {
            code,
            severity: Severity::Warning,
            message: message.into(),
            suggestion: suggestion.into(),
            span,
        }
    }
}
