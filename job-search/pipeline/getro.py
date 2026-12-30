"""getro.py <tag> [hours=48] -> VC / crypto portfolio job boards built on Getro (rebuilt 2026-11-28).

Each board's search page (https://<board>/jobs?q=<word>) carries its results in __NEXT_DATA__ (initialState.jobs.found):
organization, title, the employer's own posting URL, createdAt, locations, work mode and pay. For every board and query
word this keeps the leadership / senior roles created inside the window that pass harvest.py's title / location / pay
rules and gates.allow, and it adds the employers' Greenhouse / Ashby / Lever board tokens it sees to boards.json (the
board list the hourly harvest reads). Sequential, 1.5 s apart; the first 401 / 403 / 406 / 429 / 503 from a host pauses
that host 24 h (blocks.json). Never used for the a16z (Consider) board."""
import json, os, re, sys, time, urllib.request, urllib.error, urllib.parse
import never_hosts; never_hosts.stop("getro.com")   # 2026-12-30
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest"); os.makedirs(OUTD, exist_ok=True)
tag = sys.argv[1]; HOURS = float(sys.argv[2]) if len(sys.argv) > 2 else 48
NOW = time.time(); CUT = NOW - HOURS * 3600
OLD_GETRO = 1795800480.0   # 2026-11-27T17:28Z: the old pipeline's last Getro VC / crypto run (vc1127a / crypto1127a) screened everything created before it
VC = ["jobs.generalcatalyst.com", "jobs.khoslaventures.com", "jobs.accel.com", "jobs.thrivecap.com", "jobs.luxcapital.com", "jobs.insightpartners.com",
      "jobs.menlovc.com", "careers.antler.co", "careers.bitkraft.vc", "jobs.8vc.com", "jobs.ggvc.com"]
CRYPTO = ["jobs.solana.com", "jobs.variant.fund", "jobs.multicoin.capital", "jobs.electriccapital.com", "jobs.dragonfly.xyz", "jobs.coinfund.io",
          "jobs.polychain.capital", "jobs.framework.ventures", "jobs.avax.network", "jobs.blockchaincapital.com", "jobs.dcg.co", "jobs.castleisland.vc",
          "jobs.placeholder.vc", "jobs.delphiventures.io", "jobs.nascent.xyz"]
VC_ADDED = ["jobs.sapphireventures.com", "jobs.lererhippeau.com", "jobs.madrona.com", "jobs.primary.vc", "jobs.nyca.com", "jobs.techstars.com",
            "jobs.drivecapital.com", "jobs.greycroft.com", "jobs.dcvc.com", "jobs.revolution.com", "jobs.fifthwall.com", "jobs.rre.com", "jobs.upfront.com",
            "jobs.nextview.vc", "jobs.basisset.com", "jobs.alleycorp.com", "jobs.summitpartners.com", "jobs.scalevp.com", "jobs.foundry.vc",
            "jobs.g2vp.com", "jobs.fprimecapital.com", "jobs.stripes.co", "jobs.oakhcft.com", "jobs.capitalfactory.com", "jobs.jumpcrypto.com",
            "jobs.nfx.com", "jobs.underscore.vc", "jobs.glasswing.vc", "jobs.ironspring.com", "jobs.lightbank.com", "jobs.trinityventures.com",
            "jobs.uncorkcapital.com", "jobs.signalfire.com", "jobs.battery.com"]   # Getro boards found 2026-11-29 (the old pipeline never read them)
try: VC_EXTRA = json.load(open(os.path.join(HERE, "getro_boards_extra.json")))   # 76 boards found by the VC-board agent 2026-11-30
except Exception: VC_EXTRA = []
VC_ADDED = VC_ADDED + [b for b in VC_EXTRA if b not in VC_ADDED]   # exempt from the old-pipeline cutoff, like VC_ADDED
BOARDS = [b for b in (os.environ.get("GETRO_BOARDS") or ",".join(VC + VC_ADDED + CRYPTO)).split(",") if b]
if os.environ.get("GETRO_HALF") in ("1", "2"):   # 2026-12-28: two runs side by side, the crypto funds first in both (one run needs ~70 minutes)
    _o = [b for b in CRYPTO if b in BOARDS]; _o += [b for b in dict.fromkeys(BOARDS) if b not in _o]; BOARDS = _o[int(os.environ["GETRO_HALF"]) - 1::2]
QUERIES = (os.environ.get("GETRO_QUERIES") or "CTO,VP,head,director,principal,staff,architect,manager,lead,senior,product").split(",")   # 2026-12-15 (vc lane): + senior, product   # single words (multi-word queries act as exact phrases)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
BLK = os.path.join(HERE, "blocks.json")
try: BLOCKS = json.load(open(BLK))
except Exception: BLOCKS = {}
def save_block(key, val):   # merge-on-write: other sweeps may have written blocks.json since this one started
    try: cur = json.load(open(BLK))
    except Exception: cur = {}
    cur[key] = val; BLOCKS[key] = val; (json.dump(cur, open(BLK + ".tmp%d" % os.getpid(), "w"), indent=1), os.replace(BLK + ".tmp%d" % os.getpid(), BLK))   # 2026-12-18: atomic (a reader never sees a half-written file)
src = open(os.path.join(HERE, "harvest.py")).read()
ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS", "USOK", "BAY", "US_CITY", "STAFF", "FRONTIER", "FIN", "EAST"):
    exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
exec(src[src.index("def loc_ok("):src.index("STAFF = re.compile(")], ns)
exec(src[src.index("def pay_max("):src.index("def txt(")], ns)
loc_ok, pay_max = ns["loc_ok"], ns["pay_max"]

def fetch(u):
    h = urllib.parse.urlsplit(u).hostname
    if time.time() < float(BLOCKS.get(h, {}).get("until", 0)): return None, "paused"
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r: return r.read().decode("utf-8", "replace"), 200
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            save_block(h, {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        return None, e.code
    except Exception as e: return None, type(e).__name__

TOKRX = [(re.compile(r"(?:job-)?boards\.greenhouse\.io/(?:embed/job_app\?for=)?([A-Za-z0-9_-]+)"), "greenhouse"),
         (re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9%._-]+)"), "ashby"), (re.compile(r"jobs\.lever\.co/([A-Za-z0-9_.-]+)"), "lever")]
B = json.load(open(os.path.join(HERE, "boards.json"))); known = {a: set(x.lower() for x in v) for a, v in B.items()}
newb = {a: set() for a in ("greenhouse", "ashby", "lever")}
seen, keep, why, read = set(), [], {}, 0
kept_ids = set()
def W(k): why[k] = why.get(k, 0) + 1
PART = os.path.join(OUTD, f"getro_{tag}_part.json"); DONEB = set()   # 2026-12-28: saved after every board (a run that hit its time limit lost 56 boards); the same tag continues
if os.path.exists(PART):
    _p = json.load(open(PART)); DONEB = set(_p["done"]); keep = _p["keep"]; why = _p["why"]; read = _p["read"]; kept_ids = set(_p["ids"]); newb = {a: set(v) for a, v in _p["newb"].items()}; print(f"continuing: {len(DONEB)} boards done, {len(keep)} kept")
for b in BOARDS:
    if b in DONEB: continue
    nb = 0
    for q in QUERIES:
        h, code = fetch(f"https://{b}/jobs?q={urllib.parse.quote(q)}")
        if h is None:
            print(f"  {b} q={q}: {code}");
            if code in (401, 403, 406, 429, 503, "paused"): break
            continue
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', h, re.S)
        try: found = json.loads(m.group(1))["props"]["pageProps"]["initialState"]["jobs"]["found"]
        except Exception: found = []
        for j in found:
            jid = j.get("id")
            if (b, jid) in seen: continue   # 2026-12-15 (vc lane): job ids are global but each board shows its own location subset
            seen.add((b, jid)); read += 1; nb += 1
            u = j.get("url") or ""
            for rx, a in TOKRX:
                mm = rx.search(u)
                if mm and mm.group(1).lower() not in known[a] and mm.group(1).lower() not in ("v1", "embed", "jobs"): newb[a].add(mm.group(1))
            ts = float(j.get("createdAt") or 0)
            if ts < CUT: W("older than window"); continue
            if ts < OLD_GETRO and b not in VC_ADDED and not os.environ.get("HARVEST_ALL"): W("screened by the old pipeline"); continue
            co = (j.get("organization") or {}).get("name") or ""; t = j.get("title") or ""
            if not ns["ENG"].search(t) or not ns["LEVEL"].search(t) or ns["NO"].search(t): W("title"); continue
            if ns["STAFF"].search(co): W("staffing"); continue
            if ns["FRONTIER"].search(co.strip()) and not ns["FIN"].search(t): W("frontier lab: finance roles only"); continue
            locs = list(j.get("searchableLocations") or []) or [x.get("name") or "" for x in j.get("locationDetails") or []]
            wm = (j.get("workMode") or "").replace("_", "")
            ok, lw = loc_ok(locs, wm == "remote", {"remote": "Remote", "hybrid": "Hybrid", "onsite": "OnSite"}.get(wm, ""))
            if not ok: W("location: " + lw); continue
            mx = j.get("compensationAmountMaxCents")
            FX = {"USD": 1, "CAD": 0.73, "EUR": 1.08, "GBP": 1.27, "INR": 0.012, "AUD": 0.66, "SGD": 0.74, "CHF": 1.12, "PLN": 0.25, "BRL": 0.18, "MXN": 0.055}   # rough USD rates
            cur = (j.get("compensationCurrency") or "USD").upper()
            if mx and (j.get("compensationPeriod") or "year") in ("year", "period_not_defined") and mx / 100 * FX.get(cur, 1) < 180000:
                W("pay below floor" + ("" if cur == "USD" else f" ({cur})")); continue   # non-USD pay is converted before the floor check
            if mx and cur not in FX: W(f"pay in {cur} (unknown rate)"); continue
            okg, gw = g.allow(co, t, u, extra=keep)
            if not okg: W("gate: " + gw.split("(")[0].strip()); continue
            slug = next((mm.group(1) for rx, _ in TOKRX for mm in [rx.search(u)] if mm), "")   # Getro sometimes names the wrong company
            if slug and g.norm(urllib.parse.unquote(slug)) not in (g.norm(co), g.key(co)):   # (e.g. Gusto jobs listed under "Trellis Health"):
                okg, gw = g.allow(urllib.parse.unquote(slug), t, u, extra=keep)          # gate the employer the posting URL names too
                if not okg: W("gate (employer in the URL): " + gw.split("(")[0].strip()); continue
            lm = re.search(r"linkedin\.com/jobs/view/[^/?#]*-at-([a-z0-9-]+?)-\d{6,}", u)   # LinkedIn links name the real employer ("...-at-databricks-449...", 2026-12-02: Tecton listing)
            if lm and g.norm(lm.group(1)) not in (g.norm(co), g.key(co)):
                okg, gw = g.allow(lm.group(1).replace("-", " "), t, u, extra=keep)
                if not okg: W("gate (employer in the URL): " + gw.split("(")[0].strip()); continue
            bm = re.search(r"[?&]board=([A-Za-z0-9_-]+)", u)   # a careers page embedding another employer's Greenhouse board (W&B jobs on coreweave.com, 2026-12-02)
            if bm and g.norm(bm.group(1)) not in (g.norm(co), g.key(co)):
                okg, gw = g.allow(bm.group(1), t, u, extra=keep)
                if not okg: W("gate (employer in the URL): " + gw.split("(")[0].strip()); continue
            if re.search(r"salesforce\.com/company/careers", u) and g.key(co) != "salesforce":   # Salesforce-owned companies post on salesforce.com
                okg, gw = g.allow("Salesforce", t, u, extra=keep)
                if not okg: W("gate (employer in the URL): " + gw.split("(")[0].strip()); continue
            if jid in kept_ids: continue   # one row per job across boards
            kept_ids.add(jid)
            keep.append({"board": b, "company": co, "title": t, "url": u, "created": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(ts)), "locs": locs, "work_mode": wm,
                         "pay": f"{(j.get('compensationAmountMinCents') or 0)/100:.0f}-{(mx or 0)/100:.0f} {j.get('compensationCurrency') or ''}".strip() if mx else "", "why_loc": lw})
        time.sleep(1.5)
    print(f"{b}: {nb} jobs", flush=True); DONEB.add(b)
    json.dump({"done": sorted(DONEB), "keep": keep, "why": why, "read": read, "ids": sorted(kept_ids, key=str), "newb": {a: sorted(v) for a, v in newb.items()}}, open(PART + ".tmp", "w")); os.replace(PART + ".tmp", PART)
added = {a: sorted(x for x in v if g.norm(x) not in {g.norm(y) for y in g.NEVER_READ_BOARDS.get(a, ())}) for a, v in newb.items()}   # 2026-12-04: never-read boards (gates.NEVER_READ_BOARDS: seatgeek, spacexglobal) are never added to boards.json
BA = os.path.join(HERE, "boards_added.json")   # boards added after the reset: harvest.py screens all their postings (no old-pipeline cutoff)
try: ba = json.load(open(BA))
except Exception: ba = {}
for a, v in added.items():
    if isinstance(ba.get(a), list): ba[a] = {x: "(listed earlier)" for x in ba[a]}   # 2026-12-15: boards_added.json holds 'ashby' as a list; setdefault on it crashed every run that found a new Ashby board
    for s_ in v: ba.setdefault(a, {}).setdefault(s_, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
json.dump(ba, open(BA, "w"), indent=1)
try: B = json.load(open(os.path.join(HERE, "boards.json")))   # merge-on-write: boards may have been added by hand while this ran
except Exception: pass
for a, v in added.items():   # append new tokens; keep the existing order (no re-sort, so diffs stay small)
    have = {x.lower() for x in B.get(a, [])}; B.setdefault(a, []).extend(x for x in sorted(v) if x.lower() not in have)
json.dump(B, open(os.path.join(HERE, "boards.json"), "w"), indent=0)
keep.sort(key=lambda r: r["created"], reverse=True)
json.dump(keep, open(os.path.join(OUTD, f"getro_{tag}.json"), "w"), indent=0)
print(f"getro {tag}: boards {len(BOARDS)} | jobs read {read} | kept {len(keep)} | new ATS boards { {a: len(v) for a, v in added.items()} } | dropped {dict(sorted(why.items(), key=lambda x: -x[1]))}")
for r in keep: print(f"  {r['created']} | {r['company'][:26]:26} | {r['title'][:60]:60} | {' / '.join(r['locs'])[:40]:40} | {r['pay'][:18]:18} | {r['url'][:110]}")
