"""jobgether.py <tag> [days=7] [keyword|keyword|...] -> remote US roles from Jobgether's public job feed (added 2026-12-28).

https://jobgether.com/astroapi/ai/jobs.json is meant for automated reading (robots.txt: "Allow: /astroapi/ai/jobs.json?*",
Content-Signal ai-input=yes). It names the employer and the day the role was listed. One request every JG_GAP seconds (2.5), newest first, up to JG_PAGES
pages (6) per keyword. The first 401 / 403 / 406 / 429 / 503 pauses jobgether.com for 1 h in blocks.json and ends the run (what was read is kept).
Titles pass harvest.py's rules, places must allow the US, a stated pay maximum must reach $180K (VP $250K), gates.allow decides the company, and
roles already in rows.json, the applications log or reviewed_out.json are left out. "Jobgether" itself as the employer hides the
real one: those rows go to <tag>_hidden. Never open its /offer/ pages (they refuse automated reads, 403). The feed's date is the listing date there: check the employer's own date, place and text before a row is made.
Output: <scratchpad>/harvest/jg_<tag>.json (new leads) and jg_<tag>_raw.json."""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
import never_hosts; never_hosts.stop("jobgether.com")   # 2026-12-30
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g, rows as R
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = os.path.join(SC, "harvest"); tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7
KW = sys.argv[3].split("|") if len(sys.argv) > 3 else """Chief Technology Officer|CTO|Head of Engineering|VP of Engineering|Vice President Engineering|VP Product|Director of Engineering|Senior Director Engineering|Director Software Engineering|Director AI|Head of AI|Director of Product Management|Engineering Manager|Senior Engineering Manager|Software Engineering Manager|Principal Engineer|Principal Software Engineer|Principal Architect|Enterprise Architect|Software Architect|Solutions Architect|AI Architect|Data Architect|Staff Engineer|Staff Software Engineer|Senior Staff|Lead Engineer|Lead Software Engineer|Tech Lead|Technical Lead|Senior Software Engineer|Senior Backend Engineer|Machine Learning Engineer|AI Engineer|Senior Data Engineer|Platform Engineer|Forward Deployed Engineer|Member of Technical Staff|Senior Product Manager|Principal Product Manager|Group Product Manager|Staff Product Manager|Blockchain|Head of Product|Head of Data|Director Data Engineering""".split("|")
HOST = "jobgether.com"; GAP = float(os.environ.get("JG_GAP") or 2.5); PAGES = int(os.environ.get("JG_PAGES") or 6); BLK = os.path.join(HERE, "blocks.json")
FROM = os.environ.get("JG_FROM")   # screen a saved <tag>_raw.json again, no requests
if not FROM and time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "USOK"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
class Stop(Exception): pass
def get(kw, page):
    time.sleep(GAP); u = f"https://{HOST}/astroapi/ai/jobs.json?" + urllib.parse.urlencode({"keyword": kw, "postedWithin": int(DAYS), "limit": 25, "page": page, "locations": "united-states", "contractType": "full-time"})
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (compatible; research)", "Accept": "application/json"}), timeout=40) as r: return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "jobgether.py"}
            tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise Stop(f"refused {e.code}")
        return {}
    except Exception: return {}
raw, stop = {}, "no refusal"
if FROM: raw = {j["id"]: j for j in json.load(open(FROM))}
try:
    for kw in ([] if FROM else KW):
        n0 = len(raw)
        for p in range(1, PAGES + 1):
            d = get(kw, p)
            for j in d.get("jobs") or []: raw.setdefault(j["id"], j)
            if not (d.get("pagination") or {}).get("hasMore") or not any(j.get("matchedOn") == "title" for j in d["jobs"]): break   # title matches come first
        print(f"  {kw}: +{len(raw) - n0} (page {p})", flush=True); json.dump(list(raw.values()), open(os.path.join(OUTD, f"jg_{tag}_raw.json"), "w"))
except Stop as e: stop = str(e)
ROWS = R.load(); have = {}; [have.setdefault(g.key(x.get("company") or ""), []).append(x.get("title") or "") for x in ROWS]
RV = {}; [RV.setdefault(g.key(v.get("company") or ""), []).append(v.get("title") or "") for v in json.load(open(os.path.join(HERE, "reviewed_out.json"))).values() if isinstance(v, dict)]
new, hidden, why = [], [], {}
for j in raw.values():
    co, ti, loc = j.get("company") or "", (j.get("title") or "").strip(), j.get("location") or ""; k = g.key(co)
    def out(r): why[r] = why.get(r, 0) + 1
    if not ns["ENG"].search(ti) or ns["NO"].search(ti): out("title"); continue
    if not re.search(r"(?i)united states|\busa\b|worldwide|anywhere|north america", loc) and loc.strip(): out("place"); continue
    m = re.match(r"(\d+)-(\d+) (\w+)", j.get("salaryRange") or ""); hi = float(m.group(2)) if m and m.group(3) == "USD" else None
    if hi and hi > 1000 and hi < (250000 if re.search(r"(?i)\bvp\b|vice president", ti) else 180000): out("pay"); continue
    if re.search(r"(?i)contract|part|freelance|intern", j.get("contractType") or ""): out("contract"); continue
    if k in ("jobgether",): hidden.append(j); continue
    ok, r = g.allow(co, ti, "")
    if not ok: out("gate: " + r[:40]); continue
    if any(g.same_role(ti, t) for t in have.get(k, []) + RV.get(k, [])): out("known"); continue
    new.append(dict(company=co, title=ti, posted=(j.get("postedAt") or "")[:10], loc=loc, pay=j.get("salaryRange") or "", exp=j.get("experience") or "", url=j.get("url"), senior=bool(ns["LEVEL"].search(ti))))
new.sort(key=lambda x: (R.rank(x["title"]), x["company"])); json.dump(new, open(os.path.join(OUTD, f"jg_{tag}.json"), "w"), indent=1); json.dump(hidden, open(os.path.join(OUTD, f"jg_{tag}_hidden.json"), "w"), indent=1)
print(f"jobgether {tag}: {len(raw)} listings read | new leads {len(new)} | employer hidden {len(hidden)} | {stop} | out {dict(sorted(why.items(), key=lambda kv: -kv[1])[:14])}")
for x in new: print("  ", x["posted"], "|", x["company"][:28], "|", x["title"][:70], "|", x["loc"][:36], "|", x["pay"], "|", x["exp"][:22])
