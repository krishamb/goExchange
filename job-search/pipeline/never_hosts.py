"""never_hosts.py: never(host) -> why no tool here may open that host, or "" (2026-12-30: jobs.anthemis.com, a Consider board on a firm's own address, was opened twice because the
DNS test for Consider was a separate step that I skipped; the test now sits in robotwatch.py and in the browser tools).
Command line: python3 never_hosts.py <host or address> ...  prints the blocked ones. An address with a path is also checked against the site's own robots.txt, rule by rule, for Claude's
names and for "*" (2026-12-30: fundup.ai closes one folder to Claude; I had read only the top of its robots.txt before asking for a page there)."""
import os, re, socket, sys, time, urllib.error, urllib.request
from urllib.parse import urlsplit
FIXED = {"indeed.com": "Indeed: never", "simplyhired.com": "Indeed company: never", "theladders.com": "never", "ventureloop.com": "never", "glassdoor.com": "never", "jobright.ai": "never", "freehire.me": "never",
         "metacareers.com": "never", "careers.hadrian.io": "never", "jobs.a16z.com": "Consider", "careers.celesta.vc": "Consider", "hiring.cafe": "refuses", "linkedin.com": "its terms forbid scripts: alert e-mails only",
         "jobs.lever.co": "closed to Claude (use api.lever.co)", "app.trinethire.com": "closed to Claude", "ats.rippling.com": "403", "remoteok.com": "closed to Claude", "aifunding.me": "closed to Claude",
         "careers.werner.com": "closed to Claude", "npag.com": "closed to Claude", "www.ons.org": "closed to Claude", "fleetdm.com": "closed to Claude", "jobs.dayforcehcm.com": "refused", "simplify.jobs": "denied",
         "fundup.ai": "closed to Claude", "www.startuphub.ai": "closed to Claude", "seedtable.com": "Cloudflare check", "vcnewsdaily.com": "its terms allow normal browsing only (no downloading or storing)", "www.vcnewsdaily.com": "its terms allow normal browsing only (no downloading or storing)",
         "vcbacked.co": "its terms forbid automated reading"}
# 2026-12-30: read with termscheck.py after vcbacked.co. Their robots.txt is open, but their terms forbid robots, scrapers or other automated reading (or the page with the terms refuses us).
# Roles from these sites come only from their alert e-mails or from the applicant; look the posting up at the employer.
_T = "its terms forbid automated reading"
FIXED.update({h: _T for h in ("builtin.com", "builtinnyc.com", "builtinsf.com", "builtinla.com", "builtinaustin.com", "builtinboston.com", "builtinchicago.org", "builtincolorado.com", "builtinseattle.com",
    "tealhq.com", "dice.com", "ycombinator.com", "workatastartup.com", "themuse.com", "fairygodboss.com", "venturefizz.com", "aijobs.com", "4dayweek.io", "governmentjobs.com", "remotive.com", "execthread.com",
    "kariaa.com", "getro.com", "remowork.life", "imsearch.com")})
FIXED.update({"jobgether.com": "its home page refuses (403)", "web3.career": "its terms page refuses (403)", "theorg.com": "refuses (403)", "diversifiedsearchgroup.com": "refuses (403)", "drgtalent.com": "refuses (403)"})
del FIXED["ycombinator.com"]; FIXED.update({"www.ycombinator.com": _T, "ycombinator.com": _T}); OPEN = {"news.ycombinator.com": "Hacker News: only through its published API"}
FIXED.update({h: _T for h in ("bitcoinerjobs.com", "skipthedrive.com", "powertofly.com", "remoters.net")}); FIXED.update({"jobs.towardsai.net": "robots.txt closes it to ClaudeBot", "jobs.towardsai.com": "robots.txt closes it to ClaudeBot", "underdog.io": "terms forbid automated reading", "modernskillstack.com": "Substack's terms forbid scraping", "jobtensor.com": "refuses (403)", "jooble.org": "refuses (403)", "datasciencejobs.com": "terms: one copy to look at only", "openjobshq.com": "list only from its closed /api/", "jobboardai.io": "list only from its closed /api/"})   # read 2026-12-30
FIXED.update({h: "terms forbid automated reading" for h in ("execsearches.com", "scionexecutivesearch.com", "scionstaffing.com", "www.rivierapartners.com", "mbexec.com", "www.zrgpartners.com")})   # executive-search firms, read 2026-12-30
FIXED.update({"career-portal.cloud": "robots.txt closes it to ClaudeBot", "bespokepartners.com": "robots.txt closes it"})   # read 2026-12-30
FIXED.update({"www.idealist.org": "terms forbid automated tools (read 2026-12-31)", "www.terra.do": "terms forbid robots (read 2026-12-31)", "www.theblock.co": "terms forbid automated collection (read 2026-12-31)", "www.commongoodcareers.org": "terms forbid scraping (same firm as dsgco.com, read 2026-12-31)", "www.hedgefundcareers.com": "refuses (403)", "www.bluesteps.com": "refuses (403)", "koyapartners.com": "terms forbid scraping (dsgco.com, read 2026-12-31)", "idealist.org": "terms forbid automated tools", "www.pythonjobshq.com": "refuses (403)", "theblockchainassociation.org": "terms page refuses (403)"})
FIXED.update({"remote100k.com": "terms forbid data mining, robots and similar tools (read 2026-12-31)", "hercjobs.org": "terms forbid robots and other automated means (read 2026-12-31)", "startup.jobs": "refuses (403)"})
FIXED.update({h: "terms forbid scraping, robots or other automated means (read 2026-12-31)" for h in ("www.edtech.com", "edtech.com", "www.joinleland.com", "joinleland.com", "www.virtualvocations.com", "virtualvocations.com", "www.zippia.com", "zippia.com", "www.talent.com", "talent.com")})
FIXED.update({"dynamitejobs.com": "refuses or closes scripts", "ethglobal.com": "refuses or closes scripts", "www.producthunt.com": "refuses or closes scripts", "www.vpjobs.com": "refuses or closes scripts", "www.fintechjobs.com": "refuses (403)", "scalajobs.com": "refuses (429)",
              "www.f6s.com": "robots.txt closes it", "www.techfetch.com": "robots.txt closes it", "jobs.prudential.com": "answers scripts with an Imperva human check", "jobs.pgim.com": "answers scripts with an Imperva human check"})   # seen 2026-12-31
# Dice and ZipRecruiter: their websites stay closed. Open are only the interfaces they publish for AI assistants, mcp.dice.com/mcp and api.ziprecruiter.com/mcp, under their own rules (mcpjobs.py; RULES.md, 2026-12-31).
# startup.jobs: the same: the website refuses scripts and stays closed; api.startup.jobs/mcp is what it publishes for AI assistants (openidx.py, source sj); 4dayweek.io/api/mcp likewise (source fd).
FIXED.update({"jobs.njtransit.com": "refuses (403, Cloudflare check)", "bambusdev.my.site.com": "asks for a reCAPTCHA"})   # seen 2026-12-31
FIXED.update({"rwajobs.org": "republishes the feed of web3.career, which refuses robots (403)"})   # read 2026-12-30
FIXED.update({"icrunchdata.com": "robots.txt closes everything", "techjobsforgood.com": "its terms could not be read", "pompcryptojobs.com": "refuses (403)", "jobs.beincrypto.com": "refuses (403)"})   # read 2026-12-30
FIXED.update({h: "its terms forbid scraping / automated access (read 2026-12-30)" for h in ("www.ai-governance-jobs.com", "ai-governance-jobs.com", "www.ethereumjobboard.com", "ethereumjobboard.com", "sailonchain.com", "www.sailonchain.com", "wearedistributed.org")})
FIXED.update({h: "its terms forbid scraping / automated tools (read 2026-12-30)" for h in ("zapply.jobs", "www.newyorktechjobs.com", "newyorktechjobs.com", "bot-jobs.com", "resumax.ai", "jobmesh.io")})
FIXED.update({"roletrackr.com": "refuses scripts (429)", "whoishiring.us": "refuses (403)"})   # read 2026-12-30
FIXED.update({"www.paycomonline.net": "terms (2026-12-30): paycom.com/terms-of-use forbids any automated system to extract data", "paycomonline.net": "terms (2026-12-30): see www.paycomonline.net", "www.paycom.com": "terms (2026-12-30): no automated extraction"})
FIXED.update({"www.applicantpro.com": "robots.txt (2026-12-30): closed to ClaudeBot, Claude-Web and anthropic-ai; single postings on <employer>.applicantpro.com are open", "www.cmbinfo.com": "2026-12-30: careers page answers 403 to scripts"})
FIXED.update({h: "terms (2027-01-01): forbid automated agents / crawling" for h in ("www.kindercare.com", "kindercare.com", "careers.kindercare.com", "mappa.ai", "www.mappa.ai")} | {"www.apriori.com": "refuses (403), 2027-01-01", "apriori.com": "refuses (403), 2027-01-01"})
FIXED.update({h: "terms (read 2027-01-01): no scraping or automatic collection" for h in ("www.remotedxb.com", "remotedxb.com")} | {h: "refuses (403), 2027-01-01" for h in ("trojan.com", "www.trojan.com", "trojan.app", "www.trojan.app")})
FIXED.update({"micro1.ai": "candidate terms (read 2027-01-01): no crawling, scraping or automated scripts"})
FIXED.update({"www.ziprecruiter.com": "its website refuses scripts (403); only its interface for AI assistants is open (api.ziprecruiter.com/mcp)"})   # 2027-01-02: one page was tried by a check script
SWEEP = {"careers.hibob.com": "HiBob's terms forbid systematic collection", "jobs.jobvite.com": "Jobvite's terms forbid scraping", "app.jobvite.com": "Jobvite's terms forbid scraping", "app.dover.com": "Dover's terms forbid robots"}   # one posting, to apply to it, is fine
try: SWEEP.update(__import__("json").load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "terms_no.json"))))   # employers' own career sites (termscheck.py): no sweeps; opening one posting to apply to it is fine
except OSError: pass
GETRO = {"jobs.accel.com", "jobs.dcvc.com"}   # Getro boards without a Getro name in the DNS
def never(h):
    h = (urlsplit(h).netloc if "//" in h else h.split("/")[0]).split(":")[0].lower().strip(".")
    if h in OPEN: return ""
    for k, v in FIXED.items():
        if h == k or h.endswith("." + k): return v
    if h in GETRO: return "Getro board: " + _T
    try: n, al, _ = socket.gethostbyname_ex(h)
    except OSError: return ""
    if any("consider.com" in x for x in [n] + al): return "Consider"
    return "Getro board: " + _T if any(x.endswith(("getro.com", "monday.vc")) for x in [n] + al) else ""
def swept(h):
    """-> why this host may not be swept ("" = it may): never() plus the employers whose own terms forbid it (terms_no.json), with or without www."""
    h = (urlsplit(h).netloc if "//" in h else h.split("/")[0]).split(":")[0].lower().strip("."); b = h.removeprefix("www.")
    return never(h) or SWEEP.get(h, "") or SWEEP.get(b, "") or SWEEP.get("www." + b, "")
def stop(*hosts):
    """first line of a reader: ends the run when one of its hosts must not be read by a script"""
    for h in hosts:
        w = never(h) or SWEEP.get(h, "")
        if w: sys.exit(f"{os.path.basename(sys.argv[0])}: not run. {h}: {w} (never_hosts.py)")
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
        w = never(a) or (closed(a) if urlsplit(a if "//" in a else "//" + a).path not in ("", "/") else ""); t = "" if w else swept(urlsplit(a if "//" in a else "//" + a).netloc); print("NEVER " if w else "NOSWEEP" if t else "ok    ", a, w or (t and t + ": no sweeps, only one posting opened to read it or apply"))
