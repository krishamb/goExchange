"""dejobs.py <tag> [days=7] ["phrase|phrase"] -> National Labor Exchange search (dejobs.org; added 2026-12-28).

dejobs.org republishes ~2 million postings that employers feed it directly (Workday, iCIMS, Taleo, SuccessFactors, Oracle, Phenom...
customers, many of them in none of our other sources). robots.txt: "Allow: /", only /*feed/ and /*feeds/ are closed. This reads the
search the site's own page uses (/api/v1/solr/search?q="<title>"&location=<place>&r=<miles>&sort=date&page=<n>, 15 a page, with employer,
date, place and full text) newest first and stops a query at the first page older than the window. Then harvest.py itself screens the
rows offline (HARVEST_FROM). DJ_GAP (1.5 s), DJ_PAGES (12). The first 401 / 403 / 406 / 429 / 503 pauses dejobs.org for 1 h in blocks.json
and ends the run; finished queries are kept (harvest/dj_<tag>_done.json), so the same command continues.
"url" is the job page; "apply_url" (rr.jobsyn.org/<guid>) forwards to the employer's own posting: open it once per fit, check the
employer's date and place, and make the row with the employer's link.
Output: harvest/dj_<tag>_raw.json and harvest/djs_<tag>.json (kept rows)."""
import datetime, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"; HOST = "dejobs.org"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7
Q = sys.argv[3].split("|") if len(sys.argv) > 3 else ["director of engineering", "director engineering", "director software engineering", "vp engineering", "vice president engineering", "vice president software", "head of engineering", "chief technology officer", "engineering director", "director of software", "senior director engineering",
    "director of technology", "director ai", "director artificial intelligence", "head of ai", "director data engineering", "director data platform", "director product management", "vp product", "vice president technology", "director architecture", "software engineering manager", "engineering manager", "manager software engineering", "manager software development", "software development manager",
    "senior manager software", "manager data engineering", "enterprise architect", "solutions architect", "software architect", "data architect", "cloud architect", "ai architect", "principal architect", "application architect", "technical architect", "principal software engineer", "principal engineer", "staff software engineer", "staff engineer", "distinguished engineer", "lead software engineer",
    "lead engineer", "technical lead", "tech lead", "senior software engineer", "senior software developer", "senior backend engineer", "senior data engineer", "lead data engineer", "principal data engineer", "ai engineer", "machine learning engineer", "forward deployed engineer", "principal product manager", "senior product manager", "group product manager", "product manager ai", "blockchain", "digital assets", "payments engineer", "platform engineer", "generative ai", "agentic ai",
    "vp of engineering", "vice president of engineering", "head of technology", "head of software", "head of platform", "head of data", "chief information officer", "chief data officer", "chief architect", "managing director technology",
    "director enterprise architecture", "director cloud", "director product", "vice president data", "senior engineering manager", "senior manager engineering", "software engineering lead", "lead architect", "principal ai engineer", "principal software architect", "lead ai engineer", "ai lead", "quantitative developer", "c++"]   # 2026-12-31: the last 24 phrases added
PLACES = [("Remote", None), ("San Francisco, CA", 50), ("New York, NY", 25)]
BLK = os.path.join(HERE, "blocks.json"); GAP = float(os.environ.get("DJ_GAP") or 1.5); MAXP = int(os.environ.get("DJ_PAGES") or 12); CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "NO"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
class Stop(Exception): pass
def get(u):
    time.sleep(GAP)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36", "Accept": "application/json", "x-origin": HOST, "Referer": f"https://{HOST}/jobs/"}), timeout=45) as r: return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "dejobs.py"}
            tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise Stop(f"refused {e.code}")
        return None
    except Exception: return None
def ts(s):
    try: return datetime.datetime.fromisoformat((s or "").replace("Z", "+00:00")).timestamp()
    except ValueError: return 0
PAY = re.compile(r"\$\s?(\d{2,3}(?:,\d{3})+|\d{2,3}[kK])(?:\.\d+)?\s*(?:-|–|—|to|and)\s*\$?\s?(\d{2,3}(?:,\d{3})+|\d{2,3}[kK])")
rp, dp = f"{OUTD}/dj_{tag}_raw.json", f"{OUTD}/dj_{tag}_done.json"
raw = {x["guid"]: x for x in json.load(open(rp))} if os.path.exists(rp) else {}; done = set(json.load(open(dp))) if os.path.exists(dp) else set()
def save(): [(json.dump(o, open(p + ".tmp", "w")), os.replace(p + ".tmp", p)) for o, p in ((list(raw.values()), rp), (sorted(done), dp))]
st = {"asked": 0, "seen": 0, "title": 0}; stop = "no refusal"; seen = set()
try:
    for q in Q:
        for pl, r in PLACES:
            k = f"{q}|{pl}"
            if k in done: continue
            for n in range(1, MAXP + 1):
                a = {"q": f'"{q}"', "location": pl, "sort": "date", "page": n}
                if r: a["r"] = r
                d = get(f"https://{HOST}/api/v1/solr/search?" + urllib.parse.urlencode(a)); st["asked"] += 1; J = (d or {}).get("jobs") or []; old = 0
                for j in J:
                    t = ts(j.get("date_new"))
                    if t < CUT: old += 1; continue
                    if j["guid"] in seen: continue
                    seen.add(j["guid"]); st["seen"] += 1; ti = j.get("title_exact") or ""
                    if not ns["ENG"].search(ti) or ns["NO"].search(ti): continue
                    st["title"] += 1; loc = j.get("location_exact") or ""; jd = re.sub(r"\s+", " ", j.get("description") or ""); m = PAY.search(jd); rem = bool(re.search(r"\bremote|virtual|telework|work from home", loc, re.I)) and (j.get("country_short_exact") or "USA") == "USA"
                    raw[j["guid"]] = dict(ats="other", board=j.get("company_exact") or "", company=j.get("company_exact") or "", title=ti, url=f"https://{HOST}/{(j.get('city_slab_exact') or 'x/').split('/')[0]}/{j.get('title_slug') or 'job'}/{j['guid']}/job/", apply_url=f"https://rr.jobsyn.org/{j['guid']}", guid=j["guid"], reqid=j.get("reqid") or "",
                        ts=t, locs=[loc + (", " + j["country_exact"] if j.get("country_short_exact") not in (None, "USA") else "")], remote=rem, wp="Remote" if rem else "", emp="", pay=m.group(0) if m else "", jd=jd)
                if not J or old == len(J) or old and n > 1 or not (d.get("pagination") or {}).get("has_more_pages"): break
            done.add(k)
        if Q.index(q) % 5 == 4: save(); print(f"  ... {Q.index(q) + 1}/{len(Q)} titles", st, flush=True)
except Stop as e: stop = str(e)
save(); print(f"dejobs {tag}: {len(raw)} postings with a fitting title | {stop} | {st}")
r = subprocess.run([sys.executable, "harvest.py", f"djs_{tag}", str(int(DAYS)), "all"], cwd=HERE, env={"HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000", **os.environ, "HARVEST_FROM": rp, "GATES_NO_CAP": "1"}, capture_output=True, text=True, timeout=300); print((r.stdout + r.stderr)[-3000:])
