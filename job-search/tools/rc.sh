#!/bin/bash
# rc.sh <name> [max seconds] < command text -> run it in repl.py's open page and print its new output
SC=/tmp/claude-0/s/909031606041/scratchpad; D=$SC/oneoff/repl; N=$1; W=${2:-60}; touch $D/$N.out
B=$(wc -l < $D/$N.out); C=$(grep -c "^== done" $D/$N.out); cat > $D/$N.tmp; mv $D/$N.tmp $D/$N.cmd
for i in $(seq 1 $((W*2))); do [ "$(grep -c '^== done' $D/$N.out)" -gt "$C" ] && break; sleep 0.5; done
tail -n +$((B+1)) $D/$N.out
