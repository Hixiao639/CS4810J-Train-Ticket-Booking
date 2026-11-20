"""Production seed data declared by the requirement's scenarios.

Benchmark scenarios state the records the evaluator expects to exist before a case
starts, under "Seed prerequisites (prepared before this scenario):", one JSON value
per line. Acceptance tests log in as those accounts and search for those records in
the deployed application; they do not create them. Stage 08's API tests and stage
12's E2E cases seed their own isolated databases and never see the application the
platform starts, so a compiler that stops there ships an empty database and fails
every test that depends on seeds.

This module collects the declared values deterministically, merges the per-scenario
variants of each seed kind into one catalogue, and has the model write one seed
module that the server runs at startup. The compiler checks the module against the
catalogue: it must run twice on a fresh database without error and leave every short
declared value somewhere in the stored text.
"""

import json
from pathlib import Path
import re

from infrastructure.shared.agent.files import FileWorkspace
from infrastructure.shared.agent.loop import run_file_agent
from infrastructure.utils.files import save_json, save_text

MARKER = "Seed prerequisites (prepared before this scenario):"
SEED_LINE = re.compile(r"^\s*-\s*([^:]+?):\s*(.+)$")
SEED_PATH = "backend/src/db/seed.ts"
SEED_TEST_PATH = "backend/tests/seed.test.ts"
CHECK_SCRIPT = "backend/scripts/seed-check.ts"
DUMP_MARKER = "__ARC_SEED_DUMP__"
TEST_STUB = 'import { test } from "node:test";\n\ntest("seed records are readable through the API", () => { throw new Error("Write the seed test"); });\n'
IDENTITY_KEYS = ("email", "username", "title", "name", "code", "id", "sku", "slug", "number")
SECRET_KEY = re.compile(r"pass(word)?|secret|token|hash", re.IGNORECASE)
TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}([T ][\d:.]+Z?)?$")


def declared_seeds(root: dict) -> dict:
    """Map each seed kind to its distinct declared JSON values, in first-seen order."""
    found = {}

    def visit(node):
        texts = [node.get("description", {}).get("text", "") if isinstance(node.get("description"), dict) else ""]
        for scenario in node.get("scenarios") or []:
            texts.extend(step.get("Given") or "" for step in scenario.get("steps") or [])
        for text in texts:
            if MARKER not in text:
                continue
            for line in text.split(MARKER, 1)[1].splitlines():
                match = SEED_LINE.match(line)
                if not match:
                    continue
                try:
                    value = json.loads(match.group(2))
                except json.JSONDecodeError:
                    continue
                variants = found.setdefault(match.group(1).strip(), [])
                if value not in variants:
                    variants.append(value)
        for child in node.get("children") or []:
            visit(child)

    visit(root)
    return found


def identity(item):
    """The field that names a record in a list, so variants of one record merge."""
    if isinstance(item, dict):
        for key in IDENTITY_KEYS:
            if isinstance(item.get(key), (str, int)):
                return (key, item[key])
    return None


def merge(left, right):
    """Union two declared values: objects by key, lists by record identity.

    Scenarios declare the subset of a directory each one uses, so the union is the
    application's initial state. Two scalars that disagree keep the first; the raw
    variants stay in the catalogue for the model to reconcile.
    """
    if isinstance(left, dict) and isinstance(right, dict):
        result = dict(left)
        for key, value in right.items():
            result[key] = merge(result[key], value) if key in result else value
        return result
    if isinstance(left, list) and isinstance(right, list):
        result = list(left)
        for item in right:
            key = identity(item)
            index = next((i for i, existing in enumerate(result)
                if (key is not None and identity(existing) == key) or existing == item), None)
            if index is None:
                result.append(item)
            else:
                result[index] = merge(result[index], item)
        return result
    return left


def seed_catalog(root: dict) -> dict:
    """Merged seed value per kind; empty when the requirement declares none."""
    catalog = {}
    for kind, variants in declared_seeds(root).items():
        merged = variants[0]
        for value in variants[1:]:
            merged = merge(merged, value)
        catalog[kind] = merged
    return catalog


def required_values(catalog: dict) -> list[str]:
    """Short declared strings that must appear in the stored text after seeding.

    Secrets are excluded (they are stored hashed), as are timestamps (formats vary)
    and long prose: an instruction such as "each other account has a distinct
    passport assigned by the evaluator" is guidance, not a stored value.
    """
    values = []

    def visit(value, key=""):
        if isinstance(value, dict):
            for child_key, child in value.items():
                visit(child, child_key)
        elif isinstance(value, list):
            for child in value:
                visit(child, key)
        elif isinstance(value, str) and value.strip() and not SECRET_KEY.search(key) \
                and not TIMESTAMP.match(value) and len(value) <= 120 and len(value.split()) <= 12:
            if value not in values:
                values.append(value)

    visit(catalog)
    return values


CHECK_SOURCE = r"""// Compiler-owned seed check: seed a fresh database twice and print its stored text.
import { createDatabaseClient } from "../src/db/client.js";
import { initializeDatabase } from "../src/db/initialize.js";
import { seedDatabase } from "../src/db/seed.js";
const MARKER = "__ARC_SEED_DUMP__";
const connection = createDatabaseClient(":memory:");
initializeDatabase(connection);
seedDatabase(connection);
seedDatabase(connection);
const tables = connection.prepare("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").all() as { name: string }[];
const dump: Record<string, unknown[]> = {};
for (const { name } of tables) dump[name] = connection.prepare(`SELECT * FROM "${name.replaceAll('"', '""')}"`).all();
process.stdout.write("\n" + MARKER + JSON.stringify(dump) + "\n");
"""

STUB_SOURCE = """import type Database from "better-sqlite3";

// Step 08 replaces this with the records the requirement declares as seed prerequisites.
export function seedDatabase(_connection: Database.Database): void {}
"""

INSTRUCTIONS = """Write the application's production seed module from the declared seed catalogue.
The evaluator runs acceptance tests against the deployed application and expects these
records to exist before a case starts: it logs in as the declared accounts, searches for
the declared records and reads their declared fields. Nothing else creates them.

Write backend/src/db/seed.ts exporting
  export function seedDatabase(connection: Database.Database): void
(import type Database from "better-sqlite3"). The server calls it once at startup after
the tables exist. Insert every record of every catalogue kind into the tables the
supplied SQL defines, with parameterized better-sqlite3 statements in one transaction.
It must be idempotent: running it again on the same database inserts nothing new and
raises nothing (check existence by the record's identity, or use INSERT OR IGNORE on a
unique key). Never delete or overwrite rows the application created.

Store values exactly as declared, in the representation the supplied API handlers read:
the same column, case, units and encoding. A password is stored in the format the
login handler verifies; the supplied test support module defines the fixture format
scrypt$<salt hex>$<digest hex> that handlers accept, so reproduce that function in the
seed module with node:crypto (do not import from tests). Satisfy every NOT NULL and
foreign key: create referenced parent rows first, and derive required values the
catalogue omits from task_rules (for example a stated default timestamp), not from
the current clock. Counts such as score, views or reputation are stored values, not
something to fabricate rows for. Prose that tells the evaluator how it assigns values is
guidance, not a record.

Also write backend/tests/seed.test.ts with node:test that creates a database with
createTestDatabase(t) from backend/tests/support/context.ts, calls seedDatabase, and
then exercises the real API functions from backend/tests/support/apis.ts: sign in as
one declared account when a sign-in API exists, and read one declared record of each
kind through the API that lists or shows it. Assert the response status and the
declared values. Keep it short; it proves the seed matches what handlers read.

Edit only these two files. The compiler typechecks the backend, runs the seed test,
seeds a fresh database twice and checks that each value in required_values appears in
the stored text.
"""


def seed_feedback(dump: dict, required: list[str]) -> list[str]:
    """Declared values absent from every stored text cell."""
    stored = "\n".join(str(value) for rows in dump.values() for row in rows
        for value in (row.values() if isinstance(row, dict) else [row]) if value is not None)
    return [value for value in required if value not in stored]


def write_seed_runtime(output: Path) -> None:
    """Install the stub module and the check script; templates from older runs lack them."""
    if not (output / SEED_PATH).is_file():
        save_text(output / SEED_PATH, STUB_SOURCE)
    save_text(output / CHECK_SCRIPT, CHECK_SOURCE)


def run_seed(output: Path, root: dict, checks, model, console, *, max_turns: int = 8,
        references=()) -> dict:
    """Generate and verify the seed module; a requirement without seeds costs nothing."""
    write_seed_runtime(output)
    catalog = seed_catalog(root)
    report = {"kinds": sorted(catalog), "status": "NO_SEEDS"}
    if not catalog:
        return report
    save_json(output / ".arc/seed_catalog.json", catalog)
    required = required_values(catalog)
    root_text = root.get("description", {}).get("text", "") if isinstance(root.get("description"), dict) else ""

    def gate():
        compiled = checks.typecheck([SEED_TEST_PATH])
        if compiled["returncode"]:
            raise ValueError(compiled["output"])
        tested = checks.tests([SEED_TEST_PATH])
        if tested["returncode"] or not tested.get("tests"):
            raise ValueError("Seed test failed:\n" + tested["output"][-6000:])
        run = checks.execute(["--import", "tsx", CHECK_SCRIPT])
        if run["returncode"]:
            raise ValueError("Seeding a fresh database twice failed:\n" + run["output"][-4000:])
        try:
            dump = json.loads(run["output"].split(DUMP_MARKER, 1)[1].splitlines()[0])
        except (IndexError, ValueError) as error:
            raise ValueError("Seed check printed no database dump:\n" + run["output"][-2000:]) from error
        missing = seed_feedback(dump, required)
        if missing:
            raise ValueError("Declared seed values are missing from the stored data: "
                + json.dumps(missing[:40], ensure_ascii=False))
        return {"test": {key: tested.get(key) for key in ("tests", "pass", "fail")},
            "rows": {name: len(rows) for name, rows in dump.items()}}

    task = {"seed_catalogue": catalog, "task_rules": root_text, "required_values": required,
        "seed_path": SEED_PATH, "test_path": SEED_TEST_PATH}
    if not (output / SEED_TEST_PATH).is_file():
        save_text(output / SEED_TEST_PATH, TEST_STUB)
    workspace = FileWorkspace(output, {SEED_PATH, SEED_TEST_PATH}, references=list(references))
    try:
        agent = run_file_agent(model, INSTRUCTIONS, task, workspace, gate, max_turns, console, "08 / Seed data")
    except Exception as error:  # noqa: BLE001 - seeds improve scores; they must not sink the build
        # Keep a module that still seeds without error: partial records beat an empty
        # database. A module that fails to compile or run would stop the server, so it
        # goes back to the stub and the application starts empty as before.
        compiled = checks.typecheck([SEED_TEST_PATH])
        run = checks.execute(["--import", "tsx", CHECK_SCRIPT]) if not compiled["returncode"] else compiled
        kept = not run["returncode"]
        if not kept:
            save_text(output / SEED_PATH, STUB_SOURCE)
            save_text(output / SEED_TEST_PATH, 'import { test } from "node:test";\n\ntest("no seed module", () => {});\n')
        report.update(status="PARTIAL" if kept else "FAILED", error=str(error)[-2000:])
        return report
    report.update(status="GREEN", turns=agent["turns"], checks=agent["checks"])
    return report
