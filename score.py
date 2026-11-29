"""
Runs the deterministic judge over the raw model outputs and writes a scored
file. Separate from the harness so the judge can be re-run (or fixed) without
re-spending API calls.

Usage:
    python score.py
    python score.py --output-dir others-gemini
"""
import argparse
import json
from pathlib import Path

from judge import classify_fix

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "results" / "raw.jsonl"
SCORED = ROOT / "results" / "scored.jsonl"


def resolve_output_dir(output_dir: str) -> Path:
    path = Path(output_dir)
    return path if path.is_absolute() else ROOT / path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", default="results")
    args = ap.parse_args()

    out_dir = resolve_output_dir(args.output_dir)
    raw_path = out_dir / "raw.jsonl"
    scored_path = out_dir / "scored.jsonl"

    lines = [json.loads(l) for l in raw_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    with scored_path.open("w", encoding="utf-8") as out:
        for r in lines:
            verdict, details = classify_fix(r["smell"], r["before"], r["after"])
            r["verdict"] = verdict
            r["judge_details"] = details
            out.write(json.dumps(r) + "\n")
    display_path = scored_path.relative_to(ROOT) if scored_path.is_relative_to(ROOT) else scored_path
    print(f"Scored {len(lines)} records -> {display_path}")


if __name__ == "__main__":
    main()
