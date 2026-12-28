"""gem.py <tag> [days=7] [board,board] -> job boards hosted by Gem (jobs.gem.com/<board>), read through Gem's public Job Board API (added 2026-12-28).

GET https://api.gem.com/job_board/v0/<board>/job_posts/ returns every open post with title, place, work type, first publication time and full text; no key.
Boards: gem_boards.json (names found in the public Common Crawl index). One request per GEM_GAP (1.2 s). The first 401 / 403 / 406 / 429 / 503 pauses api.gem.com
for an hour in blocks.json and ends the run; a 404 is a board that no longer exists. The final screen is harvest.py, offline. Output in <scratchpad>/harvest/:
gem_<tag>_raw.json (posts in the window), gem_<tag>.json (kept rows; read them by hand). No personal data."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); H = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; BLK = os.path.join(HERE, "blocks.json")
tag = sys.argv[1]; days = int(sys.argv[2]) if len(sys.argv) > 2 else 7; ONLY = sys.argv[3].split(",") if len(sys.argv) > 3 else []; GAP = float(os.environ.get("GEM_GAP", "1.2"))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36", "Accept": "application/json"}
CUT = time.mktime(time.gmtime(time.time() - 8 * 3600)[:3] + (0, 0, 0, 0, 0, 0)) - days * 86400   # 00:00 of the Pacific day N days ago
def b(): return json.load(open(BLK))
def txt(x): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()
def ts(x):
    try: return datetime.datetime.fromisoformat((x or "").replace("Z", "+00:00")).timestamp()
    except Exception: return 0
if time.time() < float((b().get("api.gem.com") or {}).get("until", 0) or 0): sys.exit("api.gem.com is paused")
L = ONLY or json.load(open(os.path.join(HERE, "gem_boards.json"))); raw, n, live, gone, months, t0 = [], 0, 0, 0, {}, time.time()
for i, s in enumerate(L):
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://api.gem.com/job_board/v0/{urllib.parse.quote(s)}/job_posts/", headers=UA), timeout=40) as r: d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            c = b(); c["api.gem.com"] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": e.read(200).decode("utf-8", "replace")[:120]}; json.dump(c, open(BLK + ".gem", "w"), indent=1); os.replace(BLK + ".gem", BLK); print("REFUSED", e.code, s, i, flush=True); break
        gone += 1; time.sleep(GAP); continue
    except Exception: gone += 1; time.sleep(GAP); continue
    live += 1
    for j in d if isinstance(d, list) else []:
        n += 1; t = ts(j.get("first_published_at") or j.get("created_at")); m = time.strftime("%Y-%m", time.gmtime(t)) if t else "?"; months[m] = months.get(m, 0) + 1
        if t < CUT: continue
        O = [((o.get("location") or {}).get("name") if isinstance(o.get("location"), dict) else "") or o.get("name") or "" for o in (j.get("offices") or [])]; locs = [x for x in dict.fromkeys([((j.get("location") or {}).get("name") or "")] + O) if x]
        lt = (j.get("location_type") or "").replace("_", "-"); raw.append({"company": s, "board": s, "title": (j.get("title") or "").strip(), "url": j.get("absolute_url") or "", "apply_url": j.get("absolute_url") or "", "ats": "gem", "locs": locs or [""], "wp": lt, "remote": lt == "remote", "emp": (j.get("employment_type") or "").replace("_", " "), "pay": "", "ts": t, "jd": txt(j.get("content"))})
    if i % 50 == 49: print(f"  ... {i + 1}/{len(L)} | live {live} | posts {n} | in the window {len(raw)} | {time.time() - t0:.0f}s", flush=True)
    time.sleep(GAP)
json.dump(raw, open(H + f"gem_{tag}_raw.json", "w")); print(f"gem {tag}: {len(L)} boards, {live} live, {gone} gone | posts {n} | in the window {len(raw)} | months {dict(sorted(months.items())[-6:])}", flush=True)
if raw:
    env = dict(os.environ, HARVEST_FROM=H + f"gem_{tag}_raw.json", HARVEST_ALL="1", HARVEST_UNLEVELED="1", HARVEST_UNLEV_BAY="180000", GATES_NO_CAP="1")
    p = subprocess.run([sys.executable, "harvest.py", f"gem_{tag}", str(days), "all"], cwd=HERE, env=env, capture_output=True, text=True); print("\n".join((p.stdout + p.stderr[-600:]).splitlines()[-40:])[:6000])
