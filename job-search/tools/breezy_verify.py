"""breezy_verify.py <verify url> <code> [--submit]: open a Breezy 'verify your application' page, show its (masked) text and
fields; with --submit, type the e-mailed code into the code field and press the verify button. Never solves a human check."""
import sys, re, time, os
from playwright.sync_api import sync_playwright
url, code = sys.argv[1], sys.argv[2]; submit = "--submit" in sys.argv
OUT = os.path.join(os.environ.get("JOBS_DIR", "."), "out"); os.makedirs(OUT, exist_ok=True)
def mask(s):
    s = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+", "<email>", s)
    s = re.sub(r"\+?1? ?\(?[0-9]{3}\)?[ .-]?[0-9]{3}[ .-]?[0-9]{4}", "<phone>", s)
    s = re.sub(r"\b9[0-9]{4}\b", "<zip>", s)
    return s
with sync_playwright() as p:
    b = p.chromium.launch(**({"executable_path": "/opt/pw-browsers/chromium"} if os.path.exists("/opt/pw-browsers/chromium") else {})); pg = b.new_page()
    r = pg.goto(url, wait_until="domcontentloaded", timeout=45000); time.sleep(4)
    print("HTTP", r.status if r else None, "|", pg.url[:120])
    txt = pg.inner_text("body")
    print("TEXT:", mask(re.sub(r"\s+", " ", txt))[:900])
    cap = pg.locator("iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='turnstile'], .g-recaptcha, .cf-turnstile").count()
    print("human-check widgets:", cap)
    ins = pg.locator("input:visible")
    for i in range(ins.count()):
        e = ins.nth(i)
        print("  input", i, e.get_attribute("type"), e.get_attribute("name"), e.get_attribute("maxlength"), e.get_attribute("placeholder"))
    btns = pg.locator("button:visible, input[type=submit]:visible, a.button:visible")
    for i in range(btns.count()):
        print("  button", i, mask((btns.nth(i).inner_text() or btns.nth(i).get_attribute("value") or "")[:60]))
    pg.screenshot(path=os.path.join(OUT, "breezy_verify_before.png"))
    if submit and cap == 0:
        f = None
        for i in range(ins.count()):
            e = ins.nth(i)
            if (e.get_attribute("type") or "text") in ("text", "tel", "number", "") :
                f = e; break
        if f is None: print("no code field"); sys.exit(2)
        f.fill(code); time.sleep(1)
        bt = pg.locator("button:visible:has-text('Verify'), button:visible:has-text('Submit'), input[type=submit]:visible").first
        if bt.count() == 0: print("no verify button"); sys.exit(3)
        bt.click(); time.sleep(6)
        print("AFTER:", pg.url[:120]); print("AFTER TEXT:", mask(re.sub(r"\s+", " ", pg.inner_text("body")))[:700])
        pg.screenshot(path=os.path.join(OUT, "breezy_verify_after.png"))
    b.close()
