# Reference implementations

Hand-written applications for the full-competition (`arc-bench-web`) tasks, one directory per task. Each one passes the task's published acceptance suite locally and serves as the target the compiler's stages should reproduce.

Every application keeps the compiler's output layout, so its parts map onto the stages:

| Stages | Files |
| --- | --- |
| 00 project initialization | copied from `infrastructure/shared/project/templates/` |
| 02–05 database | `backend/src/db/tables/*.sql`, `tableFiles` in `initialize.ts`, `seed.ts` |
| 06–08 backend APIs | `backend/src/api/<api>.ts` exporting `handle(request, connection)`, routes in `register.ts` |
| 09–10 UI | `frontend/src/*.tsx` pages exporting `Page({ data })`; elements carry `data-testid` |
| 11–12 triggers | `frontend/src/triggers/*.ts` exporting `handle(context)`, registered in `ui-triggers.ts`; pages, triggers and bindings tables in `App.tsx` |

`App.tsx`, `ui-runtime.ts` and `ui-api.ts` are the compiler-owned runtime copied from a generated application; only their data tables (defaults, bindings, pages, triggers, API catalog) are task-specific.

## Score locally

Node 22 is required (`better-sqlite3` does not build on newer majors).

```bash
cd reference/<task> && npm install && cd ../..
python scripts/run_official_tests.py reference/<task> --task arc-bench-web--<task> --shared   # tests shared with Lite
python scripts/run_official_tests.py reference/<task> --task arc-bench-web--<task>            # full suite
```

| Task | Full suite |
| --- | --- |
| keep | 33/33 |
| bookstack | 35/35 |
| stackoverflow | 66/66 |
| prestashop | 86/86 |
| ctrip | 152/152 |
| 12306 | 142/142 |
