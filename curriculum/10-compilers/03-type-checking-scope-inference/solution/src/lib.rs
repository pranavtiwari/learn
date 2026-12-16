//! Lexical scope resolution + bidirectional/Hindley-Milner type inference
//! with occurs check and span diagnostics. Std-only; redefines a minimal
//! AST instead of importing 10-01 code.

use std::collections::{HashMap, HashSet};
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
    pub index: usize,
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
    pub fn lookup(&self, span: Span) -> Option<Resolution> {
        self.references.iter().find(|r| r.span.start == span.start)
            .map(|r| Resolution { binding_id: r.binding_id, depth: r.depth, index: r.index })
    }
    pub fn lookup_by_start(&self, start: usize) -> Option<Resolution> {
        self.references.iter().find(|r| r.span.start == start)
            .map(|r| Resolution { binding_id: r.binding_id, depth: r.depth, index: r.index })
    }
}

struct Resolver {
    table: ResolutionTable,
    errors: Vec<Diagnostic>,
    env: Vec<Binding>,          // stack; searched in reverse (innermost last)
    counters: Vec<usize>,       // next slot index per enclosing function
    next_id: usize,
}

impl Resolver {
    fn new_binding(&mut self, name: &str, span: Span, kind: BindingKind, fn_depth: usize) -> Binding {
        let counter = self.counters.last_mut().unwrap();
        let index = *counter;
        *counter += 1;
        let b = Binding { id: self.next_id, name: name.to_string(), span, index, function_depth: fn_depth, kind };
        self.next_id += 1;
        b
    }
    fn visit(&mut self, expr: &Expr, fn_depth: usize) {
        match expr {
            Expr::Var { span, name } => {
                match self.env.iter().rev().find(|b| &b.name == name) {
                    Some(b) => {
                        let (bid, bidx, bdepth) = (b.id, b.index, b.function_depth);
                        self.table.references.push(Reference {
                            span: *span, name: name.clone(), binding_id: bid,
                            depth: fn_depth - bdepth, index: bidx,
                        });
                    }
                    None => self.errors.push(Diagnostic::error(*span, "unbound-variable",
                        format!("unbound variable '{name}'"))),
                }
            }
            Expr::Let { name, name_span, value, body, .. } => {
                // value is resolved *before* the new binding is visible
                self.visit(value, fn_depth);
                let b = self.new_binding(name, *name_span, BindingKind::Let, fn_depth);
                self.table.bindings.push(b.clone());
                self.env.push(b);
                self.visit(body, fn_depth);
                self.env.pop();
            }
            Expr::Fn { params, body, .. } => {
                self.counters.push(0);
                let pushed = params.len();
                let mut new_bindings = Vec::new();
                for p in params {
                    let b = self.new_binding(&p.name, p.span, BindingKind::Param, fn_depth + 1);
                    self.table.bindings.push(b.clone());
                    new_bindings.push(b);
                }
                for b in new_bindings { self.env.push(b); }
                self.visit(body, fn_depth + 1);
                for _ in 0..pushed { self.env.pop(); }
                self.counters.pop();
            }
            Expr::Binary { left, right, .. } => { self.visit(left, fn_depth); self.visit(right, fn_depth); }
            Expr::Unary { operand, .. } => self.visit(operand, fn_depth),
            Expr::If { cond, then_branch, else_branch, .. } => {
                self.visit(cond, fn_depth); self.visit(then_branch, fn_depth); self.visit(else_branch, fn_depth);
            }
            Expr::Call { func, args, .. } => {
                self.visit(func, fn_depth);
                for a in args { self.visit(a, fn_depth); }
            }
            Expr::Tuple { elements, .. } => { for e in elements { self.visit(e, fn_depth); } }
            Expr::Int { .. } | Expr::Bool { .. } | Expr::Str { .. } => {}
        }
    }
}

pub fn resolve(expr: &Expr) -> Result<ResolutionTable, Vec<Diagnostic>> {
    let mut r = Resolver {
        table: ResolutionTable::default(), errors: Vec::new(), env: Vec::new(),
        counters: vec![0], next_id: 0,
    };
    r.visit(expr, 0);
    if !r.errors.is_empty() { return Err(r.errors); }
    // unused-let warnings (params excluded: `fn(_)`-style intentional ignores)
    let used: HashSet<usize> = r.table.references.iter().map(|x| x.binding_id).collect();
    let mut warnings = Vec::new();
    for b in &r.table.bindings {
        if b.kind == BindingKind::Let && !used.contains(&b.id) {
            warnings.push(Diagnostic::warning(b.span, "unused-variable",
                format!("unused binding '{}'", b.name)));
        }
    }
    r.table.warnings = warnings;
    Ok(r.table)
}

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
    pub fn new() -> Self { Substitution { map: HashMap::new() } }
    pub fn apply(&self, ty: &Type) -> Type {
        match ty {
            Type::Var(v) => match self.map.get(v) {
                Some(t) => self.apply(t),
                None => ty.clone(),
            },
            Type::Tuple(ts) => Type::Tuple(ts.iter().map(|t| self.apply(t)).collect()),
            Type::Fn { params, ret } => Type::Fn {
                params: params.iter().map(|t| self.apply(t)).collect(),
                ret: Box::new(self.apply(ret)),
            },
            other => other.clone(),
        }
    }
}

fn collect_vars(ty: &Type, subst: &Substitution, out: &mut Vec<u32>) {
    let t = subst.apply(ty);
    match &t {
        Type::Var(v) => { if !out.contains(v) { out.push(*v); } }
        Type::Tuple(ts) => for x in ts { collect_vars(x, subst, out); },
        Type::Fn { params, ret } => { for p in params { collect_vars(p, subst, out); } collect_vars(ret, subst, out); }
        _ => {}
    }
}

pub fn format_type(ty: &Type, subst: &Substitution) -> String {
    let pruned = subst.apply(ty);
    let mut vars: Vec<u32> = Vec::new();
    collect_vars(&pruned, &Substitution::new(), &mut vars);
    fn name_of(vars: &[u32], v: u32) -> String {
        let i = vars.iter().position(|x| *x == v).unwrap_or(0);
        if i < 26 { ((b'a' + i as u8) as char).to_string() } else { format!("t{i}") }
    }
    fn fmt_t(t: &Type, vars: &[u32], nested_param: bool) -> String {
        match t {
            Type::Int => "int".to_string(),
            Type::Bool => "bool".to_string(),
            Type::Str => "string".to_string(),
            Type::Var(v) => name_of(vars, *v),
            Type::Tuple(ts) => format!("({})", ts.iter().map(|x| fmt_t(x, vars, false)).collect::<Vec<_>>().join(", ")),
            Type::Fn { params, ret } => {
                let ps = params.iter().map(|p| fmt_t(p, vars, true)).collect::<Vec<_>>().join(", ");
                let r = fmt_t(ret, vars, nested_param);
                format!("fn({ps}) -> {r}")
            }
        }
    }
    fmt_t(&pruned, &vars, false)
}

#[derive(Debug, Clone)]
struct Scheme { quantified: Vec<u32>, ty: Type }

#[derive(Debug, Clone)]
pub struct TypedProgram {
    pub ty: Type,
    pub resolutions: ResolutionTable,
    pub substitutions: Substitution,
}
impl TypedProgram {
    pub fn type_string(&self) -> String { format_type(&self.ty, &Substitution::new()) }
}

struct Checker {
    subst: HashMap<u32, Type>,
    next_var: u32,
}
type Env = Vec<(String, Scheme)>;

impl Checker {
    fn new() -> Self { Checker { subst: HashMap::new(), next_var: 0 } }
    fn fresh(&mut self) -> Type { let v = self.next_var; self.next_var += 1; Type::Var(v) }
    fn substitution(&self) -> Substitution { Substitution { map: self.subst.clone() } }
    fn prune(&self, ty: &Type) -> Type { self.substitution().apply(ty) }

    fn occurs(&self, var: u32, ty: &Type) -> bool {
        let t = self.prune(ty);
        match t {
            Type::Var(v) => v == var,
            Type::Tuple(ts) => ts.iter().any(|x| self.occurs(var, x)),
            Type::Fn { params, ret } => params.iter().any(|p| self.occurs(var, p)) || self.occurs(var, &ret),
            _ => false,
        }
    }

    fn bind_var(&mut self, var: u32, ty: &Type, span: Span) -> Result<(), Diagnostic> {
        let ty = self.prune(ty);
        if ty == Type::Var(var) { return Ok(()); }
        if self.occurs(var, &ty) {
            return Err(Diagnostic::error(span, "infinite-type",
                format!("occurs check failed: infinite type involving {} ({} occurs in {})",
                    format_type(&Type::Var(var), &self.substitution()),
                    format_type(&Type::Var(var), &self.substitution()),
                    format_type(&ty, &self.substitution()))));
        }
        self.subst.insert(var, ty);
        Ok(())
    }

    fn unify(&mut self, a: &Type, b: &Type, span: Span) -> Result<(), Diagnostic> {
        let a = self.prune(a); let b = self.prune(b);
        match (&a, &b) {
            (Type::Var(v), t) => self.bind_var(*v, t, span),
            (t, Type::Var(v)) => self.bind_var(*v, t, span),
            (Type::Int, Type::Int) | (Type::Bool, Type::Bool) | (Type::Str, Type::Str) => Ok(()),
            (Type::Tuple(xs), Type::Tuple(ys)) => {
                if xs.len() != ys.len() {
                    return Err(Diagnostic::error(span, "type-mismatch",
                        format!("tuple arity mismatch: {} vs {}", xs.len(), ys.len())));
                }
                for (x, y) in xs.iter().zip(ys.iter()) { self.unify(x, y, span)?; }
                Ok(())
            }
            (Type::Fn { params: p1, ret: r1 }, Type::Fn { params: p2, ret: r2 }) => {
                if p1.len() != p2.len() {
                    return Err(Diagnostic::error(span, "arity-mismatch",
                        format!("function arity mismatch: {} vs {}", p1.len(), p2.len())));
                }
                for (x, y) in p1.iter().zip(p2.iter()) { self.unify(x, y, span)?; }
                self.unify(r1, r2, span)
            }
            _ => Err(Diagnostic::error(span, "type-mismatch",
                format!("expected {}, found {}",
                    format_type(&b, &self.substitution()),
                    format_type(&a, &self.substitution())))),
        }
    }

    fn free_vars_env(&self, env: &Env) -> HashSet<u32> {
        let mut out = HashSet::new();
        for (_, scheme) in env {
            let mut vs = Vec::new();
            collect_vars(&self.prune(&scheme.ty), &self.substitution(), &mut vs);
            for v in vs { if !scheme.quantified.contains(&v) { out.insert(v); } }
        }
        out
    }

    fn generalize(&self, env: &Env, ty: &Type) -> Scheme {
        let ty = self.prune(ty);
        let env_free = self.free_vars_env(env);
        let mut vs = Vec::new();
        collect_vars(&ty, &self.substitution(), &mut vs);
        let quantified = vs.into_iter().filter(|v| !env_free.contains(v)).collect();
        Scheme { quantified, ty }
    }

    fn instantiate(&mut self, scheme: &Scheme) -> Type {
        if scheme.quantified.is_empty() { return self.prune(&scheme.ty); }
        let mut map: HashMap<u32, u32> = HashMap::new();
        for q in &scheme.quantified { let f = match self.fresh() { Type::Var(v) => v, _ => unreachable!() }; map.insert(*q, f); }
        fn go(t: &Type, map: &HashMap<u32, u32>) -> Type {
            match t {
                Type::Var(v) => map.get(v).map(|nv| Type::Var(*nv)).unwrap_or_else(|| t.clone()),
                Type::Tuple(ts) => Type::Tuple(ts.iter().map(|x| go(x, map)).collect()),
                Type::Fn { params, ret } => Type::Fn {
                    params: params.iter().map(|p| go(p, map)).collect(), ret: Box::new(go(ret, map)) },
                other => other.clone(),
            }
        }
        go(&self.prune(&scheme.ty), &map)
    }

    fn lookup<'a>(env: &'a Env, name: &str) -> Option<&'a Scheme> {
        env.iter().rev().find(|(n, _)| n == name).map(|(_, s)| s)
    }

    fn expect_int(&mut self, ty: &Type, span: Span) -> Result<(), Diagnostic> { self.unify(ty, &Type::Int, span) }
    fn expect_bool(&mut self, ty: &Type, span: Span) -> Result<(), Diagnostic> { self.unify(ty, &Type::Bool, span) }

    fn synth(&mut self, expr: &Expr, env: &mut Env) -> Result<Type, Diagnostic> {
        match expr {
            Expr::Int { .. } => Ok(Type::Int),
            Expr::Bool { .. } => Ok(Type::Bool),
            Expr::Str { .. } => Ok(Type::Str),
            Expr::Var { span, name } => {
                match Self::lookup(env, name).cloned() {
                    Some(s) => Ok(self.instantiate(&s)),
                    None => Err(Diagnostic::error(*span, "unbound-variable", format!("unbound variable '{name}'"))),
                }
            }
            Expr::Tuple { elements, .. } => {
                let mut ts = Vec::new();
                for e in elements { ts.push(self.synth(e, env)?); }
                Ok(Type::Tuple(ts))
            }
            Expr::Unary { op, operand, .. } => {
                let t = self.synth(operand, env)?;
                match op {
                    UnaryOp::Negate => { self.expect_int(&t, operand.span())?; Ok(Type::Int) }
                    UnaryOp::Not => { self.expect_bool(&t, operand.span())?; Ok(Type::Bool) }
                }
            }
            Expr::Binary { span, op, left, right } => {
                let lt = self.synth(left, env)?;
                let rt = self.synth(right, env)?;
                match op {
                    BinOp::And | BinOp::Or => {
                        self.expect_bool(&lt, left.span())?;
                        self.expect_bool(&rt, right.span())?;
                        Ok(Type::Bool)
                    }
                    BinOp::Equal | BinOp::NotEqual => {
                        self.unify(&lt, &rt, *span)?;
                        Ok(Type::Bool)
                    }
                    BinOp::Less | BinOp::LessEqual | BinOp::Greater | BinOp::GreaterEqual => {
                        self.expect_int(&lt, left.span())?;
                        self.expect_int(&rt, right.span())?;
                        Ok(Type::Bool)
                    }
                    BinOp::Add | BinOp::Subtract | BinOp::Multiply | BinOp::Divide | BinOp::Modulo => {
                        self.expect_int(&lt, left.span())?;
                        self.expect_int(&rt, right.span())?;
                        Ok(Type::Int)
                    }
                }
            }
            Expr::If { span, cond, then_branch, else_branch } => {
                let ct = self.synth(cond, env)?;
                self.expect_bool(&ct, cond.span())?;
                let tt = self.synth(then_branch, env)?;
                let et = self.synth(else_branch, env)?;
                self.unify(&tt, &et, *span)?;
                Ok(self.prune(&tt))
            }
            Expr::Let { name, value, body, .. } => {
                let vt = self.synth(value, env)?;
                let scheme = self.generalize(env, &vt);
                env.push((name.clone(), scheme));
                let bt = self.synth(body, env);
                env.pop();
                Ok(bt?)
            }
            Expr::Fn { params, body, .. } => {
                let mut param_types = Vec::new();
                for p in params {
                    let f = self.fresh();
                    param_types.push(f.clone());
                    env.push((p.name.clone(), Scheme { quantified: vec![], ty: f }));
                }
                let bt = self.synth(body, env);
                for _ in params { env.pop(); }
                let bt = bt?;
                Ok(Type::Fn { params: param_types, ret: Box::new(bt) })
            }
            Expr::Call { span, func, args } => {
                let ft = self.synth(func, env)?;
                let ft = self.prune(&ft);
                match ft {
                    Type::Fn { params, ret } => {
                        if params.len() != args.len() {
                            return Err(Diagnostic::error(*span, "arity-mismatch",
                                format!("expected {} arguments, got {}", params.len(), args.len())));
                        }
                        for (arg, pt) in args.iter().zip(params.iter()) {
                            let at = self.synth(arg, env)?;
                            self.unify(&at, pt, arg.span())?;
                        }
                        Ok(self.prune(&ret))
                    }
                    Type::Var(_) => {
                        let mut fps = Vec::new();
                        for _ in args { fps.push(self.fresh()); }
                        let ret = self.fresh();
                        self.unify(&ft, &Type::Fn { params: fps.clone(), ret: Box::new(ret.clone()) }, *span)?;
                        for (arg, pt) in args.iter().zip(fps.iter()) {
                            let at = self.synth(arg, env)?;
                            self.unify(&at, pt, arg.span())?;
                        }
                        Ok(self.prune(&ret))
                    }
                    other => Err(Diagnostic::error(*span, "type-mismatch",
                        format!("expected a function, found {}", format_type(&other, &self.substitution())))),
                }
            }
        }
    }

    fn check_against(&mut self, expr: &Expr, env: &mut Env, expected: &Type) -> Result<Type, Diagnostic> {
        let expected = self.prune(expected);
        match expr {
            Expr::Fn { span, params, body } => {
                if let Type::Fn { params: eps, ret } = &expected {
                    if eps.len() != params.len() {
                        return Err(Diagnostic::error(*span, "arity-mismatch",
                            format!("expected {} parameters, got {}", eps.len(), params.len())));
                    }
                    for (p, pt) in params.iter().zip(eps.iter()) {
                        env.push((p.name.clone(), Scheme { quantified: vec![], ty: pt.clone() }));
                    }
                    let r = self.check_against(body, env, ret);
                    for _ in params { env.pop(); }
                    r?;
                    return Ok(self.prune(&expected));
                }
                let t = self.synth(expr, env)?;
                self.unify(&t, &expected, expr.span())?;
                Ok(self.prune(&expected))
            }
            Expr::If { cond, then_branch, else_branch, .. } => {
                let ct = self.synth(cond, env)?;
                self.expect_bool(&ct, cond.span())?;
                self.check_against(then_branch, env, &expected)?;
                self.check_against(else_branch, env, &expected)?;
                Ok(self.prune(&expected))
            }
            Expr::Let { name, value, body, .. } => {
                let vt = self.synth(value, env)?;
                let scheme = self.generalize(env, &vt);
                env.push((name.clone(), scheme));
                let r = self.check_against(body, env, &expected);
                env.pop();
                r?;
                Ok(self.prune(&expected))
            }
            Expr::Tuple { span, elements } => {
                if let Type::Tuple(ets) = &expected {
                    if ets.len() != elements.len() {
                        return Err(Diagnostic::error(*span, "arity-mismatch",
                            format!("expected {} tuple elements, got {}", ets.len(), elements.len())));
                    }
                    for (e, et) in elements.iter().zip(ets.iter()) { self.check_against(e, env, et)?; }
                    return Ok(self.prune(&expected));
                }
                let t = self.synth(expr, env)?;
                self.unify(&t, &expected, expr.span())?;
                Ok(self.prune(&expected))
            }
            _ => {
                let t = self.synth(expr, env)?;
                self.unify(&t, &expected, expr.span())?;
                Ok(self.prune(&expected))
            }
        }
    }
}

fn run_check(expr: &Expr, expected: Option<&Type>) -> Result<TypedProgram, Vec<Diagnostic>> {
    let resolutions = match resolve(expr) {
        Ok(t) => t,
        Err(ds) => return Err(ds),
    };
    let mut checker = Checker::new();
    let mut env: Env = Vec::new();
    let result = match expected {
        Some(e) => checker.check_against(expr, &mut env, e),
        None => checker.synth(expr, &mut env),
    };
    match result {
        Ok(ty) => {
            let ty = checker.prune(&ty);
            Ok(TypedProgram { ty, resolutions, substitutions: checker.substitution() })
        }
        Err(d) => Err(vec![d]),
    }
}

pub fn infer(expr: &Expr) -> Result<Type, Vec<Diagnostic>> {
    Ok(run_check(expr, None)?.ty)
}

pub fn check_with_expected(expr: &Expr, expected: &Type) -> Result<TypedProgram, Vec<Diagnostic>> {
    run_check(expr, Some(expected))
}

pub fn check(expr: &Expr) -> Result<TypedProgram, Vec<Diagnostic>> {
    run_check(expr, None)
}
