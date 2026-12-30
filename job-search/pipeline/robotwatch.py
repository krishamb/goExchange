"""robotwatch.py [host ...] -> does any site the readers use close itself to Claude's names in robots.txt? (added 2026-12-30: jobs.lever.co had done so)

One request per host for /robots.txt, 12 at a time (different hosts). For each it notes: which of ClaudeBot / Claude-Web / Claude-User / anthropic-ai have their own group, whether that
group (or "*") closes the whole site, and the crawl delay. Prints every host that is closed to one of those names and every change since the last run. State: harvest/robots_seen.json.
A host listed as CLOSED must not be read any more (take it out of the readers); a 401 / 403 on robots.txt itself is printed too."""
import json, os, re, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from never_hosts import never
SP = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/robots_seen.json"; HERE = os.path.dirname(os.path.abspath(__file__))
CORE = """api.ashbyhq.com jobs.ashbyhq.com api.lever.co jobs.eu.lever.co api.eu.lever.co job-boards.greenhouse.io recruiting.paylocity.com workforcenow.adp.com jobs.smartrecruiters.com
api.gem.com jobs.gem.com jobs.workable.com apply.workable.com app.jobvite.com jobs.jobvite.com app.jazz.co www.tealhq.com builtin.com www.builtinsf.com www.builtinnyc.com www.themuse.com himalayas.app
www.ycombinator.com jobgether.com jobicy.com remotive.com weworkremotely.com www.workingnomads.com www.dice.com topstartups.io www.kariaa.com execthread.com remoteexecutivejobs.com www.jobtarget.com
web3.career remote3.co www.remotesource.com fairygodboss.com www.mindtheproduct.com productjobs.io authenticjobs.com www.realworkfromanywhere.com thisjobisyours.com jobspresso.co venturefizz.com
remotejobs.org remowork.life standout.work fintechjobs.app www.usaremotejobs.app www.remoteitjobs.app dejobs.org usnlx.com jobsapi-google.m-cloud.io jobsapi-internal.m-cloud.io jobs.apple.com
www.governmentjobs.com aifunding.me funding.alleywatch.com hn.algolia.com news.ycombinator.com www.aijobs.com 4dayweek.io findwork.dev theorg.com api-deutschebank.beesite.de www.bain.com
careers.homerun.co www.careers-page.com devitjobs.com remote.io diversifiedsearchgroup.com www.imsearch.com www.drgtalent.com""".split()
NAMES = ("claudebot", "claude-web", "claude-user", "claude-searchbot", "anthropic-ai")
def parse(t):
    G = []; cur = None; last = ""
    for l in t.splitlines():
        l = l.split("#")[0].strip()
        if ":" not in l: continue
        k, v = (x.strip() for x in l.split(":", 1)); k = k.lower()
        if k == "user-agent":
            if last != "user-agent" or cur is None: cur = {"ua": [], "dis": [], "all": [], "delay": ""}; G.append(cur)
            cur["ua"].append(v.lower())
        elif cur is not None and k in ("disallow", "allow"): cur["dis" if k == "disallow" else "all"].append(v)
        elif cur is not None and k == "crawl-delay": cur["delay"] = v
        last = k
    r = {}
    for n in NAMES + ("*",):
        M = [g for g in G if n in g["ua"]]
        if M: d = [x for g in M for x in g["dis"] if x]; a = [x for g in M for x in g["all"] if x]; r[n] = ("CLOSED" if "/" in d and not a else "closed except " + " ".join(a[:3]) if "/" in d else "open") + (f", {M[0]['delay']} s" if M[0]["delay"] else "")
    return r
def one(h):
    try:
        r = urllib.request.urlopen(urllib.request.Request(f"https://{h}/robots.txt", headers={"User-Agent": "Mozilla/5.0", "Accept": "text/plain,*/*"}), timeout=25); t = r.read(400000).decode("utf-8", "replace")
        return h, {"code": r.status, "rules": {} if "<html" in t[:600].lower() else parse(t)}
    except urllib.error.HTTPError as e: return h, {"code": e.code, "rules": {}}
    except Exception as e: return h, {"code": type(e).__name__, "rules": {}}
if __name__ == "__main__":
    H = sys.argv[1:] or list(dict.fromkeys(CORE + [l.split("#")[0].strip() for l in open(os.path.join(HERE, "sites_hosts.txt")) if l.strip() and not l.startswith("#")]))
    old = json.load(open(SP)) if os.path.exists(SP) else {}; n = {"closed": 0, "changed": 0}
    with ThreadPoolExecutor(12) as ex: NV = {h: w for h, w in zip(H, ex.map(never, H)) if w}
    for h, w in NV.items(): print("NEVER  ", h, w)   # Consider boards and the other hosts no tool may open: not even robots.txt is asked
    H = [h for h in H if h not in NV]
    with ThreadPoolExecutor(12) as ex: R = dict(ex.map(one, H))
    for h, v in R.items():
        ru = v["rules"]; bad = [k for k in NAMES if ru.get(k, "").startswith(("CLOSED", "closed except"))] or (["*"] if ru.get("*", "").startswith("CLOSED") and not any(k in ru for k in NAMES) else [])
        if bad: n["closed"] += 1; print("CLOSED ", h, {k: ru[k] for k in bad})
        elif v["code"] in (401, 403, 406, 429, 503): print("refuses", h, v["code"])
        if h in old and old[h]["rules"] != ru and ru: n["changed"] += 1; print("CHANGED", h, "was", old[h]["rules"], "now", ru)
        old[h] = {**v, "at": time.strftime("%Y-%m-%d")}
    json.dump(old, open(SP + ".tmp", "w"), indent=0); os.replace(SP + ".tmp", SP); print(len(R), "hosts asked |", n)
