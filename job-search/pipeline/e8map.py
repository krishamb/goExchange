"""e8map.py <tag> [days=7] [host,host,...] -> Eightfold career sites through the job map each site names in its own robots.txt (added 2026-12-28).

Eightfold's search service refuses scripted reads quickly (429 on the first request, 2026-12-28), while every site's robots.txt says
"Sitemap: https://<host>/careers/sitemap_index.xml?domain=<domain>": that map lists all open jobs (address with id and title, <lastmod>).
This reads the maps, takes the titles that pass harvest.py's rules and gates.allow, and opens only those postings
(/api/pcsx/position_details, allowed by robots.txt), then writes raw rows that harvest.py screens offline (HARVEST_FROM).
E8_GAP (10 s) between requests, one at a time; the first 401 / 403 / 406 / 429 / 503 stops the run and pauses 'eightfold.ai' for 1 h.
State: harvest/e8map_seen.json (id -> [first seen, map date, title, employer date]); a posting is opened once.
Output: harvest/e8m_<tag>_raw.json, screened harvest/e8m_<tag>.json. Applying needs the site's own form (Apply Myself, or the guest form)."""
import html, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; ONLY = sys.argv[3].split(",") if len(sys.argv) > 3 else None
CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400; GAP = float(os.environ.get("E8_GAP") or 10); MAXS = float(os.environ.get("E8_MAX") or 3000); CAP = int(os.environ.get("E8_CAP") or 25)
BLK = os.path.join(HERE, "blocks.json"); FAMILY = "eightfold.ai"; STOP = ""; T0 = time.time()
if time.time() < float(json.load(open(BLK)).get(FAMILY, {}).get("until", 0) or 0): raise SystemExit("eightfold: paused")
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "NO"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36", "Accept-Language": "en-US"}
def get(u, js=False):
    global STOP
    if STOP or time.time() - T0 > MAXS: STOP = STOP or "time limit"; return None
    time.sleep(GAP)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=dict(UA, Accept="application/json" if js else "*/*")), timeout=60) as r: b = r.read()
        return json.loads(b) if js else b.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            t = e.read(200).decode("utf-8", "replace")
            if e.code == 403 and "PCSX" in t: return None      # "PCSX is not enabled": the site runs the older service
            STOP = f"refused {e.code} at {urllib.parse.urlsplit(u).hostname}{urllib.parse.urlsplit(u).path}"; b = json.load(open(BLK))
            b[FAMILY] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "host": urllib.parse.urlsplit(u).hostname, "note": "e8map.py"}
            tmp = BLK + ".tmp%d" % os.getpid(); json.dump(b, open(tmp, "w"), indent=1); os.replace(tmp, BLK)
        return None
    except Exception: return None
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()
def day(s):
    m = re.match(r"(20\d\d)-(\d\d)-(\d\d)", s or ""); return time.mktime((int(m[1]), int(m[2]), int(m[3]), 12, 0, 0, 0, 0, 0)) if m else 0
SEEN = os.path.join(OUTD, "e8map_seen.json"); seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}
import never_hosts   # sites whose terms forbid robots are left out (2026-12-30)
SITES = [s for s in json.load(open(os.path.join(HERE, "eightfold_sites.json"))) if not s.get("skip") and s["host"] not in never_hosts.SWEEP and (not ONLY or s["host"] in ONLY)]; raw = []
for s in SITES:
    if STOP: break
    host, dom, co = s["host"], s["domain"], s["company"]; ok, w = g.allow(co, "")
    if not ok: print(f"{co}: skipped ({w[:60]})", flush=True); continue
    rob = get(f"https://{host}/robots.txt") or ""; m = re.search(r"(?im)^sitemap:\s*(\S+)", rob)
    if not m or not re.search(r"(?im)^allow:\s*/careers", rob): print(f"{co}: no job map named", flush=True); continue
    idx = get(m.group(1)) or ""; parts = [html.unescape(x) for x in re.findall(r"<loc>\s*([^<\s]+)", idx)]
    jobs = {} if "<url>" not in idx else {None: idx}
    J = []
    for b in ([idx] if "<url>" in idx else [get(p) or "" for p in parts[:12]]):
        for it in re.findall(r"(?s)<url>(.*?)</url>", b):
            u = html.unescape((re.search(r"<loc>\s*([^<\s]+)", it) or [0, ""])[1]); lm = (re.search(r"<lastmod>\s*([^<\s]+)", it) or [0, ""])[1]; mm = re.search(r"/careers/job/(\d+)(?:-([^?]*))?", u)
            if mm: J.append((mm.group(1), re.sub(r"[-_]+", " ", urllib.parse.unquote(mm.group(2) or "")).strip(), lm, u))
    fit = []
    for pid, ti, lm, u in J:
        if pid in seen: continue
        if ti and (not ns["ENG"].search(ti) or ns["NO"].search(ti)): continue
        if lm and day(lm) < CUT - 86400: continue
        fit.append((day(lm) or 0, pid, ti, lm, u))
    fit.sort(key=lambda x: (-x[0], -int(x[1]))); n = 0
    for _, pid, ti, lm, u in fit[:CAP]:
        if STOP: break
        d = get(f"https://{host}/api/pcsx/position_details?" + urllib.parse.urlencode({"position_id": pid, "domain": dom, "hl": "en"}), True); x = (d or {}).get("data") or d or {}
        if not x: continue
        p = float(x.get("postedTs") or x.get("t_create") or 0); seen[pid] = [time.time(), lm, x.get("name") or ti, p]; n += 1
        locs = x.get("locations") or [x.get("location") or ""]; wo = str(x.get("workLocationOption") or x.get("work_location_option") or ""); body = txt(x.get("jobDescription") or x.get("job_description") or "")
        if p and p < CUT: continue
        raw.append(dict(ats="other", board=co, company=co, title=(x.get("name") or ti).strip(), url=f"https://{host}/careers/job/{pid}?domain={dom}", apply_url="", locs=locs, wp=wo, remote="remote" in wo.lower(), emp="", pay="", ts=p or time.time(), jd=body[:12000]))
    print(f"{time.strftime('%H:%M:%SZ', time.gmtime())} {co}: {len(J)} jobs in the map, {len(fit)} fitting titles not read before, {n} opened | map days {sorted({(x[2] or '')[:10] for x in J})[-3:]}", flush=True)
    json.dump(seen, open(SEEN + ".tmp", "w")); os.replace(SEEN + ".tmp", SEEN); json.dump(raw, open(f"{OUTD}/e8m_{tag}_raw.json", "w"))
print("done", len(raw), "postings in the window |", STOP or "no refusal", flush=True)
if raw:
    e = dict(os.environ, HARVEST_FROM=f"{OUTD}/e8m_{tag}_raw.json", HARVEST_ALL="1", HARVEST_UNLEVELED="1", HARVEST_UNLEV_BAY="180000", GATES_NO_CAP="1")
    r = subprocess.run([sys.executable, "harvest.py", f"e8m_{tag}", str(int(DAYS)), "all"], cwd=HERE, env=e, capture_output=True, text=True); print(r.stdout[-6000:])
