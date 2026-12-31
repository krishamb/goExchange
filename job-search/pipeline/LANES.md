# Daily source lanes (applicant 2026-12-03)

**2026-12-30: the lanes vc, builtin, dice and ventureloop are OFF, and no lane reads LinkedIn, Teal, Y Combinator or the other sites blocked in never_hosts.py: their terms forbid
automated reading (RULES.md, entry of 2026-12-30 ~07:30Z). Before a new site: `python3 never_hosts.py <address>` and `python3 termscheck.py <host>`. This overrides the text below.**


Applicant, 2026-12-03 ~3:30 PM PT: "Run everything on separate Thread Daily Ashby list, Greenhouse, VC Boards, Dice,
Ventureloops, builtin, Lever" and "Also sweep and apply to fresh CTO, Head of Eng, VP, Managing Director PWC, Managing
Director, Senior Director, Director, Director of AI, Engineering Manager, Leader, Engineering Director Roles Automatically
in separate agent. If you cannot apply then give me new list across linkedin, indeed, other websites ... I prefer
automatically applying as much as possible".

The main session is the Greenhouse thread: it holds the private files (resumes, profile) and the Gmail security-code
relay, so it is the only place an application is submitted (tools/apply.py). Every other lane runs as its own background
agent started from the main session, once a day (and on request), and hands its results back as a file. Greenhouse-hosted
roles a lane finds go to the bot; Ashby / Lever roles go to the one-click file; everything else to the Apply Myself file.

## Rules for every lane agent
- Read pipeline/RULES.md first; it holds the screening rules (titles, exclusions, location, pay floor, robotics line,
  IT exclusion, gates) and the source rules. Applicant-named company lists: any open role, any posting age.
- Research only: never submit an application, never sign in anywhere, never solve a CAPTCHA or human check, never send,
  draft, label or modify email (Gmail is read-only), never follow job-alert tracking links.
- Before any request, check pipeline/blocks.json for a pause on that host. Stop at the first 401 / 403 / 406 / 429 / 503
  from a host, record a 24 h pause for it in blocks.json ({"until": <epoch>, "code": N, "at": "<UTC>", "note": "..."},
  merging into the file as it is on disk), and send that host nothing more.
- Never fetch these, not even one page (copy the list into every agent brief): indeed.com, theladders.com, glassdoor.com, jobright.ai,
  freehire.me, ventureloop.com, metacareers.com, careers.hadrian.io, careers.celesta.vc, the a16z / Consider boards, the seatgeek and
  spacexglobal Greenhouse boards, and any host paused in blocks.json. LinkedIn only
  through li.py (it enforces 2 requests / 24 h, 2 h apart). No full Greenhouse sweep (harvest.py ... greenhouse): the
  main session owns that clock; single Greenhouse job or board lookups at most one per 3 s. Ashby / Lever / other ATS
  lookups at most one per 2 s.
- Screen with gates: `GATES_NO_CAP=1 python3 gates.py "Company|Title"` (or gates.allow). The same role twice, a
  same-role rejection, interviewing / never-apply companies and the application-limit list stay blocked.
- Do not write rows.json, applied_gmail.json or interviewing.json, and do not commit or push: the main session routes
  rows and commits. A new tool a lane needs goes in pipeline/ (no personal data) and is reported for review.
- Output: <scratchpad>/lanes/<lane>_<YYYYMMDD>.json, a JSON list of rows
  {"route": "greenhouse_bot" | "one_click" | "apply_myself", "ats", "company", "title", "url", "location", "pay",
  "posted", "level", "note"}; greenhouse_bot rows carry https://job-boards.greenhouse.io/<board>/jobs/<id> URLs (resolve
  gh_jid links to the board and id). Leadership rows first. No personal data in any output.
- Final message: counts per route, the leadership roles found, hosts that refused, anything that needs the applicant.

## Lanes
- ashby: `python3 harvest.py a<MMDD> 7 ashby` (HARVEST_UNLEVELED=1), review every kept row by hand, route one_click.
- lever: `python3 harvest.py l<MMDD> 7 lever` (HARVEST_UNLEVELED=1), review, route one_click.
- vc: `GATES_NO_CAP=1 HARVEST_ALL=1 python3 getro.py v<MMDD> 1440` (about an hour; saves at the end), review; Greenhouse-hosted ->
  greenhouse_bot, Ashby / Lever -> one_click, others -> apply_myself.
- builtin: `GATES_NO_CAP=1 BI_DAYS=0 BI_LEAD=1 python3 builtin.py b<MMDD>L` (leadership, any age) and `GATES_NO_CAP=1 python3 builtin.py b<MMDD>` (GATES_NO_CAP=1, 2026-12-18: builtin.py marks a card seen before the gate, so a cap refusal would hide it from the hourly sweep for good)
  (IC, recent); resolve each to the employer's own posting (bi_resolve.py) and route by its ATS.
- dice: Dice Easy Apply needs the applicant's own Dice login, so no bot. Public, signed-out Dice search results only
  (check robots.txt first; leadership and Senior / Staff / Principal titles, remote US or Bay Area, posted in the last
  day); resolve each to the employer's own posting where one exists (Greenhouse -> greenhouse_bot), else apply_myself
  with the Dice link.
- ventureloop: one request to the public site; if it is up (not Cloudflare 521), read public leadership listings
  without signing in, resolve to employer postings, route by ATS; if down, report it.
- leadership: CTO, Head of Engineering, VP Engineering / AI, Managing Director (PwC included: applicant 2026-12-03),
  Senior Director, Director (Engineering / AI), Director of AI, Engineering Manager, Engineering Leader, Engineering
  Director. Sources: the latest Greenhouse raw file re-screened for these titles over 14 days with no requests
  (GATES_NO_CAP=1 HARVEST_FROM=<scratchpad>/harvest/<latest>_raw.json python3 harvest.py <tag> 14 greenhouse), oracle.py,
  sr.py, yc.py, feeds.py, li.py (one search when allowed), Gmail job-alert emails (Indeed, LinkedIn, Built In: read-only,
  resolve each role on the employer's own site, never the alert's tracking link), and workday.py with leadership phrases
  only after the myworkdayjobs.com pause has expired (PwC Managing Director roles in the Bay Area / remote US; Workday
  submission needs the applicant's Workday file, so those rows are apply_myself until it is provided).
- agentcos (one-off, 2026-12-03): the applicant's list of 35 AI-agent companies; find each employer's own ATS board
  (boards.json first, then slug probes), list every open role, screen, route by ATS.
- One page by hand: `python3 ../tools/getpage.py <address> <file> [sweep]` from pipeline/, never a bare curl (it checks the do-not-read list, robots.txt and the pauses first).
