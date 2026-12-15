//! A tiny language: lexer, Pratt parser, AST, pretty-printer, and
//! tree-walk evaluator. Std-only.
//!
//! Spans use byte offsets (`start` inclusive, `end` exclusive).
//! `line` is 1-based and `col` is 1-based counting *bytes* from the
//! start of the line (so for ASCII input it equals the character
//! column; for multi-byte UTF-8 it counts bytes, not chars).

use std::fmt;

// ---------------------------------------------------------------- spans

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Span {
    pub start: usize,
    pub end: usize,
    pub line: usize,
    pub col: usize,
}

// ---------------------------------------------------------------- tokens

#[derive(Debug, Clone, PartialEq)]
pub enum TokenKind {
    Ident(String),
    Int(i64),
    Str(String),
    Let,
    Fn,
    Return,
    If,
    Else,
    While,
    True,
    False,
    Assign,
    EqEq,
    NotEq,
    Lt,
    LtEq,
    Gt,
    GtEq,
    Plus,
    Minus,
    Star,
    Slash,
    Percent,
    Bang,
    AndAnd,
    OrOr,
    LParen,
    RParen,
    LBrace,
    RBrace,
    Semicolon,
    Comma,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Token {
    pub kind: TokenKind,
    pub span: Span,
}

#[derive(Debug, Clone, PartialEq)]
pub struct LexError {
    pub span: Span,
    pub message: String,
}

impl fmt::Display for LexError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}:{}: {}", self.span.line, self.span.col, self.message)
    }
}
impl std::error::Error for LexError {}

/// Tokenize `src`, collecting *all* lex errors (see README for the
/// recovery rules). `//` line comments are skipped.
pub fn tokenize(_src: &str) -> Result<Vec<Token>, Vec<LexError>> {
    todo!("implement the lexer")
}

// ---------------------------------------------------------------- AST

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BinOp {
    Add,
    Sub,
    Mul,
    Div,
    Mod,
    Eq,
    NotEq,
    Lt,
    LtEq,
    Gt,
    GtEq,
    And,
    Or,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum UnaryOp {
    Neg,
    Not,
}

#[derive(Debug, Clone, PartialEq)]
pub enum Expr {
    Int(i64),
    Bool(bool),
    Str(String),
    Var(String),
    Binary {
        op: BinOp,
        left: Box<Expr>,
        right: Box<Expr>,
    },
    Unary {
        op: UnaryOp,
        expr: Box<Expr>,
    },
    Call {
        callee: Box<Expr>,
        args: Vec<Expr>,
    },
    Assign {
        name: String,
        value: Box<Expr>,
    },
}

#[derive(Debug, Clone, PartialEq)]
pub enum Stmt {
    Let {
        name: String,
        init: Option<Expr>,
    },
    Expr(Expr),
    Return(Option<Expr>),
    Block(Vec<Stmt>),
    If {
        cond: Expr,
        then_block: Box<Stmt>,
        else_block: Option<Box<Stmt>>,
    },
    While {
        cond: Expr,
        body: Box<Stmt>,
    },
    FnDef {
        name: String,
        params: Vec<String>,
        body: Vec<Stmt>,
    },
}

#[derive(Debug, Clone, PartialEq)]
pub struct Program {
    pub statements: Vec<Stmt>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct ParseError {
    pub span: Span,
    pub message: String,
}

impl fmt::Display for ParseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}:{}: {}", self.span.line, self.span.col, self.message)
    }
}
impl std::error::Error for ParseError {}

/// Parse a whole program with a Pratt parser, collecting multiple
/// syntax errors via statement-level synchronization.
pub fn parse_program(_src: &str) -> Result<Program, Vec<ParseError>> {
    todo!("implement the lexer and Pratt parser")
}

// ---------------------------------------------------------------- printing

pub fn print_expr(_expr: &Expr) -> String {
    todo!("implement canonical expression printing")
}

pub fn print_stmt(_stmt: &Stmt) -> String {
    todo!("implement canonical statement printing")
}

/// Canonical printing: statements joined with `\n` (no indentation),
/// binary/unary/assign expressions fully parenthesized.
pub fn print_program(_program: &Program) -> String {
    todo!("implement canonical program printing")
}

// ---------------------------------------------------------------- evaluator

#[derive(Debug, Clone, PartialEq)]
pub enum Value {
    Int(i64),
    Bool(bool),
    Str(String),
    Nil,
    Function {
        params: Vec<String>,
        body: Vec<Stmt>,
    },
}

#[derive(Debug, Clone, PartialEq)]
pub enum RuntimeError {
    UndefinedVariable(String),
    TypeError(String),
    DivisionByZero,
}

impl fmt::Display for RuntimeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            RuntimeError::UndefinedVariable(name) => {
                write!(f, "undefined variable '{}'", name)
            }
            RuntimeError::TypeError(msg) => write!(f, "type error: {}", msg),
            RuntimeError::DivisionByZero => write!(f, "division by zero"),
        }
    }
}
impl std::error::Error for RuntimeError {}

/// Execute a program in a fresh global scope.
pub fn eval_program(_program: &Program) -> Result<Value, RuntimeError> {
    todo!("implement the tree-walk evaluator")
}
