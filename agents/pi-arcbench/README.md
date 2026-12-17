# Pi ARC-Bench agent (best official Practice version)

This directory contains the TypeScript agent package built on the Pi coding agent (`@earendil-works/pi-coding-agent` 1.10.0). It is the package that achieved our best official ARC-Bench Web Practice result.

## Official result

- Submission: `pi-t90-probe` (`b905df42938f`), uploaded 2026-12-16 as `pi-agent-practice-t90.zip` (sha256 `5552b64f13f054146ca87b8be395a38e7c48ba14630af5522ab235aa25ca7c21`).
- Model: `deepseek-flash`, reasoning `low` for every task, 90-minute generation limit.
- Result: 420/515 tests passed (81.6%), total cost ¥20.96, leaderboard score 100.42.

| Task | Passed |
|---|---:|
| 12306 | 130/142 |
| Ctrip | 103/152 |
| PrestaShop | 61/86 |
| Stack Overflow | 58/66 |
| BookStack | 35/35 |
| Keep | 33/33 |

## Contents

- `index.ts`: agent entry point. It runs the Pi session that implements the application from the requirements, then runs review rounds within the time limit.
- `scaffold.mjs`: creates the starter frontend and backend layout.
- `browser.mjs`: launches Chromium for the browser review of generated pages.
- `package.json`, `package-lock.json`: pinned dependencies.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `OPENAI_BASE_URL`, `OPENAI_API_KEY` | required | Model gateway credentials supplied by the platform |
| `MODEL` | `deepseek-flash` | Model id |
| `MODEL_REASONING` | `low` | `off`, `low` or `high` |
| `ARC_MAX_MINUTES` | `90` | Generation time limit (at most 120) |

## Packaging

Upload the five files above as a flat zip with the `typescript` runtime:

```sh
zip -X pi-agent.zip index.ts browser.mjs scaffold.mjs package.json package-lock.json
```
