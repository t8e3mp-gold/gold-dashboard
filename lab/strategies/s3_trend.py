"""Strategy three: follow the average, in the direction it is already going.

The slowest of the three and the cheapest to compute. Included as a control as much as a
strategy: the R1b work already found this family negative after fees on hourly candles, so if
it comes out positive here, that is a reason to distrust the test rather than celebrate it.

Entry: the 20-candle mean is above the 60-candle mean, the 20-candle mean is rising, and the
close is above the 20-candle mean.
Exit: the 20-candle mean falls back below the 60-candle mean.
Risk: a 2.5 percent stop and a 24 hour time stop, both enforced by the engine.

Every number is ARBITRARY: 20, 60, 2.5 percent, 288 candles. Nothing here was fitted.
"""

from engine import Decision

FAST = 20
SLOW = 60
STOP_PCT = 0.025
MAX_HOLD_BARS = 288


def _sma(values):
    return sum(values) / len(values)


class TrendFollow:
    id = "s3_trend"
    warmup = SLOW + 2
    note = ("20-candle mean above the 60-candle mean and rising, close above the fast mean; "
            "exit on the cross back; 2.5 percent stop, 288 candle time stop; family already "
            "negative in R1b; all ARBITRARY, not fitted")

    def decide(self, bars, in_position):
        if len(bars) < self.warmup:
            return Decision("hold", "warmup")
        closes = [b[4] for b in bars[-SLOW - 1:]]  # only what the averages need
        fast = _sma(closes[-FAST:])
        fast_prev = _sma(closes[-FAST - 1:-1])
        slow = _sma(closes[-SLOW:])
        close = closes[-1]

        if in_position:
            if fast < slow:
                return Decision("exit", "fast_mean_crossed_below_slow")
            return Decision("hold", "trend_still_up")

        if fast <= slow:
            return Decision("hold", "fast_mean_below_slow")
        if fast <= fast_prev:
            return Decision("hold", "fast_mean_not_rising")
        if close <= fast:
            return Decision("hold", "close_below_the_fast_mean")
        return Decision("enter", "trend_up_with_price_above_the_fast_mean",
                        stop_pct=STOP_PCT, max_hold_bars=MAX_HOLD_BARS)
