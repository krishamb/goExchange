"""searchfirms.py [--all] -> new technology-leadership searches on the public lists of executive-search firms (added 2026-12-29).

One page per firm and day (robots.txt read 2026-12-30: all open). These firms name the employer; the lists carry no dates, so a title counts from the day it is first seen
here (the first run only fills harvest/searchfirms_seen.json; --all prints everything that fits). DSG's detail pages (www.dsgco.com) refuse scripts: look the search up on
the employer's own site. Its search numbers rise by about 25 a week (23756 on 2026-12-30)."""
import html, json, os, re, sys, time, urllib.request
SP = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/searchfirms_seen.json"; S = json.load(open(SP)) if os.path.exists(SP) else {}; FIRST = not S; ALL = "--all" in sys.argv
P = {"DSG / Koya / Storbeck": "https://diversifiedsearchgroup.com/active-searches/", "Isaacson Miller": "https://www.imsearch.com/current-searches/open-searches", "DRG Talent": "https://www.drgtalent.com/our-searches/",
     "Academic Search": "https://www.academicsearch.org/open-searches-public/", "Greenwood Asher": "https://www.greenwoodsearch.com/current-opportunities", "Parker": "https://www.parkersearch.com/opportunities", "Slone Partners": "https://slonepartners.com/for-candidates/active-searches/"}
TI = re.compile(r"\bchief (?:technology|information|digital|product|data|ai|artificial|innovation|analytics|transformation)|\b(?:cto|cio|cpo|cdo)\b|\b(?:vice president|vp|svp|evp|avp|head|director|managing director)\b[^|]{0,40}\b(?:engineering|technolog|information|digital|software|product|data\b|ai\b|artificial|platform|architect|cyber|innovation)", re.I)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/130.0 Safari/537.36", "Accept": "text/html,*/*", "Accept-Language": "en-US,en;q=0.9"}; now = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600))
for firm, u in P.items():
    try: b = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=45).read(6000000).decode("utf-8", "replace")
    except Exception as e: print(f"{firm}: {e}"); continue
    b = re.sub(r"(?s)<(script|style).*?</\1>", " ", b); n = 0
    A = [(m.group(1), m.group(2)) for m in re.finditer(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', b, re.S)] + [("", m.group(2)) for m in re.finditer(r"<(h[2-5]|li|td)[^>]*>(.*?)</\1>", b, re.S)]
    for l, t in A:
        t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()
        if not 8 < len(t) < 220 or not TI.search(t) or re.search(r"(?i)\bdean\b|philanthrop|advancement|fundrais|development (?:director|officer)|litigation|facilities", t): continue
        k = firm + "|" + re.sub(r"\W+", " ", t.lower()).strip()[:120]; n += 1
        if k in S and not ALL: continue
        new = k not in S; S.setdefault(k, now)
        if ALL or not FIRST: print(f"  {'NEW ' if new else S[k]} {firm} | {t[:170]} | {l[:130]}")
    print(f"{firm}: {n} technology-leadership lines", flush=True); time.sleep(1.5)
json.dump(S, open(SP + ".tmp", "w"), indent=0); os.replace(SP + ".tmp", SP)
