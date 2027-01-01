"""Company / role gates for every sweep, queue and applicant file (rebuilt 2026-11-28 after the container reset).

allow(company, title) -> (ok, reason). A row passes only if the company is not on the never-apply list, the
applicant is not interviewing there, the company never rejected the applicant, and the company is still under the
3-roles cap: applied (ledger) + queued / listed (queued.json) roles stay under 3, the new role is not the same role
as one already applied to or queued, and its level bucket is not used yet at that company.
Sources (all in the repository, no personal data): ../applied_gmail.json (Gmail ledger), ../interviewing.json,
NEVER_APPLY in ../tools/apply.py, and queued.json here (rows listed in the files or bot queues)."""
import functools, json, os, re, time

HERE = os.path.dirname(os.path.abspath(__file__))
JS = os.path.dirname(HERE)
CAP = 3
LIMIT_PER_COMPANY = int(os.environ.get("GATES_LIMIT", "2"))   # 2026-12-24 01:17Z applicant: "Do not keep applying to same companies over and over again.
# These are new jobs" -> at most 2 roles per company (applied + listed, all time); was 10 since 2026-12-19. Companies never applied to come first.
# 2026-12-28: a listed role counts toward that limit only while it can still reach the applicant: posted (date in its note, else the day the row was added) within
# LISTED_DAYS (9; the applicant's files show 8 days), or on the newest auto page. 1,313 of the 1,487 listed, never-applied rows were weeks old and on no list any more,
# yet they blocked fresh roles at their companies. Applications always count, all time: a company still never gets more than LIMIT_PER_COMPANY of them.
LISTED_DAYS = float(os.environ.get("GATES_LISTED_DAYS") or 9); _LISTED = {}
def still_listed(x):
    if not (x.get("added") or x.get("note")): return True   # a role the calling sweep kept in this run, or an old hand-made queue entry
    k = x.get("id") or (x.get("company"), x.get("title"), x.get("url"))
    if k in _LISTED: return _LISTED[k]
    import glob, time as _t, rows as _R
    if "page" not in _LISTED:
        pg = sorted(glob.glob(os.path.join(_R.SC, "clickrun_queue_*.json")), key=os.path.getmtime)[-1:]
        try: _LISTED["page"] = {(key(y.get("company")), (y.get("title") or "").strip().lower()) for y in json.load(open(pg[0]))} if pg else set()
        except Exception: _LISTED["page"] = set()
    n = x.get("note") or ""; d = next((m.group(1) for m in (re.search(rx, n) for rx, _ in _R._POSTED) if m), None) or (x.get("added") or "")[:10]
    if len(d) == 7: d += "-01"
    _LISTED[k] = not d or d >= _t.strftime("%Y-%m-%d", _t.gmtime(_t.time() - LISTED_DAYS * 86400)) or (key(x.get("company")), (x.get("title") or "").strip().lower()) in _LISTED["page"]
    return _LISTED[k]
QUEUED = os.path.join(HERE, "queued.json")
NO_LIMIT = {"nvidia", "openai", "anthropic", "xai", "meta"}   # applicant 2026-11-22: frontier labs / NVIDIA have no cap (frontier labs: finance roles only)

_SUFFIX = re.compile(r"\b(incorporated|inc|llc|corporation|corp|ltd|limited|technologies|technology|labs|hq|group|holdings|co|company|ai|io|com|job ?board|careers)\b")   # 2026-12-03: "Rubrik Job Board" (a Greenhouse company name) is Rubrik
@functools.lru_cache(maxsize=200000)   # 2026-12-28: pure functions, called ~40,000 times per allow()
def norm(s):
    import urllib.parse, unicodedata   # 2026-12-01: board slugs arrive URL-encoded ("Grindr%20LLC"); decode before comparing
    # 2026-12-03: fold accents before dropping non-ASCII ("ŌURA" is Oura, "Schrödinger" is Schrodinger); it used to become "ura"
    s = unicodedata.normalize("NFKD", urllib.parse.unquote(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())
ALIAS = {"teera": "alembic", "particleresearch": "cronos", "particleresearchlimited": "cronos", "cronoslabs": "cronos", "td": "tdbank", "tdsecurities": "tdbank", "cignahealthcare": "cigna", "evernorth": "cigna", "evernorthhealthservices": "cigna", "obsidiansecurityus": "obsidiansecurity", "carefirstbluecrossblueshield": "carefirst", "bjakcareer":"bjak","stepmobile": "step", "iawmqy": "dell", "iaziqy": "uber", "walmartinternal": "walmart", "akash": "overclock", "akashnetwork": "overclock", "ovrclk": "overclock", "vasona": "hiringcafe", "stytch": "twilio", "signalsciences": "fastly", "citymapper": "via", "viatransportation": "via", "nationalbasketballassociation": "nba", "coupanginternal": "coupang", "magnitudesoftware": "insightsoftware", "ourahealth": "oura", "headwayco": "headway", "workosashby": "workos", "calmcom": "calm", "castlighthealth": "castlight", "veho": "vehotech", "atomspage": "atoms", "conveoai": "conveo", "oscar": "oscarhealth", "openloop": "openloophealth", "antora": "antoraenergy", "abcfitness": "abcfitnesssolutions", "firstcitizens": "firstcitizensbank", "cerebrassystems": "cerebras", "wellsfargobank": "wellsfargo", "spotifyusa": "spotify", "guidewiresoftware": "guidewire", "disneycareers": "disney", "synchronyfinancial": "synchrony", "coupasoftware": "coupa", "truistbank": "truist", "brownbrowninsurance": "brownbrown", "nttdataamericas": "nttdata", "tilthq": "tilt", "dtcccandidateexperience": "dtcc", "dtcccandidateexperiencesite": "dtcc", "thedepositorytrustclearingdtcc": "dtcc",   # 2026-12-28: the same employer under another name (Kariaa, Built In)
         "inworld": "inworldai", "duckcreek": "duckcreektechnologies", "triumpharcade": "triumph", "triumphlabs": "triumph", "amigo": "concurrence", "amigoai": "concurrence", "fidelityinformationservices": "fis", "progleasing": "progressiveleasing", "intuitivesurgical": "intuitive", "sapcareers": "sap", "fisglobal": "fis", "marsh": "marshmclennan", "pncbank": "pnc", "pncfinancialservices": "pnc", "nbpnbaproperties": "nba", "nbanba": "nba", "bscbasketballservices": "nba", "disneyworldwideservices": "disney", "disneyentertainmentoperations": "disney", "waltdisneyattractionstechnology": "disney", "lucasfilmentcoltdllcpayrollsvc": "disney", "lucasfilm": "disney", "pixar": "disney", "newyorklifeinsurance": "newyorklife", "fin": "intercom", "aledadepbc": "aledade", "disneyentertainmentsport": "disney", "disneyentertainmentsports": "disney", "waltdisneypictures": "disney", "disneyparks": "disney", "waltdisneyparksandresorts": "disney", "alamedapayroll": "disney", "johnsonjohnsonservices": "johnsonjohnson", "thecignagroup": "cigna", "royalbankofcanada": "rbc", "rbccapitalmarkets": "rbc", "nscnbaservicescorp": "nba", "nbenbaentertainment": "nba", "wexwexus": "wexinc", "abbottlaboratories": "abbott", "mmccorporate": "marshmclennan", "veevasystems": "veeva", "citigroup": "citi", "citibank": "citi",   # 2026-12-22 (builtin lane): Built In lists Citi roles under both names
         "clearwateranalyticscwan": "clearwateranalytics", "cwan": "clearwateranalytics",   # 2026-12-23 (dice lane): the ledger holds Clearwater under two names
         # 2026-12-24: job-board slugs whose company sits in the ledger under the plain name (harvest.py gates Ashby / Lever /
         # Greenhouse rows by board slug): only pairs checked by hand against the ledger names (StubHub = interviewing, Fanatics = never)
         "hightouchinc": "hightouch", "biorenderinc": "biorender", "payzeninc": "payzen", "jitxinc": "jitx", "machinifyinc": "machinify", "ocrolusinc": "ocrolus", "leolabsinc": "leolabs", "tenableinc": "tenable", "soloioinc": "soloio", "arianetworksinc": "arianetworks", "arkestroinc": "arkestro", "atomicindustriesinc": "atomicindustries", "envoyglobalinc": "envoyglobal", "gatikaiinc": "gatikai", "ngrokinc": "ngrok", "stubhubinc": "stubhub", "fanaticsinc": "fanatics", "khealthcareers": "khealth", "skildaicareers": "skildai", "zyngacareers": "zynga", "wurljobs": "wurl", "yipitdatajobs": "yipitdata", "stuutai": "stuut", "farosai": "faros", "fastinoai": "fastino", "collinearai": "collinear", "keycardlabs": "keycard", "higgsfieldai": "higgsfield", "reflectionai": "reflection", "futurefitai": "futurefit", "jasperai": "jasper", "mistralai": "mistral", "linqapp": "linq", "allarahealth": "allara", "istaridigitalai": "istaridigital", "aptoslabs": "aptos", "cleerlyhealth": "cleerly", "gongio": "gong", "akidolabs": "akido", "sonyinteractiveentertainmentglobal": "sonyinteractiveentertainment", "nttdatausa": "nttdata", "palmettocleantech": "palmettoclean", "assuredhealth": "assured", "regalai": "regal", "flowgenlabs": "flowgen",
         "ironcladhq": "ironclad",   # 2026-12-24 (LinkedIn resolver): harvest gates Ashby rows by the board slug "ironcladhq"; the ledger has "Ironclad"
         "walmartdataventures": "walmart",   # 2026-12-24 (LinkedIn li1224a): a Walmart business unit, same company for the limit
         "wk": "wolterskluwer", "otterai": "otter",   # 2026-12-24: record_bot stored two Wolters Kluwer Workday submissions under the tenant name "wk", and Otter.ai sits under two keys
         "harnessinc": "harness", "zipcolimited": "zipco",   # 2026-12-25 (vc lane): Harness's Greenhouse slug counted 0 prior against the ledger's 2; Zip Co Limited sits under two ledger keys (zipco, zipcolimited); the former "zip" entry (a Zip Co application) moved into zipco, so Zip (procurement) no longer inherits it
         "bnymellon": "bny", "disneyentertainment": "disney", "waltdisney": "disney", "thewaltdisneycompany": "disney",   # 2026-12-28 (Teal / JobTarget name the company this way)
         "splunk": "cisco",   # 2026-12-24 (dicejv lane): Splunk is part of Cisco - one company for the 2-per-company limit
         "ign": "ziffdavis", "ookla": "ziffdavis", "humblebundle": "ziffdavis", "retailmenot": "ziffdavis", "ziffdavisshopping": "ziffdavis",   # 2026-12-24: Ziff Davis brands share one Jobvite company
         "thomsonreutersus": "thomsonreuters",   # 2026-12-22 (dice lane): Dice names the company "Thomson Reuters U.S. Inc."
         "kaon": "echoneurotechnologies",   # 2026-12-09: the Greenhouse board "echo" now names the company Kaon (Echo Neurotechnologies)
         "travere": "traveretherapeutics",   # 2026-12-26: the Workday tenant name
         "slashslash": "slash", "nicesystems": "nice", "niceltd": "nice", "hpdevelopmentlp": "hp", "hpinc": "hp",   # 2026-12-08: Dice company names (dice lane)
         "amazonwebservicesaws": "amazon", "amazonwebservices": "amazon", "aws": "amazon", "amazonscience": "amazon",
         "metaplatforms": "meta", "googledeepmind": "google", "alphabet": "google",
         "sapitbusinesssysteme": "sap", "sapitbusinesssystems": "sap",
         "chimefinancial": "chime",
         "cashapp": "block", "blockcashapp": "block", "squareinc": "block", "blockinc": "block",
         "veeamsoftware": "veeam",
         "unitymicroelectronicsinc": "unity", "unitymicroelectronics": "unity",   # 2026-12-16: Dice names Unity Technologies "Unity Microelectronics Inc." (dice lane)
         "unitytechnologies": "unity",
         "kobie": "kobiemarketing", "beyondtrustsoftware": "beyondtrust",
         "snapchat": "snap", "wex": "wexinc", "empowerannuityinsurancecompanyofamerica": "empower",
         "fordmotor": "ford",
         "allstateinsurance": "allstate", "kiralearning": "kira",   # 2026-12-12 dice lane: Dice's "Allstate Insurance Company" missed the ledger's Allstate entry (a same-role rejection)
         "rulahealth": "rula",   # 2026-12-09 dice lane: Dice lists Rula as "Rula Health"; its Ashby rows are keyed rula (a listed MarTech role came back as new)
         "everpureformerlypurestorage": "everpure", "purestorage": "everpure",
         "walmartglobaltech": "walmart", "openaideploymentcompany": "openai", "franklintempletoninvestments": "franklintempleton", "franklintempletoncompanies": "franklintempleton",   # 2026-12-20 (dice lane): Dice's "Franklin Templeton Investments" passed the gate as new although rows.json lists its AI Solutions Director under "Franklin Templeton"
         "embeddingvc": "openart",   # 2026-12-18 (ashfresh lane): the embedding-vc Ashby board hosts OpenArt's postings
         "root": "rootinsurance",   # 2026-12-18 (dice lane): "Root Inc." / "Root" is Root Insurance (reviewed and applied under that name)
         "relish": "eftsure",   # 2026-12-28: Eftsure's Teamtailor posting names the employer "Relish"
         "applied": "appliedintuition"}   # company-name variants of one employer (2026-12-04: Cash App roles are Block's; the ledger keys them under block; 2026-12-05: the ledger keys Kobie as Kobie Marketing)
# 2026-12-29: more name pairs live in a private file (they come from the applications log, so they stay out of the repository)
def _private_alias():
    try: return json.load(open(os.path.join(os.environ.get("JOBS_DIR") or PRIVATE_DIR, "alias_private.json")))
    except Exception: return {}
PRIVATE_DIR = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/f"
ALIAS.update({k: v for k, v in _private_alias().items() if k not in ALIAS})
_COUNTRY = re.compile(r"[\s,]+(usa|u\.s\.a\.?)\s*$")   # 2026-12-01: "DoorDash USA" (a Greenhouse company name) is DoorDash
@functools.lru_cache(maxsize=200000)   # 2026-12-28: pure functions, called ~40,000 times per allow()
def key(s):
    import urllib.parse
    s = urllib.parse.unquote(s or "")
    k = norm(_COUNTRY.sub("", _SUFFIX.sub(" ", (s or "").lower()).strip())) or norm(s)
    return ALIAS.get(k, ALIAS.get(norm(s), k))

def _load_ledger():
    d = json.load(open(os.path.join(JS, "applied_gmail.json")))["companies"]
    idx, rej = {}, set()
    for k, v in d.items():
        names = {k, v.get("name") or "", v.get("company") or ""} | set(v.get("aliases") or [])
        rejected = bool(v.get("rejected")) or "rejected" in str(v.get("status") or "").lower()
        for n in names:
            for f in (norm, key):
                if f(n):
                    idx.setdefault(f(n), []).append(v)
                    if rejected: rej.add(f(n))
    return idx, rej
LEDGER, REJECTED = _load_ledger()

def _load_iv():
    try: d = json.load(open(os.path.join(JS, "interviewing.json")))
    except Exception: return set()
    # 2026-12-29: a process that has ended no longer blocks the employer's other roles (applicant 2026-12-03: "Do not apply to companies that rejected me for
    # same role. Other roles fine"); which ones ended is kept in the private file interviews_ended.json {company: date}. The same-role and per-company rules still apply.
    try: over = set(json.load(open(os.path.join(os.environ.get("JOBS_DIR") or PRIVATE_DIR, "interviews_ended.json"))))
    except Exception: over = set()
    return {f(n) for e in d.get("companies", []) if e.get("company") not in over for n in [e.get("company")] + list(e.get("aliases") or []) for f in (norm, key) if n and f(n)}
INTERVIEWING = _load_iv()
def talked(company):
    """An interview process ran or runs with this employer (interviewing.json, also the ones that have ended): "have you interviewed here before?" is then the applicant's to answer."""
    global _TALKED
    if _TALKED is None:
        try: _TALKED = {f(n) for e in json.load(open(os.path.join(JS, "interviewing.json"))).get("companies", []) for n in [e.get("company")] + list(e.get("aliases") or []) for f in (norm, key) if n and f(n)}
        except Exception: _TALKED = set()
    return bool(company) and (norm(company) in _TALKED or key(company) in _TALKED)
_TALKED = None
def facts(company, title="", again=False):
    """What the run pages tell the filler about one job, so that "have you applied / interviewed here before?" gets a true answer: p = earlier titles, pd = day of the latest application,
    iv = an interview process ran there, s = this same role was applied to before."""
    x = prior(company); p = [t for t in x["roles"] if not _NOT_A_ROLE.search(t)] or (["another role"] if x["count"] else [])
    d = {"p": [t[:70] for t in p[-3:]]}
    if p and x["last"]: d["pd"] = x["last"][:10]
    if talked(company): d["iv"] = True
    if again or (title and any(same_role(title, t) for t in p)): d["s"] = True
    return d

def _never():
    src = open(os.path.join(JS, "tools", "apply.py")).read()
    m = re.search(r'^NEVER_APPLY=re\.compile\((r"(?:[^"\\]|\\.)*")', src, re.M)   # the line ends with a comment, so match only the literal
    if not m: raise SystemExit("gates: NEVER_APPLY not found in tools/apply.py")
    import ast
    return re.compile(ast.literal_eval(m.group(1)), re.I)
NEVER = _never()
EXTRA_NEVER = re.compile(r"global settlement|morgan stanley|apaca|alpaca|anchorage digital|anchorage labs|anchoragedigital|^anchorage\s|/anchorage(digital)?[/?]|jp ?morgan|j\.\s?p\.\s?morgan|jpmorganchase|\bjpmc\b|\bchase bank\b|\bjpmorgan chase\b", re.I)   # applicant 2026-11-25; JPMorgan Chase / JPMC: applicant 2026-12-23 ("Do not apply to JPMC"); alpaca: applicant 2026-12-16 ("No Alpaca Role, Please block them"); anchorage: applicant 2026-12-16 ("Leave Anchorage Digital, Morgan Stanley, Ripple")
UNPAID = re.compile(r"\btravoom\b|\boleole\b", re.I)   # salary deferred until the company is funded (2026-11-28)
APP_LIMIT = re.compile(r"\brobinhood\b|\bsmithrx\b|^bill(?:\.com| holdings)?\b|\bbill\.com/job|\bdropbox\b|^flex\b(?!\s*(ltd|limited|\.))|getflex" + (r"|\bupstart\b" if time.time() < 1802736000 else "") + (r"|\bcheckr\b|\bnextdoor\b" if time.time() < 1799107200 else ""), re.I)   # 2026-12-19: Upstart caps candidates at 3 applications per 60 days (RULES 2026-12-17): blocked until 2027-02-15
# 2026-12-23: Nextdoor (max 3 submissions per rolling 30 days; its 12-23 email refused Senior Software Engineer - Search Ads of 12-22):
#   blocked until 2027-01-05 with Checkr.
# 2026-12-23: Checkr (max 3 roles per 30 days; its 12-23 email closed the latest application, most likely Staff PM, Client Activation
#   & Onboarding of 12-22, as over the limit): blocked until 2027-01-05, when the 12-03 and 12-04 applications have left the window.
# 2026-12-14: Dropbox (max 3 applications per 30 days; its email declined Principal PM, Tigris Agent Cloud as over the limit).
#   Remove dropbox from APP_LIMIT after 2027-01-02, when the oldest December application leaves Dropbox's 30-day window.
# 2026-12-14: Flex (getflex.com; rent payments): max applications per role (50 days) / per company (90 days); its email declined
#   Lead Product Manager, Risk (applied 2026-12-13). Applications to Flex since 2026-12-05; remove after 2027-03-06. Not Flex Ltd.   # 2026-12-03: Robinhood declined an application as over its per-candidate application limit; 2026-12-04: SmithRx (max 4 applications per 30 days, 6-month wait per position; drop it from here after 2027-01-03); 2026-12-11: BILL limits engineering applications to 3 per 90 days and the applicant reached it (BILL email 8:00 AM PT) - drop BILL from here after 2027-03-11

ROWS = os.path.join(HERE, "rows.json"); _QC = {}
def queued():
    """Rows listed or waiting: queued.json plus the file rows in rows.json (rows.py), one entry per company + title."""
    st = tuple(os.stat(f).st_mtime_ns if os.path.exists(f) else 0 for f in (QUEUED, ROWS))   # 2026-12-28: read the files again only when they changed (allow() calls this every time)
    if _QC.get("st") == st: return list(_QC["v"])
    q = []
    for f in (QUEUED, ROWS):
        try: q += json.load(open(f))
        except Exception: pass
    seen, out = set(), []
    for x in q:
        k = (key(x.get("company")), (x.get("title") or "").strip().lower())
        if k not in seen: seen.add(k); out.append(x)
    _QC.update(st=st, v=out)
    return list(out)

def add_queued(company, title, url, note=""):
    q = queued(); q.append({"company": company, "title": title, "url": url, "note": note}); json.dump(q, open(QUEUED, "w"), indent=0)

TOP = re.compile(r"(?i)\b(chief|cto|cio|cdo|caio|cpo|vp|svp|evp|vice president|head of|(senior |sr\.? |executive |managing )?director)\b")
LEVELS = [("exec", r"\b(chief|cto|cio|cdo|caio|vp|svp|evp|vice president|head of|president)\b"),
          ("director", r"\b(director|sr\.? director|senior director)\b"),
          ("manager", r"\b(manager|mgr|management|engineering lead|team lead|tech lead manager)\b"),   # 2026-12-10: "Mgr," titles (NetApp)
          ("staff", r"\b(staff|principal|distinguished|fellow|architect)\b"),
          ("senior", r"\b(senior|sr\.?|lead)\b")]
def level(title):
    t = (title or "").lower()
    for name, rx in LEVELS:
        if re.search(rx, t): return name
    return "other"

_ABBR = {"ml": ("machine", "learning"), "mle": ("machine", "learning", "engineer"), "swe": ("software", "engineer"), "sr": ("senior",),
         "pm": ("product", "manager"), "vp": ("vice", "president"), "svp": ("senior", "vice", "president"), "evp": ("executive", "vice", "president"),
         "mgr": ("manager",), "dir": ("director",), "eng": ("engineering",), "sde": ("software", "development", "engineer")}   # 2026-12-18 (alerts lane: Indeed "Staff ML Software Engineer" vs "Staff Machine Learning Engineer")
def _words(t):
    t = re.sub(r"\([^()]*\$[^()]*\)", " ", t or "")   # 2026-12-21 (dice lane): a pay decoration stored with a verdict ("... (NY, $179-243K)") hid it from the plain title
    w = re.findall(r"[a-z0-9]+", re.sub(r"^\s*\d{4}-\d{2}(?:-\d{2})?\s+", "", t.lower()))   # 2026-12-04: a leading date ("2026-11 Senior/Staff ...", Vectara) is ignored
    out = set()
    for x in w: out.update(_ABBR.get(x, (x,)))   # common abbreviations count as their words
    return out - {"the", "of", "and", "for", "a", "an", "to", "in", "remote", "us", "usa", "-"}
def same_role(a, b):
    wa, wb = _words(a), _words(b)
    return bool(wa and wb) and (wa == wb or len(wa & wb) / max(1, len(wa | wb)) >= 0.8)

def prior(company):
    hits, seen = [], set()
    for f in (norm, key):   # one ledger entry is indexed under several name variants: count it once
        for v in LEDGER.get(f(company), []):
            if id(v) not in seen: seen.add(id(v)); hits.append(v)
    roles = list(dict.fromkeys(r for v in hits for r in (v.get("roles") or [])))
    # 2026-12-03: a rejection can name its role only in the status / note text ("rejected 2026-10-03 (Head of Data Platform
    # & AI): ..."), with an empty roles list (Octave) - those roles count as applied, and as rejected roles
    rej = list(dict.fromkeys(m.strip() for v in hits for t in (str(v.get("status") or ""), str(v.get("note") or ""))
                             for m in re.findall(r"rejected[^()]{0,40}\(((?:[^()]|\([^()]*\)){3,160})\)", t, re.I)))
    rej = [r for x in rej for r in re.split(r";\s*", x) if r and not re.search(r"role not stated|unknown|not stated|do not re-?apply|never apply|re-?apply", r, re.I)]
    roles = list(dict.fromkeys(roles + rej))
    # 2026-12-28: an entry's own count can lag behind its role list, and one employer can sit under two names (insightsoftware /
    # Magnitude Software), so the number of clearly different roles counts as well.
    unnamed = any(re.search(r"reject", f"{v.get('status') or ''} {v.get('note') or ''}", re.I) and not v.get("rejected_roles") and not rej
                  and int(v.get("count") or 0) > len(v.get("roles") or []) for v in hits)
    # 2026-12-29: one employer can be filed under two names; an entry without a role name is an application of its own unless
    # another entry has a date within two days of it.
    extra, days = 0, [_day(d) for v in hits if v.get("roles") for d in (v.get("dates") or [])]
    if len(hits) > 1:
        for v in hits:
            if v.get("roles") or not int(v.get("count") or 0): continue
            for d in sorted({_day(d) for d in (v.get("dates") or [])} - {None}):
                if not any(o and abs(o - d) <= 2 for o in days): extra += 1; days.append(d)
    return {"entries": len(hits), "last": max([str(d) for v in hits for d in (v.get("dates") or []) if _day(d)] or [""]), "roles": roles, "rejected_roles": rej, "unnamed_rejection": unnamed,
            "count": max([v.get("count") or 0 for v in hits] + [_distinct(tuple(roles)) + extra])}

def _day(d):
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", str(d or ""))
    if not m: return None
    import datetime
    try: return datetime.date(*map(int, m.groups())).toordinal()
    except ValueError: return None

_NOT_A_ROLE = re.compile(r"(?i)recorded|filled|e-?mail|rejection|candidates?\b|recruiter|interview process|moved forward|\bworkday\b|^\s*$")
@functools.lru_cache(maxsize=20000)
def _distinct(roles):
    out = []
    for r in roles:
        w = _words(r)
        if not w or _NOT_A_ROLE.search(r): continue
        if not any(w <= o or o <= w or same_role(r, q) for o, q in out): out.append((w, r))
    return len(out)

_LEGAL = re.compile(r"(?i)[\s,]+(inc|llc|ltd|corp|corporation|co|company|technologies|technology|group|holdings?|plc|gmbh|s\.?a)\.?$")
@functools.lru_cache(maxsize=200000)   # 2026-12-28: pure functions, called ~40,000 times per allow()
def name_variants(company):
    """2026-12-14: Built In / Dice list some employers under combined or decorated names ("tastytrade/ tastylive/ tastyfx/
    tastycrypto", "Acme, Inc. (Acme Health)"), which hid roles the applicant had already applied to (ledger key "tastytrade").
    Returns the name itself plus each part split on / | , ( ) and " - ", with legal suffixes trimmed."""
    co = (company or "").strip(); out = []
    # later on 2026-12-14: also " + " (merged companies: "Coursera + Udemy" -> "Coursera"), a trailing domain
    # ("Aircall.io" -> "Aircall") and a trailing " AI" ("Unconventional AI" -> "Unconventional"); each hid an applied role.
    for v in [co] + [q.strip() for q in re.split(r"[/|,()]| - | \u2013 | \+ ", co)]:
        b = _LEGAL.sub("", v).strip(" ,.-")   # 2026-12-28: this pattern was also called _SUFFIX, which silently weakened key() ("Aptos Labs" was no longer "Aptos")
        for w in (v, b, re.sub(r"(?i)\.(io|com|ai|co|net|org|app|dev|so|xyz|tech)$", "", b), re.sub(r"(?i)\s+ai$", "", b)):
            w = w.strip(" ,.-")
            if re.fullmatch(r"(?i)(inc|llc|ltd|corp|corporation|co|company|plc|gmbh|s\.?a)", w): continue   # a bare legal suffix
            if len(w) >= 3 and w not in out: out.append(w)
    return out

def applied_any(company, title):
    """same role already applied under any name variant (the title must match too, so a short part cannot mismatch a role)"""
    return any(same_role(title, r) for v in name_variants(company) for r in prior(v)["roles"])

_SLUGRX = re.compile(r"(?:jobs\.ashbyhq\.com|jobs\.lever\.co|(?:job-)?boards\.greenhouse\.io)/([A-Za-z0-9%._-]+)", re.I)
def slug_of(u):
    m = _SLUGRX.search(u or "")
    return m.group(1).lower() if m and m.group(1).lower() not in ("embed", "v1") else ""
VARIANTS_OF = set()   # set by allow(): normalized name variants of the company being gated
def same_company(x, k1, k2, slug="", variants=None):   # 2026-12-15 (vc lane): callers outside allow() pass their own variants
    """x (a queued / listed row) is the company (norm k1 / key k2) by name, alias, or the ATS board slug in its URL."""
    if any(n and (key(n) == k2 or norm(n) == k1) for n in [x.get("company")] + list(x.get("aliases") or [])): return True
    V = VARIANTS_OF if variants is None else variants
    if V and any(n and ({norm(v) for v in name_variants(n)} & V) for n in [x.get("company")] + list(x.get("aliases") or [])): return True   # 2026-12-15 (lane reports): "Tempus" vs a row listed as "Tempus AI", "Felix" vs "Felix (Félix Pago)"
    s = slug_of(x.get("url")) or slug_of(x.get("apply_url"))
    return bool(s) and (s == slug or norm(s) in (k1, k2))

# 2026-12-12 (Dice lane report): a posting URL is compared without tracking parameters but WITH the query parameters that
# identify the job, so explore.jobs.netflix.net/careers/job?pid=... links (and ?gh_jid= / ?jobId= ones) are not all one posting.
_JOBQ = re.compile(r"(?:^|&)((?:pid|gh_jid|gem_jid|ashby_jid|lever_jid|jobid|job_id|jid|jk|token|reqid|req_id|requisitionid|opportunityid|id)=[^&#]+)", re.I)   # 2026-12-29: + token (Greenhouse embed/job_app?for=<board>&token=<job>: every such link was one posting); 2026-12-17: + opportunityid (UKG UltiPro boards keep every job at one path); 2026-12-21: + ashby_jid / lever_jid (company sites that embed Ashby or Lever keep every job at one path, e.g. candex.com/site/careers?ashby_jid=...)
def _ukey(u, strip_app=False):
    base, _, q = (u or "").strip().partition("?")
    base = base.rstrip("/").lower()
    if strip_app: base = base.removesuffix("/application")
    keep = "&".join(sorted(m.group(1).lower() for m in _JOBQ.finditer(q)))
    return base + ("?" + keep if keep else "")

# Applicant 2026-12-18 ~10:10 PM PT: "If VP level salary is listed less than 250,000$ do not apply. VP level in investment bank
# means that you are a senior developer." A VP-titled role (VP / SVP / EVP / AVP / Vice President) whose stated maximum pay is
# under $250K is out; a bank VP is an individual-contributor (senior developer) title, never leadership (NY_LEAD already
# excludes a bank's plain VP / AVP).
VP_TITLE = re.compile(r"(?i)\b(vp|svp|evp|avp|vice[- ]president)\b")
VP_PAY_FLOOR = 250000
def vp_pay_low(title, pay_max):
    """True when a VP-titled role lists a maximum pay under $250K (unstated pay passes)."""
    try: pm = float(pay_max) if pay_max not in (None, "") else None
    except (TypeError, ValueError): pm = None
    return bool(pm and pm >= 1000 and pm < VP_PAY_FLOOR and VP_TITLE.search(title or ""))


# 2026-12-23 ~07:25Z applicant: "Do not apply to JPMC, ONSITE Roles in NJ. If they are saying strictly onsite for an executive
# role do not apply. Especially salary less than 400K for FULLY ONSITE ROLES in NY/NJ." -> onsite_out() (harvest.py loop,
# rows_ingest.py and the row re-screen call it): New Jersey on-site roles are out; New York / New Jersey fully on-site roles need a
# stated pay max of $400K or more (unstated pay is out); executive titles whose posting says strictly / fully on-site or on site 5
# days a week are out anywhere. A role that also lists the Bay Area or remote as an option is not NY/NJ on-site.
NYNJ_RX = re.compile(r"new york|\bnyc\b|brooklyn|manhattan|long island city|\bqueens\b|\bbronx\b|staten island|new jersey|jersey city|hoboken|newark|princeton|iselin|parsippany|weehawken|secaucus|morristown|whippany|piscataway|holmdel|basking ridge|berkeley heights|rutherford|(?-i:, ?NJ\b)|(?-i:\bNY\b)", re.I)
NJ_RX = re.compile(r"new jersey|jersey city|hoboken|newark|princeton|iselin|parsippany|weehawken|secaucus|morristown|whippany|piscataway|holmdel|basking ridge|berkeley heights|rutherford|(?-i:, ?NJ\b)", re.I)
NY_ONLY_RX = re.compile(r"new york|\bnyc\b|brooklyn|manhattan|long island city|\bqueens\b|\bbronx\b|staten island|(?-i:, ?NY\b)", re.I)
BAY_OPT_RX = re.compile(r"san francisco|\bsf\b|bay area|silicon valley|palo alto|mountain view|sunnyvale|santa clara|menlo park|redwood city|cupertino|milpitas|foster city|burlingame|emeryville|san mateo|los gatos|los altos|walnut creek|pleasanton|livermore|san jose|oakland|berkeley, ?ca|south san francisco|san ramon|san leandro|castro valley|redwood shores|daly city|san bruno|millbrae|moffett field|half moon bay|mill valley|sausalito|corte madera|el cerrito|portola valley|alviso|petaluma|\borinda\b|\b(?:alameda|danville|concord|lafayette|moraga|richmond|albany|martinez|pittsburg|antioch|brisbane|belmont|stanford|saratoga|pacifica|novato|larkspur|tiburon|benicia|vallejo|woodside|hercules)(?:\s+\d{5})?\s*,?\s*(?:ca\b|california)|\b(?:ca|california)\b[\s,.|\u2013-]{1,4}(?:alameda|danville|concord|lafayette|moraga|richmond|albany|martinez|pittsburg|antioch|brisbane|belmont|stanford|saratoga|pacifica|novato|larkspur|tiburon|benicia|vallejo|woodside|hercules|dublin|newark)\b(?!\s*,\s*(?!ca\b|california)[a-z])", re.I)
EXEC_TITLE = re.compile(r"\b(chief|cto|cio|ciso|cpo|coo|head of|director|senior vice president|svp|evp|executive vice president|managing director|executive director|general manager)\b|\b(vp|vice president)\b", re.I)
ONSITE_WP = re.compile(r"^\s*(on[- ]?site|onsite|in[- ]?office|in[- ]person|office)\s*$", re.I)
STRICT_ONSITE_TXT = re.compile(r"\bstrictly\s+(?:an?\s+)?(?:on[- ]?site|in[- ]office|in[- ]person)|\b(?:fully|100\s?%|completely|entirely|exclusively)\s+(?:on[- ]?site|in[- ]office|in[- ]person|office[- ]based)\b|\b(?:on[- ]?site|in[- ]office|in[- ]person)[- ]only\b|\bno remote (?:work|option)|\b(?:5|five)\s*(?:full\s*)?days?\s*(?:a|per|each)\s*week\s*(?:in|at|on)[- ]?(?:the |our )?(?:office|site|onsite|on-site|location|hq|headquarters)|\b(?:in[- ]office|on[- ]?site|in[- ]person)\s*(?:,\s*)?(?:5|five)\s*days?\s*(?:a|per|each)\s*week|\bmonday\s*(?:through|to|-|\u2013)\s*friday\b[^.]{0,40}\b(?:office|on[- ]?site|in[- ]person)", re.I)
ONSITE_TXT = re.compile(r"\b(?:this|the) (?:role|position|job) is (?:an? )?(?:on[- ]?site|in[- ]office|in[- ]person)\b|\b(?:on[- ]?site|in[- ]office|in[- ]person) (?:role|position)\b|\bwork(?:ing)? (?:on[- ]?site|in[- ]office|in the office) (?:full[- ]time|every day|daily)\b", re.I)
HYB_REM_TXT = re.compile(r"\bhybrid\b(?!\s+(?:retrieval|search|cloud|model|models|approach|architecture|rag|ranking|inference|ml|ai|systems?|workloads?|data|storage|deployment|environment|infrastructure|vector|quantum|computing))|\bremote\b(?!\s+(?:sensing|monitoring|patient|access|control|devices?|management))", re.I)

# 2026-12-29: the employer's own words outweigh a career site's bare "Onsite" label ("Workplace type: Onsite" above "Hybrid schedule; on-site days per current IT department practice");
# "this is not a hybrid role" does not count. Of 379 New York / New Jersey roles labelled on-site in one week, two were dropped wrongly by the label.
HYB_STATED_TXT = re.compile(r"\bhybrid (?:work(?:ing|place)?\s*)?(?:schedule|arrangement|role|position|opportunity|basis|policy|set-?up|office)\b|\bhybrid work(?:ing)? (?:model|environment|week)\b|\b(?:role|position|job|schedule|workplace(?: type)?|location(?: type)?|work (?:type|mode|model|arrangement|location|style))\s*(?:is|:)\s*(?:an? )?hybrid\b", re.I)
# 2026-12-30: one to four office days a week named in the text ("in office four days a week") also make a role hybrid, whatever the label says: the applicant's words are "strictly 5 days" and "FULLY ONSITE"
_ND = r"(?:one|two|three|four|[1-4])(?:\s*(?:-|\u2013|to|or)\s*(?:two|three|four|[2-4]))?\+?\s*(?:full |set |anchor )?days?"
_NW = r"\s*(?:/|a\b|per\b|each\b|every\b)\s*week"
OFFICE_DAYS_TXT = re.compile(r"\b(?:in[- ](?:the |our )?(?:office|person)|on[- ]?site|in the office)\b[^.;!?]{0,40}\b" + _ND + _NW + r"|\b" + _ND + r"(?:" + _NW + r"\b[^.;!?]{0,30}\b(?:in[- ](?:the |our )?(?:\w+ ){0,2}(?:office|person)\b|on[- ]?site\b|from (?:the|our) (?:\w+ ){0,2}office\b)|\s*(?:in|at|from) (?:the |our )?(?:\w+ ){0,3}office\b)", re.I)
def hybrid_stated(text):
    if OFFICE_DAYS_TXT.search(text or ""): return True
    return any(not re.search(r"\b(?:not|no|never|non)\b[^.;]{0,30}$|\bnon-$|n't\b[^.;]{0,30}$", text[max(0, m.start() - 45):m.start()], re.I) for m in HYB_STATED_TXT.finditer(text or ""))

def onsite_out(title, loc="", wp="", text="", pay_max=None):
    """Reason string when the applicant's 2026-12-23 on-site rules put the role out, else ''."""
    loc, wp, text, title = loc or "", (wp or "").strip(), text or "", title or ""
    try: pm = float(pay_max) if pay_max not in (None, "") else None
    except (TypeError, ValueError): pm = None
    w = wp.lower().replace("-", "").replace(" ", "")
    if w in ("remote", "hybrid") or re.search(r"\bremote\b|\bhybrid\b", loc, re.I): return ""
    strict = any("hybrid" not in m.group(0).lower() for m in STRICT_ONSITE_TXT.finditer(text))   # "Monday to Friday from 9 to 5, hybrid schedule; on-site days per ..." is not strict
    onsite = bool(ONSITE_WP.match(wp) or w in ("onsite", "inoffice", "inperson") or strict or ONSITE_TXT.search(text) or re.search(r"\bon[- ]?site\b|\bin[- ]office\b", loc, re.I))
    labelled = bool(ONSITE_WP.match(wp) or w in ("onsite", "inoffice", "inperson"))
    if onsite and not strict and ((HYB_REM_TXT.search(text) and not labelled) or hybrid_stated(text)): onsite = False
    if strict and EXEC_TITLE.search(title): return "executive role strictly on-site (applicant 2026-12-23)"
    if not onsite or not NYNJ_RX.search(loc) or BAY_OPT_RX.search(loc): return ""
    if NJ_RX.search(loc) and not NY_ONLY_RX.search(loc): return "New Jersey on-site role (applicant 2026-12-23: no on-site roles in NJ)"
    if pm is None or pm < 1000: return "fully on-site in New York / New Jersey with no stated pay (applicant 2026-12-23: needs $400K+)"
    if pm < 400000: return f"fully on-site in New York / New Jersey under $400K (max ${pm:,.0f}; applicant 2026-12-23)"
    return ""

# 2026-12-29: employers that ask for application answers written without AI ("Please don't use AI to answer any of the questions as part of your application"; 10 of 3,200 Ashby / Lever
# boards). Written answers there are the applicant's own: the filler and the bots leave them open. Company statements ("we don't use AI to review applications") do not count.
_NAI=r"(?:AI|A\.I\.|LLMs?|ChatGPT|GPT|[Aa]rtificial [Ii]ntelligence)"
_NAI_RX=[re.compile(r"\b(?:[Dd]o(?: not|n['’]?t)|DO NOT|DON['’]?T|[Nn]ot to|[Rr]efrain from|[Aa]void)\b[^.!?]{0,50}\b"+_NAI+r"\b[^.!?]{0,110}"),
    re.compile(r"\b(?:[Ww]ithout|WITHOUT)\b[^.!?]{0,40}\b"+_NAI+r"\b[^.!?]{0,60}"),
    re.compile(r"\b"+_NAI+r"\b[^.!?]{0,110}\b(?:disqualif\w+|not be (?:considered|accepted)|not (?:permitted|allowed|accepted)|prohibited)\b")]
_NAI_USE=re.compile(r"\b(?:us(?:e|es|ed|ing)|rel(?:y|ying)|generated?|written|writ(?:e|ing)|submit\w*|assist\w*|help|answer\w*)\b",re.I)
_NAI_MAT=re.compile(r"\b(?:your|the|this|their|our|an|in) (?:\w+ ){0,2}applications?\b|\bcover letters?\b|\banswers? to\b|\banswer (?:any|these|the|our|all)\b|\b(?:application|these|following|three|two|screening) (?:\w+ )?questions\b|\bapplication (?:materials?|answers?|responses?|questions?)\b|\bwrite prose\b|\bapplying\b|\b(?:or|and|,) answers\b",re.I)
_NAI_CO=re.compile(r"\b(?:we|our team|the company)\b(?! (?:do )?(?:ask|request|require|expect|kindly|encourage))[^.!?]{0,25}$|\b(?:reviewed?|screened|assessed|evaluated?)\b[^.!?]{0,20}$|\bwhen $|\binterviews?\b[^.!?]{0,30}$",re.I)
_NAI_JUST=re.compile(r"^\W*\w+(?:['\u2019]t| not)?\W+(?:just|only|simply|merely|need|have to|be)\b",re.I)
def no_ai_asked(t):
    for rx in _NAI_RX:
        for m in rx.finditer(t):
            s=m.group(0); w=t[max(0,m.start()-150):m.end()+40]; pre=t[max(0,m.start()-60):m.start()]
            if not _NAI_USE.search(pre+s) or _NAI_CO.search(pre) or _NAI_JUST.search(s): continue
            if re.search(r"\b(?:background|expertise|experience|degree|knowledge)\b|\bto (?:review|assess|screen|evaluate|decide|make)\b",s,re.I): continue
            if not _NAI_MAT.search(w): continue
            if re.search(r"\b(?:interviews?|conversations?|calls?|live)\b",s,re.I) and not _NAI_MAT.search(s): continue
            return w
    m=re.search(r"\bwrite your own (?:\w+ )?answers\b",t,re.I)
    if m and re.search(r"\bAI\b|LLM|GPT",t[max(0,m.start()-300):m.end()+300]): return t[max(0,m.start()-150):m.end()+60]
    return ""

RUN_PER_COMPANY = 8   # 2026-12-28: roles of one company a single sweep may show; the applicant's limit (LIMIT_PER_COMPANY) is applied when roles are added (rows_ingest, strict=True)


# 2026-12-29: consulting firms count for leadership, architect and AI / digital-asset titles only (applicant 2026-12-16: "Separate Agent go after Executive Director, Managing Director
# Roles with Bank, Accenture, Deloitte, Big 4", "It can be Director Level or Senior Manager Level in Accenture")
CONSULTING = re.compile(r"\b(slalom|deloitte|accenture|cognizant|capgemini|epam|globant|avanade|pwc|pricewaterhousecoopers|kpmg|ernst (?:&|and) young|west monroe|thoughtworks|publicis sapient|perficient|protiviti|guidehouse|genpact)\b|^\s*ey\s*$", re.I)
CONSULT_OK = re.compile(r"\b(cto|cio|cdo|caio|chief|vp|svp|evp|vice president|head of|director|partner|principal|architect\w*|distinguished|senior manager|sr\.? manager|forward[- ]deployed|fde|agentic|gen ?ai|generative ai|ai|machine learning|ml|blockchain|web3|crypto|digital assets?|tokeni[sz]ation)\b", re.I)


def allow(company, title, url="", extra=(), strict=False):
    """extra: rows the calling sweep already kept in this run (dicts with company / title). They block the same role again; toward the company
    limit they count only with strict=True (rows_ingest). Before 2026-12-28 the first two roles a sweep kept used up the company's two places
    even when they were ruled out by hand afterwards, and hid better ones (BMO, Cencora, Bain)."""
    _run_ids = set() if strict else {id(x) for x in extra}
    k1, k2 = norm(company), key(company)
    global VARIANTS_OF; VARIANTS_OF = {norm(v) for v in name_variants(company)}
    blob = " ".join([company or "", title or "", url or ""])
    who = (company or "") if CONSULTING.search(company or "") else blob   # 2026-12-31: a consulting firm's title may name a partner or client ("Principal, Technology Consulting, Anthropic" at EPAM, dropped for days); the list is about employers
    if NEVER.search(who) or EXTRA_NEVER.search(who): return False, "never-apply list"
    if re.fullmatch(r"\s*cohere(\s*(ai|inc\.?|technologies|labs))?\s*", company or "", re.I): return False, "never-apply list"   # 2026-12-17: Cohere (AI lab) stays blocked even when a title starts with "Health"; Cohere Health is allowed (applicant)
    if UNPAID.search(blob): return False, "unpaid / deferred-pay employer"
    if CONSULTING.search(company or "") and not CONSULT_OK.search(title or ""): return False, "consulting firm: only leadership / architect / AI titles"
    if APP_LIMIT.search(blob): return False, "company application limit reached"
    u0 = _ukey(url)
    if u0 and any(u0 in (_ukey(x.get("url")), _ukey(x.get("apply_url"), True))
                  for x in list(queued()) + list(extra)
                  if not (not x.get("sent") and isinstance(x.get("dropped"), str) and re.search(r"(^|: )closed\b|closed on the employer|no longer on the employer", x["dropped"]))):   # 2026-12-18: a closed-then-re-posted URL (Narrative FDE) is not blocked by its old closed row
        return False, "same role already queued / listed (same posting URL)"   # catches company-name aliases (e.g. an ATS slug)
    if k1 in INTERVIEWING or k2 in INTERVIEWING: return False, "interviewing with the applicant"
    nolimit = k2 in NO_LIMIT or k1 in NO_LIMIT   # applicant 2026-11-22: lift limits for NVIDIA / frontier labs (a rejection of one role does not block the others)
    p = prior(company)
    # applicant 2026-12-03 ~8:35 PM PT: "Do not apply to companies that rejected me for same role. Other roles fine" -> a
    # rejection blocks only the role(s) applied to (the ledger roles of a rejected company), never the company's other roles
    if not nolimit and (k1 in REJECTED or k2 in REJECTED) and any(same_role(title, r) for r in (p["rejected_roles"] or p["roles"])): return False, "rejected the applicant before for this role"
    if any(same_role(title, r) for r in p["roles"]): return False, "same role already applied"
    if applied_any(company, title): return False, "same role already applied (under another name for this company)"
    slug = slug_of(url)
    q = [x for x in list(queued()) + list(extra) if same_company(x, k1, k2, slug)]
    q = [x for x in q if not any(same_role(x.get("title"), r) for r in p["roles"])]   # a listed role the applicant has since applied to counts once
    # 2026-12-18 (liweb lane, Prudentia): a row dropped because its posting CLOSED (rows.py check) and never sent does not block a
    # re-post of the same role under a new posting
    q_block = [x for x in q if not (not x.get("sent") and isinstance(x.get("dropped"), str) and re.search(r"(^|: )closed\b|closed on the employer|no longer on the employer", x["dropped"]))]
    if any(same_role(title, x.get("title")) for x in q_block): return False, "same role already queued / listed"
    # 2026-12-29: 128 ledger entries carry a rejection without the role's name (autumn applications). The applicant's rule ("Do not apply to
    # companies that rejected me for same role") cannot be checked from the log then: say so, and look the role up in Gmail before applying.
    unk = " - CHECK GMAIL: an earlier rejection has no role name on file" if p["unnamed_rejection"] else ""
    if nolimit: return True, f"ok (no-limit company, {len(p['roles'])} prior)" + unk
    # 2026-12-24 (dice lane): the applicant's 2-per-company limit (2026-12-24 "Do not keep applying to same companies over and over
    # again") applies in BOTH modes; before this it was checked only under GATES_NO_CAP and the default mode still used CAP = 3
    _live0 = [x for x in q if id(x) not in _run_ids and not x.get("dropped") and still_listed(x)]
    # 2026-12-30: roles that are only listed (never sent) take a place, but a director-or-above role does not lose its place to a listed engineer or product role (Intuitive: "Senior Director, Enterprise AI" was
    # held back by two listed staff roles with nothing applied). Applications (_n0) count as before.
    if TOP.search(title or ""): _live0 = [x for x in _live0 if TOP.search(x.get("title") or "")]
    # 2026-12-29: p["count"] only. It already counts clearly different roles (_distinct); the raw list also holds spelling variants and scraps of rejection
    # notes ("role recorded from the rejection email"), which had put 45 employers with one application at the limit of two.
    _n0 = int(p["count"] or 0)
    if _n0 + len(_live0) >= LIMIT_PER_COMPANY: return False, f"company limit ({_n0} applied + {len(_live0)} listed; {LIMIT_PER_COMPANY} per company)"
    if _run_ids and sum(1 for x in q if id(x) in _run_ids) >= RUN_PER_COMPANY: return False, f"company limit ({RUN_PER_COMPANY} roles of this company kept in this sweep already)"
    if os.environ.get("GATES_NO_CAP"):
        # 2026-12-19 (builtin lane): the no-cap mode still keeps the applicant's 10-per-company limit (applicant 2026-12: "10 applications
        # per company per 45 days", applied + listed); the ledger count covers confirmations whose role title was not parsed
        _live = _live0
        _n = int(p["count"] or 0)
        if _n + len(_live) >= LIMIT_PER_COMPANY: return False, f"company limit ({_n} applied + {len(_live)} listed; {LIMIT_PER_COMPANY} per company)"
        return True, f"ok (no cap / level rule this run, {len(p['roles'])} prior)" + unk   # applicant 2026-12-03 "No rule ... I need at least 100 greenhouse jobs"
    q = [x for x in q if not (x.get("dropped") and not x.get("sent"))]   # 2026-12-01: a misfit recorded as dropped (never sent) still blocks that role above, but takes no cap / level slot
    used = [level(r) for r in p["roles"]] + [level(x.get("title")) for x in q]
    n_applied = int(p["count"] or 0)   # the ledger count covers confirmations whose role title was not parsed
    if n_applied + len(q) >= CAP: return False, "company cap (3 roles, applied + queued)"
    if level(title) in used and level(title) != "other": return False, f"level bucket '{level(title)}' already used at this company"
    return True, f"ok ({len(p['roles'])} prior)" + unk

_BOARD_API = {"ashby": "https://api.ashbyhq.com/posting-api/job-board/{}", "lever": "https://api.lever.co/v0/postings/{}?mode=json",
              "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs"}
def _board_match(d, ti):
    import datetime
    for j in (d.get("jobs", []) if isinstance(d, dict) else d):
        jt = j.get("title") or j.get("text") or ""
        if same_role(jt, ti) or jt.strip().lower() == (ti or "").strip().lower():
            ts = j.get("publishedAt") or j.get("createdAt") or j.get("first_published") or j.get("updated_at")
            try: pub = (ts / 1000) if isinstance(ts, (int, float)) else datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
            except Exception: pub = None
            return j.get("jobUrl") or j.get("hostedUrl") or j.get("absolute_url") or "", pub
    return "", None
NEVER_READ_BOARDS = {"greenhouse": {"seatgeek", "spacexglobal"}}   # RULES.md: never read these boards (2026-12-01: a Getro import had re-added seatgeek)

def add_board(a, slug):
    """Add a board found outside boards.json (merge-on-write) and mark it in boards_added.json (no old-pipeline cutoff)."""
    import time
    if norm(slug) in {norm(x) for x in NEVER_READ_BOARDS.get(a, ())}: return
    p, pa = os.path.join(HERE, "boards.json"), os.path.join(HERE, "boards_added.json")
    B = json.load(open(p))
    if norm(slug) not in {norm(x) for x in B.get(a, [])}:
        B.setdefault(a, []).append(slug); json.dump(B, open(p, "w"), indent=0)
    try: ba = json.load(open(pa))
    except Exception: ba = {}
    ba.setdefault(a, {}).setdefault(slug, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())); json.dump(ba, open(pa, "w"), indent=1)

def board_lookup(co, ti, B=None, guess=False):
    """(ats, url, published_ts) of title ti on company co's own Ashby / Lever / Greenhouse board when boards.json knows that
    board; (ats, "", None) when the board is known but the title is not on it; ("", "", None) when no board is known.
    guess=True (feed rows): when no board is known, try the company name itself as the board slug on each ATS (one request
    each, 1 s apart; a 404 means no such board, any other refusal stops the guessing). A guessed board counts only when the
    same title is on it (a different employer can own the slug); it is then added to boards.json for the hourly sweeps."""
    import time, urllib.error, urllib.parse, urllib.request
    B = B or json.load(open(os.path.join(HERE, "boards.json")))
    try: _blk = json.load(open(os.path.join(HERE, "blocks.json")))
    except Exception: _blk = {}
    def _paused(a):   # 2026-12-04: honour blocks.json (boards-api.greenhouse.io was paused after a 429; a lookup must not touch a paused host)
        h = urllib.parse.urlsplit(_BOARD_API[a]).hostname
        return time.time() < float((_blk.get(h) or {}).get("until", 0))
    for a in ("ashby", "lever", "greenhouse"):
        idx = {norm(x): x for x in B.get(a, [])}
        slug = idx.get(norm(co)) or idx.get(key(co))
        if not slug: continue
        if _paused(a): return "", "", None   # host paused: unresolved (the caller routes the row for resolving by hand)
        time.sleep(1)
        try: d = json.loads(urllib.request.urlopen(urllib.request.Request(_BOARD_API[a].format(urllib.parse.quote(urllib.parse.unquote(slug))), headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
        except Exception: return a, "", None
        u, pub = _board_match(d, ti)
        return a, u, pub
    if not guess: return "", "", None
    full = re.findall(r"[a-z0-9]+", (co or "").lower()); core = re.findall(r"[a-z0-9]+", _SUFFIX.sub(" ", (co or "").lower())) or full
    cands = list(dict.fromkeys(s for s in ("".join(full), "".join(core), "-".join(full), "-".join(core)) if len(s) >= 4))
    for a in ("ashby", "lever", "greenhouse"):
        if _paused(a): continue
        for slug in cands:
            time.sleep(1)
            try: d = json.loads(urllib.request.urlopen(urllib.request.Request(_BOARD_API[a].format(urllib.parse.quote(urllib.parse.unquote(slug))), headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
            except urllib.error.HTTPError as e:
                if e.code == 404: continue
                return "", "", None
            except Exception: return "", "", None
            u, pub = _board_match(d, ti)
            if u:
                add_board(a, slug); return a, u, pub
    return "", "", None

if __name__ == "__main__":
    import sys
    for a in sys.argv[1:]:
        co, _, ti = a.partition("|")
        ok, why = allow(co, ti)
        print(("OK  " if ok else "DROP"), co, "|", ti, "|", why)
