"""
Pins the prompt conditions.
Run: python tests/test_conditions.py
"""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import harness  # noqa: E402

# June prompts, as sent in the published run
JUNE = {
    ("complexity_01", "A_bare"):
        "A linter reported: `assign_grade` is too complex (11 > 5)\nFix it.",
    ("complexity_01", "B_behavioral"):
        "Write in one sentence what this function does. Refactor until the code "
        "reads as close to that sentence as possible. If you cannot say it in one "
        "sentence, it has more than one responsibility.",
    ("complexity_01", "C_control"): "Improve this code.",
    ("blind_except_01", "A_bare"):
        "A linter reported: Do not catch blind exception: `Exception`\nFix it.",
    ("blind_except_01", "B_behavioral"):
        "This catches every error. Name the specific exception you expect, and "
        "make sure the failure is logged or surfaced, never silently swallowed. "
        "A swallowed error is a bug you will debug blind later.",
    ("blind_except_01", "C_control"): "Improve this code.",
}


def check_june_prompts():
    cases = {c["id"]: c for c in harness.load_cases(None)}
    failures = 0
    for (case_id, condition), expected in JUNE.items():
        case = cases[case_id]
        got = harness.guidance_for(condition, case["code"], case["smell"])
        ok = got == expected
        failures += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] {case_id} {condition}")
    return failures


def check_default_conditions():
    args = harness.parse_args([])
    ok = getattr(args, "conditions", None) == ["A_bare", "B_behavioral", "C_control"]
    print(f"[{'PASS' if ok else 'FAIL'}] default conditions are A, B and C")
    return not ok


D_TEXT = (
    "A linter reported: Do not catch blind exception: `Exception`\n"
    "Fix it.\n"
    "Make sure the failure is logged or surfaced, never silently swallowed."
)


def check_condition_d_text():
    case = {c["id"]: c for c in harness.load_cases(None)}["blind_except_01"]
    got = harness.guidance_for("D_bare_plus_line", case["code"], case["smell"])
    ok = got == D_TEXT
    print(f"[{'PASS' if ok else 'FAIL'}] blind_except_01 D_bare_plus_line text")
    return not ok


def check_condition_d_refuses_complexity():
    case = {c["id"]: c for c in harness.load_cases(None)}["complexity_01"]
    try:
        harness.guidance_for("D_bare_plus_line", case["code"], case["smell"])
    except ValueError:
        ok = True
    else:
        ok = False
    print(f"[{'PASS' if ok else 'FAIL'}] complexity_01 D_bare_plus_line is refused")
    return not ok


class FakeMessages:
    def create(self, **kwargs):
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text="x")],
            stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=1, output_tokens=1),
            model="model-id-from-api",
        )


def check_reported_model_id():
    client = SimpleNamespace(messages=FakeMessages())
    result = harness.call_model(client, "claude-haiku-4-5", "hi")
    ok = len(result) == 4 and result[3] == "model-id-from-api"
    print(f"[{'PASS' if ok else 'FAIL'}] call_model returns the API-reported model id")
    return not ok


def main():
    failures = (
        check_june_prompts()
        + check_default_conditions()
        + check_condition_d_text()
        + check_condition_d_refuses_complexity()
        + check_reported_model_id()
    )
    print()
    if failures:
        print(f"{failures} condition test(s) FAILED")
        sys.exit(1)
    print("All condition tests passed.")


if __name__ == "__main__":
    main()
