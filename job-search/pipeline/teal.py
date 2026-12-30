"""teal.py <tag> [days=7] [lead|eng|all|screen] -> Teal's job index (www.tealhq.com; added 2026-12-28).

Teal copies ~3.6 million openings from employers' own career sites. robots.txt: "Allow: /", and its ~80 public site maps list every job page
(title in the address, last-changed day). A job page carries the employer, posting date, place, remote flag, pay, full text and the employer's
own application link (Greenhouse, Ashby, Lever, Workday, iCIMS, Paycom...), so one read gives a complete row.
Step 1 reads the maps once a day (TEAL_MAPS=<yyyymmdd> to reuse) and keeps the pages in the window whose title fits: harvest.py's ENG / NO rules and OUT below
(structural, electrical, substation... engineering that harvest.py's sources never list). Step 2 opens the pages 1 s apart (TEAL_GAP), most senior titles first:
"lead" = director and up, heads, managers; "eng" = the leveled engineering / product / architect titles; "all" = both, then unleveled ones.
Step 3 lets harvest.py screen the rows offline (HARVEST_FROM: the same title, place, pay, window, never-apply, interviewing and per-company rules).
Later the same day: TEAL_MAPS=<yyyymmdd>b (reads the maps again) TEAL_SKIP=<earlier tags>. Resumable: harvest/tl_<tag>_done.json, tl_<tag>_raw.json, kept rows tls_<tag>.json. TEAL_MAX pages per run (3000). The first 401 / 403 / 406 / 429 / 503
pauses www.tealhq.com for 1 h in blocks.json and ends the run; the same command continues. Never apply through Teal: rows use the employer's link."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
import never_hosts; never_hosts.stop("www.tealhq.com")   # 2026-12-30
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g
from rows import rank
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"; HOST = "www.tealhq.com"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; WHAT = sys.argv[3] if len(sys.argv) > 3 else "lead"
GAP = float(os.environ.get("TEAL_GAP") or 1.0); MAX = int(os.environ.get("TEAL_MAX") or 3000); BLK = os.path.join(HERE, "blocks.json")
CUT = time.time() - DAYS * 86400; CUTD = time.strftime("%Y-%m-%d", time.gmtime(CUT)); DAY = os.environ.get("TEAL_MAPS") or time.strftime("%Y%m%d", time.gmtime())
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "NO", "LEVEL"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
OUT = re.compile(r"structural|substation|transmission line|distribution|protecti(ve|on) (relay|and|control|system)|piping|pipeline integrity|hvac|mechanical|electrical|civil\b|geotech|bridge|highway|roadway|traffic|transportation|rail\b|transit|aviation|airport|water|wastewater|hydro|environmental|nuclear|reactor|petroleum|reservoir|drilling|subsea|chemical|process (engineer|chem|safety|development|control)|thermal|combustion|propulsion|aero|avionics|airframe|flight|spacecraft|satellite|payload|missile|weapon|radar|sonar|antenna|\brf\b|microwave|optic|photonic|laser|analog|mixed signal|asic|fpga|vlsi|\brtl\b|silicon|semiconductor|wafer|packaging|pcb|circuit|power electronics|motor|robot|mechatron|firmware|embedded|hardware|manufactur|industrial|tooling|machin|weld|casting|mold|plastics|material|metallurg|corrosion|quality|test (engineer|lead|manager)|validation|reliability|maintenance|facilit|plant|building|construction|architectural|studio|interior|landscape|project (engineer|architect|manager)|estimat|survey|surve|field (engineer|service|application)|fire |safety|plumb|sales|marketing|account|recruit|talent|nurs|clinic|medical|patient|pharma|bio|genom|lab\b|laborator|scientist|research|teach|instruct|professor|faculty|curriculum|chef|food|beverage|store|retail (?!tech)|merchan|warehouse|logistics|supply chain|procure|fleet|driver|real estate|property|leasing|hotel|event|music|film|video game artist|audio|acoustic|naval|marine|ship|vessel|cyber|security|soc\b|threat|penetration|network|telecom|wireless|voice|help ?desk|desktop|support|sap\b|s 4hana|abap|oracle (ebs|erp|fusion|hcm|cloud)|peoplesoft|workday|servicenow|salesforce|dynamics|sharepoint|power platform|palantir|guidewire|pega|mainframe|cobol|intern\b|internship|apprentice|co op|junior|entry level|associate (?!director|vice|principal)|cleared|clearance|ts sci|secret|polygraph|\bdod\b|navy|army|air force|federal|defense|german|french|spanish|mandarin|part time|contract\b|temporary|1099|corp to corp|c2c|w2", re.I)
# "soft" words (2026-12-28): harvest.py's NO rule drops any title with them, e.g. "Director of Engineering, Asset Management" or "Principal Architect, Finance Systems". Senior titles
# with a core engineering / product / technology noun and only soft words are kept apart in tl_soft_<map name>.json; open them with TEAL_MAPS=<file name without tl_maps_> after a look at the list.
SOFTW = r"finance\b|financial planning|asset management|founding|operations\b|quality|reliability|detection|people|implementation|medical|pharma\w*|supply chain|business systems|r&d|\bpower\b|power\b|production engineer\w*|product architect|\bsoc\b|deployments\b|field|design\w*|analyst|\berp\b|telecom\w*|optics|safety"
_no = re.search(r'^NO = re\.compile\((r".*"), re\.I\)$', src, re.M).group(1); _no = eval(_no); _words = [w for w in SOFTW.split("|")]
for _w in _words: _no = _no.replace("|" + _w + "|", "|", 1)
NO2 = re.compile(re.sub(r"\^\(\?:\(\?! - \).*$", "", _no).rstrip("|") or r"$^", re.I)   # the plain word group only, without the soft words and without the conditional marketing / legal / risk groups
CORE = re.compile(r"\b(engineering|engineer|software|architect|architecture|technology|technologies|developer|cto|cio|chief (technology|information|product|data|ai|digital)|product (manager|management|lead|leader|director)|platforms?|machine learning|data engineering|digital assets?|blockchain|crypto|tokeni[sz]ation|ai)\b", re.I)
LEADT = re.compile(r"\b(cto|cio|cdo|cpo|caio|chief|president|vp|svp|evp|avp|director|head|manager|mgr|managing)\b", re.I)
class Stop(Exception): pass
def get(u):
    time.sleep(GAP)
    for n in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36", "Accept": "text/html,application/xml,*/*", "Accept-Encoding": "gzip"}), timeout=60) as r:
                b = r.read(); import gzip; return (gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 406, 429, 503):
                d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": f"teal.py at {GAP} s"}
                tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise Stop(f"refused {e.code}")
            return None
        except Exception: time.sleep(3)
    return None
txt = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
def ts(s):
    try: return datetime.datetime.fromisoformat((s or "").replace("Z", "+00:00")).timestamp()
    except ValueError: return None
ATS = [("greenhouse", r"greenhouse\.io|gh_jid="), ("ashby", r"ashbyhq\.com|ashby_jid="), ("lever", r"jobs\.lever\.co|lever-source"), ("workday", r"myworkdayjobs\.com|myworkdaysite\.com"), ("oraclecloud", r"oraclecloud\.com"), ("icims", r"icims\.com"), ("smartrecruiters", r"smartrecruiters\.com"),
       ("workable", r"workable\.com"), ("rippling", r"rippling\.com"), ("bamboohr", r"bamboohr\.com"), ("jazzhr", r"applytojob\.com"), ("paylocity", r"paylocity\.com"), ("jobvite", r"jobvite\.com"), ("breezy", r"breezy\.hr"), ("pinpoint", r"pinpointhq\.com"), ("kula", r"kula\.ai"), ("teamtailor", r"teamtailor\.com"), ("ukg", r"ultipro\.com|ukg\.net"), ("dayforce", r"dayforcehcm"), ("paycom", r"paycomonline"), ("adp", r"\badp\.com"), ("gem", r"jobs\.gem\.com")]
SKIPL = re.compile(r"tealhq\.com|linkedin\.com/company/tealhq|schema\.org|googletagmanager|gstatic|googleapis|cloudflare|facebook|twitter|instagram|youtube|tiktok|w3\.org|sentry|segment|intercom|clearbit|logo|assets|\.(png|jpg|svg|css|js|webp|ico)(\?|$)|apps\.apple|play\.google|chromewebstore|chrome\.google", re.I)
def page(u):
    p = get(u)
    if not p: return None
    m = re.search(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', p, re.S)
    try: d = json.loads(m.group(1)); d = d[0] if isinstance(d, list) else d
    except Exception: return None
    if d.get("@type") != "JobPosting": return None
    L = d.get("jobLocation"); L = L if isinstance(L, list) else [L] if L else []; locs = []
    for l in L:
        a = (l or {}).get("address") or {}; s = ", ".join(x for x in (a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry")) if isinstance(x, str) and x); locs += [s] if s else []
    v = ((d.get("baseSalary") or {}).get("value") or {}); lo, hi = v.get("minValue"), v.get("maxValue"); unit = (v.get("unitText") or "").upper()
    if hi and unit == "HOUR": lo, hi = (lo or hi) * 2080, hi * 2080
    links = [html.unescape(x) for x in re.findall(r'https?://[^"\'<>\s\\]+', p)]; links = [x for x in dict.fromkeys(links) if not SKIPL.search(x)]
    app = next((x for k, rx in ATS for x in links if re.search(rx, x, re.I)), None) or next((x for x in links if re.search(r"job|career|apply|position|opening|requisition", x, re.I)), None)
    ats = next((k for k, rx in ATS if app and re.search(rx, app, re.I)), "other"); jd = txt(d.get("description")); ex = " ".join(txt(" ".join(d[k]) if isinstance(d.get(k), list) else str(d.get(k) or "")) for k in ("responsibilities", "qualifications", "experienceRequirements", "skills", "jobBenefits"))
    co = (d.get("hiringOrganization") or {}).get("name") or ""; rem = d.get("jobLocationType") == "TELECOMMUTE"; et = d.get("employmentType"); et = " ".join(et) if isinstance(et, list) else et or ""
    return dict(ats=ats, board=co, company=co, title=d.get("title") or "", url=app or u, apply_url=app or u, teal=u, ts=ts(d.get("datePosted")), locs=locs or (["Remote, United States"] if rem else []), remote=rem, wp="Remote" if rem else "", emp=et.replace("_", " ").title(), pay=f"${int(lo or hi):,} - ${int(hi):,}" if hi else "", jd=(jd + " " + ex).strip())
REMT = re.compile(r"(100 ?%|fully|completely|entirely|permanently) remote|remote[- ]first|\b(role|position|job|opportunity|team|company) (is|can be|may be|will be|operates)( [\w-]+){0,3} remote|remote[- ](role|position|opportunity|job|eligible|friendly|within|in the u|across the u|anywhere|from anywhere|u\.?s|united states|candidates|applicants)|(can|may|will|to) (be )?(work|performed|done) (fully |100% )?remotely|(work|works|working) (fully |100% )?remotely (from|within|in|across|anywhere)|work(ing)?[- ]from[- ](home|anywhere)|open to remote|telecommut|telework|location: ?remote|distributed (team|company)|virtual (role|position)", re.I)
HYBOR = re.compile(r"hybrid(,| or|/| and)( \w+){0,3} remote|remote(,| or|/| and)( \w+){0,3} hybrid|(fully|100 ?%|completely) remote|remote (candidates|applicants)|open to remote|remote (is )?(possible|considered)|or (fully )?remote\b", re.I)
NOTR = re.compile(r"\bhybrid\b|on-?site (at least|[\w-]+ days?|role|position|presence|work|in|at|requirement|schedule)|(work|works|working|fully|100% |is|requires?|be) on-?site|in[- ]office|in the office|in[- ]person (role|position|work|at|in|at least|\w+ days)|\b(\d|one|two|three|four|five|2-3|3-4)[- ]?(or more |\+ )?days? (a|per|each|every) week|based (in|at|out of) (our|the|its|[\w’'&. ]{2,40}(’s|'s))[^.]{0,60}\b(office|headquarters|campus)|(office|headquarters|campus)[- ]based|within commuting distance|not (eligible for )?remote|no remote", re.I)
BAYT = re.compile(r"\b(based|located|location|locations|office|offices|hybrid|on-?site|headquarters|headquartered|hub|hubs|from|either|near)\b[^.]{0,140}\b(San Francisco|Bay Area|Palo Alto|Mountain View|Sunnyvale|Santa Clara|San Jose|Menlo Park|Redwood City|San Mateo|Foster City|Cupertino|Fremont|Oakland|Emeryville|Pleasanton|South San Francisco|Burlingame|Silicon Valley)\b", re.I)
NYT = re.compile(r"\b(based|located|location|locations|office|offices|hybrid|on-?site|headquarters|headquartered|hub|hubs|either|near)\b[^.]{0,140}\b(New York( City)?|NYC|Manhattan|Brooklyn)\b", re.I)
# "Lunches provided in office", "dog-friendly office", "in-office snacks": perks, no work rule (2026-12-30: a remote role was hidden by them)
PERK = re.compile(r"(?:lunch\w*|breakfast|dinner|meals?|snacks?|food|coffee|beverages?|kitchen|gym|fitness|massage|perks?|dog[- ]friendly|pet[- ]friendly|dogs?|parking|happy hours?|events?|catered|stocked)\b[^.!?;•\n]{0,45}?\b(?:in[- ]office|in the office|on-?site|in[- ]person)|(?:in[- ]office|on-?site|in[- ]person)\s+(?:\w+\s+){0,2}?(?:lunch\w*|breakfast|dinner|meals?|snacks?|food|coffee|beverages?|gym|fitness|massage|perks?|events?|parties|gatherings?|off-?sites?|retreats?|meet-?ups?|summits?|training|onboarding|interviews?|childcare|parking|health|wellness|amenities)",re.I)
STRONGR = re.compile(r"\bremote[- ]based\b|\bthis (?:is )?(?:an? )?(?:fully |100% |u\.?s\.?[- ])?remote\b[^.]{0,60}\b(?:role|position|job|opportunity)\b|\b(?:role|position|job|opportunity) (?:is|will be) (?:based )?(?:fully |100% |entirely )?remote\b|open to candidates (?:located |based |living )?(?:in|across|anywhere in|within) the (?:united states|u\.?s\.?a?)\b[^.]{0,90}time zones?",re.I)
HYBT = re.compile(r"\bhybrid[- ](?:(?:and|or) )?(?:multi-?cloud|cloud|search|retrieval|architectures?|infrastructures?|data(?:base)?s?|rag|networks?|identity|workloads?|on-prem\w*|integrations?|quantum|apps?|applications?|it)\b|\b(?:cloud|on-prem\w*|multi-?cloud|single-?cloud|saas)\b[^.]{0,25}\bhybrid\b(?! (?:work|role|schedule|position|office|arrangement|setting|model))", re.I)   # "hybrid cloud", "cloud, hybrid and on-prem environments": technology, no work rule
def fix(x):
    """Teal flags many hybrid jobs as TELECOMMUTE and files a job under one of its cities: take both from the text (2026-12-28)."""
    full = x["jd"].replace("\\n", " "); t = HYBT.sub(" ", PERK.sub(" ", full)); h, r = bool(NOTR.search(t)), bool(REMT.search(t)); flag = x.get("flag", x["remote"]); y = dict(x, flag=flag, jd=full)
    y["remote"] = r and (bool(HYBOR.search(t)) or not re.search(r"\bhybrid\b|days? (a|per|each|every) week (in|on|at)|in[- ]office|in the office|on-?site (at least|\w+ days)", t, re.I)) if h else (r or flag)
    if not y["remote"] and flag and STRONGR.search(full) and not re.search(r"\bhybrid\b", t, re.I): y["remote"] = True   # the text itself says "this is a remote role"
    y["wp"] = "Remote" if y["remote"] else "Hybrid" if re.search(r"\bhybrid\b", t, re.I) else ""; L = [l for l in x["locs"] if l != "Remote, United States" or y["remote"]]; j = " ".join(L)
    if BAYT.search(t) and not re.search(r", CA\b", j): L.append(BAYT.search(t).group(2) + ", CA, US")
    if NYT.search(t) and not re.search(r"New York|, NY\b", j): L.append("New York, NY, US")
    y["locs"] = L or ["United States"]; return y
def screen():
    """One row per company + title, the oldest date seen (a job Teal also filed weeks ago is not new)."""
    B = {}
    for x in raw.values():
        y = fix(x); k = (g.key(y["company"]), re.sub(r"[^a-z0-9]+", " ", y["title"].lower()).strip())
        if k in B: o = B[k]; o["locs"] += [l for l in y["locs"] if l not in o["locs"]]; o["remote"] |= y["remote"]; o["ts"] = min([t for t in (o["ts"], y["ts"]) if t] or [None]); o["pay"] = o["pay"] or y["pay"]
        else: B[k] = y
    q = rp.replace("_raw", "_fix"); json.dump(list(B.values()), open(q, "w"))
    r = subprocess.run([sys.executable, "harvest.py", f"tls_{tag}", str(int(DAYS)), "all"], cwd=HERE, env={"HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000", **os.environ, "HARVEST_FROM": q, "GATES_NO_CAP": "1"}, capture_output=True, text=True, timeout=600); print((r.stdout + r.stderr)[-9000:])
mp, rp, dp = f"{OUTD}/tl_maps_{DAY}.json", f"{OUTD}/tl_{tag}_raw.json", f"{OUTD}/tl_{tag}_done.json"
raw = {x["teal"]: x for x in json.load(open(rp))} if os.path.exists(rp) else {}; done = set(json.load(open(dp))) if os.path.exists(dp) else set()
for _t in filter(None, os.environ.get("TEAL_SKIP", "").split(",")):   # TEAL_SKIP=a1228,a1228e: pages read under earlier tags are not opened again (a later run the same day reads only what is new)
    if os.path.exists(f"{OUTD}/tl_{_t}_done.json"): done |= set(json.load(open(f"{OUTD}/tl_{_t}_done.json")))
def save(): [(json.dump(o, open(p + ".tmp", "w")), os.replace(p + ".tmp", p)) for o, p in ((list(raw.values()), rp), (sorted(done), dp))]
st = {"opened": 0, "row": 0}; stop = "no refusal"
if WHAT == "screen": screen(); sys.exit(0)   # re-screen offline what has been read so far, also while a read is running
try:
    if os.path.exists(mp): C = json.load(open(mp))
    else:
        maps = re.findall(r"<loc>([^<]+teal-jobs-\d+\.xml)</loc>", get(f"https://{HOST}/sitemap-index.xml") or ""); C, seen, tot, S = [], set(), 0, []
        ALLT = open(f"{OUTD}/tl_all_{DAY}.tsv", "w")   # 2026-12-29: every page of the window (date, address; the title is in the address), to look for title classes the rules miss without reading the maps again
        for n, m in enumerate(maps):
            for u, d in re.findall(r"<loc>([^<]+)</loc>\s*<lastmod>([^<]+)", get(m) or ""):
                tot += 1
                if d[:10] < CUTD: continue
                ALLT.write(d[:10] + "\t" + u.rsplit("/", 1)[1] + "\n")
                t = re.sub(r"_[^_]*$", "", u.rsplit("/", 1)[1]).replace("-", " ").strip()
                if ns["ENG"].search(t) and not ns["NO"].search(t) and not OUT.search(t) and u not in seen: seen.add(u); C.append([t, u, d[:10]])
                elif u not in seen and ns["LEVEL"].search(t) and CORE.search(t) and ns["NO"].search(t) and not NO2.search(t) and not OUT.search(t): seen.add(u); S.append([t, u, d[:10]])
            if n % 10 == 9: print(f"  maps {n + 1}/{len(maps)}: {tot} jobs, {len(C)} fit", flush=True)
        ALLT.close(); json.dump(S, open(f"{OUTD}/tl_soft_{DAY}.json", "w")); json.dump(C, open(mp, "w")); print(f"soft-word titles: {len(S)}"); print(f"maps read: {tot} jobs, {len(C)} with a fitting title in {DAYS} days", flush=True)
    A = [c for c in C if LEADT.search(c[0])]; B = [c for c in C if not LEADT.search(c[0]) and ns["LEVEL"].search(c[0])]; Z = [c for c in C if not LEADT.search(c[0]) and not ns["LEVEL"].search(c[0])]
    todo = {"lead": A, "eng": B, "all": A + B + Z, "none": []}[WHAT]; todo = [c for c in todo if c[1] not in done]; todo.sort(key=lambda c: (not LEADT.search(c[0]), rank(c[0])))
    print(f"titles: leadership {len(A)}, leveled {len(B)}, unleveled {len(Z)} | to open now {min(len(todo), MAX)} of {len(todo)}", flush=True)
    for t, u, d in todo[:MAX]:
        x = page(u); st["opened"] += 1; done.add(u)
        if x: st["row"] += 1; raw[u] = x
        if st["opened"] % 100 == 0: save(); print(f"  ... {st}", flush=True)
except Stop as e: stop = str(e)
save(); print(f"teal {tag}: {len(raw)} postings read | {stop} | {st}")
screen()
