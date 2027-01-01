"""wdjobs.py <tag> [max employers=600] [tenant,tenant]  -> Workday employers through the job map each one publishes for crawlers (added 2026-12-30).

A Workday career site names its own map in robots.txt ("Sitemap: https://<tenant>.<wdN>.myworkdayjobs.com/<site>/siteMap.xml"): one request returns every open posting, newest first; place, title and
requisition number are in the address, some employers add the day. That is the route the employers offer to automated readers; the search service behind the pages (/wday/cxs/…) is not read in bulk.
Per employer: robots.txt once in 30 days (a map that is not named there, or a closed site, is skipped), then the map. WDJ_GAP (75 s) between requests, one reader, honest agent name
(2026-12-30 15:33Z: refused after nine requests in eight minutes, so the allowance is about one a minute for everything that comes from here).
The first 429 / 503 anywhere, or two 401 / 403 in a row, pauses myworkdayjobs.com for an hour in blocks.json and ends the run; the same command continues later.
A posting is NEW when the map's own day is inside the window, or its number was not in the last map of this employer; on the first read of an employer without days: the top of its list ("maybe").
Not read: employers the rules refuse (never-apply, interviewing, two applications). Results: harvest/wdj_<tag>.json, state harvest/wdj_state.json. Settle each hit with one read of its posting (private tool wdposting.py)."""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ.setdefault("GATES_NO_CAP", "1"); import gates as g, rows as R, never_hosts as NH
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUTD = SC + "/harvest"; HOST = "myworkdayjobs.com"; BLK = os.path.join(HERE, "blocks.json")
tag = sys.argv[1]; MAX = int(sys.argv[2]) if len(sys.argv) > 2 else 600; ONLY = {x.strip().lower() for x in sys.argv[3].split(",")} if len(sys.argv) > 3 else set()
GAP = float(os.environ.get("WDJ_GAP") or 75); CUTD = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - 7 * 86400)); UA = {"User-Agent": "Mozilla/5.0 (compatible; Claude-User/1.0; +https://support.anthropic.com)", "Accept": "application/xml,text/xml,text/plain,*/*"}
left = lambda: float((json.load(open(BLK)).get(HOST) or {}).get("until") or 0) - time.time()
if left() > 0: print(f"paused: {HOST} for another {left() / 60:.0f} min"); sys.exit(0)
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS", "JUNIOR", "JUNIOR_LV", "AI_TITLE"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
wm = open(os.path.join(HERE, "wdmap.py")).read(); [exec(re.search(rf"^{nm} = re\.compile\(.*?\)(?=\s*(?:#|$))", wm, re.M).group(0), ns) for nm in ("OKPL", "ELSE")]
class Stop(Exception): pass
SP, OP = OUTD + "/wdj_state.json", f"{OUTD}/wdj_{tag}.json"; L = lambda p, d: json.load(open(p)) if os.path.exists(p) else d
S, HIT = L(SP, {}), L(OP, []); have = {x["url"] for x in HIT}; bad = [0]; last = [0.0]
def save():
    for o, p in ((S, SP), (HIT, OP)): json.dump(o, open(p + ".tmp", "w")); os.replace(p + ".tmp", p)
def said_by(e):   # what the host itself says about its limit (Retry-After, rate-limit headers, first words of the page), IP addresses masked
    d = {k.lower(): str(w)[:100] for k, w in (e.headers or {}).items() if re.search(r"retry|rate-?limit|^server$|^via$|^x-cache|^cf-|^x-wd", k, re.I)}
    try: d["page"] = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b|\b[0-9a-f]{1,4}(?::[0-9a-f]{0,4}){3,7}\b", "<ip>", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", e.read(3000).decode("utf8", "replace"))).strip()[:200])
    except Exception: pass
    return d
def pause(code, u, said=None):
    ra = str((said or {}).get("retry-after") or ""); w = max(3600, min(172800, int(ra)) if ra.isdigit() else 0)
    d = json.load(open(BLK)); d[HOST] = {"until": time.time() + w, "code": str(code), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "host": urllib.parse.urlsplit(u).netloc, "note": f"wdjobs.py, job maps {GAP} s apart", "said": said or {}}
    json.dump(d, open(BLK + ".tmp", "w"), indent=1); os.replace(BLK + ".tmp", BLK); print("  it says:", json.dumps(said or {})[:500], flush=True); raise Stop(f"refused {code} by {urllib.parse.urlsplit(u).netloc}")
class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a): return None   # a closed or moved site forwards to a community page: not followed
OPN = urllib.request.build_opener(NoRedir)
def get(u):
    if NH.swept(u): return 0, ""
    if left() > 0: raise Stop("paused by another tool")
    time.sleep(max(0.0, last[0] + GAP - time.time()))
    try:
        with OPN.open(urllib.request.Request(u, headers=UA), timeout=45) as r: b = r.read(30_000_000).decode("utf-8", "replace"); bad[0] = 0; return 200, b
    except urllib.error.HTTPError as e:
        if e.code in (429, 503): pause(e.code, u, said_by(e))
        if e.code in (401, 403, 406):
            bad[0] += 1
            if bad[0] >= 2: pause(e.code, u, said_by(e))
        return e.code, ""
    except Exception as e: return -1, str(e)[:80]
    finally: last[0] = time.time()
def closed(rob, site):
    """-> why this site may not be read, by the employer's robots.txt ("" = its map is named there and nobody closes it to us)"""
    if not re.search(rf"(?im)^\s*sitemap:\s*\S+/{re.escape(site)}/sitemap\.xml", rob): return "map not named in robots.txt"
    who, rules = [], {}
    for l in rob.splitlines():
        m = re.match(r"\s*(user-agent|allow|disallow)\s*:\s*(.*?)\s*(?:#.*)?$", l, re.I)
        if not m: continue
        k, v = m[1].lower(), m[2]
        if k == "user-agent": who = who + [v.lower()] if who and not rules.get(tuple(who)) and who[-1:] and prev == "user-agent" else [v.lower()]
        else: rules.setdefault(tuple(who), []).append((k, v))
        prev = k
    mine = [r for w, r in rules.items() if any(re.search(r"claude|anthropic", x) for x in w)] or [r for w, r in rules.items() if "*" in w]
    path = f"/{site}/siteMap.xml"; best = ("allow", "")
    for r in mine:
        for k, v in r:
            if v and path.lower().startswith(v.rstrip("*").lower()) and len(v) > len(best[1]): best = (k, v)
    return "closed by robots.txt" if best[0] == "disallow" else ""
RANK = OUTD + "/wdj_rank.json"   # private tool wdrank.py: career sites seen in my postings, with the number of fitting titles there; without it the plain employer list
Z = json.load(open(RANK)) if os.path.exists(RANK) else [{"host": urllib.parse.urlsplit(t["url"]).netloc, "site": t["site"], "tenant": t["tenant"], "company": t.get("company") or t["tenant"], "fits": 0} for t in json.load(open(os.path.join(HERE, "wd_tenants.json"))) if not t.get("skip")]
T, seen_t = [], set()
for t in Z:
    co = t["company"]; k = t["tenant"] + "/" + t["site"]
    if k in seen_t or (ONLY and t["tenant"].lower() not in ONLY) or re.search(r"talentmanagementsolution", t["host"]): continue
    seen_t.add(k)
    if not g.allow(co, "")[0] or max(g.prior(co)["count"], g.prior(t["tenant"])["count"]) >= g.LIMIT_PER_COMPANY: continue
    T.append((t, co, k))
T.sort(key=lambda z: (S.get(z[2], {}).get("at", 0) // 43200, -z[0].get("fits", 0)))   # longest unread first (in steps of half a day), then where most roles fitted before
print(f"wdjobs {tag}: {len(T)} employers open, {sum(1 for z in T if S.get(z[2], {}).get('at'))} read before, {GAP:g} s between requests", flush=True)
st = {"employers": 0, "no map": 0, "postings": 0, "new": 0, "hits": 0}; stop = "done"
try:
    for t, co, k in T[:MAX]:
        s = S.setdefault(k, {}); host = t["host"]
        if s.get("at", 0) > time.time() - 12 * 3600: continue
        if time.time() - s.get("rob", 0) > 30 * 86400:
            c, b = get(f"https://{host}/robots.txt"); s["rob"] = time.time(); s["why"] = closed(b, t["site"]) if c == 200 else f"robots.txt {c}"
        if s.get("why"): st["no map"] += 1; s["at"] = time.time(); continue
        c, b = get(f"https://{host}/{t['site']}/siteMap.xml"); s["at"] = time.time(); st["employers"] += 1
        U = re.findall(r"<loc>\s*([^<\s]+/job/[^<\s]+)\s*</loc>\s*(?:<lastmod>\s*([^<\s]*))?", b) if c == 200 else []
        if not U: st["no map"] += 1; s["n"] = 0; continue
        old = set(s.get("ids") or []); ids, dup = [], set(); st["postings"] += len(U); first = not old; top = max(4, len(U) * 6 // 100)   # newest first; about 6 % of an employer's open postings are at most a week old (checked: number 4 of 51 was 15 days old)
        for i, (u, d) in enumerate(U):
            p = urllib.parse.unquote(u.split("/job/", 1)[1]).split("/"); rid = p[-1].rsplit("_", 1)[-1]; rid0 = re.sub(r"-\d{1,2}$", "", rid); ids.append(rid0); place = p[0] if len(p) > 1 else ""
            ti = re.sub(r"\s+", " ", re.sub(r"_[^_]*$", "", p[-1]).replace("---", " - ").replace("--", ", ").replace("-", " ")).strip(" ,")
            if d: new = d[:10] >= CUTD and (first or rid0 not in old); how = "map says " + d[:10]
            else: new = rid0 not in old if not first else i < top; how = "not in the last map" if not first else f"maybe, number {i + 1} of {len(U)}"
            if not new: continue
            st["new"] += 1
            if not ns["ENG"].search(ti) or ns["NO"].search(ti) or ns["JUNIOR"].search(ti) or ns["JUNIOR_LV"].search(ti) or not (ns["LEVEL"].search(ti) or ns["AI_TITLE"].search(ti)): continue
            pl = place.replace("-", " ")
            if place and (ns["NONUS"].search(pl) or (ns["ELSE"].search(place) and not re.search(r"(?i)remote|virtual|locations|work-?(?:at|from)-?home|home-based|tele-?(?:commut|work)|nationwide|-CA-|-NY-|-NJ-", "-" + place + "-"))): continue
            if place and not ns["OKPL"].search(place): continue
            if rid0 in dup or u in have or not g.allow(co, ti)[0]: continue
            dup.add(rid0); have.add(u); st["hits"] += 1; HIT.append({"company": co, "title": ti, "place": pl, "url": u, "how": how, "at": round(time.time())}); print(f"  + {how} | {co[:28]} | {ti[:80]} | {pl[:40]} | {u}", flush=True)
        s["ids"] = sorted(set(ids)); s["n"] = len(U)
        save()   # after every employer: a stopped run loses nothing
        if st["employers"] % 10 == 0: print(f"  ... {st}", flush=True)
except Stop as e: stop = str(e)
save(); print(f"wdjobs {tag}: {stop} | {st} | not read yet {sum(1 for z in T if not S.get(z[2], {}).get('at'))}")
