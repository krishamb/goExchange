"""jazz_map.py <tag> [days=7] [leveled|all] -> new roles from every JazzHR customer (added 2026-12-28).

JazzHR's robots.txt (any <company>.applytojob.com) names five job maps at app.jazz.co/feeds/google/xml/0..4: together all public postings of all its customers
(104,270 addresses, about 7,300 companies on 2026-12-28; the title is in the address, the map has no posting date) and closes only /cb.
1) the maps are read once a day (JZ_DAY names the copy) and screened offline with harvest.py's ENG / NO / LEVEL / NONUS title rules.
2) each remaining posting page is opened once (JZ_PAR = 4 workers share one pace of one request per JZ_GAP = 0.5 s: all tenants sit on one server; 410 = closed); its JSON-LD carries datePosted,
   place, TELECOMMUTE and the text; a page without a date counts as posted today when the job map of an earlier day (at most 6 days back) did not have it. harvest/jazz_seen.json remembers address -> date, so the next run opens only new addresses.
3) harvest.py screens the rows offline (HARVEST_FROM) -> harvest/jazz_<tag>.json.
Applying: tools/apply_jazzhr.py works only where the form shows no human check (raw row field "check"); the others are Apply Myself.
The first 401 / 403 / 406 / 429 / 503 ends the run and pauses applytojob.com for an hour in blocks.json."""
import concurrent.futures as cf, datetime, html, json, os, re, subprocess, sys, threading, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"; BLK = os.path.join(HERE, "blocks.json")
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; MODE = sys.argv[3] if len(sys.argv) > 3 else "leveled"
GAP = float(os.environ.get("JZ_GAP") or 0.5); MAXS = float(os.environ.get("JZ_MAX") or 3000); T0 = time.time(); DAY = os.environ.get("JZ_DAY") or time.strftime("%Y%m%d", time.gmtime())
CUT = ((T0 - 8 * 3600 - DAYS * 86400) // 86400) * 86400; rp, sp, mp = f"{OUTD}/jazz_{tag}_raw.json", f"{OUTD}/jazz_seen.json", f"{OUTD}/jazz_map_{DAY}.json"
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS"): exec(re.search(rf"^{nm} = re\.compile\(.*$", src, re.M).group(0).split("   # ")[0], ns)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}
# titles that never fit (federal clearance, building trades, staffing codes): not opened
SKIP = re.compile(r"(?i)\b(cleared|clearance|ts ?sci|secret|poly(graph)?|oconus|residential|remodel\w*|landscape|interior|hvac|plumb\w*|civil|structural|mechanical|electrical|facilit\w+|geotech\w*|roadway|highway|bridge|traffic|water resources|wastewater|surveyor|field engineer|project engineer|process engineer|quality engineer|manufacturing|industrial|biomedical|petroleum|environmental|transportation|sales engineer|network|desktop|help ?desk|video|w2|c2c|corp to corp)\b")
def write(o, p): t = p + ".tmp%d" % os.getpid(); json.dump(o, open(t, "w")); os.replace(t, p)
class Stop(Exception): pass
def get(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=45) as r: return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            d = json.load(open(BLK)); d["applytojob.com"] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "jazz_map.py"}
            t = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(t, "w"), indent=1); os.replace(t, BLK); raise Stop(f"refused {e.code}")
        return None
    except Exception: return None
strip = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(re.sub(r"(?s)<(script|style).*?</\1>", " ", s or ""))))).strip()
if time.time() < float((json.load(open(BLK)).get("applytojob.com") or {}).get("until", 0) or 0): sys.exit("applytojob.com is paused")
if os.path.exists(mp): U = json.load(open(mp))
else:
    U = {}; i = 0
    while i < 30:   # the feeds end where a page has no address
        b = get(f"http://app.jazz.co/feeds/google/xml/{i}") or ""; L = re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]]+)", b)
        if not L or i >= 5: break
        U.update((html.unescape(x.strip()).split("?")[0], 1) for x in L); i += 1; time.sleep(2)
    U = list(U); write(U, mp)
seen = json.load(open(sp)) if os.path.exists(sp) else {}; raw = {x["url"]: x for x in json.load(open(rp))} if os.path.exists(rp) else {}; T = []; gp = f"{OUTD}/jazz_ok_{DAY}.json"; okco = json.load(open(gp)) if os.path.exists(gp) else {}
for u in U:
    m = re.match(r"https?://([^/.]+)\.applytojob\.com/apply/([^/]+)/(.+)$", u)
    if not m or u in raw or u in seen: continue
    c, t = m.group(1), re.sub(r"[-/_]+", " ", m.group(3))
    if not ns["ENG"].search(t) or ns["NO"].search(t) or ns["NONUS"].search(t) or SKIP.search(t) or (MODE == "leveled" and not ns["LEVEL"].search(t)): continue
    if c not in okco: a, w = g.allow(c, ""); okco[c] = a or "limit" in str(w)
    if okco[c]: T.append((0 if re.search(r"(?i)\b(chief|cto|cio|vp|svp|evp|vice president|head|director)\b", t) else 1 if ns["LEVEL"].search(t) else 2, c, t, u))
write(okco, gp); T.sort(key=lambda x: x[0]); st = {"opened": 0, "closed": 0, "old": 0, "undated": 0, "kept": 0}; why = "done"
print(f"{time.strftime('%H:%M:%SZ', time.gmtime())} {len(U)} addresses | {len(T)} fitting titles to open ({sum(x[0] == 0 for x in T)} leadership)", flush=True)
LOCK = threading.Lock(); NEXT = [time.time()]; HALT = []
PM = sorted(f for f in os.listdir(OUTD) if re.match(r"jazz_map_\d{8}\.json$", f) and f < f"jazz_map_{DAY[:8]}.json" and time.time() - os.path.getmtime(f"{OUTD}/{f}") < 6 * 86400)
PREV = {u.split("/apply/")[1].split("/")[0] for u in json.load(open(f"{OUTD}/{PM[-1]}")) if "/apply/" in u} if PM else set()   # job ids of the newest earlier map (at most 6 days old)
def one(k):
    _, c, t, u = k
    if HALT or time.time() - T0 > MAXS: return
    with LOCK: w = max(0, NEXT[0] - time.time()); NEXT[0] = max(NEXT[0], time.time()) + GAP   # one shared pace for all workers
    time.sleep(w)
    try: b = get(u)
    except Stop as e: HALT.append(str(e)); return
    with LOCK:
        st["opened"] += 1; n = st["opened"]
        if n % 100 == 0: print(f"  ... {time.strftime('%H:%M:%SZ', time.gmtime())} {n}/{len(T)} {st}", flush=True); write(dict(seen), sp); write(list(raw.values()), rp)
        if not b: st["closed"] += 1; seen[u] = 0; return
        j = {}
        for m in re.findall(r"(?s)<script[^>]*ld(?:\+|&#x2B;)json[^>]*>(.*?)</script>", b):
            try: o = json.loads(m, strict=False)
            except ValueError: continue
            if isinstance(o, dict) and o.get("@type") == "JobPosting": j = o
        q = lambda k: (re.search(rf'"{k}"\s*:\s*"([^"]*)"', b) or [0, ""])[1]   # some tenants' data block is not valid JSON
        d = str(j.get("datePosted") or q("datePosted"))[:10]
        if not re.match(r"\d{4}-\d\d-\d\d$", d):
            if PREV and u.split("/apply/")[1].split("/")[0] not in PREV: d = time.strftime("%Y-%m-%d", time.gmtime(T0 - 8 * 3600)); st["first seen"] = st.get("first seen", 0) + 1   # no date on the page, but the map of the day before did not have it
            else: st["undated"] += 1; seen[u] = 0; UND[u] = [c, t]; return
        ts = datetime.datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc).timestamp(); cr = re.search(r"job_(20\d{6})\d{6}_", b)   # the internal number carries the day the job was created
        if cr:
            c0 = datetime.datetime.strptime(cr[1], "%Y%m%d").replace(tzinfo=datetime.timezone.utc).timestamp()
            if c0 < ts - 10 * 86400: ts = c0; st["re-posted"] = st.get("re-posted", 0) + 1
        seen[u] = ts
        if ts < CUT: st["old"] += 1; return
        a = (j.get("jobLocation") or {}); a = (a[0] if isinstance(a, list) and a else a or {}).get("address") or {}
        a = a if isinstance(a, dict) and any(a.get(k) for k in ("addressLocality", "addressRegion")) else {k: q(k) for k in ("addressLocality", "addressRegion", "addressCountry")}; loc = ", ".join(x for x in (a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry") if isinstance(a.get("addressCountry"), str) else "") if x)
        tele = (j.get("jobLocationType") or q("jobLocationType")) == "TELECOMMUTE"; org = (j.get("hiringOrganization") or {}).get("name") if isinstance(j.get("hiringOrganization"), dict) else ""
        tt = strip((re.search(r"(?s)<title>(.*?)</title>", b) or [0, c])[1]).split(" - "); org = org or (tt[-2] if len(tt) > 2 else c); tx = strip(b); st["kept"] += 1
        pay = (re.search(r"\$\s?\d{2,3},?\d{3}(?:\.\d\d)?\s*(?:-|\u2013|to)\s*\$?\s?\d{2,3},?\d{3}", tx) or [""])[0]
        raw[u] = dict(ats="jazzhr", board=c, company=org, title=strip(j.get("title") or "") or t, url=u, apply_url=u, ts=ts, locs=[loc or ("Remote" if tele else "")], remote=tele, wp="", emp=str(j.get("employmentType") or ""), pay=pay, jd=strip(j.get("description") or "")[:16000] or tx[:16000], check=bool(re.search(r'(?i)class="g-recaptcha(?![^>]*data-size="invisible)', b)))
UND = {}
with cf.ThreadPoolExecutor(int(os.environ.get("JZ_PAR") or 4)) as ex: list(ex.map(one, T))
why = HALT[0] if HALT else "time limit" if time.time() - T0 > MAXS else "done"; write(UND, rp.replace("_raw.json", "_undated.json"))
write(seen, sp); write(list(raw.values()), rp); print(f"{time.strftime('%H:%M:%SZ', time.gmtime())} {why} | {st} | {len(raw)} postings of the last {DAYS:g} days")
r = subprocess.run([sys.executable, "harvest.py", f"jazz_{tag}", str(int(DAYS)), "all"], cwd=HERE, env={"HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000", "HARVEST_ALL": "1", **os.environ, "HARVEST_FROM": rp, "GATES_NO_CAP": "1"}, capture_output=True, text=True, timeout=400); print((r.stdout + r.stderr)[-2500:])
