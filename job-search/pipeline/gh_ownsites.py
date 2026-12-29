"""gh_ownsites.py <raw.json> [<raw.json> ...]
Finds followed Greenhouse employers whose OWN website lists its openings, so ownpages.py can read them every hour without Greenhouse's shared limit.
Input: saved Greenhouse readings (harvest.py *_raw.json). The company's website is taken from the text of its own postings (never guessed), its careers page from the
links on that website (robots.txt obeyed), and the page is kept only when it carries Greenhouse job numbers. Working pages are appended to ownpages_hosts.txt;
websites already tried are remembered in $SC/harvest/gh_sites_tried.json. Run it after every Greenhouse round."""
import sys, os, re, json, time, collections, urllib.robotparser, concurrent.futures as cf
from urllib.parse import urljoin, urlsplit
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import siteboards as S
FILES = sys.argv[1:]; sys.argv = ["ownpages.py", "ghsites", "7", "ok"]
src = open(os.path.join(HERE, "ownpages.py")).read().split('if __name__ == "__main__":')[0]; __file__ = os.path.join(HERE, "ownpages.py"); exec(compile(src, __file__, "exec"))
TRIED = os.path.join(OUTD, "gh_sites_tried.json"); HOSTS = os.path.join(HERE, "ownpages_hosts.txt")
K = lambda s: re.sub(r"[^a-z0-9]", "", str(s or "").lower())
SKIP = re.compile(r"greenhouse|linkedin|facebook|twitter|instagram|youtube|glassdoor|google|e-verify|eeoc|dol\.gov|uscis|justice|bit\.ly|medium\.com|github|forbes|techcrunch|wsj|nytimes|bloomberg|crunchbase|builtin|zoom\.us|calendly|notion|typeform|cloudfront|amazonaws|youtu\.be|ashby|lever\.co|workable|inc\.com$|fortune|businesswire|prnewswire|onetrust|wikipedia|gmail\.com|apple\.com$", re.I)
tried = json.load(open(TRIED)) if os.path.exists(TRIED) else {}
known = {re.sub(r"^#no ", "", l.strip()).split("/")[2].removeprefix("www.") for l in open(HOSTS) if "://" in l}
def websites():
    T, N = collections.defaultdict(list), {}
    for f in FILES:
        d = json.load(open(f))
        for x in (d if isinstance(d, list) else list(d.values())):
            if isinstance(x, dict) and x.get("ats") == "greenhouse" and x.get("board") and len(T[x["board"]]) < 6:
                N[x["board"]] = x.get("company") or x["board"]; T[x["board"]].append((x.get("jd") or "")[:20000].lower())
    for b, L in T.items():
        c = collections.Counter()
        for t in L:
            for d in set(re.findall(r"(?:https?://|www\.)([a-z0-9.-]{3,80}\.(?:com|ai|io|co|org|net|dev|tech|health|finance|xyz|so|app|us|inc|bio|energy|capital|security|cloud))\b", t)) | set(re.findall(r"@([a-z0-9-]{2,60}\.(?:com|ai|io|co|org|net|dev|tech|health))\b", t)):
                if not SKIP.search(d): c[d.removeprefix("www.")] += 1
        k, nk = K(b), K(N[b])
        for d, _ in c.most_common(25):
            core = K(d.split(".")[-2])
            if len(core) > 2 and (core in k or k in core or core in nk or (len(nk) > 3 and nk in core)): yield N[b], "https://" + d; break
def careers(web):
    """the careers pages the company links to from its own home page (at most three)"""
    root = "{0.scheme}://{0.netloc}".format(urlsplit(web)); rp = urllib.robotparser.RobotFileParser()
    try:
        try: _, t = S.get(root + "/robots.txt", 8); rp.parse(t.splitlines() if "<html" not in t[:300].lower() else [])
        except Exception: rp.parse([])
        ok = lambda u: rp.can_fetch("ClaudeBot", u) and rp.can_fetch("*", u)
        if not ok(web): return []
        fin, t = S.get(web); base = urlsplit(fin).netloc.removeprefix("www."); L = []
        for h, x in S.LINK.findall(t):
            x = re.sub(r"<[^>]+>|\s+", " ", x).strip()
            if re.search(r"career|\bjobs?\b|hiring|join (us|our)|open (roles|positions)|work (with|at) us", x + " " + h, re.I) and not re.search(r"blog|/news|press|mailto|early-careers|intern", h, re.I):
                u = urljoin(fin, h).split("#")[0]; n = urlsplit(u).netloc.removeprefix("www.")
                if n == base or n.endswith("." + ".".join(base.split(".")[-2:])): L.append(u)
        return [u for u in (list(dict.fromkeys(L))[:3] or [f"https://{urlsplit(fin).netloc}/careers"]) if ok(u)]
    except Exception: return []
if __name__ == "__main__" or True:
    T0 = time.time(); W = [(n, w) for n, w in dict((w, (n, w)) for n, w in websites()).values() if w.split("/")[2].removeprefix("www.") not in known and w not in tried and not any(h.endswith("." + w.split("/")[2].removeprefix("www.")) for h in known)]
    with cf.ThreadPoolExecutor(16) as ex: A = list(ex.map(lambda nw: (nw, careers(nw[1])), W))
    C = [u for _, L in A for u in L]; seen = set(OK); good = []
    with cf.ThreadPoolExecutor(16) as ex:
        for u, (st, J) in zip(C, ex.map(one, C)):
            if st["why"] == "ok" and st["host"] not in seen: seen.add(st["host"]); good.append(st["page"]); SEEN[st["host"]] = sorted(J); print("  works:", st["page"], st["n"], "| this week:", [(t[:60], d) for n, (t, d) in J.items() if d and d >= time.strftime("%Y-%m-%d", time.gmtime(CUT)) and ns["ENG"].search(t) and not ns["NO"].search(t)][:6])
    for (n, w), L in A: tried[w] = time.strftime("%Y-%m-%d", time.gmtime())
    for p, o in ((okp, OK), (sp, SEEN), (TRIED, tried)): json.dump(o, open(p + ".tmp", "w"), indent=0); os.replace(p + ".tmp", p)
    if good: open(HOSTS, "a").write("".join(u + "\n" for u in good))
    print(f"gh_ownsites: {len(W)} websites, {len(C)} careers pages, {len(good)} new working | {time.time() - T0:.0f} s")
