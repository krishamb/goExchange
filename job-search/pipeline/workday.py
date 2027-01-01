"""workday.py <tag> [days=7] -> Workday career sites (rebuilt 2026-11-28).

Tenants: wd_tenants.json ({url, tenant, site, company}; rows with "skip" are left out; WD_ONLY=<tenant,...> limits the
run). For every tenant, one search per leadership / senior phrase through the public career-site JSON
  POST https://<tenant>.<wdN>.myworkdayjobs.com/wday/cxs/<tenant>/<site>/jobs  {"searchText": w, "limit": 20, "offset": 0, "appliedFacets": {}}
keeps postings whose "Posted ..." age is inside the window and whose titles pass harvest.py's rules and gates.allow;
each survivor's details (GET .../wday/cxs/<tenant>/<site><externalPath>) then give the start date (the employer publish
date governs), the locations, the remote type and the description (remote wording, pay). Remote US or SF Bay Area
only; stated pay maximum >= $180K. Rows are bot_hold rows for the Workday bot (rows.py format) in
<scratchpad>/harvest/wd_<tag>.json. Leadership phrases run first, so the 3-role cap keeps the senior-most roles.
Sequential, 2 s apart (WD_GAP). The 'myworkdayjobs.com' key in blocks.json pauses every tenant; the first 401 / 403 / 406 /
429 / 503 from any tenant pauses them all for 1 h (Workday tenants share one edge). WD_DAYS overrides the window
(WD_DAYS=1 for same-day re-sweeps)."""
import html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest"); os.makedirs(OUTD, exist_ok=True)
tag = sys.argv[1]; DAYS = float(os.environ.get("WD_DAYS") or (sys.argv[2] if len(sys.argv) > 2 else 7))
NOW = time.time(); CUT_DATE = time.strftime("%Y-%m-%d", time.gmtime(NOW - DAYS * 86400))
WORDS = (os.environ.get("WD_WORDS") or "chief|vice president|head of|director|principal|distinguished|architect|staff").split("|")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept": "application/json", "Content-Type": "application/json", "Accept-Language": "en-US"}
BLK = os.path.join(HERE, "blocks.json"); FAMILY = "myworkdayjobs.com"
try: BLOCKS = json.load(open(BLK))
except Exception: BLOCKS = {}
def save_block(key, val):
    try: cur = json.load(open(BLK))
    except Exception: cur = {}
    cur[key] = val; BLOCKS[key] = val; (json.dump(cur, open(BLK + ".tmp%d" % os.getpid(), "w"), indent=1), os.replace(BLK + ".tmp%d" % os.getpid(), BLK))   # 2026-12-18: atomic (a reader never sees a half-written file)
if NOW < float(BLOCKS.get(FAMILY, {}).get("until", 0)):
    raise SystemExit(f"workday: all tenants paused until {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(float(BLOCKS[FAMILY]['until'])))}")
FLORIDA_RX = re.compile(r"\bflorida\b|(?-i:,\s*FL\b)|(?-i:\bFL\s+\d{5}\b)|miami|fort lauderdale|ft\.? lauderdale|boca raton|\btampa\b|\borlando\b|jacksonville, ?(fl|florida)|west palm beach|palm beach|st\.? petersburg, ?(fl|florida)|coral gables|\bdoral\b|tallahassee|sarasota|naples, ?(fl|florida)|delray beach|aventura|pompano beach|lake mary|clearwater|fort myers|boynton beach|(hollywood|sunrise|weston|plantation|jupiter|melbourne|gainesville), ?(fl|florida)", re.I)   # 2026-12-18: same as harvest.py loc_ok (applicant: Florida in any work mode)
# 2026-12-22 ~05:50Z applicant: "Only NYC, SF, Nothing else" + "Fully Remote ofcourse" -> Florida is out again (remote US, SF Bay Area and New York only); set True to restore the 2026-12-17 Florida rule
FLORIDA_OK = False
NOT_FL = re.compile(r"argentina|uruguay|buenos aires|montevideo|russia", re.I)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS", "USOK", "BAY", "US_CITY", "STAFF", "FRONTIER", "FIN", "EAST", "NY_LEAD", "STRICT5"):
    exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
exec(src[src.index("def pay_max("):src.index("def txt(")], ns)
pay_max = ns["pay_max"]
NEWEST = bool(os.environ.get("WD_NEWEST")); PAGES = int(os.environ.get("WD_PAGES") or 12)
from rows import rank as _rank
STOP = False
def req(u, body=None):
    global STOP
    if STOP: return None
    time.sleep(float(os.environ.get("WD_GAP") or 2.0))   # 2 s apart (1.3 s drew a 429 on 2026-11-28 together with ad-hoc requests)
    try:
        r = urllib.request.Request(u, data=json.dumps(body).encode() if body is not None else None, headers=UA, method="POST" if body is not None else "GET")
        with urllib.request.urlopen(r, timeout=40) as f: return json.loads(f.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            STOP = True; save_block(FAMILY, {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "host": urllib.parse.urlsplit(u).hostname})
            print("  REFUSED", e.code, urllib.parse.urlsplit(u).hostname, "- every Workday tenant paused 1 h")
        return None
    except Exception: return None
def txt(x): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()
def age_days(s):
    s = (s or "").lower()
    if "today" in s: return 0
    if "yesterday" in s: return 1
    m = re.search(r"(\d+)\+?\s*days?", s)
    return int(m.group(1)) + (1 if "+" in s else 0) if m else 99
US_STATE_CODES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())
REMOTE = re.compile(r"\b(remote|virtual|telecommut\w*|telework\w*|home[- ]based|work (?:from|at) home|wfh|anywhere in the (us|united states))\b", re.I)
NOT_REMOTE = re.compile(r"\b(not (a )?remote|no remote|non-remote|hybrid|on-?site|in[- ]office|in the office \d|\d days (a|per) week in)\b", re.I)
# 2026-12-22: a remote label the posting text contradicts (hybrid / on-site wording, #LI-Hybrid) is not remote (same check as oracle.py)
CONTRA = re.compile(r"#LI-(?:hybrid|onsite)\b|\b(?:this|the) (?:position|role|job) is (?:a )?(?:hybrid|on-?site|in[- ]office)\b(?!\s*(?:or|/|and)\s*(?:fully )?remote)|requirement to be (?:on-?site|in (?:the )?office)|required to (?:work|be) (?:on-?site|in (?:the )?office) (?:at least )?(?:\d|one|two|three|four|five)", re.I)

TEN = [t for t in json.load(open(os.path.join(HERE, "wd_tenants.json"))) if not t.get("skip")]
if os.environ.get("WD_ONLY"): TEN = [t for t in TEN if t["tenant"] in os.environ["WD_ONLY"].split(",")]
keep, why, names = [], {}, {}
# 2026-12-15: save after every tenant, and WD_RESUME=1 continues the same tag (a timeout or a container restart lost a
# 50-minute sweep that only wrote its rows at the very end)
OUTF = os.path.join(OUTD, f"wd_{tag}.json"); DONE_F = os.path.join(OUTD, f"wd_{tag}_done.json"); done = set()
if os.environ.get("WD_RESUME"):
    try: keep = json.load(open(OUTF))
    except Exception: pass
    try: done = set(json.load(open(DONE_F)))
    except Exception: pass
def W(k): why[k] = why.get(k, 0) + 1
for t in TEN:
    if STOP: break
    if t["tenant"] in done: continue
    p = urllib.parse.urlsplit(t["url"]); host = p.netloc; site = t["site"]; co = t.get("company") or t["tenant"]
    api = f"https://{host}/wday/cxs/{t['tenant']}/{site}"; seen = set(); n = 0
    ok0, w0 = g.allow(co, "")   # company-level gates (never-apply, interviewing, rejected, cap reached): skip the whole tenant
    if not ok0: W("gate (company): " + w0.split("(")[0].strip()); print(f"{co}: skipped ({w0})"); continue
    def postings():
        """Phrase mode: one search per WORDS entry. WD_NEWEST=1 (2026-12-28): the empty search lists a site's postings newest first,
        so 1-3 requests cover every title in the window; the site's candidates then go senior-most first (the cap keeps those)."""
        if not NEWEST:
            for w in WORDS:
                d = req(api + "/jobs", {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": w})
                if d is None:
                    if STOP: return
                    continue
                yield from d.get("jobPostings") or []
            return
        got = []
        for off in range(0, PAGES * 20, 20):
            d = req(api + "/jobs", {"appliedFacets": {}, "limit": 20, "offset": off, "searchText": ""})
            if d is None: break
            pg = d.get("jobPostings") or []; got += pg
            if len(pg) < 20 or age_days(pg[-1].get("postedOn")) > DAYS: break   # the last row decides: featured old postings are pinned on top
        else: print(f"  {co}: page limit reached inside the window ({len(got)} newest postings read)", flush=True)
        yield from sorted(got, key=lambda j: _rank(j.get("title") or ""))
    for j in postings():
        path = j.get("externalPath") or ""; ti = (j.get("title") or "").strip()
        if not path or path in seen: continue
        seen.add(path); n += 1
        if age_days(j.get("postedOn")) > DAYS: W("older than window"); continue
        if not ns["ENG"].search(ti) or not ns["LEVEL"].search(ti) or ns["NO"].search(ti): W("title"); continue
        ok, gw = g.allow(co, ti)
        if not ok: W("gate: " + gw.split("(")[0].strip()); continue
        dd = req(api + path)
        if not dd: W("details not read"); print(f"  details not read: {ti} | {j.get('postedOn')} | {j.get('locationsText')} | https://{host}/{site}{path}", flush=True); continue   # 2026-12-29: a refused read still shows the role
        x = dd.get("jobPostingInfo") or {}
        org = ((dd.get("hiringOrganization") or {}).get("name") or "").strip()
        if org: names[t["tenant"]] = org
        start = x.get("startDate") or ""
        if start and start < CUT_DATE: W("employer start date older than window"); continue
        body = txt(x.get("jobDescription"))
        locs = " / ".join(filter(None, [x.get("location") or "", " / ".join(x.get("additionalLocations") or []), j.get("locationsText") or ""]))
        rt = (x.get("remoteType") or "").strip()
        remote = (bool(re.search(r"remote|virtual|telecommut", rt, re.I)) or bool(REMOTE.search(locs)) or (bool(REMOTE.search(body[:3000])) and not NOT_REMOTE.search(rt + " " + body[:3000]))) and not CONTRA.search(body)
        us = bool(ns["USOK"].search(locs) or ns["US_CITY"].search(locs) or re.search(r"\b(US|USA)\b", locs)) and not (ns["NONUS"].search(locs) and not ns["USOK"].search(locs))
        # 2026-12-21: location codes like Avalara's "REMOTEINDKA" (India, Karnataka) read as remote with no country and passed as
        # "remote (US)". A REMOTE<code> token whose code is not a US state / US / USA is non-US.
        _rcodes = re.findall(r"\bREMOTE[-_ ]?([A-Z]{2,6})\b", locs)
        if _rcodes and all(c not in US_STATE_CODES and c not in ("US", "USA") for c in _rcodes): W("location: non-US (remote location code)"); continue
        if ns["BAY"].search(locs) and not (ns["NONUS"].search(locs) and not re.search(r"\bca\b|california|bay area", locs, re.I)): place = "SF Bay Area"
        elif remote and (us or not ns["NONUS"].search(locs)): place = "remote (US)"
        elif re.search(r"new york|\bnyc\b|manhattan|brooklyn|new jersey|jersey city|hoboken|newark|princeton|iselin|parsippany|weehawken|secaucus|morristown|whippany|piscataway|holmdel|basking ridge|berkeley heights|rutherford|(?-i:, ?NJ\b)", locs, re.I) and (ns["NY_LEAD"].search(ti) or not t.get("fin")): place = "New York / New Jersey"   # 2026-12-22 applicant: NY + NJ count for senior titles in any work mode unless the posting requires 5 days a week on site ("NJ is fine as long as senior level Roles"; "include ONSITE which is not strict 5 days"); at financial firms only leadership titles (a bank's plain VP on an IC title is not leadership)
        elif FLORIDA_OK and FLORIDA_RX.search(locs) and not NOT_FL.search(locs): place = "Florida"   # applicant 2026-12-17 ~6:10 PM PT: "It is okay Apply to Florida based except GlobalSettlement"
        else: W("location: " + ("non-US" if ns["NONUS"].search(locs) and not us else "on-site / hybrid outside the Bay Area")); continue
        if place != "remote (US)" and ns["STRICT5"].search(body): W("location: on site 5 days a week"); continue   # 2026-12-22 applicant
        pm = pay_max(body)
        if pm and pm < 180000: W("pay below floor"); continue
        if g.vp_pay_low(ti, pm): W("VP pay under $250K"); continue   # applicant 2026-12-18 ~10:10 PM PT
        if re.search(r"\b(active (secret|ts|top secret)|security clearance (is )?required|ts/sci|polygraph)\b", body, re.I): W("clearance"); continue
        ok, gw = g.allow(co, ti, extra=keep)
        if not ok: W("gate (in-run cap): " + gw.split("(")[0].strip()); continue
        keep.append({"route": "bot_hold", "ats": "workday", "company": co, "title": ti, "url": x.get("externalUrl") or f"https://{host}/{site}{path}", "apply_url": "",
                     "note": f"Posted {start or j.get('postedOn')}; {place} ({locs[:90]}); {('pay up to $%.0fK' % (pm / 1000)) if pm else 'pay not stated'}; Workday (bot)."})
    print(f"{co}: {n} postings read", flush=True)
    if not STOP: done.add(t["tenant"])
    json.dump(keep, open(OUTF, "w"), indent=0); json.dump(sorted(done), open(DONE_F, "w"))
if names:   # keep the tenant names the sites report, so the gates match the ledger's company names next time
    T = json.load(open(os.path.join(HERE, "wd_tenants.json")))
    for x in T:
        if x["tenant"] in names and not x.get("company_checked"): x["company_site_name"] = names[x["tenant"]]
    open(os.path.join(HERE, "wd_tenants.json"), "w").write("[\n" + ",\n".join(json.dumps(x) for x in T) + "\n]\n")
json.dump(keep, open(OUTF, "w"), indent=0)
print(f"workday {tag}: tenants {len(TEN)} | kept {len(keep)} | stopped {STOP} | dropped {dict(sorted(why.items(), key=lambda x: -x[1]))}")
for k in keep: print(f"  {k['company'][:18]:18} | {k['title'][:60]:60} | {k['note'][:90]:90} | {k['url']}")
