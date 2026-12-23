"""The release criterion for a rule, as approved by the owner on 23 December 2026.

This file is the single place the words live, so the daily record, the gate calculation and the
design page cannot drift apart.

THE STANDING CRITERION
A rule is only good if two things hold: its mean net return per trade is positive at 95 percent
confidence over the sample its own edge-to-noise ratio requires, and it beats holding the metal
over the same window. The first half replaces a fixed trade count with a number computed from the
rule itself; the second half stops a rule that is merely less bad than nothing from passing.

THE RETIRED CRITERION, kept with its reasons rather than deleted
- "1,000 trades": at the trend rule's observed rate of 18.4 trades a year that is 54 years of
  forward record, and 139 years if the true edge is half the measured one. It is not a wrong
  number for a 99 percent test; it is unreachable as a gate.
- "98 percent win rate": that describes a small-target scalper, a family this lab measured losing
  money at every horizon and every size. A trend rule wins about 38 percent of its trades by
  design: few large wins, many small losses. Applying a scalper's win rate to a trend rule is a
  category error, not a hard standard.

THE KEEP-GOING RULE
80 percent confidence plus beating holding over the same window is enough to keep a rule running.
It is not enough to declare the rule good, and the record says which of the two it is claiming.
"""

STANDING = ("a positive mean net return per trade at 95 percent confidence over the sample its own "
            "edge-to-noise ratio requires, and it must beat holding the metal over the same window")

RETIRED = [
    {"criterion": "1,000 trades",
     "reason": ("at 18.4 trades a year that is 54 years of forward record, and 139 years if the "
                "true edge is half the measured one; unreachable as a gate")},
    {"criterion": "98 percent win rate",
     "reason": ("describes a small-target scalper, a family this lab measured losing at every "
                "horizon and size; a trend rule wins about 38 percent by design")},
]

KEEP_GOING = {
    "confidence_pct": 80.0,
    "also_required": "beating holding the metal over the same window",
    "meaning": ("enough to keep the rule running, not enough to declare it good"),
}

APPROVED = {"by": "owner", "at": "2026-12-23", "channel": "app chat"}


def verdict(confidence_pct, beats_hold):
    """Which of the three states a rule is in, in the criterion's own words."""
    if confidence_pct is None:
        return "not enough trades to say anything"
    if confidence_pct >= 95.0 and beats_hold:
        return "meets the standing criterion"
    if confidence_pct >= KEEP_GOING["confidence_pct"] and beats_hold:
        return "may keep running, not yet good"
    if not beats_hold:
        return "fails the holding half of the criterion"
    return "below the keep-going line: a measurement, not a candidate"


def describe():
    return {"standing": STANDING, "retired": RETIRED, "keep_going": KEEP_GOING,
            "approved": APPROVED}
