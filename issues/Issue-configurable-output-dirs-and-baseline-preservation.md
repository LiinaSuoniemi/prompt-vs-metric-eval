# Issue: Configurable Output Directories and Baseline Benchmark Preservation

- **GitHub Issue:** 
- **Status:** IMPLEMENTED

---

## Layman's Intro to Reason

In scientific benchmarking, baseline results must remain immutable and locked in version control. The original evaluation hardcoded all output file paths directly to `results/` (`results/raw.jsonl`, `results/scored.jsonl`, `results/summary.md`, and `results/chart.png`). Running any new model or trial risked overwriting the baseline numbers that established the original published findings.

By making the output directory configurable via a command-line flag across all analysis scripts and adding side-by-side comparison capabilities, new experiments can be conducted cleanly in separate directories while still rendering unified comparative charts.

---

## Evaluation

1. **Immutability of Frozen Artifacts:**
   The pre-registered baseline committed under `results/` must not experience git modifications or drift during secondary runs.
2. **Unified Comparative Reporting:**
   New model outputs written to external folders (e.g., `others-agy-all/`) must be able to be analyzed in direct comparison with the baseline without physically merging the data files.
3. **Responsive Chart Visualization:**
   Visualizing 10+ models simultaneously on a single bar chart requires dynamic scaling of figure dimensions, adjusted bar widths, and moving legends outside the chart area to maintain readability.

---

## Implementation Details

The implementation was applied across `harness.py`, `score.py`, `analyze.py`, and `chart.py`:

1. **`--output-dir` CLI Flag:**
   Added `--output-dir` (defaulting to `results`) across all 4 pipeline scripts.
2. **Multi-Directory Aggregation (`--compare`):**
   Added `--compare` flag to `analyze.py` and `chart.py` allowing operators to specify multiple directories (e.g., `--output-dir others-agy-all --compare results`). Records are deduplicated by file path and merged in-memory.
3. **Dynamic Plot Styling:**
   Updated `chart.py` to automatically adjust canvas width (`fig_w = min(24.0, max(8.0, 0.9 * len(models) + 4.0))`) and position the legend outside the axis box when more than 6 models are compared.
