"""termscheck.py <host> [...] -> what a site's own terms page says about robots, scraping and automated access (added 2026-12-30: two directories had an open robots.txt but terms that
forbid automated reading). Per host: the home page (to find the terms link), then the terms page; nothing else. Prints the clauses; state: harvest/terms_seen.json."""
import html, json, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlsplit
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from never_hosts import never, closed
SP = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/terms_seen.json"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
KEY = re.compile(r"(?i)\b(?:robots?|spiders?|crawl\w*|scrap(?:e|ing|er|ers)|data[- ]?min\w*|harvest\w*|automat(?:ed|ic) (?:means|device|system|script|program|process|tool|software|quer|access|data)\w*|bulk (?:download|extract|cop)\w*|systematic(?:ally)?|AI (?:agents?|training)|bots?)\b")
def get(u):
    p = subprocess.run(["curl", "-s", "-m", "30", "-L", "-A", UA, "-w", "\n%{http_code} %{url_effective}", u], capture_output=True, text=True, errors="replace").stdout
    b, _, t = p.rpartition("\n"); c, _, e = t.partition(" "); return c, e, b
def text(b): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", "", b, flags=re.S)))).strip()
def one(h):
    w = never(h)
    if w: return h, "never: " + w, "", []
    c, e, b = get(f"https://{h}/")
    if c in ("401", "403", "406", "429", "503"): return h, f"home page answers {c}", "", []
    L = [(re.sub(r"<[^>]+>", " ", t).strip().lower(), u) for u, t in re.findall(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', b, re.S)]
    C = [u for t, u in L if (len(t) < 45 and re.search(r"\bterms\b|conditions|user agreement", t)) or re.search(r"/(?:[\w-]*-)?(?:terms|tos|user-agreement|conditions-of-use)(?:[-/.?#]|$)", u, re.I)]
    C = list(dict.fromkeys(urljoin(e or f"https://{h}/", u) for u in C if not u.startswith(("mailto:", "javascript:"))))[:2] or [f"https://{h}/terms", f"https://{h}/terms-of-service", f"https://{h}/terms-of-use"]
    for u in C:
        if never(urlsplit(u).netloc) or closed(u): continue
        time.sleep(1.5); c, e, b = get(u)
        if c in ("401", "403", "406", "429", "503"): return h, f"terms page answers {c}", u, []
        t = text(b)
        if c != "200" or len(t) < 1500: continue
        out, last = [], -999
        for m in KEY.finditer(t):
            if m.start() - last < 260: continue
            last = m.start(); out.append(t[max(0, m.start() - 170):m.end() + 190])
        return h, f"terms read ({len(t)} characters)", e, out[:4]
    return h, "no terms page found", "", []
if __name__ == "__main__":
    old = json.load(open(SP)) if os.path.exists(SP) else {}
    with ThreadPoolExecutor(8) as ex:
        for h, st, u, cl in ex.map(one, sys.argv[1:]):
            print(f"\n== {h}: {st} {u}"); [print("   ...", x) for x in cl]; old[h] = {"state": st, "url": u, "clauses": cl, "at": time.strftime("%Y-%m-%d")}
    json.dump(old, open(SP + ".tmp", "w"), indent=1); os.replace(SP + ".tmp", SP)
