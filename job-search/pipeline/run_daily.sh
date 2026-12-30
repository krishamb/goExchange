#!/bin/bash
# run_daily.sh <tag> -> the broad sources, once a day (about 2 hours): each on its own host and at its own pace, then the new roles (added 2026-12-28).
# Teal (employer sites of every kind), Y Combinator's job map, National Labor Exchange, JobTarget, Workable, Jobgether, venture-capital boards (Getro), Dice,
# web3.career, small-company boards (Paylocity, BambooHR, JobScore), 369 more Oracle sites, eFinancialCareers, about 400 employers' own career sites (sites_hosts.txt),
# JazzHR's map of all its customers, two Jobboardly boards, Apple, SmartRecruiters' public search, ADP career centers, Gem and HiBob boards, topstartups.io,
# sitemap-based boards (Mind the Product, RemoteSource, ProductJobs, Authentic Jobs, Real Work From Anywhere, Fairygodboss), ExecThread,
# DirectEmployers career sites (desites_hosts.txt), Eightfold sites through their job maps (e8map.py) and Kariaa's index of 520,000 postings (kariaa.py, only pages not opened before).
# remexec.py: remoteexecutivejobs.com, ~2,600 remote director / VP / chief roles, list pages only (leads: open the employer's own posting).
# owntitles.py: ~730 funded companies' own careers pages in a browser (roles that no job board carries; new = not there at the last run).
# Not run here: Workday (wdmap.py / workday.py, shared 429 limit), US Greenhouse (rounds 4 h apart), LinkedIn (li.py, once in 24 h), Eightfold's search service (eightfold.py, refuses quickly).
# Same day again: only Teal and Y Combinator are worth it; they skip the pages read under earlier tags by themselves.
T=$1; SC=${SC:-/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad}; H=$SC/harvest; mkdir -p "$H"
[ -n "$T" ] || { echo "usage: run_daily.sh <tag> [only: teal yc dj jt wk jg vc dice w3 cc orc efc site jazz jb ap srs gem hb ts ld et de e8 ka own re mc av sf]"; exit 1; }
shift; ONLY=" $* "; cd "$(dirname "$0")" || exit 1; export GATES_NO_CAP=1
want() { [ "$ONLY" = "  " ] || [[ "$ONLY" == *" $1 "* ]]; }
run() { local n=$1; shift; want "${n%_*}" || return 0; timeout 7000 env "$@" > $H/d_${n}_$T.log 2>&1; echo "exit $?" >> $H/d_${n}_$T.log; }
tags() { ls $H/$1_*_done.json 2>/dev/null | sed -E "s#.*/$1_(.*)_done\.json#\1#" | grep -v "^pa" | grep -v "^$T$" | paste -sd, -; }
run teal TEAL_MAPS=$(date -u +%Y%m%d)_$T TEAL_SKIP=$(tags tl) TEAL_GAP=1.0 TEAL_MAX=3600 python3 teal.py $T 7 all &
run yc   YCM_DAY=$(date -u +%Y%m%d)_$T YCM_SKIP=$(tags ycm) YCM_MAX=1500 python3 yc_map.py $T 7 &
run dj   DJ_GAP=1.3 python3 dejobs.py $T 7 &
run jt   JT_GAP=1.1 python3 jobtarget.py $T 7 places &
run wk   WK_GAP=7 python3 workable.py $T 7 &
run jg   JG_GAP=4 python3 jobgether.py $T 7 &
run vc_1 GETRO_HALF=1 HARVEST_ALL=1 python3 getro.py v${T}1 72 &
run vc_2 GETRO_HALF=2 HARVEST_ALL=1 python3 getro.py v${T}2 72 &
run dice DICE_MAX=70 python3 dice.py d$T &
run w3   python3 web3c.py 7 &
run cc_p CC_GAP=1.3 python3 ccsweep.py paylocity p$T 7 core &
run cc_b CC_GAP=1.3 python3 ccsweep.py bamboohr b$T 7 core &
run cc_j CC_GAP=1.3 python3 ccsweep.py jobscore j$T 7 all &
run orc  ORC_CC=1 ORC_UNLEVELED=1 python3 oracle.py cc$T 7 &
run efc  EFC_GAP=10 EFC_MAX=300 python3 efc.py e$T 7 &
run site SITES_PAR=60 SITES_MAX=3000 SITES_CAP=400 python3 sites.py $T 7 all &
run jazz JZ_GAP=0.5 JZ_PAR=4 JZ_MAX=5400 python3 jazz_map.py $T 7 all &
run jb_a python3 jobboardly.py www.aijobs.com ba$T 7 all &
run jb_d python3 jobboardly.py jobs.disabilitytalent.org bd$T 7 all &
run ap   python3 apple.py $T 7 &
run cc_a CC_GAP=1.1 python3 ccsweep.py adp a$T 7 core &
run srs  SR_GAP=1.3 python3 srsearch.py $T 7 &
run gem  GEM_GAP=1.2 python3 gem.py $T 7 &
run hb   HB_GAP=1.1 python3 hibob.py $T 7 &
run ts   TS_GAP=1.2 python3 topstartups.py $T 7 &
run ld   python3 boards_ld.py $T 7 &
run et   python3 execthread.py $T 7 &
run de   python3 desites.py $T 7 &
run e8   E8_GAP=9 python3 e8map.py $T 7 &
run ka   KA_PAR=2 KA_GAP=1.0 python3 kariaa.py $T 7 all &
run own  python3 owntitles.py $T 6 &
run re   python3 remexec.py $T 7 &
run mc   GATES_NO_CAP=1 python3 mcloud.py $T 7 &      # Vanguard, Travelers, Home Depot ... (own career sites that load their list from the m-cloud service)
[ "$(date -u +%u)" = 1 ] && run rw   python3 robotwatch.py &       # Mondays: has a source closed itself to Claude in robots.txt?
run av   python3 avature.py 2 &       # Avature career portals (Two Sigma, Electronic Arts, MetLife, Slalom ...): new technology titles
run sf   python3 searchfirms.py &     # executive-search firms' public lists
wait
for f in $H/d_*_$T.log; do echo "== $(basename $f .log): $(grep -v '^  ' $f | tail -2 | tr '\n' ' ' | cut -c1-300)"; done
F=""; for f in tls_$T ycms_$T djs_$T jts_$T wks_$T jg_$T getro_v${T}1 getro_v${T}2 cc_paylocity_p$T cc_bamboohr_b$T cc_jobscore_j$T orc_cc$T efcs_e$T jazz_$T jbs_ba$T jbs_bd$T ap_$T cc_adp_a$T srs_$T gem_$T hb_$T ld_$T de_$T e8m_$T ka_$T mc_$T; do [ -s $H/$f.json ] && F="$F $H/$f.json"; done
[ -s $SC/lanes/dice_d$T.json ] && F="$F $SC/lanes/dice_d$T.json"
[ -n "$F" ] && python3 newkept.py $F 2>&1 | cut -c1-300
python3 softnew.py $H/*_${T}_soft.json $H/*${T}_soft.json 2>/dev/null | cut -c1-300   # titles dropped only for a soft word: look at them by hand
[ -s $H/sites_${T}_raw.json ] && bash ../tools/sites_screen.sh $T sites$T 2>&1 | cut -c1-300   # career sites: places and dates corrected first
echo "Teal titles with only soft words: $H/tl_soft_$(date -u +%Y%m%d)_$T.json; web3.career rows: $H/web3c.json; topstartups leads and new boards: $H/ts_${T}_new.json, $H/ts_${T}_boards.json (check at the employer); ExecThread: $H/d_et_$T.log"
grep '^  + ' $H/d_re_$T.log 2>/dev/null | cut -c1-230   # remote executive roles not judged before
grep -hE '^(CLOSED|CHANGED)' $H/d_rw_$T.log 2>/dev/null | cut -c1-260   # sources whose robots.txt changed
grep -h 'NEW ' $H/d_av_$T.log $H/d_sf_$T.log 2>/dev/null | cut -c1-260   # read the posting: place, pay, first day
grep '  NEW ' $H/d_own_$T.log 2>/dev/null | cut -c1-260   # roles shown only on a company's own careers page, first seen now: read the posting (place, office days, pay)
