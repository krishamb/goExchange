"""Workday application filler (company career sites on *.myworkdayjobs.com / *.myworkdaysite.com).

usage: apply_workday.py <queue.json> [--submit] [--headed] [--pace MIN MAX]
  queue items: {"url", "tag", "title", "company"} (other keys are ignored)

Answers come from the same reviewed rule tables as apply.py (TEXT_RULES / CHOICE_RULES / tech_answer), so a fix there
applies here too. Every application stops at Workday's Review step and writes out/<tag>_wd_review.json (every question
and answer shown there) and out/<tag>_wd_review.png. Without --submit that is where it ends (dry run); with --submit it
is submitted only when out/<tag>_wd_approve.txt says OK. The Save and Continue click refuses any button that reads
Submit, so nothing else can submit. A required question with no rule is never guessed: the job is reported as NOT
SUBMITTED and left for the applicant. Captchas and bot checks are never bypassed: if one appears, the job is reported
and skipped.
Accounts: one Workday candidate account per company tenant. One sign-in attempt with the applicant's Workday login
(never retried: failed sign-ins can lock the account), then the account is created with the new-account email.
Passwords come from JOBS_DIR/wf_creds.json and are never printed or saved elsewhere. If a tenant asks to verify the
email, the filler writes out/<tag>_verify_request.json and waits for the link in out/<tag>_verify.txt."""
import asyncio, json, os, re, sys, time, random, secrets, string, datetime
import rejected as REJ   # companies that rejected the applicant (private list in JOBS_DIR)
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
JOBS_DIR = os.path.expanduser(os.environ.get("JOBS_DIR", "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/f"))
OUT = os.path.join(JOBS_DIR, "out"); os.makedirs(OUT, exist_ok=True)
P = json.load(open(os.path.join(JOBS_DIR, "profile.json")))
ANS = json.load(open(os.path.join(JOBS_DIR, "answers.json"))) if os.path.exists(os.path.join(JOBS_DIR, "answers.json")) else {}
EXEC_RESUME = os.path.join(JOBS_DIR, "Ambarish_Krishnamurthy_Executive_Resume.pdf")
SUBMIT = "--submit" in sys.argv
HEADED = "--headed" in sys.argv
PACE = (float(sys.argv[sys.argv.index("--pace") + 1]), float(sys.argv[sys.argv.index("--pace") + 2])) if "--pace" in sys.argv else (60, 150)
REVIEW_WAIT = int(os.environ.get("WD_REVIEW_WAIT", "290"))   # applicant: never wait more than 5 minutes on a job
VERIFY_WAIT = int(os.environ.get("WD_VERIFY_WAIT", "290"))
JOB_TIMEOUT = int(os.environ.get("WD_JOB_TIMEOUT", str(REVIEW_WAIT + VERIFY_WAIT + 900)))   # hard cap per application (review + verify waits + 15 min of form work)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"

# ---- the shared answer rules and matching helpers, taken from apply.py's source (apply.py runs its CLI at import time)
_src = open(os.path.join(HERE, "apply.py")).read()
def _seg(a, b):
    i = _src.index(a); return _src[i:_src.index(b, i)]
G = {"re": re, "json": json, "os": os, "time": time, "datetime": datetime, "date": datetime.date, "P": P, "ANS": ANS}
exec(_src[_src.index("first,last="):_src.index("\n", _src.index("first,last="))], G)
exec(_seg("TEXT_RULES=[", "\ndef pick("), G)          # TEXT_RULES, CHOICE_RULES and tech_answer()
exec(_seg("def pick(", "\nLABEL_JS"), G)
exec(_seg("EDU_START=", "\nasync def is_edu_date"), G)
exec(_seg("def _match(", "\nasync def open_menu"), G)
exec(_seg("HEAR_Q=", "\nasync def choose_react_select"), G)
# applicant 2026-10-16: a row marked remote must be remote on the posting itself (Coca-Cola's 'remote' row was an Atlanta role)
import ssl as _ssl, urllib.request as _ureq, html as _html
_REM_LOC = re.compile(r"remote|virtual|telecommut|telework|work (from|at) home|home[- ]?based|\bwfh\b|^\s*home\s*[-:]\s*(united states|usa?\b|u\.s\.)", re.I)   # 'Home-United States' (Flexera Oct 22) and '<State> - Home Teleworkers' (CSAA Oct 23) are remote locations
_STATE_ONLY = re.compile(r"\b(alabama|alaska|arizona|arkansas|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming)\b|\b(AL|AK|AZ|AR|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\b", re.I)
_JD_REMOTE = re.compile(r"(?<!not )(?<!n't )\b(eligible to be (performed|worked|done) remotely|(this|the) (position|role|job) (is|can be) (performed |worked |done )?(fully[- ]|100% )?remote(ly)?\b|this is an? (fully[- ]|100% )?remote (position|role|job|opportunity)\b|\bwork flexibility\s*:\s*remote\b(?!\s*(or|/)\s*(hybrid|on-?site))|\blocations?\s*:\s*remote\b(?!\s*[-,–(/:]\s*[A-Za-z]))", re.I)   # Signet 11-12: 'Locations: REMOTE' header on an Irving, TX posting titled '(REMOTE)', remoteType None (a qualifier after it, e.g. 'Remote - TX', does not match); Sony 10-26: 'This position is eligible to be performed remotely' on a San Diego / Culver City posting with remoteType None; Stryker 10-28: 'Work Flexibility: Remote' header (Portage, MI posting, remoteType None); TransUnion 11-12: 'This is a remote position which may require occasional in-person attendance' (New York posting, remoteType None)
POSTING = {}   # posting address -> the posting data its page loaded in the bot's browser (run_one's listener)
def wd_remote_check(url):
    """-> (is_remote: bool|None, where_text). None when the posting data is not there (do not block then).
    2026-12-28: until today this read the posting with a script of its own; Workday refuses scripted reads (429 on the first one, three times in a row), so it uses what the opened page itself loaded."""
    d = POSTING.get(url)
    if not d: return None, ""
    locs = [d.get("location") or (d.get("jobRequisitionLocation") or {}).get("descriptor") or ""] + list(d.get("additionalLocations") or [])   # Wheels 2026-12-28: "location" is blank and the place ('Remote - United States') is in jobRequisitionLocation
    txt = f"{'; '.join(l for l in locs if l)} (remoteType {d.get('remoteType')})"
    rt = (d.get("remoteType") or "").lower()
    if re.search(r"\bnon[- ]?remote\b|\bnot remote\b|\bno remote\b", rt): rt = ""   # Nike 10-26: remoteType 'Non-Remote Posting' is no remote signal ('remote' matched inside it)
    rem = [l for l in locs if l and _REM_LOC.search(l) and not re.search(r"\bnon[- ]?remote\b", l, re.I)]
    if rem and all(_STATE_ONLY.search(l) and not re.search(r"california|\bCA\b|united states|\bUSA?\b|u\.s\.|nationwide|anywhere", l, re.I) for l in rem) and not any(l and not _REM_LOC.search(l) and re.search(r"california|\bCA\b", l) for l in locs):
        # 2026-11-09 Banner Health: the location reads 'Remote Arizona' but the description lists the states a remote hire may live in,
        # California among them ('can be a remote position if you live in the following states only: AL, AK, ..., CA, ...')
        _jd0 = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _html.unescape(d.get("jobDescription") or "")))
        _elig = re.search(r"(remote|work from home|telework|telecommut)[^.]{0,160}\b(following|these|eligible|approved|select(ed)?)\s+(states|locations)\b[^.]{0,30}?:?([^.]{0,500})", _jd0, re.I)
        if _elig and re.search(r"\bCA\b|california", _elig.group(5) or "", re.I):
            return True, txt + " [JD: remote open to residents of listed states, California included]"
        return False, txt + " [remote limited to a state other than California]"   # 'WORK AT HOME - OHIO', 'Remote MA; Remote CT' (Bob's Oct 16)
    if "remote" in rt or "virtual" in rt or rem: return True, txt   # 'Work at Home' with no state is remote (Evolent Oct 16)
    _jdt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _html.unescape(d.get("jobDescription") or "")))
    if re.search(r"\(\s*remote\s*\)", d.get("title") or "", re.I) and not re.search(r"\b(must|required to|need to|should) (reside|live|be (located|based)) (in|within) (?!the (U\.?S\.?|United States)\b|(the )?(U\.?S\.?A?|United States|California|CA)\b)", _jdt, re.I):
        return True, txt + " [title: (Remote)]"   # Signet 11-12: 'Senior AWS Data Architect (REMOTE)'; '(Remote - TX)' titles and a JD residency limit outside the US / California do not count
    if any(re.fullmatch(r"\s*(united states( of america)?|usa|us)\s*", l, re.I) for l in locs if l): return True, txt   # country-only location = remote-eligible
    jd = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _html.unescape(d.get("jobDescription") or "")))
    for m in _JD_REMOTE.finditer(jd):   # employer-stated remote in the description (not limited to a state other than California)
        tail = jd[m.end():m.end() + 60]
        st = re.match(r"\s*(only\s+)?(in|within|from)\s+(the\s+state\s+of\s+)?([A-Za-z .]{2,30})", tail)
        if st and _STATE_ONLY.search(st.group(4)) and not re.search(r"california|\bCA\b|united states|\bUSA?\b|u\.s\.", st.group(4), re.I):
            continue
        return True, txt + " [description: " + m.group(0) + "]"
    return False, txt

_PAYR = re.compile(r"(?:\$|USD\s?)\s?(\d{2,3}(?:,\d{3})+|\d{2,3}(?=\s?[kK]\b))(?:\.\d+)?\s?([kK]\b)?(?:\s*(?:USD|per year|annually|a year|/\s?(?:yr|year)))?\s*(?:-|\u2013|\u2014|to|and|through)\s*(?:\$|USD\s?)?\s?(\d{2,3}(?:,\d{3})+|\d{2,3}(?=\s?[kK]\b))(?:\.\d+)?\s?([kK]\b)?", re.I)
def posting_facts(d, body):
    """-> (highest annual pay stated or None, [phrases on office days / remote]) of a posting"""
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _html.unescape((d or {}).get("jobDescription") or ""))) or re.sub(r"\s+", " ", body or "")
    n = [int(m[2].replace(",", "")) * (1000 if m[3] else 1) for m in _PAYR.findall(t)]
    n += [int(b.replace(",", "")) for b in re.findall(r"\d{2,3}(?:,\d{3})+(?:\.\d+)?\s*(?:-|\u2013|\u2014|to)\s*(\d{2,3}(?:,\d{3})+)(?:\.\d+)?\s*(?:USD|per year|annually)", t)]; n = [x for x in n if 60000 <= x <= 2000000]
    ph = [t[max(0, m.start() - 70):m.end() + 60].strip() for m in re.finditer(r"(?i)\b(?:\d|one|two|three|four|five)\+? (?:days?|x)(?: (?:a|per|each))? ?(?:/ ?)?week|\bhybrid\b|\bon-?site\b|\bin[- ](?:the )?office\b|fully remote|100% remote", t)]
    return (max(n) if n else None), ph[:4]
exec(_seg("NEVER_APPLY=", "\n"), G)
exec(_seg("JUNIOR_LEVEL=", "\n"), G); JUNIOR_LEVEL = G["JUNIOR_LEVEL"]
exec(_seg("MIN_LEVEL_BELOW=", "\n"), G); MIN_LEVEL_BELOW = G["MIN_LEVEL_BELOW"]   # applicant 2026-10-17: minimum level Staff / Architect / Lead / Manager / Director / VP   # applicant 2026-10-16: explicit I-IV / L1-L4 levels are junior
exec(_seg("NJ_LOC=", "\n    return None\n") + "\n    return None\n", G)   # applicant: no NJ hybrid/on-site roles, no investment-bank roles on site in New York
# "have you applied / interviewed here before?": from the applications log, as in the other bots (2026-12-31; both bots always said No)
try:
    G.update({"OUT": OUT, "JOBS_DIR": JOBS_DIR, "HERE_REPO": os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))})
    exec(_seg("GENERIC_TOKENS=", "\n# companies the applicant never wants"), G)
    exec(_seg("BOARD_ALIAS=", "\ndef applied_elsewhere"), G)
    exec(_seg("APPLIED_BY_APPLICANT=", "\n"), G)
    exec(_seg("def prior_company_apps(", "\nasync def run("), G)
    prior_rules = G["prior_rules"]
except Exception as _e:
    prior_rules = None
    print(f"note: the earlier-application rules could not be loaded ({type(_e).__name__})", file=sys.stderr)
location_block = G["location_block"]
TEXT_RULES, CHOICE_RULES, pick, best_index, _match, mask_hear, NEVER_APPLY, tech_answer = (G[k] for k in ("TEXT_RULES", "CHOICE_RULES", "pick", "best_index", "_match", "mask_hear", "NEVER_APPLY", "tech_answer"))
HEAR_Q, HEAR_BAD, EDU_START, EDU_END = G["HEAR_Q"], G["HEAR_BAD"], G["EDU_START"], G["EDU_END"]
FIRST, LAST = G["first"], G["last"]

RESUME_VARIANTS = {"exec": "Ambarish_Krishnamurthy_Executive_Resume.pdf", "main": "Ambarish_Krishnamurthy_Resume.pdf", "blockchain": "Ambarish_Krishnamurthy_Blockchain_AI_Resume.pdf"}
CUR_RESUME = {"v": None}   # the queue item's own pick (exec / main / blockchain), set per job
def resume_for(title):
    v = RESUME_VARIANTS.get(str(CUR_RESUME["v"] or ""))
    if v and os.path.exists(os.path.join(JOBS_DIR, v)): return os.path.join(JOBS_DIR, v)
    if title and os.path.exists(EXEC_RESUME) and re.search(r"\b(CTO|Chief|VP|SVP|Vice President|Head of|Director|Manager)\b", title, re.I) and not re.search(r"Architect", title, re.I):
        return EXEC_RESUME
    return P["resume"]

# ---- accounts
SECRET = os.path.join(JOBS_DIR, "wd_secret.json")
def secret():
    """The applicant's Workday logins (JOBS_DIR/wf_creds.json {"workday": {"email", "passwords": [...], "new_account_email",
    "new_account_password"}}): sign in with email + passwords[0]; new tenant accounts use new_account_email / password.
    Per-tenant state (which login worked) is kept in JOBS_DIR/wd_secret.json, outside the repository, without passwords."""
    s = _load_state()
    c = json.load(open(os.path.join(JOBS_DIR, "wf_creds.json"))).get("workday") if os.path.exists(os.path.join(JOBS_DIR, "wf_creds.json")) else None
    if c and c.get("email") and c.get("passwords"):
        s["email"], s["passwords"] = c["email"], list(c["passwords"])
        s["new_account_email"], s["new_account_password"] = c.get("new_account_email") or P["email"], c.get("new_account_password") or c["passwords"][0]
        s["new_account_password_strong"] = c.get("new_account_password_strong")   # tenants whose password policy needs 12+ chars (Visa)
    else:
        s.setdefault("email", P["email"])
        s.setdefault("passwords", ["".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(14)) + "!7aZ"])
    s["password"] = s["passwords"][0]
    save_secret(s)
    return s
_SEEN = {}   # tenant -> its state as this process last read or wrote it (see save_secret)
def _load_state():
    """Per-tenant state; parallel bots write it too, so an empty / half-written read is retried (10-15: 3 of 5 bots died on one)."""
    for _ in range(20):
        try:
            st = json.load(open(SECRET)) if os.path.exists(SECRET) else {"tenants": {}}
            _SEEN.clear(); _SEEN.update({k: json.dumps(v, sort_keys=True) for k, v in (st.get("tenants") or {}).items()})
            return st
        except json.JSONDecodeError: time.sleep(0.25)
    return {"tenants": {}}
def save_secret(s):
    """Atomic and merge-safe. Parallel bots each hold their own copy of the state, so under a lock only the tenants this
    process changed are written over the file's current contents (10-20: one bot's save dropped another's Zillow entry)."""
    import fcntl
    with open(SECRET + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try: cur = json.load(open(SECRET)) if os.path.exists(SECRET) else {"tenants": {}}
        except json.JSONDecodeError: cur = {"tenants": {}}
        tn = cur.setdefault("tenants", {})
        for k, v in (s.get("tenants") or {}).items():
            if _SEEN.get(k) != json.dumps(v, sort_keys=True): tn[k] = v
        cur.update({k: v for k, v in s.items() if k != "tenants" and k not in ("password", "passwords", "new_account_password", "new_account_password_strong")})
        tmp = f"{SECRET}.{os.getpid()}.tmp"
        json.dump(cur, open(tmp, "w"), indent=1)
        os.chmod(tmp, 0o600); os.replace(tmp, SECRET)
    s["tenants"] = tn   # this process now also sees the other bots' entries
    _SEEN.clear(); _SEEN.update({k: json.dumps(v, sort_keys=True) for k, v in tn.items()})
def tenant_of(url):
    m = re.match(r"https?://([^/]+)/(?:recruiting/)?([^/]+)/(?:en-US/)?([^/]+)", url)
    host = m.group(1) if m else url
    return host.split(".")[0] if "myworkdayjobs" in host else (m.group(2) if m else host)

# ---- page helpers
A = lambda i: f'[data-automation-id="{i}"]'
CAPTCHA = 'iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="challenges.cloudflare"], [data-automation-id="captcha"], #px-captcha'
APPLIED = re.compile(r"already applied for this job|you.ve already applied", re.I)
norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())
def log(job, msg): print(f"[{job.tag}] {msg}", flush=True)
async def text(page):
    try: return await page.evaluate("()=>document.body.innerText")
    except Exception: return ""
async def click_last_visible(page, auto_id, timeout=3000):
    """Click the LAST visible instance of an automation-id (a modal's own button when a hidden duplicate exists under it)."""
    try:
        loc = page.locator(f'{A(auto_id)} >> visible=true')
        if not await loc.count(): return False
        await loc.last.click(timeout=timeout); return True
    except Exception: return False
async def click_text(page, rx, timeout=3000):
    """Click any visible element by its text (choosers whose 'Sign in with email' is not a role=button)."""
    try:
        loc = page.get_by_text(re.compile(rx, re.I)).first
        await loc.wait_for(state="visible", timeout=timeout); await loc.click(timeout=3000); return True
    except Exception: return False
async def click_button(page, auto_id=None, name=None, timeout=8000):
    """Workday buttons are often covered by a click_filter overlay: click the overlay when the button itself is blocked."""
    loc = page.locator(A(auto_id)) if auto_id else page.get_by_role("button", name=re.compile(name, re.I))
    try:
        await loc.first.wait_for(state="visible", timeout=timeout)
    except Exception:
        return False
    try:
        await loc.first.click(timeout=4000); return True
    except Exception:
        try:
            await loc.first.locator("xpath=..").locator(A("click_filter")).first.click(timeout=3000); return True
        except Exception:
            try: await loc.first.dispatch_event("click"); return True
            except Exception: return False
async def fill(page, loc, val):
    if re.search(r"__[A-Z]{3,}__", str(val)): return False   # an internal token of the rules is never typed into a form (2026-12-31)
    try:
        await loc.scroll_into_view_if_needed(timeout=3000); await loc.click(timeout=3000)
        await loc.fill(""); await loc.type(val, delay=15); await loc.press("Tab"); return True
    except Exception:
        return False
async def step_raw(page):
    """The progress bar's active step, e.g. 'current step 2 of 6 My Information' ('' while a step is loading)."""
    try: return re.sub(r"\s+", " ", await page.locator(A("progressBarActiveStep")).first.inner_text(timeout=2000)).strip()
    except Exception: return ""
async def active_step(page):
    return re.sub(r"^(current )?step \d+ of \d+\s*", "", await step_raw(page), flags=re.I).strip()
LOADING = f'{A("applyFlowLoadingPage")}:visible, {A("loadingIndicator")}:visible'
BUSY_JS = r"""()=>{const m=document.querySelector('[data-automation-id="applyFlowPage"]')||document.body; return /(^|\n)\s*Loading\s*(\n|$)/.test(m.innerText||'')}"""
SNAP_JS = r"""()=>{
  const t=document.body.innerText||'';
  if (/something went wrong|please refresh the page|already applied for this job|you.ve already applied/i.test(t)) return 'page:'+t.length;
  const r=document.querySelector('[data-automation-id="applyFlowReviewPage"]'); if (r) return 'review:'+r.innerText.length;
  const f=[...document.querySelectorAll('[data-automation-id^="formField-"]')].filter(e=>e.offsetParent);
  if (!f.length) return document.querySelector('[data-automation-id="signInContent"], [data-automation-id="jobPostingPage"]')? 'other':'';
  return f.map(e=>e.getAttribute('data-automation-id')+'='+[...e.querySelectorAll('input,textarea,button')].map(i=>i.value||i.innerText||'').join('|')+(e.querySelectorAll('[data-automation-id="selectedItem"]').length)).join(';');}"""
async def settle(page, secs=45):
    """Wait until the current step has rendered AND its saved values have arrived. After a sign-in or a reload Workday
    shows the progress bar first (no fields, no loading sign), then a loading page / 'Loading' placeholders, then the
    fields, and the draft's values a moment later (NVIDIA: Phone Device Type ~1 s after the rest). Filling earlier
    fills a blank form over the draft ('A phone number already exists for this application'). So: no loading sign,
    and the step's fields (or the review) unchanged over two polls."""
    try:   # a tenant's cookie/legal-notice overlay (Thomson Reuters) blocks every later click: accept the necessary-cookies notice first
        ln = page.locator(A("legalNoticeAcceptButton"))
        if await ln.count() and await ln.first.is_visible(): await ln.first.click(timeout=2500); await page.wait_for_timeout(800)
    except Exception: pass
    end, last, stable = time.time() + secs, None, 0
    while time.time() < end:
        await page.wait_for_timeout(700)
        try:
            if await page.locator(LOADING).count() or await page.evaluate(BUSY_JS): last, stable = None, 0; continue
            snap = await page.evaluate(SNAP_JS)
            if not snap: last, stable = None, 0; continue
            stable = stable + 1 if snap == last else 0
            last = snap
            if stable >= 2: return True
        except Exception: pass
    return False
async def recover(page):
    """Workday's transient 'Something went wrong. Please refresh the page' error (seen when a draft resumes): reload, twice at most."""
    for _ in range(2):
        if not re.search(r"something went wrong|please refresh the page", await text(page), re.I): return True
        await page.reload(wait_until="domcontentloaded", timeout=60000); await page.wait_for_timeout(3000); await settle(page)
    return not re.search(r"something went wrong|please refresh the page", await text(page), re.I)
ERRORS = f'{A("errorHeading")}, {A("errorMessage")}, {A("inputAlert")}'
async def form_errors(page):
    """Workday's validation errors only: the 'Errors Found' banner (errorHeading) and field alerts (inputAlert /
    errorMessage). Toasts such as '<resume>.pdf successfully uploaded' (ariaLiveMessage, role=alert) are not errors."""
    out, loc = [], page.locator(ERRORS)
    for i in range(min(await loc.count(), 25)):
        try:
            e = loc.nth(i)
            if not await e.is_visible(): continue
            t = re.sub(r"\s+", " ", await e.inner_text()).strip()
        except Exception: continue
        if t and not re.match(r"warning", t, re.I) and t[:300] not in out: out.append(t[:300])
    return out
async def next_button(page):
    for aid in ("pageFooterNextButton", "bottom-navigation-next-button"):
        loc = page.locator(f'{A(aid)}:visible')
        if await loc.count(): return loc.first
    loc = page.get_by_role("button", name=re.compile(r"^(save and continue|next|continue)$", re.I))
    return loc.first if await loc.count() else None
async def click_next(page):
    """Save and Continue. On the Review step the same footer button (pageFooterNextButton) reads 'Submit': a button that
    says Submit (or says nothing) is never clicked here; only the approved --submit path in at_review() may click it.
    Returns 'clicked', 'submit' (the footer button is Submit: this is the review step) or 'none'."""
    b = await next_button(page)
    if b is None: return "none"
    try: label = re.sub(r"\s+", " ", await b.inner_text(timeout=3000)).strip()
    except Exception: label = ""
    if not label or re.search(r"submit", label, re.I): return "submit"
    try: await b.click(timeout=5000)
    except Exception:
        try: await b.locator("xpath=..").locator(A("click_filter")).first.click(timeout=3000)
        except Exception: await b.dispatch_event("click")
    return "clicked"
async def wait_advance(page, before, secs=45):
    """After Save and Continue: 'moved' once the active step changes, 'errors' when Workday reports validation errors,
    'stuck' when neither happens."""
    end = time.time() + secs
    while time.time() < end:
        await page.wait_for_timeout(1000)
        if await form_errors(page): return "errors"
        st = await step_raw(page)
        if st and st != before: return "moved"
    return "stuck"

FIELD_JS = r"""(root)=>{
  root=root||document;
  const clean=s=>(s||'').replace(/\s+/g,' ').trim();
  const labelOf=(el)=>{const l=el.id&&document.querySelector('label[for="'+CSS.escape(el.id)+'"]'); return clean(l?l.innerText:((el.closest('label')||el.parentElement||{}).innerText||''));};
  const out=[];
  for (const f of root.querySelectorAll('[data-automation-id^="formField-"]')) {
    if (!f.offsetParent) continue;
    if (f.parentElement && f.parentElement.closest('[data-automation-id^="formField-"]')) continue;
    const id=f.getAttribute('data-automation-id').replace('formField-','');
    const lab=clean((f.querySelector('legend, label, [data-automation-id="richText"]')||{}).innerText||'');
    const req=/\*/.test(lab) || !!f.querySelector('[aria-required="true"], [required]');
    const g=f.closest('[role="group"][aria-labelledby$="-section"]');
    let kind='other';
    if (f.querySelector('button[aria-haspopup="listbox"]')) kind='listbox';
    else if (f.querySelector('[data-automation-id="multiselectInputContainer"], [data-automation-id="searchBox"]')) kind='prompt';
    else if (f.querySelector('input[type="radio"]')) kind='radio';
    else if (f.querySelector('input[type="checkbox"]')) kind='checkbox';
    else if (f.querySelector('textarea')) kind='textarea';
    else if (f.querySelector('[data-automation-id="dateSectionMonth-input"], [data-automation-id="dateSectionYear-input"], [data-automation-id="dateSectionDay-input"]')) kind='date';
    else if (f.querySelector('input[type="text"], input:not([type]), input[type="tel"], input[type="email"], input[type="number"]')) kind='text';
    let val='';
    const b=f.querySelector('button[aria-haspopup="listbox"]');
    if (b) { val=clean(b.innerText); if (/^select one$/i.test(val)) val=''; }   // the text beside it holds an internal id
    else if (kind==='prompt') val=[...f.querySelectorAll('[data-automation-id="selectedItem"]')].map(s=>clean(s.innerText)).join('; ');
    else if (kind==='radio'||kind==='checkbox') val=[...f.querySelectorAll('input[type="radio"]:checked, input[type="checkbox"]:checked')].map(labelOf).join('; ');
    else if (kind==='date') { const d=[...f.querySelectorAll('[data-automation-id$="-display"]')].map(x=>clean(x.innerText)); val=d.length&&d.every(x=>/^\d+$/.test(x))? d.join('/'):''; }
    else { const i=f.querySelector('textarea, input[type="text"], input:not([type]), input[type="tel"], input[type="number"], input[type="email"]'); if (i && i.value) val=i.value; }
    const opts=(kind==='radio'||kind==='checkbox')? [...f.querySelectorAll('input[type="radio"], input[type="checkbox"]')].map(labelOf).slice(0,12):[];
    out.push({id, fkit: f.getAttribute('data-fkit-id')||'', label:lab.replace(/\s*\*\s*$/,'').trim(), req, kind, val, opts, sec: g? g.getAttribute('aria-labelledby').replace(/-section$/,''):'', nbox: f.querySelectorAll('input[type="checkbox"]').length});
  }
  return out;}"""
REVIEW_JS = r"""(root)=>{
  const clean=s=>(s||'').replace(/\s+/g,' ').trim(); const out=[]; let sec='';
  const qs=(el)=>[...el.querySelectorAll('label, [data-automation-id="richText"]')].some(x=>clean(x.innerText));
  for (const el of root.querySelectorAll('h3, h4, label, [data-automation-id="richText"]')) {
    if (el.tagName==='H3') { sec=clean(el.innerText); continue; }
    const q=clean(el.innerText); if (!q) continue;
    let a='';
    if (el.tagName==='H4') {
      const box=el.parentElement;
      const files=[...box.querySelectorAll('[data-automation-id="file-upload-item-name"]')].map(x=>clean(x.innerText));
      a=files.length? files.join('; ') : clean([...box.children].filter(c=>c!==el && c.tagName!=='LABEL' && !qs(c)).map(c=>c.innerText).join(' '));
      if (!a) continue;
    } else if (el.tagName==='LABEL') {
      a=clean(el.nextElementSibling? el.nextElementSibling.innerText:'');
    } else {
      if (el.closest('label')) continue;
      let p=el; while (p && p!==root && !p.nextElementSibling) p=p.parentElement;
      a=clean(p && p!==root && p.nextElementSibling? p.nextElementSibling.innerText:'');
    }
    out.push({section:sec, question:q, answer:a});
  }
  return out;}"""

# ---- answers
def profile_ref(v):
    """A queue row's "[profile:<key>]" value -> JOBS_DIR/profile.json[key], so contact details stay out of this repository
    (2026-11-03: a per-job applicant email, as apply.py's batch rows already allow); other values are returned unchanged."""
    m = re.fullmatch(r"\[profile:(\w+)\]", v or "")
    if not m: return v
    return json.load(open(os.path.join(JOBS_DIR, "profile.json"))).get(m.group(1))
DEFAULT_EMAIL = P["email"]
def set_email(em):
    """Use this applicant email for the current job: the profile value and every text rule that answered with the previous one."""
    old = P["email"]; P["email"] = em
    for i, (pat, val) in enumerate(TEXT_RULES):
        if val == old: TEXT_RULES[i] = (pat, em)
def job_email(job):
    """The job's own applicant email (queue row "email", usually "[profile:<key>]"), or None for the default."""
    return profile_ref(job.item.get("email")) if job.item.get("email") else None
def choice_for(label):
    v = pick(label, CHOICE_RULES)
    if v is None: return None
    return v if isinstance(v, list) else [v]
def text_for(label):
    """Free-text answer from TEXT_RULES. (Education start/end years are filled only inside an Education entry, never
    for any label that merely mentions a month or a year, such as 'How many years of experience ...'.)"""
    v = pick(label, TEXT_RULES)
    return v if isinstance(v, str) and v.strip() else None
VET_Q = re.compile(r"veteran|military (service|status)|served in the (u\.?s\.? )?(military|armed forces)|armed forces|uniformed service", re.I)
VET_BAD = re.compile(r"identify as (a|an|one)\b|\bi am a (protected |disabled |recently separated |active duty )?veteran\b|classifications? of protected|just not a protected|^\s*yes\b", re.I)
VET_PREFS = ["I am not a veteran", "Not a veteran", "No, I am not a veteran", "I am not a protected veteran", "Not a protected veteran", "No military service", "I have not served", "No",
             "I do not wish to self-identify", "I don't wish to self-identify", "I do not wish to answer"]   # applicant: not a veteran; declining is the only other truthful answer
DIS_Q = re.compile(r"disabilit", re.I)
DIS_BAD = re.compile(r"^\s*yes\b|^\s*i have a disability", re.I)
DIS_EXCEPT = re.compile(r"are you able to (meet|perform|fulfil|comply)|can you (meet|perform) (this|these|the)|able to meet (this|these|the) requirements?|agree (not to|to not) (use|utilize|leverage|employ) (any )?(artificial intelligence|\bai\b|generative ai|ai tools)", re.I)   # Snap (Oct 16): "Other than for reasons related to your religion, a disability, or a medical condition, are you able to meet this [4-day in-office] requirement?" is not disability self-ID; Expedia (2026-10-26): an AI interview pledge whose fine print says "you may request a disability accommodation" is not disability self-ID either
HEAR_NOT = re.compile(r"residen(cy|t)|program\b|academy|scholarship|community|network\b|club\b|challenge|contest|competition|\bdays?\b|\bweek\b|udacity|coursera|bootcamp|student|intern(ship)?\b|alumni|campus|universit|college|school|event|conference|\bfair\b|expo\b|summit|meetup|webinar|hackathon|ignite|associat|society|diversity|women|veteran|military|referr|employee|recruit|agency|headhunter|linkedin|social|facebook|twitter|instagram|youtube|tiktok|weibo|wechat|xing|glassdoor|indeed|monster|\bdice\b|ziprecruiter|handshake|kaggle|newspaper|magazine|radio|television|\btv\b|billboard|\bprint\b|e-?mail|text message|\bsms\b|word of mouth|friend|colleague|family", re.I)
AI_Q = re.compile(r"ai policy|use of ai|ai assistance|ai tools? (in|during)|without (the use of )?ai|ai agent|are you an ai|(did|have) you use(d)? (any )?ai", re.I)
AI_PLEDGE = re.compile(r"agree (not to|to not) use (artificial intelligence|\bai\b|generative ai)|agree (not to|to not) (utilize|leverage|employ) (any )?(artificial intelligence|\bai\b|generative ai|ai tools).{0,60}(interviews?|assessments?)|not (to )?use (artificial intelligence|\bai\b|generative ai|ai tools) (during|in|for) (your |the |any )?(interviews?|assessments?|skills? test)|complete all interviews( and assessments)? through my own independent work", re.I)   # 10-09 applicant: Yes, the applicant agrees not to use AI in interviews (apply.py rule answers it)
AI_EXP = re.compile(r"experience building or implementing ai-assisted analytics|experience (designing|building|developing|deploying|with|in)\b[^?]{0,40}\bai agents?|ai agents? (development )?experience", re.I)   # a factual experience question (resume: Hyperion AI agentic platform), not an AI-use declaration
AI_CONSENT = re.compile(r"hiredscore|ai-assisted review|harness the power of artificial intelligence|consent to the use of ai on this (job )?application|we analy[sz]e your application|ai-powered talent matching|(ai|artificial intelligence|automated) tools? to (help with the initial screening|review your application|assess how your|assist in reviewing applications)|initial screening of resumes|in the application screening process|transcri|note-?tak|summar(y|ies) of (your|the) interview|record(ing)? (of )?(your|the) interview|interview (notes|recordings?)|consent to the use of (ai|artificial intelligence)( tools)? (for|in|to) (evaluat|review|assess|screen)|tools to assist in the evaluation of (job )?applications|uses ai-based tools in the recruitment|consent to the use of (ai|artificial intelligence) in the (recruitment|hiring|application) process|retain\w* and us\w* my application data .{0,160}ai-powered|i consent to [\w&.' -]{1,40} using (these |its |our |the )?(ai|artificial intelligence|automated)( tools)? to (screen|review|evaluat|assess)|(consent|authori[sz]\w*|permission)\b.{0,120}\binterview|\binterview\w*\b.{0,160}\b(consent|authori[sz]\w*|permission)", re.I)   # the company's own AI note-taker: a consent the rules answer   # applicant 2026-10-30: 'I consent to AI Interviews, no problem' (AI note-taking / transcription / AI-led interviews)
# details of a former job at this company (after "previously worked here? Yes"): the applicant's old work email, employee ID or manager
# are not in the profile, and the generic e-mail / name rules must never answer them with the applicant's personal details
FORMER_JOB_Q = re.compile(r"\b(work|company|business|corporate|employee|office|former|previous|prior)\b.{0,20}\be-?mail|\be-?mail\b.{0,40}\b(while|when)\b|\bwas your\b.{0,30}\b(e-?mail|employee|id|manager|supervisor)|(former|previous|prior) (employee|worker) (id|number)|employee (id|number)", re.I)
# 'Is your work authorization based on your status as a spouse of an H-1B ...?': the applicant is a US citizen, so a
# generic 'work authorization -> Yes' rule must never claim a visa-based status (Snap); such a Yes is left for the applicant
VISA_STATUS_Q = re.compile(r"\b(based on|because of|by virtue of|derived from|depend\w* on|through|status as)\b.{0,60}\b(spouse|dependent|h-?1b|h-?4|l-?1|l-?2|e-?[1-3]|f-?1|j-?1|opt|cpt|ead|tn|visa|asylum|refugee|daca|tps)\b", re.I)
# 'Do you currently live within commutable distance to the office ...?' names no place, so the rules' 'lives somewhere
# else -> No' answer does not apply (PayPal San Jose, Snap Palo Alto: the applicant lives in Santa Clara): left for the applicant
COMMUTE_Q = re.compile(r"^(?!.*\b(can meet|able to meet|meet these requirements|willing to relocate|intend to relocate|or relocate|able to relocate|open to relocat\w*|relocation|acknowledge)\b).*\b(live|living|reside|residing|located|based)\b.{0,30}\b(within|in|near|to)\b.{0,50}\b(commut\w*|the office|office location|the location|this location|job location|advertised|listed|(the|our|designated|nearest|assigned|aligned)\b.{0,40}\b(office|hub|site|location))", re.I)
def usable(texts, label):
    """Option texts with the ones the applicant must never pick blanked out: referral / recruiter / event / university /
    LinkedIn sources, 'I identify as a veteran ...' (he is not a veteran), and 'Yes, I have a disability'."""
    out = mask_hear(texts, label)
    if HEAR_Q.search(label or ""): out = ["" if HEAR_NOT.search(t or "") else t for t in out]
    if VET_Q.search(label or ""): out = ["" if VET_BAD.search(t or "") else t for t in out]
    if DIS_Q.search(label or "") and not DIS_EXCEPT.search(label or ""): out = ["" if DIS_BAD.search(t or "") else t for t in out]
    return out
BAD_SAVED = re.compile(r"\bwith (company |employer |visa )?sponsorship|\b(will|would|do) (need|require) (visa |employer |company )?sponsorship|\brequire[sd]? sponsorship", re.I)
MULTI_ALL = re.compile(r"select all (the )?(days|shifts)|(days|shifts) (you are|you're) (able|available) to work", re.I)
WEEKDAYS = re.compile(r"monday|tuesday|wednesday|thursday|friday|weekdays?|mon-fri|monday ?- ?friday", re.I)
DAY_SHIFTS = re.compile(r"\bday\b|first|1st|morning|business hours|standard|regular|daytime|8 ?(am|a\.m\.)|9 ?(am|a\.m\.)", re.I)
ETH_NOT = re.compile(r"\(\s*not\s+(hispanic|latin[aoxe]?)[^)]*\)|,\s*not\s+(hispanic|latin[aoxe]?)(\s+or\s+(latin[aoxe]?|hispanic))?\b", re.I)   # 'Asian (Not Hispanic or Latino)' names a race, it is not a negated answer (Home Depot, CrowdStrike, Thermo Fisher Oct 16)
def relabel_demo(f):
    """2026-11-10 (Zelis): a race / ethnicity listbox labelled only 'Please check the appropriate box below.' is recognised by its
    field id (personalInfoUS--ethnicity), so the ethnicity rules answer it."""
    ids = (f.get("fkit") or "") + " " + (f.get("id") or "")
    if re.search(r"ethnicity|\brace\b|personalInfoUS--race", ids, re.I) and not re.search(r"ethnic|\brace\b|racial", f.get("label") or "", re.I):
        return dict(f, label="Ethnicity")
    return f
NEG_OPT = re.compile(r"^\s*no\b|\bnot\b|\bdon'?t\b|\bdo not\b|\bdisagree|\bdecline|\bnever\b", re.I)   # not "without": 'Yes, without sponsorship' is a positive answer
def rank(texts, prefs, label, strict=None, exact=False):
    """Index of the first option matching the earliest preference (veteran options: exact or leading matches only, so
    'Not a protected veteran' can never match inside 'I identify as a veteran, just not a protected veteran').
    exact: the option must equal the preference (search prompts, where the rules' 'Engineering' must never pick
    'Aerospace Engineering')."""
    u0 = usable(texts, label)
    strict = bool(VET_Q.search(label or "")) if strict is None else strict
    for p in prefs or []:
        # a positive preference ('Agree', 'Yes') never picks a negated option ('No, I do not agree')
        u = [t if not (t and NEG_OPT.search(ETH_NOT.sub("", t)) and not NEG_OPT.search(p)) else "" for t in u0]
        if exact: k = next((i for i, t in enumerate(u) if t and norm(t) == norm(p)), None)
        elif strict: k = next((i for i, t in enumerate(u) if t and _match(re.sub(r"^\s*\d+\s*[-.):]\s*", "", t), p, True)), None)   # '6 - Not a Protected Veteran (...)': the numbering never blocks a leading match
        else: k = best_index(u, p)
        if k is not None: return k
    return None
def prefs_for(label):
    v = choice_for(label)
    if VET_Q.search(label or "") and v != ["__ASK__"]:
        return VET_PREFS + [p for p in (v or []) if p not in VET_PREFS and not VET_BAD.search(p)]
    return v
def phone_rank(texts):
    """Phone Device Type: the applicant's number is his mobile: Mobile / Cell (also 'Home Cellular'), never a work line."""
    good = [i for i, t in enumerate(texts) if re.search(r"mobile|cell", t or "", re.I) and not re.search(r"work|business|office|fax|pager", t or "", re.I)]
    if good: return min(good, key=lambda i: (0 if re.fullmatch(r"(personal )?(mobile|cell|cellular)( phone)?", texts[i].strip(), re.I) else 1, i))
    return next((best_index(texts, p) for p in ("Home", "Personal") if best_index(texts, p) is not None), None)
STOP_WORDS = {"inc", "inc.", "llc", "ltd", "corp", "corp.", "corporation", "company", "co", "co.", "group", "the", "technologies", "technology", "software", "systems", "holdings", "plc", "international", "&"}
def company_tokens(company, url=""):
    words = [w for w in re.findall(r"[a-z0-9&.]+", re.sub(r"\(.*?\)", "", (company or "").lower())) if w not in STOP_WORDS]
    toks = {norm("".join(words))} | {norm(w) for w in words if len(norm(w)) >= 4}
    t = norm(tenant_of(url)) if url else ""
    if len(t) >= 4: toks.add(t)
    return {x for x in toks if len(x) >= 3}
SITE = re.compile(r"\.com\b|\.co\b|web ?site|\bcareers?\b( (site|page|portal|web ?site|home ?page))?\s*$|\bcareers? (site|page|portal|web ?site)\b|\bjobs? (site|page|portal)\b|\bsite\b|\bportal\b|\bweb\b|\bhome ?page\b", re.I)
LINKEDIN_SRC = re.compile(r"\blinked ?in\b", re.I)   # the applicant's real source (the applicant's answer, 2026-10-07): LinkedIn, never a LinkedIn recruiter / InMail
SOURCE_SITE = "linkedin"   # per job (run_one): 'indeed' / 'dice' for roles found on Indeed / Dice, else 'linkedin'
def hear_score(t, toks, cat=""):
    """The real source first: LinkedIn (or Indeed for Indeed-found roles) 120; a generic job-board item 60; a generic
    social-media item 50 (LinkedIn roles); 'Other' 20; anything else 0 - never the company website / careers page
    (not where the applicant found the role), a referral, recruiter, event or university."""
    tl = re.sub(r"^[^a-z0-9]+", "", (t or "").strip().lower())   # Kohl's lists items as '*linkedin', '*other'
    if not tl: return 0
    if SOURCE_SITE == "company":   # found on the company's own careers site: that item is the true source
        return 0 if LINKEDIN_SRC.search(tl) else _old_hear_score(t, toks, cat)
    src = re.compile(r"\bindeed\b", re.I) if SOURCE_SITE == "indeed" else (re.compile(r"\bdice\b", re.I) if SOURCE_SITE == "dice" else LINKEDIN_SRC)
    bad = re.search(r"recruit|inmail|message|referr|employee|learning|event|fair", tl)
    if src.search(tl) and not bad: return 120
    if src.search(cat or "") and not bad and re.search(r"^(job (board|posting|post|ad)s?|posting|other|website)$", tl): return 110   # 'LinkedIn > Job Posting'
    if re.search(r"^(online |internet )?(job ?boards?|job postings?|job post site|job sites?|job search (site|engine)s?|job boards?/websites?|online job (board|posting)s?)$", tl): return 60
    if re.search(r"^job (adverts?|advertisements?|ads?)( ?/ ?job ?boards?)?$", tl): return 60   # Expedia 'Job Advert/Job Board' (LinkedIn is one)
    if re.search(r"^(internet|online)\s*[-\u2013:/]\s*job (boards?|sites?|search)", tl) and not bad: return 60   # CVS 'Internet - Job Boards/Search Engines' (LinkedIn is one)
    if SOURCE_SITE == "linkedin" and re.search(r"^social( media| networks?| networking( sites?)?)?$", tl): return 50
    if SOURCE_SITE == "linkedin" and re.search(r"\bsocial (media|network)", tl) and not bad: return 45   # 'Saw ICF on social media' (LinkedIn is a social network)
    if SOURCE_SITE == "linkedin" and re.search(r"^browsing the internet$|^internet( search)?$|^online( search)?$", tl): return 30
    # 2026-12-20: KLA lists "Job Board > Job Board: Other" (no Dice / Indeed item): the role was found on a job board that is
    # not listed, so the job board's own "Other" item is the true source (above a bare "Other", below a generic job-board item)
    if (re.search(r"^(online |internet )?job ?(boards?|sites?|postings?)\s*[:\-\u2013/>]\s*other\b", tl)
            or (re.search(r"^(online |internet )?job ?(boards?|sites?|postings?)$", (cat or "").strip().lower()) and re.search(r"^other\b", tl))) and not bad: return 55
    if re.search(r"^other\b|not listed", tl) and not re.search(r"recruit|referr|employee|event", cat or "", re.I): return 20
    return 0
def _old_hear_score(t, toks, cat=""):
    """How well a 'How did you hear about us?' item describes the applicant's real source, the company's own careers site:
    100 names the company's website / careers site (NVIDIA.COM), 90 a generic careers site or company website, 60 a plain
    website / internet item, 40 a generic job-board item, 20 'Other'; 0 is never picked (referral, recruiter, event,
    university, LinkedIn, a named job board or social network, a programme, ...)."""
    tl = re.sub(r"^[^a-z0-9]+", "", (t or "").strip().lower())
    if tl and LINKEDIN_SRC.search(tl) and not HEAR_BAD.search(tl) and not re.search(r"recruit|inmail|message|referr|employee|learning", tl): return 110   # 'LinkedIn', 'Job Board > LinkedIn', 'Social Media - LinkedIn'
    if not tl or HEAR_BAD.search(tl) or HEAR_NOT.search(tl): return 0
    webcat = bool(re.search(r"web|site|career|internet|online", cat or "", re.I))
    web = SITE.search(tl) or webcat   # a site, not just 'career': 'Adobe Career Academy' is a programme
    if toks and any(k in norm(tl) for k in toks) and web: return 100 if (not cat or webcat) else 85   # 85: e.g. 'Talent Community > Cohesity Careers'
    if re.search(r"(company|corporate|employer|organi[sz]ation)('?s)? ?(career|careers|jobs?|web ?site|site|page|portal)|careers? ?(web ?site|site|page|portal|section)|^careers?$", tl): return 90
    if re.search(r"\b(jobs?|careers?) (page|section|site|board)\b.{0,30}\b(your|our|the company.?s|company) (web ?site|site)|\b(your|our|the company.?s) (careers? |jobs? )?(web ?site|site|page)\b", tl): return 90   # 'Jobs page on your website'
    if re.search(r"^(the )?(web ?site|internet|online|web|internet search|online search|web search)$", tl): return 60   # never a named search engine (Google/Bing): not where the applicant found it
    if re.search(r"^(online )?(job board|job boards|job posting|job postings|job post site|job site|job search site)$", tl): return 40
    if re.search(r"^other\b|not listed", tl) and (not cat or re.search(r"other|web|site|internet|online", cat, re.I)): return 20
    return 0
def cat_rank(c, toks=()):
    """Which categories of a source tree may hold the company's careers site: website-like first, then company-named
    ('Company Marketing', 'Cohesity Talent Community'), then 'Other', then job boards (only generic items count there)."""
    if LINKEDIN_SRC.search(c) and not HEAR_BAD.search(c): return 0
    if re.search(r"social|job ?boards?|recruiting (boards?|sites?|websites?)|online job|job posting|internet|online", c, re.I) and not re.search(r"recruiter|referr|employee|event|fair|agency", c, re.I): return 0   # where 'LinkedIn' usually sits ('Recruiting Boards' = job boards)
    if HEAR_BAD.search(c) or HEAR_NOT.search(c): return 9
    if re.search(r"web|site|career|internet|online|search", c, re.I): return 1
    if re.search(r"company|corporate", c, re.I) or any(k in norm(c) for k in toks): return 1
    if re.search(r"other", c, re.I): return 2
    if re.search(r"job|posting|advert", c, re.I): return 3
    return 9

# ---- Workday widgets
SKILL_TAGS = ["Python", "Java", "C++", "Rust", "Amazon Web Services", "Kubernetes", "Machine Learning", "Software Architecture", "Distributed Systems", "Microservices", "Apache Kafka", "Terraform", "Engineering Management", "Software Engineering", "Cloud Computing", "SQL", "Artificial Intelligence"]
SKILL_ALIASES = {"Amazon Web Services": ["Amazon Web Services (AWS)", "AWS"], "Machine Learning": ["Machine Learning (ML)"], "Artificial Intelligence": ["Artificial Intelligence (AI)"], "Software Architecture": ["Software Architectures"], "Apache Kafka": ["Kafka"], "SQL": ["SQL (Structured Query Language)"]}
LISTBOX_OPT = '[role="listbox"]:not([data-automation-id="selectedItemList"]) [role="option"]:visible:not([aria-disabled="true"])'
async def listbox_choose(page, button, ranker, typeahead=""):
    """Workday single-select (button[aria-haspopup=listbox]): open it, click the option ranker(texts) names, and verify
    the button now shows it. The options are the popup's own list, never the selected-item pills of other prompts."""
    try:
        await button.scroll_into_view_if_needed(timeout=3000); await button.click(timeout=4000)
        opts = page.locator(LISTBOX_OPT)
        for attempt in range(2):   # some lists load their options slowly: wait longer, then reopen once
            for _ in range(20 if attempt else 12):
                await page.wait_for_timeout(300)
                if await opts.count(): break
            if await opts.count(): break
            await page.keyboard.press("Escape"); await page.wait_for_timeout(800)
            await button.click(timeout=4000)
        if not await opts.count():   # nothing opened: note what the button and the page show, for a fix
            try:
                LB_ERR.append("no options; button=" + (await button.evaluate("b=>b.outerHTML.slice(0,260)")) + " lists=" + json.dumps(await page.evaluate(
                    "()=>[...document.querySelectorAll('[role=\"listbox\"]')].map(l=>[l.getAttribute('data-automation-id'),l.querySelectorAll('[role=\"option\"]').length,!!l.offsetParent,(l.innerText||'').replace(/\\s+/g,' ').slice(0,60)])"))[:500])
                await page.screenshot(path=f"{OUT}/lbprobe_{int(time.time())}.png")
            except Exception as e: LB_ERR.append(f"probe failed: {type(e).__name__}")
        texts = [(await opts.nth(i).inner_text()).strip() for i in range(min(await opts.count(), 400))]
        k = ranker(texts)
        if k is None and typeahead:   # a long list may render only part of its options: jump by typing
            await page.keyboard.type(typeahead[:8], delay=60); await page.wait_for_timeout(700)
            texts = [(await opts.nth(i).inner_text()).strip() for i in range(min(await opts.count(), 400))]
            k = ranker(texts)
        if k is None:
            await page.keyboard.press("Escape"); return None, texts
        await opts.nth(k).scroll_into_view_if_needed(timeout=2000); await opts.nth(k).click(timeout=4000)
        for _ in range(8):   # some tenants re-render the form after each answer: the button shows the choice only after a moment
            await page.wait_for_timeout(400)
            bt, ot = norm((await button.inner_text()).strip()), norm(texts[k])
            if bt == ot or (len(bt) >= 6 and (ot.startswith(bt) or bt.startswith(ot))): return texts[k], texts   # CrowdStrike: the option adds a 'Region specific: ...' line the button does not show
        try: LB_ERR.append("clicked option %d but the button shows: %s" % (k, (await button.inner_text()).strip()[:160]))   # 2026-12-26 Shipt: why a found option did not stick
        except Exception: pass
        return None, texts
    except Exception as e:
        LB_ERR.append(f"{type(e).__name__}: {str(e).splitlines()[0][:120] if str(e) else ''}")
        try: await page.keyboard.press("Escape")
        except Exception: pass
        return None, []
LB_ERR = []   # why a listbox could not be opened (reported with the field it belonged to)
async def input_label(inp):
    # the label for= the input, else the enclosing label, else the nearest ancestor (up to 4 levels) with a short text
    try: return (await inp.evaluate("(el)=>{const l=el.id&&document.querySelector('label[for=\"'+CSS.escape(el.id)+'\"]'); if(l&&l.innerText.trim()) return l.innerText.replace(/\\s+/g,' ').trim(); const c=el.closest('label'); if(c&&c.innerText.trim()) return c.innerText.replace(/\\s+/g,' ').trim(); let p=el.parentElement; for(let i=0;i<4&&p;i++){const t=(p.innerText||'').replace(/\\s+/g,' ').trim(); if(t&&t.length<260) return t; p=p.parentElement;} return '';}"))
    except Exception: return ""
async def set_check(inp, on):
    page = inp.page
    try:
        if await inp.is_checked() == on: return True
    except Exception: pass
    rid = None
    try: rid = await inp.get_attribute("id")
    except Exception: pass
    # several ways to toggle a Workday checkbox, trying each until is_checked() agrees (its React widget ignores some)
    async def checked():
        try: return await inp.is_checked()
        except Exception: return None
    attempts = []
    # a native DOM click on the (often visually-hidden) input fires React's handler and toggles it — the most reliable (proven on Adobe's T&C box)
    attempts.append(lambda: inp.evaluate("(el)=>el.click()"))
    if rid: attempts.append(lambda: page.locator(f'label[for="{rid}"]').first.click(timeout=2500))
    # the visible Workday checkbox is usually a sibling/wrapper, not the (hidden) input
    attempts.append(lambda: inp.evaluate("(el)=>{const w=el.closest('[data-automation-id]')||el.parentElement; (w||el).click();}"))
    attempts.append(lambda: inp.click(force=True, timeout=2500))
    attempts.append(lambda: _mouse_click(page, inp))
    attempts.append(lambda: inp.set_checked(on, force=True, timeout=2500))
    for act in attempts:
        try: await act()
        except Exception: continue
        await page.wait_for_timeout(300)
        if await checked() == on: return True
    return await checked() == on
async def _mouse_click(page, inp):
    b = None
    try: b = await inp.bounding_box()
    except Exception: pass
    if not b or b.get("width", 0) < 2:   # the input is visually hidden: click its visible wrapper instead
        try:
            h = await inp.evaluate_handle("(el)=>el.closest('[data-automation-id]')||el.parentElement")
            b = await h.as_element().bounding_box() if h.as_element() else None
        except Exception: b = None
    if b and b.get("width", 0) >= 2: await page.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
async def pick_radio(page, box, ranker):
    radios = box.locator('input[type="radio"]'); n = await radios.count()
    texts = [await input_label(radios.nth(i)) for i in range(n)]
    k = ranker(texts)
    if k is None: return None
    return texts[k] if await set_check(radios.nth(k), True) else None
async def checkbox_choose(page, box, ranker):
    """A group of checkboxes answering one question: tick exactly the one the rules name, untick any other."""
    boxes = box.locator('input[type="checkbox"]'); n = await boxes.count()
    texts = [await input_label(boxes.nth(i)) for i in range(n)]
    k = ranker(texts)
    if k is None: return None
    for i in range(n):
        await set_check(boxes.nth(i), i == k)
    return texts[k] if await boxes.nth(k).is_checked() else None
async def menu_items(page):
    """Visible items of an open Workday prompt: (locator, texts, has-sub-list flags)."""
    loc = page.locator('[data-automation-id="menuItem"][role="option"]:visible')
    texts, subs = [], []
    for i in range(min(await loc.count(), 150)):
        try: t, c = await loc.nth(i).evaluate("e=>[e.innerText.trim(), (e.querySelector('[data-uxi-multiselectlistitem-hassidecharm]')||{getAttribute:()=>'false'}).getAttribute('data-uxi-multiselectlistitem-hassidecharm')==='true']")
        except Exception: t, c = "", False
        texts.append(t); subs.append(c)
    return loc, texts, subs
async def menu_scan(page):
    """All items of the open prompt level, scrolling a virtualised list (Workday renders ~14 rows at a time)."""
    seen, subs = [], {}
    for _ in range(25):
        loc, texts, sb = await menu_items(page)
        new = [t for t in texts if t and t not in subs]
        for t, c in zip(texts, sb):
            if t and t not in subs: seen.append(t); subs[t] = c
        if not new or not texts: break
        moved = await loc.nth(len(texts) - 1).evaluate("e=>{let p=e.parentElement; while(p && !(p.scrollHeight>p.clientHeight+4 && /(auto|scroll)/.test(getComputedStyle(p).overflowY))) p=p.parentElement; if(!p) return false; const t=p.scrollTop; p.scrollTop=t+p.clientHeight*0.8; return p.scrollTop!==t;}")
        if not moved: break
        await page.wait_for_timeout(400)
    return seen, [subs[t] for t in seen]
async def menu_wait(page, title_rx=None, before=None, secs=12):
    """Wait until the open prompt shows items: at the level whose title matches title_rx (a category name, 'Search
    Results'), or a list different from `before`. Right after sign-in Workday can take seconds to load a level."""
    end = time.time() + secs
    while time.time() < end:
        _, texts, _ = await menu_items(page)
        tl = page.locator(f'{A("promptTitle")}:visible')
        try: title = (await tl.first.inner_text(timeout=500)).strip() if await tl.count() else ""
        except Exception: title = ""
        if title_rx and re.search(r"no match", title, re.I): return True
        if texts and (not title_rx or re.search(title_rx, title, re.I)) and (before is None or texts != before): return True
        await page.wait_for_timeout(300)
    return False
async def menu_click(page, item):
    """Click the item with this exact text at the open prompt level (scrolling a virtualised list to reach it); for a
    category, wait until its sub-list has loaded."""
    for _ in range(25):
        loc, texts, subs = await menu_items(page)
        if item in texts:
            k = texts.index(item)
            await loc.nth(k).click(timeout=4000)
            if subs[k]: await menu_wait(page, title_rx="^" + re.escape(item) + "$")
            else: await page.wait_for_timeout(1200)
            return True
        if not texts: return False
        moved = await loc.nth(len(texts) - 1).evaluate("e=>{let p=e.parentElement; while(p && !(p.scrollHeight>p.clientHeight+4 && /(auto|scroll)/.test(getComputedStyle(p).overflowY))) p=p.parentElement; if(!p) return false; const t=p.scrollTop; p.scrollTop=t+p.clientHeight*0.8; return p.scrollTop!==t;}")
        if not moved: return False
        await page.wait_for_timeout(400)
    return False
async def prompt_selected(box):
    try: return [t.strip() for t in await box.locator(A("selectedItem")).all_inner_texts()]
    except Exception: return []
async def prompt_clear(page, box):
    for _ in range(6):
        x = box.locator(A("DELETE_charm"))
        if not await x.count(): return
        try: await x.first.click(timeout=3000)
        except Exception: return
        await page.wait_for_timeout(600)
async def prompt_open(page, box, query=""):
    """Open a prompt at its top level (or at the search results for query). Returns the items Workday selected by
    itself: a search with a single result is selected on Enter, and callers must accept or remove that selection."""
    inp = box.locator("input").first
    before = await prompt_selected(box)
    try: await page.keyboard.press("Escape")
    except Exception: pass
    await page.wait_for_timeout(300)
    await inp.scroll_into_view_if_needed(timeout=3000)
    try: await inp.click(timeout=3000)
    except Exception:   # a selected item's pill can cover the input
        try: await box.locator(A("promptIcon")).first.click(timeout=3000)
        except Exception: await inp.focus()
    await inp.fill("")
    if query:
        await inp.type(query[:40], delay=25); await inp.press("Enter")
        end = time.time() + 12
        while time.time() < end:
            now = await prompt_selected(box)
            if now != before: await page.wait_for_timeout(500); return [x for x in await prompt_selected(box) if x not in before]
            if await menu_wait(page, title_rx=r"search results|no match", secs=0.6): return []
        return []
    await menu_wait(page)
    for _ in range(3):
        back = page.locator(f'{A("backButton")}:visible')
        if not await back.count(): break
        _, prev, _ = await menu_items(page)
        await back.first.click(timeout=2000); await menu_wait(page, before=prev)
    return []
async def prompt_choose(page, box, prefs, label, searches=None):
    """A flat Workday prompt (search box + items): search, click the leaf the rules prefer, verify it is selected."""
    for q in (searches or prefs[:3]):
        try:
            auto = await prompt_open(page, box, q)
            if auto:   # Workday selected the lone search result itself: kept only when the rules name it exactly
                if rank(auto, prefs, label, exact=True) is not None: await page.keyboard.press("Escape"); return auto[0]
                await prompt_clear(page, box); continue
            loc, texts, subs = await menu_items(page)
            k = rank([t if not c else "" for t, c in zip(texts, subs)], prefs, label, exact=True)
            if k is None: continue
            want = texts[k]
            await loc.nth(k).click(timeout=4000); await page.wait_for_timeout(1200)
            await page.keyboard.press("Escape"); await page.wait_for_timeout(300)
            sel = [norm(x) for x in await prompt_selected(box)]
            if norm(want) in sel: return want
            if sel: await prompt_clear(page, box)
        except Exception:
            continue
    try: await page.keyboard.press("Escape")
    except Exception: pass
    return None
async def hear_choose(page, box, job):
    """'How Did You Hear About Us?': often a tree (NVIDIA: Associations, Event/Conference, Job Board, Social Media,
    University, Website > AI Residency Program / NVIDIA.COM / Udacity). The applicant found the job on the company's own
    careers site, so: the item naming the company's website or careers site, else a generic careers-site / website item,
    else 'Other' (hear_score). Never the first item of a sub-list, and never a referral, recruiter, event, university,
    LinkedIn or other specific source. Verified by the field's selected item."""
    toks = company_tokens(job.item.get("company"), job.url)
    await prompt_clear(page, box)
    await prompt_open(page, box)
    top, subs = await menu_scan(page)
    cands = [(hear_score(t, toks), [t]) for t, c in zip(top, subs) if not c]
    best = max(cands, default=(0, None), key=lambda x: x[0])
    if best[0] < 120:   # the real source (120) first; else a generic job board / social / Other
        for cat in sorted([t for t, c in zip(top, subs) if c and cat_rank(t, toks) <= 3], key=lambda c: cat_rank(c, toks)):
            await prompt_open(page, box)
            if not await menu_click(page, cat): continue
            items, isub = await menu_scan(page)
            job.report.setdefault("source_options", {})[cat[:40]] = items[:30]
            cands += [(hear_score(t, toks, cat), [cat, t]) for t, c in zip(items, isub) if not c]
            best = max(cands, default=(0, None), key=lambda x: x[0])
            if best[0] >= 120: break
    if best[0] < 120:   # a long or oddly grouped tree: search for the real source by name
        for q in (["Indeed"] if SOURCE_SITE == "indeed" else ["Dice"] if SOURCE_SITE == "dice" else ["LinkedIn"]):
            auto = await prompt_open(page, box, q)
            if auto: await prompt_clear(page, box)   # a lone result Workday selected by itself: scored like the others
            _, res, rsub = await menu_items(page)
            res, rsub = (auto, [False] * len(auto)) if auto else (res, rsub)
            cands += [(hear_score(t, toks), ["", q, t]) for t, c in zip(res, rsub) if not c and hear_score(t, toks) >= 110]
            best = max(cands, default=(0, None), key=lambda x: x[0])
            if best[0] >= 110: break
    job.report.setdefault("source_options", {})["top"] = top[:40]
    if best[0] <= 0:
        await page.keyboard.press("Escape"); return None
    path = best[1]
    if len(path) == 3:
        auto = await prompt_open(page, box, path[1])
        ok = bool(auto) or await menu_click(page, path[2])
    elif len(path) == 2: await prompt_open(page, box); ok = await menu_click(page, path[0]) and await menu_click(page, path[1])
    else: await prompt_open(page, box); ok = await menu_click(page, path[0])
    try: await page.keyboard.press("Escape")
    except Exception: pass
    await page.wait_for_timeout(300)
    sel = await prompt_selected(box)
    if not (ok and len(sel) == 1 and norm(sel[0]) == norm(path[-1])):
        if sel: await prompt_clear(page, box)   # never leave an item selected that was not the one chosen
        return None
    job.report["source_options"]["picked"] = (f"search '{path[1]}' > " if len(path) == 3 else "") + " > ".join(path if len(path) < 3 else path[2:])
    return path[-1]
async def set_date(page, box, month=None, day=None, year=None):
    """Workday date widget (MM / DD / YYYY spin buttons); fills the sections the widget has and reads them back. The
    spin-button inputs sit hidden under their display text, so each is focused and typed into from the keyboard."""
    for aid, v in (("dateSectionMonth-input", month and f"{month:02d}"), ("dateSectionDay-input", day and f"{day:02d}"), ("dateSectionYear-input", year and str(year))):
        loc = box.locator(A(aid))
        if not (v and await loc.count()): continue
        try:
            try: await box.locator(A(aid.replace("-input", "-display"))).first.click(timeout=2000)
            except Exception: pass
            await loc.first.focus(); await page.keyboard.type(v, delay=80); await page.wait_for_timeout(200)
        except Exception: pass
    try: await page.keyboard.press("Tab")   # blur commits the typed sections (10-15 Deckers / Risepoint: the date showed but read as empty)
    except Exception: pass
    await page.wait_for_timeout(300)
    try: shown = [t.strip() for t in await box.locator('[data-automation-id$="-display"]').all_inner_texts()]
    except Exception: shown = []
    return "/".join(shown) if shown and all(t.isdigit() for t in shown) else None
TODAY_Q = re.compile(r"today|signature date|date signed|^(\d+\s*[.)]\s*)?date\s*:?\s*\*?$|^signed on|date of signature|by entering the date below you (have )?acknowledg")   # The RealReal: dated acknowledgement of the invention-disclosure condition
async def date_field(page, box, lab):
    """Today's date on signature / 'today's date' fields (Self Identify form); any other date is left for the applicant.
    Workday checks it against the browser's clock (the context's America/Los_Angeles time zone)."""
    # Workday checks 'today' against the browser's clock (America/Los_Angeles here), not UTC: take the date from the page
    try:
        mo, dy, yr = await page.evaluate("()=>{const d=new Date();return [d.getMonth()+1,d.getDate(),d.getFullYear()]}")
        today = datetime.date(yr, mo, dy)
    except Exception:
        from zoneinfo import ZoneInfo   # 2026-11-01: was a fixed UTC-7, wrong after daylight saving ends
        today = datetime.datetime.now(ZoneInfo("America/Los_Angeles")).date()
    if re.search(r"previous|prior|former|formerly|employment (start|end) date|date of (hire|separation|termination)|(start|end) date of (your )?(previous|prior|last) employment", (lab or "").lower()):
        return None   # 'Previous First American employment start date' (10-16 got 10/19/2026): a past-employment date, never a start date
    if re.search(r"anticipated eligibility (time|date)|eligib\w* (time|date) for employment|(desired|preferred|earliest|available|availability|possible) (start|starting) date|earliest date .{0,40}\bstart|start date|date (you are|you\'re) available|earliest availability|availability to (start|begin|join)|available to (start|begin|join)|when (can|could) you (start|begin|join)|what date would you be able to (start|begin|join)|date (would|could|can) you (be able to )?(start|begin|join)", (lab or "").lower()):
        d = today + datetime.timedelta(days=3)   # applicant (2026-10-01): available immediately; a few days out keeps the date valid
        return await set_date(page, box, d.month, d.day, d.year)
    if not TODAY_Q.search((lab or "").strip().lower()): return None
    d = today
    return await set_date(page, box, d.month, d.day, d.year)

TYPED_SIGN_Q = re.compile(r"by typing (my|your) (full |legal )?name|typ(e|ing) (in )?(your|my) (full |legal )?name (as|to) (an? |your |my )?(acknowledg|confirm|consent|agree|attest|accept)|typ(e|ing) (in )?(your|my) (full |legal )?name (below|here|in the (box|field)|as (your|my|an?) (electronic |e-)?signature|to sign)|name (typed )?(below|here) (serves|acts|constitutes|will serve) as (my|your|an?) (electronic |e-|legal )?signature|\belectronic signature\b|\be-?signature\b", re.I)   # 2026-12-18 (ModMed); 2026-12-19 (simPRO): "(Please type your full name as acknowledgement)"
TERMS_NEVER = re.compile(r"\barbitrat\w*|\bfinal and binding\b[^.]{0,80}\b(resolution|decision|determination|award|procedure)|\bbinding (dispute|grievance|resolution|alternative dispute)|waiv\w*[^.]{0,80}\b(jury|class[- ]action|collective action|right to (a )?(trial|sue))|jury[- ]trial waiver|class[- ]action waiver|\b(consent|agree|opt[- ]?in)\w*\b[^.]{0,200}\b((text|sms) messag\w*|sms)\b|\b((text|sms) messag\w*|sms)\b[^.]{0,200}\b(consent|agree|opt[- ]?in)", re.I)   # 2026-12-29: also "final and binding resolution through the ... dispute resolution procedure"; 2026-12-28
def _sign_ok():
    """The applicant's own permission to sign applications for them: JOBS_DIR/sign_permission.json {"granted_at": ..., "words": their own words}. The file is written only after the applicant
    said yes (asked 2027-01-01; no answer yet). Without it every signature stays with the applicant. Arbitration, jury / class-action waivers, consent to text messages and statements
    about who wrote the application are never signed, with or without it."""
    try: d = json.load(open(os.path.join(JOBS_DIR, "sign_permission.json"))); return bool(d.get("granted_at") and d.get("words"))
    except Exception: return False
SIGN_OK = _sign_ok()
SIGN_BOX = re.compile(r"checking the box is equivalent to a handwritten signature|same authority as my original signature|equivalent to (my|a) (handwritten|written) signature|^\s*confirm consent\s*\*?\s*$", re.I)   # Crowe (Oct 17): a bare "Confirm Consent" box under the page's Terms and Conditions (accuracy, references, I-9, EEO)
NO_AI_CERT = re.compile(r"personally (completed|filled|prepared|written|wrote)|\b(did not|didn.t|have not|haven.t|never) (use|used|utilize|utilized)\b.{0,40}(\bai\b|artificial intelligence|generative|chatgpt)|(without|no) (the )?(use|help|assistance) of (any )?(ai\b|artificial intelligence|generative|chatgpt|automated tools)|my own (independent )?work|not (to )?(use|used) (any )?(ai\b|artificial intelligence|generative)", re.I)   # a no-AI / personally-completed certification is never signed by the bot
DISC = re.compile(r"non-?compete|non-?solicit|financial interest|conflict of interest|relatives?\b|related to|family member|government official|convicted|felony|i am (currently )?subject to|i (currently )?hold|yes, i (have|had) (a |an )?(disabilit|relative|family|conflict|financial|non-?compete|criminal|conviction)|^\s*i have a disability", re.I)   # 'Yes, I have read the Terms' is an acknowledgement, not a disclosure
ACK = re.compile(r"i (hereby )?(have read|acknowledge|agree|understand|consent|certify|confirm)|please confirm your consent|terms and conditions|privacy (notice|policy|statement)|^accept\*?$|i accept|by (selecting|checking|clicking) (the|this) (check)?box|(check|select|tick) (this|the) (check)?box to (confirm|agree|acknowledg|accept|consent|certif|indicate)|confirm the statement|you (hereby )?(declare|confirm|acknowledge|certify|agree) that you have read|read, understood,? and accepted|have read and accept(ed)? the", re.I)
ACK_TC = re.compile(r"^\s*acknowledged\s*\*?\s*$|^\s*(please )?(click|check|tick) (on )?the (check ?box|box) (below )?to continue\.?\s*\*?\s*$", re.I)   # 2026-12-07: bare terms boxes (Zillow "Acknowledged", Sands "Please click on the check box below to continue."): ticked only when ATTEST finds nothing on the page
# applicant 2026-12-16 ~12:00 AM PT, answering "May the bots tick boxes certifying your application is true and complete (Citi, GM,
# Target and others)?": "Tick certification boxes". A terms / acknowledgement box whose terms certify the application (true and
# complete, no conflicting obligations, release, verification authorization) is now ticked. Still never ticked here: e-signature
# boxes (SIGN_BOX), and terms that ask consent to AI / automated review of the application (Visa) - those stay with the applicant.
CERT_OK = os.environ.get("WD_CERT_OK", "1") != "0"
AI_REVIEW_CONSENT = re.compile(r"\b(ai|a\.i\.|artificial intelligence|automated (tools?|decision[- ]making|processing|means|systems?)|machine learning)\b[^.]{0,160}\b(review|screen|assess|evaluat|process|analy[sz])\w*\b[^.]{0,120}\b(application|candidacy|candidates?|applicants?)\b", re.I)
ATTEST = re.compile(r"\bi (hereby )?certify\b|\bcertif(y|ies) that (all|the)? ?(of )?(the )?(information|statements|answers)|represent and warrant|\battest(ation)?\b|true,? (correct|accurate),? and complete|true and (accurate|complete|correct)|correct, true and complete|true, complete and (accurate|correct)|(accurate|correct),? and complete|complete and (accurate|correct)|(accurate|correct|complete),? (true|accurate|correct),? and (complete|accurate|correct)|\bfalsif(y|ied|ication)\b|misrepresentation|release[sd]? .{0,80}\bliabilit|\bhereby authori[sz]e", re.I)
class Job:
    def __init__(self, item):
        self.item = item; self.tag = item["tag"]; self.url = item["url"]; self.title = item.get("title", "")
        self.report = {"tag": self.tag, "ats": "workday", "url": self.url, "submitted": False, "result": "", "answers": {}, "unanswered": [], "errors": [], "pages": []}
    def ans(self, label, val): self.report["answers"][label[:120]] = val

async def fill_field(page, job, f):
    """Answer one Workday field; returns the answer, or None when it stays empty (the rules have no answer: never guessed).
    An answer already present (a resumed draft, or the tenant's saved profile) is kept only when the rules agree with it."""
    fid, lab, kind, cur = f["id"], f["label"], f["kind"], (f["val"] or "").strip()
    key = lab or fid; low = key.lower()
    if re.search(r"veteranstatus", f"{fid} {f.get('fkit') or ''}", re.I) and not VET_Q.search(lab or ""):   # 2026-12-17 Rapid7: the veteran dropdown is labelled only 'Please make a selection:'
        key = f"veteran status ({lab or fid})"; low = key.lower()
    box = page.locator(f'[data-fkit-id="{f["fkit"]}"]' if f.get("fkit") else A(f"formField-{fid}")).first   # fkit ids are unique, formField ids can repeat
    btn = box.locator('button[aria-haspopup="listbox"]').first
    def keep(v):
        job.ans(key, v); return v
    def kept_unverified():
        if cur: job.report.setdefault("kept_unverified", {})[key[:120]] = cur; job.ans(key, cur)
        return cur or None
    async def text_to(v):
        inp = box.locator("textarea, input").first
        try:   # a numeric field (Workday numericInput / type=number, or one Workday rejected as a number on this step): the first number of the answer, digits only (e.g. the low end of the applicant's salary range)
            nk = getattr(job, "numeric_keys", set())
            if (await inp.get_attribute("type") or "") == "number" or (await inp.get_attribute("inputmode") or "") in ("numeric", "decimal") or "numeric" in (await inp.get_attribute("data-automation-id") or "").lower() or re.search(r"numeric|currency", fid, re.I) or await box.locator('[data-automation-id*="numeric" i], [data-automation-id*="currency" i]').count() or any(norm(k) and (norm(k) in norm(key) or norm(key) in norm(k)) for k in nk):
                m = re.search(r"\d[\d,]*(\.\d+)?", v or "")
                if m: v = m.group(0).replace(",", "")
        except Exception: pass
        if cur and norm(cur) == norm(v): return keep(cur)
        return keep(v) if await fill(page, inp, v) else None
    async def choose(prefs, strict=None, typeahead="", mlabel=None):
        # a draft's saved answer is kept only when it is not one the applicant would never give (needing sponsorship)
        saved_ok = False
        if cur and not BAD_SAVED.search(cur):
            c0 = [x.strip() for x in cur.split(";")][:1]
            ci = next((i for i, pv in enumerate(prefs) if rank(c0, [pv], mlabel or key, strict, exact=(kind == "prompt")) is not None), None)
            if ci == 0 or (ci is not None and kind != "listbox"): return keep(cur)
            saved_ok = ci is not None   # a listbox draft value matching only a later preference: look for a better option first
        r = lambda texts: rank(texts, prefs, mlabel or key, strict)
        if kind == "listbox":
            v, texts = await listbox_choose(page, btn, r, typeahead)
            if texts and re.search(r"ethnic|\brace\b|racial", key, re.I): job.report.setdefault("options", {})[key[:120]] = texts[:80]   # audit trail for the race/ethnicity pick
            if not v and saved_ok: return keep(cur)
            if not v and texts: job.report.setdefault("options", {})[key[:120]] = texts[:20]   # what the list offered, for a rule fix
        elif kind == "radio":
            v = await pick_radio(page, box, r)
            if not v:   # record what the radio buttons say, for a rule fix
                rb = box.locator('input[type="radio"]')
                job.report.setdefault("options", {})[key[:120]] = [await input_label(rb.nth(i)) for i in range(min(await rb.count(), 12))]
        elif kind == "checkbox":
            v = await checkbox_choose(page, box, r)
            if not v:   # record what the boxes say, for a rule fix
                cbs = box.locator('input[type="checkbox"]')
                job.report.setdefault("options", {})[key[:120]] = [f"{'[x] ' if await cbs.nth(i).is_checked() else ''}{await input_label(cbs.nth(i))}" for i in range(min(await cbs.count(), 40))]
        elif kind == "prompt":
            await prompt_clear(page, box)
            v = await prompt_choose(page, box, prefs, key)
        else: v = None
        return keep(v) if v else None
    # ---- a per-item "answers" override from the queue file (the applicant's explicit answer): wins over every rule and hold
    _ov = next((v for k, v in (job.item.get("answers") or {}).items() if k.lower() in low), None)
    if _ov is not None:
        _ovl = [_ov] if isinstance(_ov, str) else [str(x) for x in _ov]
        if kind == "checkbox" and f.get("nbox", 1) == 1 and re.search(r"^(check(ed)?|yes|i agree|i acknowledge|acknowledged?|agree|true)$", _ovl[0], re.I):
            cb = box.locator('input[type="checkbox"]').first
            if await set_check(cb, True): return keep("checked (applicant-authorized)")
        if kind in ("text", "textarea"): return await text_to(_ovl[0])
        v = await choose(_ovl)
        if v: return v
        job.report.setdefault("errors", []).append(f"override matched no option: {key[:80]}")
        return None
    # ---- a posted range that tops out below the applicant's $250,000 - $325,000: answer inside it ("pay_max" in the queue item)
    _pm = int(float(job.item.get("pay_max") or 0))
    if 0 < _pm < 325000 and kind in ("text", "textarea") and re.search(r"salary|compensation|\bpay\b|hourly rate|earnings", low) and "deferred" not in low and (re.search(r"desired|expect|requir|target", low) or (re.search(r"minimum|range|what", low) and not re.search(r"\bcurrent(ly)?\b|previous|most recent|\blast\b", low))):   # TD's label says "Compensation Expectations ... not your current ..."
        return await text_to(f"$250,000 - ${_pm:,}" if _pm >= 260000 else f"${min(_pm, 250000):,}")
    if 0 < _pm < 325000 and kind in ("listbox", "radio") and re.search(r"salary|compensation|\bpay\b", low) and re.search(r"desired|expect|requir|target", low) and "deferred" not in low \
       and not re.search(r"\bcurrent(ly)?\b|previous|most recent|\blast\b|disclos|acknowledg|align|comfortable|sponsor", low):   # 2026-12-31 Guidehouse: the same question as a menu of ranges ('$160,000 - $180,000' ...)
        v = await choose([f"__PAY__250000-{_pm}" if _pm >= 260000 else f"__PAY__{min(_pm, 250000) - 5000}-{min(_pm, 250000)}"])
        if v: return v
    # ---- the fixed My Information fields
    if re.search(r"firstname$", fid, re.I) or re.search(r"^(given|first) name", low): return await text_to(FIRST)
    if re.search(r"lastname$", fid, re.I) or re.search(r"^(family|last) name|^surname", low): return await text_to(LAST)
    if re.search(r"middlename$|preferredcheck$|addressline[2-9]$|extension$", fid, re.I) or re.search(r"^(phone )?extension\b|^middle name", low): return cur or None   # the phone extension label, not a question that mentions an 'extension'
    if re.search(r"addressline1$", fid, re.I): return await text_to(P.get("street") or "") if P.get("street") else (keep(cur) if cur else None)   # applicant (2026-09-30): (street address from the private profile)
    if re.search(r"(^|-|_)city$", fid, re.I): return await text_to("Santa Clara")
    if re.search(r"regionsubdivision1$", fid, re.I) or re.search(r"^county\b", low):   # County (Gap Inc. asks it): Santa Clara County
        return await text_to("Santa Clara") if kind in ("text", "textarea") else await choose(["Santa Clara", "Santa Clara County"], typeahead="Santa Clara")
    if re.search(r"postalcode$", fid, re.I): return await text_to(P.get("zip") or "")
    if re.search(r"phonenumber$", fid, re.I): return await text_to(re.sub(r"\D", "", P["phone"])[-10:])
    if re.search(r"phone(device)?type$", fid, re.I) or re.search(r"phone device type", low):
        if re.search(r"mobile|cell", cur, re.I): return keep(cur)
        v, _ = await listbox_choose(page, btn, phone_rank)
        return keep(v) if v else (keep(cur) if cur else None)
    if re.search(r"countryphonecode$", fid, re.I):
        if re.search(r"united states|\(\+1\)", cur, re.I): return keep(cur)
        await prompt_clear(page, box)
        v = await prompt_choose(page, box, ["United States of America (+1)", "United States (+1)", "USA (+1)", "United States of America", "United States"], key, searches=["United States"])
        return keep(v) if v else None
    if re.search(r"countryregion$", fid, re.I) or (kind == "listbox" and re.search(r"^(state|state/province|province|region|state or province)$", low)):
        return await choose(["California", "CA"], strict=True, typeahead="Calif")
    if fid.lower() in ("country", "countrydropdown") or (kind == "listbox" and low == "country"):
        return await choose(["United States of America", "United States", "USA"], strict=True, typeahead="United S")
    if re.search(r"(^|-)source$|sourceprompt", fid, re.I) or re.search(r"how did you (first )?(hear|learn|find)", low):
        toks = company_tokens(job.item.get("company"), job.url)
        if cur and hear_score(cur.split(";")[0], toks) >= 120: return keep(cur)
        if kind == "prompt":
            v = await hear_choose(page, box, job)
            if not v: await page.wait_for_timeout(2000); v = await hear_choose(page, box, job)   # a slow first load of the tree
        elif kind == "listbox":
            v, seen = await listbox_choose(page, btn, lambda t: max((i for i in range(len(t)) if hear_score(t[i], toks) > 0), key=lambda i: hear_score(t[i], toks), default=None))
            if not v: job.report["source_options"] = {"listbox": seen}   # logged so the applicant (or a rule) can pick the true source
        else: v = await choose(prefs_for(key) or [])
        return keep(v) if v else None
    # 'Have you previously worked for <company>?' is answered by the rules like any question: Yes for the applicant's
    # real past employers (Morgan Stanley, JPMorgan Chase, Bloomberg, ...), No for every other company
    if kind == "prompt" and (re.search(r"skills?$", fid, re.I) or re.search(r"add skills|^skills?\b", low)):
        # Workday's Skills multiselect (required on some tenants, e.g. Thomson Reuters): the applicant's documented stack
        # (apply.py 'relevant technical skills' rule), one tag at a time. Only an exact skill is kept: the tag itself, the
        # tag with a '(Programming Language)'-style qualifier, or a listed alias; anything else Workday picked is removed.
        snorm = lambda x: re.sub(r"[^a-z0-9+#]", "", (x or "").lower())   # keeps + and #: 'C' is not 'C++', 'C#' is not 'C'
        def skill_ok(t, q):
            nt, nq = snorm(t), snorm(q)
            if nt == nq or nt in {snorm(a) for a in SKILL_ALIASES.get(q, [])}: return True
            m = re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", t or "")
            return bool(m) and snorm(m.group(1)) == nq and bool(re.search(r"programming language|software|framework|cloud|platform", m.group(2), re.I))
        def any_ok(t): return any(skill_ok(t, q) for q in SKILL_TAGS)
        async def drop_last():   # remove the most recently added pill
            try:
                x = box.locator(A("DELETE_charm"))
                if await x.count(): await x.nth(await x.count() - 1).click(timeout=3000); await page.wait_for_timeout(500)
            except Exception: pass
        have = [x for x in await prompt_selected(box) if x]
        if have and all(any_ok(x) for x in have) and len(have) >= 3: return keep("; ".join(have))
        if have and not all(any_ok(x) for x in have): await prompt_clear(page, box); have = []
        got = list(have)
        for q in SKILL_TAGS:
            if len(got) >= 8: break
            if any(skill_ok(x, q) for x in got): continue
            try:
                auto = await prompt_open(page, box, q)
                if auto:
                    if all(skill_ok(x, q) for x in auto): got += auto
                    else:
                        for _ in auto: await drop_last()
                    continue
                loc, texts, subs = await menu_items(page)
                k = next((i for i, t in enumerate(texts) if not subs[i] and skill_ok(t, q)), None)
                if k is None:
                    await page.keyboard.press("Escape"); continue
                await loc.nth(k).click(timeout=4000); await page.wait_for_timeout(800); await page.keyboard.press("Escape")
                if any(norm(texts[k]) == norm(x) for x in await prompt_selected(box)): got.append(texts[k])
            except Exception:
                try: await page.keyboard.press("Escape")
                except Exception: pass
        return keep("; ".join(dict.fromkeys(got))) if got else None
    if "linkedin" in low and kind in ("text", "textarea"): return await text_to(P["linkedin"])
    if kind == "checkbox" and not f.get("opts"):   # some tenants' checkbox labels are not tied to the inputs: read them from the page
        try:
            cbs = box.locator('input[type="checkbox"]')
            f["opts"] = [await input_label(cbs.nth(i)) for i in range(min(await cbs.count(), 12))]
        except Exception: pass
    _vet_only = bool(VET_Q.search(key[:300]) and not DIS_Q.search(key[:300]) and not any(DIS_Q.search(o) for o in f.get("opts") or []))   # a VEVRAA veteran question whose boilerplate mentions 'disability' near the end (10-08, Global Payments)
    if not _vet_only and not DIS_EXCEPT.search(key) and kind in ("checkbox", "radio", "listbox") and (DIS_Q.search(key) or any(DIS_Q.search(o) for o in f.get("opts") or []) or (kind != "listbox" and DIS_Q.search(fid)) or re.search(r"check one of the boxes below", key, re.I)):   # the CC-305 self-ID (sometimes a bare 'Please check one of the boxes below:' listbox); not the form's 'Language' listbox (id disabilityForm)
        # Self Identify (form CC-305): "Please check one of the boxes below" -> No, I do not have a disability ...
        return await choose(choice_for(key) or choice_for("disability status") or [], mlabel="disability status")
    # ---- everything else from the rules
    if AI_Q.search(key) and not AI_CONSENT.search(key) and not AI_EXP.search(key) and not AI_PLEDGE.search(key): return kept_unverified()   # AI-use / AI-agent questions are the applicant's to answer
    if FORMER_JOB_Q.search(key) and kind in ("text", "textarea"):
        if cur and norm(cur) in {norm(P["email"]), norm(P["name"]), norm(FIRST), norm(LAST)}:   # an earlier run's generic answer: remove it
            await fill(page, box.locator("textarea, input").first, ""); job.report.setdefault("cleared", []).append(key[:120])
            return None
        return kept_unverified()
    if kind == "checkbox" and f["nbox"] > 1 and MULTI_ALL.search(key):   # "select all days / shifts you are able to work": tick every weekday / day shift
        want = WEEKDAYS if re.search(r"\bdays?\b", key, re.I) else DAY_SHIFTS
        cbs = box.locator('input[type="checkbox"]'); ticked = []
        for i in range(await cbs.count()):
            t = await input_label(cbs.nth(i))
            if want.search(t or "") and not re.search(r"night|overnight|weekend|saturday|sunday|graveyard|third|3rd|second|2nd|evening|swing", t or "", re.I):
                if await set_check(cbs.nth(i), True): ticked.append(t)
        return keep("; ".join(ticked)) if ticked else None
    if kind == "checkbox" and f["nbox"] > 1:   # 2026-12-31: 'select all that apply': every option that is true for the applicant (tools/apply.py tick_set)
        cbs = box.locator('input[type="checkbox"]'); texts = [await input_label(cbs.nth(i)) for i in range(await cbs.count())]
        ks = G["tick_set"](key, texts)
        if ks:
            for i in range(len(texts)): await set_check(cbs.nth(i), i in ks)
            done = [texts[i] for i in ks if await cbs.nth(i).is_checked()]
            return keep("; ".join(done)) if done else None
    if kind in ("listbox", "radio", "prompt") or (kind == "checkbox" and f["nbox"] > 1):
        prefs = prefs_for(key)
        if prefs == ["__ASK__"]: return None
        if not prefs:
            if kind == "listbox" and f["req"] and not cur:   # no rule: read the options (nothing is chosen) so a rule can be written
                _, texts = await listbox_choose(page, btn, lambda t: None)
                if texts: job.report.setdefault("options", {})[key[:120]] = texts[:20]
            return kept_unverified()
        if (VISA_STATUS_Q.search(key) and re.match(r"\s*yes", prefs[0], re.I)) or (COMMUTE_Q.search(key) and re.match(r"\s*no\b", prefs[0], re.I)):
            # a generic rule that would make a false statement here (see VISA_STATUS_Q / COMMUTE_Q): the applicant answers
            job.report.setdefault("rule_conflicts", []).append(f"{key[:150]} -> rule says {prefs[0]!r}; left unanswered")
            if cur: job.report.setdefault("kept_unverified", {})[key[:120]] = cur   # an answer saved by an earlier run stays visible in the report
            return None
        return await choose(prefs)
    if kind == "checkbox":   # one box: an acknowledgement / consent is ticked, a disclosure never is
        cb = box.locator('input[type="checkbox"]').first
        t = await input_label(cb) or lab
        if SIGN_BOX.search(t) or SIGN_BOX.search(lab):
            # an e-signature box signs the terms printed above it (10-15 Patterson: accuracy certification, background-check
            # authorization, at-will): tick it only when nothing on the page certifies a personally completed / no-AI application
            try: body = await page.inner_text("body")
            except Exception: body = ""
            if SIGN_OK and body and not TERMS_NEVER.search(body) and not NO_AI_CERT.search(body):   # only with the applicant's permission on file
                job.report["terms_text"] = re.sub(r"\s+", " ", body)[:9000]; job.report.setdefault("signed", []).append(t[:150])
                return keep(t) if await set_check(cb, True) else None
            # 2026-11-09: an e-signature box is the applicant's own legal act: never ticked by the filler (left and reported)
            job.report.setdefault("rule_conflicts", []).append(f"{t[:120]} -> signature box left for the applicant"); job.report["esignature"] = True; return None
        if DISC.search(t) or not (ACK.search(t) or ACK.search(lab) or ACK_TC.search(t) or ACK_TC.search(lab) or re.search(r"acceptTermsAndAgreements", str(fid or ""), re.I)): return cur or None   # 2026-12-16: BlackRock labels Workday's terms box just "Yes" (id acceptTermsAndAgreements)
        # 2026-12-07: an acknowledgement box under terms that certify the application is true / complete, represent and
        # warrant, release liability or authorize background checks is an attestation (Las Vegas Sands): never ticked, left
        # and reported. Consent-only terms (privacy notice, recruiting texts: Zillow "Acknowledged") are ticked.
        try: _body = await page.inner_text("body")
        except Exception: _body = ""
        # 2026-12-28 (News Corp "I knowingly and voluntarily accept the above"): keep the terms' own words for the review, and never
        # tick a box under binding arbitration, a jury-trial / class-action waiver or a consent to text messages: the applicant's call
        job.report["terms_text"] = re.sub(r"\s+", " ", _body)[:9000]
        _w = TERMS_NEVER.search(_body); _s = re.search(G["_Q_ESIGN"], _body, re.I)
        if _s and not _w and SIGN_OK and not NO_AI_CERT.search(_body): job.report.setdefault("signed", []).append(t[:150])   # only with the applicant's permission on file
        elif _s and not _w:   # 2027-01-01: the terms themselves call this box a signature ("By my eSignature below, I certify ..."): the applicant's own legal act
            job.report.setdefault("rule_conflicts", []).append(f"{t[:120]} -> the terms call this box a signature ('{_s.group(0)[-110:].strip()}'): left for the applicant"); job.report["esignature"] = True; return None
        if _w: job.report.setdefault("rule_conflicts", []).append(f"{t[:120]} -> the terms contain '{_w.group(0)[:60]}': left for the applicant"); job.report["terms_waiver"] = True; return None
        if ATTEST.search(_body):
            if CERT_OK:   # applicant 2026-12-16: "Tick certification boxes"; terms that also ask consent to AI review are fine (applicant 2026-10-29/30: consents to employer AI screening, "I consent to AI Interviews, no problem", never opt out)
                job.report.setdefault("cert_ticked", []).append(t[:120]); job.report["attestation_ticked"] = True
                return keep(t) if await set_check(cb, True) else None
            job.report.setdefault("rule_conflicts", []).append(f"{t[:120]} -> attestation in the terms (certify / warrant / release / authorize" + (" + consent to AI review of the application" if AI_REVIEW_CONSENT.search(_body) else "") + "): left for the applicant"); job.report["attestation"] = True; return None
        return keep(t) if await set_check(cb, True) else None
    if kind in ("text", "textarea") and TYPED_SIGN_Q.search(key or ""):
        # 2026-12-18 ModMed: "*** BY TYPING MY FULL NAME BELOW, I hereby acknowledge ..." is a typed-name e-signature: the
        # applicant signs it themselves (RULES.md: never sign e-signatures). A value left by an earlier draft is cleared.
        if SIGN_OK:   # only with the applicant's permission on file
            try: _body = await page.inner_text("body")
            except Exception: _body = ""
            if _body and not TERMS_NEVER.search(_body) and not NO_AI_CERT.search(_body):
                job.report["terms_text"] = re.sub(r"\s+", " ", _body)[:9000]
                if await fill(page, box.locator("textarea, input").first, P["name"]): job.report.setdefault("signed", []).append(key[:150]); return keep(P["name"])
        if cur:
            try: await fill(page, box.locator("textarea, input").first, "")
            except Exception: pass
        job.report.setdefault("rule_conflicts", []).append(f"{key[:120]} -> typed-name signature left for the applicant"); job.report["esignature"] = True
        return None
    if kind in ("text", "textarea"):
        v = text_for(key)
        if v == "__ASK__":   # the applicant's own answer; the marker itself is never typed (2026-12-31)
            job.report.setdefault("left_for_applicant", []).append(key[:200]); return keep(cur) if cur else None
        if re.search(r"twitter|facebook|instagram|tiktok|\bx\.com\b|^x( profile| account| url)?\b", low) or re.search(r"twitter|facebook", fid, re.I):
            # URL-only social fields: never 'N/A' (Workday rejects it as an invalid URL); leave empty, and clear a non-URL value
            if cur and not re.match(r"https?://", cur): await fill(page, box.locator("textarea, input").first, ""); job.report.setdefault("cleared", []).append(key[:120])
            return None if not (cur and re.match(r"https?://", cur)) else keep(cur)
        if v is None and f["req"] and not cur:
            v = tech_answer(key)   # apply.py's fallback for technical questions (None for personal ones)
            if v: job.report.setdefault("tech_fallback", []).append(key[:120])
        if kind == "textarea" and cur and not v: return keep(cur)   # a note already written is kept unless the rules give the answer
        if v: return await text_to(v)
        return kept_unverified()
    if kind == "date":
        if cur and not TODAY_Q.search(key.strip().lower()): return keep(cur)   # a signature date kept from a draft goes stale overnight: always today's
        v = await date_field(page, box, key)
        return keep(v) if v else (keep(cur) if cur else None)
    return cur or None

async def fill_page(page, job):
    """Fill every visible field of the current step (Work Experience / Education entries are experience_page()'s).
    Answers can reveal follow-up questions, so fields are re-read until no new one appears.
    Returns the required fields left empty."""
    step = await active_step(page)
    if step and step not in job.report["pages"]: job.report["pages"].append(step)
    missing, seen = [], set()
    for _ in range(4):
        fields = [f for f in await page.evaluate(FIELD_JS) if (f["id"], f["label"]) not in seen]
        if not fields: break
        for f in fields:
            seen.add((f["id"], f["label"]))
            if f["sec"] in ("Work-Experience", "Education", "Websites", "Certifications", "Languages") or ENTRY_FKIT.match(f.get("fkit") or "") or not f["id"]: continue
            f = relabel_demo(f)
            try: v = await fill_field(page, job, f)
            except Exception as e:
                v = None; job.report["errors"].append(f"{(f['label'] or f['id'])[:60]}: {type(e).__name__}")
            if not v and f["req"]: missing.append(f["label"] or f["id"])
    if missing:   # a list that did not open or confirm on the first pass (the page was re-rendering after an earlier answer): settle, re-read, try once more
        # (a list that shows a value now goes through the same rules: kept only when it is the rules' answer)
        try: await page.keyboard.press("Escape")
        except Exception: pass
        await page.wait_for_timeout(2000)
        again = {k for k in missing}; missing = []
        for f in await page.evaluate(FIELD_JS):
            f = relabel_demo(f)
            k = f["label"] or f["id"]
            if k not in again or f["sec"] in ("Work-Experience", "Education", "Websites", "Certifications", "Languages") or ENTRY_FKIT.match(f.get("fkit") or "") or not f["id"]: continue
            again.discard(k)
            if f["kind"] != "listbox":
                if f["req"]:
                    missing.append(k)
                    try:   # probe the stubborn field's DOM so a precise fix is possible (e.g. a role=checkbox, not an <input>)
                        box = page.locator(f'[data-fkit-id="{f["fkit"]}"]' if f.get("fkit") else A(f'formField-{f["id"]}')).first
                        probe = await box.evaluate("""(el)=>{const i=el.querySelector('input[type=checkbox]'); const lab=el.querySelector('label'); let after=null;
                          if(i){try{const was=i.checked; i.click(); after=i.checked; if(after!==was) i.click();}catch(e){after='err:'+e.message}}   // undo the test click: it must never leave a box ticked in the draft (CSAA 10-23: 'Female' stayed ticked)
                          return {inputCbx: el.querySelectorAll('input[type=checkbox]').length, inpId: i&&i.id, disabled: i&&(i.disabled||i.getAttribute('aria-disabled')), labFor: lab&&lab.getAttribute('for'), checkedAfterClick: after, html: el.outerHTML.replace(/\\s+/g,' ').slice(0,300)};}""")
                        job.report.setdefault("debug", {})[k[:80]] = {"kind": f["kind"], "id": f["id"], **probe}
                    except Exception as e:
                        job.report.setdefault("debug", {})[k[:80]] = {"kind": f["kind"], "probe_err": str(e)[:80]}
                continue
            del LB_ERR[:]
            try: v = await fill_field(page, job, f)
            except Exception as e:
                v = None; job.report["errors"].append(f"{k[:60]}: {type(e).__name__}")
            if not v and f["req"]:
                missing.append(k)
                job.report.setdefault("debug", {})[k[:80]] = {"kind": f["kind"], "id": f["id"], "fkit": f.get("fkit"), "lb_err": LB_ERR[-2:]}
        missing += sorted(again)   # not found on the re-read: still unanswered
        if job.report.get("debug"): log(job, "retry debug: " + json.dumps(job.report["debug"])[:600])
    return missing

# ---- My Experience
ENTRY_FKIT = re.compile(r"(workExperience|education)-\d+--")   # Work Experience / Education entry fields: experience_page() fills them, whatever the section is called
WORK_ENTRY = {"jobTitle": "CTO & Technical Co-Founder", "companyName": P["org"], "location": "Santa Clara, CA", "start": (1, 2023), "end": (6, 2026)}   # applicant 2026-12-21: Hyperion AI ended June 2026 (resumes: 2023-2026)   # resume: HYPERION AI 2023-, Santa Clara, CA (rules: start month January)
FIELD_OF_STUDY = ["Computer Science and Engineering", "Computer Science & Engineering", "Computer Science & Engin.", "Computer Science & Engin", "Computer Science and Engin"]
async def upload_resume(page, job):
    path = resume_for(job.title); base = os.path.basename(path)
    names = lambda: page.locator(A("file-upload-item-name")).all_inner_texts()
    if base in [x.strip() for x in await names()]:   # a resumed draft already has it: never attach it twice
        job.ans("Resume", base); return True
    up = page.locator(f'input[type="file"]{A("file-upload-input-ref")}, {A("file-upload-input-ref")}, input[type="file"]')
    if not await up.count():
        job.report["errors"].append("resume upload: no file input"); return False
    try: await up.first.set_input_files(path)
    except Exception as e:
        job.report["errors"].append(f"resume upload: {str(e)[:80]}"); return False
    for _ in range(30):
        await page.wait_for_timeout(1000)
        if base in [x.strip() for x in await names()] and await page.locator(A("file-upload-successful")).count():
            job.ans("Resume", base); return True
    job.report["errors"].append("resume upload: not confirmed"); return False
async def fill_entry(page, job, kind, panel):
    """One Work Experience / Education entry: the applicant's Hyperion AI role (CTO & Technical Co-Founder,
    01/2023-06/2026; it ended in June 2026) or his degree (B.E. Computer Science and Engineering, University of Madras, 1991-1995). Empty fields
    only; an entry naming another employer or school is left as it is."""
    fields = await panel.evaluate(FIELD_JS)
    by = {re.sub(r".*--", "", f["id"]): f for f in fields}
    val = lambda k: ((by.get(k) or {}).get("val") or "").strip()
    fb = lambda k: panel.locator(A(f"formField-{k}")).first
    done = {}
    if kind == "work":
        if val("companyName") and norm(val("companyName")) != norm(WORK_ENTRY["companyName"]): return None
        for k in ("jobTitle", "companyName"):   # this is the applicant's entry: any other value is corrected
            if k in by and norm(val(k)) != norm(WORK_ENTRY[k]) and await fill(page, fb(k).locator("input").first, WORK_ENTRY[k]): done[k] = WORK_ENTRY[k]
        if "location" in by and not val("location") and by["location"]["kind"] == "text" and await fill(page, fb("location").locator("input").first, WORK_ENTRY["location"]): done["location"] = WORK_ENTRY["location"]
        if "currentlyWorkHere" in by and await set_check(fb("currentlyWorkHere").locator('input[type="checkbox"]').first, False): done["current"] = "no (ended 06/2026)"
        if "currentlyWorkHere" in by:   # the end-date field shows once "I currently work here" is unticked
            fields = await panel.evaluate(FIELD_JS); by = {re.sub(r".*--", "", f["id"]): f for f in fields}
        rd = by.get("roleDescription")
        if rd and rd["req"] and not val("roleDescription"):   # required (Relativity): the rules' reviewed Hyperion AI summary
            v = text_for("Tell us about your most recent project")
            if v and await fill(page, fb("roleDescription").locator("textarea, input").first, v): done["description"] = v[:70] + "..."
        want = f"{WORK_ENTRY['start'][0]:02d}/{WORK_ENTRY['start'][1]}"
        if "startDate" in by and val("startDate") != want: done["from"] = await set_date(page, fb("startDate"), month=WORK_ENTRY["start"][0], year=WORK_ENTRY["start"][1])
        want_end = f"{WORK_ENTRY['end'][0]:02d}/{WORK_ENTRY['end'][1]}"
        if "endDate" in by and val("endDate") != want_end: done["to"] = await set_date(page, fb("endDate"), month=WORK_ENTRY["end"][0], year=WORK_ENTRY["end"][1])
        label = f"{WORK_ENTRY['jobTitle']}, {WORK_ENTRY['companyName']}, {want}-{want_end}"
    else:
        sk = next((k for k in by if re.search(r"school", k, re.I)), None)   # schoolName (text) or school (prompt)
        if sk and val(sk) and "madras" not in val(sk).lower(): return None
        if sk and not val(sk):
            if by[sk]["kind"] == "prompt": done["school"] = await prompt_choose(page, fb(sk), choice_for("School or University") or ["University of Madras"], "School or University", searches=["University of Madras", "Madras", "Other"])
            elif await fill(page, fb(sk).locator("input").first, "University of Madras"): done["school"] = "University of Madras"
        dp = choice_for("Degree") or []
        if "degree" in by and (not val("degree") or rank([val("degree")], dp, "Degree") is None):
            v, _ = await listbox_choose(page, fb("degree").locator('button[aria-haspopup="listbox"]').first, lambda t: rank(t, dp, "Degree"))
            done["degree"] = v
        fp = FIELD_OF_STUDY + (choice_for("Field of Study") or [])
        if "fieldOfStudy" in by and (not val("fieldOfStudy") or rank([val("fieldOfStudy")], fp, "Field of Study", exact=True) is None):
            await prompt_clear(page, fb("fieldOfStudy"))   # e.g. 'Aerospace Engineering' from an earlier loose match
            done["field"] = await prompt_choose(page, fb("fieldOfStudy"), fp, "Field of Study", searches=["Computer Science and Engineering", "Computer Science", "Computer Engineering"])
        mon = lambda m: datetime.datetime.strptime(m, "%B").month
        for k, (y, m) in (("firstYearAttended", EDU_START), ("lastYearAttended", EDU_END)):
            if k in by and not re.search(str(y) + "$", val(k)): done[k] = await set_date(page, fb(k), month=mon(m), year=y)
        label = "B.E. Computer Science and Engineering, University of Madras, 1991-1995"
    job.ans(f"{'Work Experience' if kind == 'work' else 'Education'}: {label}", done)
    return done
def level_rank(texts, prefs):
    """Language level: CEFR-aware ('Fluent (C1)' picks 'C1 (Advanced)'), otherwise exact or leading matches only.
    A leading scale number ('5 - Native or bilingual proficiency', HP Oct 16) is ignored when matching."""
    texts = [re.sub(r"^\s*\d+\s*[-\u2013.:)]\s*", "", t or "") for t in (texts or [])]
    for p in prefs or []:
        m = re.search(r"\b([abc][12])\b", p, re.I)
        k = next((i for i, t in enumerate(texts) if m and re.search(r"\b" + m.group(1) + r"\b", t or "", re.I)), None) if m else None
        if k is None: k = next((i for i, t in enumerate(texts) if t and _match(t, p, True)), None)
        if k is not None: return k
    return None
async def fill_language(page, job, panel):
    """One Languages entry (Relativity: Language, 'I am fluent in this language.', Level): English, at the level the
    rules give for English (TEXT_RULES: English, full professional proficiency; CHOICE_RULES: Fluent (C1) first)."""
    fields = await panel.evaluate(FIELD_JS)
    lang = next((f for f in fields if re.search(r"^language$", f["label"], re.I)), None)
    if lang and lang["val"] and norm(lang["val"]) != "english": return None   # another language the profile has: left as it is
    done = {}
    if lang and not lang["val"]:
        v, _ = await listbox_choose(page, panel.locator(f'[data-fkit-id="{lang["fkit"]}"] button[aria-haspopup="listbox"]').first, lambda t: rank(t, ["English"], "Language", exact=True), "English")
        done["language"] = v
    prefs = choice_for("English language proficiency") or []
    for f in fields:
        loc = panel.locator(f'[data-fkit-id="{f["fkit"]}"]').first
        if f["kind"] == "checkbox" and re.search(r"fluent|native", f["label"], re.I):
            done["fluent"] = await set_check(loc.locator('input[type="checkbox"]').first, True)
        elif f["kind"] == "listbox" and f is not lang and re.search(r"level|proficien|reading|writing|speaking|overall|comprehension|^\s*(read|speak|write|listen|understand)\w*\s*\*?\s*$", f["label"], re.I) and not f["val"]:   # Home Depot (Oct 16): bare Read / Speak / Write listboxes
            v, _ = await listbox_choose(page, loc.locator('button[aria-haspopup="listbox"]').first, lambda t, _l=f["label"]: job.report.setdefault("options", {}).__setitem__("Language " + _l, list(t)[:15]) or level_rank(t, list(prefs) + ["Native or Bilingual", "Native", "Fluent", "Full Professional", "Expert", "Advanced", "Excellent", "Proficient", "High"]))
            done[f["label"]] = v
    job.ans("Language: English", done)
    return done
async def experience_page(page, job, need=()):
    """My Experience: attach the resume once. The Work Experience (Hyperion AI only) and Education entries are always added
    (applicant 2026-12-22: "Fill up all the questions like Employment info filling only hyperion AI"); if Workday then rejects
    the step twice, drop_history() takes optional entries out again. Languages only when Workday requires them."""
    await upload_resume(page, job)
    g = page.locator('[role="group"][aria-labelledby="Languages-section"]')
    if await g.count():
        panels = g.locator('[role="group"][aria-labelledby$="-panel"]')
        try: head = (await page.locator('[id="Languages-section"]').first.inner_text(timeout=2000)).strip()
        except Exception: head = ""
        if not await panels.count() and ("*" in head or "lang" in need):
            await g.locator(A("add-button")).first.click(timeout=4000); await page.wait_for_timeout(1500)
        for i in range(await panels.count()):
            await fill_language(page, job, panels.nth(i))
    for sec, kind in (("Work-Experience", "work"), ("Education", "edu")):
        g = page.locator(f'[role="group"][aria-labelledby="{sec}-section"]')
        if not await g.count():   # tenants that title the section differently (Buildertrend: 'Add a Job'): find it by its entries
            g = page.locator('[role="group"][aria-labelledby$="-section"]').filter(has=page.locator(f'[data-fkit-id^="{"workExperience" if kind == "work" else "education"}-"]'))
            if not await g.count(): continue
            sec = (await g.first.get_attribute("aria-labelledby") or sec).replace("-section", ""); g = g.first
        try: head = (await page.locator(f'[id="{sec}-section"]').first.inner_text(timeout=2000)).strip()
        except Exception: head = ""
        panels = g.locator('[role="group"][aria-labelledby$="-panel"]')
        if not await panels.count():
            optional = "*" not in head and kind not in need
            if optional and getattr(job, "no_history", False): continue
            try: await g.locator(A("add-button")).first.click(timeout=4000); await page.wait_for_timeout(1500)
            except Exception:
                if optional: continue
                raise
            if optional: job.history_added = getattr(job, "history_added", 0) + 1
        for i in range(await panels.count()):
            try: await fill_entry(page, job, kind, panels.nth(i))
            except Exception as e: log(job, f"{kind} entry: {type(e).__name__} {str(e)[:80]}")
    # Websites: a 'Websites 1' row whose URL is required (IAS) is filled with the applicant's LinkedIn profile; filled rows are kept
    g = page.locator('[role="group"][aria-labelledby="Websites-section"]')
    if await g.count():
        for inp in await g.locator('input[type="text"]:visible, input[type="url"]:visible').all():
            try:
                if not (await inp.input_value()).strip():
                    await fill(page, inp, P["linkedin"]); log(job, "website URL: LinkedIn profile")
            except Exception: pass

async def drop_history(page, job):
    """Take the optional Work Experience / Education entries out again (Workday kept rejecting the step with them)."""
    n = 0
    for sec in ("Work-Experience", "Education"):
        panels = page.locator(f'[role="group"][aria-labelledby="{sec}-section"] [role="group"][aria-labelledby$="-panel"]')
        for i in reversed(range(await panels.count())):
            b = panels.nth(i).get_by_role("button", name=re.compile(r"^\s*delete", re.I))
            if await b.count(): await b.first.click(timeout=4000); await page.wait_for_timeout(1000); n += 1
    return n

# ---- sign-in
SIGNIN_UI = f'{A("signInContent")}:visible, {A("SignInWithEmailButton")}:visible, {A("signInSubmitButton")}:visible, {A("createAccountLink")}:visible, {A("createAccountSubmitButton")}:visible, {A("signInLink")}:visible, input{A("password")}:visible'
APPLY_FORM = f'{A("applyFlowMyInfoPage")}, {A("applyFlowMyExpPage")}, {A("applyFlowPage")} [data-automation-id^="formField-"]'
async def form_open(page):
    """The application form itself is showing without a sign-in step: signed in, a resumed draft, or a tenant that lets
    candidates apply without an account (Adobe: My Information with its own Email field, 'Sign In' still in the header)."""
    try:
        st = await step_raw(page)
        if not st or re.search(r"sign in|create account", st, re.I) or await page.locator(SIGNIN_UI).count(): return False
        return await page.locator(APPLY_FORM).count() > 0
    except Exception:
        return False
async def signed_in_now(page):
    """Signed in to this tenant: the header's Sign In button gave way to the account menu / Candidate Home, or the apply
    flow is already past its sign-in step (a resumed draft goes straight to My Information)."""
    try:
        if await page.locator(f'input{A("password")}:visible').count() or await page.locator(f'{A("utilityButtonSignIn")}:visible').count(): return False
        if await page.locator(f'{A("utilityButtonAccountTasksMenu")}, {A("navigationItem-Candidate Home")}').count(): return True
        st = await step_raw(page)
        return bool(st) and not re.search(r"sign in|create account", st, re.I) and not await page.locator(SIGNIN_UI).count()
    except Exception:
        return False
async def auth_state(page, secs=30):
    """Where the apply flow landed: 'in' (signed in, or 'already applied'), 'form' (sign-in / create-account), 'captcha' or 'unknown'."""
    end = time.time() + secs
    while time.time() < end:
        try:
            if await page.locator(CAPTCHA).count(): return "captcha"
            if APPLIED.search(await text(page)) or await signed_in_now(page) or await form_open(page): return "in"
            if await page.locator(SIGNIN_UI).count():
                await page.wait_for_timeout(1000); return "form"
        except Exception: pass
        await page.wait_for_timeout(800)
    return "unknown"
async def click_resend_verification(page):
    """2026-12-22: after a refused sign-in on an account still awaiting email verification, Workday offers a 'Resend Account
    Verification' button / link next to the error. Click it once (it only re-sends the site's own email to the account's
    address). True when something was clicked."""
    try:
        for loc in (page.locator('[data-automation-id*="esend" i]:visible'),
                    page.get_by_role("button", name=re.compile(r"resend|send (a )?(new )?verification", re.I)),
                    page.get_by_role("link", name=re.compile(r"resend|send (a )?(new )?verification", re.I)),
                    page.locator("button:visible, a:visible, [role=button]:visible").filter(has_text=re.compile(r"resend\s+(account\s+)?verification|resend (the )?(verification )?email", re.I))):
            if await loc.count():
                await loc.first.click(timeout=8000); await page.wait_for_timeout(3000); return True
    except Exception:
        pass
    return False
async def open_email_signin(page, want="password"):
    """Social chooser (Apple / Google / 'Sign in with email'): click 'Sign in with email' until the email form is showing.
    A click right after the page renders can land before Workday's handlers are attached, so it is retried (3 tries)."""
    target = f'input{A(want)}:visible, {A("createAccountLink")}:visible' if want == "password" else f'input{A(want)}:visible'
    for _ in range(3):
        if await page.locator(target).count(): return True
        if not await page.locator(f'{A("SignInWithEmailButton")}:visible').count() and not await page.get_by_role("button", name=re.compile(r"sign in with email", re.I)).count(): return False
        await click_last_visible(page, "SignInWithEmailButton") or await click_button(page, "SignInWithEmailButton", timeout=3000) or await click_button(page, name=r"sign in with email", timeout=3000) or await click_text(page, r"sign in with email")
        try: await page.locator(target).first.wait_for(state="visible", timeout=5000); return True
        except Exception: await page.wait_for_timeout(1500)
    return await page.locator(target).count() > 0
async def auth(page, job, s):
    """Sign in or create the tenant account (applicant's plan): one sign-in attempt with his Workday login
    (wf_creds workday.email + first password); if that fails, create the account with workday.new_account_email /
    new_account_password (Gmail, so a verification link can be read); an existing Gmail account is signed in instead.
    An already signed-in session (an earlier job on the tenant, a resumed draft) needs no sign-in at all.
    Returns 'ok', 'verify', 'blocked' or 'fail'. Never more than one attempt per credential (no lockouts)."""
    ten = tenant_of(job.url)
    st = await auth_state(page)
    if st == "captcha": return "blocked"
    if st == "in": return "ok"
    known = s["tenants"].get(ten) or {}
    async def sign_in(email, pw):
        """One attempt: True / False, None when a captcha appears (never solved), or 'noform' when there was no sign-in
        form to fill (nothing was submitted, so it is not an attempt)."""
        if await page.locator(f'{A("signInLink")}:visible').count() and not await page.locator(f'{A("signInSubmitButton")}:visible').count():
            await click_button(page, "signInLink"); await page.wait_for_timeout(1500)
        if not await page.locator(f'input{A("password")}:visible, {A("SignInWithEmailButton")}:visible').count() and await page.locator(f'{A("utilityButtonSignIn")}:visible').count():
            await click_button(page, "utilityButtonSignIn"); await page.wait_for_timeout(2000)   # tenants whose apply step renders empty until the header's Sign In opens the chooser (Thomson Reuters)
        if not await page.locator(f'input{A("password")}:visible').count():   # social chooser first: pick "Sign in with email"
            await open_email_signin(page)
        if not await page.locator(f'input{A("email")}:visible').count() or not await page.locator(f'input{A("password")}:visible').count():
            return "noform"   # no sign-in form: nothing was submitted
        await fill(page, page.locator(f'input{A("email")}:visible').first, email)
        await fill(page, page.locator(f'input{A("password")}:visible').first, pw)
        if await page.locator(CAPTCHA).count(): return None
        await click_button(page, "signInSubmitButton") or await click_button(page, name=r"^sign in$")
        end = time.time() + 30   # wait for the outcome (a slow tenant used to be read as a failure after 5 s)
        while time.time() < end:
            await page.wait_for_timeout(1000)
            if await page.locator(CAPTCHA).count(): return None
            if APPLIED.search(await text(page)) or await signed_in_now(page): return True
            form = page.locator(A("signInContent"))
            ft = (await form.first.inner_text()) if await form.count() else ""
            if re.search(r"wrong|invalid|incorrect|not recogni[sz]ed|locked|could not|unable to sign|verify your|not (been )?verified|doesn.t match", ft, re.I): return False
        return False
    def remember(email, pw_key, unverified=False):
        s["tenants"][ten] = {"email": email, "pw_key": pw_key, "ts": int(time.time())}
        if unverified: s["tenants"][ten]["unverified"] = True   # created, email link not yet followed (2026-11-03)
        save_secret(s)
    creds = {"login": (s["email"], s["passwords"][0]), "new": (s.get("new_account_email") or P["email"], s.get("new_account_password") or s["passwords"][0])}
    if s.get("new_account_password_strong"): creds["strong"] = (s.get("new_account_email") or P["email"], s["new_account_password_strong"])
    _alt = job_email(job)
    if _alt:   # 2026-11-03 applicant: apply with a given address (Himalayas lane): the tenant account uses that address, never the usual login
        creds = {"new": (_alt, s.get("new_account_password") or s["passwords"][0])}
        if s.get("new_account_password_strong"): creds["strong"] = (_alt, s["new_account_password_strong"])
        if known.get("email") != _alt: known = {}   # a remembered account under another address is not used for this job
    elif known.get("email") and known.get("email") not in (creds["login"][0], creds["new"][0]):
        # 2026-11-10 (Cigna): this site's remembered account was created under the applicant's other address (a Himalayas-lane row);
        # a default-email row never applies under it, and a second account would duplicate the candidate profile: stop, list the role
        job.report["errors"].append("this site's existing account uses the applicant's other email address; not used for this application")
        return "fail"
    if known.get("pw_key") in creds:
        if known.get("failed"):   # the remembered login failed on an earlier run: never retried (lockouts); fix wf_creds, then remove "failed"
            job.report["errors"].append(f"sign-in with the remembered {known['pw_key']} login failed on an earlier run; not retried"); return "fail"
        e, pw = creds[known["pw_key"]]
        e = known.get("email") or e   # the tenant account was created with this email, which may differ from today's wf_creds email
        r = await sign_in(e, pw)
        if r == "noform": return "ok" if await auth_state(page, 10) == "in" else "fail"
        if r is False and known.get("unverified") is True:   # 2026-11-03: an earlier run created this account and never followed its email link - ask the relay for it once more (no lockout risk: nothing else is tried); a second refusal marks the login failed
            known["unverified"] = "asked"; s["tenants"][ten] = known; save_secret(s)
            _rs = await click_resend_verification(page)
            if _rs: known["resent"] = int(time.time()); s["tenants"][ten] = known; save_secret(s)
            log(job, "sign-in refused for an account still awaiting email verification: " + ("clicked 'Resend Account Verification'; " if _rs else "") + "asking for the link"); return "verify"
        if r is False and known.get("unverified") == "asked" and not known.get("resent"):
            # 2026-12-22 (applicant: "Create an account automatically"): 8 sites (Thomson Reuters, BMO, Verizon, Workiva, Circle, CCC,
            # Booking, Workday) created the Gmail account but never sent the verification email; ask the site to resend it once, then
            # relay the link from Gmail. Only the account's own email gets the mail; nothing else is tried (no lockout risk).
            _rs = await click_resend_verification(page)
            known["resent"] = int(time.time()); s["tenants"][ten] = known; save_secret(s)
            if _rs:
                log(job, "sign-in refused (account awaiting email verification): clicked 'Resend Account Verification'; asking for the link"); return "verify"
            log(job, "sign-in refused (account awaiting email verification) and the site shows no resend control")
        if r is True and known.get("unverified"): known.pop("unverified", None); s["tenants"][ten] = known; save_secret(s)
        if r is False: known["failed"] = int(time.time()); s["tenants"][ten] = known; save_secret(s)
        return "ok" if r else ("blocked" if r is None else "fail")
    # 1) one attempt with the applicant's Workday login (never again on this tenant once it has failed)
    r = "noform" if (known.get("login_failed") or _alt) else await sign_in(*creds["login"])
    if r is None: return "blocked"
    if r is True: remember(creds["login"][0], "login"); return "ok"
    if r is False: s["tenants"][ten] = {"login_failed": int(time.time())}; save_secret(s)
    # 2) create the account with the new-account email (Gmail)
    await page.goto(page.url, wait_until="domcontentloaded", timeout=60000)
    st = await auth_state(page)
    if st == "captcha": return "blocked"
    if st == "in":   # the one sign-in went through after all (slow tenant), or the form needs no account
        if r is not True and r != "noform": remember(creds["login"][0], "login")
        return "ok"
    if not await page.locator(f'{A("createAccountLink")}:visible, input{A("verifyPassword")}:visible').count():   # social chooser first (PTC, Thomson Reuters)
        log(job, f"create account: email chooser -> {await open_email_signin(page)}")
    if await page.locator(A("createAccountLink")).count():
        await click_button(page, "createAccountLink")
        try: await page.locator(f'input{A("verifyPassword")}').first.wait_for(state="visible", timeout=8000)
        except Exception: pass
    if not await page.locator(f'input{A("verifyPassword")}').count():   # 2026-12-28 (Pluralsight): the refused sign-in can leave a view without the form; the application's own first step shows it
        try:
            await page.goto(re.sub(r"/apply.*$", "", job.url).rstrip("/") + "/apply/applyManually", wait_until="domcontentloaded", timeout=60000)
            await page.locator(f'input{A("verifyPassword")}:visible, {A("createAccountLink")}:visible, {A("SignInWithEmailButton")}:visible').first.wait_for(state="visible", timeout=25000)
            if await page.locator(f'{A("legalNoticeDeclineButton")}:visible').count(): await click_button(page, "legalNoticeDeclineButton", timeout=3000)
            if not await page.locator(f'input{A("verifyPassword")}:visible').count():
                if not await page.locator(f'{A("createAccountLink")}:visible').count(): await open_email_signin(page)
                await click_button(page, "createAccountLink"); await page.locator(f'input{A("verifyPassword")}').first.wait_for(state="visible", timeout=10000)
        except Exception as ex: log(job, f"create account: the application's first step did not show the form either ({type(ex).__name__})")
    if not await page.locator(f'input{A("verifyPassword")}').count():
        log(job, "create account: no create-account form (verifyPassword) after the chooser / link"); return "fail"
    log(job, "create account: form open")
    e, pw = creds["new"]; _key = "new"
    await fill(page, page.locator(f'input{A("email")}').first, e)
    await fill(page, page.locator(f'input{A("password")}').first, pw)
    await fill(page, page.locator(f'input{A("verifyPassword")}').first, pw)
    cb = page.locator(f'input{A("createAccountCheckbox")}')
    if await cb.count():
        try: await cb.first.check(timeout=3000)
        except Exception: await cb.first.evaluate("(el)=>el.click()")
    if await page.locator(CAPTCHA).count(): return "blocked"
    await click_button(page, "createAccountSubmitButton") or await click_button(page, name=r"^create account$")
    log(job, "create account: submitted")
    end = time.time() + 40; _shot = 0
    while time.time() < end:
        await page.wait_for_timeout(1500)
        if await page.locator(CAPTCHA).count(): return "blocked"
        body = await text(page)
        if time.time() > _shot + 10:
            _shot = time.time(); log(job, f"create account: page now '{re.sub(chr(10), ' ', body)[:160]}'")
            try: await page.screenshot(path=f"{OUT}/{job.tag}_wd_create_{int(_shot) % 1000}.png", full_page=True)
            except Exception: pass
        if re.search(r"already (exists|in use|registered)|account with this email", body, re.I):
            if (s["tenants"].get(ten) or {}).get("new_failed"): return "fail"   # tried once already: never again (lockouts)
            r = await sign_in(e, pw)
            if r is True: remember(e, _key); return "ok"
            if r is False: s["tenants"].setdefault(ten, {})["new_failed"] = int(time.time()); save_secret(s)
            return "blocked" if r is None else "fail"
        if re.search(r"email has been sent|verify (your )?(email|account)|verification (email|link)|check your email|resend account verification", body, re.I):
            remember(e, _key, unverified=True); return "verify"
        if APPLIED.search(body) or await signed_in_now(page): remember(e, _key); return "ok"
        if time.time() > end - 32 and not await page.locator(f'input{A("verifyPassword")}').count() and await page.locator(f'{A("SignInWithEmailButton")}:visible, {A("signInSubmitButton")}:visible').count():
            # the tenant created the account and returned to its Sign In page (Thomson Reuters): sign in once with the new account
            log(job, "create account: back at Sign In; signing in with the new account")
            if (s["tenants"].get(ten) or {}).get("new_failed"): return "fail"
            r = await sign_in(e, pw)
            if r is True: remember(e, _key); return "ok"
            if r is None: return "blocked"
            if re.search(r"verify your (account|email)|request a verification email|account verification", await text(page), re.I):
                remember(e, _key, unverified=True); log(job, "create account: the tenant wants the email verified first"); return "verify"   # the link is read from Gmail and written to out/<tag>_verify.txt
            if r is False:   # 2026-11-03 (Guidehouse, Levi's): a brand-new account refused at once is almost always unverified - Workday shows only "wrong email or password or locked"; ask the relay for the link instead of giving up
                remember(e, _key, unverified=True); log(job, "create account: the new account is refused at sign-in - treating it as awaiting email verification"); return "verify"
            log(job, f"create account: sign-in with the new account -> {r}"); return "fail"
        errs = await form_errors(page)
        if errs:   # e.g. Visa: 'Password must include: A minimum of 12 characters' (wf_creds new_account_password)
            if "strong" in creds and pw != creds["strong"][1] and any(re.search(r"password", x, re.I) for x in errs):
                # the tenant's password policy rejects the standard password: create the account once with the stronger one
                pw = creds["strong"][1]
                await fill(page, page.locator(f'input{A("password")}').first, pw)
                await fill(page, page.locator(f'input{A("verifyPassword")}').first, pw)
                await click_button(page, "createAccountSubmitButton") or await click_button(page, name=r"^create account$")
                end = time.time() + 40; _key = "strong"; continue
            job.report["errors"] += [f"create account: {x}" for x in errs[:3]]; return "fail"
    return "fail"

async def wait_file(path, secs):
    end = time.time() + secs
    while time.time() < end:
        if os.path.exists(path):
            v = open(path).read().strip()
            if v: return v
        await asyncio.sleep(3)
    return None

async def at_review(page, job, item):
    """The Review step: save every question and answer it shows (out/<tag>_wd_review.json) and a screenshot. A dry run
    stops here; with --submit, Submit is clicked only after the applicant's OK in out/<tag>_wd_approve.txt."""
    await settle(page)
    rv = page.locator(A("applyFlowReviewPage"))
    qa = await rv.first.evaluate(REVIEW_JS) if await rv.count() else []
    body = await text(page)
    ap = f"{OUT}/{job.tag}_wd_approve.txt"
    if os.path.exists(ap): os.remove(ap)   # 2026-11-02: clear a stale approval BEFORE the review is published - removing it afterwards deleted a reviewer's OK written within the same second (Aqua Finance timed out)
    review = {"tag": job.tag, "url": job.url, "title": job.title, "company": item.get("company"), "ts": time.time(), "step": await active_step(page), "answers": job.report["answers"], "review": qa, "review_text": body[:15000], "terms": job.report.get("terms_text") or ""}
    json.dump(review, open(f"{OUT}/{job.tag}_wd_review.json", "w"), indent=1)
    await page.screenshot(path=f"{OUT}/{job.tag}_wd_review.png", full_page=True)
    job.report["review"] = qa
    if not SUBMIT:
        job.report["result"] = "DRY RUN: stopped at Review"; return job.report
    print(f"WD REVIEW {job.tag}", flush=True)
    v = await wait_file(ap, REVIEW_WAIT)
    if not v or not v.upper().startswith("OK"):
        job.report["result"] = f"NOT SUBMITTED: review {'rejected: ' + v if v else 'not approved in time'}"; return job.report
    b = await next_button(page)
    if b is None or not re.search(r"^submit$", (await b.inner_text()).strip(), re.I):
        job.report["result"] = "NOT SUBMITTED: no Submit button on the review step"; return job.report
    await b.click(timeout=5000)
    for _ in range(30):
        await page.wait_for_timeout(1000)
        body = await text(page)
        _m = re.search(r"application (was )?submitted|thank you for (applying|your application)|successfully submitted|congratulations", body, re.I)
        if _m:
            job.report["submitted"] = True
            job.report["result"] = "SUBMITTED, the page says: " + re.sub(r"\s+", " ", body[max(0, _m.start() - 80):_m.end() + 220])   # 2026-12-30: the first 300 characters were only the page header, so a sent application could not be proven later
            try: await page.screenshot(path=f"{OUT}/{job.tag}_wd_after.png")
            except Exception: pass
            return job.report
    job.report["errors"] = await form_errors(page)
    job.report["result"] = "NOT SUBMITTED: no confirmation after Submit"; return job.report

async def open_apply(page):
    """From the job page: 'Apply' (then 'Apply Manually'), or 'Continue Application' when a signed-in draft exists."""
    try: await page.locator(f'{A("adventureButton")}:visible, {A("continueButton")}:visible').first.wait_for(state="visible", timeout=15000)
    except Exception: pass
    if not (await click_button(page, "adventureButton", timeout=1000) or await click_button(page, "continueButton", timeout=1000) or await click_button(page, name=r"^(apply|continue application)$", timeout=3000)):
        return False
    await page.wait_for_timeout(2500)
    if await page.locator(A("applyManually")).count(): await click_button(page, "applyManually"); await page.wait_for_timeout(2500)
    elif await click_button(page, name=r"^apply manually$", timeout=3000): await page.wait_for_timeout(2500)   # BeOne (Oct 17): custom 'Start Your Application' dialog without the automation id
    return True

async def run_one(ctx, item, s):
    job = Job(item); page = await ctx.new_page(); rp = f"{OUT}/{job.tag}_wd_report.json"
    async def _grab(r):   # the posting data the page asks Workday for itself
        if "/wday/cxs/" not in r.url or "/job/" not in r.url or r.status != 200: return
        try: _j = (await r.json()).get("jobPostingInfo")
        except Exception: return
        if _j: POSTING[job.url] = _j
    page.on("response", lambda r: asyncio.ensure_future(_grab(r)))
    set_email(job_email(job) or DEFAULT_EMAIL)   # 2026-11-03: a row may name its own applicant email ("[profile:<key>]"); others use the default
    global SOURCE_SITE; _src = str(item.get("src") or ""); CUR_RESUME["v"] = item.get("resume")
    if not item.get("loc") and not item.get("where"):   # 2026-12-09 Genentech: a queue item with no location made every relocation question answer 'not willing to relocate, remote only' for a Bay Area role
        job.report["result"] = "NOT SUBMITTED: the queue item needs a place (loc / where)"; json.dump(job.report, open(rp, "w"), indent=1); await page.close(); return job.report
    SOURCE_SITE = "indeed" if re.search(r"indeed", _src, re.I) else ("dice" if re.search(r"\bdice\b", _src, re.I) else ("company" if re.search(r"site-careers|company-site|careers", _src, re.I) else "linkedin"))   # dice: R1 RCM 2026-10-30 (its list: Recruiting Boards > Dice, no LinkedIn)
    # per-job rules for the shared pick(): commutable distance / living near the office is Yes for Bay Area roles (he lives in
    # Santa Clara); elsewhere the rule says No and the COMMUTE_Q guard leaves it for the applicant
    # a radius question that names a Bay Area place answers itself (Etsy: 'within a 60 miles radius of ... San Francisco, CA'):
    # Santa Clara is ~45 miles from San Francisco, so Yes for 45+ miles, ahead of the generic near-the-office rule below
    G["JOB_CHOICE_RULES"] = [(r"live within an? (4[5-9]|[5-9]\d|1\d\d)[ -]?miles?( radius)? of .{0,160}(san francisco|bay area|san jose|palo alto|mountain view|santa clara|sunnyvale)", ["Yes", "yes"])]
    _co = re.sub(r"[,(].*$", "", str(item.get("company") or "")).strip().lower()   # former-employer question naming the hiring company (Ping Identity, Figma): No unless on the resume
    if len(_co) >= 3 and not re.search(r"yahoo|jp ?morgan|chase|morgan stanley|bloomberg|cadence|ankr|bank of america|merrill|barclays|mantara|hold brothers|compunnel|motocho|hyperion|goldman|bea systems", _co):
        G["JOB_CHOICE_RULES"] += [(r"(have you|did you|were you) (ever )?(previously )?(worked|been employed|been engaged) (with|for|at|in|by) .{0,40}" + re.escape(_co) + r"(?!\w|'s|’s|\s+(products?|platforms?|tools?|apis?|sdks?|software|solutions?|services?|technolog\w*)\b)", ["No", "no", "No, I have not", "Not Applicable", "N/A"])]   # Home Depot 2026-10-30: Current Associate / Former Associate / Not Applicable
    G["JOB_CHOICE_RULES"] += [(COMMUTE_Q.pattern, ["Yes", "yes"] if (item.get("where") == "bay" or re.search(r"san francisco|bay area|palo alto|menlo park|mountain view|sunnyvale|san jose|santa clara|redwood city|san mateo|oakland|foster city|cupertino|milpitas|fremont|pleasanton|emeryville|san ramon|burlingame|san leandro|san bruno|millbrae|daly city|castro valley|redwood shores|moffett field|half moon bay|mill valley|sausalito|petaluma|novato|livermore|union city|san rafael|los altos|san carlos|(?:belmont|brisbane|alameda|concord|stanford|danville|lafayette|richmond|saratoga|newark|dublin),? (?:ca\b|calif)", str(item.get("where") or "") + " " + str(item.get("loc") or ""), re.I)) else ["No", "no"])]
    # "do you live in the city/state/country in which this position is located": true for US-remote and Bay Area roles
    # (he lives in Santa Clara); for NYC / LA hybrid roles he does not live there yet, so the answer is No (10-15 BigCommerce)
    _lives_there = item.get("where") in ("remote", "bay", "bay-hybrid", "bay-onsite") or bool(re.search(r"\bremote\b|san francisco|bay area|palo alto|menlo park|mountain view|sunnyvale|san jose|santa clara|redwood city|san mateo|oakland|foster city|cupertino|milpitas|fremont", str(item.get("loc") or ""), re.I))
    G["JOB_CHOICE_RULES"].append((r"(confirm|do) you live in the city/state/country in which this position is located", ["Yes", "yes"] if _lives_there else ["No", "no"]))
    _nyla = item.get("where") in ("ny", "nj", "ny-hybrid", "ny-remote", "la-hybrid") or bool(re.search(r"new york|\bnyc\b|los angeles|new jersey|jersey city|hoboken|newark, nj|princeton, nj|iselin|parsippany|weehawken|secaucus|morristown|whippany|piscataway|holmdel|basking ridge|berkeley heights|rutherford|, ?nj\b", item.get("loc", "") or "", re.I))   # 2026-12-22: New Jersey senior roles = NYC area (relocates to NYC, commutes)
    _bayj = item.get("where") in ("bay", "bay-hybrid", "bay-onsite") or bool(re.search(r"san francisco|bay area|palo alto|menlo park|mountain view|sunnyvale|san jose|santa clara|redwood city|san mateo|oakland|fremont|cupertino|milpitas|foster city|burlingame|emeryville|berkeley(?! heights)|pleasanton|san ramon|san leandro|san bruno|millbrae|daly city|castro valley|redwood shores|moffett field|half moon bay|mill valley|sausalito|petaluma|novato|livermore|union city|san rafael|los altos|san carlos|(?:belmont|brisbane|alameda|concord|stanford|danville|lafayette|richmond|saratoga|newark|dublin),? (?:ca\b|calif)", item.get("loc", "") or "", re.I))
    if not _nyla and not _bayj:   # 2026-12-26 applicant: "Open for relocating, Hybrid or Remote" -> willing to relocate (was: relocates only for NYC / LA hybrid roles) (Coca-Cola 2026-10-16: generic "willing to relocate?" had answered Yes)
        G["JOB_CHOICE_RULES"].append((r"^(?!.*\b(able to|can|could) work (in|from|at) the location (listed|for this role|in (this|the) (job )?posting)).*relocat(?!ion (assistance|package|support|reimbursement))", ["Yes", "yes", "Yes, I am willing to relocate.", "Yes, I am willing to relocate", "I am willing to relocate"]))   # Exol 10-26: "able to work from the location listed ..., or willing to relocate?" on a remote role is Yes (CHOICE_RULES), not a relocation No
    elif _nyla and not _bayj:   # an NYC / LA hybrid role the applicant would relocate for (T-Mobile 10-16 options: Local / Statewide / Nationwide / Anywhere / Not interested)
        G["JOB_CHOICE_RULES"].append((r"^are you interested in relocating\??( if so,? where\??)?$", ["Nationwide", "Yes"]))
        # 2026-12-22 (Fiserv NJ): "Are you currently within commuting distance ...? If you are not ..., are you willing to relocate?"
        # options 'Yes, I am willing to relocate.' / 'No, ...' / 'Not applicable, I am within commuting distance.' - the applicant relocates to NYC
        G["JOB_CHOICE_RULES"].append((r"(commut\w*.{0,200}(willing to relocate|\bor relocate\b)|(are you|would you be) (willing|open) to relocate)", ["Yes, I am willing to relocate.", "Yes, I am willing to relocate", "Yes"]))   # 2026-12-25 (Scholastic NYC): "willing to work remotely within a reasonable commutable distance of the New York, NY office ... or relocate at your own expense?" had answered No
    G["JOB_TEXT_RULES"] = []
    if prior_rules:
        try:
            _pc, _pt, _prior = prior_rules(item.get("tag"), item.get("company"), item.get("title"))
            G["JOB_CHOICE_RULES"] = list(_pc) + G["JOB_CHOICE_RULES"]; G["JOB_TEXT_RULES"] = list(_pt)
        except Exception: pass
    G["JOB_CO"] = item.get("company") or ""; G["JOB_WHY"] = item.get("why") or ""   # the employer's own name is no topic; a "why" text written for this posting
    G["set_place"](item.get("where"), item.get("loc"))   # "I live nearby" only for the Bay Area, "I would relocate" only for New York
    G["set_pay"](item.get("pay_max"), item.get("pay"), item.get("loc"))   # pay answers stay inside the posted range (2026-12-31)
    try:
        if NEVER_APPLY.search(job.tag + " " + item.get("company", "") + " " + job.url):
            job.report["result"] = "NOT SUBMITTED: do-not-apply company"; return job.report
        _rj = REJ.hit(REJ.load(JOBS_DIR), item.get("company", ""), job.url)
        if _rj:   # applicant 2026-10-02 / 10-05: never apply again to a company that rejected the applicant
            job.report["result"] = f"NOT SUBMITTED: {_rj} rejected the applicant before (never apply again)"; return job.report
        if MIN_LEVEL_BELOW.search(item.get("title", "") or "") and not str(item.get("level_rule") or "").startswith("relaxed"):   # relaxed rows: applicant 2026-10-27
            job.report["result"] = "NOT SUBMITTED: below the applicant's minimum level (Staff / Architect / Lead / Manager / Director / VP and above)"; return job.report
        if JUNIOR_LEVEL.search(item.get("title", "") or ""):
            job.report["result"] = "NOT SUBMITTED: explicit junior level in the title (I-IV / L1-L4)"; return job.report
        _lb = location_block(item.get("company", ""), job.url, item.get("loc", ""), item.get("where", ""), item.get("title", ""))
        if _lb and not item.get("applicant_ok"):   # 2026-12-30 (applicant: "All Apply myself list apply yourself"): a role on their own list, named by them, passes this rule
            job.report["result"] = "NOT SUBMITTED: " + _lb; return job.report
        await page.goto(job.url, wait_until="domcontentloaded", timeout=60000); await page.wait_for_timeout(4000)
        body = await text(page)
        if re.search(r"no longer (available|accepting)|job (posting )?(is )?closed|page you are looking for doesn.t exist", body, re.I):
            job.report["result"] = "NOT SUBMITTED: job closed"; return job.report
        # applicant 2026-12-19: only jobs of the last 7 days. The posting itself says how old it is ("Posted 17 Days Ago"); career sites and job boards often show only their last refresh
        pm = re.search(r"Posted\s+(?:(\d+)\+?\s+Days?\s+Ago|Today|Yesterday)", body, re.I)
        if pm:
            job.report["posted_text"] = pm.group(0); log(job, pm.group(0))
            if int(pm.group(1) or 0) > int(item.get("max_age") or os.environ.get("WD_MAX_AGE") or 7):
                job.report["result"] = f"NOT SUBMITTED: too old ({pm.group(0)}; only jobs of the last 7 days)"; return job.report
        _d = POSTING.get(job.url) or {}; _top, _ph = posting_facts(_d, body); _wt = wd_remote_check(job.url)[1]
        job.report["posting"] = {"where": _wt, "pay_top": _top, "mode": _ph}; log(job, f"posting: {_wt or 'place not read'} | pay up to {_top} | " + " / ".join(_ph))
        if (item.get("where") or "") == "remote" and wd_remote_check(job.url)[0] is False:
            job.report["result"] = "NOT SUBMITTED: listed as remote but the posting is " + _wt; return job.report
        _floor = 250000 if re.search(r"\b(vp|svp|evp|avp|vice president)\b", item.get("title", ""), re.I) else 180000   # applicant 2026-12-19: VP roles only from $250,000 up
        if _top and _top < _floor and not item.get("pay_ok"):
            job.report["result"] = f"NOT SUBMITTED: pay tops out at ${_top:,} (floor ${_floor:,})"; return job.report
        if _top and not item.get("pay_max"): item["pay_max"] = _top   # salary answers stay inside the posted range
        G["set_pay"](item.get("pay_max"), item.get("pay"), item.get("loc"))
        if await page.locator(CAPTCHA).count():
            job.report["result"] = "NOT SUBMITTED: captcha/bot check on the job page (not bypassed)"; return job.report
        if await page.locator(f'{A("legalNoticeDeclineButton")}:visible').count():   # cookie banner: strictly necessary cookies only
            await click_button(page, "legalNoticeDeclineButton", timeout=3000); await page.wait_for_timeout(800)
        if APPLIED.search(body):
            job.report["result"] = "ALREADY APPLIED on this company's Workday site"; return job.report
        if not await open_apply(page):
            job.report["result"] = "NOT SUBMITTED: no Apply button"; return job.report
        a = await auth(page, job, s)
        log(job, f"auth: {a}")
        if a == "blocked": job.report["result"] = "NOT SUBMITTED: captcha/bot check at sign-in (not bypassed)"; return job.report
        if a == "verify":
            req = f"{OUT}/{job.tag}_verify_request.json"; ans = f"{OUT}/{job.tag}_verify.txt"
            em = (s["tenants"].get(tenant_of(job.url)) or {}).get("email") or s.get("new_account_email") or s["email"]
            json.dump({"tag": job.tag, "email": em, "url": job.url, "tenant": tenant_of(job.url), "ts": time.time()}, open(req, "w"), indent=1)
            print(f"VERIFY REQUEST {job.tag}", flush=True)
            link = await wait_file(ans, VERIFY_WAIT)
            if not link: job.report["result"] = "NOT SUBMITTED: email verification link not received"; return job.report
            await page.goto(link, wait_until="domcontentloaded", timeout=60000); await page.wait_for_timeout(4000)
            await page.goto(job.url, wait_until="domcontentloaded", timeout=60000); await page.wait_for_timeout(3000)
            await open_apply(page)
            if await auth(page, job, s) != "ok": job.report["result"] = "NOT SUBMITTED: sign-in failed after verification"; return job.report   # auth() signs in with the remembered new-account login
        elif a == "fail":
            await page.screenshot(path=f"{OUT}/{job.tag}_wd_auth.png", full_page=True)
            pw = any(re.search(r"password", x, re.I) for x in job.report["errors"])
            other = any("other email address" in x for x in job.report["errors"])   # 2026-11-10: the site's account is under the other address
            job.report["result"] = "NOT SUBMITTED: " + ("this site's account uses the applicant's other email address (list the role)" if other else "the tenant rejected the new-account password (see errors)" if pw else "could not create an account or sign in"); return job.report
        await settle(page)
        if APPLIED.search(await text(page)):
            job.report["result"] = "ALREADY APPLIED on this company's Workday site"; return job.report
        # ---- the wizard
        repaired, stuck = set(), 0
        for _ in range(16):
            await settle(page)
            if not await recover(page):
                await page.screenshot(path=f"{OUT}/{job.tag}_wd_error.png", full_page=True)
                job.report["result"] = "NOT SUBMITTED: Workday error page ('Something went wrong') after two reloads"; return job.report
            if await page.locator(CAPTCHA).count():
                job.report["result"] = "NOT SUBMITTED: captcha/bot check in the form (not bypassed)"; return job.report
            body = await text(page)
            if APPLIED.search(body):
                job.report["result"] = "ALREADY APPLIED on this company's Workday site"; return job.report
            raw, step = await step_raw(page), await active_step(page)
            if re.search(r"review", step, re.I) or await page.locator(A("applyFlowReviewPage")).count():
                log(job, "at Review"); return await at_review(page, job, item)
            log(job, f"step: {step or '?'}")
            if re.search(r"assessment|\btest\b|questionnaire.{0,20}assessment", step, re.I) or re.search(r"complete the assessment|assessment test", body, re.I):   # applicant (2026-10-01): never take an assessment to apply
                job.report["result"] = "SKIPPED: the application requires an assessment (applicant: never)"; return job.report
            if re.search(r"experience", step, re.I): await experience_page(page, job)
            missing = await fill_page(page, job)
            if missing:
                job.report["unanswered"] = missing
                await page.screenshot(path=f"{OUT}/{job.tag}_wd_missing.png", full_page=True)
                job.report["result"] = "NOT SUBMITTED: unanswered required questions"; return job.report
            r = await click_next(page)
            if r == "submit":   # the footer button reads Submit (or nothing): never clicked here
                if await page.locator(A("applyFlowReviewPage")).count(): log(job, "footer button reads Submit: at Review"); return await at_review(page, job, item)
                await page.screenshot(path=f"{OUT}/{job.tag}_wd_error.png", full_page=True)
                job.report["result"] = f"NOT SUBMITTED: the Next button on step '{step}' reads Submit or is blank; stopped without clicking"; return job.report
            if r == "none":
                job.report["result"] = f"NOT SUBMITTED: no Next button on step '{step}'"; return job.report
            adv = await wait_advance(page, raw)
            if adv == "errors":
                errs = await form_errors(page)
                if any(re.search(r"already exists for this application", e, re.I) for e in errs) and ("stale", raw) not in repaired:
                    # the form was filled before the draft had loaded into it: reload the step and fill it again (once)
                    repaired.add(("stale", raw)); log(job, f"stale form on '{step}' ({errs[0][:80]}): reloading the step")
                    await page.reload(wait_until="domcontentloaded", timeout=60000); await page.wait_for_timeout(3000)
                    continue
                if raw in repaired and re.search(r"experience", step, re.I) and getattr(job, "history_added", 0) and not getattr(job, "no_history", False):
                    job.no_history = True; log(job, f"optional history entries taken out again: {await drop_history(page, job)} ({errs[:3]})")
                    continue
                if raw in repaired:
                    job.report["errors"] = errs; await page.screenshot(path=f"{OUT}/{job.tag}_wd_error.png", full_page=True)
                    job.report["result"] = "NOT SUBMITTED: form errors"; return job.report
                repaired.add(raw)
                for e in errs:   # 'Error-What is your desired Annual Salary? The number entered is too large.' -> refill that field with a plain number
                    for m in re.finditer(r"(?:^|\s)Error[-:]\s*(.+?)\s+(The number entered|must be a (whole )?number|enter a (valid )?number|is not a valid number|must be numeric)", e, re.I):   # Sony 10-26: one error string can name several fields
                        if not hasattr(job, "numeric_keys"): job.numeric_keys = set()
                        job.numeric_keys.add(m.group(1).strip())
                log(job, f"Workday errors on '{step}': {errs[:4]}; filling the step once more" + (f" (numeric: {sorted(getattr(job, 'numeric_keys', []))})" if getattr(job, "numeric_keys", None) else ""))
                need = {k for k, rx in (("work", r"work experience"), ("edu", r"education"), ("lang", r"\blanguage\b")) if any(re.search(rx, e, re.I) for e in errs)}
                if need: await experience_page(page, job, need)
                continue
            if adv == "stuck":
                stuck += 1
                if stuck >= 2:
                    await page.screenshot(path=f"{OUT}/{job.tag}_wd_error.png", full_page=True)
                    job.report["result"] = f"NOT SUBMITTED: step '{step}' did not advance"; return job.report
        job.report["result"] = "NOT SUBMITTED: too many steps"
        return job.report
    except Exception as e:
        job.report["result"] = f"ERROR {type(e).__name__}: {str(e)[:200]}"
        try: await page.screenshot(path=f"{OUT}/{job.tag}_wd_exception.png", full_page=True)
        except Exception: pass
        return job.report
    finally:
        json.dump(job.report, open(rp, "w"), indent=1)
        print(json.dumps({k: job.report.get(k) for k in ("tag", "ats", "url", "submitted", "result", "unanswered", "errors", "options")})[:2500], flush=True)
        try: await page.close()
        except Exception: pass

async def main():
    q = json.load(open(sys.argv[1])); s = secret()
    _RF = os.path.join(OUT, "wd_refused.json")   # 2026-11-22: a Workday host refused (429 / 503, or 403 / 406 on a page) -> the batch stops and Workday pauses 48 h (never hammer a refusing host)
    try:
        _r = json.load(open(_RF))
        if _r.get("until", "") > datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"):
            print(json.dumps({"result": f"WORKDAY PAUSED until {_r['until']} ({_r.get('host')} answered {_r.get('status')}) - nothing run"}), flush=True); return
    except Exception: pass
    try:   # 2026-12-07: the sweep tools' pause (pipeline/blocks.json "myworkdayjobs.com", set on any 401/403/406/429/503) applies here too
        _b = json.load(open(os.path.join(HERE, "..", "pipeline", "blocks.json"))).get("myworkdayjobs.com") or {}
        if float(_b.get("until") or 0) > time.time():
            print(json.dumps({"result": f"WORKDAY PAUSED until {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(float(_b['until'])))} ({_b.get('host')} answered {_b.get('code')}) - nothing run"}), flush=True); return
    except Exception: pass
    REFUSED = {}
    def _refused_stop():
        if not REFUSED: return False
        ra = str(REFUSED.get("retry_after") or ""); hrs = max(1.0, min(48.0, int(ra) / 3600)) if ra.isdigit() else 1.0   # 2026-12-28: 1 h (or longer when Workday's Retry-After says so), like every other tool; it was 48 h (applicant 2026-12-14: "Do not pause anything")
        until = (datetime.datetime.utcnow() + datetime.timedelta(hours=hrs)).strftime("%Y-%m-%dT%H:%M:%SZ")
        json.dump(dict(REFUSED, until=until), open(_RF, "w"))
        try:   # the sweep tools and the next batch read this pause
            _bp = os.path.join(HERE, "..", "pipeline", "blocks.json"); _d = json.load(open(_bp)); _d["myworkdayjobs.com"] = {"until": time.time() + hrs * 3600, "code": str(REFUSED.get("status")), "at": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"), "host": REFUSED.get("host"), "note": "Workday bot"}
            json.dump(_d, open(_bp + ".tmp", "w"), indent=1); os.replace(_bp + ".tmp", _bp)
        except Exception as _e: print(json.dumps({"note": f"pause not written to blocks.json: {type(_e).__name__}"}), flush=True)
        print(json.dumps({"result": f"WORKDAY REFUSED: {REFUSED['host']} answered {REFUSED['status']} -> batch stopped, Workday paused until {until}"}), flush=True)
        return True
    async with async_playwright() as p:
        kw = dict(headless=not HEADED, args=["--no-sandbox"])
        if os.path.exists("/opt/pw-browsers/chromium"): kw["executable_path"] = "/opt/pw-browsers/chromium"   # cloud container (2026-12-07: the pip playwright wanted a browser build that is not installed)
        br = await p.chromium.launch(**kw)
        ctx = await br.new_context(user_agent=UA, viewport={"width": 1280, "height": 1800}, locale="en-US", timezone_id="America/Los_Angeles")
        def _on_resp(resp):
            try:
                st = resp.status
                if st in (429, 503) or (st in (403, 406) and resp.request.resource_type == "document"):
                    h = resp.url.split("/")[2] if "://" in resp.url else ""
                    if re.search(r"myworkday(jobs|site)?\.com$", h) and not REFUSED: REFUSED.update(host=h, status=st, url=resp.url[:160], retry_after=(resp.headers or {}).get("retry-after"))
            except Exception: pass
        ctx.on("response", _on_resp)
        for n, item in enumerate(q):
            if _refused_stop(): break
            rp = f"{OUT}/{item['tag']}_wd_report.json"
            if os.path.exists(rp):
                try:
                    rr = json.load(open(rp))
                    if rr.get("submitted") or "ALREADY APPLIED" in (rr.get("result") or "") or "requires an assessment" in (rr.get("result") or "") or "assessment test" in str(rr.get("errors") or ""): continue
                except Exception: pass
            try: await asyncio.wait_for(run_one(ctx, item, s), timeout=JOB_TIMEOUT)   # one hung tenant page must not stall the batch (10-08: C.H. Robinson hung 50 min after sign-in)
            except asyncio.TimeoutError:
                print(json.dumps({"tag": item["tag"], "ats": "workday", "url": item.get("url"), "submitted": False, "result": f"NOT SUBMITTED: timed out after {JOB_TIMEOUT}s", "unanswered": [], "errors": ["job timeout"]}), flush=True)
                try:
                    for pg in list(ctx.pages): await pg.close()
                except Exception: pass
            if _refused_stop(): break
            if n < len(q) - 1:
                g = random.uniform(*PACE); print(f"PACE waiting {int(g)}s before the next application", flush=True); await asyncio.sleep(g)
        await br.close()

if __name__ == "__main__":
    asyncio.run(main())
