"""comeet.py <tag> [days=7] -> US openings on Comeet career pages (added 2026-12-29).

One page per employer (www.comeet.com/jobs/<employer>/<id>; robots.txt leaves /jobs open, 1.2 s apart) holds every opening as JSON.
Comeet shows only the last update, not the posting day. The day comes from the posting number: "AB.CDE" is the running number
0xDCABE (tested on 816 openings: the numbers follow time; 490,500 = Dec 19 2026, 491,281 = Dec 28 2026). An opening is at most as old as the
earliest update among all openings with a higher number, so that date is used.
Employers: comeet_boards.json plus every Comeet address in the harvest files of the last 9 days (new ones are added to the file).
Comeet forms carry reCAPTCHA: Apply Myself only.
"""
import glob, html, json, os, re, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gates as g
HERE = os.path.dirname(os.path.abspath(__file__)); SC = os.environ.get("SCRATCH", "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad")
tag = sys.argv[1]; DAYS = int(sys.argv[2]) if len(sys.argv) > 2 else 7
CUT = time.strftime("%Y-%m-%d", time.gmtime(time.time() - DAYS * 86400)); BF = os.path.join(HERE, "comeet_boards.json")
S = open(os.path.join(HERE, "harvest.py")).read(); ns = {"re": re}
for n in ("ENG", "LEVEL", "NO", "JUNIOR"): exec(re.search(rf"^{n} = re\.compile\(.*\)$", S, re.M).group(0), ns)
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()
US = re.compile(r"(?i)united states|\bUSA?\b|new york|san francisco|california|palo alto|bay area|remote - us")

def employers():
    B = json.load(open(BF)) if os.path.exists(BF) else {}
    for f in glob.glob(os.path.join(SC, "harvest", "*raw*.json")):
        if os.path.getmtime(f) < time.time() - 9 * 86400 or os.path.getsize(f) > 200e6: continue
        for c, u in re.findall(r"comeet\.com?/jobs/([A-Za-z0-9_.-]+)/([0-9A-Fa-f]{2}\.[0-9A-Fa-f]{3})", open(f, errors="replace").read()): B.setdefault(u.upper(), c.lower())
    json.dump(B, open(BF + ".tmp", "w"), indent=1); os.replace(BF + ".tmp", BF); return B

def number(url):
    m = re.search(r"/([0-9A-F]{2})\.([0-9A-F])([0-9A-F])([0-9A-F])(?:-[0-9A-F.]+)?/?$", url or "")
    return int(m.group(3) + m.group(2) + m.group(1) + m.group(4), 16) if m else 0

def main():
    P, bad = [], 0
    for u, c in employers().items():
        try:
            q = urllib.request.Request(f"https://www.comeet.com/jobs/{c}/{u}", headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36", "Accept": "text/html"})
            t = urllib.request.urlopen(q, timeout=30).read().decode("utf-8", "replace")
        except Exception as e:
            print("  ", c, str(e)[:70], flush=True); bad += 1
            if re.search(r"40[136]|429|503", str(e)): print("comeet", tag, "STOPPED: refused"); break
            time.sleep(1.2); continue
        m = re.search(r"COMPANY_POSITIONS_DATA\s*=\s*(\[.*?\]);\s*\n", t, re.S)
        for x in (json.loads(m.group(1)) if m else []):
            url = x.get("url_comeet_hosted_page") or x.get("url_active_page") or ""; P.append((number(url), (x.get("time_updated") or "")[:10], x, url, c))
        time.sleep(1.2)
    P.sort(key=lambda p: p[0], reverse=True); best, raw = "9999", []
    for n, up, x, url, c in P:
        if up: best = min(best, up)
        l = x.get("location") or {}; loc = l.get("name") or ""
        if not (l.get("country") == "US" or US.search(loc)): continue
        d = (x.get("custom_fields") or {}).get("details") or []
        raw.append({"ats": "comeet", "company": x.get("company_name") or c, "title": x.get("name") or "", "url": url, "apply_url": url, "posted": best, "locs": [loc], "location": loc,
                    "workplace": x.get("workplace_type") or "", "level": x.get("experience_level") or "", "jd": " ".join(txt(z.get("value")) for z in d), "updated": up})
    json.dump(raw, open(os.path.join(SC, "harvest", f"cm_{tag}_raw.json"), "w")); kept, soft = [], []
    for r in raw:
        t = r["title"]
        if r["posted"] < CUT or not ns["ENG"].search(t) or ns["JUNIOR"].search(t): continue
        if ns["NO"].search(t): soft.append(r); continue
        ok, why = g.allow(r["company"], t, r["url"], strict=False)
        if ok and (ns["LEVEL"].search(t) or re.search(r"(?i)senior|management|director", r["level"])): r["note"] = "Comeet date = latest possible posting day"; kept.append(r)
    json.dump(kept, open(os.path.join(SC, "harvest", f"cm_{tag}.json"), "w"), indent=1); json.dump(soft, open(os.path.join(SC, "harvest", f"cms_{tag}_soft.json"), "w"), indent=1)
    print(f"comeet {tag}: {len(P)} openings at {len(set(p[4] for p in P))} employers, {len(raw)} US, {sum(r['posted'] >= CUT for r in raw)} in the window, kept {len(kept)}, soft {len(soft)}, errors {bad}")
    for r in kept: print("  ", r["posted"], r["company"], "|", r["title"], "|", r["location"], "|", r["workplace"], "|", r["url"])

if __name__ == "__main__": main()
