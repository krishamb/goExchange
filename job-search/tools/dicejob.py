"""dicejob.py <guid> [chars]: the full text of ONE Dice posting that was already picked for a closer look (official interface, get_job_details)."""
import sys, json, re, html
sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "..", "pipeline")); a=sys.argv[1:]; sys.argv=["mcpjobs.py","dice","x"]
import mcpjobs as M
c=M.Client("https://mcp.dice.com/mcp"); r=c.tool("get_job_details", {"job_id":a[0]}); n=int(a[1]) if len(a)>1 else 4000
print({k:v for k,v in r.items() if k not in ("description","skills") and v and len(str(v))<200}); t=re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",str(r.get("description"))))); print(len(t)); print(t[:n])
