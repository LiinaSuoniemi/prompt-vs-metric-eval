# Issue: Multi-Provider Model Routing and Antigravity CLI Integration

- **GitHub Issue:** 
- **Status:** IMPLEMENTED

---

## Layman's Intro to Reason

The original benchmark harness only supported the Anthropic API. To evaluate Gemini models without requiring direct credit card billing or cloud API key setup, the test harness needed to support multiple providers: the official Google GenAI SDK (`google-genai`), the Anthropic client, and the local Antigravity CLI (`agy`) directly via subprocess.

By adding a modular routing layer, developers can benchmark models locally using the CLI they already have authenticated on their workstation, while keeping the prompt conditions and scoring identical across providers.

---

## Evaluation

1. **Protocol Parity:**
   The pre-registered protocol requires identical system prompts, user guidance, temperature, and code extraction across all models. The provider implementation must not alter the core prompt structure or judge expectations.
2. **Thinking Budget Incompatibilities:**
   Certain reasoning models (e.g., Gemini 4 series) reject manual `thinkingBudget` configurations with HTTP 400 errors. Routing logic must configure parameters cleanly per provider.
3. **Local CLI Process Execution:**
   Running `agy` via subprocess requires JSON stream extraction from standard output, extracting clean Python code out of markdown blocks, and capturing exit codes reliably.

---

## Implementation Details

The implementation was applied across `harness.py` and `tests/test_pipeline.py`:

1. **Provider Mapping:**
   Implemented prefix-based routing (`provider_for(model_id)`):
   - `agy-cli:*` -> Local Antigravity CLI via `subprocess.run`
   - `gemini-*` -> Google GenAI SDK (`google.genai.Client`)
   - Others (`haiku`, `sonnet`) -> Anthropic SDK (`anthropic.Anthropic`)
2. **Local Model Shorthands:**
   Configured convenient CLI keys:
   - `agy-flash` -> `agy-cli:gemini-3.8-flash-low`
   - `agy-argon` -> `agy-cli:gemini-4-argon-low`
   - `agy-neon` -> `agy-cli:gemini-4-neon-low`
   - `agy-all` -> Expands to all 21 available local model and effort combinations.
3. **Headless Execution Guard:**
   Invokes `agy` with `--mode plan`, `--disable-slash-commands`, and `--output-format json` to ensure no changes are written to the host filesystem.
