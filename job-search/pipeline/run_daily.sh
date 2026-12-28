#!/bin/bash
# run_daily.sh <tag> -> the broad sources, once a day (about 2 hours): each on its own host and at its own pace, then the new roles (added 2026-12-28).
# Teal (employer sites of every kind), Y Combinator's job map, National Labor Exchange, JobTarget, Workable, Jobgether, venture-capital boards (Getro), Dice,
# web3.career, small-company boards (Paylocity, BambooHR, JobScore), 369 more Oracle sites, eFinancialCareers.
# Not run here: Workday (wdmap.py / workday.py, shared 429 limit), US Greenhouse (rounds 4 h apart), LinkedIn (li.py, once in 24 h), Eightfold (eightfold.py, slow).
# Same day again: only Teal and Y Combinator are worth it; they skip the pages read under earlier tags by themselves.
T=$1; SC=${SC:-/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad}; H=$SC/harvest; mkdir -p "$H"
[ -n "$T" ] || { echo "usage: run_daily.sh <tag> [only: teal yc dj jt wk jg vc dice w3 cc orc efc]"; exit 1; }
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
run vc   HARVEST_ALL=1 python3 getro.py v$T 72 &
run dice DICE_MAX=70 python3 dice.py d$T &
run w3   python3 web3c.py 7 &
run cc_p CC_GAP=1.3 python3 ccsweep.py paylocity p$T 7 core &
run cc_b CC_GAP=1.3 python3 ccsweep.py bamboohr b$T 7 core &
run cc_j CC_GAP=1.3 python3 ccsweep.py jobscore j$T 7 all &
run orc  ORC_CC=1 ORC_UNLEVELED=1 python3 oracle.py cc$T 7 &
run efc  EFC_GAP=10 EFC_MAX=300 python3 efc.py e$T 7 &
wait
for f in $H/d_*_$T.log; do echo "== $(basename $f .log): $(grep -v '^  ' $f | tail -2 | tr '\n' ' ' | cut -c1-300)"; done
F=""; for f in tls_$T ycms_$T djs_$T jts_$T wks_$T jg_$T getro_v$T ccs_paylocity_p$T ccs_bamboohr_b$T ccs_jobscore_j$T orc_cc$T efcs_e$T; do [ -s $H/$f.json ] && F="$F $H/$f.json"; done
[ -s $SC/lanes/dice_d$T.json ] && F="$F $SC/lanes/dice_d$T.json"
[ -n "$F" ] && python3 newkept.py $F 2>&1 | cut -c1-300
echo "Teal titles with only soft words: $H/tl_soft_$(date -u +%Y%m%d)_$T.json; web3.career rows: $H/web3c.json"
