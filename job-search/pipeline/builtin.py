"""builtin.py <tag> [paths] -> Built In job cards from the last day, screened, then each survivor's job page (rebuilt 2026-11-28).

Listing pages (public, never signed in): https://builtin.com/jobs/<path>?daysSinceUpdated=1&page=N for paths such as
remote/dev-engineering/expert-leader (default set below; Bay Area = builtin.com/jobs/hybrid/national/... is not used:
Built In SF pages are https://www.builtinsf.com/jobs/<category>/<level>). Cards give id, title, company, location;
cards pass harvest.py's title rules and gates.allow, then the job page's JobPosting JSON-LD gives datePosted,
location requirements, pay and the employer's site. Rows -> <scratchpad>/harvest/bi_<tag>.json. Seen card ids are kept
in bi_seen.json (repo) so a row is screened once. Sequential, 2 s apart; the first refusal pauses the host 1 h (applicant 2026-12-14: "Do not pause anything")."""
import json, os, re, sys, time, html, urllib.request, urllib.error, urllib.parse
import never_hosts; never_hosts.stop("builtin.com")   # 2026-12-30
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest"); os.makedirs(OUTD, exist_ok=True)
tag = sys.argv[1]
PATHS = (sys.argv[2].split(",") if len(sys.argv) > 2 else
         ["https://builtin.com/jobs/remote/dev-engineering/expert-leader", "https://builtin.com/jobs/remote/data-analytics/expert-leader",
          "https://builtin.com/jobs/remote/dev-engineering/senior", "https://www.builtinsf.com/jobs/dev-engineering/expert-leader",
          "https://www.builtinnyc.com/jobs/dev-engineering/expert-leader",
          "https://www.builtinsf.com/jobs/dev-engineering/senior",
          # 2026-12-12 Built In lane: AI & ML is its own category (not under dev-engineering); NYC through /jobs/hybrid/ only
          "https://builtin.com/jobs/remote/ai-machine-learning/senior", "https://builtin.com/jobs/remote/ai-machine-learning/expert-leader",
          "https://www.builtinsf.com/jobs/ai-machine-learning/senior", "https://www.builtinsf.com/jobs/ai-machine-learning/expert-leader",
          "https://www.builtinnyc.com/jobs/hybrid/ai-machine-learning/senior", "https://www.builtinnyc.com/jobs/hybrid/dev-engineering/senior",
          "https://www.builtinnyc.com/jobs/ai-machine-learning/expert-leader",   # 2026-12-18 Built In lane: NY AI/ML leadership in any work mode (was not read at all)
          # 2026-12-13 applicant: product management is in scope (Built In lane: product listings)
          "https://builtin.com/jobs/remote/it/expert-leader",   # 2026-12-23 Built In lane: "it" is Built In's all-category leadership list; leadership filed under platform / systems / data engineering never appears in dev-engineering
          "https://www.builtinsf.com/jobs/data-analytics/expert-leader", "https://www.builtinnyc.com/jobs/data-analytics/expert-leader",   # 2026-12-30: SF and NYC data leadership (the remote list brought a Director, Data role)
          "https://builtin.com/jobs/remote/product-management/senior", "https://builtin.com/jobs/remote/product-management/expert-leader",
          "https://www.builtinsf.com/jobs/product-management/senior", "https://www.builtinsf.com/jobs/product-management/expert-leader",
          "https://www.builtinnyc.com/jobs/hybrid/product-management/senior", "https://www.builtinnyc.com/jobs/product-management/expert-leader",   # 2026-12-18: NY leadership counts in any work mode, so the all-mode leader list (it includes hybrid)
          # 2026-12-19: the 7 Florida listings ("?state=Florida") were removed: builtin.com robots.txt disallows "*?state=" (Florida roles still arrive via remote / national listings and other sources)
          ])   # 2026-12-10 applicant: "Aggressively keep applying all SF Roles, Senior Roles"   # 2026-12-10: applicant rule (Dec 9-10) - New York HYBRID roles count (robots.txt allows /jobs/<category>/<level>?daysSinceUpdated=..&page=..)
MAXPAGES = int(os.environ.get("BI_PAGES", "3"))
DAYS = os.environ.get("BI_DAYS", "1")   # "0" = widest window: daysSinceUpdated=30 (2026-12-03: robots.txt disallows "*?page=", so pages always carry daysSinceUpdated first)
LEAD = re.compile(r"\b(chief product|cpo|cto|chief (technology|technical|ai|artificial intelligence|architect\w*)\b|head of|vp|v\.p\.|vice president|svp|evp|director|engineering manager|manager,? (of )?(\w+ ){0,2}engineering|engineering lead(er)?)\b", re.I) if os.environ.get("BI_LEAD") else None   # leadership-only sweep
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}
BLK = os.path.join(HERE, "blocks.json"); SEEN = os.path.join(HERE, "bi_seen.json")
try: BLOCKS = json.load(open(BLK))
except Exception: BLOCKS = {}
def save_block(key, val):   # merge-on-write: other sweeps may have written blocks.json since this one started
    try: cur = json.load(open(BLK))
    except Exception: cur = {}
    cur[key] = val; BLOCKS[key] = val; (json.dump(cur, open(BLK + ".tmp%d" % os.getpid(), "w"), indent=1), os.replace(BLK + ".tmp%d" % os.getpid(), BLK))   # 2026-12-18: atomic (a reader never sees a half-written file)
try: seen = set(json.load(open(SEEN)))
except Exception: seen = set()
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS", "USOK", "BAY", "US_CITY", "STAFF", "FRONTIER", "FIN", "EAST", "NOT_HERE", "NY_LEAD", "STRICT5"):
    exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
OLD = None
if os.environ.get("BI_RESCREEN"):
    OLD = {"re": re}; _o = open(os.environ["BI_RESCREEN"]).read()
    for nm in ("ENG", "LEVEL", "NO"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", _o, re.M).group(0), OLD)
REFUSED = set()
FLORIDA = re.compile(r"\bflorida\b|(?-i:\bFL\b)|miami|fort lauderdale|ft\.? lauderdale|boca raton|\btampa\b|\borlando\b|jacksonville, ?(fl|florida)|west palm beach|palm beach|st\.? petersburg, ?(fl|florida)|coral gables|\bdoral\b|tallahassee|sarasota|naples, ?(fl|florida)|delray beach|aventura|pompano beach|lake mary|clearwater|fort myers|boynton beach|(hollywood|sunrise|weston|plantation|jupiter|melbourne|gainesville), ?(fl|florida)", re.I)   # same as harvest.py loc_ok (2026-12-18)
# 2026-12-22 ~05:50Z applicant: "Only NYC, SF, Nothing else" + "Fully Remote ofcourse" -> Florida is out again (remote US, SF Bay Area and New York only); set True to restore the 2026-12-17 Florida rule
FLORIDA_OK = False
def get(u):
    h = urllib.parse.urlsplit(u).hostname
    if h in REFUSED or time.time() < float(BLOCKS.get(h, {}).get("until", 0)): return None
    # 2026-12-09: Built In's city sites (www.builtinsf.com ...) are the same service: a builtin.com pause covers them too
    # 2026-12-19 builtin lane: a refusal from ANY Built In host (builtin.com / www.builtinsf.com / www.builtinnyc.com) stops them all for the rest of the run (brief: stop at the first refusal)
    if re.search(r"(^|\.)builtin[a-z]*\.com$", h or "") and (any(re.search(r"(^|\.)builtin[a-z]*\.com$", x or "") for x in REFUSED) or time.time() < float(BLOCKS.get("builtin.com", {}).get("until", 0))): return None
    time.sleep(float(os.environ.get("BI_GAP") or 2))
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30) as r: return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            REFUSED.add(h); save_block(h, {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}); print("  REFUSED", e.code, h, "- paused 1 h")
        return None
    except Exception: return None
def txt(x): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()

cards, why = {}, {}
def W(k): why[k] = why.get(k, 0) + 1
for base in PATHS:
    for p in range(1, MAXPAGES + 1):
        h = get(f"{base}{'&' if '?' in base else '?'}daysSinceUpdated={DAYS if DAYS != '0' else '30'}&page={p}")
        if not h: break
        parts = re.split(r'(?=<div[^>]+id="job-card-\d+")', h)[1:]
        if not parts: break
        n0 = len(cards)
        for c in parts:
            m = re.search(r'id="job-card-(\d+)"', c); link = re.search(r'href="(/job/[^"]+/(\d+))"', c)
            if not m or not link: continue
            jid = link.group(2)
            title = txt((re.search(r'data-id="job-card-title"[^>]*>(.*?)</a>', c, re.S) or re.search(r'<h2[^>]*>(.*?)</h2>', c, re.S) or [None, ""])[1])
            co = txt((re.search(r'data-id="company-title"[^>]*>(.*?)</a>', c, re.S) or re.search(r'<span[^>]*company[^>]*>(.*?)</span>', c, re.S) or [None, ""])[1])
            host = urllib.parse.urlsplit(base).scheme + "://" + urllib.parse.urlsplit(base).hostname
            wpm = re.search(r">\s*(Remote|Hybrid|In-Office)\s*<", c)   # 2026-12-10: the card's workplace label (Built In NYC: Remote / Hybrid / In-Office)
            cards.setdefault(jid, {"id": jid, "title": title, "company": co, "url": host + link.group(1), "list": base, "wp": wpm.group(1) if wpm else ""})
        if len(cards) == n0: break
print(f"cards {len(cards)} from {len(PATHS)} listings")
rows = []
for c in cards.values():
    if c["id"] in seen and not os.environ.get("BI_IGNORE_SEEN"):
        # 2026-12-29: BI_RESCREEN=<older harvest.py>: a card seen before is looked at again when today's title rules take a title the older ones dropped
        _t = c["title"] or ""
        if not (OLD and ns["ENG"].search(_t) and ns["LEVEL"].search(_t) and not ns["NO"].search(_t) and not (OLD["ENG"].search(_t) and OLD["LEVEL"].search(_t) and not OLD["NO"].search(_t))): W("seen before"); continue
    t, co = c["title"], c["company"]
    if not t or not co: W("unparsed card"); continue
    if LEAD and not LEAD.search(t): W("title (not leadership)"); continue   # left unmarked: the hourly sweep still screens it
    seen.add(c["id"])   # screened from here on (a job page that cannot be read is un-marked below and retried next run)
    if not ns["ENG"].search(t) or not ns["LEVEL"].search(t) or ns["NO"].search(t): W("title"); continue
    if ns["STAFF"].search(co): W("staffing"); continue
    ok, gw = g.allow(co, t, c["url"])   # company-level gates first; the in-run cap is checked once the job page passes
    if not ok: W("gate: " + gw.split("(")[0].strip()); continue
    h = get(c["url"])
    if not h: W("job page not read"); seen.discard(c["id"]); continue
    jp = None
    for b in re.findall(r'<script type="application/ld(?:\+|&#x2B;)json"[^>]*>(.*?)</script>', h, re.S):
        try:
            d = json.loads(b); d = d if isinstance(d, list) else d.get("@graph", [d])
            jp = next((x for x in d if isinstance(x, dict) and x.get("@type") == "JobPosting"), None) or jp
        except Exception: pass
    if not jp: W("no JobPosting data"); seen.discard(c["id"]); continue
    org = jp.get("hiringOrganization") or {}
    lr = jp.get("applicantLocationRequirements") or []; lr = lr if isinstance(lr, list) else [lr]
    jl = jp.get("jobLocation") or []; jl = jl if isinstance(jl, list) else [jl]
    locs = [x.get("name") or "" for x in lr] + [", ".join(filter(None, [(x.get("address") or {}).get(k) for k in ("addressLocality", "addressRegion", "addressCountry")])) for x in jl]
    remote = (jp.get("jobLocationType") or "") == "TELECOMMUTE"
    sal = jp.get("baseSalary") or {}; val = (sal.get("value") or {}) if isinstance(sal, dict) else {}
    pmax = val.get("maxValue") if isinstance(val, dict) else None
    if pmax and str(val.get("unitText") or "YEAR").upper() in ("HOUR", "DAY", "WEEK", "MONTH"): W("hourly / contract pay"); continue
    if pmax and float(pmax) < 1000: W("hourly / contract pay"); continue   # a bare 30-90 range is an hourly rate
    if pmax and str(val.get("unitText") or "YEAR").upper() == "YEAR" and float(pmax) < 180000: W("pay below floor"); continue
    if pmax and str(val.get("unitText") or "YEAR").upper() == "YEAR" and g.vp_pay_low(t, pmax): W("VP pay under $250K"); continue   # applicant 2026-12-18 ~10:10 PM PT
    s = " / ".join(l for l in locs if l)
    # 2026-12-10: New York HYBRID counts (applicant 2026-12-09 / 12-10: "No Full NY ONSITE Roles, Only Hybrid"); New Jersey and NY on-site stay out
    ny_hybrid = bool(re.search(r"new york|\bnyc\b|brooklyn|manhattan", s, re.I) and not re.search(r"new jersey|jersey city|hoboken|newark|, ?NJ\b", s, re.I)
                     and (c.get("wp") == "Hybrid" or re.search(r"\bhybrid (schedule|work|model|role|position|environment|arrangement)\b|\b[1-4] days (a|per) week in (the |our )?office", txt(jp.get("description")), re.I)))
    ny_lead = bool(re.search(r"new york|\bnyc\b|brooklyn|manhattan", s, re.I) and not re.search(r"new jersey|jersey city|hoboken|newark|, ?NJ\b", s, re.I) and ns["NY_LEAD"].search(jp.get("title") or t))   # applicant 2026-12-16 ~11:50 PM PT: "If a Leadership Role is in NY, it is okay" (on-site too)
    florida = FLORIDA_OK and bool(FLORIDA.search(s)) and not re.search(r"argentina|uruguay|buenos aires|montevideo", s, re.I)   # applicant 2026-12-17 ~6:10 PM PT: Florida in any work mode
    # 2026-12-22 applicant: New York and New Jersey count for senior titles in any work mode ("NJ is fine as long as senior level Roles";
    # "include ONSITE which is not strict 5 days or not mentioned"); only a posting that requires 5 days a week on site is out.
    nynj = bool(re.search(r"new york|\bnyc\b|brooklyn|manhattan|new jersey|jersey city|hoboken|newark|princeton|iselin|parsippany|weehawken|secaucus|morristown|whippany|piscataway|holmdel|basking ridge|berkeley heights|rutherford|, ?NJ\b", s, re.I))
    if not remote and not ns["BAY"].search(s) and not ny_hybrid and not ny_lead and not nynj and not florida: W("location: on-site / hybrid outside the Bay Area, New York and New Jersey"); continue
    if not remote and ns["STRICT5"].search(txt(jp.get("description"))): W("location: on site 5 days a week"); continue
    if remote and ns["NONUS"].search(s) and not ns["USOK"].search(s): W("location: non-US"); continue
    if re.search(r"support(ing)? (a|the|our) (large )?(federal|government|dod|va)\b|federal (government )?(client|contract|agency|program)|public trust|security clearance|\bts/sci\b|polygraph(?! protection act)", txt(jp.get("description")), re.I):
        W("federal contractor / clearance"); continue
    if ns["NOT_HERE"].search(txt(jp.get("description"))): W("location: posting excludes the Bay Area / California"); continue   # 2026-12-07 (Built In lane): LeadVenture "not open to candidates located in ... California"
    if re.search(r"\bwe('re| are) an? (digital |creative |software |development |dev |product |technology )?(agency|consultancy)\b|\bour client(s|'s|’s|s'|s’)? (e-?commerce )?(businesses|projects|engagements)\b|\bclient engagements?\b|staff augmentation", txt(jp.get("description")), re.I):
        W("agency / consulting delivery"); continue
    if (jp.get("datePosted") or "9999") < "2026-11-28" and not os.environ.get("HARVEST_ALL"): W("screened by the old pipeline"); continue   # the old Built In lane ran hourly until 03:43Z Nov 28
    ok, gw = g.allow(org.get("name") or co, jp.get("title") or t, c["url"], extra=rows)
    if not ok: W("gate (in-run cap): " + gw.split("(")[0].strip()); continue
    rows.append({"id": c["id"], "company": org.get("name") or co, "title": jp.get("title") or t, "builtin_url": c["url"], "company_site": org.get("sameAs") or org.get("url") or "",
                 "posted": jp.get("datePosted") or "", "remote": remote, "locs": locs, "pay": f"{val.get('minValue')}-{pmax}" if pmax else "",
                 "wp": c.get("wp") or "", "ny_hybrid": ny_hybrid, "jd": txt(jp.get("description"))[:3000]})
json.dump(sorted(seen), open(SEEN, "w"))
json.dump(rows, open(os.path.join(OUTD, f"bi_{tag}.json"), "w"), indent=0)
print(f"builtin {tag}: cards {len(cards)} | rows {len(rows)} | refused {sorted(REFUSED)} | dropped {dict(sorted(why.items(), key=lambda x: -x[1]))}")
for r in rows: print(f"  {r['posted'][:16]} | {r['company'][:26]:26} | {r['title'][:60]:60} | {'remote' if r['remote'] else ' / '.join(r['locs'])[:30]:30} | {r['pay'][:16]:16} | {r['company_site'][:40]} | {r['builtin_url']}")
