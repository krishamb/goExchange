"""picktest.py  "question" ... -> the first CHOICE_RULES / TEXT_RULES entry of tools/apply.py that matches (offline)"""
import collections, datetime, json, os, re, sys, time
src = open("/home/user/goExchange/job-search/tools/apply.py").read()
class Any:
    def __getattr__(s, n): return s
    def __call__(s, *a, **k): return ""
    def __getitem__(s, k): return ""
    def __str__(s): return ""
    def __add__(s, o): return str(o)
    def __radd__(s, o): return str(o)
ns = {"re": re, "os": os, "json": json, "time": time, "datetime": datetime, "P": collections.defaultdict(str)}
for name in ("TEXT_RULES", "CHOICE_RULES"):
    m = re.search(rf"^{name}\s*=\s*\[", src, re.M); seg = src[m.start():]; seg = seg[:re.search(r"^\]", seg, re.M).end()]
    for _ in range(60):
        try: exec(seg, ns); break
        except NameError as e: ns[re.search(r"name '(\w+)'", str(e)).group(1)] = Any()
def pick(q, name):
    for r in ns.get(name, []):
        if isinstance(r[0], str) and re.search(r[0], q, re.I | re.S): return str(r[1])[:90]
for q in sys.argv[1:]: print("choice:", pick(q, "CHOICE_RULES"), "| text:", pick(q, "TEXT_RULES"), "|", q[:110])
