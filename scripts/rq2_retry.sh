#!/bin/bash
# Wait for the first RQ2 pass, retry the undecided problems with -s 2 (30 min limit; in the earlier
# retry this setting solved all 46 problems that got solved), then rebuild features and tables.
cd "$(dirname "$0")"; L=../results/_new_instances
while pgrep -f "rq2_after_scorin[g].sh" >/dev/null; do sleep 5; done
grep -q "first pass finished" $L/rq2.log || { echo "first pass did not finish; stopping"; exit 1; }
cp ../results/rq2/replan.csv $L/replan_first_pass.csv
python3 rq2_replan.py --resume --settings 2 --timeout 1800 --mem-gb 46 > $L/rq2_resume.log 2>&1 &&
python3 rq2_features.py > $L/rq2_features.log 2>&1 &&
python3 rq2_patterns.py > $L/rq2_patterns.log 2>&1 &&
echo "$(date '+%F %T') retry finished" || echo "retry step failed"
