use crate::ast::{Block, Comment, Expr, ExprKind, Program, Stmt, StmtKind};
use crate::parser::{parse, ParseError};
use crate::span::LineIndex;

/// Wadler-Lindig pretty-printing document algebra.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Doc {
    Nil,
    Text(String),
    /// Space `" "` when flattened; newline + indent when broken.
    Line,
    /// Empty `""` when flattened; newline + indent when broken.
    SoftLine,
    /// Always emits newline + indent and forces enclosing `Group` to break.
    HardLine,
    Concat(Vec<Doc>),
    Nest(usize, Box<Doc>),
    Group(Box<Doc>),
}

impl Doc {
    pub fn nil() -> Self {
        Doc::Nil
    }

    pub fn text(s: impl Into<String>) -> Self {
        Doc::Text(s.into())
    }

    pub fn line() -> Self {
        Doc::Line
    }

    pub fn softline() -> Self {
        Doc::SoftLine
    }

    pub fn hardline() -> Self {
        Doc::HardLine
    }

    pub fn concat(docs: Vec<Doc>) -> Self {
        Doc::Concat(docs)
    }

    pub fn nest(indent: usize, doc: Doc) -> Self {
        Doc::Nest(indent, Box::new(doc))
    }

    pub fn group(doc: Doc) -> Self {
        Doc::Group(Box::new(doc))
    }

    pub fn join(sep: Doc, items: Vec<Doc>) -> Self {
        let mut out = Vec::with_capacity(items.len() * 2);
        for (idx, item) in items.into_iter().enumerate() {
            if idx > 0 {
                out.push(sep.clone());
            }
            out.push(item);
        }
        Doc::Concat(out)
    }

    /// Renders this `Doc` within `max_width` columns using Wadler-Lindig layout.
    pub fn render(&self, max_width: usize) -> String {
        #[derive(Clone, Copy, PartialEq, Eq)]
        enum Mode {
            Flat,
            Break,
        }

        fn fits(mut remaining: isize, mut probe: Vec<(usize, Mode, &Doc)>) -> bool {
            while let Some((indent, mode, doc)) = probe.pop() {
                if remaining < 0 {
                    return false;
                }
                match doc {
                    Doc::Nil => {}
                    Doc::Text(s) => {
                        remaining -= s.chars().count() as isize;
                        if remaining < 0 {
                            return false;
                        }
                    }
                    Doc::Line => match mode {
                        Mode::Flat => {
                            remaining -= 1;
                            if remaining < 0 {
                                return false;
                            }
                        }
                        Mode::Break => return true,
                    },
                    Doc::SoftLine => match mode {
                        Mode::Flat => {}
                        Mode::Break => return true,
                    },
                    Doc::HardLine => match mode {
                        Mode::Flat => return false,
                        Mode::Break => return true,
                    },
                    Doc::Concat(items) => {
                        for d in items.iter().rev() {
                            probe.push((indent, mode, d));
                        }
                    }
                    Doc::Nest(n, inner) => {
                        probe.push((indent + n, mode, inner));
                    }
                    Doc::Group(inner) => {
                        probe.push((indent, mode, inner));
                    }
                }
            }
            remaining >= 0
        }

        let mut out = String::new();
        let mut col: usize = 0;
        let mut pending_indent: usize = 0;
        let mut stack: Vec<(usize, Mode, &Doc)> = vec![(0, Mode::Break, self)];

        while let Some((indent, mode, doc)) = stack.pop() {
            match doc {
                Doc::Nil => {}
                Doc::Text(s) => {
                    if !s.is_empty() {
                        if pending_indent > 0 {
                            for _ in 0..pending_indent {
                                out.push(' ');
                            }
                            pending_indent = 0;
                        }
                        out.push_str(s);
                        col += s.chars().count();
                    }
                }
                Doc::Line => match mode {
                    Mode::Flat => {
                        if pending_indent > 0 {
                            for _ in 0..pending_indent {
                                out.push(' ');
                            }
                            pending_indent = 0;
                        }
                        out.push(' ');
                        col += 1;
                    }
                    Mode::Break => {
                        out.push('\n');
                        pending_indent = indent;
                        col = indent;
                    }
                },
                Doc::SoftLine => match mode {
                    Mode::Flat => {}
                    Mode::Break => {
                        out.push('\n');
                        pending_indent = indent;
                        col = indent;
                    }
                },
                Doc::HardLine => {
                    out.push('\n');
                    pending_indent = indent;
                    col = indent;
                }
                Doc::Concat(items) => {
                    for d in items.iter().rev() {
                        stack.push((indent, mode, d));
                    }
                }
                Doc::Nest(n, inner) => {
                    stack.push((indent + n, mode, inner));
                }
                Doc::Group(inner) => {
                    let remaining = max_width as isize - col as isize;
                    let mut probe = Vec::with_capacity(stack.len() + 1);
                    probe.extend_from_slice(&stack);
                    probe.push((indent, Mode::Flat, inner));
                    let chosen = if fits(remaining, probe) {
                        Mode::Flat
                    } else {
                        Mode::Break
                    };
                    stack.push((indent, chosen, inner));
                }
            }
        }

        out
    }
}

struct Formatter<'a> {
    comments: &'a [Comment],
    cursor: usize,
    line_index: LineIndex,
}

impl<'a> Formatter<'a> {
    fn new(comments: &'a [Comment], src: &str) -> Self {
        Self {
            comments,
            cursor: 0,
            line_index: LineIndex::new(src),
        }
    }

    fn take_comments_before(&mut self, offset: usize) -> Vec<&'a Comment> {
        let mut res = Vec::new();
        while self.cursor < self.comments.len() && self.comments[self.cursor].span.end <= offset {
            res.push(&self.comments[self.cursor]);
            self.cursor += 1;
        }
        res
    }

    fn take_trailing_comment_on_line(&mut self, byte_offset: usize) -> Option<&'a Comment> {
        let target_line = self.line_index.line_of(byte_offset);
        if let Some(c) = self.comments.get(self.cursor) {
            if self.line_index.line_of(c.span.start) == target_line {
                self.cursor += 1;
                return Some(c);
            }
        }
        None
    }

    fn format_program(&mut self, program: &Program) -> Doc {
        let mut parts: Vec<Doc> = Vec::new();

        for (idx, stmt) in program.stmts.iter().enumerate() {
            if idx > 0 {
                parts.push(Doc::hardline());
                let prev_is_fn = matches!(program.stmts[idx - 1].kind, StmtKind::Fn { .. });
                let cur_is_fn = matches!(stmt.kind, StmtKind::Fn { .. });
                if prev_is_fn || cur_is_fn {
                    parts.push(Doc::hardline());
                }
            }
            for c in self.take_comments_before(stmt.span.start) {
                parts.push(Doc::text(c.text.clone()));
                parts.push(Doc::hardline());
            }
            parts.push(self.format_stmt(stmt));
        }

        // Trailing comments at EOF
        while self.cursor < self.comments.len() {
            let c = &self.comments[self.cursor];
            self.cursor += 1;
            if !parts.is_empty() {
                parts.push(Doc::hardline());
            }
            parts.push(Doc::text(c.text.clone()));
        }

        if parts.is_empty() {
            Doc::nil()
        } else {
            parts.push(Doc::hardline());
            Doc::concat(parts)
        }
    }

    fn format_stmt(&mut self, stmt: &Stmt) -> Doc {
        let mut body = match &stmt.kind {
            StmtKind::Let {
                name, ty, value, ..
            } => {
                let prefix = match ty {
                    Some(t) => format!("let {name}: {t} ="),
                    None => format!("let {name} ="),
                };
                let val_doc = self.format_expr(value);
                Doc::group(Doc::concat(vec![
                    Doc::text(prefix),
                    Doc::nest(2, Doc::concat(vec![Doc::line(), val_doc])),
                    Doc::text(";"),
                ]))
            }
            StmtKind::Fn {
                name,
                params,
                ret_ty,
                body,
                ..
            } => {
                let param_docs: Vec<Doc> = params
                    .iter()
                    .map(|p| match &p.ty {
                        Some(t) => Doc::text(format!("{}: {}", p.name, t)),
                        None => Doc::text(p.name.clone()),
                    })
                    .collect();
                let sig_params = if param_docs.is_empty() {
                    Doc::text("()")
                } else {
                    Doc::group(Doc::concat(vec![
                        Doc::text("("),
                        Doc::nest(
                            2,
                            Doc::concat(vec![
                                Doc::softline(),
                                Doc::join(Doc::concat(vec![Doc::text(","), Doc::line()]), param_docs),
                            ]),
                        ),
                        Doc::softline(),
                        Doc::text(")"),
                    ]))
                };
                let ret_doc = match ret_ty {
                    Some(t) => Doc::text(format!(" -> {t} ")),
                    None => Doc::text(" "),
                };
                let block_doc = self.format_block(body);
                Doc::concat(vec![
                    Doc::text(format!("fn {name}")),
                    sig_params,
                    ret_doc,
                    block_doc,
                ])
            }
            StmtKind::Return { value } => match value {
                None => Doc::text("return;"),
                Some(v) => {
                    let val_doc = self.format_expr(v);
                    Doc::group(Doc::concat(vec![
                        Doc::text("return"),
                        Doc::nest(2, Doc::concat(vec![Doc::line(), val_doc])),
                        Doc::text(";"),
                    ]))
                }
            },
            StmtKind::If {
                cond,
                then_block,
                else_block,
            } => {
                let cond_doc = self.format_expr(cond);
                let then_doc = self.format_block(then_block);
                let mut parts = vec![
                    Doc::text("if "),
                    cond_doc,
                    Doc::text(" "),
                    then_doc,
                ];
                if let Some(eb) = else_block {
                    parts.push(Doc::text(" else "));
                    parts.push(self.format_block(eb));
                }
                Doc::concat(parts)
            }
            StmtKind::Expr(e) => Doc::concat(vec![self.format_expr(e), Doc::text(";")]),
            StmtKind::Block(b) => self.format_block(b),
        };

        if let Some(trailing) =
            self.take_trailing_comment_on_line(stmt.span.end.saturating_sub(1))
        {
            body = Doc::concat(vec![body, Doc::text(" "), Doc::text(trailing.text.clone())]);
        }
        body
    }

    fn format_block(&mut self, block: &Block) -> Doc {
        let pre_brace = self.take_comments_before(block.open_brace.start);
        let open_trailing = self
            .comments
            .get(self.cursor)
            .filter(|c| {
                c.span.start >= block.open_brace.end
                    && c.span.end <= block.close_brace.start
                    && self.line_index.line_of(c.span.start)
                        == self.line_index.line_of(block.open_brace.start)
            })
            .map(|c| {
                self.cursor += 1;
                c
            });

        let has_inner_comments = self
            .comments
            .get(self.cursor)
            .map(|c| c.span.start >= block.open_brace.end && c.span.end <= block.close_brace.start)
            .unwrap_or(false);

        let mut prefix = Vec::new();
        for c in pre_brace {
            prefix.push(Doc::hardline());
            prefix.push(Doc::text(c.text.clone()));
            prefix.push(Doc::hardline());
        }

        if block.stmts.is_empty() && open_trailing.is_none() && !has_inner_comments {
            prefix.push(Doc::text("{}"));
            return if prefix.len() == 1 {
                prefix.pop().unwrap()
            } else {
                Doc::concat(prefix)
            };
        }

        let mut inner: Vec<Doc> = Vec::new();
        for stmt in &block.stmts {
            for c in self.take_comments_before(stmt.span.start) {
                inner.push(Doc::hardline());
                inner.push(Doc::text(c.text.clone()));
            }
            inner.push(Doc::hardline());
            inner.push(self.format_stmt(stmt));
        }

        for c in self.take_comments_before(block.close_brace.start) {
            inner.push(Doc::hardline());
            inner.push(Doc::text(c.text.clone()));
        }

        let open_doc = match open_trailing {
            Some(c) => Doc::text(format!("{{ {}", c.text)),
            None => Doc::text("{"),
        };

        prefix.push(open_doc);
        prefix.push(Doc::nest(2, Doc::concat(inner)));
        prefix.push(Doc::hardline());
        prefix.push(Doc::text("}"));
        Doc::concat(prefix)
    }

    fn format_expr(&mut self, expr: &Expr) -> Doc {
        let mut leading = Vec::new();
        for c in self.take_comments_before(expr.span.start) {
            leading.push(Doc::text(c.text.clone()));
            leading.push(Doc::hardline());
        }

        let core = match &expr.kind {
            ExprKind::Int(n) => Doc::text(n.to_string()),
            ExprKind::Bool(b) => Doc::text(if *b { "true" } else { "false" }),
            ExprKind::Var(name) => Doc::text(name.clone()),
            ExprKind::Paren(inner) => {
                let inner_doc = self.format_expr(inner);
                Doc::group(Doc::concat(vec![
                    Doc::text("("),
                    Doc::nest(2, Doc::concat(vec![Doc::softline(), inner_doc])),
                    Doc::softline(),
                    Doc::text(")"),
                ]))
            }
            ExprKind::Unary { op, expr: inner } => {
                let inner_doc = self.format_expr(inner);
                Doc::concat(vec![Doc::text(op.as_str()), inner_doc])
            }
            ExprKind::Binary { op, left, right } => {
                let left_doc = self.format_expr(left);
                let right_doc = self.format_expr(right);
                Doc::group(Doc::concat(vec![
                    left_doc,
                    Doc::nest(
                        2,
                        Doc::concat(vec![
                            Doc::line(),
                            Doc::text(op.as_str()),
                            Doc::text(" "),
                            right_doc,
                        ]),
                    ),
                ]))
            }
            ExprKind::Call { callee, args, .. } => {
                if args.is_empty() {
                    Doc::text(format!("{callee}()"))
                } else {
                    let arg_docs: Vec<Doc> = args.iter().map(|a| self.format_expr(a)).collect();
                    Doc::group(Doc::concat(vec![
                        Doc::text(format!("{callee}(")),
                        Doc::nest(
                            2,
                            Doc::concat(vec![
                                Doc::softline(),
                                Doc::join(
                                    Doc::concat(vec![Doc::text(","), Doc::line()]),
                                    arg_docs,
                                ),
                            ]),
                        ),
                        Doc::softline(),
                        Doc::text(")"),
                    ]))
                }
            }
        };

        if leading.is_empty() {
            core
        } else {
            leading.push(core);
            Doc::concat(leading)
        }
    }
}

/// Formats `src` cleanly within `max_width` columns, preserving comments idempotently.
pub fn format(src: &str, max_width: usize) -> Result<String, Vec<ParseError>> {
    let program = parse(src)?;
    let mut fmt = Formatter::new(&program.comments, src);
    let doc = fmt.format_program(&program);
    Ok(doc.render(max_width))
}
