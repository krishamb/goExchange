"""wdsettle.py <tag of wdjobs.py> [max reads=20]  -> reads the postings wdjobs.py found, one every WDJ_GAP (75) seconds, and screens them with harvest.py's rules (added 2026-12-30).

Workday's own data of ONE posting (/wday/cxs/<tenant>/<site>/job/<path>) carries the day it was posted, places, remote type and the text. Best titles first; a posting that is already in rows.json or
reviewed_out.json is skipped; one older than the window goes to reviewed_out.json by itself. The first refusal pauses myworkdayjobs.com for an hour and ends the run. Results: harvest/wdjs_<tag>.json."""
import calendar, html, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ["GATES_NO_CAP"] = "1"; import gates as g, rows as R
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"; HOST = "myworkdayjobs.com"; BLK = os.path.join(HERE, "blocks.json")
tag = sys.argv[1]; MAX = int(sys.argv[2]) if len(sys.argv) > 2 else 20; GAP = float(os.environ.get("WDJ_GAP") or 75); CUTD = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - 7 * 86400))
left = lambda: float((json.load(open(BLK)).get(HOST) or {}).get("until") or 0) - time.time()
if left() > 0: print(f"paused: {HOST} for another {left() / 60:.0f} min"); sys.exit(0)
UA = {"User-Agent": "Mozilla/5.0 (compatible; Claude-User/1.0; +https://support.anthropic.com)", "Accept": "application/json"}
H = json.load(open(f"{OUTD}/wdj_{tag}.json")); RV = json.load(open(os.path.join(HERE, "reviewed_out.json"))); num = lambda u: re.sub(r"-\d{1,2}$", "", u.rsplit("_", 1)[-1]).lower()
have = {num(u) for u in RV if HOST in u} | {num(x.get("url") or "") for x in R.load() if HOST in (x.get("url") or "")}
rp = f"{OUTD}/wdjs_{tag}_raw.json"; raw = {x["url"]: x for x in json.load(open(rp))} if os.path.exists(rp) else {}
todo = [h for h in H if num(h["url"]) not in have and h["url"] not in raw and g.allow(h["company"], h["title"])[0]]; todo.sort(key=lambda h: R.rank(h["title"]))
txt = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip(); n = 0; stop = "done"
PAY = re.compile(r"\$\s?(\d{2,3}(?:,\d{3})+|\d{2,3}[kK])(?:\.\d+)?\s*(?:-|–|—|to|and)\s*\$?\s?(\d{2,3}(?:,\d{3})+|\d{2,3}[kK])")
print(f"wdsettle {tag}: {len(H)} found, {len(todo)} to read, {min(MAX, len(todo))} now", flush=True)
if not todo: sys.exit(0)
for i, h in enumerate(todo[:MAX]):
    if i: time.sleep(GAP)
    if left() > 0: stop = "paused by another tool"; break
    s = urllib.parse.urlsplit(h["url"]); ten = s.netloc.split(".")[0]; site, path = re.match(r"/(?:[a-z]{2}-[A-Z]{2}/)?([^/]+)/job/(.+)$", s.path).groups()
    try: j = json.loads(urllib.request.urlopen(urllib.request.Request(f"https://{s.netloc}/wday/cxs/{ten}/{site}/job/{path}", headers=UA), timeout=40).read()).get("jobPostingInfo") or {}
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503) and not (e.code == 403 and b"S22" in e.read(400)):
            d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": str(e.code), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "host": s.netloc, "note": f"wdsettle.py, single postings {GAP:g} s apart"}
            json.dump(d, open(BLK + ".tmp", "w"), indent=1); os.replace(BLK + ".tmp", BLK); stop = f"refused {e.code} by {s.netloc}"; break
        RV.setdefault(h["url"], {"company": h["company"], "title": h["title"], "why": f"posting gone ({e.code})", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}); continue
    except Exception as e: print("   ?", str(e)[:100], h["url"][:110]); continue
    n += 1; day = j.get("startDate") or ""; po = re.search(r"(\d+)\+?\s+Days?\s+Ago", j.get("postedOn") or "")
    if po: day = min(day or "9", time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - int(po[1]) * 86400)))   # "Posted 17 Days Ago" beats a refreshed start date
    jd = txt(j.get("jobDescription")); m = PAY.search(jd); locs = [x for x in [j.get("location")] + (j.get("additionalLocations") or []) if x]; rt = j.get("remoteType") or ""
    print(f"  {day or 'no day'} | {h['company'][:26]} | {(j.get('title') or h['title'])[:74]} | {'; '.join(locs)[:60]} | {rt} | {m[0] if m else 'pay not stated'} | {h['url']}", flush=True)
    if day and day < CUTD: RV.setdefault(h["url"], {"company": h["company"], "title": j.get("title") or h["title"], "why": f"posted {day}", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}); raw[h["url"]] = {"ats": "workday", "board": ten, "company": h["company"], "title": j.get("title") or h["title"], "url": h["url"], "ts": 0, "locs": locs, "remote": False, "wp": rt, "emp": "", "pay": "", "jd": ""}; continue
    raw[h["url"]] = {"ats": "workday", "board": ten, "company": h["company"], "title": j.get("title") or h["title"], "url": h["url"], "ts": calendar.timegm(time.strptime(day[:10], "%Y-%m-%d")) + 43200 if day else None, "locs": locs,
                     "remote": bool(re.search(r"(?i)remote|virtual|home", " ".join([rt] + locs))) and not re.search(r"(?i)hybrid|on-?site", rt), "wp": rt, "emp": j.get("timeType") or "", "pay": m[0] if m else "", "jd": jd}
json.dump(list(raw.values()), open(rp + ".tmp", "w")); os.replace(rp + ".tmp", rp); p = os.path.join(HERE, "reviewed_out.json"); cur = json.load(open(p)); [cur.setdefault(k, v) for k, v in RV.items()]; json.dump(cur, open(p + ".tmp", "w"), indent=1); os.replace(p + ".tmp", p)
print(f"wdsettle {tag}: {stop}, {n} postings read, {len(todo) - n} left")
r = subprocess.run([sys.executable, "harvest.py", f"wdjs_{tag}", "7", "all"], cwd=HERE, env={**os.environ, "HARVEST_ALL": "1", "HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000", "HARVEST_FROM": rp}, capture_output=True, text=True, timeout=300)
print([l[:420] for l in (r.stdout + r.stderr).splitlines() if l.startswith("harvest")] or (r.stdout + r.stderr)[-400:]); print(subprocess.run([sys.executable, "newkept.py", f"{OUTD}/wdjs_{tag}.json"], cwd=HERE, capture_output=True, text=True).stdout[:3000])
