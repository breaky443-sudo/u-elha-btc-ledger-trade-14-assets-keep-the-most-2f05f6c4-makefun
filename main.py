# BTC Ledger bot (agent-fun/btc-ledger/v1): EMA trend-following on ETH, SOL and
# RAY quoted in BTC, with per-asset noise gates, hard stops and an equity
# circuit breaker. Python 3.13 standard library only, offline, deterministic:
# no randomness, no clock, no network; the same candles always give the same
# decisions, byte for byte.
#
# Protocol (one JSON object per line each way, nothing else on either stream):
#   In:  {"asset":"ETH","t":<close ms>,"open":"…","high":"…","low":"…","close":"…","volume":"0"}
#        Prices are decimal integer strings in pBTC (10^-12 BTC) per whole
#        unit; one line per asset per 15-minute step, in the order ETH, SOL,
#        RAY. Read lines until end of input, then exit.
#   Out: {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
#        (N a whole number 20 to 100, percent of total holdings).
#
# Strategy (see STRATEGY.md for the reasoning):
#   - Per asset, EMA(8) over EMA(24) of the BTC-quoted closes. Buy when the
#     fast EMA sits above the slow one by a threshold and the fast EMA is
#     above the previous close; sell when the trend reverses, or the close
#     falls 2% under the entry, or 3% under the trailing peak.
#   - RAY is the noisiest asset, so it needs a stronger trend (0.5% vs 0.3%)
#     and gets a smaller size (20% vs 40% of total holdings).
#   - An equity circuit breaker: if total holdings fall 2% under their peak,
#     exit everything and sit out 12 hours, then re-arm at the exit level.
#
# The bot mirrors its own ledger exactly (BTC balance, quantities, pending
# orders, latest closes) using the same integer arithmetic as the replay, so
# it knows total holdings E at every decision and never sends an order the
# replay would reject for insufficient BTC or no position. A pending order
# fills at the asset's next candle open; if the next line is not exactly one
# step later, the order was rejected (no candle) and the mirror drops it.

import json
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
START_PBTC = PBTC
FEE_NUM = 9970
FEE_DEN = 10000
UNIVERSE = ("ETH", "SOL", "RAY")

# --- tuned parameters (see STRATEGY.md) ---
FAST_SPAN = 8          # fast EMA span, in candles (2 h)
SLOW_SPAN = 24         # slow EMA span, in candles (6 h)
WARMUP = SLOW_SPAN + 2  # closes needed before the first trade
EXIT_TREND = -0.001    # sell when fast/slow - 1 falls under this
STOP_LOSS = 0.02       # sell when close falls this far under the entry
TRAIL_STOP = 0.03      # sell when close falls this far under the trailing peak
BREAKER_DROP = 0.02    # equity circuit breaker: drop from peak that exits all
BREAKER_COOL = 48      # steps (12 h) to sit out after the breaker trips
ENTRY_TREND = {"ETH": 0.003, "SOL": 0.003, "RAY": 0.005}
BUY_PCT = {"ETH": 40, "SOL": 40, "RAY": 20}

HOLD = {"action": "hold"}


def value(qty, price):
    """pBTC qty units are worth at price pBTC per unit."""
    return (qty * price) // PBTC


def after_fee(amount):
    """Amount left after the 0.3% fee."""
    return (amount * FEE_NUM) // FEE_DEN


class Bot:
    def __init__(self):
        self.hist = {a: [] for a in UNIVERSE}
        self.ema_fast = {a: None for a in UNIVERSE}
        self.ema_slow = {a: None for a in UNIVERSE}
        self.held = {a: False for a in UNIVERSE}
        self.entry = {a: 0 for a in UNIVERSE}
        self.trail_peak = {a: 0 for a in UNIVERSE}
        # pending order per asset: None or ("buy"/"sell", t decided, spend/qty)
        self.pend = {a: None for a in UNIVERSE}
        self.btc = START_PBTC
        self.qty = {a: 0 for a in UNIVERSE}
        self.latest = {a: 0 for a in UNIVERSE}
        self.eq_peak = START_PBTC
        self.flat_until = -1  # step index; breaker cooldown

    def equity(self):
        e = self.btc
        for a in UNIVERSE:
            q = self.qty[a]
            if q > 0:
                e += value(q, self.latest[a])
        return e

    def decide(self, step, line):
        """The decision for one candle line."""
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t = c.get("asset"), c.get("t")
        open_, close = c.get("open"), c.get("close")
        if asset not in UNIVERSE or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii() and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        o, k = int(open_), int(close)

        # A pending order fills at this candle's open only when this is the
        # very next step; otherwise it was rejected and nothing changed.
        pend = self.pend[asset]
        if pend is not None:
            side, pt, amount = pend
            if t == pt + STEP_MS:
                if side == "buy":
                    q = (after_fee(amount) * PBTC) // o
                    if q > 0:
                        self.btc -= amount
                        first = self.qty[asset] == 0
                        self.qty[asset] += q
                        self.held[asset] = True
                        if first:
                            self.entry[asset] = o
                            self.trail_peak[asset] = o
                        elif o > self.trail_peak[asset]:
                            self.trail_peak[asset] = o
                else:
                    self.btc += after_fee(value(amount, o))
                    self.qty[asset] -= amount
                    if self.qty[asset] == 0:
                        self.held[asset] = False
            self.pend[asset] = None

        self.latest[asset] = k
        self.hist[asset].append(k)
        af = 2.0 / (FAST_SPAN + 1)
        as_ = 2.0 / (SLOW_SPAN + 1)
        ef = self.ema_fast[asset]
        es = self.ema_slow[asset]
        ef = k if ef is None else af * k + (1.0 - af) * ef
        es = k if es is None else as_ * k + (1.0 - as_) * es
        self.ema_fast[asset] = ef
        self.ema_slow[asset] = es
        if k > self.trail_peak[asset]:
            self.trail_peak[asset] = k

        e = self.equity()
        if e > self.eq_peak:
            self.eq_peak = e

        # Equity circuit breaker: exit everything, sit out, re-arm at the
        # exit level. (While flat, equity cannot fall further, so this also
        # re-arms if fills came in lower than the exit level.)
        if e < self.eq_peak * (1.0 - BREAKER_DROP):
            self.eq_peak = e
            self.flat_until = step + BREAKER_COOL
            if self.held[asset] and self.pend[asset] is None:
                self.pend[asset] = ("sell", t, self.qty[asset])
                return {"action": "sell", "pct": 100}
            return HOLD
        if step < self.flat_until:
            return HOLD
        if len(self.hist[asset]) < WARMUP:
            return HOLD

        trend = ef / es - 1.0
        if not self.held[asset] and self.pend[asset] is None:
            prev_close = self.hist[asset][-2]
            if trend > ENTRY_TREND[asset] and ef > prev_close:
                pct = BUY_PCT[asset]
                spend = (e * pct) // 100
                waiting = sum(x[2] for x in self.pend.values()
                              if x is not None and x[0] == "buy")
                if spend <= self.btc - waiting:
                    self.pend[asset] = ("buy", t, spend)
                    return {"action": "buy", "pct": pct}
            return HOLD
        if self.held[asset] and self.pend[asset] is None:
            if (trend < EXIT_TREND
                    or k < self.entry[asset] * (1.0 - STOP_LOSS)
                    or k < self.trail_peak[asset] * (1.0 - TRAIL_STOP)):
                self.pend[asset] = ("sell", t, self.qty[asset])
                return {"action": "sell", "pct": 100}
        return HOLD


def main():
    """Answer every line on stdin with one decision line on stdout, flushed
    at once, until end of input. Lines are counted per asset step: the step
    index is the count of lines seen for that asset's own series is not
    enough (gaps), so steps are counted by distinct close times."""
    bot = Bot()
    step_of_t = {}
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        # The step index is the ordinal of this line's close time among the
        # close times seen so far (all assets share the 15-minute grid).
        try:
            t = json.loads(line).get("t") if line else None
        except (ValueError, AttributeError, TypeError):
            t = None
        if type(t) is int and t not in step_of_t:
            step_of_t[t] = len(step_of_t)
        step = step_of_t.get(t, 0)
        out.write(json.dumps(bot.decide(step, line), separators=(",", ":")) + "\n")
        out.flush()


main()
