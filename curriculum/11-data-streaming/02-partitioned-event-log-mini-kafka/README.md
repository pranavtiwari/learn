# Lesson 11-02: Partitioned Event Log & Consumer Groups (Mini Kafka)

**Track:** `11-data-streaming` | **Difficulty:** L3 (Systems Engineer) | **Language:** Go | **Est. Time:** 90 min
**Prerequisite:** 05-01, 06-03

> Reference: Kafka design paper / "The Log" (Jay Kreps); Kafka consumer-group protocol docs.

---

## 1. Why This Matters

Message queues delete messages on delivery and couple producers to consumers; a partitioned append-only log instead retains an ordered, durable record sequence per partition that many consumer groups can replay independently. Kafka's model scales by partitioning (keyed records route deterministically, preserving per-key order) and by consumer groups (each partition assigned to exactly one member, rebalanced on join/leave, with committed offsets giving at-least-once delivery). Segments + sparse indexes keep reads sequential and recovery bounded after a crash.

---

## 2. Core Mental Model

```text
topic "orders" (3 partitions)          consumer group g1
 key "k1" ──FNV hash──► p2 : [off0][off1][off2] ... segment files roll at segmentMaxBytes
 key ""   ──round-robin► p0/p1/p2      members sorted; partition p -> members[p % len(members)]
Poll: fetch from committed offset, advance fetch position only (NOT committed)
CommitOffset(o): o is the NEXT offset to consume; persisted, survives restart
Crash: appends are framed (len+crc+payload) and synced; reopen replays segments
```

Invariants and edge cases:

- **Offsets** are per-partition, dense, starting at 0. `EndOffset` is the next offset to be written. Reading at `EndOffset` returns empty (no error); beyond it is `ErrOffsetOutOfRange`.
- **Keyed routing** is deterministic (FNV-1a % partitions) so all records for a key stay in one partition in append order. Empty key uses per-topic round-robin.
- **Segment rolling:** when current segment size + frame > `segmentMaxBytes`, start a new segment file. A segment may exceed the limit by one frame.
- **Groups** are bound to one topic for life. Assignment is deterministic: sorted members, partition `p` → `members[p % n]`. Join/leave rebalances immediately; a partition's new owner starts fetching from the group's committed offset (at-least-once: uncommitted fetched records are redelivered).
- **Poll vs Commit:** `Poll` advances only the in-memory fetch position of that member; progress is durable only via `CommitOffset`. Different groups have fully independent fetch/committed state.

---

## 3. Hands-On Exercise

Start your workspace:

```bash
./learn start 11-02
```

Open `work/11-02/eventlog.go` (package `eventlog`) and implement:

```go
type Record struct { Topic string; Partition int; Offset int64; Key string; Value []byte; Timestamp int64 }

func NewBroker(dir string, segmentMaxBytes int) (*Broker, error) // recovers topics+groups from dir
func (b *Broker) CreateTopic(name string, partitions int) error
func (b *Broker) Append(topic, key string, value []byte) (partition int, offset int64, err error)
func (b *Broker) Read(topic string, partition int, offset int64, max int) ([]Record, error)
func (b *Broker) EndOffset(topic string, partition int) (int64, error)
func (b *Broker) Partitions(topic string) (int, error)
func (b *Broker) JoinGroup(group, topic, member string) (map[int]string, error) // partition -> member
func (b *Broker) LeaveGroup(group, member string) (map[int]string, error)
func (b *Broker) Assignment(group, member string) ([]int, error)
func (b *Broker) CommitOffset(group, topic string, partition int, offset int64) error // next-to-consume
func (b *Broker) Committed(group, topic string, partition int) (int64, bool, error)
func (b *Broker) Poll(group, member, topic string, max int) ([]Record, error)
func (b *Broker) Close() error
```

Errors: `ErrInvalidInput` (empty dir/group/member, `segmentMaxBytes<=0`, `partitions<=0`, `max<=0`, bad topic name, group topic mismatch), `ErrTopicExists`, `ErrTopicNotFound`, `ErrInvalidPartition`, `ErrOffsetOutOfRange` (negative, beyond end, commit beyond end), `ErrGroupNotFound`, `ErrMemberNotFound`, `ErrClosed`.

Run the automated test suite:

```bash
./learn test 11-02
```

---

## 4. Further Reading

- Jay Kreps, "The Log: What every software engineer should know about real-time data's unifying abstraction."
- Kafka documentation: consumer-group rebalance protocol and offset/commit semantics.
- Kleppmann, *Designing Data-Intensive Applications*, ch. 11 (stream processing).
