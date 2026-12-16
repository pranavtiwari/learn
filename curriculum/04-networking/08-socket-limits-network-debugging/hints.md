# Hints for 04-08: Socket Limits, IP/NAT & Network Debugging Lab (ss, dig, tcpdump, curl -v)

## Level 1 — CIDR Bit Math, Conntrack Tuples & Trace Structure
- **CIDR:** Convert IPv4 bytes to a big-endian `uint32`. Masking gives `NetworkAddress`; setting the lower `(32 - PrefixLen)` bits to `1` gives `BroadcastAddress`. Handle `/31` (RFC 3021: `FirstUsable = Network`, `LastUsable = Broadcast`, `UsableHosts = 2`) and `/32` (`UsableHosts = 1`) before applying `network+1` / `broadcast-1`.
- **Conntrack:** Keep two maps protected by a `sync.Mutex`: one keyed by `(proto, insideIP, insidePort, destIP, destPort)` and one by `(proto, outsidePort)` so both outbound reuse and inbound reverse lookup are $O(1)$.
- **Parsers:** Split each CLI output by `\n`, trim whitespace, skip headers/banners (`State` in `ss`, `tcpdump:` / non-`IP` in `tcpdump`), and parse tokens defensively with clear errors.

## Level 2 — Parser Edge Cases & Fragmentation Formula
- **IPv4 Fragmentation:** Validate `packetSize > 0` and `mtu > 28` (20-byte IP header + at least 8 payload bytes). Each fragment carries `per = ((mtu - 20) / 8) * 8` bytes, so `count = ceil(packetSize / per)`.
- **`ss -tanp` parsing:** Use `strings.LastIndex(ep, ":")` so IPv6 bracketed endpoints (`[::1]:8080`) split cleanly at the final colon; strip `[` and `]` from the host and map `*` port to `0`. Parse `users:(("proc",pid=N,fd=N))` when `len(fields) > 5`.
- **`dig` & CNAMEs:** Track section state (`;; QUESTION SECTION:`, `;; ANSWER SECTION:`), extract `status:` from `HEADER`, `Query time:` ms, and `SERVER:` IP before `#`. In `FollowCNAME`, strip trailing `.` and lowercase hostnames, tracking visited names in a `map[string]bool` to return `ErrCNAMELoop` on cycles.
- **`curl -v`:** Lines starting with `* `, `> `, and `< ` distinguish connection/TLS notes, outbound HTTP request headers, and inbound HTTP status/response headers.

## Level 3 — Layered Root-Cause Diagnosis Priority
- **`DiagnoseExhaustion`:** Count sockets by `State` and check `"TIME_WAIT"` and `"CLOSE_WAIT"`; trigger `"socket-exhaustion"` (`Severity: "critical"`) if `count >= 10 && count*2 >= len(entries)`.
- **`Diagnose` priority order:** Check evidence from lowest dependency to highest application layer so upstream root causes mask downstream noise:
  1. **`dns` (`critical`):** `ParseDig` CNAME loop (`ErrCNAMELoop`), non-`NOERROR` `dig` status (`NXDOMAIN`, `SERVFAIL`), or `curl` `"Could not resolve host"`.
  2. **`tls` (`critical`):** `curl` certificate or handshake failure phrases.
  3. **`socket-exhaustion` (`critical`):** `curl` `"Cannot assign requested address"` / `"Address already in use"`, or `DiagnoseExhaustion(ParseSS(ssOut))`.
  4. **`routing` (`warning`):** `tcpdump` `"need to frag"` / `"fragmentation needed"` / `"unreachable"`, or `curl` `"No route to host"`.
  5. **`reachability` (`critical`):** `curl` `"Connection refused"`, `"Connection timed out"`, or `"Connection reset"`.
  6. **`http` / `none`:** `ParseCurlVerbose` `StatusCode >= 500` (`critical`), `>= 400` (`warning`), `< 400` (`none`/`ok`), or healthy `NOERROR` `dig` with answers (`none`/`ok`); fallback `"reachability"` inconclusive.
