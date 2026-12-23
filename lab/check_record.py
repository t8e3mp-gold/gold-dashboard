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

    # Shadow and real must stay apart, and the label must say which is which.
    shadow = summary.get("shadow", {})
    if "not money" not in summary.get("shadow_label", "").lower():
        problems.append("the shadow section does not say its numbers are not money")
    if "REAL" not in summary.get("book_label", ""):
        problems.append("the book section is not labelled as real")
    gate = summary.get("thousand_trade_gate", {})
    if gate.get("counted") != gate.get("real", 0) + gate.get("shadow", 0):
        problems.append("the thousand-trade count does not add up")
    if gate.get("shadow", 0) and "shadow" not in gate.get("note", ""):
        problems.append("the thousand-trade note does not say shadow trades are counted")
    for t in trades:
        if t.get("shadow"):
            problems.append("a shadow trade is sitting in the real trades file")
    for t in shadow.get("totals", {}).get("sample", []):
        if not t.get("shadow_reason"):
            problems.append("a shadow trade does not say why it was shadow")

    controls_path = os.path.join(out, "controls.json")
    if os.path.exists(controls_path):
        controls = json.load(open(controls_path, encoding="utf-8"))
        if "NOT TRADEABLE" not in controls.get("labels", {}).get("mirror", "").upper():
            problems.append("the mirror control does not say it is not tradeable")
        for sid, m in controls.get("mirror", {}).items():
            if m.get("trades") and m.get("tradeable") is not False:
                problems.append("%s: the mirror is not labelled as untradeable" % sid)
        if "CONTROL" not in controls.get("labels", {}).get("maker_longer_hold", "").upper():
            problems.append("the maker control is not labelled as a control")

    # The standing gate line must be present in every record, and the criterion with it.
    gate = summary.get("gate", {})
    if "confidence" not in gate.get("line", ""):
        problems.append("the record does not carry the standing confidence line")
    if "95 percent confidence" not in gate.get("criterion", {}).get("standing", ""):
        problems.append("the standing criterion is missing from the record")
    retired = [r.get("criterion") for r in gate.get("criterion", {}).get("retired", [])]
    for name in ("1,000 trades", "98 percent win rate"):
        if name not in retired:
            problems.append("the retired criterion %r is missing" % name)
    if gate.get("stats", {}).get("confidence_now_pct") is None:
        problems.append("the record has no confidence figure")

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
