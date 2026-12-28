"""himalayas.py <tag> [days=7] [seniority,...] -> US remote jobs from Himalayas' public search API (2026-12-28).

https://himalayas.app/jobs/api/search?country=US&seniority=<S>&sort=recent&page=<n> (robots.txt allows /jobs/api/*page= for everyone;
/apply is disallowed and never opened). 20 jobs a page, newest first; each seniority is read until a page is older than the window.
Default seniorities: Executive, Director, Manager, Senior (Mid-level holds unleveled titles: ask for it by name). The feed gives company,
title, text, pay and Himalayas' own listing date, not the employer's link: each kept lead still needs the employer's posting (link, date,
location) before it becomes a row. The screen is harvest.py itself, offline (HARVEST_FROM: no requests), same rules as every sweep.
Output: <scratchpad>/harvest/him_<tag>_raw.json and him_<tag>.json (kept leads). First 401/403/406/429/503 pauses himalayas.app 1 h
(2026-12-28: 25 pages at 1.6 s apart drew a 429, so the default gap is 5 s)."""
import html, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest"); BLK = os.path.join(HERE, "blocks.json"); HOST = "himalayas.app"; GAP = float(os.environ.get("HIM_GAP", "5"))
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7
SEN = sys.argv[3].split(",") if len(sys.argv) > 3 else ["Executive", "Director", "Manager", "Senior"]
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"}
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): raise SystemExit(f"himalayas: {HOST} paused")
def pause(code):
    d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "himalayas.py: refused, one-hour pause"}
    tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK)
cut = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400; raw = {}; stop = False; P = os.path.join(OUTD, f"him_{tag}_raw.json")
def save():
    tmp = P + ".tmp"; json.dump(list(raw.values()), open(tmp, "w")); os.replace(tmp, P)
for s in SEN:
    n = pages = 0
    for page in range(1, 400):
        q = urllib.parse.urlencode({"country": "US", "seniority": s, "sort": "recent", "page": page}); time.sleep(GAP)
        try:
            with urllib.request.urlopen(urllib.request.Request(f"https://{HOST}/jobs/api/search?{q}", headers=UA), timeout=40) as r: J = json.load(r).get("jobs", [])
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 406, 429, 503): pause(e.code); stop = True
            print(f"  {s} page {page}: HTTP {e.code}", flush=True); break
        except Exception as e: print(f"  {s} page {page}: {type(e).__name__}", flush=True); break
        pages += 1; fresh = 0
        for j in J:
            ts = float(j.get("pubDate") or 0)
            if ts < cut: continue
            fresh += 1; n += 1; lo, hi = j.get("minSalary"), j.get("maxSalary"); usd = (j.get("currency") or "USD") == "USD" and (j.get("salaryPeriod") or "annual").lower() in ("annual", "year", "yearly", "")
            u = (j.get("guid") or j.get("applicationLink") or "").split("?")[0]
            raw[u] = dict(ats="himalayas", board=j.get("companySlug") or "", company=j.get("companyName") or "", title=html.unescape(j.get("title") or ""), url=u, ts=ts,
                          locs=[("Remote - " + l) for l in (j.get("locationRestrictions") or [])] or ["Remote - Worldwide"], remote=True, wp="Remote", emp=j.get("employmentType") or "",
                          pay=f"${float(lo or hi):,.0f} - ${float(hi):,.0f}" if usd and hi and float(hi) > 1000 else "", jd=txt(j.get("description"))[:9000])
        if not J or not fresh: break
        if page % 20 == 0: save(); print(f"  {s}: page {page}, {n} in window", flush=True)
    save(); print(f"  {s}: {pages} pages, {n} in window", flush=True)
    if stop: break
r = subprocess.run([sys.executable, os.path.join(HERE, "harvest.py"), f"hms{tag}", str(DAYS), "himalayas"], env=dict(os.environ, HARVEST_FROM=P, GATES_NO_CAP="1"), cwd=HERE, capture_output=True, text=True)
for ln in (r.stdout or "").splitlines():
    if ln.startswith("harvest "): print(ln[:600])
if r.returncode: print("screen failed:", (r.stderr or "")[-400:])
kp = os.path.join(OUTD, f"hms{tag}.json")
if os.path.exists(kp): os.replace(kp, os.path.join(OUTD, f"him_{tag}.json"))
print(f"himalayas {tag}: {len(raw)} US jobs in {DAYS:g} days", flush=True)
