"""repost.py [days of saved sweeps=4]: roles that sit on our lists, were never sent, and are posted anew this week under another link (added 2026-12-30).

A sweep hides them as "already queued / listed", although the new posting is inside the 7-day window and may sit on a system the bots can use (an employer had moved its
openings from Gem to a new Greenhouse board; nothing showed the role again). The saved raw postings of the last days are matched by company + similar title (gates.same_role, since
2027-01-02; before that only equal titles) with never-sent rows and with titles applied to before (companies still under the limit: another number can be another team),
then screened with harvest.py's rules, but without the "already listed" gate. Prints KEPT / soft lines with the row id; look at each: many are the same posting with a new
date (check the employer's own number and first date), or already on the current list."""
import collections, glob, json, os, re, runpy, sys, time
os.chdir(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, "."); os.environ.update(GATES_NO_CAP="1", HARVEST_ALL="1", HARVEST_UNLEVELED="1", HARVEST_UNLEV_BAY="180000"); import gates as g, rows as R
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; DAYS = float(sys.argv[1]) if len(sys.argv) > 1 else 4; CUT = ((time.time() - 8 * 3600 - 7 * 86400) // 86400) * 86400
norm = lambda t: re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip(); num = lambda u: re.sub(r"/(?:application|apply)(?:&.*)?$", "", re.sub(r"[?#].*$", "", u or "").rstrip("/").lower()); rows = R.load(); idx = collections.defaultdict(list)
for x in rows:
    if x.get("title"): idx[g.key(x.get("company") or "")].append(x)   # 2027-01-02: every row of the company; similar titles count too (the gate in gates.allow() hides those as well)
have = {num(u) for x in rows for u in (x.get("url"), x.get("apply_url")) if u}; rv = {num(u) for u in json.load(open("reviewed_out.json"))}; seen = set(); pick = {}; kc = {}; pc = {}
AGG = re.compile(r"jobgether|himalayas|remotefirst|fastaijobs|tangerine|kariaa|web3\.career|teal|builtin|linkedin|indeed|themuse|dice\.com|remoterocketship|adzuna|jobicy|weworkremotely|workingnomads|getro|topstartups|aijobs|datahub|productjobs|dailyremote|remoshift|4dayweek|startup\.jobs|ziprecruiter|sixfigurework|destava|newopenjob|resumebooster|rezifi|topheads|remoteexecutivejobs|wallstreetcareers|startupjobs\.nyc|ladders|findweb3")   # re-dated lists: no new number there
for f in sorted(glob.glob(SC + "*raw*.json"), key=os.path.getmtime, reverse=True):
    if time.time() - os.path.getmtime(f) > DAYS * 86400: continue
    try: d = json.load(open(f))
    except Exception: continue
    for x in d if isinstance(d, list) else []:
        if not isinstance(x, dict) or not x.get("url") or x["url"] in seen: continue
        seen.add(x["url"])
        if not x.get("ts") or x["ts"] < CUT or AGG.search(x["url"]) or num(x["url"]) in have or num(x["url"]) in rv: continue
        co = x.get("company") or ""; k = kc.setdefault(co, g.key(co)); p = pc.get(co) or pc.setdefault(co, g.prior(co))
        if p["count"] >= g.LIMIT_PER_COMPANY: continue
        m = [y for y in idx.get(k, []) if g.same_role(x.get("title"), y["title"])]; ap = [r for r in p["roles"] if g.same_role(x.get("title"), r)]
        if ap and str(p["last"] or "")[:10] >= time.strftime("%Y-%m-%d", time.gmtime(x["ts"] - 8 * 3600)): continue   # applied to since this posting came out: it is the one applied to
        if m or ap: pick[x["url"]] = (x, m[0] if m else {"id": "-", "route": "", "note": ""}, ap)   # ap: the same title was applied to before; another number can be another team
raw = [{k: v.get(k) for k in ("ats", "board", "company", "title", "url", "ts", "locs", "remote", "wp", "emp", "pay", "jd")} for v, *_ in pick.values()]; json.dump(raw, open(SC + "repost_raw.json", "w")); print("re-posted, never sent:", len(raw))
os.environ["HARVEST_FROM"] = SC + "repost_raw.json"; g.queued = lambda *a, **k: []; _allow = g.allow
def _allow2(company, title, url="", extra=(), strict=False):
    ok, why = _allow(company, title, url, extra=extra, strict=strict)
    return (True, "ok (same title applied to before)") if not ok and str(why).startswith("same role already applied") else (ok, why)
g.allow = _allow2; sys.argv = ["harvest.py", "repost", "7", "all"]
try: runpy.run_path("harvest.py", run_name="__main__")
except SystemExit: pass
for fn, lab in (("repost.json", "KEPT"), ("repost_soft.json", "soft")):
    d = json.load(open(SC + fn)) if os.path.exists(SC + fn) else []
    for x in d if isinstance(d, list) else d.get("rows") or []:
        r = pick[x["url"]][1]; cur = (R.posted(r)[0] or "") >= time.strftime("%Y-%m-%d", time.gmtime(CUT)) and not r.get("dropped")
        if cur and not os.environ.get("REPOST_ALL"): continue
        print(lab, "|", x["company"][:24], "|", x["title"][:70], "|", (x.get("posted_iso") or x.get("posted") or time.strftime("%Y-%m-%d", time.gmtime(x["ts"])) if x.get("ts") else x.get("posted") or "")[:10], "|", x["url"], "| row", r["id"], r.get("route"), R.posted(r)[0], "|", str(r.get("dropped") or "")[:110], "| prior", g.prior(x["company"])["count"])
