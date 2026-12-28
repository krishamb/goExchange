"""workable.py <tag> [days=7] [scope,...] -> every job on Workable, from Workable's own job search (jobs.workable.com; added 2026-12-28).

jobs.workable.com lists the open jobs of every company on Workable (~5,200 US accounts, few of them in our other sources), with full text,
date, company and work mode. robots.txt closes only /search with a query string, /profile and two others; the page's own data service
(/api/v1/jobs?query=&location=&workplace=&day_range=7&pageToken=, 20 a page) is open. About 3,000 US remote jobs and 430 in New York a week.
It answers 429 to requests ~1 s apart: WK_GAP (7 s). Scopes: remote, sf, sj, ny (default all). Pages are saved as they come
(harvest/wk_<tag>_raw.json, titles that fit harvest.py's title rules only), finished scopes in wk_<tag>_done.json with the next page's token, so
the same command continues. The first 401 / 403 / 406 / 429 / 503 pauses jobs.workable.com for 1 h in blocks.json and ends the run.
Then harvest.py itself screens the rows offline (HARVEST_FROM) -> harvest/wks_<tag>.json. Workable forms carry a human check: rows go to Apply Myself."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"; HOST = "jobs.workable.com"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7
SCOPE = {"remote": {"location": "United States", "workplace": "remote"}, "sf": {"location": "San Francisco, California, United States"}, "sj": {"location": "San Jose, California, United States"}, "ny": {"location": "New York, New York, United States"}}
WANT = sys.argv[3].split(",") if len(sys.argv) > 3 else list(SCOPE)
GAP = float(os.environ.get("WK_GAP") or 7); BLK = os.path.join(HERE, "blocks.json"); CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "NO"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
class Stop(Exception): pass
def get(a):
    time.sleep(GAP); u = f"https://{HOST}/api/v1/jobs?" + urllib.parse.urlencode(a)
    for n in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36", "Accept": "application/json", "Referer": f"https://{HOST}/"}), timeout=60) as r: return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 406, 429, 503):
                d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": f"workable.py at {GAP} s"}
                tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise Stop(f"refused {e.code}")
            time.sleep(8)
        except Exception: time.sleep(8)
    raise Stop("no answer")
txt = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
ts = lambda s: datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
PAY = re.compile(r"\$\s?(\d{2,3}(?:,\d{3})+|\d{2,3}[kK])(?:\.\d+)?\s*(?:-|–|—|to|and)\s*\$?\s?(\d{2,3}(?:,\d{3})+|\d{2,3}[kK])")
rp, dp = f"{OUTD}/wk_{tag}_raw.json", f"{OUTD}/wk_{tag}_done.json"
raw = {x["id"]: x for x in json.load(open(rp))} if os.path.exists(rp) else {}; done = json.load(open(dp)) if os.path.exists(dp) else {}
def save(): [(json.dump(o, open(p + ".tmp", "w")), os.replace(p + ".tmp", p)) for o, p in ((list(raw.values()), rp), (done, dp))]
st = {"pages": 0, "jobs": 0, "title": 0}; stop = "no refusal"
try:
    for s in WANT:
        d = done.setdefault(s, {"token": None, "end": False})
        while not d["end"]:
            a = {"query": "", **SCOPE[s], "day_range": 7 if DAYS <= 7 else 30}
            if d["token"]: a["pageToken"] = d["token"]
            r = get(a); st["pages"] += 1; J = r.get("jobs") or []; st["jobs"] += len(J)
            for x in J:
                t = x.get("title") or ""; when = ts(x["created"])
                if when < CUT or not ns["ENG"].search(t) or ns["NO"].search(t): continue
                st["title"] += 1; co = (x.get("company") or {}).get("title") or ""; jd = " ".join(txt(x.get(k)) for k in ("description", "requirementsSection", "benefitsSection")); m = PAY.search(jd); locs = [l for l in x.get("locations") or [] if l != "TELECOMMUTE"]; wp = x.get("workplace") or ""
                raw[x["id"]] = dict(id=x["id"], ats="workable", board=co, company=co, title=t, url=x["url"], apply_url=x["url"], ts=when, locs=locs, remote=wp == "remote", wp={"remote": "Remote", "hybrid": "Hybrid", "on_site": "On-site"}.get(wp, ""), emp=x.get("employmentType") or "", pay=m.group(0) if m else "", jd=jd)
            d["token"] = r.get("nextPageToken"); d["end"] = not d["token"] or not J
            if st["pages"] % 10 == 0: save(); print(f"  ... {s} {st} of {r.get('totalSize')}", flush=True)
        save(); print(f"  {s}: done {st}", flush=True)
except Stop as e: stop = str(e)
save(); print(f"workable {tag}: {len(raw)} postings with a fitting title | {stop} | {st}")
r = subprocess.run([sys.executable, "harvest.py", f"wks_{tag}", str(int(DAYS)), "all"], cwd=HERE, env={"HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000", **os.environ, "HARVEST_FROM": rp, "GATES_NO_CAP": "1"}, capture_output=True, text=True, timeout=300); print((r.stdout + r.stderr)[-6000:])
