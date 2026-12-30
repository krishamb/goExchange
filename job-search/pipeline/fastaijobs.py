"""fastaijobs.py <tag> [days=7] [new|changed|all] -> open roles of AI startups from www.fastaijobs.com (added 2026-12-30).

The site lists ~2,900 AI startups with their open roles and the employer's own application link. robots.txt closes it to unknown robots but names ClaudeBot, Claude-User and
Claude-SearchBot as allowed (closed: /api/, /admin, /_next/..., the image files); its terms (/terms, 6.) "welcome responsible automated access that complies with our robots.txt and does
not impose undue load". So: read under Claude's own name, one page every 1.5 s, one reader, stop at the first refusal.
  new      companies that are neither on a board list nor in the log (first run: ~1,400 pages, 40 minutes)
  changed  companies whose sitemap date is newer than the last read (the daily run)
A company page embeds its newest roles (title, place, link, published_date, pay). Writes harvest/faj_<tag>_raw.json (harvest.py's raw format, without the job text) and the board names it
finds to harvest/faj_boards.json ({"ashby": [...], "lever": [...], "greenhouse": [...]}) for addboards.py. State: harvest/faj_seen.json {slug: [day read, open roles]}."""
import collections, html, json, os, re, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import never_hosts
HOST = "www.fastaijobs.com"; H = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; BLK = os.path.join(HERE, "blocks.json")
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; MODE = sys.argv[3] if len(sys.argv) > 3 else "changed"
UA = {"User-Agent": "Mozilla/5.0 (compatible; Claude-User/1.0; +Claude-User@anthropic.com)", "Accept": "text/html,application/xml"}
w = never_hosts.never(HOST) or never_hosts.closed(f"https://{HOST}/companies/x")
if w: sys.exit("not run: " + w)
def pause(code):
    b = json.load(open(BLK)); b[HOST] = {"until": time.time() + 3600, "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}; json.dump(b, open(BLK + ".faj", "w"), indent=1); os.replace(BLK + ".faj", BLK)
if float((json.load(open(BLK)).get(HOST) or {}).get("until") or 0) > time.time(): sys.exit(HOST + " is paused")
def get(u):
    time.sleep(1.5); return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60).read().decode("utf-8", "replace")
SEEN = H + "faj_seen.json"; seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}
k = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())
sm = re.findall(r"<url>\s*<loc>https://www\.fastaijobs\.com/companies/([^<\s/]+)</loc>(.*?)</url>", get(f"https://{HOST}/sitemap.xml"), re.S)
MOD = {s: (re.search(r"<lastmod>(\d{4}-\d\d-\d\d)", r) or [0, ""])[1] for s, r in sm}
if MODE == "new":
    have = {k(x) for v in json.load(open(os.path.join(HERE, "boards.json"))).values() if isinstance(v, list) for x in v} | set(json.load(open(os.path.join(HERE, "..", "applied_gmail.json")))["companies"])
    for x in json.load(open(os.path.join(HERE, "smallats_boards.json"))): have |= {k(x.get("slug")), k(x.get("company"))}
    base = lambda n: re.sub(r"(inc|labs?|ai|io|hq|technologies|technology|health|systems|software|group|corp|company|co)$", "", n)
    hb = {base(h) for h in have if len(base(h)) > 3}; todo = [s for s in MOD if s not in seen and k(s) not in have and base(k(s)) not in hb]
elif MODE == "all": todo = [s for s in MOD if s not in seen]
else: todo = [s for s in MOD if s not in seen or MOD[s] > seen[s][0]]
todo.sort(key=lambda s: MOD[s], reverse=True); print(len(MOD), "companies,", len(todo), "to read (" + MODE + ")", flush=True)
RAWF = H + f"faj_{tag}_raw.json"; R = json.load(open(RAWF)) if os.path.exists(RAWF) else []; B = json.load(open(H + "faj_boards.json")) if os.path.exists(H + "faj_boards.json") else {}
RX = {"ashby": r"jobs\.ashbyhq\.com/([^/?#\"\\|]+)", "lever": r"jobs\.lever\.co/([^/?#\"\\|]+)", "greenhouse": r"(?:job-boards|boards)\.greenhouse\.io/(?:embed/job_app\?for=)?([^/?#\"\\|&]+)"}
def save():
    for f, d in ((RAWF, R), (SEEN, seen), (H + "faj_boards.json", B)): json.dump(d, open(f + ".tmp", "w")); os.replace(f + ".tmp", f)
def ts(d):
    m = re.match(r"(\d{4}-\d\d-\d\d)(?:T(\d\d:\d\d:\d\d))?", d or ""); return time.mktime(time.strptime(m[1] + " " + (m[2] or "12:00:00"), "%Y-%m-%d %H:%M:%S")) - time.timezone if m else 0
t0 = time.time(); n = 0; hosts = collections.Counter()
for s in todo:
    try: t = get(f"https://{HOST}/companies/{s}")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503): pause(e.code); print("  REFUSED", e.code, "after", n, "pages; paused 1 h"); break
        seen[s] = [time.strftime("%Y-%m-%d", time.gmtime()), -1]; continue
    except Exception as e: print("  !!", s, type(e).__name__); continue
    u = "".join(json.loads('"' + m + '"') for m in re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', t, re.S)); J = []; n += 1
    m = re.search(r'"jobs":(\[\{"id")', u)
    if m:
        try: J, _ = json.JSONDecoder().raw_decode(u[m.start(1):])
        except Exception: J = []
    tot = re.search(r'"totalJobCount":(\d+)', u); seen[s] = [time.strftime("%Y-%m-%d", time.gmtime()), int(tot[1]) if tot else len(J)]
    for a, rx in RX.items():
        for b in set(re.findall(rx, u)): b not in B.setdefault(a, []) and b != "embed" and B[a].append(b)
    for j in J:
        L = [l for l in (j.get("locations") or [j.get("location")]) if l]; link = j.get("job_link") or ""; hosts[re.sub(r"^https?://([^/]+).*", r"\1", link)] += 1
        R.append({"ats": "faj", "board": s, "company": html.unescape(j.get("company_name") or s), "title": html.unescape(j.get("role_name") or ""), "url": link, "ts": ts(j.get("published_date")), "locs": L, "remote": any("remote" in l.lower() for l in L),
                  "wp": "Remote" if any("remote" in l.lower() for l in L) else "", "emp": j.get("employment_type") or "", "pay": (j.get("compensation") or "").replace("Not disclosed", ""), "jd": ""})
    if n % 25 == 0: save(); print(f"  {n}/{len(todo)} pages, {len(R)} roles, boards {({a: len(v) for a, v in B.items()})} ({time.time() - t0:.0f} s)", flush=True)
save(); CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400 + 8 * 3600
print(f"fastaijobs: {n} pages in {time.time() - t0:.0f} s, {len(R)} roles, {sum(1 for x in R if x['ts'] >= CUT)} since {time.strftime('%Y-%m-%d', time.gmtime(CUT))}; links {hosts.most_common(14)}")
