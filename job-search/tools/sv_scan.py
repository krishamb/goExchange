"""sv_scan.py: this week's postings (all saved raw files) of large Bay Area employers that are still under the two-application limit; prints title, place, pay, system"""
import json, glob, re, time
H = "/tmp/claude-0/s/909031606041/scratchpad/harvest/"
CO = r"^(albertsons|safeway|align tech\w*|apple|arm|blackhawk network|chan zuckerberg|chegg|confluent|electronic arts|ea\b|fortinet|general motors|gm\b|garrett|gilead|hitachi|honda|informatica|juniper|kaiser|lam research|levi strauss|levi|logitech|lucid|medallia|mercedes|ntt|opendoor|rakuten|redfin|rivian|samsung|sandisk|sanmina|seagate|sephora|stanford|sutter|tencent|tesla|toyota research|tripadvisor|ucsf|university of california|udemy|veeva|williams.sonoma|yelp|broadcom|coursera|illumina|jabil|linkedin|mckesson|microsoft|pg&?e|pacific gas|trimble|western digital|ebay|genentech|abbott|edwards|thermo|agilent|keysight|intuitive|dolby|roku|clorox|ross stores|chevron|visa|mitsubishi|panasonic|sony|nokia|ericsson|marvell|micron|sk hynix|tsmc|asml|infineon|nxp|analog devices|texas instruments|renesas|omnissa|vmware|commvault|netskope|proofpoint|a10|extreme networks|arista|calix|ciena|viavi|lumentum|coherent|cooper|natera|guardant|exelixis|biomarin|bio-rad|varian|siemens|philips|ge\b|cvs|elevance|blue shield|health net|centene|first american|fico|equifax|experian|transunion|moody|s&p|msci|factset|state street|bny|northern trust|fidelity|vanguard|t\. rowe|pimco|ares|kkr|apollo|carlyle|tpg|silver lake|hercules)\b"
W = re.compile(r"engineer|architect|software|data|machine learning|\bai\b|\bml\b|director|head|vp|vice president|principal|staff|product manager|technology|platform", re.I); X = re.compile(r"intern\b|sales|account|nurse|clinical|marketing|field service|mechanical|electrical|hardware|asic|rtl|validation|manufactur|process engineer|quality|test engineer|technician|facilit|civil|structural|firmware|analog|layout|physical design|verification|finance|legal|counsel|hr\b|people|recruit|supply|procurement|scientist|medical|regulatory|network engineer|optical|photonic", re.I)
P = re.compile(r"\bCA\b|california|remote|san |sunnyvale|santa clara|mountain view|palo alto|cupertino|fremont|pleasanton|oakland|foster city|redwood|menlo|new york|\bNY\b|\bNJ\b|new jersey|milpitas|south san", re.I)
seen, out = set(), []
for f in glob.glob(H + "tl_a1228*_raw.json") + [H + x for x in ("dj_a1228_raw.json", "jt_a1228_raw.json", "jt_o1228_raw.json", "jb_ai1228_raw.json", "idx_i1228b_raw.json")] + glob.glob(H + "wk_*1228*_raw.json"):
    try: D = json.load(open(f))
    except Exception: continue
    for x in (D if isinstance(D, list) else D.values()):
        if not isinstance(x, dict): continue
        c, t = str(x.get("company") or ""), str(x.get("title") or ""); l = " / ".join(map(str, x.get("locs") or []))
        if not re.search(CO, c, re.I) or not W.search(t) or X.search(t) or not (P.search(l) or x.get("remote")): continue
        k = (c.lower()[:12], re.sub(r"\W+", "", t.lower()))
        if k in seen: continue
        seen.add(k); out.append((c, t, l, x.get("pay") or "", time.strftime("%m-%d", time.gmtime(x["ts"])) if x.get("ts") else "?", x.get("ats"), x.get("url") or ""))
for o in sorted(out): print(f"{o[0][:20]:20} | {o[1][:78]:78} | {o[2][:44]:44} | {o[3][:24]:24} | {o[4]} | {o[5]}")
print(len(out))
