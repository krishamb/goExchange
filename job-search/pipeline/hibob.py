"""hibob.py <tag> [days=7] -> career sites on HiBob ("Bob"), <company>.careers.hibob.com (added 2026-12-28).

Boards: hibob_boards.json (a list of subdomains, found in the public Common Crawl index). The career page itself loads its whole job
list in one request, /api/job-ad (title, site, country, work mode, posting time, pay where shown, full text): one GET per employer,
HB_GAP 1.1 s apart. The hosts have no robots.txt (every unknown path answers with the page itself). The first 401 / 403 / 406 / 429 /
503 pauses "careers.hibob.com" for an hour in blocks.json and ends the run. The final screen is harvest.py, offline. Output in
<scratchpad>/harvest/: hb_<tag>_raw.json (postings in the window), hb_<tag>.json (kept rows; read them by hand). No personal data."""
import json, os, re, subprocess, sys, time, html, urllib.request, urllib.error, datetime
import never_hosts; never_hosts.stop("careers.hibob.com")   # 2026-12-30
HERE = os.path.dirname(os.path.abspath(__file__)); H = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; BLK = os.path.join(HERE, "blocks.json")
tag = sys.argv[1]; days = int(sys.argv[2]) if len(sys.argv) > 2 else 7; GAP = float(os.environ.get("HB_GAP", "1.1")); ONLY = [x for x in os.environ.get("HB_ONLY", "").split(",") if x]
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36", "Accept": "application/json, text/plain, */*"}
CUT = time.mktime(time.gmtime(time.time() - 8 * 3600)[:3] + (0, 0, 0, 0, 0, 0)) - days * 86400   # 00:00 of the Pacific day N days ago
def b(): return json.load(open(BLK))
def txt(x): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()
if time.time() < float((b().get("careers.hibob.com") or {}).get("until", 0) or 0): sys.exit("careers.hibob.com is paused")
L = ONLY or json.load(open(os.path.join(HERE, "hibob_boards.json"))); raw, n, live, dead, us = [], 0, 0, 0, 0
for i, s in enumerate(L):
    u = f"https://{s}.careers.hibob.com/api/job-ad"
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=dict(UA, companyidentifier=s, Referer=f"https://{s}.careers.hibob.com/jobs")), timeout=40) as r: d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            c = b(); c["careers.hibob.com"] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}; json.dump(c, open(BLK + ".hb", "w"), indent=1); os.replace(BLK + ".hb", BLK); print("REFUSED", e.code, s, i, flush=True); break
        dead += 1; time.sleep(GAP); continue
    except Exception: dead += 1; time.sleep(GAP); continue
    live += 1
    for j in d.get("jobAdDetails") or []:
        n += 1
        try: ts = datetime.datetime.fromisoformat((j.get("publishedAt") or "").replace("Z", "+00:00")).timestamp()
        except Exception: continue
        P = [", ".join(v for v in (p.get("city") or p.get("site") or p.get("name"), p.get("state"), p.get("country")) if v) for p in (j.get("postingLocations") or []) if isinstance(p, dict)]; locs = [x for x in P if x] or [", ".join(v for v in (j.get("site"), j.get("country")) if v)]
        if re.search(r"united states|\bUSA?\b", " ".join(locs)): us += 1
        if ts < CUT: continue
        lo, hi = j.get("payTransparencyMinSalary"), j.get("payTransparencyMaxSalary"); per = str(j.get("payTransparencySalaryPayPeriod") or "").lower(); cur = j.get("payTransparencySalaryCurrency") or ""
        pay = f"${float(lo or hi):,.0f} - ${float(hi or lo):,.0f}" if (lo or hi) and cur in ("USD", "") and "hour" not in per else ""
        raw.append({"company": s, "title": (j.get("title") or "").strip(), "url": f"https://{s}.careers.hibob.com/jobs/{j['id']}", "apply_url": f"https://{s}.careers.hibob.com/jobs/{j['id']}/apply", "ats": "other", "locs": locs, "wp": j.get("workspaceType") or "", "remote": (j.get("workspaceTypeId") or "") == "remote", "pay": pay, "ts": ts, "jd": txt(" ".join(str(j.get(k) or "") for k in ("description", "responsibilities", "requirements", "benefits"))), "dept": j.get("department") or "", "emp": j.get("employmentType") or "", "board": s})
    if i % 40 == 39: print(f"  ... {i + 1}/{len(L)} | live {live} | postings {n} (US {us}) | in the window {len(raw)}", flush=True)
    time.sleep(GAP)
json.dump(raw, open(H + f"hb_{tag}_raw.json", "w")); print(f"hibob {tag}: {len(L)} employers, {live} live, {dead} gone | postings {n} (US {us}) | in the window {len(raw)}", flush=True)
if raw:
    env = dict(os.environ, HARVEST_FROM=H + f"hb_{tag}_raw.json", HARVEST_ALL="1", HARVEST_UNLEVELED="1", HARVEST_UNLEV_BAY="180000", GATES_NO_CAP="1")
    p = subprocess.run([sys.executable, "harvest.py", f"hb_{tag}", str(days), "all"], cwd=HERE, env=env, capture_output=True, text=True); print("\n".join((p.stdout + p.stderr[-600:]).splitlines()[-12:])[:3000])
