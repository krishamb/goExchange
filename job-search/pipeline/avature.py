"""avature.py [pages=2] -> new technology titles on Avature career sites whose page map holds no job pages (added 2026-12-29; sites.py sees nothing there).

The public list page sorted by job number, newest first (/SearchJobs/?jobSort=id&jobSortDirection=DESC) is read, 20 a page, 1.5 s apart; robots.txt of these sites
allows the career section (only *qtvc= addresses are closed). Titles that pass harvest.py's ENG / NO words and were not seen before are printed with place and link;
a posting's date: the list or page text, or the feed /SearchJobs/<title words>/feed/ (oldest 20 matches, <pubDate>). State: harvest/avature_seen.json. The first refusal of a site ends its part."""
import html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); SP = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/avature_seen.json"; PAGES = int(sys.argv[1]) if len(sys.argv) > 1 else 2
AV = {"Electronic Arts": "https://jobs.ea.com/en_US/careers", "MetLife": "https://www.metlifecareers.com/en_US/ml", "Siemens": "https://jobs.siemens.com/en_US/externaljobs", "Lenovo": "https://jobs.lenovo.com/en_US/careers", "Slalom": "https://jobs.slalom.com/en_US/careersmarketplace"}
src = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for nm in ("ENG", "NO", "NONUS"): exec(re.search(rf"^{nm} = re\.compile\(.*$", src, re.M).group(0).split("   # ")[0], ns)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/130.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}; S = json.load(open(SP)) if os.path.exists(SP) else {}
strip = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
for co, base in AV.items():
    seen = S.setdefault(co, {}); first = not seen; n = new = 0
    for pg in range(PAGES):
        u = f"{base}/SearchJobs/?jobRecordsPerPage=20&jobSort=id&jobSortDirection=DESC&jobOffset={pg * 20}"
        try: b = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=45).read().decode("utf-8", "replace")
        except Exception as e: print(f"  {co}: {e}"); break
        A = {}
        for m in re.finditer(r'<a[^>]+href="([^"]+/JobDetail/[^"]*?(\d{3,}))"[^>]*>(.*?)</a>(?=(.{0,1500}))', b, re.S):
            t = strip(m.group(3))
            if t and m.group(2) not in A and not re.match(r"(?i)(apply|share|view|read)\b", t): A[m.group(2)] = (t, strip(re.sub(r"<[^>]*$", "", m.group(4).split("</article")[0]))[:90], html.unescape(m.group(1)))
        n += len(A)
        for i, (t, pl, l) in A.items():
            if i in seen: continue
            seen[i] = t; new += 1
            if ns["ENG"].search(t) and not ns["NO"].search(t) and not ns["NONUS"].search(t + " " + pl): print(f"  {'(first read) ' if first else 'NEW '}{co} | {t[:80]} | {pl} | {l}")
        time.sleep(1.5)
        if not A or all(i in seen for i in A) and not new: break
    print(f"{co}: {n} newest read, {new} not seen before", flush=True)
json.dump(S, open(SP + ".tmp", "w")); os.replace(SP + ".tmp", SP)
