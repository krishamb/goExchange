"""reqage.py "<regex on address>": is a career-site posting new, or an old requisition with a refreshed date?
Job numbers rise over time. SuccessFactors ids are shared by all its career sites, so one curve serves them all; Phenom / Workday numbers are compared within the employer.
Prints the posting's own date and the date suggested by its number: the earliest date among postings with a higher number (that date is an upper bound for when the number was given out)."""
import json, re, sys, time, bisect
from urllib.parse import urlsplit
S = json.load(open("/tmp/claude-0/s/909031606041/scratchpad/harvest/sites_seen.json")); D = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t))
def num(u):
    m = re.search(r"/(\d{9,11})/?$", urlsplit(u).path)
    if m and "/job/" in u and len(urlsplit(u).path.split("/job/")[1].strip("/").split("/")) == 2: return "SF", int(m.group(1))
    h = urlsplit(u).netloc; m = re.search(r"/jobs?/([^/]+)/", u)
    if m: d = re.findall(r"\d{4,}", m.group(1)); return (h, int(d[-1])) if d else (h, None)
    return h, None
P = {}
for u, t in S.items():
    if not t: continue
    k, n = num(u)
    if n: P.setdefault(k, []).append((n, t))
for k in P: P[k].sort()
def bound(u):
    """earliest own date among postings of the same series with a higher number"""
    k, n = num(u); L = P.get(k) or []
    if n is None or len(L) < 8: return None, len(L)
    hi = [t for m, t in L if m > n]; return (min(hi) if hi else None), len(L)
if __name__ == "__main__":
    R = re.compile(sys.argv[1], re.I)
    for u, t in S.items():
        if R.search(u): b, n = bound(u); print(D(t), "| number suggests on or before", D(b) if b else "- (newest)", "| series size", n, "|", u[:150])
