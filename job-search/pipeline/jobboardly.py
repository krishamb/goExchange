"""jobboardly.py <host> <tag> [days=7] [all|leveled] -> job boards built on Jobboardly (added 2026-12-28).

Hosts read so far (robots.txt: everything open except /rss/, crawl delay 1 s): www.aijobs.com (AI roles, ~60 to 80 new a day), jobs.disabilitytalent.org
(large US employers), jobs.therundown.ai (hardly updated). Each publishes dated job maps (sitemap-jobs-<n>.xml).
1) maps: pages changed inside the window whose title passes harvest.py's ENG / NO rules (LEVEL too when "leveled"); 2) each page once (JB_GAP 1.1 s):
employer, place, date, text (JSON-LD) and the employer's own link; 3) harvest.py screens offline (HARVEST_FROM) -> harvest/jbs_<tag>.json.
Resumable: jb_<tag>_raw.json / _done.json, JB_SKIP=<earlier tags>. The date can be a re-post: check the employer's own page, and apply only there.
The first 401 / 403 / 406 / 429 / 503 pauses the host for 1 h in blocks.json and ends the run."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"
import never_hosts; never_hosts.stop(sys.argv[1])   # 2026-12-30
HOST, tag = sys.argv[1], sys.argv[2]; DAYS = float(sys.argv[3]) if len(sys.argv) > 3 else 7; MODE = sys.argv[4] if len(sys.argv) > 4 else "all"
BLK = os.path.join(HERE, "blocks.json"); GAP = max(1.0, float(os.environ.get("JB_GAP") or 1.1)); MAXS = float(os.environ.get("JB_MAX") or 1500); T0 = time.time(); CUT = ((T0 - 8 * 3600 - DAYS * 86400) // 86400) * 86400
rp, dp = f"{OUTD}/jb_{tag}_raw.json", f"{OUTD}/jb_{tag}_done.json"
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS"): exec(re.search(rf"^{nm} = re\.compile\(.*$", src, re.M).group(0).split("   # ")[0], ns)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36"
ATS = (("greenhouse", r"greenhouse\.io|gh_jid="), ("ashby", r"ashbyhq\.com|ashby_jid="), ("lever", r"lever\.co"), ("workday", r"myworkdayjobs"), ("oraclecloud", r"oraclecloud\.com"), ("rippling", r"rippling\.com"), ("workable", r"workable\.com"), ("smartrecruiters", r"smartrecruiters\.com"), ("icims", r"icims\.com"), ("eightfold", r"eightfold\.ai|/careers/job/\d{9,}"))
class Stop(Exception): pass
def get(u):
    time.sleep(GAP)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}), timeout=60) as r: return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "jobboardly.py"}
            tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise Stop(f"refused {e.code}")
        return None
    except Exception: return None
raw = {x["index"]: x for x in json.load(open(rp))} if os.path.exists(rp) else {}; done = set(json.load(open(dp))) if os.path.exists(dp) else set()
for _t in filter(None, os.environ.get("JB_SKIP", "").split(",")):
    if os.path.exists(f"{OUTD}/jb_{_t}_done.json"): done |= set(json.load(open(f"{OUTD}/jb_{_t}_done.json")))
def save(): [(json.dump(o, open(p + ".tmp", "w")), os.replace(p + ".tmp", p)) for o, p in ((list(raw.values()), rp), (sorted(done), dp))]
clean = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s or "")))).strip()
stop, st = "no refusal", {"fresh": 0, "titles": 0, "opened": 0, "gone": 0, "old": 0}
try:
    maps = [u for u in re.findall(r"<loc>\s*(.*?)\s*</loc>", get(f"https://{HOST}/sitemap.xml") or "") if re.search(r"/sitemap-jobs-\d+\.xml", u)]; L = []
    for mu in maps:
        for e in re.findall(r"(?s)<url>(.*?)</url>", get(mu) or ""):
            u = re.search(r"<loc>\s*(.*?)\s*</loc>", e).group(1); d = (re.search(r"<lastmod>\s*(.{10})", e) or [0, ""])[1]; t = re.sub(r"^\d+-", "", u.split("/")[-1]).replace("-", " ")
            if d and d < time.strftime("%Y-%m-%d", time.gmtime(CUT)): continue
            st["fresh"] += 1; lv = bool(ns["LEVEL"].search(t))
            if u in done or not ns["ENG"].search(t) or ns["NO"].search(t) or (MODE == "leveled" and not lv): continue
            L.append((not lv, u))
    st["titles"] = len(L); L = [u for _, u in sorted(L)]; print(f"jobboardly {HOST} {tag}: {len(maps)} maps,", st, flush=True)
    for i, u in enumerate(L):
        if time.time() - T0 > MAXS: stop = "time limit"; break
        b = get(u); st["opened"] += 1; done.add(u); j = {}
        for m in re.findall(r"(?s)<script[^>]*ld\+json[^>]*>(.*?)</script>", b or ""):
            try: o = json.loads(m.strip(), strict=False)
            except ValueError: continue
            for o in (o if isinstance(o, list) else [o]):
                if isinstance(o, dict) and o.get("@type") == "JobPosting": j = o
        if not j: st["gone"] += 1; continue
        try: ts = datetime.datetime.fromisoformat(str(j.get("datePosted"))[:10]).replace(tzinfo=datetime.timezone.utc).timestamp()
        except ValueError: ts = 0
        if ts and ts < CUT - 86400: st["old"] += 1; continue
        org = j.get("hiringOrganization"); org = org.get("name") if isinstance(org, dict) else (org or ""); lo = j.get("jobLocation"); lo = lo if isinstance(lo, list) else [lo or {}]
        locs = [", ".join(str(a.get(k)) for k in ("addressLocality", "addressRegion", "addressCountry") if isinstance(a.get(k), str)) for q in lo if isinstance(q, dict) for a in [q.get("address") or {}] if isinstance(a, dict)]
        tele = j.get("jobLocationType") == "TELECOMMUTE"; alr = json.dumps(j.get("applicantLocationRequirements") or "")
        links = [x for x in re.findall(r'href="(https?://[^"]+)"', b) if HOST not in x and not re.search(r"cloudfront\.net|/favicons?/|\.(?:png|jpe?g|svg|ico|webp|gif)(?:\?|$)|facebook|twitter|x\.com/|linkedin\.com/(share|company|shareA)|instagram|google|youtube|jquery|cdn|fonts|\.css|\.js|jobboard|threads|bsky|w3\.org|whatsapp|t\.me|reddit", x)]
        ap = html.unescape(next((x for x in links if re.search(r"job|career|apply|greenhouse|ashby|lever|workday", x)), links[0] if links else u)); bs = (j.get("baseSalary") or {}).get("value") or {}; bs = bs if isinstance(bs, dict) else {}
        pay = f"${float(bs['minValue']):,.0f} - ${float(bs['maxValue']):,.0f}" if bs.get("minValue") and bs.get("maxValue") and float(bs["maxValue"]) > 1000 else ""
        raw[u] = dict(ats=next((k for k, r in ATS if re.search(r, ap)), "other"), board=org, company=org, title=clean(j.get("title")), url=ap, apply_url=ap, index=u, ts=ts, locs=[x for x in locs if x] + ([alr] if tele and "Country" in alr and not locs else []), remote=tele, wp="Remote" if tele else "", emp=str(j.get("employmentType") or ""), pay=pay, jd=clean(j.get("description")))
        if i % 50 == 49: save(); print(f"  ... {i + 1}/{len(L)}", st, flush=True)
except Stop as e: stop = str(e)
save(); print(f"jobboardly {tag}: {len(raw)} postings read | {stop} | {st}")
r = subprocess.run([sys.executable, "harvest.py", f"jbs_{tag}", str(int(DAYS)), "all"], cwd=HERE, env={"HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000", **os.environ, "HARVEST_FROM": rp, "GATES_NO_CAP": "1"}, capture_output=True, text=True, timeout=300); print((r.stdout + r.stderr)[-3500:])
