"""bi_match.py <bi_rows.json> [...] -> the employer's own posting for each Built In row, from the saved ATS sweeps (no requests).

Added 2026-12-03 for the builtin lane (LANES.md). Built In shows a job's employer link only to signed-in visitors
(bi_resolve.py: ?handler=ApplyRedirect answers ?applyRequired=true when signed out, all 98 rows on 2026-12-03), and the
cloud never signs in. So each Built In row (builtin.py output) is matched offline against the newest saved sweep of each
ATS in <scratchpad>/harvest/*_raw.json (harvest.py raw files: Greenhouse, Ashby, Lever): company by name, alias key or
board slug (gates.key / gates.norm), then title on that board (exact after normalising, gates.same_role, else a word
score printed for hand review). Rows whose company has no board in the sweeps get ats "" (look them up by hand).
Output: <scratchpad>/harvest/bi_match_<stamp>.json
  [{id, company, title, builtin_url, ats, board, employer_url, employer_title, score, posted, locs, pay, candidates}]"""
import glob, json, os, re, sys, time, datetime
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest")

rows = [r for p in sys.argv[1:] for r in json.load(open(p))]
if not rows: raise SystemExit("no rows")

def ckeys(name):
    n = re.sub(r"\([^)]*\)", " ", name or "")   # "Moxie (joinmoxie.com)" -> Moxie
    return {k for k in (g.key(n), g.norm(n), g.key(name), g.norm(name)) if k and len(k) >= 3}
want = set().union(*(ckeys(r["company"]) for r in rows))

# newest raw sweep per ATS (a file is used for every ATS it holds; older files only for ATS not yet covered)
idx, used = {}, {}
for p in sorted(glob.glob(os.path.join(OUTD, "*_raw.json")), key=os.path.getmtime, reverse=True):
    if os.path.getsize(p) < 5_000_000: continue   # small re-sweeps of a few named boards
    if len(used) == 3: break
    try: d = json.load(open(p))
    except Exception: continue
    have = {j.get("ats") for j in d} - set(used)
    if not have: continue
    for a in have: used[a] = os.path.basename(p)
    for j in d:
        if j.get("ats") not in have: continue
        ks = ckeys(j.get("company")) | ckeys(j.get("board"))
        if ks & want:
            jj = {k: j.get(k) for k in ("ats", "board", "company", "title", "url", "ts", "locs", "remote", "wp", "pay")}
            for k in ks & want: idx.setdefault(k, []).append(jj)
    del d
print("sweeps used:", used, flush=True)

STOP = {"remote", "us", "usa", "u", "s", "united", "states", "hybrid", "onsite", "on", "site"}
def tnorm(t):
    t = (t or "").lower().replace("&", " and ")
    t = re.sub(r"\((?:[^()]*\b(remote|hybrid|us|usa|united states|on-?site|[a-z]+, [a-z]{2})\b[^()]*)\)", " ", t)
    return " ".join(w for w in re.findall(r"[a-z0-9]+", t) if w not in STOP)
def score(a, b):
    na, nb = tnorm(a), tnorm(b)
    if na and na == nb: return 1.0
    if g.same_role(a, b): return 0.9
    wa, wb = set(na.split()) - {"the", "of", "and", "for", "a", "an", "to", "in"}, set(nb.split()) - {"the", "of", "and", "for", "a", "an", "to", "in"}
    return round(len(wa & wb) / max(1, len(wa | wb)), 2)

out = []
for r in rows:
    cands = {}
    for k in ckeys(r["company"]):
        for j in idx.get(k, []): cands[j["url"]] = j
    sc = sorted(((score(r["title"], j["title"]), j) for j in cands.values()), key=lambda x: -x[0])
    best = sc[0] if sc and sc[0][0] >= 0.5 else (None, None)
    j = best[1]
    boards = sorted({(c["ats"], c["board"]) for c in cands.values()})
    ts = float(j["ts"]) if j and j.get("ts") not in (None, "", "None") else None
    out.append({"id": r.get("id"), "company": r["company"], "title": r["title"], "builtin_url": r.get("builtin_url"),
                "ats": j["ats"] if j else (boards[0][0] if boards else ""), "board": j["board"] if j else (boards[0][1] if boards else ""),
                "employer_url": (j["url"] if j else ""), "employer_title": j["title"] if j else "", "score": best[0] or 0,
                "posted": datetime.datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d") if ts else "",
                "locs": j["locs"] if j else "", "pay": j["pay"] if j else "", "boards": boards,
                "candidates": [(s, c["title"], c["url"]) for s, c in sc[:4] if s >= 0.3]})
stamp = time.strftime("%Y-%m-%d_%H%MZ", time.gmtime())
p = os.path.join(OUTD, f"bi_match_{stamp}.json"); json.dump(out, open(p, "w"), indent=1)
for o in out:
    print(f"{o['score']:.2f} | {o['company'][:26]:26} | {o['title'][:52]:52} | {o['ats'] or '-':10} | {o['board'][:18]:18} | {o['employer_title'][:40]}")
from collections import Counter
print(f"matched {sum(1 for o in out if o['employer_url'])} of {len(out)}: {dict(Counter(o['ats'] or 'no board' for o in out))} -> {p}")
