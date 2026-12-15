# RFC-01: Payment Webhook Processor v1 (Critique Drill)

> **Exercise:** This design doc has **6 serious production flaws** planted in it. Read the proposal carefully and list every correctness, security, reliability, and scaling bug *before* opening the review rubric at the bottom.

---

## Proposed Design

### Context
We need to ingest payment status webhooks (`payment.succeeded`, `payment.failed`) from an external payment provider (`PayFast`), update customer order state in PostgreSQL, and email receipts.

### Architecture
1. **Ingress Endpoint (`POST /webhooks/payfast`)**:
   - Reads the JSON body and parses `event_id`, `order_id`, and `status`.
   - Authenticates the sender by checking the request header `X-PayFast-Token == CONFIG.SHARED_SECRET`.
   - Immediately pushes the parsed event into an in-memory Python `queue.Queue()` (unbounded) and returns `200 OK` so we respond fast.
2. **Background Worker Pool (8 threads)**:
   - Pops an event from the in-memory queue.
   - Opens a PostgreSQL transaction:
     - Updates `orders SET status = :status WHERE id = :order_id`.
     - If `status == "succeeded"`, calls the external `EmailService` HTTP API (`POST https://email.internal/send`) *inside the transaction* to send the receipt; if the email call fails, rolls back the DB transaction and puts the event back at the front of the queue to retry immediately.
     - Commits the DB transaction.
3. **Kafka Event Bridge (Future v2 note)**:
   - When we move to Kafka consumers later, each worker will call `consumer.commit_offsets()` right after reading a batch from Kafka, then process the events asynchronously across worker threads.

---

## Your Task
List every flaw you would flag in an RFC review comment before looking below.

---

<details>
<summary><strong>Click to reveal Staff-Engineer Review Rubric (6 Critical Flaws)</strong></summary>

1. **No Idempotency / Duplicate Event Handling:**
   - Webhooks are *at-least-once* delivery (providers retry on timeouts). Processing the same `event_id` twice—or processing an out-of-order `payment.failed` after `payment.succeeded`—can corrupt order state or send duplicate receipts.
   - *Fix:* Store processed `event_id`s in a unique-indexed `processed_events` table (or use monotonic state transitions + idempotency keys) inside the DB transaction.

2. **Weak Authentication & No Replay Protection:**
   - Comparing a static shared header with `==` leaks bytes via timing side-channels and proves nothing about payload integrity if intercepted/replayed.
   - *Fix:* Verify an **HMAC-SHA256 signature** over the raw request body + timestamp using constant-time comparison (`hmac.compare_digest`), and reject timestamps older than e.g. 5 minutes.

3. **Unbounded In-Memory Queue Loses Data on Crash & Risks OOM:**
   - Returning `200 OK` after pushing to an in-memory `queue.Queue()` means **every queued payment webhook vanishes permanently** if the process crashes, restarts, or deploys—and a traffic spike causes unbounded memory growth (OOM).
   - *Fix:* Persist the raw event durably (DB inbox/outbox table or Kafka/SQS) *before* returning `200 OK`, and enforce bounded queues / backpressure (`429`/`503`).

4. **External HTTP Call Inside a Database Transaction:**
   - Calling `EmailService` inside a Postgres transaction holds DB locks and connection pool slots open across unpredictable network latency (or stalls/timeouts), starving the entire DB under slow email responses. Also, if email succeeds and DB commit fails, the customer gets a receipt for an unpaid order!
   - *Fix:* Use the **Transactional Outbox** pattern: commit the order update + an `email_outbox` row atomically, then dispatch emails asynchronously from the outbox.

5. **Immediate Infinite Re-queueing (Poison Pill & Retry Storm):**
   - Putting failed events back on the queue immediately without max attempts, exponential backoff, or a **Dead-Letter Queue (DLQ)** turns a single malformed payload or brief EmailService blip into a CPU-spinning infinite retry loop.
   - *Fix:* Add bounded retries with exponential backoff + jitter and route permanently failing messages to a DLQ with alerting.

6. **Non-Atomic Offset Commit ("At-Most-Once" Data Loss in v2):**
   - Calling `commit_offsets()` *before* processing finishes means a crash mid-batch skips uncommitted work forever.
   - *Fix:* Only commit offsets *after* durable processing/persistence completes (or store offsets in the same DB transaction).

</details>
