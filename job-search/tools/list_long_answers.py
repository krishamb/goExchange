"""list_long_answers.py: writes every distinct saved text answer of 110+ characters (tools/apply.py, tools/cover.py) to <scratchpad>/filler/longans.json,
so they can be read against the two current resumes. Run it after a resume change or before a new rule is published."""
import sys,re,json,os
p,a="/tmp/claude-0/s/909031606041/scratchpad/filler/profile_export.json","/tmp/claude-0/s/909031606041/scratchpad/f/answers.json"
s=open("/home/user/goExchange/job-search/ashby_fill/export_rules.py").read()
s=s[:s.index("TODAY =")]
sys.argv=["export_rules.py",p,a]
G={"__name__":"x","__file__":"/home/user/goExchange/job-search/ashby_fill/export_rules.py"}
exec(compile(s,"x","exec"),G); g=G["g"]
seen={}; n=0
def add(src,pat,v):
    if isinstance(v,str) and len(v)>=110 and v not in seen: seen[v]=(src,str(pat)[:70])
for i,(pat,v) in enumerate(g["TEXT_RULES"]): add("T%d"%i,pat,v)
for i,(pat,v) in enumerate(g["TECH_BANK"]): add("B%d"%i,pat,v)
add("DEF","",g["TECH_DEFAULT"])
for k,v in (g["PARA"] or {}).items(): add("PARA "+str(k),"",v if isinstance(v,str) else json.dumps(v))
for k,v in g["WHY_BY_CAT"].items(): add("WHY "+str(k),"",v if isinstance(v,str) else json.dumps(v))
def walk(o,p=""):
    if isinstance(o,dict):
        for k,v in o.items(): walk(v,p+"/"+str(k)[:30])
    elif isinstance(o,list):
        for i,v in enumerate(o): walk(v,p+"[%d]"%i)
    elif isinstance(o,str): add("ANS "+p,"",o)
walk(json.load(open(a)))
L=[(src,pat,v) for v,(src,pat) in seen.items()]
json.dump(L,open("/tmp/claude-0/s/909031606041/scratchpad/filler/longans.json","w"),indent=1)
print(len(L),"distinct long answers;",sum(len(v) for _,_,v in L),"characters")
