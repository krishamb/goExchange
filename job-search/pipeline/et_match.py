"""et_match.py [days=8] -> names the employers behind ExecThread's hidden listings (added 2026-12-29).

ExecThread hides the company of most listings but keeps the title. Other sources (remexec.py's cards, all saved *raw*.json postings) name it: same title words in any order,
"VP" = "Vice President", "Sr" = "Senior". Reads <harvest>/et_hidden.json (address -> title, place, pay, day, text; written by execthread.py / et_hidden.py) and prints for each
hidden listing the employers that posted the same title, then the employer-owned ones ("Hiring Company Hidden Company" in the text) that stay without a name, with their company line.
A match is only a hint: compare pay, place and company line, then open the employer's own posting."""
import collections, glob, json, os, re, sys, time
OUTD = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest"
DAYS = float(sys.argv[1]) if len(sys.argv) > 1 else 8; CD = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - DAYS * 86400))
STOP = {"of", "the", "and", "remote", "us", "usa", "a", "for", "in"}
def key(t): return " ".join(sorted(set(re.sub(r"[^a-z0-9]+", " ", re.sub(r"\bsvp\b", "senior vice president", re.sub(r"\bvp\b", "vice president", re.sub(r"\bsr\b\.?", "senior", t.lower())))).split()) - STOP))
def day(x):
    v = x.get("ts") or x.get("day") or ""
    return time.strftime("%Y-%m-%d", time.gmtime(v)) if isinstance(v, (int, float)) else str(v)[:10]
def main():
    E = {u: x for u, x in json.load(open(os.path.join(OUTD, "et_hidden.json"))).items() if not x.get("company") and x["day"] >= CD}; want = {key(x["title"]) for x in E.values()}
    idx = collections.defaultdict(collections.OrderedDict)
    for f in sorted(glob.glob(OUTD + "/re_*_raw.json"), reverse=True) + [f for f in glob.glob(OUTD + "/*raw*.json") if "allwin" not in f and "/re_" not in f and time.time() - os.path.getmtime(f) < 6 * 86400]:
        try: d = json.load(open(f))
        except Exception: continue
        for x in d if isinstance(d, list) else []:
            if isinstance(x, dict) and x.get("title") and x.get("company"):
                k = key(x["title"])
                if k in want: idx[k].setdefault(re.sub(r"[^a-z0-9]", "", x["company"].lower()), (day(x), x["company"], x["title"], str(x.get("locs") or x.get("loc") or "")[:40], str(x.get("pay") or "")[:32], x.get("url") or ""))
    done, open_ = set(), []
    for u, x in sorted(E.items(), key=lambda kv: kv[1]["day"], reverse=True):
        k = key(x["title"]); own = "Hiring Company Hidden Company" in x["text"]; m = list(idx.get(k, {}).values())
        if x["title"] in done: continue
        done.add(x["title"])
        if m and len(m) <= 12 and len(k.split()) >= 3:
            print(f"\n{x['day'][5:]} | {x['title'][:84]} | {x['place'][:44]} | {x['pay']} | {'employer-owned' if own else 'recruiter'}")
            for y in m[:6]: print(f"      {y[0]} | {y[1][:34]} | {y[2][:64]} | {y[3]} | {y[4]} | {y[5][:100]}")
        elif own: open_.append((u, x))
    print(f"\nemployer-owned, still without a name: {len(open_)}")
    for u, x in open_:
        c = re.findall(r"About the Company (.*?)(?: Show More|$)", x["text"]); print(f"  {x['day'][5:]} | {x['title'][:80]} | {x['place'][:44]} | {x['pay']} | {(c[-1] if c else '')[:170]}")
if __name__ == "__main__": main()
