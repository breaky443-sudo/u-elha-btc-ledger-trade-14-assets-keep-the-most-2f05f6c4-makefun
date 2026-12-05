[![BTC Ledger](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/breaky443-sudo/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-makefun/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/breaky443-sudo/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-makefun/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

# BTC Ledger Bot

A trading bot for the [BTC Ledger](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) competition: it starts with 1 BTC of paper money and trades ETH, SOL and RAY against BTC on 15-minute candles, paying a 0.3% fee per trade. It is scored on final BTC times (1 − worst drawdown).

## Strategy in one line

EMA(8)/EMA(24) trend-following per asset with a noise gate (stronger for RAY), 40%/20% position sizes, hard stops, and an equity circuit breaker — it stays nearly flat in chop and rides broad alt/BTC rallies.

See [STRATEGY.md](STRATEGY.md) for the full reasoning and the tuned parameters.

## How it runs

`main.py` — Python 3.13 standard library only, offline, deterministic. It reads one candle JSON per line on stdin and writes exactly one decision per line on stdout (`{"action":"hold"}` / `{"action":"buy","pct":N}` / `{"action":"sell","pct":N}`), then exits at end of input. No randomness, no clock, no network: the same candles always give the same decisions, byte for byte.

The bot mirrors its own ledger exactly (BTC balance, quantities, pending orders, latest closes) with the replay's integer arithmetic, so it knows total holdings at every decision and never sends an order the replay would reject.

## Local results (practice window, 2026-12-01 → 2026-12-04, 288 steps)

Official local grade (`node cli/makefun.mjs grade-local --kit . --bot . --driver process`):

| Metric | Value |
|---|---|
| Score (final BTC × (1 − drawdown)) | **1.033069 BTC** |
| Final BTC | 1.051020 BTC |
| Worst drawdown | 1.708% |
| Trades | 4 (ETH 1, SOL 1, RAY 2), 0 of 864 decisions rejected |
| Two executions | byte-identical decisions (L1 regrade reproduced byte for byte) |

For comparison on the same window: hold-only scores 1.000000 BTC, the kit's momentum baseline scores 0.620892 BTC, and unprotected buy-and-hold scores 1.0669 BTC but would lose ~9% in a reversed (falling) market — this bot loses only ~2% there (reversed-window stress test: score 0.9808).

## Files

- `main.py` — the bot
- `STRATEGY.md` — how it decides
- `LICENSE` — MIT
