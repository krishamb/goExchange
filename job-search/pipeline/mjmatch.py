"""mjmatch.py index | mjmatch.py <kept.json> ... -> what roles found through Dice's / ZipRecruiter's official search (mcpjobs.py) really are (added 2026-12-31).

  index          builds harvest/own_index.json from the raw files of the last 4 days: every posting read at an employer's own board (company, board, title, first day, link, system, place, pay). One file at a time (memory); ~20 s.
  <kept.json>    one line per role: FRESH (the employer's own posting, first day inside the 7 days) | unknown (employer on none of my boards: look it up) | co-known (employer known, title not seen there) | undated |
                 OLD (the employer posted it before the window; the job site only shows it as new) | judged (in reviewed_out.json) | agency (staffing / recruiting firm) | limit (gate).
SHOW=FRESH,unknown,co-known,undated (default) chooses what is printed; everything is in harvest/mjmatch_last.json."""
import collections, gc, glob, json, os, re, sys, time
os.environ.setdefault("GATES_NO_CAP", "1"); HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g
H = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; IDX = H + "own_index.json"
DAYS = 7; _pt = time.time() - 8 * 3600; CUT = float(os.environ.get("CUT") or (int(_pt // 86400) - DAYS) * 86400 + 8 * 3600)   # start of the Pacific day seven days ago
SKIP = ("oi_", "mj_", "mjt", "ni_", "ld_", "dj_", "rfj_", "tgf_", "faj", "jts_", "jt_", "th_", "re_", "tl", "weekall", "audit")   # job sites and lists, not employers' own boards
AGENCY = re.compile(r"(?i)\b(staffing|recruit\w*|talent|divihn|inoptra|marquam|nic info|protos it|purple drive|redrouthu|relanto|scelint|tekleaders|winwire|hr pundits|gtech|gac solutions|enxra|american unit|avancer|coforge|arch systems|"
                    r"stellar (it|services)|datamatics|photon|fusion global|smallarc|techwave|confiz|itbms|enexus|scalable systems|ibotix|zion cloud|jubilant|kumospace|morgan pinnacle|genius business|deepsync|f/k/a)\b")
STOP = set("inc llc ltd corp corporation co company the group holdings technologies technology labs lab ai io hq careers usa us international global services solutions systems software health na lp llp plc of and".split())
def words(s): return re.sub(r"[^a-z0-9 ]", " ", (s or "").lower().replace("&", " and ")).split()
def cn(s): w = words(s); return "".join([x for x in w if x not in STOP] or w)
_off = set("the of and a an for in to at remote hybrid us usa new york san francisco ny ca i ii".split())
def tok(t): return {w for w in re.sub(r"[^a-z0-9+#]", " ", t.lower()).split() if w not in _off}
def sim(a, b): a, b = tok(a), tok(b); return len(a & b) / max(1, (len(a) * len(b)) ** .5)
def index():
    now, out = time.time(), {}; F = [f for f in glob.glob(H + "*_raw.json") if now - os.path.getmtime(f) < 4.2 * 86400 and not os.path.basename(f).startswith(SKIP)]
    hourly = [f for f in F if re.match(r"a\d{4}\w*_raw", os.path.basename(f))]; F = sorted([f for f in F if f not in hourly] + sorted(hourly, key=os.path.getmtime)[-1:], key=os.path.getmtime)
    for f in F:
        try: R = json.load(open(f))
        except Exception: continue
        for x in R if isinstance(R, list) else []:
            if isinstance(x, dict) and x.get("url") and x.get("title") and "jobgether.com" not in x["url"]: out[x["url"]] = (x.get("company") or "", x.get("board") or "", x["title"], int(x.get("ts") or 0), x["url"], x.get("ats") or "", "; ".join(x.get("locs") or [])[:80], (x.get("pay") or "")[:40])
        del R; gc.collect()
    json.dump(list(out.values()), open(IDX + ".tmp", "w")); os.replace(IDX + ".tmp", IDX); print(f"own_index.json: {len(out)} postings from {len(F)} files, {time.time() - now:.0f} s")
def main(files):
    I = json.load(open(IDX)); BY, BT = collections.defaultdict(list), collections.defaultdict(list); nt = lambda t: " ".join(sorted(tok(t)))
    for r in I:
        for k in {cn(r[0]), cn(r[1])}: len(k) > 2 and BY[k].append(r)
        BT[nt(r[2])].append(r)
    def loose(c, t):   # another spelling of the company ("One Footprint Inc." = board footprint): same title, and a word of the name in the board's name
        W = [w for w in words(c) if len(w) >= 5 and w not in STOP]; return [r for r in BT.get(nt(t), []) if any(w in cn(r[0]) or w in cn(r[1]) for w in W) or (len(cn(r[1])) >= 5 and cn(r[1]) in cn(c))]
    rev = json.load(open(os.path.join(HERE, "reviewed_out.json"))); flat = lambda t: re.sub(r"\W+", " ", (t or "").lower()).strip(); RV = {(cn(v.get("company")), flat(v.get("title"))) for v in rev.values() if isinstance(v, dict)} | {(None, u) for u in rev}
    out = []
    for x in [x for f in files if os.path.exists(f) for x in json.load(open(f))]:
        k = cn(x["company"]); ok, why = g.allow(x["company"], x["title"])[:2]; C = BY.get(k, [])
        if not any(sim(x["title"], r[2]) >= .74 for r in C): C = loose(x["company"], x["title"]) or C
        best = max(C, key=lambda r: (round(sim(x["title"], r[2]), 2), r[3]), default=None); s = sim(x["title"], best[2]) if best else 0; hit = best and s >= .74
        st = ("limit" if not ok else "judged" if (k, flat(x["title"])) in RV or (None, x.get("url")) in RV or (hit and (None, best[4]) in RV) else "agency" if AGENCY.search(x["company"]) else
              "OLD" if hit and best[3] and best[3] < CUT else "FRESH" if hit and best[3] >= CUT else "undated" if hit else "co-known" if C else "unknown")
        out.append(dict(st=st, why=why, company=x["company"], title=x["title"], pay=x.get("pay") or "", loc="; ".join(x.get("locs") or [x.get("location") or ""]), day=time.strftime("%m-%d", time.gmtime((x.get("ts") or 0) - 8 * 3600)) if x.get("ts") else str(x.get("posted"))[:10],
                        url=x.get("url"), own=best if best and s >= .5 else None, sim=round(s, 2)))
    O = ["FRESH", "unknown", "co-known", "undated", "OLD", "judged", "agency", "limit"]; out.sort(key=lambda r: (O.index(r["st"]), g.key(r["company"]))); json.dump(out, open(H + "mjmatch_last.json", "w"), indent=1)
    print("Dice / ZipRecruiter:", dict(collections.Counter(r["st"] for r in out)))
    for r in out:
        if r["st"] in os.environ.get("SHOW", "FRESH,unknown,co-known,undated").split(","):
            o = r["own"]; print(f"{r['st']:8} | {r['day']} | {r['company'][:28]:28} | {r['title'][:66]:66} | {r['loc'][:30]:30} | {r['pay'][:21]:21} | " + (f"own {time.strftime('%m-%d', time.gmtime(o[3] - 8 * 3600)) if o[3] else '?'} {r['sim']:.2f} {o[2][:36]} {o[4][:90]}" if o else (r["url"] or "")[:90]))
if __name__ == "__main__": index() if sys.argv[1:2] == ["index"] else main(sys.argv[1:])
