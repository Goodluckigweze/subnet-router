"""On-chain health signal, read from finney.

Same pattern as Track 1 (minerpay/pull.py): plain storage reads at
one pinned block hash, no wallet, no keys, no signing. For each
tracked subnet the router reads the UID count, the tempo, the alpha
emission per block, the validator permits and the active flags, plus
a map read of every subnet's alpha emission so each tracked subnet's
share of total emission can be computed.

Miner count means registered UIDs without a validator permit.
Active validators means UIDs that are both active and permitted as
validators. If the read fails, the cache keeps the error and says so
plainly; it never invents values.
"""
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

FINNEY_URL = "wss://entrypoint-finney.opentensor.ai:443"
PALLET = "SubtensorModule"
TRACKED_NETUIDS = (64, 22, 75, 13)

PER_NETUID_ITEMS = ["SubnetworkN", "Tempo", "SubnetAlphaOutEmission",
                    "ValidatorPermit", "Active"]


@dataclass
class SubnetHealth:
    netuid: int
    miner_count: int
    validator_count: int
    active_validators: int
    emission_share: float
    tempo_blocks: int


@dataclass
class ChainSnapshot:
    block_number: int
    subnets: dict = field(default_factory=dict)


def _value(result):
    return result.value if hasattr(result, "value") else result


def fetch_subnet_health(sub, netuids=TRACKED_NETUIDS):
    """Read the tracked subnets at the current head block. `sub` is
    a SubstrateInterface, injected so tests can pass a fake."""
    head = sub.get_block_number(None)
    block_hash = sub.get_block_hash(head)

    total_alpha_out = 0
    for _key, val in sub.query_map(PALLET, "SubnetAlphaOutEmission",
                                   block_hash=block_hash):
        total_alpha_out += int(_value(val))

    subnets = {}
    for netuid in netuids:
        raw = {}
        for item in PER_NETUID_ITEMS:
            raw[item] = _value(sub.query(PALLET, item, [netuid],
                                         block_hash=block_hash))
        n_uids = int(raw["SubnetworkN"])
        permits = [bool(x) for x in raw["ValidatorPermit"]]
        active = [bool(x) for x in raw["Active"]]
        validator_count = sum(permits)
        active_validators = sum(1 for a, v in zip(active, permits)
                                if a and v)
        alpha_out = int(raw["SubnetAlphaOutEmission"])
        subnets[netuid] = SubnetHealth(
            netuid=netuid,
            miner_count=max(0, n_uids - validator_count),
            validator_count=validator_count,
            active_validators=active_validators,
            emission_share=(alpha_out / total_alpha_out
                            if total_alpha_out else 0.0),
            tempo_blocks=int(raw["Tempo"]),
        )
    return ChainSnapshot(block_number=head, subnets=subnets)


def connect(url=FINNEY_URL):
    from substrateinterface import SubstrateInterface
    return SubstrateInterface(url=url)


# A scheduled snapshot older than this is labelled stale in the
# status payload (two missed 15 minute cycles).
SNAPSHOT_STALE_AFTER_S = 1800.0
# Routing only trusts the collapsed signal from a read this fresh.
# Older values stay visible with their age but never degrade a
# provider on stale evidence.
COLLAPSED_MAX_AGE_S = 3600.0


def snapshot_to_payload(snapshot, generated_at):
    return {
        "generated_at": generated_at,
        "block": snapshot.block_number,
        "subnets": {
            str(netuid): {
                "miner_count": health.miner_count,
                "validator_count": health.validator_count,
                "active_validators": health.active_validators,
                "emission_share": health.emission_share,
                "tempo_blocks": health.tempo_blocks,
            }
            for netuid, health in sorted(snapshot.subnets.items())
        },
    }


def snapshot_from_payload(payload):
    subnets = {}
    for netuid, health in payload["subnets"].items():
        subnets[int(netuid)] = SubnetHealth(
            netuid=int(netuid),
            miner_count=int(health["miner_count"]),
            validator_count=int(health["validator_count"]),
            active_validators=int(health["active_validators"]),
            emission_share=float(health["emission_share"]),
            tempo_blocks=int(health["tempo_blocks"]),
        )
    return ChainSnapshot(block_number=int(payload["block"]),
                         subnets=subnets)


class ChainHealthCache:
    """Holds the last chain read. Refreshed on a slow cycle by the
    app, or loaded from the committed scheduled snapshot in
    serverless mode where no background loop runs. A failed
    refresh records the error and keeps the last good values
    clearly marked with their block and age."""

    def __init__(self, netuids=TRACKED_NETUIDS, wall=time.time,
                 snapshot_path=None):
        self.netuids = tuple(netuids)
        self.wall = wall
        self.snapshot = None
        self.last_error = None
        self.last_success_at = None
        self.last_attempt_at = None
        self.source = None
        if snapshot_path is not None:
            self.load_snapshot_file(snapshot_path)

    def load_snapshot_file(self, snapshot_path):
        """Load a scheduled snapshot written by
        scripts/chain_snapshot.py. A missing or unreadable file
        leaves the cache pending and says why, never invents."""
        path = Path(snapshot_path)
        if not path.exists():
            return False
        try:
            payload = json.loads(path.read_text())
            self.snapshot = snapshot_from_payload(payload)
            self.last_success_at = float(payload["generated_at"])
            self.last_attempt_at = self.last_success_at
            self.source = "scheduled_snapshot"
            self.last_error = None
            return True
        except Exception as exc:
            self.last_error = (f"snapshot file unreadable: "
                               f"{type(exc).__name__}: {exc}")
            return False

    def age_s(self):
        if self.last_success_at is None:
            return None
        return max(0.0, self.wall() - self.last_success_at)

    def refresh(self, sub=None):
        """Blocking read, run in a worker thread by the caller."""
        self.last_attempt_at = self.wall()
        own_connection = sub is None
        if own_connection:
            sub = connect()
        try:
            self.snapshot = fetch_subnet_health(sub, self.netuids)
            self.last_error = None
            self.last_success_at = self.wall()
            self.source = "live_read"
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
        finally:
            if own_connection:
                try:
                    sub.close()
                except Exception:
                    pass

    def subnet_collapsed(self, netuid):
        """True when the last good read shows a subnet with no
        miners or no active validators. False when there is no good
        read to judge from."""
        if self.snapshot is None:
            return False
        age = self.age_s()
        if age is not None and age > COLLAPSED_MAX_AGE_S:
            return False
        health = self.snapshot.subnets.get(netuid)
        if health is None:
            return False
        return health.miner_count == 0 or health.active_validators == 0

    def status_payload(self):
        if self.snapshot is None and self.last_error is None:
            return {"status": "pending",
                    "detail": "the first chain read has not landed "
                              "yet",
                    "source": None,
                    "age_seconds": None,
                    "stale": True,
                    "subnets": {}}
        age = self.age_s()
        payload = {
            "status": "ok" if self.last_error is None else "error",
            "last_error": self.last_error,
            "last_attempt_at": self.last_attempt_at,
            "last_success_at": self.last_success_at,
            "source": self.source,
            "age_seconds": (round(age, 1) if age is not None
                            else None),
            "subnets": {},
        }
        if self.snapshot is not None:
            payload["block"] = self.snapshot.block_number
            payload["stale"] = (
                self.last_error is not None
                or (age is not None
                    and age > SNAPSHOT_STALE_AFTER_S))
            for netuid, health in self.snapshot.subnets.items():
                payload["subnets"][str(netuid)] = {
                    "miner_count": health.miner_count,
                    "validator_count": health.validator_count,
                    "active_validators": health.active_validators,
                    "emission_share": round(health.emission_share, 6),
                    "tempo_blocks": health.tempo_blocks,
                }
        return payload
