#!/bin/bash
# sites_screen.sh <raw tag> <out tag>: corrects SuccessFactors dates in sites_<raw tag>_raw.json, screens offline, then prints kept rows that were never listed or reviewed
SC=/tmp/claude-0/s/909031606041/scratchpad; cd /home/user/goExchange/job-search/pipeline
python3 - "$1" "$2" <<'PY'
import json, re, sys, time; sys.path.insert(0, "."); import sfdate
H = "/tmp/claude-0/s/909031606041/scratchpad/harvest/"; R = json.load(open(H + f"sites_{sys.argv[1]}_raw.json")); S = json.load(open(H + "sites_seen.json"))
W = re.compile(r"(?i)(?:posted (?:date|on)|date posted|posting date|opening date)\s*:?\s*(\d{4}-\d\d-\d\d|[A-Z][a-z]+ \d{1,2},? \d{4}|\d{1,2}/\d{1,2}/\d{4}|\d{1,2}-[A-Z][a-z]{2}-\d{4})")
def when(t):
    for f in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y", "%m/%d/%Y", "%d-%b-%Y"):
        try: return time.mktime(time.strptime(t, f)) - time.timezone
        except ValueError: pass
    return None
a = b = 0
for x in R:
    m = W.search(x["jd"]); t = when(m.group(1)) if m else None; g = sfdate.age(x["url"]); g = g if g and g + 1.5 * 86400 < x["ts"] else None; h = sfdate.gh_age(x["url"]); g = min(q for q in (g or 9e9, h if h and h + 10 * 86400 < x["ts"] else 9e9)); g = g if g < 9e9 else None; v = min(q for q in (x["ts"], t or 9e9, g or 9e9))
    if v < x["ts"]: a += 1; x["ts"] = v; S[x["url"]] = v
C = time.time() - 7.6 * 86400; RD = sfdate.redated([x["url"] for x in R if x["ts"] >= C], S)
for x in R:
    if x["url"] in RD: x["ts"] = RD[x["url"]]; b += 1
KN = sfdate.known(); q = 0
for x in R:
    d = sfdate.seen_before(x, KN)
    if d and d < time.strftime("%Y-%m-%d", time.gmtime(x["ts"])): x["ts"] = time.mktime(time.strptime(d, "%Y-%m-%d")) - time.timezone + 43200; q += 1
p = 0
for x in R:
    if not any(x.get("locs") or []): x["locs"] = sfdate.place(x["url"], x["title"]); p += bool(x["locs"])
json.dump(R, open(H + f"{sys.argv[2]}_in.json", "w")); print(len(R), "postings |", a, "dates corrected by text or shared job number |", b, "re-posted old requisitions |", p, "places read from the address |", q, "numbers already known with an earlier day")
PY
HARVEST_UNLEVELED=1 HARVEST_UNLEV_BAY=180000 HARVEST_ALL=1 HARVEST_FROM=$SC/harvest/$2_in.json GATES_NO_CAP=1 timeout 1500 python3 harvest.py $2 7 all 2>/dev/null | grep -E "^harvest" | cut -c1-600
GATES_NO_CAP=1 python3 $SC/tools/newkept.py $SC/harvest/$2.json 2>&1 | cut -c1-240
