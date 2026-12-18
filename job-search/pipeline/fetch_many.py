"""fetch_many.py <outdir> <spec> [<spec> ...] -> sequential, refusal-aware fetches of employer postings (no sign-in; added 2026-12-04
for the bi-direct lane: Built In queue rows resolved on the employers own sites).

spec:
  get:<url>                      GET a page (HTML / text), body saved to <outdir>
  json:<url>                     GET with Accept: application/json, body saved
  wds:<workday site url>|<text>  Workday career-site search (public CXS JSON, POST, first 20 results)
  wdj:<workday posting url>      Workday posting details (public CXS JSON) for https://<t>.wdN.myworkdayjobs.com/[xx-XX/]<site>/job/...

Rules enforced (pipeline/LANES.md, RULES.md):
- builtin.com (any Built In site), linkedin.com, indeed.com, theladders.com, a16z / Consider are never contacted, also not
  through a redirect.
- blocks.json is re-read before every request (host, its parent domain, and 'myworkdayjobs.com' for every Workday tenant).
- Pacing: all *.greenhouse.io hosts together >= 3.2 s apart; all Workday tenants together >= 5 s apart; any other host
  >= 2.2 s apart.
- The FIRST 401 / 403 / 406 / 429 / 503, or a bot-check page (Cloudflare 'Just a moment', captcha wall), from a host writes a
  24 h pause for it into blocks.json (merge-on-write; Workday pauses the whole 'myworkdayjobs.com' family) and that host
  gets nothing more in this run.
Every request is appended to <outdir>/requests.jsonl (host, status, url)."""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

BLK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blocks.json")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
FORBID = re.compile(r"(^|\.)(builtin\.com|builtin[a-z]+\.(com|org)|linkedin\.com|indeed\.com|theladders\.com|a16z\.com|consider\.com|consider\.co)$", re.I)
REFUSE = (401, 403, 406, 429, 503)
BOTCHECK = re.compile(r"<title>\s*(just a moment|attention required|access denied|verify you are (a )?human|security check|pardon our interruption|"
                      r"please verify you are a human)|_cf_chl_opt|px-captcha|captcha-delivery\.com", re.I)
LAST, REFUSED = {}, set()


def family(h):
    h = (h or "").lower()
    if re.search(r"(^|\.)greenhouse\.io$", h): return "greenhouse.io", 3.2
    if re.search(r"(^|\.)(myworkdayjobs\.com|myworkdaysite\.com)$", h): return "myworkdayjobs.com", 6.0
    return h, 2.2


def paused(h):
    try: b = json.load(open(BLK))
    except Exception: b = {}
    now = time.time()
    keys = {h, re.sub(r"^www\.", "", h), ".".join(h.split(".")[-2:])}
    if re.search(r"(myworkdayjobs|myworkdaysite)\.com$", h): keys.add("myworkdayjobs.com")
    for k in keys:
        v = b.get(k)
        if isinstance(v, dict):
            try:
                if now < float(v.get("until", 0) or 0): return k
            except Exception: pass
    return ""


def pause(h, code, note):
    try: b = json.load(open(BLK))
    except Exception: b = {}
    k = "myworkdayjobs.com" if re.search(r"(myworkdayjobs|myworkdaysite)\.com$", h) else h
    old = b.get(k) or {}
    try:
        if time.time() < float(old.get("until", 0) or 0): return
    except Exception: pass
    b[k] = {"until": time.time() + 3600, "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "note": note + (f" (host {h})" if k != h else "")}
    (json.dump(b, open(BLK + ".tmp%d" % os.getpid(), "w"), indent=1), os.replace(BLK + ".tmp%d" % os.getpid(), BLK))   # 2026-12-18: atomic (a reader never sees a half-written file)


class Guard(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        h = (urllib.parse.urlsplit(newurl).hostname or "").lower()
        if FORBID.search(h): raise urllib.error.URLError("redirect to a forbidden host refused: " + h)
        if paused(h) or family(h)[0] in REFUSED: raise urllib.error.URLError("redirect to a paused host refused: " + h)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(Guard)


def fetch(url, outdir, data=None, accept="text/html,application/xhtml+xml,*/*;q=0.8", ctype=None):
    h = (urllib.parse.urlsplit(url).hostname or "").lower()
    fam, gap = family(h)
    rec = {"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "host": h, "url": url}
    if FORBID.search(h): rec["status"] = "forbidden-not-sent"; log(outdir, rec); return None, None, url
    p = paused(h)
    if p or fam in REFUSED or h in REFUSED: rec["status"] = f"paused-not-sent ({p or 'refused earlier'})"; log(outdir, rec); return None, None, url
    wait = LAST.get(fam, 0) + gap - time.time()
    if wait > 0: time.sleep(wait)
    LAST[fam] = time.time()
    hd = {"User-Agent": UA, "Accept": accept, "Accept-Language": "en-US,en;q=0.9"}
    if ctype: hd["Content-Type"] = ctype
    try:
        r = OPENER.open(urllib.request.Request(url, data=data, headers=hd, method="POST" if data is not None else "GET"), timeout=40)
        body = r.read().decode("utf-8", "replace"); st = r.status; final = r.geturl()
    except urllib.error.HTTPError as e:
        st = e.code; final = url
        try: body = e.read().decode("utf-8", "replace")
        except Exception: body = ""
        if st in REFUSE:
            REFUSED.add(fam); REFUSED.add(h); pause(h, st, "refused the bi-direct lane agent (employer-posting lookups for the Built In queue)")
            print(f"  REFUSED {st} {h} - paused 24 h, nothing more to it", flush=True)
            rec["status"] = st; log(outdir, rec); return st, None, final
    except Exception as e:
        rec["status"] = f"error {type(e).__name__}: {str(e)[:120]}"; log(outdir, rec); return rec["status"], None, url
    fh = (urllib.parse.urlsplit(final).hostname or "").lower()
    if st == 200 and BOTCHECK.search(body[:20000]) and len(body) < 400000:
        REFUSED.add(fam); REFUSED.add(fh); pause(fh, 403, "bot-check page served to the bi-direct lane agent")
        print(f"  BOT-CHECK page from {fh} - paused 24 h, nothing more to it", flush=True)
        rec["status"] = "bot-check"; log(outdir, rec); return "bot-check", None, final
    rec["status"] = st; rec["final"] = final; log(outdir, rec)
    return st, body, final


def log(outdir, rec):
    with open(os.path.join(outdir, "requests.jsonl"), "a") as f: f.write(json.dumps(rec) + "\n")


def save(outdir, name, body):
    import hashlib
    base = re.sub(r"[^\w.-]+", "_", name)
    if len(base) > 150:   # long URLs used to collide after truncation: keep a short hash of the full name
        base = base[:140] + "_" + hashlib.sha1(name.encode()).hexdigest()[:8]
    fn = os.path.join(outdir, base)
    open(fn, "w").write(body or ""); return fn


def wd_parts(u):
    p = urllib.parse.urlsplit(u); host = p.netloc; tenant = host.split(".")[0]
    segs = [s for s in p.path.split("/") if s]
    if segs and re.match(r"^[a-z]{2}-[A-Z]{2}$", segs[0]): segs = segs[1:]
    site = segs[0] if segs else ""
    rest = "/" + "/".join(segs[1:]) if len(segs) > 1 else ""
    return host, tenant, site, rest


if __name__ == "__main__":
    outdir = sys.argv[1]; os.makedirs(outdir, exist_ok=True)
    for spec in sys.argv[2:]:
        kind, _, arg = spec.partition(":")
        if kind == "get":
            st, body, final = fetch(arg, outdir)
            fn = save(outdir, "get_" + arg.split("//")[-1] + ".html", body) if body else ""
            print(f"GET {arg} -> {st} | {len(body or '')} bytes | final {final} | {fn}", flush=True)
        elif kind == "json":
            st, body, final = fetch(arg, outdir, accept="application/json")
            fn = save(outdir, "json_" + arg.split("//")[-1] + ".json", body) if body else ""
            print(f"JSON {arg} -> {st} | {len(body or '')} bytes | {fn}", flush=True)
        elif kind == "wds":
            site_url, _, text = arg.partition("|")
            host, tenant, site, _ = wd_parts(site_url)
            api = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
            st, body, final = fetch(api, outdir, data=json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": text}).encode(),
                                    accept="application/json", ctype="application/json")
            fn = save(outdir, f"wds_{tenant}_{text}.json", body) if body else ""
            print(f"WDS {tenant}/{site} '{text}' -> {st} | {fn}", flush=True)
            if body:
                try:
                    for j in json.loads(body).get("jobPostings") or []:
                        print(f"     {j.get('title')} | {j.get('locationsText')} | {j.get('postedOn')} | https://{host}/{site}{j.get('externalPath')}", flush=True)
                except Exception as e: print("     (unparsed)", e)
        elif kind == "wdj":
            host, tenant, site, rest = wd_parts(arg)
            api = f"https://{host}/wday/cxs/{tenant}/{site}{rest}"
            st, body, final = fetch(api, outdir, accept="application/json")
            fn = save(outdir, f"wdj_{tenant}_{rest[-60:]}.json", body) if body else ""
            print(f"WDJ {arg} -> {st} | {fn}", flush=True)
        else:
            print("unknown spec", spec)
    print("refused this run:", sorted(REFUSED) or "none", flush=True)
