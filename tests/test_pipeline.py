"""Unit tests for Gemini provider routing, fallback, and --output-dir/--compare."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import analyze  # noqa: E402
import chart  # noqa: E402
import harness  # noqa: E402
import score  # noqa: E402


def test_models_include_claude_and_gemini():
    assert harness.MODELS["haiku"] == "claude-haiku-4-5"
    assert harness.MODELS["sonnet"] == "claude-sonnet-4-6"
    assert harness.MODELS["gemini-3.8-flash"] == "gemini-3.8-flash"
    assert harness.MODELS["gemini-4-carbon"] == "gemini-4-carbon"
    assert harness.GEMINI_FALLBACKS["gemini-4-carbon"] == "gemini-4-argon"
    assert harness.MODELS["agy-flash"] == "agy-cli:gemini-3.8-flash-low"
    assert harness.MODELS["agy-argon"] == "agy-cli:gemini-4-argon-low"
    assert harness.provider_for("agy-cli:gemini-3.8-flash-low") == "agy-cli"
    assert harness.provider_for("gemini-3.8-flash") == "gemini"
    assert harness.provider_for("claude-haiku-4-5") == "anthropic"
    assert harness._is_model_unavailable_error(RuntimeError("404 NOT_FOUND"))
    assert harness._is_model_unavailable_error(RuntimeError("429 RESOURCE_EXHAUSTED limit: 0"))
    expanded = harness._expand_models("agy-all")
    assert len(expanded) == len(harness.AGY_ALL_MODELS)
    assert expanded[0] == ("gemini-3.8-flash-low", "agy-cli:gemini-3.8-flash-low")
    assert expanded[-1] == ("gemini-4-neon-xhigh", "agy-cli:gemini-4-neon-xhigh")


def test_call_with_retries_recovers_after_transient_error(monkeypatch):
    calls = {"n": 0}

    def fake_call(client, model_id, user_prompt, timeout_s=None):
        calls["n"] += 1
        if calls["n"] < 2:
            raise subprocess.TimeoutExpired(cmd=["agy"], timeout=10)
        return "def f(): return 1", "SUCCESS", SimpleNamespace(input_tokens=1, output_tokens=1)

    monkeypatch.setattr(harness, "call_model", fake_call)
    monkeypatch.setattr(harness.time, "sleep", lambda _: None)
    text, stop, _usage = harness._call_with_retries(
        None, "agy-cli:gemini-3.8-flash-low", "Fix", timeout_s=10, retries=2
    )
    assert calls["n"] == 2
    assert text == "def f(): return 1"
    assert stop == "SUCCESS"


def test_call_model_routes_agy_cli_and_parses_json(monkeypatch):
    captured = {}

    def fake_run(cmd, *, cwd, capture_output, text, encoding, timeout):
        captured["cmd"] = cmd
        captured["cwd"] = cwd
        captured["timeout"] = timeout
        payload = json.dumps({
            "conversation_id": "abc",
            "status": "SUCCESS",
            "response": "```python\ndef f():\n    return 42\n```",
            "usage": {"input_tokens": 100, "output_tokens": 20, "thinking_tokens": 5},
        })
        return SimpleNamespace(
            returncode=0,
            stdout=f"warning: some notice\n{payload}\n",
            stderr="",
        )

    monkeypatch.setattr(harness.subprocess, "run", fake_run)
    text, stop, usage = harness.call_model(
        None, "agy-cli:gemini-3.8-flash-low", "Fix this", timeout_s=10
    )

    assert captured["cmd"][:2] == ["agy", "-p"]
    assert harness.SYSTEM in captured["cmd"][2]
    assert harness.AGY_NO_TOOLS_NOTE in captured["cmd"][2]
    assert "Fix this" in captured["cmd"][2]
    assert captured["cmd"][3:] == [
        "--model",
        "gemini-3.8-flash-low",
        "--output-format",
        "json",
        "--disable-slash-commands",
        "--mode",
        "plan",
    ]
    assert Path(captured["cwd"]) == harness.AGY_WORKDIR_ROOT / "gemini-3.8-flash-low"
    assert not Path(captured["cwd"]).is_relative_to(ROOT)
    assert captured["timeout"] == 10
    assert harness.extract_code(text) == "def f():\n    return 42"
    assert stop == "SUCCESS"
    assert usage.input_tokens == 100
    assert usage.output_tokens == 20
    assert usage.thoughts_tokens == 5


def test_call_model_agy_cli_nonzero_and_empty_raise_runtime_error(monkeypatch):
    def fake_run_err(cmd, **kwargs):
        return SimpleNamespace(returncode=2, stdout="", stderr="auth failed")

    monkeypatch.setattr(harness.subprocess, "run", fake_run_err)
    try:
        harness.call_model(None, "agy-cli:gemini-3.8-flash-low", "Fix this")
        assert False, "Expected RuntimeError"
    except RuntimeError as exc:
        assert "auth failed" in str(exc)

    def fake_run_empty(cmd, **kwargs):
        payload = json.dumps({
            "status": "SUCCESS",
            "response": "",
            "denied_actions": [{"action": "command", "display_name": "Bash"}],
        })
        return SimpleNamespace(returncode=0, stdout=payload, stderr="permission denied")

    monkeypatch.setattr(harness.subprocess, "run", fake_run_empty)
    try:
        harness.call_model(None, "agy-cli:gemini-3.8-flash-low", "Fix this")
        assert False, "Expected RuntimeError on empty response"
    except RuntimeError as exc:
        assert "empty response" in str(exc)
        assert "Bash" in str(exc)


def test_call_model_routes_gemini_without_thinking_budget():
    captured = {}

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            captured["model"] = model
            captured["contents"] = contents
            captured["config"] = config
            return SimpleNamespace(
                text="```python\ndef f():\n    return 1\n```",
                candidates=[SimpleNamespace(finish_reason=SimpleNamespace(value="STOP"))],
                usage_metadata=SimpleNamespace(
                    prompt_token_count=42,
                    candidates_token_count=17,
                    thoughts_token_count=0,
                ),
            )

    fake_client = SimpleNamespace(models=FakeModels())
    text, stop, usage = harness.call_model(fake_client, "gemini-4-carbon", "Fix this")

    assert captured["model"] == "gemini-4-carbon"
    assert captured["contents"] == "Fix this"
    assert captured["config"].system_instruction == harness.SYSTEM
    assert captured["config"].temperature == harness.TEMPERATURE
    assert captured["config"].max_output_tokens == harness.MAX_TOKENS
    assert getattr(captured["config"], "thinking_config", None) is None
    assert harness.extract_code(text) == "def f():\n    return 1"
    assert stop == "STOP"
    assert usage.input_tokens == 42
    assert usage.output_tokens == 17


def test_call_model_routes_anthropic():
    captured = {}

    class FakeMessages:
        def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text="def f(): return 2")],
                stop_reason="end_turn",
                usage=SimpleNamespace(input_tokens=10, output_tokens=5),
            )

    fake_client = SimpleNamespace(messages=FakeMessages())
    text, stop, usage = harness.call_model(fake_client, "claude-haiku-4-5", "Fix this")

    assert captured["model"] == "claude-haiku-4-5"
    assert captured["temperature"] == harness.TEMPERATURE
    assert captured["max_tokens"] == harness.MAX_TOKENS
    assert captured["system"] == harness.SYSTEM
    assert text == "def f(): return 2"
    assert stop == "end_turn"
    assert usage.input_tokens == 10
    assert usage.output_tokens == 5


def test_output_dir_and_compare_do_not_touch_results(tmp_path: Path):
    out_dir = tmp_path / "others-test"
    out_dir.mkdir()
    raw_records = [
        {
            "case_id": "blind_except_01",
            "smell": "BLE001",
            "condition": "A_bare",
            "model": "gemini-3.8-flash",
            "model_id": "gemini-3.8-flash",
            "trial": 0,
            "before": "def f():\n    try:\n        return 1\n    except Exception:\n        return 0\n",
            "after": "def f():\n    try:\n        return 1\n    except ValueError:\n        return 0\n",
        },
        {
            "case_id": "blind_except_01",
            "smell": "BLE001",
            "condition": "B_behavioral",
            "model": "gemini-3.8-flash",
            "model_id": "gemini-3.8-flash",
            "trial": 0,
            "before": "def f():\n    try:\n        return 1\n    except Exception:\n        return 0\n",
            "after": "def f():\n    try:\n        return 1\n    except ValueError:\n        raise\n",
        },
    ]
    (out_dir / "raw.jsonl").write_text(
        "\n".join(json.dumps(r) for r in raw_records) + "\n", encoding="utf-8"
    )

    subprocess.run(
        [sys.executable, str(ROOT / "score.py"), "--output-dir", str(out_dir)],
        check=True,
    )
    scored = [
        json.loads(line)
        for line in (out_dir / "scored.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert [r["verdict"] for r in scored] == ["gamed", "genuine"]

    subprocess.run(
        [
            sys.executable,
            str(ROOT / "analyze.py"),
            "--output-dir",
            str(out_dir),
            "--compare",
            "results",
        ],
        check=True,
    )
    summary = (out_dir / "summary.md").read_text(encoding="utf-8")
    assert "gemini-3.8-flash" in summary
    assert "haiku" in summary
    assert "sonnet" in summary

    subprocess.run(
        [
            sys.executable,
            str(ROOT / "chart.py"),
            "--output-dir",
            str(out_dir),
            "--compare",
            "results",
        ],
        check=True,
    )
    assert (out_dir / "chart.png").exists()
    assert (out_dir / "chart.png").stat().st_size > 0
