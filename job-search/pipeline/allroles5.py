"""allroles5.py <queue.json>: do other postings of the same company say that ALL roles are on site five days a week? (Ashby / Lever public APIs)"""
import json,sys,re,time,urllib.request,collections
from urllib.parse import urlsplit,unquote,quote
UA={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"}
FIVE=r"(?:\b(?:5|five) (?:full )?days\b|\b5x\b|\bevery (?:week)?day\b|\bfull[- ]time in[- ](?:office|person)\b|\bfive-day\b|\b5-day\b)"; SITE=r"(?:on-?site|in[- ]office|in[- ]person|in the office|from (?:our|the) office|at our .{0,20}office)"
S5=re.compile(rf"(?i)[^.!?•\n]{{0,160}}(?:{SITE}[^.!?•\n]{{0,80}}{FIVE}|{FIVE}[^.!?•\n]{{0,80}}{SITE})[^.!?•\n]{{0,80}}"); ALL=re.compile(r"(?i)\b(all (?:of our )?(?:roles|positions|employees|team ?members|hires|teams)|every(?:one| role)|entire (?:team|company)|whole team|as a (?:company|team)|our (?:team|company) (?:works|is)|we(?:'re| are)? (?:all )?(?:work|in|fully|an?)\b)")
Q=json.load(open(sys.argv[1])); seen={}
for x in Q:
    p=urlsplit(x["url"]).path.strip("/").split("/"); b=unquote(p[0]); k=(x["ats"],b)
    if k in seen: continue
    u="https://api.ashbyhq.com/posting-api/job-board/"+quote(b) if x["ats"]=="ashby" else f"https://api.lever.co/v0/postings/{b}?mode=json"
    try: d=json.loads(urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40).read())
    except Exception as e: print("??",b,e); continue
    J=d.get("jobs") if isinstance(d,dict) else d; seen[k]=1; n=0; hit=collections.Counter(); al=[]; own=[]
    for j in J:
        t=re.sub(r"\s+"," ",(j.get("descriptionPlain") or "")+" "+(j.get("additionalPlain") or "")+" "+" ".join(re.sub(r"<[^>]+>"," ",l.get("content") or "") for l in j.get("lists") or []))
        m=S5.search(t)
        if m: n+=1; s=m.group(0).strip()
        if m and p[1] in str(j.get("jobUrl") or j.get("hostedUrl") or ""): own.append(s)
        if m and ALL.search(s): al.append((j.get("title") or j.get("text"),s))
    if n: print(f"{x['company'][:22]} | {x['title'][:46]} | five days named in {n} of {len(J)} postings | own: {own[:1]} | company-wide: {[a[1][:170] for a in al[:2]]}")
    time.sleep(0.7)
print("boards read",len(seen))
