#!/bin/bash
# Wait for scoring, stop the LLM server (frees memory), then run RQ2 on the new problems:
# replanning (first pass only), features + causal check, pattern tables.
# Still to do by hand afterwards: rq2_replan.py --resume (30-minute retry of the unknowns).
cd "$(dirname "$0")"; L=../results/_new_instances
while pgrep -f "score_after_run[s].sh|extend_nominal[.]py" >/dev/null; do sleep 30; done
grep -q "scoring finished" $L/scoring.log || { echo "scoring did not finish; stopping"; exit 1; }
pkill -f "bin/vll[m] serve"; sleep 20
cp ../results/rq2/replan.csv $L/replan_before.csv
python3 rq2_replan.py --add --timeout 300 > $L/rq2_replan.log 2>&1 &&
python3 rq2_features.py > $L/rq2_features.log 2>&1 &&
python3 rq2_patterns.py > $L/rq2_patterns.log 2>&1 &&
echo "$(date '+%F %T') RQ2 first pass finished" || echo "RQ2 step failed"
