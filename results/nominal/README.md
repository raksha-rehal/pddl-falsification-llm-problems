# Nominal plans (pipeline step 0)

Produced by `scripts/make_nominal.py` (Metric-FF v2.1, default search, 300 s limit; checked with VAL).

- Attempted: instance-1 … instance-10.
- Kept (VAL-valid nominal plan): 1, 2, 3, 4, 5, 7, 8, 10.
- Excluded: **6 and 9** — no plan within 300 s with Metric-FF (all 6 search configs) or ENHSP-20
  (sat-hmrphj and sat-hadd, with and without the recharges metric). Not proven unsolvable.

## Extension (December 2026): longer limit and instances 11-20
- Criteria unchanged: IPC problem file not edited, plan found by the planner, plan accepted by VAL.
- Metric-FF, all 6 search settings at the same time, 60 min each (`scripts/extend_nominal.py`;
  instances 6 and 9 used the same settings and limit).
- Added: **11, 12, 15, 19** (default setting -s 5, all within 10 s). The nominal set is now
  1, 2, 3, 4, 5, 7, 8, 10, 11, 12, 15, 19 (12 problems).
- Still excluded: **6, 9, 13, 14, 16, 17, 18, 20**. No plan within 60 min; not proven unsolvable.
  Two searches were stopped early because the machine ran out of memory: instance 17 -s 5 (after
  53 min) and instance 18 -s 0 (after 55 min).
- Instances 11-20 used Metric-FF with a one-line memory fix (`scripts/metric-ff-metric-fix.patch`).
  Without it Metric-FF quits or crashes on 13-20 while reading the metric. The fixed copy gives
  identical plans on 1-5, 7, 8 and 10-12.

## Notes
- ENHSP (tools/enhsp) needs two workarounds, applied only to copies: lowercase the problem files
  (it is case-sensitive about type names), and drop the paired `(not (available ?r))`/`(available ?r)`
  and `(not (channel_free ?l))`/`(channel_free ?l)` effects in the communicate actions (it otherwise
  applies the delete last and reports instance-1 unsolvable).

## Instance 12 is not evaluated
The few-shot examples (`data/fewshot/`) are built from instance 12, so a few-shot prompt would show the model a worked
answer for the same problem. Its nominal plan and the answers for it are kept, but `HELD_OUT` in `scripts/pddl_utils.py`
leaves it out of every table and statistic. The evaluated set is 1, 2, 3, 4, 5, 7, 8, 10, 11, 15, 19 (11 problems).
