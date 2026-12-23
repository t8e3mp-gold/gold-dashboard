"""Check a lab record against itself before it is committed.

A record that contradicts itself is worse than no record: it looks like evidence. This runs in
the workflow before the commit and refuses the run when the numbers do not add up.

    python lab/check_record.py lab/records
"""

import json
import os
import sys

TOL = 0.005  # the record rounds money to 6 decimals; anything larger is a real disagreement


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    out = argv[0] if argv else os.path.join(os.path.dirname(os.path.abspath(__file__)), "records")
    summary = json.load(open(os.path.join(out, "summary.json"), encoding="utf-8"))
    trades = json.load(open(os.path.join(out, "trades.json"), encoding="utf-8"))["trades"]
    problems = []

    if summary["account"]["trades"] != len(trades):
        problems.append("summary says %d trades, trades.json holds %d"
                        % (summary["account"]["trades"], len(trades)))

    net = sum(t["net"] for t in trades)
    if abs(net - summary["account"]["net"]) > TOL:
        problems.append("account net %.6f does not equal the sum of the trades %.6f"
                        % (summary["account"]["net"], net))

    for sid, s in summary["strategies"].items():
        own = [t for t in trades if t["strategy"] == sid]
        if len(own) != s["trades"]:
            problems.append("%s: %d trades in the summary, %d in the file" % (sid, s["trades"], len(own)))
        if abs(sum(t["net"] for t in own) - s["net"]) > TOL:
            problems.append("%s: net does not equal the sum of its own trades" % sid)
        if "hold" not in s.get("baseline", {}):
            problems.append("%s: no hold baseline next to the result" % sid)
        if s["wins"] + s["losses"] != s["trades"]:
            problems.append("%s: wins plus losses do not equal trades" % sid)
        # One refusal can break several rules at once, so the rules add up to at least the
        # number of refusals, never fewer.
        if sum(s["refusals_by_code"].values()) < s["refusals"]:
            problems.append("%s: fewer rule hits than refusals" % sid)

    for ev in summary["refusals"]["sample"]:
        for key in ("codes", "why", "order", "state"):
            if not ev.get(key):
                problems.append("a refusal sample is missing %s" % key)
        if not ev["state"].get("book_equity"):
            problems.append("a refusal sample has no book state")

    for t in trades:
        for key in ("entry_reason", "exit_reason", "entry_ts", "exit_ts"):
            if not t.get(key):
                problems.append("a trade is missing %s" % key)

    if summary["account"]["start_equity"] != 30.0:
        problems.append("start equity is %.2f, expected the owner's 30 USDT"
                        % summary["account"]["start_equity"])

    if problems:
        print("record refused:")
        for p in problems:
            print("  - " + p)
        return 1
    print("record ok: %d trades, net %.4f, %d strategies, %d refusals"
          % (len(trades), summary["account"]["net"], len(summary["strategies"]),
             summary["refusals"]["total"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
