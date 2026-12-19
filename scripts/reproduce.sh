#!/bin/bash
# Rebuild every RQ1 and RQ2 result from the stored LLM answers and stored replanning results.
# No GPU needed. Needs tools/VAL (scripts/setup_tools.sh), Python 3.12+ and matplotlib.
# Usage: bash scripts/reproduce.sh
set -euo pipefail
cd "$(dirname "$0")/.."
LOG=$(mktemp -d)
echo "1/4 score all answers with VAL; test every random edit; find the causal changes (logs: $LOG)"
pids=()
for r in qwen3.8-27b_{nothinking,nothinking_noplan,thinking,thinking_noplan} gemma-4-31b_{nothinking,thinking}; do
  python3 scripts/score.py --run $r > "$LOG/score_$r.log" 2>&1 & pids+=($!)
done
python3 scripts/baseline_random.py > "$LOG/baseline.log" 2>&1 & pids+=($!)
for p in "${pids[@]}"; do wait "$p"; done
python3 scripts/rq2_features.py > "$LOG/features.log" 2>&1
echo "2/4 tables"
python3 scripts/summarize_rq1.py > "$LOG/rq1.log"
python3 scripts/rq2_patterns.py > "$LOG/rq2.log"
echo "3/4 figures"
python3 scripts/make_figures.py
echo "4/4 all other numbers in the report (also saved to results/report_stats.txt)"
python3 scripts/report_stats.py | tee results/report_stats.txt
