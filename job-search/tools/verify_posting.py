"""verify.py <url>...: the employer's own posting for Ashby / Lever / Greenhouse / plain pages: first-posted date, place, work mode, pay, office wording. One request per URL, 1.5 s apart; paused hosts are skipped."""
import html, json, re, sys, time, urllib.error, urllib.request
from urllib.parse import urlsplit
BLK = "/home/user/goExchange/job-search/pipeline/blocks.json"; B = json.load(open(BLK)); UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"}
T = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", " ", s or "", flags=re.S)))).strip()
def get(u):
    time.sleep(1.5); return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read().decode("utf-8", "replace")
def hints(t): return [t[max(0, q.start() - 70):q.end() + 100] for q in re.finditer(r"\b(hybrid|on-?site|in[- ]office|in[- ]person|days (?:a|per|each) week|fully remote|remote[- ](?:first|within|in)|relocat\w+|must (?:reside|live|be located)|not (?:able|eligible)[^.]{0,40}California)\b", t, re.I)][:4]
cache = {}
for u in sys.argv[1:]:
    h = urlsplit(u).netloc; pid = next((k for k in B if k in h and float((B[k] or {}).get("until", 0)) > time.time()), None)
    if pid: print("==", u, "| paused:", pid); continue
    try:
        m = re.search(r"ashbyhq\.com/([^/?#]+)/([0-9a-f-]{36})", u)
        if m:
            b = m.group(1); d = cache.get(b) or cache.setdefault(b, json.loads(get(f"https://api.ashbyhq.com/posting-api/job-board/{b}?includeCompensation=true"))); j = next((j for j in d["jobs"] if j["id"] == m.group(2)), None)
            if not j: print("==", u, "| CLOSED (not on the board)"); continue
            t = T(j.get("descriptionHtml") or j.get("descriptionPlain")); print("==", b, "|", j["title"], "| published", j["publishedAt"][:10], "|", j["location"], [s.get("location") for s in j.get("secondaryLocations") or []], "| remote", j.get("isRemote"), j.get("workplaceType"), "|", (j.get("compensation") or {}).get("compensationTierSummary"), "|", j.get("employmentType")); print("   ", hints(t)); continue
        m = re.search(r"jobs\.(eu\.)?lever\.co/([^/?#]+)/([0-9a-f-]{36})", u)
        if m:
            j = json.loads(get(f"https://api.{m.group(1) or ''}lever.co/v0/postings/{m.group(2)}/{m.group(3)}")); t = T(j.get("description", "") + " " + " ".join(T(l.get("content")) for l in j.get("lists") or []) + " " + (j.get("additional") or ""))
            print("==", m.group(2), "|", j["text"], "| created", time.strftime("%Y-%m-%d", time.gmtime(j["createdAt"] / 1000)), "|", j["categories"].get("location"), j["categories"].get("allLocations"), "|", j.get("workplaceType"), "|", j.get("salaryRange")); print("   ", hints(t)); continue
        p = get(u); t = T(p); d = re.search(r'"(?:datePosted|first_published|published_at)"\s*:\s*"([^"]+)"', p); ttl = re.search(r"<title[^>]*>(.*?)</title>", p, re.S); pay = re.search(r"\$\s?\d{2,3}[,kK\d]*(?:\.\d+)?[^.$]{0,40}\$\s?\d{2,3}[,kK\d]*", t)
        print("==", (ttl.group(1).strip()[:110] if ttl else u), "| posted", (d.group(1)[:10] if d else "?"), "| pay", pay.group(0)[:60] if pay else "-", "|", u[:110]); print("   ", hints(t))
    except urllib.error.HTTPError as e: print("==", u, "HTTP", e.code)
    except Exception as e: print("==", u, type(e).__name__, str(e)[:100])
