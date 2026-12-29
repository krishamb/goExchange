"""softnew.py <harvest/<tag>_soft.json>... -> titles that harvest.py's NO list drops only for a soft word (security, implementation, finance, associate ...), once each.

Added 2026-12-28. Everything else about these roles passed the screen (place, date, pay, company limit), so they deserve a look by hand; harvest.py writes
them to <tag>_soft.json. What was printed before is remembered in harvest/soft_seen.json; roles already in rows.json / reviewed_out.json are skipped too.
--seed: remember without printing."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); os.chdir(os.path.dirname(os.path.abspath(__file__)))
import rows as R, gates as g
SC = os.environ.get("SC") or "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; P = SC + "/harvest/soft_seen.json"
seen = set(json.load(open(P))) if os.path.exists(P) else set(); seed = "--seed" in sys.argv; n = 0
rows = R.load(); known = {u for x in rows for u in (x.get("url"), x.get("apply_url")) if u} | set(json.load(open("reviewed_out.json")))
def k(x): return g.key(x.get("company") or "") + "|" + (x.get("title") or "").strip().lower()
known_ct = {k(x) for x in rows}
for f in [a for a in sys.argv[1:] if not a.startswith("--")]:
    if not os.path.exists(f): continue
    for x in json.load(open(f)):
        if isinstance(x, list): x = {"title": x[0], "url": x[1], "company": "", "posted": x[2] if len(x) > 2 else ""}   # teal.py's map titles
        if x.get("url") in seen or k(x) in seen or x.get("url") in known or k(x) in known_ct: continue
        seen |= {x.get("url"), k(x)}; n += 1
        if not seed: print("soft", time.strftime("%m-%d", time.gmtime(x["ts"])) if x.get("ts") else "-----", "|", x["company"][:24], "|", x["title"][:74], "|", "/".join(y for y in x.get("locs") or [] if y)[:32], "|", x.get("wp") or "", "|", str(x.get("pay") or "")[:26], "|", x.get("url"))
tmp = P + ".tmp"; json.dump(sorted(u for u in seen if u), open(tmp, "w")); os.replace(tmp, P); print(f"soft titles: {n} new{' (remembered, not shown)' if seed else ''}, {len(seen)} remembered")
