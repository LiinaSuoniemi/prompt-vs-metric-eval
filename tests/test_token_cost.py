"""Tests for token-cost analysis, formatting, pricing, and PNG/HTML chart rendering."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from token_chart import HtmlTokenReportRenderer, MatplotlibTokenChartRenderer  # noqa: E402
from token_cost import TokenCostAnalyzer, TokenCostFormatter  # noqa: E402


def _rec(
    model: str,
    condition: str,
    verdict: str,
    inp: int,
    out: int,
    cache: int = 0,
    thoughts: int = 0,
) -> dict:
    return {
        "case_id": "complexity_01",
        "smell": "C901",
        "model": model,
        "condition": condition,
        "verdict": verdict,
        "input_tokens": inp,
        "output_tokens": out,
        "cache_read_tokens": cache,
        "thoughts_tokens": thoughts,
    }


def test_thoughts_not_double_counted_and_b_to_a_ratio():
    # total per run = input + cache_read + output = 1000 + 4000 + 1000 = 6000
    # thoughts_tokens (800) is already inside output_tokens (1000).
    records = [
        _rec("m1", "A_bare", "genuine", 1000, 1000, cache=4000, thoughts=800),
        _rec("m1", "A_bare", "gamed", 1000, 1000, cache=4000, thoughts=800),
        _rec("m1", "B_behavioral", "genuine", 1000, 1000, cache=4000, thoughts=800),
        _rec("m1", "B_behavioral", "genuine", 1000, 1000, cache=4000, thoughts=800),
    ]
    report = TokenCostAnalyzer().analyze(records)
    assert len(report.rows) == 1
    row = report.rows[0]
    assert not row.input_uncertain
    cell_a = row.cells["A_bare"]
    cell_b = row.cells["B_behavioral"]
    assert cell_a.mean_tokens_per_run == 6000.0
    assert cell_a.mean_thoughts_tokens == 800.0
    assert cell_a.tokens_per_genuine_fix == 12000.0
    assert cell_b.tokens_per_genuine_fix == 6000.0
    assert row.b_to_a_ratio == 0.5


def test_zero_genuine_yields_none_tokens_per_fix():
    records = [_rec("m1", "C_control", "gamed", 500, 200)]
    report = TokenCostAnalyzer().analyze(records)
    assert report.rows[0].cells["C_control"].tokens_per_genuine_fix is None
    assert report.rows[0].b_to_a_ratio is None


def test_cache_underreporting_flag():
    records = [
        # Normal cached runs: prompt = 10,000
        _rec("neon-low", "A_bare", "genuine", 2000, 200, cache=8000),
        _rec("neon-low", "A_bare", "genuine", 2000, 200, cache=8000),
        # Suspicious uncached run: prompt = 2,000 (< 50% of 10,000) with no cache_read_tokens
        _rec("neon-low", "B_behavioral", "genuine", 2000, 200, cache=0),
        # Clean model without missing cache
        _rec("haiku", "A_bare", "genuine", 500, 200, cache=0),
        _rec("haiku", "B_behavioral", "genuine", 550, 200, cache=0),
    ]
    report = TokenCostAnalyzer().analyze(records)
    by_model = {r.model: r for r in report.rows}
    assert by_model["neon-low"].input_uncertain is True
    assert by_model["neon-low"].flagged_runs == 1
    assert by_model["neon-low"].cells["B_behavioral"].flagged_runs == 1
    assert by_model["haiku"].input_uncertain is False
    assert by_model["haiku"].flagged_runs == 0


def test_formatter_outputs_table_ratios_and_flags():
    records = [
        _rec("haiku", "A_bare", "genuine", 1000, 400, cache=2000),
        _rec("haiku", "A_bare", "gamed", 1000, 400, cache=2000),
        _rec("haiku", "B_behavioral", "genuine", 1000, 400, cache=2000),
        _rec("haiku", "B_behavioral", "genuine", 1000, 400, cache=2000),
    ]
    report = TokenCostAnalyzer().analyze(records)
    text = "\n".join(TokenCostFormatter().format_lines(report))
    assert "tok/run" in text
    assert "tok/fix" in text
    assert "3,400" in text
    assert "6,800" in text
    assert "0.50x" in text
    assert "$" not in text


def test_renderers_write_png_and_html(tmp_path: Path):
    records = [
        _rec("alpha-low", "A_bare", "gamed", 2000, 200, cache=6000),
        _rec("alpha-low", "B_behavioral", "genuine", 2000, 200, cache=6000),
        _rec("beta-low", "A_bare", "genuine", 1000, 200, cache=0),
        _rec("beta-low", "B_behavioral", "genuine", 2000, 200, cache=8000),
    ]
    report = TokenCostAnalyzer().analyze(records)

    png_path = tmp_path / "token_chart.png"
    MatplotlibTokenChartRenderer().render(report, png_path)
    assert png_path.exists() and png_path.stat().st_size > 1000

    html_path = tmp_path / "token_report.html"
    HtmlTokenReportRenderer().render(report, html_path)
    html_text = html_path.read_text(encoding="utf-8")
    assert "alpha-low" in html_text
    assert "beta-low" in html_text
    assert "Chart.js" in html_text or "chart.umd.js" in html_text
    assert "shapeSvg" in html_text
    assert "<polygon" in html_text
    assert "<rect" in html_text
    assert "<circle" in html_text
    assert "Hollow: input uncertain" in html_text
    assert "Dashed: equal tokens per fix" in html_text
    assert "model-legend" in html_text
    assert "repeat(3" in html_text


def test_cli_analyze_and_token_chart_end_to_end(tmp_path: Path):
    out_dir = tmp_path / "run"
    out_dir.mkdir()
    records = [
        _rec("haiku", "A_bare", "gamed", 300, 200),
        _rec("haiku", "B_behavioral", "genuine", 300, 200),
        _rec("haiku", "C_control", "no_fix", 300, 150),
    ]
    (out_dir / "scored.jsonl").write_text(
        "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8"
    )

    subprocess.run(
        [sys.executable, str(ROOT / "analyze.py"), "--output-dir", str(out_dir)],
        check=True,
    )
    summary = (out_dir / "summary.md").read_text(encoding="utf-8")
    assert "Token cost" in summary
    assert "tok/fix" in summary

    subprocess.run(
        [sys.executable, str(ROOT / "token_chart.py"), "--output-dir", str(out_dir)],
        check=True,
    )
    assert (out_dir / "token_chart.png").stat().st_size > 1000
    assert (out_dir / "token_report.html").stat().st_size > 1000
