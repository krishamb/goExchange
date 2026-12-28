import asyncio, sys
from playwright.async_api import async_playwright
US = open(sys.argv[1]).read()
Q = [("text", "What is your notice period?"), ("text", "How soon can you start?"), ("text", "What is your current salary?"), ("text", "What are your salary expectations?"), ("text", "Current company"), ("text", "Current job title"), ("text", "Where are you located?"), ("text", "LinkedIn Profile"),
     ("area", "Why are you interested in working at Acme?"), ("area", "Tell us about your experience building AI agents"), ("area", "What team are you currently managing?"), ("area", "Describe how you use AI in your day-to-day work"),
     ("yn", "Are you legally authorized to work in the United States?"), ("yn", "Will you now or in the future require visa sponsorship?"), ("yn", "Are you still employed with your most recent employer?"), ("yn", "Are you willing to relocate?"), ("yn", "Have you previously worked at Acme?"),
     ("yn", "Do you have an immediate family member who is a government official?"), ("radio", "How did you hear about us?", ["LinkedIn", "Referral", "Other"]), ("radio", "When are you available to start?", ["Immediately", "Within 1 month", "In 3 months"])]
def field(i, q):
    k, t = q[0], q[1]; h = f'<label class="ashby-application-form-question-title _required_x" for="f{i}">{t}</label>'
    if k == "text": b = f'<input type="text" id="f{i}" placeholder="Type here..." required>'
    elif k == "area": b = f'<textarea id="f{i}" placeholder="Type here..." required></textarea>'
    elif k == "yn": b = '<div class="ashby-application-form-input-yesno">' + "".join(f'<button type="button" data-option="{o.lower()}" aria-pressed="false" onclick="this.parentNode.querySelectorAll(\'button\').forEach(b=>{{b.className=\'\';b.setAttribute(\'aria-pressed\',\'false\')}});this.className=\'_active_x\';this.setAttribute(\'aria-pressed\',\'true\')">{o}</button>' for o in ("Yes", "No")) + '<input type="checkbox" style="display:none"></div>'
    else: b = "".join(f'<div class="_option_x"><span><input type="radio" name="r{i}" id="f{i}_{j}"></span><label for="f{i}_{j}">{o}</label></div>' for j, o in enumerate(q[2]))
    return f'<div class="ashby-application-form-field-entry" data-field-path="p{i}">{h}{b}</div>'
HTML = '<!doctype html><html><head><title>Staff Engineer @ Acme</title></head><body><h1>Staff Engineer</h1><form><div class="ashby-application-form-container"><div class="ashby-application-form-field-entry" data-field-path="_systemfield_name"><label class="ashby-application-form-question-title _required_x" for="n">Name</label><input id="n" type="text" required></div><div class="ashby-application-form-field-entry" data-field-path="_systemfield_email"><label class="ashby-application-form-question-title _required_x" for="e">Email</label><input id="e" type="email" required></div>' + "".join(field(i, q) for i, q in enumerate(Q)) + '<button class="ashby-application-form-submit-button" type="button" onclick="document.title=\'SUBMITTED\'">Submit Application</button></div></form></body></html>'
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--no-sandbox"]); c = await b.new_context(viewport={"width": 1100, "height": 900}); pg = await c.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:200])); pg.on("console", lambda m: errs.append("console: " + m.text[:160]) if m.type == "error" else None)
        async def r(route):
            u = route.request.url
            if u.startswith("https://jobs.ashbyhq.com/acme/") and route.request.resource_type == "document": await route.fulfill(status=200, content_type="text/html", body=HTML)
            else: await route.abort()
        await c.route("**/*", r)
        await pg.goto("https://jobs.ashbyhq.com/acme/11111111-2222-3333-4444-555555555555/application")
        await pg.evaluate("localStorage.setItem('akf_me', JSON.stringify({email:'tester@example.com', phone:'000', street:'x', zip:'0'}))")
        await pg.evaluate(US.split("// ==/UserScript==", 1)[1]); await pg.wait_for_timeout(1500)
        print('run:', await pg.evaluate("(async()=>{try{const r=await Promise.race([window.__AKF_LOADED.run({manual:true}),new Promise(r=>setTimeout(()=>r('timeout'),%d))]);return JSON.stringify(r||'done').slice(0,300)}catch(e){return 'ERR '+e}})()" % (int(sys.argv[2]) if len(sys.argv) > 2 else 25000)))
        out = await pg.evaluate("""()=>[...document.querySelectorAll('.ashby-application-form-field-entry')].map(e=>{const t=e.querySelector('.ashby-application-form-question-title').innerText;const i=e.querySelector('input[type=text],input[type=email],textarea');const a=e.querySelector('button[class*=_active_]');const r=e.querySelector('input[type=radio]:checked');return t+'  =>  '+(a?a.innerText:r?document.querySelector('label[for="'+r.id+'"]').innerText:i?i.value:'(none)')})""")
        for o in out: print(o[:330])
        print("title:", await pg.title(), "| page errors:", errs[:5]); print("panel:", (await pg.evaluate("(document.querySelector('#akf-status')||{}).textContent||''"))[:200]); await b.close()
asyncio.run(main())
