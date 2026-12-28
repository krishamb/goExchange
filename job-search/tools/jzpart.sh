#!/bin/bash
# jzpart.sh <raw tag> <out tag>: screen the JazzHR postings read so far (works while jazz_map.py is still running)
SC=/tmp/claude-0/s/909031606041/scratchpad; cp $SC/harvest/jazz_$1_raw.json $SC/harvest/jazz_$2_in.json; cd /home/user/goExchange/job-search/pipeline
HARVEST_FROM=$SC/harvest/jazz_$2_in.json HARVEST_ALL=1 HARVEST_UNLEVELED=1 HARVEST_UNLEV_BAY=180000 GATES_NO_CAP=1 timeout 100 python3 harvest.py $2 7 all 2>/dev/null | grep "^harvest" | cut -c1-330
GATES_NO_CAP=1 python3 $SC/tools/newkept.py $SC/harvest/$2.json | cut -c1-240
