#!/usr/bin/env python3
"""slugnames.py [--dry]: links applications that were logged under an Ashby board name ("acmehq") to the company's real name ("Acme"), so the two-per-company limit holds
under both names. Ashby's posting list does not name the company; the title of its public board page does. One request a second, only names not looked up before, stops at the first
refusal. Private results: slug_names.json (names read) and alias_private.json (links that gates.py uses), both in the private folder. A real name that already has its own entry in the
applications log is only printed: whether both are the same company is decided by hand (add "<real name key>": "<log key>" to alias_private.json). Runs on Mondays in run_daily.sh."""
import html, json, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import gates as g, never_hosts
F = os.environ.get("JOBS_DIR") or g.PRIVATE_DIR; OUT = os.path.join(F, "slug_names.json"); AL = os.path.join(F, "alias_private.json"); DRY = "--dry" in sys.argv
never_hosts.stop("jobs.ashbyhq.com")
def load(p): return json.load(open(p)) if os.path.exists(p) else {}
def save(p, d):
    json.dump(d, open(p + ".tmp", "w"), indent=0); os.replace(p + ".tmp", p); os.chmod(p, 0o600)
N, A = load(OUT), load(AL); L = json.load(open(os.path.join(g.JS, "applied_gmail.json")))["companies"]; b = json.load(open(os.path.join(HERE, "boards.json")))
ash = {x.lower(): x for x in b["ashby"]}; B = json.load(open(os.path.join(HERE, "blocks.json")))
slug = {v["name"]: k for k, v in L.items() if v.get("count") and re.fullmatch(r"[a-z0-9][a-z0-9._\-%]*", v.get("name") or "")}
todo = [s for s in slug if s not in N and s.lower() in ash]
if float((B.get("jobs.ashbyhq.com") or {}).get("until") or 0) > time.time(): todo = []; print("jobs.ashbyhq.com is paused: nothing looked up")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
for i, s in enumerate(todo):
    t, _, c = subprocess.run(["curl", "-s", "-m", "25", "-A", UA, "-w", "\n%{http_code}", "https://jobs.ashbyhq.com/" + ash[s.lower()]], capture_output=True, text=True, errors="replace").stdout.rpartition("\n")
    if c in ("401", "403", "406", "429", "503"): print("STOP", c, s, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t))[:200]); break
    m = re.search(r"<title>(.*?)</title>", t, re.S); o = re.search(r'"organization":\{[^{}]*?"name":"((?:[^"\\]|\\.)*)"', t)
    N[s] = {"title": html.unescape(m.group(1)).strip()[:120] if m else "", "org": json.loads('"' + o.group(1) + '"') if o else "", "code": c}; time.sleep(1.0)
if todo and not DRY: save(OUT, N)
new = {}; ask = []
for s, k in slug.items():
    v = N.get(s) or {}; o = v.get("org") or re.sub(r"\s*Jobs$", "", v.get("title") or "").strip()
    if v.get("code") != "200" or not o or any(e.get("name") == s for f in (g.key, g.norm) for e in g.LEDGER.get(f(o), [])): continue   # the real name already leads to this entry
    other = sorted(x for x, e in L.items() if e.get("count") and x != k and (x in (g.key(o), g.norm(o)) or g.key(e.get("name") or "") == g.key(o)))
    if other: ask.append((s, o, k, [(x, L[x]["count"], [str(r)[:40] for r in L[x].get("roles", [])][:2]) for x in other]))
    else: new[g.norm(o)] = k
if new and not DRY: A.update(new); save(AL, A)
print(f"slugnames: {len(slug)} board names in the log | looked up now {len(todo)} | new links {len(new)}{' (dry run)' if DRY else ''} | to decide by hand {len(ask)}")
for a in ask: print("  same company?", *a)
if DRY and new: print("  new:", new)
