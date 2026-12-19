#!/bin/bash
# Download and build the two external tools into tools/ (not part of this repository):
#   VAL (plan validator), fixed commit            -> tools/VAL/build/bin/Validate
#   Metric-FF v2.1 (planner), original            -> tools/Metric-FF-v2.1/ff
#   Metric-FF v2.1 with a one-line memory fix     -> tools/Metric-FF-v2.1-fixed/ff
# Needs: git, curl, cmake, make, a C/C++ compiler, flex, bison, patch.
# Usage: bash scripts/setup_tools.sh
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
for c in git curl cmake make gcc g++ flex bison patch; do
  command -v $c >/dev/null || { echo "missing program: $c"; exit 1; }
done
mkdir -p "$ROOT/tools" && cd "$ROOT/tools"

if [ ! -x VAL/build/bin/Validate ]; then
  [ -d VAL ] || git clone https://github.com/KCL-Planning/VAL
  git -C VAL checkout -q 3c7a1f330bdab0ba28a4762bb45c3f06c27fb6d4
  cmake -S VAL -B VAL/build -DCMAKE_BUILD_TYPE=Release -DCMAKE_POLICY_VERSION_MINIMUM=3.5
  make -C VAL/build -j4 Validate
fi

[ -f mff.tgz ] || curl -fL -o mff.tgz https://fai.cs.uni-saarland.de/hoffmann/ff/Metric-FF-v2.1.tgz
for d in Metric-FF-v2.1 Metric-FF-v2.1-fixed; do
  [ -x $d/ff ] && continue
  mkdir -p $d && tar xzf mff.tgz -C $d --strip-components=1
  if [ $d = Metric-FF-v2.1-fixed ]; then patch $d/scan-fct_pddl.y < ../scripts/metric-ff-metric-fix.patch; fi
  make -C $d CFLAGS="-O3 -ansi -g -fcommon -w"
done
ls -l VAL/build/bin/Validate Metric-FF-v2.1/ff Metric-FF-v2.1-fixed/ff
