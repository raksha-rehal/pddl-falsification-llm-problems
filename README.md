# Exploring Autonomous Lunar Agent Failures via LLM-Generated PDDL Problems

Replication package for a CISC 451/839 research project. LLMs rewrite the initial state of IPC-3 Rovers planning problems
so that a correct ("nominal") plan fails. The plan validator VAL checks every answer.

- **RQ1:** Given an existing PDDL domain that models the actions of an autonomous planetary rover, can LLMs generate
  perturbed problem files whose plans reach valid, non-trivial failure states?
- **RQ2:** Is there an underlying pattern of perturbation features that LLMs followed to cause failures, and if so, which
  PDDL problem-file instantiations (i.e., initial-state configurations) should therefore be avoided or planned for?

## Reproduce the results (no GPU)

You need Linux, Python 3.12 or newer, `git`, `curl`, `cmake`, `make`, a C/C++ compiler, `flex`, `bison` and `patch`.
On Ubuntu or Debian, the first command below installs the build tools. On Windows, use WSL.

```bash
sudo apt install git curl cmake build-essential flex bison patch
pip install matplotlib==3.10.9
bash scripts/setup_tools.sh   # downloads and builds VAL and Metric-FF into tools/ (about 1 minute)
bash scripts/reproduce.sh     # about 1.5 minutes
```

`reproduce.sh` starts from the stored LLM answers. It checks all of them again with VAL, tests every random edit (the RQ1
baseline), finds the change that caused each failure, and rebuilds the tables, the figures and every other number in the
report. It uses the stored replanning results. The output should match the committed files, so `git status` should show no
changes in the CSV, TeX and TXT files under `results/`. The two figure PDFs always show as changed, because they store the date
on which they were made.

| In the report | File |
| --- | --- |
| Problem statistics | `results/nominal/summary.csv` |
| RQ1 rates, tokens, diversity | `results/rq1/main_table.csv` |
| RQ1 rates per category | `results/rq1/category_table.csv` |
| Random-edit baseline | `results/rq1/baseline_random.csv`, `baseline_edits.csv` |
| RQ2 causes and recoverability | `results/rq2/feature_table.csv` |
| RQ2 spare resources | `results/rq2/redundancy.csv` |
| Figures | `results/figures/` |
| Differences between settings, reasons for misses, all other numbers | `results/report_stats.txt` |

## Repeat the slow steps (optional)

**Nominal plans.** `python3 scripts/make_nominal.py` (instances 1-10) and `python3 scripts/extend_nominal.py` (11-20, up to 60
minutes per instance). See `results/nominal/README.md`.

**Replanning (RQ2).** `python3 scripts/rq2_replan.py` runs Metric-FF on every perturbed file. It **overwrites**
`results/rq2/replan.csv`. Files that stay undecided can be tried again with `--resume --settings 2 --timeout 1800`. This takes
hours and up to 48 GB of memory (`--mem-gb`). The number of undecided files depends on the speed of the machine.

**New LLM answers.** This needs a GPU server. The study used two NVIDIA A40 GPUs and vLLM 0.34.0.

```bash
# put the models in $B/Qwen3.8-27B and $B/gemma-4-31B-it, and a Python venv with vllm==0.34.0 in $B/vllm-venv
B=/path/to/folder bash scripts/run_new_instances.sh 1 2 3 4 5 7 8 10 11 15 19
```

Answers that already exist in `results/generations/<run>/raw.jsonl` are skipped, so move those folders away first to generate
everything again. Seeds are fixed, but vLLM does not guarantee identical text on other hardware.

## Files

```
data/rovers-numeric/    the unchanged IPC-3 Rovers domain and its 20 problems
data/fewshot/           hand-written few-shot examples, built from instance 12
scripts/prompts.py      the exact prompts
scripts/generate.py     sends the prompts to the LLM server
scripts/score.py        RQ1: checks an answer (definitions of valid and non-trivial are here)
scripts/baseline_random.py, summarize_rq1.py      RQ1 baseline and tables
scripts/rq2_features.py, rq2_replan.py, rq2_patterns.py   RQ2 causes, replanning and table
scripts/report_stats.py, make_figures.py          other numbers and figures
results/nominal/        nominal plans with their VAL output
results/generations/<run>/   raw answers, extracted problem files, scores and settings for each of the six settings
results/rq1/, results/rq2/   results (new plans found by replanning are in rq2/replans/)
```

The runs ending in `_noplan` hide the nominal plan from the LLM. `thinking` and `nothinking` mean that the reasoning mode was on
or off.

## Notes

- **Instance 12 is never evaluated**, because the few-shot examples come from it. Its answers are stored, but `HELD_OUT` in
  `scripts/pddl_utils.py` leaves them out of all results.
- Instances 6, 9, 13, 14, 16, 17, 18 and 20 have no nominal plan, because the planner found none within 60 minutes.
- Metric-FF needs a one-line memory fix for instances 13-20 (`scripts/metric-ff-metric-fix.patch`, applied by `setup_tools.sh`).
- Not included: model weights, VAL and Metric-FF. They are distributed by their own authors.
