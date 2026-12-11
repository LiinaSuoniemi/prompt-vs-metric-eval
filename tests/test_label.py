"""
Checks that label.py works on the folder it is given.
Run: python tests/test_label.py
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import label  # noqa: E402


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def check_label_uses_given_folder():
    june_report = label.ROOT / "results" / "validation.md"
    june_before = june_report.read_bytes()
    record = {
        "case_id": "c1", "condition": "A_bare", "model": "haiku", "trial": 0,
        "smell": "BLE001", "before": "x", "after": "y", "verdict": "genuine",
    }
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        write_jsonl(folder / "scored.jsonl", [record])
        write_jsonl(folder / "human_labels.jsonl",
                    [{"uid": label.record_uid(record), "human": "genuine"}])
        label.main(["--report", "--output-dir", tmp])
        wrote_here = (folder / "validation.md").exists()
    june_untouched = june_report.read_bytes() == june_before
    ok = wrote_here and june_untouched
    print(f"[{'PASS' if ok else 'FAIL'}] label.py reads and writes the folder it is given")
    return not ok


def main():
    failures = check_label_uses_given_folder()
    print()
    if failures:
        print("label test FAILED")
        sys.exit(1)
    print("Label test passed.")


if __name__ == "__main__":
    main()
