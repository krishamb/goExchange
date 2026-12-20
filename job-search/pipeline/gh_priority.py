"""gh_priority.py [N]: write gh_priority.json, the Greenhouse boards each sweep stretch reads first (2026-12-19).
Greenhouse's boards-api allows roughly 13 board reads an hour, so a full pass over boards.json takes about 6 days;
harvest.py reads a rotating slice of this list (HARVEST_GH_PRIORITY, default 20) at the start of each stretch, then
continues its normal rotation. Ranked by fitting rows in rows.json from the last 30 days (applied, listed or bot rows),
newest first on ties; only boards in boards.json "greenhouse" are kept. No network requests."""
import json, os, re, sys, time, collections
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import rows as R
os.environ["GATES_NO_CAP"] = "1"; import gates as g   # skip companies at the 10-per-company limit, never-apply, interviewing or rejected
N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
B = json.load(open(os.path.join(HERE, "boards.json")))
known = {s.lower(): s for s in B.get("greenhouse", [])}
cut = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 30 * 86400))
SLUG = re.compile(r"(?:job-boards|boards)\.greenhouse\.io/(?:embed/job_app\?for=)?([A-Za-z0-9_-]+)", re.I)
score, last, comp = collections.Counter(), {}, {}
for x in R.load():
    if (x.get("added") or "") < cut: continue
    if x.get("dropped") and not R.applied(x): continue
    s = (x.get("board") or "").lower()
    if not s:
        m = SLUG.search((x.get("apply_url") or "") + " " + (x.get("url") or ""))
        s = m.group(1).lower() if m else ""
    if s not in known: continue
    score[s] += 2 if R.applied(x) else 1; comp.setdefault(s, x.get("company") or s)
    last[s] = max(last.get(s, ""), x.get("added") or "")
ok = [s for s in score if g.allow(comp[s], "Staff Software Engineer", f"https://job-boards.greenhouse.io/{s}")[0]]
top = sorted(ok, key=lambda s: (-score[s], last[s]), reverse=False)[:N]
json.dump([known[s] for s in top], open(os.path.join(HERE, "gh_priority.json"), "w"), indent=1)
print(f"gh_priority.json: {len(top)} boards (of {len(score)} with fits in 30 days; {len(score) - len(ok)} at the company limit or blocked)"); print(", ".join(known[s] for s in top[:25]))
