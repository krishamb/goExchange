"""topstartups.py <tag> [days=7] -> topstartups.io, a board of ~28,000 jobs at venture-backed companies with direct links to the employers' postings (added 2026-12-28).

robots.txt closes only /*?page= , so only first pages are read (12 newest jobs each): every role x place x company-size filter that matters here, TS_GAP 1.2 s apart.
Cards give company, title, place, "Posted: N days ago" (the board's own finding day, a hint only) and the employer's link.
Output in <scratchpad>/harvest/: ts_<tag>_raw.json (every card), ts_<tag>_new.json (titles that pass harvest.py's rules, seen in the window, not applied to / listed / reviewed,
allowed by gates) and the Ashby / Lever / Greenhouse boards boards.json does not hold yet (ts_<tag>_boards.json). Dates and text must then be read at the employer. No personal data."""
import collections, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ["GATES_NO_CAP"] = "1"; os.chdir(HERE)
H = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; BLK = "blocks.json"
tag = sys.argv[1]; days = int(sys.argv[2]) if len(sys.argv) > 2 else 7; GAP = float(os.environ.get("TS_GAP", "1.2"))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36"}
ROLES = ["Chief Technology Officer", "Chief Product Officer", "VP Engineering", "VP Product Management", "Head of Engineering", "Head of Product Management", "Director Engineering", "Director Product Management", "Engineering Manager", "Group Product Manager", "Principal Product Manager", "Senior Product Manager", "Technical Product Manager", "Product Lead", "Product Manager", "Machine Learning Engineer", "Backend Engineer", "Full Stack Engineer", "Data Engineer", "Systems Engineer", "Engineer"]
PLACES = ["San Francisco", "New York", "Remote", "Palo Alto", "Mountain View", "San Jose", "Santa Clara", "Sunnyvale", "Redwood City", "San Mateo", ""]
SIZES = ["1-10 employees", "11-50 employees", "51-100 employees", "101-200 employees", "201-500 employees", "501-1000 employees", "1001-5000 employees", "5000+ employees"]
BIG = {"Engineer", "Engineering Manager", "Machine Learning Engineer", "Backend Engineer", "Full Stack Engineer", "Product Manager", "Senior Product Manager", "Data Engineer", "Director Engineering"}
def paused(): return time.time() < float((json.load(open(BLK)).get("topstartups.io") or {}).get("until", 0) or 0)
if paused(): sys.exit("topstartups.io is paused")
def page(q):
    u = "https://topstartups.io/jobs/?" + urllib.parse.urlencode(q); assert "page=" not in u
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r: return r.read(6000000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            c = json.load(open(BLK)); c["topstartups.io"] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}; json.dump(c, open(BLK + ".ts", "w"), indent=1); os.replace(BLK + ".ts", BLK); print("REFUSED", e.code, flush=True); return None
        return ""
    except Exception: return ""
def cards(b):
    for c in re.split(r'<div class="col-12 infinite-item">', b)[1:]:
        m = re.search(r'id="startup-website-link"><h7[^>]*>(.*?)</h7>', c, re.S); t = re.search(r'<a href ="([^"]+)"[^>]*><h5[^>]*id="job-title">(.*?)</h5>', c, re.S); l = re.search(r'fa-map-marker-alt"></i>\s*(.*?)\s*</h7>', c, re.S); p = re.search(r"Posted:\s*([^<\n]+)", c); y = re.search(r"Experience:\s*([^<\n]+)", c)
        if m and t:
            s = (p.group(1) if p else "").strip().lower(); n = re.search(r"\d+", s); d = 0 if "today" in s or "hour" in s or "minute" in s else (int(n.group(0)) if n else 1) * (30 if "month" in s else 7 if "week" in s else 1)
            yield {"company": html.unescape(m.group(1)).strip(), "title": re.sub(r"(?<=[A-Za-z0-9)\]])New$", "", html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<[^>]+>\s*New\s*</[^>]+>", "", t.group(2))))).strip()).strip(), "url": html.unescape(t.group(1)), "loc": html.unescape(l.group(1)).strip() if l else "", "age": d, "yoe": y.group(1).strip() if y else ""}
A, n, cut = {}, 0, 0; t0 = time.time(); stop = False
for role in ROLES:
    for pl in PLACES:
        Q = [dict({"role": role}, **({"job_location": pl} if pl else {}))]; i = 0
        while i < len(Q) and not stop:
            b = page(Q[i]); n += 1; time.sleep(GAP)
            if b is None: stop = True; break
            L = list(cards(b)); [A.setdefault(x["url"].split("?")[0], x) for x in L]
            if i == 0 and len(L) >= 12 and L[-1]["age"] <= days and role in BIG and pl: Q += [dict(Q[0], startup__company_size=s) for s in SIZES]; cut += 1
            i += 1
        if stop: break
    print(f"  {role}: {len(A)} jobs after {n} pages, {time.time() - t0:.0f}s", flush=True)
    if stop: break
json.dump(list(A.values()), open(H + f"ts_{tag}_raw.json", "w"))
import gates as g
src = open("harvest.py").read(); NS = {"re": re, "html": html}
for k in ("ENG", "LEVEL", "NO", "JUNIOR", "BAY", "NONUS"): exec(re.search(rf"^{k} = re\.compile\(.*$", src, re.M).group(0), NS)
W = [x for x in A.values() if x["age"] <= days]; K = [x for x in W if NS["ENG"].search(x["title"]) and not NS["NO"].search(x["title"]) and not NS["JUNIOR"].search(x["title"])]
OK = re.compile(r"san francisco|bay area|palo alto|mountain view|san jose|santa clara|sunnyvale|redwood|san mateo|menlo|cupertino|fremont|oakland|berkeley|south san|burlingame|foster city|san (?:bruno|carlos|ramon|leandro|rafael)|emeryville|pleasanton|milpitas|los (?:altos|gatos)|campbell|walnut creek|alameda|belmont|brisbane|daly city|millbrae|stanford|hayward|livermore|new york|nyc|\bny\b|brooklyn|manhattan|queens|long island city|jersey|remote|united states|\busa?\b|anywhere", re.I)
K = [x for x in K if OK.search(x["loc"]) or not x["loc"]]
RO = {k.split("?")[0].rstrip("/") for k in json.load(open("reviewed_out.json"))}; LS = {(g.key(x.get("company") or ""), g.norm(x.get("title") or "")) for x in json.load(open("rows.json"))}
N, C = [], collections.Counter()
for x in K:
    u = x["url"].split("?")[0].rstrip("/")
    if u in RO or u.replace("/application", "") in RO: C["reviewed"] += 1; continue
    if (g.key(x["company"]), g.norm(x["title"])) in LS: C["listed"] += 1; continue
    ok, why = g.allow(x["company"], x["title"], x["url"])
    # 2026-12-29: the site can list one employer's board under another company's name: the board's own name in the link is checked as well
    _t = re.search(r"greenhouse\.io/([\w-]+)/jobs|jobs\.(?:ashbyhq\.com|lever\.co)/([^/?#]+)", x["url"] or "")
    if ok and _t: ok, why = g.allow(_t.group(1) or _t.group(2), x["title"], x["url"])
    if not ok: C["gate: " + why.split("(")[0].strip()[:40]] += 1; continue
    N.append(dict(x, unlev=not NS["LEVEL"].search(x["title"])))
json.dump(N, open(H + f"ts_{tag}_new.json", "w"), indent=1)
BO = json.load(open("boards.json")); have = {(a, s.lower()) for a in ("ashby", "lever", "greenhouse") for s in BO[a]}; nb = collections.defaultdict(set)
for x in A.values():
    for a, rx in (("ashby", r"jobs\.ashbyhq\.com/([^/?#]+)"), ("lever", r"jobs\.lever\.co/([^/?#]+)"), ("greenhouse", r"(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_app\?for=)?([^/?#&]+)")):
        m = re.search(rx, x["url"])
        if m and (a, urllib.parse.unquote(m.group(1)).lower()) not in have: nb[a].add(urllib.parse.unquote(m.group(1)))
json.dump({a: sorted(v) for a, v in nb.items()}, open(H + f"ts_{tag}_boards.json", "w"))
print(f"topstartups {tag}: {n} pages, {len(A)} jobs, {len(W)} seen in {days} days, {len(K)} fit by title and place, {len(N)} new | {dict(C)} | boards not in boards.json { {a: len(v) for a, v in nb.items()} } | {time.time() - t0:.0f}s", flush=True)
