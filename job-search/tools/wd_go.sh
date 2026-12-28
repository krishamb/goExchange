#!/bin/bash
# wd_go.sh <batch tag> <HH:MM:SS UTC>: start the Workday bot at that time (after a pause ends)
SC=/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad; T=$1
W=$(( $(date -u -d "$2" +%s) - $(date -u +%s) )); [ $W -gt 0 ] && sleep $W
cd /home/user/goExchange/job-search
JOBS_DIR=$SC/f MAX_PER_COMPANY=2 timeout 7000 python3 tools/apply_workday.py $SC/wd_batch_$T.json --submit > $SC/wd_batch_$T.log 2> $SC/wd_batch_$T.err; echo "exit $?" >> $SC/wd_batch_$T.log
