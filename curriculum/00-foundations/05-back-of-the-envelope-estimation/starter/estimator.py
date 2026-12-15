"""Lesson 00-05: Back-of-the-Envelope Estimation (starter)."""

from __future__ import annotations

# Order-of-magnitude latencies in nanoseconds (Jeff Dean's numbers).
JEFF_DEAN_LATENCY_NS: dict[str, int] = {
    "l1_cache": 1,
    "l2_cache": 4,
    "main_memory": 100,
    "ssd_random_read": 100_000,
    "disk_seek": 10_000_000,
    "same_datacenter_rtt": 500_000,
    "cross_continent_rtt": 150_000_000,
}


def little_law_length(arrival_rate_per_sec: float, mean_latency_sec: float) -> float:
    """Return mean items in system L = lambda * W."""
    raise NotImplementedError("TODO: implement little_law_length")


def little_law_latency(mean_in_system: float, arrival_rate_per_sec: float) -> float:
    """Return mean latency W = L / lambda."""
    raise NotImplementedError("TODO: implement little_law_latency")


def required_concurrency(arrival_rate_per_sec: float, mean_latency_sec: float) -> float:
    """Return servers/workers needed: lambda * W (Little's Law)."""
    raise NotImplementedError("TODO: implement required_concurrency")


def avg_qps(total_users: int, requests_per_user_per_day: float) -> float:
    """Return average queries per second over a day (86400 seconds)."""
    raise NotImplementedError("TODO: implement avg_qps")


def peak_qps(
    total_users: int,
    requests_per_user_per_day: float,
    peak_factor: float = 1.0,
) -> float:
    """Return peak QPS = average QPS * peak_factor."""
    raise NotImplementedError("TODO: implement peak_qps")


def mm1_mean_response_sec(service_time_sec: float, utilization: float) -> float:
    """Return M/M/1 mean response time = service / (1 - rho)."""
    raise NotImplementedError("TODO: implement mm1_mean_response_sec")


def storage_bytes(
    record_bytes: int,
    records_per_day: float,
    retention_days: float,
    replicas: int = 1,
    overhead_factor: float = 1.0,
) -> int:
    """Return total storage bytes (ceiling), including replicas/overhead."""
    raise NotImplementedError("TODO: implement storage_bytes")


def egress_bits_per_sec(qps: float, response_bytes: int) -> float:
    """Return egress bandwidth in bits/sec = qps * bytes * 8."""
    raise NotImplementedError("TODO: implement egress_bits_per_sec")


def max_qps_for_bandwidth(link_bits_per_sec: float, response_bytes: int) -> float:
    """Return max QPS a link can sustain = link_bps / (bytes * 8)."""
    raise NotImplementedError("TODO: implement max_qps_for_bandwidth")


def writes_per_sec_for_fsyncs(
    device_fsyncs_per_sec: float, fsyncs_per_write: float = 1.0
) -> float:
    """Return sustainable writes/sec given a device fsync budget."""
    raise NotImplementedError("TODO: implement writes_per_sec_for_fsyncs")


def iops_needed(writes_per_sec: float, write_amplification: float = 1.0) -> float:
    """Return IOPS needed = writes/sec * write amplification."""
    raise NotImplementedError("TODO: implement iops_needed")


def fmt_bytes(n: int | float) -> str:
    """Return deterministic human-readable size, e.g. '1.5 KiB'."""
    raise NotImplementedError("TODO: implement fmt_bytes")


def capacity_report(
    users: int,
    requests_per_user_per_day: float,
    peak_factor: float,
    response_bytes: int,
    mean_latency_sec: float,
    record_bytes: int,
    records_per_day: float,
    retention_days: float,
    replicas: int = 1,
) -> dict:
    """Return a dict summarising a capacity estimate (see README)."""
    raise NotImplementedError("TODO: implement capacity_report")
