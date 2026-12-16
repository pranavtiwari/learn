//! AST -> SSA CFG lowering, constant folding / copy propagation / CSE /
//! dead-code elimination, and an IR interpreter for parity checks.
//! Std-only; redefines a minimal AST instead of importing 10-01/10-02 code.

use std::collections::{HashMap, HashSet};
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
    pub params: Vec<(String, ValueId)>,
    pub blocks: Vec<BasicBlock>,
    pub entry: BlockId,
}
impl IrFunction {
    pub fn get_block(&self, id: BlockId) -> Option<&BasicBlock> {
        self.blocks.iter().find(|b| b.id == id)
    }
    pub fn instruction_count(&self) -> usize {
        self.blocks.iter().map(|b| b.instructions.len()).sum()
    }
    pub fn phi_count(&self) -> usize {
        self.blocks.iter().map(|b| b.phis.len()).sum()
    }
}

// ---------------------------------------------------------------- shared eval

fn eval_binop(op: BinOp, l: i64, r: i64) -> Result<i64, EvalError> {
    Ok(match op {
        BinOp::Add => l.wrapping_add(r),
        BinOp::Subtract => l.wrapping_sub(r),
        BinOp::Multiply => l.wrapping_mul(r),
        BinOp::Divide => { if r == 0 { return Err(EvalError::DivisionByZero); } l.wrapping_div(r) }
        BinOp::Modulo => { if r == 0 { return Err(EvalError::DivisionByZero); } l.wrapping_rem(r) }
        BinOp::Equal => (l == r) as i64,
        BinOp::NotEqual => (l != r) as i64,
        BinOp::Less => (l < r) as i64,
        BinOp::LessEqual => (l <= r) as i64,
        BinOp::Greater => (l > r) as i64,
        BinOp::GreaterEqual => (l >= r) as i64,
    })
}
fn eval_unary(op: UnaryOp, v: i64) -> i64 {
    match op { UnaryOp::Negate => v.wrapping_neg(), UnaryOp::Not => (v == 0) as i64 }
}

pub fn eval_expr(expr: &Expr, env: &HashMap<String, i64>) -> Result<i64, EvalError> {
    match expr {
        Expr::Int(v) => Ok(*v),
        Expr::Var(n) => env.get(n).copied().ok_or_else(|| EvalError::UndefinedVariable(n.clone())),
        Expr::Binary { op, left, right } => {
            let l = eval_expr(left, env)?;
            let r = eval_expr(right, env)?;
            eval_binop(*op, l, r)
        }
        Expr::Unary { op, operand } => Ok(eval_unary(*op, eval_expr(operand, env)?)),
        Expr::If { cond, then_branch, else_branch } => {
            if eval_expr(cond, env)? != 0 { eval_expr(then_branch, env) } else { eval_expr(else_branch, env) }
        }
        Expr::Let { name, value, body } => {
            let v = eval_expr(value, env)?;
            let mut inner = env.clone();
            inner.insert(name.clone(), v);
            eval_expr(body, &inner)
        }
    }
}

// ---------------------------------------------------------------- lowering

struct Builder {
    blocks: Vec<BasicBlock>,
    current: BlockId,
    next_value: ValueId,
}
impl Builder {
    fn new_block(&mut self) -> BlockId {
        let id = self.blocks.len();
        self.blocks.push(BasicBlock { id, phis: Vec::new(), instructions: Vec::new(), terminator: Terminator::Jump(0) });
        id
    }
    fn fresh(&mut self) -> ValueId { let v = self.next_value; self.next_value += 1; v }
    fn emit(&mut self, instr: Instruction) { self.blocks[self.current].instructions.push(instr); }
    fn set_terminator(&mut self, block: BlockId, t: Terminator) { self.blocks[block].terminator = t; }

    fn lower_expr(&mut self, expr: &Expr, env: &mut HashMap<String, ValueId>) -> Result<ValueId, LowerError> {
        match expr {
            Expr::Int(v) => {
                let d = self.fresh();
                self.emit(Instruction::Const { dest: d, value: *v });
                Ok(d)
            }
            Expr::Var(n) => env.get(n).copied().ok_or_else(|| LowerError::UnboundVariable(n.clone())),
            Expr::Binary { op, left, right } => {
                let l = self.lower_expr(left, env)?;
                let r = self.lower_expr(right, env)?;
                let d = self.fresh();
                self.emit(Instruction::Binary { dest: d, op: *op, left: l, right: r });
                Ok(d)
            }
            Expr::Unary { op, operand } => {
                let s = self.lower_expr(operand, env)?;
                let d = self.fresh();
                self.emit(Instruction::Unary { dest: d, op: *op, src: s });
                Ok(d)
            }
            Expr::Let { name, value, body } => {
                let v = self.lower_expr(value, env)?;
                let old = env.insert(name.clone(), v);
                let r = self.lower_expr(body, env)?;
                match old { Some(prev) => { env.insert(name.clone(), prev); } None => { env.remove(name); } }
                Ok(r)
            }
            Expr::If { cond, then_branch, else_branch } => {
                let cv = self.lower_expr(cond, env)?;
                let then_block = self.new_block();
                let else_block = self.new_block();
                let merge = self.new_block();
                self.set_terminator(self.current, Terminator::Branch { cond: cv, then_block, else_block });
                // then
                self.current = then_block;
                let mut then_env = env.clone();
                let tv = self.lower_expr(then_branch, &mut then_env)?;
                let then_end = self.current;
                self.set_terminator(then_end, Terminator::Jump(merge));
                // else
                self.current = else_block;
                let mut else_env = env.clone();
                let ev = self.lower_expr(else_branch, &mut else_env)?;
                let else_end = self.current;
                self.set_terminator(else_end, Terminator::Jump(merge));
                // merge
                self.current = merge;
                if tv == ev { return Ok(tv); }
                let d = self.fresh();
                self.blocks[merge].phis.push(Phi { dest: d, inputs: vec![(then_end, tv), (else_end, ev)] });
                Ok(d)
            }
        }
    }
}

pub fn lower(name: &str, params: &[&str], body: &Expr) -> Result<IrFunction, LowerError> {
    let mut seen = HashSet::new();
    for p in params {
        if !seen.insert(*p) { return Err(LowerError::DuplicateParameter(p.to_string())); }
    }
    let mut b = Builder { blocks: Vec::new(), current: 0, next_value: params.len() as ValueId };
    let entry = b.new_block();
    b.current = entry;
    let mut env: HashMap<String, ValueId> = HashMap::new();
    let mut param_pairs = Vec::new();
    for (i, p) in params.iter().enumerate() {
        env.insert(p.to_string(), i as ValueId);
        param_pairs.push((p.to_string(), i as ValueId));
    }
    let result = b.lower_expr(body, &mut env)?;
    let cur = b.current;
    b.set_terminator(cur, Terminator::Return(result));
    Ok(IrFunction { name: name.to_string(), params: param_pairs, blocks: b.blocks, entry })
}

// ---------------------------------------------------------------- IR interpreter

const MAX_STEPS: usize = 10_000;

pub fn eval_ir(func: &IrFunction, args: &[i64]) -> Result<i64, EvalError> {
    if args.len() != func.params.len() {
        return Err(EvalError::ArityMismatch { expected: func.params.len(), got: args.len() });
    }
    let mut env: HashMap<ValueId, i64> = HashMap::new();
    for ((_, id), a) in func.params.iter().zip(args.iter()) { env.insert(*id, *a); }
    let mut current = func.entry;
    let mut prev: Option<BlockId> = None;
    let mut steps = 0usize;
    loop {
        steps += 1;
        if steps > MAX_STEPS { return Err(EvalError::StepLimitExceeded); }
        let block = func.get_block(current)
            .ok_or_else(|| EvalError::InvalidIr(format!("missing block {current}")))?;
        // phis: parallel assignment from predecessor
        let mut phi_vals: Vec<(ValueId, i64)> = Vec::new();
        for phi in &block.phis {
            let chosen = match prev {
                Some(p) => phi.inputs.iter().find(|(b, _)| *b == p).map(|(_, v)| *v),
                None => {
                    if phi.inputs.len() == 1 { Some(phi.inputs[0].1) } else { None }
                }
            };
            let src = chosen.ok_or_else(|| EvalError::InvalidIr(format!("phi {} has no input for predecessor {:?}", phi.dest, prev)))?;
            let val = env.get(&src).copied()
                .ok_or_else(|| EvalError::InvalidIr(format!("undefined value {src}")))?;
            phi_vals.push((phi.dest, val));
        }
        for (d, v) in phi_vals { env.insert(d, v); }
        for instr in &block.instructions {
            match instr {
                Instruction::Const { dest, value } => { env.insert(*dest, *value); }
                Instruction::Copy { dest, src } => {
                    let v = env.get(src).copied().ok_or_else(|| EvalError::InvalidIr(format!("undefined value {src}")))?;
                    env.insert(*dest, v);
                }
                Instruction::Binary { dest, op, left, right } => {
                    let l = env.get(left).copied().ok_or_else(|| EvalError::InvalidIr(format!("undefined value {left}")))?;
                    let r = env.get(right).copied().ok_or_else(|| EvalError::InvalidIr(format!("undefined value {right}")))?;
                    let v = eval_binop(*op, l, r)?;
                    env.insert(*dest, v);
                }
                Instruction::Unary { dest, op, src } => {
                    let v = env.get(src).copied().ok_or_else(|| EvalError::InvalidIr(format!("undefined value {src}")))?;
                    env.insert(*dest, eval_unary(*op, v));
                }
            }
        }
        match &block.terminator {
            Terminator::Return(v) => {
                return env.get(v).copied().ok_or_else(|| EvalError::InvalidIr(format!("undefined return value {v}")));
            }
            Terminator::Jump(t) => { prev = Some(current); current = *t; }
            Terminator::Branch { cond, then_block, else_block } => {
                let c = env.get(cond).copied().ok_or_else(|| EvalError::InvalidIr(format!("undefined condition value {cond}")))?;
                prev = Some(current);
                current = if c != 0 { *then_block } else { *else_block };
            }
        }
    }
}

// ---------------------------------------------------------------- optimizer

fn const_map(func: &IrFunction) -> HashMap<ValueId, i64> {
    let mut m = HashMap::new();
    for b in &func.blocks {
        for instr in &b.instructions {
            if let Instruction::Const { dest, value } = instr { m.insert(*dest, *value); }
        }
    }
    // phis whose every input is the same constant become constants
    loop {
        let mut changed = false;
        for b in &func.blocks {
            for phi in &b.phis {
                if m.contains_key(&phi.dest) || phi.inputs.is_empty() { continue; }
                let first = m.get(&phi.inputs[0].1).copied();
                if let Some(v) = first {
                    if phi.inputs.iter().all(|(_, src)| m.get(src).copied() == Some(v)) {
                        m.insert(phi.dest, v);
                        changed = true;
                    }
                }
            }
        }
        if !changed { break; }
    }
    m
}

fn fold_pass(func: &IrFunction) -> IrFunction {
    let consts = const_map(func);
    let mut out = func.clone();
    for block in &mut out.blocks {
        // phi -> Const/Copy for degenerate phis
        let mut new_phis = Vec::new();
        let mut prepend: Vec<Instruction> = Vec::new();
        for phi in &block.phis {
            if let Some(v) = consts.get(&phi.dest) {
                prepend.push(Instruction::Const { dest: phi.dest, value: *v });
            } else if phi.inputs.len() == 1 {
                prepend.push(Instruction::Copy { dest: phi.dest, src: phi.inputs[0].1 });
            } else {
                new_phis.push(phi.clone());
            }
        }
        block.phis = new_phis;
        let mut seen_bin: HashMap<(BinOp, ValueId, ValueId), ValueId> = HashMap::new();
        let mut seen_un: HashMap<(UnaryOp, ValueId), ValueId> = HashMap::new();
        let mut new_instrs = prepend;
        for instr in &block.instructions {
            match instr {
                Instruction::Binary { dest, op, left, right } => {
                    let lc = consts.get(left).copied();
                    let rc = consts.get(right).copied();
                    let d = *dest;
                    if let (Some(l), Some(r)) = (lc, rc) {
                        let trapping = matches!(op, BinOp::Divide | BinOp::Modulo) && r == 0;
                        if !trapping {
                            if let Ok(v) = eval_binop(*op, l, r) {
                                new_instrs.push(Instruction::Const { dest: d, value: v });
                                continue;
                            }
                        }
                    }
                    // algebraic identities
                    let mut replaced: Option<Instruction> = None;
                    match op {
                        BinOp::Add if lc == Some(0) => replaced = Some(Instruction::Copy { dest: d, src: *right }),
                        BinOp::Add if rc == Some(0) => replaced = Some(Instruction::Copy { dest: d, src: *left }),
                        BinOp::Subtract if rc == Some(0) => replaced = Some(Instruction::Copy { dest: d, src: *left }),
                        BinOp::Multiply if lc == Some(1) => replaced = Some(Instruction::Copy { dest: d, src: *right }),
                        BinOp::Multiply if rc == Some(1) => replaced = Some(Instruction::Copy { dest: d, src: *left }),
                        BinOp::Multiply if lc == Some(0) || rc == Some(0) => replaced = Some(Instruction::Const { dest: d, value: 0 }),
                        BinOp::Divide if rc == Some(1) => replaced = Some(Instruction::Copy { dest: d, src: *left }),
                        _ => {}
                    }
                    if let Some(r) = replaced { new_instrs.push(r); continue; }
                    let key = if matches!(op, BinOp::Add | BinOp::Multiply | BinOp::Equal | BinOp::NotEqual) {
                        (*op, (*left).min(*right), (*left).max(*right))
                    } else { (*op, *left, *right) };
                    if let Some(first) = seen_bin.get(&key) {
                        new_instrs.push(Instruction::Copy { dest: d, src: *first });
                    } else {
                        seen_bin.insert(key, d);
                        new_instrs.push(instr.clone());
                    }
                }
                Instruction::Unary { dest, op, src } => {
                    if let Some(v) = consts.get(src).copied() {
                        new_instrs.push(Instruction::Const { dest: *dest, value: eval_unary(*op, v) });
                        continue;
                    }
                    let key = (*op, *src);
                    if let Some(first) = seen_un.get(&key) {
                        new_instrs.push(Instruction::Copy { dest: *dest, src: *first });
                    } else {
                        seen_un.insert(key, *dest);
                        new_instrs.push(instr.clone());
                    }
                }
                _ => new_instrs.push(instr.clone()),
            }
        }
        block.instructions = new_instrs;
        if let Terminator::Branch { cond, then_block, else_block } = &block.terminator {
            if let Some(v) = consts.get(cond).copied() {
                let target = if v != 0 { *then_block } else { *else_block };
                block.terminator = Terminator::Jump(target);
            }
        }
    }
    out
}

fn copy_prop_pass(func: &IrFunction) -> IrFunction {
    let mut copies: HashMap<ValueId, ValueId> = HashMap::new();
    for b in &func.blocks {
        for instr in &b.instructions {
            if let Instruction::Copy { dest, src } = instr { copies.insert(*dest, *src); }
        }
    }
    fn resolve(id: ValueId, copies: &HashMap<ValueId, ValueId>) -> ValueId {
        let mut cur = id;
        let mut guard = 0;
        while let Some(&nxt) = copies.get(&cur) {
            if nxt == cur || guard > 10000 { break; }
            cur = nxt; guard += 1;
        }
        cur
    }
    let mut out = func.clone();
    for block in &mut out.blocks {
        for phi in &mut block.phis {
            for (_, v) in phi.inputs.iter_mut() { *v = resolve(*v, &copies); }
        }
        for instr in &mut block.instructions {
            match instr {
                Instruction::Copy { src, .. } => *src = resolve(*src, &copies),
                Instruction::Binary { left, right, .. } => { *left = resolve(*left, &copies); *right = resolve(*right, &copies); }
                Instruction::Unary { src, .. } => *src = resolve(*src, &copies),
                Instruction::Const { .. } => {}
            }
        }
        match &mut block.terminator {
            Terminator::Branch { cond, .. } => *cond = resolve(*cond, &copies),
            Terminator::Return(v) => *v = resolve(*v, &copies),
            Terminator::Jump(_) => {}
        }
    }
    out
}

fn is_effectful(instr: &Instruction) -> bool {
    matches!(instr, Instruction::Binary { op: BinOp::Divide, .. } | Instruction::Binary { op: BinOp::Modulo, .. })
}

fn dce_pass(func: &IrFunction) -> IrFunction {
    let mut used: HashSet<ValueId> = HashSet::new();
    for b in &func.blocks {
        match &b.terminator {
            Terminator::Branch { cond, .. } => { used.insert(*cond); }
            Terminator::Return(v) => { used.insert(*v); }
            Terminator::Jump(_) => {}
        }
    }
    loop {
        let mut changed = false;
        let mark = |id: ValueId, used: &mut HashSet<ValueId>, changed: &mut bool| {
            if used.insert(id) { *changed = true; }
        };
        for b in &func.blocks {
            for phi in &b.phis {
                if used.contains(&phi.dest) {
                    for (_, src) in &phi.inputs { mark(*src, &mut used, &mut changed); }
                }
            }
            for instr in &b.instructions {
                if used.contains(&instr.dest()) || is_effectful(instr) {
                    match instr {
                        Instruction::Copy { src, .. } => mark(*src, &mut used, &mut changed),
                        Instruction::Binary { left, right, .. } => { mark(*left, &mut used, &mut changed); mark(*right, &mut used, &mut changed); }
                        Instruction::Unary { src, .. } => mark(*src, &mut used, &mut changed),
                        Instruction::Const { .. } => {}
                    }
                }
            }
        }
        if !changed { break; }
    }
    let mut out = func.clone();
    for block in &mut out.blocks {
        block.phis.retain(|p| used.contains(&p.dest));
        block.instructions.retain(|i| used.contains(&i.dest()) || is_effectful(i));
    }
    out
}

fn unreachable_pass(func: &IrFunction) -> IrFunction {
    let mut reachable: HashSet<BlockId> = HashSet::new();
    let mut work = vec![func.entry];
    while let Some(id) = work.pop() {
        if !reachable.insert(id) { continue; }
        if let Some(b) = func.get_block(id) {
            match &b.terminator {
                Terminator::Jump(t) => work.push(*t),
                Terminator::Branch { then_block, else_block, .. } => { work.push(*then_block); work.push(*else_block); }
                Terminator::Return(_) => {}
            }
        }
    }
    let mut remap: HashMap<BlockId, BlockId> = HashMap::new();
    let mut kept: Vec<&BasicBlock> = Vec::new();
    for b in &func.blocks {
        if reachable.contains(&b.id) {
            let new_id = kept.len();
            remap.insert(b.id, new_id);
            kept.push(b);
        }
    }
    if kept.is_empty() { return func.clone(); }
    let map_block = |id: BlockId, remap: &HashMap<BlockId, BlockId>| remap.get(&id).copied().unwrap_or(id);
    let mut out = func.clone();
    out.entry = map_block(func.entry, &remap);
    out.blocks = kept.into_iter().map(|b| {
        let mut nb = b.clone();
        nb.id = remap[&b.id];
        nb.phis = b.phis.iter().map(|p| Phi {
            dest: p.dest,
            inputs: p.inputs.iter().filter(|(pred, _)| reachable.contains(pred))
                .map(|(pred, v)| (map_block(*pred, &remap), *v)).collect(),
        }).collect();
        nb.terminator = match &b.terminator {
            Terminator::Jump(t) => Terminator::Jump(map_block(*t, &remap)),
            Terminator::Branch { cond, then_block, else_block } =>
                Terminator::Branch { cond: *cond, then_block: map_block(*then_block, &remap), else_block: map_block(*else_block, &remap) },
            Terminator::Return(v) => Terminator::Return(*v),
        };
        nb
    }).collect();
    out
}

fn jump_thread_pass(func: &IrFunction) -> IrFunction {
    let mut out = func.clone();
    let resolve_target = |mut t: BlockId, func: &IrFunction| -> BlockId {
        let mut seen: HashSet<BlockId> = HashSet::new();
        loop {
            if !seen.insert(t) { return t; }
            match func.get_block(t) {
                // Only thread through empty blocks, and never through a block
                // that a successor phi names as its predecessor: bypassing it
                // would change the predecessor key the interpreter looks up.
                Some(b) if b.instructions.is_empty() && b.phis.is_empty() => match b.terminator {
                    Terminator::Jump(next) if next != t => {
                        let referenced = func.get_block(next)
                            .map(|nb| nb.phis.iter().any(|p| p.inputs.iter().any(|(pred, _)| *pred == t)))
                            .unwrap_or(false);
                        if referenced { return t; }
                        t = next;
                    }
                    _ => return t,
                },
                _ => return t,
            }
        }
    };
    for block in &mut out.blocks {
        block.terminator = match &block.terminator {
            Terminator::Jump(t) => Terminator::Jump(resolve_target(*t, func)),
            Terminator::Branch { cond, then_block, else_block } => Terminator::Branch {
                cond: *cond,
                then_block: resolve_target(*then_block, func),
                else_block: resolve_target(*else_block, func),
            },
            Terminator::Return(v) => Terminator::Return(*v),
        };
    }
    out
}

pub fn optimize(func: &IrFunction) -> IrFunction {
    let mut cur = func.clone();
    for _ in 0..8 {
        let before = format!("{:?}", cur);
        cur = fold_pass(&cur);
        cur = copy_prop_pass(&cur);
        cur = dce_pass(&cur);
        cur = unreachable_pass(&cur);
        cur = jump_thread_pass(&cur);
        cur = unreachable_pass(&cur);
        cur = copy_prop_pass(&cur);
        cur = dce_pass(&cur);
        if format!("{:?}", cur) == before { break; }
    }
    cur
}
