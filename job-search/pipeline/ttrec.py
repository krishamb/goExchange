"""ttrec.py <tag> [days=7] [all] -> Teamtailor (<site>/jobs.rss) and Recruitee (<site>/api/offers/) career sites (added 2026-12-28).

Sites: ttrec_sites.json ({"ats", "site", "company", "us_jobs"}; rows with "skip" are left out). A normal run reads the sites that have shown
US jobs; "all" reads every site (once a week is enough). One public feed request per site, 2.1 s apart per system; robots.txt is read again
when the last check ("robots_at") is more than 14 days old. The first 429 / 503, or the third 401 / 403 / 406, stops that system.
The final screen is harvest.py itself, offline (HARVEST_FROM: no requests), with the same rules as the other sweeps. Teamtailor
feeds list at most 100 postings. tools/apply_teamtailor.py can send Teamtailor forms; Recruitee loads hCaptcha, so its roles go to Apply Myself.
Output: <scratchpad>/harvest/tr_<tag>_raw.json and tr_<tag>.json (kept rows)."""
import datetime, email.utils, html, json, os, re, subprocess, sys, threading, time, urllib.error, urllib.robotparser, urllib.request
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__)); SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest"); tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; ALL = "all" in sys.argv[3:]
SITES = os.path.join(HERE, "ttrec_sites.json"); BLK = os.path.join(HERE, "blocks.json"); GAP = 2.1; LOCK = threading.RLock(); NS = "{https://teamtailor.com/locations}"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"}
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()
S = json.load(open(SITES)); raw, log = [], []
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r: return r.read().decode("utf-8", "replace")
def pause(h, code):
    with LOCK:
        d = json.load(open(BLK)); d[h] = {"until": time.time() + 3600, "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "ttrec.py: refused, one-hour pause"}
        tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK)
def robots_ok(s):
    if s.get("robots_at", "") >= (datetime.date.today() - datetime.timedelta(days=14)).isoformat(): return True
    time.sleep(GAP)
    try: b = get(f"https://{s['site']}/robots.txt")
    except urllib.error.HTTPError as e:
        if e.code not in (404, 410): return False
        b = ""
    if re.search(r"(?im)^\s*content-signal:.*ai-input\s*=\s*no", b): return False
    rp = urllib.robotparser.RobotFileParser(); rp.parse(b.splitlines())
    ok = rp.can_fetch("*", f"https://{s['site']}" + ("/jobs.rss" if s["ats"] == "teamtailor" else "/api/offers/"))
    if ok: s["robots_at"] = datetime.date.today().isoformat()
    return ok
def tt(s, b):
    root = ET.fromstring(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", b).encode("utf-8"))
    for i in root.iter("item"):
        g = lambda k: (i.findtext(k) or "").strip(); rem = g("remoteStatus")
        locs = [", ".join(dict.fromkeys(v for v in ((l.findtext(NS + k) or "").strip() for k in ("name", "city", "country")) if v)) for l in i.iter(NS + "location")]
        try: ts = email.utils.parsedate_to_datetime(g("pubDate")).timestamp()
        except Exception: ts = None
        yield dict(title=html.unescape(g("title")), url=g("link"), ts=ts, locs=locs or [""], remote=rem == "fully", wp={"fully": "Remote", "hybrid": "Hybrid", "none": "OnSite"}.get(rem, rem), emp="", pay="", jd=txt(i.findtext("description")))
def rec(s, b):
    for o in json.loads(b).get("offers", []):
        L = [", ".join(v for v in (x.get("city") or x.get("name"), x.get("state"), x.get("country")) if v) for x in (o.get("locations") or [])] or [", ".join(v for v in (o.get("city"), o.get("state_name"), o.get("country")) if v)]
        try: ts = datetime.datetime.strptime(o["published_at"][:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp()
        except Exception: ts = None
        p = o.get("salary") or {}; pay = f"${float(p['min']):,.0f} - ${float(p['max']):,.0f}" if p.get("currency") == "USD" and p.get("min") and p.get("max") and float(p["max"]) > 1000 else ""
        yield dict(title=o.get("title") or "", url=o.get("careers_url") or "", ts=ts, locs=L, remote=bool(o.get("remote")), wp="Remote" if o.get("remote") else "Hybrid" if o.get("hybrid") else "OnSite",
                   emp=o.get("employment_type_code") or "", pay=pay, jd=txt((o.get("description") or "") + " " + (o.get("requirements") or "")))
def run(ats):
    bad = n = 0
    for s in [s for s in S if s["ats"] == ats and not s.get("skip") and (ALL or s.get("us_jobs"))]:
        try:
            if not robots_ok(s): log.append(s["site"] + " robots"); continue
            time.sleep(GAP); b = get(f"https://{s['site']}" + ("/jobs.rss" if ats == "teamtailor" else "/api/offers/")); P = list((tt if ats == "teamtailor" else rec)(s, b)); n += 1
        except urllib.error.HTTPError as e:
            log.append(f"{s['site']} {e.code}")
            if e.code in (401, 403, 406, 429, 503):
                pause(s["site"], e.code); bad += 1
                if e.code in (429, 503) or bad >= 3: log.append(ats + " stopped"); break
            continue
        except Exception as e: log.append(f"{s['site']} {type(e).__name__}"); continue
        with LOCK: raw.extend(dict(ats=ats, board=s["site"], company=s["company"], **p) for p in P)
        s["us_jobs"] = max(sum(1 for p in P if re.search(r"united states|\busa?\b", " ".join(p["locs"]), re.I)), 1 if s.get("us_jobs") else 0)
    print(f"  {ats}: {n} sites read", flush=True)
T = [threading.Thread(target=run, args=(a,)) for a in ("teamtailor", "recruitee")]; [t.start() for t in T]; [t.join() for t in T]
tmp = SITES + ".tmp"; json.dump(S, open(tmp, "w"), indent=0, ensure_ascii=True); os.replace(tmp, SITES)
p = os.path.join(OUTD, f"tr_{tag}_raw.json"); json.dump(raw, open(p, "w")); cut = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400
print(f"ttrec {tag}: {len(raw)} postings, {sum(1 for x in raw if x['ts'] and x['ts'] >= cut)} in {DAYS:g} days | not read {log[:20]}", flush=True)
r = subprocess.run([sys.executable, os.path.join(HERE, "harvest.py"), f"trs{tag}", str(DAYS), "teamtailor,recruitee"], env=dict(os.environ, HARVEST_FROM=p, GATES_NO_CAP="1"), cwd=HERE, capture_output=True, text=True)
for ln in (r.stdout or "").splitlines():
    if ln.startswith("harvest "): print(ln[:320])
if r.returncode: print("screen failed:", (r.stderr or "")[-400:])
kp = os.path.join(OUTD, f"trs{tag}.json")
if os.path.exists(kp): os.replace(kp, os.path.join(OUTD, f"tr_{tag}.json"))
