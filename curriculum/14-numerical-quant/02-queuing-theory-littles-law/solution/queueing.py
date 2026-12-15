"""Lesson 14-02: Queuing Theory & Little's Law — M/M/1, M/M/k, M/M/1/K, DES."""

from __future__ import annotations

import heapq
import random
from collections import deque
from dataclasses import dataclass


def little_law_length(arrival_rate: float, mean_sojourn_sec: float) -> float:
    """Mean number in system L = lambda * W. Validate arrival > 0, sojourn >= 0."""
    if arrival_rate <= 0:
        raise ValueError("arrival_rate must be > 0")
    if mean_sojourn_sec < 0:
        raise ValueError("mean_sojourn_sec must be >= 0")
    return arrival_rate * mean_sojourn_sec


def little_law_sojourn(mean_in_system: float, arrival_rate: float) -> float:
    """Mean sojourn W = L / lambda. Validate arrival > 0, mean_in_system >= 0."""
    if arrival_rate <= 0:
        raise ValueError("arrival_rate must be > 0")
    if mean_in_system < 0:
        raise ValueError("mean_in_system must be >= 0")
    return mean_in_system / arrival_rate


@dataclass(frozen=True)
class MM1Metrics:
    rho: float
    prob_empty: float
    mean_in_system: float
    mean_in_queue: float
    mean_sojourn_sec: float
    mean_wait_sec: float


def mm1_metrics(arrival_rate: float, service_rate: float) -> MM1Metrics:
    """M/M/1 closed forms; raise ValueError if rates <= 0 or rho >= 1 (unstable)."""
    if arrival_rate <= 0:
        raise ValueError("arrival_rate must be > 0")
    if service_rate <= 0:
        raise ValueError("service_rate must be > 0")
    rho = arrival_rate / service_rate
    if rho >= 1.0:
        raise ValueError("unstable M/M/1 queue: rho >= 1")
    mean_in_system = rho / (1.0 - rho)
    mean_in_queue = rho * rho / (1.0 - rho)
    return MM1Metrics(
        rho=rho,
        prob_empty=1.0 - rho,
        mean_in_system=mean_in_system,
        mean_in_queue=mean_in_queue,
        mean_sojourn_sec=mean_in_system / arrival_rate,
        mean_wait_sec=mean_in_queue / arrival_rate,
    )


def erlang_b(number_servers: int, offered_load_erlangs: float) -> float:
    """Erlang B blocking probability via stable recursion B0=1, Bk=A*B/(k+A*B)."""
    if number_servers < 1:
        raise ValueError("number_servers must be >= 1")
    if offered_load_erlangs < 0:
        raise ValueError("offered_load_erlangs must be >= 0")
    a = offered_load_erlangs
    b = 1.0
    for k in range(1, number_servers + 1):
        b = a * b / (k + a * b)
    return b


def erlang_c(number_servers: int, arrival_rate: float, service_rate: float) -> float:
    """Erlang C probability an arrival must wait in an M/M/k queue."""
    if number_servers < 1:
        raise ValueError("number_servers must be >= 1")
    if arrival_rate <= 0:
        raise ValueError("arrival_rate must be > 0")
    if service_rate <= 0:
        raise ValueError("service_rate must be > 0")
    a = arrival_rate / service_rate
    if a >= number_servers:
        raise ValueError("unstable M/M/k queue: offered load >= number of servers")
    rho = a / number_servers
    b = erlang_b(number_servers, a)
    return b / (1.0 - rho * (1.0 - b))


@dataclass(frozen=True)
class MMkMetrics:
    prob_wait: float
    mean_in_queue: float
    mean_in_system: float
    mean_wait_sec: float
    mean_sojourn_sec: float
    utilization: float


def mmk_metrics(number_servers: int, arrival_rate: float, service_rate: float) -> MMkMetrics:
    """M/M/k metrics via Wq = C / (k*mu - lambda); raise ValueError if unstable."""
    if number_servers < 1:
        raise ValueError("number_servers must be >= 1")
    if arrival_rate <= 0:
        raise ValueError("arrival_rate must be > 0")
    if service_rate <= 0:
        raise ValueError("service_rate must be > 0")
    a = arrival_rate / service_rate
    if a >= number_servers:
        raise ValueError("unstable M/M/k queue: offered load >= number of servers")
    prob_wait = erlang_c(number_servers, arrival_rate, service_rate)
    mean_wait = prob_wait / (number_servers * service_rate - arrival_rate)
    mean_in_queue = arrival_rate * mean_wait
    return MMkMetrics(
        prob_wait=prob_wait,
        mean_in_queue=mean_in_queue,
        mean_in_system=mean_in_queue + a,
        mean_wait_sec=mean_wait,
        mean_sojourn_sec=mean_wait + 1.0 / service_rate,
        utilization=a / number_servers,
    )


@dataclass(frozen=True)
class MM1KMetrics:
    prob_full: float
    mean_in_system: float
    effective_arrival_rate: float
    mean_sojourn_sec: float


def mm1k_metrics(arrival_rate: float, service_rate: float, capacity: int) -> MM1KMetrics:
    """M/M/1/K metrics; capacity K counts jobs in system; rho >= 1 allowed."""
    if arrival_rate <= 0:
        raise ValueError("arrival_rate must be > 0")
    if service_rate <= 0:
        raise ValueError("service_rate must be > 0")
    if capacity < 1:
        raise ValueError("capacity must be >= 1")
    rho = arrival_rate / service_rate
    # Geometric weights p_n proportional to rho^n. Normalizing directly (from
    # the top when rho > 1) avoids overflow and handles rho == 1 uniformly.
    if rho <= 1.0:
        weights = [rho ** n for n in range(capacity + 1)]
    else:
        weights = [rho ** (n - capacity) for n in range(capacity + 1)]
    total = sum(weights)
    probs = [w / total for w in weights]
    prob_full = probs[capacity]
    mean_in_system = sum(n * p for n, p in enumerate(probs))
    effective = arrival_rate * (1.0 - prob_full)
    mean_sojourn = mean_in_system / effective if effective > 0 else 0.0
    return MM1KMetrics(
        prob_full=prob_full,
        mean_in_system=mean_in_system,
        effective_arrival_rate=effective,
        mean_sojourn_sec=mean_sojourn,
    )


@dataclass(frozen=True)
class SimResult:
    arrivals: int
    departures: int
    mean_in_system: float
    mean_wait_sec: float
    time_avg_queue: float
    duration_sec: float


def simulate_mmk(
    number_servers: int,
    arrival_rate: float,
    service_rate: float,
    num_departures: int = 20000,
    seed: int = 0,
) -> SimResult:
    """Discrete-event M/M/k simulation; mean_wait_sec is mean queue-wait of departed jobs."""
    if number_servers < 1:
        raise ValueError("number_servers must be >= 1")
    if arrival_rate <= 0:
        raise ValueError("arrival_rate must be > 0")
    if service_rate <= 0:
        raise ValueError("service_rate must be > 0")
    if num_departures < 1:
        raise ValueError("num_departures must be >= 1")
    if arrival_rate / service_rate >= number_servers:
        raise ValueError("unstable M/M/k queue: offered load >= number of servers")

    rng = random.Random(seed)
    # Heap events: (time, seq, kind, wait). kind 0=arrival, 1=departure carrying
    # the departing job's queue wait. seq breaks ties so payloads never compare.
    events: list[tuple[float, int, int, float]] = []
    seq = 0

    def push(time: float, kind: int, wait: float = 0.0) -> None:
        nonlocal seq
        heapq.heappush(events, (time, seq, kind, wait))
        seq += 1

    push(rng.expovariate(arrival_rate), 0)

    arrivals = 0
    departures = 0
    in_system = 0
    queue_len = 0
    busy = 0
    waiting: deque[float] = deque()  # enqueue times of queued jobs
    total_wait = 0.0
    area_system = 0.0
    area_queue = 0.0
    last_t = 0.0
    end_time = 0.0

    while events:
        t, _, kind, wait = heapq.heappop(events)
        # Time-weighted areas: counts were constant over [last_t, t).
        area_system += in_system * (t - last_t)
        area_queue += queue_len * (t - last_t)
        last_t = t

        if kind == 0:  # arrival
            arrivals += 1
            in_system += 1
            push(t + rng.expovariate(arrival_rate), 0)
            if busy < number_servers:
                busy += 1
                push(t + rng.expovariate(service_rate), 1, 0.0)
            else:
                waiting.append(t)
                queue_len += 1
        else:  # departure
            departures += 1
            total_wait += wait
            in_system -= 1
            busy -= 1
            if departures >= num_departures:
                end_time = t
                break
            if waiting:
                enqueue_t = waiting.popleft()
                queue_len -= 1
                busy += 1
                push(t + rng.expovariate(service_rate), 1, t - enqueue_t)

    duration = end_time if end_time > 0 else last_t
    return SimResult(
        arrivals=arrivals,
        departures=departures,
        mean_in_system=area_system / duration if duration > 0 else 0.0,
        mean_wait_sec=total_wait / departures if departures > 0 else 0.0,
        time_avg_queue=area_queue / duration if duration > 0 else 0.0,
        duration_sec=duration,
    )
