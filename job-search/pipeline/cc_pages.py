"""cc_pages.py <idx file> <collection> <boards.json> <out.json> [max boards] -> what kind of employer sits behind each new Greenhouse board.

Greenhouse's own API answers only a few hundred requests per round, so this ranks boards first, from Common Crawl's saved copies (no request
goes to Greenhouse). Step 1 reads the index blocks for boards.greenhouse.io / job-boards.greenhouse.io and keeps, per wanted board, the saved
copy of its job list (else its newest saved job page). Step 2 fetches that one saved page (a ranged request to data.commoncrawl.org, one at a
time, CCP_GAP seconds apart) and notes company name, job titles and places, and how many titles pass harvest.py's rules in the US.
Continues where it stopped (out.json is written every 50 boards). The first 401 / 403 / 429 / 503 pauses data.commoncrawl.org for 1 h."""
import gzip, html, io, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import cc_boards as cb
IDX, COL, WANT, OUT = sys.argv[1:5]; MAX = int(sys.argv[5]) if len(sys.argv) > 5 else 10 ** 6
HOST = "data.commoncrawl.org"; BLK = os.path.join(HERE, "blocks.json"); GAP = float(os.environ.get("CCP_GAP") or 0.6)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS", "USOK"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
class Stop(Exception): pass
def ranged(path, off, ln):
    time.sleep(GAP)
    for t in range(3):
        try:
            r = urllib.request.urlopen(urllib.request.Request(f"https://{HOST}/{path}", headers={"Range": f"bytes={off}-{off + ln - 1}", "User-Agent": "Mozilla/5.0"}), timeout=60)
            return gzip.GzipFile(fileobj=io.BytesIO(r.read())).read()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429, 503):
                d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "cc_pages.py"}
                tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); raise Stop(f"refused {e.code}")
            return b""
        except Exception: time.sleep(2 + 3 * t)
    return b""
def captures(want):
    """{board: capture} with the saved job list preferred, then the newest page; index lines are cached next to out.json."""
    cp = OUT + ".caps"; best = json.load(open(cp)) if os.path.exists(cp) else None
    if best is not None: return best
    idx, best, rx = cb.load(IDX), {}, re.compile(cb.P["greenhouse"][1])
    todo = [b for p in cb.P["greenhouse"][0] for b in cb.blocks(idx, p)]; print("index blocks", len(todo), flush=True)
    for f, off, ln in todo:
        for l in ranged(f"cc-index/collections/{COL}/indexes/{f}", off, ln).decode("utf-8", "replace").splitlines():
            if not l.startswith(tuple(cb.P["greenhouse"][0])): continue
            k = l.split(" ", 2)
            try: j = json.loads(k[2])
            except Exception: continue
            m = rx.search(j.get("url", ""))
            if not m or j.get("status") != "200": continue
            b = urllib.parse.unquote(m.group(1))
            if b not in want: continue
            lst = not re.search(r"/jobs/\d+|job_app|gh_jid", j["url"]); c = [lst, "job-boards." in j["url"], k[1], j["url"], j["filename"], int(j["offset"]), int(j["length"])]
            if b not in best or c[:3] > best[b][:3]: best[b] = c
    json.dump(best, open(cp, "w")); print("boards with a saved page", len(best), "| with a saved job list", sum(1 for v in best.values() if v[0]), flush=True); return best
def read(rec):
    t = rec.decode("utf-8", "replace"); jobs = []
    for m in re.finditer(r'"title":"((?:[^"\\]|\\.)*)"(?:(?!"title":).){0,1500}?"location":"((?:[^"\\]|\\.)*)"', t): jobs.append((m.group(1), m.group(2)))
    if not jobs:
        for m in re.finditer(r'<a [^>]*href="[^"]*/jobs/\d+[^"]*"[^>]*>\s*(.*?)</a>(?:\s|<br\s*/?>)*(?:<span class="location">(.*?)</span>)?', t, re.S): jobs.append((re.sub(r"<[^>]+>", " ", m.group(1)), m.group(2) or ""))
    if not jobs:
        m = re.search(r'<h1[^>]*>(.*?)</h1>(?:(?!<h1).){0,600}?class="(?:job__)?location"[^>]*>(.*?)</div>', t, re.S)
        if m: jobs.append((re.sub(r"<[^>]+>", " ", m.group(1)), re.sub(r"<[^>]+>", " ", m.group(2))))
    n = re.search(r'"company_name":"((?:[^"\\]|\\.)*)"', t) or re.search(r'<meta property="og:title" content="(?:Jobs at |Current openings at )?([^"]*)"', t) or re.search(r"<title>\s*(?:Jobs at |Job Application for .*? at )?([^<]*)", t)
    cl = lambda s: re.sub(r"\s+", " ", html.unescape(s)).strip()
    return cl(n.group(1)) if n else "", list(dict.fromkeys((cl(a), cl(b)) for a, b in jobs))
def main():
    want = json.load(open(WANT)); want = set(want if isinstance(want, list) else want); res = json.load(open(OUT)) if os.path.exists(OUT) else {}; stop = "done"
    try:
        best = captures(want); todo = [b for b in sorted(best, key=lambda b: (not best[b][0], -int(best[b][2]))) if b not in res][:MAX]
        for i, b in enumerate(todo):
            _, _, when, u, fn, off, ln = best[b]; name, J = read(ranged(fn, off, ln)); us = lambda l: bool(ns["USOK"].search(l)) or not ns["NONUS"].search(l)
            fit = [f"{a} | {l}" for a, l in J if ns["ENG"].search(a) and not ns["NO"].search(a) and us(l)]
            res[b] = {"name": name, "when": when[:8], "jobs": len(J), "us": sum(1 for a, l in J if us(l)), "eng": len(fit), "senior": sum(1 for x in fit if ns["LEVEL"].search(x)), "sample": fit[:4], "list": best[b][0], "titles": [a for a, l in J[:4]]}
            if i % 50 == 49: json.dump(res, open(OUT, "w")); print(f"  {i + 1}/{len(todo)}", flush=True)
    except Stop as e: stop = str(e)
    json.dump(res, open(OUT, "w")); print(f"cc_pages: {len(res)} boards described, {sum(1 for v in res.values() if v['eng'])} with US engineering / product roles, {sum(1 for v in res.values() if v['senior'])} with senior ones | {stop}", flush=True)
if __name__ == "__main__": main()
