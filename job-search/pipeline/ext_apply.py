"""ext_apply.py: apply to Built In and YC jobs without signing in to either site (added 2026-12-08).

Applicant 2026-12-08 ~12:05 AM PT: "Also please apply to all builtin jobs, No need to ask me to apply. Prepare a script to
automate", then "Also apply to all YC Combinator jobs automatically".
Built In shows a job's employer link only to signed-in visitors and YC's Work at a Startup applications need the applicant's
YC sign-in; the cloud signs in to neither. So each Built In / YC row is matched to the EMPLOYER'S OWN public posting and handed
to the lane that can submit it:
  greenhouse  -> cloud bot (tools/apply.py, security codes relayed from Gmail)  : <SC>/gh_batch_x<stamp>.json
  workday     -> cloud bot (tools/apply_workday.py, wf_creds.json)               : <SC>/gh_batch_wdx<stamp>.json (not while paused)
  ashby/lever -> the applicant's Click Run (rows_clickrun.py; never submitted from the cloud): a one_click row
  other / none-> stays listed; Built In rows also go on the Built In Click Run (rows_bi_clickrun.py) that runs in the
                 applicant's signed-in Chrome and submits the Ashby / Lever / Greenhouse forms it reaches.
Employer links come from, in order: pipeline/ext_links.json ({row id: {url, by, at}}: links found by hand or by a research
lane, public pages only), the newest saved Greenhouse / Ashby / Lever sweeps (harvest *_raw.json, no requests), then the
company name tried as a board slug on the public Ashby / Lever / Greenhouse job-board APIs (gates.board_lookup guess=True,
1 s apart, honours blocks.json). A sweep match counts only when the titles agree (normalised equal or gates.same_role);
weaker matches are printed for a look by hand and not routed.
Rows: route apply_myself / bot_hold, not dropped, not already applied (Gmail ledger), posted in the last <days> days (the
applicant's 2-week rule, rows.posted), whose link is on builtin.com (or a builtin<city> site) or ycombinator.com /
workatastartup.com, or whose note names Built In / YC as the source and whose link is an employer page.

  ext_apply.py plan  [days=14]   print what would happen (writes <SC>/harvest/ext_plan_<stamp>.json)
  ext_apply.py write [days=14]   also: new one_click / bot_hold rows for the employer postings (the Built In / YC rows are
                                 marked dropped with the new link), the bot batch files, and the launch commands
"""
import glob, json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g, rows as R
SC = R.SC; OUTD = os.path.join(SC, "harvest")
LINKS = os.path.join(HERE, "ext_links.json")
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()); STAMP = time.strftime("%m%d%H%M", time.gmtime())
BI_HOST = re.compile(r"(^|\.)builtin(sf|nyc|la|boston|chicago|austin|colorado|seattle)?\.(com|org)$", re.I)

def host(u):
    m = re.match(r"https?://([^/?#]+)", u or ""); return (m.group(1) if m else "").lower()
def source(x):
    u, n = x.get("url") or "", x.get("note") or ""
    if BI_HOST.search(host(u)) and "/job/" in u: return "builtin"
    if re.search(r"ycombinator\.com/companies/[^/]+/jobs/|workatastartup\.com/jobs/", u): return "yc"
    if re.search(r"\bBuilt ?In\b|builtin\.com", n): return "builtin-employer"
    if re.search(r"\bYC (sweep|[WSFX]\d\d)\b|ycombinator", n): return "yc-employer"
    return ""
def ats_of(u):
    h = host(u)
    if "greenhouse.io" in h or re.search(r"[?&]gh_jid=\d", u or ""): return "greenhouse"
    if h.endswith("ashbyhq.com"): return "ashby"
    if h.endswith("lever.co"): return "lever"
    if h.endswith("myworkdayjobs.com"): return "workday"
    if h.endswith("oraclecloud.com"): return "oracle"
    if "jobvite.com" in h: return "jobvite"
    return "other:" + h if h else ""

# ---------- saved sweeps (no requests) ----------
def ckeys(name):
    n = re.sub(r"\([^)]*\)", " ", name or "")
    return {k for k in (g.key(n), g.norm(n), g.key(name), g.norm(name)) if k and len(k) >= 3}
STOP = {"remote", "us", "usa", "u", "s", "united", "states", "hybrid", "onsite", "on", "site"}
def tnorm(t):
    t = (t or "").lower().replace("&", " and ")
    t = re.sub(r"\((?:[^()]*\b(remote|hybrid|us|usa|united states|on-?site|[a-z]+, [a-z]{2})\b[^()]*)\)", " ", t)
    return " ".join(w for w in re.findall(r"[a-z0-9]+", t) if w not in STOP)
def tscore(a, b):
    na, nb = tnorm(a), tnorm(b)
    if na and na == nb: return 1.0
    if g.same_role(a, b): return 0.9
    sw = {"the", "of", "and", "for", "a", "an", "to", "in"}
    wa, wb = set(na.split()) - sw, set(nb.split()) - sw
    return round(len(wa & wb) / max(1, len(wa | wb)), 2)
def sweep_index(want):
    idx, used = {}, {}
    for p in sorted(glob.glob(os.path.join(OUTD, "*_raw.json")), key=os.path.getmtime, reverse=True):
        if os.path.getsize(p) < 5_000_000 or len(used) == 3: continue
        try: d = json.load(open(p))
        except Exception: continue
        have = {j.get("ats") for j in d} - set(used)
        if not have: continue
        for a in have: used[a] = os.path.basename(p)
        for j in d:
            if j.get("ats") not in have: continue
            ks = (ckeys(j.get("company")) | ckeys(j.get("board"))) & want
            for k in ks: idx.setdefault(k, []).append({k2: j.get(k2) for k2 in ("ats", "board", "company", "title", "url", "ts")})
        del d
    return idx, used

def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "plan"
    days = float(sys.argv[2]) if len(sys.argv) > 2 else 14
    if cmd not in ("plan", "write"): raise SystemExit(__doc__)
    post_cut = time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86400))
    store = R.load(); links = json.load(open(LINKS)) if os.path.exists(LINKS) else {}
    pick, skipped = [], {}
    for x in store:
        if x.get("dropped") or x.get("route") not in ("apply_myself", "bot_hold"): continue
        s = source(x)
        if not s: continue
        d, _ = R.posted(x)
        if not d or d < post_cut: skipped["posted before " + post_cut + " or undated"] = skipped.get("posted before " + post_cut + " or undated", 0) + 1; continue
        if R.applied(x): skipped["already applied"] = skipped.get("already applied", 0) + 1; continue
        pick.append((x, s, d))
    want = set().union(*(ckeys(x.get("company")) for x, _, _ in pick)) if pick else set()
    idx, used = sweep_index(want) if pick else ({}, {})
    print(f"ext_apply {cmd}: {len(pick)} rows (posted on or after {post_cut}); skipped {skipped}; sweeps {used}")
    plan = []
    for x, s, d in pick:
        url, by, cands = "", "", []
        if s.endswith("-employer"): url, by = x.get("url"), "row link"
        elif x["id"] in links: url, by = links[x["id"]]["url"], "ext_links.json (" + (links[x["id"]].get("by") or "") + ")"
        elif ats_of(x.get("apply_url") or "") in ("greenhouse", "ashby", "lever", "workday", "jobvite", "oracle") and re.search(r"/jobs?/[^/?#]+|[?&]gh_jid=\d", x.get("apply_url") or ""):
            url, by = x["apply_url"], "the row's employer apply link"   # resolved earlier (e.g. a lane read the employer page)
        else:
            cc = {}
            for k in ckeys(x.get("company")):
                for j in idx.get(k, []): cc[j["url"]] = j
            sc = sorted(((tscore(x.get("title"), j["title"]), j) for j in cc.values()), key=lambda t: -t[0])
            if sc and sc[0][0] >= 0.9:
                j = sc[0][1]; url, by = j["url"], f"saved {j['ats']} sweep ({j['board']})"
                m = re.search(r"(?:/jobs/|[?&]gh_jid=)(\d{5,})", url)
                if j["ats"] == "greenhouse" and m and "greenhouse.io" not in host(url):   # company-site ?gh_jid= link -> the board's own posting
                    url = f"https://job-boards.greenhouse.io/{j['board']}/jobs/{m.group(1)}"
            else:
                cands = [(s_, j["title"], j["url"]) for s_, j in sc[:3] if s_ >= 0.4]
                if not cc:   # no board known in the sweeps: try the company name as a public board slug
                    a, u, _pub = g.board_lookup(x.get("company"), x.get("title"), guess=True)
                    if u: url, by = u, f"public {a} board (slug guess)"
        a = ats_of(url) if url else ""
        lane = ("cloud Greenhouse bot" if a == "greenhouse" else "cloud Workday bot" if a == "workday" else "Click Run (applicant's Chrome)" if a in ("ashby", "lever")
                else ("Built In Click Run (applicant's Chrome)" if s == "builtin" else "YC: applicant's YC account" if s == "yc" else "apply on the employer site"))
        plan.append({"id": x["id"], "src": s, "company": x.get("company"), "title": x.get("title"), "posted": d, "row_url": x.get("url"),
                     "employer_url": url or "", "ats": a, "by": by, "lane": lane, "candidates": cands})
    os.makedirs(OUTD, exist_ok=True)
    pth = os.path.join(OUTD, f"ext_plan_{STAMP}.json"); json.dump(plan, open(pth, "w"), indent=1)
    from collections import Counter
    for p in sorted(plan, key=lambda p: p["lane"]):
        print(f"  {p['lane'][:34]:34} | {p['src']:16} | {p['company'][:24]:24} | {p['title'][:48]:48} | {(p['employer_url'] or '-')[:70]}")
        for c in p["candidates"]: print(f"      check by hand: {c[0]:.2f} {c[1][:60]} {c[2]}")
    print("lanes:", dict(Counter(p["lane"] for p in plan)), "->", pth)
    if cmd != "write": return
    by_id = {x["id"]: x for x in store}; new_rows, gh, wd = [], [], []
    batched = set()   # 2026-12-08: a link already in a bot batch file is not batched again by a later run
    for f in glob.glob(os.path.join(SC, "gh_batch_x*.json")) + glob.glob(os.path.join(SC, "gh_batch_wdx*.json")):
        try: batched |= {j.get("url") for j in json.load(open(f))}
        except Exception: pass
    try: wd_paused = time.time() < float((json.load(open(os.path.join(HERE, "blocks.json"))).get("myworkdayjobs.com") or {}).get("until") or 0)
    except Exception: wd_paused = False
    for p in plan:
        u, a, x = p["employer_url"], p["ats"], by_id[p["id"]]
        if not u or p["src"].endswith("-employer") and a not in ("greenhouse", "workday", "ashby", "lever"): continue
        if p["src"].endswith("-employer"):   # already the employer link: only the bot lanes need a batch item
            pass
        elif a in ("ashby", "lever", "greenhouse", "workday"):
            nr = {"route": "one_click" if a in ("ashby", "lever") else "bot_hold", "ats": a, "company": x["company"], "title": x["title"], "url": u,
                  "apply_url": (u.rstrip("/") + ("/application" if a == "ashby" else "/apply")) if a in ("ashby", "lever") else "",
                  "note": f"Posted {p['posted']}; {p['src'].split('-')[0]} listing {x['url']}; employer posting found via {p['by']}. " + (x.get("note") or "")[:600]}
            nr["id"] = R.rid(nr)
            if nr["id"] not in by_id: new_rows.append(nr)
            x["dropped"] = f"employer posting found {NOW[:10]} ({a}): {u} - listed as its own row"
        else:
            x["apply_url"] = u   # other employer sites: the applicant's list links straight to the employer page
            continue
        if u in batched: continue
        jid = re.search(r"/jobs/(\d{5,})|[?&]gh_jid=(\d{5,})", u)
        if a == "greenhouse" and jid:
            bm = re.search(r"greenhouse\.io/(?:embed/job_app\?for=)?([^/?#&]+)", u)
            if not bm: print(f"  skip (no Greenhouse board in the link, resolve by hand): {x['company']} | {x['title']} | {u}"); continue
            board = bm.group(1)
            gh.append({"ats": "greenhouse", "url": u, "tag": f"{board}_{jid.group(1) or jid.group(2)}", "company": x["company"], "title": x["title"]})
        elif a == "workday":
            ten = host(u).split(".")[0]
            wd.append({"url": u, "tag": f"wd_{ten}_{x['id'][:8]}", "title": x["title"], "company": x["company"], "row": x["id"]})
    R.save(store)
    if new_rows:
        tmp = os.path.join(SC, f"ext_rows_{STAMP}.json"); json.dump(new_rows, open(tmp, "w"), indent=1)
        sys.argv = ["rows.py", "add", tmp]; R.main()
    if gh:
        f = os.path.join(SC, f"gh_batch_x{STAMP}.json"); json.dump(gh, open(f, "w"), indent=1)
        print(f"Greenhouse batch ({len(gh)}): {f}\n  check: python3 pipeline/batchcheck.py {f}\n  launch: MAX_PER_COMPANY=10 SAME_LEVEL_OK=1 python3 tools/apply.py batch {f} --submit --pace 10 25")
    if wd:
        f = os.path.join(SC, f"gh_batch_wdx{STAMP}.json"); json.dump(wd, open(f, "w"), indent=1)
        print(f"Workday batch ({len(wd)}): {f}" + ("  (Workday is paused: run after the pause in blocks.json ends)" if wd_paused else ""))
    print(f"write: {len(new_rows)} new rows ({sum(1 for r in new_rows if r['route'] == 'one_click')} one_click, {sum(1 for r in new_rows if r['route'] == 'bot_hold')} bot_hold)")

if __name__ == "__main__": main()
