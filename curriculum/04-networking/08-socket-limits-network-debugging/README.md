# Lesson 04-08: Socket Limits, IP/NAT & Network Debugging Lab (ss, dig, tcpdump, curl -v)

**Track:** `04-networking` | **Difficulty:** L2 (Builder) | **Language:** Go | **Est. Time:** 75 min

> Reference: [Debugging Playbook](../../../guides/debugging-playbook.md) · [Observability Stack](../../../guides/observability-stack.md) · [Latency Numbers Reference](../../../guides/latency-numbers.md)

---

## 1. Why This Matters

Most production network outages are not exotic kernel bugs—they are subnet misconfigurations, exhausted NAT/conntrack tables, `TIME_WAIT` ephemeral-port starvation, CNAME loops, Path MTU blackholes, or expired TLS certificates. Under pressure, engineers often waste hours restarting services blindly instead of isolating *which layer* broke in 60 seconds using four standard CLI tools: `dig` (DNS), `ss` (kernel socket table), `tcpdump` (wire packets/ICMP), and `curl -v` (TCP connect, TLS handshake, HTTP exchange).

Behind those symptoms lie concrete OS and IP invariants. A VPC `/26` subnet reserves network and broadcast addresses, leaving only 62 usable IPs. An outbound NAT gateway maps internal `(proto, srcIP, srcPort, dstIP, dstPort)` tuples onto a single public IP's 16-bit port space; when short-lived client connections linger in `TIME_WAIT` for 60 seconds (`2*MSL`), a burst of `> 500` RPS can exhaust Linux's default `32768..60999` ephemeral port range (`EADDRNOTAVAIL`). Similarly, Path MTU mismatches drop oversized packets when `DF` (Don't Fragment) blocks fragmentation and ICMP *Fragmentation Needed* is filtered.

In this lesson, you will build a deterministic Go network-forensics analyzer covering CIDR subnet math, SNAT conntrack allocation, IPv4 fragmentation bounds, structured parsers for `ss`, `dig`, `tcpdump`, and `curl -v`, and a layered root-cause diagnoser.

---

## 2. Core Mental Model

### 2.1 CIDR Subnet Boundaries & NAT Conntrack

An IPv4 CIDR block `A.B.C.D/P` partitions 32 bits into a `P`-bit network prefix and `(32 - P)` host bits:

```text
CIDR 10.20.30.55/24  (P = 24, hostBits = 8, 2^8 = 256 addresses):
  Network Address   : 10.20.30.0     (host bits all 0 — reserved)
  First Usable Host : 10.20.30.1     (network + 1)
  Last Usable Host  : 10.20.30.254   (broadcast - 1)
  Broadcast Address : 10.20.30.255   (host bits all 1 — reserved)
  Usable Hosts      : 254            (special cases: /31 => 2 per RFC 3021, /32 => 1)
```

When private hosts share one public IP through SNAT, the gateway's **conntrack table** maintains bidirectional mappings keyed by the 5-tuple outbound and `(proto, outsidePort)` inbound:

```text
Inside 10.0.1.5:5000 ──► [NAT 203.0.113.10:5000 ] ──► 93.184.216.34:443
Inside 10.0.1.6:5000 ──► [NAT 203.0.113.10:40000] ──► 93.184.216.34:443  (port 5000 busy -> lowest >= 40000)
```

Because `conntrack` tracks `(proto, outsidePort)` separately for TCP and UDP, `udp/5000` does not collide with `tcp/5000`, and expiring an entry frees its outside port for reuse. For IPv4 fragmentation, each fragment carries a 20-byte IP header plus payload rounded down to an **8-byte boundary**: `perFrag = ((mtu - 20) / 8) * 8` (at `MTU=1500`, `perFrag = 1480`, so a `3000`-byte datagram splits into `ceil(3000/1480) = 3` fragments).

### 2.2 Socket States & Ephemeral-Port Exhaustion (`ss`)

Every `ss -tanp` row captures a socket's kernel state, receive/send queue depths, local/peer endpoints, and owning process (`users:(("proc",pid=...,fd=...))`):
- **`TIME_WAIT` buildup:** Client closed first; kernel holds the 4-tuple for `2*MSL` so delayed packets from the old flow cannot corrupt a new socket. High `TIME_WAIT` across `[32768, 60999]` starves outbound `connect()` (`Cannot assign requested address`). Fix with HTTP keep-alive / connection pooling.
- **`CLOSE_WAIT` buildup:** Remote peer closed (`FIN` received), but local process has not called `close()`. Almost always an application file-descriptor leak (e.g., forgetting `resp.Body.Close()`).

### 2.3 Layered Diagnostic Pipeline (`dig` → `curl -v` → `ss` → `tcpdump`)

```text
  [1. DNS] ──► [2. TLS] ──► [3. Socket Exhaustion] ──► [4. Routing/MTU] ──► [5. Reachability] ──► [6. HTTP]
   dig/curl     curl *       curl EADDRINUSE /          tcpdump "need to     curl connect        curl < HTTP/
   CNAME loop   cert/SSL     ss TIME_WAIT/CLOSE_WAIT    frag" / no route     refused/timeout     >=500 or >=400
```

Localizing failures in dependency order prevents chasing downstream symptoms. A broken DNS lookup or CNAME cycle invalidates every later layer; an expired TLS cert explains why TCP connected yet zero HTTP bytes arrived; `TIME_WAIT` exhaustion in `ss` explains intermittent `connect()` failures under load.

### 2.4 Failure Modes & Edge Cases

- **Malformed CLI output:** `ParseSS`, `ParseDig`, `ParseTcpdump`, and `ParseCurlVerbose` must validate structure and return descriptive errors on missing `HEADER status:`, bad TTLs, truncated `ss` rows, non-numeric ports, or empty non-verbose `curl` text. Skip `tcpdump:` banner lines and IPv6 (`IP6`) lines in `ParseTcpdump` without failing.
- **CNAME cycles & normalization:** Normalize DNS names by lowercasing and stripping trailing dots before chasing `CNAME` chains so `API.Example.COM.` matches `api.example.com`. Return `ErrCNAMELoop` as soon as a visited hostname repeats.
- **IPv6 endpoints in `ss`:** Strip `[` and `]` around IPv6 addresses (`[::1]:8080` → `LocalAddr="::1", LocalPort=8080`) and map wildcard port `*` (`*:443`, `*:*`) to port `0`.
- **Exhaustion threshold math:** `EphemeralUsage` deduplicates distinct `LocalPort` values inside `[start, end]`, uses `90%` of range when `threshold <= 0`, and returns `(0, 0, false)` on inverted bounds (`end < start`). `DiagnoseExhaustion` flags `TIME_WAIT` or `CLOSE_WAIT` when count `>= 10` and `>= 50%` of observed sockets.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 04-08
```

Open `work/04-08/netdebug.go` and implement:

1. **CIDR, Conntrack NAT & MTU:**
   - `ParseCIDR(s string) (CIDR, error)` and `(CIDR)` methods `NetworkAddress()`, `BroadcastAddress()`, `FirstUsable()`, `LastUsable()`, `Contains(ipStr string) bool`, `NumAddresses() uint64`, `UsableHosts() uint64`.
   - `NewConntrackTable(outsideIP string) *ConntrackTable` with concurrency-safe `TranslateOutbound`, `TranslateInbound`, `Lookup`, `Len`, and `ExpireOutbound`.
   - `NeedsFragmentation(packetSize, mtu int) bool` and `FragmentCount(packetSize, mtu int) (int, error)`.
2. **Terminal Trace Parsers:**
   - `ParseSS(text string) ([]SocketEntry, error)`, `CountByState(entries []SocketEntry) map[string]int`, `EphemeralUsage(entries []SocketEntry, start, end, threshold int) (int, int, bool)`.
   - `ParseDig(text string) (DigResult, error)` and `FollowCNAME(answers []DNSAnswer, name string) (string, []string, error)`.
   - `ParseTcpdump(text string) ([]PacketTrace, error)` and `ParseCurlVerbose(text string) (CurlTrace, error)`.
3. **Root-Cause Diagnoser:**
   - `EvidenceLine(text, substr string) string`, `DiagnoseExhaustion(entries []SocketEntry) Diagnosis`, `Diagnose(ssOut, digOut, tcpdumpOut, curlOut string) Diagnosis`, and `SortedKeys(m map[string]int) []string`.

Run the automated test suite and benchmarks:
```bash
./learn test 04-08
./learn bench 04-08
```

---

## 4. Further Reading

- Julia Evans, *Networking! ACK!* & *Linux Networking Tools (`ss`, `dig`, `tcpdump`)* — concise visual mental models of socket states and packet captures.
- RFC 4632 (*Classless Inter-domain Routing (CIDR)*), RFC 3021 (*Using 31-Bit Prefixes on IPv4 Point-to-Point Links*), and RFC 791 (*Internet Protocol* fragmentation).
- [Debugging Playbook](../../../guides/debugging-playbook.md) & [Observability Stack](../../../guides/observability-stack.md).
