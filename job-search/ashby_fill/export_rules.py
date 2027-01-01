#!/usr/bin/env python3
"""Export apply.py's answer rules for the browser filler (ashby_fill.user.js / bookmarklet).
The applicant's email, phone and street address are written as {{email}} / {{phone}} / {{street}} placeholders: the
browser fills them from the applicant's own one-time setup, so they never appear in this (public) repository.
usage: python3 export_rules.py <profile.json> <answers.json> > rules.js"""
import re, json, sys, os, datetime, time
HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.join(os.path.dirname(HERE), "tools")
SECRET = ("email", "phone", "street", "zip")
prof = json.load(open(sys.argv[1])); ans = json.load(open(sys.argv[2]))
# any other contact detail in profile.json (email_alt, a second phone, an address ...) is never exported at all
PRIVATE = tuple(k for k in prof if k not in SECRET and re.match(r"(e-?mail|phone|mobile|tel\b|cell|street|address|zip|postal|dob|birth|ssn)", k, re.I))
P = {k: ("{{%s}}" % k if k in SECRET + PRIVATE else v) for k, v in prof.items()}
src = open(os.path.join(TOOLS, "apply.py")).read()
g = {"re": re, "json": json, "datetime": datetime, "os": os, "time": time, "P": P, "ANS": ans, "date": datetime.date,
     "JOB_CHOICE_RULES": [], "JOB_TEXT_RULES": [], "JOB_WHY": "", "__builtins__": __builtins__}
exec(src[src.index("first,last="):src.index("\n", src.index("first,last="))], g)
exec(src[src.index("TEXT_RULES=["):src.index("\n]\n", src.index("CHOICE_RULES=[")) + 3], g)
_i = src.index("\n_WA_F="); exec(src[_i:src.index("\n", src.index("\nTEXT_RULES[:0]=WORKAUTH_TEXT", _i) + 1)], g)   # the work-authorization tables, put in front (2026-12-18)
_i = src.index("\n# ---- 2026-12-28: years of experience per technology or field"); exec(src[_i:src.index("\n", src.index("\nTEXT_RULES[len(WORKAUTH_TEXT):", _i) + 1)], g)   # years per subject and the open questions of 2026-12-28
for name in ("_LEN_S=", "_LEN_W=", "_SENT_END=", "_SENT_ABBR=", "PERSONAL_Q=", "TECH_Q=", "TECH_BANK=", "TECH_DEFAULT=", "NO_TECH=", "TECH_WORK=", "TECH_ASKS=", "NOT_MINE=", "ENV_TRUE=", "OPTION_TRUE=", "NEVER_APPLY=", "HEAR_BAD=", "HEAR_Q=", "_NOMOVE=", "COMMUTE_CLAIM=", "RELOC_CLAIM=", "CLAIM_NEG=", "BAY_LBL=", "NY_LBL=", "OUT_US=", "OUT_Q=", "NOW_Q=", "AWAY=", "HERE=", "NAME_WORDS=", "NAME_TAIL=", "NAME_PAST=", "NAME_BEFORE=", "NAME_AFTER=", "NAME_VERB="):
    i = src.index("\n" + name) + 1; exec(src[i:src.index("\n", i)], g)
i = src.index("\nSTACK_TRUE=(") + 1; exec(src[i:src.index("\n", src.index("\nTICK_Q=", i) + 1)], g)   # "select all that apply" (2026-12-31)
i = src.index("\nPRIOR_WHO=") + 1; exec(src[i:src.index("\ndef prior_rules(", i)], g)   # "have you applied / interviewed here before?" (2026-12-31)
i = src.index("WHY_BY_CAT={"); exec(src[i:src.index("\n}\n", i) + 3], g)
sys.path.insert(0, TOOLS); import cover
g["CATS"], g["PARA"] = cover.CATS, cover.PARA
TODAY = {datetime.date.today().strftime("%m/%d/%y"), time.strftime("%m/%d/%y")}
# dates the rules work out from the day they run: the filler works them out again on the day it is used ({{date:<days from today>:<format>}}, {{start}} = two weeks out, never a weekend)
_t = time.time(); _at = lambda n, f: time.strftime(f, time.localtime(_t + n * 86400)); _w = time.localtime(_t + 14 * 86400).tm_wday
DATES = {_at(14 + {5: 2, 6: 1}.get(_w, 0), "%m/%d/%Y"): "{{start}}", _at(0, "%m/%d/%Y"): "{{date:0:m/d/Y}}", _at(14, "%B %Y"): "{{date:14:B Y}}", _at(45, "%B %Y"): "{{date:45:B Y}}", _at(0, "%Y %B"): "{{date:0:Y B}}", _at(31, "%Y %B"): "{{date:31:Y B}}"}
RELATIVE = 0

def jsre(p):
    """Python regex -> JavaScript regex source (the patterns use a common subset)."""
    if isinstance(p, re.Pattern): p = p.pattern
    q = p.replace("(?P<", "(?<").replace("\\Z", "$").replace("\\A", "^")
    q = re.sub(r"\(\?P=(\w+)\)", r"\\k<\1>", q)
    if "(?i)" in q: q = q.replace("(?i)", "")
    return q
def val(v):
    if isinstance(v, str):
        global RELATIVE
        if v in TODAY: return "{{today}}"
        for d, tok in DATES.items():
            if d in v: v = v.replace(d, tok); RELATIVE += 1
        return v
    if isinstance(v, (list, tuple)): return [val(x) for x in v]
    return v
flags = lambda r: "i" if isinstance(r, re.Pattern) and r.flags & re.I else ""
out = {
    "TEXT_RULES": [[jsre(p), val(v)] for p, v in g["TEXT_RULES"]],
    "CHOICE_RULES": [[jsre(p), val(v)] for p, v in g["CHOICE_RULES"]],
    "PERSONAL_Q": [jsre(g["PERSONAL_Q"]), flags(g["PERSONAL_Q"])], "TECH_Q": [jsre(g["TECH_Q"]), flags(g["TECH_Q"])],
    "NOT_MINE": [jsre(g["NOT_MINE"]), flags(g["NOT_MINE"])],
    "TECH_BANK": [[jsre(p), v] for p, v in g["TECH_BANK"]], "TECH_DEFAULT": g["TECH_DEFAULT"], "NO_TECH": [jsre(g["NO_TECH"]), flags(g["NO_TECH"])], "TECH_WORK": [jsre(g["TECH_WORK"]), flags(g["TECH_WORK"])], "TECH_ASKS": [jsre(g["TECH_ASKS"]), flags(g["TECH_ASKS"])],
    "STACK_TRUE": jsre(g["STACK_TRUE"]), "STACK_FALSE": jsre(g["STACK_FALSE"]), "TICKS": [[jsre(a), jsre(b), jsre(c), jsre(d), how] for a, b, c, d, how in g["TICKS"]], "TICK_NEG": jsre(g["TICK_NEG"]), "TICK_SKIP": jsre(g["TICK_SKIP"]), "TICK_Q": jsre(g["TICK_Q"]), "LEN_S": jsre(g["_LEN_S"]), "LEN_W": jsre(g["_LEN_W"]), "SENT_END": jsre(g["_SENT_END"]), "SENT_ABBR": jsre(g["_SENT_ABBR"]), "TICK_LEAVE": jsre(g["TICK_LEAVE"]), "TICK_FEW": jsre(g["TICK_FEW"]), "TICK_BEST": jsre(g["TICK_BEST"]), "TICK_ORDER": [jsre(x) for x in g["TICK_ORDER"]], "NOTPROD": jsre(g["_NOTPROD"]), "PRODQ": jsre(g["_PRODQ"]), "ENV_TRUE": jsre(g["ENV_TRUE"]), "OPTION_TRUE": jsre(g["OPTION_TRUE"]),
    **{k: jsre(g[k]) for k in ("PRIOR_APP", "PRIOR_SAME", "PRIOR_IV", "PRIOR_FIRST", "PRIOR_FOLLOW")}, "PRIOR_SPANS": [[d, jsre(r"(?=.*" + s + r")" + g["PRIOR_APP"])] for d, s in g["PRIOR_SPANS"]],
    "NEVER_APPLY": jsre(g["NEVER_APPLY"]), "HEAR_BAD": jsre(g["HEAR_BAD"]), "HEAR_Q": jsre(g["HEAR_Q"]), "ESIGN": jsre(g["_Q_ESIGN"]), "ARB": jsre(g["_Q_ARB"]), "COMMIT": jsre(g["_Q_COMMIT"]),
    "PLACE_BAY": [[jsre(p), v] for p, v in g["PLACE_BAY"]], "PLACE_NY": [[jsre(p), v] for p, v in g["PLACE_NY"]], "YEARS_OF": [[jsre(p), n] for p, n in g["YEARS_OF"]], "OTHERP": jsre(g["_OTHERP"]), "NOMOVE": jsre(g["_NOMOVE"]),
    **{k: jsre(g[k]) for k in ("COMMUTE_CLAIM", "RELOC_CLAIM", "CLAIM_NEG", "BAY_LBL", "NY_LBL", "OUT_US", "OUT_Q", "NOW_Q", "AWAY", "HERE")},
    **{k: jsre(g[k]) for k in ("NAME_WORDS", "NAME_TAIL", "NAME_PAST", "NAME_BEFORE", "NAME_AFTER", "NAME_VERB")},
    "WHY_BY_CAT": g["WHY_BY_CAT"], "CATS": [[c, jsre(p)] for c, p in g["CATS"]], "PARA": g["PARA"],
    "WHY_US": ans.get("why_us", ""),
    "PROFILE": {k: v for k, v in P.items() if k not in ("resume", "cover_letter") + PRIVATE},
    "EXPORTED": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
}
blob = json.dumps(out, ensure_ascii=False)
if RELATIVE < 6: sys.exit(f"refusing: only {RELATIVE} answers with a date worked out from today were found (the rules hold at least 6)")
for k in SECRET + PRIVATE:   # nothing private may leave this machine
    if prof.get(k) and str(prof[k]) in blob: sys.exit(f"refusing: the {k} value would be exported")
print("/* generated by job-search/ashby_fill/export_rules.py from tools/apply.py; do not edit */")
print("const AKF_RULES = " + blob + ";")
