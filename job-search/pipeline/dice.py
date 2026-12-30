"""dice.py <tag> -> fresh Dice.com roles from public, signed-out pages, screened and resolved to the employer's own posting
(added 2026-12-03 for the "dice" lane in LANES.md; research only: never signs in, never applies).

robots.txt (www.dice.com; read once per run, cached 24 h) disallows /jobs?q*, /jobs/?q*, /job (but allows /jobs and
/job-detail), /apply-redirect*, /jobs/dc-* and /jobs/djt-*. So this tool never sends a keyword search (no q parameter at
all) and never follows an apply link: it reads the filter-only listing pages (/jobs?filters.postedDate=...; Dice links
pages of this kind itself) for remote US, for the SF Bay Area (50 mi around San Francisco, remote left out) and for New York
hybrid (10 mi around New York City, Hybrid only; since 2026-12-10), screens
every card (posting age, full-time only, no third-party / contract, harvest.py title rules plus an IT-title rule,
staffing names and recruiter-style summaries, location, pay floor, gates.allow), then reads each survivor's public
/job-detail page: the JobPosting JSON-LD (date, location, pay, description) and the page data's applicationDetail (the
employer's own apply URL, read from the page). Every dice.com URL is checked against robots.txt (longest match wins,
RFC 9309) before it is sent.
Routing: a Greenhouse URL -> greenhouse_bot with https://job-boards.greenhouse.io/<board>/jobs/<id> (company-site
?gh_jid= links are matched to a board in boards.json; each Greenhouse job is confirmed with one boards-api lookup);
Ashby / Lever -> one_click; anything else, Easy Apply or e-mail -> apply_myself with the Dice link as url and the
employer link, when known, as apply_url. Ad / tracking wrappers (doubleclick, appljack ...) are never followed: the
employer URL a wrapper carries is taken from the link itself (tracking parameters dropped), otherwise the row keeps the
Dice link only.
Pacing: dice.com one request every DICE_GAP s (default 3.5), at most DICE_MAX per run (default 40); ATS lookups 3 s apart.
The first 401/403/406/429/503 (or a bot-check page) pauses that host 24 h in blocks.json (merge-on-write) and the run
sends it nothing more. Pages are cached in <scratchpad>/dice_cache for DICE_CACHE_H hours (default 8), so a re-run
(for example after a hand review with DICE_DROP) costs no new listing requests.
Env: DICE_HOURS posting window in hours (default 48; Dice's facet Today / Last 3 Days / Last 7 Days is chosen to cover it and
the cards are then cut to the window), DICE_LEAD_HOURS a longer window for leadership titles (exec / director / manager by
gates.level; default DICE_HOURS; the facet covers the larger of the two; 2026-12-12), DICE_PAGES listing pages per search (default 6, 30 cards each; Dice ignores pageSize),
DICE_DETAIL max detail pages (default 25; 0 = list and screen only), Search kinds (DICE_SEARCHES, 2026-12-12): remote, bay (50 mi around SF; Dice forces includeRemote, so it also returns every
US-remote job and a 7-day query passes Dice's 25-page / 750-card cap), baysf + baysb (two On-Site circles, SF 30 mi and
Sunnyvale 20 mi, each under the cap for 7 days: use them instead of bay for 7-day windows), nyc (Hybrid-typed jobs within
10 mi of New York City) and nycon (On-Site-typed New York jobs: kept at the card stage, then only when the posting text states
a hybrid schedule; New Jersey stays out). A 7-day remote,baysf,baysb,nyc,nycon pass is about 80 listing pages: set DICE_MAX.
DICE_DROP '|'-separated company names or job guids
dropped on hand review, DICE_KEEP '|'-separated job guids restored on hand review (they skip the title, staffing-name and
recruiter-account card rules only), DICE_SEARCHES (default remote,bay,nyc; nyc = Hybrid listings within 10 mi of New York City,
added 2026-12-10 for the applicant's New York hybrid rule), DICE_EASY (default false: Easy Apply listings left out; on
2026-12-03 they were 300 of 575 remote full-time cards, nearly all staffing shops), DICE_GH_LOOKUP (default 1; 0 = no
Greenhouse request at all: greenhouse_bot rows carry the board / id built from the employer link and boards.json, unconfirmed,
for lanes whose Greenhouse checks the main session runs). Listing results are not sorted by
date, so a partial page range is a sample of the window, not its newest part. Run with GATES_NO_CAP=1 in the 2026-12-03
mode. Detail-stage drops are printed for review (the rules are conservative; restore a wrong drop by hand).
Output: <scratchpad>/lanes/dice_<tag>.json (LANES.md rows, leadership first) and <scratchpad>/harvest/dice_<tag>_cards.json
(every card with its screening result)."""
import json, os, re, sys, time, html, hashlib, random, datetime, urllib.request, urllib.error, urllib.parse
import never_hosts; never_hosts.stop("www.dice.com")   # 2026-12-30
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g
SC = os.environ.get("SC", "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad")
TAG = sys.argv[1] if len(sys.argv) > 1 else time.strftime("%Y%m%d")
HOURS = float(os.environ.get("DICE_HOURS", "48"))
LEAD_HOURS = float(os.environ.get("DICE_LEAD_HOURS") or HOURS)   # 2026-12-12: leadership titles (gates.level exec / director / manager) may get a longer window than IC titles (lane brief: IC 3 days, leadership 7 days)
_WIN = max(HOURS, LEAD_HOURS)
POSTED = "ONE" if _WIN <= 24 else "THREE" if _WIN <= 72 else "SEVEN"   # Dice's posting-date facet: Today / Last 3 Days / Last 7 Days
PAGES = int(os.environ.get("DICE_PAGES", "6"))
GAP = max(3.0, float(os.environ.get("DICE_GAP", "3.5")))
MAXREQ = int(os.environ.get("DICE_MAX", "40"))
DETAIL = int(os.environ.get("DICE_DETAIL", "25"))
CACHE_H = float(os.environ.get("DICE_CACHE_H", "8"))
DROP = {x.strip().lower() for x in os.environ.get("DICE_DROP", "").split("|") if x.strip()}
KEEP = {x.strip().lower() for x in os.environ.get("DICE_KEEP", "").split("|") if x.strip()}   # 2026-12-04: job guids restored on hand review (a title / name / account-type rule misfired: "Engineering Manager - Payroll", Ripple's "Recruiter" account)
SEARCH_KINDS = [x for x in os.environ.get("DICE_SEARCHES", "remote,bay,nyc").split(",") if x]   # 2026-12-10: nyc = New York hybrid listings (10 mi around New York City, Hybrid only)
GH_LOOKUP = os.environ.get("DICE_GH_LOOKUP", "1") != "0"   # 2026-12-04: "0" sends no Greenhouse request (lanes whose Greenhouse checks the main session runs)
EASY = os.environ.get("DICE_EASY", "false")   # "false": leave out Dice Easy Apply listings (mostly staffing shops; applying needs the applicant's Dice login); "any": keep them; "only": Easy Apply listings alone (2026-12-04, to look for direct employers among them)
CACHE = os.path.join(SC, "dice_cache"); os.makedirs(CACHE, exist_ok=True)
for d in ("lanes", "harvest"): os.makedirs(os.path.join(SC, d), exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}

# title / location / staffing rules shared with harvest.py (read from its source, as builtin.py does)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re, "os": os}
for nm in ("ENG", "LEVEL", "NO", "NONUS", "USOK", "BAY", "BAY_SURE", "US_CITY", "STAFF", "EAST", "NY_LEAD"):   # 2026-12-05: loc_ok() uses BAY_SURE since 2026-12-04 20:41Z; this file copies only the def body, so without it every card raised NameError
    exec(re.search(rf"^{nm} = re\.compile\(.*\)(?=\s*(?:#.*)?$)", src, re.M).group(0), ns)   # 2026-12-14: a trailing comment after the closing parenthesis (harvest.py BAY_SURE "# ... Los Altos (Cheiron) added") had stopped every run
for fn in ("loc_ok", "pay_max"):
    exec(re.search(rf"^def {fn}\(.*?(?=^\S)", src, re.M | re.S).group(0), ns)
ITX = re.compile(r"(?-i:(?<![A-Za-z])(IT|I\.T\.)(?![A-Za-z]))|information technology|information systems|\bcio\b|chief information officer|help ?desk|desktop (?:support|technician|engineer|administrator|services)|service ?now|\bm365\b|office 365|sharepoint|dynamics 365|mainframe|cobol|\bas/?400\b|peoplesoft|workday (developer|engineer|integration)|guidewire|duck ?creek|pega\b|\bmulesoft\b|tibco|\bboomi\b|informatica|\betl developer\b|\bsql developer\b|\bdba\b|database administrator|citrix|vmware|active directory|\bsccm\b|\bintune\b", re.I)
DICE_NO = re.compile(r"cyber\w*|\biam\b|\bicam\b|identity|sailpoint|process engineer|wafer|transmission line|substation|nuclear|balance of plant|\besd\b|mission systems|integration developer|\bedi\b|\bplc\b|scada|hvac|structural|piping|\bcivil\b|\bclinical (?:engineer|specialist|research|trial|lab)\w*|\blab\b|validation|turbine|excitation|access management|\bpam\b|generator|switchgear|protection (and|&) control|\bp&c\b|\bgrid\b|utilit(y|ies)|geotechnical|environmental|wastewater|traffic|bridge|survey\w*|drafter|\bcad\b|\bbim\b|revit|\bot\b|\bgis\b|\bspecialist\b", re.I)   # Dice titles that pass harvest.py rules but are not software roles
TERMS = re.compile(r"\b(w-?2|c2c|corp[- ]to[- ]corp|1099|contract|contractor|temp|temporary|part[- ]time|hourly|per hour|/hr|h-?1b|gc|usc)\b", re.I)
STAFF2 = re.compile(r"\b(consult\w*|staffing|recruit\w*|talent|search|hires?|hiring|workforce|manpower|infotech|info ?tech|infosystems|info systems|soft ?tech|softsol\w*|technosoft|techno ?soft|it services|it solutions|it consult\w*|global services|global soft|tek\b|\w+tek|\w+soft (inc|llc|solutions)|solutions,? (inc|llc|corp|pvt)|systems,? (inc|llc)|technologies,? (inc|llc)|tech solutions|technology solutions|private limited|pvt\.? ?ltd|\(ics\)|resources|associates,? inc|placement|outsourc\w*|nearshore|offshore)\b|\((ics|cai)\)", re.I)
STAFF3 = re.compile(r"\b(robert half|insight global|teksystems|apex systems|randstad|collabera|diverse lynx|hays|kforce|motion recruitment|brooksource|experis|akkodis|modis|genesis10|mindlance|judge group|vaco|harvey nash|cynet|bcforward|infinite computer|accion labs|tekaccel|lumen solutions|ltimindtree|mindtree|mphasis|hcl\w*|synechron|virtusa|persistent systems|zensar|photon|cai|compqsoft|astreya|nagarro|sogeti|ust( global)?|yoh|aerotek|allegis|beacon hill|russell tobin|addison group|system one|volt|kelly services|adecco|manpower\w*|spherion|dexian|procom|eliassen|matlen silver|talentburst|pyramid consulting|ampcus|ascii group|artech|idexcel|net2source|nityo|rangam|sonsoft|sriven|syntel|us tech solutions|v-?soft|vdart|xoriant|zolon|iris software|tanson|kanini|saxon global|stefanini|softpath|sysmind|ascendion|birlasoft|coforge|kpit|sonata software|happiest minds|mastech|ciber|unisys|booz allen|guidehouse|west monroe|perficient|credera|thoughtworks|publicis sapient|eviden|atos|dxc|kyndryl|cgi|kpmg|luxoft|endava|softserve|ciklum|innowise|itransition|10pearls|3pillar|bairesdev|turing|toptal|andela|crossover|dataannotation|outlier|alignerr|mercor|micro1|braintrust|a-?line|kappium|oraapps|helishores|exatech|nexiva|codeforce|prohires|purple hires|two95|tekaccel|spiceorb|marici|arnex|apetan|acro service|alliance it|altitude technology|bitsoft|blue space|collasys|edgeall|ekman|honorvet|ics global|it associates|it first source|jc corporations|leo does it|m2s tech|nimbusaitech|people force|primus global|rapsys|rivago|sra staffing|ssi people|saim technologies|sansutek|shree narayani|softcom|soojh|super technology|the dignify|top prospect|ecom solutions|4 consulting|aaratechnologies|ait global|aivanta|algo soft|allied consultants|amaze systems|amtex|anagha|aroha|avancer|cardinal integrated|chitech|cloud data vision|cloud destinations|cloudious|cognisoft|collaborate solutions|comtech global|conflux|critical river|cyber sphere|dcm infotech|dgn technologies|digitek|dotcom team|elevance systems|flairtech|galax|genaquarius|georgia it|global it con|gsk solutions|hptech|hr pundits|infobahn|inft solutions|innominds|isite|ideate technologies|jconnect|kbts|kanshe|key business solutions|kodeva|krasan|livemindz|lorven|m9 consulting|my recrue)\b", re.I)
REAL = re.compile(r"\b(ibm|dell|boeing|cisco|oracle|microsoft|intel|amd|nvidia|apple|google|amazon|visa|mastercard|netapp|crowdstrike|pubmatic|disney|micron|applied materials|kla|lam research|salesforce|adobe|intuit|paypal|ebay|vmware|broadcom|qualcomm|walmart|target|capital one|jpmorgan|wells fargo|bank of america|leidos|motorola solutions|zebra technologies|keysight|teradata|guidewire software|nutanix|juniper|arista|palo alto networks|fortinet|okta|snowflake|databricks|stripe|block|square|uber|lyft|airbnb|doordash|instacart|pinterest|netflix|roblox|figma|gitlab|atlassian)\b", re.I)   # real employers whose Dice account says "Recruiter" or whose name trips STAFF2
SUMX = re.compile(r"\b(our client,? (a|an|is)|my client|client of ours|for (one of )?our clients?|end client|direct client|implementation partner|prime vendor|c2c|corp[- ]to[- ]corp|w-?2 (only|candidates)|only w-?2|1099|h-?1b|green card|gc holders?|ead|usc only|visa (status|holders?)|local (candidates|consultants)|hello,? (i hope|hope)|i came across your profile|rate:|per hour|/hr|hourly rate|duration:|\d+\+? months? (contract|assignment|project)|contract[- ]to[- ]hire|cth)\b", re.I)
CLEAR = re.compile(r"support(ing)? (a|the|our) (large )?(federal|government|dod|va)\b|federal (government )?(client|contract|agency|program)|public trust|(active|current) (secret|top secret|ts)\b|(secret|security|ts|top secret) clearance (is )?required|must (have|hold|possess|maintain|be able to obtain) (an? )?(active |current )?(secret|top secret|ts|security|dod)[ /a-z]{0,12}clearance|\bts/sci\b|polygraph(?! protection act)|clearance (is )?required", re.I)   # 2026-12-03: "an active or recent clearance is a significant plus" (Cyera) is not a requirement
AGENCY = re.compile(r"\bwe('re| are) an? (digital |creative |software |development |dev |product |technology |it )?(agency|consultancy|staffing firm|consulting firm)\b|\bour client(s|'s|’s|s'|s’)? (e-?commerce )?(businesses|projects|engagements)\b|\bclient engagements?\b|staff augmentation|on behalf of (our|a) client|\bour client,? (a|an) ", re.I)
TRACKER = re.compile(r"doubleclick|googleadservices|appljack|jobs2web|click\.appcast|appcast\.io|jobadx|recruitics|clickcast|pandologic|jobtarget|joveo|tracking|/track/|redirect", re.I)

# ---------------------------------------------------------------- requests: robots.txt, pauses, pacing, cache
BLK = os.path.join(HERE, "blocks.json")
def _blocks():
    try: return json.load(open(BLK))
    except Exception: return {}
def paused(h):
    b = _blocks()
    for k in {h, ".".join(h.split(".")[-2:])}:   # a host, or its domain (e.g. myworkdayjobs.com pauses every tenant)
        try:
            if time.time() < float((b.get(k) or {}).get("until", 0) or 0): return True
        except (TypeError, ValueError): pass
    return False
def save_block(h, code, note):   # merge-on-write: other lanes write blocks.json too
    cur = _blocks(); cur[h] = {"until": time.time() + 3600, "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": note}
    (json.dump(cur, open(BLK + ".tmp%d" % os.getpid(), "w"), indent=1), os.replace(BLK + ".tmp%d" % os.getpid(), BLK))   # 2026-12-18: atomic (a reader never sees a half-written file)
REFUSED, SPENT, LAST, COUNT = set(), set(), {}, {}
CHALLENGE = re.compile(r"px-captcha|perimeterx|datadome|cf-chl|challenge-platform|are you a robot|access denied|verify you are human|request unsuccessful", re.I)
ROBOTS = None
def _robots():
    global ROBOTS
    if ROBOTS is None:
        t = get("https://www.dice.com/robots.txt", cache_h=24, check_robots=False) or ""
        groups, agents, rules, last_agent = [], [], [], False
        for line in t.splitlines():
            line = line.split("#", 1)[0].strip()
            if ":" not in line: continue
            k, v = (x.strip() for x in line.split(":", 1)); k = k.lower()
            if k == "user-agent":
                if not last_agent and agents: groups.append((agents, rules)); agents, rules = [], []
                agents.append(v.lower()); last_agent = True
            else:
                last_agent = False
                if k in ("allow", "disallow") and v: rules.append((k == "allow", v))
        if agents: groups.append((agents, rules))
        ROBOTS = [r for a, rs in groups if "*" in a for r in rs]
        if not t: ROBOTS = [(False, "/")]   # robots.txt unreadable: send nothing else
    return ROBOTS
def robots_ok(u):
    p = urllib.parse.urlsplit(u); path = (p.path or "/") + ("?" + p.query if p.query else "")
    best = None
    for allow, pat in _robots():
        rx = "^" + re.escape(pat.rstrip("$")).replace(r"\*", ".*") + ("$" if pat.endswith("$") else "")
        if re.match(rx, path) and (best is None or len(pat) > len(best[1]) or (len(pat) == len(best[1]) and allow)): best = (allow, pat)
    return best is None or best[0]
def get(u, cache_h=None, check_robots=True, gap=None):
    cp = os.path.join(CACHE, hashlib.sha1(u.encode()).hexdigest() + ".html")
    ch = CACHE_H if cache_h is None else cache_h
    if os.path.exists(cp) and time.time() - os.path.getmtime(cp) < ch * 3600: return open(cp, encoding="utf-8", errors="replace").read()
    h = urllib.parse.urlsplit(u).hostname or ""
    if h in REFUSED or h in SPENT: return None
    if paused(h): print("  paused in blocks.json:", h); REFUSED.add(h); return None
    dice = h.endswith("dice.com")
    if dice and COUNT.get(h, 0) >= MAXREQ: print(f"  request budget ({MAXREQ}) reached for {h}"); SPENT.add(h); return None
    if dice and check_robots and not robots_ok(u): print("  robots.txt disallows", u); return None
    wait = LAST.get(h, 0) + (gap or (GAP if dice else 3.0)) - time.time()
    if wait > 0: time.sleep(wait + random.uniform(0, 0.7))
    COUNT[h] = COUNT.get(h, 0) + 1
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r: t = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        LAST[h] = time.time()
        if e.code in (401, 403, 406, 429, 503):
            REFUSED.add(h); save_block(h, e.code, f"dice.py {TAG}: {u[:140]}"); print("  REFUSED", e.code, h, "- paused 24 h")
        else: print("  HTTP", e.code, u[:140])
        return None
    except Exception as e:
        LAST[h] = time.time(); print("  error", type(e).__name__, str(e)[:80], u[:140]); return None
    LAST[h] = time.time()
    if dice and "robots.txt" not in u and "jobList" not in t and "JobPosting" not in t and CHALLENGE.search(t[:60000]):   # the RSC stream escapes quotes
        REFUSED.add(h); save_block(h, "challenge", f"dice.py {TAG}: bot check on {u[:140]}"); print("  BOT CHECK on", h, "- paused 24 h"); return None
    open(cp, "w", encoding="utf-8").write(t)
    return t

# ---------------------------------------------------------------- page parsing (Next.js RSC stream + JSON-LD)
def rsc(h):
    out = []
    for m in re.finditer(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', h, re.S):
        try: out.append(json.loads(m.group(1)))
        except Exception: pass
    return "".join(out)
def obj_after(s, key):
    i = s.find(key)
    if i < 0: return None
    try: return json.JSONDecoder().raw_decode(s, i + len(key))[0]
    except Exception: return None
def jobposting(h):
    for b in re.findall(r'<script type="application/ld(?:\+|&#x2B;)json"[^>]*>(.*?)</script>', h, re.S):
        try:
            d = json.loads(b); d = d if isinstance(d, list) else d.get("@graph", [d])
            jp = next((x for x in d if isinstance(x, dict) and x.get("@type") == "JobPosting"), None)
            if jp: return jp
        except Exception: pass
    return None
def txt(x): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()
def ts(s):
    try: return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception: return None
def pay_of(s):
    """(annual max or None, hourly?) from Dice's free-text salary ("USD 130,000.00 - 200,000.00 per year", "$$180000 - $250000",
    "200 - 300", "65 - 70", "Depends on Experience")."""
    s = s or ""
    if re.search(r"per hour|/ ?h(ou)?r\b|hourly|an hour", s, re.I): return None, True
    v = [float(a.replace(",", "")) * (1000 if k.lower() == "k" else 1) for a, k in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*([kK]?)", s)]
    v = [x for x in v if x > 0]
    if not v: return None, False
    if len(v) == 1 and v[0] >= 1000 and not re.search(r"up to|max", s, re.I): return None, False   # 2026-12-06: a lone figure is often the range minimum (Oracle "$113,600" of $113,600-$306,400): pay unknown, not a maximum
    m = max(v)
    if m < 150: return None, True          # a bare 40-120 range is an hourly rate
    if m < 1000: m *= 1000                  # "200 - 300" reads as $K
    return m, False

# ---------------------------------------------------------------- listing pages
BAYLOC = [("location", "San Francisco, CA, USA"), ("latitude", "37.7749295"), ("longitude", "-122.4194155"), ("countryCode", "US"),
          ("locationPrecision", "City"), ("adminDistrictCode", "CA"), ("radius", "50"), ("radiusUnit", "mi"), ("includeRemote", "false")]
NYCLOC = [("location", "New York, NY, USA"), ("latitude", "40.7127753"), ("longitude", "-74.0059728"), ("countryCode", "US"),
          ("locationPrecision", "City"), ("adminDistrictCode", "NY"), ("radius", "10"), ("radiusUnit", "mi"), ("includeRemote", "false"),
          ("filters.workplaceTypes", "Hybrid")]   # 2026-12-10: applicant 2026-12-09 "open to New York Hybrid"; NY on-site and New Jersey stay out (loc_ok decides each card)
# 2026-12-12 (dice lane): Dice's page forces includeRemote=true on every location search (the "bay" query above also returns all
# ~790 US-remote jobs) and serves at most 25 pages (750 cards) per query; pages past 25 repeat page 25. A 7-day "bay" query
# (~1,540 results) was therefore truncated to a relevance-ordered sample. baysf / baysb split the Bay Area into two On-Site
# circles (San Francisco 30 mi, Sunnyvale 20 mi; ~360 + ~580 results for 7 days) that stay under the cap. Bay Area jobs are
# typed On-Site on Dice (a Hybrid filter returned 0 results).
_SF = [("location", "San Francisco, CA, USA"), ("latitude", "37.7749295"), ("longitude", "-122.4194155"), ("countryCode", "US"), ("locationPrecision", "City"),
       ("adminDistrictCode", "CA"), ("radius", "30"), ("radiusUnit", "mi"), ("includeRemote", "false"), ("filters.workplaceTypes", "On-Site")]
_SV = [("location", "Sunnyvale, CA, USA"), ("latitude", "37.36883"), ("longitude", "-122.0363496"), ("countryCode", "US"), ("locationPrecision", "City"),
       ("adminDistrictCode", "CA"), ("radius", "20"), ("radiusUnit", "mi"), ("includeRemote", "false"), ("filters.workplaceTypes", "On-Site")]
SEARCHES = {"remote": [("filters.workplaceTypes", "Remote")], "bay": BAYLOC, "baysf": _SF, "baysb": _SV, "nyc": NYCLOC,
            "nycon": [x for x in NYCLOC if x[0] != "filters.workplaceTypes"] + [("filters.workplaceTypes", "On-Site")]}   # 2026-12-12: New York jobs typed On-Site on Dice whose posting text states a hybrid schedule (the "nyc" Hybrid filter misses them)
MAXPAGE = 25   # Dice serves at most 25 pages per query
HYB = re.compile(r"\bhybrid\b|\b(?:[1-4]|one|two|three|four)\s*(?:\(\d\)\s*)?(?:days?|x)\s*(?:a|per|each|/)\s*week\b[^.]{0,40}\b(?:office|on[- ]?site|in[- ]person)|\b(?:in[- ]office|on[- ]?site|in[- ]person)\b[^.]{0,30}\b(?:[1-4]|one|two|three|four)\s*(?:days?|x)\s*(?:a|per|each|/)\s*week", re.I)   # a stated hybrid schedule
def is_bay(c): return any(k.startswith("bay") for k in c.get("_kind", [])) and not c.get("isRemote")   # a remote-flagged job reaches every location search (forced includeRemote): its own location decides
def is_nycon(c): return "nycon" in c.get("_kind", []) and "nyc" not in c.get("_kind", []) and not c.get("isRemote")   # typed On-Site: kept at the card stage, hybrid confirmed from the posting text
def list_url(kind, page):
    ps = SEARCHES[kind] + [("filters.postedDate", POSTED), ("filters.employmentType", "FULLTIME")] + ([("filters.easyApply", "false")] if EASY == "false" else [("filters.easyApply", "true")] if EASY == "only" else []) + [("page", str(page)), ("pageSize", "100")]
    assert all(k != "q" for k, _ in ps)     # robots.txt: no keyword searches
    return "https://www.dice.com/jobs?" + urllib.parse.urlencode(ps)

cards, meta = {}, {}
for kind in SEARCH_KINDS:
    for p in range(1, min(PAGES, MAXPAGE) + 1):
        h = get(list_url(kind, p))
        if not h: break
        s = rsc(h); jl = obj_after(s, '{"jobList":') or obj_after(s, '"jobList":')
        if not isinstance(jl, dict): print(f"  {kind} page {p}: no job list in the page"); break
        m = jl.get("meta") or {}
        if str(m.get("currentPage") or p) != str(p): print(f"  {kind} page {p}: Dice served page {m.get('currentPage')} (end of what it serves)"); break
        if p == 1:
            meta[kind] = {"total": m.get("totalResults"), "pageSize": m.get("pageSize"), "pageCount": m.get("pageCount"),
                          "facets": {f.get("facetName"): {str(x.get("value")): x.get("count") for x in f.get("facetResults") or []} for f in m.get("facetQueryResults") or []}}
            print(f"{kind}: {m.get('totalResults')} results, {m.get('pageCount')} pages of {m.get('pageSize')} | posted {meta[kind]['facets'].get('postedDate')} | employer {meta[kind]['facets'].get('employerType')}")
        for j in jl.get("data") or []:
            if not re.fullmatch(r"[0-9a-f-]{36}", str(j.get("guid") or "")): continue
            c = cards.setdefault(j.get("guid"), dict(j, _kind=[]))
            c["detailsPageUrl"] = f"https://www.dice.com/job-detail/{j['guid']}"   # never the /direct-apply/ hand-off some cards carry
            if kind not in c["_kind"]: c["_kind"].append(kind)
        if p >= int(m.get("pageCount") or 1): break
print(f"cards {len(cards)} | dice requests so far {sum(v for k, v in COUNT.items() if k.endswith('dice.com'))}")

# ---------------------------------------------------------------- card screening
NOW = time.time()
DROP_PAIRS = {(g.key(txt(c.get("companyName"))), txt(c.get("title")).lower()) for c in cards.values() if (c.get("guid") or "").lower() in DROP}   # the same job listed twice under another guid
def screen(c, kept):
    t, co = txt(c.get("title")), txt(c.get("companyName"))
    if not t or not co: return "unparsed card"
    if (c.get("guid") or "").lower() in DROP or co.lower() in DROP or g.norm(co) in {g.norm(x) for x in DROP} or (g.key(co), t.lower()) in DROP_PAIRS: return "dropped on hand review"
    pt = ts(c.get("postedDate"))
    lim = LEAD_HOURS if g.level(t) in ("exec", "director", "manager") else HOURS
    if not pt or NOW - pt > lim * 3600: return f"posted more than {lim:g} h ago"
    et = c.get("employmentType") or ""
    if re.search(r"third party|contract|part-time|temporary", et, re.I) or not re.search(r"full-time", et, re.I): return f"employment type ({et})"
    if (c.get("guid") or "").lower() not in KEEP:   # DICE_KEEP: restored on hand review; posting age, terms, location, pay and gates still apply
        if not ns["ENG"].search(t) or not ns["LEVEL"].search(t) or ns["NO"].search(t): return "title"
        if ITX.search(t): return "title (IT / enterprise apps)"
        if DICE_NO.search(t): return "title (not a software role)"
        real = bool(REAL.search(co))
        if not real and (ns["STAFF"].search(co) or STAFF2.search(co) or STAFF3.search(co)): return "staffing / IT consultancy name"
        if not real and c.get("employerType") == "Recruiter": return "recruiter account (not a known direct employer)"
    if TERMS.search(t): return "title (contract / W2 / visa terms)"
    if SUMX.search(txt(c.get("summary"))): return "recruiter-style summary (client / C2C / W2 / rate)"
    jl = c.get("jobLocation") or {}
    locs = [jl.get("displayName") or ""] if isinstance(jl, dict) else []
    wps = [w.lower() for w in c.get("workplaceTypes") or []]
    wp = "remote" if "remote" in wps else ("hybrid" if "hybrid" in wps else ("onsite" if wps else ""))
    if is_bay(c) and wp != "remote": locs = [l + " (Bay Area: Dice geo search)" for l in locs] or ["Bay Area"]   # Dice's own geo filter
    if is_nycon(c) and wp != "remote": locs = [l + " (hybrid to confirm on the posting)" for l in locs]; wp = "hybrid"   # loc_ok still refuses New Jersey
    ok, lw = ns["loc_ok"](locs, bool(c.get("isRemote")) and wp in ("", "remote"), wp)
    if not ok: return "location: " + lw
    pm, hourly = pay_of(c.get("salary"))
    if hourly: return f"hourly pay ({c.get('salary')})"
    if pm and pm < 180000: return f"pay below floor ({c.get('salary')})"
    ok, why = g.allow(co, t, c.get("detailsPageUrl") or "", extra=kept)
    if not ok: return "gate: " + why
    c["_loc"] = lw; c["_pay"] = c.get("salary") or ""
    return None
why, kept = {}, []
for c in sorted(cards.values(), key=lambda c: c.get("postedDate") or "", reverse=True):
    r = screen(c, kept); c["_screen"] = r or "kept"
    k = (r or "kept").split(" (")[0].split(":")[0]; why[k] = why.get(k, 0) + 1
    if not r: kept.append({"company": txt(c.get("companyName")), "title": txt(c.get("title")), "url": c.get("detailsPageUrl"), "_c": c})
print("card screening:", dict(sorted(why.items(), key=lambda x: -x[1])))
ORDER = {"exec": 0, "director": 1, "manager": 2, "staff": 3, "senior": 4, "other": 5}
kept.sort(key=lambda x: (ORDER.get(g.level(x["title"]), 9), -(ts(x["_c"].get("postedDate")) or 0)))   # leadership first, newest first
for x in kept:
    c = x["_c"]
    print(f"  cand {c.get('postedDate','')[:16]} | {g.level(x['title']):8} | {x['company'][:30]:30} | {x['title'][:60]:60} | {c.get('employerType','')[:11]:11} | {c.get('_loc','')[:22]:22} | {(c.get('salary') or '')[:28]:28} | {c.get('guid')}")

# ---------------------------------------------------------------- detail pages and the employer's own posting
GH_DIRECT = re.compile(r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/(?!embed\b)([A-Za-z0-9_.%-]+)/jobs/(\d+)", re.I)
ATS_HOSTS = [("greenhouse", r"greenhouse\.io"), ("ashby", r"ashbyhq\.com"), ("lever", r"lever\.co"), ("workday", r"myworkdayjobs\.com|myworkdaysite\.com"),
             ("icims", r"icims\.com"), ("oracle", r"oraclecloud\.com"), ("smartrecruiters", r"smartrecruiters\.com"), ("ultipro", r"ultipro\.com|ukg"),
             ("jobvite", r"jobvite\.com"), ("taleo", r"taleo\.net"), ("successfactors", r"successfactors|sapsf"), ("workable", r"workable\.com"),
             ("bamboohr", r"bamboohr\.com"), ("paylocity", r"paylocity\.com"), ("paycor", r"paycor\.com"), ("adp", r"adp\.com"), ("eightfold", r"eightfold\.ai"),
             ("phenom", r"phenompeople|phenom\.com"), ("avature", r"avature\.net"), ("rippling", r"rippling\.com"), ("dayforce", r"dayforcehcm\.com"),
             ("comeet", r"comeet\.(com|co)"), ("teamtailor", r"teamtailor\.com"), ("pinpoint", r"pinpointhq\.com"), ("recruitee", r"recruitee\.com")]
def ats_of(u):
    h = (urllib.parse.urlsplit(u).hostname or "") + urllib.parse.urlsplit(u).path
    return next((a for a, rx in ATS_HOSTS if re.search(rx, h, re.I)), "employer site")
def gh_board_for(co):
    B = json.load(open(os.path.join(HERE, "boards.json"))).get("greenhouse", [])
    idx = {g.norm(x): x for x in B}
    return idx.get(g.norm(co)) or idx.get(g.key(co))
def gh_job(board, jid):
    if not GH_LOOKUP: return None   # DICE_GH_LOOKUP=0: never send a Greenhouse request
    t = get(f"https://boards-api.greenhouse.io/v1/boards/{urllib.parse.quote(urllib.parse.unquote(board))}/jobs/{jid}", cache_h=CACHE_H, gap=3.0)
    try: return json.loads(t) if t else None
    except Exception: return None
PUB = {}
def resolve(co, u):
    """(route, ats, posting url, note) for the employer apply URL u read from the Dice page."""
    if not u: return "apply_myself", "dice", "", "Easy Apply / e-mail only on Dice (no employer link on the page)"
    inner = re.search(r"(?<=[?;&=/])(https?(?::|%3A)(?://|%2F%2F)[^\s\"']+)", u[8:], re.I) if TRACKER.search(urllib.parse.urlsplit(u).hostname or "") else None
    if inner:   # an ad / tracking wrapper (e.g. ad.doubleclick.net/...;j?https://employer/...): take the employer URL it carries, without following it
        v = urllib.parse.unquote(inner.group(1)); sp = urllib.parse.urlsplit(v)
        q = [(k, x) for k, x in urllib.parse.parse_qsl(sp.query) if not re.match(r"utm_|source$|src$|gh_src$|ref$|ss$|cid$|campaign", k, re.I)]
        u = urllib.parse.urlunsplit((sp.scheme, sp.netloc, sp.path, urllib.parse.urlencode(q), ""))
    if TRACKER.search(urllib.parse.urlsplit(u).hostname or "") or re.search(r"[?&](redirect|url|dest)=http", u, re.I):
        return "apply_myself", "employer site", "", f"employer link is a tracking redirect ({urllib.parse.urlsplit(u).hostname}); not followed"
    a = ats_of(u)
    if a == "greenhouse" or re.search(r"[?&]gh_jid=\d+", u):
        m = GH_DIRECT.search(u); q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(u).query))
        board, jid = (m.group(1), m.group(2)) if m else (q.get("for"), q.get("token")) if q.get("for") and q.get("token") else (gh_board_for(co), q.get("gh_jid"))
        if board and jid and not GH_LOOKUP:   # DICE_GH_LOOKUP=0: no Greenhouse request at all; the main session checks each Greenhouse job itself
            return "greenhouse_bot", "greenhouse", f"https://job-boards.greenhouse.io/{board}/jobs/{jid}", f"Greenhouse {board}/{jid} built from the employer link (not looked up: DICE_GH_LOOKUP=0, the main session checks it)"
        if board and jid:
            d = gh_job(board, jid)
            if d and str(d.get("id")) == str(jid):
                PUB[f"{board}/{jid}"] = str(d.get("first_published") or d.get("updated_at") or "")[:10]   # the employer ATS publish date (LANES.md)
                return "greenhouse_bot", "greenhouse", f"https://job-boards.greenhouse.io/{board}/jobs/{jid}", f"Greenhouse {board}/{jid} confirmed open (first published {PUB[f'{board}/{jid}']})"
            return "apply_myself", "greenhouse", u, f"Greenhouse link {board}/{jid} not confirmed on the boards API"
        return "apply_myself", "greenhouse", u, f"Greenhouse job id on the company site; board not known (gh_jid={q.get('gh_jid')})"
    if a in ("ashby", "lever"):
        m = re.search(r"(https://jobs\.(?:ashbyhq\.com|lever\.co)/[^/?#]+/[0-9a-f-]{36})", u, re.I)
        if m: return "one_click", a, m.group(1), f"{a.title()} posting"
    return "apply_myself", a, u, f"employer posting on {a}"

rows = []
for x in kept[:DETAIL] if DETAIL else []:
    c = x["_c"]; h = get(c["detailsPageUrl"])
    if not h: c["_screen"] = "detail page not read"; continue
    s = rsc(h); jp = jobposting(h) or {}
    ad = obj_after(s, '"applicationDetail":') or {}
    desc = txt(jp.get("description"))
    co = txt((jp.get("hiringOrganization") or {}).get("name")) or x["company"]; ti = txt(jp.get("title")) or x["title"]
    if CLEAR.search(re.sub(r"office of federal contract compliance programs?|\bofccp\b", " ", desc, flags=re.I)): c["_screen"] = "detail: clearance / federal"; continue   # 2026-12-08: the EEO boilerplate "Office of Federal Contract Compliance Programs" is not a federal-contract role (Allstate VP was dropped)
    if AGENCY.search(desc) or SUMX.search(desc[:600]): c["_screen"] = "detail: agency / staffing / contract terms"; continue
    sal = jp.get("baseSalary") or {}; val = (sal.get("value") or {}) if isinstance(sal, dict) else {}
    unit = str((val.get("unitText") if isinstance(val, dict) else "") or "YEAR").upper()
    pmax = val.get("maxValue") if isinstance(val, dict) else None
    if pmax and (unit in ("HOUR", "DAY", "WEEK") or float(pmax) < 1000): c["_screen"] = "detail: hourly / contract pay"; continue
    if pmax and unit == "MONTH": pmax = float(pmax) * 12
    pd = ns["pay_max"](desc); pd = pd if pd and pd >= 50000 else None   # a "$1,500 stipend" is not the salary
    pm = float(pmax) if pmax else (pay_of(c.get("salary"))[0] or pd)
    if pm and pm < 180000: c["_screen"] = f"detail: pay below floor ({pm:,.0f})"; continue
    lr = jp.get("applicantLocationRequirements") or []; lr = lr if isinstance(lr, list) else [lr]
    jl = jp.get("jobLocation") or []; jl = jl if isinstance(jl, list) else [jl]
    locs = [x2.get("name") or "" for x2 in lr if isinstance(x2, dict)] + [", ".join(filter(None, [(x2.get("address") or {}).get(k) for k in ("addressLocality", "addressRegion", "addressCountry")])) for x2 in jl if isinstance(x2, dict)]
    where = ((c.get("jobLocation") or {}).get("displayName") or next((l for l in locs[::-1] if l), "")).replace(", USA", "")
    remote = (jp.get("jobLocationType") or "") == "TELECOMMUTE" or "Remote" in (c.get("workplaceTypes") or [])
    wps = [w.lower() for w in c.get("workplaceTypes") or []]
    if is_bay(c) and "remote" not in wps: locs = [l + " (Bay Area: Dice geo search)" for l in locs if l] or ["Bay Area"]
    if is_nycon(c) and "remote" not in wps:
        if not HYB.search(desc) and not ns["NY_LEAD"].search(c.get("title") or ""): c["_screen"] = "detail: New York on-site (the posting states no hybrid schedule)"; continue   # 2026-12-16: leadership titles count on-site too
        locs = [l + " (hybrid per the posting)" for l in locs if l] or ["New York, NY (hybrid per the posting)"]; wps = ["hybrid"]
    ok, lw = ns["loc_ok"](locs, remote and "hybrid" not in wps and "on-site" not in wps, "remote" if remote and "remote" in wps else ("hybrid" if "hybrid" in wps else ("onsite" if "on-site" in wps else "")))
    if not ok: c["_screen"] = "detail: location " + lw; continue
    route, ats, post, rn = resolve(co, (ad.get("url") or "") if ad.get("type") == "APPLY_TO_URL" else "")
    ok, gw = g.allow(co, ti, post or c["detailsPageUrl"], extra=rows)
    if not ok: c["_screen"] = "detail gate: " + gw; continue
    pay = (f"${float(val.get('minValue') or 0):,.0f} - ${float(pmax):,.0f}" if pmax and val.get("minValue") else f"up to ${float(pmax):,.0f}" if pmax else (c.get("salary") or "not stated"))
    loc = ("Remote (US)" + (f"; listed at {where}" if where else "")) if lw.startswith("remote") else f"{where or 'Bay Area'} ({'/'.join(c.get('workplaceTypes') or []) or 'on-site'})"
    c["_screen"] = "row: " + route
    rows.append({"route": route, "ats": ats, "company": co, "title": ti, "url": post if route != "apply_myself" else c["detailsPageUrl"],
                 "apply_url": post if route == "apply_myself" and post else "", "location": loc, "pay": pay,
                 "posted": (PUB.get(post.split("greenhouse.io/")[-1].replace("/jobs/", "/"), "") if route == "greenhouse_bot" else "") or (jp.get("datePosted") or c.get("postedDate") or "")[:10], "level": g.level(ti),
                 "note": f"Dice {c.get('postedDate','')[:16]}Z ({c.get('employerType')}, {c.get('employmentType')}); {rn}. Dice listing: {c['detailsPageUrl']}",
                 "dice_url": c["detailsPageUrl"], "jd": desc[:1500]})
rows.sort(key=lambda r: (ORDER.get(r["level"], 9), r["company"]))
out = os.path.join(SC, "lanes", f"dice_{TAG}.json")
if DETAIL: json.dump([{k: v for k, v in r.items() if k != "jd"} for r in rows], open(out, "w"), indent=1)
json.dump({"meta": meta, "cards": [{k: v for k, v in c.items() if k not in ("companyLogoUrl", "companyLogoUrlOptimized", "score")} for c in cards.values()]},
          open(os.path.join(SC, "harvest", f"dice_{TAG}_cards.json"), "w"), indent=0)
per_route = ", ".join(f"{k} {sum(1 for r in rows if r['route'] == k)}" for k in ("greenhouse_bot", "one_click", "apply_myself"))
print(f"dice {TAG}: cards {len(cards)} | candidates {len(kept)} | rows {len(rows)} ({per_route}) | requests {COUNT} | refused {sorted(REFUSED)}")
for r in rows: print(f"  {r['route']:14} {r['level']:8} | {r['company'][:28]:28} | {r['title'][:58]:58} | {r['location'][:26]:26} | {r['pay'][:24]:24} | {r['url']}")
for c in cards.values():
    if str(c.get("_screen", "")).startswith("detail"): print(f"  - {txt(c.get('companyName'))[:28]:28} | {txt(c.get('title'))[:58]:58} | {c['_screen']}")
