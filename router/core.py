"""The registry: per provider runtime state and routing decisions.

Holds the rolling call window (last 50 calls, probes plus real
traffic), the circuit breaker, the kill switch flag and the state
change history used by the stability part of the score. Routing
picks the highest scored eligible provider, with one deliberate
exception: a simulated provider only ever serves when no real
provider in its class is eligible, whatever its score says.
"""
import time
from collections import deque

from .breaker import CircuitBreaker
from .scoring import TARGET_LATENCY_SECONDS, WINDOW_SIZE, compute_score, \
    state_for_score

HEALTHY = "healthy"
DEGRADED = "degraded"
DOWN = "down"


class CallWindow:
    def __init__(self, size=WINDOW_SIZE):
        self.records = deque(maxlen=size)

    def record(self, ok, latency_s):
        self.records.append((bool(ok), latency_s))

    @property
    def count(self):
        return len(self.records)

    @property
    def success_rate(self):
        if not self.records:
            return None
        return sum(1 for ok, _ in self.records if ok) / len(self.records)

    @property
    def avg_latency_s(self):
        latencies = [lat for ok, lat in self.records
                     if ok and lat is not None]
        if not latencies:
            return None
        return sum(latencies) / len(latencies)


class ProviderRuntime:
    def __init__(self, provider, clock=time.monotonic, wall=time.time):
        self.provider = provider
        self.window = CallWindow()
        self.breaker = CircuitBreaker(clock=clock)
        self.killed = False
        self.last_check_at = None
        self.last_success_at = None
        self.last_probe = None
        self.state_history = []
        self.last_state = None
        self._wall = wall

    def observe_state(self, state):
        now = self._wall()
        if self.last_state is not None and state != self.last_state:
            self.state_history.append(now)
        self.last_state = state
        cutoff = now - 3600.0
        self.state_history = [t for t in self.state_history
                              if t >= cutoff]

    @property
    def state_changes_last_hour(self):
        return len(self.state_history)


class Registry:
    def __init__(self, providers, probe_interval_s=30.0,
                 clock=time.monotonic, wall=time.time):
        self.probe_interval_s = float(probe_interval_s)
        self.clock = clock
        self.wall = wall
        self.runtimes = {p.id: ProviderRuntime(p, clock=clock, wall=wall)
                         for p in providers}

    # Recording ---------------------------------------------------

    def record_probe(self, runtime, outcome):
        runtime.last_check_at = self.wall()
        runtime.last_probe = {
            "ok": outcome.ok,
            "kind": outcome.kind,
            "detail": outcome.detail,
            "latency_s": outcome.latency_s,
        }
        self._record(runtime, outcome.ok, outcome.latency_s,
                     is_probe=True)

    def record_call(self, runtime, ok, latency_s):
        runtime.last_check_at = self.wall()
        self._record(runtime, ok, latency_s, is_probe=False)

    def _record(self, runtime, ok, latency_s, is_probe):
        runtime.window.record(ok, latency_s)
        if ok:
            runtime.last_success_at = self.wall()
            runtime.breaker.record_success()
        elif is_probe or runtime.breaker.state == "half_open":
            # The breaker is driven by probes, per the design. The
            # one exception: a real request that was let through as
            # the half open trial must resolve the trial either way.
            runtime.breaker.record_failure()
        runtime.observe_state(self.state(runtime))

    # Scoring and state --------------------------------------------

    def score(self, runtime):
        provider = runtime.provider
        target = TARGET_LATENCY_SECONDS.get(provider.capability)
        if runtime.last_success_at is None:
            since_success = None
        else:
            since_success = self.wall() - runtime.last_success_at
        return compute_score(
            success_rate=runtime.window.success_rate,
            avg_latency_s=runtime.window.avg_latency_s,
            target_latency_s=target,
            seconds_since_last_success=since_success,
            probe_interval_s=self.probe_interval_s,
            state_changes_last_hour=runtime.state_changes_last_hour,
        )

    def state(self, runtime, chain_cache=None):
        provider = runtime.provider
        if runtime.killed:
            return "killed"
        if not provider.configured:
            return "not_configured"
        if runtime.breaker.state == "open":
            return DOWN
        score, _parts = self.score(runtime)
        state = state_for_score(score, runtime.window.count > 0)
        if (state == HEALTHY and chain_cache is not None
                and provider.netuid is not None
                and chain_cache.subnet_collapsed(provider.netuid)):
            return DEGRADED
        return state

    # Routing -------------------------------------------------------

    def eligible(self, capability, chain_cache=None):
        """Providers in a class that may serve now, best first.

        Scores order real providers against other real providers,
        and simulated providers against other simulated providers.
        They never order a simulated stand-in ahead of a real
        provider: every eligible real provider comes first, even
        when the stand-in has the higher score or lower latency.
        The stand-in is therefore only reached when no eligible
        real provider can serve the request.
        """
        real_candidates = []
        simulated_candidates = []
        for runtime in self.runtimes.values():
            provider = runtime.provider
            if provider.capability != capability:
                continue
            if not provider.configured or runtime.killed:
                continue
            if not runtime.breaker.peek_allow():
                continue
            score, _parts = self.score(runtime)
            candidates = (simulated_candidates if provider.simulated
                          else real_candidates)
            candidates.append((-score, runtime))
        real_candidates.sort(key=lambda item: item[0])
        simulated_candidates.sort(key=lambda item: item[0])
        return [runtime for _neg_score, runtime
                in real_candidates + simulated_candidates]

    def routing_choice(self, capability, chain_cache=None):
        chosen = self.eligible(capability, chain_cache)
        return chosen[0].provider.id if chosen else None

    def retry_hint_s(self, capability):
        """Smallest remaining breaker wait in the class, or the
        probe interval when no breaker is open."""
        waits = []
        for runtime in self.runtimes.values():
            if runtime.provider.capability != capability:
                continue
            remaining = runtime.breaker.remaining_s()
            if remaining > 0:
                waits.append(remaining)
        if waits:
            return int(min(waits)) + 1
        return int(self.probe_interval_s)

    # Status --------------------------------------------------------

    def status(self, chain_cache=None):
        providers = []
        for runtime in self.runtimes.values():
            provider = runtime.provider
            score, parts = self.score(runtime)
            state = self.state(runtime, chain_cache)
            runtime.observe_state(state)
            providers.append({
                "id": provider.id,
                "name": provider.name,
                "capability": provider.capability,
                "coverage": provider.coverage,
                "subnet": provider.netuid,
                "simulated": provider.simulated,
                "state": state,
                "score": score,
                "score_parts": parts,
                "success_rate": runtime.window.success_rate,
                "calls_in_window": runtime.window.count,
                "avg_latency_seconds": (
                    round(runtime.window.avg_latency_s, 3)
                    if runtime.window.avg_latency_s is not None
                    else None),
                "last_check_at": runtime.last_check_at,
                "last_success_at": runtime.last_success_at,
                "last_probe": runtime.last_probe,
                "breaker": {
                    "state": runtime.breaker.state,
                    "retry_after_seconds": int(
                        runtime.breaker.remaining_s()) + (
                        1 if runtime.breaker.remaining_s() > 0 else 0),
                },
                "killed": runtime.killed,
            })
        routing = {}
        for capability in ("chat", "search", "storage"):
            routing[capability] = self.routing_choice(capability,
                                                      chain_cache)
        return {"providers": providers, "routing": routing}
