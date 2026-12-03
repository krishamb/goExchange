"""rows_bi_clickrun.py [days=7] -> the applicant's Built In Click Run page (added 2026-12-03).

Applicant 2026-12-03 ~7:25 PM PT: "Please apply to all the builtin platform jobs ... Why can't you apply automatically".
Built In reveals each job's employer link only to signed-in visitors, so the run happens in the applicant's own Chrome
(ashby_fill/builtin.js inside the filler userscript, v2026.12.03.3+): START opens the first Built In job with the list in the
URL hash (#akfbi=...); that tab opens each job's Apply link in a second tab; Ashby / Lever postings are filled and submitted
by the usual filler (only when every required question is answered), other sites are recorded with their employer link.
Rows: live Built In rows (not dropped, not in the Gmail ledger) added in the last <days> days, leadership first.
No contact details in the page. Output: <scratchpad>/BUILTIN_AUTO_<stamp>_WIN.html (+ builtin_queue_<stamp>.json)."""
import base64, glob, html as H, json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g, rows as R
days = float(sys.argv[1]) if len(sys.argv) > 1 else 7
cut = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
RANK = {"exec": 0, "director": 1, "manager": 2, "staff": 3, "senior": 4}
pick = []
_ex = set()   # rows already on an earlier page of this kind (BI_EXCLUDE=none to include them again)
if os.environ.get("BI_EXCLUDE") != "none":
    for _f in glob.glob(os.path.join(R.SC, "builtin_queue_*.json")): _ex |= {x.get("id") for x in json.load(open(_f))}
for x in R.load():
    u = (x.get("url") or "").split("?")[0]
    if "builtin.com/job/" not in u or x.get("dropped") or (x.get("added") or "") < cut: continue
    pr = g.prior(x.get("company"))
    if x["id"] in _ex: continue
    if any(g.same_role(x.get("title"), t) for t in pr["roles"]): continue   # applied (Gmail ledger)
    if g.level(x.get("title")) in {g.level(t) for t in pr["roles"]} or max(len(set(pr["roles"])), int(pr["count"] or 0)) >= g.CAP: continue   # level bucket used / 3 applied
    pick.append({"u": u.rstrip("/"), "c": (x.get("company") or "")[:40], "t": (x.get("title") or "")[:70], "id": x["id"], "lvl": RANK.get(g.level(x.get("title")), 9)})
pick.sort(key=lambda j: j["lvl"])
if not pick: raise SystemExit("no Built In rows to run")
def akf_hash(items):
    payload = {"name": "Built In", "pad": "", "items": [{"u": j["u"], "c": j["c"], "t": j["t"]} for j in items]}
    js = json.dumps(payload, ensure_ascii=False)
    extra = (3 - (len(js.encode("utf-8")) % 3)) % 3
    if extra: payload["pad"] = " " * extra; js = json.dumps(payload, ensure_ascii=False)
    return base64.urlsafe_b64encode(js.encode("utf-8")).decode().rstrip("=")
stamp = time.strftime("%Y-%m-%d_%H%MZ", time.gmtime())
start = pick[0]["u"] + "#akfbi=" + akf_hash(pick)
lis = "\n".join(f'<li><b>{H.escape(j["c"])}</b> - {H.escape(j["t"])} <a href="{H.escape(j["u"])}" target="_blank" rel="noopener">Built In page</a></li>' for j in pick)
page = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Built In Click Run</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;color:#111;background:#fff}}
a.start{{display:inline-block;padding:14px 26px;background:#2b6cb0;color:#fff;border-radius:10px;font-size:20px;font-weight:700;text-decoration:none}}
ol li{{margin:4px 0}} .box{{background:#f4f8fd;border:1px solid #c9dcf2;border-radius:10px;padding:12px 16px;margin:14px 0}}</style></head><body>
<h1>Built In Click Run - {len(pick)} jobs</h1>
<div class="box"><b>Before you press START</b><ol>
<li>Tampermonkey: Dashboard &rarr; "Check for userscript updates" so the filler is <b>v2026.12.03.3 or newer</b>.</li>
<li>Be <b>signed in to Built In</b> in this Chrome (builtin.com).</li>
<li>If Chrome blocks the second tab, click the pop-up icon in the address bar &rarr; "Always allow pop-ups from builtin.com" &rarr; press Resume in the Built In panel.</li></ol>
The Built In tab stays open and opens each job's Apply link in a second tab, one at a time. Ashby and Lever applications are
filled and submitted automatically (only when every required question is answered by your rules; CAPTCHAs pause). Other
sites (Greenhouse, Workday, ...) are recorded with their employer link. At the end press <b>Copy summary</b> in the Built In
panel and paste it into the chat.</div>
<p><a class="start" href="{H.escape(start)}" target="_blank" rel="noopener">START</a></p>
<ol>{lis}</ol></body></html>"""
out = os.path.join(R.SC, f"BUILTIN_AUTO_{stamp}_WIN.html"); open(out, "w").write(page)
json.dump([{k: j[k] for k in ("id", "u", "c", "t")} for j in pick], open(os.path.join(R.SC, f"builtin_queue_{stamp}.json"), "w"), indent=0)
print(f"{out}: {len(pick)} Built In jobs (start link {len(start)} chars)")
