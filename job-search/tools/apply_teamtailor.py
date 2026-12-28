"""Teamtailor guest form (no account, no human check on the sites seen so far; first use: Eftsure, 2026-12-28).
usage: JOBS_DIR=<private folder> apply_teamtailor.py <item.json> [--submit]   (dry run by default: fills, takes a picture, sends nothing)
item: {"url","company","title","tag","resume":"exec|main","letter":"...","answers":{"<label substring>":"<answer>"}}. Unanswered required questions stop the run."""
import asyncio, json, os, sys
from playwright.async_api import async_playwright
F = os.environ.get("JOBS_DIR") or "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/f"; P = json.load(open(os.path.join(F, "profile.json"))); OUT = os.path.join(F, "out"); I = json.load(open(sys.argv[1]))
CV = os.path.join(F, "Ambarish_Krishnamurthy_Executive_Resume.pdf" if I.get("resume") == "exec" else "Ambarish_Krishnamurthy_Resume.pdf")
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(headless=True, executable_path="/opt/pw-browsers/chromium", args=["--no-sandbox"])
        pg = await (await b.new_context(viewport={"width": 1200, "height": 1700}, locale="en-US", timezone_id="America/Los_Angeles", user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36")).new_page()
        await pg.goto(I["url"], wait_until="domcontentloaded", timeout=45000); await pg.wait_for_timeout(3000)
        for t in ("Accept all cookies", "Accept all", "Accept", "Decline all"):
            x = pg.get_by_role("button", name=t)
            if await x.count() and await x.first.is_visible(): await x.first.click(timeout=2000); await pg.wait_for_timeout(800); break
        await pg.locator("a:has-text('Apply for this job'):visible, button:has-text('Apply for this job'):visible").first.click(); await pg.wait_for_timeout(4000)
        form = pg.locator("form").filter(has=pg.locator("input[name='candidate[first_name]']")).first
        first, last = P["name"].split(" ", 1); bad = []
        for n, v in {"first_name": first, "last_name": last, "email": P["email"], "phone": P["phone"]}.items():
            e = form.locator(f"input[name='candidate[{n}]']"); await e.fill(v); print(n, "filled", bool(await e.input_value()))
        for q in await form.locator("input[name*='answers_attributes'][type=text]:visible, textarea[name*='answers_attributes']:visible, input[name*='answers_attributes'][type=number]:visible").all():
            lab = await q.evaluate("e => (document.querySelector(`label[for='${e.id}']`) || e.closest('div') || e).innerText"); a = next((v for k, v in I.get("answers", {}).items() if k.lower() in lab.lower()), None)
            if a is None: bad.append(lab.strip()[:160]); continue
            await q.fill(a); print("Q:", lab.strip().replace("\n", " ")[:110], "->", a)
        for r in await form.locator("input[name*='answers_attributes'][type=radio], input[name*='answers_attributes'][type=checkbox], select[name*='answers_attributes']").all(): bad.append("choice question: " + (await r.evaluate("e => (e.closest('fieldset') || e.closest('div')).innerText"))[:160])
        await form.locator("input[type=file]").first.set_input_files(CV); await pg.wait_for_timeout(9000)
        if I.get("letter") and await form.locator("textarea[name*='cover_letter']").count(): await form.locator("textarea[name*='cover_letter']").first.fill(I["letter"])
        for n in ("consent_given", "consent_given_future_jobs"):
            c = form.locator(f"input[type=checkbox][name='candidate[{n}]']")
            if await c.count() and not await c.is_checked(): await c.check(force=True)
        print("resume shown", os.path.basename(CV)[:18] in await form.inner_text(), "| consent", await form.locator("input[type=checkbox][name='candidate[consent_given]']").is_checked(), "| unanswered", bad, "| captcha", [f.url[:70] for f in pg.frames if any(k in f.url for k in ("captcha", "turnstile"))])
        await form.screenshot(path=os.path.join(OUT, I["tag"] + "_filled.png"))
        if "--submit" in sys.argv and not bad:
            await form.locator("input[type=submit], button[type=submit]").last.click()
            for _ in range(30):
                await pg.wait_for_timeout(1000); body = await pg.locator("body").inner_text(); low = body.lower()
                hit = next((s for s in ("thanks for applying", "thank you for applying", "application received", "we have received your application", "we've received", "application has been", "thanks for your application", "thank you for your application", "thanks for your interest", "application was") if s in low), None)
                if hit: i = low.find(hit); print("SUBMITTED:", body[max(0, i - 60):i + 180].replace("\n", " / "), "| url", pg.url[:120]); break
            else: print("NO CONFIRMATION | url", pg.url[:150], "|", [t.strip()[:140] for t in await form.locator(".text-red-500, [class*=error], [role=alert]").all_inner_texts()][:6] if await form.count() else body[:400])
            await pg.screenshot(path=os.path.join(OUT, I["tag"] + "_after.png"))
        await b.close()
asyncio.run(main())
