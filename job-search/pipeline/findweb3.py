"""findweb3.py <tag> [days=7] -> findweb3.com, a board for crypto / Web3 roles (added 2026-12-30): about 230 engineering roles in 30 days, taken from the employers' own sites.

robots.txt allows everything but /api/ and /admin; the site shows no terms of use (looked for by hand 2026-12-30). Nine list pages of 50 roles, one request each (1.5 s apart), no job page is
opened. A LEAD source: always open the employer's own posting (place, office days, first day, pay) before listing a role. Prints "  + " lines for roles that pass title, gate, pay and window and were
not shown before (fw3_seen.json)."""
import html, json, os, re, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ.setdefault("GATES_NO_CAP", "1"); import gates as g
OUTD = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest"; BLK = os.path.join(HERE, "blocks.json"); H = "findweb3.com"; SEEN = os.path.join(OUTD, "fw3_seen.json")
tag = sys.argv[1] if len(sys.argv) > 1 else "x"; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; CD = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - DAYS * 86400))
PAGES = ["", "/engineering", "/blockchain-developer", "/blockchain", "/crypto", "/defi", "/operations", "/other", "/remote"]; UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"}
src = open(os.path.join(HERE, "harvest.py"), encoding="utf-8").read(); NS = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "JUNIOR"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), NS)
FOREIGN = re.compile(r"(?i)singapore|malaysia|indonesia|hong kong|taiwan|india|china|vietnam|philippines|japan|korea|thailand|emirates|dubai|bhutan|pakistan|kazakhstan|israel|austria|germany|france|spain|portugal|poland|bulgaria|romania|cyprus|malta|ireland|united kingdom|\bUK\b|london|switzerland|netherlands|europe|apac|emea|latam|brazil|mexico|argentina|colombia|canada|australia|nigeria|kenya|south africa|turkey")
def day(s):   # "Dec 29" -> 2026-12-29 (a month later than the present one belongs to last year)
    try: t = time.strptime(s + " " + time.strftime("%Y"), "%b %d %Y")
    except ValueError: return ""
    y = time.gmtime().tm_year - (1 if t.tm_mon > time.gmtime().tm_mon else 0); return f"{y}-{t.tm_mon:02d}-{t.tm_mday:02d}"
def cards(t):
    for u, a in re.findall(r'<a class="JobsPage_row__[^"]*" href="(/job/[0-9a-f]+)">(.*?)</a></li>', t, re.S):
        a = re.sub(r"<svg.*?</svg>", " ", a, flags=re.S); ti = re.search(r'JobsPage_rowTitle__[^"]*"[^>]*>(.*?)</span>', a, re.S); m = re.search(r'JobsPage_rowMeta__[^"]*">(.*)', a, re.S)
        p = [x.strip() for x in re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "|", m.group(1)))).split("|") if x.strip() not in ("", "\u00b7")] if m else []
        if ti and len(p) >= 2: yield dict(url=f"https://{H}{u}", title=html.unescape(ti.group(1)).strip(), company=p[0], day=day(p[-1]), loc=" / ".join(x for x in p[1:-1] if "$" not in x), pay=" ".join(x for x in p[1:-1] if "$" in x))
def main():
    if time.time() < float(json.load(open(BLK)).get(H, {}).get("until", 0)): print("paused:", H); return
    A, n = {}, 0
    for c in PAGES:
        try: t = urllib.request.urlopen(urllib.request.Request(f"https://{H}/jobs{c}", headers=UA), timeout=60).read(5000000).decode("utf-8", "replace"); n += 1
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 406, 429, 503):
                b = json.load(open(BLK)); b[H] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}; json.dump(b, open(BLK + ".fw", "w"), indent=1); os.replace(BLK + ".fw", BLK)
            print("REFUSED or gone", e.code, c); break
        except Exception as e: print("no answer", c, str(e)[:60]); break
        for k in cards(t): A.setdefault(k["url"], k)
        time.sleep(1.5)
    seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}; W = [x for x in A.values() if x["day"] >= CD]; C, OUT = {}, []
    RO = {(g.key(v.get("company") or ""), g.norm(v.get("title") or "")) for v in json.load(open(os.path.join(HERE, "reviewed_out.json"))).values() if isinstance(v, dict)}
    LS = {(g.key(x.get("company") or ""), g.norm(x.get("title") or "")) for x in json.load(open(os.path.join(HERE, "rows.json")))}
    for x in sorted(W, key=lambda x: x["day"], reverse=True):
        k = (g.key(x["company"]), g.norm(x["title"])); t = x["title"]; us = re.search(r"(?i)united states|\bUS\b|anywhere|worldwide|americas|\bNA\b|remote$", x["loc"])
        why = "title" if not NS["ENG"].search(t) or NS["NO"].search(t) or NS["JUNIOR"].search(t) else "abroad" if FOREIGN.search(x["loc"]) and not us else "listed" if k in LS else "judged before" if k in RO else ""
        if not why: ok, r = g.allow(x["company"], t, x["url"]); why = "" if ok else "gate: " + r[:40]
        if not why:
            m = [float(v) * 1000 for v in re.findall(r"\$([\d.]+)k", x["pay"])]
            if m and max(m) < (250000 if re.search(r"\b(vp|svp|evp|avp|vice president)\b", t, re.I) else 180000): why = "pay"
        if not why and x["url"] in seen: why = "shown before"
        if why: C[why] = C.get(why, 0) + 1; continue
        seen[x["url"]] = x["day"]; OUT.append(x); print(f"  + {x['day'][5:]} | {x['company'][:28]:28} | {t[:78]:78} | {x['loc'][:40]:40} | {x['pay']} | {x['url']}")
    json.dump(OUT, open(os.path.join(OUTD, f"fw3_{tag}.json"), "w")); json.dump(seen, open(SEEN, "w")); print(f"findweb3 {tag}: {n} pages, {len(A)} roles, {len(W)} since {CD}, new {len(OUT)} | {C}")
if __name__ == "__main__": main()
