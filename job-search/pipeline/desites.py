"""desites.py <tag> [days=7] [host,host | @file]  (added 2026-12-28)

Career sites hosted by DirectEmployers (careers.newscorp.com, pearson.jobs, providence.jobs ...) answer a plain read with an
empty page, so sites.py sees neither text nor date there, and not all of them are on dejobs.org. Each site has its own job search
(/api/v1/solr/search, the one its page uses; robots.txt closes only /*feed/ and /*feeds/), which gives the full text, the place, the
requisition number and date_new, the day the job first appeared. This asks every host of desites_hosts.txt for a few phrases, newest
first, and stops at the first job older than the window. Kept rows go through harvest.py (HARVEST_FROM) -> OUT/de_<tag>.json.
A 401/403/406/429/503 pauses that host for an hour in blocks.json."""
import datetime, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest"
tag = sys.argv[1]; DAYS = int(sys.argv[2]) if len(sys.argv) > 2 else 7; hs = sys.argv[3] if len(sys.argv) > 3 else "@" + os.path.join(HERE, "desites_hosts.txt")
HOSTS = [h.strip() for h in (open(hs[1:]).read().split() if hs[0] == "@" else hs.split(",")) if h.strip() and h[0] != "#"]
GAP = float(os.environ.get("DE_GAP", "1.3")); MAXP = int(os.environ.get("DE_PAGES", "6")); BLK = os.path.join(HERE, "blocks.json")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
Q = ["", "engineer", "software", "technology", "artificial intelligence", "data", "product manager", "architect", "digital", "director"]
import calendar
now = time.time(); pt = datetime.datetime.fromtimestamp(now, datetime.timezone(datetime.timedelta(hours=-8))).date() - datetime.timedelta(days=DAYS); CUT = calendar.timegm(pt.timetuple())
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "NO"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
def ts(s):
    try: return datetime.datetime.fromisoformat((s or "").replace("Z", "+00:00")).timestamp()
    except ValueError: return 0
def pause(h, code):
    d = json.load(open(BLK)); d[h] = {"until": time.time() + 3600, "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "desites.py"}
    t = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(t, "w"), indent=1); os.replace(t, BLK)
def robots_ok(h):
    try: t = urllib.request.urlopen(urllib.request.Request(f"https://{h}/robots.txt", headers={"User-Agent": UA}), timeout=20).read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e: return e.code == 404
    except Exception: return False
    grp, on, bad = None, False, []
    for ln in t.splitlines():
        k, _, v = ln.partition(":"); k = k.strip().lower(); v = v.split("#")[0].strip()
        if k == "user-agent": on = v == "*" or "claude" in v.lower() or "anthropic" in v.lower()
        elif k == "disallow" and on and v: bad.append(v)
    return not any(re.match("^" + re.escape(b).replace(r"\*", ".*"), "/api/v1/solr/search") for b in bad)
PAY = re.compile(r"\$\s?(\d{2,3}(?:,\d{3})+|\d{2,3}[kK])(?:\.\d+)?\s*(?:-|–|—|to|and)\s*\$?\s?(\d{2,3}(?:,\d{3})+|\d{2,3}[kK])")
def host(h):
    st = {"asked": 0, "seen": 0, "title": 0}; out = {}
    b = json.load(open(BLK)).get(h) or {}
    if float(b.get("until") or 0) > time.time(): return h, st, "paused", []
    if not robots_ok(h): return h, st, "robots.txt closed or not readable", []
    seen = set()
    for q in Q:
        for n in range(1, MAXP + 1):
            time.sleep(GAP); a = {"sort": "date", "page": n}
            if q: a["q"] = q
            try: d = json.load(urllib.request.urlopen(urllib.request.Request(f"https://{h}/api/v1/solr/search?" + urllib.parse.urlencode(a), headers={"User-Agent": UA, "Accept": "application/json", "x-origin": h, "Referer": f"https://{h}/jobs/"}), timeout=30))
            except urllib.error.HTTPError as e:
                if e.code in (401, 403, 406, 429, 503): pause(h, e.code); return h, st, f"refused {e.code}", list(out.values())
                return h, st, f"HTTP {e.code}", list(out.values())
            except Exception as e: return h, st, "not this software: " + str(e)[:50], list(out.values())
            st["asked"] += 1; J = d.get("jobs") or []; old = 0
            for j in J:
                t = ts(j.get("date_new"))
                if t < CUT: old += 1; continue
                if j.get("guid") in seen: continue
                seen.add(j.get("guid")); st["seen"] += 1; ti = j.get("title_exact") or ""
                if not ns["ENG"].search(ti) or ns["NO"].search(ti): continue
                st["title"] += 1; jd = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", j.get("description") or "")); m = PAY.search(jd); loc = j.get("location_exact") or ""
                rem = bool(re.search(r"\bremote|virtual|telework", loc, re.I))
                u = f"https://{h}/{(j.get('city_slab_exact') or 'x/').split('/')[0]}/{j.get('title_slug') or 'job'}/{j['guid']}/job/"
                out[j["guid"]] = dict(ats="other", board=h, company=j.get("company_exact") or h, title=ti, url=u, apply_url=f"https://rr.jobsyn.org/{j['guid']}10", ts=t, locs=[loc], remote=rem, wp="Remote" if rem else "", emp="", pay=m.group(0) if m else "", jd=jd, req=j.get("reqid"))
            if old or len(J) < 15: break
    return h, st, "ok", list(out.values())
rows = []
with ThreadPoolExecutor(12) as ex:
    for h, st, why, r in ex.map(host, HOSTS): rows += r; print(f"  {h}: {why} {st} kept titles {len(r)}", flush=True)
json.dump(rows, open(f"{OUT}/de_{tag}_raw.json", "w"))
print(len(HOSTS), "hosts,", len(rows), "postings with a fitting title in the window")
if rows:
    env = dict(os.environ, HARVEST_FROM=f"{OUT}/de_{tag}_raw.json", HARVEST_ALL="1", HARVEST_UNLEVELED="1", HARVEST_UNLEV_BAY="180000", GATES_NO_CAP="1")
    subprocess.run([sys.executable, "harvest.py", f"de_{tag}", str(DAYS), "all"], cwd=HERE, env=env)
