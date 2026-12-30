"""yc_map.py <tag> [days=7] [leveled|all] -> every open role on ycombinator.com (added 2026-12-28).

yc.py reads three "software engineer" pages of 50 postings and missed JustAI's Head of Engineering. Y Combinator publishes the whole list
at /jobs/sitemap (~7,200 job pages, title in the address, date of the last change). robots.txt: open except /companies?*, /verify/*, /library?*.
1) the map, once per day and name (YCM_DAY; harvest/yc_map_<day>.xml); a role created inside the window was also changed inside it, so only pages
   changed since the cutoff are opened, engineering / product titles only (harvest.py's ENG / NO), leveled titles first (YCM_GAP 1.3 s).
2) each page carries the posting as JSON (place, pay, years asked, visa line, text) and its creation time (JSON-LD datePosted).
3) harvest.py screens the rows offline (HARVEST_FROM) -> harvest/ycms_<tag>.json. Resumable: ycm_<tag>_raw.json / _done.json.
Applying needs the applicant's own Y Combinator sign-in: rows go to Apply Myself, unless the company has an Ashby / Lever / Greenhouse board.
The first 401 / 403 / 406 / 429 / 503 pauses www.ycombinator.com for 1 h in blocks.json and ends the run."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.request
import never_hosts; never_hosts.stop("www.ycombinator.com")   # 2026-12-30
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"; HOST = "www.ycombinator.com"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; MODE = sys.argv[3] if len(sys.argv) > 3 else "all"
BLK = os.path.join(HERE, "blocks.json"); GAP = float(os.environ.get("YCM_GAP") or 1.3); MAXS = float(os.environ.get("YCM_MAX") or 1500); T0 = time.time(); CUT = ((T0 - 8 * 3600 - DAYS * 86400) // 86400) * 86400
DAY = os.environ.get("YCM_DAY") or time.strftime("%Y%m%d", time.gmtime()); mp = f"{OUTD}/yc_map_{DAY}.xml"; rp, dp = f"{OUTD}/ycm_{tag}_raw.json", f"{OUTD}/ycm_{tag}_done.json"
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO"): exec(re.search(rf"^{nm} = re\.compile\(.*$", src, re.M).group(0).split("   # ")[0], ns)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36"
class Stop(Exception): pass
def get(u):
    time.sleep(GAP)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip", "Accept": "*/*"}), timeout=40) as r:   # since 2026-12-28 the site answers 404 to /jobs/sitemap when no Accept header is sent (the 18:17Z daily read was empty)
            b = r.read(); import gzip; return (gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "yc_map.py"}
            tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise Stop(f"refused {e.code}")
        return None
    except Exception: return None
raw = {x["url"]: x for x in json.load(open(rp))} if os.path.exists(rp) else {}; done = set(json.load(open(dp))) if os.path.exists(dp) else set()
for _t in filter(None, os.environ.get("YCM_SKIP", "").split(",")):   # pages opened under earlier tags
    if os.path.exists(f"{OUTD}/ycm_{_t}_done.json"): done |= set(json.load(open(f"{OUTD}/ycm_{_t}_done.json")))
def save(): [(json.dump(o, open(p + ".tmp", "w")), os.replace(p + ".tmp", p)) for o, p in ((list(raw.values()), rp), (sorted(done), dp))]
stop, st = "no refusal", {"opened": 0, "gone": 0}
try:
    if not os.path.exists(mp) or not os.path.getsize(mp):
        _m = get(f"https://{HOST}/jobs/sitemap") or ""; open(mp, "w").write(_m)
        if "<loc>" not in _m: print("EMPTY MAP: the list of jobs did not load"); sys.exit(1)
    L = []
    for m in re.finditer(r"<url>(.*?)</url>", open(mp).read(), re.S):
        k = re.search(r"<loc>https://www\.ycombinator\.com(/companies/([^/<]+)/jobs/([A-Za-z0-9_]+)-([^<]+))</loc>", m.group(1)); d = re.search(r"<lastmod>([^<]{10})", m.group(1))
        if not k or (d and d.group(1) < time.strftime("%Y-%m-%d", time.gmtime(CUT))): continue
        t = k.group(4).replace("-", " "); lv = bool(ns["LEVEL"].search(t))
        if not ns["ENG"].search(t) or ns["NO"].search(t) or (MODE == "leveled" and not lv): continue
        L.append((not lv, f"https://{HOST}{k.group(1)}"))
    L = [u for _, u in sorted(L) if u not in done]; print(f"yc_map {tag}: {len(L)} pages to open", flush=True)
    for i, u in enumerate(L):
        if time.time() - T0 > MAXS: stop = "time limit"; break
        b = get(u); st["opened"] += 1; done.add(u); m = re.search(r'data-page="([^"]+)"', b or ""); j = ((json.loads(html.unescape(m.group(1))).get("props") or {}).get("job") or {}) if m else {}
        if not j: st["gone"] += 1; continue
        dt = re.search(r'"datePosted"\s*:\s*"([^"]+)"', html.unescape(b))
        try: ts = datetime.datetime.fromisoformat(dt.group(1).replace("Z", "+00:00")).timestamp() if dt else 0
        except ValueError: ts = 0
        loc = [l.strip() for l in (j.get("location") or "").split(" / ") if l.strip()]; rem = any(re.search(r"^remote(?: \((?:.*\bUS\b.*)\))?$", l, re.I) for l in loc); yrs = j.get("minExperience") or ""
        jd = re.sub(r"\s+", " ", f"{j.get('description') or ''} Experience asked: {yrs or 'not stated'}. {j.get('type') or ''}. Visa: {j.get('visa') or ''}")
        raw[u] = dict(ats="yc", board=j.get("companyName") or "", company=j.get("companyName") or "", title=j.get("title") or "", url=u, apply_url=u, ts=ts, locs=loc, remote=rem, wp="Remote" if rem and len(loc) == 1 else "", emp=j.get("type") or "", pay=j.get("salaryRange") or "", jd=jd, years=yrs, batch=j.get("companyBatchName") or "", line=j.get("companyOneLiner") or "")
        if i % 50 == 49: save(); print(f"  ... {i + 1}/{len(L)}", st, flush=True)
except Stop as e: stop = str(e)
save(); fresh = sum(1 for x in raw.values() if (x["ts"] or 0) >= CUT); print(f"yc_map {tag}: {len(raw)} postings read, {fresh} created in the last {DAYS:g} days | {stop} | {st}")
r = subprocess.run([sys.executable, "harvest.py", f"ycms_{tag}", str(int(DAYS)), "all"], cwd=HERE, env={"HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000", **os.environ, "HARVEST_FROM": rp, "GATES_NO_CAP": "1"}, capture_output=True, text=True, timeout=300); print((r.stdout + r.stderr)[-3500:])
