"""Lesson 14-02: Queuing Theory & Little's Law — M/M/1, M/M/k, M/M/1/K, DES."""

from __future__ import annotations

import heapq
import random
from collections import deque
from dataclasses import dataclass


def little_law_length(arrival_rate: float, mean_sojourn_sec: float) -> float:
    """Mean number in system L = lambda * W. Validate arrival > 0, sojourn >= 0."""
    raise NotImplementedError("TODO: implement little_law_length")


def little_law_sojourn(mean_in_system: float, arrival_rate: float) -> float:
    """Mean sojourn W = L / lambda. Validate arrival > 0, mean_in_system >= 0."""
    raise NotImplementedError("TODO: implement little_law_sojourn")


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
    raise NotImplementedError("TODO: implement mm1_metrics")


def erlang_b(number_servers: int, offered_load_erlangs: float) -> float:
    """Erlang B blocking probability via stable recursion B0=1, Bk=A*B/(k+A*B)."""
    raise NotImplementedError("TODO: implement erlang_b")


def erlang_c(number_servers: int, arrival_rate: float, service_rate: float) -> float:
    """Erlang C probability an arrival must wait in an M/M/k queue."""
    raise NotImplementedError("TODO: implement erlang_c")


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
    raise NotImplementedError("TODO: implement mmk_metrics")


@dataclass(frozen=True)
class MM1KMetrics:
    prob_full: float
    mean_in_system: float
    effective_arrival_rate: float
    mean_sojourn_sec: float


def mm1k_metrics(arrival_rate: float, service_rate: float, capacity: int) -> MM1KMetrics:
    """M/M/1/K metrics; capacity K counts jobs in system; rho >= 1 allowed."""
    raise NotImplementedError("TODO: implement mm1k_metrics")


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
    raise NotImplementedError("TODO: implement simulate_mmk")
