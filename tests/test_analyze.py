"""
Checks the B minus D comparison in analyze.py.
Run: python tests/test_analyze.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analyze  # noqa: E402


def records_for(condition, genuine_cases):
    return [
        {"case_id": case, "model": "haiku", "condition": condition,
         "verdict": "genuine" if case in genuine_cases else "gamed"}
        for case in ["c1", "c2", "c3", "c4"]
        for _ in range(5)
    ]


def check_ci_resamples_cases():
    records = (
        records_for("B_behavioral", {"c1", "c2"})
        + records_for("D_bare_plus_line", set())
    )
    diff, lo, hi, cases = analyze.difference_ci(
        records, "haiku", "B_behavioral", "D_bare_plus_line"
    )
    ok = abs(diff - 0.5) < 1e-9 and lo <= 0.0 and cases == 4
    print(f"[{'PASS' if ok else 'FAIL'}] B minus D interval resamples cases, not trials")
    return not ok


def check_missing_case_stops():
    records = (
        records_for("B_behavioral", {"c1", "c2"})
        + [r for r in records_for("D_bare_plus_line", set()) if r["case_id"] != "c4"]
    )
    try:
        analyze.difference_ci(records, "haiku", "B_behavioral", "D_bare_plus_line")
        ok = False
    except ValueError:
        ok = True
    print(f"[{'PASS' if ok else 'FAIL'}] a case missing B or D stops with an error")
    return not ok


def main():
    failures = check_ci_resamples_cases()
    failures = check_missing_case_stops() or failures
    print()
    if failures:
        print("analyze test FAILED")
        sys.exit(1)
    print("Analyze test passed.")


if __name__ == "__main__":
    main()