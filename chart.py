"""
Draws the headline chart: genuine-fix rate per guidance condition, grouped by
model, with 95% bootstrap CI error bars. Saves <output-dir>/chart.png.

Usage:
    python chart.py
    python chart.py --output-dir others-gemini --compare results
"""
import argparse
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from analyze import bootstrap_ci, load_scored_records, resolve_output_dir  # noqa: E402

ROOT = Path(__file__).resolve().parent
SCORED = ROOT / "results" / "scored.jsonl"
CHART = ROOT / "results" / "chart.png"

COND_ORDER = ["A_bare", "B_behavioral", "C_control"]
COND_LABELS = {"A_bare": "bare metric", "B_behavioral": "behavioral prompt", "C_control": "control"}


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
    chart_path = out_dir / "chart.png"
    input_dirs = [resolve_output_dir(d) for d in args.compare] + [out_dir]
    records = load_scored_records(input_dirs)

    groups = defaultdict(list)
    for r in records:
        groups[(r["model"], r["condition"])].append(r["verdict"])
    models = sorted({m for m, _ in groups})

    fig_w = min(24.0, max(8.0, 0.9 * len(models) + 4.0)) if len(models) > 6 else max(8.0, 2.2 * len(models) + 3.0)
    fig_h = max(5.0, 0.28 * len(models) + 2.0) if len(models) > 10 else 5.0
    fig, ax = plt.subplots(figsize=(fig_w, fig_h))
    width = 0.8 / max(len(models), 1)
    xs = range(len(COND_ORDER))

    for i, model in enumerate(models):
        rates, lo_err, hi_err = [], [], []
        for cond in COND_ORDER:
            ind = [1 if v == "genuine" else 0 for v in groups.get((model, cond), [])]
            rate = sum(ind) / len(ind) if ind else 0.0
            lo, hi = bootstrap_ci(ind)
            rates.append(rate * 100)
            lo_err.append((rate - lo) * 100)
            hi_err.append((hi - rate) * 100)
        positions = [x + i * width for x in xs]
        ax.bar(positions, rates, width, yerr=[lo_err, hi_err], capsize=4 if len(models) <= 8 else 2, label=model)

    ax.set_xticks([x + width * (len(models) - 1) / 2 for x in xs])
    ax.set_xticklabels([COND_LABELS[c] for c in COND_ORDER])
    ax.set_ylabel("genuine fixes (%)")
    ax.set_ylim(0, 100)
    ax.set_title("Genuine-fix rate by guidance and model (95% CI)")
    if len(models) > 6:
        ax.legend(title="model", bbox_to_anchor=(1.02, 1), loc="upper left", fontsize="small")
    else:
        ax.legend(title="model")
    fig.tight_layout()
    fig.savefig(chart_path, dpi=150)
    print(f"Wrote {chart_path}")


if __name__ == "__main__":
    main()
