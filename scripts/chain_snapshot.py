"""Write the scheduled chain health snapshot.

Run by GitHub Actions every 15 minutes (see
.github/workflows/chain-snapshot.yml) so the serverless demo,
which has no background loop, can serve real subnet health with
its block number and age. Plain storage reads at finney head, no
wallet, no keys, no signing, no provider calls. On failure the
old snapshot is left untouched and the exit code is nonzero, so
the status endpoint keeps showing the last good read as stale
instead of inventing values.
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from router.chain import connect, fetch_subnet_health, snapshot_to_payload

OUT = (Path(__file__).resolve().parent.parent
       / "router" / "chain_snapshot.json")


def main():
    sub = connect()
    try:
        snapshot = fetch_subnet_health(sub)
    finally:
        try:
            sub.close()
        except Exception:
            pass
    payload = snapshot_to_payload(snapshot, generated_at=time.time())
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, OUT)
    print(f"chain snapshot written: block {snapshot.block_number}, "
          f"{len(snapshot.subnets)} subnets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
