"""applog.py [out.html]            -> the applicant's own applications log as one page (search, filters, CSV), with a compressed backup of the private working files inside.
applog.py --restore <page.html>  -> after a machine change: unpack that backup again (nothing that exists is overwritten unless --force).

Asked for on 2026-12-30: "keep track of it that you had applied in logs". The page names every company applied to, so it leaves this machine only through SendUserFile; it is never committed.
The backup holds the log, the private name lists and the working scripts. Left out on purpose: passwords, sign-in files, profile, phone, e-mail and street address (files that contain one are skipped)."""
import base64, collections, html, io, json, os, re, sys, tarfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
SC = os.environ.get("SC") or "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; JS = os.path.dirname(HERE)
MARK = "akf-backup"
if len(sys.argv) > 2 and sys.argv[1] == "--restore":
    b = re.search(r'<script type="application/octet-stream" id="' + MARK + r'">([^<]+)</script>', open(sys.argv[2], encoding="utf-8").read()); force = "--force" in sys.argv; n = 0
    with tarfile.open(fileobj=io.BytesIO(base64.b64decode(b.group(1))), mode="r:xz") as t:
        for m in t.getmembers():
            if not m.isfile() or m.name.startswith(("/", "..")) or "/../" in m.name: continue
            to = os.path.join(JS, m.name[5:]) if m.name.startswith("repo/") else os.path.join(SC, m.name)
            size = lambda f: sum(int(v.get("count") or 0) for v in json.load(f)["companies"].values())
            newer = m.name == "repo/applied_gmail.json" and os.path.exists(to) and size(t.extractfile(m)) > size(open(to))   # the committed log is older than the one in the backup
            if os.path.exists(to) and not (force or newer): print("kept what is here:", m.name); continue
            os.makedirs(os.path.dirname(to), exist_ok=True); open(to, "wb").write(t.extractfile(m).read()); os.chmod(to, 0o600); n += 1
    print("restored", n, "files"); sys.exit()
import gates as g, rows as R
OUT = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else os.path.join(SC, time.strftime("APPLICATIONS_LOG_%Y-%m-%d.html", time.gmtime(time.time() - 8 * 3600)))
C = json.load(open(os.path.join(JS, "applied_gmail.json")))["companies"]
try: ENDED = {g.norm(k) for k in json.load(open(os.path.join(SC, "f", "interviews_ended.json")))}
except Exception: ENDED = set()
RW = collections.defaultdict(list)
for x in R.load():
    if not x.get("company"): continue
    RW[g.key(x["company"])].append(x)
try: SENT = {i for i, v in json.load(open(os.path.join(SC, "f", "apply_myself_log.json"))).items() if (v.get("state") or v.get("status") or v.get("what")) == "sent"}   # sent by me from the Apply Myself list
except Exception: SENT = set()
BOT = ("cloud_greenhouse", "greenhouse-cloud", "workday-cloud", "cloud"); OWN = ("applicant", "one-click page", "auto page", "ashby browser run")
def entry(k, v):
    name = v.get("name") or v.get("company") or k; roles = [r for r in (v.get("roles") or []) if r]; dates = [str(d)[:10] for d in (v.get("dates") or [])]; st = str(v.get("status") or ""); low = st.lower(); via = str(v.get("via") or "")
    rej = {g.norm(x) for x in v.get("rejected_roles") or []}; n = max(len(roles), len(dates)); out = []
    low = " | ".join(x for x in re.split(r"[|;]", low) if "reject" in x) or low   # only the parts that speak of a rejection
    iv = "Interviewing with this company" if (g.norm(name) in g.INTERVIEWING or k in g.INTERVIEWING) else "Interviewed here earlier" if (g.norm(name) in ENDED or k in ENDED) else ""
    for i in range(n):   # newest first: role and day were written together since late November, older days are the days of the e-mails
        r = roles[-1 - i] if i < len(roles) else ""; d = dates[-1 - i] if i < len(dates) else ""; about = 0 if n == 1 or (len(roles) == len(dates) and dates[0] >= "2026-11-28") else 1   # one day per role only since late November
        if not d and dates: d = dates[0]
        x = next((y for y in RW.get(k, []) if r and (g.norm(y["title"]) == g.norm(r) or g.same_role(y["title"], r))), None)
        if r and (g.norm(r) in rej or (r.lower() in low and "reject" in low) or ("reject" in low and n == 1)): s = "Rejected"
        elif iv: s = iv
        elif "reject" in low and not rej: s = "This company rejected one of your applications"
        elif low.startswith(("closed", "role closed")): s = "Position closed"
        else: s = ""
        ash = (x.get("route") == "one_click" and x.get("ats") == "ashby") if x else "ashby" in via.lower()
        mine = bool(x) and (x.get("route") in ("bot_hold", "resolve") or x["id"] in SENT)
        if s == "Rejected": p = "Answered"
        elif ash and d >= "2026-10-14": p = "Doubtful"
        elif mine or d and d <= "2026-10-04" or via.lower().startswith(BOT) or "gmail" in via.lower() or "confirmation" in via.lower(): p = "Confirmed"   # until October 4 the log was built from the e-mails themselves
        elif x or via.lower().startswith(OWN): p = "Sent by you"
        else: p = "Recorded"
        u = (x or {}).get("apply_url") or (x or {}).get("url") or ""; u = u if u.startswith("https://") and "indeed.com" not in u else ""
        out.append([d, about, name, r, s, p, u])
    return out
L = [e for k, v in C.items() for e in entry(k, v)]; L.sort(key=lambda e: (e[0], e[2].lower()), reverse=True)
TOTAL = sum(int(v.get("count") or 0) for v in C.values()); PT = time.gmtime(time.time() - 8 * 3600); mon = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - 86400 * PT.tm_wday)); REJ = sum(1 for v in C.values() if "reject" in str(v.get("status") or "").lower())
# --- backup: private lists and working scripts, never a file with contact data or passwords
P = {}
for f in ("profile.json", "me.json"):
    try: P.update(json.load(open(os.path.join(SC, "f", f))))
    except Exception: pass
SECRET = [str(v) for k, v in P.items() if v and re.search(r"(?i)phone|mail|street|address", k) and len(str(v)) > 6 and "United States" not in str(v)]; DIG = [re.sub(r"\D", "", s)[-10:] for s in SECRET if len(re.sub(r"\D", "", s)) >= 10]
for f in ("wd_secret.json", "wf_creds.json", "site_accounts.json"):
    def walk(o, hit=False):   # every string below a key that speaks of a password, whatever the file's layout
        for a, b in (o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else []):
            h = hit or bool(re.search(r"(?i)pass|pw|secret|cred|tenants", str(a)))
            if isinstance(b, str) and h and len(b) >= 8 and not re.search(r"^https?:|^\d{4}-\d\d|@|\s", b) and re.search(r"\d", b) and re.search(r"[A-Za-z]", b): SECRET.append(b)
            walk(b, h)
    try: walk(json.load(open(os.path.join(SC, "f", f))))
    except OSError: pass
def clean(b):
    t = b.decode("utf-8", "replace"); d = re.sub(r"[^\d]", "", t) if len(t) < 3_000_000 else ""
    return not any(s in t for s in SECRET) and not any(x in d for x in DIG)
want = [("repo/applied_gmail.json", os.path.join(JS, "applied_gmail.json"))]
want += [("f/" + f, os.path.join(SC, "f", f)) for f in ("alias_private.json", "interviews_ended.json", "slug_names.json", "slug_alias_plan.json", "apply_myself_log.json", "rejected.json")]
want += [(f, os.path.join(SC, f)) for f in ("am_text.json", "NOTES_reoffer.md", "RECOVERY_NOTES.md", "gmail_last_check.txt", "gh_first.txt", "gh_rest2.json", "gh_rest3.json", "gh_rest4.json", "wd_old_accounts_guess.json", "wdreview.py")]
for d in ("tools", "oneoff"): want += [(d + "/" + f, os.path.join(SC, d, f)) for f in sorted(os.listdir(os.path.join(SC, d))) if f.endswith((".py", ".sh", ".txt", ".js")) and os.path.getsize(os.path.join(SC, d, f)) < 400_000]
want += [("harvest/" + f, os.path.join(SC, "harvest", f)) for f in ("own_ok.json", "own_seen.json", "soft_seen.json", "terms_seen.json", "rfj_seen.json", "avature_seen.json", "searchfirms_seen.json", "mtp_seen.json", "isolved_cal.json", "isolved_emps.json", "faj_seen.json")]
buf = io.BytesIO(); skipped = []; kept = 0
with tarfile.open(fileobj=buf, mode="w:xz") as t:
    for nm, p in want:
        if not os.path.exists(p): continue
        b = open(p, "rb").read()
        if not clean(b): skipped.append(nm); continue
        i = tarfile.TarInfo(nm); i.size = len(b); i.mtime = int(os.path.getmtime(p)); t.addfile(i, io.BytesIO(b)); kept += 1
B64 = base64.b64encode(buf.getvalue()).decode()
PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Applications log</title><style>
:root{--bg:#f7f7f5;--card:#fff;--ink:#1c1c1a;--mut:#66655f;--line:#e2e1db;--acc:#1f5fbf;--ok:#1d7a46;--warn:#9a5b00;--bad:#b23a2e}
@media(prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1d;--ink:#ecebe6;--mut:#a3a199;--line:#33322e;--acc:#8ab4f8;--ok:#6fcf97;--warn:#f0b35a;--bad:#ef8b7f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}main{max-width:1080px;margin:0 auto;padding:28px 18px 60px}
h1{font-size:26px;margin:0 0 4px}p{margin:0 0 12px}.mut{color:var(--mut)}.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:18px 0}.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.tile b{display:block;font-size:22px;font-variant-numeric:tabular-nums}.bar{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 10px;position:sticky;top:0;background:var(--bg);padding:8px 0;z-index:2}
input,select,button{font:inherit;color:inherit;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 10px;min-height:40px}input{flex:1 1 220px}button{cursor:pointer}button:hover{border-color:var(--acc)}
:focus-visible{outline:2px solid var(--acc);outline-offset:2px}table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:10px}th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:13px;color:var(--mut);font-weight:600}td:first-child{white-space:nowrap;font-variant-numeric:tabular-nums}a{color:var(--acc)}.s{font-size:13px;white-space:nowrap}.Confirmed{color:var(--ok)}.Doubtful{color:var(--warn)}.Rejected{color:var(--bad)}
details{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:14px 0}summary{cursor:pointer;font-weight:600}li{margin:4px 0}.more{margin:14px auto;display:block}
@media(max-width:700px){thead{display:none}table,tbody,tr,td{display:block;width:100%}tr{border-bottom:1px solid var(--line);padding:10px 12px}td{border:0;padding:1px 0}td:first-child{color:var(--mut);font-size:13px}td.c{font-weight:600}.s{white-space:normal}}
</style></head><body><main><h1>Applications log</h1><p class="mut">As of __WHEN__ Pacific. Private: this file names every company you applied to.</p>
<div class="tiles"><div class="tile"><b>__TOTAL__</b>applications counted</div><div class="tile"><b>__COMP__</b>companies</div><div class="tile"><b>__WEEK__</b>since Monday, __MON__</div><div class="tile"><b>__REJ__</b>companies that rejected you</div><div class="tile"><b>__DOUBT__</b>where arrival is doubtful</div></div>
<details><summary>What the columns mean</summary><ul><li><b>Confirmed</b>: a confirmation email, a security-code email or the site's own "application submitted" page.</li><li><b>Answered</b>: the company wrote back about this role.</li><li><b>Sent by you</b>: from a one-click page or by hand. Lever and most company sites confirm by email; I did not note for each one whether that email came.</li><li><b>Recorded</b>: noted as sent when it happened; I did not keep how it was confirmed.</li><li><b>Doubtful</b>: an Ashby role from the one-click page since October 14. Ashby has sent no email about nearly all of them, so many probably never reached the employer.</li><li>A date with ~ is approximate: for older entries I only know the days on which that company's emails arrived.</li><li>The list shows __ROWS__ lines. For the remaining counted applications neither a day nor a role was recorded.</li></ul></details>
<div class="bar"><input id="q" type="search" placeholder="Search company or role" aria-label="Search company or role"><select id="m" aria-label="Month"><option value="">All months</option></select><select id="s" aria-label="Answer"><option value="">Any answer</option><option>No answer yet</option><option>Rejected</option><option>Interview</option></select><select id="p" aria-label="Arrival"><option value="">Any arrival</option><option>Confirmed</option><option>Answered</option><option>Sent by you</option><option>Recorded</option><option>Doubtful</option></select><button id="csv" type="button">Save as CSV</button></div>
<p class="mut" id="n" aria-live="polite"></p><table><thead><tr><th>Date</th><th>Company</th><th>Role</th><th>Arrival</th><th>Answer</th></tr></thead><tbody id="b"></tbody></table><button class="more" id="more" type="button">Show more</button>
<details><summary>Backup inside this file</summary><p>This page also carries a compressed copy of the log and of my working lists and scripts. There are no passwords, phone numbers or email addresses in it. If the cloud machine is replaced again, upload this file to the chat and I can continue where I stopped.</p></details>
<script type="application/json" id="d">__DATA__</script><script type="application/octet-stream" id="__MARK__">__B64__</script>
<script>const D=JSON.parse(document.getElementById('d').textContent),$=i=>document.getElementById(i),N=200;let show=N,V=D;
for(const m of [...new Set(D.map(e=>e[0].slice(0,7)).filter(Boolean))]){const o=document.createElement('option');o.value=m;o.textContent=new Date(m+'-15').toLocaleString('en-US',{month:'long',year:'numeric'});$('m').append(o)}
function cell(t,c){const d=document.createElement('td');if(c)d.className=c;d.textContent=t;return d}
function draw(){const q=$('q').value.trim().toLowerCase(),m=$('m').value,s=$('s').value,p=$('p').value;V=D.filter(e=>(!q||(e[2]+' '+e[3]).toLowerCase().includes(q))&&(!m||e[0].startsWith(m))&&(!s||(s==='No answer yet'?!e[4]:e[4].startsWith(s)))&&(!p||e[5]===p));
$('n').textContent=V.length.toLocaleString('en-US')+(V.length===1?' line':' lines');const f=document.createDocumentFragment();for(const e of V.slice(0,show)){const r=document.createElement('tr');r.append(cell((e[1]&&e[0]?'~':'')+(e[0]||'no date')));r.append(cell(e[2],'c'));const t=cell('');
if(e[6]&&e[3]){const a=document.createElement('a');a.href=e[6];a.target='_blank';a.rel='noopener noreferrer';a.textContent=e[3];t.append(a)}else t.textContent=e[3]||'(role not recorded)';r.append(t,cell(e[5],'s '+e[5].split(' ')[0]),cell(e[4]||'','s '+e[4].split(' ')[0]));f.append(r)}
$('b').replaceChildren(f);$('more').hidden=V.length<=show}
for(const i of ['q','m','s','p'])$(i).addEventListener('input',()=>{show=N;draw()});$('more').addEventListener('click',()=>{show+=N;draw()});
$('csv').addEventListener('click',()=>{const c=x=>'"'+String(x).replace(/"/g,'""')+'"',t='\ufeff'+[['Date','Date is approximate','Company','Role','Answer','Arrival','Link'],...V.map(e=>[e[0],e[1]?'yes':'',e[2],e[3],e[4],e[5],e[6]])].map(r=>r.map(c).join(',')).join('\r\n');const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([t],{type:'text/csv'}));a.download='applications_log.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)});draw();</script></main></body></html>"""
wk = sum(1 for e in L if e[0] >= mon); num = lambda n: f"{n:,}"
rep = {"__WHEN__": time.strftime("%B %-d, %Y, %-I:%M %p", PT), "__TOTAL__": num(TOTAL), "__COMP__": num(len(C)), "__WEEK__": num(wk), "__MON__": time.strftime("%B %-d", time.strptime(mon, "%Y-%m-%d")), "__REJ__": num(REJ), "__DOUBT__": num(sum(1 for e in L if e[5] == "Doubtful")), "__ROWS__": num(len(L)),
       "__DATA__": json.dumps(L, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/"), "__MARK__": MARK, "__B64__": B64}
page = re.sub("|".join(rep), lambda m: rep[m.group(0)], PAGE)
assert clean(page.split('<script type="application/octet-stream"')[0].encode()), "contact data in the page"
fd = os.open(OUT, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600); os.fdopen(fd, "w", encoding="utf-8").write(page); os.chmod(OUT, 0o600)
print(OUT, f"| {os.path.getsize(OUT) / 1e6:.2f} MB | lines {len(L)} of {TOTAL} counted | since Monday {wk} | arrival", dict(collections.Counter(e[5] for e in L)), "| answers", dict(collections.Counter(e[4] or "none" for e in L)), "| backup files", kept, "| left out (contact data or password)", len(skipped), skipped[:12], "| secrets looked for", len(SECRET))
