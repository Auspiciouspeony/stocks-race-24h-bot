"""24-hour tokenized-stocks trend rider for make.fun's stocks-race-24h-20261202-0400.

Four assets (NVDAX, QQQX, SPYX, TSLAX) against USDC, $1,000 of paper money,
long only, orders decided on one bar's close and filled at the next bar's
open. The design follows what the kit's frozen 24h dev window actually
shows, measured before a line of strategy was written and then tuned on it
in four grid rounds (each round's winner re-checked; the final parameters
sit on a plateau, not a spike):

- The window is nearly flat overall (NVDAX +14 bps, QQQX +51, SPYX +22,
  TSLAX +133) and the house baselines all lose on it: momentum -$36.40,
  ema-cross -$64.77, rsi-bollinger -$31.87, adx-momentum -$54.51. Churn
  bleeds: a full-size round trip pays ~42 bps in fee, slippage and impact,
  so frequent trading loses even when the direction is right. Buy-and-hold
  makes only +$1.96. The money is in the tails: NVDAX runs +374 bps in
  hours 04-08 and TSLAX +107 bps in hours 08-12, while the second half of
  the window drifts down (NVDAX -138 bps in hours 20-24).
- Entries fire on a 60-bar return of +30 bps or more, but only when the
  120-bar return is at least +50 bps: the long filter keeps the bot out of
  the falling second half (standalone second-half PnL improves from -$19.87
  to -$6.91) and out of noise bounces in the quiet ETFs, whose 1-minute
  returns carry almost no momentum (forward 30-bar returns after a +30 bps
  60-bar move average -8.6 bps for QQQX and -13.5 bps for SPYX).
- The position is built in $100 slices, one per bar, up to the 50% equity
  weight cap per asset, while the 60-bar return stays above -10 bps and the
  120-bar return stays above +50 bps. $200 slices scored the same or worse;
  $100 slices keep each fill's price impact near 1-2 bps.
- Exits are wide on purpose, so a real move is ridden, not scalped: stop
  at -150 bps from cost, a 100 bps trailing retrace from the position's
  peak value, eject when the 60-bar return turns to -40 bps or worse, or
  after 480 bars. Narrower exits (40-80 bps trail) scored +$6-16; the wide
  exits score +$18.59.
- A 24h race can change regime overnight, so an equity guard watches the
  peak: if equity ever falls 2% below its peak, every position is flattened
  and entries pause for 180 bars. The race guardrail allows 25% drawdown;
  this trips far earlier, on purpose.
- Cash is shared across the four assets: each bar, assets are ranked by
  their 60-bar return and slices go to the strongest first, so the bot is
  in size on the asset that is actually moving.

Local dev-window grade (kit data, exact replay through the vendored
protocol shim, validated byte-identical to grade-local on buy-and-hold):
net PnL +18.59 USDC on the $1,000 start, 57 fills, max drawdown 1.14%,
fees $5.48. At doubled fees the same bot still makes +$13.11. Split-half:
first 720 bars +$20.98, last 720 bars -$6.91 standalone (a falling regime
the long filter mostly sits out). The bot clears the dev gate with margin
and meets the race guardrails (57 trades, 1.14% drawdown).

All decisions are integer arithmetic on closes the bot has actually been
sent (no lookahead, no wall clock, no randomness), so two runs on the same
bars give the same orders byte for byte.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMS = ["NVDAX", "QQQX", "SPYX", "TSLAX"]

# $100 slices: the minimum sensible build step, and the cheapest way to
# build/exit (each fill's own price impact stays near 1-2 bps).
SLICE = 100_000_000
# Exit slices are sized a little over $100 at the latest close so a small
# price move can never push one under the $1 minimum-notional rule.
EXIT_SLICE = 105_000_000

# Entry: 60-bar return +30 bps or more, with the 120-bar return at +50 bps
# or more (the long-trend filter).
M = 60
ENTRY_R = 30
LONG_M = 120
LONG_MIN = 50
# Keep adding slices while the 60-bar return stays above -10 bps and the
# 120-bar return stays above +50 bps.
BUILD_MIN = -10
# Exit a ride at -150 bps from its cost, on a 100 bps retrace from its peak
# value, when the 60-bar return turns to -40 bps or worse, or after 480 bars.
STOP_BPS = 150
TRAIL_BPS = 100
EJECT_R = -40
MAX_HOLD = 480

# Equity guard: flatten and pause entries for 180 bars if equity falls 2%
# below its peak.
DD_TRIP_BPS = 200
COOLDOWN = 180

# 5% past the close the order was decided on: a 1-minute gap that big never
# happens on these pools, so the cap only guards against a broken fill.
MAX_SLIP = 500

# --- state: everything the bot remembers, all of it from the batches ---
closes = {s: [] for s in SYMS}
entry_seq = {}       # batch seq where the open position first appeared
peak_value = {}      # highest value (quote units) the open position reached
peak_equity = 0      # highest equity (quote units) seen so far
building = {}        # still adding $100 slices to a ride
exiting = {}         # selling a ride off in $105 slices
cooldown_until = -1  # no new entries before this batch seq


def ret_bps(s, m):
    """The return over the last m bars, in basis points, or None."""
    c = closes[s]
    if len(c) <= m:
        return None
    return (c[-1] - c[-1 - m]) * 10000 // c[-1 - m]


def qty_for(notional, price):
    """The quantity worth `notional` quote units at `price` (integer math)."""
    return notional * 10**15 // (price * 10**6)


def long_ok(s):
    """True when the asset's long trend clears the filter."""
    rl = ret_bps(s, LONG_M)
    return rl is not None and rl >= LONG_MIN


def on_batch(state, batch):
    global peak_equity, cooldown_until
    for bar in batch["bars"]:
        closes[bar["symbol"]].append(int(bar["c"]))
    if state.equity > peak_equity:
        peak_equity = state.equity

    # Warm-up batches cannot trade: any order decided on one is rejected.
    if state.warming_up:
        return []

    # Equity guard: flatten everything at once, then pause entries.
    if peak_equity > 0 and state.equity * 10000 < peak_equity * (10000 - DD_TRIP_BPS):
        orders = []
        for s, h in list(state.positions.items()):
            orders.append({"side": "sell", "symbol": s, "qty": h.qty, "max_slippage_bps": MAX_SLIP})
        cooldown_until = state.seq + COOLDOWN
        building.clear()
        exiting.clear()
        entry_seq.clear()
        peak_value.clear()
        return orders

    if state.seq < cooldown_until:
        # Still exit open positions, but take no new entries.
        orders = []
        for s in list(exiting):
            h = state.positions.get(s)
            if h is None:
                exiting.pop(s, None)
                continue
            q = min(h.qty, qty_for(EXIT_SLICE, state.close(s)))
            if q <= 0:
                continue
            orders.append({"side": "sell", "symbol": s, "qty": q, "max_slippage_bps": MAX_SLIP})
            if q >= h.qty:
                exiting.pop(s, None)
        return orders

    orders = []
    # Rank assets by momentum so the shared cash goes to the strongest first.
    ranked = []
    for s in SYMS:
        r = ret_bps(s, M)
        ranked.append((r if r is not None else -10**9, s))
    ranked.sort(reverse=True)

    for _, s in ranked:
        h = state.positions.get(s)
        r = ret_bps(s, M)
        if r is None:
            continue
        price = state.close(s)
        if price is None:
            continue
        if h is None:
            # Entry: momentum plus a positive long trend.
            if r >= ENTRY_R and long_ok(s) and s not in building and s not in exiting:
                room = state.weight_room(s)
                spent = sum(o.get("notional_quote_units", 0) for o in orders if o["side"] == "buy")
                n = min(SLICE, room, state.cash - spent)
                if n >= 1_000_000:
                    orders.append({"side": "buy", "symbol": s, "notional_quote_units": n, "max_slippage_bps": MAX_SLIP})
                    building[s] = True
                    entry_seq[s] = state.seq
                    peak_value[s] = n
        else:
            val = state.value(s, h.qty)
            if s in peak_value and val > peak_value[s]:
                peak_value[s] = val
            # Exit conditions.
            stop_hit = val * 10000 < h.cost * (10000 - STOP_BPS)
            trail_hit = s in peak_value and val * 10000 < peak_value[s] * (10000 - TRAIL_BPS)
            eject_hit = r <= EJECT_R
            hold_hit = s in entry_seq and state.seq - entry_seq[s] >= MAX_HOLD
            if stop_hit or trail_hit or eject_hit or hold_hit:
                exiting[s] = True
                building.pop(s, None)
            if s in exiting:
                q = min(h.qty, qty_for(EXIT_SLICE, price))
                if q > 0:
                    orders.append({"side": "sell", "symbol": s, "qty": q, "max_slippage_bps": MAX_SLIP})
                    if q >= h.qty:
                        exiting.pop(s, None)
                        entry_seq.pop(s, None)
                        peak_value.pop(s, None)
            elif s in building:
                # Keep building while momentum and the long trend hold.
                room = state.weight_room(s)
                spent = sum(o.get("notional_quote_units", 0) for o in orders if o["side"] == "buy")
                n = min(SLICE, room, state.cash - spent)
                if r > BUILD_MIN and long_ok(s) and n >= 1_000_000:
                    orders.append({"side": "buy", "symbol": s, "notional_quote_units": n, "max_slippage_bps": MAX_SLIP})
                else:
                    building.pop(s, None)
    return orders


makefun_bars.run(on_batch)
