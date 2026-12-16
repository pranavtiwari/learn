use std::fmt;

use crate::ast::{BinOp, Block, Comment, Expr, ExprKind, Param, Program, Stmt, StmtKind, UnaryOp};
use crate::span::Span;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ParseError {
    pub message: String,
    pub span: Span,
}

impl ParseError {
    pub fn new(message: impl Into<String>, span: Span) -> Self {
        Self {
            message: message.into(),
            span,
        }
    }
}

impl fmt::Display for ParseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "[{}] {}", self.span, self.message)
    }
}

impl std::error::Error for ParseError {}

#[derive(Debug, Clone, PartialEq, Eq)]
enum TokenKind {
    Let,
    Fn,
    Return,
    If,
    Else,
    True,
    False,
    Ident(String),
    Int(i64),
    Plus,
    Minus,
    Star,
    Slash,
    Bang,
    Eq,
    EqEq,
    BangEq,
    Lt,
    LtEq,
    Gt,
    GtEq,
    AndAnd,
    OrOr,
    Arrow,
    LParen,
    RParen,
    LBrace,
    RBrace,
    Colon,
    Comma,
    Semi,
    Eof,
}

#[derive(Debug, Clone)]
struct Token {
    kind: TokenKind,
    span: Span,
}

fn lex(src: &str) -> (Vec<Token>, Vec<Comment>, Vec<ParseError>) {
    let bytes = src.as_bytes();
    let mut i = 0usize;
    let mut tokens = Vec::new();
    let mut comments = Vec::new();
    let mut errors = Vec::new();

    while i < bytes.len() {
        let b = bytes[i];
        if b.is_ascii_whitespace() {
            i += 1;
            continue;
        }

        // Line comment: // ... (excluding trailing \r / \n)
        if b == b'/' && i + 1 < bytes.len() && bytes[i + 1] == b'/' {
            let start = i;
            i += 2;
            while i < bytes.len() && bytes[i] != b'\n' && bytes[i] != b'\r' {
                i += 1;
            }
            comments.push(Comment {
                text: src[start..i].to_string(),
                span: Span::new(start, i),
            });
            continue;
        }

        // Two-character operators
        if i + 1 < bytes.len() {
            let two = &bytes[i..i + 2];
            let kind = match two {
                b"==" => Some(TokenKind::EqEq),
                b"!=" => Some(TokenKind::BangEq),
                b"<=" => Some(TokenKind::LtEq),
                b">=" => Some(TokenKind::GtEq),
                b"&&" => Some(TokenKind::AndAnd),
                b"||" => Some(TokenKind::OrOr),
                b"->" => Some(TokenKind::Arrow),
                _ => None,
            };
            if let Some(kind) = kind {
                tokens.push(Token {
                    kind,
                    span: Span::new(i, i + 2),
                });
                i += 2;
                continue;
            }
        }

        // Single-character tokens
        let single = match b {
            b'+' => Some(TokenKind::Plus),
            b'-' => Some(TokenKind::Minus),
            b'*' => Some(TokenKind::Star),
            b'/' => Some(TokenKind::Slash),
            b'!' => Some(TokenKind::Bang),
            b'=' => Some(TokenKind::Eq),
            b'<' => Some(TokenKind::Lt),
            b'>' => Some(TokenKind::Gt),
            b'(' => Some(TokenKind::LParen),
            b')' => Some(TokenKind::RParen),
            b'{' => Some(TokenKind::LBrace),
            b'}' => Some(TokenKind::RBrace),
            b':' => Some(TokenKind::Colon),
            b',' => Some(TokenKind::Comma),
            b';' => Some(TokenKind::Semi),
            _ => None,
        };
        if let Some(kind) = single {
            tokens.push(Token {
                kind,
                span: Span::new(i, i + 1),
            });
            i += 1;
            continue;
        }

        // Integer literal
        if b.is_ascii_digit() {
            let start = i;
            while i < bytes.len() && bytes[i].is_ascii_digit() {
                i += 1;
            }
            let span = Span::new(start, i);
            match src[start..i].parse::<i64>() {
                Ok(n) => tokens.push(Token {
                    kind: TokenKind::Int(n),
                    span,
                }),
                Err(_) => errors.push(ParseError::new(
                    format!("integer literal overflow: {}", &src[start..i]),
                    span,
                )),
            }
            continue;
        }

        // Identifier / keyword
        if b.is_ascii_alphabetic() || b == b'_' {
            let start = i;
            while i < bytes.len() && (bytes[i].is_ascii_alphanumeric() || bytes[i] == b'_') {
                i += 1;
            }
            let word = &src[start..i];
            let kind = match word {
                "let" => TokenKind::Let,
                "fn" => TokenKind::Fn,
                "return" => TokenKind::Return,
                "if" => TokenKind::If,
                "else" => TokenKind::Else,
                "true" => TokenKind::True,
                "false" => TokenKind::False,
                _ => TokenKind::Ident(word.to_string()),
            };
            tokens.push(Token {
                kind,
                span: Span::new(start, i),
            });
            continue;
        }

        // Unexpected character (advance by full UTF-8 char width so we stay aligned)
        let ch = src[i..].chars().next().unwrap();
        let next_i = i + ch.len_utf8();
        errors.push(ParseError::new(
            format!("unexpected character '{ch}'"),
            Span::new(i, next_i),
        ));
        i = next_i;
    }

    tokens.push(Token {
        kind: TokenKind::Eof,
        span: Span::new(src.len(), src.len()),
    });
    (tokens, comments, errors)
}

struct Parser {
    tokens: Vec<Token>,
    pos: usize,
    errors: Vec<ParseError>,
}

impl Parser {
    fn new(tokens: Vec<Token>, errors: Vec<ParseError>) -> Self {
        Self {
            tokens,
            pos: 0,
            errors,
        }
    }

    fn peek(&self) -> &Token {
        &self.tokens[self.pos.min(self.tokens.len() - 1)]
    }

    fn prev_span(&self) -> Span {
        if self.pos > 0 {
            self.tokens[self.pos - 1].span
        } else {
            self.peek().span
        }
    }

    fn at_eof(&self) -> bool {
        matches!(self.peek().kind, TokenKind::Eof)
    }

    fn bump(&mut self) -> Token {
        let tok = self.peek().clone();
        if !self.at_eof() {
            self.pos += 1;
        }
        tok
    }

    fn eat(&mut self, expected: &TokenKind) -> Option<Token> {
        if &self.peek().kind == expected {
            Some(self.bump())
        } else {
            None
        }
    }

    fn expect(&mut self, expected: &TokenKind, msg: &str) -> Option<Token> {
        if &self.peek().kind == expected {
            Some(self.bump())
        } else {
            let span = self.peek().span;
            self.errors.push(ParseError::new(msg, span));
            None
        }
    }

    fn expect_ident(&mut self, what: &str) -> Option<(String, Span)> {
        match &self.peek().kind {
            TokenKind::Ident(name) => {
                let name = name.clone();
                let span = self.bump().span;
                Some((name, span))
            }
            _ => {
                let span = self.peek().span;
                self.errors
                    .push(ParseError::new(format!("expected {what}"), span));
                None
            }
        }
    }

    fn synchronize(&mut self) {
        while !self.at_eof() {
            match self.peek().kind {
                TokenKind::Semi => {
                    self.bump();
                    return;
                }
                TokenKind::RBrace => return,
                TokenKind::Let | TokenKind::Fn | TokenKind::Return | TokenKind::If => return,
                _ => {
                    self.bump();
                }
            }
        }
    }

    fn parse_program(&mut self, src_len: usize, comments: Vec<Comment>) -> Program {
        let mut stmts = Vec::new();
        while !self.at_eof() {
            let start_pos = self.pos;
            if let Some(stmt) = self.parse_stmt() {
                stmts.push(stmt);
            } else {
                self.synchronize();
                if self.pos == start_pos && !self.at_eof() {
                    self.bump();
                }
            }
        }
        Program {
            stmts,
            comments,
            span: Span::new(0, src_len),
        }
    }

    fn parse_block(&mut self) -> Option<Block> {
        let open = self.expect(&TokenKind::LBrace, "expected '{'")?;
        let mut stmts = Vec::new();
        while !self.at_eof() && self.peek().kind != TokenKind::RBrace {
            let start_pos = self.pos;
            if let Some(stmt) = self.parse_stmt() {
                stmts.push(stmt);
            } else {
                self.synchronize();
                if self.pos == start_pos && !self.at_eof() && self.peek().kind != TokenKind::RBrace
                {
                    self.bump();
                }
            }
        }
        let close = self
            .expect(&TokenKind::RBrace, "expected '}'")
            .unwrap_or_else(|| Token {
                kind: TokenKind::RBrace,
                span: self.prev_span(),
            });
        Some(Block {
            stmts,
            open_brace: open.span,
            close_brace: close.span,
            span: Span::new(open.span.start, close.span.end),
        })
    }

    fn parse_stmt(&mut self) -> Option<Stmt> {
        match &self.peek().kind {
            TokenKind::Let => self.parse_let(),
            TokenKind::Fn => self.parse_fn(),
            TokenKind::Return => self.parse_return(),
            TokenKind::If => self.parse_if(),
            TokenKind::LBrace => {
                let block = self.parse_block()?;
                let span = block.span;
                Some(Stmt {
                    kind: StmtKind::Block(block),
                    span,
                })
            }
            _ => {
                let expr = self.parse_expr(0)?;
                let semi = self.expect(&TokenKind::Semi, "expected ';' after expression")?;
                let span = Span::new(expr.span.start, semi.span.end);
                Some(Stmt {
                    kind: StmtKind::Expr(expr),
                    span,
                })
            }
        }
    }

    fn parse_let(&mut self) -> Option<Stmt> {
        let kw = self.bump();
        let (name, name_span) = self.expect_ident("variable name after 'let'")?;
        let ty = if self.eat(&TokenKind::Colon).is_some() {
            let (ty_name, _) = self.expect_ident("type name after ':'")?;
            Some(ty_name)
        } else {
            None
        };
        self.expect(&TokenKind::Eq, "expected '=' in let binding")?;
        let value = self.parse_expr(0)?;
        let semi = self.expect(&TokenKind::Semi, "expected ';' after let binding")?;
        Some(Stmt {
            kind: StmtKind::Let {
                name,
                name_span,
                ty,
                value,
            },
            span: Span::new(kw.span.start, semi.span.end),
        })
    }

    fn parse_fn(&mut self) -> Option<Stmt> {
        let kw = self.bump();
        let (name, name_span) = self.expect_ident("function name after 'fn'")?;
        self.expect(&TokenKind::LParen, "expected '(' after function name")?;
        let mut params = Vec::new();
        while !self.at_eof() && self.peek().kind != TokenKind::RParen {
            let (p_name, p_name_span) = self.expect_ident("parameter name")?;
            let p_ty = if self.eat(&TokenKind::Colon).is_some() {
                let (ty_name, _) = self.expect_ident("parameter type after ':'")?;
                Some(ty_name)
            } else {
                None
            };
            let p_end = self.prev_span().end;
            params.push(Param {
                name: p_name,
                name_span: p_name_span,
                ty: p_ty,
                span: Span::new(p_name_span.start, p_end),
            });
            if self.eat(&TokenKind::Comma).is_none() {
                break;
            }
        }
        self.expect(&TokenKind::RParen, "expected ')' after parameters")?;
        let ret_ty = if self.eat(&TokenKind::Arrow).is_some() {
            let (ty_name, _) = self.expect_ident("return type after '->'")?;
            Some(ty_name)
        } else {
            None
        };
        let body = self.parse_block()?;
        let span = Span::new(kw.span.start, body.span.end);
        Some(Stmt {
            kind: StmtKind::Fn {
                name,
                name_span,
                params,
                ret_ty,
                body,
            },
            span,
        })
    }

    fn parse_return(&mut self) -> Option<Stmt> {
        let kw = self.bump();
        let value = if self.peek().kind == TokenKind::Semi {
            None
        } else {
            Some(self.parse_expr(0)?)
        };
        let semi = self.expect(&TokenKind::Semi, "expected ';' after return statement")?;
        Some(Stmt {
            kind: StmtKind::Return { value },
            span: Span::new(kw.span.start, semi.span.end),
        })
    }

    fn parse_if(&mut self) -> Option<Stmt> {
        let kw = self.bump();
        let cond = self.parse_expr(0)?;
        let then_block = self.parse_block()?;
        let else_block = if self.eat(&TokenKind::Else).is_some() {
            Some(self.parse_block()?)
        } else {
            None
        };
        let end = else_block
            .as_ref()
            .map(|b| b.span.end)
            .unwrap_or(then_block.span.end);
        Some(Stmt {
            kind: StmtKind::If {
                cond,
                then_block,
                else_block,
            },
            span: Span::new(kw.span.start, end),
        })
    }

    fn parse_expr(&mut self, min_bp: u8) -> Option<Expr> {
        let mut lhs = self.parse_prefix()?;

        loop {
            let op = match self.peek().kind {
                TokenKind::OrOr => BinOp::Or,
                TokenKind::AndAnd => BinOp::And,
                TokenKind::EqEq => BinOp::Eq,
                TokenKind::BangEq => BinOp::Ne,
                TokenKind::Lt => BinOp::Lt,
                TokenKind::LtEq => BinOp::Le,
                TokenKind::Gt => BinOp::Gt,
                TokenKind::GtEq => BinOp::Ge,
                TokenKind::Plus => BinOp::Add,
                TokenKind::Minus => BinOp::Sub,
                TokenKind::Star => BinOp::Mul,
                TokenKind::Slash => BinOp::Div,
                _ => break,
            };

            let l_bp = op.precedence() * 2;
            let r_bp = l_bp + 1; // left-associative
            if l_bp < min_bp {
                break;
            }
            self.bump();
            let rhs = self.parse_expr(r_bp)?;
            let span = Span::new(lhs.span.start, rhs.span.end);
            lhs = Expr {
                kind: ExprKind::Binary {
                    op,
                    left: Box::new(lhs),
                    right: Box::new(rhs),
                },
                span,
            };
        }

        Some(lhs)
    }

    fn parse_prefix(&mut self) -> Option<Expr> {
        let tok = self.peek().clone();
        match tok.kind {
            TokenKind::Int(n) => {
                self.bump();
                Some(Expr {
                    kind: ExprKind::Int(n),
                    span: tok.span,
                })
            }
            TokenKind::True => {
                self.bump();
                Some(Expr {
                    kind: ExprKind::Bool(true),
                    span: tok.span,
                })
            }
            TokenKind::False => {
                self.bump();
                Some(Expr {
                    kind: ExprKind::Bool(false),
                    span: tok.span,
                })
            }
            TokenKind::Ident(name) => {
                self.bump();
                if self.eat(&TokenKind::LParen).is_some() {
                    let mut args = Vec::new();
                    while !self.at_eof() && self.peek().kind != TokenKind::RParen {
                        args.push(self.parse_expr(0)?);
                        if self.eat(&TokenKind::Comma).is_none() {
                            break;
                        }
                    }
                    let rparen = self.expect(&TokenKind::RParen, "expected ')' after arguments")?;
                    Some(Expr {
                        kind: ExprKind::Call {
                            callee: name,
                            callee_span: tok.span,
                            args,
                        },
                        span: Span::new(tok.span.start, rparen.span.end),
                    })
                } else {
                    Some(Expr {
                        kind: ExprKind::Var(name),
                        span: tok.span,
                    })
                }
            }
            TokenKind::LParen => {
                self.bump();
                let inner = self.parse_expr(0)?;
                let rparen = self.expect(&TokenKind::RParen, "expected ')'")?;
                Some(Expr {
                    kind: ExprKind::Paren(Box::new(inner)),
                    span: Span::new(tok.span.start, rparen.span.end),
                })
            }
            TokenKind::Minus | TokenKind::Bang => {
                self.bump();
                let op = if tok.kind == TokenKind::Minus {
                    UnaryOp::Neg
                } else {
                    UnaryOp::Not
                };
                // Unary binds tighter than all binary ops (max binary l_bp is 12).
                let expr = self.parse_expr(14)?;
                let span = Span::new(tok.span.start, expr.span.end);
                Some(Expr {
                    kind: ExprKind::Unary {
                        op,
                        expr: Box::new(expr),
                    },
                    span,
                })
            }
            _ => {
                self.errors.push(ParseError::new(
                    "expected expression",
                    tok.span,
                ));
                None
            }
        }
    }
}

/// Lexes and parses `src` into an AST, returning all accumulated errors if any occurred.
pub fn parse(src: &str) -> Result<Program, Vec<ParseError>> {
    let (program, errors) = parse_lossy(src);
    if errors.is_empty() {
        Ok(program)
    } else {
        Err(errors)
    }
}

/// Lexes and parses `src` with statement-level error recovery, always returning a partial
/// `Program` alongside any lex/parse diagnostics.
pub fn parse_lossy(src: &str) -> (Program, Vec<ParseError>) {
    let (tokens, comments, lex_errors) = lex(src);
    let mut parser = Parser::new(tokens, lex_errors);
    let program = parser.parse_program(src.len(), comments);
    (program, parser.errors)
}
