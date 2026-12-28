"""cc_boards.py <idx file> <collection> <out.json> [names,...]: list the company job boards that Common Crawl has seen.

Reads Common Crawl's public index files straight from data.commoncrawl.org (its search server drops every request through our proxy):
cluster.idx says which compressed block holds which addresses, then only the blocks for the job systems below are downloaded
(one ranged request each, one at a time: eight at a time drew 403s on 2026-12-28). No job site is contacted. Output: {system: {board: {"n": pages, "last": newest capture, "url": sample}}}.
"""
import bisect, collections, concurrent.futures as cf, gzip, io, json, re, sys, time, urllib.parse, urllib.request

HOST = "https://data.commoncrawl.org/cc-index/collections/%s/indexes/%s"
P = {   # system: (SURT prefixes, regex on the plain URL that captures the board name)
    "ashby": (["com,ashbyhq,jobs)/"], r"jobs\.ashbyhq\.com/([^/?#]+)"),
    "lever": (["co,lever,jobs)/"], r"jobs\.lever\.co/([^/?#]+)"),
    "lever_eu": (["co,lever,eu,jobs)/"], r"jobs\.eu\.lever\.co/([^/?#]+)"),
    "greenhouse": (["io,greenhouse,boards)/", "io,greenhouse,job-boards)/"], r"boards\.greenhouse\.io/(?:embed/job_(?:board|app)\?(?:[^#]*&)?for=)?([^/?#&]+)"),
    "greenhouse_eu": (["io,greenhouse,eu,boards)/", "io,greenhouse,eu,job-boards)/"], r"boards\.eu\.greenhouse\.io/(?:embed/job_(?:board|app)\?(?:[^#]*&)?for=)?([^/?#&]+)"),
    "workday": (["com,myworkdayjobs,"], r"https?://([a-z0-9_-]+\.wd\d+\.myworkdayjobs\.com(?:/[a-z]{2}-[A-Z]{2})?/[^/?#]+)"),
    "workday_site": (["com,myworkdaysite,"], r"https?://([a-z0-9_.-]+\.myworkdaysite\.com/(?:[a-z]{2}-[A-Z]{2}/)?recruiting/[^/?#]+/[^/?#]+)"),
    "oracle": (["com,oraclecloud,"], r"https?://([a-z0-9-]+\.fa\.[a-z0-9.]*oraclecloud\.com/hcmUI/CandidateExperience/[a-z-]+/sites/[^/?#]+)"),
    "kula": (["ai,kula,careers)/"], r"careers\.kula\.ai/([^/?#]+)"),
    "gem": (["com,gem,jobs)/"], r"jobs\.gem\.com/([^/?#]+)"),
    "polymer": (["co,polymer,jobs)/"], r"jobs\.polymer\.co/([^/?#]+)"),
    "paylocity": (["com,paylocity,recruiting)/"], r"(?i)recruiting\.paylocity\.com/recruiting/jobs/(?:all|list)/([0-9a-f-]{36}(?:/[^/?#]+)?)"),
    "jobscore": (["com,jobscore,careers)/"], r"careers\.jobscore\.com/careers/([^/?#]+)"),
    "breezy": (["hr,breezy,"], r"https?://([a-z0-9-]+)\.breezy\.hr"),
    "pinpoint": (["com,pinpointhq,"], r"https?://([a-z0-9-]+)\.pinpointhq\.com"),
    "teamtailor": (["com,teamtailor,"], r"https?://([a-z0-9.-]+\.teamtailor\.com)"),
    "recruitee": (["com,recruitee,"], r"https?://([a-z0-9-]+\.recruitee\.com)"),
    "jobvite": (["com,jobvite,jobs)/"], r"jobs\.jobvite\.com/(?:careers/)?([^/?#]+)"),
    "eightfold": (["ai,eightfold,"], r"https?://([a-z0-9-]+\.eightfold\.ai)"),
    "rippling": (["com,rippling,ats)/"], r"ats\.rippling\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)"),
    "workable": (["com,workable,apply)/"], r"apply\.workable\.com/([^/?#]+)"),
    "bamboohr": (["com,bamboohr,"], r"https?://([a-z0-9-]+)\.bamboohr\.com/(?:careers|jobs)"),
    "dover": (["com,dover,app)/"], r"app\.dover\.com/(?:jobs/|apply/)([^/?#]+)"),
}

def blocks(idx, pre):
    """[(file, offset, length)] of the index blocks that can hold addresses starting with pre."""
    keys, rows = idx; i = max(0, bisect.bisect_left(keys, pre) - 1); j = bisect.bisect_left(keys, pre[:-1] + chr(ord(pre[-1]) + 1))
    return rows[i:j]

def load(path):
    keys, rows = [], []
    for ln in open(path, encoding="utf-8", errors="replace"):
        p = ln.rstrip("\n").split("\t")
        if len(p) >= 4: keys.append(p[0]); rows.append((p[1], int(p[2]), int(p[3])))
    return keys, rows

def fetch(col, blk, tries=3):
    f, off, ln = blk
    for t in range(tries):
        try:
            r = urllib.request.urlopen(urllib.request.Request(HOST % (col, f), headers={"Range": "bytes=%d-%d" % (off, off + ln - 1), "User-Agent": "Mozilla/5.0"}), timeout=60)
            return gzip.GzipFile(fileobj=io.BytesIO(r.read())).read().decode("utf-8", "replace").splitlines()
        except Exception as e:
            if t == tries - 1: print("  block failed", blk, str(e)[:80], flush=True)
            time.sleep(1 + 2 * t)
    return []

def main():
    path, col, out = sys.argv[1:4]; only = sys.argv[4].split(",") if len(sys.argv) > 4 else list(P)
    idx = load(path); print(len(idx[0]), "index blocks in", col, flush=True)
    if out == "-":   # count only
        for n in only: print(f"{n:14} {sum(len(blocks(idx, p)) for p in P[n][0]):6} blocks {sum(b[2] for p in P[n][0] for b in blocks(idx, p)) / 1e6:8.1f} MB")
        return
    res = {}
    for n in only:
        pres, rx = P[n]; rx = re.compile(rx); todo = [b for p in pres for b in blocks(idx, p)]; got = collections.defaultdict(lambda: {"n": 0, "last": "", "url": ""})
        with cf.ThreadPoolExecutor(1) as ex:
            for lines in ex.map(lambda b: fetch(col, b), todo):
                for l in lines:
                    if not l.startswith(tuple(pres)): continue
                    k = l.split(" ", 2)
                    try: u = json.loads(k[2]).get("url", "")
                    except Exception: continue
                    m = rx.search(u)
                    if m: g = got[urllib.parse.unquote(m.group(1))]; g["n"] += 1; g["last"] = max(g["last"], k[1][:8]); g["url"] = g["url"] or u
        res[n] = got; print(f"{n:14} {len(todo):5} blocks -> {len(got)} boards", flush=True); json.dump(res, open(out, "w"))

if __name__ == "__main__": main()
