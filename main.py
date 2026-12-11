"""Breakout-retest + consolidation-breakout paper bot for make.fun's pumpfun-replay
(agent-fun/replay/v2).

The edge is structure, not speed: a fill lands two slots after the decision, so
chasing the first tick is already priced in. This bot waits for a level to prove
itself, then buys the return to it.

Entry sleeve R - retest-breakout (a coin is decided once, in its first minutes):
  - age 25..220 slots since its CreateEvent.
  - a base high H48: the highest price over the 48 slots before the last 6.
  - the coin spiked at least 3% above H48 inside the last 48 slots, then came
    back to hover around the level, inside [H48 * 0.97, H48 * 1.06] - the
    breakout is confirmed and the level is being retested, not chased.
  - last-20-slot net flow >= 0.3 SOL from >= 3 distinct non-creator buyers:
    the retest is being bought, not just touched.
  - price run-up 0.50x..2.00x over the create price, real SOL 0.3..40, the
    creator has not sold, no single non-creator sell over 25% of real SOL.
  - stake is flow-scaled: 0.045 SOL base, +0.005 SOL per 0.5 SOL of window net
    flow above the sleeve threshold, capped at 0.08 SOL.

Entry sleeve Y - opening-range breakout (the first minute of a launch):
  - age 6..40 slots. The opening range is the coin's price range over its
    first 12 slots; entry when the price breaks at least 2% above the
    opening-range high, with last-6-slot net flow >= 0.5 SOL from >= 4
    distinct non-creator buyers and run-up 1.02x..2.50x.
  - same creator / big-sell / real-reserve guards; flow-scaled stake with
    the 0.5 SOL threshold.

Entry sleeve B - breadth accumulation (sustained crowd buying, not one burst):
  - age 3..70 slots. Last-6-slot net flow >= 1.0 SOL from >= 6 distinct
    non-creator buyers, run-up 1.05x..1.80x: many wallets buying together over
    ~2.5 seconds, rather than a single 4-slot burst.
  - same creator / big-sell / real-reserve guards; flow-scaled stake with
    the 1.0 SOL threshold.

Entry sleeve C - consolidation-breakout (older coins that coiled, then broke out):
  - age 90..900 slots, price inside an 8% band for the 150 slots before the
    last 12, then breaking >= 2.5% above the band high.
  - last-30-slot net flow >= 0.5 SOL from >= 4 distinct buyers, run-up
    0.85x..1.90x, same creator / big-sell / real-reserve guards.
  - flat 0.05 SOL stake.

Trade order: protective exits first (hard stop, creator-sell, stale, drift,
max hold), then entries, then profit exits (take-profit, trailing) - stops
protect the capital, new setups take the order-cap priority over profit
takes, which need no cash. Entry candidates are ranked by their 20-slot net
flow, highest first (ties broken by mint, so the order is deterministic).

Exits (checked every batch against the position's mark price):
  - take-profit at +7% over cost; hard stop at -4% under cost; the trailing
    arm sits at the take-profit level (+7%, trail 3.5%): the sweep showed a
    sub-TP trailing exit destroys expectancy by cutting runners, so the
    take-profit is the operative profit exit and the trail never fires at
    these settings. Stale exit after 100 slots without a trade; drift exit
    after 240 slots below +4% (opportunity cost); max hold 720 slots,
    extended to 1440 while the position is up at least +35%; exit at once
    when the creator sells.

The bot speaks the harness line protocol on stdin/stdout: it answers the
hello with its seed, then one reply per batch (a list of orders, possibly
empty), echoing the batch's seq, and stops at done. Every decision is a pure
function of the batches: no clock, no environment reads, no unseeded
randomness; every iteration order is fixed (insertion order, or an explicit
sort with the mint as tie-break), so two runs on the same data produce the
same action log byte for byte.

Pure Python standard library. The vendor shim (vendor/makefun_bot.py) is the
kit's own SDK file, copied unchanged.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402  (after the sys.path line: -P leaves the script directory off sys.path)

LAMPORTS_PER_SOL = makefun_bot.LAMPORTS_PER_SOL
BPS = 10_000

PARAMS = {
    # --- retest-breakout entry (sleeve R) ---
    "retest_min_age": 25,
    "retest_max_age": 220,
    "retest_base_slots": 48,
    "retest_base_exclude": 6,
    "retest_spike_slots": 48,
    "retest_spike_bps": 10_300,
    "retest_band_lo_bps": 9_700,
    "retest_band_hi_bps": 10_600,
    "retest_flow_slots": 20,
    "retest_min_net_lamports": 300_000_000,
    "retest_min_buyers": 3,
    "retest_min_base_trades": 6,
    "retest_min_spike_trades": 3,
    "retest_runup_min_bps": 5_000,
    "retest_runup_max_bps": 20_000,
    "retest_min_rq_lamports": 300_000_000,
    "retest_max_rq_lamports": 40_000_000_000,
    "retest_max_big_sell_bps": 2_500,
    "retest_skip_dev_sold": True,
    "retest_max_stale_slots": 6,
    # --- opening-range breakout entry (sleeve Y) ---
    "y_min_age": 6,
    "y_max_age": 40,
    "y_open_slots": 12,
    "y_min_open_trades": 6,
    "y_break_bps": 10_200,
    "y_flow_slots": 6,
    "y_min_net_lamports": 500_000_000,
    "y_min_buyers": 4,
    "y_runup_min_bps": 10_200,
    "y_runup_max_bps": 25_000,
    # --- breadth accumulation entry (sleeve B) ---
    "b_min_age": 3,
    "b_max_age": 70,
    "b_flow_slots": 6,
    "b_min_net_lamports": 1_000_000_000,
    "b_min_buyers": 6,
    "b_runup_min_bps": 10_500,
    "b_runup_max_bps": 18_000,
    # --- consolidation-breakout entry (sleeve C) ---
    "cons_min_age": 90,
    "cons_max_age": 900,
    "cons_band_slots": 150,
    "cons_band_exclude": 12,
    "cons_min_band_trades": 15,
    "cons_max_band_bps": 10_800,
    "cons_break_bps": 10_250,
    "cons_flow_slots": 30,
    "cons_min_net_lamports": 500_000_000,
    "cons_min_buyers": 4,
    "cons_runup_min_bps": 8_500,
    "cons_runup_max_bps": 19_000,
    "cons_stake_lamports": 50_000_000,
    # --- sizing (lamports) ---
    "stake_base_lamports": 45_000_000,
    "stake_step_lamports": 5_000_000,
    "stake_step_net_lamports": 500_000_000,
    "stake_max_lamports": 80_000_000,
    "buy_slippage_bps": 500,
    # --- exits (bps over cost unless noted) ---
    "tp_bps": 700,
    "trail_arm_bps": 700,
    "trail_bps": 350,
    "sl_bps": 400,
    "max_hold_slots": 720,
    "max_hold_ext_slots": 1_440,
    "hold_up_bps": 3_500,
    "stale_slots": 100,
    "drift_slots": 240,
    "drift_up_bps": 400,
    "exit_on_dev_sell": True,
}

#: Curve fees the sell-value estimate charges (protocol 95 bps + creator 30 bps).
FEE_BPS = 125


def sell_value(tokens, vq, vt):
    """Lamports a sell of `tokens` against (vq, vt) would pay, after curve fees."""
    if tokens <= 0 or vt <= 0:
        return 0
    q = (tokens * vq) // (vt + tokens)
    return q - (q * FEE_BPS + BPS - 1) // BPS


def price_bps(vq, vt, vq0, vt0):
    """Current price over the create price, in bps (0 when unmeasurable)."""
    if vt <= 0 or vt0 <= 0 or vq0 <= 0:
        return 0
    return (vq * vt0 * BPS) // (vt * vq0)


class Coin:
    """A launch's tape, kept from the batches that carried its events."""

    __slots__ = (
        "mint", "create_slot", "creator", "vq0", "vt0", "trades", "buyers",
        "bought", "sold", "dev_sold", "big_sell_bps",
        "last_trade_slot", "recent", "prices", "y_decided", "b_decided", "retest_decided", "cons_decided",
        "done", "complete",
    )

    def __init__(self, mint, create_slot, creator, vq0, vt0):
        self.mint = mint
        self.create_slot = create_slot
        self.creator = creator
        self.vq0 = vq0
        self.vt0 = vt0
        self.trades = 0
        self.buyers = set()
        self.bought = 0
        self.sold = 0
        self.dev_sold = False
        self.big_sell_bps = 0
        self.last_trade_slot = create_slot
        self.recent = []  # (slot, is_buy, sol, user)
        self.prices = []  # (slot, price_bps) from each trade's post-trade reserves
        self.y_decided = False
        self.b_decided = False
        self.retest_decided = False
        self.cons_decided = False
        self.done = False
        self.complete = False


class Held:
    """Bookkeeping for one open position, fed by the batch's fills."""

    __slots__ = ("opened_slot", "tx_paid", "best", "dev_sold_at_open")

    def __init__(self, opened_slot, tx_paid, dev_sold_at_open):
        self.opened_slot = opened_slot
        self.tx_paid = tx_paid
        self.best = 0
        self.dev_sold_at_open = dev_sold_at_open


# --- run state (reset in on_hello so a fresh run starts clean) ---
coins = {}
active = {}  # coins still inside an entry window, insertion order
held = {}


def reset_run():
    coins.clear()
    active.clear()
    held.clear()


def on_hello(state):
    reset_run()


def read_events(batch):
    """Fold this batch's events into the tape (hello, batch, orders, slot)."""
    for e in batch["events"]:
        mint = e["mint"]
        if e["event"] == "CreateEvent":
            c = Coin(mint, e["slot"], e["creator"],
                     int(e["virtual_quote_reserves"]), int(e["virtual_token_reserves"]))
            coins[mint] = c
            active[mint] = c
        elif e["event"] == "TradeEvent":
            c = coins.get(mint)
            if c is None:
                continue
            sol = int(e["sol_amount"])
            c.trades += 1
            c.last_trade_slot = e["slot"]
            c.recent.append((e["slot"], bool(e["is_buy"]), sol, e["user"]))
            c.prices.append((e["slot"], price_bps(int(e["virtual_quote_reserves"]),
                                                  int(e["virtual_token_reserves"]),
                                                  c.vq0, c.vt0)))
            is_dev = e["user"] == c.creator
            if e["is_buy"]:
                c.bought += sol
                if not is_dev:
                    c.buyers.add(e["user"])
            elif is_dev:
                c.dev_sold = True
            else:
                c.sold += sol
                rq_before = int(e["real_quote_reserves"]) + sol
                if rq_before > 0:
                    bps = (sol * BPS) // rq_before
                    if bps > c.big_sell_bps:
                        c.big_sell_bps = bps
        else:  # CompleteEvent
            c = coins.get(mint)
            if c is not None:
                c.complete = True
                c.done = True
                active.pop(mint, None)


def window_flow(c, slot, window):
    """Net lamports bought minus sold, and distinct non-creator buyers, over the window.

    Pruning keeps the longest window any sleeve reads (200 slots), so a short
    window call never destroys the history a longer window still needs.
    """
    start = slot - 200
    drop = 0
    while drop < len(c.recent) and c.recent[drop][0] <= start:
        drop += 1
    if drop:
        del c.recent[:drop]
    floor = slot - window
    net = 0
    buyers = set()
    for s, is_buy, sol, user in c.recent:
        if s <= floor:
            continue
        if is_buy:
            net += sol
            if user != c.creator:
                buyers.add(user)
        else:
            net -= sol
    return net, len(buyers)


def prune_prices(c, slot):
    """Drop price points older than any sleeve reads (1000 slots)."""
    start = slot - 1000
    drop = 0
    while drop < len(c.prices) and c.prices[drop][0] <= start:
        drop += 1
    if drop:
        del c.prices[:drop]


def base_high(c, slot):
    """Highest price over the base window, and how many trades it holds.

    The base window is the `retest_base_slots` slots before the last
    `retest_base_exclude` slots: the level the breakout had to clear.
    """
    p = PARAMS
    lo = slot - p["retest_base_exclude"] - p["retest_base_slots"]
    hi = slot - p["retest_base_exclude"]
    high = 0
    n = 0
    for s, price in c.prices:
        if lo < s <= hi:
            n += 1
            if price > high:
                high = price
    return high, n


def spike_high(c, slot):
    """Highest price over the spike window, and how many trades it holds."""
    floor = slot - PARAMS["retest_spike_slots"]
    high = 0
    n = 0
    for s, price in c.prices:
        if s > floor:
            n += 1
            if price > high:
                high = price
    return high, n


def band_range(c, slot):
    """(low, high, n) of prices over the consolidation band window."""
    p = PARAMS
    lo = slot - p["cons_band_exclude"] - p["cons_band_slots"]
    hi = slot - p["cons_band_exclude"]
    low = 0
    high = 0
    n = 0
    for s, price in c.prices:
        if lo < s <= hi:
            n += 1
            if low == 0 or price < low:
                low = price
            if price > high:
                high = price
    return low, high, n


def runup_now(state, c):
    """Current price over the create price, in bps (0 when unmeasurable)."""
    curve = state.curves.get(c.mint)
    if curve is None:
        return 0
    return price_bps(curve.virtual_quote_reserves, curve.virtual_token_reserves,
                     c.vq0, c.vt0)


def guards_ok(state, c, max_big_sell_bps):
    """Creator / big-sell / real-reserve guards shared by all four sleeves."""
    p = PARAMS
    if p["retest_skip_dev_sold"] and c.dev_sold:
        return False
    if c.big_sell_bps > max_big_sell_bps:
        return False
    curve = state.curves.get(c.mint)
    if curve is None or curve.complete:
        return False
    rq = curve.real_quote_reserves
    if rq < p["retest_min_rq_lamports"] or rq > p["retest_max_rq_lamports"]:
        return False
    return True


def opening_range(c):
    """(low, high, n) of prices over the coin's first `y_open_slots` slots."""
    p = PARAMS
    hi = c.create_slot + p["y_open_slots"]
    low = 0
    high = 0
    n = 0
    for s, price in c.prices:
        if s > hi:
            break
        n += 1
        if low == 0 or price < low:
            low = price
        if price > high:
            high = price
    return low, high, n


def y_ok(state, c, slot):
    """True when a young coin breaks out of its opening range with buyers."""
    p = PARAMS
    if c.done or c.complete or c.y_decided:
        return False
    age = slot - c.create_slot
    if age < p["y_min_age"] or age > p["y_max_age"]:
        return False
    if slot - c.last_trade_slot > p["retest_max_stale_slots"]:
        return False
    prune_prices(c, slot)
    _low, high, n = opening_range(c)
    if n < p["y_min_open_trades"] or high <= 0:
        return False
    now = runup_now(state, c)
    if now * BPS < high * p["y_break_bps"]:
        return False
    if now < p["y_runup_min_bps"] or now > p["y_runup_max_bps"]:
        return False
    if not guards_ok(state, c, p["retest_max_big_sell_bps"]):
        return False
    net, buyers = window_flow(c, slot, p["y_flow_slots"])
    if net < p["y_min_net_lamports"] or buyers < p["y_min_buyers"]:
        return False
    return True


def b_ok(state, c, slot):
    """True when many distinct buyers accumulate a coin over 6 slots."""
    p = PARAMS
    if c.done or c.complete or c.b_decided:
        return False
    age = slot - c.create_slot
    if age < p["b_min_age"] or age > p["b_max_age"]:
        return False
    if slot - c.last_trade_slot > p["retest_max_stale_slots"]:
        return False
    now = runup_now(state, c)
    if now < p["b_runup_min_bps"] or now > p["b_runup_max_bps"]:
        return False
    if not guards_ok(state, c, p["retest_max_big_sell_bps"]):
        return False
    net, buyers = window_flow(c, slot, p["b_flow_slots"])
    if net < p["b_min_net_lamports"] or buyers < p["b_min_buyers"]:
        return False
    return True


def retest_ok(state, c, slot):
    """True when the coin broke out, pulled back to the level, and buyers step in."""
    p = PARAMS
    if c.done or c.complete or c.retest_decided:
        return False
    age = slot - c.create_slot
    if age < p["retest_min_age"] or age > p["retest_max_age"]:
        return False
    if slot - c.last_trade_slot > p["retest_max_stale_slots"]:
        return False
    prune_prices(c, slot)
    high, n_base = base_high(c, slot)
    if high <= 0 or n_base < p["retest_min_base_trades"]:
        return False
    spike, n_spike = spike_high(c, slot)
    if n_spike < p["retest_min_spike_trades"]:
        return False
    if spike * BPS < high * p["retest_spike_bps"]:
        return False
    now = runup_now(state, c)
    if now * BPS < high * p["retest_band_lo_bps"] or now * BPS > high * p["retest_band_hi_bps"]:
        return False
    if now < p["retest_runup_min_bps"] or now > p["retest_runup_max_bps"]:
        return False
    if not guards_ok(state, c, p["retest_max_big_sell_bps"]):
        return False
    net, buyers = window_flow(c, slot, p["retest_flow_slots"])
    if net < p["retest_min_net_lamports"] or buyers < p["retest_min_buyers"]:
        return False
    return True


def cons_ok(state, c, slot):
    """True when a coiled coin breaks out of its band with fresh buyers."""
    p = PARAMS
    if c.done or c.complete or c.cons_decided:
        return False
    age = slot - c.create_slot
    if age < p["cons_min_age"] or age > p["cons_max_age"]:
        return False
    if slot - c.last_trade_slot > p["retest_max_stale_slots"]:
        return False
    prune_prices(c, slot)
    low, high, n = band_range(c, slot)
    if n < p["cons_min_band_trades"] or low <= 0 or high <= 0:
        return False
    if high * BPS > low * p["cons_max_band_bps"]:
        return False
    now = runup_now(state, c)
    if now * BPS < high * p["cons_break_bps"]:
        return False
    if now < p["cons_runup_min_bps"] or now > p["cons_runup_max_bps"]:
        return False
    if not guards_ok(state, c, p["retest_max_big_sell_bps"]):
        return False
    net, buyers = window_flow(c, slot, p["cons_flow_slots"])
    if net < p["cons_min_net_lamports"] or buyers < p["cons_min_buyers"]:
        return False
    return True


def flow_stake(net, threshold):
    """Flow-scaled stake for a qualifying setup (lamports)."""
    p = PARAMS
    steps = 0
    if net > threshold:
        steps = (net - threshold) // p["stake_step_net_lamports"]
    stake = p["stake_base_lamports"] + steps * p["stake_step_lamports"]
    return min(stake, p["stake_max_lamports"])


def has_pending(state, mint, side):
    for p in state.pending.values():
        if p.order["mint"] == mint and p.order["side"] == side:
            return True
    return False


def ordered_this_batch(orders, mint, side):
    """True when this batch's reply already carries that order for the mint."""
    for o in orders:
        if o["mint"] == mint and o["side"] == side:
            return True
    return False


def process_fills(state, batch):
    """Update held positions from this batch's fills (orders the harness reports)."""
    for f in batch["fills"]:
        mint = f["mint"]
        if f["client_id"].startswith("_"):
            held.pop(mint, None)
            continue
        if f["status"] == "filled" and f["side"] == "buy" and mint not in held:
            c = coins.get(mint)
            held[mint] = Held(f["slot"], int(f["tx_fee_lamports"]),
                              c.dev_sold if c is not None else False)
        elif f["status"] != "rejected":
            h = held.get(mint)
            if h is not None:
                h.tx_paid += int(f["tx_fee_lamports"])
    for mint in list(held):
        if (mint not in state.positions and not has_pending(state, mint, "sell")
                and not has_pending(state, mint, "buy")):
            held.pop(mint, None)


def mark_price(state, batch, mint):
    """Latest (vq, vt) for a mint: the batch's marks first, the curve table next."""
    for m in batch["marks"]:
        if m["mint"] == mint:
            return int(m["virtual_quote_reserves"]), int(m["virtual_token_reserves"])
    curve = state.curves.get(mint)
    if curve is None:
        return None
    return curve.virtual_quote_reserves, curve.virtual_token_reserves


def position_value(state, batch, mint, pos):
    """(value, basis, held) for a position: liquidation value net of the sell tx fee."""
    h = held.get(mint)
    c = coins.get(mint)
    if h is None:
        h = Held(state.slot, state.tx_fee_lamports(),
                 c.dev_sold if c is not None else False)
        held[mint] = h
    mk = mark_price(state, batch, mint)
    if mk is None:
        return None
    vq, vt = mk
    value = sell_value(pos.token_amount, vq, vt) - state.tx_fee_lamports()
    basis = pos.cost_lamports + h.tx_paid
    return value, basis, h


def decide_stops(state, batch, orders, cap):
    """Protective exits: hard stop, creator-sell, stale, drift, max hold."""
    p = PARAMS
    for mint, pos in list(state.positions.items()):
        if len(orders) >= cap:
            break
        if has_pending(state, mint, "sell") or ordered_this_batch(orders, mint, "sell"):
            continue
        got = position_value(state, batch, mint, pos)
        if got is None:
            continue
        value, basis, h = got
        if value > h.best:
            h.best = value
        exit_now = False
        if basis > 0 and value * BPS <= basis * (BPS - p["sl_bps"]):
            exit_now = True
        c = coins.get(mint)
        hold = p["max_hold_slots"]
        if basis > 0 and h.best * BPS >= basis * (BPS + p["hold_up_bps"]):
            hold = p["max_hold_ext_slots"]
        if state.slot - h.opened_slot >= hold:
            exit_now = True
        if c is not None:
            if p["exit_on_dev_sell"] and c.dev_sold and not h.dev_sold_at_open:
                exit_now = True
            if state.slot - c.last_trade_slot >= p["stale_slots"]:
                exit_now = True
            if (state.slot - h.opened_slot >= p["drift_slots"] and basis > 0
                    and h.best * BPS < basis * (BPS + p["drift_up_bps"])):
                exit_now = True
        if not exit_now:
            continue
        orders.append({"side": "sell", "mint": mint, "token_amount": pos.token_amount,
                       "max_slippage_bps": 10_000})
        if c is not None:
            c.done = True


def decide_takes(state, batch, orders, cap):
    """Profit exits: take-profit and trailing stop, checked after entries."""
    p = PARAMS
    for mint, pos in list(state.positions.items()):
        if len(orders) >= cap:
            break
        if has_pending(state, mint, "sell") or ordered_this_batch(orders, mint, "sell"):
            continue
        got = position_value(state, batch, mint, pos)
        if got is None:
            continue
        value, basis, h = got
        if value > h.best:
            h.best = value
        exit_now = False
        if basis > 0:
            if value * BPS >= basis * (BPS + p["tp_bps"]):
                exit_now = True
            if (h.best * BPS >= basis * (BPS + p["trail_arm_bps"])
                    and value * BPS <= h.best * (BPS - p["trail_bps"])):
                exit_now = True
        if not exit_now:
            continue
        orders.append({"side": "sell", "mint": mint, "token_amount": pos.token_amount,
                       "max_slippage_bps": 10_000})
        c = coins.get(mint)
        if c is not None:
            c.done = True


def decide_entries(state, batch, orders, cap):
    """First buys for coins whose tape qualifies under one of the four sleeves.

    Candidates are ranked by 20-slot net flow, highest first, so the
    strongest setup takes the open slot and the cash.
    """
    p = PARAMS
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports() - tx * len(orders)
    open_slots = state.hello["caps"]["max_open_positions"] - state.committed_position_count()
    slot = state.slot
    # Age out coins that left every entry window.
    keep_age = max(p["y_max_age"], p["b_max_age"],
                   p["retest_max_age"], p["cons_max_age"])
    for mint in list(active):
        c = active[mint]
        if c.done or c.complete or slot - c.create_slot > keep_age:
            active.pop(mint, None)
            continue
    ranked = []
    for mint, c in active.items():
        if c.y_decided and c.b_decided and c.retest_decided and c.cons_decided:
            continue
        if mint in state.positions or has_pending(state, mint, "buy"):
            continue
        # Neither sleeve can pass without a trade in the last 6 slots.
        if slot - c.last_trade_slot > 6:
            continue
        net, _buyers = window_flow(c, slot, p["retest_flow_slots"])
        ranked.append((-net, mint))
    ranked.sort()
    for _neg_net, mint in ranked:
        if len(orders) >= cap:
            break
        if open_slots <= 0:
            break
        c = active.get(mint)
        if c is None or c.done or c.complete:
            continue
        if mint in state.positions or has_pending(state, mint, "buy") \
                or ordered_this_batch(orders, mint, "buy"):
            continue
        want = None
        if not c.y_decided and y_ok(state, c, slot):
            net, _buyers = window_flow(c, slot, p["y_flow_slots"])
            want = flow_stake(net, p["y_min_net_lamports"])
            c.y_decided = True
        elif not c.b_decided and b_ok(state, c, slot):
            net, _buyers = window_flow(c, slot, p["b_flow_slots"])
            want = flow_stake(net, p["b_min_net_lamports"])
            c.b_decided = True
        elif not c.retest_decided and retest_ok(state, c, slot):
            net, _buyers = window_flow(c, slot, p["retest_flow_slots"])
            want = flow_stake(net, p["retest_min_net_lamports"])
            c.retest_decided = True
        elif not c.cons_decided and cons_ok(state, c, slot):
            want = p["cons_stake_lamports"]
            c.cons_decided = True
        else:
            if not c.y_decided and slot - c.create_slot > p["y_max_age"]:
                c.y_decided = True
            if not c.b_decided and slot - c.create_slot > p["b_max_age"]:
                c.b_decided = True
            if not c.retest_decided and slot - c.create_slot > p["retest_max_age"]:
                c.retest_decided = True
            if not c.cons_decided and slot - c.create_slot > p["cons_max_age"]:
                c.cons_decided = True
            continue
        max_buy = state.max_buy_lamports(mint)
        amount = min(want, max_buy)
        if amount < 5_000_000 or free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": p["buy_slippage_bps"]})
        free -= amount + tx
        open_slots -= 1
        c.y_decided = True
        c.b_decided = True
        c.retest_decided = True
        c.cons_decided = True
        active.pop(mint, None)


def on_batch(state, batch):
    """One reply per batch: protective exits, then ranked first buys, then profit exits."""
    read_events(batch)
    process_fills(state, batch)
    cap = state.hello["caps"]["max_orders_per_batch"]
    orders = []
    decide_stops(state, batch, orders, cap)
    decide_entries(state, batch, orders, cap)
    decide_takes(state, batch, orders, cap)
    return orders


def on_done(state, done):
    cash = int(done["account"]["cash_lamports"])
    sys.stderr.write(
        "done: batches=%d cash=%.4f SOL positions=%d\n"
        % (state.seq, cash / LAMPORTS_PER_SOL, len(state.positions)))


if __name__ == "__main__":
    makefun_bot.run(on_batch, on_hello=on_hello, on_done=on_done)
