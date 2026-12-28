"""kula.py <tag> [days=7] [slug,slug,...] -> public career pages on Kula (careers.kula.ai/<slug>) (added 2026-12-28).

Boards: kula_boards.json ({"slug", "company"}; rows with "skip" are left out). The server-rendered page carries every listed job
with its launch date, offices, work mode, pay and text, so one page load per board is enough; robots.txt closes /api/, which is
never called. One request every KULA_GAP seconds (3); the first 401 / 403 / 406 / 429 / 503 pauses the host for 1 h in blocks.json
and ends the run (boards read so far are still screened). The final screen is harvest.py itself, offline (HARVEST_FROM: no
requests), with the same title, level, place, pay, window and gate rules as the other sweeps.
Output: <scratchpad>/harvest/ku_<tag>_raw.json (every job read) and ku_<tag>.json (kept rows, ats "kula": tools/apply_kula.py
can send them, a guest form without an account)."""
import datetime, html, json, os, re, subprocess, sys, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest"); tag = sys.argv[1]; DAYS = float(sys.argv[2]) if len(sys.argv) > 2 else 7
ONLY = set(sys.argv[3].split(",")) if len(sys.argv) > 3 else None
HOST = "careers.kula.ai"; GAP = float(os.environ.get("KULA_GAP") or 3); BLK = os.path.join(HERE, "blocks.json")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36", "Accept": "text/html"}
if time.time() < float(json.load(open(BLK)).get(HOST, {}).get("until", 0)): print("paused:", HOST); sys.exit(0)
def rsc_of(h): return "".join(json.loads('"' + p + '"') for p in re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', h))
def chunks(rsc):   # "$xx" references -> text ("1f:T<hexlen>,<text>")
    out, b = {}, rsc.encode("utf-8")
    for m in re.finditer(rb'(?:^|\n|(?<=[}\]"\w>.]))([0-9a-f]{1,4}):T([0-9a-f]+),', b):
        n = int(m.group(2), 16); out[m.group(1).decode()] = b[m.end():m.end() + n].decode("utf-8", "replace")
    return out
slugify = lambda t: re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", (t or "").lower())).strip("-")
txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()
def ts(s):
    try: return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception: return None
def jobs_of(slug, company, h):
    rsc = rsc_of(h); ch = chunks(rsc); dec = json.JSONDecoder(); seen = {}
    for m in re.finditer(r'\{"id":\d+,"account_id":\d+,"title":', rsc):
        try: o, _ = dec.raw_decode(rsc, m.start())
        except ValueError: continue
        if "launch_at" in o and o["id"] not in seen and o.get("listed", True): seen[o["id"]] = o
    for o in seen.values():
        a = o.get("ats_job") or {}; jd = a.get("job_description") or ""
        if isinstance(jd, str) and re.fullmatch(r"\$[0-9a-f]+", jd): jd = ch.get(jd[1:], "")
        off = a.get("offices") or []; c = (a.get("compensation") or {}).get("base_salary") or {}; wp = a.get("workplace") or ""
        pay = f"${float(c['min_amount']):,.0f} - ${float(c['max_amount']):,.0f}" if c.get("currency") == "USD" and c.get("interval") in ("yearly", "annually", None) and c.get("min_amount") and c.get("max_amount") else ""
        yield dict(ats="kula", board=slug, company=company, title=(o.get("title") or "").strip(), url=f"https://{HOST}/{slug}/{o['id']}-{slugify(o.get('title'))}", ts=ts(o.get("launch_at") or ""),
                   locs=[x.get("location") or "" for x in off] or [""], remote=wp == "remote", wp={"office": "OnSite", "remote": "Remote", "hybrid": "Hybrid"}.get(wp, wp), emp=a.get("employment_type") or "", pay=pay, jd=txt(jd))
def main():
    B = [b for b in json.load(open(os.path.join(HERE, "kula_boards.json"))) if not b.get("skip") and (not ONLY or b["slug"] in ONLY)]
    raw, n, gone, stop = [], 0, [], ""
    for b in B:
        time.sleep(GAP)
        try:
            with urllib.request.urlopen(urllib.request.Request(f"https://{HOST}/{b['slug']}", headers=UA), timeout=40) as r: raw += list(jobs_of(b["slug"], b["company"], r.read().decode("utf-8", "replace"))); n += 1
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 406, 429, 503):
                d = json.load(open(BLK)); d[HOST] = {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                tmp = BLK + ".tmp%d" % os.getpid(); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, BLK); stop = f"refused {e.code} at {b['slug']}"; break
            gone.append(f"{b['slug']} {e.code}")
        except Exception as e: gone.append(f"{b['slug']} {type(e).__name__}")
    p = os.path.join(OUTD, f"ku_{tag}_raw.json"); json.dump(raw, open(p, "w")); cut = ((time.time() - 8 * 3600 - DAYS * 86400) // 86400) * 86400
    print(f"kula {tag}: {n} of {len(B)} boards, {len(raw)} jobs, {sum(1 for x in raw if x['ts'] and x['ts'] >= cut)} in {DAYS:g} days | not read {gone} | {stop or 'no refusal'}", flush=True)
    env = dict(os.environ, HARVEST_FROM=p); env.setdefault("GATES_NO_CAP", "1")
    r = subprocess.run([sys.executable, os.path.join(HERE, "harvest.py"), f"kus{tag}", str(DAYS), "kula"], env=env, cwd=HERE, capture_output=True, text=True)
    for ln in (r.stdout or "").splitlines():
        if ln.startswith("harvest ") or ln.startswith("  2"): print(ln[:300])
    if r.returncode: print("screen failed:", (r.stderr or "")[-400:])
    kp = os.path.join(OUTD, f"kus{tag}.json")
    if os.path.exists(kp): os.replace(kp, os.path.join(OUTD, f"ku_{tag}.json"))
if __name__ == "__main__": main()
