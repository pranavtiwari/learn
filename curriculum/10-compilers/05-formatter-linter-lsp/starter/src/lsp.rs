use std::fmt;
use std::io::{self, BufRead, Write};

use crate::json::{JsonError, JsonValue};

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
pub fn encode_lsp_message(_body: &str) -> Vec<u8> {
    todo!("implement encode_lsp_message")
}

/// Reads a single `Content-Length`-framed LSP message from `reader`.
pub fn decode_lsp_message<R: BufRead>(_reader: &mut R) -> Result<Option<String>, ProtocolError> {
    todo!("implement decode_lsp_message")
}

/// Stateful in-memory LSP server handling JSON-RPC requests and notifications.
pub struct LspServer {
    _private: (),
}

impl Default for LspServer {
    fn default() -> Self {
        Self::new()
    }
}

impl LspServer {
    pub fn new() -> Self {
        Self { _private: () }
    }

    pub fn is_shutdown(&self) -> bool {
        todo!("implement LspServer::is_shutdown")
    }

    pub fn should_exit(&self) -> bool {
        todo!("implement LspServer::should_exit")
    }

    pub fn document_text(&self, _uri: &str) -> Option<&str> {
        todo!("implement LspServer::document_text")
    }

    pub fn open_documents(&self) -> Vec<&str> {
        todo!("implement LspServer::open_documents")
    }

    pub fn handle_raw(&mut self, _raw_json: &str) -> Vec<JsonValue> {
        todo!("implement LspServer::handle_raw")
    }

    pub fn handle_message(&mut self, _msg: &JsonValue) -> Vec<JsonValue> {
        todo!("implement LspServer::handle_message")
    }

    pub fn run_stdio<R: BufRead, W: Write>(
        &mut self,
        _reader: &mut R,
        _writer: &mut W,
    ) -> Result<(), ProtocolError> {
        todo!("implement LspServer::run_stdio")
    }
}
