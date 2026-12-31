"""ownpages.py <tag> [days=7] [ok | learn | address,address | @file] -> new roles on employers' OWN job pages that carry Greenhouse job numbers (added 2026-12-29).

Greenhouse hands out few boards per round to readers without an employer key; many employers also list the same jobs on their own site. Per employer: robots.txt, then the
job list page (one request; the first time up to three addresses are tried, OWN_GAP 2 s apart), up to 16 employers side by side. Nothing here asks Greenhouse for anything.
1) ownpages_hosts.txt: one address per employer, taken from links the employers published themselves (…?gh_jid=<number>); the address that worked is remembered in harvest/own_ok.json.
2) job numbers + titles on the page (JSON or links). Numbers seen in an earlier run (harvest/own_seen.json) are skipped; so are numbers handed out before the window (sfdate.gh_age / OWN_MIN7).
3) titles are screened with harvest.py's ENG / NO; what is left is printed with "first_published" when the page tells it: check the posting itself before listing or applying.
The first 401 / 403 / 406 / 429 / 503 of a host pauses that host for 1 h (blocks.json). Output: harvest/own_<tag>.json (all new numbers), printed: the ones worth opening."""
import concurrent.futures as cf, html, json, os, re, sys, threading, time, urllib.robotparser
from urllib.parse import urlsplit, urlunsplit
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ.setdefault("GATES_NO_CAP", "1")
import gates as g, sfdate
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"; BLK = os.path.join(HERE, "blocks.json")
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; ARG = sys.argv[3] if len(sys.argv) > 3 else "@" + os.path.join(HERE, "ownpages_hosts.txt")
GAP = float(os.environ.get("OWN_GAP") or 2); MIN7 = int(os.environ.get("OWN_MIN7") or 8495000); CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400; LOCK = threading.Lock()
okp, sp = OUTD + "/own_ok.json", OUTD + "/own_seen.json"; OK = json.load(open(okp)) if os.path.exists(okp) else {}; SEEN = json.load(open(sp)) if os.path.exists(sp) else {}
def learn():
    """employers whose Greenhouse postings point to their own site, from the saved Greenhouse rounds: added to ownpages_hosts.txt (one address per host)"""
    import glob
    hp = os.path.join(HERE, "ownpages_hosts.txt"); have = {urlsplit(l.strip().removeprefix("#no ")).netloc.lower().removeprefix("www.") for l in open(hp) if l.startswith(("http", "#no http"))}; add = {}   # "#no <address>" = refused or not to be read: never added again
    for f in sorted(glob.glob(OUTD + "/h[0-9]*_raw*.json") + glob.glob(OUTD + "/only_h[0-9]*_raw.json")):
        try: D = json.load(open(f))
        except Exception: continue
        for x in D:
            u = (x.get("url") or "") if isinstance(x, dict) else ""; h = urlsplit(u).netloc.lower()
            if x.get("ats") == "greenhouse" and h and not h.endswith("greenhouse.io") and h.removeprefix("www.") not in have: add.setdefault(h, "https://" + h + urlsplit(u).path)
    if add:
        with open(hp, "a") as fh: fh.write("\n".join(add[h] for h in sorted(add)) + "\n")
    return len(add)
if ARG == "learn": print("ownpages: employers added:", learn()); sys.exit()
CLOSED = {urlsplit(l.strip().removeprefix("#no ")).netloc.lower() for l in open(os.path.join(HERE, "ownpages_hosts.txt")) if l.startswith("#no http")}   # refused, or not to be read
L = list(OK.values()) if ARG == "ok" else [l.split("#")[0].strip() for l in (open(ARG[1:]).read().split("\n") if ARG[0] == "@" else ARG.split(","))]; L = [x for x in dict.fromkeys(L) if x]   # ok: only the employers whose page worked before (hourly)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS"): exec(re.search(rf"^{nm} = re\.compile\(.*$", src, re.M).group(0).split("   # ")[0], ns)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36", "Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}
import gzip, urllib.error, urllib.request, never_hosts
class Stop(Exception): pass
class Redir(urllib.request.HTTPRedirectHandler):
    """2026-12-30: courtyard.io/careers only forwards to the employer's board on job-boards.greenhouse.io. Those pages are not read in bulk (Greenhouse's API limit must not be sidestepped), nor any site on the
    never list: stop at such a redirect, before the request goes out."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        h = urlsplit(newurl).netloc.lower()
        if h.endswith("greenhouse.io") or never_hosts.never(h): raise Stop("forwards to " + h)
        return super().redirect_request(req, fp, code, msg, headers, newurl)
OPEN = urllib.request.build_opener(Redir)
def get(u, robots=False):
    try:
        with OPEN.open(urllib.request.Request(u, headers=UA), timeout=40) as r: b = r.read(12_000_000); b = gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b; return b.decode("utf-8", "replace"), r.geturl()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            with LOCK:
                d = json.load(open(BLK)); d[urlsplit(u).netloc] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "ownpages.py"}
                tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK)
            raise Stop(f"refused {e.code}")
        return "", u
    except Stop: raise
    except Exception: return "", u
def rules(txt):
    """robots.txt -> allowed(url) for ClaudeBot and *; longest match wins, * and $ honoured"""
    G, cur, last = {}, [], None
    for l in txt.splitlines():
        l = l.split("#")[0].strip(); k, _, v = l.partition(":"); k, v = k.strip().lower(), v.strip()
        if k == "user-agent":
            if last != "user-agent": cur = []
            cur.append(v.lower()); [G.setdefault(a, []) for a in cur]
        elif k in ("allow", "disallow") and cur and v: [G[a].append((k == "allow", v)) for a in cur]
        elif k == "crawl-delay" and cur: [G[a].append(("delay", v)) for a in cur]
        if k: last = k
    R = [G[a] for a in ("claudebot", "claude-user", "claude-web", "anthropic-ai", "*") if a in G]
    def ok(u):
        s = urlsplit(u); p = (s.path or "/") + ("?" + s.query if s.query else "")
        for rs in R:
            best = (-1, True)
            for a, v in rs:
                if a == "delay": continue
                rx = "^" + re.escape(v).replace(r"\*", ".*"); rx = rx[:-2] + "$" if rx.endswith(r"\$") else rx
                if re.match(rx, p) and (len(v), a) > best: best = (len(v), a)
            if not best[1]: return False
        return True
    return ok, max([0.0] + [float(v) for rs in R for a, v in rs if a == "delay" and re.fullmatch(r"\d+(\.\d+)?", v)])
def cands(u):
    """list-page addresses for a posting address, most likely first"""
    s = urlsplit(u); seg = [x for x in s.path.split("/") if x]; out = []
    if re.search(r"\d{6,}", s.path): seg = seg[:next(i for i, x in enumerate(seg) if re.search(r"\d{6,}", x))]
    mk = lambda q: urlunsplit((s.scheme or "https", s.netloc, "/" + "/".join(q) + ("/" if q and s.path.endswith("/") else ""), "", ""))
    out.append(mk(seg))
    while seg and len(out) < 3:
        seg = seg[:-1]
        if seg: out.append(mk(seg))
    return list(dict.fromkeys(out))
ID = re.compile(r"(?<!\d)(\d{7}00[2-9]|[4-9]\d{6}|\d{7}10[1-3])(?![0-9A-Za-z])")
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()
PLACE = {}
def place(w):
    """the place a job entry names: "location":{"name":"X"}, "location":"X" or "locations":{"x":"X"}"""
    m = re.search(r'"(?:job_post_)?locations?(?:Name)?"\s*:\s*(?:\[?\{\s*"[^"]{1,60}"\s*:\s*)?"([^"]{2,120})"', w); return txt(m.group(1)) if m else ""
def jobs(b):
    """{number: (title, first_published)} on a page"""
    u = b.replace('\\"', '"').replace("\\/", "/").replace("&amp;", "&").replace("&quot;", '"'); J = {}
    A = list(re.finditer(r'"absolute_url"\s*:\s*"[^"]*?(?<!\d)(\d{7}00[2-9]|[4-9]\d{6}|\d{7}10[1-3])(?![0-9A-Za-z])[^"]*"', u))
    if len(A) >= 2:   # the page carries Greenhouse's own job list: take title and first day from each job's own entry (not department numbers)
        for i, m in enumerate(A):
            w = u[m.end():A[i + 1].start() if i + 1 < len(A) else m.end() + 60000]
            t = re.search(r'"title"\s*:\s*"((?:[^"\\]|\\.){4,160})"', w); f = re.search(r'"first_published"\s*:\s*"(\d{4}-\d\d-\d\d)', w)
            J[m.group(1)] = (txt(t.group(1)) if t else "", f.group(1) if f else "")
            PLACE[m.group(1)] = place(w)
        return {n: v for n, v in J.items() if real(n)}
    for m in re.finditer(r'(?:gh_jid=|/jobs?/|"(?:id|jobId|job_id|greenhouseId|ghId)"\s*:\s*"?|/)(\d{7}00[2-9]|[4-9]\d{6}|\d{7}10[1-3])(?![0-9A-Za-z])', u):
        n, p = m.group(1), m.start(1); w0 = max(0, p - 700); w = u[w0:p + 900]; best = None
        for t in re.finditer(r'"(?:title|jobTitle|job_title|[Nn]ame)"\s*:\s*"([^"]{4,140})"', w):
            d = abs(w0 + t.start() - p); best = (d, t.group(1)) if best is None or d < best[0] else best
        a = re.search(r'<a\b[^>]*' + n + r'[^>]*>(.*?)</a>', u[max(0, p - 600):p + 1500], re.S); at = txt(a.group(1)) if a else ""
        if at and len(at) > 4 and not re.fullmatch(r"(?i)(apply|view|see|learn|read|open|details)\b.{0,24}", at): t = at[:160]
        elif best: t = txt(best[1])
        else:
            h = re.findall(r"<h[1-6][^>]*>(.*?)</h[1-6]>", u[w0:p], re.S); t = txt(h[-1])[:160] if h else ""
        f = re.search(r'"(?:first_published|published_at|publishedAt)"\s*:\s*"(\d{4}-\d\d-\d\d)', w[max(0, p - w0 - 100):])
        if n not in J or (t and not J[n][0]): J[n] = (t, f.group(1) if f else "")
        if not PLACE.get(n): PLACE[n] = place(re.split(r'"(?:id|jobId|job_id|ghId|greenhouseId)"\s*:', w[max(0, p - w0):])[0])
    return {n: v for n, v in J.items() if real(n)}
def one(u):
    h = urlsplit(u).netloc.lower(); B = json.load(open(BLK)); st = {"host": h}
    nm = next((x for x in reversed(h.split(".")[:-1]) if x not in ("com", "co", "www", "careers", "jobs")), h)
    w = never_hosts.swept(h)   # 2026-12-30 15:00Z: "ok" runs take their list from own_ok.json, which still held 23 employers whose terms forbid robots (read every hour until then): checked here, for every address
    if w or h in CLOSED:
        with LOCK: OK.pop(h, None)
        return st | {"why": "closed: " + str(w or "refused before (#no)")[:60]}, {}
    if g.NEVER.search(nm) or g.EXTRA_NEVER.search(nm) or g.norm(nm) in g.INTERVIEWING: return st | {"why": "never-apply / interviewing"}, {}
    if g.prior(nm)["count"] >= g.LIMIT_PER_COMPANY and g.norm(nm) not in g.NO_LIMIT and ARG == "ok": return st | {"why": "company limit"}, {}
    if time.time() < float((B.get(h) or {}).get("until", 0) or 0): return st | {"why": "paused"}, {}
    try:
        rb, _ = get(f"https://{h}/robots.txt"); ok, dl = rules("" if "<html" in rb[:400].lower() else rb)
        if dl > 20: return st | {"why": f"asks for {dl:.0f} s"}, {}
        for c in ([OK[h]] if h in OK else cands(u)):
            if not ok(c): st["why"] = "closed by robots.txt"; continue
            time.sleep(max(GAP, dl)); b, fin = get(c); J = jobs(b) if b else {}
            if len(J) >= 2 or (J and h in OK):
                with LOCK: OK[h] = c
                return st | {"why": "ok", "page": c, "n": len(J)}, J
            st["why"] = "no job numbers on the page" if b else "no page"
        return st, {}
    except Stop as e:
        if str(e).startswith("forwards to"):
            with LOCK: OK.pop(h, None)
        return st | {"why": str(e)}, {}
    except Exception as e: return st | {"why": f"error {type(e).__name__}: {str(e)[:80]}"}, {}
TOP = {"002": 8997918, "003": 8242539, "004": 6304825, "005": 4766522, "006": 4738527, "007": 5336256, "008": 5520730, "009": 4562931, "101": 5089857, "102": 5089857, "103": 5089857}   # newest numbers seen on 2026-12-29, one counter per ending
def real(n):
    """a number far beyond the newest one seen for its ending is something else (office, department or page number)"""
    room = 40000 + 4000 * max(0, (time.time() - 1798502400) / 86400)
    return int(n) <= 8518000 + room if len(n) == 7 else int(n[:7]) <= TOP.get(n[7:], 0) + room
def young(h, n):
    if len(n) == 7: return int(n) >= MIN7
    a = sfdate.gh_age(f"https://x/jobs/{n}"); return a is None or a > CUT - 12 * 86400
if __name__ == "__main__":
    T0 = time.time(); new, stats = [], []
    with cf.ThreadPoolExecutor(16) as ex:
        for st, J in ex.map(one, L):
            stats.append(st); h = st["host"]; old = set(SEEN.get(h) or [])
            for n, (t, d) in J.items():
                if n in old or (d < time.strftime("%Y-%m-%d", time.gmtime(CUT)) if d else not young(h, n)): continue   # the employer's own day decides; the number only where no day is given
                new.append({"host": h, "n": n, "title": t, "first_published": d, "place": PLACE.get(n, ""), "page": st.get("page")})
            if J: SEEN[h] = sorted(old | set(J))
    for p, o in ((okp, OK), (sp, SEEN), (f"{OUTD}/own_{tag}.json", new)): json.dump(o, open(p + ".tmp", "w"), indent=0); os.replace(p + ".tmp", p)
    c = {}
    for s in stats: c[s["why"]] = c.get(s["why"], 0) + 1
    print(f"ownpages {tag}: {len(L)} employers", c, "| new numbers", len(new), f"| {time.time() - T0:.0f} s")
    US = re.compile(r"united states|\busa?\b|u\.s\.|new york|nyc|san francisco|bay area|california|,\s*(?:ca|ny|nj)\b|new jersey", re.I); ab = lambda x: bool(ns["NONUS"].search(x["place"] + " " + x["title"]) or re.search(r"\b(?:MX|IN|India|Mexico|UK|EMEA|APAC|LATAM)\b", x["place"])) and not US.search(x["place"] + " " + x["title"])
    hot = [x for x in new if (not x["title"] or (ns["ENG"].search(x["title"]) and not ns["NO"].search(x["title"]))) and not ab(x)]
    for x in sorted(hot, key=lambda x: (x["host"], x["n"])): print("  ", x["host"], "|", x["title"][:90] or "(no title)", "|", x["place"][:40] or "place?", "|", x["first_published"] or "-", "|", x["n"])
