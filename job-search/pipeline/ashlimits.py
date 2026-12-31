"""ashlimits.py <file with Ashby posting urls | queue.json> <out.json> [gap=1.5]: each employer's own note on how often one person may apply.
Ashby puts it into the posting page as applicationLimitCalloutHtml. One page per employer (the limit is the employer's, not the role's); jobs.ashbyhq.com's robots.txt leaves posting pages open.
Stops at the first refusal. Out: {board: {"limit": text or "", "n": max applications or None, "days": span or None, "url", "at"}}."""
import html, json, os, re, sys, time, urllib.request, urllib.error
src, out = sys.argv[1], sys.argv[2]; GAP = float(sys.argv[3]) if len(sys.argv) > 3 else 1.5
t = open(src).read(); U = list(dict.fromkeys(re.findall(r"https://jobs\.ashbyhq\.com/[^/\s\"'<>]+/[0-9a-f]{8}-[0-9a-f-]{27}", t)))
O = json.load(open(out)) if os.path.exists(out) else {}
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36"}
W = {"once": 1, "one": 1, "two": 2, "twice": 2, "three": 3, "four": 4, "five": 5}
def num(x):
    m = re.search(r"(?i)(?:more than|up to|maximum of|at most|limit(?:ed)?(?: of| to)?|applications? to)\s+(\d+|once|one|two|twice|three|four|five)\b", x); n = (int(m.group(1)) if m.group(1).isdigit() else W[m.group(1).lower()]) if m else None
    d = re.search(r"(?i)\b(\d+|one|two|three|four|five|six|twelve)[ -]*(day|week|month|year)", x); k = {"day": 1, "week": 7, "month": 30, "year": 365}
    return n, ((int(d.group(1)) if d.group(1).isdigit() else {**W, "six": 6, "twelve": 12}[d.group(1).lower()]) * k[d.group(2).lower()] if d else None)
for v in O.values():
    if v.get("limit"): v["n"], v["days"] = num(v["limit"])   # texts read earlier: read the numbers again
seen = set(O); n = 0
for u in U:
    b = u.split("/")[3].lower()
    if b in seen: continue
    seen.add(b)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r: p = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503): print("refused", e.code, u); break
        O[b] = {"limit": None, "err": e.code, "url": u}; time.sleep(GAP); continue
    except Exception as e: print("error", type(e).__name__, u); time.sleep(GAP); continue
    m = re.search(r'"applicationLimitCalloutHtml":(null|"(?:[^"\\]|\\.)*")', p); x = json.loads(m.group(1)) if m else None
    x = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip(); a, d = num(x) if x else (None, None)
    O[b] = {"limit": x, "n": a, "days": d, "url": u, "at": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()), "field": bool(m)}; n += 1
    json.dump(O, open(out + ".tmp", "w"), indent=0); os.replace(out + ".tmp", out); time.sleep(GAP)
json.dump(O, open(out + ".tmp", "w"), indent=0); os.replace(out + ".tmp", out)
L = {b: v for b, v in O.items() if v.get("limit")}
print(f"read {n} now, {len(O)} employers in all, {len(L)} with a limit")
if os.environ.get("SHOW"):
    for b, v in L.items(): print("  ", b, "|", v["n"], "per", v["days"], "days |", v["limit"][:150])
