"""thclean.py <raw in> <raw out> [days=7]: takes out of a TOPHEADS raw file the roles that are really older than the window (offline).
TOPHEADS' "posted" day is often the day it first saw a role: compared with the true days known here it was right for about half of the roles (2026-12-30: 156 of this week's, 65 of them more than
10 days older). True day, best first: the newest hourly sweep's own date (Ashby, Lever: same posting id), the Greenhouse job number, the SuccessFactors / SmartRecruiters / Radancy number, the
Workday requisition number seen here before. A role without any of these stays: read the employer's own posting before believing its day (or its title: "Product Marketing" was once listed as
"Product Management")."""
import collections, glob, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); os.environ.setdefault("GATES_NO_CAP", "1"); import sfdate
H = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest"; ID = re.compile(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{22})")
D = json.load(open(sys.argv[1])); DAYS = float(sys.argv[3]) if len(sys.argv) > 3 else 7; CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400 + 8 * 3600; c = collections.Counter(); out = []
want = {m[1] for x in D if (m := ID.search(x["url"]))}; own = {}
if want:
    for f in sorted(glob.glob(H + "/a1[0-9]*_raw.json"), key=os.path.getmtime, reverse=True)[:2]:
        try: S = json.load(open(f))
        except (OSError, ValueError): continue
        for x in S:
            m = ID.search(x["url"])
            if m and m[1] in want and x.get("ts"): own.setdefault(m[1], x["ts"])
        del S; break
K = None
for x in D:
    m = ID.search(x["url"]); t = own.get(m[1]) if m else None; why = ""
    if t: why = "own sweep"; old = t < CUT; x["ts"] = t
    else:
        a = sfdate.gh_age(x["url"]) or sfdate.age(x["url"]); old = bool(a and a < CUT - 10 * 86400); why = "job number"
        if not a and "myworkdayjobs.com" in x["url"]:
            if K is None: K = sfdate.known()
            n = sfdate.reqno(x["url"]); import gates as g; d = K.get((g.key(x["company"]), n)) if n else None; why = "seen before"
            old = bool(d and time.mktime(time.strptime(d, "%Y-%m-%d")) < CUT - 86400)
    if old: c["older: " + why] += 1; continue
    if re.fullmatch(r"(?i)\s*(us|usa|u\.s\.a?\.?|united states( of america)?|nationwide)\s*", ";".join(x["locs"])): x["remote"] = True; x["wp"] = "remote"
    out.append(x)
json.dump(out, open(sys.argv[2], "w")); print(f"thclean: {len(D)} roles, {len(out)} stay", dict(c))
