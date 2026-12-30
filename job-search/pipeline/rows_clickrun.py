"""rows_clickrun.py [days=7] -> the applicant's Click Run page (Ashby / Lever) from rows.json (added 2026-11-30).

Writes the live one_click rows (not dropped, not in the Gmail ledger, added in the last <days> days) as a click-run
queue (batches/ashby_all.json format), then runs ../make_click_run.py on it: the page's START button hands the whole
queue to the applicant's Tampermonkey filler (ashby_fill.user.js), which fills and submits each role in the
applicant's own Chrome, paced, pausing on any CAPTCHA for the applicant. Nothing is submitted from the cloud.
Contact details are NOT put in the page (no me.json here): the filler uses what the applicant saved in its Setup panel.
Output: <scratchpad>/ASHBY_AUTO_<stamp>_WIN.html"""
import calendar, json, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import rows as R
days = float(sys.argv[1]) if len(sys.argv) > 1 else 7
cut = time.strftime("%Y-%m-%dT00:00:00Z", time.gmtime(time.time() - 8 * 3600 - days * 86400))   # 2026-12-29: whole days counted in Pacific time, as in am_cards.py
q = []
_ex = set()   # CLICKRUN_EXCLUDE=<queue.json,...>: leave out rows already on an earlier Click Run page (a supplemental page)
import glob
_exv = os.environ.get("CLICKRUN_EXCLUDE")   # default (2026-12-01): every earlier Click Run queue in the scratchpad; "none" turns it off
_exf = sorted(glob.glob(os.path.join(R.SC, "clickrun_queue_*.json"))) if _exv is None else ([] if _exv == "none" else _exv.split(","))
for f in _exf:
    if f: _ex |= {r.get("tag") for r in json.load(open(f))}
for x in R.load():
    # 2026-12-21: x["requeue"] puts a re-released row back on the NEXT page once, even if it sat on an earlier page or was
    # added before <days>; the flag is cleared once that page is built (it never repeats on later pages)
    _rq = bool(x.get("requeue"))
    if x["id"] in _ex and not _rq: continue
    if x["route"] != "one_click" or x.get("dropped") or (x["added"] < cut and not _rq) or R.applied(x): continue
    # applicant 2026-12-08: only roles posted in the last 14 days (ROWS_POST_DAYS), by the employer's own date (rows.posted);
    # undated rows are left out unless ROWS_KEEP_UNDATED=1, the same rule as rows.py build and rows_bi_clickrun.py
    _d, _ = R.posted(x); _pd = float(os.environ.get("ROWS_POST_DAYS", "7"))
    # 2026-12-21: the applicant released roles held only by the 7-day rule ("Apply to held roles"); x["released"] marks them
    if _pd and not x.get("released") and ((not _d and not os.environ.get("ROWS_KEEP_UNDATED")) or (_d and _d < time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - _pd * 86400)))): continue
    m = re.search(r"Posted (\d{4}-\d{2}-\d{2})", x.get("note") or "")
    ts = calendar.timegm(time.strptime(m.group(1), "%Y-%m-%d")) if m else calendar.timegm(time.strptime(x["added"], "%Y-%m-%dT%H:%M:%SZ"))
    loc = re.search(r"\); ([^;]+);", x.get("note") or "")
    q.append({"ats": x.get("ats") or "ashby", "company": x["company"], "title": x["title"], "url": x["url"], "loc": (loc.group(1) if loc else "")[:60],
              "posted_ts": ts, "priority": (len(R._RANK) - R.rank(x["title"])) * 10 + (3 - R.industry_rank(x)) + (4 if _pd and not x.get("released") and _d == time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - _pd * 86400)) else 0),   # 2026-12-16: level first, then finance > crypto > AI; 2026-12-30: within a level, roles on their last day inside the window first
              "tag": x["id"],
              "level_rule": "relaxed (RULES.md: Senior / Staff / Principal IC and leadership all qualify)"})
stamp = time.strftime("%Y-%m-%d_%H%MZ", time.gmtime())
qp = os.path.join(R.SC, f"clickrun_queue_{stamp}.json"); json.dump(q, open(qp, "w"), indent=1)
out = f"ASHBY_AUTO_{stamp}_WIN.html"
env = dict(os.environ, ASHBY_QUEUE=qp, JOBS_DIR=R.SC, CLICK_RUN_OUT=out, MULTIROLE="1")
env.pop("AKF_EMAIL", None); env.pop("AKF_PHONE", None); env.pop("AKF_ZIP", None)
r = subprocess.run([sys.executable, os.path.join(HERE, "..", "make_click_run.py")], env=env, capture_output=True, text=True)
print(r.stdout.strip(), r.stderr.strip()[-2000:])
print(os.path.join(R.SC, out), f"({len(q)} queued)")
if r.returncode == 0:
    _ids = {e["tag"] for e in q}; _rows = R.load(); _n = 0
    for x in _rows:
        if x.get("requeue") and x["id"] in _ids: x.pop("requeue", None); _n += 1
    if _n: R.save(_rows); print(f"requeue flags cleared: {_n}")
