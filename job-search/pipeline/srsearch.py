"""srsearch.py <tag> [days=7] -> every SmartRecruiters customer, through the public search page jobs.smartrecruiters.com (added 2026-12-28).

The page's own search (GET https://jobs.smartrecruiters.com/sr-jobs/search?keyword=&locationType=&limit=100) returns the newest 100 postings that
hold all the words (title, text or place), newest first; no paging, no country filter. The host has no robots.txt (404); api.smartrecruiters.com
closes everything (sr.py stays off) and is never asked. So: one query per job word (remote) and per city + job word (Bay Area, New York); a query
whose 100 results do not reach back <days> days is split by level words. US postings whose titles pass harvest.py's rules and gates.allow and whose
place fits are opened once (jobs.smartrecruiters.com/<company>/<id>-...: datePosted, baseSalary, text in itemprop tags). The final screen is harvest.py
itself, offline (HARVEST_FROM). SR_GAP seconds between requests (1.3). The first 401 / 403 / 406 / 429 / 503 pauses the host 1 h and ends the run.
A re-published posting keeps its number: est() gives the newest day its number allows (numbers rise with time), and an older one is left out.
SmartRecruiters forms carry a human check, so the rows are Apply Myself rows.
Output: <scratchpad>/harvest/srs_<tag>_raw.json (opened postings), srs_<tag>_seen.json (all hits: id, title, company, date, place), srs_<tag>.json (kept)."""
import bisect, html, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = os.path.join(SC, "harvest")
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; HOST = "jobs.smartrecruiters.com"; BLK = os.path.join(HERE, "blocks.json")
GAP = float(os.environ.get("SR_GAP") or 1.3); CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36", "Accept": "application/json,text/html"}
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "BAY", "NONUS"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
W_REMOTE = """software|engineer|engineering manager|director engineering|head of engineering|vice president engineering|vice president technology|chief technology officer|CTO|principal engineer|
staff engineer|architect|solutions architect|enterprise architect|data architect|cloud architect|AI|artificial intelligence|machine learning|generative AI|LLM|agentic|data engineer|data platform|platform engineering|
backend|full stack|python|java|kubernetes|AWS|product manager|principal product manager|director product|vice president product|head of product|technical lead|tech lead|director technology|director data|
director software|senior director|digital transformation|blockchain|crypto|digital assets|payments|fintech|trading|forward deployed|distributed systems|C++|Rust|Golang|innovation director|head of data|chief architect|distinguished""".replace("\n", "").split("|")
CITIES = "San Francisco|San Jose|Palo Alto|Mountain View|Sunnyvale|Santa Clara|Menlo Park|Redwood City|San Mateo|Foster City|Oakland|Fremont|Cupertino|Pleasanton|San Ramon|Milpitas|Berkeley|Emeryville|Burlingame|Hayward|Dublin California|Walnut Creek|Los Gatos|Campbell California|Newark California|New York|Brooklyn|Jersey City|Hoboken|New Jersey".split("|")
W_CITY = "software|engineer|technology|architect|director|AI|product manager|data|vice president|head".split("|"); SPLIT = "senior|director|manager|principal|lead|staff|architect|developer".split("|")
class Stop(Exception): pass
LAST = [0.0]
def get(u):
    time.sleep(max(0, GAP - (time.time() - LAST[0]))); LAST[0] = time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=45) as r: return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            b = json.load(open(BLK)); b[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            json.dump(b, open(BLK + ".srs", "w"), indent=1); os.replace(BLK + ".srs", BLK); raise Stop(f"refused {e.code}: paused 1 h")
        return ""
    except Exception: return ""
ts = lambda s: time.mktime(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone if s else 0
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()
HIT = {}; ST = dict.fromkeys(("queries", "hits", "us", "title", "place", "opened", "old", "renumbered"), 0)
def query(kw, lt="", depth=0):
    q = {"limit": 100}; q.update({"keyword": kw} if kw else {}); q.update({"locationType": lt} if lt else {})
    try: d = json.loads(get(f"https://{HOST}/sr-jobs/search?" + urllib.parse.urlencode(q)) or "{}")
    except ValueError: d = {}
    C = d.get("content") or []; ST["queries"] += 1
    for x in C: HIT.setdefault(x["id"], x)
    if len(C) >= 90 and ts(C[-1].get("releasedDate")) > CUT and depth < 1:
        for w in SPLIT:
            if w not in kw: query((kw + " " + w).strip(), lt, depth + 1)
def place(x):
    L = x.get("location") or {}; t = " ".join(str(L.get(k) or "") for k in ("city", "region")) + " " + x.get("name", "")
    if (L.get("country") or "").lower() != "us": return ""
    if L.get("remote") or re.search(r"(?i)\bremote\b|work from home|anywhere|nationwide|virtual", t): return "remote"
    c, r = (L.get("city") or ""), (L.get("region") or "").upper()
    if r in ("CA", "CALIFORNIA") and ns["BAY"].search(c + ", CA"): return "bay"
    if r in ("NY", "NEW YORK") and re.search(r"(?i)new york|\bnyc\b|manhattan|brooklyn|queens", c): return "ny"
    return "nj" if r in ("NJ", "NEW JERSEY") else ""
def main():
    t0 = time.time(); stop = "no refusal"; base = os.path.join(OUTD, "srs_" + tag); raw = []
    try:
        for w in [""] + W_REMOTE: query(w.strip(), "REMOTE")
        print(f"remote queries done: {len(HIT)} postings, {ST['queries']} queries, {(time.time() - t0) / 60:.0f} min", flush=True)
        for w in W_REMOTE[:46]: query("remote " + w.strip())
        for c in CITIES:
            for w in W_CITY: query(f"{c} {w}")
        print(f"city queries done: {len(HIT)} postings, {ST['queries']} queries, {(time.time() - t0) / 60:.0f} min", flush=True)
    except Stop as e: stop = str(e)
    ST["hits"] = len(HIT); json.dump([{k: x.get(k) for k in ("id", "name", "company", "releasedDate", "location", "actions", "applyUrl")} for x in HIT.values()], open(base + "_seen.json", "w"))
    N = sorted((int(x["id"]), ts(x["releasedDate"])) for x in HIT.values() if str(x["id"]).isdigit() and len(str(x["id"])) == 15); ids = [a for a, _ in N]; low = []; m = 9e18
    for _, b in reversed(N): m = min(m, b); low.append(m)
    low.reverse(); est = lambda i: low[bisect.bisect_left(ids, int(i))] if str(i).isdigit() and ids and int(i) <= ids[-1] else 9e18
    for x in sorted(HIT.values(), key=lambda x: x["releasedDate"], reverse=True):
        t = ts(x["releasedDate"]); ti = (x.get("name") or "").strip(); co = ((x.get("company") or {}).get("name") or "").strip()
        if (x["location"].get("country") or "").lower() == "us": ST["us"] += 1
        if t < CUT: ST["old"] += 1; continue
        wp = place(x)
        if not wp or not ns["ENG"].search(ti) or ns["NO"].search(ti): continue
        ST["title"] += 1
        if min(t, est(x["id"])) < CUT: ST["renumbered"] += 1; print("  - older number", x["id"], time.strftime("%m-%d", time.gmtime(est(x["id"]))), "|", co, "|", ti[:60]); continue
        if not g.allow(co, ti, "")[0]: continue
        ST["place"] += 1
        if stop != "no refusal": continue
        try: b = get(x["applyUrl"].split("?")[0])
        except Stop as e: stop = str(e); continue
        ST["opened"] += 1; it = dict(re.findall(r'itemprop="(datePosted|minValue|maxValue|unitText)"[^>]*content="([^"]*)"', b)); i = b.find('itemprop="description"'); L = x["location"]
        pay = f"${float(it['minValue']):,.0f} - ${float(it['maxValue']):,.0f}" if it.get("maxValue") and it.get("minValue") and re.fullmatch(r"[\d.]+", it["minValue"] + it["maxValue"]) else ""
        d = ts(it.get("datePosted") or x["releasedDate"]); loc = ", ".join(v for v in (L.get("city"), L.get("region")) if v); mode = "Remote" if wp == "remote" else "Hybrid" if L.get("hybrid") else ""
        raw.append(dict(ats="smartrecruiters", board=(x.get("company") or {}).get("identifier") or "", company=co, title=ti, url=x["applyUrl"].split("?")[0], ts=min(d, t), locs=[loc or "US"], remote=wp == "remote", wp=mode, emp="", pay=pay, jd=txt(b[i:] if i > 0 else b)[:14000]))
        print("  +", time.strftime("%m-%d", time.gmtime(min(d, t))), "|", co[:30], "|", ti[:70], "|", loc[:30], wp, mode, pay, flush=True)
    json.dump(raw, open(base + "_raw.json", "w")); print(f"srsearch {tag}: {ST} | {stop} | {(time.time() - t0) / 60:.0f} min", flush=True)
    env = dict(os.environ, HARVEST_FROM=base + "_raw.json"); env.setdefault("GATES_NO_CAP", "1"); env.setdefault("HARVEST_UNLEVELED", "1"); env.setdefault("HARVEST_UNLEV_BAY", "180000")
    r = subprocess.run([sys.executable, os.path.join(HERE, "harvest.py"), "srs_k_" + tag, str(DAYS), "smartrecruiters"], env=env, cwd=HERE, capture_output=True, text=True)
    for ln in (r.stdout or "").splitlines():
        if ln.startswith("harvest ") or ln.startswith("  2"): print(ln[:300])
    if r.returncode: print("screen failed:", (r.stderr or "")[-400:])
    kp = os.path.join(OUTD, "srs_k_" + tag + ".json")
    if os.path.exists(kp): os.replace(kp, base + ".json")
if __name__ == "__main__": main()
