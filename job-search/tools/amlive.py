"""amlive.py [since=YYYY-MM-DD] -> is every open Apply Myself role still open? One GET per role (4 at a time, one per host at a time);
hosts we may not read or that are paused are skipped and named. Prints only the roles that look closed or odd."""
import sys, re, json, time, html, threading, urllib.request, urllib.error, concurrent.futures as cf
sys.path.insert(0, "."); import rows as R
from urllib.parse import urlsplit
SKIP = re.compile(r"rippling\.com|myworkdayjobs|linkedin\.com|metacareers|indeed|glassdoor|dayforcehcm|ibm\.|recruitingbypaycor|ultipro|builtin|eightfold|tailoredbrands")
SINCE = sys.argv[1] if len(sys.argv) > 1 else "2026-12-21"; B = json.load(open("blocks.json")); now = time.time(); L = []; skipped = []
for x in R.load():
    if x.get("route") != "apply_myself" or x.get("dropped") or R.applied(x): continue
    d = R.posted(x)[0]
    if not d or d < SINCE: continue
    u = x["url"]; h = urlsplit(u).netloc
    if SKIP.search(h) or any(k in h and float((v if isinstance(v, dict) else {}).get("until", 0) or 0) > now for k, v in B.items()): skipped.append((x["company"], h)); continue
    L.append((x, u, h))
LK = {h: threading.Lock() for _, _, h in L}; UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36"}
DATES = {}
def one(a):
    x, u, h = a
    with LK[h]:
        time.sleep(1.5)
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r: b = r.read(3000000).decode("utf-8", "replace"); final = r.geturl(); code = r.status
        except urllib.error.HTTPError as e: return x, u, f"HTTP {e.code}", "", ""
        except Exception as e: return x, u, type(e).__name__, "", ""
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<(script|style|noscript).*?</\1>|<[^>]+>", " ", b)))
    bad = re.search(r"(?i)no longer (?:available|accepting|open|active)|job (?:has )?expired|position (?:has been|is) (?:filled|closed)|has been filled|job (?:is )?(?:not found|closed|unavailable)|this job (?:posting )?(?:is|has) (?:closed|been removed)|page (?:not found|you(?: are|'re) looking for)", t)
    q = lambda k: sorted({m[:10] for m in re.findall(rf'(?:"{k}"\s*:\s*"|itemprop="{k}"[^>]*content=")(20\d\d-\d\d-\d\d)', b)})
    rel = sorted({m.group(0) for m in re.finditer(r"(?i)\bposted\s*:?\s*(?:on\s*)?(?:today|yesterday|\d+\+?\s*(?:hour|day|week|month)s?\s+ago)", t)})
    DATES[x["id"]] = (q("datePosted"), q("postedDate"), q("dateCreated"), rel)
    key = [w for w in re.findall(r"[a-z]{4,}", x["title"].lower())][:4]; hit = sum(w in b.lower() for w in key)
    return x, u, str(code), (bad.group(0) if bad else ""), ("" if hit >= max(1, len(key) - 1) else f"title words {hit}/{len(key)}") + (" moved to " + final[:90] if urlsplit(final).path.rstrip("/") != urlsplit(u).path.rstrip("/") else "")
with cf.ThreadPoolExecutor(10) as ex: res = list(ex.map(one, L))
for x, u, c, bad, odd in res:
    if c != "200" or bad or odd: print(x["id"], "|", x["company"][:26], "|", x["title"][:46], "|", c, "|", bad, "|", odd, "|", u[:110])
print(len(L), "read;", len(skipped), "not read:", "; ".join(f"{c[:18]} ({h[:28]})" for c, h in skipped))

import sfdate
print("--- dates: row | page datePosted | postedDate | created | relative | number says")
for x, u, c, bad, odd in res:
    d = DATES.get(x["id"], ([], [], [], [])); a = sfdate.age(u)
    print(R.posted(x)[0], "|", x["company"][:22], "|", x["title"][:34], "|", *d, "|", time.strftime("%m-%d", time.gmtime(a)) if a else "", "|", urlsplit(u).netloc[:30])
