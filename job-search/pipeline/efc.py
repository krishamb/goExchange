"""efc.py <tag> [days=7] -> eFinancialCareers job pages (finance, trading and crypto employers; added 2026-12-28).

robots.txt: /search, /secure, /profile, /v1, /v3, /login are closed, crawl delay 10 s; the job map (/sitemap-secure/latestjobs/xml: every
open job with city and title in its address) and the job pages are open. This takes the map once a day (harvest/efc_map_<YYYYMMDD>.xml),
keeps US titles in New York / New Jersey / California / remote that harvest.py's title rule accepts, and opens the ones with a recent
number, most senior first, 10 s apart (EFC_GAP). Hoboken goes last: nearly all of it is JPMorgan (never). Each page carries the employer,
the date eFinancialCareers got the job, the place, the full text and the employer's own job number ("reqid"; ten digits ending in 003 =
a Greenhouse job number).
THE DATE IS NOT THE EMPLOYER'S (OKX, first posted 2026-08-27, showed 2026-12-25): check the employer's own posting before making a row.
Resumable: harvest/efc_<tag>_raw.json, _done.json. The first 401 / 403 / 406 / 429 / 503 pauses the host for 1 h and ends the run; a
"System Maintenance" page is skipped (kept for the next run); four in a row end it. Output: harvest/efcs_<tag>.json (kept rows). EFC_MIN = lowest job number to open, EFC_MAX = pages."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g; from rows import rank
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"; HOST = "www.efinancialcareers.com"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; GAP = float(os.environ.get("EFC_GAP") or 10); MAXN = int(os.environ.get("EFC_MAX") or 400)
BLK = os.path.join(HERE, "blocks.json"); CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "NO"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
class Stop(Exception): pass
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"}
def get(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as r: return r.read().decode("utf8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            b = json.load(open(BLK)); b[HOST] = {"until": int(time.time()) + 3600, "why": f"HTTP {e.code} (efc.py)"}; json.dump(b, open(BLK + ".tmp", "w"), indent=1); os.replace(BLK + ".tmp", BLK); raise Stop(f"HTTP {e.code}: paused 1 h")
        return None
    except Exception: return None
mp = f"{OUTD}/efc_map_{time.strftime('%Y%m%d', time.gmtime())}.xml"
if not os.path.exists(mp):
    t = get(f"https://{HOST}/sitemap-secure/latestjobs/xml")
    if not t or "<loc>" not in t: print("no job map"); sys.exit(0)
    open(mp, "w").write(t); time.sleep(GAP)
L = {}
for u in re.findall(r"<loc>\s*(https://www\.efinancialcareers\.com/jobs-United_States-[^<]+?\.id(\d+))\s*</loc>", open(mp).read()):
    m = re.match(r"https://www\.efinancialcareers\.com/jobs-United_States-([^-]+)-(.+)\.id\d+$", u[0])
    if not m: continue
    st, rest = m.group(1), urllib.request.unquote(m.group(2)).replace("_", " "); city, _, ti = rest.partition("-")
    if not (st in ("NY", "NJ", "CA") or re.search(r"\bremote\b", rest, re.I)) or not ns["ENG"].search(ti) or ns["NO"].search(ti): continue
    L[int(u[1])] = (st, city, ti, u[0])
MIN = int(os.environ.get("EFC_MIN") or 0) or (sorted(L)[-1] - 23000 if L else 0)   # ~8,000 numbers a week; employer batches jump
rp, dp = f"{OUTD}/efc_{tag}_raw.json", f"{OUTD}/efc_{tag}_done.json"
raw = {x["guid"]: x for x in json.load(open(rp))} if os.path.exists(rp) else {}; done = set(json.load(open(dp))) if os.path.exists(dp) else set()
def save(): [(json.dump(o, open(p + ".tmp", "w")), os.replace(p + ".tmp", p)) for o, p in ((list(raw.values()), rp), (sorted(done), dp))]
PAY = re.compile(r"\$\s?(\d{2,3}(?:,\d{3})+|\d{2,3}[kK])(?:\.\d+)?\s*(?:-|–|—|to|and)\s*\$?\s?(\d{2,3}(?:,\d{3})+|\d{2,3}[kK])")
todo = sorted((k for k in L if k >= MIN and k not in done), key=lambda k: (L[k][1] in ("Hoboken", "Los Angeles"), rank(L[k][2]), -k))[:MAXN]
print(f"{len(L)} fitting titles in the map, {len(todo)} to open from number {MIN}", flush=True); st = {"opened": 0, "old": 0, "row": 0}; stop = "no refusal"
try:
    for n, k in enumerate(todo, 1):
        s, city, ti, u = L[k]; t = get(u); time.sleep(GAP); st["opened"] += 1; done.add(k)
        if t and re.search(r"system maintenance", t, re.I) and "JobPosting" not in t:   # the site flickers: go on, stop at the 4th in a row
            done.discard(k); st["maint"] = st.get("maint", 0) + 1; row_m = st["row_m"] = st.get("row_m", 0) + 1
            if row_m >= 4: raise Stop("System Maintenance page 4 times in a row")
            time.sleep(GAP * 2); continue
        st["row_m"] = 0
        d = None
        for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', t or "", re.S):
            try: j = json.loads(m.group(1))
            except ValueError:
                try: j = json.loads(html.unescape(m.group(1)))
                except ValueError: continue
            if isinstance(j, dict) and j.get("@type") == "JobPosting": d = j
        if not d: continue
        try: ts = datetime.datetime.strptime(d.get("datePosted") or "", "%Y-%m-%dT%H:%M:%S%z").timestamp()
        except ValueError: ts = 0
        if ts < CUT: st["old"] += 1; continue
        co = (d.get("hiringOrganization") or {}).get("name") or ""; jd = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", d.get("description") or ""))); a = ((d.get("jobLocation") or {}) if isinstance(d.get("jobLocation"), dict) else {}).get("address") or {}
        pm = PAY.search(jd); rem = bool(re.search(r"\bremote\b", d.get("title") or "", re.I)); loc = ", ".join(x for x in (a.get("addressLocality") or city, a.get("addressRegion") or s) if x)
        raw[str(k)] = dict(ats="other", board=co, company=co, title=d.get("title") or ti, url=u, apply_url=u, guid=str(k), reqid=str((d.get("identifier") or {}).get("value") or ""), ts=ts, locs=[loc], remote=rem, wp="Remote" if rem else "", emp="", pay=pm.group(0) if pm else "", jd=jd); st["row"] += 1
        if n % 10 == 0: save(); print("  ...", n, st, flush=True)
except Stop as e: stop = str(e)
save(); print(f"efc {tag}: {len(raw)} recent postings | {stop} | {st}", flush=True)
if raw:
    r = subprocess.run([sys.executable, "harvest.py", f"efcs_{tag}", str(int(DAYS)), "all"], cwd=HERE, env={"HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000", **os.environ, "HARVEST_FROM": rp, "GATES_NO_CAP": "1"}, capture_output=True, text=True, timeout=300); print((r.stdout + r.stderr)[-3000:])
