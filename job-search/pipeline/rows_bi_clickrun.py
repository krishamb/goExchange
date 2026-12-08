"""rows_bi_clickrun.py [days=7] -> the applicant's Built In Click Run page (added 2026-12-03).

Applicant 2026-12-03 ~7:25 PM PT: "Please apply to all the builtin platform jobs ... Why can't you apply automatically".
Built In reveals each job's employer link only to signed-in visitors, so the run happens in the applicant's own Chrome
(ashby_fill/builtin.js inside the filler userscript, v2026.12.08.1+): START opens the first Built In job with the list in the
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
try: _LEDGER = json.load(open(os.path.join(g.JS, "applied_gmail.json")))["companies"]
except Exception: _LEDGER = {}
import re as _re
_ATS = _re.compile(r"(myworkdayjobs\.com|icims\.com|workable\.com|rippling\.com|applytojob\.com|zohorecruit\.com|ultipro\.com|jobvite\.com|greenhouse\.io|ashbyhq\.com|lever\.co|oraclecloud\.com|smartrecruiters\.com)", _re.I)
for x in R.load():
    u = (x.get("url") or "").split("?")[0]
    u = _re.sub(r"^https?://(www\.)?builtin(sf|nyc|la|boston|chicago|austin|colorado|seattle)\.(com|org)/job/", "https://builtin.com/job/", u)   # city sites share builtin.com's job ids
    if "builtin.com/job/" not in u or x.get("dropped") or (x.get("added") or "") < cut: continue
    pr = g.prior(x.get("company"))
    if x["id"] in _ex: continue
    if any(g.same_role(x.get("title"), t) for t in pr["roles"]): continue   # applied (Gmail ledger)
    # 2026-12-08: the applicant's 2-week rule (rows.posted) and the bots' cap (10 per company in 45 days, no level-bucket rule
    # since the applicant's 2026-12-03 "No rule ... I need at least 100"); rows whose employer link is already known
    # (ext_apply.py: apply_url off Built In) are listed with that link instead (BI_INCLUDE_RESOLVED=1 keeps them here).
    _d, _ = R.posted(x)
    if not _d or _d < time.strftime("%Y-%m-%d", time.gmtime(time.time() - float(os.environ.get("ROWS_POST_DAYS", "14")) * 86400)): continue
    if _ATS.search(x.get("apply_url") or "") and not os.environ.get("BI_INCLUDE_RESOLVED"): continue   # employer ATS already known: the cloud bots or the list take it
    _k = g.key(x.get("company")); _since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 45 * 86400))
    _n45 = sum(1 for dd in (_LEDGER.get(_k) or {}).get("dates", []) if str(dd)[:10] >= _since)
    if _k not in g.NO_LIMIT and _n45 >= int(os.environ.get("BI_CAP", "10")): continue   # company at the cap (applications in the last 45 days)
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
<li>Tampermonkey: Dashboard &rarr; "Check for userscript updates" so the filler is <b>v2026.12.08.1 or newer</b> (the Built In panel shows the version; if START shows nothing, open the filler in Tampermonkey and update it).</li>
<li>Your email is saved in the filler's <b>Setup (once)</b> (on any Ashby job page). Built In now asks for your first name, last name and email before it shows the employer's page; the filler answers that form for you once (name from your profile, email from Setup). No Built In sign-in is needed.</li>
<li>Pop-ups allowed for builtin.com (pop-up icon in the address bar &rarr; "Always allow pop-ups from builtin.com" &rarr; Resume in the Built In panel).</li></ol>
The Built In tab stays open and opens each job's Apply link in <b>its own tab</b>, one at a time. Ashby and Lever applications are
filled and submitted automatically, and so are Greenhouse ones (security codes read from your Gmail tab), only when every
required question is answered by your rules; CAPTCHAs pause; a submitted job's tab closes. On other sites (SmartRecruiters, iCIMS,
Workable, Rippling ...) the form is filled where the filler runs and that tab <b>stays open</b> for you to check and submit; sites the
filler does not run on (Workday, company pages) stay open too. At the end press <b>Copy summary</b> in the Built In panel and paste
it into the chat (the cloud bots apply to the Workday ones).</div>
<p><a class="start" href="{H.escape(start)}" target="_blank" rel="noopener">START</a></p>
<ol>{lis}</ol></body></html>"""
out = os.path.join(R.SC, f"BUILTIN_AUTO_{stamp}_WIN.html"); open(out, "w").write(page)
json.dump([{k: j[k] for k in ("id", "u", "c", "t")} for j in pick], open(os.path.join(R.SC, f"builtin_queue_{stamp}.json"), "w"), indent=0)
print(f"{out}: {len(pick)} Built In jobs (start link {len(start)} chars)")
