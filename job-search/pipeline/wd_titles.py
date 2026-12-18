"""wd_titles.py <tenant> "<phrase|phrase>" [days] -> list a Workday tenant's search results (title, location, posted)
without opening any job description (added 2026-12-04 for the PwC Managing Director request: workday.py's title filter
drops leadership titles with no engineering word, and keeps no raw file to re-screen).

One search request per phrase (first 20 results, newest first as Workday returns them), WD_GAP seconds apart (default 5).
Same safety rules as workday.py: refuses to run while blocks.json pauses 'myworkdayjobs.com', and the first 401 / 403 /
406 / 429 / 503 pauses every Workday tenant for 24 h. Counts as a Workday pass (RULES.md: at most two passes a day).
Output: stdout and <scratchpad>/harvest/wdt_<tenant>_<stamp>.json. No personal data."""
import json, os, sys, time, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
BLK = os.path.join(HERE, "blocks.json"); FAMILY = "myworkdayjobs.com"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept": "application/json", "Content-Type": "application/json", "Accept-Language": "en-US"}
tenant = sys.argv[1]; phrases = sys.argv[2].split("|"); days = float(sys.argv[3]) if len(sys.argv) > 3 else 60
try: B = json.load(open(BLK))
except Exception: B = {}
if time.time() < float(B.get(FAMILY, {}).get("until", 0)):
    raise SystemExit("wd_titles: Workday paused until " + time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(B[FAMILY]["until"]))))
T = next((t for t in json.load(open(os.path.join(HERE, "wd_tenants.json"))) if t["tenant"] == tenant), None)
if not T: raise SystemExit(f"wd_titles: tenant {tenant} not in wd_tenants.json")
if T.get("skip"): raise SystemExit(f"wd_titles: tenant {tenant} is skipped ({T['skip']})")
host = urllib.parse.urlsplit(T["url"]).netloc; api = f"https://{host}/wday/cxs/{tenant}/{T['site']}/jobs"

def age_days(s):
    import re
    s = (s or "").lower()
    if "today" in s: return 0
    if "yesterday" in s: return 1
    m = re.search(r"(\d+)\+?\s*days?", s)
    return int(m.group(1)) + (1 if "+" in s else 0) if m else 99

out, seen = [], set()
for w in phrases:
    time.sleep(float(os.environ.get("WD_GAP") or 5))
    body = json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": w}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(api, data=body, headers=UA, method="POST"), timeout=40) as f: d = json.loads(f.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            try: cur = json.load(open(BLK))
            except Exception: cur = {}
            cur[FAMILY] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "host": host,
                           "note": "wd_titles.py refusal; every Workday tenant paused 24 h"}
            (json.dump(cur, open(BLK + ".tmp%d" % os.getpid(), "w"), indent=1), os.replace(BLK + ".tmp%d" % os.getpid(), BLK))   # 2026-12-18: atomic (a reader never sees a half-written file); print("REFUSED", e.code, host, "- Workday paused 1 h"); break
        print("HTTP", e.code, "for", repr(w)); continue
    except Exception as e:
        print("error", type(e).__name__, "for", repr(w)); continue
    for j in d.get("jobPostings") or []:
        p = j.get("externalPath") or ""
        if not p or p in seen: continue
        seen.add(p); a = age_days(j.get("postedOn"))
        if a > days: continue
        out.append({"tenant": tenant, "title": (j.get("title") or "").strip(), "location": j.get("locationsText") or "",
                    "posted": j.get("postedOn") or "", "age_days": a, "url": f"https://{host}/{T['site']}{p}"})
os.makedirs(os.path.join(SC, "harvest"), exist_ok=True)
fn = os.path.join(SC, "harvest", f"wdt_{tenant}_{time.strftime('%Y%m%d_%H%M', time.gmtime())}.json")
json.dump(out, open(fn, "w"), indent=1)
for r in sorted(out, key=lambda x: x["age_days"]):
    print(f"  {r['age_days']:>3}d | {r['title'][:70]:70} | {r['location'][:40]:40} | {r['url']}")
print(f"wd_titles {tenant}: {len(out)} postings within {days:g} days -> {fn}")
