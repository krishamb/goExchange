"""company_list.py <names.txt> <tag> [days=14] -> screen an applicant-named company list against the saved board sweeps
(added 2026-12-09 for the applicant's AI-healthcare and AI-insurance lists: "Keep applying, we need to reach 100").

No requests. For each company name (one per line; text after " - " or " (" is ignored) it finds the company's board in
boards.json (Ashby / Lever / Greenhouse slug match on the normalised name, with or without a trailing ai / health / hq /
insurance / labs / inc), then lists that board's postings from the newest saved sweeps (<scratchpad>/harvest/*_raw.json:
the hourly Ashby + Lever sweep and the last full Greenhouse sweep) that pass the standing rules:
  - posted in the last <days> days (employer publish / update time in the sweep),
  - remote US or SF Bay Area (harvest.py loc_ok),
  - an engineering title at senior level or above, or engineering leadership (harvest.py ENG / LEVEL / NO rules),
  - stated pay maximum >= $180K or unstated,
  - gates.allow with GATES_NO_CAP=1 (never-apply list, interviewing, rejected for that role, same role applied / listed).
Output: <scratchpad>/harvest/cl_<tag>.json = {"rows": [rows_ingest candidates], "no_board": [...], "checked": {...}} and a
printed summary per company (why nothing qualified). Companies with no known board need a board search."""
import glob, json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
os.environ.setdefault("GATES_NO_CAP", "1")
import gates as g
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
src_names, tag = sys.argv[1], sys.argv[2]
days = float(sys.argv[3]) if len(sys.argv) > 3 else 14
hsrc = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "NONUS", "USOK", "BAY", "BAY_SURE", "US_CITY", "STAFF", "FRONTIER", "FIN", "EAST"):
    m = re.search(rf"^{nm} = re\.compile\(.*\)$", hsrc, re.M)
    if m: exec(m.group(0), ns)
exec(hsrc[hsrc.index("def loc_ok("):hsrc.index("STAFF = re.compile(")], ns)
loc_ok = ns["loc_ok"]
LEAD = re.compile(r"\b(cto|chief technology|vp|vice president|head of|director|engineering manager|manager, (software )?engineering|"
                  r"tech(nical)? lead|lead (software )?engineer|staff|principal|senior|sr\.?|architect|member of technical staff|founding)\b", re.I)
ENGW = re.compile(r"engineer|engineering|architect|developer|machine learning|\bml\b|\bai\b|software|platform|infrastructure|data scien|"
                  r"technical staff|\bcto\b|chief technology", re.I)
NOT = re.compile(r"sales engineer|solutions? engineer|support engineer|customer success|account|recruit|marketing|designer|"
                 r"product manager|program manager|\bit\b|information technology|security operations|clinical|medical director|"
                 r"therapist|nurse|actuar|underwrit(er|ing) (assistant|analyst)|claims (adjuster|specialist)|intern\b|contract\b", re.I)
JUNIOR = re.compile(r"\b(junior|jr\.?|associate|entry|new grad|graduate)\b|\b(engineer|developer) (i|ii|iii|iv)\b|\b[1-4]\b$", re.I)

def norm(s): return re.sub(r"[^a-z0-9]", "", (s or "").lower())
def pay_max(p):
    nums = [float(x.replace(",", "")) * (1000 if k.lower() == "k" else 1) for x, k in re.findall(r"\$?\s?(\d[\d,]*(?:\.\d+)?)\s*([kK]?)", p or "")]
    nums = [n for n in nums if n >= 1000]
    return max(nums) if nums else None

names = []
for line in open(src_names):
    line = re.sub(r"^\s*\d+[.)]\s*", "", line.strip())
    if not line: continue
    line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)            # markdown links -> text
    nm = re.split(r"\s+-\s+|\s+\(", line)[0].strip()
    if nm: names.append(nm)
B = json.load(open(os.path.join(HERE, "boards.json")))
SUFFIX = ("", "ai", "health", "hq", "insurance", "insure", "labs", "inc", "co", "app", "group", "technologies", "tech")
def boards_for(nm):
    base = norm(re.sub(r"\b(ai|inc|llc|insurance|health|labs|group|company|co)\b", " ", nm, flags=re.I)) or norm(nm)
    keys = {norm(nm)} | {base + s for s in SUFFIX} | {"get" + base, "join" + base, "with" + base, "try" + base}
    return [(a, b) for a, lst in B.items() for b in lst if norm(b) in keys]
raws = {}
for p in sorted(glob.glob(os.path.join(SC, "harvest", "*_raw.json")), key=os.path.getmtime, reverse=True):
    if os.path.getsize(p) < 5_000_000 or len(raws) >= 3: continue
    # sweep files are named by family (a* = Ashby + Lever, h* = Greenhouse): load only a file that can add a missing ATS
    if os.path.basename(p)[0] == "a" and {"ashby", "lever"} <= set(raws): continue
    if os.path.basename(p)[0] == "h" and "greenhouse" in raws: continue
    try: d = json.load(open(p))
    except Exception: continue
    for a in {j.get("ats") for j in d} - set(raws): raws[a] = (os.path.basename(p), [j for j in d if j.get("ats") == a])
idx = {}
for a, (_, js) in raws.items():
    for j in js: idx.setdefault((a, (j.get("board") or "").lower()), []).append(j)
cut = time.time() - days * 86400
rows, no_board, checked = [], [], {}
for nm in names:
    bs = boards_for(nm)
    if not bs: no_board.append(nm); print(f"{nm:34} | no known board"); continue
    why = {}
    for a, b in bs:
        for j in idx.get((a, b.lower()), []):
            t = j.get("title") or ""
            if not (ENGW.search(t) and LEAD.search(t)) or NOT.search(t) or JUNIOR.search(t): why["title"] = why.get("title", 0) + 1; continue
            if float(j.get("ts") or 0) < cut: why["older than %g days" % days] = why.get("older than %g days" % days, 0) + 1; continue
            locs = j.get("locs") or []
            if isinstance(locs, str): locs = [locs]
            ok, where = loc_ok(locs, j.get("remote") in (True, "True", "true", 1), j.get("wp") or "")
            if not ok: why["location: " + where] = why.get("location: " + where, 0) + 1; continue
            pm = pay_max(j.get("pay") or "")
            if pm and pm < 180000: why["pay below $180K"] = why.get("pay below $180K", 0) + 1; continue
            co = nm
            okg, wg = g.allow(co, t, j.get("url") or "")
            if not okg: why["gate: " + wg] = why.get("gate: " + wg, 0) + 1; continue
            rows.append({"company": co, "title": t.strip(), "url": j.get("url"), "ats": a, "location": ", ".join(locs)[:120], "workplace": j.get("wp") or "",
                         "pay": j.get("pay") or "", "posted": time.strftime("%Y-%m-%d", time.gmtime(float(j.get("ts") or 0))),
                         "note": f"Applicant-named list ({tag}): {nm} board {a}:{b}; employer date from the saved sweep {raws[a][0]}."})
    checked[nm] = {"boards": [f"{a}:{b}" for a, b in bs], "dropped": why, "kept": sum(1 for r in rows if r["company"] == nm)}
    print(f"{nm:34} | {', '.join(f'{a}:{b}' for a, b in bs):40} | kept {checked[nm]['kept']} | {why}")
json.dump({"rows": rows, "no_board": no_board, "checked": checked, "sweeps": {a: v[0] for a, v in raws.items()}}, open(os.path.join(SC, "harvest", f"cl_{tag}.json"), "w"), indent=1)
print(f"company_list {tag}: {len(names)} companies | {len(rows)} roles kept | {len(no_board)} with no known board: {', '.join(no_board)}")
