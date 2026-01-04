# Cookit Sense — Phase 0 Decision Engine (UI-Ready Core)

This repo is the **Phase 0 engine** for Cookit’s “ChatGPT-like homepage” vision:

- Natural, human-style replies (Phase 1 renders)
- **Deterministic** routing + filtering + ranking (Phase 0 decides)
- **Max 1** clarifying question per turn
- Escape routes (save/send/come back)

## What’s inside

- `phase0_2/` — objective engine + contracts + unit tests
- `step5b_work/` — runnable harness (local server), recipe dataset, golden + must-support tests

## Quick start (local)

### Run the demo API + UI

```bash
cd step5b_work
python server.py
```

Open: `http://127.0.0.1:8088`

### Run the full check suite (recommended)

```bash
python tools/run_all.py
```

## Development requirements

- Python 3.10+ (stdlib only for runtime)
- For tests: `pytest`

Install test deps:

```bash
python -m pip install -r requirements-dev.txt
```

## Tests

- Phase 0.2 unit tests:

```bash
pytest phase0_2/tests
```

- Golden tests:

```bash
python step5b_work/tools/run_golden_tests.py --double_run
```

- Must-support tests:

```bash
python step5b_work/tools/run_must_support_tests.py --double_run
```

- Recipe dataset schema validation:

```bash
python step5b_work/tools/validate_recipes.py
```

## Notes

- Phase 0 focuses on **engine correctness** (UI/WhatsApp/Shopify adapters come in Phase 1).
- Golden + must-support suites are the regression wall: if they’re green, behavior is stable.


### LLM Interpreter
This build ships with the Phase 0.5 LLM interpreter **enabled by default**.
To make it work in production, set `GROQ_API_KEY` (or `LLM_API_KEY`) in your hosting environment.
If no key is set, the server will automatically fall back to deterministic parsing.
