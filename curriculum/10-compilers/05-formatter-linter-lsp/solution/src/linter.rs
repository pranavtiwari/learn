use std::collections::HashMap;
use std::fmt;

use crate::ast::{BinOp, Block, Expr, ExprKind, Program, Stmt, StmtKind, UnaryOp};
use crate::parser::{parse, ParseError};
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
pub fn apply_edits(src: &str, edits: &[TextEdit]) -> Result<String, EditError> {
    let len = src.len();
    for edit in edits {
        if edit.span.start > edit.span.end || edit.span.end > len {
            return Err(EditError::OutOfBounds {
                span: edit.span,
                len,
            });
        }
        if !src.is_char_boundary(edit.span.start) || !src.is_char_boundary(edit.span.end) {
            return Err(EditError::InvalidCharBoundary { span: edit.span });
        }
    }

    let mut sorted: Vec<&TextEdit> = edits.iter().collect();
    sorted.sort_by_key(|e| (e.span.start, e.span.end));

    for pair in sorted.windows(2) {
        if pair[0].span.overlaps(&pair[1].span) {
            return Err(EditError::OverlappingEdits);
        }
    }

    let mut out = String::with_capacity(src.len());
    let mut cursor = 0usize;
    for edit in sorted {
        out.push_str(&src[cursor..edit.span.start]);
        out.push_str(&edit.replacement);
        cursor = edit.span.end;
    }
    out.push_str(&src[cursor..]);
    Ok(out)
}

fn is_pure(expr: &Expr) -> bool {
    match &expr.kind {
        ExprKind::Int(_) | ExprKind::Bool(_) | ExprKind::Var(_) => true,
        ExprKind::Paren(inner) | ExprKind::Unary { expr: inner, .. } => is_pure(inner),
        ExprKind::Binary { left, right, .. } => is_pure(left) && is_pure(right),
        ExprKind::Call { .. } => false,
    }
}

/// Expands a statement deletion span to include its whole line if nothing else sits on that line.
fn line_deletion_span(src: &str, span: Span) -> Span {
    let bytes = src.as_bytes();
    let mut line_start = span.start;
    while line_start > 0 && bytes[line_start - 1] != b'\n' {
        line_start -= 1;
    }
    let only_ws_before = src[line_start..span.start]
        .chars()
        .all(|c| c == ' ' || c == '\t');

    let mut line_end = span.end;
    while line_end < bytes.len() && bytes[line_end] != b'\n' && bytes[line_end] != b'\r' {
        line_end += 1;
    }
    let only_ws_after = src[span.end..line_end]
        .chars()
        .all(|c| c == ' ' || c == '\t');

    if only_ws_before && only_ws_after {
        let mut del_end = line_end;
        if del_end < bytes.len() && bytes[del_end] == b'\r' {
            del_end += 1;
        }
        if del_end < bytes.len() && bytes[del_end] == b'\n' {
            del_end += 1;
        }
        Span::new(line_start, del_end)
    } else {
        // Inline statement: trim trailing horizontal spaces if present.
        let mut del_end = span.end;
        while del_end < bytes.len() && (bytes[del_end] == b' ' || bytes[del_end] == b'\t') {
            del_end += 1;
        }
        Span::new(span.start, del_end)
    }
}

#[derive(Clone)]
struct LetEntry {
    name: String,
    name_span: Span,
    stmt_span: Span,
    value_pure: bool,
    used: bool,
}

#[derive(Clone, Copy)]
enum ExprContext {
    Top,
    Unary(UnaryOp),
    Binary { op: BinOp, is_right: bool },
}

struct Linter<'a> {
    src: &'a str,
    scopes: Vec<HashMap<String, LetEntry>>,
    diags: Vec<LintDiagnostic>,
}

impl<'a> Linter<'a> {
    fn new(src: &'a str) -> Self {
        Self {
            src,
            scopes: vec![HashMap::new()],
            diags: Vec::new(),
        }
    }

    fn push_scope(&mut self) {
        self.scopes.push(HashMap::new());
    }

    fn pop_scope(&mut self) {
        if let Some(scope) = self.scopes.pop() {
            for entry in scope.into_values() {
                self.emit_if_unused(entry);
            }
        }
    }

    fn emit_if_unused(&mut self, entry: LetEntry) {
        if entry.used || entry.name.starts_with('_') {
            return;
        }
        let edits = if entry.value_pure {
            vec![TextEdit::new(line_deletion_span(self.src, entry.stmt_span), "")]
        } else {
            Vec::new()
        };
        self.diags.push(LintDiagnostic {
            code: "unused-let".to_string(),
            message: format!("unused variable `{}`", entry.name),
            severity: Severity::Warning,
            span: entry.name_span,
            edits,
        });
    }

    fn mark_used(&mut self, name: &str) {
        for scope in self.scopes.iter_mut().rev() {
            if let Some(entry) = scope.get_mut(name) {
                entry.used = true;
                return;
            }
        }
    }

    fn stmt_always_returns(stmt: &Stmt) -> bool {
        match &stmt.kind {
            StmtKind::Return { .. } => true,
            StmtKind::Block(b) => Self::block_always_returns(b),
            StmtKind::If {
                then_block,
                else_block: Some(eb),
                ..
            } => Self::block_always_returns(then_block) && Self::block_always_returns(eb),
            _ => false,
        }
    }

    fn block_always_returns(block: &Block) -> bool {
        block.stmts.iter().any(Self::stmt_always_returns)
    }

    fn check_stmt_list(&mut self, stmts: &[Stmt]) {
        let mut terminated = false;
        let mut first_dead: Option<&Stmt> = None;
        let mut last_dead: Option<&Stmt> = None;

        for stmt in stmts {
            if terminated {
                if first_dead.is_none() {
                    first_dead = Some(stmt);
                }
                last_dead = Some(stmt);
                continue;
            }
            self.check_stmt(stmt);
            if Self::stmt_always_returns(stmt) {
                terminated = true;
            }
        }

        if let (Some(first), Some(last)) = (first_dead, last_dead) {
            let dead_span = Span::new(first.span.start, last.span.end);
            self.diags.push(LintDiagnostic {
                code: "unreachable-code".to_string(),
                message: "unreachable statement after return".to_string(),
                severity: Severity::Warning,
                span: dead_span,
                edits: vec![TextEdit::new(line_deletion_span(self.src, dead_span), "")],
            });
        }
    }

    fn check_block(&mut self, block: &Block) {
        self.push_scope();
        self.check_stmt_list(&block.stmts);
        self.pop_scope();
    }

    fn check_stmt(&mut self, stmt: &Stmt) {
        match &stmt.kind {
            StmtKind::Let {
                name,
                name_span,
                value,
                ..
            } => {
                self.check_expr(value, ExprContext::Top);
                let entry = LetEntry {
                    name: name.clone(),
                    name_span: *name_span,
                    stmt_span: stmt.span,
                    value_pure: is_pure(value),
                    used: false,
                };
                if let Some(prev) = self
                    .scopes
                    .last_mut()
                    .and_then(|s| s.insert(name.clone(), entry))
                {
                    self.emit_if_unused(prev);
                }
            }
            StmtKind::Fn { body, .. } => {
                // Function scope is isolated from outer local let-bindings for unused-let checks.
                self.check_block(body);
            }
            StmtKind::Return { value } => {
                if let Some(v) = value {
                    self.check_expr(v, ExprContext::Top);
                }
            }
            StmtKind::If {
                cond,
                then_block,
                else_block,
            } => {
                self.check_expr(cond, ExprContext::Top);
                self.check_block(then_block);
                if let Some(eb) = else_block {
                    self.check_block(eb);
                }
            }
            StmtKind::Expr(e) => {
                self.check_expr(e, ExprContext::Top);
            }
            StmtKind::Block(b) => {
                self.check_block(b);
            }
        }
    }

    fn check_expr(&mut self, expr: &Expr, ctx: ExprContext) {
        match &expr.kind {
            ExprKind::Int(_) | ExprKind::Bool(_) => {}
            ExprKind::Var(name) => {
                self.mark_used(name);
            }
            ExprKind::Paren(inner) => {
                if self.is_paren_redundant(inner, ctx) {
                    let open_end = if self.src[expr.span.start + 1..inner.span.start]
                        .chars()
                        .all(|c| c == ' ' || c == '\t')
                    {
                        inner.span.start
                    } else {
                        expr.span.start + 1
                    };
                    let close_start = if self.src[inner.span.end..expr.span.end - 1]
                        .chars()
                        .all(|c| c == ' ' || c == '\t')
                    {
                        inner.span.end
                    } else {
                        expr.span.end - 1
                    };
                    self.diags.push(LintDiagnostic {
                        code: "redundant-parens".to_string(),
                        message: "unnecessary parentheses".to_string(),
                        severity: Severity::Warning,
                        span: expr.span,
                        edits: vec![
                            TextEdit::new(Span::new(expr.span.start, open_end), ""),
                            TextEdit::new(Span::new(close_start, expr.span.end), ""),
                        ],
                    });
                }
                self.check_expr(inner, ExprContext::Top);
            }
            ExprKind::Unary { op, expr: inner } => {
                if let Some(target) = Self::unwrap_same_unary(*op, inner) {
                    self.diags.push(LintDiagnostic {
                        code: "double-negation".to_string(),
                        message: format!("redundant double `{}` operator", op.as_str()),
                        severity: Severity::Warning,
                        span: expr.span,
                        edits: vec![
                            TextEdit::new(Span::new(expr.span.start, target.span.start), ""),
                            TextEdit::new(Span::new(target.span.end, expr.span.end), ""),
                        ],
                    });
                }
                self.check_expr(inner, ExprContext::Unary(*op));
            }
            ExprKind::Binary { op, left, right } => {
                self.check_identity_binary(expr.span, *op, left, right);
                self.check_expr(
                    left,
                    ExprContext::Binary {
                        op: *op,
                        is_right: false,
                    },
                );
                self.check_expr(
                    right,
                    ExprContext::Binary {
                        op: *op,
                        is_right: true,
                    },
                );
            }
            ExprKind::Call { args, .. } => {
                for arg in args {
                    self.check_expr(arg, ExprContext::Top);
                }
            }
        }
    }

    fn unwrap_same_unary(outer_op: UnaryOp, expr: &Expr) -> Option<&Expr> {
        match &expr.kind {
            ExprKind::Unary { op, expr: inner } if *op == outer_op => Some(inner),
            ExprKind::Paren(p) => match &p.kind {
                ExprKind::Unary { op, expr: inner } if *op == outer_op => Some(inner),
                _ => None,
            },
            _ => None,
        }
    }

    fn is_paren_redundant(&self, inner: &Expr, ctx: ExprContext) -> bool {
        match ctx {
            ExprContext::Top => true,
            ExprContext::Unary(outer_op) => match &inner.kind {
                ExprKind::Int(_)
                | ExprKind::Bool(_)
                | ExprKind::Var(_)
                | ExprKind::Call { .. }
                | ExprKind::Paren(_) => true,
                ExprKind::Unary { op, .. } => *op != outer_op,
                ExprKind::Binary { .. } => false,
            },
            ExprContext::Binary {
                op: parent_op,
                is_right,
            } => match &inner.kind {
                ExprKind::Int(_)
                | ExprKind::Bool(_)
                | ExprKind::Var(_)
                | ExprKind::Call { .. }
                | ExprKind::Paren(_) => true,
                ExprKind::Unary { .. } => !(is_right && parent_op == BinOp::Sub),
                ExprKind::Binary { op: child_op, .. } => {
                    let cp = child_op.precedence();
                    let pp = parent_op.precedence();
                    cp > pp || (cp == pp && !is_right)
                }
            },
        }
    }

    fn check_identity_binary(&mut self, span: Span, op: BinOp, left: &Expr, right: &Expr) {
        let is_int = |e: &Expr, v: i64| matches!(e.kind, ExprKind::Int(n) if n == v);
        let is_bool = |e: &Expr, v: bool| matches!(e.kind, ExprKind::Bool(b) if b == v);

        // Multiplicative annihilation with 0 (only when other side is pure).
        if op == BinOp::Mul && ((is_int(right, 0) && is_pure(left)) || (is_int(left, 0) && is_pure(right))) {
            self.diags.push(LintDiagnostic {
                code: "identity-arithmetic".to_string(),
                message: "multiplying by 0 always evaluates to 0".to_string(),
                severity: Severity::Warning,
                span,
                edits: vec![TextEdit::new(span, "0")],
            });
            return;
        }

        let drop_right = match op {
            BinOp::Add | BinOp::Sub => is_int(right, 0),
            BinOp::Mul | BinOp::Div => is_int(right, 1),
            BinOp::And => is_bool(right, true),
            BinOp::Or => is_bool(right, false),
            _ => false,
        };
        if drop_right {
            self.diags.push(LintDiagnostic {
                code: "identity-arithmetic".to_string(),
                message: format!("redundant identity operation with `{}`", op.as_str()),
                severity: Severity::Warning,
                span,
                edits: vec![TextEdit::new(Span::new(left.span.end, span.end), "")],
            });
            return;
        }

        let drop_left = match op {
            BinOp::Add => is_int(left, 0),
            BinOp::Mul => is_int(left, 1),
            BinOp::And => is_bool(left, true),
            BinOp::Or => is_bool(left, false),
            _ => false,
        };
        if drop_left {
            self.diags.push(LintDiagnostic {
                code: "identity-arithmetic".to_string(),
                message: format!("redundant identity operation with `{}`", op.as_str()),
                severity: Severity::Warning,
                span,
                edits: vec![TextEdit::new(Span::new(span.start, right.span.start), "")],
            });
        }
    }
}

fn rule_priority(code: &str) -> u8 {
    match code {
        "unreachable-code" => 0,
        "unused-let" => 1,
        "double-negation" => 2,
        "identity-arithmetic" => 3,
        "redundant-parens" => 4,
        _ => 5,
    }
}

/// Runs all AST lint rules on an already-parsed `Program`, returning diagnostics whose
/// `TextEdit`s are mutually non-overlapping across the entire diagnostic list.
pub fn lint_program(src: &str, program: &Program) -> Vec<LintDiagnostic> {
    let mut linter = Linter::new(src);
    linter.check_stmt_list(&program.stmts);
    linter.pop_scope();

    let mut diags = linter.diags;
    // Resolve edit overlaps in priority order (structural deletions supersede inner expr edits).
    let mut order: Vec<usize> = (0..diags.len()).collect();
    order.sort_by_key(|&idx| {
        let d = &diags[idx];
        (
            rule_priority(&d.code),
            d.span.start,
            std::cmp::Reverse(d.span.len()),
        )
    });

    let mut accepted_spans: Vec<Span> = Vec::new();
    for idx in order {
        let edits = &diags[idx].edits;
        if edits.is_empty() {
            continue;
        }
        let mut self_ok = true;
        for i in 0..edits.len() {
            for j in (i + 1)..edits.len() {
                if edits[i].span.overlaps(&edits[j].span) {
                    self_ok = false;
                }
            }
        }
        let overlaps_existing = edits
            .iter()
            .any(|e| accepted_spans.iter().any(|s| s.overlaps(&e.span)));

        if self_ok && !overlaps_existing {
            for e in edits {
                accepted_spans.push(e.span);
            }
        } else {
            diags[idx].edits.clear();
        }
    }

    diags.sort_by(|a, b| {
        a.span
            .start
            .cmp(&b.span.start)
            .then(a.span.end.cmp(&b.span.end))
            .then(a.code.cmp(&b.code))
    });
    diags
}

/// Parses and lints `src`, returning all lint diagnostics with non-overlapping autofix `TextEdit`s.
pub fn lint(src: &str) -> Result<Vec<LintDiagnostic>, Vec<ParseError>> {
    let program = parse(src)?;
    Ok(lint_program(src, &program))
}

/// Repeatedly runs `lint` and applies autofix edits until no autofix edits remain (bounded).
pub fn fix(src: &str) -> Result<String, Vec<ParseError>> {
    let mut current = src.to_string();
    for _ in 0..8 {
        let diags = lint(&current)?;
        let edits: Vec<TextEdit> = diags.into_iter().flat_map(|d| d.edits).collect();
        if edits.is_empty() {
            break;
        }
        current = apply_edits(&current, &edits).expect("lint guarantees non-overlapping edits");
    }
    Ok(current)
}
