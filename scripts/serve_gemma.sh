#!/bin/bash
# Start a vLLM OpenAI-compatible server for Gemma 4 31B (bf16) on both A40 GPUs: the second LLM
# for RQ1, run exactly like Qwen3.8-27B (scripts/serve_qwen.sh).
#   VENV:  python venv with vllm==0.34.0
#   MODEL: local copy of google/gemma-4-31B-it (hf download google/gemma-4-31B-it --local-dir $MODEL)
# --reasoning-parser gemma4 splits the thinking text from the final answer.
set -euo pipefail
# Same machine fixes as serve_qwen.sh: no direct GPU-to-GPU access on this host.
export NCCL_P2P_DISABLE=${NCCL_P2P_DISABLE:-1}
VENV=${VENV:?set VENV to the vllm venv folder}
MODEL=${MODEL:?set MODEL to the local gemma-4-31B-it folder}
exec "$VENV/bin/vllm" serve "$MODEL" \
  --served-model-name google/gemma-4-31B-it \
  --tensor-parallel-size 2 \
  --dtype bfloat16 \
  --max-model-len 65536 \
  --gpu-memory-utilization 0.92 \
  --reasoning-parser gemma4 \
  --language-model-only \
  --disable-custom-all-reduce \
  --port 8000 "$@"
