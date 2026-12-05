# STRATEGY.md — how this bot decides

## The game

The bot starts with 1 BTC and answers one decision per 15-minute candle line
(ETH, SOL, RAY quoted in BTC, in that order per step). A buy or sell is
20–100% of **total holdings** E (BTC balance + positions at latest closes),
fills at the asset's **next** candle open, and pays a 0.3% fee. Score =
final BTC × (1 − worst drawdown). Holding only scores exactly 1.000000 BTC,
so a trade must earn more than it risks in drawdown: the strategy is built
to lose little in chop and to catch real trends.

## The core idea: slow trend-following, few trades

Per asset, the bot tracks EMA(8) and EMA(24) of the BTC-quoted closes
(2 h vs 6 h) and the trend `fast/slow − 1`:

- **Buy** when the trend exceeds a threshold **and** the fast EMA is above
  the previous close (a mild up-confirmation that filters flat candles).
  Size is 40% of total holdings for ETH/SOL, 20% for RAY.
- **Sell 100%** when the trend reverses (trend < −0.1%), or the close falls
  2% under the entry price, or 3% under the trailing peak.
- **Warmup:** no trades until 26 closes are seen, so both EMAs are meaningful.

Why so few trades: at 0.3% per trade a round trip costs 0.6% plus the
one-candle fill lag, and 15-minute crypto noise (about 0.3–0.45% per candle)
whipsaws any fast signal. The kit's own momentum baseline, which trades
every candle, scores 0.62 on the practice window. A threshold of 0.3%
(three times the typical per-candle noise) plus the up-confirmation keeps
the bot out of chop: on the practice window it makes only 4 trades.

## Why RAY is treated differently

RAY is the noisiest asset (highest 15-minute return volatility of the three),
so it needs a stronger trend to trade (0.5% instead of 0.3%) and gets half
the size (20% instead of 40%). With ETH and SOL at 40% each, 20% is also
exactly the BTC left over, so the three sizes sum to a fully invested book.

## The equity circuit breaker

The score multiplies the final BTC by (1 − drawdown), so one bad stretch
costs twice: lost BTC and a permanent drawdown penalty. The bot tracks its
own equity peak (mark-to-market at latest closes) and, if equity falls 2%
under the peak, sells everything and sits out 12 hours, re-arming the peak
at the exit level. This bounds the worst drawdown near 2% even if a trend
reverses sharply between candles.

## Knowing its own ledger

The bot never sees its balance, so it mirrors the replay exactly in
integers: BTC balance, quantities, pending orders, latest closes. A pending
order fills at the asset's next candle open; if the next line is not exactly
one step later, the order was rejected and the mirror drops it. Buys are
only sent when the spend fits the BTC balance minus pending buys, so no
order is ever rejected for insufficient funds (0 of 864 decisions rejected
on the practice window).

## What it does not do

- No mean reversion, no pyramiding (both tested on the practice window and
  both lost money: adding to a winning trend bought near the top).
- No cross-asset signals and no volume (volume is always 0 in this feed).
- No randomness, no clock, no network: fully deterministic.

## Tuning note

Parameters were chosen on the practice window (2026-12-01 → 2026-12-04)
by grid search, then checked for robustness rather than peak score: the
chosen set sits in a flat neighbourhood (several nearby stop/trailing/
cooldown values give the identical 4-trade run), it is nearly flat in the
choppy first half of the window (score 0.996) and captures the rally in the
second half (score 1.035), and on a reversed (falling) window it scores
0.981 — it gives back about 2% in a downtrend instead of the ~9% an
unprotected buy-and-hold loses. The final window is a different three days,
so the emphasis is on not losing much when wrong, not on squeezing the
practice window.
