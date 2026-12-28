"""nyfin_scan.py: offline scan of this week's saved Teal postings for NY / NJ (or remote) finance and crypto leadership titles that were never listed or reviewed"""
import glob, json, re, sys, time
sys.path.insert(0, "/home/user/goExchange/job-search/pipeline"); import rows as R, gates as g
H = "/tmp/claude-0/s/909031606041/scratchpad/harvest/"; out = json.load(open("/home/user/goExchange/job-search/pipeline/reviewed_out.json"))
rows = R.load(); rk = {(g.key(x["company"]), g.norm(x["title"])) for x in rows if (R.posted(x)[0] or "") >= "2026-12-14"}; ok = {(g.key(v["company"]), g.norm(v["title"])) for v in out.values()}
FIN = re.compile(r"bank|capital|financ|credit|\bfund|invest|asset|securit(y|ies) (firm|inc)|wealth|trading|exchange|nasdaq|\bcme\b|\bice\b|insur|assurance|payment|\bpay\b|fintech|crypto|blockchain|digital asset|stablecoin|broker|clearing|depository|visa|mastercard|goldman|citi|barclays|ubs|hsbc|jefferies|nomura|mizuho|mufg|santander|deutsche|bnp|socgen|societe|rbc|blackrock|blackstone|kkr|apollo|carlyle|two sigma|jane street|citadel|point72|millennium|d\. ?e\. ?shaw|aqr|bridgewater|tower research|hudson river|virtu|moody|s&p|fitch|msci|factset|morningstar|broadridge|fidelity|vanguard|schwab|state street|northern trust|pimco|neuberger|guggenheim|lazard|evercore|moelis|rothschild|tiaa|prudential|metlife|new york life|guardian|aig|chubb|marsh|aon|willis|equitable|voya|synchrony|ally|sofi|affirm|klarna|stripe|plaid|marqeta|galaxy|fireblocks|paxos|gemini|consensys|chainalysis|bitgo|kraken|okx|binance|bullish", re.I)
LEAD = re.compile(r"\b(chief|cto|cio|cdo|caio|cpo|head|director|managing director|executive director|\bmd\b|\bed\b|svp|evp|vice president|\bvp\b|principal|partner|lead)\b", re.I)
TECH = re.compile(r"engineer|technolog|software|platform|data\b|\bai\b|artificial|machine learning|product|architect|digital|crypto|blockchain|token|web3|infrastructure|develop|application|cloud|quant dev|trading systems|electronic trading|market data|payments|systems", re.I)
PLACE = re.compile(r"new york|, NY\b|new jersey|, NJ\b|jersey city|remote|san francisco|, CA\b", re.I); BADT = re.compile(r"sales|marketing|recruit|legal|counsel|audit|accountant|\btax\b|relationship|advisor|adviser|human resources|talent|communications|investor relations|real estate|facilities|nurse|clinical|underwrit|compliance officer|branch|client service|customer success|account (executive|manager)", re.I)
seen = set(); n = 0
for f in sorted(glob.glob(H + "tl_a1228*_fix.json")):
    for x in json.load(open(f)):
        k = (g.key(x["company"]), g.norm(x["title"])); L = " ".join(x.get("locs") or [])
        if k in seen or k in rk or k in ok or (x.get("ts") or 0) < 1797811200: continue
        if not (LEAD.search(x["title"]) and TECH.search(x["title"]) and PLACE.search(L) and FIN.search(x["company"])) or BADT.search(x["title"]): continue
        seen.add(k); n += 1; print(R.rank(x["title"]), "|", x["company"][:30], "|", x["title"][:80], "|", L[:38], "|", "R" if x.get("remote") else "", "|", (x.get("pay") or "")[:22], "|", time.strftime("%m-%d", time.gmtime(x["ts"])), "|", x.get("ats"))
print(n)
