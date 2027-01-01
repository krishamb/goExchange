"""leadcheck.py [days=7] [all]: cross-check of the filters, offline. Lists every leadership title in data / AI / engineering / technology
in own_index.json (all postings read, whatever the filters said) that is neither in rows.json nor in reviewed_out.json nor applied.
Shows a title once (memory: harvest/leadcheck_seen.json); "all" shows everything again. Rebuild the index first: python3 mjmatch.py index"""
import json,re,sys,os,time
sys.path.insert(0,"/home/user/goExchange/job-search/pipeline"); os.chdir("/home/user/goExchange/job-search/pipeline")
import gates as g, rows as R
DAYS=next((int(a) for a in sys.argv[1:] if a.isdigit()),7); ALL="all" in sys.argv[1:]
CUT=(int(time.time()-8*3600)//86400-DAYS)*86400+8*3600   # whole Pacific days
MEM="/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest/leadcheck_seen.json"
old=set(json.load(open(MEM))) if os.path.exists(MEM) and not ALL else set()
LEAD=re.compile(r"\b(vp|svp|evp|avp|vice president|head|chief|director|managing director|general manager|cto|cio|cdo|caio|cpo)\b",re.I)
TECH=re.compile(r"data|analytic|machine learning|\bml\b|\bai\b|artificial|engineer|technolog|software|platform|architect|digital|product|information|innovation|automation|cloud|crypto|blockchain|web3|payments?\b|fintech|quant",re.I)
NO=re.compile(r"sales|marketing|account|customer success|clinical|medical|nurs|hardware|mechanical|electrical|civil|manufactur|quality|regulatory|supply|legal|counsel|tax|audit|recruit|talent|people|human resources|\bhr\b|finance\b|financial planning|fp&a|revenue|partner|communications|brand|creative|content|design\b|ux|security|privacy|compliance|facilit|construction|real estate|safety|environment|energy|aero|field|operations$|store|retail|event|intern\b|assistant to|executive assistant|biolog|chemi|pharm|drug|oncolog|research and development|r&d|media|advertis|growth|demand gen|gtm|go.to.market|solution(s)? engineering|pre-?sales",re.I)
src=open("harvest.py").read(); ns={"re":re}
for nm in ("BAY","BAY_SURE","US_CITY","USOK","EAST","NONUS"):
    m=re.search(r"^%s = re\.compile\(.*\)$"%nm,src,re.M)
    if m: exec(m.group(0),ns)
PL=re.compile(r"remote|virtual|work (?:at|from) home|home.based|tele-?(?:commut|work)|nationwide|united states|\busa?\b|anywhere|new york|nyc|manhattan|brooklyn|jersey|california|san |palo alto|menlo|mountain view|sunnyvale|santa clara|cupertino|redwood|oakland|berkeley|fremont|bay area",re.I)
BAD=re.compile(r"canada|toronto|vancouver|montreal|ontario|london|united kingdom|\buk\b|germany|berlin|france|paris|india|bengal|hyderabad|pune|mumbai|singapore|australia|sydney|israel|tel aviv|brazil|mexico|spain|madrid|ireland|dublin|poland|emea|apac|latam|europe|philippines|japan|china|hong kong|dubai|uae|los angeles|san diego|irvine|san antonio|santa monica|costa mesa|carlsbad|sacramento",re.I)
ro=json.load(open("reviewed_out.json")); done={(g.key(v.get("company") or ""),g.norm(v.get("title") or "")) for v in ro.values() if isinstance(v,dict)}
done|={(g.key(x.get("company") or ""),g.norm(x.get("title") or "")) for x in R.load()}; urls=set(ro)
seen=set(); n=0
for r in sorted(json.load(open(os.path.join(os.path.dirname(MEM),"own_index.json"))),key=lambda r:-(float(r[3] or 0))):
    co,slug,ti,ts,url,ats,pl,pay=(r+[None]*8)[:8]
    if float(ts or 0)<CUT or not ti or not LEAD.search(ti) or not TECH.search(ti) or NO.search(ti): continue
    if pl and (not PL.search(pl) or (BAD.search(pl) and not re.search(r"remote.{0,12}(us|united states)|new york|san francisco",pl,re.I))): continue
    k=(g.key(co or slug or ""),g.norm(ti))
    if k in done or k in seen or url in urls: continue
    seen.add(k)
    if "|".join(k) in old: continue
    ok=g.allow(co or slug or "",ti); tail="" if (ok[0] if isinstance(ok,tuple) else ok) else " | "+str(ok[1])[:40]
    n+=1; print(time.strftime("%m-%d",time.gmtime(float(ts))),"|",(co or slug or "")[:26],"|",ti[:74],"|",(pl or "")[:34],"|",(pay or "")[:22],"|",(url or "")[:95]+tail)
json.dump(sorted(old|{"|".join(k) for k in seen}),open(MEM,"w")); print(n,"new of",len(seen))
