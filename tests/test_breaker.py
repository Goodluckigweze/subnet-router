from router.breaker import CircuitBreaker


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def make_breaker(clock):
    return CircuitBreaker(failure_threshold=3, base_open_s=60.0,
                          max_open_s=900.0, clock=clock)


def test_two_failures_keep_breaker_closed():
    clock = FakeClock()
    breaker = make_breaker(clock)
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.state == "closed"
    assert breaker.allow()


def test_third_failure_opens_for_60_seconds():
    clock = FakeClock()
    breaker = make_breaker(clock)
    for _ in range(3):
        breaker.record_failure()
    assert breaker.state == "open"
    assert not breaker.allow()
    assert breaker.remaining_s() == 60.0
    clock.advance(59)
    assert not breaker.allow()
    clock.advance(1)
    assert breaker.allow()
    assert breaker.state == "half_open"


def test_trial_success_closes_and_resets():
    clock = FakeClock()
    breaker = make_breaker(clock)
    for _ in range(3):
        breaker.record_failure()
    clock.advance(60)
    assert breaker.allow()
    breaker.record_success()
    assert breaker.state == "closed"
    assert breaker.consecutive_failures == 0
    assert breaker.open_duration_s == 60.0


def test_trial_failure_doubles_the_wait_up_to_cap():
    clock = FakeClock()
    breaker = make_breaker(clock)
    for _ in range(3):
        breaker.record_failure()
    expected = [120.0, 240.0, 480.0, 900.0, 900.0]
    for wait in expected:
        clock.advance(breaker.open_duration_s)
        assert breaker.allow()
        breaker.record_failure()
        assert breaker.state == "open"
        assert breaker.open_duration_s == wait


def test_success_resets_consecutive_failures():
    clock = FakeClock()
    breaker = make_breaker(clock)
    breaker.record_failure()
    breaker.record_failure()
    breaker.record_success()
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.state == "closed"


def test_half_open_allows_exactly_one_trial():
    clock = FakeClock()
    breaker = make_breaker(clock)
    for _ in range(3):
        breaker.record_failure()
    clock.advance(60)
    assert breaker.allow()
    assert not breaker.allow()


def test_peek_allow_never_consumes_the_trial():
    clock = FakeClock()
    breaker = make_breaker(clock)
    for _ in range(3):
        breaker.record_failure()
    assert not breaker.peek_allow()
    clock.advance(60)
    assert breaker.peek_allow()
    assert breaker.peek_allow()
    assert breaker.state == "open"
    assert breaker.allow()
    assert breaker.state == "half_open"
