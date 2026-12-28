#!/bin/bash
# rescreen.sh [days]: run today's screen again on every saved raw file of the night (offline), then list what is new
cd /home/user/goExchange/job-search/pipeline; H=/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad/harvest; D=${1:-7}; K=()
for f in tl_a1228 tl_a1228e tl_a1228u tl_a1228s jt_a1228 jt_o1228 dj_a1228 wk_a1228 jb_ai1228 ycm_y1228 cc_bamboohr_b1228 cc_paylocity_pb1228 cc_jobscore_j1228 cc_paylocity_pr1228 him_1228a him_1228b him_1228c jg_a1228 jg_a1228g sa_n2b sa_n3p sa_n4b sa_n5p sa_n6p sa_t1 sa_t2 sa_ccs1228 ku_1228t ku_cck1228 tr_1228a eu1228a eu1228b eu1228c jv_1228n2 jv_1228n3 jv_1228n4 jv_1228n5 jv_1228n6 jv_ccj1228b jv_jv1228b web3c efc_e1228 only_h1228fa only_cca1228; do
  [ -s "$H/${f}_raw.json" ] || continue
  HARVEST_FROM=$H/${f}_raw.json HARVEST_ALL=1 HARVEST_UNLEVELED=1 HARVEST_UNLEV_BAY=180000 GATES_NO_CAP=1 python3 harvest.py rs_$f $D all > $H/rs_$f.log 2>&1; K+=("$H/rs_$f.json"); echo "$f $(grep -oE 'postings [0-9]+ \| kept [0-9]+' $H/rs_$f.log | tail -1)"
done
GATES_NO_CAP=1 python3 /tmp/claude-0/s/909031606041/scratchpad/tools/newkept.py "${K[@]}"
