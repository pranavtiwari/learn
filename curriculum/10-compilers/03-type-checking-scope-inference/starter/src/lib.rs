//! Lexical scope resolution + bidirectional/Hindley-Milner type inference
//! with occurs check and span diagnostics. Std-only; redefines a minimal
//! AST instead of importing 10-01 code.

use std::collections::HashMap;
use std::fmt;

// ---------------------------------------------------------------- spans / AST

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct Span { pub start: usize, pub end: usize, pub line: usize, pub col: usize }

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BinOp { Add, Subtract, Multiply, Divide, Modulo, Equal, NotEqual, Less, LessEqual, Greater, GreaterEqual, And, Or }

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum UnaryOp { Negate, Not }

#[derive(Debug, Clone, PartialEq)]
pub struct Param { pub name: String, pub span: Span }

#[derive(Debug, Clone, PartialEq)]
pub enum Expr {
    Int { span: Span, value: i64 },
    Bool { span: Span, value: bool },
    Str { span: Span, value: String },
    Var { span: Span, name: String },
    Binary { span: Span, op: BinOp, left: Box<Expr>, right: Box<Expr> },
    Unary { span: Span, op: UnaryOp, operand: Box<Expr> },
    If { span: Span, cond: Box<Expr>, then_branch: Box<Expr>, else_branch: Box<Expr> },
    Let { span: Span, name: String, name_span: Span, value: Box<Expr>, body: Box<Expr> },
    Fn { span: Span, params: Vec<Param>, body: Box<Expr> },
    Call { span: Span, func: Box<Expr>, args: Vec<Expr> },
    Tuple { span: Span, elements: Vec<Expr> },
}

impl Expr {
    pub fn span(&self) -> Span {
        match self {
            Expr::Int { span, .. } | Expr::Bool { span, .. } | Expr::Str { span, .. }
            | Expr::Var { span, .. } | Expr::Binary { span, .. } | Expr::Unary { span, .. }
            | Expr::If { span, .. } | Expr::Let { span, .. } | Expr::Fn { span, .. }
            | Expr::Call { span, .. } | Expr::Tuple { span, .. } => *span,
        }
    }
}

// ---------------------------------------------------------------- diagnostics

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Severity { Error, Warning }

#[derive(Debug, Clone, PartialEq)]
pub struct Diagnostic {
    pub span: Span,
    pub severity: Severity,
    pub message: String,
    pub code: String,
}
impl Diagnostic {
    pub fn error(span: Span, code: &str, message: impl Into<String>) -> Self {
        Diagnostic { span, severity: Severity::Error, code: code.to_string(), message: message.into() }
    }
    pub fn warning(span: Span, code: &str, message: impl Into<String>) -> Self {
        Diagnostic { span, severity: Severity::Warning, code: code.to_string(), message: message.into() }
    }
}
impl fmt::Display for Diagnostic {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let sev = match self.severity { Severity::Error => "error", Severity::Warning => "warning" };
        write!(f, "{}:{}: {} [{}] {}", self.span.line, self.span.col, sev, self.code, self.message)
    }
}
impl std::error::Error for Diagnostic {}

// ---------------------------------------------------------------- resolution

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BindingKind { Let, Param }

#[derive(Debug, Clone, PartialEq)]
pub struct Binding {
    pub id: usize,
    pub name: String,
    pub span: Span,
    /// slot index within its enclosing function (params first, then lets in traversal order)
    pub index: usize,
    /// number of `fn` boundaries enclosing the definition (0 = outermost)
    pub function_depth: usize,
    pub kind: BindingKind,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Resolution { pub binding_id: usize, pub depth: usize, pub index: usize }

#[derive(Debug, Clone, PartialEq)]
pub struct Reference {
    pub span: Span,
    pub name: String,
    pub binding_id: usize,
    /// fn boundaries between reference and binder (0 = same function)
    pub depth: usize,
    pub index: usize,
}

#[derive(Debug, Clone, Default)]
pub struct ResolutionTable {
    pub bindings: Vec<Binding>,
    pub references: Vec<Reference>,
    pub warnings: Vec<Diagnostic>,
}
impl ResolutionTable {
    /// Resolution for the variable occurrence starting at (or exactly at) `span`.
    pub fn lookup(&self, _span: Span) -> Option<Resolution> { todo!("implement ResolutionTable::lookup") }
    pub fn lookup_by_start(&self, _start: usize) -> Option<Resolution> { todo!("implement ResolutionTable::lookup_by_start") }
}

/// Resolve every variable occurrence; collect *all* unbound-variable errors.
/// Unused `let` bindings become warnings (unused params do not).
pub fn resolve(_expr: &Expr) -> Result<ResolutionTable, Vec<Diagnostic>> { todo!("implement resolve") }

// ---------------------------------------------------------------- types

#[derive(Debug, Clone, PartialEq)]
pub enum Type {
    Int, Bool, Str,
    Tuple(Vec<Type>),
    Fn { params: Vec<Type>, ret: Box<Type> },
    Var(u32),
}

#[derive(Debug, Clone, Default)]
pub struct Substitution { pub map: HashMap<u32, Type> }
impl Substitution {
    pub fn new() -> Self { todo!("implement Substitution::new") }
    /// Fully apply this substitution (following var chains) to `ty`.
    pub fn apply(&self, _ty: &Type) -> Type { todo!("implement Substitution::apply") }
}

/// Canonical rendering: `int`, `fn(int) -> bool`, `(int, bool)`;
/// free variables renamed `a`, `b`, ... in first-appearance order.
pub fn format_type(_ty: &Type, _subst: &Substitution) -> String { todo!("implement format_type") }

#[derive(Debug, Clone)]
pub struct TypedProgram {
    pub ty: Type,
    pub resolutions: ResolutionTable,
    pub substitutions: Substitution,
}
impl TypedProgram {
    /// `self.ty` rendered with canonical variable names.
    pub fn type_string(&self) -> String { todo!("implement TypedProgram::type_string") }
}

/// Infer the (pruned) type of `expr`; variable ids are fresh-internal, so
/// render with `format_type(.., &Substitution::new())` for canonical text.
pub fn infer(_expr: &Expr) -> Result<Type, Vec<Diagnostic>> { todo!("implement infer") }

/// Bidirectional entry point: synthesize, then unify against `expected`
/// (Fn/If/Let/Tuple check against their expected shape structurally).
pub fn check_with_expected(_expr: &Expr, _expected: &Type) -> Result<TypedProgram, Vec<Diagnostic>> {
    todo!("implement check_with_expected")
}

/// Resolve + synthesize; `TypedProgram.ty` is the fully-pruned type.
pub fn check(_expr: &Expr) -> Result<TypedProgram, Vec<Diagnostic>> { todo!("implement check") }
