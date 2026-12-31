"""oijob.py <chars> <link> … -> read picked postings in full through the open job indexes (pipeline/openidx.py), without touching the employer's site (added 2026-12-31).
Works for a Workday / SmartRecruiters / ADP … link found by the indexes (Destava knows a posting by its link; Rezifi's check_job_link too), and for remoshift.com, sixfigurework.com, newopenjob.com and himalayas.app pages.
Only for postings already picked out of the results, not for reading lists. "rb:<id>" / "rz:<id>" (field seen_at of a find) ask Resume Booster / Rezifi."""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "pipeline")); N = int(sys.argv[1]); LINKS = sys.argv[2:]
sys.argv = ["openidx.py", "one", "7"]; import openidx as O
CL = {}
def cl(s): CL[s] = CL.get(s) or O.Client(O.URL[s]); return CL[s]
def ask(s, tool, **a):
    r = cl(s).call("tools/call", {"name": tool, "arguments": a}); x = r.get("structuredContent")
    return x if x is not None else {"text": " ".join(c.get("text", "") for c in r.get("content") or [])}
def flat(d, skip=("logoUrl", "url", "applyUrl", "apply_url", "search_url")):
    out = []
    def go(v, k=""):
        if isinstance(v, dict): [go(w, f"{k}.{q}" if k else q) for q, w in v.items()]
        elif isinstance(v, list): [go(w, k) for w in v] if v and isinstance(v[0], (dict, list)) else out.append(f"{k}: {'; '.join(map(str, v))}") if v else None
        elif v not in (None, "", False) and k.split(".")[-1] not in skip: out.append(f"{k}: {O.txt(str(v))}")
    go(d); return out
for u in LINKS:
    try:
        if u.startswith("rb:"): d = ask("rb", "get_job", id=u[3:])
        elif u.startswith("rz:"): d = ask("rz", "get_job", id=u[3:])
        elif "remoshift.com" in u: d = ask("rs", "get_job", id=u.rstrip("/").rsplit("-", 1)[-1])
        elif "sixfigurework.com" in u: d = ask("sf", "get_job", id=u)
        elif "newopenjob.com" in u: d = ask("oj", "get_job", url=u)
        elif "himalayas.app" in u: m = re.search(r"companies/([^/]+)/jobs/([^/?]+)", u); d = ask("hm", "get_job_details", company_slug=m[1], job_slug=m[2])
        else:
            d = ask("ds", "get_job", url=u)
            if len(json.dumps(d)) < 900:
                e = ask("rz", "check_job_link", link=u); i = re.search(r'"id": "([a-z0-9]{8,10})"', json.dumps(e)); d = ask("rz", "get_job", id=i[1]) if i else {"destava": d, "rezifi": e}
    except O.Stop as e: print("==", u, "| stopped:", e); continue
    L = flat(d); L.sort(key=len); print("==", u); print("\n".join(l[:N] for l in L)); print()
