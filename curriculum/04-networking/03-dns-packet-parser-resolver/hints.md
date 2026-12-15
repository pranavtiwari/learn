# Hints for 04-03: DNS Packet Parser & Resolver Client

## Level 1 — Names Are Labels, Pointers Are Jumps
A name is `[len][bytes]...[0]`; decode by joining labels with `.` (root is just `"."`). A first byte with top bits `11` is a pointer: mask off those bits (`& 0x3FFF`) to get an absolute offset. Keep two cursors conceptually separate — the *reading* cursor follows jumps, but the *next field* starts right after the first pointer's two bytes. Every read must bounds-check first: short packet → `ErrTruncated`, bad label → `ErrBadName`, bad/looping pointer → `ErrBadPointer`.

## Level 2 — Records, RDATA, and the Loop Guard
After a name in a record there are exactly 10 fixed bytes (Type, Class, TTL, RDLENGTH); RDATA is the next RDLENGTH bytes — check it fits before decoding. CNAME RDATA is a name, so reuse the name parser at the RDATA offset (its "next" is meaningless; the record ends at RDATA end). TXT RDATA is repeated `[len][bytes]` chunks — concatenate them. For pointer loops, count jumps (cap ~128) and/or record visited target offsets; either catches a self-pointer like `0xC00C` at offset 12. On encode, validate before writing: label 1–63 bytes, wire total ≤ 255.

## Level 3 — Cache Expiry, Resolver Flow, and TCP Fallback
Cache key is `(lowercased name, qtype)`; expiry is `now + min(TTL)` and a min TTL of 0 (or no records) stores nothing; `Get` past expiry deletes the entry and misses. Resolver: check cache → build query with incrementing ID (mutex, start at 1; `if nextID == 0 { nextID = 1 }` handles the zero-value struct) → UDP with `SetDeadline(now+Timeout)` (default 2 s) → if the parsed reply has `TC()` set, redial TCP to the same `Addr`, write a 2-byte big-endian length prefix plus the same query, `io.ReadFull` the reply length then exactly that many bytes, parse again. Check `RCODE() != 0` *after* the fallback, then cache `Answers` and return them.
