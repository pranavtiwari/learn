# Lesson 04-06: Reliable Transport over UDP — Congestion Control & ARQ

**Track:** `04-networking` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min

---

## 1. Why This Matters

UDP gives you raw datagrams with zero guarantees: packets can be **dropped**, **reordered**, **duplicated**, or **corrupted**. Yet modern high-speed transports—**QUIC (HTTP/3)**, WebRTC, and game/video protocols—build custom reliability and congestion control *directly on top of UDP* to avoid TCP head-of-line blocking and bake in 0-RTT handshakes.

In this lesson, you'll implement the core machinery inside TCP & QUIC: **CRC32 framing**, **Jacobson/Karels RTT estimation**, **Selective ACKs (SACK)**, **Fast Retransmit**, and **AIMD Congestion Control**.

---

## 2. Core Mental Models

### 1. Wire Packet Format
```text
+----------+----------+----------+-------+---------+------------------+---------+
| CRC32    | Seq      | Ack      | Flags | SACKLen | SACKs            | Payload |
| 4B (BE)  | 4B (BE)  | 4B (BE)  | 1B    | 1B      | SACKLen * 4B     | N bytes |
+----------+----------+----------+-------+---------+------------------+---------+
```
- `CRC32` covers everything after byte 4. Corrupted packets fail `DecodePacket` cleanly.
- `Ack`: cumulative sequence number (**next expected `Seq`** from receiver).
- `SACK`: sorted out-of-order `Seq` numbers already buffered by the receiver above `Ack`!

### 2. Jacobson / Karels RTT Estimator (RFC 6298)
Given sample `rttMs`:
- First sample: `srtt = rtt`, `rttvar = rtt / 2`
- Subsequent samples ($\alpha = 1/8$, $\beta = 1/4$):
  ```text
  rttvar = (1 - 0.25)*rttvar + 0.25*|srtt - rtt|
  srtt   = (1 - 0.125)*srtt  + 0.125*rtt
  rto    = clamp(srtt + max(10, 4*rttvar), minRTO, maxRTO)
  ```
  with `minRTO = 30` ms and `maxRTO = 5000` ms (and exponential backoff `rto = min(maxRTO, rto * 2)` on timeout).

### 3. Slow-Start, AIMD & Fast Retransmit (`CongestionController`)
- **Slow Start (`cwnd < ssthresh`):** `cwnd += 1.0` per newly acked segment (doubles per RTT!).
- **Congestion Avoidance (`cwnd >= ssthresh`):** `cwnd += 1.0 / cwnd` per newly acked segment (additive increase: +1 per RTT).
- **Triple Duplicate ACK (Fast Retransmit):** `ssthresh = max(2, cwnd/2)`, `cwnd = ssthresh` (multiplicative decrease!).
- **Retransmission Timeout (RTO):** `ssthresh = max(2, cwnd/2)`, `cwnd = 1` (drop back to slow start).

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 04-06
```

Open `work/04-06/rudp.go` and implement:
1. `EncodePacket(p Packet) []byte` & `DecodePacket(raw []byte) (Packet, error)` — CRC32-protected binary packet codec.
2. `RTTEstimator` (`NewRTTEstimator`, `Observe(rttMs float64)`, `SRTT()`, `RTO()`).
3. `CongestionController` (`NewCongestionController`, `OnAck()`, `OnTripleDupAck()`, `OnTimeout()`, `Cwnd()`, `Ssthresh()`).
4. `Sender` (`NewSender(link, mss)`, `Write(data)`, `Step(nowMs)`, `OnPacket(raw, nowMs)`, `AllAcked()`, `Retransmissions()`) — sliding window bounded by `int(Cwnd())`, transmits new & timed-out segments, honors `Ack` + `SACK`, and performs fast retransmit on 3 duplicate ACKs.
5. `Receiver` (`NewReceiver(link)`, `OnPacket(raw)`, `Read()`) — buffers out-of-order packets, emits cumulative `Ack` + `SACK` packets, and returns contiguous in-order bytes via `Read()`.

Run the automated test suite:
```bash
./learn test 04-06
```

---

## 4. Further Reading
- Van Jacobson, *Congestion Avoidance and Control* (SIGCOMM, 1988)
- RFC 6298 (Computing TCP's Retransmission Timer) & RFC 2018 (TCP Selective Acknowledgment)
