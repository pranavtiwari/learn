use binary_codec::{
    crc16_ccitt, decode_record, decode_svarint, decode_uvarint, encode_record, encode_svarint,
    encode_uvarint, CodecError, Reader, Writer,
};

fn enc_u(v: u64) -> Vec<u8> {
    let mut out = Vec::new();
    encode_uvarint(v, &mut out);
    out
}

fn enc_s(v: i64) -> Vec<u8> {
    let mut out = Vec::new();
    encode_svarint(v, &mut out);
    out
}

fn dec_u(bytes: &[u8]) -> u64 {
    let mut off = 0;
    let v = decode_uvarint(bytes, &mut off).unwrap();
    assert_eq!(off, bytes.len());
    v
}

fn dec_s(bytes: &[u8]) -> i64 {
    let mut off = 0;
    let v = decode_svarint(bytes, &mut off).unwrap();
    assert_eq!(off, bytes.len());
    v
}

// Simple deterministic LCG (no rand crate).
struct Lcg(u64);
impl Lcg {
    fn next(&mut self) -> u64 {
        self.0 = self
            .0
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        self.0 >> 11
    }
}

#[test]
fn uvarint_known_vectors() {
    assert_eq!(enc_u(0), vec![0u8]);
    assert_eq!(enc_u(1), vec![1u8]);
    assert_eq!(enc_u(127), vec![0x7f]);
    assert_eq!(enc_u(128), vec![0x80, 0x01]);
    assert_eq!(enc_u(300), vec![0xac, 0x02]);

    assert_eq!(dec_u(&[0]), 0);
    assert_eq!(dec_u(&[1]), 1);
    assert_eq!(dec_u(&[0x7f]), 127);
    assert_eq!(dec_u(&[0x80, 0x01]), 128);
    assert_eq!(dec_u(&[0xac, 0x02]), 300);
}

#[test]
fn uvarint_max_roundtrip_and_length() {
    let enc = enc_u(u64::MAX);
    assert_eq!(enc.len(), 10);
    assert_eq!(dec_u(&enc), u64::MAX);
    // 2^63 and boundaries
    for v in [2u64, 63, 64, 127, 128, 255, 16383, 16384, 1 << 32, (1u64 << 63) - 1, 1u64 << 63] {
        assert_eq!(dec_u(&enc_u(v)), v);
    }
}

#[test]
fn uvarint_roundtrip_lcg() {
    let mut rng = Lcg(0x1234_5678_9abc_def0);
    for _ in 0..2000 {
        let v = rng.next();
        assert_eq!(dec_u(&enc_u(v)), v);
    }
}

#[test]
fn svarint_zigzag_vectors() {
    // zigzag: 0->0, -1->1, 1->2, -2->3, i64::MIN->u64::MAX, i64::MAX->u64::MAX-1
    assert_eq!(enc_s(0), vec![0u8]);
    assert_eq!(enc_s(-1), vec![1u8]);
    assert_eq!(enc_s(1), vec![2u8]);
    assert_eq!(enc_s(-2), vec![3u8]);
    assert_eq!(dec_s(&enc_s(i64::MIN)), i64::MIN);
    assert_eq!(dec_s(&enc_s(i64::MAX)), i64::MAX);
    // encodings equal uvarint of zigzag-mapped values
    assert_eq!(enc_s(i64::MIN), enc_u(u64::MAX));
    assert_eq!(enc_s(i64::MAX), enc_u(u64::MAX - 1));
    assert_eq!(enc_s(-1), enc_u(1));
    for v in [-1i64, 1, -2, 2, -63, 63, -64, 64, -1000, 1000, i64::MIN + 1, i64::MAX - 1] {
        assert_eq!(dec_s(&enc_s(v)), v);
    }
}

#[test]
fn svarint_roundtrip_lcg() {
    let mut rng = Lcg(0xdead_beef_cafe_f00d);
    for _ in 0..2000 {
        let v = rng.next() as i64;
        assert_eq!(dec_s(&enc_s(v)), v);
        let v2 = -(rng.next() as i64);
        assert_eq!(dec_s(&enc_s(v2)), v2);
    }
}

#[test]
fn varint_truncated_is_eof() {
    let mut off = 0;
    assert_eq!(decode_uvarint(&[], &mut off), Err(CodecError::UnexpectedEof));
    let mut off = 0;
    assert_eq!(
        decode_uvarint(&[0x80], &mut off),
        Err(CodecError::UnexpectedEof)
    );
    let mut off = 0;
    assert_eq!(
        decode_uvarint(&[0x80, 0x80, 0x80], &mut off),
        Err(CodecError::UnexpectedEof)
    );
    let mut off = 0;
    assert!(decode_svarint(&[0xff], &mut off).is_err());
}

#[test]
fn varint_overflow_is_err() {
    // 11 bytes: continuation set on 10th byte
    let eleven = [0x80u8, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x01];
    let mut off = 0;
    assert!(decode_uvarint(&eleven, &mut off).is_err());

    // 10th byte payload > 1 => bits beyond 64
    let mut bad = vec![0xffu8; 9];
    bad.push(0x02);
    let mut off = 0;
    assert!(decode_uvarint(&bad, &mut off).is_err());
    let mut bad2 = vec![0xffu8; 9];
    bad2.push(0x7f);
    let mut off = 0;
    assert!(decode_uvarint(&bad2, &mut off).is_err());
}

#[test]
fn decode_advances_offset_concatenated() {
    let mut buf = Vec::new();
    encode_uvarint(300, &mut buf);
    encode_uvarint(0, &mut buf);
    encode_uvarint(u64::MAX, &mut buf);
    encode_svarint(-42, &mut buf);
    encode_uvarint(127, &mut buf);

    let mut off = 0;
    assert_eq!(decode_uvarint(&buf, &mut off).unwrap(), 300);
    assert_eq!(off, 2);
    assert_eq!(decode_uvarint(&buf, &mut off).unwrap(), 0);
    assert_eq!(decode_uvarint(&buf, &mut off).unwrap(), u64::MAX);
    assert_eq!(decode_svarint(&buf, &mut off).unwrap(), -42);
    assert_eq!(decode_uvarint(&buf, &mut off).unwrap(), 127);
    assert_eq!(off, buf.len());
}

#[test]
fn writer_reader_endian() {
    let mut w = Writer::new();
    assert!(w.is_empty());
    assert_eq!(w.len(), 0);
    w.write_u32_le(0x1234_5678);
    assert_eq!(w.as_slice(), &[0x78, 0x56, 0x34, 0x12]);
    w.write_u16_le(0xbeef);
    assert_eq!(&w.as_slice()[4..], &[0xef, 0xbe]);
    w.write_u64_le(0x0102_0304_0506_0708);
    assert_eq!(&w.as_slice()[6..], &[0x08, 0x07, 0x06, 0x05, 0x04, 0x03, 0x02, 0x01]);
    w.write_u8(0xaa);
    w.write_bytes(b"hi");
    w.write_uvarint(300);
    w.write_svarint(-1);
    assert!(!w.is_empty());
    assert_eq!(w.len(), w.as_slice().len());

    let bytes = w.into_bytes();
    let mut r = Reader::new(&bytes);
    assert_eq!(r.read_u32_le().unwrap(), 0x1234_5678);
    assert_eq!(r.read_u16_le().unwrap(), 0xbeef);
    assert_eq!(r.read_u64_le().unwrap(), 0x0102_0304_0506_0708);
    assert_eq!(r.read_u8().unwrap(), 0xaa);
    assert_eq!(r.read_bytes(2).unwrap(), b"hi");
    assert_eq!(r.read_uvarint().unwrap(), 300);
    assert_eq!(r.read_svarint().unwrap(), -1);
    assert_eq!(r.remaining(), 0);
    assert_eq!(r.position(), bytes.len());
    assert_eq!(r.read_u8(), Err(CodecError::UnexpectedEof));
}

#[test]
fn reader_eof_and_bounds() {
    let data = [1u8, 2, 3];
    let mut r = Reader::new(&data);
    assert_eq!(r.remaining(), 3);
    assert_eq!(r.position(), 0);
    assert!(r.read_bytes(4).is_err());
    // failed read must not advance (or at least subsequent valid read works from start if not advanced;
    // spec only requires Err — check position unchanged is the sane contract)
    assert_eq!(r.position(), 0);
    assert_eq!(r.read_bytes(3).unwrap(), &[1, 2, 3]);
    assert_eq!(r.read_u8(), Err(CodecError::UnexpectedEof));
    assert_eq!(r.read_u16_le(), Err(CodecError::UnexpectedEof));
    assert_eq!(r.read_u32_le(), Err(CodecError::UnexpectedEof));
    assert_eq!(r.read_u64_le(), Err(CodecError::UnexpectedEof));
    assert_eq!(r.read_uvarint(), Err(CodecError::UnexpectedEof));

    // truncated multi-byte
    let short = [0x01u8, 0x02];
    let mut r2 = Reader::new(&short);
    assert_eq!(r2.read_u32_le(), Err(CodecError::UnexpectedEof));

    // truncated varint via reader
    let trunc = [0x80u8];
    let mut r3 = Reader::new(&trunc);
    assert_eq!(r3.read_uvarint(), Err(CodecError::UnexpectedEof));
}

#[test]
fn crc16_ccitt_vectors() {
    assert_eq!(crc16_ccitt(b"123456789"), 0x29b1);
    assert_eq!(crc16_ccitt(b""), 0xffff);
    // sanity: different data differs, stable
    assert_ne!(crc16_ccitt(b"123456789"), crc16_ccitt(b"123456788"));
    assert_eq!(crc16_ccitt(b"123456789"), crc16_ccitt(b"123456789"));
}

#[test]
fn record_roundtrip_and_consumed() {
    let frame = encode_record(7, b"hello");
    // payload_len = 1+5=6, total = 4+6+2=12
    assert_eq!(frame.len(), 12);
    assert_eq!(u32::from_le_bytes([frame[0], frame[1], frame[2], frame[3]]), 6);
    assert_eq!(frame[4], 7);
    assert_eq!(&frame[5..10], b"hello");

    let (tag, payload, consumed) = decode_record(&frame).unwrap();
    assert_eq!(tag, 7);
    assert_eq!(payload, b"hello");
    assert_eq!(consumed, 12);
    assert_eq!(consumed, frame.len());
}

#[test]
fn record_empty_payload_and_trailing_bytes() {
    let frame = encode_record(0, b"");
    assert_eq!(frame.len(), 7); // 4 + 1 + 0 + 2
    let (tag, payload, consumed) = decode_record(&frame).unwrap();
    assert_eq!(tag, 0);
    assert_eq!(payload, Vec::<u8>::new());
    assert_eq!(consumed, 7);

    // trailing bytes allowed; consumed reports only this frame
    let mut with_trailing = frame.clone();
    with_trailing.extend_from_slice(b"NEXT");
    let (t2, p2, c2) = decode_record(&with_trailing).unwrap();
    assert_eq!((t2, p2, c2), (0, Vec::new(), 7));

    // two concatenated records
    let a = encode_record(1, b"a");
    let b = encode_record(2, b"bb");
    let mut both = a.clone();
    both.extend_from_slice(&b);
    let (ta, pa, ca) = decode_record(&both).unwrap();
    assert_eq!((ta, pa), (1, b"a".to_vec()));
    let (tb, pb, cb) = decode_record(&both[ca..]).unwrap();
    assert_eq!((tb, pb), (2, b"bb".to_vec()));
    assert_eq!(ca + cb, both.len());
}

#[test]
fn record_corruption_and_truncation() {
    let mut frame = encode_record(3, b"payload");
    // corrupt a payload byte
    frame[5] ^= 0xff;
    assert_eq!(decode_record(&frame), Err(CodecError::CrcMismatch));

    let mut frame2 = encode_record(3, b"payload");
    // corrupt tag
    frame2[4] ^= 0x01;
    assert_eq!(decode_record(&frame2), Err(CodecError::CrcMismatch));

    // truncate
    let good = encode_record(3, b"payload");
    assert_eq!(
        decode_record(&good[..good.len() - 1]),
        Err(CodecError::UnexpectedEof)
    );
    assert_eq!(decode_record(&good[..3]), Err(CodecError::UnexpectedEof));
    assert_eq!(decode_record(&[]), Err(CodecError::UnexpectedEof));
    assert_eq!(decode_record(&good[..5]), Err(CodecError::UnexpectedEof));

    // payload_len == 0 is invalid (must at least hold the tag)
    let zero_len: Vec<u8> = vec![0, 0, 0, 0, 0xAA, 0xBB];
    assert!(decode_record(&zero_len).is_err());

    // huge payload_len that doesn't fit
    let mut huge = Vec::new();
    huge.extend_from_slice(&u32::MAX.to_le_bytes());
    huge.extend_from_slice(&[1, 2, 3]);
    assert!(decode_record(&huge).is_err());
}

#[test]
fn error_display_and_trait() {
    for e in [
        CodecError::UnexpectedEof,
        CodecError::InvalidVarint,
        CodecError::Overflow,
        CodecError::CrcMismatch,
        CodecError::InvalidLength,
    ] {
        assert!(!format!("{}", e).is_empty());
        let _: &dyn std::error::Error = &e;
    }
    assert_ne!(CodecError::UnexpectedEof, CodecError::CrcMismatch);
}
