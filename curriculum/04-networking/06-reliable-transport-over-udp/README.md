# Lesson 04-06: Reliable Transport over UDP — Congestion Control & ARQ

**Track:** `04-networking` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

UDP provides raw datagrams with zero guarantees: packets can be silently **dropped**, **reordered** across multi-path routes, **duplicated** by L2 retries, or **corrupted** in flight. Yet modern high-performance transports—**QUIC (HTTP/3)**, WebRTC media/data channels, and low-latency game engines—build custom reliability and congestion control directly in user space over UDP rather than using kernel TCP. Why? Because kernel TCP ties all streams in one connection to a single ordered byte stream (transport-layer head-of-line blocking) and couples connection setup to rigid OS socket defaults.

Even if you never ship a custom protocol, understanding **Automatic Repeat reQuest (ARQ)**, **RTT variance estimation**, and **AIMD congestion control** is essential for debugging production networks. When a service suffers throughput collapse on 0.5% packet loss, bufferbloat spikes p99 latency, or spurious retransmissions amplify an outage, the cause almost always lives in the interplay between retransmission timers, acknowledgment signals, and congestion windows.

In this lesson, you will build a complete reliable, ordered, congestion-controlled transport protocol over an abstract lossy `PacketLink`. Every core mechanism inside TCP and QUIC—CRC32 framing, Jacobson/Karels RTO estimation, cumulative + Selective ACKs (SACK), fast retransmit, and AIMD slow start—is implemented cleanly in Go.

---

## 2. Core Mental Model

### 2.1 Wire Packet Format & Integrity Framing

Every datagram carries both sequence/acknowledgment metadata and an explicit integrity check so bit flips never corrupt application streams:

```text
 0                   4                   8                  12      13
+-------------------+-------------------+-------------------+-------+---------+------------------+---------+
| CRC32 (4B BE)     | Seq (4B BE)       | Ack (4B BE)       | Flags | SACKLen | SACKs            | Payload |
| IEEE checksum     | segment index     | next expected Seq | 1B    | 1B      | SACKLen * 4B BE  | N bytes |
+-------------------+-------------------+-------------------+-------+---------+------------------+---------+
```

- **`CRC32` (bytes `0..4`):** IEEE CRC32 computed over `raw[4:]`. On `DecodePacket`, verify length `>= 14`, check CRC32 *before* trusting `SACKLen`, and clone slices so callers cannot alias wire buffers.
- **`Flags`:** `FlagData = 1 << 0`, `FlagAck = 1 << 1`.
- **`Ack` & `SACK`:** `Ack` is **cumulative**—the next contiguous sequence number the receiver expects (`expectedSeq`), meaning every segment `< Ack` has arrived. `SACK` lists sorted out-of-order `Seq` numbers (`> Ack`) already buffered at the receiver.

### 2.2 Jacobson / Karels RTT Estimator (RFC 6298)

A fixed timeout fails everywhere: too short triggers premature retransmissions on jittery WANs (wasting bandwidth and cutting `cwnd` in half); too long stalls recovery for seconds on local LANs. Jacobson/Karels tracks both the smoothed mean (`srtt`) and variance (`rttvar`) in milliseconds:

```text
First sample (rtt):
  srtt   = rtt
  rttvar = rtt / 2

Subsequent samples (alpha = 1/8, beta = 1/4):
  rttvar = 0.75 * rttvar + 0.25 * |srtt - rtt|
  srtt   = 0.875 * srtt  + 0.125 * rtt

Timeout:
  rto = clamp(srtt + max(10, 4 * rttvar), minRTO=30ms, maxRTO=5000ms)
```

Two classic pitfalls must be avoided:
1. **Karn's Algorithm:** Never feed an RTT sample from a *retransmitted* segment into `Observe`! When a retransmitted packet is ACKed, you cannot tell whether the ACK corresponds to the original transmission or the retry—sampling it poisons `srtt`.
2. **Exponential Backoff:** When `Step(nowMs)` fires a timeout, double `rto = min(5000, rto * 2)` so consecutive losses during a brownout do not flood a congested link.

### 2.3 Slow Start, AIMD, and Fast Retransmit

A sender must probe network capacity without causing persistent queue collapse:

```text
         cwnd (packets)
          ^
          |        /  Slow Start (+1 per ACK: exponential)
   ssthresh ─ ─ ─ /─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─
          |      /   \   Congestion Avoidance (+1/cwnd per ACK: linear)
          |     /     \______/  <- 3 DupACKs: Fast Retransmit
          |    /                    ssthresh = max(2, cwnd/2), cwnd = ssthresh
          |   /
          |  /           \______ Timeout: ssthresh = max(2, cwnd/2), cwnd = 1
          +----------------------------------------------------> time
```

- **Slow Start (`cwnd < ssthresh`):** Every newly ACKed segment adds `1.0` to `cwnd`, doubling the window each RTT until reaching `ssthresh`.
- **Congestion Avoidance (`cwnd >= ssthresh`):** Each newly ACKed segment adds `1.0 / cwnd`, yielding Additive Increase (~`+1` packet per RTT).
- **Triple Duplicate ACK (Fast Retransmit):** Receiving 3 duplicate ACKs (`pkt.Ack == sendBase` while `sendBase` is still unacked) proves packets *after* `sendBase` are reaching the receiver. Halve `ssthresh = max(2, cwnd/2)`, set `cwnd = ssthresh` (Multiplicative Decrease), and retransmit `sendBase` immediately without waiting for `RTO`.
- **Timeout (RTO):** Severe congestion signal—halve `ssthresh = max(2, cwnd/2)`, reset `cwnd = 1.0`, and re-enter slow start.

### 2.4 Sliding Window Sender & Out-of-Order SACK Receiver

Trace a 4-packet transfer (`Seq 0, 1, 2, 3`) when packet `1` is dropped:

```text
Sender sends:   [Seq 0] [Seq 1 (LOST)] [Seq 2] [Seq 3]
Receiver gets:   Seq 0  -> expectedSeq=1, delivers 0, sends Ack=1, SACK=[]
                 Seq 2  -> out-of-order! buffers 2, sends Ack=1, SACK=[2]  (dupACK #1)
                 Seq 3  -> out-of-order! buffers 3, sends Ack=1, SACK=[2,3] (dupACK #2)
  (Seq 4 or resend triggers dupACK #3 -> Fast Retransmit Seq 1)
                 Seq 1  -> fills gap! delivers 1,2,3 from ooo buffer, sends Ack=4, SACK=[]
```

Because `Sender` tracks `SACK`ed segments as already received, `inFlightCount` drops as SACKs arrive, freeing window space and avoiding redundant retransmits of `Seq 2` and `Seq 3`.

### 2.5 Failure Modes & Edge Cases

- **Corrupted or truncated datagrams:** `DecodePacket` must reject packets shorter than 14 bytes, bad CRC32, or truncated `SACK` lists (`len(raw) < 14 + sackLen*4`), and `Sender.OnPacket` / `Receiver.OnPacket` must propagate the error cleanly without mutating window or buffer state.
- **Duplicate and stale data packets at `Receiver`:** If `pkt.Seq < expectedSeq` (a delayed duplicate), ignore the payload so bytes are never delivered twice, but still emit a fresh cumulative `Ack` + `SACK` packet so the sender can advance if an earlier ACK was lost.
- **Invalid ACKs (`pkt.Ack > nextEnqueueSeq`):** Reject implausible ACKs that acknowledge data never sent.
- **Timeout retransmission cap:** When `Step(nowMs)` detects timed-out segments, invoke `OnTimeout()` and exponential backoff once for the timeout event, and retransmit at most `int(Cwnd())` oldest unacked segments so a burst of simultaneous expirations does not violate the new `cwnd = 1` window.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 04-06
```

Open `work/04-06/rudp.go` and implement:

1. **`EncodePacket(p Packet) []byte`** & **`DecodePacket(raw []byte) (Packet, error)`** — big-endian binary codec with leading 4-byte IEEE CRC32 over `Seq | Ack | Flags | SACKLen | SACKs | Payload`.
2. **`RTTEstimator`** (`NewRTTEstimator`, `Observe`, `SRTT`, `RTO`) — RFC 6298 estimator clamped to `[30 ms, 5000 ms]`.
3. **`CongestionController`** (`NewCongestionController`, `OnAck`, `OnTripleDupAck`, `OnTimeout`, `Cwnd`, `Ssthresh`) — slow start, AIMD linear growth, fast recovery (`cwnd = ssthresh`), and timeout collapse (`cwnd = 1`).
4. **`Sender`** (`NewSender(link, mss)`, `Write(data)`, `Step(nowMs)`, `OnPacket(raw, nowMs)`, `AllAcked()`, `Retransmissions()`) — chunks `Write` payloads into `mss`-sized segments, sends new segments up to `int(Cwnd())`, retransmits timed-out segments in `Step` with backoff, processes `Ack` + `SACK` (skipping Karn RTT updates on retransmitted segments), and triggers fast retransmit on 3 duplicate ACKs.
5. **`Receiver`** (`NewReceiver(link)`, `OnPacket(raw)`, `Read()`) — delivers contiguous segments starting from `0`, buffers out-of-order segments (`Seq > expectedSeq`), drains contiguous gaps as missing segments arrive, and replies with cumulative `Ack` + sorted `SACK` list.

Run the automated test suite:
```bash
./learn test 04-06
```

---

## 4. Further Reading

- Van Jacobson, *Congestion Avoidance and Control* (ACM SIGCOMM, 1988) — the foundational paper introducing slow start, AIMD, and RTT variance estimation.
- RFC 6298 (*Computing TCP's Retransmission Timer*) & RFC 2018 (*TCP Selective Acknowledgment Options*).
- RFC 9000 & RFC 9002 (*QUIC Transport & Loss Detection / Congestion Control*) — how modern UDP-based transports generalize these exact primitives.
- [Paper Distillation: *End-to-End Arguments in System Design*](../../../papers/end-to-end-arguments.md) — why end-to-end reliability belongs at the transport endpoints rather than inside intermediate network links.
