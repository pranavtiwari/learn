use std::fmt;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CodecError {
    UnexpectedEof,
    InvalidVarint,
    Overflow,
    CrcMismatch,
    InvalidLength,
}

impl fmt::Display for CodecError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let msg = match self {
            CodecError::UnexpectedEof => "unexpected end of input",
            CodecError::InvalidVarint => "invalid varint encoding",
            CodecError::Overflow => "integer overflow in varint encoding",
            CodecError::CrcMismatch => "CRC mismatch",
            CodecError::InvalidLength => "invalid length field",
        };
        f.write_str(msg)
    }
}

impl std::error::Error for CodecError {}

pub fn encode_uvarint(value: u64, out: &mut Vec<u8>) {
    let mut v = value;
    loop {
        let mut byte = (v & 0x7f) as u8;
        v >>= 7;
        if v != 0 {
            byte |= 0x80;
        }
        out.push(byte);
        if v == 0 {
            break;
        }
    }
}

pub fn decode_uvarint(input: &[u8], offset: &mut usize) -> Result<u64, CodecError> {
    let mut result: u64 = 0;
    let mut shift: u32 = 0;
    let mut count: usize = 0;
    loop {
        if *offset >= input.len() {
            return Err(CodecError::UnexpectedEof);
        }
        let byte = input[*offset];
        *offset += 1;
        count += 1;
        let payload = (byte & 0x7f) as u64;
        if count == 10 {
            // 9 bytes hold 63 bits; the 10th may only contribute bit 63.
            if byte & 0x80 != 0 {
                return Err(CodecError::InvalidVarint);
            }
            if payload > 1 {
                return Err(CodecError::Overflow);
            }
            result |= payload << shift;
            return Ok(result);
        }
        result |= payload << shift;
        if byte & 0x80 == 0 {
            return Ok(result);
        }
        shift += 7;
        if count >= 10 {
            return Err(CodecError::InvalidVarint);
        }
    }
}

pub fn encode_svarint(value: i64, out: &mut Vec<u8>) {
    let zigzag = ((value as u64) << 1) ^ ((value >> 63) as u64);
    encode_uvarint(zigzag, out);
}

pub fn decode_svarint(input: &[u8], offset: &mut usize) -> Result<i64, CodecError> {
    let n = decode_uvarint(input, offset)?;
    let v = (n >> 1) as i64 ^ -((n & 1) as i64);
    Ok(v)
}

#[derive(Default)]
pub struct Writer {
    buf: Vec<u8>,
}

impl Writer {
    pub fn new() -> Self {
        Writer { buf: Vec::new() }
    }

    pub fn write_u8(&mut self, b: u8) {
        self.buf.push(b);
    }

    pub fn write_u16_le(&mut self, v: u16) {
        self.buf.extend_from_slice(&v.to_le_bytes());
    }

    pub fn write_u32_le(&mut self, v: u32) {
        self.buf.extend_from_slice(&v.to_le_bytes());
    }

    pub fn write_u64_le(&mut self, v: u64) {
        self.buf.extend_from_slice(&v.to_le_bytes());
    }

    pub fn write_uvarint(&mut self, v: u64) {
        encode_uvarint(v, &mut self.buf);
    }

    pub fn write_svarint(&mut self, v: i64) {
        encode_svarint(v, &mut self.buf);
    }

    pub fn write_bytes(&mut self, bytes: &[u8]) {
        self.buf.extend_from_slice(bytes);
    }

    pub fn len(&self) -> usize {
        self.buf.len()
    }

    pub fn is_empty(&self) -> bool {
        self.buf.is_empty()
    }

    pub fn into_bytes(self) -> Vec<u8> {
        self.buf
    }

    pub fn as_slice(&self) -> &[u8] {
        &self.buf
    }
}

pub struct Reader<'a> {
    buf: &'a [u8],
    pos: usize,
}

impl<'a> Reader<'a> {
    pub fn new(buf: &'a [u8]) -> Self {
        Reader { buf, pos: 0 }
    }

    pub fn remaining(&self) -> usize {
        self.buf.len() - self.pos
    }

    pub fn position(&self) -> usize {
        self.pos
    }

    pub fn read_u8(&mut self) -> Result<u8, CodecError> {
        let b = *self.buf.get(self.pos).ok_or(CodecError::UnexpectedEof)?;
        self.pos += 1;
        Ok(b)
    }

    pub fn read_u16_le(&mut self) -> Result<u16, CodecError> {
        let b = self.read_bytes(2)?;
        Ok(u16::from_le_bytes([b[0], b[1]]))
    }

    pub fn read_u32_le(&mut self) -> Result<u32, CodecError> {
        let b = self.read_bytes(4)?;
        Ok(u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }

    pub fn read_u64_le(&mut self) -> Result<u64, CodecError> {
        let b = self.read_bytes(8)?;
        let mut arr = [0u8; 8];
        arr.copy_from_slice(b);
        Ok(u64::from_le_bytes(arr))
    }

    pub fn read_uvarint(&mut self) -> Result<u64, CodecError> {
        decode_uvarint(self.buf, &mut self.pos)
    }

    pub fn read_svarint(&mut self) -> Result<i64, CodecError> {
        decode_svarint(self.buf, &mut self.pos)
    }

    pub fn read_bytes(&mut self, n: usize) -> Result<&'a [u8], CodecError> {
        if self.remaining() < n {
            return Err(CodecError::UnexpectedEof);
        }
        let start = self.pos;
        self.pos += n;
        Ok(&self.buf[start..start + n])
    }
}

pub fn crc16_ccitt(data: &[u8]) -> u16 {
    let mut crc: u16 = 0xffff;
    for &byte in data {
        crc ^= (byte as u16) << 8;
        for _ in 0..8 {
            if crc & 0x8000 != 0 {
                crc = (crc << 1) ^ 0x1021;
            } else {
                crc <<= 1;
            }
        }
    }
    crc
}

pub fn encode_record(tag: u8, payload: &[u8]) -> Vec<u8> {
    let payload_len = u32::try_from(payload.len() + 1).expect("payload too large for u32 length");
    let mut out = Vec::with_capacity(4 + payload_len as usize + 2);
    out.extend_from_slice(&payload_len.to_le_bytes());
    out.push(tag);
    out.extend_from_slice(payload);
    let crc = crc16_ccitt(&out[4..]);
    out.extend_from_slice(&crc.to_le_bytes());
    out
}

pub fn decode_record(input: &[u8]) -> Result<(u8, Vec<u8>, usize), CodecError> {
    if input.len() < 4 {
        return Err(CodecError::UnexpectedEof);
    }
    let payload_len = u32::from_le_bytes([input[0], input[1], input[2], input[3]]) as usize;
    if payload_len < 1 {
        return Err(CodecError::InvalidLength);
    }
    let total = 4usize
        .checked_add(payload_len)
        .and_then(|v| v.checked_add(2))
        .ok_or(CodecError::InvalidLength)?;
    if input.len() < total {
        return Err(CodecError::UnexpectedEof);
    }
    let tag = input[4];
    let payload_start = 5;
    let payload_end = 4 + payload_len;
    let payload = input[payload_start..payload_end].to_vec();
    let stored_crc = u16::from_le_bytes([input[payload_end], input[payload_end + 1]]);
    let computed_crc = crc16_ccitt(&input[4..payload_end]);
    if stored_crc != computed_crc {
        return Err(CodecError::CrcMismatch);
    }
    Ok((tag, payload, total))
}
