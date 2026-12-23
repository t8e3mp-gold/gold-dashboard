"""The backtest engine: closed candles in, decisions and a record out.

Deterministic and offline: no network, no clock, no randomness, no model. A run over the same
candles with the same strategies produces byte-identical output, and a test proves it.

What the engine owns, because a strategy must never be trusted with it: sizing, fees, fills,
stops, bookkeeping, the call to the risk gate, and the record. A strategy is a pure function
over closed candles. It cannot see the future, it cannot place anything, and it cannot skip its
own stop: it returns a decision and the engine decides what that is allowed to become.

Three strategies share one paper account. Each has its own book of 10 USDT, so its profit and
loss are its own, and one gate sits above all three, so exposure and the daily loss stop are
enforced across the account rather than per strategy.

Shadow mode. The 20 percent drawdown halt is permanent on the book: a halted strategy holds no
position and its equity is frozen. But it keeps being evaluated on every closed candle, and what
it would have done is recorded as a shadow trade: same entry, same exit, same fees, same stop,
on a separate shadow book that never touches equity, exposure, open positions or the drawdown
calculation. Shadow results are not money and the record says so in both sections. The reason is
that a rule which cannot survive its own book still has something to teach, and a sample that
stops at the halt can never reach a thousand trades.
"""

import hashlib
from datetime import datetime, timezone

import risk_gate as G


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def r(x, nd=6):
    """Rounded, with negative zero normalised away, so two identical runs compare equal."""
    v = round(float(x), nd)
    return 0.0 if v == 0 else v


class Bars:
    """A read-only window onto the candles up to the current one.

    A strategy indexes it like a list (`bars[-1]`, `bars[-20:]`) but the engine does not copy
    the series for every candle, so a run stays linear instead of quadratic.
    """

    __slots__ = ("_candles", "_n")

    def __init__(self, candles, n):
        self._candles = candles
        self._n = n

    def __len__(self):
        return self._n

    def __getitem__(self, k):
        if isinstance(k, slice):
            start, stop, step = k.indices(self._n)
            return [self._candles[j] for j in range(start, stop, step)]
        if k < 0:
            k += self._n
        if k < 0 or k >= self._n:
            raise IndexError(k)
        return self._candles[k]

    def __iter__(self):
        for j in range(self._n):
            yield self._candles[j]


class Decision:
    """What a strategy wants, and why. The engine turns it into an order, or does not."""

    __slots__ = ("action", "reason", "stop_pct", "max_hold_bars")

    def __init__(self, action, reason, stop_pct=0.0, max_hold_bars=0):
        if action not in ("enter", "exit", "hold"):
            raise ValueError("action must be enter, exit or hold")
        self.action = action
        self.reason = reason
        self.stop_pct = float(stop_pct)
        self.max_hold_bars = int(max_hold_bars)

    def __repr__(self):
        return "Decision(%s, %r)" % (self.action, self.reason)


class OpenPosition:
    __slots__ = ("strategy", "symbol", "qty", "entry_price", "entry_fee", "entry_ts",
                 "entry_reason", "stop_price", "max_hold_bars", "bars_held", "entry_index")

    def __init__(self, strategy, symbol, qty, entry_price, entry_fee, entry_ts, entry_reason,
                 stop_price, max_hold_bars, entry_index):
        self.strategy = strategy
        self.symbol = symbol
        self.qty = qty
        self.entry_price = entry_price
        self.entry_fee = entry_fee
        self.entry_ts = entry_ts
        self.entry_reason = entry_reason
        self.stop_price = stop_price
        self.max_hold_bars = max_hold_bars
        self.bars_held = 0
        self.entry_index = entry_index

    @property
    def notional(self):
        return self.qty * self.entry_price


class Engine:
    def __init__(self, strategies, limits=None, symbol="XAUTUSDT", split_pct=0.6, shadow=True,
                 min_hold_bars=0):
        self.strategies = list(strategies)
        if not self.strategies:
            raise ValueError("no strategies")
        self.limits = dict(limits or G.LIMITS)
        self.symbol = symbol
        self.split_pct = split_pct
        self.shadow = shadow
        self.min_hold_bars = int(min_hold_bars)

    # ---- state -------------------------------------------------------------------
    def _state(self, cash, positions, peak, day_start, mark):
        ids = sorted(cash)
        book_cash = {sid: cash[sid] for sid in ids}
        book_equity = {}
        held = []
        for sid in ids:
            p = positions.get(sid)
            book_equity[sid] = cash[sid] + (p.qty * mark if p else 0.0)
            if p:
                held.append(G.Position(strategy=p.strategy, symbol=p.symbol, qty=p.qty,
                                       entry_price=p.entry_price, notional=p.notional))
        return G.AccountState(book_cash=book_cash, book_equity=book_equity,
                              book_peak_equity={sid: peak[sid] for sid in ids},
                              equity=sum(book_equity.values()), day_start_equity=day_start,
                              positions=tuple(held))

    def _size(self, cash, price):
        """Fixed notional, not a fit: the smaller of the position cap and the book's cash,
        less the entry fee so the fee can always be paid."""
        room = cash / (1.0 + self.limits["fee_per_side"])
        notional = min(self.limits["max_position_usdt"], room)
        return notional / price if price > 0 else 0.0

    # ---- the run -----------------------------------------------------------------
    def run(self, candles, full_log=None):
        L = self.limits
        fee_rate, slip = L["fee_per_side"], L["slippage_per_side"]
        ids = [s.id for s in self.strategies]
        by_id = {s.id: s for s in self.strategies}
        book = L["book_per_strategy_usdt"]
        cash = {sid: book for sid in ids}
        peak = dict(cash)
        positions = {}
        trades = {sid: [] for sid in ids}
        neutral = {sid: {} for sid in ids}
        refusals = []
        events = []
        curve = {sid: [] for sid in ids}
        halted = {sid: None for sid in ids}

        # The shadow book: a separate account per strategy that starts when the strategy is
        # halted. Nothing below ever reads from it to price the real book.
        sh_cash = {sid: book for sid in ids}
        sh_pos = {}
        sh_trades = {sid: [] for sid in ids}
        sh_counts = {sid: {} for sid in ids}
        sh_curve = {sid: [] for sid in ids}

        exposure_peak = 0.0
        day_start = book * len(ids)
        cur_day = None
        pending = {}
        sh_pending = {}
        start_equity = book * len(ids)
        n = len(candles)
        split_i = int(n * self.split_pct)
        digest = hashlib.sha256()

        for i in range(n):
            ts, o, h, l, c, v = candles[i]
            day = iso(ts)[:10]
            if day != cur_day:
                cur_day = day
                day_start = sum(cash.values()) + sum(p.qty * o for p in positions.values())

            # 1. Actions decided at the previous close fill at this open: real first, then shadow.
            for sid in ids:
                act = pending.pop(sid, None)
                if act is None:
                    continue
                kind, dec = act
                if kind == "entry":
                    price = o * (1 + slip)
                    qty = self._size(cash[sid], price)
                    order = G.Order(sid, self.symbol, "buy", qty, price, "entry")
                    st = self._state(cash, positions, peak, day_start, o)
                    verdict = G.check_order(order, st, self.limits)
                    if verdict.allowed:
                        notional = qty * price
                        f = notional * fee_rate
                        cash[sid] -= notional + f
                        positions[sid] = OpenPosition(sid, self.symbol, qty, price, f, ts, dec.reason,
                                                       price * (1 - dec.stop_pct), dec.max_hold_bars, i)
                        events.append({"kind": "fill", "ts": iso(ts), "strategy": sid,
                                       "action": "entry", "reason": dec.reason,
                                       "price": r(price, 8), "qty": r(qty, 8),
                                       "notional": r(notional), "fee": r(f)})
                    else:
                        ev = self._refusal("entry", iso(ts), sid, order, verdict, st)
                        refusals.append(ev)
                        events.append(ev)
                        if "R_STRATEGY_DRAWDOWN" in verdict.codes and halted[sid] is None:
                            halted[sid] = iso(ts)
                            events.append({"kind": "halt", "ts": iso(ts), "strategy": sid,
                                           "reason": "strategy_drawdown", "codes": list(verdict.codes),
                                           "why": verdict.why(),
                                           "shadow_from": iso(ts)})
                elif kind == "exit" and sid in positions:
                    p = positions[sid]
                    price = o * (1 - slip)
                    order = G.Order(sid, self.symbol, "sell", p.qty, price, "exit")
                    st = self._state(cash, positions, peak, day_start, o)
                    verdict = G.check_order(order, st, self.limits)
                    if verdict.allowed:
                        events.append(self._close(cash, positions, trades, sid, price, ts, dec.reason, "signal", fee_rate))
                    else:
                        ev = self._refusal("exit", iso(ts), sid, order, verdict, st)
                        refusals.append(ev)
                        events.append(ev)

            for sid in ids:
                act = sh_pending.pop(sid, None)
                if act is None:
                    continue
                kind, dec = act
                if kind == "entry":
                    price = o * (1 + slip)
                    qty = self._size(sh_cash[sid], price)
                    notional = qty * price
                    f = notional * fee_rate
                    # The epsilon is for float rounding only: sizing already leaves exactly
                    # the fee, so an exact comparison would refuse every shadow entry.
                    if qty > 0 and sh_cash[sid] + 1e-9 >= notional + f:
                        sh_cash[sid] -= notional + f
                        sh_pos[sid] = OpenPosition(sid, self.symbol, qty, price, f, ts, dec.reason,
                                                   price * (1 - dec.stop_pct), dec.max_hold_bars, i)
                elif kind == "exit" and sid in sh_pos:
                    events.append(self._close(sh_cash, sh_pos, sh_trades, sid, o * (1 - slip), ts,
                                              dec.reason, "signal", fee_rate,
                                              shadow_reason="strategy_halted", halted_on=halted[sid]))

            # 2. Stops are the engine's, not the strategy's. Checked on the candle itself,
            #    worst case first: a gap below the stop fills at the open, not at the stop.
            for sid in sorted(positions):
                p = positions[sid]
                if p.stop_price > 0 and o <= p.stop_price:
                    events.append(self._close(cash, positions, trades, sid, o * (1 - slip), ts, "stop_gap", "stop", fee_rate))
                elif p.stop_price > 0 and l <= p.stop_price:
                    events.append(self._close(cash, positions, trades, sid, p.stop_price * (1 - slip), ts, "stop", "stop", fee_rate))
                elif p.max_hold_bars and p.bars_held >= p.max_hold_bars:
                    events.append(self._close(cash, positions, trades, sid, c * (1 - slip), ts, "time_stop", "time", fee_rate))

            for sid in sorted(sh_pos):
                p = sh_pos[sid]
                if p.stop_price > 0 and o <= p.stop_price:
                    events.append(self._close(sh_cash, sh_pos, sh_trades, sid, o * (1 - slip), ts, "stop_gap", "stop", fee_rate, shadow_reason="strategy_halted", halted_on=halted[sid]))
                elif p.stop_price > 0 and l <= p.stop_price:
                    events.append(self._close(sh_cash, sh_pos, sh_trades, sid, p.stop_price * (1 - slip), ts, "stop", "stop", fee_rate, shadow_reason="strategy_halted", halted_on=halted[sid]))
                elif p.max_hold_bars and p.bars_held >= p.max_hold_bars:
                    events.append(self._close(sh_cash, sh_pos, sh_trades, sid, c * (1 - slip), ts, "time_stop", "time", fee_rate, shadow_reason="strategy_halted", halted_on=halted[sid]))

            # 3. Marks, peaks, exposure. The shadow book is marked for its own record only.
            for sid in ids:
                p = positions.get(sid)
                eq = cash[sid] + (p.qty * c if p else 0.0)
                if eq > peak[sid]:
                    peak[sid] = eq
                curve[sid].append((ts, r(eq)))
                digest.update(("%s|%d|%.6f;" % (sid, ts, eq)).encode("ascii"))
                sp = sh_pos.get(sid)
                sh_curve[sid].append((ts, r(sh_cash[sid] + (sp.qty * c if sp else 0.0))))
            exposure = sum(p.qty * c for p in positions.values())
            if exposure > exposure_peak:
                exposure_peak = exposure

            # 4. Decide for the next candle, using only candles up to and including this one.
            if i < n - 1:
                bars = Bars(candles, i + 1)
                for sid in ids:
                    s = by_id[sid]
                    if i < getattr(s, "warmup", 0):
                        self._count(neutral[sid], "warmup")
                        self._log(full_log, ts, sid, "hold", "warmup")
                        continue
                    if self.shadow and halted[sid] is not None:
                        self._shadow_decide(sid, s, bars, ts, sh_pos, sh_pending, sh_counts, full_log)
                        continue
                    dec = s.decide(bars, sid in positions)
                    if dec.action == "hold":
                        self._count(neutral[sid], dec.reason)
                        self._log(full_log, ts, sid, "hold", dec.reason)
                    elif dec.action == "enter":
                        if sid in positions:
                            self._count(neutral[sid], "already_in_position")
                            self._log(full_log, ts, sid, "hold", "already_in_position")
                        else:
                            pending[sid] = ("entry", dec)
                            self._log(full_log, ts, sid, "enter_queued", dec.reason)
                    elif dec.action == "exit":
                        if sid not in positions:
                            self._count(neutral[sid], "no_position_to_exit")
                            self._log(full_log, ts, sid, "hold", "no_position_to_exit")
                        elif positions[sid].bars_held < self.min_hold_bars:
                            # A control setting, not a strategy rule: hold at least this long
                            # before the exit signal is allowed to act. Stops still apply.
                            self._count(neutral[sid], "min_hold_not_met")
                            self._log(full_log, ts, sid, "hold", "min_hold_not_met")
                        else:
                            pending[sid] = ("exit", dec)
                            self._log(full_log, ts, sid, "exit_queued", dec.reason)

            # 5. Bars held advance after the stop check, so a position cannot time-stop on
            #    the candle it opened.
            for sid in positions:
                positions[sid].bars_held += 1
            for sid in sh_pos:
                sh_pos[sid].bars_held += 1

        end_equity = sum(cash.values()) + sum(p.qty * candles[-1][4] for p in positions.values())
        return self._document(candles, split_i, start_equity, end_equity, cash, positions,
                              trades, neutral, refusals, events, curve, exposure_peak,
                              halted, sh_cash, sh_pos, sh_trades, sh_counts, sh_curve,
                              digest.hexdigest()[:16])

    # ---- shadow ------------------------------------------------------------------
    def _shadow_decide(self, sid, s, bars, ts, sh_pos, sh_pending, sh_counts, full_log):
        """After a halt: score the signal, never place it on the book."""
        dec = s.decide(bars, sid in sh_pos)
        if dec.action == "hold":
            self._count(sh_counts[sid], dec.reason)
            self._log(full_log, ts, sid, "shadow_hold", dec.reason)
        elif dec.action == "enter":
            if sid in sh_pos:
                self._count(sh_counts[sid], "already_in_position")
                self._log(full_log, ts, sid, "shadow_hold", "already_in_position")
            else:
                sh_pending[sid] = ("entry", dec)
                self._log(full_log, ts, sid, "shadow_enter_queued", dec.reason)
        elif dec.action == "exit":
            if sid not in sh_pos:
                self._count(sh_counts[sid], "no_position_to_exit")
                self._log(full_log, ts, sid, "shadow_hold", "no_position_to_exit")
            elif sh_pos[sid].bars_held < self.min_hold_bars:
                self._count(sh_counts[sid], "min_hold_not_met")
                self._log(full_log, ts, sid, "shadow_hold", "min_hold_not_met")
            else:
                sh_pending[sid] = ("exit", dec)
                self._log(full_log, ts, sid, "shadow_exit_queued", dec.reason)

    # ---- record helpers ----------------------------------------------------------
    @staticmethod
    def _count(d, key):
        d[key] = d.get(key, 0) + 1

    @staticmethod
    def _log(full_log, ts, sid, action, reason):
        if full_log is not None:
            full_log.write('{"ts":"%s","strategy":"%s","action":"%s","reason":"%s"}\n'
                           % (iso(ts), sid, action, reason.replace('"', "'")))

    def _refusal(self, kind, ts_iso, sid, order, verdict, st):
        """A refusal keeps the rule, the order that would have existed, and the state."""
        return {
            "kind": "refusal",
            "ts": ts_iso,
            "strategy": sid,
            "action": kind,
            "codes": list(verdict.codes),
            "why": verdict.why(),
            "order": {"side": order.side, "qty": r(order.qty, 8), "price": r(order.price, 8),
                      "notional": r(order.qty * order.price)},
            "state": {
                "equity": r(st.equity),
                "day_start_equity": r(st.day_start_equity),
                "exposure": r(sum(p.notional for p in st.positions)),
                "open_positions": [{"strategy": p.strategy, "symbol": p.symbol,
                                    "qty": r(p.qty, 8), "notional": r(p.notional)}
                                   for p in st.positions],
                "book_cash": {k: r(x) for k, x in sorted(st.book_cash.items())},
                "book_equity": {k: r(x) for k, x in sorted(st.book_equity.items())},
                "book_peak_equity": {k: r(x) for k, x in sorted(st.book_peak_equity.items())},
            },
        }

    @staticmethod
    def _close(cash, positions, trades, sid, price, ts, reason, exit_kind, fee_rate,
               shadow_reason=None, halted_on=None):
        p = positions.pop(sid)
        proceeds = p.qty * price
        exit_fee = proceeds * fee_rate
        cash[sid] += proceeds - exit_fee
        net = (proceeds - exit_fee) - (p.notional + p.entry_fee)
        trade = {
            "strategy": sid, "symbol": p.symbol,
            "entry_ts": iso(p.entry_ts), "exit_ts": iso(ts),
            "entry_price": r(p.entry_price, 8), "exit_price": r(price, 8),
            "qty": r(p.qty, 8), "notional": r(p.notional),
            "entry_fee": r(p.entry_fee), "exit_fee": r(exit_fee),
            "net": r(net), "net_pct": r(net / p.notional * 100.0 if p.notional else 0.0, 4),
            "entry_reason": p.entry_reason, "exit_reason": reason, "exit_kind": exit_kind,
            "bars_held": p.bars_held, "entry_index": p.entry_index,
        }
        if shadow_reason:
            trade["shadow"] = True
            trade["shadow_reason"] = shadow_reason
            trade["halted_on"] = halted_on
        trades[sid].append(trade)
        ev = {"kind": "fill" if not shadow_reason else "shadow_fill", "ts": iso(ts),
              "strategy": sid, "action": "exit", "reason": reason,
              "price": r(price, 8), "qty": r(p.qty, 8), "notional": r(proceeds),
              "fee": r(exit_fee), "net": r(net)}
        if shadow_reason:
            ev["shadow_reason"] = shadow_reason
        return ev

    @staticmethod
    def _stats(trs, book, curve, neutral, refusals, split_i):
        net = sum(t["net"] for t in trs)
        wins = [t for t in trs if t["net"] > 0]
        dd = 0.0
        top = 0.0
        for _, eq in curve:
            top = max(top, eq)
            if top > 0:
                dd = max(dd, (top - eq) / top * 100.0)

        def block(sel):
            n = len(sel)
            w = len([t for t in sel if t["net"] > 0])
            return {"trades": n, "wins": w, "losses": n - w,
                    "win_rate_pct": r(w / n * 100.0, 2) if n else 0.0,
                    "net": r(sum(t["net"] for t in sel)),
                    "net_pct_of_book": r(sum(t["net"] for t in sel) / book * 100.0, 4) if book else 0.0}

        by_code = {}
        for ev in refusals:
            for code in ev["codes"]:
                by_code[code] = by_code.get(code, 0) + 1
        return {
            "trades": len(trs),
            "wins": len(wins),
            "losses": len(trs) - len(wins),
            "win_rate_pct": r(len(wins) / len(trs) * 100.0, 2) if trs else 0.0,
            "net": r(net),
            "net_pct_of_book": r(net / book * 100.0, 4) if book else 0.0,
            "fees_paid": r(sum(t["entry_fee"] + t["exit_fee"] for t in trs)),
            "avg_net_per_trade": r(net / len(trs)) if trs else 0.0,
            "best_trade": r(max((t["net"] for t in trs), default=0.0)),
            "worst_trade": r(min((t["net"] for t in trs), default=0.0)),
            "max_drawdown_pct": r(dd, 2),
            "exit_mix": {k: len([t for t in trs if t["exit_kind"] == k])
                         for k in ("signal", "stop", "time")},
            "decisions_by_reason": dict(sorted(neutral.items())),
            "refusals": len(refusals),
            "refusals_by_code": dict(sorted(by_code.items())),
            "in_sample": block([t for t in trs if t["entry_index"] < split_i]),
            "out_of_sample": block([t for t in trs if t["entry_index"] >= split_i]),
        }

    def _document(self, candles, split_i, start_equity, end_equity, cash, positions,
                  trades, neutral, refusals, events, curve, exposure_peak,
                  halted, sh_cash, sh_pos, sh_trades, sh_counts, sh_curve, equity_digest):
        L = self.limits
        ids = [s.id for s in self.strategies]
        book = L["book_per_strategy_usdt"]
        # The baseline every strategy has to beat: the same book, simply held from the first
        # candle to the last, paying the same entry and exit costs. Cash, the other baseline,
        # is zero by definition.
        entry = candles[0][1] * (1 + L["slippage_per_side"])
        qty = (book / (1 + L["fee_per_side"])) / entry
        exit_value = qty * candles[-1][4] * (1 - L["slippage_per_side"]) * (1 - L["fee_per_side"])
        hold = {"net": r(exit_value - book),
                "net_pct_of_book": r((exit_value - book) / book * 100.0, 4)}
        per = {}
        shadow = {}
        for sid in ids:
            per[sid] = self._stats(trades[sid], book, curve[sid],
                                   neutral[sid], [e for e in refusals if e["strategy"] == sid], split_i)
            per[sid]["note"] = getattr(self._by(sid), "note", "")
            per[sid]["baseline"] = {"hold": hold, "cash": {"net": 0.0, "net_pct_of_book": 0.0}}
            per[sid]["beats_hold"] = per[sid]["net"] > hold["net"]
            per[sid]["end_equity"] = r(cash[sid] + (positions[sid].qty * candles[-1][4] if sid in positions else 0.0))
            per[sid]["halted"] = halted[sid] is not None
            per[sid]["halted_at"] = halted[sid]
            if self.shadow:
                st = self._stats(sh_trades[sid], book, sh_curve[sid], sh_counts[sid], [], split_i)
                st.pop("refusals", None)
                st.pop("refusals_by_code", None)
                st["first_shadow_ts"] = sh_trades[sid][0]["entry_ts"] if sh_trades[sid] else None
                shadow[sid] = st
        by_code = {}
        for ev in refusals:
            for code in ev["codes"]:
                by_code[code] = by_code.get(code, 0) + 1
        all_trades = sorted([t for sid in ids for t in trades[sid]],
                            key=lambda t: (t["entry_ts"], t["strategy"]))
        all_shadow = sorted([t for sid in ids for t in sh_trades[sid]],
                            key=lambda t: (t["entry_ts"], t["strategy"]))
        real_count = len(all_trades)
        shadow_count = len(all_shadow)
        return {
            "as_of": iso(candles[-1][0]),
            "window": {"days": r((candles[-1][0] - candles[0][0]) / 86_400_000.0, 1),
                       "note": ("one window, one regime: a result over these candles describes "
                                "this market, not the strategy's future")},
            "candles": {"count": len(candles), "first": iso(candles[0][0]),
                        "last": iso(candles[-1][0]), "split_index": split_i},
            "book_label": ("REAL: positions on the paper account. These numbers are money "
                           "(paper money), and they are what the risk gate governs."),
            "account": {
                "start_equity": r(start_equity), "end_equity": r(end_equity),
                "net": r(end_equity - start_equity),
                "net_pct": r((end_equity - start_equity) / start_equity * 100.0, 4),
                "exposure_peak": r(exposure_peak),
                "trades": real_count,
                "open_at_end": len(positions),
                "equity_digest": equity_digest,
                "do_nothing": {"start_equity": r(start_equity), "end_equity": r(start_equity),
                               "net": 0.0, "trades": 0},
            },
            "thousand_trade_gate": {
                "real": real_count, "shadow": shadow_count,
                "counted": real_count + shadow_count,
                "note": ("the 1,000-trade gate counts shadow trades too, and they were never "
                         "positions: they carry no capital and no risk")},
            "strategies": per,
            "shadow_label": ("SHADOW: signals scored after a strategy hit its halt. No position, "
                             "no capital, no effect on equity, exposure or drawdown. These "
                             "numbers are not money and must never be read as money."),
            "shadow": {"enabled": self.shadow, "strategies": shadow,
                       "totals": {"trades": shadow_count,
                                  "net": r(sum(t["net"] for t in all_shadow)),
                                  "fees_paid": r(sum(t["entry_fee"] + t["exit_fee"] for t in all_shadow)),
                                  "sample": all_shadow[:20]},
                       "trades": all_shadow},
            "refusals": {"total": len(refusals), "by_code": dict(sorted(by_code.items()))},
            "events": events,
            "trades": all_trades,
            "limits": G.describe_limits(L),
        }

    def _by(self, sid):
        for s in self.strategies:
            if s.id == sid:
                return s
        raise KeyError(sid)
