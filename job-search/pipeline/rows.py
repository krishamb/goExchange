"""rows.py: the applicant-file row store (rebuilt 2026-11-28 after the container reset).

rows.json (repository, no personal data) holds every role routed to the applicant's files:
  route "one_click" (Ashby / Lever), "apply_myself" (everything without a bot), or "bot_hold" (a bot lane that
  cannot submit yet; listed in the Apply Myself file under "Waiting for a bot" so nothing goes stale unseen).
Each row: id, route, ats, company, title, url, apply_url, note, added (UTC ISO), sent (list of UTC ISO stamps),
optional dropped (reason: the row is left out of every later file).

  rows.py add <rows.json-like file>   add rows (list of dicts with route / company / title / url ...); duplicates skipped
  rows.py status                      unsent counts per route
  rows.py build new|all [days=7]      write ONE_CLICK_<stamp>.html and APPLY_MYSELF_<stamp>.html in the scratchpad:
                                      new = rows never sent (the 5+ rows send); all = rows added in the last <days>
                                      days (the 9 PM send). Rows whose role is already in the Gmail ledger are left out.
                                      Prints the paths and the row ids written to <scratchpad>/last_build.json.
                                      Since 2026-12-08 (applicant): only roles POSTED in the last ROWS_POST_DAYS (14) days are
                                      listed, rows with no posting date are left out (ROWS_KEEP_UNDATED=1 keeps them;
                                      ROWS_POST_DAYS=0 turns the window off); ROWS_SINCE=<UTC ISO> replaces the 'added' cut.
  rows.py mark-sent                   stamp the rows of the last build as sent (run after SendUserFile succeeds)

The Apply Myself file stays contact-free: rows carry only public posting facts."""
import hashlib, html, json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
SC = "/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad"
ROWS = os.path.join(HERE, "rows.json"); LAST = os.path.join(SC, "last_build.json")
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

def load():
    try: return json.load(open(ROWS))
    except Exception: return []
def save(r): json.dump(r, open(ROWS, "w"), indent=1, ensure_ascii=True)
def rid(x): return hashlib.sha1(((x.get("url") or "") + "|" + (x.get("company") or "") + "|" + (x.get("title") or "")).lower().encode()).hexdigest()[:12]

import re
_RANK = [r"\b(chief|cto|ceo|cio|cdo|caio)\b|chief technology", r"\bhead of\b|\bhead,", r"\b(svp|evp|vp|vice president)\b",
         r"\bsenior director\b|\bsr\.? director\b", r"\bdirector\b", r"\bmanager\b", r"\btech(nical)? lead\b|\blead\b",
         r"\bstaff\b|\bprincipal\b|\bdistinguished\b|\bfellow\b|\barchitect\b", r"\bsenior\b|\bsr\b"]
# applicant 2026-12-16 ~3:50 PM PT: "Target CTO->Head of Eng->VP->Director->Engineering Manager->Tech Lead / Staff Eng Roles first"
# (Head of now ahead of VP; tech lead ahead of staff / principal ICs), then "Finance->Crypto->AI": within a level, finance
# companies first, then crypto, then AI, then the rest (industry_rank below; used by the auto pages and the files).
_FIN_W = re.compile(r"\b(bank|banking|capital|financial|finance|fintech|payments?|lending|loans?|credit|insur\w*|invest\w*|wealth|"
                    r"asset management|trading|brokerage|treasury|securities|mortgage|fund administration|accounting|billing|tax|"
                    r"ledger|reconciliation|fraud|risk|underwriting|card issuing|money)\b", re.I)
_FIN_CO = re.compile(r"^(stripe|plaid|ramp|brex|mercury|affirm|chime|robinhood|sofi|block|square|marqeta|adyen|carta|addepar|betterment|"
                     r"wealthfront|current|novo|jeeves|relay financial|lemfi|rillet|taktile|hanover park|concourse|mosaic|greenboard|"
                     r"ambrook|modern ?treasury|moderntreasury|lithic|alloy|socure|sardine|prove|clear street|tastytrade|citi\w*|"
                     r"jpmorgan\w*|jp morgan\w*|goldman\w*|blackrock|blackstone|apollo|fidelity|wells fargo|capital one|visa|mastercard|"
                     r"fiserv|wex|s&p global|moody'?s|nasdaq|cme group|ss&c\w*|broadridge|morningstar|ethos( life)?|lemonade|valon|"
                     r"maxima|basis|numeric|campfire|dualentry|rho|tally|upgrade|dave|varo|acorns|stash|webull|ally|discover|"
                     r"synchrony|intuit|navan|expensify|tipalti|melio|chargebee|anrok|avalara|klarna|upstart|pagaya|blend|"
                     r"nubank|revolut|wise|remitly|flywire|payoneer|checkout\.com|rapyd|nuvei|unit|column|increase|synctera|"
                     r"galileo|moov|dwolla|parafin|wayflyer|addi|kredivo|qonto|finom|iwoca|allica|zopa|wealthsimple|erebor|"
                     r"flex|getflex|neon|empower\w*|athene|aresmgmt|ares management|capital group|capgroup|fmr|cmegroup|finra|"
                     r"alkami|spgi|fico|bill|billcom|bill\.com|arcadia|pilot|meow|public|public\.com|ondo finance|paxos)\b", re.I)
_CRYPTO_W = re.compile(r"\b(crypto\w*|blockchain|web3|digital assets?|stablecoins?|defi|tokeni[sz]\w*|bitcoin|ethereum|solana|"
                       r"on-?chain|smart contracts?|wallets?|protocol)\b", re.I)
_CRYPTO_CO = re.compile(r"^(kraken|kraken\.com|paxos labs|circle|chainalysis|trm( labs)?|trm-labs|anchorage\w*|fireblocks|gemini|consensys|"
                        r"alchemy|phantom|uniswap\w*|polymarket|kalshi|bitgo|bullish|galaxy\w*|ledger|moonpay|zero ?hash|fortress|"
                        r"eigen\w*|aptos\w*|mysten\w*|ava labs|chainlink\w*|polygon\w*|offchain labs|optimism|magic eden|opensea|"
                        r"dydx|jump\w*|wintermute|figure( markets)?|securitize|superstate|agora|bridge|mesh|stellar\w*|binance|okx|"
                        r"crypto\.com|bvnk|lightspark|strike|river|swan|merklescience|merkle science|blockchain\.com|ripple)\b", re.I)
_AI = re.compile(r"\b(ai|a\.i\.|ml|machine learning|llms?|genai|gen ai|generative|agents?|agentic|inference|deep learning|nlp|"
                 r"computer vision|applied ai|openai|anthropic|mistral\w*|perplexity|\.ai)\b|ai$|\.ai\b", re.I)
def industry_rank(x):
    """applicant 2026-12-16 "Finance->Crypto->AI": 0 = finance, 1 = crypto, 2 = AI, 3 = other. Judged from the company name and
    the job title only (row notes carry unrelated words such as "public posting API")."""
    co = (x.get("company") or "").strip(); ct = co + " " + (x.get("title") or "")
    if _CRYPTO_CO.search(co): return 1
    if _FIN_CO.search(co) or _FIN_W.search(ct): return 0
    if _CRYPTO_W.search(ct): return 1
    if _AI.search(ct): return 2
    return 3
def rank(title):
    """Seniority order for the files (leadership first): 0 = chief / CTO ... 9 = senior IC, 10 = other."""
    t = (title or "").lower()
    if re.search(r"\bproduct manag", t) and not any(re.search(rx, t) for rx in _RANK[:5]):
        t = re.sub(r"\bproduct manag\w*", "product", t)   # 2026-12-16: a product manager ranks by its other words (staff / senior), after engineering managers
    return next((i for i, rx in enumerate(_RANK) if re.search(rx, t)), len(_RANK))

def applied(x):
    import gates as g
    return g.applied_any(x.get("company"), x.get("title"))   # 2026-12-14: every name variant ("tastytrade/ tastylive/ ..." -> "tastytrade")

# Applicant 2026-12-08 ~11:55 PM PT, on the ALL_ROLES file of 2026-12-08 05:31Z: "Please only keep new positions and positions
# within last 2 weeks" -> the applicant's files list only roles whose posting date is known and within ROWS_POST_DAYS (default 14)
# days; a row with no posting date anywhere is left out (ROWS_KEEP_UNDATED=1 keeps it). The date comes from the row's note
# (first match wins, in this order), else from the newest saved Greenhouse / Ashby / Lever sweep (harvest *_raw.json, no requests).
_POSTED = [(r"(?:copies|copied) (?:the )?date from (\d{4}-\d{2}-\d{2})", "older copy"),   # an aggregator shows the posting is older than its listing
           (r"\bPosted\s*~?\s*(\d{4}-\d{2}-\d{2})", "posted"), (r"\b(?:first )?published (?:on )?(\d{4}-\d{2}-\d{2})", "published"),
           (r"datePosted (\d{4}-\d{2}-\d{2})", "datePosted"), (r"\b[Pp]osted (?:on )?(\d{4}-\d{2}-\d{2})", "posted"),
           (r"posting (?:dated|first published) (\d{4}-\d{2}-\d{2})", "posted"), (r"^\s*LinkedIn (\d{4}-\d{2}-\d{2})", "LinkedIn listing (past-24 h search)"),
           (r"Indeed job alert (\d{4}-\d{2}-\d{2})", "Indeed alert (new jobs)"), (r"\bPosted (\d{4}-\d{2})\b", "posted (month only)")]
_SWEPT = None
def posted(x):
    """(YYYY-MM-DD, source) of the role's posting, or (None, None) when no date is known."""
    global _SWEPT
    n = x.get("note") or ""
    for rx, src in _POSTED:
        m = re.search(rx, n)
        if m: return (m.group(1) + ("-01" if len(m.group(1)) == 7 else "")), src
    if _SWEPT is None:
        import glob
        _SWEPT = {}
        for pat in ("h*_raw.json", "a*_raw.json"):
            for f in sorted(glob.glob(os.path.join(SC, "harvest", pat)), key=os.path.getmtime)[-1:]:
                try: jobs = json.load(open(f))
                except Exception: continue
                for j in jobs:
                    u = (j.get("url") or "").split("?")[0].rstrip("/")
                    if not (u and j.get("ts")): continue
                    _SWEPT[u] = j["ts"]; m = re.search(r"/jobs/(\d{5,})", u)
                    if m: _SWEPT["gh:" + m.group(1)] = j["ts"]
    for u in (x.get("url") or "", x.get("apply_url") or ""):
        u2 = u.split("?")[0].rstrip("/"); m = re.search(r"(?:/jobs/|gh_jid=)(\d{5,})", u)
        ts = _SWEPT.get(u2) or (_SWEPT.get("gh:" + m.group(1)) if m else None)
        if ts: return time.strftime("%Y-%m-%d", time.gmtime(ts)), "saved sweep"
    return None, None

CSS = ("body{font:15px/1.45 system-ui,sans-serif;margin:16px;color:#111;background:#fff}table{border-collapse:collapse;width:100%}"
       "td,th{border:1px solid #ccc;padding:8px;vertical-align:top;text-align:left}th{background:#f3f3f3}a{color:#0b57d0}"
       "p.note{color:#444}h2{margin-top:28px}@media (max-width:600px){table,tbody,tr,td{display:block;width:100%;box-sizing:border-box}tr{border:1px solid #ccc;border-radius:8px;margin:0 0 12px;padding:8px 10px}thead{display:none}td{border:none;padding:3px 0}td:first-child{display:none}}@media (prefers-color-scheme:dark){body{background:#111;color:#eee}th{background:#222}td,th{border-color:#444}a{color:#8ab4f8}p.note{color:#bbb}}")
def page(title, intro, sections):
    e = html.escape
    out = [f'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)}</title><style>{CSS}</style></head><body>',
           f"<h1>{e(title)}</h1><p class=\"note\">{e(intro)}</p>"]
    for head, rows, link_text in sections:
        if not rows: continue
        out.append(f"<h2>{e(head)} ({len(rows)})</h2><table><thead><tr><th>#</th><th>Role</th><th>Link</th><th>Notes</th></tr></thead><tbody>")
        for i, x in enumerate(rows, 1):
            u = x.get("apply_url") or x.get("url") or ""
            a = f'<a href="{e(u)}" target="_blank" rel="noopener">{e(link_text)}</a>' if u else "-"
            pd = f"<br><small>Posted {e(x['_posted'])}</small>" if x.get("_posted") else ""
            out.append(f"<tr><td>{i}</td><td><b>{e(x['company'])}</b><br>{e(x['title'])}{pd}</td><td>{a}</td><td>{e(x.get('note') or '')}</td></tr>")
        out.append("</tbody></table>")
    out.append("</body></html>")
    return "\n".join(out)

def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    R = load()
    if cmd == "add":
        new = json.load(open(sys.argv[2])); ids = {x["id"] for x in R}; n = 0
        for x in new:
            x = dict(x); x["id"] = x.get("id") or rid(x); x.setdefault("added", NOW); x.setdefault("sent", []); x.setdefault("ats", ""); x.setdefault("apply_url", "")
            if x["route"] not in ("one_click", "apply_myself", "bot_hold"): raise SystemExit(f"bad route {x['route']}")
            if x["id"] in ids: continue
            R.append(x); ids.add(x["id"]); n += 1
        save(R); print(f"added {n} (store {len(R)})")
    elif cmd == "status":
        for rt in ("one_click", "apply_myself", "bot_hold"):
            live = [x for x in R if x["route"] == rt and not x.get("dropped")]
            print(f"{rt}: {sum(1 for x in live if not x['sent'])} unsent / {len(live)} total ({sum(1 for x in R if x['route'] == rt and x.get('dropped'))} dropped)")
    elif cmd == "check":
        # Mark rows whose posting has closed on the employer's Ashby / Lever / Greenhouse board (Workday and others: not checked).
        import re, urllib.error, urllib.request
        days = float(sys.argv[2]) if len(sys.argv) > 2 else 7
        cut = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
        boards, stop, n_chk, closed = {}, set(), 0, []
        try: BLK = json.load(open(os.path.join(HERE, "blocks.json")))   # honor host pauses (2026-11-30: boards-api.greenhouse.io paused after a 429)
        except Exception: BLK = {}
        for a, h in (("ashby", "api.ashbyhq.com"), ("lever", "api.lever.co"), ("greenhouse", "boards-api.greenhouse.io")):
            if time.time() < float(BLK.get(h, {}).get("until", 0)): stop.add(a); print(f"  {a}: {h} paused (blocks.json), not checked")
        def get(u):
            time.sleep(1)
            return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
        for x in R:
            if x.get("dropped") or x["added"] < cut: continue
            u = x.get("url") or ""
            m_a = re.search(r"jobs\.ashbyhq\.com/([^/?#]+)/([0-9a-f-]{36})", u); m_l = re.search(r"jobs\.lever\.co/([^/?#]+)/([0-9a-f-]{36})", u)
            m_g = re.search(r"(?:job-)?boards\.greenhouse\.io/([^/?#]+)/jobs/(\d+)", u)
            ats = "ashby" if m_a else "lever" if m_l else "greenhouse" if m_g else ""
            if not ats or ats in stop: continue
            try:
                if m_a:
                    slug = m_a.group(1)
                    if slug not in boards: boards[slug] = {j.get("id") for j in get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}").get("jobs", [])}
                    live = m_a.group(2) in boards[slug]
                elif m_l: get(f"https://api.lever.co/v0/postings/{m_l.group(1)}/{m_l.group(2)}"); live = True
                else: get(f"https://boards-api.greenhouse.io/v1/boards/{m_g.group(1)}/jobs/{m_g.group(2)}"); live = True
            except urllib.error.HTTPError as e:
                if e.code == 404: live = False
                else: stop.add(ats); print(f"  {ats}: HTTP {e.code}, not checked further"); continue
            except Exception: continue
            n_chk += 1
            if not live: x["dropped"] = f"closed on the employer {ats} board (checked {NOW})"; closed.append(f"{x['company']} | {x['title']}")
        save(R); print(f"check: {n_chk} postings checked, {len(closed)} closed"); [print("  closed:", c) for c in closed]
    elif cmd == "build":
        mode = sys.argv[2] if len(sys.argv) > 2 else "new"; days = float(sys.argv[3]) if len(sys.argv) > 3 else 7
        cut = os.environ.get("ROWS_SINCE") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))   # ROWS_SINCE=<UTC ISO>: rows added since then
        pick = [x for x in R if not x.get("dropped") and (not x["sent"] if mode == "new" else x["added"] >= cut) and not applied(x)]
        if os.environ.get("ROWS_NO_ONECLICK"): pick = [x for x in pick if x["route"] != "one_click"]   # Ashby / Lever go out on Click Run pages (rows_clickrun.py), not as links
        if os.environ.get("ROWS_NO_BOTHOLD"): pick = [x for x in pick if x["route"] != "bot_hold"]   # 2026-12-09: roles queued for a running bot stay off the applicant's file (no double applications)
        import glob, re
        def _bot_failed(tag):   # 2026-12-04: a role the bot tried and could not submit (cap, ZIP, a question only the applicant can answer) IS listed
            try: r = json.load(open(os.path.join(SC, "f", "out", f"{tag}_report.json")))
            except Exception: return False   # no report yet: the bot still has it
            res = r.get("result") or ""
            return not r.get("submitted") and not res.startswith("ALREADY") and "ALREADY SUBMITTED" not in res
        _bot = set()   # 2026-12-03: the cloud Greenhouse bot is back (applicant re-uploaded the files): roles in its batches are not listed for the applicant
        for _f in glob.glob(os.path.join(SC, "gh_batch_*.json")):
            try: _bot |= {m.group(1) for j in json.load(open(_f)) for m in [re.search(r"/jobs/(\d{5,})", j.get("url") or "")] if m and not _bot_failed(j.get("tag"))}
            except Exception: pass
        def _gid(x):
            m = re.search(r"(?:/jobs/|gh_jid=|[?&]token=)(\d{5,})", (x.get("url") or "") + " " + (x.get("apply_url") or ""))
            return m.group(1) if m else None
        pick = [x for x in pick if _gid(x) not in _bot or _gid(x) is None]
        post_days = float(os.environ.get("ROWS_POST_DAYS", "14")); post_cut = time.strftime("%Y-%m-%d", time.gmtime(time.time() - post_days * 86400))
        _kept, _old, _undated = [], [], []
        for x in pick:
            d, _src = posted(x)
            if post_days and not d and not os.environ.get("ROWS_KEEP_UNDATED"): _undated.append(x); continue
            if post_days and d and d < post_cut: _old.append(x); continue
            _kept.append(dict(x, _posted=d or ""))
        pick = _kept
        if post_days: print(f"posting-date window {post_days:g} days (posted on or after {post_cut}): left out {len(_old)} older, {len(_undated)} with no posting date")
        stamp = time.strftime("%Y-%m-%d_%H%MZ", time.gmtime()); paths = []
        pick.sort(key=lambda x: (rank(x.get("title")), (x.get("company") or "").lower()))   # leadership first
        oc = [x for x in pick if x["route"] == "one_click"]; am = [x for x in pick if x["route"] == "apply_myself"]; bh = [x for x in pick if x["route"] == "bot_hold"]
        what = "New roles since the last file" if mode == "new" else f"Open roles from the last {days:g} days"
        if post_days: what = ("New roles since the last file" if mode == "new" else f"Roles found in the last {days:g} days") + f" and posted in the last {post_days:g} days (on or after {post_cut}; roles with no posting date are left out)"
        if os.environ.get("ROWS_ONE", "1") == "1":   # applicant 2026-11-29 ~8:33 PM PST: "Please put everything in one" -> ONE file
            p = os.path.join(SC, f"ALL_ROLES_{stamp}.html")
            open(p, "w").write(page(f"All open roles, {stamp[:10]}", what + ". One list: one-click roles first (Ashby / Lever: open the application and submit), then roles to apply"
                                    " to on the employer's site, then bot-lane roles the bots cannot submit yet (Workday needs its login file; apply yourself if you"
                                    " prefer). Greenhouse roles the cloud bot is applying to are not listed. Leadership roles first within each section.",
                                    [("One-click (Ashby / Lever)", oc, "Open the application"), ("Apply on the employer's site", am, "Open the posting"),
                                     ("Bot lanes the bots cannot submit yet (apply yourself, or wait)", bh, "Open the posting")])); paths.append(p)
            oc = am = bh = []
        if oc:
            p = os.path.join(SC, f"ONE_CLICK_{stamp}.html")
            open(p, "w").write(page(f"One-click roles, {stamp[:10]}", what + " (Ashby / Lever: open the application and submit).", [("One-click", oc, "Open the application")])); paths.append(p)
        if am or bh:
            p = os.path.join(SC, f"APPLY_MYSELF_{stamp}.html")
            open(p, "w").write(page(f"Apply Myself, {stamp[:10]}", what + ". Roles waiting for a bot are listed last; the bots resume once the private files are back.",
                                    [("Apply myself", am, "Open the posting"), ("Waiting for a bot (or apply yourself)", bh, "Open the posting")])); paths.append(p)
        json.dump({"at": NOW, "mode": mode, "ids": [x["id"] for x in pick], "paths": paths}, open(LAST, "w"))
        print(f"build {mode}: rows {len(pick)} (one_click {sum(1 for x in pick if x['route'] == 'one_click')} | apply_myself {sum(1 for x in pick if x['route'] == 'apply_myself')} | bot_hold {sum(1 for x in pick if x['route'] == 'bot_hold')})")
        for p in paths: print(p)
    elif cmd == "mark-sent":
        b = json.load(open(LAST)); ids = set(b["ids"]); n = 0
        for x in R:
            if x["id"] in ids: x["sent"].append(NOW); n += 1
        save(R); print(f"marked {n} rows sent ({b['mode']} build of {b['at']})")
    else: raise SystemExit(__doc__)

if __name__ == "__main__": main()
