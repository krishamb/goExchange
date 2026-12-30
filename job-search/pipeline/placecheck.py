"""placecheck.py [days=7] -> senior technology roles that job boards file under another US city although the employer itself calls them remote or lists
New York / the Bay Area too (2026-12-30: Bain's three-city VP roles and a remote engineering manager filed under Detroit had been missed).
Reads the saved Teal / Kariaa / Muse / Fairygodboss rows, asks the employer's own open posting data for the work place (one request a posting, 1.2 s per
host family) and prints the roles worth reading. Answers are remembered in harvest/placecheck_seen.json. Workday, Greenhouse and closed systems are not asked."""
import collections, concurrent.futures as cf, glob, html, json, os, re, subprocess, sys, time
from urllib.parse import urlsplit, parse_qs
os.environ.setdefault("GATES_NO_CAP", "1"); HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.chdir(HERE); import gates as g
H = os.environ.get("HARVEST_DIR") or "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 7
CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400; UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
src = open("harvest.py").read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS", "STAFF"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), ns)
OKP = re.compile(r"(?i)san francisco|bay area|palo alto|mountain view|san jose|menlo park|sunnyvale|santa clara|san mateo|redwood city|oakland|berkeley|fremont|foster city|cupertino|pleasanton|san ramon|new york|nyc|brooklyn|manhattan")
SENIOR = re.compile(r"(?i)\b(director|head|vp|svp|evp|avp|vice president|chief|cto|cio|cdo|caio|principal|distinguished|architect|fellow|staff|manager|founding|lead|senior|sr)\b")
load = lambda f: json.load(open(f)) if os.path.exists(f) else {}
SEEN = load(H + "placecheck_seen.json"); BLK = load("blocks.json"); RO = load("reviewed_out.json")
txt = lambda t: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(t or ""))))
S = {}
for f in glob.glob(H + "tl_*raw*.json") + glob.glob(H + "ka_*raw*.json") + glob.glob(H + "ld_*raw*.json"):
    if os.path.getmtime(f) < time.time() - (DAYS + 2) * 86400: continue
    try: D = json.load(open(f))
    except Exception: continue
    for x in (D.values() if isinstance(D, dict) else D):
        if not isinstance(x, dict): continue
        try: ts = float(x.get("ts") or 0)
        except Exception: ts = 0
        if ts < CUT: continue
        L = x.get("locs") if isinstance(x.get("locs"), list) else [str(x.get("locs") or "")]
        l = "; ".join(map(str, L)); t = str(x.get("title") or ""); u = x.get("url") or ""
        if OKP.search(l) or str(x.get("remote")) == "True" or not u: continue
        if not (ns["ENG"].search(t) and SENIOR.search(t)) or ns["NO"].search(t) or ns["NONUS"].search(t + " " + l) or ns["STAFF"].search(str(x.get("company"))): continue
        S.setdefault(u.split("?")[0] if "adp.com" not in u else u, dict(company=str(x.get("company")), title=t, url=u, loc=l, pay=str(x.get("pay") or ""), ts=ts))
print(len(S), "senior technology titles filed in another place")
paused = lambda h: any(isinstance(v, dict) and float(v.get("until") or 0) > time.time() and (h == k or h.endswith("." + k)) for k, v in BLK.items())
last = collections.defaultdict(float); stop = set()
def get(u, fam, post=None):
    h = urlsplit(u).netloc.lower()
    if fam in stop or paused(h): return None
    d = 1.2 - (time.time() - last[fam])
    if d > 0: time.sleep(d)
    r = subprocess.run(["curl", "-s", "-L", "-m", "25", "-A", UA, "-w", "\n%{http_code}", u], capture_output=True, text=True, errors="replace").stdout; last[fam] = time.time()
    b, _, c = r.rpartition("\n")
    if c in ("401", "403", "406", "429", "503"): stop.add(fam); print("  !!", h, c, "- stopped asking", fam); return None
    return b if c == "200" else ""
def ld(b):
    out = []
    for m in re.finditer(r'(?s)<script[^>]*application/ld\+json[^>]*>(.*?)</script>', b or ""):
        try: d = json.loads(m.group(1))
        except Exception: continue
        for x in (d if isinstance(d, list) else d.get("@graph", [d]) if isinstance(d, dict) else []):
            if isinstance(x, dict) and x.get("@type") == "JobPosting": out.append(x)
    return out
def ld_place(b):
    for x in ld(b):
        L = x.get("jobLocation") or []; L = L if isinstance(L, list) else [L]
        P = ["%s, %s" % ((p.get("address") or {}).get("addressLocality"), (p.get("address") or {}).get("addressRegion")) for p in L if isinstance(p, dict) and isinstance(p.get("address"), dict)]
        return ("remote" if "TELECOMMUTE" in str(x.get("jobLocationType")) else ""), P, str(x.get("datePosted") or "")[:10]
    return None
BOARD = {}
def place(u):
    """-> (workplace, [places], posted) from the employer's own data, None = not asked / no answer"""
    p = urlsplit(u); h = p.netloc.lower(); q = p.path.strip("/").split("/")
    if h == "apply.workable.com" and "j" in q:
        b = get(f"https://apply.workable.com/{q[0]}/jobs/view/{q[q.index('j') + 1]}.md", "workable")
        if not b: return None
        m = re.search(r"(?m)^> (.*)$", b); w = re.search(r"\*\*Workplace:\*\* (\w+)", b); P = (m.group(1).split("·") if m else [""] * 4); d = re.search(r"Posted (\d{4}-\d\d-\d\d)", b)
        return (w.group(1) if w else ""), [P[1].strip() if len(P) > 1 else ""], d.group(1) if d else ""
    if h == "jobs.workable.com": return ("remote" if q[-1].startswith("remote-") else "hybrid" if q[-1].startswith("hybrid-") else "on-site"), [], ""
    if h == "jobs.lever.co" and len(q) > 1:
        b = get(f"https://api.lever.co/v0/postings/{q[0]}/{q[1]}?mode=json", "lever")
        try: d = json.loads(b)
        except Exception: return None
        return str(d.get("workplaceType") or ""), (d.get("categories") or {}).get("allLocations") or [str((d.get("categories") or {}).get("location"))], time.strftime("%Y-%m-%d", time.gmtime((d.get("createdAt") or 0) / 1000))
    if h == "jobs.ashbyhq.com" and len(q) > 1:
        if q[0].lower() not in BOARD:
            b = get(f"https://api.ashbyhq.com/posting-api/job-board/{q[0]}", "ashby")
            try: BOARD[q[0].lower()] = {j["id"]: j for j in json.loads(b)["jobs"]}
            except Exception: BOARD[q[0].lower()] = {}
        j = BOARD[q[0].lower()].get(q[1])
        if not j: return ("closed", [], "")
        return ("remote" if j.get("isRemote") and str(j.get("workplaceType") or "Remote") == "Remote" else str(j.get("workplaceType") or "")), [str(j.get("location"))] + [str(s.get("location")) for s in j.get("secondaryLocations") or []], str(j.get("publishedAt"))[:10]
    if h.endswith("oraclecloud.com") and "/job/" in p.path:
        m = re.search(r"/sites/([^/]+)/(?:requisitions/preview/|job/)(\d+)", p.path)
        if not m: return None
        b = get(f'https://{h}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?expand=all&onlyData=true&finder=ById;Id=%22{m.group(2)}%22,siteNumber={m.group(1)}', "oracle")
        try: d = json.loads(b)["items"][0]
        except Exception: return None
        return str(d.get("WorkplaceType") or ""), [str(d.get("PrimaryLocation"))] + [str(s.get("Name")) for s in d.get("secondaryLocations") or []], str(d.get("ExternalPostedStartDate"))[:10]
    if h.endswith(".bamboohr.com"):
        m = re.search(r"/(?:careers|jobs/view\.php\?id=)/?(\d+)", u)
        b = get(f"https://{h}/careers/{m.group(1)}/detail", "bamboo") if m else None
        try: d = json.loads(b)["result"]["jobOpening"]
        except Exception: return None
        return {"0": "on-site", "1": "remote", "2": "hybrid"}.get(str(d.get("locationType")), ""), [str(d.get("location"))[:120]], str(d.get("datePosted"))[:10]
    if h.endswith((".breezy.hr", ".pinpointhq.com", ".applytojob.com", ".recruitee.com", ".teamtailor.com")) or h in ("jobs.smartrecruiters.com", "recruiting.paylocity.com"):
        b = get(u.split("?")[0], h if h in ("jobs.smartrecruiters.com", "recruiting.paylocity.com") else ".".join(h.split(".")[-2:])); r = ld_place(b)
        if r and not r[0] and re.search(r"(?i)\b(fully remote|100% remote|remote \(us|remote - us|remote, us|remote position|work from anywhere)", txt(b)[:30000]): r = ("text: remote", r[1], r[2])
        return r
    return None
todo = []
for k, v in S.items():
    if k in SEEN or v["url"] in RO: continue
    m = [int(x.replace(",", "")) for x in re.findall(r"\$\s?([\d,]{6,9})", v["pay"])]
    if m and max(m) < 180000: continue
    ok, why = g.allow(v["company"], v["title"], v["url"], strict=True)
    if ok: todo.append((k, v))
print(len(todo), "to ask"); n = collections.Counter(); hits = []
fam = lambda u: re.sub(r"^.*?([\w-]+\.\w+)$", r"\1", urlsplit(u).netloc.lower())
groups = collections.defaultdict(list)
for k, v in todo: groups[fam(v["url"])].append((k, v))
def work(L):
    for k, v in L:
        try: r = place(v["url"])
        except Exception as e: r = None
        if r is None: n["not asked"] += 1; continue
        SEEN[k] = [r[0], r[1][:6], r[2], time.strftime("%Y-%m-%d")]; n["asked"] += 1
        if "remote" in r[0].lower() or any(OKP.search(x) for x in r[1]) or any(re.search(r"(?i)\bremote\b", x) for x in r[1]): hits.append((v, r))
with cf.ThreadPoolExecutor(8) as ex: list(ex.map(work, groups.values()))
json.dump(SEEN, open(H + "placecheck_seen.json.tmp", "w")); os.replace(H + "placecheck_seen.json.tmp", H + "placecheck_seen.json")
print(dict(n), "|", len(hits), "the employer itself calls remote or New York / Bay Area:")
for v, r in sorted(hits, key=lambda h: h[1][2], reverse=True):
    if r[2] and r[2] < time.strftime("%Y-%m-%d", time.gmtime(CUT)): print("  (old", r[2] + ")", v["company"][:24], "|", v["title"][:60]); continue
    print("  +", r[2] or "?", "|", v["company"][:28], "|", v["title"][:64], "|", v["loc"][:24], "->", r[0], "/".join(r[1])[:70], "|", v["pay"][:26], "|", v["url"][:130])
