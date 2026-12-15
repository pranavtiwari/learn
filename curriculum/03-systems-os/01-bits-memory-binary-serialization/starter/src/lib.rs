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

pub fn encode_uvarint(_value: u64, _out: &mut Vec<u8>) {
    todo!()
}

pub fn decode_uvarint(_input: &[u8], _offset: &mut usize) -> Result<u64, CodecError> {
    todo!()
}

pub fn encode_svarint(_value: i64, _out: &mut Vec<u8>) {
    todo!()
}

pub fn decode_svarint(_input: &[u8], _offset: &mut usize) -> Result<i64, CodecError> {
    todo!()
}

pub struct Writer {
    buf: Vec<u8>,
}

impl Writer {
    pub fn new() -> Self {
        todo!()
    }

    pub fn write_u8(&mut self, _b: u8) {
        todo!()
    }

    pub fn write_u16_le(&mut self, _v: u16) {
        todo!()
    }

    pub fn write_u32_le(&mut self, _v: u32) {
        todo!()
    }

    pub fn write_u64_le(&mut self, _v: u64) {
        todo!()
    }

    pub fn write_uvarint(&mut self, _v: u64) {
        todo!()
    }

    pub fn write_svarint(&mut self, _v: i64) {
        todo!()
    }

    pub fn write_bytes(&mut self, _bytes: &[u8]) {
        todo!()
    }

    pub fn len(&self) -> usize {
        todo!()
    }

    pub fn is_empty(&self) -> bool {
        todo!()
    }

    pub fn into_bytes(self) -> Vec<u8> {
        todo!()
    }

    pub fn as_slice(&self) -> &[u8] {
        todo!()
    }
}

pub struct Reader<'a> {
    buf: &'a [u8],
    pos: usize,
}

impl<'a> Reader<'a> {
    pub fn new(_buf: &'a [u8]) -> Self {
        todo!()
    }

    pub fn remaining(&self) -> usize {
        todo!()
    }

    pub fn position(&self) -> usize {
        todo!()
    }

    pub fn read_u8(&mut self) -> Result<u8, CodecError> {
        todo!()
    }

    pub fn read_u16_le(&mut self) -> Result<u16, CodecError> {
        todo!()
    }

    pub fn read_u32_le(&mut self) -> Result<u32, CodecError> {
        todo!()
    }

    pub fn read_u64_le(&mut self) -> Result<u64, CodecError> {
        todo!()
    }

    pub fn read_uvarint(&mut self) -> Result<u64, CodecError> {
        todo!()
    }

    pub fn read_svarint(&mut self) -> Result<i64, CodecError> {
        todo!()
    }

    pub fn read_bytes(&mut self, _n: usize) -> Result<&'a [u8], CodecError> {
        todo!()
    }
}

pub fn crc16_ccitt(_data: &[u8]) -> u16 {
    todo!()
}

pub fn encode_record(_tag: u8, _payload: &[u8]) -> Vec<u8> {
    todo!()
}

pub fn decode_record(_input: &[u8]) -> Result<(u8, Vec<u8>, usize), CodecError> {
    todo!()
}
