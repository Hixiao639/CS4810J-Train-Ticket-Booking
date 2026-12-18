# Pi on ARC-Bench Lite

This adapter uses separate Pi SDK sessions for implementation and browser review. The agent reads the requirement document and
reference files and writes a deployable web application. The published evaluator runs separately
with no test files mounted in the generation container. The adapter uses Pi 1.10.0 and its
default coding tools. It indexes the input's requirement tree and scenario titles by source line.
The implementation prompt uses this index to track coverage across modules.
The index points to the original Given steps for declared seed fixtures and
highlights scenarios that require a single control or record. Browser review
uses those references to verify shared entry paths from a clean application. The review session
starts from the generated files, the requirement index, and any implementation handoff note.
It receives preflight findings for unresolved relative imports and menu roles that
override native links. It uses Chromium to check and fix user workflows. The review
derives expected outcomes and accessibility roles from the input requirements. Stages end
by progress rather than by a fixed time split: implementation runs until the agent finishes,
then review repeats up to `ARC_REVIEW_ROUNDS` (default 3) and stops early when a round changes
no source files. `ARC_MAX_MINUTES` (default 180) is only a safety cap; if implementation reaches
it, the last 15 minutes are kept for review. Inputs larger than 150,000 characters get a module index.
It also provides a dependency-free starter with a frontend build, a backend start command,
and client-side route fallback so the agent can make a clean build before adding features.

For large requirement files, the adapter also writes one temporary source file per top-level
module. Exact repeated description paragraphs are stored once and referenced wherever they
occur. The scenario index retains line numbers in the original requirements, and reference
assets are resolved from the input directory.

## Local Lite run

Use Docker, Node.js 22.19 or newer, Python 3.10 or newer, and a checkout of the
[ARC-Bench runner](https://github.com/code-philia/arc-bench) with Playwright and Chromium installed.
Run these commands from this directory. Set `EVIDENCE` to an absolute directory. The environment
file should sit outside the runtime bundle and define `OPENAI_BASE_URL` and `OPENAI_API_KEY`.
For an ARC-Bench API key, set `OPENAI_BASE_URL=https://api.arc-bench.com/v1`.
`MODEL` defaults to `deepseek-flash`. Set `MODEL_REASONING` for the default
thinking level and `PI_ARCBENCH_HIGH_TASKS` for a comma-separated list of
tasks that should use high thinking in a local batch.

```sh
mkdir -p "$EVIDENCE/inputs"
curl -fL https://arc-bench.com/api/competitions/arc-bench-lite/requirements-download \
  -o "$EVIDENCE/requirements.zip"
unzip -n "$EVIDENCE/requirements.zip" -d "$EVIDENCE/inputs"
docker build -t pi-arcbench:browser .
PI_ARCBENCH_IMAGE=pi-arcbench:browser \
node --env-file="$CREDENTIALS" run-local.mjs "$EVIDENCE" browser \
  keep bookstack stackoverflow prestashop ctrip 12306
python3 evaluate-local.py "$EVIDENCE" browser "$ARC_BENCH_RUNNER" \
  keep bookstack stackoverflow prestashop ctrip 12306
```

The evaluator checks the number of collected tests against the live competition catalog. Scores, logs,
and hashes of the fetched test files are stored under `$EVIDENCE/runs/<run>/<task>/score/`.
Set `PI_ARCBENCH_CAPTURE_IMPLEMENTATION=1` on the local launcher to save the application
just before browser review. Score that snapshot with `evaluate-local.py ... --artifact implementation`.
Its results live in `score-implementation/` next to the delivered application's score.
Run `python3 compare-review.py "$EVIDENCE/runs/<run>/<task>"` after both evaluations.
It verifies the suite hashes and case identities and lists recovered and regressed cases.
The evaluator can return a nonzero exit status for a catalog count mismatch even when it writes a usable score.
Use `--startup-timeout-seconds` when registry response times require a longer dependency installation.
The evaluator records this limit separately from the Playwright timeout and logs each build phase.
Use a fresh run name for each generation batch. The launcher resolves the local Docker tag
to its image ID and records that ID, the requirement document hash, and the requested
model and budgets for each task. These are local runs of the published suites.
If `catalog_count_matches` is false, report the number of tests collected alongside the
catalog count. On December 15, 2026, the public Lite Stack Overflow requirements listed
27 scenarios, and the published test pack collected 27 tests. The catalog listed 28 tests.
The other five Lite tasks matched their catalog counts, for 181 of 182 tests collected overall.

The ARC-Bench Web catalog lists eight tasks and 715 tests. The Practice leaderboard
covers 12306, BookStack, Ctrip, Keep, PrestaShop, and Stack Overflow (515 tests).
The Competition leaderboard covers GitHub and Sheet (100 tests each).

To run the six Practice tasks locally, download requirements from
`/api/competitions/arc-bench-web/requirements-download`, set
`PI_ARCBENCH_COMPETITION=arc-bench-web` for generation, and pass
`--competition arc-bench-web` to the evaluator. Use a distinct run name.

To check the public Practice suite before generating any apps, run:

```sh
python3 evaluate-local.py "$EVIDENCE" practice-collection "$ARC_BENCH_RUNNER" \
  --competition arc-bench-web --list-only 12306 ctrip bookstack keep prestashop stackoverflow
```

The evaluator uses the catalog's test download when available. When the full Web catalog
returns HTTP 404 for a test download, it uses the matching suite from the ARC-Bench checkout.
The collection report records the checkout revision or catalog URL and the test-file hashes.

## Submit to ARC-Bench

Before an official Practice submission, generate and evaluate all six Practice tasks with
the final candidate adapter and high reasoning. Compare 12306, BookStack, Ctrip, Keep,
PrestaShop, and Stack Overflow individually against the recorded Practice baseline.
Record the adapter and image hashes, model settings, requirements hashes, suite hashes,
passed counts, recovered cases, and regressed cases. Each task must retain or improve
its baseline score. Resolve any regression and repeat the affected checks before submission.
The current success target is above 80% on the official 515-case Practice group,
requiring at least 413 passes. Lite scores guide iteration. The full Practice regression
is required before official submission.

Use the recorded local Practice baseline and the candidate run directory to check the gate.

```sh
python3 compare-review.py --practice "$EVIDENCE/runs/$BASELINE" "$EVIDENCE/runs/$CANDIDATE"
```

The report checks suite hashes and case identities per task and returns a nonzero
status for an incomplete comparison, a task score decrease, inconsistent candidate
settings, or a score at or below 80% of 515. A public suite collection gap is
reflected in the collected count. The official denominator remains 515.

```sh
zip -Xj "$EVIDENCE/pi-agent-browser.zip" index.ts browser.mjs scaffold.mjs package.json package-lock.json
```

Select TypeScript when uploading to ARC-Bench. The platform passes its model URL and key as
environment variables. Official leaderboard results come from running each task on the platform.

To develop against Pi source, install the monorepo dependencies and hydrate model data as
described in the root README. Start the adapter from the repository root with the source resolver
preloaded, which uses the checkout's Pi packages.

```sh
node --env-file="$CREDENTIALS" \
  --import ./packages/coding-agent/src/experimental/source-resolver.ts \
  integrations/arcbench/index.ts "$REQUIREMENTS" --output-dir "$OUTPUT"
```

The ZIP uses the release dependencies pinned in its lockfile. To submit source changes,
build matching Pi package tarballs from the checkout and package the adapter with those
dependencies.
