"""mkqueue.py <tag> <file with posting addresses, one per line | address ...>  -> ready batches for the bots (added 2027-01-01, for days with many new postings).

Each address is looked up in the sweeps' saved raw files (offline, newest first). Per posting: gates check and number of earlier applications, resume by title (leadership and engineering managers
-> exec, everything else -> main), place class (remote us / bay / bay hybrid / ny-hybrid), top of the posted pay, tag in the form the bots and record_bot.py use, "src": "company-site" on Greenhouse.
Writes gh_batch_<tag>.json, wd_batch_<tag>.json, orc_batch_<tag>.json, bz_batch_<tag>.json (only those that are needed), cand_<tag>.json (Ashby / Lever: candidates for rows_ingest.py) and
other_<tag>.json (systems without a bot) into the scratchpad and prints the requirement part of every posting (MQ_CHARS, default 900): read it before anything is sent. This tool sends nothing.
Still by hand: an own "why" text, the employer's true posting day where the source re-dates, old Workday accounts (Gmail search is printed), the office wording of New York roles."""
import glob, html, json, os, re, sys, time, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ.setdefault("GATES_NO_CAP", "1")
import gates as g, rows as R
SC = R.SC; H = os.path.join(SC, "harvest"); N = int(os.environ.get("MQ_CHARS") or 900); LIMIT = int(os.environ.get("GATES_LIMIT") or 2)
src = open(os.path.join(HERE, "harvest.py")).read(); BAY = eval(re.search(r"^BAY = (re\.compile\(.*\))$", src, re.M).group(1))
NY = re.compile(r"new york|\bnyc\b|brooklyn|manhattan|long island city|\bqueens\b|(?-i:\bNY\b)", re.I); NJ = re.compile(r"new jersey|jersey city|hoboken|(?-i:\bNJ\b)", re.I)
EXEC = re.compile(r"\b(cto|cio|cpo|cdo|chief|vp|svp|evp|avp|vice president|head|director|manager|tlm|general manager)\b", re.I)
clean = lambda t: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(str(t or ""))))).strip()
ident = lambda u: (re.findall(r"[0-9a-f]{8}-[0-9a-f-]{27}|[A-Z]{1,4}-?\d{4,}|\d{5,}", u) or [u])[-1]
def find(urls):
    want = {ident(u): u for u in urls}; hit = {}
    for f in sorted((f for f in glob.glob(H + "/*raw*.json") if time.time() - os.path.getmtime(f) < 9 * 86400), key=os.path.getmtime, reverse=True):
        if len(hit) == len(want): break
        try: s = open(f, errors="ignore").read()
        except OSError: continue
        w = [i for i in want if i not in hit and i in s]
        if not w: continue
        try: D = json.loads(s)
        except ValueError: continue
        del s
        for x in (D.values() if isinstance(D, dict) else D):
            if not isinstance(x, dict): continue
            for i in w:
                if re.search(rf"(?<![0-9A-Za-z]){re.escape(i)}(?![0-9A-Za-z])", str(x.get("url") or "")) and system(str(x.get("url"))) == system(want[i]) and (i not in hit or len(str(x.get("jd") or "")) > len(str(hit[i].get("jd") or ""))): hit[i] = x
        del D
    return {want[i]: hit.get(i) for i in want}
def top(pay):
    v = []
    for a, k in re.findall(r"\$?\s?(\d[\d,]*(?:\.\d+)?)\s*([kK])?", str(pay or "")):
        n = float(a.replace(",", "")) * (1000 if k else 1)
        if 50_000 <= n <= 2_000_000: v.append(int(n))
    return max(v) if v else 0
def place(x):
    l = " / ".join(map(str, x.get("locs") or [])) if isinstance(x.get("locs"), list) else str(x.get("locs") or ""); wp = str(x.get("wp") or ""); jd = clean(x.get("jd"))
    hyb = bool(re.search("hybrid", wp + " " + l, re.I)) or g.hybrid_stated(jd) if hasattr(g, "hybrid_stated") else bool(re.search("hybrid", wp + " " + l, re.I))
    if re.search("remote", wp, re.I) or (x.get("remote") and not re.search("hybrid|on-?site", wp, re.I)) or re.search(r"\bremote\b", l, re.I): return "remote us", l
    if BAY.search(l.lower()): return ("bay hybrid" if hyb else "bay"), l
    if NY.search(l): return "ny-hybrid", l
    if NJ.search(l): return "nj", l
    return "?", l
def system(u):
    for k, p in (("greenhouse", r"greenhouse\.io|gh_jid="), ("workday", r"myworkday(?:jobs|site)\.com"), ("oraclecloud", r"oraclecloud\.com"), ("breezy", r"breezy\.hr"), ("ashby", r"ashbyhq\.com"), ("lever", r"lever\.co")):
        if re.search(p, u, re.I): return k
    return "other"
def tag_of(k, u, x):
    i = ident(u); c = re.sub(r"[^a-z0-9]", "", str(x.get("company") or "").lower())[:20]
    if k == "greenhouse":
        m = re.search(r"greenhouse\.io/([^/?#]+)/jobs/(\d+)", u); b = (m.group(1) if m else str(x.get("board") or c)); return f"{b}_{m.group(2) if m else i}"
    if k == "workday": return f"wd_{urllib.parse.urlsplit(u).netloc.split('.')[0]}_{re.split(r'[_/]', u.rstrip('/').split('?')[0])[-1]}"
    return {"oraclecloud": "orc", "breezy": "bz"}.get(k, k) + f"_{c}_{i}"
if __name__ == "__main__":
    tag = sys.argv[1]; U = []
    for a in sys.argv[2:]: U += [l.strip() for l in open(a) if l.strip().startswith("http")] if os.path.exists(a) else [a]
    F = find(U); Q = {}; rows = {str(r.get("url")).split("?")[0]: r["id"] for r in R.load()}
    for n, u in enumerate(U, 1):
        x = F.get(u)
        if not x: print(f"\n{n}. NOT FOUND in the saved postings: {u}"); continue
        co, ti = str(x.get("company") or ""), clean(x.get("title")); k = system(u); ok, why = g.allow(co, ti, u)[:2]; p = g.prior(co); wh, loc = place(x); mx = top(x.get("pay")); jd = clean(x.get("jd"))
        day = time.strftime("%Y-%m-%d", time.gmtime(float(x.get("ts") or 0) - 8 * 3600)) if x.get("ts") else "?"
        print(f"\n{n}. {co} | {ti} | {loc[:60]} | {x.get('wp') or ''} | {str(x.get('pay') or '-')[:40]} | posted {day} | {k} | earlier applications {p['count']}" + ("" if ok else f" | OUT: {why}") + (" | OUT: company limit" if ok and p["count"] >= LIMIT else ""))
        m = re.search(r"(What [Yy]ou.{0,12}([Bb]ring|[Nn]eed|[Hh]ave)|Requirements|(?:[A-Z]\w+ )?Qualifications|REQUIREMENTS|QUALIFICATIONS|Who [Yy]ou [Aa]re|You [Hh]ave|Must[- ][Hh]ave|About [Yy]ou\b|What [Ww]e.re [Ll]ooking [Ff]or|You [Mm]ight [Bb]e|You.ll [Bb]ring)", jd[200:]) or re.search(r"(?i)(requirements|qualifications|you have|looking for|experience (?:with|in))", jd[200:]); i = m.start() + 200 if m else 0
        print("   ABOUT:", jd[:260]); print("   ASKS :", jd[i:i + N])
        if not ok or p["count"] >= LIMIT: continue
        if co == co.lower() or co.replace(" ", "").lower() == str(x.get("board") or "").lower(): print("   NAME : this is the board's name; put the employer's real name into the batch")
        if k == "workday": print(f"   Gmail first: in:anywhere (from:{urllib.parse.urlsplit(u).netloc.split('.')[0]}@otp.workday.com OR from:{urllib.parse.urlsplit(u).netloc.split('.')[0]}@myworkday.com)")
        it = {"ats": k, "url": u, "tag": tag_of(k, u, x), "company": co, "title": ti, "loc": loc, "where": wh, "resume": "exec" if EXEC.search(ti) and not re.search(r"architect", ti, re.I) else "main"}
        if mx: it["pay_max"] = mx
        if k == "greenhouse": it["src"] = "company-site"
        if rows.get(u.split("?")[0]): it["row"] = rows[u.split("?")[0]]
        if k in ("ashby", "lever", "other"): it = {"company": co, "title": ti, "url": u, "apply_url": u, "ats": k, "location": loc, "workplace": str(x.get("wp") or ""), "pay": str(x.get("pay") or ""), "posted": day, "note": f"Posted {day} (employer's board); {loc}; {x.get('pay') or 'pay not stated'}."}
        Q.setdefault({"greenhouse": "gh_batch", "workday": "wd_batch", "oraclecloud": "orc_batch", "breezy": "bz_batch", "other": "other"}.get(k, "cand"), []).append(it)
        print("   ITEM :", json.dumps({a: b for a, b in it.items() if a not in ("url", "apply_url", "note")}, ensure_ascii=False)[:330])
    for k, L in Q.items():
        f = os.path.join(SC, f"{k}_{tag}.json")
        if os.path.exists(f): print("exists already, not overwritten:", f); continue
        json.dump(L, open(f, "w"), indent=1, ensure_ascii=False); os.chmod(f, 0o600); print(f"\n{len(L)} -> {f}")
