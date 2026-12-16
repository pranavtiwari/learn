# Track 04: Networking & Web Internals

**Primary Language:** `go`

| ID | Lesson | Level | Language | Est. Time | Prerequisites |
|---|---|---|---|---|---|
| `04-01` | [Sockets, TCP/UDP & Length-Prefixed Framing](../curriculum/04-networking/01-sockets-tcp-udp-framing/README.md) | **L1** | `go` | 60m | — |
| `04-02` | [HTTP/1.1 Server from Raw Sockets](../curriculum/04-networking/02-http-from-sockets/README.md) | **L2** | `go` | 90m | `00-04` |
| `04-03` | [DNS Packet Parser & Resolver Client](../curriculum/04-networking/03-dns-packet-parser-resolver/README.md) | **L2** | `go` | 75m | `04-01` |
| `04-04` | [L7 Load Balancer & Token-Bucket Rate Limiter](../curriculum/04-networking/04-l7-load-balancer-rate-limiter/README.md) | **L3** | `go` | 90m | `04-02` |
| `04-05` | [HTTP/2 Framing, Multiplexing & Flow Control](../curriculum/04-networking/05-http2-framing-multiplexing/README.md) | **L3** | `go` | 90m | `04-02` |
| `04-06` | [Reliable Transport over UDP — Congestion Control & ARQ](../curriculum/04-networking/06-reliable-transport-over-udp/README.md) | **L3** | `go` | 90m | `04-01` |
| `04-07` | [Real-Time Protocols & HTTP/3: WebSockets, SSE and QUIC Streams](../curriculum/04-networking/07-realtime-http3-quic-framing/README.md) | **L3** | `go` | 90m | `04-02`, `04-05` |
| `04-08` | [Socket Limits, IP/NAT & Network Debugging Lab (ss, dig, tcpdump, curl -v)](../curriculum/04-networking/08-socket-limits-network-debugging/README.md) | **L2** | `go` | 75m | `04-01`, `04-03` |
