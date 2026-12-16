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

fn scalar_equal(a: &Value, b: &Value) -> bool {
    match (a, b) {
        (Value::Int(x), Value::Int(y)) => x == y,
        (Value::Bool(x), Value::Bool(y)) => x == y,
        (Value::Str(x), Value::Str(y)) => x == y,
        (Value::Nil, Value::Nil) => true,
        (Value::Function(x), Value::Function(y)) => Rc::ptr_eq(x, y),
        _ => false,
    }
}

impl Chunk {
    pub fn new() -> Self { Chunk { code: Vec::new(), constants: Vec::new() } }
    pub fn write(&mut self, op: Op) -> usize { self.code.push(op); self.code.len() - 1 }
    pub fn add_constant(&mut self, value: Value) -> u16 {
        // Dedup scalar constants only; functions are never shared.
        let dedupable = !matches!(value, Value::Function(_));
        if dedupable {
            if let Some(i) = self.constants.iter().position(|c| scalar_equal(c, &value)) {
                return i as u16;
            }
        }
        self.constants.push(value);
        (self.constants.len() - 1) as u16
    }
    pub fn disassemble(&self, name: &str) -> String {
        let mut out = format!("== {name} ==\n");
        for (i, op) in self.code.iter().enumerate() {
            out.push_str(&format!("{i:04} {op:?}"));
            if let Op::Constant(idx) = op {
                if let Some(c) = self.constants.get(*idx as usize) {
                    out.push_str(&format!(" ; {}", format_value(c)));
                }
            }
            out.push('\n');
        }
        out
    }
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
    fn eq(&self, other: &Self) -> bool { scalar_equal(self, other) }
}

pub fn format_value(value: &Value) -> String {
    match value {
        Value::Int(v) => v.to_string(),
        Value::Bool(v) => v.to_string(),
        Value::Str(s) => s.clone(),
        Value::Nil => "nil".to_string(),
        Value::Function(f) => format!("<fn {}>", f.name),
    }
}

// ---------------------------------------------------------------- errors

#[derive(Debug, Clone, PartialEq)]
pub struct CompileError { pub message: String }
impl CompileError { fn new(m: impl Into<String>) -> Self { CompileError { message: m.into() } } }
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

#[derive(Clone, Copy, PartialEq)]
enum FnKind { Script, Function }

struct Local { name: String, depth: i32, is_captured: bool }
struct Upv { index: u16, is_local: bool }
struct Ctx {
    name: String, kind: FnKind, arity: usize, chunk: Chunk,
    locals: Vec<Local>, upvalues: Vec<Upv>, scope_depth: i32,
}
impl Ctx {
    fn new(name: String, kind: FnKind) -> Self {
        Ctx { name, kind, arity: 0, chunk: Chunk::new(),
              locals: vec![Local { name: String::new(), depth: 0, is_captured: false }],
              upvalues: Vec::new(), scope_depth: 0 }
    }
    fn emit(&mut self, op: Op) -> usize { self.chunk.write(op) }
    fn emit_jump(&mut self, op: fn(u16) -> Op) -> usize { let i = self.chunk.code.len(); self.chunk.write(op(0)); i }
    fn patch_jump(&mut self, offset_idx: usize) {
        let jump = (self.chunk.code.len() - offset_idx - 1) as u16;
        self.chunk.code[offset_idx] = match self.chunk.code[offset_idx] {
            Op::Jump(_) => Op::Jump(jump),
            Op::JumpIfFalse(_) => Op::JumpIfFalse(jump),
            Op::JumpIfTrue(_) => Op::JumpIfTrue(jump),
            _ => unreachable!(),
        };
    }
    fn emit_loop(&mut self, loop_start: usize) {
        let offset = (self.chunk.code.len() - loop_start + 1) as u16;
        self.chunk.write(Op::Loop(offset));
    }
    fn add_constant(&mut self, v: Value) -> u16 { self.chunk.add_constant(v) }
    fn identifier_constant(&mut self, name: &str) -> u16 { self.add_constant(Value::Str(name.to_string())) }
}

pub struct Compiler { stack: Vec<Ctx> }

impl Compiler {
    pub fn new() -> Self { Compiler { stack: Vec::new() } }

    pub fn compile(&mut self, program: &[Stmt]) -> Result<Rc<FunctionObject>, CompileError> {
        self.stack.clear();
        self.stack.push(Ctx::new("<script>".to_string(), FnKind::Script));
        for stmt in program { self.stmt(stmt)?; }
        self.emit(Op::Nil);
        self.emit(Op::Return);
        let ctx = self.stack.pop().unwrap();
        Ok(Rc::new(FunctionObject {
            name: ctx.name, arity: ctx.arity, chunk: ctx.chunk,
            upvalue_count: ctx.upvalues.len(), upvalues: Vec::new(),
        }))
    }

    fn cur(&mut self) -> &mut Ctx { self.stack.last_mut().unwrap() }
    fn emit(&mut self, op: Op) -> usize { self.cur().emit(op) }
    fn peek_ctx(&self) -> &Ctx { self.stack.last().unwrap() }

    fn begin_scope(&mut self) { self.cur().scope_depth += 1; }
    fn end_scope(&mut self) {
        self.cur().scope_depth -= 1;
        loop {
            let ctx = self.peek_ctx();
            let d = ctx.scope_depth;
            match ctx.locals.last() {
                Some(l) if l.depth > d => {}
                _ => break,
            }
            self.cur().locals.pop();
            self.emit(Op::Pop);
        }
    }

    fn declare_variable(&mut self, name: &str) -> Result<(), CompileError> {
        let ctx = self.peek_ctx();
        if ctx.scope_depth == 0 { return Ok(()); }
        for local in ctx.locals.iter().rev() {
            if local.depth != -1 && local.depth < ctx.scope_depth { break; }
            if local.name == name {
                return Err(CompileError::new(format!("already a variable '{name}' in this scope")));
            }
        }
        self.add_local(name);
        Ok(())
    }
    fn add_local(&mut self, name: &str) -> Result<(), CompileError> {
        let ctx = self.cur();
        if ctx.locals.len() >= 256 {
            return Err(CompileError::new("too many local variables"));
        }
        ctx.locals.push(Local { name: name.to_string(), depth: -1, is_captured: false });
        Ok(())
    }
    fn define_variable(&mut self, global: u16) {
        let ctx = self.cur();
        if ctx.scope_depth > 0 {
            ctx.locals.last_mut().unwrap().depth = ctx.scope_depth;
            return;
        }
        self.emit(Op::DefineGlobal(global));
    }
    fn mark_initialized(&mut self) {
        let ctx = self.cur();
        ctx.locals.last_mut().unwrap().depth = ctx.scope_depth;
    }

    fn resolve_local(&self, ctx_idx: usize, name: &str) -> Result<Option<u16>, CompileError> {
        let ctx = &self.stack[ctx_idx];
        for (i, local) in ctx.locals.iter().enumerate().rev() {
            if local.name == name {
                if local.depth == -1 {
                    return Err(CompileError::new(format!("can't read local variable '{name}' in its own initializer")));
                }
                return Ok(Some(i as u16));
            }
        }
        Ok(None)
    }

    fn add_upvalue(&mut self, ctx_idx: usize, index: u16, is_local: bool) -> u16 {
        let ctx = &mut self.stack[ctx_idx];
        for (i, u) in ctx.upvalues.iter().enumerate() {
            if u.index == index && u.is_local == is_local { return i as u16; }
        }
        ctx.upvalues.push(Upv { index, is_local });
        (ctx.upvalues.len() - 1) as u16
    }

    fn resolve_upvalue(&mut self, ctx_idx: usize, name: &str) -> Result<Option<u16>, CompileError> {
        if ctx_idx == 0 { return Ok(None); }
        if let Some(local) = self.resolve_local(ctx_idx - 1, name)? {
            self.stack[ctx_idx - 1].locals[local as usize].is_captured = true;
            Ok(Some(self.add_upvalue(ctx_idx, local, true)))
        } else if let Some(upvalue) = self.resolve_upvalue(ctx_idx - 1, name)? {
            Ok(Some(self.add_upvalue(ctx_idx, upvalue, false)))
        } else { Ok(None) }
    }

    fn named_variable(&mut self, name: &str, can_assign: bool) -> Result<(), CompileError> {
        let last = self.stack.len() - 1;
        let arg;
        let get_op;
        let set_op;
        if let Some(slot) = self.resolve_local(last, name)? {
            arg = slot; get_op = Op::GetLocal(slot); set_op = Op::SetLocal(slot);
        } else if let Some(slot) = self.resolve_upvalue(last, name)? {
            arg = slot; get_op = Op::GetUpvalue(slot); set_op = Op::SetUpvalue(slot);
        } else {
            arg = self.cur().identifier_constant(name);
            get_op = Op::GetGlobal(arg); set_op = Op::SetGlobal(arg);
        }
        let _ = arg;
        if can_assign { self.emit(set_op); } else { self.emit(get_op); }
        Ok(())
    }

    fn compile_function(&mut self, name: String, params: &[String], body: &[Stmt]) -> Result<(), CompileError> {
        if params.len() > 255 { return Err(CompileError::new("can't have more than 255 parameters")); }
        self.stack.push(Ctx::new(name.clone(), FnKind::Function));
        self.cur().arity = params.len();
        // params live in the function's base scope (depth 0)
        for p in params {
            // duplicate parameter check within base scope
            if self.peek_ctx().locals.iter().skip(1).any(|l| &l.name == p) {
                return Err(CompileError::new(format!("duplicate parameter '{p}'")));
            }
            self.add_local(p)?;
            self.cur().locals.last_mut().unwrap().depth = 0;
        }
        for stmt in body { self.stmt(stmt)?; }
        self.emit(Op::Nil);
        self.emit(Op::Return);
        // pop ctx, move into parent as constant + Closure op
        let mut ctx = self.stack.pop().unwrap();
        let fn_obj = FunctionObject {
            name: ctx.name.clone(), arity: ctx.arity,
            chunk: std::mem::take(&mut ctx.chunk),
            upvalue_count: ctx.upvalues.len(), upvalues: Vec::new(),
        };
        let descs: Vec<UpvalueDesc> = ctx.upvalues.iter()
            .map(|u| UpvalueDesc { is_local: u.is_local, index: u.index }).collect();
        let const_idx = self.cur().add_constant(Value::Function(Rc::new(fn_obj)));
        self.emit(Op::Closure(const_idx, descs));
        Ok(())
    }

    fn stmts_block(&mut self, body: &[Stmt]) -> Result<(), CompileError> {
        self.begin_scope();
        for s in body { self.stmt(s)?; }
        self.end_scope();
        Ok(())
    }

    fn stmt(&mut self, stmt: &Stmt) -> Result<(), CompileError> {
        match stmt {
            Stmt::Expr(e) => { self.expr(e)?; self.emit(Op::Pop); }
            Stmt::Print(e) => { self.expr(e)?; self.emit(Op::Print); }
            Stmt::Let { name, initializer } => {
                self.declare_variable(name)?;
                let global = if self.peek_ctx().scope_depth == 0 {
                    self.cur().identifier_constant(name)
                } else { 0 };
                match initializer {
                    Some(e) => self.expr(e)?,
                    None => { self.emit(Op::Nil); }
                }
                self.define_variable(global);
            }
            Stmt::FnDecl { name, params, body } => {
                self.declare_variable(name)?;
                let global = if self.peek_ctx().scope_depth == 0 {
                    self.cur().identifier_constant(name)
                } else { 0 };
                let is_local = self.peek_ctx().scope_depth > 0;
                if is_local { self.mark_initialized(); }
                let fname = name.clone();
                self.compile_function(fname, params, body)?;
                if !is_local {
                    self.emit(Op::DefineGlobal(global));
                }
            }
            Stmt::Return(value) => {
                match value {
                    Some(e) => self.expr(e)?,
                    None => { self.emit(Op::Nil); }
                }
                self.emit(Op::Return);
            }
            Stmt::If { cond, then_branch, else_branch } => {
                self.expr(cond)?;
                let then_jump = self.cur().emit_jump(Op::JumpIfFalse);
                self.emit(Op::Pop);
                self.stmts_block(then_branch)?;
                let else_jump = self.cur().emit_jump(Op::Jump);
                self.cur().patch_jump(then_jump);
                self.emit(Op::Pop);
                if !else_branch.is_empty() { self.stmts_block(else_branch)?; }
                self.cur().patch_jump(else_jump);
            }
            Stmt::While { cond, body } => {
                let loop_start = self.peek_ctx().chunk.code.len();
                self.expr(cond)?;
                let exit_jump = self.cur().emit_jump(Op::JumpIfFalse);
                self.emit(Op::Pop);
                self.stmts_block(body)?;
                self.cur().emit_loop(loop_start);
                self.cur().patch_jump(exit_jump);
                self.emit(Op::Pop);
            }
            Stmt::Block(body) => { self.stmts_block(body)?; }
        }
        Ok(())
    }

    fn expr(&mut self, expr: &Expr) -> Result<(), CompileError> {
        match expr {
            Expr::Int(v) => { let c = self.cur().add_constant(Value::Int(*v)); self.emit(Op::Constant(c)); }
            Expr::Bool(v) => { self.emit(if *v { Op::True } else { Op::False }); }
            Expr::Str(s) => { let c = self.cur().add_constant(Value::Str(s.clone())); self.emit(Op::Constant(c)); }
            Expr::Nil => { self.emit(Op::Nil); }
            Expr::Var(name) => self.named_variable(name, false)?,
            Expr::Assign { name, value } => { self.expr(value)?; self.named_variable(name, true)?; }
            Expr::Unary { op, operand } => {
                self.expr(operand)?;
                self.emit(match op { UnaryOp::Negate => Op::Negate, UnaryOp::Not => Op::Not });
            }
            Expr::Binary { op, left, right } => {
                match op {
                    BinOp::And => {
                        self.expr(left)?;
                        let end = self.cur().emit_jump(Op::JumpIfFalse);
                        self.emit(Op::Pop);
                        self.expr(right)?;
                        self.cur().patch_jump(end);
                    }
                    BinOp::Or => {
                        self.expr(left)?;
                        let end = self.cur().emit_jump(Op::JumpIfTrue);
                        self.emit(Op::Pop);
                        self.expr(right)?;
                        self.cur().patch_jump(end);
                    }
                    _ => {
                        self.expr(left)?;
                        self.expr(right)?;
                        self.emit(match op {
                            BinOp::Add => Op::Add, BinOp::Subtract => Op::Subtract,
                            BinOp::Multiply => Op::Multiply, BinOp::Divide => Op::Divide,
                            BinOp::Modulo => Op::Modulo, BinOp::Equal => Op::Equal,
                            BinOp::NotEqual => Op::Equal,
                            BinOp::Greater => Op::Greater, BinOp::GreaterEqual => Op::Less,
                            BinOp::Less => Op::Less, BinOp::LessEqual => Op::Greater,
                            BinOp::And | BinOp::Or => unreachable!(),
                        });
                        if matches!(op, BinOp::NotEqual) { self.emit(Op::Not); }
                        if matches!(op, BinOp::GreaterEqual | BinOp::LessEqual) { self.emit(Op::Not); }
                    }
                }
            }
            Expr::Call { callee, args } => {
                if args.len() > 255 { return Err(CompileError::new("can't have more than 255 arguments")); }
                self.expr(callee)?;
                for a in args { self.expr(a)?; }
                self.emit(Op::Call(args.len() as u16));
            }
            Expr::Fn { params, body } => {
                self.compile_function("anonymous".to_string(), params, body)?;
            }
        }
        Ok(())
    }
}
impl Default for Compiler { fn default() -> Self { Self::new() } }

pub fn compile_program(program: &[Stmt]) -> Result<Rc<FunctionObject>, CompileError> {
    Compiler::new().compile(program)
}

// ---------------------------------------------------------------- VM

const MAX_FRAMES: usize = 64;
const MAX_STACK: usize = 1024;

struct CallFrame { closure: Rc<FunctionObject>, ip: usize, slots_base: usize }

pub struct Vm {
    frames: Vec<CallFrame>,
    stack: Vec<Rc<RefCell<Value>>>,
    globals: HashMap<String, Value>,
    output: Vec<String>,
    last_trace: Vec<String>,
}

impl Vm {
    pub fn new() -> Self {
        Vm { frames: Vec::new(), stack: Vec::new(), globals: HashMap::new(),
             output: Vec::new(), last_trace: Vec::new() }
    }
    pub fn define_global(&mut self, name: &str, value: Value) { self.globals.insert(name.to_string(), value); }
    pub fn get_global(&self, name: &str) -> Option<Value> { self.globals.get(name).cloned() }
    pub fn output(&self) -> &[String] { &self.output }
    pub fn last_stack_trace(&self) -> Vec<String> { self.last_trace.clone() }

    pub fn run_chunk(&mut self, chunk: Chunk) -> Result<Value, VmError> {
        let f = FunctionObject { name: "<script>".to_string(), arity: 0, chunk,
                                 upvalue_count: 0, upvalues: Vec::new() };
        self.run(Rc::new(f))
    }

    pub fn run(&mut self, function: Rc<FunctionObject>) -> Result<Value, VmError> {
        if !self.frames.is_empty() { return Err(VmError::InvalidChunk("VM already running".into())); }
        self.stack.clear(); self.frames.clear(); self.last_trace.clear();
        self.push(Value::Function(function.clone()))?;
        self.frames.push(CallFrame { closure: function, ip: 0, slots_base: 0 });
        match self.execute() {
            Ok(v) => Ok(v),
            Err(e) => { self.last_trace = self.trace(); Err(e) }
        }
    }

    fn trace(&self) -> Vec<String> {
        self.frames.iter().rev().map(|f| f.closure.name.clone()).collect()
    }
    fn push(&mut self, v: Value) -> Result<(), VmError> {
        if self.stack.len() >= MAX_STACK { return Err(VmError::StackOverflow); }
        self.stack.push(Rc::new(RefCell::new(v)));
        Ok(())
    }
    fn pop_val(&mut self) -> Result<Value, VmError> {
        match self.stack.pop() { Some(c) => Ok(c.borrow().clone()), None => Err(VmError::StackUnderflow) }
    }
    fn peek(&self, dist: usize) -> Result<Value, VmError> {
        let len = self.stack.len();
        if len <= dist { return Err(VmError::StackUnderflow); }
        Ok(self.stack[len - 1 - dist].borrow().clone())
    }
    fn name_at(&self, frame: &CallFrame, idx: u16) -> Result<String, VmError> {
        match frame.closure.chunk.constants.get(idx as usize) {
            Some(Value::Str(s)) => Ok(s.clone()),
            _ => Err(VmError::InvalidChunk(format!("constant {idx} is not a string name"))),
        }
    }

    fn execute(&mut self) -> Result<Value, VmError> {
        macro_rules! fail { ($e:expr) => {{ self.last_trace = self.trace(); return Err($e); }} }
        loop {
            let (op, base) = {
                let frame = match self.frames.last() { Some(f) => f, None => return Ok(Value::Nil) };
                if frame.ip >= frame.closure.chunk.code.len() {
                    // fall off end behaves like `return nil` for hand-built chunks
                    let result = Value::Nil;
                    let slots_base = frame.slots_base;
                    self.frames.pop();
                    if self.frames.is_empty() { self.stack.clear(); return Ok(result); }
                    self.stack.truncate(slots_base);
                    self.push(result)?;
                    continue;
                }
                let op = frame.closure.chunk.code[frame.ip].clone();
                (op, frame.slots_base)
            };
            self.frames.last_mut().unwrap().ip += 1;
            match op {
                Op::Constant(idx) => {
                    let c = self.frames.last().unwrap().closure.chunk.constants.get(idx as usize).cloned();
                    match c { Some(v) => self.push(v)?, None => fail!(VmError::InvalidChunk(format!("bad constant {idx}"))) }
                }
                Op::Nil => self.push(Value::Nil)?,
                Op::True => self.push(Value::Bool(true))?,
                Op::False => self.push(Value::Bool(false))?,
                Op::Pop => { self.pop_val()?; }
                Op::GetLocal(slot) => {
                    let idx = base + slot as usize;
                    match self.stack.get(idx) {
                        Some(cell) => { let v = cell.borrow().clone(); self.push(v)?; }
                        None => fail!(VmError::StackUnderflow),
                    }
                }
                Op::SetLocal(slot) => {
                    let v = self.peek(0)?;
                    let idx = base + slot as usize;
                    match self.stack.get(idx) {
                        Some(cell) => *cell.borrow_mut() = v,
                        None => fail!(VmError::StackUnderflow),
                    }
                }
                Op::GetUpvalue(slot) => {
                    let v = {
                        let frame = self.frames.last().unwrap();
                        match frame.closure.upvalues.get(slot as usize) {
                            Some(cell) => cell.borrow().clone(),
                            None => fail!(VmError::InvalidChunk(format!("bad upvalue {slot}"))),
                        }
                    };
                    self.push(v)?;
                }
                Op::SetUpvalue(slot) => {
                    let v = self.peek(0)?;
                    let cell = {
                        let frame = self.frames.last().unwrap();
                        match frame.closure.upvalues.get(slot as usize) {
                            Some(c) => c.clone(),
                            None => fail!(VmError::InvalidChunk(format!("bad upvalue {slot}"))),
                        }
                    };
                    *cell.borrow_mut() = v;
                }
                Op::GetGlobal(idx) => {
                    let frame = self.frames.last().unwrap();
                    let name = self.name_at(frame, idx)?;
                    match self.globals.get(&name).cloned() {
                        Some(v) => self.push(v)?,
                        None => fail!(VmError::UndefinedVariable(name)),
                    }
                }
                Op::DefineGlobal(idx) => {
                    let frame = self.frames.last().unwrap();
                    let name = self.name_at(frame, idx)?;
                    let v = self.pop_val()?;
                    self.globals.insert(name, v);
                }
                Op::SetGlobal(idx) => {
                    let frame = self.frames.last().unwrap();
                    let name = self.name_at(frame, idx)?;
                    if !self.globals.contains_key(&name) { fail!(VmError::UndefinedVariable(name)); }
                    let v = self.peek(0)?;
                    self.globals.insert(name, v);
                }
                Op::Equal | Op::Greater | Op::Less | Op::Add | Op::Subtract
                | Op::Multiply | Op::Divide | Op::Modulo => {
                    let right = self.pop_val()?;
                    let left = self.pop_val()?;
                    let result = self.binary(op_char(&op), left, right);
                    match result {
                        Ok(v) => self.push(v)?,
                        Err(e) => fail!(e),
                    }
                }
                Op::Not => {
                    match self.pop_val()? {
                        Value::Bool(b) => self.push(Value::Bool(!b))?,
                        v => fail!(VmError::TypeError(format!("operand of ! must be bool, got {}", format_value(&v)))),
                    }
                }
                Op::Negate => {
                    match self.pop_val()? {
                        Value::Int(v) => self.push(Value::Int(v.wrapping_neg()))?,
                        v => fail!(VmError::TypeError(format!("operand of - must be int, got {}", format_value(&v)))),
                    }
                }
                Op::Jump(off) => { self.frames.last_mut().unwrap().ip += off as usize; }
                Op::Loop(off) => {
                    let f = self.frames.last_mut().unwrap();
                    if (off as usize) > f.ip { fail!(VmError::InvalidChunk(format!("loop offset {off} out of bounds"))); }
                    f.ip -= off as usize;
                }
                Op::JumpIfFalse(off) => {
                    match self.peek(0)? {
                        Value::Bool(false) => { self.frames.last_mut().unwrap().ip += off as usize; }
                        Value::Bool(true) => {}
                        v => fail!(VmError::TypeError(format!("condition must be bool, got {}", format_value(&v)))),
                    }
                }
                Op::JumpIfTrue(off) => {
                    match self.peek(0)? {
                        Value::Bool(true) => { self.frames.last_mut().unwrap().ip += off as usize; }
                        Value::Bool(false) => {}
                        v => fail!(VmError::TypeError(format!("operand of || must be bool, got {}", format_value(&v)))),
                    }
                }
                Op::Print => {
                    let v = self.pop_val()?;
                    let s = format_value(&v);
                    self.output.push(s);
                }
                Op::Call(arg_count) => {
                    let n = arg_count as usize;
                    if self.stack.len() < n + 1 { fail!(VmError::StackUnderflow); }
                    let callee_idx = self.stack.len() - 1 - n;
                    let callee = self.stack[callee_idx].borrow().clone();
                    match callee {
                        Value::Function(f) => {
                            if f.arity != n {
                                fail!(VmError::ArityMismatch { expected: f.arity, got: n });
                            }
                            if self.frames.len() >= MAX_FRAMES { fail!(VmError::StackOverflow); }
                            let slots_base = callee_idx;
                            self.frames.push(CallFrame { closure: f, ip: 0, slots_base });
                        }
                        v => fail!(VmError::NotCallable(format_value(&v))),
                    }
                }
                Op::Closure(idx, descs) => {
                    let template = {
                        let frame = self.frames.last().unwrap();
                        frame.closure.chunk.constants.get(idx as usize).cloned()
                    };
                    let template = match template {
                        Some(Value::Function(f)) => f,
                        _ => fail!(VmError::InvalidChunk(format!("constant {idx} is not a function in Closure"))),
                    };
                    // Push the new closure's own cell first so a recursive
                    // local (slot == stack.len() before push) captures it.
                    let cell = Rc::new(RefCell::new(Value::Nil));
                    let frame_base = self.frames.last().unwrap().slots_base;
                    let cur_upvalues = self.frames.last().unwrap().closure.upvalues.clone();
                    let mut captured: Vec<Rc<RefCell<Value>>> = Vec::with_capacity(descs.len());
                    for d in &descs {
                        if d.is_local {
                            let slot = frame_base + d.index as usize;
                            if slot == self.stack.len() {
                                captured.push(cell.clone()); // recursive self slot
                            } else {
                                match self.stack.get(slot) {
                                    Some(c) => captured.push(c.clone()),
                                    None => fail!(VmError::InvalidChunk(format!("closure local slot {} out of bounds", d.index))),
                                }
                            }
                        } else {
                            match cur_upvalues.get(d.index as usize) {
                                Some(c) => captured.push(c.clone()),
                                None => fail!(VmError::InvalidChunk(format!("closure upvalue {} out of bounds", d.index))),
                            }
                        }
                    }
                    let new_fn = Rc::new(FunctionObject {
                        name: template.name.clone(), arity: template.arity,
                        chunk: template.chunk.clone(), upvalue_count: descs.len(), upvalues: captured,
                    });
                    *cell.borrow_mut() = Value::Function(new_fn);
                    if self.stack.len() >= MAX_STACK { fail!(VmError::StackOverflow); }
                    self.stack.push(cell);
                }
                Op::Return => {
                    let result = self.pop_val()?;
                    let frame = self.frames.pop().unwrap();
                    if self.frames.is_empty() {
                        self.stack.clear();
                        return Ok(result);
                    }
                    self.stack.truncate(frame.slots_base);
                    self.push(result)?;
                }
            }
        }
    }

    fn binary(&self, op: char, left: Value, right: Value) -> Result<Value, VmError> {
        match op {
            '=' => Ok(Value::Bool(scalar_equal(&left, &right))),
            '>' => int_cmp(left, right, |a, b| a > b),
            '<' => int_cmp(left, right, |a, b| a < b),
            '+' => match (&left, &right) {
                (Value::Int(a), Value::Int(b)) => Ok(Value::Int(a.wrapping_add(*b))),
                (Value::Str(a), Value::Str(b)) => Ok(Value::Str(format!("{a}{b}"))),
                _ => Err(VmError::TypeError(format!("operands of + must be two ints or two strings, got {} and {}", format_value(&left), format_value(&right)))),
            },
            '-' => int_arith(left, right, " - ", |a, b| a.wrapping_sub(b)),
            '*' => int_arith(left, right, " * ", |a, b| a.wrapping_mul(b)),
            '/' => {
                let (a, b) = ints(left.clone(), right.clone()).ok_or_else(|| type_err2("/", &left, &right))?;
                if b == 0 { return Err(VmError::DivisionByZero); }
                Ok(Value::Int(a.wrapping_div(b)))
            }
            '%' => {
                let (a, b) = ints(left.clone(), right.clone()).ok_or_else(|| type_err2("%", &left, &right))?;
                if b == 0 { return Err(VmError::DivisionByZero); }
                Ok(Value::Int(a.wrapping_rem(b)))
            }
            _ => Err(VmError::InvalidChunk(format!("unknown binary op {op}"))),
        }
    }
}

fn op_char(op: &Op) -> char {
    match op {
        Op::Equal => '=', Op::Greater => '>', Op::Less => '<', Op::Add => '+',
        Op::Subtract => '-', Op::Multiply => '*', Op::Divide => '/', Op::Modulo => '%',
        _ => '?',
    }
}
fn ints(a: Value, b: Value) -> Option<(i64, i64)> {
    match (a, b) { (Value::Int(x), Value::Int(y)) => Some((x, y)), _ => None }
}
fn type_err2(sym: &str, l: &Value, r: &Value) -> VmError {
    VmError::TypeError(format!("operands of {sym} must be ints, got {} and {}", format_value(l), format_value(r)))
}
fn int_cmp(l: Value, r: Value, f: impl Fn(i64, i64) -> bool) -> Result<Value, VmError> {
    match ints(l.clone(), r.clone()) {
        Some((a, b)) => Ok(Value::Bool(f(a, b))),
        None => Err(type_err2("comparison", &l, &r)),
    }
}
fn int_arith(l: Value, r: Value, sym: &str, f: impl Fn(i64, i64) -> i64) -> Result<Value, VmError> {
    match ints(l.clone(), r.clone()) {
        Some((a, b)) => Ok(Value::Int(f(a, b))),
        None => Err(type_err2(sym.trim(), &l, &r)),
    }
}
impl Default for Vm { fn default() -> Self { Self::new() } }

pub fn interpret(program: &[Stmt], vm: &mut Vm) -> Result<Value, VmError> {
    match compile_program(program) {
        Ok(f) => vm.run(f),
        Err(e) => Err(VmError::InvalidChunk(e.message)),
    }
}
