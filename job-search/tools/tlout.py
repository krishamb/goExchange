"""tlout.py <<< JSON [[regex on 'Company | Title', why], ...]: note roles read and left out in reviewed_out.json, from every saved Teal file."""
import glob, json, os, re, sys, time
SC = "/tmp/claude-0/s/909031606041/scratchpad"; P = "/home/user/goExchange/job-search/pipeline/reviewed_out.json"
D = []
for f in glob.glob(SC + "/harvest/tl_a1228*_raw.json"): D += json.load(open(f))
O = json.load(open(P)); n0 = len(O); now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
for rx, why in json.load(sys.stdin):
    m = [x for x in D if re.search(rx, x["company"] + " | " + x["title"], re.I)]
    if not m: print("none:", rx); continue
    if len(m) > 6: print("TOO WIDE:", rx, len(m)); continue
    for x in m:
        u = x.get("apply_url") or x["url"]
        if u and u not in O: O[u] = {"company": x["company"], "title": x["title"], "why": why, "at": now}
tmp = P + ".tmp"; json.dump(O, open(tmp, "w"), indent=1, ensure_ascii=True); os.replace(tmp, P); print("reviewed_out", n0, "->", len(O))
