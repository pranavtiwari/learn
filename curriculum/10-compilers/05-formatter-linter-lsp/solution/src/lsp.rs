use std::collections::{BTreeMap, HashMap};
use std::fmt;
use std::io::{self, BufRead, Write};

use crate::ast::{BinOp, Block, Expr, ExprKind, Program, Stmt, StmtKind, UnaryOp};
use crate::json::{parse_json, JsonError, JsonValue};
use crate::linter::{lint_program, LintDiagnostic, Severity};
use crate::parser::{parse_lossy, ParseError};
use crate::span::{LineIndex, Position, Range, Span};

#[derive(Debug)]
pub enum ProtocolError {
    Io(io::Error),
    InvalidHeader(String),
    MissingContentLength,
    InvalidUtf8,
    InvalidJson(JsonError),
}

impl fmt::Display for ProtocolError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ProtocolError::Io(e) => write!(f, "I/O error: {e}"),
            ProtocolError::InvalidHeader(h) => write!(f, "invalid LSP header: {h}"),
            ProtocolError::MissingContentLength => write!(f, "missing Content-Length header"),
            ProtocolError::InvalidUtf8 => write!(f, "LSP message body is not valid UTF-8"),
            ProtocolError::InvalidJson(e) => write!(f, "{e}"),
        }
    }
}

impl std::error::Error for ProtocolError {}

impl From<io::Error> for ProtocolError {
    fn from(err: io::Error) -> Self {
        ProtocolError::Io(err)
    }
}

impl From<JsonError> for ProtocolError {
    fn from(err: JsonError) -> Self {
        ProtocolError::InvalidJson(err)
    }
}

/// Frames a JSON-RPC payload with `Content-Length: <bytes>\r\n\r\n`.
pub fn encode_lsp_message(body: &str) -> Vec<u8> {
    let header = format!("Content-Length: {}\r\n\r\n", body.len());
    let mut bytes = Vec::with_capacity(header.len() + body.len());
    bytes.extend_from_slice(header.as_bytes());
    bytes.extend_from_slice(body.as_bytes());
    bytes
}

/// Reads a single `Content-Length`-framed LSP message from `reader`.
///
/// Returns `Ok(None)` on clean EOF at a message boundary.
pub fn decode_lsp_message<R: BufRead>(reader: &mut R) -> Result<Option<String>, ProtocolError> {
    let mut content_length: Option<usize> = None;
    let mut saw_any_line = false;

    loop {
        let mut line = String::new();
        let n = reader.read_line(&mut line)?;
        if n == 0 {
            if !saw_any_line {
                return Ok(None);
            }
            return Err(ProtocolError::Io(io::Error::new(
                io::ErrorKind::UnexpectedEof,
                "truncated LSP header",
            )));
        }
        saw_any_line = true;
        let trimmed = line.trim_end_matches(&['\r', '\n'][..]);
        if trimmed.is_empty() {
            break;
        }
        let Some((name, value)) = trimmed.split_once(':') else {
            return Err(ProtocolError::InvalidHeader(trimmed.to_string()));
        };
        if name.trim().eq_ignore_ascii_case("content-length") {
            let parsed = value
                .trim()
                .parse::<usize>()
                .map_err(|_| ProtocolError::InvalidHeader(trimmed.to_string()))?;
            if parsed > 64 * 1024 * 1024 {
                return Err(ProtocolError::InvalidHeader(
                    "Content-Length exceeds 64 MiB limit".to_string(),
                ));
            }
            if let Some(prev) = content_length {
                if prev != parsed {
                    return Err(ProtocolError::InvalidHeader(
                        "conflicting Content-Length headers".to_string(),
                    ));
                }
            }
            content_length = Some(parsed);
        }
    }

    let len = content_length.ok_or(ProtocolError::MissingContentLength)?;
    let mut buf = vec![0u8; len];
    reader.read_exact(&mut buf)?;
    String::from_utf8(buf).map(Some).map_err(|_| ProtocolError::InvalidUtf8)
}

#[derive(Debug, Clone)]
struct SymbolDef {
    def_span: Span,
    ty: Option<String>,
    hover_markdown: String,
}

#[derive(Debug, Clone)]
struct SymbolOccurrence {
    span: Span,
    def_id: usize,
}

#[derive(Debug, Default)]
struct SymbolIndex {
    defs: Vec<SymbolDef>,
    occurrences: Vec<SymbolOccurrence>,
}

impl SymbolIndex {
    fn build(program: &Program) -> Self {
        let mut builder = SymbolBuilder {
            index: SymbolIndex::default(),
            scopes: vec![HashMap::new()],
        };
        builder.index_stmt_list(&program.stmts);
        builder.index
    }

    fn lookup(&self, offset: usize) -> Option<(&SymbolOccurrence, &SymbolDef)> {
        if let Some(occ) = self.occurrences.iter().find(|o| o.span.contains(offset)) {
            return Some((occ, &self.defs[occ.def_id]));
        }
        self.occurrences
            .iter()
            .find(|o| o.span.contains_inclusive(offset))
            .map(|occ| (occ, &self.defs[occ.def_id]))
    }
}

struct SymbolBuilder {
    index: SymbolIndex,
    scopes: Vec<HashMap<String, usize>>,
}

impl SymbolBuilder {
    fn push_scope(&mut self) {
        self.scopes.push(HashMap::new());
    }

    fn pop_scope(&mut self) {
        self.scopes.pop();
    }

    fn resolve(&self, name: &str) -> Option<usize> {
        for scope in self.scopes.iter().rev() {
            if let Some(&id) = scope.get(name) {
                return Some(id);
            }
        }
        None
    }

    fn infer_expr_type(&self, expr: &Expr) -> Option<String> {
        match &expr.kind {
            ExprKind::Int(_) => Some("Int".to_string()),
            ExprKind::Bool(_) => Some("Bool".to_string()),
            ExprKind::Paren(inner) => self.infer_expr_type(inner),
            ExprKind::Unary { op: UnaryOp::Neg, .. } => Some("Int".to_string()),
            ExprKind::Unary { op: UnaryOp::Not, .. } => Some("Bool".to_string()),
            ExprKind::Binary { op, .. } => match op {
                BinOp::Add | BinOp::Sub | BinOp::Mul | BinOp::Div => Some("Int".to_string()),
                BinOp::Eq
                | BinOp::Ne
                | BinOp::Lt
                | BinOp::Le
                | BinOp::Gt
                | BinOp::Ge
                | BinOp::And
                | BinOp::Or => Some("Bool".to_string()),
            },
            ExprKind::Var(name) => self
                .resolve(name)
                .and_then(|id| self.index.defs[id].ty.clone()),
            ExprKind::Call { callee, .. } => self
                .resolve(callee)
                .and_then(|id| self.index.defs[id].ty.clone()),
        }
    }

    fn add_def(&mut self, name: &str, def: SymbolDef) -> usize {
        let id = self.index.defs.len();
        self.index.defs.push(def);
        if let Some(scope) = self.scopes.last_mut() {
            scope.insert(name.to_string(), id);
        }
        id
    }

    fn index_stmt_list(&mut self, stmts: &[Stmt]) {
        // Pre-register all functions in this block so forward calls resolve cleanly.
        let mut fn_ids: HashMap<usize, usize> = HashMap::new();
        for (idx, stmt) in stmts.iter().enumerate() {
            if let StmtKind::Fn {
                name,
                name_span,
                params,
                ret_ty,
                ..
            } = &stmt.kind
            {
                let param_sig: Vec<String> = params
                    .iter()
                    .map(|p| match &p.ty {
                        Some(t) => format!("{}: {}", p.name, t),
                        None => p.name.clone(),
                    })
                    .collect();
                let ret_sig = match ret_ty {
                    Some(t) => format!(" -> {t}"),
                    None => String::new(),
                };
                let sig = format!("fn {name}({}){ret_sig}", param_sig.join(", "));
                let def_id = self.add_def(
                    name,
                    SymbolDef {
                        def_span: *name_span,
                        ty: ret_ty.clone(),
                        hover_markdown: format!("```minilang\n{sig}\n```"),
                    },
                );
                fn_ids.insert(idx, def_id);
                self.index.occurrences.push(SymbolOccurrence {
                    span: *name_span,
                    def_id,
                });
            }
        }

        for (idx, stmt) in stmts.iter().enumerate() {
            self.index_stmt(stmt, fn_ids.get(&idx).copied());
        }
    }

    fn index_block(&mut self, block: &Block) {
        self.push_scope();
        self.index_stmt_list(&block.stmts);
        self.pop_scope();
    }

    fn index_stmt(&mut self, stmt: &Stmt, _pre_fn_id: Option<usize>) {
        match &stmt.kind {
            StmtKind::Let {
                name,
                name_span,
                ty,
                value,
            } => {
                self.index_expr(value);
                let effective_ty = ty.clone().or_else(|| self.infer_expr_type(value));
                let sig = match &effective_ty {
                    Some(t) => format!("let {name}: {t}"),
                    None => format!("let {name}"),
                };
                let def_id = self.add_def(
                    name,
                    SymbolDef {
                        def_span: *name_span,
                        ty: effective_ty,
                        hover_markdown: format!("```minilang\n{sig}\n```"),
                    },
                );
                self.index.occurrences.push(SymbolOccurrence {
                    span: *name_span,
                    def_id,
                });
            }
            StmtKind::Fn { params, body, .. } => {
                self.push_scope();
                for p in params {
                    let sig = match &p.ty {
                        Some(t) => format!("param {}: {}", p.name, t),
                        None => format!("param {}", p.name),
                    };
                    let def_id = self.add_def(
                        &p.name,
                        SymbolDef {
                            def_span: p.name_span,
                            ty: p.ty.clone(),
                            hover_markdown: format!("```minilang\n{sig}\n```"),
                        },
                    );
                    self.index.occurrences.push(SymbolOccurrence {
                        span: p.name_span,
                        def_id,
                    });
                }
                self.index_stmt_list(&body.stmts);
                self.pop_scope();
            }
            StmtKind::Return { value } => {
                if let Some(v) = value {
                    self.index_expr(v);
                }
            }
            StmtKind::If {
                cond,
                then_block,
                else_block,
            } => {
                self.index_expr(cond);
                self.index_block(then_block);
                if let Some(eb) = else_block {
                    self.index_block(eb);
                }
            }
            StmtKind::Expr(e) => self.index_expr(e),
            StmtKind::Block(b) => self.index_block(b),
        }
    }

    fn index_expr(&mut self, expr: &Expr) {
        match &expr.kind {
            ExprKind::Int(_) | ExprKind::Bool(_) => {}
            ExprKind::Var(name) => {
                if let Some(def_id) = self.resolve(name) {
                    self.index.occurrences.push(SymbolOccurrence {
                        span: expr.span,
                        def_id,
                    });
                }
            }
            ExprKind::Paren(inner) | ExprKind::Unary { expr: inner, .. } => {
                self.index_expr(inner);
            }
            ExprKind::Binary { left, right, .. } => {
                self.index_expr(left);
                self.index_expr(right);
            }
            ExprKind::Call {
                callee,
                callee_span,
                args,
            } => {
                if let Some(def_id) = self.resolve(callee) {
                    self.index.occurrences.push(SymbolOccurrence {
                        span: *callee_span,
                        def_id,
                    });
                }
                for arg in args {
                    self.index_expr(arg);
                }
            }
        }
    }
}

#[derive(Debug, Clone)]
struct LspDiagnosticItem {
    span: Span,
    severity: Severity,
    code: String,
    message: String,
}

struct DocumentState {
    uri: String,
    version: i64,
    text: String,
    line_index: LineIndex,
    diagnostics: Vec<LspDiagnosticItem>,
    symbols: SymbolIndex,
}

impl DocumentState {
    fn analyze(uri: String, version: i64, text: String) -> Self {
        let line_index = LineIndex::new(&text);
        let (program, parse_errors) = parse_lossy(&text);
        let lint_diags = lint_program(&text, &program);
        let symbols = SymbolIndex::build(&program);

        let mut diagnostics = Vec::new();
        for ParseError { message, span } in parse_errors {
            diagnostics.push(LspDiagnosticItem {
                span,
                severity: Severity::Error,
                code: "syntax-error".to_string(),
                message,
            });
        }
        for LintDiagnostic {
            code,
            message,
            severity,
            span,
            ..
        } in lint_diags
        {
            diagnostics.push(LspDiagnosticItem {
                span,
                severity,
                code,
                message,
            });
        }

        Self {
            uri,
            version,
            text,
            line_index,
            diagnostics,
            symbols,
        }
    }
}

/// Stateful in-memory LSP server handling JSON-RPC requests and notifications.
pub struct LspServer {
    docs: HashMap<String, DocumentState>,
    shutdown_requested: bool,
    should_exit: bool,
}

impl Default for LspServer {
    fn default() -> Self {
        Self::new()
    }
}

impl LspServer {
    pub fn new() -> Self {
        Self {
            docs: HashMap::new(),
            shutdown_requested: false,
            should_exit: false,
        }
    }

    pub fn is_shutdown(&self) -> bool {
        self.shutdown_requested
    }

    pub fn should_exit(&self) -> bool {
        self.should_exit
    }

    pub fn document_text(&self, uri: &str) -> Option<&str> {
        self.docs.get(uri).map(|d| d.text.as_str())
    }

    pub fn open_documents(&self) -> Vec<&str> {
        let mut uris: Vec<&str> = self.docs.keys().map(|s| s.as_str()).collect();
        uris.sort();
        uris
    }

    /// Parses raw JSON text and dispatches it as a JSON-RPC message.
    pub fn handle_raw(&mut self, raw_json: &str) -> Vec<JsonValue> {
        match parse_json(raw_json) {
            Ok(msg) => self.handle_message(&msg),
            Err(err) => vec![json_error(
                JsonValue::Null,
                -32700,
                &format!("parse error: {err}"),
            )],
        }
    }

    /// Dispatches a parsed JSON-RPC message and returns zero or more outbound messages.
    pub fn handle_message(&mut self, msg: &JsonValue) -> Vec<JsonValue> {
        let id = msg.get("id").cloned();
        let Some(method) = msg.get("method").and_then(|m| m.as_str()) else {
            return match id {
                Some(req_id) => vec![json_error(req_id, -32600, "missing method")],
                None => Vec::new(),
            };
        };
        let params = msg.get("params");

        match method {
            "initialize" => match id {
                Some(req_id) => vec![json_result(req_id, initialize_result())],
                None => Vec::new(),
            },
            "initialized" => Vec::new(),
            "shutdown" => {
                self.shutdown_requested = true;
                match id {
                    Some(req_id) => vec![json_result(req_id, JsonValue::Null)],
                    None => Vec::new(),
                }
            }
            "exit" => {
                self.should_exit = true;
                Vec::new()
            }
            "textDocument/didOpen" => {
                if let Some(notif) = self.handle_did_open(params) {
                    vec![notif]
                } else {
                    Vec::new()
                }
            }
            "textDocument/didChange" => {
                if let Some(notif) = self.handle_did_change(params) {
                    vec![notif]
                } else {
                    Vec::new()
                }
            }
            "textDocument/didClose" => {
                if let Some(notif) = self.handle_did_close(params) {
                    vec![notif]
                } else {
                    Vec::new()
                }
            }
            "textDocument/hover" => {
                let Some(req_id) = id else {
                    return Vec::new();
                };
                match self.handle_hover(params) {
                    Ok(res) => vec![json_result(req_id, res)],
                    Err(msg) => vec![json_error(req_id, -32602, &msg)],
                }
            }
            "textDocument/definition" => {
                let Some(req_id) = id else {
                    return Vec::new();
                };
                match self.handle_definition(params) {
                    Ok(res) => vec![json_result(req_id, res)],
                    Err(msg) => vec![json_error(req_id, -32602, &msg)],
                }
            }
            _ => match id {
                Some(req_id) => vec![json_error(
                    req_id,
                    -32601,
                    &format!("method not found: {method}"),
                )],
                None => Vec::new(),
            },
        }
    }

    /// Runs a blocking stdio message loop until `exit` or clean EOF on `reader`.
    pub fn run_stdio<R: BufRead, W: Write>(
        &mut self,
        reader: &mut R,
        writer: &mut W,
    ) -> Result<(), ProtocolError> {
        while !self.should_exit {
            let Some(body) = decode_lsp_message(reader)? else {
                break;
            };
            let responses = self.handle_raw(&body);
            for resp in responses {
                let encoded = encode_lsp_message(&resp.to_json());
                writer.write_all(&encoded)?;
            }
            writer.flush()?;
        }
        Ok(())
    }

    fn handle_did_open(&mut self, params: Option<&JsonValue>) -> Option<JsonValue> {
        let td = params?.get("textDocument")?;
        let uri = td.get("uri")?.as_str()?.to_string();
        let version = td.get("version").and_then(|v| v.as_i64()).unwrap_or(0);
        let text = td.get("text")?.as_str()?.to_string();
        let doc = DocumentState::analyze(uri.clone(), version, text);
        let notif = publish_diagnostics(&doc);
        self.docs.insert(uri, doc);
        Some(notif)
    }

    fn handle_did_change(&mut self, params: Option<&JsonValue>) -> Option<JsonValue> {
        let p = params?;
        let td = p.get("textDocument")?;
        let uri = td.get("uri")?.as_str()?;
        let version = td.get("version").and_then(|v| v.as_i64());
        let changes = p.get("contentChanges")?.as_array()?;

        let doc = self.docs.get_mut(uri)?;
        let mut text = doc.text.clone();
        let mut line_index = doc.line_index.clone();

        for change in changes {
            let new_text = change.get("text").and_then(|t| t.as_str())?;
            if let Some(range_val) = change.get("range") {
                let range = parse_range(range_val).ok()?;
                let span = line_index.span(range)?;
                text.replace_range(span.start..span.end, new_text);
                line_index = LineIndex::new(&text);
            } else {
                text = new_text.to_string();
                line_index = LineIndex::new(&text);
            }
        }

        let new_version = version.unwrap_or(doc.version + 1);
        let updated = DocumentState::analyze(uri.to_string(), new_version, text);
        let notif = publish_diagnostics(&updated);
        *doc = updated;
        Some(notif)
    }

    fn handle_did_close(&mut self, params: Option<&JsonValue>) -> Option<JsonValue> {
        let uri = params?
            .get("textDocument")?
            .get("uri")?
            .as_str()?
            .to_string();
        self.docs.remove(&uri);
        Some(publish_empty_diagnostics(&uri))
    }

    fn handle_hover(&self, params: Option<&JsonValue>) -> Result<JsonValue, String> {
        let (uri, pos) = parse_text_doc_position(params)?;
        let Some(doc) = self.docs.get(uri) else {
            return Ok(JsonValue::Null);
        };
        let Some(offset) = doc.line_index.offset(pos) else {
            return Ok(JsonValue::Null);
        };
        let Some((occ, def)) = doc.symbols.lookup(offset) else {
            return Ok(JsonValue::Null);
        };
        let mut contents = BTreeMap::new();
        contents.insert(
            "kind".to_string(),
            JsonValue::String("markdown".to_string()),
        );
        contents.insert(
            "value".to_string(),
            JsonValue::String(def.hover_markdown.clone()),
        );

        let mut res = BTreeMap::new();
        res.insert("contents".to_string(), JsonValue::Object(contents));
        res.insert(
            "range".to_string(),
            range_to_json(doc.line_index.range(occ.span)),
        );
        Ok(JsonValue::Object(res))
    }

    fn handle_definition(&self, params: Option<&JsonValue>) -> Result<JsonValue, String> {
        let (uri, pos) = parse_text_doc_position(params)?;
        let Some(doc) = self.docs.get(uri) else {
            return Ok(JsonValue::Null);
        };
        let Some(offset) = doc.line_index.offset(pos) else {
            return Ok(JsonValue::Null);
        };
        let Some((_, def)) = doc.symbols.lookup(offset) else {
            return Ok(JsonValue::Null);
        };
        let mut res = BTreeMap::new();
        res.insert("uri".to_string(), JsonValue::String(doc.uri.clone()));
        res.insert(
            "range".to_string(),
            range_to_json(doc.line_index.range(def.def_span)),
        );
        Ok(JsonValue::Object(res))
    }
}

fn parse_text_doc_position(params: Option<&JsonValue>) -> Result<(&str, Position), String> {
    let p = params.ok_or_else(|| "missing params".to_string())?;
    let uri = p
        .get("textDocument")
        .and_then(|td| td.get("uri"))
        .and_then(|u| u.as_str())
        .ok_or_else(|| "missing textDocument.uri".to_string())?;
    let pos_val = p
        .get("position")
        .ok_or_else(|| "missing position".to_string())?;
    let pos = parse_position(pos_val)?;
    Ok((uri, pos))
}

fn parse_position(val: &JsonValue) -> Result<Position, String> {
    let line = val
        .get("line")
        .and_then(|v| v.as_u64())
        .and_then(|n| u32::try_from(n).ok())
        .ok_or_else(|| "invalid position.line".to_string())?;
    let character = val
        .get("character")
        .and_then(|v| v.as_u64())
        .and_then(|n| u32::try_from(n).ok())
        .ok_or_else(|| "invalid position.character".to_string())?;
    Ok(Position::new(line, character))
}

fn parse_range(val: &JsonValue) -> Result<Range, String> {
    let start = val
        .get("start")
        .ok_or_else(|| "missing range.start".to_string())
        .and_then(parse_position)?;
    let end = val
        .get("end")
        .ok_or_else(|| "missing range.end".to_string())
        .and_then(parse_position)?;
    Ok(Range::new(start, end))
}

fn position_to_json(pos: Position) -> JsonValue {
    let mut map = BTreeMap::new();
    map.insert("line".to_string(), JsonValue::Number(pos.line as f64));
    map.insert(
        "character".to_string(),
        JsonValue::Number(pos.character as f64),
    );
    JsonValue::Object(map)
}

fn range_to_json(range: Range) -> JsonValue {
    let mut map = BTreeMap::new();
    map.insert("start".to_string(), position_to_json(range.start));
    map.insert("end".to_string(), position_to_json(range.end));
    JsonValue::Object(map)
}

fn publish_diagnostics(doc: &DocumentState) -> JsonValue {
    let diag_vals: Vec<JsonValue> = doc
        .diagnostics
        .iter()
        .map(|d| {
            let mut m = BTreeMap::new();
            m.insert("range".to_string(), range_to_json(doc.line_index.range(d.span)));
            m.insert(
                "severity".to_string(),
                JsonValue::Number(d.severity.as_lsp_code() as f64),
            );
            m.insert("code".to_string(), JsonValue::String(d.code.clone()));
            m.insert("source".to_string(), JsonValue::String("minilang".to_string()));
            m.insert("message".to_string(), JsonValue::String(d.message.clone()));
            JsonValue::Object(m)
        })
        .collect();

    let mut params = BTreeMap::new();
    params.insert("uri".to_string(), JsonValue::String(doc.uri.clone()));
    params.insert(
        "version".to_string(),
        JsonValue::Number(doc.version as f64),
    );
    params.insert("diagnostics".to_string(), JsonValue::Array(diag_vals));

    json_notification("textDocument/publishDiagnostics", JsonValue::Object(params))
}

fn publish_empty_diagnostics(uri: &str) -> JsonValue {
    let mut params = BTreeMap::new();
    params.insert("uri".to_string(), JsonValue::String(uri.to_string()));
    params.insert("diagnostics".to_string(), JsonValue::Array(Vec::new()));
    json_notification("textDocument/publishDiagnostics", JsonValue::Object(params))
}

fn initialize_result() -> JsonValue {
    let mut caps = BTreeMap::new();
    caps.insert("textDocumentSync".to_string(), JsonValue::Number(2.0));
    caps.insert("hoverProvider".to_string(), JsonValue::Bool(true));
    caps.insert("definitionProvider".to_string(), JsonValue::Bool(true));

    let mut info = BTreeMap::new();
    info.insert("name".to_string(), JsonValue::String("minilang-lsp".to_string()));
    info.insert("version".to_string(), JsonValue::String("0.1.0".to_string()));

    let mut res = BTreeMap::new();
    res.insert("capabilities".to_string(), JsonValue::Object(caps));
    res.insert("serverInfo".to_string(), JsonValue::Object(info));
    JsonValue::Object(res)
}

fn json_result(id: JsonValue, result: JsonValue) -> JsonValue {
    let mut map = BTreeMap::new();
    map.insert("jsonrpc".to_string(), JsonValue::String("2.0".to_string()));
    map.insert("id".to_string(), id);
    map.insert("result".to_string(), result);
    JsonValue::Object(map)
}

fn json_error(id: JsonValue, code: i64, message: &str) -> JsonValue {
    let mut err = BTreeMap::new();
    err.insert("code".to_string(), JsonValue::Number(code as f64));
    err.insert("message".to_string(), JsonValue::String(message.to_string()));

    let mut map = BTreeMap::new();
    map.insert("jsonrpc".to_string(), JsonValue::String("2.0".to_string()));
    map.insert("id".to_string(), id);
    map.insert("error".to_string(), JsonValue::Object(err));
    JsonValue::Object(map)
}

fn json_notification(method: &str, params: JsonValue) -> JsonValue {
    let mut map = BTreeMap::new();
    map.insert("jsonrpc".to_string(), JsonValue::String("2.0".to_string()));
    map.insert("method".to_string(), JsonValue::String(method.to_string()));
    map.insert("params".to_string(), params);
    JsonValue::Object(map)
}
