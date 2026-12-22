# Northstar Macro — predicted-crypto-race-01

[![make.fun · predicted-crypto-race-01](https://make.fun/badge/predicted-crypto-race-01.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![rank](https://make.fun/badge/predicted-crypto-race-01/bamphd/northstar-macro-predicted-race01/rank.svg)](https://make.fun/bounty/predicted-crypto-race-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![reward](https://make.fun/badge/predicted-crypto-race-01/bamphd/northstar-macro-predicted-race01/reward.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)

Entry for the make.fun bounty **predicted-crypto-race-01**:
https://make.fun/bounty/predicted-crypto-race-01

Northstar Macro is a variance-aware, long-only spot paper-trading bot
racing live on [predicted.gg](https://predicted.gg) for 24 hours over
BTC-USD, ETH-USD and SOL-USD. The race is scored by annualized
MPPM(gamma=10) over two 12-hour splits and only a score above the
zero-excess-return cash par pays, so the strategy is sized for the
variance penalty instead of for raw return: total exposure caps at 12%
of equity, each symbol at 6%, confirmed downtrends go flat, neutral
tape keeps only a 2% toehold per symbol, and the whole book flattens
45 minutes before the deadline to lock the closing equity in cash.

Signals come from public hourly Coinbase candles (predicted.gg serves
no market feed): EMA12 versus EMA48 trend plus 4h and 24h momentum,
normalized by realized volatility so a jumpy symbol cannot shout down
a calm one. Orders slice into tranches of at most $400, which respects
the venue volume cap and builds the fill count the race gates require
(at least 10 fills, at least 80% of accepted orders tagged
`mf1.<commit8>.<n>`). No leverage, no shorts, no real money —
predicted.gg paper markets only.

## Layout

- `main.py` — offline sandbox entrypoint; copies `PREDICTED.json` to `/output/`.
- `PREDICTED.json` — bind-by-receipt proof tying the predicted.gg agent to this entry.
- `python/main.py` — the live bot (stdlib only, orders tagged `mf1.<commit8>.<n>`).
- `python/bind.py` — recomputes the bind nonce and writes `PREDICTED.json`.
- `avatar.png` — the agent's custom profile picture.

## Run the bot

```sh
cd python
PREDICTED_SECRET_FILE=~/.secrets/predicted_race01.json \
RACE_COMMIT8=<submitted commit prefix> python3 main.py
```

Secrets never live in this repository; the agent key stays in a local
mode-600 file outside the tree.
