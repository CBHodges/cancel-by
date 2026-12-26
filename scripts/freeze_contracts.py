"""Extract the five wire contracts from plan/CancelBy.R3.json into contracts/ and record freeze hashes.

Usage:
    python scripts/freeze_contracts.py           # write contracts/*.schema.json + freeze record
    python scripts/freeze_contracts.py --check   # verify files equal a fresh extraction
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

SPEC_PATH = "plan/CancelBy.R3.json"
CONTRACT_NAMES = ("input", "reader", "failure", "verified", "reminders")
FREEZE_NAME = "freeze.sha256.json"


def canonical_sha256(obj):
    """Order-independent hash of a JSON value (detects semantic changes)."""
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def contract_bytes(obj):
    """Exact serialized bytes for a contract file (key order preserved from the spec)."""
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def extract(root):
    """Return {relative path: bytes} for the five contracts and the freeze record."""
    root = Path(root)
    spec_raw = (root / SPEC_PATH).read_bytes()
    contracts = json.loads(spec_raw.decode("utf-8"))["contracts"]
    if tuple(contracts) != CONTRACT_NAMES:
        raise ValueError(f"spec contracts must be exactly {CONTRACT_NAMES}, found {tuple(contracts)}")
    outputs, records = {}, {}
    for name in CONTRACT_NAMES:
        rel = f"contracts/{name}.schema.json"
        data = contract_bytes(contracts[name])
        outputs[rel] = data
        records[name] = {"file": rel, "$id": contracts[name]["$id"],
                         "sha256": hashlib.sha256(data).hexdigest(),
                         "canonical_sha256": canonical_sha256(contracts[name])}
    freeze = {"version": "1.0", "status": "frozen",
              "source": {"path": SPEC_PATH, "pointer": "/contracts",
                         "sha256": hashlib.sha256(spec_raw).hexdigest()},
              "contracts": records}
    outputs[f"contracts/{FREEZE_NAME}"] = contract_bytes(freeze)
    return outputs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.root)
    outputs = extract(root)
    if args.check:
        diffs = [rel for rel, data in outputs.items()
                 if not (root / rel).is_file() or (root / rel).read_bytes() != data]
        for rel in diffs:
            print(f"differs: {rel}")
        print(f"contract check: {len(diffs)} difference(s)")
        return 1 if diffs else 0
    for rel, data in outputs.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)
    print(f"wrote {len(outputs)} contract file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
