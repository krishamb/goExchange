"""am_match.py [days=14] -> Apply Myself rows that the saved ATS sweeps show on a board a bot or the auto page can use.

Added 2026-12-13. Rows listed from Built In, LinkedIn, the remote feeds or with no known site sit on the Apply Myself
list; when the same role is later posted on a Greenhouse / Ashby / Lever board we sweep, harvest.py drops that posting
as "same role already queued / listed" (the Apply Myself row is the listing), so the bot never sees it. This script
re-checks those rows OFFLINE (no requests): it feeds them to bi_match.py, which matches them against the newest saved
sweeps (<scratchpad>/harvest/*_raw.json), then prints every match whose EMPLOYER date is inside the window with the
posting's location, work mode, pay and a few warning words, for a human rule review before routing:
  greenhouse -> bot_hold with the job-boards.greenhouse.io URL and a bot batch; ashby / lever -> one_click.
On 2026-12-13 the first run moved 22 rows; 7 were submitted by the Greenhouse bot the same hour.
Output: <scratchpad>/harvest/am_cands_<stamp>.json"""
import glob, html, json, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import rows as R
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest")
days = int(sys.argv[1]) if len(sys.argv) > 1 else 14
cut = time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86400))
stamp = time.strftime("%Y-%m-%d_%H%MZ", time.gmtime())
# sources that are listings only (no employer form a bot can reach from the row itself)
LISTING = re.compile(r"(?i)^(|builtin|linkedin|efinancialcareers|dice|indeed|wellfound|yc|remoteok|wwr|remotive|jobicy|himalayas|workingnomads|company site|employer site.*|getro|hn|feed.*)$")
rows_in = []
for x in R.load():
    if R.applied(x) or x.get("route") != "apply_myself": continue
    if not LISTING.search((x.get("ats") or "").strip()): continue
    p = R.posted(x)[0] or ""
    if p and p < cut: continue
    rows_in.append({"id": x["id"], "company": x["company"], "title": x["title"], "builtin_url": x["url"], "posted": p,
                    "locs": x.get("location") or "", "pay": x.get("pay") or ""})
src = os.path.join(OUTD, f"am_rows_{stamp}.json"); json.dump(rows_in, open(src, "w"), indent=0)
print(f"am_match: {len(rows_in)} Apply Myself listing rows posted since {cut} (or undated)", flush=True)
r = subprocess.run([sys.executable, os.path.join(HERE, "bi_match.py"), src], capture_output=True, text=True)
m = re.search(r"-> (\S+bi_match_\S+\.json)", r.stdout)
if not m: print(r.stdout[-800:], r.stderr[-800:]); sys.exit(1)
print(r.stdout.strip().splitlines()[-1])
matches = json.load(open(m.group(1)))
raw = {}
for f in sorted(glob.glob(os.path.join(OUTD, "*_raw.json")), key=os.path.getmtime)[-6:]:
    try:
        for p in json.load(open(f)):
            u = (p.get("url") or "").split("?")[0].rstrip("/"); raw[u] = p
            g = re.search(r"gh_jid=(\d+)", p.get("url") or "") or re.search(r"/jobs/(\d+)", p.get("url") or "")
            if p.get("ats") == "greenhouse" and g: raw["gh:" + g.group(1)] = p
    except Exception: pass
WARN = ("customer", "consult", "pre-sales", "presales", "solutions architect", "robot", "autonom", "hardware", "firmware",
        "frontend", "front-end", "mobile", "ios", "android", "clearance", "relocat", "mandarin", "on-site", "onsite", "in-office", "hybrid")
cands = []
for x in matches:
    if not x.get("ats") or not x.get("employer_url") or (x.get("posted") or "") < cut or (x.get("score") or 0) < 0.8: continue
    eu = x["employer_url"]; g = re.search(r"gh_jid=(\d+)", eu) or re.search(r"/jobs/(\d+)", eu)
    p = raw.get("gh:" + g.group(1)) if (x["ats"] == "greenhouse" and g) else raw.get(eu.split("?")[0].rstrip("/"))
    txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape((p or {}).get("jd") or "")))
    pay = (p or {}).get("pay") or ", ".join(re.findall(r"\$\s?\d[\d,]{2,}(?:\.\d+)?\s?[kK]?\s?(?:-|–|to)\s?\$?\s?\d[\d,]{2,}(?:\.\d+)?\s?[kK]?", txt)[:1])
    warn = sorted({w for w in WARN if w in txt.lower()})
    c = {"id": x["id"], "company": x["company"], "title": x["title"], "ats": x["ats"], "board": (p or {}).get("board") or x.get("board"),
         "employer_url": eu, "employer_date": x["posted"], "locs": (p or {}).get("locs"), "wp": (p or {}).get("wp"), "pay": pay, "warn": warn}
    if x["ats"] == "greenhouse" and g and c["board"]: c["bot_url"] = f"https://job-boards.greenhouse.io/{c['board']}/jobs/{g.group(1)}"
    cands.append(c)
    print(f"  {x['ats'][:2]} {x['company'][:22]:22} | {x['title'][:48]:48} | {x['posted'][:10]} | {str(c['locs'])[:40]:40} | wp={c['wp']} | {pay[:28]} | {','.join(warn)[:60]}")
out = os.path.join(OUTD, f"am_cands_{stamp}.json"); json.dump(cands, open(out, "w"), indent=1)
print(f"am_match: {len(cands)} in-window matches -> {out} (review each against RULES.md before routing)")
