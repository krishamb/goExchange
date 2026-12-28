"""tlreq.py <tag> "<regex>" [chars]: responsibilities / requirements part of matching Teal rows, short."""
import json, re, sys, time
D = json.load(open(f"/tmp/claude-0/s/909031606041/scratchpad/harvest/tl_{sys.argv[1]}_raw.json")); rx = re.compile(sys.argv[2], re.I); n = int(sys.argv[3]) if len(sys.argv) > 3 else 900; seen = set()
for x in D:
    if not rx.search(x["company"] + " | " + x["title"]) or (x["company"], x["title"]) in seen: continue
    seen.add((x["company"], x["title"])); t = x["jd"].replace("\\n", " "); i = t.find("Requirements ")
    print("==", x["company"], "|", x["title"], "|", "; ".join(x["locs"])[:60], "|", x["pay"], "|", time.strftime("%Y-%m-%d", time.gmtime(x["ts"])), "|", x["url"][:210]); print("  ABOUT", t[19:19 + n]); print("  REQ", t[i:i + n] if i > 0 else "-")
