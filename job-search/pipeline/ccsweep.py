"""ccsweep.py <system> <tag> [days=7] [core|broad|rest|all|<board,board,...>] -> small-company career pages (added 2026-12-28).

Systems: paylocity (recruiting.paylocity.com, no robots.txt), bamboohr (<board>.bamboohr.com, robots.txt open), jobscore
(careers.jobscore.com: robots.txt closes only /apply_flow/, so no bot may apply there), polymer (jobs.polymer.co, robots.txt open),
adp (workforcenow.adp.com career centers, no robots.txt; board = "<cid>|<ccId>", the company name is guessed from the job text: check it by hand).
Boards: cc_<system>.json {board: {"name", "tier"}} from Common Crawl (cc_boards.py). Tier "core" = names that sound like software, data,
finance or insurance; "broad" = other service companies; "rest". Rows with "skip" are left out.
One list request per board. Titles must pass harvest.py's rules and gates.allow, places must be US remote / SF Bay / New York (NJ); only
those survivors are opened for their text, date and pay. The final screen is harvest.py itself, offline (HARVEST_FROM), with the usual rules.
One request every CC_GAP seconds (1.3). The first 401 / 403 / 406 / 429 / 503 pauses the system for 1 h in blocks.json and ends the
run (bamboohr: a single company's 401 / 403 only skips that company; three in a row end the run). Boards already read are kept in
cc_<system>_<tag>_done.json, so the same command continues later.
Output: <scratchpad>/harvest/cc_<system>_<tag>_raw.json (survivors with text) and cc_<system>_<tag>.json (kept rows)."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest"); SYS, tag = sys.argv[1], sys.argv[2]; DAYS = float(sys.argv[3]) if len(sys.argv) > 3 else 7; WHICH = sys.argv[4] if len(sys.argv) > 4 else "core"
FAMILY = {"paylocity": "recruiting.paylocity.com", "bamboohr": "bamboohr.com", "jobscore": "careers.jobscore.com", "polymer": "jobs.polymer.co", "adp": "workforcenow.adp.com"}[SYS]
GAP = float(os.environ.get("CC_GAP") or 1.3); BLK = os.path.join(HERE, "blocks.json"); CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36", "Accept": "text/html,application/json"}
if time.time() < float(json.load(open(BLK)).get(FAMILY, {}).get("until", 0)): print("paused:", FAMILY); sys.exit(0)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "BAY", "NONUS"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()
money = lambda a, b: f"${float(a):,.0f} - ${float(b):,.0f}" if a and b and float(b) > 1000 else ""
def ts(s):
    try:
        d = datetime.datetime.fromisoformat((s or "").strip().replace("Z", "+00:00")); return (d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)).timestamp()
    except Exception: return None
class Stop(Exception): pass
bad = 0
def get(u):
    global bad
    time.sleep(GAP)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r: bad = 0; return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            bad += 1
            if SYS == "bamboohr" and e.code in (401, 403, 406) and bad < 3: return ""
            d = json.load(open(BLK)); d[FAMILY] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "ccsweep.py"}
            tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise Stop(f"refused {e.code} at {u[:90]}")
        return ""
    except Stop: raise
    except Exception: return ""
def js(s):
    try: return json.loads(s)
    except ValueError: return None
def ld(h):
    for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S):
        d = js(b)
        if isinstance(d, dict) and d.get("@type") == "JobPosting": return d
    return {}
def ld_row(h):
    d = ld(h); v = ((d.get("baseSalary") or {}).get("value") or {}); v = v if isinstance(v, dict) else {}
    return dict(jd=txt(d.get("description")) or txt(re.sub(r"(?s)<(script|style).*?</\1>", " ", h)), ts=ts(d.get("datePosted")), pay=money(v.get("minValue"), v.get("maxValue")) if v.get("unitText") == "YEAR" else "", company=(d.get("hiringOrganization") or {}).get("name"))
# each lister yields {title, url, ts (or None), loc, remote, open: address of the detail page}
def paylocity(b, n):
    m = re.search(r"window\.pageData\s*=\s*(\{.*?\});?\s*</script>", get(f"https://{FAMILY}/recruiting/jobs/All/{b}/{urllib.parse.quote(n)}"), re.S)
    for j in ((js(m.group(1)) or {}).get("Jobs") or []) if m else []:
        L = j.get("JobLocation") or {}
        if not j.get("IsInternal"): yield dict(title=j.get("JobTitle"), url=f"https://{FAMILY}/Recruiting/Jobs/Details/{j['JobId']}", ts=ts(j.get("PublishedDate")), loc=", ".join(str(L.get(k)) for k in ("City", "State", "Country") if L.get(k)) or j.get("LocationName") or "", remote=bool(j.get("IsRemote")), wp="")
def bamboohr(b, n):
    for j in (js(get(f"https://{b}.bamboohr.com/careers/list")) or {}).get("result") or []:
        L, A = j.get("location") or {}, j.get("atsLocation") or {}; loc = ", ".join(v for v in (L.get("city") or A.get("city"), L.get("state") or A.get("state") or A.get("province"), A.get("country")) if v)
        yield dict(title=j.get("jobOpeningName"), url=f"https://{b}.bamboohr.com/careers/{j['id']}", ts=None, loc=loc, remote=str(j.get("locationType")) == "1" or bool(j.get("isRemote")), wp={"0": "OnSite", "1": "Remote", "2": "Hybrid"}.get(str(j.get("locationType")), ""), emp=j.get("employmentStatusLabel") or "")
def bamboohr_open(u):
    o = ((js(get(u + "/detail")) or {}).get("result") or {}).get("jobOpening") or {}; c = ((js(get(u.split("/careers/")[0] + "/careers/company-info")) or {}).get("result") or {}).get("name")
    return dict(jd=txt(o.get("description")), ts=ts(o.get("datePosted")), pay=o.get("compensation") or "", company=c)
def jobscore(b, n):
    for j in (js(get(f"https://{FAMILY}/jobs/{b}/feed.json")) or {}).get("jobs") or []:
        yield dict(title=j.get("title"), url=j.get("detail_url") or j.get("url") or "", ts=ts(j.get("opened_date") or j.get("open_date") or j.get("last_updated_date")), loc=", ".join(v for v in (j.get("city"), j.get("state"), j.get("country")) if v) or j.get("location") or "", remote=bool(re.search(r"(?i)^\s*(yes|remote|fully|100)", str(j.get("remote") or ""))) or bool(re.match(r"(?i)\s*remote", j.get("location") or "")), wp="Hybrid" if re.match(r"(?i)hybrid", str(j.get("remote") or "")) else "",
                   jd=txt(j.get("description")), pay=(j.get("formatted_public_compensation") or "").replace(".00", "") if "year" in (j.get("public_compensation_interval") or "") else "")
ADPB = "https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions"
def adp(b, n):
    cid, cc = b.split("|"); q = f"cid={cid}&timeStamp={int(time.time() * 1000)}&lang=en_US&ccId={cc}&locale=en_US"; k = 0
    while k < 400:
        d = js(get(f"{ADPB}?{q}&$top=100&$skip={k}")) or {}; J = d.get("jobRequisitions") or []
        for j in J:
            L = [(x.get("nameCode") or {}).get("shortName") or ", ".join(v for v in ((x.get("address") or {}).get("cityName"), ((x.get("address") or {}).get("countrySubdivisionLevel1") or {}).get("codeValue")) if v) for x in j.get("requisitionLocations") or []]
            S = {(f.get("nameCode") or {}).get("codeValue"): f.get("stringValue") for f in (j.get("customFieldGroup") or {}).get("stringFields") or []}; R = j.get("payGradeRange") or {}
            yield dict(title=j.get("requisitionTitle"), url=f"https://{FAMILY}/mascsr/default/mdf/recruitment/recruitment.html?cid={cid}&ccId={cc}&jobId={S.get('ExternalJobID') or ''}&lang=en_US&source=CC2#{j['itemID']}", ts=ts(j.get("postDate")),
                       loc="; ".join(v.strip() for v in L if v), remote=False, pay=money((R.get("minimumRate") or {}).get("amountValue"), (R.get("maximumRate") or {}).get("amountValue")), emp=(j.get("workLevelCode") or {}).get("shortName") or "")
        k += len(J)
        if not J or k >= int((d.get("meta") or {}).get("totalNumber") or 0): break
def adp_open(u):
    m = re.search(r"cid=([^&]+)&ccId=([^&]+).*#(.+)$", u); d = js(get(f"{ADPB}/{m[3]}?cid={m[1]}&timeStamp={int(time.time() * 1000)}&lang=en_US&ccId={m[2]}&locale=en_US")) or {}; t = txt(d.get("requisitionDescription"))
    c = re.search(r"(?:About|Join|Why|At|Welcome to)\s+((?:[A-Z0-9][\w&.'-]*\s?){1,5})", t); return dict(jd=t, company=(c.group(1).strip() if c else "") or "ADP client " + m[1][:8])
def place_ok(j):
    t = f"{j['loc']} {j['title']}"
    if ns["NONUS"].search(j["loc"]) and not re.search(r"(?i)united states|\busa?\b", j["loc"]): return ""
    if j["remote"] or re.search(r"(?i)remote|work (?:from|at) home|home[- ]based|tele-?(?:commut|work)|\bwfh\b|anywhere|nationwide|virtual", t): return "remote"
    if ns["BAY"].search(j["loc"]) and re.search(r"(?i)\bCA\b|california|bay area", j["loc"]): return "bay"
    if re.search(r"(?i)new york|\bnyc\b|manhattan|brooklyn", j["loc"]): return "ny"
    return "nj" if re.search(r"\bNJ\b|New Jersey", j["loc"]) else ""
def main():
    B = json.load(open(os.path.join(HERE, f"cc_{SYS}.json"))); base = os.path.join(OUTD, f"cc_{SYS}_{tag}"); dp, rp = base + "_done.json", base + "_raw.json"
    done = set(json.load(open(dp))) if os.path.exists(dp) else set(); raw = json.load(open(rp)) if os.path.exists(rp) else []
    want = [k for k, v in B.items() if (WHICH == "all" or v.get("tier") == WHICH or k in WHICH.split(",")) and k not in done and not v.get("skip")]
    st = dict.fromkeys(("boards", "live", "jobs", "title", "place", "opened", "old"), 0); stop = "no refusal"; t0 = time.time(); lister, opener = globals()[SYS], globals().get(SYS + "_open") or (lambda u: ld_row(get(u)))
    def save(): [(json.dump(o, open(p + ".tmp", "w")), os.replace(p + ".tmp", p)) for o, p in ((sorted(done), dp), (raw, rp))]
    print(f"ccsweep {SYS} {tag}: {len(want)} boards to read ({len(done)} done before)", flush=True)
    try:
        for i, k in enumerate(want):
            J = list(lister(k, B[k]["name"])); done.add(k); st["boards"] += 1; st["live"] += bool(J); st["jobs"] += len(J); co = B[k]["name"].replace("-", " ").strip()
            for j in J:
                j["title"] = ti = (j.get("title") or "").strip()
                if j["ts"] and j["ts"] < CUT: st["old"] += 1; continue
                if not ns["ENG"].search(ti) or ns["NO"].search(ti): continue
                st["title"] += 1; wp = place_ok(j)
                if not wp or not g.allow(co, ti, "")[0]: continue
                st["place"] += 1
                if "jd" not in j: j.update({a: v for a, v in opener(j["url"]).items() if v}); st["opened"] += 1
                if not j["ts"] or j["ts"] < CUT: st["old"] += 1; continue
                raw.append(dict(ats=SYS, board=k, company=j.get("company") or co, title=ti, url=j["url"], ts=j["ts"], locs=[j["loc"] or "US"], remote=wp == "remote", wp="Remote" if wp == "remote" else j.get("wp") or "", emp=j.get("emp") or "", pay=j.get("pay") or "", jd=j.get("jd") or ""))
                print("  +", time.strftime("%m-%d", time.gmtime(j["ts"])), "|", raw[-1]["company"][:34], "|", ti[:70], "|", j["loc"][:40], wp, j.get("pay") or "", flush=True)
            if i % 40 == 39: save(); print(f"  ... {i + 1}/{len(want)} boards, {st}", flush=True)
    except Stop as e: stop = str(e)
    save(); print(f"ccsweep {SYS} {tag}: {st} | {stop} | {(time.time() - t0) / 60:.0f} min", flush=True)
    env = dict(os.environ, HARVEST_FROM=rp); env.setdefault("GATES_NO_CAP", "1"); env.setdefault("HARVEST_UNLEVELED", "1"); env.setdefault("HARVEST_UNLEV_BAY", "180000")
    r = subprocess.run([sys.executable, os.path.join(HERE, "harvest.py"), f"ccs_{SYS}_{tag}", str(DAYS), SYS], env=env, cwd=HERE, capture_output=True, text=True)
    for ln in (r.stdout or "").splitlines():
        if ln.startswith("harvest ") or ln.startswith("  2"): print(ln[:300])
    if r.returncode: print("screen failed:", (r.stderr or "")[-400:])
    kp = os.path.join(OUTD, f"ccs_{SYS}_{tag}.json")
    if os.path.exists(kp): os.replace(kp, base + ".json")
if __name__ == "__main__": main()
