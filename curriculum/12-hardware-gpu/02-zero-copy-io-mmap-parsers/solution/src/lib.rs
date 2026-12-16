//! Zero-copy streaming binary parser and vectored slice scanner.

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
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ParseError::TruncatedHeader { offset, remaining } => write!(
                f,
                "truncated header at offset {offset}: expected {HEADER_LEN} bytes, found {remaining}"
            ),
            ParseError::TruncatedPayload {
                offset,
                needed,
                remaining,
            } => write!(
                f,
                "truncated payload at offset {offset}: needed {needed} bytes, found {remaining}"
            ),
            ParseError::PayloadTooLarge { offset, len } => write!(
                f,
                "payload length {len} at offset {offset} exceeds MAX_PAYLOAD ({MAX_PAYLOAD})"
            ),
            ParseError::LengthOverflow { offset } => {
                write!(f, "length overflow at offset {offset}")
            }
        }
    }
}

impl std::error::Error for ParseError {}

/// mmap-style source: a contiguous, read-only byte view. A real `mmap`
/// backend would hand back the kernel mapping; here any `&[u8]` qualifies.
pub trait MappedSource {
    fn as_slice(&self) -> &[u8];

    fn len(&self) -> usize {
        self.as_slice().len()
    }

    fn is_empty(&self) -> bool {
        self.as_slice().is_empty()
    }
}

pub struct SliceSource<'a> {
    data: &'a [u8],
}

impl<'a> SliceSource<'a> {
    pub fn new(data: &'a [u8]) -> Self {
        Self { data }
    }

    pub fn data(&self) -> &'a [u8] {
        self.data
    }
}

impl<'a> MappedSource for SliceSource<'a> {
    fn as_slice(&self) -> &[u8] {
        self.data
    }
}

pub struct OwnedSource {
    data: Vec<u8>,
}

impl OwnedSource {
    pub fn new(data: Vec<u8>) -> Self {
        Self { data }
    }

    pub fn from_file(path: &Path) -> std::io::Result<Self> {
        std::fs::read(path).map(Self::new)
    }

    pub fn data(&self) -> &[u8] {
        &self.data
    }

    pub fn into_vec(self) -> Vec<u8> {
        self.data
    }
}

impl MappedSource for OwnedSource {
    fn as_slice(&self) -> &[u8] {
        &self.data
    }
}

pub struct Cursor<'a> {
    data: &'a [u8],
    offset: usize,
}

impl<'a> Cursor<'a> {
    pub fn new(data: &'a [u8]) -> Self {
        Self { data, offset: 0 }
    }

    pub fn offset(&self) -> usize {
        self.offset
    }

    pub fn remaining(&self) -> &'a [u8] {
        &self.data[self.offset..]
    }

    pub fn is_exhausted(&self) -> bool {
        self.offset >= self.data.len()
    }

    fn inspect_next(&self) -> Result<Option<(u8, usize, usize)>, ParseError> {
        if self.is_exhausted() {
            return Ok(None);
        }
        let rem = self.remaining();
        if rem.len() < HEADER_LEN {
            return Err(ParseError::TruncatedHeader {
                offset: self.offset,
                remaining: rem.len(),
            });
        }
        let kind = rem[0];
        let raw_len = u32::from_le_bytes([rem[1], rem[2], rem[3], rem[4]]);
        if raw_len > MAX_PAYLOAD {
            return Err(ParseError::PayloadTooLarge {
                offset: self.offset,
                len: raw_len,
            });
        }
        let payload_len = usize::try_from(raw_len)
            .map_err(|_| ParseError::LengthOverflow { offset: self.offset })?;
        let payload_start = self
            .offset
            .checked_add(HEADER_LEN)
            .ok_or(ParseError::LengthOverflow { offset: self.offset })?;
        let end = payload_start
            .checked_add(payload_len)
            .ok_or(ParseError::LengthOverflow { offset: self.offset })?;
        let avail = rem.len() - HEADER_LEN;
        if avail < payload_len {
            return Err(ParseError::TruncatedPayload {
                offset: self.offset,
                needed: payload_len,
                remaining: avail,
            });
        }
        Ok(Some((kind, payload_start, end)))
    }

    pub fn next_record(&mut self) -> Result<Option<Record<'a>>, ParseError> {
        let Some((kind, payload_start, end)) = self.inspect_next()? else {
            return Ok(None);
        };
        self.offset = end;
        Ok(Some(Record {
            kind,
            payload: &self.data[payload_start..end],
        }))
    }

    pub fn peek_kind(&self) -> Result<Option<u8>, ParseError> {
        Ok(self.inspect_next()?.map(|(kind, _, _)| kind))
    }

    pub fn skip_record(&mut self) -> Result<bool, ParseError> {
        let Some((_, _, end)) = self.inspect_next()? else {
            return Ok(false);
        };
        self.offset = end;
        Ok(true)
    }
}

pub fn parse_all<'a>(data: &'a [u8]) -> Result<Vec<Record<'a>>, ParseError> {
    let mut cursor = Cursor::new(data);
    let mut records = Vec::new();
    while let Some(rec) = cursor.next_record()? {
        records.push(rec);
    }
    Ok(records)
}

pub fn count_records(data: &[u8]) -> Result<usize, ParseError> {
    let mut cursor = Cursor::new(data);
    let mut count = 0usize;
    while cursor.skip_record()? {
        count += 1;
    }
    Ok(count)
}

pub fn sum_payload_len(data: &[u8]) -> Result<u64, ParseError> {
    let mut cursor = Cursor::new(data);
    let mut total = 0u64;
    while let Some(rec) = cursor.next_record()? {
        total += rec.payload.len() as u64;
    }
    Ok(total)
}

pub fn find_kind<'a>(data: &'a [u8], kind: u8) -> Result<Option<Record<'a>>, ParseError> {
    let mut cursor = Cursor::new(data);
    while let Some(rec) = cursor.next_record()? {
        if rec.kind == kind {
            return Ok(Some(rec));
        }
    }
    Ok(None)
}

pub fn write_record(out: &mut Vec<u8>, kind: u8, payload: &[u8]) -> Result<usize, ParseError> {
    let offset = out.len();
    let len_u32 = u32::try_from(payload.len())
        .map_err(|_| ParseError::LengthOverflow { offset })?;
    if len_u32 > MAX_PAYLOAD {
        return Err(ParseError::PayloadTooLarge {
            offset,
            len: len_u32,
        });
    }
    let frame_len = HEADER_LEN
        .checked_add(payload.len())
        .ok_or(ParseError::LengthOverflow { offset })?;
    if offset.checked_add(frame_len).is_none() {
        return Err(ParseError::LengthOverflow { offset });
    }
    out.reserve(frame_len);
    out.push(kind);
    out.extend_from_slice(&len_u32.to_le_bytes());
    out.extend_from_slice(payload);
    Ok(frame_len)
}

pub fn parse_mapped<'a, S: MappedSource + ?Sized>(src: &'a S) -> Result<Vec<Record<'a>>, ParseError> {
    parse_all(src.as_slice())
}

pub fn cursor_for<'a, S: MappedSource + ?Sized>(src: &'a S) -> Cursor<'a> {
    Cursor::new(src.as_slice())
}

pub fn parts_total_len(parts: &[&[u8]]) -> Option<usize> {
    let mut total = 0usize;
    for part in parts {
        total = total.checked_add(part.len())?;
    }
    Some(total)
}

struct PartsReader<'a> {
    parts: &'a [&'a [u8]],
    part_idx: usize,
    byte_idx: usize,
    global_offset: usize,
}

impl<'a> PartsReader<'a> {
    fn new(parts: &'a [&'a [u8]]) -> Self {
        Self {
            parts,
            part_idx: 0,
            byte_idx: 0,
            global_offset: 0,
        }
    }

    fn normalize(&mut self) {
        while self.part_idx < self.parts.len()
            && self.byte_idx >= self.parts[self.part_idx].len()
        {
            self.part_idx += 1;
            self.byte_idx = 0;
        }
    }

    fn next_frame(&mut self) -> Result<Option<(u8, usize, usize)>, ParseError> {
        self.normalize();
        if self.part_idx >= self.parts.len() {
            return Ok(None);
        }

        let start_part = self.part_idx;
        let start_in_part = self.byte_idx;
        let start_global = self.global_offset;

        let mut hdr = [0u8; HEADER_LEN];
        let mut read = 0usize;
        while read < HEADER_LEN {
            self.normalize();
            if self.part_idx >= self.parts.len() {
                return Err(ParseError::TruncatedHeader {
                    offset: start_global,
                    remaining: read,
                });
            }
            let slice = &self.parts[self.part_idx][self.byte_idx..];
            let take = (HEADER_LEN - read).min(slice.len());
            hdr[read..read + take].copy_from_slice(&slice[..take]);
            read += take;
            self.byte_idx += take;
            self.global_offset = self
                .global_offset
                .checked_add(take)
                .ok_or(ParseError::LengthOverflow { offset: start_global })?;
        }

        let kind = hdr[0];
        let raw_len = u32::from_le_bytes([hdr[1], hdr[2], hdr[3], hdr[4]]);
        if raw_len > MAX_PAYLOAD {
            return Err(ParseError::PayloadTooLarge {
                offset: start_global,
                len: raw_len,
            });
        }
        let payload_len = usize::try_from(raw_len)
            .map_err(|_| ParseError::LengthOverflow { offset: start_global })?;
        if start_global
            .checked_add(HEADER_LEN)
            .and_then(|n| n.checked_add(payload_len))
            .is_none()
        {
            return Err(ParseError::LengthOverflow { offset: start_global });
        }

        let mut skipped = 0usize;
        while skipped < payload_len {
            self.normalize();
            if self.part_idx >= self.parts.len() {
                return Err(ParseError::TruncatedPayload {
                    offset: start_global,
                    needed: payload_len,
                    remaining: skipped,
                });
            }
            let avail = self.parts[self.part_idx].len() - self.byte_idx;
            let take = (payload_len - skipped).min(avail);
            skipped += take;
            self.byte_idx += take;
            self.global_offset += take;
        }

        Ok(Some((kind, start_part, start_in_part)))
    }
}

pub fn count_parts(parts: &[&[u8]]) -> Result<usize, ParseError> {
    let mut reader = PartsReader::new(parts);
    let mut count = 0usize;
    while reader.next_frame()?.is_some() {
        count += 1;
    }
    Ok(count)
}

pub fn scan_parts(parts: &[&[u8]], kind: u8) -> Result<Option<(usize, usize)>, ParseError> {
    let mut reader = PartsReader::new(parts);
    while let Some((rec_kind, part_idx, offset_in_part)) = reader.next_frame()? {
        if rec_kind == kind {
            return Ok(Some((part_idx, offset_in_part)));
        }
    }
    Ok(None)
}
