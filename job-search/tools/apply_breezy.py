"""Breezy HR application filler: <company>.breezy.hr/p/<id>-<slug> (guest apply, no account).

usage: apply_breezy.py <queue.json> [--submit] [--headed] [--pace MIN MAX] [--locations]
  queue items: {"ats","url","tag","company","title","loc","where","jd","resume","row"}   (resume: exec | main | blockchain)
  optional per item: "answers": {"<label substring>": "<answer>" | [...]} - the applicant's own answers to questions the
  rules leave open (reported as unanswered by a dry run); they win over the rules. "cover_letter": true pastes the text of
  the applicant's own cover letter PDF into the optional Cover Letter box (otherwise it stays empty: never written by the bot).
  --locations: print the location-gate verdict of every queue item (one JSON line each) and exit; no browser is opened.
env: BZ_JOB_TIMEOUT (s, default 600), BZ_DUMP=1 (save each step's screenshot + HTML in out/), JOBS_DIR, ME_JSON.

Flow: the company host's robots.txt is read first and pipeline/blocks.json is honoured (a paused host is never opened).
Page 1 is the posting (/p/<id>-<slug>): open / closed ("Position Closed"), title, location line ("United States /
Chicago, IL - Remote (within locations)"), description and JSON-LD feed the location gate. Page 2 is its "Apply To
Position" form (/p/<id>-<slug>/apply, a React app on one page): resume ("Upload Resume" -> a file; it is sent to
app.breezy.hr/api/portal/<company>/upload, which stores the file and creates no application, and Breezy's parser may then
prefill Experience Summary / Work History / Education from it), full name, email, phone, an SMS-consent box (optional:
left unticked), "Which location are you applying for" (the posting's own list), Work History / Education sub-forms,
Experience Summary, Cover Letter (optional: left empty), the position's questionnaire (text / paragraph / dropdown /
multiple choice / checkboxes / date; video, file and reference questions are reported), an EEO block (race: the
decline option, as the other fillers; gender) and the GDPR / CCPA privacy-notice consents. Every field is answered from
apply.py's reviewed rule tables (TEXT_RULES / CHOICE_RULES / tech_answer). A hidden honeypot input is never touched.
A dry run (default) stops before "Submit Application", writes out/<tag>_breezy_dry.png and out/<tag>_breezy_report.json
and lists what is missing. In a dry run every non-GET request leaving the page is aborted at the network level except
the resume upload: the application itself (POST app.breezy.hr/api/apply/<position id>), the fragment / referral /
questionnaire submits and every beacon can never be sent.

With --submit it clicks "Submit Application"; a visible CAPTCHA (none on Breezy so far) is never touched ("NOT
SUBMITTED: captcha"). "submitted": true only after the site's own confirmation: the page moves to
/p/<id>-<slug>/apply/submitted and says "Application Submitted" / "Your application has been submitted successfully".
"It looks like maybe you've already applied to this job?" and other form errors are reported, never retried blindly.
A question type 'verification_code' (a 4-digit code e-mailed to the applicant) is never guessed: reported.
A required question with no rule is never guessed; AI-use certifications, human-verification questions, self-ratings,
essays / 'why this company' questions and e-signatures are left for the applicant and reported. Source questions:
LinkedIn when offered, else a job-board / internet option, never a referral. Contact details come from
/root/jobs-private/me.json (email, phone) and JOBS_DIR/profile.json at run time only; they are never logged.

The first 401/403/406/429/503 from a Breezy host stops the item, records a one-hour pause for that host in
pipeline/blocks.json (merge-on-write, atomic) and skips the rest of the batch on breezy.hr. At most 6 page loads per
posting, 5+ s apart on a host; one browser at a time.

Location rule (applicant, 2026-10-08): remote roles in the USA; SF Bay Area roles in any work mode but never 5 days a
week in the office; New York City hybrid; Los Angeles hybrid (plus apply.py's location_block: no NJ hybrid / on-site).

Output: one JSON line per item on stdout {"tag","ats","url","submitted","result","unanswered","errors"}; every other
log line goes to stderr."""
import asyncio, json, os, re, sys, time, random, datetime
import urllib.request, urllib.error
from urllib.parse import urlparse
from zoneinfo import ZoneInfo
from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
JOBS_DIR = os.path.expanduser(os.environ.get("JOBS_DIR", "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/f"))
OUT = os.path.join(JOBS_DIR, "out"); os.makedirs(OUT, exist_ok=True)
ME_FILE = os.environ.get("ME_JSON", "/root/jobs-private/me.json")
P = json.load(open(os.path.join(JOBS_DIR, "profile.json")))
for _k in ("resume", "cover_letter"):
    if P.get(_k): P[_k] = os.path.expanduser(P[_k])
try:   # contact details: the private me.json wins over profile.json
    _me = json.load(open(ME_FILE))
    for _k in ("email", "phone"):
        if _me.get(_k): P[_k] = _me[_k]
except Exception:
    pass
ANS = json.load(open(os.path.join(JOBS_DIR, "answers.json"))) if os.path.exists(os.path.join(JOBS_DIR, "answers.json")) else {}
SUBMIT = "--submit" in sys.argv
HEADED = "--headed" in sys.argv
PACE = (float(sys.argv[sys.argv.index("--pace") + 1]), float(sys.argv[sys.argv.index("--pace") + 2])) if "--pace" in sys.argv else (20, 60)
JOB_TIMEOUT = int(os.environ.get("BZ_JOB_TIMEOUT", "600"))
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
ATS = "breezy"
TZ = ZoneInfo("America/Los_Angeles")   # the browser context's time zone (today's-date fields)
SITE_HOST = re.compile(r"(^|\.)breezy\.hr$", re.I)   # the Breezy hosts (company portals, app.breezy.hr, assets-cdn) whose refusals pause the batch
MAX_LOADS = 6   # page loads per posting (brief 2026-12-23)
BLOCKS = os.path.join(os.path.dirname(HERE), "pipeline", "blocks.json")
REFUSE_CODES = (401, 403, 406, 429, 503)

# ---- the shared answer rules, taken from apply.py's source (apply.py runs its CLI at import time, so it is not imported)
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
exec(_seg("NEVER_APPLY=", "\n"), G)
exec(_seg("JUNIOR_LEVEL=", "\n"), G); JUNIOR_LEVEL = G["JUNIOR_LEVEL"]   # applicant 2026-10-16: explicit I-IV / L1-L4 levels are junior
exec(_seg("NJ_LOC=", "\n    return None\n") + "\n    return None\n", G)   # applicant: no NJ hybrid/on-site roles, no investment-bank roles on site in New York
TEXT_RULES, CHOICE_RULES, pick, best_index, _match, mask_hear, NEVER_APPLY, tech_answer, location_block = (G[k] for k in ("TEXT_RULES", "CHOICE_RULES", "pick", "best_index", "_match", "mask_hear", "NEVER_APPLY", "tech_answer", "location_block"))
HEAR_Q, HEAR_BAD = G["HEAR_Q"], G["HEAR_BAD"]
FIRST, LAST = G["first"], G["last"]
_sal = pick("salary expectations", TEXT_RULES) or ""
_m = re.search(r"\d[\d,]{4,}", _sal)
SALARY_NUM = _m.group(0).replace(",", "") if _m else None

# 'have you applied to us before?': answered from the applicant's own submitted applications to the company, as apply.py
# does (its prior_company_apps and the run_one patterns); when apply.py's layout no longer allows this, the generic rule answers
try:
    G.update({"OUT": OUT, "JOBS_DIR": JOBS_DIR, "HERE_REPO": os.path.dirname(os.path.dirname(HERE))})
    exec(_seg("GENERIC_TOKENS=", "\n# companies the applicant never wants"), G)
    exec(_seg("BOARD_ALIAS=", "\ndef applied_elsewhere"), G)
    exec(_seg("APPLIED_BY_APPLICANT=", "\n"), G)
    exec(_seg("def prior_company_apps(", "\nasync def run("), G)
    prior_rules = G["prior_rules"]
    prior_company_apps = G["prior_company_apps"]
except Exception as _e:
    prior_company_apps = prior_rules = None
    print(f"[bz] note: apply.py's prior-application helper could not be loaded ({type(_e).__name__}); 'applied before' uses the generic rule", file=sys.stderr)

# ---- questions the shared tables phrase differently (the Jobvite filler's set). Each line restates an applicant answer
# that apply.py already records (cited), so nothing new is decided here; they apply only when the shared tables have no
# rule for the label.
SITE_CHOICE_RULES = [
    # apply.py CHOICE_RULES "(uses|use) text messag|text messag.{0,80}(interview|application|hiring|recruit)|consent to (receive )?(sms|text)"
    # -> Yes (applicant: consent -> yes): texts about this application / position
    (r"(contact|reach|text|message) you (via |by )?(text|sms)\b.{0,40}(position|application|role|job|interview)|\btext you about (your|this|the) (application|position|role|candidacy)|via text about (this|the|your) (position|role|job|application)", ["Yes", "yes"]),
    # apply.py CHOICE_RULES "would you be interested in hearing about contract roles" -> No (applicant: full-time only)
    (r"full[- ]time or part[- ]time|part[- ]time or full[- ]time|(desired|preferred) (employment|job|work) (type|status)", ["Full-Time", "Full-time", "Full time", "Full Time"]),
]

RESUME_VARIANTS = {"exec": "Ambarish_Krishnamurthy_Executive_Resume.pdf", "main": "Ambarish_Krishnamurthy_Resume.pdf", "blockchain": "Ambarish_Krishnamurthy_Blockchain_AI_Resume.pdf"}
EXEC_RESUME = os.path.join(JOBS_DIR, RESUME_VARIANTS["exec"])
def resume_for(item):
    v = RESUME_VARIANTS.get(str(item.get("resume") or ""))
    if v and os.path.exists(os.path.join(JOBS_DIR, v)): return os.path.join(JOBS_DIR, v)
    title = item.get("title") or ""
    if os.path.exists(EXEC_RESUME) and re.search(r"\b(CTO|Chief|VP|SVP|Vice President|Head of|Director|Manager)\b", title, re.I) and not re.search(r"Architect", title, re.I):
        return EXEC_RESUME
    return P["resume"]
_RESUME_TEXT = {}
def resume_text(path):
    """Plain text of a resume PDF (for the paste fallback and for 'is a GitHub link in your resume?'); '' if unreadable."""
    if path not in _RESUME_TEXT:
        try:
            from pdfminer.high_level import extract_text
            _RESUME_TEXT[path] = re.sub(r"\n{3,}", "\n\n", extract_text(path)).strip()
        except Exception:
            _RESUME_TEXT[path] = ""
    return _RESUME_TEXT[path]

# ---- guards (never answered by the filler; the applicant answers these) - the reviewed set from apply_oraclecloud.py / apply_jobvite.py
AI_CERT = re.compile(r"personally (completed|filled|prepared|written|wrote|answered)|(completed|filled( out)?|written|prepared) (this|the|my) (application|form) (myself|personally|on my own|without)|"
                     r"no (ai|artificial intelligence)\b|without (the )?(use of |help of |assistance of )?(any )?(ai|artificial intelligence|generative)|(ai|artificial intelligence) (was|were|has been|have been) (not )?used|"
                     r"(did|have) (not |n.t )?use[d]? (any )?(ai|artificial intelligence|chatgpt|generative)|are you an ai\b|ai agent (is|was) (applying|completing)|ai policy|ai assistance|"
                     r"(certify|attest|confirm) .{0,60}(own words|not (been )?(generated|written)|myself)", re.I)
AI_CERT_STRONG = re.compile(r"personally (completed|filled|prepared|written|wrote|answered)|(completed|filled( out)?|written|prepared) (this|the|my) (application|form) (myself|personally|on my own|without)|"
                            r"no (ai|artificial intelligence)\b|without (the )?(use of |help of |assistance of )?(any )?(ai|artificial intelligence|generative)|(did|have) (not |n.t )?use[d]? (any )?(ai|artificial intelligence|chatgpt|generative)|"
                            r"(answers|responses|application|statements|work|writing) (provided |given |submitted )?(here(in)? )?(are|is|were|was) (entirely |all |wholly |solely )?my own|(certify|attest|confirm) .{0,60}(own words|my own|not (been )?(generated|written)|myself)", re.I)
AI_CONSENT = re.compile(r"transcri|note-?tak|record(ing)? (of )?(your|the|my) interview|interview (notes|recordings?)|(ai|artificial intelligence) (to|in) (screen|review|evaluat|assess|match)", re.I)
# a human-verification question inside the form ('To confirm you are a human, which of the following is a real color'): it is
# a human check, so the filler never answers it, not even from an "answers" override; the applicant answers it by hand
HUMAN_Q = re.compile(r"confirm (that )?you('re| are) (a )?(human|real person|not a (robot|bot))|are you (a )?(human|robot|bot)\b|not a robot|prove (that )?you('re| are) (a )?(human|real)|human verification|human check|"
                     r"anti-?(spam|bot) (question|check)|which of the following is (a |an )?(real |actual )?(color|colour|animal|fruit|vegetable|number|day|month|shape)|type the (word|letters|characters)|what is \d+\s*(\+|plus|x|times|-|minus)\s*\d+", re.I)
# brief 2026-12-23: self-ratings are never answered by a bot (the applicant's own assessment)
SELF_RATING = re.compile(r"\brate (yourself|your (own )?(skill|proficiency|level|experience|expertise|knowledge|abilit|competenc|familiarity|comfort))|on a scale (of|from) (\d|one|zero)|\bscale of (1|one)\b|"
                         r"self[- ]?(rating|assessment|evaluation)|how would you (rate|grade|score) (yourself|your)", re.I)
VISA_STATUS_Q = re.compile(r"\b(based on|because of|by virtue of|derived from|depend\w* on|through|status as)\b.{0,60}\b(spouse|dependent|h-?1b|h-?4|l-?1|l-?2|f-?1|j-?1|opt|cpt|ead|tn|visa|asylum|refugee|daca|tps)\b", re.I)
COMMUTE_Q = re.compile(r"^(?!.*\b(willing to relocate|or relocate|able to relocate)\b).*\b(live|living|reside|residing|located|based)\b.{0,30}\b(within|in|near)\b.{0,50}\b(commut\w*|the office|office location|this location|job location|(the|our|designated|nearest)\b.{0,30}\b(office|hub|site|location))", re.I)
# 'can you work on site 5 days a week?': the applicant's location rule (2026-10-08) is never 5 days a week in an office, so a
# rule that says Yes is a conflict here (left for the applicant), in the Bay Area too
FIVE_DAYS_Q = re.compile(r"(5|five) days? (per|a|each|every) week|5 days/week|(5|five)[- ]days?[- ](on-?site|in[- ]office|in[- ]person|in the office)|\b5x\b|fully on-?site|100% (on-?site|in[- ]office)", re.I)
DISC = re.compile(r"non-?compete|non-?solicit|financial interest|conflict of interest|relatives?\b|family member|government official|convicted|felony|yes, i (have|had) (a |an )?(disabilit|relative|conflict|criminal|conviction)|^\s*i have a disability", re.I)
ACK = re.compile(r"i (have read|acknowledge|agree|understand|consent|certify|confirm|accept)|terms and conditions|privacy (notice|policy|statement)|^accept\*?$|by (selecting|checking|clicking)", re.I)
# the current employer's business with the hiring company (reseller / customer / partner / its staff on site): facts the
# applicant knows and the rules do not
EMPLOYER_REL = re.compile(r"(current|previous|past|your) employer.{0,90}\b(a |an )?(reseller|partner|customer|client|vendor|supplier|distributor|competitor|relationship|business with)\b|\b(reseller|distributor|supplier|vendor) of\b|personnel .{0,90}(on ?site|at your employer|your employer)|interact with .{0,80}personnel|provides? (services|products) to your employer|"
                          r"\bwork(s|ing)? with (a |an |any |one of )?.{0,40}\b(clients?|customers?|channel partners?|partners?|resellers?|vendors?|suppliers?)\b", re.I)
CONSENT_Q = re.compile(r"\b(consent|permission|i agree|agree to|acknowledge|i understand)\b|grant(ing)? .{0,40}permission|"
                       r"(keep|retain|store|hold) (on to )?your (application|information|data|resume|profile|details)|reach out (to you )?(about|if|when|for) .{0,40}(roles?|positions?|opportunit)|"
                       r"considered for other (roles|positions|opportunities|openings|jobs)", re.I)
ACK_OPT = re.compile(r"^\s*(yes,? )?i (hereby )?(understand|acknowledge|agree|consent|accept)|^\s*(i agree|agree|accept|acknowledged?)\.?\s*$", re.I)
ACK_TOPIC = re.compile(r"record|interview|video|audio|photograph|screenshot|consent|acknowledg|privacy|policy|terms|notice|understand|agree|permission|disclos", re.I)
ACK_ASK = re.compile(r"please acknowledge|acknowledge (this|the|that|receipt)|confirm (your )?(understanding|acknowledg|acceptance)|indicate (your )?(acknowledg|acceptance|understanding)", re.I)
OTHER_PERSON_Q = re.compile(r"\b(parent|caregiver|guardian|mother|father|spouse|partner)s?\b.{0,40}\b(education|degree|school|occupation|employ|status|served|veteran|military)|\b(education|degree)\b.{0,30}\b(of|for) (your )?(parent|caregiver|guardian|mother|father)", re.I)
SALARY_SHARE = re.compile(r"(would you like|do you want|are you willing|willing) to (share|provide|disclose) (your )?(salary|compensation|pay)", re.I)
MARKETING = re.compile(r"marketing|newsletter|job alerts?|updates about new job|new job opportunities|talent community|text messages?|\bsms\b|whatsapp|news and events|promotional|linkedin recruiter|"
                       r"\b(receive|get|send me|sign me up|sign up for|subscribe( to)?)\b.{0,40}\b(career|careers|recruiting|e-?mails?|news|updates|communications?|messages|alerts|events|offers|promotions?)\b", re.I)
VET_Q = re.compile(r"veteran|military", re.I)
VET_BAD = re.compile(r"^\s*(i am a |i identify as (a|one)|yes\b|protected veteran$)|^\s*(disabled|recently separated|active duty|armed forces|special disabled|vietnam era|newly separated|other protected|veteran$|veteran other)", re.I)
DIS_Q = re.compile(r"disabilit", re.I)
DIS_BAD = re.compile(r"^\s*yes\b|^\s*i have a disability", re.I)
RACE_Q = re.compile(r"\brace\b|races|racial|ethnic", re.I)
NEG_OPT = re.compile(r"^\s*no\b|\bnot\b|\bnever\b|\bdon'?t\b|\bdo not\b|\bhave not\b|\bhaven'?t\b|\bnone\b", re.I)
DECLINE_OPT = re.compile(r"wish|decline|prefer not|not to (say|answer|disclose|identify)|choose not|self[- ]identif", re.I)
# a label that says nothing on its own ('Choose One' under a heading): the section heading above it is the question
GENERIC_LABEL = re.compile(r"(please )?(choose|select)( one| an option| all that apply)?:?|answer|response|your (answer|response)|options?|yes/no", re.I)
ACK_LABEL = re.compile(r"acknowledg|agree|certif|attest|accept|confirm|understand", re.I)
# the generic 'previously worked / currently work for <company>' rule also matches 'experience in your current or former jobs ...'
# and 'currently work with a <company> client': there it answers a different question, so it is not used
EMPLOY_RULE = re.compile(r"previously,\? \(applied\|worked\|employed\)|\(ever\|currently\|previously\) \(work\|employ")
EMPLOY_MISFIRE = re.compile(r"\bexperience\b|\bwork(s|ing)? with\b|\bclients?\b|\bcustomers?\b|channel partner", re.I)
# the source question: LinkedIn when offered, else a job board / internet option (never a referral, recruiter, employee, event)
SOURCE_Q = re.compile(r"hear about|learn about|find out about|how did you (first |initially )?(hear|learn|find)|(?<!open[- ])(?<!data )\bsource\b(?! (?:code|control|of (?:truth|funds|income)))|where did you (see|find|hear)", re.I)
INTERNET_OPT = re.compile(r"job ?boards?|job (site|website|search|posting)s?|online|internet|web ?site|search engine|google|career ?(site|page|website)|company (web ?site|careers?)", re.I)
NOTICE_Q = re.compile(r"notice period|how (soon|quickly) can you start|available to start|availability to start|start date|before being able to start|when (can|could) you (start|begin|join)", re.I)
START_DATE_Q = re.compile(r"(desired|preferred|earliest|available|availability|possible) (start|starting) date|earliest date .{0,40}\bstart|start date|date (you are|you're) available|date available|available to start|earliest availability|availability to (start|begin|join)|when (can|could) you (start|begin|join)", re.I)
TODAY_Q = re.compile(r"today'?s? date|signature date|date signed|^date\*?$|^signed on|date of signature|current date", re.I)
RESIDE_IF_Q = re.compile(r"^\s*if you (currently )?(live|reside|are located|are based) in (?!.*\b(california|ca|santa clara|san jose|bay area|silicon valley|united states|the us|usa)\b)", re.I)
NA_OPT = re.compile(r"^\s*n/?a\b|not applicable|(do not|don.t) (live|reside)|does not apply|not in (that|this) (state|city)", re.I)
GITHUB_Q = re.compile(r"(link|url).{0,40}(portfolio|github).{0,60}(resume|cv)|(portfolio|github).{0,60}(included|listed|in|on) (in |on )?your (resume|cv)", re.I)
IF_FOLLOWUP = re.compile(r"^\s*(if (yes|so|applicable|other|you were referred|referred|you answered|you selected)|please (list|provide|explain|specify).{0,30}(if|referr))|who (can we thank|referred you)|"
                         r"^\s*if (your|the|my) .{0,40}(w(as|ere) not|is not|are not|isn.t|aren.t) listed|not listed (above|here)|^\s*if (none|other) of the above|^\s*(please )?specify( other)?:?$", re.I)
# an education-level list without 'Bachelor of Engineering' (a questionnaire dropdown): the generic 'Bachelor' preference
# would land on the first Bachelor option (e.g. 'Bachelor of Arts'). The degree on record in apply.py
# ('Bachelor of Engineering, Computer Science and Engineering') is a science / engineering degree: that option is used.
EDU_LEVEL_Q = re.compile(r"highest (level of )?(education|degree|schooling)|education(al)? level|level of education|degree (completed|obtained|earned|attained)", re.I)
BACHELOR_ARTS = re.compile(r"bachelor'?s? of (fine )?arts|\bB\.?F?\.?A\.?(?![a-z])", re.I)
BACHELOR_SCI = re.compile(r"bachelor'?s? of (science|engineering|technology)|\bB\.?(S|E|Tech)\.?(?![a-z])", re.I)
# Breezy's built-in "Which location are you applying for" (the posting's own location list): the rules answer first; with no
# rule or no matching option, the option for the applicant's own area (SF Bay Area / California), else the US-wide or
# remote option for a remote role, else New York City for an NYC hybrid role (relocation: NYC only). Nothing else is guessed.
PREF_LOC_Q = re.compile(r"which (location|office|city|site|hub|metro)s? (are you|would you be|do you want to be|is closest)|location (are you|you are|you're) applying|preferred (work )?location|desired (work )?location", re.I)
def pref_loc_index(opts, gate_why):
    k = next((i for i, o in enumerate(opts) if BAY_RE.search(o or "") or re.search(r"\bcalifornia\b|,\s*CA\b", o or "", re.I)), None)
    if k is None and str(gate_why or "").startswith("remote"):
        k = next((i for i, o in enumerate(opts) if re.match(r"\s*(united states( of america)?|usa|us|u\.s\.(a\.)?|remote|anywhere|nationwide|any location)\b", o or "", re.I)), None)
    if k is None and str(gate_why or "").startswith("NYC"):
        k = next((i for i, o in enumerate(opts) if NYC_RE.search(o or "")), None)
    return k

def log(tag, msg): print(f"[bz {tag}] {msg}", file=sys.stderr, flush=True)
PRINTED = set()   # tags whose one stdout JSON line has been printed
norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())
def loose(s):
    s = re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()
    s = re.sub(r"^(i am|i m|im|i)\s+", "", s)
    return re.sub(r"\bdeclines\b", "decline", s)

def usable(texts, label):
    # apply.py's source-question mask ('never a referral / recruiter option'); not on a Yes/No list, where it would hide both
    # answers of 'Were you referred ...? No, I was not referred / Yes, I was referred'
    yn = any(re.match(r"\s*(yes|no)\b", t or "", re.I) for t in texts)
    out = list(texts) if yn else mask_hear(texts, label)
    if yn:   # the work-authorization masks still apply on a Yes/No list ('Yes, but I will require sponsorship', 'Yes - Permanent Resident': the applicant is a U.S. citizen)
        auth, status = G["AUTH_LBL"].search(label or ""), G.get("STATUS_LBL") and G["STATUS_LBL"].search(label or "")
        out = ["" if t and ((auth and G["sponsor_claim"](t)) or (status and G["status_claim"](t))) else t for t in out]
    if VET_Q.search(label or ""): out = ["" if VET_BAD.search(t or "") else t for t in out]
    if DIS_Q.search(label or ""): out = ["" if DIS_BAD.search(t or "") else t for t in out]
    return out
def rank(texts, prefs, label):
    """Index of the option matching the earliest preference: exact / leading / whole-word (apply.py's best_index), then a
    loose match ('I am not a protected veteran' = 'I AM NOT A PROTECTED VETERAN'). A positive preference never picks a
    negated option. A plain 'No' with no matching option picks the single negative option."""
    u0 = usable(texts, label)
    for p in prefs or []:
        if not isinstance(p, str) or p == "__ASK__": continue
        u = [t if not (t and NEG_OPT.search(t) and not NEG_OPT.search(p)) else "" for t in u0]
        k = best_index(u, p)
        if k is not None: return k
        lp = loose(p)
        k = next((i for i, t in enumerate(u) if t and lp and (loose(t) == lp or loose(t).startswith(lp + " "))), None)
        if k is not None: return k
    if prefs and isinstance(prefs[0], str) and re.fullmatch(r"\s*no\s*", prefs[0], re.I):
        neg = [i for i, t in enumerate(u0) if t and NEG_OPT.search(t)]
        if len(neg) == 1: return neg[0]
    return None
def rules_value(label, table, q=None):
    """apply.py's pick() (same tables, same order, per-job rules first), except that the generic 'worked for <company>
    before' rule is passed over where it answers a different question: the next matching rule answers instead."""
    rules = (G["JOB_CHOICE_RULES"] + CHOICE_RULES) if table == "choice" else (G["JOB_TEXT_RULES"] + TEXT_RULES)
    label = (label or "").translate(G["_PLAIN"]); qq = (q or label or "").translate(G["_PLAIN"])   # special hyphens and spaces, as in apply.py (2026-12-31)
    if table == "choice":
        pv = G["place_prefs"](label)
        if pv: return pv
    i = G["best_rule"](label, rules, lambda pat: bool(EMPLOY_RULE.search(pat) and EMPLOY_MISFIRE.search(qq)))
    if i < 0: return None
    val = rules[i][1]
    return G["fit_ask"](label, G["JOB_WHY"] or val if isinstance(val, str) and (val == "\x00WHY_US\x00" or val == G["ANS"].get("why_us")) else G["pay_fit"](label, val))   # a length the question sets ("in 2-3 sentences") is kept (2026-12-31)
def choice_for(label, q=None):
    v = rules_value(label, "choice", q)
    if v is None:
        v = next((val for pat, val in SITE_CHOICE_RULES if re.search(pat, (label or "").lower())), None)
    if v is None: return None
    return v if isinstance(v, list) else [v]
def text_for(label, q=None):
    v = rules_value(label, "text", q)
    return v if isinstance(v, str) and v.strip() else None

def years_index(opts, n):
    """A years-of-experience bucket list ('Less than 3 years', '3 to 5 years', 'More then 7 years'): the bucket holding n."""
    for i, o in enumerate(opts):
        s = (o or "").lower().replace("then", "than")
        m = re.search(r"(\d+)\s*(-|–|to)\s*(\d+)", s)
        if m and int(m.group(1)) <= n <= int(m.group(3)): return i
        if m: continue
        m = re.search(r"(less|fewer) than (\d+)|under (\d+)|up to (\d+)", s)
        if m:
            hi = int(next(g for g in m.groups()[1:] if g))
            if n < hi or (m.group(4) and n == hi): return i
            continue
        m = re.search(r"(more|greater) than (\d+)|over (\d+)", s)
        if m:
            if n > int(next(g for g in m.groups()[1:] if g)): return i
            continue
        m = re.search(r"(\d+)\s*(\+|or more|or greater|years? or more|years?\+)|at least (\d+)", s)
        if m and n >= int(m.group(1) or m.group(4)): return i
    return None

# ---- the location gate (as apply_jobvite.py)
REMOTE_RE = re.compile(r"\bremote\b|work from home|\bwfh\b|home[- ]based|anywhere in the (us|u\.s\.|usa|united states)|telecommut", re.I)
HYBRID_RE = re.compile(r"\bhybrid\b", re.I)
ONSITE_RE = re.compile(r"\bon-?site\b|\bin[- ]office\b|\bin[- ]person\b|office[- ]based", re.I)
BAY_RE = re.compile(r"san francisco|bay area|silicon valley|palo alto|menlo park|mountain view|sunnyvale|san jose|santa clara|redwood city|redwood shores|san mateo|foster city|burlingame|san bruno|millbrae|daly city|san carlos|"
                    r"belmont,? (ca|california)|cupertino|milpitas|los altos|los gatos|campbell,? (ca|california)|saratoga,? (ca|california)|oakland|emeryville|berkeley(?! heights)|alameda|san leandro|hayward|fremont,? (ca|california)|"
                    r"newark,? (ca|california)|union city,? (ca|california)|pleasanton|dublin,? (ca|california)|livermore|san ramon|walnut creek|concord,? (ca|california)|east palo alto|half moon bay|sausalito|san rafael|mill valley|novato|richmond,? (ca|california)|brisbane,? (ca|california)", re.I)
NYC_RE = re.compile(r"new york,? (new york|ny)\b|new york city|\bnyc\b|manhattan(?! beach)|brooklyn|queens|long island city|\bbronx\b|staten island|^\s*new york\s*(,\s*(us|usa|united states))?\s*$", re.I)
LA_RE = re.compile(r"los angeles|\bL\.?A\.?,? (ca|california)\b|santa monica|culver city|playa vista|marina del rey|venice,? (ca|california)|el segundo|burbank|pasadena,? (ca|california)|glendale,? (ca|california)|beverly hills|west hollywood|"
                   r"hollywood,? (ca|california)|century city|long beach,? (ca|california)|torrance|manhattan beach|hawthorne,? (ca|california)|inglewood|studio city|sherman oaks|woodland hills|calabasas", re.I)
NON_US_RE = re.compile(r"canada|toronto|vancouver|montreal|united kingdom|\buk\b|england|london|ireland|dublin(?!,? (ca|california|oh|ohio))|germany|berlin|munich|france|paris|spain|madrid|barcelona|portugal|lisbon|netherlands|amsterdam|poland|"
                       r"india|bangalore|bengaluru|hyderabad|pune|chennai|mumbai|noida|gurgaon|singapore|australia|sydney|melbourne|japan|tokyo|mexico|brazil|argentina|colombia|costa rica|philippines|israel|tel aviv|emea|apac|latam|europe|"
                       r"romania|ukraine|serbia|belgrade|czech|hungary|sweden|denmark|norway|finland|switzerland|austria|italy|greece|turkey|dubai|south africa|nigeria|kenya|egypt|china|hong kong|taiwan|korea|vietnam|thailand|malaysia|indonesia|new zealand", re.I)
US_STATES = ["Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware", "Florida", "Georgia", "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine", "Maryland",
             "Massachusetts", "Michigan", "Minnesota", "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada", "New Hampshire", "New Jersey", "New Mexico", "New York", "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon",
             "Pennsylvania", "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah", "Vermont", "Virginia", "Washington", "West Virginia", "Wisconsin", "Wyoming", "District of Columbia"]
US_RE = re.compile(r"united states|\busa\b|\bu\.s\.(a\.)?|\bus\b|nationwide|north america|" + "|".join(re.escape(s) for s in US_STATES), re.I)
_NEGATED = re.compile(r"\b(not|no|never|don'?t|doesn'?t|isn'?t|aren'?t|won'?t|without|nor)\b[^.;]{0,40}$", re.I)
FIVE_DAY_RE = re.compile(r"(5|five) days? (a|per|each|every) week.{0,40}(office|on-?site|in[- ]person)|(office|on-?site|in[- ]person).{0,40}(5|five) days? (a|per|each|every) week|"
                         r"(in the office|on-?site|in[- ]office|in[- ]person) full[- ]time|full[- ]time (in the office|on-?site|in[- ]office|in[- ]person)|fully (on-?site|in[- ]office|in[- ]person)|100% (on-?site|in[- ]office|in[- ]person|in the office)|"
                         r"(monday|mon) (through|to|-|–) (friday|fri) (in|at|from) (the|our) office|(5|five)[- ]day (in[- ]office|on-?site|return[- ]to[- ]office|rto|office)", re.I)
def five_days(text):
    """A posting that asks for 5 days a week in the office ('expected to work in the office full-time'), not negated."""
    for m in FIVE_DAY_RE.finditer(text or ""):
        if not _NEGATED.search(text[max(0, m.start() - 60):m.start()]): return m.group(0)
    return None

def location_gate(item, desc=""):
    """(verdict, reason): verdict 'ok', 'out' or 'unknown' (the work mode is not stated; read the posting and decide again).
    The rule (applicant, 2026-10-08): remote roles in the USA; SF Bay Area roles in any work mode, never 5 days a week in the
    office; New York City hybrid; Los Angeles hybrid. Hybrid anywhere else, and on-site outside the Bay Area, are out."""
    loc, where, title = str(item.get("loc") or ""), str(item.get("where") or "").lower(), str(item.get("title") or "")
    jd = " ".join(x for x in (str(item.get("jd") or ""), desc or "") if x)
    head = f"{loc} | {title}"
    hybrid = bool(HYBRID_RE.search(head) or "hybrid" in where)
    remote = where.startswith("remote") or (bool(REMOTE_RE.search(head)) and not hybrid)
    if remote:
        if NON_US_RE.search(loc) and not US_RE.search(loc) and not BAY_RE.search(loc):
            return "out", "remote, but outside the USA"
        states = {s for s in US_STATES if re.search(r"\b" + re.escape(s) + r"\b", loc)}
        if len(states) >= 3 and "California" not in states and not re.search(r"\bCA\b", loc):
            return "out", "remote, but only for residents of states that do not include California"
        return "ok", "remote (USA)"
    five = five_days(jd + " " + loc)
    jd_hybrid = bool(HYBRID_RE.search(jd))
    onsite = bool(ONSITE_RE.search(head) or "onsite" in where or "on-site" in where)
    if BAY_RE.search(loc) or where.startswith("bay"):
        if five: return "out", f"SF Bay Area role, but 5 days a week in the office ({five!r})"
        return "ok", "SF Bay Area" + (" (on-site: check the days in the office)" if onsite and not hybrid else "")
    place = "NYC" if (NYC_RE.search(loc) or (not loc.strip() and where in ("nyc", "ny-hybrid"))) else "Los Angeles" if (LA_RE.search(loc) or where.startswith("la-")) else None
    if place:
        if five: return "out", f"{place} role with 5 days a week in the office (only {place} hybrid is allowed)"
        if hybrid or (jd_hybrid and not onsite): return "ok", f"{place} hybrid"
        if onsite: return "out", f"{place} on-site (only {place} hybrid is allowed)"
        return "unknown", f"{place} role, work mode not stated (only {place} hybrid is allowed)"
    if hybrid or (jd_hybrid and not onsite and not REMOTE_RE.search(jd)): return "out", f"hybrid outside the SF Bay Area, NYC and Los Angeles ({loc.strip()[:60] or where})"
    if onsite: return "out", f"on-site outside the SF Bay Area ({loc.strip()[:60] or where})"
    if not loc.strip() and not where: return "unknown", "no location given"
    return "out", f"not remote and not in the SF Bay Area, NYC or Los Angeles ({loc.strip()[:60] or where})"

def gate_with_page(item, info):
    """The location gate on what the posting page itself says: its location line wins over the queue's, JSON-LD
    TELECOMMUTE marks a remote role (unless the line says hybrid), and a remote role's applicant country must be the US."""
    it = dict(item)
    shown = str(info.get("location") or "").strip()
    if shown: it["loc"] = shown
    tele = str(info.get("ld_type") or "").upper() == "TELECOMMUTE"
    if tele and (not shown or REMOTE_RE.search(shown)) and not HYBRID_RE.search(shown): it["where"] = "remote"
    country = str(info.get("ld_country") or "")
    if tele and country and not US_RE.search(country):
        return "out", f"remote, but the posting's applicant location is {country[:60]}"
    return location_gate(it, info.get("desc") or "")

# ---- host etiquette: robots.txt, blocks.json pauses, refusals, page-load budget
def _blocks():
    try: return json.load(open(BLOCKS))
    except Exception: return {}
def paused(host):
    """(key, entry) when blocks.json pauses this host or its domain, else None."""
    b = _blocks()
    for k in (host, ".".join(host.split(".")[-2:])):
        v = b.get(k)
        try:
            if isinstance(v, dict) and time.time() < float(v.get("until") or 0): return k, v
        except (TypeError, ValueError): pass
    return None
def save_block(host, code, note):
    """A one-hour pause for a host that refused (merge-on-write: other lanes write blocks.json too; atomic replace)."""
    try:
        cur = _blocks()
        cur[host] = {"until": time.time() + 3600, "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": note}
        tmp = f"{BLOCKS}.tmp{os.getpid()}"
        with open(tmp, "w") as fh: json.dump(cur, fh, indent=1)
        os.replace(tmp, BLOCKS)
    except Exception as e:
        print(f"[bz] could not record the pause in blocks.json ({type(e).__name__})", file=sys.stderr)
REFUSED = {}   # host -> HTTP status, refusals seen in this run (the rest of the batch on that platform is skipped)
def refused_here(host):
    dom = ".".join(host.split(".")[-2:])
    return next((f"{h} answered {c}" for h, c in REFUSED.items() if h == host or h.endswith("." + dom) or h == dom), None)
_ROBOTS = {}
def _robots_rules(text):
    """Allow / Disallow rules of the '*' group(s) of a robots.txt."""
    groups, agents, rules, last_agent = [], [], [], False
    for line in text.splitlines():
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
    return [r for a, rs in groups if "*" in a for r in rs]
def robots_ok(url):
    """(allowed, why) for this URL under the host's robots.txt (read once per run). A refusal (401/403/406/429/503) records
    the one-hour pause; an unreadable robots.txt (5xx, network) allows nothing."""
    pu = urlparse(url); host = pu.hostname or ""
    if host not in _ROBOTS:
        try:
            r = urllib.request.urlopen(urllib.request.Request(f"https://{host}/robots.txt", headers={"User-Agent": UA}), timeout=30)
            _ROBOTS[host] = ("ok", _robots_rules(r.read().decode("utf-8", "replace")))
        except urllib.error.HTTPError as e:
            if e.code in REFUSE_CODES:
                REFUSED[host] = e.code; save_block(host, e.code, f"{ATS} filler: {e.code} on https://{host}/robots.txt (one-hour pause)")
                _ROBOTS[host] = ("refused", e.code)
            else:
                _ROBOTS[host] = ("ok", []) if 400 <= e.code < 500 else ("unreadable", e.code)   # no robots.txt (404): everything allowed
        except Exception as e:
            _ROBOTS[host] = ("unreadable", type(e).__name__)
        LAST_LOAD.setdefault(host, time.time() - 3.5)   # the first page waits a moment after robots.txt
    state, rules = _ROBOTS[host]
    if state == "refused": return False, f"{host} answered {rules} to robots.txt (paused 1 h in blocks.json)"
    if state == "unreadable": return False, f"robots.txt of {host} unreadable ({rules}): nothing fetched"
    path = (pu.path or "/") + ("?" + pu.query if pu.query else "")
    best = None
    for allow, pat in rules:
        rx = "^" + re.escape(pat.rstrip("$")).replace(r"\*", ".*") + ("$" if pat.endswith("$") else "")
        if re.match(rx, path) and (best is None or len(pat) > len(best[1]) or (len(pat) == len(best[1]) and allow)): best = (allow, pat)
    return (True, "allowed") if best is None or best[0] else (False, f"robots.txt disallows {best[1]}")
LAST_LOAD = {}   # host -> time of the last page load (5+ s apart on a host)
async def goto(page, job, url, **kw):
    host = urlparse(url).hostname or ""
    n = job.report.get("page_loads", 0)
    if n >= MAX_LOADS: raise RuntimeError(f"page-load budget ({MAX_LOADS} per posting) reached")
    wait = LAST_LOAD.get(host, 0) + random.uniform(5.2, 7.5) - time.time()
    if wait > 0: await asyncio.sleep(wait)
    LAST_LOAD[host] = time.time(); job.report["page_loads"] = n + 1
    return await page.goto(url, wait_until="domcontentloaded", timeout=60000, **kw)
def watch_refusals(page, job):
    """The first 401/403/406/429/503 from a Breezy host: a one-hour pause in blocks.json; the item stops at its next check."""
    def on_resp(resp):
        try:
            st = resp.status
            if st not in REFUSE_CODES: return
            h = urlparse(resp.url).hostname or ""
            if not SITE_HOST.search(h) or h in REFUSED: return
            REFUSED[h] = st
            save_block(h, st, f"{ATS} filler (apply_{ATS}.py): {st} on {resp.url[:100]} (one-hour pause)")
            job.report["refused"] = {"host": h, "code": st, "url": resp.url[:120]}
            log(job.tag, f"{h} answered {st}: one-hour pause recorded in blocks.json")
        except Exception: pass
    page.on("response", on_resp)
def refusal_stop(job):
    r = job.report.get("refused")
    if not r: return False
    job.report["result"] = f"NOT SUBMITTED: {r['host']} refused (HTTP {r['code']}); paused 1 h in blocks.json"
    return True

# ---- page helpers
CHALLENGE_JS = r"""()=>{
 // a CAPTCHA the person would have to solve. reCAPTCHA v2 *invisible* keeps a badge iframe (anchor, size=invisible) and a
 // hidden challenge frame (bframe, visibility:hidden, top:-10000px) on the page: neither is a challenge until the bframe shows.
 // a visible reCAPTCHA v2 checkbox widget (div.g-recaptcha without data-size=invisible; JazzHR's 'Human Check') is reported
 // even when Google's iframe has not rendered (yet).
 const shown=(el)=>{const r=el.getBoundingClientRect(); if(r.width<40||r.height<40) return false;
   for(let e=el;e&&e.nodeType===1;e=e.parentElement){const cs=getComputedStyle(e); if(cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity)<0.05) return false;}
   return r.bottom>0&&r.right>0&&r.top>-500&&r.left<innerWidth+50;};
 const vis=e=>!!(e&&(e.offsetParent||e.getClientRects().length));
 const hits=[];
 for(const f of document.querySelectorAll('iframe')){
   const s=(f.getAttribute('src')||'')+' '+(f.title||'');
   if(/recaptcha\/(api2|enterprise)\/bframe|recaptcha challenge/i.test(s)){ if(shown(f)) hits.push('reCAPTCHA challenge'); continue; }
   if(/recaptcha\/(api2|enterprise)\/anchor/i.test(s)){ if(!/size=invisible/.test(s)&&!f.closest('.grecaptcha-badge')&&shown(f)) hits.push('reCAPTCHA checkbox'); continue; }
   if(/hcaptcha\.com|challenges\.cloudflare\.com|turnstile|captcha-delivery\.com|geo\.captcha|arkoselabs|funcaptcha|px-captcha|perimeterx/i.test(s)&&shown(f)) hits.push(s.slice(0,90));
 }
 for(const g of document.querySelectorAll('.g-recaptcha, .h-captcha, .cf-turnstile')){
   if((g.getAttribute('data-size')||'').toLowerCase()==='invisible'||g.closest('.grecaptcha-badge')) continue;
   if(!vis(g)&&!g.closest('#resumator-recaptcha')) continue;
   const lab=document.querySelector('#resumator-recaptcha-label');
   const what=g.classList.contains('h-captcha')?'hCaptcha':g.classList.contains('cf-turnstile')?'Turnstile':'reCAPTCHA checkbox';
   const t=what+(lab?' ('+(lab.innerText||'').replace(/[*\s]+$/,'').trim()+')':'');
   if(!hits.some(h=>h.startsWith(what))) hits.push(t); else if(lab) hits[hits.findIndex(h=>h.startsWith(what))]=t;
 }
 for(const sel of ['#px-captcha','#challenge-form','#cf-challenge-running']){const e=document.querySelector(sel); if(e&&shown(e)) hits.push(sel);}
 return hits;}"""
async def challenge(page):
    try: return await page.evaluate(CHALLENGE_JS)
    except Exception: return []
async def text(page):
    try: return await page.evaluate("()=>document.body.innerText")
    except Exception: return ""
async def dismiss_cookies(page):
    """Cookie banners: strictly necessary cookies only. Never a button inside the application form."""
    try:
        h = await page.evaluate_handle(r"""()=>{const re=/^(decline|decline all|reject|reject all|opt out|necessary only|only necessary.*|accept only necessary.*)$/i;
          return [...document.querySelectorAll('button, [role="button"]')].find(b=>!b.closest('form') && (b.offsetParent||b.getClientRects().length)
            && re.test(((b.innerText||'').trim()||b.getAttribute('aria-label')||'').replace(/\s+/g,' ').trim()))||null}""")
        el = h.as_element()
        if el:
            await el.click(timeout=2500); await page.wait_for_timeout(600); return True
    except Exception: pass
    return False

PAGE_INFO_JS = r"""()=>{
 const clean=s=>(s||'').replace(/\s+/g,' ').trim();
 const q=s=>{const e=document.querySelector(s); return e?clean(e.innerText):'';};
 let ld={};
 for(const s of document.querySelectorAll('script[type="application/ld+json"]')){
   try{const d=JSON.parse(s.textContent); for(const x of (Array.isArray(d)?d:[d])){ if(x&&/JobPosting/.test(String(x['@type']))) ld=x; }}catch(e){}
 }
 const alr=ld.applicantLocationRequirements;
 const country=Array.isArray(alr)?alr.map(a=>a&&a.name).filter(Boolean).join(', '):((alr&&alr.name)||'');
 const jl=Array.isArray(ld.jobLocation)?ld.jobLocation[0]:ld.jobLocation; const a=(jl&&jl.address)||{};
 const body=document.body?document.body.innerText:'';
 return {title:q('.banner h1')||q('h1'), location:q('.banner li.location')||q('ul.meta li.location'), type:q('.banner li.type'), department:q('.banner li.department'),
   ld_type:String(ld.jobLocationType||''), ld_country:country, ld_address:[a.addressLocality,a.addressRegion,a.addressCountry].filter(Boolean).join(', '),
   date_posted:String(ld.datePosted||''), valid_through:String(ld.validThrough||''), employment:String(ld.employmentType||''),
   apply_link:!!document.querySelector('a[href$="/apply"]'), closed:/position closed|no longer accepting candidates/i.test(body),
   form:!!document.querySelector('form[name="form"]'), desc:(q('#description .description')||q('.description')).slice(0,20000)};}"""

FIELDS_JS = r"""()=>{
 const clean=s=>(s||'').replace(/\s+/g,' ').trim();
 const strip=s=>clean(s).replace(/\s*[*✱]+\s*$/,'').trim();
 // the honeypot (.apply-field-extra: aria-hidden, off screen) and hidden (ng-hide) parts are never read or filled
 const hiddenUp=e=>!!e.closest('[aria-hidden="true"], .apply-field-extra, .ng-hide');
 const vis=e=>{ if(!e||hiddenUp(e)) return false; const r=e.getBoundingClientRect(); if(r.right<0||r.left<-1000) return false; return !!(e.offsetParent||e.getClientRects().length); };
 document.querySelectorAll('[data-bz]').forEach(e=>e.removeAttribute('data-bz'));   // indices from an earlier read are stale
 const form=document.querySelector('form[name="form"]')||document.querySelector('.application-container form, .application-form form');
 if(!form) return [];
 const typ=e=>(e.tagName==='INPUT'?(e.getAttribute('type')||'text'):e.tagName).toLowerCase();
 const ctrls=[...form.querySelectorAll('input, select, textarea')].filter(e=>!['hidden','file','submit','button','image','reset'].includes(typ(e))&&!/^hp_/i.test(e.name||e.id||'')&&vis(e));
 const prevHead=(el,tags)=>{ let n=el; while(n&&n!==form){ let s=n.previousElementSibling;
     while(s){ if(tags.includes(s.tagName)&&vis(s)) return s; const hs=[...s.querySelectorAll(tags.join(','))].filter(vis); if(hs.length) return hs[hs.length-1]; s=s.previousElementSibling; }
     n=n.parentElement; } return null; };
 const optText=(x)=>{ let l=x.id&&form.querySelector('label[for="'+CSS.escape(x.id)+'"]'); if(!l) l=x.closest('label'); if(l) return strip(l.innerText); const li=x.closest('li'); return strip(li?li.innerText:(x.value||'')); };
 const groups=[], seen=new Set();
 for(const e of ctrls){ if(seen.has(e)) continue; const t=typ(e); let els=[e];
   if(t==='radio'&&e.name) els=ctrls.filter(x=>typ(x)==='radio'&&x.name===e.name);
   else if(t==='checkbox'&&!e.closest('.consent-form, .gdpr-accept')){ const ul=e.closest('ul.options'); if(ul){ const cs=ctrls.filter(x=>typ(x)==='checkbox'&&x.closest('ul.options')===ul); if(cs.length>1) els=cs; } }
   els.forEach(x=>seen.add(x)); groups.push(els); }
 const out=[];
 groups.forEach((els,i)=>{
   const e=els[0], t=typ(e);
   els.forEach(x=>x.setAttribute('data-bz',String(i)));
   const consent=e.closest('.consent-form'), gdpr=e.closest('.gdpr-accept'), sub=e.closest('li.experience');
   const h=consent?null:prevHead(e,['H2','H3','H4']);
   let label=consent?strip(consent.innerText):(h?strip(h.innerText):'');
   if(sub) label=(label||'Experience')+': '+strip(e.getAttribute('placeholder')||e.name||t);
   if(!label) label=strip(e.getAttribute('placeholder')||e.getAttribute('aria-label')||e.name||'');
   const sec=prevHead(e,['H2']); const head=(sec&&sec!==h)?clean(sec.innerText):'';
   const qb=e.closest('li.question, .question, .multiplechoice, .dropdown'); const body=qb&&qb.querySelector('.question-body'); const ctx=(body&&vis(body))?clean(body.innerText):'';
   const reqMark=!!(h&&[...h.querySelectorAll('.required')].some(x=>!x.classList.contains('ng-hide')&&vis(x)));
   const req=reqMark||els.some(x=>x.required||x.getAttribute('aria-required')==='true');
   let kind='',opts=[],oidx=[],val='',multi=false,itype='',vcode=false;
   if(e.tagName==='SELECT'){ kind=e.multiple?'mselect':'select';
     [...e.options].forEach((o,j)=>{const ot=clean(o.text); if(o.value===''||/^\?/.test(o.value)||!ot||/^(select|choose|please select)\b/i.test(ot)) return; opts.push(ot); oidx.push(j);});
     const so=e.selectedIndex>=0?e.options[e.selectedIndex]:null; val=(so&&oidx.includes(e.selectedIndex))?clean(so.text):''; }
   else if(t==='radio'){ kind='radio'; opts=els.map(optText); val=els.map((x,j)=>x.checked?opts[j]:null).filter(x=>x).join('; '); }
   else if(t==='checkbox'){ kind='checkbox'; opts=els.map(x=>gdpr?strip((x.closest('label')||x.parentElement).innerText):(consent?label:optText(x))); multi=els.length>1; val=els.map((x,j)=>x.checked?opts[j]:null).filter(x=>x).join('; '); }
   else if(e.tagName==='TEXTAREA'){ kind='textarea'; val=e.value; }
   else { itype=t; kind=t==='date'?'date':(t==='tel'?'tel':(t==='number'?'number':'text')); val=e.value; if(e.readOnly||e.disabled) kind='readonly';
     vcode=(e.maxLength===4&&(e.inputMode==='numeric'||/^0+$/.test(e.getAttribute('placeholder')||''))); }
   if(sub) kind='subform';
   out.push({i,label,kind,req,opts,oidx,val:clean(val),multi,itype,vcode,name:e.name||'',head,ctx:ctx.slice(-1500)});
 });
 // questions the filler cannot answer itself: video responses, questionnaire file uploads, reference checks
 for(const w of form.querySelectorAll('.video-response-wrapper, .referencecheck, li.question input[type=file], .question input[type=file]')){
   if(w.tagName!=='INPUT'&&!vis(w)) continue; if(w.tagName==='INPUT'&&hiddenUp(w)) continue;
   const h=prevHead(w,['H2','H3']);
   out.push({i:-1,label:h?strip(h.innerText):'(question)',kind:w.classList.contains('referencecheck')?'reference':(w.tagName==='INPUT'?'file':'video'),
     req:!!(h&&[...h.querySelectorAll('.required')].some(x=>!x.classList.contains('ng-hide'))),opts:[],val:'',head:''});
 }
 return out;}"""
CTRL = lambda i: f'[data-bz="{i}"]'
FIELD_KINDS = ("text", "textarea", "select", "mselect", "radio", "checkbox", "date", "tel", "number", "readonly")

# Work History / Education sub-forms (Breezy's own: Company + Title, or School + Field of Study per entry) and the
# resume setting: read for the report; the filler never adds or edits an entry
SUBFORM_JS = r"""()=>{const res={};
 for(const [k,id] of [['Work History','work_required'],['Education','education_required']]){
   const h=document.getElementById(id); if(!h) continue;
   let s=h.nextElementSibling; while(s&&s.tagName!=='UL') s=s.nextElementSibling;
   const items=s?[...s.querySelectorAll('li.experience')]:[];
   const ins=items[0]?[...items[0].querySelectorAll('input:not([type=date])')]:[];
   res[k]={required:h.value==='required', entries:items.length, first_complete:ins.length>=2&&ins[0].value.trim()!==''&&ins[1].value.trim()!==''};
 }
 const rr=document.getElementById('resume_required'); res.resume=rr?rr.value:'';
 const sm=document.querySelector('form[name="form"] textarea[name="cSummary"]'); res.summary_filled=!!(sm&&sm.value.trim());
 return res;}"""
RESUME_STATE_JS = r"""()=>{
 const b=document.querySelector('.apply-buttons a.resume, form a.button.resume');
 const err=[...document.querySelectorAll('.file-input-container .error-container:not(.ng-hide) .error:not(.ng-hide)')].filter(e=>e.offsetParent).map(e=>(e.innerText||'').trim()).filter(Boolean).join(' ');
 if(err) return 'error: '+err.slice(0,120);
 if(!b) return 'none';
 const t=(b.innerText||'').replace(/\s+/g,' ').trim();
 if(/uploading/i.test(t)||document.querySelector('.progress-bar-container')) return 'uploading';
 if(b.querySelector('.fa-cloud-check')||b.classList.contains('gray')||/attached/i.test(t)) return 'attached: '+t;
 return 'idle: '+t;}"""

class Job:
    def __init__(self, item):
        self.item = item; self.tag = item["tag"]; self.url = item["url"]; self.title = item.get("title", "")
        self.report = {"tag": self.tag, "ats": ATS, "url": self.url, "company": item.get("company", ""), "title": self.title, "row": item.get("row", ""), "submitted": False, "result": "", "unanswered": [], "errors": [], "answers": {}}
        self.why = {}   # label -> why a field is left for the applicant
        self.resume = resume_for(item)
    def ans(self, label, val): self.report["answers"][(label or "")[:140]] = val
    def note(self, key, val):
        lst = self.report.setdefault(key, [])
        if val not in lst: lst.append(val)
    def miss(self, f, why=None, step=None):
        u = {"label": (f.get("label") or f.get("head") or "?")[:300], "type": f.get("kind")}
        if f.get("opts"): u["options"] = f["opts"][:25]
        why = why or self.why.get(u["label"])
        if why: u["why"] = why
        if step: u["step"] = step
        if not any(x["label"] == u["label"] and x.get("step") == u.get("step") for x in self.report["unanswered"]): self.report["unanswered"].append(u)

def contact_value(f):
    """The fixed contact / address / signature fields, by label (None: not one of them)."""
    low = re.sub(r"\s*:\s*$", "", (f["label"] or "").lower().strip())
    if re.search(r"(postal|zip) code extension|zip ?\+ ?4|plus ?4|^\+4$|middle (name|initial)|pronunciation|phonetic|maiden name|former (last )?name|other names?|second last name|previous last name", low): return ""
    if re.fullmatch(r"(chosen |preferred |legal )?(last name|family name|surname)( \(legal\))?", low): return LAST
    if re.fullmatch(r"(chosen |legal )?(first name|given name)( \(legal\))?", low): return FIRST
    if re.fullmatch(r"preferred (first )?name|known as|nickname", low): return text_for(f["label"]) or FIRST
    if re.fullmatch(r"suffix|name suffix|prefix|honorific|apt\.?(, suite.*)?|apartment.*|suite", low): return ""
    if re.search(r"address|street", low) and re.search(r"(line|ln)\.?\s*[2-9]\b|address\s*[2-9]\b|\b(apt|apartment|suite|unit)\b", low): return ""   # line 2: empty
    if re.fullmatch(r"(your )?e-?mail( address)?", low): return P["email"]
    if re.fullmatch(r"(street |home |mailing |current |residential )?address( line)?( ?1)?|street( address)?( line)?( ?1)?|street (number and )?name( or p\.?o\.? box)?", low): return P.get("street") or ""
    if re.fullmatch(r"(zip|postal)( code)?|zip/postal code", low): return P.get("zip") or ""
    if re.fullmatch(r"city|town|city/town", low): return P.get("city") or "Santa Clara"
    if re.fullmatch(r"county", low): return "Santa Clara"
    if re.fullmatch(r"state|state/province|province|region|state of residence", low): return "California"
    if re.fullmatch(r"country|country/region|country of residence", low): return "United States"
    if re.fullmatch(r"full name|legal full name|your (full |legal )?name|name", low): return P["name"]   # 2026-11-09: signature labels removed (decide() leaves e-signatures)
    if re.search(r"linkedin", low) and not re.search(r"\?|recruiter|status", low): return P["linkedin"]
    if re.fullmatch(r"(personal )?(web ?site|url|portfolio)( url)?", low): return P["linkedin"]
    return None

def today_local():
    return datetime.datetime.now(TZ).date()

def hear_index(opts, label):
    """Source question: an option naming LinkedIn, else the rules' order (job board / online job posting), else a job-board /
    internet option; never a referral, recruiter, employee or event option."""
    ok = [o if (o and not HEAR_BAD.search(o) and not re.search(r"referr|recruit|employee|event|fair|conference|agency|friend|internal|former|hiring manager|contractor", o, re.I)) else "" for o in opts]
    k = next((i for i, o in enumerate(ok) if o and re.search(r"linked\s?in", o, re.I) and not re.search(r"recruiter|inmail", o, re.I)), None)
    if k is not None: return k
    prefs = [p for p in (choice_for("How did you hear about this position?") or []) if isinstance(p, str)]
    head = prefs[:prefs.index("Social Media")] if "Social Media" in prefs else prefs
    k = rank(ok, head, label)
    if k is not None: return k
    k = next((i for i, o in enumerate(ok) if o and re.search(r"job ?boards?", o, re.I)), None)
    if k is None: k = next((i for i, o in enumerate(ok) if o and INTERNET_OPT.search(o)), None)
    if k is not None: return k
    tail = [p for p in (prefs[prefs.index("Social Media"):] if "Social Media" in prefs else []) if re.search(r"social", p, re.I)]   # LinkedIn is social media; never 'Other'
    return rank(ok, tail, label)

def notice_index(opts):
    """'Immediately (within 2 weeks at most)' on a bucket list ('0 - 15 Days', '15 - 30 Days', ...): the bucket that starts at 0
    and covers two weeks."""
    for i, o in enumerate(opts):
        m = re.match(r"\s*(0|zero)\s*(-|–|to)\s*(\d+)\s*(day|week)", o or "", re.I)
        if m:
            days = int(m.group(3)) * (7 if m.group(4).lower().startswith("week") else 1)
            if 14 <= days <= 31: return i
    for i, o in enumerate(opts):
        if re.search(r"^\s*(immediate(ly)?|asap|right away)|less than (2|two) weeks|under (2|two) weeks|within (2|two) weeks|(2|two) weeks or less|^\s*(1|one)\s*(-|–|to)\s*(2|two) weeks", o or "", re.I): return i
    return None

def decide(job, f):
    """What to do with one field, from the rules (no page access).
    act: text / date / pick (k) / picks (ks) / check / skip (left empty on purpose) / keep (its current value) /
    leave (the applicant's: why) / none (no rule)."""
    label, kind, opts, cur = f.get("label") or "", f["kind"], f.get("opts") or [], f.get("val") or ""
    low = label.lower().strip()
    generic = bool(GENERIC_LABEL.fullmatch(re.sub(r"[:?.]\s*$", "", low))) or not low
    q = ((f.get("head") or "") + " - " + label).strip(" -") if generic and f.get("head") else label
    gtxt = q + ((" " + (f.get("ctx") or "")[-900:]) if (generic or (ACK_LABEL.search(low) and len(low) < 90)) else "")
    if kind == "readonly": return {"act": "keep"} if cur else {"act": "skip"}
    # ---- the applicant's own (never the filler's): human checks, AI-use certifications, the employer's business relations
    if HUMAN_Q.search(q):
        return {"act": "leave", "why": "human-verification question: never answered by the bot (answer it by hand)"}
    if (AI_CERT.search(gtxt) and not AI_CONSENT.search(gtxt)) or AI_CERT_STRONG.search(gtxt):
        return {"act": "leave", "why": "AI-use / 'I completed this application myself' certification: always the applicant's"}
    if re.search(G["_Q_ARB"], gtxt, re.I):   # 2027-01-01: never accepted for the applicant
        return {"act": "leave", "why": "arbitration or a waiver of legal rights: the applicant's own decision"}
    if re.search(G["_Q_COMMIT"], gtxt, re.I):
        return {"act": "leave", "why": "a commitment only the applicant can make (NDA, repayment, minimum stay, biometric data, likeness, monitoring)"}
    if kind not in ("text", "textarea") and re.search(G["_Q_ESIGN"], gtxt, re.I):   # 2027-01-01: a box / choice the form itself calls a signature
        return {"act": "leave", "why": "the form calls this a signature: the applicant's own (never ticked by the bot)"}
    # 2026-11-09: e-signatures (a signature field, or a name typed under a certification / agreement) are the applicant's own legal act
    _sctx = (f.get("head") or "") + " " + (f.get("ctx") or "")[-600:]
    if kind not in ("checkbox", "radio", "select") and (re.fullmatch(r"(e-?|electronic |digital )?signature|signed name|type your (full )?name.*|(applicant'?s? )?initials|your initials|initial here", low)
            or "signature" in (f.get("name") or "").lower()
            or (re.fullmatch(r"(full |legal |your |your full |full legal |legal full )?name", low) and re.search(r"signature|e-?sign|certif|attest|by typing", _sctx, re.I))):
        return {"act": "leave", "why": "e-signature: the applicant's own signature (never typed by the bot)"}
    # Breezy's 'verification_code' question: a 4-digit code e-mailed to the applicant (never guessed, never read from mail)
    if f.get("vcode"):
        return {"act": "leave", "why": "a verification code e-mailed to the applicant: entered by hand"}
    # ---- a per-item "answers" override from the queue file ({"label substring": answer}): the applicant's own answer
    # (never used for the human checks, AI-use certifications and e-signatures above)
    ov = next((v for k, v in (job.item.get("answers") or {}).items() if k and k.lower() in q.lower()), None)
    if ov is None and kind not in ("checkbox", "radio", "select", "mselect") and re.search(G["_Q_OTHERS"], q, re.I):   # a reference, a manager, an emergency contact: until 2026-12-31 the applicant's own number went in
        return {"act": "leave", "why": "contact details of another person: not on file"} if f.get("req") else {"act": "skip"}
    if ov is None and EMPLOYER_REL.search(q):
        return {"act": "leave", "why": "about your current work's business with the hiring company: only you know it (an \"answers\" override can give it)"}
    if ov is not None:
        ovl = [ov] if isinstance(ov, str) else [str(x) for x in ov]
        if kind in ("text", "textarea", "tel", "number"): return {"act": "text", "val": ovl[0], "src": "override"}
        if kind in ("date", "textdate"): return {"act": "date", "val": ovl[0], "src": "override"}
        if kind in ("select", "radio") or (kind == "checkbox" and f.get("multi")):
            k = rank(opts, ovl, q)
            return {"act": "pick", "k": k, "src": "override"} if k is not None else {"act": "none", "why": "override matched no option"}
        if kind == "checkbox": return {"act": "check", "src": "override"} if re.match(r"\s*(yes|true|checked?|i agree|agree|i acknowledge)", ovl[0], re.I) else {"act": "skip"}
    # brief 2026-12-23: self-ratings are the applicant's own (an "answers" override above can give one)
    if SELF_RATING.search(q):
        return {"act": "leave", "why": "self-rating: the applicant's own assessment (never answered by the bot)"}
    # ---- contact, address
    cv = contact_value(f)
    if cv is not None and kind not in ("checkbox", "radio"):
        if cv == "": return {"act": "skip"}
        if kind in ("select", "mselect"):
            l2 = re.sub(r"\s*:\s*$", "", low)
            prefs = ["United States", "United States of America", "USA", "US"] if l2.startswith("country") else ["California", "CA"] if re.match(r"state|province|region", l2) else [cv]
            k = rank(opts, prefs, label)
            return {"act": "pick", "k": k} if k is not None else {"act": "none", "why": f"no option for {cv!r}"}
        if kind in ("date", "textdate"): return {"act": "none"}
        return {"act": "text", "val": cv}
    if kind == "tel" or re.search(r"\b(cell|mobile|phone|telephone)\b", low) and kind in ("text", "number"):
        if re.search(r"\b(home|work|office|other|alternate|secondary|fax|business)\b", low) and not f.get("req"): return {"act": "skip"}
        return {"act": "text", "val": re.sub(r"\D", "", P["phone"])[-10:]}
    # ---- EEO / voluntary self-identification (race: the decline option when there is one, as the Jobvite / Oracle fillers)
    if kind in ("radio", "select") and RACE_Q.search(q) and not re.search(r"hispanic or latino\??$", low):
        decl = [i for i, t in enumerate(opts) if DECLINE_OPT.search(t)]
        if decl: return {"act": "pick", "k": decl[0]}
    if kind == "checkbox" and f.get("multi") and RACE_Q.search(q):
        decl = [i for i, t in enumerate(opts) if DECLINE_OPT.search(t)]
        if decl: return {"act": "picks", "ks": decl[:1]}
        if not f.get("req"): return {"act": "skip", "note": "(declined: left blank)"}
    if kind == "checkbox" and not f.get("multi") and re.search(r"hispanic", " ".join(opts), re.I) and re.search(r"ethnic|hispanic", low + " " + (f.get("head") or "").lower()):
        return {"act": "skip", "note": "(not Hispanic or Latino: left blank)"}   # a lone 'Hispanic or Latino' box: unticked is the true answer
    # ---- single checkbox (e.g. an 'I agree' box): an acknowledgement is ticked; a disclosure or opt-in never is
    if kind == "checkbox" and not f.get("multi"):
        t = opts[0] if opts else label
        if MARKETING.search(t) and not f.get("req"): return {"act": "skip"}
        if DISC.search(t): return {"act": "none"} if f.get("req") else {"act": "skip"}
        if ACK.search(t) or ACK.search(label) or AI_CONSENT.search(t): return {"act": "check"}
        if not f.get("req"): return {"act": "skip"}
        prefs = choice_for(t)
        if prefs and re.match(r"\s*(yes|i agree|agree|i acknowledge|i consent|accept)", str(prefs[0]), re.I): return {"act": "check"}
        return {"act": "none"}
    # ---- an optional 'If ...' follow-up ('If yes, ...', 'If a reasonable accommodation is requested, ...') stays empty
    if not f.get("req") and (re.match(r"\s*if\b", low) or IF_FOLLOWUP.search(low)): return {"act": "skip"}
    # ---- choice questions (select / radio / checkbox group)
    if kind in ("select", "radio", "checkbox", "mselect"):
        if SOURCE_Q.search(q) and not any(re.match(r"\s*(yes|no)\b", o, re.I) for o in opts):
            k = hear_index(opts, q)
            return {"act": "pick", "k": k} if k is not None else {"act": "none", "why": "no LinkedIn / job-board / internet option"}
        if (kind in ("checkbox", "mselect") and (f.get("multi") or kind == "mselect")) or (kind == "select" and f.get("multi")):   # 2026-12-31: 'select all that apply': every option that is true for the applicant (tools/apply.py tick_set)
            ks = G["tick_set"](q, opts)
            if ks is not None: return {"act": "picks", "ks": ks} if ks else {"act": "none", "why": "select all that apply: none of the options is on file"}
        if RESIDE_IF_Q.search(q):   # 'If you live in Illinois, is your address in Chicago?': the applicant lives in Santa Clara, CA
            k = next((i for i, o in enumerate(opts) if NA_OPT.search(o)), None)
            if k is not None: return {"act": "pick", "k": k}
        prefs = choice_for(label, q) or (choice_for(q, q) if q != label else None)
        ack = [o for o in opts if ACK_OPT.search(o) and not NEG_OPT.search(o)]
        if ACK_ASK.search(q) and len(ack) == 1 and not DISC.search(q): prefs = ack
        elif SALARY_SHARE.search(q) and any(re.fullmatch(r"\s*yes\s*", o, re.I) for o in opts): prefs = ["Yes", "yes"]
        if OTHER_PERSON_Q.search(q):
            decl = [o for o in opts if re.search(r"wish|decline|prefer not|not to (say|answer|disclose)|choose not|don.t know|do not know|unknown", o, re.I)]
            if not decl: return {"act": "leave", "why": "about another person: only you can answer it"}
            prefs = decl[:1]
        if GITHUB_Q.search(q) and any(re.fullmatch(r"\s*yes\s*", o, re.I) for o in opts):
            prefs = ["Yes"] if re.search(r"github\.com/\S+", resume_text(job.resume)) else None   # read from the resume file itself
            if prefs: job.note("derived", f"{label[:80]}: the resume ({os.path.basename(job.resume)}) has a GitHub link")
        if prefs == ["__ASK__"]: return {"act": "leave", "why": "the rules leave this to you"}
        if prefs is None:
            t = text_for(label, q)   # a Yes/No rule written for free text ('No', 'Yes. I am a US citizen ...') also answers the choice
            if t and re.match(r"\s*(yes|no)\b", t, re.I):
                prefs = [re.match(r"\s*(yes|no)\b", t, re.I).group(1).capitalize()]
        if not prefs and ack and ACK_TOPIC.search(gtxt) and not DISC.search(q) and len(ack) == 1:
            prefs = ack; job.note("consent_fallback", label[:120])
        if not prefs and CONSENT_Q.search(q) and not DISC.search(q) and not MARKETING.search(q):
            prefs = ["Yes", "I agree", "I consent", "I acknowledge", "Agree", "Accept", "I accept"]; job.note("consent_fallback", label[:120])
        if not prefs and PREF_LOC_Q.search(q) and kind in ("select", "radio"):
            k = pref_loc_index(opts, job.report.get("location"))
            if k is not None:
                job.note("derived", f"{label[:80]}: {opts[k]!r} (the location gate: {job.report.get('location')})")
                return {"act": "pick", "k": k}
        if not prefs: return {"act": "keep"} if cur else {"act": "none"}
        p0 = prefs[0] if isinstance(prefs[0], str) else ""
        if VISA_STATUS_Q.search(q) and re.match(r"\s*yes", p0, re.I):
            return {"act": "leave", "why": f"rule conflict: the rule says {p0!r} to a visa-status question"}
        if COMMUTE_Q.search(q) and re.match(r"\s*no\b", p0, re.I):
            return {"act": "leave", "why": f"rule conflict: the rule says {p0!r} to a commuting-distance question"}
        if FIVE_DAYS_Q.search(q) and re.match(r"\s*yes", p0, re.I):
            # 'on-site daily (5 days/week) or hybrid (3 days/week)?': the hybrid option only (the location gate has passed
            # this role, and a hybrid schedule is within the rule); a plain 5-day question stays with the applicant
            hy = [i for i, o in enumerate(opts) if re.search(r"hybrid", o, re.I) and not NEG_OPT.search(o) and not FIVE_DAYS_Q.search(o) and not re.search(r"daily|5 days|five days", o, re.I)]
            if len(hy) == 1:
                job.note("derived", f"{label[:80]}: the hybrid option only (never 5 days a week in the office)")
                return {"act": "picks", "ks": hy} if kind in ("checkbox", "mselect") and (f.get("multi") or kind == "mselect") else {"act": "pick", "k": hy[0]}
            return {"act": "leave", "why": "rule conflict: 5 days a week in the office (the location rule says never)"}
        if kind in ("checkbox", "mselect") and (f.get("multi") or kind == "mselect"):
            ks = []
            for p in prefs:
                k = rank(opts, [p], q)
                if k is not None and k not in ks:
                    ks.append(k)
                    if not re.search(r"select all|check all|all that apply", q, re.I): break
            return {"act": "picks", "ks": ks} if ks else {"act": "none", "rule": [str(x) for x in prefs[:6]]}
        k = rank(opts, prefs, q)
        if k is None and re.search(r"how many years|years of (\w+ )?experience", q, re.I):   # the bucket that holds the rules' number
            t = text_for(label, q) or ""
            m = re.match(r"\s*(\d+)", t) or re.match(r"\s*(\d+)", p0)
            if m:
                k = years_index(opts, int(m.group(1)))
                if k is not None: job.note("derived", f"{label[:80]}: {m.group(1)} years (rules) -> {opts[k]!r}")
        if k is None and NOTICE_Q.search(q) and re.match(r"\s*(immediate|asap|as soon|right away|2 weeks|two weeks|within)", p0, re.I):
            k = notice_index(opts)
            if k is not None: job.note("derived", f"{label[:80]}: 'immediately, within 2 weeks at most' -> {opts[k]!r}")
        if k is None and len(ack) == 1 and ACK_TOPIC.search(gtxt) and not DISC.search(q) and re.match(r"\s*(yes|i agree|agree|i consent|i acknowledge|accept|i understand|opt in)", p0, re.I):
            k = opts.index(ack[0]); job.note("consent_fallback", label[:120])
        if k is not None and EDU_LEVEL_Q.search(q) and BACHELOR_ARTS.search(opts[k]):
            deg = text_for("Degree") or ""
            alt = next((i for i, o in enumerate(opts) if BACHELOR_SCI.search(o) and not BACHELOR_ARTS.search(o)), None)
            if alt is not None and re.search(r"engineering|science|technology", deg, re.I):
                job.note("derived", f"{label[:80]}: the degree on record is a science / engineering bachelor's, not an arts degree -> {opts[alt]!r}")
                k = alt
        if k is None and PREF_LOC_Q.search(q) and kind in ("select", "radio"):
            k = pref_loc_index(opts, job.report.get("location"))
            if k is not None: job.note("derived", f"{label[:80]}: {opts[k]!r} (the location gate: {job.report.get('location')})")
        if k is None: return {"act": "none", "rule": [str(x) for x in prefs[:6]]}
        return {"act": "pick", "k": k}
    # ---- dates
    if kind in ("date", "textdate"):
        if TODAY_Q.search(low): return {"act": "date", "val": today_local().isoformat()}
        if START_DATE_Q.search(low):   # apply.py: 'Immediately (available to start right away)'; a few days out keeps the date valid (as apply_workday.py)
            job.note("derived", f"{label[:80]}: available immediately -> today + 3 days")
            return {"act": "date", "val": (today_local() + datetime.timedelta(days=3)).isoformat()}
        return {"act": "keep"} if cur else {"act": "none"}
    # ---- free text
    if kind in ("text", "textarea", "number"):
        numeric = kind == "number" or bool(re.search(r"numeric|number only|numbers only|digits only|whole number", q, re.I))
        if kind == "textarea" and re.fullmatch(r"cover letter", low) and job.item.get("cover_letter") and P.get("cover_letter") and os.path.exists(P["cover_letter"]):
            t = resume_text(P["cover_letter"])   # the applicant's own cover letter (queue item "cover_letter": true), pasted as text
            if t: return {"act": "text", "val": t, "src": "cover letter PDF"}
        v = text_for(label, q) or (text_for(q, q) if q != label else None)
        if v == "__ASK__": return {"act": "keep"} if cur else ({"act": "leave", "why": "the rules leave this to you"} if f.get("req") else {"act": "skip"})   # the marker itself is never an answer (2026-12-31)
        if isinstance(v, str) and "\x00" in v:   # apply.py's 'why us' sentinel: a company-specific essay the bot never writes
            return {"act": "leave", "why": "an essay / 'why this company' question: the applicant's own words (never written by the bot)"} if f.get("req") else {"act": "skip"}
        if v is None:
            c = choice_for(label, q) or (choice_for(q, q) if q != label else None)
            if c and c != ["__ASK__"] and isinstance(c[0], str) and re.fullmatch(r"(yes|no|none|n/a)", c[0].strip(), re.I): v = c[0]
        if v is None and f.get("req") and not cur:
            v = tech_answer(label)
            if v: job.note("tech_fallback", label[:120])
        if v and numeric:
            if re.search(r"salary|compensation|pay|remuneration|\bbase\b|\bote\b", q, re.I) and SALARY_NUM: v = SALARY_NUM
            else:
                m = re.search(r"\d[\d,]*(\.\d+)?", v); v = m.group(0).replace(",", "") if m else None
        if not v: return {"act": "keep"} if cur else {"act": "none"}
        if kind != "textarea": v = re.sub(r"\s*\n+\s*", " ", v)   # a newline in an input could submit the form
        return {"act": "text", "val": v}
    return {"act": "keep"} if cur else {"act": "none"}

async def fill_text(page, loc, val):
    """fill() only (never typing, never Enter: Enter in an input could send the form)."""
    if re.search(r"__[A-Z]{3,}__", str(val)): return False   # an internal token of the rules is never typed into a form (2026-12-31)
    try:
        await loc.scroll_into_view_if_needed(timeout=3000)
        await loc.fill("")
        await loc.fill(val)
        await loc.evaluate("(e)=>{e.dispatchEvent(new Event('change',{bubbles:true})); e.blur();}")
        await page.wait_for_timeout(120)
        return (await loc.input_value()).strip() != ""
    except Exception:
        return False

async def click_group(page, inputs, k, want=True):
    """Tick option k of a radio / checkbox group (the input, else its label, else a DOM click)."""
    inp = inputs.nth(k)
    try:
        if await inp.is_checked() == want: return True
        try:
            await inp.scroll_into_view_if_needed(timeout=2000)
            await (inp.check(timeout=3000) if want else inp.uncheck(timeout=3000))
        except Exception:
            iid = await inp.get_attribute("id")
            lab = page.locator(f'label[for="{iid}"]').first if iid else inp.locator("xpath=ancestor::label[1]")
            try:
                if await lab.count(): await lab.click(timeout=3000)
            except Exception: pass
        await page.wait_for_timeout(200)
        if await inp.is_checked() != want:
            await inp.evaluate("(e)=>e.click()"); await page.wait_for_timeout(200)
        return await inp.is_checked() == want
    except Exception:
        return False

async def apply_decision(page, job, f, d):
    """Carry out a decision on the page; returns the value shown afterwards, '' (left empty on purpose) or None."""
    els = page.locator(CTRL(f["i"]))
    kind, cur, opts = f["kind"], f.get("val") or "", f.get("opts") or []
    act = d["act"]
    if act == "keep": return cur or None
    if act == "skip": return d.get("note", "")
    if act in ("leave", "none"): return cur if (cur and act == "none" and f.get("kind") != "checkbox") else None
    if act in ("text", "date"):
        v = d["val"]
        if cur and norm(cur) == norm(v): return cur
        return v if await fill_text(page, els.first, v) else None
    if act == "pick":
        k = d["k"]
        if kind in ("select", "mselect"):
            sel = els.first
            if cur and norm(cur) == norm(opts[k]): return cur
            try:
                await sel.scroll_into_view_if_needed(timeout=3000)
                await sel.select_option(index=f["oidx"][k]); await page.wait_for_timeout(250)
                got = await sel.evaluate("(s)=>s.selectedIndex>=0?s.options[s.selectedIndex].text.replace(/\\s+/g,' ').trim():''")
                return got if norm(got) == norm(opts[k]) else None
            except Exception:
                return None
        if kind in ("radio", "checkbox"): return opts[k] if await click_group(page, els, k, True) else None
    if act == "picks":
        got = []
        for k in d["ks"]:
            if kind == "mselect":
                try: await els.first.select_option(index=[f["oidx"][x] for x in d["ks"]]); got = [opts[x] for x in d["ks"]]; break
                except Exception: return None
            if await click_group(page, els, k, True): got.append(opts[k])
        return "; ".join(got) or None
    if act == "check":
        return ("checked: " + (opts[0] if opts else f.get("label", ""))[:80]) if await click_group(page, els, 0, True) else None
    return None

async def fields(page):
    try: return await page.evaluate(FIELDS_JS)
    except Exception: return []

async def fill_form(page, job):
    """Answer every visible field; answers can reveal follow-up questions, so re-read until nothing new appears. Returns
    the fields still required and empty."""
    tried = set()
    def fkey(fs):   # (label, heading, kind, n-th such field): indices shift when a follow-up field appears
        seen, out = {}, []
        for f in fs:
            k = (f["label"], f.get("head"), f["kind"]); seen[k] = seen.get(k, 0) + 1
            out.append((f, k + (seen[k],)))
        return out
    for _ in range(4):
        fs = fkey([f for f in await fields(page) if f["kind"] in FIELD_KINDS])
        todo = [(f, k) for f, k in fs if k not in tried]
        if not todo: break
        for f, k in todo:
            tried.add(k)
            key = (f["label"] or f.get("head") or "?")
            try:
                d = decide(job, f)
                if d["act"] == "leave":
                    job.why[key[:300]] = d["why"]; job.note("left_for_applicant", key[:200])
                    if f.get("val"):   # a value already on the form (resume parser): never vouched for by the filler
                        job.miss(f, why=d["why"] + f"; the form already shows {f['val'][:60]!r}: check it")
                elif d["act"] == "none" and d.get("rule"):
                    job.report.setdefault("no_matching_option", []).append({"label": key[:150], "rule": d["rule"]})
                elif d["act"] == "none" and d.get("why"):
                    job.why[key[:300]] = d["why"]
                if d.get("src") == "override": job.note("overrides_used", key[:120])
                v = await apply_decision(page, job, f, d)
                if v: job.ans(key, v)
                elif d["act"] in ("text", "date", "pick", "picks", "check"):
                    job.report["errors"].append(f"could not set {key[:70]!r} ({d['act']})")
            except Exception as e:
                job.report["errors"].append(f"{key[:60]}: {type(e).__name__}: {str(e)[:80]}")
        await page.wait_for_timeout(600)
    missing = []
    for f in await fields(page):
        if f["kind"] in FIELD_KINDS and f.get("req") and not f.get("val") and f["kind"] != "readonly":
            missing.append(f)
        elif f["kind"] in ("video", "file", "reference") and f.get("req"):
            missing.append(dict(f, why={"video": "a recorded video answer: the applicant's own", "file": "a file upload question: attach it by hand",
                                       "reference": "references (names and contacts): the applicant's own"}[f["kind"]]))
        elif f["kind"] == "subform" and f.get("req") and not f.get("val"):
            missing.append(dict(f, why="a Work History / Education entry field (Breezy's sub-form): fill it by hand"))
    return missing

SECTION_JS = "()=>{const e=[...document.querySelectorAll('[data-section]')].find(x=>x.getClientRects().length&&!x.closest('.ng-hide')); return e?e.getAttribute('data-section'):''}"
async def next_section(page, job):
    """2026-12-31: some Breezy forms come in steps (contact details, the employer's own questions, equal-opportunity page, privacy notice, submission) with Back / Continue buttons.
    Press Continue once; True when another step is on the page, False when there is no further step or the form refuses to go on (its error lines go into the report)."""
    btn = page.locator('button[ng-click="nextSection()"]:visible').first
    if not await btn.count(): return False
    was = await page.evaluate(SECTION_JS)
    await btn.click(timeout=5000)
    for _ in range(30):
        await page.wait_for_timeout(300)
        now = await page.evaluate(SECTION_JS)
        if now and now != was:
            job.report.setdefault("steps", []).append(now); await page.wait_for_timeout(700); return True
        if await challenge(page): break
    job.report["errors"] += [e[:200] for e in (await page.evaluate(FORM_ERRORS_JS))[:6]] or [f"Continue did not leave the step {was!r}"]
    job.miss({"label": f"step {was!r} (Continue did not go on)", "kind": "step"})
    return False

async def upload_resume(page, job):
    """'Upload Resume' -> the file chooser; Breezy uploads the file (POST app.breezy.hr/api/portal/<company>/upload: storage
    only, no application) and may parse it into Experience Summary / Work History / Education."""
    path = job.resume; name = os.path.basename(path)
    inp = page.locator("input#main-attachment, form[name='form'] input[type=file][name=cResume]").first
    if not await inp.count():
        job.miss({"label": "Resume upload (no resume input found)", "kind": "file"}); return False
    state = await page.evaluate(RESUME_STATE_JS)
    if state.startswith("attached"):
        job.ans("Resume", "(already attached)"); return True
    ok = False
    btn = page.locator(".apply-buttons a.resume, form a.button.resume").first
    try:
        if await btn.count():
            await btn.scroll_into_view_if_needed(timeout=3000)
            async with page.expect_file_chooser(timeout=8000) as fc:
                await btn.click(timeout=4000)
            await (await fc.value).set_files(path); ok = True
    except Exception as e:
        job.report["errors"].append(f"resume file chooser: {type(e).__name__}")
    if not ok:
        try: await inp.set_input_files(path); ok = True
        except Exception as e: job.report["errors"].append(f"resume input: {type(e).__name__}")
    if ok:
        for _ in range(60):
            await page.wait_for_timeout(1000)
            state = await page.evaluate(RESUME_STATE_JS)
            if state.startswith("attached") or state.startswith("error"): break
    job.report["resume_state"] = state[:120]
    if state.startswith("attached"):
        job.ans("Resume", name)
        await page.wait_for_timeout(3000)   # the parse (GET /resume/parse) may prefill summary / work history / education
        for _ in range(12):   # it can take longer than that: wait until the number of entries stands still
            a = await page.locator("li.experience").count(); await page.wait_for_timeout(1000)
            if a and a == await page.locator("li.experience").count(): break
        try: await tidy_experience(page, job)
        except Exception as e: job.report["errors"].append(f"work history not tidied: {type(e).__name__}")
        return True
    up = job.report.get("resume_upload_http")
    job.miss({"label": "Resume upload (not confirmed on the page" + (f"; the upload answered HTTP {up}" if up else "") + ")", "kind": "file"})
    return False

# 2026-12-30: Breezy's resume parser turns every job of the resume into an entry and guesses the dates (it gave the last
# company an end date that is wrong). Applicant 2026-12-22: "Fill up all the questions like Employment info filling only
# hyperion AI". So one work entry is kept and written out exactly, the others are deleted, and one school entry stays.
WORK_ENTRY = {"company_name": "Hyperion AI", "title": "CTO & Technical Co-Founder", "date_start": "2023-01-01", "date_end": "2026-06-30"}
SCHOOL_ENTRY = {"school_name": "University of Madras", "field_of_study": "Computer Science and Engineering", "date_start": "1991-08-01", "date_end": "1995-05-31"}
async def tidy_experience(page, job):
    """keep one Work History entry (Hyperion AI, exact dates) and one Education entry; delete what the parser made up"""
    out = {}
    for name, model, want, keep_rx in (("Work History", "candidatePosition", WORK_ENTRY, r"hyperion"), ("Education", "candidateSchool", SCHOOL_ENTRY, r"madras")):
        li = page.locator(f'li.experience:has([ng-model="{model}.{next(iter(want))}"])')
        n = await li.count()
        if not n: continue
        names = [await li.nth(i).locator(f'[ng-model="{model}.{next(iter(want))}"]').input_value() for i in range(n)]
        keep = next((i for i, v in enumerate(names) if re.search(keep_rx, v, re.I)), 0)
        same = bool(re.search(keep_rx, names[keep], re.I))
        for i in range(n - 1, -1, -1):
            if i == keep: continue
            await li.nth(i).locator("a.del-pos").click(timeout=4000)
            for _ in range(20):
                if await li.count() < n: break
                await page.wait_for_timeout(100)
            n = await li.count()
        one = li.first
        for k, v in want.items():
            await one.locator(f'[ng-model="{model}.{k}"]').fill(v, timeout=4000)
        if not same: await one.locator(f'[ng-model="{model}.summary"]').fill("", timeout=4000)   # another company's text
        got = {k: await one.locator(f'[ng-model="{model}.{k}"]').input_value() for k in want}
        out[name] = {"entries": await li.count(), "parsed": len(names), **got}
        if await li.count() != 1 or got != want: job.report["errors"].append(f"{name}: the entries could not be tidied")
    job.report["experience_tidied"] = out

async def dump(page, job, tag):
    if not os.environ.get("BZ_DUMP"): return
    try:
        await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_{tag}.png", full_page=True)
        open(f"{OUT}/{job.tag}_{ATS}_{tag}.html", "w").write((await page.content()).replace(P["email"], "<EMAIL>"))
    except Exception: pass

FORM_ERRORS_JS = r"""()=>{const c=s=>(s||'').replace(/\s+/g,' ').trim(); const out=[];
 const vis=e=>!!(e.offsetParent||e.getClientRects().length)&&!e.closest('.ng-hide');
 for(const e of document.querySelectorAll('form[name="form"] .error-container .error, form[name="form"] .error')){ if(vis(e)&&c(e.innerText)) out.push(c(e.innerText).slice(0,160)); }
 for(const e of document.querySelectorAll('.alert, .alert-danger, .error-message, .form-error')){ if(vis(e)&&c(e.innerText)) out.push(c(e.innerText).slice(0,200)); }
 return [...new Set(out)].slice(0,10);}"""

async def at_end(page, job):
    """The form is filled: the dry run ends with a screenshot; --submit sends it (never past a captcha) and waits for the
    site's own confirmation."""
    shot = f"{OUT}/{job.tag}_{ATS}_dry.png"
    try: await page.screenshot(path=shot, full_page=True); job.report["screenshot"] = shot
    except Exception: pass
    await dump(page, job, "end")
    if "Resume" not in job.report["answers"] and not any("Resume" in u["label"] for u in job.report["unanswered"]):
        job.miss({"label": "Resume upload (no resume was attached)", "kind": "file"})   # never sent without the resume
    hits = await challenge(page)
    if hits: job.report["captcha_seen"] = True; job.report["captcha"] = hits
    if job.report["unanswered"]:
        job.report["result"] = ("DRY RUN: " if not SUBMIT else "NOT SUBMITTED: ") + f"{len(job.report['unanswered'])} required field(s) unanswered" + (f" (and a captcha on the form: {hits[0]})" if hits else "")
        return
    if hits:   # never ticked, solved or bypassed
        job.report["result"] = "NOT SUBMITTED: captcha"; return
    btn = page.locator('form[name="form"] button[type="submit"]').first
    if not await btn.count():   # 2026-12-28: Breezy's older (Angular) page template uses <button type="button" ng-click="apply()"> (Insightful)
        btn = page.locator('button[ng-click="apply()"]:visible').filter(has_text=re.compile(r"submit application", re.I)).first
    if not await btn.count():
        job.report["result"] = ("DRY RUN: " if not SUBMIT else "NOT SUBMITTED: ") + "no 'Submit Application' button found"; return
    if not SUBMIT:
        job.report["result"] = "DRY RUN: ready"; return
    CONFIRM = re.compile(r"application submitted|your application has been submitted|thank you for (applying|your (job )?application|your interest|submitting)|thanks for applying|"
                         r"application (was |has been )?(successfully )?(submitted|received|sent)|we('ve| have) received your application|successfully (applied|submitted)", re.I)
    FAIL = re.compile(r"already applied|something unexpected happened|still uploading|no longer accepting|position closed|position (is )?unavailable", re.I)
    job.report["submit_clicked"] = True
    before = page.url
    await btn.click(timeout=5000)
    for _ in range(60):
        await page.wait_for_timeout(1000)
        hits = await challenge(page)
        if hits:   # never solved, clicked or bypassed
            job.report["captcha_seen"] = True; job.report["captcha"] = hits
            await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_captcha.png", full_page=True)
            job.report["result"] = "NOT SUBMITTED: captcha"; return
        if refusal_stop(job): return
        body = await text(page)
        form_left = not await page.locator('form[name="form"]').count()
        if re.search(r"/submitted/?$", urlparse(page.url).path) or (CONFIRM.search(body) and form_left):
            job.report["submitted"] = True; job.report["result"] = re.sub(r"\s+", " ", body)[:300]; job.report["confirmation_url"] = page.url
            await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_submitted.png", full_page=True); return
        errs = (await page.evaluate(FORM_ERRORS_JS)) if not form_left else []
        busy = await page.locator('form[name="form"] button[type="submit"].submitting, form[name="form"] button[type="submit"][disabled], button[ng-click="apply()"].submitting, button[ng-click="apply()"][disabled]').count()
        if (errs or FAIL.search(body)) and page.url == before and not busy:
            job.report["errors"] += [e[:200] for e in errs[:8]] or [FAIL.search(body).group(0)]
            break
    await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_after_submit.png", full_page=True)
    job.report["result"] = "NOT SUBMITTED: no confirmation after Submit Application (it was clicked: check the site before any retry)"

def bz_urls(url):
    """(posting page, apply page) from a Breezy posting / apply URL (None, None: not Breezy)."""
    m = re.match(r"https?://([a-z0-9-]+)\.breezy\.hr/p/([A-Za-z0-9]+(?:-[^/?#]*)?)", url or "", re.I)
    if not m: return None, None
    base = f"https://{m.group(1).lower()}.breezy.hr/p/{m.group(2)}"
    return base, base + "/apply"

# the only POST a dry run lets through: the resume upload (stores the file, creates no application)
UPLOAD_OK = re.compile(r"^https://app\.breezy\.hr/api/portal/[^/?#]+/upload(/file)?/?(\?.*)?$")
# what would send or record an application: POST app.breezy.hr/api/apply/<id>, the fragment / referral / recruiter /
# questionnaire / consent submits (the dry run aborts every other non-GET too; these are reported as submit attempts)
SUBMIT_PAT = re.compile(r"/api/(apply|portal/fragment|referral|recruiter/form|portal/questionnaire|portal/consent)(/|$)")

async def run_one(br, item):
    job = Job(item); rp = f"{OUT}/{job.tag}_{ATS}_report.json"
    G["JOB_CHOICE_RULES"] = [(COMMUTE_Q.pattern, ["Yes", "yes"] if BAY_RE.search(str(item.get("where") or "") + " " + str(item.get("loc") or "")) else ["No", "no"])]
    G["JOB_TEXT_RULES"] = []
    G["JOB_CO"] = item.get("company") or ""; G["JOB_WHY"] = item.get("why") or ""   # the employer's own name is no topic; a "why" text written for this posting
    G["set_place"](item.get("where"), item.get("loc"))   # "I live nearby" only for the Bay Area, "I would relocate" only for New York
    G["set_pay"](item.get("pay_max"), item.get("pay"), item.get("loc"))   # pay answers stay inside the posted range (2026-12-31)
    if prior_company_apps:
        try: _pc, _pt, prior = prior_rules(job.tag, item.get("company"), item.get("title"))   # earlier applications: from the applications log and this machine's reports
        except Exception: _pc, _pt, prior = [], [], []
        G["JOB_CHOICE_RULES"] = list(_pc) + G["JOB_CHOICE_RULES"]; G["JOB_TEXT_RULES"] = list(_pt)
        if prior: job.report["prior_company_apps"] = prior[:5]
    ctx = page = None
    blocked = []
    try:
        if NEVER_APPLY.search(job.tag + " " + item.get("company", "") + " " + job.url):
            job.report["result"] = "NOT SUBMITTED: do-not-apply company"; return job.report
        if JUNIOR_LEVEL.search(item.get("title", "") or ""):
            job.report["result"] = "NOT SUBMITTED: explicit junior level in the title (I-IV / L1-L4)"; return job.report
        _lb = location_block(item.get("company", ""), job.url, item.get("loc", ""), item.get("where", ""), item.get("title", ""))
        if _lb:
            job.report["result"] = "NOT SUBMITTED: location (" + _lb + ")"; return job.report
        verdict, why = location_gate(item)
        job.report["location"] = why
        if verdict == "out":
            job.report["result"] = f"NOT SUBMITTED: location ({why})"; return job.report
        posting, apply = bz_urls(job.url)
        if not posting:
            job.report["result"] = "ERROR: not a Breezy posting URL (expected https://<company>.breezy.hr/p/<id>-<slug>)"; return job.report
        host = urlparse(posting).hostname
        for h in (host, "app.breezy.hr"):
            r = refused_here(h)
            if r:
                job.report["result"] = f"NOT SUBMITTED: Breezy refused earlier in this run ({r}); not opened"; return job.report
            pz = paused(h)
            if pz:
                job.report["result"] = f"NOT SUBMITTED: {pz[0]} paused in blocks.json until {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(float(pz[1]['until'])))}"; return job.report
        for u in (posting, apply):
            ok, why = robots_ok(u)
            if not ok:
                job.report["result"] = f"NOT SUBMITTED: {why}"; return job.report
        ctx = await br.new_context(user_agent=UA, viewport={"width": 1280, "height": 1800}, locale="en-US", timezone_id="America/Los_Angeles")
        page = await ctx.new_page()
        watch_refusals(page, job)
        def _upload_seen(resp):
            try:
                if UPLOAD_OK.match(resp.url) and resp.request.method == "POST": job.report["resume_upload_http"] = resp.status
            except Exception: pass
        page.on("response", _upload_seen)
        async def _guard(route):
            """Hard guard. Always: the posting's Google Maps embed is not loaded. Dry run: nothing but GET / HEAD / OPTIONS
            leaves the page except the resume upload - the application (POST app.breezy.hr/api/apply/<id>), the fragment /
            referral / questionnaire submits, any POST navigation and every beacon are aborted, whatever happens on the page."""
            req = route.request
            h = urlparse(req.url).hostname or ""
            if re.search(r"(^|\.)google\.com$", h) and "/maps/" in req.url: return await route.abort()
            if not SUBMIT and req.method not in ("GET", "HEAD", "OPTIONS"):
                if req.method == "POST" and UPLOAD_OK.match(req.url): return await route.fallback()
                blocked.append((req.method, req.url[:120], bool(SUBMIT_PAT.search(urlparse(req.url).path) or req.is_navigation_request())))
                return await route.abort()
            return await route.fallback()
        await page.route("**/*", _guard)
        # ---- page 1: the posting (open / closed, location line, description)
        resp = await goto(page, job, posting); await page.wait_for_timeout(2500)
        if refusal_stop(job): return job.report
        await dismiss_cookies(page)
        info = await page.evaluate(PAGE_INFO_JS)
        job.report["page_location"] = {k: info.get(k) for k in ("title", "location", "type", "department", "ld_type", "ld_country", "ld_address", "employment", "date_posted", "valid_through")}
        if (resp is not None and resp.status == 404) or "/p/" not in page.url or info.get("closed") or not info.get("apply_link"):
            job.report["result"] = "NOT SUBMITTED: job closed" + (" (Position Closed)" if info.get("closed") else " (no 'Apply To Position' link)"); job.report["redirect"] = page.url
            return job.report
        verdict, why = gate_with_page(item, info)
        job.report["location"] = why
        if verdict != "ok":
            job.report["result"] = f"NOT SUBMITTED: location ({why})"; return job.report
        # ---- page 2: the application form
        resp = await goto(page, job, apply, referer=posting)
        if refusal_stop(job): return job.report
        try: await page.wait_for_selector('form[name="form"] input[name="cName"], form[name="form"] input[name="cEmail"]', timeout=25000)
        except Exception: pass
        await page.wait_for_timeout(1500)
        if refusal_stop(job): return job.report
        info2 = await page.evaluate(PAGE_INFO_JS)
        if info2.get("closed") or not info2.get("form"):
            await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_error.png", full_page=True)
            job.report["result"] = "NOT SUBMITTED: job closed (Position Closed)" if info2.get("closed") else "NOT SUBMITTED: the application form did not load"
            job.report["errors"].append(re.sub(r"\s+", " ", await text(page))[:300]); return job.report
        await dismiss_cookies(page)
        pre = await challenge(page)
        if pre: job.report["captcha_seen"] = True; job.report["captcha"] = pre   # recorded; the form is still filled and reported
        job.report["recaptcha_present"] = bool(await page.locator(".g-recaptcha, .grecaptcha-badge, script[src*='recaptcha']").count())
        await upload_resume(page, job)
        missing = await fill_form(page, job)
        for f in missing: job.miss(f, why=f.get("why"))
        sub = await page.evaluate(SUBFORM_JS)   # before the next step hides the first one
        while not job.report["unanswered"] and await next_section(page, job):
            for f in await fill_form(page, job): job.miss(f, why=f.get("why"))
        job.report["experience_on_form"] = {k: v for k, v in sub.items() if k in ("Work History", "Education", "summary_filled")}
        for k, what in (("Work History", "company and title"), ("Education", "school and field of study")):
            s = sub.get(k) or {}
            if s.get("required") and not s.get("first_complete"):
                job.miss({"label": f"{k} (at least one entry with {what})", "kind": "subform"}, why="Breezy's own sub-form ('Add Position' / 'Add Education'): add it by hand")
        if sub.get("resume") == "required" and "Resume" not in job.report["answers"]:
            job.miss({"label": "Resume (required by the posting)", "kind": "file"})
        if refusal_stop(job): return job.report
        await dump(page, job, "filled")
        log(job.tag, f"filled; unanswered {len(job.report['unanswered'])}; captcha {bool(job.report.get('captcha_seen'))}")
        await at_end(page, job)
        return job.report
    except asyncio.CancelledError:   # the per-job timeout: the finally below still prints this item's one JSON line
        if not job.report["submitted"]:
            job.report["result"] = (f"NOT SUBMITTED: timed out after {JOB_TIMEOUT}s" + (" after Submit Application was clicked (check the site before any retry)" if job.report.get("submit_clicked") else ""))
            job.report["errors"].append("job timeout")
        raise
    except Exception as e:
        job.report["result"] = f"ERROR {type(e).__name__}: {str(e)[:200]}"
        try:
            if page: await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_exception.png", full_page=True)
        except Exception: pass
        return job.report
    finally:
        try:
            if not SUBMIT and blocked:
                sub_ = [f"{m} {u}" for m, u, s in blocked if s]
                if sub_: job.report["errors"].append(f"an application submit request was blocked (dry run): {sub_[0]}")
                job.report["blocked_requests"] = {"count": len(blocked), "hosts": sorted({urlparse(u).hostname or "" for _, u, _ in blocked})[:10]}
        except Exception: pass
        json.dump(job.report, open(rp, "w"), indent=1)
        out = {k: job.report.get(k) for k in ("tag", "ats", "url", "submitted", "result", "unanswered", "errors")}
        out["errors"] = [str(e)[:300] for e in (out["errors"] or [])][:12]
        print(json.dumps(out), flush=True); PRINTED.add(job.tag)
        try:
            if ctx: await ctx.close()
        except Exception: pass

async def main():
    q = json.load(open(sys.argv[1]))
    if isinstance(q, dict): q = q.get("jobs") or q.get("items") or []
    q = [x for x in q if (x.get("ats") or ATS) == ATS]
    if "--locations" in sys.argv:
        for it in q:
            lb = location_block(it.get("company", ""), it.get("url", ""), it.get("loc", ""), it.get("where", ""), it.get("title", ""))
            v, why = ("out", lb) if lb else location_gate(it)
            print(json.dumps({"tag": it.get("tag"), "company": it.get("company"), "title": it.get("title"), "loc": it.get("loc"), "where": it.get("where"), "url": it.get("url"), "verdict": v, "reason": why}), flush=True)
        return
    async with async_playwright() as p:
        kw = dict(headless=not HEADED, args=["--no-sandbox"])
        if os.path.exists("/opt/pw-browsers/chromium"): kw["executable_path"] = "/opt/pw-browsers/chromium"
        br = await p.chromium.launch(**kw)
        for n, item in enumerate(q):
            if not item.get("tag") or not item.get("url"):   # malformed queue item: reported, the batch goes on
                print(json.dumps({"tag": item.get("tag"), "ats": ATS, "url": item.get("url"), "submitted": False, "result": "ERROR: queue item without tag or url", "unanswered": [], "errors": []}), flush=True); continue
            rp = f"{OUT}/{item['tag']}_{ATS}_report.json"
            if os.path.exists(rp):
                try:
                    if json.load(open(rp)).get("submitted"):
                        print(json.dumps({"tag": item["tag"], "ats": ATS, "url": item.get("url"), "submitted": True, "result": "ALREADY SUBMITTED earlier (skipped)", "unanswered": [], "errors": []}), flush=True); continue
                except Exception: pass
            rep = None
            try: rep = await asyncio.wait_for(run_one(br, item), timeout=JOB_TIMEOUT)
            except asyncio.TimeoutError:   # run_one's finally has normally printed the line already: exactly one line per item
                if item.get("tag") not in PRINTED:
                    print(json.dumps({"tag": item.get("tag"), "ats": ATS, "url": item.get("url"), "submitted": False, "result": f"NOT SUBMITTED: timed out after {JOB_TIMEOUT}s", "unanswered": [], "errors": ["job timeout"]}), flush=True)
            except Exception as e:
                if item.get("tag") not in PRINTED:
                    print(json.dumps({"tag": item.get("tag"), "ats": ATS, "url": item.get("url"), "submitted": False, "result": f"ERROR {type(e).__name__}: {str(e)[:200]}", "unanswered": [], "errors": [f"{type(e).__name__}"]}), flush=True)
            opened = rep.get("page_loads", 0) if isinstance(rep, dict) else 1   # a gate stop opened no page: no need to wait
            if n < len(q) - 1 and opened:   # (one page can be quick: the pause goes by pages opened, not by elapsed time)
                g = random.uniform(*PACE); log("pace", f"waiting {int(g)}s before the next application"); await asyncio.sleep(g)
        await br.close()

if __name__ == "__main__":
    asyncio.run(main())
