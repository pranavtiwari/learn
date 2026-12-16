use std::fmt;

use crate::ast::Program;
use crate::parser::ParseError;
use crate::span::Span;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Severity {
    Error,
    Warning,
    Info,
    Hint,
}

impl Severity {
    pub fn as_lsp_code(&self) -> i64 {
        match self {
            Severity::Error => 1,
            Severity::Warning => 2,
            Severity::Info => 3,
            Severity::Hint => 4,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TextEdit {
    pub span: Span,
    pub replacement: String,
}

impl TextEdit {
    pub fn new(span: Span, replacement: impl Into<String>) -> Self {
        Self {
            span,
            replacement: replacement.into(),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LintDiagnostic {
    pub code: String,
    pub message: String,
    pub severity: Severity,
    pub span: Span,
    pub edits: Vec<TextEdit>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum EditError {
    OverlappingEdits,
    OutOfBounds { span: Span, len: usize },
    InvalidCharBoundary { span: Span },
}

impl fmt::Display for EditError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            EditError::OverlappingEdits => write!(f, "overlapping text edits"),
            EditError::OutOfBounds { span, len } => {
                write!(f, "edit span {span} out of bounds for length {len}")
            }
            EditError::InvalidCharBoundary { span } => {
                write!(f, "edit span {span} is not on UTF-8 character boundaries")
            }
        }
    }
}

impl std::error::Error for EditError {}

/// Applies a set of non-overlapping `TextEdit`s to `src`, returning the updated text.
pub fn apply_edits(_src: &str, _edits: &[TextEdit]) -> Result<String, EditError> {
    todo!("implement apply_edits")
}

/// Runs all AST lint rules on an already-parsed `Program`, returning diagnostics whose
/// `TextEdit`s are mutually non-overlapping across the entire diagnostic list.
pub fn lint_program(_src: &str, _program: &Program) -> Vec<LintDiagnostic> {
    todo!("implement lint_program")
}

/// Parses and lints `src`, returning all lint diagnostics with non-overlapping autofix `TextEdit`s.
pub fn lint(_src: &str) -> Result<Vec<LintDiagnostic>, Vec<ParseError>> {
    todo!("implement lint")
}

/// Repeatedly runs `lint` and applies autofix edits until no autofix edits remain (bounded).
pub fn fix(_src: &str) -> Result<String, Vec<ParseError>> {
    todo!("implement fix")
}
