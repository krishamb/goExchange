"""sites.py <tag> [days=7] [leveled|all] [host,host | @file] -> new roles on big employers' own career sites (added 2026-12-28).

Radancy (jobs.citi.com, jobs.comcast.com), SuccessFactors (careers.smbcgroup.com) and Phenom (careers.truist.com) sites publish a job map and carry the
posting on the page itself, so Workday-hosted roles can be read without touching Workday.
1) robots.txt of each host (kept for the run): job pages must be open to "*" and to ClaudeBot, otherwise the host is left out.
2) the job map(s): titles (and places, where the address has them) are screened with harvest.py's ENG / NO / LEVEL / NONUS.
3) each remaining page is opened once, SITES_GAP (1.5 s) apart per host, up to 12 hosts side by side: title, own posting date, place, pay, text.
4) harvest.py screens the rows offline (HARVEST_FROM) -> harvest/sites_<tag>.json.
Pages already read are remembered across runs in harvest/sites_seen.json (address -> posting date), so a later run opens only new addresses.
The first 401 / 403 / 406 / 429 / 503 of a host pauses that host for 1 h in blocks.json and ends its part of the run."""
import concurrent.futures as cf, datetime, gzip, html, json, os, re, subprocess, sys, threading, time, urllib.error, urllib.request, urllib.robotparser
from urllib.parse import unquote, urlsplit
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import sfdate; from sfdate import place; SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; MODE = sys.argv[3] if len(sys.argv) > 3 else "leveled"; ARG = sys.argv[4] if len(sys.argv) > 4 else "@" + os.path.join(HERE, "sites_hosts.txt")
HOSTS = [l.split("#")[0].strip() for l in (open(ARG[1:]).read().split("\n") if ARG[0] == "@" else ARG.split(","))]; HOSTS = [h for h in dict.fromkeys(HOSTS) if h]
BLK = os.path.join(HERE, "blocks.json"); GAP = float(os.environ.get("SITES_GAP") or 1.5); MAXS = float(os.environ.get("SITES_MAX") or 3000); CAP = int(os.environ.get("SITES_CAP") or 700); T0 = time.time(); NTMAX = int(os.environ.get("SITES_NOTITLE") or 250)
CUT = ((T0 - 8 * 3600 - DAYS * 86400) // 86400) * 86400; LOCK = threading.Lock(); rp, sp = f"{OUTD}/sites_{tag}_raw.json", f"{OUTD}/sites_seen.json"
raw = {x["url"]: x for x in json.load(open(rp))} if os.path.exists(rp) else {}; seen = json.load(open(sp)) if os.path.exists(sp) else {}
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS"): exec(re.search(rf"^{nm} = re\.compile\(.*$", src, re.M).group(0).split("   # ")[0], ns)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}
class Stop(Exception): pass
def get(u, h):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=45) as r: b = r.read()
        b = gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b; return b.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            with LOCK:
                d = json.load(open(BLK)); d[h] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "sites.py"}
                tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK)
            raise Stop(f"refused {e.code}")
        return None
    except Exception: return None
def save():
    """own rows to sites_<tag>_raw.json; addresses read so far merged into the shared sites_seen.json (several runs may be going at once)"""
    import fcntl
    with LOCK, open(sp + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX); old = json.load(open(sp)) if os.path.exists(sp) else {}
        for u, t in seen.copy().items():
            if t or u not in old: old[u] = t
        [(json.dump(o, open(p + ".tmp%d" % os.getpid(), "w")), os.replace(p + ".tmp%d" % os.getpid(), p)) for o, p in ((list(raw.copy().values()), rp), (old, sp), (list(UND.copy().values()), rp.replace('_raw.json', '_undated.json')))]
def when(s):
    s = str(s or "").strip()
    for f in ("%Y-%m-%d", "%d %b %Y", "%a %b %d %H:%M:%S %Z %Y", "%m/%d/%Y", "%b %d, %Y", "%B %d, %Y"):
        for t in (s, s[:10]):
            try: return datetime.datetime.strptime(t, f).replace(tzinfo=datetime.timezone.utc).timestamp()
            except ValueError: pass
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", s); return datetime.datetime(*map(int, m.groups()), tzinfo=datetime.timezone.utc).timestamp() if m else 0
def unjson(s):
    try: return json.loads('"' + s + '"') if s else ""
    except ValueError: return ""
strip = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(re.sub(r"(?s)<(script|style).*?</\1>", " ", s or ""))))).strip()
ST2 = "A[LKZR]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY]"
ST4 = "Alab|Alas|Ariz|Arka|Cali|Colo|Conn|Dela|Dist|Flor|Geor|Hawa|Idah|Illi|Indi|Iowa|Kans|Kent|Loui|Mary|Mass|Mich|Minn|Miss|Mont|Nebr|Neva|Nort|Ohio|Okla|Oreg|Penn|Rhod|Sout|Tenn|Texa|Utah|Verm|Virg|Wash|West|Wisc|Wyom"
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
def unslug(x):
    """a job title from one address segment: ids at either end removed"""
    x = re.sub(rf"(?i)[-_]?{UUID}$", "", x); x = re.sub(r"(?i)[-_]jobs?--.*$|_\d{8}---.*$|\.html?$", "", x)
    x = re.sub(r"(?i)[-_](?:(?:job|req|jr|r|us|id)[-_]?)?\d{4,}(?:[-_]\d{1,2})?(?:-en)?$", "", x); x = re.sub(r"(?i)^(?:(?:jr|r|req)[-_]?)?\d{4,}(?:-\d+)?[-_]", "", x)
    return re.sub(r"[-_+]+", " ", x).strip()
def words(x): return bool(re.search(r"[A-Za-z]{3,}", re.sub(rf"(?i){UUID}|^[0-9a-f]{{32}}$|^[A-Za-z]{{0,4}}[-_]?\d{{4,}}([-_]\d+)?$", "", x)))
def parts(u):
    """(title, place, us?) from a job page's address; None when the address is not a job page. Title "?": a job page whose address carries no title"""
    p = [unquote(x) for x in urlsplit(html.unescape(u)).path.split("/") if x]; low = [x.lower() for x in p]
    if any(re.fullmatch(r"(fr|de|es|pt|zh|ja|ko|pl|cz|cs|it|nl|tr|ru|sv|da|fi|no|hu|ro|he|ar|th|vi|id|bg|jp|kr|cn|tw|gr|sk|hr|lt|lv)([-_][a-z]{2,4})?|[a-z]+-(fr|de|es|pt|zh|ja|ko|pl|cs|it|nl|tr|ru)", x) for x in low[:2]): return None   # other language versions of the same job
    if len(p) >= 4 and low[-1] == "job" and re.fullmatch(r"[0-9a-f]{32}", low[-2]): return unslug(p[-3]), p[-4].replace("-", " "), None    # DirectEmployers .jobs sites: /<place>/<title>/<hash>/job/
    if len(p) >= 2 and low[-2] == "postings" and re.fullmatch(UUID, low[-1]): return "?", "", None                                    # Pinpoint on the employer's own address (jobs.aligntech.com/en/postings/<uuid>)
    if len(p) == 2 and low[0] == "careers" and re.fullmatch(rf"[a-z0-9\-]{{4,}}_{UUID}", low[1]): return unslug(re.sub(rf"_{UUID}$", "", low[1])), "", None   # Shopify: /careers/<title>_<uuid>
    if "apply" in low: return None                                                                                                    # JazzHR etc.: jazz_map.py reads those
    k = next((i for i, x in enumerate(low) if x in ("jobdetails", "jobdetail", "job-detail", "job-details", "jobs-details", "job-opening", "job-openings", "vacancies", "vacancy", "job-offers", "career-description", "openings", "positions")), None)
    if k is not None:                                                                                                                 # /search/jobdetails/<title>/<uuid>, /vacancies/<id>-<title>, /Search/JobDetail/<id>/<title>
        r = [x for x in p[k + 1:] if x]; w = [x for x in r if words(x)]
        if not r or len(r) > 3 or (len(r) == 1 and not re.search(r"\d", r[0]) and "-" not in r[0]): return None
        return (unslug(w[0]) if w else "?"), "", None
    if "jobs" in low and "job" not in low:                                                                                            # /en/jobs/<id>/<title>/ (Fidelity, Wells Fargo, J&J, GM)
        r = p[low.index("jobs") + 1:]
        if len(r) == 2 and re.search(r"\d{4,}", r[0]) and words(r[1]): return r[1].replace("-", " "), "", None
        if len(r) == 2 and re.fullmatch(rf"(?i){UUID}", r[1]): return unslug(r[0]), "", None                                         # /jobs/<title>/<uuid>
        if len(r) == 3 and re.search(r"\d{6,}", r[0]) and words(r[2]): return unslug(r[2]), "", None                                 # /jobs/<SmartRecruiters id>/<number>/<title>
        if len(r) == 1 and ("-" in r[0] or re.search(r"\d{5,}", r[0])): return (unslug(r[0]) if words(r[0]) else "?"), "", None       # /jobs/<id>-<title> (Teamtailor), /jobs/<title>-<place>
        return None
    if "job" in low:
        r = p[low.index("job") + 1:]
        if len(r) == 1 and re.match(r"\d{4,}-.", r[0]): return unslug(r[0]), "", None                                                  # /jobs/job/<id>-<title>/ (Gartner)
        if len(r) == 1 and re.search(r"-jid-\d+$", r[0]): return re.sub(r"-jid-\d+$", "", r[0]).replace("-", " "), "", None          # /en/job/<title>-in-<place>-jid-<id> (AbbVie)
        if len(r) == 1 and re.fullmatch(r"[0-9A-Fa-f]{32}|[A-Za-z]{0,4}[-_]?\d{4,}(-\d+)?", r[0]):                                   # /<title>/job/<hash or number> (Nationwide, GE Vernova, Labcorp, Nike, Equinix); /job/<number>
            b = p[low.index("job") - 1] if low.index("job") else ""; return (b.replace("-", " ") if words(b) and not re.fullmatch(r"(en([-_]us)?|us|jobs?|careers?)", b.lower()) else "?"), "", None
        if len(r) == 1: return ("?" if re.fullmatch(rf"(?i){UUID}", r[0]) else unslug(r[0]) if "-" in r[0] else None) and ("?" if re.fullmatch(rf"(?i){UUID}", r[0]) else unslug(r[0]), "", None)   # /job/<title>-<id>
        if len(r) >= 4 and r[-1].isdigit() and r[-2].isdigit(): return r[1].replace("-", " "), r[0].replace("-", " "), None          # Radancy: /job/<place>/<title>/<org>/<id>
        if len(r) == 3 and not re.search(r"\d{3,}", r[0]) and re.fullmatch(r"[A-Za-z]{0,4}-?\d{4,}(-\d+)?", r[2]): return r[0].replace("-", " "), r[1].replace("-", " "), None   # /job/<title>/<place>/<id>/ (Expedia)
        if len(r) == 2 and re.fullmatch(r"\d{6,}", r[1]):                                                                          # SuccessFactors: /job/<Place-Title-ST-ZIP>/<id>/ (some sites cut the state to four letters: "Cali", "Texa")
            t = r[0]; us = bool(re.search(rf"-({ST2}|{ST4}|New)(-\d{{5}}(-\d{{4}})?)?$", t)) or (None if re.search(r"(?i)remote|virtual|home", t) or not re.search(r"-(\d{2}|[A-Z]{1,4}|[A-Z][a-z]{2,3})-([0-9A-Z]{3,7}(-[0-9A-Z]{3})?)$|-\d{4,6}$", t) else False)
            return t.replace("-", " "), "", us
        if len(r) >= 2 and (len(r[0]) > 3 or r[0].isdigit()): return r[1].replace("-", " "), "", None                                                    # Phenom: /us/en/job/<id>/<Title>
    return None
def ago(t):
    """'Posted 3 days ago' / 'Posted today' in the page's text -> that day (0 when absent)"""
    m = re.search(r"(?i)\bposted\s*:?\s*(?:on\s*)?(today|just now|yesterday|(?:(\d+)|an?)\+?\s*(minute|hour|day|week|month)s?\s+ago)", t)
    if not m: return 0
    n = 0 if re.match("(?i)today|just", m.group(1)) else 1 if re.match("(?i)yesterday", m.group(1)) else int(m.group(2) or 1) * {"minute": 0, "hour": 1 / 24, "day": 1, "week": 7, "month": 30}[m.group(3).lower()]
    return T0 - n * 86400
UND = {}   # fitting titles whose page shows no date: kept in sites_<tag>_undated.json for a look by hand (the date is on the employer's application system)
STATES = "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming"
def page(u, b, h):
    j = {}
    for m in re.findall(r"(?s)<script[^>]*ld(?:\+|&#x2B;|&#43;|&plus;)json[^>]*>(.*?)</script>", b):
        try: o = json.loads(m, strict=False)
        except ValueError: continue
        for o in (o if isinstance(o, list) else o.get("@graph") or [o]):
            if isinstance(o, dict) and o.get("@type") == "JobPosting": j = o
    if not j:   # 2026-12-28: Joveo's career-site software (thredUP, Coalfire, Joveo) keeps the job in the page's own data ("jobDetails": {... "createdAt": ...})
        m = re.search(r'"jobDetails"\s*:\s*(?=\{)', b)
        try: o = json.JSONDecoder().raw_decode(b[m.end():])[0] if m else {}
        except ValueError: o = {}
        if o.get("title") and o.get("createdAt"):
            sal = o.get("salary") or {}; places = [", ".join(str(l[k]) for k in ("city", "state", "country") if l.get(k)) for l in (o.get("locations") or [o]) if isinstance(l, dict)]
            j = {"@type": "JobPosting", "title": o["title"], "description": o.get("description") or "", "datePosted": o["createdAt"], "jobLocation": [{"address": x} for x in places if x][:6], "jobLocationType": "TELECOMMUTE" if o.get("jobLocationType") == "REMOTE" else "",
                 "hiringOrganization": {"name": o.get("company")}, "employmentType": o.get("employmentType") or "", "baseSalary": {"value": {"minValue": sal.get("minSalary"), "maxValue": sal.get("maxSalary")}} if sal.get("maxSalary") else {}}
    tx = strip(b); mt = lambda n: (re.search(rf'itemprop="{n}"[^>]*content="([^"]*)"', b) or re.search(rf'content="([^"]*)"[^>]*itemprop="{n}"', b) or [0, ""])[1]
    locs = []
    for l in (j.get("jobLocation") if isinstance(j.get("jobLocation"), list) else [j.get("jobLocation") or {}]):
        a = l.get("address") if isinstance(l, dict) else None
        if isinstance(a, dict): c = a.get("addressCountry"); locs.append(", ".join(str(x) for x in (a.get("addressLocality"), a.get("addressRegion"), c.get("name") if isinstance(c, dict) else c) if x))
        elif isinstance(a, str): locs.append(a)
    if not locs: locs = [x for x in (mt("streetAddress"), mt("address"), (re.search(r'(?s)class="jobGeoLocation"[^>]*>(.*?)<', b) or [0, ""])[1].strip()) if x][:3]
    # 2027-01-01: "datePublished" can be the day of the PAGE TEMPLATE (Phenom sites without a job-data block): every job posted after it got that day and was thrown out
    # as old (a director role of Dec 31 was read as Oct 5). Phenom's own "postedDate" / "dateCreated" of the job comes first now.
    _pj = b[max(0, b.find('"jobDetail"')):] if '"jobDetail"' in b else ""; _js = lambda k: unjson((re.search(r'"%s"\s*:\s*"((?:[^"\\]|\\.)*)"' % k, _pj) or [0, ""])[1])   # the job's own title and text (2027-01-01: new Phenom pages have no data block; h1 was "Overview", the text only "has been filled")
    _ph = when((re.search(r'"(?:postedDate|dateCreated)"\s*:\s*"(20\d\d-\d\d-\d\d)', _pj) or [0, ""])[1])
    ts = when(j.get("datePosted") or mt("datePosted")) or ago(tx) or _ph or (0 if "phApp" in b else when((re.search(r'"datePublished"\s*:\s*"(20\d\d-\d\d-\d\d)', b) or [0, ""])[1])); jd = strip(j.get("description") or "") or strip(_js("description")) or strip((re.search(r'(?s)itemprop="description"[^>]*>(.*)', b) or [0, ""])[1])[:16000] or tx[:16000]
    # the date field is often only the last refresh (2026-12-28: AutoNation Dec 21 / really Dec 11, Bread Financial Dec 25 / Dec 15, Mimecast Dec 28 / 17 days ago, NBA Dec 28 / Dec 18):
    # Phenom sites keep the true posting day in "postedDate", others show the application system's "Posted 17 Days Ago" once on the page. The older one counts.
    rel = {m.group(0).lower() for m in re.finditer(r"(?i)\bposted\s*:?\s*(?:on\s*)?(?:today|yesterday|\d+\+?\s*(?:hour|day|week|month)s?\s+ago)", tx)}
    for o in (when((re.search(r'"postedDate"\s*:\s*"(20\d\d-\d\d-\d\d)', b[max(0, b.find('"jobDetail"')):]) or [0, ""])[1]), ago(tx) if len(rel) == 1 else 0):
        if o and (not ts or o < ts - 1.5 * 86400): ts = o
    # 2026-12-28 (Verizon: 35 postings without a date): pages with no job-data block may still name the day in article:published_time, or in the page's own data
    # ("DisplayDateString":"Posted 13 Days Ago"); the place may stand only in the page title ("..., San Francisco, United States of America | Verizon Careers")
    if not ts:
        ts = when((re.search(r'article:published_time\\?"[^>]{0,40}?content\\?"?[=:]\\?"(20\d\d-\d\d-\d\d)', b) or [0, ""])[1]) or ago((re.search(r'DisplayDateString\\?"\s*:\s*\\?"([^"\\]{4,40})', b) or [0, ""])[1])
        if not ts:   # BMC (Avature): "Date Published 21-Dec-2026"
            m = re.search(r"(?i)\bdate (?:published|posted|opened)\W{0,3}(\d{1,2})[- ]([a-z]{3})[a-z]*[- ,]+(20\d\d)", tx)
            if m: ts = when(f"{m.group(3)}-{'janfebmaraprmayjunjulaugsepoctnovdec'.index(m.group(2).lower()) // 3 + 1:02d}-{int(m.group(1)):02d}") if m.group(2).lower() in "jan feb mar apr may jun jul aug sep oct nov dec".split() else 0
    if '"multi_location"' in _pj:   # Phenom: every place of the job (2027-01-01; the page's data block may name only the first, a brand-new job has no block at all)
        _a = _pj[_pj.find('"multi_location"'):][:12000]; _a = _a[_a.find("["):]; _a = _a[:(_a.find("}]") + 2) if _a[1:2] == "{" else (_a.find("]") + 1)]
        locs = list(dict.fromkeys([l for l in locs if l] + [unjson(l).replace("\u00a0", " ") or l for l in (re.findall(r'"location"\s*:\s*"([^"]{3,90})"', _a) or re.findall(r'"([^"]{3,90})"', _a))]))[:12]
    if not [l for l in locs if l]:
        m = re.search(r"([A-Z][A-Za-z.' -]{2,38}, (?:" + STATES + r"))\s+Job ID", tx) or re.search(r"<title>[^<|]*?,\s*([^,<|]{2,40},\s*(?:United States of America|United States|USA))\s*[|<]", b)
        if m: locs = [re.sub(r"\s+", " ", m.group(1)).strip()]
    title = html.unescape(str(j.get("title") or "")) or strip(unjson((re.search(r'"title"\s*:\s*"((?:[^"\\]|\\.)*)"\s*,\s*"jobSeqNo"', _pj) or [0, ""])[1])) or strip((re.search(r'(?s)itemprop="title"[^>]*>(.*?)<', b) or [0, ""])[1]) or strip((re.search(r"(?s)<h1[^>]*>(.*?)</h1>", b) or [0, ""])[1])
    ap = next((html.unescape(x) for x in re.findall(r'(?:href="|"applyUrl"\s*:\s*"|data-apply-url=")(https?:[^"]+)"', b) if re.search(r"myworkdayjobs|oraclecloud|icims|smartrecruiters|greenhouse|lever\.co|ashbyhq|avature|brassring|taleo", x)), u).replace("\\/", "/").replace("\\u002F", "/")
    bs = j.get("baseSalary") or {}; v = bs.get("value") if isinstance(bs, dict) else {}; pay = f"${float(v['minValue']):,.0f} - ${float(v['maxValue']):,.0f}" if isinstance(v, dict) and str(v.get("minValue") or "").replace(".", "").isdigit() and str(v.get("maxValue") or "").replace(".", "").isdigit() else ""
    org = (j.get("hiringOrganization") or {}); org = org.get("name") if isinstance(org, dict) else org; et = j.get("employmentType"); et = " ".join(et) if isinstance(et, list) else str(et or "")
    return title, org, ts, locs, pay, jd, ap, et, j.get("jobLocationType") == "TELECOMMUTE" or bool(re.search(r"\b(remote|virtual)\b|\bwork(?:ing)?[\s-]*(?:at|from)[\s-]*home\b|\bhome[\s-]based\b|\btele-?(?:commut|work)\w*|\bnationwide\b|\bwfh\b|\bany (?:us |u\.s\. )?(?:city|state|location)\b", " ".join(locs) + " " + title, re.I))
FEED = {}
def feed(b, h):
    """SuccessFactors job feed: <item><title>Title (Place)</title><description>…</description><link>…</link>…<g:location>City, ST, US</g:location>"""
    if "<item>" not in b[:400000] or "<g:id>" not in b[:4000000]: return
    for it in re.findall(r"(?s)<item>(.*?)</item>", b):
        g = lambda n: strip((re.search(rf"(?s)<{n}>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{n}>", it) or [0, ""])[1]) if n != "description" else (re.search(r"(?s)<description>(.*?)</description>", it) or [0, ""])[1]
        u, loc = g("link"), g("g:location"); t = g("title"); t = re.sub(r"\s*\(" + re.escape(loc) + r"\)$", "", t) if loc else t
        if u and re.search(r"(?i),\s*(US|USA|United States)\b|^(US|USA|United States)\b|remote|virtual", loc + "," + (loc and "")): FEED.setdefault(h, {})[u.strip()] = (t, loc, g("g:employer"), it)
def eff(ts, u):
    """the date to use: the page's own one, unless the job's number is clearly older (1.5 days of tolerance)"""
    a = sfdate.age(u); b = sfdate.gh_age(u)
    if not ts: return a or 0                       # no date on the page (Seagate): the SuccessFactors / Radancy / SmartRecruiters job number tells the day
    if a and ts and a + 1.5 * 86400 < ts: return a
    return b if b and ts and b + 10 * 86400 < ts else ts
MAPS = {"www.shopify.com": ["https://www.shopify.com/careers/sitemap.xml"]}   # 2026-12-29: employers whose main site lists hundreds of maps; only the careers one is read
def site(h):
    st = {"map": 0, "jobs": 0, "titles": 0, "opened": 0, "old": 0, "undated": 0, "kept": 0}; B = json.load(open(BLK)); why = "ok"
    if time.time() < float((B.get(h) or {}).get("until", 0) or 0): return h, st, "paused"
    try:
        rb = get(f"https://{h}/robots.txt", h) or ""; R = urllib.robotparser.RobotFileParser(); R.parse([l for l in rb.splitlines()]); ok = lambda u: R.can_fetch("ClaudeBot", u) and R.can_fetch("*", u) if rb else True
        gap = max(GAP, float(R.crawl_delay("*") or 0), float(R.crawl_delay("ClaudeBot") or 0)); maps = MAPS.get(h) or [m.strip() for m in re.findall(r"(?im)^\s*sitemap:\s*(\S+)", rb)] or [f"https://{h}/sitemap.xml"]; urls, todo, done = {}, maps[:4], set()
        if gap > 15: return h, st, f"asks for {gap:.0f} s between requests"
        while todo and len(done) < 14:
            m = todo.pop(0); done.add(m); time.sleep(gap); b = get(m, h) or ""; feed(b, h)
            for u in FEED.get(h, {}): urls[u] = 1
            L = [html.unescape(x) for x in re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]]+?)\s*(?:\]\]>)?\s*</loc>", b)]
            if "<sitemapindex" in b[:3000]: J = [x for x in L if re.search(r"job", x, re.I)] or L; todo += [x for x in J if x not in done]; continue
            for x in L: urls[x] = 1
            if AGAIN: LM.update((html.unescape(a.strip()), when(c)) for a, c in re.findall(r"(?s)<url>\s*<loc>([^<]+)</loc>(?:(?!</url>).)*?<lastmod>([^<]+)</lastmod>", b))
        L = []; NT = []; st["map"] = len(urls)
        for u in urls:
            f = FEED.get(h, {}).get(u); k = (f[0], f[1], True) if f else parts(u)
            st["jobs"] += bool(k)   # 2026-12-29: a site with a map but 0 job pages is a silent gap (its list is loaded another way)
            if AGAIN and k and u not in raw and PHENOM.match(u) and 0 < seen.get(u, 0) < CUT and (LM.get(u) or 9e9) >= CUT: seen.pop(u); st["again"] = st.get("again", 0) + 1
            if not k or u in raw or (u in seen and seen[u] < CUT) or (u in seen and seen[u] == 0): continue
            t, pl, us = k
            if t == "?":                                                                                                              # the address carries no title: opened only where the site has few such jobs
                if ok(u): NT.append(u)
                continue
            if us is False or not ns["ENG"].search(t) or ns["NO"].search(t) or (MODE == "leveled" and not ns["LEVEL"].search(t)) or ns["NONUS"].search(t + " " + pl) or not ok(u): continue
            if (sfdate.age(u) or 9e9) < CUT - 1.5 * 86400: seen[u] = sfdate.age(u); continue
            L.append((0 if re.search(r"\b(chief|cto|cio|vp|svp|evp|vice president|head|director)\b", t, re.I) else 1, u))
        if len(NT) <= NTMAX: L += [(2, u) for u in NT if sfdate.gh_age(u) is None or sfdate.gh_age(u) > CUT - 12 * 86400]
        st["titles"] = len(L); L = [u for _, u in sorted(L)][:CAP]
        for i, u in enumerate(L):
            if time.time() - T0 > MAXS: why = "time limit"; break
            OPEN[h] = (i, len(L)); time.sleep(gap); b = get(u, h)
            if not b: continue
            st["opened"] += 1; title, org, ts, locs, pay, jd, ap, et, rem = page(u, b, h); ts = eff(ts, u); seen[u] = ts   # SuccessFactors sites refresh the date they show
            if not ts and h in HREAD and T0 - HREAD[h][0] < 6 * 86400 and (HREAD[h][1] == "all" or MODE == "leveled"): ts = seen[u] = T0; st["first seen"] = st.get("first seen", 0) + 1   # no date anywhere, but the site was read completely a few days ago and did not list it then
            if st["opened"] == 40 and st["undated"] == 39 and not ts: why = "no dates on 40 pages: page format not understood"; break
            if not ts: st["undated"] += 1; UND[u] = dict(company=org or h, title=title or (parts(u) or ["?"])[0], url=u, apply_url=ap, locs=locs or [(parts(u) or ["", ""])[1]], jd=jd[:6000]); continue
            if ts < CUT: st["old"] += 1; continue
            st["kept"] += 1; k = parts(u); f = FEED.get(h, {}).get(u)
            if not any(locs): locs = [f[1]] if f else place(u, title)
            co = org or h.split(".")[-2].title()
            raw[u] = dict(ats=next((n for n, r in (("workday", r"myworkdayjobs"), ("oraclecloud", r"oraclecloud"), ("smartrecruiters", r"smartrecruiters"), ("greenhouse", r"greenhouse"), ("icims", r"icims")) if re.search(r, ap)), "other"), board=h, company=co, title=title or (f or k or [''])[0], url=u, apply_url=ap, ts=ts, locs=locs or [(k or ['', ''])[1]], remote=rem, wp="", emp=et, pay=pay, jd=jd[:16000])
        if why == "ok" and st["titles"] <= CAP: HNEW[h] = [T0, MODE]
    except Stop as e: why = str(e)
    except Exception as e: why = f"error {type(e).__name__}: {str(e)[:80]}"
    OPEN.pop(h, None); save(); return h, st, why
OPEN = {}; BLIND = []
# 2027-01-01: SITES_PH_AGAIN=1 opens once more the Phenom pages dated before the window although their map says they changed in it (their date came from the page template)
AGAIN = bool(os.environ.get("SITES_PH_AGAIN")); LM = {}; PHENOM = re.compile(r"^https?://[^/]+/(?:[a-z]{2}|global|[a-z]{2}-[a-z]{2})/[a-z]{2}/job/[^/]+/[^/]+", re.I)
HP = f"{OUTD}/sites_hosts_read.json"; HREAD = json.load(open(HP)) if os.path.exists(HP) else {}; HNEW = {}   # host -> [start of its last complete read, mode]
def beat():
    while True: time.sleep(60); print(f"  ... {time.strftime('%H:%M:%SZ', time.gmtime())} {len(raw)} postings kept | reading: " + ", ".join(f"{h} {a}/{b}" for h, (a, b) in sorted(OPEN.items(), key=lambda t: -t[1][1])[:9]), flush=True); save()
threading.Thread(target=beat, daemon=True).start()
with cf.ThreadPoolExecutor(int(os.environ.get('SITES_PAR') or 40)) as ex:
    for f in cf.as_completed([ex.submit(site, h) for h in HOSTS]):
        h, st, why = f.result(); print(f"{time.strftime('%H:%M:%SZ', time.gmtime())} {h}: {why} | {st}", flush=True); BLIND += [h] if why == "ok" and not st["jobs"] else []
print(f"sites whose map holds no job pages ({len(BLIND)}; their lists load another way, see mcloud.py, avature.py, oracle.py, e8map.py): " + " ".join(sorted(BLIND)))
W = r"(?i)(?:posted (?:date|on)|date posted|posting date|opening date)\s*:?\s*(\d{4}-\d\d-\d\d|[A-Z][a-z]+ \d{1,2},? \d{4}|\d{1,2}/\d{1,2}/\d{4}|\d{1,2}-[A-Z][a-z]{2}-\d{4})"
for u, x in raw.items():   # a first-posted date written in the text wins over the page's own (refreshed) date
    m = re.search(W, x["jd"]); t = when(m.group(1).replace("-", " ") if re.match(r"\d{1,2}-", m.group(1)) else m.group(1)) if m else 0; x["ts"] = min(eff(x["ts"], u), t or 9e9); seen[u] = x["ts"]
RD = sfdate.redated([u for u, x in raw.items() if x["ts"] >= CUT], seen)
for u, t in RD.items(): raw[u]["ts"] = t; raw[u]["redated"] = 1
HC = {}
for u, t in seen.items():
    if t: a = HC.setdefault(urlsplit(u).netloc, [0, 0]); a[0] += 1; a[1] += t >= CUT
FR = sorted(h for h, (n, f) in HC.items() if n >= 8 and f > n * 0.5 and h in HOSTS); print("sites that refresh most of their dates (check the job number before listing a role): " + (", ".join(f"{h} {HC[h][1]}/{HC[h][0]}" for h in FR) or "none"))
print(f"re-posted old requisitions left out: {len(RD)} | " + "; ".join(f"{raw[u]['company'][:18]}: {raw[u]['title'][:40]}" for u in list(RD)[:12]))
with open(HP + ".lock", "w") as lk:   # several runs may be going at once
    import fcntl; fcntl.flock(lk, fcntl.LOCK_EX); o = json.load(open(HP)) if os.path.exists(HP) else {}; o.update(HNEW); json.dump(o, open(HP + ".tmp", "w")); os.replace(HP + ".tmp", HP)
save(); print(f"sites {tag}: {len(raw)} postings of the last {DAYS:g} days from {len(HOSTS)} hosts")
r = subprocess.run([sys.executable, "harvest.py", f"sites_{tag}", str(int(DAYS)), "all"], cwd=HERE, env={"HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000", "HARVEST_ALL": "1", **os.environ, "HARVEST_FROM": rp, "GATES_NO_CAP": "1"}, capture_output=True, text=True, timeout=400); print((r.stdout + r.stderr)[-3000:])
