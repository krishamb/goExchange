#!/usr/bin/env python3
"""siteboards.py <companies.json> <out.json> [threads=16]: which application system do these companies use?
Reads only the companies' own websites (home page, then the page behind their own "Careers" / "Jobs" link; at most 4 pages a site, robots.txt respected) and notes the
job boards they link to or embed: [{"name","web",...}] -> [{"name","web","found":[["ashby","slug"],...],"careers":url}]. Nothing is guessed except /careers and /jobs on the company's
own site when its home page (often drawn by a script) shows no link. Resumes: companies already in <out.json> are skipped."""
import sys, json, re, os, time, html, threading, urllib.request, urllib.error, urllib.robotparser, concurrent.futures as cf
from urllib.parse import urljoin, urlsplit, unquote
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import never_hosts as N
UA = "Mozilla/5.0 (X11; Linux x86_64) Claude-User"
PAT = [("ashby", r"(?:jobs\.ashbyhq\.com|api\.ashbyhq\.com/posting-api/job-board)/([\w.%-]+)"), ("lever", r"(?:jobs(?:\.eu)?\.lever\.co|api(?:\.eu)?\.lever\.co/v0/postings)/([\w.%-]+)"),
       ("greenhouse", r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?!embed)([\w-]+)"), ("greenhouse", r"greenhouse\.io/embed/job_(?:board|app)(?:/js)?\?(?:[^\"'\s]*?&(?:amp;)?)?for=([\w-]+)"),
       ("greenhouse", r"boards-api\.greenhouse\.io/v1/boards/([\w-]+)"), ("workable", r"apply\.workable\.com/(?!api)([\w-]+)"), ("rippling", r"ats\.rippling\.com/(?:[a-z]{2}(?:-[A-Z]{2})?/)?([\w-]+)"),
       ("gem", r"jobs\.gem\.com/([\w-]+)"), ("bamboohr", r"(?<![\w-])([\w-]{1,60})\.bamboohr\.com/(?:careers|jobs)"), ("breezy", r"(?<![\w-])([\w-]{1,60})\.breezy\.hr"), ("pinpoint", r"(?<![\w-])([\w-]{1,60})\.pinpointhq\.com"), ("teamtailor", r"(?<![\w-])([\w-]{1,60})\.(?:na\.)?teamtailor\.com"),
       ("recruitee", r"(?<![\w-])([\w-]{1,60})\.recruitee\.com"), ("smartrecruiters", r"(?:careers|jobs)\.smartrecruiters\.com/([\w-]+)"), ("workday", r"(?<![\w-])([\w-]{1,60})\.wd\d+\.myworkday(?:jobs|site)\.com"), ("jobvite", r"jobs\.jobvite\.com/([\w-]+)"),
       ("kula", r"careers\.kula\.ai/([\w-]+)"), ("dover", r"app\.dover\.com/(?:jobs|apply)/([\w-]+)"), ("paylocity", r"recruiting\.paylocity\.com/recruiting/jobs/All/([\w-]+)"), ("jazzhr", r"(?<![\w-])([\w-]{1,60})\.applytojob\.com"), ("hibob", r"(?<![\w-])([\w-]{1,60})\.careers\.hibob\.com"),
       ("personio", r"(?<![\w-])([\w-]{1,60})\.jobs\.personio\.(?:com|de)"), ("notion", r"(?<![\w-])([\w-]{1,60}\.notion\.site/[\w-]*(?:career|job|hiring|join)[\w-]*)"), ("waas", r"(?:workatastartup|ycombinator)\.com/companies/([\w-]+)"), ("comeet", r"comeet\.com?/jobs/([\w-]+)"), ("polymer", r"jobs\.polymer\.co/([\w-]+)")]
SKIP = {"embed", "js", "api", "www", "app", "static", "assets", "careers", "jobs", "support", "help", "status", "images", "cdn", "marketing", "v1", "widget", "blog", "docs", "en", "resources", "info", "go", "hire"}
LINK = re.compile(r"""<a\b[^>]*href=["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.I | re.S)
def get(u, t=14):
    if N.swept(urlsplit(u).netloc.lower().split(":")[0]): raise ValueError("terms forbid scripted reading or the site refuses it")   # 2026-12-31: checked at every address, also after a careers link leads elsewhere
    q = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
    end, buf = time.time() + 25, b""
    with urllib.request.urlopen(q, timeout=t) as r:
        while len(buf) < 3_000_000 and time.time() < end:   # a page that trickles in for ever is cut off
            x = r.read(65536)
            if not x: break
            buf += x
        return r.geturl(), buf.decode("utf-8", "replace")
def boards(t):
    t = re.sub(r"[A-Za-z0-9+/=_-]{400,}", " ", html.unescape(t).replace("\\/", "/")); out = []   # embedded pictures and fonts out first
    for a, rx in PAT:
        for m in re.finditer(rx, t, re.I):
            s = unquote(m.group(1)).strip(".")
            if s.lower() not in SKIP and len(s) > 1 and (a, s) not in out: out.append((a, s))
    return out[:8]
def one(c):
    web = c.get("web") or ""; r = {**c, "found": [], "careers": "", "err": ""}
    if not web: r["err"] = "no site"; return r
    if not web.startswith("http"): web = "https://" + web
    root = "{0.scheme}://{0.netloc}".format(urlsplit(web)); rp = urllib.robotparser.RobotFileParser(); allow = lambda u: True
    try:
        try: _, t = get(root + "/robots.txt", 8); rp.parse(t.splitlines() if "<html" not in t[:300].lower() else []); allow = lambda u: rp.can_fetch("ClaudeBot", u) and rp.can_fetch("*", u)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429, 503): r["err"] = f"robots {e.code}"; return r
        if not allow(web): r["err"] = "robots closed"; return r
        fin, t = get(web); got = boards(t); seen = {web.rstrip("/"), fin.rstrip("/")}; todo = []
        for h, x in LINK.findall(t):
            x = re.sub(r"<[^>]+>|\s+", " ", x).strip()
            if re.search(r"career|\bjobs?\b|hiring|join (us|our|the)|open (roles|positions)|work (with|at|for) us|we.?re hiring|vacanc", x + " " + h, re.I) and not re.search(r"blog|/news|press|steve", h, re.I): todo.append(urljoin(fin, h))
        todo = list(dict.fromkeys(todo)); base = "{0.scheme}://{0.netloc}".format(urlsplit(fin))
        if not todo and not got: todo = [base + "/careers", base + "/jobs"]
        n = 0
        for u in todo:
            if got and any(a in ("ashby", "lever", "greenhouse") for a, _ in got): break
            if u.rstrip("/") in seen or n >= 3 or not u.startswith("http"): continue
            seen.add(u.rstrip("/")); b = boards(u)
            if b: got += [x for x in b if x not in got]; continue
            if urlsplit(u).netloc.split(":")[0].removeprefix("www.") != urlsplit(base).netloc.removeprefix("www.") and not urlsplit(u).netloc.endswith(".".join(urlsplit(base).netloc.split(".")[-2:])): continue   # only the company's own site
            if not allow(u): continue
            n += 1; time.sleep(0.5)
            try: f2, t2 = get(u)
            except Exception: continue
            r["careers"] = r["careers"] or f2; got += [x for x in boards(f2 + " " + t2) if x not in got]
        r["found"] = got
    except urllib.error.HTTPError as e: r["err"] = f"HTTP {e.code}"
    except Exception as e: r["err"] = type(e).__name__
    return r
def main():
    src, out = sys.argv[1:3]; th = int(sys.argv[3]) if len(sys.argv) > 3 else 16; C = json.load(open(src)); D = json.load(open(out)) if os.path.exists(out) else []
    have = {(x["name"], x.get("web")) for x in D}; T = [c for c in C if (c["name"], c.get("web")) not in have]; lock = threading.Lock(); t0 = time.time(); print(len(C), "companies,", len(T), "to read", flush=True)
    def save():
        with open(out + ".tmp", "w") as f: json.dump(D, f, indent=0)
        os.replace(out + ".tmp", out)
    with cf.ThreadPoolExecutor(th) as ex:
        for n, fu in enumerate(cf.as_completed([ex.submit(one, c) for c in T]), 1):
            r = fu.result()
            with lock:
                D.append(r)
                if n % 50 == 0: save(); print(n, "read,", sum(1 for x in D if x["found"]), "with a board,", int(time.time() - t0), "s", flush=True)
    save(); print("done:", len(D), "| with a board:", sum(1 for x in D if x["found"]), "| errors:", sum(1 for x in D if x["err"]), "|", int(time.time() - t0), "s")
if __name__ == "__main__": main()
