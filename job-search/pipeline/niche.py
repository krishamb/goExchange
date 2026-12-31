"""niche.py <tag> [days=7] [hw3,htn] -> small job boards that publish their whole list as one JSON file (added 2026-12-31). One request per board and run.

  hw3  hashtagweb3.com           ~1,800 crypto / blockchain / fintech roles of 216 companies, each with the employer's own posting date and link. Its terms (terms-of-use.md, agents.txt) allow agents to read and
                                 search the list; wanted in return: an honest agent name, "Source: Hashtag Web3 (https://hashtagweb3.com)" wherever its data is shown, at most 120 requests a minute.
  htn  jobs.healthtechnerds.com  the roles posted in the Health Tech Nerds Slack in the last 30 days (a healthcare-technology community), robots.txt open, no terms page; many roles have no other link than the
                                 Slack message (only a member can answer there): look for the employer's own page, otherwise tell the applicant.
Raw rows of the window -> <scratchpad>/harvest/ni_<tag>_raw.json, harvest.py screens them offline -> ni_<tag>.json. Slack-only roles are printed as "slack |" lines."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); from never_hosts import swept
OUTD = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"; BLK = os.path.join(HERE, "blocks.json")
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; ONLY = set(sys.argv[3].split(",")) if len(sys.argv) > 3 else {"hw3", "htn"}
CUT = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400 + 8 * 3600   # whole Pacific days
ATS = (("ashby", r"ashbyhq\.com/"), ("greenhouse", r"greenhouse\.io/|gh_jid="), ("lever", r"lever\.co/"), ("workday", r"myworkday(?:jobs|site)\.com/"), ("oraclecloud", r"oraclecloud\.com/"), ("smartrecruiters", r"smartrecruiters\.com/"),
       ("bamboohr", r"bamboohr\.com/"), ("workable", r"workable\.com/"), ("breezy", r"breezy\.hr/"), ("teamtailor", r"teamtailor\.com/"), ("rippling", r"rippling\.com/"), ("comeet", r"comeet\.com/"))
sysof = lambda u: next((n for n, r in ATS if re.search(r, u or "")), "site"); strip = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))).strip()
def get(u):
    h = u.split("/")[2]
    if swept(h) or time.time() < float((json.load(open(BLK)).get(h) or {}).get("until", 0) or 0): print("not read (paused or on the never list):", h); return None
    try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Claude-User (personal job search)", "Accept": "application/json"}), timeout=90).read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            b = json.load(open(BLK)); b[h] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": "niche.py"}; json.dump(b, open(BLK + ".ni", "w"), indent=1); os.replace(BLK + ".ni", BLK)
        print("REFUSED" if e.code != 404 else "GONE", e.code, u); return None
    except Exception as e: print("FAILED", type(e).__name__, u); return None
def iso(s):
    try: return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError: return None
def hw3():
    d = get("https://hashtagweb3.com/data/jobs-runtime.json"); out = []
    for x in d or []:
        t = iso(x.get("date")); u = x.get("link") or ""; l = x.get("location") or ""
        if t and u.startswith("http"):
            out.append(dict(ats=sysof(u), board="hw3", company=x.get("company") or "", title=strip(x.get("title")), url=u, ts=t, locs=[p.strip() for p in l.split(";") if p.strip()], remote=bool(re.search(r"(?i)\bremote\b", l)), wp="Remote" if re.search(r"(?i)\bremote\b", l) else "Hybrid" if "ybrid" in l else "", emp="", pay=x.get("salary") or "", jd=""))
    return out, len(d or [])
def htn():
    d = (get("https://jobs.healthtechnerds.com/data/transformed_job_data.json") or {}).get("job_postings") or []; out = []
    for p in d:
        j = p.get("job_data") or {}; u = p.get("job_url") or p.get("slack_url") or ""; l = ", ".join(v for v in (j.get("location"), j.get("state")) if v); t = float(p.get("slack_ts") or 0)
        pay = " - ".join(str(j[k]) for k in ("salary", "salary_range", "compensation") if j.get(k)); jd = strip(" ".join(str(v if not isinstance(v, list) else " ".join(map(str, v))) for k, v in j.items() if k not in ("job_title", "company_name", "location", "state")))
        r = dict(ats=sysof(u) if "slack.com" not in u else "site", board="htn", company=j.get("company_name") or "", title=strip(j.get("job_title")), url=u, ts=t, locs=[l] if l else [], remote="emote" in l, wp="Remote" if "emote" in l else "", emp=str(j.get("job_type") or ""), pay=pay, jd=jd); out.append(r)
        if t >= CUT and "slack.com" in u: print("  slack |", time.strftime("%m-%d", time.gmtime(t - 8 * 3600)), "|", r["company"][:30], "|", r["title"][:70], "|", l[:40], "|", pay[:40], "|", "https://jobs.healthtechnerds.com/?job=" + str(p.get("slack_ts")))
    return out, len(d)
def main():
    raw = []
    for n, f in (("hw3", hw3), ("htn", htn)):
        if n in ONLY: r, k = f(); w = [x for x in r if x["ts"] >= CUT]; raw += w; print(f"{n}: {k} roles, {len(w)} of the last {DAYS:.0f} days", flush=True)
    rp = OUTD + f"ni_{tag}_raw.json"; json.dump(raw, open(rp, "w")); env = dict(os.environ, HARVEST_FROM=rp); [env.setdefault(k, v) for k, v in (("GATES_NO_CAP", "1"), ("HARVEST_ALL", "1"), ("HARVEST_UNLEVELED", "1"), ("HARVEST_UNLEV_BAY", "180000"))]
    r = subprocess.run([sys.executable, os.path.join(HERE, "harvest.py"), "ni_k_" + tag, str(DAYS), "all"], env=env, cwd=HERE, capture_output=True, text=True); [print(l[:300]) for l in (r.stdout or "").splitlines() if l.startswith(("harvest ", "  2"))]
    if r.returncode: print("screen failed:", (r.stderr or "")[-400:]); sys.exit(1)
    kp = OUTD + f"ni_k_{tag}.json"; os.path.exists(kp) and os.replace(kp, OUTD + f"ni_{tag}.json")
if __name__ == "__main__": main()
