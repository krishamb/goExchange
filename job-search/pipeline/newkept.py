"""newkept.py <sweep.json>... -> for each sweep output: how many roles it kept and which ones are new.

Rebuilt 2026-12-28 after the container change wiped the scratchpad. Run from job-search/pipeline/.
A kept role is NOT new when any of these hold:
  - rows.json already has it (same row id, same URL / apply URL, or same company key + title),
  - reviewed_out.json screened it out (keyed by URL, or same company key + title),
  - the Gmail ledger shows the role already applied to (rows.applied).
Prints "<file> kept N | new M", then one line per new role."""
import json, os, sys
sys.path.insert(0, os.getcwd())
import rows as R, gates as g

rows = R.load()
ids = {x["id"] for x in rows}
urls = {u for x in rows for u in (x.get("url"), x.get("apply_url")) if u}
# 2026-12-28: a row dropped because its posting closed must not hide the same role re-posted under a new link (FlowGen Labs, Dec 26)
ct = {(g.key(x.get("company") or ""), (x.get("title") or "").strip().lower()) for x in rows if not str(x.get("dropped") or "").startswith("closed")}
rev = json.load(open("reviewed_out.json"))
rev_ct = {(g.key(v.get("company") or ""), (v.get("title") or "").strip().lower()) for v in rev.values() if isinstance(v, dict)}

def known(x):
    co, ti = x.get("company") or "", x.get("title") or ""
    cand = [u for u in (x.get("url"), x.get("apply_url"), x.get("builtin_url")) if u]
    if any(R.rid({"url": u, "company": co, "title": ti}) in ids for u in cand): return "row id"
    if any(u in urls for u in cand): return "row url"
    if any(u in rev for u in cand): return "screened out"
    k = (g.key(co), ti.strip().lower())
    if k in ct: return "row company+title"
    if k in rev_ct: return "screened out (company+title)"
    try:
        if R.applied({"company": co, "title": ti}): return "applied"
    except Exception: pass
    return None

for f in sys.argv[1:]:
    try: d = json.load(open(f))
    except Exception as e:
        print(f"{os.path.basename(f)} unreadable ({type(e).__name__})"); continue
    items = d if isinstance(d, list) else (d.get("rows") or d.get("keep") or [])
    new = [x for x in items if isinstance(x, dict) and not known(x)]
    print(f"{os.path.basename(f)} kept {len(items)} | new {len(new)}")
    for x in new:
        posted = x.get("posted_iso") or x.get("posted") or ""
        print("  NEW |", x.get("route") or "", x.get("ats") or "", "|", (x.get("company") or "")[:28], "|", (x.get("title") or "")[:70],
              "|", str(posted)[:10], "|", (x.get("url") or x.get("builtin_url") or "")[:110])
