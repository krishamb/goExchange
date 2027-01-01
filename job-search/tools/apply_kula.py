"""Kula career-site application filler: careers.kula.ai/<company>/<id>[-<slug>], guest apply (no account, no login).

usage: apply_kula.py <queue.json> [--submit] [--headed] [--pace MIN MAX] [--locations] [--probe-click]
  queue items: {"ats","url","tag","company","title","loc","where","jd","resume","row"}   (resume: exec | main | blockchain)
  optional per item: "answers": {"<label substring>": "<answer>" | [...]} - the applicant's own answers to questions the
  rules leave open (reported as unanswered by a dry run); they win over the rules. "cover_letter": true attaches the
  applicant's cover letter PDF in the optional Cover Letter field. "min_posted": "YYYY-MM-DD" stops the item when the
  posting's own datePosted is older.
  --locations: print the location-gate verdict of every queue item (one JSON line each) and exit; no browser is opened.
  --probe-click (dry run only): after filling, click "Apply for this position" exactly as --submit would, with the
  application POST still blocked at the network level (only the invisible reCAPTCHA v3 and FingerprintJS calls a real
  click makes are let through), and report whether the click reached the submit request (probe_click in the report).
env: KULA_JOB_TIMEOUT (s, default 600), KULA_DUMP=1 (save the form's screenshot + HTML in out/), JOBS_DIR, ME_JSON.

Host rules: the host's robots.txt is read before its first page (a disallowed page is never opened; careers.kula.ai
disallows only /api/ and /<company>/portal, and the bot opens no /api/ page itself: the form's own scripts call it), a
host paused in pipeline/blocks.json is skipped, and the first 401/403/406/429/503 from a *.kula.ai host stops the run
and records a one-hour pause there. One page load per posting.

Flow: the job page is read for the location gate (header "Workplace: Remote | Hybrid | On-site", JSON-LD jobLocationType
/ applicantLocationRequirements / jobLocation) and the posting date (JSON-LD datePosted), then its "Application form"
tab is opened (a client-side tab: the URL becomes .../apply/ without a new page load). The form is one page:
Preferred Location (shown when the job lists several offices), Personal Information (first / last name, e-mail, phone
with a country button, LinkedIn, website, Address = a place search "city, state or country" that must be picked from
Kula's list), Profile (Resume, optional Cover Letter), the company's custom questions (Yes/No radios, selects, text)
and the optional EEO block (race, gender, veteran status, disability). The form template is also server-rendered in
the page (form.static_fields / ats_custom_fields, site.after_submit_message) and is listed in the report. The resume is
uploaded as a file (PUT /api/upload-file); Kula's "Autofill from resume" box is never used. Every field is answered
from apply.py's reviewed rule tables (TEXT_RULES / CHOICE_RULES / tech_answer). A dry run (default) stops before "Apply
for this position", writes out/<tag>_kula_dry.png and out/<tag>_kula_report.json and lists what is missing. In a dry
run every write request is aborted at the network level except the resume upload, above all the submit:
POST https://careers.kula.ai/api/internal/ats_job_posts/<id>/application (JSON body type "ats_job_post.apply").

With --submit it clicks "Apply for this position" (no full-page screenshot just before it: in Chromium that left the next
click swallowed - 2026-12-23; the click must show an effect within 5 s, else it is made once more, nothing having been
sent). The "Action required!" badge on Profile after the upload is Kula's own empty error (setError("") in its upload
widget); the click's validation clears it. Kula runs Google reCAPTCHA v3 (a score, never a challenge) and
FingerprintJS on that click; a visible challenge (image grid, checkbox, hCaptcha, Turnstile, DataDome) is never touched:
the item is reported as "NOT SUBMITTED: captcha". Success: the URL gets ?applySuccess=true, the form is replaced by the
company's after_submit_message (Invoca: "Your application was submitted successfully. We will contact you for the next
steps.") and the submit POST answered 2xx; "submitted": true only then. A failure shows a toast ("Failed to apply" +
reason, e.g. "Application already exists"; "Application form has been updated"; "Something went wrong").
A required question with no rule is never guessed; AI-use certifications, human-verification questions, essays /
'why this company' questions and self-ratings are never answered (left for the applicant and reported). Source
questions: LinkedIn when offered. Contact details come from /root/jobs-private/me.json (email, phone) and
JOBS_DIR/profile.json at run time only, and are never logged.

Location rule (applicant, 2026-10-08, as apply_jobvite.py; NJ via apply.py's location_block): remote roles in the USA;
SF Bay Area roles in any work mode but never 5 days a week in the office; New York City hybrid; Los Angeles hybrid.
It is checked against the queue item before any page is opened, then against the posting's own page.

Output: one JSON line per item on stdout {"tag","ats","url","submitted","result","unanswered","errors"}; every other
log line goes to stderr."""
import asyncio, json, os, re, sys, time, random, datetime
import urllib.request, urllib.error
from urllib.parse import urlparse, urlsplit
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
JOB_TIMEOUT = int(os.environ.get("KULA_JOB_TIMEOUT", "600"))
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
ATS = "kula"
TZ = ZoneInfo("America/Los_Angeles")   # the browser context's time zone (today's-date fields)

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
    print(f"[{ATS}] note: apply.py's prior-application helper could not be loaded ({type(_e).__name__}); 'applied before' uses the generic rule", file=sys.stderr)

# ---- questions the shared tables phrase differently (as apply_jobvite.py's JV_CHOICE_RULES). Each line restates an applicant answer that apply.py already
# records (cited), so nothing new is decided here; they apply only when the shared tables have no rule for the label.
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

# ---- guards (never answered by the filler; the applicant answers these) - the reviewed set from apply_oraclecloud.py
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
VISA_STATUS_Q = re.compile(r"\b(based on|because of|by virtue of|derived from|depend\w* on|through|status as)\b.{0,60}\b(spouse|dependent|h-?1b|h-?4|l-?1|l-?2|f-?1|j-?1|opt|cpt|ead|tn|visa|asylum|refugee|daca|tps)\b", re.I)
COMMUTE_Q = re.compile(r"^(?!.*\b(willing to relocate|or relocate|able to relocate)\b).*\b(live|living|reside|residing|located|based)\b.{0,30}\b(within|in|near)\b.{0,50}\b(commut\w*|the office|office location|this location|job location|(the|our|designated|nearest)\b.{0,30}\b(office|hub|site|location))", re.I)
# 'can you work on site 5 days a week?': the applicant's location rule (2026-10-08) is never 5 days a week in an office, so a
# rule that says Yes is a conflict here (left for the applicant), in the Bay Area too
FIVE_DAYS_Q = re.compile(r"(5|five) days? (per|a|each|every) week|5 days/week|(5|five)[- ]days?[- ](on-?site|in[- ]office|in[- ]person|in the office)|\b5x\b|fully on-?site|100% (on-?site|in[- ]office)", re.I)
DISC = re.compile(r"non-?compete|non-?solicit|financial interest|conflict of interest|relatives?\b|family member|government official|convicted|felony|yes, i (have|had) (a |an )?(disabilit|relative|conflict|criminal|conviction)|^\s*i have a disability", re.I)
ACK = re.compile(r"i (have read|acknowledge|agree|understand|consent|certify|confirm|accept)|terms and conditions|privacy (notice|policy|statement)|^accept\*?$|by (selecting|checking|clicking)", re.I)
# the current employer's business with the hiring company (reseller / customer / partner / its staff on site): facts the
# applicant knows and the rules do not. Jobvite: 'Do you currently work with a Blackboard client or channel partner?'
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
# a label that says nothing on its own ('Choose One' under 'Pre-Employment request for Veteran Classification'): the
# section heading above it is the question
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

# ---- guards added for the 2026-12-23 brief ('never answer self-ratings, essays or "why this company" questions'): a
# free-text essay / why-us prompt and any self-rating are left for the applicant (an "answers" override still fills them)
ESSAY_Q = re.compile(r"^\s*(why\b|what (excites|interests|draws|attracts|motivates|inspires)\b|tell us\b|describe\b|explain\b|walk us through|how would you\b|what makes you\b|"
                     r"share (an|a|one|your) (example|story|experience|project|time)|please (describe|explain|elaborate|tell us|share (an|a|your) (example|story|experience|project)))|"
                     r"\bwhy (do you want|are you (interested|applying|excited)|would you like|this (role|company|position|team|opportunity)|(do you|would you) want to (join|work))|"
                     r"why .{0,60}\b(join|work (at|for|with)|interested in|apply(ing)? (to|for))\b|what motivates you|\bcover letter\b|anything else (you('d| would) like|we should|you want)|"
                     r"in (a few|\d+|one|two|three) (words|sentences|paragraphs)|\b(\d+|one|two|three)[- ](sentence|paragraph)\b|\bessay\b", re.I)
SELF_RATING = re.compile(r"\brate (your|yourself)\b|self[- ]?(rating|assess)|on a scale (of|from)|\bscale of (1|one)\b|how would you rate|how (proficient|strong|skilled) (are you|would you say)|"
                         r"proficiency (level|rating)|level of (expertise|proficiency)", re.I)

def log(tag, msg): print(f"[{ATS} {tag}] {msg}", file=sys.stderr, flush=True)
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
    if yn:   # 2026-12-18: the work-authorization masks still apply on a Yes/No list ('Yes, but I will require sponsorship', 'Yes - Permanent Resident': the applicant is a U.S. citizen)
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
    before' rule is passed over where it answers a different question ('experience in your current or former jobs
    protecting ...'): the next matching rule answers instead."""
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
    # 2026-12-23: apply.py's why-us rules return the sentinel "\x00WHY_US\x00", which its pick() maps to a written paragraph;
    # rules_value() does not, so the raw sentinel would be typed. Why-us / essay questions stay with the applicant here.
    if isinstance(v, str) and "\x00" in v: return None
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

# ---- the location gate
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

# ---- host rules: robots.txt (RFC 9309 matching, with * and $: Python's robotparser ignores both) and pipeline/blocks.json
BLK = os.path.join(os.path.dirname(HERE), "pipeline", "blocks.json")
REFUSAL = (401, 403, 406, 429, 503)
AGENT_TOKENS = ("claudebot", "claude-user", "claude-web", "claude", "anthropic-ai", "anthropic")   # groups naming an AI agent apply too
_ROBOTS = {}
REFUSED_HOSTS = {}   # host -> code, for the rest of this run

def host_paused(host):
    """'until ... (code N)' when pipeline/blocks.json holds a running pause for the host, else None."""
    try: b = json.load(open(BLK)).get(host) or {}
    except Exception: return None
    try:
        if float(b.get("until") or 0) > time.time() and "cleared" not in b:
            return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(b["until"]))) + f" (code {b.get('code')})"
    except Exception: pass
    return None

def pause_host(host, code, url):
    """A refusal: a one-hour pause for the host in pipeline/blocks.json (merged with the file on disk, atomic write)."""
    REFUSED_HOSTS[host] = code
    try: cur = json.load(open(BLK))
    except Exception: cur = {}
    old = cur.get(host) or {}
    try:
        if time.time() < float(old.get("until") or 0) and "cleared" not in old: return
    except Exception: pass
    cur[host] = {"until": time.time() + 3600, "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "note": f"apply_{ATS}.py: {code} on {str(url)[:160]} (one-hour pause)"}
    tmp = BLK + ".tmp%d" % os.getpid()
    try:
        with open(tmp, "w") as fh: json.dump(cur, fh, indent=1)
        os.replace(tmp, BLK)
    except Exception as e:
        print(f"[{ATS}] could not record the pause for {host} in blocks.json: {type(e).__name__}", file=sys.stderr, flush=True)

def _robots_groups(txt):
    groups, cur, agent_run = [], None, False
    for raw in (txt or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line: continue
        k, v = line.split(":", 1); k, v = k.strip().lower(), v.strip()
        if k == "user-agent":
            if cur is None or not agent_run:
                cur = {"agents": [], "rules": []}; groups.append(cur)
            cur["agents"].append(v.lower()); agent_run = True
        elif k in ("allow", "disallow"):
            agent_run = False
            if cur is not None and v: cur["rules"].append((k == "allow", v))
        else:
            agent_run = False   # sitemap / crawl-delay / content-signal lines carry no rule
    return groups

def _robots_rx(pat):
    end = pat.endswith("$"); body = pat[:-1] if end else pat
    return re.compile("^" + ".*".join(re.escape(x) for x in body.split("*")) + ("$" if end else ""))

def robots_verdict(groups, path):
    """(allowed, rule). The '*' group and every group naming an AI agent must allow the path; within a group the longest
    matching rule wins and Allow wins a tie (RFC 9309)."""
    for g in groups:
        if not ("*" in g["agents"] or any(t in a for a in g["agents"] for t in AGENT_TOKENS)): continue
        best = None
        for allow, pat in g["rules"]:
            if _robots_rx(pat).match(path) and (best is None or len(pat) > len(best[1]) or (len(pat) == len(best[1]) and allow)):
                best = (allow, pat)
        if best and not best[0]: return False, best[1]
    return True, None

def robots_check(host, urls):
    """None when robots.txt lets every URL be opened, else why the item stops. robots.txt is read once per host and run;
    a 401/403/406/429/503 on it is a refusal (one-hour pause); 404 / 410 means no rules; any other failure stops the item
    (a page is never opened without its robots.txt)."""
    if host not in _ROBOTS:
        req = urllib.request.Request(f"https://{host}/robots.txt", headers={"User-Agent": UA, "Accept": "text/plain,*/*;q=0.8"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                _ROBOTS[host] = ("ok", _robots_groups(r.read(512000).decode("utf-8", "replace")))
        except urllib.error.HTTPError as e:
            if e.code in REFUSAL:
                pause_host(host, e.code, f"https://{host}/robots.txt")
                _ROBOTS[host] = ("refused", e.code)
            elif e.code in (404, 410):
                _ROBOTS[host] = ("ok", [])
            else:
                _ROBOTS[host] = ("error", f"HTTP {e.code}")
        except Exception as e:
            _ROBOTS[host] = ("error", type(e).__name__)
    state, val = _ROBOTS[host]
    if state == "refused": return f"{host} refused robots.txt ({val}); host paused for one hour"
    if state == "error": return f"robots.txt of {host} could not be read ({val}); no page opened"
    for u in urls:
        sp = urlsplit(u)
        ok, rule = robots_verdict(val, (sp.path or "/") + (("?" + sp.query) if sp.query else ""))
        if not ok: return f"robots.txt of {host} disallows {sp.path} (rule {rule!r}); the page is not opened"
    return None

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
    """Cookie banners: strictly necessary cookies only. Never a button inside the application or consent form."""
    try:
        h = await page.evaluate_handle(r"""()=>{const re=/^(decline|decline all|reject|reject all|opt out|necessary only|only necessary.*|accept only necessary.*)$/i;
          return [...document.querySelectorAll('button, [role="button"]')].find(b=>!b.closest('form') && (b.offsetParent||b.getClientRects().length)
            && re.test(((b.innerText||'').trim()||b.getAttribute('aria-label')||'').replace(/\s+/g,' ').trim()))||null}""")
        el = h.as_element()
        if el:
            await el.click(timeout=2500); await page.wait_for_timeout(600); return True
    except Exception: pass
    return False

class Job:
    def __init__(self, item):
        self.item = item; self.tag = item["tag"]; self.url = item["url"]; self.title = item.get("title", "")
        self.report = {"tag": self.tag, "ats": ATS, "url": self.url, "company": item.get("company", ""), "title": self.title, "submitted": False, "result": "", "unanswered": [], "errors": [], "answers": {}}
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
    # 2026-11-09: typed initials sign an acknowledgement: the applicant's own (decide() leaves them; see ESIG there)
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
    """What to do with one field, from the rules (no page access; also used for the later-step preview).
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
            or (re.fullmatch(r"(full |legal |your |your full |full legal |legal full )?name", low) and re.search(r"signature|e-?sign|certif|attest|by typing", _sctx, re.I))):
        return {"act": "leave", "why": "e-signature: the applicant's own signature (never typed by the bot)"}
    # ---- a per-item "answers" override from the queue file ({"label substring": answer}): the applicant's own answer
    # (never used for the human checks and AI-use certifications above)
    ov = next((v for k, v in (job.item.get("answers") or {}).items() if k and k.lower() in q.lower()), None)
    if ov is None and kind not in ("checkbox", "radio", "select", "mselect") and re.search(G["_Q_OTHERS"], q, re.I):   # a reference, a manager, an emergency contact: until 2026-12-31 the applicant's own number went in
        return {"act": "leave", "why": "contact details of another person: not on file"} if f.get("req") else {"act": "skip"}
    if ov is None and EMPLOYER_REL.search(q):
        return {"act": "leave", "why": "about your current work's business with the hiring company: only you know it (an \"answers\" override can give it)"}
    if ov is None and SELF_RATING.search(q):
        return {"act": "leave", "why": "self-rating: always the applicant's own (never answered by the bot)"}
    if ov is not None:
        ovl = [ov] if isinstance(ov, str) else [str(x) for x in ov]
        if kind == "address": return {"act": "address", "val": ovl[0], "prefs": ovl, "src": "override"}
        if kind in ("text", "textarea", "tel", "number"): return {"act": "text", "val": ovl[0], "src": "override"}
        if kind == "date": return {"act": "date", "val": ovl[0], "src": "override"}
        if kind in ("select", "nselect", "radio") or (kind == "checkbox" and f.get("multi")):
            k = rank(opts, ovl, q)
            return {"act": "pick", "k": k, "src": "override"} if k is not None else {"act": "none", "why": "override matched no option"}
        if kind == "checkbox": return {"act": "check", "src": "override"} if re.match(r"\s*(yes|true|checked?|i agree|agree|i acknowledge)", ovl[0], re.I) else {"act": "skip"}
    # ---- a place search ('Search city, state or country', picked from the site's list): the applicant's own city
    if kind == "address":
        city, state = P.get("city") or "Santa Clara", P.get("state") or "California"
        state = {"CA": "California"}.get(state, state)
        return {"act": "address", "val": city, "prefs": [f"{city}, {state}, United States", f"{city}, {state}, USA", f"{city}, {state}, US", f"{city}, {state}", f"{city}, CA, USA", f"{city}, CA", city]}
    # ---- contact, address, e-signature
    cv = contact_value(f)
    if cv is not None and kind not in ("checkbox", "radio"):
        if cv == "": return {"act": "skip"}
        if kind in ("select", "nselect"):
            l2 = re.sub(r"\s*:\s*$", "", low)
            prefs = ["United States", "United States of America", "USA", "US"] if l2.startswith("country") else ["California", "CA"] if re.match(r"state|province|region", l2) else [cv]
            k = rank(opts, prefs, label)
            return {"act": "pick", "k": k} if k is not None else {"act": "none", "why": f"no option for {cv!r}"}
        if kind == "date": return {"act": "none"}
        return {"act": "text", "val": cv}
    if kind == "tel" or re.search(r"\b(cell|mobile|phone|telephone)\b", low) and kind in ("text", "number"):
        if re.search(r"\b(home|work|office|other|alternate|secondary|fax|business)\b", low) and not f.get("req"): return {"act": "skip"}
        return {"act": "text", "val": re.sub(r"\D", "", P["phone"])[-10:]}
    # ---- EEO / voluntary self-identification
    if kind in ("radio", "select", "nselect") and RACE_Q.search(q) and not re.search(r"hispanic or latino\??$", low):
        decl = [i for i, t in enumerate(opts) if DECLINE_OPT.search(t)]
        if decl: return {"act": "pick", "k": decl[0]}
    if kind == "checkbox" and f.get("multi") and RACE_Q.search(q):
        decl = [i for i, t in enumerate(opts) if DECLINE_OPT.search(t)]
        if decl: return {"act": "picks", "ks": decl[:1]}
        if not f.get("req"): return {"act": "skip", "note": "(declined: left blank)"}
    if kind == "checkbox" and not f.get("multi") and re.search(r"hispanic", " ".join(opts), re.I) and re.search(r"ethnic|hispanic", low + " " + (f.get("head") or "").lower()):
        return {"act": "skip", "note": "(not Hispanic or Latino: left blank)"}   # a lone 'Hispanic or Latino' box: unticked is the true answer
    # ---- single checkbox (e.g. a pre-screen 'I agree' box): an acknowledgement is ticked; a disclosure or opt-in never is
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
    if kind in ("select", "nselect", "radio", "checkbox", "mselect"):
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
        if (kind in ("checkbox", "mselect") and (f.get("multi") or kind == "mselect")) or (kind == "select" and f.get("multi")):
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
        if k is None: return {"act": "none", "rule": [str(x) for x in prefs[:6]]}
        return {"act": "pick", "k": k}
    # ---- dates
    if kind == "date":
        if TODAY_Q.search(low): return {"act": "date", "val": today_local().isoformat()}
        if START_DATE_Q.search(low):   # apply.py: 'Immediately (available to start right away)'; a few days out keeps the date valid (as apply_workday.py)
            job.note("derived", f"{label[:80]}: available immediately -> today + 3 days")
            return {"act": "date", "val": (today_local() + datetime.timedelta(days=3)).isoformat()}
        return {"act": "keep"} if cur else {"act": "none"}
    # ---- free text
    if kind in ("text", "textarea", "number"):
        if ESSAY_Q.search(q):
            return {"act": "leave", "why": "essay / 'why this company' question: the applicant's own words (never written by the bot)"}
        numeric = kind == "number" or bool(re.search(r"numeric|number only|numbers only|digits only|whole number", q, re.I))
        v = text_for(label, q) or (text_for(q, q) if q != label else None)
        if v == "__ASK__": return {"act": "keep"} if cur else ({"act": "leave", "why": "the rules leave this to you"} if f.get("req") else {"act": "skip"})   # the marker itself is never an answer (2026-12-31)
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
    """fill() only (never typing, never Enter: Enter in an input on the last step would send the application)."""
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


# ---- Kula: the form (form[data-testid="job-form"]): one block per field, [data-test-id] / [role=group] with its own label
FIELDS_JS = r"""()=>{
 const vis=e=>!!(e&&(e.offsetParent||e.getClientRects().length));
 const clean=s=>(s||'').replace(/\s+/g,' ').trim();
 const strip=s=>clean(s).replace(/\s*[*✱]+\s*$/,'').trim();
 document.querySelectorAll('[data-kl]').forEach(e=>e.removeAttribute('data-kl'));   // indices from an earlier read are stale
 const form=document.querySelector('form[data-testid="job-form"]');
 if(!form) return [];
 const hdrOf=g=>g.querySelector(':scope > label')||g.querySelector(':scope > legend')||g.querySelector(':scope > div > p')||g.querySelector(':scope > p');
 const owners=new Map();
 const ctrls=[...form.querySelectorAll('input,textarea,select')].filter(c=>c.type!=='hidden');
 for(const c of ctrls){
   let g=c.parentElement, own=null;
   while(g&&g!==form){ if(g.matches('[data-test-id],[role="group"],fieldset')&&hdrOf(g)&&vis(g)){own=g;break;} g=g.parentElement; }
   if(!own) continue;
   if(!owners.has(own)) owners.set(own,[]);
   owners.get(own).push(c);
 }
 const labOf=c=>{const l=c.id?document.querySelector('label[for="'+CSS.escape(c.id)+'"]'):null; return strip((l||c.closest('label')||c.parentElement||{}).innerText||'');};
 const out=[]; let i=0;
 for(const [g,cs] of owners){
   const h=hdrOf(g); const label=strip(h.innerText);
   const req=[...h.querySelectorAll('span')].some(s=>clean(s.innerText)==='*')||/[*✱]\s*$/.test(clean(h.innerText))||cs.some(c=>c.required||c.getAttribute('aria-required')==='true');
   const radios=cs.filter(c=>c.type==='radio'), cbs=cs.filter(c=>c.type==='checkbox');
   const rs=cs.find(c=>c.getAttribute('role')==='combobox'&&/^react-select/.test(c.id||''));
   const file=cs.find(c=>c.type==='file'), ta=cs.find(c=>c.tagName==='TEXTAREA'), sel=cs.find(c=>c.tagName==='SELECT');
   const inp=cs.find(c=>c.tagName==='INPUT'&&!['radio','checkbox','file'].includes(c.type)&&c.getAttribute('role')!=='combobox');
   const tid=g.getAttribute('data-test-id')||'';
   let kind='', opts=[], ids=[], val='', multi=false, rsid='', itype='', fileShown='';
   if(radios.length){ kind='radio'; opts=radios.map(labOf); ids=radios.map(c=>c.id); val=radios.filter(c=>c.checked).map(labOf).join('; '); }
   else if(cbs.length){ kind='checkbox'; opts=cbs.map(labOf); ids=cbs.map(c=>c.id); multi=cbs.length>1; val=cbs.filter(c=>c.checked).map(labOf).join('; ');
     if(!label&&cbs.length===1) {} }
   else if(rs){ kind='select'; rsid=rs.id.replace(/-input$/,'');
     const ph=document.getElementById(rsid+'-placeholder');
     const sv=g.querySelector('[class*="singleValue"],[class*="single-value"]');
     const mv=[...g.querySelectorAll('[class*="multiValue"],[class*="multi-value"]')].filter(x=>!x.parentElement.closest('[class*="multiValue"],[class*="multi-value"]'));
     multi=mv.length>0||!!g.querySelector('[class*="ValueContainer--is-multi"],[class*="value-container--is-multi"]');
     val=sv?clean(sv.innerText):(mv.length?mv.map(x=>clean(x.innerText)).join('; '):'');
     if(ph&&vis(ph)) val=''; }
   else if(file){ kind='file'; ids=[file.id]; fileShown=clean(g.innerText).slice(0,300); }
   else if(sel){ kind='nselect'; [...sel.options].forEach(o=>{ if(o.value!=='') {opts.push(clean(o.text)); ids.push(String(o.index));} });
     val=(sel.selectedIndex>=0&&sel.value!=='')?clean(sel.options[sel.selectedIndex].text):''; }
   else if(ta){ kind='textarea'; val=ta.value; }
   else if(inp){ itype=(inp.getAttribute('type')||'text').toLowerCase();
     if(tid==='location'||/search city|city, state/i.test(inp.getAttribute('placeholder')||'')) kind='address';
     else if(itype==='tel') kind='tel'; else if(itype==='date') kind='date'; else if(itype==='number'||inp.inputMode==='numeric') kind='number'; else kind='text';
     val=inp.value; if(inp.readOnly||inp.disabled) kind='readonly'; }
   else continue;
   g.setAttribute('data-kl',String(i));
   const help=[...g.querySelectorAll('[id$="-helptext"]')].map(x=>clean(x.innerText)).filter(Boolean).join(' ');
   const err=[...g.querySelectorAll('[class*="error"],[role="alert"],.chakra-form__error-message')].map(x=>clean(x.innerText)).filter(Boolean).join(' ');
   out.push({i,label,kind,req,opts,ids,val:clean(val),multi,rsid,itype,tid,fileShown,head:'',ctx:help.slice(0,600),err:err.slice(0,200)});
   i++;
 }
 return out;}"""
ROW = lambda i: f'[data-kl="{i}"]'
FIELD_KINDS = ("text", "textarea", "select", "nselect", "radio", "checkbox", "date", "tel", "number", "address", "readonly")
RS_OPTS_JS = r"""(p)=>[...document.querySelectorAll('[id^="'+p+'-option-"]')].map(o=>((o.innerText||'').split('\n').map(s=>s.trim()).filter(Boolean)[0]||''))"""
ROW_VALUE_JS = r"""(g)=>{const clean=s=>(s||'').replace(/\s+/g,' ').trim();
 const sv=g.querySelector('[class*="singleValue"],[class*="single-value"]'); if(sv) return clean(sv.innerText);
 const mv=[...g.querySelectorAll('[class*="multiValue"],[class*="multi-value"]')].filter(x=>!x.parentElement.closest('[class*="multiValue"],[class*="multi-value"]'));
 return mv.map(x=>clean(x.innerText)).join('; ');}"""
ADDR_OPTS_JS = r"""(g)=>{const sec=g.querySelector('section[role="dialog"]'); if(!sec) return [];
 return [...sec.querySelectorAll('p')].map(p=>(p.innerText||'').replace(/\s+/g,' ').trim()).filter(t=>t&&!/^(no options|keep typing|no options found|add and select)/i.test(t));}"""
KULA_URL = re.compile(r"^https?://(careers\.kula\.ai)/([^/?#]+)/(\d+)(-[^/?#]*)?", re.I)
SUBMIT_RE = re.compile(r"/api/internal/ats_job_posts/[^/?#]+/application(?:[/?#]|$)")
WRITE_OK = re.compile(r"^https://careers\.kula\.ai/api/upload-file(?:\?|$)")   # the resume upload: the only write a dry run lets through
KULA_HOST = re.compile(r"(^|\.)kula\.ai$", re.I)
# --probe-click (dry run only): click 'Apply for this position' as --submit does, with the application POST still blocked at
# the network level, to prove the click reaches the submit request. Only the calls a real click makes first are let
# through: Google reCAPTCHA v3 (invisible score, never a challenge) and Kula's FingerprintJS endpoint.
PROBE = "--probe-click" in sys.argv and not SUBMIT
PROBE_OK = re.compile(r"^https://(www\.google\.com/recaptcha/|www\.recaptcha\.net/recaptcha/|identification\.kula\.ai/)")
CLICK_REQ = re.compile(r"/recaptcha/(api2|enterprise)/(reload|clr)|^https://identification\.kula\.ai/|/api/internal/ats_job_posts/[^/?#]+/application(?:[/?#]|$)")
APPLY_BTN = 'form[data-testid="job-form"] button[data-testid="apply-button"]'
VIEWPORT = {"width": 1280, "height": 1800}

def kula_urls(url):
    """(host, account, job id, job page, apply tab URL) from a Kula job or apply URL; None if not a Kula job URL."""
    m = KULA_URL.match(url or "")
    if not m: return None
    host, acct, jid, slug = m.group(1).lower(), m.group(2), m.group(3), m.group(4) or ""
    base = f"https://{host}/{acct}/{jid}{slug}"
    return host, acct, jid, base, base + "/apply/"

async def fields(page):
    try: return await page.evaluate(FIELDS_JS)
    except Exception: return []

async def click_choice(page, cid, want=True):
    """Tick a radio / checkbox by its id (the label first: Chakra hides the input itself)."""
    inp = page.locator(f'[id="{cid}"]').first
    try:
        if await inp.is_checked() == want: return True
        for tgt in (page.locator(f'label[for="{cid}"]').first, inp):
            try:
                if await tgt.count():
                    await tgt.scroll_into_view_if_needed(timeout=2000); await tgt.click(timeout=3000); await page.wait_for_timeout(250)
                    if await inp.is_checked() == want: return True
            except Exception: pass
        await inp.evaluate("(e)=>e.click()"); await page.wait_for_timeout(250)
        return await inp.is_checked() == want
    except Exception:
        return False

async def rselect_options(page, f):
    """Open a react-select list and read its options (first line of each: race options carry a description line)."""
    p = f.get("rsid")
    if not p: return []
    inp = page.locator(f'[id="{p}-input"]').first
    for attempt in range(2):
        opts = await page.evaluate(RS_OPTS_JS, p)
        if opts: return opts
        try:
            if attempt == 0:
                await inp.scroll_into_view_if_needed(timeout=3000); await inp.click(timeout=3000)
            else:
                await inp.focus(); await page.keyboard.press("ArrowDown")   # opens the list; never Enter
        except Exception: pass
        for _ in range(12):
            await page.wait_for_timeout(200)
            opts = await page.evaluate(RS_OPTS_JS, p)
            if opts: return opts
    return []

async def rselect_close(page, f):
    try:
        if f.get("rsid") and await page.evaluate(RS_OPTS_JS, f["rsid"]):
            await page.keyboard.press("Escape"); await page.wait_for_timeout(200)
    except Exception: pass

async def rselect_pick(page, f, ks):
    """Click option(s) ks (indices into f['opts']) of a react-select; returns the value shown afterwards or None."""
    want = [f["opts"][k] for k in ks]
    for w in want:
        opts = await rselect_options(page, f)
        idx = next((i for i, o in enumerate(opts) if norm(o) == norm(w)), None)
        if idx is None: await rselect_close(page, f); return None
        try:
            await page.locator(f'[id^="{f["rsid"]}-option-"]').nth(idx).click(timeout=4000); await page.wait_for_timeout(400)
        except Exception:
            await rselect_close(page, f); return None
    await rselect_close(page, f)
    try: shown = await page.locator(ROW(f["i"])).first.evaluate(ROW_VALUE_JS)
    except Exception: shown = ""
    return shown if shown and all(norm(w) in norm(shown) for w in want) else None

async def set_address(page, job, f, d):
    """Kula's place search: type the city (no Enter), wait for Kula's list, click the option for the applicant's city."""
    row = page.locator(ROW(f["i"])).first
    inp = row.locator("input:not([type=hidden])").first
    cur = f.get("val") or ""
    if cur and rank([cur], d["prefs"], f["label"]) is not None and not f.get("err"): return cur
    try:
        await inp.scroll_into_view_if_needed(timeout=3000); await inp.click(timeout=3000)
        await inp.fill(""); await inp.press_sequentially(d["val"], delay=90)
    except Exception:
        return None
    opts = []
    for _ in range(24):   # 800 ms debounce + Kula's lookup
        await page.wait_for_timeout(500)
        try: opts = await row.evaluate(ADDR_OPTS_JS)
        except Exception: opts = []
        if opts: break
    if not opts:
        job.why[(f["label"] or "?")[:300]] = f"the place search listed nothing for {d['val']!r}"
        return None
    k = rank(opts, d["prefs"], f["label"])
    if k is None:
        job.report.setdefault("no_matching_option", []).append({"label": f["label"][:150], "rule": d["prefs"][:4], "options": opts[:8]})
        try: await inp.fill("")
        except Exception: pass
        return None
    try:
        await row.locator('section[role="dialog"] p').filter(has_text=re.compile("^\\s*" + re.escape(opts[k]) + "\\s*$")).first.click(timeout=4000)
        await page.wait_for_timeout(600)
        await inp.evaluate("(e)=>e.blur()"); await page.wait_for_timeout(400)
        got = (await inp.input_value()).strip()
        err = " ".join(t for t in await row.locator('[class*="error"], [role="alert"]').all_inner_texts() if t.strip())
        if norm(got) == norm(opts[k]) and not re.search(r"valid address|required", err, re.I): return got
    except Exception:
        pass
    return None

async def set_phone(page, f, digits):
    """The phone block: the country button must say United States (+1), then the number (10 digits) is filled."""
    row = page.locator(ROW(f["i"])).first
    btn = row.locator('button[aria-haspopup="listbox"]').first
    try:
        if await btn.count() and not re.search(r"united states", (await btn.get_attribute("aria-label")) or "", re.I):
            await btn.click(timeout=3000); await page.wait_for_timeout(600)
            opts = page.locator('[role="option"]')
            texts = await opts.all_inner_texts()
            k = next((i for i, t in enumerate(texts) if re.fullmatch(r"\W*united states\W*(\+\s*1)?\W*", t.strip(), re.I)), None)
            if k is None: await page.keyboard.press("Escape"); return None
            await opts.nth(k).click(timeout=3000); await page.wait_for_timeout(400)
            if not re.search(r"united states", (await btn.get_attribute("aria-label")) or "", re.I): return None
    except Exception:
        return None
    tel = row.locator('input[type="tel"]').first
    if not await fill_text(page, tel, digits): return None
    try:
        e = row.locator('input[type="hidden"][name$="e164"]').first
        e164 = (await e.input_value()) if await e.count() else ""
    except Exception: e164 = ""
    return digits if (not e164 or re.sub(r"\D", "", e164).endswith(digits)) else None

async def apply_decision(page, job, f, d):
    """Carry out a decision on the page; returns the value shown afterwards, '' (left empty on purpose) or None."""
    row = page.locator(ROW(f["i"])).first
    kind, cur, opts = f["kind"], f.get("val") or "", f.get("opts") or []
    act = d["act"]
    if act == "keep": return cur or None
    if act == "skip": return d.get("note", "")
    if act in ("leave", "none"): return cur if (cur and act == "none" and kind != "checkbox") else None
    if act == "address": return await set_address(page, job, f, d)
    if act == "text":
        v = d["val"]
        if cur and norm(cur) == norm(v): return cur
        if kind == "tel": return await set_phone(page, f, v)
        loc = row.locator("textarea").first if kind == "textarea" else row.locator("input:not([type=radio]):not([type=checkbox]):not([type=hidden]):not([type=file])").first
        return v if await fill_text(page, loc, v) else None
    if act == "date":
        if cur == d["val"]: return cur
        return d["val"] if await fill_text(page, row.locator("input:not([type=hidden])").first, d["val"]) else None
    if act == "pick":
        k = d["k"]
        if kind == "select": return await rselect_pick(page, f, [k])
        if kind == "nselect":
            try:
                s = row.locator("select").first
                await s.select_option(index=int(f["ids"][k])); await page.wait_for_timeout(250)
                return opts[k]
            except Exception: return None
        if kind in ("radio", "checkbox"): return opts[k] if await click_choice(page, f["ids"][k], True) else None
    if act == "picks":
        if kind == "select": return await rselect_pick(page, f, d["ks"])
        got = [opts[k] for k in d["ks"] if await click_choice(page, f["ids"][k], True)]
        return "; ".join(got) or None
    if act == "check":
        return ("checked: " + (opts[0] if opts else f.get("label", ""))[:80]) if f.get("ids") and await click_choice(page, f["ids"][0], True) else None
    return None

async def fill_form(page, job):
    """Answer every field; answers can reveal follow-up fields, so re-read until nothing new appears. Returns the fields
    still required and empty."""
    tried = set()
    def fkey(fs):   # (label, kind, n-th such field): indices shift when a follow-up field appears
        seen, out = {}, []
        for f in fs:
            k = (f["label"], f["kind"]); seen[k] = seen.get(k, 0) + 1
            out.append((f, k + (seen[k],)))
        return out
    for _ in range(4):
        fs = fkey([f for f in await fields(page) if f["kind"] in FIELD_KINDS])
        todo = [(f, k) for f, k in fs if k not in tried]
        if not todo: break
        for f, k in todo:
            tried.add(k)
            key = f["label"] or "?"
            try:
                if f["kind"] == "select" and norm(f["label"]) in job.report.get("_multi", []): f["multi"] = True   # the template says multi
                if f["kind"] == "select" and not f.get("opts"):
                    f["opts"] = await rselect_options(page, f)
                    if not f["opts"]: job.why[key[:300]] = "the list did not open (no options were read)"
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
                if f["kind"] == "select": await rselect_close(page, f)
                if v: job.ans(key, v)
                elif d["act"] in ("text", "date", "pick", "picks", "check", "address"):
                    job.report["errors"].append(f"could not set {key[:70]!r} ({d['act']})")
            except Exception as e:
                job.report["errors"].append(f"{key[:60]}: {type(e).__name__}: {str(e)[:80]}")
        await page.wait_for_timeout(600)
    missing = []
    for f in await fields(page):
        if f["kind"] in FIELD_KINDS and f["kind"] != "readonly" and f.get("req") and not f.get("val"):
            missing.append(f)
        elif f["kind"] == "file" and f.get("req") and not re.match(r"resume|cv\b|cover letter", f.get("label") or "", re.I):
            missing.append(dict(f, kind="file"))   # a required upload the applicant's files do not cover
    return missing

async def upload_file(page, job, fid, path, label):
    """A Profile upload (Resume / Cover Letter): set the file on the dropzone input, wait until the name is shown and
    'Uploading...' is gone; a toast ('Failed to upload file', 'File type not supported') is an error."""
    name = os.path.basename(path)
    inp = page.locator(f'form[data-testid="job-form"] input[type="file"][id="{fid}"]').first
    if not await inp.count(): return None
    grp = page.locator(f'form[data-testid="job-form"] [role="group"]:has(input[type="file"][id="{fid}"])').first
    try: await inp.set_input_files(path)
    except Exception as e:
        job.report["errors"].append(f"{label} upload: {type(e).__name__}"); return None
    ok = False
    for _ in range(60):
        await page.wait_for_timeout(1000)
        try: t = await grp.inner_text()
        except Exception: t = ""
        if name in t and not re.search(r"uploading", t, re.I): ok = True; break
        toast = " ".join(await page.locator('[role="status"], [role="alert"], .chakra-alert').all_inner_texts())
        if re.search(r"failed to upload|not supported|exceeds", toast, re.I):
            job.report["errors"].append(f"{label} upload: " + re.sub(r"\s+", " ", toast)[:160]); return None
    if not ok: return None
    try: t = await grp.inner_text()
    except Exception: t = ""
    if re.search(r"not supported|exceeds|failed", t, re.I):
        job.report["errors"].append(f"{label} upload: " + re.sub(r"\s+", " ", t)[:160]); return None
    return name

# ---- the posting itself: work mode, places and date (the page's own facts), and the server-rendered form template
POSTING_JS = r"""()=>{
 const ld=[...document.querySelectorAll('script[type="application/ld+json"]')].map(s=>{try{return JSON.parse(s.textContent)}catch(e){return null}}).filter(x=>x);
 const all=ld.flatMap(x=>Array.isArray(x)?x:(x['@graph']||[x]));
 const jp=all.find(x=>x&&/JobPosting/.test(String(x['@type']||'')))||null;
 const body=document.body?document.body.innerText:'';
 return {jp: jp?{title:jp.title, datePosted:jp.datePosted, validThrough:jp.validThrough, jobLocationType:jp.jobLocationType, employmentType:jp.employmentType,
   applicantLocationRequirements:jp.applicantLocationRequirements, jobLocation:jp.jobLocation, baseSalary:jp.baseSalary}:null,
   meta:(body.match(/Work type:[^\n]*/)||[''])[0], top:body.slice(0,1500)};}"""

def _places(jp):
    out = []
    locs = (jp or {}).get("jobLocation") or []
    for l in (locs if isinstance(locs, list) else [locs]):
        a = (l or {}).get("address") or {}
        if isinstance(a, dict):
            s = ", ".join(x for x in (a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry")) if x)
            if s: out.append(s)
    return out

def _countries(jp):
    r = (jp or {}).get("applicantLocationRequirements") or []
    return [str((x or {}).get("name") or "") for x in (r if isinstance(r, list) else [r]) if isinstance(x, dict)]

def posting_facts(pf):
    """{"workplace","where","places","countries","date_posted","salary",...} from the page's header line and JSON-LD."""
    jp, meta = pf.get("jp") or {}, pf.get("meta") or ""
    m = re.search(r"Workplace:\s*([A-Za-z][A-Za-z -]*?)\s*(?:·|$)", meta)
    wp = (m.group(1).strip() if m else "")
    where = "remote" if re.search(r"remote", wp, re.I) else "hybrid" if re.search(r"hybrid", wp, re.I) else "onsite" if re.search(r"on-?site|office", wp, re.I) else ""
    if not where and str(jp.get("jobLocationType") or "").upper() == "TELECOMMUTE": where = "remote"
    sal = ""
    bs = jp.get("baseSalary") or {}
    if isinstance(bs, dict) and isinstance(bs.get("value"), dict):
        v = bs["value"]; sal = f"{bs.get('currency') or ''} {v.get('minValue')}-{v.get('maxValue')} / {v.get('unitText') or ''}".strip()
    dp = str(jp.get("datePosted") or "")[:10]
    return {"workplace": wp or None, "where": where or None, "job_location_type": jp.get("jobLocationType"), "places": _places(jp), "countries": _countries(jp),
            "date_posted": dp or None, "valid_through": jp.get("validThrough"), "salary": sal or None, "employment_type": jp.get("employmentType"), "header": meta[:300]}

def _json_at(t, i):
    """The JSON object / array starting at t[i] ('{' or '['), or None."""
    if i < 0 or i >= len(t) or t[i] not in "{[": return None
    depth = 0; instr = False; esc = False
    for k in range(i, len(t)):
        ch = t[k]
        if instr:
            if esc: esc = False
            elif ch == "\\": esc = True
            elif ch == '"': instr = False
            continue
        if ch == '"': instr = True
        elif ch in "{[": depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                try: return json.loads(t[i:k + 1])
                except Exception: return None
    return None

def rsc_text(html):
    """The Next.js flight payload of the page (self.__next_f.push([1,"..."]) chunks, decoded and joined)."""
    parts = []
    for m in re.finditer(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', html or ""):
        try: parts.append(json.loads(m.group(1)))
        except Exception: pass
    return "".join(parts)

def kula_template(html):
    """{form, eeoc, site, offices} as server-rendered for the job page (Kula's ats_form_template), or {}."""
    t = rsc_text(html) or ""
    out = {}
    i = t.find('"form":{"static_fields"')
    if i < 0: return out
    out["form"] = _json_at(t, i + len('"form":'))
    for key in ("eeoc", "site", "offices"):
        j = t.find(f'"{key}":', i)
        if j >= 0: out[key] = _json_at(t, j + len(f'"{key}":'))
    return out

def template_outline(tpl):
    """[{label, kind, req, multi, section}] of the template: static fields, then the custom questions, then EEO."""
    out = []
    form = tpl.get("form") or {}
    for sec in form.get("static_fields") or []:
        for x in sec.get("fields") or []:
            out.append({"label": x.get("label"), "kind": x.get("type"), "req": bool(x.get("required")), "section": sec.get("label")})
    groups = form.get("field_groups") or {}
    for x in form.get("ats_custom_fields") or []:
        out.append({"label": x.get("label"), "kind": x.get("kind"), "req": bool(x.get("required")), "multi": bool(x.get("multi")),
                    "section": groups.get(str(x.get("field_group_idx"))) or "custom", "auto_reject": bool(x.get("ats_auto_rejection_rules"))})
    ee = tpl.get("eeoc") or {}
    if ee.get("enabled"):
        for k, lab in (("include_race", "Race or ethnicity"), ("include_gender", "Gender"), ("include_veteran_status", "Veteran Status"), ("include_disability_status", "Disability Status")):
            if ee.get(k): out.append({"label": lab, "kind": "eeoc", "req": False, "section": "EEO"})
    if len(tpl.get("offices") or []) > 1:
        out.insert(0, {"label": "Preferred Location", "kind": "office", "req": True, "section": "office", "options": [o.get("name") for o in tpl["offices"]][:20]})
    return out

async def dump(page, job, tag):
    if not os.environ.get("KULA_DUMP"): return
    try:
        await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_{tag}.png", full_page=True)
        h = (await page.content()).replace(P["email"], "<EMAIL>")
        d = re.sub(r"\D", "", P.get("phone") or "")
        if len(d) >= 10: h = h.replace(d[-10:], "<PHONE>")
        open(f"{OUT}/{job.tag}_{ATS}_{tag}.html", "w").write(h)
    except Exception: pass

FIELD_ERR_JS = r"""()=>{const vis=e=>!!(e&&(e.offsetParent||e.getClientRects().length));
 const f=document.querySelector('form[data-testid="job-form"]'); if(!f) return [];
 return [...f.querySelectorAll('.chakra-form__error-message, [id$="-feedback"], [role="alert"], [class*="error"]')].filter(vis).map(e=>(e.innerText||'').replace(/\s+/g,' ').trim()).filter(Boolean).slice(0,12);}"""
async def field_errors(page):
    try: return list(dict.fromkeys(await page.evaluate(FIELD_ERR_JS)))
    except Exception: return []

CONFIRM = re.compile(r"thank you for (applying|your (job )?application|your interest|submitting)|thanks for applying|application (was |has been )?(successfully )?(submitted|received|sent)|"
                     r"we('ve| have) received your application|successfully (applied|submitted)|your application is (complete|on its way)", re.I)

async def click_apply(page, job, st):
    """Click 'Apply for this position' so that Kula's handler really runs; returns the attempt that registered (1, 2) or 0.
    2026-12-23 (main session's --submit run, reproduced in a blocked dry run): right after a full-page screenshot the real
    mouse click was swallowed - no validation, no reCAPTCHA, no POST, no error. So no full-page capture is taken before
    the click, the viewport is re-applied and the button re-scrolled, and the click must show an effect within 5 s (a
    reCAPTCHA / FingerprintJS / submit request, the button turning busy, a field message, the badge clearing); if nothing
    at all happened, nothing was sent, and the click is made once more (Kula also ignores a click while submitting)."""
    btn = page.locator(APPLY_BTN).first
    async def badges():
        try: return await page.locator('form[data-testid="job-form"] .error:visible').count()
        except Exception: return -1
    for attempt in (1, 2):
        try:
            await page.set_viewport_size(VIEWPORT); await page.wait_for_timeout(700)
            await btn.scroll_into_view_if_needed(timeout=3000); await page.wait_for_timeout(400)
        except Exception: pass
        n0, b0 = len(st["click_reqs"]), await badges()
        if not st.get("t_click"): st["t_click"] = time.time()
        await btn.click(timeout=5000)
        for _ in range(10):
            await page.wait_for_timeout(500)
            if len(st["click_reqs"]) > n0 or st["blocked"] and any("[the application submit]" in b for b in st["blocked"]): return attempt
            try:
                if not await btn.count() or (await btn.inner_text()).strip() != "Apply for this position" or await btn.is_disabled(): return attempt
            except Exception: return attempt
            if await badges() != b0: return attempt
            if [t for t in await field_errors(page) if not re.fullmatch(r"action required!?", t, re.I)]: return attempt
        job.report.setdefault("click_notes", []).append(f"click {attempt}: no effect within 5 s (no request, no change on the page)")
    return 0

async def at_end(page, job, st):
    """The form is filled (or stopped early): the dry run ends with a screenshot; --submit clicks 'Apply for this position'
    and waits for Kula's own confirmation."""
    shot = f"{OUT}/{job.tag}_{ATS}_dry.png"
    clicking = SUBMIT or PROBE
    try:   # before a click only the viewport is captured: a full-page capture leaves the next click swallowed (see click_apply)
        await page.screenshot(path=shot, full_page=not clicking); job.report["screenshot"] = shot
    except Exception: pass
    if not clicking: await dump(page, job, "end")
    if "Resume" not in job.report["answers"] and not any("Resume" in u["label"] for u in job.report["unanswered"]):
        job.miss({"label": "Resume upload (no resume was attached)", "kind": "file"})   # never sent without the resume
    if job.report["unanswered"]:
        job.report["result"] = ("DRY RUN: " if not SUBMIT else "NOT SUBMITTED: ") + f"{len(job.report['unanswered'])} required field(s) unanswered"
        return
    btn = page.locator('form[data-testid="job-form"] button[data-testid="apply-button"]').first
    if not await btn.count() or not await btn.is_visible():
        job.report["result"] = ("DRY RUN: " if not SUBMIT else "NOT SUBMITTED: ") + "the 'Apply for this position' button was not found"; return
    if await btn.is_disabled():
        job.report["result"] = ("DRY RUN: " if not SUBMIT else "NOT SUBMITTED: ") + "the 'Apply for this position' button is disabled"; return
    if await challenge(page):
        job.report["captcha_seen"] = True; job.report["result"] = "NOT SUBMITTED: captcha"; return
    w = await field_errors(page)
    if w:   # 'Action required!' on Profile after the upload: Kula's upload widget sets an empty error that the click's validation clears
        job.report["page_warnings"] = w
    if not SUBMIT and not PROBE:
        job.report["result"] = "DRY RUN: ready"; return
    if PROBE:   # the click with the submit request blocked at the network level
        att = await click_apply(page, job, st)
        for _ in range(40):
            if any("[the application submit]" in b for b in st["blocked"]): break
            await page.wait_for_timeout(500)
        sub = next((b for b in st["blocked"] if "[the application submit]" in b), None)
        job.report["probe_click"] = {"registered_on_attempt": att, "click_requests": st["click_reqs"][:12], "submit_blocked": sub, "console_errors": st["console"][:8],
                                     "messages_after": [t for t in await field_errors(page) if not re.fullmatch(r"action required!?", t, re.I)][:6]}
        try: await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_probe.png", full_page=True)
        except Exception: pass
        job.report["result"] = ("DRY RUN: ready; the probe click reached the submit request (blocked at the network level)" if sub else
                                "DRY RUN: the probe click did NOT reach the submit request" + (" (the click did not register)" if not att else " (see probe_click)"))
        return
    st["msg"] = ((job.report.get("confirmation") or {}).get("text") or "").strip()
    job.report["submit_clicked"] = True
    att = await click_apply(page, job, st)
    job.report["click_registered_on_attempt"] = att
    if not att:
        try: await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_after_submit.png", full_page=True)
        except Exception: pass
        job.report["result"] = "NOT SUBMITTED: the click on 'Apply for this position' did not register (twice; no request was sent)"; return
    for n in range(90):
        await page.wait_for_timeout(1000)
        try:
            if await _submit_step(page, job, st, n): return
        except _Stop:
            break
        except Exception:
            continue   # the page is changing under the check: look again
    await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_after_submit.png", full_page=True)
    job.report["result"] = "NOT SUBMITTED: no confirmation after 'Apply for this position' (it was clicked: check the site before any retry)"

class _Stop(Exception): pass

async def _submit_step(page, job, st, n):
    """One look, n seconds after the submit click: True when the item is finished (submitted, or a captcha shown), _Stop
    after a failure was recorded in the report, None to keep waiting."""
    hits = await challenge(page)
    if hits:   # never solved, clicked or bypassed
        job.report["captcha_seen"] = True; job.report["captcha"] = hits
        await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_captcha.png", full_page=True)
        job.report["result"] = "NOT SUBMITTED: captcha"; return True
    msg = st.get("msg") or ""
    body = await text(page)
    gone = not await page.locator('form[data-testid="job-form"]').count()
    said = (msg and norm(msg)[:60] in norm(body)) or CONFIRM.search(body)
    sr = st.get("submit_status")
    if "applySuccess=true" in page.url and gone and said and (sr is None or 200 <= sr < 300):
        job.report["submitted"] = True; job.report["result"] = re.sub(r"\s+", " ", msg or body)[:300]; job.report["confirmation_url"] = page.url
        await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_submitted.png", full_page=True); return True
    toast = [re.sub(r"\s+", " ", t).strip() for t in await page.locator('[role="status"], [role="alert"], .chakra-alert').all_inner_texts()]
    toast = [t for t in toast if re.search(r"failed|went wrong|has been updated|already|error|invalid", t, re.I)]
    if toast:
        job.report["errors"] += toast[:4]; raise _Stop()
    if sr is not None and sr >= 400 and n > 3:
        job.report["errors"].append(f"the submit answered HTTP {sr}"); raise _Stop()
    if not st.get("submit_sent") and n >= 30:   # no POST 30 s after a registered click: Kula's own validation stopped it (field messages)
        ferr = [t for t in await field_errors(page) if not re.fullmatch(r"action required!?", t, re.I)]
        job.report["errors"] += (ferr[:6] or ["the submit request was never sent"]); raise _Stop()
    return None

async def open_form(page):
    """The 'Application form' tab (client-side; the URL becomes .../apply/). Never the form's own submit button."""
    form = page.locator('form[data-testid="job-form"]').first
    async def shown():   # the inactive tab panel keeps the form in the DOM, hidden
        try: return await form.count() > 0 and await form.is_visible()
        except Exception: return False
    if await shown(): return True
    tab = page.get_by_role("tab", name=re.compile(r"^\s*application form\s*$", re.I))
    try:
        if await tab.count():
            await tab.first.click(timeout=5000)
        else:   # the details panel's 'Apply for this position' button: outside the form, it only switches the tab
            h = await page.evaluate_handle(r"""()=>[...document.querySelectorAll('button')].find(b=>/apply for this position/i.test(b.innerText||'')&&!b.closest('form')&&b.getAttribute('data-testid')!=='apply-button')||null""")
            el = h.as_element()
            if el: await el.click(timeout=5000)
    except Exception:
        pass
    for _ in range(30):
        await page.wait_for_timeout(500)
        if await shown(): return True
    return False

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
    st = {"blocked": [], "refused": None, "submit_status": None, "submit_sent": False, "t_click": None, "click_reqs": [], "console": []}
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
        u = kula_urls(job.url)
        if not u:
            job.report["result"] = "ERROR: not a Kula job URL (expected https://careers.kula.ai/<company>/<id>[-slug])"; return job.report
        host, acct, jid, job_url, apply_url = u
        job.report["submit_endpoint"] = f"POST https://{host}/api/internal/ats_job_posts/{jid}/application"
        if host in REFUSED_HOSTS:
            job.report["result"] = f"NOT SUBMITTED: {host} refused earlier in this run ({REFUSED_HOSTS[host]}); paused for one hour"; return job.report
        pz = host_paused(host)
        if pz:
            job.report["result"] = f"NOT SUBMITTED: {host} is paused in blocks.json until {pz}"; return job.report
        rb = robots_check(host, [job_url, apply_url])
        if rb:
            job.report["result"] = "NOT SUBMITTED: " + rb; return job.report
        ctx = await br.new_context(user_agent=UA, viewport={"width": 1280, "height": 1800}, locale="en-US", timezone_id="America/Los_Angeles", service_workers="block")
        page = await ctx.new_page()
        async def _guard(route):
            req = route.request
            try:
                meth, url = req.method, req.url
                hdr = {k.lower() for k in (req.headers or {})}
                is_submit = bool(SUBMIT_RE.search(url)) or "next-action" in hdr
                if not is_submit and meth not in ("GET", "HEAD", "OPTIONS") and not WRITE_OK.match(url):
                    try: body = req.post_data_buffer or b""
                    except Exception: body = b""
                    is_submit = b"ats_job_post.apply" in body
                if not SUBMIT and (is_submit or (meth not in ("GET", "HEAD", "OPTIONS") and not WRITE_OK.match(url) and not (PROBE and PROBE_OK.match(url)))):
                    st["blocked"].append(f"{meth} {url[:140]}" + (" [the application submit]" if is_submit else ""))
                    await route.abort(); return
            except Exception:
                if not SUBMIT:   # a dry run fails closed
                    try: await route.abort()
                    except Exception: pass
                    return
            await route.continue_()
        await page.route("**/*", _guard)
        def _on_resp(resp):
            try:
                h = (urlsplit(resp.url).hostname or "").lower()
                if resp.status in REFUSAL and KULA_HOST.search(h) and resp.request.resource_type in ("document", "xhr", "fetch") and not st["refused"]:
                    st["refused"] = (h, resp.status, resp.url[:160])
                if SUBMIT_RE.search(resp.url) and resp.request.method == "POST": st["submit_status"] = resp.status
            except Exception: pass
        page.on("response", _on_resp)
        def _on_req(r):
            if SUBMIT_RE.search(r.url) and r.method == "POST": st["submit_sent"] = True
            if st.get("t_click") and CLICK_REQ.search(r.url): st["click_reqs"].append({"t": round(time.time() - st["t_click"], 2), "method": r.method, "url": r.url[:90]})
        page.on("request", _on_req)
        page.on("console", lambda msg: st["console"].append(msg.text[:200]) if msg.type == "error" and st.get("t_click") and len(st["console"]) < 20 else None)
        page.on("pageerror", lambda e: st["console"].append("pageerror: " + str(e)[:200]) if len(st["console"]) < 20 else None)
        def _refused():
            if not st["refused"]: return False
            h, code, url = st["refused"]; pause_host(h, code, url)
            job.report["refused"] = {"host": h, "code": code}
            job.report["result"] = f"NOT SUBMITTED: {h} answered {code}; host paused for one hour"
            return True
        # ---- the job page: open / closed, work mode, places, date
        await page.goto(job_url, wait_until="domcontentloaded", timeout=60000); await page.wait_for_timeout(3000)
        if _refused(): return job.report
        await dismiss_cookies(page)
        body = await text(page)
        if re.search(r"this job is no longer available|job (posting )?(is )?(closed|expired|not found)|page (you are looking for )?(doesn.t|does not) exist", body, re.I) or not KULA_URL.match(page.url):
            job.report["result"] = "NOT SUBMITTED: job closed"; job.report["redirect"] = page.url; return job.report
        pf = posting_facts(await page.evaluate(POSTING_JS))
        job.report["posting"] = pf
        if pf.get("where"):   # the page's own work mode and places decide the location gate
            it2 = dict(item, where=pf["where"], loc=("Remote - " if pf["where"] == "remote" else "") + "; ".join(pf.get("places") or []) + ((" (" + ", ".join(pf["countries"]) + ")") if pf.get("countries") else ""))
            lb2 = location_block(item.get("company", ""), job.url, it2["loc"], it2["where"], item.get("title", ""))
            if lb2:
                job.report["result"] = "NOT SUBMITTED: location (" + lb2 + ")"; return job.report
            if pf["where"] == "remote" and pf.get("countries") and not any(US_RE.search(c) for c in pf["countries"]):
                job.report["result"] = "NOT SUBMITTED: location (remote, applicants from " + ", ".join(pf["countries"])[:80] + ")"; return job.report
            verdict, why = location_gate(it2, body)
        else:
            verdict, why = location_gate(item, body)
        job.report["location"] = why
        if verdict != "ok":
            job.report["result"] = f"NOT SUBMITTED: location ({why})"; return job.report
        if item.get("min_posted") and pf.get("date_posted") and pf["date_posted"] < str(item["min_posted"]):
            job.report["result"] = f"NOT SUBMITTED: posted {pf['date_posted']}, before {item['min_posted']}"; return job.report
        html = await page.content()
        tpl = kula_template(html)
        if tpl.get("form"):
            job.report["form_outline"] = template_outline(tpl)
            job.report["_multi"] = [norm(x["label"]) for x in job.report["form_outline"] if x.get("multi")]
        msg = ((tpl.get("site") or {}).get("after_submit_message") or "").strip()
        job.report["confirmation"] = {"url_param": "applySuccess=true", "text": msg or None, "submit_ok": "HTTP 2xx from " + job.report["submit_endpoint"]}
        # ---- the 'Application form' tab
        await page.wait_for_timeout(random.uniform(1200, 2500))
        if not await open_form(page):
            await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_error.png", full_page=True)
            job.report["result"] = "NOT SUBMITTED: the application form did not open"; return job.report
        await page.wait_for_timeout(1500)
        if _refused(): return job.report
        if await challenge(page):
            job.report["captcha_seen"] = True; job.report["result"] = "NOT SUBMITTED: captcha"; return job.report
        if not [f for f in await fields(page) if f["kind"] in FIELD_KINDS + ("file",)]:
            await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_error.png", full_page=True)
            job.report["result"] = "NOT SUBMITTED: the application form showed no fields"; return job.report
        html = await page.content()
        job.report["recaptcha_v3"] = bool(re.search(r"recaptcha/(api|enterprise)\.js\?render=|grecaptcha-badge|size=invisible", html))
        job.report["fingerprintjs"] = bool(re.search(r"fpjscdn\.net|fpPromise", html))
        notes = [t for t in re.findall(r">([^<>]{0,40}uses AI to[^<>]{0,200})<", html)][:2]
        if notes: job.report["notices"] = [re.sub(r"\s+", " ", n).strip() for n in notes]
        # ---- uploads first (nothing else is prefilled from them), then every field
        rn = await upload_file(page, job, "resume", job.resume, "resume")
        if rn: job.ans("Resume", rn)
        else: job.miss({"label": "Resume upload (not confirmed on the page)", "kind": "file"})
        if item.get("cover_letter") and P.get("cover_letter") and os.path.exists(P["cover_letter"]):
            cn = await upload_file(page, job, "cover_letter", P["cover_letter"], "cover letter")
            if cn: job.ans("Cover Letter", cn)
        if _refused(): return job.report
        missing = await fill_form(page, job)
        for f in missing: job.miss(f)
        log(job.tag, f"form filled: answered {len(job.report['answers'])}, unanswered {len(job.report['unanswered'])}")
        if _refused(): return job.report
        await at_end(page, job, st)
        return job.report
    except asyncio.CancelledError:   # the per-job timeout: the finally below still prints this item's one JSON line
        if not job.report["submitted"]:
            job.report["result"] = (f"NOT SUBMITTED: timed out after {JOB_TIMEOUT}s" + (" after 'Apply for this position' was clicked (check the site before any retry)" if job.report.get("submit_clicked") else ""))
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
            if st.get("click_reqs") and "probe_click" not in job.report: job.report["click_requests"] = st["click_reqs"][:12]
            if st.get("console") and "probe_click" not in job.report: job.report["console_errors"] = st["console"][:8]
        except Exception: pass
        try:
            if st["blocked"]:
                job.report["blocked_requests"] = st["blocked"][:20]
                if any("[the application submit]" in b for b in st["blocked"]) and not PROBE:
                    job.report["errors"].append("the application submit request was blocked (dry run): " + next(b for b in st["blocked"] if "[the application submit]" in b)[:120])
        except Exception: pass
        job.report.pop("_multi", None)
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
