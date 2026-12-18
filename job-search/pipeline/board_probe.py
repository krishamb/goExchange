"""board_probe.py <out_raw.json> <target> [<target> ...] -> sequential, refusal-aware board probes / listings (2026-12-03,
agentcos lane: applicant-named company lists).

A target is `ats:slug[=Company]` (ats = ashby | lever | greenhouse) or `page:<url>[=Company]` (one company careers page,
scanned for the ATS it links to). Each board is read once through its public posting API (Ashby with compensation,
Greenhouse with content) and its postings are written to <out_raw.json> in harvest.py's raw format, so the usual screen runs
with no further requests: `HARVEST_FROM=<out_raw.json> HARVEST_ALL=1 python3 harvest.py <tag> 3650 ashby,lever,greenhouse`.
A 404 means no such board. Unlike harvest.py (8 parallel workers per ATS), requests here go one at a time: at least 2 s
apart per host (3 s for boards-api.greenhouse.io), blocks.json is re-read before every request, and the FIRST
401 / 403 / 406 / 429 / 503 from a host writes a 24 h pause for it (merge-on-write) and sends that host nothing more.
Boards are NOT added to boards.json here: confirm the employer from the postings first, then gates.add_board(ats, slug)."""
import json, os, re, sys, time, html, urllib.request, urllib.error, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
BLK = os.path.join(HERE, "blocks.json")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
API = {"ashby": "https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=true",
       "lever": "https://api.lever.co/v0/postings/{}?mode=json",
       "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true"}
GAP = {"boards-api.greenhouse.io": 3.2}   # every other host: 2.2 s
REFUSE = (401, 403, 406, 429, 503)
ATS_RX = re.compile(r"(jobs\.ashbyhq\.com/[\w.%-]+|jobs\.lever\.co/[\w.%-]+|(?:job-)?boards(?:\.eu)?\.greenhouse\.io/[\w.%-]+|"
                    r"[\w-]+\.comeet\.(?:co|com)[^\s\"'<>]*|comeet\.(?:co|com)/jobs/[\w.%/-]+|apply\.workable\.com/[\w.%-]+|[\w-]+\.bamboohr\.com|"
                    r"ats\.rippling\.com/[\w.%-]+|[\w-]+\.recruitee\.com|[\w-]+\.breezy\.hr|jobs\.smartrecruiters\.com/[\w.%-]+|[\w-]+\.myworkdayjobs\.com|"
                    r"[\w-]+\.teamtailor\.com|[\w-]+\.pinpointhq\.com|[\w-]+\.keka\.com|[\w-]+\.darwinbox\.in|jobs\.gem\.com/[\w.%-]+|"
                    r"jobs\.dover\.com/[\w.%-]+|app\.dover\.io/[\w.%/-]+|[\w-]+\.applytojob\.com|[\w-]+\.jobvite\.com|wellfound\.com/company/[\w.%-]+|"
                    r"[\w-]+\.welcomekit\.co|[\w-]+\.personio\.(?:de|com)|[\w-]+\.hire\.trakstar\.com|[\w-]+\.freshteam\.com|[\w-]+\.zohorecruit\.com)", re.I)

def _blocks():
    try: return json.load(open(BLK))
    except Exception: return {}
def paused(host):
    b = _blocks(); now = time.time()
    return any(now < float((b.get(k) or {}).get("until", 0) or 0) for k in (host, ".".join(host.split(".")[-2:])) if isinstance(b.get(k), dict))
def pause(host, code, note):
    b = _blocks()   # merge into the file as it is on disk (other agents write it too)
    b[host] = {"until": time.time() + 3600, "code": code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": note}
    (json.dump(b, open(BLK + ".tmp%d" % os.getpid(), "w"), indent=1), os.replace(BLK + ".tmp%d" % os.getpid(), BLK))   # 2026-12-18: atomic (a reader never sees a half-written file)

LAST, REFUSED = {}, set()
def fetch(url, as_json=True):
    """(status, body) - status None when not sent (host paused / refused earlier)."""
    host = urllib.parse.urlsplit(url).hostname
    if host in REFUSED or paused(host): return None, None
    wait = LAST.get(host, 0) + GAP.get(host, 2.2) - time.time()
    if wait > 0: time.sleep(wait)
    LAST[host] = time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=dict(UA, Accept="application/json" if as_json else "text/html,*/*")), timeout=40) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if as_json else raw.decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code in REFUSE:
            REFUSED.add(host); pause(host, e.code, "refused a board_probe.py lookup (applicant-named list)")
            print(f"  REFUSED {e.code} {host} - host paused 24 h, no more requests to it", flush=True)
        return e.code, None
    except Exception as e:
        return f"error: {type(e).__name__}", None

def txt(x): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()
def pts(s):
    import datetime
    if not s: return None
    if isinstance(s, (int, float)): return s / (1000 if s > 1e12 else 1)
    try: return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception: return None

def rows(ats, slug, co, d):   # harvest.py raw format
    out = []
    if ats == "ashby":
        for j in (d or {}).get("jobs", []) or []:
            locs = [j.get("location") or ""] + [x.get("location") or "" for x in j.get("secondaryLocations") or []]
            out.append(dict(ats="ashby", board=slug, company=co or slug, title=j.get("title") or "", url=j.get("jobUrl") or "", ts=pts(j.get("publishedAt")),
                            locs=locs, remote=bool(j.get("isRemote")), wp=j.get("workplaceType") or "", emp=j.get("employmentType") or "",
                            pay=(j.get("compensation") or {}).get("compensationTierSummary") or "", jd=txt(j.get("descriptionHtml"))[:6000]))
    elif ats == "lever":
        for j in d or []:
            c = j.get("categories") or {}; sr = j.get("salaryRange") or {}
            out.append(dict(ats="lever", board=slug, company=co or slug, title=j.get("text") or "", url=j.get("hostedUrl") or "", ts=pts(j.get("createdAt")),
                            locs=[c.get("location") or ""] + list(c.get("allLocations") or []), remote=(j.get("workplaceType") == "remote"),
                            wp=j.get("workplaceType") or "", emp=c.get("commitment") or "", pay=f"${sr.get('min')} - ${sr.get('max')}" if sr.get("max") else "",
                            jd=txt(j.get("descriptionPlain") or j.get("description"))[:6000]))
    else:
        for j in (d or {}).get("jobs", []) or []:
            jd = txt(j.get("content"))
            out.append(dict(ats="greenhouse", board=slug, company=co or j.get("company_name") or slug, title=j.get("title") or "", url=j.get("absolute_url") or "",
                            ts=pts(j.get("first_published") or j.get("updated_at")), locs=[(j.get("location") or {}).get("name") or ""], remote=False, wp="", emp="",
                            pay=" ".join(re.findall(r"\$[\d,]+(?:\.\d+)?[kK]?\s*(?:-|–|to)\s*\$[\d,]+(?:\.\d+)?[kK]?", jd))[:80], jd=jd[:6000]))
    return out

if __name__ == "__main__":
    out_path, targets = sys.argv[1], sys.argv[2:]
    try: allrows = json.load(open(out_path))
    except Exception: allrows = []
    for t in targets:
        kind, _, rest = t.partition(":")
        spec, _, co = rest.partition("=")
        if kind == "page":
            st, body = fetch(spec, as_json=False)
            links = sorted(set(m.group(0).rstrip("/\"'") for m in ATS_RX.finditer(body or "")))
            print(f"page {spec} [{co}] -> {st} | ATS links: {links[:12]}", flush=True)
            if body:   # keep the page (no second request needed to read it again) and show where its jobs come from
                pdir = out_path + ".pages"; os.makedirs(pdir, exist_ok=True)
                open(os.path.join(pdir, re.sub(r"[^\w.-]+", "_", spec.split("//")[-1])[:120] + ".html"), "w").write(body)
                srcs = sorted(set(urllib.parse.urlsplit(u).hostname or "" for u in re.findall(r"<(?:script|iframe)[^>]+src=[\"']([^\"']+)", body, re.I)) - {""})
                jl = sorted(set(u for u in re.findall(r"href=[\"']([^\"'#]+)", body, re.I) if re.search(r"job|career|position|opening|apply|role", u, re.I)))
                cm = re.findall(r"(?:company[_-]?uid|uid)[\"']?\s*[:=]\s*[\"']([\w.]+)[\"']|token[\"']?\s*[:=]\s*[\"']([\w]{16,})[\"']", body, re.I)
                print(f"   script/iframe hosts: {srcs[:20]}\n   job links: {jl[:25]}\n   comeet uid/token: {cm[:4]}", flush=True)
            continue
        st, d = fetch(API[kind].format(urllib.parse.quote(urllib.parse.unquote(spec))))   # 2026-12-06: unquote first, so a slug stored URL-encoded ("Forward%20Financing") is not double-encoded
        r = rows(kind, spec, co, d) if st == 200 else []
        allrows = [x for x in allrows if not (x["ats"] == kind and x["board"].lower() == spec.lower())] + r
        print(f"{kind}:{spec} [{co}] -> {st} | postings {len(r)}", flush=True)
    json.dump(allrows, open(out_path, "w"))
    print(f"wrote {len(allrows)} postings to {out_path}; refused hosts: {sorted(REFUSED) or 'none'}")
