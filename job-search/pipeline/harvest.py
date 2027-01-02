"""harvest.py <tag> [days=7] [ats=ashby,lever,greenhouse] -> one sweep of the public board APIs (rebuilt 2026-11-28).

Reads boards.json ({"ashby": [...], "lever": [...], "greenhouse": [...]}), lists every board's jobs, keeps postings
published inside the window that pass the title / location / pay rules and gates.allow, and writes
<scratchpad>/harvest/<tag>.json (rows) plus a one-line summary. Refusal-aware: the FIRST 401 / 403 / 406 / 429 / 503
from a host stops all requests to that host and writes a 24 h pause to blocks.json (kept in the repo, so a container
reset does not forget it). Greenhouse boards-api is read at most every other hour (blocks.json 'gh_last')."""
import json, os, re, sys, time, html, datetime, threading, urllib.request, urllib.error, concurrent.futures as cf
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest"); os.makedirs(OUTD, exist_ok=True)
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7
ATS = (sys.argv[3] if len(sys.argv) > 3 else "ashby,lever,greenhouse").split(",")
NOW = time.time(); CUT = NOW - DAYS * 86400
CUT_DAY = ((NOW - 8 * 3600 - DAYS * 86400) // 86400) * 86400   # date-only postings (00:00Z): the whole day 7 days ago (Pacific) still counts (2026-12-28: Dec 21 roles were lost after 4 PM PT)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36", "Accept": "application/json"}
BLK = os.path.join(HERE, "blocks.json"); LOCK = threading.RLock()   # 2026-12-14: get() holds LOCK while pause() takes it again; a plain Lock deadlocked every thread on the first refusal (h1214b and h1214c hung)
try: BLOCKS = json.load(open(BLK))
except Exception: BLOCKS = {}
def save_block(key, val):   # merge-on-write: other sweeps may have written blocks.json since this one started
    try: cur = json.load(open(BLK))
    except Exception: cur = {}
    cur[key] = val; BLOCKS[key] = val; (json.dump(cur, open(BLK + ".tmp%d" % os.getpid(), "w"), indent=1), os.replace(BLK + ".tmp%d" % os.getpid(), BLK))   # 2026-12-18: atomic (a reader never sees a half-written file)
def paused(host): return NOW < float(BLOCKS.get(host, {}).get("until", 0))
def pause(host, code, said=None):
    ra = str((said or {}).get("retry-after") or ""); v = {"until": time.time() + max(3600, min(172800, int(ra)) if ra.isdigit() else 0), "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if said: v["said"] = said   # 2026-12-29: what the host itself says about its limit (Retry-After, rate-limit headers, first words of the page)
    with LOCK: save_block(host, v)
def said_by(e):
    d = {k.lower(): str(w)[:100] for k, w in (e.headers or {}).items() if re.search(r"retry|rate-?limit|^server$|^via$|^x-cache|^cf-|^age$", k, re.I)}
    try: d["page"] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", e.read(1500).decode("utf8", "replace"))).strip()[:160]; d["page"] = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b|\b[0-9a-f]{1,4}(?::[0-9a-f]{0,4}){3,7}\b", "<ip>", d["page"])
    except Exception: pass
    return d
REFUSED = set()
def get(u, t=30):
    h = urllib.parse.urlsplit(u).hostname
    if h in REFUSED or paused(h): return None
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=t) as r: return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            with LOCK:
                if h not in REFUSED: REFUSED.add(h); w = said_by(e); pause(h, e.code, w); print("  REFUSED", e.code, h, "- host paused 1 h or longer | it says:", json.dumps(w)[:300], flush=True)
        elif e.code == 404:   # 2026-12-17 (ashlev lane): a wrong board token used to look like an empty board; list them per sweep
            with LOCK: NOT_FOUND.add(u)
        return None
    except Exception: return None
NOT_FOUND = set()
import urllib.parse

# 2026-12-04: "Tech Lead Manager" titles (Glean, Scale AI) are engineering (\btech lead)
# applicant 2026-12-13: "You can apply to Product Manager, CTO, VP Product as well apart from engineering" (product titles below).
# Keep this comment OFF the ENG line: builtin / feeds / getro / yc / li / sr / oracle / workday / dice / company_list copy the line with
# r"^ENG = re\.compile\(.*\)$", which needs the line to end with ")" (a trailing comment broke all of them at 07:41Z, dice lane 2026-12-13a).
# 2026-12-29: ENG did not know "CIO", "Head of Digital Assets", "Blockchain Lead", "Head of Web3 / Crypto / Tokenization", "C++ Lead", "VP Eng", "Head of Tech",
# "GenAI Lead", "Head of Cloud", "Director, Application Development", "MTS - Storage", "Senior Director, Products": all asked for by the applicant ("CTO, CIO, Head of
# Eng, Senior Director ..."; "Digital Asset, Web3, Crypto, Blockchain lead roles"; "Blockchain lead , C++ Manager") and dropped as "title" before any other check.
# 2026-12-30: combined C-level titles ("Chief Information & Digital Officer") count; "AI enablement" left the exclusions (it was the filter's own addition of 2026-12-01, not the applicant's; they asked for all flavors of AI)
ENG = re.compile(r"engineer|engineering|software|platform|infrastructure|\bdata\b|\bai\b|\bml\b|machine learning|architect|\btechnology\b|\btechnical\b|developer|backend|back-end|full[- ]?stack|\bsystems\b|\bcto\b|chief technology|forward deployed|\bfds?es?\b|\btech lead|\bproduct (manager|management|lead|leader|director|executive)\b|\bhead of product\b|\bchief product\b|\bcpo\b|\b(vp|svp|evp|vice president|director|sr\.? director|senior director)\W{1,4}(of )?product\b(?!\s+(marketing|design|operations|ops|support|analytics))|\bcio\b|intelligent automation|emerging technologies|machine intelligence|chief information officer|chief (?=[\w ,&/-]{0,40}\b(?:information|technology|digital|innovation|data|ai|product|engineering|software)\b)(?![\w ,&/-]{0,40}\b(?:security|privacy|nursing|medical|marketing|commercial|revenue|growth|people|compliance|risk)\b)[\w ,&/-]{2,50} officer|\bmts\b|\beng\b|\b(?:head|vp|svp|evp|vice president|director|chief|leader)\b\W{1,4}(?:of )?tech\b|\btech (?:director|manager|head|leadership|strategy|delivery)\b|\bdigital[- ]assets?\b(?! management)|block-?chain|\bweb ?3\b|\bcrypto(?!graph)\w*|tokeni[sz](?:ation|ed)\b|stable-?coins?|\bdefi\b|\bon-?chain\b|distributed ledger|\bdlt\b|c\+\+|\bsolidity\b|gen-?ai\b|\bllms?\b|\bmlops\b|\bllmops\b|\bagentic\b|deep learning|computer vision|\bcloud\b|\bapis?\b(?= (?:platform|product|engineer|integration|strateg|develop|solution|gateway|program|manag|lead|director))|applications? development|\bapp development|web development|digital (?:transformation|innovation|banking|products?)\b|\b(?:director|head|vp|svp|evp|vice president|senior manager|sr\.? manager|partner|principal),? (?:of )?digital\b(?! (?:market|media|commerc|content|strateg|growth|sales|learning|experience|merch|acquisition|design|communicat|account|engagement|advertis|health|workplace|forensic|print|invest|demand))|\b(?:chief|distinguished|principal|field|master|enterprise|ai|digital)\W{1,3}technologist\b|\bhead of products\b|smart[- ]contracts?|\bprotocol (?:lead|architect|development|research lead)|\bquant(?:itative)? (?:develop\w*|dev\b|platform|trading systems)|\b(?:vp|svp|evp|vice president|director|head)\b[^|]{0,45}\bproducts?\b(?=\s*(?:$|[,(|/–—-]))|\b(?:cpto|cdao|caio)\b|\b(?:founding|principal|lead|senior|sr\.?|staff|group) pms?\b", re.I)
LEVEL = re.compile(r"\b(cto|cio|cdo|caio|cdao|cpto|chief|avp|vp|svp|evp|vice president|head of|director|manager|mgr|principal|staff|senior|sr\.?|lead|leader|architect|distinguished|fellow|cpo|mts|founding)\b", re.I)   # 2026-12-30: + evp, cpto, cdao ("EVP Engineering" had no level); 2026-12-28: + avp (The Hartford's "AVP, Software Engineering"; the VP pay floor in gates.py covers AVP too); 2026-12-22: + leader ("Engineering, Architecture & Intelligent Automation Leader", Underscore Marketing); 2026-12-10: "Mgr, Software Engineer" (NetApp, Dice lane)
# 2026-12-29: solutions architect(ure) and field CTO titles are no longer dropped (the applicant has applied to 43 and 11 of them); solutions / customer / sales engineers still are (0 applications)
# 2026-12-31: "verification" alone also dropped identity / income / background verification products ("Engineering Manager, Verifications"); only chip and hardware verification is meant.
NO = re.compile(r"\b(sales(?!\s+(?:systems?|platforms?|tech\b|technolog|tool|automation))|pre-?sales|account (executive|manager|director)|(?<!\bai )(?<!\bml )(?<!\bllm )(?<!\bgenai )(?<!agentic )(?<!agent )(?<!agents )(?<!learning )(?<!intelligence )(?<!\bai platform )(?<!\bai & data )(?<!\bai and data )solutions? engineer\w*(?![^|]*\b(?:ai|ml|llms?|genai|agentic|agents?|machine learning)\b)|solutions? consultant\w*|customer (success|support|experience|engineer)\w*|technical success|\batlassian\b|\bjira\b|support engineer|technical support|product (owner|marketing|design)|design\w*|security|devsecops|devops|sre\b|site reliability|reliability|\bqa\b|quality|\btest\w*|front[- ]?end|\bios\b|android|mobile|hardware|firmware|\bembedded\b|\bsensors?\b|perception|\bslam\b|\bvio\b|3d reconstruction|calibration|mechanical|electrical|manufactur\w*|supplier|industriali[sz]ation|fpga|\bphy\b|\bddr\d?\b|serdes|signal integrity|\bnoc\b|micro-?architect\w*|oracle fusion|\berp\b|netsuite|\bsled\b|\bfederal\b|\bmid[- ]?level\b|\bmid to senior\b|\basic\b|\bsoc\b|silicon|\bchip|\brtl\b|verification (?:engineer\w*|and validation|& validation)|(?:design|formal|functional|hardware) verification|analog|physical design|\brf\b|research\w*|recruit\w*|talent|counsel|intern\b|internship|junior|associate|vc[- ]backed startups|civil engineer\w*|co-?founder|(?<!smart )(?<!smart-)contract(?!\w* (?:orchestration|management|lifecycle|intelligence|platform|analytics|review)\b)\w*|clearance|ts/sci|polygraph|field(?!\s+(?:cto|chief))|implementation|professional services|technical writer|communications manager|teacher|tutor|medical|clinical (?:research|trial|operations|specialist|lab|nurse|pharmac\w*|scientist|coordinator|director|engineer\b)|nurse|pharma\w*|supply chain|finance\b|financial planning|business development|operations\b|people|hr\b|human resources|program manager|project manager|scrum|delivery manager|controls engineer|robotic controls|equipment engineer\w*|flight software|avionics|business systems|workplace platform\w*|aerodynamic\w*|propulsion|\bsolar\b|product experience|machine control\w*|motion control\w*|optical|laser|fiber|amplifier|photonic\w*|power\b|data center|site development|planner|data scientist|scientist|data science(?!\s+(platform|infra\w*|tool\w*))|developer advocate|developer relations|devrel|advocate|evangelist|community manager|(?:sales|revenue|customer|partner|field|go[- ]to[- ]market|gtm|marketing|seller|learning|technical) enablement|engagement manager|consultant|asset management|cooling|safety|r&d|optics|mechatronics|controls\b|analyst|detection|incident response|\bcpu\b|\bgpu (design|architect)|master data|\bepic\b|robotics engineer|deployments\b|network (access|security|engineer\w*|architect\w*|operations|administrat\w*)|\bnac\b|wireless|enterprise connectivity|telecom\w*|\bsap\b|program management|program lead\w*|analytics engineer\w*|rtl2gds|\bae\b|applications? engineer\w*|server farm|sysadmin|system administrator|systems administrator|unified communications|quantum|production engineer\w*|product architect|\bgtm\b|go[- ]to[- ]market|revops|revenue operations|sales ?ops|salesforce (admin\w*|developer|architect))|^(?:(?! - )[^,–—(|:/])*?\b(?:marketing|legal|partnerships?|creative|advertising|accounting|risk\b|compliance|governance|payroll|partner\b)|^(?!(?:(?! - )[^,–—(|:/])*?\b(?:engineer\w*|engineering|software|developer|product (?:manager|management|lead|leader|director)|head of (?:engineering|product)|cto|chief (?:technology|product) officer|technical staff|mts|full[- ]?stack|back[- ]?end)\b).*?\b(?:marketing|legal|partnerships?|creative|advertising|accounting|risk\b|compliance|governance|payroll|partner\b)", re.I)

_DS = re.compile(r"\bdata scien(?:ce|tists?)\b", re.I)
_DS_LEAD = re.compile(r"\b(?:director|head|vp|vice president|chief|svp|evp)\b", re.I)
# 2026-12-28 (applicant: "Look for every senior Roles and do not leave even one", "Finance->Crypto->AI"): these words of NO only name a team, a field or a neighbouring function
# ("Head of Infrastructure & Security", "Implementation Engineer", "Engineering Manager, Finance", "Associate Director ..."). A title that NO drops for nothing but soft words runs through the
# rest of the screen and is saved apart in <tag>_soft.json (printed as "soft:"), to be judged by hand; before that date such titles vanished without a trace.
SOFTW = (r"finance\b", r"financial planning", r"asset management", r"operations\b", "associate", "implementation", "security", "devops", "devsecops", r"sre\b", "site reliability", "reliability", "quality", "people", "talent", r"hr\b", "human resources",
         r"business systems", r"workplace platform\w*", "medical", r"pharma\w*", "supply chain", "supplier", r"manufactur\w*", r"field(?!\s+(?:cto|chief))", "detection", "analyst", r"\berp\b", "netsuite", "oracle fusion", r"\bsap\b", "master data", r"\bepic\b",
         r"production engineer\w*", "product architect", r"deployments\b", r"(?<!\bai )(?<!\bml )(?<!\bllm )(?<!\bgenai )(?<!agentic )(?<!agent )(?<!agents )(?<!learning )(?<!intelligence )(?<!\bai platform )(?<!\bai & data )(?<!\bai and data )solutions? engineer\w*(?![^|]*\b(?:ai|ml|llms?|genai|agentic|agents?|machine learning)\b)", r"solutions? consultant\w*"   # "AI Solutions Engineer" titles are IN: applicant 2026-10-19, "AI solution architect, AI Architect, VP AI, AI Engineer, AI Solution Engineer ... All different flavors of AI. Please find them and apply."
        , r"customer (success|support|experience|engineer)\w*", r"design\w*", r"research\w*", r"power\b", "data center", r"telecom\w*",
         "quantum", "incident response", "engagement manager", "consultant", "program manager", "program management", r"program lead\w*", "delivery manager", "mobile", r"analytics engineer\w*", "safety", "r&d", "product experience", r"\bgtm\b", "go[- ]to[- ]market",
         "revops", "revenue operations", r"network (access|security|engineer\w*|architect\w*|operations|administrat\w*)")
def _no_words(rx):
    """The alternatives of NO's first, plain word group (the conditional marketing / legal / risk groups after it are left out)."""
    p = rx.pattern; out, d, c, i, br = [], 0, "", 3, False
    while i < len(p):
        ch = p[i]
        if ch == "\\": c += p[i:i + 2]; i += 2; continue
        if br: br = ch != "]"
        elif ch == "[": br = True
        elif ch == "(": d += 1
        elif ch == ")":
            if d == 0: out.append(c); return out
            d -= 1
        elif ch == "|" and d == 0: out.append(c); c = ""; i += 1; continue
        c += ch; i += 1
    return out
_W = _no_words(NO); assert len(_W) > 120 and not [w for w in SOFTW if w not in _W], [w for w in SOFTW if w not in _W]
NO_HARD = re.compile(r"\b(" + "|".join(w for w in _W if w not in SOFTW) + ")", re.I); SOFT = []
def NO_hit(t):
    """NO.search(t), except data-science LEADERSHIP titles (RULES 2026-12-21: Director / Head / VP / Chief of Data Science count;
    data-science ICs stay out). Added 2026-12-23 after the ashlev lane found Calm and SoundCloud Director, Data Science roles the
    hourly sweep had dropped."""
    if not NO.search(t): return False
    if _DS.search(t) and _DS_LEAD.search(t) and not NO.search(_DS.sub(" ", t)): return False
    return True
if os.environ.get("HARVEST_RELAX"):   # 2026-11-30: re-screen pass (use with HARVEST_FROM=<raw>): finance / risk / compliance / accounting / payroll / governance / people /
    # data-quality team names allowed (e.g. "Senior Software Engineer, Finance", "Technical Lead - Norm Compliance"); every extra row is reviewed by hand
    _p = NO.pattern
    for _w in (r"|finance\b", r"|risk\b", r"|compliance", r"|accounting", r"|payroll", r"|governance", r"|asset management", r"|people"): _p = _p.replace(_w, "", 1)
    NO = re.compile(_p.replace("|quality", "|(?<!data )quality", 1), re.I)
FRONTIER = re.compile(r"^(openai|xai|x\.ai|spacex ?si|anthropic|meta|thinking machines|thinkingmachines|ssi|safe superintelligence|mistral|cohere|deepmind|google deepmind)$", re.I)
FIN = re.compile(r"financ|payment|billing|fintech|revenue|treasury|accounting|commerce|monetiz|trading|risk", re.I)
NONUS = re.compile(r"\b(malaysia|kuala lumpur|china|beijing|shanghai|shenzhen|hong kong|taiwan|taipei|thailand|bangkok|new zealand|nz|wellington|auckland|pakistan|bangladesh|egypt|cairo|morocco|saudi|qatar|costa rica|uruguay|guatemala|canada|toronto|vancouver|montreal|mexico|brazil|argentina|colombia|chile|peru|uk|united kingdom|london|england|ireland|dublin|europe|emea|apac|germany|berlin|munich|france|paris|spain|madrid|barcelona|portugal|lisbon|netherlands|amsterdam|poland|warsaw|india|bengaluru|bangalore|hyderabad|pune|singapore|australia|sydney|japan|tokyo|korea|israel|tel aviv|switzerland|zurich|sweden|stockholm|denmark|norway|finland|italy|romania|ukraine|philippines|vietnam|indonesia|uae|dubai|south africa|nigeria|kenya|turkey|czech|hungary|austria|belgium|greece|estonia|latvia|lithuania|serbia|croatia)\b", re.I)
# 2026-12-04: AMER / NAMER / NORAM (Supabase, ClickHouse) are US-inclusive regions
# 2026-12-09: "Anywhere in France, Belgium, Spain" (Alan) is not US: "anywhere" counts only alone or as "anywhere in the world"
# 2026-12-08: USOK also takes "U.S." written with periods (Tessera Labs "Remote in the U.S." had been dropped as outside the US)
USOK = re.compile(r"united states|\busa?\b|\bu\.\s?s\.|us remote|remote.{0,4}(us\b|usa\b|united states)|\bamericas\b|north america|anywhere(?!\s+in\s+(?!the\s+world\b))|\b(n?amer|noram|nam)\b", re.I)
# 2026-12-24: BAY also reads Built In's shortened "Redwood, California" / "Menlo, California" (comment kept off the BAY line: other tools copy that line with ^BAY = re.compile(...)$)
# 2026-12-26 (builtin lane): BAY also reads Morgan Hill and Gilroy (South Bay, Santa Clara County)
BAY = re.compile(r"san francisco|bay area|silicon valley|palo alto|mountain view|sunnyvale|san jose|morgan hill|gilroy|santa clara|oakland|menlo park|redwood city|berkeley(?!\s*heights)|emeryville|san mateo|foster city|burlingame|cupertino|fremont|milpitas|south san francisco|san carlos|los gatos|los altos|campbell|san rafael|walnut creek|pleasanton|dublin, ca|hayward|newark, ca|union city|livermore|redwood,\s*(ca|california)\b|menlo,\s*(ca|california)\b|san ramon|san leandro|castro valley|redwood shores|daly city|san bruno|millbrae|moffett field|half moon bay|mill valley|sausalito|corte madera|el cerrito|portola valley|alviso|petaluma|\borinda\b|\b(?:alameda|danville|concord|lafayette|moraga|richmond|albany|martinez|pittsburg|antioch|brisbane|belmont|stanford|saratoga|pacifica|novato|larkspur|tiburon|benicia|vallejo|woodside|hercules)(?:\s+\d{5})?\s*,?\s*(?:ca\b|california)|\b(?:ca|california)\b[\s,.|\u2013-]{1,4}(?:alameda|danville|concord|lafayette|moraga|richmond|albany|martinez|pittsburg|antioch|brisbane|belmont|stanford|saratoga|pacifica|novato|larkspur|tiburon|benicia|vallejo|woodside|hercules|dublin|newark)\b(?!\s*,\s*(?!ca\b|california)[a-z])", re.I)
# 2026-12-06: state codes match in capitals only ("BC, or NS Only" read "or" as Oregon and passed a Canada-only role)
US_CITY = re.compile(r"(?-i:, ?(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)\b)|new york|seattle|austin|boston|chicago|denver|atlanta|los angeles|washington|miami|dallas|houston", re.I)

EAST = re.compile(r"^\s*(maine|new hampshire|vermont|massachusetts|rhode island|connecticut|new york|new jersey|pennsylvania|delaware|maryland|d\.?\s?c\.?|washington,? d\.?c\.?|district of columbia|virginia|west virginia|north carolina|south carolina|georgia|florida|ohio|michigan|indiana|kentucky|tennessee|boston|philadelphia|pittsburgh|baltimore|atlanta|miami|charlotte|raleigh|columbus|cleveland|detroit|(me|nh|vt|ma|ri|ct|ny|nj|pa|de|md|dc|va|wv|nc|sc|ga|fl|oh|mi|in|ky|tn))\s*(,.*)?$", re.I)   # eastern-time states and cities (US-East-Coast-only remote is excluded)

# applicant 2026-12-16 ~11:50 PM PT: New York leadership roles count whether hybrid or on-site (CTO / CIO / Chief / Head of / VP of
# Engineering-Technology-Product-AI / SVP / EVP / MD / ED / Director / Senior Director). A bank's plain "Vice President" on an IC title is not leadership.
NY_LEAD = re.compile(r"\b(chief|cto|cio|ciso|cpo|head of|director|senior vice president|svp|evp|executive vice president|managing director|executive director|group manager|c1[5-9])\b|\b(vp|vice president)\s*(,|of|-|\u2013|:)?\s*(of\s+)?(engineering|technology|software|product|ai|artificial intelligence|data|platform|architecture|infrastructure|machine learning|ml)\b", re.I)
# 2026-12-22 ~05:50Z applicant: "Only NYC, SF, Nothing else" + "Fully Remote ofcourse" -> Florida is out again (remote US, SF Bay Area and New York only); set True to restore the 2026-12-17 Florida rule
FLORIDA_OK = False
def loc_ok(locs, remote, wp):
    s = " / ".join(l for l in locs if l)
    s = re.sub(r"(?i)\b(tel[ -]?aviv(?:[ -]yafo)?|herzliya|haifa|ramat[ -]gan|petah[ -]tikva|jerusalem|netanya|ra'?anana|kfar saba|hod hasharon|yokneam)\b,\s*IL\b(?:\s*/\s*IL\b)?", r"\1, Israel", s)   # 2026-12-29: "IL" is Israel here, not Illinois
    if BAY_SURE.search(s) or (BAY.search(s) and not (NONUS.search(s) and not re.search(r"\bca\b|california|bay area", s, re.I))): return True, "bay area"   # 2026-12-04: "San Francisco / Toronto / London" and "SF Office" are Bay Area roles
    # 2026-12-17 ~6 PM PT applicant: "It is okay Apply to Florida based except GlobalSettlement" -> Florida roles count in any
    # work mode (Global Settlement stays on the never-apply list).
    if globals().get("FLORIDA_OK", False) and re.search(r"\bflorida\b|(?-i:,\s*FL\b)|(?-i:\bFL\s+\d{5}\b)|miami|fort lauderdale|ft\.? lauderdale|boca raton|\btampa\b|\borlando\b|jacksonville, ?(fl|florida)|west palm beach|palm beach|st\.? petersburg, ?(fl|florida)|coral gables|\bdoral\b|tallahassee|sarasota|naples, ?(fl|florida)|delray beach|aventura|pompano beach|lake mary|clearwater|fort myers|boynton beach|(hollywood|sunrise|weston|plantation|jupiter|melbourne|gainesville), ?(fl|florida)", s, re.I) and not re.search(r"argentina|uruguay|buenos aires|montevideo", s, re.I):
        return True, "florida"
    w = (wp or "").lower().replace("-", "").replace(" ", "")
    # 2026-12-09 applicant: "open to New York Hybrid, SF Onsite / Hybrid, FULLY REMOTE ROLES NOW ON" (NY hybrid especially for
    # Head of Eng / CTO / VP Eng / Director roles). New York on-site and New Jersey stay out.
    # 2026-12-22 ~08:18Z applicant: "NJ is fine as long as senior level Roles" -> New Jersey counts like New York (the title rules
    # already require Senior / Staff / Principal / Lead / leadership); NY + NJ hybrid -> in.
    if re.search(r"long island city|\bqueens\b|\bbronx\b|staten island|(?-i:\bNY (?:Office|HQ|Metro|Metropolitan)\b)|(?-i:(?:^|/ )NY(?:, ?(?:US|USA|United States))?(?= /|\s*$))|new york|\bnyc\b|brooklyn|manhattan|new jersey|jersey city|hoboken|newark|princeton|iselin|parsippany|weehawken|secaucus|morristown|whippany|piscataway|holmdel|basking ridge|berkeley heights|rutherford|(?-i:, ?NJ\b)", s, re.I) and (w == "hybrid" or re.search(r"\bhybrid\b", s, re.I)):
        return True, "new york / new jersey hybrid"
    if w in ("hybrid", "onsite", "inoffice"): return False, "on-site / hybrid outside the Bay Area and New York"   # Ashby sets isRemote on hybrid roles too; its workplaceType wins
    if re.fullmatch(r"\W*(?:(?:all|any|multiple|various|several|flexible)\W+(?:us\W+|u\.s\.\W+)?(?:locations?|cities|offices|sites)\W*(?:united states|usa?|u\.s\.)?\W*)+", s, re.I): return True, "several places, none named: read the posting"   # 2027-01-01: "Multiple Locations", "All Locations"
    is_remote = w == "remote" or remote or re.search(r"remote|anywhere|distributed|\bvirtual\b|\bwork(?:ing)?[\s-]*(?:at|from)[\s-]*home\b|\bhome[\s-]based\b|\btele-?(?:commut|work)\w*|\bnationwide\b|\bwfh\b|\bany (?:us |u\.s\. )?(?:city|state|location)\b", s, re.I)   # 2027-01-01: "Work At Home-Connecticut" (CVS), "Home Based", "Telecommute", "Nationwide", "Any city, WI" were read as on-site; 2026-12-28: "Virtual, USA" (News Corp, HarperCollins)
    if not is_remote:
        return False, ("non-US" if NONUS.search(s) and not USOK.search(s) else "on-site / hybrid outside the Bay Area")
    rest = [l for l in locs if l and not re.search(r"remote|\bvirtual\b|\bwork(?:ing)?[\s-]*(?:at|from)[\s-]*home\b|\bhome[\s-]based\b|\btele-?(?:commut|work)\w*|\bnationwide\b|\bwfh\b|\bany (?:us |u\.s\. )?(?:city|state|location)\b|united states|\busa?\b|\bu\.\s?s\.|anywhere|north america|americas", l, re.I)]   # the states / cities a "Remote - USA" role is limited to
    if len(rest) >= 3 and all(EAST.search(l) for l in rest): return False, "remote limited to East Coast / Eastern-time states"   # 2026-12-02 (Chainalysis: 18 eastern states, no West)
    if USOK.search(s): return True, "remote (US)"
    if NONUS.search(s) and not US_CITY.search(s): return False, "non-US"   # 2026-12-04: "New York / Toronto (Remote)" lists a US city too
    if re.fullmatch(r"\s*((remote|virtual|anywhere|distributed|global|globally|worldwide|nationwide|work (?:from|at) home|home based|telecommut(?:e|er|ing)|telework(?:er|ing)?|any (?:city|state|location)|wfh)\s*)*", re.sub(r"[^a-z ]", " ", s.lower())): return True, "remote (region unstated)"   # 2026-12-04: "Remote, Global" (Supabase)
    if US_CITY.search(s): return True, "remote (US city listed)"
    # 2026-12-31: "Remote, Location not specified", "Remote, Oregon" (ZipRecruiter names any state), "TEXAS - VIRTUAL", "Remote Worker", "Remote, NYC" fell through to "outside the US": ~100 roles a week unseen
    if re.search(r"\b(alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|wisconsin|wyoming|nyc)\b|not specified|remote worker|work(?:ing)? (?:at|from) home", s, re.I): return True, "remote (only a US state or no place named: read the posting)"
    return False, "remote outside the US"

# 2026-12-04: Bay Area names with no non-US namesake (San Jose / San Carlos / Dublin still need the guard); defined here so the
# tools that exec the loc_ok() slice of this file (feeds, builtin, dice, getro, li, oracle, sr, workday, yc) get it too
# 2026-12-13: Los Altos (Cheiron) added to BAY and BAY_SURE (kept off the BAY_SURE line: dice.py / company_list.py read it with ^...$)
BAY_SURE = re.compile(r"san francisco|\bsf\b|bay area|silicon valley|palo alto|mountain view|sunnyvale|santa clara|menlo park|redwood city|cupertino|milpitas|foster city|burlingame|emeryville|san mateo|los gatos|los altos|walnut creek|pleasanton|livermore", re.I)

# 2026-12-22 applicant: only roles that REQUIRE 5 days a week on site (NY / NJ / Bay Area) are out; "on-site" with no day count stays in
# 2026-12-22: STRICT5 also matches "in person in NYC, five days a week" (Parambil) and "work in-person in New York City, 5 days a week" (Blossom Health); "four to five days" stays in.
STRICT5 = re.compile(r"(?i)\b(?:5|five)\s*(?:full\s*)?days?\s*(?:a|per|each)\s*week\s*(?:in|at|on)[- ]?(?:the |our )?(?:office|site|onsite|on-site|location|hq|headquarters)|\b(?:5|five)\s*days?\s*(?:a|per|each)\s*week\b[^.]{0,40}\b(?:office|hq|headquarters|on-?site|in[- ]person)\b|\b(?:in|at)[- ](?:the |our )?office\s*(?:5|five)\s*days|\bon-?\s?site\s*(?:5|five)\s*days|\b(?:5|five)[- ]days?[- ](?:a[- ]week[- ])?(?:in[- ]office|on-?site|in[- ]person)|\bwork daily in person|\bfully in[- ]office|\b100% (?:in[- ]office|on-?site)|\bmonday\s*(?:through|to|-|\u2013)\s*friday\s*(?:in|at)\s*(?:the |our )?office|\b(?:office|hq|headquarters|on-?site|in[- ]person)\b[^.]{0,30}\bmonday\s*(?:through|to|-|\u2013|\u2014)\s*friday\b|\b(?:in[- ]person|on-?site|in[- ](?:the |our )?office)\b[^.]{0,50}?(?<!four to )(?<!three to )(?<!two to )(?<![234] to )(?<![234]-)(?<![234]\u2013)(?<!up to )\b(?:5|five)\s*(?:full\s*)?days?\s*(?:a|per|each|every)\s*week|\b(?:in|at)[- ](?:the |our )?office[,\s]+(?:5|five)\s*days")
# 2026-12-29: real consulting firms (Slalom, Deloitte, Accenture, Cognizant, Capgemini, EPAM, Globant) left this list: gates.allow() lets their leadership / architect / AI titles through
STAFF = re.compile(r"proxify|sourcedirect|hexaware|raydar|miratech|actionet|devaltus|infosys|wipro|\btcs\b|tata consultancy|provectus|lazer technologies|tech mahindra|ntt data|jobgether|talent solutions|staffing|recruit|robots and pencils|robotsandpencils|headhunt|storm2|huxley|harnham|albert bow|axial search|calance|search partners|true-talent|bjakcareer|lensa|jobot|cybercoders|hackajob|meet-archer|digital waffle|oho group|signify technology|futuretech|urrly|blue signal search|digivance", re.I)
def pay_max(s):
    # 2026-12-29: other countries' dollars are converted roughly: "CA$154.4K - CA$193K" (a remote Canada / US role) had read as $193K and passed the $180K floor.
    # Only a currency written on the amount itself counts ("CA$190K", "CAD $190,000", "$190,000 CAD"), so a US range elsewhere in the text keeps its value.
    fx = {"CA": .73, "C": .73, "CAD": .73, "A": .66, "AU": .66, "AUD": .66, "NZ": .59, "NZD": .59, "S": .77, "SG": .77, "SGD": .77, "HK": .128, "HKD": .128, "MX": .055, "MXN": .055, "NT": .031, "TWD": .031, "R": .19, "BRL": .19}
    code = "CAD|AUD|NZD|SGD|HKD|MXN|TWD|BRL"
    # 2026-12-29: "$165,000-189,000" names the currency only once: the second amount was not read and the role fell under the pay floor.
    s = re.sub(r"((?:\b(?:CA|C|AU|A|NZ|SG|S|HK|MX|NT|R))?\$)(\s?\d[\d,.]*\s?[kK]?\s*(?:-|\u2013|\u2014|\bto\b)\s*)(?=\d)", r"\1\2\1", s or "")
    v = [float(a.replace(",", "")) * (1000 if k.lower() == "k" else 1) * fx.get(p1 or p2 or p3, 1) for p1, p2, a, k, p3 in
         re.findall(r"(?:\b(" + code + r")\s?|\b(CA|C|AU|A|NZ|SG|S|HK|MX|NT|R)(?=\$))?\$\s?([\d,]*\d(?:\.\d+)?)\s*([kK]?)(?:\s?(" + code + r")\b)?", s or "")]
    v = [x for x in v if x >= 1000]
    return max(v) if v else None

def txt(x): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()
# 2026-12-28: many Ashby / Lever / Greenhouse postings state the pay only in the text ("Comp: $160,000 - $200,000 USD"); without it an unleveled role
# at $200K+ read as "no seniority" and a role under the pay floor slipped through. jd_pay returns the widest stated yearly range as "$a - $b", or "".
_JDP = re.compile(r"(?:USD|US|U\.S\.)?\s?\$\s?(\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d)?\s?[kK]|\d{5,6})(?:\.00)?(?:\s?/?\s?(?:USD|yr|year|annually|per year|base))?\s*(?:-|\u2013|\u2014|\u2212|to|and|through|up to)\s*(?:USD\s?)?\$?\s?(\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d)?\s?[kK]|\d{5,6})\b(?!\s*(?:million|billion|[mMbB]\b|users|customers|employees|hour|/\s?h))", re.I)
def jd_pay(t):
    def n(a): a = a.replace(",", "").replace(" ", ""); return float(a[:-1]) * 1000 if a[-1] in "kK" else float(a)
    R = []
    for a, b in _JDP.findall(txt(html.unescape(t or ""))):
        lo, hi = n(a), n(b)
        if 40000 <= lo <= hi <= 1500000 and hi <= 5 * lo: R.append((lo, hi))
    return f"${min(r[0] for r in R):,.0f} - ${max(r[1] for r in R):,.0f}" if R else ""
# 2026-12-20 (vc lane): descriptions are cut at 6,000 characters, so a work mode or years line further down was lost - DataSnipper's
# "Hybrid mode of work (at least 3 days onsite in our New York City office)" sat at character 6,946 and the role read as on-site.
# jdcut keeps the first 6,000 characters plus every later sentence that names a work mode or years of experience (capped at 2,000).
_JD_KEEP = re.compile(r"[^.;!?]{0,200}\b(?:hybrid|remote|on[- ]?site|in[- ](?:the[- ])?office|in[- ]person|days? (?:a|per|each) week|work from|relocat\w*|\d+\+?\s*(?:or more |plus )?years)\b[^.;!?]{0,200}|[^.;!?]{0,80}\$\s?\d{2,3}(?:,\d{3}|\s?k\b)[^.;!?]{0,120}", re.I)   # 2026-12-28: + pay sentences
def jdcut(t, n=6000):
    t = t or ""
    if len(t) <= n: return t
    extra = " ... ".join(m.group(0).strip() for m in _JD_KEEP.finditer(t, n))[:2000]
    return t[:n] + (" ... " + extra if extra else "")
def iso(ts): return datetime.datetime.utcfromtimestamp(ts).strftime("%Y-%m-%dT%H:%MZ") if ts else ""
def pts(s):
    if not s: return None
    if isinstance(s, (int, float)): return s / (1000 if s > 1e12 else 1)
    try: return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception: return None

_AH_LOCK = threading.Lock()
ASHBY_HOSTED = set()
def _gettext(u, t=30):
    """get() for HTML pages: honours pauses, pauses the host 1 h on 401 / 403 / 406 / 429 / 503, returns the text or None."""
    h = urllib.parse.urlsplit(u).hostname
    if h in REFUSED or paused(h): return None
    try:
        rq = urllib.request.Request(u, headers={**UA, "Accept": "text/html,application/xhtml+xml"})
        with urllib.request.urlopen(rq, timeout=t) as r: return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            with LOCK:
                if h not in REFUSED: REFUSED.add(h); w = said_by(e); pause(h, e.code, w); print("  REFUSED", e.code, h, "- host paused 1 h or longer | it says:", json.dumps(w)[:300], flush=True)
        return None
    except Exception: return None
def _appdata(page):
    m = re.search(r"window\.__appData\s*=\s*", page or "")
    if not m: return None
    try: return json.JSONDecoder().raw_decode(page[m.end():])[0]
    except Exception: return None
def _ashby_hosted(slug):
    """2026-12-15 (moved-boards lane): EvenUp, Chainlink Labs and Lime answer 404 on the Ashby posting API while their hosted
    boards (jobs.ashbyhq.com/<slug>) list dozens of roles. boards.json "ashby_hosted" names them. The board page's
    window.__appData gives the postings (no dates); each title that passes ENG / NO then has its own page read once, 3 s
    apart, for JSON-LD datePosted, the description and pay (cached in <scratchpad>/harvest/ashby_hosted_cache.json)."""
    base = "https://jobs.ashbyhq.com/" + urllib.parse.quote(urllib.parse.unquote(slug))
    data = _appdata(_gettext(base))
    cf_path = os.path.join(OUTD, "ashby_hosted_cache.json")
    with _AH_LOCK:
        try: cache = json.load(open(cf_path))
        except Exception: cache = {}
    out = []
    for j in ((data or {}).get("jobBoard") or {}).get("jobPostings") or []:
        t = (j.get("title") or "").strip(); pid = j.get("id") or ""
        if not pid or not ENG.search(t) or NO_hit(t): continue
        c = cache.get(pid)
        if c is None:
            time.sleep(3)
            pp = _gettext(base + "/" + pid)
            if pp is None: break   # refused or failed: leave the rest of this board for the next sweep
            dp = re.search(r'"datePosted"\s*:\s*"([^"]+)"', pp); po = (_appdata(pp) or {}).get("posting") or {}
            c = {"date": dp.group(1) if dp else "", "pay": po.get("compensationTierSummary") or "", "jd": jdcut(txt(po.get("descriptionHtml")))}
            with _AH_LOCK:
                try: cur = json.load(open(cf_path))
                except Exception: cur = {}
                cur[pid] = c; json.dump(cur, open(cf_path, "w"))
        locs = [j.get("locationName") or ""] + [x.get("locationName") or "" for x in j.get("secondaryLocations") or []]
        out.append(dict(ats="ashby", board=slug, company=slug, title=t, url=base + "/" + pid, ts=pts(c.get("date")) if c.get("date") else None, locs=locs,
                        remote=(j.get("workplaceType") or "").lower() == "remote", wp=j.get("workplaceType") or "", emp=j.get("employmentType") or "",
                        pay=c.get("pay") or j.get("compensationTierSummary") or "", jd=c.get("jd") or ""))
    return out
def ashby(slug):
    if slug in ASHBY_HOSTED: return _ashby_hosted(slug)
    d = get(f"https://api.ashbyhq.com/posting-api/job-board/{urllib.parse.quote(urllib.parse.unquote(slug))}?includeCompensation=true")
    out = []
    for j in (d or {}).get("jobs", []) or []:
        locs = [j.get("location") or ""] + [x.get("location") or "" for x in j.get("secondaryLocations") or []]
        out.append(dict(ats="ashby", board=slug, company=j.get("organizationName") or slug, title=j.get("title") or "", url=j.get("jobUrl") or "",
                        ts=pts(j.get("publishedAt")), locs=locs, remote=bool(j.get("isRemote")), wp=j.get("workplaceType") or "",
                        emp=j.get("employmentType") or "", pay=(j.get("compensation") or {}).get("compensationTierSummary") or "", jd=jdcut(txt(j.get("descriptionHtml")))))
    return out
# 2026-12-28: api.lever.co's robots.txt asks for one request a second (Crawl-delay: 1; seen today, the sweep had been reading faster).
# Requests now start 1 s apart; the threads only overlap their waiting. All 775 boards would take 13 minutes, so the hourly sweep
# (HARVEST_LEVER_HALF=1) reads every second board, alternating, next to Ashby, and takes the other half's postings from the last
# a*_raw.json, so each raw file still holds every board (at most about two hours old).
_LV_LOCK, _LV_AT, LV_READ = threading.Lock(), [0.0], set()
def _lv_slot():
    with _LV_LOCK: t = max(time.time(), _LV_AT[0]); _LV_AT[0] = t + 1.0
    time.sleep(max(0.0, t - time.time()))
def lever(slug):
    if "api.lever.co" not in REFUSED and not paused("api.lever.co"): _lv_slot()
    d = get(f"https://api.lever.co/v0/postings/{urllib.parse.quote(urllib.parse.unquote(slug))}?mode=json")
    if d is not None: LV_READ.add(slug)
    out = []
    for j in d or []:
        c = j.get("categories") or {}; sr = j.get("salaryRange") or {}
        pay = f"${sr.get('min')} - ${sr.get('max')}" if sr.get("max") else ""
        out.append(dict(ats="lever", board=slug, company=slug, title=j.get("text") or "", url=j.get("hostedUrl") or "", ts=pts(j.get("createdAt")),
                        locs=[c.get("location") or ""] + list(c.get("allLocations") or []), remote=(j.get("workplaceType") == "remote"), wp=j.get("workplaceType") or "",
                        emp=c.get("commitment") or "", pay=pay, jd=jdcut(" ".join([txt(j.get("descriptionPlain") or j.get("description"))] + [f"{l.get('text') or ''}: {txt(l.get('content'))}" for l in (j.get("lists") or [])] + [txt(j.get("additionalPlain") or j.get("additional"))]).strip())))   # 2026-12-28: requirements ("lists") and the closing text (years, office days, pay) were not read
    return out
GH_DELAY = float(os.environ.get("HARVEST_GH_DELAY") or 0)   # 2026-12-17: seconds between Greenhouse requests (paced sweep after the 429s)
def greenhouse(slug):
    if GH_DELAY and not paused("boards-api.greenhouse.io"): time.sleep(GH_DELAY)
    d = get(f"https://boards-api.greenhouse.io/v1/boards/{urllib.parse.quote(urllib.parse.unquote(slug))}/jobs?content=true", 60)
    if d is not None or not paused("boards-api.greenhouse.io"): GH_READ.add(slug)   # 2026-12-17: rotation bookkeeping (see GH_ROT); a refused / paused host reads nothing
    out = []
    for j in (d or {}).get("jobs", []) or []:
        jd = txt(j.get("content"))
        out.append(dict(ats="greenhouse", board=slug, company=j.get("company_name") or slug, title=j.get("title") or "", url=j.get("absolute_url") or "",
                        ts=pts(j.get("first_published") or j.get("updated_at")), locs=[(j.get("location") or {}).get("name") or ""], remote=False, wp="",
                        emp="", pay=" ".join(re.findall(r"\$[\d,]+(?:\.\d+)?[kK]?\s*(?:-|–|to)\s*\$[\d,]+(?:\.\d+)?[kK]?", jd))[:80], jd=jdcut(jd)))
    return out

# 2026-12-03 applicant ("Go crazy and Aggressive ... I want to hit the number 100 Today"): HARVEST_UNLEVELED=1 also keeps
# unleveled engineering titles ("Software Engineer, Infrastructure") when the posting itself shows seniority: stated pay
# maximum >= $200K, or 6+ years of experience asked. Junior and co-founder titles stay out; rows carry
# "unleveled": true and are reviewed by hand before they are routed.
UNLEV = bool(os.environ.get("HARVEST_UNLEVELED"))
JUNIOR = re.compile(r"\b(junior|jr\.?|new grad\w*|graduate|entry|early[- ]career|intern(?:s|ships?)?|apprentice\w*|associate|trainee|student|co-?founder|i|ii|1|2|l[1-3]|e[1-4]|level [12])\b", re.I)
YRS = re.compile(r"(\d{1,2})\s*\+?\s*(?:(?:-|\u2013|to)\s*\d{1,2}\s*\+?\s*)?years?(?:\s+of)?(?:(?:\s+[\w/&.-]+){0,6}?\s+(?:experience|exp\b)|\s+(?:of\s+)?(?:building|leading|managing|developing|designing|shipping|working|writing|delivering|in|with|as|at|on)\b)", re.I)   # 2026-12-18: "5+ years building integrations" counts (funded lane)
def senior_signal(j):
    pm = pay_max(j.get("pay"))
    if pm and pm >= 200000: return True
    ys = [int(x) for x in YRS.findall(j.get("jd") or "") if int(x) < 40]
    return bool(ys) and max(ys) >= 6
# AI-flavoured engineering titles, the same test as the bots' minimum level (MIN_LEVEL_BELOW in tools/apply.py)
AI_TITLE = re.compile(r"^(?=.*\b(?:ai|a\.i\.|artificial intelligence|genai|gen ai|generative ai|llms?|ml|machine learning|agentic|agents?|mlops|llmops|inference|forward[- ]deploy(?:ed|ment))\b)(?=.*\b(?:engineer\w*|architect\w*|developer|solutions?)\b)(?!.*\b(?:trainer|training|tutor\w*|annotat\w*|rater|evaluator|label\w*|writer|content|sales|account|recruit\w*|marketing|growth|support|associate|entry|new grad|graduate|apprentice)\b)", re.I)
# 2026-12-10 applicant ("Aggressively keep applying all SF Roles, Senior Roles"): HARVEST_UNLEV_BAY=<pay> (with HARVEST_UNLEVELED=1)
# also keeps an unleveled engineering title in the SF Bay Area when its stated pay maximum is at least <pay> (180000 = the
# applicant's pay floor) or it asks for 5+ years. Junior titles stay out; rows carry "unleveled": true.
UNLEV_BAY = float(os.environ.get("HARVEST_UNLEV_BAY") or 0)
def bay_signal(j):
    if not UNLEV_BAY: return False
    ok, lw = loc_ok(j["locs"], j["remote"], j["wp"])
    if not ok or "bay" not in (lw or "").lower(): return False
    pm = pay_max(j.get("pay"))
    if pm and pm >= UNLEV_BAY: return True
    ys = [int(x) for x in YRS.findall(j.get("jd") or "") if int(x) < 40]
    return bool(ys) and max(ys) >= 5
FROM = os.environ.get("HARVEST_FROM")   # re-screen saved rows (no requests), e.g. HARVEST_FROM=<scratchpad>/harvest/<tag>_raw.json
# 2026-12-30: 3500 s instead of 7000 (the rounds have started an hour after a refusal since 2026-12-29 21:21Z; the 1-hour pause in blocks.json is what counts).
# 2026-12-21: HARVEST_GH_CONTINUE=1 continues a stretch that was stopped from outside (the session's 2-hour job limit or a
# restart) before Greenhouse refused anything; gh_last moved forward at its checkpoints, so without it the guard below
# would idle a still-open allowance for 2 hours. Never use it after a refusal (the boards-api pause in blocks.json still applies).
if not FROM and "greenhouse" in ATS and NOW - float(BLOCKS.get("gh_last", {}).get("t", 0)) < 3500 and not os.environ.get("HARVEST_ONLY") and not os.environ.get("HARVEST_GH_CONTINUE"):   # a named-board re-sweep is exempt
    print("greenhouse skipped (main round less than an hour ago)"); ATS = [a for a in ATS if a != "greenhouse"]
B = json.load(open(os.environ.get("HARVEST_BOARDS") or os.path.join(HERE, "boards.json")))   # HARVEST_BOARDS=<file>: a one-off read of another board list (2026-12-28)
ASHBY_HOSTED = set(B.get("ashby_hosted") or [])   # 2026-12-15: Ashby boards read from their hosted page (posting API answers 404)
try: ADDED = {a: {x.lower() for x in v} for a, v in json.load(open(os.path.join(HERE, "boards_added.json"))).items()}   # boards added after the reset
except Exception: ADDED = {}
if os.environ.get("HARVEST_ONLY_ADDED"): B = {a: [x for x in v if x.lower() in ADDED.get(a, set())] for a, v in B.items()}
if os.environ.get("HARVEST_ONLY"):   # one-off re-sweep of named boards, in the order given (2026-12-29: it used to be boards.json's order, so a round cut short read the wrong boards first)
    _only = {x.strip().lower(): i for i, x in reversed(list(enumerate(os.environ["HARVEST_ONLY"].split(",")))) if x.strip()}
    B = {a: sorted([x for x in v if x.lower() in _only], key=lambda x: _only[x.lower()]) for a, v in B.items()}
    if ATS == ["greenhouse"]:   # named boards that boards.json does not hold yet are read too
        _have = {x.lower() for x in B.get("greenhouse", [])}; B["greenhouse"] = sorted(B.get("greenhouse", []) + [n for n in _only if n not in _have], key=lambda x: _only[x.lower()])
B = {a: [x for x in v if g.norm(x) not in {g.norm(y) for y in g.NEVER_READ_BOARDS.get(a, ())}] for a, v in B.items()}   # never-read boards (RULES.md)
GH_READ = set()
# 2026-12-17: three sweeps in a row (h1217b/c/d) were refused (429) part-way and each re-read the same first boards, so the tail
# of the list went unread all day. The Greenhouse list now starts where the last refused sweep stopped (blocks.json "gh_next").
GH_ROT = 0
if "greenhouse" in B and not os.environ.get("HARVEST_ONLY") and not os.environ.get("HARVEST_ONLY_ADDED") and B["greenhouse"]:
    GH_ROT = int((BLOCKS.get("gh_next") or {}).get("i", 0)) % len(B["greenhouse"])
    B["greenhouse"] = B["greenhouse"][GH_ROT:] + B["greenhouse"][:GH_ROT]
    if GH_ROT: print(f"  greenhouse: starting at board {GH_ROT} of {len(B['greenhouse'])} (where the last refused sweep stopped)", flush=True)
# 2026-12-28: boards of companies the rules refuse whatever the role is (2 applications already sent or listed, never-apply,
# interviewing) are not read: about 480 of 2,114, and Greenhouse answers only a few hundred board reads a day. HARVEST_GH_ALL=1 reads them too.
GH_SKIP = {}
if "greenhouse" in B and B["greenhouse"] and not FROM and not os.environ.get("HARVEST_ONLY") and not os.environ.get("HARVEST_ONLY_ADDED") and not os.environ.get("HARVEST_GH_ALL"):
    try:
        import gh_skip; GH_SKIP = gh_skip.skip_boards(B["greenhouse"])
        print(f"  greenhouse: {len(GH_SKIP)} boards left out (company at the application limit, never-apply or interviewing)", flush=True)
    except Exception as _e: print("  greenhouse skip list failed:", repr(_e)[:200], flush=True)
# 2026-12-19: Greenhouse allows roughly 13 board reads an hour, so a full pass takes ~6 days. Each stretch first reads a
# rotating slice of pipeline/gh_priority.json (boards with fits / applications in the last 30 days, built by gh_priority.py;
# HARVEST_GH_PRIORITY boards, default 20, 0 turns it off), then continues the normal rotation.
GH_PRI, GH_PRI_I, GH_PRI_ALL = [], 0, []
if "greenhouse" in B and B["greenhouse"] and not os.environ.get("HARVEST_ONLY") and not os.environ.get("HARVEST_ONLY_ADDED"):
    try:
        _gb = set(B["greenhouse"]); GH_PRI_ALL = [x for x in json.load(open(os.path.join(HERE, "gh_priority.json"))) if x in _gb and x not in GH_SKIP]
    except Exception: GH_PRI_ALL = []
    _pn = int(os.environ.get("HARVEST_GH_PRIORITY", "20"))
    if GH_PRI_ALL and _pn > 0:
        GH_PRI_I = int((BLOCKS.get("gh_pri_next") or {}).get("i", 0)) % len(GH_PRI_ALL)
        GH_PRI = (GH_PRI_ALL[GH_PRI_I:] + GH_PRI_ALL[:GH_PRI_I])[:_pn]
        print(f"  greenhouse: {len(GH_PRI)} priority boards first (from {GH_PRI_I} of {len(GH_PRI_ALL)} in gh_priority.json)", flush=True)
FN = {"ashby": ashby, "lever": lever, "greenhouse": greenhouse}; WORKERS = {"ashby": 8, "lever": 8, "greenhouse": int(os.environ.get("HARVEST_GH_WORKERS") or 4)}   # 2026-12-05: HARVEST_GH_WORKERS=2 after the 12-04 429 (a form check right after a 4-worker sweep)
jobs, why = [], {}
DROPS = [] if os.environ.get("HARVEST_DROPS") else None   # 2026-12-31: HARVEST_DROPS=1 (with HARVEST_FROM) writes <tag>_drops.json = [[reason, posting], ...], to check the rules' mistakes by eye
def W(k):
    why[k] = why.get(k, 0) + 1
    if DROPS is not None: DROPS.append((k, j))
# 2026-12-20: the 8:45 PM PT stretch (h1220a) read ~125 boards in 23 minutes and lost them all when the container
# restarted, because results, gh_next, gh_pri_next and gh_last were only written at the end. Every 10 Greenhouse boards
# the sweep now saves the jobs read so far to harvest/<tag>_raw_partial.json and moves gh_next / gh_pri_next / gh_last
# forward. After a restart: screen the partial offline (HARVEST_FROM=harvest/<tag>_raw_partial.json harvest.py <tag> 7
# greenhouse); the next live stretch starts after the boards already read. A normal finish deletes the partial file.
_GH_CK_ON = not FROM and not os.environ.get("HARVEST_ONLY") and not os.environ.get("HARVEST_ONLY_ADDED")
_GH_CK_LAST = [-1]   # boards read at the last checkpoint: after a refusal the rest of the list is skipped unread, so nothing new to save
def _gh_checkpoint(_jobs):
    if not _GH_CK_ON: return
    try:
        _rd = set(list(GH_READ)); _now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if len(_rd) == _GH_CK_LAST[0]: return
        _GH_CK_LAST[0] = len(_rd)
        _tmp = os.path.join(OUTD, f"{tag}_raw_partial.json.tmp")
        json.dump([j for j in _jobs if j.get("ats") == "greenhouse"], open(_tmp, "w")); os.replace(_tmp, os.path.join(OUTD, f"{tag}_raw_partial.json"))
        if GH_PRI:
            _pr = sum(1 for x in GH_PRI if x in _rd)
            save_block("gh_pri_next", {"i": (GH_PRI_I + _pr) % len(GH_PRI_ALL), "read": _pr, "of": len(GH_PRI_ALL), "at": _now, "partial": True})
        _L = B.get("greenhouse") or []
        if _L:
            _j = next((k for k, x in enumerate(_L) if x not in _rd and x not in GH_SKIP), None)
            save_block("gh_next", {"i": 0 if _j is None else (GH_ROT + _j) % len(_L), "read": len(_rd), "of": len(_L), "at": _now, "partial": True})
        save_block("gh_last", {"t": time.time()})
        print(f"  greenhouse checkpoint: {len(_rd)} boards read, {sum(1 for j in _jobs if j.get('ats') == 'greenhouse')} postings saved", flush=True)
    except Exception as _e: print("  greenhouse checkpoint failed:", repr(_e)[:200], flush=True)
_ONLY_N = [-1]
def _only_checkpoint(_jobs):   # 2026-12-28: a named-board run (HARVEST_ONLY) ran into its time limit after ~95 of 118 boards and kept nothing: it now saves every 10 boards too
    try:
        _p = os.path.join(OUTD, f"only_{tag}_raw.json"); json.dump(_jobs, open(_p + ".tmp", "w")); os.replace(_p + ".tmp", _p)
        json.dump(sorted(GH_READ), open(os.path.join(OUTD, f"only_{tag}_read.json"), "w")); (print(f"  named boards: {len(GH_READ)} read, {len(_jobs)} postings saved", flush=True) if _ONLY_N[0] != len(GH_READ) else None); _ONLY_N[0] = len(GH_READ)
    except Exception as _e: print("  named-board checkpoint failed:", repr(_e)[:200], flush=True)
LV_KEEP, _LV_FUT = [], None
if not FROM and "lever" in ATS and os.environ.get("HARVEST_LEVER_HALF") and not os.environ.get("HARVEST_ONLY") and not os.environ.get("HARVEST_ONLY_ADDED"):
    try:
        import glob
        _pr = max((f for f in glob.glob(os.path.join(OUTD, "a[0-9]*_raw.json")) if time.time() - os.path.getmtime(f) < 3 * 3600), key=os.path.getmtime)
        _hf = os.path.join(OUTD, "lever_half.json"); _h = 1 - int(json.load(open(_hf)).get("half", 1)) if os.path.exists(_hf) else 0
        _now, _old = set(B["lever"][_h::2]), {}
        for _x in json.load(open(_pr)):
            if _x.get("ats") == "lever" and _x.get("board") not in _now: LV_KEEP.append(_x)
        B["lever"] = B["lever"][_h::2]; json.dump({"half": _h, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "tag": tag}, open(_hf, "w"))
        print(f"  lever: reading half {_h} ({len(B['lever'])} boards, 1 a second); {len(LV_KEEP)} postings of the other half from {os.path.basename(_pr)}", flush=True)
    except ValueError: print("  lever: no raw file of the last 3 hours: reading every board (about 13 minutes)", flush=True)
if not FROM and "lever" in ATS:   # paced, so it runs next to Ashby instead of after it
    def _lv_all():
        with cf.ThreadPoolExecutor(WORKERS["lever"]) as _ex: return list(_ex.map(lever, B.get("lever", [])))
    _LV_FUT = cf.ThreadPoolExecutor(1).submit(_lv_all)
for a in ([] if FROM else ATS):
    if a == "lever":
        for _res in _LV_FUT.result(): jobs.extend(_res)
        jobs.extend(LV_KEEP); print(f"  lever: {len(LV_READ)} of {len(B.get('lever', []))} boards read", flush=True); continue
    _order = B.get(a, [])
    if a == "greenhouse" and GH_PRI: _ps = set(GH_PRI); _order = GH_PRI + [x for x in _order if x not in _ps]   # priority boards first (see GH_PRI)
    if a == "greenhouse" and GH_SKIP: _order = [x for x in _order if x not in GH_SKIP]
    with cf.ThreadPoolExecutor(WORKERS[a]) as ex:
        for _k, res in enumerate(ex.map(FN[a], _order), 1):
            jobs.extend(res)
            if a == "greenhouse" and _k % 10 == 0: (_only_checkpoint if os.environ.get("HARVEST_ONLY") else _gh_checkpoint)(jobs)   # 2026-12-20: progress survives a container restart
    if a == "greenhouse" and os.environ.get("HARVEST_ONLY"): _only_checkpoint(jobs)
    if a == "greenhouse" and GH_PRI:
        _pr = sum(1 for x in GH_PRI if x in GH_READ)
        save_block("gh_pri_next", {"i": (GH_PRI_I + _pr) % len(GH_PRI_ALL), "read": _pr, "of": len(GH_PRI_ALL), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        print(f"  greenhouse: read {_pr} of {len(GH_PRI)} priority boards", flush=True)
    if a == "greenhouse" and not os.environ.get("HARVEST_ONLY"): save_block("gh_last", {"t": time.time()})   # only a full sweep resets the clock
    if a == "greenhouse" and not os.environ.get("HARVEST_ONLY") and not os.environ.get("HARVEST_ONLY_ADDED") and B.get(a):
        _L = B[a]; _j = next((k for k, x in enumerate(_L) if x not in GH_READ and x not in GH_SKIP), None)
        _nx = 0 if _j is None else (GH_ROT + _j) % len(_L)
        save_block("gh_next", {"i": _nx, "read": len(GH_READ), "of": len(_L), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        print(f"  greenhouse: read {len(GH_READ)} of {len(_L)} boards; next sweep starts at board {_nx}", flush=True)
if not FROM:
    try: os.remove(os.path.join(OUTD, f"{tag}_raw_partial.json"))
    except OSError: pass
if NOT_FOUND and not FROM:   # 2026-12-17: boards whose API answered 404 (wrong or retired token), for boards.json clean-up
    json.dump(sorted(NOT_FOUND), open(os.path.join(OUTD, f"{tag}_404.json"), "w"), indent=1); print(f"  404 boards: {len(NOT_FOUND)} (harvest/{tag}_404.json)", flush=True)
# 2026-12-31: Lever's createdAt is the day a draft was made, not the day it went public: 8% of the postings that first appeared after 2026-12-28 carried an older createdAt and
# were dropped as "older than window". lever_first.json remembers when each posting was first seen (0 = already there when its board was first read); one that appears later on a known
# board, from a draft at most 75 days old, is dated by its first appearance ("created" keeps the draft's day). Older drafts are re-opened roles and stay old.
if not FROM and any(j["ats"] == "lever" for j in jobs):
    LF_P = os.path.join(OUTD, "lever_first.json")
    try: LF = json.load(open(LF_P))
    except (OSError, ValueError): LF = {"boards": {}, "ids": {}}
    _new = {j["board"] for j in jobs if j["ats"] == "lever" and j["board"] not in LF["boards"]}; _n = 0
    for j in jobs:
        if j["ats"] != "lever": continue
        _id = j["url"].split("?")[0].rstrip("/").rsplit("/", 1)[-1]
        if _id not in LF["ids"]: LF["ids"][_id] = 0 if j["board"] in _new else int(NOW)
        _fs = LF["ids"][_id]
        if _fs >= CUT and j.get("ts") and j["ts"] < CUT and _fs - j["ts"] <= 75 * 86400: j["created"], j["ts"] = j["ts"], _fs; _n += 1
    for _b in _new: LF["boards"][_b] = int(NOW)
    json.dump(LF, open(LF_P + ".tmp", "w")); os.replace(LF_P + ".tmp", LF_P)
    print(f"  lever: {len(LF['ids'])} postings remembered, {len(_new)} new boards, {_n} published this week from an older draft", flush=True)
if FROM: jobs = json.load(open(FROM))
else: json.dump(jobs, open(os.path.join(OUTD, (f"only_{tag}_raw.json" if (os.environ.get("HARVEST_ONLY") or os.environ.get("HARVEST_ONLY_ADDED")) else f"{tag}_raw.json")), "w"))   # 2026-12-10: a partial (named-board) sweep must not shadow rows.posted()'s newest a*_raw.json / h*_raw.json lookup
# 2026-11-28: the old scratchpad pipeline (lost in the reset) had already screened every Ashby / Lever posting published
# before its last cycle (c627, ~03:43Z Nov 28) and every Greenhouse posting before its boards-api pause (04:19:36Z Nov 27);
# those rows are already in the applicant's files, applied, or were dropped on closer reading -> only newer postings are new.
OLD_SCREENED = {"ashby": "2026-11-28T03:40:00", "lever": "2026-11-28T03:40:00", "greenhouse": "2026-11-27T04:19:36"}
OLD_CUT = {a: datetime.datetime.fromisoformat(v).replace(tzinfo=datetime.timezone.utc).timestamp() for a, v in OLD_SCREENED.items()}
RANK = {"exec": 0, "director": 1, "manager": 2, "staff": 3, "senior": 4}
jobs.sort(key=lambda j: (RANK.get(g.level(j.get("title")), 9), -(j.get("ts") or 0)))   # leadership first, so the 3-role cap keeps the senior-most roles
# 2026-12-05: a remote posting that excludes the applicant's area (Twilio: "remote, but is not eligible to be hired in San Francisco, CA, Oakland, CA, San Jose, CA")
NOT_HERE = re.compile(r"(?i)\b(?:not|isn['’]t)\s+(?:be\s+)?eligible\s+(?:to\s+be\s+hired\s+|for\s+hire\s+|for\s+candidates\s+)?(?:in|from)\b[^.;]{0,140}?(?:san francisco|bay area|san jose|oakland|santa clara|california)|\b(?:unable|not able|cannot|can['’]t)\s+(?:to\s+)?(?:hire|employ|consider)\b[^.;]{0,60}\b(?:in|from)\b[^.;]{0,80}?(?:california|san francisco|bay area|san jose)|\b(?:excluding|except(?:\s+for)?)\s+(?:the\s+)?(?:state\s+of\s+)?(?:california|san francisco|the bay area)\b|\bnot\s+open\s+to\s+(?:candidates|applicants|residents|individuals)\b[^.;]{0,40}?\b(?:in|from)\b[^.;]{0,120}?(?:california|san francisco|bay area|san jose)")
# 2026-12-05: the applicant's "Level 5 and above" rule (tools/apply.py JUNIOR_LEVEL skips these titles at run time; screen them out here)
JUNIOR_LV = re.compile(r"(?<![A-Za-z0-9&'/.])(?:I|II|III|IV)(?![A-Za-z0-9&'/.+])|(?i:\blevel\s*(?:[1-4]|iv|i{1,3})\b)|(?:^|[\s(\[,/–-])(?:L|IC|E|P|T|SDE|SWE|SE|MTS)[ -]?[1-4](?=\s*(?:[)\],/–-]|$))|(?i:\b(?:engineer|developer|scientist|analyst|architect|programmer|sde|swe|manager)\s*[–-]?\s*[1-4]\b(?!\s*(?:\+|years?|yrs)))")
# 2026-12-28: career sites that name no place, or only "United States" (197 + 145 of 26,281 postings): take the place the text states
NOPLACE = re.compile(r"(?i)[\s/,;-]*(?:(?:united states(?: of america)?|usa?|u\.s\.a?\.?|us|nationwide|multiple(?: locations)?|various(?: locations)?|\d+ locations|north america|all locations|field|home)[\s/,;-]*)*")
PLACE_TX = re.compile(r"\b(?i:(?:job |primary |work |office |posting )?locations?)\b\s*[:–—-]?\s*([A-Z][^.|•]{2,90})|\b(?i:based in|located in|based out of|(?:position|role|job) is in|office in|offices in)\s+((?:our |the )?[A-Z][^.|•;]{2,60})")
PLACE_OK = re.compile(r"(?i)new york|\bnyc\b|brooklyn|manhattan|jersey city|hoboken|\bremote\b|\bvirtual\b")
def place_from_text(j):
    x = txt(j.get("jd") or "")[:9000]
    for m in PLACE_TX.finditer(x):
        s_ = (m.group(1) or m.group(2) or "").strip()
        if BAY_SURE.search(s_) or (BAY.search(s_) and re.search(r"\bCA\b|California", s_)) or PLACE_OK.search(s_): return s_[:80]
    if re.search(r"(?i)\bremote\b\s*[(,–-]?\s*\(?(?:us|u\.s\.|usa|united states)\b(?: only)?", x[:600]): return "Remote - US"
    return ""
# 2027-01-02: an employer that writes "all roles at <company> require you to be onsite in San Francisco 5 days per week" means every opening; one of its postings left the sentence out and got on the one-click page
ALL5 = re.compile(r"(?i)\ball (?:of our |our )?(?:open )?(?:roles|positions|jobs)\b(?: (?:at|with) [^.!?•]{2,40}?)? (?:require|are|must be)\b[^.!?•]{0,70}(?:on-?site|in[- ]office|in[- ]person|in the office)[^.!?•]{0,60}\b(?:5|five) (?:full )?days?\b")
ALL5_B = {(j["ats"], j["board"]) for j in jobs if re.search(r"(?i)all (?:of our |our )?(?:open )?(?:roles|positions|jobs)", j.get("jd") or "") and ALL5.search(re.sub(r"\s+", " ", txt(j.get("jd") or "")))}
keep, seen = [], set()
for j in jobs:
    if not j["ts"] or j["ts"] < (min(CUT, CUT_DAY) if j["ts"] % 86400 == 0 or os.environ.get("HARVEST_FROM") else CUT): W("older than window"); continue   # HARVEST_FROM: other sites' dates, day by day
    if j["ts"] < OLD_CUT.get(j["ats"], 0) and not os.environ.get("HARVEST_ALL") and j["board"].lower() not in ADDED.get(j["ats"], set()): W("screened by the old pipeline"); continue
    t = j["title"]
    if not ENG.search(t): W("title"); continue
    _soft = NO_hit(t)
    if _soft and (NO_HARD.search(t) or not (LEVEL.search(t) or senior_signal(j))): W("title"); continue
    if not pay_max(j.get("pay")):   # 2026-12-28: pay stated only in the text
        _jp = jd_pay(j.get("jd"))
        if _jp: j["pay"] = _jp; j["pay_src"] = "text"
    pass   # 2026-12-14 applicant: "There are so many Member of technical staff position in SF Hybrid, Do not leave any of them": MTS titles are IN (were dropped here since 2026-12-03)   # 2026-12-09: "Head of Technical Staff" (Inco AI) is leadership   # "Technical Staff: ..." reads as a staff level otherwise (2026-12-03)
    unlev = not LEVEL.search(t)
    if unlev and (not UNLEV or JUNIOR.search(t)): W("title"); continue
    if unlev and not senior_signal(j) and not bay_signal(j):
        if not AI_TITLE.search(t): W("title: unleveled, no seniority in the posting"); continue
        _soft = True   # applicant 2026-10-19: "AI Engineer ... All different flavors of AI. Please find them and apply." -> kept apart in <tag>_soft.json, judged by hand (2026-12-29)
    if re.search(r"part[- ]?time|intern|temporary|contract", j["emp"], re.I): W("not full-time"); continue
    if NOPLACE.fullmatch(" / ".join(l for l in (j["locs"] or []) if l)) and not j["remote"]:
        _p = place_from_text(j)
        if _p: j["locs"] = [_p] + [l for l in (j["locs"] or []) if l]; j["place_from_text"] = True
    _wp = j["wp"]
    if not _wp and re.search(r"long island city|\bqueens\b|\bbronx\b|staten island|(?-i:\bNY (?:Office|HQ|Metro|Metropolitan)\b)|(?-i:(?:^|/ )NY(?:, ?(?:US|USA|United States))?(?= /|\s*$))|new york|\bnyc\b|brooklyn|manhattan", " / ".join(j["locs"] or []), re.I):   # 2026-12-09: Greenhouse / Lever give no workplace type - a NYC role is hybrid when its description says so (2-4 office days)
        _jdt = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(j.get("jd") or ""))))
        if re.search(r"\bhybrid\b(?!\s+(?:retrieval|search|cloud|model|models|approach|architecture|rag|ranking|recommend\w*|inference|ml|ai|systems?|workloads?|apps?|application|data|storage|deployment|environment|infrastructure|vector|quantum|computing))|in[- ](?:the[- ])?office\s+(?:\w+\s+){0,3}?(?:2|3|4|two|three|four)(?:\s*(?:-|to|–)\s*(?:3|4|three|four))?\s+days|(?:2|3|4|two|three|four)(?:\s*(?:-|to|–)\s*(?:3|4|three|four))?\s+days\s+(?:a|per|each)\s+week\s+(?:in|at|from)\s+(?:the|our)\s+(?:office|nyc|new york|hq)", _jdt, re.I): _wp = "hybrid"
        elif re.search(r"(?:in[- ]person|in[- ]office|on[- ]?site|office[- ]first|the office)[^.]{0,60}?\b(?:2|3|4|two|three|four)(?:\s*(?:-|to|–)\s*(?:3|4|three|four))?\s+days\s+(?:a|per|each)\s+week", _jdt, re.I): _wp = "hybrid"   # 2026-12-15 (dice lane): Courier Health "office-first ... in-person collaboration 4 days per week"
    if not _wp:   # 2026-12-10 (leadership lane): no workplace type (Greenhouse / Lever) - a bare "United States" or a city whose posting says it is fully remote is a remote role (Dragos #LI-REMOTE, A Place for Mom "Position is 100% Remote")
        _jdt2 = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(j.get("jd") or ""))))
        if re.search(r"#LI-Remote\b|\b100% remote\b|\bfully remote\b(?! (?:roles|positions|jobs|employees|associates|workers|colleagues)\b)|\b(this|the) (role|position|job) is (a )?(fully |100% )?remote\b|\bthis is a (fully |100% )?remote (role|position|job)\b|\b(as|we are|we.re) a (fully |globally )?distributed company\b|\bfully distributed (company|team)\b|\bdistributed[- ]first\b|\bremote[- ]first\b|\ball[- ]remote (team|company|organization|workforce)\b|\bremote (with)?in the (us|u\.s\.|united states)\b|\bwork remotely from anywhere in the (us|u\.s\.|united states)\b", _jdt2, re.I) \
           and not re.search(r"\bhybrid\b|\b(on[- ]?site|in[- ]office)\b[^.]{0,40}\b(\d|two|three|four|five) days\b", _jdt2, re.I):
            _wp = "remote"
    # 2026-12-22 ~08:15-08:22Z applicant: "no ONSITE 5 days in NY or SF. Fully Remote is fine" + "include ONSITE which is not strict 5
    # days or not mentioned" -> New York / New Jersey on-site or unstated roles count for every (senior) title; only a posting that
    # requires 5 days a week on site is out (STRICT5 below, Bay Area included). HARVEST_NY_ONSITE=0 restores the leadership-only rule.
    if (os.environ.get("HARVEST_NY_ONSITE", "1") != "0" or NY_LEAD.search(t)) and re.search(r"long island city|\bqueens\b|\bbronx\b|staten island|(?-i:\bNY (?:Office|HQ|Metro|Metropolitan)\b)|(?-i:(?:^|/ )NY(?:, ?(?:US|USA|United States))?(?= /|\s*$))|new york|\bnyc\b|brooklyn|manhattan|new jersey|jersey city|hoboken|newark|princeton|iselin|parsippany|weehawken|secaucus|morristown|whippany|piscataway|holmdel|basking ridge|berkeley heights|rutherford|(?-i:, ?NJ\b)", " / ".join(j["locs"] or []), re.I) and (_wp or "").lower().replace("-", "").replace(" ", "") in ("", "onsite", "inoffice"):
        _wp = "hybrid"   # applicant 2026-12-16 ~11:50 PM PT: "If a Leadership Role is in NY, it is okay" - New York leadership roles count on-site too (HARVEST_NY_ONSITE=1 extends it to every title)
    ok, lw = loc_ok(j["locs"], j["remote"], _wp)
    if not ok: W("location: " + lw); continue
    if not re.search(r"remote", lw) and ((j["ats"], j["board"]) in ALL5_B or STRICT5.search(re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(j.get("jd") or "")))))):
        W("location: on site 5 days a week (NY / NJ / Bay Area)"); continue
    _r23 = g.onsite_out(t, " / ".join(j["locs"] or []), j["wp"] or "", txt(j.get("jd") or ""), pay_max(j["pay"]))   # applicant 2026-12-23: NJ on-site out; NY/NJ fully on-site needs $400K+; strictly on-site executive roles out
    if _r23: W("location: " + _r23); continue
    if NOT_HERE.search(re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(j.get("jd") or ""))))): W("location: posting excludes the Bay Area / California"); continue
    if JUNIOR_LV.search(t): W("title: explicit junior level (I-IV)"); continue   # applicant 2026-10-16: "Apply to Level 5 and above ... If it is explicitly mention like I, II, III, IV do not apply" (whatever years or pay the posting names); 2026-12-23: also 'Product Manager 4'
    pm = pay_max(j["pay"])
    if pm is not None and pm < 180000: W("pay below floor"); continue
    if g.vp_pay_low(t, pm): W("VP pay under $250K"); continue   # applicant 2026-12-18 ~10:10 PM PT
    if STAFF.search(j["company"] + " " + j["board"]): W("staffing / aggregator"); continue
    # HARVEST_FRONTIER_ALL=1 (applicant 2026-12-13, "apply to Open AI or put it in separate Ashby list"): a named-board run (HARVEST_ONLY=openai)
    # keeps every fitting role at the lab, not only finance roles; the other rules (title, level, location, pay, 14 days, ledger) still apply
    if (FRONTIER.search(j["company"].strip()) or FRONTIER.search(j["board"].strip())) and not FIN.search(t) and not os.environ.get("HARVEST_FRONTIER_ALL"): W("frontier lab: finance roles only"); continue
    ok, gw = g.allow(j["company"], t, j["url"], extra=keep)
    if not ok: W("gate: " + gw.split("(")[0].strip()); continue
    k = (g.key(j["company"]), t.lower())
    if k in seen: W("duplicate"); continue
    seen.add(k); j["posted_iso"] = iso(j["ts"]); j["why_loc"] = lw
    if unlev: j["unleveled"] = True
    if _soft: j["soft"] = True; SOFT.append(j); W("title: soft words only (kept apart)"); continue
    keep.append(j)
keep.sort(key=lambda j: -j["ts"])
out = os.path.join(OUTD, f"{tag}.json"); json.dump(keep, open(out, "w"), indent=0)
if DROPS is not None: json.dump(DROPS, open(os.path.join(OUTD, f"{tag}_drops.json"), "w"))
print(f"harvest {tag}: ats {ATS} | boards { {a: len(B.get(a, [])) for a in ATS} } | postings {len(jobs)} | kept {len(keep)} | refused {sorted(REFUSED)} | dropped {dict(sorted(why.items(), key=lambda x: -x[1]))}")
SOFT.sort(key=lambda j: -j["ts"]); json.dump(SOFT, open(os.path.join(OUTD, f"{tag}_soft.json"), "w"), indent=0)
for j in keep: print(f"  {j['posted_iso']} | {j['ats']:10} | {j['company'][:24]:24} | {j['title'][:60]:60} | {' / '.join(x for x in j['locs'] if x)[:40]:40} | {j['pay'][:28]:28} | {j['url']}")
