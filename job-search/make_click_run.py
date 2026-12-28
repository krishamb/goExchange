#!/usr/bin/env python3
"""Click-run page: the live, never-applied Ashby queue, with a ONE-CLICK hands-free launcher.

Runs on the applicant's Mac. Reads the current queue (batches/ashby_all.json), drops anything
already submitted locally or present in the Gmail applied ledger, and writes
~/jobs-private/click_run.html, newest first.

With the Tampermonkey filler installed, the big START button hands the whole queue to the
userscript via the page-URL #akf= hash (auto:true). The script then opens each job in that
one tab, fills it, submits the ones every required question is answered for, waits for Ashby
to confirm, and moves to the next by itself - no further clicks. It pauses on a captcha and
stops after two spam-blocks in a row, leaving the rest as individual links. Nothing is
spoofed or disguised: this is the applicant's own browser and session doing what they would
do by hand, faster.
"""
import json, re, os, glob, time, base64, html as H

HERE = os.path.dirname(os.path.abspath(__file__))
PRIV = os.path.expanduser(os.environ.get("JOBS_DIR", "~/jobs-private"))
OUT = os.path.join(PRIV, os.environ.get("CLICK_RUN_OUT", "click_run.html"))

def norm(s): return re.sub(r"[^a-z0-9]", "", str(s or "").lower())

queue = json.load(open(os.environ.get("ASHBY_QUEUE") or os.path.join(HERE, "batches", "ashby_all.json")))
_T = open(os.path.join(HERE, "tools", "apply.py")).read(); _i = _T.index("MIN_LEVEL_BELOW="); _g = {"re": re}; exec(_T[_i:_T.index("\n", _i)], _g)
_below = [x for x in queue if _g["MIN_LEVEL_BELOW"].search(x.get("title") or "") and not str(x.get("level_rule") or "").startswith("relaxed")]   # relaxed rows (applicant 2026-10-27): unlabeled SWE at an AI company
queue = [x for x in queue if x not in _below]   # applicant 2026-10-17: minimum Staff / Architect / Lead / Manager / Director / VP
if _below: print(f"dropped {len(_below)} below-minimum-level roles:", "; ".join(f'{x.get("company")} | {x.get("title")}' for x in _below[:40]))

done_tags, done_cos = set(), set()
for f in glob.glob(os.path.join(PRIV, "out", "*_report.json")):
    try: r = json.load(open(f))
    except Exception: continue
    if r.get("submitted"):
        done_tags.add(r.get("tag") or os.path.basename(f)[:-12]); done_cos.add(norm(r.get("company")))
ledger = set()
try: ledger = {norm(k) for k in json.load(open(os.path.join(HERE, "applied_gmail.json")))["companies"]}
except Exception: pass

rows = []
# exec/leadership roles (priority=1: Director / VP / CTO / Head of) first, then newest first
_key = (lambda x: -(x.get("posted_ts") or 0)) if os.environ.get("ASHBY_SORT") == "recency" else (lambda x: (-(x.get("priority") or 0), -(x.get("posted_ts") or 0)))
_ordered = queue if os.environ.get("ASHBY_SORT") == "none" else sorted(queue, key=_key)   # none: the queue file's own order (groups)
PACE = [int(x) for x in os.environ.get("AKF_PACE", "2000,45000").split(",")]
_seen = done_cos | ledger
def _known(c):   # prefix match too: "OpenLoop" vs "openloophealth", "Haus.io" vs "haus", "DDN Storage" vs "ddn"
    k = norm(c)
    if not k: return False
    if k in _seen: return True
    # ...but only when the extra part is a corporate suffix ("black" must not match Black Forest Labs, "luma" not Lumafield)
    sfx = re.compile(r"(inc|llc|ltd|corp|co|io|ai|hq|app|labs?|health|healthcare|storage|safety|technologies|technology|tech|systems|data|software|group|global|usa|us|security|robotics|finance|financial|bio|therapeutics|network|networks|platform|platforms|solutions|studio|studios|games)+")
    return any(len(x) >= 3 and len(k) >= 3 and ((k.startswith(x) and sfx.fullmatch(k[len(x):])) or (x.startswith(k) and sfx.fullmatch(x[len(k):]))) for x in _seen)
# applicant 2026-10-14: up to 3 roles per company when the roles differ; queues built under that rule (scratchpad
# multirole.py) set MULTIROLE=1 so only the same posting (tag) is skipped, not every company already in the ledger
_MULTI = os.environ.get("MULTIROLE") == "1"
for j in _ordered:
    if j.get("tag") in done_tags or (not _MULTI and _known(j.get("company"))): continue
    rows.append(j)
# a row whose form asks bots NOT to answer a question (Apollo GraphQL: "if you're a human, please answer - if you're a bot,
# don't") carries "you": [{"q", "text", "why"}]: it never joins the hands-free batch; it gets a fill-only link (the filler
# fills everything else and waits) and the answer written for the applicant to paste
you_rows = [j for j in rows if j.get("you")]
rows = [j for j in rows if not j.get("you")]

def appurl(u):
    if "jobs.lever.co" in (u or ""): return re.sub(r"/apply/?$", "", u.rstrip("/")) + "/apply"   # Lever: the apply form
    return re.sub(r"/application/?$", "", (u or "").rstrip("/")) + "/application"

# applicant contact for autofill — read from the private jobs folder (me.json: {"email": ..., "phone": ..., "zip": ...}) and
# carried only in the LOCALLY generated page (its #akf hash); never written into this public repository. Without
# me.json the filler uses the email/phone saved once in its own Setup panel.
try: _me = json.load(open(os.path.join(PRIV, "me.json")))
except Exception: _me = {}
AUTOFILL_EMAIL = os.environ.get("AKF_EMAIL") or _me.get("email", "")
AUTOFILL_PHONE = os.environ.get("AKF_PHONE") or _me.get("phone", "")
AUTOFILL_ZIP = os.environ.get("AKF_ZIP") or str(_me.get("zip", "") or "")
ME = {k: v for k, v in (("email", AUTOFILL_EMAIL), ("phone", AUTOFILL_PHONE), ("zip", AUTOFILL_ZIP)) if v}

def akf_hash(items, auto):
    """URL-safe base64 of the queue, matching the userscript's decoder (no '=' padding, which
    its hash regex would truncate). Pad the JSON so the byte length is a multiple of 3."""
    payload = {"name": "Ashby queue", "auto": auto, "pad": "", "pace": PACE, "me": ME,
               "items": [dict({"u": appurl(j["url"]), "t": (j.get("title") or "")[:70], "c": (j.get("company") or "")[:40]}, **({"a": j["a"]} if j.get("a") else {})) for j in items]}   # a: per-job answers (filler v.12+)
    js = json.dumps(payload, ensure_ascii=False)
    extra = (3 - (len(js.encode("utf-8")) % 3)) % 3
    if extra:
        payload["pad"] = " " * extra
        js = json.dumps(payload, ensure_ascii=False)
    b = base64.b64encode(js.encode("utf-8")).decode("ascii").replace("+", "-").replace("/", "_")
    assert "=" not in b, "padding would be truncated by the userscript hash regex"
    return b

start_href = (appurl(rows[0]["url"]) + "#akf=" + akf_hash(rows, True)) if rows else "#"

def one_href(j):
    """A single-job auto link: opening it fills AND submits that one job, no chain to break."""
    return appurl(j["url"]) + "#akf=" + akf_hash([j], True)

def you_box(j):
    k = H.escape(j.get("tag") or j["url"])
    qa = "".join(f'<div style="margin:10px 0 4px"><b>{H.escape(p.get("q") or "")}</b></div>'
                 f'<textarea readonly rows="8" style="width:100%;box-sizing:border-box;font:inherit;background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:8px">{H.escape(p.get("text") or "")}</textarea>'
                 f'<button type="button" class="cp">Copy answer</button>' for p in j["you"])
    why = j["you"][0].get("why") or "The form asks bots not to answer one question, so the filler fills everything else and leaves that one to you."
    return (f'<div class="box"><b>{H.escape(j["company"])} — {H.escape(j["title"])}</b> <span class="l">{H.escape((j.get("loc") or "")[:40])}</span><br>{H.escape(why)}<br>'
            f'1) <a class="go1" href="{H.escape(appurl(j["url"]) + "#akf=" + akf_hash([j], False))}" target="_blank" rel="noopener" data-k="{k}">Open and fill ▸</a> '
            f'(fills every other answer and does not submit) · 2) paste the answer below into that question · 3) click Submit Application. '
            f'The filler logs it once the site confirms.{qa}</div>')
you_html = (f'<h2 style="font-size:17px;margin:18px 0 4px">You finish these — {len(you_rows)}</h2>' + "".join(you_box(j) for j in you_rows)) if you_rows else ""

def age(j):
    ts = j.get("posted_ts")
    if not ts: return ""
    h = (time.time() - ts) / 3600
    return f"{int(h)}h" if h < 48 else f"{int(h/24)}d"

# Done-state is keyed by the job's tag (unique per posting), NOT the row index, and the storage
# key carries the generation date — so a fresh list never inherits stale strike-throughs from a
# previous list's first rows.
GEN = time.strftime("%Y%m%d")
def _hdr(j, prev):
    g = "Maybe already applied (old fresh page, second window, no record): ticked = skipped; untick to include" if j.get("maybe") else (j.get("group") or "")[2:]
    pg = None if prev is None else ("M" if prev.get("maybe") else prev.get("group"))
    cur = "M" if j.get("maybe") else j.get("group")
    if not g or cur == pg: return ""
    n = sum(1 for x in rows if (("M" if x.get("maybe") else x.get("group")) == cur))
    return f'<tr class="grp"><td colspan="6">{H.escape(g)} — {n}</td></tr>'
tr = "\n".join(_hdr(j, rows[i-1] if i else None) +
    f'<tr><td><input type="checkbox" data-k="{H.escape(j.get("tag") or j["url"])}"></td><td class="a">{age(j)}</td>'
    f'<td class="c">{H.escape(j["company"])}</td><td>{H.escape(j["title"])}</td>'
    f'<td class="l">{H.escape((j.get("loc") or "")[:40])}</td>'
    f'<td><a class="go1" href="{H.escape(one_href(j))}" target="_blank" rel="noopener" data-k="{H.escape(j.get("tag") or j["url"])}">Apply from here ▸</a></td></tr>'
    for i, j in enumerate(rows))

us_path = os.path.join(HERE, "ashby_fill", "ashby_fill.user.js")
_us = open(us_path, encoding="utf-8").read(6000)   # the published filler's own header: its version and the address Tampermonkey installs it from
FILLER_V = re.search(r"@version\s+(\S+)", _us).group(1); FILLER_URL = re.search(r"@downloadURL\s+(\S+)", _us).group(1)
ITEMS_JS = json.dumps([dict({"k": (j.get("tag") or j["url"]), "u": appurl(j["url"]), "t": (j.get("title") or "")[:70], "c": (j.get("company") or "")[:40]}, **({"a": j["a"]} if j.get("a") else {})) for j in rows], ensure_ascii=False).replace("</", "<\\/")   # a: per-job answers (filler v.12+)
page = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Job Click Run</title><style>
:root{{--bg:#fff;--fg:#111;--mut:#667;--line:#e5e7eb;--acc:#0a66c2;--card:#f6f8fa;--ok:#15803d;--go:#1a7f37}}
@media (prefers-color-scheme:dark){{:root:not([data-theme=light]){{--bg:#0f1115;--fg:#e8eaf0;--mut:#9aa3b2;--line:#2a2f3a;--acc:#6ab0f3;--card:#171b22;--ok:#4ade80;--go:#2ea043}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.45 -apple-system,Segoe UI,Roboto,sans-serif;max-width:1060px;margin:24px auto;padding:0 16px}}
h1{{font-size:21px;margin:0}} table{{border-collapse:collapse;width:100%;margin-top:10px}}
td,th{{padding:5px 8px;border-bottom:1px solid var(--line);text-align:left}} .a{{color:var(--mut);font-size:13px;white-space:nowrap}}
.c{{font-weight:600;white-space:nowrap}} .l{{color:var(--mut);font-size:13px}} a{{color:var(--acc)}}
tr.done{{opacity:.42}} tr.done .c{{text-decoration:line-through}} tr.grp td{{background:var(--card);font-weight:700;padding-top:12px}}
.box{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 16px;margin:12px 0;font-size:14px}}
code{{background:var(--line);padding:1px 6px;border-radius:5px;font-size:13px}}
#prog{{font-size:16px;font-weight:600;color:var(--ok);margin:8px 0}}
.start{{display:inline-block;background:var(--go);color:#fff;font-size:17px;font-weight:700;padding:14px 26px;border-radius:12px;text-decoration:none;margin:6px 0}}
.start:hover{{filter:brightness(1.07)}}
</style></head><body>
<h1>Click Run (Ashby + Lever) — {len(rows)} live, never-applied roles{f" + {len(you_rows)} you finish" if you_rows else ""}</h1>
<div id="prog"></div>
<div class="box"><b>First, update the form filler:</b> click the Tampermonkey icon in Chrome and choose <i>Check for userscript updates</i>. This page needs version {FILLER_V} or newer; an open application form shows the version in the filler's box. New computer? Install <a href="https://www.tampermonkey.net/" target="_blank" rel="noopener">Tampermonkey</a>, open <a href="{FILLER_URL}" target="_blank" rel="noopener">the filler</a>, press Install and fill in its Setup box once.</div>
<div class="box"><b>Apply to all — one click, hands-free and paced:</b><br>
<a class="start" id="start" href="{H.escape(start_href)}" target="_blank" rel="noopener">▶ Start — apply to all {len(rows)}</a><br>
It opens <b>one tab</b>, confirms once, then fills and submits each role on its own, <b>waiting a random {PACE[0]//1000} to {PACE[1]//1000} seconds before each submission</b> so Ashby does not rate-limit you ("application submission unavailable"). <b>Keep it running:</b> on your Mac, first run <code>bash ~/ashby.sh fast</code> (restarts Chrome so a hidden run tab is not slowed, and keeps the Mac awake for 12 hours). Without it, keep the run's window on screen (the front tab of its own window, not minimized or covered) and the Mac awake: if Chrome slows a hidden tab, the run pauses, sends a desktop notification and shows ⏸ in the tab title; click the tab and it continues by itself. <b>Run it in ONE window only</b>: a second window now waits for the first (they share one lock), and a job this browser already submitted is skipped automatically. Rows you tick as done below are left out of the queue when you press Start. A captcha (mostly Lever) pops up a desktop notification: tick it and click Submit; after 10 minutes the run moves on without it. It stops after three Ashby blocks in a row (wait an hour, then press Start again).</div>
<div class="box"><b>Run log:</b> every job is logged by the filler: <i>SUBMITTED (confirmation seen)</i>, <i>CLICKED SUBMIT - NO CONFIRMATION</i>, <i>NOT SUBMITTED - needs an answer</i>, <i>BLOCKED</i>, <i>STUCK</i>, <i>CLOSED</i>. On any Ashby page, the filler panel (bottom right) has <b>Run log</b> and <b>Download log</b> (CSV). After clicking Submit it waits up to 90 s for Ashby's own thank-you screen before moving on.</div>
<div class="box"><b>Prefer to pick a few by hand?</b> Click any row's <b>Apply ▸</b> below — it opens one tab that fills and submits that single role. (Do them a minute or two apart, not all at once.)</div>
{you_html}
<table><thead><tr><th></th><th>Age</th><th>Company</th><th>Role</th><th>Location</th><th></th></tr></thead><tbody>{tr}</tbody></table>
<script>
const K='akf_clickrun_{GEN}_{H.escape(os.path.basename(OUT))}';let st=null;try{{st=JSON.parse(localStorage.getItem(K)||'null')}}catch(e){{}}
const DEF={json.dumps([(j.get("tag") or j["url"]) for j in rows if j.get("maybe")])};if(!st){{st={{}};DEF.forEach(k=>st[k]=1);}}
const boxes=document.querySelectorAll('input[type=checkbox][data-k]');
const links=[...document.querySelectorAll('a.go1[data-k]')];
function paint(){{let d=0;boxes.forEach(b=>{{const on=!!st[b.dataset.k];b.checked=on;b.closest('tr').classList.toggle('done',on);if(on)d++}});
document.getElementById('prog').textContent=d+' of {len(rows)} marked done';}}
function save(){{try{{localStorage.setItem(K,JSON.stringify(st))}}catch(e){{}}}}
function mark(k){{st[k]=1;save();paint();}}
boxes.forEach(b=>b.addEventListener('change',()=>{{st[b.dataset.k]=b.checked?1:0;save();paint()}}));
links.forEach(a=>a.addEventListener('click',()=>{{setTimeout(()=>mark(a.dataset.k),800)}}));
const ITEMS={ITEMS_JS};
const ME={json.dumps(ME)};const PACE={json.dumps(PACE)};
function akfHash(items){{let pad='';for(;;){{const js=JSON.stringify({{name:'Ashby queue',auto:true,pad:pad,pace:PACE,me:ME,items:items.map(x=>(x.a?{{u:x.u,t:x.t,c:x.c,a:x.a}}:{{u:x.u,t:x.t,c:x.c}}))}});const b=btoa(unescape(encodeURIComponent(js)));if(!b.includes('='))return b.replace(/\+/g,'-').replace(/\//g,'_');pad+=' ';}}}}
// applicant 2026-12-13 ("one Ashby file that ... keeps going till the whole list is done"): a row's link starts the run at that row
// and keeps going down the list to the end (rows ticked done are left out); the plain href stays the one-job link
const IDX={{}};ITEMS.forEach((x,i)=>IDX[x.k]=i);
links.forEach(a=>{{if(!(a.dataset.k in IDX))return;a.title='Opens this job and keeps going down the list to the end';a.addEventListener('click',()=>{{const i=IDX[a.dataset.k];const rest=ITEMS.slice(i).filter((x,j)=>j===0||!st[x.k]);a.href=rest[0].u+'#akf='+akfHash(rest);}},true);}});
document.querySelectorAll('button.cp').forEach(b=>b.addEventListener('click',()=>{{const t=b.previousElementSibling;t.select();try{{navigator.clipboard.writeText(t.value)}}catch(e){{document.execCommand('copy')}}b.textContent='Copied ✓';}}));
document.getElementById('start').addEventListener('click',function(){{const left=ITEMS.filter(x=>!st[x.k]);if(!left.length){{alert('Every row is ticked as done.');return;}}this.href=left[0].u+'#akf='+akfHash(left);this.textContent='▶ Start — apply to '+left.length+' not yet done';}});
paint();
</script></body></html>"""
os.makedirs(PRIV, exist_ok=True)
open(OUT, "w").write(page)
print(f"{OUT}: {len(rows)} roles, one-click launcher built (skipped {len(queue)-len(rows)-len(you_rows)} already submitted/ledgered)" + (f"; {len(you_rows)} for the applicant to finish" if you_rows else ""))
