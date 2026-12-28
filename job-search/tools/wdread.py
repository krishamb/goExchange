"""wdread.py <posting url>...: read Workday postings through each site's public job endpoint (one request each, 2 s apart)."""
import html, json, os, re, sys, time, urllib.error, urllib.request
from urllib.parse import urlsplit
BLK = "/home/user/goExchange/job-search/pipeline/blocks.json"; B = json.load(open(BLK))
if time.time() < float(B.get("myworkdayjobs.com", {}).get("until", 0)): raise SystemExit("myworkdayjobs.com still paused")
for i, u in enumerate(sys.argv[1:]):
    if i: time.sleep(2)
    s = urlsplit(u); ten = s.netloc.split(".")[0]; parts = [p for p in s.path.split("/") if p]
    if re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]): parts = parts[1:]
    api = f"https://{s.netloc}/wday/cxs/{ten}/{parts[0]}/" + "/".join(parts[1:])
    try:
        r = urllib.request.urlopen(urllib.request.Request(api, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36", "Accept": "application/json"}), timeout=30)
        d = json.load(r).get("jobPostingInfo") or {}
    except urllib.error.HTTPError as e:
        print("==", u, "HTTP", e.code)
        if e.code in (401, 403, 406, 429, 503):   # first refusal: pause every Workday tenant for an hour and stop
            now = time.time(); D = json.load(open(BLK)); D["myworkdayjobs.com"] = {"until": now + 3600, "code": str(e.code), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "host": s.netloc}
            json.dump(D, open(BLK + ".tmp", "w"), indent=1); os.replace(BLK + ".tmp", BLK); raise SystemExit("myworkdayjobs.com paused for 1 h")
        continue
    print("==", d.get("title"), "|", d.get("location"), d.get("additionalLocations"), "|", d.get("remoteType"), "|", d.get("timeType"), "| start", d.get("startDate"), "|", d.get("postedOn"), "| canApply", d.get("canApply"), "| req", d.get("jobReqId"))
    print(re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", d.get("jobDescription") or "")))[:4200]); print()
