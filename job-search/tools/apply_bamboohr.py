"""BambooHR career-site application filler: <company>.bamboohr.com/careers/<id>, guest apply (no account, no login).

usage: apply_bamboohr.py <queue.json> [--submit] [--headed] [--pace MIN MAX] [--locations]
  queue items: {"ats","url","tag","company","title","loc","where","jd","resume","row"}   (resume: exec | main | blockchain)
  optional per item: "answers": {"<label substring>": "<answer>" | [...]} - the applicant's own answers to questions the
  rules leave open (reported as unanswered by a dry run); they win over the rules. "cover_letter": true attaches the
  applicant's cover letter PDF where the form has a Cover Letter upload.
  --locations: print the location-gate verdict of every queue item (one JSON line each) and exit; no browser is opened.
env: BB_JOB_TIMEOUT (s, default 900), BB_DUMP=1 (save the filled form's screenshot + HTML in out/), JOBS_DIR, ME_JSON.

Flow: robots.txt of the tenant host is read first (once per host and run; pipeline/blocks.json pauses are honoured before
any request), then the posting /careers/<id> is opened once. It is a single-page app: the page itself asks the site for
/careers/<id>/detail (job + formFields) and /careers/company-info (reCAPTCHA site key); the filler reads those answers
from the page's own traffic, so a posting costs two requests (robots.txt + the page). A closed posting redirects to the
/careers job list. The location gate runs on the queue item and again on the posting's own location type (0 in office,
1 remote, 2 hybrid). "Apply for This Job" opens the form on the same page: personal info + address, resume (uploaded as a
file to the site's temporary attachment store), date available, desired pay, website / LinkedIn, education, referral,
custom questions (short / long / yes-no / multiple choice / checkbox / file) and the optional EEO block. Every field is
answered from apply.py's reviewed rule tables (TEXT_RULES / CHOICE_RULES); the hidden honeypot field (nickname_hpcsaf)
is never touched. A dry run (default) stops before "Submit Application", writes out/<tag>_bamboohr_dry.png and
out/<tag>_bamboohr_report.json, and lists what is missing. In a dry run every request to /careers/<id>/add (the
application POST) is also blocked at the network level.

CAPTCHA: BambooHR's careers sites render a Google reCAPTCHA v2 *checkbox* ("I'm not a robot", explicit render, never
invisible) above Submit when the tenant has the ATS_CAREERS_SITE_RECAPTCHA feature and a site key (all tenants seen on
2026-12-23 have both). The page refuses to send the application without its token, so the filler never clicks it and
never submits: such an item ends as "NOT SUBMITTED: captcha" with the form filled (the applicant ticks the box and clicks
Submit by hand). With --submit and no reCAPTCHA on the form it clicks "Submit Application"; "submitted": true only after
the site's own confirmation card ("Thank You" / "Your application was submitted successfully").
A required question with no rule is never guessed; AI-use certifications, human-verification questions, e-signatures,
self-ratings, essays and "why this company" questions are never answered by the filler (left for the applicant and
reported). Source questions: LinkedIn when offered, else a job-board / internet option, never a referral. Contact details
come from /root/jobs-private/me.json (email, phone) and JOBS_DIR/profile.json at run time only and are never logged.

A 401/403/406/429/503 from a BambooHR host (the page, the careers API, robots.txt) stops that host and records a one-hour
pause in pipeline/blocks.json (429/503 also pause 'bamboohr.com', and the batch stops).

Location rule (applicant, 2026-10-08): remote roles in the USA; SF Bay Area roles in any work mode but never 5 days a
week in the office; New York City hybrid; Los Angeles hybrid. Hybrid anywhere else, and on-site outside the Bay Area,
are reported as "NOT SUBMITTED: location (...)".

Output: one JSON line per item on stdout {"tag","ats","url","submitted","result","unanswered","errors"}; every other
log line goes to stderr."""
import asyncio, json, os, re, sys, time, random, datetime, urllib.request, urllib.error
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
JOB_TIMEOUT = int(os.environ.get("BB_JOB_TIMEOUT", "900"))
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
ATS = "bamboohr"
TZ = ZoneInfo("America/Los_Angeles")   # the browser context's time zone (today's-date fields)
BLK = os.path.join(os.path.dirname(HERE), "pipeline", "blocks.json")
HOST_GAP = 5.0   # seconds between two requests this filler starts on one host (brief: 5+ s apart)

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
WHY_SENTINEL = "\x00WHY_US\x00"   # apply.py's per-company 'why us' placeholder: never typed by this filler (why-us questions are the applicant's)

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
    print(f"[bb] note: apply.py's prior-application helper could not be loaded ({type(_e).__name__}); 'applied before' uses the generic rule", file=sys.stderr)

# ---- questions the shared tables phrase differently (the Jobvite filler's set). Each line restates an applicant answer that
# apply.py already records (cited), so nothing new is decided here; they apply only when the shared tables have no rule.
BB_CHOICE_RULES = [
    # apply.py CHOICE_RULES "(uses|use) text messag|text messag.{0,80}(interview|application|hiring|recruit)|consent to (receive )?(sms|text)"
    # -> Yes (applicant: consent -> yes): texts about this application / position
    (r"(contact|reach|text|message) you (via |by )?(text|sms)\b.{0,40}(position|application|role|job|interview)|\btext you about (your|this|the) (application|position|role|candidacy)|via text about (this|the|your) (position|role|job|application)", ["Yes", "yes"]),
    # apply.py CHOICE_RULES "would you be interested in hearing about contract roles" -> No (applicant: full-time only)
    (r"full[- ]time or part[- ]time|part[- ]time or full[- ]time|(desired|preferred) (employment|job|work) (type|status)", ["Full-Time", "Full-time", "Full time", "Full Time"]),
]

# the resume files of apply_jobvite.py's RESUME_VARIANTS (<First>_<Last>_Resume.pdf, ..._Executive_Resume.pdf, ..._Blockchain_AI_Resume.pdf),
# named from profile.json's main resume at run time so that no personal name is written into this file
_RV = (re.match(r"(.+?)_Resume\.pdf$", os.path.basename(P.get("resume") or "")) or [None, re.sub(r"\s+", "_", P.get("name", "").strip())])[1]
RESUME_VARIANTS = {"exec": f"{_RV}_Executive_Resume.pdf", "main": f"{_RV}_Resume.pdf", "blockchain": f"{_RV}_Blockchain_AI_Resume.pdf"}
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
    """Plain text of a resume PDF (for 'is a GitHub link in your resume?'); '' if unreadable."""
    if path not in _RESUME_TEXT:
        try:
            from pdfminer.high_level import extract_text
            _RESUME_TEXT[path] = re.sub(r"\n{3,}", "\n\n", extract_text(path)).strip()
        except Exception:
            _RESUME_TEXT[path] = ""
    return _RESUME_TEXT[path]

# ---- guards (never answered by the filler; the applicant answers these) - the reviewed set from apply_jobvite.py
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
HUMAN_Q = re.compile(r"confirm (that )?you('re| are) (a )?(human|real person|not a (robot|bot))|are you (a )?(human|robot|bot)\b|not a robot|prove (that )?you('re| are) (a )?(human|real)|human verification|"
                     r"anti-?(spam|bot) (question|check)|which of the following is (a |an )?(real |actual )?(color|colour|animal|fruit|vegetable|number|day|month|shape)|type the (word|letters|characters)|what is \d+\s*(\+|plus|x|times|-|minus)\s*\d+", re.I)
# brief 2026-12-23 (hard rule): never answer self-ratings, essays or 'why this company' questions - the applicant's own words
WHY_Q = re.compile(r"^\s*why\b|\bwhy (do|did|are|would|have|is)\b.{0,60}\b(you|join|apply|applying|interest\w*|want)\b|\bwhy (this|our|the) (company|role|position|team|mission|job|opportunity)|"
                   r"\binterest(ed)? in (joining|working|this|the|our)\b|what (excites|interests|attracts|draws|appeals to|motivates) you|what makes you (a |the )?(great|good|strong|ideal|right|perfect)|"
                   r"why should we (hire|choose|select)|cover letter|tell us (a little |a bit |more )?about yourself|about (yourself|you)\s*\??$|what (do|would) you (bring|contribute)|"
                   r"makes? .{0,40}(appealing|attractive|compelling|exciting)|caught your (eye|attention)|led you to apply|why (now|us)\b", re.I)
ESSAY_Q = re.compile(r"\b(describe|explain|elaborate|outline your|summari[sz]e)\b|\btell (us|me)\b|\bwalk (us|me) through\b|\bshare (an?|your|some|one|a few) (example|experience|story|time|project|thoughts)|\bgive (us )?an example\b|"
                     r"\bin (\d+|a few|one|two|three|several) (words|sentences|paragraphs)\b|\bbriefly\b|\ba time (when|you|that)\b|\bwhat (is|was|are|were) (your|the) (approach|philosophy|biggest|greatest|proudest|most)\b|"
                     r"\bhow (would|do|did|have|will) you (approach|handle|design|build|lead|manage|deal|solve|go about|structure|prioriti[sz]e|measure|ensure|think)\b|\bwhat (is|was) your experience (with|in)\b|\bproudest\b|\bvalues? assessment\b", re.I)
SELF_RATING_Q = re.compile(r"\brate (yourself|your)\b|\bon a scale (of|from)\b|\bscale of \d|\b(self[- ]?(rating|assessment|evaluat\w*))\b|\bhow would you rate\b|\b(proficiency|skill|expertise|comfort) level\b|\blevel of (expertise|proficiency|skill|comfort|fluency)\b|"
                           r"\b(1|one) ?(-|to|through) ?(5|10|five|ten)\b.{0,40}\b(rate|rating|proficien\w*|skill|level|experience|comfort|confiden\w*)|\brank (yourself|your)\b", re.I)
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
# the applicant's own completion of a step outside this form ('Did you complete our Values Assessment Questionnaire?'): only the applicant knows
OWN_STEP_Q = re.compile(r"\b(did|have) you (already )?(complete|completed|finish|finished|take|taken|submit|submitted|fill(ed)? out)\b.{0,60}\b(assessment|questionnaire|survey|test|quiz|challenge|exercise|form|application on)\b", re.I)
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

def log(tag, msg): print(f"[bb {tag}] {msg}", file=sys.stderr, flush=True)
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
        v = next((val for pat, val in BB_CHOICE_RULES if re.search(pat, (label or "").lower())), None)
    if v is None: return None
    return v if isinstance(v, list) else [v]
def text_for(label, q=None):
    v = rules_value(label, "text", q)
    if isinstance(v, str) and (WHY_SENTINEL in v or (ANS.get("why_us") and v == ANS["why_us"])): return None   # 'why us': the applicant's own words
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

# ---- the location gate (apply_jobvite.py's, unchanged)
REMOTE_RE = re.compile(r"\bremote\b|work from home|\bwfh\b|home[- ]based|anywhere in the (us|u\.s\.|usa|united states)", re.I)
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

LOC_TYPE = {"0": "On-site", "1": "Remote", "2": "Hybrid"}   # BambooHR jobOpening.locationType (IN_OFFICE / REMOTE / HYBRID)
def site_location(jo):
    """('New York, New York (Hybrid)', 'Hybrid') from the posting's own location fields, as the careers page shows them."""
    jo = jo or {}
    loc, ats = jo.get("location") or {}, jo.get("atsLocation") or {}
    city = loc.get("city") or ats.get("city")
    state = loc.get("state") or ats.get("state") or ats.get("province")
    country = loc.get("addressCountry") or ats.get("country")
    mode = LOC_TYPE.get(str(jo.get("locationType") or ""), "")
    if jo.get("isRemote") in (True, 1, "1", "true") and not mode: mode = "Remote"
    place = ", ".join(x for x in (city, state) if x) or (country or "")
    if place and country and country not in place and not (state and country in ("United States", "USA")): place += f", {country}"
    return ((f"{place} ({mode})" if mode else place) if place else mode), mode

# ---- blocks.json (shared with the sweep tools) and robots.txt
REFUSE_CODES = (401, 403, 406, 429, 503)
def _blocks():
    try: return json.load(open(BLK))
    except Exception: return {}
def paused(host):
    """(key, entry) of an active pause for this host or for 'bamboohr.com' (every tenant), else None."""
    b = _blocks(); now = time.time()
    for k in (host, re.sub(r"^www\.", "", host), "bamboohr.com"):
        v = b.get(k)
        if isinstance(v, dict):
            try:
                if now < float(v.get("until", 0) or 0): return k, v
            except (TypeError, ValueError): pass
    return None
def record_pause(host, code, url):
    """One-hour pause after a refusal, merged into blocks.json on disk (other lanes write it too): re-read, merge, atomic
    tmp + os.replace. An existing longer pause is kept. A 429 / 503 also pauses 'bamboohr.com' (the tenants share it)."""
    keys = [host] + (["bamboohr.com"] if code in (429, 503) else [])
    now = time.time()
    try:
        cur = _blocks()
        for k in keys:
            old = cur.get(k) if isinstance(cur.get(k), dict) else {}
            try:
                if float(old.get("until", 0) or 0) > now + 3600: continue
            except (TypeError, ValueError): pass
            cur[k] = {"until": now + 3600, "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "host": host,
                      "note": f"apply_bamboohr: {code} on {url[:160]} (one-hour pause)"}
        tmp = BLK + ".tmp%d" % os.getpid()
        json.dump(cur, open(tmp, "w"), indent=1); os.replace(tmp, BLK)
    except Exception as e:
        print(f"[bb] could not write blocks.json: {type(e).__name__}", file=sys.stderr)
REFUSED = {}     # host -> {"code","url"} (refused in this run: nothing more is sent to it)
STOP_ALL = []    # a 429 / 503: the whole batch stops
LAST_HIT = {}    # host -> time of the last request this filler started there
async def host_gap(host):
    w = LAST_HIT.get(host, 0) + HOST_GAP - time.time()
    if w > 0: await asyncio.sleep(w + random.uniform(0.5, 1.5))
    LAST_HIT[host] = time.time()
ROBOTS = {}      # host -> list of (allow, pattern) for User-agent: * | None (unreadable: send nothing) | "refused"
def _parse_robots(t):
    groups, agents, rules, last_agent = [], [], [], False
    for line in (t or "").splitlines():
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
async def robots_ok(url):
    """True / False for url under the host's robots.txt (User-agent: *); None when robots.txt could not be read."""
    p = urlparse(url); host = p.hostname or ""
    if host not in ROBOTS:
        await host_gap(host)
        code, txt = None, ""
        def _get():
            try:
                r = urllib.request.urlopen(urllib.request.Request(f"https://{host}/robots.txt", headers={"User-Agent": UA}), timeout=30)
                return r.status, r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e: return e.code, ""
            except Exception: return None, ""
        code, txt = await asyncio.get_running_loop().run_in_executor(None, _get)
        LAST_HIT[host] = time.time()
        if code in REFUSE_CODES:
            REFUSED[host] = {"code": code, "url": f"https://{host}/robots.txt"}; record_pause(host, code, f"https://{host}/robots.txt")
            if code in (429, 503): STOP_ALL.append(host)
            ROBOTS[host] = "refused"
        elif code in (404, 410): ROBOTS[host] = []          # no robots.txt: nothing is disallowed
        elif code and 200 <= code < 300: ROBOTS[host] = _parse_robots(txt)
        else: ROBOTS[host] = None
    rules = ROBOTS[host]
    if rules == "refused": return False
    if rules is None: return None
    path = (p.path or "/") + ("?" + p.query if p.query else "")
    best = None
    for allow, pat in rules:
        rx = "^" + re.escape(pat.rstrip("$")).replace(r"\*", ".*") + ("$" if pat.endswith("$") else "")
        if re.match(rx, path) and (best is None or len(pat) > len(best[1]) or (len(pat) == len(best[1]) and allow)): best = (allow, pat)
    return best is None or best[0]

# ---- page helpers
CHALLENGE_JS = r"""()=>{
 // a CAPTCHA the person would have to solve. reCAPTCHA v2 *invisible* keeps a badge iframe (anchor, size=invisible) and a
 // hidden challenge frame (bframe, visibility:hidden, top:-10000px) on the page: neither is a challenge until the bframe shows
 const shown=(el)=>{const r=el.getBoundingClientRect(); if(r.width<40||r.height<40) return false;
   for(let e=el;e&&e.nodeType===1;e=e.parentElement){const cs=getComputedStyle(e); if(cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity)<0.05) return false;}
   return r.bottom>0&&r.right>0&&r.top>-500&&r.left<innerWidth+50;};
 const hits=[];
 for(const f of document.querySelectorAll('iframe')){
   const s=(f.getAttribute('src')||'')+' '+(f.title||'');
   if(/recaptcha\/(api2|enterprise)\/bframe|recaptcha challenge/i.test(s)){ if(shown(f)) hits.push('reCAPTCHA challenge'); continue; }
   if(/recaptcha\/(api2|enterprise)\/anchor/i.test(s)){ if(!/size=invisible/.test(s)&&!f.closest('.grecaptcha-badge')&&shown(f)) hits.push('reCAPTCHA checkbox'); continue; }
   if(/hcaptcha\.com|challenges\.cloudflare\.com|turnstile|captcha-delivery\.com|geo\.captcha|arkoselabs|funcaptcha|px-captcha|perimeterx/i.test(s)&&shown(f)) hits.push(s.slice(0,90));
 }
 for(const sel of ['#px-captcha','.h-captcha','.cf-turnstile','#challenge-form','#cf-challenge-running']){const e=document.querySelector(sel); if(e&&shown(e)) hits.push(sel);}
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
          return [...document.querySelectorAll('button, [role="button"]')].find(b=>!b.closest('form, #job-application-form') && (b.offsetParent||b.getClientRects().length)
            && re.test(((b.innerText||'').trim()||b.getAttribute('aria-label')||'').replace(/\s+/g,' ').trim()))||null}""")
        el = h.as_element()
        if el:
            await el.click(timeout=2500); await page.wait_for_timeout(600); return True
    except Exception: pass
    return False

# ---- the form: its fields come from the page's own /careers/<id>/detail answer (formFields), the values from the DOM
STD_KIND = {"firstName": "text", "lastName": "text", "email": "text", "phone": "tel", "desiredPay": "text", "websiteUrl": "text", "linkedinUrl": "text",
            "twitterUsername": "text", "educationInstitutionName": "text", "referredBy": "text", "streetAddress": "text", "city": "text", "zip": "text",
            "state": "select", "countryId": "select", "sourceId": "select", "educationLevelId": "select", "genderId": "select", "ethnicityId": "select",
            "disabilityId": "select", "dateAvailable": "date", "resumeFileId": "file", "coverLetterFileId": "file", "references": "textarea", "veteranStatusId": "veteran"}
STD_LABEL = {"referredBy": "Who referred you for this position?", "references": "References (Name, Company, and Contact Info)", "veteranStatusId": "Veteran Status"}   # labels the careers page shows in place of formFields' own
ADDRESS = ("streetAddress", "city", "state", "zip", "countryId")
FORM_ORDER = ["firstName", "lastName", "email", "phone", "streetAddress", "city", "state", "zip", "countryId", "sourceId", "coverLetterFileId", "resumeFileId", "dateAvailable", "desiredPay",
              "websiteUrl", "linkedinUrl", "twitterUsername", "educationLevelId", "educationInstitutionName", "referredBy", "references", "customQuestions", "genderId", "ethnicityId", "disabilityId", "veteranStatusId"]
VETERAN_OPTS = ["Decline to Answer", "Not a Veteran", "Veteran"]
CQ_KIND = {"short": "text", "long": "textarea", "yes_no": "radio", "multi": "radio", "checkbox": "checkbox", "file": "file"}

def outline(ff):
    """[field dicts] in the page's order from formFields: key, name (the DOM name), label, kind, req, opts / ovals (option
    texts / values), qtype (custom questions). Address parts share the Country field's 'required' (the page does too)."""
    out = []
    ff = ff or {}
    keys = sorted(ff.keys(), key=lambda k: FORM_ORDER.index(k) if k in FORM_ORDER else 99)
    for key in keys:
        v = ff[key]
        if key == "customQuestions":
            for q in v or []:
                if not isinstance(q, dict): continue
                t = str(q.get("type") or "short"); qid = str(q.get("id") or "")
                name = f"customQuestionAnswers.{t}_{qid}"
                if t == "yes_no": opts, vals = ["Yes", "No"], ["Yes", "No"]
                else:
                    opts = [str(o.get("option") or "") for o in (q.get("options") or []) if isinstance(o, dict)]
                    vals = [str(o.get("id") or "") for o in (q.get("options") or []) if isinstance(o, dict)]
                    if str(q.get("hasOther") or "") == "yes" and t == "multi": opts.append("Other"); vals.append("other")
                kind = CQ_KIND.get(t, "text")
                lab = re.sub(r"\s+", " ", str(q.get("question") or "")).strip()
                out.append({"key": name, "name": name, "label": lab, "kind": kind, "req": bool(q.get("isRequired")), "opts": opts if kind != "checkbox" else [lab],
                            "ovals": vals, "qtype": t, "custom": True, "multi": False, "head": "", "ctx": ""})
            continue
        if not isinstance(v, dict): continue   # [] = not on this form (an EEO question the company does not ask)
        kind = STD_KIND.get(key)
        if not kind: continue
        req = bool(v.get("isRequired"))
        if key in ADDRESS:
            if "countryId" not in ff or not isinstance(ff.get("countryId"), dict): continue   # the page draws no address block without Country
            req = bool(ff["countryId"].get("isRequired"))
        name = f"{key}.value" if key in ADDRESS else key
        opts, vals = [], []
        if kind == "select":
            opts = [str(o.get("text") or "") for o in (v.get("options") or []) if isinstance(o, dict)]
            vals = [str(o.get("id") or "") for o in (v.get("options") or []) if isinstance(o, dict)]
        if kind == "veteran": opts, vals = list(VETERAN_OPTS), ["declineToAnswer", "notVeteran", "veteran"]
        out.append({"key": key, "name": name, "label": STD_LABEL.get(key) or re.sub(r"\s+", " ", str(v.get("label") or key)).strip(), "kind": "radio" if kind == "veteran" else kind,
                    "veteran": kind == "veteran", "req": req, "opts": opts, "ovals": vals, "custom": False, "multi": False, "head": "", "ctx": "", "default": str(v.get("value") or "")})
    return out

SNAP_JS = r"""()=>{
 const form=document.querySelector('form#job-application-form'); if(!form) return null;
 const clean=s=>(s||'').replace(/\s+/g,' ').trim();
 const strip=s=>clean(s).replace(/\s*[*✱]+\s*$/,'').trim();
 const vis=e=>!!(e&&(e.offsetParent||e.getClientRects().length));
 const labelFor=el=>{ if(el&&el.id){ const l=form.querySelector('label[for="'+CSS.escape(el.id)+'"]'); if(l) return strip(l.innerText);} const l2=el&&el.closest('label'); return l2?strip(l2.innerText):''; };
 const near=(el,sel,maxUp)=>{ for(let e=el.parentElement,i=0;e&&e!==form&&i<(maxUp||8);e=e.parentElement,i++){ const b=e.querySelectorAll(sel); if(b.length===1) return b[0]; if(b.length>1) return null;} return null; };
 form.querySelectorAll('[data-bb]').forEach(e=>e.removeAttribute('data-bb'));
 const S={text:{}, select:{}, radio:{}, check:{}, file:{}, date:null, vet:null, honeypot:''};
 for(const el of form.querySelectorAll('input, textarea, select')){
   const n=el.getAttribute('name')||''; const t=(el.getAttribute('type')||el.tagName).toLowerCase();
   if(n==='nickname_hpcsaf'){ S.honeypot=el.value||''; continue; }
   if(n==='g-recaptcha-response'||el.id==='g-recaptcha-response') continue;
   if(el.tagName==='SELECT'){ const b=near(el,'button[aria-haspopup="listbox"]'); if(b) b.setAttribute('data-bb','sel:'+n);
     S.select[n]={value:el.value||'', text:(el.selectedIndex>=0&&el.value)?clean(el.options[el.selectedIndex].text):'', label:labelFor(el), btn:b?clean(b.getAttribute('aria-label')||b.innerText):'', vis:vis(b||el)}; continue; }
   if(t==='radio'){ const l=el.closest('label'); (S.radio[n]=S.radio[n]||[]).push({value:el.value, checked:el.checked, label:l?strip(l.innerText):''}); continue; }
   if(t==='checkbox'){ const l=el.closest('label')||(el.closest('[data-fabric-component="Checkbox"]')||{}); S.check[n]={checked:el.checked, label:strip(l.innerText||'')}; continue; }
   if(t==='file') continue;
   if(t==='hidden'){ if(n){ const f=near(el,'input[type="file"]'); if(f) f.setAttribute('data-bb','file:'+n); S.file[n]={value:el.value||'', input:!!f}; } continue; }
   if(el.tagName==='TEXTAREA'){ if(n) S.text[n]={value:el.value, label:labelFor(el), vis:vis(el)}; continue; }
   if(!n && /yyyy/i.test(el.getAttribute('placeholder')||'')){ el.setAttribute('data-bb','date'); S.date={value:el.value, placeholder:el.getAttribute('placeholder')||'', label:labelFor(el), invalid:el.getAttribute('aria-invalid')==='true'}; continue; }
   if(n) S.text[n]={value:el.value, label:labelFor(el), vis:vis(el)};
 }
 // file uploads without a hidden input of their own (a custom 'file' question): tag them by their position
 [...form.querySelectorAll('input[type="file"]:not([data-bb])')].forEach((f,i)=>f.setAttribute('data-bb','file:#'+i));
 // the Veteran Status radio group (its radios carry no form name)
 for(const fs of form.querySelectorAll('fieldset[role="radiogroup"]')){
   const lg=strip((fs.querySelector('legend')||{}).innerText||'');
   if(/^veteran status$/i.test(lg)){ fs.setAttribute('data-bb','vet'); S.vet=[...fs.querySelectorAll('input[type="radio"]')].map(i=>({value:i.value, checked:i.checked, label:strip((i.closest('label')||{}).innerText||'')})); }
 }
 return S;}"""
async def snapshot(page):
    try: return await page.evaluate(SNAP_JS)
    except Exception: return None

def with_values(fields, snap):
    """The outline with each field's current value (as the page shows it) and its on-page label."""
    snap = snap or {}
    out = []
    for f in fields:
        f = dict(f); name = f["name"]; kind = f["kind"]; val = ""; present = True
        if f.get("veteran"):
            vs = snap.get("vet")
            present = vs is not None
            val = "; ".join(x["label"] or x["value"] for x in (vs or []) if x.get("checked"))
        elif kind in ("text", "textarea", "tel"):
            t = (snap.get("text") or {}).get(name); present = t is not None
            if t: val = t.get("value") or ""; f["label"] = t.get("label") or f["label"]
        elif kind == "date":
            d = snap.get("date"); present = d is not None
            if d: val = d.get("value") or ""; f["placeholder"] = d.get("placeholder") or ""; f["label"] = d.get("label") or f["label"]
        elif kind == "select":
            s = (snap.get("select") or {}).get(name); present = s is not None
            if s:
                f["label"] = s.get("label") or f["label"]
                v = s.get("value") or ""
                if v and v in f["ovals"]: val = f["opts"][f["ovals"].index(v)]
                elif v: val = s.get("text") or v
        elif kind == "radio":
            rs = (snap.get("radio") or {}).get(name); present = rs is not None
            for x in rs or []:
                if x.get("checked"):
                    val = f["opts"][f["ovals"].index(x["value"])] if x.get("value") in f["ovals"] else (x.get("label") or x.get("value"))
        elif kind == "checkbox":
            c = (snap.get("check") or {}).get(name); present = c is not None
            if c and c.get("checked"): val = f["opts"][0] if f.get("opts") else "checked"
        elif kind == "file":
            fl = (snap.get("file") or {}).get(name)
            present = fl is not None or bool(f.get("custom"))
            val = (fl or {}).get("value") or ""
        f["val"] = val; f["present"] = present
        out.append(f)
    return out

class Job:
    def __init__(self, item):
        self.item = item; self.tag = item["tag"]; self.url = item["url"]; self.title = item.get("title", "")
        self.report = {"tag": self.tag, "ats": ATS, "url": self.url, "company": item.get("company", ""), "title": self.title, "row": item.get("row"), "submitted": False, "result": "", "unanswered": [], "errors": [], "answers": {}}
        self.why = {}   # label -> why a field is left for the applicant
        self.resume = resume_for(item)
    def ans(self, label, val): self.report["answers"][(label or "")[:140]] = val
    def note(self, key, val):
        lst = self.report.setdefault(key, [])
        if val not in lst: lst.append(val)
    def miss(self, f, why=None):
        u = {"label": (f.get("label") or f.get("head") or "?")[:300], "type": f.get("kind")}
        if f.get("opts") and f.get("kind") != "checkbox": u["options"] = f["opts"][:25]
        why = why or self.why.get(u["label"])
        if why: u["why"] = why
        if not any(x["label"] == u["label"] for x in self.report["unanswered"]): self.report["unanswered"].append(u)

def contact_value(f):
    """The fixed contact / address fields of a custom question, by label (None: not one of them)."""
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
    if re.fullmatch(r"full name|legal full name|your (full |legal )?name|name", low): return P["name"]
    if re.search(r"linkedin", low) and not re.search(r"\?|recruiter|status", low): return P["linkedin"]
    if re.fullmatch(r"(personal )?(web ?site|url|portfolio)( url)?", low): return P["linkedin"]
    return None

def today_local():
    return datetime.datetime.now(TZ).date()
def start_date():
    """'Available immediately' as a date a few days out (as apply_jobvite.py / apply_workday.py do)."""
    return today_local() + datetime.timedelta(days=3)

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

def std_decision(job, f):
    """BambooHR's standard fields, by their fixed formFields key (None: not one of them / let the generic rules answer)."""
    key, kind, opts, label = f.get("key"), f["kind"], f.get("opts") or [], f.get("label") or ""
    if f.get("custom"): return None
    if key == "firstName": return {"act": "text", "val": FIRST}
    if key == "lastName": return {"act": "text", "val": LAST}
    if key == "email": return {"act": "text", "val": P["email"]}
    if key == "phone": return {"act": "text", "val": re.sub(r"\D", "", P["phone"])[-10:]}
    if key == "streetAddress": return {"act": "text", "val": P.get("street")} if P.get("street") else {"act": "none", "why": "no street address in profile.json"}
    if key == "city": return {"act": "text", "val": P.get("city") or "Santa Clara"}
    if key == "zip": return {"act": "text", "val": P.get("zip")} if P.get("zip") else {"act": "none", "why": "no ZIP in profile.json"}
    if key in ("state", "countryId"):
        prefs = ["United States", "United States of America", "USA", "US"] if key == "countryId" else [P.get("state") or "California", "California", "CA"]
        k = rank(opts, prefs, label)
        return {"act": "pick", "k": k} if k is not None else {"act": "none", "why": f"no option for {prefs[0]!r}"}
    if key == "linkedinUrl":
        return {"act": "text", "val": P["linkedin"]} if P.get("linkedin") else {"act": "skip"}
    if key == "websiteUrl":   # optional on every form seen; the rules' answer for 'Website, Blog or Portfolio'
        v = text_for(label) or contact_value(f) or P.get("website")
        return {"act": "text", "val": v} if v and re.match(r"https?://", v) else ({"act": "none"} if f.get("req") else {"act": "skip"})
    if key == "twitterUsername":
        return {"act": "skip"} if not f.get("req") else ({"act": "text", "val": text_for(label)} if text_for(label) else {"act": "none"})
    if key == "desiredPay":   # free text; the rules' salary answer ('desired pay' rule, else the salary-expectations rule)
        v = text_for(label) or text_for("Desired Pay") or _sal
        return {"act": "text", "val": v} if v else {"act": "none"}
    if key == "dateAvailable":
        job.note("derived", f"{label[:80]}: available immediately -> today + 3 days")
        return {"act": "date", "val": start_date().isoformat()}
    if key == "referredBy":   # not referred: an optional field stays empty; a required one takes the rules' 'N/A'
        if not f.get("req"): return {"act": "skip", "note": "(not referred: left blank)"}
        v = text_for(label) or text_for("Who referred you?")
        return {"act": "text", "val": v} if v else {"act": "none"}
    if key == "references":   # names and contact details of other people: only the applicant can give them
        return {"act": "leave", "why": "references (other people's names and contact details): the applicant's to give"} if f.get("req") else {"act": "skip"}
    if key == "sourceId":
        k = hear_index(opts, label)
        return {"act": "pick", "k": k} if k is not None else {"act": "none", "why": "no LinkedIn / job-board / internet option"}
    if key in ("resumeFileId", "coverLetterFileId"): return {"act": "file"}
    return None   # education, EEO, veteran: the generic rules below

def decide(job, f):
    """What to do with one field, from the rules (no page access).
    act: text / date / pick (k) / picks (ks) / check / file / skip (left empty on purpose) / keep (its current value) /
    leave (the applicant's: why) / none (no rule)."""
    label, kind, opts, cur = f.get("label") or "", f["kind"], f.get("opts") or [], f.get("val") or ""
    low = label.lower().strip()
    generic = bool(GENERIC_LABEL.fullmatch(re.sub(r"[:?.]\s*$", "", low))) or not low
    q = ((f.get("head") or "") + " - " + label).strip(" -") if generic and f.get("head") else label
    gtxt = q + ((" " + (f.get("ctx") or "")[-900:]) if (generic or (ACK_LABEL.search(low) and len(low) < 90)) else "")
    # ---- the applicant's own (never the filler's): human checks, AI-use certifications, e-signatures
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
    _sctx = (f.get("head") or "") + " " + (f.get("ctx") or "")[-600:]
    if kind not in ("checkbox", "radio", "select") and (re.fullmatch(r"(e-?|electronic |digital )?signature|signed name|type your (full )?name.*|(applicant'?s? )?initials|your initials|initial here", low)
            or (re.fullmatch(r"(full |legal |your |your full |full legal |legal full )?name", low) and re.search(r"signature|e-?sign|certif|attest|by typing", _sctx, re.I))):
        return {"act": "leave", "why": "e-signature: the applicant's own signature (never typed by the bot)"}
    # ---- a per-item "answers" override from the queue file ({"label substring": answer}): the applicant's own answer
    # (never used for the human checks and AI-use certifications above)
    ov = next((v for k, v in (job.item.get("answers") or {}).items() if k and k.lower() in q.lower()), None)
    if ov is None and kind not in ("checkbox", "radio", "select", "mselect") and re.search(G["_Q_OTHERS"], q, re.I):   # a reference, a manager, an emergency contact: until 2026-12-31 the applicant's own number went in
        return {"act": "leave", "why": "contact details of another person: not on file"} if f.get("req") else {"act": "skip"}
    if ov is None and EMPLOYER_REL.search(q):
        return {"act": "leave", "why": "about your current work's business with the hiring company: only you know it (an \"answers\" override can give it)"}
    if ov is not None:
        ovl = [ov] if isinstance(ov, str) else [str(x) for x in ov]
        if kind in ("text", "textarea", "tel", "number"): return {"act": "text", "val": ovl[0], "src": "override"}
        if kind == "date": return {"act": "date", "val": ovl[0], "src": "override"}
        if kind in ("select", "radio") or (kind == "checkbox" and f.get("multi")):
            k = rank(opts, ovl, q)
            return {"act": "pick", "k": k, "src": "override"} if k is not None else {"act": "none", "why": "override matched no option"}
        if kind == "checkbox": return {"act": "check", "src": "override"} if re.match(r"\s*(yes|true|checked?|i agree|agree|i acknowledge)", ovl[0], re.I) else {"act": "skip"}
    # ---- BambooHR's standard fields (contact, address, resume, pay, dates, referral, source)
    sd = std_decision(job, f)
    if sd is not None: return sd
    # ---- brief 2026-12-23: self-ratings, essays and 'why this company' questions are the applicant's own words
    if f.get("custom") or kind in ("text", "textarea"):
        if SELF_RATING_Q.search(q):
            return {"act": "leave", "why": "self-rating: the applicant's own assessment (never answered by the bot; an \"answers\" override can give it)"}
        if kind in ("text", "textarea") and WHY_Q.search(q):
            return {"act": "leave", "why": "'why this company' / motivation question: the applicant's own words (an \"answers\" override can give it)"}
        if kind in ("text", "textarea") and ESSAY_Q.search(q) and not NOTICE_Q.search(q):
            return {"act": "leave", "why": "essay question: the applicant's own words (never written by the bot; an \"answers\" override can give it)"}
        if OWN_STEP_Q.search(q):
            return {"act": "leave", "why": "about a step outside this form that only the applicant knows he did (e.g. the company's own questionnaire)"}
    if kind == "file":
        if f.get("req"): return {"act": "leave", "why": "a file upload the rules cannot supply (the applicant's)"}
        return {"act": "skip"}
    # ---- contact fields asked as custom questions
    cv = contact_value(f)
    if cv is not None and kind not in ("checkbox", "radio"):
        if cv == "": return {"act": "skip"}
        if kind == "select":
            l2 = re.sub(r"\s*:\s*$", "", low)
            prefs = ["United States", "United States of America", "USA", "US"] if l2.startswith("country") else ["California", "CA"] if re.match(r"state|province|region", l2) else [cv]
            k = rank(opts, prefs, label)
            return {"act": "pick", "k": k} if k is not None else {"act": "none", "why": f"no option for {cv!r}"}
        if kind == "date": return {"act": "none"}
        return {"act": "text", "val": cv}
    if kind == "tel" or re.search(r"\b(cell|mobile|phone|telephone)\b", low) and kind in ("text", "number"):
        if re.search(r"\b(home|work|office|other|alternate|secondary|fax|business)\b", low) and not f.get("req"): return {"act": "skip"}
        return {"act": "text", "val": re.sub(r"\D", "", P["phone"])[-10:]}
    # ---- EEO / voluntary self-identification (the Jobvite / Oracle fillers' policy: a race / ethnicity list is declined when it offers that)
    if kind in ("radio", "select") and RACE_Q.search(q) and not re.search(r"hispanic or latino\??$", low):
        decl = [i for i, t in enumerate(opts) if DECLINE_OPT.search(t)]
        if decl: return {"act": "pick", "k": decl[0]}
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
    # ---- choice questions (select / radio)
    if kind in ("select", "radio", "checkbox"):
        if SOURCE_Q.search(q) and not any(re.match(r"\s*(yes|no)\b", o, re.I) for o in opts):
            k = hear_index(opts, q)
            return {"act": "pick", "k": k} if k is not None else {"act": "none", "why": "no LinkedIn / job-board / internet option"}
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
        if not prefs: return {"act": "keep"} if cur else {"act": "none"}
        p0 = prefs[0] if isinstance(prefs[0], str) else ""
        if VISA_STATUS_Q.search(q) and re.match(r"\s*yes", p0, re.I):
            return {"act": "leave", "why": f"rule conflict: the rule says {p0!r} to a visa-status question"}
        if COMMUTE_Q.search(q) and re.match(r"\s*no\b", p0, re.I):
            return {"act": "leave", "why": f"rule conflict: the rule says {p0!r} to a commuting-distance question"}
        if FIVE_DAYS_Q.search(q) and re.match(r"\s*yes", p0, re.I):
            hy = [i for i, o in enumerate(opts) if re.search(r"hybrid", o, re.I) and not NEG_OPT.search(o) and not FIVE_DAYS_Q.search(o) and not re.search(r"daily|5 days|five days", o, re.I)]
            if len(hy) == 1:
                job.note("derived", f"{label[:80]}: the hybrid option only (never 5 days a week in the office)")
                return {"act": "pick", "k": hy[0]}
            return {"act": "leave", "why": "rule conflict: 5 days a week in the office (the location rule says never)"}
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
        if k is None: return {"act": "none", "rule": [str(x) for x in prefs[:6]]}
        return {"act": "pick", "k": k}
    # ---- dates
    if kind == "date":
        if TODAY_Q.search(low): return {"act": "date", "val": today_local().isoformat()}
        if START_DATE_Q.search(low):
            job.note("derived", f"{label[:80]}: available immediately -> today + 3 days")
            return {"act": "date", "val": start_date().isoformat()}
        return {"act": "keep"} if cur else {"act": "none"}
    # ---- free text (short / long custom questions, education)
    if kind in ("text", "textarea", "number", "tel"):
        numeric = kind == "number" or bool(re.search(r"numeric|number only|numbers only|digits only|whole number", q, re.I))
        v = text_for(label, q) or (text_for(q, q) if q != label else None)
        if v == "__ASK__": return {"act": "keep"} if cur else ({"act": "leave", "why": "the rules leave this to you"} if f.get("req") else {"act": "skip"})   # the marker itself is never an answer (2026-12-31)
        if v is None:
            c = choice_for(label, q) or (choice_for(q, q) if q != label else None)
            if c and c != ["__ASK__"] and isinstance(c[0], str) and re.fullmatch(r"(yes|no|none|n/a)", c[0].strip(), re.I): v = c[0]
        # apply.py's tech_answer() writes a narrative answer to a technical question: an essay, which the brief leaves to the
        # applicant, so it is not typed here (ESSAY_Q above catches the narrative prompts first)
        if v and numeric:
            if re.search(r"salary|compensation|pay|remuneration|\bbase\b|\bote\b", q, re.I) and SALARY_NUM: v = SALARY_NUM
            else:
                m = re.search(r"\d[\d,]*(\.\d+)?", v); v = m.group(0).replace(",", "") if m else None
        if not v: return {"act": "keep"} if cur else {"act": "none"}
        if kind != "textarea": v = re.sub(r"\s*\n+\s*", " ", v)   # a newline in an input could submit the form
        return {"act": "text", "val": v}
    return {"act": "keep"} if cur else {"act": "none"}

# ---- carrying out a decision on the page
def form_loc(page, css):
    return page.locator(f"form#job-application-form {css}").first

async def fill_text(page, loc, val):
    """fill() only (never typing, never Enter: Enter in an input sends the form)."""
    if re.search(r"__[A-Z]{3,}__", str(val)): return False   # an internal token of the rules is never typed into a form (2026-12-31)
    try:
        await loc.scroll_into_view_if_needed(timeout=3000)
        await loc.fill("")
        await loc.fill(val)
        await loc.evaluate("(e)=>{e.dispatchEvent(new Event('change',{bubbles:true})); e.blur();}")
        await page.wait_for_timeout(150)
        return (await loc.input_value()).strip() != ""
    except Exception:
        return False

def date_text(iso, placeholder):
    """An ISO date in the field's own format ('dd/mm/yyyy', 'mm/dd/yyyy', 'yyyy-mm-dd' ...: the company's locale)."""
    d = datetime.date.fromisoformat(iso)
    ph = (placeholder or "mm/dd/yyyy").lower()
    if not re.search(r"yyyy", ph) or not re.search(r"mm", ph) or not re.search(r"dd", ph): ph = "mm/dd/yyyy"
    return ph.replace("yyyy", f"{d.year:04d}").replace("mm", f"{d.month:02d}").replace("dd", f"{d.day:02d}")

async def choose_option(page, f, k):
    """A fabric select: open its menu, click the option whose id is the formFields option id (the hidden <select> then
    holds that id). The menu's search box filters long lists; nothing is typed into the form itself."""
    name, oid, otext = f["name"], f["ovals"][k], f["opts"][k]
    btn = page.locator(f'form#job-application-form [data-bb="sel:{name}"]').first
    if not await btn.count(): return None
    native = form_loc(page, f'select[name="{name}"]')
    async def now():
        try: return await native.evaluate("s=>s.value||''")
        except Exception: return ""
    if await now() == oid: return otext
    try:
        await btn.scroll_into_view_if_needed(timeout=3000); await btn.click(timeout=4000); await page.wait_for_timeout(500)
        opt = page.locator(f'[role="option"][id="{oid}"]:visible').first
        if not await opt.count():
            box = page.locator('.fab-MenuSearch__input:visible, input[role="combobox"][aria-label="Search"]:visible').first
            if await box.count():
                await box.fill(otext if len(otext) > 2 else ""); await page.wait_for_timeout(500)
            opt = page.locator(f'[role="option"][id="{oid}"]:visible').first
        if not await opt.count():
            opt = page.locator('[role="option"]:visible', has_text=re.compile(r"^\s*" + re.escape(otext) + r"\s*$", re.I)).first
        if await opt.count():
            await opt.scroll_into_view_if_needed(timeout=3000); await opt.click(timeout=4000); await page.wait_for_timeout(400)
        else:
            await page.keyboard.press("Escape")
    except Exception:
        try: await page.keyboard.press("Escape")
        except Exception: pass
    got = await now()
    if got == oid:
        try: shown = re.sub(r"^\s*" + re.escape(f.get("label") or "") + r"\s*", "", (await btn.get_attribute("aria-label")) or "").strip()
        except Exception: shown = ""
        return shown or otext
    return None

async def click_radio(page, f, k):
    """Tick option k of a radio group (its label first: the input itself sits under the styled circle)."""
    if f.get("veteran"):
        grp = page.locator('form#job-application-form [data-bb="vet"]').first
        lab = grp.locator("label", has_text=re.compile(r"^\s*" + re.escape(f["opts"][k]) + r"\s*$", re.I)).first
        inp = lab.locator('input[type="radio"]').first
    else:
        val = f["ovals"][k]
        inp = form_loc(page, f'input[type="radio"][name="{f["name"]}"][value="{val}"]')
        lab = page.locator(f'form#job-application-form label:has(input[type="radio"][name="{f["name"]}"][value="{val}"])').first
    try:
        if await inp.is_checked(): return f["opts"][k]
        for tgt in (lab, inp):
            try:
                if await tgt.count():
                    await tgt.scroll_into_view_if_needed(timeout=2000); await tgt.click(timeout=3000); await page.wait_for_timeout(250)
                    if await inp.is_checked(): return f["opts"][k]
            except Exception: pass
        await inp.evaluate("(e)=>e.click()"); await page.wait_for_timeout(250)
        return f["opts"][k] if await inp.is_checked() else None
    except Exception:
        return None

async def tick_checkbox(page, f, want=True):
    inp = form_loc(page, f'input[type="checkbox"][name="{f["name"]}"]')
    lab = page.locator(f'form#job-application-form label:has(input[type="checkbox"][name="{f["name"]}"])').first
    try:
        if await inp.is_checked() == want: return True
        for tgt in (lab, inp):
            try:
                if await tgt.count():
                    await tgt.scroll_into_view_if_needed(timeout=2000); await tgt.click(timeout=3000); await page.wait_for_timeout(250)
                    if await inp.is_checked() == want: return True
            except Exception: pass
        await inp.evaluate("(e)=>e.click()"); await page.wait_for_timeout(250)
        return await inp.is_checked() == want
    except Exception:
        return False

async def upload(page, job, f, path, label):
    """A file field: the file goes to its hidden <input type=file> (the site stores it as a temporary attachment and puts
    its id in the field's hidden input). Confirmed by that id, or by the file name in the field's list."""
    name = os.path.basename(path)
    inp = page.locator(f'form#job-application-form [data-bb="file:{f["name"]}"]').first
    if not await inp.count():
        job.report["errors"].append(f"{label}: no file input found"); return None
    hidden = form_loc(page, f'input[type="hidden"][name="{f["name"]}"]')
    async def done():
        try:
            if await hidden.count() and (await hidden.evaluate("e=>e.value||''")).strip(): return True
        except Exception: pass
        return False
    if await done(): return name + " (already attached)"
    try:
        await inp.set_input_files(path)
    except Exception as e:
        job.report["errors"].append(f"{label} upload: {type(e).__name__}"); return None
    for _ in range(60):
        await page.wait_for_timeout(1000)
        if await done(): return name
        try:
            err = await inp.evaluate("""(f)=>{let e=f; for(let i=0;i<8&&e;i++) e=e.parentElement; const t=(e&&e.innerText)||''; const m=t.match(/(failed to upload[^\\n]*|upload failed[^\\n]*|not (an )?accepted[^\\n]*|too large[^\\n]*)/i); return m?m[0]:''}""")
            if err: job.report["errors"].append(f"{label} upload: {err[:160]}"); return None
        except Exception: pass
    return None

async def apply_decision(page, job, f, d):
    """Carry out a decision on the page; returns the value shown afterwards, '' (left empty on purpose) or None."""
    kind, cur, opts = f["kind"], f.get("val") or "", f.get("opts") or []
    act = d["act"]
    if act == "keep": return cur or None
    if act == "skip": return d.get("note", "")
    if act in ("leave", "none"): return cur if (cur and act == "none" and kind != "checkbox") else None
    if act == "text":
        v = d["val"]
        if cur and norm(cur) == norm(v): return cur
        loc = form_loc(page, f'textarea[name="{f["name"]}"]') if kind == "textarea" else form_loc(page, f'input[name="{f["name"]}"]')
        if not await loc.count(): return None
        return v if await fill_text(page, loc, v) else None
    if act == "date":
        loc = page.locator('form#job-application-form [data-bb="date"]').first
        if not await loc.count(): return None
        want = date_text(d["val"], f.get("placeholder"))
        if cur == want: return cur
        if not await fill_text(page, loc, want): return None
        try:
            got = await loc.input_value(); bad = (await loc.get_attribute("aria-invalid")) == "true"
        except Exception: got, bad = "", True
        return got if got == want and not bad else None
    if act == "pick":
        k = d["k"]
        if kind == "select":
            if cur and norm(cur) == norm(opts[k]): return cur
            return await choose_option(page, f, k)
        if kind == "radio": return await click_radio(page, f, k)
        if kind == "checkbox": return opts[k] if await tick_checkbox(page, f, True) else None
    if act == "check":
        return ("checked: " + (opts[0] if opts else f.get("label", ""))[:80]) if await tick_checkbox(page, f, True) else None
    if act == "file":
        if f.get("key") == "resumeFileId": return await upload(page, job, f, job.resume, "Resume")
        if f.get("key") == "coverLetterFileId":
            cl = P.get("cover_letter")
            if job.item.get("cover_letter") and cl and os.path.exists(cl): return await upload(page, job, f, cl, "Cover Letter")
            return ""   # not asked for this item: left empty
    return None

def filled(f):
    """The field holds an answer (as the page shows it)."""
    return bool((f.get("val") or "").strip())

async def fill_form(page, job, fields):
    """Answer every field of the form; an answer can reveal a follow-up ('Other' -> Please specify), so the form is read
    again until nothing new appears. Returns the required fields still empty."""
    tried = set()
    for _ in range(3):
        snap = await snapshot(page)
        fs = [f for f in with_values(fields, snap) if f["present"]]
        todo = [f for f in fs if f["key"] not in tried]
        # 'Other' follow-up boxes of multiple-choice questions ('customQuestionAnswers.multi_<id>_other'): never typed into
        # unless 'Other' is the answer, which the rules never pick; a required one is reported below
        if not todo: break
        for f in todo:
            tried.add(f["key"])
            key = f["label"] or f["key"]
            try:
                d = decide(job, f)
                if d["act"] == "leave":
                    job.why[key[:300]] = d["why"]; job.note("left_for_applicant", key[:200])
                    if f.get("val"): job.miss(f, why=d["why"] + f"; the form already shows {f['val'][:60]!r}: check it")
                elif d["act"] == "none" and d.get("rule"):
                    job.report.setdefault("no_matching_option", []).append({"label": key[:150], "rule": d["rule"]})
                elif d["act"] == "none" and d.get("why"):
                    job.why[key[:300]] = d["why"]
                if d.get("src") == "override": job.note("overrides_used", key[:120])
                v = await apply_decision(page, job, f, d)
                if v: job.ans(key if f.get("key") != "resumeFileId" else "Resume", v)
                elif d["act"] in ("text", "date", "pick", "check") or (d["act"] == "file" and f.get("key") == "resumeFileId"):
                    job.report["errors"].append(f"could not set {key[:70]!r} ({d['act']})")
                if d["act"] in ("none", "leave") and not f.get("req") and not v:
                    sends = " (left blank, BambooHR's page still sends it as 'no')" if f.get("qtype") in ("yes_no", "checkbox") else ""
                    job.note("optional_left_blank", key[:200] + (f" [{d.get('why')}]" if d.get("why") else " [no rule]") + sends)
            except Exception as e:
                job.report["errors"].append(f"{key[:60]}: {type(e).__name__}: {str(e)[:80]}")
        await page.wait_for_timeout(500)
    snap = await snapshot(page)
    if snap and snap.get("honeypot"):   # never filled by this filler; a value there would make the site drop the application
        job.report["errors"].append("the hidden honeypot field holds a value (not set by the filler)")
    missing = []
    for f in with_values(fields, snap):
        if f["present"] and f.get("req") and not filled(f): missing.append(f)
    # a required 'Other - please specify' box that appeared (only when 'Other' was picked by an override)
    for n, t in ((snap or {}).get("text") or {}).items():
        if n.endswith("_other") and t.get("vis") and not (t.get("value") or "").strip():
            base = next((x for x in fields if x["name"] == n[:-6]), None)
            if base and base.get("req"): missing.append({"label": (base["label"] + " - Please Specify")[:300], "kind": "text"})
    return missing

async def dump(page, job, tag):
    if not os.environ.get("BB_DUMP"): return
    try:
        await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_{tag}.png", full_page=True)
        h = await page.content()
        for s in (P.get("email"), P.get("phone"), re.sub(r"\D", "", P.get("phone") or "")[-10:] or None):
            if s: h = h.replace(s, "<REDACTED>")
        open(f"{OUT}/{job.tag}_{ATS}_{tag}.html", "w").write(h)
    except Exception: pass

CONFIRM = re.compile(r"your application was submitted successfully|thank you for (applying|your (job )?application|your interest|submitting)|thanks for applying|application (was |has been )?(successfully )?(submitted|received|sent)", re.I)

async def at_end(page, job, info):
    """The form is filled (or stopped early): the dry run ends with a screenshot; --submit sends the application only when
    no CAPTCHA is on the form, and waits for the site's own confirmation card."""
    shot = f"{OUT}/{job.tag}_{ATS}_dry.png"
    try: await page.screenshot(path=shot, full_page=True); job.report["screenshot"] = shot
    except Exception: pass
    await dump(page, job, "end")
    if "Resume" not in job.report["answers"] and not any("Resume" in u["label"] for u in job.report["unanswered"]):
        job.miss({"label": "Resume upload (no resume was attached)", "kind": "file"})   # never sent without the resume
    hits = await challenge(page)
    cap = list(hits)
    if info.get("recaptcha_required") and not any("reCAPTCHA" in h for h in cap):
        cap.append("reCAPTCHA checkbox required by the site (ATS_CAREERS_SITE_RECAPTCHA with a site key)")
    if cap:
        job.report["captcha_seen"] = True; job.report["captcha"] = cap
    n = len(job.report["unanswered"])
    if n:
        job.report["result"] = ("DRY RUN: " if not SUBMIT else "NOT SUBMITTED: ") + f"{n} required field(s) unanswered" + ("; reCAPTCHA checkbox before Submit" if cap else "")
        return
    if cap:
        job.report["result"] = "NOT SUBMITTED: captcha (" + "; ".join(cap)[:160] + " - every field is filled; the applicant ticks the box and submits)"
        return
    btn = page.locator('button[type="submit"][form="job-application-form"]:visible').first
    if not await btn.count():
        job.report["result"] = ("DRY RUN: " if not SUBMIT else "NOT SUBMITTED: ") + "no Submit Application button"; return
    if info.get("in_trial"):
        job.report["result"] = "NOT SUBMITTED: the company's BambooHR account is in trial (Submit is disabled)"; return
    if not SUBMIT:
        job.report["result"] = "DRY RUN: ready"; return
    job.report["submit_clicked"] = True
    sent = []
    page.on("response", lambda r: sent.append(r.status) if (r.request.method == "POST" and re.search(r"/careers/\d+/add(\?|$)", r.url)) else None)
    await btn.click(timeout=5000)
    for _ in range(60):
        await page.wait_for_timeout(1000)
        hits = await challenge(page)
        if hits:   # never solved, clicked or bypassed
            job.report["captcha_seen"] = True; job.report["captcha"] = hits
            await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_captcha.png", full_page=True)
            job.report["result"] = "NOT SUBMITTED: captcha"; return
        body = await text(page)
        if CONFIRM.search(body) and not await page.locator("form#job-application-form").count():
            job.report["submitted"] = True; job.report["result"] = re.sub(r"\s+", " ", CONFIRM.search(body).group(0))[:300]; job.report["confirmation_url"] = page.url
            job.report["add_status"] = sent[-1] if sent else None
            await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_submitted.png", full_page=True); return
        err = [t for t in await page.locator('[role="alert"]:visible, [data-fabric-component*="Message"]:visible, [aria-invalid="true"]:visible').all_inner_texts() if t.strip()]
        if sent and sent[-1] >= 400 or (err and not await page.locator('[data-fabric-component="Loader"]:visible').count() and _ > 5):
            job.report["errors"] += [re.sub(r"\s+", " ", e)[:200] for e in err[:6]] or [f"/add answered {sent[-1]}"]
            break
    await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_after_submit.png", full_page=True)
    job.report["result"] = "NOT SUBMITTED: no confirmation after Submit Application (it was clicked: check the site before any retry)"

def job_url(url):
    """(https://<host>/careers/<id>, host, id) from a posting URL (careers/<id>, careers/<id>/detail, ...)."""
    m = re.match(r"https?://([a-z0-9-]+\.bamboohr\.com)/careers/(\d+)", (url or "").strip(), re.I)
    if not m: return None, None, None
    host = m.group(1).lower()
    return f"https://{host}/careers/{m.group(2)}", host, m.group(2)

POSTING_NOTE = re.compile(r"\b(to apply,? (you )?(must|need to|should)|you must (complete|submit|fill)|required to (complete|submit)|please (complete|fill out|submit) (our|the|this))\b", re.I)
def posting_notes(desc_html):
    """'To apply, you must complete our Values Assessment Questionnaire here.' and its link: steps the applicant takes himself."""
    if not desc_html: return []
    out = []
    plain = re.sub(r"<[^>]+>", " ", re.sub(r"(?i)<br\s*/?>|</(p|div|li|h\d|tr)>", "\n", desc_html)).replace("\u00a0", " ")
    for line in plain.split("\n"):
        for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s+", " ", line)).strip()):
            if s and POSTING_NOTE.search(s) and s[:300] not in out: out.append(s[:300])
    for m in re.finditer(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', desc_html, re.I | re.S):
        href, txt = m.group(1), re.sub(r"<[^>]+>", "", m.group(2)).strip()
        around = re.sub(r"<[^>]+>", " ", desc_html[max(0, m.start() - 300):m.end() + 100])
        if re.search(r"questionnaire|assessment|survey|test\b|quiz|form|apply", txt + " " + around, re.I) and not re.search(r"bamboohr\.com/(privacy|terms)", href):
            item = f"link: {txt[:80]} -> {href[:200]}"
            if item not in out: out.append(item)
    return out[:6]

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
    info = {}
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
        url, host, jid = job_url(job.url)
        if not url:
            job.report["result"] = "ERROR: not a BambooHR posting URL (expected https://<company>.bamboohr.com/careers/<id>)"; return job.report
        # ---- host pauses (blocks.json), refusals earlier in this run, robots.txt
        if STOP_ALL:
            job.report["result"] = f"NOT SUBMITTED: a BambooHR host refused earlier in this run ({STOP_ALL[0]}): batch stopped"; return job.report
        if host in REFUSED:
            job.report["result"] = f"NOT SUBMITTED: {host} refused earlier in this run ({REFUSED[host]['code']}): host paused"; return job.report
        pz = paused(host)
        if pz:
            job.report["result"] = f"NOT SUBMITTED: {pz[0]} paused in blocks.json until " + time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(pz[1].get("until") or 0))) + f" (code {pz[1].get('code')})"; return job.report
        ok = await robots_ok(url)
        if host in REFUSED:
            job.report["result"] = f"NOT SUBMITTED: {host} refused robots.txt ({REFUSED[host]['code']}): host paused 1 h in blocks.json"; return job.report
        if ok is None:
            job.report["result"] = f"NOT SUBMITTED: robots.txt of {host} could not be read (nothing sent)"; return job.report
        if not ok:
            job.report["result"] = f"NOT SUBMITTED: robots.txt of {host} disallows {urlparse(url).path}"; return job.report
        job.report["robots"] = "allowed"
        # ---- the page (one load): the posting, its formFields and the reCAPTCHA settings come from the page's own requests
        ctx = await br.new_context(user_agent=UA, viewport={"width": 1280, "height": 1800}, locale="en-US", timezone_id="America/Los_Angeles")
        page = await ctx.new_page()
        if not SUBMIT:   # hard guard: a dry run can never send the application, whatever happens on the page
            async def _block(route):
                blocked.append(route.request.method + " " + route.request.url[:120]); await route.abort()
            await page.route(re.compile(r"/careers/\d+/add(\?|/|$)"), _block)
            async def _block_post(route):   # belt and braces: no other POST / PUT to the careers app either (uploads go to /ajax/files)
                if route.request.method not in ("GET", "HEAD", "OPTIONS"):
                    blocked.append(route.request.method + " " + route.request.url[:120]); await route.abort()
                else: await route.fallback()
            await page.route(re.compile(r"^https://[a-z0-9-]+\.bamboohr\.com/careers(/|\?|$)"), _block_post)
        seen = {}
        refusal = {}
        def _on_resp(resp):
            try:
                u = resp.url; h = urlparse(u).hostname or ""; st = resp.status; rt = resp.request.resource_type
                if re.search(r"/careers/\d+/detail", u) and st == 200: seen["detail"] = resp
                if re.search(r"/careers/company-info", u) and st == 200: seen["company"] = resp
                if not h.endswith(".bamboohr.com") or "bhrpendo" in h or refusal: return
                if (st in (429, 503) and rt in ("document", "xhr", "fetch", "script")) or (st in (401, 403, 406) and (rt == "document" or (rt in ("xhr", "fetch") and urlparse(u).path.startswith("/careers")))):
                    refusal.update(host=h, code=st, url=u[:160])
                    REFUSED[h] = {"code": st, "url": u[:160]}; record_pause(h, st, u)
                    if st in (429, 503): STOP_ALL.append(h)
            except Exception: pass
        page.on("response", _on_resp)
        await host_gap(host)
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        for _ in range(20):   # the app asks for the posting right after it loads
            await page.wait_for_timeout(500)
            if "detail" in seen and "company" in seen: break
        await page.wait_for_timeout(1500)
        await dismiss_cookies(page)
        if refusal:
            job.report["result"] = f"NOT SUBMITTED: {refusal['host']} refused ({refusal['code']} on {urlparse(refusal['url']).path}): paused 1 h in blocks.json"; return job.report
        if await challenge(page):
            job.report["captcha_seen"] = True; job.report["captcha"] = await challenge(page); job.report["result"] = "NOT SUBMITTED: captcha"; return job.report
        if urlparse(page.url).path.rstrip("/") != f"/careers/{jid}":
            job.report["result"] = "NOT SUBMITTED: job closed (BambooHR sends /careers/" + jid + " to the job list)"; job.report["redirect"] = page.url; return job.report
        detail = company = None
        try: detail = (await seen["detail"].json()).get("result") if "detail" in seen else None
        except Exception: detail = None
        try: company = (await seen["company"].json()).get("result") if "company" in seen else None
        except Exception: company = None
        if not detail:
            body = await text(page)
            if re.search(r"unable to load the job opening|something went wrong", body, re.I):
                job.report["result"] = "NOT SUBMITTED: the careers page could not load the posting"; return job.report
            job.report["result"] = "ERROR: the posting's details were not received from the page"; return job.report
        jo = detail.get("jobOpening") or {}
        job.report["date_posted"] = jo.get("datePosted")
        job.report["posting_status"] = jo.get("jobOpeningStatus")
        if str(jo.get("jobOpeningStatus") or "Open").lower() != "open":
            job.report["result"] = f"NOT SUBMITTED: job closed (status {jo.get('jobOpeningStatus')!r})"; return job.report
        sloc, mode = site_location(jo)
        job.report["site_location"] = sloc
        desc = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", jo.get("description") or "")).replace("\u00a0", " ")
        it2 = dict(item, loc=sloc or item.get("loc", ""), where={"Remote": "remote", "Hybrid": "hybrid", "On-site": "onsite"}.get(mode, item.get("where", "")))
        _lb = location_block(item.get("company", ""), job.url, it2["loc"], it2["where"], item.get("title", ""))
        if _lb:
            job.report["result"] = "NOT SUBMITTED: location (" + _lb + ")"; return job.report
        verdict, why = location_gate(it2, desc)
        job.report["location"] = why
        if verdict != "ok":
            job.report["result"] = f"NOT SUBMITTED: location ({why})"; return job.report
        notes = posting_notes(jo.get("description") or "")
        if notes: job.report["posting_notes"] = notes
        toggles = (await page.evaluate("()=>document.body.getAttribute('data-feature-toggles')||''")).split()
        info = {"recaptcha_toggle": "ATS_CAREERS_SITE_RECAPTCHA" in toggles, "recaptcha_sitekey": bool((company or {}).get("recaptchaSiteKey")), "in_trial": bool((company or {}).get("inTrial"))}
        info["recaptcha_required"] = info["recaptcha_toggle"] and info["recaptcha_sitekey"]
        job.report["site"] = {k: info[k] for k in ("recaptcha_toggle", "recaptcha_sitekey", "in_trial")}
        if jo.get("aiProcessingDisclosureEnabled"): job.note("review_notes", "the form shows BambooHR's AI-processing disclosure (information only)")
        # ---- the form
        ap = page.locator('[data-bi-id="careers-site-apply-button"]:visible').first
        if not await ap.count():
            job.report["result"] = "NOT SUBMITTED: no 'Apply for This Job' button on the posting"; return job.report
        await page.wait_for_timeout(random.uniform(1200, 2500))
        await ap.click(timeout=5000)
        for _ in range(30):
            await page.wait_for_timeout(500)
            if await page.locator("form#job-application-form input").count(): break
        if not await page.locator("form#job-application-form input").count():
            await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_error.png", full_page=True)
            job.report["result"] = "NOT SUBMITTED: the application form did not open"; return job.report
        await page.wait_for_timeout(2500)   # the reCAPTCHA box loads with the form
        fields = outline(detail.get("formFields"))
        job.report["form_fields"] = [{"label": f["label"][:120], "type": f["kind"], "required": f["req"]} for f in fields]
        if item.get("cover_letter") and not any(f["key"] == "coverLetterFileId" for f in fields): job.note("review_notes", "a cover letter was asked for, but this form has no Cover Letter upload")
        # the resume first (the site may take a moment to store it), then every other field
        fields.sort(key=lambda f: 0 if f["key"] == "resumeFileId" else 1)
        missing = await fill_form(page, job, fields)
        for f in missing: job.miss(f)
        if refusal:
            job.report["result"] = f"NOT SUBMITTED: {refusal['host']} refused ({refusal['code']} on {urlparse(refusal['url']).path}): paused 1 h in blocks.json"; return job.report
        log(job.tag, f"form filled: {len(job.report['answers'])} answers, unanswered {len(job.report['unanswered'])}")
        await at_end(page, job, info); return job.report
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
                job.report["errors"].append(f"a request to the application endpoint was blocked (dry run): {blocked[0]}")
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
            t0 = time.time()
            try: await asyncio.wait_for(run_one(br, item), timeout=JOB_TIMEOUT)
            except asyncio.TimeoutError:   # run_one's finally has normally printed the line already: exactly one line per item
                if item.get("tag") not in PRINTED:
                    print(json.dumps({"tag": item.get("tag"), "ats": ATS, "url": item.get("url"), "submitted": False, "result": f"NOT SUBMITTED: timed out after {JOB_TIMEOUT}s", "unanswered": [], "errors": ["job timeout"]}), flush=True)
            except Exception as e:
                if item.get("tag") not in PRINTED:
                    print(json.dumps({"tag": item.get("tag"), "ats": ATS, "url": item.get("url"), "submitted": False, "result": f"ERROR {type(e).__name__}: {str(e)[:200]}", "unanswered": [], "errors": [f"{type(e).__name__}"]}), flush=True)
            if n < len(q) - 1 and time.time() - t0 > 15:   # a gate stop opened no page: no need to wait
                g = random.uniform(*PACE); log("pace", f"waiting {int(g)}s before the next application"); await asyncio.sleep(g)
        await br.close()

if __name__ == "__main__":
    asyncio.run(main())
