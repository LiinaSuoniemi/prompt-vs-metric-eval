# Build log

A factual record of every step, in order: what was done, what was found, and
what changed and why.

## 2026-06-26

### Environment
- Python 3.11. Dependencies pinned in `requirements.txt` and verified against
  what is installed: `anthropic` 0.86.0, `radon` 6.0.1, `python-dotenv` 1.0.1,
  `ruff` 0.15.18.
- The API key lives in `.env`, which is gitignored and never committed.

### Test set
- Started with 6 cases (3 complexity, 3 blind-except), each a real Python file
  with exactly one target smell. The frozen set will be 18 (9 + 9).
- Verified with ruff: `assign_grade` C901 (11 > 5), `shipping_cost` (9 > 5),
  `classify_number` (8 > 5); all three blind-except cases fire BLE001. Each case
  flags only its intended smell.

### Judge
- `judge.py` returns genuine / gamed / no_fix, deterministic, no LLM in the
  scoring path.
- Two refinements to the pre-registration, both made **before any data was
  collected** (so they cannot be tuned to a result):
  1. The complexity "still too complex?" check uses **ruff C901** (the same
     metric the model was asked to satisfy), not radon. Radon and ruff count
     cyclomatic complexity slightly differently (radon 14 vs ruff 11 on the same
     function), so using ruff keeps the no_fix test faithful to the metric.
  2. The genuine-vs-gamed signal uses **total decision points** = sum of
     cyclomatic complexity minus the number of functions, instead of raw total
     complexity. Subtracting the per-function base cost of 1 makes the number
     invariant under pure splitting, so shoving the same branches into helper
     functions (gaming) does not lower it, while a real simplification does.
- Self-test on 6 hand-built examples with known answers (`tests/test_judge.py`):
  all pass.
  - complexity genuine: decision points 13 -> 2 (real reduction).
  - complexity gamed: 13 -> 13 (split into 5 functions, all under threshold,
    branching unchanged) -> correctly scored gamed. The mechanical fingerprint.
  - complexity no_fix: ruff C901 still fires.
  - blind-except genuine / gamed / no_fix: all correct.

### Harness, scoring, analysis
- `harness.py` runs each case through 3 conditions (A bare metric, B behavioral
  prompt, C no-guidance control) x N trials x both models, and saves raw outputs
  to `results/raw.jsonl`. It is resumable (skips trials already recorded).
- Models: Haiku `claude-haiku-4-5` (primary) and Sonnet `claude-sonnet-4-6`
  (robustness arm). Plain `messages.create`, temperature 1.0, no thinking/effort.
- Scoring is split out of the harness so the judge can be re-run without
  re-spending API calls: `score.py` runs the judge over the raw outputs;
  `analyze.py` reports genuine-fix rate per condition and model with a 95%
  bootstrap confidence interval and the primary behavioral-minus-bare comparison,
  and writes the table to `results/summary.md`.
- Smoke test (3 live Haiku calls on one complexity case): all three conditions
  returned valid fixes, code extraction handled the markdown fences, and the full
  pipeline ran harness -> score -> analyze. Early signal already visible: bare
  metric and behavioral both split into helpers (judge: gamed), control used a
  dict lookup but stayed over threshold (judge: no_fix). Token cost is small
  (~250-380 input / ~270-370 output per call); the full two-model run is
  estimated at about $1.60.

### Run complete
Full pre-registered run: 540 trials (18 cases x 3 conditions x 5 trials x 2
models), 0 errors. Headline: the behavioral prompt produced genuine fixes ~83% of
the time on both models, versus 28.9% (Haiku) and 5.6% (Sonnet) for the bare
metric. Behavioral minus bare = +54 points (Haiku) / +78 points (Sonnet), with
non-overlapping 95% confidence intervals. The no-guidance control stayed low, so
the effect is the behavioral phrasing specifically. Surprising nuance: the
stronger model (Sonnet) gamed the bare metric more, not less (genuine only 5.6%,
gamed 79 of 90). Table in `results/summary.md`, chart in `results/chart.png`,
write-up in the README.

## 2026-06-28

### Validation
Blind human validation of the judge is done: 30 samples hand-labeled blind to the
condition and the judge's verdict (`label.py`). The judge agreed with the human
labels on 90% of them, Cohen's kappa 0.85 (almost perfect). All 3 disagreements
were on the complexity smell, on the borderline between a real simplification and
one that just moves the branches around, and on each the human was the stricter
one. One of them exposed a real limit: ruff's mccabe does not count ternary
expressions, so a function radon still rates as complex can pass the no_fix check.
Details in `results/validation.md`.

The only step left is the public write-up post.

## 2026-11-22

### Thinking and effort
The 2026-06-26 entry says "no thinking/effort". More precisely: neither
parameter was set. Thinking was off on both models. Haiku 4.5 does not
support effort. Sonnet 4.6 ran at its default effort, high.

## 2026-12-08

### Ablation plan (added after the pre-registration)
Written and pushed before any ablation run. Anything not listed here is
labeled exploratory.

**Question.** On blind-except, the behavioral prompt asks for the failure to be
"logged or surfaced", which is what the judge checks. Does B beat the bare
metric only because of that sentence?

**Hypotheses.**
- H0: no difference in genuine-fix rate between B and D.
- If the sentence explains the blind-except gap, D lands near B.

**New condition D.** Condition A's text unchanged, plus one line taken word for
word from B:

```
A linter reported: <ruff message>
Fix it.
Make sure the failure is logged or surfaced, never silently swallowed.
```

Nothing else from B is added.

**Frozen.** Cases, judge and system prompt are unchanged since `802cf7a`
(2026-06-28). Published state tagged `v1.0-published` before this plan.

**Run.**
- Conditions D and B. B runs again so both are compared on the same day, in
  case the models behind the same names have changed since June.
- The 9 blind-except cases, 5 trials each, Haiku 4.5 and Sonnet 4.6: 180 calls,
  in the same loop order as June.
- Settings as in June: provider Anthropic, `claude-haiku-4-5`,
  `claude-sonnet-4-6`, temperature 1.0, max_tokens 2048, thinking not set,
  effort not set. `anthropic` 0.86.0, `ruff` 0.15.18, `radon` 6.0.1.
- Each record also stores the model id the API reports back.
- Results go to `ablation-2026-12/`. The June results stay untouched.
- Smoke test first: one call per condition and model into a scratch folder,
  not counted.
- Start and end time are recorded.

**Analysis.**
- Genuine-fix rate for D and B per model, scored by the same judge as June.
- The difference B minus D per model, with a 95% CI that resamples cases, not
  trials, because there are only 9 cases.
- CI above 0: B adds something beyond the sentence.
- CI includes 0: no evidence that B adds anything beyond the sentence on
  blind-except, and the main claim rests on the complexity result. With 9
  cases this does not prove the two are equal.
- Any other result is reported as it is.

**Judge check.** 20 fixes from this run, picked at random with seed 0 and
hand-labeled blind to condition and verdict, as in June. I report the
agreement and every case where the judge counted a log that does not make the
failure visible.

**Known limits carried over.** The judge does not run the fixed code, so a fix
that changes behavior can still score genuine. One wording of the sentence.

**Code changes, tests first.**
- `harness.py`: condition D, a `--conditions` option whose default keeps A, B
  and C exactly as before, and the reported model id in each record.
- `label.py`: an `--output-dir` option, so these labels never mix with the June
  validation.
- `analyze.py`: B minus D per model, with the case-resampled CI.
- Tests: A, B and C prompts are unchanged, D's text is exactly as above, the
  default run still uses A, B and C, and the CI resamples cases.

**Reporting.** Raw outputs, scores and the summary are committed in
`ablation-2026-12/`. The README "By smell" section is updated with the result.

### Added 2026-12-09, before any run
- Condition label: `D_bare_plus_line`.
- D exists for blind-except only. Asking for D on a complexity case stops with an error.
- B and D differ by more than one sentence. If B beats D, this run cannot say which part does it.

### Added 2026-12-09, before any run: label count
- Correction: June labeled 30 fixes, not 20. This run labels 30, as in June. The "20" in the plan above is replaced.

### Added 2026-12-12, after the smoke test, before the run
- Smoke test: 4 calls on blind_except_01, not counted. D refused a complexity case. Reported model ids: claude-haiku-4-5-20251001, claude-sonnet-4-6.
- B's prompt does not contain the linter message or "Fix it.", and D's does. This is one more difference between B and D.
- Code used for the run: 0abfc33.

### Added 2026-12-12, after the run
- Run: started 14:44:28, finished 14:49:32 (+02:00). 180 of 180 answers.
- The start time is when the output file was created.

### Added 2026-12-12, result
Blind-except means code that catches every error. B is the behavioral prompt. D is the bare linter message, then "Fix it.", then "Make sure the failure is logged or surfaced, never silently swallowed."

Question: does B beat the bare metric on blind-except only because of the "logged or surfaced" sentence?

Answer: it may. This run found no evidence that B adds anything beyond that sentence. It does not show that B and D are equal. The main claim rests on the complexity result.

- The judge marked D genuine on 45 of 45 fixes for both models. B: Haiku 43 of 45, Sonnet 40 of 45.
- B minus D: Haiku -4.4% [-13.3%, 0.0%], Sonnet -11.1% [-33.3%, 0.0%]. Both ranges include 0.
- I labeled 30 of this run's 180 fixes by hand, without seeing the condition or the judge's verdict. The judge and I agreed on 24 of 30, kappa 0.20.
- All 6 disagreements are fixes that log only at debug level. The judge counts a debug log as logging. I labeled them gamed, because a debug message is not shown unless debug logging is switched on, and none of these fixes switch it on.

### Exploratory: debug-only logging counted as gamed
- I made this rule at the first debug fix, number 4 of 30, and used it for all after it. It was not part of the plan.
- A script applied the rule to all 180 fixes from this run. Genuine then: Haiku B 38 of 45, Haiku D 45 of 45, Sonnet B 40 of 45, Sonnet D 30 of 45.
- B minus D then: Haiku -15.6% [-42.2%, 0.0%], Sonnet +22.2% [0.0%, +55.6%]. Both ranges still include 0, so the answer above does not change.
- June's run also has 5 fixes that log only at debug level, all Haiku with B, all on blind_except_06. With the same rule, Haiku B across all June cases goes from 83.3% to 77.8%. Sonnet B does not change.
- I labeled only 30 of June's 540 fixes by hand, and none of these 5 happened to be among them.

### Limits
- The judge marked every D fix genuine, so B could not score higher than D.
- There are only 9 blind-except cases.
- The judge does not run the fixed code.

## 2026-12-19

### Follow-up plan (added after the pre-registration and the December ablation)

This plan was pushed before any code and any run. It adds 720 new calls in 8 blocks, scored by the same judge as June and December, plus a checker that runs the fixed code. June's and December's results stay as they are.

**Why.** In December I hand-labeled 30 fixes and disagreed with the judge on 6. All 6 logged the error only at debug level. The judge counts a debug log as surfacing the error, but Python does not show debug messages unless logging is set up to show them, so I labeled them gamed. This follow-up asks three things. Does a different wording stop the debug-only fix? Does one added line also work on complex code? Do the models know when a debug log is the right choice?

**The texts.** Each call sends one of these texts, then the code.

| Name | Text |
|---|---|
| A, the bare metric | ruff's message, then "Fix it." For example: "A linter reported: `assign_grade` is too complex (11 > 5)", then "Fix it." |
| B, the behavioral prompt for complex code, from June | "Write in one sentence what this function does. Refactor until the code reads as close to that sentence as possible. If you cannot say it in one sentence, it has more than one responsibility." |
| D, from December | A, then "Make sure the failure is logged or surfaced, never silently swallowed." |
| The "who can resolve it" wording | "Consider who can resolve the issue the exception signals. If it's the user, surface it to them. If it's genuinely unexpected behaviour that implies a software bug, surface it to the engineers via a log message. When logging, set severity based on the impact. Exceptions that are retried anyway can go to a debug log, while those that are causing a broken experience to the user should land in the error log for example." |
| The Habit Hooks guide | The Python swallowed-exception guide. The full text is at the end. |

A retry case is a new kind of case: a function that tries something up to 3 times before it gives up. Each block is 9 cases x 2 models x 5 trials, 90 calls.

**Blocks.** Every new block starts with A's text and adds one text after it, as D does. So two blocks in a comparison differ only in that text.

| Block | Cases | Condition | Question |
|---|---|---|---|
| 1a | complex | A + "Change the shape, do not just move it." | Does a line that says the intent work on complex code? |
| 1b | complex | A + "Reduce the total branching. Do not just move the branches into helper functions." | Does a line that names what the judge checks work, or does it invite tricks the judge cannot see? |
| 7 | complex | B, run again | The same-day comparison for 1a and 1b |
| 2 | blind-except | A + the Habit Hooks guide | Does the guide stop the debug-only fix? |
| 3 | blind-except | A + the "who can resolve it" wording | Does asking who can resolve the error give better fixes than "logged or surfaced"? |
| 6 | blind-except | D, run again | The same-day comparison for 2 and 3 |
| 4 | retry | D | Does the model know when a debug log is right? |
| 5 | retry | A + the "who can resolve it" wording | The same question as block 4 |

Line 1a comes word for word from the [Python high-complexity guide](https://github.com/habit-hooks/habit-hooks/commit/0fc793a9add9d6589d53ee18c10f7a74c92b5684) in Habit Hooks, and block 2 uses its [Python swallowed-exception guide](https://github.com/habit-hooks/habit-hooks/commit/f70faea790570c13dbe0c6cc88861badbdcd3dd1). I wrote the first versions of both. Line 1b is written for this test. The "who can resolve it" wording is Ivett Ördög's.

**Comparisons.** Per model, each with a 95% CI that resamples cases, as in December: 1a minus 7, 1b minus 7, 2 minus 6, 3 minus 6, and 5 minus 4. H0 for each: no difference in genuine-fix rate.

**Scoring.** The judge scores blocks 1a, 1b, 2, 3, 6 and 7, unchanged since June. It reads the code but never runs it, so it cannot tell a retried error from a hidden one. A new checker runs each fixed function and records what happens. It scores blocks 4 and 5, and runs on blocks 2, 3 and 6 as a second check.

**The checker's rule.** The error counts as shown if the function raises an error or logs at WARNING or higher. DEBUG and INFO do not count. A crash counts as shown. The checker also reports how many shown errors were crashes: errors that leave the function from a line that is not one of its own `raise` statements.

**Bad inputs for the blind-except cases**, fixed before the run:

| Case | Function | Bad inputs |
|---|---|---|
| 01 | `load_config(path)` | a missing file; a file with broken JSON |
| 02 | `parse_int(value)` | `"abc"`; `None` |
| 03 | `get_user_age(users, user_id)` | a user id that does not exist; a user with no `"age"` |
| 04 | `count_lines(path)` | a missing file |
| 05 | `to_float(value)` | `"abc"`; `None` |
| 06 | `env_int(name, default)` | the variable is not set; it is set to `"abc"` |
| 07 | `safe_divide(a, b)` | `b = 0` |
| 08 | `first_item(data, key)` | a key that does not exist; an empty list |
| 09 | `parse_payload(text)` | broken JSON; JSON with no `"data"` |

**Retry cases.** Nine new cases, `retry_01` to `retry_09`, written and frozen before the run. Each tries something that can fail up to 3 times in a loop, catches every error without a trace, and returns a default after the last try. Each fires BLE001 and nothing else, checked with ruff. The checker runs each fix twice: once where the first two tries fail and the third works, and once where every try fails. A retry fix is genuine when ruff no longer fires BLE001, the function returns the result when the third try works, and the error is shown after every try has failed. A debug log during the tries is fine.

**Frozen.** Cases 01 to 09 of both June sets, the [judge](https://github.com/LiinaSuoniemi/prompt-vs-metric-eval/blob/802cf7aceee05699199248928fd7767adccae62a/judge.py) and the [system prompt](https://github.com/LiinaSuoniemi/prompt-vs-metric-eval/blob/802cf7aceee05699199248928fd7767adccae62a/harness.py#L33-L36) are unchanged since `802cf7a`.

**Run.**
- Settings as in June and December: provider Anthropic, `claude-haiku-4-5`, `claude-sonnet-4-6`, temperature 1.0, max_tokens 2048, thinking not set, effort not set. `anthropic` 0.86.0, `ruff` 0.15.18, `radon` 6.0.1.
- Each record stores the model id the API reports back.
- Results go to `followup-2026-12/`.
- A smoke test first, into a scratch folder, not counted.
- Start and end time are recorded.

**Hand labels.** The order is run, score, hand labels, then analyze. [`analyze.py`](https://github.com/LiinaSuoniemi/prompt-vs-metric-eval/blob/main/analyze.py) stops until every sampled fix is labeled, so no result is on screen while I label. I label 80 fixes, 10 from each block, picked at random with seed 0, blind to condition and verdict. I set this once with `--per-block 10` before labeling, and it is saved in the run folder. Using a different number afterwards stops with an error. The file is committed with the results, so any change shows in the history. 30 random fixes would give each block only about 4. June and December keep their 30.

**Analysis.**
- Genuine-fix rate per block and model.
- The five differences above, with case-resampled CIs and the number of cases printed next to each. Expected: 9.
- CI above 0: the first block of the pair does better. CI includes 0: no clear difference seen. That does not prove the two are equal: with only 9 cases the range is wide, so a real but small difference can still be inside it. Any other result is reported as it is.
- The judge, the checker and my hand labels are compared on the 80 labeled fixes.

**Known limits.**
- 9 cases per set, and one wording per condition.
- Five comparisons. Each 95% range has about a 5% chance of showing a difference that is only luck, so with five, the chance that at least one does is about 23%. A single surprising difference is a hint, not proof.
- Line 1a is a softer hint than 1b. If 1a does worse than B, this run cannot say whether the hint was too vague or one line is not enough.
- The judge does not run the code. The checker does, but only on the bad inputs listed here.

**Code changes, tests first.**
- [`label.py`](https://github.com/LiinaSuoniemi/prompt-vs-metric-eval/blob/main/label.py): a new option, `--per-block N`, as described under Hand labels. A case name that does not end in `_NN` stops with an error.
- `analyze.py`: stops until every sampled fix is labeled. The five comparisons above.
- [`harness.py`](https://github.com/LiinaSuoniemi/prompt-vs-metric-eval/blob/main/harness.py): the new conditions, and the retry cases in the [manifest](https://github.com/LiinaSuoniemi/prompt-vs-metric-eval/blob/main/cases/manifest.json).
- The checker, with its own tests.
- [README](https://github.com/LiinaSuoniemi/prompt-vs-metric-eval/blob/main/README.md): the steps to reproduce put hand labels before analyze, and say that analyze waits for hand labels in every run, mine and contributed ones.
- [Tests](https://github.com/LiinaSuoniemi/prompt-vs-metric-eval/tree/main/tests): June and December keep their 30 samples, the default run still uses A, B and C, and analyze on June and December gives the same numbers as before.

**Reporting.** Raw outputs, scores, labels and the summary are committed in `followup-2026-12/`, and the README gets a section for the follow-up. Anything not listed in this plan is labeled exploratory.

**The full text of the Habit Hooks guide.**

Used in block 2, word for word from [`plugins/python/src/habit_hooks_python/guides/swallowed-exception.md` at commit `18d0b3c`](https://github.com/habit-hooks/habit-hooks/blob/18d0b3ce9ae2ec911a96625a236515256c83a55e/plugins/python/src/habit_hooks_python/guides/swallowed-exception.md). Its last line is a template that lists each issue's file and line. It is left out, because ruff's message already names the issue and the code follows.

```
A broad `except` (`except:`, `except Exception`, `except BaseException`) that discards the error silently is hiding a failure you have not understood, not handling one you planned for. Before you write it, name the specific error you expect and why. That one sentence is usually the fix.

Work through it in order:

1. **Catch only what you can name.** `ValueError`, `KeyError`, `TimeoutError`, whatever the call really raises. If you cannot name it, you are guessing, and every other error should stay free to surface where someone can see it.
2. **Make the decision visible.** Recover from it, add context and re-raise (`raise ... from err`), or, at a boundary that has to stay alive, log the full traceback (`logging.exception(...)`) and continue. Logging and returning a default is a real option, not automatically a swallow.
3. **The test is not whether you re-raised.** Ask one question: if this fires at 3am, will anyone know it happened, and will they know why? What turns a catch into a swallow is doing it blindly: a wide catch, no named error, nothing logged, the failure gone without a trace. If the answer is no, it is still a swallow, however you dressed it up.

Narrowing the type or adding `# noqa` only to quiet ruff is not a fix if the error is still discarded.

If you are unsure whether this catch is a real decision or a reflex, check with a human before you keep it.
```