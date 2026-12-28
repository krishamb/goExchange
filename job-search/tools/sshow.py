"""sshow.py <raw or kept json> "<regex on company | title>" [chars=2600]: posting text of career-site rows, work-mode sentences and pay first"""
import json, re, sys, time
D = json.load(open(sys.argv[1])); R = re.compile(sys.argv[2], re.I); N = int(sys.argv[3]) if len(sys.argv) > 3 else 2600
for x in D:
    if not R.search(x["company"] + " | " + x["title"]): continue
    t = re.sub(r"\s+", " ", x["jd"]); i = max(0, min((m.start() for m in re.finditer(r"(?i)(responsibilit|what you.ll do|the role|job description|position summary|about the role|you will)", t)), default=0) - 100)
    print("==", x["company"], "|", x["title"], "|", "; ".join(x["locs"])[:120], "|", time.strftime("%Y-%m-%d", time.gmtime(x["ts"])), "|", x["pay"], "|", x["ats"], "|", x["url"]); print("   apply:", x["apply_url"][:200])
    print("   PAY:", [s.strip() for s in re.findall(r"(?i).{0,60}\$ ?\d{2,3}[,.]\d{3}.{0,80}", t)[:3]]); print("   MODE:", [s.strip() for s in re.findall(r"(?i).{0,90}(?:\bremote\b|hybrid|days (?:a|per|each) week|in[- ]office|in the office|on-?site|telework|work from home).{0,110}", t)[:5]])
    print("   ", t[i:i + N]); print()
