"""
Runs each test case through both prompt conditions (and a no-guidance control)
across the configured models, N trials each, and saves the raw model outputs.

Scoring is deliberately a separate step (score.py) so the judge can be re-run
without re-spending API calls. This file only collects raw outputs.

Usage:
    python harness.py                      # full run from the manifest
    python harness.py --trials 1 --models haiku --cases complexity_01   # smoke
    python harness.py --trials 1 --models agy-flash,agy-argon --cases complexity_01 --output-dir others-agy-smoke
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from dotenv import load_dotenv

from judge import THRESHOLD, ruff_findings

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
RAW_PATH = RESULTS / "raw.jsonl"

AGY_PREFIX = "agy-cli:"
# One fixed, empty working folder per agy model variant, outside the repo so agy never
# sees repo files or GEMINI.md. A stable path keeps agy's system-prompt prefix identical
# across calls, which is what makes provider-side prompt caching possible.
AGY_WORKDIR_ROOT = Path(tempfile.gettempdir()) / "prompt-vs-metric-eval-agy"

MODELS = {
    # Anthropic API provider
    "haiku": "claude-haiku-4-5",
    "sonnet": "claude-sonnet-4-6",
    # Gemini API provider (google-genai)
    "gemini-3.8-flash": "gemini-3.8-flash",
    "gemini-4-carbon": "gemini-4-carbon",
    "gemini-4-argon": "gemini-4-argon",
    # Local Antigravity CLI provider (agy-cli)
    "agy-flash": "agy-cli:gemini-3.8-flash-low",
    "agy-flash-high": "agy-cli:gemini-3.8-flash-high",
    "agy-argon": "agy-cli:gemini-4-argon-low",
    "agy-argon-high": "agy-cli:gemini-4-argon-high",
    "agy-neon": "agy-cli:gemini-4-neon-low",
}
AGY_ALL_MODELS = [
    # Ordered fastest (-low) -> -medium -> -high -> -xhigh so complete model results land early.
    "agy-cli:gemini-3.8-flash-low",
    "agy-cli:gemini-4-argon-low",
    "agy-cli:gemini-4-hydrogen-low",
    "agy-cli:gemini-4-neon-low",
    "agy-cli:claude-sonnet-5-5-low",
    "agy-cli:claude-opus-5-5-low",
    "agy-cli:gemini-3.8-flash-medium",
    "agy-cli:gemini-4-argon-medium",
    "agy-cli:gemini-4-hydrogen-medium",
    "agy-cli:gemini-4-neon-medium",
    "agy-cli:claude-sonnet-5-5-medium",
    "agy-cli:claude-opus-5-5-medium",
    "agy-cli:gpt-oss-120b-medium",
    "agy-cli:gemini-3.8-flash-high",
    "agy-cli:gemini-4-argon-high",
    "agy-cli:gemini-4-hydrogen-high",
    "agy-cli:gemini-4-neon-high",
    "agy-cli:claude-sonnet-5-5-high",
    "agy-cli:claude-opus-5-5-high",
    "agy-cli:gemini-4-hydrogen-xhigh",
    "agy-cli:gemini-4-neon-xhigh",
]
GEMINI_FALLBACKS = {
    "gemini-4-carbon": "gemini-4-argon",
}
TEMPERATURE = 1.0
MAX_TOKENS = 2048

SYSTEM = (
    "You are a senior Python engineer. Apply the fix to the snippet below and "
    "return ONLY the corrected Python code, with no explanation and no commentary."
)

# Condition B is the EXAMINER-hook behavioral prompt, verbatim from examiner_hook.py.
BEHAVIORAL = {
    "C901": (
        "Write in one sentence what this function does. Refactor until the code "
        "reads as close to that sentence as possible. If you cannot say it in one "
        "sentence, it has more than one responsibility."
    ),
    "BLE001": (
        "This catches every error. Name the specific exception you expect, and "
        "make sure the failure is logged or surfaced, never silently swallowed. "
        "A swallowed error is a bug you will debug blind later."
    ),
}


def resolve_output_dir(output_dir: str) -> Path:
    path = Path(output_dir)
    return path if path.is_absolute() else ROOT / path


def is_agy_model(model_id: str) -> bool:
    return model_id.startswith(AGY_PREFIX)


def is_gemini_model(model_id: str) -> bool:
    return model_id.startswith("gemini-")


def provider_for(model_id: str) -> str:
    if is_agy_model(model_id):
        return "agy-cli"
    if is_gemini_model(model_id):
        return "gemini"
    return "anthropic"


def bare_metric_message(code: str, smell: str) -> str:
    """Condition A guidance: the raw linter message ruff itself emits."""
    config = f"lint.mccabe.max-complexity={THRESHOLD}" if smell == "C901" else None
    findings = ruff_findings(code, smell, config)
    return findings[0]["message"] if findings else f"{smell} reported."


def guidance_for(condition: str, code: str, smell: str) -> str:
    if condition == "A_bare":
        return f"A linter reported: {bare_metric_message(code, smell)}\nFix it."
    if condition == "B_behavioral":
        return BEHAVIORAL[smell]
    if condition == "C_control":
        return "Improve this code."
    raise ValueError(condition)


CONDITIONS = ["A_bare", "B_behavioral", "C_control"]


def extract_code(text: str) -> str:
    """Pull the code out of a model reply, tolerating markdown fences."""
    m = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.DOTALL)
    return (m.group(1) if m else text).strip()


def load_cases(only: set[str] | None):
    manifest = json.loads((ROOT / "cases" / "manifest.json").read_text(encoding="utf-8"))
    cases = []
    for c in manifest["cases"]:
        if only and c["id"] not in only:
            continue
        c["code"] = (ROOT / "cases" / c["path"]).read_text(encoding="utf-8")
        cases.append(c)
    return cases


def already_done(raw_path: Path = RAW_PATH) -> set[tuple]:
    if not raw_path.exists():
        return set()
    done = set()
    for line in raw_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        done.add((r["case_id"], r["condition"], r["model"], r["trial"]))
    return done


def _get_client(model_id: str, clients: dict, timeout_s: int = 10):
    provider = provider_for(model_id)
    if provider == "agy-cli":
        return None
    if provider not in clients:
        if provider == "gemini":
            from google import genai
            from google.genai import types
            clients[provider] = genai.Client(
                http_options=types.HttpOptions(timeout=timeout_s * 1000)
            )
        else:
            import anthropic
            clients[provider] = anthropic.Anthropic(timeout=timeout_s)
    return clients[provider]


def _extract_gemini_text(resp) -> str:
    try:
        if resp.text:
            return resp.text
    except ValueError:
        pass
    candidates = getattr(resp, "candidates", None) or []
    if not candidates:
        return ""
    content = getattr(candidates[0], "content", None)
    parts = getattr(content, "parts", None) or []
    chunks = [
        p.text for p in parts
        if getattr(p, "text", None) and not getattr(p, "thought", False)
    ]
    return "".join(chunks)


def _extract_gemini_stop_reason(resp) -> str:
    candidates = getattr(resp, "candidates", None) or []
    if not candidates:
        return "unknown"
    fr = getattr(candidates[0], "finish_reason", None)
    if fr is None:
        return "unknown"
    return str(getattr(fr, "value", fr))


def _extract_gemini_usage(resp) -> SimpleNamespace:
    meta = getattr(resp, "usage_metadata", None)
    input_tokens = getattr(meta, "prompt_token_count", 0) or 0
    output_tokens = getattr(meta, "candidates_token_count", 0) or 0
    thoughts_tokens = getattr(meta, "thoughts_token_count", 0) or 0
    return SimpleNamespace(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        thoughts_tokens=thoughts_tokens,
    )


def _is_model_unavailable_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code in (403, 404):
        return True
    msg = str(exc).lower()
    return any(
        hint in msg
        for hint in (
            "404",
            "not_found",
            "not found",
            "not available",
            "not supported",
            "does not exist",
            "limit: 0",
        )
    )


def _parse_agy_json(stdout: str) -> dict:
    stripped = stdout.strip()
    if not stripped:
        raise RuntimeError("agy CLI returned empty stdout.")
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        for line in reversed(stripped.splitlines()):
            candidate = line.strip()
            if candidate.startswith("{") and candidate.endswith("}"):
                try:
                    return json.loads(candidate)
                except json.JSONDecodeError:
                    continue
        raise RuntimeError(f"Failed to parse JSON from agy CLI output: {stripped[:300]}")


AGY_NO_TOOLS_NOTE = (
    "Do not invoke any tools, run shell commands, or read/write files; "
    "reply directly in plain text."
)


def _call_agy_cli(model_id: str, user_prompt: str, timeout_s: int | None = None):
    agy_model = model_id.removeprefix(AGY_PREFIX)
    combined_prompt = f"{SYSTEM} {AGY_NO_TOOLS_NOTE}\n\n{user_prompt}"
    cmd = [
        "agy",
        "-p",
        combined_prompt,
        "--model",
        agy_model,
        "--output-format",
        "json",
        "--disable-slash-commands",
        "--mode",
        "plan",
    ]
    workdir = AGY_WORKDIR_ROOT / agy_model
    workdir.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        cmd,
        cwd=str(workdir),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout_s,
    )
    if result.returncode != 0:
        err = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(
            f"agy CLI failed (exit {result.returncode}) for model '{agy_model}': {err}"
        )
    data = _parse_agy_json(result.stdout)
    text = data.get("response") or data.get("text") or data.get("result") or ""
    if not text.strip():
        denied = data.get("denied_actions") or []
        raise RuntimeError(
            f"agy CLI returned an empty response for model '{agy_model}' "
            f"(denied_actions={denied}; stderr={result.stderr.strip()})"
        )
    stop_reason = str(data.get("status") or "SUCCESS")
    raw_usage = data.get("usage") or {}
    usage = SimpleNamespace(
        input_tokens=raw_usage.get("input_tokens", 0) or 0,
        output_tokens=raw_usage.get("output_tokens", 0) or 0,
        thoughts_tokens=raw_usage.get("thinking_tokens", 0) or 0,
        cache_read_tokens=raw_usage.get("cache_read_tokens", 0) or 0,
    )
    return text, stop_reason, usage


def call_model(client, model_id: str, user_prompt: str, timeout_s: int | None = None):
    if is_agy_model(model_id):
        return _call_agy_cli(model_id, user_prompt, timeout_s=timeout_s)

    if is_gemini_model(model_id):
        from google.genai import types

        # Do not pass thinkingBudget on Gemini 4 models (raises 400).
        resp = client.models.generate_content(
            model=model_id,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM,
                temperature=TEMPERATURE,
                max_output_tokens=MAX_TOKENS,
            ),
        )
        return (
            _extract_gemini_text(resp),
            _extract_gemini_stop_reason(resp),
            _extract_gemini_usage(resp),
        )

    resp = client.messages.create(
        model=model_id,
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
        system=SYSTEM,
        messages=[{"role": "user", "content": user_prompt}],
    )
    text = next((b.text for b in resp.content if b.type == "text"), "")
    return text, resp.stop_reason, resp.usage


def _expand_models(raw_models: str) -> list[tuple[str, str]]:
    """Expand CLI --models string into [(display_key, model_id), ...]."""
    expanded: list[tuple[str, str]] = []
    seen: set[str] = set()
    for token in (m.strip() for m in raw_models.split(",") if m.strip()):
        items = AGY_ALL_MODELS if token == "agy-all" else [token]
        for m in items:
            if m in MODELS:
                key, model_id = m, MODELS[m]
            elif is_agy_model(m):
                key, model_id = m.removeprefix(AGY_PREFIX), m
            elif is_gemini_model(m):
                key, model_id = m, m
            else:
                raise SystemExit(
                    f"Unknown model key '{m}'. Available: {', '.join(MODELS)}, agy-all, or agy-cli:<id>"
                )
            if key not in seen:
                seen.add(key)
                expanded.append((key, model_id))
    return expanded


def _is_retryable_error(exc: Exception) -> bool:
    if isinstance(exc, (subprocess.TimeoutExpired, TimeoutError, ConnectionError)):
        return True
    msg = str(exc).lower()
    return any(
        hint in msg
        for hint in (
            "timeout",
            "timed out",
            "503",
            "504",
            "429",
            "unavailable",
            "deadline_exceeded",
            "empty response",
            "rate limit",
            "overloaded",
        )
    )


def _call_with_retries(
    client,
    model_id: str,
    user_prompt: str,
    *,
    timeout_s: int | None,
    retries: int,
):
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return call_model(client, model_id, user_prompt, timeout_s=timeout_s)
        except Exception as exc:
            last_exc = exc
            if attempt >= retries or not _is_retryable_error(exc):
                raise
            backoff = min(30.0, 2.0 * (2 ** attempt))
            print(
                f"  [retry {attempt + 1}/{retries}] {model_id} error ({type(exc).__name__}: "
                f"{str(exc)[:120]}); sleeping {backoff:.0f}s",
                flush=True,
            )
            time.sleep(backoff)
    raise last_exc  # pragma: no cover


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=5)
    ap.add_argument("--models", default="haiku,sonnet")
    ap.add_argument("--cases", default="")
    ap.add_argument("--output-dir", default="results")
    ap.add_argument("--timeout", type=int, default=10)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--continue-on-error", action="store_true")
    args = ap.parse_args()

    load_dotenv(ROOT / ".env")
    out_dir = resolve_output_dir(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_path = out_dir / "raw.jsonl"
    errors_path = out_dir / "errors.jsonl"

    model_specs = _expand_models(args.models)
    only = {c.strip() for c in args.cases.split(",") if c.strip()} or None
    cases = load_cases(only)
    done = already_done(raw_path)

    # Precompute guidance once per (case, condition) so ruff is not re-invoked per model/trial.
    prompts_by_cc: dict[tuple[str, str], tuple[str, str]] = {}
    for case in cases:
        for condition in CONDITIONS:
            guidance = guidance_for(condition, case["code"], case["smell"])
            user_prompt = f"{guidance}\n\n```python\n{case['code']}\n```"
            prompts_by_cc[(case["id"], condition)] = (guidance, user_prompt)

    # Build pending work queue ordered by model first so each model completes cleanly in order.
    pending = []
    for mkey, _model_id in model_specs:
        for trial in range(args.trials):
            for case in cases:
                for condition in CONDITIONS:
                    if (case["id"], condition, mkey, trial) not in done:
                        pending.append((mkey, case, condition, trial))

    planned = len(cases) * len(CONDITIONS) * len(model_specs) * args.trials
    print(
        f"Planned trials: {planned} (already done: {len(done)}, remaining: {len(pending)}, "
        f"workers: {args.workers}, timeout: {args.timeout}s, retries: {args.retries})",
        flush=True,
    )

    clients: dict = {}
    resolved_models: dict[str, tuple[str, str]] = {
        mkey: (mkey, model_id) for mkey, model_id in model_specs
    }
    lock = threading.Lock()
    completed_count = 0
    error_count = 0

    with raw_path.open("a", encoding="utf-8") as out:
        def run_one(task):
            nonlocal completed_count, error_count
            mkey, case, condition, trial = task
            guidance, user_prompt = prompts_by_cc[(case["id"], condition)]
            with lock:
                eff_mkey, model_id = resolved_models[mkey]
                if (case["id"], condition, eff_mkey, trial) in done:
                    return
                client = _get_client(model_id, clients, timeout_s=args.timeout)

            try:
                text, stop, usage = _call_with_retries(
                    client,
                    model_id,
                    user_prompt,
                    timeout_s=args.timeout,
                    retries=args.retries,
                )
            except Exception as exc:
                fallback_id = GEMINI_FALLBACKS.get(model_id)
                if fallback_id and _is_model_unavailable_error(exc):
                    with lock:
                        print(
                            f"  [fallback] {model_id} unavailable ({exc}); "
                            f"switching to {fallback_id}",
                            flush=True,
                        )
                        eff_mkey = fallback_id
                        model_id = fallback_id
                        resolved_models[mkey] = (eff_mkey, model_id)
                        if (case["id"], condition, eff_mkey, trial) in done:
                            return
                    text, stop, usage = _call_with_retries(
                        client,
                        model_id,
                        user_prompt,
                        timeout_s=args.timeout,
                        retries=args.retries,
                    )
                elif args.continue_on_error:
                    with lock:
                        error_count += 1
                        err_rec = {
                            "case_id": case["id"],
                            "smell": case["smell"],
                            "condition": condition,
                            "model": eff_mkey,
                            "model_id": model_id,
                            "provider": provider_for(model_id),
                            "trial": trial,
                            "error_type": type(exc).__name__,
                            "error": str(exc),
                        }
                        with errors_path.open("a", encoding="utf-8") as eout:
                            eout.write(json.dumps(err_rec) + "\n")
                        print(
                            f"  [ERROR {error_count}] {case['id']:16} {condition:14} "
                            f"{eff_mkey:24} t{trial} {type(exc).__name__}: {str(exc)[:140]}",
                            flush=True,
                        )
                    return
                else:
                    raise

            record = {
                "case_id": case["id"],
                "smell": case["smell"],
                "condition": condition,
                "model": eff_mkey,
                "model_id": model_id,
                "provider": provider_for(model_id),
                "trial": trial,
                "guidance": guidance,
                "before": case["code"],
                "raw_response": text,
                "after": extract_code(text),
                "stop_reason": stop,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
            }
            thoughts_tokens = getattr(usage, "thoughts_tokens", 0)
            if thoughts_tokens:
                record["thoughts_tokens"] = thoughts_tokens
            cache_read_tokens = getattr(usage, "cache_read_tokens", 0)
            if cache_read_tokens:
                record["cache_read_tokens"] = cache_read_tokens

            with lock:
                out.write(json.dumps(record) + "\n")
                out.flush()
                done.add((case["id"], condition, eff_mkey, trial))
                completed_count += 1
                extra = f"+{thoughts_tokens}th" if thoughts_tokens else ""
                print(
                    f"  [{completed_count}/{len(pending)}] {case['id']:16} {condition:14} "
                    f"{eff_mkey:24} t{trial} [{stop}] "
                    f"{usage.input_tokens}->{usage.output_tokens}{extra}",
                    flush=True,
                )
            if args.workers == 1:
                time.sleep(0.3)  # gentle pacing

        if args.workers <= 1:
            for task in pending:
                run_one(task)
        else:
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                futures = [pool.submit(run_one, task) for task in pending]
                for fut in as_completed(futures):
                    fut.result()

    display_path = raw_path.relative_to(ROOT) if raw_path.is_relative_to(ROOT) else raw_path
    print(
        f"Done. Completed: {completed_count}, Errors: {error_count}. Raw outputs in {display_path}",
        flush=True,
    )


if __name__ == "__main__":
    main()
