import asyncio

import httpx
import pytest

from conftest import load_fixture
from router.config import Settings
from router.errors import ProviderError
from router.providers import (ChutesProvider, DesearchProvider,
                              FortytwoProvider, HippiusProvider,
                              SimulatedChatProvider)


def run(coro):
    return asyncio.run(coro)


def mock_client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_chutes_probe_reads_catalog_from_fixture():
    fixture = load_fixture("chutes_models.json")

    def handler(request):
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json=fixture)

    provider = ChutesProvider(Settings(chutes_api_key="cpk_test"))
    outcome = run(provider.probe(mock_client(handler)))
    assert outcome.ok
    assert len(provider.catalog) == 3
    fallback = provider.fallback_model(provider.catalog[0])
    assert fallback == provider.catalog[1]


def test_chutes_not_configured_without_key():
    provider = ChutesProvider(Settings())
    assert provider.configured is False


def test_chutes_chat_success_and_error_kinds():
    fixture = load_fixture("chutes_chat_completion.json")

    def ok_handler(request):
        return httpx.Response(200, json=fixture)

    provider = ChutesProvider(Settings(chutes_api_key="cpk_test"))
    body, latency = run(provider.chat(
        mock_client(ok_handler),
        {"model": "m", "messages": [{"role": "user",
                                     "content": "hi"}]}))
    assert body["choices"][0]["message"]["content"].startswith(
        "Bittensor")
    assert latency >= 0

    def failing(status, text):
        def handler(request):
            return httpx.Response(status, text=text)
        return handler

    cases = [(500, "boom", "server"), (401, "no", "auth"),
             (400, "model not found", "model"),
             (400, "bad request", "client")]
    for status, text, kind in cases:
        with pytest.raises(ProviderError) as caught:
            run(provider.chat(mock_client(failing(status, text)),
                              {"model": "m", "messages": []}))
        assert caught.value.kind == kind


def test_fortytwo_not_configured_without_key():
    provider = FortytwoProvider(Settings())
    assert provider.configured is False
    # Fortytwo is a real provider but not a subnet, so it carries
    # no netuid and is not labelled simulated.
    assert provider.netuid is None
    assert provider.simulated is False
    assert provider.capability == "chat"


def test_fortytwo_probe_sends_key_and_reads_catalog():
    fixture = load_fixture("fortytwo_models.json")
    seen = {}

    def handler(request):
        assert request.url.path == "/v1/models"
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json=fixture)

    provider = FortytwoProvider(
        Settings(fortytwo_api_key="sk-ft-v1-test"))
    outcome = run(provider.probe(mock_client(handler)))
    assert outcome.ok
    # Fortytwo needs the key on every request, the models list
    # included, unlike the keyless Chutes models call.
    assert seen["auth"] == "Bearer sk-ft-v1-test"
    assert len(provider.catalog) == 3
    assert "qwen/qwen3.8-27b" in provider.catalog


def test_fortytwo_probe_reports_rejected_key():
    def handler(request):
        return httpx.Response(401, json={"error": {
            "code": "invalid_api_key", "message": "bad key"}})

    provider = FortytwoProvider(
        Settings(fortytwo_api_key="sk-ft-v1-test"))
    outcome = run(provider.probe(mock_client(handler)))
    assert outcome.ok is False
    assert "401" in outcome.detail


def test_fortytwo_chat_success_and_error_kinds():
    fixture = load_fixture("fortytwo_chat_completion.json")

    def ok_handler(request):
        assert request.headers.get("authorization") == \
            "Bearer sk-ft-v1-test"
        return httpx.Response(200, json=fixture)

    provider = FortytwoProvider(
        Settings(fortytwo_api_key="sk-ft-v1-test"))
    body, latency = run(provider.chat(
        mock_client(ok_handler),
        {"model": "qwen/qwen3.8-27b",
         "messages": [{"role": "user", "content": "hi"}]}))
    assert body["choices"][0]["message"]["content"].startswith(
        "Fortytwo")
    assert latency >= 0

    def failing(status, text):
        def handler(request):
            return httpx.Response(status, text=text)
        return handler

    cases = [
        (500, "boom", "server"),
        (401, '{"error": {"code": "invalid_api_key"}}', "auth"),
        # Fortytwo spend limits: the account monthly limit is a
        # 402, and a key hitting its own limit is a 429 with a
        # billing code. Both mean this provider cannot serve but
        # another chat provider can, so both fail over.
        (402, '{"error": {"code": "account_spend_limit_reached"}}',
         "auth"),
        (429, '{"error": {"code": "billing_limit_exceeded"}}',
         "auth"),
        (400, "model not available", "model"),
        (400, "bad request", "client"),
    ]
    for status, text, kind in cases:
        with pytest.raises(ProviderError) as caught:
            run(provider.chat(mock_client(failing(status, text)),
                              {"model": "m", "messages": []}))
        assert caught.value.kind == kind


def test_desearch_count_mapping_matches_live_spec():
    # The live OpenAPI spec allows count values of 10, 15 or 20 only.
    assert DesearchProvider.map_count(1) == 10
    assert DesearchProvider.map_count(10) == 10
    assert DesearchProvider.map_count(12) == 15
    assert DesearchProvider.map_count(20) == 20
    assert DesearchProvider.map_count(99) == 20
    assert DesearchProvider.map_count(None) == 10


def test_desearch_search_normalises_fixture():
    fixture = load_fixture("desearch_search_response.json")
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        import json
        seen["payload"] = json.loads(request.content)
        return httpx.Response(200, json=fixture)

    provider = DesearchProvider(Settings(desearch_api_key="dsk_test"))
    result, _latency = run(provider.search(mock_client(handler),
                                           "bittensor news", 10, True))
    assert seen["auth"] == "dsk_test"
    assert seen["payload"]["count"] == 10
    assert seen["payload"]["summary"] is True
    assert result["provider"] == "desearch"
    assert result["subnet"] == 22
    assert result["cost_usd"] == 0.003
    assert result["summary"].startswith("Two sources")
    assert result["results"][0]["url"].startswith("https://")


def test_desearch_probe_openapi_and_paid():
    fixture = load_fixture("desearch_search_response.json")

    def handler(request):
        if request.url.path == "/openapi.json":
            return httpx.Response(200, json={"openapi": "3.1.0"})
        return httpx.Response(200, json=fixture)

    provider = DesearchProvider(Settings(desearch_api_key="dsk_test"))
    cheap = run(provider.probe(mock_client(handler), paid=False))
    assert cheap.ok and cheap.kind == "openapi"
    paid = run(provider.probe(mock_client(handler), paid=True))
    assert paid.ok and paid.kind == "paid_search"


class FakeS3:
    def __init__(self):
        self.store = {}

    def head_bucket(self, Bucket):
        return {}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.store[Key] = (Body, ContentType)
        return {}

    def get_object(self, Bucket, Key):
        from botocore.exceptions import ClientError
        if Key not in self.store:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey"},
                 "ResponseMetadata": {"HTTPStatusCode": 404}},
                "GetObject")
        data, content_type = self.store[Key]

        class Body:
            def read(self):
                return data

        return {"Body": Body(), "ContentType": content_type}


def test_hippius_roundtrip_and_missing_key():
    settings = Settings(hippius_access_key="a", hippius_secret_key="s",
                        hippius_bucket="router-bucket")
    provider = HippiusProvider(settings, s3_client=FakeS3())
    assert provider.configured is True
    run(provider.put_file("hello.txt", b"hello", "text/plain"))
    data, content_type, _lat = run(provider.get_file("hello.txt"))
    assert data == b"hello"
    assert content_type == "text/plain"
    outcome = run(provider.probe(None))
    assert outcome.ok
    with pytest.raises(ProviderError) as caught:
        run(provider.get_file("missing.txt"))
    assert caught.value.kind == "client"
    assert caught.value.status == 404


def test_hippius_not_configured_without_bucket():
    settings = Settings(hippius_access_key="a", hippius_secret_key="s")
    assert HippiusProvider(settings).configured is False


def test_simulated_provider_labels_itself():
    provider = SimulatedChatProvider()
    body, _lat = run(provider.chat(None, {
        "model": "anything",
        "messages": [{"role": "user", "content": "prove failover"}]}))
    text = body["choices"][0]["message"]["content"]
    assert text.startswith("SIMULATED RESPONSE")
    assert body["simulated"] is True
    assert provider.simulated is True
    assert "stand-in" in provider.name
