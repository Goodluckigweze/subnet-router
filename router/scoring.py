"""Provider scoring as a pure function.

The rule (also stated in README.md, and shown in parts on the status
endpoint so anyone can audit it):

- 50 points: success rate over the last 50 calls (probes plus real
  traffic), scaled linearly.
- 30 points: speed. Full marks at or under the per class target
  latency, falling linearly to zero at 4 times the target.
- 10 points: freshness. Full marks when the last successful check
  landed within one probe interval, falling linearly to zero at 10
  probe intervals.
- 10 points: stability. Full marks with no state changes in the last
  hour, minus 2 points per state change, floor zero.

The function takes plain numbers and returns a score plus the parts,
so it is unit tested without any provider, clock or network.
"""

SUCCESS_POINTS = 50.0
SPEED_POINTS = 30.0
FRESHNESS_POINTS = 10.0
STABILITY_POINTS = 10.0
WINDOW_SIZE = 50

# Per class target latencies in seconds. Chat scores the models call
# for probes and time to first byte for real calls (a full chat answer
# cannot be probed cheaply). Search scores a full search call.
# Storage scores a HeadBucket call.
TARGET_LATENCY_SECONDS = {
    "chat": 1.5,
    "search": 2.0,
    "storage": 1.0,
}


def speed_points(avg_latency_s, target_s):
    if avg_latency_s is None or target_s is None or target_s <= 0:
        return 0.0
    if avg_latency_s <= target_s:
        return SPEED_POINTS
    if avg_latency_s >= 4.0 * target_s:
        return 0.0
    return SPEED_POINTS * (4.0 * target_s - avg_latency_s) / (3.0 * target_s)


def freshness_points(seconds_since_last_success, probe_interval_s):
    if seconds_since_last_success is None or probe_interval_s <= 0:
        return 0.0
    if seconds_since_last_success <= probe_interval_s:
        return FRESHNESS_POINTS
    horizon = 10.0 * probe_interval_s
    if seconds_since_last_success >= horizon:
        return 0.0
    span = horizon - probe_interval_s
    return FRESHNESS_POINTS * (horizon - seconds_since_last_success) / span


def stability_points(state_changes_last_hour):
    return max(0.0, STABILITY_POINTS - 2.0 * state_changes_last_hour)


def compute_score(success_rate, avg_latency_s, target_latency_s,
                  seconds_since_last_success, probe_interval_s,
                  state_changes_last_hour):
    """Return (score, parts).

    success_rate is None when the provider has no recorded calls yet;
    that scores zero on the success part rather than pretending.
    """
    success = 0.0 if success_rate is None else SUCCESS_POINTS * success_rate
    parts = {
        "success": round(success, 1),
        "speed": round(speed_points(avg_latency_s, target_latency_s), 1),
        "freshness": round(freshness_points(seconds_since_last_success,
                                            probe_interval_s), 1),
        "stability": round(stability_points(state_changes_last_hour), 1),
    }
    return round(sum(parts.values()), 1), parts


def state_for_score(score, has_calls):
    """Coarse state from a score. The circuit breaker and the kill
    switch override this in the registry; this is only the mapping
    from score to the healthy, degraded, down labels."""
    if not has_calls:
        return "unknown"
    if score >= 70.0:
        return "healthy"
    if score >= 40.0:
        return "degraded"
    return "down"
