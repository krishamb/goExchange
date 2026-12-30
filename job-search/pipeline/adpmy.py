"""adpmy.py <tag> <days> [client,client,...] -> career sites on ADP "My Jobs" (myjobs.adp.com/<client>/cx/job-listing; added 2026-12-30).

Used by employers on ADP's larger recruiting product (World Wide Technology, Stellantis, FedEx, Symetra, Mercury Systems, ADP itself ...).
No robots.txt, no terms page beyond ADP's privacy statement. Each list is opened in a browser as a visitor sees it (images and trackers off, three
tabs, about one page a second); the page loads its own data and its own "Next Page" button is used. No request is made up here.

Posting day: the pages show none. Job numbers (reqId) come from one counter for all employers, so a number above the highest one known from
BEFORE the window was created inside it. The list is ordered newest posting first, so a role standing above such a number was (re)posted after it.
adpmy_cal.json holds {day: highest number seen up to that day}; every run adds its own day. Dates printed are "on or after" days, not exact ones:
settle the true day before a role is announced (DirectEmployers, the employer's own page).

Applying works without a person (proven 2026-12-30): RULES.md, "ADP My Jobs".
Output: $HARVEST/adpmy_<tag>_raw.json (all roles in the window), adpmy_<tag>.json (kept)."""
import asyncio, glob, html, json, os, re, sys, time
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ.setdefault("GATES_NO_CAP", "1"); import gates as g
OUTD = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest"
CL, CAL, BLK, H = os.path.join(HERE, "adpmy_clients.json"), os.path.join(HERE, "adpmy_cal.json"), os.path.join(HERE, "blocks.json"), "myjobs.adp.com"
tag, days = (sys.argv[1] if len(sys.argv) > 1 else "x"), int(sys.argv[2]) if len(sys.argv) > 2 else 7
hsrc = open(os.path.join(HERE, "harvest.py"), encoding="utf-8").read(); NS = {"re": re, "os": os}
for nm in ("ENG", "LEVEL", "NO", "JUNIOR", "NONUS", "USOK", "BAY", "BAY_SURE", "US_CITY", "EAST", "NY_LEAD", "STAFF"):
    m = re.search(rf"^{nm} = re\.compile\(.*\)", hsrc, re.M)
    if m: exec(m.group(0), NS)
exec(hsrc[hsrc.index("def loc_ok("):hsrc.index("STAFF = re.compile(")], NS); exec(hsrc[hsrc.index("def pay_max("):hsrc.index("def txt(")], NS)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
cl_ = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s or "")))).strip()
STOP, DONE = {"refused": 0, "why": ""}, [0]

def clients():
    d = json.load(open(CL)) if os.path.exists(CL) else {}
    for f in glob.glob(os.path.join(OUTD, "*.json")):          # new employers from the other sweeps (National Labor Exchange, JobTarget ...)
        if time.time() - os.path.getmtime(f) > 3 * 86400 or os.path.getsize(f) > 90e6: continue
        for c in re.findall(r"myjobs\.adp\.com/([A-Za-z0-9_-]+)/cx", open(f, encoding="utf-8", errors="replace").read()):
            if c != "public" and c not in d: d[c] = {"since": time.strftime("%F", time.gmtime())}   # "apply" is ADP's own career site
    return d

def floor_no(cut):
    c = json.load(open(CAL)); v = [n for d, n in c.items() if d < cut]
    return max(v) if v else max(c.values())

async def block(route):
    r = route.request
    if r.resource_type in ("image", "font", "media") or re.search(r"google-analytics|googletagmanager|doubleclick|facebook|hotjar|linkedin\.com|demdex|adobedtm", r.url): await route.abort()
    else: await route.continue_()

async def one(ctx, c, lo, out, st):
    pg = await ctx.new_page(); await pg.route("**/*", block); rows, n = [], 0; name = c
    def bad(r):
        if r.status in (403, 406, 429, 503) and "adp.com" in r.url and re.search(r"job-listing|job-requisitions|career-site", r.url): STOP["refused"] = r.status; STOP["why"] = r.url[:80]
    pg.on("response", bad); who = {}
    async def named(r):
        if re.search(rf"/public/staffing/v1/career-site/{re.escape(c)}(\?|$)", r.url):
            try: who["n"] = ((await r.json()).get("clientName") or "").strip()
            except Exception: pass
    pg.on("response", lambda r: asyncio.ensure_future(named(r)))
    try:
        async with pg.expect_response(lambda r: "apply-custom-filters" in r.url and r.request.method == "GET", timeout=35000) as ri:
            await pg.goto(f"https://{H}/{c}/cx/job-listing", wait_until="domcontentloaded", timeout=45000)
        j = await (await ri.value).json(); st["total"] = j.get("count") or 0
        while True:
            L = j.get("jobRequisitions") or []; n += 1; rows += L
            if not any(int(x.get("reqId") or 0) > lo for x in L) or len(rows) >= (j.get("count") or 0) or n >= 8 or STOP["refused"]: break
            b = pg.locator("button", has_text=re.compile("^\\s*Next Page\\s*$")).or_(pg.get_by_role("button", name="Next Page")).first
            async with pg.expect_response(lambda r: "apply-custom-filters" in r.url and r.request.method == "GET", timeout=25000) as ri: await b.click(timeout=8000)
            j = await (await ri.value).json(); await pg.wait_for_timeout(700)
        name = re.sub(r"(?i)^\s*careers?\s*[|:-]\s*|\s*(external |internal )?(career(s)?|jobs?)( site| center| page)?s?\s*$|,?\s+(holding|holdings)?,?\s*(inc|llc|l\.l\.c|corp|corporation|co|ltd|lp)\.?\s*$", "", who.get("n") or (await pg.title()) or c).strip() or c
    except Exception as e: st["err"] = str(e).split("\n")[0][:90]
    finally: await pg.close()
    last = max((i for i, x in enumerate(rows) if int(x.get("reqId") or 0) > lo), default=-1)   # everything above the lowest new number was posted after it
    for i, x in enumerate(rows[:last + 1]):
        rid = str(x.get("reqId")); locs = []
        for l in x.get("requisitionLocations") or []:
            a = l.get("address") or {}; locs.append(", ".join(v for v in (a.get("cityName"), (a.get("countrySubdivisionLevel1") or {}).get("codeValue") or (a.get("countrySubdivisionLevel1") or {}).get("longName"), (a.get("country") or {}).get("codeValue")) if v))
        jd = cl_(x.get("jobDescription")) + " " + cl_(x.get("jobQualifications"))
        out.append(dict(ats="adp", board=c, company=name, title=(x.get("publishedJobTitle") or x.get("jobTitle") or "").strip(), url=f"https://{H}/{c}/cx/job-details?reqId={rid}", apply_url=f"https://{H}/{c}/cx/job-details?reqId={rid}",
                        reqid=x.get("clientRequisitionID"), no=int(rid), new_no=int(rid) > lo, locs=locs, wtype=x.get("workLevelCode"), jd=jd))
    st["pages"], st["read"], st["in_window"] = n, len(rows), last + 1

async def main():
    b = json.load(open(BLK))
    if time.time() < float(b.get(H, {}).get("until", 0) or 0): print("paused:", H); return
    d = clients(); only = [c for c in sys.argv[3].split(",") if c] if len(sys.argv) > 3 else []; todo = only or [c for c, v in d.items() if not v.get("off")]
    cut = time.strftime("%F", time.gmtime(time.time() - 8 * 3600 - days * 86400)); lo = floor_no(cut); out, stats, t0 = [], {}, time.time(); print(f"adpmy {tag}: {len(todo)} career sites, roles posted since {cut} (numbers above {lo})", flush=True)
    async with async_playwright() as p:
        br = await p.chromium.launch(); q = asyncio.Queue(); [q.put_nowait(c) for c in todo]
        async def work():
            ctx = await br.new_context(user_agent=UA, viewport={"width": 1280, "height": 900})
            while not q.empty() and not STOP["refused"]:
                c = q.get_nowait(); st = stats[c] = {}; await one(ctx, c, lo, out, st); await asyncio.sleep(0.8)
                DONE[0] += 1
                if DONE[0] % 40 == 0: print(f"  ... {DONE[0]}/{len(todo)} sites, {len(out)} roles in the window, {int(time.time() - t0)} s", flush=True)
            await ctx.close()
        await asyncio.gather(*(work() for _ in range(3))); await br.close()
    if STOP["refused"]:
        b = json.load(open(BLK)); b[H] = {"until": time.time() + 3600, "code": STOP["refused"], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}; json.dump(b, open(BLK + ".am", "w"), indent=1); os.replace(BLK + ".am", BLK); print("REFUSED", STOP, "- paused 1 h")
    for c, st in stats.items():
        v = d.setdefault(c, {}); v["last"] = time.strftime("%F", time.gmtime()); v["total"] = st.get("total", v.get("total"))
        if st.get("err") and not st.get("total"): v["fails"] = v.get("fails", 0) + 1; v["off"] = True if v["fails"] >= 3 else v.get("off", False)
        else: v.pop("fails", None); v.pop("off", None)
    json.dump(d, open(CL + ".t", "w"), indent=0, sort_keys=True); os.replace(CL + ".t", CL)
    if out and not only:
        c = json.load(open(CAL)); k = time.strftime("%F", time.gmtime(time.time() - 8 * 3600)); c[k] = max(c.get(k, 0), max(x["no"] for x in out)); json.dump(c, open(CAL + ".t", "w"), indent=0, sort_keys=True); os.replace(CAL + ".t", CAL)
    json.dump(out, open(f"{OUTD}/adpmy_{tag}_raw.json", "w")); keep, C = [], {}
    for x in out:
        t = x["title"]; s = x["jd"]; rem = bool(re.search(r"(?i)\bremote\b", t + " " + " ".join(x["locs"]))) or bool(re.search(r"(?i)\b(fully|100%) remote\b|\bremote (position|role|opportunity)\b|this (position|role) is remote|work remotely from anywhere", s)); hyb = bool(re.search(r"(?i)\bhybrid\b", s))
        why = "title" if not NS["ENG"].search(t) or NS["NO"].search(t) or NS["JUNIOR"].search(t) else ""
        if not why: ok, w = NS["loc_ok"](x["locs"], rem, "remote" if rem else "hybrid" if hyb else ""); x["why_loc"] = w; why = "" if ok else "place: " + w[:44]
        if not why:
            pm = NS["pay_max"](s); x["pay"] = pm
            if pm and 60000 <= pm < 180000: why = "pay"
        if not why: ok, r = g.allow(x["company"], t, x["url"]); why = "" if ok else "gate: " + r[:44]
        if why: C[why] = C.get(why, 0) + 1; continue
        keep.append(x)
    json.dump(keep, open(f"{OUTD}/adpmy_{tag}.json", "w")); err = {c: s["err"] for c, s in stats.items() if s.get("err")}
    print(f"adpmy {tag}: {len(stats)} sites read in {int(time.time() - t0)} s, {sum(s.get('read', 0) for s in stats.values())} roles seen, {len(out)} in the window, kept {len(keep)}, no answer from {len(err)} | {sorted(C.items(), key=lambda kv: -kv[1])[:10]}")
    for x in sorted(keep, key=lambda x: -x["no"]): print(f"  + {'new number' if x['new_no'] else 're-posted? '} {x['no']} | {x['company'][:28]:28} | {x['title'][:70]:70} | {' / '.join(x['locs'])[:60]} | pay {x.get('pay')} | {x['url']}")
if __name__ == "__main__": asyncio.run(main())
