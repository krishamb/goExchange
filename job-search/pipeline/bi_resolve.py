"""bi_resolve.py [days=7] -> the employer's own posting behind each Built In row (added 2026-12-03).

Applicant 2026-12-03 ~7:25 PM PT: "Please apply to all the builtin platform jobs ... Why can't you apply automatically".
Built In only lists jobs: its Apply button is /job/<slug>/<id>?handler=ApplyRedirect (robots.txt does not disallow it),
which answers with a redirect to the employer's own posting (Ashby, Lever, Greenhouse, Workday, iCIMS ...). One request
per row, WITHOUT following the redirect, gives that link; the employer's site itself is never fetched here. Rows already
applied to (Gmail ledger) or already resolved are skipped. Sequential, 2 s apart; the first 401 / 403 / 406 / 429 / 503
pauses builtin.com 24 h (blocks.json) and stops the run.
Output: <scratchpad>/harvest/bi_resolved_<stamp>.json ([{id, company, title, builtin_url, employer_url, host, ats}]).
Routing is a separate, reviewed step: Ashby / Lever links become one_click rows for the Click Run (submitted by the
applicant's own Chrome filler); the rest keep their Built In row, now with the employer link."""
import json, os, re, sys, time, urllib.request, urllib.error, urllib.parse
import never_hosts; never_hosts.stop("builtin.com")   # 2026-12-30
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g, rows as R
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
if not os.environ.get("BI_RESOLVE_FORCE"):   # 2026-12-07: every run since 2026-12-03 resolved 0 rows (signed-out ApplyRedirect -> builtin.com ?applyRequired=true); it only spends builtin.com requests
    raise SystemExit("bi_resolve.py: Built In shows employer links only to signed-in visitors (RULES.md); set BI_RESOLVE_FORCE=1 to run anyway")
OUTD = os.path.join(SC, "harvest"); os.makedirs(OUTD, exist_ok=True)
days = float(sys.argv[1]) if len(sys.argv) > 1 else 7
cut = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}
FORBID = re.compile(r"(^|\.)(indeed\.com|theladders\.com|a16z\.com|consider\.com|consider\.co|linkedin\.com)$", re.I)
BLK = os.path.join(HERE, "blocks.json")
try: BLOCKS = json.load(open(BLK))
except Exception: BLOCKS = {}
if time.time() < float(BLOCKS.get("builtin.com", {}).get("until", 0)): raise SystemExit("builtin.com is paused (blocks.json)")

class _NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
opener = urllib.request.build_opener(_NoRedir)

def ats_of(u):
    h = (urllib.parse.urlsplit(u).hostname or "").lower()
    if h == "jobs.ashbyhq.com": return "ashby"
    if h == "jobs.lever.co": return "lever"
    if h.endswith("greenhouse.io"): return "greenhouse"
    if h.endswith("myworkdayjobs.com") or h.endswith("myworkdaysite.com"): return "workday"
    if h.endswith("smartrecruiters.com"): return "smartrecruiters"
    if h.endswith("icims.com"): return "icims"
    if h.endswith("workable.com"): return "workable"
    return ""
def clean(u):   # drop tracking parameters, keep the rest (Greenhouse embeds need for= / token=)
    p = urllib.parse.urlsplit(u)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not re.match(r"(utm_|gh_src$|source$|src$|ref$|lever-source|lever-origin)", k, re.I)]
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, urllib.parse.urlencode(q), ""))

store = R.load()
todo = []
for x in store:
    u = x.get("url") or ""
    if "builtin.com/job/" not in u or x.get("dropped") or x.get("employer_url") or (x.get("added") or "") < cut: continue
    pr = g.prior(x.get("company"))
    if any(g.same_role(x.get("title"), t) for t in pr["roles"]): continue   # already applied (Gmail ledger)
    todo.append(x)
print(f"{len(todo)} Built In rows to resolve", flush=True)
out, n = [], 0
for x in todo:
    bu = x["url"].split("?")[0]
    req = urllib.request.Request(bu + "?handler=ApplyRedirect", headers=UA)
    loc, code = "", None
    try:
        r = opener.open(req, timeout=30); code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
        if e.code in (301, 302, 303, 307, 308): loc = urllib.parse.urljoin(bu, e.headers.get("Location") or "")
        elif e.code in (401, 403, 406, 429, 503):
            cur = json.load(open(BLK)); cur["builtin.com"] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            (json.dump(cur, open(BLK + ".tmp%d" % os.getpid(), "w"), indent=1), os.replace(BLK + ".tmp%d" % os.getpid(), BLK))   # 2026-12-18: atomic (a reader never sees a half-written file); print("  REFUSED", e.code, "builtin.com - paused 24 h; stopping", flush=True); break
    except Exception as e: code = type(e).__name__
    host = (urllib.parse.urlsplit(loc).hostname or "").lower() if loc else ""
    if loc and (FORBID.search(host) or "builtin.com" in host): loc_c = ""   # never a forbidden host; a Built In page is no employer link
    else: loc_c = clean(loc) if loc else ""
    out.append({"id": x["id"], "company": x["company"], "title": x["title"], "builtin_url": bu, "employer_url": loc_c, "host": host, "ats": ats_of(loc_c) if loc_c else "", "code": code})
    n += 1
    print(f"  {x['company'][:24]:24} | {x['title'][:50]:50} | {code} | {host or '-'}", flush=True)
    time.sleep(2)
stamp = time.strftime("%Y-%m-%d_%H%MZ", time.gmtime())
p = os.path.join(OUTD, f"bi_resolved_{stamp}.json"); json.dump(out, open(p, "w"), indent=1)
from collections import Counter
print(f"resolved {sum(1 for o in out if o['employer_url'])} of {n}: {dict(Counter(o['ats'] or (o['host'] or 'none') for o in out))} -> {p}")
