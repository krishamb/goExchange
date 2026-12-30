"""aijobsai.py <tag> -> aijobs.ai, a board for AI companies' roles (added 2026-12-30). robots.txt closes the job pages (/job/) and leaves the list pages open; its terms page is an unfilled template.
Only the list is read (18 roles a page, newest first, 1.5 s apart) until a page holds nothing younger than a week: about two to five requests a day. The cards show title, company, place and age in days,
no link to the employer: a LEAD source. Look the role up on the employer's own board (many are Greenhouse boards: put the board's name first in gh_first.txt for the next round)."""
import html, json, os, re, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ.setdefault("GATES_NO_CAP", "1"); import gates as g
OUTD = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest"; BLK = os.path.join(HERE, "blocks.json"); H = "aijobs.ai"; SEEN = os.path.join(OUTD, "aij_seen.json")
tag = sys.argv[1] if len(sys.argv) > 1 else "x"; UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"}
src = open(os.path.join(HERE, "harvest.py"), encoding="utf-8").read(); NS = {"re": re}
for nm in ("ENG", "LEVEL", "NO", "JUNIOR"): exec(re.search(rf"^{nm} = re\.compile\(.*\)$", src, re.M).group(0), NS)
ABROAD = re.compile(r"(?i)india|argentina|canada|united kingdom|germany|france|spain|poland|brazil|mexico|israel|singapore|australia|japan|netherlands|ireland|\bEU\b|emea|colombia|portugal|romania|switzerland|sweden|denmark")
def cards(t):
    for u, b in re.findall(r'<a href="(https://aijobs\.ai/job/[^"]+)"[^>]*>(.*?)</a>', t, re.S):
        x = [v for v in (re.sub(r"\s+", " ", html.unescape(v)).strip() for v in re.sub(r"<[^>]+>", "\n", b).split("\n")) if v]
        if len(x) >= 3: yield dict(url=u, title=x[0], age=x[1], rest=[v for v in x[2:] if v not in ("Full Time", "Salary:")])
def main():
    if time.time() < float(json.load(open(BLK)).get(H, {}).get("until", 0)): print("paused:", H); return
    A, n = {}, 0
    for p in range(1, 21):
        try: t = urllib.request.urlopen(urllib.request.Request(f"https://{H}/jobs?page={p}", headers=UA), timeout=60).read(4000000).decode("utf-8", "replace"); n += 1
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 406, 429, 503):
                b = json.load(open(BLK)); b[H] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}; json.dump(b, open(BLK + ".aj", "w"), indent=1); os.replace(BLK + ".aj", BLK)
            print("REFUSED or gone", e.code); break
        except Exception as e: print("no answer", str(e)[:60]); break
        L = list(cards(t)); new = [k for k in L if k["url"] not in A]
        for k in L: A.setdefault(k["url"], k)
        if not new or not any(re.match(r"\d+[DHMS]$|now|just", k["age"], re.I) for k in L): break
        time.sleep(1.5)
    seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}; C, m = {}, 0
    for x in A.values():
        if not re.match(r"\d+[DHMS]$|now|just", x["age"], re.I): C["a week or older"] = C.get("a week or older", 0) + 1; continue
        t = x["title"]; co = next((v for v in x["rest"] if not re.match(r"(?i)remote$|part time|contract|intern|freelance|temporary|\$|up to", v)), "")
        why = "title" if not NS["ENG"].search(t) or NS["NO"].search(t) or NS["JUNIOR"].search(t) else "abroad" if ABROAD.search(" ".join(x["rest"]) + " " + t) else ""
        if not why: ok, r = g.allow(co, t, x["url"]); why = "" if ok else "gate: " + r[:40]
        if not why and x["url"] in seen: why = "shown before"
        if why: C[why] = C.get(why, 0) + 1; continue
        seen[x["url"]] = time.strftime("%Y-%m-%d", time.gmtime()); m += 1; print(f"  + {x['age']:3} | {co[:30]:30} | {t[:78]:78} | {' / '.join(x['rest'])[:70]}")
    json.dump(seen, open(SEEN, "w")); print(f"aijobsai {tag}: {n} pages, {len(A)} roles, new {m} | {C}")
if __name__ == "__main__": main()
