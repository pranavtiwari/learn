# Hints for 04-06: Reliable Transport over UDP

## Level 1 — Clean Binary Framing & CRC32
Header before SACKs is `14` bytes: `CRC32 (4B) | Seq (4B) | Ack (4B) | Flags (1B) | SACKLen (1B)`.
Compute `crc32.ChecksumIEEE(buf[4:])` on encode and verify `crc32.ChecksumIEEE(raw[4:]) == expectedCRC` on decode, checking slice bounds carefully against truncated packets.

## Level 2 — Receiver Out-of-Order Reassembly & SACKs
Maintain `expectedSeq uint32` and `buffer map[uint32][]byte`:
- If `pkt.Seq < r.expectedSeq`: duplicate already delivered — ignore payload, still send an ACK!
- If `pkt.Seq == r.expectedSeq`: append payload to `r.ready`, increment `r.expectedSeq++`, and drain consecutive `r.buffer[r.expectedSeq]` entries!
- If `pkt.Seq > r.expectedSeq`: store `pkt.Payload` in `r.buffer[pkt.Seq]`.
- Build `SACK` list from sorted keys in `r.buffer` (capped at e.g. 16 entries so packet stays compact) and send `Packet{Ack: r.expectedSeq, Flags: FlagAck, SACK: sacks}`.

## Level 3 — Sender Sliding Window, SACKs & Fast Retransmit
Track `unacked map[uint32]*sentSegment` (`seq`, `payload`, `sentAtMs`, `acked bool`, `retransmitted bool`), plus `nextSeq`, `sendBase` (oldest unacked), and `dupAckCount`.
When an ACK arrives:
- Mark every `seq < pkt.Ack` and every `seq` in `pkt.SACK` as acked (observing RTT on non-retransmitted segments — Karn's algorithm!).
- If `pkt.Ack > sendBase`: advance `sendBase = pkt.Ack`, reset `dupAckCount = 0`, call `cc.OnAck()`.
- Else if `pkt.Ack == sendBase` and there are unacked packets: increment `dupAckCount`. When `dupAckCount == 3`, call `cc.OnTripleDupAck()` and immediately retransmit `sendBase`!
In `Step(nowMs)`:
1. Retransmit any unacked segment where `nowMs - seg.sentAtMs >= int64(rtt.RTO())` (call `cc.OnTimeout()` once per timeout round).
2. Send queued new segments while `inFlightCount < max(1, int(cc.Cwnd()))`.
