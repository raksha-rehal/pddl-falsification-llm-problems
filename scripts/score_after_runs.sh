#!/bin/bash
# Wait for run_new_instances.sh to end, then score the six runs and rebuild the RQ1 tables.
cd "$(dirname "$0")"
while pgrep -f "run_new_instance[s].sh" >/dev/null; do sleep 30; done
grep -q "all runs finished" ../results/_new_instances/driver.log || { echo "runs did not finish; not scoring"; exit 1; }
for r in qwen3.8-27b_{nothinking,nothinking_noplan,thinking,thinking_noplan} gemma-4-31b_{nothinking,thinking}; do
  python3 score.py --run $r > ../results/_new_instances/score_$r.log 2>&1 || echo "scoring $r failed"
done
python3 summarize_rq1.py && echo "$(date '+%F %T') scoring finished"
