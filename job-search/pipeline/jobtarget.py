"""jobtarget.py <tag> [days=7] [places|other|all] -> JobTarget's open job list (added 2026-12-28).

www.jobtarget.com distributes employers' own postings (often from Paylocity, Paycom, iCIMS, UKG... customers no other source shows).
robots.txt allows everything read here; its site maps (jobs/sitemaps/jt-jobs/sitemap-<n>.xml, ~21 files, ~517,000 live jobs) give each
job's title and city in the address and its date in <lastmod>. Steps: 1) site maps (kept in <scratchpad>/probe/jobtarget/<day>/, read
once a day); 2) titles that pass harvest.py's ENG / NO rules and no hardware / field words, dated inside the window; "places" = the
address names SF Bay, New York, New Jersey, remote or no real city; "other" = any other city (many remote jobs carry one);
3) each candidate's page once: schema.org JobPosting (employer, date, place, remote, pay, text) and the employer's own posting link.
4) harvest.py itself screens the survivors offline (HARVEST_FROM). JT_GAP (1.2 s). The first 401 / 403 / 406 / 429 / 503 pauses
www.jobtarget.com for 1 h in blocks.json and ends the run; opened pages are kept, so the same command continues.
Never apply through JobTarget: use the employer's link ("url").
Output: <scratchpad>/harvest/jt_<tag>_raw.json (pages read) and jt_<tag>.json (kept rows, ats from the link)."""
import datetime, glob, gzip, html, json, os, re, subprocess, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"; HOST = "www.jobtarget.com"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; WHICH = sys.argv[3] if len(sys.argv) > 3 else "places"
BLK = os.path.join(HERE, "blocks.json"); GAP = float(os.environ.get("JT_GAP") or 1.2); CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "BAY", "NONUS"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
HW = re.compile(r"\b(mechanical|electrical|civil|structural|manufactur\w*|spacecraft|launch|propulsion|avionics|thermal|hydraul\w*|hvac|industrial|process|quality|field|construction|plant|piping|geotech\w*|environmental|biomedical|chemical|materials?|optical|optoelectronics|rf|fpga|asic|analog|hardware|power|substation|transmission|highway|highwaycivil|roadway|bridge|water|wastewater|nuclear|maintenance|facilit\w*|reliability|test|sdet|network|security|cyber\w*|validation|packaging|project engineer|project manager|estimator|systems engineer|controls?|plcignition|robotic\w*|semiconductor|wafer|vehicle|automotive|autotech|aircraft|aerospace|naval|marine|gnc|harness|tooling|drilling|petroleum|mining|traffic|fire|acoustic\w*|commission\w*|energy|utility|sales|account|customer|support|desktop|help ?desk|clinical|nurs\w*|medical|lab|laborator\w*|scientist|professor|faculty|teacher|instructor|instructional|intern|internship|co op|coop|apprentice|technician|mechanic|operator|driver|payroll|recruit\w*|marketing|media|content|curriculum|stationary|resident|transportation|track|vdc|bim|welding|dv|bmc|modem|emir|static timing|memory architect|sharepoint|cisco|sailpoint|sap|abap|salesforce|servicenow|oracle|dynamics|workday|data entry|job developer|equity and technical|building technology|load rating|av)\b", re.I)
FOREIGN = re.compile(r"\b(germany|europe|madrid|brasov|vojvodina|croatia|bangalore|hyderabad|india|mumbai|delhi|pune|tripura|pakhtunkhwa|islamabad|karachi|lahore|punjab|pakistan|denmark|obwalden|turkey|toronto|canada|ontario|luxembourg|france|galway|utrecht|london|ireland|poland|romania|serbia|brazil|mexico|philippines|singapore|australia|japan|israel)\b", re.I)
PL = re.compile(r"\b(remote|virtual|work from home|work at home|home based|telecommute|telework|new york|brooklyn|manhattan|jersey city|hoboken|new jersey|san francisco|san jose|santa clara|sunnyvale|mountain view|palo alto|menlo park|redwood city|san mateo|foster city|burlingame|fremont|milpitas|cupertino|oakland|berkeley|pleasanton|san ramon|walnut creek|emeryville|campbell|los gatos|san carlos|bay area|hayward|dublin california|livermore|alameda|san bruno|san leandro|redwood shores|daly city|millbrae|petaluma|novato|(?:belmont|concord|brisbane|stanford|danville|lafayette|richmond|saratoga) california|other non us|united states|nationwide|anywhere)\b", re.I)
UPNY = re.compile(r"\b(rochester|buffalo|syracuse|albany|utica|latham|olean|plattsburgh|williamsville|new hartford|new windsor|silver creek|belleville)\b", re.I)
class Stop(Exception): pass
def get(u):
    time.sleep(GAP)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36", "Accept-Encoding": "gzip"}), timeout=60) as r:
            b = r.read(); return (gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "jobtarget.py"}
            tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise Stop(f"refused {e.code} at {u[:90]}")
        return ""
    except Exception: return ""
def ts(s):
    try: return datetime.datetime.fromisoformat((s or "").replace("Z", "+00:00")).timestamp()
    except ValueError: return 0
REMOTE = re.compile(r"\bremote\b|\bvirtual\b|telework", re.I)
REMTXT = re.compile(r"(?:100%|fully|completely|entirely) remote|remote[- ]first|remote \((?:US|U\.S\.|USA|United States)|\(remote\)|work from (?:anywhere|home) (?:in|within|across) the (?:US|U\.S\.|USA|United States)|(?:this|the) (?:is a|role is|position is|job is)(?: an?)?(?: fully)? remote|location:? remote|remote (?:within|in|across|from anywhere in) the (?:US|U\.S\.|USA|United States|continental)|remote (?:position|role|opportunity|job)\b", re.I)
NOTREM = re.compile(r"not (?:a )?(?:fully )?remote|no remote|remote (?:work )?is not|not eligible for remote|not available for remote", re.I)
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()
ATS = (("greenhouse.io", "greenhouse"), ("lever.co", "lever"), ("ashbyhq.com", "ashby"), ("myworkdayjobs", "workday"), ("paylocity.com", "paylocity"), ("bamboohr.com", "bamboohr"), ("breezy.hr", "breezy"), ("pinpointhq", "pinpoint"), ("applytojob.com", "jazzhr"), ("oraclecloud.com", "oraclecloud"), ("icims.com", "icims"), ("ultipro", "ukg"), ("ukg", "ukg"), ("workable.com", "workable"), ("smartrecruiters", "smartrecruiters"), ("jobvite", "jobvite"), ("paycomonline", "paycom"), ("adp.com", "adp"), ("dayforce", "dayforce"), ("successfactors", "successfactors"), ("teamtailor", "teamtailor"), ("rippling", "rippling"))
def page(h, u):
    d = {}
    for b in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', h, re.S):
        try: x = json.loads(b, strict=False)
        except ValueError: continue
        for y in (x if isinstance(x, list) else x.get("@graph") or [x]):
            if isinstance(y, dict) and y.get("@type") == "JobPosting": d = y
    if not d: return None
    J = d.get("jobLocation") or []; J = J if isinstance(J, list) else [J]; locs = [", ".join(str(a.get(k)) for k in ("addressLocality", "addressRegion", "addressCountry") if a.get(k)) for a in ((j or {}).get("address") or {} for j in J if isinstance(j, dict))]
    v = ((d.get("baseSalary") or {}).get("value") or {}); v = v if isinstance(v, dict) else {}; pay = f"${float(v['minValue']):,.0f} - ${float(v['maxValue']):,.0f}" if v.get("minValue") and v.get("maxValue") and float(v["maxValue"]) > 1000 else ""
    links = [html.unescape(x).split("\\")[0] for x in re.findall(r'https?://[^"\'<> ]+', h)]; L = [x for x in links if any(k in x for k, _ in ATS) and "jobtarget" not in x.split("?")[0]]
    m = re.search(r'\\?"(?:applyUrl|apply_url|externalUrl|jobUrl|originalUrl|company_apply_url)\\?":\s*\\?"(https?:[^"\\]+)', h); url = (L or ([m.group(1)] if m else []) or [u])[0]; url = re.sub(r"[?&](source|utm_[a-z]+|jtdemo)=[^&]*", "", url)
    jd = txt(d.get("description")); rem = d.get("jobLocationType") == "TELECOMMUTE" or bool(REMOTE.search(" ".join(locs) + " | " + jd[:200] + " | " + txt(d.get("title"))) or REMTXT.search(jd)) and not NOTREM.search(jd)   # JobTarget files remote jobs under "Other / Non-US, NY" or the head office's city
    return dict(ats=next((n for k, n in ATS if k in url), "other"), board=(d.get("hiringOrganization") or {}).get("name") or "", company=(d.get("hiringOrganization") or {}).get("name") or "", title=txt(d.get("title")), url=url, jt=u, ts=ts(d.get("datePosted")),
                locs=locs or ["US"], remote=rem, wp="Remote" if rem else "", emp=str(d.get("employmentType") or ""), pay=pay, jd=jd, links=sorted(set(L))[:6])
day = os.path.join(SC, "probe/jobtarget", time.strftime("%Y%m%d", time.gmtime())); os.makedirs(day, exist_ok=True); rp = f"{OUTD}/jt_{tag}_raw.json"; raw = {x["jt"]: x for x in json.load(open(rp))} if os.path.exists(rp) else {}; dp = f"{OUTD}/jt_{tag}_done.json"; done = set(json.load(open(dp))) if os.path.exists(dp) else set()
stop = "no refusal"; st = {}
def save(): [(json.dump(o, open(p + ".tmp", "w")), os.replace(p + ".tmp", p)) for o, p in ((list(raw.values()), rp), (sorted(done), dp))]
try:
    if not os.path.exists(day + "/complete"):
        for u in sorted(set(re.findall(r"https://www\.jobtarget\.com/jobs/sitemaps/jt-jobs/sitemap-\d+\.xml", get(f"https://{HOST}/jobs/sitemaps/jt-jobs/sitemap-index.xml")))):
            p = day + "/" + u.rsplit("/", 1)[-1]
            if not os.path.exists(p): t = get(u); open(p, "w").write(t) if t else None
        open(day + "/complete", "w").write("1")
    C = []
    for f in glob.glob(day + "/sitemap-*.xml"):
        for u, d in re.findall(r"<loc>([^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>", open(f, encoding="utf-8", errors="replace").read()):
            s = u.rsplit("/", 1)[-1].replace("-", " ")
            if ts(d) < CUT or not ns["ENG"].search(s) or ns["NO"].search(s) or HW.search(s) or FOREIGN.search(s) or UPNY.search(s): continue
            near = bool(PL.search(s))
            if WHICH == "places" and not near or WHICH == "other" and (near or not ns["LEVEL"].search(s)): continue
            C.append((not ns["LEVEL"].search(s), u))
    C = [u for _, u in sorted(set(C))]; print(f"candidates {len(C)} | already read {len([u for u in C if u in done])}", flush=True)
    for i, u in enumerate([u for u in C if u not in done]):
        h = get(u); done.add(u); x = page(h, u) if h else None; st["opened"] = st.get("opened", 0) + 1
        if x: raw[u] = x
        else: st["no data"] = st.get("no data", 0) + 1
        if i % 40 == 39: save(); print(f"  ... {i + 1}", st, flush=True)
except Stop as e: stop = str(e)
save(); print(f"jobtarget {tag} {WHICH}: {len(raw)} pages read | {stop} | {st}")
fr = f"{OUTD}/jt_{tag}_from.json"; json.dump([{**x, "ats": x["ats"]} for x in raw.values()], open(fr, "w"))
r = subprocess.run([sys.executable, "harvest.py", f"jts_{tag}", str(int(DAYS)), "all"], cwd=HERE, env={"HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000", **os.environ, "HARVEST_FROM": fr, "GATES_NO_CAP": "1"}, capture_output=True, text=True, timeout=300); print((r.stdout + r.stderr)[-1500:])
