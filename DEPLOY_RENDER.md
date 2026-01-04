Render start command:

python step5b_work/server.py

Build command:

pip install -r requirements.txt

## Phase 0.5 Interpreter (Optional)

This build can optionally call a cheap/open-source LLM via an **OpenAI-compatible** endpoint to interpret user text into strict JSON.
If the interpreter is not configured (or fails), the app falls back to deterministic parsing (Phase 0 behavior).

### Render environment variables

- `INTERPRETER_MODE` = `auto` (default), `on`, or `off`
  - `auto`: only calls the LLM if `LLM_BASE_URL` is set
  - `on`: always attempts an LLM call (still falls back safely)
  - `off`: deterministic-only
- `LLM_BASE_URL` = provider base URL (example: `https://api.groq.com/openai` or your own vLLM server)
- `LLM_API_KEY` = provider API key (if required)
- `LLM_MODEL` = model name at your provider (default: `qwen2.5-7b-instruct`)
- `LLM_TIMEOUT_S` = request timeout in seconds (default: 15)

### Quick sanity check

After deploy, hit:
- `/` for the UI
- `/api/health` (if present in your build) or `/api/debug/export` after a chat
- Ensure `build_id` in responses is `CookSense_Phase0_5_INTERPRETER_EXECUTOR`


## Phase 0.5 LLM Interpreter (ON by default)
Set `GROQ_API_KEY` in Render Environment Variables to enable the interpreter.
Optional overrides:
- `LLM_BASE_URL` (default: https://api.groq.com/openai/v1)
- `LLM_MODEL` (default: llama-3.1-8b-instant)
- `INTERPRETER_MODE` (default: on; set to off to disable)
