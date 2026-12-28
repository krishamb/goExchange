"""wdfind.py <host> <tenant> <site> "<search text>" [n]: one public Workday search, then (optional) the first match's posting. Stops and pauses at the first refusal."""
import json, os, re, sys, time, urllib.request, urllib.error, html
P = "/home/user/goExchange/job-search/pipeline/blocks.json"; host, ten, site, q = sys.argv[1:5]; pick = sys.argv[5] if len(sys.argv) > 5 else ""
if time.time() < float((json.load(open(P)).get("myworkdayjobs.com") or {}).get("until", 0)): print("Workday paused"); sys.exit()
H = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36", "Accept": "application/json", "Content-Type": "application/json"}
def req(u, d=None):
    try: return json.load(urllib.request.urlopen(urllib.request.Request(u, data=json.dumps(d).encode() if d is not None else None, headers=H), timeout=30))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            b = json.load(open(P)); b["myworkdayjobs.com"] = {"until": time.time() + 3600, "code": str(e.code), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "host": host}; t = P + ".tmp"; json.dump(b, open(t, "w"), indent=1); os.replace(t, P)
        print("REFUSED" if e.code != 404 else "404", e.code); sys.exit()
d = req(f"https://{host}/wday/cxs/{ten}/{site}/jobs", {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": q}); L = d.get("jobPostings") or []; print(d.get("total"), "found")
for x in L: print(" ", x.get("title"), "|", x.get("locationsText"), "|", x.get("postedOn"), "|", x.get("externalPath"))
m = [x for x in L if pick and re.search(pick, x.get("title") or "", re.I)]
if m:
    time.sleep(3); j = req(f"https://{host}/wday/cxs/{ten}/{site}{m[0]['externalPath']}")["jobPostingInfo"]; t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", j.get("jobDescription") or "")))
    print({k: j.get(k) for k in ("title", "jobReqId", "startDate", "postedOn", "location", "additionalLocations", "remoteType", "timeType", "canApply", "externalUrl")}); print(len(t))
    for r in re.finditer(r"(?i)td securities|hybrid|on-?site|remote|days (?:a|per) week|in[- ]office|\$ ?\d{2,3},\d{3}", t): print("  ..", t[max(0, r.start()-80):r.end()+100])
