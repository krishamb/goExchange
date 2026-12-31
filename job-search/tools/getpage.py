#!/usr/bin/env python3
"""getpage.py <address> <file> [sweep]: opens ONE page for a look, but only when it may be opened.

Order: the do-not-read list and the host's robots.txt (never_hosts.py), then the pauses in blocks.json, then one request.
With "sweep" the employers whose own terms forbid automated reading are refused as well.
A refusal (401 / 403 / 406 / 429 / 503) pauses the host for an hour; the page is not asked for again.
Written after a page of a listed site was opened by hand with curl (2026-12-31): use this instead of a bare curl."""
import json, os, sys, time, urllib.error, urllib.request
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__)); PIPE = os.path.join(os.path.dirname(HERE), "pipeline")
sys.path.insert(0, PIPE)
import never_hosts as N

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
BLOCKS = os.path.join(PIPE, "blocks.json")


def paused(host):
    b = json.load(open(BLOCKS)); now = time.time()
    for k, v in b.items():
        until = float(v.get("until") or 0) if isinstance(v, dict) else 0
        if until > now and (host == k or host.endswith("." + k)): return time.strftime("%Y-%m-%d %H:%MZ", time.gmtime(until))
    return ""


def pause(host, code):
    b = json.load(open(BLOCKS)); b[host] = {"until": time.time() + 3600, "code": code, "at": time.strftime("%FT%TZ", time.gmtime()), "note": "getpage.py"}
    tmp = BLOCKS + ".tmp"; json.dump(b, open(tmp, "w"), indent=1); os.replace(tmp, BLOCKS)


def main():
    url, out = sys.argv[1], sys.argv[2]; host = (urlsplit(url).hostname or "").lower()
    why = N.swept(host) if "sweep" in sys.argv[3:] else N.never(host)
    if why: print("NOT OPENED, do-not-read list:", why); return 2
    p = paused(host)
    if p: print("NOT OPENED, paused until", p); return 2
    rule = N.closed(url)
    if rule: print("NOT OPENED, robots.txt closes it:", rule); return 2
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json;q=0.9,*/*;q=0.8"}), timeout=40) as r:
            body = r.read(8_000_000); code = r.status; end = r.geturl()
    except urllib.error.HTTPError as e:
        code = e.code; print("refused" if code in (401, 403, 406, 429, 503) else "answer", code)
        if code in (401, 403, 406, 429, 503): pause(host, code)
        return 1
    except Exception as e:
        print("failed:", type(e).__name__, str(e)[:120]); return 1
    h2 = (urlsplit(end).hostname or "").lower()
    if h2 != host and N.never(h2): print("NOT KEPT, it forwards to a listed site:", h2); return 2
    open(out, "wb").write(body); print(code, len(body), "bytes", "->", end if end != url else out); return 0


if __name__ == "__main__": sys.exit(main())
