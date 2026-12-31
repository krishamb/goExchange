"""cc_fromboards.py [write] -> employers on ADP and BambooHR that job boards showed (Teal, JobTarget, dejobs, Kariaa ... raw files in the scratchpad)
but that are missing from cc_adp.json / cc_bamboohr.json; "write" adds them as tier "core" (their postings were tech enough to be opened). Prints the new keys.
Added 2026-12-29: a CIO posting at an ADP employer came in through Teal only."""
import glob, json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); H = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"
A = json.load(open(os.path.join(HERE, "cc_adp.json"))); B = json.load(open(os.path.join(HERE, "cc_bamboohr.json")))
have = {k.split("|")[0].lower() for k in A}; low = {k.lower() for k in B}; na, nb = {}, {}
for f in glob.glob(H + "*_raw.json"):
    if re.search(r"/(a[01]|h[01]|win_|x1228|jv_|cc_|fw_)", f): continue
    try: T = json.load(open(f))
    except Exception: continue
    for x in T if isinstance(T, list) else []:
        if not isinstance(x, dict): continue
        for u in (x.get("url") or "", x.get("apply_url") or ""):
            m = re.search(r"workforcenow\.adp\.com/.*?[?&]cid=([0-9a-fA-F-]{36})", u)
            if m and m.group(1).lower() not in have:
                c = re.search(r"ccId=([\w-]+)", u); na[m.group(1).lower() + "|" + (c.group(1) if c else "19000101_000001")] = {"name": (x.get("company") or "ADP client").strip()[:60], "tier": "core"}
            m = re.match(r"https?://([\w-]+)\.bamboohr\.com/", u)
            if m and m.group(1).lower() not in low and m.group(1).lower() not in ("www", "app", "resources"): nb[m.group(1).lower()] = {"name": (x.get("company") or m.group(1)).strip()[:60], "tier": "core"}
print("ADP", len(na), "| BambooHR", len(nb))
if "write" in sys.argv:
    for p, D, N in (("cc_adp.json", A, na), ("cc_bamboohr.json", B, nb)):
        q = os.path.join(HERE, p); old = open(q).read(); lines = old.strip().endswith("}\n}") or '":{"name"' in old[:400] or '": {"name":' in old[:400]; D.update(N)
        t = "{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(v, separators=(',', ':'))}" for k, v in D.items()) + "\n}" if lines and p != "cc_adp.json" else json.dumps(D, indent=0)
        open(q + ".tmp", "w").write(t + ("\n" if old.endswith("\n") else "")); os.replace(q + ".tmp", q)
    json.dump({"adp": list(na), "bamboohr": list(nb)}, open(H + "cc_fromboards.json", "w"))
