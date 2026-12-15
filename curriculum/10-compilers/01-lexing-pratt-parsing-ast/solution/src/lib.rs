//! A tiny language: lexer, Pratt parser, AST, pretty-printer, and
//! tree-walk evaluator. Std-only.
//!
//! Spans use byte offsets (`start` inclusive, `end` exclusive).
//! `line` is 1-based and `col` is 1-based counting *bytes* from the
//! start of the line (so for ASCII input it equals the character
//! column; for multi-byte UTF-8 it counts bytes, not chars).

use std::cell::RefCell;
use std::collections::HashMap;
use std::fmt;
use std::rc::Rc;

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

/// Tokenize `src`. On any error, returns *all* collected lex errors
/// (bad characters are skipped and lexing continues; an unterminated
/// string produces one error at the string's start and lexing resumes
/// at the newline/EOF; an overflowing integer literal is an error
/// whose message contains "overflow"). `//` line comments are skipped.
pub fn tokenize(src: &str) -> Result<Vec<Token>, Vec<LexError>> {
    let mut lexer = Lexer {
        src,
        pos: 0,
        line: 1,
        line_start: 0,
    };
    lexer.run()
}

struct Lexer<'a> {
    src: &'a str,
    pos: usize,
    line: usize,
    line_start: usize,
}

impl<'a> Lexer<'a> {
    fn col(&self) -> usize {
        self.pos - self.line_start + 1
    }
    fn cur(&self) -> Option<char> {
        self.src.get(self.pos..)?.chars().next()
    }
    fn second(&self) -> Option<char> {
        let c = self.cur()?;
        self.src.get(self.pos + c.len_utf8()..)?.chars().next()
    }
    fn span(&self, start: usize, line: usize, col: usize) -> Span {
        Span {
            start,
            end: self.pos,
            line,
            col,
        }
    }
    fn bump(&mut self) -> Option<char> {
        let c = self.cur()?;
        self.pos += c.len_utf8();
        Some(c)
    }

    fn run(&mut self) -> Result<Vec<Token>, Vec<LexError>> {
        let mut tokens = Vec::new();
        let mut errors: Vec<LexError> = Vec::new();
        loop {
            self.skip_trivia();
            let Some(c) = self.cur() else { break };
            let start = self.pos;
            let line = self.line;
            let col = self.col();
            match c {
                _ if c.is_ascii_alphabetic() || c == '_' => {
                    while let Some(ch) = self.cur() {
                        if ch.is_ascii_alphanumeric() || ch == '_' {
                            self.bump();
                        } else {
                            break;
                        }
                    }
                    let text = &self.src[start..self.pos];
                    let kind = match text {
                        "let" => TokenKind::Let,
                        "fn" => TokenKind::Fn,
                        "return" => TokenKind::Return,
                        "if" => TokenKind::If,
                        "else" => TokenKind::Else,
                        "while" => TokenKind::While,
                        "true" => TokenKind::True,
                        "false" => TokenKind::False,
                        _ => TokenKind::Ident(text.to_string()),
                    };
                    tokens.push(Token {
                        kind,
                        span: self.span(start, line, col),
                    });
                }
                _ if c.is_ascii_digit() => {
                    while let Some(ch) = self.cur() {
                        if ch.is_ascii_digit() {
                            self.bump();
                        } else {
                            break;
                        }
                    }
                    let text = &self.src[start..self.pos];
                    match text.parse::<i64>() {
                        Ok(v) => tokens.push(Token {
                            kind: TokenKind::Int(v),
                            span: self.span(start, line, col),
                        }),
                        Err(_) => errors.push(LexError {
                            span: self.span(start, line, col),
                            message: format!("integer overflow: '{}' does not fit in i64", text),
                        }),
                    }
                }
                '"' => {
                    self.bump(); // opening quote
                    let mut value = String::new();
                    let mut closed = false;
                    loop {
                        match self.cur() {
                            None | Some('\n') => {
                                errors.push(LexError {
                                    span: self.span(start, line, col),
                                    message: "unterminated string literal".to_string(),
                                });
                                break;
                            }
                            Some('"') => {
                                self.bump();
                                closed = true;
                                break;
                            }
                            Some('\\') => {
                                let esc_start = self.pos;
                                let esc_line = self.line;
                                let esc_col = self.col();
                                self.bump();
                                match self.cur() {
                                    Some('"') => {
                                        self.bump();
                                        value.push('"');
                                    }
                                    Some('\\') => {
                                        self.bump();
                                        value.push('\\');
                                    }
                                    Some('n') => {
                                        self.bump();
                                        value.push('\n');
                                    }
                                    Some('t') => {
                                        self.bump();
                                        value.push('\t');
                                    }
                                    Some('r') => {
                                        self.bump();
                                        value.push('\r');
                                    }
                                    Some(other) => {
                                        self.bump();
                                        errors.push(LexError {
                                            span: self.span(esc_start, esc_line, esc_col),
                                            message: format!(
                                                "invalid escape sequence '\\{}'",
                                                other
                                            ),
                                        });
                                        value.push(other);
                                    }
                                    None => {
                                        errors.push(LexError {
                                            span: self.span(start, line, col),
                                            message: "unterminated string literal".to_string(),
                                        });
                                        break;
                                    }
                                }
                            }
                            Some(ch) => {
                                self.bump();
                                value.push(ch);
                            }
                        }
                    }
                    if closed {
                        tokens.push(Token {
                            kind: TokenKind::Str(value),
                            span: self.span(start, line, col),
                        });
                    }
                }
                _ => {
                    let kind = self.operator(c);
                    match kind {
                        Some(k) => tokens.push(Token {
                            kind: k,
                            span: self.span(start, line, col),
                        }),
                        None => {
                            self.bump();
                            errors.push(LexError {
                                span: self.span(start, line, col),
                                message: format!("unexpected character '{}'", c),
                            });
                        }
                    }
                }
            }
        }
        if errors.is_empty() {
            Ok(tokens)
        } else {
            Err(errors)
        }
    }

    fn operator(&mut self, c: char) -> Option<TokenKind> {
        match c {
            '=' => {
                self.bump();
                if self.cur() == Some('=') {
                    self.bump();
                    Some(TokenKind::EqEq)
                } else {
                    Some(TokenKind::Assign)
                }
            }
            '!' => {
                self.bump();
                if self.cur() == Some('=') {
                    self.bump();
                    Some(TokenKind::NotEq)
                } else {
                    Some(TokenKind::Bang)
                }
            }
            '<' => {
                self.bump();
                if self.cur() == Some('=') {
                    self.bump();
                    Some(TokenKind::LtEq)
                } else {
                    Some(TokenKind::Lt)
                }
            }
            '>' => {
                self.bump();
                if self.cur() == Some('=') {
                    self.bump();
                    Some(TokenKind::GtEq)
                } else {
                    Some(TokenKind::Gt)
                }
            }
            '&' => {
                if self.second() == Some('&') {
                    self.bump();
                    self.bump();
                    Some(TokenKind::AndAnd)
                } else {
                    None
                }
            }
            '|' => {
                if self.second() == Some('|') {
                    self.bump();
                    self.bump();
                    Some(TokenKind::OrOr)
                } else {
                    None
                }
            }
            '+' => {
                self.bump();
                Some(TokenKind::Plus)
            }
            '-' => {
                self.bump();
                Some(TokenKind::Minus)
            }
            '*' => {
                self.bump();
                Some(TokenKind::Star)
            }
            '/' => {
                self.bump();
                Some(TokenKind::Slash)
            }
            '%' => {
                self.bump();
                Some(TokenKind::Percent)
            }
            '(' => {
                self.bump();
                Some(TokenKind::LParen)
            }
            ')' => {
                self.bump();
                Some(TokenKind::RParen)
            }
            '{' => {
                self.bump();
                Some(TokenKind::LBrace)
            }
            '}' => {
                self.bump();
                Some(TokenKind::RBrace)
            }
            ';' => {
                self.bump();
                Some(TokenKind::Semicolon)
            }
            ',' => {
                self.bump();
                Some(TokenKind::Comma)
            }
            _ => None,
        }
    }

    fn skip_trivia(&mut self) {
        loop {
            match self.cur() {
                Some(' ') | Some('\t') | Some('\r') => {
                    self.bump();
                }
                Some('\n') => {
                    self.bump();
                    self.line += 1;
                    self.line_start = self.pos;
                }
                Some('/') if self.second() == Some('/') => {
                    while let Some(ch) = self.cur() {
                        if ch == '\n' {
                            break;
                        }
                        self.bump();
                    }
                }
                _ => break,
            }
        }
    }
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

/// Parse a whole program. Lex errors are returned as parse errors.
/// On statement errors the parser synchronizes (skips to the next
/// `;`, consuming it, or to `}`/EOF) and keeps going, so multiple
/// independent errors are collected; any error yields `Err(vec)`.
pub fn parse_program(src: &str) -> Result<Program, Vec<ParseError>> {
    let tokens = match tokenize(src) {
        Ok(t) => t,
        Err(errors) => {
            return Err(errors
                .into_iter()
                .map(|e| ParseError {
                    span: e.span,
                    message: e.message,
                })
                .collect())
        }
    };
    let eof_span = match tokens.last() {
        Some(t) => Span {
            start: t.span.end,
            end: t.span.end,
            line: t.span.line,
            col: t.span.col + (t.span.end - t.span.start),
        },
        None => Span {
            start: 0,
            end: 0,
            line: 1,
            col: 1,
        },
    };
    let mut parser = Parser {
        tokens,
        pos: 0,
        errors: Vec::new(),
        eof_span,
    };
    let mut statements = Vec::new();
    while parser.peek().is_some() {
        if let Some(stmt) = parser.parse_stmt_recovering() {
            statements.push(stmt);
        }
    }
    if parser.errors.is_empty() {
        Ok(Program { statements })
    } else {
        Err(parser.errors)
    }
}

// Binding powers (higher binds tighter). Assignment is right-associative
// and lowest; call is postfix and highest among infix forms.
const BP_ASSIGN: u8 = 1;
const BP_OR: u8 = 2;
const BP_AND: u8 = 3;
const BP_EQ: u8 = 4;
const BP_CMP: u8 = 5;
const BP_TERM: u8 = 6;
const BP_FACTOR: u8 = 7;
const BP_UNARY: u8 = 8;
const BP_CALL: u8 = 9;

struct Parser {
    tokens: Vec<Token>,
    pos: usize,
    errors: Vec<ParseError>,
    eof_span: Span,
}

impl Parser {
    fn peek(&self) -> Option<&Token> {
        self.tokens.get(self.pos)
    }
    fn peek_is(&self, f: impl Fn(&TokenKind) -> bool) -> bool {
        matches!(self.peek(), Some(t) if f(&t.kind))
    }
    fn at_eof(&self) -> bool {
        self.pos >= self.tokens.len()
    }
    fn advance(&mut self) -> Option<Token> {
        let t = self.tokens.get(self.pos).cloned();
        if t.is_some() {
            self.pos += 1;
        }
        t
    }
    fn cur_span(&self) -> Span {
        self.peek().map(|t| t.span).unwrap_or(self.eof_span)
    }
    fn error(&mut self, span: Span, message: impl Into<String>) {
        self.errors.push(ParseError {
            span,
            message: message.into(),
        });
    }
    fn error_here(&mut self, message: impl Into<String>) {
        let span = self.cur_span();
        self.error(span, message);
    }

    fn sync(&mut self) {
        while let Some(t) = self.peek() {
            match t.kind {
                TokenKind::Semicolon => {
                    self.pos += 1;
                    return;
                }
                TokenKind::RBrace => return,
                _ => self.pos += 1,
            }
        }
    }

    fn parse_stmt_recovering(&mut self) -> Option<Stmt> {
        let start_pos = self.pos;
        match self.parse_statement() {
            Ok(stmt) => Some(stmt),
            Err(()) => {
                self.sync();
                // Guarantee progress even if sync stopped immediately
                // at a `}` we still need to consume at top level, etc.
                if self.pos == start_pos {
                    if self.peek_is(|k| matches!(k, TokenKind::RBrace))
                        && self.pos < self.tokens.len()
                    {
                        // Inside a block the caller stops at `}`; at the
                        // top level a stray `}` was already consumed as
                        // an expression error, so this is just a guard.
                        self.pos += 1;
                    }
                }
                None
            }
        }
    }

    fn expect_semicolon(&mut self, context: &str) -> Result<(), ()> {
        if self.peek_is(|k| matches!(k, TokenKind::Semicolon)) {
            self.advance();
            Ok(())
        } else {
            self.error_here(format!("expected ';' {}", context));
            Err(())
        }
    }

    fn expect_ident(&mut self, context: &str) -> Result<String, ()> {
        match self.peek().cloned() {
            Some(Token {
                kind: TokenKind::Ident(name),
                ..
            }) => {
                self.advance();
                Ok(name)
            }
            _ => {
                self.error_here(format!("expected {}", context));
                Err(())
            }
        }
    }

    fn parse_statement(&mut self) -> Result<Stmt, ()> {
        if self.peek_is(|k| matches!(k, TokenKind::Let)) {
            self.parse_let()
        } else if self.peek_is(|k| matches!(k, TokenKind::Return)) {
            self.parse_return()
        } else if self.peek_is(|k| matches!(k, TokenKind::Fn)) {
            self.parse_fn()
        } else if self.peek_is(|k| matches!(k, TokenKind::If)) {
            self.parse_if()
        } else if self.peek_is(|k| matches!(k, TokenKind::While)) {
            self.parse_while()
        } else if self.peek_is(|k| matches!(k, TokenKind::LBrace)) {
            Ok(Stmt::Block(self.parse_block_body()?))
        } else {
            let expr = self.parse_expr(1)?;
            self.expect_semicolon("after expression statement")?;
            Ok(Stmt::Expr(expr))
        }
    }

    fn parse_let(&mut self) -> Result<Stmt, ()> {
        self.advance(); // let
        let name = self.expect_ident("identifier after 'let'")?;
        let init = if self.peek_is(|k| matches!(k, TokenKind::Assign)) {
            self.advance();
            Some(self.parse_expr(1)?)
        } else {
            None
        };
        self.expect_semicolon("after let statement")?;
        Ok(Stmt::Let { name, init })
    }

    fn parse_return(&mut self) -> Result<Stmt, ()> {
        self.advance(); // return
        let value = if self.peek_is(|k| matches!(k, TokenKind::Semicolon)) {
            None
        } else {
            Some(self.parse_expr(1)?)
        };
        self.expect_semicolon("after return statement")?;
        Ok(Stmt::Return(value))
    }

    fn parse_fn(&mut self) -> Result<Stmt, ()> {
        self.advance(); // fn
        let name = self.expect_ident("function name after 'fn'")?;
        if !self.peek_is(|k| matches!(k, TokenKind::LParen)) {
            self.error_here("expected '(' after function name");
            return Err(());
        }
        self.advance();
        let mut params = Vec::new();
        if !self.peek_is(|k| matches!(k, TokenKind::RParen)) {
            loop {
                let param = self.expect_ident("parameter name")?;
                params.push(param);
                if self.peek_is(|k| matches!(k, TokenKind::Comma)) {
                    self.advance();
                } else {
                    break;
                }
            }
        }
        if !self.peek_is(|k| matches!(k, TokenKind::RParen)) {
            self.error_here("expected ')' after parameters");
            return Err(());
        }
        self.advance();
        let body = self.parse_block_body()?;
        Ok(Stmt::FnDef { name, params, body })
    }

    fn parse_if(&mut self) -> Result<Stmt, ()> {
        self.advance(); // if
        let cond = self.parse_expr(1)?;
        let then_block = Box::new(Stmt::Block(self.parse_block_body()?));
        let else_block = if self.peek_is(|k| matches!(k, TokenKind::Else)) {
            self.advance();
            Some(Box::new(Stmt::Block(self.parse_block_body()?)))
        } else {
            None
        };
        Ok(Stmt::If {
            cond,
            then_block,
            else_block,
        })
    }

    fn parse_while(&mut self) -> Result<Stmt, ()> {
        self.advance(); // while
        let cond = self.parse_expr(1)?;
        let body = Box::new(Stmt::Block(self.parse_block_body()?));
        Ok(Stmt::While { cond, body })
    }

    /// Parse `{ stmts }` (the braces are consumed) and return the
    /// inner statements.
    fn parse_block_body(&mut self) -> Result<Vec<Stmt>, ()> {
        if !self.peek_is(|k| matches!(k, TokenKind::LBrace)) {
            self.error_here("expected '{'");
            return Err(());
        }
        self.advance();
        let mut stmts = Vec::new();
        while !self.at_eof() && !self.peek_is(|k| matches!(k, TokenKind::RBrace)) {
            if let Some(stmt) = self.parse_stmt_recovering() {
                stmts.push(stmt);
            }
        }
        if !self.peek_is(|k| matches!(k, TokenKind::RBrace)) {
            self.error_here("expected '}'");
            return Err(());
        }
        self.advance();
        Ok(stmts)
    }

    fn parse_expr(&mut self, min_bp: u8) -> Result<Expr, ()> {
        let mut lhs = self.parse_prefix()?;
        loop {
            // Postfix call.
            if self.peek_is(|k| matches!(k, TokenKind::LParen)) {
                if BP_CALL < min_bp {
                    break;
                }
                self.advance();
                let mut args = Vec::new();
                if !self.peek_is(|k| matches!(k, TokenKind::RParen)) {
                    loop {
                        args.push(self.parse_expr(1)?);
                        if self.peek_is(|k| matches!(k, TokenKind::Comma)) {
                            self.advance();
                        } else {
                            break;
                        }
                    }
                }
                if !self.peek_is(|k| matches!(k, TokenKind::RParen)) {
                    self.error_here("expected ')' after arguments");
                    return Err(());
                }
                self.advance();
                lhs = Expr::Call {
                    callee: Box::new(lhs),
                    args,
                };
                continue;
            }
            // Assignment (right-associative, lowest precedence).
            if self.peek_is(|k| matches!(k, TokenKind::Assign)) {
                if BP_ASSIGN < min_bp {
                    break;
                }
                let op_span = self.cur_span();
                self.advance();
                let name = match lhs {
                    Expr::Var(name) => name,
                    _ => {
                        self.error(op_span, "invalid assignment target");
                        return Err(());
                    }
                };
                let value = self.parse_expr(BP_ASSIGN)?;
                lhs = Expr::Assign {
                    name,
                    value: Box::new(value),
                };
                continue;
            }
            let Some((op, level)) = self.infix_op() else {
                break;
            };
            if level < min_bp {
                break;
            }
            self.advance();
            let rhs = self.parse_expr(level + 1)?;
            lhs = Expr::Binary {
                op,
                left: Box::new(lhs),
                right: Box::new(rhs),
            };
        }
        Ok(lhs)
    }

    fn infix_op(&self) -> Option<(BinOp, u8)> {
        let kind = &self.peek()?.kind;
        let (op, level) = match kind {
            TokenKind::OrOr => (BinOp::Or, BP_OR),
            TokenKind::AndAnd => (BinOp::And, BP_AND),
            TokenKind::EqEq => (BinOp::Eq, BP_EQ),
            TokenKind::NotEq => (BinOp::NotEq, BP_EQ),
            TokenKind::Lt => (BinOp::Lt, BP_CMP),
            TokenKind::LtEq => (BinOp::LtEq, BP_CMP),
            TokenKind::Gt => (BinOp::Gt, BP_CMP),
            TokenKind::GtEq => (BinOp::GtEq, BP_CMP),
            TokenKind::Plus => (BinOp::Add, BP_TERM),
            TokenKind::Minus => (BinOp::Sub, BP_TERM),
            TokenKind::Star => (BinOp::Mul, BP_FACTOR),
            TokenKind::Slash => (BinOp::Div, BP_FACTOR),
            TokenKind::Percent => (BinOp::Mod, BP_FACTOR),
            _ => return None,
        };
        Some((op, level))
    }

    fn parse_prefix(&mut self) -> Result<Expr, ()> {
        if self.peek_is(|k| matches!(k, TokenKind::Minus)) {
            self.advance();
            let operand = self.parse_expr(BP_UNARY)?;
            Ok(Expr::Unary {
                op: UnaryOp::Neg,
                expr: Box::new(operand),
            })
        } else if self.peek_is(|k| matches!(k, TokenKind::Bang)) {
            self.advance();
            let operand = self.parse_expr(BP_UNARY)?;
            Ok(Expr::Unary {
                op: UnaryOp::Not,
                expr: Box::new(operand),
            })
        } else {
            self.parse_primary()
        }
    }

    fn parse_primary(&mut self) -> Result<Expr, ()> {
        let Some(token) = self.peek().cloned() else {
            self.error_here("expected expression");
            return Err(());
        };
        match token.kind {
            TokenKind::Int(v) => {
                self.advance();
                Ok(Expr::Int(v))
            }
            TokenKind::Str(s) => {
                self.advance();
                Ok(Expr::Str(s))
            }
            TokenKind::True => {
                self.advance();
                Ok(Expr::Bool(true))
            }
            TokenKind::False => {
                self.advance();
                Ok(Expr::Bool(false))
            }
            TokenKind::Ident(name) => {
                self.advance();
                Ok(Expr::Var(name))
            }
            TokenKind::LParen => {
                self.advance();
                let expr = self.parse_expr(1)?;
                if self.peek_is(|k| matches!(k, TokenKind::RParen)) {
                    self.advance();
                    Ok(expr)
                } else {
                    self.error_here("expected ')' after expression");
                    Err(())
                }
            }
            kind => {
                self.error(token.span, "expected expression");
                // Consume the offending token unless it is a statement
                // boundary, so sync() can find the `;`/`}` cleanly.
                if !matches!(kind, TokenKind::Semicolon | TokenKind::RBrace) {
                    self.advance();
                }
                Err(())
            }
        }
    }
}

// ---------------------------------------------------------------- printing

fn escape_str(s: &str) -> String {
    let mut out = String::new();
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\t' => out.push_str("\\t"),
            '\r' => out.push_str("\\r"),
            c => out.push(c),
        }
    }
    out
}

fn op_symbol(op: BinOp) -> &'static str {
    match op {
        BinOp::Add => "+",
        BinOp::Sub => "-",
        BinOp::Mul => "*",
        BinOp::Div => "/",
        BinOp::Mod => "%",
        BinOp::Eq => "==",
        BinOp::NotEq => "!=",
        BinOp::Lt => "<",
        BinOp::LtEq => "<=",
        BinOp::Gt => ">",
        BinOp::GtEq => ">=",
        BinOp::And => "&&",
        BinOp::Or => "||",
    }
}

pub fn print_expr(expr: &Expr) -> String {
    match expr {
        Expr::Int(v) => v.to_string(),
        Expr::Bool(b) => b.to_string(),
        Expr::Str(s) => format!("\"{}\"", escape_str(s)),
        Expr::Var(name) => name.clone(),
        Expr::Binary { op, left, right } => {
            format!(
                "({} {} {})",
                print_expr(left),
                op_symbol(*op),
                print_expr(right)
            )
        }
        Expr::Unary { op, expr } => {
            let symbol = match op {
                UnaryOp::Neg => "-",
                UnaryOp::Not => "!",
            };
            format!("({}{})", symbol, print_expr(expr))
        }
        Expr::Call { callee, args } => {
            let args: Vec<String> = args.iter().map(print_expr).collect();
            format!("{}({})", print_expr(callee), args.join(", "))
        }
        Expr::Assign { name, value } => format!("({} = {})", name, print_expr(value)),
    }
}

fn print_block_body(stmts: &[Stmt]) -> String {
    let inner: Vec<String> = stmts.iter().map(print_stmt).collect();
    format!("{{\n{}\n}}", inner.join("\n"))
}

pub fn print_stmt(stmt: &Stmt) -> String {
    match stmt {
        Stmt::Let { name, init } => match init {
            Some(expr) => format!("let {} = {};", name, print_expr(expr)),
            None => format!("let {};", name),
        },
        Stmt::Expr(expr) => format!("{};", print_expr(expr)),
        Stmt::Return(value) => match value {
            Some(expr) => format!("return {};", print_expr(expr)),
            None => "return;".to_string(),
        },
        Stmt::Block(stmts) => print_block_body(stmts),
        Stmt::If {
            cond,
            then_block,
            else_block,
        } => {
            let mut out = format!("if ({}) {}", print_expr(cond), print_stmt(then_block));
            if let Some(else_block) = else_block {
                out.push_str(&format!(" else {}", print_stmt(else_block)));
            }
            out
        }
        Stmt::While { cond, body } => {
            format!("while ({}) {}", print_expr(cond), print_stmt(body))
        }
        Stmt::FnDef { name, params, body } => {
            format!(
                "fn {}({}) {}",
                name,
                params.join(", "),
                print_block_body(body)
            )
        }
    }
}

/// Canonical printing: statements joined with `\n` (no indentation),
/// binary/unary/assign expressions fully parenthesized.
pub fn print_program(program: &Program) -> String {
    program
        .statements
        .iter()
        .map(print_stmt)
        .collect::<Vec<_>>()
        .join("\n")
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

type Scope = Rc<RefCell<HashMap<String, Value>>>;

fn new_scope() -> Scope {
    Rc::new(RefCell::new(HashMap::new()))
}

enum Flow {
    Normal(Value),
    Return(Value),
}

struct Evaluator {
    scopes: Vec<Scope>,
}

impl Evaluator {
    fn lookup(&self, name: &str) -> Result<Value, RuntimeError> {
        for scope in self.scopes.iter().rev() {
            if let Some(v) = scope.borrow().get(name) {
                return Ok(v.clone());
            }
        }
        Err(RuntimeError::UndefinedVariable(name.to_string()))
    }

    fn define(&mut self, name: &str, value: Value) {
        let scope = self.scopes.last().expect("at least the global scope");
        scope.borrow_mut().insert(name.to_string(), value);
    }

    fn assign(&mut self, name: &str, value: Value) -> Result<Value, RuntimeError> {
        for scope in self.scopes.iter().rev() {
            let mut map = scope.borrow_mut();
            if map.contains_key(name) {
                map.insert(name.to_string(), value.clone());
                return Ok(value);
            }
        }
        Err(RuntimeError::UndefinedVariable(name.to_string()))
    }

    fn exec_stmts(&mut self, stmts: &[Stmt]) -> Result<Flow, RuntimeError> {
        let mut last = Value::Nil;
        for stmt in stmts {
            match self.exec_stmt(stmt)? {
                Flow::Return(value) => return Ok(Flow::Return(value)),
                Flow::Normal(value) => last = value,
            }
        }
        Ok(Flow::Normal(last))
    }

    fn exec_stmt(&mut self, stmt: &Stmt) -> Result<Flow, RuntimeError> {
        match stmt {
            Stmt::Let { name, init } => {
                let value = match init {
                    Some(expr) => self.eval_expr(expr)?,
                    None => Value::Nil,
                };
                self.define(name, value.clone());
                Ok(Flow::Normal(value))
            }
            Stmt::Expr(expr) => Ok(Flow::Normal(self.eval_expr(expr)?)),
            Stmt::Return(value) => {
                let value = match value {
                    Some(expr) => self.eval_expr(expr)?,
                    None => Value::Nil,
                };
                Ok(Flow::Return(value))
            }
            Stmt::Block(stmts) => {
                self.scopes.push(new_scope());
                let result = self.exec_stmts(stmts);
                self.scopes.pop();
                result
            }
            Stmt::If {
                cond,
                then_block,
                else_block,
            } => {
                let cond = self.eval_expr(cond)?;
                match cond {
                    Value::Bool(true) => self.exec_stmt(then_block),
                    Value::Bool(false) => match else_block {
                        Some(else_block) => self.exec_stmt(else_block),
                        None => Ok(Flow::Normal(Value::Nil)),
                    },
                    _ => Err(RuntimeError::TypeError(
                        "if condition must be a boolean".to_string(),
                    )),
                }
            }
            Stmt::While { cond, body } => {
                loop {
                    match self.eval_expr(cond)? {
                        Value::Bool(true) => {}
                        Value::Bool(false) => break,
                        _ => {
                            return Err(RuntimeError::TypeError(
                                "while condition must be a boolean".to_string(),
                            ))
                        }
                    }
                    if let Flow::Return(value) = self.exec_stmt(body)? {
                        return Ok(Flow::Return(value));
                    }
                }
                Ok(Flow::Normal(Value::Nil))
            }
            Stmt::FnDef { name, params, body } => {
                let value = Value::Function {
                    params: params.clone(),
                    body: body.clone(),
                };
                self.define(name, value);
                Ok(Flow::Normal(Value::Nil))
            }
        }
    }

    fn eval_expr(&mut self, expr: &Expr) -> Result<Value, RuntimeError> {
        match expr {
            Expr::Int(v) => Ok(Value::Int(*v)),
            Expr::Bool(b) => Ok(Value::Bool(*b)),
            Expr::Str(s) => Ok(Value::Str(s.clone())),
            Expr::Var(name) => self.lookup(name),
            Expr::Unary { op, expr } => {
                let value = self.eval_expr(expr)?;
                match (op, value) {
                    (UnaryOp::Neg, Value::Int(v)) => Ok(Value::Int(v.wrapping_neg())),
                    (UnaryOp::Not, Value::Bool(b)) => Ok(Value::Bool(!b)),
                    (UnaryOp::Neg, _) => Err(RuntimeError::TypeError(
                        "'-' requires an integer operand".to_string(),
                    )),
                    (UnaryOp::Not, _) => Err(RuntimeError::TypeError(
                        "'!' requires a boolean operand".to_string(),
                    )),
                }
            }
            Expr::Assign { name, value } => {
                let value = self.eval_expr(value)?;
                self.assign(name, value)
            }
            Expr::Call { callee, args } => self.eval_call(callee, args),
            Expr::Binary { op, left, right } => match op {
                BinOp::And => {
                    let left = self.eval_expr(left)?;
                    match left {
                        Value::Bool(false) => Ok(Value::Bool(false)),
                        Value::Bool(true) => match self.eval_expr(right)? {
                            Value::Bool(b) => Ok(Value::Bool(b)),
                            _ => Err(RuntimeError::TypeError(
                                "'&&' requires boolean operands".to_string(),
                            )),
                        },
                        _ => Err(RuntimeError::TypeError(
                            "'&&' requires boolean operands".to_string(),
                        )),
                    }
                }
                BinOp::Or => {
                    let left = self.eval_expr(left)?;
                    match left {
                        Value::Bool(true) => Ok(Value::Bool(true)),
                        Value::Bool(false) => match self.eval_expr(right)? {
                            Value::Bool(b) => Ok(Value::Bool(b)),
                            _ => Err(RuntimeError::TypeError(
                                "'||' requires boolean operands".to_string(),
                            )),
                        },
                        _ => Err(RuntimeError::TypeError(
                            "'||' requires boolean operands".to_string(),
                        )),
                    }
                }
                _ => {
                    let left = self.eval_expr(left)?;
                    let right = self.eval_expr(right)?;
                    eval_binary(*op, left, right)
                }
            },
        }
    }

    fn eval_call(&mut self, callee: &Expr, args: &[Expr]) -> Result<Value, RuntimeError> {
        let callee_value = self.eval_expr(callee)?;
        let (params, body) = match callee_value {
            Value::Function { params, body } => (params, body),
            _ => return Err(RuntimeError::TypeError("value is not callable".to_string())),
        };
        if args.len() != params.len() {
            return Err(RuntimeError::TypeError(format!(
                "expected {} argument(s), got {}",
                params.len(),
                args.len()
            )));
        }
        let mut values = Vec::with_capacity(args.len());
        for arg in args {
            values.push(self.eval_expr(arg)?);
        }
        // Functions capture nothing: the body runs with a fresh local
        // scope stacked on the (shared) global scope only. Locals from
        // the caller are invisible; the global scope is shared via Rc
        // so recursion and global reads/writes work, and caller locals
        // are restored untouched afterwards.
        let global = self.scopes[0].clone();
        let saved = std::mem::replace(&mut self.scopes, vec![global]);
        let local = new_scope();
        for (param, value) in params.iter().zip(values) {
            local.borrow_mut().insert(param.clone(), value);
        }
        self.scopes.push(local);
        let result = self.exec_stmts(&body);
        self.scopes = saved;
        match result? {
            Flow::Return(value) => Ok(value),
            Flow::Normal(_) => Ok(Value::Nil),
        }
    }
}

fn values_equal(left: &Value, right: &Value) -> bool {
    match (left, right) {
        (Value::Int(a), Value::Int(b)) => a == b,
        (Value::Bool(a), Value::Bool(b)) => a == b,
        (Value::Str(a), Value::Str(b)) => a == b,
        (Value::Nil, Value::Nil) => true,
        (
            Value::Function {
                params: pa,
                body: ba,
            },
            Value::Function {
                params: pb,
                body: bb,
            },
        ) => pa == pb && ba == bb,
        _ => false,
    }
}

fn eval_binary(op: BinOp, left: Value, right: Value) -> Result<Value, RuntimeError> {
    let type_err = |msg: &str| RuntimeError::TypeError(msg.to_string());
    match op {
        BinOp::Add => match (&left, &right) {
            (Value::Int(a), Value::Int(b)) => Ok(Value::Int(a.wrapping_add(*b))),
            (Value::Str(a), Value::Str(b)) => {
                let mut s = a.clone();
                s.push_str(b);
                Ok(Value::Str(s))
            }
            _ => Err(type_err("'+' requires two integers or two strings")),
        },
        BinOp::Sub | BinOp::Mul | BinOp::Div | BinOp::Mod => {
            let (a, b) = match (&left, &right) {
                (Value::Int(a), Value::Int(b)) => (*a, *b),
                _ => return Err(type_err("arithmetic requires integer operands")),
            };
            match op {
                BinOp::Sub => Ok(Value::Int(a.wrapping_sub(b))),
                BinOp::Mul => Ok(Value::Int(a.wrapping_mul(b))),
                BinOp::Div => {
                    if b == 0 {
                        Err(RuntimeError::DivisionByZero)
                    } else {
                        Ok(Value::Int(a.wrapping_div(b)))
                    }
                }
                BinOp::Mod => {
                    if b == 0 {
                        Err(RuntimeError::DivisionByZero)
                    } else {
                        Ok(Value::Int(a.wrapping_rem(b)))
                    }
                }
                _ => unreachable!(),
            }
        }
        BinOp::Eq => Ok(Value::Bool(values_equal(&left, &right))),
        BinOp::NotEq => Ok(Value::Bool(!values_equal(&left, &right))),
        BinOp::Lt | BinOp::LtEq | BinOp::Gt | BinOp::GtEq => {
            let (a, b) = match (&left, &right) {
                (Value::Int(a), Value::Int(b)) => (*a, *b),
                _ => return Err(type_err("comparisons require integer operands")),
            };
            let result = match op {
                BinOp::Lt => a < b,
                BinOp::LtEq => a <= b,
                BinOp::Gt => a > b,
                BinOp::GtEq => a >= b,
                _ => unreachable!(),
            };
            Ok(Value::Bool(result))
        }
        BinOp::And | BinOp::Or => unreachable!("handled with short-circuiting"),
    }
}

/// Execute a program in a fresh global scope. Functions capture
/// nothing (see `eval_call`). Returns the value of the last executed
/// statement (expression value, `let` init/`Nil`, or a top-level
/// `return` value), or `Nil` if there is none.
pub fn eval_program(program: &Program) -> Result<Value, RuntimeError> {
    let mut evaluator = Evaluator {
        scopes: vec![new_scope()],
    };
    match evaluator.exec_stmts(&program.statements)? {
        Flow::Normal(value) => Ok(value),
        Flow::Return(value) => Ok(value),
    }
}
