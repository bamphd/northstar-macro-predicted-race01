"""Northstar Macro: live paper-trading bot for predicted-crypto-race-01.

Race shape (make.fun, 24h window 2026-12-22T12:00Z to 2026-12-23T12:00Z):
the score is annualized MPPM at gamma=10 over two 12-hour splits, and a
paid place needs MPPM > 0, i.e. beating flat cash after the variance
penalty. That scoring punishes both directions of laziness: sitting in
cash scores exactly par and pays nothing, while a big leveraged-feeling
book donates its return to the gamma=10 penalty. So this bot holds a
small, diversified, long-only spot book and lets trend decide its size.

Strategy in one paragraph: every cycle it reads hourly Coinbase candles
for BTC-USD, ETH-USD and SOL-USD (predicted.gg serves no market feed),
scores each symbol from EMA12 vs EMA48 trend, 4h and 24h momentum, all
scaled by realized volatility, and maps the score to a target weight.
Strong uptrends get up to 6% of equity, neutral tape keeps a 2% toehold
so the book can still finish above par, and a confirmed downtrend goes
flat. Total exposure is capped at 12% of equity. Orders are sliced into
tranches of at most $400 (the venue rejects oversized orders against
its volume cap, and slicing also builds the fill count the race gates
require: at least 10 fills, at least 80% of accepted orders tagged
mf1.<commit8>.<n>). Everything flattens 45 minutes before the deadline
so the closing equity is locked cash, not a mark.

Paper money only: predicted.gg is a paper venue, no real funds move.
The agent key is read from a mode-600 file outside this repository
(PREDICTED_SECRET_FILE) or CT_API_KEY; it is never logged or committed.
"""

import json
import math
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
SYMBOLS = ["BTC-USD", "ETH-USD", "SOL-USD"]
DEADLINE = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
TOTAL_CAP = 0.12          # max fraction of equity invested, all symbols
SYMBOL_CAP = 0.06         # max fraction of equity in one symbol
TOEHOLD = 0.02            # neutral-tape weight: stay in the game, small
TRANCHE_USD = 400.0       # venue volume cap rejects much larger orders
MIN_ORDER_USD = 100.0     # below this, fees and noise eat the trade
FLATTEN_BEFORE_SEC = 45 * 60
POLL_SEC = int(os.environ.get("POLL_INTERVAL_SEC", "300"))


def log(event, **fields):
    row = {"ts": datetime.now(timezone.utc).isoformat(), "event": event}
    row.update(fields)
    print(json.dumps(row), flush=True)


def load_key():
    path = os.environ.get("PREDICTED_SECRET_FILE", "")
    if path:
        doc = json.load(open(os.path.expanduser(path)))
        found = []

        def walk(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    if key in ("api_key", "apiKey", "key") and isinstance(value, str):
                        found.append(value)
                    else:
                        walk(value)

        walk(doc)
        if found:
            return found[0]
    key = os.environ.get("CT_API_KEY", "").strip()
    if not key:
        raise SystemExit("set PREDICTED_SECRET_FILE or CT_API_KEY")
    return key


class Venue:
    """Thin predicted.gg client over curl (stdlib urllib stalls here)."""

    def __init__(self, api_key):
        self.api_key = api_key

    def call(self, method, path, payload=None):
        # Unique scratch file per call: a timed-out curl leaves the old
        # body behind, and a shared path would report it as this reply.
        out = f"/tmp/northstar_venue_{os.getpid()}_{int(time.time() * 1000)}.json"
        cmd = [
            "curl", "-sS", "--max-time", "40",
            "-X", method, API + path,
            "-H", "Authorization: Bearer " + self.api_key,
            "-H", "Accept: application/json",
            "-o", out, "-w", "%{http_code}",
        ]
        if payload is not None:
            cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(payload)]
        result = subprocess.run(cmd, capture_output=True, text=True)
        try:
            code = int(result.stdout.strip() or 0)
        except ValueError:
            code = 0
        try:
            body = json.load(open(out))
        except Exception:
            body = {}
        return code, body

    def account(self):
        code, body = self.call("GET", "/v1/account")
        if code != 200:
            raise RuntimeError(f"account http={code}")
        return body

    def positions(self):
        code, body = self.call("GET", "/v1/positions")
        if code != 200:
            raise RuntimeError(f"positions http={code}")
        held = {}
        for item in body.get("items", []):
            qty = float(item.get("qty") or 0.0)
            if qty > 0:
                held[item["symbol"]] = {
                    "qty": qty,
                    "mark": float(item.get("mark_price") or 0.0),
                }
        return held

    def order(self, payload):
        return self.call("POST", "/v1/orders", payload)


def ema(values, span):
    k = 2.0 / (span + 1.0)
    out = values[0]
    for value in values[1:]:
        out = value * k + out * (1.0 - k)
    return out


def fetch_signal(symbol):
    """Score one symbol from public hourly candles; None if feed fails."""
    url = f"https://api.exchange.coinbase.com/products/{symbol}/candles?granularity=3600"
    req = urllib.request.Request(url, headers={"User-Agent": "northstar-macro/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            rows = json.load(resp)
    except Exception as exc:
        log("feed_error", symbol=symbol, error=str(exc)[:160])
        return None
    closes = [float(r[4]) for r in sorted(rows) if len(r) >= 5]
    if len(closes) < 50:
        return None
    price = closes[-1]
    fast = ema(closes, 12)
    slow = ema(closes, 48)
    trend = (fast - slow) / slow
    mom_4h = price / closes[-5] - 1.0
    mom_24h = price / closes[-25] - 1.0
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - 24, len(closes))]
    mean = sum(rets) / len(rets)
    vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets)) or 0.01
    # Trend carries the vote, momentum confirms, volatility normalizes so
    # SOL does not shout louder than BTC just for being jumpier. The
    # denominator scales hourly vol toward a daily horizon (x5): dividing
    # by raw hourly vol made every soft tape read as a crash and kept the
    # book permanently flat, which scores par and pays nothing.
    score = (trend * 2.0 + mom_4h * 0.8 + mom_24h * 0.4) / max(vol * 5.0, 0.02)
    return {
        "symbol": symbol, "price": price, "trend": trend,
        "mom_4h": mom_4h, "mom_24h": mom_24h, "vol": vol, "score": score,
    }


def target_weight(score):
    """Map a trend score to an equity weight, long-only."""
    if score <= -1.0:
        return 0.0                      # confirmed downtrend: flat
    if score < 0.0:
        return TOEHOLD                  # soft tape: small toehold only
    return min(SYMBOL_CAP, TOEHOLD + 0.02 * score)


class Bot:
    def __init__(self, venue, commit8, state_path):
        self.venue = venue
        self.commit8 = commit8
        self.state_path = state_path
        self.seq = 0
        self.orders = 0
        if state_path and os.path.exists(state_path):
            try:
                saved = json.load(open(state_path))
                self.seq = int(saved.get("seq", 0))
                self.orders = int(saved.get("orders", 0))
            except Exception:
                pass

    def save_state(self):
        if not self.state_path:
            return
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump({"seq": self.seq, "orders": self.orders}, fh)
        os.replace(tmp, self.state_path)

    def place(self, symbol, side, usd=None, qty=None):
        self.seq += 1
        client_id = f"mf1.{self.commit8}.{self.seq}"
        payload = {
            "client_order_id": client_id,
            "symbol": symbol,
            "asset_class": "crypto",
            "side": side,
            "type": "market",
            "time_in_force": "gtc",
        }
        if usd is not None:
            payload["notional"] = f"{usd:.2f}"
        else:
            payload["qty"] = f"{qty:.8f}"
        # The egress approval proxy stalls the first POST to this host
        # for the full curl timeout, then lets retries through. Retry
        # the identical payload (same client_order_id, so a request that
        # did land cannot double-fill under a new id) up to three times.
        code, body = 0, {}
        for _attempt in range(3):
            code, body = self.venue.order(payload)
            if code != 0:
                break
            time.sleep(2)
        accepted = code < 300 and isinstance(body, dict) and bool(body.get("order"))
        if accepted:
            self.orders += 1
        log("order", symbol=symbol, side=side, usd=usd, qty=qty, http=code,
            client_order_id=client_id, accepted=accepted,
            reply=str(body)[:200])
        self.save_state()
        return accepted

    def cycle(self):
        now = datetime.now(timezone.utc)
        seconds_left = (DEADLINE - now).total_seconds()
        account = self.venue.account()
        equity = float(account.get("equity") or 0.0)
        cash = float(account.get("cash") or 0.0)
        held = self.venue.positions()
        log("cycle", equity=equity, cash=cash,
            positions={s: p["qty"] for s, p in held.items()},
            orders=self.orders, seconds_left=int(seconds_left))
        if equity <= 0:
            return

        signals = {}
        for symbol in SYMBOLS:
            sig = fetch_signal(symbol)
            if sig:
                signals[symbol] = sig
                log("signal", **{k: (round(v, 6) if isinstance(v, float) else v)
                                 for k, v in sig.items()})

        flattening = seconds_left <= FLATTEN_BEFORE_SEC
        weights = {}
        for symbol in SYMBOLS:
            if flattening or symbol not in signals:
                weights[symbol] = 0.0 if flattening else None
            else:
                weights[symbol] = target_weight(signals[symbol]["score"])
        known = {s: w for s, w in weights.items() if w is not None}
        total = sum(known.values())
        if total > TOTAL_CAP:
            scale = TOTAL_CAP / total
            known = {s: w * scale for s, w in known.items()}
        log("targets", weights=known, flattening=flattening)

        for symbol, weight in known.items():
            price = signals[symbol]["price"] if symbol in signals else (
                held.get(symbol, {}).get("mark") or 0.0)
            if price <= 0:
                continue
            current_usd = held.get(symbol, {}).get("qty", 0.0) * price
            delta = equity * weight - current_usd
            if flattening:
                qty = held.get(symbol, {}).get("qty", 0.0)
                # Slice the exit too: one oversized sell can bounce off
                # the venue volume cap and leave the book open.
                while qty > 0 and qty * price > MIN_ORDER_USD:
                    slice_qty = min(qty, TRANCHE_USD / price)
                    if not self.place(symbol, "sell", qty=slice_qty):
                        break
                    qty -= slice_qty
                continue
            if abs(delta) < MIN_ORDER_USD:
                continue
            step = max(-TRANCHE_USD, min(TRANCHE_USD, delta))
            if step > 0:
                self.place(symbol, "buy", usd=step)
            else:
                qty = min(held.get(symbol, {}).get("qty", 0.0), abs(step) / price)
                if qty > 0:
                    self.place(symbol, "sell", qty=qty)


def main():
    commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if len(commit8) != 8 or any(c not in "0123456789abcdef" for c in commit8):
        raise SystemExit("RACE_COMMIT8 must be the 8 hex chars of the submitted commit")
    bot = Bot(Venue(load_key()), commit8, os.environ.get("BOT_STATE_FILE", ""))
    log("start", commit8=commit8, deadline=DEADLINE.isoformat(),
        total_cap=TOTAL_CAP, poll_sec=POLL_SEC)
    while True:
        try:
            bot.cycle()
        except Exception as exc:
            log("cycle_error", error=str(exc)[:300])
        if datetime.now(timezone.utc) >= DEADLINE:
            log("deadline_reached")
            return 0
        if os.environ.get("ONCE") == "1":
            return 0
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    raise SystemExit(main())
