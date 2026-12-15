"""Lesson 00-05 Reference Solution: Back-of-the-Envelope Estimation."""

from __future__ import annotations

import math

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

_SECONDS_PER_DAY = 86_400


def little_law_length(arrival_rate_per_sec: float, mean_latency_sec: float) -> float:
    """Return mean items in system L = lambda * W."""
    if arrival_rate_per_sec < 0:
        raise ValueError("arrival_rate_per_sec must be >= 0")
    if mean_latency_sec < 0:
        raise ValueError("mean_latency_sec must be >= 0")
    return float(arrival_rate_per_sec * mean_latency_sec)


def little_law_latency(mean_in_system: float, arrival_rate_per_sec: float) -> float:
    """Return mean latency W = L / lambda."""
    if mean_in_system < 0:
        raise ValueError("mean_in_system must be >= 0")
    if arrival_rate_per_sec <= 0:
        raise ValueError("arrival_rate_per_sec must be > 0")
    return float(mean_in_system / arrival_rate_per_sec)


def required_concurrency(arrival_rate_per_sec: float, mean_latency_sec: float) -> float:
    """Return servers/workers needed: lambda * W (Little's Law)."""
    return little_law_length(arrival_rate_per_sec, mean_latency_sec)


def avg_qps(total_users: int, requests_per_user_per_day: float) -> float:
    """Return average queries per second over a day (86400 seconds)."""
    if total_users <= 0:
        raise ValueError("total_users must be > 0")
    if requests_per_user_per_day <= 0:
        raise ValueError("requests_per_user_per_day must be > 0")
    return float(total_users * requests_per_user_per_day / _SECONDS_PER_DAY)


def peak_qps(
    total_users: int,
    requests_per_user_per_day: float,
    peak_factor: float = 1.0,
) -> float:
    """Return peak QPS = average QPS * peak_factor."""
    if peak_factor < 1.0:
        raise ValueError("peak_factor must be >= 1")
    return avg_qps(total_users, requests_per_user_per_day) * peak_factor


def mm1_mean_response_sec(service_time_sec: float, utilization: float) -> float:
    """Return M/M/1 mean response time = service / (1 - rho)."""
    if service_time_sec <= 0:
        raise ValueError("service_time_sec must be > 0")
    if not (0 <= utilization < 1):
        raise ValueError("utilization must satisfy 0 <= rho < 1")
    return float(service_time_sec / (1.0 - utilization))


def storage_bytes(
    record_bytes: int,
    records_per_day: float,
    retention_days: float,
    replicas: int = 1,
    overhead_factor: float = 1.0,
) -> int:
    """Return total storage bytes (ceiling), including replicas/overhead."""
    if record_bytes <= 0:
        raise ValueError("record_bytes must be > 0")
    if records_per_day <= 0:
        raise ValueError("records_per_day must be > 0")
    if retention_days <= 0:
        raise ValueError("retention_days must be > 0")
    if replicas < 1:
        raise ValueError("replicas must be >= 1")
    if overhead_factor <= 0:
        raise ValueError("overhead_factor must be > 0")
    total = (
        record_bytes
        * records_per_day
        * retention_days
        * replicas
        * overhead_factor
    )
    return int(math.ceil(total))


def egress_bits_per_sec(qps: float, response_bytes: int) -> float:
    """Return egress bandwidth in bits/sec = qps * bytes * 8."""
    if qps < 0:
        raise ValueError("qps must be >= 0")
    if response_bytes < 0:
        raise ValueError("response_bytes must be >= 0")
    return float(qps * response_bytes * 8)


def max_qps_for_bandwidth(link_bits_per_sec: float, response_bytes: int) -> float:
    """Return max QPS a link can sustain = link_bps / (bytes * 8)."""
    if link_bits_per_sec <= 0:
        raise ValueError("link_bits_per_sec must be > 0")
    if response_bytes <= 0:
        raise ValueError("response_bytes must be > 0")
    return float(link_bits_per_sec / (response_bytes * 8))


def writes_per_sec_for_fsyncs(
    device_fsyncs_per_sec: float, fsyncs_per_write: float = 1.0
) -> float:
    """Return sustainable writes/sec given a device fsync budget."""
    if device_fsyncs_per_sec <= 0:
        raise ValueError("device_fsyncs_per_sec must be > 0")
    if fsyncs_per_write <= 0:
        raise ValueError("fsyncs_per_write must be > 0")
    return float(device_fsyncs_per_sec / fsyncs_per_write)


def iops_needed(writes_per_sec: float, write_amplification: float = 1.0) -> float:
    """Return IOPS needed = writes/sec * write amplification."""
    if writes_per_sec < 0:
        raise ValueError("writes_per_sec must be >= 0")
    if write_amplification <= 0:
        raise ValueError("write_amplification must be > 0")
    return float(writes_per_sec * write_amplification)


def fmt_bytes(n: int | float) -> str:
    """Return deterministic human-readable size, e.g. '1.5 KiB'.

    Below 1024 the value is shown as integer bytes. Otherwise the
    largest unit (KiB/MiB/GiB/TiB) where value >= 1 is used, formatted
    with two decimals and trailing zeros stripped.
    """
    if n < 0:
        raise ValueError("n must be >= 0")
    if n < 1024:
        if float(n).is_integer():
            return f"{int(n)} B"
        text = f"{float(n):.2f}".rstrip("0").rstrip(".")
        return f"{text} B"
    units = ["KiB", "MiB", "GiB", "TiB"]
    value = float(n)
    idx = -1
    while value >= 1024 and idx < len(units) - 1:
        value /= 1024
        idx += 1
    # Rounding to 2 decimals can spill to 1024.00; promote a unit.
    formatted = f"{value:.2f}"
    if formatted == "1024.00" and idx < len(units) - 1:
        value /= 1024
        idx += 1
        formatted = f"{value:.2f}"
    text = formatted.rstrip("0").rstrip(".")
    return f"{text} {units[idx]}"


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
    avg = avg_qps(users, requests_per_user_per_day)
    peak = peak_qps(users, requests_per_user_per_day, peak_factor)
    concurrency = required_concurrency(peak, mean_latency_sec)
    egress = egress_bits_per_sec(peak, response_bytes)
    storage = storage_bytes(
        record_bytes, records_per_day, retention_days, replicas=replicas
    )
    return {
        "avg_qps": avg,
        "peak_qps": peak,
        "required_concurrency_at_peak": concurrency,
        "egress_bits_per_sec_at_peak": egress,
        "storage_bytes": storage,
        "storage_human": fmt_bytes(storage),
    }
