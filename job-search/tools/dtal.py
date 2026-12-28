"""dtal.py [n] -> read job pages of jobs.disabilitytalent.org (robots.txt allows all but /rss/, crawl delay 1 s), most senior titles first.
Prints employer, title, place, date, pay hint and the employer's own link. Stops at the first refusal. Pages are saved in probe/dtal/p."""
import json, os, re, sys, time, html, urllib.request, urllib.error
SC = "/tmp/claude-0/s/909031606041/scratchpad"; D = SC + "/probe/dtal"; N = int(sys.argv[1]) if len(sys.argv) > 1 else 40
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
F = json.load(open(D + "/fit.json"))
def rk(t):
    for i, r in enumerate((r"chief|\bcto\b|\bcio\b|head-of", r"vice-president|\bvp\b|\bsvp\b|\bevp\b|managing-director", r"director", r"principal|distinguished|fellow", r"engineering-manager|staff", r"architect|lead", r"senior|sr-")):
        if re.search(r, t): return i
    return 9
F.sort(key=lambda o: (rk(o[1]), o[0] and -int(o[0].replace("-", "")))); done = set(json.load(open(D + "/done.json"))) if os.path.exists(D + "/done.json") else set(); k = 0; rows = json.load(open(D + "/rows.json")) if os.path.exists(D + "/rows.json") else []
for d, t, u in F:
    if u in done: continue
    if k >= N: break
    k += 1
    try: h = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=25).read().decode("utf8", "replace")
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, t[:60]); 
        if e.code in (401, 403, 406, 429, 503): break
        done.add(u); time.sleep(1.2); continue
    except Exception as e: print("ERR", type(e).__name__, t[:60]); time.sleep(1.2); continue
    done.add(u); J = {}
    for m in re.finditer(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', h, re.S):
        try: j = json.loads(m.group(1).strip(), strict=False)
        except Exception: continue
        for q in (j if isinstance(j, list) else [j]):
            if isinstance(q, dict) and q.get("@type") == "JobPosting": J = q
    txt = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(J.get("description") or ""))))
    org = J.get("hiringOrganization"); org = org.get("name") if isinstance(org, dict) else org
    L = J.get("jobLocation"); L = L if isinstance(L, list) else [L]; loc = "; ".join(", ".join(str(a) for a in ((q or {}).get("address") or {}).values() if isinstance(a, str) and a not in ("PostalAddress",)) for q in L if isinstance(q, dict))[:120]
    links = [x for x in re.findall(r'href="(https?://[^"]+)"', h) if "disabilitytalent" not in x and not re.search(r"facebook|twitter|linkedin\.com/(share|company)|instagram|google|youtube|jquery|cdn|fonts|\.css|\.js|jobboard|threads|bsky|w3\.org", x)]
    pay = re.search(r"\$ ?\d{2,3},\d{3}[^.]{0,60}", txt); rows.append({"company": org, "title": J.get("title") or t, "loc": loc, "date": (J.get("datePosted") or "")[:10], "map": d, "text": txt[:9000], "links": links[:4], "url": u})
    print(d, "|", org, "|", (J.get("title") or t)[:70], "|", loc[:60], "|", (J.get("datePosted") or "")[:10], "|", pay.group(0)[:50] if pay else "", "|", (links or [""])[0][:90])
    if k % 10 == 0: json.dump(sorted(done), open(D + "/done.json", "w")); json.dump(rows, open(D + "/rows.json", "w"))
    time.sleep(1.2)
json.dump(sorted(done), open(D + "/done.json", "w")); json.dump(rows, open(D + "/rows.json", "w")); print("read", k, "of", len(F))
