"""The strategies in the lab. Each one is a pure function over closed candles.

A strategy returns a Decision and nothing else. It cannot see the future, cannot place an
order, cannot size one, and cannot skip its own stop. Adding a strategy means adding a module
here and one line in registry().

The three are deliberately different hypotheses, not three settings of one idea: a fall is a
discount (s1), a new high is information (s2), and the trend is the only signal that survives
costs (s3). They are compared, not blended.
"""

from .s1_dip_buy import DipBuy
from .s2_breakout import Breakout
from .s3_trend import TrendFollow


def registry():
    return [DipBuy(), Breakout(), TrendFollow()]
