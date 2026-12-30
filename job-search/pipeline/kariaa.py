"""kariaa.py <tag> [days=7] [lead|staff|all|unlev] -> www.kariaa.com, an index of ~520,000 open postings taken from the employers' own job sites (Greenhouse, Workday, iCIMS,
SmartRecruiters, Ashby ...) and re-checked every hour (added 2026-12-28; it covers the Greenhouse boards that boards-api refuses to hand out).

robots.txt (read 2026-12-28, groups for ClaudeBot / Claude-User / anthropic-ai included): everything open but /api/, /admin, /profile, /scouts, /datahouse/..., /my-kariaa,
/hr-management, /org-invite, /reset-password, /oauth and /go/ (the "Apply on ..." redirect: NEVER opened; the page names the employer's application host, the posting itself is then
found on the employer's own board). No sign-in, no "Kariaa applies for you".
1. sitemap-jobs.xml -> 32 maps i0..i31 (34 requests, 1.2 s apart; kept in harvest/ka_maps/, KA_REUSE=1 uses the saved ones).
2. An address is opened only when its lastmod lies in the window, its title passes harvest.py's ENG / LEVEL / NO rules and BAD below, and it was not opened before (harvest/ka_seen.json).
   Order: leadership, then staff / principal / architect / lead, then senior; newest first. lead / staff / all = how far down that order to go; unlev = also software / AI / data / product titles without a level
   (kept by the final screen only with pay of $200K+ or 6+ years, Bay Area $180K+ or 5+ years). KA_MAX pages per run (default 1500).
3. KA_PAR threads (2), KA_GAP s per thread (1.0). Saved every 50 pages. The first 401 / 403 / 406 / 429 / 503 pauses the host 1 h and ends the run.
4. Final screen: harvest.py offline (HARVEST_FROM). datePosted can be the day Kariaa first saw the posting: check the employer's own date before announcing or applying.
Output: harvest/ka_<tag>_raw.json, harvest/ka_<tag>.json (kept rows)."""
import collections, concurrent.futures as cf, gzip, html, json, os, re, subprocess, sys, threading, time, urllib.error, urllib.request
import never_hosts; never_hosts.stop("www.kariaa.com")   # 2026-12-30
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ.setdefault("GATES_NO_CAP", "1")
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = os.path.join(SC, "harvest"); BLK = os.path.join(HERE, "blocks.json"); SEEN = os.path.join(OUTD, "ka_seen.json"); MAPS = os.path.join(OUTD, "ka_maps")
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; DEPTH = {"lead": 0, "staff": 1, "all": 2, "unlev": 3}[sys.argv[3] if len(sys.argv) > 3 else "all"]
PAR = int(os.environ.get("KA_PAR") or 2); GAP = float(os.environ.get("KA_GAP") or 1.0); MAX = int(os.environ.get("KA_MAX") or 1500); HOST = "www.kariaa.com"
CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400; CD = time.strftime("%Y-%m-%d", time.gmtime(CUT))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36", "Accept-Encoding": "gzip"}
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
BAD = re.compile(r"\b(m w d|w m d|m f d|f m d|h f|m w x|f h|robot\w*|mechanical|electrical|civil|structural|field service|construction|hvac|plumb\w*|maintenance|manufactur\w*|process engineer|clinical|nurse|hardware|firmware|embedded|asic|fpga|rf|radar|avionic\w*|network|security|site reliability|sre|devops|qa|test|android|ios|mobile|front ?end|sales|solutions engineer|presales|support|chemical|quality|supply|packaging|geotech\w*|water|wastewater|traffic|roadway|bridge|environment\w*|landscape|power systems|automotive|aerospace|naval|nuclear|project engineer|salesforce|sap|workday|servicenow|data scientist|analyst|gmbh|berlin|munich|london|india|bengaluru|bangalore|hyderabad|pune|chennai|noida|gurgaon|canada|toronto|vancouver|montreal|uk|germany|france|paris|madrid|barcelona|spain|brasil|brazil|mexico|poland|warsaw|singapore|australia|sydney|melbourne|dubai|uae|saudi|israel|tel aviv|japan|tokyo|korea|china|shanghai|amsterdam|netherlands|ireland|dublin|zurich|latam|latin america|emea|apac|clearance|ts sci|polygraph|intern|internship|contract|chief engineer|bim|rail|bridge)\b", re.I)
LEAD = re.compile(r"\b(cto|cio|cpo|cdo|chief|head|vp|svp|evp|avp|vice president|director|president)\b", re.I); STAFF = re.compile(r"\b(staff|principal|architect|lead|manager|distinguished|fellow|member of technical staff|mts|forward deployed)\b", re.I)
UNLEV = re.compile(r"\b(software|back ?end|full ?stack|ai|ml|agent\w*|llm|machine learning|data|applied|forward deployed|infrastructure|platform|distributed|systems software|c|cloud platform|product|blockchain|protocol|smart contract|crypto|quant\w*|trading)\b.*\b(engineer|developer)\b|\bproduct manager\b|\btechnical staff\b", re.I)
UNBAD = re.compile(r"\b(i|ii|iii|1|2|3|technician|support|it|bi|test|qa|automation tester|industrial|energy|thermal|network|sales|growth|mulesoft|sap|salesforce|servicenow|power ?bi|etl|wordpress|php|net|net sql|drupal|shopify|google|marketing|graduate|entry|new grad|2027|contract|freelance|part time|ios|android|react|angular|front ?end|web|ui|ux|game|unity|unreal|life400|cobol|abap|odoo|for hire|india|brazil|poland|mexico|colombia|argentina|philippines|remote india)\b", re.I)
UID = re.compile(r"-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$"); LOCK = threading.Lock(); STOP = [False]
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()
ATS = (("ashby", r"ashbyhq\.com"), ("greenhouse", r"greenhouse\.io"), ("lever", r"lever\.co"), ("workday", r"myworkday(jobs|site)\.com"), ("smartrecruiters", r"smartrecruiters\.com"), ("oraclecloud", r"oraclecloud\.com"), ("workable", r"workable\.com"),
       ("rippling", r"rippling\.com"), ("icims", r"icims\.com"), ("bamboohr", r"bamboohr\.com"), ("breezy", r"breezy\.hr"), ("pinpoint", r"pinpointhq\.com"), ("jazzhr", r"applytojob\.com"), ("gem", r"gem\.com"), ("kula", r"kula\.ai"), ("teamtailor", r"teamtailor\.com"))
def get(u):
    if STOP[0]: return ""
    for k in (0, 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as r: b = r.read(40000000); return (gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 406, 429, 503):
                with LOCK:
                    if not STOP[0]:
                        STOP[0] = True; b = json.load(open(BLK)); b[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                        json.dump(b, open(BLK + ".ka", "w"), indent=1); os.replace(BLK + ".ka", BLK); print("  REFUSED", e.code, u, flush=True)
            return ""
        except Exception: time.sleep(2)
    return ""
def ts(s):
    m = re.match(r"(\d{4}-\d\d-\d\d)(?:T(\d\d:\d\d:\d\d))?", s or "")
    return time.mktime(time.strptime(m.group(1) + " " + (m.group(2) or "12:00:00"), "%Y-%m-%d %H:%M:%S")) - time.timezone if m else 0
def one(u):
    b = get(u); time.sleep(GAP)
    for l in re.findall(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', b, re.S):
        if '"JobPosting"' not in l: continue
        try: x = json.loads(l)
        except ValueError: continue
        L = x.get("jobLocation") or []; L = L if isinstance(L, list) else [L]; loc = []
        for p in L:
            a = (p or {}).get("address") or {}; a = a if isinstance(a, dict) else {}; loc.append(", ".join(str(v) for v in (a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry")) if v))
        rq = x.get("applicantLocationRequirements") or []; rq = rq if isinstance(rq, list) else [rq]; C = [str((c or {}).get("name") or "") for c in rq if isinstance(c, dict)]
        v = txt(re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", b, flags=re.S)); m = re.search(r"\bPlace (.{2,200}?) Posted [A-Z][a-z]{2} \d", v); place = m.group(1) if m else ""; h = re.search(r"Apply on ([\w.-]+\.[a-z]{2,})", v); h = h.group(1) if h else ""
        rem = "TELECOMMUTE" in str(x.get("jobLocationType")) or bool(re.search(r"(?i)\bremote\b", " ".join(loc) + " " + place)); hy = bool(re.search(r"(?i)\bhybrid\b", " ".join(loc) + " " + place))
        bs = x.get("baseSalary") or {}; bs = bs if isinstance(bs, dict) else {}; q = bs.get("value") or {}; q = q if isinstance(q, dict) else {}; pay = ""
        try:
            lo, hi = q.get("minValue") or q.get("value"), q.get("maxValue") or q.get("minValue") or q.get("value")
            if bs.get("currency") in ("USD", None, "") and lo: pay = f"${float(lo):,.0f} - ${float(hi):,.0f}"
        except (TypeError, ValueError): pass
        o = x.get("hiringOrganization") or {}; co = (o.get("name") if isinstance(o, dict) else str(o)) or ""
        return dict(ats=next((n for n, r in ATS if re.search(r, h)), "site"), board="", company=co, title=txt(x.get("title")), url=u, ts=ts(str(x.get("datePosted") or "")), locs=[l for l in loc if l] + C, remote=rem, wp="Remote" if rem else ("Hybrid" if hy else ""),
                    emp=str(x.get("employmentType") or ""), pay=pay, jd=txt(x.get("description"))[:16000], host=h, place=place)
    return None
def main():
    if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); return
    t0 = time.time(); os.makedirs(MAPS, exist_ok=True); seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}
    if not os.environ.get("KA_REUSE"):
        for u in re.findall(r"<loc>\s*(https://www\.kariaa\.com/sitemap-jobs/i\d+\.xml)\s*</loc>", get("https://www.kariaa.com/sitemap-jobs.xml")):
            b = get(u); time.sleep(1.2)
            if b: open(os.path.join(MAPS, u.rsplit("/", 1)[1]), "w").write(b)
    W, n, win = [], 0, 0
    for f in sorted(os.listdir(MAPS)):
        for u, d in re.findall(r"<url>\s*<loc>\s*([^<]*?)\s*</loc>(?:\s*<lastmod>\s*([^<]*?)\s*</lastmod>)?", open(os.path.join(MAPS, f), errors="replace").read()):
            n += 1; m = UID.search(u)
            if not m or d[:10] < CD: continue
            win += 1; t = UID.sub("", u.rsplit("/", 1)[1]).replace("-", " ")
            if seen.get(m.group(1), "gone1") != "gone1" or not ns["ENG"].search(t) or ns["NO"].search(t) or BAD.search(t): continue
            if not ns["LEVEL"].search(t) and (UNBAD.search(t) or not UNLEV.search(t)): continue
            k = 3 if not ns["LEVEL"].search(t) else 0 if LEAD.search(t) else 1 if STAFF.search(t) else 2
            if k <= DEPTH: W.append((k, d, u, m.group(1)))
    W.sort(key=lambda w: w[1], reverse=True); W.sort(key=lambda w: w[0]); c = collections.Counter(w[0] for w in W); W = W[:MAX]
    print(f"kariaa: {n} postings, {win} dated since {CD}, to open {dict(c)} (leadership / staff level / senior / no level), this run {len(W)} | {time.time() - t0:.0f} s", flush=True)
    raw, k, old, gone, rp = [], 0, 0, 0, os.path.join(OUTD, f"ka_{tag}_raw.json")
    def save():
        for o, p in ((seen, SEEN), (raw, rp)): json.dump(o, open(p + ".tmp", "w")); os.replace(p + ".tmp", p)
    with cf.ThreadPoolExecutor(PAR) as ex:
        for w, r in zip(W, ex.map(lambda w: one(w[2]), W)):
            if not r:   # no posting on the page (closed, or a passing fault): one more try on a later run, then never again
                if not STOP[0]: gone += 1; seen[w[3]] = "gone" if seen.get(w[3]) == "gone1" else "gone1"
                continue
            k += 1; seen[w[3]] = time.strftime("%Y-%m-%d", time.gmtime(r["ts"])) if r["ts"] else ""
            if r["ts"] < CUT: old += 1
            else: raw.append(r)
            if k % 50 == 0: save()
            if k % 250 == 0: print(f"  {k} read, {len(raw)} in the window | {time.time() - t0:.0f} s", flush=True)
    save(); print(f"kariaa {tag}: opened {k}, older {old}, in the window {len(raw)}, no posting on {gone} pages | {'REFUSED' if STOP[0] else 'no refusal'} | {time.time() - t0:.0f} s", flush=True)
    screen(rp)
def screen(rp):
    env = dict(os.environ, HARVEST_FROM=rp); [env.setdefault(a, b) for a, b in (("GATES_NO_CAP", "1"), ("HARVEST_ALL", "1"), ("HARVEST_UNLEVELED", "1"), ("HARVEST_UNLEV_BAY", "180000"))]
    r = subprocess.run([sys.executable, os.path.join(HERE, "harvest.py"), "ka_k_" + tag, str(DAYS), "all"], env=env, cwd=HERE, capture_output=True, text=True)
    for ln in (r.stdout or "").splitlines():
        if ln.startswith("harvest ") or ln.startswith("  2"): print(ln[:300])
    if r.returncode: print("screen failed:", (r.stderr or "")[-400:])
    p = os.path.join(OUTD, "ka_k_" + tag + ".json")
    if os.path.exists(p): os.replace(p, os.path.join(OUTD, f"ka_{tag}.json"))
if __name__ == "__main__": main()
