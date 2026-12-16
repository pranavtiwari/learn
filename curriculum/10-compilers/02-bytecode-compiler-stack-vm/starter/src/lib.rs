//! AST -> chunked bytecode compiler and a stack VM with call frames,
//! closures and upvalues. Std-only; this lesson redefines a minimal AST
//! instead of importing 10-01 code.

use std::cell::RefCell;
use std::collections::HashMap;
use std::fmt;
use std::rc::Rc;

// ---------------------------------------------------------------- AST

#[derive(Debug, Clone, PartialEq)]
pub enum BinOp {
    Add, Subtract, Multiply, Divide, Modulo,
    Equal, NotEqual, Less, LessEqual, Greater, GreaterEqual,
    And, Or,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum UnaryOp { Negate, Not }

#[derive(Debug, Clone, PartialEq)]
pub enum Expr {
    Int(i64),
    Bool(bool),
    Str(String),
    Nil,
    Var(String),
    Assign { name: String, value: Box<Expr> },
    Binary { op: BinOp, left: Box<Expr>, right: Box<Expr> },
    Unary { op: UnaryOp, operand: Box<Expr> },
    Call { callee: Box<Expr>, args: Vec<Expr> },
    Fn { params: Vec<String>, body: Vec<Stmt> },
}

#[derive(Debug, Clone, PartialEq)]
pub enum Stmt {
    Expr(Expr),
    Print(Expr),
    Let { name: String, initializer: Option<Expr> },
    FnDecl { name: String, params: Vec<String>, body: Vec<Stmt> },
    Return(Option<Expr>),
    If { cond: Expr, then_branch: Vec<Stmt>, else_branch: Vec<Stmt> },
    While { cond: Expr, body: Vec<Stmt> },
    Block(Vec<Stmt>),
}

// ---------------------------------------------------------------- bytecode

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct UpvalueDesc { pub is_local: bool, pub index: u16 }

#[derive(Debug, Clone, PartialEq)]
pub enum Op {
    Constant(u16), Nil, True, False, Pop,
    GetLocal(u16), SetLocal(u16), GetGlobal(u16), DefineGlobal(u16), SetGlobal(u16),
    GetUpvalue(u16), SetUpvalue(u16),
    Equal, Greater, Less, Add, Subtract, Multiply, Divide, Modulo, Not, Negate,
    Jump(u16), JumpIfFalse(u16), JumpIfTrue(u16), Loop(u16),
    Call(u16), Closure(u16, Vec<UpvalueDesc>), Return, Print,
}

#[derive(Debug, Clone)]
pub struct Chunk { pub code: Vec<Op>, pub constants: Vec<Value> }

impl Chunk {
    pub fn new() -> Self { todo!("implement Chunk::new") }
    pub fn write(&mut self, _op: Op) -> usize { todo!("implement Chunk::write") }
    pub fn add_constant(&mut self, _value: Value) -> u16 { todo!("implement Chunk::add_constant") }
    pub fn disassemble(&self, _name: &str) -> String { todo!("implement Chunk::disassemble") }
}
impl Default for Chunk { fn default() -> Self { Self::new() } }

// ---------------------------------------------------------------- values

#[derive(Debug, Clone)]
pub struct FunctionObject {
    pub name: String,
    pub arity: usize,
    pub chunk: Chunk,
    pub upvalue_count: usize,
    pub upvalues: Vec<Rc<RefCell<Value>>>,
}

#[derive(Debug, Clone)]
pub enum Value {
    Int(i64), Bool(bool), Str(String), Nil, Function(Rc<FunctionObject>),
}

impl PartialEq for Value {
    fn eq(&self, other: &Self) -> bool {
        match (self, other) {
            (Value::Int(a), Value::Int(b)) => a == b,
            (Value::Bool(a), Value::Bool(b)) => a == b,
            (Value::Str(a), Value::Str(b)) => a == b,
            (Value::Nil, Value::Nil) => true,
            (Value::Function(a), Value::Function(b)) => Rc::ptr_eq(a, b),
            _ => false,
        }
    }
}

/// Human-readable form used by `Print` and traces: strings unquoted,
/// functions as `<fn name>`.
pub fn format_value(_value: &Value) -> String { todo!("implement format_value") }

// ---------------------------------------------------------------- errors

#[derive(Debug, Clone, PartialEq)]
pub struct CompileError { pub message: String }
impl fmt::Display for CompileError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result { write!(f, "compile error: {}", self.message) }
}
impl std::error::Error for CompileError {}

#[derive(Debug, Clone, PartialEq)]
pub enum VmError {
    TypeError(String), DivisionByZero, UndefinedVariable(String),
    ArityMismatch { expected: usize, got: usize }, NotCallable(String),
    StackUnderflow, StackOverflow, InvalidChunk(String),
}
impl fmt::Display for VmError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            VmError::TypeError(m) => write!(f, "type error: {m}"),
            VmError::DivisionByZero => write!(f, "division by zero"),
            VmError::UndefinedVariable(n) => write!(f, "undefined variable '{n}'"),
            VmError::ArityMismatch { expected, got } => write!(f, "arity mismatch: expected {expected}, got {got}"),
            VmError::NotCallable(m) => write!(f, "not callable: {m}"),
            VmError::StackUnderflow => write!(f, "stack underflow"),
            VmError::StackOverflow => write!(f, "stack overflow"),
            VmError::InvalidChunk(m) => write!(f, "invalid chunk: {m}"),
        }
    }
}
impl std::error::Error for VmError {}

// ---------------------------------------------------------------- compiler

pub struct Compiler { _private: () }
impl Compiler {
    pub fn new() -> Self { todo!("implement Compiler::new") }
    pub fn compile(&mut self, _program: &[Stmt]) -> Result<Rc<FunctionObject>, CompileError> {
        todo!("implement Compiler::compile")
    }
}
impl Default for Compiler { fn default() -> Self { Self::new() } }

pub fn compile_program(_program: &[Stmt]) -> Result<Rc<FunctionObject>, CompileError> {
    todo!("implement compile_program")
}

// ---------------------------------------------------------------- VM

pub struct Vm { _private: () }
impl Vm {
    pub fn new() -> Self { todo!("implement Vm::new") }
    pub fn run(&mut self, _function: Rc<FunctionObject>) -> Result<Value, VmError> { todo!("implement Vm::run") }
    pub fn run_chunk(&mut self, _chunk: Chunk) -> Result<Value, VmError> { todo!("implement Vm::run_chunk") }
    pub fn define_global(&mut self, _name: &str, _value: Value) { todo!("implement Vm::define_global") }
    pub fn get_global(&self, _name: &str) -> Option<Value> { todo!("implement Vm::get_global") }
    pub fn output(&self) -> &[String] { todo!("implement Vm::output") }
    pub fn last_stack_trace(&self) -> Vec<String> { todo!("implement Vm::last_stack_trace") }
}
impl Default for Vm { fn default() -> Self { Self::new() } }

/// Compile `program` and run it on `vm`; globals/output persist on `vm`.
pub fn interpret(_program: &[Stmt], _vm: &mut Vm) -> Result<Value, VmError> {
    todo!("implement interpret")
}
