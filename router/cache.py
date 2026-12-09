"""Search result cache.

Results are cached for a fixed TTL (10 minutes by default), keyed on
the normalised query plus count and summary flag. An expired entry is
kept until replaced so the router can serve it as clearly labelled
stale data when a caller explicitly opts in with the X-Allow-Stale
header. Chat is never cached. Files are never cached.
"""
import time


def normalise_query(query):
    return " ".join(str(query).lower().split())


def cache_key(query, count, summary):
    return (normalise_query(query), int(count), bool(summary))


class SearchCache:
    def __init__(self, ttl_s=600.0, clock=time.time):
        self.ttl_s = float(ttl_s)
        self.clock = clock
        self._entries = {}

    def put(self, query, count, summary, payload, provider_id):
        key = cache_key(query, count, summary)
        self._entries[key] = {
            "payload": payload,
            "provider_id": provider_id,
            "stored_at": self.clock(),
        }

    def get(self, query, count, summary):
        """Return (entry, age_s, fresh) or (None, None, False)."""
        entry = self._entries.get(cache_key(query, count, summary))
        if entry is None:
            return None, None, False
        age = self.clock() - entry["stored_at"]
        return entry, age, age <= self.ttl_s

    def clear(self):
        self._entries.clear()
