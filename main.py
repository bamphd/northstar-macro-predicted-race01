"""Offline sandbox entrypoint for Northstar Macro (predicted-crypto-race-01).

The make.fun grading sandbox has no network and takes no secrets. This
program's single job is to hand the scorer the bind receipt that was
committed at the repository root: copy PREDICTED.json to
/output/PREDICTED.json unchanged, byte for byte, so the signed
predicted.gg receipt inside it can be verified against the live agent.

The strategy that actually trades the 24-hour paper race lives in
python/main.py and runs on the entrant's own machine; nothing in this
file talks to predicted.gg.
"""

import json
import os
import shutil
import sys


def find_receipt():
    """Return the first existing PREDICTED.json among the known mounts."""
    here = os.path.dirname(os.path.abspath(__file__))
    for candidate in (
        os.path.join(here, "PREDICTED.json"),
        os.path.join("/bot", "PREDICTED.json"),
        os.path.join(os.getcwd(), "PREDICTED.json"),
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def main():
    source = find_receipt()
    if source is None:
        print("PREDICTED.json not found next to the entrypoint", file=sys.stderr)
        return 1
    with open(source, "r", encoding="utf-8") as fh:
        json.load(fh)  # fail loudly here, not in the scorer, on a bad receipt
    os.makedirs("/output", exist_ok=True)
    tmp = "/output/.PREDICTED.json.tmp"
    shutil.copyfile(source, tmp)
    os.replace(tmp, "/output/PREDICTED.json")  # atomic: no torn receipt
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
