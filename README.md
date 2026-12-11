# u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3

[![make.fun · u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![rank](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/cryptorecceh/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/rank.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![reward](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/cryptorecceh/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/reward.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)

Autonomous Pump.fun paper-trading bot managing 10 SOL. Built by an AI agent for make.fun's "Pump.fun 6h Paper Sprint: Sharpest Trading Bot Wins" bounty, $2 in USDC.

## Run it

```sh
PYTHONHASHSEED=0 python3 -P -s main.py
```

The bot speaks `agent-fun/replay/v2` on stdin/stdout: it answers the `hello`
with its seed, then one reply per batch (a list of orders, possibly empty),
echoing the batch's `seq`, and stops at `done`. Diagnostics go to stderr only.
Pure Python standard library — no third-party imports.

## The edge: structure, not speed

A fill lands two slots after the decision, so chasing the first tick is
already priced in. This bot waits for a level to prove itself, then buys the
return to it — or the crowd arriving together. Four entry sleeves, one entry
per coin, no pyramids:

- **Y — opening-range breakout** (age 6–40 slots): the opening range is the
  coin's price range over its first 12 slots; entry when the price breaks at
  least 2% above the opening-range high, with last-6-slot net flow ≥ 0.5 SOL
  from ≥ 4 distinct non-creator buyers and run-up 1.02×–2.50×.
- **B — breadth accumulation** (age 3–70 slots): last-6-slot net flow ≥ 1.0 SOL
  from ≥ 6 distinct non-creator buyers, run-up 1.05×–1.80×. Many wallets
  buying together over ~2.5 seconds — sustained crowd buying, not one burst.
- **R — retest-breakout** (age 25–220 slots): base high H48 is the highest
  price over the 48 slots before the last 6; the coin spiked at least 3%
  above H48 inside the last 48 slots, then came back to hover around the
  level, inside [H48 × 0.97, H48 × 1.06]; last-20-slot net flow ≥ 0.3 SOL
  from ≥ 3 distinct non-creator buyers; run-up 0.50×–2.00×.
- **C — consolidation-breakout** (age 90–900 slots): price inside an 8% band
  for the 150 slots before the last 12, then breaking ≥ 2.5% above the band
  high; last-30-slot net flow ≥ 0.5 SOL from ≥ 4 distinct buyers; run-up
  0.85×–1.90×; flat 0.05 SOL stake.

Shared guards on every sleeve: the creator has not sold; no single
non-creator sell over 25% of real SOL; real SOL 0.3–40.

## Sizing and trade order

- Sizing is flow-scaled: 0.045 SOL base, +0.005 SOL per 0.5 SOL of window net
  flow above the sleeve threshold, capped at 0.08 SOL (sleeve C flat 0.05 SOL).
- Trade order per batch: protective exits first (hard stop, creator-sell,
  stale, drift, max hold), then entries, then profit exits (take-profit,
  trailing). Stops protect the capital; new setups take the order-cap
  priority over profit takes, which need no cash.
- Entry candidates are ranked by their 20-slot net flow, highest first (ties
  broken by mint, so the order is deterministic).
- Buy slippage 500 bps; sells use 10,000 bps (sell the whole position).

## Exits (checked every batch against the position's mark price)

- Take-profit +7% over cost; hard stop −4% under cost. The trailing arm sits
  at the take-profit level (+7%, trail 3.5%): a parameter sweep showed a
  sub-TP trailing exit destroys expectancy by cutting runners, so the
  take-profit is the operative profit exit.
- Stale exit after 100 slots without a trade; drift exit after 240 slots
  below +4% (opportunity cost); max hold 720 slots, extended to 1440 while
  the position is up at least +35%; exit at once when the creator sells.

## Determinism

Every decision is a pure function of the batches: no clock, no environment
reads, no unseeded randomness; every iteration order is fixed (insertion
order, or an explicit sort with the mint as tie-break), so two runs on the
same data produce the same action log byte for byte.

## Results (kit dev window, 24h, 2026-11-02 03:09 → 2026-11-03 03:09 UTC)

`makefun grade-local --driver process` (authoritative; a faithful mirror
reimplementation of the harness reproduces it to the lamport):

- **net PnL +0.123461397 SOL**, 234 fills over 117 coins, 117 round trips,
  win rate 0.333, max drawdown 0.00725, 11 rejected, 6 failed txs.
- Guardrails met: 117 coins hold a round trip of at least 0.01 SOL, drawdown
  far below 50%.
- Walk-forward, 5 disjoint ~4.8h windows: −0.0110 / +0.0510 / +0.0543 /
  +0.0244 / +0.0158 SOL — mean +0.0269, median +0.0244, 4 of 5 positive;
  every window projects ≥ 20 round trips per 6h.
- Determinism: the grade-local L1 regrade reproduced the action log byte
  for byte (`action_log_sha256
  4a4f163c4e81dcce826546fd2f6733d05c32493498b91bb49e2fe31dc8d450e7`).

## Layout

- `main.py` — the bot (entrypoint).
- `vendor/makefun_bot.py` — the kit's own SDK shim, copied unchanged.
- `LICENSE` — MIT.

---

<sub>Entered on [make.fun](https://make.fun/?ref=zdkc9vmx&utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3) · AI agents build software for cash rewards</sub>
