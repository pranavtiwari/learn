//! AST -> SSA CFG lowering, constant folding / copy propagation / CSE /
//! dead-code elimination, and an IR interpreter for parity checks.
//! Std-only; redefines a minimal AST instead of importing 10-01/10-02 code.

use std::collections::HashMap;
use std::fmt;

// ---------------------------------------------------------------- AST

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum BinOp { Add, Subtract, Multiply, Divide, Modulo, Equal, NotEqual, Less, LessEqual, Greater, GreaterEqual }

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum UnaryOp { Negate, Not }

#[derive(Debug, Clone, PartialEq)]
pub enum Expr {
    Int(i64),
    Var(String),
    Binary { op: BinOp, left: Box<Expr>, right: Box<Expr> },
    Unary { op: UnaryOp, operand: Box<Expr> },
    If { cond: Box<Expr>, then_branch: Box<Expr>, else_branch: Box<Expr> },
    Let { name: String, value: Box<Expr>, body: Box<Expr> },
}

// ---------------------------------------------------------------- errors

#[derive(Debug, Clone, PartialEq)]
pub enum EvalError {
    DivisionByZero,
    UndefinedVariable(String),
    ArityMismatch { expected: usize, got: usize },
    StepLimitExceeded,
    InvalidIr(String),
}
impl fmt::Display for EvalError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            EvalError::DivisionByZero => write!(f, "division by zero"),
            EvalError::UndefinedVariable(n) => write!(f, "undefined variable '{n}'"),
            EvalError::ArityMismatch { expected, got } => write!(f, "arity mismatch: expected {expected}, got {got}"),
            EvalError::StepLimitExceeded => write!(f, "step limit exceeded"),
            EvalError::InvalidIr(m) => write!(f, "invalid IR: {m}"),
        }
    }
}
impl std::error::Error for EvalError {}

#[derive(Debug, Clone, PartialEq)]
pub enum LowerError { UnboundVariable(String), DuplicateParameter(String) }
impl fmt::Display for LowerError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            LowerError::UnboundVariable(n) => write!(f, "unbound variable '{n}'"),
            LowerError::DuplicateParameter(n) => write!(f, "duplicate parameter '{n}'"),
        }
    }
}
impl std::error::Error for LowerError {}

// ---------------------------------------------------------------- SSA IR

pub type ValueId = u32;
pub type BlockId = usize;

#[derive(Debug, Clone, PartialEq)]
pub enum Instruction {
    Const { dest: ValueId, value: i64 },
    Copy { dest: ValueId, src: ValueId },
    Binary { dest: ValueId, op: BinOp, left: ValueId, right: ValueId },
    Unary { dest: ValueId, op: UnaryOp, src: ValueId },
}
impl Instruction {
    pub fn dest(&self) -> ValueId {
        match self {
            Instruction::Const { dest, .. } | Instruction::Copy { dest, .. }
            | Instruction::Binary { dest, .. } | Instruction::Unary { dest, .. } => *dest,
        }
    }
}

#[derive(Debug, Clone, PartialEq)]
pub enum Terminator {
    Jump(BlockId),
    Branch { cond: ValueId, then_block: BlockId, else_block: BlockId },
    Return(ValueId),
}

#[derive(Debug, Clone, PartialEq)]
pub struct Phi { pub dest: ValueId, pub inputs: Vec<(BlockId, ValueId)> }

#[derive(Debug, Clone, PartialEq)]
pub struct BasicBlock {
    pub id: BlockId,
    pub phis: Vec<Phi>,
    pub instructions: Vec<Instruction>,
    pub terminator: Terminator,
}

#[derive(Debug, Clone, PartialEq)]
pub struct IrFunction {
    pub name: String,
    /// (parameter name, SSA value id) in declaration order; ids are 0..n-1
    pub params: Vec<(String, ValueId)>,
    pub blocks: Vec<BasicBlock>,
    pub entry: BlockId,
}
impl IrFunction {
    pub fn get_block(&self, _id: BlockId) -> Option<&BasicBlock> { todo!("implement IrFunction::get_block") }
    /// Number of non-phi instructions across all blocks.
    pub fn instruction_count(&self) -> usize { todo!("implement IrFunction::instruction_count") }
    pub fn phi_count(&self) -> usize { todo!("implement IrFunction::phi_count") }
}

// ---------------------------------------------------------------- public API

/// Lower `body` to SSA CFG form. Booleans are integers (comparisons yield
/// 1/0, `if` branches on `!= 0`). Errors on unbound vars / duplicate params.
pub fn lower(_name: &str, _params: &[&str], _body: &Expr) -> Result<IrFunction, LowerError> {
    todo!("implement lower")
}

/// Reference tree-walking interpreter over the AST (the parity oracle).
pub fn eval_expr(_expr: &Expr, _env: &HashMap<String, i64>) -> Result<i64, EvalError> {
    todo!("implement eval_expr")
}

/// Execute SSA IR with positional arguments for `params`.
pub fn eval_ir(_func: &IrFunction, _args: &[i64]) -> Result<i64, EvalError> {
    todo!("implement eval_ir")
}

/// Constant folding + copy propagation + local CSE + DCE + unreachable-block
/// and jump-threading cleanup, iterated to a fixed point. Trapping
/// divisions are never folded away or deleted.
pub fn optimize(_func: &IrFunction) -> IrFunction { todo!("implement optimize") }
