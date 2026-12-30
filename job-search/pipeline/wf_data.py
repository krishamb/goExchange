"""wf_data.py -> ../ashby_fill/wf_data.js: the rules and company gates the Wellfound Click Run (wellfound.js) needs (added 2026-12-02).

The applicant's Wellfound run happens in their own signed-in Chrome, so the browser needs the same screening the cloud
sweeps use: harvest.py's title / location regexes, the leadership-title pattern (builtin.py BI_LEAD), the never-apply
list, rejected and interviewing companies, and per company the roles already applied to or listed (3-role cap, one role
per level bucket, never the same role twice). Everything here already lives in this repository (applied_gmail.json,
interviewing.json, rows.json, queued.json); no contact details. Rebuild before each filler release:
  python3 wf_data.py && python3 ../ashby_fill/build.py --reuse-rules
2026-12-30: the company data in ashby_fill/wf_data.js is from 2026-12-16 and stays as it is (it would publish the applications log).
  python3 wf_data.py --private <file.json>   writes the current list as a private file. The applicant loads it in the Wellfound panel
("Load my list"); it stays in the filler's own storage in their browser. Never commit it. The runner does not start without it."""
import ast, json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g
PRIVATE = sys.argv[sys.argv.index("--private") + 1] if "--private" in sys.argv else ""

src = open(os.path.join(HERE, "harvest.py")).read()
rx = {}
for nm in ("ENG", "LEVEL", "NO", "NONUS", "USOK", "BAY", "STAFF", "NY_LEAD"):   # 2026-12-16: NY_LEAD for New York leadership on-site
    m = re.search(rf'^{nm} = re\.compile\((r?"(?:[^"\\]|\\.)*")\s*(,\s*re\.I)?\s*\)', src, re.M)   # 2026-12-16: tolerate a trailing comment after the call (LEVEL has one)
    rx[nm] = {"src": ast.literal_eval(m.group(1)), "i": bool(m.group(2))}
bsrc = open(os.path.join(HERE, "builtin.py")).read()
lead = re.search(r'^LEAD = re\.compile\((r"[^"]*")', bsrc, re.M).group(1)
rx["LEAD"] = {"src": ast.literal_eval(lead), "i": True}
never = "|".join(p.pattern for p in (g.NEVER, g.EXTRA_NEVER, g.UNPAID))
if PRIVATE:   # 2026-12-30: today's rules (two applications per company, 7 days, five-day offices, explicit levels I-IV), read from the same files as the sweeps
    def patt(nm):   # a pattern of harvest.py for JavaScript: "(?i)" in front becomes the flag, "(?i:...)" groups are split off by hand below
        m = re.search(rf'^{nm} = re\.compile\((r?"(?:[^"\\]|\\.)*")\s*(,\s*re\.I)?\s*\)', src, re.M); t = ast.literal_eval(m.group(1)); i = bool(m.group(2))
        if t.startswith("(?i)"): t, i = t[4:], True
        return t, i
    t, i = patt("STRICT5"); rx["STRICT5"] = {"src": t, "i": i}
    t, i = patt("AI_TITLE"); rx["AI_TITLE"] = {"src": t, "i": i}
    t, _ = patt("JUNIOR_LV"); a, b, d = t.split("|(?i:"); b1, c1 = b.split("|(?:^", 1); rx["LV_CS"] = {"src": a + "|(?:^" + c1.rstrip("|"), "i": False}; rx["LV_CI"] = {"src": b1[:-1] + "|" + d[:-1], "i": True}
    from collections import defaultdict
    rows_by = defaultdict(list); Q = list(g.queued())
    for x in Q:
        c = x.get("company") or ""
        for k in {g.norm(c), g.key(c)}:
            if k: rows_by[k].append(x)
    names = set()
    for v in json.load(open(os.path.join(g.JS, "applied_gmail.json")))["companies"].values(): names |= {n for n in [v.get("name"), v.get("company")] + list(v.get("aliases") or []) if n}
    names |= {x.get("company") for x in Q if x.get("company")}
    RO = json.load(open(os.path.join(HERE, "reviewed_out.json"))); names |= {e.get("company") for e in RO.values() if isinstance(e, dict) and e.get("company")}
    count, roles, nope, blocked = {}, {}, {}, {}
    out_by = defaultdict(list)
    for e in RO.values():
        for k in {g.norm(e.get("company") or ""), g.key(e.get("company") or "")}:
            if k and e.get("title"): out_by[k].append(e["title"])
    for co in sorted(names):
        ks = {k for k in (g.norm(co), g.key(co)) if k}; p = g.prior(co)
        if not ks: continue
        q = list({id(x): x for k in ks for x in rows_by.get(k, [])}.values())
        live = [x for x in q if not x.get("dropped") and g.still_listed(x) and not any(g.same_role(x.get("title"), r) for r in p["roles"])]
        n = int(p["count"] or 0) + len(live)
        rl = [r[:90] for r in p["roles"]] + [(x.get("title") or "")[:90] for x in live]
        dl = [(x.get("title") or "")[:90] for x in q if x.get("dropped") and not x.get("sent")] + [r[:90] for k in ks for r in out_by.get(k, [])]
        for k in ks:
            if n > count.get(k, 0): count[k] = n
            if rl: roles[k] = list(dict.fromkeys(roles.get(k, []) + rl))[:60]
            if dl: nope[k] = list(dict.fromkeys(nope.get(k, []) + dl))[:60]
            if p.get("unnamed_rejection"): blocked[k] = "an earlier rejection has no role name on file"
    for k in g.INTERVIEWING: blocked[k] = "interviewing with the applicant"
    data = {"private": True, "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "rx": rx, "never": never, "alias": g.ALIAS, "suffix": g._SUFFIX.pattern,
            "nolimit": sorted(g.NO_LIMIT), "cap": g.LIMIT_PER_COMPANY, "days": 7, "levels": g.LEVELS, "blocked": blocked, "count": count, "roles": roles, "nope": nope}
    fd = os.open(PRIVATE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: json.dump(data, f, separators=(",", ":"), ensure_ascii=True)
    print(f"private Wellfound list {os.path.getsize(PRIVATE)//1024} KB: {len(count)} company keys ({sum(1 for v in count.values() if v >= g.LIMIT_PER_COMPANY)} at the limit), {len(blocked)} blocked, {len(roles)} with roles, {len(nope)} with left-out titles")
    sys.exit(0)

# per company key (both gates.norm and gates.key forms): roles applied (ledger) + roles listed / queued (rows sent and
# not dropped), the cap count exactly as gates.allow computes it, and titles that are blocked but take no slot
count, roles, nope = {}, {}, {}
names = set()
for k, v in json.load(open(os.path.join(g.JS, "applied_gmail.json")))["companies"].items():
    names |= {n for n in [v.get("name"), v.get("company")] + list(v.get("aliases") or []) if n}
Q = g.queued()
names |= {x.get("company") for x in Q if x.get("company")}
for co in sorted(names):
    k1, k2 = g.norm(co), g.key(co)
    if not k2: continue
    p = g.prior(co)
    q = [x for x in Q if g.same_company(x, k1, k2, variants={g.norm(v) for v in g.name_variants(co)})]
    q = [x for x in q if not any(g.same_role(x.get("title"), r) for r in p["roles"])]
    dropped = [x for x in q if x.get("dropped") and not x.get("sent")]
    live = [x for x in q if not (x.get("dropped") and not x.get("sent"))]
    n = max(len(set(p["roles"])), int(p["count"] or 0)) + len(live)
    rl = list(dict.fromkeys([r for r in p["roles"]] + [x.get("title") or "" for x in live]))
    dl = list(dict.fromkeys(x.get("title") or "" for x in dropped))
    for k in {k1, k2}:
        if not k: continue
        if n > count.get(k, 0): count[k] = n
        if rl: roles[k] = list(dict.fromkeys(roles.get(k, []) + [r[:90] for r in rl]))[:40]
        if dl: nope[k] = list(dict.fromkeys(nope.get(k, []) + [r[:90] for r in dl]))[:40]
blocked = {}
for k in g.REJECTED: blocked[k] = "rejected the applicant before"
for k in g.INTERVIEWING: blocked[k] = "interviewing with the applicant"
data = {"generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "rx": rx, "never": never, "alias": g.ALIAS,
        "suffix": g._SUFFIX.pattern, "nolimit": sorted(g.NO_LIMIT), "cap": g.CAP,
        "levels": g.LEVELS, "blocked": blocked, "count": count, "roles": roles, "nope": nope}
out = os.path.join(os.path.dirname(HERE), "ashby_fill", "wf_data.js")
js = "/* generated by job-search/pipeline/wf_data.py - rules and company gates for wellfound.js (no contact details) */\n" \
     "const AKF_WF_DATA = " + json.dumps(data, separators=(",", ":"), ensure_ascii=True) + ";\n"
open(out, "w").write(js)
print(f"wf_data.js {len(js)//1024} KB: {len(count)} company keys, {len(blocked)} blocked, {len(roles)} with roles, {len(nope)} with dropped titles")
