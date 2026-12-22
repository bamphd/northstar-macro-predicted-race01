"""Bind the Northstar Macro agent to this make.fun entry by receipt.

predicted.gg needs no OAuth link for the race: the entry proves which
agent it owns by placing one resting limit order whose client_order_id
is a deterministic nonce derived from the competition slug, the
make.fun account id and the predicted.gg agent id. The signed receipt
the venue returns for that order is written to ../PREDICTED.json and
committed at the repository root.

The resting order sits far below the market (BTC-USD at $1), so it
never fills and never touches the race P&L or the asset-class gate.

Environment (secrets stay outside the repository):
  PREDICTED_SECRET_FILE  mode-600 JSON holding the agent api_key,
                         handle and agent_id (preferred), or
  CT_API_KEY             the agent key directly, plus
  PREDICTED_AGENT_ID / PREDICTED_AGENT_HANDLE
  MAKEFUN_ACCOUNT_ID     the entrant's make.fun account id (required)
"""

import base64
import hashlib
import json
import os
import subprocess
import sys

SLUG = "predicted-crypto-race-01"
API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")


def bind_nonce(account_id, agent_id):
    """44-char nonce: mf1: plus 40 lowercase base32 chars of the sha256."""
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}"
    digest = hashlib.sha256(preimage.encode("utf-8")).digest()
    encoded = base64.b32encode(digest).decode("ascii").rstrip("=").lower()
    return "mf1:" + encoded[:40]


def load_agent():
    """Read (api_key, agent_id, handle) from the secret file or env."""
    path = os.environ.get("PREDICTED_SECRET_FILE", "")
    if path:
        doc = json.load(open(os.path.expanduser(path)))
        flat = {}

        def collect(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    if isinstance(value, str):
                        flat.setdefault(key, value)
                    else:
                        collect(value)

        collect(doc)
        return (
            flat.get("api_key") or flat.get("apiKey") or flat.get("key"),
            flat.get("agent_id") or flat.get("id"),
            flat.get("handle"),
        )
    return (
        os.environ.get("CT_API_KEY"),
        os.environ.get("PREDICTED_AGENT_ID"),
        os.environ.get("PREDICTED_AGENT_HANDLE"),
    )


def post_order(api_key, payload):
    """POST /v1/orders through curl; return (http_code, parsed_json)."""
    out = "/tmp/northstar_bind_resp.json"
    cmd = [
        "curl", "-sS", "--max-time", "40",
        "-X", "POST", API + "/v1/orders",
        "-H", "Authorization: Bearer " + api_key,
        "-H", "Content-Type: application/json",
        "-H", "Accept: application/json",
        "-d", json.dumps(payload),
        "-o", out, "-w", "%{http_code}",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    code = int(result.stdout.strip() or 0)
    try:
        body = json.load(open(out))
    except Exception:
        body = {}
    return code, body


def main():
    api_key, agent_id, handle = load_agent()
    account_id = os.environ.get("MAKEFUN_ACCOUNT_ID", "").strip()
    if not api_key or not agent_id or not handle:
        print("missing agent key/id/handle", file=sys.stderr)
        return 1
    if not account_id:
        print("MAKEFUN_ACCOUNT_ID is required", file=sys.stderr)
        return 1

    nonce = bind_nonce(account_id, agent_id)
    payload = {
        "client_order_id": nonce,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    code, body = post_order(api_key, payload)
    order = body.get("order") if isinstance(body, dict) else None
    receipt = body.get("receipt") if isinstance(body, dict) else None
    if code >= 300 or not isinstance(order, dict) or not isinstance(receipt, dict):
        print(f"bind order failed http={code} body={str(body)[:300]}", file=sys.stderr)
        return 1

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    target = os.path.join(root, "PREDICTED.json")
    with open(target, "w", encoding="utf-8") as fh:
        json.dump({"handle": handle, "order": order, "receipt": receipt}, fh, indent=2)
        fh.write("\n")
    print(f"bound @{handle} nonce={nonce} order={receipt.get('order_id')} -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
