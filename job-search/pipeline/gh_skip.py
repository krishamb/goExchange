"""gh_skip.py: Greenhouse boards whose company the rules refuse whatever the role is: already at the per-company limit
(applications in the Gmail ledger plus live rows), never-apply, or interviewing (added 2026-12-28).

Greenhouse answers only a few hundred board reads a day, so harvest.py leaves these boards out of its rotation.
skip_boards(boards) -> {board: reason}. Company names per board come from rows.json (posting links) plus the board token itself."""
import collections, json, os, re
import gates as g, rows as R

def skip_boards(boards):
    rows = R.load(); names = collections.defaultdict(set); live = collections.Counter()
    for x in rows:
        for u in (x.get("url"), x.get("apply_url")):
            m = re.search(r"greenhouse\.io/(?:embed/job_(?:app|board)[^#]*?[?&]for=)?([A-Za-z0-9_-]+)", u or "")
            if m and m.group(1).lower() not in ("embed", "v1"): names[m.group(1).lower()].add(x.get("company") or "")
        if not x.get("dropped") and not R.applied(x) and g.still_listed(x): live[g.key(x.get("company") or "")] += 1
    out = {}
    for b in boards:
        for n in [b] + sorted(n for n in names.get(b.lower(), ()) if n):
            k1, k2 = g.norm(n), g.key(n)
            if k1 in g.NO_LIMIT or k2 in g.NO_LIMIT: break
            if g.NEVER.search(n) or g.EXTRA_NEVER.search(n): out[b] = "never-apply"; break
            if k1 in g.INTERVIEWING or k2 in g.INTERVIEWING: out[b] = "interviewing"; break
            p = g.prior(n); na = max(len(set(p["roles"])), int(p["count"] or 0))
            if na + live[k2] >= g.LIMIT_PER_COMPANY: out[b] = f"limit ({na} applied + {live[k2]} listed)"; break
    return out

if __name__ == "__main__":
    B = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "boards.json")))["greenhouse"]
    s = skip_boards(B); c = collections.Counter(v.split(" (")[0] for v in s.values()); print(len(B), "boards,", len(s), "left out:", dict(c))
    ex = collections.defaultdict(list); [ex[v.split(" (")[0]].append(k) for k, v in s.items()]
    for k, v in ex.items(): print(k, v[:25])
