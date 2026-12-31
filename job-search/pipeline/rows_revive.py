"""rows_revive.py [id id ...] -> bring back roles that were dropped only because the company had two applied + listed roles (added 2026-12-28).

Listed roles that were never applied to stop counting after 9 days (gates.still_listed), but a role dropped because of them stayed dropped, and its
own dropped row then hid the posting from every later sweep ("same role already queued / listed"). Without ids this prints the candidates of the
last 7 days (ROWS_POST_DAYS): company has a free slot now, role never applied to, Ashby / Lever posting still in the newest hourly sweep.
Read each one (place, office days, pay, level: only the limit was recorded as the reason), then pass the ids to revive them."""
import glob, json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ.setdefault("GATES_NO_CAP", "1"); import gates as g, rows as R
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; DAYS = float(os.environ.get("ROWS_POST_DAYS") or 7); CUT = time.strftime("%Y-%m-%d", time.gmtime(time.time() - DAYS * 86400))
def limit_drop(x): return bool(x.get("dropped")) and str(x["dropped"]).lower().startswith("company limit")
def slots(rows, x):
    k = g.key(x["company"]); live = [y for y in rows if g.key(y["company"]) == k and not y.get("dropped") and not R.applied(y) and g.still_listed(y)]
    return g.LIMIT_PER_COMPANY - g.prior(x["company"])["count"] - len(live)
if __name__ == "__main__":
    rows = R.load(); ids = sys.argv[1:]
    if ids:
        for x in rows:
            if x["id"] in ids and limit_drop(x):
                if slots(rows, x) < 1: print("no free slot:", x["company"], "|", x["title"]); continue
                x["note"] = (x.get("note") or "") + f" Back on {time.strftime('%Y-%m-%d', time.gmtime())}: it was dropped only by the two-per-company limit, which has room again."; x.pop("dropped", None); x.pop("dropped_at", None); print("revived", x["id"], x["company"], "|", x["title"], "|", x["route"])
        R.save(rows); sys.exit(0)
    raws = sorted((p for p in glob.glob(SC + "/harvest/a[0-9]*_raw.json") if "teal" not in p), key=os.path.getmtime); live = set()
    if raws: live = {x["url"].split("?")[0].rstrip("/").lower() for x in json.load(open(raws[-1]))}
    for x in sorted(rows, key=lambda x: (R.rank(x["title"]), g.key(x["company"]))):
        d = R.posted(x)[0]
        if not limit_drop(x) or not d or d < CUT or R.applied(x) or g.applied_any(x["company"], x["title"]) or slots(rows, x) < 1: continue
        if x.get("ats") in ("ashby", "lever") and live and x["url"].split("?")[0].rstrip("/").lower() not in live: continue
        print(x["id"], "|", x["company"][:24], "|", x["title"][:70], "|", x["route"], x.get("ats") or "", "|", d, "|", (x.get("note") or "")[:200].replace("\n", " "))
