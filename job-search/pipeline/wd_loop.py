"""wd_loop.py <tag> [minutes=110] [employers per turn=8]  -> Workday: a few employers' job maps (wdjobs.py), then the finds one by one (wdsettle.py), again and again (added 2026-12-30).

One request every WDJ_GAP (75) seconds for all of it. A refusal pauses myworkdayjobs.com for an hour (the applications' bot needs the same allowance); if a turn got fewer than 8 answers before a refusal,
the pace is halved for the next one, and after three such turns in a row the loop ends. Stop it before a Workday application is sent, start it again with the same tag afterwards: nothing is read twice.
Roles that pass every rule are printed as "NEW |" lines. Start it as a tracked command."""
import json, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); BLK = os.path.join(HERE, "blocks.json"); HOST = "myworkdayjobs.com"
tag = sys.argv[1]; END = time.time() + 60 * float(sys.argv[2] if len(sys.argv) > 2 else 110); N = sys.argv[3] if len(sys.argv) > 3 else "8"; gap = float(os.environ.get("WDJ_GAP") or 75); poor = 0
hm = lambda t=None: time.strftime("%H:%M:%SZ", time.gmtime(t)); until = lambda: float((json.load(open(BLK)).get(HOST) or {}).get("until") or 0)
def run(cmd):
    try: r = subprocess.run([sys.executable] + cmd, cwd=HERE, env={**os.environ, "GATES_NO_CAP": "1", "WDJ_GAP": f"{gap:g}"}, capture_output=True, text=True, timeout=max(30, END - time.time() - 20)); return r.stdout + (r.stderr[-400:] if r.returncode else "")
    except subprocess.TimeoutExpired as e: return ((e.stdout or b"").decode("utf8", "replace") if isinstance(e.stdout, bytes) else e.stdout or "") + "\n(time over)"
while END - time.time() > 180:
    if until() > END - 180: print(f"next try only at {hm(until())}: after this command's end"); break
    while time.time() < until() + 60: time.sleep(10)
    t0 = time.time(); o = run(["wdjobs.py", tag, N]); hits = [l for l in o.splitlines() if l.startswith("  + ")]; fin = [l for l in o.splitlines() if re.match(r"wdjobs \S+: .*\|", l)]
    print(f"{hm(t0)} maps: {fin[-1][:260] if fin else o[-200:]!r}", flush=True); [print("   ", l[4:240], flush=True) for l in hits]
    if until() > time.time():
        poor = poor + 1 if time.time() - t0 < 8 * gap else 0; gap = min(300, gap * 2) if poor else gap; print(f"    refused {hm()}, next try {hm(until() + 60)}, then {gap:g} s apart", flush=True)
        if poor >= 3: print("    three poor turns in a row: stopped"); break
        continue
    time.sleep(gap); o = run(["wdsettle.py", tag, "8"]); print(f"{hm()} finds:", " / ".join(l.strip()[:300] for l in o.splitlines() if l.startswith("wdsettle")), flush=True)
    [print("   ", l.strip()[:330], flush=True) for l in o.splitlines() if re.match(r"  (\d{4}-|no day|\?)|\s+NEW \|", l)]
    if "wdsettle" not in o or "Traceback" in o: print("    SETTLE FAILED:", o[-400:].replace("\n", " "), flush=True)
    time.sleep(gap)
print(f"wd_loop {tag}: ended {hm()}")
