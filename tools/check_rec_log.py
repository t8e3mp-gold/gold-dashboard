"""CI gate for the recommendation log (docs/REC_LOG_CONTRACT.md).

Checks every line of modules/rec-log/inbox/decisions.jsonl against the contract, and if the published
data/rec-log.json exists it must be sorted by ts_decision, carry unique ids, contain only valid records, and
every outcome in it must have been scored by the pipeline. Exit 1 on any violation.
"""
import importlib.util, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_run():
    p = os.path.join(ROOT, "modules", "rec-log", "run.py")
    sp = importlib.util.spec_from_file_location("reclog_run", p)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def read_jsonl(path):
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                out.append((n, json.loads(line)))
            except ValueError as e:
                raise ValueError("line %d is not JSON: %s" % (n, e))
    return out


def main():
    R = load_run()
    errs = []
    inbox = os.path.join(ROOT, "modules", "rec-log", "inbox", "decisions.jsonl")
    seen = set()
    try:
        lines = read_jsonl(inbox)
    except ValueError as e:
        print("FAIL inbox: %s" % e)
        return 1
    for n, rec in lines:
        try:
            r = R.check_record(rec)
        except ValueError as e:
            errs.append("inbox line %d: %s" % (n, e))
            continue
        if r["id"] in seen:
            errs.append("inbox line %d: duplicate id %s" % (n, r["id"]))
        seen.add(r["id"])
    print("inbox: %d record(s), %d id(s) unique" % (len(lines), len(seen)))

    log_p = os.path.join(ROOT, "data", "rec-log.json")
    if os.path.exists(log_p):
        log = json.load(open(log_p, encoding="utf-8"))
        recs = log.get("records", [])
        ids, prev = set(), None
        for i, rec in enumerate(recs):
            try:
                R.check_record(rec)
            except ValueError as e:
                errs.append("data/rec-log.json records[%d]: %s" % (i, e))
            rid = str(rec.get("id", "")).lower()
            if rid in ids:
                errs.append("data/rec-log.json: duplicate id %s" % rid)
            ids.add(rid)
            ts = (rec.get("value") or {}).get("ts_decision")
            if prev is not None and ts is not None and ts < prev:
                errs.append("data/rec-log.json: not sorted by ts_decision at %s" % rid)
            prev = ts or prev
            o = (rec.get("value") or {}).get("outcome")
            if o is not None and o.get("scored_by") != "pipeline":
                errs.append("data/rec-log.json %s: outcome was not scored by the pipeline" % rid)
        print("published log: %d record(s)" % len(recs))
        sp = os.path.join(ROOT, "data", "rec-log-summary.json")
        if os.path.exists(sp):
            sm = json.load(open(sp, encoding="utf-8"))["records"][0]["value"]
            # The counters are the live track only: shadow and unknown tracks are excluded by design
            # (the module's default-deny rule), so compare like with like instead of the whole file.
            live = sm.get("live_track") or "demo_testnet"
            n_live = sum(1 for r in recs if (r.get("track") or live) == live and not r.get("no_archive_origin"))
            if sm["counters"]["decisions"] != n_live:
                errs.append("summary counts %d live-track decisions, the log has %d live-track records out of %d "
                            "(shadow and unknown tracks are excluded from the counters by design)"
                            % (sm["counters"]["decisions"], n_live, len(recs)))
            print("summary: %d open, %d scored, open exposure %s%%" % (sm["counters"]["open"], sm["counters"]["scored"], sm["counters"]["open_exposure_pct"]))

    if errs:
        for e in errs[:20]:
            print("FAIL " + e)
        return 1
    print("OK rec-log contract")
    return 0


if __name__ == "__main__":
    sys.exit(main())
