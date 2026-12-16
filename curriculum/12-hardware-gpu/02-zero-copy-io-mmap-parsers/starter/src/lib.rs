//! TODO: implement the zero-copy parser. See README for the wire format and API.
use std::fmt;
use std::path::Path;

pub const HEADER_LEN: usize = 5;
pub const MAX_PAYLOAD: u32 = 1 << 20;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Record<'a> {
    pub kind: u8,
    pub payload: &'a [u8],
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ParseError {
    TruncatedHeader { offset: usize, remaining: usize },
    TruncatedPayload { offset: usize, needed: usize, remaining: usize },
    PayloadTooLarge { offset: usize, len: u32 },
    LengthOverflow { offset: usize },
}
impl fmt::Display for ParseError {
    fn fmt(&self, _f: &mut fmt::Formatter<'_>) -> fmt::Result { todo!("implement Display for ParseError") }
}
impl std::error::Error for ParseError {}

/// mmap-style source: a contiguous, read-only byte view. A real `mmap`
/// backend would hand back the kernel mapping; here any `&[u8]` qualifies.
pub trait MappedSource {
    fn as_slice(&self) -> &[u8];
    fn len(&self) -> usize { todo!("implement MappedSource::len") }
    fn is_empty(&self) -> bool { todo!("implement MappedSource::is_empty") }
}

pub struct SliceSource<'a> {
    data: &'a [u8],
}
impl<'a> SliceSource<'a> {
    pub fn new(_data: &'a [u8]) -> Self { todo!("implement SliceSource::new") }
    pub fn data(&self) -> &'a [u8] { todo!("implement SliceSource::data") }
}
pub struct OwnedSource {
    data: Vec<u8>,
}
impl OwnedSource {
    pub fn new(_data: Vec<u8>) -> Self { todo!("implement OwnedSource::new") }
    pub fn from_file(_path: &Path) -> std::io::Result<Self> { todo!("implement OwnedSource::from_file") }
    pub fn data(&self) -> &[u8] { todo!("implement OwnedSource::data") }
    pub fn into_vec(self) -> Vec<u8> { todo!("implement OwnedSource::into_vec") }
}

pub struct Cursor<'a> {
    data: &'a [u8],
    offset: usize,
}
impl<'a> Cursor<'a> {
    pub fn new(_data: &'a [u8]) -> Self { todo!("implement Cursor::new") }
    pub fn offset(&self) -> usize { todo!("implement Cursor::offset") }
    pub fn remaining(&self) -> &'a [u8] { todo!("implement Cursor::remaining") }
    pub fn is_exhausted(&self) -> bool { todo!("implement Cursor::is_exhausted") }
    pub fn next_record(&mut self) -> Result<Option<Record<'a>>, ParseError> { todo!("implement Cursor::next_record") }
    pub fn peek_kind(&self) -> Result<Option<u8>, ParseError> { todo!("implement Cursor::peek_kind") }
    pub fn skip_record(&mut self) -> Result<bool, ParseError> { todo!("implement Cursor::skip_record") }
}

pub fn parse_all<'a>(_data: &'a [u8]) -> Result<Vec<Record<'a>>, ParseError> { todo!("implement parse_all") }
pub fn count_records(_data: &[u8]) -> Result<usize, ParseError> { todo!("implement count_records") }
pub fn sum_payload_len(_data: &[u8]) -> Result<u64, ParseError> { todo!("implement sum_payload_len") }
pub fn find_kind<'a>(_data: &'a [u8], _kind: u8) -> Result<Option<Record<'a>>, ParseError> { todo!("implement find_kind") }
pub fn write_record(_out: &mut Vec<u8>, _kind: u8, _payload: &[u8]) -> Result<usize, ParseError> { todo!("implement write_record") }
pub fn parse_mapped<'a, S: MappedSource + ?Sized>(_src: &'a S) -> Result<Vec<Record<'a>>, ParseError> { todo!("implement parse_mapped") }
pub fn cursor_for<'a, S: MappedSource + ?Sized>(_src: &'a S) -> Cursor<'a> { todo!("implement cursor_for") }
pub fn parts_total_len(_parts: &[&[u8]]) -> Option<usize> { todo!("implement parts_total_len") }
pub fn count_parts(_parts: &[&[u8]]) -> Result<usize, ParseError> { todo!("implement count_parts") }
pub fn scan_parts(_parts: &[&[u8]], _kind: u8) -> Result<Option<(usize, usize)>, ParseError> { todo!("implement scan_parts") }
