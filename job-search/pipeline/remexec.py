"""remexec.py <tag> [days=7] [category,category] -> remoteexecutivejobs.com: about 3,000 remote director / VP / head / chief roles in the US (added 2026-12-29).

robots.txt allows everything (one map index, no job map). The list pages carry title, company, place, pay and posting day of every role (12 a page), so no job page
is opened. The site's own data comes from another job board: it is a LEAD source, found on the day a role is posted (a VP of Engineering role stood here hours after
the employer published it). Always open the employer's own posting before listing or applying: place, true first day, requirements.
Categories read: executive-technology, executive-data, executive-product, executive-general, executive-strategy (all pages, 1 request at a time, RE_GAP 1.5 s, ~5 min).
Output: <scratchpad>/harvest/re_<tag>_raw.json (all cards), re_<tag>.json (new ones that pass title, gate and window). re_seen.json: printed before."""
import html, json, os, re, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ.setdefault("GATES_NO_CAP", "1"); import gates as g
OUTD = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest"; BLK = os.path.join(HERE, "blocks.json"); H = "remoteexecutivejobs.com"
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; CD = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - DAYS * 86400))
CATS = sys.argv[3].split(",") if len(sys.argv) > 3 else ["executive-technology", "executive-data", "executive-product", "executive-general", "executive-strategy"]
GAP = float(os.environ.get("RE_GAP") or 1.5); SEEN = os.path.join(OUTD, "re_seen.json"); UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36"}
src = open(os.path.join(HERE, "harvest.py")).read(); NS = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "JUNIOR"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), NS)
def get(u):
    try: return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60).read(5000000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            b = json.load(open(BLK)); b[H] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            json.dump(b, open(BLK + ".re", "w"), indent=1); os.replace(BLK + ".re", BLK); print("REFUSED", e.code, u, flush=True); return None
        return ""
    except Exception: return ""
def cards(t):
    for a in re.findall(r'<article class="job-row.*?</article>', t, re.S):
        x = lambda rx: html.unescape(re.sub(r"<[^>]+>", " ", (re.search(rx, a, re.S) or [0, ""])[1])).strip()
        yield dict(url="https://" + H + x(r'class="job-row-link" href="([^"]+)"'), title=re.sub(r"\s+", " ", x(r'class="job-row-link"[^>]*>(.*?)</a>')), company=x(r'class="job-row-company">(.*?)</span>'),
                   loc=x(r'class="job-row-location">(.*?)</span>'), pay=x(r'class="job-row-salary">(.*?)</span>'), day=x(r'<time datetime="([^"]+)"'))
def main():
    if time.time() < float(json.load(open(BLK)).get(H, {}).get("until", 0)): print("paused:", H); return
    A = {}; stop = False
    for c in CATS:
        n = 0
        for p in range(1, 120):
            t = get(f"https://{H}/categories/{c}/" + (f"page/{p}/" if p > 1 else "")); time.sleep(GAP)
            if t is None: stop = True; break
            K = list(cards(t)); new = [k for k in K if k["url"] not in A]
            for k in K: A.setdefault(k["url"], dict(k, cat=c)); n += 1
            if not K or f"/page/{p + 1}/" not in t: break
        print(f"  {c}: {n} cards, {p} pages", flush=True); json.dump(list(A.values()), open(os.path.join(OUTD, f"re_{tag}_raw.json"), "w"))
        if stop: break
    seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}; W = [x for x in A.values() if x["day"] >= CD or not x["day"]]   # about one card in five has no date: shown once as "undated" (look the day up on the employer's own page)
    RO = {(g.key(v.get("company") or ""), g.norm(v.get("title") or "")) for v in json.load(open(os.path.join(HERE, "reviewed_out.json"))).values() if isinstance(v, dict)}; OUT, C = [], {}
    LS = {(g.key(x.get("company") or ""), g.norm(x.get("title") or "")) for x in json.load(open(os.path.join(HERE, "rows.json")))}
    for x in sorted(W, key=lambda x: x["day"], reverse=True):
        k = (g.key(x["company"]), g.norm(x["title"])); t = x["title"]
        why = "title" if not NS["ENG"].search(t) or NS["NO"].search(t) or NS["JUNIOR"].search(t) else "listed" if k in LS else "judged before" if k in RO else ""
        if not why: ok, r = g.allow(x["company"], t, x["url"]); why = "" if ok else "gate: " + r[:40]
        if not why:
            m = [float(v.replace(",", "")) * (1000 if u else 1) for v, u in re.findall(r"\$([\d,.]+)(k?)", x["pay"], re.I)]
            if m and max(m) < (250000 if re.search(r"\b(vp|svp|evp|avp|vice president)\b", t, re.I) else 180000): why = "pay"
        if why: C[why] = C.get(why, 0) + 1; continue
        if x["url"] in seen: C["shown before"] = C.get("shown before", 0) + 1; continue
        seen[x["url"]] = x["day"] or "undated"; OUT.append(x); print(f"  + {x['day'][5:] or 'undated'} | {x['company'][:28]:28} | {t[:78]:78} | {x['loc'][:26]:26} | {x['pay']}", flush=True)
    json.dump(OUT, open(os.path.join(OUTD, f"re_{tag}.json"), "w")); json.dump(seen, open(SEEN, "w")); print(f"remexec {tag}: {len(A)} roles, {sum(1 for x in W if x["day"])} since {CD}, {sum(1 for x in W if not x["day"])} undated, new {len(OUT)} | {C}")
if __name__ == "__main__": main()
