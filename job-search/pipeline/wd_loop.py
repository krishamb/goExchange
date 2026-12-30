"""wd_loop.py <tag> [minutes=110] [employers per turn=8]  -> Workday: a few employers' job maps (wdjobs.py), then the finds one by one (wdsettle.py), again and again (added 2026-12-30).

One request every WDJ_GAP (75) seconds for all of it. Workday's refusal is not a plain rate limit: it is a Cloudflare challenge ("cf-mitigated: challenge", status 429) for automated requests from
this address, so there is nothing to outwait quickly and never a way around it: one hour's pause after each refusal, end after three turns in a row without an answer. Stop it before a Workday application is sent, start it again with the same tag afterwards: nothing is read twice.
Roles that pass every rule are printed as "NEW |" lines. Start it as a tracked command."""
import json, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); BLK = os.path.join(HERE, "blocks.json"); HOST = "myworkdayjobs.com"
tag = sys.argv[1]; END = time.time() + 60 * float(sys.argv[2] if len(sys.argv) > 2 else 110); N = sys.argv[3] if len(sys.argv) > 3 else "8"; gap = float(os.environ.get("WDJ_GAP") or 75); k = 0
hm = lambda t=None: time.strftime("%H:%M:%SZ", time.gmtime(t)); until = lambda: float((json.load(open(BLK)).get(HOST) or {}).get("until") or 0)
def run(cmd):
    try: r = subprocess.run([sys.executable] + cmd, cwd=HERE, env={**os.environ, "GATES_NO_CAP": "1", "WDJ_GAP": f"{gap:g}"}, capture_output=True, text=True, timeout=max(30, END - time.time() - 20)); return r.stdout + (r.stderr[-400:] if r.returncode else "")
    except subprocess.TimeoutExpired as e: return ((e.stdout or b"").decode("utf8", "replace") if isinstance(e.stdout, bytes) else e.stdout or "") + "\n(time over)"
while END - time.time() > 180:
    if until() > END - 180: print(f"next try only at {hm(until())}: after this command's end"); break
    while time.time() < until() + 5: time.sleep(5)
    t0 = time.time(); o = run(["wdjobs.py", tag, N]); hits = [l for l in o.splitlines() if l.startswith("  + ")]; fin = [l for l in o.splitlines() if re.match(r"wdjobs \S+: .*\|", l)]
    print(f"{hm(t0)} maps: {fin[-1][:260] if fin else o[-200:]!r}", flush=True); [print("   ", l[4:240], flush=True) for l in hits]
    if until() > time.time():
        m = re.search(r"'employers': (\d+), 'no map': (\d+)", o); got = int(m[1]) + int(m[2]) if m else 0; d = json.load(open(BLK)); v = d[HOST]; ra = str((v.get("said") or {}).get("retry-after") or "")
        k = 0 if got else k + 1; v["until"] = time.time() + max(3600, int(ra) if ra.isdigit() else 0); v["note"] = f"wd_loop.py: {got} employers this turn"; json.dump(d, open(BLK + ".tmp", "w"), indent=1); os.replace(BLK + ".tmp", BLK)
        print(f"    refused {hm()} after {got} employers, next try {hm(until())} |", " ".join(l.strip()[:420] for l in o.splitlines() if "it says" in l), flush=True)
        if k >= 3: print("    three turns in a row without an answer: stopped", flush=True); break
        continue
    time.sleep(gap); o = run(["wdsettle.py", tag, "8"]); print(f"{hm()} finds:", " / ".join(l.strip()[:300] for l in o.splitlines() if l.startswith("wdsettle")), flush=True)
    [print("   ", l.strip()[:330], flush=True) for l in o.splitlines() if re.match(r"  (\d{4}-|no day|\?)|\s+NEW \|", l)]
    if "wdsettle" not in o or "Traceback" in o: print("    SETTLE FAILED:", o[-400:].replace("\n", " "), flush=True)
    time.sleep(gap)
print(f"wd_loop {tag}: ended {hm()}")
