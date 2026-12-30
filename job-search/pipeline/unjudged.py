"""unjudged.py [days=3] -> roles that a sweep report called NEW and that were never judged (added 2026-12-30: one good role had been flagged and passed over).
Reads the reports in harvest/ (*.out, *.log, *.console), leaves out what is in rows.json or reviewed_out.json and prints the rest, newest posting day first.
run_hourly.sh and run_extra.sh end with it: the list should be empty after every check-in (add a row, or an entry with the reason in reviewed_out.json)."""
import glob, json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.chdir(HERE); import gates as g, rows as R
H = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; DAYS = float(sys.argv[1]) if len(sys.argv) > 1 else 3
k = lambda c, t: (g.key(c or ""), g.norm(t or "")); u0 = lambda u: (u or "").split("?")[0].rstrip("/")
rows = R.load(); have = {k(x.get("company"), x.get("title")) for x in rows}; urls = {u0(x.get(f)) for x in rows for f in ("url", "apply_url")}
rev = json.load(open("reviewed_out.json")); have |= {k(v.get("company"), v.get("title")) for v in rev.values() if isinstance(v, dict)}; urls |= {u0(u) for u in rev}
day = time.strftime("%Y-%m-%d", time.gmtime(((time.time() - 8 * 3600 - 7 * 86400) // 86400) * 86400)); S = {}
for f in glob.glob(H + "*.out") + glob.glob(H + "*.log") + glob.glob(H + "*.console"):
    try:
        if os.path.getmtime(f) < time.time() - DAYS * 86400: continue
        T = open(f, encoding="utf-8", errors="replace")
    except OSError: continue
    for l in T:
        m = re.match(r"\s*NEW \|\s*(.*?) \| (.*) \| (.*) \| (\S*) \| (https?://\S+)", l)
        if not m or (m[4] and m[4] < day) or k(m[2], m[3]) in have or u0(m[5]) in urls: continue
        S.setdefault(k(m[2], m[3]), (m[4], m[1], m[2], m[3], m[5], os.path.basename(f)))
print(f"flagged NEW in the last {DAYS:g} days and never judged: {len(S)}")
for v in sorted(S.values(), reverse=True): print("  OPEN | " + " | ".join(str(z)[:110] for z in v))
