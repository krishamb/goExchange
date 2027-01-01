"""hn_boards.py [story_id] -> employer job boards from the latest HN "Ask HN: Who is hiring?" thread (added 2026-11-29).

Two requests to the public HN Algolia API: one finds the newest thread posted by the whoishiring account, one returns its
whole comment tree (hn.algolia.com/api/v1/items/<id>). Each top-level comment is one company's hiring post; its first
line is usually "Company | Role(s) | Location | REMOTE / ONSITE ...". Posts that mention remote work open to the US, or a
San Francisco Bay Area location, are kept. Their Ashby / Lever / Greenhouse links give board tokens directly; posts
without such a link get one guess per ATS from the company name (sequential, 1 s apart; a 404 means no board, any other
refusal stops the guessing; a guessed Greenhouse board must carry the company's name). Boards with at least one job are
added to boards.json / boards_added.json (gates.add_board), and the hourly harvest screens their postings by the
employer's own publish date. No rows are made here. Prints what it added; HN_DRY=1 adds nothing."""
import html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
DRY = bool(os.environ.get("HN_DRY"))
def get_json(u, timeout=60):
    return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=timeout).read())

sid = sys.argv[1] if len(sys.argv) > 1 else ""
if not sid:
    hits = get_json("https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=10").get("hits", [])
    sid = next(h["objectID"] for h in hits if (h.get("title") or "").startswith("Ask HN: Who is hiring?"))
time.sleep(1)
tree = get_json(f"https://hn.algolia.com/api/v1/items/{sid}", timeout=120)
print(f"thread {sid}: {tree.get('title')} | top-level posts {len(tree.get('children') or [])}")

BAY = re.compile(r"san francisco|\bsf\b|bay area|palo alto|mountain view|menlo park|san jose|oakland|berkeley(?!\s*heights)|redwood city|"
                 r"sunnyvale|santa clara|san mateo|south san francisco|cupertino|foster city|burlingame|emeryville|los altos|fremont|san carlos|san bruno|san ramon|redwood shores|pleasanton|"
                 r"belmont|millbrae|san bruno|milpitas", re.I)
REMOTE = re.compile(r"\bremote\b", re.I)
REMOTE_NON_US = re.compile(r"remote\s*\(?\s*(eu|europe|uk|emea|apac|india|latam|canada|germany|france|spain|poland|brazil|australia)\b[^)|]*(only)?", re.I)
US_OK = re.compile(r"\b(us|usa|u\.s\.|united states|north america|americas|anywhere|worldwide|global|us time ?zones?|est|pst|cet\s*-\s*pst)\b", re.I)
TOK = [(re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9%._-]+)"), "ashby"), (re.compile(r"jobs\.lever\.co/([A-Za-z0-9_.-]+)"), "lever"),
       (re.compile(r"(?:job-)?boards(?:-api)?\.greenhouse\.io/(?:embed/job_board\?for=|v1/boards/)?([A-Za-z0-9_-]+)"), "greenhouse")]
B = json.load(open(os.path.join(HERE, "boards.json")))
known = {a: {g.norm(urllib.parse.unquote(x)) for x in v} for a, v in B.items()}

def txt(x): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()
posts = []
for c in tree.get("children") or []:
    raw = html.unescape(c.get("text") or "")
    if not raw: continue
    head = txt(raw.split("<p>")[0])[:300]
    co = re.sub(r"\(.*?\)|https?://\S+|\[.*?\]", "", head.split("|")[0]).strip(" -:–—")[:60]
    body = txt(raw)
    bay, rem = bool(BAY.search(head) or BAY.search(body[:600])), bool(REMOTE.search(head) or REMOTE.search(body[:600]))
    if rem and REMOTE_NON_US.search(head + " " + body[:600]) and not US_OK.search(head) and not bay: rem = False
    if not (bay or rem) or not co: continue
    toks = sorted({(a, m.group(1)) for rx, a in TOK for m in rx.finditer(raw) if m.group(1).lower() not in ("embed", "v1", "jobs", "job_board")})
    posts.append({"company": co, "head": head, "toks": toks})
print(f"posts with a US-remote or Bay Area location: {len(posts)} ({sum(1 for p in posts if p['toks'])} with an Ashby / Lever / Greenhouse link)")

API = {"ashby": "https://api.ashbyhq.com/posting-api/job-board/{}", "lever": "https://api.lever.co/v0/postings/{}?mode=json&limit=5",
       "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}"}
STOP = False
try: BLK = json.load(open(os.path.join(HERE, "blocks.json")))   # 2026-12-01: hosts paused in blocks.json are not fetched; re-run after the pause ends
except Exception: BLK = {}
PAUSED = {a for a, h in (("ashby", "api.ashbyhq.com"), ("lever", "api.lever.co"), ("greenhouse", "boards-api.greenhouse.io"))
          if time.time() < float(BLK.get(h, {}).get("until", 0))}
if PAUSED: print(f"paused (blocks.json), not looked up this run: {sorted(PAUSED)}")
def check(a, slug, co=None):
    """True when the board exists with jobs (Greenhouse: exists and, for a guess, carries the company's name)."""
    global STOP
    if a in PAUSED: return False
    time.sleep(1)
    try: d = get_json(API[a].format(urllib.parse.quote(urllib.parse.unquote(slug))), 30)
    except urllib.error.HTTPError as e:
        if e.code != 404: STOP = True; print(f"  STOP: HTTP {e.code} from {a} ({slug}); no more lookups this run")
        return False
    except Exception: return False
    if a == "greenhouse":
        if co and not (g.norm(co) in g.norm(d.get("name")) or g.norm(d.get("name")) in g.norm(co)): return False
        return True
    jobs = d.get("jobs", []) if isinstance(d, dict) else d
    return bool(jobs)
added, seen = [], set()
for p in posts:
    if STOP: break
    co = p["company"]
    if g.key(co) in seen: continue
    seen.add(g.key(co))
    if p["toks"]:
        for a, s in p["toks"]:
            if STOP: break
            if g.norm(urllib.parse.unquote(s)) in known[a]: continue
            if check(a, s):
                known[a].add(g.norm(urllib.parse.unquote(s))); added.append((a, s, co))
                if not DRY: g.add_board(a, s)
        continue
    if any(g.norm(co) in known[a] or g.key(co) in known[a] for a in known): continue   # the company's board is already listed
    words = re.findall(r"[a-z0-9]+", co.lower())
    if not words or len("".join(words)) < 3: continue
    for a in ("ashby", "greenhouse", "lever"):
        if STOP: break
        hit = False
        for s in dict.fromkeys(("".join(words), "-".join(words))):
            if check(a, s, co if a == "greenhouse" else None):
                known[a].add(g.norm(s)); added.append((a, s, co)); hit = True
                if not DRY: g.add_board(a, s)
                break
        if hit: break
print(f"hn_boards: added {len(added)} boards{' (dry run)' if DRY else ''} | stopped {STOP}")
for a, s, co in added: print(f"  {a:10} {s:32} {co}")
