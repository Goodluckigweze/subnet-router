"""Router settings, read from environment variables only.

Provider keys live in the environment (or a local .env file that is
never committed). Nothing in this codebase writes a key to disk.
"""
import os
from dataclasses import dataclass


@dataclass
class Settings:
    chutes_api_key: str = ""
    chutes_base_url: str = "https://llm.chutes.ai/v1"
    fortytwo_api_key: str = ""
    fortytwo_base_url: str = "https://api.fortytwo.network/v1"
    desearch_api_key: str = ""
    desearch_base_url: str = "https://api.desearch.ai"
    datauniverse_api_key: str = ""
    datauniverse_base_url: str = \
        "https://constellation.api.cloud.macrocosmos.ai"
    hippius_access_key: str = ""
    hippius_secret_key: str = ""
    hippius_bucket: str = ""
    hippius_endpoint: str = "https://s3.hippius.com"
    hippius_region: str = "decentralized"
    router_api_key: str = ""
    admin_key: str = ""
    probe_interval_s: float = 30.0
    # Desearch probes: one paid one result search every N probe
    # cycles, cheap openapi.json fetches in between. At the default
    # 30 second interval, 10 cycles is one paid probe per 5 minutes.
    desearch_paid_probe_every: int = 10
    # Data Universe probes: every documented call is a billable on
    # demand fetch, so the real probe runs on a slow cadence only,
    # one probe per N cycles, with the in between cycles skipped.
    datauniverse_paid_probe_every: int = 10
    chain_refresh_s: float = 900.0
    # Serverless mode: no background loops, so status and model
    # requests may run free probes on demand, at most once per
    # interval per instance. Paid probes never run on demand.
    on_demand_probing: bool = False
    on_demand_probe_interval_s: float = 60.0
    # Total budget for one routed request across every failover
    # attempt. Kept below the 300 second Vercel function limit so
    # the router answers with its own error shape instead of
    # being cut off mid failover by the platform.
    request_deadline_s: float = 270.0
    chat_timeout_s: float = 60.0
    search_timeout_s: float = 30.0
    storage_timeout_s: float = 30.0
    search_cache_ttl_s: float = 600.0

    @classmethod
    def from_env(cls):
        env = os.environ.get
        return cls(
            chutes_api_key=env("CHUTES_API_KEY", ""),
            chutes_base_url=env("CHUTES_BASE_URL",
                                "https://llm.chutes.ai/v1"),
            fortytwo_api_key=env("FORTYTWO_API_KEY", ""),
            fortytwo_base_url=env("FORTYTWO_BASE_URL",
                                  "https://api.fortytwo.network/v1"),
            desearch_api_key=env("DESEARCH_API_KEY", ""),
            desearch_base_url=env("DESEARCH_BASE_URL",
                                  "https://api.desearch.ai"),
            # The Data Universe docs name the key credential MC_API.
            datauniverse_api_key=env("MC_API", ""),
            datauniverse_base_url=env(
                "DATAUNIVERSE_BASE_URL",
                "https://constellation.api.cloud.macrocosmos.ai"),
            hippius_access_key=env("HIPPIUS_ACCESS_KEY", ""),
            hippius_secret_key=env("HIPPIUS_SECRET_KEY", ""),
            hippius_bucket=env("HIPPIUS_BUCKET", ""),
            hippius_endpoint=env("HIPPIUS_ENDPOINT",
                                 "https://s3.hippius.com"),
            hippius_region=env("HIPPIUS_REGION", "decentralized"),
            router_api_key=env("ROUTER_API_KEY", ""),
            admin_key=env("ROUTER_ADMIN_KEY", ""),
            probe_interval_s=float(env("PROBE_INTERVAL_SECONDS", "30")),
            desearch_paid_probe_every=int(
                env("DESEARCH_PAID_PROBE_EVERY", "10")),
            datauniverse_paid_probe_every=int(
                env("DATAUNIVERSE_PAID_PROBE_EVERY", "10")),
            chain_refresh_s=float(env("CHAIN_REFRESH_SECONDS", "900")),
            on_demand_probing=env(
                "ROUTER_ON_DEMAND_PROBING", "0") == "1",
            on_demand_probe_interval_s=float(env(
                "ON_DEMAND_PROBE_INTERVAL_SECONDS", "60")),
            request_deadline_s=float(env(
                "ROUTER_REQUEST_DEADLINE_SECONDS", "270")),
            chat_timeout_s=float(env("CHAT_TIMEOUT_SECONDS", "60")),
            search_timeout_s=float(env("SEARCH_TIMEOUT_SECONDS", "30")),
            storage_timeout_s=float(env("STORAGE_TIMEOUT_SECONDS", "30")),
            search_cache_ttl_s=float(env("SEARCH_CACHE_TTL_SECONDS",
                                         "600")),
        )
