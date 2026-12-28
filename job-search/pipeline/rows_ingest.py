"""rows_ingest.py <agent-json> <source label> -> route an agent's candidate list into rows.json (added 2026-11-30).

Each candidate ({company, title, url, apply_url, ats, location, workplace, pay, posted, note}) is gated again with
gates.allow (counting the candidates accepted earlier in the same run toward the per-company cap), then routed:
ashby / lever -> one_click (apply_url defaults to the posting + /application or /apply), greenhouse / workday ->
bot_hold, anything else -> apply_myself. Prints what was added and what the gate dropped."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g, rows as R
src, label = sys.argv[1], sys.argv[2]
cands = json.load(open(src))
store = R.load(); ids = {x["id"] for x in store}; keep, dropped = [], []
# 2026-12-25: roles hand-reviewed out live only in reviewed_out.json (not rows.json), so ingesting a whole sweep file
# re-added 22 of them; skip any posting URL already reviewed out (env INGEST_REVIEWED_OK=1 to override)
try: _RO = {} if os.environ.get("INGEST_REVIEWED_OK") else json.load(open(os.path.join(HERE, "reviewed_out.json")))
except Exception: _RO = {}
for c in cands:
    co, ti, u = (c.get("company") or "").strip(), (c.get("title") or "").strip(), (c.get("url") or "").strip()
    if not co or not ti or not u: dropped.append((co, ti, "missing field")); continue
    if u in _RO or (c.get("apply_url") or "").strip() in _RO: dropped.append((co, ti, "reviewed out before: " + str((_RO.get(u) or _RO.get((c.get("apply_url") or "").strip()) or {}).get("why", ""))[:80])); continue
    ok, why = g.allow(co, ti, u, extra=keep, strict=True)
    if not ok: dropped.append((co, ti, why)); continue
    _pv = [float(a.replace(",", "")) * (1000 if k.lower() == "k" else 1) for a, k in __import__("re").findall(r"\$\s?([\d,]+(?:\.\d+)?)\s*([kK]?)", str(c.get("pay") or ""))]
    _pv = [x for x in _pv if x >= 1000]
    _r23 = g.onsite_out(ti, str(c.get("location") or ""), str(c.get("workplace") or ""), str(c.get("note") or "") + " " + str(c.get("jd") or ""), max(_pv) if _pv else None)   # applicant 2026-12-23 on-site rules
    if _r23: dropped.append((co, ti, _r23)); continue
    ats = (c.get("ats") or "").lower()
    route = "one_click" if ats in ("ashby", "lever") else "bot_hold" if ats in ("greenhouse", "workday", "oraclecloud", "kula", "pinpoint", "breezy", "bamboohr", "jazzhr", "gem") else "apply_myself"   # 2026-12-23: Kula / Pinpoint / Breezy / BambooHR / JazzHR bots (the last two stop at a tenant's visible CAPTCHA)   # 2026-12-15: Oracle Recruiting Cloud has a bot (tools/apply_oraclecloud.py)
    au = c.get("apply_url") or ""
    if not au and ats == "ashby": au = u.rstrip("/") + "/application"
    if not au and ats == "lever": au = u.rstrip("/") + "/apply"
    _pd = c.get("posted") or (c.get("posted_iso") or "")[:10]   # 2026-12-10: harvest rows carry posted_iso, not posted
    bits = [f"Posted {_pd}" if _pd else "Posting date not shown", f"({ats or 'employer site'})"]
    where = ", ".join(x for x in (c.get("workplace") or "", c.get("location") or "") if x)
    note = f"{bits[0]} {bits[1]}; {where or 'location as posted'}; {c.get('pay') or 'pay not stated'}. {(c.get('note') or '').strip()} Source: {label}.".replace("..", ".")
    row = {"route": route, "ats": ats, "company": co, "title": ti, "url": u, "apply_url": au, "note": note}
    row["id"] = R.rid(row)
    if row["id"] in ids: dropped.append((co, ti, "already a row")); continue
    keep.append(row); ids.add(row["id"])
tmp = src + ".rows.json"; json.dump(keep, open(tmp, "w"), indent=1)
if keep:
    sys.argv = ["rows.py", "add", tmp]; R.main()
print(f"ingest {label}: {len(cands)} candidates -> {len(keep)} rows ({sum(1 for r in keep if r['route']=='one_click')} one_click, {sum(1 for r in keep if r['route']=='bot_hold')} bot_hold, {sum(1 for r in keep if r['route']=='apply_myself')} apply_myself); {len(dropped)} dropped")
for r in keep: print(f"  + {r['route']:12} {r['company'][:24]:24} | {r['title'][:70]}")
for d in dropped: print(f"  - {d[0][:24]:24} | {d[1][:60]:60} | {d[2]}")
