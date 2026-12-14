"""closed_offline.py <raw.json> [...] -> mark listed rows whose posting has left the employer's board (added 2026-12-14).

No requests: the newest saved sweeps (harvest *_raw.json: every live posting on every swept Ashby / Lever / Greenhouse board)
show which postings are still up. A row whose Ashby / Lever / Greenhouse posting id is missing from a board that the sweep DID
read (the board has other postings in the raw file) is marked dropped as closed. Boards absent from the raw files are left
alone (not swept, or the fetch failed). Rows already applied to are left alone."""
import json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import rows as R
NOW = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime())
PAT = [("ashby", re.compile(r"jobs\.ashbyhq\.com/([^/?#]+)/([0-9a-f-]{36})", re.I)),
       ("lever", re.compile(r"jobs\.lever\.co/([^/?#]+)/([0-9a-f-]{36})", re.I)),
       ("greenhouse", re.compile(r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/([^/?#]+)/jobs/(\d+)", re.I))]
def key(u):
    for a, p in PAT:
        m = p.search(u or "")
        if m: return a, m.group(1).lower(), m.group(2).lower()
    return None
live, boards, stamp = set(), set(), []
for f in sys.argv[1:]:
    stamp.append(os.path.basename(f))
    for j in json.load(open(f)):
        k = key(j.get("url") or "")
        if k: live.add(k); boards.add(k[:2])
st = R.load(); n = 0; out = []
for x in st:
    if x.get("dropped") or R.applied(x): continue
    for u in (x.get("url"), x.get("apply_url")):
        k = key(u or "")
        if k and k[:2] in boards and k not in live:
            x["dropped"] = f"{NOW}: closed (no longer on the employer's {k[0]} board in the saved sweep {', '.join(stamp)})"
            n += 1; out.append(f"{x['route']:12} {x['company'][:24]:24} | {x['title'][:60]}"); break
R.save(st)
print(f"closed_offline: {n} rows marked closed ({len(boards)} boards, {len(live)} live postings in {', '.join(stamp)})")
for o in out[:40]: print("  ", o)
