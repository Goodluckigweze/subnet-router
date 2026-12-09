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
import time
from dataclasses import dataclass, field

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


class ChainHealthCache:
    """Holds the last chain read. Refreshed on a slow cycle by the
    app. A failed refresh records the error and keeps the last good
    values clearly marked with their block and age."""

    def __init__(self, netuids=TRACKED_NETUIDS, wall=time.time):
        self.netuids = tuple(netuids)
        self.wall = wall
        self.snapshot = None
        self.last_error = None
        self.last_success_at = None
        self.last_attempt_at = None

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
        health = self.snapshot.subnets.get(netuid)
        if health is None:
            return False
        return health.miner_count == 0 or health.active_validators == 0

    def status_payload(self):
        if self.snapshot is None and self.last_error is None:
            return {"status": "pending",
                    "detail": "the first chain read has not landed "
                              "yet",
                    "subnets": {}}
        payload = {
            "status": "ok" if self.last_error is None else "error",
            "last_error": self.last_error,
            "last_attempt_at": self.last_attempt_at,
            "last_success_at": self.last_success_at,
            "subnets": {},
        }
        if self.snapshot is not None:
            payload["block"] = self.snapshot.block_number
            payload["stale"] = self.last_error is not None
            for netuid, health in self.snapshot.subnets.items():
                payload["subnets"][str(netuid)] = {
                    "miner_count": health.miner_count,
                    "validator_count": health.validator_count,
                    "active_validators": health.active_validators,
                    "emission_share": round(health.emission_share, 6),
                    "tempo_blocks": health.tempo_blocks,
                }
        return payload
