"""oracle.py <tag> [days=7] -> Oracle Recruiting Cloud career sites (rebuilt 2026-11-28).

For every tenant in orc_tenants.json (host, siteNumber, company, fin; rows with "skip" are left out) this reads the job list,
newest first, 100 at a time until the window ends (since 2026-12-28; ORC_WORDS=a,b runs one keyword search per word instead),
through the public Candidate Experience REST API:
  https://<host>/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations
      &finder=findReqs;siteNumber=<site>,limit=100,offset=<n>,sortBy=POSTING_DATES_DESC
Requisitions posted inside the window pass harvest.py's title rules and gates.allow; each survivor's details
(recruitingCEJobRequisitionDetails) then decide location (workplace type, work location, secondary locations and the
text: remote US or SF Bay Area only, financial institutions included) and pay (stated maximum >= $180K). Rows are
bot_hold rows for the Oracle bot (rows.py format) in <scratchpad>/harvest/orc_<tag>.json. The employer publish date is
the window (bot lane: no old-pipeline cutoff, the Gmail ledger drops roles already applied to). Sequential, 1 s apart;
the first 401 / 403 / 406 / 429 / 503 pauses that host 24 h (blocks.json)."""
import datetime, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest"); os.makedirs(OUTD, exist_ok=True)
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7
CUT = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=DAYS)).strftime("%Y-%m-%d")
WORDS = (os.environ.get("ORC_WORDS") or "director,president,head,chief,principal,architect,staff,distinguished,lead,senior").split(",")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36", "Accept": "application/json"}
BLK = os.path.join(HERE, "blocks.json")
try: BLOCKS = json.load(open(BLK))
except Exception: BLOCKS = {}
def save_block(key, val):
    try: cur = json.load(open(BLK))
    except Exception: cur = {}
    cur[key] = val; BLOCKS[key] = val; (json.dump(cur, open(BLK + ".tmp%d" % os.getpid(), "w"), indent=1), os.replace(BLK + ".tmp%d" % os.getpid(), BLK))   # 2026-12-18: atomic (a reader never sees a half-written file)
FLORIDA_RX = re.compile(r"\bflorida\b|(?-i:\bFL\b)|miami|fort lauderdale|ft\.? lauderdale|boca raton|\btampa\b|\borlando\b|jacksonville, ?(fl|florida)|west palm beach|palm beach|st\.? petersburg, ?(fl|florida)|coral gables|\bdoral\b|tallahassee|sarasota|naples, ?(fl|florida)|delray beach|aventura|pompano beach|lake mary|clearwater|fort myers|boynton beach|(hollywood|sunrise|weston|plantation|jupiter|melbourne|gainesville), ?(fl|florida)", re.I)   # 2026-12-18: same as harvest.py loc_ok (applicant: Florida in any work mode)
# 2026-12-22 ~05:50Z applicant: "Only NYC, SF, Nothing else" + "Fully Remote ofcourse" -> Florida is out again (remote US, SF Bay Area and New York only); set True to restore the 2026-12-17 Florida rule
FLORIDA_OK = False
# 2026-12-22: a 'Remote' workplace type that the posting text contradicts (Ford Director of Product: 'This position is hybrid with a
# requirement to be onsite in Dearborn, MI four or more days per week. #LI-Hybrid') is not remote (rule: no 'remote' label the posting contradicts)
CONTRA = re.compile(r"#LI-(?:hybrid|onsite)\b|\b(?:this|the) (?:position|role|job) is (?:a )?(?:hybrid|on-?site|in[- ]office)\b(?!\s*(?:or|/|and)\s*(?:fully )?remote)|requirement to be (?:on-?site|in (?:the )?office)|required to (?:work|be) (?:on-?site|in (?:the )?office) (?:at least )?(?:\d|one|two|three|four|five)", re.I)
NOT_FL = re.compile(r"argentina|uruguay|buenos aires|montevideo|russia", re.I)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS", "USOK", "BAY", "US_CITY", "STAFF", "FRONTIER", "FIN", "EAST", "NY_LEAD", "STRICT5"):
    exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
exec(src[src.index("def pay_max("):src.index("def txt(")], ns)
pay_max = ns["pay_max"]
REFUSED = set()
def get(u):
    h = urllib.parse.urlsplit(u).hostname
    if h in REFUSED or time.time() < float(BLOCKS.get(h, {}).get("until", 0)): return None
    time.sleep(1)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r: return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            REFUSED.add(h); save_block(h, {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            print("  REFUSED", e.code, h, "- paused 24 h")
        return None
    except Exception: return None
def txt(x): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()

TEN = [t for t in json.load(open(os.path.join(HERE, "orc_tenants.json"))) if not t.get("skip")]
if os.environ.get("ORC_ONLY"): TEN = [t for t in TEN if t["company"] in os.environ["ORC_ONLY"].split(",")]
# 2026-12-28: ORC_CC=1 reads the 369 other career sites with US jobs from orc_sites_cc.json instead (found in Common Crawl's index; the
# employer's name then comes from the posting itself)
if os.environ.get("ORC_CC"): TEN = [{"host": h, "site": s, "company": ""} for h, s in json.load(open(os.path.join(HERE, "orc_sites_cc.json"))).items() if not h.startswith("_") and h not in {t["host"] for t in TEN}]
UNLEV = bool(os.environ.get("ORC_UNLEVELED"))   # titles without a level word: only with pay up to $200K+ (Bay Area $180K+) or 6+ years (Bay Area 5+) in the posting
YRS = re.compile(r"\b(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*)?\+?\s*(?:years|yrs)\b", re.I)
# 2026-12-28: the site's whole list, newest first, 100 at a time until the window ends (1-2 requests per site for most employers) replaces
# the ten keyword searches; ORC_WORDS=... still runs keyword searches. The title rules below decide either way.
def pages(host, site):
    base = (f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations"
            f"&finder=findReqs;siteNumber={site},")
    if os.environ.get("ORC_WORDS"):
        for w in WORDS:
            d = get(base + f"limit=50,keyword={urllib.parse.quote(w)},sortBy=POSTING_DATES_DESC")
            if d is None:
                if host in REFUSED: return
                continue
            yield [r for it in d.get("items") or [] for r in it.get("requisitionList") or []]
        return
    off = 0
    while off < 3000:
        d = get(base + f"limit=100,offset={off},sortBy=POSTING_DATES_DESC")
        L = [r for it in (d or {}).get("items") or [] for r in it.get("requisitionList") or []]
        if not L: return
        yield L
        off += len(L); tot = int(((d.get("items") or [{}])[0]).get("TotalJobsCount") or 0)
        if off >= tot or max((r.get("PostedDate") or "0000") for r in L[-3:]) < CUT: return

keep, why = [], {}
# 2026-12-29: the state is saved after every site (the ORC_CC list takes ~28 min and a timeout used to lose everything); the same tag goes on where it stopped
PART = os.path.join(OUTD, f"orc_{tag}_part.json"); DONE = set()
if os.path.exists(PART): _p = json.load(open(PART)); keep, why, DONE = _p["keep"], _p["why"], set(_p["done"]); print(f"going on after {len(DONE)} sites", flush=True)
def W(k): why[k] = why.get(k, 0) + 1
def _part(h):
    DONE.add(h); json.dump({"keep": keep, "why": why, "done": sorted(DONE)}, open(PART + ".tmp", "w")); os.replace(PART + ".tmp", PART)
for t in TEN:
    if t["host"] + "|" + t["site"] in DONE: continue
    host, site, co = t["host"], t["site"], t["company"]; seen = set(); n = 0
    for L in pages(host, site):
        if True:
            for r in L:
                rid = r.get("Id"); ti = (r.get("Title") or "").strip()
                if rid in seen: continue
                seen.add(rid); n += 1
                if (r.get("PostedDate") or "0000") < CUT: W("older than window"); continue
                if not ns["ENG"].search(ti) or not (UNLEV or ns["LEVEL"].search(ti)) or ns["NO"].search(ti): W("title"); continue
                if t["company"]:
                    ok, gw = g.allow(co, ti)   # company-level gates first (cheap); the in-run cap is checked once the row passes location and pay
                    if not ok: W("gate: " + gw.split("(")[0].strip()); continue
                dd = get(f'https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?expand=all&onlyData=true&finder=ById;Id="{rid}",siteNumber={site}')
                x = ((dd or {}).get("items") or [{}])[0]
                if not t["company"]:
                    co = (x.get("LegalEmployer") or x.get("Organization") or host.split(".")[0]).strip()
                    ok, gw = g.allow(co, ti)
                    if not ok: W("gate: " + gw.split("(")[0].strip()); continue
                body = txt(" ".join(str(x.get(k) or "") for k in ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr", "CorporateDescriptionStr")))
                wl = " / ".join(", ".join(filter(None, [l.get("TownOrCity"), l.get("Region2"), l.get("Country")])) for l in (x.get("workLocation") or []))
                sec = " / ".join(s.get("Name") or "" for s in (r.get("secondaryLocations") or []))
                locs = " / ".join(filter(None, [r.get("PrimaryLocation") or "", sec, wl]))
                wt = (r.get("WorkplaceTypeCode") or x.get("WorkplaceTypeCode") or r.get("WorkplaceType") or "").upper()
                remote = ("REMOTE" in wt and not CONTRA.search(body)) or bool(re.search(r"\b(fully remote|remote[- ]first|this (role|position) (is|can be) (fully )?remote|remote within the (us|united states)|100% telecommut\w*|fully telecommut\w*|telecommut\w* (is )?permitted from any (us|u\.s\.) location|work from anywhere in the (us|united states))\b", body, re.I))
                us = (r.get("PrimaryLocationCountry") or "") == "US" or bool(ns["USOK"].search(locs))
                bay = ns["BAY"].search(locs) and not (ns["NONUS"].search(locs) and not re.search(r"\bca\b|california|bay area", locs, re.I))
                if bay and not ("HYBRID" in wt and not ns["BAY"].search(r.get("PrimaryLocation") or "")): place = "SF Bay Area"
                elif remote and us: place = "remote (US)"
                elif re.search(r"new york|\bnyc\b|manhattan|brooklyn|new jersey|jersey city|hoboken|newark|princeton|iselin|parsippany|weehawken|secaucus|morristown|whippany|piscataway|holmdel|basking ridge|berkeley heights|rutherford|(?-i:, ?NJ\b)", locs, re.I) and (ns["NY_LEAD"].search(ti) or not t.get("fin")): place = "New York / New Jersey"   # 2026-12-22 applicant: NY + NJ for senior titles unless 5 days a week on site; at financial firms only leadership titles
                elif FLORIDA_OK and FLORIDA_RX.search(locs) and not NOT_FL.search(locs): place = "Florida"   # applicant 2026-12-17 ~6:10 PM PT: Florida in any work mode
                else: W("location: " + ("non-US" if not us else "on-site / hybrid outside the Bay Area")); continue
                if place != "remote (US)" and ns["STRICT5"].search(body): W("location: on site 5 days a week"); continue   # 2026-12-22 applicant
                pm = pay_max(body)
                if pm and pm < 180000: W("pay below floor"); continue
                if not ns["LEVEL"].search(ti):
                    yr = max([int(y) for y in YRS.findall(body) if int(y) <= 20] or [0]); inbay = place == "SF Bay Area"
                    if not ((pm or 0) >= (180000 if inbay else 200000) or yr >= (5 if inbay else 6)): W("no level in the title, pay or years"); continue
                ok, gw = g.allow(co, ti, extra=keep)
                if not ok: W("gate (in-run cap): " + gw.split("(")[0].strip()); continue
                keep.append({"route": "bot_hold", "ats": "oracle", "company": co, "title": ti,
                             "url": f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{rid}", "apply_url": "",
                             "note": f"Posted {r.get('PostedDate')}; {place} ({locs[:90]}); {('pay up to $%.0fK' % (pm / 1000)) if pm else 'pay not stated'}; Oracle Recruiting Cloud (bot)."})
    if n or t["company"]: print(f"{t['company'] or host}: {n} requisitions read", flush=True)
    if host not in REFUSED: _part(t["host"] + "|" + t["site"])
json.dump(keep, open(os.path.join(OUTD, f"orc_{tag}.json"), "w"), indent=0)
print(f"oracle {tag}: tenants {len(TEN)} | kept {len(keep)} | refused {sorted(REFUSED)} | dropped {dict(sorted(why.items(), key=lambda x: -x[1]))}")
for k in keep: print(f"  {k['company'][:16]:16} | {k['title'][:62]:62} | {k['note'][:90]:90} | {k['url']}")
