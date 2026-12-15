# Lesson 04-03: DNS Packet Parser & Resolver Client

**Track:** `04-networking` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 75 min

---

## 1. Why This Matters

Every connection starts with a name lookup, and DNS is still the protocol from RFC 1035: a 12-byte header, length-prefixed labels, and resource records — usually over UDP port 53, falling back to TCP when a response does not fit. If you can read and write these bytes yourself, `dig`, truncated-response mysteries, and poisoned-cache incidents stop being magic. DNS compression pointers also make it a perfect first binary protocol: tiny format, real adversarial edge cases (pointer loops are a classic parser DoS).

---

## 2. Core Mental Model

### Wire format (all integers big-endian)

```text
Header (12 bytes):
  ID(2) Flags(2) QDCOUNT(2) ANCOUNT(2) NSCOUNT(2) ARCOUNT(2)
Question:
  NAME (sequence of labels)  QTYPE(2)  QCLASS(2)
Resource Record (answers / authorities / additionals):
  NAME  TYPE(2)  CLASS(2)  TTL(4)  RDLENGTH(2)  RDATA(RDLENGTH bytes)

NAME encoding:  [len][label bytes]... [0]      e.g. www.example.com =
  03 'w' 'w' 'w'  07 'e' 'x' 'a' 'm' 'p' 'l' 'e'  03 'c' 'o' 'm'  00
  Root name "." is the single zero byte. Decoded names are dot-joined
  with no trailing dot ("www.example.com"). Labels are 1..63 bytes,
  total wire length at most 255 bytes.

Header Flags (16 bits):
  QR(15) Opcode(14..11) AA(10) TC(9) RD(8) RA(7) Z(6..4) RCODE(3..0)
```

RDATA by type: **A (1)** — 4-byte IPv4; **AAAA (28)** — 16-byte IPv6; **CNAME (5)** — a domain name (may itself be compressed); **TXT (16)** — one or more length-prefixed character-strings, decoded here as their concatenation; anything else is surfaced as hex-encoded bytes so unknown records round-trip losslessly.

### Compression pointers

A label-length byte whose top two bits are `11` is not a length: the remaining 14 bits are an absolute message offset where the rest of the name lives. `0xC0 0x0C` therefore means "continue at offset 12" — the usual trick for repeating the question name in answers. Pointers can appear anywhere a name appears, including inside RDATA, and can point to a suffix (`www` + pointer-to-`example.com`) or to another pointer. Track where the *original* field continues (just after the 2 pointer bytes), not where the pointer led.

The danger is a loop: a pointer (directly or through a chain) that revisits itself. Real parsers have hung or crashed on this. Detect it — here, cap pointer jumps (128 max) and/or remember visited targets, and fail with `ErrBadPointer`. A pointer offset beyond the packet is also `ErrBadPointer`; running out of bytes anywhere else is `ErrTruncated`; a label length over 63 (but not a pointer) is `ErrBadName`. Bounds-check *before* slicing: the packet is untrusted input.

### Truncation and TCP fallback

Classic DNS over UDP is small (512 bytes historically, ~1232–4096 today). If a response does not fit, the server sets the **TC (truncated)** flag and sends a stub. The correct client response is to retry the *same query* over TCP — where DNS messages are framed with a 2-byte big-endian length prefix. Your resolver batches this: UDP first, TCP only when `TC` is set.

### TTL caching

Every record carries a TTL in seconds. A cache entry for `(name, qtype)` lives no longer than the *minimum* TTL of its records; a zero minimum means "do not cache". Names are case-insensitive (`WWW.Example.COM` == `www.example.com`), so normalize case on both store and lookup. Expired entries are evicted lazily on access; the tests inject `now` into `Cache.Get`/`Set` so expiry is deterministic.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 04-03
```

Open `work/04-03/dnswire.go` and implement (package `dnswire`, stdlib only):

1. **Constants & errors** — `TypeA=1`, `TypeCNAME=5`, `TypeTXT=16`, `TypeAAAA=28`, `ClassIN=1`; sentinels `ErrNotImplemented`, `ErrTruncated`, `ErrBadPointer`, `ErrBadName` (support `errors.Is`).
2. **Types** — `Header{ID, Flags, QDCount, ANCount, NSCount, ARCount uint16}` with `QR() bool`, `Opcode() uint8`, `TC() bool`, `RCODE() uint8`, `RD() bool` as flag bit operations; `Question{Name string; Type, Class uint16}`; `Record{Name string; Type, Class uint16; TTL uint32; Data string}`; `Message{Header; Questions []Question; Answers, Authorities, Additionals []Record}`.
3. **`ParseMessage(data []byte) (*Message, error)`** — 12-byte big-endian header; questions and records per section counts; compression pointers everywhere a name appears with loop/offset protection; bounds failures are `ErrTruncated`, bad pointers `ErrBadPointer`, bad labels `ErrBadName`. RDATA decodes per type (above); unknown types are hex.
4. **`EncodeMessage(msg *Message) ([]byte, error)`** — header counts derived from slice lengths; names written uncompressed (validate labels 1–63, total ≤ 255); RDATA per type (A/AAAA from parsed IPs, CNAME as a name, TXT split into ≤255-byte length-prefixed chunks, unknown types from hex).
5. **`BuildQuery(id uint16, name string, qtype uint16) ([]byte, error)`** — RD flag set, QDCount 1, class IN.
6. **`Cache`** — `NewCache()`, `Get(name string, qtype uint16, now time.Time) ([]Record, bool)` (case-insensitive, lazy expiry), `Set(name string, qtype uint16, records []Record, now time.Time)` (expires at min TTL; empty records or min TTL 0 store nothing), `Len() int`. Mutex-guarded.
7. **`Resolver`** — `{Addr string; Cache *Cache; Timeout time.Duration}` plus an internal `nextID uint16` counter starting at 1 (no global randomness). `Lookup(name string, qtype uint16) ([]Record, error)`: cache first (nil cache disables caching); UDP exchange with a deadline (`Timeout`, default 2 s when 0, 65535-byte read buffer); on `TC`, retry over TCP with the 2-byte length prefix; `RCODE != 0` is an error; cache and return `Answers`.

Run the automated test suite:

```bash
./learn test 04-03
./learn test 04-03 --solution
```

Tests cover encode→parse round-trips for A/CNAME/AAAA/TXT, a hand-crafted packet using a `0xC00C` pointer, pointer loops, truncated packets, TTL-minimum expiry, a live UDP resolver against a local test server (second lookup served from cache), and the TC→TCP fallback on the same port.

---

## 4. Further Reading

- RFC 1035, *Domain Names — Implementation and Specification* (the original wire format, §4 compression pointers) — read it by name; it is short and still normative.
- RFC 7766, *DNS Transport over TCP* — when and how the TCP fallback happens.
- RFC 1034, *Domain Names — Concepts and Facilities* — the resolver/stub model behind `Resolver` above.
- `miekg/dns` (Go) — the production library this lesson reimplements a slice of; compare its pointer handling.
