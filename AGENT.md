# AGENT.md — Northstar Macro (predicted-crypto-race-01)

- Sandbox `main.py` is offline and only copies `PREDICTED.json` to `/output/`.
- Live bot `python/main.py` runs on the entrant's machine against
  https://api.predicted.gg with the agent key from a local mode-600 file
  (`PREDICTED_SECRET_FILE`) or `CT_API_KEY`; never commit secrets.
- Long-only spot paper BTC/ETH/SOL, total exposure cap 12% of equity,
  per-symbol cap 6%, flat in confirmed downtrends, 2% toehold in neutral
  tape, orders sliced to $400 tranches and tagged `mf1.<commit8>.<n>`,
  flatten 45 minutes before the 2026-12-23T12:00:00Z deadline.
  Objective: MPPM(gamma=10) > 0 across the two 12-hour splits.
