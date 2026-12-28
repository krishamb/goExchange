"""tladd.py <tag> <<< JSON list of [regex, where, note, {overrides}]: turn Teal rows into list rows through rows_ingest.py.
where: "remote" | "bay:<city>" | "ny" | free text. Overrides: url, apply_url, title, pay, ats, workplace, posted."""
import json, os, re, subprocess, sys, time
SC = "/tmp/claude-0/s/909031606041/scratchpad"; P = "/home/user/goExchange/job-search/pipeline"; tag = sys.argv[1]
D = json.load(open(f"{SC}/harvest/tl_{tag}_raw.json")); C = []
for it in json.load(sys.stdin):
    rx, where, note = it[:3]; ov = it[3] if len(it) > 3 else {}; m = [x for x in D if re.search(rx, x["company"] + " | " + x["title"], re.I)]
    if not m: print("no Teal row for", rx); continue
    x = max(m, key=lambda x: x["ts"] or 0); first = min(x2["ts"] for x2 in m if x2["title"] == x["title"] and x2["ts"])
    loc = "Remote (US)" if where == "remote" else where[4:] + ", CA (SF Bay Area)" if where.startswith("bay:") else "New York, NY" if where == "ny" else where
    C.append({"company": x["company"], "title": x["title"], "url": x["url"], "apply_url": x["apply_url"], "ats": x["ats"], "location": loc, "workplace": "Remote" if where == "remote" else "", "pay": x["pay"], "posted": time.strftime("%Y-%m-%d", time.gmtime(first)), "note": note + " Source: Teal index 2026-12-28.", **ov})
f = f"{SC}/lanes/teal_{tag}_{int(time.time())}.json"; json.dump(C, open(f, "w"), indent=1)
o = subprocess.run([sys.executable, "rows_ingest.py", f, f"Teal index {tag}"], cwd=P, env={**os.environ, "GATES_NO_CAP": "1"}, capture_output=True, text=True); print("\n".join(l[:230] for l in (o.stdout + o.stderr).splitlines()[-(len(C) + 6):]))
