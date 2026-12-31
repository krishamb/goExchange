"""boards_ld.py <tag> [days=7] [site,site] -> open job boards that list every job in a sitemap and carry schema.org JobPosting data on each page (added 2026-12-28).

Sites (robots.txt read 2026-12-28):
  mtp        www.mindtheproduct.com      ~2,200 product / engineering roles; closes /api/, /app/admin/, /_next/, sign-in pages; direct application link in applicationContact
  rsource    www.remotesource.com        remote roles worldwide, ~99 maps, newest ids in the last ones; closes /api/, /admin/, /saved-jobs/, /alerts/ ...; direct link in the page
  pjobs      productjobs.io              ~1,100 product roles; closes /admin/, /api/, /dashboard/, /apply/; no direct link
  authentic  authenticjobs.com           ~80 roles (ClaudeBot allowed by name); closes /admin/, /post/edit/; direct link
  rwfa       www.realworkfromanywhere.com ~120 remote roles; closes /go/; direct link
  fgb        fairygodboss.com            ~50,000 roles of large employers; closes /apply/ and /jobs/*/*/apply; datePosted is the original day; no direct link
  tjiy       thisjobisyours.com          ~2,900 startup roles; closes /api/; direct link; datePosted from the employer's own board (added 2026-12-28)
  jpresso    jobspresso.co               ~100 remote roles a week; closes /*?; no direct link
  snyc       startupjobs.nyc             ~1,900 roles of 396 New York startups, newest first in the map; robots.txt open, terms (/startup-jobs/legal) without a clause on robots; direct link (added 2026-12-31)
  wsc        www.wallstreetcareers.com   ~6,000 roles at banks, asset managers, exchanges and fintechs (many on Workday); robots.txt open with a 1 s delay (closes /rss/), terms without a clause on
             robots; datePosted is the last refresh, not the first day: settle the true day at the employer (added 2026-12-31)
  muse       www.themuse.com             ~112,000 roles of large employers (23 maps of 5,000); closes /apply/, /jobs/*/*/apply, /hiring/*?*&; lastmod is the last refresh, the page's datePosted the
             first day; no direct link (find the posting on the employer's site); 2 s (added 2026-12-29; its old public API sits behind a browser check: not used)
  vfizz      venturefizz.com             ~1,500 roles of Boston / New York / remote startups; ClaudeBot allowed by name, 10 s; direct link; datePosted is the original day
(remote.io shows job data only behind a Turnstile check: only its map /sitemap-active-jobs.xml is usable, "<title>-at-<company>-<id>", re-post dates;
dailyremote.com hides the company from non-members; remoteyeah.com is stale; useweb3.xyz has no jobs left.)
(www.moaijobs.com answers 403 on job pages, www.inhersight.com has no JobPosting data: left out.)
A page is opened only when the title in its address passes harvest.py's rules, its lastmod lies in the window and gates.allow() accepts company + title (where
the address names the company); ld_seen.json keeps address -> posting day, so no page is read twice. LD_PAR threads per site (3), LD_GAP s per thread (1.0).
The first 401 / 403 / 406 / 429 / 503 pauses that host 1 h and ends that site. Final screen: harvest.py offline (HARVEST_FROM).
Output: <scratchpad>/harvest/ld_<tag>_raw.json (postings of the window), ld_<tag>.json (kept rows)."""
import concurrent.futures as cf, gzip, html, json, os, re, subprocess, sys, threading, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ.setdefault("GATES_NO_CAP", "1"); import gates as G
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = os.path.join(SC, "harvest"); BLK = os.path.join(HERE, "blocks.json"); SEEN = os.path.join(OUTD, "ld_seen.json")
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; ONLY = set(sys.argv[3].split(",")) if len(sys.argv) > 3 else None
PAR = int(os.environ.get("LD_PAR") or 3); GAP = float(os.environ.get("LD_GAP") or 1.0); CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400; CD = time.strftime("%Y-%m-%d", time.gmtime(CUT))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36"}
SITES = {  # name: (sitemap or index, sub-map regex or None, how many newest sub-maps (0 = all), job address regex, address -> (company or "", title))
 # 2026-12-30: RemoteSource (refuses), Fairygodboss, The Muse and VentureFizz (their terms forbid automated reading) taken out
 "mtp": ("https://www.mindtheproduct.com/sitemap-jobs.xml", None, 0, r"/jobs/listing/", lambda s: ("", re.sub(r"-[0-9a-z]{6}$|-[0-9a-f]{16}$", "", s))),
 "pjobs": ("https://productjobs.io/sitemap-jobs.xml", None, 0, r"/job/", lambda s: ("", re.sub(r"-\d+$", "", s))),
 "authentic": ("https://authenticjobs.com/job-sitemap.xml", None, 0, r"/job/", lambda s: ("", s)),
 "rwfa": ("https://www.realworkfromanywhere.com/sitemap.xml", None, 0, r"/jobs/", lambda s: ("", re.sub(r"-\d+$", "", s))),
 "tjiy": ("https://thisjobisyours.com/sitemap.xml", None, 0, r"/jobs/", lambda s: (lambda p: (p[0] if p[1] else "", re.sub(r"^an?-", "", p[2] if p[1] else s)))(s.partition("-looking-for-"))),
 "snyc": ("https://startupjobs.nyc/sitemap.xml", None, 0, r"startupjobs\.nyc/jobs/", lambda s: ("", s)),
 "wsc": ("https://www.wallstreetcareers.com/sitemap.xml", r"/sitemap-jobs-\d+\.xml", 0, r"wallstreetcareers\.com/jobs/\d+-", lambda s: ("", re.sub(r"^\d+-", "", s))),
 "jpresso": ("https://jobspresso.co/sitemap_index.xml", r"/job_listing-sitemap\d+\.xml", 1, r"/job/", lambda s: ("", s)),
}
SLOW = {"vfizz": (1, 10.0), "jpresso": (1, 2.0), "wsc": (1, 1.2), "muse": (1, 2.0)}   # site: (threads, seconds between pages); venturefizz.com asks for 10 s
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}; LOCK = threading.Lock(); STOP = {}
if not seen and os.path.exists(os.path.join(OUTD, "mtp_seen.json")): seen.update(json.load(open(os.path.join(OUTD, "mtp_seen.json"))))
def get(u):
    h = u.split("/")[2]
    if STOP.get(h): return ""
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as r: b = r.read(40000000); return (gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            with LOCK:
                if not STOP.get(h):
                    STOP[h] = True; b = json.load(open(BLK)); b[h] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                    json.dump(b, open(BLK + ".ld", "w"), indent=1); os.replace(BLK + ".ld", BLK); print("  REFUSED", e.code, u, flush=True)
        return ""
    except Exception: return ""
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()
def ts(s):
    try: return time.mktime(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone if s and "T" in s else (time.mktime(time.strptime(s[:10], "%Y-%m-%d")) - time.timezone if s else 0)
    except ValueError: return 0
ATS = (("ashby", r"jobs\.ashbyhq\.com/"), ("greenhouse", r"greenhouse\.io/|gh_jid="), ("lever", r"jobs(\.eu)?\.lever\.co/"), ("workday", r"myworkdayjobs\.com/|myworkdaysite\.com/"), ("smartrecruiters", r"smartrecruiters\.com/"), ("bamboohr", r"bamboohr\.com/"), ("workable", r"workable\.com/"), ("rippling", r"ats\.rippling\.com/"), ("icims", r"icims\.com/"), ("jazzhr", r"applytojob\.com/"), ("jobvite", r"jobs\.jobvite\.com/"), ("pinpoint", r"pinpointhq\.com/"), ("breezy", r"breezy\.hr/"), ("oraclecloud", r"oraclecloud\.com/hcmUI"))
def one(u, gap=GAP):
    b = get(u); time.sleep(gap)
    for l in re.findall(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', b, re.S):
        try: d = json.loads(l, strict=False)
        except ValueError: continue
        for x in (d if isinstance(d, list) else d.get("@graph", [d])):
            if isinstance(x, dict) and x.get("@type") == "JobPosting": return row(u, x, b)
    return None
def row(u, x, b):
    A = (x.get("applicationContact") or {}).get("url") if isinstance(x.get("applicationContact"), dict) else ""
    if not A:
        for h in dict.fromkeys(re.findall(r'(https?://[^"\\ <>]+)', b)):
            if any(re.search(r, h) for _, r in ATS) and "simplify" not in h: A = html.unescape(h); break
    A = re.sub(r"[?&](utm_\w+|gh_src|source|ref)=[^&]*", "", A or u); L = x.get("jobLocation") or []; L = L if isinstance(L, list) else [L]; loc = []
    for p in L:
        a = (p or {}).get("address") or {}; loc += [a] if isinstance(a, str) else []; a = a if isinstance(a, dict) else {}; loc.append(", ".join(str(v) for v in (a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry")) if v))
    rq = x.get("applicantLocationRequirements") or []; rq = rq if isinstance(rq, list) else [rq]; rem = "TELECOMMUTE" in str(x.get("jobLocationType")) or bool(re.search(r"(?i)\bremote\b", " ".join(loc)))
    bs = x.get("baseSalary") or {}; bs = bs if isinstance(bs, dict) else {}; v = bs.get("value") or {}; v = v if isinstance(v, dict) else {}
    try: pay = f"${float(v['minValue']):,.0f} - ${float(v['maxValue']):,.0f}" if bs.get("currency") in ("USD", None, "") and v.get("minValue") and v.get("maxValue") else ""
    except (TypeError, ValueError): pay = ""
    C = [str((c or {}).get("name") or "") for c in rq if isinstance(c, dict)]; jd = txt(x.get("description")); o = x.get("hiringOrganization") or {}
    return dict(ats=next((n for n, r in ATS if re.search(r, A)), "site"), board="", company=(o.get("name") if isinstance(o, dict) else str(o)) or "", title=txt(x.get("title")), url=A, ts=ts(str(x.get("datePosted") or "")), locs=[l for l in loc if l] + C[:12] or ["Remote" if rem else ""], remote=rem, wp="Remote" if rem else "", emp=str(x.get("employmentType") or ""), pay=pay, jd=(("Remote (" + ", ".join(C[:12]) + ") ") if rem and C else "") + jd, src=u)
def site(n):
    m, sub, last, rx, name = SITES[n]; h = m.split("/")[2]
    if time.time() < float(json.load(open(BLK)).get(h, {}).get("until", 0)): print("paused:", h, flush=True); return []
    cd = lambda z: re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", z); par, gap = SLOW.get(n, (PAR, GAP)); b = cd(get(m)); M = [m]; B = [b]
    if sub:
        M = [u for u in re.findall(r"<loc>\s*(.*?)\s*</loc>", b) if re.search(sub, u)]; M = M[-last:] if last else M; B = []
        for u in M: time.sleep(gap); B.append(cd(get(u)))
    J = {}
    for b in B:
        for u, d in re.findall(r"<url>\s*<loc>\s*([^<]*?)\s*</loc>(?:\s*<lastmod>\s*([^<]*?)\s*</lastmod>)?", b):
            if re.search(rx, u): J[html.unescape(u)] = d
    W = []; skip = {}
    for u, d in J.items():
        if u in seen or (d and d[:10] < CD): continue
        c, t = name(u.rstrip("/").rsplit("/", 1)[1]); c, t = c.replace("-", " ").strip(), t.replace("-", " ").strip()
        if n in ("fgb", "muse"): c = u.split("/jobs/")[1].split("/")[0].replace("-", " ")
        if not ns["ENG"].search(t) or ns["NO"].search(t): continue
        if c:
            ok, why = G.allow(c, t, ""); 
            if not ok: skip[why.split("(")[0][:40]] = skip.get(why.split("(")[0][:40], 0) + 1; continue
        W.append(u)
    print(f"{n}: {len(J)} listings in {len(M)} maps, {len(W)} to open | gate {skip}", flush=True); raw, k, old = [], 0, 0
    with cf.ThreadPoolExecutor(par) as ex:
        for u, r in zip(W, ex.map(lambda w: one(w, gap), W)):
            if not r: continue
            k += 1; day = time.strftime("%Y-%m-%d", time.gmtime(r["ts"])) if r["ts"] else ""
            with LOCK: seen[u] = day
            if r["ts"] < CUT: old += 1; continue
            raw.append(r); print("  +", n, day[5:], "|", r["company"][:26], "|", r["title"][:62], "|", "; ".join(r["locs"])[:44], "|", r["wp"], r["pay"], "|", r["ats"], flush=True)
            if k % 60 == 0:
                with LOCK: json.dump(seen, open(SEEN + ".tmp", "w")); os.replace(SEEN + ".tmp", SEEN)
    print(f"{n}: opened {k}, old {old}, in the window {len(raw)} | {'refused' if STOP.get(h) else 'no refusal'}", flush=True); return raw
def main():
    t0 = time.time(); N = [n for n in SITES if not ONLY or n in ONLY]; raw = []
    with cf.ThreadPoolExecutor(len(N)) as ex:
        for r in ex.map(site, N): raw += r
    json.dump(seen, open(SEEN + ".tmp", "w")); os.replace(SEEN + ".tmp", SEEN); rp = os.path.join(OUTD, f"ld_{tag}_raw.json"); json.dump(raw, open(rp, "w")); print(f"ld {tag}: {len(raw)} postings of the last {DAYS:.0f} days, {(time.time() - t0) / 60:.0f} min", flush=True)
    env = dict(os.environ, HARVEST_FROM=rp); [env.setdefault(k, v) for k, v in (("GATES_NO_CAP", "1"), ("HARVEST_ALL", "1"), ("HARVEST_UNLEVELED", "1"), ("HARVEST_UNLEV_BAY", "180000"))]
    r = subprocess.run([sys.executable, os.path.join(HERE, "harvest.py"), "ld_k_" + tag, str(DAYS), "all"], env=env, cwd=HERE, capture_output=True, text=True)
    for ln in (r.stdout or "").splitlines():
        if ln.startswith("harvest ") or ln.startswith("  2"): print(ln[:300])
    if r.returncode: print("screen failed:", (r.stderr or "")[-400:])
    kp = os.path.join(OUTD, "ld_k_" + tag + ".json")
    if os.path.exists(kp): os.replace(kp, os.path.join(OUTD, f"ld_{tag}.json"))
if __name__ == "__main__": main()
