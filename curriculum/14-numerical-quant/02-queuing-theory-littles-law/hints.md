# Hints for 14-02: Queuing Theory & Little's Law

## Level 1 — Little's Law and the M/M/1 Knee

Everything is $L = \lambda W$ with consistent units. For M/M/1, set $\rho = \lambda/\mu$ first, then $L = \rho/(1-\rho)$, $L_q = \rho^2/(1-\rho)$ (jobs in queue exclude the one in service), $W = L/\lambda$, $W_q = L_q/\lambda$, $P_0 = 1-\rho$. Sketch $W$ vs $\rho$ mentally: it is flat until ~0.7, then blows up like $1/(1-\rho)$ — that divergence is exactly why $\rho \ge 1$ must raise `ValueError` instead of producing a negative or infinite answer.

### Validation pattern

Check rates before dividing: arrivals/services $\le 0$, negative times/loads, servers/capacity $< 1$ all raise `ValueError`. Zero sojourn/length is legal (empty system, $L = 0$).

## Level 2 — Erlang B Recursion, Erlang C, and M/M/k via $W_q$

Never compute $A^k/k!$ directly — it overflows. Use the recursion $B_0 = 1$, $B_j = A B_{j-1}/(j + A B_{j-1})$:

- Erlang C: with $B = B_k(A)$ and $\rho = A/k$, probability of waiting is $C = B / (1 - \rho(1-B))$. For $k = 1$, $B = A/(1+A)$ and $C$ collapses to $\rho = A$ (an arrival waits iff the single server is busy) — a good sanity check that M/M/k reduces to M/M/1.
- M/M/k: derive everything from the wait formula $W_q = C/(k\mu - \lambda)$, then $L_q = \lambda W_q$ (Little applied to the queue), $L = L_q + A$, $W = W_q + 1/\mu$, utilization $= A/k$. Going through $W_q$ avoids fragile $L_q$ variants that fail the M/M/1 special case.
- M/M/1/K: probabilities are geometric, $p_n \propto \rho^n$ for $n = 0..K$. Normalize the weights (divide by their sum) instead of relying on the closed form for $p_0$; this handles $\rho = 1$ (uniform) and $\rho > 1$ uniformly. Then $p_{\text{full}} = p_K$, $\lambda_{\text{eff}} = \lambda(1-p_K)$, $W = L/\lambda_{\text{eff}}$ over admitted jobs.

## Level 3 — Discrete-Event Simulation Pitfalls

- **Time-weighted averages, not sample averages:** between events the counts are constant, so accumulate `area += count * (t_now - t_last)` *before* applying each event, then divide by the end time (the `num_departures`-th departure time). Averaging counts at events only biases the estimate.
- **Wait vs. sojourn:** record each job's enqueue time; when it starts service, its wait is `service_start - enqueue`. Carry that wait on its departure event and average over *departed* jobs — this estimates analytic $W_q$, not $W$.
- **Heap events need a tie-breaker:** push `(time, seq, kind, payload)` with a monotonically increasing `seq` so simultaneous events never compare payloads. Schedule the next arrival at every arrival; on departure, if the waiting queue is non-empty, immediately promote the head job and schedule its departure.
- **Refuse unstable configs** ($A \ge k$, non-positive rates, $k < 1$, `num_departures < 1`) with `ValueError` — otherwise the loop never reaches the departure target.
