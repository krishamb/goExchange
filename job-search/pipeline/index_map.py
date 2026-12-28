"""index_map.py <tag> [days=7] [leveled|all] -> open roles at Index Ventures' portfolio companies (added 2026-12-28).

www.indexventures.com/startup-jobs lists every open role of ~200 companies (Greenhouse, Ashby, Lever and own sites) with the employer's own apply link
and a "last published" date; robots.txt closes only PDFs and two landing pages. It shows Greenhouse-hosted roles without touching Greenhouse's API.
1) the job map, once per name (IDX_DAY; harvest/index_map_<day>.xml): titles from the address must pass harvest.py's ENG / NO (and LEVEL when "leveled",
   the default), then gates.allow; companies whose Ashby or Lever board is in boards.json are left out (the hourly sweep reads those boards).
2) each remaining page is opened once (IDX_GAP 1.0 s): JSON-LD (title, date, place, text) and the apply link.
3) harvest.py screens the rows offline (HARVEST_FROM) -> harvest/idxs_<tag>.json. Resumable: idx_<tag>_raw.json / _done.json; IDX_SKIP=<earlier tags>.
The date is when the employer's system last published the role: check first-posted dates on the employer's own page before applying.
The first 401 / 403 / 406 / 429 / 503 pauses the site for 1 h in blocks.json and ends the run."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ.setdefault("GATES_NO_CAP", "1"); import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"; HOST = "www.indexventures.com"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; MODE = sys.argv[3] if len(sys.argv) > 3 else "leveled"
BLK = os.path.join(HERE, "blocks.json"); GAP = float(os.environ.get("IDX_GAP") or 1.0); MAXS = float(os.environ.get("IDX_MAX") or 1500); T0 = time.time(); CUT = ((T0 - 8 * 3600 - DAYS * 86400) // 86400) * 86400
DAY = os.environ.get("IDX_DAY") or time.strftime("%Y%m%d", time.gmtime()); mp = f"{OUTD}/index_map_{DAY}.xml"; rp, dp = f"{OUTD}/idx_{tag}_raw.json", f"{OUTD}/idx_{tag}_done.json"
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS"): exec(re.search(rf"^{nm} = re\.compile\(.*$", src, re.M).group(0).split("   # ")[0], ns)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36"
ATS = (("greenhouse", r"greenhouse\.io|gh_jid="), ("ashby", r"ashbyhq\.com|ashby_jid="), ("lever", r"lever\.co"), ("workday", r"myworkdayjobs"), ("rippling", r"rippling\.com"), ("workable", r"workable\.com"), ("smartrecruiters", r"smartrecruiters\.com"), ("teamtailor", r"teamtailor\.com"), ("personio", r"personio\."))
class Stop(Exception): pass
def get(u):
    time.sleep(GAP)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}), timeout=60) as r: return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "index_map.py"}
            tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise Stop(f"refused {e.code}")
        return None
    except Exception: return None
raw = {x["url"]: x for x in json.load(open(rp))} if os.path.exists(rp) else {}; done = set(json.load(open(dp))) if os.path.exists(dp) else set()
for _t in filter(None, os.environ.get("IDX_SKIP", "").split(",")):
    if os.path.exists(f"{OUTD}/idx_{_t}_done.json"): done |= set(json.load(open(f"{OUTD}/idx_{_t}_done.json")))
def save(): [(json.dump(o, open(p + ".tmp", "w")), os.replace(p + ".tmp", p)) for o, p in ((list(raw.values()), rp), (sorted(done), dp))]
sq = lambda s: re.sub(r"[^a-z0-9]", "", s.lower()); B = json.load(open(os.path.join(HERE, "boards.json"))); OURS = {sq(s) for k in ("ashby", "lever") for s in B[k]}
places = lambda j: [", ".join(filter(None, (a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry") if isinstance(a.get("addressCountry"), str) else (a.get("addressCountry") or {}).get("name")))) for l in (j.get("jobLocation") if isinstance(j.get("jobLocation"), list) else [j.get("jobLocation") or {}]) for a in [l.get("address") or {}] if isinstance(a, dict)]
stop, st = "no refusal", {"titles": 0, "gate": 0, "own board": 0, "opened": 0, "gone": 0, "old": 0}
try:
    if not os.path.exists(mp): open(mp, "w").write(get(f"https://{HOST}/sitemap-jobs.xml") or "")
    L = []
    for u, d in re.findall(r"<loc>\s*(https://www\.indexventures\.com/startup-jobs/[^/<]+/[^/<]+/)\s*</loc>\s*(?:<lastmod>([^<]{10}))?", open(mp).read()):
        co, t = u.split("/")[4].replace("-", " "), u.split("/")[5].replace("-", " "); lv = bool(ns["LEVEL"].search(t))
        if u in done or not ns["ENG"].search(t) or ns["NO"].search(t) or ns["NONUS"].search(t) or (MODE == "leveled" and not lv) or (d and d < time.strftime("%Y-%m-%d", time.gmtime(CUT))): continue
        st["titles"] += 1
        if sq(co) in OURS: st["own board"] += 1; continue
        if not g.allow(co, t)[0]: st["gate"] += 1; continue
        L.append((not lv, u))
    L = [u for _, u in sorted(L)]; print(f"index_map {tag}: {len(L)} pages to open", st, flush=True)
    for i, u in enumerate(L):
        if time.time() - T0 > MAXS: stop = "time limit"; break
        if i and i % 50 == 0: save(); print(f"  ... {i}/{len(L)}", st, flush=True)
        if i == 20 and st["gone"] == 20: stop = "no job data found on 20 pages: the page format changed"; break
        b = get(u); st["opened"] += 1; done.add(u); j = {}
        for m in re.findall(r"(?s)<script[^>]*ld\+json[^>]*>(.*?)</script>", b or ""):
            try: o = json.loads(m, strict=False)
            except ValueError: continue
            for o in (o if isinstance(o, list) else o.get("@graph") or [o]):   # Index puts the posting inside "@graph"
                if isinstance(o, dict) and o.get("@type") == "JobPosting": j = o
        if not j: st["gone"] += 1; continue
        try: ts = datetime.datetime.fromisoformat(str(j.get("datePosted")).replace("Z", "+00:00")).replace(tzinfo=datetime.timezone.utc).timestamp()
        except ValueError: ts = 0
        if ts and ts < CUT - 86400: st["old"] += 1; continue
        a = re.search(r'(?s)<a[^>]+href="(https?://[^"]+)"[^>]*>\s*(?:<[^>]+>\s*)*Apply', b); ap = html.unescape(a.group(1)) if a else u
        tx = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", " ", b)))); lo = re.search(r"Apply for this position Locations (.{2,300}?) Last Published", tx); loc = places(j)
        vis = lo.group(1) if lo else ""; rem = bool(re.search(r"\bremote\b", vis, re.I)) or j.get("jobLocationType") == "TELECOMMUTE"
        jd = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(j.get("description") or "")))) or tx; org = (j.get("hiringOrganization") or {}).get("name") or u.split("/")[4].replace("-", " ").title()
        raw[u] = dict(ats=next((k for k, r in ATS if re.search(r, ap)), "other"), board=org, company=org, title=html.unescape(j.get("title") or "") or u.split("/")[5].replace("-", " "), url=ap, apply_url=ap, index=u, ts=ts, locs=[x for x in loc if x] or [vis], remote=rem, wp="", emp=str(j.get("employmentType") or ""), pay="", jd=f"Locations: {vis}. {jd}")
except Stop as e: stop = str(e)
save(); print(f"index_map {tag}: {len(raw)} postings read | {stop} | {st}")
r = subprocess.run([sys.executable, "harvest.py", f"idxs_{tag}", str(int(DAYS)), "all"], cwd=HERE, env={"HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000", **os.environ, "HARVEST_FROM": rp, "GATES_NO_CAP": "1"}, capture_output=True, text=True, timeout=300); print((r.stdout + r.stderr)[-3500:])
