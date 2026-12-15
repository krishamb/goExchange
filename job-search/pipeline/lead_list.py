"""lead_list.py [days=14] -> LEADERSHIP_LIST_<stamp>.html: the Apply Myself roles the applicant asked to see together
(2026-12-13 ~7:40 PM PT: "Apply myself list where there is list of CTO, Head of Eng, Head of AI, VP of engineering, VP of AI,
Director, Senior Director of AI, Senior Director, Crypto, blockchain, AI lead, Tech lead positions").

Rows: route apply_myself (no bot can submit) or bot_hold (waiting for a bot; the applicant may apply first), not dropped,
not in the Gmail ledger, employer posting date within <days> days. Sections: executive (CTO / Chief / VP / SVP / Head of),
directors (Senior Director / Director / Managing Director), crypto / blockchain / web3, and AI lead / tech lead / lead
roles. Contact-free (public posting facts only). Output in the scratchpad."""
import os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import rows as R, gates as g
days = float(sys.argv[1]) if len(sys.argv) > 1 else 14
cut = time.strftime("%Y-%m-%d", time.gmtime(time.time() - days * 86400))
EXEC = re.compile(r"(?i)\b(cto|chief|svp|evp|vp|vice president|head of|head,)\b|chief technology|chief product")
DIR = re.compile(r"(?i)\b(senior director|sr\.? director|director|managing director)\b")
CRYPTO_T = re.compile(r"(?i)crypto|blockchain|web3|defi|smart[- ]contract|on-?chain|stablecoin|protocol engineer|wallet|digital assets?|tokeni[sz]")
CRYPTO_X = re.compile(r"(?i)^(alchemy|bridge)$")   # exact names only (Alchemy Health, Bridge... are not crypto)
CRYPTO_C = re.compile(r"(?i)^(kraken|payward|okx|hashgraph|hedera|chainalysis|circle|paxos|gemini|consensys|metamask|fireblocks|anchorage|uniswap|binance|bitgo|galaxy|solana|aptos|mysten|polygon|chainlink|ledger|blockchain\.com|bitwise|grayscale|kor protocol|0x|matter labs|offchain labs|arbitrum|optimism|eigen|celestia|zerohash|zero hash|moonpay|ripple|tether|anza|jito|phantom|magic eden|dydx|aave|compound|lido|bakkt|robinhood crypto|crypto\.com|bullish|coinbase)\b")
LEAD = re.compile(r"(?i)\b(tech(nical)? lead|team lead|ai lead|lead (software|ai|ml|machine learning|data|platform|backend|full[- ]stack|product|engineer|architect)\w*|engineering lead|\blead\b|leader)\b")
import json as _json
_EX = {r["id"] for f in (os.environ.get("LEAD_EXCLUDE") or "").split(",") if f for r in _json.load(open(f))}   # 2026-12-15: rows a bot may still apply to
pick = []
for x in R.load():
    if x["id"] in _EX: continue
    if x.get("dropped") or x.get("route") not in ("apply_myself", "bot_hold") or R.applied(x): continue
    blob = " ".join([x.get("company") or "", x.get("title") or "", x.get("url") or ""])   # 2026-12-14: never-apply and companies at the
    if g.NEVER.search(blob) or g.EXTRA_NEVER.search(blob) or g.APP_LIMIT.search(blob): continue   # 10-per-45-days limit stay off the list
    d, _ = R.posted(x)
    if not d or d < cut: continue
    pick.append(dict(x, _posted=d))
secs = {"exec": [], "dir": [], "crypto": [], "lead": []}
for x in pick:
    t, c = x.get("title") or "", (x.get("company") or "").strip()
    if CRYPTO_T.search(t) or CRYPTO_C.search(c) or CRYPTO_X.search(c): secs["crypto"].append(x)
    elif EXEC.search(t): secs["exec"].append(x)
    elif DIR.search(t): secs["dir"].append(x)
    elif LEAD.search(t): secs["lead"].append(x)
for k in secs: secs[k].sort(key=lambda x: (R.rank(x.get("title")), x["_posted"] < "", (x.get("company") or "").lower()))
def mark(rows):
    out = []
    for x in rows:
        n = x.get("note") or ""
        if x["route"] == "bot_hold": n = "[queued for a bot run; apply yourself first if you prefer] " + n
        out.append(dict(x, note=n))
    return out
stamp = time.strftime("%Y-%m-%d_%H%MZ", time.gmtime())
p = os.path.join(R.SC, f"LEADERSHIP_LIST_{stamp}.html")
open(p, "w").write(R.page(f"Leadership, crypto and lead roles to apply to, {stamp[:10]}",
    f"Roles on your Apply Myself list (no bot can submit them, or a bot run is still pending) posted on or after {cut}, "
    "not yet applied to: CTO / VP / Head of first, then Directors, crypto / blockchain / web3, then AI lead / tech lead roles. "
    "Ashby / Lever roles are on your auto pages instead; Greenhouse roles go to the bot.",
    [("CTO, VP and Head of", mark(secs["exec"]), "Open the posting"), ("Senior Director and Director", mark(secs["dir"]), "Open the posting"),
     ("Crypto, blockchain and web3", mark(secs["crypto"]), "Open the posting"), ("AI lead, tech lead and lead roles", mark(secs["lead"]), "Open the posting")]))
print({k: len(v) for k, v in secs.items()}, "->", p)
