"""execthread.py <tag> [days=7] -> execthread.com: executive roles (VP, C-level, head of, director) with place, pay and description (added 2026-12-28).

robots.txt closes /members-only*, /invited*, /recruiters*, /accept-invite*, /review-recruiters*, /jobs? and /jobs/chat?; /job/<slug> pages and /sitemaps/jobs.xml
(~18,700 roles, lastmod = day it was listed) are open. The company is named on about a quarter of the pages; for the rest only members see it, so this is a LEAD
source: match hidden ones to employers' own postings by title, place and pay (offline: raw files of the other readers; 2026-12-28 matches: Mercury, SAP Ariba,
Thyme Care, Banyan Software, Speak, BNY). Many New York "Executive Director / VP" ones are JPMorgan (never). Never sign up or log in there.
2026-12-29: a hidden page that says "Hiring Company Hidden Company" was taken from the employer's OWN careers site; without these words it is a recruiter's
search (nothing to apply to). The line "About the Company" (what it does, public / private, age, head count) usually names the employer after one or two guesses:
check its own careers page (siteboards.py / links) or one search on its Workday page. Found this way: a VP of Engineering role posted the same day.
Only technology leadership titles in the US-remote / Bay Area / New York / New Jersey places are opened; et_seen.json keeps what was printed before.
Output: <scratchpad>/harvest/et_<tag>.json ([{day, title, place, pay, company, url, text}])."""
import concurrent.futures as cf, html, json, os, re, sys, threading, time, urllib.error, urllib.request
import never_hosts; never_hosts.stop("execthread.com")   # 2026-12-30
HERE = os.path.dirname(os.path.abspath(__file__)); BLK = os.path.join(HERE, "blocks.json"); H = "execthread.com"
OUTD = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest"; SEEN = os.path.join(OUTD, "et_seen.json")
tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7; CD = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - DAYS * 86400))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36"}; STOP = threading.Event()
PL = re.compile(r"anywhere-in-(united-states|california|new-york|new-jersey|north-america)|san-francisco|san-jose|new-york|oakland|silicon|newark|jersey-city|princeton")
YES = re.compile(r"chief-(product-)?(and-)?(technology|information|product|digital|data|ai|artificial|innovation|software|architect)|-cto\b|-cio\b|-cpto\b|(head|vice-president|director|vp|svp|evp|president|principal|partner|lead)-?(of-|global-|enterprise-|senior-|technical-|product-)*.*(engineering|software|technology|platform|architect|artificial|-ai\b|-ai-|machine-learning|data|product|digital-asset|blockchain|crypto|fintech|digital|infrastructure|payments)|head-of-(ai|product|data|platform|engineering|technology)|general-manager.*(ai|platform|software)")
NOT = re.compile(r"sales|marketing|clinical|regulatory|investment-banking|audit|real-estate|partnership|field-application|civil|transit|rail|construction|mechanical|manufactur|account|recruit|talent|human|legal|counsel|finance-|tax|nurs|medical|pharma|oncolog|business-development|customer-success|solutions-engineering|supply|procure|estimat|water|structural|energy|electrical|facilit|security-officer|ciso|hvac|merch|fashion|interior|food|wealth-client|underwrit|claims|communications|hardware|semiconductor|quality|validation|process|chemical|environmental|geotech|low-carbon|impact-officer|product-support|public-affairs|hr-business|logistics|cofounder|co-founder")
def get(u):
    if STOP.is_set(): return ""
    try: return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60).read(12000000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503) and not STOP.is_set():
            STOP.set(); b = json.load(open(BLK)); b[H] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            json.dump(b, open(BLK + ".et", "w"), indent=1); os.replace(BLK + ".et", BLK); print("REFUSED", e.code, u, flush=True)
        return ""
    except Exception: return ""
def one(a):
    d, u = a; t = get(u); time.sleep(1.0)
    if not t: return None
    x = re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<(script|style).*?</\1>|<[^>]+>", " ", t))); i = x.find("Search Jobs with AI Log In Sign Up"); x = x[i + 34:].strip() if i > 0 else x
    co = (re.search(r"Submitted (?:today|yesterday|\d+ \w+ ago) Hiring Company (.{2,60}?) Apply Now", x) or [0, ""])[1]
    return dict(day=d, title=re.split(r" Submitted | Remote \(anywhere| Greater [A-Z]", x)[0].strip()[:120], place=(re.search(r"Locations?: (.{4,160}?)(?= The Company|Hiring Company| [A-Z][a-z]+ [a-z]+ )", x) or [0, ""])[1][:120], pay=(re.search(r"USD (\$[\d,.]+[kmKM]?\s*(?:-|–|to)\s*\$?[\d,.]+[kmKM]?)", x) or [0, ""])[1], est="Estimated by" in x, company=co, url=u, text=x[:6000])
def main():
    if time.time() < float(json.load(open(BLK)).get(H, {}).get("until", 0)): print("paused:", H); return
    seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}; b = get(f"https://{H}/sitemaps/jobs.xml"); R = re.findall(r"<url>\s*<loc>(.*?)</loc>(?:(?!</url>).)*?<lastmod>(.*?)</lastmod>", b, re.S)
    W = [(d[:10], u) for u, d in R if d[:10] >= CD and u not in seen and PL.search(u) and YES.search(u) and not NOT.search(u)]; print(f"execthread {tag}: {len(R)} roles, {len(W)} new technology leadership ones since {CD}", flush=True); out = []
    with cf.ThreadPoolExecutor(3) as ex:
        for r in ex.map(one, W):
            if r: out.append(r); seen[r["url"]] = r["day"]; print("  +", r["day"][5:], "|", r["title"][:80], "|", r["place"][:60], "|", r["pay"] + (" (estimate)" if r["est"] and r["pay"] else ""), "|", r["company"] or ("HIDDEN, the employer's own posting exists" if "Hidden Company" in r["text"] else "hidden, a recruiter's search"), "|", ((re.findall(r"About the Company (.*?)(?: Show More|$)", r["text"]) or [""])[-1][:170] if not r["company"] else ""), flush=True)
    json.dump(out, open(os.path.join(OUTD, f"et_{tag}.json"), "w")); json.dump(seen, open(SEEN, "w")); print(f"execthread {tag}: {len(out)} read, {sum(bool(r['company']) for r in out)} with the company named")
if __name__ == "__main__": main()
