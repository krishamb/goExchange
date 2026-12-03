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
core = open(os.path.join(HERE, "core.js")).read()
generic = open(os.path.join(HERE, "generic.js")).read()
wfdata = open(os.path.join(HERE, "wf_data.js")).read()
wellfound = open(os.path.join(HERE, "wellfound.js")).read()
builtin = open(os.path.join(HERE, "builtin.js")).read()   # the Built In Click Run (2026-12-03)
ghrun = open(os.path.join(HERE, "ghrun.js")).read()   # the Greenhouse Click Run (2026-12-03)
gmailcode = open(os.path.join(HERE, "gmailcode.js")).read()   # Greenhouse security codes from the Gmail tab (2026-12-03)
# generic.js (fill only) runs on these ATS domains; frames are allowed so embedded forms (iCIMS, Greenhouse embeds) fill too -
# core.js still runs Ashby / Lever in the top window only
GENERIC_MATCH = ["https://jobs.smartrecruiters.com/*", "https://*.icims.com/*", "https://apply.workable.com/*", "https://*.bamboohr.com/*",
    "https://ats.rippling.com/*", "https://jobs.gem.com/*", "https://*.successfactors.com/*", "https://*.successfactors.eu/*",
    "https://*.sapsf.com/*", "https://*.sapsf.eu/*", "https://*.pinpointhq.com/*", "https://workforcenow.adp.com/*", "https://myjobs.adp.com/*",
    "https://*.teamtailor.com/*", "https://*.zohorecruit.com/*", "https://app.dover.com/*", "https://*.ultipro.com/*",
    "https://recruitingbypaycor.com/*", "https://www.recruitingbypaycor.com/*", "https://*.applytojob.com/*", "https://*.clearcompany.com/*",
    "https://www.comeet.com/*", "https://*.oraclecloud.com/*", "https://jobs.jobvite.com/*", "https://app.jobvite.com/*",
    "https://job-boards.greenhouse.io/*", "https://job-boards.eu.greenhouse.io/*", "https://boards.greenhouse.io/*", "https://boards.eu.greenhouse.io/*"]
matches = "".join(f"// @match        {m}\n" for m in GENERIC_MATCH)
ver = re.search(r"const VERSION = '([^']+)'", core).group(1)
header = f"""// ==UserScript==
// @name         Ashby filler (Ambarish)
// @namespace    https://github.com/krishamb/goExchange
// @version      {ver.replace('-', '.')}
// @description  Attaches your resume and answers Ashby and Lever application forms with your rules; on Wellfound it collects your job search and applies (Wellfound Click Run); on Built In it opens each Apply link and applies on Ashby / Lever (Built In Click Run); on Greenhouse it submits complete forms in a run (Greenhouse Click Run) and reads Greenhouse security codes from your Gmail tab; batch mode submits only fully answered forms. On SmartRecruiters, iCIMS, Workable, BambooHR, Greenhouse, Jobvite, Oracle and the other ATS sites below it only fills the form: you review, answer the rest and submit.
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
body = rules + "\n" + wfdata + "\n" + generic + "\n" + wellfound + "\n" + builtin + "\n" + ghrun + "\n" + gmailcode + "\n" + core
open(os.path.join(HERE, "ashby_fill.user.js"), "w").write(header + body)
open(os.path.join(HERE, "ashby_fill.js"), "w").write(body)
print(f"built {ver}: ashby_fill.user.js {len(header + body)//1024} KB, ashby_fill.js {len(body)//1024} KB")
