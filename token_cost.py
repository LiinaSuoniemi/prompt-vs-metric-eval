"""Token-cost domain models, analyzer, and text formatter.

Structured with frozen dataclasses and cohesive classes so these types can
later move cleanly into domain/ and use_cases/ modules without rewriting logic.
Monetary/USD pricing is intentionally excluded; see ROADMAP_TOKEN_COST.md.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import statistics

DEFAULT_CONDITIONS = ("A_bare", "B_behavioral", "C_control", "D_bare_plus_line")


@dataclass(frozen=True)
class TokenCellStats:
    model: str
    condition: str
    n: int
    genuine: int
    genuine_rate: float
    mean_tokens_per_run: float
    mean_input_tokens: float
    mean_cache_read_tokens: float
    mean_output_tokens: float
    mean_thoughts_tokens: float
    tokens_per_genuine_fix: float | None
    flagged_runs: int


@dataclass(frozen=True)
class ModelTokenRow:
    index: int
    model: str
    cells: dict[str, TokenCellStats]
    flagged_runs: int
    total_runs: int
    input_uncertain: bool
    b_to_a_ratio: float | None


@dataclass(frozen=True)
class TokenCostReport:
    rows: list[ModelTokenRow]
    conditions: tuple[str, ...]


def _int_field(record: dict, key: str) -> int:
    return int(record.get(key) or 0)


def _prompt_tokens(record: dict) -> int:
    # input_tokens excludes cache_read_tokens; together they equal full prompt size.
    return _int_field(record, "input_tokens") + _int_field(record, "cache_read_tokens")


def _normal_prompt_size(model_records: list[dict]) -> float:
    cached_prompts = [
        _prompt_tokens(r) for r in model_records if _int_field(r, "cache_read_tokens") > 0
    ]
    sample = cached_prompts if cached_prompts else [_prompt_tokens(r) for r in model_records]
    return float(statistics.median(sample)) if sample else 0.0


def _is_flagged_run(record: dict, normal_prompt: float) -> bool:
    if _int_field(record, "cache_read_tokens") > 0 or normal_prompt <= 0:
        return False
    return _prompt_tokens(record) < 0.5 * normal_prompt


def _ordered_conditions(present: set[str]) -> tuple[str, ...]:
    ordered = [c for c in DEFAULT_CONDITIONS if c in present]
    extras = sorted(c for c in present if c not in DEFAULT_CONDITIONS)
    return tuple(ordered + extras)


def _build_cell_stats(
    model: str,
    condition: str,
    cell_records: list[dict],
    normal_prompt: float,
) -> TokenCellStats:
    n = len(cell_records)
    genuine = sum(1 for r in cell_records if r.get("verdict") == "genuine")
    sum_in = sum(_int_field(r, "input_tokens") for r in cell_records)
    sum_cache = sum(_int_field(r, "cache_read_tokens") for r in cell_records)
    sum_out = sum(_int_field(r, "output_tokens") for r in cell_records)
    sum_thoughts = sum(_int_field(r, "thoughts_tokens") for r in cell_records)
    # output_tokens already includes thoughts_tokens; do not double-count thoughts.
    sum_total = sum_in + sum_cache + sum_out
    flagged = sum(1 for r in cell_records if _is_flagged_run(r, normal_prompt))
    return TokenCellStats(
        model=model,
        condition=condition,
        n=n,
        genuine=genuine,
        genuine_rate=genuine / n if n else 0.0,
        mean_tokens_per_run=sum_total / n if n else 0.0,
        mean_input_tokens=sum_in / n if n else 0.0,
        mean_cache_read_tokens=sum_cache / n if n else 0.0,
        mean_output_tokens=sum_out / n if n else 0.0,
        mean_thoughts_tokens=sum_thoughts / n if n else 0.0,
        tokens_per_genuine_fix=sum_total / genuine if genuine > 0 else None,
        flagged_runs=flagged,
    )


def _b_to_a_ratio(cells: dict[str, TokenCellStats]) -> float | None:
    cell_a = cells.get("A_bare")
    cell_b = cells.get("B_behavioral")
    if cell_a is None or cell_b is None:
        return None
    if not cell_a.tokens_per_genuine_fix or cell_b.tokens_per_genuine_fix is None:
        return None
    return cell_b.tokens_per_genuine_fix / cell_a.tokens_per_genuine_fix


class TokenCostAnalyzer:
    """Computes per-cell token spend, tokens per genuine fix, and cache flags."""

    def analyze(self, records: list[dict]) -> TokenCostReport:
        by_model: dict[str, list[dict]] = defaultdict(list)
        by_model_cond: dict[tuple[str, str], list[dict]] = defaultdict(list)
        conditions_seen: set[str] = set()

        for rec in records:
            model = rec["model"]
            cond = rec["condition"]
            by_model[model].append(rec)
            by_model_cond[(model, cond)].append(rec)
            conditions_seen.add(cond)

        conditions = _ordered_conditions(conditions_seen)
        rows: list[ModelTokenRow] = []

        for idx, model in enumerate(sorted(by_model), start=1):
            normal_prompt = _normal_prompt_size(by_model[model])
            cells: dict[str, TokenCellStats] = {}
            for cond in conditions:
                cell_recs = by_model_cond.get((model, cond))
                if not cell_recs:
                    continue
                cells[cond] = _build_cell_stats(model, cond, cell_recs, normal_prompt)

            flagged_total = sum(c.flagged_runs for c in cells.values())
            rows.append(
                ModelTokenRow(
                    index=idx,
                    model=model,
                    cells=cells,
                    flagged_runs=flagged_total,
                    total_runs=len(by_model[model]),
                    input_uncertain=flagged_total > 0,
                    b_to_a_ratio=_b_to_a_ratio(cells),
                )
            )

        return TokenCostReport(rows=rows, conditions=conditions)


def _fmt_tok(value: float | None) -> str:
    return f"{value:,.0f}" if value is not None else "-"


class TokenCostFormatter:
    """Formats a TokenCostReport as plain monospace lines for summary.md / stdout."""

    def format_lines(self, report: TokenCostReport) -> list[str]:
        if not report.rows:
            return []
        model_w = max(8, max(len(r.model) for r in report.rows))
        header = (
            f"{'model':{model_w}} {'condition':16} {'n':>3} {'tok/run':>9} "
            f"{'out/run':>8} {'tok/fix':>9} {'flag':>4}"
        )
        lines = [
            "Token cost (input + cache_read + output; output includes thoughts):",
            header,
            "-" * len(header),
        ]
        for row in report.rows:
            for cond in report.conditions:
                cell = row.cells.get(cond)
                if cell is None:
                    continue
                lines.append(self._format_cell(cell, model_w))

        lines.extend(self._format_ratios(report))
        lines.extend(self._format_flags(report))
        return lines

    def _format_cell(self, cell: TokenCellStats, model_w: int) -> str:
        return (
            f"{cell.model:{model_w}} {cell.condition:16} {cell.n:3} "
            f"{_fmt_tok(cell.mean_tokens_per_run):>9} "
            f"{_fmt_tok(cell.mean_output_tokens):>8} "
            f"{_fmt_tok(cell.tokens_per_genuine_fix):>9} "
            f"{cell.flagged_runs:4}"
        )

    def _format_ratios(self, report: TokenCostReport) -> list[str]:
        ratio_rows = [r for r in report.rows if r.b_to_a_ratio is not None]
        if not ratio_rows:
            return []
        lines = ["", "B / A tokens-per-genuine-fix ratio (lower favors behavioral B):"]
        for row in ratio_rows:
            lines.append(f"  {row.model}: {row.b_to_a_ratio:.2f}x")
        return lines

    def _format_flags(self, report: TokenCostReport) -> list[str]:
        flagged_rows = [r for r in report.rows if r.input_uncertain]
        if not flagged_rows:
            return []
        lines = [
            "",
            "Input uncertain (runs < 50% of normal prompt with no cache_read_tokens):",
        ]
        for row in flagged_rows:
            lines.append(f"  {row.model}: {row.flagged_runs}/{row.total_runs} runs flagged")
        return lines
