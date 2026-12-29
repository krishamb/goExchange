"""lever_eu.py <tag> [days=7] [slug,slug,...] -> one sweep of Lever's European site (added 2026-12-28).

Companies whose Lever account lives in the EU region (jobs.eu.lever.co) are not served by api.lever.co, which harvest.py reads,
so no earlier sweep covered them, although some hire in the US (Aave Labs, Quantinuum, Creatio ...). This asks the public postings
endpoint of each board once (api.eu.lever.co; its robots.txt allows everything and asks for 1 s between requests), writes
<scratchpad>/harvest/lve_<tag>_raw.json in harvest.py's row format, and lets harvest.py screen that file offline (HARVEST_FROM)
with the usual title / place / pay / gate rules -> lves_<tag>.json. Slugs: lever_eu_boards.json. The first 401 / 403 / 406 / 429 /
503 pauses the host for an hour in blocks.json. The form filler does not run on jobs.eu.lever.co: fits are Apply Myself roles."""
import html, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
tag = sys.argv[1]; DAYS = sys.argv[2] if len(sys.argv) > 2 else "7"; HOST = "api.eu.lever.co"; GAP = float(os.environ.get("LVE_GAP") or 1.1)
L = sys.argv[3].split(",") if len(sys.argv) > 3 else json.load(open(os.path.join(HERE, "lever_eu_boards.json"))); BLK = os.path.join(HERE, "blocks.json")
txt = lambda t: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t or ""))).strip()
if float(json.load(open(BLK)).get(HOST, {}).get("until", 0)) > time.time(): sys.exit(HOST + " is paused")
out, live, gone, refused = [], 0, [], False
for i, s in enumerate(L):
    if i: time.sleep(GAP)
    u = f"https://{HOST}/v0/postings/{urllib.parse.quote(s)}?mode=json"
    try: d = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36", "Accept": "application/json"}), timeout=30).read())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            b = json.load(open(BLK)); b[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            json.dump(b, open(BLK + ".tmp", "w"), indent=1); os.replace(BLK + ".tmp", BLK); print("REFUSED", e.code, HOST, "- paused 1 h", flush=True); refused = True; break
        gone.append(s); continue
    except Exception as e: print("  no answer:", s, str(e)[:60], flush=True); continue
    live += 1
    for j in d or []:
        c = j.get("categories") or {}; sr = j.get("salaryRange") or {}
        jd = " ".join([txt(j.get("descriptionPlain") or j.get("description"))] + [f"{l.get('text') or ''}: {txt(l.get('content'))}" for l in (j.get("lists") or [])] + [txt(j.get("additionalPlain") or j.get("additional"))])
        out.append(dict(ats="lever", board="eu:" + s, company=s, title=j.get("text") or "", url=j.get("hostedUrl") or "", ts=(j.get("createdAt") or 0) / 1000,
                        locs=[c.get("location") or ""] + list(c.get("allLocations") or []), remote=(j.get("workplaceType") == "remote"), wp=j.get("workplaceType") or "",
                        emp=c.get("commitment") or "", pay=f"${sr.get('min')} - ${sr.get('max')}" if sr.get("max") else "", jd=jd[:12000]))
raw = f"{SC}/harvest/lve_{tag}_raw.json"; json.dump(out, open(raw, "w"))
print(f"lever_eu {tag}: {live} of {len(L)} boards answered, {len(gone)} gone, {len(out)} postings, {sum(1 for x in out if x['ts'] > time.time() - float(DAYS) * 86400)} in the window", "| gone:", ",".join(gone)[:300], flush=True)
if out: print(subprocess.run([sys.executable, os.path.join(HERE, "harvest.py"), "lves_" + tag, DAYS, "all"], capture_output=True, text=True, env=dict(os.environ, HARVEST_FROM=raw, HARVEST_ALL="1", HARVEST_UNLEVELED="1", HARVEST_UNLEV_BAY="180000", GATES_NO_CAP="1")).stdout[-600:])
