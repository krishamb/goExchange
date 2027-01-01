"""smallats.py <tag> [days=7] -> Breezy HR and Pinpoint career sites, read through each company's public job feed (added 2026-12-28).

Boards: smallats_boards.json, a list of {"ats": "breezy"|"pinpoint", "slug", "company"}; an optional "skip": "<why>" keeps a board
in the list without reading it (recruiting firms, defense contractors, ...). No personal data here or in the output.
  Breezy    https://<slug>.breezy.hr/json               title, places, work mode, pay, published_date; no description
  Pinpoint  https://<slug>.pinpointhq.com/postings.json  title, place, work mode, pay, description; no date, no country
Every posting whose title passes harvest.py's title rules and whose place can fit then has its own public page read once for the
JobPosting structured data (datePosted, description, country). Dates: Breezy = the feed's published_date (Breezy moves it when a
posting is published again; when the page's datePosted is before the window, the role goes to sa_<tag>_again.json), Pinpoint = the page's datePosted. A
posting without a date is never kept: it is listed in sa_<tag>_undated.json. Pinpoint lets a site name its offices without a city
("Crystal Building 40 W20th St"): those the screen cannot place are printed as "place not recognised" and listed in
sa_<tag>_unsure.json for a person to read. Pinpoint dates are cached per posting
(harvest/smallats_dates.json), so a daily run re-reads only new postings.

The final screen is harvest.py itself, offline (HARVEST_FROM: no requests): the same title, level, location, pay, window and gate
rules as the other sweeps. Output in <scratchpad>/harvest/: sa_<tag>.json (rows, route "bot"), sa_<tag>_raw.json (every posting
read), sa_<tag>_undated.json, sa_<tag>_boards.json (one status line per board). Read the kept rows by hand before queueing.

Host manners: each host's robots.txt is read before its feed on every run; one request per 2.1 s to all of *.breezy.hr and one per
2.1 s to all of *.pinpointhq.com (one thread each); no cross-host redirects. The first 401 / 403 / 406 / 429 / 503 from a host
pauses that host 1 h in blocks.json (atomic merge) and nothing more is sent to it; a 429 / 503, or a second refusing host, stops
the whole family for the run.
env: SA_SINCE=YYYY-MM-DD (window start instead of days), SA_ATS=breezy|pinpoint, SA_ONLY=slug,slug, SA_BOARDS=<other list.json>,
SA_ADD=1 (merge the boards of SA_BOARDS into smallats_boards.json: those that answered, and with a "skip" note those whose robots.txt
closes the feed), HARVEST_UNLEVELED=1 (as in harvest.py: also titles without a level when the posting itself shows seniority)."""
import datetime, html, json, os, re, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request, urllib.robotparser
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest"); os.makedirs(OUTD, exist_ok=True)
BOARDS_P = os.path.join(HERE, "smallats_boards.json"); BLK = os.path.join(HERE, "blocks.json"); DATES_P = os.path.join(OUTD, "smallats_dates.json")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
FAMILY = {"breezy": "breezy.hr", "pinpoint": "pinpointhq.com"}
FEED = {"breezy": "https://{}.breezy.hr/json", "pinpoint": "https://{}.pinpointhq.com/postings.json"}
POSTING = {"breezy": "https://{}.breezy.hr/p/x", "pinpoint": "https://{}.pinpointhq.com/en/postings/x"}
REFUSALS = (401, 403, 406, 429, 503); GAP = max(2.0, float(os.environ.get("SA_GAP", "2.1")))
LOCK = threading.RLock()

# title and place rules: harvest.py's own expressions, so both files stay in step
_src = open(os.path.join(HERE, "harvest.py")).read(); NS = {"re": re}
for _n in ("ENG", "LEVEL", "NO", "JUNIOR", "NONUS", "USOK", "BAY", "BAY_SURE", "US_CITY"):
    exec(re.search(rf"^{_n} = re\.compile\(.*$", _src, re.M).group(0), NS)
UNLEV = bool(os.environ.get("HARVEST_UNLEVELED"))
NYNJ = re.compile(r"new york|\bnyc\b|brooklyn|manhattan|new jersey|jersey city|hoboken|newark|princeton|(?-i:, ?(?:NY|NJ)\b)", re.I)

def blocks():
    try: return json.load(open(BLK))
    except Exception: return {}
def save_block(key, val):
    with LOCK:
        cur = blocks(); cur[key] = val; tmp = BLK + ".tmp%d" % os.getpid()
        json.dump(cur, open(tmp, "w"), indent=1); os.replace(tmp, BLK)
def paused(h): return time.time() < float((blocks().get(h) or {}).get("until", 0) or 0)
def dump(name, obj):
    p = os.path.join(OUTD, name); json.dump(obj, open(p + ".tmp", "w"), indent=0); os.replace(p + ".tmp", p)
def text(x): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()

class Family:
    """Paced, refusal-aware reader for all hosts of one system."""
    def __init__(self, ats): self.ats, self.dom, self.last, self.refused, self.stop = ats, FAMILY[ats], 0.0, {}, ""
    def get(self, u):
        """-> (status, body); body is None on any failure. status 'paused' / 'stopped' means no request was sent."""
        h = urllib.parse.urlsplit(u).hostname
        if self.stop: return "stopped", None
        if h in self.refused or paused(h) or paused(self.dom): return "paused", None
        w = GAP - (time.time() - self.last)
        if w > 0: time.sleep(w)
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r:
                if urllib.parse.urlsplit(r.geturl()).hostname != h: return "redirected to " + (urllib.parse.urlsplit(r.geturl()).hostname or "?"), None
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in REFUSALS:
                self.refused[h] = e.code; val = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "smallats.py"}
                save_block(h, val)
                if e.code in (429, 503) or len(self.refused) > 1: self.stop = f"{e.code} from {h}"; save_block(self.dom, val)
                print(f"  REFUSED {e.code} {h} - paused 1 h{'; ' + self.dom + ' stopped' if self.stop else ''}", flush=True)
            return e.code, None
        except Exception as e: return type(e).__name__, None
        finally: self.last = time.time()
    def allowed(self, slug):
        """robots.txt of this host allows its feed and posting pages (404 = no rules; unreadable = not allowed)"""
        st, body = self.get(f"https://{slug}.{self.dom}/robots.txt")
        if st in (404, 410): return True, ""
        if body is None: return False, f"robots.txt: {st}"
        rp = urllib.robotparser.RobotFileParser(); rp.parse(body.splitlines())
        bad = [u for u in (FEED[self.ats].format(slug), POSTING[self.ats].format(slug)) if not rp.can_fetch("*", u)]
        return not bad, ("robots.txt disallows " + urllib.parse.urlsplit(bad[0]).path) if bad else ""

def from_breezy(b, d):
    out = []
    for j in d if isinstance(d, list) else []:
        places = [x for x in ([j.get("location")] + list(j.get("locations") or [])) if x]; locs, modes = [], set()
        for x in places:
            c = ((x.get("country") or {}).get("name") or ""); n = x.get("name") or ""
            s = n if (not c or c.lower() in n.lower()) else f"{n}, {c}" if n else c
            if s and s not in locs: locs.append(s)
            lab = ((x.get("remote_details") or {}).get("label") or "") + " " + ((x.get("remote_details") or {}).get("value") or "")
            modes.add("hybrid" if re.search(r"hybrid|in person", lab, re.I) else "remote" if x.get("is_remote") else "")
        wp = "remote" if "remote" in modes else "hybrid" if "hybrid" in modes else ""
        out.append(dict(ats="breezy", board=b["slug"], company=(j.get("company") or {}).get("name") or b.get("company") or b["slug"], title=(j.get("name") or "").strip(),
                        url=(j.get("url") or "").split("?")[0], posted=(j.get("published_date") or "")[:10], ts=None, locs=locs, remote=wp == "remote", wp=wp,
                        emp=(j.get("type") or {}).get("name") or "", pay=j.get("salary") or "", jd="", dept=j.get("department") or ""))
    return out

def from_pinpoint(b, d):
    out = []
    for j in (d.get("data") if isinstance(d, dict) else None) or []:
        l = j.get("location") or {}; locs = []
        for s in (l.get("name"), ", ".join(x for x in (l.get("city"), l.get("province")) if x)):
            if s and s.strip() and s.strip() not in locs: locs.append(s.strip())
        pay = (j.get("compensation") or "") if j.get("compensation_visible", True) else ""
        out.append(dict(ats="pinpoint", board=b["slug"], company=b.get("company") or b["slug"], title=(j.get("title") or "").strip(), url=(j.get("url") or "").split("?")[0],
                        posted="", ts=None, locs=locs, remote=j.get("workplace_type") == "remote", wp=j.get("workplace_type") or "", emp=j.get("employment_type_text") or "", pay=pay,
                        named_only=bool(locs) and not (l.get("city") or l.get("province")),
                        jd=text(" ".join(str(j.get(k) or "") for k in ("description", "key_responsibilities", "skills_knowledge_expertise", "benefits"))),
                        dept=((j.get("job") or {}).get("department") or {}).get("name") or ""))
    return out

def title_ok(t): return bool(NS["ENG"].search(t) and not NS["NO"].search(t) and (NS["LEVEL"].search(t) or (UNLEV and not NS["JUNIOR"].search(t))))
def place_unsure(p):
    """The feed gives an office name without a city, state or country, so no place rule can judge it."""
    s = " / ".join(p["locs"])
    return bool(p.get("named_only")) and not NYNJ.search(s) and not any(NS[n].search(s) for n in ("NONUS", "USOK", "US_CITY", "BAY", "BAY_SURE"))
def place_may_fit(p):
    s = " / ".join(p["locs"])
    if place_unsure(p): return True
    if NS["BAY_SURE"].search(s) or NS["BAY"].search(s) or NYNJ.search(s): return True
    if p["wp"] in ("remote", "") and not (NS["NONUS"].search(s) and not NS["USOK"].search(s) and not NS["US_CITY"].search(s)): return True
    return bool(re.search(r"remote|anywhere|\bvirtual\b|\bwork(?:ing)?[\s-]*(?:at|from)[\s-]*home\b|\bhome[\s-]based\b|\btele-?(?:commut|work)\w*|\bnationwide\b|\bwfh\b|\bany (?:us |u\.s\. )?(?:city|state|location)\b", s, re.I)) and not NS["NONUS"].search(s)

def jsonld(page):
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page or "", re.S):
        try: d = json.loads(m.group(1))
        except Exception: continue
        for x in d if isinstance(d, list) else [d]:
            if isinstance(x, dict) and x.get("@type") == "JobPosting": return x
    m = re.search(r'"datePosted"\s*:\s*"(\d{4}-\d\d-\d\d)', page or "")   # some pages carry JSON-LD that does not parse: still take its date
    return {"datePosted": m.group(1)} if m else {}

def enrich(f, p, dates):
    """Read the posting's own page: date, description, country, pay. -> False when the page could not be read."""
    st, page = f.get(p["url"])
    if page is None: p["page"] = str(st); return False
    x = jsonld(page); p["page"] = "ok"; p["page_date"] = str(x.get("datePosted") or "")[:10]
    body = text(re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", " ", page))
    p["jd"] = max((p["jd"], text(x.get("description")), body), key=len)[:20000]
    a = x.get("applicantLocationRequirements") or []; a = a if isinstance(a, list) else [a]
    q = x.get("jobLocation") or []; q = q if isinstance(q, list) else [q]
    p["countries"] = sorted({str(c.get("name")) for c in a if isinstance(c, dict) and c.get("name")} | {str((z.get("address") or {}).get("addressCountry")) for z in q if isinstance(z, dict) and (z.get("address") or {}).get("addressCountry")})
    if p["ats"] == "pinpoint":
        p["posted"] = p["page_date"]
        if p["page_date"]:
            with LOCK: dates[p["url"]] = p["page_date"]
        if any(re.fullmatch(r"(?i)us|usa|united states.*", c) for c in p["countries"]) and not NS["USOK"].search(" ".join(p["locs"])): p["locs"].append("United States")
    bs = (x.get("baseSalary") or {}); v = bs.get("value") if isinstance(bs, dict) else None
    if not p["pay"] and isinstance(v, dict) and (v.get("maxValue") or v.get("value")):
        p["pay"] = "$%s - $%s %s" % (v.get("minValue") or v.get("value"), v.get("maxValue") or v.get("value"), v.get("unitText") or "") if bs.get("currency") in (None, "USD") else f"{bs.get('currency')} {v.get('minValue')} - {v.get('maxValue')}"
    if not p["pay"]:   # the pay range written in the text
        p["pay"] = " ".join(re.findall(r"\$\s?[\d,]+(?:\.\d+)?\s*[kK]?\s*(?:-|\u2013|\u2014|to)\s*\$?\s?[\d,]+(?:\.\d+)?\s*[kK]?", p["jd"]))[:120]
    return True

def run_family(ats, boards, since, posts, status, dates):
    f = Family(ats)
    for b in boards:
        slug = b["slug"]; st = {"ats": ats, "slug": slug, "company": b.get("company") or slug}; n0 = time.time()
        ok, why = f.allowed(slug)
        if not ok: st["status"] = why; status.append(st); print(f"  {ats}/{slug}: {why}", flush=True); continue
        code, body = f.get(FEED[ats].format(slug))
        try: d = json.loads(body) if body is not None else None
        except Exception: d = None; code = f"{code}, not JSON"
        if d is None: st["status"] = f"feed: {code}"; status.append(st); print(f"  {ats}/{slug}: feed {code}", flush=True); continue
        rows = (from_breezy if ats == "breezy" else from_pinpoint)(b, d)
        if ats == "breezy" and rows: st["company"] = rows[0]["company"]
        cand = [p for p in rows if title_ok(p["title"]) and place_may_fit(p)]
        if ats == "breezy": need = [p for p in cand if not p["posted"] or p["posted"] >= since]
        else:
            for p in cand: p["posted"] = dates.get(p["url"], "")
            need = [p for p in cand if not p["posted"] or p["posted"] >= since]
        for p in need:
            p["unsure"] = place_unsure(p); enrich(f, p, dates)
        for p in rows:
            if p["posted"]: p["ts"] = datetime.datetime.strptime(p["posted"], "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc).timestamp()
            p["cand"] = p in cand
        posts.extend(rows); st.update(status="ok", postings=len(rows), titles=len(cand), read=len(need), fresh=sum(1 for p in cand if p["posted"] >= since)); status.append(st)
        print(f"  {ats}/{slug}: {len(rows)} postings, {len(cand)} title fits, {st['fresh']} since {since} ({time.time() - n0:.0f} s)", flush=True)
        with LOCK: dump(f"sa_{TAG}_raw.json", posts); dump(f"sa_{TAG}_boards.json", status); dump("smallats_dates.json", dates)   # partial results survive a restart
    if f.refused: print(f"  {ats} refused: {f.refused}{' - family stopped' if f.stop else ''}", flush=True)
    return f

if __name__ == "__main__":
    TAG = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7
    today = datetime.datetime.now(datetime.timezone.utc).date()
    SINCE = os.environ.get("SA_SINCE") or (today - datetime.timedelta(days=DAYS)).isoformat()
    alt = os.environ.get("SA_BOARDS"); allb = json.load(open(alt or BOARDS_P)); only = {x for x in os.environ.get("SA_ONLY", "").split(",") if x}
    todo = [b for b in allb if not b.get("skip") and (not only or b["slug"] in only) and b["ats"] in (os.environ.get("SA_ATS") or "breezy,pinpoint").split(",")]
    try: dates = json.load(open(DATES_P))
    except Exception: dates = {}
    posts, status = [], []; fams = {}
    def go(a): fams[a] = run_family(a, [b for b in todo if b["ats"] == a], SINCE, posts, status, dates)
    th = [threading.Thread(target=go, args=(a,)) for a in FAMILY]; [t.start() for t in th]; [t.join() for t in th]
    dump(f"sa_{TAG}_raw.json", posts); dump(f"sa_{TAG}_boards.json", status); dump("smallats_dates.json", dates)
    undated = [p for p in posts if p.get("cand") and not p["posted"]]; dump(f"sa_{TAG}_undated.json", undated)
    live = [s for s in status if s["status"] == "ok"]
    print(f"smallats {TAG}: since {SINCE} | boards asked {len(todo)} | read { {a: sum(1 for s in live if s['ats'] == a) for a in FAMILY} } | postings { {a: sum(1 for p in posts if p['ats'] == a) for a in FAMILY} } | "
          f"title and place fits {sum(1 for p in posts if p.get('cand'))}, of them undated {len(undated)} | refused { {h: c for f in fams.values() for h, c in f.refused.items()} }", flush=True)
    if alt and os.environ.get("SA_ADD"):
        cur = json.load(open(BOARDS_P)) if os.path.exists(BOARDS_P) else []; have = {(b["ats"], b["slug"]) for b in cur}
        new = [{"ats": s["ats"], "slug": s["slug"], "company": s["company"]} for s in live] + [b for b in allb if b.get("skip")]
        new += [{"ats": s["ats"], "slug": s["slug"], "company": s["company"], "skip": f"robots.txt closes the feed ({today})"} for s in status if s["status"].startswith("robots.txt disallows")]
        new = [b for b in new if (b["ats"], b["slug"]) not in have]
        cur = sorted(cur + new, key=lambda b: (b["ats"], b["slug"])); json.dump(cur, open(BOARDS_P + ".tmp", "w"), indent=0, ensure_ascii=False); os.replace(BOARDS_P + ".tmp", BOARDS_P)
        print(f"  smallats_boards.json: +{len(new)} -> {len(cur)}")
    # final screen, offline: harvest.py's rules and gates on the postings inside the window
    p1 = os.path.join(OUTD, f"sa_{TAG}_screen.json"); json.dump([p for p in posts if p["ts"] and p["posted"] >= SINCE], open(p1, "w"))
    env = dict(os.environ, HARVEST_FROM=p1); env.setdefault("GATES_NO_CAP", "1")
    r = subprocess.run([sys.executable, os.path.join(HERE, "harvest.py"), f"sas{TAG}", "%.3f" % ((datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(SINCE).replace(tzinfo=datetime.timezone.utc)).total_seconds() / 86400 + 0.01), "greenhouse"],
                       env=env, cwd=HERE, capture_output=True, text=True)
    for ln in (r.stdout or "").splitlines():
        if ln.startswith("harvest "): print(ln.replace("harvest ", "screen ", 1)[:900])
    if r.returncode: print("  screen failed:", (r.stderr or "")[-600:])
    kp = os.path.join(OUTD, f"sas{TAG}.json"); kept = json.load(open(kp)) if os.path.exists(kp) and not r.returncode else []
    import gates as g
    rank = {"exec": 0, "director": 1, "manager": 2, "staff": 3, "senior": 4}
    rows = [{"route": "bot", "ats": j["ats"], "company": j["company"], "title": j["title"], "url": j["url"], "location": " / ".join(j["locs"]) + (f" ({j['wp']})" if j["wp"] else ""),
             "pay": j.get("pay") or "", "posted": j["posted"], "level": g.level(j["title"]),
             "note": "; ".join(x for x in (j.get("why_loc"), "posting page says first posted " + j["page_date"] if j.get("page_date") and j["page_date"] < SINCE else "", "countries " + ", ".join(j["countries"]) if j.get("countries") else "") if x)} for j in kept]
    # Breezy moves published_date when an old posting is published again; the posting page keeps its first day. Such a role is old by the
    # applicant's 7-day rule (Bitdeer 2026-12-28: feed said today, page said Sept 11): list it apart, never among the kept rows.
    again = [x for x in rows if "posting page says first posted " in x["note"]]; rows = [x for x in rows if x not in again]; dump(f"sa_{TAG}_again.json", again)
    for x in again: print("  published again, left out:", x["company"], "|", x["title"], "| feed", x["posted"], "|", x["note"][x["note"].index("posting page says"):][:44], flush=True)
    rows.sort(key=lambda x: (rank.get(x["level"], 9), x["posted"])); dump(f"sa_{TAG}.json", rows)
    got = {x["url"] for x in rows}
    unsure = [{k: p.get(k) for k in ("ats", "company", "title", "url", "locs", "wp", "pay", "posted", "countries")} for p in posts if p.get("unsure") and p["posted"] >= SINCE and p["url"] not in got
              and (not p.get("countries") or any(re.fullmatch(r"(?i)us|usa|united states.*", c) for c in p["countries"]))]
    dump(f"sa_{TAG}_unsure.json", unsure)
    print(f"smallats {TAG}: kept {len(rows)}, place not recognised {len(unsure)}")
    for x in unsure: print(f"  place not recognised, read by hand: {x['posted']} | {x['company']} | {x['title']} | {' / '.join(x['locs'])} ({x['wp']}) | {x['pay']} | {x['url']}")
    for x in rows: print(f"  {x['posted']} | {x['ats']} | {x['company'][:24]:24} | {x['title'][:60]:60} | {x['location'][:50]:50} | {x['pay'][:30]:30} | {x['url']}")
