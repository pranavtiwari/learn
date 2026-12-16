use std::fmt;

use crate::ast::Program;
use crate::span::Span;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ParseError {
    pub message: String,
    pub span: Span,
}

impl ParseError {
    pub fn new(message: impl Into<String>, span: Span) -> Self {
        Self {
            message: message.into(),
            span,
        }
    }
}

impl fmt::Display for ParseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "[{}] {}", self.span, self.message)
    }
}

impl std::error::Error for ParseError {}

/// Lexes and parses `src` into an AST, returning all accumulated errors if any occurred.
pub fn parse(_src: &str) -> Result<Program, Vec<ParseError>> {
    todo!("implement parse")
}

/// Lexes and parses `src` with statement-level error recovery, always returning a partial
/// `Program` alongside any lex/parse diagnostics.
pub fn parse_lossy(_src: &str) -> (Program, Vec<ParseError>) {
    todo!("implement parse_lossy")
}
