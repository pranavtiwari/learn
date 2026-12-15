# Lesson 14-02: Queuing Theory & Little's Law Simulator (M/M/1 & M/M/k)

**Track:** `14-numerical-quant` | **Difficulty:** L2 (Builder) | **Language:** Python | **Est. Time:** 75 min

> Reference: [`../../../guides/latency-numbers.md`](../../../guides/latency-numbers.md) for hardware latency budgets that feed service-rate estimates.

---

## 1. Why This Matters

Every server, thread pool, and connection backlog is a queue. The single most destructive misconception in capacity planning is *"utilization is 80%, so latency is only 25% worse than empty-system latency"* — false: as utilization $\rho \to 1$, mean queueing delay diverges like $1/(1-\rho)$. At $\rho = 0.9$ a queue already holds ~9 jobs on average; at $\rho = 0.99$, ~99. Little's Law turns two measurable quantities (throughput and latency) into the third (concurrency) with no distributional assumptions, and Erlang-C tells you that **one pooled queue of $k$ servers beats $k$ separate queues** at the same total utilization — the quantitative reason for shared thread pools and pooled DB connections.

---

## 2. Core Mental Model

### Little's Law: $L = \lambda W$

In steady state, mean number in system $L$ = arrival rate $\lambda$ × mean sojourn time (wait + service) $W$. It holds for *any* queue, any distributions, any discipline — a conservation law. Watch units: $\lambda$ [jobs/s] × $W$ [s] = $L$ [jobs]. Two of the three quantities pin the third.

### M/M/1: The Knee of the Curve

Poisson arrivals ($\lambda$), exponential service ($\mu$), 1 server, infinite buffer. Utilization $\rho = \lambda/\mu < 1$ is required for stability:

$$L = \frac{\rho}{1-\rho}, \quad L_q = \frac{\rho^2}{1-\rho}, \quad W = \frac{L}{\lambda}, \quad W_q = \frac{L_q}{\lambda}, \quad P_0 = 1-\rho$$

Intuition: geometrically distributed number-in-system with mean $\rho/(1-\rho)$. The $1/(1-\rho)$ term is the knee — latency barely moves until $\rho \approx 0.7$, then explodes:

```text
mean sojourn W (normalized, 1/mu = 1)
 ^
 |                                                  *
 |                                              *
 |                                          *
 |                                      *
 |                                  *
 |                             *
 |                       *
 |                 *
 |           *
 |      *
 |  * * *
 +------------------------------------------------> rho
   0    .2   .4   .5   .6   .7   .8   .85  .9  .95 .99
   flat/knee region          |<-- knee -->|  wall
   (little queueing pain)    (plan headroom)  (rho->1: diverges)
```

Rule of thumb: keep $\rho \le 0.7$–$0.8$ for latency-sensitive tiers; the last 10% of utilization costs more latency than the first 70%.

### M/M/k and Erlang C: Pooling Wins

$k$ pooled servers sharing one queue. Offered load $A = \lambda/\mu$ (Erlangs); per-server utilization $\rho = A/k < 1$. The probability an arrival must wait is the **Erlang C** formula, computed stably from the Erlang B recursion $B_0 = 1$, $B_k = A B_{k-1}/(k + A B_{k-1})$ (recursion avoids overflow in $A^k/k!$):

$$C(k, A) = \frac{B_k}{1 - \rho(1 - B_k)}, \qquad W_q = \frac{C}{k\mu - \lambda}, \qquad L_q = \lambda W_q, \qquad L = L_q + A$$

Four separate M/M/1 queues at $\rho = 0.9$ each have far worse waits than one pooled M/M/4 at the same $\rho$ — pooling absorbs bursts any free server can serve.

### M/M/1/K: Finite Capacity Drops Jobs

System holds at most $K$ jobs (including in service); arrivals finding it full are lost. Here $\rho \ge 1$ is allowed — the queue stays bounded *because* excess work is shed. With $p_n = p_0 \rho^n$, $p_0 = (1-\rho)/(1-\rho^{K+1})$ (or $1/(K+1)$ when $\rho = 1$): blocking probability $p_K$, effective arrival rate $\lambda_{\text{eff}} = \lambda(1-p_K)$, and $W = L/\lambda_{\text{eff}}$ (Little's Law over *admitted* jobs).

### Discrete-Event Simulation (DES)

A seeded simulator (heap of future events, exponential interarrival/service times from `random.Random(seed).expovariate`) cross-checks the closed forms. Time-average in-system/queue lengths by integrating the piecewise-constant count between events; `mean_wait_sec` averages each departed job's time *waiting in queue before service begins* (compare against analytic $W_q$, not $W$). Simulate until a fixed number of departures completes so comparisons use a controlled horizon.

**Edge cases:** $\rho \ge 1$ with infinite buffer is unstable — analytic formulas raise `ValueError` rather than return infinities/negatives, and the simulator refuses unstable configs. Non-positive rates, $k < 1$, $K < 1$, negative loads/times all raise `ValueError`.

---

## 3. Hands-On Exercise

Start your workspace:
```bash
./learn start 14-02
```

Open `work/14-02/queueing.py` and implement:

1. `little_law_length(arrival_rate, mean_sojourn_sec) -> float` — $L = \lambda W$; validate arrival $> 0$, sojourn $\ge 0$.
2. `little_law_sojourn(mean_in_system, arrival_rate) -> float` — $W = L/\lambda$; same validation.
3. `@dataclass(frozen=True) MM1Metrics` with `rho, prob_empty, mean_in_system, mean_in_queue, mean_sojourn_sec, mean_wait_sec`; `mm1_metrics(arrival_rate, service_rate)` — raise `ValueError` if rates $\le 0$ or $\rho \ge 1$.
4. `erlang_b(number_servers, offered_load_erlangs) -> float` — stable recursion above; validate servers $\ge 1$, load $\ge 0$.
5. `erlang_c(number_servers, arrival_rate, service_rate) -> float` — probability of waiting; raise `ValueError` if servers $< 1$, rates $\le 0$, or $A \ge k$.
6. `@dataclass(frozen=True) MMkMetrics` with `prob_wait, mean_in_queue, mean_in_system, mean_wait_sec, mean_sojourn_sec, utilization`; `mmk_metrics(k, arrival_rate, service_rate)` using $W_q = C/(k\mu-\lambda)$, $L_q = \lambda W_q$, $L = L_q + A$, $W = W_q + 1/\mu$.
7. `@dataclass(frozen=True) MM1KMetrics` with `prob_full, mean_in_system, effective_arrival_rate, mean_sojourn_sec`; `mm1k_metrics(arrival_rate, service_rate, capacity)` — capacity $K$ counts jobs *in system*; $\rho \ge 1$ allowed; validate $K \ge 1$.
8. `@dataclass(frozen=True) SimResult` with `arrivals, departures, mean_in_system, mean_wait_sec, time_avg_queue, duration_sec`; `simulate_mmk(number_servers, arrival_rate, service_rate, num_departures=20000, seed=0)` — heap-based DES with seeded exponentials; stop at the `num_departures`-th departure; `mean_wait_sec` is mean queue-wait of departed jobs.

Run the automated test suite:
```bash
./learn test 14-02
```

---

## 4. Further Reading
- Leonard Kleinrock, *Queueing Systems, Vol. 1: Theory* (1975) — Little's Law and M/M/1 analysis.
- Gross & Harris, *Fundamentals of Queueing Theory* — Erlang B/C formulas and pooling.
- [`../../../guides/latency-numbers.md`](../../../guides/latency-numbers.md) — repo guide for converting latency budgets into service rates $\mu$.
