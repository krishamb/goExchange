"""resolve_apply.py <resolve_out.json> [...] -> apply the resolver lanes' employer links to rows.json (added 2026-12-14).

Applicant 2026-12-13 ~8:00 PM PT: "what is stopping you from applying directly? ... Go aggressive on applying yourself."
Resolver lanes (SC/lanes/RESOLVE_SPEC_20261214b.md) find each Built In / LinkedIn / aggregator row's posting on the employer's
own site. For every found row: the employer page's flags (older than 14 days, closed, outside the applicant's areas, pay below
$180K, staffing, clearance, customer-facing) drop the row with that reason; otherwise the row gets the employer link and goes to
the lane that can submit it: Ashby / Lever -> one_click (the applicant's Chrome auto page), Greenhouse / Workday -> bot_hold
(cloud bots; Workday waits for the next Workday pass), Oracle -> bot_hold (Oracle bot) except JPMorgan Chase (its site shows the
bot a CAPTCHA), anything else -> apply_myself with the direct employer link. Rows already applied to (any name variant) are
skipped. Prints a summary; writes nothing outside rows.json."""
import json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import rows as R
CUT = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 14 * 86400))
NOW = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime())
DROP_FLAGS = re.compile(r"(?i)closed|older than 14|outside bay area|NY fully on-site|pay max|numbered level|not engineering|staffing|clearance|customer-facing")
ROUTE = {"ashby": "one_click", "lever": "one_click", "greenhouse": "bot_hold", "workday": "bot_hold", "oracle": "bot_hold"}

def main(paths):
    store = R.load(); by = {x["id"]: x for x in store}; stats = {}
    def bump(k): stats[k] = stats.get(k, 0) + 1
    for p in paths:
        for o in json.load(open(p)):
            x = by.get(o.get("id"))
            if not x or x.get("dropped") or not o.get("found"): bump("not found / unknown"); continue
            if R.applied(x): bump("already applied"); continue
            flags = [f for f in (o.get("flags") or []) if DROP_FLAGS.search(f)]
            ep = (o.get("employer_posted") or "")[:10]
            if ep and ep < CUT and not any("older" in f for f in flags): flags.append(f"older than 14 days (employer date {ep})")
            src = f"employer posting found by resolver lane {NOW[:10]}: {o.get('employer_url')}"
            if flags:
                x["dropped"] = f"{NOW}: {'; '.join(flags)} ({src})"; bump("dropped: " + flags[0].split(' (')[0][:40]); continue
            ats = (o.get("ats") or "other").lower(); u = o.get("employer_url") or x.get("url")
            route = ROUTE.get(ats, "apply_myself")
            if ats == "oracle" and re.search(r"(?i)jpmc|jp ?morgan|chase", (x.get("company") or "") + u): route = "apply_myself"
            facts = "; ".join(v for v in (f"Posted {ep} (employer)" if ep else "employer date not shown", o.get("location"), o.get("work_mode"), o.get("pay")) if v)
            x["note"] = f"Employer posting: {u} ({facts}). Listing that led here: {x.get('url')}. | " + (x.get("note") or "")
            x["listing_url"] = x.get("url"); x["url"] = u; x["ats"] = ats; x["route"] = route
            if ep: x["posted"] = ep
            bump(f"{route} ({ats})")
    R.save(store)
    for k, v in sorted(stats.items(), key=lambda kv: -kv[1]): print(f"  {v:3d}  {k}")

if __name__ == "__main__":
    main(sys.argv[1:])
