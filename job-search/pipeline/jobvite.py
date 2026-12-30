"""jobvite.py <tag> [days=7] -> Jobvite career sites, read through each company's public XML job feed (added 2026-12-24).

One request per company: https://app.jobvite.com/CompanyJobs/Xml.aspx?c=<company id> returns every open job with its
posting date, location and description (app.jobvite.com's robots.txt disallows only /CompanyJobs/PreviewApplication.aspx
under /CompanyJobs/; jobs.jobvite.com has no robots.txt). Companies come from jobvite_boards.json ({slug, company,
company_id}, first built from the 2026-12-24 dicejv lane's 65 live boards); a board without a company id gets it once from
its public board page (jobs.jobvite.com/<slug>/jobs, getCompanyId) and the id is saved back.

Every job becomes a harvest.py posting (ats "jobvite") and is screened OFFLINE by harvest.py itself (HARVEST_FROM: the same
title, level, location, pay, 7-day window, never-apply / interviewing / rejected-role and 2-per-company rules as the other
sweeps; no Greenhouse request is made in that step). Survivors are bot_hold rows for the Jobvite bot
(tools/apply_jobvite.py, jobs.jobvite.com/<slug>/job/<id>) in <scratchpad>/harvest/jv_<tag>.json; the raw postings are in
jv_<tag>_raw.json. Sequential, 8 s apart (JV_GAP), no cross-host redirects; the first 401 / 403 / 406 / 429 / 503 pauses that host
1 h (blocks.json, atomic merge) and stops the run."""
import datetime, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
import never_hosts; never_hosts.stop("jobs.jobvite.com")   # 2026-12-30
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
OUTD = os.path.join(SC, "harvest"); os.makedirs(OUTD, exist_ok=True)
tag = sys.argv[1]; DAYS = sys.argv[2] if len(sys.argv) > 2 else "7"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
BLK = os.path.join(HERE, "blocks.json"); BOARDS_P = os.path.join(HERE, "jobvite_boards.json")
GAP = float(os.environ.get("JV_GAP", "8")); _last = [0.0]; REFUSED = set()   # 2026-12-24: app.jobvite.com answered 429 after ~33 feed requests 3.5 s apart

def blocks():
    try: return json.load(open(BLK))
    except Exception: return {}

def save_block(key, val):
    cur = blocks(); cur[key] = val; tmp = BLK + ".tmp%d" % os.getpid()
    json.dump(cur, open(tmp, "w"), indent=1); os.replace(tmp, BLK)

def get(u):
    h = urllib.parse.urlsplit(u).hostname
    if h in REFUSED or time.time() < float((blocks().get(h) or {}).get("until", 0) or 0): return None, None
    w = GAP - (time.time() - _last[0])
    if w > 0: time.sleep(w)
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r:
            if urllib.parse.urlsplit(r.geturl()).hostname != h: return r.status, None   # no cross-host redirects
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 406, 429, 503):
            REFUSED.add(h); save_block(h, {"until": time.time() + 3600, "code": e.code, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            print(f"  REFUSED {e.code} {h} - paused 1 h; stopping", flush=True)
        return e.code, None
    except Exception as e:
        return None, None
    finally:
        _last[0] = time.time()

def xml_ok(m):
    s = m.group(1); n = int(s[1:], 16) if s[:1] in "xX" else int(s)
    return m.group(0) if (n in (9, 10, 13) or 0x20 <= n <= 0xD7FF or 0xE000 <= n <= 0xFFFD) else " "

boards = json.load(open(BOARDS_P)); changed = False; posts = []; per = {}
# 2026-12-28: a pass takes longer than the 40 minutes run_extra.sh allows and used to lose everything when it was stopped. Now it
# stops by itself after JV_SECS, saves what it has, and the next pass goes on with the board after the last one read (jv_next.json).
NEXT_P = os.path.join(OUTD, "jv_next.json"); T0 = time.time(); JV_SECS = float(os.environ.get("JV_SECS", "2100"))
try: _nx = int(json.load(open(NEXT_P)).get("next", 0)) % max(1, len(boards))
except Exception: _nx = 0
JV_START = int(os.environ.get("JV_START", _nx))   # 2026-12-24: resume after a refused pass
rawp = os.path.join(OUTD, f"jv_{tag}_raw.json"); _done = 0
def _keep_progress():
    json.dump(posts, open(rawp + ".tmp", "w")); os.replace(rawp + ".tmp", rawp)
    json.dump({"next": (JV_START + _done) % max(1, len(boards)), "tag": tag}, open(NEXT_P, "w"))
for b in boards[JV_START:] + boards[:JV_START]:
    if REFUSED or time.time() - T0 > JV_SECS: break
    if _done and _done % 10 == 0: _keep_progress()
    _done += 1
    slug = b["slug"]; cid = b.get("company_id")
    if not cid:
        st, page = get(f"https://jobs.jobvite.com/{slug}/jobs")
        m = re.search(r"getCompanyId\(\)\s*\{\s*return\s*'([A-Za-z0-9]+)'", page or "")
        if not m: print(f"  {slug}: no company id on its board page ({st})", flush=True); continue
        cid = b["company_id"] = m.group(1); changed = True
    st, xml = get(f"https://app.jobvite.com/CompanyJobs/Xml.aspx?c={cid}")
    if not xml: print(f"  {slug}: feed -> {st}", flush=True); continue
    raw = re.sub(r"&#([xX][0-9a-fA-F]+|\d+);", xml_ok, xml)
    raw = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", raw)
    try: root = ET.fromstring(raw)
    except Exception as e: print(f"  {slug}: feed not parsed ({str(e)[:80]})", flush=True); continue
    n = 0
    for x in root.iter("job"):
        gt = lambda k: (x.findtext(k) or "").strip()
        try: d = datetime.datetime.strptime(gt("date"), "%m/%d/%Y").replace(tzinfo=datetime.timezone.utc)
        except Exception: continue
        m = re.search(r"[?&]j=([A-Za-z0-9]+)", gt("detail-url") + " " + gt("apply-url"))
        jid = m.group(1) if m else gt("id")
        loc = gt("location"); remote = bool(re.search(r"\bremote\b", loc, re.I))
        posts.append(dict(ats="jobvite", board=slug, company=b.get("company") or slug, title=gt("title"),
                          url=f"https://jobs.jobvite.com/{slug}/job/{jid}", ts=d.timestamp(), locs=[loc], remote=remote,
                          wp="remote" if remote else "", emp=gt("jobtype"), pay="", jd=gt("description") or gt("briefdescription")))
        n += 1
    per[slug] = n
if changed:
    tmp = BOARDS_P + ".tmp"; open(tmp, "w").write(json.dumps(boards, indent=0)); os.replace(tmp, BOARDS_P)
_keep_progress()
print(f"jobvite {tag}: boards {len(boards)} | started at {JV_START}, tried {_done} | read {len(per)} | postings {len(posts)} | refused {sorted(REFUSED)}", flush=True)

# Screen offline with harvest.py's own rules (HARVEST_FROM: no requests are made).
env = dict(os.environ, HARVEST_FROM=rawp); env.setdefault("GATES_NO_CAP", "1")
# 2026-12-25 (dice lane): feed dates are midnight UTC, so a plain 7-day cut dropped postings dated exactly 7 days back
# (12/18 at 19:00Z Dec 25 is 7.8 days old). Cut by date instead: keep postings dated on/after (today in PT - DAYS).
_now = datetime.datetime.now(datetime.timezone.utc); _pt_today = (_now - datetime.timedelta(hours=8)).date()
_cut = datetime.datetime.combine(_pt_today - datetime.timedelta(days=float(DAYS)), datetime.time(0), datetime.timezone.utc)
DAYS_EFF = "%.4f" % ((_now - _cut).total_seconds() / 86400 + 0.001)
r = subprocess.run([sys.executable, os.path.join(HERE, "harvest.py"), f"jvs{tag}", DAYS_EFF, "greenhouse"], env=env, cwd=HERE, capture_output=True, text=True)
for ln in (r.stdout or "").splitlines():
    if ln.startswith("harvest "): print(ln.replace("harvest ", "screen ", 1)[:600])
if r.returncode: print("  screen failed:", (r.stderr or "")[-400:])
kp = os.path.join(OUTD, f"jvs{tag}.json"); kept = json.load(open(kp)) if os.path.exists(kp) else []
rows = [{"route": "bot_hold", "ats": "jobvite", "company": j["company"], "title": j["title"], "url": j["url"],
         "location": " / ".join(x for x in j.get("locs") or [] if x), "pay": j.get("pay") or "", "posted": (j.get("posted_iso") or "")[:10],
         "level": "", "note": f"Posted {(j.get('posted_iso') or '')[:10]} (Jobvite feed); {j.get('why_loc') or ''}; Jobvite (bot)."} for j in kept]
json.dump(rows, open(os.path.join(OUTD, f"jv_{tag}.json"), "w"), indent=0)
print(f"jobvite {tag}: kept {len(rows)}")
for x in rows: print(f"  {x['posted']} | {x['company'][:22]:22} | {x['title'][:60]:60} | {x['location'][:40]:40} | {x['url']}")
