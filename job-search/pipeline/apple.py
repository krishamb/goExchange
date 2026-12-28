"""apple.py <tag> [days=7] ["term|term|..."] -> Apple's own careers site (added 2026-12-28).

jobs.apple.com has no robots.txt; its search page carries the results as data (20 a page, newest first with sort=newest). One page per
search term and place, AP_GAP (5 s) apart; titles pass harvest.py's rules, fresh ones are opened for text, date and pay. The first
401 / 403 / 406 / 429 / 503 pauses jobs.apple.com for 1 h in blocks.json. Applying needs the applicant's Apple Account: Apply Myself.
Rows -> <scratchpad>/harvest/ap_<tag>.json (read each before rows_ingest.py; the two-per-company limit applies)."""
import calendar, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g
OUTD = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest"; BLK = os.path.join(HERE, "blocks.json"); HOST = "jobs.apple.com"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; GAP = float(os.environ.get("AP_GAP") or 5); CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400
TERMS = sys.argv[3].split("|") if len(sys.argv) > 3 else ["engineering manager", "director software", "software architect", "AI platform", "agentic", "generative AI", "payments engineering", "distributed systems", "product manager AI"]
PLACES = ["santa-clara-valley-cupertino-SCV", "san-francisco-bay-area-SFMETRO", "new-york-city-NYC"]
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "NO"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
class Stop(Exception): pass
def data(u):
    time.sleep(GAP)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}), timeout=40) as r: b = r.read().decode("utf8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "apple.py"}
            tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise Stop(f"refused {e.code}")
        return {}
    except Exception: return {}
    m = re.search(r'__staticRouterHydrationData\s*=\s*JSON\.parse\("(.*?)"\);', b, re.S)
    return json.loads(json.loads('"' + m.group(1) + '"')).get("loaderData") or {} if m else {}
day = lambda s: calendar.timegm(time.strptime(s, "%b %d, %Y")) if s else 0
found, keep, stop = {}, [], "no refusal"
try:
    for pl in PLACES:
        for q in TERMS:
            r = (data(f"https://{HOST}/en-us/search?" + urllib.parse.urlencode({"search": q, "sort": "newest", "location": pl})).get("search") or {}).get("searchResults") or []
            for x in r:
                if day(x.get("postingDate")) >= CUT: found.setdefault(x["positionId"], x)
        print(f"  {pl}: {len(found)} fresh so far", flush=True)
    for i, x in found.items():
        t = x["postingTitle"].strip()
        if not ns["ENG"].search(t) or ns["NO"].search(t) or not g.allow("Apple", t, f"https://{HOST}/en-us/details/{i}")[0]: continue
        d = data(f"https://{HOST}/en-us/details/{i}").get("jobDetails") or {}; j = d.get("jobsData") or d; b = re.sub(r"\s+", " ", " ".join(str(j.get(k) or "") for k in ("jobSummary", "description", "minimumQualifications", "preferredQualifications")))
        p = re.search(r"\$\s?(\d{2,3},\d{3}) and \$\s?(\d{2,3},\d{3})", json.dumps(j)); keep.append({"company": "Apple", "title": t, "url": f"https://{HOST}/en-us/details/{i}", "ats": "apple", "locs": [l.get("name") for l in x.get("locations") or []], "pay": f"${p.group(1)} - ${p.group(2)}" if p else "", "ts": day(x.get("postingDate")), "jd": b})
        print(f"  {x['postingDate']} | {t[:80]} | {keep[-1]['locs']} | {keep[-1]['pay']}", flush=True)
except Stop as e: stop = str(e)
json.dump(keep, open(f"{OUTD}/ap_{tag}.json", "w"), indent=0); print(f"apple {tag}: {len(found)} fresh, {len(keep)} with a fitting title | {stop}")
