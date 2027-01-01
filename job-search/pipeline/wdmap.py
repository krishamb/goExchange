"""wdmap.py <tag> [days=7] [tenant,tenant | @file] -> Workday career sites through the job map each site publishes (added 2026-12-28).

Every Workday career site lists its open postings in <host>/<site>/siteMap.xml (named in the site's robots.txt), one request per company:
address (place and title are in it) and last-changed day. workday.py needs 1-12 search requests per company for the same list, and Workday
answers 429 across all companies when it gets too many. This reads the maps WDM_GAP (6 s) apart, keeps the postings whose title fits
harvest.py's title rules, whose place can be read as remote / Bay Area / New York (or not at all: "2 Locations", a site code) and whose day is
in the window, then reads each of those once (/wday/cxs/.../job/...) for the employer's date, place, pay and text, and lets harvest.py
screen them offline (HARVEST_FROM). Resumable: harvest/wdm_<tag>_done.json (tenants), wdm_<tag>_raw.json (postings read), kept rows wdms_<tag>.json.
The first 401 / 403 / 406 / 429 / 503 pauses myworkdayjobs.com for 1 h in blocks.json and ends the run; the same command continues."""
import calendar, html, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"; HOST = "myworkdayjobs.com"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7
GAP = float(os.environ.get("WDM_GAP") or 6); BLK = os.path.join(HERE, "blocks.json"); CUT = time.time() - DAYS * 86400; CUTD = time.strftime("%Y-%m-%d", time.gmtime(CUT))
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
T = {t["tenant"]: t for t in json.load(open(os.path.join(HERE, "wd_tenants.json"))) if not t.get("skip")}; TEN = list(T.values())
if len(sys.argv) > 3: w = (open(sys.argv[3][1:]).read().replace("\n", ",") if sys.argv[3][0] == "@" else sys.argv[3]).split(","); TEN = [T[k.strip()] for k in w if k.strip() in T]
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "NO", "NONUS"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
class Stop(Exception): pass
def get(u, js=False):
    time.sleep(GAP)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36", "Accept": "application/json" if js else "application/xml,text/xml,*/*"}), timeout=45) as r: b = r.read(); return json.loads(b) if js else b.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503) or e.code == 302:
            d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": str(e.code), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "host": urllib.parse.urlsplit(u).netloc, "note": f"wdmap.py at {GAP} s"}
            tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise Stop(f"refused {e.code} by {urllib.parse.urlsplit(u).netloc}")
        return None
    except Exception: return None
txt = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
PAY = re.compile(r"\$\s?(\d{2,3}(?:,\d{3})+|\d{2,3}[kK])(?:\.\d+)?\s*(?:-|–|—|to|and)\s*\$?\s?(\d{2,3}(?:,\d{3})+|\d{2,3}[kK])")
OKPL = re.compile(r"remote|virtual|home|telecommut|anywhere|flex|locations|nation|united-?states|\busa?\b|california|\bca\b|-ca-|san-?(fran|jose|mateo|bruno|carlos|ramon|rafael|leandro)|south-san|palo-?alto|mountain-?view|sunnyvale|santa-?clara|menlo|redwood|cupertino|fremont|oakland|emeryville|pleasanton|milpitas|foster|burlingame|berkeley|bay-?area|silicon|new-?york|\bny\b|nyc|manhattan|brooklyn|jersey|\bnj\b|hoboken|newark|princeton|headquarters|\bhq\b|corporate|office|alameda|belmont|brisbane|daly-?city|millbrae|stanford|hayward|livermore|campbell|los-?(altos|gatos)|walnut-?creek|novato|petaluma|dublin|union-?city|moffett|half-?moon|saratoga|morgan-?hill|gilroy|queens|long-?island|bronx|staten", re.I)
ELSE = re.compile(r"(^|-)(AL|AK|AZ|AR|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NM|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)(-|$)")   # a plain on-site city elsewhere; its page may still say remote, but that costs a request each
rp, dp, mp = (f"{OUTD}/wdm_{tag}_{k}.json" for k in ("raw", "done", "map"))
L = lambda p, d: json.load(open(p)) if os.path.exists(p) else d
raw, done, amap = {x["url"]: x for x in L(rp, [])}, set(L(dp, [])), L(mp, {})
def save(): [(json.dump(o, open(p + ".tmp", "w")), os.replace(p + ".tmp", p)) for o, p in ((list(raw.values()), rp), (sorted(done), dp), (amap, mp))]
st = {"companies": 0, "no map": 0, "postings": 0, "in window": 0, "title": 0, "read": 0}; stop = "no refusal"
try:
    for t in TEN:
        k = t["tenant"]; co = t.get("company") or k
        if k in done: continue
        ok, why = g.allow(co, "")
        if not ok: done.add(k); continue
        s = urllib.parse.urlsplit(t["url"]); base = f"https://{s.netloc}/{t['site']}"; x = get(base + "/siteMap.xml"); st["companies"] += 1
        U = re.findall(r"<loc>\s*([^<\s]+/job/[^<\s]+)\s*</loc>\s*(?:<lastmod>\s*([^<\s]*))?", x or "")
        if not U: st["no map"] += 1; amap[k] = [0, 0]; done.add(k); continue
        n = 0; seen = set()
        for u, d in U:
            p = urllib.parse.unquote(u.split("/job/", 1)[1]).split("/"); slug = re.sub(r"_[^_]*$", "", p[-1]); place = p[0] if len(p) > 1 else ""; ti = slug.replace("--", " - ").replace("-", " ").strip(); st["postings"] += 1
            if d and d[:10] < CUTD: continue
            n += 1; st["in window"] += 1
            if not ns["ENG"].search(ti) or ns["NO"].search(ti) or u in raw or p[-1] in seen: continue
            if place and not OKPL.search(place) and (ELSE.search(place) or ns["NONUS"].search(place.replace("-", " "))): continue
            if not g.allow(co, ti)[0]: continue
            seen.add(p[-1]); st["title"] += 1; j = (get(f"https://{s.netloc}/wday/cxs/{k}/{t['site']}/job/" + u.split("/job/", 1)[1], True) or {}); i = j.get("jobPostingInfo") or {}
            if not i: continue
            st["read"] += 1; jd = txt(i.get("jobDescription")); m = PAY.search(jd); locs = [l for l in [i.get("location")] + (i.get("additionalLocations") or []) if l]; rt = i.get("remoteType") or ""; day = i.get("startDate") or d[:10]
            po = re.search(r"(\d+)\+?\s+Days?\s+Ago", i.get("postedOn") or "")   # "Posted 17 Days Ago" beats a refreshed start date
            if po: day = min(day or "9", time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - int(po[1]) * 86400)))
            raw[u] = dict(ats="workday", board=co, company=((j.get("hiringOrganization") or {}).get("name") or co) if t.get("src") else co, title=i.get("title") or ti, url=i.get("externalUrl") or u, ts=calendar.timegm(time.strptime(day[:10], "%Y-%m-%d")) + 43200 if day else None, locs=locs, remote=bool(re.search(r"remote|virtual|telecommut", rt + " " + " ".join(locs), re.I)), wp=rt, emp=i.get("timeType") or "", pay=m.group(0) if m else "", jd=jd, lastmod=d)
            print(f"  + {day} | {co[:26]} | {raw[u]['title'][:70]} | {'; '.join(locs)[:50]} | {rt} | {raw[u]['pay']}", flush=True)
        amap[k] = [len(U), n]; done.add(k)
        if st["companies"] % 10 == 0: save(); print(f"  ... {len(done)}/{len(TEN)}", st, flush=True)
except Stop as e: stop = str(e)
save(); print(f"wdmap {tag}: {stop} | {st} | companies left {sum(t['tenant'] not in done for t in TEN)}")
r = subprocess.run([sys.executable, "harvest.py", f"wdms_{tag}", str(int(DAYS)), "all"], cwd=HERE, env={"HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000", **os.environ, "HARVEST_FROM": rp, "GATES_NO_CAP": "1"}, capture_output=True, text=True, timeout=300); print((r.stdout + r.stderr)[-5000:])
