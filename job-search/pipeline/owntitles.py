#!/usr/bin/env python3
"""owntitles.py <tag> [pages=8]: new roles on careers pages that no job board carries.
owntitles_pages.json lists companies whose own careers page shows the openings itself (no Ashby / Lever / Greenhouse ... board behind it; found by siteboards.py). Such pages show no posting date,
so each run remembers the engineering / product / leadership titles it saw ($SC/harvest/own_titles.json: page -> title -> first day seen) and prints only titles that were not there at the last good
read: their first-seen day is the posting day (at most one run old). A page read for the first time only sets the baseline. Requests a page makes to job boards are stopped (they never reach the
board); robots.txt was checked by siteboards.py when the page was added. Read the posting before listing a role: place, office days, pay, level."""
import sys, json, asyncio, re, os, time
from playwright.async_api import async_playwright
H = os.path.dirname(os.path.abspath(__file__)) + "/"; SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"
tag = sys.argv[1]; N = int(sys.argv[2]) if len(sys.argv) > 2 else 8; TODAY = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600)); MEM = SC + "own_titles.json"
for _n in ("ENG", "LEVEL", "NO"): exec(re.search(r"^%s = re\.compile\(.*\)$" % _n, open(H + "harvest.py").read(), re.M).group(0))
BOARD = re.compile(r"ashbyhq|lever\.co|greenhouse\.io|workable\.com|rippling\.com|gem\.com|bamboohr|breezy\.hr|pinpointhq|teamtailor|recruitee|smartrecruiters|myworkday|jobvite|kula\.ai|dover\.(com|io)|paylocity|applytojob|hibob|personio|comeet|polymer\.co|getro")
BAD = re.compile(r"google-analytics|googletagmanager|doubleclick|facebook|hotjar|segment\.(io|com)|intercom|hubspot|linkedin|clarity\.ms|sentry|datadog|fullstory|youtube|vimeo|mixpanel|amplitude|posthog")
PEOPLE = re.compile(r"\b(our|we|you|your|the|is|are|was|with|joined|previously|former|ex-)\b|[,@:]\s|\.$", re.I)   # sentences and staff bios, not openings
key = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
def titles(t):
    L = [re.sub(r"\s+", " ", x).strip() for x in t.split("\n")]; L = [x for x in L if x]; out = {}
    for i, x in enumerate(L):
        x = re.split(r"\s[|·•→]\s|\s{2,}", x)[0].strip(" →»›+-")
        x = re.sub(r"(?i)\s*(learn more|apply( now| here)?|view( job| role| details)?|read more)$", "", x); x = re.sub(r"(?<=[a-z)\]])(Remote|Hybrid|On-?site)\b.*$", "", x).strip(" -–")   # place glued to the title ("…(Customer Facing)Remote - USALearn more")
        if 6 < len(x) < 95 and ENG.search(x) and LEVEL.search(x) and not NO.search(x) and not PEOPLE.search(x): out.setdefault(key(x), [x, " / ".join(L[i + 1:i + 4])[:140]])
    return out
async def one(b, c):
    ctx = await b.new_context(viewport={"width": 1280, "height": 900}); pg = await ctx.new_page()
    async def rt(r):
        u = r.request.url
        if BOARD.search(re.sub(r"^https?://([^/]+).*", r"\1", u)) or BAD.search(u) or r.request.resource_type in ("image", "media", "font"): await r.abort()
        else: await r.continue_()
    await pg.route("**/*", rt)
    try:
        a = await pg.goto(c["url"], wait_until="domcontentloaded", timeout=20000)
        if a and a.status in (401, 403, 429, 503): return None, f"HTTP {a.status}"
        await pg.wait_for_timeout(4000); return titles(await pg.evaluate("document.body ? document.body.innerText : ''")), ""
    except Exception as e: return None, type(e).__name__
    finally: await ctx.close()
async def main():
    import never_hosts; C = [c for c in json.load(open(H + "owntitles_pages.json")) if c["url"].split("/")[2].lower() not in never_hosts.SWEEP]; M = json.load(open(MEM)) if os.path.exists(MEM) else {}; new, bad, first = [], {}, 0; q = asyncio.Queue(); t0 = time.time(); n = 0
    for c in C:
        if not c.get("no"): q.put_nowait(c)
    def save():
        with open(MEM + ".tmp", "w") as f: json.dump(M, f, indent=0)
        os.replace(MEM + ".tmp", MEM)
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox"])
        async def w():
            nonlocal n, first
            while not q.empty():
                c = q.get_nowait()
                try: T, err = await asyncio.wait_for(one(b, c), 40)
                except Exception as e: T, err = None, type(e).__name__
                n += 1
                if T is None: bad[c["url"]] = err
                elif c["url"] not in M: M[c["url"]] = {k: [v[0], TODAY] for k, v in T.items()}; first += 1
                else:
                    for k, v in T.items():
                        if k not in M[c["url"]]: M[c["url"]][k] = [v[0], TODAY]; new.append({"company": c["name"], "title": v[0], "url": c["url"], "near": v[1], "first_seen": TODAY, "loc": c.get("loc") or ""})
                if n % 40 == 0: save()
        await asyncio.gather(*[w() for _ in range(N)]); await b.close()
    save(); json.dump(new, open(SC + f"own_titles_{tag}.json", "w"), indent=1)
    print(f"owntitles {tag}: pages {n} | first time {first} | not readable {len(bad)} | new titles {len(new)} | {int(time.time() - t0)} s")
    for x in new: print(f"  NEW {x['company'][:28]:28} | {x['title'][:70]:70} | {x['near'][:90]} | {x['url'][:70]}")
asyncio.run(main())
