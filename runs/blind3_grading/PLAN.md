# Third blind evaluation: test plan, fixed before the first run

## What is tested

| Group | Code | Folder |
|---|---|---|
| Baseline | `04a3f7e` | `runs/blind3_baseline_<n>/` |
| Triage | `04a3f7e` | `runs/blind3_triage_<n>/` |
| Full | `04a3f7e` | `runs/blind3_full_<n>/` |
| Full before the fixes | `ecb5cf1`, the code scored in the second blind evaluation | `runs/blind3_full_before_<n>/` |

Three runs each, 12 in all, on `data/blind_pack_3/` with the same model (`gemini-3.5-flash-lite`) and settings. `src/` and `prompts/` are not changed during the evaluation, whatever it shows.

## Runs

- One at a time, in this order, so that a slow or bad period does not fall on one group:
  1. baseline, triage, full, full before
  2. triage, full, full before, baseline
  3. full, full before, baseline, triage
- No run is dropped, repeated or edited because of what it says.
- If a run ends without a brief because of an API or network error, its log is kept in a folder ending in `_failed`, it is run again once the other runs are done, and this is reported. A run that ends without a brief for any other reason scores 0.
- A brief that its own verifier marks as not passed is graded like any other, and this is reported.

## Grading

- The key is `docs/BLIND_ANSWER_KEY_3.md`. Handled scores 1, Partly 0.5, Missed 0, so the best score is 12.
- Two separate graders each grade all 12 briefs, under random labels. They are not told that there are groups, variants or versions, and do not see each other's work. Anything in the files that shows the group is taken out. A third settles each disagreement without being told who gave which grade.
- The pack and key are not changed after the first run. If a grader finds an error in them, it is reported next to the results, and the scores are given as the key stands.
- The report gives every score, the mean and range of each group, and how often the graders agreed.

## Decision rules

1. **Does full beat the baseline?** Yes, only if the lowest full score is higher than the highest baseline score. If full's mean is higher but the ranges meet or overlap, the answer is "not shown". If full's mean is equal or lower, it did not beat the baseline, and the documents say so plainly.
2. **Does full now beat full before the fixes?** The same rule, with "full before" in place of the baseline.

The scores are not compared with those of earlier packs, because the packs and keys differ.

## Known before the start

The agent that runs this evaluation also ran the two earlier ones and has written some of the code under test (the check for part figures in the verifier). It did not write the pack or the key and gives no grades. It may ask the author to replace a trap only if the trap repeats one in an older pack, or if the key is unclear or wrong. Each replacement is recorded with its reason.

**Replacements:** none. The first draft of the pack and key is used as the author wrote it. The author's tool log shows that it opened only its own folder, which held the second blind pack, its key without the notes on the software and the test plan, and a list of the traps used so far.

## Added after the runs

All 12 runs finished at the first attempt, in the planned order. The only change to the saved files is in `run.log`, where the path of a local folder was replaced by `<local folder>`. `src_tree.txt` in each folder holds the git hash of the `src/` folder that was run.
