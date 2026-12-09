from router.cache import SearchCache, normalise_query


class FakeClock:
    def __init__(self):
        self.now = 5000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def test_normalise_query():
    assert normalise_query("  Bittensor   News ") == "bittensor news"


def test_hit_within_ttl_and_miss_after():
    clock = FakeClock()
    cache = SearchCache(ttl_s=600.0, clock=clock)
    cache.put("Bittensor news", 10, False, {"results": []}, "desearch")
    entry, age, fresh = cache.get("bittensor  news", 10, False)
    assert entry is not None and fresh and age == 0.0
    clock.advance(601)
    entry, age, fresh = cache.get("bittensor news", 10, False)
    # expired entries are still returned, marked not fresh, so the
    # router can serve them as labelled stale data on opt in
    assert entry is not None and not fresh and age == 601.0


def test_key_includes_count_and_summary():
    cache = SearchCache(ttl_s=600.0, clock=FakeClock())
    cache.put("q", 10, False, {"a": 1}, "desearch")
    assert cache.get("q", 15, False)[0] is None
    assert cache.get("q", 10, True)[0] is None
    assert cache.get("q", 10, False)[0]["payload"] == {"a": 1}


def test_missing_key():
    cache = SearchCache(clock=FakeClock())
    assert cache.get("nothing", 10, False) == (None, None, False)
