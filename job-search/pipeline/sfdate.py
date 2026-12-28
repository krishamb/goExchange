"""sfdate.py: real age of a career-site job. 1) SuccessFactors (…/job/<Place-Title-ST-ZIP>/<10-digit id>/). These sites refresh the date they show, but the id is given out
once, from two shared counters (US ids end in 00, EU ids in 33). Anchors: ids seen on known days (Teal's first find, rows.json), 2026-10 to 2026-12-23; about 0.3 million a day.
2) Radancy sites (/job/<place>/<title>/<org>/<12-digit id>): one shared counter as well (104.0 bn = 2026-11-30, 105.0 bn = 2026-12-20).
3) SmartRecruiters (744000 + 9 digits, also behind jobs.sap.com): one shared counter.
4) redated(rows, seen): Phenom / Workday numbers rise only within one employer; a posting whose number is lower than many that are weeks older was re-posted.
5) known() / seen_before(): requisition numbers this project already met at the same company, with the earliest day.
sfdate.age(url) -> timestamp when the id was given out, or None when the address is not of that kind. CLI: python3 sfdate.py <url>…"""
import calendar, html, re, sys, time
from urllib.parse import unquote, urlsplit
A = {"us": [(1438.9, "2026-10-10"), (1446.4, "2026-10-30"), (1448.8, "2026-11-08"), (1454.4, "2026-11-30"), (1455.8, "2026-12-04"), (1456.6, "2026-12-07"), (1457.1, "2026-12-09"), (1458.25, "2026-12-14"), (1460.4, "2026-12-21"), (1460.7, "2026-12-22"), (1461.0, "2026-12-23")],
     "eu": [(1459.8, "2026-11-23"), (1460.8, "2026-11-25"), (1464.3, "2026-12-08"), (1465.5, "2026-12-11"), (1467.5, "2026-12-18"), (1468.4, "2026-12-21"), (1468.8, "2026-12-22"), (1469.1, "2026-12-23")]}
A = {k: [(n, calendar.timegm(time.strptime(d, "%Y-%m-%d"))) for n, d in v] for k, v in A.items()}
RAD = [(101.0, "2026-09-24"), (102.0, "2026-10-19"), (102.5, "2026-10-27"), (103.0, "2026-11-05"), (103.5, "2026-11-18"), (104.0, "2026-11-30"), (104.5, "2026-12-11"), (105.0, "2026-12-20")]
SMR = [(150.2, "2026-10-01"), (158.1, "2026-10-28"), (160.1, "2026-11-06"), (161.9, "2026-11-16"), (164.36, "2026-11-30"), (165.3, "2026-12-04"), (166.04, "2026-12-08"), (166.73, "2026-12-11"), (167.97, "2026-12-18"), (168.24, "2026-12-21"), (168.60, "2026-12-22"), (168.72, "2026-12-23")]   # SmartRecruiters: 744000<9 digits>, one shared counter
A["smr"] = [(n, calendar.timegm(time.strptime(d, "%Y-%m-%d"))) for n, d in SMR]
A["rad"] = [(n, calendar.timegm(time.strptime(d, "%Y-%m-%d"))) for n, d in RAD]
def age(u):
    r = re.search(r"/job/[^/]+/[^/]+/\d{2,6}/(\d{12})/?$", urlsplit(u).path)
    if r:
        n = int(r.group(1)) / 1e9; L = A["rad"]
        if n >= L[-1][0]: return L[-1][1] + (n - L[-1][0]) / 0.055 * 86400
        if n <= L[0][0]: return L[0][1]
        for (a, s), (b, t) in zip(L, L[1:]):
            if a <= n <= b: return s + (n - a) / (b - a) * (t - s)
    r = re.search(r"/744000(\d{9})(?:\D|$)", urlsplit(u).path)
    if r:
        n = int(r.group(1)) / 1e6; L = A["smr"]
        if n >= L[-1][0]: return L[-1][1] + (n - L[-1][0]) / 0.25 * 86400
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
def place(u, title):
    """'New York, NY, US' from /job/New-York-<Title>-NY-10001/<id>/"""
    m = re.search(r"/job/([^/]+)-([A-Z]{2})(?:-\d{5}(?:-\d{4})?)?/\d+/?$", unquote(html.unescape(u)))
    if not m: return []
    w = re.sub(r"[-_ ]+", " ", m.group(1)); t = re.sub(r"[-_ ]+", " ", title or ""); i = w.lower().find(t.lower()[:18]) if t else -1; return [f"{(w[:i].strip() + ', ') if i > 0 else ''}{m.group(2)}, US"]

GHK = None
def gh_age(u):
    """about when a Greenhouse job number was given out (seven digits + 002...009, one counter per ending), from the dated Greenhouse roles in rows.json; None when unknown.
    A draft can wait a week or two before it is published, so callers only use a gap of more than 10 days."""
    global GHK
    m = re.search(r"(?:gh_jid=|/jobs?/)(\d{7})(00[2-9])(?:\D|$)", u or "")
    if not m: return None
    if GHK is None:
        import rows as R
        GHK = {}
        for x in R.load():
            k = re.search(r"(?:gh_jid=|/jobs/)(\d{7})(00[2-9])(?:\D|$)", (x.get("url") or "") + " " + (x.get("apply_url") or "")); d = re.search(r"[Pp]osted[^0-9]{0,12}(\d{4}-\d\d-\d\d)", x.get("note") or "")
            if k and d: GHK.setdefault(k.group(2), set()).add((int(k.group(1)), calendar.timegm(time.strptime(d.group(1), "%Y-%m-%d"))))
        GHK = {k: sorted(v) for k, v in GHK.items()}
    L = GHK.get(m.group(2)) or []; n = int(m.group(1))
    if len(L) < 8: return None
    i = sum(a < n for a, _ in L); near = sorted(d for _, d in L[max(0, i - 3):i + 3])
    return near[len(near) // 2] if i < len(L) else None
def known(rows=None):
    """{(company key, requisition number): earliest day this project saw or listed it}: rows.json (employer dates in its notes) and the postings saved in harvest/ (Workday, Teal)"""
    import glob, json
    import gates as g, rows as R
    K = {}; SCR = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"
    def put(co, u, day):
        n = reqno(u)
        if n and day: k = (g.key(co or ""), n); K[k] = min(K.get(k, "9"), day[:10])
    for x in rows if rows is not None else R.load():
        m = re.search(r"[Pp]osted[^0-9]{0,12}(\d{4}-\d\d-\d\d)", x.get("note") or ""); d = min(m.group(1) if m else "9", (x.get("added") or "9")[:10])
        if d != "9": [put(x.get("company"), u, d) for u in (x.get("url"), x.get("apply_url")) if u]
    for f in glob.glob(SCR + "wd_*_raw.json") + glob.glob(SCR + "tl_*_fix.json") + glob.glob(SCR + "wdm_*_raw.json"):
        try: D = json.load(open(f))
        except Exception: continue
        for x in D.values() if isinstance(D, dict) else D:
            if isinstance(x, dict) and x.get("ts"): [put(x.get("company") or x.get("board"), u, time.strftime("%Y-%m-%d", time.gmtime(x["ts"]))) for u in (x.get("url"), x.get("apply_url")) if u]
    return K
def reqno(u):
    """requisition number in a Workday or Phenom-style address, or None"""
    if "myworkdayjobs" in u:
        m = re.search(r"_([A-Za-z]{0,6}[-_]?\d{4,})(?:-\d{1,2})?(?:/apply)?/?(?:\?.*)?$", u); return int(re.findall(r"\d{4,}", m.group(1))[-1]) if m else None
    return number(u)[1]
def seen_before(x, K):
    """day this posting's requisition number was already known at the same company, or None"""
    import gates as g
    D = [K[(g.key(x.get("company") or ""), n)] for n in {reqno(u) for u in (x.get("apply_url"), x.get("url")) if u} if n and (g.key(x.get("company") or ""), n) in K]
    return min(D) if D else None

if __name__ == "__main__":
    for u in sys.argv[1:]: t = age(u); print(time.strftime("%Y-%m-%d", time.gmtime(t)) if t else "not a SuccessFactors job address", u[:140])
