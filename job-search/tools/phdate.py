"""phdate.py <url>... -> Phenom career pages keep the real posting day in "postedDate" (the JSON-LD datePosted is often just the last refresh)."""
import re, sys, time, urllib.request, html
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36"}
for u in sys.argv[1:]:
    try: b = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read().decode("utf-8", "replace")
    except Exception as e: print(u[:120], "|", e); continue
    q = lambda k: sorted(set(re.findall(rf'"{k}"\s*:\s*"([^"]{{8,40}})"', b)))
    print(html.unescape((re.findall(r"<title>([^<]*)", b) or ["?"])[0])[:70], "| datePosted", q("datePosted"), "| postedDate", q("postedDate"), "| created", q("dateCreated"), "| updated", q("jobUpdatedDate"), "| phenom", "phenompeople" in b, "|", u[:100]); time.sleep(1.2)
