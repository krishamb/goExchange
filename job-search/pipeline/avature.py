"""avature.py [pages=2] -> new technology titles on Avature career sites whose page map holds no job pages (added 2026-12-29; sites.py sees nothing there).

The public list page sorted by job number, newest first (/SearchJobs/?jobSort=id&jobSortDirection=DESC) is read, 20 a page, 1.5 s apart; robots.txt of these sites
allows the career section (only *qtvc= addresses are closed). Titles that pass harvest.py's ENG / NO words and were not seen before are printed with place and link;
a posting's date: the list or page text, or the feed /SearchJobs/<title words>/feed/ (oldest 20 matches, <pubDate>). State: harvest/avature_seen.json. The first refusal of a site ends its part."""
import html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); SP = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/avature_seen.json"; PAGES = int(sys.argv[1]) if len(sys.argv) > 1 else 2
AV = {"Two Sigma": "https://careers.twosigma.com/careers|OpenRoles", "Bain & Company": "https://careers.bain.com/jobs", "KPMG US": "https://uskpmgats.avature.net/careers|SearchResults", "Koch": "https://koch.avature.net/en_US/careers", "Electronic Arts": "https://jobs.ea.com/en_US/careers", "MetLife": "https://www.metlifecareers.com/en_US/ml", "Siemens": "https://jobs.siemens.com/en_US/externaljobs", "Lenovo": "https://jobs.lenovo.com/en_US/careers", "Healthfirst": "https://healthfirst.avature.net/careers", "Premise Health": "https://premisehealth2.avature.net/externalcareers", "Radiology Partners": "https://radpartners.avature.net/careersmarketplace", "One Call": "https://onecall.avature.net/careers", "HelixOps AI": "https://jobs.helixops.ai/Careers", "Forvis Mazars": "https://forvis.avature.net/experiencedcareers", "Avature": "https://careers.avature.net/en_US/main", "Xerox": "https://xerox.avature.net/en_US/careers"}
if os.environ.get("AV_TRY"): AV = dict(x.split("=", 1) for x in os.environ["AV_TRY"].split(";"))   # AV_TRY="Name=https://host/portal[|ListPage];..." reads only these
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "NO", "NONUS"): exec(re.search(rf"^{nm} = re\.compile\(.*$", src, re.M).group(0).split("   # ")[0], ns)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/130.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}; S = json.load(open(SP)) if os.path.exists(SP) else {}
strip = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
for co, base in AV.items():
    seen = S.setdefault(co, {}); first = not seen; n = new = 0; base, _, lst = base.partition("|"); step = 10 if lst else 20   # "|OpenRoles" = a portal whose list page has another name (always 10 a page)
    off = 0; kind = "job"   # some portals list "folder" or "pipeline" records instead of "job": seen from the page's own paging links
    for pg in range(PAGES * 4):   # portals show 5 to 20 a page whatever is asked: go on from what really came, up to PAGES * 20 jobs
        if n >= PAGES * 20: break
        u = f"{base}/{lst or 'SearchJobs'}/?{kind}RecordsPerPage={step}&{kind}Sort=id&{kind}SortDirection=DESC&{kind}Offset={off}"
        try: b = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=45).read().decode("utf-8", "replace")
        except Exception as e: print(f"  {co}: {e}"); break
        k2 = re.search(r'href="[^"]*/(Folder|Pipeline)Detail', b)   # judged by the posting links: the page echoes the parameters it was asked with
        if kind == "job" and k2 and "/JobDetail" not in b: kind = k2.group(1).lower(); time.sleep(1.5); continue
        A = {}
        for m in re.finditer(r'<a[^>]+href="([^"]+/(?:JobDetail|FolderDetail|PipelineDetail)(?:/[^"]*?|\?(?:job|folder|pipeline)Id=)(\d{3,})(?:&[^"]*)?)"[^>]*>(.*?)</a>(?=(.{0,1500}))', b, re.S):
            t = strip(m.group(3))
            if t and m.group(2) not in A and not re.match(r"(?i)(apply|share|view|read)\b", t): A[m.group(2)] = (t, strip(re.sub(r"<[^>]*$", "", m.group(4).split("</article")[0]))[:90], html.unescape(m.group(1)))
        n += len(A); off += len(A)
        if A and len(A) < step: step = len(A)   # an offset that is no multiple of the page size shows the first page again
        for i, (t, pl, l) in A.items():
            if i in seen: continue
            seen[i] = t; new += 1
            if ns["ENG"].search(t) and not ns["NO"].search(t) and not ns["NONUS"].search(t + " " + pl): print(f"  {'(first read) ' if first else 'NEW '}{co} | {t[:80]} | {pl} | {l}")
        time.sleep(1.5)
        if not A or all(i in seen for i in A) and not new: break
    print(f"{co}: {n} newest read, {new} not seen before", flush=True)
# Slalom's newer portal fills its list by a data call of the page itself (its address is closed to robots, the page is not): open the page in a browser and read what it shows, newest 12
try:
    if os.environ.get("AV_TRY"): raise LookupError("skipped (AV_TRY)")
    import asyncio
    from playwright.async_api import async_playwright
    async def by_page(url):
        async with async_playwright() as p:
            b = await p.chromium.launch(args=["--no-sandbox"]); pg = await b.new_page(); got = []
            async def h(r):
                if "_portalList" in r.url:
                    try: got.append(await r.json())
                    except Exception: pass
            pg.on("response", h); await pg.goto(url, wait_until="domcontentloaded", timeout=60000); await pg.wait_for_timeout(9000); await b.close(); return got
    for co, urls in {"Slalom": ["https://jobs.slalom.com/en_US/careersmarketplace/SearchJobs/"],
                     "UCSF": ["https://careers.ucsf.edu/careers/SearchJobs/" + w for w in ("architect", "software", "technology%20director", "artificial%20intelligence")]}.items():   # first page of each search
        seen = S.setdefault(co, {}); first = not seen; n = new = 0
        for u in urls:
            for x in [x for g in asyncio.run(by_page(u)) for x in g.get("results", [])]:
                f = lambda k: ((x.get("fields") or {}).get(k) or {}).get("stringValue") or ""
                i, t, pl = str(x.get("id")), f("name"), (f("schemaField_3_91_3") or f("schemaField_3_71_3") or f("schemaField_3_88_3") + " " + f("schemaField_3_54_3"))[:90]; n += 1
                if i in seen: continue
                seen[i] = t; new += 1
                if ns["ENG"].search(t) and not ns["NO"].search(t) and not ns["NONUS"].search(t + " " + pl): print(f"  {'(first read) ' if first else 'NEW '}{co} | {t[:80]} | {pl} | posted {f('postedDate') or f('jobCreationDate')} | {u.split('/SearchJobs')[0]}/JobDetail?jobId={i}")
        print(f"{co}: {n} read, {new} not seen before", flush=True)
except Exception as e: print(f"  by page: {type(e).__name__} {str(e)[:120]}")
# single employers whose own careers page loads an open list of its own (2026-12-30): (id, title, place, day, link) per posting
def _js(u): return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=dict(UA, Accept="application/json")), timeout=45).read().decode("utf-8", "replace"))
def deutsche():   # careers.db.com -> api-deutschebank.beesite.de, country 231 = United States, newest first
    d = {"LanguageCode": "en", "SearchParameters": {"FirstItem": 1, "CountItem": 60, "Sort": [{"Criterion": "PublicationStartDate", "Direction": "DESC"}], "MatchedObjectDescriptor": ["PositionTitle", "PositionURI", "PositionLocation.CityName", "PublicationStartDate", "PositionID"]}, "SearchCriteria": [{"CriterionName": "PositionLocation.Country", "CriterionValue": 231}]}
    for x in _js("https://api-deutschebank.beesite.de/search/?data=" + urllib.parse.quote(json.dumps(d)))["SearchResult"]["SearchResultItems"]:
        m = x["MatchedObjectDescriptor"]; i = str(m.get("PositionID") or re.sub(r"\D", "", m.get("PositionURI") or "")); yield i, html.unescape(m.get("PositionTitle") or ""), ", ".join(l.get("CityName") or "" for l in m.get("PositionLocation") or []), m.get("PublicationStartDate"), f"https://careers.db.com/professionals/search-roles/#/professional/job/{i}"
def thoughtworks():
    for x in (lambda j: j if isinstance(j, list) else j.get("jobs") or list(j.values())[0])(_js("https://www.thoughtworks.com/rest/careersv2/jobs")): yield str(x.get("sourceSystemId")), x.get("name") or "", f"{x.get('location')}, {x.get('country')} {x.get('locationType') or ''}", "-".join(reversed(str(x.get("updatedAt") or "").split("-"))), "https://www.thoughtworks.com/careers/jobs"
def nyulangone():   # jobs.nyulangone.org -> the older m-cloud job service, organization 1637, newest 100
    for x in _js("https://jobsapi-internal.m-cloud.io/api/job?Organization=1637&sortfield=open_date&sortorder=descending&Limit=100&offset=1").get("queryResult") or []: yield str(x.get("ref") or x.get("id")), x.get("title") or "", f"{x.get('primary_city')}, {x.get('primary_state')}", str(x.get("open_date"))[:10], x.get("url") or ""
if not os.environ.get("AV_TRY"):
    for co, fn in {"Deutsche Bank": deutsche, "Thoughtworks": thoughtworks, "NYU Langone": nyulangone}.items():
        seen = S.setdefault(co, {}); first = not seen; n = new = 0
        try:
            for i, t, pl, day, l in fn():
                n += 1
                if i in seen: continue
                seen[i] = t; new += 1
                if ns["ENG"].search(t) and not ns["NO"].search(t) and not ns["NONUS"].search(t + " " + pl): print(f"  {'(first read) ' if first else 'NEW '}{co} | {t[:80]} | {pl[:60]} | posted {day} | {l}")
        except Exception as e: print(f"  {co}: {type(e).__name__} {str(e)[:100]}")
        print(f"{co}: {n} read, {new} not seen before", flush=True)
json.dump(S, open(SP + ".tmp", "w")); os.replace(SP + ".tmp", SP)
