"""Serverless maximisation: on demand free probing, total request
deadline, scheduled chain snapshot, per instance honesty and the
4.5 MB upload ceiling. No live or paid calls."""
import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient

from router.app import UPLOAD_LIMIT_BYTES, create_app
from router.chain import ChainHealthCache, ChainSnapshot, SubnetHealth
from router.config import Settings
from router.providers import (ChutesProvider, DataUniverseProvider,
                              DesearchProvider, ProbeOutcome, Provider,
                              SimulatedChatProvider)


class CountingProvider(Provider):
    capability = "chat"

    def __init__(self, pid, configured=True, free_without_key=False,
                 paid_only=False, delay=0.0):
        self.id = pid
        self.name = f"Fake {pid}"
        self._configured = configured
        self.free_probe_without_key = free_without_key
        self.paid_probe_only = paid_only
        self.delay = delay
        self.probes = 0
        self.probe_paid_flags = []
        self.catalog = ["model-a", "model-b"] if pid == "chutes" else []

    @property
    def configured(self):
        return self._configured

    async def probe(self, client, paid=False):
        self.probes += 1
        self.probe_paid_flags.append(paid)
        if self.delay:
            await asyncio.sleep(self.delay)
        return ProbeOutcome(True, 0.01, "fake", "ok")

    async def chat(self, client, payload):
        if self.delay:
            await asyncio.sleep(self.delay)
        return {"id": "x", "choices": []}, 0.01


def make_client(providers, **settings_kwargs):
    settings = Settings(**settings_kwargs)
    app = create_app(settings=settings, providers=providers,
                     chain_cache=ChainHealthCache(),
                     start_background=False)
    return TestClient(app)


def test_on_demand_probes_free_only_once_per_interval():
    chutes = CountingProvider("chutes", configured=False,
                              free_without_key=True)
    desearch = CountingProvider("desearch", configured=False,
                                free_without_key=True)
    desearch.capability = "search"
    du = CountingProvider("datauniverse", configured=True,
                          paid_only=True)
    du.capability = "search"
    fortytwo = CountingProvider("fortytwo", configured=False)
    sim = SimulatedChatProvider()
    client = make_client(
        [chutes, desearch, du, fortytwo, sim],
        on_demand_probing=True, on_demand_probe_interval_s=60)
    payload = client.get("/v1/status").json()
    # Keyless free checks ran, paid-only and keyed-unconfigured did not.
    assert chutes.probes == 1 and chutes.probe_paid_flags == [False]
    assert desearch.probes == 1
    assert du.probes == 0
    assert fortytwo.probes == 0
    assert payload["probing"]["paid_probes_on_demand"] is False
    assert payload["probing"]["free_checks"]["chutes"]["ok"] is True
    assert payload["probing"]["free_checks"]["datauniverse"][
        "skipped"].startswith("paid probe only")
    by_id = {p["id"]: p for p in payload["providers"]}
    # Catalog evidence never promotes an unconfigured provider.
    assert by_id["chutes"]["state"] == "not_configured"
    assert payload["routing"]["chat"] == "simulated-chat"
    # Second status inside the interval does not probe again.
    client.get("/v1/status")
    assert chutes.probes == 1


def test_models_catalog_live_while_chutes_not_configured():
    chutes = CountingProvider("chutes", configured=False,
                              free_without_key=True)
    client = make_client([chutes, SimulatedChatProvider()],
                         on_demand_probing=True)
    body = client.get("/v1/chat/models").json()
    assert body["models"] == ["model-a", "model-b"]
    assert body["configured"] is False
    assert "not_configured" in body["note"]
    assert chutes.probes == 1


def test_real_provider_free_probe_flags():
    settings = Settings()
    assert ChutesProvider(settings).free_probe_without_key is True
    assert DesearchProvider(settings).free_probe_without_key is True
    assert DataUniverseProvider(settings).paid_probe_only is True


def test_status_labels_per_instance_state_and_upload_limit():
    client = make_client([SimulatedChatProvider()],
                         on_demand_probing=True)
    payload = client.get("/v1/status").json()
    runtime = payload["runtime"]
    assert runtime["state_scope"] == "per_instance"
    assert runtime["kill_switch_scope"] == "per_instance"
    assert runtime["upload_limit_bytes"] == UPLOAD_LIMIT_BYTES
    assert runtime["upload_limit_mb"] == 4.5
    assert any("not global" in note for note in payload["notes"])
    assert any("4.5 MB" in note for note in payload["notes"])


def test_total_request_deadline_bounds_failover():
    slow = CountingProvider("slowchat", delay=2.0)
    client = make_client([slow, SimulatedChatProvider()],
                         request_deadline_s=0.2)
    started = time.monotonic()
    resp = client.post("/v1/chat/completions",
                       json={"messages": [{"role": "user",
                                           "content": "hi"}]})
    elapsed = time.monotonic() - started
    assert elapsed < 1.5
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "deadline_exceeded"


def test_oversize_upload_gets_clean_413():
    client = make_client([SimulatedChatProvider()])
    resp = client.put("/v1/files/big.bin",
                      content=b"x" * (UPLOAD_LIMIT_BYTES + 1))
    assert resp.status_code == 413
    body = resp.json()
    assert body["error"]["code"] == "payload_too_large"
    assert "4.5 MB" in body["error"]["message"]


def test_chain_snapshot_file_loads_with_age_and_stale_label(tmp_path):
    generated = time.time() - 4000
    path = tmp_path / "chain_snapshot.json"
    path.write_text(json.dumps({
        "generated_at": generated,
        "block": 999,
        "subnets": {"64": {"miner_count": 0, "validator_count": 2,
                           "active_validators": 0,
                           "emission_share": 0.1,
                           "tempo_blocks": 360}},
    }))
    cache = ChainHealthCache(netuids=(64,), snapshot_path=path)
    payload = cache.status_payload()
    assert payload["source"] == "scheduled_snapshot"
    assert payload["block"] == 999
    assert payload["age_seconds"] >= 4000
    assert payload["stale"] is True
    # Stale evidence stays visible but never degrades routing.
    assert cache.subnet_collapsed(64) is False


def test_chain_snapshot_fresh_collapsed_signal_still_works(tmp_path):
    path = tmp_path / "chain_snapshot.json"
    path.write_text(json.dumps({
        "generated_at": time.time(),
        "block": 1000,
        "subnets": {"64": {"miner_count": 0, "validator_count": 2,
                           "active_validators": 0,
                           "emission_share": 0.1,
                           "tempo_blocks": 360}},
    }))
    cache = ChainHealthCache(netuids=(64,), snapshot_path=path)
    assert cache.status_payload()["stale"] is False
    assert cache.subnet_collapsed(64) is True


def test_vercel_duration_and_codespace_full_requirements():
    root = __file__.rsplit("/tests/", 1)[0]
    vercel = json.loads(open(f"{root}/vercel.json").read())
    assert vercel["functions"]["app.py"]["maxDuration"] == 300
    start = open(f"{root}/.devcontainer/start-router.sh").read()
    assert "requirements-full.txt" in start
    workflow = open(
        f"{root}/.github/workflows/chain-snapshot.yml").read()
    assert 'cron: "*/15 * * * *"' in workflow
    assert "contents: write" in workflow
