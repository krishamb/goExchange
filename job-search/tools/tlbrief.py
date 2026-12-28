"""tlbrief.py <kept.json> [skip regex]: one short block per new kept Teal role (place, pay, years, leadership and domain hints), for quick reading."""
import json, re, subprocess, sys, os
P = "/home/user/goExchange/job-search/pipeline"; sys.path.insert(0, P); os.chdir(P); os.environ["GATES_NO_CAP"] = "1"; import gates as g, rows as R
K = json.load(open(sys.argv[1])); SK = re.compile(sys.argv[2], re.I) if len(sys.argv) > 2 else None; seenf = "/tmp/claude-0/s/909031606041/scratchpad/harvest/tl_seen.json"; S = set(json.load(open(seenf))) if os.path.exists(seenf) else set()
known = {(g.key(x["company"]), re.sub(r"\W+", " ", x["title"].lower()).strip()) for x in R.load()}
for x in sorted(K, key=lambda x: R.rank(x["title"])):
    k = g.key(x.get("company") or x.get("board") or "") + "|" + re.sub(r"\W+", " ", x["title"].lower()).strip()
    if k in S or tuple(k.split("|", 1)) in known or (SK and SK.search(x["title"] + " " + (x.get("company") or ""))): continue
    S.add(k); t = (x.get("jd") or "").replace("\\n", " "); i = t.find("Requirements ")
    print(f"## {x.get('company') or x.get('board')} | {x['title']} | {'; '.join(x.get('locs') or [])[:70]} | {x.get('wp')} | {x.get('pay')} | {x['ats']} | {(x.get('url') or '')[:120]}")
    print("   ", t[19:230].strip()); print("    REQ:", t[i + 13:i + 230].strip() if i > 0 else "-"); m = [t[max(0, q.start() - 40):q.end() + 80] for q in re.finditer(r"\b(hybrid|on-?site|in[- ]office|days (?:a|per) week|remote)\b", t, re.I)][:1]; print("    PLACE:", (" … ".join(m) or "NOT STATED in the text: check the employer page")[:170])
json.dump(sorted(S), open(seenf, "w"))
