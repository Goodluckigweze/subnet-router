"""Provider adapters.

One adapter per subnet service, one adapter for Fortytwo (an
OpenAI compatible inference API that is not a subnet, added as a
second real chat provider), plus a clearly labelled simulated
chat provider used as the last resort behind the real providers.
Adapters raise ProviderError on failure and never invent a
response.

Keys come from Settings (environment variables). An adapter with no
key reports configured as False and is never probed and never routed
to; the status endpoint shows it as not_configured.
"""
import asyncio
import json
import time

import httpx

from .errors import ProviderError

SIMULATED_LABEL = ("Simulated second chat provider (local stand-in, "
                   "not a real subnet)")


class ProbeOutcome:
    def __init__(self, ok, latency_s, kind, detail):
        self.ok = ok
        self.latency_s = latency_s
        self.kind = kind
        self.detail = detail


def _http_error(resp):
    """Map an HTTP error response to a ProviderError."""
    body = (resp.text or "")[:300]
    if resp.status_code in (401, 403):
        return ProviderError("auth",
                             f"provider rejected the router key "
                             f"(HTTP {resp.status_code})",
                             status=resp.status_code)
    if resp.status_code >= 500:
        return ProviderError("server",
                             f"provider error HTTP {resp.status_code}: "
                             f"{body}",
                             status=resp.status_code)
    if "model" in body.lower():
        return ProviderError("model",
                             f"provider model error HTTP "
                             f"{resp.status_code}: {body}",
                             status=resp.status_code)
    return ProviderError("client",
                         f"provider answered HTTP {resp.status_code}: "
                         f"{body}",
                         status=resp.status_code)


class Provider:
    id = "provider"
    name = "Provider"
    capability = "chat"
    netuid = None
    simulated = False

    @property
    def configured(self):
        return True

    async def probe(self, client, paid=False):
        raise NotImplementedError


class ChutesProvider(Provider):
    """Subnet 64, Chutes. OpenAI compatible inference.

    Probe: GET /v1/models, free and keyless, proves the gateway and
    the catalog are alive. The catalog from the last good probe is
    kept for the model fallback choice.
    """

    id = "chutes"
    name = "Chutes"
    capability = "chat"
    netuid = 64

    def __init__(self, settings):
        self.base_url = settings.chutes_base_url.rstrip("/")
        self.api_key = settings.chutes_api_key
        self.timeout_s = settings.chat_timeout_s
        self.catalog = []

    @property
    def configured(self):
        return bool(self.api_key)

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}"}

    async def probe(self, client, paid=False):
        started = time.monotonic()
        try:
            resp = await client.get(f"{self.base_url}/models",
                                    timeout=15.0)
        except httpx.TimeoutException:
            return ProbeOutcome(False, None, "models",
                                "models call timed out")
        except httpx.HTTPError as exc:
            return ProbeOutcome(False, None, "models",
                                f"models call failed: {exc}")
        latency = time.monotonic() - started
        if resp.status_code != 200:
            return ProbeOutcome(False, latency, "models",
                                f"models call answered HTTP "
                                f"{resp.status_code}")
        try:
            data = resp.json().get("data", [])
            self.catalog = [m.get("id") for m in data if m.get("id")]
        except ValueError:
            return ProbeOutcome(False, latency, "models",
                                "models call returned invalid JSON")
        return ProbeOutcome(True, latency, "models",
                            f"catalog alive, {len(self.catalog)} models")

    def fallback_model(self, requested):
        """First catalog model that is not the requested one, or
        None when the catalog is unknown."""
        for model_id in self.catalog:
            if model_id != requested:
                return model_id
        return None

    async def chat(self, client, payload):
        """Run one chat completion. Returns (response_json,
        latency_to_first_byte_s)."""
        started = time.monotonic()
        try:
            async with client.stream(
                    "POST", f"{self.base_url}/chat/completions",
                    headers=self._headers(), json=payload,
                    timeout=self.timeout_s) as resp:
                if resp.status_code >= 400:
                    await resp.aread()
                    raise _http_error(resp)
                first_byte_at = None
                chunks = []
                async for chunk in resp.aiter_bytes():
                    if first_byte_at is None:
                        first_byte_at = time.monotonic()
                    chunks.append(chunk)
        except httpx.TimeoutException:
            raise ProviderError("timeout",
                                "Chutes did not answer inside the "
                                "timeout")
        except httpx.HTTPError as exc:
            raise ProviderError("network", f"Chutes request failed: "
                                           f"{exc}")
        latency = (first_byte_at or time.monotonic()) - started
        try:
            body = json.loads(b"".join(chunks).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ProviderError("server",
                                "Chutes returned an unreadable body")
        return body, latency


def _fortytwo_error(resp):
    """Map a Fortytwo error response to a ProviderError.

    Fortytwo reports spend limits in its own shape: HTTP 402 when
    the account monthly spend limit is reached, and HTTP 429 with
    a billing_limit_exceeded code when a key hits its own spend
    limit. Both mean this provider cannot serve right now while
    another chat provider still can, so they map to the failover
    worthy auth kind instead of a caller fault. Everything else
    uses the shared mapping.
    """
    body = (resp.text or "")[:300]
    if resp.status_code == 402 or (
            resp.status_code == 429 and "billing_limit" in body):
        return ProviderError(
            "auth",
            f"Fortytwo stopped the call on a spend limit "
            f"(HTTP {resp.status_code}): {body}",
            status=resp.status_code)
    return _http_error(resp)


class FortytwoProvider(Provider):
    """Fortytwo. OpenAI compatible inference, not a subnet.

    A second real chat provider next to Chutes, funded from the
    operator's existing Fortytwo platform credits. It differs from
    Chutes in one important way: Fortytwo requires the API key on
    every request, including the models list, so the probe sends
    the key, and this provider is only ever probed or routed to
    when a key is configured. The catalog from the last good probe
    is kept, as with Chutes.
    """

    id = "fortytwo"
    name = "Fortytwo"
    capability = "chat"
    netuid = None

    def __init__(self, settings):
        self.base_url = settings.fortytwo_base_url.rstrip("/")
        self.api_key = settings.fortytwo_api_key
        self.timeout_s = settings.chat_timeout_s
        self.catalog = []

    @property
    def configured(self):
        return bool(self.api_key)

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}"}

    async def probe(self, client, paid=False):
        # Unlike the Chutes models call, this one needs the key:
        # Fortytwo requires it on every request. The probe loop
        # never calls this without a key configured.
        started = time.monotonic()
        try:
            resp = await client.get(f"{self.base_url}/models",
                                    headers=self._headers(),
                                    timeout=15.0)
        except httpx.TimeoutException:
            return ProbeOutcome(False, None, "models",
                                "models call timed out")
        except httpx.HTTPError as exc:
            return ProbeOutcome(False, None, "models",
                                f"models call failed: {exc}")
        latency = time.monotonic() - started
        if resp.status_code != 200:
            return ProbeOutcome(False, latency, "models",
                                f"models call answered HTTP "
                                f"{resp.status_code}")
        try:
            data = resp.json().get("data", [])
            self.catalog = [m.get("id") for m in data if m.get("id")]
        except ValueError:
            return ProbeOutcome(False, latency, "models",
                                "models call returned invalid JSON")
        return ProbeOutcome(True, latency, "models",
                            f"catalog alive, {len(self.catalog)} models")

    async def chat(self, client, payload):
        """Run one chat completion. Returns (response_json,
        latency_to_first_byte_s). Model names pass through exactly
        as the caller gave them."""
        started = time.monotonic()
        try:
            async with client.stream(
                    "POST", f"{self.base_url}/chat/completions",
                    headers=self._headers(), json=payload,
                    timeout=self.timeout_s) as resp:
                if resp.status_code >= 400:
                    await resp.aread()
                    raise _fortytwo_error(resp)
                first_byte_at = None
                chunks = []
                async for chunk in resp.aiter_bytes():
                    if first_byte_at is None:
                        first_byte_at = time.monotonic()
                    chunks.append(chunk)
        except httpx.TimeoutException:
            raise ProviderError("timeout",
                                "Fortytwo did not answer inside "
                                "the timeout")
        except httpx.HTTPError as exc:
            raise ProviderError("network",
                                f"Fortytwo request failed: {exc}")
        latency = (first_byte_at or time.monotonic()) - started
        try:
            body = json.loads(b"".join(chunks).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ProviderError("server",
                                "Fortytwo returned an unreadable "
                                "body")
        return body, latency


class DesearchProvider(Provider):
    """Subnet 22, Desearch. Web and social search.

    Probe: GET /openapi.json (free) on most cycles, and one paid one
    page search on a fixed harmless query every N cycles to prove
    the full path. The paid probe only runs when a key is set, which
    the probe loop guarantees by never probing unconfigured
    providers.
    """

    id = "desearch"
    name = "Desearch"
    capability = "search"
    netuid = 22
    PROBE_QUERY = "bittensor"

    # The live API accepts count values of 10, 15 or 20 only
    # (checked against the OpenAPI spec on 2026-12-09).
    ALLOWED_COUNTS = (10, 15, 20)

    def __init__(self, settings):
        self.base_url = settings.desearch_base_url.rstrip("/")
        self.api_key = settings.desearch_api_key
        self.timeout_s = settings.search_timeout_s

    @property
    def configured(self):
        return bool(self.api_key)

    def _headers(self):
        return {"Authorization": self.api_key}

    @classmethod
    def map_count(cls, requested):
        try:
            requested = int(requested)
        except (TypeError, ValueError):
            return 10
        for allowed in cls.ALLOWED_COUNTS:
            if requested <= allowed:
                return allowed
        return cls.ALLOWED_COUNTS[-1]

    async def probe(self, client, paid=False):
        if paid:
            started = time.monotonic()
            try:
                results, _latency = await self.search(
                    client, self.PROBE_QUERY, 10, False)
            except ProviderError as exc:
                return ProbeOutcome(False, None, "paid_search",
                                    f"paid probe failed: {exc.message}")
            latency = time.monotonic() - started
            return ProbeOutcome(
                True, latency, "paid_search",
                f"paid probe ok, {len(results['results'])} results, "
                f"cost {results.get('cost_usd')} USD")
        started = time.monotonic()
        try:
            resp = await client.get(f"{self.base_url}/openapi.json",
                                    timeout=15.0)
        except httpx.TimeoutException:
            return ProbeOutcome(False, None, "openapi",
                                "openapi fetch timed out")
        except httpx.HTTPError as exc:
            return ProbeOutcome(False, None, "openapi",
                                f"openapi fetch failed: {exc}")
        latency = time.monotonic() - started
        ok = resp.status_code == 200
        return ProbeOutcome(ok, latency, "openapi",
                            f"openapi fetch answered HTTP "
                            f"{resp.status_code}")

    async def search(self, client, query, count, summary):
        payload = {
            "query": query,
            "count": self.map_count(count),
            "summary": bool(summary),
            "highlights": True,
            "page_text": False,
        }
        started = time.monotonic()
        try:
            resp = await client.post(f"{self.base_url}/search",
                                     headers=self._headers(),
                                     json=payload,
                                     timeout=self.timeout_s)
        except httpx.TimeoutException:
            raise ProviderError("timeout",
                                "Desearch did not answer inside the "
                                "timeout")
        except httpx.HTTPError as exc:
            raise ProviderError("network",
                                f"Desearch request failed: {exc}")
        if resp.status_code >= 400:
            raise _http_error(resp)
        latency = time.monotonic() - started
        try:
            body = resp.json()
        except ValueError:
            raise ProviderError("server",
                                "Desearch returned invalid JSON")
        return self.normalise(query, body), latency

    @staticmethod
    def normalise(query, body):
        results = []
        for item in body.get("results", []):
            results.append({
                "title": item.get("title"),
                "url": item.get("url"),
                "published_date": item.get("published_date"),
                "highlights": item.get("highlights"),
            })
        summary = body.get("summary") or {}
        return {
            "query": query,
            "results": results,
            "summary": summary.get("text"),
            "cost_usd": body.get("cost_usd"),
            "currency": body.get("currency"),
            "provider": "desearch",
            "subnet": 22,
        }


class HippiusProvider(Provider):
    """Subnet 75, Hippius. S3 compatible object storage.

    boto3 is synchronous, so calls run in a worker thread. Probe is
    a HeadBucket on the router's own bucket.
    """

    id = "hippius"
    name = "Hippius"
    capability = "storage"
    netuid = 75

    def __init__(self, settings, s3_client=None):
        self.access_key = settings.hippius_access_key
        self.secret_key = settings.hippius_secret_key
        self.bucket = settings.hippius_bucket
        self.endpoint = settings.hippius_endpoint
        self.region = settings.hippius_region
        self._s3_client = s3_client

    @property
    def configured(self):
        return bool(self.access_key and self.secret_key and self.bucket)

    def _client(self):
        if self._s3_client is None:
            import boto3
            from botocore.config import Config
            self._s3_client = boto3.client(
                "s3",
                endpoint_url=self.endpoint,
                region_name=self.region,
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
                config=Config(s3={"addressing_style": "path"},
                              signature_version="s3v4"),
            )
        return self._s3_client

    @staticmethod
    def _map_error(exc):
        from botocore.exceptions import ClientError, BotoCoreError
        if isinstance(exc, ClientError):
            code = exc.response.get("Error", {}).get("Code", "")
            status = exc.response.get("ResponseMetadata", {}).get(
                "HTTPStatusCode")
            if code in ("NoSuchKey", "NoSuchBucket") or status == 404:
                return ProviderError("client",
                                     f"Hippius answered {code}",
                                     status=404)
            if status in (401, 403) or code in ("AccessDenied",
                                                "InvalidAccessKeyId",
                                                "SignatureDoesNotMatch"):
                return ProviderError("auth",
                                     f"Hippius rejected the router "
                                     f"credentials ({code})",
                                     status=status or 403)
            if status and status >= 500:
                return ProviderError("server",
                                     f"Hippius error {code}",
                                     status=status)
            return ProviderError("client", f"Hippius error {code}",
                                 status=status)
        if isinstance(exc, BotoCoreError):
            return ProviderError("network", f"Hippius request failed: "
                                            f"{exc}")
        return ProviderError("network", f"Hippius request failed: {exc}")

    def _head_bucket(self):
        self._client().head_bucket(Bucket=self.bucket)

    def _put(self, name, data, content_type):
        self._client().put_object(Bucket=self.bucket, Key=name,
                                  Body=data,
                                  ContentType=content_type
                                  or "application/octet-stream")

    def _get(self, name):
        resp = self._client().get_object(Bucket=self.bucket, Key=name)
        return resp["Body"].read(), resp.get("ContentType")

    async def probe(self, client, paid=False):
        started = time.monotonic()
        try:
            await asyncio.to_thread(self._head_bucket)
        except Exception as exc:
            return ProbeOutcome(False, None, "head_bucket",
                                f"HeadBucket failed: "
                                f"{self._map_error(exc).message}")
        latency = time.monotonic() - started
        return ProbeOutcome(True, latency, "head_bucket",
                            f"bucket {self.bucket} reachable")

    async def put_file(self, name, data, content_type):
        started = time.monotonic()
        try:
            await asyncio.to_thread(self._put, name, data, content_type)
        except Exception as exc:
            raise self._map_error(exc)
        return time.monotonic() - started

    async def get_file(self, name):
        started = time.monotonic()
        try:
            data, content_type = await asyncio.to_thread(self._get,
                                                          name)
        except Exception as exc:
            raise self._map_error(exc)
        return data, content_type, time.monotonic() - started


class SimulatedChatProvider(Provider):
    """A local stand-in for a second chat provider.

    It speaks the OpenAI chat shape so failover can be proven end to
    end before a second real chat provider passes verification. It
    is labelled as simulated in its name, in every answer it gives,
    in the response header and on the status endpoint. It never
    pretends to be a subnet.
    """

    id = "simulated-chat"
    name = SIMULATED_LABEL
    capability = "chat"
    netuid = None
    simulated = True

    def __init__(self):
        self.fail_mode = False

    @property
    def configured(self):
        return True

    async def probe(self, client, paid=False):
        if self.fail_mode:
            return ProbeOutcome(False, None, "local",
                                "stand-in is set to fail")
        return ProbeOutcome(True, 0.001, "local",
                            "stand-in is local and answering")

    async def chat(self, client, payload):
        if self.fail_mode:
            raise ProviderError("server",
                                "the simulated stand-in is set to "
                                "fail", status=503)
        started = time.monotonic()
        last_user = ""
        for message in reversed(payload.get("messages", [])):
            if message.get("role") == "user":
                last_user = str(message.get("content", ""))[:200]
                break
        text = (
            "SIMULATED RESPONSE. This answer came from the router's "
            "local stand-in provider, not from a real subnet. It "
            "exists so failover can be proven before a second real "
            "chat provider is verified. The message received was: "
            + (last_user or "(no user message)")
        )
        body = {
            "id": "chatcmpl-simulated",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": "simulated-stand-in",
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0,
                      "total_tokens": 0},
            "simulated": True,
        }
        return body, time.monotonic() - started
