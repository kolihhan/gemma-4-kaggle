# Gemma 4 Developer Agent: closeout and paired-trace decision · 2026-12-10 MYT

[Organizer deadline](https://www.kaggle.com/competitions/gemma-4-developer-agent/overview): 2026-12-02 at 23:59 UTC. The competition is closed; retain results for research, not another scoring or submission run.

## Verified pairing, not final leaderboard

[Shell Native exact development run #46234376984](https://github.com/kolihhan/gemma-4-kaggle/actions/runs/46234376984) compared the 31B Champion and the Shell Native action interface on the same four reused development issues. Champion resolved 1/4 and Shell Native 2/4, one rescue and no regressions. Total time 1,038.176 to 1,024.139 seconds (−14.037 seconds total, −3.509 seconds/issue), calls 74 to 106 (+32); 3/4 nonempty patches per arm. Per-arm timeout counts are not established by the exported counters. Four reused cases do not establish an independent improvement. The authenticated [receipt #46447067257](https://github.com/kolihhan/gemma-4-kaggle/actions/runs/46447067257) records Shell Native #59096912 as Public .13, not its private score.

[17 matched FORK cases](../research/2026-11-27-fork-v1-result.md) likewise do not support promotion: resolved 10/17 vs 10/17, with three losses and no rescues in retained-patch availability; identical-policy A/A noise exists. [Failure audit](../evaluation/gemma31b-failed-repair-vs-gold-20261120.md) retained 0/12 final patches and reports that three of four gold-pass/noop-fail failed evaluations did not explicitly edit the reference-touched source. This is evidence of localization risk, not proof that changing paths will repair issues. Missing exact final patch prevents ranking localization versus semantic failures for every case.

## Decision

Retire the exact Shell Native and FORK variants as competition candidates. Offline follow-up only: test whether one issue-grounded executable behavior witness helps when a relevant file is reached but the patch remains wrong or missing. Match the same 31B control, per-issue time, tool limits and fresh source-disjoint tasks with gold-pass/no-op-fail controls. The witness must come from only issue-visible inputs; do not give the model reference patches or hidden tests. Capture both full final patches in the authorized private environment; log paired rescues, regressions, timeouts and total time. Drop the intervention if it fails to show net rescues or simply shifts failures into timeouts; do not infer benefit from compile or unit checks. **This new model comparison was not executed.**
