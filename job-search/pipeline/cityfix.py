"""cityfix.py: postings filed under another place while their own text offers San Francisco or New York -> harvest/cityfix_raw.json (West Monroe case, 2026-12-29). Offline; run placefix.sh."""
import os, time
H = os.environ.get("HARVEST_DIR") or "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"
CUT = ((time.time() - 8 * 3600 - float(os.environ.get("ROWS_POST_DAYS") or 7) * 86400) // 86400) * 86400   # whole Pacific days
import json,glob,re,html
c=lambda t: re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",html.unescape(t or ""))))
CITY=r"(?:san francisco|bay area|palo alto|mountain view|san jose|menlo park|sunnyvale|santa clara|san mateo|redwood city|new york city|new york, ny|new york, new york|nyc|new york)"
OKP=re.compile(r"(?i)san francisco|bay area|palo alto|mountain view|san jose|menlo|sunnyvale|santa clara|san mateo|redwood|oakland|berkeley|fremont|new york|nyc|brooklyn|manhattan|remote|anywhere")
P1=re.compile(r"(?i)\$\s?\d{2,3}(?:,\d{3}|k)[^.$]{0,30}(?:[-–—to ]+\$\s?\d{2,3}(?:,\d{3}|k))?[^.$]{0,60}\b"+CITY)
P2=re.compile(r"(?i)\b"+CITY+r"[^.$]{0,60}\$\s?\d{2,3}(?:,\d{3}|k)")
P3=re.compile(r"(?i)(?:based (?:in|out of|at)|located in|hubs? in|hubs?:|offices? in|office locations?|locations?:|open to candidates in|one of our|any of our|considered? for)[^.$]{0,90}\b"+CITY)
BAD=re.compile(r"(?i)headquarter|fair chance|ordinance|city of|los angeles county|applicants|law\b|pay transparency")
seen={}; n=0
for f in glob.glob(H+"*raw*.json"):
    if os.path.getsize(f)>180e6 or os.path.basename(f).startswith(("a1227","win_")): continue
    try: D=json.load(open(f))
    except Exception: continue
    for x in (D.values() if isinstance(D,dict) else D):
        if not isinstance(x,dict) or not x.get("jd"): continue
        try: ts=float(x.get("ts") or 0)
        except Exception: ts=0
        if ts<CUT: continue
        L=x.get("locs") if isinstance(x.get("locs"),list) else [str(x.get("locs") or x.get("location") or "")]
        if any(OKP.search(str(l)) for l in L) or x.get("remote"): continue
        n+=1; j=c(x["jd"]); hit=None
        for P in (P1,P2,P3):
            for m in P.finditer(j):
                s=m.group(0)
                if BAD.search(s) or BAD.search(j[max(0,m.start()-60):m.start()]): continue
                hit=s; break
            if hit: break
        if not hit: continue
        u=x.get("url") or ""; k=(str(x.get("company")),str(x.get("title")))
        if k in seen: continue
        y=dict(x); y["locs"]=["San Francisco, CA"] if re.search(r"(?i)francisco|bay area|palo|mountain|jose|menlo|sunny|clara|mateo|redwood",hit) else ["New York, NY"]; y["_was"]=L; y["_hit"]=hit; seen[k]=y
out=list(seen.values()); json.dump(out,open(H+"cityfix_raw.json","w")); print(n,"placed elsewhere;",len(out),"name SF / NY in the text")
