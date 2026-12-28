#!/bin/bash
# tlnext.sh <tag>...: screen what Teal's reader has saved, show new kept roles briefly, then new "dropped" ones with a workable place.
SC=/tmp/claude-0/s/909031606041/scratchpad; cd /home/user/goExchange/job-search/pipeline
for t in "$@"; do
  python3 $SC/tools/tealpart.py $t > $SC/harvest/tlpart_$t.out 2>&1
  echo "######## $t kept, new"; python3 $SC/tools/tlbrief.py $SC/harvest/tls_p$t.json
  GATES_NO_CAP=1 python3 $SC/tools/tldrop.py p$t | grep -v "GATE:" | sed -E "s/  +/ /g; s/\['//; s/'\]//" | cut -c1-170 > $SC/harvest/tldrop_new.txt
  touch $SC/harvest/tldrop_seen.txt; echo "---- $t dropped, new"; grep -vxFf $SC/harvest/tldrop_seen.txt $SC/harvest/tldrop_new.txt | grep -v -E "^[0-9]+$|^\{|fixed,"; cat $SC/harvest/tldrop_new.txt >> $SC/harvest/tldrop_seen.txt
  tail -1 $SC/harvest/tl_$t.log | cut -c1-100
done; date -u +%H:%M:%SZ
