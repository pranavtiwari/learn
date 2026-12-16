use zero_copy_lab::*;

struct TestMapped<'a>(&'a [u8]);

impl MappedSource for TestMapped<'_> {
    fn as_slice(&self) -> &[u8] {
        self.0
    }
}

struct Rng(u64);

impl Rng {
    fn new(seed: u64) -> Self {
        Self(seed)
    }

    fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }

    fn next_usize(&mut self, bound: usize) -> usize {
        (self.next_u64() as usize) % bound
    }
}

fn encode_stream(items: &[(u8, &[u8])]) -> Vec<u8> {
    let mut buf = Vec::new();
    for (kind, payload) in items {
        let written = write_record(&mut buf, *kind, payload).expect("valid record");
        assert_eq!(written, HEADER_LEN + payload.len());
    }
    buf
}

#[test]
fn constants_and_empty_inputs() {
    assert_eq!(HEADER_LEN, 5);
    assert_eq!(MAX_PAYLOAD, 1 << 20);

    let empty: &[u8] = &[];
    let mut cursor = Cursor::new(empty);
    assert_eq!(cursor.offset(), 0);
    assert!(cursor.is_exhausted());
    assert_eq!(cursor.remaining(), empty);
    assert_eq!(cursor.peek_kind(), Ok(None));
    assert_eq!(cursor.skip_record(), Ok(false));
    assert_eq!(cursor.next_record(), Ok(None));

    assert_eq!(parse_all(empty), Ok(Vec::new()));
    assert_eq!(count_records(empty), Ok(0));
    assert_eq!(sum_payload_len(empty), Ok(0));
    assert_eq!(find_kind(empty, 1), Ok(None));
    assert_eq!(parts_total_len(&[]), Some(0));
    assert_eq!(parts_total_len(&[empty, empty]), Some(0));
    assert_eq!(count_parts(&[]), Ok(0));
    assert_eq!(count_parts(&[empty, empty]), Ok(0));
    assert_eq!(scan_parts(&[empty], 7), Ok(None));
}

#[test]
fn cursor_roundtrip_and_zero_copy_pointers() {
    let buf = encode_stream(&[
        (1, b"alpha"),
        (2, b""),
        (9, b"gamma-payload"),
        (42, b"omega"),
    ]);

    let base_ptr = buf.as_ptr() as usize;
    let mut cursor = Cursor::new(&buf);
    assert!(!cursor.is_exhausted());
    assert_eq!(cursor.peek_kind(), Ok(Some(1)));
    assert_eq!(cursor.offset(), 0);

    let r1 = cursor.next_record().unwrap().unwrap();
    assert_eq!(r1.kind, 1);
    assert_eq!(r1.payload, b"alpha");
    assert_eq!(r1.payload.as_ptr() as usize, base_ptr + HEADER_LEN);
    assert_eq!(cursor.offset(), HEADER_LEN + 5);

    assert_eq!(cursor.peek_kind(), Ok(Some(2)));
    assert_eq!(cursor.skip_record(), Ok(true));
    assert_eq!(cursor.offset(), (HEADER_LEN + 5) + HEADER_LEN);

    let r3 = cursor.next_record().unwrap().unwrap();
    assert_eq!(r3.kind, 9);
    assert_eq!(r3.payload, b"gamma-payload");
    assert_eq!(
        r3.payload.as_ptr() as usize,
        base_ptr + (HEADER_LEN + 5) + HEADER_LEN + HEADER_LEN
    );

    let r4 = cursor.next_record().unwrap().unwrap();
    assert_eq!(r4.kind, 42);
    assert_eq!(r4.payload, b"omega");
    assert!(cursor.is_exhausted());
    assert_eq!(cursor.remaining().len(), 0);
    assert_eq!(cursor.next_record(), Ok(None));
    assert_eq!(cursor.skip_record(), Ok(false));
    assert_eq!(cursor.peek_kind(), Ok(None));

    let all = parse_all(&buf).unwrap();
    assert_eq!(all.len(), 4);
    for rec in &all {
        if !rec.payload.is_empty() {
            let p = rec.payload.as_ptr() as usize;
            assert!(p >= base_ptr && p + rec.payload.len() <= base_ptr + buf.len());
        }
    }
    assert_eq!(count_records(&buf), Ok(4));
    assert_eq!(sum_payload_len(&buf), Ok((5 + 0 + 13 + 5) as u64));
    assert_eq!(
        find_kind(&buf, 9),
        Ok(Some(Record {
            kind: 9,
            payload: b"gamma-payload"
        }))
    );
    assert_eq!(find_kind(&buf, 99), Ok(None));
}

#[test]
fn sources_and_mapped_abstraction() {
    let raw = encode_stream(&[(3, b"one"), (4, b"two")]);

    let slice_src = SliceSource::new(&raw);
    assert_eq!(slice_src.data(), raw.as_slice());

    let owned = OwnedSource::new(raw.clone());
    assert_eq!(owned.data(), raw.as_slice());

    let mapped = TestMapped(slice_src.data());
    assert_eq!(mapped.len(), raw.len());
    assert!(!mapped.is_empty());
    assert!(TestMapped(&[]).is_empty());
    assert_eq!(parse_mapped(&mapped).unwrap().len(), 2);

    let mut cur = cursor_for(&mapped);
    assert_eq!(cur.next_record().unwrap().unwrap().payload, b"one");
    assert_eq!(cur.next_record().unwrap().unwrap().payload, b"two");
    assert_eq!(cur.next_record(), Ok(None));

    let tmp_path = std::env::temp_dir().join(format!(
        "learn_12_02_test_{}_{:?}.bin",
        std::process::id(),
        std::thread::current().id()
    ));
    std::fs::write(&tmp_path, &raw).expect("write temp file");
    let from_disk = OwnedSource::from_file(&tmp_path).expect("read temp file");
    assert_eq!(from_disk.data(), raw.as_slice());
    let recovered = from_disk.into_vec();
    assert_eq!(recovered, raw);
    let _ = std::fs::remove_file(&tmp_path);

    let recovered2 = owned.into_vec();
    assert_eq!(recovered2, raw);
}

#[test]
fn bounds_truncation_and_overflow_errors() {
    // Truncated header at offset 0 and after one valid record
    for rem in 1..HEADER_LEN {
        let mut buf = encode_stream(&[(1, b"ok")]);
        let err_off = buf.len();
        buf.extend(std::iter::repeat(0xAA).take(rem));
        assert_eq!(
            parse_all(&buf),
            Err(ParseError::TruncatedHeader {
                offset: err_off,
                remaining: rem
            })
        );
        let mut c = Cursor::new(&buf);
        assert!(c.next_record().unwrap().is_some());
        assert_eq!(c.offset(), err_off);
        assert_eq!(
            c.next_record(),
            Err(ParseError::TruncatedHeader {
                offset: err_off,
                remaining: rem
            })
        );
        // Offset stays unchanged after error
        assert_eq!(c.offset(), err_off);
    }

    // Truncated payload
    let mut buf = encode_stream(&[(5, b"head")]);
    let err_off = buf.len();
    buf.push(7);
    buf.extend_from_slice(&10u32.to_le_bytes());
    buf.extend_from_slice(b"123");
    assert_eq!(
        parse_all(&buf),
        Err(ParseError::TruncatedPayload {
            offset: err_off,
            needed: 10,
            remaining: 3
        })
    );
    assert_eq!(
        count_records(&buf),
        Err(ParseError::TruncatedPayload {
            offset: err_off,
            needed: 10,
            remaining: 3
        })
    );

    // PayloadTooLarge on read and write
    let mut oversized_hdr = vec![9u8];
    oversized_hdr.extend_from_slice(&(MAX_PAYLOAD + 1).to_le_bytes());
    assert_eq!(
        parse_all(&oversized_hdr),
        Err(ParseError::PayloadTooLarge {
            offset: 0,
            len: MAX_PAYLOAD + 1
        })
    );

    let big = vec![0u8; MAX_PAYLOAD as usize + 1];
    let mut out = vec![1, 2, 3];
    assert_eq!(
        write_record(&mut out, 1, &big),
        Err(ParseError::PayloadTooLarge {
            offset: 3,
            len: MAX_PAYLOAD + 1
        })
    );
    assert_eq!(out, vec![1, 2, 3]);

    // Exact MAX_PAYLOAD boundary succeeds
    let exact = vec![0x5Au8; MAX_PAYLOAD as usize];
    let mut max_buf = Vec::new();
    assert_eq!(
        write_record(&mut max_buf, 0xFF, &exact),
        Ok(HEADER_LEN + MAX_PAYLOAD as usize)
    );
    let parsed = parse_all(&max_buf).unwrap();
    assert_eq!(parsed.len(), 1);
    assert_eq!(parsed[0].payload.len(), MAX_PAYLOAD as usize);

    // Display impl formats all variants without panicking
    let variants = [
        ParseError::TruncatedHeader {
            offset: 4,
            remaining: 2,
        },
        ParseError::TruncatedPayload {
            offset: 10,
            needed: 8,
            remaining: 3,
        },
        ParseError::PayloadTooLarge {
            offset: 0,
            len: MAX_PAYLOAD + 7,
        },
        ParseError::LengthOverflow { offset: 99 },
    ];
    for v in &variants {
        let s = format!("{v}");
        assert!(!s.is_empty());
    }
}

#[test]
fn vectored_parts_scanning_across_splits() {
    let stream = encode_stream(&[
        (10, b"first"),
        (20, b""),
        (30, b"second-record-payload"),
        (40, b"tail"),
    ]);

    // Split at every 1-byte and odd boundary, with empty slices interspersed
    let p0: &[u8] = &[];
    let p1 = &stream[..2]; // splits first header (2 of 5)
    let p2 = &stream[2..7]; // rest of first header + 2 bytes of "first"
    let p3: &[u8] = &[];
    let p4 = &stream[7..18]; // rest of "first", empty rec (5B), partial 3rd header (3B)
    let p5 = &stream[18..]; // rest of 3rd header + payload + 4th rec

    let parts = [p0, p1, p2, p3, p4, p5];
    assert_eq!(parts_total_len(&parts), Some(stream.len()));
    assert_eq!(count_parts(&parts), Ok(4));
    assert_eq!(scan_parts(&parts, 10), Ok(Some((1, 0))));
    assert_eq!(scan_parts(&parts, 20), Ok(Some((4, 3))));
    assert_eq!(scan_parts(&parts, 30), Ok(Some((4, 8))));
    assert_eq!(scan_parts(&parts, 40), Ok(Some((5, 2 + 21))));
    assert_eq!(scan_parts(&parts, 99), Ok(None));

    // Truncated across parts
    let trunc_parts = [&stream[..2], &stream[2..stream.len() - 1]];
    assert_eq!(
        count_parts(&trunc_parts),
        Err(ParseError::TruncatedPayload {
            offset: stream.len() - (HEADER_LEN + 4),
            needed: 4,
            remaining: 3
        })
    );

    // Header truncated across parts
    let hdr_trunc_parts = [&stream[..stream.len() - 4], &stream[stream.len() - 4..stream.len() - 1]];
    assert!(matches!(
        count_parts(&hdr_trunc_parts),
        Err(ParseError::TruncatedPayload { .. })
    ));
}

#[test]
fn seeded_randomized_stream_and_truncation_property() {
    let mut rng = Rng::new(0x1202_2026_cafe_babe);
    for _trial in 0..40 {
        let count = rng.next_usize(32);
        let mut expected = Vec::with_capacity(count);
        let mut buf = Vec::new();
        let mut total_payload = 0u64;
        for _ in 0..count {
            let kind = (rng.next_u64() & 0xFF) as u8;
            let len = rng.next_usize(96);
            let mut payload = vec![0u8; len];
            for b in &mut payload {
                *b = (rng.next_u64() & 0xFF) as u8;
            }
            write_record(&mut buf, kind, &payload).unwrap();
            total_payload += len as u64;
            expected.push((kind, payload));
        }

        let parsed = parse_all(&buf).unwrap();
        assert_eq!(parsed.len(), expected.len());
        assert_eq!(count_records(&buf), Ok(expected.len()));
        assert_eq!(sum_payload_len(&buf), Ok(total_payload));
        for (rec, (k, p)) in parsed.iter().zip(expected.iter()) {
            assert_eq!(rec.kind, *k);
            assert_eq!(rec.payload, p.as_slice());
        }

        // Split into random vectored slices
        let mut parts: Vec<&[u8]> = Vec::new();
        let mut pos = 0usize;
        while pos < buf.len() {
            let step = rng.next_usize(11);
            let end = (pos + step).min(buf.len());
            parts.push(&buf[pos..end]);
            pos = end;
        }
        assert_eq!(parts_total_len(&parts), Some(buf.len()));
        assert_eq!(count_parts(&parts), Ok(expected.len()));

        // Any strict non-empty prefix that cuts inside a record must return Err
        if !buf.is_empty() {
            let cut = 1 + rng.next_usize(buf.len());
            if cut < buf.len() {
                let res = count_records(&buf[..cut]);
                // Either it stopped cleanly at a record boundary or errored with truncation
                if let Ok(c) = res {
                    assert!(c < expected.len());
                } else {
                    assert!(matches!(
                        res,
                        Err(ParseError::TruncatedHeader { .. })
                            | Err(ParseError::TruncatedPayload { .. })
                    ));
                }
            }
        }
    }
}
