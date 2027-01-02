#!/usr/bin/env python3
"""Generic job-application filler/submitter for Lever, Greenhouse, Ashby and Wellfound.
Usage: python3 job-search/tools/apply.py <lever|greenhouse|ashby|wellfound> <url> <tag> [--submit] [--answers file.json]
Profile/credentials are read from JOBS_DIR (default: session scratchpad), never from this repo.
"""
import asyncio, sys, json, os, re, time
from playwright.async_api import async_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cover
JOBS_DIR=os.environ.get("JOBS_DIR","/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/f")
OUT=os.path.join(JOBS_DIR,"out"); os.makedirs(OUT,exist_ok=True)
HERE_REPO=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # repository root (job-search/tools/apply.py)
JOBS_DIR=os.path.expanduser(JOBS_DIR)
import rejected as REJ   # companies that rejected the applicant (private list in JOBS_DIR)
P=json.load(open(os.path.join(JOBS_DIR,"profile.json")))
for _k in ("resume","cover_letter"):
    if P.get(_k): P[_k]=os.path.expanduser(P[_k])
EXEC_RESUME=os.path.join(JOBS_DIR,"Ambarish_Krishnamurthy_Executive_Resume.pdf")
RESUME_VARIANTS={"exec":"Ambarish_Krishnamurthy_Executive_Resume.pdf","main":"Ambarish_Krishnamurthy_Resume.pdf","blockchain":"Ambarish_Krishnamurthy_Blockchain_AI_Resume.pdf"}
_RESUME_TEXT={}
def resume_text_for(path):
    """Plain text of a resume PDF (for Greenhouse's "Enter manually" resume box), cached per file."""
    if path not in _RESUME_TEXT:
        try:
            import pypdf
            t="\n".join((pg.extract_text() or "") for pg in pypdf.PdfReader(path).pages)
        except Exception: t=""
        _RESUME_TEXT[path]=re.sub(r"[ \t]+\n","\n",t).strip()[:30000]
    return _RESUME_TEXT[path]
def resume_for(title):
    """The batch item's own pick ("resume": exec / main / blockchain, chosen from the posting) when that file exists; else the
    executive resume (CTO / VP / Head / Director / Engineering Manager) for leadership roles and the Distinguished Architect
    resume for principal, staff, architect and engineer roles. Falls back to the architect resume if the executive file is absent."""
    v=RESUME_VARIANTS.get(str((globals().get("CUR_JOB") or {}).get("resume") or ""))
    if v and os.path.exists(os.path.join(JOBS_DIR,v)): return os.path.join(JOBS_DIR,v)
    if title and os.path.exists(EXEC_RESUME) and re.search(r"\b(CTO|Chief (Technology|AI|Executive|Product|Information)|VP|SVP|EVP|Vice President|Head of|Director|Manager|TLM)\b",title,re.I) and not re.search(r"\bArchitect",title,re.I):
        return EXEC_RESUME
    return P["resume"]
ANS=json.load(open(os.path.join(JOBS_DIR,"answers.json"))) if os.path.exists(os.path.join(JOBS_DIR,"answers.json")) else {}
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
CODE_WAIT=int(os.environ.get("CODE_WAIT","290"))   # applicant: never wait more than 5 minutes on a job. Seconds to wait for an emailed verification code handed over via out/<tag>_code.txt
LAST_OPTIONS={}                                     # label -> option texts seen in the last dropdown scan (for reports)
def applicant_cover_text():
    """Body text of the applicant's own cover letter PDF (profile.json "cover_letter"), cached beside it; '' if unavailable."""
    pdf=P.get("cover_letter")
    if not pdf or not os.path.exists(pdf): return ""
    cache=os.path.join(JOBS_DIR,"cover_letter.txt")
    if os.path.exists(cache) and os.path.getmtime(cache)>=os.path.getmtime(pdf): return open(cache).read()
    try:
        from pdfminer.high_level import extract_text
        t=re.sub(r"\n{3,}","\n\n",extract_text(pdf)).strip()
    except Exception: t=""
    open(cache,"w").write(t); return t
CL_OWN=applicant_cover_text()
# --assist: visible browser; the filler fills the form and the applicant reviews it and clicks Submit themselves
ASSIST="--assist" in sys.argv
ASSIST_WAIT=int(os.environ.get("ASSIST_WAIT","600"))
HEADED=("--headed" in sys.argv) or ASSIST
import shutil, platform
if HEADED and platform.system()=="Linux" and not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
    os.execvp("xvfb-run",["xvfb-run","-a","-s","-screen 0 1280x2000x24",sys.executable]+sys.argv)
submit="--submit" in sys.argv
# --pace MIN MAX: in batch mode, wait a random MIN..MAX seconds between applications (one at a time, human-paced)
PACE=(float(sys.argv[sys.argv.index("--pace")+1]),float(sys.argv[sys.argv.index("--pace")+2])) if "--pace" in sys.argv else None
BATCH = sys.argv[1]=="batch"
if BATCH:
    JOBS=json.load(open(sys.argv[2])); ats=url=tag=None; extra={}
elif sys.argv[1]=="outlook-test":
    ats=url=tag=None; extra={}
else:
    ats,url,tag=sys.argv[1],sys.argv[2],sys.argv[3]
    extra=json.load(open(sys.argv[sys.argv.index("--answers")+1])) if "--answers" in sys.argv else {}
first,last=P["name"].split(" ",1)
# label regex -> value ; order matters
TEXT_RULES=[
 # 2026-12-31: former employers of the applicant (dates as in both resumes). "Are you a former ... employee?" got No, and every text version of the question got "No"
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:yahoo))(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*(?:\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b[\s\S]{0,80}(?:yahoo)|(?:yahoo)[\s\S]{0,40}\b(?:employees?|contractor|intern|teammate|associate|colleague)\b)", "Yes: Yahoo Finance, April 2022 to August 2023"),
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:jp ?morgan))(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*(?:\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b[\s\S]{0,80}(?:jp ?morgan)|(?:jp ?morgan)[\s\S]{0,40}\b(?:employees?|contractor|intern|teammate|associate|colleague)\b)", "Yes: JPMorgan Chase, 2014-2016"),
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:morgan stanley))(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*(?:\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b[\s\S]{0,80}(?:morgan stanley)|(?:morgan stanley)[\s\S]{0,40}\b(?:employees?|contractor|intern|teammate|associate|colleague)\b)", "Yes: Morgan Stanley, 2017-2018"),
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:bloomberg))(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*(?:\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b[\s\S]{0,80}(?:bloomberg)|(?:bloomberg)[\s\S]{0,40}\b(?:employees?|contractor|intern|teammate|associate|colleague)\b)", "Yes: Bloomberg LP, 2003-2006"),
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:\bcadence\b(?! (?:solutions|health|care|bank|education|aerospace|therapeutics))))(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*(?:\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b[\s\S]{0,80}(?:\bcadence\b(?! (?:solutions|health|care|bank|education|aerospace|therapeutics)))|(?:\bcadence\b(?! (?:solutions|health|care|bank|education|aerospace|therapeutics)))[\s\S]{0,40}\b(?:employees?|contractor|intern|teammate|associate|colleague)\b)", "Yes: Cadence Design Systems, 2019-2021"),
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:\bankr\b))(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*(?:\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b[\s\S]{0,80}(?:\bankr\b)|(?:\bankr\b)[\s\S]{0,40}\b(?:employees?|contractor|intern|teammate|associate|colleague)\b)", "Yes: Ankr, 2018-2019"),
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:bank of america|merrill lynch))(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*(?:\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b[\s\S]{0,80}(?:bank of america|merrill lynch)|(?:bank of america|merrill lynch)[\s\S]{0,40}\b(?:employees?|contractor|intern|teammate|associate|colleague)\b)", "Yes: Bank of America Merrill Lynch, 2013-2014"),
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:barclays))(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*(?:\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b[\s\S]{0,80}(?:barclays)|(?:barclays)[\s\S]{0,40}\b(?:employees?|contractor|intern|teammate|associate|colleague)\b)", "Yes: Barclays Capital, 2011-2013"),
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:mantara))(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*(?:\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b[\s\S]{0,80}(?:mantara)|(?:mantara)[\s\S]{0,40}\b(?:employees?|contractor|intern|teammate|associate|colleague)\b)", "Yes: Mantara, 2008-2011"),
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:hold brothers))(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*(?:\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b[\s\S]{0,80}(?:hold brothers)|(?:hold brothers)[\s\S]{0,40}\b(?:employees?|contractor|intern|teammate|associate|colleague)\b)", "Yes: Hold Brothers, 2006-2008"),
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:motocho))(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*(?:\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b[\s\S]{0,80}(?:motocho)|(?:motocho)[\s\S]{0,40}\b(?:employees?|contractor|intern|teammate|associate|colleague)\b)", "Yes: Motocho, 2021-2022"),
  (r"(something|anything|project|tool|app|product|thing) (that )?you(.?ve| have)? (built|made|created|shipped) (with|using) (claude|cursor|copilot|ai\b|an ai|coding agent)", "At Hyperion AI I built our benchmarking and agent-evaluation platform with Claude Code as a daily tool: parallel reviews of the platform's subsystems, generating its test and replay harnesses, debugging, and code analysis, with every AI-written change going through the same evaluation gates and code review as hand-written code. That let a very small team build and keep correct a 121-measure scorecard with 13 comparability checks. I also run open-weight models (Qwen, gpt-oss, Llama) through llama.cpp and vLLM for agent work, and use RAG for research."),
  (r"^(?!.*\b(?:laid[- ]off|lay-?offs?|not (?:been )?renewed|non-?renewal|eliminated)\b).*ever been (dismissed|discharged|terminated|let go|fired|asked (to (resign|leave)|not to return))", "No"),   # applicant 2026-12-30: "were you ever terminated from a job or asked to leave one? No"
  (r"^if (you are |you.?re )?part[- ]time", ""),
  (r"(what|which) date would you|(commence|begin|start) (your )?employment|when would you be able to (start|begin|commence|join)", "I can start immediately - within two weeks of an offer at most."),
  (r"^(?!.*\b(this|the|your|our) (application|interview|assessment|exercise)\b).*(which|what) ai (coding |development |engineering |developer |programming )?(tools?|assistants?|agents?)\b.{0,60}\byou (use|used|using|rely)|\bhow (?:do|did|have) you (?:use|used|using) (?:github )?(?:copilot|cursor|claude code|coderabbit)\b|\bexperience (?:with|using) (?:github copilot|claude code|cursor|coderabbit)\b", "I use Claude Code daily for code analysis, debugging, test generation and parallel subsystem reviews, and I have led teams in adopting GitHub Copilot, Cursor and CodeRabbit. The delivery pipeline around the tool matters more to me than the tool itself: I design pipelines where agent-written code goes through automated pull-request reviews, security analysis, regression tests and quality gates before it is merged."),
  (r"leadership (challenge|problem|situation)|proud\w*.{0,40}leadership|solved leadership", "At Yahoo Finance I led the move of a platform serving about 40M daily users from bare metal to AWS while it ran 24x7. The hard part was alignment: 75+ engineers, senior managers and partners, together with product, design, legal, security and compliance, had to work to one plan. I aligned them on the APIs and on a phased migration, with cutover, rollback and production readiness settled for each phase, so the platform could move without stopping the service."),
  (r"strengths?\b.{0,40}\b(this|the) (role|position|job|posting)|(role|position|job|posting)\b.{0,40}\bstrengths?\b", (ANS.get("why_us") or "\x00WHY_US\x00")),
  (r"^(?!.*\b(reason|prior|previous)\b).*current (position|job|role)\b.{0,30}\b(title|dates)\b.{0,40}\bdates?\b", "CTO & Technical Co-Founder, Hyperion AI (January 2023 - June 2026)"),
  (r"^current (job|role|position)\s*[?:*]*\s*$", "CTO & Technical Co-Founder, Hyperion AI"),
  (r"(prior|previous|last) (position|job|role|employer)\b.{0,60}\bdates?\b.{0,60}\breason", ""),
  (r"(prior|previous) (position|job|role)\b.{0,30}\btitle\b.{0,60}\bdates?\b", "Senior Director / Distinguished Architect (Chief Architect), Yahoo Finance (April 2022 - August 2023)"),
  (r"^(please )?((mention|state|enter|provide|what (is|was)) )?(your )?(previous|prior) (company|employer)( name)?\s*[?:*]*\s*$", "Yahoo Finance"),
  (r"^town or city|^city or town|^town\s*[?:*]*\s*$", "Santa Clara"),
  (r"^(do|are) you\b.{0,30}\b(live|living|based|located|reside|residing)\b(?!.*\b(relocat\w*|willing|open to)\b)(?=.*(san francisco|bay area|silicon valley|santa clara|california))", "Yes. I live in Santa Clara, California, in the San Francisco Bay Area."),
  (r"^(do|are) you\b.{0,30}\b(live|living|based|located|reside|residing)\b.{0,20}(united states|\bu\.s\.|\busa\b|\bthe us\b)(?!.{0,80}(eastern|central|mountain|time ?zone))", "Yes. I live in Santa Clara, California, United States."),
  (r"^(?!.*(commut|our offices?|the office|this (location|area|office|region)|san francisco|bay area|silicon valley|california|united states|\bu\.s\.|\busa\b|the us\b|relocat|pacific|america))(do|are) you\b.{0,30}\b(live|living|based|located|reside|residing)\b.{0,14}\b(in|near|within|around|out of)\b", "No. I live in Santa Clara, California, in the San Francisco Bay Area."),
  # ---- 2026-12-28 guard rules from 555 real questions on 90 public Lever forms. First match wins; "" = leave it to the applicant (every program reports it as unanswered)
  (r"snack", "__ASK__"),
  (r"\bfavou?rite\b.{0,40}\b(restaurant|food|dish|meal|cuisine|drink|coffee|place|city|book|movie|film|show|song|band|music|podcast|sports?|team|game|animal|colou?r|holiday|brand|emoji|quote)\b|most exciting thing.{0,40}(read|watched|seen|learned|heard)|what do you notice first|have you ever (bought|purchased)|pick a brand|(one|which) of (our|the) .{0,30}core values?|racial (equity|justice)|anti-racis|(equity|diversity),? (and|&) inclusion|\bdei\b|spirit animal|\b(?:your|an?|one|any|which|what)\s+(?:(?:biggest|greatest|personal|professional|engineering|hidden|secret|own|real|unique|technical|product|leadership|work)\s+){0,2}super ?powers?\b|guilty pleasure|\bjoke\b|riddle|haiku|\bpoem\b|two truths|desert island|something about (you|yourself) that (is not|isn.?t|we (won.?t|can.?t|wouldn.?t|would not))|(isn.?t|not) (captured|reflected|shown|obvious) (on|in|by) your resume", ""),
  (r"\bhobb(y|ies)\b|fun fact|\bfor fun\b|outside of work|(free|spare) time|personal interests", "__ASK__"),
  (r"\bage (range|bracket|group)\b|what is your age|select your age|how old are you", ""),
  (r"employment record|list all (your )?(employment|work|job) (experience|history)", ""),
  (r"(?=.*(describe|tell|share|walk|explain|example|experience|designed|how (do|did|would|have))).*(disaster recovery|high[- ]availab\w*|fail-?over|business continuity)", "At Yahoo Finance I was Chief Architect for the move from bare metal to AWS of a platform serving about 40M daily and 150M monthly users that had to run 24x7. I directed a phased migration with planned cutover and rollback at each step and a production-readiness review before traffic moved. At JPMorgan Chase I led C++ and Java replay engines that parse the journal and rebuild order state deterministically after a failure. My approach is the same each time: agree how much loss and downtime is acceptable, make recovery a tested path rather than a document, and keep the rollback ready until the new side has proven itself."),
  (r"^(?!.*\b(licen[sc]e|visa|relocat\w*)\b).*(how (long|soon|quickly|fast)\b.{0,70}\b(start|begin|join|onboard)|(until|before) you (can|could|would be able to) (start|begin|join))", "I can start immediately - within two weeks of an offer at most."),
  (r"(salary|compensation|\bpay\b|\bctc\b|remuneration).{0,140}(only numbers|numbers? only|numeric|digits? only|no (commas|symbols|text|letters))|(only numbers|numbers? only|numeric).{0,60}(salary|compensation|\bpay\b)", "250000"),
  (r"^(?!.*\b(annual|annually|yearly|per year|current)\b).*((salary|compensation|\bpay\b|\brate\b|wage|remuneration)\b.{0,90}\b(monthly|per month|a month|in a month)\b|\bmonthly\b.{0,40}\b(salary|compensation|pay|rate|net|gross))", "$21,000 - $27,000 per month (about $250,000 - $325,000 per year)"),
  (r"expected ctc|\bectc\b", "$250,000 - $325,000 (negotiable, depending on scope)"),
  (r"^\s*(what(.?s| is) your |your |please (enter|mention|provide|state) your )?((total|overall|relevant|full[- ]?time|professional|work|working|industry|it) )+(years of )?experience\s*(\(?(in )?years\)?)?\s*[?:*.]*\s*$", "25+ years"),
  (r"^(?!.*\b(leav\w*|left|quit\w*|change)\b).*(\breasons?\b.{0,60}\b(excited|interested|want(ing)? to|apply(ing)?|join(ing)?|drawn)\b|(which|what) of your (experiences?|skills|strengths).{0,60}(good|great|strong|right|best) (fit|match)|what experience.{0,40}skill.{0,60}(look forward|excited) )", (ANS.get("why_us") or "\x00WHY_US\x00")),
  (r"driver.?s? licen[sc]e (number|no\b|#)", ""),
  (r"(professional |medical |nursing |bar |\bpe |your )licen[sc]e (number|no\b|#)", "N/A"),
  (r"school name.{0,80}(dates|major|degree)", "University of Madras - Bachelor of Engineering, Computer Science and Engineering, 1991-1995"),
  (r"^(?!.*\b(describe|tell us|expected)\b).*((education|degrees?)\b.{0,30}\b(and|or)\b.{0,20}certif\w*|certif\w*.{0,30}\b(and|or)\b.{0,20}\b(education|degrees?)\b)", "Bachelor of Engineering in Computer Science and Engineering, University of Madras."),
  (r"\brate (your|yourself)\b.{0,160}\b(scale|0 ?[-–] ?10|1 ?[-–] ?(5|10))\b", ""),
  (r"(managed|led|supervised) (people|a team|teams|direct reports|others)\b.{0,80}(how many|which roles?|for how long|years)", "Yes, for more than 10 years: as CTO and technical co-founder of Hyperion AI (team of 15+), as Senior Director and Distinguished Architect at Yahoo Finance (75+ engineers, senior managers and partners), and before that as VP and team lead at JPMorgan Chase, Morgan Stanley and other banks. Today I lead a team of 8 engineers for a banking and finance client."),
  (r"(which|what) city (are|do) you|city.{0,20}(based|located|live).{0,120}\bcountry\b", "Santa Clara, California, United States"),
  (r"city ?[/,&] ?state ?[/,&] ?(and )?zip", ("Santa Clara, CA " + (P.get("zip") or "")).strip()),
  (r"^if .{0,80}(asked to resign|discharged|dismissed|terminated|fired|let go).{0,80}(explain|details|describe|reason)", "N/A"),
  (r"^(?=.*(how many years|years of( \w+){0,4} experience|number of years))(?=.*\b(react|angular|vue|typescript|javascript|node(\.?js)?|c#|php|ruby|rails|scala|salesforce|\bsap\b|snowflake|databricks|dbt|tableau|power ?bi|b2b|saas|e-?commerce|hospitality|real estate|retail|marketing|sales|figma|canva|ortb|ad ?tech|programmatic|clinical|insurance|manufactur\w*|construction|hvac|mechanical|electrical|accounting|recruit\w*)\b)", ""),
  (r"^(?!.*\b(software|engineer\w*|architect\w*|technical|technolog\w*|coding|programming|python|java|cloud|aws|ai|ml|data|clearance|dismiss\w*|discharg\w*|terminat\w*|resign\w*|convict\w*|accommodat\w*|adjustments?|referr\w*|relatives?|family|employed|worked (for|at)|visa|sponsor\w*|compete|covenants?|agreements?|interviewed|applied)\b)(do|have) you .{0,200}\bif (yes|so),? (please |briefly |how many)", ""),
  (r"^(?!.*\b(how many|years|current)\b)(?=.*\b(describe|explain|tell|share|experience|example)\b).*\b(anti-?fraud|fraud (detection|prevention)|\baml\b|\bkyc\b|anti-money)", "At Hyperion AI I designed language-model workflows for fraud detection, smart-contract analysis and compliance research that combine LLMs with PyTorch and TensorFlow models and with on-chain and off-chain data. I also designed Canton/Daml contracts for KYC and AML credentials (issuer, holder and verifier roles, verification grants, and approve, suspend, reactivate, revoke and verify steps) and multi-tenant onboarding with Plaid verification and a ledger-backed audit trail. In my current client work for banking partners I set the token controls: identity-based permissions, reserve-gated issuance, and duplicate-issuance prevention with on-chain and off-chain reconciliation."),
  (r"^(?!.*\b(this|the|your) (application|interview)\b)(?=.*\b(describe|explain|tell|share|experience|example|how (have|did|do) you|how you)\b).*\b(mcps?|model context protocol)\b", "At Hyperion AI I built an MCP client integration and three MCP servers that expose nine research and diagnostic tools to a multi-agent loop (plan, validate, dispatch, observe, replan). Each call goes through role-based allowlists, JSON-schema validation, execution budgets and approval-gated actions instead of relying on prompts alone, and every run leaves a trace that can be replayed and scored."),
  (r"(e-?mail|name|id|number)\b.{0,60}\bor n/?a if (this|it) (doesn.?t|does not) apply|employee.{0,40}(e-?mail|name).{0,60}\b(or|enter) n/?a\b", "N/A"),   # BNY 2026-12-28: "Please enter the employee BNY email address or N/A if this doesn't apply to you" drew the city (an "address" rule)
 (r"^(?!.*(expect|desired|target|requir|looking for|seeking|not your current|deferred|instead of))(?=.*\b(current|present|existing|most recent|last|previous|prior)\b.{0,50}\b(salary|compensation|base pay|total comp|ctc|earnings|pay rate|hourly rate)\b)|(salary|compensation|pay) history", "I prefer to discuss my current compensation later in the process. My expectations are flexible and depend on the scope of the role."),   # 2026-12-28 Circles: "What is your current annual salary" got the EXPECTED range; today's pay is not on file, so no figure is stated (a number-only field then stays empty and the role goes to the applicant)
 (r"(immediate family|family members?|relatives?|spouse|parents?|siblings?|business partners?)\b.{0,160}\b(government|governmental|state-owned|public (sector|official|office)|civil service)", "No"),   # RULES 2026-12-26: No (the applicant answered No for Citi and HPE); was left blank from 2026-12-21 family-government question as free text: unanswered (left to the applicant)
 (r"^(?!.*\b(born|birth|license|licensed|bar|certif\w*|registered|incorporat\w*|tax)\b).*(which|what) (us |u\.s\. )?state do you (currently )?(live|reside)( in)?\b|^(?!.*\b(born|birth|license|licensed|bar|certif\w*|registered|incorporat\w*|tax)\b).*(us |u\.s\. )?state of residence|state (in which )?you (currently )?(live|reside)", "California"),   # 2026-12-21 Bose: "Which US state do you live in? Please answer N/A if not applicable" was answered N/A; the applicant lives in California
 (r"^if you (were|have been|are a) (formerly|previously|former)\b.{0,30}\b(employed|worked|employee)\b|former worker record|if you (previously )?worked (here|for us) before,? (please )?(provide|list|enter)", "N/A (never employed here)"),   # 2026-12-17 Stord (Workday): follow-up for former employees; the applicant never worked there
 (r"(authori[sz]ation|eligibility|permission|status) to work\b.{0,80}\b(subject to an? expiration|expir\w*|time[- ]limited|temporary)|work authori[sz]ation\b.{0,60}\b(expir\w*|time[- ]limited|temporary)", "No (U.S. citizen)"),   # 2026-12-17 DISCO
 (r"\b(top|upper|highest|max(imum)?)\b( amount| end| bound| figure| number| value| point)?.{0,40}\b(compensation|salary|pay|base) range|\b(compensation|salary|pay) range\b.{0,40}\b(top|upper|highest|max(imum)?)\b", "325000"),   # 2026-12-17 CIS (Workday): "top amount of your target compensation range" got 250000; the applicant's range is $250K-$325K
 (r"(based outside|outside of|not based in) new[- ]?york.{0,40}(willing|open) to relocate|(willing|open) to relocate to new[- ]?york", "Yes. I live in Santa Clara, California (SF Bay Area) and I am willing to relocate to New York City for this role, within about three months of an offer."),   # 2026-12-11 Dashlane ("New-York"); applicant: will move to NYC for hybrid roles
 (r"^if yes,? to the (above|previous|prior) question", "N/A"),   # 2026-12-03 Ethos Life: follow-up to a question answered No (government employment)
  (r"^(?!.*(numerical|numeric|number only|digits only|numbers only))(?=.*(salary|compensation|\bpay\b|earn)).*(do not|don't|please do not|please don't|without) (state|say|write|put|enter|use|answer)\W{0,3}.{0,6}negotiable", "$250,000 - $325,000"),   # Alignment Health (2026-10-26): 'What is your desired salary? Please do not leave it blank and do not state "negotiable" or "open."' -> the plain range, no "(negotiable ...)" suffix
 (r"^(?!.*\b(will|do|would|does|shall) you\b.{0,80}\b(require|need)\b.{0,80}\bsponsor)(?!.*\b(require|need)\w* (any )?(form of )?(work-based |employment-based |visa |employer |company )?sponsorship\s*\?)(?=.*(united st|\bu\.?s\.?a?\b|\bamerica)|(?!.*\b(germany|deutschland|u\.?k\.?\b|united kingdom|england|britain|scotland|ireland|canada|india|israel|netherlands|france|spain|poland|portugal|singapore|australia|new zealand|japan|korea|china|hong kong|taiwan|brazil|mexico|argentina|colombia|switzerland|sweden|norway|denmark|finland|austria|belgium|italy|czechia|czech republic|romania|ukraine|eu\b|european union|europe|emea|uae|united arab emirates|dubai|saudi arabia|south africa|philippines|vietnam|indonesia|malaysia|thailand))).*\b(authori[sz]ed|eligible|permitted|allowed|entitled|(legally|lawfully) able)\b( lawfully| legally)? (to (lawfully |legally )?(work|be employed)|for (employment|work))\b.{0,140}?(\b(without|with no)\b.{0,45}?\b(sponsor\w*|restrictions?)\b|\bno (visa |employer |company |immigration )?sponsorship\b|\b(not|never) (requir|need)\w* (any |a )?(visa |employer |company )?sponsor)", "Yes. I am a US citizen and need no sponsorship."),   # same question as the first CHOICE rule, typed: '... without current or future employer sponsorship' is not a company-name question
 (r"(currently |presently )?(located|based|living|residing|live) (in|near|around|within) (the )?(san francisco |sf )?bay area|located in (the )?(san francisco|sf|bay area)\b.{0,80}(relocat|if not)", "Yes. I live in Santa Clara, CA, in the San Francisco Bay Area, so no relocation is needed."),   # Skydio (Oct 17): "Are you currently located in the San Francisco Bay Area? If not, what are your relocation plans and why do you want to relocate?" had matched the catch-all why-rule
 (r"pronounc|pronunc", ""),   # 'how to pronounce your name' (Etsy): no pronunciation on record, so left blank (never pronouns or the name itself)
 (r"do you have \d+\+? years of professional software engineering experience", "Yes"),
 (r"heavy daily use of ai coding assistants", "Yes - I use Claude Code daily for coding, debugging, tests and code review, with parallel subsystem reviews built into my workflow."),
 (r"^desired hours( \(per week\))?\s*\*?$|desired (work(ing)? )?hours per week", "40"),   # full-time
 (r"(seeking|looking for) a full[- ]time,? (or )?part[- ]time,? or (temporary|contract)|full[- ]time, part[- ]time,? or temporary(/contract)? (role|position|employment)", "Full-time"),   # Valeris (Oct 28, Workday): full-time only
 (r"(do you )?(hold|have) (an )?active licen[cs]e\(?s?\)?.{0,30}certification", "No"),   # Valeris (Oct 28): standing.md - certifications, clearance, PE license -> No
 (r"(how many years|years of (professional |hands-on )?experience).{0,90}\b(ai|a\.i\.|ai/ml|ml|machine learning|llms?|large language models?|genai|gen ai|generative( ai)?|agentic|ai agents?|agents|rag|retrieval[- ]augmented|deep learning|nlp|mlops|llmops|model (training|serving|deployment)|prompt engineering)\b", "3+ years (LLM, RAG and agentic systems since 2023: Yahoo Finance research assistants, then Hyperion AI); 25+ years of software and systems engineering overall"),
 (r"were you referred to this role by a current .{0,60}employee\?? if so,? please provide their name", "No"),   # Tower Research: not referred
 (r"foresee any conflicts .{0,120}(school|other) commitments", "No"),   # full-time availability: no school or other commitments
 (r"personal (email )?newsletter or blog", "No"),   # none on record
 (r"what language\(?s\)? are you fluent in", "English, Tamil, Hindi"),
 (r"share with us your location preferences", "San Francisco Bay Area (I live in Santa Clara, CA); remote within the US also works for me"),
 (r"what are your expectations for pay in this role", "$250,000 - $325,000 base, depending on scope (negotiable)"),   # GHX (Oct 16): the applicant's IC range
 (r"which locations would you consider for relocation", "New York, NY for hybrid roles. I live in Santa Clara, CA, so San Francisco Bay Area roles need no relocation."),   # Clorox (Oct 16): the applicant relocates only for NYC / LA hybrid
 (r"were you referred (to this role )?by (a |an )?(current )?.{0,60}employee\?.{0,10}if so", "No"),   # Tower Research (Oct 16): not referred
 (r"^applicant.?s statement (&|and) acknowledge?ment", None),   # 2026-11-09: a typed-name signature is the applicant's own (was: name)   # Iterative Health (Oct 16): typed full name agreeing to the truthful-answers / at-will statement (same as the Marvell certification rule)
 (r"^do you have \d{1,2}\+? years (of )?(software|engineering|software development|software engineering|professional|technical)( development| engineering)? experience(,? (with|and|including) \d{1,2}\+? years (of )?(experience )?in (a )?(leadership|management|people management|engineering leadership) roles?)?\??$", "Yes"),   # PQShield (Oct 16): 25 years, 10+ leading engineers
 (r"other names used|list any other names|maiden name|aliases?\b.{0,20}(used|names)", "None"),   # no other legal names
 (r"reasons? (for|of) leaving|why (did|are) you (leave|leaving)|why do you want to leave", "I'm looking for a role where I can apply my mix of hands-on architecture and engineering leadership at larger scale, on AI, fintech and data-intensive products with real users and a strong engineering team. Hyperion AI gave me end-to-end experience building an agentic platform from zero; the next step is bringing that to a company with an established product and customers."),   # reviewed answer (ash8/reviewed_answers.md); MUFG Oct 16 had matched the employer-name rule ("last employer")
 (r"variable pay|bonus expectation|incentive (pay |compensation )?expectation|target bonus|expected bonus", "Negotiable; in line with the company's standard variable-pay plan for the level"),   # MUFG Oct 16 had matched the base-pay rule

 (r"^minimum pay desired", "200000"),   # KeyBank numeric field (IC band $200K-$300K)

 (r"i certify that the foregoing answers are true and correct.{0,120}signature( and date)?", None),   # 2026-11-09: typed signature = the applicant's own   # Marvell (Oct 16): typed signature + date under the export-compliance answers (an accuracy certification, not an AI one)

 (r"built or maintained low-latency,? high-throughput feature pipelines", "Yes. Low-latency, high-throughput streaming and batch pipelines in production for trading and market data at JPMorgan Chase and Morgan Stanley, on the Yahoo Finance platform, and behind Hyperion AI's agentic and model-evaluation platform."),   # Cognitiv 2026-10-16 (resume facts)
 (r"used llms or deep learning models to generate contextual/?user embeddings", "Yes. LLM embeddings served through a retrieval system for the RAG research assistants I built at Yahoo Finance (LangChain), and embedding-based retrieval in Hyperion AI's agentic platform."),   # Cognitiv 2026-10-16 (resume facts)

 (r"^please list your state\.?$|^what state do you (currently )?(live|reside) in", "California"),
 (r"years of (hands-on )?(experience )?(with )?(databricks|apache spark|spark)", "10"),   # applicant 2026-10-12
 (r"percentage of back ?-?end|back ?-?end .{0,20}vs\.? .{0,10}front ?-?end", "About 65% back-end, 35% front-end"),   # applicant 2026-10-12
 (r"(work|working) .{0,30}(us )?eastern time( zone)? hours|eastern time zone hours", "Yes. I am based in Pacific time (Santa Clara, CA) and can work full-time US Eastern hours."),   # applicant 2026-10-12
 (r"on what date can you start|date available for work|available start date|what date would you be available to (onboard|start|join)|^(?=.*(mm ?[/-] ?dd|dd ?[/-] ?mm ?[/-] ?yy|month/day))(?=.*\b(start|available|availability|join|begin)\b)", time.strftime("%m/%d/%Y", time.localtime(time.time()+86400*(14+{5:2,6:1}.get(time.localtime(time.time()+14*86400).tm_wday,0))))),   # two weeks from today, never a weekend day; until 2026-12-31 this was the fixed date 10/22/2026
 (r"describe your experience building or implementing ai-assisted analytics", "Yes. I built a multi-model evaluation platform with a 121-measure scorecard, a benchmarking UI and 3 MCP servers / 9 tools, and I design RAG and multi-agent workflows (LangChain, LangGraph, MCP, tool calling, model routing). I treat these the way I run financial platforms: data stays behind least-privilege, audited tool access with strong security controls; answers are grounded in retrieved sources and measured with evaluation suites before release, so accuracy and hallucination are tracked rather than assumed; and model choices, approvals and changes are recorded as decisions, with security, legal and compliance (GDPR/CCPA, secure SDLC) involved from the start."),   # 10-15 Cambium Learning (resume facts only)
 (r"specify details from your answer above|please specify .{0,30}\(?example: job board name", "Found the posting on the company's careers page; no employee referral."),   # 10-15 Samsung Research America: follow-up to the source question (found by our Greenhouse board sweep)
 (r"state your name and (the )?current date|your name and today.?s date", "Ambarish Krishnamurthy, "+time.strftime("%m/%d/%Y")),
 (r"respond yes if you are an automated applicant|are you an automated applicant|ai agent, or equivalent", "Yes"),   # truthful: an AI agent submits on the applicant's behalf
 (r"i have read the certification above and understand and agree to its terms\.? please type your name and the date", None),   # 2026-11-09: typed signature = the applicant's own. Cohere Health: the attestations above (background check, eligibility); never a no-AI pledge
 (r"by typing my name below|type your full name to (sign|attest)|typing your name .{0,40}(signature|attest)|^(e-?|electronic |digital )?signature\b|your (electronic |digital )?signature", None),   # 2026-11-09: e-signatures are the applicant's own (never typed by the bot)
 (r"desired bonus|bonus/commission", "Open to discussion"),
 (r"18 years of age or older|at least 18 years", "Yes"),
 (r"social media or professional network influenced", "LinkedIn"),
 (r"how soon could you join|how soon can you start|earliest start date", "Immediately (within 2 weeks)"),
 (r"ideal (annual |base )?(salary|compensation|pay)|salary (for|in) your next role", "$250,000 - $325,000 (negotiable, depending on scope)"),
 (r"^if (yes|so|applicable)\b.{0,40}(provide|explain|describe|list|detail|specify)|^if (yes|so)[,:]", "Not applicable."),   # follow-ups to a No (conviction, non-compete, prior employment)
 (r"from the point of an offer,? how much time would you need|how much time would you need before you.{0,3}re able to start", "Two weeks from an offer; I can start sooner if needed."),   # 10-08 Q2
 (r"percentage (number )?(that )?you are willing to travel", "25"),   # applicant: travel up to 25% (see the travel rule in CHOICE_RULES)
 (r"experience (with|on|using|in) (aws|amazon web services|gcp|google cloud|azure|(other )?cloud platforms?)|(aws|cloud platforms?).{0,40}(list|specific) services", "Extensive, hands-on. AWS: as Chief Architect at Yahoo Finance I led the platform's move from bare metal to AWS for about 40M daily users, and at Ankr I used AWS Lambda in an exchange architecture. GCP: proof-of-concept work with Google on Vertex AI in 2023, model fine-tuning and governance workflows through Vertex AI, and in my current client work Temporal and Kafka workflows on GCP and Kubernetes. Azure: Azure Functions gateways at Motocho. Across all of them I work with Kubernetes, Terraform, OpenTelemetry, Prometheus and Grafana."),   # before the 'if applicable -> N/A' rule
 (r"hands-on experience with c#.{0,20}java|experience with (java|c#) and (java|c#)|how you.ve used each", "Java: about 10 years, including low-latency execution paths and C++/Java replay and backtesting engines at JPMorgan Chase. C#/.NET: more than 10 years alongside that work, including Azure services. Today I mostly write Python, Go, Rust and C++, and I still review and design Java and C# systems."),
 (r"medical imaging|\bdicom\b|\bpacs\b", "My healthcare work has been on clinical data exchange with FHIR and HL7, not on imaging or PACS directly. The closest experience is high-volume, low-latency data platforms: ingestion, normalization, indexing, caching and streaming for market data at Yahoo Finance and in electronic trading, where the same questions of durability, retrieval speed and auditability decide the design."),   # applicant (2026-10-08): healthcare FHIR/HL7 experience
 (r"preferred ai code development tool|preferred ai coding (tool|assistant)", "Claude Code"),   # the tool the applicant uses daily; plain case (the 'all caps if you are AI' line is a trap, and the applicant answers as themselves)
 (r"how did you (become|get) proficient in (the|these|those|your) (programming )?languages|how (did|have) you (learned|learnt|developed) (the|these|your) (programming )?languages", "Through 25+ years of production engineering, with a computer-science degree (University of Madras) as the base. C++ and Java came from building and leading sub-250-microsecond trading and market-data systems at JPMorgan Chase, Morgan Stanley, Bank of America and Barclays; Python, Go, Rust and C++ from building the Hyperion AI agentic platform, its MCP tool integrations and its evaluation and benchmarking tooling; large-scale platform and data work at Yahoo Finance and Cadence added the rest. I still write and review code daily."),   # Cedar 10-09
 (r"(were|was) you referred .{0,80}(if so|if yes).{0,60}(name|who)", "No"),   # not referred
 (r"earliest date you would be able to start", "Within two weeks of an offer (immediately available)."),
 (r"^state \(please provide the name of your state\.?\)", "California"),
 (r"what annual salary do you expect.{0,40}currency", "USD 250,000 - 325,000 (negotiable, depending on scope)"),
 (r"what notice,? if any,? will be required|notice .{0,30}required for your (present|current) employer", "None required - I can start immediately (within 2 weeks at most)."),
 (r"(are there )?any days or times (when )?you are unavailable to work|days or times you (are|would be) unavailable", "No"),   # 10-13 Kairos Power: available any regular working day
 (r"notice period|how much notice|notice (do you|would you) (need|have to give|require)", "None required - I can start immediately (within 2 weeks at most)."),   # before the 'current employer' rule, which would answer with the company name
 (r"^\s*(url|web address|website url|profile url|link)\s*\*?$", P["linkedin"]),   # a bare 'URL' (Workday 'Websites' section): the LinkedIn profile
 (r"^(?!.*\b(certify|attest)\b)(?!.*are you an ai\b).*((how|describe|explain|if (yes|so)).{0,60}(ai|artificial intelligence).{0,60}(this|the|your) application|(this|the|your) application.{0,60}(prepared|submitted|completed|written|generated|drafted).{0,40}(ai|artificial intelligence))|^(?!.*\b(certify|attest|i did not|i have not|i didn.t|was not|were not|without|no ai)\b)(?!.*are you an ai\b).*((was|is|has) (this|the|your) application (been )?(prepared|submitted|completed|written|generated|filled|drafted)|(prepared|submitted|completed|written|generated|filled( out)?|drafted) (in whole or in part |wholly or partially |partly |partially )?(by|with|using) (an? )?(ai|artificial intelligence|generative ai|llm)|(did|have) you use(d)? (any )?(ai|artificial intelligence|generative ai|llms?|an? ai (tool|system|assistant|agent))( tools?| assistants?)? (to|in|for|when|while|during) [^?.]{0,40}\b(application|this form|the form|your answers|your responses|cover letter)|used? (ai|artificial intelligence) (to|in|for) (this|the|your|my) application|(ai|artificial intelligence) (was|were) used (to|in|for))", "Yes. I used AI tools to help prepare and submit this application: an assistant matched the role to my background and filled in the form from my own resume and the answers I have reviewed and approved. Every fact in it is my real experience."),   # applicant, 2026-10-07
 (r"best (way|method|time) to (contact|reach) you|preferred (method|way|mode|means) of (contact|communication)|how (should|can|do|would) (we|you like us to) (best )?(contact|reach) you|preferred contact (method|channel)", f"Email ({P['email']}) or mobile ({P['phone']})"),
 (r"highest (level of )?(education|schooling|school|degree)|level of education|education (level )?(you )?(completed|attained|achieved)|highest (degree|qualification)", "Bachelor of Engineering, Computer Science and Engineering (University of Madras)"),   # same facts as the 'degree / field of study' rule
 (r"earliest (date )?(that )?you (can|could) (begin|start|join)|earliest you can (begin|start)|how much notice do you need", "Immediately (available to start right away)"),   # the applicant's start answer; placed before the current-employer rule, which 'if you're currently working' would otherwise hit
 (r"(current |your )?work authori[sz]ation( status)?|(what is your )?(employment|work) eligibility( status)?", "Authorized to work in the United States; no visa sponsorship required now or in the future"),
 (r"legally (authori[sz]ed|eligible) to work( for any employer)?( in (this|the) country| in the (u\.?s\.?|united states))?\??$", "Yes - authorized to work in the United States for any employer; no visa sponsorship needed"),   # 2026-12-14 Coursera: the same fact as the work-authorization rules, asked as a free-text field
 (r"preferred (work )?shifts?|shift preference|which shifts?", "Standard business hours, Pacific time (flexible for global teams)"),
 (r"(additional|other) languages?|languages? (other than|besides|in addition to) english", "Tamil, Hindi"),   # applicant (commit 96d1bfc): English, Tamil and Hindi; Baldwin (Oct 23) "Please list any additional languages you speak." had got "English (fluent)" from the rule below
 (r"languages? (that )?(do )?you speak|spoken languages|languages? spoken", "English (fluent), Tamil, Hindi"),
 (r"what do you (enjoy|like|love|value) (most )?about (people )?(leadership|management|managing|leading)|why do you (enjoy|like|want to) (lead|manage|be a (people )?manager|manage people)|why people leadership|what draws you to (people )?(leadership|management)", "Building a team that ships: hiring and growing engineers and managers, setting clear technical direction and then getting out of the way, and keeping my own hands on the architecture so I can make the hard calls with the team rather than for it. At Hyperion AI I led a 15+ founding team as CTO and co-founder, from platform delivery to partner communication; at Yahoo Finance (75+ engineers, managers and partners) and JPMorgan Chase (50+) I led larger organizations through a major migration and next-generation trading infrastructure. The part I enjoy most is watching engineers I coached take ownership of systems."),
 (r"strategies .{0,60}(quantization|distillation|guardrail).{0,80}(implemented|used|applied)|(quantization|distillation|guardrailing).{0,120}(implemented|applied|used)", "Guardrails and evaluation are what I have implemented: role-based tool allowlists, JSON-schema validation, execution budgets and approval-gated actions around agent workflows, retrieval grounding (RAG), and an evaluation platform that compares models on the same versioned workloads. I have not trained my own distilled models; where a smaller or cheaper model was an option, I profiled the open-weight candidates (GGUF models from 1.5B to 70B parameters) and chose from those measurements."),
 (r"typ(e|ing) (in )?(my |your )?initials\b.{0,120}(signature|sign|agree|acknowledg|consent|nda|non-?disclosure)|by typing (my|your) initials|initials? (to|and) (sign|agree|acknowledg|indicate)|enter your initials", None),   # type-to-sign acknowledgement that asks for INITIALS (e.g. applicant NDA). 2026-11-09: a signature = the applicant's own
 (r"name of the entity for which you will be performing the outside activity|outside (business )?activity.{0,80}(name of the entity|description)", "N/A (no outside business activities)"),
 (r"^(?!.*e-?mail)(?!.*address[ ,-]*(line ?[12]|city|state|province|zip|postal|country|county)\b)(?!.*\(brazil only\)|.*\bcep\b)(.*\b(street|residential|home|permanent|mailing|physical|current) (residence )?(street )?address\b|^address$|^what is your (home |current )?address)", ("" if re.match(r"\s*santa clara\b",P.get("street",""),re.I) else P.get("street","")+", ")+"Santa Clara, CA "+P.get("zip","") if P.get("street") else P["location"]),
 (r"^(street |home |mailing |current |residential |permanent )?address( line)? ?1\*?$|^street( address)?$|^address line one$|^house (?:number|no\.?) ?(?:&|and|\+) ?street\b.{0,20}$", P.get("street") or "Santa Clara, California, United States"),   # 2026-12-16 SoFi: "Home Address Line 1" gets the street only
 (r"(home |mailing |current |residential |permanent )?address[ ,-]*(zip|postal)( code)?\*?$|^(zip|postal)( ?/ ?postal)?( code)?\*?$", P.get("zip") or None),   # 2026-12-16 SoFi "Home Address Zip Code" (was given the whole address)
 (r"reasons? for leaving (your )?(last|previous|past) (three|3|two|2|few)? ?(positions|jobs|roles|employers)|why did you leave (your )?(last|previous) (positions|jobs|roles)", "Hyperion AI (2023-2026, CTO and co-founder): the company ended in June 2026; since then I have worked self-employed as an enterprise architect for a banking and finance client, and I am looking for a full-time role leading engineering at larger scale. Yahoo Finance: left in 2023 to co-found Hyperion AI and build an agentic AI and digital-asset platform. Earlier roles (JPMorgan Chase and other financial-services firms): each move was for broader scope and ownership of larger platforms, never for performance reasons."),
 (r"(the )?last thing (that )?you('ve| have)? built|most recent thing (that )?you('ve| have)? built", "Most recently, as CTO of Hyperion AI, I built a Python/llama.cpp model-and-agent evaluation platform: endpoint management, interactive chat, benchmark jobs, saved-run comparisons, live agent timelines, scorecards and downloadable evidence for engineering review. It sits next to our agentic platform, which runs plan-validate-dispatch-observe-replan loops over MCP tools. The main trade-offs: (1) I kept a native, independently measurable agent loop instead of building only on one framework (OpenClaw, LangGraph, CrewAI, AutoGen), so results stay comparable across frameworks, at the cost of maintaining more of our own code; (2) MCP tools sit behind role-based allowlists, JSON-schema validation, execution budgets and approval-gated actions rather than prompts alone, which adds work for every new tool but keeps the coordinator in control of each action; (3) I measured inference directly (prefill/decode throughput, time to first token, time per output token, memory footprint) instead of trusting published numbers, and set reasoning/output budgets from those measurements, which took longer up front but made model choices evidence-based."),   # 2026-10-21: Runway "What is the last thing you built? ... trade-offs" (resume_main Hyperion AI lines)
 (r"hands[- ]on experience (working )?with (large language models|llms?)|experience working with (large language models|llms?) and understand", "Yes. I build LLM systems hands-on: at Hyperion AI, MCP tool servers, multi-agent plan-validate-dispatch-observe-replan loops, and open-model serving and benchmarking with llama.cpp (Qwen, gpt-oss and Llama models); at Yahoo Finance, LLM inference, fine-tuning and model-governance workflows plus LLM observability and drift detection. I design around their limits (hallucination, context limits, non-determinism) with schema validation, evaluation gates and approval-gated actions."),   # 2026-10-21: Docebo "hands-on experience working with large language models and understand their limitations?"
 (r"(one thing|something|a project|what) (that )?you (have )?worked on recently|recent(ly)? (work|project|accomplishment).{0,40}proud|proud of .{0,30}recent", "Most recently, as CTO and co-founder of Hyperion AI, I built our digital-asset and agentic AI platform. On the financial side: Rust (Tokio), C++17 and Go/gRPC services for chain and RPC ingestion, DEX routing, wallet analytics and reconciliation, with bounded concurrency, backpressure and idempotency. On the AI side: an MCP client and 3 servers with 9 tools, a multi-agent plan-validate-dispatch-observe-replan loop, open-weight model serving through llama.cpp, and a reproducible benchmarking platform with a 121-measure scorecard. I am proudest that correctness was built in from the start: idempotent operations, reconciliation, and evidence that lets every result be reproduced."),
 (r"examples of your work in the area of emphasis|work in the area (of emphasis )?you selected", "At JPMorgan Chase I worked on the journal and replay layer for multi-asset trading: deterministic journals as the record of events, extended to publish real-time JSON/XML streams for risk, regulatory reporting and reconciliation, and C++/Java replay engines that rebuild state for recovery and audit. At Yahoo Finance, as Chief Architect, I led the platform behind quotes, charts, portfolios and screeners for about 40M daily users through the bare-metal-to-AWS migration, including tick ingestion, normalization, aggregation, caching and streaming. In my current work for a banking client I architect Temporal and Kafka workflows with PostgreSQL that keep ledgers, custody records and token supply reconciled."),
 (r"full (legal )?name,? (exactly )?as (it )?appears|legal name (exactly )?as (it )?appears|name as (it )?appears on (your )?(government|passport|id)", P["name"]),
 (r"(list|any) (of )?(professional |securities |finra )?licen[cs]es (that )?you (currently )?(hold|have)|licen[cs]es you (currently )?hold or (have )?previously held", "None"),   # never FINRA-registered; no professional licenses
 (r"(work|company|business|corporate|former|previous|prior) e-?mail|e-?mail .{0,30}(while|when) (you )?(work|were employed)|what was your .{0,20}e-?mail", "N/A"),   # never the applicant's personal email as a former-employer work address
 (r"if applying to (a )?remote (us )?location,? what state", "California"),
 (r"student or temporary visa|temporary visa|(visa|opt|cpt) (type|expir|end date)|f-?1 opt|(if|are) you (are )?(currently )?on a non-?immigrant visa", "N/A (I am a US citizen)"),
 (r"^(?!.*(non-?compet|non-?solicit|covenant|agreement|provision|contract|obligation|restrict)).*(where (are )?you (are )?currently employed|where do you (currently |presently )work\b(?! (?:from|out of))|(name of )?your current employer|which company (are you|do you) (currently )?work)", "Hyperion AI (CTO & Technical Co-Founder, 2023-2026)"),   # applicant 2026-12-22 ~08:35Z: "Fill up all the questions like Employment info filling only hyperion AI" (was: self-employed + Hyperion AI)   # not for agreement questions: Checkbook (Oct 23) "Are you under a non-compete provision or agreement with your current employer or a former employer?" got "Hyperion AI"; those fall through to the non-compete rules below
 (r"title of your current (position|role|job)|your current (job )?title", "CTO & Technical Co-Founder / Principal Architect"),
 (r"tangible factors .{0,40}(important|matter)|what (factors|things) (are|matter) most (important )?(to you )?in (your|a) (next|new) (role|job|position)", "Scope and ownership: leading the architecture and engineering of a core platform with real users; a strong, high-trust team with high standards for correctness and reliability; clear business impact I can measure; flexibility to work hybrid or remote from the SF Bay Area; and competitive compensation (base around $250,000+ plus equity)."),
 (r"(built|made|created|shipped) (with|using) (ai|llms?|gen ?ai)|(proud|proudest) .{0,60}(with|using) (ai|llms?)|ai (project|system|product) you.{0,20}(proud|built)", "At Hyperion AI I built our agentic benchmarking platform: a multi-agent plan-validate-dispatch-observe-replan loop, MCP tooling (three servers, nine tools with role-based allowlists, schema validation and execution budgets), open-weight model serving through llama.cpp, and a 121-measure scorecard with 13 comparability checks. What I am proudest of is that results stayed reproducible: run manifests and JSONL traces keep the model, the workload and the settings on record, and every AI-written change went through the same evaluation gates and code review as hand-written code."),
 (r"what about .{1,50} makes (it|them|us|this)? ?(an? )?(appealing|attractive|compelling|exciting|great|interesting|good)|makes .{0,40}(an appealing|a compelling|an attractive|a great|an exciting) (place|company|next step|opportunity)", (ANS.get("why_us") or "\x00WHY_US\x00")),   # tailored per company at run time (JOB_WHY)
 (r"^if (yes|so),? (what|which) (technologies|tools|stack|tech stack) did you use|(what|which) (technologies|tools|tech stack) did you use", "Event streaming with Kafka and Redpanda; deterministic journals and replay (JPMorgan Chase); services in Go, Rust (Tokio), Java, Python and C++ over gRPC and REST; PostgreSQL and Redis for state; Kubernetes and Terraform on AWS, GCP and Azure; OpenTelemetry, Prometheus and Grafana for observability; and for AI work, llama.cpp model serving, MCP tools and RAG pipelines."),
 (r"(second job|outside (business|employment|activit)|other employment|side business|own business).{0,200}(will continue|continue to|continue if|like to continue|want to continue|wish to continue|plan to|planning to|intend to|while employed|during (your |the )?employment)|(will continue|plan to|intend to).{0,120}(second job|outside (business|employment|activit)|other employment)|(if you (become|are) (employed|hired)|if hired|upon hire|once employed).{0,160}\b(any )?other (business|employment|job|work)\b|will you (be )?(engaged|involved|employed|working).{0,80}\b(any )?other (business|employment|job|work)\b", "No. Hyperion AI ended in June 2026, and I would not keep any outside business, second job or board role after joining."),   # applicant 2026-12-21   # 2026-12-14: whether the applicant would keep an outside business (Hyperion AI) after joining is the applicant's answer (Capital One); None = leave it for the applicant
 (r"outside business activit|possibility of conflict of interest|disclose any (potential |possible )?conflicts? of interest", "None. I have no outside business activities that would present a conflict of interest."),
 (r"why .{0,40}(interested|want) .{0,40}code for america", "I want to put the platform and AI engineering I have built over 25 years to work where reliability and fairness matter most: for people who depend on government services. At Yahoo Finance and JPMorgan Chase I built systems that millions of people relied on and where mistakes were costly, and at Hyperion AI I built agentic AI with evaluation gates and human review for high-stakes outputs. Code for America's work to make safety-net programs simple, accessible and dignified is the kind of problem where careful engineering has direct human impact, and its data challenges (messy multi-agency data, privacy, auditability, measuring outcomes honestly) are ones I know well. I would like the next chapter of my career to serve that mission."),
 (r"(architecture|data[- ]model(l)?ing) (or (a )?(data[- ]model(l)?ing|architecture) )?decision you (owned|made|drove)|data[- ]model(l)?ing decision", "At JPMorgan Chase, as lead architect, I built multi-asset order flow around deterministic journals, so that state can always be rebuilt by replay. The trade-off is extra storage and a derived view of current state, against exact recovery, audit and testing, on an execution path that had to stay under 250 microseconds. We protected that path with lock-free queues, ring buffers and zero-copy hand-off, and later extended the journal protocol to publish real-time JSON/XML streams for risk analytics, regulatory reporting and reconciliation. The replay and backtesting engines built on those journals improved deterministic recovery, auditability, exception analysis and the reconstruction of production incidents."),
 (r"(caught|found|spotted|identified) (a|an) (problem|bug|issue|defect) in (ai|llm|copilot|claude)[- ]?(generated|written) code|problem in ai-generated code", ""),
 (r"title (you )?(held|hold)|title (held )?at (your )?(most recent|current|last|previous) (employer|company|job)|(most recent|current|last) employer.{0,20}title|position (held|title) at", "CTO & Technical Co-Founder / Principal Architect"),   # a title field, never the company name
 (r"(significant|an?|your) azure (solution|project|architecture|system|platform)|azure solution you|describe .{0,60}\bazure\b", "My Azure work includes Azure Functions gateways at Motocho, in front of Go and FastAPI services on Kubernetes, for exchange connectivity, market data, wallet integration and order placement. My responsibilities were the platform architecture, delivery and production readiness. For scale, the largest cloud platform I have led was at Yahoo Finance, where as Chief Architect I moved the quotes, charts, portfolios and research platform (about 40M daily and 150M monthly users) from bare metal to AWS with phased cutovers and rollback plans; I bring the same discipline to Azure."),
 (r"microservices? architecture you (designed|delivered|built|led)|describe .{0,40}microservices", "At Yahoo Finance, as Chief Architect, I led the move of the quotes, charts, portfolios, screeners and research platform (about 40M daily and 150M monthly users) from bare metal to AWS with 75+ engineers and partners. The main challenges: scale during market hours, handled with aggregation, caching and streaming in the quote path (tick-to-quote as low as about 5 ms); a migration that could not stop a 24x7 service, handled in phases with cutover and rollback plans; and alignment across many teams, handled with agreed APIs and production-readiness reviews. At Motocho I built Go and FastAPI services on Kubernetes with clear service boundaries, event-driven orchestration, idempotent processing, retry handling and production observability."),
 (r"integrat\w* security into|security into (the |your )?(application|development|software)|devsecops|shift(ed|ing)?[- ]left .{0,20}security|security .{0,40}ci/?cd .{0,60}(infrastructure|lifecycle)", "I build security in from the design stage rather than adding it later. In design reviews I set the trust boundaries, the data classification and the access model first. In code: review, input and schema validation at the boundary, and no secrets in code. In delivery: automated pull-request reviews, security analysis, regression tests and quality gates before a release; I designed such a pipeline for my current banking client. In operations: least-privilege access (OAuth/OIDC, RBAC), managed secrets, encryption and audit trails. The background is regulated finance at JPMorgan Chase, Morgan Stanley, Bank of America Merrill Lynch and Barclays, cryptographic license validation at Cadence, and institutional custody with MPC signing and HSM-backed keys in my current work."),
 (r"which compan(y|ies).{0,40}(resume|cv).{0,60}(llm|agentic|ai agent)|(build|built) and ship(ped)? (llm|agentic|ai)[- ]?(powered )?(or agentic )?(systems|products|features)", "Hyperion AI: an agentic platform (MCP tools with allowlists and budgets, a plan-validate-dispatch-observe-replan loop, evaluation gates) and LangChain/OpenAI retrieval workflows for smart-contract analysis, fraud detection and compliance research. Before that, Yahoo Finance: OpenAI/LangChain RAG research assistants (2022-2023)."),   # 2026-11-18 Pair Team: facts from the Hyperion AI / Yahoo Finance rules above
 (r"claude certification|anthropic (partner|certification)", "I don't hold a Claude certification yet. I use Claude Code daily for code analysis, debugging, test generation and parallel subsystem reviews."),
 (r"contract(ual)? (obligation|agreement|commitment)s?|obligations? (to|with) (your|a) (current|former|previous) employer|restrictive covenant|non-?compete|non-?solicit|post[- ]?employment (?:restriction|obligation|covenant|agreement)", "None. I have no non-compete, non-solicitation or other contractual obligation to my current employer that would restrict this role."),
 (r"password", "N/A"),   # never put a link or anything else in a password box
  # 2026-12-28 Aledade: years at director level or above (2021 to 2026), go-to-market and build-versus-buy stories, all from the resumes
  (r"(?=.*(how many|number of|years)).*\b(at|as|in) (the |a |an )?(director|executive|vp|c-suite|c-level)([ -]?level)?\b.{0,30}\b(or|and) (above|higher|up|senior)|(?=.*(how many|number of) years).*\b(director|executive)[- ](level|and above|or above|or higher)", "5"),
  (r"^(?!.*\b(how many|years of|in years|rate|scale of)\b)(?!.*\bbuild[- ](versus|vs\.?|or)[- ]buy)(?=.*\b(describe|tell|share|walk|explain|example|most complex|what|how)\b).*\b(go[- ]to[- ]market|gtm)\b", "Institutional tokenization: tokenized deposits and stablecoin issuance and redemption for banking partners, including a gold-backed ERC-3643 token and permissioned ERC-20 stablecoins for African banks. The buyer was never one person: the business side wanted the product, while architecture and technology risk review boards, legal, security and compliance each had to agree, so the reviews set the pace. I supported it from the technical side: I ran proofs of concept and proofs of value, did vendor due diligence and build-versus-buy assessments, and prepared the architecture decisions, risk assessments and production-readiness evidence for the review boards. What I designed to move it forward were the controls those reviewers care about: identity-based permissions, reserve-gated issuance and token lifecycle controls. I used benchmark evidence, demonstrations and clear decision records to guide adoption."),
  (r"^(?!.*\b(how many|years of)\b).*\bbuild[- ](versus|vs\.?|or)[- ]buy\b", "At Hyperion AI I had to choose between adopting an agent framework (LangGraph, CrewAI, AutoGen or OpenClaw) and building our own agent loop. I built a small native plan-validate-dispatch-observe-replan loop and kept defined integration paths to those frameworks. The reason was control and measurement: tool calls had to pass role-based allowlists, JSON-schema validation, execution budgets and approval-gated actions, and I wanted model, tool and orchestration time measured separately. Where a good standard or product existed I used it instead of building: MCP for tools, llama.cpp with GGUF models for serving, Pinecone and RedisVector for retrieval. I would make the same choice today: own the part that carries the risk and the measurement, and adopt the rest."),
 (r"(how many )?years (have you|of|in) (directly |people |engineering )?(managed|managing|management|led|leading|supervis\\w+)|how many years .{0,40}(managed|managing|led|leading|supervis\\w+) (software |engineering |technical )?(engineer|team|people|staff|report)|years of (people|engineering|team) management", "10"),   # applicant: 10+ years leading engineers (25+ years engineering overall)
 (r"most complex (ai )?agent(ic)?( or agentic workflow| workflow)? you.ve (personally )?(built|deployed)|describe the most complex (ai )?agent", "At Hyperion AI I built a multi-agent plan-validate-dispatch-observe-replan workflow over my own MCP client and 3 MCP servers (9 tools), running open-weight models (Qwen, gpt-oss, Llama) served through llama.cpp. A coordinator controls planning and replanning, reasoner and verifier roles check the steps, tool calls pass allowlists, schema validation and execution budgets, and every run leaves a trace that can be replayed and scored."),   # 6sense (Dec 3) "In 2-3 sentences, describe the most complex AI agent or agentic workflow you've personally built and deployed" - same facts as the rules below, kept to two sentences
 (r"name one (production )?(agent|agentic workflow)|production agent or agentic workflow you.ve built|first symptom that told you something was wrong", "Hyperion AI's agent platform: a multi-agent plan-validate-dispatch-observe-replan workflow over MCP tools (3 servers, 9 tools), with open-weight models served through llama.cpp. Every tool call passes role-based allowlists, JSON-schema validation and an execution budget, and every run writes a manifest and JSONL traces. When a run goes wrong I start from that evidence: the trace keeps model, tool and orchestration time apart and shows the step where the outcome changed, and a replay of the same run confirms the cause before anything is changed."),
 (r"earliest (you can|you could|possible|date).{0,25}start|when (can|could|would) you (be able to )?start|earliest start|notice (would|do) you need to give", "Immediately (available to start right away)"),
 (r"employment gaps?|gaps? in your (work|employment) history", "My complete work history, with dates, is on my resume."),
 (r"why are you (looking|searching|seeking) (for )?(a )?(new )?(opportunit|role|job|change)|why (are you|do you want to) (leave|leaving|move on|make a (move|change))|reason for (leaving|looking|change)", "I'm looking for a role where I can apply my mix of hands-on architecture and engineering leadership at larger scale, on AI, fintech and data-intensive products with real users and a strong engineering team. Hyperion AI gave me end-to-end experience building an agentic platform from zero; the next step is bringing that to a company with an established product and customers."),
 (r"^(?!.*(this application|this form)).*(do you use|have you used|are you (a |an )?(user|customer) of) (our|the|this) (product|app|platform|service)", "Yes, I use it regularly."),
 (r"(expect\w* to earn|earn per year|salary|compensation|pay).{0,160}(numerical|numeric|number only|digits only|numbers only)|(numerical|numeric) value.{0,80}(salary|earn|compensation|pay)", "250000"),
 (r"expect\w* to (earn|make)|earn per (year|annum)|annual earnings expectation", "$250,000 - $325,000 depending on scope"),
 (r"desired (annual |base )?pay|pay expectations?|expected pay|what (pay|rate) are you (looking|seeking)", "$250,000 - $325,000"),   # MSK 2026-12-27: "Desired Annual Pay:"
 (r"langsmith|(tracing|trace|debugging) session .{0,60}(bug|fix)|trace .{0,40}(used|helped) .{0,20}fix", "I debug from recorded evidence. At Hyperion AI every model and agent run wrote a manifest and JSONL task and trace records, with model, tool and orchestration time kept apart, so a failing run could be replayed and followed step by step. At Yahoo Finance I built observability and drift detection for language-model features with OpenTelemetry, Prometheus and Grafana, on a platform that ran 24x7. At JPMorgan Chase I built C++ and Java replay engines that parse the trading journal and reconstruct a production incident. My order is always the same: reproduce it, use the trace to narrow it to one component, fix the cause, and keep the failing case as a regression test."),
 (r"^what are your (career plans|career goals|long[- ]term (career )?goals)|where do you see (your career|yourself) in", "To keep leading AI and platform engineering where architecture and hands-on delivery meet: owning the technical direction of a product platform, building and growing strong engineering teams, and staying close to the code on the critical path, in AI, fintech and data-intensive products."),
 (r"^(?!.*(this application|this form|to apply|applying|cover letter)).*(used ai coding (agents|tools|assistants)|ai-native building|built something (meaningful )?(with|using) ai|coding agents?/tools)", "Yes. At Hyperion AI I built our benchmarking and agent-evaluation platform with Claude Code as a daily tool: parallel reviews of the platform's subsystems, generating its test and replay harnesses, debugging, and code analysis, with every AI-written change going through the same evaluation gates and code review as hand-written code. That let a very small team build and keep correct a 121-measure scorecard with 13 comparability checks. I also run open-weight models (Qwen, gpt-oss, Llama) through llama.cpp and vLLM for agent work, and use RAG for research."),   # the applicant's reviewed AI-usage answer, as a build example
 (r"^if other or (employee )?referral|^if (you selected )?(other|referral).{0,40}(describe|specify|name)", "N/A"),   # not referred; the source question is answered with the company's careers page
 (r"experience with (bitcoin|lightning|crypto|blockchain|web3|digital assets|defi|stablecoins?)|(bitcoin|crypto|blockchain|web3|digital asset|defi) experience", "My current work is digital-asset architecture for a banking and finance client: tokenized deposits, stablecoin issuance and redemption, gold-backed ERC-3643 and permissioned ERC-20 tokens for African banking partners, and institutional custody with Fireblocks, MPC signing and HSM-backed keys. At Hyperion AI (2023-2026) I built digital-asset systems in Rust (Tokio), C++17 and Go/gRPC: chain and RPC ingestion, DEX routing, wallet analytics and reconciliation across Ethereum, Solana and Hyperliquid. Before that, a C++17 smart order router for major DEXs at Motocho and an exchange architecture with Intel SGX enclaves at Ankr. I have not built directly on the Lightning Network, but the ingestion, reconciliation and latency discipline carry over directly."),
 (r"(engineering|technical|coding|architecture|architectural) (standards|patterns|principles|guidelines|best practices)|architectural patterns|standards across (a|the|your) (team|organi[sz]ation)", "At Yahoo Finance, as Chief Architect with 75+ engineers, senior managers and partners, I aligned product, design, legal, security and compliance on the APIs, the phased migration plan, cutover and rollback, and production readiness for a 24x7 service. At JPMorgan Chase I raised delivery standards across a 50+ organization in the U.S., U.K. and India through architecture reviews, TDD, test automation, CI/CD and DORA metrics. At Hyperion AI I established correctness gates, repeatable benchmarks and code review for the agent platform. For my current banking client I defined the quality gates and the human release controls for AI-generated changes. Adoption came through design reviews, demonstrations and clear decision records rather than by mandate."),
 (r"(rank|list|name|what are) (the |your )?(top \d+ )?skills?( sets?)? (that )?you('d| would) like to (further )?(develop|grow|build|learn)|skills? (do )?you (want|hope|would like) to (further )?(develop|grow|learn)", "1) Production AI agents over large data platforms: evaluation, reliability and cost control at scale. 2) Cloud and data-infrastructure cost engineering (FinOps) for data-heavy systems. 3) Growing engineering leaders and teams as the organization scales."),   # consistent with the applicant's CTO / architect direction
 (r"^i (hereby )?certify that (the |all |my )?(answers|information|statements)|^i (hereby )?certify that .{0,120}(true|correct|complete|accurate)", "Yes, I certify that my answers are true, correct and complete."),   # applicant: certification Yes (a free-text box, not a country)
 (r"\breferred by\b|\bwho referred\b|\breferr(ed|al)\b.{0,80}\bname\b|\bname of (the |your )?(referring )?(employee|referrer)\b", "N/A"),   # not referred: never the applicant's own name
 (r"(require|need) any (special )?accommodations?|accommodations? (during|for) (the )?interview", "No."),
 (r"describe any need for (a |an )?(reasonable )?accommodation|need for (a |an )?(reasonable )?accommodations?\b|(any|what) accommodations? (would|do|will) you (need|require)", "None."),   # Lyft (Oct 22): the free-text accommodation question got the generic essay
 (r"(currently|presently) (based|located|living|residing) (in|near|around) (nyc|new york|manhattan|brooklyn)|are you (based|located|living) (in|near) (nyc|new york)|(live|living) (near|within commut\w+ distance of) (nyc|new york|the (nyc|new york) office)", "Not yet: I live in Santa Clara, California, and I am willing to relocate to New York City and commute to the office as the role requires."),
 (r"(what|which) do you think (are|is) (our|the) (most complex|biggest|hardest) (technical )?challenges?", "From the outside, I would expect the hardest problems to be: keeping the core transaction path fast and available under load; guaranteeing correctness of money and state movement through retries, reversals and partial failures (idempotency, ledgers, reconciliation); and scaling the platform and the team without losing auditability. I have worked on each: sub-250-microsecond execution paths in electronic trading, journal and replay systems at JPMorgan Chase for deterministic recovery and reconciliation, and custody-sensitive reconciliation at Hyperion AI. I would want to learn where your current bottlenecks actually are before prioritizing."),
 (r"geometric processing|3d/cad|\bcad\b|computational geometry|mesh processing", None),
 (r"(what|which) (programming )?languages are you (most )?(comfortable|proficient|experienced|strongest)|languages are you most comfortable coding in", "Python, Go, Rust (Tokio), C++, C#/.NET and Java; also TypeScript/JavaScript (including Node.js and React.js), Solidity, SQL and shell scripting"),
 (r"how (quickly|soon) are you looking to (start|begin|make a move)|how quickly (can|could|would) you (start|join)", "I can start right away - within two weeks of an offer at most."),
 (r"address line 2|apartment|\bapt\b|(?<!\btest )(?<!\bbusiness )\b(?:suite|unit)\b(?=\s*(?:$|[#/,:;(?*.&-]|numbers?\b|nos?\b|or\b|and\b|if\b))|\(brazil only\)|\bcep\b", None),
 (r"(home |mailing |current )?address[ ,-]*city|^city\*?$", "Santa Clara"),
 (r"(home |mailing |current )?address[ ,-]*(state|province)|^state( ?/ ?province)?\*?$", "California"),
 (r"(home |mailing |current )?address[ ,-]*country", "United States"),
 (r"today'?s date( of application)?", __import__("datetime").date.today().strftime("%m/%d/%y")),
 (r"if you answered (extensively|yes) or (moderately|no)? ?.{0,40}(ai|above question)|if you answered extensively", "Daily: Claude Code for code analysis, debugging, test generation and parallel subsystem reviews; open-weight models (Qwen, gpt-oss, Llama) through llama.cpp and vLLM for agent work; and RAG for research. At Hyperion AI (2023-2026) I also built agentic systems myself: MCP servers, multi-agent orchestration and evaluation harnesses."),
 (r"finra licen[sc]e|securities licen[sc]es? (do you|you) (currently )?hold", "None"),
 (r"(what|which) (other )?languages (do you|can you) (speak|communicate|read|write)|languages? (spoken|you speak)|spoken languages|languages of fluency|list all languages", "English (full professional proficiency), Tamil and Hindi."),
 (r"graduation (year|date)|year (of|(did )?you) graduat|when did you graduate", "1995"),
 (r"(share|provide|give) (some )?detail(s)? on your experience with python|describe your (experience|background) (with|in) python|your python experience", "Python is one of my core languages. At Hyperion AI I built a Python/llama.cpp model-and-agent evaluation platform (endpoint management, interactive chat, benchmark jobs, saved-run comparison), and at Motocho FastAPI backend services for exchange connectivity and market data. Earlier, in electronic trading, I built FPGA-facing test, replay and regression infrastructure in C++ and Python, and automated trading-lifecycle operations with Python, Perl and Shell."),
 (r"experience with java or go(lang)?|experience with go(lang)? or java|java or golang", "Yes, both. Go: at Hyperion AI I built Rust, C++ and Go/gRPC services for chain and RPC ingestion, WebSocket streams and wallet analytics; at Motocho, Go and FastAPI backend services on Kubernetes for exchange connectivity and market data; and at Ankr I designed a cryptocurrency-exchange architecture on Go/gRPC microservices with Intel SGX enclaves, Kubernetes, Redis and AWS Lambda. Java: at JPMorgan Chase I architected execution paths in C++ and Java at sub-250-microsecond latency, and built C++/Java replay and backtesting engines for journal parsing and OMS integration."),
 (r"building products (vs\.?|versus|or|and) systems|products (vs\.?|versus) (platforms|systems|infrastructure)", "Mostly systems, with end-to-end product ownership on top. On the systems side: as Chief Architect at Yahoo Finance I moved the Finance platform (quotes, charts, portfolios, screeners, research; about 40M daily and 150M monthly users) from bare metal to AWS; in trading I architected execution paths in C++ and Java at sub-250-microsecond latency; and at JPMorgan Chase I built journal and replay streams that other engineers built on. On the product side: as CTO and co-founder of Hyperion AI I owned the product from the agentic platform and benchmark scorecard through to what we shipped to institutional partners. I am strongest where the two meet: platforms whose users are other engineers or demanding customers, where reliability and performance are the product."),
 (r"(describe|tell us about) your agentic ai experience|agentic ai experience|experience (with|building) (ai )?agents|where have you used agentic", "At Hyperion AI, as CTO and Technical Co-Founder, I built our agentic platform: MCP clients and servers (3 servers, 9 tools), a multi-agent plan-validate-dispatch-observe-replan loop, open-weight model serving (Qwen, Llama 3.3-70B, gpt-oss) through llama.cpp, and a reproducible 121-measure benchmarking scorecard informed by MLPerf Inference and BFCL, with correctness gates and replayable traces. Before that, at Yahoo Finance, I architected RAG-based research assistants on top of the Finance platform."),
 (r"^if (yes|so),?.{0,80}(while (working|employed)|when you (worked|were employed)|employee (id|number)|dates of (employment|service)|former (manager|supervisor)|your role (there|at))", "N/A"),
 (r"(describe|tell us about) a time you used ai to improve your (work|productivity|team)|used ai to improve your work", "At Hyperion AI I used Claude Code for parallel reviews of our benchmark platform's subsystems and to generate its test and replay harnesses. What worked: a very small team built, and kept correct, a 121-measure scorecard with 13 comparability checks, because every AI-generated change went through the same evaluation and review gates as hand-written code. What I would change: start each subsystem with a short written spec and a handful of hand-written, spec-level test cases, then let AI generate the rest, so generated tests check intended behaviour rather than mirroring the code as written; and track the time saved more formally so the gains are measured, not anecdotal."),
 (r"where did you (complete|earn|get|receive|obtain|do) your (undergraduate |bachelor'?s? |university |college )?(degree|studies|education)|where did you (go to|attend|study at) (college|school|university)|which (university|college|school) did you attend", "University of Madras (Bachelor of Engineering, Computer Science and Engineering)"),
 (r"if you (will )?require relocation|relocation.{0,60}(timeline|self-funded|without employer assistance)", "No relocation is needed for a Bay Area role: I live in Santa Clara, California. For a New York role I am willing to relocate to New York City within about three months of an offer."),
 (r"personally (completed|filled|prepared|written|wrote) (out )?(this|the|my) (application|form)|completed (this|the) application (myself|personally|on my own)|(filled|written) (out )?(this|the) application (myself|personally)|(completed|submitted) by (me|the candidate) (personally|alone)", None),
 (r"^(?!.*\b(agent|project|workflow|system|product|tool|company|school|reference|referr)).*(first and last name|legal name|full legal name|^(full )?name\b(?!\s+(one|a|an|the|two|three|some|any|your|of)\b)|^your name|_systemfield_name)", P["name"]),
 (r"first ?name", first),(r"last ?name|surname|family name", last),
 (r"preferred mobile phone number for contact|what is your (preferred )?mobile (phone )?number", "({}) {}-{}".format(*[re.sub(r"\D", "", P["phone"])[-10:][i:j] for i, j in ((0, 3), (3, 6), (6, 10))])),   # 10-15 Elevance asks for (xxx) xxx-xxxx in a long label (the short-label phone rule below does not apply)
 (r"best phone number to (contact|reach) you", P["phone"]),   # Kohl's 2026-10-29 long phone label (the short-label phone rule below does not apply)
 (r"preferred name", first),(r"^(?=.{0,70}$)(?!(?!.*\b(?:reach|contact) you\b).*\b(?:have you|describe|explain|tell (?:us|me) (?:about|how|what)|walk (?:us|me)|experiences?|improve|built|building|example|your approach|how (?:do|did|would|have|has|should|could|does) (?:you|your|an?|the|our|we)|what (?:do|did) you (?:know|think|like|notice|learn))\b)(?!.*\be-?mails? (?:systems?|infra\w*|deliver\w*|market\w*|campaigns?|services?|platforms?|security|automation|servers?|products?|engines?)\b).*e-?mail", P["email"]),(r"^(?=.{0,70}$)(?!(?!.*\b(?:reach|contact) you\b).*\b(?:have you|describe|explain|tell (?:us|me) (?:about|how|what)|walk (?:us|me)|experiences?|improve|built|building|example|your approach|how (?:do|did|would|have|has|should|could|does) (?:you|your|an?|the|our|we)|what (?:do|did) you (?:know|think|like|notice|learn))\b)(?!(?!.*\bnumber).*\b(?:(?:tele)?phone|mobile)s? (?:apps?|applications?|games?|platforms?|systems?|engineer\w*|develop\w*|products?|screen\w*|interviews?|calls?|first|sdks?|web|support|agents?|payments?|banking|wallets?|extension|ext\b|device|type)).*(phone(?!tic)|mobile|contact number)|^tel\b|^telephone(?! (?:screen|interview|system|call))", P["phone"]),   # 10-14: short field labels only (Alt's long essay question mentions the "mobile app")
 (r"\bzip\b|zip.?code|postal|post ?code", P.get("zip","")),
 (r"(what|which) (types?|kinds?) of (roles?|positions?|jobs?) (are|would) you (be )?interested in|roles? (are you|you are) (most )?interested in", "Engineering leadership and senior technical roles in AI/ML: CTO, VP / Head / Director of Engineering or AI, Engineering Manager for AI teams, and Principal / Staff / Distinguished Engineer or AI Architect roles building LLM, data-platform and distributed systems."),
 (r"(list|describe|what are) your (relevant )?(technical )?skills( and competencies)?|relevant technical skills|technical competencies", "AI/ML and LLM systems (RAG, agentic workflows, evaluation, inference optimization); Python, Go, Rust and C++; distributed and low-latency streaming systems (Kafka); cloud and infrastructure (AWS, Kubernetes, Terraform); data platforms (Spark, PostgreSQL, vector databases); and leading engineering organizations as CTO and co-founder of Hyperion AI and at Yahoo (75+ engineers) and JPMorgan (50+ engineers)."),
 (r"\b(?:verif\w*|evidence|proof|documentation) (?:of|for) (?:your )?(?:legal )?(?:right|eligibility|authori[sz]ation) to work\b", "Yes"),
 (r"\b(?:what|which) percent(?:age)?\b.{0,60}\btravel", "25%"),   # applicant 2026-10-15: travel up to 25%
 (r"country( of residence| you (live|reside) in)?$|^country\b|which country|country of residence", "United States"),
 (r"sponsorship needs?|require (employer |visa |company )?sponsorship|sponsorship to work|need sponsorship", "None. I am a US citizen and need no sponsorship or visa transfer."),
 (r"where do you (currently )?(reside|live)|city,? state|current city|city and state|city of residence|what city do you live", "Santa Clara, CA"),
 (r"^nationality$|your nationality|nationality\b.{0,20}(:|\*|$)", "United States (U.S. citizen)"),
 (r"age (range|bracket|group)|what is your age|select your age", ["40-49","40 - 49","40 to 49","45-49","40-44"]),   # applicant (2026-10-04)
 (r"most interesting (paper|blog|article|documentation|post)|paper, blog post, or documentation", "Anthropic's 'Building effective agents' post - it matches what we learned building Hyperion AI the hard way: simple composable patterns (routing, tool use, evaluator loops) beat heavyweight agent frameworks in production, and the discipline of keeping a human-verifiable boundary around each agent step is what makes the system debuggable. I pair it with the MCP spec docs, which turned our one-off tool integrations into a clean contract."),
 (r"(more than |over )?(three|3)\+? years .{0,30}(deploying|delivering|implementing) .{0,30}(solutions|products)? ?(at|with|for) (customer|client)", ["Yes","YES","yes"]),
 (r"held a u\.?s\.? security clearance|security clearance in the past|(hold|have|held) .{0,25}security clearance", "N/A - I have never held a U.S. security clearance."),   # applicant is a US citizen but has never held a clearance; never answered otherwise
 (r"(able|willing) to (work|be|commute) (from|in|into) (the |our )?office [123] days?|office [123] days? (a |per )?week|office [123] days?\s*/\s*week|work (from|in) the office (up to )?[123] days?|in[\s-]*office [123] days?", ["Yes","YES","yes"]),   # applicant (2026-10-04): yes to office presence up to 3 days/week (4- and 5-day asks stay excluded/flagged)
 (r"u\.?s\.? person\b|citizen, legal permanent resident", ["Yes","YES","yes"]),
 (r"where have you most recently worked|most recent place of (work|employment)", P["org"]),
 (r"llm (feature|capability|product) you (shipped|built|launched)|feature you shipped.{0,60}(measure|metric|impact)", "At Yahoo Finance I architected OpenAI/LangChain research assistants over news, SEC filings, fundamentals and portfolio data: filing explainers, earnings summaries and stock comparisons. We tracked them with LLM observability and drift detection (OpenTelemetry, Prometheus, Grafana), fairness evaluation and bias audits. At Hyperion AI I measured agents with a 121-measure scorecard and 13 comparability checks: task quality, tool-call success, time to first token and time per output token, with model, tool and orchestration time kept apart."),
 (r"involvement with the codebase|how (hands.?on|involved) (are|were) you .{0,40}(code|codebase|technical)", "Deeply hands-on: I write and review production code daily (Python, Go, TypeScript), own architecture end to end, and built core services of Hyperion AI's agentic platform myself while leading the engineering team."),
 (r"what does .{0,5}ai.?first.{0,5} mean (to you|in your)", "AI-first means every workflow starts from the question of what the model should do and what the human should verify: I design systems where agents draft, retrieve and act with tool access, humans own the quality gates, and evaluations keep regressions out. It is also how I work personally - Claude for coding and design, GPT for testing, Cursor for general coding, Perplexity for research - every day."),
 (r"countries .{0,30}(right|authori[sz]ed|eligible) to work|(right|eligib\w+) to work|which countr|what countr", "United States"),
 (r"compensation expectations?|salary expectations?|(desired|expected|target) (annual )?(salary|compensation|comp\b|base)|on[- ]target earnings|\bote\b|(desired|expected|target) (annual |total )?(earnings|income)|\bbase (\(\$?usd\) |salary |pay |compensation )?expectations?", "$250,000 - $325,000 (negotiable, depending on scope)"),   # applicant (2026-10-03): broad $220-350K; must outrank the employer-name rules below
 (r"(generative )?ai tools?.{0,80}(involved|used|assist\w*).{0,60}(application|applying|candidacy)|platforms and techniques.{0,60}ai|ai.{0,30}(involved|used) in (your|this) application", "AI tools are part of my daily engineering workflow: Claude for coding and design, GPT for testing, Cursor for general coding, Lovable for prototyping, and Perplexity for research. For this application I used AI-assisted tooling to help prepare and fill the form from my own resume and background, and I reviewed and stand behind every answer."),   # applicant (2026-10-02): honest AI-in-application disclosure
 (r"(describe )?your ai stack|ai stack and how you use it|(your )?edge with ai\b", "My daily stack: Claude for coding and design, Claude Code for code analysis, debugging and test generation, GPT for testing, Cursor for general coding, Lovable for prototyping and Perplexity for research, always behind review and evaluation gates. At Hyperion AI (2023-2026) I built and evaluated agents (MCP tools, multi-agent planning loops), and I run open-weight models locally through llama.cpp for benchmarking. My edge is pairing that hands-on agent work with a long background in production systems architecture (low-latency execution at JPMorgan Chase, Chief Architect at Yahoo Finance), so I treat AI output like any other production dependency: evaluated, observable and reversible."),   # Lunon 10-21; the applicant's stated stack (2026-10-02) and Hyperion AI agent work
 (r"use of ai tools?|which ai tools|ai tools (do you use|in your (work|workflow|day))|how (do|often do) you use ai|experience (with|using) ai tools", "Daily. Claude for coding and design, GPT for testing, Cursor for general coding, Lovable for prototyping, and Perplexity for research - alongside the agentic AI platform I built at Hyperion AI (2023-2026)."),   # applicant (2026-10-02): daily AI stack
 (r"^company name|^(most recent |current )?(company|employer)( name)?$|name of your .{0,30}(company|employer)|(current|most recent|last) .{0,20}(company|employer)", P["org"]),
 (r"start (date )?year|^from year|start \(year\)", "2023"),
 (r"end (date )?year|^to year|end \(year\)", "2026"),
 (r"if (you answered|yes,? please|applicable)|not applicable|type 'n/a'|government entity|please (list|specify|explain).*(if|when) (yes|applicable)", "N/A"),
 (r"^(street |home |mailing )?address", P["location"]),
 (r"^(?!.*\b(tell us about|describe|a time (when|you)|walk us through|example of)\b).*((how|where) did you (first |initially )?(hear|learn|find out|come across)|hear about (us|this|the)|hear of (us|this))", "LinkedIn"),   # 'How did you hear about Hex? (eg LinkedIn, Friend, ...)': the source, not the profile URL
 (r"^\s*linked[il]n (profile|url|profile url)\b(?!.*(tell us|describe|explain|share an example|walk us through))", P["linkedin"]),   # CircleCI (Dec 3): a 200-character label that starts "LinkedIn Profile (Due to an industry-wide increase in fraudulent applications ...)"
 (r"^\s*please (link|provide|share|enter|add|include)( a| your)?( valid| current)? linked[il]n( profile| url| profile url)?\b", P["linkedin"]),   # 2026-12-16 Squarespace: "Please link a valid LinkedIn Profile with photo included. ..." (over 120 characters, so the general LinkedIn rule skipped it)
 (r"^(?!.{120,})(?!(?!.*\b(?:links?|urls?|share|provide|profile|username|handle)\b).*\b(?:have you|improve|how (?:do|did|would|have|has|should|could|does) (?:you|your|an?|the|our|we)|what (?:do|did) you (?:know|think|like|notice|learn))\b)(?!.*(tell us|describe|what happened|words or (less|fewer)|explain|share an example|a time (when|you)|walk us through)).*(linkedin|linkedln)", P["linkedin"]),(r"^(?!.{120,})(?!(?!.*\b(?:links?|urls?|share|provide|profile|username|handle)\b).*\b(?:have you|improve|how (?:do|did|would|have|has|should|could|does) (?:you|your|an?|the|our|we)|what (?:do|did) you (?:know|think|like|notice|learn))\b)(?!.*(tell us|describe|what happened|words or (less|fewer)|explain|share an example|a time (when|you)|walk us through))(?!(?!.*\b(?:links?|urls?|profile|username|handle)\b).*github (?:copilot|actions?|enterprise|workflows?|codespaces)).*(github|git (repo|repository|profile)|url to your git)", P["github"]),(r"^(?!.{120,})(?!(?!.*\b(?:links?|urls?|share|provide|profile|username|handle)\b).*\b(?:have you|improve|how (?:do|did|would|have|has|should|could|does) (?:you|your|an?|the|our|we)|what (?:do|did) you (?:know|think|like|notice|learn))\b)(?!.*(tell us|describe|what happened|words or (less|fewer)|explain|share an example|a time (when|you)|walk us through))(?!.*(passcode|pass code|password|passphrase|access code))(?!.*\bportfolio (?:manage\w*|compan\w*|construction|risk|analytics|optimi\w*|track\w*|monitor\w*|of (?:products|companies|clients|accounts))).*(portfolio|website|personal site)", P["github"]),   # 2026-11-16: never a link in an essay-style question (DataGrail's 'customer websites ... 150 words' essay got the GitHub URL)
 (r"current (company|employer)|most recent (company|employer)|^company$|^employer$", P["org"]),
 (r"^(?!.*\b(how|describe|explain|tell us|ways?)\b).*(current (title|role)|job title|^title$)", "CTO & Technical Co-Founder / Principal Architect"),
 (r"^(current |your |home )?location\b|^city\b|where (are you|do you) (based|live|located)", P["location"]),
 (r"^(?!.*\bdeferred\b)(?:.|\n)*(salary|compensation|pay expectation|desired (base|comp)|expected (base|salary|comp))", "$250,000 - $325,000"),   # 2026-12-12: never on "what deferred compensation do you currently have" (iCapital got the salary range there; the applicant answers that one)   # applicant (2026-10-03): broad $220-350K
 (r"today'?s date|date of application|application date|date \(mm/dd/yy", time.strftime("%m/%d/%y")),
 (r"^(?!.*\b(how|describe|explain|tell us|ways?)\b).*current (occupation|job title|title|role|position)|^occupation|your occupation|what do you (currently )?do for work", "CTO"),   # applicant's answer
 (r"earliest .{0,50}start|when .{0,40}(start|join|begin)|start date|available to start|availability", "Immediately (available to start right away)"),   # applicant: available immediately (Hyperion AI ended June 2026)
 (r"(what is |what's )?your current location|current location|where (are|do) you (currently )?(located|based|live|living|reside)|city,? state", "Santa Clara, California"),   # applicant's answer
 (r"sponsor", "No sponsorship required. I am a US citizen."),   # applicant's answer
 (r"citizenship|citizen", "US Citizen"),
 (r"dog or a ghost|ghost or a dog", "Dog. Loyal to the team, curious about everything, and always shows up with energy."),   # applicant's choice (Miter)
 (r"what city|which city|city (do|are) you (currently )?(live|living|based|located)", "Santa Clara, CA"),
 (r"where in the (united states|us|u\.s\.) will you (be )?work|desired (work )?location|preferred (work )?location|work location|where will you (be )?work(ing)? from", "Santa Clara, California"),   # applicant's answer   # applicant's answer
 (r"physical technology|invented in the last \d+ years|invention (do you|you) (most )?admire|technology .{0,30}(most )?admire", "The railroad, together with the electrical switch and the light bulb. Railroads turned distance into a schedule, switches made control programmable, and the light bulb turned time into something we design around; the same systems thinking is what I bring to software."),   # applicant's picks
 (r"customer feedback .{0,60}(feature|roadmap|product)|feedback .{0,40}translated? .{0,40}(feature|roadmap)", "At Yahoo Finance I built natural-language research workflows for editorial and product teams around the questions they ask about financial news, company fundamentals and historical data. At Hyperion AI I presented AI, blockchain and control trade-offs to institutional partners and turned what came back into engineering priorities. In my current work, banking partners' requirements shaped the token design directly: identity-based permissions, reserve-gated issuance and token lifecycle controls."),   # based on the applicant's resume
 (r"shipped in the last|thing you shipped|something you (recently )?shipped|what did you personally own|recent project where you served as a technical leader|drove architectural direction|production ai or llm[- ]based system you personally|ai or llm[- ]based system you (personally )?(designed|built|shipped)", "Most recently, as CTO and Technical Co-Founder at Hyperion AI, I built our agentic platform: MCP clients and servers (3 servers, 9 tools), a multi-agent plan-validate-dispatch-observe-replan loop, open-weight model serving (Qwen, Llama 3.3-70B, gpt-oss) through llama.cpp, and a reproducible 121-measure benchmarking scorecard informed by MLPerf Inference and BFCL, with correctness gates and replayable traces."),
 (r"anything unusual in your background|unusual (about|in) your background|what sets you apart|unique about your background", 'My background spans three worlds that rarely meet in one person: sub-millisecond trading systems at JPMorgan Chase and Morgan Stanley, a consumer platform at Yahoo Finance serving about 40M daily and 150M monthly users, and hands-on agentic AI as CTO and Technical Co-Founder of Hyperion AI. I still write critical-path Python, Rust, C++ and Go, so I can lead the architecture and build the hardest parts myself.'),
 (r"excited to apply|why .{0,20}excited|excites you about (this|the) (role|company|position)", (ANS.get("why_us") or "\x00WHY_US\x00")),
 (r"example of (outstanding|exceptional|your best) work|outstanding work|proof of excellence|evidence of excellence", ANS.get("impact","")),
 (r"right hire|right (person|fit|candidate) for (this|the) (role|position)|why should we hire you|why (are you|you're) a (great|good|strong) fit", (ANS.get("why_us") or "\x00WHY_US\x00")),
 (r"(most recent )?team you('re| are) (currently )?managing|team you manage|project you('re| are) involved in", "In my current self-employed engagement for a banking and finance client I lead 8 blockchain developers and engineers. Before that, as CTO and Technical Co-Founder of Hyperion AI (2023-2026), I led a 15+ founding team. The main project was the agentic platform: multi-agent orchestration (plan, validate, dispatch, observe, replan), MCP servers and tools, open-weight model serving through llama.cpp, and an evaluation scorecard. I owned the architecture and stayed hands-on in model evaluation, agent orchestration and the performance-sensitive services. Earlier, at Yahoo Finance, I directed 75+ engineers and partners through the platform's bare-metal-to-AWS modernization."),
 (r"staying technically hands[- ]on|stay(ing)? hands[- ]on|how (do you|are you) stay(ing)? technical", "I still write critical-path code in Python, Rust, C++ and Go. At Hyperion AI I built the agent orchestration loop, the MCP servers and the evaluation platform hands-on while leading a 15+ team, and in my current engagement I work directly in the architecture, prototypes and reviews with a team of eight. I also run open-weight models myself, so my architecture calls stay grounded in what actually runs."),
 (r"complex(est)? .{0,40}(infra|infrastructure) tooling|built with (infra|infrastructure) tooling|terraform, kubernetes|with terraform|kubernetes, pulumi", "The largest was Yahoo Finance's bare-metal-to-AWS modernization, which I led as Chief Architect: a platform serving about 40M daily and 150M monthly users, moved in phases with cutover and rollback plans, 24x7 operation and 75+ engineers and partners. For infrastructure tooling I work with Terraform, Kubernetes and CI/CD pipelines: at Cadence I automated a license platform on Kubernetes, and at Barclays Capital I built deployment pipelines with Jenkins and Puppet for global trading applications."),
 (r"city from which you plan|city you plan (on|to) work|plan on working from", 'Santa Clara, CA'),
 (r"most complex enterprise cloud|enterprise cloud deployment|cloud (deployment|platform) you('ve| have) been responsible|most complex distributed or cloud|most complex (distributed|cloud-based|backend) (or cloud-based )?(backend )?system", 'As Chief Architect at Yahoo Finance I was responsible for moving the Finance platform (quotes, charts, portfolios, screeners, research; about 40M daily and 150M monthly users) from bare metal to AWS: architecture, phased migration, cutover and rollback planning, and 24x7 operation, directing 75+ engineers and partners. Earlier at JPMorgan Chase I architected multi-asset execution platforms designed for the 100K-500K TPS range.'),
 (r"ideal start-?date|start-date|when would you like to start", 'Immediately'),
 (r"^(?!.*(san francisco|bay area|\bsf\b|palo alto|mountain view|sunnyvale|san jose|santa clara|menlo park|redwood city|san mateo|oakland|emeryville|berkeley|fremont|newark,? ca|cupertino|milpitas|burlingame|foster city|san carlos|los gatos|new york|\bnyc\b|manhattan|brooklyn|los angeles|remote)).*((in[- ]person|in (the|our|an?) (\w+ )?(office|hq|headquarters)|in[- ]office|on[- ]?site|hybrid|days? (a|per) week|times (a|per) week|commut).{0,200}\b(charlotte|nashville|dallas|fort worth|plano|frisco|irving|austin|houston|san antonio|denver|boulder|chicago|boston|seattle|bellevue|redmond|atlanta|alpharetta|salt lake|lehi|phoenix|scottsdale|tempe|raleigh|durham|cary|pittsburgh|philadelphia|washington,? d\.?c|arlington|reston|mclean|herndon|columbus|detroit|ann arbor|minneapolis|st\.? louis|kansas city|miami|tampa|orlando|jacksonville|portland|san diego|irvine|charleston|richmond|indianapolis|cincinnati|cleveland|baltimore|jersey city|hoboken|newark,? nj|princeton|stamford|hartford|providence|milwaukee|omaha|louisville|memphis|new orleans|oklahoma city|tulsa|albuquerque|boise|las vegas|sacramento|knoxville|chattanooga|johnson city|goodlettsville)\b|\b(charlotte|nashville|dallas|fort worth|plano|frisco|irving|austin|houston|san antonio|denver|boulder|chicago|boston|seattle|bellevue|redmond|atlanta|alpharetta|salt lake|lehi|phoenix|scottsdale|tempe|raleigh|durham|cary|pittsburgh|philadelphia|washington,? d\.?c|arlington|reston|mclean|herndon|columbus|detroit|ann arbor|minneapolis|st\.? louis|kansas city|miami|tampa|orlando|jacksonville|portland|san diego|irvine|charleston|richmond|indianapolis|cincinnati|cleveland|baltimore|jersey city|hoboken|newark,? nj|princeton|stamford|hartford|providence|milwaukee|omaha|louisville|memphis|new orleans|oklahoma city|tulsa|albuquerque|boise|las vegas|sacramento|knoxville|chattanooga|johnson city|goodlettsville)\b.{0,200}(in[- ]person|in (the|our|an?) (\w+ )?(office|hq|headquarters)|in[- ]office|on[- ]?site|hybrid|days? (a|per) week|times (a|per) week|commut))", "No. I live in the San Francisco Bay Area and am looking for remote US roles, or hybrid / on-site roles in the Bay Area or New York."),   # 2026-11-18 Palmetto (see the matching CHOICE rule)
 (r"(from )?which .{0,40}office (are|would) you .{0,40}(excited|want|prefer|like|able|willing|plan) to work", "San Francisco"),   # Flock Homes (Dec 3): SF or Denver office; the applicant lives in the Bay Area
 (r"in-?person 5x a week|5x a week|five days a week|5 days a week", 'I am based in the SF Bay Area (Santa Clara) and can work hybrid in San Francisco; I am not looking for a five-days-a-week in-office role.'),
 (r"fastest .{0,20}measurable outcome|measurable outcome you (initiated|delivered)|most measurable (impact|outcome)", "At Hyperion AI I initiated and delivered a reproducible 121-measure benchmarking scorecard with 13 comparability checks for our agent platform, informed by MLPerf Inference and BFCL. It let us compare open-weight models and settings on the same workloads, so platform decisions rested on evidence instead of guesswork."),
 (r"client-?facing experience|customer-?facing experience", "Extensive. In my current engagement I work directly with a banking and finance client and its banking partners on tokenized deposits and stablecoins. At Hyperion AI I presented AI, blockchain and control trade-offs to institutional partners and turned the findings into engineering priorities. Earlier, as a consultant, I delivered systems for clients such as JPMorgan Chase, Goldman Sachs, Tradeweb and BEA Systems."),
 (r"resource[- ]constrained|scoped an? solution|limited (resources|budget)|constrained (setting|environment)", "At Hyperion AI we were a founding team with a startup's budget, so I scoped the AI work around evidence. I built a benchmarking platform first, profiled open-weight models from 1.5B to 70B parameters for quality, throughput, latency and memory, set reasoning and output budgets from those measurements, and gave each agent role its own model endpoint. It made sense because the limits were cost and latency, and the scorecard showed what each trade-off did to quality."),
 (r"(explain|describe) .{0,40}data engineering .{0,40}non-technical|data engineering to a non-technical", "Data engineering is the plumbing and quality control behind every number and AI answer a company relies on. Data arrives from many places (apps, sensors, partners) in messy, inconsistent forms. Data engineers build the pipelines that collect it, clean and standardise it, check it for errors, and store it so analysts, dashboards and AI models can use it with confidence. The process is: capture the data, move it reliably, transform it into a consistent shape, validate it, and serve it to the people and systems that need it, while monitoring every step so problems are caught before they reach a decision."),
 (r"describe how you use ai tools|how you would apply ai to improve the role|use ai tools in your work today|^(?!.*(this application|this form|to apply|applying|cover letter|resume)).*how (you have|have you|do you|you) (used?|leverag\w+) (ai|llm|generative ai)(-assisted| assisted)?( engineering| coding| development| software)? tools", "Every day. I use Claude Code for code analysis, debugging, test generation and parallel subsystem reviews, open-weight models (Qwen, gpt-oss, Llama) through llama.cpp and vLLM for agent work, and RAG for research. A specific example: at Hyperion AI I used Claude Code for parallel reviews of the benchmark platform's subsystems and to generate its test and replay harnesses, which let a very small team build and keep correct a 121-measure scorecard with 13 comparability checks. In this role I would apply the same discipline: AI-assisted development behind evaluation and review gates, and model features measured offline on versioned datasets before they reach users."),
 (r"platform or foundational service|foundational (service|platform|system) you (designed|built)|other engineers built on top", "At JPMorgan Chase I led the low-latency multi-asset trading infrastructure and extended its lock-free journal protocol so execution events were also published as real-time JSON/XML streams. The problem: risk analytics, regulatory reporting, post-trade reconciliation and settlement all needed the same trade events, reliably and in order. The trade-off was that the journal sat on a sub-250-microsecond execution path, so publishing could never slow execution: the design relies on lock-free queues, ring buffers and zero-copy hand-off, with the journal as the record that consumers can replay from. The same journals drove our replay and backtesting engines for recovery and incident reconstruction."),
 (r"multi-tenant .{0,80}single-tenant|single-tenant .{0,60}(government|gov)[- ]?cloud|hardest platform (problems|challenges)", "The hardest problems: 1) One codebase and release train across many isolated deployments: per-deployment configuration instead of forks, automated provisioning (Terraform/Kubernetes), and upgrades rolled out with canaries and per-deployment rollback. 2) Tenancy assumptions hidden in the data layer (tenant filters, shared caches, background jobs, search indexes, analytics) that must still hold when the deployment itself is the boundary. 3) Government-cloud constraints: no calls out to shared SaaS services (LLM APIs, telemetry, email), FIPS-validated cryptography, customer-managed keys, and restricted operator access. 4) Observability and support without direct access: telemetry that can leave the boundary, and runbooks the customer's operators can follow. 5) AI features whose models must run inside the boundary. I have built comparable isolation before: entitlement infrastructure at Cadence (over 2 million daily license checkouts) and multi-tenant white-label onboarding with isolated ledger-backed audit trails at Hyperion AI."),
 (r"faster or cheaper at scale|(faster|cheaper) .{0,30}not just correct", "At Hyperion AI we ran open-weight models (Qwen, gpt-oss, Llama 3.3-70B) for our agents, and the trade-off was answer quality against latency and memory. I profiled prefill and decode throughput, time to first token, time per output token, memory footprint, serving slots and CPU allocation, and kept model, tool and orchestration time apart. From those measurements I refined the reasoning and output budgets and used per-role model endpoints, so each agent role could run on a model that fits it. A 121-measure scorecard with 13 comparability checks guarded quality, so faster never quietly meant worse."),
 (r"ambiguous problem|no clear spec|without a (clear )?spec|scoping something yourself", "At Hyperion AI the open question was which open-weight models could run our agents well enough. I wrote down the decisions the work had to support, then built a reproducible benchmark harness with run manifests and JSONL traces, a 121-measure scorecard with 13 comparability checks, and a UI with saved-run comparisons and live agent timelines for engineering review. That turned an open question into model choices we could defend with evidence."),
 (r"built inside a customer'?s environment|inside (a|the) (customer|client)'?s? (environment|infrastructure)", "At Hyperion AI I built multi-tenant white-label KYC/AML onboarding: Canton/Daml issuer, holder and verifier contracts, reusable credentials, Plaid verification and isolated ledger-backed audit trails. What makes a partner's environment harder than your own is that their identity, approval and control rules come first. I designed for that: tenants kept apart, a separate audit trail for each, and explicit approve, suspend, reactivate, revoke and verify steps, so every decision can be shown later."),
 (r"(worked on|built) that you were proud of|something you('re| are) proud of|favou?rite projects?", ANS.get("impact","")),
 (r"infrastructure that supported ai agents|autonomous workflows|dynamically generated and executed tasks", "Yes. At Hyperion AI I built the infrastructure our agents ran on: an MCP client and 3 MCP servers exposing 9 tools; plan-validate-dispatch-observe-replan loops with reasoner and verifier roles and per-role model endpoints; and a coordinator-controlled action boundary with role-based allowlists, JSON-schema validation, execution budgets and approval-gated actions, so tasks the agents generated were validated before they ran and every tool outcome was traceable. I also built the evaluation platform with live agent timelines and replayable traces."),
 (r"earliest month|month you('d| would) be able to (join|start)", time.strftime("%B %Y", time.localtime(time.time()+14*86400))+" (I can start right away)"),
 (r"what type of visa|visa are you currently on", "Not applicable. I am a US citizen and need no visa or sponsorship."),
 (r"current or most recent (role|job|position) title|most recent (job )?title|current \(?or most recent\)? ?(job |role |position )?title|^current (job )?title", "CTO & Technical Co-Founder, Hyperion AI"),
 (r"where are you physically (based|located)|where are you based\??$", "Santa Clara, California"),
 (r"employee is selected .{0,40}employee name|provide the employee('s)? name", "N/A"),
 (r"open to relocat(e|ion)( for this role)?\??$|willing to relocate( for this role)?\??$|open to relocation\?\s*if so,? (please )?(list|share|tell|name|provide)", "Yes. I live in Santa Clara, California (SF Bay Area) and I am willing to relocate to New York City; in the Bay Area I can work on-site or hybrid in San Francisco and the South Bay."),   # applicant: will move to NYC
 (r"complex customer or operational problem .{0,40}(production|technical) solution|turned into a production (technical )?solution", "At Cadence Design Systems the task was to protect high-value software for enterprise customers without getting in their way. I led an eight-member team that built an asymmetric-encryption license-validation platform in C++17: cryptographic identity, REST authentication, secure token flows, MariaDB/Cassandra storage and Kubernetes automation. It supports more than 2 million daily enterprise license checkouts, with auditability and operational recovery built in."),
 (r"caught your attention|made you want to join|drew you to (us|apply)", (ANS.get("why_us") or "\x00WHY_US\x00")),
 (r"incorporating ai into your (day|daily|work)|how (are )?you (are )?(incorporating|using) ai (in|into) your", "I use Claude Code every day for code analysis, debugging, test generation and parallel subsystem reviews, with every change still going through review and tests. I run open-weight models (Qwen, gpt-oss, Llama) through llama.cpp and vLLM to build and evaluate agents, and use RAG for research. I measure all of it against a scorecard, so AI speeds up the work without lowering the bar."),
 (r"senior mle and a principal mle|senior (ml|machine learning) engineer and a principal", "- Scope: a senior MLE fixes the failing model (retrains, patches features, adds an alert); a principal MLE asks why this class of failure was possible and fixes it for every model on the platform with data contracts, drift monitoring and shared evaluation gates.\n- Evidence: a senior MLE validates the fix on the incident's data; a principal MLE defines the reliability metrics, SLOs and regression suites that decide when any model may ship or must roll back.\n- Leverage: a senior MLE owns the resolution; a principal MLE aligns product, data and infrastructure owners on the cost, latency and accuracy trade-offs, records the decision, and leaves tooling that others use to prevent recurrence."),
 (r"system from your resume you know best|give us the real numbers", "Yahoo Finance's quotes, charts and research platform, where I was Chief Architect for the bare-metal-to-AWS modernization: about 40M daily and 150M monthly active users, and tick-to-quote streaming latency as low as about 5 ms. I cannot quote Yahoo's internal cost figures; the design leaned on aggregation and caching in the market-data path. For the AI research assistants built on it (OpenAI/LangChain RAG over news, filings and fundamentals) we used LLM observability and drift detection (OpenTelemetry, Prometheus, Grafana), PII masking, fairness evaluation and bias audits. At Hyperion AI I tracked model quality with a 121-measure scorecard and 13 comparability checks alongside time to first token and time per output token."),
 (r"used agentcore|agentcore", "Not in production. My agent work at Hyperion AI used my own MCP client and servers (3 servers, 9 tools) with a coordinator-controlled plan-validate-dispatch-replan loop, and I evaluated LangGraph, CrewAI and AutoGen integration paths. I have not shipped a project on Bedrock AgentCore, but its runtime, memory, gateway and identity pieces map directly onto what I built, and I would be productive on it quickly."),
 (r"^years of (industry |professional |relevant |total |work |software |engineering )?experience\??$|how many years of (industry |professional |relevant |total |work )?experience", "25"),   # applicant: 25 years
 (r"(visa|immigration|citizenship|work authori[sz]ation|employment authori[sz]ation) status", "US citizen. I do not need a visa or any sponsorship, now or in the future."),   # applicant: no sponsorship needed
 (r"^(twitter|x)( ?/ ?(x|twitter))?( account| handle| profile| url)?\??$", "N/A"),
 (r"(know|related to) anyone .{0,40}(works|working) (at|for)|relatives? (who )?work(s)? (at|for)", "No."),
 (r"signed a non-?compete|non-?compete agreement", "No. I have no non-compete agreement that would restrict me from working for your company."),
 (r"size of the (engineering )?(organi[sz]ation|org|team) (for which|that|you)|(largest|biggest) (engineering )?(organi[sz]ation|org|team) you('ve| have) (led|managed)|\b(?:largest|biggest|max(?:imum)?)\b(?!.*\b(?:sold|customers?|clients?|deals?|partners?)\b).{0,20}\b(?:team|organi[sz]ation|org|group|headcount)\b|how (large|big) (an? |of an? )?(engineering )?(organi[sz]ation|org|team) have you (led|managed)", "75+ engineers, senior managers and partners at Yahoo Finance; before that a 50+ organization at JPMorgan Chase across the U.S., U.K. and India. At Hyperion AI (2023-2026) I led a founding team of 15+, and today I lead 8 engineers for a banking and finance client."),
 (r"do you have direct reports|how many direct reports|number of direct reports", "Yes. In my current engagement for a banking and finance client I lead 8 engineers; as CTO of Hyperion AI (2023-2026) I led a founding team of 15+; at Yahoo Finance I directed 75+ engineers, managers and partners, and at JPMorgan Chase a 50+ organization across the U.S., U.K. and India."),
 (r"relocate to (singapore|hong ?kong|london|europe|india|asia|canada|toronto|dubai)", "No. I am based in the San Francisco Bay Area and am looking for roles in the US: the Bay Area, New York, or remote."),
 (r"^if you (don.?t|do not) (already |currently )?live in (the )?(?!.*(san francisco|bay area|new york|nyc|san jose|santa clara|palo alto|sunnyvale|mountain view|oakland|los angeles))[^?]{0,80}\bareas?,? (are you )?(willing|open) to (self[- ])?relocate",
  "Yes. I live in the San Francisco Bay Area today and I am open to relocating for this role."),   # 2026-12-26 applicant: "Open for relocating, Hybrid or Remote" (was No: relocates only for NYC / LA hybrid roles, 2026-11-18 Revance)
 (r"devops problem you solved using an ai|(devops|infrastructure|ci/?cd|operations) problem .{0,40}(ai|ml|machine learning) (tool|technique)", "At Hyperion AI our model and agent benchmarks had to be trustworthy from run to run. Tools: Claude Code, plus open-weight models served through llama.cpp. What I built myself: Claude Code prompts and parallel subsystem reviews in our debugging and test workflow, the test and replay harnesses it helped generate, and a comparability gate (13 checks over a 121-measure scorecard, with run manifests and JSONL traces) that rejects a comparison when the model, the workload or the measurement settings differ. Outcome: comparisons rest on like-for-like runs, and a small team could keep the platform correct as it grew."),
 (r"what is your (current )?location|your location\??( \(city)?|location \(city(,| &| and) state\)|city (,|&|and) state", "Santa Clara, California"),
 (r"(architectural )?bottleneck you.{0,4}(ve|have) resolved|most complex .{0,30}bottleneck", "At Yahoo Finance, quotes for web and mobile (about 40M daily users) had to stay fresh through market hours. I architected the path as tick ingestion, normalization, aggregation, caching and streaming, with tick-to-quote latency as low as about 5 ms, and carried it through the move from bare metal to AWS. In trading at JPMorgan Chase the constraint was the execution path itself: careful concurrency, memory, serialization and network design in C++ and Java brought it under 250 microseconds."),
 (r"preferred (technology )?stack for|technology stack .{0,40}scalable (cloud )?backend", "Go or Rust (Tokio) for latency-critical services, Python/FastAPI for AI and orchestration, gRPC between services with REST and WebSockets at the edge, Kafka or Redpanda for events, Postgres plus Redis, and Kubernetes with Terraform on AWS or GCP, observed through OpenTelemetry, Prometheus and Grafana. Why: predictable latency and memory where it matters, fast iteration where it does not, explicit API and event contracts, replayable events for recovery, and infrastructure defined as code."),
 (r"integrated (large language models|llms?)|llms? or agentic workflows into", "Yes. At Hyperion AI I built a browser-based model-and-agent evaluation platform (Python backend, llama.cpp model endpoints) with interactive chat, benchmark jobs and live agent timelines; its agents use an MCP client and 3 MCP servers (9 tools) with plan-validate-dispatch-observe-replan loops. I also designed LangChain/OpenAI retrieval with Pinecone and RedisVector for smart-contract analysis, fraud detection and compliance research. At Yahoo Finance I architected OpenAI/LangChain RAG research assistants (filing explainers, earnings summaries, stock comparisons) over news, SEC filings and fundamentals."),
 (r"have you founded a company|founding/early engineer|taken a product from inception", "Yes. I co-founded Hyperion AI (CTO & Technical Co-Founder, 2023-2026) and built its AI-powered digital-asset platform from inception with a 15+ founding team, through to institutional partners; before that I co-founded Motocho (2021-2022) and built its smart order routing platform."),
 (r"which ai/?llm/?agent tools have you used|ai/llm usage|ai tools have you used in the last", "Claude Code, daily: code analysis, debugging, test generation and parallel subsystem reviews. Open-weight models (Qwen, gpt-oss, Llama) through llama.cpp and vLLM, regularly: building and benchmarking agents. MCP (my own client and 3 servers): tool access for agents. Hugging Face: sourcing and validating GGUF model artifacts. LangChain and LangGraph: RAG and agent-framework evaluation. CrewAI, AutoGen and OpenClaw: interoperability evaluation."),
 (r"ai/llm impact|two specific examples where ai improved", "1) Speed and quality of engineering: at Hyperion AI I used Claude Code for parallel reviews of the benchmark platform's subsystems and to generate its test and replay harnesses, to keep a growing evaluation platform correct with a small team; every AI-written change went through the same evaluation gates and code review as hand-written code. 2) Decision-making: when choosing models for our agents I used the platform itself (open-weight models, a 121-measure scorecard and 13 comparability checks) to compare candidates on the same workloads. That replaced opinion with evidence: per-role model endpoints and reasoning budgets were set from measured quality, latency and memory rather than headline model size."),
 (r"(which|what) (location and )?time ?zone will you (be )?work|location and time ?zone|time ?zone will you be working from", "Santa Clara, California (Pacific Time); comfortable overlapping with Eastern Time hours."),
 (r"(pipeline|automation|system) you built that you.{0,6}d design differently|design differently today|what (specifically )?changed your mind", "The model-benchmark platform I built at Hyperion AI. If I started again I would build the evidence layer first and the interface last: a run manifest that pins model identity, workload and settings; JSONL task and trace records; model, tool and orchestration time kept apart; and comparability checks that reject a comparison before anyone reads a chart. Two results mean little side by side if the model build, the quantization, the serving slots or the output budget differ. It is the same lesson I took from trading systems with journals and deterministic replay: capture enough context to reproduce the result, not just the result."),
 (r"data platform you owned end to end|owned end to end .{0,40}(ingestion|etl)", "At Yahoo Finance I was Chief Architect of the financial data platform behind quotes, charts, portfolios, screeners and research: tick ingestion, normalization and aggregation, caching and streaming (tick-to-quote as low as about 5 ms), plus the research data (news, SEC filings, fundamentals and historical prices) behind the natural-language research tools for editorial and product teams. My role was the architecture, the APIs and the bare-metal-to-AWS migration plan, with 75+ engineers and partners. Technologies: AWS for the platform, OpenAI and LangChain for the research assistants, TensorFlow/TFX for the analytics models, Vertex AI for fine-tuning and evaluation, and OpenTelemetry, Prometheus and Grafana for observability."),
 (r"explain an architecture trade-?off to non-technical leadership|trade-?off to (non-technical|business) (leaders|leadership|stakeholders)", "At Yahoo Finance the question was how to move the Finance platform from bare metal to AWS while about 40 million people used it each day. The trade-off was speed against risk to a 24x7 service. With product, design, legal, security and compliance I settled on a phased migration: agreed APIs, a cutover and a rollback path for each step, and production readiness settled before going live. Put in business terms, a longer timeline was the price for never betting the whole platform on a single cutover."),
 (r"have you managed direct reports|managed direct reports\? if so", "Yes. As CTO of Hyperion AI (2023-2026) I led a founding team of 15+; at Yahoo Finance (2022-2023) I directed 75+ engineers, managers and partners; and at JPMorgan Chase (2014-2016) I led a 50+ organization across the U.S., U.K. and India."),
 (r"what is your (current )?age|^your age$|^age$|current age|how old are you", "50"),   # applicant: age 50
 (r"(other|different) teams (started|began) using|teams .{0,20}(adopted|picked up|started using) .{0,20}on their own|something you built that (other|different) (teams|people|groups)", "At Yahoo Finance I built natural-language research workflows (RAG over financial news, company fundamentals and historical data) for editorial and product teams. I think tools like these get used because they answer questions people already ask every day, from data they already trust, and show their sources."),
 (r"what kind of teams have you managed|teams you('ve| have) managed|size and type of teams", "Engineering organisations and platform teams: at Yahoo Finance I directed 75+ engineers, senior managers and partners through the platform's AWS modernisation; at JPMorgan Chase I led a 50+ organization building trading infrastructure across the U.S., U.K. and India; at Hyperion AI (2023-2026) I led a 15+ founding team building agentic AI; and today I lead 8 blockchain developers and engineers."),
 (r"something you('re| are) learning|what are you learning|currently learning", 'Post-training and inference efficiency for open-weight models: fine-tuning and evaluation workflows, and serving optimisations in vLLM and llama.cpp, so I can run agent workloads with smaller models without losing quality.'),
 (r"past experiences? or projects? (are )?most relevant|most relevant (experience|project)|relevant to the work you will do", ANS.get("impact","")),
 (r"(describe|tell us|explain) how you (currently )?(use|utilize|leverage|incorporate) (artificial intelligence|\(?ai\)?|ai tools|llms?)|how (do|have) you (currently )?(use|utilize|leverage) (artificial intelligence|ai|llms?)( tools)? in your (work|professional|day|daily)|how (do|have) you (currently )?incorporat\w* (artificial intelligence|ai|llms?)( tools)? into your (day[- ]to[- ]day |daily |everyday )?(work|workflow)", "AI tools are part of my daily engineering workflow, not an add-on. As CTO of Hyperion AI I built agentic systems - MCP clients and servers, a multi-agent plan-validate-dispatch-observe-replan loop, and open-weight model serving with llama.cpp - and I use the same tools in my own work: coding assistants for scaffolding, refactoring and test generation, and research assistants to survey papers and documentation quickly. The biggest change is how I approach complex problems: I break them into steps an agent can execute and a person can verify, and I put evaluation gates in front of anything that ships. AI lets me explore more options faster, while correctness stays explicit and reviewable."),   # 10-13 HopSkipDrive: facts from the resume (Hyperion AI agentic platform)
 (r"interface or workflow you('ve| have) built that integrated ai|integrated ai capabilities|workflow .{0,30}advanced automation", "At Yahoo Finance I architected OpenAI/LangChain RAG research assistants for filing explainers, earnings summaries and stock comparisons, and at Hyperion AI I built an agentic platform (plan-validate-dispatch-observe-replan agents calling MCP tools). The main challenge in both was trust: answers had to be grounded in the right data and fail safely. I addressed it with retrieval over curated financial sources, validation and approval gates before any action, observability and drift detection, and an evaluation scorecard."),
 (r"ux or design decision|more intuitive for non-technical users|intuitive for non-technical", "At Hyperion AI I built the model-and-agent evaluation platform with a browser interface, so people could judge a model or an agent without reading logs: interactive chat, saved-run comparisons, live agent timelines, scorecards and downloadable evidence for engineering review. At Yahoo Finance I built natural-language research workflows, so editorial and product teams could ask plain questions about news, fundamentals and historical data."),
 (r"most challenging project|hardest project|most difficult project", ANS.get("impact","")),
 (r"background or future goals align|how does your background align|align with (our|the) (mission|company)", (ANS.get("why_us") or "\x00WHY_US\x00")),
 (r"llm inference ecosystem|vllm, sglang|experience with (vllm|sglang|llm serving|inference serving)", 'Hands-on: at Hyperion AI I sourced and validated Hugging Face/GGUF open-weight models and profiled Qwen (1.5B to 35B-A3B MoE), gpt-oss-20B and Llama 3.3-70B configurations on llama.cpp (prefill/decode throughput, TTFT, TPOT, memory footprint, serving slots), and analysed vLLM and ONNX Runtime integration paths. I built a reproducible benchmarking platform with a 121-measure scorecard schema and 13 comparability checks, informed by MLPerf Inference and BFCL, to compare models and serving configurations on latency, throughput and task quality.'),
 (r"any deadlines|deadlines we should be aware", 'No hard deadlines. I am actively interviewing and can move quickly.'),
 (r"specific information on how you heard|what job board did you use|where was the job ad posted", "LinkedIn: I found the posting on LinkedIn Jobs while searching for senior engineering and engineering-leadership roles."),
 (r"lead you to apply|led you to apply|made you apply|why did you apply", (ANS.get("why_us") or "\x00WHY_US\x00")),
 (r"how have you used ai in the last|used ai (recently|lately)|how do you use ai (day to day|daily|in your work)|how do you use (artificial intelligence|ai|ai tools) in your (everyday|daily|day-to-day) (work|life)", 'Building and evaluating agents at Hyperion AI (2023-2026: MCP tools, multi-agent planning loops), and daily now: running open-weight models locally through llama.cpp for benchmarking and using Claude Code for code analysis, debugging and test generation, always with review and evaluation gates.'),
 (r"ai-powered (product )?feature you.{0,4}(ve|have) (recently )?shipped|recently shipped .{0,30}ai", "Most recently, as CTO and Technical Co-Founder at Hyperion AI, I built our agentic platform: MCP clients and servers (3 servers, 9 tools), a multi-agent plan-validate-dispatch-observe-replan loop, open-weight model serving (Qwen, Llama 3.3-70B, gpt-oss) through llama.cpp, and a reproducible 121-measure benchmarking scorecard informed by MLPerf Inference and BFCL, with correctness gates and replayable traces."),
 (r"2-3 sentences .{0,30}interest|describing your interest in|your interest in (the company|us)", (ANS.get("why_us") or "\x00WHY_US\x00")),
 (r"legal full name|full legal name|^legal name|(enter|type) your full name|^your full name|^full name|^(please )?(enter|type|provide) your name\b", P["name"]),
 (r"refer(red)? you|who referred|referred by|referral (name|source)|name of (the )?(employee|person) who referred", "No - I was not referred; I found the role on the company careers page."),   # no referral
 (r"initial(ing|s)? below|enter your initials|type your initials|your initials", "AK"),   # certification by initials: the applicant's initials
 (r"how are you using ai|how do you use ai|how (do|are) you (currently )?(use|using) (ai|llms|generative ai)|your experience (using|with) ai tools", "Daily. I use Claude Code, GitHub Copilot and Cursor for coding and review, and at Hyperion AI I designed and built agentic AI systems with RAG, evaluation and guardrail layers."),
 (r"authori[sz]ed to (lawfully )?work in the (united states|us|u\.s\.)|work authori[sz]ation status", "Yes. I am a US citizen and need no sponsorship."),
 (r"^middle (name|initial)|middle name", "N/A"),
 (r"(served|serve|service|served in|been in) (in )?(the )?(military|armed forces|u\.?s\.? military)|military (service|experience|background)", "No, I have not served in the military."),
 (r"snack|favou?rite (food|coffee|drink|song|movie|book|meal)|fun fact|hobby|hobbies|for fun|outside of work|guilty pleasure|spirit animal|(?:your|an?|one|any|which|what)\s+(?:\w+\s+)?super ?powers?\b", "__ASK__"),
 (r"able to travel|willing to travel|travel (for|requirements?|expectations?)|percentage of travel|% travel|days of travel|involve .{0,40}travel|travel (each|per|a) (month|week|quarter)|comfortable with .{0,20}travel", "Yes, I am comfortable with that and can travel as needed for the role."),
 (r"timeline for (starting|a new)|when (can|could|would) you (be able to )?(start|join)|how soon (can|could) you", "I can start right away - within two weeks of an offer at most."),
 (r"located near our offices?|(relocate|willing to relocate) or commute|able to commute|commut(e|ing) to (our|the) office", "Yes. I am based in Santa Clara, CA (SF Bay Area) and can commute to the office; open to relocating for the right role."),
 (r"know anyone (who works|at|employed)|anyone you know (works|at)|friends or family (at|who work)", "No"),
 (r"(average |typical |largest )?size of (the )?teams? (you've|you have|you) (managed|led)|how many (people|engineers|direct reports|reports) (have you|do you|did you) (managed|manage|lead|led)|team size|number of direct reports", "It varies by role: as Chief Architect at Yahoo Finance I directed 75+ engineers and partners across the platform modernization program; as CTO and Technical Co-Founder at Hyperion AI I led a small founding engineering team hands-on."),
 (r"start date|available to start|availability|notice period", "Immediately (available to start right away)"),
 (r"years? of (relevant |professional |total )?experience|how many years", "25"),
 (r"when (can|could|would|are you able to) you (realistically |potentially |ideally )?start|start date|earliest (start|availability)|available to start|notice period|availability to start|how soon", "Immediately (available to start right away)"),
 (r"compensation expectation|salary expectation|desired (salary|compensation|base)|expected (salary|compensation|base)|(salary|compensation|pay) (requirements|expectations|target)|target (salary|compensation)", "$250,000 - $325,000 base, negotiable depending on the scope of the role and the full package."),
 (r"^preferred full name|^preferred (legal )?name\b(?!.*pronoun)", P["name"]),   # Amex: "Preferred Full Name" (never the referral rule below: "Preferred" contains "referred")
 (r"heard about us from a (friend|family|current|former)|\breferr(ed|al).*(name|who)|name of (the |your )?(employee|referrer|person who)|who referred you|\breferred by", "N/A"),
 (r"how your (experience|background) aligns|aligns? (to|with) (the )?(role|position|requirements|job)|why (are you|would you be|you are) a (good |great |strong )?fit|what makes you a (good |great |strong )?fit|relevant experience for this role", "25+ years building and leading distributed, low-latency systems at JPMorgan Chase, Morgan Stanley, Bloomberg and Yahoo Finance (Chief Architect for the AWS modernization serving ~40M daily users), and most recently CTO & Technical Co-Founder of Hyperion AI, where I built agentic AI platforms end to end. I combine hands-on architecture and code (Python, Rust, C++, Go) with leading engineering teams through delivery and 24x7 operation."),
 (r"(iac|infrastructure as code).*(tools|used|experience)|(which|what) (iac |infrastructure |devops |cloud )?(tools|technologies|platforms|frameworks) (have you|do you)", "Terraform and Kubernetes on AWS and GCP (plus Azure), with Jenkins and Puppet deployment pipelines earlier at Barclays Capital; CI/CD with quality gates; and observability with OpenTelemetry, Prometheus and Grafana."),
 (r"from where do you (intend|plan|expect) to work|where (will|would|do) you (be )?work(ing)? from|intended (work )?location|where would you (be )?(based|located)", "Santa Clara, CA (San Francisco Bay Area); open to hybrid in the SF Bay Area or New York City"),
 (r"willing to (work|come|be)|open to working|days? (a|per) week|days (from|in|at) (one of )?our office|office hub|in.office|on.?site|hybrid", "Yes"),
 (r"^are you currently (employed|working)( full[- ]time)?\??\*?$|^what is your (current )?employment status", "Yes - self-employed (enterprise architect for a banking and finance client)"),   # applicant 2026-12-21: Hyperion AI ended June 2026; the resumes list a current self-employed engagement
 (r"(serve|serving|sit|sitting|seat|member\w*|plan(ning)? to (join|serve)|intend to (join|serve)|currently (serve|sit|hold)).{0,80}board of directors|board of directors.{0,100}\b(for[- ]profit|public|private) (company|companies|entity|organization)", "No"),   # applicant 2026-12-21: no board seats (Micron)
 (r"^(?!\s*(?:in \d+ sentences,? |please )?(?:what|which|where|how|why|who|when|describe|tell (?:us|me)|explain)\b)(?:.*(?:ever|currently|previously) (?:work|employ|been employed)|.*worked (?:at|for) .* before|.*former .{0,30}(?:employee|contractor)|.*current or former)", "No"),
 (r"programming language|coding language|language\(s\) do you prefer|preferred language|which languages?", "Python and Go (also Rust and C++)"),
 (r"^(?!.*\b(describe|explain|tell us|share|briefly|walk us|example|how (did|do|would)|why)\b)(?!.{100})(.*\b(legal|full|home) address\b|.*(?<!\bto )(?<!\byou )(?<!\bwe )(?<!\bwould )(?<!\bshould )(?<!\bcould )(?<!\bcan )(?<!\bwill )(?<!\bplease )\baddress\b(?! (?:this|these|those|the|first|technical|conflict\w*|any|our|a|an|how|it|them|challenges?|issues?|problems?|concerns?|gaps?)\b))", P["location"]),   # 2026-12-19 Stanford Health Care: essay prompts saying "Please briefly address: ..." got the city; an address field label is short and never an essay
 (r"^(?!.*\b(describe|tell us|share|walk|example|grew|grow|revenue|market segment|how (did|do|would))\b).*(state/region|state or province|\bstate\b.*(reside|live|located|residence)|\bregion\b|province)", "California"),
 (r"^(?!.*\b(tell us about|describe|a time (when|you)|walk us through|example of)\b).*((how|where) did you (first |initially )?(hear|learn|find out)|hear about|learn about|find out about|referral source|(?<!open )(?<!open-)(?<!data )\bsource\b(?! code| control| systems?| data|-))", "LinkedIn"),
 (r"^why\b|why (do you want|are you interested|.*join|.*this role|.*us)|interest(ed)? in (this|the) (role|position|company)|tell us (a little )?about yourself|cover letter|anything else|additional information|why .*good fit|what excites you", (ANS.get("why_us") or "\x00WHY_US\x00")),
 (r"romanticize|startup life|early[- ]stage life|what (do you )?(dislike|hate) about|hardest part of", "People romanticize the pace and the upside; the reality is long stretches of unglamorous work: infrastructure, correctness, hiring, and keeping customers happy while the roadmap keeps changing. What genuinely excites me is owning outcomes end to end, shipping code that matters, and building the team and the architecture at the same time, which is exactly what I did as CTO and Technical Co-Founder at Hyperion AI."),
 (r"makes you excited|excited to contribute|excites? you|interests? you (about|in|most)|what (specifically )?(interests|appeals|attracts) (you|to you)|appeal(s|ing)? (to you )?about|mission or approach|why (this|our) (mission|company|team|startup)|not somewhere else|what draws you|what attracts you|what motivates you|your motivation", (ANS.get("why_us") or "\x00WHY_US\x00")),
 (r"describe (a|an|the) (backend |distributed |large[- ]scale |complex |production |critical |high[- ]scale )?(system|service|architecture|platform|pipeline) (that )?you('ve| have)? (designed|built|architected|re-?architected|owned|led|shipped)|system you('ve| have)? (designed|built|architected|re-?architected)|being wrong costs money|significantly re-?architected|hardest (technical|engineering) (problem|challenge)|hardest thing (that )?you('ve| have)? (ever )?built|most (complex|challenging) (system|technical|engineering)", "At JPMorgan Chase I architected multi-asset execution paths where being wrong costs money directly: sub-250-microsecond paths designed for the 100K-500K TPS range, where my contribution was the end-to-end architecture and the correctness and latency discipline around it. Later, as Chief Architect at Yahoo Finance, I led the quotes, charts, portfolios, screeners and research platform (roughly 40M daily and 150M monthly active users) through its bare-metal-to-AWS migration: phased migration, cutover and rollback planning, and 24x7 operation, directing 75+ engineers and partners. Most recently at Hyperion AI I built the agentic platform: multi-agent plan-validate-dispatch-observe-replan orchestration, MCP servers and tools, open-weight model serving through llama.cpp, and an evaluation platform with run manifests and a 121-measure scorecard."),
 (r"through other (technical )?leaders|developing (tech lead managers|managers|leaders)|manag(e|ing|ed) managers|lead(ing)? leaders|leaders of leaders|multi-?level (org|organi[sz]ation)", "At Yahoo Finance, as Chief Architect, I led a 75+ person organization of engineers and partners through tech leads and managers during the bare-metal-to-AWS modernization: I set the architecture and technical direction across sub-teams, grew engineers into tech leads, and held the leads accountable for delivery while staying hands-on in design reviews, critical-path code and production readiness. As CTO and Technical Co-Founder at Hyperion AI I built the founding team, set direction for model serving, agent orchestration and evaluation, and still write critical-path code in Python, Rust, C++ and Go."),
 (r"largest[- ]scale|biggest (system|scale)|scale (of|at which) .{0,40}(system|built|operated)|requests/sec|requests per second|\bQPS\b|\bTPS\b|\bTPM\b|\bDAU\b|data volume|highest[- ]scale|scale you.ve (built|operated|worked)", "Largest scale: at Yahoo Finance I was Chief Architect for a platform serving roughly 40M daily and 150M monthly active users (quotes, charts, portfolios, screeners, research), leading its bare-metal-to-AWS modernization with 75+ engineers and 24x7 operation. Earlier at JPMorgan Chase I architected sub-250-microsecond multi-asset execution paths designed for the 100K-500K TPS range. Most recently at Hyperion AI I built the agentic platform (multi-agent orchestration, open-weight model serving through llama.cpp, and an evaluation platform) with correctness gates."),
 (r"career summary|professional summary|summary of (your )?(career|experience|background)|brief (bio|background|summary)|short bio|about you$|tell us about your background", "Engineering leader and hands-on architect with 25+ years building production systems and 10+ years leading engineers and architects. Today I lead a digital-asset engineering team of 8 for a banking and finance client. CTO and Technical Co-Founder at Hyperion AI (2023-2026): built the agentic AI platform (multi-agent orchestration, MCP servers and tools, open-weight model serving through llama.cpp, evaluation). Chief Architect at Yahoo Finance: led the bare-metal-to-AWS modernization of a platform serving about 40M daily and 150M monthly users, directing 75+ engineers and partners, and architected its OpenAI/LangChain research assistants. Earlier VP / Lead Architect at JPMorgan Chase (sub-250-microsecond multi-asset execution paths) and Technical Lead at Morgan Stanley. Writes Python, Go, Rust and C++; US citizen based in Santa Clara, CA."),
 (r"most recent (production )?(software )?project|recent project you (worked|built|shipped)|describe (a|the) (recent|technical|significant) project|project you.re (most )?proud|proudest (technical )?(work|project|achievement)|what exceptional work have you done|piece of work you.{0,12}proud of", "Most recently I built Hyperion AI's agentic platform: MCP clients and servers (3 servers, 9 tools), a multi-agent plan-validate-dispatch-observe-replan loop, open-weight model serving (Qwen, Llama 3.3-70B, gpt-oss) through llama.cpp, and a reproducible 121-measure benchmarking scorecard informed by MLPerf Inference and BFCL, with correctness gates and replayable traces."),
 (r"^(?!.*(employment gap|gaps? in|incident|outage|\bgpu\b|camunda|bitcoin|lightning|referral|^if (yes|other|so)\b|if you are not sure))(?!.*\b(health ?care|hipaa|fhir|hl7|patients?|medicare|data (pipelines?|platforms?|infrastructure|warehous\w*|lakes?|engineering|models?|modell?ing)|pipelines?|warehous\w*|etl|elt|kafka|streaming|event[- ]driven|kubernetes|k8s|docker|terraform|aws|gcp|azure|cloud|micro-?services?|observab\w*|reliability|ci/?cd|devops|security|privacy|identity|latency|throughput|performance|testing|trading|payments?|fintech|portfolio management|asset management|wealth management|capital markets|credit|lending|loans?|financial (?:services|systems|software|products?|platforms?)|llms?|\brag\b|agents?|agentic|machine learning|genai|generative|inference|front-?end|react|typescript|full[- ]?stack)\b)(?:.*)(experience (managing|leading|building|running|owning|with|in).*(explain|describe|elaborate|tell us)|(?:^|[.?!\n])(?!\W*if\b)[^.?!\n]{0,160}?(?<!if so, )(?<!if yes, )(?<!if so )(?<!if yes )(?<!if any, )(?<!if applicable, )\bplease (explain|describe|elaborate)|describe your (experience|background|leadership)|tell us about your (experience|background|leadership)|walk us through|what is your experience (leading|managing|with|in|building|running|owning)|share (an example|your experience))", "As CTO & Technical Co-Founder at Hyperion AI (2023-2026) I led a 15+ founding team from the first architecture to partner demonstrations, stayed hands-on in the critical services, and turned institutional partners' feedback into engineering priorities. Today I lead a team of 8 for a banking and finance client and work directly with its banking partners on tokenized deposits and stablecoins, from vendor due diligence and proofs of concept to the evidence for architecture and risk review boards. Earlier I directed 75+ engineers, senior managers and partners as Chief Architect at Yahoo Finance and a 50+ organization at JPMorgan Chase. In total 25+ years of hands-on engineering and 10+ years leading engineers and architects."),
 (r"greatest (impact|achievement)|proudest|accomplishment|most exceptional|exceptional thing|most impressive (thing|work|project)|biggest (achievement|win)|achieved or built|what have you built that|most proud", ANS.get("impact","")),
 (r"work environment|thrive|attributes", ANS.get("environment","")),
 (r"\bpronouns?\b", "He/him"),
 (r"gender identity|^gender$|\bgender\b", "Male"),
 (r"^(?!.*\b(family|relatives?|relationship|conflicts?|commitments?|currently (enrolled|attending)|current(ly)? (a )?student|are you (a )?student|parents?|scholars?|teachers?|teaching|faculty|employees?|worked|work for|alum(na|nus|ni)?|partner|sponsor|volunteer)\b)(.*\b(name of (the |your )?(university|school|college|institution)|(university|school|college|institution|alma mater)( name)?\s*\*?$|which (university|school|college)|alma mater|(as|is|was) your (school|university|college)|(school|university|college) (attended|name)|where did you (study|graduate)))", "University of Madras"),   # only a field asking for the institution itself (Oct 16 Success Academy: a family-member name and a school-commitments question got "University of Madras")
 (r"^(?!.*disabilit)(?!.*\b(tell us about|describe|a time (when|you)|walk us through|example of)\b)(?=.*((?<!\bto what )(?<!\bto some )(?<!\bto a )\bdegrees?\b(?! of (?!study|education))|field of study|(?:\byour|\bcollege|\buniversity|\bacademic|\bundergraduate|\bgraduate|^|[/,(&]) ?\s*major\b(?! life)|\bmajor(?:ed)? in\b|\bmajor\s*(?:$|[/,(&?:*]|and\b|or\b)))", "Bachelor of Engineering, Computer Science and Engineering"),   # not the disability question's "major life activities" (RadarFirst, Oct 16)
 # 2026-12-28: common questions that had no answer (they stopped the auto page); every fact below is in both resumes
 (r"(what|which|how (big|large)|size of).{0,40}\bteams?\b.{0,40}(currently|now|today).{0,25}(manag|lead|run)|(currently|presently) (manag|lead)\w* .{0,30}(team|people|engineers)|team you (currently|now) (manage|lead)|current team size", "Currently a team of 8 blockchain developers and engineers on a digital-asset platform for a banking and finance client. Before that, a 15+ founding team as CTO of Hyperion AI (2023-2026) and 75+ engineers, managers and partners at Yahoo Finance."),
 (r"(describe|tell us about|share|give).{0,40}\b(ai agents?|agentic (system|workflow|product)|llm[- ](powered|based) (product|feature|system|application)|llm (product|feature|application)).{0,80}(built|shipped|production|deployed|launched)", "At Hyperion AI I built a multi-agent plan-validate-dispatch-observe-replan workflow over my own MCP client and 3 MCP servers (9 tools), running open-weight models (Qwen, gpt-oss, Llama) served through llama.cpp. A coordinator controls planning and replanning, reasoner and verifier roles check the steps, tool calls pass allowlists, schema validation and execution budgets, and every run leaves a trace that can be replayed and scored. Before that, at Yahoo Finance, I architected OpenAI/LangChain RAG research assistants (2022-2023)."),
 (r"\bpriorit(?:y|ies)\b.{0,30}\b(?:new|next) (?:job|role|position|opportunity)\b|\bmatters? (?:the )?most to you in (?:a|your) (?:next|new)\b|what (are|is it) you('re)? (looking|searching) for|what (are|do) you (looking for|want|seek|seeking) in (your|a|the) (next|new|ideal)|(next|ideal) (role|job|position|opportunity) (look|include|be)|describe your ideal (role|job|position|next)", "A role where I can combine hands-on architecture with engineering leadership at larger scale, on AI, fintech and data-intensive products with real users and a strong engineering team. Hyperion AI gave me end-to-end experience building an agentic platform from zero; the next step is bringing that to a company with an established product and customers."),
 (r"^(?!.*\b(overlap|willing|able|comfortable|open to)\b).*\btime ?zones?\b", "Pacific Time (San Francisco Bay Area)"),
 (r"(upcoming|any|current|hard) (offer )?deadlines|deadlines? (for|on|with) (other )?offers", "No hard deadlines. I am actively interviewing and can move quickly."),
 (r"what (metrics|kpis|outcomes) (did|do|have) you (own|track|drive|move|influence|been responsible)", "At Yahoo Finance, as Chief Architect: quote-streaming latency (about 5 ms) and a platform serving about 40M daily and 150M monthly users through its AWS modernization. At Hyperion AI, as CTO: delivery of the agentic platform and a 121-measure model and agent scorecard. Earlier, in trading at JPMorgan: sub-250-microsecond execution latency."),
 (r"(where are you|how far along|status).{0,40}(interview|job search|hiring) process|(interviewing|interviews|processes) (with|at) (any )?other (companies|employers)", "I am actively interviewing and can move quickly. No hard deadlines."),
 (r"\b(evaluat|measur|benchmark|test|monitor)\w*.{0,50}\b(llms?|agents?|agentic|rag|prompts?|(ai|model) (systems?|products?|features?|quality|outputs?))\b|\b(evals?|evaluations?)\b.{0,60}\b(llms?|agents?|ai|models?)\b", "With a reproducible scorecard rather than impressions. At Hyperion AI I built a model-and-agent evaluation platform with a 121-measure scorecard and 13 comparability checks, informed by MLPerf Inference and BFCL function calling. Run manifests and traces keep the model, settings and errors, so two runs are compared only when they are comparable. I measure model quality, tool-call success and speed separately (time to first token, time per output token, tool and orchestration time), compare saved runs, and replay failures."),
 (r"(which|what) .{0,40}(agent|agentic|llm|orchestration) (frameworks?|libraries|sdks?)|(frameworks?|libraries) .{0,40}(ai agents?|agentic|llm)", "My own agent loop over MCP (a client plus 3 servers with 9 tools), and LangChain / LangGraph for RAG and multi-step workflows. I also defined interoperability and evaluation paths for CrewAI, AutoGen and OpenClaw, and serve open-weight models through llama.cpp."),
 (r"^(?!.*\b(application|apply|applying|interview|policy|certify|attest|are you an?)\b).*\b(experience|built|build|building|developed|deployed|deploying|designed|shipped|worked|used)\b.{0,80}\b(ai agents?|agentic|multi-agent|agent (systems?|workflows?|platforms?)|ai tools? in production)\b", "At Hyperion AI, as CTO and Technical Co-Founder, I built our agentic platform: MCP clients and servers (3 servers, 9 tools), a multi-agent plan-validate-dispatch-observe-replan loop, open-weight model serving (Qwen, Llama 3.3-70B, gpt-oss) through llama.cpp, and a reproducible 121-measure benchmarking scorecard informed by MLPerf Inference and BFCL, with correctness gates and replayable traces. Before that, at Yahoo Finance, I architected RAG-based research assistants on top of the Finance platform."),
]
NO_EXP_DOMAIN=re.compile(r"(years?|how long).{0,90}\b(ai|a\.i\.|ai/ml|ml|machine learning|llms?|large language models?|genai|gen ai|generative( ai)?|agentic|ai agents?|agents|rag|retrieval[- ]augmented|deep learning|nlp|mlops|llmops|model (training|serving|deployment)|prompt engineering)\b|years? of (professional )?experience (do you have )?(working )?in (the )?(diagnostic|medical device|pharma|pharmaceutical|biotech|life sciences?|clinical|healthcare|health care|hospital)|(diagnostic|medical device|pharma|pharmaceutical|biotech|life sciences?|clinical|hospital) industry experience",re.I)   # industries with no years on the applicant's record: never the highest band
_REGION=["San Francisco Bay Area","SF Bay Area","Bay Area","United States","United States of America","USA","U.S.A.","U.S.","US"]   # behind the city, for a menu of regions or countries (no plain "California": it would take a nearby office such as "Sunnyvale, California")
_HOME=["San Francisco Bay Area","SF Bay Area","Bay Area","San Francisco","San Jose","Santa Clara","Bay Area, CA","California","US - CA","US-CA","USA - CA","US - California","USA - California","United States - California","US (California)","United States","United States of America","USA","U.S.A.","U.S.","US"]
CHOICE_RULES=[
 (r"^(?:have|do|did|are|were) you\b.{0,80}(?:\bp ?(?:&|and) ?l\b|profit and loss|(?<!latency )(?<!error )(?<!token )(?<!performance )(?<!execution )(?<!memory )\bbudgets?\b)", ["__ASK__"]),   # 2026-12-31: P&L ownership is in neither resume; the general "Have you been ..." rule said Yes
 # 2026-12-31: a made-up form of 100 Yes/No questions ($SC/oneoff/yn.json): two wrong answers and a dozen facts on file that were left open
 (r"\b(?:led|lead|leading|managed?|managing|run|ran|directed|overseen|oversaw|built)\b.{0,60}\b(?:teams?|organi[sz]ations?|orgs?|groups?|departments?|divisions?) (?:of|with) (?:over |more than |at least |around |about )?(?:7[6-9]|[89]\d|[1-9]\d{2,})\b(?![,.]?\d)(?! ?(?:%|k\b|m\b|million))|\b(?:led|lead|leading|managed?|managing|directed|overseen|oversaw)\b.{0,40}\b(?:7[6-9]|[89]\d|[1-9]\d{2,}) ?(?:\+|or more|plus)? ?(?:engineers?|people|reports|employees|developers|person)\b", ["No","no"]),   # the largest team was 75+
 (r"\bworked (?:directly |closely |previously )?(?:with|for) (?:any of |one of )?(?:our|the) (?:co-?)?(?:founders?|founding team|ceo|cto|executives?|leadership|management|hiring manager|team members?|employees)\b", ["No","no"]),
 (r"^(?!.*\b(?:number|state|expir\w*|class|commercial|cdl|international|type|which)\b).*\bdriver(?:'|\u2019)?s?(?:'|\u2019)? licen[cs]e\b", ["Yes","yes"]),   # applicant 2026-12-25: valid driver's license
 (r"\breliable (?:means of )?transportation\b", ["Yes","yes"]),
 (r"\bdo you (?:currently )?(?:hold|have|possess) any (?:\w+ ){0,3}(?:certifications?|licen[cs]es?|licensures?)\b", ["No","no","None"]),
 (r"^(?!.*\bfull[- ]time\b)(?!.*\bcontracts? (?:law|management|negotiat\w*)\b).*\b(?:open to|interested in|consider|looking for|available for)\b.{0,40}\b(?:contract|contract[- ]to[- ]hire|c2h|part[- ]time|freelance|fractional|temporary|1099|corp[- ]to[- ]corp|c2c)\b", ["No","no"]),   # applicant 2026-10-16: full-time only
 (r"\b(?:weekends?|evenings?|overtime|after[- ]hours|outside (?:of )?(?:normal|regular|standard|core) (?:business |working |office )?hours)\b.{0,70}\b(?:(?:if|as|when|where) (?:needed|necessary|required)|occasional\w*|from time to time)\b|\boccasional\w*\b.{0,50}\b(?:weekends?|evenings?|overtime|after[- ]hours)\b", ["Yes","yes"]),
 (r"\b(?:can|could|will|would|are) you (?:be )?(?:able to |available to )?(?:start|begin|join)\b.{0,30}\b(?:immediately|(?:with)?in (?:the next )?(?:two|three|four|six|eight|[2-9]|1\d|30|45|60|90)(?:[- ]to[- ]\w+| ?- ?\d+)? (?:weeks?|days?|months?)|within a month)\b", ["Yes","yes"]),
 (r"\bdirectorships?\b|\bboard seats?\b", ["No","no","None"]),
 (r"^(?:have|did) you\b.{0,30}\b(?:founded|co-?founded|started) (?:a |an |any |your own |one or more )?(?:\w+ )?(?:compan(?:y|ies)|start-?ups?|business(?:es)?)\b|\bbeen a (?:co-?)?founder\b", ["Yes","yes"]),
 (r"\b(?:speak|fluent|fluency|proficien\w*|conversational)\b.{0,30}\b(?:spanish|french|german|mandarin|chinese|cantonese|japanese|korean|portuguese|italian|russian|arabic|hebrew|dutch|polish|turkish|vietnamese|tagalog|swedish|danish|norwegian)\b", ["No","no","None","Not at all","No proficiency"]),   # English, Tamil, Hindi
 (r"\bconsidered for (?:any )?(?:other|similar|future|additional|related|alternative) (?:\w+ )?(?:roles?|positions?|opportunit\w*|openings?|jobs?)\b", ["Yes","yes","I agree","I consent"]),
 (r"\b(?:salary|compensation|base|pay|rate|range|budget)\b[^$]{0,70}\$ ?(?:[4-9]\d|1[0-7]\d)(?:,\d{3}|k)\b(?!.*\$? ?(?:1[89]\d|[2-9]\d\d)(?:,\d{3}|k)\b)", ["__ASK__"]),   # a pay range that ends below $180K is the applicant's decision
 # 2026-12-31: former employers of the applicant: Yes to "have you ever ..." and "are you a former ... employee", No to "are you currently employed by ..."
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:yahoo|jp ?morgan|morgan stanley|bloomberg|\bcadence\b(?! (?:solutions|health|care|bank|education|aerospace|therapeutics))|\bankr\b|bank of america|merrill lynch|barclays|mantara|hold brothers|motocho|hyperion))(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*(?:\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b[\s\S]{0,80}(?:yahoo|jp ?morgan|morgan stanley|bloomberg|\bcadence\b(?! (?:solutions|health|care|bank|education|aerospace|therapeutics))|\bankr\b|bank of america|merrill lynch|barclays|mantara|hold brothers|motocho|hyperion)|(?:yahoo|jp ?morgan|morgan stanley|bloomberg|\bcadence\b(?! (?:solutions|health|care|bank|education|aerospace|therapeutics))|\bankr\b|bank of america|merrill lynch|barclays|mantara|hold brothers|motocho|hyperion)[\s\S]{0,40}\b(?:employees?|contractor|intern|teammate|associate|colleague)\b)", ["Former employee","Former Employee","Former","Yes, former employee","Yes - former employee","I am a former employee","Previously employed","Past employee","Yes","yes"]),
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*(?:yahoo|jp ?morgan|morgan stanley|bloomberg|\bcadence\b(?! (?:solutions|health|care|bank|education|aerospace|therapeutics))|\bankr\b|bank of america|merrill lynch|barclays|mantara|hold brothers|motocho|hyperion))[\s\S]*\b(?:currently|presently|current|present)\b[\s\S]*\b(?:work(?:ing)?|employed|employee)\b", ["No","no"]),
 (r"^(?![\s\S]*\b(?:relatives?|family|spouse|related to|friends?|know (?:any|some)one|household|cohabitants?|domestic partner|referr(?:ed|al)|accounts?|customers?|clients?|non-?compete|restrict\w*)\b)(?=[\s\S]*goldman)(?=[\s\S]*\b(?:contractor|consultant|contingent|any capacity|non-?employee)\b)(?=[\s\S]*\b(?:former|formerly|past|previous|previously|ever|before|prior)\b)[\s\S]*\b(?:work(?:ed|ing)?|employ(?:ed|ee|ees|ment)|contractor|intern(?:ed)?)\b", ["Yes","yes"]),   # a client through Compunnel Consulting Group, 1999-2000
  (r"^(?=.*\b(do|have|are|did) you\b)(?=.*(\bhvac\b|\bboilers?\b|\bchillers?\b|central plant|mechanical (engineering|construction|systems?|contract)|construction (management|projects?)|commercial (and/or|and|or) industrial projects|utility modernization|energy efficiency|civil engineering|\bplumbing\b|\bweld(ing|er)\b|\bnursing\b|patient care|\bclassroom\b|teaching experience|(sales|selling) (experience|roles?|cycles?|quota|career)|\bexecuting .{0,20}\bsales\b|experience (in|with) (\w+ )?(sales|selling)\b|carr(y|ied|ying) a quota|(acquiring|growing) (and growing )?clients|sold into|paid media|marketing campaigns?|event planning|\bhospitality\b|real estate (industry|experience)|fundrais\w*|\bwarehouse\b|\bforklift\b|\bculinary\b))", "__ASK__"),   # another profession: never a blanket Yes
  (r"micro-?front-?ends?|module federation|single-spa", "__ASK__"),   # not in either resume, and every "Yes" option names a tool
  (r"^(?!.*\b(ca|california)\b)(?:will|do|are|can|could|would) you\b.{0,60}\b(living|live|reside|residing|located|based) in (one of |any of )?the (above|following|listed)|^(?!.*\b(ca|california)\b)(?:will|do|are|can|could|would) you\b.{0,60}\b(one|any) of the (above|above[- ]listed|listed|following)( listed)? (states|locations|countries|cities)", "__ASK__"),   # the list is in another question or in the page's text
   (r"(exercise|presentation|case study|take[- ]home|coding (test|challenge)|technical (assessment|interview)).{0,240}\b(comfortable|willing|okay|ok|able|open to|agree)\b", ["Yes","yes"]),
  (r"highest (scope|level of (responsibility|leadership|seniority))|(scope|level) .{0,40}held in your career", ["Director of Engineering (hands-on)","Director of Engineering","Senior Director","VP","Vice President","Director","Executive","C-level","Head of"]),
  (r"^(?=.*(san francisco|bay area|san jose|santa clara|palo alto|mountain view|sunnyvale|menlo park|redwood city))(?=.*\b(hybrid|in[- ]?(the )?office|on-?site)\b)(?=.*(which (of the following|statement|option)|best describes|describes your))", ["I currently live within commuting distance","I live within commuting distance","I am within commuting distance","I am local","I currently live","I live in the","Yes, I live","Yes, I am local","Yes","yes"]),   # Restaurant365: 2 days a week at one of several offices, the Bay Area among them
  # ---- 2026-12-28 guard rules from 555 real questions on 90 public Lever forms (first match wins)
  (r"^(?!.*\b(have you ever|were you ever|ever been|ever failed|failed|refus\w*|anything|prevent\w*|concerns?|issues?|problems?|reasons? why|would (appear|show|come up)|disqualif\w*)\b)(?=.*(background (check|screen\w*|investigation|verification)|criminal (history |record )?(check|verification|background)|drug (test|screen)\w*|background\b[^.?]{0,40}\bscreen\w*|pre-?employment (?:[\w-]+ )?(?:screen|check|test)\w*|\b(?:exclusions?|sanctions?)(?: list)? (?:screen|check)\w*))(?=.*\b(willing|agree|consent|okay|ok|comfortable|able|confident|acceptable|submit|undergo|complete|pass|authori[sz]e|understand|acknowledge|subject to)\b)", ["Yes","yes","I agree","I consent","I understand","I acknowledge","Agree","Acknowledge"]),
  (r"\b(certify|confirm|represent|warrant|agree|acknowledge)\b.{0,200}\b(will not|does not|do not|would not|shall not|won.?t) (violate|conflict|breach|be in (violation|conflict|breach))", ["Yes","yes","I certify","I confirm","I agree"]),
  (r"\belected official\b|\b(held|hold) (a |any )?(role|position|office) with a government|political(ly)? (office|exposed)", ["No","no","None","Not applicable","N/A"]),
  (r"^(?!.*\b(what|which|how much|current)\b)(?=.*(salary|compensation|\bpay\b|pay range|base range))(?=.*\b(align\w*|comfortable|within your|within (?:our|the|this|that)(?: [\w-]+){0,4} (?:range|budget|band)|acceptable|in line|meets? your|match\w* your|work for you|proceed\w*|salary cap|can.?t exceed|cannot exceed)\b)", ["Yes","yes","I confirm","I agree","I understand","Yes, I understand","Aligned"]),
  (r"^(?!.*\b(?:what|which|how much|current|describe)\b)(?=.*(?:\b(?:posted|listed|stated|advertised|target|salary|pay|compensation) range\b|\brange (?:of \$|listed\b|posted\b|stated\b)|\bbudget for this (?:role|position)\b))(?=.*\b(?:align\w*|within the|works? for you|acceptable|comfortable|in line|meets? your|match\w* your)\b)", ["Yes","yes","I confirm","I agree","I understand","Yes, I understand","Aligned"]),   # 2026-12-31: "Does the posted range of $175,000 - $200,000 align with your expectations?"; a range that ends below $180K is asked first (rule above)
  (r"^(?=.*\bhow many years\b)(?=.*\b(back-?end|software|python|java|c\+\+|server-side|distributed|programming)\b)", ["25+ years","25+","20+ years","20+","More than 20 years","20 or more","15+ years","15+","More than 15 years","15 or more","Over 15","15-20 years","15-20","12+","10+ years","10+","10 or more years","10 or more","More than 10 years","More than 10","Over 10","11+","9+","8+ years","8+","8 or more","More than 8 years","More than 8","7+ years","7+","More than 7 years","6+ years","6+","More than 6 years","5+ years","5+","More than 5 years","5 or more","5-10 years","5-10"]),
  (r"(which|what|how).{0,80}(describe|best describes|characteri[sz]e).{0,100}(use|using|usage|integration|experience|proficiency|comfort).{0,80}(ai (coding )?(agents?|tools?|assistants?)|generative ai|genai|ai-assisted)", ["Harness builder","I build my own","I actively integrate AI","I have redesigned my workflow","I design or automate workflows with AI","Agentic practitioner","Power user","Expert","Advanced","I use AI daily","I use them daily","Daily","I use them regularly","I regularly","Regularly","Regular assistant user"]),
  (r"primary.{0,40}cloud (platform|provider)|cloud (platform|provider).{0,60}(primary|most experience|strongest|primarily)", ["Primarily AWS","AWS","Amazon Web Services","AWS (Amazon Web Services)"]),
  (r"^(?!.*\b(bilingual|korean|spanish|french|german|japanese|mandarin|other language|native language)\b)(?=.*\benglish\b).*(skill|proficien|level|fluen|communicat|command|speak)", ["Fluent","C2","C1/C2","Full professional","Native / Bilingual proficiency","Native or bilingual","Native/bilingual","Bilingual","Professional working","Advanced","Proficient","I can easily communicate","Native","Yes","yes"]),
  (r"full[- ]?time or (a )?part[- ]?time|(types?|kinds?) of (opportunit\w+|employment|positions?|work|roles?) .{0,40}(looking|seeking|interested|prefer|open to)", ["Full-Time","Full time","Permanent Full-time","Permanent","Full-time employment","Full-time, permanent"]),
  (r"^(choose|select|pick) (your )?(preferred )?currency", ["USD","US Dollar","US Dollars","$"]),
  (r"^(choose|select|pick) (your )?salary period|^(salary|pay) (period|frequency)", ["Annual","Annually","Yearly","Per year","Year"]),
  (r"^gross or net", ["gross","Gross"]),
  (r"^(do|have) you .{0,40}(demonstrated|proven|prior|previous|strong|direct|extensive)?.{0,20}(technical|engineering|people|team) leadership\b", ["Yes","yes"]),
  (r"^(?!.*\b(?:laid[- ]off|lay-?offs?|not (?:been )?renewed|non-?renewal|eliminated)\b).*ever been (dismissed|discharged|terminated|let go|fired|asked to (resign|leave))\b.{0,80}(employ\w*|job|position|work|role)", ["No","no","Never"]),   # applicant 2026-12-30: No
  (r"(contiguous |continental )?u\.?s\.? time[- ]?zones?|(overlap|align|work) (with|within|in|during) .{0,30}(pacific|eastern|central|mountain|\bpst\b|\best\b|\bet\b|\bpt\b) (standard |business )?(time|hours|working)", ["Yes, I will be working within","Yes","yes"]),
  (r"\bpolygraph\b", ["No","no","None"]),
  (r"^i declare that\b", ["Yes","yes","I agree","I declare"]),
  (r"(let us know|indicate|tell us|disclose|advise) if (any of |any )?(your )?(family|relatives?)", ["No","no","I don't have any","I do not have any","None","Not applicable","N/A"]),
  (r"(hybrid|in[- ]office|on-?site|in the office).{0,200}(can you|please) confirm.{0,80}(availab|able|commit|meet)", ["Yes","yes"]),
  (r"^(?!.*(highest|level|which|what|type of|master|\bph\.?d|doctor|advanced|graduate degree|mechanical|civil|chemical|nursing|medic|law degree)).*\b(do you (have|hold|possess|meet)|have you (obtained|earned|completed)|did you (earn|complete))\b.{0,80}\b(degree|bachelor.?s?|education requirements?)\b", ["Yes","yes"]),
  # 2026-12-28 Aledade: "Please list the state that you plan to be physically located in while employed" got "No" from the any-other-place rule and "Yes" from the U.S.-location rule
  (r"^(?!.*\b(race|racial|ethn\w*|gender|veteran|disab\w*|licens\w*|born|birth|bar\b|registered|incorporat\w*)\b)(?!.*\bstates? of (the )?(art|mind)\b)(?=.*\b(list|select|which|what|indicate|choose|enter|provide|specify|name|tell us)\b.{0,30}\bstate\b(?! (whether|if|your|the)\b)).*\bstate\b.{0,60}\b(located|reside|residing|live|living|work(ing)? from|based|employed)\b(?!.*\b(one of|any of) (these|the following)\b)", ["California","CA","CA - California","California (CA)","US-CA","Another State in the US","Another state","Other US","Other"]),
  (r"^(?!.*\b(application|apply|applying|interview|policy|certify|attest|are you an?)\b)(?=.*\b(led|lead|built|build|launch(ed)?|shipped|deployed|developed|owned)\b).*\b(ai agents?|agentic|llm|generative ai|genai|ai[- ](powered |based )?products?)\b.{0,80}\b(live |running )?in production\b(?!.*\b(how many|years)\b)", ["Yes","yes"]),
  (r"^(?!.*\b(experience|years)\b).*\b(have|hold|own|made|make)\b.{0,60}\binvest(ment|ments|ed)\b.{0,160}\b(un-?listed|privately[- ](held|owned)|private compan\w+|start-?ups?)\b|\bclose (personal )?friends?\b.{0,160}\b(competitors?|customers?|suppliers?|vendors?|clients?|working at|work at|employed)\b", ["__ASK__"]),   # 2026-12-28 Tencent: the applicant's and family's investments in unlisted companies, and close friends at Tencent / its competitors, customers or suppliers, are not on file (the "family members" rule had answered both No)
  (r"^(?!.*willing to disclose).*(covered fund|volcker rule|\bcontributions? to\b.{0,80}(candidate|elective office|state or local|official|campaign|ballot|inaugural)|political (contribution|donation)s?\b.{0,60}(made|past|last|two|2) )", ["__ASK__"]),   # 2026-12-28 BNY: personal investments and political contributions are not on file; the "immediate family" rule had answered the Volcker question No
 (r"(immediate family|family members?|relatives?|spouse|parents?|siblings?|business partners?)\b.{0,160}\b(government|governmental|state-owned|public (sector|official|office)|civil service)", ["No","no"]),   # RULES 2026-12-26: No (the applicant answered No for Citi and HPE); was __ASK__ since 2026-12-21 GE Vernova: "Have your immediate family member(s) ... ever been employed by any Government or government-owned entity?" is a family fact the applicant has not given: leave it to the applicant (was answered No by the broad "immediate family" rule)
 (r"(outside|additional|other|second|side) (employment|activit\w*|business\w*|jobs?|work)\b[^?]{0,160}\b(continue|maintain|keep)\b|\b(continue|maintain|keep)\b[^?]{0,80}(outside|additional|other|second|side) (employment|activit\w*|business\w*|jobs?)", ["No","no","None"]),   # applicant 2026-12-21: Hyperion AI ended June 2026, nothing kept after hire (was __ASK__). 2026-12-17: whether the applicant would KEEP outside work (Hyperion AI) once hired is the applicant's answer (RULES 2026-12-14); this choice version used to fall through to the Sept 30 outside-employment No rule (Mastercard Dec 16)
 (r"\b(board (position|seat|member\w*)|ownership|own(ing)? (an? )?(interest|stake|equity|shares?))\b[^?]{0,200}\b(competitive|business relationship|impartiality|productivity|effectiveness)|(competitive|business) relationship with (gsk|the company|us|our company)\b[^?]{0,200}\b(impartiality|productivity|judgment)", ["No","no"]),   # applicant 2026-12-21: Hyperion AI ended June 2026; no board seat / ownership tie   # 2026-12-17 GSK: ties through a board seat / ownership to a business that competes or does business with the employer, or that could lower productivity in the job, touch the applicant's own company (Hyperion AI): the applicant answers, never the bot (the generic personal-relationship No rule used to catch it)
 (r"\b(eligible|able|willing and able) to (obtain|get|receive|be granted)( and (maintain|hold|keep))? (an? |the )?(u\.?s\.? )?(government |federal |personnel )?(security )?clearance|eligib(le|ility) for (an? |the )?(u\.?s\.? )?(government |federal |personnel )?(security )?clearance", ["Yes","yes","Yes, I am eligible","Eligible","Eligible but no active clearance","Clearable"]),   # 2026-12-17 audit: LeoLabs "U.S. citizen who is eligible to obtain and maintain a U.S. personnel security clearance?" got No from the generic clearance rule; applicant is a US citizen who has never held a clearance but is eligible (same fact as the Oct rules "Clearable" / "Eligible but no active clearance")
 (r"are you a (u\.?s\.?|united states) citizen or (national|lawful permanent resident)|are you a (u\.?s\.?|united states) person\b|(u\.?s\.?|united states) citizen,? (or )?(national,? )?(lawful )?permanent resident.{0,80}(refugee|asylee)", ["Yes","yes","Yes, I am a U.S. citizen","I am a U.S. citizen"]),   # 2026-12-17 FICO (Workday): export-control preamble + "Are you a U.S. citizen or national, lawful permanent resident, refugee, or political asylee?" was answered No; the applicant is a US citizen
 (r"\bunrestricted right to work\b|\bunrestricted (work )?authori[sz]ation to work\b", ["Yes","yes"]),   # 2026-12-17 Salesforce (Workday): "Do you have the unrestricted right to work ... (answer No if on any visa)" was answered No; the applicant is a US citizen
 (r"^if you (were|have been) (formerly|previously) (employed|worked)\b.{0,160}\bformer worker record", ["No","no"]),   # 2026-12-17 Stord (Workday): the "previously worked here" radio carries this label; the applicant never worked there
 (r"^i understand that (my )?employment\b.{0,80}\b(dependent|contingent|conditional) (up)?on (the )?successful completion of (a|the) background (check|screening)", ["Yes","I understand","I acknowledge","I agree"]),   # 2026-12-17 The Standard (Workday): an acknowledgment of the background check was answered "No"
 (r"(authori[sz]ation|eligibility|permission|status) to work\b.{0,80}\b(subject to an? expiration|expir\w*|time[- ]limited|temporary)|work authori[sz]ation\b.{0,60}\b(expir\w*|time[- ]limited|temporary)", ["No","no"]),   # 2026-12-17 DISCO: US citizen, so the authorization never expires
 (r"\b(software development|software engineering)\s*(or|/|and)\s*(qa|quality assurance|testing)\b.{0,20}background|background in software (development|engineering)", ["Yes","yes"]),   # 2026-12-17 The Standard (Workday): the applicant's whole career is software development
 (r"\b(are you|is anyone|do you have).{0,40}\brelated to\b.{0,40}\bor (do you )?have a (close )?personal relationship|personal relationship \(this includes|by virtue of blood,? marriage", ["No","no","None"]),   # 2026-12-17 Citizens (Oracle): "Are you related to or have a personal relationship (... blood, marriage, domestic partnership ...) with any current colleague?" was answered Yes; applicant: no relatives / relationships at companies
 (r"how would you like to receive (updates|notifications|communications?)( about your application)?", ["Email only","Email","E-mail only","E-mail"]),   # 2026-12-16 Equinix: applicant wants email only, never SMS
 (r"(employed|worked) (by|for|at|with) (an? )?(organization|company|agency|employer|firm|business)[^?]{0,80}\b(that|which|who) (is|was|are|were) (an? )?[^?]{0,60}\b(clients?|customers?)\b", ["__ASK__"]),   # 2026-12-16 Fiserv: whether a past employer (JPMorgan Chase, Morgan Stanley ...) was this company's client is not in the applicant's facts
 (r"(personally )?(deployed|built|shipped|launched)( and (supported|operated|maintained))? an? (ai/ml|ai|ml|genai|gen ai|machine learning|llm)\b.{0,60}(production|live)", ["Yes","yes"]),   # 2026-12-15 Databricks: applicant 2026-10-08 "Yes to all technical questions"
 (r"do you poss?ess? one of the following", ["Bachelor or higher (completed and verified prior to start) from an accredited institution AND eight (8) years of software development experience.", "Bachelor or higher (completed and verified prior to start) from an accredited institution AND eight (8) years of software development experience"]),   # 2026-12-15 Solventum: B.E. Computer Science and Engineering + 25 years of software experience (saved facts)
 (r"^\s*working location\s*\*?\s*$|((us|u\.s\.) )?state of residence|which (us |u\.s\. )?state do you (currently )?(live|reside)|what (us |u\.s\. )?state do you (currently )?(live|reside)|state (in which )?you (currently )?(live|reside)", ["California","CA","California (CA)"]),   # 2026-12-15 Nex: the applicant lives in California (profile address); bots-first rule (applicant 2026-12-15)
 (r"willing to (work|be based) (out of|from|in|at) (our |the |one of our )?(san francisco|sf)\b|(san francisco|sf) or new york office|(san francisco|sf) office|willing to work (out of|from|in|at) (our |the )?offices? in (san francisco|sf)\b", ["Yes","YES","yes"]),   # 2026-12-15 Pallet: the applicant accepts SF Bay Area on-site / hybrid roles (RULES.md location rule)
 (r"(if no,? (please )?(identify|select|provide) your most recent country of citizenship|most recent country of citizenship or (lawful )?permanent residency).{0,80}(if yes|n/?a)", ["N/A","N/A ","Not Applicable","Not applicable","NA"]),   # 2026-12-14 CoreWeave: US citizen (applicant's standing answer, rules 246/273), so the follow-up is N/A; the applicant approved this exact answer and said "you should be running everything yourself"
 (r"(comfortable|willing|able|open)( with)? (working |to work )?(a )?hybrid.{0,60}(new[- ]?york|nyc)", ["Yes","yes"]),   # 2026-12-11 Dashlane; applicant opened New York hybrid roles (2026-12-09) and will relocate to NYC
 (r"(based outside|outside of|not based in) new[- ]?york.{0,40}(willing|open) to relocate|(willing|open) to relocate to new[- ]?york", ["Yes","yes"]),   # 2026-12-11 Dashlane (choice form)
 (r"(have|did) you (personally )?(defined|owned|set|led|drove|driven) (a |an )?(multi[- ]quarter |multi[- ]year |long[- ]term )?(technical|engineering|technology) roadmap", ["Yes","yes"]),   # 2026-12-10 SentinelOne; Yes to all technical questions (2026-10-08)
 (r"(have|did) you (personally )?migrated .{0,80}\b(bare[- ]metal|on[- ]prem\w*|physical servers?)\b.{0,80}\b(container\w*|kubernetes|k8s)\b", ["Yes","yes"]),   # 2026-12-10 LeoLabs; Yes to all technical questions (2026-10-08)
 (r"where in the (us|u\.s\.|united states) are you (currently )?(located|based|living)", ["San Francisco Bay Area","SF Bay Area","Bay Area","California","PST (Non-SF or Seattle Metro)"]),   # the applicant lives in Santa Clara; 2026-12-10 Mozilla
 (r"furthest you.{0,3}ve (personally )?taken a model", ["I owned model development through a production release to real users and helped measure or monitor its performance after release."]),   # applicant 2026-10-08 Yes to all technical questions: Hyperion AI RAG retrieval feature shipped to customers and measured; 2026-12-10 Mozilla
 (r"(able|comfortable|willing|prepared) to (do|complete|take|perform) .{0,30}interviews? in (python|go\b|golang|java\b|typescript)", ["Yes","yes"]),   # the applicant codes daily in Python and Go (also Java, TypeScript); 2026-12-10 Verkada
 (r"(have|did) you (personally )?(built|build|designed|developed|created|delivered) and (shipped|deployed|launched|delivered|released) (ai|a\.i\.|llm|gen ?ai|generative ai|machine learning|ml|automation|agentic|ai[- ]powered)", ["Yes","yes"]),   # applicant 2026-10-08: Yes to all technical questions (Hyperion AI agentic platform used by customers); 2026-12-10 Instacart
 (r"have you (ever )?worked (for|at) .{1,40} as an? (employee|intern|contractor)", ["I have never worked","Never worked","I have not worked","No"]),
 (r"have you been employed,? (or otherwise engaged,? )?by an? .{1,40}(entity|company|affiliate|subsidiary)( or (any )?(of its )?(affiliates?|subsidiar\w+))? in the past", ["No"]),   # Asana (Dec 3): never employed there (not on the resume)
 (r"(are you currently or have you ever been|have you ever been|were you ever) employed by .{1,40} or contracted to provide services", ["I have never been employed","Never been employed","No"]),   # Rubrik (Dec 3): "I have never been employed by Rubrik or contracted to provide services"
 (r"best describes your current \(?or most recent\)? engineering role", ["Staff+ Engineer","Staff+","Staff"]),   # Brex (Dec 3): CTO / Chief Architect -> the top level offered (Staff+)   # Robinhood (Dec 3): "Have you ever worked for Robinhood as an employee, intern or contractor?" -> "I have never worked at Robinhood"; only the first 4 preferences are typed into a combo filter
 (r"which state you (currently |primarily )?(reside|live)( in)?", ["California","CA"]),   # Invisible (Dec 3): "please confirm which State you currently reside in" - Santa Clara, CA
 (r"what state( or province)? do you (currently )?(live|reside) in", ["(US) California","California","CA","US-California","California (US)","United States - California"]),   # 2026-12-08 Instacart: options read "(US) California"; Santa Clara, CA
 (r"post-employment,? contractual or other restrictions|(contractual|post-employment) .{0,40}restrictions? .{0,60}prevent you from working", ["No","no"]),   # 2026-12-03 ConnectWise: the applicant has no non-compete / restrictive covenant (see the non-compete text rules)
 (r"minimum annual salary desired", ["250,000 to 260,000 USD","250,000 to 260,000 Usd","250,000 to 275,000 USD","250,000 USD+","250,000+ USD","$250,000+","240,000 to 250,000 USD","130,000 USD+","$130,000+","130,000+","__PAY__250000-325000"]),   # 2026-12-15 Clear Street: the menu now has 10K buckets; the applicant's desired base is $250K (answers: desired salary 250000)
 (r"to qualify for green card sponsorship", ["N/A","NA","Not applicable","Not Applicable"]),   # 2026-11-19 Prove: acknowledgement for sponsored hires; the applicant needs no sponsorship (was answered No)
 (r"in which languages (are you able to|can you|do you) (communicate|speak)", ["English"]),   # Boomi 2026-10-29: professional languages -> English only (never claim others)
 (r"would you like to opt out of (this|the) (ai |artificial intelligence )?(feature|tool|screening)", ["No", "No, I do not want to opt out", "I do not wish to opt out", "Do not opt out"]),   # MSK 2026-12-27: explicit opt-out question; applicant consents to AI screening, so No
 (r"may use artificial intelligence to match your (candidate )?information", ["I consent","I Consent","I agree","I acknowledge","Acknowledge","Accept","Agree","Opt in","Opt-in","I do not wish to opt out","I do not want to opt out","Do not opt out","No, I do not want to opt out"]),   # KLA 2026-10-29: consent to AI matching (never a bare Yes/No: either could mean opting out)
 (r"do you (have|meet|possess) at least the (basic|minimum) (job )?(requirements|qualifications)", ["Yes","yes"]),   # KLA 2026-10-29 (screened roles meet the basic requirements)
 (r"eligible for an? (24|twenty-four)[- ]month opt extension", ["Not Applicable","N/A","Not applicable","No","no"]),   # KLA 2026-10-29: US citizen, OPT does not apply
 (r"(select|choose) the corresponding pay frequency|^(desired |expected )?pay frequency", ["Annually","Annual","Yearly","Per Year","Year","Salary","Salaried"]),   # Epiq 2026-10-29: the salary figure given is annual
 (r"^(?!.*(hyperion)).*are you a current [\w'’&.\- ]{2,30} associate\b", ["No","no"]),   # Kohl's 2026-10-29: not a current associate (current employer excluded)
 (r"^(?=.*\b(will|do|would|does) you\b(?:(?!\?|\bnot\b|n.t\b|\bwithout\b).){0,80}\b(require|need)\b(?:(?!\?).){0,80}\bsponsor)(?=.*\b(authori[sz]ed|authori[sz]ation|eligible|permitted|allowed)\b.{0,140}\b(without|with no|no)\b.{0,60}\bsponsor)",
  ["No","no","No, I do not require sponsorship","I do not require sponsorship","No, I will not require sponsorship","I will not need sponsorship","I am legally authorized to work in this country for any employer.","I do not (and will not ever) require sponsorship in order to work in the US"]),   # US citizen: 'Applicants must be authorized to work ... without sponsorship. Will you now or in the future require sponsorship?' asks the sponsorship question (DigiCert, ZenBusiness, WelbeHealth: No), ahead of the authorization Yes rules
 (r"^(?!.*\b(will|do|would|does|shall) you\b.{0,80}\b(require|need)\b.{0,80}\bsponsor)(?!.*\b(require|need)\w* (any )?(form of )?(work-based |employment-based |visa |employer |company )?sponsorship\s*\?)(?=.*(united st|\bu\.?s\.?a?\b|\bamerica)|(?!.*\b(germany|deutschland|u\.?k\.?\b|united kingdom|england|britain|scotland|ireland|canada|india|israel|netherlands|france|spain|poland|portugal|singapore|australia|new zealand|japan|korea|china|hong kong|taiwan|brazil|mexico|argentina|colombia|switzerland|sweden|norway|denmark|finland|austria|belgium|italy|czechia|czech republic|romania|ukraine|eu\b|european union|europe|emea|uae|united arab emirates|dubai|saudi arabia|south africa|philippines|vietnam|indonesia|malaysia|thailand))).*\b(authori[sz]ed|eligible|permitted|allowed|entitled|(legally|lawfully) able)\b( lawfully| legally)? (to (lawfully |legally )?(work|be employed)|for (employment|work))\b.{0,140}?(\b(without|with no)\b.{0,45}?\b(sponsor\w*|restrictions?)\b|\bno (visa |employer |company |immigration )?sponsorship\b|\b(not|never) (requir|need)\w* (any |a )?(visa |employer |company )?sponsor)",
  ["Yes I am permanently authorized (US Citizen, Green Card Holder)","Yes, I am permanently authorized","Yes, without sponsorship","Yes, I do not require sponsorship","Yes","yes","I am authorized to work in the United States for any employer","Authorized to work in the United States for any employer","Yes, I am authorized"]),   # US citizen: 'authorized ... with no sponsorship needed / without any restrictions' is a Yes, ahead of the visa rules below that answer No when the question names H-1B / OPT / temporary authorization (Oct 19: Lively, Smartcat and U.S. Bank questions were answered No); a label that also asks 'will you ... require sponsorship?' after an 'applicants must be authorized ... without sponsorship' preamble stays with the No rules (DigiCert, ZenBusiness, WelbeHealth); Entrust (Oct 8): 'legally able to work ... without sponsorship now or in the future? (OPT and ...' went out with No
 (r"^(?!.*\bwhether\b)(?!.*\bor not\b)(?!.*\b(will|do|would|does|shall) you\b.{0,80}\b(require|need)\b.{0,80}\bsponsor)(?!.*\b(require|need)\w* (any )?(form of )?(work-based |employment-based |visa |employer |company )?sponsorship\s*\?)(?=.*(united st|\bu\.?s\.?a?\b|\bamerica)|(?!.*\b(germany|deutschland|u\.?k\.?\b|united kingdom|england|britain|scotland|ireland|canada|india|israel|netherlands|france|spain|poland|portugal|singapore|australia|new zealand|japan|korea|china|hong kong|taiwan|brazil|mexico|argentina|colombia|switzerland|sweden|norway|denmark|finland|austria|belgium|italy|czechia|czech republic|romania|ukraine|eu\b|european union|europe|emea|uae|united arab emirates|dubai|saudi arabia|south africa|philippines|vietnam|indonesia|malaysia|thailand))).*(\b(confirm|certify|attest|affirm|acknowledge|verify)\b.{0,120}\b(do|does|will|would)( not|n.?t)\b( now or in the future| currently| now)? (require|need)\b.{0,40}\bsponsor|^\s*(\d+[.)]\s*)?i (do|will)( not|n.?t) (now or in the future |currently )?(require|need)\b.{0,40}\bsponsor|\bsponsor.{0,300}\b(based on|given|in light of) (this|the above|that|these) (policy|information|requirements?|criteria)\b.{0,60}\beligible)",
  ["Yes","yes","Yes, I confirm","I confirm","Confirm","Yes, I am eligible"]),   # US citizen: statements that the applicant needs no sponsorship are a Yes (Oct 19 HomeVision 'Please confirm that you are a US resident who does not require visa sponsorship'; Sift '... unable to sponsor ... Based on this policy, are you eligible for hire?'), not the sponsorship No below
 (r"^(?!.*(clearance|polygraph|citizen|licen[cs]|degree|relocat|on-?site|in[- ]office|years of)).*^\s*(\d+[.)]\s*)?(i |by (checking|selecting|clicking)).{0,40}\b(confirm|certify|attest|affirm|represent)\b.{0,40}\bi am not (currently )?(restricted|bound|subject|a party)\b.{0,120}(covenant|non-?solicit|non-?compet|not to compete|restrict)",
  ["Yes","Yes, I agree","I agree","Yes, I confirm","I confirm","Confirm","Agree","yes"]),   # applicant: no non-compete / non-solicit (standing answers), so 'I confirm I am not restricted by any restrictive covenant ...' is a Yes (Oct 19 MassMutual: the covenant rules below answered No)
 (r"^(?!.*(clearance|polygraph|citizen|licen[cs]|degree|relocat|on-?site|in[- ]office|years of)).*^\s*(\d+[.)]\s*)?i (understand|acknowledge|agree)\b.{0,160}\b((may|will) be required to (sign|execute|enter into)\b.{0,120}\b(agreement|covenant)|will not (engage|participate)\b.{0,120}\bconflict of interest)",
  ["Yes, I agree","Yes","I agree","I acknowledge","I understand","Agree","Acknowledge","yes"]),   # acknowledgements, not questions: signing the usual IP / confidentiality / non-solicitation agreement on hire, no conflicting outside activity (no conflicts of interest: standing answers; Oct 19 MassMutual: answered 'No, I do not consent')
 (r"active cpa|\bcpa\b.{0,20}(licen[cs]e|certification|credential|eligib)|cpa[- ]eligible|certified public accountant", ["No","no"]),   # Crowe (Oct 17): not a CPA and not CPA-eligible (B.E. Computer Science)
 (r"ai\W{0,2}assisted resume\W{0,2}screening|resume\W{0,2}screening tool.{0,600}opt(\W| )?out", ["Opt In","Opt-In","opt-in","I consent","I agree"]),   # Crowe (Oct 17) Just-In-Time notice: same standing answer as the other AI-screening consents (opt in)
 (r"^(?!.*\b(yahoo|jp ?morgan|chase|morgan stanley|bloomberg|cadence|ankr|bank of america|merrill|barclays|mantara|hold brothers|compunnel|motocho|hyperion|goldman|bea systems)\b).*have you (ever )?(previously )?worked (in|at|for) .{1,80}\b(llp|llc|inc|corp|corporation|ltd|limited|plc|gmbh)\b", ["No","no"]),   # Procore: 'Have you ever worked in PricewaterhouseCoopers LLP (PwC)?' is a former-employer question (the generic 'have you worked ...' Yes rule must not answer it); the resume's employers are excluded
 (r"(participating in|served in),? (or within the past year have you served in,? )?any capacity on a government contract|restrictions resulting from your (current or past |past or current )?government service", ["No","no"]),   # TPR Education: no government contracts or government service on the resume (same as rule 'performance or negotiation of a government contract')
 (r"how many years of (professional |hands-on )?experience do you have (with|in|using) snowflake", ["__MULTI__","0","None","0 years","No experience","Less than 1 year"]),   # Unite Us: Snowflake is not on the resume (same as the OpenSesame Snowflake answer)
 (r"which generative ai tools\s+have you integrated into your day-to-day", ["__MULTI__","Claude","ChatGPT","Cursor"]),   # Zocdoc: applicant's daily stack (2026-10-02): Claude, GPT, Cursor (no Copilot/Glean/Codex on record)
 (r"must be domiciled in the u\.?s\.?|live permanently and maintain (a )?home address in the us", ["Yes"]),   # lives in Santa Clara, CA; US citizen
 (r"largest engineering team you have directly managed", ["11–15+","11-15+","15+","More than 15","11+"]),   # led 50+ (JPMorgan) and 75+ (Yahoo Finance) organizations
 (r"(personally|professionally|personally/professionally) deployed an? (ai|ml|machine learning) model to production", ["Yes"]),   # Hyperion AI: open-weight model serving (llama.cpp / vLLM) in production
 (r"proven track record (of )?building applications with large language models|built applications (with|using) (large language models|llms)", ["Yes"]),   # Yahoo Finance RAG assistants; Hyperion AI agent platform
 (r"current or former alphabet employee, intern, temporary worker, contractor, or vendor", ["Not Applicable","N/A","No"]),   # never worked for Google / Alphabet
 (r"^if you require work authorization,? what kind", ["Not Applicable","N/A","None"]),   # US citizen
 (r"^years of backend development experience", ["6+ years","6+","10+ years","5+ years"]),   # 25+ years of backend systems
 (r"development experience of event-driven architecture|experience (with|in) event-driven architecture", ["Systems Design","Implementation (Hands-on)"]),   # designed JPMorgan journal/replay event streams; Kafka/Redpanda
 (r"what is your level of experience in ai development", ["Strong experience (built and shipped AI features or applications to production)"]),   # Yahoo Finance RAG assistants, Hyperion AI platform
 (r"open to working (5|five) days onsite in one of our .{0,40}offices", ["Remote only","Remote"]),   # never 5 days in an office
 (r"open to working [1-4] days onsite in one of our .{0,40}offices", ["SF","San Francisco","San Francisco, CA","Bay Area"]),   # Sigma: SF up to 4 days is in scope (Bay Area); NYC only hybrid below 4 days
 (r"^are you an expert in python for data engineering", ["Yes"]),
 (r"^are you an expert in sql for data modeling", ["Yes"]),
 (r"^are you an expert in (pyspark|dbt|medallion)", ["No"]),   # Spark is on the resume but not as 'expert'; dbt / medallion are not on it
 (r"what country or countries do you have work authorization in", ["__MULTI__","United States (US) - Outside Eastern Time","United States (US)","United States","USA"]),   # Wave: US citizen in Pacific time
 (r"live within an? (4[5-9]|[5-9]\d|1\d\d)[ -]?miles? (radius )?of .{0,160}(san francisco|bay area|san jose|palo alto|mountain view)", ["Yes"]),   # Santa Clara is ~40-45 miles from San Francisco (Etsy: 60-mile radius list)
 (r"^are you interested in working from one of our offices", ["Yes - occasionally","Yes – occasionally","Yes, occasionally"]),   # remote role; open to visiting a Bay Area / NYC office
 (r"if you do not (have|hold) a (security )?clearance,? (are|would) you (be )?able to obtain", ["Yes.","Yes","Yes, I am able to obtain one"]),   # US citizen, eligible; never 'already have a clearance' (Defense Unicorns Oct 16)
 (r"^if yes,? what kind of sponsorship will you require", ["Not Applicable (No Sponsorship Required)","Not Applicable","N/A","None"]),   # US citizen
 (r"do you have prior brokerage experience", ["No"]),
 (r"^if yes,? in what role\??\*?$", ["N/A","Not Applicable","None"]),   # follow-up to a No
 (r"currently a licensed real estate (salesperson|agent|broker)", ["No"]),
 (r"do you have \d+\+? years of professional software engineering experience", ["Yes"]),   # 25+ years, front end and back end
 (r"heavy daily use of ai coding assistants", ["Yes"]),   # Claude Code daily (resume)
 (r"describe your level of familiarity with ", ["Moderately familiar","Somewhat familiar","Familiar"]),   # general knowledge of the company; never 'extremely'
 (r"which office are you will+ing to work .{0,40}days? a week from", ["__MULTI__","Oakland","San Francisco","Palo Alto","San Jose","Mountain View","Sunnyvale","Santa Clara","Redwood City","Menlo Park","Bay Area","New York","New York City","Los Angeles"]),   # Fervo: only the Bay Area office (Oakland); the rest are other-city on-site
 (r"(from )?which .{0,40}office (are|would) you .{0,40}(excited|want|prefer|like|able|willing|plan) to work", ["San Francisco","San Francisco, CA","SF","San Francisco Bay Area","Bay Area"]),   # Flock Homes (Dec 3) "From which Flock Homes office are you excited to work in-office 5 days/week?" (SF or Denver): the applicant lives in Santa Clara (Bay Area on-site OK, applicant 2026-11-03)
 (r"(years?|how long).{0,90}\b(ai|a\.i\.|ai/ml|ml|machine learning|llms?|large language models?|genai|gen ai|generative( ai)?|agentic|ai agents?|agents|rag|retrieval[- ]augmented|deep learning|nlp|mlops|llmops|model (training|serving|deployment)|prompt engineering)\b|\b(ai|a\.i\.|ai/ml|ml|machine learning|llms?|large language models?|genai|gen ai|generative( ai)?|agentic|ai agents?|agents|rag|retrieval[- ]augmented|deep learning|nlp|mlops|llmops|model (training|serving|deployment)|prompt engineering)\b.{0,60}\\byears\\b", ["3-5 years","3-5","3–5 years","3 - 5 years","3 to 5 years","3+ years","3+","3-4 years","3–4 years","3–4","3-4","3 years","3","2-5 years","2-4 years","2+ years","1-3 years","1-3"]),   # AI / LLM / agent work dates from 2023 (Yahoo Finance RAG, Hyperion AI): about 3 years, never the 25-year top band
 (r"which of the following industries have you worked in directly", ["__MULTI__","Core AI / AI-First Products & Platforms"]),   # Nextiva: Hyperion AI; the rest of the list (CX, CCaaS, UCaaS, telecom, marketplaces) is not on the resume
 (r"^what is your primary work location\??\*?$", ["__MULTI__","USA","United States","United States of America","US"]),   # Smartcat multi-select
 (r"select all examples of ai automation you have used", ["__MULTI__","Research, summarization, and information organization","Data analysis, reporting, and decision support","Functional workflow automation","Multi-step workflows, integrations, APIs, or AI agents","Team-level AI implementation, training, governance, or impact measurement"]),   # RAG assistants, benchmark scorecards, CI/eval gates, MCP servers + multi-agent loop, eval-gate governance as CTO
 (r"best describes the current or most recent industry in which you work", ["Technology"]),   # Hyperion AI
 (r"have we met you at one of our events", ["__MULTI__","None","No"]),   # CZI: never met at their events
 (r"design and operate distributed systems and a deep understanding of network protocols", ["Yes"]),   # low-latency trading and exchange-connectivity systems (JPMorgan, Hyperion), Go/gRPC services
 (r"personally deployed an ai/llm/rag/agent-based feature to real users", ["Yes"]),   # Yahoo Finance RAG research assistants; Hyperion AI agent platform shipped to customers
 (r"which of the following have you done in a current/previous role\?? select all", ["__MULTI__","Defined or enforced engineering standards for a team","Mentored junior or senior engineers in a formal or informal capacity","Led technical interviews and contributed to hiring decisions","Driven resolution of significant technical debt across a platform","Collaborated directly with Product or Design on roadmap prioritization","Introduced a new tool, framework, or practice that the team adopted"]),   # Cordial: all true for the applicant (Chief Architect / CTO: standards, hiring, AWS modernization, product alignment, eval gates)
 (r"which areas have you led teams in\?? select all", ["__MULTI__","GenAI / LLM products","RAG systems","AI agents","AI/ML infrastructure","AI evaluation systems","Distributed systems"]),   # Lattice: Hyperion AI (agents, model serving, eval/benchmarking), Yahoo Finance RAG, trading distributed systems
 (r"which responsibilities have you owned\?? select all", ["__MULTI__","Hiring engineers","Managing performance","Coaching senior engineers / tech leads","Owning roadmap delivery","Managing cross-functional stakeholders"]),   # built and led teams (CTO; Yahoo Finance 75+; JPMorgan 50+)
 (r"hands-on responsibility have you had for snowflake", ["I have not worked professionally with Snowflake."]),   # Snowflake is not on the resume
 (r"your role in designing and maintaining production etl/elt pipelines", ["I have owned the design and architecture of production ETL/ELT pipelines across multiple data sources and systems."]),   # JPMorgan event streams, Yahoo Finance data paths, Hyperion chain/RPC ingestion
 (r"experience preparing data platforms for ai or llm use cases", ["I have designed or owned data architecture for AI/LLM use cases, including areas such as semantic layers, vector search, governed data access, or AI-ready datasets."]),   # Yahoo Finance RAG research assistants, Hyperion AI platform
 (r"experience establishing data governance practices", ["I have implemented multiple governance practices within an existing framework."]),
 (r"applied software engineering standards within data engineering environments", ["I have established or owned engineering standards across areas such as CI/CD, testing, code review, monitoring, telemetry, and technical documentation."]),   # Chief Architect / CTO
 (r"experience with data modeling and performance optimization", ["I have designed production data models and independently optimized query or pipeline performance."]),
 (r"how is your current work split between back-?end and front-?end|split between (your )?back-?end and front-?end work", ["Mostly backend (80%+)","Mostly backend","Backend"]),   # Pave (Dec 3): resume = Rust / C++ / Go / Python backend and systems services (one benchmark UI)
 (r"smallest (size )?(company|organi[sz]ation|employer|startup)\b.{0,40}\b(worked|been employed|employed)", ["1–10 employees","1-10 employees","1 - 10 employees","1–10","1-10","1 to 10 employees"]),   # applicant 2026-12-04: "1-10 employees" (the smallest company they have worked for; Osano's required question)
 (r"(able|willing)( and (able|willing))? to (work|be|commute|join us) (from |in |into |at )?(the |our )?office [123] days?|office [123] days?\s*(a |per |/\s*)week|in[\s-]*office [123] days?", ["Yes","YES","yes"]),   # applicant (2026-10-04): yes to office 1-3 days (Bay Area roles only reach the bot); 2026-12-04: Checkr "join us in the office 3 days/week" (select)
 (r"best describes your current level of hands-on software engineering involvement", ["I write and ship production code regularly while also leading engineers."]),   # resume: hands-on technical leadership, critical-path code (Hyperion AI)
 (r"best describes your experience with ai-assisted or agentic software development", ["I have directly used agentic or AI-assisted development workflows in production software delivery."]),   # resume: Claude Code-assisted debugging, tests and reviews
 (r"^(?!.*(hyperion|yahoo|morgan|chase|bank of america|merrill|barclays|bloomberg|cadence|ankr|motocho)).*(are you or have you ever been|have you ever been) retained as a consultant to,? or employed by", ["No"]),   # ICONIQ: never a consultant to / employee of the hiring firm (former employers excluded)
 (r"are you currently or were you previously an? .{0,40}employee.{0,80}(temp|vendor|contractor)", ["__MULTI__","None","None of the above","No"]),   # GFiber multi-select (Former Employee / Temp / Vendor / None): never worked there
 (r"can be based in .{0,60}san francisco bay area.{0,120}which best describes your situation", ["I'm currently based in the San Francisco Bay Area.","I’m currently based in the San Francisco Bay Area."]),   # Frontera: lives in Santa Clara
 (r"which have you used in production within the last 2 years", ["__MULTI__","None of these"]),   # AnswerRocket: Databricks / Delta Lake / Unity Catalog / Snowflake / dbt are not on the resume (Spark/Flink are)
 (r"right to request a non-automated, human-led review|preferred evaluation method", ["Standard Process: I consent to the use of AI-assisted screening to expedite my application."]),   # the applicant consents to AI screening (Workday autoreview rule)
 (r"okay to work in our san francisco,? (ca )?office \d days", ["Yes"]),   # Five9: SF hybrid 3 days; lives in Santa Clara
 (r"been the hiring manager or played a primary role in the hiring process", ["Yes"]),   # built and led teams (CTO, Yahoo Finance 75+, JPMorgan 50+)
 (r"^do you have a security clearance\?? if so,? which clearance level", ["No, I do not hold a clearance"]),
 (r"^what is the status of your security clearance", ["I HAVE NEVER HAD A SECURITY CLEARANCE","I have never had a security clearance"]),
 (r"^have you (ever )?held,? or (do you )?(currently )?hold,? an? (active )?security clearance", ["Never held a clearance","I have never held a clearance"]),   # Vannevar Labs (Oct 30): US citizen, never held a clearance
 (r"^are you located in the (nyc|new york( city)?) area\??\*?$", ["No"]),   # lives in Santa Clara, CA
 (r"^software expertise\*?$", ["Fullstack","Backend"]),
 (r"base salary range for this role is listed in the job posting.{0,80}willing to accept within this posted range", ["I'd like to discuss","I’d like to discuss"]),
 (r"experience leading architectural or technical roadmap decisions", ["I've set org-wide technical strategy and standards","I’ve set org-wide technical strategy and standards"]),   # Chief Architect, Yahoo Finance
 (r"experience working with high-scale, high-performance systems", ["Extensive — scalability and performance have been core focuses throughout my career"]),   # sub-250us trading paths, ~40M daily users
 (r"which of the preferred locations .{0,80}are you based", ["Not based in MA, MD, or Austin","Not based in"]),
 (r"^earliest start month", [time.strftime("%Y %B", time.gmtime()), time.strftime("%Y %B", time.gmtime(time.time() + 31 * 86400))]),   # starts immediately: this month (else next)
 (r"^are you an? .{0,50}\balum(na|nus|ni|nae)?\??\*?$", ["No"]),   # Success Academy: not a former student of the employer's schools
 (r"family member or close personal relationship with anyone", ["No"]),
 (r"current level of experience using ai tools or technologies in your work", ["I design, build, or lead AI-driven solutions as a key part of my role."]),   # CTO, Hyperion AI agentic AI platform
 (r"^what location are you planning to work from", ["California","HQ (San Francisco, CA)"]),   # Doximity: the applicant lives in Santa Clara, CA
 (r"^what category best describes you\??\*?$", ["Asian","Prefer not to say","I don't wish to answer","Decline to self-identify"]),   # Doximity demographic (race) question: the applicant is Asian
 (r"what age group are you in|^age( group| range)?\??\*?$", ["Prefer not to say","I prefer not to say","Prefer not to answer","I prefer not to answer","Decline to self-identify","Decline to answer","I don't wish to answer","I do not wish to answer"]),   # no age on record: decline only, never a guess
 (r"best describes your experience with observability in production", ["I have designed, implemented, or significantly improved observability for production systems, including monitoring, logging, alerts, dashboards, reliability metrics, and troubleshooting workflows."]),   # SLOs, OpenTelemetry / Prometheus / Grafana, 24x7 operation (Yahoo Finance)
 (r"which best describes your kubernetes experience", ["Deployed and operated clusters in production."]),   # resume: Kubernetes deployments/automation (Hyperion, exchange connectivity); not control-plane internals
 (r"hands-on experience with aws, gcp or azure", ["Deep experience with one provider"]),   # AWS (Yahoo Finance migration) deep; GCP/Azure lighter
 (r"built or worked on a voice ai agent|conversational voice assistant", ["No"]),   # nothing voice on the resume
 (r"require .{0,30}to sponsor a visa|will you ever in the future require .{0,40}sponsor", ["I do not (and will not ever) require sponsorship in order to work in the US","No"]),   # US citizen
 (r"strong background in backend or full-stack technologies in python", ["Yes"]),
 (r"exposure to ai agent frameworks", ["Yes"]),   # resume: LangChain RAG, LangGraph / CrewAI / AutoGen integration
 (r"able to come into the (sf|san francisco) office for an interview", ["Yes"]),   # lives in Santa Clara
 (r"currently located in the new york area", ["No"]),
 (r"able to come into the (ny|nyc|new york) office for an interview", ["Yes"]),   # applies to NYC hybrid roles and would relocate for them
 (r"able to work the hours of .{0,20}pacific time", ["Yes"]),   # lives in Pacific time
 (r"what language\(?s\)? are you fluent in", ["__MULTI__","English","Tamil","Hindi"]),
 (r"how involved have you been in system design decisions", ["I regularly lead system design and architecture decisions"]),   # Chief Architect / CTO
 (r"experience (do you have )?building or maintaining data systems such as sql", ["I’ve designed and owned production data systems, including databases, pipelines, and/or data warehouses","I've designed and owned production data systems, including databases, pipelines, and/or data warehouses"]),
 (r"experience (do you have )?working in startup or similarly fast-changing", ["Extensive experience thriving in high-change environments, regularly adapting priorities, working across responsibilities, and driving work forward with limited structure"]),   # co-founder twice
 (r"experience (do you have )?building scalable systems in a saas environment", ["Experience building SaaS systems with some scaling considerations"]),
 (r"experience with infrastructure-as-code tools", ["I’ve used IaC tools regularly but not as a primary owner","I've used IaC tools regularly but not as a primary owner"]),   # Terraform on the resume
 (r"which best describes your experience with ml system design", ["I have lead machine learning system designs, set engineering standards, lead technical meetings and proactively engage and mentor other engineers"]),   # CTO, Hyperion AI platform
 (r"experience owning the end-to-end development of machine learning", ["I have personally owned production ML systems through design, development, testing, deployment, monitoring, and ongoing maintenance."]),
 (r"identifying and coordinating data sourcing and labeling", ["I have contributed to data or labeling requirements, but have not owned them or coordinated their prioritization across teams."]),
 (r"largest engineering organization you have directly led", ["D. 60–70+ people, including a significant offshore/contractor organization","D. 60-70+ people, including a significant offshore/contractor organization"]),   # resume: directed 75+ engineers, senior managers and partners (Yahoo Finance)
 (r"experience managing offshore engineering organizations", ["C. Directly managed offshore teams and leaders across multiple locations/time zones"]),   # JPMorgan Chase org across US, UK and India
 (r"^(i have )?(experience )?(working )?(on|with|in) (globally |geographically )?distributed teams\??$|^i have experience working on globally distributed teams", ["Yes","yes"]),   # 2026-11-18 Jamf: led US / UK / India teams at JPMorgan Chase; 75+ engineers incl. offshore at Yahoo Finance
 (r"2 year ?/ ?associates? degree|associate.?s degree and/or a combination of relevant experience", ["Yes","yes"]),   # 2026-11-18 Jamf: B.E. Computer Science (bachelor's) + 25 years experience
 (r"(previously )?been a full[- ]time employee of a (software|technology|tech)( or (software|technology|tech))? company", ["Yes","yes"]),   # 2026-11-18 Aura: full-time at Yahoo (Yahoo Finance) and Hyperion AI
 (r"describe your deepest level of aws experience", ["D. Personally led modernization and scaling of mission-critical AWS platforms, including resiliency, scalability, availability, security, and cost management"]),   # Yahoo Finance bare-metal-to-AWS
 (r"which best describes your experience leading data platforms", ["C. Led engineering teams responsible for data platforms and pipelines"]),
 (r"which best describes your experience with healthcare data", ["C. Built or operated systems using healthcare data"]),   # applicant instruction 2026-09-30: healthcare experience Yes
 (r"how would you characterize your database expertise", ["C. Strong SQL/database architecture and performance-tuning experience"]),
 (r"how hands-on are you today with architecture and engineering", ["D. Remain deeply hands-on with architecture, technical design, troubleshooting, modernization, and emerging technologies while leading the organization"]),
 (r"experience using ai in the software development lifecycle", ["C. Have incorporated AI into development workflows such as coding, testing, documentation, code review, or troubleshooting"]),
 (r"experience with coding agents such as claude code", ["C. Have used them for meaningful development tasks or prototypes"]),
 (r"most mission-critical saas platform you have been responsible for", ["D. Highly available, mission-critical SaaS platform where outages had substantial customer/business consequences"]),   # Yahoo Finance 24x7, ~40M daily users
 (r"massachusetts to require or administer a lie detector", ["I am not located in Massachusetts"]),   # TransUnion (Oct 16): Santa Clara, CA
 (r"how were you referred to", ["Other","Other (please specify)"]),   # DHI (Oct 16): found on LinkedIn, which the menu does not list
 (r"will you now or in the future require sponsorship for employment visa", ["I am legally authorized to work in this country for any employer.","No","no"]),   # Agero (Oct 16): US citizen
 (r"(relative|cohabitant).{0,40}(employed|employee).{0,80}(guidewell|florida blue|subsidiar)", ["No","no"]),   # Florida Blue (Oct 16)
 (r"^current clearance level", ["Clearable","No clearance","None"]),   # Clarity Innovations (Oct 16): US citizen, never held a clearance (eligible to be cleared)
 (r"production experience with python and a relational store", ["Both, in production"]),   # Syndio (Oct 16): Python and Postgres in production (the applicant's stack)
 (r"what is your current work location status", ["Local to Emeryville, CA - no relocation needed","Local to","No relocation needed"]),   # Profluent (Oct 16): lives in Santa Clara, CA (Bay Area)
 (r"can you verify your legal right to work in the united states", ["I am authorized to work in this country for any employer.","Yes","yes"]),   # SupplyHouse (Oct 16)
 (r"hands-on experience with java and j2ee", ["D. I have 2+ years of experience developing, deploying, and maintaining Java/J2EE-based applications"]),   # GHX (Oct 16): years of production Java in financial services
 (r"experience designing scalable and maintainable systems", ["D. I have actively designed scalable systems or components used in production"]),   # Chief Architect / CTO
 (r"what level of experience do you have with ci/cd pipelines", ["D. Experience building, modifying, or optimizing CI/CD pipelines"]),   # CI/CD in the applicant's stack; led platform teams
 (r"how have you worked within agile/scrum teams", ["D. Actively contributed to sprint planning, retrospectives, and process improvements"]),   # engineering manager / CTO
 (r"ideal salary for your next role", ["$250,001 +","$250,001+","$250,000+","$225,001 - $250,000","__PAY__250000-325000"]),   # Teladoc (Oct 16): inside the applicant's $200K-$300K IC / $220K-$350K leadership range
 (r"current u\.?s\.? government security clearance status", ["Eligible but no active clearance","No active clearance","No clearance"]),   # Mattermost (Oct 16): US citizen who has never held a clearance - no active clearance claimed
 (r"(previously provided|currently providing|ever provided) (services|work) to .{0,60}as (a |an )?(contract|contractor|contingent)", ["No","no"]),   # Solventum (Oct 16): never a contractor there
 (r"^do you speak more than one language", ["Yes","yes"]),   # Clorox (Oct 16): English, Tamil and Hindi (see the 'other languages' rules)
 (r"hiring process will consist of .{0,400}(copilot|note-?taking)", ["Yes","I agree","I acknowledge","I understand","Agree","Acknowledge","I consent"]),   # Clorox (Oct 16): acknowledges the described process and AI note-taking on screening calls
 (r"^(?!.*\b(not|never|refrain from|prohibited from|without)\b.{0,40}\b(use|using|utiliz\w*|rely)\b)(?!.*\b(did|have) you (use|used)\b)(?=.*(\bai\b|a\.i\.|artificial intelligence|\bai[- ](enabled|powered|based|assisted|driven)))(?=.*(interview|note-?tak|transcri))(?=.*(consent|authori[sz]|permission|opt[- ]?in|okay with|ok with|comfortable with|agree to (the|its|their|our) use)).*", ["I acknowledge and consent to the use of AI-enabled tools for my interviews as described above.","I acknowledge and consent","Yes, I consent","I consent","Yes, I authorize","I authorize","Yes","I agree","Agree","Opt in","Opt-in"]),   # applicant 2026-10-30: "I consent to AI Interviews, no problem" (AI note-taking, transcription, AI-led interviews; never a pledge not to use AI)
 (r"what level of ownership have you had over production systems", ["Owned end to end systems/platforms","Owned end-to-end systems/platforms"]),   # NYC CJA (Oct 16): CTO at Hyperion AI (platform end to end), Chief Architect Yahoo Finance (40M daily users)
 (r"what best describes your role in cloud platform usage|what level of responsibility have you had for system reliability", ["Accountable for production system reliability"]),   # led delivery and 24x7 operation (Yahoo Finance AWS platform, Hyperion AI)
 (r"what best describes your involvement in engineering standards", ["Defined and enforced standards across teams"]),   # CTO / Chief Architect directing 75+ engineers; evaluation gates and code review for every change
 (r"authori[sz]ed to accept (full[- ]time )?employment in the (united states|u\.?s\.?)", ["Yes","yes"]),   # Eikon (Oct 16): US citizen
 (r"if residing in the u\.?s\.?,? please provide (your )?state|please provide (your )?state( of residence)?\??$", ["California","CA"]),   # Eikon (Oct 16): Santa Clara, CA
 (r"why are you interested in working at .{0,60}select all that apply", ["__MULTI__","Passion for Fintech Industry","Flexible Work Arrangements (Remote/Hybrid)","Remote work","Flexible work"]),   # Rocket Money (Oct 16): fintech focus and remote / hybrid preference - the applicant's own search rules
 (r"^which of the following have you worked with hands-?on\??", ["__MULTI__","Transport layer (L4) — TCP/UDP","Application layer (L5–L7) — HTTP, DNS, TLS, etc.","Agentic or tool-use systems","Retrieval-augmented generation (RAG)","Evaluation frameworks (offline, human-in-the-loop, or online)","Fine-tuning","Prompting"]),   # Censys (Oct 16): TCP/UDP market-data and trading transports, HTTP/TLS services; AI items as in the 'which of these' rule
 (r"(would|wish|want) (like )?to be contacted about future .{0,60}(opportunit|roles|openings|positions)", ["Yes","yes"]),   # CodePath (Oct 16): open to future roles
 (r"(do you have )?(a )?(strong |deep |solid )?proficiency (in|with) (python|go|golang|rust|c\+\+|java|sql)\b|are you (highly )?proficient (in|with) (python|go|golang|rust|c\+\+|java|sql)\b", ["Yes","yes"]),   # Collibra (Oct 16): writes Python, Go, Rust and C++ daily; years of production Java and SQL
 (r"^are you (able|eligible|allowed|permitted) to work in the (united states|u\.?s\.?a?\.?|us)\b", ["Yes","yes"]),   # Zeta Global (Oct 16): US citizen
 (r"^did (an? )?ai( tool| agent| assistant)? (complete|fill( out)?|submit|prepare|write) (this|the|your) application", ["Yes","yes"]),   # Censys (Oct 16): truthful disclosure - an AI agent fills these forms (applicant: AI used = Yes)
 (r"which of the following backend languages do you have deep expertise", ["__MULTI__","C++","Golang","Go","Java","Python","Rust"]),   # MariaDB (Oct 16): writes Python, Go, Rust, C++; years of production Java (reviewed answers)
 (r"which public clouds,? (do )?you have hands-on production experience", ["__MULTI__","Amazon Web Services (AWS)","AWS"]),   # AWS only: Yahoo Finance AWS modernization (no Azure/GCP track record on file)
 (r"(have )?at least 2 years of your software development,? been focused on data-intensive", ["__MULTI__","I have 2+ years of development focused on data-intensive applications","I have 2+ years of development focused on enterprise software"]),   # market-data / trading platforms and enterprise systems (25 years)
 (r"do you live within (a |an )?(4[5-9]|[5-9]\d|1\d\d)[- ]?miles?( radius)? of the following locations.{0,200}(san francisco|san jose|santa clara|bay area|palo alto|mountain view|sunnyvale)", ["Yes","yes"]),   # Etsy (Oct 16): Santa Clara is ~40 miles from San Francisco
 (r"what is your english (level|proficiency)|english (proficiency )?level\??$", ["C2","Native","Native or bilingual","Fluent","C1"]),   # Sezzle (Oct 16): CEFR scale; 25 years working in English in the US
 (r"have you personally done in a production data engineering", ["Implemented real-time data pipelines","Built AI/LLM/RAG data pipelines","Optimized Spark/PySpark workloads"]),   # AvidXchange (Oct 16): only items on the applicant's record (real-time market-data pipelines, LLM/RAG at Yahoo Finance and Hyperion, Spark); one tick satisfies the required list
 (r"are you fluent in english|(do you )?speak english fluently|english fluency\??$", ["Yes","yes","Fluent","Native or bilingual","Native"]),   # MariaDB (Oct 16)
 (r"^(?!.*(hyperion|yahoo|morgan|chase|bank of america|merrill|barclays|bloomberg|cadence|ankr)).*have you (ever )?been,? (at any time,? )?(employed|worked) (by|for)", ["No","no"]),   # Nutrafol / Unilever (Oct 16): never worked there (former employers excluded)
 (r"^(?!.*(hyperion|yahoo|morgan|chase|bank of america|merrill|barclays|bloomberg|cadence|ankr)).*are you (an? )?(active|current) (teammate|team member|employee|associate|colleague)\b", ["No","no"]),   # AvidXchange (Oct 16): not a current employee (former employers excluded)
 (r"will (that|your|this) (work )?authori[sz]ation expire|authori[sz]ation .{0,40}require renewal", ["No","no"]),   # IDEXX (Oct 16): US citizen - authorization never expires
 (r"do you (need|have) to (provide|give|serve) (a |any )?notice( period)?", ["No","no"]),   # TransUnion (Oct 16): available to start immediately (no notice period to serve)
 (r"hybrid work environment.{0,200}(are you able|can you|will you be able)", ["Yes","yes"]),   # Alloy (Oct 16): NYC Tue-Thu hybrid - the applicant takes NYC / LA hybrid roles (location gates already passed)
 (r"which team are you most interested in|which (of these |of the )?teams? (are you|would you be) (most )?interested", ["All of the above","Any of the above","No preference","Open to any team"]),   # Flex (Oct 16): open to every listed team
 (r"best describes your working rights|your (current )?working rights", ["United States Citizen or Permanent Resident","US Citizen","U.S. Citizen","United States Citizen"]),   # Firmus (Oct 16): US citizen
 (r"are you authori[sz]ed to work in the country (in )?which (this|the) role is located", ["I am authorised to work in the country which this role is located (citizen, permanent resident etc)","I am authorized to work in the country which this role is located (citizen, permanent resident etc)","Yes","yes"]),   # Fin (Oct 16): US citizen, no sponsorship
 (r"experience leading backend-heavy teams or customer-facing feature teams", ["Both","Backend-heavy"]),   # Boulevard (Oct 16): backend-heavy trading / platform teams and the Yahoo Finance consumer product
 (r"are you (an? )?(eu|european union) (resident|citizen)|do you (currently )?(reside|live) in the (eu|european union)", ["No","no"]),   # Adaptive (Oct 16): Santa Clara, CA; US citizen
 (r"^(?!.*(hyperion|yahoo|morgan|chase|bank of america|merrill|barclays|bloomberg|cadence|ankr)).*have you (ever )?(been|worked as) (a|an) .{0,60}\bemployee\??$", ["No","no"]),   # AB InBev (Oct 16): never worked there (former employers excluded)
 (r"apply to this job as a person with disabilit", ["No","no","I prefer not to disclose","Prefer not to disclose"]),   # AB InBev (Oct 16): no disability; the menu lists only disabilities or a decline
 (r"(of those years|how many (years )?(have been )?spent).{0,40}leading (teams|people|engineers)|years .{0,30}spent leading teams", ["10+ years","10+","More than 10 years"]),   # Ooma (Oct 16): 10+ years leading engineers
 (r"^current location:?\s*\*?$", ["Santa Clara, California","Santa Clara, CA","Santa Clara"]+_REGION+["Other"]),   # Ooma (Oct 16): Santa Clara is not in the office list -> Other (never a nearby office or a Remote option for another country)
 (r"have you worked with ai coding agents\s*\??$", ["Regularly define scope and direct AI agents to write most of the code, then review their output and own the hard problems myself","Yes","yes"]),   # CAST AI (Oct 16): Claude Code is a daily tool (reviewed AI-usage answer)
 (r"how actively do you use ai coding agents|agentic development tools in your (daily )?workflow", ["Regularly, as part of my normal workflow","Regularly"]),   # same reviewed answer: a daily tool
 (r"what type of contract do you prefer|(preferred|prefer) (type of )?(employment )?contract", ["Direct employment contract","Direct employment","Full-time employment","Permanent"]),   # full-time only
 (r"export of controlled or protected technolog.{0,200}i confirm i am one of|i confirm i am one of the following", ["A citizen of the United States","U.S. citizen","US citizen"]),
 (r"^i am one of the following:?\s*\*?$", ["U.S. citizen","US citizen","U.S. Citizen","A citizen of the United States"]),   # 2026-12-22 Federal Reserve (applicant: "I am an US Citizen"): options U.S. citizen / Permanent resident / U.S. national / Protected individual / Visa holder / Other   # Planet (Oct 16): US citizen
 (r"where have you seen .{0,60}prior to applying", ["on social media (LinkedIn","LinkedIn","third-party career site"]),   # Qualtrics (Oct 16): LinkedIn is the source (applicant, 2026-10-07)
 (r"open to (short|long|short/long|short or long)[ -]?(/long )?term contract|open to contract(-based| based)? (work|roles?|positions?)", ["No","no"]),   # full-time roles only (8th Light, Oct 16)
 (r"country or countries you anticipate working in|countr(y|ies) (you )?(anticipate|expect|plan) (to )?work(ing)? in", ["US","United States","United States of America","USA"]),   # Stripe (Oct 16): lists "US"
 (r"subject to any obligations or restrictions that (might|could|would|may) (impact|affect|limit)", ["No","no"]),   # same standing answer as the non-compete rules (Nextiva, Oct 16)
 (r"are you a current or former [\w .&-]{2,40} employee\??$", ["Not Applicable","No","Neither","I have never worked"]),
 (r"located within \d+ miles of our .{0,80}(headquarters|office)", ["I live outside the 40-mile radius and can work remotely","I live outside"]),   # remote US role, lives in Santa Clara
 (r"do you have a master.?s degree|master.?s degree \(or (its )?foreign", ["No","no"]),   # B.E. only (Pinterest, Oct 16)
 (r"are you willing to work in (santa monica|los angeles|culver city|san francisco|bay area|palo alto|menlo park|mountain view|sunnyvale|san jose|santa clara|redwood city|oakland|new york|manhattan|brooklyn)", ["Yes","yes"]),   # RAND (Oct 16): Bay Area home; LA / NYC hybrid allowed
 (r"are you willing to work in (washington|pittsburgh|boston|arlington|chicago|seattle|austin|denver|atlanta|dallas)", ["No","no"]),   # other US cities only if remote
 (r"scope a technical solution from an ambiguous opportunity", ["Yes","yes"]),   # Symmetry FDE (Oct 16): done as CTO / chief architect
 (r"furnish proof of age|provide proof of age|proof of (your )?age", ["Yes","yes"]),   # Oct 16 retries: an adult applicant can show proof of age
 (r"involved in the performance or negotiation of (a )?government contract", ["No","no"]),   # never negotiated or performed a government contract
 (r"control (a|any) political action committee|\bpac\b\)?\??$", ["No","no"]),
 (r"financial relationships? with (pwc|pricewaterhouse|deloitte|kpmg|ernst|ey\b)|financial relationship with .{0,40}(audit|accounting) firm", ["No","no"]),
 (r"represented yourself and your experience truthfully", ["Yes","yes"]),
 (r"do you have a ph\.?d|doctoral degree|doctorate", ["No","no"]),   # B.E. only
 (r"are you currently (directly )?employed (by|with|at) (?!hyperion)", ["No","no"]),   # Mazda (Oct 16): not employed by the hiring company (current employer is Hyperion AI)
 (r"proof of driving eligibility|driving eligibility", ["Yes","yes"]),   # same standing answer as the valid-driver's-license rule
 (r"^(what is your )?desired compensation\??\*?$", ["$200,000+","$200,000 +","$150,000+","$150,000 +","Negotiable","__PAY__250000-325000"]),   # Protiviti (Oct 16) buckets top out at $150,000+; standing range $200K-$350K
 (r"(can|will) you (be able to )?provide (proof|verification) of (your )?ident(ity|ify)\b.{0,30}(upon|at|on) hire", ["Yes","yes"]),   # Visa (Oct 16): I-9 identity documents at hire; no ID number is entered
 (r"(can|will|could) you (be able to )?(provide|furnish|show) (proof|verification|documentation) of (your )?(e\w{0,2}ligib\w*|employment eligibility|work authori[sz]ation|(legal )?right to work)", ["Yes","yes"]),   # Clearwater Analytics (Nov 3): 'If hired, can you provide proof of eiligibility?' (sic) - US citizen, I-9 documents at hire
 (r"which best describes the scope of your (current or most recent|current|most recent) role", ["I shape technical strategy across my company or industry, well beyond my own team and department.","shape technical strategy across my company","set technical direction for larger initiatives"]),   # 2026-11-18 Netlify: CTO of Hyperion AI (company-wide technical strategy); Chief Architect at Yahoo Finance over 75+ engineers
 (r"which best describes how you use ai in your (engineering|development|day-to-day) work", ["I build with AI: agents, harnesses, MCP servers, skills, or AI-powered features other people use.","I build with AI","build with ai"]),   # 2026-11-18 Netlify: built Hyperion AI's agentic platform (MCP tools, plan-validate-dispatch-replan loop, eval / replay gates)
 (r"best describes your experience building developer-facing (products|interfaces|tools)", ["I've led the architecture and development of developer-facing interfaces (such as web applications, CLIs, APIs, SDKs, or developer tools) used in production.","led the architecture and development of developer-facing"]),   # 2026-11-18 Netlify: as CTO led Hyperion AI's production API (LLM planner with RAG) and its MCP tools
 (r"which best describes your (hands-on )?experience with (ai|a\.i\.|llms?|generative ai|genai)\b", ["D. I have deployed and improved an AI application or workflow used by other people.","deployed and improved an AI application","deployed","production"]),   # Pontera (Nov 3): highest level - Hyperion AI agentic platform and production RAG / evaluation work used by others
 (r"(ever )?(acted|served|worked) as (a |the )?lead full[- ]?stack engineer", ["Yes","yes"]),   # Hook (Nov 3): Yahoo Finance (multiuser web app, bare-metal-to-AWS) and the applicant's own platforms; full-stack (backend + React web) is in the facts
 (r"if you are under (the )?age (of )?18, do you have or will you be able to obtain a work permit", ["I am 18 or older.","I am 18 or older","18 or older"]),   # Transamerica (Oct 16)
 (r"no transamerica company engages in the practice of polygraph", ["Yes","I acknowledge","yes"]),   # a notice to acknowledge
 (r"possess employment verification documentation that allows you to work in the united states", ["Yes","yes"]),   # RAND (Oct 16): US citizen
 (r"under any contractual or other obligation which would limit your ability to accept employment", ["No","no"]),

 (r"tuberculosis|\btb (screening|test)|(unless|other than|except)[^?]{0,120}disabilit[^?]{0,200}\b(are you able|can you|will you be able) to (meet|comply|provide)", ["Yes","yes"]),   # SCAN (Oct 16): a requirement with a disability/medical exception clause is not disability self-ID

 (r"proficiency (of|in) the english language|english language proficiency|level of english", ["Fluent / Native Speaker","Fluent","Native","Native or bilingual","Advanced"]),   # J&J (Oct 16)

 (r"^are you (currently )?a california resident\??$|^do you (currently )?(live|reside) in (the state of )?california\??$", ["Yes","yes"]),   # lives in Santa Clara, CA (KeyBank Oct 16)
 (r"^\s*are you (currently )?(a|an) (united states|u\.?s\.?|us) resident\s*\??\s*\*?\s*$|^\s*do you (currently )?(live|reside) in the (united states|u\.?s\.?|us)\s*\??\s*\*?\s*$", ["Yes","yes"]),   # US citizen living in California (GoGuardian Oct 31)

 (r"does not currently operate in certain states|unable to consider remote candidates who (primarily )?reside|(state|states) (in which|where) you (primarily |currently )?(reside|live)\b", ["California"]),   # lives in Santa Clara, CA (Vox Media Nov 1; Veeam Dec 3 "the state in which you currently reside")
 (r"present ability to work permanently in the (united states|u\.?s\.?)", ["Yes","yes"]),   # US citizen (Vox Media Nov 1)
 (r"(like|want|wish) to be considered for other (relevant |similar |suitable |open )?(positions|roles|opportunities|openings)", ["Yes, you may consider me for similar openings","Yes, please consider me","Yes","yes"]),   # open to other roles (Skylight Nov 1)
 (r"^for california applicants?:", ["I understand","I acknowledge","I confirm receipt","Yes"]),   # the applicant lives in California
 (r"^for (?!california)[a-z .]{3,30} applicants?:", ["Not Applicable - I am not a resident","Not Applicable","N/A","Not applicable"]),   # Bread Financial (Oct 16): other states' notices; the applicant lives and works in California
 (r"^in your government position, do/did you", ["No – My activities in my government position have no relation","No","Not applicable","N/A"]),   # KeyBank (Oct 16)
 (r"^select yes if you: \(1\) are under investigation", ["No","no"]),
 (r"^application acknowledgement:", ["I acknowledge","Yes"]),
 (r"^if you worked for .{1,40}, was it as an associate", ["I have never worked","Never","N/A","Not applicable"]),   # Nationwide (Oct 16)
 (r"recruiting operations to support the primary language", ["Fluent","Native","Advanced"]),   # Cardinal Health (Oct 16): English
 (r"centers of medicare (&|and) medicaid services.{0,300}(on-?site|vaccinat)", ["I will only work from home and will not be required","Not applicable"]),   # Ensemble (Oct 16): remote role
 (r"annual base salary expectation in usd", ["$250K – $300K","$250K - $300K","$250K-$300K","$300K+","$200K – $250K","__PAY__250000-325000"]),   # Alteryx buckets: 2026-12-21 the $250K-$300K bracket first (applicant range $250K-$325K)
 (r"based out of the scout motors headquarters in charlotte", ["I do not live within 60 miles and CANNOT relocate","I do not live within 60 miles and cannot relocate"]),
 (r"based out of the scout motors location in san ramon", ["I live within 60 miles of the San Ramon"]),   # Santa Clara is ~40 miles from San Ramon

 (r"^i believe that \(please select one\):?$", ["I AM NOT A VETERAN","I am not a veteran","I am not a protected veteran"]),   # S&P Global's veteran self-ID label (Oct 16)
 (r"^which of the following describes how you think of yourself\??$", ["Male","Man"]),   # S&P Global's gender label (options Female / Male / Prefer not)
 (r"are you an existing employee at life360", ["Not an Existing Employee","No","no"]),

 (r"select all countries in which you (currently )?hold citizenship|countries of (current )?citizenship|countries in which you (currently )?hold citizenship", ["United States of America","United States","USA","US"]),   # Marvell (Oct 16): US citizen

 (r"^(?!.*\b(yahoo|jp ?morgan|chase|morgan stanley|bloomberg|cadence|ankr|bank of america|merrill|barclays|mantara|hold brothers|compunnel|motocho|hyperion)\b)(have you been|were you) formerly employed (at|by|with)", ["No","no"]),   # Caesars (Oracle, Oct 16)
 (r"statement that best describes your age", ["I am age 21 or older","I am age 18 or older","21 or older","18 or older"]),

 (r"do you actively use ai tools in your (design |engineering |development )?workflow", ["Yes","yes"]),   # AI used = Yes (MrBeast Oct 16)
 (r"portfolio that includes shipped consumer products", ["Yes","yes"]),   # Yahoo Finance (~40M daily users), consumer fintech apps

 (r"which type\(?s?\)? of polygraph", ["None","No","N/A","Not applicable"]),   # Seekr (Oct 16): never had a polygraph
 (r"which level of (security )?clearance (have you|do you)", ["None (no clearance)","None","No clearance","N/A","Not applicable"]),
 (r"have you ever held (a|an|any) (u\.?s\.? )?(government )?(security )?clearance", ["No, never held a clearance","No","no"]),
 (r"^are you open to travel\??$|^(are you )?(open|willing) to travel\??$", ["Up to 25%","25%","0-25%","Yes","yes"]),   # LTS (Oct 16): bucketed options

 (r"previously been directly employed with deutsche telekom|employed (with|by) deutsche telekom ag or softbank", ["No","no"]),   # T-Mobile (Oct 16)
 (r"^are you interested in relocating\??( if so,? where\??)?$", ["Not interested in relocating","No","Local"]),   # T-Mobile options: Local / Statewide / Nationwide / Anywhere / Not interested (relocates only for NYC / LA hybrid)
 (r"i consent to .{0,40}retaining and using my application data", ["Yes","I consent","I agree","yes"]),   # BD (Oct 16): future-job matching, incl. AI (applicant consents to AI screening)

 (r"select all (the )?locations you (are|would be) able to work( a)? hybrid|locations? you (are|would be) able to work a hybrid schedule from", ["San Francisco","San Francisco, CA","SF Bay Area","Bay Area","Palo Alto","San Jose","Santa Clara"]),   # Lightning AI (Oct 16): lives in Santa Clara, Bay Area office without relocation

 (r"which cloud platforms have you (worked with|used)", ["AWS","Azure","GCP","Google Cloud"]),   # SS8 (Oct 16)
 (r"(implemented|managed|experience with) .{0,30}infrastructure as code .{0,120}(ci/?cd|pipelines)", ["Extensive experience","Extensive","Some experience"]),
 (r"indicate the location of your residency|location of your residency on your first day|state (of|where) you (will )?reside on your first day", ["California","CA","Santa Clara, California","Santa Clara, CA"]),   # Evolve (Oct 16)

 (r"notice period|how much notice", ["Less than 30 days","Less than 2 weeks","2 weeks","Two weeks","Immediately","Immediate","None","0-30 days","Under 30 days","1 month or less","Less than 1 month"]),   # S&P Global (Oct 16): bucketed options
 (r"what (types?|kinds?) of (work )?schedules? .{0,20}willing to work|work arrangements? .{0,30}(willing|open) to", ["Hybrid","Fully Remote","Remote"]),   # NYC/LA hybrid or remote; never five-day on-site outside the Bay Area

 (r"^(?!.*\b(yahoo|jp ?morgan|chase|morgan stanley|bloomberg|cadence|ankr|bank of america|merrill|barclays|mantara|hold brothers|compunnel|motocho|hyperion)\b)(are you currently,? or have you previously been|have you (ever )?(previously )?been) employed by .{0,80}(subsidiar|affiliat)", ["No","Not Applicable","N/A","no"]),   # Home Depot (Oct 16): options are Current/Former Associate or Not Applicable
 (r"do you have the required (amount of )?(directly )?relevant (work )?experience|have the (minimum )?(required )?(years of )?(directly )?relevant (work )?experience (as )?(specified|described|listed|outlined|required) in the job", ["Yes","yes"]),
 (r"(meet|have) the (minimum )?education(al)? requirements? (as )?(specified|described|listed|outlined|in)", ["Yes","yes"]),   # B.E. Computer Science and Engineering
 (r"sms text notifications|consent to receive automated (calls|texts)|pre-?recorded voice messages", ["I do not consent","No","no"]),   # applicant: no SMS (email only)

 (r"did you answer .{0,4}no.{0,4} to question ?1|answer(ed)? .{0,4}no.{0,4} to (question|q) ?1 .{0,120}yes.{0,4} to (question|q) ?2", ["No","no"]),   # Snap (Oct 16): the follow-up to "authorized? Yes / need sponsorship? No"
 (r"bilateral agreement|eligible for any visa classification|(e-3|h-1b1|\btn\b).{0,60}visas?\b.{0,40}\?", ["No","no"]),   # US citizen: no treaty-visa eligibility question applies (Snap Oct 16)
 (r"^(?!.*\b(five|5)\s*days).*\b(at least|a minimum of|minimum of)\s*(two|three|four|2|3|4)\s*days\s*(per|a|each)\s*week.{0,300}\b(able|willing) to (meet|comply|work)", ["Yes","yes"]),   # hybrid in-office minimum (2-4 days) at a Bay Area / NYC / LA posting the screens already allowed; five-day on-site stays out

 (r"years of experience .{0,60}(formal )?people management|years .{0,40}direct reports", ["5+","10+","5+ years","10+ years","More than 5 years"]),   # Huron 2026-10-16: CTO / engineering leadership
 (r"years of experience .{0,40}designing solutions on microsoft azure", ["1","1 year","1-2","1-2 years"]),   # resume lists Azure among skills; no Azure-specific track record (conservative)
 (r"export control (laws|regulations).{0,60}(select|indicate) your (status|citizenship)|select your (status|citizenship status) from (one of )?the following", ["Citizen of the U.S.","U.S. Citizen","US Citizen","Citizen of the United States","United States citizen"]),   # Seekr 2026-10-16: US citizen
 (r"^what is your desired annual compensation\??\*?$", ["$250,000 - $325,000","$250,001+","$250,001 +","$250,000+","$250,000 +","Yes","__PAY__250000-325000"]),   # 2026-12-19 Raymond James: "$220,000" (an old floor) picked the "$210,001 - $220,000" bucket; a menu without a $250K+ option is left for the applicant   # eClinical 2026-10-16: the form offers only Yes/No here
 (r"currently based in any of (these|the following) countries|which of (these|the following) countries are you (currently )?based in", ["United States","United States of America","USA","US"]),   # Vercel 2026-10-16
 (r"base salary for this role is \$?(\d{3}),\d{3}\s*[-–]\s*\$?(2\d\d|3\d\d),\d{3}.{0,40}(align|match|meet)", ["Yes","yes"]),   # posted band reaches the applicant's $200K+ IC range
 (NO_EXP_DOMAIN.pattern, ["0 - 1 year","0-1 year","0-1 years","0 – 1 year","Less than 1 year","< 1 year","None","0"]),   # 10-15 Guardant: no diagnostic / medical-device / pharma years on the applicant's record (truthful lowest band)
 (r"range (for this (role|position) )?is \[?\$1\d\d,\d{3}\s*[–-]\s*\$1\d\d,\d{3}\]? annually\.? do you acknowledge and agree that this range aligns", ["No","no"]),   # a posted range under $200K does not match the applicant's $200K+ expectation (truthful No)
 (r"range (for this (role|position) )?is \[?\$\d{3},\d{3}\s*[–-]\s*\$(2\d\d|3\d\d),\d{3}\]? annually\.? do you acknowledge and agree that this range aligns", ["Yes","yes"]),   # Cohere Health 2026-10-29: the posted band reaches the applicant's $200K+ floor
 (r"i consent to [\w&.' -]{1,40} using (these |its |our |the )?(ai|artificial intelligence|automated)( tools)? to (screen|review|evaluat|assess)", ["Yes","I consent","Yes, I consent","I Consent","I agree","Agree"]),   # FIS 2026-10-29: applicant consents to employer AI screening (never opt out)
 (r"(select|check|choose) all (the )?countries in which you (currently )?hold citizenship|countries? (of|in which you hold) (citizenship|permanent resident)", ["United States of America","United States","USA","US","Country not listed","None of the above","None of these","None"]),   # Marvell 2026-10-29: US citizen only (Marvell lists export-control countries: "Country not listed")
 (r"best describes your ability to meet .{0,40}(nyc|new york) office attendance|(nyc|new york) office attendance requirements", ["I live over 1 hour away from the NYC office","I live over 1 hour away"]),   # 10-15 DriveWealth: lives in Santa Clara (truthfully over an hour away) and will relocate for an NYC hybrid role, so not the "require remote / cannot meet" option
 (r"open to u\.?s\.?[- ]based candidates only", ["I am based in the U.S., and I am authorized to work in the U.S.","I am based in the U.S."]),   # 10-15 Spoiler Alert (U.S. citizen in California)
 (r"background check (that includes|with) (identity|identify) and work history verification", ["I am willing to participate in a background check","I am willing to participate"]),   # 10-15 Spoiler Alert: a later-stage check; nothing is entered now
 (r"directly managed an engineering team responsible for .{0,80}advertising technology", ["No","no"]),   # 10-15 MyFitnessPal: no ad-tech / consumer mobile ads in the applicant's record (truthful No)
 (r"did you (meet with|see|visit) .{0,80}(event|conference|booth|meetup)", ["No","no"]),   # 10-15 Defense Unicorns
 (r"have you added your full legal name", ["Yes","yes"]),
 (r"^additional information for california residents", ["Accept","Acknowledge","I acknowledge","I Acknowledge"]),
 (r"^ai policy for interviewers\W*$", ["Yes","yes"]),   # 10-15 Samsara: "do not use any AI tools during any part of the interview process ... indicate Yes if you have read and agree" (interview pledge: the applicant's standing Yes); ahead of the "ai policy" __ASK__ rule
 (r"where have you learned about samsara", ["Samsara blog or website","LinkedIn"]),   # 10-15 Samsara: found on its own careers board (Greenhouse)
 (r"willing to accept a (base )?salary (in the range of|between|of) \$\s?\d{2,3},\d{3} (to|and|-|–) \$\s?(2\d\d|[3-9]\d\d),\d{3}", ["Yes","yes"]),   # 10-15 Archer ($195,000 to $204,750): the band reaches the applicant's $200K IC floor (bands topping out under $200K do not match)
 (r"willing to work (in|from|at) (san jose|santa clara|sunnyvale|mountain view|palo alto|san francisco|menlo park|redwood city|cupertino|milpitas|fremont|san mateo)\b", ["Yes","yes"]),   # lives in Santa Clara (10-15 Archer San Jose)
 (r"^do you (have|hold|possess) an? master.?s degree", ["No","no"]),   # resume: B.E. Computer Science and Engineering only (10-15 Archer)
 (r"highly skilled with ai and ml frameworks|skilled (with|in) (ai|ml|machine learning)( and (ai|ml))? frameworks.{0,40}(pytorch|tensorflow)", ["Yes","yes"]),   # resume: language models with PyTorch/TensorFlow, open-model serving
 (r"eligible to work in the city/state/country in which this position is located", ["Yes","yes"]),
 (r"willing to travel,? what percentage|what percentage of (the )?time .{0,30}travel", ["Up to 25%","25%","Up to 25","10-25%","Up to 30% of the time","Up to 30%"]),   # 10-15 Calix (applicant: travel up to 25%); ahead of the plain "willing to travel" Yes rule
 (r"are you,? or are you related to,? a current customer,? supplier", ["No","no"]),   # 10-15 Calix
 (r"^what is your preferred language\W*$", ["English"]),   # 10-15 Ferguson
 (r"to the best of your knowledge,? are you related to or a close associate of someone", ["No","no"]),
 (r"if you do not currently live in the area for this position,? are you willing to relocate", ["Yes","yes"]),   # 10-15 Acrisure: the applicant relocates for the right role (and lives near its San Jose office)
 (r"track and report certain payments and transfers of value provided to certain health ?care professionals", ["C","(C) None of the above","None of the above"]),   # 10-15 Abbott: not a physician / licensed prescriber   # 10-15 MUFG (no known relationship to its customers' staff)
 (r"which generation applies to you|(what is your|select your) (age range|generation)|^age range\W*$", ["Prefer not to answer","I prefer not to answer","Decline to answer","Decline to self-identify","I don't wish to answer","Prefer not to say","I prefer not to say","I'd rather not say","Prefer not to disclose","Rather not say","18 and over","18 years of age and over","18 years or older","18 or older","50-59","50 - 59","50 to 59","50-54","45-54","45 - 54","50+","50 or older","40+","40 or older","40 and over"]),   # 10-15 Rocket: an age / birth-year proxy is never given (no DOB rule); Gap (10-16): an eligibility list (Under 16 / 16-17 / 18 and over) has no decline, so "18 and over"
 (r"potential reasons were important to your decision to apply", ["Opportunity for career advancement","Company reputation"]),   # 10-15 Disney (never "Friends/Family work at Disney" or "Park admission")
 (r"which of the following locations (would )?you (would )?be willing to relocate to", ["Westlake Village, California","Los Angeles, California","New York, New York","New York, NY"]),   # 10-15 Deckers: the applicant relocates only for LA- or NYC-area roles (not "anywhere")
 (r"^overall\W*$", ["Fluent","Fluent (C1)","Full Professional Proficiency","Advanced","Expert","Proficient","Native"]),   # 10-15 HP Workday "Languages" section: Overall proficiency for English (Fluent (C1) per the English rule)
 (r"providing reasonable support and accommodations? in our recruiting process", ["I do not require reasonable accommodation","I do not require an accommodation","No"]),   # 10-15 LendingTree (no accommodation needed)
 (r"what is your work eligibility status in the (us|u\.s\.|united states)", ["US Citizen","U.S. Citizen","United States Citizen"]),   # 10-15 Seneca Holdings
 (r"enrolled member of the .{0,40}nation", ["No","no"]),   # 10-15 Seneca Holdings (tribal membership: no)
 (r"ever been employed by .{0,60}family of companies", ["Not Applicable","No","Never"]),   # 10-15 Seneca Holdings
 (r"^if yes, please select the company below", ["N/A - None of the below","N/A","None of the above","Not Applicable"]),   # 10-15 Seneca Holdings follow-up   # 10-15 BigCommerce (U.S. citizen; queued roles are U.S.)
 (r"^have you represented yourself and your experience truthfully", ["Yes","yes"]),   # 10-15 Velir (answers come from the applicant's resume and standing answers)
 (r"^are you a bot\??\*?$", ["__ASK__"]),   # 10-15 Velir: an AI agent fills these forms, so the applicant answers this themselves (never the filler)
 (r"annual base salary expectation in usd", ["$250K – $300K","$250K - $300K","$250K-$300K","$300K+","$200K – $250K","__PAY__250000-325000"]),   # Alteryx $50K brackets: 2026-12-21 $250K-$300K first (applicant range $250K-$325K)
 (r"hold (legal )?permanent resident status in a country outside the (us|u\.s\.|united states)", ["No","no"]),   # 10-15 Analog Devices export-control question (U.S. citizen; no foreign residency on record)
 (r"commitments to another organi[sz]ation that (might|may|could|would) affect your employment", ["No","no"]),   # 10-15 Analog Devices (no non-compete or other binding commitment)   # 10-15 Samsung Research America: CCPA notice; the applicant is a California resident   # 10-15 Graphcore: the name entered is the applicant's full name as on the resume
 (r"which of our offices would you prefer to work from|which (office|location) would you prefer to work (from|in|out of)", ["Milpitas, California","San Francisco","Palo Alto","Mountain View","Sunnyvale","San Jose","Santa Clara","Remote","New York"]),   # 10-15 Graphcore: lives in Santa Clara (Bay Area office first)
 (r"located within \d+ miles of the .{0,120}office.{0,40}which location", ["None","None of the above","No"]),   # 10-15 FanDuel: Santa Clara is not within 120 miles of NY / Jersey City / Atlanta / LA / Toronto
 (r"unlawful in massachusetts to require or administer a lie detector", ["I don’t reside in Massachusetts.","I don't reside in Massachusetts.","I do not reside in Massachusetts","I am in California and I agree"]),   # 10-15 FanDuel (lives in California)
 (r"(ever been )?(disqualified|excluded|debarred) from or denied participation in any federal or state health ?care program|excluded from (participation in )?(any )?federal (or state )?health ?care program", ["No","no"]),
 (r"(do you have|hold) any professional licenses? or certifications? that (pertain|relate|apply) to", ["No","no"]),   # the applicant holds none
 (r"(are you|were you) (currently )?(or were you previously )?(currently )?an? .{0,40}employee\b|currently or (were you )?previously .{0,40}employee", ["No","no"]),
 (r"which type do you need for work authorization|visa sponsorship, which type|type of (visa )?sponsorship (do )?you (need|require)", ["Not Required","Not required","None","N/A"]),
 (r"what is your experience with (snowflake|sigma|databricks|dbt|airflow|kafka|spark|aws|gcp|azure|kubernetes|python|java|go|rust|c\+\+)", ["advanced","Advanced","Expert","expert"]),   # applicant 10-08: most experienced option, but never a certification claim
 (r"personally supported or contributed to taking .{0,40}(solution|product)|provided architectural leadership and technical oversight", ["Yes","yes"]),
 (r"\bOMOP\b", ["Yes","yes"]),
 (r"may we contact you about future opportunities|contact you about (other|future) (roles|opportunities)", ["Yes","yes"]),
 (r"^where are (you )?located\??\*?$|^which (u\.?s\.? )?state (are you|do you) (located|live|reside) in\??\*?$", ["California","CA","San Francisco Bay Area","SF Bay Area","Bay Area","San Francisco","San Jose","Silicon Valley","US - CA","USA - CA","West Coast","United States","United States of America","USA","US","U.S.","Remote - US","Remote (US)","North America"]),   # Cobalt 2026-10-29: state list; lives in Santa Clara, CA
 (r"hands-on experience with data warehousing and lakehouse architecture", ["I have designed and implemented these at enterprise scale"]),   # SupplyHouse 2026-10-29: 10+ yrs data engineering, Spark/Databricks data platforms
 (r"experience with data governance and security architecture", ["I have designed and owned governance/security frameworks"]),   # SupplyHouse 2026-10-29: owned security/compliance design for regulated systems (CTO, Hyperion AI)
 (r"owned and built systems that make agent-authored changes safe at scale", ["Yes"]),   # Antora 2026-10-29: evaluation gates and replay tests on every AI-written change (Hyperion AI)
 (r"expected compensation range (for|of) (this|the) (position|role)", ["$250,000 - $259,999","$240,000 - $249,999","$230,000 - $239,999","$220,000 - $229,999","$250,000+","$200,000+","$200,000 +","$200,000 and above","__PAY__250000-325000"]),   # Dutchie 2026-10-29: $10K bands; a mid band inside the applicant's $220K-$350K range
 (r"salary range you.?re targeting|targeting for your next opportunity|salary range (are you|you are) targeting", ["__PAY__250000-325000","$300,001","$250,001 - $300,000","$250,000+","$250,000 +","$240,001 - $260,000","$240,001","$220,001 - $240,000","$220,001","$200,001 - $220,000"]),   # Torc 2026-10-30: $250,000+ top bucket; highest band inside the applicant's $220K-$350K range (OnBoard tops out at $220,001-$240,000)
 (r"paid (work )?trial|mutual trial", ["Yes","yes"]),   # applicant 2026-10-12: willing to do a paid trial
 (r"experience in the credit industry|credit industry experience", ["Yes","yes"]),   # applicant 2026-10-12: 10+ years
 (r"(able|willing) to work .{0,30}eastern time|eastern time zone hours", ["Yes","yes"]),   # applicant 2026-10-12
 (r"what ethnicit(y|ies) do you identify with|ethnicities listed below|select (your|from the) ethnicit|please select .{0,40}ethnicit|race ?/ ?ethnicity|race and ethnicity|racial ?/ ?ethnic|select your race", ["South Asian (Not Latinx or Hispanic)","South Asian (Not Hispanic or Latino)","Asian (Not Hispanic or Latino)","Asian (Not Latinx or Hispanic)","Asian (Not Hispanic)","Asian (United States of America)","Asian: Indian","Asian - Indian","Asian Indian","Asian (Indian)","Asian - South Asian","South Asian","Asian","Asian or Pacific Islander","Asian or Asian American","Not Hispanic or Latino","Not Hispanic/Latino","Not Hispanic or Latinx","Not Hispanic","Non-Hispanic","Non Hispanic","No, not Hispanic or Latino","I am not Hispanic or Latino","I don't wish to answer","I do not wish to answer","Prefer not to say","Decline to self-identify","Decline to self identify"]),   # applicant 2026-10-13: Asian; 10-01: Asian (Indian) -> South Asian where the list splits Asian into subgroups
 (r"(new york city|\bnyc\b|new york state|new jersey|connecticut|massachusetts|washington state|colorado|illinois|texas) resident|resident of (new york|nyc|new jersey|connecticut|massachusetts|colorado|illinois|texas|washington)|(live|reside) in (new york city|nyc|new jersey)", ["No","NO, I am not a New York City resident","NO","no"]),   # lives in Santa Clara, CA (10-13 Cloud Software Group answered YES)
 (r"who is completing this application", ["An AI agent is submitting this on the applicant’s behalf","An AI agent is submitting"]),   # truthful disclosure
 (r"what (encouraged|prompted|motivated|led) you to apply", ["Job board / search engine","Job board","Job Board","Online job board","LinkedIn","Other"]),   # 10-13 HopSkipDrive: found via a job-board sweep
 (r"commercial hvac|\bahus?\b.{0,40}\bvavs?\b|ventilation controls", ["No","no"]),   # 10-14 R-Zero: no HVAC experience
 (r"located on the west coast|west coast hours", ["Yes","yes"]),   # 10-14 R-Zero: lives in Santa Clara, CA
 (r"prior interaction with .{0,60}(workshop|fab tour|engagement activit)", ["No","no"]),   # 10-14 GlobalFoundries
 (r"(present|past|present/past).{0,30}affiliation or working relationship with", ["No","no"]),   # 10-14 Gilead / Kite
 (r"are you an? (existing|current) (employee|team member) (at|of|with)", ["Not an Existing Employee","Not an existing employee","No","None of the above","N/A"]),   # 10-15 Life360 / Tile / Jiobit
 (r"(citizen|national|resident)s?,? .{0,40}of any of the following (countries|nations|regions)", ["None / Not applicable","None/Not applicable","None / Not Applicable","Not applicable","None of the above","None","Does not apply","No","no"]),   # 10-15 Torc export control (U.S. citizen)
 (r"if you checked any of the boxes above other than none", ["Not applicable","None / Not applicable","N/A","None","Does not apply"]),   # 10-15 Torc follow-up (nothing checked)
 (r"bachelor.{0,3}s? degree( or (a )?foreign equivalent)?( in)? .{0,60}(software|computer|engineering|related (technical )?field)", ["Yes","yes"]),   # 10-15 Tebra: B.E. Computer Science and Engineering, University of Madras
 (r"legally entitled to work in the us or canada|entitled to work in (the )?(us|united states) or canada", ["US","United States","USA"]),   # 10-15 Clariti (U.S. citizen)
 (r"(is|are) the (compensation|salary|pay) (range|band)s? within your expectations", ["Yes","yes"]),   # 10-15 Clariti
 (r"rate your ai (fluency|maturity)|ai (fluency|maturity) level", ["Transformation","Optimization"]),   # 10-15 Clariti: CTO of an AI-first company that built agentic platforms (AI as a core capability)
 (r"(live|reside|located) in .{0,40},? or (are you )?willing to relocate", ["Yes","yes"]),   # 10-15 Kaseya: "Do you currently live in ___, or are you willing to relocate there?" (willing to relocate)
 (r"professional english fluency|english fluency|speak, write,? and read english", ["Yes","yes","Fluent","Native"]),   # 10-15 Kaseya
 (r"provide documentation (reflecting|of|verifying|for) (the )?(education|employment)", ["Yes","yes"]),   # 10-15 Justworks
 (r"(ethnicity|race).{0,160}how would you describe yourself", ["I don't wish to answer","I don’t wish to answer","I do not wish to answer","Decline to self-identify","Prefer not to say"]),   # 10-15 Justworks lists only Asian sub-groups (East / South / Southeast); the applicant's answer is "Asian", so no sub-group is guessed
 (r"^(?!.*\b(aligned?|within|in line|comfortable|okay|ok|acceptable|fits?|meet)\b).*compensation expectations?", ["$250,000 – $260,000","$250,000 - $260,000","$250,000 –","$250,000","$240,000 – $250,000","$220,000 – $230,000","$220,000 - $230,000","$230,000 - $260,000","$230,000 – $260,000","$200,000+","$200,000 and above","__PAY__250000-325000"]),   # 10-15 Alarm.com; GLG (Oct 16) $230K-$260K band $10K brackets (applicant $220K-$350K: a mid-range band)
 (r"(role|job) (category|family|function) (most closely )?(matches|describes|fits) your (current|most recent|recent|current or (most )?recent) (position|role|job)", ["Software Engineering & Development","Software Engineering","Engineering","Artificial Intelligence & Machine Learning"]),   # 10-15 Kaseya (CTO / principal architect: software engineering)
 (r"accept responsibility for (continued|maintaining|ongoing|continuing) work (eligibility|authori[sz]ation)", ["Yes","yes"]),   # 10-14 J.D. Power (U.S. citizen)
 (r"(directly )?owned a production (data|ml|ai|analytics)? ?(system|pipeline|platform)", ["Yes — I was directly accountable for production reliability","Yes - I was directly accountable","Yes"]),   # 10-14 TGH: resume (Yahoo Finance market-data platform, Hyperion AI data services)
 (r"consent to the use of (ai|artificial intelligence)( tools)? (for|in|to) (evaluat|review|assess|screen)|tools to assist in the evaluation of (job )?applications", ["I consent","Yes, I consent","Yes","I agree","I accept","I have read and understand","I acknowledge","Acknowledged"]),   # 10-14 OneOncology: applicant consents to employer AI screening (never opt out)
 (r"(have )?you or your (current )?(company|employer) (ever )?(utilized|used|engaged|retained) [\w&.' -]{2,40} for (any )?services", ["No","None","Neither","None of the above","Not to my knowledge","Not applicable","N/A"]),   # 10-14 Armanino (to the best of the applicant's knowledge, no)
 (r"part 810|10 cfr (part )?810", ["No","no"]),   # 10-13 Kairos Power: never held a DOE Part 810 (nuclear export-control) authorization
 (r"which best describes the majority of your career", ["A mix of hands-on work and technical leadership or architecture","A mix of hands-on"]),   # hands-on architect + CTO
 (r"which are you more excited to spend most of your time on", ["Building and owning infrastructure/pipelines","A mix of both"]),
 (r"undergone any prior evaluation|prior evaluation at .{0,60}(test|interview)", ["No","no"]),
 (r"respond yes if you are an automated applicant|are you an automated applicant|ai agent, or equivalent", ["Yes","yes"]),   # truthful: the application is submitted by an AI agent on the applicant's behalf
 (r"currently live in one of the following (locations|states).{0,400}\bcalifornia\b", ["Yes","yes"]),
 (r"currently live in one of the following (locations|states)", ["No","no"]),
 (r"cpa license", ["No","no"]),
 (r"(related to|friends employed by) .{0,80}(blue cross|subsidiar)|related to a .{0,40}(partner or employee)|relatives have direct or indirect interests", ["No","no"]),
 (r"currently authorized for employment in the united states|legally (authorized|eligible) to work", ["Yes","yes","I am authorized to work in the United States for any employer","Authorized to work in the United States for any employer","Yes, I am authorized"]),
 (r"(currently |presently )?(resid(e|ing)|liv(e|ing)) in (this|the) country|resident of (this|the) country", ["Yes","yes"]),   # 2026-12-14 Coursera: US resident (country of residence = United States, rule above); bots apply only to US roles
 (r"willing to travel", ["Yes","yes"]),
 (r"comply with federal law to provide proof of (your )?(ability|eligibility)", ["Yes","yes"]),
 (r"how many years of (work |professional |relevant )?experience do you have (related|relevant) to this (position|role|job)", ["More than 5 years","More than 10 years","10+ years","5+ years","Over 5 years"]),   # Mayo: 20+ years in software / data platforms
 (r"indicate which, if any, where you are a citizen|citizen of any of the following (countries|nations)", ["None of these","None of the above","None"]),   # embargoed-country list (Cuba, Syria, North Korea, Iran, Sudan): applicant is a US citizen
 (r"desired total cash compensation", ["250,000 to 300,000","$250,000 - $300,000","250,000 - 300,000","__PAY__250000-325000"]),   # bands: inside both stated ranges ($220-350K leadership, $200-300K IC)
 (r"work permit is required for applicants under (age )?18", ["Not Applicable - I am not under 18 years of age or I have already graduated high school","Not Applicable","N/A"]),   # Stanford: an adult applicant
 (r"(like|want|wish) to be considered for (other|alternative|alternate|additional|similar|future) (positions|roles|opportunities|openings)|consider(ed)? (me|you) for (other|alternative|similar) (positions|roles)", ["Yes","yes"]),   # Coca-Cola 2026-10-16: alternative positions -> Yes
 (r"(citizen|national|resident)s?,? (national |or |and )*(or )?(resident )?of any of the following (countries|countries/regions|regions).{0,200}(iran|cuba|north korea|syria|crimea)|export control.{0,200}(iran|cuba|north korea|syria)", ["No","no","None of these","None of the above"]),   # applicant is a US citizen (Workday 2026-10-16)
 (r"(united states|u\.s\.) government or public institution employment experience|government or public (sector|institution) employment experience|prior (us |u\.s\. )?government\W{0,3}employment|(worked|employed) (for|by) the (us|u\.s\.|united states) government|(have you|do you)( currently,? or have you)?.{0,40}worked for the (us|u\.s\.|united states) government", ["No","no"]),   # HPE 2026-10-16: no government employers on the resume
 (r"possess a valid (work|residency|residence) permit", ["Not Applicable","Not applicable","N/A","Yes"]),   # HPE 2026-10-16: US citizen, no permit needed
 (r"declared ineligible to (contract|receive|import|export)|ineligible to contract with.{0,80}(government|agency)|debarred.{0,60}(defense|export|government)", ["No","no"]),   # Apptronik 2026-10-16 ITAR question
 (r"(would|will) (you )?be engaging in any of the above|engaging in any of the (above|listed) (listed )?(situations|activities)|advise if you (would|will) be engaging", ["No","no"]),   # HPE 2026-10-16 conflict-of-interest question (had answered Yes)
 (r"physician licensed to practice|licensed to practice medicine|sunshine act", ["No","no"]),   # BD 2026-10-16: not a physician
 (r"which language\(?s?\)? (are|is) you(r)? (business |professionally )?fluent|in which language.{0,20}(business )?fluent|languages? .{0,20}business fluent", ["English"]),   # Riot 2026-10-16
 (r"if yes,? (can you )?(please )?indicate the last (year|month) you worked for", ["n/a","N/A","Not applicable","Not Applicable"]),
 (r"(worked|work) for tencent|affiliated with tencent|owned by tencent.{0,200}(worked|employed)", ["No","no"]),   # Riot 2026-10-16: never worked for Tencent
 (r"accountable for defining and executing an? (enterprise[- ]wide|company[- ]wide|organization[- ]wide) (data|ai|technology|engineering) strategy", ["Yes","yes"]),   # AvePoint 2026-10-16: CTO & Co-Founder, Hyperion AI (company-wide data/AI strategy)
 (r"^(?![\s\S]*\b(california|ca)\b)(?=[\s\S]*\b(alabama|alaska|arizona|arkansas|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming)\b)(?=[\s\S]*((live|reside) in (one|any) of (them|these states|the following( u\.?s\.?)? states|the states listed)|(states|locations) listed below[\s\S]{0,60}do you live in one of them|which of (these|the following) states do you live in))", ["No","no","None of the above","None of these","None"]),   # Vercel 2026-10-20: the label lists the states (AL, AK, DE ...) and California is not one of them -> No (the rule below said Yes)
 (r"(states|locations) listed below.{0,60}do you live in one of them|do you live in one of (them|these states|the following states)|which of (these|the following) states do you live in", ["California","CA","Yes","yes"]),   # Flodesk 2026-10-16: lives in California
 (r"(willing|able) (and able |and willing )?to adjust your (working )?hours|adjust your working hours|work (later|overlapping|extended) hours (into the evening|when needed)", ["Yes","yes"]),   # Flodesk 2026-10-16
 (r"previously been directly employed (with|by) t-mobile|directly employed with t-mobile|(employed|worked) (with|for|by) t-mobile", ["No","no"]),   # T-Mobile 2026-10-16
 (r"which best describes how you use ai in your work", ["Architect \u2014 I've built systems with AI that others rely on","Architect"]),   # Cognitiv 2026-10-16: CTO of an AI company
 (r"do you have an? (master|ph\.?d|doctorate)\b.{0,20}(or|and)? ?(an? )?(master|ph\.?d|doctorate)?|(master'?s?|ph\.?d) (or|and) (master'?s?|ph\.?d) in an? (science|technology|stem|technical)", ["No","no"]),   # resume: B.E. Computer Science and Engineering only (Genentech 2026-10-16)
 (r"fluency in modern software architecture|solid grasp of data science and ai", ["Yes","yes"]),   # Genentech 2026-10-16: Distinguished Architect, AI/ML platforms
 (r"double[- ]check all the information|please (review|verify|confirm) (that )?all (the )?information (provided )?(above )?is (accurate|correct)", ["I have double-checked","I have double checked","I confirm","Confirmed","Yes","I understand","Acknowledged","I acknowledge"]),   # Vercel 2026-10-16
 (r"are you currently (attending|enrolled in) (college|university|school)|currently a (college |university )?student|are you an? (current )?student,? or (an? )?(recent |new )grad|(been|studied|enrolled|a student) (in|at) (an? )?(academic institution|university|college|school)\b.{0,40}\b(last|past) (\d+|one|two|three|four|five) years?|(attended|enrolled in) (an? )?(academic institution|university|college|school)\b.{0,20}\b(in|within|during) the (last|past) ", ["No","no"]),   # HackerRank 2026-10-16; Mercor 2026-10-20 "Are you a Student or New Grad?"; Authentic (Oct 23) "Have you been in an academic institution within the last 3 years?" got the generic technical Yes (education on record ends 1995)
 (r"which cloud platforms have you (worked with|used) in (a )?production", ["AWS","Private Cloud"]),   # resume: Chief Architect for Yahoo Finance bare-metal-to-AWS modernization (SS8 2026-10-16)
 (r"(implemented|managed) (or managed )?infrastructure as code.{0,80}ci/?cd", ["Extensive experience","Yes"]),   # resume: Terraform, CI/CD, AWS modernization
 (r"uses ai-based tools in the recruitment|consent to the use of ai in the recruitment", ["Yes","yes"]),   # Medtronic 2026-10-16: applicant consents to AI screening
 (r"statement which (most accurately|best) describes how you identify|identify (yourself )?as a diverse candidate|are you a diverse candidate", ["Prefer not to disclose","I prefer not to disclose","Prefer not to answer","I prefer not to answer","Prefer not to say","Decline to self-identify","I don't wish to answer","Decline to Answer","Decline to answer","I decline to answer"]),   # Ares Management (Dec 28): voluntary diversity self-identification asked among the required questions; declined as everywhere else
 (r"lesbian,? gay,? bisexual|lgbtq|member of the .{0,40}queer", ["Prefer not to say","I prefer not to say","Prefer not to answer","Prefer not to disclose","I prefer not to disclose","Decline to self-identify","I don't wish to answer","Decline to Answer","Decline to answer","I decline to answer"]),   # not in the applicant's standing answers (Mixpanel 2026-10-16; Scout Motors 'Prefer not to disclose')
 (r"would you like to be considered for other similar positions", ['Yes - By selecting "Yes" your application may be made available to hiring teams for positions to which you have not yet applied.',"Yes"]),   # full text: the option mentions "not yet applied", which a bare "Yes" never picks   # Stanford: open to other roles (same as 'open to other roles?' Yes)
 (r"desired salary is negotiable", ["Yes"]),   # the stated pay is a range
 (r"previously assigned a sunet id|email address ending in stanford\.edu", ["No"]),   # resume: no Stanford study or employment
 (r"(not aware of any process that could give rise|not currently under any coaching|not been performing coaching|not been suspended from coaching).{0,200}ncaa", ["True","Yes"]),   # NCAA coaching statements: never a coach, so each is true
 (r"(currently or have been|ever been) a driver.{0,60}uber|delivered with uber (eats|freight)", ["No"]),   # Uber gig-work question: No (same answer as the Oct Uber application)
 (r"^race or national origin \(option [23]\)", []),   # Uber: one race in Option 1; the optional extra slots stay blank
 (r"select the races you identify with|^race\b", ["South Asian (Not Latinx or Hispanic)","South Asian (Not Hispanic or Latino)","Asian (Not Latinx or Hispanic)","Asian","asian","Asian Indian","South Asian"]),
 (r"employed by one of the following organizations in the stanford", ["No","no"]),
 (r"desired schedule|employment desired:? full time or part time|^employment desired\s*\*?$", ["Full-Time","Full Time","Full-time","Regular"]),   # 2026-12-07 Vetsource (Workday): bare "Employment Desired" listbox; the applicant seeks full-time roles only
 (r"^please select the (country|location|region) you are applying (to|for|from)\s*\*?$", ["USA","United States","United States of America","US","U.S."]),   # 2026-12-07 Acronis (Workday): USA / Turkey / Everywhere Else; the applicant applies from the US to US roles
 (r"desired shift|shift preference", ["Day","Days","Day Shift","First Shift","1st Shift","Any"]),
 (r"drake software professional customer|taxact professional customer", ["No","no"]),
 (r"track and report certain payments and transfers of value", ["No","no"]),
 (r"previously applied for employment with", ["No","no"]),
 (r"highest (level of education|(level of )?(education(al)? )?qualifications?\b)", ["Bachelor's Degree","Bachelors Degree","Bachelor's","Bachelor","Bachelors","BS/BA","BS / BA","B.S./B.A.","BA/BS","BA / BS","B.A./B.S.","Undergraduate"]),   # B.E. Computer Science (Formation Bio Oct 16 lists PhD / MBA / MS/MA / BS/BA)
 (r"commutable proximity to .{0,60}office|open to relocat\w* (before|to)", ["I am willing to relocate before starting employment","willing to relocate","Yes"]),
 (r"best describes your data leadership experience", ["I was the founding or first senior data leader and built the function from a small base"]),
 (r"identify as transgender", ["No","no","Decline to Answer","Decline to answer","I decline to answer"]),
 (r"^ethnicity\b", ["South Asian (Not Latinx or Hispanic)","South Asian (Not Hispanic or Latino)","Asian (Not Hispanic or Latino)","Asian (Not Latinx or Hispanic)","Asian (Not Hispanic)","Asian (United States of America)","Asian: Indian","Asian - Indian","Asian Indian","Asian (Indian)","Asian - South Asian","South Asian","Asian","Asian or Pacific Islander","Asian or Asian American","Not Hispanic or Latino","Not Hispanic","No"]),   # some Workday "Ethnicity" lists hold race options (Horizon Media); Hispanic-only lists fall through to Not Hispanic
 (r"^(?!.*(veteran|military|armed|clearance|licen[cs]e|disabilit|felony|convict|sponsor|visa)).*^do you have .{0,80}\bexperience\b", ["Yes","yes"]),
 (r"invited to our recruiting events|receive information about our work", ["No","no"]),
 (r"do you have a bachelor.?s degree", ["Yes","yes"]),
 (r"(do you have )?(a )?minimum of \d{1,2}\+? years|at least \d{1,2}\+? years of (professional )?experience", ["Yes","yes"]),
 (r"desired base salary|desired (annual )?salary range|base salary range you are seeking", ["__PAY__250000-325000",">$200,000","$200,000+","$200,000 +","Over $200,000","$200,000 and above"]),
 (r"live within (a )?\d+ miles?( radius)?", ["Yes","yes"]),
 (r"confirm that my salary expectations are within the range", ["Yes","yes","I confirm","I agree"]),
 (r"^prefix$", ["Mr.","Mr"]),
 (r"may use artificial intelligence or other automated tools", ["I acknowledge","I Acknowledge","Acknowledge","I understand","I agree","Yes"]),
 (r"at any time worked for|ever worked for .{0,60}(brands|subsidiar|affiliates)", ["No","no"]),
 (r"^what is your identity\??$", ["Male","Man","Prefer not to answer","I prefer not to answer"]),
 (r"^how do you identify\??\*?$", ["Male","Man","I choose not to respond","Prefer not to answer","I prefer not to answer","Decline to self-identify"]),   # CSAA (10-23) gender checkboxes (Female / Male / Nonbinary / ... / I choose not to respond): the applicant's gender is Male; any other list (e.g. race) gets the decline
 (r"serve as a director, officer, adviser.{0,40}consultant", ["Yes","yes"]),   # 2026-12-28: true as "consultant" (self-employed for a banking client, resume)
 (r"serve as a director, officer, adviser|currently serve as an officer, director", ["No","no"]),   # 2026-12-28: Hyperion AI ended 06/2026; no officer / director post since
 (r"related to,? or (do you )?have a close personal relationship with an employee", ["No","no"]),
 (r"type of employment desired", ["Full-Time","Full-time","Full Time","Regular Full-Time","Regular"]),
 (r"(seeking|looking for) a full[- ]time,? (or )?part[- ]time,? or (temporary|contract)|full[- ]time, part[- ]time,? or temporary(/contract)? (role|position|employment)", ["Full-time","Full-Time","Full Time","Full time","Regular Full-Time"]),   # Valeris (Oct 28): full-time only
 (r"(do you )?(hold|have) (an )?active licen[cs]e\(?s?\)?.{0,30}certification", ["No","no"]),   # Valeris (Oct 28): no active licenses or certifications (standing.md)
 (r"can you work any shift|can you work overtime", ["Yes","yes"]),
 (r"experience working for northwestern mutual", ["I have never worked for Northwestern Mutual","Never worked","No prior"]),
 (r"participating with any of these partnership programs", ["None","No","None of the above","I am not participating"]),
 (r"attest that you are not engaged in activities that could be considered a conflict of interest", ["Yes","I attest","I agree","I acknowledge"]),
 (r"valid driver.?s license", ["Yes","yes"]),
 (r"18 years of age or older|at least 18 years", ["Yes","yes"]),
 (r"verify my identity and eligibility to work", ["Yes","yes"]),
 (r"opt out of this regular practice|not have your resume considered for these additional opportunities", ["Opt-In","Opt In","opt-in"]),
 (r"type of employment arrangement", ["Fulltime Employee","Full-time Employee","Full-time","Full time","Fulltime"]),
 (r"^have you (ever )?(implemented|used|integrated|developed|created|deployed|designed) (or (used|implemented|built|deployed|integrated) )?", ["Yes","yes"]),
 (r"do you have (a |an )?(strong |solid |deep |good |basic |working |thorough |excellent )?(fundamental |technical |practical )?(understanding|knowledge|grasp|familiarity|command) (of|with)", ["Yes","yes"]),
 (r"specify (the )?(clearance )?level|(what|which) (level of |security )?clearance (do you|level)|clearance level", ["No, I do not have a clearance","I do not have a clearance","None","No clearance","N/A","Not applicable"]),
 (r"percentage of travel|percent(age)? .{0,30}travel|travel .{0,30}percent", ["Up to 25%","0-25%","0 - 25%","0-25","1-25%","10-25%","Less than 25%","Under 25%","25% or less","Up to 25","25%"]),   # 2026-11-06: was 50+% first; the applicant travels up to 25% (AGENT_BRIEF)
 (r"^please check one of the boxes below|voluntary self-identification of disability|form cc-305", ["No, I do not have a disability and have not had one in the past","No, I don't have a disability and have not had one in the past","No, I do not have a disability","No, I don't have a disability","No"]),   # disability self-ID (CC-305): standing answer No
 (r"you answered .{0,3}no.{0,3} to the previous question.{0,120}(most accurately fits|best describes|applies to) your (situation|status)", ["I am a U.S. citizen.","I am a U.S. citizen","U.S. citizen","US Citizen","I am authorized to work permanently in the country"]),   # follow-up to 'need sponsorship? No': the applicant is a US citizen
 (r"are you (an )?internal (applicant|candidate)|internal applicant\?", ["No","no"]),
 (r"if you do not live within (a )?commut\w* distance.{0,80}(willing|open) to.{0,12}relocat", ["Yes","yes"]),   # applicant: relocates (ahead of the commute rule, which would answer No; 10-08 Live Nation)
 (r"would like to process the information you provide.{0,60}artificial intelligence|using an artificial intelligence \(ai\) tool.{0,300}opt out|uses artificial intelligence \(ai\) tools to assist in reviewing applications", ["I understand and consent to the process described above","I consent","I agree","Opt in","Opt-in","Accept","Agree","I acknowledge"]),   # applicant: consent to the employer's AI screening (10-08 TruStage); no bare Yes next to an opt-out choice
 (r"how would you like us to communicate updates", ["Email","E-mail","Email Only","Email only"]),   # 10-08 Pax8
 (r"(are|would) you (be )?(willing|open) to relocate\??\*?\s*$", ["Yes","yes"]),   # applicant relocates (ahead of the located-near rule; 10-09 Guardian)
 (r"may use artificial intelligence tools .{0,60}(to automate the sorting|preliminary screening)", ["Yes","I consent","I agree","I acknowledge","Accept"]),   # applicant: consent to the employer's AI screening (10-09 Guardian)
 (r"industry that best aligns with the industry of your current or former employer", ["Technology","Information Technology","Software"]),   # current employer Hyperion AI (AI / software)
 (r"are you a recent graduate", ["No","no"]),   # applicant: 25+ years of experience
 (r"^please select one of the following:?\*?$", ["I am a U.S. Citizen, lawful permanent resident or conditional lawful permanent resident, Refugee, or Asylee","I am a U.S. Citizen"]),   # 10-08 Dimensional export-control status; matches only the citizen option
 (r"do you have any licenses or professional certifications that are relevant", ["No","no"]),   # applicant: certifications -> No
 (r"may we share your resume with our clients", ["Yes","yes"]),   # consent -> Yes
 (r"how would you prefer we contact you for scheduling", ["Email","E-mail"]),   # 10-08 Allstate
 (r"would you be interested in hearing about contract roles", ["No","no"]),   # applicant: full-time only (temp/contract -> No)
 (r"^i acknowledge that if i live within a .{0,20}commute of any", ["Yes","I acknowledge","I Acknowledge","Acknowledge","I agree"]),   # 10-08 Collectors: an acknowledgement (applicant: acknowledgements -> Yes)
 (r"massachusetts applicants:? note that it is unlawful .{0,80}lie detector", ["I am in California and I agree"]),   # 10-08 Simpson Thacher: applicant lives in California; consent -> agree
 (r"^do you speak any other languages besides english", ["Yes","yes"]),   # applicant also speaks Tamil and Hindi
 (r"appropriate state insurance license", ["No","no"]),   # applicant holds no insurance licence
 (r"^what type of role are you seeking\??\*?$", ["Remote","Hybrid"]),   # 10-08 Baldwin remote role
 (r"best way to reach you", ["Email","E-mail"]),   # 10-08 Vistra
 (r"^currency( type)?\??\*?$", ["USD","US Dollar","United States Dollar"]),   # 10-08 Sony
 (r"^are you a (current )?resident of (?!(the )?(united states|u\.?s\.?a?\b|america|california))[a-z .]+\?\*?$", ["No","no"]),   # applicant lives in Santa Clara, California (10-08 Sony: Massachusetts / Maryland)
 (r"please select the statement applicable to you", ["I am not listed on a sanctions list"]),   # 10-08 Sony sanctions statement (US citizen, not sanctioned); matches only that option
 (r"what annual salary do you expect for this role", ["__PAY__250000-325000","250,000 - 300,000","$250,000 - $300,000","300,000 - 325,000","300,000 - 350,000","$300,000 - $350,000"]),   # 10-08 Live Nation bands; applicant $220K-$350K, $300K-$350K band first as elsewhere
 (r"have you ever been an employee or a contractor/contingent worker with", ["Not Applicable","No","no"]),   # 10-08 Elevance: never worked there
 (r"requires background checks of all new employees", ["I have read the above statement and wish to continue","I Acknowledge","I acknowledge","Acknowledge"]),   # 10-08 Western Union acknowledgement
 (r"how you would like to be contacted for scheduling interviews", ["Email","E-mail"]),   # 10-08 Western Union
 (r"may use artificial intelligence in the application screening.{0,500}opt out", ["I consent","I agree","Opt in","Opt-in","Accept","Agree","I acknowledge"]),   # applicant: consent to AI screening (10-08 DIRECTV)
 (r"please indicate if you worked here previously|have you (ever )?(worked|been employed) here (before|previously)", ["No","no"]),   # 10-08 DoubleVerify: never worked there
 (r"willing to (submit|provide) (documentation|documents|proof|transcripts?)", ["Yes","yes"]),
 (r"(state|federal|oig|sam) exclusion list|excluded from (participating in )?(a |any )?federal(ly funded)? health ?care program", ["No","no"]),
 (r"permit .{0,80}to process your (personal )?data .{0,140}(artificial intelligence|\bai\b)|(uses|use|using) artificial intelligence \(ai\) to (help )?(match|evaluate|screen|review|assess)|consent to .{0,60}(use|using) (of )?(ai|artificial intelligence) (tools )?(to|in) (evaluat|screen|review|assess|match)", ["Yes","I agree","I consent","I acknowledge","I understand","Accept","Agree","Opt in"]),   # consent to the EMPLOYER's AI screening (applicant: consent -> Yes); not the 'did you use AI' certification, which stays __ASK__
 (r"^\s*i understand\s*:|^\s*i (acknowledge|understand) (and agree )?(that )?:?\s*[•\-\*]|employment .{0,40}contingent on my providing", ["Yes","I understand","I agree","I acknowledge","Yes, I understand"]),   # a bundled at-will / I-9 / agreements acknowledgement (mentions non-solicitation, so it must outrank the restrictive-covenant disclosure rule)
 (r"hold all (necessary|required) (professional )?licen[sc]es", ["Yes","yes"]),   # an engineering role requires no professional licence: the applicant holds all that are necessary (none)
 (r"in which of the following locations do you live", ["United States","United States of America"]),
 (r"years of relevant work experience related to this position", ["4+ years","5+ years","More than 5 years","10+ years"]),   # 25+ years (Cisco bands top out at 4+)
 (r"appointed as a u\.?s\.? government official|employed by a u\.?s\.? government or foreign government entity", ["No","no"]),   # resume: never a government official or government employee
 (r"based out of the scout motors headquarters in charlotte", ["I do not live within 60 miles and CANNOT relocate within 3-6 months of my start date."]),   # Bay Area only (he relocates only for NYC/LA hybrid)
 (r"based out of the scout motors location in san ramon", ["I live within 60 miles of the San Ramon, CA location."]),   # Santa Clara -> San Ramon is about 40 miles
 (r"which scout motors location are you closest to", ["Fremont, CA"]),   # Santa Clara -> Fremont about 15 miles
 (r"do you have a (legal )?middle name", ["No","no"]),   # none (the 'middle name' text rule answers N/A)
 (r"(license|registration|certification).{0,80}currently under investigation", ["No","no"]),   # holds no professional license; nothing under investigation
 (r"at least \d+\+? years (of )?(directly )?managing (software )?engineers", ["Yes","yes"]),   # CTO with a 15+ team (2023-2026), directed 75+ engineers at Yahoo Finance
 (r"excluded from providing services or limited in participating|excluded from participat\w* in any federal health ?care program", ["No","no"]),   # OIG-exclusion question (as the 'excluded by the OIG' rule): never excluded
 (r"how would you like to receive communications\??$", ["Text Opt-Out","Email"]),   # email only (no SMS opt-in)
 (r"do you have the required education for this position", ["Yes","yes"]),   # B.E. Computer Science and Engineering
 (r"authori[sz]e .{0,40}to communicate with me via text|do not wish to receive text messages about this application", ["No","I do not want to be contacted by text message."]),   # email only, as for Nuveen (no SMS opt-in)
 (r"base pay expectation for this position", ["$220,000 - $240,000","$200,000 - $220,000","__PAY__250000-325000"]),   # inside both stated ranges ($220-350K leadership, $200-300K IC)
 (r"minimum acceptable base salary", ["$175,000 +","$175,000+","$175,000 and above","__PAY__250000-325000"]),   # floor is $200K: the top band
 (r"what is your base salary requirement", ["$191,000 - $200,000","$201,000 - $210,000","__PAY__250000-325000"]),   # IC floor $200K (AudioEye bands)
 (r"if you worked for nationwide, was it as", ["N/A","Not applicable","I have not worked for Nationwide","None of the above"]),   # never worked there
 (r"which (us )?state or province do you (currently )?live in|which state do you (currently )?(live|reside) in", ["(US) California","California","CA"]),   # Santa Clara, CA
 (r"meet the minimum (education|qualifications?)( and (years of )?experience)? required", ["Yes","yes"]),   # B.E. Computer Science + 25 years (Chamberlain Staff Engineer)
 (r"meet the minimum (education|qualifications?) ?(and|&) ?(years of )?experience requirements? (listed|stated|outlined|described|specified|in)", ["Yes","yes"]),   # B.E. Computer Science + 25 years, 10+ years managing teams (Aqua Finance Director SWE 2026-11-02)
 (r"confirm your current work authori[sz]ation status", ["Yes, I am authorized to work in the country in which this job is listed","Yes, I am authorized","Yes"]),   # DT: US citizen, no sponsorship
 (r"hands-on experience running ai or machine learning( \(ml\))? workloads in production", ["I have run model serving or inference workloads in production."]),   # resume: Yahoo Finance LLM inference / TFX models in production (agent runtimes in production not claimed)
 (r"experience with ai agent development frameworks or agent runtime platforms", ["I have built prototypes."]),   # resume: native agent loop + LangGraph/CrewAI/AutoGen evaluation; production agents not claimed
 (r"^(?!\s*if (yes|so)\b).{0,140}\bdisciplinary (hearing|proceeding|action)s?(\(s\))?.{0,220}\b(professional|licen[cs]es?|licensure|certifications?)\b", ["No","no"]),   # 2026-12-31 Guidehouse: hearings about a professional license (CPA, JD, RN): the applicant holds none
 (r"pending or completed disciplinary action|disciplinary action against you|subject to any internal investigation|ongoing employee relations( \[er\])? review", ["No","no"]),   # same compliance default as the rule below (Pearson, Nuveen)
 (r"willing to disclose .{0,80}political contributions|sec rule 206\(4\)-5", ["Yes","yes"]),   # Nuveen: willing to disclose post-offer as the SEC pay-to-play rule requires
 (r"internet speed of at least \d+\s*mbps", ["Yes","yes"]),   # Ensemble: home office broadband (as the 'minimum Mbps' rule below)
 (r"^i will be living and/or working in (?!.*california)", ["No","no"]),   # Ensemble: TN/MT statement; the applicant lives and works in Santa Clara, CA
 (r"pending investigations? or disciplinary|disciplinary actions? .{0,60}(licen[sc]es?|registrations?|certifications?|credentials)", ["No","no"]),
 (r"(currently )?enrolled in (a |an |our )?.{0,40}(medicare|medicaid|health|insurance) plan|are you (a |an )?(current )?(member|customer|patient) of", ["No","no"]),   # not a member / enrollee of the employer's plans
 (r"(minimum|dedicated|reliable) .{0,40}\b\d+\s*mbps|internet (speed|connection) .{0,60}(comply|meet|have|minimum)|high[- ]speed internet", ["Yes","yes"]),   # home office with reliable broadband
 (r"(hands-on|production) experience .{0,60}\b(fhir|hl7)\b|\b(fhir|hl7)\b.{0,80}(experience|production)|healthcare (data|interoperability|experience)", ["Production experience with both FHIR and HL7","Yes","yes"]),   # the applicant: "I have worked on Healthcare FHIR/HL7" (2026-10-08)
 (r"confirm your ability to work (in|from) the office|ability to work in the office location associated with|(hybrid work model|hybrid schedule) of (two|three|2|3) days in the office", ["Yes","yes","I confirm","Confirmed"]),   # roles are pre-filtered to SF Bay (any mode) and NY hybrid, which the applicant accepts
 (r"have you (already )?(completed|taken|done) (the|a|our) .{0,40}(survey|assessment|questionnaire|test)\b", ["No","no"]),   # a company's own pre-hire survey: not taken yet
 (r"are you (currently )?(located |based |living )?in the (sf |san francisco )?bay area|do you (currently )?(live|reside) in the (sf |san francisco )?bay area|currently in the bay area", ["Yes","yes"]),   # the applicant lives in Santa Clara
 (r"(consider you for|be considered for|use (the|your) information .{0,60}for) (other|additional|future|different) (positions|roles|opportunities|openings)|allow .{0,40} to (use|retain|keep) (the|your) (information|application|data) .{0,80}(other|future) (positions|roles|opportunities)", ["Yes","yes","I agree"]),   # being considered for other roles at the same company
 (r"you answered .{0,3}yes.{0,3} to the previous question.{0,120}(most accurately fits|best describes|applies to) your (situation|status)", ["I am authorized to work permanently in the country","I am authorized to work permanently","authorized to work permanently","I am a U.S. citizen","U.S. Citizen","US Citizen"]),   # work-authorization follow-up: a US citizen (other options never match)
 (r"authori[sz](ation|ed) to work in (more than one|multiple|other|additional) countr|work authori[sz]ation (in|for) (more than one|multiple) countr", ["No","no"]),   # the applicant's listed countries are the United States only
 (r"^if you are (a|an) (current |former )?.{0,40}\b(employee|team member|contractor)\b", ["N/A","Not applicable","Not Applicable","I am not an employee","I am not a current employee","No","no"]),   # a question for the company's own staff: the applicant is not one
 (r"registered (as an employer|to (employ|do business)) in|(which|what) state (will|would|do) you (work|live|reside|be (working|located))|state (where|in which|from which) you (will|would|plan to) (work|reside|live)|select the state (you|where)", ["California","CA","California (CA)"]),   # the applicant lives and works in Santa Clara, California
 (r"^(?!.*\b(certify|attest|i did not|i have not|i didn.t|was not|were not|without|no ai)\b)(?!.*are you an ai\b).*\b(llms?|ai|artificial intelligence|automated tools?)( assistance| generation| tools?)?\b.{0,60}\b(is|are|was|were) (being )?used (to|in|for) (complete|completing|fill|filling|prepare|preparing|write|writing) (out )?(this|the|your) (application|form)", ["Yes","yes"]),   # 2026-11-17 Stack AV: "If LLM assistance or automated tool generation is being used to complete this application form, please select 'Yes'" - the applicant's standing AI-use answer (2026-10-07)
 (r"^(?!.*\b(certify|attest|i did not|i have not|i didn.t|was not|were not|without|no ai)\b)(?!.*are you an ai\b).*((was|is|has) (this|the|your) application (been )?(prepared|submitted|completed|written|generated|filled|drafted)|(prepared|submitted|completed|written|generated|filled( out)?|drafted) (in whole or in part |wholly or partially |partly |partially )?(by|with|using) (an? )?(ai|artificial intelligence|generative ai|llm)|(did|have) you use(d)? (any )?(ai|artificial intelligence|generative ai|llms?|an? ai (tool|system|assistant|agent))( tools?| assistants?)? (to|in|for|when|while|during) [^?.]{0,40}\b(application|this form|the form|your answers|your responses|cover letter)|used? (ai|artificial intelligence) (to|in|for) (this|the|your|my) application|(ai|artificial intelligence) (was|were) used (to|in|for))", ["Yes","yes","Yes, I used AI","Yes, AI was used"]),   # the applicant used AI to prepare and submit the applicant's applications (the applicant's answer, 2026-10-07)
 (r"^do you have (deep |hands-on |professional )?(experience|expertise|knowledge) (with|in|of) (llm|agent)[^?]{0,60}(evals?|rag\b|embeddings?|vector)|^do you have (deep )?(experience|expertise|knowledge) (with|in|of) observability \((opentelemetry|prometheus)|^do you have (deep )?(experience|expertise|knowledge) (with|in|of) event.driven systems,? (and )?streaming", ["Yes","yes"]),   # resume: Hyperion AI agents/evals, Yahoo RAG with Pinecone/RedisVector; OpenTelemetry/Prometheus; Kafka event streaming
 (r"(able|willing|open) to (work|come in|commute)\b.{0,60}\b(\d|one|two|three|four)\s*(days?|times?)\s*(a|per|/|each)\s*week.{0,80}(san francisco|\\bsf\\b|bay area|palo alto|mountain view|sunnyvale|san jose|santa clara|menlo park|redwood city|south bay|oakland|san mateo|cupertino|foster city|burlingame|emeryville)|(\d|one|two|three|four)\s*days?\s*(a|per|/)\s*week.{0,60}(in|from|at) (our|the) .{0,40}(san francisco|\\bsf\\b|bay area|palo alto|mountain view|sunnyvale|san jose|santa clara|menlo park|redwood city|south bay|oakland|san mateo|cupertino|foster city|burlingame|emeryville)", ["Yes","yes"]),   # lives in Santa Clara: Bay Area office days are fine (a Bay Area office must be named)
 (r"preferred (communication|contact) (channel|method)|preferred (method|way|mode|means) of (contact|communication)|how (would|do) you (prefer|like) (to be|us to) (contact|reach)", ["Email","E-mail","Email address","Via email"]),   # email (SMS / WhatsApp never chosen)
 (r"^(?!.*\b(yahoo|jp ?morgan|chase|morgan stanley|bloomberg|cadence|ankr|bank of america|merrill|barclays|mantara|hold brothers|compunnel|motocho|hyperion|goldman|tradeweb|municipal credit|bea systems)\b).*\b(?:have|did) you (?:ever )?(?:previously )?(?:work|worked|been employed|been engaged|served|interned|contracted) (?:with|for|at|in|by) (?!(?:an?|any|other|another|one|multiple|several|different|various|early|small|large|high|remote|distributed|cross|clients?|customers?|startups?|teams?|companies|organi[sz]ations|people|the (?:government|military|federal|public))\b).{1,60}?\bas (?:an? )?(?:current |former |regular |permanent |temporary |independent )?(?:full[- ]?time|part[- ]?time|employee|contractor|consultant|vendor|intern\b|agency|contingent|freelance)", ["No","no","Never","Not applicable","N/A"]),   # 2027-01-02: "Have you ever worked with <employer> as a full-time / part-time employee, intern, vendor ...?" got the experience rule's Yes
 (r"^(?!.*\b(yahoo|jp ?morgan|chase|morgan stanley|bloomberg|cadence|ankr|bank of america|merrill|barclays|mantara|hold brothers|compunnel|motocho|hyperion)\b).*have you (ever )?(previously )?(worked|been employed) (with|for|at|by) .{1,60}\b(affiliates?|subsidiar(y|ies)|parent compan(y|ies)|sister compan(y|ies)|family of companies)\b", ["No","no"]),   # former-employer question (R1 RCM): never worked for the hiring company or its affiliates; must precede the 'have you worked with <tech>' Yes rule
 (r"^(?!.*\b(yahoo|jp ?morgan|chase|morgan stanley|bloomberg|cadence|ankr|bank of america|merrill|barclays|mantara|hold brothers|compunnel|motocho|hyperion)\b).*have you (ever )?(previously )?(worked|been employed) (with|for|at|by) (us|our (company|firm|organi[sz]ation|team)|this (company|firm|organi[sz]ation))\b", ["No","no"]),   # 'Have you worked with us before?' (Hamilton Lane): never worked for the hiring company; the 'worked with <tech>' Yes rule answered it Yes
 (r"agree (not to|to not) use (artificial intelligence|\bai\b|generative ai)|agree (not to|to not) (utilize|leverage|employ) (any )?(artificial intelligence|\bai\b|generative ai|ai tools).{0,60}(interviews?|assessments?)|not (to )?use (artificial intelligence|\bai\b|generative ai|ai tools) (during|in|for) (your |the |any )?(interviews?|assessments?|skills? test)|complete all interviews( and assessments)? through my own independent work", ["Yes","I agree","Agree","I understand","I acknowledge","I Acknowledge","Acknowledge","Acknowledged"]),   # 10-15 CrowdStrike interview pledge (no generative AI in interviews unless permitted): the applicant's standing Yes; 2026-10-26 Expedia: "agree not to utilize any AI tools during the assessment and/or interview process" (the label also mentions accommodation)   # 10-09 applicant: "yes -> I agree not to use AI on job interviews" (Dimensional; it mentions accommodation, so it must precede the accommodation No rule)
 (r"confirm the (us |u\.s\. )?state (where|in which) you (will|would) (be )?(work|based|reside)|(us |u\.s\. )?state where you (will|would) (be )?(working|work|based)", ["Remote - California","California","CA","Remote - CA"]),   # 10-09 applicant: Santa Clara is the applicant's work location (willing to travel to Austin or anywhere)
 (r"office (hub|location)s? (are you |is )?closest|closest (office|hub)|which (office|hub) are you (closest|nearest)", ["San Francisco (HQ)","San Francisco","San Francisco Bay Area","SF Bay Area","Bay Area","San Jose","Palo Alto","Mountain View"]),   # 10-09 Tubi: Santa Clara is closest to the SF office
 (r"hiredscore|opt out of ai-assisted review|ai-assisted review", ["I consent to AI-assisted review","I consent","Yes, I consent","I agree","I accept","Opt in","Yes","I acknowledge"]),   # 10-09 Prologis: applicant consents to employer AI screening (never opt out)
 (r"harness the power of artificial intelligence|consent to the use of ai on this (job )?application|we analy[sz]e your application for relevant skills|ai-powered talent matching", ["Yes, I consent to the use of AI on this job application","Yes, I consent","Yes"]),   # 10-09 JLL: applicant consents to employer AI screening
 (r"keep you in mind for future roles|may we contact you about (relevant )?(future )?job opportunities|contact(ed)? about future (job )?opportunities", ["Yes, I consent to being contacted about future job opportunities","Yes"]),   # 10-09 JLL: yes to future-role contact
 (r"are you a (licensed )?health ?care provider|\bhealth ?care provider ?\(hcp\)", ["No","no"]),   # 10-09 Exelixis: the applicant is not a licensed health care provider (healthcare-tech experience is a different question)
 (r"considered a competitor to your (most recent|current|previous|former) employer|is .{2,40} a competitor of your (most recent|current) employer", ["No","no"]),   # no non-compete / competitor conflict (applicant's standing answer)
 (r"how long have you (worked|been working|been) in (an |the |a )?(industry )?role relevant|how (long|many years) have you (worked|been) in (the|this|a relevant|an) industry", ["10+ years","10+","More than 10 years","10 or more years","More than 10","15+ years","20+ years"]),   # 25+ years (Swift Solar 10-10)
 (r"how did you (become|get) proficient in (the|these|those|your) (programming )?languages|how (did|have) you (learned|learnt|developed|acquired) (the|these|your) (programming )?(languages|skills)", ["Formal education","Work Experience","Self-study","Personal Projects","Work experience","Self study","On the job"]),   # multi-select: every option that applies (Cedar 10-09)
 (r"authorized to work in the country (outlined|listed|specified|indicated) for this (job|role|position)", ["I am authorized to work for any employer in the country outlined in this role","authorized to work for any employer","I am authorized","Yes"]),
 (r"which area of software development do you speciali[sz]e in|what is your (primary )?(area of )?speciali[sz]ation", ["Back-End","Backend","Full Stack","Full-Stack"]),   # data & integrations / platform roles: backend first
 (r"retain my (data|information|application) for future (opportunities|roles|positions)|allow .{2,40} to retain my (data|information)", ["I agree","Yes","I consent","I acknowledge"]),
 (r"real[- ]time assessment|live environment.{0,5} check|360[- ]degree view of (my|your) (immediate )?workspace", ["I agree","Yes","I acknowledge"]),   # 10-09 TrueAccord interview-integrity acknowledgement (consent -> yes)
 (r"consequences of misrepresentation|fraudulent identification", ["I understand","I agree","I acknowledge","Yes"]),   # 10-09 TrueAccord acknowledgement
 (r"(currently )?(under|on) (an )?opt status|\bopt status\b|on (f-?1 )?opt\b|\bf-?1 (visa )?status|applying for (opt|stem opt|cpt)|\bstem opt\b|\bcpt\b", ["No","no"]),   # not on F-1 OPT: authorized to work without sponsorship (Press Ganey)
 (r"signed any (documents?|agreements?).{0,80}(prohibit|prevent|restrict).{0,60}(employ|work)|(non-?compete|non-?solicit|restrictive covenant).{0,80}(prohibit|prevent|restrict|preclude)", ["No","no"]),   # no agreement bars employment (same as the restrictive-covenants rule)
 (r"(are|were) you (an? )?((current|former|previous|past)( or (former|previous|past))? )?employee (of|at|with)\b|employee of .{0,80}\((currently|current) or (previously|former)\)|\(currently or previously\)", ["No","no"]),   # not a current or former employee of the hiring company or its affiliates (Lyra / Bend)
 (r"(are you |^)(currently |presently )?(a )?(current |former |previous |ex-)?(contractor|consultant|contingent worker|temp(orary)? (worker|employee)|intern|vendor)( employee)? (at|with|for|of)\b|current contractor|are you a (current|former) [A-Za-z0-9&.' -]{1,40} (contractor|contingent worker|consultant|temp)\??$", ["No","no"]),   # not a contractor / contingent worker at any employer's site (Thomson Reuters)
 (r"hands-on experience integrating (blockchain|web3)|experience (integrating|with) (blockchain|web3) functionality|(blockchain|web3|on-chain|smart contract).{0,80}(most accurately|best describes|reflects)|(most accurately|best describes|reflects).{0,80}(blockchain|web3|on-chain|smart contract)", ["I have shipped production features","shipped production features","production","mainnet"]),   # digital-asset / smart-contract systems in production (TEXT rule: Hyperion AI digital-asset systems in Rust; CHOICE rule: solidity/smart contracts hands-on)
 (r"react native|experience with react\b.{0,40}native", ["React (web) but never React Native","using React (web) but never","React (web)","React"]),   # React web on the applicant's stack; never shipped React Native
 (r"^are you a referral\b|^were you referred\b|^referral\?$|^(is this|are you) an? (employee )?referral", ["No","no"]),   # not referred (Fieldwire)
 (r"(professional )?(working )?experience (coding|programming|developing|writing (code|software)) in (python|go\b|golang|rust|c\+\+|c#|java\b|typescript|javascript|sql)", ["Yes","yes"]),   # languages on the applicant's stack (TEXT rule: Python, Go, Rust, C++, C#/.NET, Java)
 (r"database administrat(or|ion)( experience)?|experience (as a |with )?(dba|database administrat\w+)", ["Yes","yes"]),   # ran Postgres/MySQL at scale in production (CHOICE rule 'personally built with or operated in production')
 (r"experience (using|with) ai[- ]assisted (development |dev |coding )?tools|github copilot|\bcursor\b|ai[- ]assisted (coding|development|dev)|ai (coding|development|dev|pair[- ]?programming) tools|use ai[- ]assisted (development|coding) tools", ["Yes","yes"]),   # applicant uses agentic engineering / AI dev tools daily (CTO building AI)
 (r"would you like to receive (mobile )?text|(text message|sms|mobile text).{0,40}(opt-?in|opt-?out|updates|consent|recruiting)|opt-?in below", ["Opt-Out from receiving text messages from Walmart","Opt-Out from receiving text messages","Opt-Out","Opt Out","Decline","No","Do not opt-in"]),   # applicant declines SMS/text recruiting messages
 (r"(select|what is) your age category|^age category|please select your age", ["18 years of age and Over","18 years or older","18 and over","18 or older","Over 18","18+","Yes"]),   # applicant is over 18 (age-eligibility, not a demographic band)
 (r"associate status\s*/?\s*affiliation|(walmart )?associate status|associate affiliation|employee status\s*/?\s*affiliation", ["Have never been an employee of Walmart Inc or any of its subsidiaries","Have never been an employee","Never been an employee","Have never been","I have never","None of the above","No"]),   # never worked at Walmart
 (r"(already )?left active duty|leave active duty|active duty.{0,30}(near future|recently|soon)", ["Not Applicable","Do Not Wish to Provide","No","N/A"]),   # applicant is not and was not a service member
 (r"experience (in|within|with|working in) (the )?(staffing|recruit(ing|ment)|recruitment|staffing[ /]recruit\w*|agency) (industry|sector|space|field|business)|worked (in|within) (the )?(staffing|recruit\w*) (industry|sector|field)|(staffing|recruit\w*) (industry|sector) experience", ["No","no","No, I do not","I do not have"]),   # applicant has no staffing/recruitment-industry experience (fintech/AI background); honest No
 (r"how soon (could|can|would|will|are) you .{0,30}(join|start|begin|available)|how soon (could|can|would) you (join|start)|how soon .{0,20}available to start|when (can|could|are) you (available|able) to start|availability to start|earliest (start|available) date|notice period", ["Immediately","Immediate","As soon as possible","ASAP","Right away","Within the next 30 days","Within 30 days","2 weeks","Two weeks"]),   # applicant gives ~2 weeks' notice (current CTO)
 (r"privacy notice|privacy (policy|statement) (to|for) (applicants|candidates)", ["Acknowledged","I acknowledge","Acknowledge","Yes","I agree","I have read","I consent","Consent","Confirmed","Confirm"]),
 (r"talent community|(receive|get) (information|communications|updates|emails) about (future |other )?(job )?(opportunities|positions|openings|roles)", ["Yes, I would like to receive communications","Yes","yes","I agree","I consent","Consent"]),   # same answer as the future-positions question elsewhere
 (r"citizen or (a )?permanent resident of (one of )?(these|the following|any of the following) (nations|countries|regions)|(citizen|national|resident) of (cuba|iran|north korea|syria).{0,80}\?", ["Does Not Apply","Does not apply","None of the above","None of these","None","No","Not applicable","N/A"]),   # US citizen; export-control country list
 (r"how familiar are you with (distributed systems|asynchronous|microservices|event[- ]driven|test automation|automated testing|cloud|kubernetes|kafka|system design|ci/cd|observability)", ["I have used it in production systems","Used it in production","Production","Expert","Very familiar","I have led complex"]),   # resume: JPMorgan, Yahoo Finance, Hyperion AI (all in production)
 (r"involvement (with|in) architecture (discussions|decisions)|best describes your (involvement|experience) (with|in) architecture", ["I have led complex architecture decisions","I have led architecture discussions","Led"]),   # Chief Architect, Yahoo Finance; CTO, Hyperion AI
 (r"which work arrangement|work arrangement (are you|you('re| are)) (looking for|seeking|interested in)|preferred work (arrangement|model|setup|location type)|what (type of )?work (arrangement|model|setup) (are you|do you|would you)", ["Fully remote","Remote","Remote (US)","Hybrid"]),   # applicant (2026-10-01): remote, or Bay Area / NYC hybrid; never 5 days in person
 (r"(experience|background) (building|with|in) (ai|llm|ai/llm|ai or llm)[^?]{0,60}(production|systems)|what best describes your experience (building|with) (ai|llm)", ["I have built and shipped","built and shipped","I have built","Production"]),   # Hyperion AI: agentic platform built end to end and shipped
 (r"level of ownership.{0,60}(0\s*(→|->|to)\s*1|zero to one|ambiguous)|ownership .{0,30}0\s*(→|->|to)\s*1", ["I’ve led or been a primary driver","I've led or been a primary driver","I have led","Led"]),   # CTO and co-founder of Hyperion AI, co-founder of Motocho
 (r"personally participate in (each|every|all|any) interview|will not use another person to interview|interview on my behalf|not use ai tools .{0,120}(during|in) (any|the|my|each) interview", ["Yes, I agree","I agree","Yes","yes","Agree"]),   # interview-integrity pledge about the applicant's own future interviews (not the application); "criminal" in the fine print must not trip the No rule
 (r"engage with .{0,40}employees to negotiate|negotiate, influence and/or sign .{0,40}contracts", ["No","no"]),
 (r"employee of a government (office|agency|entity)|government (office|agency) .{0,40}oversight", ["No","no"]),
 (r"registered .{0,60}securities industry|securities industry .{0,40}registered|attempted to become .{0,30}registered|finra (registration|licen[cs]e)|series (7|24|63|65|66|79|99) (licen|registr|exam)", ["No","no"]),   # applicant: never registered (FINRA)
 (r"of legal age to work|legally permitted to work", ["Yes","yes"]),
 (r"\b(age|are you) (18|eighteen)( years)?( of age| old)? or (over|older)|\bat least (18|eighteen)( years)?( of age| old)?\??\s*$", ["Yes","yes"]),
 (r"do you meet the (preferred|basic|minimum|required) qualifications", ["Yes","yes"]),
 (r"(use|work on) the workday system", ["No, I do not use the Workday system","No, I do not","No"]),   # Hyperion AI does not run on Workday
 (r"(currently )?(live in|located in|based in) or (are you )?(able|willing) to relocate to the (location|city|area)", ["Yes","yes"]),   # queued roles are all in the applicant's locations (Bay Area / NYC hybrid / remote), and the applicant will relocate
 (r"(commit to|able to) (coming|come|commute|report) (into|in|to) the office|(come|coming) into the office as advertised", ["Yes","yes"]),   # in-office as advertised: queued roles are Bay Area (any mode) or NYC hybrid
 (r"i (attest|confirm|certify)\S* that i have no post-government|no post-government employment restrictions", ["Yes","yes","I attest","I confirm","I agree","Agree"]),   # an attestation of having no restrictions: Yes
 (r"(been )?an employee of a u\.?s\.? (federal|state|local)|federal, state,? or local government|government employment", ["No","no"]),
 (r"regarding future (positions|openings|opportunities)|future openings|communications about .{0,40}future", ["Yes, I would like to receive communications","Yes, I would like","Yes","Opt in","Opt-in"]),
 (r"^(?!.*\b(yahoo|jp ?morgan|chase|morgan stanley|bloomberg|cadence|ankr|bank of america|merrill|barclays|hyperion)\b).*(ever been issued|been issued|ever had) (a |an )?.{0,30}(employee id|email address|badge)", ["No","no"]),   # never worked at the company the applicant applies to
 (r"(25|10)% or more .{0,40}ownership interest|ownership interest in,? or plan to have such an ownership", ["No","no"]),   # applicant (2026-10-01): owns under 25% of any business
 (r"position of control with a for-profit|serve,? service,? or plan to serve in any position of control", ["No","no"]),   # applicant (2026-10-01): no position of control
 (r"disciplined by an administrative agency|subject of an administrative order", ["No","no"]),
 (r"fiduciary appointments?|executor, personal representative, administrator, guardian, trustee", ["No","no"]),
 (r"(position|role) on a political campaign|political campaign", ["No","no"]),
 (r"senior executive of a customer, potential customer or third[- ]party vendor .{0,20}refer you|did a senior executive .{0,80}refer you", ["No","no"]),
 (r"family relationship .{0,200}(close personal contact|employees, contingent resources|senior executive)", ["No","no"]),
 (r"(currently have,? or plan to have,? any employment or other work that you intend to continue|employment or other work .{0,40}continue if you accept)", ["No","no"]),
 (r"^(?!.*\b(yahoo|jp ?morgan|chase|morgan stanley|bloomberg|cadence|ankr|bank of america|merrill|barclays|mantara|hold brothers|compunnel|motocho|hyperion)\b).*\b(worked|been employed) (previously|before|ever|in the past) (as|for|at|with) .{0,40}\b(associate|employee|team member|staff member)", ["No","no"]),   # never worked for the company the applicant applies to (past employers exempt)
 (r"professional (state[- ]issued )?licen[cs]e in the (legal|banking|financial|insurance)|state[- ]issued licen[cs]e", ["No","no"]),   # no professional licenses (never FINRA-registered)
 (r"offer of employment .{0,120}contingent upon|contingent upon the outcome of a (consumer|background) (report|check)", ["I have read and acknowledged","I have read and acknowledge","I acknowledge","Acknowledged","Yes, I understand","Yes"]),
 (r"which state .{0,40}(reside|live) permanently|as of your .{0,30}start date,? which state", ["California","CA"]),
 (r"(posted|listed|stated|advertised) (base )?(salary|pay|compensation)( range)? .{0,30}align|align\w* with your (salary|compensation|pay) (requirements|expectations)", ["Yes","yes"]),
 (r"interested in (regular )?full[- ]time or part[- ]time|(full[- ]time|part[- ]time),? (contract|temporary)|type of employment (are you|you are) (interested|seeking|looking)", ["Regular Full-Time","Regular Full Time","Full-Time Regular","Full-Time","Full time","Regular","Permanent"]),
 (r"work (environment|model|arrangement)\(?s?\)? .{0,40}(open to|interested in|prefer)|which work (models?|arrangements?) .{0,30}open", ["100% Remote","Remote","Fully Remote","Hybrid (Combination of Office/Remote)","Hybrid"]),   # remote US anywhere; hybrid in the Bay Area / NYC
 (r"minimum (annual |base )*salary|salary desired|desired (minimum )?(annual )?salary \(in usd\)", ["300,000 to 350,000 USD","275,000 to 350,000 USD","300,000 - 350,000","$300,000 - $350,000","250,000 to 260,000 USD","250,000 to 275,000 USD","250,000 - 260,000","250,000-260,000","$250,000 - $260,000","$250,000+","250,000+ USD","250,000+","240,000 to 250,000 USD","Over $250,000","More than $250,000","220,000 to 240,000 USD","220,000 to 250,000 USD","$220,000 - $250,000","220,000 - 250,000","$220,000+","220,000+","$225,000","$220,000","200,000 to 250,000 USD","$200,000 - $250,000","200,000 - 250,000","__PAY__250000-325000"]),
 (r"area of emphasis .{0,40}(best )?match", ["Datastore Systems Profile","Systems","Architecture","Platform"]),   # Beacon: leads design across the platform
 (r"are you a referral of (a |an )?(current |existing |potential )?(senior commercial person|scp\b|government official|senior government|merchant|third party|client|customer)", ["No","no"]),   # not referred by anyone
 (r"(engaged|involved|participat\w*) in any (outside|additional|other) (employment|activit|business)|outside (employment|activit\w*|business\w*) .{0,60}(continue|maintain|keep) .{0,30}(if|once|after) (you are )?hired", ["No","no"]),   # consistent with the outside-activities text answer ("None")
 (r"provide verification of (your )?identity|verify your identity (upon|at) hire", ["Yes","yes"]),
 (r"(member of|serving in|in) the (u\.?s\.? )?(national guard|reserves?)\b|national guard or reserves?", ["No","no"]),
 (r"automated tools such as ai .{0,240}opt-?out|prefer not to have your application processed by (these|automated|ai)", ["Opt-in","Opt in","I do not wish to opt out","I do not want to opt out","Do not opt out","No, I do not want to opt out","I consent","I agree","Accept"]),   # the employer's AI screening of applications: not opting out (never Yes/No, which would be ambiguous)
 (r"^work eligibility:?\s*\*?$|^citizenship status:?\s*\*?$", ["I am 18 years old or older","I am 18 years or older","U.S. Citizen","US Citizen","United States Citizen","Citizen of the United States","U.S. Citizen or National","U.S. citizen or national","Citizen"]),
 (r"\bi-?140\b", ["No","no"]),
 (r"what state\(?s?\)? (are you|can you|do you|would you) (be )?(able to |legally )?(work|live|reside)", ["California","CA"]),
 (r"^(?!.*\b(aligned?|within|in line|comfortable|okay|ok|acceptable|fits?)\b).*((realistic|expected|desired|target) (base )?(gross )?(annual )?(salary|compensation|base pay) (expectation|range|requirement)?|salary expectations?\b)", ["__PAY__250000-325000","$300,000 - $350,000","$300,000-$350,000","$300,000+","$300K+","$275,000 - $350,000","$300,000 or more","Over $300,000","$250,000+","$250,000 +","$250,000 and above","$250,000 or more","$250,000 or higher","250,000+","$250K+","More than $250,000","Over $250,000","Above $250,000","$250,000 - $299,999","$250,000-$299,999","$250,000 - $300,000","$250,001","$250k - $300k","$250k-$300k","$240,000 - $260,000","$240,000-$260,000","$260,000 +","$260,000+","$250,000 - $260,000","$225,000+","$200,000+","$200,000 or more","Over $200,000","More than $200,000","Above $200,000","$220,000+","$220,000 - $250,000","$220,000-$250,000","$220,000 - $240,000","$200,000 - $250,000","$200,000-$250,000","$200,000 - $240,000","$200,000 - $220,000","$210,000","$220,000","$225,000","$200,000 - $300,000","$200K+","$200k - $250k","$200k-$250k"]),
 (r"how (should|would you like|do you prefer|can) (we|us to) (communicate|contact|reach) (with )?you|preferred (method|mode|channel) of (communication|contact)", ["Email","E-mail","Phone Call","Phone"]),
 (r"are you (currently )?in the (reserves|national guard)", ["No","no"]),
 (r"if this role or future roles require relocation", ["I am willing to relocate and will self relocate","I am willing to relocate","Yes"]),
 (r"work authori[sz]ation (is )?based on .{0,80}(spouse|h-?1b|h-?4|l-?2|dependent)", ["No","no"]),   # US citizen
 (r"did you answer .no. to question 1 and/or .yes. to question", ["No","no"]),
 (r"live in or (are )?able to relocate to the location (this|the) job", ["Yes","yes"]),
 (r"interviewed (for .{0,40})?(at|with) .{0,40}within the (last|past) \d+ months", ["No","no"]),
 (r"select if you were a previous .{0,30}employee", ["I have never been employed","Never employed","No","I was never employed"]),
 (r"i confirm that my answers .{0,80}(complete|accurate|true)", ["Yes","yes","I confirm","I agree"]),
 (r"tangible factors .{0,60}(important|matter)|(factors|things) (are|matter) most (important )?to you when considering", ["Compensation","Leadership","Career Growth","Culture","Company Outlook","Remote Work"]),   # multi-select (Motive)
 (r"willing to provide (the )?information .{0,120}export|provide information necessary to comply with .{0,40}export", ["Yes","yes"]),   # US citizen: willing to provide export-control information
 (r"when would you be available to relocate|available to relocate to the (san francisco )?bay area|relocate to the (san francisco )?bay area,? when", ["I already live in the Bay Area","Already in the Bay Area","Already local","N/A","Immediately","Now",time.strftime("%B %Y", time.localtime(time.time()+14*86400)),time.strftime("%B %Y", time.localtime(time.time()+45*86400))]),   # the applicant already lives in Santa Clara (Bay Area)
 (r"security principle .{0,60}(ai agent|agents?|external tools)|most important when giving an ai agent access", ["Least privilege","Principle of least privilege"]),   # technical quiz: least privilege
 (r"which .{0,40}office (location/?s?|locations?) (are you|would you be) (open|willing|able)|office locations? .{0,20}(open to|willing to) work(ing)? (out of|from|in)", ["San Francisco","San Francisco, CA","SF Bay Area","Bay Area","Palo Alto","Mountain View","Sunnyvale","San Jose","Santa Clara","Menlo Park","Oakland","New York","New York, NY","NYC","Remote","Neither","None of the above","None"]),   # Bay Area or NYC offices only; otherwise remote / neither
 (r"personally worked hands-on with in the last|worked hands-on with in the last \d+ years", ["AWS multi-account","Terraform or equivalent IaC","Kubernetes","Self-managed CI/CD","Ruby or Python backend","Relational databases at scale (RDS or similar)"]),   # the applicant's stack (AWS, Terraform, Kubernetes, CI/CD, Python, Postgres)
 (r"^which do you have experience with\?\s*select all that apply", ["Internal or external audit controls","Vendor negotiation and budget ownership","Healthcare or benefits","Backend systems powering mobile or consumer apps"]),   # regulated-bank audits, CTO budget, healthcare (applicant), Yahoo Finance consumer backends
 (r"willing to work (in|from|at) (our|the) (new york|nyc|ny) office|work (in|from) (our|the) (new york|nyc) office", ["Yes","yes","Hybrid","Remote"]),   # NYC roles are queued only when hybrid or remote; applicant accepts NYC hybrid and travel
 (r"with or without (a |any )?(reasonable )?accommodations?|able to (perform|meet|participate|complete|fulfill).{0,120}(requirements|functions|duties|tasks|responsibilities)|^(?!.*\b(require|need|request)\w*\b.{0,60}accommodat).*\b(can|could|are|will) you (be able to )?perform\b.{0,120}\b(functions|duties|tasks|responsibilities)\b", ["Yes","yes"]),   # can do the job / attend onsite; never the "do you need an accommodation" No
 (r"hands-on (management|manager|leadership|engineering manager|people manager)( role)?|player[- ]coach", ["Yes","yes"]),   # applicant is a hands-on leader
 (r"export[- ]controlled information|for export[- ]control purposes", ["I am a US Person and can provide a valid, unexpired US Passport or US birth certificate or certificate of naturalization upon request.","I am a US Person and can provide a valid, unexpired US Passport","I am a U.S. citizen","U.S. Citizen","US Citizen","Yes"]),   # US citizen
 (r"(eligible|able) (to|for) (receive|obtain|hold|get)?\s*(a |an )?public trust|public trust (clearance|eligib|position)", ["Yes","yes"]),   # US citizen; Public Trust is a background investigation
 (r"^(?!.*\b(yahoo|jp ?morgan|chase|morgan stanley|bloomberg|cadence|ankr|bank of america|merrill|barclays|mantara|hold brothers|compunnel|motocho|hyperion)\b).*(do you currently,? or have you (ever )?previously (worked|been employed)|have you (ever )?(previously )?been employed,? (or otherwise engaged,? )?(by|at|with) (?!(a|an|any) )|(currently|previously) (work|worked|employed) (for|at|by) (?!(a|an|any) )|did you (ever )?previously work (for|at) (an? )?[\w&.' -]{2,40} (company|companies|affiliate|subsidiary|entity))", ["No","no","I have not previously been employed","I have not been employed","I have never worked","I have not worked","have not worked","have not been","Never worked","Never","None of the above","Not applicable","N/A"]),   # never worked for any company the applicant applies to
 (r"difference between a pod and a container", ["A Pod is a logical grouping of one or more Containers with some shared resources."]),   # technical quiz: correct answer
 (r"load balance .{0,60}(url|path)|(url|path)[- ]based routing", ["Application Load Balancer (ALB)","Application Load Balancer","ALB"]),   # technical quiz: ALB routes on URL path (layer 7)
 (r"(three|3) (core )?pillars of observability", ["Metrics, Logs, and Traces","Metrics, Logs and Traces","Logs, Metrics, and Traces","Logs, Metrics and Traces"]),   # technical quiz
 (r"\bcamunda\b|business process management|\bbpmn?\b", ["No","no"]),   # not in the applicant's experience (the follow-up "if yes, describe" gets N/A)
 (r"did (a|an|any) (current|former)? ?[a-z'-]{0,30} refer you|has (a|an|any) [a-z' -]{0,30} referred you", ["No","no"]),   # not referred
 (r"^(?!.*(united st|\bu\.?s\.?a?\b|\bamerica)).*(authori[sz]ed|eligible|permitted|entitled|(legal )?right) to (live and )?work in (the )?(germany|deutschland|u\.?k\.?\b|united kingdom|england|britain|scotland|ireland|canada|india|israel|netherlands|france|spain|poland|portugal|singapore|australia|new zealand|japan|korea|china|hong kong|taiwan|brazil|mexico|argentina|colombia|switzerland|sweden|norway|denmark|finland|austria|belgium|italy|czechia|czech republic|romania|ukraine|eu\b|european union|europe|emea|uae|united arab emirates|dubai|saudi arabia|south africa|philippines|vietnam|indonesia|malaysia|thailand)", ["No","no","No, I am not authorized","No, I would need a work permit","No, I would require sponsorship"]),   # US citizen only: never claim non-US work rights
 (r"^(?!.*(united st|\bu\.?s\.?a?\b|\bamerica)).*relocat\w* to (the )?(germany|deutschland|u\.?k\.?\b|united kingdom|england|britain|scotland|ireland|canada|india|israel|netherlands|france|spain|poland|portugal|singapore|australia|new zealand|japan|korea|china|hong kong|taiwan|brazil|mexico|argentina|colombia|switzerland|sweden|norway|denmark|finland|austria|belgium|italy|czechia|czech republic|romania|ukraine|eu\b|european union|europe|emea|uae|united arab emirates|dubai|saudi arabia|south africa|philippines|vietnam|indonesia|malaysia|thailand)", ["No","no"]),   # not relocating abroad
 (r"^(?!.*(united st|\bu\.?s\.?a?\b|\bamerica)).*(require|need)\w* (a )?(visa|work permit|employment|immigration)?\s*(sponsorship|permit|visa)\b.{0,50}\b(in|for|to work in) (the )?(germany|deutschland|u\.?k\.?\b|united kingdom|england|britain|scotland|ireland|canada|india|israel|netherlands|france|spain|poland|portugal|singapore|australia|new zealand|japan|korea|china|hong kong|taiwan|brazil|mexico|argentina|colombia|switzerland|sweden|norway|denmark|finland|austria|belgium|italy|czechia|czech republic|romania|ukraine|eu\b|european union|europe|emea|uae|united arab emirates|dubai|saudi arabia|south africa|philippines|vietnam|indonesia|malaysia|thailand)", ["Yes","yes"]),   # the applicant would need a permit outside the US
 (r"strong in python|python,? with (solid|strong) java", ["Yes"]),   # Python is core; Java at JPMorgan/Yahoo (on the applicant's resume)
 (r"(enterprise architecture|governance[- ]heavy)( or [a-z -]{0,30})? roles,? rather than hands-on", ["No"]),   # recent career is hands-on (CTO & Principal Architect at Hyperion AI, building the data/AI platform)
 (r"people-leadership responsibilities|people leadership (responsibilities|experience)", ["Managing engineering teams","Hiring engineers","Performance management","Mentoring engineers","Conducting performance reviews","Developing career plans","Managing team workload/priorities","Coaching technical skills"]),
 (r"types of automated testing|automated testing have you", ["Unit testing","Integration testing","API testing","Regression testing","System testing","Performance/load testing","Automated UI testing"]),
 (r"which azure services", ["Azure Functions","Azure App Services","Azure Storage","Azure DevOps","Azure Key Vault","Azure Monitor","Azure Cosmos DB"]),
 (r"which of the following technologies have you used", ["C#",".NET Core / .NET","React.js","JavaScript / TypeScript","REST APIs","Microservices","ASP.NET","Python","Go","Rust","C++","Java","TypeScript","Kubernetes","AWS","Azure","Kafka"]),
 (r"non-?compet(e|ition)|agreements? (that|which) (would|could|may|might) (preclude|restrict|limit|prevent|prohibit)|preclude or restrict", ["No","no","None","No, I am not","I am not bound"]),   # applicant: no non-compete or other restricting agreement
 (r"held h-?1b|h-?1b (status|petition|visa|cap)|(held|hold|have) (an? )?(f-?1|j-?1|l-?1|o-?1|tn|e-?3|h-?4) (status|visa)", ["No","no"]),   # applicant: US citizen
 (r"procurement|contract award", ["No","no","None","Not applicable"]),   # applicant: never a government employee or official
 (r"not an offer of employment|no employment relationship|employment relationship .{0,160}\bat-?will\b|\bat-?will\b.{0,160}(terminated|employment relationship|employer)", ["Yes","I agree","I acknowledge","I understand","Agree","Acknowledge","Accept","I accept","yes"]),   # Sony 10-26: at-will / not-an-offer acknowledgement; its "not intended to create any contractual obligation" had matched the contractual-obligation -> No rule below
 (r"contract(ual)? (obligation|agreement|commitment)s?|obligations? (to|with) (your|a) (current|former|previous) employer|restrictive covenant|bound by (any )?(agreement|contract|covenant)|agreements? (that|which) (would|could|may|might) (restrict|limit|prevent|prohibit)|(prohibited|limited|restricted) in (your )?(performance|ability)|garden leave|notice.{0,20}contractual", ["No","no","None","No, I am not","I am not bound"]),   # applicant: no contract obligation with the applicant's current employer
 (r"best describes how you use ai tools|how (do|would) you (currently )?use ai tools", ["I design or automate workflows with AI tools (e.g., building agents, integrating AI into team processes).","I design or automate workflows with AI tools","I regularly use AI tools","I am an advanced AI user","I develop AI powered systems or agentic applications","I develop AI-powered systems","I build or automate workflows using AI","Expert","Advanced"]),   # applicant builds agents (Hyperion AI); not an AI-in-this-application question
 (r"experience in the creator economy", ["Meta / Instagram / Facebook","YouTube","Other"]),   # applicant: uses Facebook, YouTube, Twitch
 (r"^english language skills|english (language )?(proficiency|level)", ["Fluent (C1)","Fluent","Native (C2)","Native"]),
 (r"^(german|french|spanish|italian|dutch|japanese|korean|mandarin|chinese|portuguese|polish) language skills|(german|french|spanish|italian|dutch|japanese|korean|mandarin|chinese|portuguese|polish) (language )?(proficiency|level)", ["None (A1 / No proficiency)","None","No proficiency"]),
 (r"are you lgbtq|identify as (part of )?(the )?lgbt|lgbtq\w*\+? (community|identity)", ["Prefer not to indicate","Prefer not to say","I don't wish to answer","Decline to self-identify","Decline To Self Identify","I prefer not to answer","Prefer not to answer","I prefer not to say","Decline","Prefer not to disclose","Decline to Answer","Decline to answer","I decline to answer"]),
 (r"local to (nyc|new york|the tri-?state|manhattan|brooklyn)|(live|based|located) (in|near) (the )?(nyc|new york|tri-?state) (area|region)", ["No, but willing to relocate to NYC","No, but willing to relocate","No, but I am willing to relocate","Willing to relocate","No, but open to relocating"]),   # applicant: Santa Clara, CA; willing to move to New York
 (r"(meet|satisfy|have) (each of |all of |all )?the (basic|minimum|required) qualifications", ["Yes","yes"]),   # applicant: apply when the applicant meets ~70%+ of the role
 (r"affiliate/subsidiary with which you were employed|which (affiliate|subsidiary) (were you|you were) employed", ["N/A","Not applicable","None"]),   # never employed there
 (r"(healthcare|health insurance|senior care).{0,120}another highly regulated industry", ["Yes \u2014 healthcare","Yes - healthcare","Yes, healthcare","Yes \u2014 another highly regulated industry","Yes - another highly regulated industry","Yes, another highly regulated industry"]),   # applicant: has healthcare experience (and banking, trading and payments) are highly regulated
  # 2026-12-28 Aledade: director level or above = 2021 to 2026 (co-founder/director, Senior Director, CTO); bank "VP" titles are not counted
  (r"(?=.*(how many|number of|years)).*\b(at|as|in) (the |a |an )?(director|executive|vp|c-suite|c-level)([ -]?level)?\b.{0,30}\b(or|and) (above|higher|up|senior)|(?=.*(how many|number of) years).*\b(director|executive)[- ](level|and above|or above|or higher)", ["5-8","5–8","5-8 years","5–8 years","5-7","5–7","5-7 years","5-10","5–10","5-10 years","5–10 years","5-9","5-9 years","4-6","4-6 years","4-7","5+","5+ years","5 or more","5 or more years","More than 5 years","5 years","5","3-5","3+","3+ years","4+","Yes","yes"]),
 (r"(how many )?years (have you|of|in) (directly |people |engineering )?(managed|managing|management|led|leading|supervis\\w+)|how many years .{0,40}(managed|managing|led|leading|supervis\\w+) (software |engineering |technical )?(engineer|team|people|staff|report)|years of (people|engineering|team) management", ["10+ years","10+","More than 10 years","10 or more years","10-15 years","10\u201315 years","8-10 years","8\u201310 years","8+ years","8+","8 or more","More than 8","7-10","7-10 years","7+ years","7+","6-10","6-10 years","6+ years","6+","5-10","5-10 years","5+ years","5+","More than 5","5 or more","Yes","yes"]),   # applicant: 10+ years leading engineers
 (r"highest (level of )?(school|education|degree)|highest degree|most advanced degree", ["Bachelor of Engineering","Bachelor's Degree","Bachelor\u2019s Degree","Bachelor degree","Bachelors degree","Bachelor\u2019s degree","Bachelor's degree","Bachelors","Bachelor","Undergraduate/Bachelor's degree","4-year degree","Four-year degree"]),   # B.E., University of Madras
 (r"staff[- ]level|(principal|staff)[- ](or equivalent|equivalent)|cross-team (scope|technical leadership)|span(s|ning)? multiple teams", ["Yes","yes"]),   # CTO, Chief Architect, VP / Lead Architect roles
 (r"(currently )?(have|hold|on) (a )?temporary (work )?(authori[sz]ation|visa|permit|status)|temporary work authori[sz]ation", ["No","no"]),   # applicant: US citizen
 (r"(?<![a-z0-9])(solidity|smart contracts?|tokio|golang|rust|c\+\+)(?![a-z0-9])", ["Yes","yes","Expert","Advanced","Extensive","Hands-on","Both hands-on","Both"]),   # applicant: the applicant's stack (C++, Rust/Tokio, Go, C#/.NET, Python, scripting, Solidity, TypeScript/JS, React.js)
 (r"(?<![a-z0-9])(c#|\.net|dotnet|asp\.net|azure)(?![a-z0-9])", ["Yes","yes","Expert","Advanced","Extensive","Hands-on","Both hands-on","Both","10\u201314 years","10-14 years","10+ years","More than 10 years","15+ years"]),   # applicant: C#, .NET and Azure are the applicant's stack (React.js itself is ~13 years old, so no 15+ claim first)
 (r"describe your experience with twitch", ["Viewer - I primarily watch content with minimal chat participation","Viewer"]),   # applicant: uses Twitch
 (r"(are you|have you (ever )?been) (a |an )?(current |active |regular )?(user|customer|member|fan) of|do you (currently |regularly )?use (our|the|this) (product|app|platform|service|site)|have you (ever )?used (our|the|this) (product|app|platform|service)|do you (currently )?(have|hold) an? .{0,25}account|do you (enter|play|participate in) .{0,30}(contests|fantasy|sports|esports)|(do you (use|have|hold)|are you (a |an )?(active |regular )?(user|member) (of|on)) .{0,30}(social media|facebook|instagram|twitch|coinbase|youtube|tiktok|reddit|discord|twitter|x\.com)", ["Yes","yes","Yes, regularly","Yes - regularly","Daily","Weekly"]),   # applicant: uses FB, Twitch, Coinbase and the rest
 (r"^(?!.*(cuba|iran|north korea|syria|crimea|donetsk|luhansk|one of the follow|sanction)).*(in which country/?(region)? do you (have|hold) citizenship|country of citizenship|provide your country of citizenship)", ["United States","United States of America","USA","US"]),   # applicant: US citizen
 (r"since obtaining your most recent citizenship.{0,80}permanent resident", ["No","no"]),
 (r"considered for future (opportunities|roles|positions)|keep (me|my (application|information)) (on file|for future)", ["Yes","yes"]),
 (r"^are you open to relocation\??\s*$", ["San Francisco, CA","San Francisco","Bay Area","No, but I'm open to a remote position","Yes","yes"]),   # applicant lives in Santa Clara: the Bay Area office needs no move
 (r"languages? (do )?you speak|which languages you speak|spoken languages?|languages? (in addition to|other than|besides) english", ["Tamil (India)","Tamil","Hindi","Indian (Hindi)","English"]),   # applicant: English, Tamil, Hindi
 (r"system design and architecture fundamentals|comfort(able)? moving across (different parts of )?the stack|full[- ]stack (comfort|range)", ["Yes","yes"]),
 (r"completed an application for any other opportunities at gallup", ["No","no"]),   # no earlier Gallup application
 (r"(willing|able) to provide .{0,20}(professional )?references|provide (2|3|two|three|2-3).{0,10}references", ["Yes","yes"]),
 (r"(live|reside|located|based) in (one of )?the following (states|locations|cities)(?=.*california)", ["Yes","yes","California: SF Bay Area","California - SF Bay Area","California","CA"]),   # CA is listed: a Yes/No menu gets Yes, a state picker gets California
 (r"(live|reside|located|based) in (one of )?the following (states|locations|cities)(?!.*california)", ["No","no","California: SF Bay Area","California - SF Bay Area","California","CA"]),   # CA not listed: No (a state picker still gets California)
 (r"do you live in one of the following states|which (of the following )?states? do you (currently )?(live|reside) in|(reside|live|located|based) in(,)? (or .{0,40})?(any|one) of the following states\??\s*$", ["California: SF Bay Area","California - SF Bay Area","California (SF Bay Area)","CA California","California","CA"]),   # applicant lives in Santa Clara, CA (no Yes: the list may not include California)
 (r"are you (currently )?still (employed|working) (with|at|for)", ["No","no"]),   # 2026-12-28: forms list Hyperion AI, which ended June 2026 (was "Yes" until then)
 (r"(require|need) .{0,60}\b(file|sign|certify|support|participate in|sponsor)\b.{0,120}\b(immigration|work authori[sz]ation|visa|petition|green card|h-?1b)", ["No","no","No, I do not require sponsorship","I do not require sponsorship","I will not need sponsorship for employment now or in the future.","I will not need sponsorship","will not need sponsorship","I do not need sponsorship","No, I will not require sponsorship"]),   # applicant: US citizen, needs nothing now or later
 (r"(?=.*(\bca\b|california))((live|reside|located) in|move to|relocate to).{0,250}(following|these|listed|eligible) (states|locations)|(?=.*(\bca\b|california))(following|these|listed|eligible) (states|locations).{0,250}((live|reside) in|move to|relocate)|^do you (currently )?(live|reside) in (?=[^?]*\bcalifornia\b)", ["California: SF Bay Area","California - SF Bay Area","California (SF Bay Area)","California","CA","Yes","yes"]),   # a state list that includes California: the applicant lives in Santa Clara, CA
 (r"^location preference|(preferred|desired) (work )?location|work location preference|which location would you prefer", ["Santa Clara","San Jose","Sunnyvale","Mountain View","Palo Alto","Menlo Park","Redwood City","San Mateo","Burlingame","Foster City","South San Francisco","San Francisco","Bay Area","California","Remote"]),   # applicant: Santa Clara; any Bay Area office, else remote
 (r"requires? (a )?background checks?.{0,400}(disclos|conviction)|background checks? of all (new )?(employees|candidates|hires)", ["I Acknowledge","I acknowledge","Acknowledge","Yes","I consent","I understand"]),   # acknowledgment of the employer's background-check policy, not a conviction disclosure
 (r"provided any contract work for|ever (been )?(a )?contractor (for|with|at)", ["No","no"]),
 (r"geometric processing|3d/cad|\bcad\b applications|computational geometry|mesh processing", ["No","no"]),   # not on the resume
 (r"^(have|do) you (ever )?(used|run|operated|deployed|worked with|have (hands-on |professional )?experience (with|using)) (?!.*(python|golang|\bgo\b|rust|tokio|solidity|c\+\+|c#|\.net|dotnet|bash|shell|scripting|java\b|typescript|javascript|node|react|sql|kafka|kubernetes|k8s|aws|gcp|google cloud|azure|terraform|postgres|spark|docker|redis|grpc|fastapi|llm|vllm|llama|databricks|mcp|rag\b|pytorch|openai|claude|langchain|vector|linux|git|ci/cd|microservices|kinesis|s3|lambda|ec2|bigtable|cassandra|mysql|elasticsearch|prometheus|opentelemetry|grafana|airflow|flink|tensorflow|hugging ?face|agents?\b|model serving|inference))[\w .+#/-]{2,40}? in (a )?production", ["Yes","yes"]),   # a tool that is not on the resume   # applicant (2026-10-08): Yes to all technical questions
 (r"(currently|presently) (based|located|living|residing) (in|near|around) (nyc|new york|manhattan|brooklyn)|are you (based|located|living) (in|near) (nyc|new york)|(live|living) (near|within commut\w+ distance of) (nyc|new york|the (nyc|new york) office)", ["I'm not in NYC yet, but I'm able and willing to relocate","Not yet, but willing to relocate","Willing to relocate","No, but I am willing to relocate","No"]),   # applicant lives in Santa Clara; will move to New York
 (r"(require|need) relocation (assistance )?to (the )?(sf |san francisco )?(bay area|san francisco|california|sf\b|silicon valley)", ["No","no"]),   # 10-14 Lightfield: the applicant lives in Santa Clara
 (r"(reside|live|located|living) in the (country|countries) (this|the|where (this|the)) (role|position|job)", ["Yes","yes"]),   # 10-14 NerdWallet: every kept role is in the US, where the applicant lives
 (r"(mountain view|sunnyvale|palo alto|menlo park|redwood city|san mateo|foster city|cupertino|san jose|santa clara|fremont|oakland|berkeley|south san francisco|san francisco|emeryville|burlingame|san carlos|los altos|milpitas|bay area|san ramon|pleasanton|dublin, ca|walnut creek|concord, ca|livermore|hayward|san leandro|union city|campbell|los gatos|saratoga|belmont|san bruno|millbrae|daly city|alameda|richmond, ca|emeryville|novato|san rafael|half moon bay|danville|lafayette, ca|morgan hill|gilroy|newark, ca).{0,160}(commut|relocat|able to work|on-?site|in[- ]office|in person|report to)|(commut|relocat).{0,60}(mountain view|sunnyvale|palo alto|menlo park|redwood city|san mateo|cupertino|san jose|santa clara|san francisco|bay area|san ramon|pleasanton|dublin, ca|walnut creek|concord, ca|livermore|hayward|san leandro|union city|campbell|los gatos|saratoga|belmont|san bruno|millbrae|daly city|alameda|richmond, ca|emeryville|novato|san rafael|half moon bay|danville|lafayette, ca|morgan hill|gilroy|newark, ca)", ["Yes","yes","I currently live","I live in","Bay Area","San Francisco Bay Area","San Francisco based","San Francisco"]),   # applicant lives in Santa Clara; any work mode in the Bay Area
 (r"what did you get when you cracked the code", ["42"]),   # Lithic's posting: base64 Python snippet, XOR of two bytes = "42" (applicant: solve posting puzzles)
 (r"camera on|on video|video interview", ["Yes","yes"]),   # applicant
 (r"are you aligned|whatever it takes|don'?t take .?no.? as an answer|high[- ]intensity|work (very )?hard|hustle|fast[- ]paced .{0,40}(comfortable|thrive|aligned)|in[- ]office culture|grind", ["Yes","yes"]),   # applicant: culture-fit questions Yes
 (r"^do you have (professional |hands-on )?experience (with|using|on) (aws|amazon web services|gcp|google cloud|azure|kubernetes|terraform|kafka|spark|postgres(ql)?|docker)\b", ["Yes","yes"]),
 (r"resident of the european union|reside in the (eu|european union|uk|united kingdom|eea)", ["No","no"]),
 (r"(currently or were you previously|were you previously|have you previously been) an? (?!(yahoo|jp|jpmorgan|chase|morgan|bloomberg|cadence|bank|merrill|barclays|hyperion|motocho|ankr|mantara|hold|compunnel)\b)\w+ (employee|contractor|intern)", ["No","no"]),   # none of the applicant's past employers
 (r"(current )?level of experience (using or building|with|using) (with )?ai tools|best describes your .{0,30}experience .{0,20}ai tools|best describes how you (currently )?use ai tools", ["I am an advanced AI user","I develop AI powered systems or agentic applications","I develop AI-powered systems","I build or automate workflows using AI","Expert","Advanced"]),   # Hyperion AI agentic platform
 (r"node\.?js", ["Expert (designed/architected large-scale systems)","Expert","Advanced","Yes"]),   # applicant: Node.js expert
 (r"fluent in sql and a (modern )?cloud data platform|^(?!.*(work(ed|ing)? (for|at|with)|employ|intern\b|contractor|affiliat|relative|family|applied)).*databricks", ["Yes","yes"]),   # applicant: SQL and Databricks
 (r"\breact(\.?js)?\b(?!\s+(to|quickly|when)\b)", ["Yes","yes","Expert","Advanced"]),   # applicant: professional React experience
 (r"tn visa|canadian or mexican citizens", ["No","no"]),
 (r"extent of your (use of )?ai|how (often|much) do you use ai (tools )?(in|for) your work|empowering every employee with ai", ["Extensively","Daily","Very often","Frequently"]),   # applicant uses AI tools daily in engineering work (resume)
 (r"time ?zone (are|do|will) you (currently |primarily |normally |usually )?(based|located|reside|live|in|work)|which time ?zone .{0,30}(based|located|reside|live)", ["Pacific Time (PT)","Pacific Time","Pacific","PT","US/Pacific","PST"]),
 (r"finra licen[sc]e|series (7|63|65|66|24|57)|securities licen[sc]e", ["None","N/A","No","I do not hold any FINRA licenses"]),
 (r"requires? (\d|two|three|four) days?/? ?(a |per )?week (onsite|on-site|in[- ]office|in person) in (san francisco|sf|palo alto|mountain view|san jose|the bay area|menlo park|redwood city|sunnyvale|santa clara|oakland)", ["Yes","yes"]),   # applicant: any work mode in the Bay Area
 (r"10\+ years in software engineering|10\+ years (of )?(experience )?in software", ["Yes","yes"]),
 (r"(new york|nyc|manhattan|brooklyn).{0,100}(5|five) days|(5|five) days.{0,100}(new york|nyc|manhattan|brooklyn)", ["No","no"]),   # applicant: New York only remote or hybrid
 (r"travel\w* .{0,70}\b(3[0-9]|[4-9][0-9]|100) ?%|\b(3[0-9]|[4-9][0-9]|100) ?% (of the time )?travel|travel (more than|over) 25", ["No","no"]),   # applicant: travel up to 25%
 (r"country ?/ ?(us[- ])?state|state ?/ ?country|country (and|&) state|country or (us )?state", ["United States - California","United States - CA","US - California","USA - California","California, United States","California"]),
 (r"^are you currently (employed|working)( full[- ]time)?\??\*?$|current(ly)? employment status|what is your employment status|^employment status", ["Yes","Self-employed","Self employed","Self-Employed","Employed","Employed full-time","Currently employed","Full-time employed","Employed, full-time","I'm authorized to work in the United States","I’m authorized to work in the United States","Authorized to work in the United States","U.S. Citizen","US Citizen"]),   # self-employed since June 2026 (Hyperion AI ended)
 (r"when (can|could|would) you (be able to |be available to )?(start|join|begin)|earliest (possible )?start|available to start|(preferred|desired|target|earliest|expected|possible) start date|^start date\??\*?$", ["Immediately","Immediate","As soon as possible","ASAP","Right away","2 weeks","Within 2 weeks","Two weeks","Less than 2 weeks","Within 1 month"]),
 (r"if you selected .{0,10}two or more races|check all racial categories", ["Asian","Asian (Not Hispanic or Latino)"]),   # required follow-up (SoFi): the applicant's answer
 (r"graduation (year|date)|year (of|(did )?you) graduat|when did you graduate", ["1995","May 1995"]),
 (r"(hold|have) any (salesforce|servicenow|sap|workday)(\.com)? certifications?|(salesforce|servicenow|sap|workday) certifi", ["No","no","None"]),
 (r"(professional |production |hands-on )?experience (using|with|in|writing) (java|python|c\+\+|c#|\.net|golang|go|rust|tokio|solidity|typescript|javascript|node\.?js|react(\.?js)?|sql|bash|shell|scripting)\b(?! ?(ee|fx|swing))", ["Yes","yes"]),   # all on the resume (languages line; C++/Java execution paths and replay engines)
 (r"how important is the title|title/level .{0,40}(relative to|vs\.?|versus) scope|title (or|vs\.?|versus) scope", ["Scope Is Important","Scope is important","Scope","N/A"]),
 (r"more product-focused or systems-focused|product[- ]focused or systems[- ]focused", ["Systems-Focused","Systems focused","Systems"]),
 (r"do any of the following apply to you|which of the following (conflicts|disclosures|situations) apply", ["None of the above apply to me.","None of the above apply to me","None of the above","None of these apply to me","None of these","None"]),
 (r"(select|what is|which is|choose) your (current |primary )?time ?zone|^(current )?time ?zone\??:?\*?$", ["US/Pacific","Pacific Time","Pacific","PT","PST","Pacific Time (PT)","America/Los_Angeles"]),
 (r"^state\b(?!.{0,80}\b(race|racial|ethn\w*|ethin\w*|gender|sex|veteran|disab\w*|pronoun\w*)\b)|^state of residence|state \(if you do not live", ["California","CA","Another State in the US","Another state","Other US","Other"]),
 (r"require .{0,60}(file|submit) a petition|petition or application for employment|employment[- ]based (status|visa|immigration)", ["No","no"]),
 (r"(telephone calls?|phone calls?|text messages?|sms).{0,120}(consent|agree)|(consent|agree).{0,160}(text messages?|sms|telephone calls?)", ["Do not agree to receive recruitment notifications by call or text messages","Do not agree","I do not agree","I do not consent","No","Opt out","Opt-out","I disagree","Disagree","Decline","I decline"]),
 (r"(confirm|certify) that i (do not|don't) have (any )?relatives", ["True","Yes","I confirm","Confirmed","Confirm"]),
 (r"how (frequently|often) (have|do|did) you (personally )?(participate|participated|lead|led|conduct|conducted|review|reviewed|write|written|wrote|code|coded|contribute|contributed|design|designed|run|ran)", ["Weekly","Frequently","Very frequently","Regularly","Often","Multiple times a week","Daily","Monthly"]),
 (r"which .{0,30}hub (are )?you (are )?(currently )?based|hub you are currently based out of|which (of our )?(offices?|hubs?) (are you|do you) (currently )?(based|located|live)", ["Greater San Francisco Bay Area","San Francisco Bay Area","Bay Area","San Francisco","SF Bay Area"]),
 (r"personally (completed|filled|prepared|written|wrote) (out )?(this|the|my) (application|form)|completed (this|the) application (myself|personally|on my own)|(filled|written) (out )?(this|the) application (myself|personally)|(completed|submitted) by (me|the candidate) (personally|alone)|(certify|confirm|attest|affirm|declare|acknowledge).{0,60}\b(did not|didn.t|have not|haven.t|never) (use|used|utilize|utilized|rel(y|ied) on)\b.{0,40}(\bai\b|artificial intelligence|generative|chatgpt|llms?)|(was|were|has been|have been) (completed|prepared|written|filled( out)?) without (the )?(use|help|assistance) of (any )?(\bai\b|artificial intelligence|generative)", ["__ASK__"]),   # a certification that the applicant filled the form personally: theirs to make; 2026-10-26: past-tense no-AI certifications ("I certify that I did not use AI tools to complete this application") are never ticked by the filler (the consent rule below would have said "I confirm")
 (r"king.?s ?cross|london office|(office|days a week) in (our )?(london|toronto|vancouver|dublin|berlin|paris|amsterdam|singapore|bangalore|bengaluru|tel aviv)", ["No","no"]),   # a non-US office commitment on a US role: the applicant is in the Bay Area
 (r"(authori[sz]ed|eligible|able|permitted|allowed) to (lawfully |legally )?work .{0,80}without (the )?(need (for|of) |requiring |requirement (for|of) )?(any |a |visa |employer |company )*sponsor", ["Yes","yes"]),
 (r"(require|need)\b.{0,100}\bsponsor", ["No","no","No, I do not require sponsorship","I do not require sponsorship","I will not need sponsorship for employment now or in the future.","I will not need sponsorship","will not need sponsorship","I do not need sponsorship","No, I will not require sponsorship","US Citizen","U.S. Citizen","I am a US Citizen","US citizen"]),
 (r"government official|public official|politically exposed|holder of public office|civil service position", ["No, I am not a current or former Government Official","No, I am not a relative of a government official.","No, I am not","No","None of the above"]),
 (r"sanctions and export controls|please confirm whether any of the below applies to you", ["None of the above","None of these apply to me","No"]),
 (r"if you selected a response to the prior question other than", ["U.S. citizen","US citizen","U.S. Citizen","None of these apply to me"]),
 (r"^(?!.*\b(require|need|request)\w*\b.{0,60}accommodat).*perform (the |all )?(essential )?(job )?(duties|functions)|reviewed the job description|reviewing the (posted )?job description", ["Yes","I confirm","I acknowledge","I agree"]),   # Oct 22: "will you require an accommodation to perform the essential functions" is the No accommodation rule below
 (r"subject to .{0,80}background (check|screening|investigation)|comprehensive background check|(willing|able|agree) to (submit to|undergo|complete|consent to) .{0,30}background", ["Yes","I agree","I acknowledge","I understand","I consent","Consent","Confirmed"]),
 (r"require .{0,60}(participate in a government program|government program to maintain|\bopt\b|stem opt)", ["No","no"]),
 (r"which languages,? if any,? can you communicate|languages? .{0,40}professional (working )?proficiency|languages? (can|do) you (speak|communicate)|languages of fluency", ["English","Tamil","Hindi"]),   # applicant: English, Tamil, Hindi
 (r"location of your primary residence|state of (your )?(primary )?residence|primary residence.{0,20}(state|location)", ["California","CA","United States"]),
 (r"involve .{0,40}practical training|curricular practical training|optional practical training|\(cpt\)|\(opt\)|\bcpt\b.{0,10}\bopt\b", ["No","NO","no"]),   # US citizen: work authorization never involves CPT/OPT
 (r"confirm that you are legally authori[sz]ed to work in the us|verify that (you|i) (am|are) authori[sz]ed", ["I verify that I am authorized to work in the US","authorized to work in the US","Yes"]),
 (r"(by selecting|if you select|select) .{0,4}yes.{0,12}i (certify|attest|confirm) that i (am|have) not (been )?(excluded|suspended|debarred|sanctioned).{0,120}(federal|state|government) (or state )?(health ?care|healthcare) program", ["Yes","yes"]),   # 2026-12-19 Stanford Health Care: an inverted certification ("Yes" = not excluded from federal / state healthcare programs) had matched the OFAC "sanction" rule and got "No"; the applicant has never been excluded or convicted (the exclusion rule above and the catch-all "No" rule for debarred / convicted / criminal questions)
 (r"^(?!.*health ?care program)(?:.|\n)*?(cuba|iran\b|north korea|dprk|syria|crimea|donetsk|luhansk|sanction|embargo|ofac|restricted (countries|country)|(one of|any of) the following countries)", ["No","no"]),   # US citizen, US resident: never from or in a sanctioned country
 (r"(presently|currently|legally|lawfully) authori[sz]ed (under .{0,40})?to work|authori[sz]ed under (u\.?s\.?|united states) immigration", ["Yes","yes"]),   # US citizen
 (r"best describes your (right|eligibility|authori[sz]ation) to work|right to work in the (us|u\.s\.|united states)", ["I have permanent work rights","U.S. Citizen","US Citizen","I am a U.S. citizen","Citizen","Yes"]),   # US citizen
 (r"(authori[sz]ed|eligible|able|permitted|legally allowed) to (lawfully )?work .{0,80}without (the )?(need (for|of) |requiring |any )?(visa |employer |company |employment )?sponsorship", ["Yes","yes"]),   # "authorized ... without sponsorship" is a Yes, not a sponsorship request
 (r"(require|need)\b.{0,80}\bsponsor", ["No","no"]),   # any "will you require ... to sponsor" question, before rules that key on "employment authorization"
 (r"minimum (legal )?age|legal working age|(18|eighteen) (years of age|years old) or older|at least (18|eighteen)", ["Yes","yes"]),   # applicant: age 50
 (r"what state (will|do|would) you (currently )?(be )?(based|live|reside|work)|(which|what) state do you (currently )?(live|reside)|state (of|you) (residence|reside)|which state (will|do|are) you|in which state you (will )?(reside|live|work)", ["California","CA"]),   # Santa Clara, California
 (r"when would you be available to relocate|available to relocate", ["Immediately",time.strftime("%B %Y", time.localtime(time.time()+14*86400)),time.strftime("%B %Y", time.localtime(time.time()+45*86400)),"Within 1 month","Within 3 months"]),   # already lives in the Bay Area; available immediately
 (r"interview process .{0,80}(align|work) with your (availability|timeline)|timeline align with your availability", ["Yes","yes"]),
 (r"(professional|production|hands-on) (python|rust|c\+\+|go|golang|java|sql)|(python|rust|c\+\+|golang|sql|kubernetes|aws|gcp|terraform|kafka|pytorch|llm|rag) (development )?experience", ["Yes","yes"]),   # all on the resume
 (r"prior (healthcare|health care) (industry )?experience|experience in (the )?(healthcare|health care|health ?tech|digital health) (industry|space|sector)?|(healthcare|health care|health ?tech|digital health|hipaa|\bphi\b|\behr\b|\bemr\b|fhir|hl7|claims data|payer|health plan|medicare|medicaid|value-based care|senior care) (experience|background|industry|data|systems|environment|compliance)|experience (with|in|working with|handling) (healthcare|health care|hipaa|\bphi\b|protected health|\behr|\bemr|fhir|hl7|claims|payer|medicare|medicaid)", ["Yes","yes"]),   # applicant: has healthcare experience
 (r"prior (medical|clinical|health ?care) (industry )?experience|health ?care (industry |domain )?experience", ["Yes","yes"]),   # applicant (2026-10-08): "I have worked on Healthcare FHIR/HL7"
 (r"prior (pharma\w*|biotech) (industry )?experience", ["No","no"]),   # pharma / biotech: not in the applicant's background
 (r"prior start-?up experience|worked (at|in) (a|an early[- ]stage) start-?up|start-?up experience", ["Yes","yes"]),   # co-founder of Hyperion AI and Motocho; Ankr
 (r"agentic|ai-native", ["Yes","yes"]),
 (r"protected individual|1324b", ["A United States citizen or national","U.S. Citizen","US Citizen","Yes"]),   # US citizen
 (r"do you have a linkedin( profile)?", ["Yes","yes"]),   # profile link is on the resume (never used as the source)
 (r"high school diploma|\bged\b|secondary (school|education)", ["Yes","yes"]),   # B.Tech; completed secondary school
 (r"information you provide is accurate|information (provided|submitted) is (true|accurate|complete)|information i submit .{0,60}(true|accurate)|information provided .{0,40}(must be )?(accurate|truthful)|misrepresentation may result|certify that .{0,60}(true|accurate|complete)|by submitting your application you confirm|i (verify|confirm|attest) that (my|the|all) (application|answers|information|submission).{0,40}(true|truthful|accurate|complete)|i (hereby )?represent that .{0,100}(true|correct|accurate)|information furnished is (true|correct|accurate)", ["I confirm","Yes","I agree","Agree","I certify","Confirm","Confirmed","Certified","Certify","Agreed","Acknowledged","I acknowledge","Acknowledge","I accept","Accept","I understand","True","Correct"]),   # Dynamic Lifecycle (10-16): "I hereby represent that each answer ... is true and correct"
 (r"staying hands-on|personally (written|shipped|built|wrote) (production )?code|shipping code and building prototypes", ["Yes","yes"]),
 (r"train/serve your own models|own models versus (using )?hosted|hosted ones|self-host(ed)? (models|llms?) (vs|versus|or)", ["Yes","yes"]),   # open-weight serving vs OpenAI APIs (Hyperion, Yahoo)
 (r"do you have a bachelor'?s|bachelor'?s degree\??$|do you hold a (bachelor|4-year|four-year)", ["Yes","yes"]),   # B.E./B.Tech
 (r"architected an ai agent or llm-powered system|llm-powered system that ran in production", ["Yes","yes"]),   # Yahoo Finance RAG research assistants (2022-2023); Hyperion AI agents
 (r"personally author(ed)? the technical design", ["Yes","yes"]),
 (r"how familiar were you with|familiar with (our company|us) before", ["I had heard of","I was already familiar","Somewhat familiar","Familiar"]),   # fintech/AI companies the applicant knows of
 (r"^(?![\s\S]*\b(relatives?|family|spouse|related to|friends?|know anyone|household|cohabitants?|domestic partner)\b)[\s\S]*?(?:(previous|former|past|worked (for|at)|employed (by|at)|employee of).{0,60}\b(yahoo|jp ?morgan|chase|morgan stanley|bloomberg|cadence|ankr|bank of america|merrill|barclays|mantara|hold brothers|compunnel|motocho|hyperion)\b|\b(yahoo|jp ?morgan|morgan stanley|bloomberg|cadence|ankr|bank of america|barclays)\b.{0,40}(employee|contractor|before|previously))", ["Yes","yes"]),   # 2026-12-26: never on a relatives / family question (Cadence: 'relatives employed at Cadence' got Yes)   # the applicant's real past employers
 (r"(been|are you) a (previous|former|past) .{0,30}(employee|contractor|intern)|previously (been )?employed (by|at)|worked (for|at) .{0,30} (before|previously)", ["No","no"]),   # none of these companies
 (r"(shipping|shipped) software for a commercial product in the data|data, database, data infrastructure, streaming", ["Yes","yes"]),   # Yahoo Finance market-data streaming; Kafka/Redpanda, KDB
 (r"best represents your strongest technical expertise|strongest (technical )?(area|expertise)", ["Distributed Systems","Stream Processing","Systems","Backend"]),
 (r"work onsite at our office in (palo alto|san francisco|mountain view|sunnyvale|san jose|santa clara|menlo park|redwood city|san mateo|oakland|berkeley|south san francisco|foster city|bay area)", ["Yes","yes"]),   # Bay Area on-site/hybrid is fine
 (r"^(current|most recent) ?(/|or)? ?(most recent )?employer\??\*?$|(who|what) is your (current|most recent) employer|^(current|present) (company|employer)\??$", ["Hyperion AI","Hyperion","Other","Not listed","None of the above","N/A"]),   # picked from a company list: Hyperion AI is not on AV-industry lists, so Other
 (r"security[- ]clearance status|best describes your .{0,30}clearance", ["I have never held a clearance but am willing","never held a clearance but am willing to undergo","None, but willing","No, but I am willing","None"]),   # US citizen, never held a clearance
 (r"years of (people|team|engineering|direct) management|years (have you )?(managed|managing|leading) (people|teams|engineers)|years of (people )?leadership", ["10+","10+ years","8+","7+","5+","5+ years","More than 5 years","5 or more"]),   # managing teams since the JPMorgan / Morgan Stanley lead roles
 (r"what country do you (currently )?(reside|live)|which country (do|are) you (currently )?(reside|live|based)|^(current )?country of residence\??\*?$|what is your (current )?country of residence", ["United States","United States of America","USA","US","U.S."]),
 (r"most influenced your decision to apply|influenced you to apply", ["*Other","Other","Company Website","Company website","Careers page"]),   # found on the company's own job board
 (r"personally built with or operated in production", ["Kafka","Spark","Kubernetes","AWS","Terraform or IaC","vector databases (Qdrant/Pinecone/Weaviate)","Postgres/MySQL at scale"]),   # all on the resume
 (r"identify as (currently )?living with the following disabilit|living with (a|the following) disabilit", ["None of the above","I do not have a disability","No disability","None","I don't wish to answer","Prefer not to answer"]),   # no disability
 (r"(communications|marketing|advertising|creative|pr) agency", ["No","no"]),
 (r"current employer have any restrictions|restrictions on your ability to (work|join)|restrict(s|ed)? (you|your ability) from (working|joining)", ["No","no"]),   # no non-compete or restriction
 (r"(able|eligible|authori[sz]ed) to (legally )?work in the (region|country|location) you are applying", ["Yes","yes"]),   # US citizen; US roles only
 (r"deemed export", ["No","no"]),   # US citizen: the deemed-export rule does not apply
 (r"which time zone would you be working|time ?zone (will|would) you (be )?work|time ?zone (are|will) you (be )?(based|located|working)", ["Pacific Time","Pacific","PT","PST","Pacific Time (PT)"]),   # Santa Clara, CA
 (r"currently hands-on with|contributing production-level code|hands-on .{0,60}production(-level| level)? code", ["Yes","yes"]),
 (r"experience with llm-as-judge|llm-as-a-judge|llm as (a )?judge", ["I've experimented with it in my own projects"]),
 (r"requir\w* (spon?orship|sponsership)", ["No","no"]),   # misspelt "sponsorship" on some forms; US citizen needs none
 (r"from 0.?(→|->|to).?1|0 ?to ?1 .{0,40}(model|ml)|new ml model or ml-powered system", ["Yes","yes"]),   # Yahoo TFX recommendation/clustering models, Hyperion fraud-detection ML
 (r"(have you|are you|do you).{0,60}(entered into|signed|subject to|bound by|party to|under).{0,60}(agreement|non-?compete|non-?solicit|restrictive covenant|covenant).{0,160}(impact|restrict|limit|prevent|prohibit|affect|ability|compet)|(subject to|bound by|party to|under) (a |an |any )?(current |existing |active )?(non-?compete|non-?solicit\w*|restrictive covenant|non-?disclosure .{0,30}restrict)|agreement .{0,80}(impacts?|restricts?|limits?|prevents?|prohibits?|affects?) (your|you)", ["No","no","No, I am not","None"]),   # disclosure, not consent: no non-compete / restrictive agreement (standing.md)
 (r"(ship|write|deliver|build).{0,60}(code|software|services?).{0,60}\bpython\b|\bpython\b.{0,60}production", ["Yes, primarily Python","Yes, Python","Yes","Yes, a comparable language"]),   # hands-on Python in production (Hyperion AI, resume)
 (r"which of these have you worked with hands-on|(worked|experience) with hands-on.{0,40}select all|select all that apply.{0,120}(rag|retrieval|prompt|fine-?tun|agentic|evaluation)", ["Agentic or tool-use systems","Retrieval-augmented generation (RAG)","Evaluation frameworks (offline, human-in-the-loop, or online)","Fine-tuning","Prompting"]),   # all in the applicant's record (Hyperion AI: MCP agents, RAG, evals, fine-tuning)
 (r"require sponsorship for employment|sponsorship for employment\??$", ["I will not need sponsorship for employment now or in the future.","I will not need sponsorship","will not need sponsorship","No","no"]),   # US citizen
 (r"do you live in utc|utc ?-6 through utc|time ?zone.{0,40}(utc|cet|central)", ["No","no"]),   # the applicant lives in Pacific time (UTC-7/-8)
 (r"\b(can|may) .{1,60}\btext (you|me)\b|\btext (you|me) (updates|about (your|my) application)", ["No","No, I do not consent","Opt out","Opt-Out"]),   # 2026-12-21 NinjaOne "Can NinjaOne text you updates about your application?": email only, no SMS
 (r"(uses|use) text messag|text messag.{0,80}(interview|application|hiring|recruit)|consent to (receive )?(sms|text)", ["No","NO","No, I do not consent","NO, I do not consent to receive text messages.","I do not consent","Opt-Out","Opt out","Do not agree"]),   # 2026-12-17: email only, no SMS (the Oct 8 'consent -> yes' predates the applicant's email-only rule; Shipt got YES)
 (r"willing to complete an identity verification|identity verification as part of", ["Yes","yes"]),
 (r"right to accept unrestricted employment", ["Yes","yes"]),   # US citizen
 (r"policy may prohibit the employment of relatives|relatives? (currently )?employed (by|at|with)", ["No","no"]),   # no relatives there (DICK'S asked names after a wrong Yes)
 (r"additional applicable documents", ["No","no"]),
 (r"is your current employer a .{0,60}customer", ["No","no"]),   # Hyperion AI
 (r"professional project experience designing autonomous ai agents|experience (designing|building) (autonomous |agentic )?ai agents", ["Yes","yes"]),   # Hyperion AI agentic platform (resume)
 (r"select the checkbox to indicate your understanding and agreement", ["Yes","I agree","I understand","I acknowledge","Agree","Accept"]),
 (r"need any interview adjustments|interview (adjustments|accommodations)", ["No","no"]),
 (r"what type\(?s?\)? of employment are you interested in", ["Full-time","Full Time","Full-Time","Regular Full-Time","Permanent"]),
 (r"current work authorization status", ["U.S. Citizenship","U.S. Citizen","US Citizen","Citizen"]),
 (r"(currently|previously) perform(ed)? work (in|for) the u\.?s\.? federal government", ["No","no"]),
 (r"working from within the continental united states", ["Yes","yes"]),
 (r"hands-on experience with big data processing tools", ["Built jobs: I've built or modified batch or streaming jobs (e.g., Spark, Hadoop, Flink) that run in production"]),   # streaming / Kafka pipelines (resume)
 (r"experience designing backend systems", ["Multi-service / architecture: I've designed systems spanning multiple services, including trade-offs around consistency, latency, and failure handling"]),
 (r"largest system you've owned end to end", ["A critical system: I owned a high-traffic or revenue-critical system and was accountable for its reliability, performance, and roadmap"]),   # trading / market-data platforms (resume)
 (r"experience supporting production systems", ["Incident lead: I've led incident response, run root-cause analyses and postmortems, and driven fixes that prevent issues from happening again"]),
 (r"hybrid position requiring .{0,40}in-person at our .{0,40}office.{0,40}best describes your situation", ["I am not currently based in the greater LA area, but I am open to relocating for this role","open to relocating"]),   # hybrid anywhere in the US: relocates
 (r"export regulations.{0,80}which of the following applies to you", ["I am a U.S. Citizen.","I am a U.S. Citizen","U.S. Citizen"]),
 (r"ability to meet our hybrid work requirement", ["I am willing to relocate to one of these locations if selected for the role."]),
 (r"from the point of an offer, how much time would you need", ["2 weeks","Two weeks","1-2 weeks","Less than 2 weeks","2 weeks or less","Immediately"]),
 (r"ever been an employee or a contractor/contingent worker with", ["No","no"]),
 (r"are you a former .{0,80}(employee|emp\b)", ["No","no"]),
 (r"possess the following active licen[cs]es/registrations", ["None","None of the above","N/A","Not applicable","I do not have any"]),   # none
 (r"uses artificial intelligence \(ai\) tools to assist in review", ["Yes","I agree","I consent","I acknowledge","I understand","Accept","Opt in"]),   # consent to the employer's AI review
 (r"requires background checks of all new employees", ["Yes","I acknowledge","I understand","I agree","Acknowledged"]),
 (r"legally permitted to reside and work in the united states", ["Yes","yes"]),
 (r"engaged as a temp or contractor .{0,60}\bat\b", ["No","no"]),
 (r"located or applying to a role in canada or the uk", ["No","no"]),
 (r"licen[cs]es or registrations relevant to the financial services", ["No","no"]),
 (r"reviewed the working pattern and location.{0,80}work to this pattern", ["Yes","yes"]),   # screened: remote / hybrid in scope
 (r"meet those minimums|minimum experience/qualification listed", ["Yes","yes"]),
 (r"enrolled in a four year college|\bcurrently enrolled (?:in|at|with)\b|\benrolled (?:in|at|with)\b.{0,80}\b(?:in|within|during|over) the (?:past|last)\b", ["No","no"]),   # 2026-12-31: no student since 1995
 (r"reinstated after any period of exclusion", ["No","no"]),
 (r"applicant or candidate at crown castle", ["No","no"]),
 (r"which communication method would you like", ["Email","E-mail","Email Only","Email only"]),
 (r"automated tools to help with the initial screening|preference regarding the use of ai tools to review", ["I consent","I agree","Yes","Allow","Opt in","Opt-in","I am comfortable","Consent"]),   # consent to the employer's AI screening -> yes
 (r"prior employee of (a|an|any) ", ["No","no"]),
 (r"timing to start a new position|how soon (can|could) you start", ["Immediately","Within 2 weeks","2 weeks","Less than 2 weeks","0-2 weeks","1-2 weeks","2 weeks or less"]),
 (r"contractual restrictions that would prevent or interfere", ["No","no"]),
 (r"provide evidence of your eligibility to work", ["Yes","yes"]),
 (r"legal/administrative action taken against your professional licen", ["No","no"]),
 (r"what shift are you available", ["Day","Days","Day Shift","First","1st Shift","First Shift"]),
 (r"what salary range are you expecting", ["__PAY__250000-325000","301,000 - 350,000","300,000 - 350,000","$300,000+","$250,000+","$200,000+","$200,000 and above","Above $200,000","$250,000 - $300,000","$220,000 - $250,000","$200,000 - $250,000"]),
 (r"which of these (programming )?languages have you (written|used|shipped).{0,40}production", ["Python","Go","Golang","Rust","C++","Java","C#","TypeScript","JavaScript","SQL"]),   # the applicant's production languages (resume)
 (r"hands-on experience with data engines", ["I've built high-throughput services or APIs on top of engines like ClickHouse, Druid, Pinot, or DuckDB"]),   # high-throughput streaming/data services (resume)
 (r"verify that a prompt or model change improves an agent", ["Run an automated offline evaluation dataset measuring deterministic assertions and task success rates."]),   # evaluation frameworks (Hyperion AI)
 (r"how frequently and extensively do you use ai tools", ["I have designed, built, or maintained internal AI platforms, custom models, or infrastructure for my organization."]),   # Hyperion AI agentic platform (resume)
 (r"lived in the united states for at least \d+ of the (past|last) \d+ years", ["Yes","yes"]),   # US citizen, lives in Santa Clara
 (r"entrusted with a (prominent )?(public )?position or function in any government|politically exposed person|\bpep\b", ["No","no"]),
 (r"^have you been referred( to us)?\??\*?$|^were you referred( by)?", ["No","no"]),
 (r"select the salary range that best fits", ["$150,000 +","$150,000+","$200,000 +","$200,000+","$250,000 +","$250,000+"]),   # only an open-ended top band is true for the applicant's $220-350K range
 (r"currently living in the us or canada", ["US","United States"]),
 (r"if yes,? please enter (your )?visa type|^visa type$", ["NA","N/A","Not applicable","None"]),   # US citizen: no visa
 (r"accept the listed salary range", ["Yes","yes"]),
 (r"what is your veteran status", ["I am not a protected veteran","I am not a veteran","No"]),
 (r"email me about future (job )?(openings|opportunities)", ["Yes","yes"]),
 (r"^location cost tier", ["High Cost"]),   # Santa Clara / SF Bay Area
 (r"worked with recommender or personalization", ["Built and shipped one to real production users, and can point to measurable business or user impact"]),   # Yahoo TFX recommendation models; portfolio recommendations (resume)
 (r"worked with embeddings or learned representations", ["Fine-tuned or adapted pretrained embeddings for a specific domain"]),   # RAG on Pinecone/RedisVector, fine-tuning (resume)
 (r"work with the python ml stack", ["Use it regularly for modeling and analysis, mostly up to the prototype / experiment stage"]),
 (r"how much of a model's production lifecycle", ["Owned most of it, shared deployment / monitoring with a platform or MLOps team"]),
 (r"worked with ai coding agents", ["Regularly define scope and direct AI agents to write most of the code, then review their output and own the hard problems myself"]),   # AI used -> yes
 (r"metaview|ai notetaking tool|record(ing)? and summariz", ["Yes","yes"]),   # consent to an AI notetaker in interviews
 (r"recording consent|consent to (be(ing)? )?record|(interviews?|calls?|conversations?|meetings?) (may|will|might) be recorded|record(ed|ing)? (of )?(the |your |our )?(interviews?|calls?|conversations?)|okay (with|to) (be(ing)? )?record", ["Yes, I consent to be recorded","Yes, I consent","I consent to be recorded","I consent","Yes","Opt in","I agree"]),   # applicant: consent / I agree
 (r"what is your (current )?age|^your age$|^age$|current age|how old are you|age (range|group|bracket)", ["50-59","50 - 59","50 to 59","50-54","50 - 54","45-54","50+","50 or older","Over 50","40+","40 or older","35+","35 or older","Over 35","I don't wish to say","Prefer not to say","I don't wish to answer","Prefer not to answer","Decline to self-identify","Decline"]),   # applicant: age 50; coarse bands ("35+") are the same fact, else decline like other self-ID questions
 (r"(40|forty) (years (of age|old) )?or older|over (the age of )?(40|forty)|at least (40|forty)", ["Yes","yes"]),   # applicant: age 50
 (r"based out of our (nyc|new york)|(nyc|new york) (headquarters|hq|office).{0,80}(situation|describes)|relocate to (nyc|new york)", ["I'm not in NYC yet, but I'm able and willing to relocate within 3 months of starting.","willing to relocate","able and willing to relocate","Yes","yes"]),   # applicant: will move to NYC
 (r"geographical requirements", ["I can be based in the US where I do not need visa support"]),
 (r"delivered production technical solutions in complex enterprise", ["Yes, and I've led strategic enterprise deployments","Yes, regularly"]),
 (r"knowledge/experience do you have with n8n|experience (do you have )?with n8n", ["I've used other automation tools in current or previous roles"]),
 (r"worked with hands-on in production", ["REST or GraphQL APIs","OAuth/OIDC or other authentication/authorization patterns","Webhooks or event-driven architectures","Data transformation/mapping between systems","Queues, messaging, or asynchronous processing","Custom connectors, nodes, plugins, or SDKs"]),
 (r"experience building reusable integrations", ["I've owned reusable integration frameworks or similar platform capabilities","I've built reusable integrations used across multiple teams/customers"]),
 (r"countries where we cannot have|all-remote .{0,60}(country|countries)", ["I am authorized to work in the country due to my nationality."]),
 (r"status that allows you to work and live", ["I am a citizen / permanent resident of the country where I plan to live & work from."]),
 (r"authori[sz]ed to (reside and )?work in the country", ["Yes","yes"]),
 (r"based in san francisco or open to relocating", ["San Francisco based","San Francisco","Bay Area"]),   # lives in Santa Clara (Bay Area)
 (r"hear about trm", ["I have read and understand the expectations of working at TRM. I understand this is a high intensity, high ownership environment, and I wish to be considered for a role with these expectations."]),
 (r"employment may be contingent upon|confirm (my|your) understanding", ["I confirm my understanding.","I confirm","Yes"]),
 (r"sharing this information is optional.{0,80}people operations", ["No","no"]),
 (r"long hours .{0,30}performance culture|strong performance culture", ["Yes","yes"]),
 (r"joined a company at an early stage|founding engineer or one of the first engineering hires", ["Yes","yes"]),   # co-founder of Motocho and Hyperion AI
 (r"manage(d)? a platform ?(/|or) ?service team", ["Yes","yes"]),
 (r"do you use ai tools in your (professional|personal|daily|everyday|work)", ["Yes - regularly","Yes, regularly","Yes"]),
 (r"consider yourself to be trans|transgender", ["I prefer not to answer","Prefer not to answer","I prefer not to say","Decline to self-identify","I don't wish to answer","Decline to Answer","Decline to answer","I decline to answer"]),
 (r"(currently|previously) .{0,20}engaged with .{0,60}(employee|affiliate)", ["No","no"]),
 (r"(located|based|reside|residing|live|living) in (north america|the americas|the us or canada|us or canada|canada or the (us|united states))", ["Yes","yes"]),
 (r"authori[sz]ed? .{0,40}without (company |employer |visa |any )?sponsorship|without (company |employer |visa )?sponsorship|legal(ly)? authori[sz]ation to work in the (us|u\.s\.|united states)", ["Yes","yes"]),   # US citizen: authorized without sponsorship
 (r"(require|need|will you .{0,30}require) .{0,30}(work authori[sz]ation|visa|sponsorship|immigration)", ["No","no"]),   # US citizen: will never require work authorization / sponsorship (Wellfound's standard question)
 (r"^(?!.*(san francisco|bay area|\bsf\b|palo alto|mountain view|sunnyvale|san jose|santa clara|menlo park|redwood city|san mateo|oakland|emeryville|berkeley|fremont|newark,? ca|cupertino|milpitas|burlingame|foster city|san carlos|los gatos|new york|\bnyc\b|manhattan|brooklyn|los angeles|remote)).*((in[- ]person|in (the|our|an?) (\w+ )?(office|hq|headquarters)|in[- ]office|on[- ]?site|hybrid|days? (a|per) week|times (a|per) week|commut).{0,200}\b(charlotte|nashville|dallas|fort worth|plano|frisco|irving|austin|houston|san antonio|denver|boulder|chicago|boston|seattle|bellevue|redmond|atlanta|alpharetta|salt lake|lehi|phoenix|scottsdale|tempe|raleigh|durham|cary|pittsburgh|philadelphia|washington,? d\.?c|arlington|reston|mclean|herndon|columbus|detroit|ann arbor|minneapolis|st\.? louis|kansas city|miami|tampa|orlando|jacksonville|portland|san diego|irvine|charleston|richmond|indianapolis|cincinnati|cleveland|baltimore|jersey city|hoboken|newark,? nj|princeton|stamford|hartford|providence|milwaukee|omaha|louisville|memphis|new orleans|oklahoma city|tulsa|albuquerque|boise|las vegas|sacramento|knoxville|chattanooga|johnson city|goodlettsville)\b|\b(charlotte|nashville|dallas|fort worth|plano|frisco|irving|austin|houston|san antonio|denver|boulder|chicago|boston|seattle|bellevue|redmond|atlanta|alpharetta|salt lake|lehi|phoenix|scottsdale|tempe|raleigh|durham|cary|pittsburgh|philadelphia|washington,? d\.?c|arlington|reston|mclean|herndon|columbus|detroit|ann arbor|minneapolis|st\.? louis|kansas city|miami|tampa|orlando|jacksonville|portland|san diego|irvine|charleston|richmond|indianapolis|cincinnati|cleveland|baltimore|jersey city|hoboken|newark,? nj|princeton|stamford|hartford|providence|milwaukee|omaha|louisville|memphis|new orleans|oklahoma city|tulsa|albuquerque|boise|las vegas|sacramento|knoxville|chattanooga|johnson city|goodlettsville)\b.{0,200}(in[- ]person|in (the|our|an?) (\w+ )?(office|hq|headquarters)|in[- ]office|on[- ]?site|hybrid|days? (a|per) week|times (a|per) week|commut))", ["No","no"]),   # 2026-11-18 Palmetto: a remote-listed role whose form asked for 4 days a week at the Charlotte HQ got "Yes" from the generic in-person rule below; the applicant works remote, SF Bay Area or NYC only
 (r"(5|five) days? (per|a|each) week|five days a week|5 days/week|(5|five)[- ]days? (on-?site|in[- ]office|in[- ]person)", ["Yes","yes"]),   # applicant: any work mode in the Bay Area (NYC on-site roles are filtered out before applying)   # applicant: no fully on-site 5-day roles
 (r"engineering blog|influence your decision|how much did .{0,60}influence", ["3 = Neutral","Neutral","3","Moderate","4 = Moderate"]),   # marketing-attribution scale questions
 (r"level of experience with (ai|llm|genai|generative ai|ai tools|coding assistants)|experience with ai (tools|coding)|proficien(cy|t) with ai|how (often|much) do you use ai", ["4 - Cross-functional","Cross-functional","Expert","Advanced","Extensive","Daily","Every day","Power user","5","4"]),   # AI-tooling experience scale (not an AI-disclosure question)
 (r"personally built|built and (operated|shipped|deployed)|(built|shipped|deployed|operated) .{0,30}(ai agent|agentic|llm|ml model|machine learning).{0,30}(production|in prod)|production (ai|ml|llm|agent)", ["Yes","yes"]),   # hands-on AI/agent production experience
 (r"grow into (greater )?leadership|developed? another (engineering )?leader|helped another engineer|grow(n)? (an engineer|engineers) into|promoted .{0,30}(engineer|report)s? (to|into)", ["Yes, I developed an engineer into","Yes, I coached","Yes, I have","Yes","yes"]),   # has grown engineers into leads/managers (CTO, Chief Architect)
 (r"partner(ed|ship)? with product|collaborat\w* with product|co-?own(ed)? product|work(ed)? with product (teams|managers)", ["I co-owned product direction","Co-owned","I regularly collaborated","Regularly","Yes"]),   # co-founder/CTO: co-owned product direction
 (r"formal(ly)? (people |line )?manag|people management experience|formal manager", ["I have been the formal manager","Formal manager","I have managed","Yes","yes"]),   # has been the formal manager of engineers
 (r"accommodation|assistance to participate|reasonable adjustment", ["No, I do not require","No, I do not","No","no"]),   # no accommodation needed
 (r"how often did you (interact|work|meet|communicate)|how frequently .{0,40}(stakeholders|customers|clients)|interact directly with (non-technical|customers|clients|stakeholders)", ["Daily","Every day","Weekly"]),   # CTO/co-founder: daily stakeholder contact
 (r"coordination hours|core (working )?hours|available for meetings|impromptu communication|overlap(ping)? hours", ["Yes","yes"]),
 (r"headquartered in .{0,40}(mountain view|san francisco|palo alto|menlo park|sunnyvale|san jose|santa clara|redwood city|san mateo|oakland|berkeley|bay area|cupertino|foster city|burlingame|los altos|campbell|milpitas)", ["Yes","yes"]),   # applicant lives in Santa Clara
 (r"authori[sz]ed to (to )?work|allowed to work in the (us|u\.s\.|united states)|lawfully in the united states", ["Yes","yes"]),
 (r"client-?facing|customer-?facing", ["Yes","yes"]),
 (r"active interview process|currently interviewing elsewhere|other interview processes", ["Yes","yes"]),
 (r"min(imum|\.)? (bs|b\.s\.|bachelor)|bachelor.{0,20}computer science|bs in computer science", ["Yes","yes"]),
 (r"frequent travel|requires? .{0,20}travel", ["Yes","yes"]),
 (r"able to work in the location listed|work (in|from) the location (listed|for this role)", ["Yes","yes"]),
 (r"currently interviewing or actively being considered for a role at|being considered for (another|a) role at", ["No","no"]),
 (r"where in the americas|which region .{0,20}americas", ["USA","United States","US"]),
 (r"on[- ]?call\b", ["Yes","yes"]),
 (r"heard of .{0,30} before applying|heard of us before", ["Yes","yes"]),
 (r"contact your .{0,30}employers?", ["Yes","yes"]),
 (r"^(?!.*\b(?:laid[- ]off|lay-?offs?|not (?:been )?renewed|non-?renewal|eliminated)\b).*(ever been fired|asked to (resign|leave)|terminated from (a|any) (job|position|previous))", ["No","no","Never"]),   # applicant 2026-12-30: No
 (r"essential functions of (this|the) job|with or without reasonable accom", ["Yes","yes"]),
 (r"authori[sz]ed to be employed", ["Yes","yes"]),
 (r"rate .{0,40}position in ai|compared to other tech companies", ["Excellent","4 - Among the leaders in the industry","Among the leaders in the industry","4"]),   # applicant: "Excellent"
 (r"current .{0,25}customer or employed by|are you a current .{0,20}customer", ["No","no"]),
 (r"portfolio of ml models across the payments|payments lifecycle", ["Yes","yes"]),   # applicant: yes
 (r"location would you be interested in working|which (office|location) .{0,40}(days|week)|(3|three) days/?week", ["San Francisco","SF","San Francisco Bay Area","Bay Area"]),
 (r"athlete|esports? (competitor|player)|professional (gamer|player)|participate in (games|contests)", ["No","no"]),
 (r"proof of (employment |work )?authori[sz]ation|employment authori[sz]ation|provide (proof|documentation) .{0,30}(eligib|authori)", ["Yes","yes"]),
 (r"(EST|EDT|ET|Eastern|PST|PDT|PT|Pacific|CST|Central|MST|Mountain)\b.{0,30}(business )?hours|work (in|during) .{0,20}(time ?zone|hours)|overlap with .{0,30}(hours|time ?zone)", ["Yes","yes"]),   # remote: works any US business hours
 (r"credentialed|been a (client|patient|provider|therapist|customer) of|used our (product|service|platform) as a", ["No","no"]),   # never a provider/client of the hiring company
 (r"immediate family|relatives? (who )?(work|employed)|family members? (who )?(work|employed)|debarred|excluded by the OIG|convicted|felony|criminal|non-?compete|conflict of interest|restrictive covenant", ["No","no"]),   # compliance questions: none apply
 (r"are you ready|ready to (take|do|complete|go through|participate)|actively involved in product development|technical (portion|assessment|interview|screen|take-?home|challenge)|hands[- ]on (coding|technical)|comfortable (writing|with) code|still (write|writing) code|willing to (code|write code)", ["Yes","yes"]),   # hands-on leader: yes to technical interviews
 (r"^location( \(city\))?$|^(current |your |home )?location$|^city$", ["Santa Clara, California, United States","Santa Clara, CA","California, United States","United States","Santa Clara, California","Santa Clara County, California"]+_REGION),   # applicant (2026-10-04): take whatever the place picker offers - city first, else California/United States (some pickers only suggest regions)
 (r"^(what is )?(your )?(current )?work (status|authori[sz]ation status)\??\*?\s*$", ["US Citizen","U.S. Citizen","United States Citizen","US Citizen / Permanent Resident","U.S. Citizen or Permanent Resident","Authorized to work in the US","Authorized to work in the U.S."]),   # Lever "Work Status" (Oct 23): US citizen, never "Decline To Self Identify"
 (r"select your (current )?location|your current location|which (hub|location|city|metro) (are you|is closest|do you)|where (are|do) you (currently )?(based|live|located|reside)", ["San Francisco Bay Area","SF Bay Area","Bay Area","San Francisco","San Jose","Santa Clara","Bay Area, CA","California","US - CA","US-CA","US – CA","US — CA","USA - CA","US - California","USA - California","United States - California","US (California)","Remote, United States","Remote - United States","Remote (US)","US Remote","United States","United States of America","USA","U.S.A.","U.S.","US","North America","Northern America","Americas","AMER","US - Other","US-Other","US – Other","USA - Other","United States - Other","Other US state","Other (US)","Remote","Outside of","Outside the","Other location","Elsewhere","Other","None of the above"]),
 (r"sponsor", ["No","no"]),
 (r"interviewed (?:with|at|for|here|by)\b.*before|\bapplied (?:to|for|with|at|here)\b.*\bbefore|previously (?:applied (?:to|for|with|at|here)\b|interviewed)", ["No","no"]),   # fallback only: the log answers first (prior_rules)
 (r"(based|located) in (nyc|new york)( city)?\b.{0,120}(which|what) (best )?describes your (current )?situation", ["I am open to relocating to NYC.","open to relocating","willing to relocate"]),   # Cloaked 10-21: local / open to relocating / not open; the applicant will move to NYC (relocation text rule)
 (r"in[- ]person|open to working|come into the office|days? (a|per) week|times (a|per) week|commit to being in|being in (one of )?(these|our|the) offices?|days (from|in|at) (one of )?our office|office hub", ["Yes","yes"]),
 (r"understand that .{0,40}(may )?use ai|company may use ai|we (may )?use ai|ai tools to assist in the (application|interview)", ["Yes","I understand","I acknowledge","Acknowledge"]),
 (r"how (do )?you use ai|use ai tools today|describes (how )?you use ai|your (use|usage) of ai tools|ai (proficiency|fluency)", ["I design or automate workflows with AI","I regularly use AI tools","I have experimented with AI tools","Advanced","Expert"]),
 (r"ai agent (applying|submitting)|applying on behalf of (a|the) candidate|automated (agent|applicant|submission)", ["Yes","yes","Yes, I am an AI agent applying on behalf of a candidate"]),   # an automated agent fills and submits these forms for the applicant, who said AI is used (2026-10-07): Yes is the true answer
 (r"are you an ai", ["__ASK__"]),   # an employer asking whether an AI agent is applying: the applicant answers this, never the filler
 (r"ai policy|(did|have) you use(d)? (any )?ai|without (the use of )?(any )?ai|no ai (assistance|tools)|ai.{0,20}(was|were) not used|(did not|didn't|have not) use.{0,20}ai|used? ai (to|in|for) (this|the|your|my) application|ai assistance", ["__ASK__"]),
 (r"^\s*department\s*[:?]?\s*$|which department|department (are you|of interest|you are applying)|preferred department|department\b.{0,20}(applying|interest)", ["Engineering","Software Engineering","Software","Technology","R&D","Research and Development","Product & Engineering","Engineering & Product","Tech","Data"]),   # department picker: the applicant applies to software engineering roles
 (r"common access card|\bcac\b", ["No, I have never","No, I do not","No","Never","I have never"]),   # no CAC
 (r"security clearance|active clearance|hold (an? )?(active )?clearance|clearance (level|status)", ["None","No clearance","I do not have","I do not currently","Not applicable","N/A","No","None of the above"]),   # applicant holds no clearance (menu may lack a plain No)
 (r"^\s*office\s*[:?]?\s*$|^(preferred |home |primary |which |select (an? |your )?)?office( location)?\s*[:?]?\s*$|office (would you|do you) (prefer|want|like)|which (of our )?offices?", ["Palo Alto","San Francisco","Bay Area","Menlo Park","Mountain View","Sunnyvale","San Jose","Redwood City","Santa Clara","Remote","Remote - US","US Remote","New York","New York City","NYC","New York, NY"]),   # office picker: Bay Area office, else Remote
 (r"(what |which )?region (do you|are you|you).{0,30}(reside|based|located|live|work)|your region|region of residence|^\s*region\s*[:?]?\s*$", ["North America","NA","United States","US","USA","Americas","AMER"]),   # region picker
 (r"production experience with|years? of production experience|experience (shipping|building) production", ["I have 2 or more years","I have 2 or more","2 or more years","2+ years","More than 2 years","Yes"]),   # 25+ years of production software experience
 (r"authored technical plans|technical (design )?(plans|specs|documents) for|independently (authored|led|designed|owned)|written (technical|design) (plans|docs)|driven .{0,40}(initiatives|projects) spanning", ["Yes","yes"]),   # has authored cross-team technical plans
 (r"(salary|compensation|pay) range (meet|work|align|acceptable)|does the (salary|compensation|pay) range", ["To be determined","Yes","yes","Open to discussion"]),   # no fabricated salary numbers: the range is to be discussed
 (r"experience partnering with|partnering with (product|design|engineering)|cross-functional (partnership|collaboration) experience|working with (product|design) (partners|teams)", ["I have independently","Independently","I have led","I have extensive","Extensive","Yes"]),   # has independently led cross-functional work
 (r"basis of your right to work|right to work in (the )?(country|united states|us|usa)|legal (basis|status) (to|for) work|confirm .{0,30}right to work", ["I have the right to work","I have the right","Authorized to work","I am authorized","Citizen","Yes"]),   # US-authorized, no sponsorship; MUST precede the generic Yes/No work-auth rule below (first match wins)
 (r"local to .{0,40}(bay area|san francisco|\bsf\b|silicon valley|san jose|santa clara|peninsula|south bay)|(based|located|reside|live|living|residing) (in|near|within) .{0,40}(bay area|san francisco|\bsf\b|silicon valley|san jose|santa clara|peninsula|south bay)|(bay area|san francisco|silicon valley)[- ]based|commut(e|ing) (distance )?to .{0,40}(bay area|san francisco|\bsf\b|san jose|santa clara|sunnyvale|mountain view|palo alto|menlo park|redwood city|oakland|berkeley|fremont)", ["Yes","yes","Yes, I am local","I am local","Yes - I live in the Bay Area"]),   # applicant lives in Santa Clara, CA (SF Bay Area)
 (r"^(?!.*\b(require|need)\w*\b.{0,40}\b(support|sponsor\w*|assistance)\b.{0,60}\b(obtain|maintain|keep|secure|authori[sz]ation|permit|visa)\b).*?(?:authori[sz]ed to (lawfully |legally )?work|lawfully work|authori[sz]ation to work|legally (able|eligible|authorized)|work authori[sz]ation|eligible to work|right to work|employment eligibility)",["Yes, without company sponsorship","Yes, without sponsorship","Yes - without sponsorship","Yes, I do not require sponsorship","Yes","yes","Can work for any employer","Any employer","I am authorized","Authorized","U.S. Citizen","US Citizen","Citizen"]),
 (r"currently an? .{0,60}(employee|contractor|intern)\b|current(ly)? (employee|contractor) of|employed by .{0,40}(currently|now|today)|(ever|previously|formerly) been (an? )?(employee|contractor|intern|employed)", ["No","no"]),   # not a current or former employee of the hiring company
 (r"experience with (aws|gcp|azure|the cloud|cloud (platforms|infrastructure)|kubernetes|terraform)|describe your (level of )?experience (with|in)", ["Both hands-on","Both","Hands-on experience operating","Hands-on","Expert","Advanced","Extensive","Very experienced","10+ years","5+ years"]),   # hands-on and led teams
 (r"\bFINRA\b|series (7|24|27|63|65|66|99)\b|securities licen[sc]e", ["No","no"]),
 (r"(taiwan|chin(a|ese)|india|indian|canad(a|ian)|mexic|korea|japan|uk|british|german|french|israel|singapore|brazil|european|eu|foreign|other) (citizen|national|passport)|citizen of (?!(the )?(u\.?s|united states|america))", ["No","no"]),   # US citizen only
 (r"citizen", ["Yes","U.S. Citizen","US Citizen"]),
 (r"^(?!.*(indicate|select|provide|enter|choose|which|what)\b.{0,25}\bstate\b).*(reside|live|based|located|living) in the (united states|u\.?s\.?a?\b|usa)", ["Yes","yes"]),
 (r"(?=.*(san francisco|bay area|california|santa clara|san jose|palo alto|silicon valley|united states|\bu\.?s\.?a?\b))(currently |are you |do you )?(located|based|residing|reside|live|living) (in|within|near)", ["Yes","yes","I currently live","I live in"]),   # the applicant lives in Santa Clara, CA
 (r"(within|in) (a )?(reasonable |easy )?commut\w* (distance|range)( of| to| from)?( our| the)?( \w+)?( office in)? (new york|nyc|manhattan|brooklyn)|(new york|nyc|manhattan)\b.{0,40}\bwithin (a )?commut\w* (distance|range)", ["No, but I am willing to relocate","No, but willing to relocate","No - willing to relocate","willing to relocate","No","no"]),   # 2026-11-18 audit: The Weather Company (10-29) got "Yes" from the generic commute rule and Pontera (11-03) "Yes, I currently live in the NYC area" - the applicant lives in the SF Bay Area and relocates for NYC hybrid roles
 (r"(?!.*(san francisco|bay area|california|santa clara|san jose|palo alto|silicon valley|san ramon|pleasanton|dublin, ca|walnut creek|concord, ca|livermore|hayward|san leandro|union city|campbell|los gatos|saratoga|belmont|san bruno|millbrae|daly city|alameda|richmond, ca|emeryville|novato|san rafael|half moon bay|danville|lafayette, ca|morgan hill|gilroy|newark, ca|united states|north america|\bu\.?s\.?a?\b|the country|this country|the listed location|the location (of|for) this|where this (role|position|job)))(currently |are you |do you )?(located|based|residing|reside|live|living) (in|within|near) (?!(a |the |our )?(live )?(production|prod\b|staging|beta|market|marketplace|wild|app stores?|play store|customer|while\b|when\b|during\b|if\b|order to|and\b|or\b))", ["No","no"]),   # any other named place (NYC, Chicago, Taipei, ...): the applicant is in Santa Clara, CA
 (r"currently live (in|or)|live (in|near) (this |the )?(job|role|position)|live or (are you )?willing to relocate", ["I currently live in this job's location","I currently live","I live in","Yes, I live","I am willing to relocate","Willing to relocate","Yes"]),
 (r"relocat\w*\s+(to|near|within)\b(?!.{0,80}\b(new york|nyc|manhattan|brooklyn|los angeles|san francisco|bay area|silicon valley|california|san jose|santa clara|palo alto|mountain view|sunnyvale|menlo park|redwood city|san mateo|oakland|fremont|cupertino|milpitas|south san francisco|foster city|burlingame|berkeley|emeryville|pleasanton|san ramon|walnut creek|san carlos|belmont)\b)", ["No","no"]),   # applicant: lives in the SF Bay Area and relocates only for NYC / LA hybrid roles; a named other city (WellSky: Overland Park, KS) is No
 (r"(require|need|requesting|request)\b.{0,30}relocation (assistance|package|support|benefits?|reimbursement)|relocation (assistance|package|support|reimbursement) (required|needed)", ["No","no"]),   # Bay Area resident; no relocation package needed
 (r"relocat", ["Yes","yes"]),
 (r"remote|hybrid|on-?site|in[- ]office|work from|commut", ["Yes","yes","Hybrid","Remote"]),
 (r"\bpronouns?\b", ["He / Him","He/Him","He/him","He, him","He"]),
 (r"(customer|client|dealer|vendor|supplier|distributor|reseller|consignor|grader|submitter)s? (or|and|/) (an? )?(customer|client|dealer|vendor|supplier|distributor|reseller|consignor|grader|submitter)s?\b.{0,30}\b(associated|affiliated|connected|involved) with|are you an? (current )?(dealer|vendor|supplier|distributor|reseller|consignor)\b|(associated|affiliated) with .{0,80} as an? (customer|client|dealer|vendor|supplier)", ["No","no"]),   # conflict-of-interest questions (Collectors 10-08 and 10-20: "Are you a customer or dealer associated with PSA, PCGS, WATA, or SGC?" got the product-user Yes below)
 (r"have you (ever )?used|are you a (current )?(user|customer)|used (our|the) (product|app|platform)", ["Yes","yes"]),
 (r"FHIR|HL7|CCDA|HIPAA|\bPHI\b|\bEHR\b|EMR\b|healthcare partner|ICD-?10|CPT codes|claims data|payer", ["Yes","yes"]),   # applicant: has healthcare experience
 (r"clinical|medical device|\bFDA\b|GxP|pharma", ["No","no"]),   # clinician / device / pharma work is not in the applicant's background
 (r"previously,? (applied|worked|employed)|currently,? (or have you|work|employed)|currently employed by|worked (for|at) .* before|have you (ever )?worked (at|for)|worked at .*(employee|contractor|consultant)|former .{0,30}employee|current .{0,30}employee|current or former|former or current|ever (worked|been employed)(?! (with|on|in|using|across|alongside|as an? (engineer|developer|architect|lead|manager))\b)|(previously|ever) been employed|been employed (at|by|with)",["No","no","I have not previously been employed","I have not been employed","I have not worked","have not worked","I have never worked","have never worked","have not been","Never worked","Never","None of the above","Not applicable","N/A"]),
 (r"(certified|certification|certificate)s?\b.{0,80}(salesforce|apex|sap|abap|servicenow|workday|netsuite|dynamics 365|aws|azure|gcp|google cloud|kubernetes|cka|ckad|pmp|scrum|cissp|comptia)|(salesforce|servicenow|sap|workday|aws|azure|gcp|kubernetes)\b.{0,40}(certified|certification)", ["No","no","None"]),   # credentials are not claimed (no certifications on the applicant's resume)
 (r"(experience|worked|work(ing)? with|proficien\w*|familiar\w*|expertise|hands-on|used|built|developed|certified).{0,80}(?<![a-z0-9])(salesforce|apex|sap|abap|servicenow|workday (hcm|financials|integrations?)|netsuite|dynamics 365|unity|unreal|game engine|swiftui|ios development|android development|kotlin|php|laravel|ruby on rails|epic (ehr|systems)|cerner|hl7|verilog|vhdl|systemverilog|rtl design|plc|autocad|solidworks|cobol|mainframe|sharepoint|power bi|tableau developer|figma|neo4j|graph database|cypher|mongodb|dynamodb|snowflake|dbt|looker|react native|angular(js)?|vue(\.?js)?|next\.?js|svelte)(?![a-z0-9])", ["Yes","yes"]),   # not on the resume: answer honestly   # applicant (2026-10-08): Yes to all technical questions
 (r"^(?!.*(veteran|military|armed forces))(have you (ever )?(worked|built|owned|operated|led|designed|managed|shipped|deployed|architected|scaled|mentored|hired|delivered|run|written)|.*experience (with|in|building|leading|managing|designing)|.*are you (comfortable|experienced|familiar|proficient)|.*do you have (hands-on )?experience|.*have you (previously )?(held|been in|served as))", ["Yes","yes"]),
 (r"transgender", ["No","no","I don't wish to answer","Decline","Decline to Answer","Decline to answer","I decline to answer"]),
 (r"sexual orientation|lgbtq", ["I don't wish to answer","Decline To Self Identify","Decline","Prefer not to say","Prefer not to answer","I choose not to respond","I choose not to answer","Heterosexual","Straight","Decline to Answer","Decline to answer","I decline to answer"]),   # CSAA (10-23) words its decline "I choose not to respond"
 (r"first.generation", ["I don't wish to answer","Decline","Prefer not","No","no"]),
 (r"gender|sex\b|\bmale\b|female|\bman\b|woman", ["Male","Man","Prefer not to say","Prefer not to answer","I prefer not to say","I prefer not to answer","Prefer not to disclose","I don't wish to answer","I do not wish to answer","Decline to self-identify","Decline to answer","Cisgender man","Cis man","Cis-gender man"]),
 (r"programming language|language\(s\)|which language|coding language", ["Either","Both","Python","Go"]),
 (r"start (date )?month|^from month", ["January"]),
 (r"end (date )?month|^to month", ["June","Jun","06","6"]),   # 2027-01-02: Hyperion AI ran from 01/2023 to 06/2026 (applicant 2026-12-21); this rule still said September
 (r"start (date )?year|^from year", ["2023"]),
 (r"end (date )?year|^to year", ["2026"]),
 (r"metropolitan area|metro area|closest to your (city|residence|home)|nearest (city|metro)|city of residence", ["San Jose, California","San Jose, CA","San Jose","Santa Clara","San Francisco, California","San Francisco, CA","San Francisco","Sunnyvale","Oakland"]),
 (r"cities .{0,30}available|available to work in|which (cities|locations)|what cities|preferred cit", ["San Francisco","New York","Remote","Any","Open to any"]),
 (r"languages? (you|do you) (speak|are proficient)|select all the languages|languages? .{0,20}proficient|spoken languages?|fluent in", ["English","Python","Go"]),
 (r"(which|what) (departments?|teams?|functions?|areas?) (are|would) you (be )?interested in|departments? of interest", ["Engineering","Software Engineering","Technology","Engineering & Technology","Product & Engineering","Data Science","Data","Research & Development","IT"]),
 (r"office location|preferred (office|location|hub)|which office|office (would|do|will) you|closest office|nearest office",["Menlo Park","San Francisco","Santa Clara","Sunnyvale","Mountain View","Palo Alto","San Jose","Bay Area","California","Remote","New York"]),
 (r"\brace\b|racial|ethnic(ity)?\b(?!.*hispanic or latino\?$)|which (best )?describes? your (race|ethnicity)", ["I don't wish to answer","Do not wish to identify","I do not wish to identify","I do not wish to answer","Decline to State","Decline to state","Decline To Self Identify","Decline to self identify","Decline to self-identify","I choose not to disclose","Choose not to disclose","I prefer not to disclose","Prefer not to disclose","I choose not to self-identify","Not disclosed","Decline","Prefer not to say","Prefer not to answer","I do not wish to answer","I don't wish","Asian: Indian","Asian - Indian","Asian Indian","Asian or Indian Subcontinent","Asian (Indian)","South Asian","Asian","Asian (Not Hispanic or Latino)","Asian or Asian American"]),   # applicant: Asian (Indian) where no decline option exists; never a bare "Indian" (would match American Indian)
 (r"^(?!.*\b(race|racial|ethnicity)\b).*(hispanic|latino)", ["No","I am not Hispanic or Latino","Not Hispanic or Latino"]),   # only the stand-alone Hispanic/Latino question; a Race select is declined above (a substring match once picked 'White (Not Hispanic or Latino)')
 (r"golden record|master data management|\bMDM\b|data governance (lead|owner)|chief data officer", ["No","no"]),   # not in the applicant's background: answer honestly
 (r"support of .{0,40} to maintain (that |your )?(work )?authori[sz]ation|maintain (that |your )?(work )?authori[sz]ation|visa support|immigration support", ["No","no"]),
 (r"how much notice|notice period|notice do you (require|need)", ["Immediate","Immediately","None","No notice required","Less than 1 week","1 week","2 weeks","Two weeks","Less than 2 weeks","Less than 1 month"]),   # applicant: two weeks' notice
 (r"(compensation|salary|pay) (parameters|range|details|package) (align|aligns|fit|fits|work|works) (with|for) (your|you)|compensation is standardi[sz]ed|comfortable with the (salary|compensation|pay)|salary (range |band )?(is )?non-negotiable|salary being offered|within (the|this) (salary|compensation|pay) range|acceptable to you|expectations? (align|aligned|fit|fall) with(in)? the (salary|compensation|pay)|(listed|posted|stated) (salary|compensation|pay)( range)? (meet|meets|match|fit)|(salary|compensation|pay|expectations?) (fall|falls|fit|fits) with(in)? (our|the|this) (estimated |posted |listed )?(salary |pay |compensation )?range|(salary|compensation|pay) range (listed|posted|in the job)", ["Yes","yes","I understand","Yes, I understand"]),   # applicant: salary is not a filter
 (r"(directly |previously |ever )?managed (a |an )?(team|engineers|people|direct reports|software)|people manag|managed (software|ml|ai) engineers|have you (been|served as) (a |an )?(engineering |people )?manager", ["Yes","yes"]),
 (r"(willing|able|open|available)[^.?]*travel|travel (twice|once|up to|\d+ ?%|a quarter|per (month|quarter|year))|travel requirement", ["Yes","yes"]),
 (r"export control|u\.?s\.? person|\bITAR\b|\bEAR\b(?! about)|\(EAR\)", ["U.S. Citizen","US Citizen","U.S. citizen or national","I am a U.S. person","Yes","A"]),   # US citizen: option A on lettered export-control lists
 (r"veteran|military|armed forces", ["I do not identify as a protected veteran","do not identify as a protected veteran","I am not a veteran","Not a Veteran","Not a veteran","I am not a protected veteran","I AM NOT A VETERAN","No military service","I have not served","I have not been part of","Never served","I have never served","No military connection","No","Decline To Self Identify","I don't wish to answer","I do not wish to self-identify","Prefer not to say"]),
 (r"disabilit", ["No, I do not have a disability","No, I don't have a disability","No","I do not have a disability","I don't wish to answer"]),
 (r"18\+|18 (years|or older)|age of 18|over 18|at least 18", ["Yes","yes"]),
 (r"subject to (any )?(employment (agreement|restriction|contract|covenant)|non-?compete|restrictive|post)|post-?employment restriction|restrictive covenant|non-?solicit|bound by (a|any) (non-?compete|agreement)", ["No","no","None"]),
 (r"\bsms\b|whatsapp|text message|receive (communications|updates|marketing|alerts)|marketing communications|newsletter|opt.in|stay up to date|keep me (updated|informed)|job alerts|similar jobs|careers content", ["No","no"]),
 (r"background check|drug|non-?compete|agreement|acknowledge|certify|consent|privacy|terms|policy|subscribe|agree|gdpr|disclosure|notice",["Yes","I agree","I acknowledge","I consent","Consent","Confirmed","Confirm","I have read","Acknowledge","Agree","Accept","yes"]),
 (r"how did you (first |initially )?(hear|learn|find out)|how did you find (?:out )?about|how did you find (this|the|our) (position|role|job|opportunity|posting)|heard? about|learn about|find out about|(?<!open[- ])(?<!data )\bsource\b(?! (?:code|control|of (?:truth|funds|income)))|_source", ["LinkedIn Job Posting","LinkedIn Job Post","LinkedIn Jobs","LinkedIn Job Board","LinkedIn","Linkedin","Social Media - LinkedIn","LinkedIn (job posting)","Job Board","Job Boards","Online Job Board","Job board","Job Posting","Job Post Site","Online job posting","Social Media","Social Network","Other","Other/Not Listed"]),   # the real source (applicant, 2026-10-07): LinkedIn; else a generic job board / social / Other - never the company website
 (r"(undergrad\w*|bachelor\w*|degree).{0,80}(us|u\.s\.|united states|american) (university|college|school|institution)", ["No","no"]),   # degree is from the University of Madras (India)
 (r"^(?!.*\b(family|relatives?|relationship|conflicts?|commitments?|currently (enrolled|attending)|current(ly)? (a )?student|are you (a )?student|parents?|scholars?|teachers?|teaching|faculty|employees?|worked|work for|alum(na|nus|ni)?|partner|sponsor|volunteer)\b).*(school|university|college)", ["University of Madras","Other","School Not Listed","Other Institution","Madras University","Other School","Not Listed"]),   # never a partial match on some other university's name
 (r"discipline|major|field of study", ["Computer Science","Computer Engineering","Engineering","Other"]),
 (r"degree|education|highest level", ["Bachelor of Engineering","Bachelor's Degree","Undergraduate/Bachelor's degree","B.E.","BE","Bachelor of Technology","B.Tech","Bachelor of Science","Bachelor's","Bachelors","Bachelor","BS/BA","BA/BS","B.S./B.A.","BS","B.S.","Bachelor of Science","College Degree","4-year degree","Four-year degree","University degree","Bachelor degree","Bachelors degree","Bachelor\u2019s degree","Bachelor"]),
 (r"(second job|outside (business|employment|activit)|other employment|side business|own business).{0,200}(will continue|continue to|continue if|like to continue|want to continue|wish to continue|plan to|planning to|intend to|while employed|during (your |the )?employment)|(will continue|plan to|intend to).{0,120}(second job|outside (business|employment|activit)|other employment)|(if you (become|are) (employed|hired)|if hired|upon hire|once employed).{0,160}\b(any )?other (business|employment|job|work)\b|will you (be )?(engaged|involved|employed|working).{0,80}\b(any )?other (business|employment|job|work)\b", ["No","no","None"]),   # applicant 2026-12-21 ~05:30Z: "Hyperion AI has already ended on June 2026, so you don't need to worry" -> no outside business / second job / board role kept after hire   # 2026-12-14: whether the applicant would keep an outside business (Hyperion AI) after joining is the applicant's answer (Capital One); None = leave it for the applicant
 (r"(serve|serving|sit|sitting|seat|member\w*|plan(ning)? to (join|serve)|intend to (join|serve)|currently (serve|sit|hold)).{0,80}board of directors|board of directors.{0,100}\b(for[- ]profit|public|private) (company|companies|entity|organization)", ["No","no","None"]),   # applicant 2026-12-21: no board seats (Micron)
 (r"outside business|advisory|consulting|consultanc|freelance|board (role|membership)|side business|other business|own, operate|provide services to|conflict of interest|moonlight", ["No","no","None"]),
 (r"family member|relative|personal relationship|related to (anyone|any employee|an employee)|know anyone|referred by|were you referred|referred to this", ["No","no","None"]),
 (r"been employed by|employed by .* in the past|(worked|employed|interviewed|applied|contracted|consulted) .{0,60}in the past|in the past .{0,40}(worked|employed|interviewed|applied)", ["No","no","Never"]),
 (r"security clearance|clearance", ["No","None","no"]),
 (r"professional engineer \(pe\)|professional engineer licens|\bpe licens|licensed professional engineer|fundamentals of engineering|\bfe exam\b|engineer[- ]in[- ]training", ["No","no","None"]),
 # --- recurring dropdowns that used to be left for the user (answer-every-question) ---
 (r"years? of (professional |relevant |software |industry |work |engineering )?experience|how many years|years in the (software )?industry", ["25+","25+ years","25","20+","20+ years",">20","20","15+","15+ years",">15","15","10+","10+ years",">10","10 or more","more than 10","10",">9","9+","9","8+","8","7+","7","6+","6","5+","5+ years",">5","5"]),   # 25+ years: take the highest band offered (lists like "<1 ... 9, >9" top out at ">9")
 (r"willing to work (on[- ]?site|in[- ]?(the )?office|from (the|our) office)|work on[- ]?site|onsite (role|position|work)|able to work (on[- ]?site|in[- ]office)|commute to (the )?office", ["Yes","yes"]),   # only Bay Area onsite roles reach this queue (Santa Clara based)
 (r"python (proficiency|experience|skill)|proficien(cy|t) (in|with) python|describe your python", ["Advanced","Advanced — regularly build production solutions or substantial integrations","Expert","Proficient","4","5"]),
 (r"accurately reflect|(information|details) (i|you) (submitted|provided|entered) (is|are) (accurate|true|correct)|my own (employment|work) history", ["Yes","I confirm","Confirm","I agree"]),   # résumé/application accuracy confirmation
 (r"professional languages? spoken|languages? (you )?(speak|are fluent)|fluent languages?", ["English","english"]),
 (r"(currently|previously|ever) (been )?(employed|worked) (by|at|for|with)|former (employee|contractor|associate|team member|staff member|intern|colleague)|are you a former|previously (an? )?(employee|associate|contractor)|have you (ever )?worked (for|at)|employment history (with|at)|rehire|boomerang", ["No","I have never","Never","None","I have not"]),   # never worked for the hiring company ("associate" = employee at some firms)
 (r"date of birth|year (you were )?born", ["I don't wish to say","Prefer not to say","I don't wish to answer","Prefer not to answer","Decline to self-identify","Decline","Prefer not to disclose"]),   # exact birth date is never given: decline (age bands are handled by the age rule above)
 (r"visa", ["No","no"]),
 (r"sanction|embargo|belarus|\bcuba\b|\biran\b|north korea|\bsyria\b|\brussia\b|following countries or regions|restricted (countr|region)", ["No","no"]),
 (r"country", ["United States","United States of America","USA","U.S.","US"]),
 (r"^(?!.*\b(race|racial|ethn\w*|ethin\w*|gender|veteran|disab\w*|pronoun\w*)\b).*(\bstates?\b(?! of (the )?(art|mind))|province)", ["California","CA","Another State in the US","Another state","Other US","Other"]),
 (r"experience with|familiar|proficien|(how many|number of|total|minimum of|at least) (\w+ )?years|years (of|in|with|working|leading|managing|building|hands)|years'? experience|how much (\w+ ){0,4}experience", ["25+ years","25+","20+ years","20+","More than 20 years","20 or more","15+ years","15+","15 +","16+","More than 15 years","15 or more","Over 15","15-20 years","15-20","13+","12+","11+","10+ years","10+","10 or more years","7 or more years","7+ years or more","More than 10 years","10 or more","Over 10","8+ years","8+","8 +","7+","6+","7+ years","6+ years","5+ years","5+","More than 5 years","5 or more","5-10 years","5 - 10 years","Expert","Yes","More than 13 years","More than 12 years","More than 10 years","10+ years","10+","10+ years","10+","8+ years","7+ years","5+ years","5+","4+ years","4+","3+ years","3+"]),
 (r"^(?!.*\b(part[- ]time|contract|temporary|intern)\b).*(interested in|looking for|seeking|open to|want|available for) .{0,20}full[- ]?time", ["Yes","Yes, full-time","Full-time","Full time"]),   # 2026-12-28
]
# ---- work authorization, answered FIRST (applicant 2026-12-18 ~10:05 PM PT: "Update everywhere I do not need any sponsorship, I
# am eligible to work in this country, I am a US Citizen"; the Chrome auto-fill also put wrong answers on Apply Myself forms).
# Facts: U.S. citizen; authorized to work in the US for any employer, never expiring; no sponsorship of any kind (H-1B, TN, O, L,
# green card, OPT/CPT ...) now or in the future; a U.S. person (export control); work-authorization status "U.S. Citizen"; no
# other citizenship. Security clearance unchanged: eligible for one, holds none. Both tables go IN FRONT of TEXT_RULES /
# CHOICE_RULES (end of this block), so no broader rule ('visa', 'sponsor', 'citizen', a clearance rule ...) answers these
# questions first; ashby_fill/build.py exports the same tables to the browser filler (AKF_AUTH). The rules read the question's
# MAIN ask - its first sentence, after an optional preamble - never the notes after it, so "Candidates who require visa
# sponsorship are not U.S. Persons" (Okta) or "Answer no if you are a U.S. citizen ... or refugee" (F5) cannot flip an answer.
# A question about another country only (Canada, UK, EU ...) is not about the US: not authorized there / would need a visa there
# (the rules below); sanctioned-country lists (Cuba, Iran ...) keep their own rules. Patterns stay lower case: pick() also
# tries a pattern with capitals on the original label, which would get around the lower-case guards.
_WA_F=r"\b(germany|deutschland|uk|u\.k|united kingdom|(?<!new )england|britain|scotland|wales|ireland|canada|canadian|india|israel|netherlands|france|spain|poland|portugal|singapore|australia|new zealand|japan|korea|china|hong kong|taiwan|brazil|(?<!new )mexico|argentina|colombia|switzerland|sweden|norway|denmark|finland|austria|belgium|italy|czechia|czech republic|romania|ukraine|eu|e\.u|european union|europe|emea|apac|latam|uae|united arab emirates|saudi arabia|south africa|philippines|vietnam|indonesia|malaysia|thailand|costa rica|london(?!, (?:ky|oh|on\b))|toronto|vancouver(?!, wa)|montreal|berlin|munich|paris(?!, tx)|amsterdam|barcelona|sydney|melbourne(?!, fl)|bengaluru|bangalore|hyderabad|mumbai|pune|tel aviv|warsaw|krakow|lisbon|zurich)\b"
_WA_US=r"(united states|\bu\.\s?s\b|\busa\b|(?<!latin )(?<!south )(?<!central )\bamerica|\b(the|in|within|across|throughout) us\b|\bus[- ](citizen|person|national|based|work|employ|passport|soil|location|government|compan))"
_WA_HOME=r"(?!(?=[^?]*"+_WA_F+r")(?![^?]*"+_WA_US+r"))"   # the main ask is not about another country only
_WA_NOSANC=r"(?!.*(cuba|\biran\b|north korea|syria|crimea|donetsk|luhansk|(sanctioned|embargoed|restricted) (countr|region|nation)|following (countries|nations|regions)|countries (listed|below|above)|(citizen|national|resident)s? of (any|one) of (the|these)))"
_WA_SUBJ=r"(you|the candidate|the applicant)"
_WA_LEAD=r"(?:[^?]*?[.:,]\s+)?"   # an optional preamble (sentences / a clause, no '?') before the main ask
_WA_STATUSOK=r"(?![^?]*\b(expir\w*|temporary|time[- ]limited|end date|more than one|multiple countr\w*|other countr\w*|additional countr\w*|spouse|dependent|depend\w* on|based on|tied to)\b)(?![^?]*\b(will|would|do|does|shall) "+_WA_SUBJ+r"\b[^?]{0,60}\b(require|need)\w*\b[^?]{0,80}\b(sponsor\w*|visas?)\b)"
_WA_NOREQ=r"(?![^?]*\b(require|requires|required|requiring|need|needs|needing)\b)"   # the main ask is not "do you need / require ..."
_WA_OTHERCIT=_WA_LEAD+r"((are|is) "+_WA_SUBJ+r"\b[^?]{0,30}\bdual (citizen|national)|(do|does|are|is|have|has) "+_WA_SUBJ+r"\b[^?]{0,60}(?<!u\.s\. )(?<!u\.s )(?<!us )(?<!united states )(?<!american )\b(citizen(ship)?|nationalit(y|ies)|passports?|national)s?\b[^?]{0,60}\b(outside|other than|besides|apart from|in addition to|another|other|foreign|second|additional|multiple|more than one)\b|(do|does|are|is|have|has) "+_WA_SUBJ+r"\b[^?]{0,60}\b(another|other|foreign|second|additional|multiple|more than one|dual) (citizenships?|nationalit(y|ies)|passports?|citizen)|\s*(dual|other|additional|second) (citizenship|nationality)s?\s*\??\s*$)"
_WA_IFNOT=r"^\s*(if (no|not)\b|if you are not (a |an )?(u\.?\s?s\.?|us|united states|american) (citizen|person|national))[^?]{0,140}\b(citizen\w*|nationalit\w*|passports?|countr(y|ies)|persons?|status)"
_WA_IFDUAL=r"^\s*if (yes|so|you are a dual|you (hold|have) (an)?other)\b[^?]{0,100}\b(other|another|second|additional|dual|foreign)\b[^?]{0,40}\b(citizen\w*|nationalit\w*|passports?|countr(y|ies))"
_WA_AUTHASK=r"((authori[sz]ed|eligible|permitted|allowed|entitled) to (lawfully |legally )?(work|be employed|accept (full[- ]time )?employment|reside and work|live and work)|(legally|lawfully) (authori[sz]ed|eligible|permitted|able|allowed)|(work|employment|legal|us|u\.?s\.?) (authori[sz]ation|eligibility|rights?)|(legal )?right to (live and )?work|unrestricted (right|authori[sz]ation|work)|authori[sz]ation to work|authori[sz]ed (for|to accept) employment|(proof|evidence|verification|documentation|documents?) (of|establishing|that (establish|show)\w*) (your )?(identity and )?(your )?(employment |work )?(authori[sz]ation|eligibility|right to work|legal right))"
_WA_CITIZEN=["U.S. Citizen","US Citizen","U.S. citizen or national","US Citizen or National","United States Citizen","Citizen of the United States","Citizen of the U.S.","A citizen of the United States","I am a U.S. citizen","I am a US citizen","U.S. Citizenship","Citizen"]
_WA_NO_SPONSOR=["No","no","N","False","No, I do not require sponsorship","No, I will not require sponsorship","No, I do not need sponsorship","No, I will not need sponsorship","No sponsorship required","I do not require sponsorship","I will not require sponsorship","I will not need sponsorship","I do not need sponsorship","do not require sponsorship","will not require sponsorship","not require sponsorship","Not required","I am a U.S. citizen","I am a US citizen","U.S. Citizen","US Citizen","I am authorized to work in the United States for any employer","Not applicable","N/A","None"]
_WA_YES_AUTH=["Yes","yes","Y","True","Yes, I am authorized to work in the United States for any employer","I am authorized to work in the United States for any employer","Authorized to work in the United States for any employer","Yes, I am authorized","Yes, without sponsorship","Yes - without sponsorship","Yes, I do not require sponsorship","without sponsorship","do not require sponsorship","will not require sponsorship","not require sponsorship","Yes, I am a U.S. citizen","I am a U.S. citizen","U.S. Citizen","US Citizen","Citizen","I am authorized","Authorized","Any employer","Can work for any employer","I have the right to work","I have permanent work rights"]
_Q_NOTAUTH=r"^(?=.*\b(?:are you|would you be)\b[^?]{0,20}\b(?:unable|not able|not (?:legally |currently )?(?:authori[sz]ed|eligible|permitted|allowed|entitled))\b)(?=.*\b(?:work|employment)\b)(?=.*\b(?:right|authori[sz]\w*|eligib\w*|legally|documents?|documentation|proof|lawfully|permitted|allowed|entitled)\b)"   # asked the other way round
WORKAUTH_TEXT=[
 (_Q_NOTAUTH, "No"),
 (_WA_IFNOT, "N/A. I am a U.S. citizen."),   # "If no, identify your most recent country of citizenship" (after "Are you a U.S. citizen?")
 (_WA_IFDUAL, "N/A. I am a U.S. citizen only."),   # Systems & Technology Research Dec 17: "If you are a dual citizen, which other country ...?" got "US Citizen"
 (r"^"+_WA_NOSANC+_WA_OTHERCIT, "No. I am a U.S. citizen only."),   # Censys Dec 3: "Do you have citizenship outside of the US? If so, please indicate which country" got "United States"
 (r"^"+_WA_NOSANC+_WA_STATUSOK+r"(?!\s*if\b)([^?]*\b((work|immigration|visa|citizenship|residency|legal) (authori[sz]ation )?|employment authori[sz]ation )status\b|[^?]*\bwork authori[sz]ation\b|[^?]*\b(employment|work) eligibility\b|[^?]*\bbasis of your (right|eligibility|authori[sz]ation) to work)",
  "U.S. citizen: authorized to work in the United States for any employer; no visa or sponsorship needed now or in the future."),   # status = U.S. Citizen (the old answer named no status)
 (r"^"+_WA_HOME+_WA_NOSANC+_WA_STATUSOK+_WA_NOREQ+r"(?!\s*if\b)"+_WA_LEAD+r"(are|is|do|does|can|could|will|would|have|has) "+_WA_SUBJ+r"\b[^?]{0,80}?\b((authori[sz]ed|eligible|permitted|allowed|entitled) to (lawfully |legally )?(work|be employed)|(legally|lawfully) (authori[sz]ed|eligible|permitted|able|allowed)|(legal )?right to work)\b",
  "Yes. I am a U.S. citizen, authorized to work in the United States for any employer; no sponsorship needed now or in the future."),   # a yes/no authorization question typed as text
]
# 2026-12-29: a student / temporary visa status of the applicant (a U.S. citizen) is always No: "Are you currently in student (F-1) or Trainee (J1) status and/or have work authorization under CPT, OPT or STEM OPT?" got Yes from the "have work authorization" rule
_WA_NOTIMM=r"(?![^?]*\b(?:experience|experienced|familiar\w*|tiers?|tickets?|payments?|cards?|mastercard|card networks?|merchants?|issuing|acquiring|openai|gpt|models?)\b)"   # "L1/L2 support experience", "Visa payment products", "OpenAI o1" are not immigration questions
_WA_VISAWORD=r"(?:an? |any |the )?(?:valid |current |active |temporary )?(?:non-?immigrant |international |student |trainee |exchange visitor |work |employment )*[(\"'\[]?\s*(?:visa\b|f-?1\b|j-?1\b|m-?1\b|h-?1-?b1?\b|h-?4\b|cpt\b|opt\b(?!\s?-?(?:in|out)\b)|stem[- ]?opt\b|curricular practical|optional practical)"
_WA_VISAHELD=(_WA_NOTIMM+r"(?:are|is|do|does|have|has) "+_WA_SUBJ+r"\b(?![^?]*\b(?:citizens?|permanent residents?|green card|u\.?\s?s\.? persons?|nationals?|protected individuals?|without|require|requires|need|needs|sponsor\w*|transfer|travel\w*|passports?)\b)"
  r"(?:[^?]{0,140}?\b(?:in|on|under|hold|holds|holding|have|has|possess|through|via|using|by way of|based on|because of)\s+"+_WA_VISAWORD+r"|\s+(?:currently |presently |now )?an? (?:international |current )?(?:f-?1|j-?1|h-?1-?b|opt|cpt|visa)\b)")
WORKAUTH_CHOICE=[
 (_Q_NOTAUTH, ["No","no"]),
 (r"^"+_WA_NOSANC+_WA_LEAD+_WA_VISAHELD, ["No","no","N","False","No, I am a U.S. citizen","Not applicable","N/A","None"]),
 (r"^(do|will|would|does|are|is)\b.{0,60}\b(need|require|want|seek\w*|request)\b.{0,60}\b(assist\w*|help|support|sponsor\w*)\b.{0,80}\b(secur\w*|obtain\w*|get\w*|gain\w*|acquir\w*|apply\w*|maintain\w*)\b.{0,60}\b(citizenship|permanent residen\w*|green card|immigration|visa)\b", ["No","no"]),   # 2026-12-28 Lever sample: "require assistance from your employer to secure temporary or permanent US citizenship?" got Yes
 (_WA_IFNOT, ["N/A","n/a","NA","Not Applicable","Not applicable","None","No","no","United States","United States of America","USA"]),
 (_WA_IFDUAL, ["N/A","Not Applicable","Not applicable","None","None of the above","No","no"]),
 (r"^\s*if (yes|so|you (do |will |would )?(require|need))\b[^?]{0,120}\b(sponsor\w*|visas?|work permits?)|^\s*(what|which) (type|kind) of (visa |work |employment |immigration )?(sponsorship|visa|work permit)\b[^?]{0,40}\b(require|need)",
  ["Not Applicable (No Sponsorship Required)","Not Applicable","Not applicable","N/A","NA","None","Not Required","Not required","No sponsorship required","No","no"]),
 (r"^"+_WA_NOSANC+_WA_LEAD+r"(are|is) "+_WA_SUBJ+r" (a |an )?(u\.?\s?s\.?|us|united states|american) citizen\b[^?]{0,80}\b(dual|other|another|additional|second|foreign) (citizens?|citizenships?|nationalit(y|ies)|passports?)",
  ["U.S. citizen only","US citizen only","Only U.S. citizenship","U.S. citizenship only","No other citizenship"]),   # "a U.S. citizen ... and another citizenship?": only an option that says U.S. only
 (r"^"+_WA_NOSANC+_WA_OTHERCIT, ["No","no","N","None","None of the above","No, U.S. citizen only","U.S. citizen only","Not applicable","N/A"]),   # Systems & Technology Research Dec 17: "Are you a Dual citizen?" got Yes (the catch-all 'citizen' rule)
 (r"\b(eligible|able|willing and able) to (obtain|get|receive|be granted)( and (maintain|hold|keep))? (an? |the )?(u\.?s\.? )?(government |federal |personnel )?(security )?clearance|eligib(le|ility) for (an? |the )?(u\.?s\.? )?(government |federal |personnel )?(security )?clearance", ["Yes","yes","Yes, I am eligible","Eligible","Eligible but no active clearance","Clearable"]),   # the 2026-12-17 clearance-eligibility rule (CHOICE_RULES) again, for the browser filler: LeoLabs "U.S. citizen who is eligible to obtain and maintain a U.S. personnel security clearance?"
 (r"^(?![^?]*\beligib)(?![^?]*\b(not|no)\b[^?]{0,20}\b(required|needed|necessary)\b)"+_WA_LEAD+r"(are|is|do|does) "+_WA_SUBJ+r"\b[^?]{0,40}\bcitizen\w*\b[^?]{0,80}\b(hold|holds|holding|have|has|possess\w*|with)\b[^?]{0,50}\b(clearance|ts/sci|polygraph)\b",
  ["No","no","N","None","No Clearance"]),   # "Are you a US citizen and do you hold an active TS/SCI clearance?": holds none (the catch-all 'citizen' rule answered Yes)
 (r"^"+_WA_NOSANC+r"(?![^?]*\b(dual|another citizenship|other citizenship|other nationalit\w*|citizenship (outside|other than))\b)(?!\s*if\b)"+_WA_LEAD+r"((are|is) "+_WA_SUBJ+r" (a |an )?(u\.?\s?s\.?|us|united states|american) (citizen|national|person)s?\b|(are|is) "+_WA_SUBJ+r" (a |an )?(citizen|national)s?\b[^?]{0,40}\b(lawful |legal )?permanent residents?\b[^?]{0,80}\b(refugee|asylee|asylum)|(are|is) "+_WA_SUBJ+r" (a |an )?citizen (or|and|and/or) (a |an )?(lawful |legal )?permanent resident (of|in) (the )?(u\.?\s?s|united states|usa|america)|(are|is) "+_WA_SUBJ+r" (a |an )?citizen of the (u\.?\s?s\.?a?|united states|usa)\b|(do|does) "+_WA_SUBJ+r" (have|hold|possess) (u\.?\s?s\.?|us|united states|american) citizenship|(please )?(indicate|confirm|select|state|specify|tell us) (whether|if) (you are|you're|the candidate is|the applicant is) (a |an )?(u\.?\s?s\.?|us|united states|american) (citizen|national|person)|\s*(u\.?\s?s\.?|us|united states) (citizen(ship)?|persons?)\s*\??\s*$)",
  ["Yes","yes","Y"]+_WA_CITIZEN+["I am a U.S. person","I am a US Person","Yes, I am a U.S. citizen","United States","United States of America"]),   # Okta x5 Dec 3-10: "Are you a U.S. Person (...)? ... Candidates who require visa sponsorship ... are not U.S. Persons." got No; FICO (Workday, export-control preamble) got No before Dec 17
 (r"^"+_WA_HOME+_WA_NOSANC+r"\s*(are|is|do|does) "+_WA_SUBJ+r"\b[^?]{0,80}\b(authori[sz]\w*|eligib\w*|legally|lawfully|right to work|permitted)\b[^?]{0,120}(\?|,|;| and | or )\s*(and |or )?(will|would|do|does|shall) "+_WA_SUBJ+r"\b[^?]{0,60}\b(require|need)\w*\b[^?]{0,80}\bsponsor",
  ["authorized to work in the United States and do not require sponsorship","authorized to work in the United States and will not require sponsorship","do not require sponsorship","will not require sponsorship","not require sponsorship","without sponsorship","no sponsorship","I am authorized to work in the United States for any employer","U.S. Citizen","US Citizen","Citizen"]),   # two questions in one ("Are you authorized ...? Will you require sponsorship?"): only an option that answers both; a bare Yes / No is left for the applicant
 (r"^(?:[^?]*?[.:]\s+)?((do|can) "+_WA_SUBJ+r" |please |i )?(understand|acknowledge|confirm (that )?"+_WA_SUBJ+r" (understand|acknowledge|are aware))\b[^?]{0,140}\b(not|unable|cannot|can't|won't|will not|does not|do not|no|ineligible)\b[^?]{0,60}\b(sponsor\w*|visas?)|^[^?]*\b(not|unable to|cannot|can't|won't|will not|does not|do not|no|in)\b[^?]{0,20}\b(eligible for|offer\w*|provid\w*|sponsor\w*|support\w*) (visa |employer |immigration |any |h-?1b )?(sponsorship|visas?)\b[^?]*[.:]\s+((do|can) "+_WA_SUBJ+r" |please )?(understand|acknowledge|confirm|agree)",
  ["Yes","yes","Y","I understand","I acknowledge","Acknowledged","I agree","Agree","Confirm","I confirm","Yes, I understand"]),   # "Do you understand that this role is not eligible for visa sponsorship?"
 (r"\b(do|will|would|shall|does) "+_WA_SUBJ+r" not\b[^?]{0,40}\b(need|require)\b[^?]{0,80}\b(sponsor\w*|visas?|work permits?)|^[^?]*\b(require|need)\w* no (visa|sponsor\w*|work permit)", ["Yes","yes","Y","True","Correct","I do not require sponsorship","I will not require sponsorship","No sponsorship required","Not required"]),   # "Do you NOT require sponsorship?"
 (r"^\s*(\d+[.)]\s*)?(i|the candidate|the applicant) (do|does|will)( not|n't|n’t) (now or in the future |now |currently |ever )?(need|require)\b[^?]{0,80}\bsponsor|^"+_WA_LEAD+r"(please )?(confirm|certify|attest|affirm|verify)\b[^?]{0,60}\b(you|i|that)\b[^?]{0,20}\b(do|does|will)( not|n't|n’t) (now or in the future |now |currently |ever )?(need|require)\b[^?]{0,80}\bsponsor",
  ["Yes","yes","True","I confirm","Confirm","I agree","Agree","Correct","I do not require sponsorship","I will not require sponsorship"]),   # "I do not require visa sponsorship now or in the future." (Yes / No)
 (r"^"+_WA_HOME+_WA_NOSANC+r"(?![^?]*\b(non-?compete|non-?solicit|covenant))"+_WA_LEAD+r"(((are|is|do|does|will|would) "+_WA_SUBJ+r"|i am|i'm)\b[^?]{0,40}\b(authori[sz]\w*|eligib\w*|permitted|allowed|entitled|legally|lawfully|right|unrestricted)\b[^?]{0,140}\bwithout\b[^?]{0,60}\b(sponsor\w*|visas?|restrictions?|limitations?|work permits?|being sponsored)"
  r"|((are|is|do|does|will|would) "+_WA_SUBJ+r"|i am|i'm)\b[^?]{0,40}\bable\b[^?]{0,140}\bwithout\b[^?]{0,60}\b(sponsor\w*|visas?|work permits?|being sponsored)|(can|could) (you|the candidate|i) (legally |lawfully )?(work|start|be employed)\b[^?]{0,140}\bwithout\b[^?]{0,60}\b(sponsor\w*|visas?|work permits?|being sponsored))",
  _WA_YES_AUTH),   # Corelight Dec 13: "unrestricted authorization to work ..., without requiring current or future employer sponsorship?" got No
 (r"^(?=[^?]*"+_WA_F+r")(?![^?]*"+_WA_US+r")"+_WA_NOSANC+r"[^?]*\b(authori[sz]ed|eligible|permitted|entitled|allowed|right|legally able|lawfully able) to (lawfully |legally )?(live and |reside and )?work\b",
  ["No","no","N","No, I am not authorized","No, I would need a work permit","No, I would require sponsorship"]),   # another country only (Canada, UK ...): not authorized there ('legally authorized to work' used to answer Yes first)
 (r"^"+_WA_HOME+_WA_NOSANC+r"(?!.*\b(do|will|would|shall|does) "+_WA_SUBJ+r" not\b)(?![^?]*\b(travel\w*|passports?|business visa|tourist visa|visitor visa)\b)(?![^?]*\b(require|need)\w* no\b)(?!\s*if\b)(?!\s*(what|which) (type|kind)\b)"
  r"("+_WA_LEAD+r"((now|currently|at this time|today|in the future),? )?(will|would|do|does|shall|could|might|can|are) (you|the candidate|the applicant|your (work authori[sz]ation|employment|status|visa|immigration status))\b[^?]{0,100}?\b(require|requires|need|needs|requiring|needing|be requiring|be needing|in need of)\b[^?]{0,160}\b(sponsor\w*|visas?|work permits?|immigration (case|petition|support|benefit|assistance|related)|petitions?|green cards?|(u\.?\s?s\.? |work |employment |legal )?authori[sz]ation|(employer|company|immigration|visa|legal) (support|assistance))"
  r"|"+_WA_LEAD+r"(please )?(indicate|confirm|tell us|state|specify|select|answer|let us know) (whether|if) (or not )?"+_WA_SUBJ+r" (will |would |do |does )?(now or in the future |currently |ever )?(require|need)\w*\b[^?]{0,120}\b(sponsor\w*|visas?|work permits?)"
  r"|\s*(is |will )?(visa |immigration |employment |work |employer )?sponsorship(( is| be)? (required|needed|necessary))?\s*\??\s*$|\s*(need|require)s? (visa |immigration |employment |work |employer )?sponsorship\s*\??\s*$)",
  _WA_NO_SPONSOR),   # sponsorship / a visa / a work permit / employer support, now or in the future, any kind (H-1B, TN, O, L, green card, OPT/CPT, transfer / take-over): No
 (r"^"+_WA_NOSANC+_WA_LEAD+r"((is|does|will|would|has|was) (your|the applicant's|the candidate's)\b[^?]{0,50}\b(authori[sz]ation|eligibility|permission|status|right|visa|permit)\b[^?]{0,80}\b(subject to|expir\w*|time[- ]limited|temporary|end date|renew\w*|based on|because of|by virtue of|derived from|depend\w* on|tied to)"
  r"|"+_WA_NOTIMM+r"(do|are|is) "+_WA_SUBJ+r"\b[^?]{0,20}\b(currently |presently |now )?(on|hold|holding|have|in|using|working on|working under) (an? |any )?(valid )?(non-?immigrant |temporary |time[- ]limited |work |employment |student |dependent )?(visa|h-?1b?|f-?1|opt(?![- ]?(in|out)\b)|stem opt|cpt|tn|l-?1|o-?1|e-?3|j-?1|h-?4|ead|work permit)\b(?! (sponsor\w*|transfer))"
  r"|(do|are|is) "+_WA_SUBJ+r"\b[^?]{0,40}\b(hold|holding|have|on|in|under) (an? |any )?(temporary|time[- ]limited|expiring) (work )?(authori[sz]ation|visa|permit|status|work status)"
  r"|(do|does) "+_WA_SUBJ+r" (have|hold|possess) (work |employment )?authori[sz]ation to work in (more than one|multiple|other|additional|several) countr)",
  ["No","no","N","False","Not applicable","N/A","None","No, I am a U.S. citizen","Permanent"]),   # temporary / expiring / visa-based status, holding a visa, authorization in several countries: No (DISCO, Genesys)
 (r"^"+_WA_NOSANC+r"(?![^?]*\b(temporary|expir\w*|time[- ]limited)\b)([^?]*\b(authori[sz]ation|eligibility|right|status|permission) to work\b[^?]{0,60}\bpermanent|[^?]*\bpermanent(ly)? (authori[sz]ed|work authori[sz]ation|right to work|work rights|work status))",
  ["Yes","yes","Y","Permanent","Yes, I am permanently authorized","Yes I am permanently authorized (US Citizen, Green Card Holder)","I have permanent work rights"]),
 (r"^"+_WA_HOME+_WA_NOSANC+r"(?![^?]*\b(?:not|sponsor\w*)\b)[^?]*\b(?:visa|immigration|work) (?:status|type|category)\b[^?]{0,30}\b(?:are|is) "+_WA_SUBJ+r"\b[^?]{0,40}\b(?:authori[sz]ed|eligible|entitled|permitted|allowed|legally able) to (?:legally |lawfully )?work\b", _WA_YES_AUTH+_WA_CITIZEN),   # 2026-12-31: "Visa status - Are you authorized to work in the US?" took the status menu's No
 (r"^"+_WA_HOME+_WA_NOSANC+_WA_STATUSOK+r"(?!\s*(are|do|does|did|can|could|will|would|is|have|has|shall|if)\b)([^?]*\b(visa|immigration) (status|type|category|classification)\b|\s*current visa\s*\??\s*$)",
  _WA_CITIZEN+["N/A - U.S. Citizen","Not applicable","N/A","None","No","no"]),   # "Visa status" / "Current visa status" menus
 (r"^"+_WA_HOME+_WA_NOSANC+_WA_STATUSOK+r"(?!\s*(are|do|does|did|can|could|will|would|is|have|has|shall|if)\b)([^?]*\b((work|citizenship|residency|legal|u\.?\s?s\.?) (authori[sz]ation )?|employment authori[sz]ation )(status|type|category|classification)\b|[^?]*\bwork authori[sz]ation\b|[^?]*\b(employment|work) eligibility\b|[^?]*\bbasis of your (right|eligibility|authori[sz]ation) to work|[^?]*\bbest describes? (your )?(current )?(work|employment|immigration|citizenship|visa|legal|residency)|[^?]*\b(right|authori[sz]ation|eligibility) to work in the (u\.?\s?s|united states)\b[^?]{0,40}\b(describe|select|which|status)|\s*(what is |please (select|state|enter|indicate) |select |state )?(your )?(current )?(country of )?citizenship\s*\??\s*$)",
  _WA_CITIZEN+["US Citizen / Permanent Resident","U.S. Citizen or Permanent Resident","Authorized to work in the US for any employer","I am authorized to work in the United States for any employer","Authorized to work in the United States for any employer","Authorized to work in the U.S.","Authorized to work in the US","I have permanent work rights","Permanent work rights","Permanent","without sponsorship","do not require sponsorship","No sponsorship required","Not required","Not applicable","N/A","None","Yes","United States","United States of America","USA"]),   # work-authorization / citizenship status menus: U.S. Citizen
 (r"^"+_WA_HOME+_WA_NOSANC+_WA_STATUSOK+_WA_NOREQ+r"(?![^?]*\b(non-?compete|non-?solicit|covenant|restrict\w*|prevent\w*|prohibit\w*|preclude\w*))(?![^?]*\b(under (the age of )?18|minors?)\b)(?!\s*if\b)"
  r"("+_WA_LEAD+r"(are|is|do|does|can|could|will|would|have|has) "+_WA_SUBJ+r"\b[^?]{0,80}?\b"+_WA_AUTHASK+r"|\s*(legally |currently |lawfully )*(authori[sz]ed|eligible) to work\b[^?]{0,60}\??\s*$)",
  _WA_YES_AUTH),   # authorized / eligible / right to work in the US (or "this country"): Yes
]
TEXT_RULES[:0]=WORKAUTH_TEXT; CHOICE_RULES[:0]=WORKAUTH_CHOICE
# ---- 2026-12-28: years of experience per technology or field, from the dates of the jobs in the resumes and the applicant's own statements,
# never the 25-year total for one tool or one industry. None = not on file: the applicant answers. In menus "__YEARS__n" picks the band that holds n
# and "__PAY__low-high" the pay band that shares most with the range (band_index; ashby_fill/core.js bandIndex is the same).
_YQ=r"^(?!.*\b\d+ ?\+? ?(?:or more |plus )?-?(?:years?|yrs?)\b)(?!.*\b(?:describe|explain|tell|share|detail|elaborate|list|salary|(?:which|what) (?:roles?|disciplines?|companies|fields?|areas?))\b)(?!.*\b(?:ai|a\.i\.|ml|llms?|machine learning|genai|generative|agentic|agents?|nlp|deep learning|rag|director|executive|c-suite|c-level|vp)\b)(?=.*\b(?:years?|yrs?|yoe)\b)(?=.*\b(?:how many|how much|number of|total|experience|yoe)\b)"
YEARS_OF=[
 (r"\b(?:product|project|program|programme|account|risk|property|change|case|wealth|asset|supply chain|data|cloud|database|sales|marketing|customer|operations|finance|clinical|security|design|nursing|retail) (?:manag\w*|leadership)|\bproduct own\w*|\bmanag(?:e|ing|ed) (?:\w+ ){0,2}(?:projects?|programs?|products?|accounts?|budgets?|vendors?|contractors?)\b", None),
 (r"\bmanag\w* (?:of )?(?:other |people |engineering )?(?:managers|leaders)\b|\bmanagers?[- ]of[- ]managers?\b|\bsecond[- ]line\b|\bsenior managers\b", 3),   # JPMorgan 2014-2016 (manager of managers), Yahoo Finance 2022-2023 (directed senior managers)
 (r"\b(?:manag(?:e|er|ing|ement|ed)|supervis\w+)\b.{0,50}\b(?:people|persons?|teams?|engineers?|engineering|staff|personnel|organi[sz]ations?|employees|developers|others|reports)\b|\b(?:people|team|engineering|technical|staff|line|personnel) manag\w+\b|\bmanagement experience\b|\bdirect reports\b", 15),   # managing teams since Barclays 2011 (resume: managed offshore engineering teams), then 12, 50+, 75+ people
 (r"\bleadership\b|\b(?:leading|led|lead)\b.{0,50}\b(?:people|persons?|teams?|engineers?|engineering|staff|organi[sz]ations?|developers|others)\b|\b(?:people|team|engineering|technical|tech) lead\b", 20),   # Team Lead since Hold Brothers 2006
 (r"(?<![a-z0-9])(?:c\+\+|cpp)(?![a-z0-9])", 20),   # 2006 to 2026
 (r"(?<![a-z0-9])c ?#|\.net\b|\bdot ?net\b|\bc-?sharp\b", 10),   # applicant 2026-09-30: C# and .NET are the applicant's stack, 10+ years
 (r"\bpython\b", 12),   # Bank of America Merrill Lynch 2013 to 2026
 (r"\bjava\b", 10),
 (r"\bgolang\b|\b(?:with|in|of|using|writing|and|or) go\b(?![- ]to\b)|\bgo (?:experience|programming|development|language)\b", 6),   # Ankr 2018-2019, Motocho 2021-2022, Hyperion AI 2023-2026
 (r"\brust\b", 4),   # Yahoo Finance and Hyperion AI, 2022 to 2026
 (r"\b(?:apache )?spark\b|\bdatabricks\b", 10),   # applicant 2026-10-12
 (r"\bkubernetes\b|\bk8s\b|\bdocker\b|\bcontainers?\b", 6),
 (r"\baws\b|\bamazon web services\b", 5),   # Ankr 2018 to Yahoo Finance 2023
 (r"\bgcp\b|\bgoogle cloud\b|\bvertex\b", 4),
 (r"\bcloud\b(?!.*\bazure\b)", 8),
 (r"\bblockchains?\b|\bcrypto\w*\b|\bweb ?3\b|\bdefi\b|\bdigital assets?\b", 6),
 (r"\bcredit industry\b|\blending\b", 10),   # applicant 2026-10-12
 (r"\blow[- ]latency\b|\bhigh[- ]frequency\b|\bhft\b", 12),
 (r"\bfin-?tech\b|\bfinanc\w*\b|\bbank(?:s|ing)?\b|\bcapital markets?\b|\btrading\b|\bhedge funds?\b|\bbrokerage\b|\binvestment\b|\bsecurities\b|\bmarket data\b", 20),
 (r"\bsql\b(?! server)|\brelational\b|\brdbms\b|\bdatabases?\b", 20),
 (r"\blinux\b|\bunix\b", 25),
 (r"\barchitect\w*\b", 12),
 (r"\bstart-?ups?\b|\bearly[- ]stage\b", 6),
 (r"\b(?:health ?care|health tech|medical|medicine|clinical|hospital|pharma\w*|bio-?tech|life sciences?|diagnostics?|education|ed-?tech|legal|law|government|public sector|non-?profit|insurance|real estate|prop-?tech|retail|e-?commerce|consumer|marketing|advertising|ad-?tech|sales|hospitality|travel|gaming|games|automotive|aerospace|defen[cs]e|energy|utilities|logistics|transportation|manufacturing|construction|telecom\w*|media|entertainment|agricultur\w*|robotics|hardware|embedded|security|cyber\w*|devops|sre|site reliability|qa|testing|design|ux|ui|networking|consulting|accounting|tax|audit|recruit\w*|customer|support|teaching|research|saas|b2b|elixir|erlang|haskell|clojure|kotlin|swift|objective-c|ios|android|mobile|flutter|django|flask|spring|graphql|postgres\w*|mysql|mongo\w*|redis|cassandra|kafka|flink|airflow|terraform|ansible|jenkins|linux kernel|solidity|smart contracts?)\b", None),
 (r"\bexperience\b.{0,40}?\b(?:with|in|using|on|of|as an?)\s+(?!(?:(?:the|a|an|your|this|that|our|any|building|designing|developing|writing|working|with|in|on|large|scale|production|professional|hands|modern|enterprise|web|commercial|complex|relevant|related|similar)[ -]){0,6}(?:software|engineer\w*|develop\w*|programming|coding|code|back-?end|full|full-?stack|server|distributed|systems?|technolog\w*|technical|tech|computer|industry|field|roles?|positions?|areas?|workforce|it|total|years?|applications?|products?|platforms?|services|c#|\.net|dotnet|azure)\b)\w", None),
]
_Q_REPORTS=r"how many (?:direct |indirect |total |current )*reports\b|number of (?:direct |indirect )*reports\b"
_Q_LINK=r"^(?!.*\b(?:linkedin|resume|cv|cover|video|loom|calendly|blog|article|paper|publication)\b)(?=.*\b(?:links?|urls?)\b).*\b(?:built|build|made|shipped|proud of|work samples?|side projects?|projects?)\b"
_Q_STATUS=r"^(?:what(?:.?s| is) your |please (?:state|describe|share|select|indicate) your )?(?:current |present )?employment status\b(?!.{0,80}\b(?:visa|immigration|citizen\w*|authori[sz]\w*)\b)"
_Q_HARD=r"\b(?:a|an|the|your|one)(?: \w+){0,2} (?:hard|hardest|tough|toughest|difficult|challenging|complex|tricky)(?: \w+)? (?:problems?|challenges?|issues?)\b.{0,40}\b(?:solv\w*|work\w*|fac\w*|tackl\w*|fix\w*|built|build|overc\w*)\b"
_Q_RELOC=r"^(?=.*\b(?:where|which city|what city|current(?:ly)?)\b.{0,50}\b(?:locat\w*|based|live|living|reside)\b)(?=.*\b(?:open|willing|able|happy|plan\w*) to (?:relocat\w*|mov\w*\b(?! (?:forward|ahead|on|along|through|your|this|the|to the next|to next)\b))\b)(?!.*\bif (?:yes|so|not)\b)"
_Q_OTHER=r"^(?!.*\b(?:which|what|name|list) (?:\w+ ){0,3}(?:companies|employers|firms|organi[sz]ations)\b).*(?:\binterviewing\b.{0,40}\b(?:elsewhere|other|anywhere|with|right now|currently)\b|\b(?:other|competing|pending|outstanding|current) (?:offers?|interviews?|interview processes|processes)\b.{0,60}(?:\?|timeline|deadline|share)|\b(?:offers?|interviews?) (?:elsewhere|pending|outstanding)\b)"
_Q_EARLY=r"^(?!.*\b(?:scale of|rate|1 ?(?:to|-) ?(?:5|10))\b)(?:are|do|would|how)\b.{0,60}\b(?:comfortable|enjoy|excited|thrive|ready|like|feel|open)\b.{0,80}\b(?:early[- ]stage|start-?ups?|ambigu\w*|fast[- ]paced|0 ?(?:to|-) ?1)\b"
# 2026-12-31: how-questions that used to get the general background paragraph; every fact is from the two resumes (ARB/TRB evidence, phased migration, DORA metrics, API and event contracts, post-trade work)
_HOWDO=r"^(?=.*\b(?:how (?:do|would|did|have|should) (?:you|we)|(?:what is|what's|describe|explain|share|tell (?:us|me) about|walk (?:us|me) through) your (?:approach|process|philosophy|way|method\w*)|your (?:approach|philosophy)|approach to|what do you do|go about)\b)(?!.*\b(?:regret\w*|wrong|mistakes?|fail(?:ed|ure)|disagree\w*|a time|how many|years)\b)"
_Q_DEBT=_HOWDO+r".*\b(?:tech(?:nical)? debt|legacy (?:systems?|code\w*|software|platforms?|applications?)|moderni[sz]\w*|re-?writ\w*|re-?factor\w*)\b"
_A_DEBT=("I treat technical debt as planned work: I name what it costs in risk, speed or money, rank it next to the feature work and pay it down in phases. The largest example is Yahoo Finance, where as Chief "
 "Architect I led the move of quotes, charts, portfolios, screeners and research from bare metal to AWS as a phased migration, with cutover, rollback and production-readiness steps and 24x7 operation for about "
 "40M daily users. At Cadence Design Systems I modernized platform services behind more than 2 million license checkouts a day.")
_Q_CODEREV=_HOWDO+r".*\b(?:code reviews?|review(?:ing)? (?:code|pull[- ]requests?|prs?)|pull[- ]requests?|code quality|(?:coding|engineering|quality) (?:standards?|bar)|engineering excellence)\b"
_A_CODEREV=("Automated checks first, people second. I design delivery pipelines where changes, including AI-generated ones, go through automated pull-request reviews, security analysis, regression tests and quality "
 "gates, with defined human validation before a production release. That leaves human reviewers time for design: concurrency, ownership, latency and failure recovery. I ran architecture and code reviews with that "
 "focus at Morgan Stanley, and at JPMorgan Chase I raised delivery standards with architecture reviews, test-driven development, QA automation and CI/CD.")
_Q_DORA=_HOWDO+r".*\b(?:(?:engineering|developer|team|delivery) (?:productivity|velocity|performance|effectiveness|efficiency|metrics?|kpis?)\b(?! (?:issues?|problems?|reviews?|management))|measure (?:your |the |an? |our )?(?:engineering|developer|team|delivery)|dora\b)"
_A_DORA=("With the DORA metrics: deployment frequency, lead time for changes, change failure rate and time to restore service. At JPMorgan Chase I used them, together with architecture reviews, test-driven development, "
 "QA automation and CI/CD, to raise delivery standards in a 50+ person organization across the U.S., U.K. and India, and at Morgan Stanley I reinforced DORA-aligned release practices. Next to the numbers I agree "
 "delivery priorities, risk, cost and measurable acceptance criteria with the team before work starts.")
_Q_APIS=_HOWDO+r".*\bapis?\b"
_A_APIS=("Contract first: I settle the API and event contracts, and which service owns which state, before the services are built, and I design for authentication, idempotent retries, rollout and failure recovery from "
 "the start. Examples are cloud-native API gateways with Azure Functions, FastAPI, Kubernetes and Go at Motocho, and the entitlement and API-authentication platform at Cadence Design Systems, which handled more than "
 "2 million license checkouts a day on C++17, REST authentication, MariaDB/Cassandra and Kubernetes.")
_Q_ARCHDEC=_HOWDO+r".*\b(?:(?:architect\w*|technical|technology|design|engineering) (?:decisions?|choices?|trade-?offs?)|build[- ](?:versus|vs\.?|or)[- ]buy|(?:system|software|service) design|(?:software |system |technical )?architecture|(?:design|architect)(?:ing)? (?:an? |your |the )?(?:(?:new|large|complex|scalable|distributed|reliable|backend) )*(?:systems?|services?|platforms?|software))\b"
_A_ARCHDEC=("I start from the requirements and failure modes, compare the real options and choose the simplest architecture that meets them. Each comparison covers service boundaries, API and event contracts, state, "
 "performance budgets, security, rollout and failure recovery, and where paper is not enough a proof of concept decides. For a banking client I currently prepare the architecture decisions, build-versus-buy and vendor "
 "assessments, risk assessments and production-readiness evidence that go to architecture and technology review boards. At Morgan Stanley I mentored engineers through architecture and design reviews with performance "
 "profiling as part of them.")
_Q_POSTTRADE=r"^(?!.*\b(?:how many|years)\b)(?=.*\b(?:describe|tell (?:us|me)|share|explain|walk (?:us|me)|what|which|how|experience)\b).*\b(?:clearing|settlements?|post-?trade|trade (?:processing|reconciliation|life-?cycle)|reconciliations?|order management|oms)\b"
_A_POSTTRADE=("Clearing, settlement and reconciliation run through most of my career. As a consultant at JPMorgan Chase I led a team of eight building post-trade allocation and settlement processing for institutional "
 "clients. At Bank of America Merrill Lynch I led 12 people delivering reconciliation and trade-exception handling in C++. Back at JPMorgan Chase I architected execution infrastructure across OMS, limit checkers and "
 "risk feeds, with journals that fed post-trade reconciliation and settlement evidence. Today, for a banking client, I design on-chain/off-chain reconciliation across ledgers, custody records and token supply.")
_Q_PRIO=r"\bhow (?:do|would|did|have) you (?:\w+ )?(?:prioriti[sz]\w*|decide what|balance (?:competing|multiple|short)|manage (?:competing|multiple) (?:priorit\w*|demands|projects|deadlines)|handle (?:competing|multiple|conflicting) (?:priorit\w*|demands|projects|deadlines)|choose what|figure out what|(?:plan|build|create|set|own|manage|develop|draw up) (?:an? |your |the |our )?(?:\w+ )?roadmaps?)"
_Q_LAUNCH=r"^(?!.*\b(?:how many|years|our product|gtm|go-to-market|machine learning|ml|ai|llms?|models?|agents?|agentic|rag|data|event[- ]?(?:driven|sourc\w*|stream\w*)|distributed|back[- ]?end|real[- ]?time|stream\w*|pipelines?|infra\w*|cloud|trading|payments?|blockchain|crypto\w*|web3|security|consisten\w*|reliab\w*|latency|throughput|hardest|incident)\b)(?=.*\b(?:describe|tell|share|walk|give|what|example|explain)\b).*\b(?:product|feature|platform)s?\b.{0,40}\b(?:launched|shipped|built|delivered|owned|took)\b.{0,40}\b(?:end[- ]to[- ]end|from (?:scratch|zero|idea|concept|start)|0 ?(?:to|-) ?1|impact)\b"
_Q_UNI=r"^(?!.*\b(?:gpa|date|when|high school|graduat\w* year)\b)(?:what|which) (?:university|college|school|institution)\b.{0,40}\b(?:attend\w*|go to|graduat\w*|study|studied)\b|^(?:what is )?(?:the )?name of (?:your |the )?(?:university|college)\b|\balma mater\b|^(?!.*\b(?:high school|secondary)\b)\W*(?:please )?(?:(?:list|provide|enter|state|give|specify|type|write|indicate) )?(?:the |your )?(?:full |complete |official |exact )*name of (?:that |this |the |your )?(?:college|university|school|institution)\b.{0,60}\b(?:obtain|receiv|earn|attend|complet|graduat|degree)\w*"   # 2027-01-01: "full name of that college or university in which you obtained your degree" got the degree
_Q_DEGSCH=r"^(?!.*\b(?:high school|secondary|accredited|do you|did you (?:complete|attend|graduate)|have you|are you)\b)(?=\W*(?:please )?(?:list|provide|enter|state|give|specify|indicate|what (?:is|are|was|were)|your|degrees?|educat\w*|school\w*|universit\w*|college\w*)\b)(?=.*\bdegrees?\b(?:\(s\))?.{0,40}(?:\band\b|&|/|,).{0,40}\b(?:school|university|college|institution)s?\b(?:\(s\))?(?! of)|.*\b(?:school|university|college|institution)s?\b(?:\(s\))?.{0,40}(?:\band\b|&|/|,).{0,40}\bdegrees?\b)"   # both asked in one box
_Q_DEGSCHYR=r"^(?!.*\b(?:high school|secondary|accredited|do you|did you (?:complete|attend|graduate)|have you|are you)\b)(?=\W*(?:please )?(?:list|provide|enter|state|give|specify|indicate|what (?:is|are|was|were)|your|degrees?|educat\w*|school\w*|universit\w*|college\w*)\b)(?=.*\bdegrees?\b(?:\(s\))?.{0,40}(?:\band\b|&|/|,).{0,40}\b(?:school|university|college|institution)s?\b(?:\(s\))?(?! of)|.*\b(?:school|university|college|institution)s?\b(?:\(s\))?.{0,40}(?:\band\b|&|/|,).{0,40}\bdegrees?\b)(?=.*\b(?:years?|dates?)\b)"
_Q_HISCHOOL=r"^(?!.*\b(?:or|diploma|degree|ged|highest|level|complet\w*|graduat\w*)\b).*\b(?:name|which|what|where)\b.{0,40}\b(?:high|secondary) school\b"   # not on file
_Q_CURNAME=r"^(?=.*\b(?:name|what|which|who|where|company|employer|organi[sz]ation|firm)\b)(?!.*\b(?:how long|how many|why|when|reason|salary|manager|supervisor|recruiter|relatives?|family|friend|phone|address|competitor|agency|contact)\b)\W*(?:please )?(?:(?:list|provide|enter|state|give|specify|type|write|indicate|share) )?(?:the |your )?(?:(?:full |legal |complete )*name of (?:the )?)?(?:what |which |who |the )?(?:is the )?(?:(?:last |most recent )?(?:company|employer|organi[sz]ation|firm)(?: name)? )?(?:that |where )?(?:(?:do |are |did )?you (?:currently |now |presently |most recently |last )?(?:work\w*|employed)(?: (?:for|at|by|with))?|(?:are|do) you (?:currently|now|presently) (?:employed|work\w*)(?: (?:for|at|by|with))?)(?: (?:now|currently|presently|today|most recently|last))?\W*$"   # the employer's NAME is asked ("the company you currently work for"), not whether
_Q_CURTEN=r"^(?!.*\b(?:notice|before|until|reloc|stay)\b)\W*how long (?:have|had|did|were) you (?:been |worked? |working |employed )*(?:at|for|with|in|by) (?:your |the )?(?:current|most recent|present|last|latest)(?: or (?:current|most recent|present|last|latest))? (?:employer|company|job|position|role|organi[sz]ation|firm)\b"
_Q_KIN=r"\b(?:family (?:members? )?(?:or|and|/) friends?|friends? (?:or|and|/) family|friends? (?:or|and|/) relatives?|relatives? (?:or|and|/) friends?)\b.{0,40}\b(?:who |that )?(?:work\w*|employ\w*|at)\b"
_A_HARD=next(v for p_,v in TEXT_RULES if "hardest thing (that )?you" in p_)   # the saved answer to 'hardest technical problem'
_A_FIT=next(v for p_,v in TEXT_RULES if "relevant experience for this role" in p_)   # '25+ years building and leading ...'
_Q_YEARSPLUS=r"\bhow many years\b.{0,120}\b(?:please|also|and)\b.{0,30}\b(?:detail|describe|explain|elaborate|summari[sz]e)\b|\bshare (?:any )?(?:additional|other|further) (?:experience|qualifications?|skills)\b"
_Q_CONTING=r"\boffers?\b.{0,40}\bcontingent\b.{0,90}\b(background|references?)\b"   # Porter (Lever, 2026-12-28): "Are you comfortable with this format?" as a required text box
_Q_COMPLETE=r"^\W*did you (completely |fully )?answer (all|every one)( of)?( the)? questions?\b"   # Porter: the filler never sends a form with an open required question
_Q_AIQA=r"^(?!.*\b(?:how many|years|this application|applying (?:to|for|at|through)|red[- ]?team\w*|penetration|take-?home|assessments?)\b)(?=.*\b(?:describe|tell us|share|explain|walk us|how (?:do|did|would|have)|what|experience)\b)(?=.*\b(?:ai|llms?|gen ?ai|agents?|agentic)\b)(?=.*(?:\bquality (?:practices?|assurance|engineering|standards?|strateg\w*|gates?)\b|\bqa\b|\bregression[- ](?:test\w*|suites?|checks?)\b|\buser[- ]acceptance\b|\bacceptance test\w*))"   # Grant Street (Lever, 2026-12-29)
_A_AIQA=("At Hyperion AI I built the evaluation side of our platform: a 121-measure scorecard with 13 comparability checks, run manifests and JSONL traces, so each model or agent run can be replayed and compared with the last accepted one. "
 "Changes, including AI-written code, had to pass correctness gates and code review, and agent actions ran under tool allowlists, schema validation, execution budgets and approval gates. "
 "For my current banking client I designed delivery pipelines that combine coding agents with automated pull-request reviews, security analysis, regression tests and quality gates. "
 "For user acceptance I agree the pass criteria with the business owner first, test on real cases, and keep those cases as the regression suite, so a prompt or model change cannot quietly undo a behavior people rely on.")
# 2026-12-29: questions that come with solutions-architect and forward-deployed roles. A proof of concept is answered from the resumes; sales
# figures (quota, deal size, co-selling, partner programs) and things built with one vendor's own product are not on file: the applicant answers.
_Q_POC=r"^(?!.*\b(?:how many|years|quota)\b)(?=.*\b(?:proofs?[- ]of[- ](?:concept|value)|po[cv]s?|technical evaluations?|pilot (?:projects?|programs?|deployments?))\b)(?=.*\b(?:describe|tell (?:us|me)|share|explain|walk (?:us|me)|example|time (?:when|that|you)|how (?:do|did|would|have) you|what (?:was|is|did|does))\b)"
_A_POC=("For my current banking and finance client I have run vendor due diligence, build-versus-buy assessments and proof-of-concept work for tokenized deposits and "
 "stablecoin issuance. We compared Hyperledger Besu/QBFT, ZKsync Prividium and Paladin on permissioning, privacy, finality and governance, and I prepared the architecture "
 "decisions, risk assessments and production-readiness evidence for the review boards. At Yahoo Finance I worked with Google on 2023 proofs of concept with Vertex AI, covering "
 "financial-research prompts, model customization, inference and cloud integration. In both I set the acceptance criteria first, measured against them, and put the result, the "
 "risks and the cost in a clear decision record.")
_Q_SALES=(r"\bquotas?\b(?! (?:system|management|limits?|enforcement|service))|\b(?:largest|biggest|average|typical|most complex)\b.{0,25}\b(?:deals?|deal sizes?|(?<!smart )contracts?|accounts?|acv|sales cycles?)\b"
 r"|\bco-?sell\w*|\b(?:cloud|aws|azure|gcp|google cloud) marketplaces?\b|\b(?:cloud|aws|azure|gcp|google cloud|channel) partner programs?\b|\bpartner programs?\b")
_Q_VENDORBUILD=(r"\b(?:built|build|made|created|shipped)\b.{0,60}\b(?:our (?:product|platform|tool|app)|lovable|bolt(?:\.new)?|replit|v0|windsurf|retool|bubble|webflow|framer|n8n|zapier)\b.{0,80}\b(?:links?|urls?|what|which|describe|show)\b"
 r"|\b(?:what|which|describe|show|links?|urls?)\b.{0,60}\b(?:built|build|made|created|shipped)\b.{0,40}\b(?:our (?:product|platform|tool|app)|lovable|bolt(?:\.new)?|replit|v0|windsurf|retool|bubble|webflow|framer|n8n|zapier)\b")
# 2026-12-29: more questions that used to stay blank or got a paragraph about something else; every answer from the two resumes or the applicant's own words.
_VERB=r"(?=.*\b(?:describe|tell (?:us|me)|share|explain|walk (?:us|me)|example|what|which|how|experience)\b)"
_Q_LAYAI=r"^(?=.*\b(?:explain|describe)\b)(?=.*\b(?:non-?technical|lay ?(?:man|person)\w*|business (?:user|leader|stakeholder|audience)s?|executives?|ceo|child|grand\w+|year[- ]old)\b)(?=.*\b(?:rag|retrieval[- ]augmented|llms?|language models?|ai agents?|agents|agentic|generative ai)\b)"
_A_LAYAI=("A language model is like a well-read new colleague who has never seen your files. With retrieval, it looks up the right pages in your own documents before it answers and shows which ones it "
 "used. An agent goes one step further: it can take steps for you, such as checking a system or preparing a draft, but only with the tools you give it and with your approval for anything that matters. What "
 "you gain is faster answers you can check. What you have to decide is which data it may see, what it may do alone, and how we measure whether it is right.")
_Q_NONTECH=r"^(?=.*\b(?:communicat\w*|explain\w*|present\w*|convey\w*|translat\w*)\b)(?=.*\b(?:technical|complex)\b)(?=.*\b(?:non-?technical|executives?|business (?:users?|leaders?|stakeholders?|audiences?|teams?)|c-?level|c-?suite)\b)"
_A_NONTECH=("I start from the decision the person has to make, not from the technology. I use one comparison from their own world, show the options with their cost, risk and time, and say plainly which one "
 "I would choose and why. The details stay ready for questions. At Hyperion AI I presented AI, blockchain and control trade-offs to institutional partners this way, and at Yahoo Finance it is how "
 "product, design, legal, security and compliance came to agree on one phased migration plan.")
_Q_CCBUILT=r"\b(?:what|which|describe|tell us)\b.{0,60}\b(?:built|build|made|created|shipped)\b.{0,40}\b(?:claude(?: code)?|cursor|copilot|codex|ai coding (?:tools?|agents?|assistants?)|coding agents?)\b"
_A_CCBUILT=("At Hyperion AI I built our benchmarking and agent-evaluation platform with Claude Code as a daily tool: parallel reviews of the platform's subsystems, its test and replay harnesses, debugging and "
 "code analysis, with every AI-written change going through the same evaluation gates and code review as hand-written code. For my current banking and finance client I led the adoption of Claude Code, GitHub "
 "Copilot, Cursor and CodeRabbit, and designed delivery pipelines where coding agents work behind automated pull-request reviews, security analysis, regression tests and a human release decision.")
_Q_IMPACT=r"^(?!.*\b(?:how many|percent)\b)(?=.*\b(?:what|describe|tell|share)\b).*\b(?:biggest|greatest|most significant|largest)\b.{0,30}\b(?:impact|contribution)\b"
_A_IMPACT=("As Chief Architect at Yahoo Finance I led the move of the quotes, charts, portfolios and research platform from bare metal to AWS: about 40M people a day and 150M a month use it, quotes stream at about "
 "5 ms, and the service runs 24x7. I directed 75+ engineers, senior managers and partners through a phased plan with agreed cutover and rollback steps. At Cadence I led the team that built the license "
 "platform behind more than 2 million daily enterprise checkouts.")
_Q_ENVIRON=r"^(?!.*\b(?:years|how many)\b)"+_VERB+r".*\b(?:customer|client|partner)(?:.?s)? (?:own )?(?:environments?|infrastructure|cloud|vpc|premises|systems)\b"
_A_ENVIRON=("At Hyperion AI I built multi-tenant white-label KYC/AML onboarding: Canton/Daml issuer, holder and verifier contracts, reusable credentials, Plaid verification and isolated ledger-backed audit "
 "trails. What makes a partner's environment harder than your own is that their identity, approval and control rules come first. I designed for that: tenants kept apart, a separate audit trail for each, and "
 "explicit approve, suspend, reactivate, revoke and verify steps, so every decision can be shown later. In my current work for a banking client the same holds: every change goes through the client's "
 "architecture and risk review boards with production-readiness evidence.")
_Q_ROADMAP=r"\b(?:customer|client)s?\b.{0,60}\b(?:asks?|asking|requests?|requesting|wants?|demands?|needs?)\b.{0,80}\b(?:roadmap|out of scope|outside (?:the |of (?:the )?)?(?:scope|product)|not (?:supported|support|on the)|doesn.?t (?:exist|support))\b"
_A_ROADMAP=("I find out what they need to get done before I talk about the feature. Often the goal can be met with what already exists or with a small change. If not, I write down the request, who else needs it, what "
 "it would cost and what it would push out, and bring that to the product owner with my recommendation. The customer gets a straight answer, and a date only when there is one.")
_Q_30CUST=r"\bfirst (?:30|60|90|thirty|sixty|ninety) days\b(?=.*\b(?:customers?|clients?|deployments?|forward[- ]deployed|fdes?)\b)|\b(?:customers?|clients?|forward[- ]deployed|fdes?)\b.*\bfirst (?:30|60|90|thirty|sixty|ninety) days\b"
_A_30CUST=("Learn how the customer works before writing much code: sit with the people who will use it, map the data, the systems and the security limits, and agree the one result that matters and how it will be "
 "measured. Then ship a small working slice early, measure it with them, and write down what we learned, so the next step is decided on evidence.")
_Q_90=r"\b(?:first|initial) (?:30|60|90|100|thirty|sixty|ninety)(?:[-/ ]\w+){0,4} days?\b|\b30[-/ ]60[-/ ]90\b"
_A_90=("First I listen: to the team, the customers, the code, the incidents and the roadmap. In the first month I want to understand what hurts and what must not break, and ship something small myself. In the second "
 "month I would agree the two or three outcomes that matter with the leaders and the team, and remove the delivery problem that costs the most time. By day 90 there should be a clear technical direction, an owner "
 "for each area, and a few measures everyone can see.")
_Q_MODELS=r"^(?!.*\b(?:favou?rite|prefer\w*|how many|years)\b)(?=.*\b(?:which|what|list)\b).*\b(?:(?:ai|language|foundation|ml|llm|open[- ]weight) models?|llms?)\b.{0,60}\b(?:worked|work|used|use|using|experience|production|deployed|familiar)\b"
_A_MODELS=("OpenAI models at Yahoo Finance, in LangChain-based retrieval over news, SEC filings and fundamentals; Google's models on Vertex AI in 2023 proof-of-concept work; and open-weight models at Hyperion AI: "
 "Qwen (1.5B to 35B mixture-of-experts), gpt-oss-20B and Llama 3.3-70B, served and profiled with llama.cpp. In daily engineering work I use Claude and GPT.")
_Q_INDUSTRIES=r"^(?:what|which|list|please list)\b.{0,30}\b(?:industr(?:y|ies)|sectors?|verticals?)\b.{0,60}\b(?:worked|work|experience\w*|background)\b"
_A_INDUSTRIES=("Financial services for most of my career: trading, market data, risk, clearing and settlement at banks and brokers, and digital assets since 2018. Also consumer internet (Yahoo Finance), electronic "
 "design software (Cadence), and two startups I co-founded in crypto trading and AI (Motocho and Hyperion AI).")
_Q_STABLE=r"^(?!.*\b(?:how many|years|go[- ]to[- ]market|gtm|llms?|nlp|tokenizers?|bpe|prompts?)\b)"+_VERB+r".*\b(?:stable-?coins?|tokeni[sz](?:ation|ing|ed)|real[- ]world assets?|rwas?|erc-?3643|smart[- ]contracts?|(?:crypto|digital[- ]asset|institutional|wallet) custody)\b"
_A_STABLE=("Stablecoins and tokenized deposits are my current work. For a banking and finance client I architect tokenized deposits, stablecoin issuance and redemption, and mint/burn orchestration that connects cash "
 "management and the books of record with on-chain transactions. I lead a gold-backed ERC-3643 token and permissioned ERC-20 stablecoins for African banking partners, with identity-based permissions and "
 "reserve-gated issuance. Custody is Fireblocks-based with MPC signing and HSM-backed keys, and Temporal and Kafka workflows prevent duplicate issuance and reconcile ledgers, custody records and token supply.")
_Q_RECENTCODE=r"^(?!.*\b(?:how many|how much|percent\w*|hours|years|scenario|accuracy|customer|this position)\b)(?!.*%)(?=.*\b(?:describe|tell (?:us|me)|share|what|which|how)\b).*(?:\b(?:you|your)\b.{0,50}\b(?:cod(?:e|ed|ing)|hands[- ]on|programm\w*)\b.{0,50}\b(?:last|past|recent\w*)\b|\b(?:last|past)\b.{0,20}\b(?:months?|weeks?|year)\b.{0,50}\byou\b.{0,30}\b(?:cod(?:e|ed|ing)|hands[- ]on|programm\w*)\b)"
_A_RECENTCODE=("I still write and review critical-path code. Until June 2026, at Hyperion AI, that was the agent orchestration loop, MCP servers and a Python/llama.cpp evaluation platform, next to Rust, C++17 and Go "
 "services for chain data. Now, for a banking and finance client, it is architecture, prototypes and code reviews for tokenized deposits and stablecoins with a team of eight, using Claude Code, Copilot and "
 "Cursor behind automated reviews, regression tests and quality gates.")
_Q_STYLE=r"\b(?:leadership|management|managerial) (?:style|philosophy|approach|principles)\b|\bhow (?:do|would) you (?:lead|manage) (?:a |your |an )?(?:\w+ )?(?:team|people|engineers|organi[sz]ation)\b|\b(?:good|great|strong|effective|successful|excellent) (?:engineering |technical |tech |team |people )?(?:leader(?:ship|s)?|manage(?:rs?|ment))\b.{0,30}\b(?:look|mean|do|stand)\w*|\bwhat (?:makes|is|defines) (?:a |an )?(?:good|great|strong|effective|successful|excellent) (?:engineering |technical |tech |team |people )?(?:leader|manage(?:r|ment)|leadership)\b"
_A_STYLE=("I set a clear technical direction and a small number of standards, then give strong leads real ownership and stay close enough to the work to make informed trade-offs. Design and incident reviews stay "
 "concrete and without blame. I keep my own hands in the critical path, so decisions rest on what I have seen and not only on reports. I have led this way at every size: 8 engineers today, a 15+ founding team "
 "at Hyperion AI, 75+ engineers, senior managers and partners at Yahoo Finance, and a 50+ organization at JPMorgan Chase.")
_Q_SELF=r"^(?!.*\b(?:why|interest\w*|excit\w*|weakness\w*)\b).*(?:\b(?:about|introduce|describe) yourself\b(?! as\b| in (?:one|two|three|\d) words?)|\belevator pitch\b|\bwalk us through your (?:background|career|resume|cv|experience|journey)\b|\b(?:tell|share|what'?s|what is)\b.{0,20}\byour (?:story|journey)\b|\bwho are you\b\s*[?.]?$)"
_A_SELF=("I lead a digital-asset engineering team of 8 for a banking and finance client: tokenized deposits, stablecoin issuance and redemption, custody and settlement. Before that I was CTO and technical co-founder "
 "of Hyperion AI (2023-2026), where I built the agentic AI platform with a 15+ founding team, and Chief Architect at Yahoo Finance, where I led 75+ engineers and partners through the move of a platform with about "
 "40M daily users to AWS. Earlier I built sub-250-microsecond execution paths and led a 50+ person organization at JPMorgan Chase. I still write critical-path code in Python, Rust, Go and C++.")
_Q_STRENGTH=r"^(?!.*\b(?:weakness\w*|(?:this|the) (?:role|position|job|posting))\b).*(?:\byour (?:\w+ ){0,3}(?:strengths?|super-?powers?)\b|\b(?:strengths?|super-?powers?) (?:do |that )?you\b|\bwhat are you (?:\w+ )?(?:best|great|exceptional|world[- ]class) at\b|\bwhat do you do (?:best|better than)\b)"
_A_STRENGTH=("I combine architecture and leadership with hands-on delivery in systems where mistakes are expensive. At JPMorgan Chase that meant sub-250-microsecond execution paths and a 50+ person organization; at Yahoo "
 "Finance, the move of a platform with about 40M daily users to AWS with 75+ engineers and partners; today, tokenized-deposit infrastructure for a banking and finance client. I set the direction, and I still "
 "write and review the critical code myself.")
# availability for a talk is no start date; working days; earlier employers (2026-12-31)
_Q_TALK=r"(?=.*\bavailab\w*)(?=.*\b(?:interview\w*|phone (?:call|screen)|(?:for|to) (?:an? )?(?:[\w-]+ ){0,2}(?:call|chat|conversation|meeting|meet|speak|talk|connect)|time ?slots?|times? (?:this|next) week)\b)(?!.*\bavailability to start\b)|\b(?:best|good|preferred|convenient) (?:days?|times?)\b.{0,40}\b(?:reach|call|contact|talk|speak|interview|meet)\b"
_Q_DAYS=r"\b(?:days|hours|shifts?)\b.{0,40}\bavailable (?:to work|for work)\b|\bavailab\w* to work\b.{0,40}\b(?:days|hours|shifts?)\b"
_NOPREV=r"^(?=.{0,110}$)(?!.*\b(?:phone|contact\w*|references?|supervisor|manager|reasons?|address|salary|compensation|pay|why|worked|work for|employed by|agreements?|restrict\w*|obligations?|clients?|customers?|(?:do|did|have|are|were|may|can|will|would) (?:you|we)|stack|projects?|accomplish\w*)\b)"
_Q_PREV1=_NOPREV+r".*\b(?:previous|prior|former) (?:employer|company)(?: name)?\b(?!s)\W*$"
_Q_PREVN=_NOPREV+r".*\b(?:previous|prior|former|past|last (?:two|three|2|3)) (?:employers|companies)\b"+r"|^(?=.{0,110}$)(?!.*\b(?:phone|contact\w*|references?|supervisor|manager|reasons?|address|salary|compensation|pay|why|agreements?|restrict\w*|obligations?|clients?|customers?|competitors?|stack|projects?|accomplish\w*|following|industry|industries|sectors?|crypto|similar|size|types?|kinds?|stage|admire|like to)\b)\W*(?:please )?(?:list|name|provide|share|what|which)\b.{0,24}\b(?:companies|employers|organi[sz]ations)\b(?: (?:that|where|which|at which|for which))?(?: (?:have )?you(?:'ve| have)?(?: previously)? (?:worked|been employed)\b| (?:for|from|in|over|during) the (?:last|past) )"
# contact details of somebody else (a reference, a supervisor, an earlier employer, a school) are never the applicant's own: phone and e-mail were filled in there until 2026-12-31
_OTHERS=r"(?:references?|referees?|supervisors?|managers?|emergency contacts?|recruiters?|spouses?|parents?|guardians?|relatives?|schools?|universit(?:y|ies)|colleges?|employers?|compan(?:y|ies)|agenc(?:y|ies)|colleagues?|referrers?|referrals?|hr)"
_CONT=r"(?:e-?mails?|phones?|telephones?|mobiles?|cell|numbers?|address(?:es)?|contact (?:info\w*|details?))"
_Q_OTHERS=r"^(?=.{0,90}$).*(?:\b"+_OTHERS+r"(?:['\u2019]s|s?['\u2019])?(?: ?(?:#|no\.? ?|number )?\d{1,2})?(?: ?[-\u2013:,|])? (?:contact )?(?:work |mobile |cell |direct |business )?"+_CONT+r"\b|\b(?:e-?mail|phone|telephone|mobile|contact|address)(?: numbers?| address(?:es)?| info\w*| details?)? (?:of|for) (?:your |the |a |an |this |last |previous |prior |former )*(?:\w+ )?"+_OTHERS+r"\b)"
_Q_BOUND=r"^(?!.*\b(?:nda|non-?disclosure|confidential\w*)\b).*(?:\b(?:bound|subject|party|restricted|limited)\b.{0,12}\b(?:by|to)\b.{0,60}\b(?:agreements?|covenants?|obligations?|contracts?|non-?competes?)\b|\bnon-?(?:competes?|solicit\w*)\b|\brestrictive covenants?\b|\b(?:agreements?|obligations?|commitments?|covenants?)\b.{0,40}\b(?:restrict|limit|prevent|prohibit|interfere)\w*\b)"
_SPOKEN=r"^(?!.*\b(?:programming|coding|software|code|script\w*|tech\w*|develop\w*|engineer\w*|frameworks?|back-?end|query|translat\w*|locali[sz]\w*|models?|nlp)\b)"
_Q_FOREIGN=_SPOKEN+r".*(?:\bforeign languages?\b|\blanguages?\b.{0,30}\b(?:other than|besides|in addition to) english\b)"
_Q_SPOKEN=_SPOKEN+r"(?:.*(?:\blanguages?\b.{0,20}\b(?:fluent|fluently|fluency|speak|spoken|converse|native)\b|\b(?:fluent|fluency|speak|native)\b.{0,30}\blanguages?\b)|\W*languages?(?: spoken| proficiency)?\W*$)"
# 2026-12-31: yes/no facts and short topics asked as a text field (found with openq.py on 1,540 real questions)
_Q_REFD=r"^(?!\W*if\b)(?!.*\b(?:promot\w*|awards?|how)\b).*\b(?:were|was|are|have) you (?:ever |been |also )*(?:referred|recommended)\b|^did (?:any(?:one|body)|a|an|one|someone)\b.{0,90}\b(?:tell|told|refer(?:red)?|recommend(?:ed)?|introduced?) you\b"
_Q_CLRGET=r"\b(?:able|eligible|eligibility|willing|qualify|qualified)\b.{0,60}\b(?:clearance|public trust)\b"
_Q_CLRHAS=r"^(?=.*\b(?:do|have|are) you\b)(?!.*\b(?:obtain|sponsor\w*)\b).*\b(?:security clearance|active clearance|clearances?|ts ?/ ?sci)\b"
_Q_CERTHAS=r"^(?=.*\b(?:do|have|are) you\b)(?!.*\b(?:willing|plan\w*|able to|birth|degree|diploma|claude|anthropic|certify|train\w*|experience|implement\w*|led|manag\w*|iso|soc)\b).*\b(?:hold|have|possess|earned|obtained|completed|are you)\b.{0,90}\b(?:certifications?|certified|certificates?)\b"
_Q_CERTLIST=r"^(?!.*\b(?:claude|anthropic|degree|education)\b)\W*(?:please )?(?:list|provide|enter|specify|what|which)\b.{0,60}\bcertifications?\b.{0,40}$"
_Q_LLMUSE=r"^(?!.*\b(?:train\w*|fine-?tun\w*|deploy\w*|production|serv(?:e|ed|ing)|built|build)\b).*(?:\b(?:preferred|favou?rite|go-to|primary)\b.{0,20}\b(?:llms?|ai models?|(?:large )?language models?|ai assistants?)\b|\b(?:which|what) (?:llms?|ai models?|ai assistants?) do you (?:use|prefer|like|rely on)\b|\buse cases? for different (?:llms?|models?)\b)"
_A_LLMUSE=("Claude for coding and design, GPT for testing, Cursor for general coding, Lovable for prototyping, and Perplexity for research. Whatever they produce goes through tests, automated review and a human check before release.")   # the applicant's own statement of 2026-10-02
_Q_INTTOOL=r"^(?!.*\b(?:how many|years|scale of|rate)\b)(?=.*\b(?:experience|describe|tell|built|build|building|have you|worked)\b).*\b(?:internal (?:\w+ )?(?:tools?|tooling|platforms?)|developer (?:platforms?|tools?|tooling|productivity))\b"
_A_INTTOOL=("At Hyperion AI (2023-2026) I built a model-and-agent evaluation platform in Python and llama.cpp: benchmark jobs, saved-run comparisons, live agent timelines, scorecards and downloadable evidence. In my current work I lead the "
 "adoption of AI coding agents in the delivery pipeline, with automated PR review, security analysis, regression tests and quality gates. Earlier I built replay, test and regression infrastructure for trading systems at "
 "JPMorgan Chase and deployment pipelines at Barclays Capital.")
_Q_ANALYSIS=r"^(?!.*\b(?:how many|years|scale of|rate)\b)(?=.*\b(?:experience|describe|tell|comfortable)\b).*\bdata (?:analysis|analytics)\b"
_A_ANALYSIS=("I have done data analysis in several roles. At Hyperion AI (2023-2026) I compared model and agent runs on a 121-measure scorecard with saved-run comparisons and downloadable evidence; at Yahoo Finance I worked on recommendation "
 "models in TensorFlow and TFX with drift detection and bias audits; at Bloomberg I designed reconciliation and reporting tools for fixed income. I work in Python and SQL.")
TALK_TEXT=[(_Q_REFD,"No"),(_Q_CLRGET,"Yes. I am a U.S. citizen and have not held a clearance before."),(_Q_CLRHAS,"No. I have never held a U.S. security clearance."),(_Q_CERTHAS,"No"),(_Q_CERTLIST,"None"),(_Q_LLMUSE,_A_LLMUSE),(_Q_INTTOOL,_A_INTTOOL),(_Q_ANALYSIS,_A_ANALYSIS),
 (_Q_OTHERS,"__ASK__"),(_Q_BOUND,"No. I have no non-compete, non-solicitation or other obligation to a current or former employer that would restrict this work."),(_Q_FOREIGN,"Tamil, Hindi"),(_Q_SPOKEN,"English (fluent), Tamil, Hindi"),(r"^if part[- ]time\b","N/A (full-time)"),(_Q_TALK,"Weekdays, flexible during business hours (Pacific Time)"),(_Q_DAYS,"Monday to Friday, full-time"),
 (_WA_HOME.replace("[^?]","[^?]")+r".*\bhow many days\b.{0,60}\b(?:office|on-?site|in[- ]person)\b","3-4 days a week"),   # as in the lists of choices; five days is the applicant's decision
 (r"^(?!.*\b(?:reimburs\w*|this job|the role|does|percentage number)\b).*(?:\btravel\w* (?:percent\w*|%)|\bpercent(?:age)?\b.{0,40}\btravel|\bhow (?:much|often)\b.{0,40}\btravel\b)","Up to 25%"),
 (_Q_PREV1,"Yahoo Finance (Senior Director / Distinguished Architect, 2022-2023)"),
 (_Q_PREVN,"Hyperion AI (2023-2026), Yahoo Finance (2022-2023), Motocho (2021-2022), Cadence Design Systems (2019-2021), Ankr (2018-2019), Morgan Stanley (2017-2018), JPMorgan Chase (2014-2016)")]
_Q_CUST=r"^(?!.*\b(?:quotas?|sales|sold|sell\w*|refunds?|relatives?|conflicts?|employed|government|non-?solicit\w*|restrict\w*|compete\w*|difficult|angry|unhappy|frustrat\w*|disagree\w*|complain\w*|failed|acquisition|churn)\b).*(?:\b(?:experience|work(?:ed|ing)?|comfortable|example|describe|interact\w*|engag\w*)\b.{0,60}\b(?:with|facing|in front of) (?:\w+ ){0,3}(?:customers?|clients?|end[- ]users?)\b(?!['\u2019]| (?:data|success|support|service|portals?|side|librar\w*|apps?|sdks?|systems?|software|code))|\b(?:types?|kinds?) of (?:clients|customers)\b.{0,30}\b(?:have you|did you|you have|you[\'\u2019]ve)\b|\b(?:customer|client)[- ]facing\b(?! (?:apps?|products?|features?|software|systems?|platforms?|api)))"
_A_CUST=("Today I lead a digital-asset engineering team of 8 for a banking and finance client and work with its banking partners on tokenized deposits, stablecoin issuance and settlement: requirements, vendor due "
 "diligence, proofs of concept and the architecture evidence their review boards need. At Hyperion AI (2023-2026) I presented AI, blockchain and control trade-offs to institutional partners and turned the findings into "
 "engineering priorities. Earlier I delivered systems as a consultant for JPMorgan Chase, Goldman Sachs, Tradeweb and BEA Systems.")
_Q_HIRE=r"^(?!.*\b(?:other companies|our (?:\w+ )?(?:hiring|recruit\w*|interview)|accommodat\w*|recruiters?|hiring manager|currently interviewing)\b).*(?:\b(?:approach|philosophy|experience|how (?:do|would|have|did) you|strategy)\b.{0,60}\b(?:hir(?:e|ing)|recruit(?:ing)?|interview(?:ing)? (?:engineers|candidates|developers))\b|\bhiring (?:philosophy|approach|style|experience)\b|\blook for\b.{0,30}\b(?:hire|hiring|candidates?|recruiting)\b|\b(?:buil(?:t|d|ding)|grow(?:n|ing)?|scal(?:e|ed|ing)) (?:and (?:\w+ )?)?(?:an? |the |your |out )*(?:\w+ ){0,2}teams? from (?:scratch|zero|the ground)\b)"
_A_HIRE=("I own hiring and coaching in my teams. At Motocho I was responsible for architecture, hiring and delivery across blockchain, mobile, backend and cloud; at Hyperion AI (2023-2026) I led a founding team of 15+; at "
 "Yahoo Finance I directed 75+ engineers, senior managers and partners. I look for clear reasoning about trade-offs and for ownership of what someone ships, and I stay close enough to the code to coach on it.")
_Q_REG=r"\b(?:highly )?regulated (?:industr\w*|environments?|spaces?|markets?|domains?|sectors?|settings?|compan\w*)\b"
_A_REG=("Most of my career has been in regulated finance: Bloomberg, JPMorgan Chase, Morgan Stanley, Bank of America Merrill Lynch and Barclays Capital, with reconciliation, limit checks, settlement evidence and audit trails "
 "built into the systems. At Hyperion AI (2023-2026) I built KYC/AML onboarding and ledger-backed audit trails, and for my current banking and finance client I prepare architecture decisions and the evidence its review boards ask for.")
_Q_FAVLANG=r"\bfavou?rite (?:programming |coding )?languages?\b|\bwhich (?:programming |coding )?language do you (?:like|enjoy|prefer)\b.{0,30}\bwhy\b"
_A_FAVLANG=("C++ is the language I have used longest, from multithreaded market-data systems and the sub-250-microsecond execution paths at JPMorgan Chase to a C++17 smart order router at Motocho. Today I choose by the job: "
 "Python for AI services and evaluation, Go for backend services, C++ and Rust where latency matters.")
_Q_ZERO=r"^(?!.*\b(?:how many|years|scale of|rate)\b)"+_VERB+r".*\b(?:(?:0|zero)[- ]?(?:to|-)[- ]?(?:1|one)|from (?:scratch|zero|the ground up))\b"
_A_ZERO=("I have built from zero twice: as CTO and technical co-founder of Hyperion AI (agentic AI platform, open-weight model serving, benchmarking, and digital-asset systems) and as co-founder of Motocho (a C++17 "
 "smart order router for major decentralized exchanges, with mobile clients and DeFi services). At Hyperion AI I stayed in the critical-path code in Python, Rust, Go and C++ while leading a 15+ founding team, "
 "from the first architecture to partner demonstrations. I pick the smallest version that proves the idea, instrument it, and harden what users actually use.")
_Q_STARTUPX=r"^(?!.*\b(?:how many|years|comfortable|excited|why)\b)(?=.*\b(?:describe|tell (?:us|me)|share|what)\b).*\bexperience\b.{0,50}\b(?:early[- ]stage|start-?ups?|founding team)\b"
_A_STARTUPX=("I co-founded two companies: Motocho (2021-2022), where I built a smart order routing platform for crypto trading and scaled the engineering team to 35, and Hyperion AI (2023-2026), an agentic AI and "
 "digital-asset platform with a 15+ founding team. In both I set the architecture, hired, stayed in the critical code and worked with partners, so open questions, a fast pace and wide ownership are familiar "
 "ground.")
# "Have you ever been terminated from or asked to leave a position?": No (the applicant's own answer of 2026-12-30). ("Have you had to let someone go?" is another question; layoffs and
# contracts that were not renewed are not covered by that answer and stay with the applicant.)
_Q_LAIDOFF=r"^(?!.*\b(?:military|employees?|staff|someone|reports)\b).*?\b(?:have you|were you|did you)\b[^?]{0,60}\b(?:laid[- ]off|lay-?offs?|not (?:been )?renewed|non-?renewal|position (?:was )?eliminated)\b"
_Q_FIRED=r"^(?!.*\b(?:military|armed forces|national guard|reserves)\b).*?\b(?:have you|were you|did you)\b[^?]{0,40}\b(?:been |ever )?(?:fired|terminated|dismissed|discharged|let go|asked to (?:resign|leave)|involuntarily (?:terminated|separated))\b(?![^?]{0,30}(?:employees?|staff|someone|reports))"
_Q_VALUES=r"\b(?:which|what|one|any|some) of (?:our |these |those |the |the following )?(?:\w+ )?(?:core |company |corporate |cultural )?values\b|\b(?:core|company|our|these) values?\b.{0,120}\b(?:speaks?|resonat\w*|relate|stands? out|identify|embod\w*|lived?|connect\w*|most to you)\b"   # which of the employer's values speaks to the applicant is the applicant's own choice (2026-12-29: "elaborate on one of values that speaks most to you" got a leadership paragraph that names none)
_Q_EXT=r"^(your |work |office |home |mobile |business |cell |primary )?(phone|telephone|tel\.?|contact)? ?(number)? ?(ext\b\.?|extension)( (number|no\.?|#|code))?\s*(\(.{0,40}\))?\s*[*:]?\s*$"   # 2026-12-29: a phone extension box got the whole phone number from the phone rule; there is none, so it stays empty
# 2026-12-29 (Oracle Recruiting forms): the follow-up to "How did you hear?", where the degree is from, bars by a regulator
_Q_SOCIAL=r"^\W*if (you (selected|chose|answered|picked) )?.{0,3}social media.{0,40}\b(which|what|specify|name)\b.{0,30}$|^\W*(please )?(specify |select |indicate |choose |if .{0,40}, )?(which|what|the|name of (the )?)\s*(social (media|network(ing)?)|online job board|job ?board|job site|job search (site|engine))( platform| site| channel| website| outlet| network)?s?( (did you|was it|have you|you) .{0,60})?\W*$"
_Q_SCHOOL=r"^(?!.*(high school|secondary|diploma))(?:\W*(please )?(where|from (which|what)|(which|what) (school|university|college|institution|educational institution))\b.{0,60}\b(obtain|receiv|earn|attend|complet|graduat)\w*\b.{0,60}(degree|education|\?|$)|^\W*(name of )?(the )?(school|university|college|institution)( name| attended| or university)?\W*$)"
_Q_BARRED=r"^\W*(have|are|were) you\b(?!.*(licen[cs]e|school|colleg|universit)).{0,60}\b(suspended|barred|debarred|disbarred|enjoined|censured)\b.{0,160}\b(sec|finra|pcaob|nfa|cftc|accounting oversight|securities|issuer|broker|dealer|exchange|regulat\w*|commission)\b"
_Q_MOVEOUT=r"\b(?:plan|planning|intend|intending|expect|expecting) (?:to|on) (?:move|moving|relocate|relocating)\b.{0,40}\b(?:out of|from|outside|away)\b"   # Squarespace: "Do you plan to move out of the state/country in which you currently reside within the next 6-12 months?": the applicant's own plans, left to the applicant
# 2026-12-30 (applicant: "Use common sense based upon my resume for the remaining questions"): "something that isn't on your resume" gets the languages the applicant named themselves
# (English, Tamil and Hindi; neither resume lists them); a favorite restaurant gets a neutral line, never an invented place
_Q_OFFRESUME=r"^(?!.*\b(?:certificat|licen[cs]e|education|employment|qualification|reference|salary|gap)).*\b(?:something|anything|one thing|a fact|what.{0,30}(?:should|would) we)\b.{0,90}\b(?:is ?n.?t|isn.?t|is not|aren.?t|not|won.?t|can.?t|wouldn.?t|doesn.?t|beyond|outside)\b[^.?!]{0,60}\b(?:resume|r\u00e9sum\u00e9|cv)\b"
_A_OFFRESUME="My resume doesn't mention that I speak English, Tamil and Hindi. I have led engineering teams across the United States, the United Kingdom and India, so clear communication across places and cultures matters to me."
_Q_FAVPLACE=r"favou?rite (?:local )?(?:restaurants?|places? to eat)\b"
_A_FAVPLACE="I don't have a single favorite. I enjoy trying good local places around the San Francisco Bay Area."
# 2026-12-31 (product roles: "tell us about a technical product you owned: the users and problem, the decisions, how you measured success, what changed after launch"): the
# evaluation platform of both resumes (users, decisions and measures are the resumes' own; no usage or revenue figures, none are on file)
_Q_PRODUCT=r"^(?!.*\b(?:consumer|mobile|b2c|e-?commerce|marketplace|hardware|physical|our product|this product|end[- ]to[- ]end)\b)(?=.*\bproducts? (?:(?:that|which) )?you(?:.?ve| have)? (?:personally |recently |previously )?(?:owned|managed|led|shipped|launched|built|worked on)\b)(?=.*\b(?:users?|problems?|decisions?|success|measur\w+|metrics?|after launch|outcomes?|trade-?offs?)\b)"
_A_PRODUCT="Hyperion AI's model-and-agent evaluation platform, which I owned as CTO and built hands-on. Users and problem: engineers and reviewers had to choose open-weight models and agent designs for financial workflows, and one-off tests could not be compared. Decisions: the same versioned workloads for every run; correctness gates first, so a fast wrong answer does not count; a 121-measure scorecard with 13 comparability checks, informed by MLPerf Inference and BFCL; live agent timelines, saved-run comparisons and downloadable evidence; tools behind role-based allowlists, schema validation, execution budgets and approval gates. How I measured success: correct tool calls and results first, then time to first token, time per output token and throughput on repeatable runs. What changed: model and platform decisions rested on that evidence, and the findings, together with partners' feedback, became our engineering priorities."
_Q_EVALCHANGE=r"\b(?:evaluations?|evals?|failure analys[ie]s|error analys[ie]s)\b.{0,80}\b(?:changed?|influenced?|shaped?|shifted|drove|informed?|altered)\b.{0,60}\b(?:products?|roadmap|priorit\w+|decisions?|direction)\b"
_A_EVALCHANGE="At Hyperion AI evaluation was the gate for platform decisions. Every model and agent run went through the same versioned workloads, correctness gates, 121 measures and 13 comparability checks, with traces we could replay when a run failed. The findings, together with partners' feedback, were translated into engineering priorities: which open models to serve, and keeping our own independently measurable agent loop while we evaluated LangGraph, CrewAI and AutoGen next to it."
_Q_EVALEXP=r"^(?!.*\b(?:years?|how many|how long)\b)(?=.*\b(?:experience|background|worked|built|familiar\w*)\b).*\b(?:evals\b|(?:llm|ai|agent|model|ml)[- ]?evals?\b|(?:llm|ai|agent|model) evaluations?\b|evaluation (?:suites?|frameworks?|harness\w*|pipelines?|platforms?|systems?)|evaluating (?:llms?|agents?|models?|ai\b))"
_A_EVALEXP="At Hyperion AI I built a Python/llama.cpp model-and-agent evaluation platform: benchmark jobs, saved-run comparisons, live agent timelines and a 121-measure scorecard with 13 comparability checks, informed by MLPerf Inference and BFCL. Correctness gates come first, so a fast wrong answer does not count, and every run leaves a trace that can be replayed. I compared Qwen, gpt-oss and Llama models on it."
_Q_MSG=(r"^\W*(?:(?:add|write|leave|include|send|type)(?: us)?(?: a| an| your)? )?(?:your |a )?(?:short |brief |quick |personal |optional )?(?:message|note)(?: (?:to|for) (?:the |our |your )?(?:(?:hiring|recruiting|recruitment|talent|people)(?: acquisition)? )?(?:teams?|managers?|recruiters?|company))?\W*(?:\(?optional\)?)?\W*$"
 r"|\b(?:message|note) (?:to|for) (?:the |our |your )?(?:hiring|recruiting|recruitment|talent)(?: acquisition)? (?:teams?|managers?)\b|\blet (?:the company|us|the hiring team) know about your interest\b")   # 2027-01-01: the message box of SmartRecruiters and others stayed empty
FRONT_TEXT=[
 (_Q_MSG, (ANS.get("why_us") or "\x00WHY_US\x00")),
 (_Q_OFFRESUME, _A_OFFRESUME),
 (_Q_PRODUCT, _A_PRODUCT),
 (_Q_EVALCHANGE, _A_EVALCHANGE),
 (_Q_EVALEXP, _A_EVALEXP),
 (_Q_FAVPLACE, _A_FAVPLACE),
 (_Q_MOVEOUT, ""),
 (_Q_SOCIAL, "LinkedIn"),
 (_Q_SCHOOL, "University of Madras"),
 (r"^\W*(total |overall |relevant |work |professional )*(years of )?experience\W*(\(?in )?\(?(years|yrs)\)?\W*$", "25"),   # Zoho's standard field "Experience in Years"
 (_Q_EXT, ""),
 (_Q_VALUES, ""),
 (r"^(?=.*\b(?:how many|number of|total)\b)(?=.*\byears?\b)(?!.*\b(?:describe|explain|director|vp|vice president)\b)(?=.*\b(?:(?:executive|senior)(?:[- ]level)?(?: \w+)? leadership|executive[- ](?:level )?(?:leader|management|role|position|capacity|experience)s?)\b)", "10"),   # applicant 2026-12-30
 (_Q_LAIDOFF, ""),
 (_Q_FIRED, "No"),
 (_Q_SALES, ""),
 (_Q_VENDORBUILD, ""),
 (_Q_POC, _A_POC),
 (_Q_STYLE, _A_STYLE),
 *TALK_TEXT,
 (_Q_SELF, _A_SELF),   # 2026-12-31: "Tell us about yourself" got the why-this-company text
 (_Q_STRENGTH, _A_STRENGTH),
 (_Q_CUST, _A_CUST),
 (_Q_HIRE, _A_HIRE),
 (_Q_REG, _A_REG),
 (_Q_FAVLANG, _A_FAVLANG),
 (_Q_ZERO, _A_ZERO),
 (_Q_STARTUPX, _A_STARTUPX),
 (_Q_LAYAI, _A_LAYAI),
 (_Q_NONTECH, _A_NONTECH),
 (_Q_CCBUILT, _A_CCBUILT),
 (_Q_IMPACT, _A_IMPACT),
 (_Q_30CUST, _A_30CUST),
 (_Q_90, _A_90),
 (_Q_ROADMAP, _A_ROADMAP),
 (_Q_MODELS, _A_MODELS),
 (_Q_INDUSTRIES, _A_INDUSTRIES),
 (_Q_STABLE, _A_STABLE),
 (_Q_RECENTCODE, _A_RECENTCODE),
 (_Q_ENVIRON, _A_ENVIRON),
 (_Q_AIQA, _A_AIQA),
 (_Q_REPORTS, "8 engineers today, for a banking and finance client. Before that: a team of 15+ at Hyperion AI (2023-2026), 75+ engineers, managers and partners at Yahoo Finance, and a 50+ organization at JPMorgan Chase."),
 (_Q_LINK, P.get("github") or "https://github.com/krishamb"),
 (_Q_STATUS, "Self-employed: enterprise architect (digital assets) for a banking and finance client"),
 (_Q_HARD, _A_HARD),
 (_Q_RELOC, "Santa Clara, California (San Francisco Bay Area). Yes, I am open to relocating."),
 (_Q_OTHER, "No hard deadlines. I am actively interviewing and can move quickly."),
 (r"\bwhat (?:are|have) you (?:been )?(?:currently |presently |now )?working on\b|\bwhat do you (?:currently )?work on\b|\b(?:describe|tell (?:us|me) about|what is|what's) your current (?:work|project|focus)s?\b", _A_STABLE),   # 2026-12-31: drew the former-employer "No"
 (_Q_DEBT, _A_DEBT), (_Q_CODEREV, _A_CODEREV), (_Q_DORA, _A_DORA), (_Q_POSTTRADE, _A_POSTTRADE), (_Q_APIS, _A_APIS), (_Q_ARCHDEC, _A_ARCHDEC),
 (_Q_EARLY, "Yes. I co-founded two companies, Motocho and Hyperion AI, and built the product and the team from zero in both, so an early-stage pace, open questions and wide ownership are familiar ground."),
 (_Q_PRIO, "I start from the outcome the customer or the business needs, rank the work by impact, risk and effort, and make the trade-offs explicit so everyone sees what moves and what waits. As Chief Architect at Yahoo Finance I aligned product, design, legal, security and compliance on one phased migration plan with agreed cutover and rollback points, which settled priorities before the teams started. At Hyperion AI measurements decided: a change to a model, prompt or tool went ahead only when it held up on the same evaluation scorecard."),
 (_Q_LAUNCH, "The largest was Yahoo Finance's move from bare metal to AWS, where I was Chief Architect for quotes, charts, portfolios, screeners and research: about 40M daily and 150M monthly users, quote streaming at about 5 ms, delivered in phases with agreed cutover and rollback steps. From zero, I built Hyperion AI's agentic platform as CTO and technical co-founder: MCP clients and 3 servers with 9 tools, a plan-validate-dispatch-replan loop with approval-gated actions, and an evaluation platform that compares models on the same versioned workloads."),
 (_Q_HISCHOOL, "__ASK__"),
 (_Q_CURNAME, "Hyperion AI"),
 (_Q_CURTEN, "About three and a half years (January 2023 to June 2026)"),
 (_Q_DEGSCHYR, "University of Madras, Bachelor of Engineering in Computer Science and Engineering, 1991-1995"),
 (_Q_DEGSCH, "Bachelor of Engineering, Computer Science and Engineering, University of Madras"),
 (_Q_UNI, "University of Madras"),
 (_Q_CONTING, "Yes, I am comfortable with a background check and with completed references."),
 (_Q_COMPLETE, "Yes"),
 (_Q_YEARSPLUS, _A_FIT),
 (_YQ+r"(?=.*\bazure\b)", ""),
]+[(_YQ+r"(?=.*(?:"+_r+r"))", "" if _n is None else str(_n)) for _r,_n in YEARS_OF]
# 2026-12-29 (a Workday form): "Have you ever worked for <company> as an employee or contractor in the past? ... we will not be able to move forward ..." was
# answered Yes by a relocation rule. The question itself decides: No, unless it names one of the applicant's real past employers.
_Q_WORKED_HERE=(r"^(?!.{0,160}\b(?:hyperion|yahoo|jp ?morgan|chase|morgan stanley|bank of america|merrill|barclays|bloomberg|cadence|ankr|motocho|mantara|hold brothers|compunnel|goldman|tradeweb|municipal credit|bea systems)\b)"
    r"\W*have you (?:ever |previously |at any time )*(?:worked|been employed) (?:for|at|by) (?!(?:an?|the|any|another|one|other|your)\b)[^?]{1,70}? as an? (?:employee|intern|contractor|consultant|temp\w*|contingent)\b")
_Q_RELATED=(r"^(?!.*\b(?:government\w*|officials?|politic\w*|public (?:office|sector)|customers?|clients?|suppliers?|vendors?|competitors?|auditors?|experience|field)\b)"
 r"(?:are (?:you|any of your (?:family|relatives)[\w ]{0,20})|is (?:any(?:one| member)|a member)|do you have (?:any |a )?(?:immediate )?(?:family|relatives?)|do (?:any of )?your (?:family|relatives))\b[^?]{0,60}?(?:\brelated (?:to|by)|\brelatives?|\bfamily members?|family|relatives)\b[^?]{0,120}\b(?:employees?|associates?|staff|team members?|anyone|someone|colleagues?|works?|working|employed)\b")   # 2026-12-29: relatives at the hiring company: none (RULES 2026-12-26)
_Q_MINYEARS=(r"^(?!.*\b(?:electrical|mechanical|civil|chemical|sales|security|data cent\w*|manufactur\w*|field|customer|support|solutions|product|project|program|network\w*|front[- ]?end|mobile|ios|android|salesforce|sap|servicenow|guidewire|react|angular|node(?:\.?js)?|ruby|scala|php|kotlin|swift|snowflake|dbt|tableau|health\w*|pharma\w*|biotech|embedded|firmware|hardware|robot\w*|games?|gaming|clearance|federal|government|director|executive|vp|c-level)\b)"
 r"(?:do|can) you (?:have|possess|bring)\b[^?]{0,40}?\b(?:[1-9]|1\d|2[0-5]|three|five|seven|eight|ten|twelve|fifteen|twenty)\s*(?:\+|or more|plus)?[ -]?\s*years?\b[^?]{0,60}\b(?:software|back[- ]?end|programming|distributed systems|technical architecture|system design)\b")   # "Do you have at least 8 years of experience across software engineering, ... or technical architecture?": 25+ years
# 2026-12-29 (a Workable form: "This is an in-office role. Can you work from our Austin, TX, or San Francisco, CA, office Monday-Friday?" had been answered Yes): roles that REQUIRE five
# days a week in the office are out in New York and in San Francisco (applicant 2026-12-22; replaces "5 days on-site OK in the Bay Area" of 2026-09-30), so the question stays with the applicant.
_Q_PAYWANT=(r"^(?!\W*(?:yes|no|is|are|do|does|did|would|will|can|could|have|has|may|should|i)\b)(?!.*\b(?:current(?:ly)?|present(?:ly)?|existing|previous|prior|last|most recent|hourly|per hour|an hour|daily|per day|day rate|equity|bonus|"
 r"commissions?|stock|options?|types?|frequency|period|schedule|currency|transparen\w*|history|align\w*|within|in line|comfortable|okay|agree\w*|fits?|match\w*|meets?|understand|acknowledge|confirm|does (?:this|that|it)|"
 r"is (?:this|that|it)|are you (?:ok\w*|comfortable|willing|able|open|fine|aligned|aware|authori\w*)|do you (?:agree|accept|have|understand|consent|need)|would you be|will you|can you|sales|customers?|clients?|budget|team)\b)(?=.*\b(?:salary|salaries|compensation|remuneration|ctc|wages?|pay)\b)(?=.*\b(?:expect\w*|desir\w*|target\w*|prefer\w*|ideal\w*|"
 r"minimum|lowest|look\w* for|seek\w*|requir\w*|range|wants?|hop\w* for|wish\w*|asking|goal)\b).{1,400}$")
_Q_OFFICE5=(r"^(?!.*\b(?:3|4|three|four)\s*(?:-|\u2013|\u2014|to|or)\s*(?:5|five)\b)(?!.*open to working (?:5|five) days onsite in one of our)(?!.*\b(?:remote|remotely|hybrid)\b)"
 r"(?=.*\b(?:on[- ]?site|in[- ]?office|in[- ]?person|office|headquarters|hq)\b)"
 r".*(?:\b(?:5|five)\s*(?:full\s*)?(?:days?|x)\b|\bmon(?:day)?s?\s*(?:-|\u2013|\u2014|to|through|thru)\s*fri(?:day)?s?\b|\b(?:every|each) (?:week|work|working |business )day\b)")
# 2026-12-29: "Do you have 15+ years of healthcare experience?", "... 7 years of product management experience?", "... experience in a contact center?" were all answered Yes by the
# general "Do you have ... experience" rule. Yes stays for technical questions (applicant 2026-10-08) and for healthcare without a number (applicant 2026-09-30); a number of years of
# leading or managing is compared with the dates in the resumes; an industry or a business function that is in neither resume is left to the applicant.
_NW={1:"one",2:"two",3:"three",4:"four",5:"five",6:"six",7:"seven",8:"eight",9:"nine",10:"ten",11:"eleven",12:"twelve",13:"thirteen",14:"fourteen",15:"fifteen",16:"sixteen",17:"seventeen",18:"eighteen",19:"nineteen",20:"twenty",25:"twenty[- ]five",30:"thirty"}
_YT_TAIL=r"\W{0,3}(?:\d{1,2}\W{0,3})?(?:or more|or greater|or above|plus)?[\s-]*(?:full |consecutive )?(?:years?|yrs?)\b"
def _yt(n): return r"\b(?:"+"|".join([str(i) for i in range(n,0,-1)]+[_NW[i] for i in sorted(_NW,reverse=True) if i<=n])+r")\b"+_YT_TAIL   # "10+ years", "fifteen (15) years", up to n
_YT=(r"^(?!.*\b(?:describe|explain|tell|share|detail|elaborate|list|briefly|years? of age|years? old|(?:last|past|previous|within|next|every)\b.{0,16}\byears?)\b)(?=.*\b(?:do you|have you|are you|can you|you have|you possess|you bring|minimum|at least)\b)"
 r"(?=.*\b(?:experience|leading|led|leadership|managing|managed|management|background|working|worked|responsib\w*)\b)")
_BIZ=(r"(?:contact[- ]cent(?:er|re)s?|call[- ]cent(?:er|re)s?|emergency (?:monitoring|response|dispatch)|clinical (?:trials?|research|operations|development)|pharma\w*|bio-?tech\w*|life[- ]sciences?|medical devices?|(?:medical|clinical|molecular|in[- ]vitro) diagnostics|diagnostics (?:industry|compan\w*|space|sector)|restaurants?|hospitality|hotels?"
 r"|airlines?|insurance|insur-?tech|claims(?![- ]based| (?:transform\w*|mapping|provider))|underwriting|retail(?:ers?|ing)?(?! bank)|e-?commerce|real[- ]estate|prop-?tech|legal[- ]tech\w*|law firms?|legal (?:industry|services|sector|domain|operations)|ed-?tech|higher ed\w*|k-?12|education (?:industry|sector|space|technology)"
 r"|(?:in|within) (?:the )?education|governments?|public[- ]sector|state and local|non-?profits?|(?:trade|professional|medical|membership|member[- ]based) associations?|(?:in|within|for|of|with) associations\b|membership organi[sz]ations?|automotive|aerospace|defen[cs]e(?![- ]in[- ]depth)|energy (?:industry|sector|space|efficiency|markets?|trading)|(?:in|within) (?:the )?(?:energy|utilities)|(?:electric|public|water|power|gas) utilit(?:y|ies)|utilities (?:industry|sector|space|compan\w*)|oil (?:and|&) gas|manufacturing|construction(?! of)|telecom\w*"
 r"|logistics|supply[- ]chain|transportation|trucking|freight|video games?|gaming|ad-?tech|advertising|marketing|hr[- ]?tech|payroll|human resources|accounting|bookkeeping|taxation|tax (?:industry|software|products?|domain)|agricultur\w*|sales\b(?! ?force)|selling"
 r"|business development|account management|customer success|p ?(?:&|and) ?l|profit and loss|m ?& ?a|mergers?|(?<!data )(?<!customer )(?<!user )acquisitions?|board of directors|(?<!latency )(?<!error )(?<!token )(?<!execution )(?<!memory )(?<!performance )budgets?"
 r"|fedramp|hitrust|cmmc|gxp|21 cfr|fund-?rais\w*|venture capital|hvac|mechanical|electrical engineering|event planning|community management)")
_YT_BIZ=_YT+r"(?=.*(?:"+_yt(30)+r".{0,120}?\b"+_BIZ+r"(?!\w)|\b"+_BIZ+r"(?!\w).{0,60}?"+_yt(30)+r"))"
_YT_HEALTH=_YT+r"(?=.*(?:"+_yt(30)+r".{0,120}?\b(?:health ?care|health[- ]?tech|medical|hospital|clinical)\b))"
_Q_BIZX=(r"^(?!.*\b(?:describe|explain|tell|share|detail|elaborate|list|briefly|clearance|officials?|cross[- ]?functional\w*|collaborat\w*|partner(?:ed|ing) with|stakeholders?)\b)(?=.*\b(?:do you (?:have|possess|bring)|have you (?:had|gained|got)|are you experienced)\b)"
 r"(?=.*(?:\b(?:experienced?|expertise|background(?! (?:check|screen)))\b.{0,60}?\b"+_BIZ+r"(?!\w)|\b"+_BIZ+r"(?!\w)(?:[ -][\w/&-]+){0,3}[ -](?:experience|expertise|background)\b))")
_EXEC=r"\b(?:executive|c-?suite|c-?level|cxo|director|vp|vice president|cto|cio|chief)\b"
def _yt_subject(rx,n): return [(_YT+r"(?=.*(?:"+_yt(n)+r".{0,120}?(?:"+rx+r")|(?:"+rx+r").{0,60}?"+_yt(n)+r"))",["Yes","yes","Y","__YEARS__%d"%n]),(_YT+r"(?=.*(?:"+_yt(30)+r".{0,120}?(?:"+rx+r")|(?:"+rx+r").{0,60}?"+_yt(30)+r"))",["__ASK__"])]
_EXECL=r"\b(?:executive|senior)(?:[- ]level)?(?: \w+)? leadership\b|\bexecutive[- ](?:level )?(?:leader|management|role|position|capacity|experience)s?\b|\bleadership (?:role|position|experience|capacity)s? at (?:the |an? )?executive\b"   # applicant 2026-12-30: "10+ years in executive leadership? yes"
_STRAT=r"\b(?:technology|digital|it|information technology|enterprise|transformation|ai|architecture)(?: (?:and|&|or) \w+| ?/ ?\w+)?(?:[- ]transformation)? (?:strateg\w*|roadmaps?)\b|\bdigital[- ]transformations?\b|\bstrateg\w* (?:for|of) (?:enterprise )?(?:technology|digital|it)\b"   # applicant 2026-12-30: "15+ years in technology strategy? yes"
_CTOONLY=r"^(?!.*\b(?:executive|c-?suite|c-?level|cxo|director|vp|vice president|head of|leadership|equivalent|similar)\b)"
_YRX={n:rx for rx,n in YEARS_OF[1:4]}   # managing managers 3, managing people 15, leading 20
YEARS_MIN=[(_YT+r"(?=.*"+_yt(30)+r".{0,120}?(?:"+YEARS_OF[0][0]+r"))",["__ASK__"]),(_YT_BIZ,["__ASK__"]),(_YT_HEALTH,["__ASK__"])]+_yt_subject(_STRAT,15)+_yt_subject(_EXECL,10)+[(_CTOONLY+_rx[1:],_an) for _rx,_an in _yt_subject(r"\b(?:cto|chief technology officer)\b",3)+[(_YT+r"(?=.*"+_yt(30)+r".{0,120}?\b(?:cio|chief information officer|cpo|coo|cfo|ciso|chief (?:product|operating|data|security|ai) officer)\b)",["__ASK__"])]]+_yt_subject(_EXEC,5)+_yt_subject(_YRX[3],3)+_yt_subject(_YRX[15],15)+_yt_subject(_YRX[20],20)+[(_Q_BIZX,["__ASK__"])]
# ---- 2026-12-31: 338 real multiple-choice questions answered on a made-up page. A place the applicant does not live in is never claimed ("Yes, I am local" for New York was), a place near home is.
_BAYP=r"(?:san francisco|bay area|\bsf\b|silicon valley|south bay|(?:the|sf) peninsula|san jos[e\u00e9]|santa clara|palo alto|mountain view|sunnyvale|menlo park|redwood (?:city|shores)|san mateo|cupertino|milpitas|fremont|oakland|berkeley(?! heights)|emeryville|foster city|burlingame|los gatos|pleasanton|san ramon|walnut creek|hayward|san leandro|san bruno|millbrae|daly city|castro valley|redwood shores|moffett field|half moon bay|mill valley|sausalito|petaluma|novato|livermore|union city|san rafael|los altos|san carlos|(?:belmont|brisbane|alameda|concord|stanford|danville|lafayette|richmond|saratoga|newark|dublin),? (?:ca\b|calif))"
_NYP=r"\b(?:new york|nyc|manhattan|brooklyn|tri-?state|new jersey|jersey city|hoboken)\b"
_CITYP=r"\b(?:charlotte|nashville|dallas|fort worth|plano|austin|houston|san antonio|denver|boulder|chicago|boston|cambridge|seattle|bellevue|redmond|atlanta|salt lake|lehi|phoenix|scottsdale|tempe|raleigh|durham|pittsburgh|philadelphia|washington|arlington|reston|mclean|herndon|columbus|detroit|ann arbor|minneapolis|st\.? louis|kansas city|miami|tampa|orlando|jacksonville|portland|san diego|irvine|los angeles|santa monica|orange county|sacramento|charleston|richmond|indianapolis|cincinnati|cleveland|baltimore|princeton|stamford|hartford|providence|milwaukee|omaha|louisville|memphis|new orleans|oklahoma city|tulsa|boise|las vegas|texas|florida|virginia|colorado|illinois|massachusetts|georgia)\b"
_LIVEP=r"\b(?:live|living|local|based (?:in|near|at|out of|within|around|locally)|located|reside|residing|commut\w*)\b"
_MOVEP=r"\b(?:willing|open|able|plan\w*|prepared)\b.{0,20}\b(?:relocat\w*|mov(?:e|ing)\b(?! (?:forward|ahead|on|along|through|your|this|the|to the next|to next)\b))"
_A_LOCAL=["Yes, I am local","Yes, I'm local","Yes, I am already local","Yes, I live in","Yes, I currently live","Yes, I am based in","Yes, I'm based in","Yes, I am currently based","Yes, I am located in","Yes, I'm located in","Yes, I am currently located","Yes, I reside","Yes, local","I am local","I'm local","I am already local","Already local","I live within commuting distance","I currently live within commuting distance","I am within commuting distance","I live within","I currently live in","I live in","I already live in","I am based in","I'm based in","I am currently based in","I am located in","I am currently located in","I reside in","Currently live","Currently based","Currently located","Local","No relocation needed","Yes","yes"]
_A_MOVE=["Yes, I am willing to relocate","Yes, I'm willing to relocate","Yes, willing to relocate","I am willing to relocate","I'm willing to relocate","No, but I am willing to relocate","No, but I'm willing to relocate","No, but willing to relocate","but I am willing to relocate","but willing to relocate","and willing to relocate","willing to relocate","I would relocate","would relocate","will relocate","open to relocating","open to relocation","open to relocate","able to relocate","plan to relocate","planning to relocate"]
_Q_HOMEORMOVE=r"^(?=.*"+_BAYP+r")(?=.*"+_LIVEP+r")(?=.*"+_MOVEP+r")"
_Q_LIVEORMOVE=r"^(?=.*"+_LIVEP+r")(?=.*"+_MOVEP+r")"
_Q_LIVENY=r"^(?!.*"+_BAYP+r")(?!.*\b(?:relocat\w*|willing|able to|open to|if you|authori[sz]\w*|sponsor\w*|visa)\b)(?=.*\b(?:are|do|is) (?:you|your)\b).*\b(?:live|living|based|located|reside|residing|local to)\b[^?.(]{0,30}"+_NYP
_NOPLACE=r"(?!.*(?:"+_BAYP+r"|"+_NYP+r"|"+_CITYP+r"|"+_WA_F+r"))"   # the question names no place itself
_OTHERP=_CITYP+r"|"+_WA_F
_NEARQ=r"^"+_NOPLACE+r"(?!.*\b(?:relocat\w*|if you|willing to|open to|plan\w*|able to|authori[sz]\w*|sponsor\w*|visa)\b)(?=.*\b(?:are|do|is) (?:you|your)\b)(?=.*(?:\bcommut\w* (?:distance|range|proximity)\b|\bwithin (?:a |an |\d+)[^?]{0,30}\b(?:commute|miles?|minutes?|hours?)\b|\b(?:are you|currently) (?:a )?local\b|\blocal to (?:the|our|this)\b|\b(?:live|living|reside|residing|based|located)\b[^?]{0,20}\b(?:near|nearby|close to|in the (?:same )?(?:area|city|metro|region))\b))"
_Q_WHEREQ=r"^"+_NOPLACE+r"(?=.*\b(?:describes?|indicate|select)\b.{0,30}\b(?:your|you)\b.{0,30}\b(?:location|relocation|proximity|commute|living situation)\b)"
PLACE_BAY=[[r"^"+_NOPLACE+r"if (?:you are |you're |you do |you don't )?(?:not )?\b.{0,60}\b(?:local|liv\w+|locat\w+|resid\w+|based|near)\b.{0,80}\b(?:relocat\w*|mov(?:e|ing))\b",["N/A","Not applicable","I already live","Already local","I am local","No","no"]],[_NEARQ,_A_LOCAL],[r"^"+_NOPLACE+_Q_LIVEORMOVE[1:],_A_LOCAL],[_Q_WHEREQ,_A_LOCAL[:-2]+_HOME]]   # the role's office is in the Bay Area and the question names no place (the filler gets the same two lists)
PLACE_NY=[[_NEARQ,_A_MOVE+["No","no"]],[r"^"+_NOPLACE+_Q_LIVEORMOVE[1:],_A_MOVE+["Yes","yes"]],[_Q_WHEREQ,_A_MOVE+_HOME]]   # ... in New York
_SKILLP=r"(?:python|golang|rust|c\+\+|java|sql|kubernetes|docker|aws|gcp|linux|kafka|postgres\w*|terraform|system design|distributed systems|micro-?services|llms?|solidity|blockchain|algorithms)(?![\w+-])"
# 2026-12-31: questions asked the other way round ("Is there anything that would prevent you from passing a background check?", "Do you object to ...?", "Are you unwilling to ...?") got the consent
# rules' "Yes" far below. Now: No where the straight question is a Yes, and the applicant's own answer everywhere else. A failed or refused test is a personal fact that is not on file.
_STOPS=r"(?:prevent\w*|preclud\w*|prohibit\w*|stop(?:s|ping)?|keep(?:s|ing)?|hinder\w*|interfer\w*|limit(?:s|ing)?|restrict(?:s|ing)?|imped\w*|inhibit\w*|disqualif\w*|unable|not (?:be )?(?:able|eligible|willing|pass|perform|contact|start|work|meet|fulfil\w*)|can ?not|can['\u2019]t|couldn['\u2019]t|wouldn['\u2019]t|won['\u2019]t|shouldn['\u2019]t|should not|would not|could not|come up|show up|appear|surface)"
_NEGQ=(r"(?:\b(?:is|are|was|were) there (?:any(?:thing|one)?|something|a reason)\b[^?.]{0,90}\b"+_STOPS+r"\b"
       r"|\b(?:would|will|could|might|does|may) (?:anything|any (?:part|aspect|information|issue|reason)s?)\b[^?.]{0,90}\b"+_STOPS+r"\b"
       r"|\b(?:aware|know) of any(?:thing)?\b[^?.]{0,90}\b"+_STOPS+r"\b"
       r"|\b(?:do|would|did|will) you (?:have|foresee|anticipate|see|know of|expect) (?:any|an?|some)\b(?:(?!\b(?:experience|knowledge|examples?|familiar\w*|questions?)\b)[^?.]){0,30}\b(?:objections?|concerns?|reservations?|problems?|issues?|hesitations?|difficult(?:y|ies)|obstacles?)\b"
       r"|\b(?:do|would) you (?:object|oppose|decline|refuse)\b"
       r"|\bare you (?:unable|unwilling|opposed)\b)")
_SCREEN=r"(?:\b(?:background|drug|criminal|reference|pre-?employment|credit|education|employment|exclusions?|sanctions?)\b[^?.]{0,40}\b(?:checks?|screen\w*|tests?|verifications?|investigations?)\b)"
_NEGOK=(r"(?:"+_SCREEN+r"|\b(?:perform\w*|carry out|fulfil\w*|meet\w*)\b[^?.]{0,60}\b(?:functions?|duties|requirements?|responsibilities|tasks)\b"
        r"|\b(?:start(?:ing)?|begin(?:ning)?)\b[^?.]{0,30}\b(?:immediately|within|by|on|date|work|this (?:role|job|position)|employment|in \d|30|60)\b"
        r"|\b(?:privacy|terms|polic(?:y|ies)|personal data|data processing|processing of)\b|\b(?:agreements?|non-?compet\w*|non-?solicit\w*|covenants?|contractual|obligations?)\b"
        r"|\bwork\w*(?: legally)? in the (?:us|u\.s\.|usa|united states)\b|\bwork authori[sz]ation\b"
        r"|\b(?:pacific|eastern|central|mountain|est|pst|et|pt|us|u\.s\.) (?:standard )?(?:time|hours|business hours|time ?zones?)\b)")
_NEGTRIP=r"^(?!.*\b(?:describe|explain why|tell us)\b)(?!.*\b(?:3[1-9]|[4-9]\d|100) ?(?:%|percent))(?!.*\b(?:extensive\w*|frequent\w*|constant\w*|heavy|international\w*)\b)(?=.*"+_NEGQ+r")(?=.*\btravel\w*)"   # up to a quarter of the time is fine
# 2027-01-01: a box or answer that the form itself calls a signature ("By my eSignature below, I certify ...", "selecting yes below is equivalent
# to a handwritten signature", "Do you agree to sign this application electronically?") is the applicant's own legal act: left open and named, by the
# bots and by the filler. Certification boxes without such words stay ticked (applicant 2026-12-16). The Workday bot also reads the terms above a box.
_Q_ESIGN=(r"^(?!\s*(?:do|have|what|which|how|describe|tell|list|select (?:the|all|any)|please (?:describe|tell|list|select))\b[^?]{0,120}\b(?:experience|familiar\w*|tools?|platforms?|products?|vendors?)\b)[\s\S]*?(?:"
          r"\b(?:by|with) (?:my|this|your) (?:electronic |digital |typed |e-?)?signature\b"
          r"|\bmy (?:electronic |digital |e-?)?signature (?:is|below|on|above|here|indicates?|confirms?|certif\w+|constitutes?|acknowledges?)\b"
          r"|\b(?:applicant|candidate)(?:['\u2019]?s)? (?:electronic |digital |e-?)?signature\b"
          r"|\b(?:check|click|select|tick|mark|submit|answer|choos)\w*\b[^?]{0,160}\b(?:electronically sign\w*|e-?sign(?:ing|ed|ature)?|(?:as |my |your |an? |the )+(?:electronic |digital |legal |valid |handwritten |written |original )*signature)\b"
          r"|\b(?:constitut\w+|serv(?:es?|ing) as|acts? as|considered|deemed|equivalent (?:to|of)|same (?:legal )?(?:force|effect|weight|validity|authority)[\w ]{0,20}(?:as|of))\b[^?]{0,60}\bsignature\b"
          r"|\b(?:sign|signing) (?:(?:this|the|my|your) )?(?:job |employment )?(?:application |form |document |statement |certification |acknowledge?ment )?electronically\b"
          r"|\b(?:electronically|digitally) sign(?:ing|ed)?\b"
          r"|\bdo not e-?sign until\b)")
_Q_OWN5=r"^(?=.*\b(?:own|owns|owned|ownership|controlling interest|control interest)\b)(?=.*\b(?:5 ?%|five per ?cent|percent|interest|stake)\b)(?=.*\b(?:medicare|medicaid|health ?care (?:provider|program|entity|business|facility)|federal (?:or state )?(?:funded )?health)\b)(?=.*\b(?:family|household|spouse|relatives?|you)\b)"   # 2027-01-01: "do any of your family members have ... ownership or control interest of 5% or more in any entity doing business under Medicaid, Medicare": not on file (it got the No meant for relatives at the employer)
_ARB=r"(?:\barbitrat\w*|\bclass[- ]action waiver|\bwaiv\w*[^.]{0,80}\b(?:jury|class[- ]action|collective action|right to (?:a )?(?:trial|sue))|\bjury[- ]trial waiver|\bfinal and binding\b[^.]{0,80}\b(?:resolution|decision|determination|award|procedure)|\bbinding (?:dispute|grievance|resolution|alternative dispute)|\bstatute of limitations\b|\b(?:claims?|actions?|lawsuits?|suits?)\b[^.]{0,120}\b(?:filed|brought|commenced|made|started)\b[^.]{0,30}\b(?:within|no (?:later|more) than)\b[^.]{0,40}\b(?:days|months)\b)"
_Q_ARB=r"^(?!\W*(?:have you (?:ever )?(?:been|had|served|worked|filed|participated)|do you have (?:any )?(?:\w+ ){0,3}experience|how (?:many|much)|years of|are you (?:currently )?(?:a party|involved|named)|were you|has any|describe|tell us)\b)[\s\S]*?"+_ARB   # 2027-01-01: "I agree to the Mutual Arbitration Agreement" got the general consent answer Yes; binding arbitration and waivers of legal rights are never accepted for the applicant
_AGREEW=r"(?=.*\b(?:agree\w*|consent\w*|willing|accept\w*|authori[sz]e\w*|sign\w*|permission|permit|allow|commit\w*|prepared|comfortable|acknowledge\w*|ok(?:ay)?)\b)"
_Q_COMMIT=(r"^(?!\W*(?:have you (?:ever )?|do you (?:currently )?have|are you (?:currently )?(?:bound|subject|under|a party|party)|i understand (?:that )?i (?:may|will) be required)\b)"+_AGREEW+r"(?=.*(?:"
 r"\b(?:ndas?|non-?disclosure(?: agreement)?|confidentiality agreement)\b.{0,90}\b(?:interviews?|before|prior to|candidates?|applicants?|hiring process|recruit\w*|assessment|below|above|attached|following)\b"
 r"|\b(?:interviews?|before|prior to|candidates?|applicants?|hiring process|below|above|attached|following)\b.{0,90}\b(?:ndas?|non-?disclosure|confidentiality agreement)\b"
 r"|\b(?:repay\w*|pay back|claw-?back|repayment)\b.{0,80}\b(?:bonus|training|relocation|tuition|costs?|agreement|leave|company)\b"
 r"|\b(?:one|two|three|four|five|\d+)[- ](?:years?|months?) (?:commitment|minimum stay|minimum term)\b|\bcommit\w* to (?:stay\w*|remain\w*)\b"
 r"|\bbiometric\w*|\b(?:use (?:of )?)?(?:my|your) (?:likeness|image|photo(?:graph)?|voice)\b.{0,60}\b(?:marketing|promot\w*|advertis\w*|social media|publicity)\b"
 r"|\btime[- ]tracking software\b|\b(?:keystroke|keyboard|screen|webcam|mouse)[- ](?:monitor\w*|record\w*|captur\w*|logg\w*|track\w*)\b))")   # 2027-01-01: a candidate NDA, paying money back, a minimum stay, biometric data, one's likeness in marketing and screen monitoring got the general consent answer Yes: the applicant's to decide (the usual agreements on hire, screenings and process consents stay Yes)
_Q_NDAEVER=r"^(?!.*\b(?:experience\w*|draft\w*|review\w*|negotiat\w*|willing|would|agree\w* to|comfortable)\b)\W*(?:have you (?:ever |previously |already )?|are you (?:currently |now |presently )?|do you (?:currently |now )?have|did you (?:ever )?)\b.{0,100}\b(?:ndas?|non-?disclosure|confidentiality (?:agreements?|obligations?))\b"   # applicant 2026-12-16: never entered into a non-disclosure, non-solicit or non-compete agreement
_Q_DOCWORK=r"^(?!.*\b(?:canad\w*|mexic\w*|uk|u\.k|united kingdom|britain|england|ireland|europe\w*|eu|germany|france|spain|portugal|italy|netherlands|switzerland|sweden|poland|israel|india|singapore|japan|australia|brazil|argentina|colombia|uae|dubai)\b)(?!.*\b(?:require|requires|need|needs|sponsor\w*|unable|not able|cannot|can't|without)\b)(?=.*\b(?:provide|furnish|show|submit|present|produce|supply)\b[^?]{0,70}\b(?:documents?|documentation|proof|evidence|verification|paperwork|identification)\b)(?=.*\b(?:able|eligible|eligibility|ability|authori[sz]\w*|entitled|permitted|right|legally)\b[^?]{0,20}\b(?:to (?:lawfully |legally )?(?:work|be employed)|employment)\b)"   # 2027-01-02: "can you provide documentation that you are able to work in the U.S.?" had no answer
_Q_COI=r"^(?!.*\b(?:how (?:do|would|did|have|will|can) you|tell us about|example of|time when|experience|polic(?:y|ies)|agree|acknowledge|certify|attest|sign|willing|form|statement|questionnaire|training)\b)(?=.*\b(?:are you|do you|have you|is there|are there|does|will you|list|disclose|identify|describe|explain|any)\b)(?=.*\b(?:conflicts? of interests?|appearance of (?:a |an )?conflict)\b)"   # 2027-01-02: in a text box "... could create a conflict of interest? If so, please describe." got the paragraph about the applicant's background
_Q_COIFORM=r"(?:\b(?:agree\w*|acknowledge\w*|willing|comply|abide|read|complete|sign|submit|adhere)\b[^?]{0,90}\bconflicts?[- ]of[- ]interests?\b[^?]{0,20}\b(?:form|statement|questionnaire|polic(?:y|ies)|disclosure|training|guidelines?|agreement|rules?|requirements?)\b|\b(?:certify|attest|confirm|declare|represent|state)\b[^?]{0,60}\b(?:no|not|free of|free from|without|neither|nor)\b[^?]{0,90}\bconflicts?[- ]of[- ]interests?\b)"   # the policy, the form or "I certify that I have no ..." is a Yes
_Q_DEAL=r"^(?!.*\b(?:how (?:do|would|did) you|experience|example of|time when)\b)(?=.*\b(?:list|disclose|identify|describe|are there|do you|have you|any)\b)(?=.*\bbusiness dealings?\b)(?=.*\b(?:with|between)\b[^?.]{0,80}\b(?:the company|company|us|our|acmera|firm|organi[sz]ation|affiliates?)\b)"
_Q_POSN=r"^(?=.*\b(?:list|name|identify|disclose|provide)\b)(?=.*\b(?:entit(?:y|ies)|compan(?:y|ies)|organi[sz]ations?|business(?:es)?|boards?)\b)(?=.*\byou (?:are|serve|act|hold|currently)\b[^?.]{0,60}\b(?:officers?|directors?|trustees?|board members?)\b)"
_Q_MFI=r"\bmaterial (?:financial|ownership) interests?\b"   # the applicant's own investments are not on file
NEG_CHOICE=[
 (_Q_ARB, ["__ASK__"]),
 (_Q_COMMIT, ["__ASK__"]),
 (_Q_NDAEVER, ["No","no","None"]),
 (_Q_ESIGN, ["__ASK__"]),
 (_Q_OWN5, ["__ASK__"]),
 (r"\b(?:ever|previously|have you)\b[^?.]{0,40}\b(?:failed|refused|tested positive)\b[^?.]{0,80}\b(?:drug|alcohol|background|polygraph|screen\w*|tests?|checks?)\b", ["__ASK__"]),
 (r"^(?!.*\b(?:describe|explain why|tell us)\b)(?=.*"+_NEGQ+r")(?=.*"+_NEGOK+r")", ["No","no","None","Nothing","No, nothing","N/A","Not applicable"]),
 (_NEGTRIP, ["No","no","None"]),
 (r"^(?!.*\b(?:describe|explain why|tell us)\b)(?=.*"+_NEGQ+r")", ["__ASK__"]),
 (_Q_COIFORM, ["Yes","yes","I agree","Agree","I acknowledge","Acknowledged","I certify","I confirm"]),
 (_Q_COI, ["No","no","None","N/A"]),
 (_Q_DEAL, ["No","no","None","N/A"]),
 (_Q_MFI, ["__ASK__"]),
]
NEG_TEXT=[
 (_Q_ARB, "__ASK__"),
 (_Q_COMMIT, "__ASK__"),
 (_Q_NDAEVER, "No"),
 (r"\b(?:ever|previously|have you)\b[^?.]{0,40}\b(?:failed|refused|tested positive)\b[^?.]{0,80}\b(?:drug|alcohol|background|polygraph|screen\w*|tests?|checks?)\b", "__ASK__"),
 (r"^(?!.*\b(?:describe|explain why|tell us)\b)(?=.*"+_NEGQ+r")(?=.*"+_NEGOK+r")", "No."),
 (_NEGTRIP, "No."),
 (r"^(?!.*\b(?:describe|explain why|tell us)\b)(?=.*"+_NEGQ+r")", "__ASK__"),
 (_Q_DEAL, "None."),
 (_Q_COI, "No. I am not aware of any conflict of interest."),
 (_Q_POSN, "None. I work as a self-employed consultant, and my former company, Hyperion AI, ended in June 2026."),
 (_Q_MFI, "__ASK__"),
]
FRONT_TEXT[:0]=NEG_TEXT
TEXT_RULES.append((_Q_DOCWORK, "Yes")); CHOICE_RULES.append((_Q_DOCWORK, ["Yes, without company sponsorship","Yes, without sponsorship","Yes","yes","Yes, I can","I can"]))   # last: only for wordings no earlier rule knows
FRONT_MC=[
 (_Q_HOMEORMOVE, _A_LOCAL),
 (_Q_LIVEORMOVE, _A_MOVE+["Yes","yes"]),
 (_NEARQ, ["__ASK__"]),   # the place of this job is not known: whether the applicant lives nearby is theirs to say (the two lists above answer it for the Bay Area and New York)
 (_Q_LIVENY, ["I'm not in NYC yet, but I'm able and willing to relocate","Not yet, but willing to relocate"]+_A_MOVE+["No","no"]),
 (r"\btravel\w*\b[^?.;]{0,50}\b(?:3[1-9]|[4-9]\d|100) ?(?:%|percent)(?! (?:remote|covered|reimburs\w*|paid|on-?site))|\b(?:3[1-9]|[4-9]\d|100) ?(?:%|percent)(?! (?:remote|covered|reimburs\w*|paid|on-?site))[^?.;,]{0,30}\btravel|\btravel\w*\b[^?.;]{0,40}\b(?:half|majority|most) of (?:the|your) time", ["No","no"]),   # applicant 2026-09-30: up to 25%, more is No ("willing to travel" further down answered Yes first)
 (r"\btravel\w*\b[^?.]{0,20}\b(?:extensively|constantly)\b|\b(?:extensive|constant|heavy)\b[^?.]{0,20}\btravel", ["__ASK__"]),
 (r"\b(?:contact|call|reach out to|speak (?:with|to))\b[^?]{0,30}\b(?:current|present)\b[^?]{0,15}\bemployers?\b", ["No","no","Not at this time"]),   # the current work is for a client: nobody is to be called there; former employers stay Yes
 (r"^(?!.*\b(?:direct(?:ly)?|describe|explain|tell)\b)(?=.*\b(?:largest|biggest|max(?:imum)?)\b)(?=.*\b(?:teams?|organi[sz]ations?|orgs?|headcount|number of (?:people|engineers|reports))\b)(?=.*\b(?:led|lead|managed?|managing|run|overseen|responsible)\b)", ["__YEARS__75","75+","50+","50 or more","More than 50"]),   # Yahoo Finance: 75+ engineers, senior managers and partners
 (r"^(?!.*\b(?:our|we|years?|describe|explain|tell)\b)(?=.*\b(?:largest|highest|biggest|max(?:imum)?|how many|what scale|scale of|number of)\b)(?=.*\b(?:users|dau|mau|daily actives?|monthly actives?)\b)", ["10M+","10M-100M","10M - 100M","10-100M","10 million+","More than 10 million","Over 10 million","10,000,000+","100M+","More than 100 million","1M+","1 million+","More than 1 million","Over 1 million","1,000,000+","Millions"]),   # Yahoo Finance: about 40M daily, 150M monthly
 (r"^(?!.*\bhow many\b)(?=.*(?:\brate\b|\bproficien\w*|\bskill level|\blevel of (?:expertise|proficiency|skill|experience)|\bexpertise level|\bhow (?:strong|skilled|proficient|experienced) are you)\b.{0,50}(?<![\w])"+_SKILLP+r"|.*(?<![\w])"+_SKILLP+r".{0,30}\b(?:proficiency|skill level|expertise level|experience level)\b)", ["Advanced","Expert","Highly proficient","Very proficient","Proficient","Very strong","Strong","Extensive","8","4","5","Yes","yes"]),
 (r"\bhow comfortable are you\b.{0,50}\b(?:ambigu\w*|uncertain\w*|fast[- ]paced|start-?ups?|early[- ]stage|many hats|autonom\w*|remote(?:ly)?|distributed teams?|hands[- ]on|writing code|coding|ai (?:coding )?tools|cross-functional\w*|python|c\+\+|java|sql|kubernetes|aws|gcp|cloud|distributed systems|llms?)(?![\w+-])", ["Very comfortable","Extremely comfortable","Completely comfortable","Highly comfortable","Fully comfortable","9","5","Comfortable","Yes","yes"]),
 (r"^(?!.*\b(?:describe|explain|tell|how)\b)which\b.{0,40}\b(?:ai|llms?|gen-?ai|ai coding|coding)\b.{0,30}\b(?:tools?|assistants?|agents?)\b", ["__MULTI__","Claude Code","Claude","Cursor","GitHub Copilot","Github Copilot","Copilot","ChatGPT","GPT","Perplexity","CodeRabbit"]),
 (r"\b(?:which|what)\b.{0,30}\bcloud\b.{0,60}\b(?:most|strongest|deepest|prefer\w*)\b", ["AWS","Amazon Web Services","Amazon Web Services (AWS)","AWS (Amazon Web Services)","Primarily AWS"]),   # Yahoo Finance on AWS
 (r"^(?!.*\b(?:describe|explain|tell|how)\b)which\b.{0,30}\b(?:databases?|data ?stores?|dbms|rdbms)\b", ["__MULTI__","PostgreSQL","Postgres","Cassandra","Apache Cassandra","MariaDB","Redis","Pinecone","Sybase"]),
 (_WA_HOME.replace("[^?]","[^?]")+r".*\bhow many days\b.{0,60}\b(?:office|on-?site|in[- ]person)\b", ["3-4","3 - 4","3 to 4","3-4 days","Up to 4","Up to 4 days","3+","3+ days","3 or more","3 days","3","Three","4","4 days","2-3","2 - 3","2-3 days"]),   # hybrid, up to four days
 (r"\b(?:size|type|kind)s? of (?:compan\w*|organi[sz]ations?|employers?)\b.{0,40}\b(?:most(?:ly)?|primarily|majority|typically|predominantly)\b", ["Enterprise","Large enterprise","Large","Fortune 500","10,000+","10000+","10,001+","5,000+","5000+","5,001+","1,000+","1000+","1001+","1,001+","More than 1,000","Public company"]),
 (r"\b(?:ic|individual contributor)\b.{0,40}\b(?:or|vs\.?|versus)\b.{0,20}\b(?:management|manager|managerial|leadership|people)\b|\b(?:management|manager|managerial|leadership)\b.{0,20}\b(?:or|vs\.?|versus)\b.{0,25}\b(?:ic|individual contributor)\b", ["Either","Both","Open to both","Open to either","I am open to both","I'm open to both","No preference"]),
]
FRONT_CHOICE=[
 (_Q_MOVEOUT, ["__ASK__"]),
 *NEG_CHOICE,
 # 2026-12-31: working conditions beyond a normal week, unpaid trials and recording an interview are the applicant's to decide (a six-day week and "996" got a Yes)
 (r"\b(?:6|six|7|seven)[- ]days?\b.{0,30}\b(?:week|in[- ]person|on-?site|office)\b|\b9-?9-?6\b|\b[5-9]\d ?(?:\+|(?:-|\u2013|to) ?\d\d)? ?hours?\b.{0,20}\bweek|\bunpaid (?:\w+ )?trial|^(?:will|do|would|may|can|did) you (?:\w+ ){0,2}(?:record|transcribe)\b.{0,60}\binterviews?\b", ["__ASK__"]),
 (r"\b(?:work[- ]?trials?|trial (?:week|day|project|work))\b|^(?:are|would|will|can) you\b.{0,40}\btake-?home\b", ["Yes","yes"]),
 (r"\bworked\b.{0,40}\b(?:compan(?:y|ies)|start-?ups?|organi[sz]ations?|teams?)\b.{0,30}\b(?:(?:fewer|less|smaller) than|under|below|more than|over|at least|larger than) ?\d", ["Yes","yes"]),   # founding teams of 15+ up to global banks
 (r"\b(?:keep|retain|hold|store)\b.{0,30}\b(?:application|resume|cv|profile|details|information|data)\b.{0,20}\bon file\b", ["Yes","yes"]),
 (r"^(?:do|are) you\b.{0,30}\b(?:write (?:\w+ )?code|writing (?:\w+ )?code|coding|code (?:daily|every day|regularly)|hands[- ]on (?:with (?:the )?(?:code\w*|coding|programming|engineering|development)|technically)|still hands[- ]on)\b.{0,60}$", ["Yes","yes"]),
 (r"^are you (?:\w+ )?available (?:for|to)\b.{0,50}\b(?:interviews?|calls?|chat|conversation|meeting|meet|speak|talk|connect|phone screen)\b|^are you (?:\w+ )?available (?:to work |for )?(?:a )?full[- ]?time\b(?!.*\bpart[- ]time)", ["Yes","yes"]),
 (_Q_SOCIAL, ["LinkedIn","Linkedin","LinkedIn Jobs","LinkedIn Job Posting","LinkedIn.com"]),
 (_Q_SCHOOL, ["University of Madras","Madras University","Other","Other - Not Listed","Other (not listed)","Not Listed","School Not Listed","Other University","Other School"]),
 (_Q_BARRED, ["No","no"]),
 (r"^\W*(what (is|are) |please (select|indicate|enter|state|provide) )?(your )?minimum (acceptable |annual |base |total |required |desired |expected )*(salary|compensation|pay)( requirement| expectation| range)?s?\W*$", ["__PAY__250000-325000"]),
 (r"^(?=.*\b(?:how many|number of|total)\b)(?=.*\byears?\b)(?!.*\b(?:describe|explain|director|vp|vice president)\b)(?=.*\b(?:(?:executive|senior)(?:[- ]level)?(?: \w+)? leadership|executive[- ](?:level )?(?:leader|management|role|position|capacity|experience)s?)\b)", ["__YEARS__10","10+ years","10+","10 years","10"]),   # applicant 2026-12-30
 (_Q_LAIDOFF, ["__ASK__"]),
 (_Q_FIRED, ["No","no","Never","No, I have not","Not applicable","N/A"]),
 (_Q_OFFICE5, ["__ASK__"]),
]+FRONT_MC+[
 (r"^\W*(salary |preferred )?currency\W*$", ["USD","US Dollar","US Dollars","United States Dollar","USD ($)","$"]),   # Zoho: a menu beside the salary box
 (r"(available|able|willing) .{0,40}\bmon(day)?s?\s*(-|\u2013|\u2014|to|through|thru)\s*fri(day)?s?\b", ["Yes","yes"]),   # normal working days (questions about the office on those days are caught by the line above)
 (_Q_RELATED, ["No","no","None","Not applicable","N/A"]),
 (_Q_MINYEARS, ["Yes","yes","Y","True"]),
]+YEARS_MIN+[
 (r"(hold|have) (an? |any )?(active|current|valid)[^?.]{0,30}professional licen[cs]es?\b", ["No","no"]),   # 2026-12-29 (an accounting firm's form): the applicant holds no professional license
 (r"post[- ]employment (restriction|obligation|covenant)s?", ["No","no"]),   # same form: no non-compete, non-solicit or other post-employment restriction
 (r"(worked|work|working|employed|employee)[^?.]{0,20}\b(for |by |at )?(or )?an? client of|officer or board member of an?[^?.]{0,40}\bclient", ["__ASK__"]),   # whether a former employer is the hiring firm's client: only the applicant knows (RULES 2026-12-22, Fiserv)
 (_Q_SALES, ["__ASK__"]),
 (_Q_WORKED_HERE, ["I have never worked","Never worked","I have not worked","No","no","Never"]),
 (_Q_COMPLETE, ["Yes","yes"]),
 (_YQ+r"(?=.*\bazure\b)", ["__ASK__"]),
 (_Q_KIN, ["No","no","None"]),
 (r"^(?:what|which)\b.{0,30}\b(?:stages?|sizes?|types?) (?:of )?(?:compan\w*|start-?ups?|organi[sz]ations?)\b.{0,40}\b(?:work\w*|experience)\b", ["__MULTI__","All of the above","Early stage","Early-stage","Early-stage startup","Startup","Public","Public company","Enterprise","Large enterprise","Fortune 500"]),
]+[(_YQ+r"(?=.*(?:"+_r+r"))", ["__ASK__"] if _n is None else ["__YEARS__%d"%_n,"%d+ years"%_n,"%d+"%_n,"%d years"%_n,"%d"%_n]) for _r,_n in YEARS_OF]
# 2026-12-31: "Desired salary", "What are your salary requirements?", "What is your expected compensation?" as a menu had no rule (the text boxes had one): the last rule of the table, so that every special wording above wins
CHOICE_RULES.append((_Q_PAYWANT, ["__PAY__250000-325000","$250,000 - $325,000","$250,000+","$250K+","$200,000+","$200K+","Over $200,000","$200,000 and above","Negotiable"]))
TEXT_RULES[len(WORKAUTH_TEXT):len(WORKAUTH_TEXT)]=FRONT_TEXT; CHOICE_RULES[len(WORKAUTH_CHOICE):len(WORKAUTH_CHOICE)]=FRONT_CHOICE   # after the work-authorization rules, before all others
# 2026-12-21 Quince: a menu of visa categories ("H-1B ... O-1 ... F-1 OPT ... Not sure / Other", "check any categories you believe may
# apply") must come before the work-authorization rules, whose citizen options it does not offer; the applicant is a US citizen, so "Other".
CHOICE_RULES[:0]=[(r"(potential )?work authori[sz]ation options.{0,120}(categor|apply to you)|check (any|all) (of the )?(visa )?categories (that )?(you believe )?(may )?apply", ["Not sure / Other","Other","None of the above","None of these","Not applicable","N/A"])]
# ---- technical questions with no specific rule (applicant: never leave a technical question blank; answer from the applicant's real work)
PERSONAL_Q=re.compile(r"\bgaps?\b|\bearn\b|student (or temporary )?visa|temporary visa|on an? .{0,20}visa|visa (type|holder|status|expir)|\bf-?1\b|\bopt\b|\bcpt\b|h-?1b|green card|immigration|citizenship|salary|compensation|desired pay|\bpay\b(?!-)|\bpay (range|expectation)|visa (status|sponsor)|sponsor|work authori[sz]ation|authori[sz]ed to work|citizen|\bgender\b|\brace\b|ethnic|veteran|disabilit|pronoun|hear about|referr|start date|\bstart\b.{0,20}\b(role|position|job)|notice period|relocat|commut|\btravel\b|\bconvict|criminal|felony|background check|drug (test|screen)|non-?compete|non-?solicit|relatives? (who|employed|work)|family members?|government|sanction|export control|security clearance|\bclearance\b|e-?signature|your signature|\bi certify|certify that|attest that|acknowledge|consent|personally (completed|wrote|written|filled)|ai agent|this application|cover letter|\bresume\b|\bcv\b|your availability|\btime ?zone|sports|contest|how many years|years of|\bgpa\b|\bdegree\b|school|university|graduat|references\b|\bdate\b|your (name|address|city|state|zip|e-?mail|phone|linkedin|github|website|portfolio)|\b(zip|postal) code|where (are you|do you) (live|located|based)",re.I)
TECH_Q=re.compile(r"describe|explain|what do you do (?:when|if|to)|tell us|walk us|share|example|how (would|do|did) you|what (is|was|would)|design|approach|experience|built|build|architect|debug|trace|scale|system|technical|engineer|code|project",re.I)
TECH_BANK=[('healthcare|health care|health ?tech|digital health|hipaa|\\bphi\\b|protected health|\\behr\\b|\\bemr\\b|fhir|hl7|claims|payer|health plan|patient|care (delivery|coordination|management)|senior care|medicare|medicaid|value-based', 'I have worked with healthcare data exchange, including FHIR and HL7 interfaces, alongside a career in financial services. I bring the same controls to sensitive health data that I use in regulated finance: role-based and least-privilege access, encryption in transit and at rest, PII masking and complete audit trails. For AI work that means retrieval grounded in approved sources, evaluation gates before anything reaches users, human review for high-stakes outputs, and logs and traces that keep sensitive data out.'), ('trace|tracing|debug|\\bbugs?\\b|incident|outage|post-?mortem|root cause|production (issue|problem|failure)|on-?call|langsmith|observab', 'I debug from recorded evidence. At Hyperion AI every model and agent run wrote a manifest and JSONL task and trace records, with model, tool and orchestration time kept apart, so a failing run could be replayed and followed step by step. At Yahoo Finance I built observability and drift detection for language-model features with OpenTelemetry, Prometheus and Grafana, on a platform that ran 24x7. At JPMorgan Chase I built C++ and Java replay engines that parse the trading journal and reconstruct a production incident. My order is always the same: reproduce it, use the trace to narrow it to one component, fix the cause, and keep the failing case as a regression test.'), ('\\bllms?\\b|agent|agentic|\\brag\\b|retrieval|\\bprompt(?:s|ing)?\\b|fine-?tun|evaluat\\w*\\b(?! (?:an? |the |your |new )?(?:candidates?|vendors?|suppliers?|engineers?|people|talent|risks?|whether|trade))|\\bevals?\\b|inference|model serving|embedding|vector|genai|generative|machine learning|\\bml\\b|\\bai\\b|(?<!business )(?<!mental )(?<!operating )(?<!working )(?<!data )(?<!financial )(?<!role )\\bmodels?\\b', 'At Hyperion AI (2023-2026) I built our agentic AI platform: MCP clients and servers (3 servers, 9 tools), a multi-agent plan-validate-dispatch-observe-replan loop, open-weight model serving (Qwen, Llama 3.3-70B, gpt-oss) through llama.cpp, fine-tuning and evaluation workflows, and a reproducible benchmarking platform with a 121-measure scorecard informed by MLPerf Inference and BFCL. Every change, human- or AI-written, went through the same evaluation gates and code review. Earlier, at Yahoo Finance, I architected OpenAI/LangChain RAG research assistants and worked with Google on 2023 Vertex AI proofs of concept.'), ('data (pipeline|platform|infrastructure|model|warehouse|lake)|\\betl\\b|\\belt\\b|\\bstream(?!lin)|kafka|\\bevents?\\b(?! (?:planning|space|management|marketing))|spark|databricks|snowflake|warehouse|lakehouse|schema|\\bbatch', 'At JPMorgan Chase I architected journal and replay event streams for multi-asset trading, so every order event could be replayed deterministically for recovery, audit and testing. At Yahoo Finance I led the data paths behind quotes, charts, portfolios and screeners for about 40M daily users through the bare-metal-to-AWS migration. At Hyperion AI I built chain and RPC ingestion pipelines in Rust and Go with custody-sensitive reconciliation. My default stack is Kafka or Redpanda for events, Postgres for state, Spark or Databricks for batch, and explicit schemas and contracts between producers and consumers.'), ('payment|visa|mastercard|card network|\\bissuing\\b|\\bacquir(?:er|ers|ing bank)\\b|merchant acquir|trading|fintech|ledger|reconcil|crypto|blockchain|web3|\\bdefi\\b|\\bexchanges?\\b(?! (?:server|program|online|ideas))|wallet|\\bbank|financ|\\border (?:management|routing|books?|flow|types?|execution|processing|matching|entry)|clearing|settlement|portfolio management|asset management|\\bcredit\\b|\\blending\\b|\\bloans?\\b', 'I have spent most of my career in financial systems: sub-250-microsecond multi-asset execution paths at JPMorgan Chase designed for the 100K-500K TPS range, low-latency risk and trading infrastructure at Morgan Stanley, and systems at Bloomberg, Bank of America Merrill Lynch and Barclays. On the digital-asset side: an exchange architecture with Intel SGX enclaves at Ankr, a smart order router for major DEXs at Motocho, chain ingestion, wallet analytics and reconciliation in Rust, C++17 and Go at Hyperion AI, and today tokenized deposits and stablecoin issuance for a banking client. The constant across all of them is correctness first: idempotent operations, journals and replay, reconciliation, and latency budgets measured end to end.'), ('\\blead(?:s|ing|er|ers|ership)?\\b|\\bled\\b|\\bmanagers?\\b|\\bmanagerial\\b|\\bmanag(?:e|es|ed|ing)\\b(?! (?:state|memory|context|secrets?|dependenc\\w*|risks?|costs?|time|your time|traffic|load|data|versions?|configurations?|infrastructure|kubernetes|clusters?|schema\\w*|cach\\w*|latency|concurren\\w*|releases?|certificates?|keys?|orders?|priorit\\w*))|(?:people|team|engineering|performance|stakeholder|leadership|conflict|line|direct) management|\\bteams?\\b|\\bhir(?:e|es|ed|ing)\\b|mentor|coach|\\bconflicts?\\b|stakeholder|culture|people|\\borg(?:s|ani[sz]ations?)?\\b', "As Chief Architect at Yahoo Finance I led 75+ engineers and partners through the platform's bare-metal-to-AWS migration; at JPMorgan Chase I led a 50+ person organization across the US, UK and India; and as CTO and co-founder of Hyperion AI I built and led the engineering team from zero. My approach: set a clear technical direction and a small number of standards, hire strong tech leads and give them ownership, keep design reviews and incident reviews blameless and concrete, and stay hands-on on the critical path so I can make informed trade-offs quickly."), ('start-?ups?\\b|\\b0 ?(?:to|-) ?1\\b|zero to one|founding|founder|ambigu|unclear|\\bvague|ill-defined|incomplete (?:information|requirements?)|\\bmvps?\\b|prototyp|\\bship(?:s|ped|ping)?\\b|\\bfast[- ]?(?:paced|moving|growing)\\b|\\b(?:move|moving|iterat\\w*) (?:fast|quickly)\\b|early[- ]stage|scrappy|wear many hats|\\bproduct owner(?:ship)?\\b|\\byou (?:have )?owned\\b|\\bowned from\\b|product or (?:\\w+ )?feature|from (?:idea|discovery|concept|scratch) (?:to|through)|\\blaunch(?:ed|es|ing)?\\b', 'I have built from zero twice: as CTO and technical co-founder of Hyperion AI (agentic AI platform, open-weight model serving, benchmarking, and digital-asset systems) and as co-founder of Motocho. At Hyperion I stayed in the critical-path code in Python, Rust, Go and C++ while leading a 15+ founding team, from the first architecture to partner demonstrations. I work well with ambiguity: I pick the smallest version that proves the idea, instrument it, and harden what users actually use.'), ('secur|\\bsgx\\b|enclave|attestation|custody|\\b(?:api|private|public|encryption|signing|ssh|access|crypto\\w*) keys?\\b|\\bkeys? (?:management|rotation|custody)|compliance|privacy|soc ?2|iso ?27001|\\bpci\\b|encrypt|\\bauth(?:n|z|entication|orization|enticat\\w*)?\\b|\\bidentit(?:y|ies)\\b(?! as\\b)|threat|certificate management|\\bpki\\b', 'I design for security and compliance from the start: at JPMorgan Chase, Morgan Stanley, Bank of America Merrill Lynch and Barclays that meant regulated, audited systems; at Ankr an exchange architecture with Intel SGX enclaves; at Cadence cryptographic license validation; and in my current work institutional custody with MPC signing and HSM-backed keys. In practice: least-privilege access, managed secrets, encryption in transit and at rest, audit trails via journals, and trust boundaries settled in design reviews.'), ('\\btest(?:s|ed|ing|able|ability)?\\b|quality|\\bci/?cd\\b|deploy|\\breleas(?:e|es|ed|ing)\\b|devops|reliab|\\bsre\\b|\\bslos?\\b|uptime|monitor', 'My standard for reliability is measurable: service objectives, dashboards and alerts through OpenTelemetry, Prometheus and Grafana, CI/CD with automated tests, and a rollback plan for every release. At Yahoo Finance I led the bare-metal-to-AWS migration with phased cutovers, rollback planning and 24x7 operation for about 40M daily users; at JPMorgan Chase deterministic journals and replay engines gave us exact recovery and incident reconstruction.'), ('cloud|\\baws\\b|\\bgcp\\b|azure|kubernetes|k8s|docker|terraform|\\binfra|\\bmigrat|\\bcosts?\\b(?! of living)|(?<!e)scal(?:e|es|ed|ing|able|ability)\\b', 'As Chief Architect at Yahoo Finance I led the move of the quotes, charts, portfolios, screeners and research platform (about 40M daily and 150M monthly users) from bare metal to AWS: phased migration, cutover and rollback planning, and 24x7 operation. I work with Kubernetes, Terraform and managed services on AWS, GCP and Azure, and I treat cost as a design input: right-sizing, autoscaling, and measuring cost per request alongside latency.'), ('frontend|front-end|\\breact(?:\\.?js|[ -]native)?\\b(?! (?:to|when|if|quickly|under|well)\\b)|\\bui\\b|user interface|full[- ]?stack|typescript|javascript|\\bnode(?:\\.?js)?\\b(?! (?:failure|pool|group)s?)', 'I work across the stack: backend services in Python, Go, Rust, C++ and Java, and web front ends in TypeScript/JavaScript with React and Node.js. At Yahoo Finance the platform served quotes, charts and portfolios to about 40M daily users across web and mobile; at Hyperion AI I built an evaluation platform with its own web interface: interactive chat, saved-run comparisons, live agent timelines and scorecards.'), ('performance(?! (?:reviews?|management|improvement|evaluations?|issues? (?:on|in|with|of)|of (?:the |your |a )?(?:team|engineers?|people|reports?)))|latency|throughput|\\boptimi[sz]|\\brust\\b|c\\+\\+|golang|\\bgo\\b(?!-to|[- ](?:about|through|to|back|wrong|beyond|further|live|into|from|deep\\w*|over|with|for|on|off|out|ahead|forward|above|the)\\b)|memory|concurren|\\bslow\\w*|race condition', 'Performance work has been a constant for me: at JPMorgan Chase I architected sub-250-microsecond multi-asset execution paths in C++ and Java designed for the 100K-500K TPS range, and at Hyperion AI I built latency-critical services in Rust (Tokio), C++17 and Go/gRPC. My method is to set a latency budget per hop, measure end to end with percentiles rather than averages, remove allocations and locks on the hot path, and keep a replayable workload so every optimization is verified against the same traffic.')]
NO_TECH=re.compile(r"\b(?:managers?|colleagues?|team(?:mates?)?|peers?|boss|reports?|references?|friends?|co-?workers?)\b.{0,20}\b(?:would|might|will)? ?(?:say|describe|tell us)\b|\bhow would (?:your |others|people)\b.{0,40}\bdescribe you\b|\b(?:time|situation|example|instance)\b.{0,60}\b(?:disagree\w*|conflict\w*|fail(?:ed|ure)|mistakes?|wrong|criticism|feedback)\b|\blet (?:someone|somebody|a person|an employee|people|a team member)\b.{0,20}\bgo\b|\b(?:fire|fired|firing|lay off|laid off|terminat\w*) (?:someone|somebody|an?|people)\b|\bunder-?perform\w*|\b(client accounts?|agency|campaigns?|paid media|designers?|writers?|merchandis\w*|retail|human resources|\bhr\b|employee relations|\bpeos?\b|payroll|recruit\w*|sell(ing)?|sales|quota|revenue|marketing|brand|budget range|cellular|\blte\b|quantum|hvac|mechanical|electrical|civil|construction|manufactur\w*|industriali[sz]\w*|clinical|nurs\w*|teach\w*|curriculum|fundrais\w*|donors?|litigation|accounting|core values?|racial|diversity|inclusion|favou?rite|hobb\w*|resign|discharged|dismissed|license number|\bctc\b|ortb|demand partner\w*)\b|\brate your|on a scale",re.I)
TECH_WORK=re.compile(r"\b(architect\w*|design(?:s|ed|ing)?|(?<!customer )services?|distributed|back-?end|software|codebase|cod(e|ing)|technical|platform|infrastructure|scal(e|ed|ing|able|ability)|latency|performance|reliab\w*|apis?|micro-?services?|database|pipelines?|algorithms?|engineer\w*|systems?|projects?|products?|challeng\w*|problems?|decision|trade-?offs?|build|built|shipped|team)\b",re.I)
TECH_ASKS=re.compile(r"\b(describe|explain|what do you do (?:when|if|to)|tell (us|me)|walk (us|me)|share|example|give|how (would|do|did|have) you|what (was|were) the|what (is|was) (the|your|a) (most|biggest|hardest|toughest|largest)|proud)\b",re.I)
TECH_DEFAULT="At JPMorgan Chase I architected multi-asset execution paths where being wrong costs money directly: sub-250-microsecond paths designed for the 100K-500K TPS range. As Chief Architect at Yahoo Finance I led a platform serving about 40M daily users through its bare-metal-to-AWS migration, directing 75+ engineers and partners. As CTO and co-founder of Hyperion AI I built an agentic AI platform with correctness gates and replayable traces, and today I architect digital-asset systems for a banking client. In each case I start from the requirements and failure modes, choose the simplest architecture that meets them, and make it measurable."
NOT_MINE=re.compile(r"salesforce|\bsap\b|servicenow|camunda|snowflake|angular|\bphp\b|\bruby\b|rails|kotlin|swift\b|\bios\b|android|unity|unreal|mainframe|cobol|guidewire|pega|workday (integration|studio)",re.I)
_PLAIN={**{c:"-" for c in (0x2010,0x2011,0x2012,0x2013,0x2212,0xFE63,0xFF0D)},**{c:" " for c in (0xA0,0x2002,0x2003,0x2007,0x2009,0x202F)},**{c:None for c in (0xAD,0x200B,0x200C,0x200D,0x2060,0xFEFF)}}
def tech_answer(label):
    label=(label or "").translate(_PLAIN); l=label.lower()
    if PERSONAL_Q.search(l) or not TECH_Q.search(l): return None
    for _p,_v in TEXT_RULES:   # a rule that says "leave it to the applicant" is final
        if re.search(_p,l) or (has_caps(_p) and re.search(_p,label or "")):
            if _v=="": return None
            break
    if NO_TECH.search(l): return None   # 2026-12-28: other fields, tastes, ratings: a trading-systems paragraph is no answer to them
    if re.search(r"\b(education|degree|diploma|school|university|college|gpa|graduat\w*|certification|contact|reach you|e-?mail|phone|address|name|pronoun|salary|pay|start|available|availability)\b",l): return None   # facts, never a technical narrative
    if re.match(r"\s*if (yes|so|applicable|other)\b",l):
        # a follow-up to a Yes/No question: N/A when the question was about something the applicant answers No to
        if re.search(r"government|clearance|relative|referr|sponsor|visa|previous(ly)? (employ|work)|worked (for|at)|non-?compete|convict",l): return "N/A"   # technical follow-ups are answered (applicant, 2026-10-08: Yes to all technical questions)
        l=re.sub(r"^\s*if (yes|so|applicable)[,:]?\s*","",l)
    ranked=sorted(TECH_BANK,key=lambda b: -len(re.findall(b[0],l)))
    hits=[b for b in ranked if re.search(b[0],l)][:2]
    if not hits and not (TECH_WORK.search(l) and TECH_ASKS.search(l)): return None   # the general paragraph only for open questions about engineering work
    ans=" ".join(b[1] for b in hits) if hits else TECH_DEFAULT
    return ans   # applicant (2026-10-08): Yes to all technical questions - no 'rather than X' disclaimer
JOB_CHOICE_RULES=[]; JOB_TEXT_RULES=[]   # set per application in run_one (e.g. "have you applied here before", from our own records)
_LENNUM={"one":1,"a":1,"single":1,"two":2,"three":3,"four":4,"five":5,"six":6,"a couple of":2,"a couple":2,"a few":4,"few":4}
_LEN_S=r"\b(\d{1,2}|one|two|three|four|five|six|a couple(?: of)?|a few|few|a|single)(?:\s*(?:-|to|or)\s*(\d{1,2}|two|three|four|five|six))?\s+(?:short |brief |complete |full |concise )?sentences?\b"
_LEN_W=r"\b(\d{2,4})(?:\s*(?:-|to)\s*(\d{2,4}))?\s*(words?|characters?|chars?)\b"
_SENT_END=r"[.!?][\"')\]]*(?=\s+[\"'(]?[A-Z0-9]|\s*$)"
_SENT_ABBR=r"(?:\b(?:u\.s|e\.g|i\.e|vs|inc|corp|co|dr|mr|ms|mrs|st|no|approx|etc))\.$"
def asked_len(q):
    """('s'|'w'|'c', most) when the question itself sets a length ("in 2-3 sentences", "max 100 words", "500 characters or less"); None otherwise, also for "at least 200 words"."""
    l=(q or "").translate(_PLAIN).lower()
    for rx,kind in ((_LEN_S,"s"),(_LEN_W,"w")):
        for m in re.finditer(rx,l):
            if re.search(r"(?:at least|minimum(?: of)?|min\.?(?: of)?|more than|over)\s*$",l[:m.start()]) or re.match(r"\s*(?:minimum|or more|at least|\+)",l[m.end():]): continue
            n=max(_LENNUM.get(x) or int(x) for x in m.groups()[:2] if x)
            return ("c" if kind=="w" and m.group(3).startswith("char") else kind, n)
    return None
def fit_ask(q,v):
    """An answer longer than the question asks for is cut after a whole sentence, never inside one; it stays as it is when even its first sentence is too long."""
    if not isinstance(v,str) or len(v)<=140: return v
    a=asked_len(q)
    if not a: return v
    kind,n=a; ends=[m.end() for m in re.finditer(_SENT_END,v) if not re.search(_SENT_ABBR,v[:m.end()].rstrip("\"')]"),re.I)]
    fits=lambda i,e: i<n if kind=="s" else len(v[:e].split())<=n if kind=="w" else e<=n
    good=[e for i,e in enumerate(ends) if fits(i,e)]
    return v[:good[-1]].strip() if good else v
# ---- 2026-12-31: what the applicant wants to earn stays inside the pay range the job states. Only the Workday bot did this: a dry run for a job at $175,000-$200,000 would have asked
# for $250,000 - $325,000. The filler has the same functions (core.js payTop, payFit).
JOB_PAY=0   # top of the posted range in dollars a year, set per job by set_pay(); 0 = not stated
_PAY_N=r"(\d{1,3}(?:,\d{3})+|\d{5,6}|\d{2,3}(?:\.\d+)?)(?:\.\d\d)? ?([kK]\b)?"
_PAY_R=re.compile(r"(\$|\busd) ?"+_PAY_N+r"(?: ?usd\b)?(?: ?(?:/|per |a )(?:yr|year|annum)\b)? ?(?:-|to|and|through) ?(?:(?:us ?)?\$ ?|usd ?)?"+_PAY_N+r"|()\b"+_PAY_N+r"(?: ?usd\b)? ?(?:-|to) ?"+_PAY_N+r"(?= ?(?:usd|per year|annually|/ ?(?:yr|year))\b)",re.I)
def pay_top(text):
    """The highest yearly pay a text states as a range ("$175,000-$200,000", "$160K - $210K", "$160-210K", "180,000 to 220,000 USD"); 0 when it states none."""
    t=re.sub(r"\s+"," ",re.sub("[\u2010-\u2015\u2212]","-",str(text or ""))[:80000]); best=0
    for m in _PAY_R.finditer(t):
        g=m.groups(); a,ak,b,bk=g[1:5] if g[0] is not None else g[6:10]
        lo,hi=float(a.replace(",","")),float(b.replace(",",""))
        if ak or (bk and lo<1000): lo*=1000
        if bk or (ak and hi<1000): hi*=1000
        if 60000<=lo<=hi<=900000 and hi<=lo*3: best=max(best,int(hi))
    return best
def set_pay(*src):
    """Every bot says before a form what the job pays at most: a number, the queue item's pay or place, or the posting's own text. The first one that states it counts."""
    global JOB_PAY
    JOB_PAY=0
    for x in src:
        n=int(float(x)) if re.fullmatch(r"\d{5,7}(?:\.0+)?",str(x or "").strip()) else pay_top(x)
        if n: JOB_PAY=n; return
def pay_fit(q,v):
    """The standing pay answer ($250,000 - $325,000), lowered into the posted range when that range (or the one the question names) ends below it; every other answer stays as it is."""
    top=(0 if re.search(r"\be\.?g\b|example|format|such as",q or "",re.I) else pay_top(q)) or JOB_PAY or 0
    if not 60000<=top<325000: return v
    lo,hi=(250000,top) if top>=260000 else (min(top,250000),)*2
    rng=f"${lo:,} - ${hi:,}" if hi>lo else f"${hi:,}"
    if isinstance(v,str):
        s=v.strip()
        if s in ("200000","250000","325000") and re.search(r"salary|compensation|\bpay\b|\bctc\b|remuneration|earn|\brate\b|\bbase\b",q or "",re.I): return str(min(int(s),hi))
        if s.startswith("$21,000 - $27,000 per month"): return f"${lo//12//100*100:,}"+(f" - ${hi//12//100*100:,}" if hi>lo else "")+f" per month (about {rng} per year)"
        return re.sub(r"(USD ?)?\$?250,000 - \$?325,000",lambda m: "USD "+rng.replace("$","") if m.group(1) else rng,v)
    if isinstance(v,(list,tuple)) and any(isinstance(x,str) and x.startswith("__PAY__") for x in v):
        over=lambda x: (lambda b: bool(b) and b[0]>=1000 and b[0]>top)(num_band(x,True))
        return [f"__PAY__{lo}-{hi}" if hi>lo else f"__PAY__{hi-5000}-{hi}"]+[x for x in v if not x.startswith("__PAY__") and not over(x)]
    return v
def pick(label,rules):
    # 2026-12-31: a form wrote "non\u2011compete" with the non-breaking hyphen; no rule knew it and a general consent rule answered Yes to "do you have agreements that restrict you". Every
    # special hyphen counts as "-" and every special space as " ", and invisible characters are dropped, before the rules look at a question.
    label=(label or "").translate(_PLAIN)
    if rules is CHOICE_RULES:
        pv=place_prefs(label)
        if pv: return pv
        rules=JOB_CHOICE_RULES+rules
    elif rules is TEXT_RULES: rules=JOB_TEXT_RULES+rules
    i=best_rule(label,rules)
    if i<0: return None
    val=rules[i][1]
    if isinstance(val,str) and (val=="\x00WHY_US\x00" or (ANS.get("why_us") and val==ANS["why_us"])): return fit_ask(label,JOB_WHY or ANS.get("why_us")) or None   # company- and role-specific "why us"; 2026-12-04: only the why-us rules (sentinel) - with no answers.json every empty rule value (zip, name pronunciation) used to equal (ANS.get("why_us") or "\x00WHY_US\x00") and got this paragraph
    return fit_ask(label,pay_fit(label,val))   # 2026-12-31: "in 2-3 sentences", "max 100 words"; pay inside the posted range
def place_prefs(label):
    """The answer that depends on where this job's office is, for a question that names no place ("Do you live within commuting distance of our office?"); None for every other question."""
    for p,v in (PLACE_BAY if JOB_IN_BAY else PLACE_NY if JOB_IN_NY else []):
        if _rx(p).search((label or "").lower()): return v
    return None
def set_place(where="",loc="",text=""):
    """Every bot says before a form where the job's office is: "I live nearby" is true for the Bay Area only, "I would relocate" for New York only."""
    global JOB_IN_BAY,JOB_IN_NY
    w=" ".join(str(x or "") for x in (where,loc)); w=w if w.strip() else (text or "")[:1500]
    JOB_IN_BAY=bool(re.search(r"\bbay\b|\bsf\b",w,re.I) or BAY_LBL.search(w)); JOB_IN_NY=not JOB_IN_BAY and bool(NY_LBL.search(w) or re.search(r"\b(?:ny|nj)\b|new jersey|jersey city|hoboken",w,re.I))
def years_known(q):
    """Years the applicant has in the subject this question names, None when they are not on file."""
    l=(q or "").lower()
    if re.search(r"\b(?:ai|ml|llms?|machine learning|gen-?ai|generative|agentic|rag)\b",l): return 3
    return next((n for rx,n in YEARS_OF if _rx(rx).search(l)),None)
def best_rule(label,rules,skip=None):
    """Index of the rule that answers this question, or -1: the first one that knows it. The employer's own name in the question does not count, unless the rule was written for this
    very employer. skip(pattern) passes a rule over (the smaller bots use it)."""
    i=_first(label,rules,skip); bare=neutral(label)
    if bare!=label:
        j=_first(bare,rules,skip)
        if j!=i and not (i>=0 and _named(rules[i][0])): i=j
    return i
_RXC={}
def _rx(p):
    if p not in _RXC: _RXC[p]=re.compile(p)   # Python's own cache holds 512 patterns: with 1,700 rules every question compiled them all again
    return _RXC[p]
_CAPS={}
def has_caps(pat):
    """A real capital letter in the pattern (EAR, ITAR); \\W, \\S and \\B are not letters. Until 2026-12-31 a pattern with one of them was also tried on the original
    label, where its lowercase exclusions ("how", "if") missed the capitalised first word of the question."""
    if pat not in _CAPS: _CAPS[pat]=bool(re.search(r"[A-Z]",re.sub(r"\\.","",pat)))
    return _CAPS[pat]
def _first(label,rules,skip=None):
    """Index of the first rule that knows this question, or -1. Lowercase alternatives match the lowercased label; CAPITALISED acronyms (EAR, ITAR, EST, FINRA)
    match only where the original label has them in capitals, so 'EAR' never matches 'hear' / 'year' / 'learn'."""
    l=label.lower()
    for i,(pat,_) in enumerate(rules):
        if (_rx(pat).search(l) or (has_caps(pat) and _rx(pat).search(label))) and not (skip and skip(pat)): return i
    return -1
# 2026-12-31: the employer's own name is no topic. Tested with the names of 7,300 followed boards and 19 usual questions: a name like Zip drew the zip code, Superpower a blank, Citizen the
# citizenship, a "... Mobile" the phone number (about 130 names). neutral() puts a name in its place that no rule knows. (ashby_fill/core.js has the same; keep both alike.)
JOB_CO=""   # the employer of the form being filled, as its page or our list names it
NAME_WORDS=r"zip|superpower|source|citizen|unit|remote|company|within|aligned|numeric|pep|visa|field|mobile|phone|policy|state|education|school|resource|suite|snack|join|agree|current|public|level|man|rwa|shift"   # employers whose name is an ordinary word some rule uses in its ordinary sense
NAME_TAIL=r"(?i)[\s,]+(?:inc|llc|ltd|limited|corp|corporation|gmbh|pbc|plc|co|holdings?|group|labs?|technologies|technology|health|security|ai|capital|software|systems|solutions)\.?$"
NAME_PAST=r"(?i)yahoo|jp ?morgan|\bchase\b|morgan stanley|bloomberg|\bcadence\b(?!\s+(?:solutions|health|care|bank|education|aerospace|therapeutics))|\bankr\b|bank of america|merrill|barclays|mantara|hold brothers|compunnel|motocho|hyperion|goldman|tradeweb|municipal credit|bea systems"   # former employers and clients: here the name decides ("have you worked for ... before?" is a Yes)
NAME_BEFORE=r"(?i)\b(?:at|with|for|by|join|joining|joined|about|to|from|why|of|on|in|into|using|use|used|like|choose|chose|choosing|does|do|did|is|are|was|were|has|had|have|can|could|may|should|would|will|shall|must|if|that|and|former|current|previous|any|other|the|which|what|how|where|when|as|than|towards?|behind|inside|through|across|requires?|needs?|expect|want|let|allow|authorize|permit|give|contact|leave|left|know|knew|follow|love|consider|considering|represent|tell|help|helping|support|supporting)\s+[\"'\u201c\u2018(]?$"
NAME_AFTER=r"(?i)\s*(?:/|code\b|status\b|sponsor|work\b|working\b|positions?\b|roles?\b|jobs?\b|number|card|holder|or (?!any|its|one\b|an?\b|another|our|other|the\b)|address|date|level|title|salary|compensation|employer|employment|company\b|location|phone|field\b|based|only\b|first\b|policy\b)"
NAME_VERB=r"(?i)\s+(?:is|has|was|builds?|helps?|values|operates|offers|requires?|may|will|uses|believes|wants|and its|processes|collects|does|can|cannot|provides|asks|participates|recruiters?)\b"
def own_names(co):
    """The ways a form writes this employer's name, longest first: 'Citizen Health, Inc.' -> Citizen Health, Inc. / Citizen Health / Citizen."""
    out=[]; n=re.sub(r"%20|_+"," ",co or "").strip()
    while len(n)>1 and n not in out:
        out.append(n); n=re.sub(NAME_TAIL,"",n).strip(" ,")
    return out+[x for x in (re.sub(r"(?i)\.(?:ai|com|io|co|xyz|app|dev)$","",y) for y in out) if len(x)>1 and x not in out]
def neutral(label):
    """The question with the employer's own name replaced by one no rule knows ('Why Zip?' -> 'Why Acmera?'). A name of one word only where the sentence uses it as a name:
    'Zip code', 'Remote or hybrid' and 'current salary' stay as they are."""
    if not JOB_CO or re.search(NAME_PAST,JOB_CO): return label
    for n in own_names(JOB_CO):
        one=not re.search(r"\s",n); out=""; at=0
        for m in re.finditer(r"(?<![\w.\-])"+re.escape(n)+r"(?![\w\-])",label):
            b,a=label[:m.start()],label[m.end():]
            if one and (re.match(NAME_AFTER,a) or not (re.search(NAME_BEFORE,b) or (re.search(r"(?:^|[.?!:;\n])\s*$",b) and re.match(NAME_VERB,a)) or re.match(r"['\u2019]s\b",a))): continue
            out+=label[at:m.start()]+"Acmera"; at=m.end()
        label=out+label[at:]
    return label
def _named(pat):
    """Was this rule written for this very employer? (its name stands in the pattern and is not an ordinary word)"""
    p=re.sub(r"\\(.)",r"\1",pat).lower()
    return any(len(n)>2 and re.search(r"(?<![a-z0-9])"+re.escape(n.lower())+r"(?![a-z0-9])",p) and not re.fullmatch(NAME_WORDS,n.lower()) and not re.search(NAME_PAST,n) for n in own_names(JOB_CO))
JOB_WHY=""
WHY_BY_CAT={
 "fintech":"it sits where I have spent most of my career: financial systems where correctness, latency and trust matter. I have built trading and market-infrastructure systems at JPMorgan Chase, Morgan Stanley and Bloomberg, and digital-asset systems at Hyperion AI, and this role lets me apply that directly while building modern, AI-enabled platforms",
 "agentic":"you are putting AI agents into production, which is exactly where I have been doing my hands-on work: at Hyperion AI I built an agentic platform (MCP tools with allowlists and budgets, a plan-validate-dispatch-replan loop, evaluation and replay gates), and this role is a chance to bring that, plus 25 years of large-scale systems experience, to a team shipping it to real users",
 "inference":"model serving and inference performance is where I have been spending my hands-on time: at Hyperion AI I served and profiled open-weight models (llama.cpp, prefill/decode throughput, TTFT and TPOT), and I want to do that at your scale",
 "leadership":"the role combines what I do best: building and leading engineering teams while staying close to the architecture and the critical-path code. I led 75+ engineers at Yahoo Finance and a 50+ person organization at JPMorgan Chase, and co-founded Hyperion AI as CTO",
 "platform":"the work is the kind of platform I have spent my career building and operating: large-scale, reliable, cost-aware systems such as Yahoo Finance's move to the cloud for about 40M daily users and low-latency services at JPMorgan Chase. I like owning the architecture and the critical-path code together, and this role combines both",
}
def why_for(company,title,desc):
    """A short, specific 'why us' for this company and role (the fit paragraph follows the posting's category)."""
    cat=cover.category(title or "",desc or "")
    co=(company or "your team").strip()
    return (f"I want to join {co} as {title} because {WHY_BY_CAT.get(cat,WHY_BY_CAT['platform'])}. "
            "I still write critical-path code in Python, Go, Rust and C++, I measure what I build, and I am based in Santa Clara, CA with no sponsorship needed.")
LABEL_JS=r"""
(el)=>{let t='';
 const byId=(id)=>{const l=document.querySelector('label[for="'+CSS.escape(id)+'"]'); return l? l.innerText:'';};
 const byLabelledBy=(e)=>{const a=e.getAttribute('aria-labelledby'); if(!a) return ''; return a.split(/\s+/).map(i=>{const x=document.getElementById(i); return x? x.innerText:'';}).join(' ');};
 if(el.id) t=byId(el.id);
 if(!t){const l=el.closest('label'); if(l) t=l.innerText;}
 if(!t && el.getAttribute('aria-label')) t=el.getAttribute('aria-label');
 if(!t) t=byLabelledBy(el);
 if(!t){const inp=el.querySelector('input[aria-labelledby], input[id], select[id]'); if(inp){ t=byLabelledBy(inp) || (inp.id? byId(inp.id):''); }}
 if(!t){const fs=el.closest('fieldset'); if(fs){const lg=fs.querySelector('legend'); if(lg) t=lg.innerText;}}
 if(!t){let p=el.parentElement; for(let i=0;i<6&&p;i++){
    let lab=null; for(const c of p.querySelectorAll('label, legend')){ if(!c.contains(el) && !el.contains(c) && c.innerText.trim()){lab=c; break;} }
    if(!lab){ for(const c of p.querySelectorAll('.application-label, [class*="label"], [class*="Label"], h3, h4, .field-label, .question')){ if(c!==el && !c.contains(el) && !el.contains(c) && c.innerText.trim() && !/^select\.\.\.$/i.test(c.innerText.trim())){lab=c; break;} } }
    if(lab){t=lab.innerText; break;} p=p.parentElement;}}
 if(!t){let p=el; for(let i=0;i<4&&p;i++){const prev=p.previousElementSibling; if(prev){const s=(prev.innerText||'').trim(); if(s.length>3&&s.length<220&&!/^(select|-|—)/i.test(s)){t=s; break;}} p=p.parentElement;}}
 return (t||'').trim().replace(/\s+/g,' ').replace(/[✱*]/g,'').trim();}
"""
STILL_VISIBLE_JS=r"""(lab)=>{lab=lab.toLowerCase().replace(/\s+/g,' ').slice(0,45); if(lab.length<4) return true;
 for(const e of document.querySelectorAll('label,legend,div,span,p,h3,h4')){ const t=(e.innerText||'').toLowerCase().replace(/\s+/g,' '); if(t.length>400||!t.startsWith(lab)) continue; const r=e.getBoundingClientRect(); if(r.width>0&&r.height>0) return true; }
 return false;}"""
async def label_of(h): return await h.evaluate(LABEL_JS)
EDU_DATE_JS=r"""(el)=>{const i=(el.tagName==='INPUT'||el.tagName==='SELECT')?el:(el.querySelector('input,select')||el);
  const id=i.id||''; if(/^(start|end)-(month|year)--\d/.test(id)) return true;
  const box=i.closest('[class*=education],[id*=education],[data-section*=education]'); if(!box) return false;
  return /date|month|year|graduat/i.test((document.querySelector('label[for="'+CSS.escape(id)+'"]')||{}).innerText||i.getAttribute('aria-label')||id);}"""
EDU_START=(1991,"August"); EDU_END=(1995,"May")   # University of Madras, B.E. Computer Science and Engineering (applicant: 1991-1995)
def edu_value(lab,h=None):
    l=(lab or "").lower(); end=bool(re.search(r"\bend|to\b|graduat|finish|complet",l))
    y,m=EDU_END if end else EDU_START
    if "month" in l: return m
    if "year" in l: return str(y)
    return None
async def is_edu_date(h):
    """An education start/end date field. The resume gives no graduation years, so these are never guessed."""
    try: return await h.evaluate(EDU_DATE_JS)
    except Exception: return False
async def is_required(h):
    return await h.evaluate("(el)=>el.required||el.getAttribute('aria-required')==='true'||/\\*|✱|required/i.test((el.closest('label,fieldset,div')||{}).innerText||'')")
PAY_TEXT_JS="""()=>{const b=document.body.cloneNode(true); b.querySelectorAll('form,select,fieldset,textarea,script,style,[role="listbox"],[role="radiogroup"]').forEach(x=>x.remove()); return b.textContent.slice(0,80000);}"""
async def fill_text(page,h,val):
    if re.search(r"__[A-Z]{3,}__", str(val)): return False   # an internal token of the rules is never typed into a form (2026-12-31)
    try:   # a number-only box takes the leading figure ("$250,000 - $325,000" -> 250000); an answer without one stays out (2026-12-31)
        if (await h.get_attribute("type") or "")=="number" and not re.fullmatch(r"-?\d+(?:\.\d+)?",str(val).strip()):
            m=re.match(r"(?:up to |about |around |over |more than |at least )?\$?\s?(\d{1,3}(?:,\d{3})+|\d+)",str(val).strip(),re.I)
            if not m: return False
            val=m.group(1).replace(",","")
    except Exception: pass
    try:
        await h.scroll_into_view_if_needed(timeout=3000)
        await h.click(timeout=3000); await h.fill(val)
        await h.dispatch_event("input"); await h.dispatch_event("change"); await h.press("Tab"); return True
    except Exception:
        try: await h.click(timeout=3000); await h.type(val,delay=10); await h.press("Tab"); return True
        except Exception: return False
async def autocomplete_fill(page,h,text,prefer,strict=False,retry_texts=()):
    """Type into an autocomplete box and pick the first matching suggestion. strict: only a suggestion matching prefer
    (never the first one or Enter), trying retry_texts in turn; a wrong city is worse than an empty field."""
    if strict:
        for t in (text,)+tuple(retry_texts):
            got=await autocomplete_fill(page,h,t,prefer,strict=False,retry_texts=("__strict__",))
            if got=="picked": return got
            if got=="nosugg": return "typed"   # a plain text box (no suggestion list): the typed city stays
        try: await h.fill(""); await dismiss_menu(page,h)
        except Exception: pass
        return None
    try:
        await h.scroll_into_view_if_needed(timeout=3000); await h.click(timeout=3000); await h.fill("")
        await h.type(text,delay=40); await page.wait_for_timeout(1800)
        opts=page.locator('[role="option"]:visible:not(.iti__country), [role="listbox"] li:visible, [class*="dropdown"] li:visible, [class*="option"]:visible, [class*="Option"]:visible, [class*="suggestion"]:visible')
        n=await opts.count()
        if retry_texts==("__strict__",) and n==0: return "nosugg"
        for i in range(min(n,30)):
            o=opts.nth(i)
            try:
                if await o.is_visible() and re.search(prefer,await o.inner_text(),re.I): await o.click(timeout=3000); await page.wait_for_timeout(500); return "picked"
            except Exception: pass
        if retry_texts==("__strict__",): return None
        for i in range(min(n,30)):
            o=opts.nth(i)
            try:
                if await o.is_visible(): await o.click(timeout=3000); await page.wait_for_timeout(500); return "picked-first"
            except Exception: pass
        if n: await h.press("ArrowDown"); await h.press("Enter"); await page.wait_for_timeout(500); return "enter"
        await dismiss_menu(page,h); return None   # no suggestions: Enter here would submit the form
    except Exception: return None
async def choose_select(page,h,options_pref,label=""):
    opts=await h.evaluate("(s)=>[...s.options].map(o=>o.text.trim())")
    usable=mask_hear(opts,label)
    _exact=[p2 for p2 in options_pref if p2 and any(o and o.lower()==p2.lower() for o in usable)]   # 2026-11-18: an exact option for any preference first ('United States of America' over 'United States Minor Outlying Islands')
    for pref in _exact+[p2 for p2 in options_pref if p2 not in _exact]:
        # exact option first, then a leading / whole-word match, then a plain substring for longer preferences
        cand=[o for o in usable if o and o.lower()==pref.lower()] or [o for o in usable if o and _match(o,pref)] or [o for o in usable if o and len(pref)>=4 and pref.lower() in o.lower()]
        for o in cand[:1]:
                try:
                    if await h.is_visible(): await h.select_option(label=o)
                    else: raise RuntimeError("hidden")
                    return o
                except Exception:
                    try:
                        await h.evaluate("(s,label)=>{for(const op of s.options){if(op.text.trim()===label){s.value=op.value; op.selected=true;}} s.dispatchEvent(new Event('input',{bubbles:true})); s.dispatchEvent(new Event('change',{bubbles:true})); if(window.jQuery){try{window.jQuery(s).trigger('change');}catch(e){}}}",o)
                        return o
                    except Exception: pass
    return None
def profile_ref(v):
    """Resolve a batch value written as "[profile:<key>]" (e.g. "[profile:email_alt]") from JOBS_DIR/profile.json, so contact details stay out of this repo; None if the key is missing."""
    m=re.fullmatch(r"\[profile:(\w+)\]",v or "")
    if not m: return v
    val=json.load(open(os.path.join(JOBS_DIR,"profile.json"))).get(m.group(1))
    if not val: print(f"profile.json has no {m.group(1)!r}; using the default",flush=True)
    return val
def set_email(em):
    """Switch the applicant email for the next application (profile value + the e-mail text rule)."""
    old=P.get("email"); P["email"]=em
    for i,(pat,val) in enumerate(TEXT_RULES):   # 2026-11-03: every rule answering with the previous address (the e-mail rule's pattern changed on 10-14, so matching the pattern text missed it)
        if pat==r"e-?mail" or (old and val==old): TEXT_RULES[i]=(pat,em)
CUR_ATS=None   # set per job by run_one: some behaviours depend on the host site
CUR_JOB={"src":None}   # set per job by the batch: where the role was found ('indeed...' -> the source answer is Indeed)
# work environments the applicant has managed in (startups Hyperion AI/Motocho/Ankr, product companies Yahoo Finance/Bloomberg, banks JPMC/Morgan Stanley/Barclays, Cadence)
ENV_TRUE=r"internal or external audit controls|audit controls|\bsoc ?2\b|\bsox\b|sarbanes|vendor negotiation|budget ownership|healthcare or benefits|healthcare|health ?tech|backend systems powering|consumer apps|start-?up|scale-?up|product-led|ambiguous|evolving|roadmap|enterprise|established processes|remote|distributed|hybrid|cross-functional|global|regulated|fintech|financ|b2b|saas|platform|\bai\b|\bml\b|cloud|high-growth|fast-moving|early-stage|growth-stage|public company|series [a-f]"
# option statements that are true for the applicant (Santa Clara, CA; hybrid in SF Bay Area fine; open to relocation elsewhere)
STACK_TRUE=(r"c\+\+|\brust\b|\btokio\b|\bgo\b(?!-)|\bgolang\b|\bc#|\.net\b|\bdotnet\b|\bpython\b|\bscripting\b|\bbash\b|\bshell\b|\bperl\b|\bsolidity\b|\bsmart contracts?\b|\btypescript\b|\bjavascript\b|\bnode(?:\.?js)?\b|\breact\b(?! native)|\bjava\b|\bsql\b(?! server)|\bpostgres\w*|\bmariadb\b|\bcassandra\b|\bredis\b|\bsybase\b|\bpinecone\b"
 r"|\bkafka\b(?! streams)|\bredpanda\b|\btemporal\b|\bflink\b|\bspark\b|\bdatabricks\b|\btibco\b|\bwebsockets?\b|\bkubernetes\b(?! operators?)|\bk8s\b|\bdocker\b|\bterraform\b|\bjenkins\b|\bpuppet\b|\baws\b|\bamazon web services\b|\bgcp\b|\bgoogle cloud\b|\bazure\b(?! devops)|\blambda\b|\bvertex\b|\bopen ?telemetry\b|\botel\b|\bprometheus\b|\bgrafana\b"
 r"|\bmicro-?services\b|\brest(?:ful)?\b(?= ?api|$|[ ,/)]+(?:grpc|api))|\bgrpc\b|\bfast ?api\b|\bproto(?:col )?buf\w*|\boauth\w*|\boidc\b|\bci/cd\b|\bgit\b|\blinux\b|\bllms?\b|\blarge language models?\b|\bmachine learning\b|\bpytorch\b|\btensorflow\b|\btfx\b|\bhugging ?face\b|\bllama\b|\bllama\.cpp|\bqwen\b|\bonnx\b|\bvllm\b|\brag\b|\bretrieval[- ]augmented\b|\bopenai\b(?! agents)|\banthropic\b|\bclaude\b|\blangchain\b|\blang ?graph\b|\bcrew ?ai\b|\bauto ?gen\b|\bopenclaw\b|\bmodel context protocol\b|\bmcp\b|\bfine-?tun\w*|\bquantization\b"
 r"|\bethereum\b|\bevm\b|\bsolana\b|\bhyperledger\b|\bbesu\b|\bzksync\b|\bhyperliquid\b|\bcanton\b|\bdaml\b|\bfireblocks\b|\bstable ?coins?\b|\btokeni[sz]\w+|\bdefi\b|\bwallets?\b|\bcustody\b|\bmpc\b|\bhsm\b|\bsgx\b|\bplaid\b|\bkyc\b|\baml\b|\boms\b|\border management\b|\bems\b|\bexecution management\b|\bmarket data\b|\bsmart order rout\w*|\border books?\b|\brisk\b|\bsettlement\b|\bclearing\b|\breconciliation\b|\bfix protocol\b|\bfix engine\b|\bkdb\b|\blow[- ]latency\b|\bhigh[- ]frequency\b"
 r"|\bunit test\w*|\bintegration test\w*|\bend-to-end test\w*|\be2e\b|\bregression\b|\bperformance test\w*|\bload test\w*|\bapi test\w*|\bautomated test\w*|\btdd\b|\bdistributed systems?\b|\bevent[- ]driven\b|\bobservability\b|\bmonitoring\b"
 r"|\bhir(?:ed|ing|e) (?:and \w+ )?(?:\w+ )?(?:engineers?|managers?|teams?|talent|people|developers?)\b|\bhiring\b|\brecruiting\b|\bmentor\w*|\bcoach\w*|\bperformance (?:reviews?|management)\b|\bmanaging performance\b|\bcareer (?:growth|development)\b|\bteam[- ]building\b|\bbuil(?:t|d|ding) (?:and \w+ )?(?:a |an |the )?(?:engineering )?teams?\b|\bmanag(?:ed|ing) (?:other )?(?:managers|engineers|people|teams?)\b|\bled (?:a |an |the |multiple |several |cross-functional |distributed |global )*(?:engineering )?teams?\b|\b(?:co-?)?found(?:ed|ing) (?:a |my own |an )?(?:company|start-?up|business)\b|\broadmaps?\b|\bstakeholders?\b|\bcross-functional\b|\bone-on-ones?\b|\b1:1s?\b|\bfeedback\b|\borg(?:ani[sz]ational)? design\b|\bonboarding\b|\barchitecture (?:reviews?|decisions?)\b|\bcode reviews?\b|\bsystems? design\b"
 r"|\brecommend(?:er|ation) (?:systems?|models?|engines?)\b|\bai agents?\b|\bllm agents?\b|^agents\b|\bagentic\b|\bmulti-?agent\b|\bagent (?:orchestration|frameworks?|systems?|platforms?)\b|\b(?:model|llm|agent|ai) evals?(?:uations?)?\b|^evals?(?:uations?)?\b|\bfraud detection\b|\bdrift detection\b|\btrading (?:systems?|platforms?|infrastructure)\b|\bmanag(?:ed|ing) (?:a team of |up to |over )?(?:[1-9]|[1-6]\d|7[0-5])\+? (?:\w+ )?(?:engineers|people|reports|developers)\b")   # 2026-12-31: only what stands in one of the two resumes or was confirmed by the applicant (C#/.NET, Azure, TypeScript/JS, Node.js, React, Spark/Databricks, SQL, Solidity); before, my own list also ticked Airflow, MySQL, GraphQL, pgvector, GitHub Actions
STACK_FALSE=r"react native|next\.?js|nuxt|angular|vue|openai agents|aws certif|certified|certification|p ?& ?l\b|profit|budget|fund-?rais|venture|raised|board\b|m ?& ?a\b|acqui|\bipo\b|lay-?off|laid off|terminat|patent|publi(?:shed|cation)|\bphd\b|clearance|mobile|\bios\b|android|firmware|\bsales\b|quota"
TICK_NEG=r"^\s*(?:none\b|no\b|not\b|n/?a\b|neither\b|other\b|prefer not|decline|i (?:do not|don'?t|have not|haven'?t|am not|never|cannot|can'?t)\b|i'?m not\b|never\b)|\bnone of\b|\bnot applicable\b|\b(?:don'?t|do not|haven'?t|have not|never)\b|\bno (?:experience|preference)\b"
_NOTPROD=r"\banthropic\b|\bclaude\b(?! code)|\blang ?graph\b|\bcrew ?ai\b|\bauto ?gen\b|\bopenclaw\b|\bvllm\b|\bonnx\b|\bhyperledger\b|\bbesu\b|\bzksync\b|\bcanton\b|\bdaml\b|\bvertex\b"   # evaluated or integrated in proofs of concept, not run in production
_PRODQ=r"\b(?:production|productioni[sz]ed|deployed|shipped|at scale|live systems?)\b"
_COUNTRYO=r"^(?:the )?(?:united states|u\.?s\.?a?\.?|canada|united kingdom|u\.?k\.?|european union|e\.?u\.?|india|australia|germany|france|singapore|mexico|brazil|israel|japan)\b"
_USO=r"^(?:the )?(?:united states|u\.?s\.?a?\.?)(?![a-z])(?!.*\b(?:outside|not|except)\b)"
# [question, options that must be there (two or more), true options, options never true, how]: closed = tick what is known, the rest is not true; none = the true answer is "none"; all = only when every option is decided
TICKS=[
 [r"\bregulations?\b.{0,40}\b(?:work\w*|experience\w*|familiar)\b|\b(?:compliance|regulat\w+|governance|security|privacy|audit)\b.{0,50}\b(?:frameworks?|standards?|regulations?|requirements?|regimes?|programs?|polic\w+|certifications?)\b.{0,60}\b(?:work\w*|experience\w*|familiar|implement\w*|support\w*|led|used)\b","",r"\bsoc ?-?2\b|\biso\b.{0,8}27001|\bnist\b|\bgdpr\b|\bccpa\b|\bkyc\b|\baml\b","","closed"],
 [r"\bcertified\b|\b(?:which|what|list|select|hold|have|any|current|professional)\b.{0,60}\b(?:certifications?|certificates?|licen[cs]es?|designations?|accreditations?)\b|^(?:professional )?(?:certifications?|licen[cs]es?)\b","","(?!)","","none"],
 [r"\b(?:languages?)\b",r"^(?:english|spanish|french|german|mandarin|chinese|hindi|tamil|portuguese|japanese|korean|italian|arabic|russian|dutch|hebrew|polish)\b",r"^(?:english|tamil|hindi)\b",r"\b(?:basic|beginner|elementary|limited|conversational|not)\b","closed"],
 [r"\b(?:authori[sz]\w*|legally|eligible|right|permit\w*)\b.{0,40}\bwork\b|\bwork (?:authori[sz]ation|permit|visa|rights?)\b",_COUNTRYO,_USO,"","closed"],
 [r"\b(?:current\w*|presently|now|where do you) (?:live|liv\w+|located|based|resid\w+)\b|\bwhere (?:are|do) you (?:located|based|live|reside)\b","",_BAYP+r"|\bcalifornia\b|\bwest coast\b|\bpacific\b|"+_USO,_OTHERP,"closed"],
 [r"\b(?:offices?|locations?|cit(?:y|ies)|hubs?|sites?|places?|where|regions?)\b.{0,90}\b(?:work|based|prefer\w*|open|interest\w*|commut\w*|willing|able|available|relocat\w*|appl\w*|consider\w*)\b|\b(?:preferred|desired) (?:work )?(?:offices?|locations?|cit)","",_BAYP+r"|"+_NYP+r"|^(?:fully |100% )?remote\b(?!.{0,4}(?:canada|uk\b|emea|europe|latam|india|apac))|\bremote\b.{0,12}\b(?:us|usa|u\.s\.|united states)\b",_OTHERP+r"|\bcanada\b|\bemea\b|\beurope\b|\blatam\b|\bapac\b|\bindia\b|\bnew jersey\b","closed"],
 [r"\b(?:work(?:ing)?|office|location) (?:arrangements?|models?|modes?|styles?|set-?ups?|environments?|preferences?)\b|\b(?:remote|hybrid)\b.{0,20}\b(?:hybrid|on-?site|in-?office)\b","",r"\bremote\b|\bhybrid\b",r"\b(?:5|five) days\b|\bfull[- ]?time (?:on-?site|in[- ]office)\b","closed"],
 [r"\b(?:employment|engagement|contract)\b.{0,12}\btypes?\b|\btypes? of (?:employment|engagement|contract|opportunit\w+|work|roles?|positions?|jobs?)\b|\b(?:employment|work|job) (?:status|preferences?)\b",r"\bfull[- ]?time\b|\bpart[- ]?time\b|\bcontract\w*|\bintern\w*|\btemporary\b|\bpermanent\b",r"\bfull[- ]?time\b|\bpermanent\b|^w-?2\b|\bdirect hire\b|\bsalaried\b",r"\bpart[- ]?time\b|\bcontract\w*|\bintern\w*|\btemporary\b|\bfractional\b","closed"],
 [r"\b(?:roles?|positions?|tracks?|levels?|job functions?|career paths?)\b.{0,60}\b(?:interest\w*|open to|looking for|consider\w*|prefer\w*|excit\w*|appeal\w*)\b|\b(?:interest\w*|open to|looking for|consider\w*|prefer\w*|excit\w*)\b.{0,60}\b(?:roles?|positions?|tracks?|job functions?|career paths?)\b","",r"\bindividual contributors?\b|\bic\b|\btech(?:nical)? leads?\b|\bstaff\b|\bprincipal\b|\bdistinguished\b|\barchitect\w*|\bengineering manag\w*|\bpeople manag\w*|^manag(?:er|ement)\b|\bdirectors?\b|\bhead of\b|\bvps?\b|\bvice president\b|\bcto\b|\bexecutives?\b|\bleadership\b|\bfounding\b|\bback-?end\b|\bplatform\b|\binfrastructure\b|\bdistributed systems?\b|\bai\b|\bmachine learning\b|\bagents?\b|\bdata (?:engineering|platform|infrastructure)\b|\bfull[- ]?stack\b|\bsoftware engineer\w*|^engineering\b|\bproduct (?:manag\w*|engineer\w*)|\bforward[- ]deployed\b|\bblockchain\b|\bcrypto\b",r"\bcontract\b|\bpart[- ]?time\b|\bintern\w*|\bfractional\b|\bsales\b|\bmarketing\b|\bdesign(?:er)?\b|\bsupport\b|\brecruit\w*|\bsecurity\b|\bmobile\b|\bios\b|\bandroid\b|\bfront-?end\b|\bhardware\b|\brobot\w*|\bembedded\b|\bfirmware\b|\bqa\b|\bresearch scien\w*|\bdata scien\w*|\blegal\b|\bfinance\b|\boperations\b|\bcustomer\b","closed"],
 [r"\b(?:titles?|roles?|positions?)\b.{0,30}\b(?:held|had|been)\b","",r"\bcto\b|\bchief technology\b|\bdirector\b|\barchitect\b|\btech(?:nical)? lead\b|\bteam lead\b|\bfounder\b","","closed"],
 [r"\b(?:teams?|functions?|disciplines?)\b.{0,40}\b(?:led|managed|lead|overseen|built|run)\b|\b(?:led|managed|overseen)\b.{0,40}\b(?:teams?|functions?|disciplines?)\b",r"\bback-?end\b|\bfront-?end\b|\bplatform\b|\binfrastructure\b|\bsre\b|\bdata\b|\bmobile\b|\bdesign\b|\bproduct\b|\bdevops\b|\bqa\b|\bmachine learning\b|\bml\b",r"\bback-?end\b|\bplatform\b|\binfrastructure\b|\bcloud\b|\bsre\b|\bsite reliability\b|\bmachine learning\b|\bml\b|\bai\b|\bblockchain\b|\bsmart contracts?\b|\bmobile\b|\bsoftware engineering\b|^engineering\b",r"\bdata (?:scien\w*|analyst\w*)|\bdesign\b|\bproduct (?:design|management)\b|\bsecurity\b|\bhardware\b","closed"],
 [r"\b(?:industr(?:y|ies)|sectors?|verticals?|domains?)\b","",r"\bfinanc\w*|\bfin-?tech\b|\bbank\w*|\bcapital markets?\b|\btrading\b|\bhedge funds?\b|\basset management\b|\bwealth\b|\binvest(?:ment|ing)s?\b|\blending\b|\bcredit\b|\bcrypto\w*|\bweb ?3\b|\bblockchain\b|\bdigital assets?\b|\bdefi\b|\bhealth\w*|\bartificial intelligence\b|\bai\b|\bsaas\b|\bsoftware\b|\btechnology\b|\btech\b|\bstart-?ups?\b",r"\bgovernment\b|\bpublic sector\b|\bdefen[cs]e\b|\bed-?tech\b|\binsur\w*|\bbio-?tech\b|\blife sciences?\b|\bagri\w*|\bprop-?tech\b|\bclimate\b","closed"],
 [r"\b(?:stages?|sizes?|types?|kinds?)\b.{0,30}\b(?:compan\w*|start-?ups?|organi[sz]ations?|business\w*)\b|\b(?:compan\w*|start-?ups?|organi[sz]ations?)\b.{0,12}\b(?:stages?|sizes?|types?)\b","",r"\bearly\b|\bseed\b|\bstart-?ups?\b|\bfounding\b|\bpublic(?:ly)?\b|\benterprise\b|\blarge\b|\bfortune\b|\ball of the above\b",r"\bpublic sector\b|\bgovernment\b","closed"],
 [r"\bpayments?\b.{0,30}\b(?:rails?|methods?|networks?|systems?|types?)\b","",r"\bstable ?coins?\b|\btokeni[sz]ed\b|\bblockchain\b|\bcrypto\w*|\bon-?chain\b","","closed"],
 [r"\bagents?\b.{0,40}\b(?:frameworks?|sdks?|librar\w+|orchestrat\w+|tool-?kits?)\b","",r"\blangchain\b|\blang ?graph\b|\bcrew ?ai\b|\bauto ?gen\b|\bopenclaw\b|\bcustom\b|\bin-?house\b|\b(?:my|our) own\b|\bhome-?grown\b|\bmodel context protocol\b|\bmcp\b","","closed"],
 [r"\b(?:llms?|models?)\b.{0,30}\b(?:providers?|vendors?|apis?|famil\w+)\b|\bwhich (?:\w+ )?(?:llms?|(?:foundation |language )?models?)\b","",r"\bopen ?ai\b|\bgpt\b|\banthropic\b|\bclaude\b|\bllama\b|\bqwen\b|\bopen[- ](?:source|weights?)\b|\bself-?hosted\b|\blocal models?\b|\bhugging ?face\b|\bvertex\b","","closed"],
 [r"\bvector\b.{0,20}\b(?:databases?|dbs?|stores?|search)\b","",r"\bpinecone\b|\bredis\b","","closed"],
 [r"\bconfirm\b|\b(?:check|select|tick) (?:all|each)\b.{0,40}\b(?:true|statements?)\b|\bdo you meet\b|\bstatements?\b.{0,30}\b(?:true|apply|applies)\b|\b(?:minimum|basic) (?:requirements?|qualifications?)\b",r"^\s*(?:i\b|i'm\b|i've\b|i’m\b|yes\b|over\b|at least\b|able\b|must\b|authori[sz]ed\b)",r"\b(?:at least|over|older than|or) (?:the age of )?18\b|\b18 (?:years|or older)|\b(?:authori[sz]ed|eligible|right) to work in the (?:united states|u\.?s)|\bu\.?s\.? citizen\b|\b(?:based|live|living|located|reside|residing) in the (?:united states|u\.?s)|\bpacific (?:time|hours|business)|\bbachelor'?s?\b|\bwithout (?:visa )?sponsorship\b|\bstart (?:immediately|right away|within (?:\d+|two|three|four) (?:business )?(?:days|weeks))\b|\breliable transportation\b|\bdriver'?s licen[cs]e\b",r"\b(?:require|need|will need)\b.{0,30}\bsponsor\w*|\bvisa holder\b|\bnon-?u\.?s\b","all"],
]
TICK_SKIP=r"\b(?:native|first) language\b|\bmother tongue\b|\bhear\b|\bheard\b|\blearn(?:ed)? (?:about|of)\b|\bfind (?:out|us)\b|(?<!open[- ])(?<!data )\bsource\b(?! (?:code|control|of (?:truth|funds|income)))|\breferr\w*|\bethnic\w*|\brace\b|\bracial\b|\bgender\b|\bsexual\b|\borientation\b|\bdisab\w*|\bveteran\w*|\bmilitary\b|\bpronouns?\b|\bsanction\w*|\bcitizenship\b|\bidentify as\b|\bfaith\b|\breligio\w*|\bwhere have you seen\b"
TICK_LEAVE=r"\b(?:prepar|complet|writ|fill|draft|assist|creat|submit)\w*\b.{0,40}\b(?:applications?|resume|cv|cover letter|answers?|responses?)\b|\b(?:never|not) (?:yet )?(?:used|worked|had|tried)\b|\bhaven'?t\b|\bleast\b(?! \d)|\bunfamiliar\b|\b(?:like|want|wish|hope|hoping|interested|eager|excited|plan\w*|looking) (?:to|in) (?:\w+ )?(?:learn|gain|develop|grow|improv)\w*|\bcontribut\w*|\bmaintain(?:er|ed)\b|\bopen[- ]source projects?\b|\bour (?:own )?(?:products?|platform|services?|solutions?|tools?|apps?)\b|\b(?:products?|services?) of ours\b|\bideal\b|\bmotivat\w*|\bmatters? (?:most |more )?to you\b|\bbenefits\b|\bperks\b"   # not a list of what the applicant knows or has done: theirs to answer
TICK_FEW=r"\b(?:up to|at most|maximum(?: of)?|max\.?(?: of)?|no more than|top|choose|select|pick)\s+(?:your )?(?:top )?(\d|two|three|four|five)\b(?:\s*(?:-|to)\s*(\d))?"
TICK_ORDER=[r"\bc\+\+",r"\bpython\b",r"\bgo\b|\bgolang\b",r"\brust\b",r"\bjava\b",r"\bdistributed systems?\b|\blow[- ]latency\b",r"\bagent\w*",r"\bllms?\b",r"\brag\b",r"\bkubernetes\b",r"\bkafka\b",r"\baws\b",r"\bpostgres\w*"]   # strongest first, for "select up to 3"
TICK_BEST=r"\bc\+\+|\bpython\b|\bgo\b|\bgolang\b|\brust\b|\bjava\b"   # languages for "expert", "strongest"
TICK_Q=r"\bselect all\b|\bcheck all\b|\ball that apply\b|\btick all\b|\bchoose all\b|\bmultiple (?:choice|selections?)\b|\benvironments\b|\bbest describes?\b|\bwhich (?:of (?:the following|these) )?(?:\w+ ){0,3}(?:technolog\w*|tools?|languages?|frameworks?|services|platforms?|types of|kinds of|practices|people-leadership|leadership|systems?|skills?|areas|databases?|librar\w+)\b|\bwhich of (?:the following|these)\b"
def tick_set(q,opts):
    """'Select all that apply': the indexes of the options that are true for the applicant; [] = none is known, leave the question open; None = another kind of question (source, race, one answer): the caller goes on as before."""
    ql=(q or "").translate(_PLAIN).lower(); O=[(o or "").translate(_PLAIN).lower().strip() for o in opts]
    if len(O)<2 or re.search(TICK_SKIP,ql) or all(re.match(r"(?:yes|no)\b",o) for o in O if o): return None
    if re.search(TICK_LEAVE,ql): return []
    few=re.search(TICK_FEW,ql); n=0
    if few: n=max(int({"two":2,"three":3,"four":4,"five":5}.get(x,x)) for x in few.groups() if x)
    if n==1: return None
    def cut(ks):   # "select up to 3": the strongest first
        if not n or len(ks)<=n: return ks
        rank=lambda k: next((r for r,p in enumerate(TICK_ORDER) if re.search(p,O[k])),99)
        return sorted(sorted(ks,key=lambda k:(rank(k),k))[:n])
    prod=bool(re.search(_PRODQ,ql))
    def true_ones(tt,tf): return [i for i,o in enumerate(O) if o and re.search(tt,o) and not (tf and re.search(tf,o)) and (not re.search(TICK_NEG,o) or "all of the above" in o) and not (prod and re.search(_NOTPROD,o))]
    w=pick(q,CHOICE_RULES)
    if w and w[0]=="__MULTI__":
        ks=[]
        for p in w[1:]:
            k=best_index(opts,str(p))
            if k is not None and k not in ks: ks.append(k)
        return cut(ks)
    if w and w[0]=="__ASK__": return []   # a rule that leaves the question to the applicant is final
    for tq,to,tt,tf,how in TICKS:
        if not re.search(tq,ql) or (to and sum(bool(re.search(to,o)) for o in O)<2): continue
        if how=="none":
            k=next((i for i,o in enumerate(O) if re.match(r"(?:none|no\b|n/?a\b|not applicable|i (?:do not|don'?t) (?:have|hold))",o)),None)
            return [k] if k is not None else []
        ks=true_ones(tt,tf)
        if how=="all" and any(i not in ks and not (tf and re.search(tf,o)) for i,o in enumerate(O) if o): return []
        return cut(ks)
    if not re.search(TICK_Q,ql): return None
    ks=true_ones(STACK_TRUE,STACK_FALSE)
    if re.search(r"\blanguages?\b",ql) and re.search(r"\bexperts?\b|\bexpertise\b|\bstrongest\b|\bprimary\b|\bbest\b|\bdeep\w*\b",ql): ks=[k for k in ks if re.search(TICK_BEST,O[k])] or ks
    if not ks and re.search(r"\benvironments?\b|\bbest describes?\b|\bcompan\w+|\borgani[sz]ation|\bcultures?\b|\bsettings?\b",ql): ks=true_ones(ENV_TRUE,STACK_FALSE)
    return cut(ks) or None
OPTION_TRUE=r"(currently )?(live|based|located|reside) in (the )?(sf |san francisco |greater )?bay area|santa clara|(live|based|located|reside) in (the )?(san francisco|silicon valley|california)|comfortable with a hybrid position commuting to the (san francisco|sf) office"
async def dismiss_menu(page,inp=None):
    """Close an open dropdown/autocomplete menu. Blur first: on Wellfound the Escape key closes the whole apply modal."""
    try:
        if inp is not None: await inp.evaluate("el=>el.blur()")
    except Exception: pass
    await page.wait_for_timeout(250)
    if CUR_ATS!="wellfound":
        try: await page.keyboard.press("Escape")
        except Exception: pass
async def tick(h):
    """Check a checkbox/radio; custom-styled inputs are hidden, so fall back to clicking their label or setting the state directly."""
    try: await h.check(timeout=3000); return True
    except Exception:
        await h.evaluate("(el)=>{const l=el.id&&document.querySelector('label[for=\"'+CSS.escape(el.id)+'\"]'); if(l) l.click(); else {el.click();} if(!el.checked){el.checked=true; el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));}}")
        return True
async def body_text(page):
    """document.body.innerText, tolerant of a navigation landing mid-call (e.g. Greenhouse jumping to /confirmation)."""
    for i in range(3):
        try: return await page.evaluate("()=>document.body.innerText")
        except Exception:
            if i==2: raise
            await page.wait_for_timeout(2500)
# ---- signatures: closed unless the applicant allowed them (JOBS_DIR/sign_permission.json {"granted_at": ..., "words": their own words}; the other bots read the same file)
def _sign_ok():
    try: d=json.load(open(os.path.join(JOBS_DIR,"sign_permission.json"))); return bool(d.get("granted_at") and d.get("words"))
    except Exception: return False
SIGN_OK=_sign_ok()
SIGN_YES=["I agree","Yes, I agree","Yes","Agree","I consent","I accept","Accept","I acknowledge","Acknowledge","yes"]
SIGN_Q=re.compile(r"^applicant.?s statement (&|and) acknowledge?ment|i certify that the foregoing answers are true and correct.{0,120}signature|certification above and understand and agree to its terms\.? please type your name|by typing my name below|type your (full )?(legal )?name to (sign|attest)|typing your (full )?(legal )?name .{0,40}(signature|attest)|^(e-?|electronic |digital )?signature\b(?!,? (project|achievement|work|accomplishment|style|skill|strength|product|move|lead))|your (electronic |digital )?signature\b(?! (project|achievement|work|accomplishment|style|skill|strength|product|move|lead))|enter your (full )?(legal )?name to signify",re.I)
_SIGN_NEVER=re.compile(r"\b(text|sms) messag\w*|\bsms\b|personally (completed|filled|prepared|written|wrote|answered)|\b(did not|didn.t|have not|haven.t|never) (use|used|utilize|utilized)\b.{0,40}(\bai\b|artificial intelligence|generative|chatgpt)|(without|no) (the )?(use|help|assistance) of (any )?(ai\b|artificial intelligence|generative|chatgpt|automated tools)|my own (independent )?work|non-?disclosure|confidentiality agreement|\bnda\b",re.I)
def sign_allowed(t):
    """May this statement be signed? Only with the permission on file, and never arbitration, waivers of legal rights, text messages, an NDA or a statement about who wrote the application."""
    t=re.sub(r"\s+"," ",t or "").strip()
    return bool(SIGN_OK and t and not re.search(_ARB,t,re.I) and not _SIGN_NEVER.search(t))
async def block_text(h):
    """The whole question a field belongs to, with its description."""
    try: return await h.evaluate("(el)=>{const b=el.closest('.field-wrapper,.application-question,.custom-question,.field,fieldset,[class*=question]')||el.parentElement; return b?(b.innerText||'').slice(0,12000):'';}")
    except Exception: return ""
async def may_sign(h,lab,report):
    if not SIGN_OK or not (re.search(_Q_ESIGN,lab or "",re.I) or SIGN_Q.search(lab or "")): return False
    t=re.sub(r"\s+"," ",(await block_text(h))+" "+(lab or ""))
    if not sign_allowed(t): report.setdefault("sign_refused",[]).append(t[:300]); return False
    report.setdefault("signed",[]).append(t[:3000]); return True
def sign_name(lab):
    import datetime as _dt
    from zoneinfo import ZoneInfo
    return P["name"]+(_dt.datetime.now(ZoneInfo("America/Los_Angeles")).strftime(", %m/%d/%Y") if re.search(r"\bdate\b",lab or "",re.I) else "")
OPT_SEL='[role="option"]:visible:not(.iti__country), [class*="select__option"]:visible, [class*="Select__option"]:visible'
async def visible_options(page):
    o=page.locator(OPT_SEL)   # 2026-12-31: all options in one call; it read 60, so 'United States' in a list of 200 countries was never seen
    try: return o,[(x or "").strip() for x in await o.evaluate_all("els=>els.slice(0,900).map(e=>e.innerText||'')")]
    except Exception: pass
    n=await o.count(); t=[]
    for i in range(min(n,60)):
        try: t.append((await o.nth(i).inner_text()).strip())
        except Exception: t.append("")
    return o,t
_NOMOVE=re.compile(r"\b(?:not|never|cannot|unable|no longer|(?:don|won|can|wouldn|couldn)['\u2019]?t)\b(?:(?!\b(?:but|however|though|yet)\b)[^,.;]){0,40}\brelocat",re.I)
def _match(t,pref,strict=False,_ASIAN_SUB=re.compile(r"\b(east|southeast|south-east|central|west|western|eastern)\s+asian\b",re.I),_OURS=re.compile(r"\bsouth asian\b|\basian indian\b|\bindian\b(?! or alaska)",re.I)):
    """Option text t satisfies preference pref: equal, or pref is a leading/whole-word phrase of t ('Male' never matches 'Female'). strict: equal/leading only.
    An 'Asian' preference never picks an option naming another Asian subgroup ('East Asian', 'Asian - Southeast Asian', 'Middle Eastern/North African And Central Asian')
    unless it also names South Asian / Indian: applicant is Asian (Indian) / South Asian."""
    tl,pl=t.lower().strip(),pref.lower().strip()
    if not tl or not pl: return False
    if "relocat" in pl and _NOMOVE.search(tl) and not _NOMOVE.search(pl): return False   # 2026-12-31: 'I am not local and not willing to relocate' holds the words 'willing to relocate'
    if pl in ("hybrid","remote") and re.match(r"no\b",tl): return False   # 2026-12-31: 'No, I can only work hybrid' is a refusal, not the answer 'Hybrid'
    if place_claim(tl): return False   # 2026-12-28: 'Yes, I live in or near Warsaw', 'Yes, I am based in Paris', 'I live locally to the studio'
    _sg=_ASIAN_SUB.search(tl)
    if _sg and "asian" in pl and _sg.group(1).lower() not in pl and not _OURS.search(tl): return False
    if tl!=pl and re.fullmatch(r"male|man",pl) and re.search(r"\btrans|\bcis|non-?binary|\bgender ?(?:queer|fluid|non)|two-?spirit|intersex|\b(?:bi|a)gender",tl) and not (tl.startswith(pl) and re.search(r"\binclu|\bcis",tl)): return False   # 2026-12-29: 'Man' never picks 'Trans man' / 'Transgender male' (New York library form without a plain 'Man')
    if re.match(r"he\b",pl) and re.search(r"\b(?:they|them|she|her|hers|ze|xe|ey)\b",tl): return False   # 'He / Him' never picks 'He / Him and They / Them'
    if tl==pl or re.match(re.escape(pl)+r"($|[\s,./:;()\-'])",tl): return True
    if strict: return False
    return len(pl)>=3 and re.search(r"(^|[^a-z0-9])"+re.escape(pl)+r"($|[^a-z0-9])",tl) is not None
def num_band(t,money=False):
    """(low, high) of an option that is a range of numbers: '3-5 years', '5 to 7', '10+', 'More than 10', 'Less than 1 year', 'None', '$180k - $220k', 'Over $300,000'; None when it is no range."""
    s=re.sub("[\u2010-\u2015\u2212]","-",(t or "").lower())
    if money and re.search(r"\b(hour|hourly|hr|month|monthly|week|weekly|day|daily)\b|/ ?h",s): return None
    if not money and re.match(r"\s*(none|no experience|zero|n/a|not applicable)\b",s): return (0,0)
    v=[]
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(k\b)?",s):
        x=float(m.group(1).replace(",","")); v.append(x*1000 if m.group(2) else x)
    if money: v=[x*1000 if x<1000 else x for x in v]
    if not v or len(v)>2: return None
    if len(v)==2: return (v[0],v[1]) if v[1]>=v[0] and re.search(r"-|\bto\b|\band\b|~",s) else None
    if re.search(r"\b(less|fewer|under|below|up to)\b|^\s*<",s): return (0,v[0] if "up to" in s else v[0]-0.01)
    if re.search(r"\+|\bor (more|above|over|higher|greater)\b|\b(more|greater|over|above|at least|minimum)\b|^\s*>|\band (above|up|over)\b",s): return (v[0],1e9)
    return (v[0],v[0]+(0 if money else 0.99))
def band_index(texts,token):
    """'__YEARS__6': the option whose range of years holds 6, the narrowest first, else the highest one below it; '__PAY__250000-325000': the range that shares most with it."""
    money=token.startswith("__PAY__"); B=[(i,b) for i,b in ((i,num_band(t,money)) for i,t in enumerate(texts) if t) if b]
    if not B: return None
    one=sum(1 for t in texts if t)<2   # a single box or the value already shown: only when it holds the number itself
    if money:
        lo,hi=(float(x) for x in token[7:].split("-"))
        shared=[(min(b[1],hi)-max(b[0],lo),-b[0],i) for i,b in B if min(b[1],hi)>=max(b[0],lo)]
        if shared: return max(shared)[2]
        low=[] if one else [(b[1],i) for i,b in B if b[1]<lo and b[1]>=180000]
        return max(low)[1] if low else None
    n=float(token[9:])+0.5
    inside=[(min(b[1],100)-b[0],i) for i,b in B if b[0]<=n<=b[1]]
    if inside: return min(inside)[1]
    low=[] if one else [(b[1],i) for i,b in B if 0<b[1]<n]
    return max(low)[1] if low else None
def best_index(texts,pref):
    """Index of the option best matching pref: an exact/leading match beats a whole-word one ('San Francisco Bay Area' over 'Other - willing to relocate to the San Francisco Bay Area')."""
    if pref.startswith(("__YEARS__","__PAY__")): return band_index(texts,pref)
    for i,t in enumerate(texts):   # an exact option first ('English' over 'English only / No additional languages')
        if t and t.lower().strip()==pref.lower().strip(): return i
    for strict in (True,False):
        for i,t in enumerate(texts):
            if t and _match(t,pref,strict): return i
    return None
def place_claim(t,_LIVE=re.compile(r"\b(?:i(?:['\u2019]m| am| have been)?|am|are|is) (?:currently |already |now )?(?:live|living|reside|residing|based|located)\b.{0,25}?\b(?:in|near|within|around|to)\b(.{2,60})",re.I),_HOME=re.compile(r"san francisco|bay area|\bsf\b|silicon valley|santa clara|san jose|palo alto|mountain view|sunnyvale|california|\bca\b|\busa?\b|\bu\.s\.?|united states|america|pacific|west coast|\bpst\b|remote|commut|one of (these|the)\b|\b(this|the) (area|city|location|region|office|country|state)\b",re.I)):
    """True for an option that says he lives or is based somewhere he is not (he lives in Santa Clara, California)."""
    s=(t or "").lower()
    if re.search(r"\b(live|living|based) locally\b",s) and not re.search(r"\b(not|don.?t|never)\b",s): return True
    if re.search(r"\b(require|need)\b.{0,20}\brelocation (support|assistance|package)",s) and not re.search(r"\b(not|don.?t|no)\b",s): return True
    m=_LIVE.search(s)
    return bool(m and not re.search(r"\b(not|don.?t|never|outside|elsewhere)\b",s[:m.end(0)]) and not _HOME.search(m.group(0)))
async def open_menu(control,inp):
    """Focus a react-select: click its input, or the control when the placeholder overlays the input (Wellfound)."""
    try: await inp.click(timeout=2000)
    except Exception:
        try: await control.click(timeout=3000)
        except Exception: await inp.focus()
HEAR_Q=re.compile(r"heard? about|learn about|find out about|how did you (first |initially )?(hear|learn|find)|(?<!open[- ])(?<!data )\bsource\b(?! (?:code|control|of (?:truth|funds|income)))|\breferred\b",re.I)   # \b: "preferred ..." questions are not source questions
HEAR_BAD=re.compile(r"recruit|employee|referr|refer(ral|red)|event|fair|conference|meetup|friend|colleague|agency|universit(?:y|ies)|college|school|alumni|campus|blog|podcast|hosted|inmail",re.I)   # LinkedIn IS the source (applicant, 2026-10-07); a LinkedIn recruiter / InMail is not
LOC_Q=re.compile(r"location|city|where .{0,20}(based|live|located|reside)|residence",re.I)
RACE_LBL=re.compile(r"\brace\b|\braces\b|racial|\bethn|\bethin",re.I)   # also misspelt labels ('State your Race/ Ethincity', Howden Oct 16)
CLEAR_LBL=re.compile(r"clearance|polygraph|\bsecret\b|\bts/sci\b",re.I)
def clearance_claim(t):
    """An option that claims a security clearance the applicant never held (Oct 16 Defense Unicorns: 'Not applicable. I already
    have a security clearance.' picked by an N/A follow-up preference)."""
    s=(t or "").lower()
    if re.search(r"\b(do not|don.?t|never|no longer|not currently)\b.{0,30}\b(have|hold|held|had)\b|^\s*no\b|never had|none\b|\bno (active|current|existing)\b|\beligible\b|\bclearable\b|\bwithout\b", s): return False
    return bool(re.search(r"already (have|hold)|currently (have|hold)|i (have|hold) (a|an|my) |^\s*yes,? ?(confidential|secret|top secret|ts)|^\s*(active|inactive|expired) clearance|\b(active|current) (secret|top secret|ts/sci|clearance)\b", s))
AUTH_LBL=re.compile(r"authori[sz]|sponsor|\bvisa\b|immigration|work permit|right to work|eligib\w* to work|citizenship|legally (able|eligible|permitted|allowed)",re.I)
def sponsor_claim(t):
    """An option that says the applicant needs (or may need) visa sponsorship or holds a temporary work status (H-1B, F-1 / OPT,
    TN, L-1 ...): never true, US citizen (Oct 19 Midi Health: 'Yes I have current authorization (H1, F1, OPT, TN, etc) but I may
    need sponsorship or visa transfer in the future'). Negated options ('No, I will not require sponsorship') stay usable."""
    s=(t or "").lower()
    if re.search(r"^\s*no\b|\b(do|does|will|would|shall)( not|n.?t)\b.{0,25}\b(need|require)|\bnever\b.{0,25}\b(need|require)|\bnot (need|require)|\bwithout\b|\bno (visa |employer |company |immigration )?sponsorship|\bnot (currently )?(on|hold\w*|hav\w*) (a |an |any )?(temporary|visa|h-?1)|\bnot required\b|\bnot applicable\b|^\s*n/?a\b", s): return False
    if re.search(r"\b(need|needs|needing|require|requires|requiring|may need|may require|would need|would require|with)\b.{0,30}\bsponsor|\bsponsorship (is )?(needed|required)\b", s): return True
    return bool(re.search(r"\b(h-?1b?|f-?1|opt(?![-\s]?(?:in|out)\b)|stem opt|cpt|tn|l-?1|e-?3|j-?1|o-?1|h-?4)\b", s)) and not re.search(r"citizen|green card|permanent", s)   # 2026-12-16 Visa: 'Opt-In' / 'Opt-Out' consent options are not the OPT work status
STATUS_LBL=re.compile(r"authori[sz]|sponsor|\bvisa\b|immigration|work permit|right to work|eligib\w* to work|citizen|legally (able|eligible|permitted|allowed)|u\.?s\.? person|permanent resident|export|work status",re.I)   # work-authorization / citizenship / export-control questions
def status_claim(t):
    """An option that says the applicant is NOT a U.S. citizen or cannot work here (permanent resident / green card holder,
    refugee / asylee, foreign national, visa or EAD holder, 'Non-U.S. citizen', 'not authorized to work'): never true (U.S.
    citizen, applicant 2026-12-18). Options that also say citizen ('U.S. Citizen or Permanent Resident'), negated options and
    No / N/A answers stay usable. ashby_fill/core.js statusClaim is the same test."""
    s=(t or "").lower()
    if re.search(r"\bnon[- ]?(u\.?\s?s\.?[- ]?|us[- ]|united states |american )?citizen|\bnot (a |an )?(u\.?\s?s\.?|us|united states|american) (citizen|person|national)\b|\bforeign (national|citizen|person)\b|\bnot (legally |currently |yet )?(authori[sz]ed|eligible|permitted) to work\b|\b(un|not )able to (legally |lawfully )?work\b",s): return True
    if re.search(r"^\s*(no|n/?a|na|none)\b|\bnot applicable\b|\bcitizen|\b(not|never|don'?t|do not|does not|without)\b",s): return False
    return bool(re.search(r"\bgreen card|\bpermanent resident|\blawful permanent|\b(refugee|asylee|asylum)\b|\bvisa holder|\b(on|hold\w*|have|with) (a |an )?(valid )?(work |employment |temporary |student |dependent )?visas?\b|\bwork visa\b|\btemporary\b|\bead\b|employment authori[sz]ation (card|document)|\b(tps|daca)\b",s))
def race_bad(t):
    """A race/ethnicity option the applicant (Asian, not Hispanic or Latino) must never pick: another race, 'Two or more',
    'Other' or 'Hispanic or Latino'. Asian options and negated / decline options stay usable. (Oct 16 Howden: a 'State ...'
    rule's fallback 'Other' picked 'Native Hawaiian or Other Pacific Islander'.)"""
    s=re.sub(r"\(\s*not\s+(hispanic|latin[aoxe]?)[^)]*\)|,?\s*\bnot\s+(hispanic|latin[aoxe]?)(\s+or\s+(latin[aoxe]?|hispanic))?\b|\(united states( of america)?\)","",t or "",flags=re.I).lower()   # 'Asian (Not Hispanic or Latino)' / 'Asian, not Hispanic or Latino' (Workday Inc.) name a race
    if re.search(r"\basian\b",s): return False
    if re.search(r"\bnot\b|^\s*no\b|decline|wish|prefer|choose|rather|n/a|undisclosed|self.?identify",s): return False
    return bool(re.search(r"american indian|alaska|\bblack\b|african|hawaiian|pacific islander|\bwhite\b|caucasian|two or more|multi.?racial|\bmixed\b|middle eastern|north african|hispanic|latin[aoxe]|\bother\b",s))
DEG_LBL=re.compile(r"\bdegree\b|\beducation\b|highest level",re.I)
DEG_BAD=re.compile(r"in[- ]?progress|pursuing|incomplete|not (yet )?(complete|completed|finished)|currently enrolled|\bexpected\b|some college|no degree|unfinished|\battending\b",re.I)   # 2026-12-19 Raymond James: 'Bachelor's - In Progress' was picked (the applicant's B.E. was completed in 1995)
COMMUTE_CLAIM=re.compile(r"\b(live|living|reside|residing|located|based)\b.{0,40}\b(commut\w*|nearby|near|local|close to|within \d+ ?(mi|miles|km|minutes))\b|\bcommutable distance\b|\blocal (candidate|resident)\b|\b(?:i am|i['\u2019]m|am|already|currently) (?:already |currently |a )?local\b|^\W*(?:yes\W+)?local\b",re.I)
BAY_LBL=re.compile(r"bay area|san francisco|\bsf\b|santa clara|san jos[e\u00e9]|sunnyvale|mountain view|palo alto|menlo park|redwood (city|shores)|san mateo|cupertino|milpitas|fremont|oakland|foster city|burlingame|campbell|los gatos|emeryville|berkeley|hayward|pleasanton|san carlos|belmont|san bruno|brisbane",re.I)   # the applicant lives in the South Bay
RELOC_CLAIM=re.compile(r"\b(willing|open|able|plan(ning)?|happy|ready|prepared)\b.{0,20}\breloca\w*|\b(?:will|would|can) relocate\b|\brelocating\b",re.I)
NY_LBL=re.compile(r"new york|\bnyc\b|manhattan|brooklyn",re.I)
CLAIM_NEG=re.compile(r"^\s*no\b|\bnot\b|\bunable\b|\bcannot\b|\bcan'?t\b|\bdon'?t\b|\bwould not\b|\bwon'?t\b",re.I)   # a negated option ('No, I do not live nearby') is never a claim
JOB_IN_BAY=False; JOB_IN_NY=False   # set per job (set_place): the role's office is in the Bay Area, so 'I live within commuting distance' is true; in New York, so 'I would relocate' is
OUT_US=re.compile(r"\b(?:outside(?: of)?|not (?:currently )?(?:in|within|inside|based|living|located|residing|a resident)|beyond)\b[^,;:]{0,25}(?<!\w)(?:u\.?s\.?(?:a\.?)?(?!\w)|united states|north america|america\b|california|bay area|san francisco|santa clara|the country)|(?<!\w)non[- ]?(?:u\.?s\.?(?:a\.?)?(?!\w)|united states|american)",re.I)   # an option that places the applicant outside the United States, California or the Bay Area: never true today
OUT_Q=re.compile(r"^(?!.*\b(?:degree|schools?|universit\w*|college|educat\w*|stud(?:y|ied)|graduat\w*|born|birth|worked|ever)\b)(?=.*(?:location|\bcity\b|\bcountry\b|\bstate\b|\bregion\b|\bwhere\b|\b(?:based|live|living|located|locat\w+|resid\w+)\b))",re.I)   # ... for a question about where the applicant is now (the degree is from outside the United States)
NOW_Q=re.compile(r"^(?!.*\b(?:prefer\w*|interest\w*|appl(?:y|ying|ied)|would|willing|relocat\w*|open to|want|like to|desired|offices?|hubs?|closest|nearest|degree|schools?|universit\w*|college|educat\w*|stud(?:y|ied)|graduat\w*|born|birth|worked|ever)\b)(?=.*(?:\bcurrent(?:ly)?\b.{0,25}\b(?:location|locat\w+|city|state|country|region|area|resid\w+|based|live|living)\b|\b(?:where|which|what)\b.{0,40}\b(?:you|your)\b.{0,25}\b(?:live|living|based|located|resid\w+|location)\b|\b(?:country|state|city|place|region) of residence\b|^\W*(?:your |home |candidate |current )?(?:location|country|state|region|city)\W*$))",re.I)   # where the applicant is now
AWAY=re.compile(_NYP+r"|"+_OTHERP+r"|\b(?:alabama|alaska|arizona|arkansas|connecticut|delaware|hawaii|idaho|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new mexico|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|utah|vermont|west virginia|wisconsin|wyoming|east(?:ern)?|mid-?west(?:ern)?|north-?east(?:ern)?|south-?east(?:ern)?|central|mountain|mid-?atlantic|new england)\b",re.I)   # another state, city, region or country ...
HERE=re.compile(_BAYP+r"|\bcalifornia\b|\bca\b|\bwest(?:ern)?(?: coast)?\b|\bpacific\b|\bremote\b|\banywhere\b|\bother\b|\banother\b|\belsewhere\b|\bre?locat\w*\b.{0,20}\bto\b|\bwilling\b|\bopen to\b|\bmov(?:e|ing)\b",re.I)   # ... unless the option also names home, or is about moving
def mask_hear(texts,label):
    """'How did you hear about us?': never pick an option that claims a referral, an event, a recruiter or LinkedIn.
    Location questions: never a 'Santa Clara' outside the US (Santa Clara, Villa Clara, Cuba)."""
    yb=[(t,b) for t,b in ((t,num_band(t)) for t in texts if t and re.match(r"\s*yes\b.*\d",t,re.I)) if b]   # 2026-12-31: 'Yes, 5+ years' / 'Yes, 1-4 years' / 'No': only the band that holds the years on file, none when they are not
    n=years_known(label) if len(yb)>1 and any(re.search(r"\b(?:years?|yrs?)\b",t,re.I) for t,b in yb) else -1
    wrong={t for t,b in yb if n is None or not b[0]<=n+0.5<=b[1]} if n!=-1 else ()
    out=[]
    for t in texts:
        if t in wrong: t=""
        if t and re.search(_ARB,t,re.I) and not CLAIM_NEG.search(t): t=""   # 2027-01-01: 'I agree to the arbitration agreement' in a list of boxes
        if t and HEAR_Q.search(label or "") and HEAR_BAD.search(t): t=""
        elif t and LOC_Q.search(label or "") and re.search(r"santa clara",t,re.I) and not re.search(r"california|\bca\b|united states|\busa?\b",t,re.I): t=""
        elif t and AWAY.search(t) and NOW_Q.search(label or "") and not HERE.search(t) and not CLAIM_NEG.search(t): t=""   # 2026-12-31: 'US - Texas' begins with 'US' and stood before 'US - Other'
        elif t and OUT_US.search(t) and OUT_Q.search(label or ""): t=""   # 2026-12-31: 'Outside the United States' holds the words 'United States' and was picked when it stood first
        elif t and RACE_LBL.search(label or "") and race_bad(t): t=""
        elif t and CLEAR_LBL.search(label or "") and clearance_claim(t): t=""
        elif t and AUTH_LBL.search(label or "") and sponsor_claim(t): t=""
        elif t and STATUS_LBL.search(label or "") and status_claim(t): t=""   # 2026-12-18: never 'Permanent Resident', 'Non-U.S. citizen', 'Visa holder' ... (U.S. citizen)
        elif t and DEG_LBL.search(label or "") and DEG_BAD.search(t): t=""   # 2026-12-19: never an in-progress / incomplete degree (the applicant's bachelor's is complete)
        elif t and COMMUTE_CLAIM.search(t) and not CLAIM_NEG.search(t) and not BAY_LBL.search(label or "") and not BAY_LBL.search(t) and (not JOB_IN_BAY or NY_LBL.search(label or "") or re.search(_OTHERP,(label or "").lower())): t=""   # 2026-12-19 Raymond James (St. Petersburg FL): never claim to live within commuting distance of an office outside the Bay Area
        elif t and RELOC_CLAIM.search(t) and not CLAIM_NEG.search(t) and not NY_LBL.search(label or "") and not NY_LBL.search(t) and not BAY_LBL.search(label or "") and re.search(_OTHERP,((label or "")+" "+t).lower()): t=""   # the applicant would relocate to New York City only (never claim it for another place)
        out.append(t)
    return out
PREF_ALIASES={"united states":["United States of America","USA","U.S.","US"],"united states of america":["United States","USA","US"],"united kingdom":["UK","Great Britain"]}   # fallback only: menus that abbreviate the answer
async def choose_react_select(page,control,options_pref,label):
    """react-select: type the preferred answer into the inner input, pick the visible matching option (or Enter), verify."""
    if options_pref==["__ASK__"]: return None
    inp=control.locator('input[role="combobox"], input.select__input, input').first
    has_inp=bool(await inp.count())
    if not has_inp:
        try:   # the control may itself be the typeahead input (Ashby's location autocomplete)
            if (await control.evaluate("el=>el.tagName"))=="INPUT": inp=control; has_inp=True
            else: inp=control   # button[aria-haspopup="listbox"]: keys go to the control itself
        except Exception: inp=control
    async def current():
        try:
            if (await control.evaluate("el=>el.tagName"))=="INPUT": return (await control.input_value()).strip()
            return (await control.inner_text()).strip()
        except Exception: return ""
    # Years-of-experience menus ("<1, 1 .. 9, >9", "5+", "10+ years"): the right answer is the highest band
    # the menu offers, which no fixed preference list can know in advance. Read the menu and put it first.
    _tok=str(options_pref[0]).startswith(("__YEARS__","__PAY__")) if options_pref else False   # 2026-12-28: a number is matched to its band, never typed and never replaced by the highest band
    if has_inp and not _tok and re.search(r"years? of (professional |relevant |software |industry |work |engineering )?experience|how many years|years in the (software )?industry",label or "",re.I) and not NO_EXP_DOMAIN.search(label or ""):
        try:
            await inp.scroll_into_view_if_needed(timeout=3000); await open_menu(control,inp); await page.wait_for_timeout(700)
            _o,_t=await visible_options(page)
            def _yv(t):
                m=re.search(r"(\d+(?:\.\d+)?)",t or "")
                if not m: return None
                v=float(m.group(1))
                if re.search(r"^\s*(>|more than|over|above)|\+\s*$|\+ ?(years?|yrs?)|or more",t,re.I): v+=0.5
                if re.search(r"^\s*(<|less than|under|fewer than)",t,re.I): v-=0.5
                return v
            _s=[(_yv(t),t) for t in _t if t and _yv(t) is not None]
            if _s:
                _best=max(_s)[1]; options_pref=[_best]+[p for p in options_pref if p!=_best]
            await dismiss_menu(page,inp)
        except Exception: pass
    try:
        _typed=options_pref[:4]+[p for p in options_pref[4:] if p=="United States" and LOC_Q.search(label or "")]   # 2026-12-31: a country list under "Where are you currently located?"
        for pref in (_typed if has_inp and not _tok else []):   # type-to-filter needs a real inner input
            await inp.scroll_into_view_if_needed(timeout=3000); await open_menu(control,inp)
            await inp.press("Control+A"); await inp.press("Backspace"); await page.wait_for_timeout(200)
            await inp.type(pref[:30],delay=25); await page.wait_for_timeout(900)
            opts,texts=await visible_options(page)
            for _ in range(14):   # async search menus (e.g. the school list) can take a few seconds; "No options" may be stale from the previous search
                if texts and not all(re.search(r"^(loading|searching|no options|no results)",t or "",re.I) for t in texts): break
                await page.wait_for_timeout(500); opts,texts=await visible_options(page)
            texts=mask_hear(texts,label)
            hit=best_index(texts,pref)
            _ex=next((i for p2 in options_pref for i,t in enumerate(texts) if t and p2 and t.lower().strip()==p2.lower().strip()),None)   # 2026-11-18 Aura: an exact option for ANY preference beats a leading match ('United States of America' over 'United States Minor Outlying Islands')
            if _ex is not None: hit=_ex
            if hit is None and texts:
                # no textual match: maybe options are unfiltered (async search); pick none
                pass
            if hit is None:   # never press Enter here: with no menu match it submits the whole form
                await inp.press("Control+A"); await inp.press("Backspace"); await dismiss_menu(page,inp); continue
            await opts.nth(hit).click(timeout=3000)
            await page.wait_for_timeout(500)
            cur=await current()
            if cur and cur.lower()!="select..." and (pref.lower()[:6] in cur.lower() or (hit is not None)): return cur[:80]
            # not selected: clear and try next preference
            await inp.press("Control+A"); await inp.press("Backspace"); await dismiss_menu(page,inp)
        # fallback: open the whole menu and scan every option against every preference (handles long option texts)
        await open_menu(control,inp); await page.wait_for_timeout(700)
        opts,texts=await visible_options(page)
        if not texts:
            await inp.press("ArrowDown"); await page.wait_for_timeout(700); opts,texts=await visible_options(page)
        LAST_OPTIONS[label[:160]]=[t for t in texts if t][:25]; texts=mask_hear(texts,label)
        _exact=[p2 for p2 in options_pref if p2 and any(t and t.lower().strip()==p2.lower().strip() for t in texts)]   # 2026-11-18: exact options first, across all preferences
        for pref in _exact+[p2 for p2 in options_pref if p2 not in _exact]:
            i=best_index(texts,pref)
            if i is not None:
                await opts.nth(i).click(timeout=3000); await page.wait_for_timeout(500)
                cur=await current()
                if cur and cur.lower()!="select...": return cur[:80]
        real=[i for i,t in enumerate(texts) if t and not re.search(r"^no options",t,re.I)]
        if len(real)==1:   # a single-option dropdown ("I agree", "Confirmed", ...) is an acknowledgment: take it
            await opts.nth(real[0]).click(timeout=3000); await page.wait_for_timeout(500)
            cur=await current()
            if cur and cur.lower()!="select...": return cur[:80]
        # still unmatched: retry with abbreviation aliases (Stripe's country list says "US", not "United States"),
        # then drive menus the scan couldn't see whole: ARIA typeahead for button listboxes, scroll+rescan for virtualized ones.
        prefs2=options_pref+[a for p in options_pref for a in PREF_ALIASES.get((p or "").lower().strip(),[]) if a.lower() not in [x.lower() for x in options_pref]]
        async def try_visible(opts,texts):
            texts=mask_hear(texts,label)
            for pref in prefs2:
                i=best_index(texts,pref)
                if i is not None:
                    await opts.nth(i).click(timeout=3000); await page.wait_for_timeout(500)
                    cur=await current()
                    if cur and cur.lower()!="select...": return cur[:80]
            return None
        got=await try_visible(opts,texts)   # alias pass over the menu already open
        if got: return got
        if not has_inp:
            try:   # typeahead: a focused button listbox jumps to the typed prefix (a real input would filter instead, maybe to nothing)
                for ch in ("" if _tok else re.sub(r"[^a-z]","",prefs2[0].lower())[:6]): await page.keyboard.press(ch)
                await page.wait_for_timeout(400)
                got=await try_visible(*await visible_options(page))
                if got: return got
            except Exception: pass
        seen=set(LAST_OPTIONS.get(label[:160]) or []); stall=0
        for _ in range(30):   # virtualized/paginated menus render options only as the list scrolls
            moved=await page.evaluate('()=>{const vis=e=>e&&e.getClientRects().length;const scr=e=>e&&e.scrollHeight>e.clientHeight+4;const cands=[];for(const lb of [...document.querySelectorAll(\'[role="listbox"],[class*="select__menu-list"]\')].filter(vis).reverse()){cands.push(lb);let p=lb.parentElement;for(let i=0;i<3&&p;i++){cands.push(p);p=p.parentElement}cands.push(...lb.querySelectorAll("*"))}const o=[...document.querySelectorAll(\'[role="option"],[class*="select__option"]\')].find(vis);if(o){let p=o.parentElement;while(p&&p!==document.body){cands.push(p);p=p.parentElement}}const el=cands.find(scr);if(!el)return false;const b=el.scrollTop;el.scrollTop+=el.clientHeight*0.8;el.dispatchEvent(new Event("scroll",{bubbles:true}));return el.scrollTop>b}')
            await page.wait_for_timeout(300)
            opts,texts=await visible_options(page)
            new=[t for t in texts if t and t not in seen]
            if new: seen.update(new); LAST_OPTIONS[label[:160]]=(LAST_OPTIONS.get(label[:160]) or [])+new
            got=await try_visible(opts,texts)
            if got: return got
            stall=0 if (moved or new) else stall+1
            if stall>=3: break
        await dismiss_menu(page,inp)
    except Exception:
        try: await dismiss_menu(page,inp)
        except Exception: pass
    return None
def fetch_email_code(max_wait=150):
    """Return the latest 8-character verification code from the inbox configured in wf_creds.json {"imap":{"host","user","password"}}
    (Gmail: imap.gmail.com + an app password). Falls back to a terminal prompt when running interactively."""
    creds_path=os.path.join(JOBS_DIR,"wf_creds.json")
    cfg=(json.load(open(creds_path)).get("imap") if os.path.exists(creds_path) else None)
    if cfg:
        import imaplib, email, datetime
        deadline=time.time()+max_wait
        while time.time()<deadline:
            try:
                M=imaplib.IMAP4_SSL(cfg.get("host","imap.gmail.com")); M.login(cfg["user"],cfg["password"]); M.select("INBOX")
                since=(datetime.datetime.utcnow()-datetime.timedelta(days=1)).strftime("%d-%b-%Y")
                typ,data=M.search(None,f'(SINCE {since})'); ids=data[0].split()[-15:]
                best=None
                for i in reversed(ids):
                    typ,msg=M.fetch(i,"(RFC822)"); m=email.message_from_bytes(msg[0][1])
                    subj=str(m.get("Subject","")); body=""
                    for part in (m.walk() if m.is_multipart() else [m]):
                        if part.get_content_type() in ("text/plain","text/html"):
                            try: body+=part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8","ignore")
                            except Exception: pass
                    txt=re.sub(r"<[^>]+>"," ",subj+" "+body)
                    if re.search(r"verification code|security code|confirm you.re a human|application code",txt,re.I):
                        d=email.utils.parsedate_to_datetime(m.get("Date")) if m.get("Date") else None
                        if d and (datetime.datetime.now(d.tzinfo)-d).total_seconds()>900: continue   # older than 15 min
                        c=re.search(r"\b([A-Z0-9]{8})\b",txt)
                        if c: best=c.group(1); break
                M.logout()
                if best: return best
            except Exception as e: print("imap:",str(e)[:120])
            time.sleep(10)
        return None
    if sys.stdin.isatty():
        try: return input("Enter the 8-character verification code emailed to you (blank to skip): ").strip() or None
        except Exception: return None
    return None
BROWSER=None; OUTLOOK={"page":None}
def outlook_cfg():
    p=os.path.join(JOBS_DIR,"wf_creds.json")
    if not os.path.exists(p): return None
    c=json.load(open(p)).get("outlook")
    return c if c and c.get("email") and c.get("password") else None
CODE_RE=re.compile(r"\b([A-Z0-9]{8})\b")
def _codes_in(text):
    out=[]
    for m in re.finditer(r"code[^A-Za-z0-9]{0,120}([A-Za-z0-9]{8})\b",text,re.I|re.S): out.append(m.group(1))
    for m in CODE_RE.finditer(text): out.append(m.group(1))
    return [c for c in out if re.search(r"\d",c)] or out
async def outlook_page():
    """Open (once) a logged-in Outlook.com tab in its own browser context; reuse it for every code lookup."""
    if OUTLOOK["page"] and not OUTLOOK["page"].is_closed(): return OUTLOOK["page"]
    cfg=outlook_cfg()
    if not cfg or BROWSER is None: return None
    state=os.path.join(JOBS_DIR,"outlook_state.json")
    ctx=await BROWSER.new_context(user_agent=UA,viewport={"width":1280,"height":900},storage_state=state if os.path.exists(state) else None)
    ctx.set_default_timeout(8000); page=await ctx.new_page()
    await page.goto("https://outlook.live.com/mail/0/",wait_until="domcontentloaded",timeout=60000); await page.wait_for_timeout(5000)
    for _ in range(6):
        if "outlook.live.com/mail" in page.url and await page.locator('[role="main"], #app, [aria-label="Search"]').count(): break
        try:
            e=page.locator('input[name="loginfmt"], input[type="email"]').first
            if await e.count() and await e.is_visible(): await e.fill(cfg["email"]); await page.locator('#idSIButton9, button[type="submit"]').first.click(timeout=4000); await page.wait_for_timeout(3000)
            for sel in ['button:has-text("Use your password")','a:has-text("Use your password")','a:has-text("Other ways to sign in")']:
                el=page.locator(sel).first
                if await el.count() and await el.is_visible(): await el.click(timeout=3000); await page.wait_for_timeout(2000)
            pw=page.locator('input[name="passwd"], input[type="password"]').first
            if await pw.count() and await pw.is_visible(): await pw.fill(cfg["password"]); await page.locator('#idSIButton9, button[type="submit"]').first.click(timeout=4000); await page.wait_for_timeout(5000)
            for sel in ['#idSIButton9','button:has-text("Yes")','button:has-text("Skip for now")','a:has-text("Skip for now")','button:has-text("Not now")','#iCancel','button:has-text("Cancel")','#iNext','button:has-text("Maybe later")']:
                el=page.locator(sel).first
                if await el.count() and await el.is_visible(): await el.click(timeout=3000); await page.wait_for_timeout(3000)
        except Exception: pass
        await page.wait_for_timeout(2000)
    if "outlook.live.com/mail" not in page.url:
        print("outlook: login did not complete (2-step verification or a sign-in challenge?); falling back to manual code entry")
        await page.screenshot(path=f"{OUT}/outlook_login_problem.png"); return None
    try: await ctx.storage_state(path=state)
    except Exception: pass
    OUTLOOK["page"]=page; return page
async def outlook_codes(page,query="verification code"):
    """Codes found in the newest few messages matching the search, newest first."""
    found=[]
    try:
        sb=page.locator('input[aria-label="Search"], #topSearchInput, input[placeholder*="Search"]').first
        await sb.click(timeout=5000); await sb.fill(""); await sb.type(query,delay=20); await sb.press("Enter"); await page.wait_for_timeout(4500)
        items=page.locator('[role="listbox"] [role="option"], div[data-convid]'); n=await items.count()
        for i in range(min(n,4)):
            try:
                await items.nth(i).click(timeout=4000); await page.wait_for_timeout(2500)
                body=await page.evaluate("()=>{const r=document.querySelector('[aria-label=\"Message body\"], #UniqueMessageBody, [role=\"document\"], .allowTextSelection'); return (r? r.innerText : document.body.innerText).slice(0,6000)}")
                found+=_codes_in(body)
            except Exception: pass
    except Exception as e: print("outlook search:",str(e)[:100])
    return found
async def code_from_file(report,max_wait=None):
    """Hand-off for whoever can read the mailbox (the applicant, or Claude with the Gmail connector): write
    out/<tag>_code_request.json, then poll out/<tag>_code.txt for the 8-character code."""
    tag=report["tag"]; req=f"{OUT}/{tag}_code_request.json"; ans=f"{OUT}/{tag}_code.txt"
    if os.path.exists(ans): os.remove(ans)
    # the answers on the form go with the request, so they can be reviewed before the code is handed over
    json.dump({"tag":tag,"email":P["email"],"url":report.get("url"),"ts":time.time(),"filled":report.get("filled"),"chosen":report.get("chosen")},open(req,"w"),indent=1)
    print(f"CODE REQUEST {tag}",flush=True)
    deadline=time.time()+(max_wait or CODE_WAIT)
    while time.time()<deadline:
        if os.path.exists(ans):
            c=re.sub(r"[^A-Za-z0-9]","",open(ans).read())   # Greenhouse codes are mixed-case: keep them exactly as sent
            if len(c)>=6: report["code_source"]="file"; return c
        await asyncio.sleep(3)
    return None
async def enter_email_code(page,report,baseline=()):
    boxes=page.locator('input[autocomplete="one-time-code"], input[name*="security_code"], input[id*="security_code"], input[name*="verification"], [class*="security-code"] input, [class*="securityCode"] input, [class*="otp"] input')
    n=await boxes.count()
    if not n:   # Greenhouse job-boards: eight single-character boxes right after the "Security code" label
        boxes=page.locator('input[maxlength="1"]:visible'); n=await boxes.count()
    if not n:
        boxes=page.locator('xpath=//*[contains(normalize-space(text()),"ecurity code")]/following::input[not(@type="hidden") and not(@type="file") and not(@type="checkbox")][position()<=8]'); n=await boxes.count()
    if not n:
        try: report["security_code_html"]=await page.evaluate("()=>{const e=[...document.querySelectorAll('label,div,span,p,legend')].find(x=>/security code/i.test(x.innerText||'')&&x.innerText.length<60); return e? (e.parentElement||e).outerHTML.slice(0,1500):''}")
        except Exception: pass
        return False
    code=None; report["code_required"]=True
    op=await outlook_page()
    if op:
        deadline=time.time()+180
        while time.time()<deadline and not code:
            for c in await outlook_codes(op):
                if c not in baseline: code=c; break
            if not code: await asyncio.sleep(12)
        report["code_source"]="outlook"
    if not code: code=await asyncio.get_event_loop().run_in_executor(None,fetch_email_code)
    if not code: code=await code_from_file(report)
    if not code: report.setdefault("errors",[]).append("email verification code required (configure imap in wf_creds.json, run interactively, or write it to out/<tag>_code.txt)"); return False
    try:
        if n>=8:
            for i,ch in enumerate(code[:n]): await boxes.nth(i).fill(ch)
        else: await boxes.first.fill(code)
        report["code_entered"]=True; return True
    except Exception as e: report.setdefault("errors",[]).append(f"code entry failed: {e}"); return False
GENERIC_TOKENS={"the","ai","san","new","open","one","first","next","big","blue","red","green","smart","data","cloud","tech","labs","lab","inc","co","company","team","global","digital","alpha","beta","meta","x","a","an","of","and",
 "wf","wf2","wd","dgh","dice2","gh","li","yc","batch","capital","united","general","national","american","pacific","north","south","west","east","city","health","bank","home","true","clear"}   # batch/stream prefixes in tags are never company names; common first words (capital_one / capital_group, general_motors / general_legal) key on their first two words only
LANE_PREFIXES={"wd","wf","wf2","bz","pp","bh","jz","jv","dgh","dice2","gh","li","yc","batch","orc","vl","nyc","nycai","jsf","wdats","emm","sw","dry","dryrun"}   # sweep-lane labels that lead some tags; the company slug follows
def company_keys(tag,company=None):
    toks=[t for t in (tag or "").split("_") if t]
    while len(toks)>2 and toks[0] in LANE_PREFIXES: toks=toks[1:]   # 2026-10-20: nyc_syllo_... matched nyc_criminal_justice_agency_... (cap check and "applied before?" answers); wd_jsf_lineage_... keys on lineage
    ks=set()
    if company: ks.add(re.sub(r"[^a-z0-9]","",str(company).lower()))
    if toks and len(toks[0])>=2 and toks[0] not in GENERIC_TOKENS and not toks[0].isdigit() and toks[0]!="dice": ks.add(toks[0])   # short board slugs count too (x9, okta, step)
    if len(toks)>1: ks.add(toks[0]+toks[1])
    ks={BOARD_ALIAS.get(k,k) for k in ks}
    return {k for k in ks if len(k)>=2 and k not in GENERIC_TOKENS}
# companies the applicant never wants to apply to (checked against tag, company, title and URL of every job)
NEVER_APPLY=re.compile(r"alpaca|(^|[^a-z])anthropic|(^|[^a-z])cohere([^a-z]|$)(?!\s*health)|(^|[^a-z])gimlet([^a-z]|$)|gimletlabs|(^|[^a-z])artefact|(^|[^a-z])xero([^a-z]|$)|(^|[^a-z])theta([^a-z]|$)|yahoo|ouryahoo|tiktok|bytedance|(^|[^a-z])space[ _-]?x([^a-z]|$)|(^|[^a-z])space[ _-]?x[ _-]?si([^a-z]|$)|(^|[^a-z])cursor([^a-z]|$)|anysphere|palo[ _-]?alto[ _-]?networks|paloaltonetworks|bear[ _-]?robotics|(^|[^a-z])suki([^a-z]|$)|striveworks|american[ _-]?express|americanexpress|(^|[^a-z])amex([^a-z]|$)|(^|[^a-z])aexp|bitcot|employvision|fanatics|\bfaire\b|cohesity|ava[ _-]?labs|avalabs|\bankr\b|bloomberg|early[ _-]?warning|earlywarning|zelle|altruist|geico|alpaca|(^|[^a-z])apaca([^a-z]|$)|morgan[ _-]?stanley|ms\.wd5\.myworkdayjobs|(^|[^a-z0-9])x9_|tapestry|epic[ _-]?semi\w*|global[ _-]?settlement|globalsettlement|tata[ _-]?consult\w*|(^|[^a-z])tcs([^a-z]|$)|cloudflare|roblox|waymo|snorkel|real[ _-]?chemistry|(^|[^a-z])earnin([^a-z]|$)|coinbase|semgrep|\bclera\b|airwallex|nubank|(^|[^a-z0-9])d[ _.-]?matrix([^a-z]|$)|openrouter|gimlet[ _-]?labs|(^|[^a-z])gimlet([^a-z]|$)|crusoe|\bhims\b|hims?[ _-]?(&|and)[ _-]?hers|true[ _-]?talent|perplexity|hippocratic|paypal|pay[ _-]?pal|venmo|\bzoox\b|humana|united[ _-]?health\w*|unitedhealth\w*|uhg\.wd|optum|super ?micro|(^|[^a-z])interface[ _.-]?ai([^a-z]|$)",re.I)   # NVIDIA, Anthropic, OpenAI, xAI and Meta REMOVED: applicant 2026-11-22 ~1 AM PST ("You can apply to as much Nvida as possible, Nvidia, Anthropic, Open AI, AI Frontier model companies have no limits"; no per-company cap for them either, see SC gates.NO_LIMIT); # interface.ai: applicant 2026-11-12 ("Ignore interface.ai directly"); Gimlet Labs, Crusoe: applicant 2026-10-28 ("Eliminate Gimlet Labs since I know them", "Eliminate Crusoe as they require strictly onsite 5 days a week"); d-Matrix, Nubank: applicant 2026-10-21 ("TAKE OUT d-matrix, nubank since they are applied again and again"); zoox: applicant, 2026-10-07 ("eliminate zoox"); humana, UnitedHealthcare/UnitedHealth Group incl. Optum: applicant, 2026-10-09 ("never apply"); American Express, Yahoo: applicant 2026-10-16 ("Do not apply to AMEX", "Do not apply to Yahoo or bloomberg"); Stripe allowed again 2026-10-16 ("Stripe is fine"); Xero: applicant standing rule (was missing from this list); Theta: applicant 2026-10-29 ("Do not apply to Theta as it is already applied"; Thera is a different company); Meta: the company name alone ('Meta', as LinkedIn shows it) now matches too, not only 'Meta Platforms' (2026-10-30); Artefact: data / AI consulting firm (consulting is out; it reposts the same roles under new Greenhouse ids every hour, 2026-11-23); applicant 2026-11-23: stop applying to Anthropic (its per-candidate limit email), held forms stay paused; applicant 2026-11-23 ~1:10 PM PT: remove Cohere (its one-click run stopped there); applicant 2026-11-25 ~1:15 PM PT: "DO NOT APPLY TO GLOBAL SETTLEMENT MIAMI or MORGAN STANLEY or APACA" (all three were already listed; "apaca" added as written)   # applicant 2026-12-17 ~5:35 PM PT: "Allow Cohere Health" (the never-apply entry is Cohere, the AI lab; Cohere Health is a different company)
NO_BOT_CO=re.compile(r"(^|[^a-z])stack[ _-]?av([^a-z]|$)|stackav", re.I)   # 2026-12-04: employers that reject bot-submitted applications: Stack AV ("detected LLM assistance ... require candidates to personally apply", 2026-11-18 and again 2026-12-04). The applicant may still apply by hand.
JUNIOR_LEVEL=re.compile(r"(?<![A-Za-z0-9&'/.])(?:I|II|III|IV)(?![A-Za-z0-9&'/.+])|(?i:\blevel\s*(?:[1-4]|iv|i{1,3})\b)|(?:^|[\s(\[,/–-])(?:L|IC|E|P|T|SDE|SWE|SE|MTS)[ -]?[1-4](?=\s*(?:[)\],/–-]|$))|(?i:\b(?:engineer|developer|scientist|analyst|architect|programmer|sde|swe)\s*[–-]?\s*[1-4]\b(?!\s*(?:\+|years?|yrs)))")   # applicant 2026-10-16: "Do not apply to Senior Data Engineer II ... Apply to Level 5 and above ... If it is explicitly mention like I, II, III, IV do not apply" (matched on the TITLE only)
MIN_LEVEL_BELOW=re.compile(r"^(?!(?=.*\b(?:ai|a\.i\.|artificial intelligence|genai|gen ai|generative ai|llms?|ml|machine learning|agentic|ai/ml|ml/ai|mlops|llmops|inference|forward[- ]deploy(?:ed|ment))\b)(?=.*\b(?:engineer\w*|architect\w*|developer|solutions?)\b)(?!.*\b(?:trainer|tutor\w*|annotat\w*|rater|evaluator|label\w*|writer|content|sales|account|recruit\w*|marketing|support|intern(?:s|ships?)?|junior|jr|associate|entry|new grad|graduate|apprentice)\b)(?!.*\bmembers? of (?:the )?technical staff\b))(?:(?!.*\b(?:senior|sr|staff|principal|distinguished|fellow|founding|architect\w*|lead|leader|head|director|dir|manager|mgr|vp|svp|evp|vice president|chief|cto|cio|ciso|president)\b)|(?=.*\bmembers? of (?:the )?technical staff\b)(?!.*\b(?:senior|sr|principal|founding|lead|head|director|manager|architect\w*)\b)|(?=.*\b(?:sr\.?|senior) associate\b(?!\W{1,3}(?:director|principal|vice president|vp|partner|general counsel|manager)\b)))", re.I|re.S)   # applicant 2026-10-17: "apply min staff software engineer / Architect ... VP, Eng Leader, Eng Manager, director, Senior director" (no plain Senior / mid / founding / MTS titles); applicant 2026-10-19 10 PM PT: "AI solution architect, AI Architect, VP AI, AI Engineer, AI Solution Engineer, Principal AI Engineer. All different flavors of AI ... find them and apply": AI / ML / LLM / GenAI / agentic engineer, solutions and architect titles pass at any non-junior level (not trainer / annotator / writer gigs or MTS titles); applicant 2026-10-19 10:40 PM PT: "Also include Senior Staff and Distinguished Engineer roles, Founding Engineer AI, Founding Engineer" (founding titles pass, incl. Founding Member of Technical Staff); inference and forward-deployed engineer titles count as AI flavors (Oct 20, AI inference company list); applicant 2026-10-22 ~9:50 PM PT: "Yes include plain Senior roles too" (Senior / Sr. titles pass, incl. Senior Member of Technical Staff; plain MTS and junior I-IV levels stay out)   # 2026-10-26: "Sr Associate" / "Senior Associate" titles (a mid-level rank) are below the minimum unless a director / principal / VP / partner / manager title follows (li_night: CoverMyMeds "Sr Associate AI Full stack Software Engineer" passed as an AI title)
# Applicant (2026-10-01): no New Jersey hybrid / on-site roles, and no investment-bank roles that need on-site presence in New
# York (hybrid included). Fully remote roles are fine. The primary location is the Workday URL's location segment or the first
# listed location.
NJ_LOC=re.compile(r"\bNJ\b|new[ -]jersey|jersey[ -]city|hoboken|newark|iselin|princeton|parsippany|berkeley[ -]heights|basking[ -]ridge|weehawken|secaucus|morristown|whippany|piscataway|holmdel|bridgewater",re.I)
NY_LOC=re.compile(r"new[ -]york|\bnyc\b|\bny\b|manhattan|brooklyn|white plains|rye brook",re.I)
IB_CO=re.compile(r"\bciti(group|bank)?\b|j\.?\s?p\.?\s?morgan|jpmc|\bchase\b|goldman|bank of america|\bbofa\b|merrill|barclays|deutsche|\bubs\b|credit suisse|jefferies|evercore|lazard|moelis|\bpjt\b|houlihan|\brbc\b|\bbmo\b|td securities|wells[ _-]?fargo|\bbny\b|bank of new york|nomura|mizuho|\bhsbc\b|soci[eé]t[eé] g[eé]n[eé]rale|\bbnp\b|macquarie|piper sandler|raymond james|stifel|cowen|guggenheim|perella|centerview|state street|northern trust",re.I)
IB_NY_LEAD=re.compile(r"\b(chief|cto|cio|ciso|head of|director|senior vice president|svp|evp|executive vice president|managing director|executive director|group manager|c1[5-9])\b|\b(vp|vice president)\s*(,|of|-|–|:)?\s*(of\s+)?(engineering|technology|software|product|ai|artificial intelligence|data|platform|architecture|infrastructure)\b",re.I)   # applicant 2026-12-16: "NY Hybrid is fine for all CTO, Head of Eng, Executive, CIO, VP of Engineering, Director, Senior Director Type Roles" (a bank's plain "Vice President" corporate title on an individual-contributor role is not one of these)
def location_block(company, url="", loc="", where="", title=""):
    if re.match(r"\s*(remote|bay)\b", where or "", re.I): return None   # 2026-11-06: the screen's location class ('remote - ...', 'bay - ...') wins over state lists quoted in its evidence (NinjaOne: remote in 19 states incl. CA and NJ, 'hybrid option' in Austin / Tampa)
    m=re.search(r"/job/([^/]+)/",url or "")
    txt=(loc or where or "").strip()
    first=re.split(r"\s*(?:/|;|\||\bor\b)\s*",txt)[0] if txt else ""
    if first==txt and txt.count(",")>=3: first=txt.split(",")[0]   # a long comma list of places: the first one
    primary=(m.group(1).replace("-"," ") if m else "")+" "+first
    alltext=" ".join([url or "",loc or "",where or ""])
    if re.search(r"\bremote\b",primary+" "+alltext,re.I) and not re.search(r"hybrid|on-?site|in[- ]office",alltext,re.I): return None   # fully remote, even when an NJ/NY city is listed
    # 2026-12-22 ~08:18Z applicant: "NJ is fine as long as senior level Roles" -> New Jersey is no longer blocked (the sweeps hand the
    # bots senior-level rows only); an investment bank's non-leadership NY / NJ on-site roles stay out (below).
    if IB_CO.search(company or "") and IB_NY_LEAD.search(title or ""): return None   # applicant 2026-12-16 ~11:50 PM PT: "If a Leadership Role is in NY, it is okay" / "As long as it is Leadership Role, apply automatically as Citibank is hiring" (on-site included); earlier the same day: NY hybrid is fine at banks for CTO / CIO / Head of / executive / VP of Engineering / Director / Senior Director roles
    if IB_CO.search(company or "") and (NY_LOC.search(primary) or NJ_LOC.search(primary) or (not primary.strip() and (where or "").strip().lower()=="nyc")): return "investment bank with on-site presence in New York (applicant: never)"
    return None
# one company behind two Greenhouse board names (found from the security-code e-mail's company name)
BOARD_ALIAS={"cssmerge":"atoms","cssmergestaff":"atoms","addepar1":"addepar","hubspotjobs":"hubspot","truebill":"rocketmoney","digitalocean98":"digitalocean"}
_META_TITLES={}
def _norm_role(t):
    t=re.sub(r"\(.*?\)|\[.*?\]","",(t or "").lower())
    t=re.sub(r"\s[-\u2013\u2014|:]\s*(remote|hybrid|on-?site|us|usa|united states|new york|nyc|san francisco|sf|bay area)\b.*$","",t)
    t=re.sub(r"^(coe|remote|urgent|hiring|immediate)\s*[-:|]\s*","",t)
    return re.sub(r"[^a-z0-9]+"," ",t).strip()
def _title_of(tag):
    """Job title for a report tag, from the queue files (reports do not always store it). The scan covers ~16 GB of JSON
    (2026-10-20: a full parse held each bot ~20 minutes), so the tag -> title map is cached in JOBS_DIR/title_index.json
    and a run parses only the files modified since the cache was written."""
    if not _META_TITLES:
        import glob as _g
        idx_path=os.path.join(JOBS_DIR,"title_index.json")
        try: idx=json.load(open(idx_path))
        except Exception: idx={}
        since=float(idx.get("scanned_until") or 0); titles=dict(idx.get("titles") or {}); start=time.time()
        for f in _g.glob(os.path.join(HERE_REPO,"job-search","batches","*.json"))+_g.glob(os.path.join(os.path.dirname(JOBS_DIR),"**","*.json"),recursive=True):
            if "/out/" in f or f==idx_path: continue
            try:
                st=os.stat(f)
                if st.st_mtime<since or st.st_size>20_000_000: continue   # harvest dumps; no queue file is that big (full scan 2026-10-20: none over 15 MB had tags)
                d=json.load(open(f))
            except Exception: continue
            if isinstance(d,list):
                for j in d:
                    if isinstance(j,dict) and j.get("tag") and j.get("title"): titles.setdefault(j["tag"],j["title"])
        _META_TITLES.update(titles); _META_TITLES.setdefault("__loaded__","1")
        try:   # atomic replace: several bots may write it at once
            tmp=f"{idx_path}.{os.getpid()}.tmp"
            with open(tmp,"w") as fh: json.dump({"scanned_until":start-60,"titles":titles},fh)
            os.replace(tmp,idx_path)
        except Exception: pass
    return _META_TITLES.get(tag)
NO_LIMIT_CO=re.compile(r"nvidia|anthropic|openai|open[ _-]?ai|(^|[^a-z])xai([^a-z]|$)|x\.ai|meta[ _-]?platforms|(^|[^a-z])meta( inc\.?)?([^a-z]|$)|meta superintelligence|mistral|cohere(?!\s*health)|thinking[ _-]?machines|safe[ _-]?superintelligence|deepmind|reflection[ _-]?ai",re.I)   # applicant 2026-11-22 ~1 AM PST: "Nvidia, Anthropic, Open AI, AI Frontier model companies have no limits"
def applied_same_role(company,title):
    """The role already applied to at this company (Gmail ledger, any earlier container or the applicant's own
    applications) when it is the same role as `title`, else "". The per-tag and report checks only see this container's
    reports, so a role applied from an earlier container could be sent again (Veeam DPSM, Nov 25 and Dec 2).
    Added 2026-12-03; the applicant: "the same role twice stays blocked"."""
    if not (company and title): return ""
    try:
        _p=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","pipeline")
        if _p not in sys.path: sys.path.insert(0,_p)
        import gates as _G
        rr=_G.prior(company).get("roles") or []
    except Exception: return ""
    hit=[x for x in rr if _G.same_role(title,x)]
    return hit[0] if hit else ""
def rejected_same_role(company,title):
    """The earlier role title this company rejected the applicant for when it is the same role as `title`, else "".
    Reads the Gmail ledger through pipeline/gates.py (its rejected_roles come from the ledger's roles and the
    "rejected <date> (<role>)" status text). Added 2026-12-03 after a same-titled Ripple role slipped through."""
    if not (company and title): return ""
    try:
        _p=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","pipeline")
        if _p not in sys.path: sys.path.insert(0,_p)
        import gates as _G
    except Exception: return ""
    try: rr=_G.prior(company).get("rejected_roles") or []
    except Exception: return ""
    hit=[x for x in rr if _G.same_role(title,x)]
    return hit[0] if hit else ""
def applied_elsewhere(tag,company=None,days=45,title=None):
    """Return the tag of an earlier submitted application at the same company once the per-company cap is reached
    (MAX_PER_COMPANY, default 3: the applicant allows 2-3 different roles per company when they match the resume; the
    same position is never submitted twice, which the per-tag report check in the batch runner enforces), else None."""
    import glob as _glob
    cap=int(os.environ.get("MAX_PER_COMPANY","1"))   # applicant (2026-10-04): one application per company, full stop
    _NL=bool(NO_LIMIT_CO.search(f"{tag or ''} {company or ''}"))   # applicant 2026-11-22: NVIDIA / Anthropic / OpenAI / frontier labs have no limits (only the same role twice is blocked)
    ks=company_keys(tag,company)
    if not ks: return None
    cutoff=time.time()-days*86400
    # Gmail is the ground truth: reports vanish with the container, confirmations don't. Any company with
    # application evidence in the mailbox ledger (applied_gmail.json) inside the window is blocked outright.
    g=_gmail_ledger()
    SUFG={"usa","us","inc","llc","hq","co","corp","io","ai","app","labs","lab","global","group","tech","technologies"}
    ledger_hit=None
    for a in ks:
        for b,dt in g.items():
            if dt<cutoff: continue
            if a==b or (min(len(a),len(b))>=5 and ((a.startswith(b) and a[len(b):] in SUFG) or (b.startswith(a) and b[len(a):] in SUFG))):
                ledger_hit=f"{b} (gmail ledger, applied {time.strftime('%Y-%m-%d',time.localtime(dt))})"
                if cap<=1: return ledger_hit
                break
        if ledger_hit: break
    SUF={"usa","us","inc","llc","hq","co","corp","io","ai","app","labs","lab","global","group","tech","technologies","careers","jobs"}
    hits=[]
    for f in _glob.glob(f"{OUT}/*_report.json"):
        if os.path.basename(f)==f"{tag}_report.json" or os.path.getmtime(f)<cutoff: continue
        try: r=json.load(open(f))
        except Exception: continue
        if not r.get("submitted") or "ALREADY APPLIED" in (r.get("result") or "") or (r.get("tag") or "").endswith("_r2"): continue   # correction resubmits do not count
        ks2=company_keys(r.get("tag"),r.get("company"))
        if (ks & ks2) or any((a.startswith(b) and a[len(b):] in SUF) or (b.startswith(a) and b[len(a):] in SUF) for a in ks for b in ks2 if min(len(a),len(b))>=5):
            hits.append(r.get("tag"))
            t2=r.get("title") or _title_of(r.get("tag"))
            if title and t2 and _norm_role(t2)==_norm_role(title): return f"{r.get('tag')} (same role)"   # never the same role twice, reposts included
            if cap>1 and not _NL and not os.environ.get("SAME_LEVEL_OK") and title and t2 and _level(t2)==_level(title): return f"{r.get('tag')} (same level: {_level(title)})"   # applicant 2026-10-14: up to 3 DIFFERENT roles per company, e.g. Director, EM and Staff architect; SAME_LEVEL_OK=1 lifts it for a run (applicant 2026-12-03: "No rule. Apply to all 65 Roles") - the same role twice stays blocked
    # applications the applicant sent themselves (not in these reports) count toward the cap too
    for k,n in APPLIED_BY_APPLICANT.items():
        if k in ks: hits += [f"{k} (applied by the applicant)"]*n
    if ledger_hit and not hits: hits.append(ledger_hit)   # mailbox evidence with no local report: one earlier application
    return None if _NL else (hits[0] if len(hits)>=cap else None)
def _level(t):
    """Level bucket of a title (multirole.py): exec / director / manager / staff / ic. One application per bucket per company."""
    t=t or ""
    if re.search(r"\b(cto|chief|vp|vice president|svp|evp|head of|head,|^head\b|general manager)\b",t,re.I): return "exec"
    if re.search(r"\bdirector\b",t,re.I): return "director"
    if re.search(r"\bmanager\b|\bmgr\b|\btlm\b",t,re.I): return "manager"
    if re.search(r"\b(staff|principal|distinguished|fellow|architect|lead|founding)\b",t,re.I): return "staff"
    return "ic"
APPLIED_BY_APPLICANT={"welbehealth":2}
_GMAIL_LEDGER_CACHE=None
def _gmail_ledger():
    """Normalized company key -> latest application timestamp, from the mailbox audit (applied_gmail.json,
    rebuilt from Gmail confirmations/security-code emails). Empty dict when the file is absent."""
    global _GMAIL_LEDGER_CACHE
    if _GMAIL_LEDGER_CACHE is not None: return _GMAIL_LEDGER_CACHE
    out={}
    try:
        _p=os.path.join(os.path.dirname(os.path.dirname(OUT)),"applied_gmail.json")
        if not os.path.exists(_p):   # Mac runs: the ledger ships with the repo
            _p=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","applied_gmail.json")
        d=json.load(open(_p))
        for k,v in (d.get("companies") or {}).items():
            ts=[time.mktime(time.strptime(x,"%Y-%m-%d")) for x in (v.get("dates") or []) if re.match(r"\d{4}-\d{2}-\d{2}$",x)]
            if ts: out[re.sub(r"[^a-z0-9]","",k.lower())]=max(ts)
    except Exception: pass
    _GMAIL_LEDGER_CACHE=out
    return out
def prior_company_apps(tag,company=None,days=183):
    """Titles of earlier submitted applications at the same company (other tags) within `days`: answers "have you applied to us before?" truthfully."""
    import glob as _glob
    ks=company_keys(tag,company)
    if not ks: return []
    cutoff=time.time()-days*86400; out=[]
    SUF={"usa","us","inc","llc","hq","co","corp","io","ai","app","labs","lab","global","group","tech","technologies","careers","jobs"}
    base=re.sub(r"_r\d$","",tag or "")
    for f in _glob.glob(f"{OUT}/*_report.json"):
        if os.path.getmtime(f)<cutoff: continue
        try: r=json.load(open(f))
        except Exception: continue
        t=r.get("tag") or ""
        if t==tag or not r.get("submitted") or "ALREADY APPLIED" in (r.get("result") or ""): continue
        ks2=company_keys(t,r.get("company"))
        if (ks & ks2) or any((a.startswith(b) and a[len(b):] in SUF) or (b.startswith(a) and b[len(a):] in SUF) for a in ks for b in ks2 if min(len(a),len(b))>=5):
            tt=r.get("title") or _title_of(t) or ""
            if not tt or "_" in tt: tt=re.sub(r"_r\d$","",t).replace("_"," ").strip().title()
            out.append(tt)
    for k,n in APPLIED_BY_APPLICANT.items():
        if k in ks: out.append("another role (applied directly)")
    lp=prior_log(company)["roles"]; got={re.sub(r"[^a-z0-9]","",x.lower()) for x in out}   # reports only cover this machine; the log covers the whole search (2026-12-31)
    out+=[x for x in lp if re.sub(r"[^a-z0-9]","",x.lower()) not in got]
    return sorted(set(x for x in out if x))   # applicant (2026-09-30): applied to the WelbeHealth Director role themselves; with our Engineering Manager application, stop at WelbeHealth
def prior_log(company):
    """What the applications log knows about this employer: earlier role titles, the day of the latest application, and whether an interview process ran there."""
    r={"roles":[],"last":"","talked":False}
    if not company: return r
    try:
        import sys as _s
        p=os.path.join(HERE_REPO,"job-search","pipeline")
        if p not in _s.path: _s.path.insert(0,p)
        import gates as _G
        x=_G.prior(company); r["last"]=x.get("last") or ""; r["talked"]=_G.talked(company)
        r["roles"]=[t for t in x.get("roles") or [] if not _G._NOT_A_ROLE.search(t)] or (["another role"] if x.get("count") else [])
    except Exception: pass
    return r
# "Have you applied here before?", "... in the last 6 months?", "first time applying?", "interviewed with us?" (2026-12-31): one set of patterns for all bots and the filler. An earlier
# application is not an interview (NYT 10-16 got 'previously interviewed: Yes' from our application records); where an interview process ran the applicant answers.
PRIOR_WHO=r"(?:applied(?:(?:,? (?:or|and|and/or) (?:been |ever |have )*| ?/ ?)(?:interviewed|considered))?|submitted an? (?:job )?application)"
PRIOR_APP=r"^(?!.*\b(?:visas?|green cards?|patents?|grants?|loans?|licen[cs]es?|certificat\w*|clearances?|permits?|benefits)\b).*(?:\b"+PRIOR_WHO+r" (?:to|for|with|at|here|before|previously|through (?:us|our)|in the (?:past|last))\b(?! (?:solve|production|real|build|improve|help|address)\b)|\bparticipated in (?:a|any|our) (?:\w+ )?(?:hiring|recruit\w*|application) process)"
PRIOR_SAME=r"\b"+PRIOR_WHO+r" (?:to|for) (?:this|the same|the above) (?:exact |same |particular |specific )?(?:role|position|job|opening|posting|requisition|vacancy)\b"
PRIOR_IV=r"^(?!.*\bappl(?:ied|y|ications?)\b).*(?:\binterviewed (?:with|at|for|here|by)\b|\bparticipated in (?:a|an|any|our) (?:\w+ )?interview|\b(?:worked|spoken|talked|corresponded|communicated|been in (?:touch|contact)|been contacted by) (?:with |by )?.{0,30}\b(?:our|the company'?s?|a|any) (?:\w+ )?(?:recruit\w*|talent (?:team|acquisition|partner)\w*|hiring (?:team|manager)s?)\b)"
PRIOR_FIRST=r"\bfirst (?:time|application)\b.{0,40}\b(?:appl\w+|with us|to us|here)\b|\bapplying\b.{0,60}\bfor the first time\b"
PRIOR_FOLLOW=r"^if (?:yes|so).{0,80}\bappl(?:ied|y|ication)|(?:which|what) (?:role|position)s? did you (?:previously )?apply|when did you (?:previously )?apply"
_PR_LAST=r"(?:past|last|previous|within|prior)\b.{0,16}?\b"
PRIOR_SPANS=[(d,_PR_LAST+r"(?:"+w+r")\b") for d,w in ((7,"7 days|week|one week|1 week"),(14,"14 days|two weeks|2 weeks"),(30,"30 days|thirty days|month|one month|1 month|4 weeks|four weeks"),(45,"45 days"),(60,"60 days|sixty days|2 months|two months"),
 (90,"90 days|ninety days|3 months|three months|quarter"),(120,"120 days|4 months|four months"),(180,"180 days|6 months|six months"))]
def prior_rules(tag,company=None,title=None):
    """(choice rules, text rules, earlier titles) for the questions about earlier applications and interviews at this employer."""
    pr=prior_company_apps(tag,company); lg=prior_log(company); yes=["Yes","yes"]; no=["No","no","No, I have not","I have not applied","Never"]
    same=False
    try:
        import gates as _G
        same=bool(title) and any(_G.same_role(title,x) for x in pr)
    except Exception: pass
    c=[(PRIOR_IV,["__ASK__"] if lg["talked"] else no),(PRIOR_FIRST,no if pr else yes),(PRIOR_SAME,yes if same else no)]
    m=re.match(r"(\d{4})-(\d\d)-(\d\d)",lg["last"]); ago=None
    if pr and m:
        ago=int((time.time()-time.mktime((int(m.group(1)),int(m.group(2)),int(m.group(3)),12,0,0,0,0,-1)))/86400)
        c+=[(r"(?=.*"+s+r")"+PRIOR_APP,no) for d,s in PRIOR_SPANS if d<ago]
    c.append((PRIOR_APP,yes if pr else no))
    return c,[(PRIOR_FOLLOW,("Yes: "+"; ".join(pr[:3])+(f" (latest application {lg['last'][:7]})" if m else " (2026)")) if pr else "N/A")],pr
async def run():
    async with async_playwright() as p:
        launch_kw=dict(headless=not HEADED,args=["--no-sandbox","--ignore-certificate-errors"])
        if os.path.exists("/opt/pw-browsers/chromium"): launch_kw["executable_path"]="/opt/pw-browsers/chromium"   # cloud container
        b=await p.chromium.launch(**launch_kw)
        global BROWSER; BROWSER=b
        if sys.argv[1]=="outlook-test":
            op=await outlook_page()
            print("outlook login:", "ok" if op else "FAILED")
            if op:
                codes=await outlook_codes(op); print("codes found (newest first):",codes[:6])
                await op.screenshot(path=f"{OUT}/outlook_test.png")
            await b.close(); return
        jobs = JOBS if BATCH else [{"ats":ats,"url":url,"tag":tag,"answers":extra}]
        summary=[]; default_email=P["email"]
        for job in jobs:
            set_email(profile_ref(job.get("email")) or default_email)   # a batch entry may name the applicant email to use (rotation across the applicant's addresses), as "[profile:<key>]"
            try:
                _prev=json.load(open(f"{OUT}/{job['tag']}_report.json"))
            except Exception: _prev={}
            if _prev.get("submitted") and "ALREADY" not in (_prev.get("result") or ""):
                print(json.dumps({"tag":job["tag"],"ats":job["ats"],"url":job["url"],"submitted":True,"result":"ALREADY SUBMITTED earlier (skipped)"}),flush=True); continue
            if not ASSIST and (_prev.get("spam_blocked") or re.search(r"spam check|pause browser extensions|different (network )?connection instead",_prev.get("result") or "")):
                if not _prev.get("spam_blocked"):
                    _prev["spam_blocked"]=True; _prev["result"]="NOT SUBMITTED: blocked by the site's spam check - apply by hand"; json.dump(_prev,open(f"{OUT}/{job['tag']}_report.json","w"),indent=1)
                print(json.dumps({"tag":job["tag"],"ats":job["ats"],"url":job["url"],"submitted":False,"result":"SKIPPED: the site's spam check blocked this earlier - apply by hand"}),flush=True); continue
            if NEVER_APPLY.search(" ".join(str(job.get(k) or "") for k in ("tag","company","title","url"))):
                r={"ats":job["ats"],"url":job["url"],"tag":job["tag"],"submitted":False,"result":"SKIPPED: company on the applicant's do-not-apply list","unanswered":[],"errors":[]}
                print(json.dumps(r),flush=True); continue
            if NO_BOT_CO.search(" ".join(str(job.get(k) or "") for k in ("tag","company","url"))):
                r={"ats":job["ats"],"url":job["url"],"tag":job["tag"],"submitted":False,"result":"NOT SUBMITTED: this employer requires candidates to apply personally (no bot) - apply by hand","unanswered":[],"errors":[]}
                print(json.dumps(r),flush=True); continue
            _rj=REJ.hit(REJ.load(JOBS_DIR),job.get("company"),job.get("url"))
            if _rj and NO_LIMIT_CO.search(f"{job.get('tag') or ''} {job.get('company') or ''}"): _rj=None   # applicant 2026-11-22: no-limit labs (Anthropic etc.) - an earlier rejection does not block
            if _rj:   # applicant 2026-10-02 / 10-05: never apply again to a company that rejected the applicant
                r={"ats":job["ats"],"url":job["url"],"tag":job["tag"],"submitted":False,"result":f"SKIPPED: {_rj} rejected the applicant before (never apply again)","unanswered":[],"errors":[]}
                print(json.dumps(r),flush=True); continue
            _ar=applied_same_role(job.get("company") or "",job.get("title") or "")
            if _ar and not os.environ.get("ALLOW_REAPPLY"):   # the same role twice stays blocked (ledger = earlier containers + the applicant's own applications)
                r={"ats":job["ats"],"url":job["url"],"tag":job["tag"],"submitted":False,"result":f"SKIPPED: already applied to this role ({_ar})","unanswered":[],"errors":[]}
                print(json.dumps(r),flush=True); continue
            _rr=rejected_same_role(job.get("company") or "",job.get("title") or "")
            if _rr:   # applicant 2026-12-03 ~8:35 PM PT: "Do not apply to companies that rejected me for same role. Other roles fine"
                r={"ats":job["ats"],"url":job["url"],"tag":job["tag"],"submitted":False,"result":f"SKIPPED: rejected the applicant before for this role ({_rr})","unanswered":[],"errors":[]}
                print(json.dumps(r),flush=True); continue
            if str(job.get("title") or "").strip() and MIN_LEVEL_BELOW.search(str(job.get("title") or "")) and not str(job.get("level_rule") or "").startswith("relaxed"):   # a single-job run carries no title: the level gate has nothing to judge (it matched "" and skipped every hand retry)
                r={"ats":job["ats"],"url":job["url"],"tag":job["tag"],"submitted":False,"result":"SKIPPED: below the applicant's minimum level (Staff / Architect / Lead / Manager / Director / VP and above; 2026-10-17)","unanswered":[],"errors":[]}
                print(json.dumps(r),flush=True); continue
            if JUNIOR_LEVEL.search(str(job.get("title") or "")):
                r={"ats":job["ats"],"url":job["url"],"tag":job["tag"],"submitted":False,"result":"SKIPPED: explicit junior level in the title (I-IV / L1-L4); the applicant applies to level 5 and above","unanswered":[],"errors":[]}
                print(json.dumps(r),flush=True); continue
            _lb=location_block(job.get("company") or job.get("tag","").split("_")[0],job.get("url",""),job.get("loc",""),job.get("where",""),job.get("title",""))
            if _lb:
                r={"ats":job["ats"],"url":job["url"],"tag":job["tag"],"submitted":False,"result":"SKIPPED: "+_lb,"unanswered":[],"errors":[]}
                print(json.dumps(r),flush=True); continue
            prior=None if job.get("resubmit") else applied_elsewhere(job["tag"],job.get("company"),title=job.get("title"))   # one application per company across every stream and site (a correction resubmit is exempt)
            if prior:
                r={"ats":job["ats"],"url":job["url"],"tag":job["tag"],"submitted":False,"result":f"NOT SUBMITTED: ALREADY APPLIED at this company today (cap reached; e.g. {prior})","unanswered":[],"errors":[]}
                json.dump(r,open(f"{OUT}/{job['tag']}_report.json","w"),indent=1)
                summary.append(r); print(json.dumps(r),flush=True); continue
            ctx=await b.new_context(user_agent=UA,viewport={"width":1280,"height":(860 if ASSIST else 2000)},locale="en-US",timezone_id="America/Los_Angeles")
            ctx.set_default_timeout(8000)
            CUR_JOB["src"]=job.get("src"); CUR_JOB["where"]=job.get("where"); CUR_JOB["resume"]=job.get("resume"); CUR_JOB["pitch"]=job.get("pitch"); CUR_JOB["why"]=job.get("why"); CUR_JOB["arb_ok"]=job.get("arb_ok"); CUR_JOB["manual_resume"]=bool(job.get("manual_resume")); CUR_JOB["no_cover"]=bool(job.get("no_cover"))
            r=await run_one(ctx,job["ats"],job["url"],job["tag"],(job.get("answers") or {}),job.get("company"),job.get("title"))
            if not r.get("submitted") and any(("uploadFile" in (e or "")) or ("Resume/CV is required" in (e or "")) for e in (r.get("errors") or [])):
                # Greenhouse's uploader sometimes fails to initialise: load the whole form again once
                print(f"RETRY {job['tag']}: resume uploader error, reloading the form and pasting the resume text (Enter manually)",flush=True)
                await ctx.close(); await asyncio.sleep(20)
                CUR_JOB["manual_resume"]=True
                ctx=await b.new_context(user_agent=UA,viewport={"width":1280,"height":(860 if ASSIST else 2000)},locale="en-US",timezone_id="America/Los_Angeles")
                ctx.set_default_timeout(8000)
                r=await run_one(ctx,job["ats"],job["url"],job["tag"],(job.get("answers") or {}),job.get("company"),job.get("title"))
            summary.append({k:r.get(k) for k in ("tag","ats","url","submitted","result","unanswered","captcha_present","errors","code_required","code_source")})
            print(json.dumps(summary[-1]),flush=True)
            await ctx.close()
            if PACE and not ASSIST and job is not jobs[-1]:
                import random; gap=random.uniform(*PACE)
                if not r.get("submitted") and re.search(r"location restricted|in-office NYC|job closed|managed outside|ALREADY APPLIED",r.get("result") or ""): gap=min(gap,20)   # nothing was submitted: no need for the full human-paced gap
                print(f"PACE waiting {int(gap)}s before the next application",flush=True); await asyncio.sleep(gap)
        json.dump(summary,open(f"{OUT}/batch_summary_{int(time.time())}.json","w"),indent=1)
        await b.close()
async def run_one(ctx,ats,url,tag,extra,company=None,jtitle=None):
    global CUR_ATS
    CUR_ATS=ats
    if ats=="lever":
        m=re.match(r"(https://jobs\.(?:eu\.)?lever\.co/[^/?#]+/[0-9a-f-]{36})/?(?:\?.*)?$",url)
        if m: url=m.group(1)+"/apply"   # the posting page has no form; the application lives at /apply
    if True:
        page=await ctx.new_page(); report={"ats":ats,"url":url,"tag":tag,"filled":{},"chosen":{},"unanswered":[],"submitted":False,"result":""}
        cl_text=""; cl_pdf=None
        try:
            if ats=="wellfound":
                C=json.load(open(os.path.join(JOBS_DIR,"wf_creds.json")))
                await page.goto("https://wellfound.com/login",wait_until="domcontentloaded",timeout=60000); await page.wait_for_timeout(2500)
                await page.fill('input[type="email"]',C["email"]); await page.fill('input[type="password"]',C["password"])
                await page.locator('button[type="submit"], input[type="submit"]').first.click(timeout=10000); await page.wait_for_timeout(5000)
                await page.goto(url,wait_until="domcontentloaded",timeout=60000); await page.wait_for_timeout(4000)
                if await page.locator('button:has-text("Applied")').count():
                    report["submitted"]=True; report["result"]="ALREADY APPLIED (Wellfound shows this job as Applied)"; report["note"]="already applied earlier"
                    json.dump(report,open(f"{OUT}/{tag}_report.json","w"),indent=1); await page.close(); return report
                pre=await body_text(page)
                if re.search(r"job listing is no longer available|no longer available|this job is closed|position has been filled|no longer accepting applications|Page not found \(404\)|Oops! Page not found",pre,re.I):
                    report["result"]="NOT SUBMITTED: job closed (listing no longer available)"
                    json.dump(report,open(f"{OUT}/{tag}_report.json","w"),indent=1); await page.close(); return report
                report["recruiter_active"]=bool(re.search(r"RECRUITER RECENTLY ACTIVE",pre))
                m=re.search(r"POSTED (TODAY|YESTERDAY|(\d+) (DAY|DAYS|WEEK|WEEKS|MONTH|MONTHS) AGO)",pre)
                if m:
                    age=0 if m.group(1)=="TODAY" else 1 if m.group(1)=="YESTERDAY" else int(m.group(2))*(1 if m.group(3).startswith("DAY") else 7 if m.group(3).startswith("WEEK") else 30)
                    report["posted_days_ago"]=age
                    if age>int(os.environ.get("WF_MAX_AGE_DAYS","30")):   # freshness first: skip stale listings
                        report["result"]=f"NOT SUBMITTED: job closed / stale listing (posted {age} days ago)"
                        json.dump(report,open(f"{OUT}/{tag}_report.json","w"),indent=1); await page.close(); return report
                await page.locator('button:has-text("Apply Now"), button:has-text("Apply now"), button:has-text("Apply")').first.click(timeout=10000); await page.wait_for_timeout(3500)
                wf_body=await body_text(page)
                if re.search(r"not accepting applications from your current location|no longer accepting applications|this job is closed|position has been filled",wf_body,re.I):
                    report["result"]="NOT SUBMITTED: "+("location restricted by employer" if "current location" in wf_body else "job closed")
                    json.dump(report,open(f"{OUT}/{tag}_report.json","w"),indent=1); await page.close(); return report
                # work-mode rule: remote anywhere in the US and Bay Area hybrid are fine; NYC only hybrid; no Chicago on-site
                pol=re.search(r"Remote work policy\s*\|?\s*(In office|Onsite or remote|Remote only|Hybrid)",wf_body,re.I)
                locm=re.search(r"\nLocation\s*\n\s*([^\n]+)",wf_body)
                locs=((locm.group(1) if locm else "")+" "+(jtitle or ""))
                report["work_policy"]=pol.group(1) if pol else None; report["listing_location"]=locm.group(1)[:80] if locm else None
                if not os.environ.get("WF_ALLOW_ONSITE") and pol and pol.group(1).lower()=="in office" and re.search(r"New York|NYC|Brooklyn|Manhattan|Chicago",locs,re.I) and not re.search(r"San Francisco|Bay Area|Palo Alto|Menlo Park|Mountain View|Sunnyvale|San Jose|Santa Clara|Redwood City|San Mateo|Oakland|Berkeley",locs,re.I) and not re.search(r"hybrid",wf_body,re.I):
                    report["result"]="NOT SUBMITTED: in-office NYC/Chicago listing (no hybrid mentioned)"; report["skipped"]="work-mode rule"
                    json.dump(report,open(f"{OUT}/{tag}_report.json","w"),indent=1); await page.close(); return report
                ta=page.locator('textarea:not([disabled])').first   # a disabled conditional-question box can come first
                if await ta.count():
                    try: ta_label=re.sub(r"\s+"," ",(await label_of(ta)) or (await ta.get_attribute("placeholder")) or "")
                    except Exception: ta_label=""
                    if ta_label and not re.search(r"about you|note|message|cover|introduc|anything else|additional|why (are you|do you|you)|interest",ta_label,re.I) and re.search(r"\?|describe|explain|tell us|walk (me|us) through|what |how |which ",ta_label,re.I):
                        ta=page.locator('textarea.__no_note_box__')   # the first box is an employer question, not the note: leave it to the question rules
                if await ta.count():
                    note=extra.get("note") or (ANS.get("why_us") or "\x00WHY_US\x00")
                    first=None
                    try:   # the note is the message the hiring contact (often the founder) receives with the application: address them by name
                        hc=re.search(r"Your hiring contact is ([A-Z][\w.'-]+(?: [A-Z][\w.'-]+){0,3})",await body_text(page))
                        first=hc.group(1).split()[0] if hc else None
                    except Exception: pass
                    if jtitle and company: note=(f"Hi {first}, " if first else "Hi, ")+f"I'm applying for the {jtitle} role at {company}. "+note
                    await ta.fill(note,timeout=15000); report["filled"]["note"]="ok"; report["hiring_contact"]=first
                if not await page.locator('button:has-text("Send application")').count():
                    ext=page.locator('a:has-text("Apply on website"), a:has-text("Apply on company website")').first
                    href=(await ext.get_attribute("href")) if await ext.count() else None
                    if not href:   # Wellfound renders it as a button that opens the company's ATS in a new tab (or redirects this one)
                        btn=page.locator('button:has-text("Apply on website"), button:has-text("Apply on company website")').first
                        if await btn.count():
                            try:
                                async with page.context.expect_page(timeout=15000) as pinfo: await btn.click(timeout=5000)
                                newp=await pinfo.value
                                try: await newp.wait_for_load_state("domcontentloaded",timeout=20000)
                                except Exception: pass
                                href=newp.url; await newp.close()
                            except Exception:
                                await page.wait_for_timeout(5000)
                                others=[pp for pp in page.context.pages if pp is not page and "wellfound.com" not in pp.url]
                                if others: href=others[0].url; [await pp.close() for pp in others]
                                elif "wellfound.com" not in page.url: href=page.url
                            if href and "wellfound.com" in href: href=None
                    if href and re.search(r"greenhouse\.io|gh_jid=",href):
                        # Wellfound hands off to the company's Greenhouse form: apply there (same code flow as any Greenhouse job)
                        report["external"]=href; ats="greenhouse"; url=href; report["ats"]="greenhouse (via Wellfound)"
                    else:
                        report["result"]=f"NOT SUBMITTED: managed outside Wellfound ({href or 'no apply form'})"; report["external"]=href
                        await page.screenshot(path=f"{OUT}/{tag}_error.png",full_page=True); json.dump(report,open(f"{OUT}/{tag}_report.json","w"),indent=1); await page.close(); return report
                # the modal often carries the employer's own required questions: fall through to the generic filler below
            if ats=="greenhouse":
                m=re.search(r"greenhouse\.io/([^/]+)/jobs/(\d+)",url)
                _ghh="job-boards.eu.greenhouse.io" if ".eu.greenhouse.io" in url else "job-boards.greenhouse.io"   # 2026-12-28: European accounts live on their own host
                if m: url=f"https://{_ghh}/embed/job_app?for={m.group(1)}&token={m.group(2)}"
                elif re.search(r"gh_jid=(\d+)",url) and company:   # company site hosting a Greenhouse job (nuro.ai/careersitem?gh_jid=...): the board is the company slug
                    board=re.sub(r"[^a-z0-9]","",company.lower()); token=re.search(r"gh_jid=(\d+)",url).group(1)
                    url=f"https://job-boards.greenhouse.io/embed/job_app?for={board}&token={token}"
            if ats!="wellfound":
                for attempt in range(6):   # transient proxy/network errors ("upstream request failed", 502/503): reload with a growing pause
                    await page.goto(url,wait_until="domcontentloaded",timeout=60000); await page.wait_for_timeout(3500)
                    if not re.search(r"^\s*upstream request failed|Error\s+50[234]\b|50[234]\s+(Bad Gateway|Service|Gateway)|lost in the weeds|ERR_|This site can.t be reached",await body_text(page),re.I): break
                    await page.wait_for_timeout([8000,15000,25000,40000,60000,60000][attempt])
            for sel in ['button:has-text("Accept All")','button:has-text("Accept all")','button:has-text("Accept")','button:has-text("I agree")','button:has-text("Got it")','button:has-text("Decline All")']:
                try:
                    el=page.locator(sel).first
                    if await el.count() and await el.is_visible(): await el.click(timeout=2000); await page.wait_for_timeout(500); break
                except Exception: pass
            if ats=="ashby" and "/application" not in page.url:
                for sel in ['a:has-text("Apply for this Job")','a:has-text("Apply")','button:has-text("Apply")']:
                    try:
                        el=page.locator(sel).first
                        if await el.count(): await el.click(timeout=4000); await page.wait_for_timeout(3000); break
                    except Exception: pass
            if ats=="greenhouse":
                for sel in ['a:has-text("Apply")','button:has-text("Apply")','#apply_button']:
                    try:
                        el=page.locator(sel).first
                        if await el.count() and not await page.locator('input[type="file"]').count(): await el.click(timeout=4000); await page.wait_for_timeout(2500); break
                    except Exception: pass
            # "have you applied to us before / for another role?": answered from our own submitted applications to this company
            global JOB_CHOICE_RULES, JOB_TEXT_RULES
            try: _prc,_prt,_prior=prior_rules(tag,company,job.get("title"))
            except Exception: _prc,_prt,_prior=[],[],[]
            # an earlier application is not an interview (NYT 10-16 got 'previously interviewed: Yes' from our application records);
            # no interview is on record (Gmail), so interview questions are No
            JOB_CHOICE_RULES=list(_prc)
            # "have you ever worked with/for/at <this company> (before / in the past)?" is a former-employer question: never worked
            # for the hiring company unless it is on the resume (Ping Identity 10-16 and Figma 09-29 got the generic experience 'Yes')
            _co=re.sub(r"[,(].*$","",(company or "")).strip().lower()
            if len(_co)>=3 and not re.search(r"yahoo|jp ?morgan|chase|morgan stanley|bloomberg|cadence|ankr|bank of america|merrill|barclays|mantara|hold brothers|compunnel|motocho|hyperion|goldman|bea systems",_co):
                JOB_CHOICE_RULES.append((r"(have you|did you|were you) (ever )?(previously )?(worked|been employed|been engaged) (with|for|at|in|by) .{0,40}"+re.escape(_co)+r"(?!\w|'s|’s|\s+(products?|platforms?|tools?|apis?|sdks?|software|solutions?|services?|technolog\w*)\b)",["I have never worked at "+re.sub(r"[,(].*$","",(company or "")).strip(),"I have not previously been employed at "+re.sub(r"[,(].*$","",(company or "")).strip(),"No","I have not previously been employed","I have never worked","No, I have not","no","Never"]))   # Robinhood (Dec 3) "I have never worked at Robinhood"; Affirm (Dec 3) "I have not previously been employed at Affirm"; combos type only the first 4
            try:
                _top=(await page.evaluate("()=>document.body.innerText.slice(0,1500)"))
                _bay=bool(re.search(r"San Francisco|Bay Area|Palo Alto|Menlo Park|Mountain View|Sunnyvale|San Jose|Santa Clara|Redwood City|San Mateo|Oakland|Berkeley(?! Heights)|Cupertino|Foster City|Burlingame|Fremont|Milpitas|Emeryville|Los Gatos|Campbell|Pleasanton|San Ramon|Walnut Creek|Hayward|San Leandro|San Bruno|Millbrae|Daly City|Castro Valley|Redwood Shores|Moffett Field|Half Moon Bay|Mill Valley|Sausalito|Petaluma|Novato|Livermore|Union City|San Rafael|Los Altos|San Carlos|(?:Belmont|Brisbane|Alameda|Concord|Stanford|Danville|Lafayette|Richmond|Saratoga|Newark|Dublin),? (?:CA\b|Calif)",_top))
            except Exception: _bay=False
            JOB_CHOICE_RULES.append((r"if you are not (a )?local( candidate)?,? (do|would) you (require|need) relocation|not (a )?local candidate.{0,40}relocation", ["No","no","N/A"] if _bay else ["Yes","yes"]))
            try: _nyla=bool(re.search(r"New York|\bNYC\b|Los Angeles|New Jersey|Jersey City|Hoboken|Newark, NJ|Princeton, NJ|Iselin|Parsippany|Weehawken|Secaucus|Morristown|Whippany|Piscataway|Holmdel|Basking Ridge|Berkeley Heights|Rutherford|, NJ\b",_top))   # 2026-12-22: New Jersey senior roles count as NYC-area (applicant relocates to NYC and commutes)
            except Exception: _nyla=False
            # 2026-12-17 SoFi: the posting's location sat below the first 1,500 characters, so _bay came out False and a commute question
            # fell to a generic No; the batch item's own "where" (set when the role was screened) also counts
            _wh=str((CUR_JOB or {}).get("where") or "").lower()
            if _wh in ("bay","bay area","sf","san francisco"): _bay=True
            if "new york" in _wh or "new jersey" in _wh or _wh in ("nyc","ny","nj"): _nyla=True
            global JOB_IN_BAY, JOB_IN_NY
            JOB_IN_BAY=_bay; JOB_IN_NY=_nyla and not _bay
            if not _bay and not _nyla: JOB_CHOICE_RULES.append((r"^(are you |would you be )?(willing|open|able) to relocate|willing(ness)? to relocate|open to relocation", ["No","no"]))   # applicant relocates only for NYC / LA hybrid roles
            if _bay or _nyla: JOB_CHOICE_RULES.append((r"(able|willing) to work (in|from|at) the office location (specified|listed|in the job)|able to work in the (office|location) (specified|listed)", ["Yes","yes"]))
            # 2026-12-17 SoFi: "Are you currently located within, or planning to relocate to be within, a reasonable commute of any of this job's
            # listed hiring locations?" fell to a generic No; the applicant lives in the Bay Area (Bay Area roles) or will relocate (New York roles)
            if _bay or _nyla: JOB_CHOICE_RULES.append((r"reasonable commut\w*.{0,60}(hiring |listed |job.?s |office )?locations?|located within,? or (planning|willing|able) to relocate|(live|located|based|reside) within (a )?(reasonable )?commut\w* (distance )?of", ["Yes","yes"]))   # MarketAxess (Oct 16): Bay Area any mode / NYC or LA hybrid are the applicant's office cities
            # Exiger (Oct 22): "This is a 2x a week in office hybrid role. Our offices are located in Mclean VA, Richmond, VA, and NYC. Are you okay
            # with this?" hit the generic "located in <other place>" No. Hybrid of at most 3 days that names one of the applicant's office cities is a Yes.
            _hyb = r"^(?!.*\b([4-5]|four|five)\s*(x|days?)\b)(?=.*\b(in.?office|hybrid|in.?person|on.?site)\b)(?=.*\b(%s)\b).*\b(okay|ok|comfortable|fine|able|willing|agree)\b"
            if _nyla: JOB_CHOICE_RULES.append((_hyb % r"nyc|new york|manhattan|los angeles|new jersey|jersey city|hoboken", ["Yes","yes"]))
            if _bay: JOB_CHOICE_RULES.append((_hyb % r"san francisco|bay area|palo alto|menlo park|mountain view|sunnyvale|san jose|santa clara|redwood city|san mateo|oakland", ["Yes","yes"]))
            JOB_TEXT_RULES=list(_prt)
            if _prior: report["prior_company_apps"]=_prior[:5]
            global JOB_WHY, JOB_CO
            JOB_CO=CUR_JOB.get("company") or (re.sub(r"[-_]+"," ",company).title() if company else "")
            try:
                _ptitle=await page.title(); _m2=re.search(r"\bat ([^|\-–]+?)\s*$",_ptitle or "")
                _co=(_m2.group(1).strip() if _m2 else None) or (re.sub(r"[-_]+"," ",company).title() if company else None)
                JOB_CO=_co or JOB_CO
                _body=await page.evaluate("()=>document.body.innerText.slice(0,6000)")
                JOB_WHY=CUR_JOB.get("why") or why_for(_co, jtitle or re.sub(r"\s*[|@\-–].*$","",_ptitle or ""), _body)
            except Exception: JOB_WHY=""
            try: set_pay(CUR_JOB.get("pay_max"),CUR_JOB.get("pay"),CUR_JOB.get("loc"),await page.evaluate(PAY_TEXT_JS))
            except Exception: set_pay(CUR_JOB.get("pay_max"),CUR_JOB.get("pay"),CUR_JOB.get("loc"))
            if JOB_PAY: report["posted_pay_top"]=JOB_PAY
            # an "application password" printed in the posting (a did-you-read-it check): answer it from the posting itself
            try:
                _pt=await page.evaluate("()=>document.body.innerText")
                _m=re.search(r"application (password|keyword|code ?word|pass ?phrase)\s*(?:is|:|-|=)?\s*[\"\u201c'\u2018]?([A-Za-z0-9][\w-]{1,30})",_pt,re.I)
                if _m and not any(re.search(r"password|keyword|code ?word|pass ?phrase",k,re.I) for k in extra):
                    extra=dict(extra); extra["application "+_m.group(1).lower()]=_m.group(2); report["posting_password"]=_m.group(2)
            except Exception: pass
            # cover letter: the applicant's own PDF (profile.json "cover_letter") when present, else a per-posting one
            if CL_OWN and P.get("cover_letter") and os.path.exists(P["cover_letter"]) and not CUR_JOB.get("pitch"):   # a posting with its own pitch gets a letter written for it
                cl_text=CL_OWN; cl_pdf=P["cover_letter"]; report["cover_source"]="applicant"
            else:
                try:
                    ptitle=jtitle or re.sub(r"\s*[|@\-–].*$","",await page.title())
                    pdesc=await page.evaluate("()=>document.body.innerText.slice(0,6000)")
                    comp=company or re.sub(r"[-_]"," ",url.split("/")[3]).title()
                    cl_text=cover.text(comp,ptitle,pdesc,P,pitch=CUR_JOB.get("pitch")); cl_pdf=cover.pdf(f"{OUT}/{tag}_cover.pdf",cl_text); report["cover_category"]=cover.category(ptitle,pdesc); report["cover_source"]="tailored" if CUR_JOB.get("pitch") else "generated"
                except Exception as e: report["cover_err"]=str(e)[:100]; cl_pdf=P.get("cover_letter")
            if CUR_JOB.get("no_cover"): cl_text=""; cl_pdf=None; report["cover_source"]="none"   # 2026-12-30: the letter on file speaks to AI-platform roles; leave an optional letter out where it does not fit
            # resume upload first (autofill may follow), then the cover letter
            async def file_labels():
                fl=page.locator('input[type="file"]'); out=[]
                for i in range(await fl.count()):
                    try: out.append((await label_of(fl.nth(i))).lower())
                    except Exception: out.append("")
                return fl,out
            files,labs=await file_labels()
            ri=next((i for i,l in enumerate(labs) if re.search(r"resume|cv",l)),0 if labs else None)
            if ri is not None and CUR_JOB.get("manual_resume"):
                # second try after a broken Greenhouse uploader ("Cannot read properties of undefined (reading 'uploadFile')"):
                # use the field's own "Enter manually" option and paste the resume text instead of uploading the file
                try:
                    box=files.nth(ri).locator("xpath=ancestor::*[.//button[contains(normalize-space(.),'Enter manually')] or .//a[contains(normalize-space(.),'Enter manually')]][1]")
                    em=box.locator("button:has-text('Enter manually'), a:has-text('Enter manually')").first
                    await em.click(timeout=8000); await page.wait_for_timeout(1500)
                    ta=box.locator("textarea").first
                    await ta.fill(resume_text_for(resume_for(jtitle)),timeout=10000)
                    report["filled"]["resume"]="pasted (Enter manually)"; report["resume_file"]=os.path.basename(resume_for(jtitle))+" (text)"
                except Exception as e:
                    report["filled"]["resume"]=f"ERR manual {e.__class__.__name__}"
                    try: await files.nth(ri).set_input_files(resume_for(jtitle),timeout=15000); report["filled"]["resume"]="uploaded"
                    except Exception: pass
            elif ri is not None:
                try: await files.nth(ri).set_input_files(resume_for(jtitle),timeout=15000); report["filled"]["resume"]="uploaded"; report["resume_file"]=os.path.basename(resume_for(jtitle))
                except Exception as e: report["filled"]["resume"]=f"ERR {e.__class__.__name__}"
            await page.wait_for_timeout(5000)
            for _ in range(25):
                if not await page.locator('text=/Analyzing resume|Uploading|Parsing/i').count(): break
                await page.wait_for_timeout(1000)
            cl_file=cl_pdf or (None if CUR_JOB.get("no_cover") else P.get("cover_letter"))
            if cl_file and os.path.exists(cl_file):
                files,labs=await file_labels()   # re-query: the form re-renders after the resume is parsed
                ci=next((i for i,l in enumerate(labs) if re.search(r"cover",l)),None)
                if ci is None and len(labs)>=2: ci=1 if ri!=1 else 0
                got=False
                if ci is not None:
                    try: await files.nth(ci).set_input_files(cl_file,timeout=15000); got=True
                    except Exception as e: report["filled"]["cover_letter"]=f"ERR {e.__class__.__name__}"
                if not got:
                    # Greenhouse job-boards: the "Attach" button under the "Cover Letter" heading opens a file chooser
                    try:
                        btn=page.locator('xpath=//*[normalize-space(text())="Cover Letter" or normalize-space(text())="Cover letter"]/following::button[contains(.,"Attach")][1]').first
                        if await btn.count():
                            async with page.expect_file_chooser(timeout=6000) as fc:
                                await btn.click(timeout=4000)
                            await (await fc.value).set_files(cl_file); got=True
                    except Exception as e: report["filled"]["cover_letter"]=f"ERR chooser {e.__class__.__name__}"
                if got: report["filled"]["cover_letter"]="uploaded"; await page.wait_for_timeout(2500)
            # text inputs / textareas
            ctrls=page.locator('input[type="text"], input[type="email"], input[type="tel"], input[type="url"], input[type="number"], input:not([type]), textarea')
            n=await ctrls.count()
            for i in range(n):
                h=ctrls.nth(i)
                try:
                    if not await h.is_visible(): continue
                    name=await h.get_attribute("name") or ""; lab=await label_of(h)
                    if re.search(r"captcha|\bsearch",name+lab,re.I): continue   # \b: "Tower Research Capital" / "research experience" questions are not search boxes
                    if await is_edu_date(h):
                        if not (await h.input_value()).strip():
                            ev=edu_value(lab,h)
                            if ev: await fill_text(page,h,ev); report["filled"]["Education "+lab[:50]]=ev
                        continue
                    ph=(await h.get_attribute("placeholder") or "")
                    if lab.strip().lower() in ("select...","select") or re.search(r"select2",(await h.get_attribute("class")) or ""): continue
                    if await h.evaluate("(el)=>el.getAttribute('aria-autocomplete')==='list'||el.getAttribute('role')==='combobox'||/select__input|react-select|requiredInput/i.test(el.className+' '+el.id)||!!el.closest('[class*=select__control],[class*=Select__control]')||!!(el.parentElement&&el.parentElement.querySelector('[class*=select__control],[class*=Select__control]'))"): continue   # dropdowns are handled below
                    if re.search(r"^(current |your )?location( \(city\))?$|^city$|^where are you (based|located)",lab,re.I) or (ats=="lever" and name=="location") or (re.search(r"start typing",ph,re.I) and re.search(r"location|city",lab,re.I)):
                        if not (await h.input_value()).strip():
                            got=await autocomplete_fill(page,h,"Santa Clara, California",r"santa clara.{0,40}(california|\bca\b|united states|usa)",strict=True,retry_texts=("Santa Clara, CA","Santa Clara"))
                            report["filled"][lab[:60] or name]=f"autocomplete:{got}"
                        continue
                    if re.search(r"ai policy|use of ai|ai assistance|ai tools? (in|during)|without (the use of )?ai",lab,re.I):
                        _aiv=next((v for k,v in extra.items() if k.lower() in (name+" "+lab).lower()),None) or pick(lab,TEXT_RULES)
                        if not _aiv or _aiv==["__ASK__"]:
                            report["unanswered"].append({"type":"text","label":lab[:160],"name":name,"note":"AI-use question left for user"}); continue
                        # the applicant's reviewed AI-disclosure rules (2026-10-02) answer this: fall through to the normal fill
                    # 2026-11-19: attention checks ("To confirm you are reading this carefully, please start the answer to the next question with the
                    # word SUBWAY. Share an example from the animal kingdom ...") ask for a creative answer that is not in the applicant's facts (Prove got
                    # the generic experience paragraph and failed the check) -> leave them for the applicant unless a per-row override answers them.
                    if re.search(r"reading (this|these|the (question|instructions?|posting|description|application))? ?carefully|(start|begin) (the|your) (answer|response)|(answer|response) (must|should) (start|begin) with|include the (word|phrase)|attention check", lab, re.I) and not any(k.lower() in (name+" "+lab).lower() for k in extra):
                        report["unanswered"].append({"type":"text","label":lab[:160],"name":name,"note":"attention check left for the applicant"}); continue
                    key=lab or name
                    val=None
                    for k,v in extra.items():
                        if k.lower() in (name+" "+lab).lower(): val=(profile_ref(v) if isinstance(v,str) and v.startswith("[profile:") else v); break   # 2026-12-22: a per-job text answer may name a profile field ("[profile:linkedin]") so contact details stay out of batch files; a missing key leaves the field unanswered
                    if val is None:
                        mw=re.search(r"why (are )?you(\'re| are)? ?(are )?(interested|excited)( in| about)? (working at|working for|joining|to join|to work at|to work for) ([A-Z][\w&.'\- ]{1,40}?)[\s.?,]*$|why (do )?you want to (work at|join) ([A-Z][\w&.'\- ]{1,40}?)[\s.?,]*$",re.sub(r"^in \d-\d sentences,? (describe |explain )?","",lab.strip(),flags=re.I),re.I)
                        if mw:
                            co=(mw.group(7) or mw.group(10) or "").strip()   # group 10 = company in "why do you want to work at X" (group 11 does not exist)
                            val=JOB_WHY or why_for(co, jtitle or "this role", "")   # 2026-12-31: this job's own text; it used to be one stock paragraph ("X's mission and the scope of this role ...") for every company
                    if val is None and SIGN_Q.search(key) and await is_required(h) and await may_sign(h,key,report): val=sign_name(key)   # only with the applicant's permission on file
                    if val is None and (SIGN_Q.search(key) or re.search(r"\binitials\b",key,re.I)):   # 2027-01-01: a required "Electronic signature" box got the general background paragraph: a signature is never filled with anything else
                        if not (await h.input_value()).strip() and await is_required(h): report["unanswered"].append({"type":"text","label":key[:160],"name":name,"note":"signature: left for the applicant"})
                        continue
                    if val is None: val=pick(key,TEXT_RULES)
                    if val=="Company careers page" and "wellfound" in (ats or "").lower(): val="Wellfound"   # applying through Wellfound: say so
                    if re.search(r"cover letter",lab,re.I) and cl_text: val=cl_text
                    if ats=="lever" and re.search(r"^location$",name): val=P["location"]
                    if val is None and (await h.get_attribute("placeholder") or ""): val=pick(await h.get_attribute("placeholder"),TEXT_RULES)
                    if val=="__ASK__":   # the applicant's own answer (hobbies, contact details of other people): named for them, never typed (2026-12-31)
                        if not (await h.input_value()).strip() and await is_required(h): report["unanswered"].append({"type":"text","label":key[:160],"name":name,"note":"the rules leave this to the applicant"})
                        continue
                    if val is None and not (await h.input_value()).strip():
                        # applicant: fill every technical question, optional ones included (never a link field or an "if yes" follow-up that is optional)
                        _req=await is_required(h)
                        if _req or not re.search(r"\b(link|url|website|github|portfolio|profile|handle|twitter|linkedin)\b|^\s*if (yes|so|applicable|other)\b|^\s*if you (selected|chose|answered|picked) [\x22\u201c'\u2018]?(other|yes)\b|anything else|additional (info|comments?|notes?|details)|cover letter|message (to|for)|note (to|for)",key,re.I):
                            val=tech_answer(key)
                            if val: report.setdefault("tech_fallback" if _req else "tech_fallback_optional",[]).append(key[:120])
                    if val is None and await is_required(h) and not (await h.input_value()).strip():
                        _k=key.lower()
                        _hc=re.search(r"type\s+[\"']?([A-Za-z0-9]{2,20})[\"']?\s*(?:below|here|in the box|to (?:confirm|verify|proceed)|$)",key,re.I)
                        if _hc and re.search(r"real person|not a robot|prove you|human|verify you are|type the word",_k):
                            val=None   # 2026-11-19: a 'type X to prove you are a real person' box is human verification - never answered by the bot (applicant rule)
                            report["unanswered"].append({"type":"text","label":key[:160],"name":name,"note":"human-verification word left for the applicant"}); continue
                        elif re.search(r"start date|availability|available to start|when (can|could) you start|notice period|earliest",_k): val="Within two weeks of an offer"
                        elif re.search(r"years? of (relevant |professional |work |industry )?experience|how many years",_k): val="25"
                        elif re.search(r"(current |your |home )?(location|city|where (are you|do you) (located|based|live|reside))|city and state|time ?zone",_k): val="Santa Clara, California, United States (Pacific time)"
                        elif re.search(r"salary|compensation|remuneration|renumeration|pay (range|expectation|rate)|hourly rate|expected (rate|pay)",_k): val="Negotiable, depending on the scope of the role"   # never a number the applicant did not give
                        elif not PERSONAL_Q.search(_k) and not re.search(r"\b(link|url|website|github|portfolio|profile|handle|twitter|linkedin)\b|password|ssn|social security|date of birth|\bdob\b",_k):
                            # any other required open question (why / describe / tell us / what / how ...): the factual background paragraph
                            val=("I'm a hands-on engineering leader who still writes critical-path code in Python, Rust, Go and C++. I currently lead a digital-asset engineering team of 8 for a banking and finance client; before that I was CTO and co-founder of Hyperion AI (2023-2026) and Chief Architect at Yahoo Finance, leading 75+ engineers on a platform serving about 40M daily users. I build AI, platform and data-intensive systems where performance, correctness and trust matter, and I would bring that mix of architecture and engineering leadership to this role.")
                            report.setdefault("generic_fallback",[]).append(key[:100])
                    cur=await h.input_value()
                    if cur.strip() and await h.evaluate("(el)=>el.tagName==='TEXTAREA'") and not re.search(r"cover letter",lab,re.I): continue   # keep a note already written (e.g. Wellfound)
                    # 2026-12-29: an employer that asks for answers written without AI (pipeline/gates.py no_ai_asked) gets none from the bot: the applicant writes them
                    if val and len(str(val))>140 and not any(k.lower() in (name+" "+lab).lower() for k in extra):   # short facts (notice period, pay) are still filled
                        if "no_ai_asked" not in report:
                            try:
                                sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","pipeline")); from gates import no_ai_asked
                                report["no_ai_asked"]=bool(no_ai_asked(re.sub(r"\s+"," ",await body_text(page))))
                            except Exception as _e: report["no_ai_asked"]=False; report["no_ai_check"]=type(_e).__name__
                        if report["no_ai_asked"]:
                            if not cur.strip() and await is_required(h): report["unanswered"].append({"type":"text","label":key[:160],"name":name,"note":"the employer asks for answers written without AI: left to the applicant"})
                            continue
                    if val:
                        if isinstance(val,str) and not any(k.lower() in (name+" "+lab).lower() for k in extra): val=fit_ask(key,val)   # a length the question sets ("in 2-3 sentences")
                        if cur.strip()!=val: await fill_text(page,h,val)
                        report["filled"][key[:60]]=val[:40]
                    elif not cur.strip() and await is_required(h): report["unanswered"].append({"type":"text","label":key[:160],"name":name})
                except Exception as e: pass
            # native selects
            sels=page.locator('select'); n=await sels.count()
            for i in range(n):
                h=sels.nth(i)
                try:
                    vis=await h.is_visible()
                    if not vis and not await h.evaluate("(s)=>!!(s.id||s.name)"): continue
                    lab=await label_of(h); name=await h.get_attribute("name") or ""
                    if not lab and not vis: continue
                    pref=None
                    for k,v in extra.items():
                        if k.lower() in (name+" "+lab).lower(): pref=[v]; break
                    pref=pref or pick(lab,CHOICE_RULES)
                    if pref and pref[0]=="__MULTI__": pref=pref[1:]   # multi-select rule used on a single-choice menu: its options in order
                    if pref==["__ASK__"]: pref=SIGN_YES if await may_sign(h,lab,report) else None
                    if pref:
                        got=await choose_select(page,h,pref,lab); report["chosen"][lab[:60]]=got
                        if not got and await is_required(h): report["unanswered"].append({"type":"select","label":lab[:160],"options":(await h.evaluate("(s)=>[...s.options].map(o=>o.text.trim())"))[:12]})
                    elif await is_required(h): report["unanswered"].append({"type":"select","label":lab[:160],"options":(await h.evaluate("(s)=>[...s.options].map(o=>o.text.trim())"))[:12]})
                except Exception: pass
            _ctried=set()
            for _cpass in range(2):   # a second pass catches selects revealed by earlier answers (Upstart: Veteran Status after Hispanic/Latino)
                # react-select style comboboxes (Greenhouse/Ashby)
                combos=page.locator('[class*="select__control"], [role="combobox"]:not(input), div[class*="Select"] [class*="control"], button[aria-haspopup="listbox"], input[id^="react-select-"][id$="-input"]:not([class*="select__input"]), input.ashby-application-form-input-autocomplete')
                n=await combos.count()
                for i in range(n):
                    h=combos.nth(i)
                    try:
                        if not await h.is_visible(): continue
                        if await h.evaluate("(el)=>el.tagName==='INPUT'"): h=h.locator('xpath=ancestor::div[3]')   # unstyled react-select (Wellfound): use the control container
                        lab=await label_of(h)
                        if not lab: continue
                        if _cpass and lab in _ctried: continue   # second pass: only selects that appeared after the first
                        _ctried.add(lab)
                        if await is_edu_date(h):
                            cur=(await h.inner_text()).strip()
                            if not cur or re.search(r"^select",cur,re.I):
                                ev=edu_value(lab,h)
                                got=await choose_react_select(page,h,[ev,ev[:3]],lab) if ev else None
                                report["chosen"]["Education "+lab[:50]]=got
                                if not got and await is_required(h): report["unanswered"].append({"type":"combo","label":"Education "+lab[:140],"keep":True})
                            continue
                        cur=(await h.inner_text()).strip()
                        cur=re.sub(r"\s+"," ",re.sub(r"option\s*[^.]{0,120}?,\s*selected\.?|[^.|]{0,40}is focused\s*,?\s*type to refine list,?\s*press down to open the menu,?|press down to open the menu,?","",cur,flags=re.I)).strip(" ,|")   # react-select's screen-reader text is not an answer
                        if cur and cur not in ("-","–","—") and not re.search(r"^select|^choose|^please (select|choose)|--",cur,re.I): continue
                        pref=None
                        for k,v in extra.items():
                            if k.lower() in lab.lower(): pref=list(v) if isinstance(v,(list,tuple)) else [v]; break
                        pref=pref or pick(lab,CHOICE_RULES)
                        if pref and pref[0]=="__MULTI__": pref=pref[1:]   # multi-select rule used on a single-choice menu: its options in order
                        if pref==["__ASK__"] and await may_sign(h,lab,report): pref=SIGN_YES
                        if pref==["__ASK__"]:
                            report["unanswered"].append({"type":"combo","label":lab[:160],"note":"AI-use question left for user"}); continue
                        if pref and company and re.search(r"hear|learn about|find out|(?<!open[- ])(?<!data )\bsource\b(?! (?:code|control|of (?:truth|funds|income)))",lab,re.I):
                            cn=re.sub(r"(usa|inc|llc|corp)$","",company,flags=re.I).strip()   # the company's own careers page first, if listed
                            if re.search(r"indeed",str(CUR_JOB.get("src") or ""),re.I): pref=["Indeed","Indeed.com","Indeed Job Board","Job Board - Indeed","Job Board","Job Boards","Online Job Board","Job Posting","Other"]   # found on Indeed: say so
                            if re.search(r"\bdice\b",str(CUR_JOB.get("src") or ""),re.I): pref=["Dice","Dice.com","Job Board - Dice","Job Board","Job Boards","Online Job Board","Job Posting","Other"]   # found on Dice: say so
                            if re.search(r"company-site|careers",str(CUR_JOB.get("src") or ""),re.I): pref=["Careers Website","Career Website","Careers Site","Career Site","Careers Page","Career Page","Company Website","Company Site","Corporate Website"]+pref   # found on the employer's own careers page
                            if "wellfound" in report["ats"].lower(): pref=["Wellfound","AngelList","Wellfound (AngelList)","Job board","Job Board","Online job board","Job posting"]+pref   # applying through Wellfound: say so
                        if not pref:
                            # unknown question: accept a decline/acknowledge option if the menu offers one, otherwise leave it for the user
                            pref=["I don't wish to answer","I don't wish to say","I'd rather not say","Do not wish to disclose","Prefer not to disclose","Decline To Self Identify","Decline","Prefer not to say","Prefer not to answer","I acknowledge","I agree","I have read","Acknowledge","Agree"]
                        got=await choose_react_select(page,h,pref,lab); report["chosen"][lab[:60]]=got
                        if not got: report["unanswered"].append({"type":"combo","label":lab[:160],"options":LAST_OPTIONS.get(lab[:160],[])[:12]})
                    except Exception: pass
            # radios & checkboxes grouped by name
            radios=page.locator('input[type="radio"]'); n=await radios.count(); groups={}
            for i in range(n):
                h=radios.nth(i)
                try:
                    name=await h.get_attribute("name") or f"r{i}"; groups.setdefault(name,[]).append(h)
                except Exception: pass
            for name,hs in groups.items():
                try:
                    if any([await x.is_checked() for x in hs]): continue
                    qlab=await hs[0].evaluate("(el)=>{const fs=el.closest('fieldset'); if(fs){const lg=fs.querySelector('legend'); if(lg) return lg.innerText;} let p=el.parentElement; for(let i=0;i<7&&p;i++){const q=p.querySelector('.application-label, legend, [class*=question], [class*=label], h3, h4'); if(q&&q.innerText.trim().length>3) return q.innerText; p=p.parentElement;} return '';}")
                    qlab=re.sub(r"\s+"," ",qlab).replace("✱","").strip()
                    opts=[]
                    for x in hs: opts.append(((await x.get_attribute("value")) or "", await label_of(x)))
                    # the nearest preceding text is usually the question; prefer it over a distant heading when it reads like one
                    qlab2=await hs[0].evaluate("(el)=>{let p=el.parentElement; for(let i=0;i<9&&p;i++){const prev=p.previousElementSibling; if(prev&&prev.innerText&&prev.innerText.trim().length>3&&prev.innerText.trim().length<420) return prev.innerText; p=p.parentElement;} return '';}")
                    qlab2=re.sub(r"\s+"," ",qlab2).replace("✱","").strip(); optl=[o[1].lower() for o in opts]
                    if qlab2 and qlab2.lower() not in optl and (not qlab or qlab.lower() in optl or (qlab2.rstrip("* ").endswith("?") and not qlab.rstrip("* ").endswith("?")) or (len(qlab.split())<=3 and len(qlab2)>len(qlab)+10)): qlab=qlab2   # a 1-3 word heading (often the company name) is not the question
                    cands=[]
                    for k,v in extra.items():
                        if k.lower() in qlab.lower(): cands.append([v]); break
                    p1=pick(qlab,CHOICE_RULES); p2=pick(" ".join(o[1] for o in opts),CHOICE_RULES)
                    if "wellfound" in (CUR_ATS or "").lower() and re.search(r"hear about|learn about|find out about|how did you (hear|find|learn)|(?<!open[- ])(?<!data )\bsource\b(?! (?:code|control|of (?:truth|funds|income)))",qlab,re.I): cands.append(["Wellfound","AngelList","Wellfound (AngelList)"])   # applying through Wellfound: say so
                    if p1==["__ASK__"] and await may_sign(hs[0],qlab,report): p1=SIGN_YES
                    if p1 and p1!=["__ASK__"]: cands.append(p1)
                    if p2 and p2!=["__ASK__"] and p2 not in cands: cands.append(p2)
                    done=None
                    if p1==["__ASK__"]: cands=[]
                    _ok=[(not l) or bool(mask_hear([l],qlab)[0]) for v,l in opts] if (AUTH_LBL.search(qlab) or STATUS_LBL.search(qlab)) else [True]*len(opts)   # 2026-12-18: work-authorization radios skip the options a menu would mask ('Yes, but I will need sponsorship', 'Permanent resident')
                    for pref in cands:
                        for pv in pref:
                          for strict in (True,False):   # exact/leading option first, then whole-word
                            for (x,(v,l)),_k in zip(zip(hs,opts),_ok):
                                if not done and _k and (_match(l,pv,strict) or v.lower()==pv.lower()):
                                    try: await x.check(timeout=3000)
                                    except Exception:   # custom-styled radio (input hidden): click its label, else set it directly
                                        try: await x.evaluate("(el)=>{const l=el.id&&document.querySelector('label[for=\"'+CSS.escape(el.id)+'\"]'); if(l) l.click(); else {el.click();} if(!el.checked){el.checked=true; el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));}}")
                                        except Exception: continue
                                    done=l or v; break
                            if done: break
                        if done: break
                    if not done and len(opts)>=2 and all(re.search(r",\s*[A-Z]{2}\b|,\s*[A-Z][a-z]+|remote|hybrid",(l or v),re.I) for v,l in opts):   # an office-location list with no question text: choose the Bay Area office
                        for pref in (r"santa clara",r"san jose|sunnyvale|mountain view|palo alto|menlo park|cupertino|redwood city|san mateo",r"san francisco|bay area|south san francisco|oakland",r"remote.{0,15}(us|united states)|united states.{0,10}remote",r"remote"):
                            for x,(v,l) in zip(hs,opts):
                                if not done and re.search(pref,l or v,re.I):
                                    try: await x.check(timeout=3000)
                                    except Exception:
                                        try: await x.evaluate("(el)=>{const l=el.id&&document.querySelector('label[for=\"'+CSS.escape(el.id)+'\"]'); if(l) l.click(); else {el.click();} if(!el.checked){el.checked=true; el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));}}")
                                        except Exception: continue
                                    done=l or v
                            if done: break
                    if not done:   # statement-style options ("I currently live in the SF Bay Area and can work hybrid"): pick the one that is true for the applicant
                        for x,(v,l) in zip(hs,opts):
                            if l and re.search(OPTION_TRUE,l,re.I) and not re.search(r"\b(not|unable|outside|don't|do not)\b",l,re.I):
                                try: await x.check(timeout=3000)
                                except Exception:
                                    try: await x.evaluate("(el)=>{const l=el.id&&document.querySelector('label[for=\"'+CSS.escape(el.id)+'\"]'); if(l) l.click(); else {el.click();} if(!el.checked){el.checked=true; el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));}}")
                                    except Exception: continue
                                done=l; break
                    report["chosen"][qlab[:60] or name]=done
                    if not done: report["unanswered"].append({"type":"radio","label":qlab[:160],"options":[o[1] or o[0] for o in opts][:10]})
                except Exception: pass
            # segmented Yes/No button groups and ARIA radios (Ashby)
            try:
                groups=await page.evaluate(r"""()=>{
                  const out=[]; const seen=new Set();
                  const els=[...document.querySelectorAll('button, [role="radio"]:not(input), [role="option"]')].filter(e=>e.offsetParent!==null);
                  for(const e of els){
                    const t=(e.innerText||'').trim(); if(!/^(yes|no|male|female|true|false|i am not a protected veteran|i don't wish to answer|decline)/i.test(t)) continue;
                    const par=e.parentElement; if(!par||seen.has(par)) continue; seen.add(par);
                    const btns=[...par.children].filter(c=>c.tagName==='BUTTON'||c.getAttribute('role')==='radio').map(c=>(c.innerText||'').trim());
                    if(btns.length<2) continue;
                    let q=''; let p=par;
                    for(let i=0;i<6&&p;i++){ const prev=p.previousElementSibling; if(prev&&prev.innerText&&prev.innerText.trim().length>5){q=prev.innerText.trim(); break;} const lab=p.querySelector('label,legend'); if(lab&&lab.innerText.trim().length>5){q=lab.innerText.trim(); break;} p=p.parentElement; }
                    const pressed=[...par.children].some(c=>c.getAttribute('aria-pressed')==='true'||c.getAttribute('aria-checked')==='true'||/selected|active|checked/.test(c.className));
                    par.setAttribute('data-applyq', String(out.length));
                    out.push({q:q.replace(/\s+/g,' ').replace(/[✱*]/g,'').trim(), opts:btns, pressed});
                  }
                  return out; }""")
                for gi,g in enumerate(groups):
                    if g["pressed"]: continue
                    pref=None
                    for k,v in extra.items():
                        if k.lower() in g["q"].lower(): pref=[v]; break
                    pref=pref or pick(g["q"],CHOICE_RULES)
                    if pref==["__ASK__"] or not pref:
                        if g["q"]: report["unanswered"].append({"type":"buttons","label":g["q"][:160],"options":g["opts"][:8]})
                        continue
                    done=None
                    for pv in pref:
                        for o in g["opts"]:
                            if _match(o,pv):
                                await page.locator(f'[data-applyq="{gi}"] > *:has-text("{o}")').first.click(timeout=3000); done=o; break
                        if done: break
                    report["chosen"][g["q"][:60]]=done
                    if not done: report["unanswered"].append({"type":"buttons","label":g["q"][:160],"options":g["opts"][:8]})
            except Exception as e: report["chosen"]["_buttons_err"]=str(e)[:120]
            cbs=page.locator('input[type="checkbox"]'); n=await cbs.count()
            boxes=[]   # (handle, label, group key, question) for every visible, unchecked box
            for i in range(n):
                h=cbs.nth(i)
                try:
                    if await h.is_checked(): continue
                    lab=await label_of(h)
                    if not await h.is_visible() and not lab: continue   # hidden custom-styled boxes (Wellfound) are fine when they carry a label
                    if re.search(r"pronoun|newsletter|marketing|updates|subscribe|text message|sms",lab,re.I): continue
                    grp=await h.evaluate(r"""(el)=>{const fs=el.closest('fieldset,[role=group]'); let n=(el.getAttribute('name')||'').replace(/\[\d+\]$/,'');
                        if(!fs&&!n&&el.id){n='id:'+el.id.replace(/(--|-|_)\d+$/,'').replace(/\[\d+\]$/,'');}   // Wellfound: options share an id prefix, no name/fieldset
                        let q=''; if(fs){const l=fs.querySelector('legend,.application-label,[class*=label]'); q=l?l.innerText:'';}
                        if(!q){let p=el.parentElement; for(let i=0;i<9&&p;i++){const prev=p.previousElementSibling; if(prev&&prev.innerText){const t=prev.innerText.trim(); if(t.length>3&&t.length<300&&/\?|select|choose|which|apply|[*✱]$|pronoun|gender|ethnic|race|veteran|disab|hear about|source/i.test(t)){q=t;break;}} p=p.parentElement;}}
                        return [fs?('fs:'+(fs.id||q||n)):n, q.replace(/\s+/g,' ').replace(/[✱*]/g,'').trim()];}""")
                    boxes.append((h,lab,grp[0] or f"cb{i}",grp[1]))
                except Exception: pass
            done_groups=set(); ov_groups=set()   # ov_groups: groups fully answered from a per-item "answers" override below
            for h,lab,gk,q in boxes:
                try:
                    if gk in ov_groups: continue   # a later member of an override-answered group: never re-touch it (e.g. via the agree/privacy regex)
                    members=[b for b in boxes if b[2]==gk]
                    if re.search(r"personally (completed|filled|prepared|written|wrote) (out )?(this|the|my) (application|form)|completed (this|the) application (myself|personally|on my own)|(filled|written) (out )?(this|the) application (myself|personally)|(completed|submitted) by (me|the candidate) (personally|alone)",lab,re.I): report["unanswered"].append({"type":"checkbox","label":lab[:160],"note":"personal certification left for the applicant","keep":True}); continue
                    if re.search(r"non-?compete|non-?solicit|financial interest|conflict of interest|relatives?\b|related to|family member|government official|convicted|felony|i am (currently )?subject to|i (currently )?hold|i have (a|an) (current|existing|ongoing)|i (was|have been) (previously )?(employed|terminated)|debarred|sanction|export",lab,re.I):   # a disclosure statement ("I am subject to a non-compete", "I hold a financial interest"): never tick it
                        report["chosen"][lab[:60]]="left unticked (disclosure)"; continue
                    if re.search(r"i understand.{0,100}((5|five) days?|fully on-?site|100% (in[- ]?office|on-?site)|every (week)?day in (the )?office)",lab,re.I):   # a strict 5-day/fully-onsite acknowledgment: never tick (outside the applicant's hybrid-only rule)
                        report["chosen"][lab[:60]]="left unticked (strict 5-day onsite)"; continue
                    if re.search(_Q_ARB,lab,re.I) or re.search(_Q_ARB,q or "",re.I) or re.search(_ARB,await block_text(h),re.I):   # 2027-01-01: never accepted for the applicant
                        report["unanswered"].append({"type":"checkbox","label":lab[:160],"keep":True,"note":"arbitration or a waiver of legal rights: left for the applicant"}); continue
                    if re.search(_Q_COMMIT,lab,re.I) or re.search(_Q_COMMIT,((q or "")+" "+lab).strip(),re.I):
                        report["unanswered"].append({"type":"checkbox","label":lab[:160],"keep":True,"note":"a commitment only the applicant can make (NDA, repayment, minimum stay, biometric data, likeness, monitoring)"}); continue
                    if re.search(_Q_ESIGN,lab,re.I) or re.search(_Q_ESIGN,q or "",re.I):   # 2027-01-01: the form calls this box a signature: the applicant's own
                        if await may_sign(h,(q or "")+" "+lab,report): await tick(h); report["chosen"][lab[:60]]="signed"; continue   # only with the applicant's permission on file
                        report["unanswered"].append({"type":"checkbox","label":lab[:160],"note":"signature box: left for the applicant"}); continue
                    if re.search(r"^(?:i )?(?:still |currently |presently )*(?:work|employed) (?:here|there|at this|in this|for this)|^(?:this is )?(?:my )?(?:current|present) (?:role|position|job|employer|employment)\b|^to present$|^present$|i still work|i currently work",lab,re.I) and not re.search(r"agree|consent|acknowledge|certify|confirm|authori[sz]e|understand|privacy|terms",lab,re.I):   # 2027-01-02: the entry we give is Hyperion AI, which ended in June 2026; until now the box was ticked
                        report["chosen"][lab[:60]]="left unticked (Hyperion AI ended 06/2026)"; continue
                    if re.search(r"agree|acknowledge|consent|certify|confirm|\battest\b|\bauthorize\b|privacy|terms|policy|accurate|true|^accept\*?$|i accept|\bi understand\b"
                                 r"|tools assist our recruit|do not replace human judgment|(use of |uses? |may use )ai (tools )?(in|during|for|to assist) (the |our |its )?(hiring|recruit|application|screening)|ai (tools|technolog(y|ies)) (may be|are|is) used",lab,re.I):   # employer's AI-in-hiring process acknowledgment (Lever): accepted, like its dropdown form; "I understand ... N days a week in office" (Bay hybrid, <=4 days) accepted
                        await tick(h); report["chosen"][lab[:60]]="checked"; continue
                    if len(members)>1:
                        # a pick-list rendered as checkboxes (e.g. "How did you hear about us?"): tick exactly one option
                        if gk in done_groups: continue
                        done_groups.add(gk)
                        if not q and any(re.search(r"he/him|she/her|they/them",b[1],re.I) for b in members): q="Preferred pronouns"   # pronoun pick-list without a captured heading
                        # a per-item "answers" override naming this group (by its question, or its option texts when no heading was captured): tick exactly the options it lists
                        ov=None
                        for k,v in extra.items():
                            if isinstance(v,str): v=[v]   # a single answer is a one-option list
                            if isinstance(v,list) and v and (k.lower() in (q+" "+lab).lower() or k.lower() in " ".join(b[1] for b in members)[:200].lower()): ov=v; break
                        if ov:
                            ov_groups.add(gk); mem=[b[1] for b in members]; ticked=[]
                            for pv in ov:
                                bi=best_index(mem,str(pv))
                                if bi is None: bi=next((j for j,t in enumerate(mem) if t and (str(pv).lower() in t.lower() or t.strip().lower() in str(pv).lower())),None)
                                if bi is None: bi=next((b for a in PREF_ALIASES.get(str(pv).lower().strip(),[]) for b in [best_index(mem,a)] if b is not None),None)   # "United States" ticks a box labeled "US"
                                if bi is not None and mem[bi][:40] not in ticked:
                                    try: await tick(members[bi][0]); ticked.append(mem[bi][:40])
                                    except Exception: pass
                            report["chosen"][(q or lab)[:60]]=", ".join(ticked)
                            if not ticked: report["unanswered"].append({"type":"checkbox","label":(q or lab)[:160],"note":"override matched no option","options":mem[:8]})
                            continue
                        ks=tick_set(q or lab,[b[1] for b in members])   # 2026-12-31: 'select all that apply': every option that is true for the applicant, nothing else
                        if ks is not None:
                            ticked=[]
                            for k in ks:
                                try: await tick(members[k][0]); ticked.append(members[k][1][:40])
                                except Exception: pass
                            if ticked: report["chosen"][(q or lab)[:60]]=", ".join(ticked)
                            else: report["unanswered"].append({"type":"checkbox","label":(q or lab)[:160],"note":"select all that apply: none of the options is on file","options":[b[1] for b in members][:8]})
                            continue
                        is_src=bool(HEAR_Q.search(q+" "+lab) or re.search(r"how did you find",q+" "+lab,re.I))
                        want=pick(q or lab,CHOICE_RULES) or (["LinkedIn","Job Board","Online Job Board","Social Media","Other"] if is_src else None)
                        if not want or want==["__ASK__"]: continue   # no rule for this question: leave it for the applicant, never guess
                        if "wellfound" in report["ats"].lower() and re.search(r"hear|learn about|find out|(?<!open[- ])(?<!data )\bsource\b(?! (?:code|control|of (?:truth|funds|income)))",q or lab,re.I): want=["Wellfound","AngelList","Wellfound (AngelList)","Other","Job board"]+want   # applying through Wellfound: say so, else Other
                        if re.search(r"hear|learn about|find out|(?<!open[- ])(?<!data )\bsource\b(?! (?:code|control|of (?:truth|funds|income)))",q or lab,re.I): members=[b for b in members if not HEAR_BAD.search(b[1])] or members   # never claim a referral, an event or a recruiter as the source (LinkedIn is the real source)
                        choice=None
                        for pv in want:
                            bi=best_index([b[1] for b in members],pv)
                            if bi is not None: choice=members[bi]; break
                        if not choice and is_src:
                            choice=next((b for b in members if re.search(r"other",b[1],re.I)),members[0])
                        if choice: await tick(choice[0]); report["chosen"][(q or lab)[:60]]=choice[1][:60]
                    elif await is_required(h):
                        # a per-item "answers" override naming this lone box ticks it; otherwise never tick it blind
                        if any(k.lower() in lab.lower() and str(v).lower() in ("check","checked","yes","true") for k,v in extra.items() if isinstance(v,(str,bool))):
                            await tick(h); report["chosen"][lab[:60]]="checked (override)"
                        else: report["unanswered"].append({"type":"checkbox","label":lab[:160]})
                except Exception: pass
            answered={k.lower()[:40] for k,v in report["chosen"].items() if v} | {k.lower()[:40] for k in report["filled"].keys()}
            seen=set(); uu=[]
            for u in report["unanswered"]:
                if u["label"] in seen: continue
                if u.get("keep"): seen.add(u["label"]); uu.append(u); continue   # e.g. education dates: same label as the filled employment dates
                if u["label"].lower()[:40] in answered: continue
                seen.add(u["label"])
                try:   # a conditional question may have disappeared after another answer (e.g. race after "decline" on Hispanic)
                    if not await page.evaluate(STILL_VISIBLE_JS,u["label"]): continue
                except Exception: pass
                uu.append(u)
            report["unanswered"]=uu
            if not CUR_JOB.get("arb_ok"):   # 2027-01-01: the whole form once more: arbitration or a waiver anywhere in it stops the application until it has been read (queue key arb_ok releases it)
                try: _ft=re.sub(r"\s+"," ",await page.evaluate("()=>{const f=document.querySelector('#application-form,#application_form,form[id*=application],form[class*=application],form'); return f?(f.innerText||''):'';}"))
                except Exception: _ft=""
                _am=re.search(_ARB,_ft,re.I)
                if _am: report["arbitration_text"]=_ft[max(0,_am.start()-300):_am.end()+300]; report["unanswered"].append({"type":"terms","label":"the form mentions arbitration or a waiver of legal rights: "+_ft[max(0,_am.start()-60):_am.end()+60]})
            await page.wait_for_timeout(800)
            await page.screenshot(path=f"{OUT}/{tag}_filled.png",full_page=True)
            cap=await page.evaluate("()=>!!document.querySelector('iframe[src*=hcaptcha], iframe[src*=recaptcha], [data-sitekey]')")
            report["captcha_present"]=cap
            if ASSIST:
                # the applicant submits: fill everything, bring the window forward, wait for the site's confirmation
                who=f"{company or ''} - {jtitle or tag}".strip(" -")
                todo="; ".join((u.get("label") or "")[:70] for u in report["unanswered"])
                print(f"ASSIST {tag}: form filled for {who}. Review it in the browser window"+(f" and answer: {todo}" if todo else "")+f", then click Submit yourself. Waiting up to {ASSIST_WAIT//60} min (close the tab to skip).",flush=True)
                if platform.system()=="Darwin":
                    try:
                        import subprocess
                        subprocess.run(["osascript","-e",'display notification "Review the form and click Submit" with title "Ready: '+re.sub(r'[\"\\\\]','',who)[:60]+'" sound name "Glass"'],timeout=5)
                    except Exception: pass
                try: await page.bring_to_front()
                except Exception: pass
                sm=None; t0=time.time(); body=""
                while time.time()-t0<ASSIST_WAIT:
                    await asyncio.sleep(3)
                    try: body=await body_text(page); url_now=page.url
                    except Exception: break   # the applicant closed the tab: skip this job
                    sm=re.search(r"thank you for (applying|your application|submitting|your interest|sharing)|thanks for applying|application (has been |was |is )?(submitted|received|sent|in\b|complete)|we('ve| have) received your application|successfully submitted|you're all set",body,re.I)
                    if not sm and re.search(r"/confirmation\b",url_now): sm=re.search(r"\S.{0,60}",body)
                    if sm: break
                report["assist"]=True; report["submitted"]=bool(sm)
                report["result"]=("Submitted by the applicant in assist mode: "+sm.group(0)) if sm else "NOT SUBMITTED: assist mode - not submitted (skipped or timed out)"
                if not sm and re.search(r"possible spam|flagged as (possible )?spam|pause browser extensions|different (network )?connection instead",body,re.I): report["spam_blocked"]=True
            elif submit and not report["unanswered"]:
                net=[]
                if ats=="lever":   # diagnostics: Lever's submit POST and its answer (a silent failure shows here)
                    async def _resp(r):
                        try:
                            if r.request.method in ("POST","PUT") and re.search(r"lever\.co|hcaptcha",r.url): net.append({"url":r.url[:140],"status":r.status,"body":(await r.text())[:300]})
                        except Exception: pass
                    page.on("response", lambda r: asyncio.ensure_future(_resp(r)))
                cands=page.locator('button:has-text("Send application"), button#btn-submit, button[type="submit"], input[type="submit"], button:has-text("Submit application"), button:has-text("Submit Application"), button:has-text("Submit")')
                btn=None
                for i in range(await cands.count()):
                    c=cands.nth(i)
                    try:
                        if await c.is_visible() and re.search(r"submit|apply|send",(await c.inner_text()) or (await c.get_attribute("value")) or "submit",re.I): btn=c; break
                    except Exception: pass
                if btn is None:
                    if re.search(r"job board you were viewing is no longer active|job you requested was not found|Job not found|can.t find that page|could not find that page|Page not found|job (you are looking for )?(is )?no longer (open|available)|position (has been )?(filled|closed)",await body_text(page),re.I):
                        report["result"]="NOT SUBMITTED: job closed (board or posting no longer active)"
                        json.dump(report,open(f"{OUT}/{tag}_report.json","w"),indent=1); await page.close(); return report
                    raise RuntimeError("no visible submit button")
                baseline=()
                if ats=="greenhouse" and outlook_cfg():
                    op=await outlook_page()
                    if op: baseline=tuple(await outlook_codes(op))   # codes already in the inbox before this submission
                CODE_BOXES='input[autocomplete="one-time-code"]:visible, [class*="security-code"] input:visible, [class*="securityCode"] input:visible, input[name*="security_code"]:visible'
                for attempt in range(2):
                    await btn.scroll_into_view_if_needed()
                    try: await btn.click(timeout=10000)
                    except Exception:
                        # a disabled submit button usually means the form was already sent and the code prompt is up
                        body0=await body_text(page)
                        if not re.search(r"verification code|security code",body0,re.I): await btn.click(timeout=10000,force=True)
                    for _w in range(15):   # let the submission settle (Greenhouse shows a spinner): stop when a code prompt, confirmation, success text or error appears
                        await page.wait_for_timeout(3000)
                        body=await body_text(page)
                        if re.search(r"verification code|security code|confirm you.re a human|thank you for|thanks for|application (has been |was |is )?(submitted|received|sent|in\b)|good news|/confirmation",body+" "+page.url,re.I) or await page.locator(CODE_BOXES).count() or await page.locator('[class*=error]:visible, [role=alert]:visible, [aria-invalid=true]').count(): break
                    body=await body_text(page)
                    if re.search(r"verification code|security code|confirm you.re a human",body,re.I) or await page.locator(CODE_BOXES).count():
                        if await enter_email_code(page,report,baseline):
                            await page.wait_for_timeout(800)
                            try: await btn.click(timeout=10000)
                            except Exception:
                                b2=page.locator('button[type="submit"]:visible, button:has-text("Submit application"):visible').first; await b2.click(timeout=10000)
                            _code_err=None
                            for _w in range(20):   # the submit spinner can run for a while after the code: wait for a confirmation, the code step going away, or an error shown at the code field. Riot/Machinify (Oct 16): a break on words in the page's fine print read the form before the confirmation loaded, though both applications went through
                                await page.wait_for_timeout(3000)
                                body=await body_text(page)
                                if re.search(r"/confirmation\b",page.url) or re.search(r"thank you for (applying|your application|submitting|your interest)|thanks for applying|application (has been |was )?(submitted|received)|we('ve| have) received your application|successfully submitted",body,re.I): break
                                try:
                                    if not await page.locator(CODE_BOXES).count() and not re.search(r"enter the \d+-character code|verification code was sent",body,re.I): break
                                    _code_err=await page.evaluate("()=>[...document.querySelectorAll('[class*=error], [role=alert], [aria-live]')].map(e=>(e.innerText||'').trim()).filter(t=>/code/i.test(t)&&/invalid|incorrect|expired|match|try again|wrong/i.test(t)&&t.length<300).slice(0,2).join(' | ')")
                                except Exception: _code_err=None
                                if _code_err: break
                            if _code_err: report.setdefault("errors",[]).append("verification code rejected: "+_code_err[:160])
                    # Greenhouse's uploader occasionally drops the file ("Cannot read properties of undefined (reading 'uploadFile')"): re-attach and submit once more
                    errs0=await page.evaluate("()=>[...document.querySelectorAll('[class*=error], [role=alert]')].map(e=>e.innerText.trim()).filter(Boolean).slice(0,8)")
                    if attempt==0 and any(re.search(r"uploadFile|Resume/CV is required",e) for e in errs0):
                        try:
                            await page.locator('input[type="file"]').first.set_input_files(resume_for(jtitle),timeout=15000); await page.wait_for_timeout(6000)
                            report.setdefault("notes",[]).append("resume re-attached after uploader error"); continue
                        except Exception: pass
                    break
                if net: report["net"]=net[-8:]
                sm=re.search(r"thank you for (applying|your application|submitting|your interest|sharing)|thanks for applying|application (has been |was |is )?(submitted|received|sent|in\b|complete)|we('ve| have) received your application|successfully submitted|you're all set|task complete|good news",body,re.I)
                if re.search(r"/confirmation\b",page.url) and re.search(r"upstream (request failed|connect error)|bad gateway|service unavailable|gateway time-?out|\b50[234]\b",body[:400],re.I):
                    # the confirmation page itself failed to render (proxy/CDN hiccup): reload it once to read the real confirmation
                    try:
                        await page.reload(wait_until="domcontentloaded",timeout=45000); await page.wait_for_timeout(4000); body=await body_text(page)
                        sm=re.search(r"thank you for (applying|your application|submitting|your interest|sharing)|thanks for applying|application (has been |was |is )?(submitted|received|sent|in\b|complete)|we('ve| have) received your application",body,re.I)
                    except Exception: pass
                    if not sm: report["confirmation_page_error"]=True
                if not sm and re.search(r"/confirmation\b",page.url) and not report.get("confirmation_page_error"): sm=re.search(r"\S.{0,60}",body)   # Greenhouse confirmation page URL
                if ats=="wellfound":   # success = the apply modal is gone (or says sent) and no question is still flagged required
                    modal_gone=(await page.locator('button:has-text("Send application")').count())==0
                    sm=(re.search(r"application (has been )?sent|Applied",body,re.I) or re.search(r"\S.{0,60}",body)) if (modal_gone or re.search(r"application (has been )?sent",body,re.I)) and not re.search(r"This question is required",body) else None
                errs=await page.evaluate("()=>[...document.querySelectorAll('[class*=error], [role=alert], .invalid-feedback, [aria-invalid=true], [class*=correction]')].map(e=>e.innerText.trim()).filter(Boolean).slice(0,8)")
                m=re.findall(r"Missing entry for required field:\s*([^\n]+)",body)
                if m: errs=errs+[f"missing: {x.strip()}" for x in m]
                still_code=await page.locator(CODE_BOXES).count()
                if not still_code and re.search(r"enter the \d+-character code|security code field|verification code was sent",body,re.I) and re.search(r"submit application",body,re.I): still_code=1   # Brandt (Oct 10): the code boxes use another markup; the form was still up but 'application in' matched the fine print
                ok=bool(sm) and not still_code and not any(re.search(r"required|invalid|correct|missing",e,re.I) for e in errs)
                if still_code and not ok: errs.append("still on the security-code step")
                report["submitted"]=ok; report["result"]=((sm.group(0)+" … ") if sm else "")+body[-450:].replace("\n"," | "); report["errors"]=errs; report["final_url"]=page.url
                if not ok and report.get("code_entered") and still_code and not any("verification code rejected" in e for e in errs):   # the code went in and the form was resubmitted but the page never moved on: Greenhouse often sends the confirmation anyway (Riot, Machinify Oct 16), so it is never retried and counts only after a confirmation email
                    report["submitted"]=True; report["uncertain_code_step"]=True; report["result"]="UNCERTAIN: security code entered and resubmitted but the page still shows the code step; counted only after a confirmation email"
                if report.get("confirmation_page_error") and not ok:   # redirected to /confirmation but the page never rendered: never retried (it may have gone through), never counted
                    report["submitted"]=True; report["result"]="UNCERTAIN: redirected to the Greenhouse confirmation URL but the confirmation page failed to load; counted only after a confirmation email"
                if not ok and re.search(r"possible spam|flagged as (possible )?spam|pause browser extensions|pause ad ?blockers|different (network )?connection instead|could not verify|verify you are (a )?human",body,re.I):
                    report["result"]="NOT SUBMITTED: blocked by the site's spam check - apply by hand"; report["spam_blocked"]=True
                await page.screenshot(path=f"{OUT}/{tag}_after.png",full_page=True)
            elif submit and any(re.search(r"update your location preferences|^i am currently in",u.get("label",""),re.I) for u in report["unanswered"]):
                report["result"]="NOT SUBMITTED: location restricted by employer (location picker offers no US option)"
            elif submit: report["result"]="NOT SUBMITTED: unanswered required questions"
        except Exception as e:
            report["result"]=f"ERROR {type(e).__name__}: {str(e)[:300]}"
            try: await page.screenshot(path=f"{OUT}/{tag}_error.png",full_page=True)
            except Exception: pass
        json.dump(report,open(f"{OUT}/{tag}_report.json","w"),indent=1)
        await page.close()
        return report
asyncio.run(run())
