"""am_cards.py [days=7] -> the applicant's Apply Myself page as short cards (added 2026-12-28): role, employer, place, pay, posting date, what it is and why a bot could not send it.
Text per role comes from $SC/am_text.json ({row id: {group L/A/P/S, place, pay, what, why, found, n}}, written by $SC/tools/am_text_write.py; private, not in the repo); a row without text gets place / pay / first sentence out of its note.
Leadership first, then architects and staff, product, senior engineers; inside a group in the order of that file, new rows (no text yet) by seniority after them.
Output: $SC/APPLY_MYSELF_<date>_<time>Z.html (0600). No contact details in it."""
import html, json, os, re, sys, time
from urllib.parse import urlsplit
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import rows as R, gates
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; DAYS = float(sys.argv[1]) if len(sys.argv) > 1 else 7
FIN = json.load(open(SC + "/f/finished_apps.json")) if os.path.exists(SC + "/f/finished_apps.json") else {}   # {row id: what is left}: applications a bot filled in to the last page, only the applicant's signature is missing (private); shown first and whatever their age
SKIP = set(filter(None, os.environ.get("AM_SKIP", "").split(",")))   # row ids left off (e.g. a role the bot is trying right now)
VER = re.search(r"const VERSION = '([^']+)'", open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ashby_fill", "core.js")).read()).group(1).replace("-", ".")   # the published filler
CUT = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 8 * 3600 - DAYS * 86400)); T = json.load(open(SC + "/am_text.json")) if os.path.exists(SC + "/am_text.json") else {}; e = html.escape
OWN = json.load(open(SC + "/oneoff/why_am.json")) if os.path.exists(SC + "/oneoff/why_am.json") else {}   # texts written for one role ({row id: {"w", "w2"}}, private): the guided run fills "why us" questions with them, the card shows them for copying
FILL = re.compile(r"smartrecruiters|workable|rippling|zohorecruit|oraclecloud|ultipro|recruitingbypaycor|bamboohr|applytojob|workforcenow\.adp|murata|westinghouse|newyorklife|squarespace|greenhouse|jobvite|icims|teamtailor|pinpoint|myworkday|mycareer\.verizon|careers\.roberthalf")
RUN1 = re.compile(r"^jobs\.smartrecruiters\.com$|\.icims\.com$|^(apply|jobs)\.workable\.com$|\.bamboohr\.com$|^ats\.rippling\.com$|^jobs\.gem\.com$|\.pinpointhq\.com$|^workforcenow\.adp\.com$|\.teamtailor\.com$|\.zohorecruit\.(com|eu|in)$|\.ultipro\.com$|recruitingbypaycor\.com$|\.applytojob\.com$|\.oraclecloud\.com$|^(jobs|app)\.jobvite\.com$|greenhouse\.io$")   # the form filler runs on the page itself (ashby_fill/build.py GENERIC_MATCH)
RUN2 = re.compile(r"murata\.com$|westinghousenuclear\.com$|newyorklife\.com$")   # the page's Apply button leads to such a site: at the end of the run
RUN3 = re.compile(r"\.myworkday(jobs|site)\.com$")   # Workday wants an account at each company, so these come last (filler from 2026.12.29.9)
RUN4 = re.compile(r"^(mycareer\.verizon|careers\.roberthalf)\.com$")   # their Apply button leads to Workday
G = [("F", "Finished, only your signature is missing"), ("L", "Leadership"), ("A", "Architects, principal and staff engineers"), ("P", "Product managers"), ("S", "Senior engineers")]
def group(t): return "P" if re.search(r"(?i)product (manager|owner)", t) and not re.search(r"(?i)director|head|vp|vice president|chief", t) else "L" if re.search(r"(?i)director|head\b|vp\b|vice president|chief|\bcto\b|manager|president", t) else "A" if re.search(r"(?i)architect|principal|staff|lead|distinguished|technical staff", t) else "S"
C = {k: [] for k, _ in G}
for x in R.load():
    if x.get("route") != "apply_myself" or x.get("dropped") or x["id"] in SKIP: continue
    d = R.posted(x)[0]
    if R.applied(x) or ((not d or d < CUT) and x["id"] not in FIN): continue
    t = T.get(x["id"]); n = re.sub(r"\s+", " ", x.get("note") or "")
    if not t:
        m = re.search(r"\$\s?\d{2,3},\d{3}(?:\s*(?:-|–|to)\s*\$?\s?\d{2,3},\d{3})?", n); parts = [p.strip() for p in n.split(";")]
        t = dict(group=group(x["title"]), place=re.sub(r"\s*\(.*", "", x.get("location") or (parts[1].split(". ")[0] if len(parts) > 1 else "see the posting"))[:70], pay=m.group(0).replace(" - ", " – ") if m else "not stated", what=(n.split(". ")[1][:220] + ".") if ". " in n else "", why="The bot can't send this one.", found=False, n=500 + R.rank(x["title"]))
    if x["id"] in FIN: t = {**t, "group": "F", "why": FIN[x["id"]], "n": list(FIN).index(x["id"])}
    C[t["group"]].append((t["n"], d, x, t))
FNOTE = '<p class="note">The bot took these to the last page, so each needs only a few minutes. Or write "yes, sign them" in the chat and the bot signs and sends them. Some are older than 7 days; they were new when the bot started them.</p>'
now = time.gmtime(); N = sum(map(len, C.values())); day = lambda d: time.strftime("%b %-d", time.strptime(d, "%Y-%m-%d"))
def own(i):
    o = OWN.get(i) or {}
    return "" if not o.get("w") else '<details><summary>Text for "why us" questions</summary>' + "".join(f"<p class=own>{e(o[k])}</p><button type=button class=cp>Copy</button>" for k in ("w", "w2") if o.get(k)) + "</details>"
def card(x, d, t):
    u = x.get("apply_url") or x["url"]; f = FILL.search(urlsplit(u).netloc) is not None
    return (f'<li id="{x["id"]}"><label class="done"><input type="checkbox" aria-label="Done"></label><div><h3><a href="{e(u)}" target="_blank" rel="noopener">{e(x["title"])}</a></h3>'
            f'<p class="co">{e(x["company"])}</p><p class="facts"><span>{e(t["place"])}</span><span>{"Pay " if t["pay"].startswith("not") else ""}{e(t["pay"])}</span><span>{"Found" if t.get("found") else "Posted"} {day(d)}{", our 7-day limit ends tonight" if d == CUT else ""}</span></p>'
            f'<p>{e(t["what"])}</p><p class="why"><b>Needs you:</b> {e(t["why"])}{" <span class=fill>Form filler works here</span>" if f else ""}</p>{own(x["id"])}</div></li>')
B = "".join(f'<section><h2>{e(nm)} <span>{len(C[k])}</span></h2>{FNOTE if k == "F" else ""}<ol>' + "".join(card(x, d, t) for _, d, x, t in sorted(C[k], key=lambda a: (a[0], a[2]["company"]))) + "</ol></section>" for k, nm in G if C[k])
Q = [[], [], [], []]
for k, _ in G:
    for _, d, x, t in sorted(C[k], key=lambda a: (a[0], a[2]["company"])):
        u = x.get("apply_url") or x["url"]; h_ = urlsplit(u).netloc.lower(); i = 0 if RUN1.search(h_) else 1 if RUN2.search(h_) else 2 if RUN3.search(h_) else 3 if RUN4.search(h_) else None
        if i is not None: Q[i].append({"id": x["id"], "c": x["company"], "t": x["title"], "u": u, "w": t["why"], "y": t["pay"], "z": t["place"], **{k: v for k, v in (("v", (OWN.get(x["id"]) or {}).get("w")), ("v2", (OWN.get(x["id"]) or {}).get("w2"))) if v}, **gates.facts(x["company"], x["title"])})
Q = Q[0] + Q[1] + Q[2] + Q[3]; QJ = json.dumps(Q).replace("</", "<\\/")
nf = sum(1 for v in C.values() for _, _, x, _ in v if FILL.search(urlsplit(x.get("apply_url") or x["url"]).netloc))
H = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Apply Myself, {time.strftime("%b %-d", time.gmtime(time.time() - 8 * 3600))}</title><style>
:root{{--bg:#f6f7f5;--card:#fff;--ink:#1c2321;--soft:#5a6662;--line:#dde2de;--acc:#0b6b57;--tag:#e3f0ec}}
@media(prefers-color-scheme:dark){{:root{{--bg:#141917;--card:#1c2320;--ink:#e8ece9;--soft:#a3afaa;--line:#2d3733;--acc:#6fd0b7;--tag:#1f3b34}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}}
main{{max-width:760px;margin:0 auto;padding:28px 16px 60px}}h1{{font-size:1.7rem;line-height:1.2;margin:0 0 8px}}header p{{margin:0 0 6px;color:var(--soft)}}
h2{{font-size:1.15rem;margin:36px 0 10px;padding-bottom:6px;border-bottom:2px solid var(--ink)}}h2 span{{color:var(--soft);font-weight:400}}
ol{{list-style:none;margin:0;padding:0}}li{{display:grid;grid-template-columns:32px 1fr;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 14px 12px 8px;margin:0 0 10px}}
li>div{{min-width:0;overflow-wrap:anywhere}}li p{{margin:4px 0 0}}h3{{font-size:1.05rem;line-height:1.3;margin:0}}a{{color:var(--acc);text-decoration-thickness:1px;text-underline-offset:3px}}a:focus-visible,input:focus-visible{{outline:3px solid var(--acc);outline-offset:2px}}
.co{{font-weight:600}}.facts{{color:var(--soft);font-variant-numeric:tabular-nums}}.facts span+span::before{{content:" · "}}.why,.note{{color:var(--soft)}}.note{{margin:0 0 10px}}.why b{{color:var(--ink);font-weight:600}}
details{{margin:8px 0 0}}summary{{cursor:pointer;color:var(--acc)}}.own{{border-left:3px solid var(--line);padding-left:10px}}.cp{{margin:6px 0 2px;font:inherit;font-size:.9rem;padding:4px 12px;border:1px solid var(--line);border-radius:6px;background:var(--tag);color:var(--acc);cursor:pointer}}
.fill{{display:inline-block;background:var(--tag);color:var(--acc);border-radius:4px;padding:0 6px;font-size:.85rem}}.done{{padding-top:2px;text-align:center}}.done input{{width:18px;height:18px;accent-color:var(--acc)}}
.run{{margin:16px 0;padding:14px 16px;background:var(--card);border:1px solid var(--line);border-radius:8px}}.run p{{margin:8px 0 0}}.run button{{font:600 1rem system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:10px 18px;border:0;border-radius:8px;background:var(--acc);color:var(--card);cursor:pointer}}.run button:focus-visible{{outline:3px solid var(--ink);outline-offset:2px}}li.off{{opacity:.45}}#left{{color:var(--ink);font-weight:600}}</style></head><body><main><header><h1>Apply Myself: {N} roles</h1>
<p>Posted or found since {day(CUT)}, checked {time.strftime("%b %-d, %-I:%M %p", time.gmtime(time.time() - 8 * 3600))} PT. The strongest are first in each group.</p>
<div class="run"><button id="go" type="button">Start: fill {len(Q)} forms one after another</button><p>Each form fills itself. You check it, do the step named in the box at the bottom right and press Submit, and the next form opens by itself. Finished cards get their tick here. It needs form filler {VER} or newer: in Tampermonkey, choose Check for userscript updates once.</p><p>Several forms ask for your street address, which isn't on your resumes. Type it once under Setup in the filler's box at the bottom left, and every form gets it.</p><p>The Workday forms come last. Sign in or create the account there yourself; after that every step fills itself and you press Save and Continue.</p></div>
<p>Use your Executive resume for leadership roles and the Distinguished Architect one for the rest. Tick a card when it's done. <span id="left"></span></p></header>{B}</main><script>
(function(){{var K="am-done",S={{}};try{{S=JSON.parse(localStorage.getItem(K)||"{{}}")}}catch(e){{}}var L=[].slice.call(document.querySelectorAll("li"));
function n(){{var k=L.filter(function(l){{return !l.classList.contains("off")}}).length;document.getElementById("left").textContent=k+" to go."}}
L.forEach(function(l){{var c=l.querySelector("input");if(S[l.id]){{c.checked=true;l.classList.add("off")}}c.addEventListener("change",function(){{l.classList.toggle("off",c.checked);if(c.checked)S[l.id]=1;else delete S[l.id];try{{localStorage.setItem(K,JSON.stringify(S))}}catch(e){{}}n()}})}});n();
var Q={QJ},go=document.getElementById("go"),W=null;
function left(){{return Q.filter(function(x){{return !S[x.id]}})}}
function pack(){{return btoa(unescape(encodeURIComponent(JSON.stringify({{items:left()}})))).replace(/\\+/g,"-").replace(/\\//g,"_").replace(/=+$/,"")}}
function label(){{var k=left().length;go.textContent=k>1?"Start: fill "+k+" forms one after another":k?"Start: fill the last form":"All of these are done";go.disabled=!k}}
go.addEventListener("click",function(){{var a=left();if(a.length)W=window.open(a[0].u+(a[0].u.indexOf("#")<0?"#akam":""),"akam:"+pack())}});
window.addEventListener("message",function(m){{var d=m.data||{{}};if(d.akam==="need"&&m.source){{m.source.postMessage({{akamq:pack()}},"*");return}}
if(d.akam==="sent"&&d.id){{var l=document.getElementById(d.id),c=l&&l.querySelector("input");if(c&&!c.checked){{c.checked=true;c.dispatchEvent(new Event("change"))}}label()}}}});
document.addEventListener("change",label);label();
document.addEventListener("click",function(ev){{var b=ev.target.closest&&ev.target.closest(".cp");if(!b)return;var p=b.previousElementSibling,t=p.textContent;function ok(){{b.textContent="Copied";setTimeout(function(){{b.textContent="Copy"}},1500)}}
function old(){{var r=document.createRange();r.selectNodeContents(p);var s=getSelection();s.removeAllRanges();s.addRange(r);try{{if(document.execCommand("copy"))ok()}}catch(e){{}}}}
if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(t).then(ok,old);else old()}})}})();</script></body></html>'''
p = f"{SC}/APPLY_MYSELF_{time.strftime('%Y-%m-%d_%H%MZ', now)}.html"; open(p, "w").write(H); os.chmod(p, 0o600); print(p, "| roles", N, {k: len(v) for k, v in C.items()}, "| filler", nf)
