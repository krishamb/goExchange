"""amrun_test.py <user.js> <APPLY_MYSELF page>: walks the Apply Myself run with fake job pages (every https request is answered here; nothing leaves this machine)."""
import os, asyncio, json, sys, re
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
US = open(sys.argv[1]).read().split("// ==/UserScript==", 1)[1]; PAGE = "file://" + sys.argv[2]
GM = {"me": {"email": "tester@example.com", "phone": "000", "street": "x", "zip": "0"}}; LOG = []
SHIM = """(() => { if (location.protocol === 'file:' || !/^https?:/.test(location.protocol)) return;
const x = (m, k, v) => { const r = new XMLHttpRequest(); r.open('POST', 'https://gm.test/' + m, false); r.send(JSON.stringify({k, v})); return r.responseText; };
window.GM_getValue = k => { const t = x('get', k); return t ? JSON.parse(t) : undefined; }; window.GM_setValue = (k, v) => { x('set', k, v); }; window.unsafeWindow = window;
if (location.hostname === 'jobs.workable.com') return;   // not a site the script runs on
addEventListener('load', () => setTimeout(() => { %s
}, 60)); })();"""
def job(u):
    h = urlsplit(u).netloc; form = '<form onsubmit="return false"><p><label>First name <input name="first_name" required></label></p><p><label>Last name <input name="last_name" required></label></p><p><label>Email <input type="email" name="email" required></label></p><p><label><input type="checkbox" id="robot"> I am not a robot</label></p><button type="button" id="sub">Submit application</button></form>'
    if "ultipro" in h: return f'<h1>{h}</h1><p>Thank you for applying to be part of our team.</p>{form}<script>document.getElementById("sub").onclick=()=>{{ document.body.innerHTML = "<h1>Your application was submitted</h1>" }}</script>' if "/form" in u else '<h1>Posting</h1><p>Thank you for applying to be part of our team.</p><a id="ap" href="/form">Apply now</a>'
    if h == "jobs.workable.com": return f'<h1>Posting on a job board</h1><p>Thank you for your interest in us.</p><a id="ap" href="https://apply.workable.com/acme/j/{abs(hash(u))%9999}/apply/">Apply now</a>'
    how = "document.body.innerHTML = '<h1>Thank you for applying!</h1>'" if "bamboohr" in h or "rippling" in h else "location.href = '/done?x=1'" if "smartrecruiters" in h else "document.querySelector('form').innerHTML='<p>All set.</p>'"
    return f'<h1>{h}</h1><p>We thank you for applying your skills here.</p>{form}<script>document.getElementById("sub").onclick=()=>{{ {how} }}</script>' if "applytojob" in h else f'<h1>{h}</h1>{form}<script>document.getElementById("sub").onclick=()=>{{ {how} }}</script>'
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--no-sandbox"]); c = await b.new_context(viewport={"width": 1200, "height": 850}); errs = []
        async def r(route):
            u = route.request.url; h = urlsplit(u).netloc
            if h == "gm.test":
                d = json.loads(route.request.post_data or "{}")
                if u.endswith("/set"): GM[d["k"]] = d.get("v"); body = ""
                else: body = json.dumps(GM[d["k"]]) if d["k"] in GM else ""
                return await route.fulfill(status=200, headers={"access-control-allow-origin": "*"}, body=body)
            if route.request.resource_type != "document": return await route.abort()
            LOG.append(u); hd = {"content-type": "text/html"}
            if "rippling" in h: hd["cross-origin-opener-policy"] = "same-origin"      # a site that cuts the link to the list page
            await route.fulfill(status=200, headers=hd, body="<!doctype html><title>x</title><body>" + ("<h1>Your application has been submitted</h1>" if "/done" in u else job(u)))
        await c.route(re.compile(r"^https?://"), r); await c.add_init_script(SHIM % US)
        lst = await c.new_page(); lst.on("pageerror", lambda e: errs.append("list: " + str(e)[:200])); await lst.goto(PAGE)
        ids = await lst.evaluate("Q.map(x=>x.id)") if await lst.evaluate("typeof Q!=='undefined'") else await lst.evaluate("[...document.scripts].map(s=>s.textContent).join('').match(/var Q=(\\[.*?\\]),go=/)[1]")
        if isinstance(ids, str): Q = json.loads(ids.replace("<\\/", "</")); ids = [x["id"] for x in Q]
        hosts = {}; keep = []
        for x in Q:
            h = re.sub(r"^[^.]+\.(?=applytojob|bamboohr|zohorecruit|fa\.)", "", urlsplit(x["u"]).netloc)
            if hosts.setdefault(h, 0) < (2 if "smart" in h or "rippling" in h else 1): hosts[h] += 1; keep.append(x)
        if os.environ.get("ONLY"): keep = [x for x in Q if re.search(os.environ["ONLY"], x["u"])][:6]   # ONLY=<regex>: just these addresses
        keep = keep[:14] + [x for x in keep[14:] if "jobs.workable" in x["u"]][:1]; kid = {x["id"] for x in keep}
        await lst.evaluate("ids => localStorage.setItem('am-done', JSON.stringify(Object.fromEntries(ids.map(i => [i, 1]))))", [i for i in ids if i not in kid]); await lst.reload()
        print("queue", len(Q), "| test", len(keep), "| button:", await lst.inner_text("#go")); print("order:", [urlsplit(x["u"]).netloc for x in keep])
        async with c.expect_page() as pi: await lst.click("#go")
        pg = await pi.value; pg.on("pageerror", lambda e: errs.append("job: " + str(e)[:200])); n = 0
        for step in range(len(keep) + 2):
            await pg.wait_for_load_state("load"); await pg.wait_for_timeout(500)
            if "ultipro" in pg.url: await pg.click("#ap"); await pg.wait_for_load_state("load"); await pg.wait_for_timeout(2600); print("  form page that already says thank you ->", (await pg.inner_text("#akf-amrun")).replace("\n", " | ")[-28:])
            if urlsplit(pg.url).netloc == "jobs.workable.com": print("  board page, box:", await pg.locator("#akf-amrun").count()); await pg.click("#ap"); await pg.wait_for_load_state("load"); await pg.wait_for_timeout(500)
            if not await pg.locator("#akf-amrun").count(): print("  NO BOX at", pg.url); break
            t = (await pg.inner_text("#akf-amrun")).replace("\n", " | "); print(f"{step}: {urlsplit(pg.url).netloc} :: {t[:150]}")
            if "Run stopped" in t or "last one" in t: break
            if step == 0: await pg.wait_for_timeout(1500); await pg.screenshot(path=SCR + "/am_run1.png"); print("  address:", pg.url, "| name:", await pg.evaluate("window.name"), "| first name filled:", await pg.input_value("[name=first_name]"))
            if step == 4: await pg.click("#akf-amrun button:has-text('Skip')"); await pg.wait_for_timeout(400); continue
            await pg.click("#sub")
            for _ in range(12):
                await pg.wait_for_timeout(250); t = (await pg.inner_text("#akf-amrun")).replace("\n", " | ") if await pg.locator("#akf-amrun").count() else ""
                if "confirms it" in t: break
            if "confirms it" in t:
                if step == 0: await pg.screenshot(path=SCR + "/am_run2.png")
                if step == 1: n += 1; was = pg.url; await pg.wait_for_url(lambda u: u != was, timeout=9000); print("  moved on by itself"); continue
                await pg.click("#akf-amrun button:has-text('Next now')"); n += 1
            else: print("  no confirmation seen, pressing 'Sent, next'"); await pg.click("#akf-amrun button:has-text('Sent, next')"); n += 1
            await pg.wait_for_timeout(400)
        print("box at the end:", (await pg.inner_text("#akf-amrun")).replace("\n", " | ")[:200] if await pg.locator("#akf-amrun").count() else "none")
        print("sent", n, "| ticked on the list:", await lst.evaluate("[...document.querySelectorAll('li.off')].length") - (len(ids) - len(keep)), "| button:", await lst.inner_text("#go"))
        print("done marks", len([k for k in GM.get("done", {}) if k.startswith("am:")]), "| run log", len(GM.get("runlog", [])), "| queue state", GM["amq"].get("over"), "| any list in an address:", any("akam:" in u or len(urlsplit(u).fragment) > 10 for u in LOG))
        async with c.expect_page() as pi: await lst.click("#go")      # Start again: only the skipped one may be left
        pg2 = await pi.value; await pg2.wait_for_timeout(3500); print("second Start -> page", urlsplit(pg2.url).netloc, "| box:", (await pg2.inner_text("#akf-amrun")).replace("\n", " | ")[:110] if await pg2.locator("#akf-amrun").count() else "none", "| ticked now:", await lst.evaluate("[...document.querySelectorAll('li.off')].length") - (len(ids) - len(keep)), "| button:", await lst.inner_text("#go"))
        await lst.screenshot(path=SCR + "/am_list.png"); print("errors:", errs[:6]); await b.close()
SCR = sys.argv[3] if len(sys.argv) > 3 else "."
asyncio.run(main())
