"""Network status signal for the demo banner. Read only.

One cached finney head read. It never touches routing: providers
keep serving or failing on their own probes. The banner only
tells the caller whether the chain underneath looks live, slow,
or unreadable, so a chain halt is not mistaken for a provider
failure. Disable with ROUTER_NETWORK_STATUS=0.
"""
import json
import os
import threading
import time
import urllib.request

FINNEY_HTTP = "https://entrypoint-finney.opentensor.ai"
_cache = {"height": None, "checked_at": 0.0, "error": None}
_lock = threading.Lock()


def enabled():
    return os.environ.get("ROUTER_NETWORK_STATUS", "1") != "0"


def _refresh():
    try:
        body = json.dumps({"id": 1, "jsonrpc": "2.0",
                           "method": "chain_getHeader",
                           "params": []}).encode()
        req = urllib.request.Request(
            FINNEY_HTTP, data=body,
            headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            header = json.load(resp).get("result") or {}
        height = int(header.get("number", "0x0"), 16)
        with _lock:
            _cache.update(height=height, error=None,
                          checked_at=time.time())
    except Exception as exc:
        with _lock:
            _cache.update(error=f"{type(exc).__name__}",
                          checked_at=time.time())


def network_status(now=None):
    if not enabled():
        return {"state": "disabled",
                "detail": "network status banner is off"}
    now = now or time.time()
    with _lock:
        stale = now - _cache["checked_at"] > 60
        current = dict(_cache)
    if stale:
        # Synchronous: serverless instances freeze after the
        # response, so a background thread may never land.
        _refresh()
        with _lock:
            current = dict(_cache)
    if current["height"]:
        return {"state": "live", "height": current["height"],
                "detail": "finney head readable; routing is "
                          "unaffected by this signal"}
    if current["error"]:
        return {"state": "unknown", "error": current["error"],
                "detail": "finney head could not be read; "
                          "providers still serve on their own "
                          "probes"}
    return {"state": "pending",
            "detail": "first finney head read has not landed"}
