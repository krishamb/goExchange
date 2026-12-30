"""eightfold.py <tag> [days=7] [host,host,...] -> public career sites that run on Eightfold (added 2026-12-28).

Sites: eightfold_sites.json ({host, domain, company, queries?}; rows with "skip" are left out). Eightfold's robots.txt allows
/careers, /api/pcsx and /api/apply. Two generations of the public search service:
  new  GET https://<host>/api/pcsx/search?domain=<domain>&query=&location=United States&start=<n>&sort_by=timestamp
  old  GET https://<host>/api/apply/v2/jobs?domain=<domain>&start=<n>&num=10&location=United States&sort_by=timestamp
(each answers 403 "Not authorized for PCSX" / "PCSX is not enabled" on the other's sites: that is a hint, not a refusal).
Postings come newest first, 10 a page; reading stops at the first page older than the window. Titles pass harvest.py's rules and
gates.allow, then the posting's text decides place, pay and exclusions like workday.py. One request at a time, E8_GAP (1.2 s) apart;
the first real 401 / 403 / 406 / 429 / 503 stops the run and pauses 'eightfold.ai' for 1 h in blocks.json.
Rows -> <scratchpad>/harvest/e8_<tag>.json (route apply_myself: Eightfold asks for an account before the form)."""
import html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g
from rows import rank as _rank
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; ONLY = sys.argv[3].split(",") if len(sys.argv) > 3 else None
CUT = time.mktime(time.gmtime(time.time() - 8 * 3600)[:3] + (0, 0, 0, 0, 0, 0)) - DAYS * 86400;   # 00:00 of the Pacific day N days ago
GAP = float(os.environ.get("E8_GAP") or 1.2); PAGES = int(os.environ.get("E8_PAGES") or 15)
BLK = os.path.join(HERE, "blocks.json"); FAMILY = "eightfold.ai"; STOP = False
if time.time() < float(json.load(open(BLK)).get(FAMILY, {}).get("until", 0)): raise SystemExit("eightfold: paused")
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS", "USOK", "BAY", "US_CITY", "STRICT5"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
exec(src[src.index("def pay_max("):src.index("def txt(")], ns); pay_max = ns["pay_max"]
wsrc = open(os.path.join(HERE, "workday.py")).read(); exec(re.search(r"^CONTRA = re\.compile\(.*\)$", wsrc, re.M).group(0), ns)
NYNJ = re.compile(r"new york|\bnyc\b|manhattan|brooklyn|new jersey|jersey city|hoboken|newark, ?(nj|new jersey)|princeton|(?-i:, ?NJ\b)", re.I)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36", "Accept": "application/json", "Accept-Language": "en-US"}
def req(u):
    """-> (json, hint); hint 'mode' when the site answers for the other generation of the service"""
    global STOP
    if STOP: return None, "stop"
    time.sleep(GAP)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r: return json.loads(r.read()), ""
    except urllib.error.HTTPError as e:
        t = e.read(300).decode("utf-8", "replace")
        if e.code == 403 and "PCSX" in t: return None, "mode"
        if e.code in (401, 403, 406, 429, 503):
            STOP = True; b = json.load(open(BLK)); b[FAMILY] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "host": urllib.parse.urlsplit(u).hostname}
            tmp = BLK + ".tmp%d" % os.getpid(); json.dump(b, open(tmp, "w"), indent=1); os.replace(tmp, BLK); print("  REFUSED", e.code, urllib.parse.urlsplit(u).hostname, "- Eightfold paused 1 h", flush=True)
        return None, f"http {e.code}"
    except Exception as e: return None, type(e).__name__
def robots_ok(host):   # 2026-12-28: read before anything else on a host; the longest matching rule wins (Eightfold: "Disallow: /" plus "Allow: /careers", ...)
    time.sleep(GAP)
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://{host}/robots.txt", headers=UA), timeout=30) as r: t = r.read(20000).decode("utf-8", "replace")
    except Exception as e: return False, f"robots.txt: {getattr(e, 'code', type(e).__name__)}"
    rules, star, prev = [], False, ""
    for ln in t.splitlines():
        k, _, v = ln.split("#")[0].partition(":"); k, v = k.strip().lower(), v.strip()
        if k == "user-agent": star = (v == "*") or (star and prev == "user-agent")
        elif star and k in ("allow", "disallow") and v: rules.append((len(v), k == "allow", v))
        if k: prev = k
    for path in ("/careers", "/api/pcsx/search", "/api/apply/v2/jobs"):
        hit = max([r for r in rules if re.match(re.escape(r[2]).replace(r"\*", ".*").replace(r"\$", "$"), path)], default=(0, True, ""))
        if not hit[1]: return False, f"robots.txt closes {path}"
    return True, ""
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()
import never_hosts   # sites whose terms forbid robots are left out (2026-12-30)
SITES = [s for s in json.load(open(os.path.join(HERE, "eightfold_sites.json"))) if not s.get("skip") and s["host"] not in never_hosts.SWEEP and (not ONLY or s["host"] in ONLY)]
keep, why = [], {}
def W(k): why[k] = why.get(k, 0) + 1
OUT = os.path.join(SC, "harvest", f"e8_{tag}.json")
for s in SITES:
    if STOP: break
    host, dom, co = s["host"], s["domain"], s["company"]; ok, w = g.allow(co, "")
    if not ok: W("gate (company)"); print(f"{co}: skipped ({w})", flush=True); continue
    ok, w = robots_ok(host)
    if not ok: W("robots"); print(f"{co}: skipped ({w})", flush=True); continue
    got, mode, err = {}, s.get("mode") or "new", ""
    for q in s.get("queries") or [""]:
        for start in range(0, PAGES * 10, 10):
            for _ in range(2):
                P = {"domain": dom, "query": q, "location": "United States", "start": start, "sort_by": "timestamp"}
                u = f"https://{host}/api/pcsx/search?" + urllib.parse.urlencode(P) if mode == "new" else f"https://{host}/api/apply/v2/jobs?" + urllib.parse.urlencode(dict(P, num=10))
                d, err = req(u)
                if err != "mode": break
                mode = "old" if mode == "new" else "new"
            if not d: break
            L = (d.get("data") or d).get("positions") or []
            for p in L: got[str(p.get("id"))] = dict(p, _ts=float(p.get("postedTs") or p.get("t_create") or p.get("t_update") or 0))
            if len(L) < 10 or min(got[str(p.get("id"))]["_ts"] for p in L) < CUT: break
        else: print(f"  {co}: page limit reached inside the window (query {q!r})", flush=True)
    s["mode"] = mode; fresh = [p for p in got.values() if p["_ts"] >= CUT]
    for p in sorted(fresh, key=lambda p: _rank(p.get("name") or "")):
        ti = (p.get("name") or "").strip()
        if not ns["ENG"].search(ti) or not ns["LEVEL"].search(ti) or ns["NO"].search(ti): W("title"); continue
        ok, gw = g.allow(co, ti)
        if not ok: W("gate: " + gw.split("(")[0].strip()); continue
        locs = " / ".join(p.get("locations") or [p.get("location") or ""]); wo = str(p.get("workLocationOption") or p.get("work_location_option") or "")
        u = f"https://{host}/api/pcsx/position_details?" + urllib.parse.urlencode({"position_id": p["id"], "domain": dom, "hl": "en"}) if mode == "new" else f"https://{host}/api/apply/v2/jobs/{p['id']}?" + urllib.parse.urlencode({"domain": dom})
        dd, _ = req(u); x = (dd or {}).get("data") or dd or {}; body = txt(x.get("jobDescription") or x.get("job_description") or "")
        remote = "remote" in wo.lower() or (bool(re.search(r"\bremote\b", locs, re.I)) and not ns["CONTRA"].search(body))
        if ns["BAY"].search(locs): place = "SF Bay Area"
        elif remote and not (ns["NONUS"].search(locs) and not ns["USOK"].search(locs)): place = "remote (US)"
        elif NYNJ.search(locs) and ("hybrid" in wo.lower() or re.search(r"\bhybrid\b", body, re.I)): place = "NY/NJ hybrid"
        else: W("location"); continue
        if place != "remote (US)" and ns["STRICT5"].search(body): W("location: on site 5 days a week"); continue
        pm = pay_max(body)
        if pm and pm < 180000: W("pay below floor"); continue
        if g.vp_pay_low(ti, pm): W("VP pay under $250K"); continue
        if re.search(r"\b(active (secret|ts|top secret)|security clearance (is )?required|ts/sci|polygraph)\b", body, re.I): W("clearance"); continue
        keep.append({"route": "apply_myself", "ats": "eightfold", "company": co, "title": ti, "url": f"https://{host}/careers/job/{p['id']}?domain={dom}", "apply_url": "",
                     "note": f"Posted {time.strftime('%Y-%m-%d', time.gmtime(p['_ts']))}; {place} ({locs[:90]}; {wo}); {('pay up to $%.0fK' % (pm / 1000)) if pm else 'pay not stated'}; Eightfold site.", "_text": body[:6000]})
    print(f"{co}: {len(got)} read, {len(fresh)} in the window ({mode}{', ' + err if err else ''})", flush=True); json.dump(keep, open(OUT, "w"), indent=0)
json.dump(keep, open(OUT, "w"), indent=0)
print(f"eightfold {tag}: sites {len(SITES)} | kept {len(keep)} | stopped {STOP} | dropped {dict(sorted(why.items(), key=lambda x: -x[1]))}")
for k in keep: print(f"  {k['company'][:18]:18} | {k['title'][:66]:66} | {k['note'][:110]:110} | {k['url']}")
