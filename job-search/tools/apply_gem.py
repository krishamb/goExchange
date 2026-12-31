"""Gem job-board application filler: jobs.gem.com/<board>/<post id>, guest apply (no account, no login) (added 2026-12-28).

usage: apply_gem.py <queue.json> [--submit] [--pace MIN MAX]
  queue items: {"ats":"gem","url","tag","company","title","loc","where","resume":"exec|main","row","answers":{"<label substring>":"<answer>"},"min_posted":"YYYY-MM-DD"}

The page itself asks jobs.gem.com/api/public/graphql/batch for the posting (ExternalJobPosting: title, first publication, places, work type, pay text) and its form
(fields FIRST_NAME .. RESUME, then the employer's questions with their options; radio ids are the option ids). This bot reads that answer, checks place, date and title,
uploads the resume, fills every control from the reviewed rules of apply.py (through apply_kula.decide, the same guards: no AI-use certifications, no e-signatures, no
human-check questions, nothing guessed) and stops before "Apply without saving". Essay questions are answered only from the queue item's "answers".
With --submit it clicks "Apply without saving" (never "Apply and save", which would create a Gem profile) and waits for the page's own confirmation.
window.CAPTCHA_REQUIRED is false on the boards seen; a visible challenge is never touched: "NOT SUBMITTED: captcha". robots.txt answers 404 (no rules).
Host rules (blocks.json, first refusal pauses the host for an hour), reports (out/<tag>_gem_report.json, screenshots) and the one JSON line per item follow apply_kula.py.
Contact details come from the private profile at run time only and are never logged."""
import asyncio, datetime, json, os, random, re, sys, time
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apply_kula as K
K.ATS = ATS = "gem"
OUT, P, G, SUBMIT = K.OUT, K.P, K.G, "--submit" in sys.argv
FIELD = {"FIRST_NAME": lambda: K.FIRST, "LAST_NAME": lambda: K.LAST, "EMAIL": lambda: P["email"], "LINKEDIN_URL": lambda: P["linkedin"], "PHONE": lambda: P["phone"],
         "LOCATION": lambda: f"{P.get('city') or 'Santa Clara'}, CA", "FULL_NAME": lambda: P["name"]}
CONFIRM = re.compile(r"application (has been |was |is )?(successfully )?(submitted|received|sent)|thank(s| you) for (applying|your (application|interest))|we('ve| have) received your application|successfully applied", re.I)
MUT = re.compile(r"\bmutation\b")
WORKPLACE_Q = re.compile(r"where (will|would|do) you (be )?(work|working|plan)|which (office|location|city)|preferred (office|location|work location)|office preference", re.I)
BEACON = re.compile(r"/api/wptm?(/|$|\?)")   # the page's own load-time statistics (navigation timing); Gem answers 403 to visitors without a session: not a refusal of the page
UNITS = r"""()=>{
 const txt=e=>(e.innerText||e.textContent||'').replace(/\s+/g,' ').trim();
 const vis=e=>{const r=e.getBoundingClientRect(); const c=getComputedStyle(e); return e.type==='file'||(c.visibility!=='hidden'&&c.display!=='none'&&(r.width>0||e.type==='radio'||e.type==='checkbox'));};
 const C=[...document.querySelectorAll('input,textarea,select,[role=combobox]')].filter(e=>vis(e)&&!['hidden','submit','button'].includes(e.type)&&!(e.tagName==='INPUT'&&e.closest('[role=combobox]')&&e.closest('[role=combobox]')!==e));
 const out=[]; const map=new Map();
 for(const c of C){
   let e=c, t='';
   while(e.parentElement&&e!==document.body){ e=e.parentElement;
     let s=txt(e); for(const l of e.querySelectorAll('label')){ const f=l.getAttribute('for'); const x=f&&document.getElementById(f); if((x&&['radio','checkbox'].includes(x.type))||l.querySelector('input[type=radio],input[type=checkbox]')) s=s.replace(txt(l),''); }
     s=s.replace(/Click to upload or drag and drop here/,'').replace(/^[\s*]+|[\s*]+$/g,''); if(s){t=s;break;} }
   if(!map.has(e)){ map.set(e,{label:t.slice(0,900),req:/\*/.test(txt(e).slice(0,1200)),ctrls:[]}); out.push(map.get(e)); }
   const u=map.get(e); const i=(window.__gn=(window.__gn||0)+1); c.setAttribute('data-gx',i);
   const l=c.id&&document.querySelector('label[for="'+CSS.escape(c.id)+'"]')||c.closest('label'); u.ctrls.push({i:i,tag:c.tagName,type:c.type||'',id:c.id||'',role:c.getAttribute('role')||'',opt:['radio','checkbox'].includes(c.type)?(l?txt(l):''):'',val:c.type==='radio'||c.type==='checkbox'?String(c.checked):(c.value||''),opts:c.tagName==='SELECT'?[...c.options].map(o=>o.text):[]});
 }
 return out; }"""

async def units(page): return await page.evaluate(UNITS)

def kind_of(u, q):
    c = u["ctrls"][0]
    if c["type"] == "file": return "file"
    if c["type"] == "radio": return "radio"
    if c["type"] == "checkbox": return "checkbox"
    if c["tag"] == "SELECT": return "select"
    if c["role"] == "combobox": return "rselect"
    if c["tag"] == "TEXTAREA": return "textarea"
    if c["type"] == "date" or (q or {}).get("answerType") == "DATE": return "date"
    if c["type"] == "number" or (q or {}).get("answerType") in ("NUMBER", "NUMERIC"): return "number"
    return "text"

async def set_text(page, i, v):
    if re.search(r"__[A-Z]{3,}__", str(v)): return ""   # an internal token of the rules is never typed into a form (2026-12-31)
    e = page.locator(f'[data-gx="{i}"]').first; await e.scroll_into_view_if_needed(timeout=5000); await e.fill(v); await page.wait_for_timeout(random.uniform(150, 400)); return await e.input_value()

async def combo(page, i, want=None):
    """Open a drop-down control; without want return its options, else choose the option with that exact text."""
    e = page.locator(f'[data-gx="{i}"]').first; await e.scroll_into_view_if_needed(timeout=5000); await e.click(); await page.wait_for_timeout(500)
    L = page.locator('[role=option], [role=menuitem], [role=menuitemradio]'); T = [re.sub(r"\s+", " ", x).strip() for x in await L.all_inner_texts()]
    if want is None: await page.keyboard.press("Escape"); return T
    for k, t in enumerate(T):
        if t == want: await L.nth(k).click(); await page.wait_for_timeout(300); return t
    await page.keyboard.press("Escape"); return None

async def run_one(br, item):
    job = K.Job(item); R = job.report; rp = f"{OUT}/{job.tag}_{ATS}_report.json"; ctx = None; st = {"refused": None, "sent": None, "blocked": []}; Q = {}
    G["JOB_CHOICE_RULES"] = [(K.COMMUTE_Q.pattern, ["Yes", "yes"] if K.BAY_RE.search(str(item.get("where") or "") + " " + str(item.get("loc") or "")) else ["No", "no"])]; G["JOB_TEXT_RULES"] = []
    if K.prior_company_apps:
        try: _pc, _pt, prior = K.prior_rules(job.tag, item.get("company"), item.get("title"))
        except Exception: _pc, _pt, prior = [], [], []
        G["JOB_CHOICE_RULES"] = list(_pc) + G["JOB_CHOICE_RULES"]; G["JOB_TEXT_RULES"] = list(_pt)
    def stop(m): R["result"] = m; return R
    try:
        host = urlsplit(job.url).hostname or ""; m = re.match(r"https://jobs\.gem\.com/([^/?#]+)/([^/?#]+)", job.url)
        if not m: return stop("ERROR: not a Gem posting address")
        if K.NEVER_APPLY.search(job.tag + " " + item.get("company", "") + " " + job.url): return stop("NOT SUBMITTED: do-not-apply company")
        if K.JUNIOR_LEVEL.search(item.get("title", "") or ""): return stop("NOT SUBMITTED: explicit junior level in the title")
        lb = K.location_block(item.get("company", ""), job.url, item.get("loc", ""), item.get("where", ""), item.get("title", ""))
        if lb: return stop("NOT SUBMITTED: location (" + lb + ")")
        v, why = K.location_gate(item); R["location"] = why
        if v == "out": return stop(f"NOT SUBMITTED: location ({why})")
        if host in K.REFUSED_HOSTS: return stop(f"NOT SUBMITTED: {host} refused earlier in this run")
        pz = K.host_paused(host)
        if pz: return stop(f"NOT SUBMITTED: {host} is paused in blocks.json until {pz}")
        rb = K.robots_check(host, [job.url])
        if rb: return stop("NOT SUBMITTED: " + rb)
        ctx = await br.new_context(user_agent=K.UA, viewport={"width": 1280, "height": 1600}, locale="en-US", timezone_id="America/Los_Angeles", service_workers="block"); page = await ctx.new_page()
        async def guard(route):
            r = route.request
            if not SUBMIT and "/graphql" in r.url and r.method == "POST":
                try: b = json.loads(r.post_data or "[]")
                except Exception: b = []
                ops = [x.get("operationName") for x in b if MUT.search((x.get("query") or "")[:4000])]
                if ops: st["blocked"].append(",".join(map(str, ops))); await route.abort(); return
            await route.continue_()
        await page.route("**/*", guard)
        async def on(r):
            try:
                if (urlsplit(r.url).hostname or "").endswith("gem.com") and r.status in K.REFUSAL and r.request.resource_type in ("document", "xhr", "fetch") and "identification." not in r.url and not BEACON.search(r.url): st["refused"] = st["refused"] or (urlsplit(r.url).hostname, r.status, r.url[:120])
                if "/graphql" in r.url:
                    for a, c in zip(json.loads(r.request.post_data or "[]"), await r.json()):
                        if a.get("operationName") == "ExternalJobPosting": Q.update(c.get("data") or {})
                        elif MUT.search((a.get("query") or "")[:4000]): R.setdefault("mutations", []).append(a.get("operationName")); st["sent"] = {"op": a.get("operationName"), "status": r.status, "errors": [str(e.get("message"))[:160] for e in (c.get("errors") or [])][:4], "data": sorted((c.get("data") or {}).keys())[:4]}
            except Exception: pass
        page.on("response", on)
        await page.goto(job.url, wait_until="domcontentloaded", timeout=60000)
        for _ in range(24):
            if Q.get("oatsJobPostFieldsAndQuestions") or st["refused"]: break
            await page.wait_for_timeout(500)
        await page.wait_for_timeout(1500)
        if st["refused"]: K.pause_host(*st["refused"]); return stop(f"NOT SUBMITTED: {st['refused'][0]} answered {st['refused'][1]}; host paused for one hour")
        j = Q.get("oatsExternalJobPosting") or {}; F = Q.get("oatsJobPostFieldsAndQuestions") or {}
        if not j or j.get("isApplicationFormHidden"): return stop("NOT SUBMITTED: job closed" if not j else "NOT SUBMITTED: the form is hidden")
        t0 = int(j.get("firstPublishedTsSec") or 0); day = time.strftime("%Y-%m-%d", time.gmtime(t0 - 8 * 3600)) if t0 else ""
        jb = j.get("job") or {}; mode = (jb.get("locationType") or "").lower(); places = [x.get("name") or x.get("city") or "" for x in (j.get("locations") or jb.get("locations") or [])]
        R["posting"] = {"title": j.get("title"), "published": day, "mode": mode, "places": places, "pay": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", j.get("compensationHtml") or ""))[:200]}
        K.log(job.tag, f"posting: {j.get('title')} | {day} | {mode} | {'; '.join(places)[:120]} | {R['posting']['pay'][:120]}")
        if K.norm(j.get("title")) != K.norm(item.get("title")): return stop(f"NOT SUBMITTED: the page's title is {j.get('title')!r}")
        if item.get("min_posted") and day and day < str(item["min_posted"]): return stop(f"NOT SUBMITTED: posted {day}, before {item['min_posted']}")
        if await page.evaluate("() => window.CAPTCHA_REQUIRED === true") or await K.challenge(page): R["captcha_seen"] = True; return stop("NOT SUBMITTED: captcha")
        body = await K.text(page)
        if K.five_days(body) and not K.BAY_RE.search(str(item.get("where"))): return stop(f"NOT SUBMITTED: location (5 days a week in the office: {K.five_days(body)!r})")
        qs = {K.norm(q["text"])[:70]: q for q in (F.get("questions") or [])}; kinds = [f["fieldType"] for f in F.get("fields") or []]
        f = page.locator("input[type=file]").first
        if not await f.count(): return stop("NOT SUBMITTED: no resume field")
        await f.set_input_files(job.resume); await page.wait_for_timeout(2500); up = os.path.basename(job.resume); b2 = await K.text(page)
        if up[:18] in b2 or up.split(".")[0][:18] in b2: job.ans("Resume", up)
        else: job.miss({"label": "Resume upload (not confirmed on the page)", "kind": "file"})
        done, U = set(), await units(page)
        tf = [x for x in kinds if x in FIELD]; n = 0
        for u in U:
            lab = u["label"]; c0 = u["ctrls"][0]; q = next((v for k, v in qs.items() if k and K.norm(lab).startswith(k[:60])), None); kd = kind_of(u, q)
            if kd == "file":
                if q and q.get("isRequired"): job.miss({"label": lab, "kind": "file"})
                continue
            if q is None and kd == "text" and n < len(tf):   # the contact fields, in the order the form definition gives them
                name = tf[n]; n += 1; val = FIELD[name](); got = await set_text(page, c0["i"], val)
                if not got: job.miss({"label": name, "kind": "text"})
                else: job.ans(name, "filled")
                continue
            head = q["text"].strip() if q else lab; desc = (q or {}).get("description") or ""; req = bool(q.get("isRequired")) if q else u["req"]
            opts = [c["opt"] for c in u["ctrls"]] if kd in ("radio", "checkbox") else c0["opts"] if kd == "select" else await combo(page, c0["i"]) if kd == "rselect" else []
            fd = {"label": head, "head": "", "ctx": desc, "kind": {"rselect": "select"}.get(kd, kd), "opts": opts, "req": req, "multi": kd == "checkbox" and len(opts) > 1, "val": ""}
            d = K.decide(job, fd); a = d.get("act")
            if WORKPLACE_Q.search(head) and d.get("src") != "override" and req: a, d = "leave", {"why": "which office: set it per role in \"answers\""}   # the rules would pick "Remote" even where that option is for another team
            if a == "text":
                got = await set_text(page, c0["i"], d["val"]); job.ans(head, d["val"] if not re.search(r"phone|e-?mail|address", head, re.I) else "filled")
                if not got: job.miss(fd)
            elif a == "date": got = await set_text(page, c0["i"], d["val"]); job.ans(head, d["val"])
            elif a in ("pick", "picks", "check"):
                ks = [d["k"]] if a == "pick" else d["ks"] if a == "picks" else [0]
                for k in ks:
                    if kd in ("radio", "checkbox"):
                        i = u["ctrls"][k]["i"]; e = page.locator(f'[data-gx="{i}"]').first; cid = u["ctrls"][k]["id"]; lb2 = page.locator(f'label[for="{cid}"]').first
                        if cid and await lb2.count(): await lb2.click()
                        else: await e.check(force=True)
                        await page.wait_for_timeout(250)
                        if not await e.is_checked(): job.miss(dict(fd, label=head + " (the click did not take)"))
                    elif kd == "select": await page.locator(f'[data-gx="{c0["i"]}"]').first.select_option(label=opts[k])
                    else:
                        if not await combo(page, c0["i"], opts[k]): job.miss(fd)
                job.ans(head, "; ".join(opts[k] for k in ks) if opts else "checked")
            elif a == "skip" or (a in ("keep", "none") and not req): continue
            elif not req and a == "leave": continue
            else: job.miss(fd, d.get("why") or ("no rule" if a == "none" else None))
        missing = [k for k, q in qs.items() if q.get("isRequired") and not any(K.norm(u["label"]).startswith(k[:60]) for u in U)]
        for k in missing: job.miss({"label": qs[k]["text"], "kind": qs[k]["answerType"]}, "the control was not found on the page")
        await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_dry.png", full_page=True); R["screenshot"] = f"{OUT}/{job.tag}_{ATS}_dry.png"
        if R["unanswered"]: return stop(("NOT SUBMITTED: " if SUBMIT else "DRY RUN: ") + f"{len(R['unanswered'])} required field(s) unanswered")
        btn = page.get_by_role("button", name=re.compile(r"^\s*apply without saving\s*$", re.I)).first
        if not await btn.count(): btn = page.get_by_role("button", name=re.compile(r"^\s*(submit( application)?|apply)\s*$", re.I)).last
        if not await btn.count(): return stop(("NOT SUBMITTED: " if SUBMIT else "DRY RUN: ") + "no 'Apply without saving' button")
        if await K.challenge(page): R["captcha_seen"] = True; return stop("NOT SUBMITTED: captcha")
        if not SUBMIT: return stop("DRY RUN: ready")
        await btn.scroll_into_view_if_needed(timeout=5000); await page.wait_for_timeout(random.uniform(900, 2200)); R["submit_clicked"] = True; await btn.click()
        for k in range(60):
            await page.wait_for_timeout(1000)
            if await K.challenge(page): R["captcha_seen"] = True; await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_captcha.png", full_page=True); return stop("NOT SUBMITTED: captcha")
            t = await K.text(page); m2 = CONFIRM.search(t); ok = st["sent"] and st["sent"]["status"] < 300 and not st["sent"]["errors"]
            if m2 and ok and not await page.locator("input[type=file]").count():
                R["submitted"] = True; R["result"] = "submitted: " + re.sub(r"\s+", " ", t[max(0, m2.start() - 60):m2.end() + 160])[:260]; await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_submitted.png", full_page=True); return R
            if st["sent"] and (st["sent"]["errors"] or st["sent"]["status"] >= 400): R["errors"].append(f"the submit answered {st['sent']}"[:300]); break
        await page.screenshot(path=f"{OUT}/{job.tag}_{ATS}_after_submit.png", full_page=True); R["errors"].append(str(st["sent"])[:300])
        return stop("NOT SUBMITTED: no confirmation after 'Apply without saving' (it was clicked: check before any retry)")
    except Exception as e: return stop(f"ERROR {type(e).__name__}: {str(e)[:200]}")
    finally:
        if st["blocked"]: R["blocked_requests"] = st["blocked"][:8]
        json.dump(R, open(rp, "w"), indent=1); print(json.dumps({k: R.get(k) for k in ("tag", "ats", "url", "submitted", "result", "unanswered", "errors")}), flush=True)
        if ctx:
            try: await ctx.close()
            except Exception: pass

async def main():
    q = json.load(open(sys.argv[1])); pace = K.PACE
    async with async_playwright() as p:
        br = await p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--no-sandbox"])
        for n, it in enumerate(q):
            rp = f"{OUT}/{it['tag']}_{ATS}_report.json"
            try:
                if json.load(open(rp)).get("submitted"): print(json.dumps({"tag": it["tag"], "submitted": True, "result": "ALREADY SUBMITTED earlier (skipped)"}), flush=True); continue
            except Exception: pass
            await asyncio.wait_for(run_one(br, it), timeout=600)
            if n < len(q) - 1: await asyncio.sleep(random.uniform(*pace))
        await br.close()

if __name__ == "__main__": asyncio.run(main())
