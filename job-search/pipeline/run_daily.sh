#!/bin/bash
# run_daily.sh <tag> -> the broad sources, once a day (about 2 hours): each on its own host and at its own pace, then the new roles (added 2026-12-28).
# National Labor Exchange, JobTarget, Workable,
# small-company boards (Paylocity, BambooHR, JobScore), 369 more Oracle sites, about 400 employers' own career sites (sites_hosts.txt),
# JazzHR's map of all its customers, one Jobboardly board, Apple, SmartRecruiters' public search, ADP career centers, Gem boards, topstartups.io,
# sitemap-based boards (Mind the Product, ProductJobs, Authentic Jobs, Real Work From Anywhere, This Job Is Yours, Jobspresso),
# DirectEmployers career sites (desites_hosts.txt), and Eightfold sites through their job maps (e8map.py).
# Taken out 2026-12-30, their terms forbid automated reading or they refuse (never_hosts.py): Teal, Y Combinator, Dice, Getro boards, The Muse, Fairygodboss, VentureFizz, aijobs.com,
# ExecThread, Kariaa, HiBob, Jobgether, web3.career, RemoteSource, eFinancialCareers.
# remexec.py: remoteexecutivejobs.com, ~2,600 remote director / VP / chief roles, list pages only (leads: open the employer's own posting).
# mcpjobs.py (2026-12-31): Dice and ZipRecruiter only through the search interfaces they publish for AI assistants; their websites stay closed to scripts.
# niche.py (2026-12-31): Hashtag Web3's public job file and the Health Tech Nerds Slack jobs. boards_ld.py also reads startupjobs.nyc since 2026-12-31.  Finance roles: wallstreetcareers.com (site wsc).
# owntitles.py: ~730 funded companies' own careers pages in a browser (roles that no job board carries; new = not there at the last run).
# Not run here: Workday (wdmap.py / workday.py, shared 429 limit), US Greenhouse (rounds 4 h apart), LinkedIn (alert e-mails only), Eightfold's search service (eightfold.py, refuses quickly).
T=$1; SC=${SC:-/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad}; H=$SC/harvest; mkdir -p "$H"
[ -n "$T" ] || { echo "usage: run_daily.sh <tag> [only: dj jt wk cc orc site jazz jb ap srs gem ts ld de e8 own re mc av sf rw fw ni mj oi aij adpmy rfj faj tgf iso th]"; exit 1; }
shift; ONLY=" $* "; cd "$(dirname "$0")" || exit 1; export GATES_NO_CAP=1
want() { [ "$ONLY" = "  " ] || [[ "$ONLY" == *" $1 "* ]]; }
run() { local n=$1; shift; want "${n%_*}" || return 0; timeout 7000 env "$@" > $H/d_${n}_$T.log 2>&1; echo "exit $?" >> $H/d_${n}_$T.log; }
tags() { ls $H/$1_*_done.json 2>/dev/null | sed -E "s#.*/$1_(.*)_done\.json#\1#" | grep -v "^pa" | grep -v "^$T$" | paste -sd, -; }
run dj   DJ_GAP=1.3 python3 dejobs.py $T 7 &
run jt   JT_GAP=1.1 python3 jobtarget.py $T 7 places &
run wk   WK_GAP=7 python3 workable.py $T 7 &
run cc_p CC_GAP=1.3 python3 ccsweep.py paylocity p$T 7 core &
run cc_b CC_GAP=1.3 python3 ccsweep.py bamboohr b$T 7 core &
run cc_j CC_GAP=1.3 python3 ccsweep.py jobscore j$T 7 all &
run orc  ORC_CC=1 ORC_UNLEVELED=1 python3 oracle.py cc$T 7 &
run site SITES_PAR=60 SITES_MAX=3000 SITES_CAP=400 python3 sites.py $T 7 all &
run jazz JZ_GAP=0.5 JZ_PAR=4 JZ_MAX=5400 python3 jazz_map.py $T 7 all &
run jb_d python3 jobboardly.py jobs.disabilitytalent.org bd$T 7 all &
run ap   python3 apple.py $T 7 &
run cc_a CC_GAP=1.1 python3 ccsweep.py adp a$T 7 core &
run srs  SR_GAP=1.3 python3 srsearch.py $T 7 &
run gem  GEM_GAP=1.2 python3 gem.py $T 7 &
run ts   TS_GAP=1.2 python3 topstartups.py $T 7 &
run ld   python3 boards_ld.py $T 7 &
run de   python3 desites.py $T 7 &
run db   python3 dbjobs.py $T 7 &      # Deutsche Bank's own job search (Director / Managing Director titles only)
run e8   E8_GAP=9 python3 e8map.py $T 7 &
run own  python3 owntitles.py $T 6 &
run re   python3 remexec.py $T 7 &
run mc   GATES_NO_CAP=1 python3 mcloud.py $T 7 &      # Home Depot, Northwell ... (own career sites that load their list from the m-cloud service)
[ "$(date -u +%u)" = 1 ] && run rw   python3 robotwatch.py &       # Mondays: has a source closed itself to Claude in robots.txt?
[ "$(date -u +%u)" = 1 ] && run sn   GATES_NO_CAP=1 python3 slugnames.py &   # Mondays: applications logged under an Ashby board name get the company's real name (private link file)
run av   python3 avature.py 2 &       # Avature career portals (Two Sigma, Electronic Arts, MetLife, Slalom ...): new technology titles
run sf   python3 searchfirms.py &     # executive-search firms' public lists
run fw   python3 findweb3.py $T 7 &      # findweb3.com: crypto roles, nine list pages
run mj_d MCP_GAP=2 python3 mcpjobs.py dice $T 3 &    # Dice's and ZipRecruiter's official search for AI assistants (mcpjobs.py): the last three days are enough every day; then mjmatch.py
run mj_z MCP_GAP=2 python3 mcpjobs.py zip $T 3 &
{ run oi OI_PAGES=4 python3 openidx.py $T 3; run oi_b OI_MORE=1 OI_PAGES=4 python3 openidx.py ${T}m 3; } &    # both title sets, four pages each (2027-01-02: two pages had missed a fitting role); eight open job indexes with an interface for AI assistants (openidx.py): they also show Workday, SmartRecruiters, ADP … roles
run ni   python3 niche.py $T 7 &         # hashtagweb3.com (crypto / fintech, open to agents) and Health Tech Nerds' Slack jobs: one file each
run aij  python3 aijobsai.py $T &        # aijobs.ai: names of hiring AI companies (leads without employer links)
run adpmy python3 adpmy.py $T 7 &        # employers' own career sites on ADP My Jobs (about 25 minutes, in a browser; the bot can apply there by itself)
run rfj  python3 remotefirst.py $T 7 &   # Remote First Jobs' free public jobs API (21,000 employers' career pages, remote roles; about 20 minutes)
run faj  python3 fastaijobs.py $T 7 changed &   # fastaijobs.com: AI startups whose page changed since the last read (about 200 a day)
run tgf  python3 tangerine.py $T 7 &     # tangerinefeed.net: remote roles, about 30 pages
run th   python3 topheads.py $T 7 110 &   # topheads.ai: director-and-above roles on ~4,200 company pages (about two hours; pages read in the last 20 hours are skipped)
[ $(date +%u) = 1 ] && { run iso python3 -u isolved.py $T 7 all & }   # ~7,400 employers on iSolved, mostly local businesses (first pass 2026-12-30: almost no technology roles): Mondays only
wait
for x in rfj faj tgf iso; do   # aggregators: screened offline with the usual title / place / pay / company rules; the employer's own posting and date are checked by hand
  [ -s $H/${x}_${T}_raw.json ] && HARVEST_FROM=$H/${x}_${T}_raw.json HARVEST_ALL=1 HARVEST_UNLEVELED=1 HARVEST_UNLEV_BAY=180000 timeout 600 python3 harvest.py ${x}s$T 7 all > $H/d_${x}s_$T.log 2>&1
done
for f in $H/d_*_$T.log; do echo "== $(basename $f .log): $(grep -v '^  ' $f | tail -2 | tr '\n' ' ' | cut -c1-300)"; done
for f in $H/d_*_$T.log; do l=$(tail -n 1 $f); case "$l" in "exit 0") ;; exit*) echo "FAILED lane $(basename $f .log): $l | $(grep -E 'Error|error' $f | tail -1 | cut -c1-160)";; esac; done   # 2026-12-30: the remote-executive lane had crashed twice unnoticed
F=""; for f in djs_$T jts_$T wks_$T cc_paylocity_p$T cc_bamboohr_b$T cc_jobscore_j$T orc_cc$T jazz_$T jbs_bd$T ap_$T cc_adp_a$T srs_$T gem_$T ld_$T de_$T db_$T e8m_$T mc_$T ni_$T rfjs$T fajs$T tgfs$T isos$T; do [ -s $H/$f.json ] && F="$F $H/$f.json"; done
[ -n "$F" ] && python3 newkept.py $F 2>&1 | cut -c1-300
python3 softnew.py $H/*_${T}_soft.json $H/*${T}_soft.json 2>/dev/null | cut -c1-300   # titles dropped only for a soft word: look at them by hand
[ -s $H/sites_${T}_raw.json ] && bash ../tools/sites_screen.sh $T sites$T 2>&1 | cut -c1-300   # career sites: places and dates corrected first
echo "topstartups leads and new boards: $H/ts_${T}_new.json, $H/ts_${T}_boards.json (check at the employer)"
grep '^  + ' $H/d_re_$T.log 2>/dev/null | cut -c1-230   # remote executive roles not judged before
grep -hE 'NEW |^soft [0-9-]' $H/d_th_$T.log 2>/dev/null | cut -c1-260   # TOPHEADS: look up the employer's own posting first
grep -h '^  + ' $H/d_fw_$T.log $H/d_aij_$T.log $H/d_adpmy_$T.log 2>/dev/null | cut -c1-260   # new roles from findweb3.com, aijobs.ai and ADP My Jobs
timeout 300 python3 repost.py 4 2>/dev/null | grep -E '^(KEPT|soft) ' | cut -c1-260   # never-sent roles from our lists that were posted anew this week under another link
if ls $H/mj_dice_$T.json $H/mj_zip_$T.json $H/oi_$T.json $H/oi_${T}m.json 2>/dev/null | grep -q .; then python3 mjmatch.py index; python3 mjmatch.py $H/mj_dice_$T.json $H/mj_zip_$T.json $H/oi_$T.json $H/oi_${T}m.json 2>&1 | cut -c1-300; fi   # settle the true first day at the employer before listing or applying
grep -h '^  slack |' $H/d_ni_$T.log 2>/dev/null | cut -c1-260   # roles posted only in the Health Tech Nerds Slack: the applicant would have to answer there
grep -hE '^(CLOSED|CHANGED)' $H/d_rw_$T.log 2>/dev/null | cut -c1-260   # sources whose robots.txt changed
grep -h 'NEW ' $H/d_av_$T.log $H/d_sf_$T.log 2>/dev/null | cut -c1-260   # read the posting: place, pay, first day
grep '  NEW ' $H/d_own_$T.log 2>/dev/null | cut -c1-260   # roles shown only on a company's own careers page, first seen now: read the posting (place, office days, pay)
