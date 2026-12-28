"""record_bot.py [hours=24] -> add the cloud bot's submitted applications to the Gmail ledger (added 2026-12-03).

The Greenhouse bot (tools/apply.py) writes <JOBS_DIR>/out/<tag>_report.json for every job it handles. Each report with
"submitted": true (not an "ALREADY ..." skip) from the last <hours> hours is recorded in ../applied_gmail.json under the
company key gates.key(company): the role title, the Pacific date and the count. Company and title come from the report or
from the batch files (<scratchpad>/gh_batch_*.json) by tag. Idempotent: a role already in the ledger is not added again.
No personal data: only company names, role titles and dates."""
import datetime, glob, json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUT = os.path.join(SC, "f", "out"); LEDGER = os.path.join(g.JS, "applied_gmail.json")
hours = float(sys.argv[1]) if len(sys.argv) > 1 else 24
meta = {}
for f in glob.glob(os.path.join(SC, "gh_batch_*.json")) + glob.glob(os.path.join(SC, "wd_batch_*.json")) + glob.glob(os.path.join(SC, "orc_batch_*.json")) + glob.glob(os.path.join(SC, "jv_batch_*.json")) + glob.glob(os.path.join(SC, "lanes", "botbuild_*_queue.json")) + [x for a in ("kula", "pinpoint", "breezy", "jazzhr", "bamboohr", "gem") for x in glob.glob(os.path.join(SC, a + "_batch_*.json"))]:   # 2026-12-23: the new Kula / Pinpoint / Breezy / JazzHR / BambooHR bots' queues   # 2026-12-09: Workday bot batches too (<tag>_wd_report.json); 2026-12-19: Oracle bot batches (<tag>_oraclecloud_report.json)
    try:
        for j in json.load(open(f)): meta[j["tag"]] = j
    except Exception: pass
def pt_date(ts):   # America/Los_Angeles; December = PST (UTC-8)
    d = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc)
    off = -7 if 3 <= d.month <= 10 else -8   # approximate DST months; exact enough for a date stamp
    return (d + datetime.timedelta(hours=off)).strftime("%Y-%m-%d")
L = json.load(open(LEDGER)); C = L["companies"]; added = []
for f in sorted(glob.glob(os.path.join(OUT, "*_report.json")), key=os.path.getmtime):
    if os.path.getmtime(f) < time.time() - hours * 3600: continue
    try: r = json.load(open(f))
    except Exception: continue
    res = r.get("result") or ""
    if not r.get("submitted") or res.startswith("ALREADY") or "ALREADY SUBMITTED" in res: continue
    tag = r.get("tag") or os.path.basename(f)[:-12]; m = meta.get(tag, {})
    co = (r.get("company") or m.get("company") or "").strip(); ti = (r.get("title") or m.get("title") or "").strip()
    if not co: continue
    k = g.key(co); e = C.setdefault(k, {"name": co, "dates": [], "count": 0, "roles": []})
    if ti and any(g.same_role(ti, x) for x in e.get("roles") or []): continue
    d = pt_date(os.path.getmtime(f))
    if ti: e.setdefault("roles", []).append(ti)
    if d not in e.setdefault("dates", []): e["dates"].append(d)
    e["count"] = int(e.get("count") or 0) + 1
    added.append(f"{co} | {ti} | {d}")
tmp = LEDGER + ".tmp"; json.dump(L, open(tmp, "w"), indent=1, ensure_ascii=True); os.replace(tmp, LEDGER)   # atomic: running bots read this file
print(f"recorded {len(added)} bot submissions"); [print("  " + a) for a in added]
