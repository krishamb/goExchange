"""mcpjobs.py <dice|zip> <tag> [days=7] ["phrase|phrase"] -> job search through the official interfaces that job sites publish for AI assistants (added 2026-12-31).

  dice  https://mcp.dice.com/mcp             "Job Search MCP Server", published by Dice for Claude, ChatGPT, Gemini and other clients (dice.com/mcp-server), no sign-in. The website itself stays closed to
                                             scripts (its terms); this interface is the way Dice offers instead. Its own rules, kept here: search only (never apply through it), no bulk calls of
                                             get_job_details, say that the results came from an AI-powered search and that details should be checked with the employer.
  zip   https://api.ziprecruiter.com/mcp     "ZipRecruiter Job Search MCP" for ChatGPT, Claude "or other MCP clients" (api.ziprecruiter.com/mcp/docs), no sign-in; five results a call.
Queries: one per phrase and place (remote, San Francisco 50 miles, New York 25 miles), full-time, direct employers, newest first, MCP_GAP s apart (2.0). The first 401 / 403 / 406 / 429 / 503 pauses the host 1 h.
harvest.py screens the rows offline. The day shown is the day on that site: find the employer's own posting and settle its first day before a role is listed or applied to.
Output: <scratchpad>/harvest/mj_<site>_<tag>_raw.json, mj_<site>_<tag>.json (kept rows)."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); OUTD = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; BLK = os.path.join(HERE, "blocks.json")
URL = {"dice": "https://mcp.dice.com/mcp", "zip": "https://api.ziprecruiter.com/mcp"}
site, tag = sys.argv[1], sys.argv[2]; DAYS = float(sys.argv[3]) if len(sys.argv) > 3 else 7; GAP = float(os.environ.get("MCP_GAP") or 2.0); HOST = URL[site].split("/")[2]
LEAD = ["director of engineering", "vp of engineering", "vice president engineering", "head of engineering", "chief technology officer", "chief information officer", "chief architect", "senior director engineering", "senior director software",
        "director software engineering", "director of technology", "director data engineering", "director data platform", "director of AI", "head of AI", "director machine learning", "director architecture", "director platform engineering",
        "director product management", "vp product", "vice president technology", "engineering manager", "senior engineering manager", "software engineering manager", "senior manager software engineering", "director digital assets", "forward deployed engineering"]
IC = ["principal software engineer", "staff software engineer", "distinguished engineer", "principal engineer", "principal architect", "enterprise architect", "AI architect", "solutions architect", "data architect", "software architect", "cloud architect",
      "lead software engineer", "technical lead", "senior software engineer", "senior backend engineer", "AI engineer", "principal data engineer", "senior data engineer", "machine learning engineer", "forward deployed engineer", "member of technical staff",
      "generative AI", "agentic AI", "blockchain", "digital assets", "payments", "low latency C++", "Rust engineer", "Golang", "principal product manager", "senior product manager AI", "platform engineer"]
ZIC = ["principal software engineer", "staff software engineer", "distinguished engineer", "principal engineer", "principal architect", "enterprise architect", "AI architect", "solutions architect", "software architect", "technical lead", "AI engineer",
       "forward deployed engineer", "member of technical staff", "founding engineer", "blockchain engineer", "digital assets", "C++ software engineer", "staff engineer", "senior software engineer", "lead software engineer", "principal product manager", "machine learning engineer"]
Q = sys.argv[4].split("|") if len(sys.argv) > 4 else (LEAD + IC if site == "dice" else LEAD + ZIC)
PLACES = [("remote", None, None), ("bay", "San Francisco, CA", 50), ("ny", "New York, NY", 25)]
class Stop(Exception): pass
class Client:
    def __init__(s, url): s.url, s.sid, s.n = url, None, 0; s.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "personal-job-search", "version": "1.0"}}); s.post({"jsonrpc": "2.0", "method": "notifications/initialized"})
    def post(s, body):
        for w in (15, 45, 120, 0):   # a passing gateway error or a dropped connection: wait and try again, at most three times; refusals (Stop) are never repeated
            try: return s.post1(body)
            except urllib.error.HTTPError as e:
                if e.code not in (500, 502, 504) or not w: raise
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if not w: raise
            time.sleep(w)
    def post1(s, body):
        h = {"User-Agent": "Claude-User (personal job search)", "Content-Type": "application/json", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18", **({"Mcp-Session-Id": s.sid} if s.sid else {})}
        try:
            with urllib.request.urlopen(urllib.request.Request(s.url, data=json.dumps(body).encode(), headers=h), timeout=90) as r: s.sid = r.headers.get("Mcp-Session-Id") or s.sid; return r.read().decode("utf-8", "replace"), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 406, 429, 503):
                b = json.load(open(BLK)); b[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "mcpjobs.py"}; json.dump(b, open(BLK + ".mj", "w"), indent=1); os.replace(BLK + ".mj", BLK); raise Stop(f"refused {e.code}")
            raise
    def call(s, m, p=None):
        s.n += 1; t, ct = s.post({"jsonrpc": "2.0", "id": s.n, "method": m, "params": p or {}}); d = {}
        for l in ([l[5:] for l in t.splitlines() if l.startswith("data:")] if "event-stream" in ct else [t]):
            d = json.loads(l)
            if d.get("id") == s.n: break
        if "error" in d: raise RuntimeError(str(d["error"])[:300])
        return d.get("result") or {}
    def tool(s, name, args):
        r = s.call("tools/call", {"name": name, "arguments": {k: v for k, v in args.items() if v is not None}}); x = r.get("structuredContent")
        if x is None: x = next((json.loads(c["text"]) for c in r.get("content") or [] if c.get("type") == "text" and c["text"].lstrip()[:1] in "{["), {})
        return x.get("result", x) if isinstance(x, dict) else x
def ts(s):
    try: return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError: return 0
txt = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))).strip()
def pay(s): n = [int(float(x.replace(",", ""))) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", s or "")]; n = [x for x in n if x >= 30000]; return " - ".join(f"${x:,}" for x in n[:2]) if n and "hour" not in (s or "") else (s or "")
RP, DP = OUTD + f"mj_{site}_{tag}_raw.json", OUTD + f"mj_{site}_{tag}_done.json"   # saved after every phrase: the same command continues where it stopped
def keep(out, done): [(json.dump(o, open(f + ".tmp", "w")), os.replace(f + ".tmp", f)) for o, f in ((list(out.values()), RP), (sorted(done), DP))]
def state(): return ({x["url"]: x for x in json.load(open(RP))} if os.path.exists(RP) else {}), (set(json.load(open(DP))) if os.path.exists(DP) else set())
def dice(c):
    win = "ONE" if DAYS <= 1 else "THREE" if DAYS <= 3 else "SEVEN"; out, done = state(); asked = 0
    for q in Q:
        if q in done: continue
        for pl, loc, r in PLACES:
            for page in range(1, 6):
                d = c.tool("search_jobs", dict(keyword=q, location=loc, radius=r, radius_unit="mi" if r else None, workplace_types=["Remote"] if pl == "remote" else None, posted_date=win, employment_types=["FULLTIME"], employer_types=["Direct Hire"], sort="datePosted", jobs_per_page=100, page_number=page)); asked += 1; time.sleep(GAP)
                J = d.get("data") or []
                for j in J:
                    w = " ".join(j.get("workplaceTypes") or []); rem = "Remote" in w or bool(j.get("isRemote")); l = (j.get("jobLocation") or {}).get("displayName") or ""
                    out.setdefault("https://www.dice.com/job-detail/" + j["guid"], dict(ats="dice", board="dice", company=j.get("companyName") or "", title=txt(j.get("title")), url="https://www.dice.com/job-detail/" + j["guid"], ts=ts(j.get("postedDate")), locs=[l] if l and not rem else ["Remote, " + l if l else "Remote"], remote=rem, wp="Remote" if rem else "Hybrid" if "Hybrid" in w else "On-site" if "On-Site" in w else "", emp="", pay=pay(j.get("salary")), jd=txt(j.get("summary"))))
                if len(J) < 100: break
        done.add(q); keep(out, done); print(f"  {q}: {len(out)} so far, {asked} searches", flush=True)
    return list(out.values()), asked
def ZARG(q, pl, loc, r, off): return dict(job_role=q, location=loc, radius_miles=r, country_admin_code="US" if loc else None, location_types=["REMOTE"] if pl == "remote" else None, employment_types=["FULL_TIME"], salary_min=180000, max_posted_minutes_ago=max(1440, int(DAYS * 1440)), offset=off or None)
def ZJOBS(d):
    out = []
    for j in d.get("results") or []:
        w = j.get("salary") or {}; a, b = w.get("min_annual"), w.get("max_annual"); jt = j.get("job_type") or ""; rem = bool(j.get("is_remote")) or "emote" in jt; l = j.get("location") or ""
        out.append(dict(ats="zip", board="zip", company=j.get("company") or "", title=txt(j.get("title")), url="https://www.ziprecruiter.com/#" + j["listing_key"], apply_url=j.get("job_redirect_url") or "", ts=time.time() - float(j.get("days_ago") or 0) * 86400, locs=["Remote, " + l if rem else l],
                        zip_apply=not j.get("is_external"), remote=rem, wp="Remote" if rem else "Hybrid" if "ybrid" in jt else "", emp="", pay=f"${a:,} - ${b:,}" if a and b and not w.get("is_estimated") else "", jd=""))   # an estimated salary is ZipRecruiter's guess, not the employer's range
    return out
ZPAGES = 2   # ZipRecruiter's documentation: "up to five results per call with pagination via offset (0-5)" = two pages; more titles instead of deeper paging
def zipr(c):
    out, done = state(); asked = 0
    for q in Q:
        if q in done: continue
        for pl, loc, r in PLACES:
            for off in range(0, 5 * ZPAGES, 5):
                d = c.tool("search_jobs", ZARG(q, pl, loc, r, off)); asked += 1; time.sleep(GAP); J = ZJOBS(d)
                for j in J: k = j["url"]; out.setdefault(k, j)
                if len(J) < 5: break
        done.add(q); keep(out, done); print(f"  {q}: {len(out)} so far, {asked} searches", flush=True)
    return list(out.values()), asked
def main():
    if time.time() < float((json.load(open(BLK)).get(HOST) or {}).get("until", 0) or 0): print("paused:", HOST); return
    raw, n = [], 0
    try: raw, n = (dice if site == "dice" else zipr)(Client(URL[site])); why = "no refusal"
    except Stop as e: why = str(e); raw = list(state()[0].values())
    rp = RP; json.dump(raw, open(rp, "w")); print(f"{site}: {n} searches, {len(raw)} postings of the last {DAYS:.0f} days | {why}", flush=True)
    env = dict(os.environ, HARVEST_FROM=rp); [env.setdefault(k, v) for k, v in (("GATES_NO_CAP", "1"), ("HARVEST_ALL", "1"), ("HARVEST_UNLEVELED", "1"), ("HARVEST_UNLEV_BAY", "180000"))]
    r = subprocess.run([sys.executable, "-W", "ignore", os.path.join(HERE, "harvest.py"), f"mj_k_{site}_{tag}", str(DAYS), "all"], env=env, cwd=HERE, capture_output=True, text=True); [print(l[:330]) for l in (r.stdout or "").splitlines() if l.startswith(("harvest ", "  2"))]
    if r.returncode: print("screen failed:", (r.stderr or "")[-400:]); sys.exit(1)
    kp = OUTD + f"mj_k_{site}_{tag}.json"; os.path.exists(kp) and os.replace(kp, OUTD + f"mj_{site}_{tag}.json")
if __name__ == "__main__": main()
