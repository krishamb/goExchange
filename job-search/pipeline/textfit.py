"""textfit.py [hours=26] [--all]: fresh postings whose TEXT fits the resumes (two or more of its topics) although the title rules dropped them, each shown once.
Reads the newest hourly raw file and every other raw file of the last <hours>; offline. From pipeline/ with GATES_NO_CAP=1. Written on 2026-12-31 after a
fitting lead role was found behind "Site Reliability" in the title (AI agents and software engineering in the text). --all also lists what was shown before."""
import json,glob,os,re,sys,time
sys.path.insert(0,"."); import gates as g, rows as X
from zoneinfo import ZoneInfo
import datetime
H="/tmp/claude-0/s/909031606041/scratchpad/harvest/"; _a=[a for a in sys.argv[1:] if not a.startswith("-")]; HRS=float(_a[0]) if _a else 26; ALL="--all" in sys.argv
_pt=datetime.datetime.now(ZoneInfo("America/Los_Angeles")).replace(hour=0,minute=0,second=0,microsecond=0); CUT=(_pt-datetime.timedelta(days=7)).timestamp()   # seven whole Pacific days
MEM=H+"textfit_seen.json"; SEEN=json.load(open(MEM)) if os.path.exists(MEM) else {}
src=open("harvest.py").read()
def rx(n):
    m=re.search(r'^'+n+r'\s*=\s*re\.compile\(r"(.*?)",\s*re\.I\)',src,re.M|re.S); return re.compile(m.group(1),re.I) if m else None
R=json.load(open("reviewed_out.json")); ru=set(R); rt={(g.key(str(v.get("company"))),str(v.get("title")).strip().lower()) for v in R.values() if isinstance(v,dict)}
rows=X.load(); rk={(g.key(x["company"]),x["title"].strip().lower()) for x in rows}; uu={x.get("url") for x in rows}
FIT=[("agents",re.compile(r"\b(ai|llm|autonomous|multi)[- ]agents?\b|agentic|\bMCP\b|langgraph|langchain|claude code|\bRAG\b|retrieval[- ]augmented",re.I)),("chain",re.compile(r"blockchain|stablecoin|smart contract|digital assets?|tokeniz|web3|\bdefi\b|custody",re.I)),("cpp",re.compile(r"\bC\+\+|low[- ]latency|high[- ]frequency|order management|\bOMS\b|market data|\bFIX protocol",re.I)),("dist",re.compile(r"distributed systems|microservices|kubernetes",re.I)),("lead",re.compile(r"lead(?:ing)? (?:a |the |multiple )?(?:team|engineering|engineers)|mentor|people manage|manage (?:a |the )?team",re.I))]
TECH=re.compile(r"engineer|software|platform|\bai\b|machine learning|\bml\b|architect|technolog|\bdata\b|\bcto\b|\bcio\b|\bproduct\b|developer|infrastructure|blockchain|crypto|digital asset|technical staff",re.I)
LV=re.compile(r"\b(sr\.?|senior|staff|principal|lead|manager|director|head|vp|vice president|architect|chief|distinguished|founding|member of technical staff|fellow)\b",re.I)
OFF=re.compile(r"account|sales|market(?!place|s? data)|recruit|talent|design(?!ated)|nurse|clinical|legal|counsel|finance|accountant|tax|audit|payroll|\bhr\b|people partner|customer success|support|copywriter|content|electrical|mechanical|hardware|firmware|rtl|asic|fpga|silicon|manufactur|supply|procure|facilit|construction|civil|chemi|biolog|scientist|physician|therap|teacher|instructor|mobile|\bios\b|android|front[- ]?end|\bqa\b|test engineer|quality|network engineer|penetration|threat|soc analyst|security|business development|partnership|go[- ]to[- ]market|\bgtm\b|revenue|growth|program manager|project manager|scrum|analyst|producer|animator|artist|game|embedded|robot|autonom|perception|vehicle|help ?desk|desktop|\bIII?\b|\bIV\b|\bI\b|\bL[1-4]\b|\b[1-4]\b$",re.I)
BAY=rx("BAY"); NY=re.compile(r"new york, n|new york city|\bnyc\b|manhattan|brooklyn|new york$|jersey city|hoboken|newark, nj",re.I); REM=re.compile(r"remote|united states|\busa?\b|anywhere|north america",re.I)
NONUS=re.compile(r"india|canada|poland|brazil|mexico|germany|united kingdom|\buk\b|london|israel|spain|portugal|philippines|colombia|argentina|france|ireland|netherlands|australia|singapore|japan|romania|serbia|ukraine|turkey|emea|apac|latam|europe|costa rica|chile|peru|egypt|pakistan|kenya|nigeria|south africa|switzerland|sweden|denmark|italy|greece|cyprus|malta|china|hong kong|taiwan|korea|vietnam|thailand|indonesia|malaysia",re.I)
_new=[f for f in glob.glob(H+"*_raw.json") if time.time()-os.path.getmtime(f)<HRS*3600]; _hr=sorted((f for f in glob.glob(H+"a[0-9]*_raw.json")),key=os.path.getmtime)[-1:]
F=_hr+sorted((f for f in _new if not re.match(r"(a\d{4}|audit|weekall|fixtest|feeds_fixtest)",os.path.basename(f))),key=os.path.getmtime,reverse=True)
seen=set(); out=[]; tot=0
for f in F:
    try: D=json.load(open(f))
    except Exception as e: print("skip",os.path.basename(f),type(e).__name__); continue
    for x in (D.values() if isinstance(D,dict) else D):
        if not isinstance(x,dict): continue
        try: ts=float(x.get("ts") or 0)
        except Exception: continue
        if ts<CUT: continue
        t=str(x.get("title") or "").strip(); co=str(x.get("company") or x.get("board")); k=(g.key(co),t.lower())
        if k in seen: continue
        seen.add(k); tot+=1
        if not LV.search(t) or OFF.search(t) or k in rt or k in rk or x.get("url") in ru or x.get("url") in uu: continue
        L=x.get("locs"); l=" ; ".join(map(str,L)) if isinstance(L,list) else str(L); wp=str(x.get("wp") or "")
        if not (BAY.search(l) or NY.search(l) or REM.search(l) or x.get("remote") in (True,"True")): continue
        if NONUS.search(l) and not (BAY.search(l) or NY.search(l) or re.search(r"united states|\busa?\b",l,re.I)): continue
        jd=re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",str(x.get("jd") or ""))); hit=[n for n,r in FIT if r.search(jd)]
        if len(hit)<2 and (len(jd)>400 or not TECH.search(t)): continue   # no text saved: the title itself must be technical
        out.append((ts,co,t,l,str(x.get("pay") or ""),wp,hit,x.get("url"),len(jd)))
    del D
L=[]; _k=lambda co,t: g.key(co)+"|"+t.lower()
print("raw files",len(F),"| fresh postings",tot,"| text fits, not judged",len(out),"| shown before",sum(1 for r in out if _k(r[1],r[2]) in SEEN))
if not ALL: out=[r for r in out if _k(r[1],r[2]) not in SEEN]
for ts,co,t,l,pay,wp,hit,u,n in out:
    a=g.allow(co,t,u); L.append((a[0],ts,co,t,l,pay,wp,hit,a[1],u,n))
for r in sorted(L,key=lambda r:(not r[0],-r[1])):
    if r[0]: print(time.strftime("%m-%d",time.gmtime(r[1])),"|",r[2][:24],"|",r[3][:66],"|",r[4][:40],"|",r[5][:22],"|",r[6][:7],"|",",".join(r[7]),"|",re.sub(r"https?://(www\.)?","",str(r[9]))[:60])
print("new and blocked by a rule:",sum(1 for r in L if not r[0]))
_d=time.strftime("%Y-%m-%d",time.gmtime()); SEEN.update({_k(r[2],r[3]):_d for r in L if r[0]}); _old=time.strftime("%Y-%m-%d",time.gmtime(time.time()-40*86400))
json.dump({k:v for k,v in SEEN.items() if v>_old},open(MEM+".tmp","w"),indent=0); os.replace(MEM+".tmp",MEM)
