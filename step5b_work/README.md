# Cook-Kit Phase 0 — Decision Engine (Starter)

This is a **Phase 0 logic harness**:
- Deterministic intent extraction (rules/keywords)
- Deterministic filtering + ranking over recipe metadata
- Safe routing: recommend vs clarify-one vs fallback
- Debug trace to prove mapping (not "coincidence")

## What this follows (from your docs)
- AI only for intent understanding + short copy; **decisions are deterministic**.
- "Give value first, then ask" + **max 1 follow-up** + **escape route** + close in 4–5 turns.

## Run locally (no coding background needed)
1) Install Python 3 (if not installed).
2) Open Terminal (Mac) or Command Prompt (Windows).
3) Go to this folder.
4) Run:

```bash
python server.py
```

Then open:
http://127.0.0.1:8088

## Where to change things
- `data/recipes.json` : recipe metadata (Phase 0 sample = 10 recipes extracted from your Phase 0 pack)
- `engine.py`         : parsing rules, filters, scoring, routing

## Output contract (Phase 0)
POST /api/recommend
```json
{ "message": "I want something quick veg", "debug": true }
```

Response includes:
- `route`: recommend | clarify_one | fallback
- `recommendations`: list of dish cards (id, name, score, time)
- `clarifying_question` (at most one)
- `escape_options`
- `debug` (parsed constraints, exclusions, ranking signals)


## Windows quick-start
1) Install Python 3.11+ from python.org (check **Add python.exe to PATH**).
2) Unzip folder.
3) In File Explorer, open the folder, click address bar, type `cmd` and press Enter.
4) Run:

```bat
python server.py
```

5) Open: http://127.0.0.1:8088


## v0.4 patches
- Reduced over-clarifying (don’t ask spice unless signaled)
- ‘veg’ word detection, contradiction detection, time/kid filter relaxation, trust/service answer blocks, out-of-scope handler


## Golden tests (Step 5B)

Golden test fixtures live under `tests/`.

Run all tests:
- `python tools/run_golden_tests.py`

Run with determinism smoke-check (double run):
- `python tools/run_golden_tests.py --double_run`

Run a category:
- `python tools/run_golden_tests.py --category B_preference_handling`

Artifacts are written to `.test_artifacts/`.


## Step 5.5
- Added taxonomy snapshot + recipe metadata JSON schema + dataset validator.


[Schema] Latest recipe metadata schema: `schemas/recipe_metadata_v1_2.schema.json` (v1.1)
