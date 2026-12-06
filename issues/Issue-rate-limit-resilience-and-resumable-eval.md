# Issue: Rate-Limit Resilience and Resumable Evaluation Pipeline

- **GitHub Issue:** 
- **Status:** IMPLEMENTED

---

## Layman's Intro to Reason

Evaluating multiple large language models across dozens of test cases requires thousands of API or CLI interactions. When running large benchmark sweeps, models frequently hit temporary quotas, rate limits (HTTP 429), server timeouts (HTTP 504), or burst limits.

Without a robust resume mechanism, an interrupted benchmark run means either losing all completed work or manually untangling what finished. A production-grade evaluation pipeline must be completely idempotent: if stopped at any point, re-running the exact same command should immediately pick up where it left off, skipping all trials that already have valid answers, while retrying temporary network glitches with exponential backoff.

---

## Evaluation

1. **State Preservation & Idempotency:**
   Each trial is uniquely identified by `(case_id, condition, model, trial)`. If the process terminates abruptly (such as running out of quota or being stopped by the operator), any recorded trial in `raw.jsonl` must remain intact and must never be re-queried or overwritten.
2. **Transient Network Errors:**
   Large reasoning models occasionally experience gateway timeouts or brief rate-limit cooldowns. Immediate hard failure causes the entire batch to stop prematurely.
3. **Multi-Threaded Race Conditions:**
   When using concurrent workers (`--workers N`), thread synchronization must ensure that parallel workers do not claim the same trial or interleave write operations to `raw.jsonl` and `errors.jsonl`.

---

## Implementation Details

The fix was applied in `harness.py`:

1. **Deterministic Deduplication (`already_done`):**
   Prior to dispatching tasks, `harness.py` reads existing entries in the target `raw.jsonl` and filters the execution queue so only missing trials are scheduled:
   ```python
   done = already_done(raw_path)
   pending = [
       (mkey, case, condition, trial)
       for mkey in models
       for trial in range(args.trials)
       for case in cases
       for condition in CONDITIONS
       if (case["id"], condition, mkey, trial) not in done
   ]
   ```
2. **Exponential Backoff and Retries (`_call_with_retries`):**
   Implemented retry logic with exponential backoff (up to 30s) targeting retryable errors (`TimeoutExpired`, `429`, `503`, `504`, `DEADLINE_EXCEEDED`).
3. **Non-Halting Failure Handling (`--continue-on-error`):**
   Unrecoverable errors are logged to `errors.jsonl` with full stack and model context without halting the remaining queue.
4. **Thread-Safe File Flushing:**
   Wrapped all record serialization and `done.add(...)` operations in a `threading.Lock()` to prevent file corruption during parallel execution.
