# Requirement Compiler

Compile `requirements.yaml` and its reference images into a React + Express + SQLite application.

The compiler reads the requirement document, derives an implementation plan at runtime, writes the application file by file, then gates the result with typecheck/build and a cold-start health check. Intermediate artifacts are saved under the output directory's `.arc/` folder.

## Pipeline

1. **Plan derivation** — `requirements.yaml` is digested into requirement ids, quoted UI copy, literal values, routes and scenario steps. One model call proposes the architecture; further calls write one plan section per generated file. The plan is linted and patched offline, then saved to `.arc/plan.md`. A cached plan is reused only when it carries the current format marker.
2. **Generation** — the template is copied, `npm install` starts in the background, and files are written in dependency order (the plan is a DAG).
3. **Gate + repair** — typecheck, SQLite memory gate, plan-contract checks, frontend/backend route alignment, production build and a cold-start health check. Failures are repaired within a bounded call budget; the best buildable candidate is kept.
4. **Report** — usage, stages and the selected candidate status are written to `.arc/plan-report.json`.

`main.py` exits `0` when a candidate builds and boots, `1` when none does or the run failed, and `2` on a command-line error.

## Environment

Install [Python 3.11+](https://www.python.org/downloads/) and [Node.js 22.x (22.12 or newer) with npm](https://nodejs.org/en/download). [uv](https://docs.astral.sh/uv/) is optional but used below.

```bash
uv sync
cp .env.example .env
```

Set in `.env`:

| Variable | Meaning |
| --- | --- |
| `OPENAI_API_KEY` | Key for the OpenAI-compatible endpoint. |
| `OPENAI_BASE_URL` | Required. Base URL of that endpoint. |
| `MODEL` | Model name (default `deepseek-flash`). |
| `MODEL_REASONING` | Reasoning effort passed to the provider (default `low`). |
| `MAX_OUTPUT_TOKENS` | Completion budget (default `32768`). |

Local runs can also tune `PLAN_TIMEOUT`, `PLAN_ATTEMPTS`, `PLAN_CACHE`, `PLAN_TYPE_ROUNDS`, `PLAN_REPAIR_CALLS` and `PLAN_GENERATION_WORKERS`.

If npm needs to compile `better-sqlite3`, install the platform's build tools: Visual Studio Build Tools with **Desktop development with C++** on Windows, `xcode-select --install` on macOS, or `build-essential` on Debian/Ubuntu.

## Run

```bash
uv run main.py input --output-dir outputs/demo
```

`--model-log` and `--port` are accepted for compatibility. Unknown options are ignored so the platform can pass its own arguments.

### Start the generated application

```bash
cd outputs/demo
npm run build
npm start
```

The backend reads `PORT` (default 3000) and `DATABASE_URL` (default `backend/data/app.db`).

## Self-check

A requirement-derived smoke suite: each scenario's `When:` step is mapped to navigation, clicks and fills, and its `Then:` quoted names become visibility assertions. Steps that cannot be mapped without guessing are reported as `uninterpreted`, never asserted.

```bash
uv run python -m scripts.selfcheck.run_selfcheck outputs/demo --requirements input --strict
```

The app's own `@playwright/test` dependency runs the checks; install its browser once inside the generated app with `npx playwright install chromium`. Results are written to `outputs/demo/.arc/selfcheck.json`.

## Packaging

The agent archive contains only `main.py`, `appgen/`, and install metadata, taken from a fixed commit:

```bash
python scripts/package_agent.py --commit <commit> --output agent.zip
python scripts/audit_agent_zip.py agent.zip
```
