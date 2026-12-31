import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import load_fixture
from router.app import create_app
from router.config import Settings
from router.errors import ProviderError
from router.providers import (ProbeOutcome, Provider,
                              SimulatedChatProvider)


class FakeChatProvider(Provider):
    capability = "chat"

    def __init__(self, pid, behavior="ok", netuid=None,
                 default=None, configured=True, latency=0.01):
        self.id = pid
        self.name = f"Fake {pid}"
        self.netuid = netuid
        self.behavior = behavior
        self.calls = 0
        self.default = default
        self.last_payload = None
        self._configured = configured
        self.latency = latency

    @property
    def configured(self):
        return self._configured

    def default_model(self):
        return self.default

    async def probe(self, client, paid=False):
        from router.providers import ProbeOutcome
        return ProbeOutcome(True, 0.01, "fake", "ok")

    async def chat(self, client, payload):
        self.calls += 1
        self.last_payload = payload
        if self.behavior == "server_error":
            raise ProviderError("server", "fake provider exploded",
                                status=500)
        if self.behavior == "timeout":
            raise ProviderError("timeout", "fake provider timed out")
        if self.behavior == "client_error":
            raise ProviderError("client", "bad request shape",
                                status=400)
        body = {
            "id": "chatcmpl-fake",
            "object": "chat.completion",
            "model": payload.get("model"),
            "choices": [{"index": 0,
                         "message": {"role": "assistant",
                                     "content": f"answer from "
                                                f"{self.id}"},
                         "finish_reason": "stop"}],
        }
        return body, self.latency


class CountingSimulatedChatProvider(SimulatedChatProvider):
    def __init__(self):
        super().__init__()
        self.calls = 0

    async def chat(self, client, payload):
        self.calls += 1
        return await super().chat(client, payload)


class FakeSearchProvider(Provider):
    capability = "search"
    id = "desearch"
    name = "Desearch"
    netuid = 22

    def __init__(self, behavior="ok"):
        self.behavior = behavior
        self.calls = 0

    async def probe(self, client, paid=False):
        from router.providers import ProbeOutcome
        return ProbeOutcome(True, 0.01, "fake", "ok")

    async def search(self, client, query, count, summary):
        self.calls += 1
        if self.behavior == "fail":
            raise ProviderError("server", "search exploded",
                                status=502)
        return ({"query": query,
                 "results": [{"title": "t", "url": "https://x.example",
                              "published_date": None,
                              "highlights": []}],
                 "summary": None, "cost_usd": 0.003,
                 "currency": "USD", "provider": "desearch",
                 "subnet": 22}, 0.01)


class FakeSocialSearchProvider(Provider):
    capability = "search"
    id = "datauniverse"
    name = "Data Universe"
    netuid = 13
    coverage = "social search only (X and Reddit)"

    def __init__(self, behavior="ok"):
        self.behavior = behavior
        self.calls = 0

    async def probe(self, client, paid=False):
        from router.providers import ProbeOutcome
        return ProbeOutcome(True, 0.01, "fake", "ok")

    async def search(self, client, query, count, summary):
        self.calls += 1
        if self.behavior == "fail":
            raise ProviderError("server", "social search exploded",
                                status=502)
        return ({"query": query,
                 "results": [{"title": "t",
                              "url": "https://x.com/a",
                              "published_date": None,
                              "highlights": [],
                              "source": "X"}],
                 "summary": None, "cost_usd": None,
                 "currency": None, "provider": "datauniverse",
                 "subnet": 13}, 0.01)


def make_client(providers, settings=None):
    app = create_app(settings=settings or Settings(),
                     providers=providers, start_background=False)
    return TestClient(app), app


CHAT_BODY = {"model": "some-model",
             "messages": [{"role": "user", "content": "hello"}]}


def test_failover_to_next_provider_names_who_served():
    bad = FakeChatProvider("badchat", behavior="server_error")
    good = FakeChatProvider("goodchat", behavior="ok")
    client, _app = make_client([bad, good])
    resp = client.post("/v1/chat/completions", json=CHAT_BODY)
    assert resp.status_code == 200
    assert resp.headers["x-served-by"] == "goodchat"
    assert resp.json()["choices"][0]["message"]["content"] == \
        "answer from goodchat"
    assert bad.calls == 1 and good.calls == 1


def test_no_model_named_uses_provider_default_not_stand_in():
    # Regression from the live demo on 2026-12-10: a chat call
    # with no model named failed at the real provider, which
    # needs a model on every call, and landed on the stand-in.
    real = FakeChatProvider("realchat", behavior="ok",
                            default="real-default-model")
    client, _app = make_client([real, SimulatedChatProvider()])
    body = {"messages": [{"role": "user", "content": "hello"}]}
    resp = client.post("/v1/chat/completions", json=body)
    assert resp.status_code == 200
    assert resp.headers["x-served-by"] == "realchat"
    assert resp.headers["x-router-served-by"] == "realchat"
    assert resp.headers["x-model-default"] == "real-default-model"
    assert "x-simulated" not in resp.headers
    assert real.last_payload["model"] == "real-default-model"
    assert resp.json()["model"] == "real-default-model"


def seed_healthy(app, provider_id, latency):
    registry = app.state.registry
    registry.record_probe(
        registry.runtimes[provider_id],
        ProbeOutcome(True, latency, "fake", "ok"))


def test_blank_model_real_provider_beats_faster_stand_in_on_tie():
    # Regression from the unrecorded demo run on 2026-12-10. Both
    # providers score 100 and the local stand-in is faster, but a
    # healthy real provider must still serve a blank model call.
    real = FakeChatProvider("realchat", behavior="ok",
                            default="real-default-model",
                            latency=1.4)
    sim = CountingSimulatedChatProvider()
    client, app = make_client([sim, real])
    seed_healthy(app, "realchat", 1.4)
    seed_healthy(app, "simulated-chat", 0.001)

    status = client.get("/v1/status").json()
    by_id = {p["id"]: p for p in status["providers"]}
    assert by_id["realchat"]["score"] == 100.0
    assert by_id["simulated-chat"]["score"] == 100.0
    assert by_id["simulated-chat"]["avg_latency_seconds"] < \
        by_id["realchat"]["avg_latency_seconds"]
    assert status["routing"]["chat"] == "realchat"

    body = {"messages": [{"role": "user", "content": "hello"}]}
    resp = client.post("/v1/chat/completions", json=body)
    assert resp.status_code == 200
    assert resp.headers["x-served-by"] == "realchat"
    assert resp.headers["x-model-default"] == "real-default-model"
    assert "x-simulated" not in resp.headers
    assert real.calls == 1
    assert sim.calls == 0


def test_stand_in_serves_when_real_is_down_or_not_configured():
    sim = CountingSimulatedChatProvider()
    real = FakeChatProvider("realchat", behavior="ok",
                            default="real-default-model")
    client, app = make_client([sim, real])
    seed_healthy(app, "simulated-chat", 0.001)
    registry = app.state.registry
    for _ in range(3):
        registry.record_probe(
            registry.runtimes["realchat"],
            ProbeOutcome(False, None, "fake", "down"))

    body = {"messages": [{"role": "user", "content": "hello"}]}
    resp = client.post("/v1/chat/completions", json=body)
    assert resp.status_code == 200
    assert resp.headers["x-served-by"] == "simulated-chat"
    assert resp.headers["x-simulated"] == "true"
    assert real.calls == 0
    assert sim.calls == 1

    sim = CountingSimulatedChatProvider()
    real = FakeChatProvider("realchat", behavior="ok",
                            default="real-default-model",
                            configured=False)
    client, app = make_client([sim, real])
    seed_healthy(app, "simulated-chat", 0.001)
    resp = client.post("/v1/chat/completions", json=body)
    assert resp.status_code == 200
    assert resp.headers["x-served-by"] == "simulated-chat"
    assert resp.headers["x-simulated"] == "true"
    assert real.calls == 0
    assert sim.calls == 1


def test_named_model_routing_unchanged_by_stand_in_score():
    real = FakeChatProvider("realchat", behavior="ok",
                            default="real-default-model",
                            latency=1.4)
    sim = CountingSimulatedChatProvider()
    client, app = make_client([sim, real])
    seed_healthy(app, "realchat", 1.4)
    seed_healthy(app, "simulated-chat", 0.001)

    resp = client.post("/v1/chat/completions", json=CHAT_BODY)
    assert resp.status_code == 200
    assert resp.headers["x-served-by"] == "realchat"
    assert "x-model-default" not in resp.headers
    assert "x-simulated" not in resp.headers
    assert real.last_payload["model"] == "some-model"
    assert resp.json()["model"] == "some-model"
    assert real.calls == 1
    assert sim.calls == 0


def test_client_error_does_not_fail_over():
    bad_request = FakeChatProvider("picky", behavior="client_error")
    good = FakeChatProvider("goodchat", behavior="ok")
    client, _app = make_client([bad_request, good])
    resp = client.post("/v1/chat/completions", json=CHAT_BODY)
    assert resp.status_code == 400
    assert good.calls == 0


def test_all_down_gives_honest_503_shape():
    bad = FakeChatProvider("badchat", behavior="timeout")
    client, _app = make_client([bad])
    resp = client.post("/v1/chat/completions", json=CHAT_BODY)
    assert resp.status_code == 503
    err = resp.json()["error"]
    assert err["providers_tried"][0]["provider"] == "badchat"
    assert "state" in err["providers_tried"][0]
    assert err["retry_after_seconds"] >= 1
    assert resp.headers["retry-after"] == str(
        err["retry_after_seconds"])


def test_simulated_only_serves_when_real_is_unavailable():
    real = FakeChatProvider("realchat", behavior="ok")
    sim = SimulatedChatProvider()
    client, _app = make_client([real, sim])
    resp = client.post("/v1/chat/completions", json=CHAT_BODY)
    assert resp.headers["x-served-by"] == "realchat"

    real.behavior = "server_error"
    resp = client.post("/v1/chat/completions", json=CHAT_BODY)
    assert resp.status_code == 200
    assert resp.headers["x-served-by"] == "simulated-chat"
    assert resp.headers["x-simulated"] == "true"
    text = resp.json()["choices"][0]["message"]["content"]
    assert text.startswith("SIMULATED RESPONSE")


def test_status_marks_simulated_and_routing_choice():
    real = FakeChatProvider("realchat", behavior="ok")
    client, _app = make_client([real, SimulatedChatProvider()])
    payload = client.get("/v1/status").json()
    by_id = {p["id"]: p for p in payload["providers"]}
    assert by_id["simulated-chat"]["simulated"] is True
    assert "stand-in" in by_id["simulated-chat"]["name"]
    assert payload["routing"]["chat"] == "realchat"
    assert any("stand-in" in note for note in payload["notes"])


def test_no_keys_means_not_configured_and_no_fake_healthy():
    client, _app = make_client(None)
    payload = client.get("/v1/status").json()
    by_id = {p["id"]: p for p in payload["providers"]}
    assert by_id["chutes"]["state"] == "not_configured"
    assert by_id["fortytwo"]["state"] == "not_configured"
    assert any("Fortytwo" in note for note in payload["notes"])
    assert by_id["desearch"]["state"] == "not_configured"
    assert by_id["hippius"]["state"] == "not_configured"
    assert payload["routing"]["search"] is None
    assert payload["routing"]["storage"] is None
    # chat falls back to the labelled stand-in, never to a fake real
    # provider answer
    resp = client.post("/v1/chat/completions", json=CHAT_BODY)
    assert resp.headers["x-served-by"] == "simulated-chat"
    # search and files answer an honest 503
    resp = client.post("/v1/search", json={"query": "bittensor"})
    assert resp.status_code == 503
    resp = client.put("/v1/files/a.txt", content=b"x")
    assert resp.status_code == 503
    tried = resp.json()["error"]["providers_tried"]
    assert tried[0]["state"] == "not_configured"


def test_search_fails_over_within_the_search_class():
    desearch = FakeSearchProvider(behavior="fail")
    social = FakeSocialSearchProvider()
    client, _app = make_client([desearch, social])
    resp = client.post("/v1/search", json={"query": "bittensor"})
    assert resp.status_code == 200
    assert resp.headers["x-served-by"] == "datauniverse"
    body = resp.json()
    assert body["provider"] == "datauniverse"
    assert body["subnet"] == 13
    assert body["results"][0]["source"] == "X"
    assert desearch.calls == 1 and social.calls == 1

    # and the other way round
    social2 = FakeSocialSearchProvider(behavior="fail")
    desearch2 = FakeSearchProvider()
    client2, _app2 = make_client([social2, desearch2])
    resp2 = client2.post("/v1/search", json={"query": "bittensor"})
    assert resp2.status_code == 200
    assert resp2.headers["x-served-by"] == "desearch"


def test_status_presents_search_coverage_honestly():
    client, _app = make_client(None)
    payload = client.get("/v1/status").json()
    by_id = {p["id"]: p for p in payload["providers"]}
    assert by_id["datauniverse"]["state"] == "not_configured"
    assert by_id["datauniverse"]["subnet"] == 13
    assert by_id["desearch"]["coverage"] == "web and social search"
    assert by_id["datauniverse"]["coverage"] == \
        "social search only (X and Reddit)"
    assert any("like for like" in note
               for note in payload["notes"])


def test_fortytwo_only_configured_chat_provider_serves():
    from router.app import default_providers
    settings = Settings(fortytwo_api_key="sk-ft-v1-test")
    app = create_app(settings=settings,
                     providers=default_providers(settings),
                     start_background=False)
    chat_fixture = load_fixture("fortytwo_chat_completion.json")

    def handler(request):
        if request.url.host == "api.fortytwo.network":
            assert request.headers.get("authorization") == \
                "Bearer sk-ft-v1-test"
            return httpx.Response(200, json=chat_fixture)
        if request.url.host == "llm.chutes.ai":
            return httpx.Response(
                200, json=load_fixture("chutes_models.json"))
        return httpx.Response(404, text="unexpected host")

    app.state.http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler))
    client = TestClient(app)
    payload = client.get("/v1/status").json()
    by_id = {p["id"]: p for p in payload["providers"]}
    assert by_id["fortytwo"]["state"] != "not_configured"
    assert by_id["fortytwo"]["simulated"] is False
    assert by_id["fortytwo"]["subnet"] is None
    assert by_id["chutes"]["state"] == "not_configured"
    # a real provider is the routing choice, ahead of the stand-in
    assert payload["routing"]["chat"] == "fortytwo"
    resp = client.post("/v1/chat/completions", json=CHAT_BODY)
    assert resp.status_code == 200
    assert resp.headers["x-served-by"] == "fortytwo"
    assert "x-simulated" not in resp.headers
    text = resp.json()["choices"][0]["message"]["content"]
    assert text.startswith("Fortytwo")


def test_search_cache_hit_fresh_bypass_and_stale_opt_in():
    search = FakeSearchProvider()
    client, app = make_client([search])
    first = client.post("/v1/search", json={"query": "Bittensor"})
    assert first.headers["x-cache"] == "miss"
    second = client.post("/v1/search", json={"query": "bittensor"})
    assert second.headers["x-cache"] == "hit"
    assert search.calls == 1
    third = client.post("/v1/search",
                        json={"query": "bittensor", "fresh": True})
    assert third.headers["x-cache"] == "miss"
    assert search.calls == 2

    # age the cached entry past the TTL, then break the provider
    cache = app.state.search_cache
    for entry in cache._entries.values():
        entry["stored_at"] -= 100000
    search.behavior = "fail"
    refused = client.post("/v1/search",
                          json={"query": "bittensor", "fresh": True})
    assert refused.status_code == 503
    stale = client.post("/v1/search", json={"query": "bittensor"},
                        headers={"X-Allow-Stale": "true"})
    assert stale.status_code == 200
    assert stale.headers["x-stale"] == "true"
    assert stale.json()["stale"] is True
    assert stale.json()["stale_age_seconds"] > 600


def test_kill_switch_needs_admin_key_and_removes_provider():
    settings = Settings(admin_key="sekret")
    real = FakeChatProvider("chutes", behavior="ok", netuid=64)
    client, _app = make_client([real, SimulatedChatProvider()],
                               settings=settings)
    refused = client.post("/v1/admin/break-subnet-64", json={})
    assert refused.status_code == 403
    killed = client.post("/v1/admin/break-subnet-64", json={},
                         headers={"X-Admin-Key": "sekret"})
    assert killed.status_code == 200
    assert killed.json()["killed"] is True
    payload = client.get("/v1/status").json()
    by_id = {p["id"]: p for p in payload["providers"]}
    assert by_id["chutes"]["state"] == "killed"
    resp = client.post("/v1/chat/completions", json=CHAT_BODY)
    assert resp.headers["x-served-by"] == "simulated-chat"
    restored = client.post(
        "/v1/admin/providers/chutes/restore", json={},
        headers={"X-Admin-Key": "sekret"})
    assert restored.json()["killed"] is False
    resp = client.post("/v1/chat/completions", json=CHAT_BODY)
    assert resp.headers["x-served-by"] == "chutes"


def test_admin_disabled_without_admin_key():
    client, _app = make_client([FakeChatProvider("chutes")])
    resp = client.post("/v1/admin/break-subnet-64", json={})
    assert resp.status_code == 503
    assert "not configured" in resp.json()["error"]["message"]


def test_router_key_auth_when_configured():
    settings = Settings(router_api_key="routerkey")
    client, _app = make_client([FakeChatProvider("only")],
                               settings=settings)
    assert client.post("/v1/chat/completions",
                       json=CHAT_BODY).status_code == 401
    ok = client.post("/v1/chat/completions", json=CHAT_BODY,
                     headers={"Authorization": "Bearer routerkey"})
    assert ok.status_code == 200
    # status stays public
    assert client.get("/v1/status").status_code == 200


def test_model_fallback_within_chutes(monkeypatch):
    from router.providers import ChutesProvider
    settings = Settings(chutes_api_key="cpk_test")
    chutes = ChutesProvider(settings)
    chutes.catalog = ["model-a", "model-b"]
    models_fixture = load_fixture("chutes_chat_completion.json")

    def handler(request):
        import json as jsonlib
        payload = jsonlib.loads(request.content)
        if payload.get("model") == "model-a":
            return httpx.Response(400, text="model not available")
        return httpx.Response(200, json=models_fixture)

    app = create_app(settings=settings, providers=[chutes],
                     start_background=False)
    app.state.http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler))
    client = TestClient(app)
    resp = client.post("/v1/chat/completions",
                       json={"model": "model-a",
                             "messages": [{"role": "user",
                                           "content": "hi"}]})
    assert resp.status_code == 200
    assert resp.headers["x-served-by"] == "chutes"
    assert resp.headers["x-model-fallback"] == \
        "requested model-a, served model-b"


def test_network_status_flag(monkeypatch):
    from router.network import network_status
    monkeypatch.setenv("ROUTER_NETWORK_STATUS", "0")
    assert network_status()["state"] == "disabled"
    monkeypatch.setenv("ROUTER_NETWORK_STATUS", "1")
    assert network_status()["state"] in (
        "live", "unknown", "pending")
