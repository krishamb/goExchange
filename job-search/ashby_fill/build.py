#!/usr/bin/env python3
"""Build the browser filler from tools/apply.py's rules + generic.js + core.js:
  ashby_fill.user.js  Tampermonkey/Violentmonkey userscript (fills automatically, runs category batches on Ashby / Lever;
                      on the other ATS domains below generic.js only fills - the applicant reviews and submits)
  ashby_fill.js       the same code for the "Fill Ashby" bookmarklet (loaded from jsDelivr)
usage: python3 build.py <profile.json> <answers.json>
       python3 build.py --reuse-rules   (no private files: keep the rules already exported in ashby_fill.js)
wellfound.js (the Wellfound Click Run, 2026-12-02) and wf_data.js (its rules / company gates, from ../pipeline/wf_data.py)
are built in after the rules; refresh wf_data.js first: python3 ../pipeline/wf_data.py
The applicant's email, phone and street address are NOT in the output (export_rules.py writes placeholders and refuses
to export them); the applicant types them once in the filler's Setup panel, which keeps them in their own browser."""
import os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
BRANCH = "claude/ai-founding-engineer-jobs-l1urgc"
RAW = f"https://raw.githubusercontent.com/krishamb/goExchange/{BRANCH}/job-search/ashby_fill/ashby_fill.user.js"
if sys.argv[1:2] == ["--reuse-rules"]:   # the private profile / answers files are not here: reuse the rules exported last time
    old = open(os.path.join(HERE, "ashby_fill.js")).read().split("\n")
    i = next(n for n, l in enumerate(old) if l.startswith("const AKF_RULES = "))
    rules = "\n".join(old[:i + 1]) + "\n"
else:
    rules = subprocess.run([sys.executable, os.path.join(HERE, "export_rules.py"), sys.argv[1], sys.argv[2]], capture_output=True, text=True, check=True).stdout
def jsre(p):   # export_rules.py's Python -> JavaScript regex source
    q = p.replace("(?P<", "(?<").replace("\\Z", "$").replace("\\A", "^")
    return re.sub(r"\(\?P=(\w+)\)", r"\\k<\1>", q).replace("(?i)", "")
def auth_rules():
    """tools/apply.py's work-authorization tables (WORKAUTH_TEXT / WORKAUTH_CHOICE: U.S. citizen, no sponsorship, status U.S.
    Citizen; applicant 2026-12-18) as AKF_AUTH, which core.js / generic.js try before AKF_RULES. They hold no private data, so
    every build refreshes them from apply.py, also with --reuse-rules (whose AKF_RULES line can be weeks older)."""
    import json
    src = open(os.path.join(os.path.dirname(HERE), "tools", "apply.py")).read()
    i = src.index("\n_WA_F="); g = {"re": re}
    exec(src[i:src.index("\nTEXT_RULES[:0]=WORKAUTH_TEXT", i)], g)
    for p, _ in g["WORKAUTH_TEXT"] + g["WORKAUTH_CHOICE"]:
        if re.search(r"[A-Z]", p): sys.exit("refusing: a WORKAUTH pattern has capitals (pick() would also try it on the original label): " + p[:80])
    out = {"TEXT_RULES": [[jsre(p), v] for p, v in g["WORKAUTH_TEXT"]], "CHOICE_RULES": [[jsre(p), v] for p, v in g["WORKAUTH_CHOICE"]],
           "EXPORTED": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}
    return ("/* work-authorization rules from tools/apply.py (WORKAUTH_TEXT / WORKAUTH_CHOICE), tried before AKF_RULES; no private data */\n"
            "const AKF_AUTH = " + json.dumps(out, ensure_ascii=False) + ";\n")
rules += auth_rules()
core = open(os.path.join(HERE, "core.js")).read()
generic = open(os.path.join(HERE, "generic.js")).read()
wfdata = open(os.path.join(HERE, "wf_data.js")).read()
wellfound = open(os.path.join(HERE, "wellfound.js")).read()
builtin = open(os.path.join(HERE, "builtin.js")).read()   # the Built In Click Run (2026-12-03)
ghrun = open(os.path.join(HERE, "ghrun.js")).read()   # the Greenhouse Click Run (2026-12-03)
gmailcode = open(os.path.join(HERE, "gmailcode.js")).read()   # Greenhouse security codes from the Gmail tab (2026-12-03)
amrun = open(os.path.join(HERE, "amrun.js")).read()   # the Apply Myself run (2026-12-28): the applicant submits, the next job opens by itself
# generic.js (fill only) runs on these ATS domains; frames are allowed so embedded forms (iCIMS, Greenhouse embeds) fill too -
# core.js still runs Ashby / Lever in the top window only
GENERIC_MATCH = ["https://jobs.smartrecruiters.com/*", "https://*.icims.com/*", "https://apply.workable.com/*", "https://jobs.workable.com/*", "https://*.bamboohr.com/*",
    "https://ats.rippling.com/*", "https://jobs.gem.com/*", "https://*.successfactors.com/*", "https://*.successfactors.eu/*",
    "https://*.sapsf.com/*", "https://*.sapsf.eu/*", "https://*.pinpointhq.com/*", "https://workforcenow.adp.com/*", "https://myjobs.adp.com/*",
    "https://*.teamtailor.com/*", "https://*.zohorecruit.com/*", "https://*.zohorecruit.eu/*", "https://*.zohorecruit.in/*", "https://app.dover.com/*", "https://*.ultipro.com/*",
    "https://recruitingbypaycor.com/*", "https://www.recruitingbypaycor.com/*", "https://*.applytojob.com/*", "https://*.clearcompany.com/*",
    "https://www.comeet.com/*", "https://*.oraclecloud.com/*", "https://jobs.jobvite.com/*", "https://app.jobvite.com/*",
    "https://job-boards.greenhouse.io/*", "https://job-boards.eu.greenhouse.io/*", "https://boards.greenhouse.io/*", "https://boards.eu.greenhouse.io/*",
    "https://*.myworkdayjobs.com/*", "https://*.myworkdaysite.com/*"]
matches = "".join(f"// @match        {m}\n" for m in GENERIC_MATCH)
ver = re.search(r"const VERSION = '([^']+)'", core).group(1)
header = f"""// ==UserScript==
// @name         Ashby filler (Ambarish)
// @namespace    https://github.com/krishamb/goExchange
// @version      {ver.replace('-', '.')}
// @description  Attaches your resume and answers Ashby and Lever application forms with your rules; on Wellfound it collects your job search and applies (Wellfound Click Run); on Built In it opens each Apply link and applies on Ashby / Lever (Built In Click Run); on Greenhouse it submits complete forms in a run (Greenhouse Click Run) and reads Greenhouse security codes from your Gmail tab; batch mode submits only fully answered forms. On Workday, SmartRecruiters, iCIMS, Workable, BambooHR, Greenhouse, Jobvite, Oracle and the other ATS sites below it only fills the form: you review, answer the rest and submit.
// @match        https://jobs.ashbyhq.com/*
// @match        https://jobs.lever.co/*
// @match        https://wellfound.com/*
// @match        https://builtin.com/*
// @match        https://www.builtin.com/*
// @match        https://mail.google.com/*
{matches}// @grant        GM_getValue
// @grant        GM_setValue
// @grant        GM_notification
// @grant        GM_addElement
// @run-at       document-idle
// @updateURL    {RAW}
// @downloadURL  {RAW}
// ==/UserScript==
"""
body = rules + "\n" + wfdata + "\n" + generic + "\n" + wellfound + "\n" + builtin + "\n" + ghrun + "\n" + gmailcode + "\n" + amrun + "\n" + core
open(os.path.join(HERE, "ashby_fill.user.js"), "w").write(header + body)
open(os.path.join(HERE, "ashby_fill.js"), "w").write(body)
print(f"built {ver}: ashby_fill.user.js {len(header + body)//1024} KB, ashby_fill.js {len(body)//1024} KB")
