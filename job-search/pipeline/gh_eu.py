"""gh_eu.py <tag> [days=7] [token,token,...] -> one sweep of Greenhouse's European site (added 2026-12-28).

Companies whose Greenhouse account lives in the EU region (job-boards.eu.greenhouse.io) are not served by the US boards API
that harvest.py reads, so no earlier sweep covered them, although many hire in the US. This reads each public board page
(50 jobs a page, job data embedded in the page), opens only the engineering / product postings published inside the window to get their text and
pay, and writes <scratchpad>/harvest/<tag>_raw.json in harvest.py's row format; then harvest.py screens that file offline
(HARVEST_FROM) with the usual title / place / pay / gate rules. Tokens: gh_eu_boards.json. One request at a time,
GH_EU_GAP seconds apart (default 1.5); the first 401 / 403 / 406 / 429 / 503 pauses the host for an hour in blocks.json."""
import html, json, os, re, subprocess, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7
HOST = "job-boards.eu.greenhouse.io"; GAP = float(os.environ.get("GH_EU_GAP") or 1.5); CUT = time.time() - DAYS * 86400
BLK = os.path.join(HERE, "blocks.json")
TOK = sys.argv[3].split(",") if len(sys.argv) > 3 else json.load(open(os.path.join(HERE, "gh_eu_boards.json")))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36", "Accept": "text/html"}
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
def get(u):
    time.sleep(GAP)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r: return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            b = json.load(open(BLK)); said = {k.lower(): str(v)[:160] for k, v in (e.headers or {}).items() if k.lower() in ("retry-after", "server", "x-cache", "via", "content-type", "cf-mitigated")}
            try: said["body"] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", e.read()[:4000].decode("utf-8", "replace"))).strip()[:400]
            except Exception: pass
            b[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "said": said}
            tmp = BLK + ".tmp%d" % os.getpid(); json.dump(b, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise SystemExit(f"REFUSED {e.code}: host paused 1 h")
        return None
    except Exception as e: print("  ERR", u[:90], type(e).__name__, flush=True); return None
def loader(t, key):   # the page's own data, embedded as window.__remixContext
    i = t.find("window.__remixContext")
    if i < 0: return {}
    try: d, _ = json.JSONDecoder().raw_decode(t[t.find("{", i):])
    except ValueError: return {}
    return next((v for k, v in d.get("state", {}).get("loaderData", {}).items() if key in (v or {})), {})
def ts(s):
    import datetime
    try: return datetime.datetime.fromisoformat(s).timestamp()
    except Exception: return None
# 2026-12-28: only postings whose title can pass harvest.py's own title rule are opened (one accelerator lists hundreds of fellowships)
_src = open(os.path.join(HERE, "harvest.py")).read(); _NS = {"re": re}
for _n in ("ENG", "NO"):
    _m = re.search(r"^" + _n + r" = re\.compile\(.*\)$", _src, re.M); exec(_m.group(0), _NS)
def worth(t): return bool(_NS["ENG"].search(t)) and not _NS["NO"].search(t)
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()
raw, boards, seen, fresh = [], 0, 0, 0
for tok in TOK:
    page, pages, company = 1, 1, tok
    while page <= pages:
        t = get(f"https://{HOST}/{tok}?page={page}")
        ld = loader(t or "", "jobPosts")
        if not ld: break
        jp = ld["jobPosts"]; pages = min(int(jp.get("total_pages") or 1), 15); company = (ld.get("board") or {}).get("name") or tok
        for j in jp.get("data") or []:
            seen += 1; at = ts(j.get("published_at") or "")
            if not at or at < CUT or not worth(j.get("title") or ""): continue
            fresh += 1; p = loader(get(j["absolute_url"]) or "", "jobPost").get("jobPost") or {}
            jd = txt(p.get("content")) + " " + txt(p.get("introduction")) + " " + txt(p.get("conclusion")); prs = p.get("pay_ranges") or []
            pay = "; ".join(f"{r.get('min') or r.get('min_value') or ''} - {r.get('max') or r.get('max_value') or ''}" for r in prs if isinstance(r, dict)) or " ".join(re.findall(r"\$[\d,]+(?:\.\d+)?[kK]?\s*(?:-|–|—|to)\s*\$[\d,]+(?:\.\d+)?[kK]?", jd))[:80]
            raw.append(dict(ats="greenhouse", board=tok, company=company, title=(j.get("title") or "").strip(), url=j["absolute_url"], ts=at, locs=[j.get("location") or ""], remote=False, wp="", emp="", pay=pay, jd=jd[:6000]))
        page += 1
    boards += 1; print(f"  {tok}: {pages} page(s), {company}", flush=True)
    json.dump(raw, open(os.path.join(SC, "harvest", tag + "_raw.json"), "w"))
print(f"gh_eu {tag}: {boards} boards, {seen} jobs, {fresh} published in {DAYS:g} days", flush=True)
if raw: subprocess.run([sys.executable, "harvest.py", tag, str(DAYS), "greenhouse"], cwd=HERE, env=dict(os.environ, HARVEST_FROM=os.path.join(SC, "harvest", tag + "_raw.json")))
