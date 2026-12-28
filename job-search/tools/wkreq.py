"""wkreq.py <tag> "<regex on Company | Title>" [chars]: text of Workable jobs saved by workable.py"""
import json, re, sys, time
W = json.load(open(f"/tmp/claude-0/s/909031606041/scratchpad/harvest/wk_{sys.argv[1]}_raw.json")); rx = re.compile(sys.argv[2], re.I); n = int(sys.argv[3]) if len(sys.argv) > 3 else 1500; seen = set()
for x in W:
    k = x["company"] + " | " + x["title"]
    if not rx.search(k) or k in seen: continue
    seen.add(k); jd = re.sub(r"\s+", " ", x.get("jd") or ""); i = re.search(r"(?i)\b(requirements|qualifications|what you.ll bring|who you are|about you|you have|must have|what we.re looking for)\b", jd); i = i.start() if i else 0
    print("==", k, "|", x.get("pay"), "|", x["locs"][:3], x.get("wp"), "|", time.strftime("%Y-%m-%d", time.gmtime(x["ts"])), "|", x["url"]); print("  ", jd[:n // 2]); print("   REQ", jd[i:i + n])
