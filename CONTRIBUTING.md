# Contributing

Comment on an issue first and wait until it is assigned to you. Then open a pull
request with that one change.

AI-assisted pull requests are welcome. Read every line yourself before you open
one.

Keep the cases, judge, prompts, pre-registration and the committed runs
(`results/`, `ablation-2026-12/`) as they are.

A new run goes in its own folder with `--output-dir`, labelled as contributed.
Say which provider, exact model id, temperature (or "provider default"), max
tokens, thinking setting, SDK version and date you used. If you could not use the
same settings as in the README, say so.

If you add another provider, the Claude request must stay exactly the same, with
a test that shows it.

These should pass before you open the pull request:

```sh
python tests/test_judge.py
python tests/test_conditions.py
python tests/test_analyze.py
python tests/test_label.py
python -m ruff check --select C901 --exclude cases .
```
