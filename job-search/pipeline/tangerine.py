"""tangerine.py <tag> [days=7] -> new remote roles from tangerinefeed.net (added 2026-12-30): remote jobs with region, pay and a short description, link to the employer's posting on the job page.

robots.txt allows every reader and names ClaudeBot / Claude-User; no terms page on the site (looked by hand 2026-12-30: only an analytics and a feedback link). One page every 1.5 s, newest
first, until the 7-day cut; once a day. Writes harvest/tgf_<tag>_raw.json in harvest.py's raw format (jd = the short description); screen it with HARVEST_FROM."""
import html, json, os, re, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import never_hosts
HOST = "tangerinefeed.net"; H = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; BLK = os.path.join(HERE, "blocks.json")
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400 + 8 * 3600
UA = {"User-Agent": "Mozilla/5.0 (compatible; Claude-User/1.0; +Claude-User@anthropic.com)", "Accept": "text/html"}
w = never_hosts.never(HOST) or never_hosts.closed(f"https://{HOST}/remote/software-engineer-jobs?sort=recent&page=1")
if w: sys.exit("not run: " + w)
if float((json.load(open(BLK)).get(HOST) or {}).get("until") or 0) > time.time(): sys.exit(HOST + " is paused")
CATS = ["software-engineer", "product-manager", "it-specialist", "data-scientist", "devops-engineer", "strategy-manager", "technical-sales"]
strip = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
R, n = {}, 0; t0 = time.time()
for c in CATS:
    for p in range(1, 60):
        time.sleep(1.5); n += 1
        try: t = urllib.request.urlopen(urllib.request.Request(f"https://{HOST}/remote/{c}-jobs?sort=recent&page={p}", headers=UA), timeout=60).read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 406, 429, 503):
                b = json.load(open(BLK)); b[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}; json.dump(b, open(BLK + ".tgf", "w"), indent=1); os.replace(BLK + ".tgf", BLK); print("  REFUSED", e.code)
            else: print("  !!", c, p, e.code)
            break
        A = re.findall(r'<article class="job-card".*?</article>', t, re.S); old = 0
        for a in A:
            m = re.search(r'<a href="(/job/[^"]+)"[^>]*>(.*?)</a>', a, re.S); d = re.search(r'<time datetime="([^"]+)"', a); co = re.search(r'<a href="/company/[^"]*"[^>]*>(.*?)</a>', a, re.S)
            if not m or not d: continue
            ts = time.mktime(time.strptime(d[1][:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone; old += ts < CUT
            L = [strip(x) for x in re.findall(r'aria-label="Filter by [^"]* region">(.*?)</a>', a, re.S)] or ["Remote"]; pay = re.search(r"\$[\d,]+(?:\s*[–-]\s*\$?[\d,]+)?(?:/yr|/hr)?", strip(a))
            R[m[1]] = {"ats": "tgf", "board": c, "company": strip(co[1]) if co else "", "title": strip(m[2]), "url": f"https://{HOST}{m[1]}", "ts": ts, "locs": ["Remote - " + l for l in L], "remote": True, "wp": "Remote", "emp": "", "pay": pay[0] if pay else "", "jd": " ".join(strip(x) for x in re.findall(r"<(?:ul|p)[^>]*>(.*?)</(?:ul|p)>", a, re.S))[:3000]}
        if not A or old >= max(3, len(A) // 2): break
json.dump(list(R.values()), open(H + f"tgf_{tag}_raw.json", "w")); W = [x for x in R.values() if x["ts"] >= CUT]
print(f"tangerinefeed.net: {n} pages in {time.time() - t0:.0f} s, {len(R)} roles, {len(W)} since {time.strftime('%Y-%m-%d', time.gmtime(CUT))}")
