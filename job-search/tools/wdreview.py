"""wdreview.py -> relay between the Workday bot (tools/apply_workday.py --submit) and the reviewer. Rebuilt 2026-12-28.

  wait <batch.log> [seconds]   block until the bot asks for something new: "WD REVIEW <tag>" (prints the masked form) or
                               "VERIFY REQUEST <tag>" (an email verification link is needed), or until the batch exits
  show <tag>                   print the masked review of one application
  ok <tag> / no <tag> <why>    answer the bot: submit, or leave it unsubmitted
  link <tag> <url>             hand the bot the account-verification link from the applicant's Gmail
Contact details are masked in everything printed. Nothing is submitted from here: the bot clicks Submit only after "ok"."""
import json, os, re, sys, time
SC = os.environ.get("SC") or "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUT = os.path.join(SC, "f", "out"); HANDLED = os.path.join(SC, "wd_handled.txt")

def _private():
    try: P = json.load(open(os.path.join(SC, "f", "profile.json")))
    except Exception: return []
    vals = [str(P.get(k) or "") for k in ("email", "email_alt", "phone", "linkedin", "github", "street", "zip")]
    digits = re.sub(r"\D", "", P.get("phone") or "")
    return [v for v in vals + ([digits, digits[-10:]] if digits else []) if len(v) > 4]
PRIV = _private()
def mask(t):
    t = str(t)
    for v in PRIV: t = re.sub(re.escape(v), "<private>", t, flags=re.I)
    t = re.sub(r"[\w.%+-]+@[\w.-]+\.\w+", "<email>", t)
    t = re.sub(r"\+?1?[ .-]?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}\b", "<phone>", t)
    t = re.sub(r"(linkedin\.com/in|github\.com)/[\w-]+", r"\1/<id>", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()
def handled(): return set(open(HANDLED).read().split()) if os.path.exists(HANDLED) else set()
def mark(x): open(HANDLED, "a").write(x + "\n")

def show(tag):
    p = os.path.join(OUT, f"{tag}_wd_review.json")
    if not os.path.exists(p): print("no review saved for", tag); return
    r = json.load(open(p))
    print(f"REVIEW {tag} | {r.get('company')} | {r.get('title')} | step {r.get('step')} | {round(time.time() - r.get('ts', 0))} s old")
    seen = set()
    def line(q, a):
        q, a = mask(q)[:200], mask(a)[:260]; k = (q, a)
        if k in seen or not (q or a): return
        seen.add(k); print(f"  Q: {q}  ->  {a}")
    ans = r.get("answers") or {}
    for q, a in (ans.items() if isinstance(ans, dict) else [(x.get("q") or x.get("label") or x.get("question") or "", x.get("a") if "a" in x else x.get("answer") if "answer" in x else x.get("value")) if isinstance(x, dict) else ("", x) for x in ans]): line(q, a)
    print("  -- review page --")
    for x in r.get("review") or []:
        if isinstance(x, dict): line(x.get("q") or x.get("label") or x.get("question") or "", x.get("a") or x.get("value") or x.get("answer") or "")
        elif isinstance(x, (list, tuple)): line(x[0] if x else "", " / ".join(str(i) for i in x[1:]))
        else: line("", x)

def main():
    cmd = sys.argv[1]
    if cmd == "show": return show(sys.argv[2])
    if cmd in ("ok", "no"):
        tag = sys.argv[2]; open(os.path.join(OUT, f"{tag}_wd_approve.txt"), "w").write("OK" if cmd == "ok" else "NO " + " ".join(sys.argv[3:])); mark("R:" + tag); print(cmd, tag); return
    if cmd == "link":
        open(os.path.join(OUT, f"{sys.argv[2]}_verify.txt"), "w").write(sys.argv[3].strip()); mark("V:" + sys.argv[2]); print("link handed over for", sys.argv[2]); return
    if cmd == "wait":
        log, end = sys.argv[2], time.time() + float(sys.argv[3] if len(sys.argv) > 3 else 540)
        while time.time() < end:
            t = open(log, errors="replace").read() if os.path.exists(log) else ""; done = handled()
            for m in re.finditer(r"^(WD REVIEW|VERIFY REQUEST) (\S+)", t, re.M):
                key = ("R:" if m.group(1) == "WD REVIEW" else "V:") + m.group(2)
                if key in done or re.search(r'"tag": "' + re.escape(m.group(2)) + r'".*"submitted"', t[m.end():]): continue
                print(m.group(1), m.group(2)); return show(m.group(2)) if m.group(1) == "WD REVIEW" else print("  the bot needs the account-verification link from Gmail")
            if re.search(r"^exit \d+", t, re.M): print("batch finished:", re.findall(r"^exit \d+", t, re.M)[-1]); return
            time.sleep(3)
        print("nothing new yet;", mask((open(log, errors="replace").read().strip().splitlines() or ["(empty log)"])[-1])[:220])
main()
