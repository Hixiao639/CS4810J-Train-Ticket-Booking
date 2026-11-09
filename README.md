# Requirement Compiler

Compile `requirements.yaml` and reference images into a React + Express + SQLite application through 13 passes: requirements, database schema and obligations, backend APIs and tests, UI, and frontend triggers with end-to-end tests. Intermediate artifacts are saved under the output directory's `.arc/` folder.

## Environment

Install [Python 3.11+](https://www.python.org/downloads/), [Node.js 22.x (22.12 or newer) with npm](https://nodejs.org/en/download), and [uv](https://docs.astral.sh/uv/getting-started/installation/). Ensure `node`, `npm`, and `uv` are available in your terminal; reopen it after installation.

Run from the repository root using your platform's shell.

**Windows (PowerShell)**

```powershell
uv sync
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
uv run playwright install chromium
```

**macOS / Linux (bash or zsh)**

```bash
uv sync
if [ ! -f .env ]; then cp .env.example .env; fi
uv run playwright install chromium
```

On supported Debian/Ubuntu Linux systems, use `uv run playwright install --with-deps chromium` instead to also install browser system dependencies; this may require sudo.

If npm needs to compile native dependencies such as `better-sqlite3`, install the platform's build tools:

| Platform | Build tools |
| --- | --- |
| Windows | Visual Studio Build Tools with **Desktop development with C++**, plus Python available to npm. |
| macOS | Xcode Command Line Tools: `xcode-select --install`. |
| Linux | Python, make, and a C++ compiler; on Debian/Ubuntu: `sudo apt-get install python3 build-essential`. |

Set `OPENAI_API_KEY`, `OPENAI_BASE_URL`, and `MODEL` in `.env`. Use a model that accepts image input.

## Run

The input directory must contain `requirements.yaml` and its referenced images. The examples use `input/` and write the generated application to `outputs/demo/`. The commands below work in PowerShell, bash, and zsh.

### Full pipeline

```bash
uv run main.py input --output-dir outputs/demo
```

Add `--model-log` to display and save detailed model input/output, or `--port 33000` to change the backend port (default: 3000). Token usage and model latency are always shown.

### Step by step

Run these commands in order. They call the same 13 passes with the same default settings as `main.py`. Step 01 uses `--no-browse` to match the non-interactive pipeline.

```bash
uv run 00_project_initialization.py --input input --output outputs/demo
uv run 01_explore_requirement.py --input input --output outputs/demo --no-browse
uv run 02_build_db_schema.py --input input --output outputs/demo
uv run 03_infer_db_obligations.py --input input --output outputs/demo
uv run 04_check_db_obligations.py --input input --output outputs/demo
uv run 05_implement_db.py --input input --output outputs/demo
uv run 06_design_backend_apis.py --input input --output outputs/demo
uv run 07_check_backend_apis.py --input input --output outputs/demo
uv run 08_implement_backend_tdd.py --input input --output outputs/demo
uv run 09_design_ui.py --input input --output outputs/demo
uv run 10_implement_ui.py --input input --output outputs/demo
uv run 11_design_frontend_triggers.py --input input --output outputs/demo
uv run 12_implement_frontend_tdd.py --input input --output outputs/demo
```

For individual steps, add `--pause` for teaching pauses or `--debug-model-io` for detailed model I/O. Set a custom backend port with `--port` in step 00.

### Start the generated application

```bash
cd outputs/demo
npm run db:init
npm run build
npm start
```

Open `http://localhost:3000` (or the port you selected).

## Exit codes

`main.py` runs every pass even when an earlier one reports unmet acceptance checks, then exits zero whenever the generated application still builds and can be served. The platform reads a nonzero agent exit as a crash and skips evaluating the generated application, so unmet acceptance tests stay in `.arc/compilation.json` and `.arc/frontend_e2e.json` rather than becoming a process failure.

A failing exit code is reserved for results the platform cannot evaluate: a pass that raised (`FAILED` or `INTERRUPTED`), a recorded `npm run build` failure, or a command-line error. Read the reports to distinguish a crash from a partial result; the exit code alone no longer carries that distinction.


## BookStack evidence and handoff

The earlier bounded local run remains `COMPLETED_WITH_FAILURES`: generated backend tests 46/46, UI tests 21/24, and generated E2E tests 3/5. E2E coverage is partial; these are not official Lite or original BookStack scores. See [the handoff](experiments/bookstack/2026-11-05-组长提交说明.md), [experiment setup](experiments/bookstack/2026-11-05-实验设计.md), and [final summary](experiments/bookstack/final-summary.json).

Text requests default to `deepseek-flash`, low reasoning, and an 8192 output-token ceiling; image analysis retains its configurable reasoning setting. Model calls stop before the next request after 200 SDK calls or 2,000,000 reported tokens by default. Override `MODEL_MAX_CALLS` and `MODEL_MAX_TOTAL_TOKENS` only with an agreed budget. Resumed experiments must include prior usage through `MODEL_INITIAL_CALLS` and `MODEL_INITIAL_TOKENS`; thresholds are not currency estimates and the final response can cross the token threshold.

Download official inputs without model calls:

```bash
uv run scripts/fetch_bookstack.py --output ../materials/bookstack
```

Only the team leader uploads the agent source ZIP and runs original `arc-bench-web--bookstack`. Local application snapshots are debugging artifacts, not agent submissions.

The leader can generate the submission directly after pulling this branch, with no model calls or local credentials:

```bash
python3 scripts/package_agent.py --commit 50f70ec53c62567c62d096ebddf7f80daed1dc62 --output ../bookstack-submission/agent.zip
```

See [the leader handoff](experiments/bookstack/2026-11-05-组长提交说明.md) for branch setup, archive checksums, and upload details.

The 2026-11-05 continuation now passes backend 46/46, UI 24/24 and E2E 13/13 after documented manual assistance. See [the continuation record](experiments/bookstack/2026-11-05-继续本地验证.md) and [verification summary](experiments/bookstack/continued-20261105/summary.json). This is not a clean unattended compilation or an official platform result.
