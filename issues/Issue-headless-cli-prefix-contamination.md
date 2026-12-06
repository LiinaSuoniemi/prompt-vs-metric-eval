# Issue: Headless CLI Environment Prefix Contamination and Cache Invalidation

- **GitHub Issue:** 
- **Status:** IMPLEMENTED

---

## Layman's Intro to Reason

When we ask an AI assistant to fix a piece of code, it needs a clean workspace. In automated benchmarks, running a command-line assistant inside the repository itself causes problems: the assistant notices files, git history, or instructions intended for human developers and tries to use tools (like shell commands or file editors) instead of just returning the corrected code.

Furthermore, if every single benchmark run creates a brand-new random temporary folder, the workspace path changes every time. Because the tool includes this path in its internal system prompt, modern AI models can never reuse cached prompt data across calls. That burns tokens and triggers quota limits very quickly. By giving each model variant a fixed, isolated workspace outside the repository, we eliminate tool execution errors and enable prompt caching.

---

## Evaluation

1. **Failure Mode 1 (Tool Denial / Empty Response):**
   When `agy` was invoked inside the repo or with unconstrained tool permissions, models frequently attempted to invoke shell execution (`bash`) to inspect or test code. Under headless `--mode plan`, unapproved tool calls were automatically denied, causing the CLI to exit with empty output (`response: ""`).
2. **Failure Mode 2 (Scoring Anomaly):**
   Empty responses were parsed as empty functions, inadvertently causing Radon complexity checks to register zero decision points, which scored as false `genuine` fixes in early smoke tests.
3. **Failure Mode 3 (Token Waste):**
   Dynamic temporary directories (`tempfile.TemporaryDirectory(prefix="agy-eval-")`) changed the system prompt prefix on every single invocation, invalidating provider-side prefix caching and resulting in ~9,500 prompt tokens per call with `cache_read_tokens: 0`.

---

## Implementation Details

The fix was applied in `harness.py`:

1. **Fixed Isolated Directory per Model Variant:**
   Configured `AGY_WORKDIR_ROOT = Path(tempfile.gettempdir()) / "prompt-vs-metric-eval-agy"`. Each model variant is assigned a dedicated subfolder (`AGY_WORKDIR_ROOT / agy_model`) completely isolated from the git repository.
2. **No-Tools Instruction in Headless Prompt:**
   Appended an explicit directive: `"Do not invoke any tools, run shell commands, or read/write files; reply directly in plain text."`
3. **Empty Response Rejection:**
   Added validation in `_call_agy_cli` that raises a `RuntimeError` if `stdout` contains no usable response or lists `denied_actions`, preventing empty strings from entering scoring.
4. **Cache Metrics Logging:**
   Surfaced `cache_read_tokens` from the CLI usage metadata into `raw.jsonl` records.
