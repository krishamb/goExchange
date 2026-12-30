"""never_hosts.py: never(host) -> why no tool here may open that host, or "" (2026-12-30: jobs.anthemis.com, a Consider board on a firm's own address, was opened twice because the
DNS test for Consider was a separate step that I skipped; the test now sits in robotwatch.py and in the browser tools).
Command line: python3 never_hosts.py <host or address> ...  prints the blocked ones. An address with a path is also checked against the site's own robots.txt, rule by rule, for Claude's
names and for "*" (2026-12-30: fundup.ai closes one folder to Claude; I had read only the top of its robots.txt before asking for a page there)."""
import os, re, socket, sys, time, urllib.error, urllib.request
from urllib.parse import urlsplit
FIXED = {"indeed.com": "Indeed: never", "simplyhired.com": "Indeed company: never", "theladders.com": "never", "ventureloop.com": "never", "glassdoor.com": "never", "jobright.ai": "never", "freehire.me": "never",
         "metacareers.com": "never", "careers.hadrian.io": "never", "jobs.a16z.com": "Consider", "careers.celesta.vc": "Consider", "hiring.cafe": "refuses", "linkedin.com": "one guest search a day by li.py only",
         "jobs.lever.co": "closed to Claude (use api.lever.co)", "app.trinethire.com": "closed to Claude", "ats.rippling.com": "403", "remoteok.com": "closed to Claude", "aifunding.me": "closed to Claude",
         "careers.werner.com": "closed to Claude", "npag.com": "closed to Claude", "www.ons.org": "closed to Claude", "fleetdm.com": "closed to Claude", "jobs.dayforcehcm.com": "refused", "simplify.jobs": "denied",
         "fundup.ai": "closed to Claude", "www.startuphub.ai": "closed to Claude", "seedtable.com": "Cloudflare check",
         "vcbacked.co": "its terms forbid automated reading"}
def never(h):
    h = (urlsplit(h).netloc if "//" in h else h.split("/")[0]).split(":")[0].lower().strip(".")
    for k, v in FIXED.items():
        if h == k or h.endswith("." + k): return v
    try: n, al, _ = socket.gethostbyname_ex(h)
    except OSError: return ""
    return "Consider" if any("consider.com" in x for x in [n] + al) else ""
CLAUDE = ("claudebot", "claude-web", "claude-user", "claude-searchbot", "anthropic-ai")
CACHE = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/robots_txt/"
def robots_txt(host):
    """-> (http code, text), one request per host and day"""
    f = CACHE + host.replace(":", "_")
    if os.path.exists(f) and time.time() - os.path.getmtime(f) < 86400: c, t = open(f).read().split("\n", 1); return int(c), t
    try:
        r = urllib.request.urlopen(urllib.request.Request(f"https://{host}/robots.txt", headers={"User-Agent": "Mozilla/5.0", "Accept": "text/plain,*/*"}), timeout=25); c, t = r.status, r.read(400000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e: c, t = e.code, ""
    except Exception: c, t = 0, ""
    os.makedirs(CACHE, exist_ok=True); open(f, "w").write(f"{c}\n{t}"); return c, t
def closed(url):
    """-> the robots.txt rule that closes this address to one of Claude's names (or to everyone), or "". Longest matching rule wins; Allow wins a tie."""
    u = urlsplit(url if "//" in url else "https://" + url); path = (u.path or "/") + ("?" + u.query if u.query else "")
    c, t = robots_txt(u.netloc.lower())
    if c in (401, 403, 406, 429, 503): return f"robots.txt itself answers {c}"
    if c != 200 or "<html" in t[:800].lower(): return ""
    G, cur, last = [], None, ""
    for l in t.splitlines():
        l = l.split("#")[0].strip()
        if ":" not in l: continue
        k, v = (x.strip() for x in l.split(":", 1)); k = k.lower()
        if k == "user-agent":
            if last != "user-agent" or cur is None: cur = ([], []); G.append(cur)
            cur[0].append(v.lower())
        elif cur is not None and k in ("allow", "disallow") and v: cur[1].append((k, v))
        if k in ("user-agent", "allow", "disallow"): last = k
    for n in [x for x in CLAUDE if any(x in g[0] for g in G)] or ["*"]:
        best = ("", "allow")
        for g in G:
            if n not in g[0]: continue
            for k, v in g[1]:
                rx = re.escape(v).replace(r"\*", ".*"); rx = rx[:-2] + "$" if rx.endswith(r"\$") else rx
                if re.match(rx, path) and (len(v), k == "allow") > (len(best[0]), best[1] == "allow"): best = (v, k)
        if best[1] == "disallow": return f"robots.txt closes it to {n}: Disallow: {best[0]}"
    return ""
if __name__ == "__main__":
    for a in sys.argv[1:]:
        w = never(a) or (closed(a) if urlsplit(a if "//" in a else "//" + a).path not in ("", "/") else ""); print("NEVER " if w else "ok    ", a, w)
