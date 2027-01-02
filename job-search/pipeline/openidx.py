"""openidx.py <tag> [days=7] [source,…] -> job indexes that read employers' own hiring systems and publish a search interface for AI assistants, open to any client, no account (added 2026-12-31).

Found in the official registry (registry.modelcontextprotocol.io). Why they matter: they also hold Workday, SmartRecruiters, ADP, iCIMS … postings, which refuse or are closed to my own readers, with the employer's own link and first day.
  oj   https://newopenjob.com/mcp      OpenJobs        role × level × country filters, 20 a page, 5 pages          (terms: personal use welcome, no bulk copying with automated tools)
  rz   https://api.rezifi.com/…        Rezifi          words + level + pay floor, 20 a page                        (terms: "searching for jobs through our public job search … within its limits, is not scraping")
  ds   https://destava.com/mcp         Destava         search by meaning, 20 a page, offset to 100                 (terms: open to AI agents without an account)
  rb   resumebooster.work              Resume Booster  words + place + pay, 10 a page without a key, daily quota   (robots.txt: "AI agents must use the connector", which is this address)
  sf   https://sixfigurework.com/mcp   Six Figure Work US roles with an employer-published base of $100K or more   (cite its addresses when results are shown)
  rs   https://remoshift.com/mcp       RemoShift       remote roles, 25 a call, no paging                           (link to detail_url and credit remoshift.com when results are shown)
  wk   https://jobs.workable.com/mcp   Workable        its own official interface, cursor                          (use its links exactly as returned)
  sj   https://api.startup.jobs/mcp    startup.jobs    startup roles, words in the title, country, published_after, 50 a page, no key ("Free, no account needed"; free tier = last 14 days). The website itself refuses
                                       scripts and stays closed; this address is what it publishes for AI assistants (https://startup.jobs/mcp). No employer link in the rows: find the posting on the employer's own board.
  fd   https://4dayweek.io/api/mcp     4dayweek.io     employers with shorter or flexible weeks, 25 a page; its robots.txt opens exactly this address (the website stays closed). Its rows link to its own page, not to the employer, and its day is the day it first saw the job (one of Nov 12 came as Dec 29): find the employer's own day first
  hm   https://mcp.himalayas.app/mcp   Himalayas       remote roles, 20 a page, answers as textOnly targeted searches with the applicant's own criteria, OI_GAP s apart (1.5), a few pages each: never page through a whole catalogue. The first 401 / 402 / 403 / 406 / 429 / 503 ends that source for the run and pauses its host 1 h.
Rows are screened offline by harvest.py; then mjmatch.py says which ones the employers' own boards already showed me. Read the employer's own posting before listing or applying.
Output: <scratchpad>/harvest/oi_<tag>_raw.json, oi_<tag>.json (kept)."""
import concurrent.futures as cf, datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import never_hosts as N; OUTD = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; BLK = os.path.join(HERE, "blocks.json")
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; GAP = float(os.environ.get("OI_GAP") or 1.5); PAGES = int(os.environ.get("OI_PAGES") or 3); START = int(os.environ.get("OI_START") or 0)   # OI_START=4 goes on where a run with OI_PAGES=4 stopped
URL = {"oj": "https://newopenjob.com/mcp", "rz": "https://api.rezifi.com/mcp", "ds": "https://destava.com/mcp", "rb": "https://bwhdazbotpblihdxcmho.supabase.co/functions/v1/agent-mcp",
       "sf": "https://sixfigurework.com/mcp", "rs": "https://remoshift.com/mcp", "wk": "https://jobs.workable.com/mcp", "hm": "https://mcp.himalayas.app/mcp", "sj": "https://api.startup.jobs/mcp", "fd": "https://4dayweek.io/api/mcp"}
WHICH = sys.argv[3].split(",") if len(sys.argv) > 3 else list(URL)
LEAD = ["director of engineering", "director software engineering", "senior director engineering", "vp engineering", "head of engineering", "chief technology officer", "chief information officer", "chief architect", "director data", "director AI", "head of AI",
        "director architecture", "director platform", "director product management", "vp technology", "senior engineering manager", "engineering manager", "senior manager software engineering", "digital assets"]
IC = ["distinguished engineer", "principal software engineer", "staff software engineer", "principal engineer", "enterprise architect", "principal architect", "AI architect", "solutions architect", "software architect", "data architect", "lead software engineer",
      "forward deployed engineer", "member of technical staff", "AI engineer", "blockchain engineer", "principal product manager", "principal data engineer"]
MORE = ["director technology", "technology director", "executive director technology", "managing director technology", "IT director", "director of applications", "director information technology", "director product AI", "vp product", "chief product officer", "chief data officer", "chief digital officer", "chief AI officer",
        "vp data", "vp AI", "head of data", "head of platform", "head of technology", "head of architecture", "head of product", "senior director product", "director machine learning", "director digital", "director innovation technology", "director payments technology", "director cloud", "senior director technology",
        "engineering lead", "technical lead", "tech lead AI", "lead AI engineer", "lead data engineer", "lead architect", "cloud architect", "platform architect", "integration architect", "senior solutions architect", "senior principal engineer", "senior staff engineer", "generative AI engineer", "agentic AI", "machine learning engineer senior",
        "senior software engineer C++", "low latency", "trading systems", "tokenization", "web3", "crypto", "senior backend engineer", "senior platform engineer", "senior AI engineer", "senior data engineer", "senior product manager AI", "technical product manager", "senior manager engineering", "manager software development", "manager data engineering"]
if os.environ.get("OI_MORE"): LEAD, IC = MORE, []      # the second half of the phrases (once a day is enough; the first half finds most)
if os.environ.get("OI_PHR"): LEAD, IC = os.environ["OI_PHR"].split("|"), []
SJQ = ["director", "vice president", "vp", "head of", "chief", "cto", "engineering manager", "engineering lead", "architect", "principal", "distinguished", "staff engineer", "staff software", "lead engineer", "lead software", "tech lead", "technical lead", "forward deployed", "member of technical staff",
       "founding", "senior software engineer", "senior backend", "senior full stack", "senior machine learning", "senior ai", "senior data engineer", "senior platform", "ai engineer", "applied ai", "blockchain", "crypto", "payments", "trading", "c++", "rust", "product manager", "software engineering manager"]
class Stop(Exception): pass
txt = lambda h: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(h or "")))).strip()
def ts(s):
    try: return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00") + ("T08:00:00+00:00" if len(str(s)) == 10 else "")).timestamp()
    except ValueError: return 0
class Client:
    def __init__(s, url): s.url, s.sid, s.n, s.asked = url, None, 0, 0; s.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "personal-job-search", "version": "1.0"}})
    def post(s, body):
        h = {"User-Agent": "Claude-User (personal job search)", "Content-Type": "application/json", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18", **({"Mcp-Session-Id": s.sid} if s.sid else {})}
        for w in (10, 40, 0):
            try:
                with urllib.request.urlopen(urllib.request.Request(s.url, data=json.dumps(body).encode(), headers=h), timeout=70) as r: s.sid = r.headers.get("Mcp-Session-Id") or s.sid; return r.read().decode("utf-8", "replace"), r.headers.get("Content-Type", "")
            except urllib.error.HTTPError as e:
                if e.code in (401, 402, 403, 406, 429, 503):
                    host = s.url.split("/")[2]; b = json.load(open(BLK)); b[host] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "openidx.py"}; json.dump(b, open(BLK + ".oi", "w"), indent=1); os.replace(BLK + ".oi", BLK); raise Stop(f"HTTP {e.code}")
                if e.code not in (500, 502, 504) or not w: raise Stop(f"HTTP {e.code}")
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if not w: raise Stop(repr(e)[:80])
            time.sleep(w)
    def call(s, m, p=None):
        s.n += 1; t, ct = s.post({"jsonrpc": "2.0", "id": s.n, "method": m, "params": p or {}}); d = {}
        for l in ([l[5:] for l in t.splitlines() if l.startswith("data:")] if "event-stream" in ct else [t]):
            d = json.loads(l)
            if d.get("id") == s.n: break
        if "error" in d: raise Stop(str(d["error"])[:200])
        return d.get("result") or {}
    def search(s, **a):
        for w in (6, 20, 60, 0):   # "busy, ask again in a few seconds" is an answer, not a refusal
            time.sleep(GAP); s.asked += 1; r = s.call("tools/call", {"name": "search_jobs", "arguments": {k: v for k, v in a.items() if v is not None}}); x = r.get("structuredContent"); t = " ".join(c.get("text", "") for c in r.get("content") or [])
            if x is None:
                try: x = json.loads(t)
                except ValueError: x = {"text": t}
            m = str(x.get("text", "")); m = m if len(m) < 500 else ""   # only a short answer is a message; long ones are lists of jobs
            if re.search(r"(?i)\b(busy|try again|ask again)\b", m) and w: time.sleep(w); continue
            if re.search(r"(?i)daily (allowance|limit)|quota|limit reached", m): raise Stop(m[:160])
            return x
        return x
money = lambda a, b: f"${int(a):,} - ${int(b or a):,}" if a else ""
def row(ats, c, t, u, day, loc, remote=False, wp="", pay="", jd="", own=""): return dict(ats=ats, board=ats, company=txt(c), title=txt(t), url=own or u, ts=ts(day), locs=[loc or ""] if not remote else ["Remote, " + (loc or "US")], remote=remote, wp="Remote" if remote else wp, emp="", pay=pay, jd=txt(jd)[:3000], seen_at=u)
def oj(c, put):
    if os.environ.get("OI_DEEP"):   # the index's own categories and levels instead of title phrases: remote US, then the Bay Area's and New York's cities (2027-01-02: a phrase search had missed a fitting "Sr. Technical Architect")
        LV = ("senior", "staff", "principal", "lead", "manager", "director", "executive"); RL = ("software-engineering", "ai-ml", "data", "devops", "product")
        Q = [dict(role=r, level=l, workplace="remote", type="full-time") for r in RL for l in LV] + [dict(query=c_, role=r, level=l, type="full-time") for c_ in ("San Francisco", "New York") for r in RL for l in LV] + [dict(query=c_, role=r, type="full-time") for c_ in ("San Jose", "Palo Alto", "Mountain View", "Sunnyvale", "Santa Clara", "Redwood City", "San Mateo", "Menlo Park", "Oakland", "Jersey City") for r in RL]
    elif os.environ.get("OI_MORE") or os.environ.get("OI_PHR"): Q = [dict(query=q) for q in LEAD]
    else: Q = [dict(role=r, level=l) for r in ("software-engineering", "ai-ml", "data", "devops", "product") for l in ("director", "executive", "principal", "staff", "manager", "lead")] + [dict(query=q) for q in ("architect", "forward deployed", "chief technology officer", "chief information officer", "head of engineering", "digital assets", "blockchain", "member of technical staff", "vp technology")]
    for a in Q:
        for p in range(1, 6 if a.get("level") in ("director", "executive", "principal") else PAGES + 1):
            d = c.search(country="US", posted_within="7d" if DAYS > 1 else "24h", limit=20, page=p, **a); J = d.get("jobs") or d.get("results") or next((v for v in d.values() if isinstance(v, list)), [])
            for j in J:
                y = j.get("pay") or {}; k = 2080 if y.get("period") == "hour" else 1; wp = j.get("workplace") or ""
                put(row("oj", j.get("company") if isinstance(j.get("company"), str) else (j.get("company") or {}).get("name"), j.get("title"), j.get("url") or "", j.get("posted") or j.get("posted_at") or "", j.get("location"), wp == "remote", wp.capitalize(), money((y.get("min") or 0) * k, (y.get("max") or 0) * k), j.get("summary") or j.get("snippet") or "", j.get("apply_url") or ""))
            if not d.get("has_more") or len(J) < 20: break
def rz(c, put):
    for q in LEAD + IC:
        for extra in (dict(remote=True), dict(query=q + " in San Francisco Bay Area"), dict(query=q + " in New York")):
            for p in range(START + 1, PAGES + 1):
                d = c.search(**{"query": q, "country": "US", "posted_within_days": max(1, int(DAYS)), "min_pay": 180000, "pay_currency": "USD", "limit": 20, "page": p, **extra}); J = d.get("jobs") or next((v for v in d.values() if isinstance(v, list) and v and isinstance(v[0], dict)), [])
                if d.get("closest"): break   # nothing meets the whole search; these are only near matches
                for j in J:
                    y = j.get("pay") or {}; y = y if isinstance(y, dict) else {}; u = j.get("applyUrl") or j.get("url") or ""
                    put(row("rz", j.get("company"), j.get("title"), "rz:" + str(j.get("id") or ""), j.get("postedAt") or j.get("firstSeenAt") or "", "; ".join(j.get("locations") or []), bool(j.get("remote")), "", money(y.get("min"), y.get("max")), j.get("summary") or "", u))
                if not d.get("nextPage") or len(J) < 20: break
def ds(c, put):
    for q in LEAD + IC:
        for loc, rem in ((None, True), ("San Francisco Bay Area", None), ("New York", None)):
            for off in range(20 * START, min(101, 20 * PAGES), 20):
                d = c.search(query=q, location=loc or "United States", remote=rem, fresh_days=max(1, int(DAYS)), limit=20, offset=off); J = d.get("jobs") or d.get("results") or next((v for v in d.values() if isinstance(v, list) and v and isinstance(v[0], dict)), [])
                for j in J: put(row("ds", j.get("company"), j.get("title"), j.get("apply_url") or "", j.get("first_seen") or "", j.get("location"), bool(j.get("remote")), "", j.get("pay") if isinstance(j.get("pay"), str) else "", j.get("snippet") or "", j.get("apply_url") or ""))
                if d.get("next_offset") is None or len(J) < 20: break
def rb(c, put):
    for q in LEAD + IC:
        for a in (dict(remote=True, country="US"), dict(location="San Francisco Bay Area"), dict(location="NYC")):
            for off in range(10 * START, min(201, 10 * PAGES), 10):
                d = c.search(query=q, maxAgeDays=max(1, int(DAYS)), salaryMin=180000, includeUnstatedPay=True, excludeAgencies=True, sort="newest", limit=10, offset=off, **a); J = d.get("jobs") or []
                for j in J: put(row("rb", j.get("company"), j.get("title"), "rb:" + str(j.get("id") or ""), j.get("postedAt") or "", j.get("location"), bool(j.get("remote")), (j.get("workMode") or "").capitalize(), money(j.get("salaryMinAnnual"), j.get("salaryMaxAnnual")), "", j.get("applyUrl") or ""))
                if not d.get("hasMore") or len(J) < 10: break
def sf(c, put):
    PL = [dict(workplace="remote")] + [dict(metro=m) for m in SFM]
    for q in LEAD + IC:
        for a in PL:
            cur = None
            for _ in range(PAGES):
                d = c.search(q=q, min_salary=140000, sort="newest", limit=25, cursor=cur, **a); J = d.get("jobs") or next((v for v in d.values() if isinstance(v, list) and v and isinstance(v[0], dict)), []); old = 0
                for j in J:
                    day = j.get("first_observed_at") or ""; old += ts(day) < time.time() - (DAYS + 1) * 86400; wp = (j.get("workplace") or "").capitalize()
                    put(row("sf", j.get("employer"), j.get("title"), j.get("url") or "", day, j.get("location") if isinstance(j.get("location"), str) else json.dumps(j.get("location") or ""), wp == "Remote", wp if wp != "Unknown" else "", money(j.get("salary_min"), j.get("salary_max")), "", j.get("employer_apply_url") or ""))
                cur = d.get("next_cursor") or (d.get("pagination") or {}).get("next_cursor")
                if not cur or old: break   # newest first: once an older one shows, the week is complete
SFM = ["san-francisco-ca", "san-jose-ca", "new-york-ny"]
def rs(c, put):
    for q in LEAD + IC:
        d = c.search(query=q, country="US", posted_within_days=max(1, int(DAYS)), sort="newest", limit=25)
        for j in d.get("jobs") or []:
            n = [int(x.replace(",", "")) for x in re.findall(r"\d[\d,]{4,}", str(j.get("salary") or ""))]
            put(row("rs", j.get("company"), j.get("title"), j.get("detail_url") or "", j.get("posted_at") or "", j.get("location"), True, "", money(n[0], n[-1]) if n else "", "", j.get("apply_url") or ""))
def wk(c, put):   # its rows carry no day; day_range keeps them inside the week, so "yesterday" is only a place holder: settle the true day on the posting
    for q in LEAD + IC:
        for a in (dict(location="United States", workplace=["remote"]), dict(location="San Francisco Bay Area, California"), dict(location="New York, New York")):
            tok = None
            for _ in range(PAGES):
                d = c.search(query=q, day_range=max(1, int(DAYS)), employment_type=["full"], pageToken=tok, **a); J = d.get("jobs") or next((v for v in d.values() if isinstance(v, list) and v and isinstance(v[0], dict)), [])
                for j in J:
                    co = j.get("company"); co = co.get("title") or co.get("name") if isinstance(co, dict) else co; L = j.get("location") or j.get("locations") or ""; L = "; ".join(x if isinstance(x, str) else ", ".join(str(x.get(k)) for k in ("city", "subregion", "countryName") if x.get(k)) for x in (L if isinstance(L, list) else [L])); w = str(j.get("workplace") or "")
                    put(row("wk", co, j.get("title"), j.get("url") or j.get("shareUrl") or "", j.get("created") or j.get("publishedAt") or j.get("updated") or time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400)), L, w == "remote", "Hybrid" if w == "hybrid" else "On-site" if w == "on_site" else "", "", j.get("description") or ""))
                tok = d.get("nextPageToken")
                if not tok: break
def hm(c, put):
    for q in LEAD + IC:
        for p in range(START + 1, PAGES + 1):
            t = str(c.search(keyword=q, country="United States", type="full-time", salary_min=180000, salary_required=False, hide_ai_training=True, sort="recent", page=p).get("text") or ""); B = [b for b in re.split(r"\n---\n", t) if "\U0001F680" in b]; old = 0
            for b in B:
                g = lambda rx: (re.search(rx, b) or [None, ""])[1].strip(); day = g(r"Posted (\d{4}-\d\d-\d\d)"); old += ts(day) < time.time() - (DAYS + 1) * 86400; pay = [int(x.replace(",", "")) for x in re.findall(r"\$?(\d{2,3},\d{3})", g(r"\U0001F4B5([^\n]*)"))]
                put(row("hm", g(r"\U0001F3E2 ([^\n]+)"), g(r"\U0001F680 \*\*(.+?)\*\*"), g(r"(https://himalayas\.app/companies/[^\s?]+/jobs/[^\s?]+)"), day, g(r"\n[^\n]*\u2022 ([^\n]*)\n\U0001F4C5") or "United States", True, "", money(pay[0], pay[-1]) if pay else "", ""))
            if old or len(B) < 10: break
def sj(c, put):
    for q in (LEAD + IC if os.environ.get("OI_PHR") else [] if os.environ.get("OI_MORE") else SJQ):
        cur = None
        for _ in range(max(PAGES, 6)):
            d = c.search(q=q, country="US", posted_after=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - (DAYS + 1) * 86400)), limit=50, cursor=cur)
            for j in d.get("jobs") or []:
                if j.get("employment_type") not in (None, "full-time"): continue
                L = j.get("location") or {}; w = j.get("workplace_type") or ""; n = [int(x.replace(",", "")) for x in re.findall(r"\d{2,3},\d{3}", str(j.get("salary") or ""))]; co = j.get("company") or {}
                put(dict(row("sj", co.get("name"), j.get("title"), (j.get("url") or "").split("?")[0], j.get("published_at") or "", ", ".join(x for x in (L.get("city"), L.get("state"), L.get("country_code")) if x), w == "remote", w.capitalize(), money(n[0], n[-1]) if n else "", ""),
                         site=(co.get("website_url") or ""), own_day=str(j.get("published_at") or "")[11:19] == "00:00:00"))   # published_at at midnight = the employer's own day; any other time = the minute startup.jobs read it (Y Combinator startups mostly): no posting day
            cur = d.get("next_cursor")
            if not (d.get("has_more") and cur): break
def fd(c, put):
    for q in ([dict(query=x) for x in LEAD + IC] if os.environ.get("OI_PHR") else [] if os.environ.get("OI_MORE") else [dict(category=a, level=l) for a in ("engineering", "product", "data", "devops") for l in ("senior", "lead", "executive")]):
        for p in range(1, max(PAGES, 4) + 1):
            d = c.search(country="United States", posted_after_days=max(1, int(DAYS)), limit=25, page=p, **q)
            for j in d.get("jobs") or []:
                y = j.get("salary") or {}; k = 2080 if y.get("period") == "hour" else 1; w = j.get("work_arrangement") or ""; L = "; ".join(", ".join(x for x in (l.get("city"), l.get("state"), l.get("country")) if x) for l in j.get("locations") or [])
                put(row("fd", j.get("company"), j.get("title"), j.get("url") or "", j.get("posted_at") or "", L, w == "remote", w.capitalize(), money((y.get("lower") or 0) * k, (y.get("upper") or 0) * k), ""))
            if not d.get("has_more"): break
def one(s):
    out = {}; host = URL[s].split("/")[2]; why = "ok"; c = None
    if time.time() < float((json.load(open(BLK)).get(host) or {}).get("until", 0) or 0): return s, out, "paused", 0
    def put(x):
        h = x["url"].split("/")[2] if x["url"].count("/") > 2 else ""
        if h != "jobs.lever.co" and s not in ("sj", "fd") and N.never(h): return   # a site whose terms or refusal keep my own readers out stays out here too: no detour (Lever's own API is open)
        if x["url"] and x["title"] and x["ts"] > time.time() - (DAYS + 1) * 86400: out.setdefault(x["url"], x)
        if len(out) % 50 == 0: json.dump(list(out.values()), open(OUTD + f"oi_{tag}_{s}_part.json", "w"))
    try: c = Client(URL[s]); globals()[s](c, put)
    except Stop as e: why = "stopped: " + str(e)
    json.dump(list(out.values()), open(OUTD + f"oi_{tag}_{s}_part.json", "w")); print(f"{s}: {len(out)} postings, {c.asked if c else 0} searches | {why}", flush=True); return s, out, why, 0
def main():
    with cf.ThreadPoolExecutor(8) as ex: R = list(ex.map(one, WHICH))
    raw = {}; [raw.setdefault(u, x) for _, o, _, _ in R for u, x in o.items()]; rp = OUTD + f"oi_{tag}_raw.json"; json.dump(list(raw.values()), open(rp, "w")); print(f"openidx: {len(raw)} postings of the last {DAYS:.0f} days", flush=True)
    env = dict(os.environ, HARVEST_FROM=rp); [env.setdefault(k, v) for k, v in (("GATES_NO_CAP", "1"), ("HARVEST_ALL", "1"), ("HARVEST_UNLEVELED", "1"), ("HARVEST_UNLEV_BAY", "180000"))]
    r = subprocess.run([sys.executable, "-W", "ignore", os.path.join(HERE, "harvest.py"), f"oi_k_{tag}", str(DAYS), "all"], env=env, cwd=HERE, capture_output=True, text=True); [print(l[:700]) for l in (r.stdout or "").splitlines() if l.startswith("harvest ")]
    if r.returncode: print("screen failed:", (r.stderr or "")[-400:]); sys.exit(1)
    kp = OUTD + f"oi_k_{tag}.json"; os.path.exists(kp) and os.replace(kp, OUTD + f"oi_{tag}.json")
if __name__ == "__main__": main()
