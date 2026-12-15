# Architecture Decision Record (ADR) & RFC Critique Drills

Staff engineers spend as much time **preventing bad designs before they are coded** as writing code themselves.

## How to Use These Drills
1. Open an RFC below and read it like you are the **on-call staff reviewer**.
2. Before expanding the **Review Rubric**, write down every flaw you spot across:
   - Correctness & data consistency (races, idempotency, partial failures)
   - Security & trust boundaries
   - Scale, backpressure & memory bounds
   - Operability & failure recovery
3. Expand the rubric to compare your findings against production failure modes.

## Available RFC Drills
| # | Title | Focus Areas | File |
|---|---|---|---|
| `01` | Payment Webhook Processor v1 | Idempotency, HMAC verification, DB transactions, backpressure, DLQs | [01-payment-webhook-processor.md](01-payment-webhook-processor.md) |
