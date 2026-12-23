"""One deterministic gate between a strategy's opinion and any order.

Nothing in this file is probabilistic: no model, no clock, no network, no randomness, no
iteration over an unordered set. Given the same order and the same account state,
check_order() returns the same verdict every time. Strategies may guess. This file may not.

Two rules shape the design.

1. Every limit is an entry limit. An exit is checked only for structure: a position may be
   sold, and only as much as is held. A gate that can refuse to close a losing position has
   turned a risk limit into a larger risk.
2. A refusal is a result, not an exception. The verdict carries a code and the numbers for
   every limit that was broken, so the engine can record why an order did not happen instead
   of dropping it.

Boundary convention: caps allow exactly at the limit and refuse above it (a 10 USDT position
cap permits 10 USDT). Halts fire at the limit and refuse from there on (a 2 USDT daily loss
limit stops trading once 2 USDT is lost). Both conventions are tested.

Every number below carries its source: OWNER (the owner set it), DERIVED (computed from an
owner number), EXCHANGE (a venue rule), or ARBITRARY (chosen here with no fit behind it, and
reported as arbitrary so it is never mistaken for a measured value).
"""

import math
from dataclasses import dataclass

EPS = 1e-9

LIMITS = {
    # The running book, from 23 Dec 2026: one strategy, the whole account, 9 USDT positions.
    "start_capital_usdt": 30.0,
    "book_per_strategy_usdt": 30.0,
    "max_position_usdt": 9.0,
    "max_total_exposure_usdt": 30.0,
    "max_open_positions": 1,
    "max_daily_loss_usdt": 6.0,
    "max_strategy_drawdown_pct": 20.0,
    "min_notional_usdt": 5.0,
    "fee_per_side": 0.001,
    "slippage_per_side": 0.0005,
}

# The comparison configuration the research records were produced with: three books of 10, two
# positions at a time. It is kept so every number in windows.json, controls.json, horizons.json
# and sizing.json stays reproducible after the running book changed. Nothing live uses it.
LIMITS_RESEARCH = dict(LIMITS,
                       book_per_strategy_usdt=10.0,
                       max_position_usdt=10.0,
                       max_total_exposure_usdt=20.0,
                       max_open_positions=2,
                       max_daily_loss_usdt=2.0)

LIMIT_SOURCE = {
    "start_capital_usdt": ("OWNER", "the whole demo account is 30 USDT, stated 25 Nov 2026"),
    "book_per_strategy_usdt": ("OWNER", "one strategy at a time runs the whole 30 USDT account, 23 Dec 2026"),
    "max_position_usdt": ("DERIVED", "30 percent of the book: the sizing record chose 9 over 15 because the drawdown leaves 11.35 of the 20 points unused"),
    "max_total_exposure_usdt": ("DERIVED", "the whole account, so the book can never be levered"),
    "max_open_positions": ("DERIVED", "one book, one position"),
    "max_daily_loss_usdt": ("DERIVED", "a fifth of capital, the same share as before"),
    "max_strategy_drawdown_pct": ("OWNER", "20 percent max strategy drawdown, stated 25 Nov 2026"),
    "min_notional_usdt": ("EXCHANGE", "venue minimum order notional for the spot pair"),
    "fee_per_side": ("MEASURED", "0.1 percent per side measured on the demo account, 27 Nov 2026"),
    "slippage_per_side": ("ARBITRARY", "5 basis points per side, reported as a sensitivity, not fitted"),
}


@dataclass(frozen=True)
class Order:
    """What a strategy asks for. It has no power on its own; the gate decides."""

    strategy: str
    symbol: str
    side: str  # "buy" or "sell"
    qty: float
    price: float
    kind: str  # "entry" or "exit"


@dataclass(frozen=True)
class Position:
    strategy: str
    symbol: str
    qty: float
    entry_price: float
    notional: float


@dataclass(frozen=True)
class AccountState:
    """Everything the gate is allowed to look at. Built by the engine, never by a strategy."""

    book_cash: dict  # strategy -> cash in its own paper book (USDT)
    book_equity: dict  # strategy -> cash plus mark value of its open position
    book_peak_equity: dict  # strategy -> highest equity that book has reached
    equity: float  # account equity now
    day_start_equity: float  # account equity at the start of the UTC day
    positions: tuple  # open Position objects across all strategies


@dataclass(frozen=True)
class Violation:
    code: str
    detail: str


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    violations: tuple

    @property
    def codes(self):
        return tuple(v.code for v in self.violations)

    def why(self):
        return "; ".join("%s: %s" % (v.code, v.detail) for v in self.violations)


def drawdown_pct(equity, peak):
    """Drawdown from the highest equity a book has reached, in percent. Zero when flat or up."""
    if peak is None or peak <= 0:
        return 0.0
    dd = (peak - equity) / peak * 100.0
    return dd if dd > 0 else 0.0


def _finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _verdict(violations):
    ordered = tuple(sorted(violations, key=lambda v: (v.code, v.detail)))
    return Verdict(allowed=not ordered, violations=ordered)


def check_order(order, state, limits=None):
    """The gate. Returns a Verdict; never raises on a bad order, never mutates anything."""
    L = limits or LIMITS
    v = []

    # Structural checks: every order, entry or exit.
    if not isinstance(order.strategy, str) or not order.strategy:
        v.append(Violation("R_STRATEGY", "order has no strategy name"))
    if order.side not in ("buy", "sell"):
        v.append(Violation("R_SIDE", "side %r is not buy or sell" % (order.side,)))
    if order.kind not in ("entry", "exit"):
        v.append(Violation("R_KIND", "kind %r is not entry or exit" % (order.kind,)))
    qty_ok = _finite(order.qty) and order.qty > 0
    price_ok = _finite(order.price) and order.price > 0
    if not qty_ok:
        v.append(Violation("R_QTY", "quantity %r is not a positive finite number" % (order.qty,)))
    if not price_ok:
        v.append(Violation("R_PRICE", "price %r is not a positive finite number" % (order.price,)))

    positions = tuple(state.positions)
    held = sum(p.qty for p in positions if p.strategy == order.strategy and p.symbol == order.symbol)
    notional = order.qty * order.price if (qty_ok and price_ok) else None

    if order.kind == "exit":
        # Exits are never blocked by a loss, drawdown or count limit. Structure only.
        if order.side != "sell":
            v.append(Violation("R_SIDE", "an exit must be a sell"))
        if held <= EPS:
            v.append(Violation("R_NOT_HELD", "no open %s position for %s to exit"
                               % (order.symbol, order.strategy)))
        elif notional is not None and order.qty > held + EPS:
            v.append(Violation("R_EXIT_QTY", "exit of %.8f %s exceeds the %.8f held"
                               % (order.qty, order.symbol, held)))
        return _verdict(v)

    if order.kind != "entry":
        return _verdict(v)

    if order.side != "buy":
        v.append(Violation("R_NO_SHORT", "an entry must be a buy; short selling is not available"))

    if order.strategy not in state.book_cash:
        v.append(Violation("R_UNKNOWN_STRATEGY", "no paper book for strategy %r" % (order.strategy,)))
        return _verdict(v)

    cash = state.book_cash[order.strategy]
    if held > EPS:
        v.append(Violation("R_DUPLICATE", "%s already holds %.8f %s"
                           % (order.strategy, held, order.symbol)))
    if notional is None:
        return _verdict(v)

    if notional < L["min_notional_usdt"] - EPS:
        v.append(Violation("R_MIN_NOTIONAL", "notional %.4f is below the venue minimum %.2f"
                           % (notional, L["min_notional_usdt"])))
    if notional > L["max_position_usdt"] + EPS:
        v.append(Violation("R_POSITION_CAP", "notional %.4f is above the %.2f position cap"
                           % (notional, L["max_position_usdt"])))
    if notional > cash + EPS:
        v.append(Violation("R_CASH", "notional %.4f is more than the %.4f cash in the book"
                           % (notional, cash)))
    exposure = sum(p.notional for p in positions)
    if exposure + notional > L["max_total_exposure_usdt"] + EPS:
        v.append(Violation("R_EXPOSURE", "exposure %.4f plus %.4f is above the %.2f account cap"
                           % (exposure, notional, L["max_total_exposure_usdt"])))
    if len(positions) >= L["max_open_positions"]:
        v.append(Violation("R_OPEN_COUNT", "%d positions already open, limit %d"
                           % (len(positions), L["max_open_positions"])))
    loss_today = state.day_start_equity - state.equity
    if loss_today >= L["max_daily_loss_usdt"] - EPS:
        v.append(Violation("R_DAILY_LOSS", "loss today %.4f has reached the %.2f daily stop"
                           % (loss_today, L["max_daily_loss_usdt"])))
    peak = state.book_peak_equity.get(order.strategy)
    equity = state.book_equity.get(order.strategy, cash)
    dd = drawdown_pct(equity, peak)
    if dd >= L["max_strategy_drawdown_pct"] - EPS:
        v.append(Violation("R_STRATEGY_DRAWDOWN", "%s drawdown %.2f%% has reached the %.1f%% halt"
                           % (order.strategy, dd, L["max_strategy_drawdown_pct"])))
    return _verdict(v)


def describe_limits(limits=None):
    """The limits with their sources, for the design page and the report."""
    L = limits or LIMITS
    return [{"limit": k, "value": L[k], "source": LIMIT_SOURCE.get(k, ("UNKNOWN", ""))[0],
             "note": LIMIT_SOURCE.get(k, ("UNKNOWN", ""))[1]} for k in sorted(L)]
