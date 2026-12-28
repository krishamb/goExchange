"""sfdate.py: real age of a career-site job. 1) SuccessFactors (…/job/<Place-Title-ST-ZIP>/<10-digit id>/). These sites refresh the date they show, but the id is given out
once, from two shared counters (US ids end in 00, EU ids in 33). Anchors: ids seen on known days (Teal's first find, rows.json), 2026-10 to 2026-12-23; about 0.3 million a day.
2) Radancy sites (/job/<place>/<title>/<org>/<12-digit id>): one shared counter as well (104.0 bn = 2026-11-30, 105.0 bn = 2026-12-20).
3) redated(rows, seen): Phenom / Workday numbers rise only within one employer; a posting whose number is lower than many that are weeks older was re-posted.
sfdate.age(url) -> timestamp when the id was given out, or None when the address is not of that kind. CLI: python3 sfdate.py <url>…"""
import calendar, re, sys, time
from urllib.parse import urlsplit
A = {"us": [(1438.9, "2026-10-10"), (1446.4, "2026-10-30"), (1448.8, "2026-11-08"), (1454.4, "2026-11-30"), (1455.8, "2026-12-04"), (1456.6, "2026-12-07"), (1457.1, "2026-12-09"), (1458.25, "2026-12-14"), (1460.4, "2026-12-21"), (1460.7, "2026-12-22"), (1461.0, "2026-12-23")],
     "eu": [(1459.8, "2026-11-23"), (1460.8, "2026-11-25"), (1464.3, "2026-12-08"), (1465.5, "2026-12-11"), (1467.5, "2026-12-18"), (1468.4, "2026-12-21"), (1468.8, "2026-12-22"), (1469.1, "2026-12-23")]}
A = {k: [(n, calendar.timegm(time.strptime(d, "%Y-%m-%d"))) for n, d in v] for k, v in A.items()}
RAD = [(101.0, "2026-09-24"), (102.0, "2026-10-19"), (102.5, "2026-10-27"), (103.0, "2026-11-05"), (103.5, "2026-11-18"), (104.0, "2026-11-30"), (104.5, "2026-12-11"), (105.0, "2026-12-20")]
A["rad"] = [(n, calendar.timegm(time.strptime(d, "%Y-%m-%d"))) for n, d in RAD]
def age(u):
    r = re.search(r"/job/[^/]+/[^/]+/\d{2,6}/(\d{12})/?$", urlsplit(u).path)
    if r:
        n = int(r.group(1)) / 1e9; L = A["rad"]
        if n >= L[-1][0]: return L[-1][1] + (n - L[-1][0]) / 0.055 * 86400
        if n <= L[0][0]: return L[0][1]
        for (a, s), (b, t) in zip(L, L[1:]):
            if a <= n <= b: return s + (n - a) / (b - a) * (t - s)
    m = re.search(r"/job/[^/]+/(1\d{9})/?$", urlsplit(u).path)
    if not m: return None
    n = int(m.group(1)) / 1e6; L = A["eu" if m.group(1).endswith("33") else "us"]
    if n >= L[-1][0]: return L[-1][1] + (n - L[-1][0]) / 0.3 * 86400
    if n <= L[0][0]: return L[0][1] - (L[0][0] - n) / 0.3 * 86400
    for (a, s), (b, t) in zip(L, L[1:]):
        if a <= n <= b: return s + (n - a) / (b - a) * (t - s)
def number(u):
    """(host, requisition number) of a Phenom-style address, or (host, None)"""
    h = urlsplit(u).netloc; m = re.search(r"/jobs?/([^/]+)/[^/]+/?$", urlsplit(u).path); d = re.findall(r"\d{4,}", m.group(1)) if m else []; return h, int(d[-1]) if d else None
def redated(urls, seen, now=None):
    """addresses among urls whose number is lower than those of clearly older postings of the same employer: 15% or more of the higher-numbered ones (8 at least) are over 14 days old"""
    now = now or time.time(); P = {}; out = {}
    for u, t in seen.items():
        h, n = number(u)
        if n and t: P.setdefault(h, []).append((n, t))
    for u in urls:
        if age(u) is not None: continue
        h, n = number(u); hi = sorted(t for m, t in P.get(h, []) if n and m > n)
        if len(hi) >= 8 and hi[int(len(hi) * 0.15)] < now - 14 * 86400: out[u] = hi[int(len(hi) * 0.15)]
    return out
if __name__ == "__main__":
    for u in sys.argv[1:]: t = age(u); print(time.strftime("%Y-%m-%d", time.gmtime(t)) if t else "not a SuccessFactors job address", u[:140])
