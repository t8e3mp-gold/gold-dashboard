"""The arithmetic the record's gate line stands on, in one place.

Two numbers decide whether a rule is worth anything: how big its mean net return per trade is
against how much it varies, and how many independent events the sample actually contains. A trade
count is not a sample size when trades arrive in clusters, so an episode here is a cluster of
entries with no gap longer than 30 days.

Nothing in this file touches the market, the clock or the network.
"""

import math
import statistics
from datetime import datetime

Z95 = 1.959964
Z99 = 2.575829
EPISODE_GAP_DAYS = 30


def _dt(stamp):
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")


def normal_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def confidence_positive(mean, sd, n):
    """Confidence, in percent, that the true mean is above zero given n trades."""
    if not sd or n <= 0:
        return None
    return normal_cdf(mean * math.sqrt(n) / sd) * 100.0


def needed_trades(mean, sd, z=Z95):
    """Trades required for the mean to be positive at that confidence."""
    if mean <= 0 or sd <= 0:
        return None
    return (z * sd / mean) ** 2


def episodes(trades):
    """Independent market events: clusters of entries with no gap longer than 30 days."""
    if not trades:
        return 0
    stamps = sorted(t["entry_ts"] for t in trades)
    count = 1
    for a, b in zip(stamps, stamps[1:]):
        if (_dt(b) - _dt(a)).days > EPISODE_GAP_DAYS:
            count += 1
    return count


def summary(trades, years):
    """Everything the gate line needs, from the trade list alone."""
    returns = [t["net_pct"] for t in trades]
    if not returns:
        return {"trades": 0, "years": round(years, 2), "confidence_now_pct": None}
    mean = statistics.fmean(returns)
    sd = statistics.stdev(returns) if len(returns) > 1 else 0.0
    eps = episodes(trades)
    per_year = len(trades) / years if years else 0.0
    n95 = needed_trades(mean, sd, Z95)
    n99 = needed_trades(mean, sd, Z99)
    return {
        "trades": len(trades),
        "years": round(years, 2),
        "trades_per_year": round(per_year, 2),
        "episodes": eps,
        "trades_per_episode": round(len(trades) / eps, 2) if eps else None,
        "mean_net_pct_per_trade": round(mean, 5),
        "stdev_net_pct_per_trade": round(sd, 5),
        "edge_to_noise": round(mean / sd, 5) if sd else None,
        "win_rate_pct": round(len([r for r in returns if r > 0]) / len(returns) * 100.0, 2),
        "confidence_now_pct": round(confidence_positive(mean, sd, len(returns)), 2),
        "confidence_at_200_pct": round(confidence_positive(mean, sd, 200), 2),
        "confidence_at_1000_pct": round(confidence_positive(mean, sd, 1000), 2),
        "trades_needed_95": None if n95 is None else int(math.ceil(n95)),
        "trades_needed_99": None if n99 is None else int(math.ceil(n99)),
        "years_needed_95": None if n95 is None or not per_year else round(n95 / per_year, 1),
        "years_needed_99": None if n99 is None or not per_year else round(n99 / per_year, 1),
        "episodes_needed_95": (None if n95 is None or not eps
                               else round(n95 / (len(trades) / eps), 0)),
    }
