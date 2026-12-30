"""never_hosts.py: never(host) -> why no tool here may open that host, or "" (2026-12-30: jobs.anthemis.com, a Consider board on a firm's own address, was opened twice because the
DNS test for Consider was a separate step that I skipped; the test now sits in robotwatch.py and in the browser tools).
Command line: python3 never_hosts.py <host or address> ...  prints the blocked ones."""
import re, socket, sys
from urllib.parse import urlsplit
FIXED = {"indeed.com": "Indeed: never", "simplyhired.com": "Indeed company: never", "theladders.com": "never", "ventureloop.com": "never", "glassdoor.com": "never", "jobright.ai": "never", "freehire.me": "never",
         "metacareers.com": "never", "careers.hadrian.io": "never", "jobs.a16z.com": "Consider", "careers.celesta.vc": "Consider", "hiring.cafe": "refuses", "linkedin.com": "one guest search a day by li.py only",
         "jobs.lever.co": "closed to Claude (use api.lever.co)", "app.trinethire.com": "closed to Claude", "ats.rippling.com": "403", "remoteok.com": "closed to Claude", "aifunding.me": "closed to Claude",
         "careers.werner.com": "closed to Claude", "npag.com": "closed to Claude", "www.ons.org": "closed to Claude", "fleetdm.com": "closed to Claude", "jobs.dayforcehcm.com": "refused", "simplify.jobs": "denied"}
def never(h):
    h = (urlsplit(h).netloc if "//" in h else h.split("/")[0]).split(":")[0].lower().strip(".")
    for k, v in FIXED.items():
        if h == k or h.endswith("." + k): return v
    try: n, al, _ = socket.gethostbyname_ex(h)
    except OSError: return ""
    return "Consider" if any("consider.com" in x for x in [n] + al) else ""
if __name__ == "__main__":
    for a in sys.argv[1:]:
        w = never(a); print("NEVER " if w else "ok    ", a, w)
