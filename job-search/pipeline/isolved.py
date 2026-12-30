"""isolved.py <tag> [days=7] [all|active] [limit] -> this week's openings of the ~7,600 employers that hire through iSolved (<employer>.isolvedhire.com; added 2026-12-30).

Mid-size US companies (insurance, health, manufacturing, schools, software) that are on no other list of mine; their leadership roles get few applicants. The platform's robots.txt
(same file on every employer's host) closes only /admin/, /stats/ and /internal...; it points to feeds.isolvedhire.com/site_map_index.xml, which lists every employer's own
job_site_map.xml. The terms (isolvedhcm.com/terms-of-use and the applicant information policy) say nothing against automated reading. www.applicantpro.com (the sister product's new
address) closes itself to ClaudeBot / anthropic-ai: never read; single postings on <employer>.applicantpro.com are open.
How: one site map per employer gives job numbers and the day of the last change, no titles. The numbers come from one counter for all employers, so only jobs whose number is newer than
the window's start (isolved_cal.json, learnt from the postings' own datePosted) are opened; the posting page carries schema.org data (title, day, place, pay, text).
At most 4 requests a second over the whole platform, stop and pause 1 h at the first refusal.
  all     every employer (first run, then once a week)          active  only employers whose newest job is at most ~60 days old (the daily run)
Writes harvest/iso_<tag>_raw.json (harvest.py's raw format). State: harvest/isolved_emps.json {employer: [jobs, newest number, day read]}, isolved_seen.json (numbers opened)."""
import html, json, os, re, sys, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import never_hosts
H = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; BLK = os.path.join(HERE, "blocks.json"); DOM = "isolvedhire.com"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; MODE = sys.argv[3] if len(sys.argv) > 3 else "active"; LIMIT = int(sys.argv[4]) if len(sys.argv) > 4 else 0
UA = {"User-Agent": "Mozilla/5.0 (compatible; Claude-User/1.0; +Claude-User@anthropic.com)", "Accept": "text/html,application/xml"}
w = never_hosts.never("feeds." + DOM) or never_hosts.closed(f"https://feeds.{DOM}/site_map_index.xml") or never_hosts.closed(f"https://isolved.{DOM}/jobs/1.html")
if w: sys.exit("not run: " + w)
if float((json.load(open(BLK)).get(DOM) or {}).get("until") or 0) > time.time(): sys.exit(DOM + " is paused")
CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400 + 8 * 3600; CUTD = time.strftime("%Y-%m-%d", time.gmtime(CUT))
jl = lambda f, d: json.load(open(H + f)) if os.path.exists(H + f) else d
def js(f, d): json.dump(d, open(H + f + ".tmp", "w")); os.replace(H + f + ".tmp", H + f)
emps = jl("isolved_emps.json", {}); seen = set(jl("isolved_seen.json", [])); cal = jl("isolved_cal.json", {}); RAWF = f"iso_{tag}_raw.json"; R = jl(RAWF, [])
# cal: {day: smallest number seen with that posting day}; a job is often created some days before it is published, so the reader starts well below the window's own numbers
def floor_id():
    ds = [d for d in cal if d >= CUTD]; return (min(cal[d] for d in ds) if ds else 1922000) - 1500
FLOOR = int(os.environ.get("ISO_FLOOR") or floor_id())
stop = threading.Event(); lk = threading.Lock(); nxt = [0.0]; n = {"maps": 0, "pages": 0, "gone": 0, "err": 0}; why = []
def get(u):
    with lk: t = max(time.time(), nxt[0]); nxt[0] = t + 0.25
    time.sleep(max(0, t - time.time()))
    try: return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503) and not stop.is_set():
            stop.set(); why.append(f"{e.code} at {u}")
            b = json.load(open(BLK)); b[DOM] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}; json.dump(b, open(BLK + ".iso", "w"), indent=1); os.replace(BLK + ".iso", BLK)
        raise
REM = re.compile(r"(?i)\b(?:100% remote|fully[- ]remote|remote (?:position|role|opportunity|job|work environment)|(?:is|are) remote\b|work(?:ing)? remotely|work from home|remote[- ]?(?:\(|-|–|,)? ?(?:us|usa|u\.s\.|united states|nationwide|anywhere|eligible|first)|telecommut|virtual position)")
NOREM = re.compile(r"(?i)\b(?:not (?:a |eligible for )?remote|no remote|remote work is not|is not (?:a )?remote)")
def posting(sub, i):
    u = f"https://{sub}.{DOM}/jobs/{i}.html"; t = get(u); m = re.search(r'(?s)<script[^>]*ld\+json[^>]*>(.*?)</script>', t); n["pages"] += 1
    with lk: seen.add(i)
    if not m: return
    try: j = json.loads(m[1], strict=False)
    except Exception: n["err"] += 1; return
    if isinstance(j, list): j = j[0]
    day = (j.get("datePosted") or "")[:10]; txt = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", j.get("description") or ""))).strip()
    A = j.get("jobLocation") or []; A = A if isinstance(A, list) else [A]; L = []
    for a in A:
        a = (a or {}).get("address") or {}; s = ", ".join(x for x in (a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry")) if x); s and s not in L and L.append(s)
    rem = (bool(REM.search(txt)) or "remote" in (j.get("title") or "").lower() or str(j.get("jobLocationType") or "").upper() == "TELECOMMUTE") and not NOREM.search(txt)
    p = ((j.get("baseSalary") or {}).get("value") or {}); lo, hi, un = p.get("minValue"), p.get("maxValue"), (p.get("unitText") or "").upper()
    try: pay = f"${float(lo or hi):,.0f} - ${float(hi or lo):,.0f}" + ("" if un == "YEAR" else " per " + un.lower()) if (lo or hi) and float(hi or lo) > 0 else ""
    except Exception: pay = ""
    e = j.get("employmentType") or ""; e = " ".join(e) if isinstance(e, list) else e
    try: ts = time.mktime(time.strptime(day, "%Y-%m-%d")) - time.timezone + 20 * 3600   # a day without a time: noon Pacific
    except Exception: ts = 0
    with lk:
        R.append({"ats": "isolved", "board": sub, "company": html.unescape((j.get("hiringOrganization") or {}).get("name") or sub), "title": html.unescape(j.get("title") or ""), "url": u, "ts": ts,
                  "locs": L or ["United States"], "remote": rem, "wp": "Remote" if rem and L in ([], ["US"]) else "", "emp": e.replace("_", " ").title(), "pay": pay, "jd": txt[:14000]})
        if day and i > 1000000: cal[day] = min(cal.get(day, 10 ** 9), i) if day not in cal or i > cal[day] - 4000 else cal[day]
def employer(sub):
    if stop.is_set(): return
    try: t = get(f"https://{sub}.{DOM}/job_site_map.xml")
    except urllib.error.HTTPError: n["gone"] += 1; return
    except Exception: n["err"] += 1; return
    J = [(int(a), b) for a, b in re.findall(r"/jobs/(\d+)(?:\.html)?</loc>\s*<lastmod>(\d{4}-\d\d-\d\d)", t)]; n["maps"] += 1
    with lk: emps[sub] = [len(J), max([a for a, _ in J] or [0]), time.strftime("%Y-%m-%d", time.gmtime())]
    for i, mod in J:
        if i >= FLOOR and mod >= CUTD and i not in seen and not stop.is_set():
            try: posting(sub, i)
            except urllib.error.HTTPError: pass
            except Exception: n["err"] += 1
subs = list(dict.fromkeys(re.findall(r"<loc>https://([a-z0-9-]+)\." + DOM.replace(".", r"\.") + "/", get(f"https://feeds.{DOM}/site_map_index.xml"))))
today = time.strftime("%Y-%m-%d", time.gmtime()); top = max([v[1] for v in emps.values()] or [0])
todo = [s for s in subs if (emps.get(s) or [0, 0, ""])[2] < today and (MODE == "all" or s not in emps or emps[s][1] > top - 30000)]
W = re.compile(r"tech|soft|data|cloud|digital|labs|systems|pay|fin|bank|capital|cyber|health|bio|crypto|insur|risk|media|solutions|group|hold|global|partners|\bai")
todo.sort(key=lambda s: (not W.search(s), s)); todo = todo[:LIMIT] if LIMIT else todo
print(f"{len(subs)} employers, {len(todo)} to read ({MODE}); numbers from {FLOOR}, posted since {CUTD}", flush=True); t0 = time.time()
def save(): js("isolved_emps.json", emps); js("isolved_seen.json", sorted(seen)); js("isolved_cal.json", cal); js(RAWF, R)
with ThreadPoolExecutor(3) as ex:
    F = [ex.submit(employer, s) for s in todo]
    for c, f in enumerate(F, 1):
        f.result()
        if c % 200 == 0:
            with lk: save()
            print(f"  {c}/{len(todo)} employers, {n['pages']} postings opened, {sum(x['ts'] >= CUT for x in R)} in the window ({time.time() - t0:.0f} s)", flush=True)
        if stop.is_set(): break
save(); print(f"isolved {tag}: {n['maps']} employers, {n['pages']} postings opened, {sum(x['ts'] >= CUT for x in R)} in the window, gone {n['gone']}, errors {n['err']}{'; REFUSED ' + why[0] + ', paused 1 h' if why else ''} ({time.time() - t0:.0f} s)")
