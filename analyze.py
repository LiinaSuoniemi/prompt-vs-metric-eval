"""
Aggregates the scored trials into the headline result: genuine-fix rate per
condition and model, with a 95% bootstrap confidence interval, and the primary
behavioral-minus-bare comparison.

Usage:
    python analyze.py
    python analyze.py --output-dir others-gemini --compare results
"""
import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from token_cost import TokenCostAnalyzer, TokenCostFormatter

ROOT = Path(__file__).resolve().parent
SCORED = ROOT / "results" / "scored.jsonl"
SUMMARY = ROOT / "results" / "summary.md"


def resolve_output_dir(output_dir: str) -> Path:
    path = Path(output_dir)
    return path if path.is_absolute() else ROOT / path


def load_scored_records(dirs: list[Path]) -> list[dict]:
    records = []
    seen: set[Path] = set()
    for d in dirs:
        scored_path = (d / "scored.jsonl").resolve()
        if scored_path in seen:
            continue
        seen.add(scored_path)
        for line in scored_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                r["run"] = scored_path.parent.name
                records.append(r)
    # Several folders: label each model with its folder
    if len(seen) > 1:
        for r in records:
            r["model"] = f'{r["model"]} ({r["run"]})'
    return records


def difference_ci(records, model, cond_x, cond_y, n=2000, seed=0):
    """Rate of cond_x minus cond_y, 95% bootstrap CI that resamples cases."""
    per_case = defaultdict(lambda: defaultdict(list))
    for r in records:
        if r["model"] == model and r["condition"] in (cond_x, cond_y):
            per_case[r["case_id"]][r["condition"]].append(
                1 if r["verdict"] == "genuine" else 0
            )
    for case, c in per_case.items():
        if not (c[cond_x] and c[cond_y]):
            raise ValueError(f"case {case} lacks {cond_x} or {cond_y}")
    diffs = [
        sum(c[cond_x]) / len(c[cond_x]) - sum(c[cond_y]) / len(c[cond_y])
        for c in per_case.values()
    ]
    rng = random.Random(seed)
    k = len(diffs)
    means = sorted(sum(diffs[rng.randrange(k)] for _ in range(k)) / k for _ in range(n))
    return sum(diffs) / k, means[int(0.025 * n)], means[int(0.975 * n)], k


def bootstrap_ci(indicators, n=2000, seed=0):
    """Percentile bootstrap 95% CI for the mean of a 0/1 list."""
    if not indicators:
        return 0.0, 0.0
    rng = random.Random(seed)
    k = len(indicators)
    props = sorted(sum(indicators[rng.randrange(k)] for _ in range(k)) / k for _ in range(n))
    return props[int(0.025 * n)], props[int(0.975 * n)]


def rate_line(model, cond, verdicts, model_w=8):
    n = len(verdicts)
    genuine = sum(v == "genuine" for v in verdicts)
    gamed = sum(v == "gamed" for v in verdicts)
    nofix = sum(v == "no_fix" for v in verdicts)
    ind = [1 if v == "genuine" else 0 for v in verdicts]
    lo, hi = bootstrap_ci(ind)
    rate = genuine / n if n else 0.0
    return (f"{model:{model_w}} {cond:14} {n:3} {genuine:8} {gamed:6} {nofix:7} "
            f"{rate:8.1%}  [{lo:5.1%}, {hi:5.1%}]")


def _append_token_section(lines: list[str], records: list[dict]) -> None:
    if not any("input_tokens" in r or "output_tokens" in r for r in records):
        return
    report = TokenCostAnalyzer().analyze(records)
    token_lines = TokenCostFormatter().format_lines(report)
    if token_lines:
        lines.append("")
        lines.extend(token_lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", default="results")
    ap.add_argument(
        "--compare",
        nargs="+",
        default=[],
        help="Additional result directories (e.g. results) to include alongside --output-dir.",
    )
    args = ap.parse_args()

    out_dir = resolve_output_dir(args.output_dir)
    summary_path = out_dir / "summary.md"
    input_dirs = [resolve_output_dir(d) for d in args.compare] + [out_dir]
    records = load_scored_records(input_dirs)

    groups = defaultdict(list)
    for r in records:
        groups[(r["model"], r["condition"])].append(r["verdict"])

    model_w = max(8, max((len(m) for m, _ in groups), default=8))
    header = (f"{'model':{model_w}} {'condition':14} {'n':>3} {'genuine':>8} {'gamed':>6} "
              f"{'no_fix':>7} {'%genuine':>9}  {'95% CI':>16}")
    lines = [header, "-" * len(header)]
    for key in sorted(groups):
        lines.append(rate_line(key[0], key[1], groups[key], model_w=model_w))

    lines.append("")
    lines.append("Primary comparison (genuine-fix rate, behavioral B minus bare A):")
    for model in sorted({m for m, _ in groups}):
        a = [1 if v == "genuine" else 0 for v in groups.get((model, "A_bare"), [])]
        b = [1 if v == "genuine" else 0 for v in groups.get((model, "B_behavioral"), [])]
        if a and b:
            lines.append(f"  {model}: {sum(b) / len(b) - sum(a) / len(a):+.1%}")

    if any(cond == "D_bare_plus_line" for _, cond in groups):
        lines.append("")
        lines.append("Ablation (genuine-fix rate, B minus D, 95% CI resampling cases):")
        for model in sorted({m for m, _ in groups}):
            diff, lo, hi, k = difference_ci(records, model, "B_behavioral", "D_bare_plus_line")
            lines.append(f"  {model}: {diff:+.1%}  [{lo:+.1%}, {hi:+.1%}]  ({k} cases)")

    _append_token_section(lines, records)

    for line in lines:
        print(line)
    summary_path.write_text("# Results\n\n```\n" + "\n".join(lines) + "\n```\n", encoding="utf-8")
    display_path = summary_path.relative_to(ROOT) if summary_path.is_relative_to(ROOT) else summary_path
    print(f"\nWrote {display_path}")


if __name__ == "__main__":
    main()
