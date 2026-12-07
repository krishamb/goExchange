"""batchcheck.py <batch.json> -> flag jobs in a bot batch that were already handled under the same job id (added 2026-12-07).

Employers retitle postings without changing the job id (Engine 8223985003 'Sr. AI Platform Engineer' -> 'Senior Software
Engineer, AI Platform'; Veeam 5007283101 'Tech Lead - Connector Framework' -> 'Senior Engineer, Connector Framework'), so a
same-role check on titles misses them. For every item this prints:
  SUBMITTED  a submitted bot report exists for the tag (or for the same board job id under another tag)
  EARLIER    the tag / job id is in an earlier batch file (title then -> title now)
Exit status 1 when anything is flagged; remove those items before launching. No personal data is read or printed."""
import glob, json, os, re, sys
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"; OUT = os.path.join(SC, "f", "out")
batch = os.path.abspath(sys.argv[1]); items = json.load(open(batch))
def jid(tag): m = re.search(r"_(\d{6,})$", tag or ""); return m.group(1) if m else None
earlier = {}
for f in glob.glob(os.path.join(SC, "gh_batch_*.json")):
    if os.path.abspath(f) == batch: continue
    try:
        for j in json.load(open(f)): earlier.setdefault(jid(j.get("tag")) or j.get("tag"), []).append((os.path.basename(f), j.get("tag"), j.get("title")))
    except Exception: pass
submitted = {}
for f in glob.glob(os.path.join(OUT, "*_report.json")):
    try: r = json.load(open(f))
    except Exception: continue
    if r.get("submitted") and not str(r.get("result") or "").startswith("ALREADY"): submitted[jid(r.get("tag")) or r.get("tag")] = r.get("tag")
bad = 0
for it in items:
    k = jid(it.get("tag")) or it.get("tag")
    if k in submitted: print("SUBMITTED", it.get("tag"), "|", it.get("company"), "|", it.get("title"), "| as", submitted[k]); bad += 1
    for f, t, title in earlier.get(k, []):
        if title != it.get("title") or t != it.get("tag"): print("EARLIER  ", it.get("tag"), "|", it.get("company"), "|", repr(title), "->", repr(it.get("title")), "|", f); bad += 1
print(f"{len(items)} items, {bad} flagged")
sys.exit(1 if bad else 0)
