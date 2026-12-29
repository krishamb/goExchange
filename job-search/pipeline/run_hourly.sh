#!/bin/bash
# run_hourly.sh <tag> -> the hourly sweep: Ashby/Lever, remote job feeds and Built In in parallel, then the new roles (added 2026-12-28).
# Kept in the repository because the session's scratchpad was lost once (2026-12-28).
T=$1; SC=${SC:-/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad}; H=$SC/harvest; mkdir -p "$H"
cd "$(dirname "$0")" || exit 1; export GATES_NO_CAP=1
( HARVEST_LEVER_HALF=1 HARVEST_ALL=1 HARVEST_UNLEVELED=1 HARVEST_UNLEV_BAY=180000 python3 harvest.py a$T 7 ashby,lever > $H/a$T.log 2>&1; echo "exit $?" >> $H/a$T.log ) &
( python3 feeds.py fd$T > $H/feeds_fd$T.log 2>&1; echo "exit $?" >> $H/feeds_fd$T.log ) &
( BI_DAYS=1 python3 builtin.py bi$T > $H/bi$T.log 2>&1; echo "exit $?" >> $H/bi$T.log ) &
( python3 boards_ld.py l$T 7 rsource > $H/ld_l$T.log 2>&1; echo "exit $?" >> $H/ld_l$T.log ) &   # RemoteSource: shows new roles within hours (2026-12-29)
( python3 ownpages.py w$T 7 ok > $H/own_w$T.log 2>&1; echo "exit $?" >> $H/own_w$T.log ) &   # employers' own pages that carry Greenhouse job numbers (2026-12-29)
wait
# each Ashby/Lever raw is ~300 MB: keep the newest 2 per kind
ls -t $H/a1*_raw.json 2>/dev/null | tail -n +3 | xargs -r rm -f
ls -t $H/h1*_raw.json 2>/dev/null | tail -n +3 | xargs -r rm -f
python3 newkept.py $H/a$T.json $H/bi_bi$T.json $H/feeds_fd$T.json $H/ld_l$T.json 2>&1 | cut -c1-300
python3 softnew.py $H/a${T}_soft.json $H/ld_k_l${T}_soft.json 2>/dev/null | cut -c1-300   # titles dropped only for a soft word: look at them by hand
grep -E "^(ownpages|   )" $H/own_w$T.log 2>/dev/null | cut -c1-220   # new job numbers on those pages: check the posting's own date (probe: job-boards.greenhouse.io/embed/job_app?for=<board>&token=<number>)
