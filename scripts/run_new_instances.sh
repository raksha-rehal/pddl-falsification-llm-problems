#!/bin/bash
# Generate answers for newly added nominal instances, for all 6 settings (same run folders and
# settings as before). Safe to run again: finished answers are skipped, failed ones are retried.
# Usage: B=<folder with vllm-venv, Qwen3.8-27B, gemma-4-31B-it> bash scripts/run_new_instances.sh 11 12 15 19
set -u
B=${B:?set B}
IDS=("$@")
cd "$(dirname "$0")"
LOG=../results/_new_instances; mkdir -p $LOG
up() { curl -sf localhost:8000/v1/models | grep -q "$1"; }
serve() {  # serve <model name> <script> <model folder>
  up "$1" && return 0
  pkill -f "bin/vll[m] serve"; sleep 20
  VENV=$B/vllm-venv MODEL=$B/$3 setsid nohup bash $2 > $LOG/server_$3.log 2>&1 < /dev/null &
  for _ in $(seq 120); do up "$1" && return 0; sleep 10; done
  echo "server for $1 did not start"; exit 1
}
gen() {  # gen <run> <model name> [flags]
  local run=$1 model=$2; shift 2
  for try in 1 2 3; do
    up "$model" || { echo "server gone during $run"; exit 1; }
    echo "$(date '+%F %T') $run try $try"
    python3 generate.py --run "$run" --model "$model" --instances "${IDS[@]}" --concurrency 12 "$@" > $LOG/$run.try$try.log 2>&1
    grep -q ", 0 to run" $LOG/$run.try$try.log && return 0
  done
}
Q=Qwen/Qwen3.8-27B; G=google/gemma-4-31B-it
serve $Q serve_qwen.sh Qwen3.8-27B
gen qwen3.8-27b_nothinking $Q
gen qwen3.8-27b_nothinking_noplan $Q --hide-plan
gen qwen3.8-27b_thinking $Q --thinking
gen qwen3.8-27b_thinking_noplan $Q --thinking --hide-plan
serve $G serve_gemma.sh gemma-4-31B-it
gen gemma-4-31b_nothinking $G
gen gemma-4-31b_thinking $G --thinking
echo "$(date '+%F %T') all runs finished"
