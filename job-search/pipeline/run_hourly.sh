#!/bin/bash
# run_hourly.sh <tag> -> the hourly sweep: Ashby/Lever, remote job feeds and employers' own pages in parallel, then the new roles (added 2026-12-28).
# Kept in the repository because the session's scratchpad was lost once (2026-12-28).
T=$1; SC=${SC:-/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad}; H=$SC/harvest; mkdir -p "$H"
cd "$(dirname "$0")" || exit 1; export GATES_NO_CAP=1
( HARVEST_LEVER_HALF=1 HARVEST_ALL=1 HARVEST_UNLEVELED=1 HARVEST_UNLEV_BAY=180000 python3 harvest.py a$T 7 ashby,lever > $H/a$T.log 2>&1; echo "exit $?" >> $H/a$T.log ) &
( python3 feeds.py fd$T > $H/feeds_fd$T.log 2>&1; echo "exit $?" >> $H/feeds_fd$T.log ) &
# 2026-12-30: Built In is not read any more, its terms forbid automated reading (never_hosts.py); its alert e-mails still arrive in Gmail
# 2026-12-30: RemoteSource answered 403 twice (06:47Z the second time): not read any more
( python3 ownpages.py w$T 7 ok > $H/own_w$T.log 2>&1; echo "exit $?" >> $H/own_w$T.log ) &   # employers' own pages that carry Greenhouse job numbers (2026-12-29)
wait
# each Ashby/Lever raw is ~300 MB: keep the newest 2 per kind
ls -t $H/a[0-9]*_raw.json 2>/dev/null | tail -n +3 | xargs -r rm -f
ls -t $H/h[0-9]*_raw.json 2>/dev/null | tail -n +3 | xargs -r rm -f
grep -HE "^exit [1-9]|^[A-Za-z]*Error" $H/a$T.log $H/feeds_fd$T.log $H/own_w$T.log 2>/dev/null | sed "s#^.*/##; s/^/FAILED: /" | cut -c1-300   # 2026-12-30: a sweep that stops at the start must be seen at once
python3 newkept.py $H/a$T.json $H/feeds_fd$T.json 2>&1 | cut -c1-300
SHOW=OLD,FRESH,co-known python3 mjmatch.py $H/feeds_fd$T.json 2>&1 | tail -8 | cut -c1-240   # 2027-01-01: feeds put old roles up with today's date; OLD = the employer's own board shows an earlier day
python3 softnew.py $H/a${T}_soft.json 2>/dev/null | cut -c1-300   # titles dropped only for a soft word: look at them by hand
grep -E "^(ownpages|   )" $H/own_w$T.log 2>/dev/null | cut -c1-220   # new job numbers on those pages: check the posting's own date (probe: job-boards.greenhouse.io/embed/job_app?for=<board>&token=<number>)
python3 unjudged.py 2>&1 | cut -c1-300   # every flagged role must end up in rows.json or reviewed_out.json
