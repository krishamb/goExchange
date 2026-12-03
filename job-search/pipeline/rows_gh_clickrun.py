"""rows_gh_clickrun.py [days=7] -> the applicant's Greenhouse Click Run page (added 2026-12-03).

Applicant 2026-12-03 ~7:40 PM PT: "Too many greenhouse jobs I have to apply manually" / "Apply to all Roles above as I cannot
apply manually everything in greenhouse" / "use my gmail for any job code like before". The cloud Greenhouse bot
(tools/apply.py) needs the private files lost in the 2026-11-28 reset, so the applicant's own Chrome applies: the filler
userscript (v2026.12.03.3+, ashby_fill/ghrun.js) opens each job as Greenhouse's hosted form
(boards.greenhouse.io/embed/job_app?for=<board>&token=<job id>), fills it with the rules and the resume kept in the browser,
submits only complete forms, and reads Greenhouse security codes from the applicant's open Gmail tab (gmailcode.js).
Rows: live rows (not dropped, not in the Gmail ledger) added in the last <days> days whose posting is on Greenhouse: hosted
URLs give board + id directly; company-site URLs (?gh_jid=) are matched to their board through the newest saved Greenhouse
sweep (<scratchpad>/harvest/*gh*_raw.json). Leadership first. No contact details in the page.
Output: <scratchpad>/GREENHOUSE_AUTO_<stamp>_WIN.html (+ gh_queue_<stamp>.json)."""
import base64, glob, html as H, json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import gates as g, rows as R
days = float(sys.argv[1]) if len(sys.argv) > 1 else 7
cut = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
RANK = {"exec": 0, "director": 1, "manager": 2, "staff": 3, "senior": 4}
idb = {}
for f in sorted(glob.glob(os.path.join(R.SC, "harvest", "*gh*_raw.json")), key=os.path.getmtime)[-2:]:
    for j in json.load(open(f)):
        m = re.search(r"(?:gh_jid=|/jobs/)(\d{5,})", j.get("url") or "")
        if m: idb[m.group(1)] = j.get("board")
def embed(u):
    m = re.match(r"https://(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io/([^/?#]+)/jobs/(\d{5,})", u or "")
    if m: return f"https://boards.greenhouse.io/embed/job_app?for={m.group(1)}&token={m.group(2)}"
    m = re.search(r"[?&]for=([^&#]+).*?[?&]token=(\d{5,})", u or "")
    if m: return f"https://boards.greenhouse.io/embed/job_app?for={m.group(1)}&token={m.group(2)}"
    m = re.search(r"gh_jid=(\d{5,})", u or "")
    if m and idb.get(m.group(1)): return f"https://boards.greenhouse.io/embed/job_app?for={idb[m.group(1)]}&token={m.group(1)}"
    return None
pick, seen = [], set()
_ex = set()   # rows already on an earlier page of this kind (GH_EXCLUDE=none to include them again)
if os.environ.get("GH_EXCLUDE") != "none":
    for _f in glob.glob(os.path.join(R.SC, "gh_queue_*.json")): _ex |= {x.get("id") for x in json.load(open(_f))}
for x in R.load():
    if x.get("dropped") or (x.get("added") or "") < cut: continue
    e = embed(x.get("url")) or embed(x.get("apply_url"))
    if not e or e in seen: continue
    pr = g.prior(x.get("company"))
    if x["id"] in _ex: continue
    if g.key(x.get("company")) in {g.key(c) for c in (os.environ.get("GH_SKIP_CO") or "").split(",") if c}: continue   # e.g. a confirmation that names no role
    if any(g.same_role(x.get("title"), t) for t in pr["roles"]): continue   # applied (Gmail ledger)
    if g.level(x.get("title")) in {g.level(t) for t in pr["roles"]} or max(len(set(pr["roles"])), int(pr["count"] or 0)) >= g.CAP: continue   # level bucket used / 3 applied
    seen.add(e)
    pick.append({"u": e, "c": (x.get("company") or "")[:40], "t": (x.get("title") or "")[:70], "id": x["id"], "lvl": RANK.get(g.level(x.get("title")), 9)})
pick.sort(key=lambda j: j["lvl"])
if not pick: raise SystemExit("no Greenhouse rows to run")
def akf_hash(items):
    payload = {"name": "Greenhouse", "pad": "", "items": [{"u": j["u"], "c": j["c"], "t": j["t"]} for j in items]}
    js = json.dumps(payload, ensure_ascii=False)
    extra = (3 - (len(js.encode("utf-8")) % 3)) % 3
    if extra: payload["pad"] = " " * extra; js = json.dumps(payload, ensure_ascii=False)
    return base64.urlsafe_b64encode(js.encode("utf-8")).decode().rstrip("=")
stamp = time.strftime("%Y-%m-%d_%H%MZ", time.gmtime())
start = pick[0]["u"] + "#akfgh=" + akf_hash(pick)
lis = "\n".join(f'<li><b>{H.escape(j["c"])}</b> - {H.escape(j["t"])} <a href="{H.escape(j["u"])}" target="_blank" rel="noopener">form</a></li>' for j in pick)
page = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Greenhouse Click Run</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;color:#111;background:#fff}}
a.start{{display:inline-block;padding:14px 26px;background:#2f855a;color:#fff;border-radius:10px;font-size:20px;font-weight:700;text-decoration:none}}
ol li{{margin:4px 0}} .box{{background:#f0fff4;border:1px solid #b7e4c7;border-radius:10px;padding:12px 16px;margin:14px 0}}</style></head><body>
<h1>Greenhouse Click Run - {len(pick)} applications</h1>
<div class="box"><b>Before you press START</b><ol>
<li>Tampermonkey: Dashboard &rarr; "Check for userscript updates" so the filler is <b>v2026.12.03.3 or newer</b> (it now runs on Greenhouse and Gmail).</li>
<li>Keep <b>one Gmail tab open</b> in this Chrome: Greenhouse emails a security code for most applications, and the filler reads it from that tab, enters it and resubmits.</li>
<li>Keep the application tab in front (Chrome slows background tabs).</li></ol>
Each form is filled with your rules and resume and <b>submitted only when no required question is left</b>. A CAPTCHA, or a
code that does not arrive, waits 3 minutes for you, then the run moves on. Random 5-50 s before each submission. At the end
press <b>Copy summary</b> in the green panel and paste it into the chat.</div>
<p><a class="start" href="{H.escape(start)}" target="_blank" rel="noopener">START</a></p>
<ol>{lis}</ol></body></html>"""
out = os.path.join(R.SC, f"GREENHOUSE_AUTO_{stamp}_WIN.html"); open(out, "w").write(page)
json.dump([{k: j[k] for k in ("id", "u", "c", "t")} for j in pick], open(os.path.join(R.SC, f"gh_queue_{stamp}.json"), "w"), indent=0)
print(f"{out}: {len(pick)} Greenhouse applications (start link {len(start)} chars)")
