"""trade-journal: the DEMO account trade journal (virtual money, spot, long only, no leverage), written by hand into journal.json because the
page can only show what is committed. This module checks the file strictly (a key whitelist at every level so nothing private can ride along:
no balances, order ids, account details, message ids), computes the totals itself (the numbers are never typed twice) and labels everything
simulated. Cohorts: only trades of a cohort with counts_for_gate=true count toward the recommendation gate; the others are shown to learn from."""
import json, os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = {"as_of", "base_usdt", "cohorts", "closed", "open", "pending", "loss_analysis_ar", "lessons_ar"}
COHORT = {"id", "name_ar", "counts_for_gate", "why_ar", "analysis_ar"}
CLOSED = {"n", "cohort", "result", "entry_time", "exit_time", "hold_minutes", "entry", "exit", "qty", "fees_usdt", "net_usdt", "net_pct_notional",
          "max_drawdown_pct", "stuck", "why_entry_ar", "exit_reason_ar", "lesson_ar"}
OPEN = {"n", "cohort", "entry_time", "entry", "qty", "usdt", "target", "stop_rule_ar", "unrealized_usdt", "unrealized_as_of", "note_ar"}
PENDING = {"id", "cohort", "placed_time", "price", "qty", "usdt", "strength", "filled_pct", "zone_ar", "target", "stop_rule_ar"}
TIME = "%Y-%m-%dT%H:%M:%SZ"

def load(p):
    with open(p, encoding="utf-8") as f: return json.load(f)

def num(x, k, lo=None):
    if isinstance(x, bool) or not isinstance(x, (int, float)): raise ValueError(k + " must be a number")
    if lo is not None and x < lo: raise ValueError(k + " below " + str(lo))

def keys(d, allowed, required, where):
    if not isinstance(d, dict): raise ValueError(where + " must be an object")
    extra = set(d) - allowed; miss = required - set(d)
    if extra or miss: raise ValueError("%s keys: extra %s missing %s" % (where, sorted(extra), sorted(miss)))

def check(j):
    keys(j, TOP, TOP, "journal")
    datetime.strptime(j["as_of"], TIME); num(j["base_usdt"], "base_usdt", 0.000001)
    ids = set()
    for c in j["cohorts"]:
        keys(c, COHORT, COHORT, "cohort")
        if not isinstance(c["counts_for_gate"], bool): raise ValueError("counts_for_gate must be true or false")
        ids.add(c["id"])
    if not ids: raise ValueError("no cohorts")
    seen = set()
    for t in j["closed"]:
        keys(t, CLOSED, CLOSED, "closed trade")
        if t["cohort"] not in ids: raise ValueError("unknown cohort " + str(t["cohort"]))
        if t["n"] in seen: raise ValueError("duplicate trade number")
        seen.add(t["n"])
        if t["result"] not in ("win", "loss"): raise ValueError("result must be win or loss")
        a, b = datetime.strptime(t["entry_time"], TIME), datetime.strptime(t["exit_time"], TIME)
        if b <= a: raise ValueError("exit must be after entry")
        for k in ("hold_minutes", "entry", "exit", "qty", "fees_usdt"): num(t[k], k, 0)
        num(t["net_usdt"], "net_usdt"); num(t["net_pct_notional"], "net_pct_notional")
        if t["max_drawdown_pct"] is not None: num(t["max_drawdown_pct"], "max_drawdown_pct", 0)
        if not isinstance(t["stuck"], bool): raise ValueError("stuck must be true or false")
        if (t["result"] == "win") != (t["net_usdt"] > 0): raise ValueError("result disagrees with net_usdt on trade %s" % t["n"])
    for t in j["open"]:
        keys(t, OPEN, {"n", "cohort", "entry_time", "entry", "qty", "usdt", "target", "stop_rule_ar", "unrealized_usdt", "unrealized_as_of"}, "open position")
        if t["cohort"] not in ids: raise ValueError("unknown cohort " + str(t["cohort"]))
        datetime.strptime(t["entry_time"], TIME); datetime.strptime(t["unrealized_as_of"], TIME)
        for k in ("entry", "qty", "usdt", "target"): num(t[k], k, 0)
        num(t["unrealized_usdt"], "unrealized_usdt")
    for p in j["pending"]:
        keys(p, PENDING, PENDING, "pending order")
        datetime.strptime(p["placed_time"], TIME)
        if p["cohort"] not in ids: raise ValueError("unknown cohort " + str(p["cohort"]))
        for k in ("price", "qty", "usdt", "target"): num(p[k], k, 0)
        num(p["filled_pct"], "filled_pct", 0)
        if p["strength"] is not None: num(p["strength"], "strength", 0)
    for k in ("loss_analysis_ar", "lessons_ar"):
        if not isinstance(j[k], list) or not all(isinstance(x, str) for x in j[k]): raise ValueError(k + " must be a list of strings")

def totals(j):
    gate_ids = {c["id"] for c in j["cohorts"] if c["counts_for_gate"]}
    cl, op = j["closed"], j["open"]
    wins = sum(1 for t in cl if t["result"] == "win")
    net = round(sum(t["net_usdt"] for t in cl), 6)
    gcl = [t for t in cl if t["cohort"] in gate_ids]; gop = [t for t in op if t["cohort"] in gate_ids]
    gnet = round(sum(t["net_usdt"] for t in gcl) + sum(t["unrealized_usdt"] for t in gop), 6)
    dds = [t["max_drawdown_pct"] for t in gcl]
    summary = {"closed": len(cl), "wins": wins, "losses": len(cl) - wins, "stuck": sum(1 for t in cl if t["stuck"]), "open": len(op), "pending": len(j["pending"]),
               "win_rate": round(wins / len(cl), 4) if cl else None, "net_usdt": net}
    gate = {"closed": len(gcl), "open": len(gop), "trades": len(gcl) + len(gop), "wins": sum(1 for t in gcl if t["result"] == "win"), "net_usdt": gnet,
            "net_pct_of_base": round(gnet / j["base_usdt"] * 100, 4),
            "max_drawdown_pct": None if (not dds or any(d is None for d in dds)) else max(dds),
            "open_marked_at": max([t["unrealized_as_of"] for t in gop], default=None)}
    return summary, gate

def build(j):
    check(j); summary, gate = totals(j)
    val = {"as_of": j["as_of"], "base_usdt": j["base_usdt"], "summary": summary, "gate": gate, "cohorts": j["cohorts"], "closed": j["closed"], "open": j["open"],
           "pending": j["pending"], "loss_analysis_ar": j["loss_analysis_ar"], "lessons_ar": j["lessons_ar"]}
    return {"meta": {"module": "trade-journal", "version": "1.0.0"}, "records": [{
        "id": "journal.xautusdt", "title_ar": "دفتر صفقات الديمو XAUT (محاكاة، فلوس افتراضية)", "unit": "journal", "value": val,
        "stats": {"update": "manual", "no_private_fields": True},
        "source": {"name": "Demo trader journal saved in this repo by hand, not fetched live", "url": "https://github.com/t8e3mp-gold/gold-dashboard/blob/main/docs/RECOMMENDATION_RULES.md"},
        "fetched_at": j["as_of"], "label": "simulated", "max_age_hours": 168, "checked_against": None}]}

def main():
    doc = build(load(os.path.join(HERE, "journal.json")))
    with open(os.path.join(os.environ["OUT_DIR"], "trade-journal.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))

if __name__ == "__main__":
    main()
