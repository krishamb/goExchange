#!/bin/bash
# run_cc.sh <tag>: ADP, Paylocity and BambooHR, core then broad lists, each system on its own, then the new roles (~1 hour; 2026-12-29).
# ADP and Paylocity forms need no account and no human check, so these are roles the bot side can send itself.
T=$1; SC=${SC:-/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad}; H=$SC/harvest; cd "$(dirname "$0")" || exit 1; export GATES_NO_CAP=1
( for t in core broad; do CC_GAP=1.1 timeout 6000 python3 ccsweep.py adp a$T$t 7 $t > $H/d_cca_$T$t.log 2>&1; echo "exit $?" >> $H/d_cca_$T$t.log; done ) &
( for t in core broad; do CC_GAP=1.3 timeout 6000 python3 ccsweep.py paylocity p$T$t 7 $t > $H/d_ccp_$T$t.log 2>&1; echo "exit $?" >> $H/d_ccp_$T$t.log; done ) &
( for t in core broad; do CC_GAP=1.3 timeout 6000 python3 ccsweep.py bamboohr b$T$t 7 $t > $H/d_ccb_$T$t.log 2>&1; echo "exit $?" >> $H/d_ccb_$T$t.log; done ) &
wait
for f in $H/cc_adp_a${T}*.json $H/cc_paylocity_p${T}*.json $H/cc_bamboohr_b${T}*.json; do case $f in *_raw.json|*_done.json) ;; *) python3 newkept.py $f 2>/dev/null | cut -c1-260;; esac; done
python3 softnew.py $(ls $H/ccs_*${T}*_soft.json 2>/dev/null) 2>/dev/null | cut -c1-240
