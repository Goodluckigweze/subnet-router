"""Subnet Router HTTP service.

Routes:
  POST /v1/chat/completions   OpenAI compatible chat, routed
  POST /v1/search             one search shape, routed, cached
  PUT  /v1/files/{name}       store a file on the storage provider
  GET  /v1/files/{name}       fetch it back
  GET  /v1/status             public scoreboard, reads from memory
  POST /v1/admin/break-subnet-64        demo kill switch for Chutes
  POST /v1/admin/providers/{id}/kill    kill switch for any provider
  POST /v1/admin/providers/{id}/restore undo a kill

The router never fabricates an answer. When every provider in a
class is unavailable it answers 503 in the route's normal error
shape, naming the providers tried and their last known states, with
a retry hint taken from the circuit breaker timers.
"""
import asyncio
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from .cache import SearchCache
from .chain import ChainHealthCache
from .config import Settings
from .core import Registry
from .network import network_status
from .errors import ProviderError
from .providers import (ChutesProvider, DataUniverseProvider,
                        DesearchProvider, FortytwoProvider,
                        HippiusProvider, ProbeOutcome,
                        SimulatedChatProvider)

def _env_proxy():
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY",
                 "all_proxy", "HTTP_PROXY", "http_proxy"):
        value = os.environ.get(name)
        if value:
            return value
    return None


# Vercel Hobby caps request bodies at 4.5 MB. The router enforces
# the same ceiling itself so oversize uploads get a clean 413 in
# the router error shape instead of a platform error, on every
# host, and the demo page states the limit before upload.
UPLOAD_LIMIT_BYTES = 4_500_000

CHAT_PASSTHROUGH_FIELDS = (
    "model", "messages", "temperature", "max_tokens", "max_completion_tokens",
    "top_p", "frequency_penalty", "presence_penalty", "stop", "seed",
)


def error_body(message, providers_tried=None, retry_after=None,
               code=None):
    err = {"message": message, "type": "router_error"}
    if code:
        err["code"] = code
    if providers_tried is not None:
        err["providers_tried"] = providers_tried
    if retry_after is not None:
        err["retry_after_seconds"] = retry_after
    return {"error": err}


def served_headers(provider):
    # X-Router-* mirrors exist because some hosting tunnels
    # overwrite X-Served-By with their own name, which would hide
    # who actually served the answer on the demo page.
    headers = {"X-Served-By": provider.id,
               "X-Router-Served-By": provider.id}
    if provider.netuid is not None:
        headers["X-Served-Subnet"] = str(provider.netuid)
        headers["X-Router-Served-Subnet"] = str(provider.netuid)
    if provider.simulated:
        headers["X-Simulated"] = "true"
        headers["X-Router-Simulated"] = "true"
    return headers


def default_providers(settings):
    return [
        ChutesProvider(settings),
        FortytwoProvider(settings),
        DesearchProvider(settings),
        DataUniverseProvider(settings),
        HippiusProvider(settings),
        SimulatedChatProvider(),
    ]


async def probe_loop(app):
    registry = app.state.registry
    settings = app.state.settings
    client = app.state.http_client
    counts = {}
    while True:
        for runtime in registry.runtimes.values():
            provider = runtime.provider
            if not provider.configured or runtime.killed:
                continue
            if not runtime.breaker.allow():
                continue
            counts[provider.id] = counts.get(provider.id, 0) + 1
            paid = False
            if provider.id == "desearch":
                every = max(1, settings.desearch_paid_probe_every)
                paid = (counts[provider.id] - 1) % every == 0
            if provider.id == "datauniverse":
                # Data Universe has no free or metadata probe
                # call: every documented call is a billable on
                # demand fetch. Its real probe runs on a slow
                # cadence only, and the in between cycles are
                # skipped without recording anything, so the score
                # never counts a check that did not happen.
                every = max(1,
                            settings.datauniverse_paid_probe_every)
                if (counts[provider.id] - 1) % every != 0:
                    continue
                paid = True
            try:
                outcome = await provider.probe(client, paid=paid)
            except Exception as exc:  # a probe must never kill the loop
                outcome = ProbeOutcome(False, None, "error",
                                       f"probe raised: {exc}")
            registry.record_probe(runtime, outcome)
        await asyncio.sleep(settings.probe_interval_s)


async def chain_loop(app):
    settings = app.state.settings
    cache = app.state.chain_cache
    while True:
        await asyncio.to_thread(cache.refresh)
        await asyncio.sleep(settings.chain_refresh_s)


def create_app(settings=None, providers=None, chain_cache=None,
               start_background=True):
    if settings is None:
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except Exception:
            pass
        settings = Settings.from_env()
    if providers is None:
        providers = default_providers(settings)
    registry = Registry(providers,
                        probe_interval_s=settings.probe_interval_s)
    if chain_cache is None:
        # Serverless mode serves the committed scheduled snapshot;
        # background mode refreshes it live and replaces it.
        chain_cache = ChainHealthCache(
            snapshot_path=Path(__file__).resolve().parent
            / "chain_snapshot.json")
    search_cache = SearchCache(ttl_s=settings.search_cache_ttl_s)

    @asynccontextmanager
    async def lifespan(app):
        tasks = []
        if start_background:
            tasks.append(asyncio.create_task(probe_loop(app)))
            tasks.append(asyncio.create_task(chain_loop(app)))
        yield
        for task in tasks:
            task.cancel()

    app = FastAPI(title="Subnet Router", lifespan=lifespan)
    app.state.settings = settings
    app.state.registry = registry
    app.state.chain_cache = chain_cache
    app.state.search_cache = search_cache
    # Provider calls honor the standard proxy variables when the
    # operator's environment sets them (some hosts can only reach
    # the internet through a proxy), and go direct otherwise.
    # trust_env stays off and the proxy is passed explicitly,
    # because httpx's own environment parsing chokes on some
    # no_proxy formats and a router should not depend on them.
    app.state.http_client = httpx.AsyncClient(
        trust_env=False, proxy=_env_proxy())
    # On demand probing state, per instance like everything else.
    probe_state = {"lock": asyncio.Lock(), "last_at": None,
                   "last_wall_at": None, "free_checks": {}}
    app.state.probe_state = probe_state

    async def _probe_one_on_demand(runtime):
        provider = runtime.provider
        if runtime.killed:
            return
        if getattr(provider, "paid_probe_only", False):
            # Every probe call for this provider is billable, so it
            # is never probed on demand, whatever the traffic.
            probe_state["free_checks"][provider.id] = {
                "skipped": "paid probe only, never run on demand",
                "checked_at": None}
            return
        if (not provider.configured
                and not getattr(provider, "free_probe_without_key",
                                False)):
            return
        if provider.configured and not runtime.breaker.allow():
            return
        try:
            outcome = await asyncio.wait_for(
                provider.probe(app.state.http_client, paid=False),
                timeout=20.0)
        except Exception as exc:  # a probe must never break status
            outcome = ProbeOutcome(False, None, "error",
                                   f"probe raised: {exc}")
        if provider.configured:
            registry.record_probe(runtime, outcome)
        else:
            # Keyless catalog or metadata evidence only. It is not
            # recorded as provider health, because the provider
            # still cannot serve without a key.
            probe_state["free_checks"][provider.id] = {
                "ok": outcome.ok,
                "kind": outcome.kind,
                "detail": outcome.detail,
                "checked_at": time.time(),
                "configured": False,
                "note": ("free keyless check only; provider stays "
                         "not_configured and is never routed to"),
            }

    async def maybe_probe_on_demand():
        """Serverless substitute for the background probe loop.

        Runs free probes at most once per interval per instance,
        single flight, when a status or models request arrives and
        the last run is older than the interval. Paid probes never
        run here. Concurrent callers wait for the same run instead
        of starting their own.
        """
        if not settings.on_demand_probing:
            return
        interval = max(1.0, settings.on_demand_probe_interval_s)
        last = probe_state["last_at"]
        if last is not None and time.monotonic() - last < interval:
            return
        async with probe_state["lock"]:
            last = probe_state["last_at"]
            if (last is not None
                    and time.monotonic() - last < interval):
                return
            probe_state["last_at"] = time.monotonic()
            probe_state["last_wall_at"] = time.time()
            await asyncio.gather(*(
                _probe_one_on_demand(runtime)
                for runtime in registry.runtimes.values()))

    def probing_payload():
        return {
            "mode": ("on_demand" if settings.on_demand_probing
                     else "background_loop" if start_background
                     else "off"),
            "interval_seconds": settings.on_demand_probe_interval_s,
            "last_on_demand_at": probe_state["last_wall_at"],
            "paid_probes_on_demand": False,
            "free_checks": probe_state["free_checks"],
            "detail": ("Free probes run on demand at most once per "
                       "interval per instance when status or models "
                       "is requested. Paid probes never run on "
                       "demand."),
        }

    def runtime_payload():
        return {
            "mode": ("serverless_on_demand"
                     if settings.on_demand_probing
                     else "background_loops" if start_background
                     else "no_background_loops"),
            "state_scope": "per_instance",
            "state_detail": ("Scores, breaker state, kill switch "
                             "flags and the search cache live in "
                             "this instance memory only. They can "
                             "differ between concurrent instances "
                             "and reset when an instance is "
                             "replaced. The kill switch is not "
                             "global until state is shared."),
            "kill_switch_scope": "per_instance",
            "request_deadline_seconds": settings.request_deadline_s,
            "upload_limit_bytes": UPLOAD_LIMIT_BYTES,
            "upload_limit_mb": 4.5,
            "platform_note": ("Vercel Hobby caps request bodies "
                              "at 4.5 MB, so file uploads through "
                              "this router are limited to 4.5 MB."),
        }

    def new_deadline():
        return time.monotonic() + max(0.1,
                                      settings.request_deadline_s)

    async def run_with_deadline(factory, deadline_at):
        remaining = deadline_at - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("router request deadline exceeded")
        return await asyncio.wait_for(factory(), timeout=remaining)

    # Helpers ------------------------------------------------------

    def auth_error(request):
        if not settings.router_api_key:
            return None
        expected = f"Bearer {settings.router_api_key}"
        if request.headers.get("authorization") != expected:
            return JSONResponse(
                error_body("missing or wrong router key",
                           code="unauthorized"),
                status_code=401)
        return None

    def admin_error(request):
        if not settings.admin_key:
            return JSONResponse(
                error_body("the admin key is not configured on this "
                           "router, so the kill switch is disabled",
                           code="admin_disabled"),
                status_code=503)
        if request.headers.get("x-admin-key") != settings.admin_key:
            return JSONResponse(
                error_body("missing or wrong admin key",
                           code="unauthorized"),
                status_code=403)
        return None

    def tried_entry(runtime, exc=None):
        entry = {"provider": runtime.provider.id,
                 "state": registry.state(runtime, chain_cache)}
        if exc is not None:
            entry["error"] = exc.message
        return entry

    def skipped_entries(capability):
        """Providers in a class that were never attempted because
        they have no key configured, so a 503 can name them too."""
        entries = []
        for runtime in registry.runtimes.values():
            provider = runtime.provider
            if provider.capability != capability:
                continue
            if not provider.configured:
                entries.append({"provider": provider.id,
                                "state": "not_configured"})
        return entries

    def unavailable(capability, tried, message=None, code=None):
        retry = registry.retry_hint_s(capability)
        return JSONResponse(
            error_body(message or f"every {capability} provider is "
                                  f"unavailable",
                       providers_tried=tried, retry_after=retry,
                       code=code),
            status_code=503, headers={"Retry-After": str(retry)})

    # Routes ---------------------------------------------------------

    # The demo page lives at GET /. The JSON service description
    # that used to live there moved to GET /v1, so API callers keep
    # a stable address for it.
    @app.get("/")
    async def root():
        page = Path(__file__).resolve().parent / "static" / "index.html"
        return FileResponse(page, media_type="text/html")

    @app.get("/v1")
    async def api_root():
        return {"service": "subnet-router",
                "status_endpoint": "/v1/status",
                "demo_page": "/",
                "routes": ["/v1/chat/completions", "/v1/search",
                           "/v1/files/{name}", "/v1/status"]}

    @app.get("/v1/status")
    async def status():
        await maybe_probe_on_demand()
        payload = {"router": "subnet-router",
                   "generated_at": time.time()}
        payload.update(registry.status(chain_cache))
        payload["chain"] = chain_cache.status_payload()
        payload["network"] = network_status()
        payload["runtime"] = runtime_payload()
        payload["probing"] = probing_payload()
        notes = []
        for item in payload["providers"]:
            if item["state"] == "not_configured":
                provider = registry.runtimes[item["id"]].provider
                if getattr(provider, "free_probe_without_key",
                           False):
                    notes.append(
                        f"{item['name']} has no key configured on "
                        f"this router yet, so it is shown as "
                        f"not_configured and is never routed to. "
                        f"Only its free keyless catalog or metadata "
                        f"check runs, and that does not prove it "
                        f"can serve traffic.")
                else:
                    notes.append(
                        f"{item['name']} has no key configured on "
                        f"this router yet, so it is shown as "
                        f"not_configured and is never probed or "
                        f"routed to.")
            if item["simulated"]:
                notes.append(
                    "simulated-chat is a local stand-in, not a real "
                    "subnet. It only serves chat when no real chat "
                    "provider is available, as the last resort "
                    "behind them.")
        if any(item["id"] == "datauniverse"
               for item in payload["providers"]):
            notes.append(
                "Search coverage differs by provider: Desearch "
                "(subnet 22) covers web and social search, while "
                "Data Universe (subnet 13) is social search only "
                "and fetches X and Reddit posts. They are not "
                "like for like replacements, and a failover "
                "between them changes the kind of results a "
                "search returns.")
        notes.append(payload["runtime"]["state_detail"])
        notes.append(payload["runtime"]["platform_note"])
        if settings.on_demand_probing:
            notes.append(payload["probing"]["detail"])
        if payload["chain"].get("source") == "scheduled_snapshot":
            age = payload["chain"].get("age_seconds")
            notes.append(
                "Chain health comes from a scheduled snapshot at "
                f"block {payload['chain'].get('block')}, "
                f"{int(age) if age is not None else 'unknown'} "
                "seconds old"
                + (", and it is stale." if payload["chain"].get(
                    "stale") else "."))
        if payload["chain"]["status"] == "error":
            notes.append(
                "The last on-chain read failed: "
                f"{payload['chain']['last_error']}. Any chain "
                "values shown are from the last good read, with "
                "their block number.")
        payload["notes"] = notes
        return payload

    @app.get("/v1/chat/models")
    async def chat_models():
        """Model names from the live Chutes catalog, as read by the
        last probe. The catalog call is free and keyless, so the
        list can be live even while Chutes chat stays
        not_configured for lack of a key. That distinction is
        stated in the payload, never blurred."""
        await maybe_probe_on_demand()
        runtime = registry.runtimes.get("chutes")
        catalog = []
        configured = False
        checked_at = None
        catalog_error = None
        if runtime is not None:
            catalog = list(getattr(runtime.provider, "catalog", []))
            configured = runtime.provider.configured
            checked_at = getattr(runtime.provider,
                                 "catalog_checked_at", None)
            catalog_error = getattr(runtime.provider,
                                    "catalog_error", None)
        payload = {"provider": "chutes", "subnet": 64,
                   "models": catalog,
                   "configured": configured,
                   "catalog_checked_at": checked_at,
                   "catalog_error": catalog_error,
                   "source": ("live Chutes catalog from the last "
                              "free keyless probe")}
        if not configured:
            payload["note"] = ("The catalog is readable without a "
                               "key, but Chutes chat is "
                               "not_configured on this router and "
                               "is never routed to until a key is "
                               "set.")
        return payload

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request):
        denied = auth_error(request)
        if denied:
            return denied
        try:
            body = await request.json()
        except Exception:
            return JSONResponse(error_body("request body must be "
                                           "JSON"),
                                status_code=400)
        if not body.get("messages"):
            return JSONResponse(error_body("messages is required"),
                                status_code=400)
        if body.get("stream"):
            return JSONResponse(
                error_body("streaming is not supported by the "
                           "router yet; send stream as false or "
                           "omit it"),
                status_code=400)
        payload = {k: body[k] for k in CHAT_PASSTHROUGH_FIELDS
                   if k in body}
        requested_model = body.get("model")
        client = app.state.http_client
        deadline_at = new_deadline()
        tried = []
        for runtime in registry.eligible("chat", chain_cache):
            provider = runtime.provider
            # A caller who names no model still gets a real
            # provider: each provider supplies its own default
            # for its attempt, so a failover never inherits the
            # previous provider's model name.
            attempt_payload = dict(payload)
            default_model = None
            if not requested_model:
                default_model = provider.default_model()
                if default_model:
                    attempt_payload["model"] = default_model
            try:
                result, latency = await run_with_deadline(
                    lambda: provider.chat(client, attempt_payload),
                    deadline_at)
            except TimeoutError:
                registry.record_call(runtime, False, None)
                tried.append({
                    "provider": provider.id,
                    "state": registry.state(runtime, chain_cache),
                    "error": ("router total request deadline of "
                              f"{settings.request_deadline_s:g} "
                              "seconds exceeded")})
                return unavailable(
                    "chat", tried + skipped_entries("chat"),
                    message=("the router total request deadline "
                             "was exceeded before a provider "
                             "answered"),
                    code="deadline_exceeded")
            except ProviderError as exc:
                registry.record_call(runtime, False, None)
                tried.append(tried_entry(runtime, exc))
                if (exc.kind == "model"
                        and isinstance(provider, ChutesProvider)):
                    fallback = provider.fallback_model(requested_model)
                    if fallback:
                        retry_payload = dict(attempt_payload,
                                             model=fallback)
                        try:
                            result, latency = await run_with_deadline(
                                lambda: provider.chat(
                                    client, retry_payload),
                                deadline_at)
                        except TimeoutError:
                            registry.record_call(runtime, False, None)
                            tried.append({
                                "provider": provider.id,
                                "state": registry.state(
                                    runtime, chain_cache),
                                "error": ("router total request "
                                          "deadline exceeded")})
                            return unavailable(
                                "chat",
                                tried + skipped_entries("chat"),
                                message=("the router total request "
                                         "deadline was exceeded "
                                         "before a provider "
                                         "answered"),
                                code="deadline_exceeded")
                        except ProviderError as exc2:
                            registry.record_call(runtime, False, None)
                            tried.append(tried_entry(runtime, exc2))
                            if not exc2.failover_worthy:
                                return JSONResponse(
                                    error_body(exc2.message,
                                               providers_tried=tried),
                                    status_code=exc2.status or 400)
                            continue
                        registry.record_call(runtime, True, latency)
                        headers = served_headers(provider)
                        headers["X-Model-Fallback"] = (
                            f"requested {requested_model}, "
                            f"served {fallback}")
                        return JSONResponse(result, headers=headers)
                if not exc.failover_worthy:
                    return JSONResponse(
                        error_body(exc.message, providers_tried=tried),
                        status_code=exc.status or 400)
                continue
            registry.record_call(runtime, True, latency)
            headers = served_headers(provider)
            if default_model:
                headers["X-Model-Default"] = default_model
            return JSONResponse(result, headers=headers)
        return unavailable("chat", tried + skipped_entries("chat"))

    @app.post("/v1/search")
    async def search(request: Request):
        denied = auth_error(request)
        if denied:
            return denied
        try:
            body = await request.json()
        except Exception:
            return JSONResponse(error_body("request body must be "
                                           "JSON"),
                                status_code=400)
        query = body.get("query")
        if not query:
            return JSONResponse(error_body("query is required"),
                                status_code=400)
        count = DesearchProvider.map_count(body.get("count", 10))
        summary = bool(body.get("summary", False))
        fresh = bool(body.get("fresh", False))
        allow_stale = request.headers.get(
            "x-allow-stale", "").lower() == "true"
        client = app.state.http_client
        deadline_at = new_deadline()
        if not fresh:
            entry, age, is_fresh = search_cache.get(query, count,
                                                    summary)
            if entry is not None and is_fresh:
                headers = {"X-Cache": "hit",
                           "X-Served-By": entry["provider_id"],
                           "X-Router-Served-By": entry["provider_id"]}
                return JSONResponse(entry["payload"], headers=headers)
        tried = []
        for runtime in registry.eligible("search", chain_cache):
            provider = runtime.provider
            try:
                result, latency = await run_with_deadline(
                    lambda: provider.search(client, query, count,
                                            summary),
                    deadline_at)
            except TimeoutError:
                registry.record_call(runtime, False, None)
                tried.append({
                    "provider": provider.id,
                    "state": registry.state(runtime, chain_cache),
                    "error": ("router total request deadline of "
                              f"{settings.request_deadline_s:g} "
                              "seconds exceeded")})
                return unavailable(
                    "search", tried + skipped_entries("search"),
                    message=("the router total request deadline "
                             "was exceeded before a provider "
                             "answered"),
                    code="deadline_exceeded")
            except ProviderError as exc:
                registry.record_call(runtime, False, None)
                tried.append(tried_entry(runtime, exc))
                if not exc.failover_worthy:
                    return JSONResponse(
                        error_body(exc.message, providers_tried=tried),
                        status_code=exc.status or 400)
                continue
            registry.record_call(runtime, True, latency)
            search_cache.put(query, count, summary, result,
                             provider.id)
            headers = served_headers(provider)
            headers["X-Cache"] = "miss"
            return JSONResponse(result, headers=headers)
        if allow_stale:
            entry, age, _is_fresh = search_cache.get(query, count,
                                                     summary)
            if entry is not None:
                stale_payload = dict(entry["payload"])
                stale_payload["stale"] = True
                stale_payload["stale_age_seconds"] = int(age)
                headers = {"X-Stale": "true",
                           "X-Stale-Age-Seconds": str(int(age)),
                           "X-Served-By": entry["provider_id"],
                           "X-Router-Served-By": entry["provider_id"]}
                return JSONResponse(stale_payload, headers=headers)
        return unavailable("search",
                           tried + skipped_entries("search"))

    def storage_runtime_or_response():
        runtime = registry.runtimes.get("hippius")
        if runtime is None:
            return None, unavailable("storage", [])
        if not runtime.provider.configured:
            return None, unavailable(
                "storage",
                [{"provider": "hippius", "state": "not_configured"}],
                message="the storage provider has no credentials "
                        "configured on this router yet")
        if runtime.killed or not runtime.breaker.peek_allow():
            return None, unavailable("storage",
                                     [tried_entry(runtime)])
        return runtime, None

    def too_large_response(size):
        return JSONResponse(
            error_body(
                f"file is {size} bytes, over the 4.5 MB upload "
                f"limit ({UPLOAD_LIMIT_BYTES} bytes) for this "
                f"router. Vercel Hobby caps request bodies at "
                f"4.5 MB.",
                code="payload_too_large"),
            status_code=413)

    @app.put("/v1/files/{name}")
    async def put_file(name: str, request: Request):
        denied = auth_error(request)
        if denied:
            return denied
        if ".." in name:
            return JSONResponse(error_body("invalid file name"),
                                status_code=400)
        declared = request.headers.get("content-length")
        if declared is not None:
            try:
                if int(declared) > UPLOAD_LIMIT_BYTES:
                    return too_large_response(int(declared))
            except ValueError:
                pass
        runtime, failure = storage_runtime_or_response()
        if failure:
            return failure
        deadline_at = new_deadline()
        data = await request.body()
        if len(data) > UPLOAD_LIMIT_BYTES:
            return too_large_response(len(data))
        content_type = request.headers.get("content-type")
        try:
            latency = await run_with_deadline(
                lambda: runtime.provider.put_file(name, data,
                                                  content_type),
                deadline_at)
        except TimeoutError:
            registry.record_call(runtime, False, None)
            return JSONResponse(
                error_body("the router total request deadline was "
                           "exceeded storing the file",
                           providers_tried=[tried_entry(runtime)],
                           code="deadline_exceeded"),
                status_code=504)
        except ProviderError as exc:
            registry.record_call(runtime, False, None)
            return unavailable("storage", [tried_entry(runtime, exc)])
        registry.record_call(runtime, True, latency)
        body = {"name": name, "size": len(data),
                "bucket": settings.hippius_bucket,
                "provider": "hippius", "subnet": 75}
        return JSONResponse(body,
                            headers=served_headers(runtime.provider))

    @app.get("/v1/files/{name}")
    async def get_file(name: str, request: Request):
        denied = auth_error(request)
        if denied:
            return denied
        if ".." in name:
            return JSONResponse(error_body("invalid file name"),
                                status_code=400)
        runtime, failure = storage_runtime_or_response()
        if failure:
            return failure
        deadline_at = new_deadline()
        try:
            data, content_type, latency = await run_with_deadline(
                lambda: runtime.provider.get_file(name), deadline_at)
        except TimeoutError:
            registry.record_call(runtime, False, None)
            return JSONResponse(
                error_body("the router total request deadline was "
                           "exceeded fetching the file",
                           providers_tried=[tried_entry(runtime)],
                           code="deadline_exceeded"),
                status_code=504)
        except ProviderError as exc:
            registry.record_call(runtime, False, None)
            if exc.kind == "client" and exc.status == 404:
                return JSONResponse(
                    error_body(f"no file named {name} is stored",
                               providers_tried=[tried_entry(runtime,
                                                            exc)]),
                    status_code=404)
            return unavailable("storage", [tried_entry(runtime, exc)])
        registry.record_call(runtime, True, latency)
        if len(data) > UPLOAD_LIMIT_BYTES:
            return too_large_response(len(data))
        return Response(content=data,
                        media_type=content_type
                        or "application/octet-stream",
                        headers=served_headers(runtime.provider))

    # Admin ----------------------------------------------------------

    @app.post("/v1/admin/break-subnet-64")
    async def break_subnet_64(request: Request):
        denied = admin_error(request)
        if denied:
            return denied
        try:
            body = await request.json()
        except Exception:
            body = {}
        killed = bool(body.get("killed", True))
        runtime = registry.runtimes["chutes"]
        runtime.killed = killed
        return {"provider": "chutes", "subnet": 64, "killed": killed,
                "scope": "per_instance",
                "state": registry.state(runtime, chain_cache),
                "detail": ("Subnet 64 (Chutes) is out of rotation "
                           "until restored" if killed else
                           "Subnet 64 (Chutes) is back in rotation")}

    @app.post("/v1/admin/providers/{provider_id}/kill")
    async def kill_provider(provider_id: str, request: Request):
        denied = admin_error(request)
        if denied:
            return denied
        runtime = registry.runtimes.get(provider_id)
        if runtime is None:
            return JSONResponse(error_body("unknown provider"),
                                status_code=404)
        runtime.killed = True
        return {"provider": provider_id, "killed": True,
                "scope": "per_instance",
                "state": registry.state(runtime, chain_cache)}

    @app.post("/v1/admin/providers/{provider_id}/restore")
    async def restore_provider(provider_id: str, request: Request):
        denied = admin_error(request)
        if denied:
            return denied
        runtime = registry.runtimes.get(provider_id)
        if runtime is None:
            return JSONResponse(error_body("unknown provider"),
                                status_code=404)
        runtime.killed = False
        return {"provider": provider_id, "killed": False,
                "scope": "per_instance",
                "state": registry.state(runtime, chain_cache)}

    return app


app = create_app(
    start_background=os.environ.get("ROUTER_BACKGROUND", "1") != "0")
