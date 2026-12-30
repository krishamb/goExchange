"""yc_boards.py <companies.json> [--add] -> find the public Ashby / Lever / Greenhouse job boards of hiring YC companies (2026-12-08).

Applicant 2026-12-08 ~12:20 AM PT: "Also apply to all YC Combinator jobs automatically". YC's own job pages show 20 postings
each and Work at a Startup applications need the applicant's YC sign-in (never used from the cloud), but most YC startups
also post on a public ATS board, which the hourly harvest screens and routes (Greenhouse -> cloud bot, Ashby / Lever ->
the applicant's Click Run). This finds those boards.
Input: the public YC company dataset (yc-oss, https://yc-oss.github.io/api/companies/hiring.json: name, slug, website,
all_locations, regions, isHiring). Companies hiring in the US / remote whose board is not yet in boards.json are probed
with up to two slugs (the YC slug and the website's domain stem): Ashby first, then Lever, then Greenhouse, one thread per
ATS host so the hosts run side by side, each host paced (Ashby / Lever 1.1 s, Greenhouse 3.2 s), blocks.json honoured and
the FIRST 401 / 403 / 406 / 429 / 503 from a host pauses that host 24 h and stops it. A board counts only when it lists at
least one job and names the company (Greenhouse: the board's name; Ashby / Lever: the company name or website in a posting),
so a generic slug owned by another employer is not taken.
Output: <SC>/harvest/yc_boards_<stamp>.json ([{company, yc_slug, website, ats, slug, jobs}]); --add also adds each found board
to boards.json (gates.add_board), so the next full hourly sweep screens their postings."""
import json, os, queue, re, sys, threading, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = os.path.join(SC, "harvest")
BLK = os.path.join(HERE, "blocks.json"); REFUSE = (401, 403, 406, 429, 503)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
API = {"ashby": "https://api.ashbyhq.com/posting-api/job-board/{}", "lever": "https://api.lever.co/v0/postings/{}?mode=json",
       "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}"}
GAP = {"ashby": 1.1, "lever": 1.1, "greenhouse": float(os.environ.get("YC_GH_GAP", "6.0"))}   # YC_GH_GAP=10 after a full Greenhouse sweep (2026-12-09 429)
CAP = int(os.environ.get("YC_MAX_PROBES", "0"))   # 2026-12-10: stop each host after this many probes this run (0 = no cap); the rest stay for the next run
ORDER = [a for a in ("ashby", "lever", "greenhouse") if a in os.environ.get("YC_HOSTS", "ashby,lever,greenhouse").split(",")]   # 2026-12-30: YC_HOSTS=ashby,lever while a Greenhouse round runs
lock = threading.RLock()   # 2026-12-14: reentrant, like harvest.py (a nested pause() under the lock must not freeze the run)

def blocked(h):
    try: return time.time() < float((json.load(open(BLK)).get(h) or {}).get("until") or 0)
    except Exception: return False
def pause(h, code):
    with lock:
        try: cur = json.load(open(BLK))
        except Exception: cur = {}
        cur[h] = {"until": time.time() + 3600, "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "by": "yc_boards.py"}
        (json.dump(cur, open(BLK + ".tmp%d" % os.getpid(), "w"), indent=1), os.replace(BLK + ".tmp%d" % os.getpid(), BLK))   # 2026-12-18: atomic (a reader never sees a half-written file)
def get(url):
    return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read())

def names_company(c, text):
    t = (text or "").lower()
    n = re.sub(r"\s*\(.*?\)", "", c["name"]).strip().lower()
    stem = c.get("_stem") or ""
    return (len(n) >= 3 and n in t) or (len(stem) >= 4 and stem in t)

def probe(ats, slug, c):
    """(jobs, ok, refused_code)"""
    try:
        if ats == "greenhouse":   # 2026-12-08: one request per probe (the meta + jobs pair drew a 429 after 78 probes)
            jobs = get(API[ats].format(urllib.parse.quote(slug)) + "/jobs").get("jobs", [])
            names = " ".join({(j.get("company_name") or "") for j in jobs[:20]})
            return len(jobs), bool(jobs) and names_company(c, names), None
        d = get(API[ats].format(urllib.parse.quote(slug)))
        jobs = d.get("jobs", []) if ats == "ashby" else d
        text = " ".join((j.get("descriptionPlain") or j.get("description") or "")[:4000] + " " + (j.get("additionalPlain") or "")[:2000] for j in jobs[:5]) if jobs else ""
        return len(jobs), bool(jobs) and names_company(c, text), None
    except urllib.error.HTTPError as e:
        return 0, False, (e.code if e.code in REFUSE else None)
    except Exception:
        return 0, False, None

def main():
    src = sys.argv[1]; add = "--add" in sys.argv
    comps = json.load(open(src))
    STATE = os.path.join(OUTD, "yc_boards_state.json")   # 2026-12-08: resumable across container restarts
    try: st = json.load(open(STATE))
    except Exception: st = {}
    st.setdefault("found", []); st.setdefault("done", {a: [] for a in ORDER})
    done = {a: set(st["done"].get(a, [])) for a in ORDER}; have = {f["company"] for f in st["found"]}
    def save_state():
        with lock:
            st["done"] = {a: sorted(done[a]) for a in ORDER}; st["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            json.dump(st, open(STATE + ".tmp", "w"), indent=0); os.replace(STATE + ".tmp", STATE)
    B = json.load(open(os.path.join(HERE, "boards.json")))
    known = {k for v in B.values() for s in v for k in (g.norm(s), g.key(s))}
    todo = []
    for c in comps:
        loc = (c.get("all_locations") or "") + " " + " ".join(c.get("regions") or [])
        if not c.get("isHiring", True) or not re.search(r"United States|USA|\bUS\b|Remote|America|California|San Francisco", loc, re.I): continue
        if g.norm(c.get("slug") or "") in known or g.key(c.get("name") or "") in known or g.norm(c.get("name") or "") in known: continue
        if c.get("name") in have: continue
        host = re.sub(r"^www\.", "", urllib.parse.urlsplit(c.get("website") or "").hostname or "")
        c["_stem"] = host.split(".")[0] if host else ""
        cands = [s for s in dict.fromkeys([(c.get("slug") or "").lower(), c["_stem"].lower()]) if re.fullmatch(r"[a-z0-9][a-z0-9-]{2,}", s or "")]
        if cands: c["_cands"] = cands; todo.append(c)
    print(f"yc_boards: {len(comps)} companies, {len(todo)} to probe (US / remote hiring, board not known)", flush=True)
    found, stats = st["found"], {a: {"probed": 0, "found": 0, "stopped": None} for a in ORDER}
    Q = {a: queue.Queue() for a in ORDER}
    for c in todo: Q["ashby"].put(c)
    DONE = object(); Q["ashby"].put(DONE)
    def worker(a):
        nxt = ORDER[ORDER.index(a) + 1] if a != ORDER[-1] else None
        h = urllib.parse.urlsplit(API[a]).hostname
        while True:
            c = Q[a].get()
            if c is DONE:
                if nxt: Q[nxt].put(DONE)
                return
            hit = None
            if c.get("slug") in done[a]: pass   # probed on this ATS before a restart: not found there
            elif stats[a]["stopped"] is None:
                if blocked(h): stats[a]["stopped"] = "paused (blocks.json)"
                for slug in c["_cands"]:
                    if stats[a]["stopped"] is not None: break
                    if CAP and stats[a]["probed"] >= CAP: stats[a]["stopped"] = f"cap {CAP} probes reached"; break
                    time.sleep(GAP[a]); stats[a]["probed"] += 1
                    n, ok, refused = probe(a, slug, c)
                    if refused: pause(h, refused); stats[a]["stopped"] = f"HTTP {refused}: host paused 24 h"; print(f"  {a}: {stats[a]['stopped']}", flush=True); break
                    if ok: hit = {"company": c["name"], "yc_slug": c.get("slug"), "website": c.get("website"), "batch": c.get("batch"), "ats": a, "slug": slug, "jobs": n}; break
            if stats[a]["stopped"] is None and c.get("slug") not in done[a] and not hit: done[a].add(c.get("slug"))   # fully probed here, nothing found
            if hit:
                with lock: found.append(hit); stats[a]["found"] += 1
                print(f"  + {a:10} {slug:28} {c['name'][:40]} ({n} jobs)", flush=True)
                if add:
                    try: g.add_board(a, slug)
                    except Exception as e: print("  add_board failed", a, slug, e, flush=True)
                save_state()
            elif nxt: Q[nxt].put(c)
    ts = [threading.Thread(target=worker, args=(a,), daemon=True) for a in ORDER]
    for t in ts: t.start()
    last = time.time()
    while any(t.is_alive() for t in ts):
        time.sleep(5)
        if time.time() - last > 300:
            last = time.time(); print(f"  progress {time.strftime('%H:%M:%SZ', time.gmtime())}: {stats}", flush=True)
        save_state()
    out = os.path.join(OUTD, f"yc_boards_{time.strftime('%Y-%m-%d_%H%MZ', time.gmtime())}.json")
    json.dump(found, open(out, "w"), indent=1)
    print(f"yc_boards: found {len(found)} boards {stats} -> {out}", flush=True)
    save_state()
    left = {a: sum(1 for c in todo if c.get("slug") not in done[a] and c.get("name") not in {f["company"] for f in found}) for a in ORDER}
    print(f"not yet probed (run again after a pause ends): {left}", flush=True)

if __name__ == "__main__": main()
