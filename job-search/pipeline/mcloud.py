"""mcloud.py <tag> [days=7] -> this week's openings of employers whose career site loads its list from the shared m-cloud job service (added 2026-12-29).

These sites (Vanguard, Travelers, Home Depot, Northwell, Western Union ...) publish a page map without their job pages, so sites.py sees nothing there; the
page itself asks https://jobsapi-google.m-cloud.io/api/job/search (no key, no robots.txt) for the list. MC = employer -> the company id its page names.
Newest first until the window ends, 50 at a time, 1.5 s apart; the first refusal pauses the host for an hour. harvest.py then screens the rows offline
(HARVEST_FROM) -> harvest/mc_<tag>.json, raw rows in mc_<tag>_raw.json. New employers: a career page whose source names "m-cloud.io" and "companies/<id>"."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; HOST = "jobsapi-google.m-cloud.io"; BLK = os.path.join(HERE, "blocks.json"); T0 = time.time()
CUT = ((T0 - 8 * 3600 - DAYS * 86400) // 86400) * 86400   # whole Pacific days, like harvest.py
# 2026-12-30: Vanguard and Travelers taken out, their career sites' terms forbid robots
MC = {"The Home Depot": "8454851f-07b7-4e4c-9b5f-00e0ffbfcb09", "Northwell Health": "12c4c7c9-29cb-4cff-a16c-4ae0d974c00a",
      "Southern California Edison": "3f187166-f813-42e8-b28c-afdaec98d345", "Western Union": "0b870832-cfbe-4c44-8c99-caab9b570f2a", "Stellantis": "16115603-6c1b-4c45-b544-238a4e6c51b3",
      "Point B": "d93dc72e-c873-4787-93c1-ee61a1ae8002"}
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/130.0 Safari/537.36", "Accept": "application/json"}
strip = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
if time.time() < float((json.load(open(BLK)).get(HOST) or {}).get("until", 0) or 0): sys.exit(HOST + " is paused")
rows = {}; stop = ""
for co, cid in MC.items():
    off = n = 0; tot = None
    while off < 3000 and not stop:
        q = urllib.parse.urlencode({"pageSize": 50, "offset": off, "companyName": "companies/" + cid, "orderBy": "posting_publish_time desc"})
        try: d = json.loads(urllib.request.urlopen(urllib.request.Request(f"https://{HOST}/api/job/search?{q}", headers=UA), timeout=50).read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 406, 429, 503):
                b = json.load(open(BLK)); b[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "mcloud.py"}
                json.dump(b, open(BLK + ".tmp%d" % os.getpid(), "w"), indent=1); os.replace(BLK + ".tmp%d" % os.getpid(), BLK); stop = f"refused {e.code}"
            break
        except Exception as e: print(co, type(e).__name__, str(e)[:80]); break
        S = [x.get("job", x) for x in d.get("searchResults") or []]; tot = d.get("totalHits"); old = 0
        for j in S:
            ts = datetime.datetime.strptime(str(j.get("open_date"))[:10], "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc).timestamp() if j.get("open_date") else 0
            if ts < CUT: old += 1; continue
            locs = [", ".join(str(x) for x in (j.get("primary_city"), j.get("primary_state"), j.get("primary_country")) if x)] + [", ".join(str(x) for x in (a.get("addtnl_city") or a.get("city"), a.get("addtnl_state") or a.get("state"), a.get("addtnl_country") or a.get("country")) if x) for a in j.get("addtnl_locations") or [] if isinstance(a, dict)]
            jd = strip(j.get("description")); u = str(j.get("url") or "").replace("http://", "https://"); n += 1
            rows[u] = dict(ats="other", board=HOST, company=co, title=strip(j.get("title")), url=u, apply_url=u, ts=ts, locs=[l for l in locs if l][:8], remote=bool(re.search(r"\b(remote|virtual)\b", " ".join(locs) + " " + str(j.get("title")), re.I)), wp="", emp=str(j.get("employment_type") or ""), pay="", jd=jd[:16000])
        off += 50; time.sleep(1.5)
        if not S or old > len(S) * 0.6 or (tot and off >= tot): break
    print(f"{co}: {tot} openings, {n} of the window", flush=True)
    if stop: print(stop); break
rp = f"{OUTD}/mc_{tag}_raw.json"; json.dump(list(rows.values()), open(rp, "w")); print(len(rows), "postings of the window")
env = dict(os.environ, HARVEST_FROM=rp, HARVEST_ALL="1", HARVEST_UNLEVELED="1", HARVEST_UNLEV_BAY="180000", GATES_NO_CAP="1")
r = subprocess.run([sys.executable, os.path.join(HERE, "harvest.py"), "mc_" + tag, str(int(DAYS)), "all"], cwd=HERE, env=env, capture_output=True, text=True, timeout=300); print("\n".join(l[:260] for l in r.stdout.splitlines() if l.startswith("harvest ") or l.startswith("  2")))
