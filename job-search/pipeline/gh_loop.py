"""gh_loop.py <tag prefix> [minutes=100] [boards per round=150]  -> US Greenhouse boards, round after round (added 2026-12-30; replaces one round per hour).

Greenhouse's public board service gives readers without an employer key one shared allowance ("Rate limit exceeded"); it is used up by others too. 22 rounds measured from Dec 28 to 30: a round got 0 to 132 boards
and the wait before it made no difference (3 boards after five hours, 132 after one hour). So: one request every GH_GAP seconds (6; the first loop used 12), stop at the first refusal, wait 5 minutes, then 10, 20, 40, 60 as long as a round
gets fewer than 5 boards; back to 5 minutes once a round got 5 or more. Never with an employer key, never through the board pages, embeds or site maps instead.
GH_POOL=<json list of [board, name]>: read boards outside boards.json instead, each at most once a week (a directory's leads whose titles did not fit weeks ago); GH_POOL_DAYS=<days> reads them more often, the longest unread first.
Before every round the boards are ranked (private gh_when.py + gh_rank.py: chance of a fit x hours since the last read; companies at the application limit are left out).
A Greenhouse application goes first: don't start this while the bot is sending one that was refused by the same limit."""
import json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); SC = "/tmp/claude-0/s/909031606041/scratchpad"; OUTD = SC + "/harvest"; BLK = os.path.join(HERE, "blocks.json"); HOST = "boards-api.greenhouse.io"
pre = sys.argv[1]; END = time.time() + 60 * float(sys.argv[2] if len(sys.argv) > 2 else 100); N = sys.argv[3] if len(sys.argv) > 3 else "150"; STEPS = (5, 10, 20, 40, 60); k = 0; POOL = os.environ.get("GH_POOL") or ""; total = [0, 0]
hm = lambda t=None: time.strftime("%H:%M:%SZ", time.gmtime(t))
until = lambda: float((json.load(open(BLK)).get(HOST) or {}).get("until") or 0)
def set_until(t, note):
    b = json.load(open(BLK)); v = b.get(HOST) or {}; v.update(until=t, note=note); b[HOST] = v; json.dump(b, open(BLK + ".tmp", "w"), indent=1); os.replace(BLK + ".tmp", BLK)
def sh(cmd, env=None, t=300):
    try: r = subprocess.run(cmd, cwd=HERE, env={**os.environ, "GATES_NO_CAP": "1", **(env or {})}, capture_output=True, text=True, timeout=t); return r.stdout + r.stderr
    except subprocess.TimeoutExpired as e: return ((e.stdout or b"").decode() if isinstance(e.stdout, bytes) else e.stdout or "") + "\n(time over)"
FL = {"HARVEST_ALL": "1", "HARVEST_UNLEVELED": "1", "HARVEST_UNLEV_BAY": "180000"}
for c in "abcdefghijklmnopqrstuvwxyz":
    if until() > END - 60: print(f"next try only at {hm(until())}: after this command's end"); break
    while time.time() < until() + 5: time.sleep(5)
    if time.time() > END - 90: break
    sh([sys.executable, SC + "/tools/gh_when.py"]); tag = pre + c; t0 = time.time(); bf = {}
    if POOL:
        at = json.load(open(OUTD + "/gh_read_at.json")); P = sorted((x[0] for x in json.load(open(POOL)) if t0 - at.get(x[0].lower(), 0) > float(os.environ.get("GH_POOL_DAYS") or 6.5) * 86400), key=lambda b: at.get(b.lower(), 0))[:int(N)]; L = ",".join(P); r = f"pool {os.path.basename(POOL)}: {len(P)} boards for this round"
        if not P: print("pool finished"); break
        json.dump({"greenhouse": P}, open(OUTD + "/gh_pool_boards.json", "w")); bf = {"HARVEST_BOARDS": OUTD + "/gh_pool_boards.json"}
    else: r = sh([sys.executable, SC + "/tools/gh_rank.py", N]); L = open(SC + "/gh_first.txt").read().strip()
    if c == "a": print(r.splitlines()[0][:220], flush=True)
    o = sh([sys.executable, "harvest.py", tag, "7", "greenhouse"], {**FL, **bf, "HARVEST_ONLY": L, "HARVEST_GH_WORKERS": "1", "HARVEST_GH_DELAY": os.environ.get("GH_GAP") or "6"}, max(60, END - time.time() - 30)); open(f"{OUTD}/{tag}.log", "w").write(o)
    try: n = len(json.load(open(f"{OUTD}/only_{tag}_read.json")))
    except Exception: n = 0
    raw = f"{OUTD}/only_{tag}_raw.json"; refused = until() > time.time(); posts = len(json.load(open(raw))) if os.path.exists(raw) else 0; total[0] += n; total[1] += posts
    if "(time over)" in o and posts: o = sh([sys.executable, "harvest.py", tag, "7", "all"], {**FL, "HARVEST_FROM": raw})
    if refused: k = 0 if n >= 5 else min(k + 1, len(STEPS) - 1); set_until(time.time() + 60 * STEPS[k], f"gh_loop.py: {n} boards this round, next try after {STEPS[k]} min")
    print(f"{hm(t0)} {tag}: {n} boards in {time.time() - t0:.0f} s, {posts} postings" + (f", refused {hm()}, next try {hm(until())}" if refused else ""), flush=True)
    if posts and os.path.exists(f"{OUTD}/{tag}.json"):
        for l in (sh([sys.executable, "newkept.py", f"{OUTD}/{tag}.json"]) + (sh([sys.executable, "softnew.py", f"{OUTD}/{tag}_soft.json"]) if os.path.exists(f"{OUTD}/{tag}_soft.json") else "")).splitlines():
            if "NEW |" in l or (l.startswith("soft ") and not l.startswith("soft titles")): print("   ", l[:260], flush=True)
    elif posts: print("    SCREEN FAILED:", o[-300:].replace("\n", " "), flush=True)
print(f"gh_loop {pre}: {total[0]} boards, {total[1]} postings, ended {hm()}")
