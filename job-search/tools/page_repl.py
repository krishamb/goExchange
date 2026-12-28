"""page_repl.py <name> <start url>: keep one browser page open and run small command files against it, one at a time.
Write $SC/oneoff/repl/<name>.cmd (Python, async, sees pg, ctx, P (profile), show(), shot()); output (contact details masked) lands in
<name>.out and ends with a line "== done N". Stops after 40 minutes or when <name>.quit exists. Never prints raw contact details."""
import asyncio, json, os, re, sys, textwrap, time, traceback
from playwright.async_api import async_playwright
SC = "/tmp/claude-0/s/909031606041/scratchpad"; D = SC + "/oneoff/repl"; name, url = sys.argv[1], sys.argv[2]
P = json.load(open(SC + "/f/profile.json")); OUT = open(f"{D}/{name}.out", "a", buffering=1)
def mask(s):
    s = str(s)
    for k, v in P.items():
        if isinstance(v, str) and len(v) > 5 and re.search(r"mail|phone|mobile|street|address|zip|postal|linkedin", k, re.I): s = s.replace(v, f"<{k}>")
    s = re.sub(r"[A-Za-z0-9._%+*-]+@[A-Za-z0-9.*-]+", "<email>", s); s = re.sub(r"\+?1?[ -]?\(?[0-9*]{3}\)?[ .-]?[0-9*]{3}[ .-]?[0-9]{4}", "<phone>", s)
    return re.sub(r"linkedin\.com/in/[A-Za-z0-9_-]+", "<linkedin>", re.sub(r"\b9[0-9]{4}\b", "<zip>", s))
def out(*a): OUT.write(" ".join(mask(x) for x in a) + "\n")
JS = """() => { const o = []; const walk = (r) => { for (const e of r.querySelectorAll('*')) { if (e.shadowRoot) walk(e.shadowRoot);
  if (/^(INPUT|SELECT|TEXTAREA|BUTTON|SDF-[A-Z-]+)$/.test(e.tagName) || e.getAttribute('role')) { const b = e.getBoundingClientRect(); if (!(b.width && b.height)) continue;
  if (!/^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(e.tagName) && !/^(SDF-(INPUT|BUTTON|SELECT|CHECKBOX|RADIO|DATE|FILE|TEXT))/.test(e.tagName) && !/^(button|checkbox|radio|combobox|textbox|option|listbox)$/.test(e.getAttribute('role')||'')) continue;
  const l = e.labels && e.labels.length ? e.labels[0].innerText : ''; o.push([e.tagName, e.type||e.getAttribute('role')||'', e.id||e.name||'', (l||e.getAttribute('aria-label')||e.getAttribute('label')||e.placeholder||e.innerText||'').trim().replace(/\\s+/g,' ').slice(0,110), (e.required||e.getAttribute('aria-required')) ? 'REQ' : '', /^(INPUT|TEXTAREA)$/.test(e.tagName) ? (e.type=='checkbox'||e.type=='radio' ? String(e.checked) : (e.value ? 'filled' : 'empty')) : ''].join(' | ')); } } }; walk(document); return o; }"""
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/opt/pw-browsers/chromium", args=["--no-sandbox"])
        ctx = await b.new_context(user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36", viewport={"width": 1280, "height": 1500})
        pg = await ctx.new_page(); await pg.goto(url, timeout=60000); await pg.wait_for_timeout(6000)
        async def show(n=2200, ctl=60):
            t = await pg.evaluate("() => document.body.innerText"); out("URL", pg.url[:160]); out(re.sub(r"\n\s*\n+", "\n", t)[:n]); out("--- controls")
            for x in (await pg.evaluate(JS))[:ctl]: out("  ", x)
        async def shot(tag="s"): await pg.screenshot(path=f"{D}/{name}_{tag}.png", full_page=True); out("shot", tag)
        out("== ready"); n = 0; t0 = time.time(); f = f"{D}/{name}.cmd"
        while time.time() - t0 < 2400 and not os.path.exists(f"{D}/{name}.quit"):
            if not os.path.exists(f): await asyncio.sleep(0.5); continue
            src = open(f).read(); os.remove(f); n += 1; ns = {}
            try:
                exec("async def _c(pg, ctx, P, show, shot, out, re, asyncio):\n" + textwrap.indent(src, "    "), ns); await asyncio.wait_for(ns["_c"](pg, ctx, P, show, shot, out, re, asyncio), 90)
            except BaseException as e: out("ERR", type(e).__name__, str(e)[:500])
            out("== done", n)
        await b.close(); out("== closed")
asyncio.run(main())
