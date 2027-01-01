"""dbjobs.py <tag> [days=7] -> Deutsche Bank's own US openings (added 2027-01-01).

careers.db.com fills its job search from a public service without a key (api-deutschebank.beesite.de/search, the same request the page sends);
neither host has a robots.txt and the bank's legal pages say nothing about automated reading (read 2027-01-01). Two kinds of requests: the list
(one), then the text of each leadership role of the window (DB_GAP 2 s apart). Only Director / Managing Director / Head titles are opened: in an
investment bank a Vice President is a senior developer (applicant, 2026-12-19). Rows -> harvest/db_<tag>_raw.json, screened offline by harvest.py."""
import html, json, os, re, subprocess, sys, time, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import never_hosts
OUTD = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; GAP = float(os.environ.get("DB_GAP") or 2)
H = "api-deutschebank.beesite.de"; CUT = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - DAYS * 86400))
if never_hosts.swept(H) or never_hosts.swept("careers.db.com"): sys.exit("closed by never_hosts.py")
def get(u):
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36", "Accept": "application/json"}), timeout=40); return r.read().decode("utf-8", "replace")
q = {"LanguageCode": "en", "SearchParameters": {"FirstItem": 1, "CountItem": 300, "MatchedObjectDescriptor": ["PositionID", "PositionTitle", "PositionURI", "PositionLocation.CityName", "PublicationStartDate"],
     "Sort": [{"Criterion": "PublicationStartDate", "Direction": "DESC"}]}, "SearchCriteria": [{"CriterionName": "PositionLocation.Country", "CriterionValue": 231}]}
I = (json.loads(get(f"https://{H}/search/?data=" + urllib.parse.quote(json.dumps(q, separators=(",", ":"))))).get("SearchResult") or {}).get("SearchResultItems") or []
if not I: sys.exit("no postings in the answer: the service has changed")
LEAD = re.compile(r"(?i)\b(managing director|director|head of|chief|cto|cio|md)\b"); NOT = re.compile(r"(?i)associate director|assistant director"); rows = []; n = 0
for x in I:
    o = x.get("MatchedObjectDescriptor") or {}; d = str(o.get("PublicationStartDate") or "")[:10]; t = re.sub(r"\s+", " ", str(o.get("PositionTitle") or "")).strip(); pid = str(o.get("PositionID") or x.get("MatchedObjectId") or "")
    if d < CUT: continue
    n += 1
    if not LEAD.search(t) or NOT.search(t): continue
    time.sleep(GAP); pl = (o.get("PositionLocation") or [{}])[0]; jd = ""
    try: jd = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(str(json.loads(get(f"https://{H}/jobhtml/{pid}.json")).get("html") or "")))))
    except Exception as e: print("  no text for", pid, type(e).__name__)
    u = f"https://careers.db.com/professionals/search-roles/#/professional/job/{pid}"; m = re.search(r"\$\s?(\d{2,3},\d{3})\D{1,12}\$?\s?(\d{3},\d{3})", jd)
    rows.append(dict(ats="other", board="careers.db.com", company="Deutsche Bank", title=t, url=u, apply_url=u, ts=time.mktime(time.strptime(d + " UTC", "%Y-%m-%d %Z")) - time.timezone, locs=[str(pl.get("CityName") or "New York")], remote=False, wp="", emp="", pay=m.group(0) if m else "", jd=jd[:9000]))
    print(f"  {d} | {t[:90]} | {pl.get('CityName')} | {rows[-1]['pay']} | {u}")
rp = f"{OUTD}/db_{tag}_raw.json"; json.dump(rows, open(rp, "w")); print(f"dbjobs {tag}: {len(I)} US openings, {n} since {CUT}, {len(rows)} leadership titles")
if rows:
    r = subprocess.run([sys.executable, "harvest.py", f"db_{tag}", str(int(DAYS)), "all"], cwd=HERE, env={**os.environ, "HARVEST_ALL": "1", "HARVEST_FROM": rp, "GATES_NO_CAP": "1"}, capture_output=True, text=True, timeout=300); print((r.stdout + r.stderr)[-900:])
