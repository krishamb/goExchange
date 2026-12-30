"""remotefirst.py <tag> [days=7] [all] -> new roles from the public jobs API of Remote First Jobs (added 2026-12-30).

https://remotefirstjobs.com/jobs-api: open remote jobs taken from 21,000+ employers' own career pages (every hiring system, also ones that cannot be read here). The free
API needs no key: GET /api/search-jobs?query=&category=&page=0..4 (100 a page, newest first, 500 per search), a job appears 24 hours after it went live there, the data
refresh every 10 minutes, no hard request limit. Its rules: credit "Remote First Jobs" and link its page next to a job we show; no reselling or passing on as a feed.
robots.txt closes /a/ (its apply redirects), /_jc/api/, /og/: never opened; the employer's own posting is looked up separately. One request every 1.3 s, once or twice a day.
published_at = the day the job went live THERE, and whole company boards arrive in one go (ClickHouse 202, Valence 7 on one day, their own dates months older): so
  - employers whose Ashby / Lever board is read directly every hour are left out here (their own dates count),
  - ids shown in an earlier run are left out (harvest/rfj_seen.json),
  - "imp" = how many jobs of that employer arrived the same day; above 5 it is an import: look up the employer's own date before anything is listed (always, really).
Writes harvest/rfj_<tag>_raw.json in harvest.py's raw format; screen it with HARVEST_FROM=<raw> ... harvest.py <tag>s 7 all (run_daily.sh does)."""
import collections, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import never_hosts
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; BLK = os.path.join(HERE, "blocks.json"); HOST = "remotefirstjobs.com"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400 + 8 * 3600
UA = {"User-Agent": "Mozilla/5.0 (compatible; Claude-User/1.0; +Claude-User@anthropic.com)", "Accept": "application/json"}
Q = """director of engineering|vp engineering|vice president engineering|head of engineering|head of software|chief technology officer|chief information officer|cto|head of ai|vp ai|director ai|head of product
vp product|director of product management|senior director|engineering manager|senior engineering manager|software engineering manager|head of data|director data engineering|head of platform|head of architecture
principal engineer|principal software engineer|staff software engineer|staff engineer|senior staff engineer|distinguished engineer|principal architect|enterprise architect|solutions architect|software architect|data architect|ai architect|cloud architect
forward deployed engineer|forward deployed|applied ai engineer|ai engineer|senior ai engineer|staff ai engineer|machine learning engineer|llm engineer|agentic ai|generative ai|ai platform|founding engineer|member of technical staff|technical lead|tech lead|lead software engineer
blockchain|crypto|web3|smart contract|defi|stablecoin|digital assets|payments engineer|fintech engineer|trading systems|ledger|banking platform|quantitative developer
senior software engineer|senior backend engineer|senior full stack engineer|senior platform engineer|senior data engineer|staff data engineer|distributed systems|c++ engineer|rust engineer|golang engineer|java engineer|python engineer
principal product manager|staff product manager|senior product manager ai|group product manager|lead product manager|technical product manager|product manager ai|product manager payments|field cto|ai enablement|ai transformation""".replace("\n", "|").split("|")
CATS = ["software-development", "product", "data", "business"]
def pause(code): b = json.load(open(BLK)); b[HOST] = {"until": time.time() + 3600, "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}; json.dump(b, open(BLK + ".tmp", "w"), indent=1); os.replace(BLK + ".tmp", BLK)
if never_hosts.closed("https://" + HOST + "/api/search-jobs"): sys.exit("closed: " + str(never_hosts.closed("https://" + HOST + "/api/search-jobs")))
if float((json.load(open(BLK)).get(HOST) or {}).get("until") or 0) > time.time(): sys.exit(HOST + " is paused")
strip = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
seen, calls, short = {}, 0, []; t0 = time.time()
def search(q="", c=""):
    global calls
    for p in range(5):
        a = {k: v for k, v in (("query", q), ("category", c), ("page", p)) if v != ""}; time.sleep(1.3); calls += 1
        try: d = json.loads(urllib.request.urlopen(urllib.request.Request(f"https://{HOST}/api/search-jobs?" + urllib.parse.urlencode(a), headers=UA), timeout=60).read())
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 406, 429, 503): pause(e.code); print("  REFUSED", e.code, HOST, "- paused 1 h"); return False
            print("  !!", q or c, e.code); return True
        except Exception as e: print("  !!", q or c, type(e).__name__); return True
        J = d.get("jobs") or []; new = 0
        for j in J:
            if j["id"] not in seen: seen[j["id"]] = j; new += 1
        if len(J) < 100 or (J and time.mktime(time.strptime(J[-1]["published_at"][:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone < CUT): return True
    short.append(q or c); return True   # 500 newest did not reach back to the cut
for c in CATS:
    if not search(c=c): break
else:
    for q in Q:
        if not search(q=q): break
SEENF = SC + "rfj_seen.json"; OLD = set(json.load(open(SEENF))) if os.path.exists(SEENF) else set()
nn = lambda x: re.sub(r"[^a-z0-9]", "", str(x).lower()); _b = json.load(open(os.path.join(HERE, "boards.json"))); DIRECT = {nn(x) for k in ("ashby", "lever", "ashby_hosted") for x in _b.get(k, [])}
slug = lambda j: j["url"].split("/companies/")[-1].split("/")[0] if "/companies/" in j["url"] else ""
IMP = collections.Counter((slug(j), j["published_at"][:10]) for j in seen.values()); R = []; skipped = collections.Counter()
for j in seen.values():
    if j["id"] in OLD: skipped["shown before"] += 1; continue
    if nn(slug(j)) in DIRECT or nn(j.get("company_name")) in DIRECT: skipped["board read directly"] += 1; continue
    ts = time.mktime(time.strptime(j["published_at"][:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone; L = [l for l in (j.get("locations") or []) if l] or ["Remote"]
    lo, hi = float(j.get("salary_min") or 0), float(j.get("salary_max") or 0)
    R.append({"ats": "rfj", "company": strip(j.get("company_name")), "title": strip(j.get("title")), "url": j["url"], "ts": ts, "locs": ["Remote - " + l for l in L], "wp": "Remote", "remote": True, "emp": "", "imp": IMP[(slug(j), j["published_at"][:10])],
              "pay": f"${int(lo):,} - ${int(hi):,}" if hi else "", "jd": strip(j.get("description"))[:9000], "board": j["url"].split("/companies/")[-1].split("/")[0] if "/companies/" in j["url"] else ""})
json.dump(R, open(SC + f"rfj_{tag}_raw.json", "w")); json.dump(sorted(OLD | set(seen)), open(SEENF + ".tmp", "w")); os.replace(SEENF + ".tmp", SEENF); W = [x for x in R if x["ts"] >= CUT]
src = open(os.path.join(HERE, "harvest.py")).read(); NS = {"re": re}
for _n in ("ENG", "NO", "LEVEL", "AI_TITLE"): exec(re.search(rf"^{_n} = re\.compile\(.*\)$", src, re.M).group(0), NS)
GH = {nn(x): x for x in _b.get("greenhouse", [])}   # early warning: these Greenhouse boards probably have a new role in our fields; put them in front of the next round (gh_first.txt)
G1 = sorted({GH.get(nn(x["board"])) or GH.get(nn(x["company"])) for x in W if x["imp"] <= 8 and NS["ENG"].search(x["title"]) and not NS["NO"].search(x["title"]) and (NS["LEVEL"].search(x["title"]) or NS["AI_TITLE"].search(x["title"]))} - {None})
json.dump(G1, open(SC + f"rfj_{tag}_gh.json", "w")); print(f"  + Greenhouse boards to read first: {len(G1)} {','.join(G1)[:600]}")
print(f"remotefirstjobs.com: {calls} requests in {time.time() - t0:.0f} s, {len(R)} jobs, {len(W)} since {time.strftime('%Y-%m-%d', time.gmtime(CUT))}, employers {len({x['board'] for x in W})}, left out {dict(skipped)}; searches that did not reach back to the cut: {len(short)} {short[:12]}")
