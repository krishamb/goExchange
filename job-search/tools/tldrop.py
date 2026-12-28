"""tldrop.py <tag> [regex]: Teal rows with a workable place that the screen dropped, with the gate's answer (a check on the filter)."""
import json, re, sys, time; sys.path.insert(0, "/home/user/goExchange/job-search/pipeline"); import gates as g
H = "/tmp/claude-0/s/909031606041/scratchpad/harvest/"; t = sys.argv[1]; F = json.load(open(H + f"tl_{t}_fix.json")); K = {x["url"] for x in json.load(open(H + f"tls_{t}.json"))}
B = re.compile(r"\b(San Francisco|San Jose|Palo Alto|Mountain View|Sunnyvale|Santa Clara|Menlo Park|Redwood City|San Mateo|Oakland|Fremont|Cupertino|South San Francisco|Foster City|Burlingame|Pleasanton|San Ramon|Berkeley|Emeryville|Los Gatos|Campbell|Milpitas|San Bruno|Bay Area|New York|Brooklyn|Jersey City|Hoboken|NJ)\b"); rx = re.compile(sys.argv[2], re.I) if len(sys.argv) > 2 else None
print(len(F), "fixed,", len(K), "kept"); print({k: type(v).__name__ for k, v in F[0].items()})
n = 0
for x in sorted(F, key=lambda x: x.get("company", "").lower()):
    loc = str(x.get("location") or x.get("loc") or x.get("locs") or ""); rem = x.get("remote") or "remote" in loc.lower()
    if x["url"] in K or not (rem or B.search(loc)): continue
    if rx and not rx.search(x["company"] + " | " + x["title"]): continue
    ok, why = g.allow(x["company"], x["title"], x["url"]); n += 1
    print(f'{x["company"][:26]:26} | {x["title"][:74]:74} | {loc[:34]:34} | {str(x.get("pay") or "")[:22]} | {"" if ok else "GATE: " + why[:50]}')
print(n)
