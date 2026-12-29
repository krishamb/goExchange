"""remotefix.py: postings filed under another US place while their own text says the job can be done remotely -> harvest/remotefix_raw.json (2026-12-29). Offline; run placefix.sh."""
import os, time
H = os.environ.get("HARVEST_DIR") or "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/"
CUT = ((time.time() - 8 * 3600 - float(os.environ.get("ROWS_POST_DAYS") or 7) * 86400) // 86400) * 86400   # whole Pacific days
import json,glob,re,html
c=lambda t: re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",html.unescape(t or ""))))
OKP=re.compile(r"(?i)san francisco|bay area|palo alto|mountain view|san jose|menlo|sunnyvale|santa clara|san mateo|redwood|oakland|berkeley|fremont|new york|nyc|brooklyn|manhattan|remote|anywhere|virtual")
US=re.compile(r"(?i)\b(USA?|United States|A[LKZR]|C[AOT]|DE|FL|GA|HI|I[DLNA]|K[SY]|LA|M[EDAINSOT]|N[EVHJMYCD]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[TA]|W[AVIY]|DC)\b")
YES=re.compile(r"(?i)(?:(?:100%|fully|completely|entirely|permanently) remote|remote[- ]first (?:company|team|organi[sz]ation|culture|work)|(?:this|the) (?:role|position|job|opportunity) (?:is|can be|may be|will be) (?:\w+ ){0,3}remote|(?:is|are) (?:also )?(?:open|available|eligible) (?:to|for|as) (?:\w+ ){0,3}remote|remote (?:within|in|across|from|anywhere in) (?:the )?(?:continental )?(?:US\b|U\.S\.|USA|United States)|work (?:from anywhere|remotely from anywhere|remotely within)|remote candidates? (?:are|will be|may be|welcome|considered|encouraged)|(?:can|may|could) (?:be (?:performed|done|based|located|filled)|work) (?:\w+ ){0,2}remote(?:ly)?|(?:hybrid|on-?site|in[- ]office)(?: or|/| / |, or) (?:fully )?remote|remote or (?:hybrid|on-?site|in[- ]office)|remote (?:position|role|opportunity|job|eligible|option|friendly)|(?:work (?:location|arrangement|model|type|style|environment)|location|workplace type|job type|remote status)\s*[:\-–]\s*(?:fully |100% |us |usa )*remote|remote \((?:us|usa|u\.s\.|united states)|work remotely)")
NOT=re.compile(r"(?i)(?:not|no|isn't|cannot|can't|never|without|non-?)\s+(?:\w+\s+){0,5}remote|remote (?:\w+ ){0,3}(?:not|isn't|is no)|not (?:eligible|available|open) for remote|remote (?:sensing|monitoring|access|patient|support|sites?|locations?|teams?|offices?|control|desktop|worker|areas?|employees|environment)|occasional(?:ly)? remote|(?:one|two|three|1|2|3) days? (?:\w+ ){0,3}remote|remote (?:one|two|three|1|2|3|\d) days?|remote work (?:days?|flexib|up to)|days? remote|remote (?:on )?(?:mon|tue|wed|thu|fri)|remote-?work policy|hybrid")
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
        if any(OKP.search(str(l)) for l in L) or x.get("remote") or not any(US.search(str(l)) for l in L): continue
        k=(str(x.get("company")),str(x.get("title")))
        if k in seen: continue
        n+=1; j=c(x["jd"]); hit=None
        for m in YES.finditer(j):
            around=j[max(0,m.start()-70):m.end()+45]
            if NOT.search(around): continue
            hit=around; break
        if not hit: continue
        y=dict(x); y["locs"]=["Remote, United States"]; y["remote"]=True; y["wp"]="Remote"; y["_was"]=L; y["_hit"]=hit; seen[k]=y
json.dump(list(seen.values()),open(H+"remotefix_raw.json","w")); print(n,"filed elsewhere in the US;",len(seen),"say remote in their own text")
