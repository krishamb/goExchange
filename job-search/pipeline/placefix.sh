#!/bin/bash
# placefix.sh -> after the big reads (Teal, Kariaa, career sites): roles filed under the wrong place whose own text offers SF / NY or remote work. Offline, ~2 minutes.
cd "$(dirname "$0")" || exit 1; SC=${SC:-/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad}; H=$SC/harvest; export GATES_NO_CAP=1
for n in cityfix remotefix; do
  timeout 300 python3 -I $n.py
  HARVEST_FROM=$H/${n}_raw.json HARVEST_ALL=1 HARVEST_UNLEVELED=1 HARVEST_UNLEV_BAY=180000 timeout 300 python3 harvest.py $n 7 all 2>/dev/null | grep "^harvest" | cut -c1-200
  python3 newkept.py $H/$n.json 2>/dev/null | cut -c1-260
done
timeout 900 python3 placecheck.py 7 | grep -E "^  \+|the employer itself|stopped asking" | cut -c1-300   # employers' own place data for senior roles filed in another city (needs the network, ~3 minutes)
