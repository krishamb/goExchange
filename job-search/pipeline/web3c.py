"""web3c.py [days=7] [maxpages=25]: newest listings on web3.career (public pages, JSON-LD JobPosting), newest first."""
import html, json, os, re, sys, time, urllib.error, urllib.request
import never_hosts; never_hosts.stop("web3.career")   # 2026-12-30
BLK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blocks.json"); HOST = "web3.career"
if time.time() < float((json.load(open(BLK)).get(HOST) or {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
def pause(code):   # 2026-12-29: a refusal pauses the host for an hour, as in the other readers
    B = json.load(open(BLK)); B[HOST] = {"until": time.time() + 3600, "why": f"HTTP {code}", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    open(BLK + ".tmp", "w").write(json.dumps(B, indent=1)); os.replace(BLK + ".tmp", BLK)
D = float(sys.argv[1]) if len(sys.argv) > 1 else 7; MX = int(sys.argv[2]) if len(sys.argv) > 2 else 25
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"}
cut = time.strftime("%Y-%m-%d", time.gmtime(time.time() - D * 86400)); out = {}
for p in range(1, MX + 1):
    if p > 1: time.sleep(1.6)
    try: t = urllib.request.urlopen(urllib.request.Request(f"https://web3.career/?page={p}", headers=UA), timeout=40).read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        print("page", p, "HTTP", e.code)
        if e.code in (401, 403, 406, 429, 503): pause(e.code)
        break
    except (TimeoutError, OSError) as e:   # 2026-12-29: the site often stalls; keep what has been read, go on with the next page, stop at the third stall
        print("page", p, type(e).__name__, flush=True); STALL = globals().get("STALL", 0) + 1
        if STALL >= 3: break
        time.sleep(8); continue
    J = []
    for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', t, re.S):
        try: d = json.loads(m)
        except Exception: continue
        J += [x for x in (d if isinstance(d, list) else [d]) if isinstance(x, dict) and x.get("@type") == "JobPosting"]
    links = re.findall(r'href="(/[a-z0-9-]+/\d+)"', t); fresh = 0
    for x in J:
        dt = (x.get("datePosted") or "")[:10]; ti = html.unescape(x.get("title") or ""); co = html.unescape((x.get("hiringOrganization") or {}).get("name") or "")
        if dt < cut: continue
        fresh += 1; loc = x.get("jobLocation"); al = x.get("applicantLocationRequirements"); v = ((x.get("baseSalary") or {}).get("value") or {})
        out[(co, ti)] = dict(company=co, title=ti, date=dt, remote=x.get("jobLocationType"), loc=json.dumps(loc)[:300], alr=json.dumps(al)[:200], pay=[v.get("minValue"), v.get("maxValue")], jd=re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x.get("description") or ""))))[:6000])
    print("page", p, "jobs", len(J), "fresh", fresh, "links", len(set(links)), flush=True)
    if not J or not fresh: break
json.dump(list(out.values()), open("/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/web3c.json", "w")); print(len(out), "in window")
