"""topheads.py <tag> [days=7] [minutes=110] -> director-and-above roles from TOPHEADS' public company pages (added 2026-12-30).

topheads.ai (executive career site) lists on /companies/<name> every open role "at director level and above" it sees for ~4,800 employers: title, place, the day it was posted, the pay the company
posted and a link to the employer's own posting. Useful above all for employers on Workday, whose lists cannot be read from here. robots.txt allows AI readers by name (closed: /company/, /search,
/market/, /talent-map, /compensation, /api/, /auth, /dashboard); the terms have no clause about automated reading (read in full 2026-12-30). One page at a time, TH_GAP (1.3) seconds apart.
Order: employers no other source showed this week, finance / crypto / AI / software names, the rest; employers at the application limit, on the never list or in an interview are left out.
State: harvest/topheads_seen.json (name -> last read), so a stopped run goes on with the same tag. The first refusal pauses the host for an hour. Pay marked "CompCheck" is the site's estimate, not used.
The dates are the employer's posting days as far as checked; a role is still opened at the employer before anything is said or sent."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ["GATES_NO_CAP"] = "1"; import gates as g, never_hosts as nh
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; H = SC + "/harvest"; HOST = "topheads.ai"; BLK = HERE + "/blocks.json"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; END = time.time() + 60 * float(sys.argv[3] if len(sys.argv) > 3 else 110); GAP = float(os.environ.get("TH_GAP") or 1.3)
CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400; SEEN = H + "/topheads_seen.json"; RAW = f"{H}/th_{tag}_raw.json"; ALL = H + "/topheads_all.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; Claude-User/1.0; +https://www.anthropic.com)", "Accept-Encoding": "identity"}
why = nh.swept(HOST); b = json.load(open(BLK)); u = float((b.get(HOST) or {}).get("until") or 0)
if why or u > time.time(): print("not read:", why or f"paused until {time.strftime('%H:%M', time.gmtime(u))}Z"); sys.exit(0)
def load(p, d):
    try: return json.load(open(p))
    except Exception: return d
def dump(o, p): json.dump(o, open(p + ".tmp", "w")); os.replace(p + ".tmp", p)
class Stop(Exception): pass
def get(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=45) as r: return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "topheads.py"}; json.dump(d, open(BLK + ".tmp", "w"), indent=1); os.replace(BLK + ".tmp", BLK); raise Stop(e.code)
        return ""
    except Exception: return ""
txt = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()
def day(s):
    m = re.search(r"(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)[a-z]* (\d{4})", s)
    return datetime.datetime(int(m[3]), "JanFebMarAprMayJunJulAugSepOctNovDec".index(m[2][:3]) // 3 + 1, int(m[1]), 12, tzinfo=datetime.timezone.utc).timestamp() if m else 0
def rows_of(t, name):
    t = re.sub(r"<script.*?</script>", "", t, flags=re.S); out = []
    for tr in re.findall(r"<tr>(.*?)</tr>", t, re.S):
        td = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(td) == 5:   # the company's own table: role, where, posted, pay, link
            L = re.search(r'class="out"[^>]*href="([^"]+)"', td[4]); pay = txt(td[3]); pay = "" if "CompCheck" in pay or "Not stated" in pay else re.sub(r"\s*·.*", "", pay).replace("–", " - ")
            out.append(dict(company=name, title=txt(td[0]), where=txt(td[1]), ts=day(txt(td[2])), pay=pay, url=html.unescape(L[1]) if L else "", own=1))
        elif len(td) == 4 and "/companies/" in td[0]:   # "similar roles, other companies": company, role (link), where, day
            L = re.search(r'class="out"[^>]*href="([^"]+)"', td[1]); out.append(dict(company=txt(td[0]), title=txt(td[1]), where=txt(td[2]), ts=day(txt(td[3])), pay="", url=html.unescape(L[1]) if L else "", own=0))
    return out
sm = get("https://topheads.ai/sitemap-companies.xml"); slugs = [s for s in dict.fromkeys(re.findall(r"<loc>https://topheads\.ai/companies/([a-z0-9][a-z0-9-]*)</loc>", sm))]; seen = load(SEEN, {}); known = load(ALL, {}); raw = {x["url"]: x for x in load(RAW, [])}
uns = {re.sub(r"[^a-z0-9]", "", str(x[0] if isinstance(x, list) else x.get("name") or x.get("tenant") if isinstance(x, dict) else x).lower()) for x in load(H + "/wd_unseen.json", [])}
TECH = re.compile(r"capital|bank|financ|invest|asset|wealth|insur|trading|exchange|securit|fund|pay|crypto|chain|coin|web3|protocol|labs|-ai\b|^ai-|\bai\b|soft|data|cloud|tech|digital|systems|health|robot|quant|platform|network|analytics|media|games|interactive")
def pri(s): k = s.replace("-", ""); return (0 if k in uns or any(len(n) >= 5 and k.startswith(n) for n in uns) else 1 if TECH.search(s) else 2)
def skip(s):
    n = s.replace("-", " ")
    return g.NEVER.search(n) or g.EXTRA_NEVER.search(n) or g.key(n) in g.INTERVIEWING or g.norm(n) in g.INTERVIEWING or int(g.prior(n)["count"] or 0) >= g.LIMIT_PER_COMPANY
todo = [s for s in slugs if time.time() - float(seen.get(s, 0)) > 20 * 3600]; left = [s for s in todo if skip(s)]; todo = sorted((s for s in todo if s not in set(left)), key=lambda s: (pri(s), float(seen.get(s, 0)))); n = new = 0; t0 = time.time(); stop = ""
print(f"{len(slugs)} employers, {len(left)} left out by the rules, {len(todo)} to read ({sum(1 for s in todo if pri(s) == 0)} not seen elsewhere this week, {sum(1 for s in todo if pri(s) == 1)} finance / tech names)", flush=True)
def save(): dump(seen, SEEN); dump(known, ALL); dump(list(raw.values()), RAW)
for s in todo:
    if time.time() > END: stop = "time over"; break
    try: t = get("https://topheads.ai/companies/" + s)
    except Stop as e: stop = f"refused {e}"; break
    n += 1; seen[s] = time.time(); m = re.search(r"<h1[^>]*>(.*?)</h1>", t, re.S); name = re.sub(r"\s+executive jobs$", "", txt(m[1])) if m else s.replace("-", " ")
    for x in rows_of(t, name):
        if not x["url"]: continue
        if x["url"] not in known: new += 1
        known[x["url"]] = [x["company"], x["title"], x["where"], x["ts"], x["pay"]]
        if x["ts"] >= CUT:
            rem = bool(re.search(r"(?i)\bremote\b|anywhere|work from home", x["where"] + " " + x["title"]) or re.fullmatch(r"(?i)\s*(us|usa|u\.s\.a?\.?|united states( of america)?|nationwide)\s*", x["where"])); raw[x["url"]] = dict(ats="topheads", board=s if x["own"] else "", company=x["company"], title=x["title"], url=x["url"], ts=x["ts"], locs=[l.strip() for l in x["where"].split(";") if l.strip()], remote=rem, wp="remote" if rem else "", emp="", pay=x["pay"], jd="")
    if n % 50 == 0: save(); print(f"  {n}/{len(todo)} pages, {len(known)} roles known, {len(raw)} of the last {DAYS:.0f} days", flush=True)
    time.sleep(GAP)
save(); print(f"topheads {tag}: {n} pages in {time.time() - t0:.0f} s, {len(known)} roles known ({new} new to us), {len(raw)} of the last {DAYS:.0f} days" + (f" | stopped: {stop}" if stop else ""))
if raw:
    CLEAN = RAW.replace("_raw.json", "_clean.json"); print(subprocess.run([sys.executable, "thclean.py", RAW, CLEAN, str(DAYS)], cwd=HERE, env=os.environ, capture_output=True, text=True).stdout.strip())   # its posting days are right for about half only
    r = subprocess.run([sys.executable, "harvest.py", "th" + tag, str(int(DAYS)), "all"], cwd=HERE, env={**os.environ, "HARVEST_FROM": CLEAN if os.path.exists(CLEAN) else RAW, "HARVEST_ALL": "1", "HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000"}, capture_output=True, text=True); print("\n".join(l[:400] for l in r.stdout.splitlines() if l.startswith("harvest ")) or r.stderr[-400:])
    for a in (["newkept.py", f"{H}/th{tag}.json"], ["softnew.py", f"{H}/th{tag}_soft.json"]):
        if os.path.exists(a[1]): print(subprocess.run([sys.executable, *a], cwd=HERE, env=os.environ, capture_output=True, text=True).stdout[:9000])
