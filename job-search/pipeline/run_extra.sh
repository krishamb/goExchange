#!/bin/bash
# run_extra.sh <tag> -> one pass over the smaller application systems, each on its own host and at its own pace (added 2026-12-28):
# Breezy + Pinpoint, Kula, Teamtailor + Recruitee, European Greenhouse, European Lever, Oracle Recruiting, Comeet (Jobvite taken out 2026-12-30: its terms forbid scraping). About 25 minutes; then the new roles.
# Not run here: Workday (workday.py, shared 429 limit), US Greenhouse (harvest.py rounds, 4 h apart), Eightfold (eightfold.py, slow).
T=$1; SC=${SC:-/tmp/claude-0/-home-user-goExchange/8d20ffb7-2488-5f8f-a666-35334b9e3ba6/scratchpad}; H=$SC/harvest; mkdir -p "$H"
cd "$(dirname "$0")" || exit 1; export GATES_NO_CAP=1
run() { local n=$1; shift; timeout 2400 "$@" > $H/x_${n}_$T.log 2>&1; echo "exit $?" >> $H/x_${n}_$T.log; }
run small  python3 smallats.py $T 7 &
run kula   python3 kula.py $T 7 &
run ttrec  python3 ttrec.py $T 7 &
HARVEST_UNLEVELED=1 HARVEST_UNLEV_BAY=180000 run eu python3 gh_eu.py eu$T 7 &
run lveu   python3 lever_eu.py $T 7 &
run oracle python3 oracle.py $T 7 &
run comeet python3 comeet.py $T 7 &
wait
for n in small kula ttrec eu lveu oracle comeet; do echo "== $n: $(grep -v '^  ' $H/x_${n}_$T.log | tail -3 | tr '\n' ' ' | cut -c1-420)"; done
python3 newkept.py $H/sa_$T.json $H/ku_$T.json $H/tr_$T.json $H/eu$T.json $H/lves_$T.json $H/orc_$T.json $H/cm_$T.json 2>&1 | cut -c1-300
python3 softnew.py $H/*${T}_soft.json 2>/dev/null | cut -c1-300   # titles dropped only for a soft word: look at them by hand
python3 unjudged.py 2>&1 | cut -c1-300   # every flagged role must end up in rows.json or reviewed_out.json
