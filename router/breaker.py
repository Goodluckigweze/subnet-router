"""Circuit breaker for one provider.

Rule (from DESIGN.md): a provider that fails 3 probes in a row leaves
rotation for 60 seconds. After the wait it gets one trial probe.
Success returns it to rotation and resets the wait. Failure reopens
the breaker and doubles the wait, up to a cap of 15 minutes.

The clock is injected so tests can move time without sleeping.
"""
import time

CLOSED = "closed"
OPEN = "open"
HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(self, failure_threshold=3, base_open_s=60.0,
                 max_open_s=900.0, clock=time.monotonic):
        self.failure_threshold = failure_threshold
        self.base_open_s = float(base_open_s)
        self.max_open_s = float(max_open_s)
        self.clock = clock
        self.state = CLOSED
        self.consecutive_failures = 0
        self.opened_at = None
        self.open_duration_s = float(base_open_s)
        self.trial_in_flight = False

    def allow(self, now=None):
        """True when a probe or request may be attempted now."""
        now = self.clock() if now is None else now
        if self.state == CLOSED:
            return True
        if self.state == OPEN:
            if now - self.opened_at >= self.open_duration_s:
                self.state = HALF_OPEN
                self.trial_in_flight = True
                return True
            return False
        # HALF_OPEN: exactly one trial at a time.
        if self.trial_in_flight:
            return False
        self.trial_in_flight = True
        return True

    def peek_allow(self, now=None):
        """Non mutating version of allow(): would a trial be
        permitted now? Used for status and routing previews so that
        merely looking never consumes the trial."""
        now = self.clock() if now is None else now
        if self.state == CLOSED:
            return True
        if self.state == OPEN:
            return now - self.opened_at >= self.open_duration_s
        return not self.trial_in_flight

    def record_success(self):
        self.state = CLOSED
        self.consecutive_failures = 0
        self.opened_at = None
        self.open_duration_s = self.base_open_s
        self.trial_in_flight = False

    def record_failure(self, now=None):
        now = self.clock() if now is None else now
        self.trial_in_flight = False
        if self.state == HALF_OPEN:
            self.open_duration_s = min(self.max_open_s,
                                        self.open_duration_s * 2.0)
            self.state = OPEN
            self.opened_at = now
            return
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.failure_threshold:
            self.state = OPEN
            self.opened_at = now

    def remaining_s(self, now=None):
        """Seconds left on the current open wait, zero when closed."""
        if self.state != OPEN:
            return 0.0
        now = self.clock() if now is None else now
        return max(0.0, self.open_duration_s - (now - self.opened_at))
