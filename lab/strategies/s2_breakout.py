"""Strategy two: buy the break of the range, leave when the range breaks back.

The opposite hypothesis to strategy one. One of them believes a fall is a discount; this one
believes a new high is information. They are here to be compared, not because either is
expected to win.

Entry: the close is above the highest high of the previous 24 candles, and volume is above
1.5 times the median of the previous 20 candles.
Exit: the close falls below the lowest low of the previous 12 candles, a trailing channel, so
the exit follows the market up instead of sitting at a fixed target.
Risk: a 2 percent stop and a 24 hour time stop, both enforced by the engine.

Every number is ARBITRARY: 24, 12, 1.5, 2 percent, 288 candles. Nothing here was fitted.
"""

import statistics

from engine import Decision

LOOKBACK_HIGH = 24
LOOKBACK_LOW = 12
VOLUME_RATIO = 1.5
STOP_PCT = 0.02
MAX_HOLD_BARS = 288  # 24 hours of 5-minute candles


class Breakout:
    id = "s2_breakout"
    warmup = LOOKBACK_HIGH + 21
    note = ("close above the 24-candle high on 1.5x median volume; trailing exit on the "
            "12-candle low; 2 percent stop, 288 candle time stop; all ARBITRARY, not fitted")

    def decide(self, bars, in_position):
        if len(bars) < self.warmup:
            return Decision("hold", "warmup")
        close = bars[-1][4]

        if in_position:
            lows = [b[3] for b in bars[-LOOKBACK_LOW - 1:-1]]
            if close < min(lows):
                return Decision("exit", "close_below_the_trailing_channel")
            return Decision("hold", "waiting_for_the_channel_to_break")

        highs = [b[2] for b in bars[-LOOKBACK_HIGH - 1:-1]]
        if close <= max(highs):
            return Decision("hold", "inside_the_channel")
        volumes = [b[5] for b in bars[-21:-1]]
        median_volume = statistics.median(volumes)
        if median_volume > 0 and bars[-1][5] > VOLUME_RATIO * median_volume:
            return Decision("enter", "close_above_the_high_on_volume",
                            stop_pct=STOP_PCT, max_hold_bars=MAX_HOLD_BARS)
        return Decision("hold", "above_the_high_without_volume")
