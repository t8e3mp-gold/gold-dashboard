"""Strategy one: buy the dip, sell the rise, on 5-minute candles.

The owner's own description of how he trades (spot only): buy on the fall, sell on the rise,
no fixed profit target. This is the plainest mechanical version of that idea.

Entry: the close is at or below the lower Bollinger band (20 candles, two standard deviations)
and volume is above 1.2 times the median of the previous 20 candles. Volume as the second
witness: a fall on quiet volume is not the dip he means.
Exit: the close returns to the 20-candle mean, which is the "sell on the rise" without a target.
Risk: a 2 percent stop and an 8 hour time stop, both enforced by the engine, not by this file.

Every number here is ARBITRARY: the 20, the 2 deviations, the 1.2 volume ratio, the 2 percent
stop, the 96 candles. None was fitted on this data, and none should be read as optimised. The
reason each decision was taken is returned as text and recorded, so the record explains itself.
"""

import statistics
from math import sqrt

from engine import Decision

WINDOW = 20
BAND_SD = 2.0
VOLUME_RATIO = 1.2
STOP_PCT = 0.02
MAX_HOLD_BARS = 96  # 8 hours of 5-minute candles


class DipBuy:
    id = "s1_dip_buy"
    warmup = WINDOW + 1
    note = ("lower Bollinger band (20, 2sd) plus volume above 1.2x its 20-candle median; "
            "exit back at the mean; 2 percent stop, 96 candle time stop; all ARBITRARY, not fitted")

    def decide(self, bars, in_position):
        if len(bars) < self.warmup:
            return Decision("hold", "warmup")
        window = bars[-WINDOW:]
        closes = [b[4] for b in window]
        mean = sum(closes) / WINDOW
        sd = sqrt(sum((c - mean) ** 2 for c in closes) / WINDOW)
        close = bars[-1][4]

        if in_position:
            if close >= mean:
                return Decision("exit", "close_back_at_the_mean")
            return Decision("hold", "waiting_for_the_mean")

        if sd <= 0:
            return Decision("hold", "flat_band")
        volumes = [b[5] for b in bars[-WINDOW - 1:-1]]
        median_volume = statistics.median(volumes)
        lower = mean - BAND_SD * sd
        if close > lower:
            return Decision("hold", "inside_the_band")
        if median_volume > 0 and bars[-1][5] > VOLUME_RATIO * median_volume:
            return Decision("enter", "close_below_lower_band_on_volume",
                            stop_pct=STOP_PCT, max_hold_bars=MAX_HOLD_BARS)
        return Decision("hold", "below_the_band_without_volume")
