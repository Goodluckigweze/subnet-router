from router.chain import ChainHealthCache, fetch_subnet_health

DATA = {
    64: {"SubnetworkN": 10, "Tempo": 360,
         "SubnetAlphaOutEmission": 300,
         "ValidatorPermit": [True, True] + [False] * 8,
         "Active": [True, False, True] + [False] * 7},
    22: {"SubnetworkN": 5, "Tempo": 360,
         "SubnetAlphaOutEmission": 100,
         "ValidatorPermit": [True] + [False] * 4,
         "Active": [True] + [False] * 4},
    75: {"SubnetworkN": 3, "Tempo": 360,
         "SubnetAlphaOutEmission": 100,
         "ValidatorPermit": [True] + [False] * 2,
         "Active": [False] * 3},
}


class FakeResult:
    def __init__(self, value):
        self.value = value


class FakeSub:
    def get_block_number(self, _hash):
        return 12345

    def get_block_hash(self, _number):
        return "0xabc"

    def query_map(self, pallet, item, block_hash=None):
        assert item == "SubnetAlphaOutEmission"
        return [(None, FakeResult(v)) for v in (300, 100, 100, 500)]

    def query(self, pallet, item, params, block_hash=None):
        return FakeResult(DATA[params[0]][item])


def test_fetch_subnet_health_computes_counts_and_share():
    snap = fetch_subnet_health(FakeSub(), netuids=(64, 22, 75))
    assert snap.block_number == 12345
    sn64 = snap.subnets[64]
    assert sn64.validator_count == 2
    assert sn64.miner_count == 8
    assert sn64.active_validators == 1
    assert sn64.emission_share == 0.3
    assert sn64.tempo_blocks == 360


def test_cache_payload_and_collapse_detection():
    cache = ChainHealthCache(netuids=(64, 22, 75))
    pending = cache.status_payload()
    assert pending["status"] == "pending"
    cache.refresh(sub=FakeSub())
    payload = cache.status_payload()
    assert payload["status"] == "ok"
    assert payload["block"] == 12345
    assert payload["subnets"]["64"]["miner_count"] == 8
    # subnet 75 has no active validators in the fixture data
    assert cache.subnet_collapsed(75) is True
    assert cache.subnet_collapsed(64) is False


class BrokenSub:
    def get_block_number(self, _hash):
        raise ConnectionError("finney unreachable")


def test_cache_records_failure_plainly():
    cache = ChainHealthCache(netuids=(64,))
    cache.refresh(sub=BrokenSub())
    payload = cache.status_payload()
    assert payload["status"] == "error"
    assert "finney unreachable" in payload["last_error"]
    assert payload["subnets"] == {}
    assert cache.subnet_collapsed(64) is False
