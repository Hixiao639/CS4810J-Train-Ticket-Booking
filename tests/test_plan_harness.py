from __future__ import annotations

import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from appgen.compiler import (
    Compiler,
    FILE_RULES,
    Model,
    REPAIR_RULES,
    Plan,
    Section,
)
from appgen.harness import (
    UNIFIED_SYSTEM_RULES,
    FatalProviderError,
    apply_repair_reply,
    autofix_generated_source,
    autofix_request_keys,
    build_generation_prompt,
    build_repair_prompt,
    classify_reasoning_tier,
    extract_backend_wire_contract,
    extract_ts_contract_py,
    extract_ts_contracts_batch,
    lane1_prefix,
    normalize_failure_signature,
    verify_plan_contracts,
    verify_sqlite_and_sql,
)
import main as cli_main


REPO_ROOT = Path(__file__).resolve().parents[1]


def _find_cached_node_modules() -> Path | None:
    outputs_dir = REPO_ROOT / "outputs"
    if not outputs_dir.is_dir():
        return None
    for candidate in sorted(outputs_dir.glob("**/node_modules")):
        if (candidate / "typescript").is_dir() and (candidate / "better-sqlite3").is_dir():
            return candidate
    return None


class PlanHarnessTest(unittest.TestCase):
    def test_lane1_prefix_is_byte_identical_across_generation_retry_and_repair(self):
        shared = "# Plan context\n\n" + "\n".join(
            f"- rule {i}: the generated application follows the requirement literally." for i in range(400))
        self.assertGreater(len(shared), 10000)
        expected_prefix = lane1_prefix(shared)

        sys_gen, user_gen = build_generation_prompt(
            shared,
            "backend/src/routes.ts",
            "export function registerRoutes(app, db): void",
            ["--- backend/src/schema.sql ---\nCREATE TABLE User(id INTEGER PRIMARY KEY);"],
            compact=False,
        )
        sys_retry, user_retry = build_generation_prompt(
            shared,
            "backend/src/routes.ts",
            "export function registerRoutes(app, db): void",
            ["--- backend/src/schema.sql ---\nCREATE TABLE User(id INTEGER PRIMARY KEY);"],
            compact=True,
        )
        sys_patch, user_patch, editable_patch = build_repair_prompt(
            shared,
            "backend/src/routes.ts(10,5): error TS2339: Property 'foo' does not exist.",
            [("backend/src/routes.ts", "routes spec", "\n".join(f"const line{i} = {i};" for i in range(80)))],
            {"backend/src/auth.ts": "export function currentUser(db: unknown, req: unknown): User | undefined;"},
            {"backend/src/routes.ts": ["backend/src/auth.ts"]},
            prompt_chars=90000,
            use_patch=True,
        )
        sys_full, user_full, editable_full = build_repair_prompt(
            shared,
            "backend/src/seed.ts(2,1): error TS1005: ';' expected.",
            [("backend/src/seed.ts", "seed spec", "export {};\n")],
            {},
            {"backend/src/seed.ts": []},
            prompt_chars=90000,
            use_patch=False,
        )

        self.assertEqual(UNIFIED_SYSTEM_RULES, FILE_RULES)
        self.assertEqual(UNIFIED_SYSTEM_RULES, REPAIR_RULES)
        self.assertEqual({sys_gen, sys_retry, sys_patch, sys_full}, {UNIFIED_SYSTEM_RULES})
        self.assertIn("backend/src/routes.ts", editable_patch)
        self.assertIn("backend/src/seed.ts", editable_full)

        for label, prompt in [
            ("generation", user_gen),
            ("retry", user_retry),
            ("patch-repair", user_patch),
            ("full-repair", user_full),
        ]:
            with self.subTest(mode=label):
                self.assertEqual(prompt[: len(expected_prefix)], expected_prefix)
                # Ensure the tail of the shared plan context (>6000 chars) was NOT truncated
                self.assertIn(shared[-200:], prompt[: len(expected_prefix)])

    def test_full_repair_omits_oversized_content_but_keeps_the_plan(self):
        shared = "# Application plan (shared context)\n" + ("context " * 200)
        huge = "\n".join(f"export function endpoint{i}() {{ return {i}; }}" for i in range(2000))
        body = "Export every endpoint named in the plan: endpoint0 .. endpoint1999."
        _sys, user, editable = build_repair_prompt(
            shared,
            "frontend/src/api.ts: missing exports listPullComments, listPullReviews.",
            [("frontend/src/api.ts", body, huge)],
            {},
            {"frontend/src/api.ts": []},
            prompt_chars=20000,
            use_patch=False,
            omit_content=True,
        )
        self.assertIn("frontend/src/api.ts", editable)
        self.assertIn("Regenerate this file completely", user)
        self.assertIn(body[:40], user)
        # The oversized previous source is not pasted into the prompt.
        self.assertNotIn("export function endpoint1999", user)

    def test_ts_contract_extractor_preserves_multiline_interfaces_and_strips_bodies(self):
        body_lines = "\n".join(f"  const internalStep{i} = {i} * 2;" for i in range(50))
        ts_source = (
            'export const COOKIE = "rail_session";\n\n'
            "export type AccessRole = 'read' | 'triage' | 'write' | 'admin';\n\n"
            "export interface IssueData {\n"
            "  id: number;\n"
            "  labels: string[];\n"
            "  milestone: string | null;\n"
            "  assignees: string[];\n"
            "}\n\n"
            "export async function loadIssueBundle(\n"
            "  repoId: number,\n"
            "  issueNumber: number,\n"
            "): Promise<IssueData | null> {\n"
            f"{body_lines}\n"
            "  return { id: repoId + issueNumber, labels: [], milestone: null, assignees: [] };\n"
            "}\n"
        )

        py_contract = extract_ts_contract_py(ts_source)
        for token in (
            'COOKIE = "rail_session"',
            "AccessRole",
            "export interface IssueData",
            "labels: string[];",
            "milestone: string | null;",
            "assignees: string[];",
            "loadIssueBundle",
            "Promise<IssueData | null>;",
        ):
            self.assertIn(token, py_contract)
        self.assertNotIn("internalStep0", py_contract)
        self.assertNotIn("internalStep49", py_contract)

        cached_nm = _find_cached_node_modules()
        if cached_nm is not None and shutil.which("node"):
            with tempfile.TemporaryDirectory() as directory:
                ws = Path(directory)
                os.symlink(cached_nm, ws / "node_modules")
                ast_contracts = extract_ts_contracts_batch(ws, {"backend/src/lib.ts": ts_source})
                ast_contract = ast_contracts["backend/src/lib.ts"]
                for token in (
                    'COOKIE = "rail_session"',
                    "AccessRole",
                    "export interface IssueData",
                    "labels: string[];",
                    "milestone: string | null;",
                    "assignees: string[];",
                    "loadIssueBundle",
                    "Promise<IssueData | null>;",
                ):
                    self.assertIn(token, ast_contract)
                self.assertNotIn("internalStep0", ast_contract)

    def test_autofix_rewrites_backend_relative_imports_to_js_only(self):
        known = {
            "backend/src/lib.ts",
            "backend/src/seed.ts",
            "backend/src/routes.ts",
            "frontend/src/api.ts",
            "frontend/src/components.tsx",
            "frontend/src/App.tsx",
        }
        backend_code = (
            'import express from "express";\n'
            'import crypto from "node:crypto";\n'
            'import { seed } from "./seed";\n'
            'import { currentUser } from "./lib.ts";\n'
            'export { helper } from "./lib";\n'
        )
        fixed_backend = autofix_generated_source("backend/src/routes.ts", backend_code, known)
        self.assertIn('from "express"', fixed_backend)
        self.assertIn('from "node:crypto"', fixed_backend)
        self.assertIn('from "./seed.js"', fixed_backend)
        self.assertIn('from "./lib.js"', fixed_backend)
        self.assertIn('export { helper } from "./lib.js"', fixed_backend)

        frontend_code = (
            'import { Link } from "./router";\n'
            'import { Layout } from "./components.tsx";\n'
            'import { fetchHome } from "./api.ts";\n'
            'import "./style.css";\n'
        )
        fixed_frontend = autofix_generated_source("frontend/src/App.tsx", frontend_code, known)
        self.assertIn('from "./router"', fixed_frontend)
        self.assertIn('from "./components"', fixed_frontend)
        self.assertIn('from "./api"', fixed_frontend)
        self.assertIn('import "./style.css"', fixed_frontend)

    def test_search_replace_patch_handles_exact_and_whitespace_variants_safely(self):
        lines = [f"export const untouched_{i} = '{i}';" for i in range(210)]
        lines[10] = 'import { helper } from "./lib";'
        lines[50] = "export function buildIssue() {   "  # trailing spaces
        lines[51] = "  return { title: 'draft' };"
        lines[52] = "}"
        lines[120] = "    if (flag) {"
        lines[121] = "      return 1;"
        lines[122] = "    }"
        original = "\n".join(lines) + "\n"
        known = {"backend/src/routes-issues.ts", "backend/src/lib.ts"}

        patch_reply = (
            "=== PATCH: backend/src/routes-issues.ts ===\n"
            "<<<<<<< SEARCH\n"
            "export function buildIssue() {\n"
            "  return { title: 'draft' };\n"
            "}\n"
            "=======\n"
            "export function buildIssue() {\n"
            "  return { id: 1, title: 'draft', labels: [] };\n"
            "}\n"
            ">>>>>>> REPLACE\n"
            "<<<<<<< SEARCH\n"
            "if (flag) {\n"
            "  return 1;\n"
            "}\n"
            "=======\n"
            "if (flag) {\n"
            "  return 2;\n"
            "}\n"
            ">>>>>>> REPLACE\n"
        )
        changes, rejections = apply_repair_reply(
            patch_reply,
            {"backend/src/routes-issues.ts": original},
            known,
        )
        self.assertEqual(rejections, [])
        patched = changes["backend/src/routes-issues.ts"]
        patched_lines = patched.splitlines()
        self.assertEqual(len(patched_lines), 210)
        self.assertEqual(patched_lines[10], 'import { helper } from "./lib.js";')
        self.assertEqual(patched_lines[51], "  return { id: 1, title: 'draft', labels: [] };")
        self.assertEqual(patched_lines[121], "      return 2;")
        self.assertEqual(patched_lines[200], "export const untouched_200 = '200';")

        # Ambiguous duplicate SEARCH block must be rejected atomically
        dup_source = "const x = 1;\nconst y = 2;\nconst x = 1;\n"
        ambiguous_reply = (
            "=== PATCH: backend/src/routes-issues.ts ===\n"
            "<<<<<<< SEARCH\n"
            "const x = 1;\n"
            "=======\n"
            "const x = 99;\n"
            ">>>>>>> REPLACE\n"
        )
        amb_changes, amb_rejections = apply_repair_reply(
            ambiguous_reply,
            {"backend/src/routes-issues.ts": dup_source},
            known,
        )
        self.assertEqual(amb_changes, {})
        self.assertEqual(len(amb_rejections), 1)
        self.assertIn("ambiguous", amb_rejections[0])

    @unittest.skipUnless(_find_cached_node_modules() and shutil.which("node"), "requires local node_modules")
    def test_sqlite_memory_gate_catches_bad_column_when_frontend_is_broken(self):
        cached_nm = _find_cached_node_modules()
        assert cached_nm is not None
        with tempfile.TemporaryDirectory() as directory:
            ws = Path(directory)
            os.symlink(cached_nm, ws / "node_modules")
            (ws / "backend/src").mkdir(parents=True)
            (ws / "frontend/src").mkdir(parents=True)
            (ws / "backend/package.json").write_text('{"type": "module"}\n', encoding="utf-8")
            # Frontend has broken syntax that would kill `vite build`
            (ws / "frontend/src/App.tsx").write_text("export function App( {\n", encoding="utf-8")
            (ws / "backend/src/schema.sql").write_text(
                'CREATE TABLE IF NOT EXISTS "Team" ("id" INTEGER PRIMARY KEY, "name" TEXT NOT NULL, "parent_id" INTEGER);\n',
                encoding="utf-8",
            )
            (ws / "backend/src/routes.ts").write_text(
                'export function registerRoutes(_app: unknown, db: any) {\n'
                '  db.prepare(\'SELECT "id", "parent" FROM "Team" WHERE "id" = ?\');\n'
                "}\n",
                encoding="utf-8",
            )
            (ws / "backend/src/seed.ts").write_text(
                'export function seed(db: any) {\n'
                '  db.prepare(\'INSERT INTO "Team" ("name", "parent") VALUES (?, ?)\').run("Core", null);\n'
                "}\n",
                encoding="utf-8",
            )

            diags = verify_sqlite_and_sql(ws)
            self.assertIn("backend/src/routes.ts", diags)
            self.assertIn("backend/src/seed.ts", diags)
            self.assertTrue(
                any("no such column" in m.lower() and "parent" in m for m in diags["backend/src/routes.ts"]),
                msg=f"Unexpected routes.ts diags: {diags['backend/src/routes.ts']}",
            )
            self.assertTrue(
                any("table Team has no column named parent" in m for m in diags["backend/src/seed.ts"]),
                msg=f"Unexpected seed.ts diags: {diags['backend/src/seed.ts']}",
            )

    def test_plan_contract_linter_flags_missing_aria_and_exports(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "backend/src/routes.ts",
                    [],
                    "`export function registerRoutes(app, db)`: `GET /api/books`, `POST /api/shelves`.",
                ),
                Section(
                    "frontend/src/components.tsx",
                    [],
                    'export function Layout() — logo aria-label="BookStack home", input placeholder="Write your page content here..."',
                ),
            ],
        )
        broken_sources = {
            "backend/src/routes.ts": 'export function wrongName(app: any) { app.get("/api/books", () => {}); }\n',
            "frontend/src/components.tsx": 'export function Layout() { return <input placeholder="Wrong" />; }\n',
        }
        diags = verify_plan_contracts(bp, broken_sources)
        self.assertIn("backend/src/routes.ts", diags)
        self.assertIn("frontend/src/components.tsx", diags)
        joined_routes = "\n".join(diags["backend/src/routes.ts"])
        joined_comp = "\n".join(diags["frontend/src/components.tsx"])
        self.assertIn("registerRoutes", joined_routes)
        self.assertIn("/api/shelves", joined_routes)
        self.assertIn('aria-label="BookStack home"', joined_comp)
        self.assertIn('placeholder="Write your page content here..."', joined_comp)

    def test_plan_contract_linter_flags_missing_button_control(self):
        plan = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Home.tsx",
                    [],
                    'Entry page. button "Take a note", button "Settings menu", '
                    'button "Shanghai (上海)".',
                )
            ],
        )
        sources = {
            "frontend/src/pages/Home.tsx": (
                'export default function Home(){ return <header>'
                '<button type="button" aria-label="Settings menu">gear</button>'
                '</header>; }'
            )
        }
        joined = "\n".join(verify_plan_contracts(plan, sources).get("frontend/src/pages/Home.tsx", []))
        self.assertIn('button "Take a note"', joined)
        # A control whose name the page exposes through aria-label is present.
        self.assertNotIn('"Settings menu"', joined)
        # A non-ASCII (data-driven station) name is never required verbatim in source.
        self.assertNotIn("Shanghai", joined)

    def test_plan_contract_linter_flags_missing_navigation_landmark(self):
        plan = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Catalog.tsx",
                    [],
                    'Required: navigation "Breadcrumb", navigation "Pagination", '
                    'navigation "Global navigation".',
                )
            ],
        )
        sources = {
            "frontend/src/components.tsx": (
                'export function Layout(){ return <nav aria-label="Global navigation">Home</nav>; }'
            ),
            "frontend/src/pages/Catalog.tsx": (
                "export default function Catalog(){ return <main><p>Catalog</p></main>; }"
            ),
        }
        joined = "\n".join(
            verify_plan_contracts(plan, sources).get("frontend/src/pages/Catalog.tsx", [])
        )
        self.assertIn('navigation "Breadcrumb"', joined)
        self.assertIn('navigation "Pagination"', joined)
        # A landmark rendered in a shared layout file satisfies the page's contract.
        self.assertNotIn("Global navigation", joined)

    def test_plan_contract_linter_skips_seeded_record_names(self):
        plan = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Home.tsx",
                    [],
                    "Seed prerequisites (prepared before this scenario):\n"
                    "1. `How does React state update?` — body text.\n"
                    "2. `SO Python Unanswered Recent` — saved filter.\n"
                    'Required: button "How does React state update?", '
                    'button "SO Python Unanswered Recent".',
                )
            ],
        )
        sources = {
            "frontend/src/pages/Home.tsx": (
                "export default function Home(){ return <main><p>Home</p></main>; }"
            )
        }
        joined = "\n".join(
            verify_plan_contracts(plan, sources).get("frontend/src/pages/Home.tsx", [])
        )
        self.assertNotIn("How does React state update?", joined)
        self.assertNotIn("SO Python Unanswered Recent", joined)

    def test_plan_contract_linter_flags_unresolved_relative_import(self):
        plan = Plan(
            "demo",
            "",
            [
                Section("frontend/src/pages/ShelfDetail.tsx", [], "Page."),
                Section("frontend/src/pages/Home.tsx", [], "Page."),
                Section("frontend/src/App.tsx", [], "Page."),
            ],
        )
        sources = {
            "frontend/src/pages/ShelfDetail.tsx": (
                'import { ConfirmDeleteDialog } from "../ConfirmDeleteDialog";\n'
                "export default function ShelfDetail(){ return <div/>; }"
            ),
            "frontend/src/pages/Home.tsx": (
                'import { Layout } from "../components";\nimport { api } from "../api";\n'
                "export default function Home(){ return <div/>; }"
            ),
            "frontend/src/App.tsx": (
                'import { Layout } from "./components";\nimport { request } from "./http";\n'
                "export default function App(){ return <div/>; }"
            ),
            "frontend/src/components.tsx": "export function Layout(){ return <div/>; }",
            "frontend/src/api.ts": "export const api = {};",
        }
        diags = verify_plan_contracts(plan, sources)
        shelf = "\n".join(diags.get("frontend/src/pages/ShelfDetail.tsx", []))
        self.assertIn("ConfirmDeleteDialog", shelf)
        # Planned and template modules resolve, so they are never flagged.
        self.assertNotIn("imports", "\n".join(diags.get("frontend/src/pages/Home.tsx", [])))
        self.assertNotIn("imports", "\n".join(diags.get("frontend/src/App.tsx", [])))

    def test_plan_contract_linter_attributes_global_control_to_layout(self):
        plan = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/components.tsx",
                    [],
                    'The persistent Layout renders the header. Clicking "Take a note"(role=button) '
                    "opens the editor.",
                ),
                Section("frontend/src/pages/Home.tsx", [], 'Required: button "Take a note".'),
            ],
        )
        sources = {
            "frontend/src/components.tsx": 'export function Layout({children}:any){ return <header>{children}</header>; }',
            "frontend/src/pages/Home.tsx": "export default function Home(){ return <p>Home</p>; }",
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertIn("frontend/src/components.tsx", diags)
        self.assertNotIn("frontend/src/pages/Home.tsx", diags)

    def test_plan_contract_linter_accepts_rendered_button_text(self):
        plan = Plan(
            "demo",
            "",
            [Section("frontend/src/pages/Home.tsx", [], 'Entry. button "Take a note", tab "Archived".')],
        )
        sources = {
            "frontend/src/pages/Home.tsx": (
                'export default function Home(){ return <div>'
                '<button type="button">Take a note</button>'
                '<span role="tab">{"Archived"}</span>'
                '</div>; }'
            )
        }
        self.assertNotIn(
            "frontend/src/pages/Home.tsx", verify_plan_contracts(plan, sources)
        )

    def test_plan_contract_linter_ignores_placeholder_aria_labels(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Search.tsx",
                    [],
                    'Each result uses <section aria-label={`Tag ${name}`}>; never '
                    '<article aria-label="..."> or <div aria-label="…">.',
                )
            ],
        )
        sources = {
            "frontend/src/pages/Search.tsx": (
                "export default function Search() { return <section aria-label=\"Search results\" />; }\n"
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertNotIn("frontend/src/pages/Search.tsx", diags)

    def test_plan_contract_linter_flags_store_provider_not_rendered(self):
        plan = Plan("demo", "", [])
        store = (
            'import { createContext, useContext } from "react";\n'
            "const Ctx = createContext({});\n"
            "export function AppProvider({ children }: { children: any }) { return <Ctx.Provider value={{}}>{children}</Ctx.Provider>; }\n"
            "export function useApp() { return useContext(Ctx); }\n"
        )
        page = 'import { useApp } from "../store";\nexport default function Home() { useApp(); return <p>Home</p>; }\n'
        sources = {
            "frontend/src/store.tsx": store,
            "frontend/src/pages/Home.tsx": page,
            "frontend/src/components.tsx": (
                "export function Layout({ children }: { children: any }) { return <>{children}</>; }\n"
            ),
            "frontend/src/App.tsx": (
                'import { Layout } from "./components";\nimport Home from "./pages/Home";\n'
                "export function App() { return <Layout><Home /></Layout>; }\n"
            ),
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertIn("frontend/src/App.tsx", diags)
        self.assertTrue(
            any("AppProvider" in message and "does not render" in message for message in diags["frontend/src/App.tsx"]),
            msg=f"Unexpected App.tsx diags: {diags['frontend/src/App.tsx']}",
        )

        sources["frontend/src/App.tsx"] = (
            'import { AppProvider } from "./store";\nimport { Layout } from "./components";\n'
            'import Home from "./pages/Home";\n'
            "export function App() { return <AppProvider><Layout><Home /></Layout></AppProvider>; }\n"
        )
        self.assertNotIn("frontend/src/App.tsx", verify_plan_contracts(plan, sources))

    def test_layout_using_store_hook_must_render_inside_provider(self):
        plan = Plan("demo", "", [])
        store = (
            'const Ctx = { user: null };\n'
            "export function AppProvider({ children }: { children: any }) { return <>{children}</>; }\n"
            "export function useSession() { return Ctx; }\n"
        )
        chrome = 'import { useSession } from "./store";\nexport function Layout({ children }: any) { useSession(); return <div>{children}</div>; }\n'
        page = "export default function Home() { return <p>Home</p>; }\n"
        sources = {
            "frontend/src/store.tsx": store,
            "frontend/src/components.tsx": chrome,
            "frontend/src/pages/Home.tsx": page,
            "frontend/src/App.tsx": (
                'import { Layout } from "./components";\nimport { AppProvider } from "./store";\n'
                'import Home from "./pages/Home";\n'
                "export function App() { return <Layout><AppProvider><Home /></AppProvider></Layout>; }\n"
            ),
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertTrue(any("Layout> calls a store hook" in m for m in diags.get("frontend/src/App.tsx", [])))

        sources["frontend/src/App.tsx"] = (
            'import { Layout } from "./components";\nimport { AppProvider } from "./store";\n'
            'import Home from "./pages/Home";\n'
            "export function App() { return <AppProvider><Layout><Home /></Layout></AppProvider>; }\n"
        )
        self.assertNotIn("frontend/src/App.tsx", verify_plan_contracts(plan, sources))

    def test_plan_contract_linter_flags_missing_declared_alert_text(self):
        plan = Plan(
            "demo",
            "",
            [Section("frontend/src/pages/Login.tsx", [], 'Required controls: alert "Enter your password".')],
        )
        sources = {
            "frontend/src/pages/Login.tsx": (
                'export default function Login() { return <div role="alert">Enter your account and password.</div>; }\n'
            )
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertIn("frontend/src/pages/Login.tsx", diags)
        self.assertTrue(
            any("Enter your password" in message for message in diags["frontend/src/pages/Login.tsx"])
        )

        sources["frontend/src/pages/Login.tsx"] = (
            'export default function Login() { return <div role="alert" aria-label="Enter your password">'
            "Enter your password</div>; }\n"
        )
        self.assertNotIn("frontend/src/pages/Login.tsx", verify_plan_contracts(plan, sources))

    def test_a_templated_aria_label_satisfies_enumerated_plan_labels(self):
        plan = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Search.tsx",
                    [],
                    'Render `<section aria-label="Tag python">` and `<section aria-label="Tag node.js">`.',
                )
            ],
        )
        sources = {
            "frontend/src/pages/Search.tsx": (
                "export default function Search({ tags }: any) { return <div>"
                "{tags.map((tag: any) => <section key={tag.name} aria-label={`Tag ${tag.name}`}>{tag.name}</section>)}"
                "</div>; }\n"
            )
        }
        self.assertNotIn("frontend/src/pages/Search.tsx", verify_plan_contracts(plan, sources))

        sources["frontend/src/pages/Search.tsx"] = (
            "export default function Search() { return <p>No tags</p>; }\n"
        )
        self.assertIn("frontend/src/pages/Search.tsx", verify_plan_contracts(plan, sources))

    def test_a_seeded_record_label_is_satisfied_by_its_per_item_template(self):
        plan = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Detail.tsx",
                    [],
                    'Each comment renders as `<section aria-label="Comment Can you share what you tried so far?">`.',
                )
            ],
        )
        path = "frontend/src/pages/Detail.tsx"
        sources = {
            path: (
                "export default function Detail({ comments }: any) { return <div>"
                "{comments.map((comment: any) => <section key={comment.id} "
                "aria-label={`Comment ${comment.body}`}>{comment.body}</section>)}</div>; }\n"
            )
        }
        self.assertNotIn(path, verify_plan_contracts(plan, sources))

        # A short name is still required exactly; a one-word static head does not satisfy it.
        plan.sections[0].body = 'Render `<section aria-label="Question post">`.'
        sources[path] = (
            "export default function Detail({ question }: any) { return "
            "<section aria-label={`Question ${question.title}`}>{question.title}</section>; }\n"
        )
        self.assertIn(path, verify_plan_contracts(plan, sources))

    def test_a_pipe_separated_label_needs_every_alternative(self):
        plan = Plan(
            "demo",
            "",
            [Section("frontend/src/pages/Detail.tsx", [], 'Render `<span aria-label="Asked|Modified|View count">`.')],
        )
        sources = {
            "frontend/src/pages/Detail.tsx": (
                "export default function Detail() { return <div>"
                '<span role="status" aria-label="Asked">Asked</span>'
                '<span role="status" aria-label="Modified">Modified</span>'
                '<span role="status" aria-label="View count">42</span>'
                "</div>; }\n"
            )
        }
        self.assertNotIn("frontend/src/pages/Detail.tsx", verify_plan_contracts(plan, sources))

        sources["frontend/src/pages/Detail.tsx"] = sources["frontend/src/pages/Detail.tsx"].replace(
            ' aria-label="View count"', ""
        )
        self.assertIn("frontend/src/pages/Detail.tsx", verify_plan_contracts(plan, sources))

    def test_a_two_word_template_prefix_covers_enumerated_region_names(self):
        plan = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Detail.tsx",
                    [],
                    'Render `<section aria-label="Answer by <display name>">` for each answer.',
                )
            ],
        )
        sources = {
            "frontend/src/pages/Detail.tsx": (
                "export default function Detail({ answers }: any) { return <div>"
                "{answers.map((answer: any) => <section key={answer.id} "
                "aria-label={`Answer by ${answer.author.displayName}`}>{answer.body}</section>)}"
                "</div>; }\n"
            )
        }
        self.assertNotIn("frontend/src/pages/Detail.tsx", verify_plan_contracts(plan, sources))

    def test_plan_contract_linter_requires_aria_label_on_named_status(self):
        plan = Plan(
            "demo",
            "",
            [Section("frontend/src/pages/Home.tsx", [], 'Required controls: status "Note archived".')],
        )
        sources = {
            "frontend/src/pages/Home.tsx": (
                'export default function Home() { return <p role="status">Note archived</p>; }\n'
            )
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertTrue(any("aria-label" in message for message in diags["frontend/src/pages/Home.tsx"]))

    def test_plan_contract_linter_flags_searchbox_without_search_input(self):
        plan = Plan(
            "demo",
            "",
            [Section("frontend/src/pages/Home.tsx", [], 'Required controls: searchbox "Search".')],
        )
        sources = {
            "frontend/src/pages/Home.tsx": (
                'export default function Home() { return <input type="text" aria-label="Search" />; }\n'
            )
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertIn("frontend/src/pages/Home.tsx", diags)
        self.assertTrue(any("searchbox" in message for message in diags["frontend/src/pages/Home.tsx"]))

        sources["frontend/src/pages/Home.tsx"] = (
            'export default function Home() { return <input type="search" aria-label="Search" />; }\n'
        )
        self.assertNotIn("frontend/src/pages/Home.tsx", verify_plan_contracts(plan, sources))

    def test_plan_contract_linter_flags_plaintext_seeded_passwords(self):
        plan = Plan("demo", "", [])
        auth = (
            'import { scryptSync, timingSafeEqual } from "node:crypto";\n'
            "export function verifyPassword(account: any, password: string) {\n"
            '  const stored = account.password;\n  const separator = stored.indexOf(":");\n'
            '  return timingSafeEqual(Buffer.from(stored.slice(separator + 1), "hex"), '
            "scryptSync(password, stored.slice(0, separator), 32));\n"
            "}\n"
        )
        seed = (
            'import type Database from "better-sqlite3";\n'
            "export function seed(db: any) {\n"
            "  const rows = [{ email: \"ctrip_user@example.com\", password: \"Travel1234\" }];\n"
            '  const insert = db.prepare("INSERT INTO accounts (email, password) VALUES (?, ?)");\n'
            "  for (const row of rows) insert.run(row.email, row.password);\n"
            "}\n"
        )
        sources = {"backend/src/auth.ts": auth, "backend/src/seed.ts": seed}
        diags = verify_plan_contracts(plan, sources)
        self.assertIn("backend/src/seed.ts", diags)
        self.assertTrue(
            any("plaintext" in message for message in diags["backend/src/seed.ts"]),
            msg=f"Unexpected seed.ts diags: {diags['backend/src/seed.ts']}",
        )

        sources["backend/src/seed.ts"] = seed.replace(
            'password: "Travel1234"',
            'password: hashPassword("Travel1234")',
        ) + '\nfunction hashPassword(value: string): string { return "salt:" + value; }\n'
        self.assertNotIn("backend/src/seed.ts", verify_plan_contracts(plan, sources))

    def test_fatal_provider_error_aborts_immediately_without_writing_stubs(self):
        class FakePermissionDeniedError(Exception):
            status_code = 403

        with tempfile.TemporaryDirectory() as directory:
            req_dir = Path(directory) / "req"
            out_dir = Path(directory) / "out"
            req_dir.mkdir()
            (req_dir / "requirements.yaml").write_text("id: ROOT\nname: BookStack knowledge base\n", encoding="utf-8")

            with patch("appgen.compiler.load_dotenv"), patch("appgen.compiler.OpenAI"), patch.dict(
                os.environ, {"OPENAI_API_KEY": "sk-secret1234567890abcdef", "OPENAI_BASE_URL": "https://offline.example/v1", "MODEL": "deepseek-v4-flash"}
            ):
                compiler = Compiler(req_dir, out_dir)
                compiler.install = Mock()
                compiler.model.client.chat.completions.create.side_effect = FakePermissionDeniedError(
                    "403 Model not allowed for Bearer sk-secret1234567890abcdef"
                )
                with self.assertRaises(FatalProviderError) as ctx:
                    compiler.compile()

            self.assertNotIn("sk-secret1234567890abcdef", str(ctx.exception))
            self.assertIn("[REDACTED]", str(ctx.exception))
            # Warmup runs a single file synchronously and aborts before writing anygeneration-stub
            stubs = [s for s in compiler.report["stages"] if s["stage"] == "generation-stub"]
            self.assertEqual(stubs, [])
            self.assertFalse((out_dir / "backend/src/routes.ts").exists())

            # Verify main.py exits 1 immediately without calling salvage()
            with patch("appgen.compiler.Compiler") as mock_cls, patch(
                "appgen.compiler.describe_environment"
            ), patch("appgen.compiler.salvage") as mock_salvage:
                instance = mock_cls.return_value
                instance.compile.side_effect = FatalProviderError("403 forbidden")
                with self.assertRaises(SystemExit) as exit_ctx:
                    cli_main.main([str(req_dir), "--output-dir", str(out_dir)])
                self.assertEqual(exit_ctx.exception.code, 1)
                mock_salvage.assert_not_called()

    def test_reasoning_tiers_route_fast_standard_and_deep(self):
        self.assertEqual(classify_reasoning_tier("backend/src/schema.sql", "tables", phase="generation"), "standard")
        self.assertEqual(classify_reasoning_tier("frontend/src/api.ts", "short", phase="generation"), "standard")
        self.assertEqual(classify_reasoning_tier("frontend/src/style.css", "css", phase="generation"), "fast")
        self.assertEqual(classify_reasoning_tier("backend/src/routes.ts", "short", phase="generation"), "fast")
        self.assertEqual(classify_reasoning_tier("frontend/src/App.tsx", "x" * 800, phase="generation"), "standard")
        self.assertEqual(classify_reasoning_tier("frontend/src/App.tsx", "x" * 800, phase="generation", compact=True), "fast")
        self.assertEqual(classify_reasoning_tier("backend/src/routes.ts", "", phase="repair", repeat_count=0), "standard")
        self.assertEqual(classify_reasoning_tier("backend/src/routes.ts", "", phase="repair", repeat_count=1), "deep")

        with patch("appgen.compiler.load_dotenv"), patch("appgen.compiler.OpenAI"), patch.dict(
            os.environ, {"OPENAI_API_KEY": "offline", "OPENAI_BASE_URL": "https://offline.example/v1", "MODEL": "deepseek-flash", "MODEL_REASONING": "low"}
        ):
            model = Model()
            model.client.chat.completions.create.return_value = SimpleNamespace(
                usage=None,
                choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="ok"))],
            )
            model.ask("sys", "usr", phase="repair", target="a.ts", tier="fast")
            self.assertEqual(
                model.client.chat.completions.create.call_args.kwargs["extra_body"],
                {"thinking": {"type": "disabled"}},
            )
            self.assertNotIn("reasoning_effort", model.client.chat.completions.create.call_args.kwargs)

            model.ask("sys", "usr", phase="repair", target="a.ts", tier="deep")
            self.assertEqual(
                model.client.chat.completions.create.call_args.kwargs["extra_body"],
                {"thinking": {"type": "enabled"}},
            )
            self.assertEqual(model.client.chat.completions.create.call_args.kwargs["reasoning_effort"], "medium")

    def test_anti_double_layout_and_api_wire_alignment_gates(self):
        bp = Plan(
            "demo",
            "",
            [
                Section("backend/src/routes.ts", [], "`export function registerRoutes(app, db)`"),
                Section("frontend/src/api.ts", [], "api"),
                Section("frontend/src/components.tsx", [], "export function Layout()"),
                Section("frontend/src/pages/Public.tsx", [], "export function HomePage()"),
                Section("frontend/src/App.tsx", [], "export function App()"),
            ],
        )
        sources = {
            "backend/src/routes.ts": (
                'export function registerRoutes(app: any, db: any) {\n'
                '  app.post("/api/session", (req: any, res: any) => {\n'
                '    const { account, password } = req.body;\n'
                '    res.json({ user: { account } });\n'
                "  });\n"
                '  app.get("/api/orders/:id", (_req: any, res: any) => res.json({ order: {} }));\n'
                "}\n"
            ),
            "frontend/src/api.ts": (
                'import { get, post } from "./http";\n'
                'export const login = (a: string, p: string) => post("/api/session", { account: a, password: p });\n'
                'export const loadOrder = (id: number) => get(`/api/orders/${id}?full=1`);\n'
                'export const brokenCall = () => post("/api/auth/signin", {});\n'
            ),
            "frontend/src/components.tsx": "export function Layout({ children }: any) { return <header>{children}</header>; }\n",
            "frontend/src/pages/Public.tsx": "import { Layout } from '../components';\nexport function HomePage() { return <Layout><p>Hi</p></Layout>; }\n",
            "frontend/src/App.tsx": "import { Layout } from './components';\nexport function App() { return <Layout><div /></Layout>; }\n",
        }
        wire = extract_backend_wire_contract(sources)
        self.assertIn("POST /api/session", wire)
        self.assertIn("account, password", wire)
        self.assertIn("{ user:", wire)

        diags = verify_plan_contracts(bp, sources)
        self.assertIn("frontend/src/pages/Public.tsx", diags)
        self.assertNotIn("frontend/src/components.tsx", diags)
        self.assertTrue(any("renders <Layout>" in m for m in diags["frontend/src/pages/Public.tsx"]))
        self.assertIn("frontend/src/api.ts", diags)
        self.assertTrue(any("/api/auth/signin" in m for m in diags["frontend/src/api.ts"]))
        self.assertFalse(any("/api/orders" in m for m in diags["frontend/src/api.ts"]))

    def test_prepared_statement_with_missing_bindings_is_flagged(self):
        from appgen.harness import _sql_parameter_issues

        broken = (
            'const setPinned = (pinned: number) => db.prepare(`UPDATE "Note" SET "pinned" = ?, '
            '"updated_at" = CURRENT_TIMESTAMP WHERE "id" = ?`);\n'
            "const pinStmt = setPinned(1);\n"
            "pinStmt.run(id);\n"
        )
        issues = _sql_parameter_issues(broken)
        self.assertTrue(any("pinStmt declares 2 SQL placeholders" in i for i in issues))

    def test_prepared_statement_with_extra_bindings_is_flagged(self):
        from appgen.harness import _sql_parameter_issues

        broken = (
            'const stmt = db.prepare(`SELECT "id" FROM "T" WHERE lower("name") = lower(?)`);\n'
            "stmt.all(q, q);\n"
        )
        issues = _sql_parameter_issues(broken)
        self.assertTrue(any("Too many parameter" in i for i in issues))

        interpolated = (
            'const stmt = db.prepare(`SELECT "id" FROM "T" WHERE "a" = ? ${extra}`);\n'
            "stmt.all(q, q);\n"
        )
        self.assertEqual(_sql_parameter_issues(interpolated), [])

    def test_redeclared_statement_names_are_scoped_to_their_helper(self):
        from appgen.harness import _sql_parameter_issues

        source = (
            "function seedUsers(db: any): void {\n"
            "  const exists = db.prepare('SELECT \"id\" FROM \"User\" WHERE \"email\" = ?');\n"
            "  const insert = db.prepare('INSERT INTO \"User\" (\"email\") VALUES (?)');\n"
            "  for (const account of ACCOUNTS) {\n"
            "    exists.get(account.email);\n"
            "    insert.run(account.email);\n"
            "  }\n"
            "}\n"
            "function seedTrains(db: any): void {\n"
            "  const exists = db.prepare('SELECT \"id\" FROM \"Train\" WHERE \"a\" = ? AND \"b\" = ? AND \"c\" = ?');\n"
            "  exists.get(1, 2, 3);\n"
            "}\n"
        )
        self.assertEqual(_sql_parameter_issues(source), [])

    def test_json_wrapper_second_argument_keys_are_request_body_keys(self):
        from appgen.harness import _body_object_keys

        source = (
            "async function postJson(path: string, body?: unknown): Promise<any> {\n"
            "  return request(path, { method: 'POST', body: JSON.stringify(body) });\n"
            "}\n"
            "const payload = await postJson('/api/login', { identity: identity, password: password });\n"
            "const order = await postJson('/api/orders', { train_id: id, passenger_id: pid });\n"
        )
        keys = _body_object_keys(source)
        self.assertTrue({"identity", "password", "train_id", "passenger_id"} <= keys)

    def test_client_dropping_the_field_error_envelope_is_flagged(self):
        from appgen.harness import _field_error_envelope_issues

        backend = (
            "res.status(401).json({\n"
            '  error: "The email or password does not match any account",\n'
            '  errors: { email: "No account found with this email" },\n'
            "});\n"
        )
        page = (
            "export default function Login() {\n"
            "  const onError = (message: string) => {\n"
            '    if (message.includes("No account found")) return "specific";\n'
            '    return "The email or password does not match any account";\n'
            "  };\n"
            "  return null;\n"
            "}\n"
        )
        mapper = (
            "if (!response.ok) {\n"
            "  let message = data.error;\n"
            "  throw new ApiError(message, response.status);\n"
            "}\n"
        )
        sources = {
            "backend/src/routes-auth.ts": backend,
            "frontend/src/pages/Login.tsx": page,
            "frontend/src/api.ts": mapper,
        }
        diags = _field_error_envelope_issues(sources)
        self.assertTrue(any("errors" in m for m in diags.get("frontend/src/api.ts", [])))

        handled = (
            "if (!response.ok) {\n"
            "  const field = data.errors ? Object.values(data.errors)[0] : undefined;\n"
            "  const message = typeof field === 'string' ? field : data.error;\n"
            "  throw new ApiError(message, response.status);\n"
            "}\n"
        )
        sources["frontend/src/api.ts"] = handled
        self.assertEqual(_field_error_envelope_issues(sources), {})

        # The probe is also the top-level error, so it reaches the page without `errors`.
        sources["backend/src/routes-auth.ts"] = backend.replace(
            'error: "The email or password does not match any account"',
            'error: "No account found with this email"',
        )
        sources["frontend/src/api.ts"] = mapper
        self.assertEqual(_field_error_envelope_issues(sources), {})

    def test_detail_response_built_by_a_helper_is_unknown_not_error_only(self):
        from appgen.harness import _detail_response_keys

        src = (
            "app.get('/api/questions/:id', (req, res) => {\n"
            "  if (!row) {\n"
            "    res.status(404).json({ error: 'Question not found' });\n"
            "    return;\n"
            "  }\n"
            "  sendDetail(res, 200, serializeDetail(db, row, viewerId));\n"
            "});\n"
        )
        self.assertIsNone(_detail_response_keys(src))

    def test_detail_guard_accepting_a_vote_delta_is_flagged(self):
        from appgen.harness import _detail_delta_guard_issues

        store = (
            "function isQuestionDetail(value: unknown): value is QuestionDetail {\n"
            "  const candidate = value as QuestionDetail;\n"
            "  return (\n"
            "    Array.isArray(candidate.answers) &&\n"
            "    Array.isArray(candidate.comments) &&\n"
            "    Array.isArray(candidate.revisions)\n"
            "  );\n"
            "}\n"
            "async function vote(id: string): Promise<void> {\n"
            "  const result = await apiVoteQuestion(id, 1);\n"
            "  if (isQuestionDetail(result)) {\n"
            "    applyDetail(result);\n"
            "    return;\n"
            "  }\n"
            "}\n"
        )
        diags = _detail_delta_guard_issues({"frontend/src/store.tsx": store})
        self.assertTrue(
            any("accepts any normalized detail" in m for m in diags.get("frontend/src/store.tsx", []))
        )

        strict = store.replace(
            "    Array.isArray(candidate.revisions)\n",
            "    typeof candidate.id === 'string'\n",
        )
        self.assertEqual(_detail_delta_guard_issues({"frontend/src/store.tsx": strict}), {})

    def test_page_rendering_an_unserialized_subresource_is_flagged(self):
        from appgen.harness import _subresource_collection_unfetched_issues

        backend = (
            "app.get('/api/questions/:id', (req, res) => {\n"
            "  res.json({ id: 1, title: 'T', answers: [], comments: [] });\n"
            "});\n"
            "app.get('/api/questions/:id/revisions', (req, res) => {\n"
            "  res.json({ revisions: [] });\n"
            "});\n"
        )
        api = (
            "export async function getQuestionRevisions(id: string) {\n"
            "  return request(`/api/questions/${id}/revisions`);\n"
            "}\n"
        )
        page = (
            "export default function Detail() {\n"
            "  const question = useQuestion();\n"
            "  const revisions = question && Array.isArray(question.revisions) ? question.revisions : [];\n"
            '  return <section aria-label="Revision history">{revisions.map((r) => <p key={r.id}>{r.summary}</p>)}</section>;\n'
            "}\n"
        )
        sources = {
            "backend/src/routes.ts": backend,
            "frontend/src/api.ts": api,
            "frontend/src/pages/Detail.tsx": page,
        }
        diags = _subresource_collection_unfetched_issues(sources)
        self.assertTrue(
            any("revisions" in m for m in diags.get("frontend/src/pages/Detail.tsx", []))
        )

        sources["frontend/src/pages/Detail.tsx"] = page.replace(
            "  const revisions = question && Array.isArray(question.revisions) ? question.revisions : [];\n",
            "  const revisions = useRevisions();\n",
        ).replace(
            "export default function Detail() {\n",
            "export default function Detail() {\n"
            "  const question = useQuestion();\n"
            "  void getQuestionRevisions(question.id);\n",
        )
        self.assertEqual(_subresource_collection_unfetched_issues(sources), {})

    def test_nested_vote_state_missing_from_the_client_reader_is_flagged(self):
        from appgen.harness import _nested_vote_state_dropped_issues

        backend = (
            "app.get('/api/questions/:id', (req, res) => {\n"
            "  res.json({ id: 1, title: 'T', votes: { upvoted: true }, answers: [] });\n"
            "});\n"
        )
        api = (
            "const VOTE_STATE_KEYS = ['voted', 'upvoted'];\n"
            "function readVote(record) { return record.upvoted; }\n"
        )
        diags = _nested_vote_state_dropped_issues(
            {"backend/src/routes.ts": backend, "frontend/src/api.ts": api}
        )
        self.assertTrue(any("nested `votes`" in m for m in diags.get("frontend/src/api.ts", [])))

        merged = api.replace(
            "function readVote(record) { return record.upvoted; }\n",
            "function readVote(record) { return { ...record, ...record.votes }.upvoted; }\n",
        )
        self.assertEqual(
            _nested_vote_state_dropped_issues(
                {"backend/src/routes.ts": backend, "frontend/src/api.ts": merged}
            ),
            {},
        )

    def test_edited_marker_without_a_serialized_flag_is_flagged(self):
        from appgen.harness import _edited_marker_missing_issues

        backend = (
            "app.get('/api/records/:id', (req, res) => {\n"
            "  res.json({ id: 1, title: 'T', revisions: [] });\n"
            "});\n"
        )
        page = (
            "export default function Detail() {\n"
            "  const record = useRecord();\n"
            "  return record.edited ? <p>edited</p> : null;\n"
            "}\n"
        )
        api = "function normalize(source) { return { edited: asBoolean(source.edited) }; }\n"
        sources = {
            "backend/src/routes.ts": backend,
            "frontend/src/pages/Detail.tsx": page,
            "frontend/src/api.ts": api,
        }
        diags = _edited_marker_missing_issues(sources)
        self.assertTrue(any("edited" in m for m in diags.get("frontend/src/api.ts", [])))

        sources["frontend/src/api.ts"] = (
            "function normalize(source, revisions) { return { edited: revisions.length > 0 }; }\n"
        )
        self.assertEqual(_edited_marker_missing_issues(sources), {})

    def test_detail_without_vote_state_is_flagged_when_pressed_is_bound(self):
        from appgen.harness import _detail_vote_state_missing_issues

        bp = Plan(
            "demo",
            "",
            [Section("frontend/src/pages/Detail.tsx", [], "Render aria-pressed on Up vote.")],
        )
        backend = (
            "app.get('/api/records/:id', (req, res) => {\n"
            "  res.json({ id: 1, title: 'T' });\n"
            "});\n"
        )
        page = (
            "export default function Detail({ record }) {\n"
            "  return <button aria-pressed={record.myVote === 1}>Up vote</button>;\n"
            "}\n"
        )
        sources = {
            "backend/src/routes.ts": backend,
            "frontend/src/pages/Detail.tsx": page,
        }
        diags = _detail_vote_state_missing_issues(bp, sources)
        self.assertTrue(any("vote state" in m for m in diags.get("backend/src/routes.ts", [])))

        sources["backend/src/routes.ts"] = backend.replace(
            "{ id: 1, title: 'T' }",
            "{ id: 1, title: 'T', votes: { upvoted: true } }",
        )
        self.assertEqual(_detail_vote_state_missing_issues(bp, sources), {})

    def test_tag_suggestion_endpoint_filtered_by_query_is_flagged(self):
        from appgen.harness import _tag_catalog_filtered_issues

        bp = Plan(
            "demo",
            "A tag suggestion region lists the tag catalog the endpoint returns.",
            [Section("backend/src/routes.ts", [], "Serve the tag catalog for the suggestion list.")],
        )
        filtered = (
            'app.get("/api/tags", (req, res) => {\n'
            "  const q = String(req.query.q ?? '').trim();\n"
            "  if (!q) { res.json({ tags: [] }); return; }\n"
            '  const rows = db.prepare("SELECT name FROM Tag WHERE instr(lower(name), ?) > 0").all(q);\n'
            "  res.json({ tags: rows });\n"
            "});\n"
        )
        sources = {"backend/src/routes.ts": filtered}
        diags = _tag_catalog_filtered_issues(bp, sources)
        self.assertTrue(any("tag catalog" in m for m in diags.get("backend/src/routes.ts", [])))

        sources["backend/src/routes.ts"] = (
            'app.get("/api/tags", (req, res) => {\n'
            '  const rows = db.prepare("SELECT name FROM Tag ORDER BY name").all();\n'
            "  res.json({ tags: rows });\n"
            "});\n"
        )
        self.assertEqual(_tag_catalog_filtered_issues(bp, sources), {})

        # Without the plan requirement there is nothing to enforce.
        sources["backend/src/routes.ts"] = filtered
        bare = Plan("demo", "", [Section("backend/src/routes.ts", [], "Serve tags.")])
        self.assertEqual(_tag_catalog_filtered_issues(bare, sources), {})

    def test_upvote_sending_minus_one_to_cancel_is_flagged(self):
        bp = Plan("demo", "", [])
        path = "frontend/src/pages/QuestionDetail.tsx"
        sources = {
            path: (
                "void handleQuestionVote(question.voted ? -1 : 1);\n"
                "<button>Up vote</button>\n<button>Down vote</button>\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("downvote direction" in m for m in diags.get(path, [])))

        # Sending the same direction again (the endpoint toggles it) is correct.
        sources[path] = (
            "void handleQuestionVote(1);\n"
            "<button>Up vote</button>\n<button>Down vote</button>\n"
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

        # Without a Down vote control, -1 does not name a direction.
        sources[path] = "void handleQuestionVote(question.voted ? -1 : 1);\n<button>Up vote</button>\n"
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_paraphrased_field_label_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Detail.tsx",
                    [],
                    'Required controls for this page (exact accessible role and name):\n'
                    '- `/detail`: region "Question post"; textbox "Comment"; textbox "Your Answer"\n',
                )
            ],
        )
        path = "frontend/src/pages/Detail.tsx"
        sources = {
            path: (
                '<textarea aria-label="Your comment" placeholder="Your comment"></textarea>\n'
                '<textarea aria-label="Your Answer" placeholder="Your Answer"></textarea>\n'
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any('"Comment"' in m and '"Your comment"' in m for m in diags.get(path, [])))
        self.assertFalse(any('"Your Answer"' in m for m in diags.get(path, [])))

        sources[path] = (
            '<textarea aria-label="Comment" placeholder="Comment"></textarea>\n'
            '<textarea aria-label="Your Answer" placeholder="Your Answer"></textarea>\n'
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_one_error_slot_for_two_required_messages_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Login.tsx",
                    [],
                    "Empty credentials show Email cannot be empty and Password cannot be empty.",
                )
            ],
        )
        path = "frontend/src/pages/Login.tsx"
        sources = {
            path: (
                "function submit() {\n"
                "  if (!email) { setError('Email cannot be empty'); return; }\n"
                "  if (!password) { setError('Password cannot be empty'); return; }\n"
                "}\n"
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("single-value setError" in m for m in diags.get(path, [])))

        sources[path] = (
            "function submit() {\n"
            "  const next = {};\n"
            "  if (!email) next.email = 'Email cannot be empty';\n"
            "  if (!password) next.password = 'Password cannot be empty';\n"
            "  setFieldErrors(next);\n"
            "}\n"
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_revision_history_without_bodies_is_flagged(self):
        bp = Plan(
            "demo",
            "The edit records the reason and old/new body under Revision history.",
            [
                Section(
                    "frontend/src/pages/Detail.tsx",
                    [],
                    'Render <section aria-label="Revision history"> with the fetched revisions.',
                )
            ],
        )
        path = "frontend/src/pages/Detail.tsx"
        sources = {
            path: (
                '<section aria-label="Revision history">\n'
                "  {revisions.map((revision) => (\n"
                "    <p>{revision.summary}</p>\n"
                "  ))}\n"
                "</section>\n"
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("old/new body" in m for m in diags.get(path, [])))

        sources[path] = (
            '<section aria-label="Revision history">\n'
            "  {revisions.map((revision) => (\n"
            "    <p>{revision.summary}</p>\n"
            "    <p>{revision.oldBody} {revision.newBody}</p>\n"
            "  ))}\n"
            "</section>\n"
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_request_body_key_not_in_the_route_contract_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "backend/src/routes-pages.ts",
                    [],
                    "Routes owned by this file:\n"
                    "- `POST /api/books/:bookId/pages`\n"
                    "  - Body: `{ title, content }`.\n"
                    "- `PUT /api/pages/:id`\n"
                    "  - Body: `{ title, content }`.\n",
                )
            ],
        )
        path = "frontend/src/api.ts"
        sources = {
            path: (
                "export async function createPage(bookId: string, input: PageInput): Promise<Page> {\n"
                "  const data = await requestJson(\n"
                "    `/api/books/${encodeURIComponent(bookId)}/pages`,\n"
                '    { method: "POST", body: JSON.stringify({ title: input.title, body: input.body }) }\n'
                "  );\n"
                "  return normalizePage(data);\n"
                "}\n"
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("route contract" in m for m in diags.get(path, [])))

        sources[path] = (
            "export async function createPage(bookId: string, input: PageInput): Promise<Page> {\n"
            "  const data = await requestJson(\n"
            "    `/api/books/${encodeURIComponent(bookId)}/pages`,\n"
            '    { method: "POST", body: JSON.stringify({ title: input.title, content: input.body }) }\n'
            "  );\n"
            "  return normalizePage(data);\n"
            "}\n"
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_named_surface_must_expose_a_region(self):
        from appgen.harness import _named_surface_issues

        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Home.tsx",
                    [],
                    "Named surfaces this page keeps visible: render each one as a region with that "
                    'exact accessible name (`<section aria-label="…">`) wrapped around the surface:\n'
                    '- region "Ticket search"',
                )
            ],
        )
        path = "frontend/src/pages/Home.tsx"
        sources = {path: "<h1>Ticket search</h1>\n"}
        diags = _named_surface_issues(bp, sources)
        self.assertTrue(any('"Ticket search"' in m for m in diags.get(path, [])))

        sources[path] = '<section aria-label="Ticket search"><h1>Ticket search</h1></section>\n'
        self.assertEqual(_named_surface_issues(bp, sources), {})

    def test_navigation_missing_the_home_link_is_flagged(self):
        from appgen.harness import _home_link_issues

        bp = Plan(
            "demo",
            "The persistent navigation renders a link whose accessible name is exactly `Home`; "
            "the requirements return to Home by that name.",
            [Section("frontend/src/components.tsx", [], "Render the layout.")],
        )
        path = "frontend/src/components.tsx"
        sources = {
            path: '<nav aria-label="Main"><Link href="/trains">Booking</Link></nav>\n'
        }
        diags = _home_link_issues(bp, sources)
        self.assertTrue(any('"Home"' in m for m in diags.get(path, [])))

        sources[path] = (
            '<nav aria-label="Main"><Link href="/">Home</Link>'
            '<Link href="/trains">Booking</Link></nav>\n'
        )
        self.assertEqual(_home_link_issues(bp, sources), {})

        bare = Plan("demo", "", [Section(path, [], "Render the layout.")])
        self.assertEqual(_home_link_issues(bare, sources), {})

    def test_home_link_inside_a_nav_wrapper_component_is_clean(self):
        from appgen.harness import _home_link_issues

        bp = Plan(
            "demo",
            "The requirements return to Home by that name.",
            [Section("frontend/src/components.tsx", [], "Render the layout.")],
        )
        sources = {
            "frontend/src/components.tsx": (
                '<PersonalCenterNav><Link href="/">Home</Link>'
                '<Link href="/trains">Booking</Link></PersonalCenterNav>\n'
            ),
            "frontend/src/store.tsx": (
                "export function PersonalCenterNav({ children }: { children: ReactNode }) {\n"
                '  return <nav aria-label="Main">{children}</nav>;\n'
                "}\n"
            ),
        }
        self.assertEqual(_home_link_issues(bp, sources), {})

    def test_header_links_inside_a_nav_wrapper_component_are_clean(self):
        from appgen.harness import _header_navigation_scope_issues

        plan = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/components.tsx",
                    [],
                    "navigation exposes Booking and My 12306.",
                )
            ],
        )
        sources = {
            "frontend/src/components.tsx": (
                '<PersonalCenterNav><Link href="/">Home</Link>'
                '<Link href="/search">Booking</Link>'
                '<Link href="/me">My 12306</Link></PersonalCenterNav>\n'
            ),
            "frontend/src/store.tsx": (
                "export function PersonalCenterNav({ children }: { children: ReactNode }) {\n"
                '  return <nav aria-label="Main">{children}</nav>;\n'
                "}\n"
            ),
        }
        self.assertEqual(_header_navigation_scope_issues(plan, sources), {})

    def test_prepared_statement_with_full_bindings_is_clean(self):
        from appgen.harness import _sql_parameter_issues

        good = (
            'const stmt = db.prepare(`UPDATE "T" SET "a" = ?, "b" = ? WHERE "id" = ?`);\n'
            "stmt.run(a, b, id);\n"
            'const named = db.prepare("UPDATE t SET a = @a WHERE id = @id");\n'
            "named.run({ a: 1, id: 2 });\n"
        )
        self.assertEqual(_sql_parameter_issues(good), [])

    def test_sql_like_escape_with_consumed_backslash_is_flagged(self):
        from appgen.harness import _sql_escape_issues

        broken = r"const sql = `WHERE lower(title) LIKE ? ESCAPE '\'`;" + "\n"
        self.assertTrue(_sql_escape_issues(broken))

        good = r"const sql = `WHERE lower(title) LIKE ? ESCAPE '\\'`;" + "\n"
        self.assertEqual(_sql_escape_issues(good), [])

    def test_duplicate_global_navigation_landmark_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section("frontend/src/components.tsx", [], "export function Layout()"),
                Section("frontend/src/pages/Home.tsx", [], "page"),
            ],
        )
        sources = {
            "frontend/src/components.tsx": (
                'export function Layout({ children }: any) { return <header><nav aria-label="Sidebar">'
                '<button>Notes</button></nav>{children}</header>; }\n'
            ),
            "frontend/src/pages/Home.tsx": (
                'export default function Home() { return <nav aria-label="Sidebar"><button>Notes</button></nav>; }\n'
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any('second navigation landmark "Sidebar"' in m for m in diags["frontend/src/pages/Home.tsx"]))

    def test_a_named_region_rendered_as_an_article_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [Section("frontend/src/pages/Detail.tsx", [],
                     "Render each comment as region named `Comment <body>` via `<article>`.")],
        )
        broken = {
            "frontend/src/pages/Detail.tsx": (
                "export default function Detail({ comments }: any) { return <div>{comments.map((c: any) => "
                "<article aria-label={`Comment ${c.body}`}>{c.body}</article>)}</div>; }\n"
            )
        }
        diags = verify_plan_contracts(bp, broken)
        self.assertTrue(any("does not expose the region role" in m for m in diags["frontend/src/pages/Detail.tsx"]))

        fixed = {
            "frontend/src/pages/Detail.tsx": (
                "export default function Detail({ comments }: any) { return <div>{comments.map((c: any) => "
                "<section aria-label={`Comment ${c.body}`}>{c.body}</section>)}</div>; }\n"
            )
        }
        self.assertNotIn("frontend/src/pages/Detail.tsx", verify_plan_contracts(bp, fixed))

    def test_a_vote_post_without_the_direction_body_is_flagged(self):
        bp = Plan("demo", "", [Section("frontend/src/api.ts", [], "API client")])
        sources = {
            "backend/src/routes-questions.ts": (
                'app.post("/api/questions/:id/vote", (req, res) => {\n'
                "  const body = req.body as any;\n"
                "  const value = Number(body.value);\n"
                "});\n"
            ),
            "frontend/src/api.ts": (
                "export async function voteQuestion(id: number) {\n"
                "  const data = await request<unknown>(idPath('/api/questions', id, '/vote'), "
                "{ method: 'POST' })\n"
                "  return data\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("vote request with no body" in m for m in diags["frontend/src/api.ts"]))

        sources["frontend/src/api.ts"] = (
            "export async function voteQuestion(id: number, value: 1 | -1) {\n"
            "  const data = await request<unknown>(idPath('/api/questions', id, '/vote'), "
            "{ method: 'POST', body: JSON.stringify({ value }) })\n"
            "  return data\n"
            "}\n"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_edited_metadata_must_mark_the_record_region(self):
        bp = Plan(
            "demo",
            "",
            [Section("frontend/src/pages/Detail.tsx", [], (
                'Render `<section aria-label="Question post">`. The detail displays edited metadata; '
                "Save edits returns to it."
            ))],
        )
        sources = {
            "frontend/src/pages/Detail.tsx": (
                'export default function Detail() { return <div><section aria-label="Question post">'
                "<p>Body</p></section><section aria-label=\"Revision history\">Edited by A</section></div>; }\n"
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("edited metadata" in m for m in diags["frontend/src/pages/Detail.tsx"]))

        sources["frontend/src/pages/Detail.tsx"] = (
            'export default function Detail() { return <section aria-label="Question post">'
            "<p>Body</p><span>edited just now</span></section>; }\n"
        )
        self.assertNotIn("frontend/src/pages/Detail.tsx", verify_plan_contracts(bp, sources))

    def test_reading_pathname_from_the_router_location_is_flagged(self):
        from appgen.harness import _location_pathname_issues

        broken = (
            "import { useLocation, matchRoute } from '../router';\n"
            "export default function Detail() { const location = useLocation(); "
            "const params = matchRoute('/questions/:id', location.pathname); }\n"
        )
        self.assertTrue(_location_pathname_issues(broken))

        fixed = broken.replace("location.pathname", "location.path")
        self.assertEqual(_location_pathname_issues(fixed), [])

        destructured = (
            "import { useLocation } from '../router';\n"
            "export default function Detail() { const { pathname } = useLocation(); return pathname; }\n"
        )
        self.assertTrue(_location_pathname_issues(destructured))

    def test_layout_loading_the_user_once_on_mount_is_flagged(self):
        from appgen.harness import _stale_session_layout_issues

        chrome = (
            "export function Layout({ children }: any) {\n"
            "  const [user, setUser] = useState(null);\n"
            "  useEffect(() => { getCurrentUser().then(setUser); }, []);\n"
            "  return <div><header>{user ? <span>Profile</span> : <button>Log in</button>}</header>{children}</div>;\n"
            "}\n"
        )
        login_page = 'await login({ email, password }); navigate("/");\n'
        sources = {
            "frontend/src/components.tsx": chrome,
            "frontend/src/pages/Login.tsx": login_page,
        }
        self.assertTrue(_stale_session_layout_issues(sources))

        sources["frontend/src/components.tsx"] = chrome.replace("}, []);", "}, [location.path]);")
        self.assertFalse(_stale_session_layout_issues(sources))

    def test_detail_dto_dropping_the_viewer_vote_state_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [Section("frontend/src/api.ts", [], 'Up vote pressed state, aria-pressed.'), Section("frontend/src/pages/Detail.tsx", [], "page")],
        )
        sources = {
            "backend/src/routes-questions.ts": (
                "function toDetail(row: any, viewerId: number | null) {\n"
                "  return { score: row.score, myVote: questionVoteOf(db, viewerId, row.id) };\n"
                "}\n"
            ),
            "frontend/src/api.ts": (
                "export interface QuestionDetail extends QuestionSummary {\n"
                "  answers: Answer[];\n  comments: Comment[];\n}\n"
                "function normalizeQuestionDetail(raw: unknown) {\n"
                "  const base = normalizeQuestion(raw);\n"
                "  return { ...base, answers: [], comments: [] };\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("never carries it" in m for m in diags["frontend/src/api.ts"]))

        sources["frontend/src/api.ts"] = sources["frontend/src/api.ts"].replace(
            "  comments: Comment[];\n}",
            "  comments: Comment[];\n  myVote: number;\n}",
        ).replace(
            "return { ...base, answers: [], comments: [] };",
            "return { ...base, myVote: 0, answers: [], comments: [] };",
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_detail_payload_omitting_comments_the_client_reads_is_flagged(self):
        plan_text = (
            'Render region "Comments" containing region "Comment <body>" with the author '
            "and a timestamp."
        )
        bp = Plan(
            "demo",
            "",
            [
                Section("backend/src/routes.ts", [], plan_text),
                Section("frontend/src/api.ts", [], "API client"),
            ],
        )
        detail_route = (
            "const serializeDetail = (db: any, row: any, viewer: any) => {\n"
            "  const answers = db.prepare(`SELECT * FROM \"answers\" WHERE \"question_id\" = ?`).all(row.id);\n"
            "  return { ...row, answers };\n"
            "};\n"
            "app.get(\"/api/questions/:id\", (req, res) => { res.json({ question: serializeDetail(db, row, viewer) }); });\n"
        )
        sources = {
            "backend/src/routes.ts": detail_route,
            "frontend/src/api.ts": (
                "const toDetail = (raw: any) => ({ answers: raw.answers, "
                'comments: normalizeComments(pick(raw, "comments")) });\n'
            ),
            "frontend/src/pages/Detail.tsx": "const comments = detail.comments ?? [];\n",
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertIn("backend/src/routes.ts", diags)
        self.assertTrue(any("without its comments" in m for m in diags["backend/src/routes.ts"]))

        sources["backend/src/routes.ts"] = detail_route.replace(
            "return { ...row, answers };",
            'const comments = db.prepare(`SELECT * FROM "comments" WHERE "question_id" = ?`).all(row.id);\n'
            "  return { ...row, answers, comments };",
        )
        self.assertNotIn("backend/src/routes.ts", verify_plan_contracts(bp, sources))

    def test_banner_live_region_missing_from_the_layout_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [Section("frontend/src/components.tsx", [], "Layout")],
        )
        text = (
            'Entering react state in the banner\'s "Search"(role=searchbox) displays real-time '
            '"Search suggestions"(role=region).'
        )
        bp.sections[0].body = text
        sources = {
            "frontend/src/components.tsx": (
                'export function Layout({ children }: any) { return <div><header><input '
                'type="search" aria-label="Search" /></header><main>{children}</main></div>; }\n'
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("in real time" in m for m in diags["frontend/src/components.tsx"]))

        sources["frontend/src/components.tsx"] = sources["frontend/src/components.tsx"].replace(
            "</header>", '<section aria-label="Search suggestions" /></header>'
        )
        self.assertNotIn("frontend/src/components.tsx", verify_plan_contracts(bp, sources))

        # Navigating with the query on every change shows the results page's region instead.
        sources["frontend/src/components.tsx"] = (
            'export function Layout({ children }: any) { const onChange = (e: any) => { '
            'navigate(`/search?q=${encodeURIComponent(e.target.value)}`); }; '
            'return <div><header><input type="search" aria-label="Search" onChange={onChange} />'
            "</header><main>{children}</main></div>; }\n"
        )
        self.assertNotIn("frontend/src/components.tsx", verify_plan_contracts(bp, sources))

        # A guard keeps the change from reaching the results page on other routes.
        sources["frontend/src/components.tsx"] = (
            'export function Layout({ children }: any) { const onChange = (e: any) => { '
            'if (path === "/search") navigate(`/search?q=${encodeURIComponent(e.target.value)}`); }; '
            'return <div><header><input type="search" aria-label="Search" onChange={onChange} />'
            "</header><main>{children}</main></div>; }\n"
        )
        self.assertTrue(
            any("in real time" in m for m in verify_plan_contracts(bp, sources)["frontend/src/components.tsx"])
        )

    def test_region_rendered_by_the_layout_and_a_page_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section("frontend/src/components.tsx", [], "Layout"),
                Section("frontend/src/pages/Home.tsx", [], "Home"),
            ],
        )
        bp.sections[0].body = (
            'Entering react state in the banner\'s "Search"(role=searchbox) displays real-time '
            '"Search suggestions"(role=region).'
        )
        layout = (
            "export function Layout({ children }: any) { return <header>"
            '<section aria-label="Search suggestions" />\n'
            '<section aria-label="Search results" /></header>; }\n'
        )
        page = 'export default function Home() { return <section aria-label="Search results" />; }\n'
        diags = verify_plan_contracts(
            bp, {"frontend/src/components.tsx": layout, "frontend/src/pages/Home.tsx": page}
        )
        self.assertTrue(
            any('region "Search results"' in m for m in diags["frontend/src/components.tsx"])
        )
        self.assertFalse(
            any(
                'region "Search suggestions"' in m
                for m in diags.get("frontend/src/components.tsx", [])
            )
        )

        # The banner owns the live region; a page copy duplicates it on that route.
        page_suggestions = (
            'export default function Home() { return '
            '<section aria-label="Search suggestions" />; }\n'
        )
        page_diags = verify_plan_contracts(
            bp,
            {
                "frontend/src/components.tsx": layout,
                "frontend/src/pages/Home.tsx": page_suggestions,
            },
        )
        self.assertTrue(
            any(
                'region "Search suggestions"' in m
                for m in page_diags["frontend/src/pages/Home.tsx"]
            )
        )

        # Two pages rendering the same region never mount together; only the Layout is shared.
        two_pages = {
            "frontend/src/components.tsx": (
                "export function Layout({ children }: any) { return <header>"
                '<section aria-label="Search suggestions" /></header>; }\n'
            ),
            "frontend/src/pages/Home.tsx": page,
            "frontend/src/pages/Other.tsx": page,
        }
        self.assertNotIn(
            "frontend/src/components.tsx", verify_plan_contracts(bp, two_pages)
        )

    def test_main_inside_a_commented_header_is_not_flagged(self):
        bp = Plan("demo", "", [Section("frontend/src/components.tsx", [], "Layout")])
        src = (
            "/**\n * The <header> closes before <main> starts.\n */\n"
            "export function Layout({ children }: any) { return "
            "<header><nav>Main</nav></header>; }\n"
        )
        diags = verify_plan_contracts(bp, {"frontend/src/components.tsx": src})
        self.assertNotIn("frontend/src/components.tsx", diags)

    def test_textbox_declared_name_must_be_the_accessible_name(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Detail.tsx",
                    [],
                    'Render textbox "Comment" inside region "Comments".',
                )
            ],
        )
        sources = {
            "frontend/src/pages/Detail.tsx": (
                "export default function Detail() {\n"
                '  return <section aria-label="Comments"><label htmlFor="c">Your comment</label>'
                '<textarea id="c" /></section>;\n'
                "}\n"
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any('textbox "Comment"' in m for m in diags["frontend/src/pages/Detail.tsx"]))

        sources["frontend/src/pages/Detail.tsx"] = sources[
            "frontend/src/pages/Detail.tsx"
        ].replace("Your comment", "Comment")
        self.assertNotIn(
            "frontend/src/pages/Detail.tsx", verify_plan_contracts(bp, sources)
        )

    def test_a_detail_key_the_client_normalizer_drops_is_flagged(self):
        bp = Plan("demo", "", [])
        backend = (
            'app.get("/api/questions/:id", (req, res) => {\n'
            "  const row = load(db, req.params.id);\n"
            "  res.status(200).json({ question: buildDetail(db, row) });\n"
            "});\n"
            "function buildDetail(db: any, row: any) {\n"
            "  return { title: row.title, revisions: [] };\n"
            "}\n"
        )
        page = (
            "export default function Detail() {\n"
            "  const question = useQuestion();\n"
            "  const revisions = (question as any)?.revisions ?? [];\n"
            "  return <p>{revisions.length}</p>;\n"
            "}\n"
        )
        sources = {
            "backend/src/routes.ts": backend,
            "frontend/src/api.ts": "export type Detail = { title: string };\n",
            "frontend/src/pages/Detail.tsx": page,
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("revisions" in m and "never maps" in m for m in diags["frontend/src/api.ts"])
        )

        sources["frontend/src/api.ts"] = (
            "export type Detail = { title: string; revisions: unknown[] };\n"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_detail_page_collection_missing_from_the_detail_envelope_is_flagged(self):
        from appgen.harness import _detail_collection_unfetched_issues

        backend = (
            'app.get("/api/questions/:id", (req, res) => {\n'
            "  const detail = loadDetail(db, req.params.id);\n"
            "  res.status(200).json(detail);\n"
            "});\n"
            "function loadDetail(db: any, id: string) {\n"
            "  return { question: {}, answers: [], comments: [] };\n"
            "}\n"
            'app.get("/api/questions/:id/revisions", (req, res) => { res.json({ revisions: [] }); });\n'
        )
        api = (
            "export const api = {\n"
            "  async revisions(id: string): Promise<any[]> {\n"
            "    const data = await apiFetch(`/api/questions/${id}/revisions`);\n"
            "    return data.revisions;\n"
            "  },\n"
            "};\n"
        )
        page = (
            "export default function Detail() {\n"
            "  const detail = useDetail();\n"
            "  const [revisions, setRevisions] = useState([]);\n"
            "  useEffect(() => { setRevisions(Array.isArray(detail.revisions) ? detail.revisions : []); }, [detail]);\n"
            '  return <section aria-label="Revision history">{revisions.length}</section>;\n'
            "}\n"
        )
        sources = {
            "backend/src/routes.ts": backend,
            "frontend/src/api.ts": api,
            "frontend/src/pages/Detail.tsx": page,
        }
        issues = _detail_collection_unfetched_issues(sources)
        self.assertIn("frontend/src/pages/Detail.tsx", issues)
        self.assertTrue(any("revisions" in m for m in issues["frontend/src/pages/Detail.tsx"]))

        # Calling the dedicated endpoint populates the region; the detail response may omit it.
        sources["frontend/src/pages/Detail.tsx"] = page.replace(
            "useEffect(() => {",
            "useEffect(() => { api.revisions(detail.id).then(setRevisions);",
        )
        self.assertNotIn(
            "frontend/src/pages/Detail.tsx", _detail_collection_unfetched_issues(sources)
        )

        # Serializing the collection in the detail response also satisfies the page.
        sources["frontend/src/pages/Detail.tsx"] = page
        sources["backend/src/routes.ts"] = backend.replace(
            "return { question: {}, answers: [], comments: [] };",
            "return { question: {}, answers: [], comments: [], revisions: [] };",
        )
        self.assertNotIn(
            "frontend/src/pages/Detail.tsx", _detail_collection_unfetched_issues(sources)
        )

    def test_status_name_reused_as_another_visible_prefix_is_flagged(self):
        from appgen.harness import _duplicate_status_text_issues

        broken = (
            'const x = <div><span role="status" aria-label="Asked">{asked}</span>'
            '<AuthorBlock timestamp={asked} timeLabel="Asked" /></div>;\n'
        )
        self.assertTrue(_duplicate_status_text_issues(broken))

        fixed = (
            'const x = <div><span role="status" aria-label="Asked">{asked}</span>'
            '<AuthorBlock timestamp={joined} timeLabel="member since" /></div>;\n'
        )
        self.assertEqual(_duplicate_status_text_issues(fixed), [])

    def test_a_spelled_numeric_limit_is_flagged(self):
        from appgen.harness import _spelled_limit_issues

        self.assertTrue(_spelled_limit_issues('hint: "minimum of eight characters"'))
        self.assertTrue(_spelled_limit_issues('hint: "minimum of 8 characters"'))
        self.assertEqual(_spelled_limit_issues('hint: "minimum 8 characters"'), [])
        self.assertEqual(_spelled_limit_issues('const limit = 8;'), [])

    def test_main_nested_inside_the_header_banner_is_flagged(self):
        bp = Plan("demo", "", [Section("frontend/src/components.tsx", [], "Layout")])
        nested = (
            "export function Layout({ children }: any) { return <header><nav>Main</nav>"
            "<main>{children}</main></header>; }\n"
        )
        diags = verify_plan_contracts(bp, {"frontend/src/components.tsx": nested})
        self.assertTrue(any("nests <main> inside the <header>" in m for m in diags["frontend/src/components.tsx"]))

        fixed = (
            "export function Layout({ children }: any) { return <div><header><nav>Main</nav></header>"
            "<main>{children}</main></div>; }\n"
        )
        self.assertNotIn(
            "frontend/src/components.tsx",
            verify_plan_contracts(bp, {"frontend/src/components.tsx": fixed}),
        )

    def test_numeric_frontend_ids_are_flagged_when_backend_ids_are_strings(self):
        bp = Plan("demo", "", [Section("frontend/src/api.ts", [], "API client")])
        sources = {
            "backend/src/seed.ts": (
                'const users = [{ id: "u-stack", name: "Stack User" }];\n'
                "const questions = [{ id: \"q-retry-idempotent\", title: \"Retry\" }];\n"
            ),
            "frontend/src/api.ts": (
                "type Question = { id: number; title: string; questionId: number };\n"
                "function toNumber(value: unknown): number { return Number(value ?? 0); }\n"
                "const toQuestion = (source: any): Question => ({ id: toNumber(source.id), title: source.title, questionId: 0 });\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        joined = "\n".join(diags.get("frontend/src/api.ts", []))
        self.assertIn("types record id(s) as number", joined)
        self.assertIn("toNumber(source.id)", joined)

        sources["frontend/src/api.ts"] = (
            "type Question = { id: string; title: string; questionId: string };\n"
            "const toQuestion = (source: any): Question => ({ id: String(source.id), title: source.title, questionId: String(source.question_id) });\n"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_numeric_ids_are_allowed_when_backend_ids_are_numeric(self):
        bp = Plan("demo", "", [Section("frontend/src/api.ts", [], "API client")])
        sources = {
            "backend/src/seed.ts": 'const rows = [{ id: 1, title: "First" }, { id: 2, title: "Second" }];\n',
            "frontend/src/api.ts": "type Question = { id: number; title: string };\n",
        }
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_a_string_dto_over_an_integer_schema_is_not_text_id_evidence(self):
        bp = Plan("demo", "", [Section("frontend/src/api.ts", [], "API client")])
        sources = {
            "backend/src/schema.sql": 'CREATE TABLE "Question" ("id" INTEGER PRIMARY KEY, "title" TEXT);\n',
            "backend/src/routes.ts": "interface Dto { id: string; title: string }\n",
            "backend/src/routes-checkout.ts": 'const methods = [{ id: "bank-wire", label: "Bank wire" }];\n',
            "frontend/src/api.ts": "type Question = { id: number; title: string };\n",
        }
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

        sources["backend/src/schema.sql"] = 'CREATE TABLE "Question" ("id" TEXT PRIMARY KEY, "title" TEXT);\n'
        self.assertIn(
            "types record id(s) as number",
            "\n".join(verify_plan_contracts(bp, sources).get("frontend/src/api.ts", [])),
        )

    def test_form_with_custom_validation_requires_novalidate(self):
        bp = Plan("demo", "", [Section("frontend/src/pages/Login.tsx", [], "form")])
        sources = {
            "frontend/src/pages/Login.tsx": (
                "export default function Login() {\n"
                "  return <form onSubmit={() => {}}><input type=\"email\" />"
                "<div role=\"alert\">The email is not a valid email address</div></form>;\n"
                "}\n"
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("noValidate" in m for m in diags["frontend/src/pages/Login.tsx"]))

        sources["frontend/src/pages/Login.tsx"] = sources["frontend/src/pages/Login.tsx"].replace(
            "<form onSubmit", "<form noValidate onSubmit"
        )
        self.assertNotIn("frontend/src/pages/Login.tsx", verify_plan_contracts(bp, sources))

    def test_nested_permissions_read_from_root_is_flagged(self):
        bp = Plan("demo", "", [Section("frontend/src/api.ts", [], "API client")])
        sources = {
            "backend/src/routes-questions.ts": (
                "app.get('/api/questions/:id', (req, res) => res.json({ id: row.id, "
                "permissions: { canEdit: isOwner, canDelete: isOwner && noAnswers } }));\n"
            ),
            "frontend/src/api.ts": (
                "function normalize(value: any) { return { canEdit: Boolean(value.canEdit), "
                "canDelete: Boolean(value.canDelete) }; }\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        joined = "\n".join(diags.get("frontend/src/api.ts", []))
        self.assertIn("permissions", joined)

        sources["frontend/src/api.ts"] = (
            "function normalize(value: any) { const p = value.permissions ?? {}; "
            "return { canEdit: Boolean(p.canEdit), canDelete: Boolean(p.canDelete) }; }\n"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_comment_route_missing_candelete_is_flagged(self):
        bp = Plan("demo", "", [Section("backend/src/routes-comments.ts", [], "comment routes")])
        sources = {
            "frontend/src/api.ts": (
                "type Comment = { id: number; body: string; canDelete?: boolean };\n"
            ),
            "backend/src/routes-comments.ts": (
                "interface CommentDto { id: number; body: string }\n"
                "app.get('/api/questions/:id/comments', (req, res) => res.json(rows.map(toDto)));\n"
                "app.delete('/api/comments/:id', (req, res) => res.sendStatus(204));\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("canDelete" in m for m in diags.get("backend/src/routes-comments.ts", []))
        )

        sources["backend/src/routes-comments.ts"] = sources["backend/src/routes-comments.ts"].replace(
            "interface CommentDto { id: number; body: string }",
            "interface CommentDto { id: number; body: string; canDelete: boolean }",
        )
        self.assertNotIn("backend/src/routes-comments.ts", verify_plan_contracts(bp, sources))

    def test_a_filtered_catalog_that_hides_named_entries_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Ask.tsx",
                    [],
                    'Entering node.js displays "Suggestions"(role=region) including node.js, http, '
                    "and retry.",
                )
            ],
        )
        filtered = (
            "export default function Ask() {\n"
            "  const [fragment, setFragment] = useState('');\n"
            "  const matches = catalog.filter((tag) => tag.name.toLowerCase().includes(fragment));\n"
            '  return <section aria-label="Suggestions">{matches.map((tag) => <button>{tag.name}</button>)}</section>;\n'
            "}\n"
        )
        sources = {"frontend/src/pages/Ask.tsx": filtered}
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("node.js, http, retry" in m for m in diags.get("frontend/src/pages/Ask.tsx", []))
        )

        sources["frontend/src/pages/Ask.tsx"] = filtered.replace(
            "const matches = catalog.filter((tag) => tag.name.toLowerCase().includes(fragment));",
            "const matches = catalog;",
        )
        self.assertNotIn("frontend/src/pages/Ask.tsx", verify_plan_contracts(bp, sources))

    def test_a_url_flag_no_navigation_sets_is_flagged(self):
        bp = Plan("demo", "", [])
        broken = (
            "export default function Search() {\n"
            "  const params = new URLSearchParams(location.search);\n"
            '  const submitted = params.get("s") === "1";\n'
            "  return <section>{submitted ? <ol /> : null}</section>;\n"
            "}\n"
        )
        sources = {"frontend/src/pages/Search.tsx": broken}
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("URL flag" in m for m in diags.get("frontend/src/pages/Search.tsx", [])))

        sources["frontend/src/components.tsx"] = (
            "navigate(`/search?q=${encodeURIComponent(term)}&s=1`);\n"
        )
        self.assertNotIn("frontend/src/pages/Search.tsx", verify_plan_contracts(bp, sources))

    def test_a_committed_flag_the_submit_handler_never_sets_is_flagged(self):
        bp = Plan("demo", "", [])
        page = (
            "export default function Search() {\n"
            "  const params = new URLSearchParams(location.search);\n"
            '  const query = params.get("q") ?? "";\n'
            '  const committed = params.get("search") === "1";\n'
            "  return <section>{committed ? <ol /> : null}</section>;\n"
            "}\n"
        )
        chrome = (
            "export function Layout({ children }: any) {\n"
            "  const [query, setQuery] = useState('');\n"
            "  function handleSearchSubmit(event: any) {\n"
            "    event.preventDefault();\n"
            "    const term = query.trim();\n"
            "    navigate(term ? `/search?q=${encodeURIComponent(term)}` : '/search');\n"
            "  }\n"
            '  return <form onSubmit={handleSearchSubmit}><input type="search" /></form>;\n'
            "}\n"
        )
        sources = {
            "frontend/src/pages/Search.tsx": page,
            "frontend/src/components.tsx": chrome,
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any(
                "never adds `search=`" in m
                for m in diags.get("frontend/src/components.tsx", [])
            )
        )

        sources["frontend/src/components.tsx"] = chrome.replace(
            "`/search?q=${encodeURIComponent(term)}`",
            "`/search?q=${encodeURIComponent(term)}&search=1`",
        )
        self.assertNotIn("frontend/src/components.tsx", verify_plan_contracts(bp, sources))

    def test_a_submit_handler_calling_a_navigating_helper_is_flagged(self):
        bp = Plan("demo", "", [])
        page = (
            "export default function Home() {\n"
            "  const params = new URLSearchParams(location.search);\n"
            '  const q = params.get("q") ?? "";\n'
            '  const submitted = params.get("submitted");\n'
            '  return q && submitted === "1" ? <section aria-label="Search results" /> : null;\n'
            "}\n"
        )
        chrome = (
            "export function Layout() {\n"
            "  const [query, setQuery] = useState('');\n"
            "  function submitSearch(): void {\n"
            "    const term = query.trim();\n"
            "    if (term) navigate(`/?q=${encodeURIComponent(term)}`);\n"
            "  }\n"
            "  return (\n"
            "    <form onSubmit={(event) => { event.preventDefault(); submitSearch(); }}>\n"
            '      <input type="search" />\n'
            "    </form>\n"
            "  );\n"
            "}\n"
        )
        diags = verify_plan_contracts(
            bp,
            {
                "frontend/src/pages/Home.tsx": page,
                "frontend/src/components.tsx": chrome,
            },
        )
        self.assertTrue(
            any("never adds `submitted=`" in m for m in diags.get("frontend/src/components.tsx", []))
        )

    def test_a_success_flag_no_page_reads_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Booking.tsx",
                    [],
                    'Confirm shows Order submitted successfully. status "Order submitted successfully."',
                )
            ],
        )
        booking = (
            "export default function Booking() {\n"
            "  async function handleConfirm(): Promise<void> {\n"
            "    await createOrder(input);\n"
            '    navigate("/payment/1?submitted=1");\n'
            "  }\n"
            '  return <button onClick={handleConfirm}>Confirm</button>;\n'
            "}\n"
        )
        sources = {
            "frontend/src/pages/Booking.tsx": booking,
            "frontend/src/pages/Payment.tsx": "export default function Payment() { return <div />; }\n",
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("no page reads `submitted`" in m for m in diags.get("frontend/src/pages/Booking.tsx", []))
        )

    def test_a_success_flag_read_by_the_destination_is_clean(self):
        bp = Plan("demo", "", [])
        sources = {
            "frontend/src/pages/Booking.tsx": (
                "export default function Booking() {\n"
                '  function go() { navigate("/payment/1?submitted=1"); }\n'
                "  return <button onClick={go}>Confirm</button>;\n"
                "}\n"
            ),
            "frontend/src/pages/Payment.tsx": (
                "export default function Payment() {\n"
                "  const params = new URLSearchParams(location.search);\n"
                '  const submitted = params.get("submitted") === "1";\n'
                '  return <div>{submitted ? <p role="status">Order submitted successfully.</p> : null}</div>;\n'
                "}\n"
            ),
        }
        self.assertEqual({}, verify_plan_contracts(bp, sources))

    def test_a_success_message_published_before_navigating_is_clean(self):
        bp = Plan("demo", "", [])
        sources = {
            "frontend/src/pages/Booking.tsx": (
                "export default function Booking() {\n"
                "  async function handleConfirm(): Promise<void> {\n"
                "    const result = await createOrder(input);\n"
                "    app.setStatus(result.message);\n"
                '    navigate("/payment/1?submitted=1");\n'
                "  }\n"
                "  return <button onClick={handleConfirm}>Confirm</button>;\n"
                "}\n"
            ),
            "frontend/src/pages/Payment.tsx": "export default function Payment() { return <div />; }\n",
        }
        self.assertEqual({}, verify_plan_contracts(bp, sources))

    def test_a_question_level_accept_flag_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Detail.tsx",
                    [],
                    'Render button "Accept answer" inside each answer region.',
                )
            ],
        )
        sources = {
            "frontend/src/pages/Detail.tsx": (
                "export default function Detail() {\n"
                "  const isOwner = String(question.author?.id) === String(currentUser.id);\n"
                "  const canAccept = isOwner && (!question || question.canAccept !== false);\n"
                "  return <div>{answers.map((answer) => canAccept ? <button>Accept answer</button> : null)}</div>;\n"
                "}\n"
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("per-answer capability" in m for m in diags.get("frontend/src/pages/Detail.tsx", []))
        )

        sources["frontend/src/pages/Detail.tsx"] = sources["frontend/src/pages/Detail.tsx"].replace(
            "const canAccept = isOwner && (!question || question.canAccept !== false);",
            "// acceptance reads each answer's own canAccept",
        )
        self.assertNotIn("frontend/src/pages/Detail.tsx", verify_plan_contracts(bp, sources))

    def test_mixed_integer_pk_with_string_session_id_comparison_is_flagged(self):
        bp = Plan("demo", "", [Section("backend/src/routes-answers.ts", [], "answers")])
        sources = {
            "backend/src/schema.sql": 'CREATE TABLE "Question" (\n  "id" INTEGER PRIMARY KEY AUTOINCREMENT,\n'
            '  "author_id" INTEGER NOT NULL\n);\n',
            "backend/src/auth.ts": "export function session(row: any) { return { id: String(row.id) }; }\n",
            "backend/src/routes-answers.ts": (
                "app.post('/api/answers/:id/accept', (req, res) => {\n"
                "  if (question.author_id !== user.id) {\n"
                "    res.status(403).json({ error: 'no' });\n"
                "  }\n"
                "});\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("always false" in m for m in diags.get("backend/src/routes-answers.ts", []))
        )

        sources["backend/src/routes-answers.ts"] = sources["backend/src/routes-answers.ts"].replace(
            "question.author_id !== user.id", "String(question.author_id) !== String(user.id)"
        )
        self.assertNotIn("backend/src/routes-answers.ts", verify_plan_contracts(bp, sources))

    def test_backend_pressed_state_not_read_by_client_is_flagged(self):
        bp = Plan("demo", "", [Section("frontend/src/api.ts", [], "API client")])
        sources = {
            "backend/src/routes-questions.ts": (
                "res.json({ score: 8, pressed: true, author: { reputation: 110 } });\n"
            ),
            "frontend/src/api.ts": (
                "function normalizeVote(raw: any) { return { score: Number(raw.score), "
                "upvoted: Boolean(raw.upvoted) }; }\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("pressed" in m for m in diags.get("frontend/src/api.ts", [])))

        sources["frontend/src/api.ts"] = (
            "function normalizeVote(raw: any) { return { score: Number(raw.score), "
            "upvoted: Boolean(raw.pressed ?? raw.upvoted) }; }\n"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_req_session_without_cookie_wiring_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/auth.ts": (
                "export function startSession(req: any, userId: number): void { req.session = { userId }; }\n"
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("req.session" in m for m in diags.get("backend/src/auth.ts", [])))

        sources["backend/src/auth.ts"] = (
            "export function startSession(req: any, userId: number): void { "
            "req.res.cookie('session', String(userId)); }\n"
        )
        self.assertNotIn("backend/src/auth.ts", verify_plan_contracts(bp, sources))

    def test_request_session_on_a_renamed_request_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/auth.ts": (
                "export function login(request: Request, user: SessionUser): void {\n"
                "  const session = request.session ?? (request.session = {});\n"
                "  session.userId = user.id;\n"
                "}\n"
                "export function currentUser(request: Request): number | undefined {\n"
                "  return request.session?.userId;\n"
                "}\n"
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("session" in m for m in diags.get("backend/src/auth.ts", [])),
            diags,
        )

        sources["backend/src/auth.ts"] = (
            "import session from 'express-session';\n"
            "export function login(req: Request, user: SessionUser): void { req.session.userId = user.id; }\n"
        )
        self.assertNotIn("backend/src/auth.ts", verify_plan_contracts(bp, sources))

    def test_scoped_record_actions_require_a_region_named_by_the_record_title(self):
        bp = Plan("demo", "", [])
        sources = {
            "frontend/src/pages/Archived.tsx": (
                "export default function Archived() {\n"
                "  return <ul>{notes.map((note) => (\n"
                "    <li key={note.id}><article>\n"
                "      <h3>{note.title}</h3>\n"
                "      <button type=\"button\" aria-label={`Unarchive ${note.title}`}>Unarchive</button>\n"
                "    </article></li>\n"
                "  ))}</ul>;\n"
                "}\n"
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("region" in m for m in diags.get("frontend/src/pages/Archived.tsx", [])),
            diags,
        )

        sources["frontend/src/pages/Archived.tsx"] = sources[
            "frontend/src/pages/Archived.tsx"
        ].replace(
            "<article>",
            '<section aria-label={note.title}>',
        ).replace("</article>", "</section>")
        self.assertNotIn("frontend/src/pages/Archived.tsx", verify_plan_contracts(bp, sources))

    def test_split_list_page_flagged_when_the_route_defaults_to_one_state(self):
        plan = Plan("demo", "", [])
        backend_ternary = (
            'app.get("/api/notes", (req, res) => {\n'
            '  const archived = text(req.query.archived) === "1" ? 1 : 0;\n'
            '  const rows = db.prepare(\'SELECT * FROM "Note" WHERE "archived" = ?\').all(archived);\n'
            "  res.json(rows);\n"
            "});\n"
        )
        api = (
            'const NOTES_PATH = "/api/notes";\n'
            "export function listNotes(options?: { archived?: boolean }): Promise<Note[]> {\n"
            "  const url = options?.archived === true ? `${NOTES_PATH}?archived=1` : NOTES_PATH;\n"
            "  return request<Note[]>(url, { method: \"GET\" });\n"
            "}\n"
        )
        page = (
            "export default function Home() {\n"
            "  const [notes, setNotes] = useState<Note[]>([]);\n"
            "  useEffect(() => { void listNotes().then(setNotes); }, []);\n"
            "  const activeNotes = notes.filter((note) => !note.archived);\n"
            "  const archivedNotes = notes.filter((note) => note.archived);\n"
            "  return <main>{activeNotes.length}{archivedNotes.length}</main>;\n"
            "}\n"
        )
        sources = {
            "backend/src/routes-notes.ts": backend_ternary,
            "frontend/src/api.ts": api,
            "frontend/src/pages/Home.tsx": page,
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertTrue(
            any("always empty" in m for m in diags.get("frontend/src/pages/Home.tsx", [])),
            diags,
        )

        sources["frontend/src/pages/Home.tsx"] = page.replace(
            "void listNotes().then(setNotes);",
            "void listNotes({ archived: view === \"archived\" }).then(setNotes);",
        )
        self.assertNotIn(
            "frontend/src/pages/Home.tsx", verify_plan_contracts(plan, sources)
        )

    def test_split_list_page_flagged_when_the_route_branches_on_a_default(self):
        plan = Plan("demo", "", [])
        sources = {
            "backend/src/routes-notes.ts": (
                'app.get("/api/notes", (req, res) => {\n'
                '  const status = text(req.query.status) || "active";\n'
                "  const rows = status === \"archived\"\n"
                "    ? db.prepare('SELECT * FROM \"Note\" WHERE \"archived\" = 1').all()\n"
                "    : db.prepare('SELECT * FROM \"Note\" WHERE \"archived\" = 0').all();\n"
                "  res.json(rows);\n"
                "});\n"
            ),
            "frontend/src/api.ts": (
                "export function listNotes(filter?: { archived?: boolean }) {\n"
                "  const path = filter ? `/api/notes?archived=${filter.archived}` : \"/api/notes\";\n"
                "  return get(path);\n"
                "}\n"
            ),
            "frontend/src/pages/Home.tsx": (
                "export default function Home() {\n"
                "  const all = useNotes();\n"
                "  const visible = all.filter((item) => !item.archived);\n"
                "  const hidden = all.filter((item) => item.archived);\n"
                "  return <p>{visible.length + hidden.length}</p>;\n"
                "}\n"
                "function useNotes() { const [n, s] = useState([]); "
                "useEffect(() => { void listNotes().then(s); }, []); return n; }\n"
            ),
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertTrue(
            any("always empty" in m for m in diags.get("frontend/src/pages/Home.tsx", [])),
            diags,
        )

    def test_split_list_page_flagged_when_the_column_is_helper_qualified(self):
        plan = Plan("demo", "", [])
        backend = (
            'app.get("/api/orders", (req, res) => {\n'
            '  const category = text(req.query.category).trim().toLowerCase() || "uncompleted";\n'
            '  const status = category === "upcoming" ? "paid" : "unpaid";\n'
            "  const rows = db.prepare(\n"
            '    \'SELECT o."id" FROM "orders" o WHERE o."user_id" = ? AND lower(o."status") = ?\'\n'
            "  ).all(user.id, status);\n"
            "  res.json(rows);\n"
            "});\n"
        )
        api = (
            "export function fetchOrders(): Promise<Order[]> {\n"
            '  return get("/api/orders");\n'
            "}\n"
        )
        page = (
            "function statusOf(order: Order): string { return order.status.toLowerCase(); }\n"
            "export default function Orders() {\n"
            "  const [orders, setOrders] = useState<Order[]>([]);\n"
            "  useEffect(() => { void fetchOrders().then(setOrders); }, []);\n"
            "  const paid = orders.filter((order) => statusOf(order) === \"paid\");\n"
            "  const unpaid = orders.filter((order) => statusOf(order) !== \"paid\");\n"
            "  const cancelled = orders.filter((order) => statusOf(order) === \"cancelled\");\n"
            "  return <main>{paid.length}{unpaid.length}{cancelled.length}</main>;\n"
            "}\n"
        )
        sources = {
            "backend/src/routes-orders.ts": backend,
            "frontend/src/api.ts": api,
            "frontend/src/pages/Orders.tsx": page,
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertTrue(
            any("always empty" in m for m in diags.get("frontend/src/pages/Orders.tsx", [])),
            diags,
        )

        sources["frontend/src/pages/Orders.tsx"] = page.replace(
            "void fetchOrders().then(setOrders);",
            'void fetchOrders({ category: view === "upcoming" ? "upcoming" : "history" }).then(setOrders);',
        )
        self.assertNotIn(
            "frontend/src/pages/Orders.tsx", verify_plan_contracts(plan, sources)
        )

    def test_two_files_rendering_the_same_named_dialog_are_flagged(self):
        plan = Plan("demo", "", [])
        sources = {
            "frontend/src/components.tsx": (
                "export function Layout() { return composerOpen ? "
                '<div role="dialog" aria-label="Note editor"><textarea aria-label="Content" placeholder="Content" />'
                "</div> : null; }\n"
            ),
            "frontend/src/pages/Home.tsx": (
                "export default function Home() { return draft ? "
                '<div role="dialog" aria-label="Note editor"><textarea aria-label="Content" placeholder="Content" />'
                "</div> : null; }\n"
            ),
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertTrue(
            any("renders the same dialog" in m for m in diags.get("frontend/src/pages/Home.tsx", [])),
            diags,
        )
        self.assertNotIn("frontend/src/components.tsx", diags)

        sources["frontend/src/pages/Home.tsx"] = sources[
            "frontend/src/pages/Home.tsx"
        ].replace('aria-label="Note editor"', 'aria-label="Note draft"')
        diags = verify_plan_contracts(plan, sources)
        self.assertNotIn("frontend/src/pages/Home.tsx", diags)

    def test_minimum_of_digits_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "frontend/src/pages/Signup.tsx": (
                'export default function Signup() { return <p>Passwords must contain a minimum '
                'of 8 characters.</p>; }\n'
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("minimum of 8 characters" in m for m in diags.get("frontend/src/pages/Signup.tsx", [])),
            diags,
        )
        sources["frontend/src/pages/Signup.tsx"] = (
            'export default function Signup() { return <p>Passwords must contain a minimum '
            '8 characters.</p>; }\n'
        )
        self.assertNotIn("frontend/src/pages/Signup.tsx", verify_plan_contracts(bp, sources))

    def test_author_objects_without_ids_break_client_ownership_gating(self):
        bp = Plan("demo", "", [])
        backend = (
            "function authorOf(displayName: string, reputation: number) {\n"
            "  return { displayName, reputation };\n"
            "}\n"
        )
        page = (
            "export default function Detail() {\n"
            "  const isOwner = Boolean(user && String(question.author.id) === String(user.id));\n"
            "  return <main>{isOwner ? <button>Delete</button> : null}</main>;\n"
            "}\n"
        )
        sources = {
            "backend/src/routes-questions.ts": backend,
            "frontend/src/pages/QuestionDetail.tsx": page,
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("always false" in m for m in diags.get("backend/src/routes-questions.ts", [])),
            diags,
        )
        sources["backend/src/routes-questions.ts"] = (
            "function authorOf(id: number, displayName: string, reputation: number) {\n"
            "  return { id, displayName, reputation };\n"
            "}\n"
        )
        self.assertNotIn(
            "backend/src/routes-questions.ts", verify_plan_contracts(bp, sources)
        )

    def test_live_suggestions_gated_by_submitted_ref_are_flagged(self):
        bp = Plan("demo", "", [])
        src = (
            "export default function Search() {\n"
            "  const [suggestions, setSuggestions] = useState([]);\n"
            "  const lastSubmitted = useRef(null);\n"
            "  const next = (() => new URLSearchParams(location.search).get('q') ?? '')();\n"
            "  useEffect(() => {\n"
            "    if (lastSubmitted.current === next) { setSuggestions([]); return; }\n"
            "    fetchSuggestions(next).then(setSuggestions);\n"
            "  }, [next]);\n"
            "  useEffect(() => { if (next) void runSearch(next); }, [location.search]);\n"
            "  return <p>{suggestions.length}</p>;\n"
            "}\n"
        )
        diags = verify_plan_contracts(bp, {"frontend/src/pages/Search.tsx": src})
        self.assertTrue(
            any("live suggestions" in m for m in diags.get("frontend/src/pages/Search.tsx", [])),
            diags,
        )
        clean = src.replace(
            "    if (lastSubmitted.current === next) { setSuggestions([]); return; }\n", ""
        )
        self.assertNotIn(
            "frontend/src/pages/Search.tsx",
            verify_plan_contracts(bp, {"frontend/src/pages/Search.tsx": clean}),
        )

    def test_vote_response_vote_key_must_be_read_by_the_response_mapper(self):
        bp = Plan("demo", "", [])
        backend = (
            'app.post("/api/questions/:id/upvote", (req, res) => {\n'
            "  res.json({ score: 2, vote: 1 });\n"
            "});\n"
        )
        api = (
            "function toVote(raw: unknown) {\n"
            "  const r = rec(raw);\n"
            "  return { score: num(r.score), voted: Boolean(r.voted) };\n"
            "}\n"
            "export function upvoteQuestion(id: string) {\n"
            "  return read(post(`/api/questions/${encodeURIComponent(id)}/upvote`), toVote);\n"
            "}\n"
        )
        sources = {"backend/src/routes-questions.ts": backend, "frontend/src/api.ts": api}
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("vote route serializes" in m for m in diags.get("frontend/src/api.ts", [])),
            diags,
        )
        sources["frontend/src/api.ts"] = api.replace(
            "voted: Boolean(r.voted)", "voted: Boolean(r.vote) || Boolean(r.voted)"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_flat_suggestions_payload_against_grouped_client_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-search.ts": (
                "const suggestions = [];\nsuggestions.push({ kind: 'question', id: 3, label: 'React' });\n"
                "res.json({ suggestions });\n"
            ),
            "frontend/src/api.ts": (
                "const rows = asArray(suggestions.questions ?? record.questions);\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("flat" in m for m in diags.get("frontend/src/api.ts", [])))

        sources["frontend/src/api.ts"] = (
            "const rows = asArray(record.suggestions ?? []);\n"
            "const questions = rows.filter((entry) => entry.kind === 'question');\n"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_viewer_prefixed_vote_key_not_read_by_client_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-questions.ts": (
                "res.json({ score: 8, currentUserVotePressed: pressedFor(qid, viewer) });\n"
            ),
            "frontend/src/api.ts": (
                "function normalizeVote(raw: any) { return { score: Number(raw.score), "
                "active: Boolean(raw.upvoted) }; }\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("currentUserVotePressed" in m for m in diags.get("frontend/src/api.ts", []))
        )

        sources["frontend/src/api.ts"] = (
            "function normalizeVote(raw: any) { return { score: Number(raw.score), "
            "active: Boolean(raw.currentUserVotePressed ?? raw.upvoted) }; }\n"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_string_tag_payload_against_record_only_normalizer_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-search.ts": "interface Suggestion { tags: string[]; }\n",
            "frontend/src/api.ts": (
                "const normalizeTag = (value: unknown): Tag => {\n"
                "  const raw = asRecord(value);\n"
                '  return { name: asString(pick(raw, "name")) };\n'
                "};\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("normalizeTag" in m for m in diags.get("frontend/src/api.ts", [])))

        sources["frontend/src/api.ts"] = sources["frontend/src/api.ts"].replace(
            "  const raw = asRecord(value);",
            '  if (typeof value === "string") return { name: value };\n  const raw = asRecord(value);',
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_nested_region_repeating_a_status_is_flagged(self):
        bp = Plan("demo", "", [Section("frontend/src/pages/Detail.tsx", [], "")])
        sources = {
            "frontend/src/pages/Detail.tsx": (
                "export default function Detail() {\n"
                "  return (\n"
                "    <div>\n"
                "      <section role=\"region\" aria-label=\"Question post\">\n"
                "        <span role=\"status\" aria-label=\"Score\">7</span>\n"
                "        <section role=\"region\" aria-label=\"Answers\">\n"
                "          <div role=\"region\" aria-label=\"Answer by A\">\n"
                "            <span role=\"status\" aria-label=\"Score\">0</span>\n"
                "          </div>\n"
                "        </section>\n"
                "      </section>\n"
                "    </div>\n"
                "  );\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("two elements" in m for m in diags.get("frontend/src/pages/Detail.tsx", []))
        )

        sources["frontend/src/pages/Detail.tsx"] = sources["frontend/src/pages/Detail.tsx"].replace(
            "        <section role=\"region\" aria-label=\"Answers\">\n"
            "          <div role=\"region\" aria-label=\"Answer by A\">\n"
            "            <span role=\"status\" aria-label=\"Score\">0</span>\n"
            "          </div>\n"
            "        </section>\n"
            "      </section>\n",
            "      </section>\n"
            "      <section role=\"region\" aria-label=\"Answers\">\n"
            "        <div role=\"region\" aria-label=\"Answer by A\">\n"
            "          <span role=\"status\" aria-label=\"Score\">0</span>\n"
            "        </div>\n"
            "      </section>\n",
        )
        self.assertNotIn("frontend/src/pages/Detail.tsx", verify_plan_contracts(bp, sources))

    def test_body_split_into_sibling_blocks_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "frontend/src/pages/Detail.tsx": (
                "function Body({ question }: { question: any }) {\n"
                "  const blocks = question.body.split(/\\n{2,}/);\n"
                "  return <div>{blocks.map((block) => <p key={block}>{block}</p>)}</div>;\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("splits the record body" in m for m in diags.get("frontend/src/pages/Detail.tsx", []))
        )

        sources["frontend/src/pages/Detail.tsx"] = (
            "function Body({ question }: { question: any }) {\n"
            "  return <div className=\"whitespace-pre-wrap\">{question.body}</div>;\n"
            "}\n"
        )
        self.assertNotIn("frontend/src/pages/Detail.tsx", verify_plan_contracts(bp, sources))

    def test_reader_listed_control_gated_by_canedit_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Detail.tsx",
                    [],
                    'Selecting a record opens the post with "Up vote"(role=button) and "Edit"(role=button) controls.\n'
                    'The owner clicks "Accept answer"(role=button) to mark a solution.\n'
                    '- Button "Edit": navigate to the editor.\n'
                    '- Button "Accept answer": owner-only acceptance.\n',
                )
            ],
        )
        sources = {
            "frontend/src/pages/Detail.tsx": (
                "export default function Detail({ id }: { id: string }) {\n"
                "  return (\n"
                "    <div>\n"
                "      {question.canEdit && (\n"
                "        <button type=\"button\" onClick={() => navigate('/records/' + id + '/edit')}>\n"
                "          Edit\n"
                "        </button>\n"
                "      )}\n"
                "      {question.canEdit && <button type=\"button\">Accept answer</button>}\n"
                "    </div>\n"
                "  );\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        joined = "\n".join(diags.get("frontend/src/pages/Detail.tsx", []))
        self.assertIn("'Edit'", joined)
        self.assertNotIn("'Accept answer'", joined)

        sources["frontend/src/pages/Detail.tsx"] = sources["frontend/src/pages/Detail.tsx"].replace(
            "      {question.canEdit && (\n"
            "        <button type=\"button\" onClick={() => navigate('/records/' + id + '/edit')}>\n"
            "          Edit\n"
            "        </button>\n"
            "      )}\n",
            "      <button type=\"button\" onClick={() => navigate('/records/' + id + '/edit')}>\n"
            "        Edit\n"
            "      </button>\n",
        )
        self.assertNotIn("frontend/src/pages/Detail.tsx", verify_plan_contracts(bp, sources))

    def test_control_rendered_outside_its_named_region_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Home.tsx",
                    [],
                    'Contract: region "Question feed" lists published questions.\n'
                    '- Button "Ask Question", `<button type="button">`; onClick calls navigate("/questions/ask").\n'
                    '- REQ-3.1: Click Ask Question in Question feed.\n',
                )
            ],
        )
        sources = {
            "frontend/src/pages/Home.tsx": (
                "export default function Home() {\n"
                "  return (\n"
                "    <main>\n"
                "      <h1>Top Questions</h1>\n"
                '      <button type="button">Ask Question</button>\n'
                '      <section role="region" aria-label="Question feed">\n'
                "        <h2>Question feed</h2>\n"
                "      </section>\n"
                "    </main>\n"
                "  );\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("outside the region" in m for m in diags.get("frontend/src/pages/Home.tsx", []))
        )

        sources["frontend/src/pages/Home.tsx"] = (
            "export default function Home() {\n"
            "  return (\n"
            "    <main>\n"
            "      <h1>Top Questions</h1>\n"
            '      <section role="region" aria-label="Question feed">\n'
            "        <h2>Question feed</h2>\n"
            '        <button type="button">Ask Question</button>\n'
            "      </section>\n"
            "    </main>\n"
            "  );\n"
            "}\n"
        )
        self.assertNotIn("frontend/src/pages/Home.tsx", verify_plan_contracts(bp, sources))

    def test_control_missing_from_its_named_region_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Home.tsx",
                    [],
                    'Contract: region "Question feed" lists published questions.\n'
                    '- The persistent Layout owns button "Ask Question"; Home must not render it.\n'
                    '- REQ-3.1: Click Ask Question in Question feed.\n',
                )
            ],
        )
        sources = {
            "frontend/src/pages/Home.tsx": (
                "export default function Home() {\n"
                "  return (\n"
                "    <main>\n"
                '      <section role="region" aria-label="Question feed">\n'
                "        <h2>Question feed</h2>\n"
                "      </section>\n"
                "    </main>\n"
                "  );\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any(
                "never renders that control" in m
                for m in diags.get("frontend/src/pages/Home.tsx", [])
            )
        )

    def test_seed_value_used_as_a_control_name_is_not_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/Category.tsx",
                    [],
                    'Contract: region "Product list" contains a link per product.\n'
                    '- link "Hummingbird detail t-shirt" opens the product detail.\n'
                    '- REQ-1.1: Men opens with its heading and Hummingbird detail t-shirt in '
                    "Product list.\n"
                    'Seed prerequisites: {"products": [{"name": "Hummingbird detail t-shirt"}]}\n',
                )
            ],
        )
        sources = {
            "frontend/src/pages/Category.tsx": (
                "export default function Category({ products }) {\n"
                "  return (\n"
                '    <section role="region" aria-label="Product list">\n'
                "      {products.map((product) => (\n"
                "        <a key={product.id} href={'/product/' + product.id}>{product.name}</a>\n"
                "      ))}\n"
                "    </section>\n"
                "  );\n"
                "}\n"
            ),
        }
        self.assertNotIn("frontend/src/pages/Category.tsx", verify_plan_contracts(bp, sources))

    def test_vote_route_replacing_the_seeded_score_is_flagged(self):
        bp = Plan("demo", "", [])
        seed = 'const questions = [{ title: "T", score: 7, views: 42 }];\n'
        route = (
            "const scoreRow = db.prepare(`SELECT COALESCE(SUM(\"value\"), 0) AS s "
            'FROM "question_votes" WHERE "question_id" = ?`).get(id);\n'
            "const score = scoreRow.s;\n"
            'db.prepare(`UPDATE "questions" SET "score" = ? WHERE "id" = ?`).run(score, id);\n'
        )
        sources = {"backend/src/seed.ts": seed, "backend/src/routes.ts": route}
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("seeded base score" in m for m in diags.get("backend/src/routes.ts", []))
        )

        relative = route.replace(
            'UPDATE "questions" SET "score" = ? WHERE "id" = ?`).run(score, id)',
            'UPDATE "questions" SET "score" = "score" + ? WHERE "id" = ?`).run(delta, id)',
        )
        diags = verify_plan_contracts(
            bp, {"backend/src/seed.ts": seed, "backend/src/routes.ts": relative}
        )
        self.assertNotIn("backend/src/routes.ts", diags)

    def test_missing_edited_metadata_indicator_is_flagged(self):
        body = "The owner saves edits; the detail displays edited metadata and the summary."
        bp = Plan(
            "demo",
            "",
            [Section("frontend/src/pages/EditQuestion.tsx", [], body)],
        )
        sources = {
            "frontend/src/pages/EditQuestion.tsx": "export default function Edit() { return null; }\n",
            "frontend/src/pages/QuestionDetail.tsx": "export default function Detail() { return null; }\n",
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("edited" in m for m in diags.get("frontend/src/pages/EditQuestion.tsx", []))
        )

        sources["frontend/src/pages/QuestionDetail.tsx"] = (
            "export default function Detail() { const meta = edited ? 'edited' : ''; return null; }\n"
        )
        self.assertNotIn("frontend/src/pages/EditQuestion.tsx", verify_plan_contracts(bp, sources))

    def test_missing_edited_metadata_targets_the_detail_page_the_save_returns_to(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/pages/EditQuestion.tsx",
                    [],
                    "Save edits displays edited metadata and then "
                    "navigate(`/questions/${id}`) back to the detail view.",
                ),
                Section(
                    "frontend/src/pages/QuestionDetail.tsx",
                    [],
                    "Owns route `/questions/:id` and renders the record region.",
                ),
            ],
        )
        sources = {
            "frontend/src/pages/EditQuestion.tsx": "export default function Edit() { return null; }\n",
            "frontend/src/pages/QuestionDetail.tsx": "export default function Detail() { return null; }\n",
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertIn("frontend/src/pages/EditQuestion.tsx", diags)
        self.assertIn("frontend/src/pages/QuestionDetail.tsx", diags)

    def test_raw_snake_case_payload_with_camel_case_pages_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-questions.ts": (
                "res.json({ question: { author: { display_name: row.display_name }, answer_count: 0 } });\n"
            ),
            "frontend/src/api.ts": (
                "export async function getQuestion(id: string): Promise<Detail> {\n"
                "  const data = await request<{ question: Detail }>(`/api/questions/${id}`);\n"
                "  return data.question;\n"
                "}\n"
            ),
            "frontend/src/pages/Detail.tsx": (
                "export default function Detail() { return <p>{question.author.displayName}</p>; }\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("getQuestion" in m for m in diags.get("frontend/src/api.ts", [])))

        sources["frontend/src/api.ts"] = (
            "export async function getQuestion(id: string): Promise<Detail> {\n"
            "  const data = await request<{ question: unknown }>(`/api/questions/${id}`);\n"
            "  return normalizeQuestionDetail(data.question);\n"
            "}\n"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_display_name_mapping_that_ignores_snake_case_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-auth.ts": "res.json({ user: { display_name: row.display_name } });\n",
            "frontend/src/api.ts": (
                "type SessionUser = { displayName: string | null };\n"
                "function normalizeUser(record: any): SessionUser {\n"
                "  return {\n"
                "    displayName:\n"
                "      record.displayName === null || record.displayName === undefined\n"
                "        ? null\n"
                "        : String(record.displayName),\n"
                "  };\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("display_name" in m for m in diags.get("frontend/src/api.ts", [])))

        sources["frontend/src/api.ts"] = (
            "type SessionUser = { displayName: string | null };\n"
            "function normalizeUser(record: any): SessionUser {\n"
            "  return { displayName: record.display_name ?? record.displayName ?? null };\n"
            "}\n"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_detail_route_without_viewer_vote_state_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-votes.ts": (
                'app.post("/api/questions/:id/upvote", (req, res) => { res.json({ upvoted: true }); });\n'
            ),
            "backend/src/routes-questions.ts": (
                'app.get("/api/questions/:id", (req, res) => { res.json({ question: row }); });\n'
            ),
            "frontend/src/pages/Detail.tsx": (
                "return <button aria-pressed={question.upvoted}>Up vote</button>;\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any(
                "vote state" in m
                for m in diags.get("backend/src/routes-questions.ts", [])
            )
        )

        sources["backend/src/routes-questions.ts"] = (
            'app.get("/api/questions/:id", (req, res) => {\n'
            "  res.json({ question: { ...row, upvoted: viewerHasVoted(row.id, req) } });\n"
            "});\n"
        )
        self.assertNotIn("backend/src/routes-questions.ts", verify_plan_contracts(bp, sources))

    def test_date_wire_keys_asked_modified_must_be_read(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-questions.ts": (
                "res.json({ question: { asked: row.asked, modified: row.modified } });\n"
            ),
            "frontend/src/api.ts": (
                'const askedAt = asString(pick(record, "askedAt", "created_at"));\n'
                'const modifiedAt = asString(pick(record, "modifiedAt", "updated_at"));\n'
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("asked" in m for m in diags.get("frontend/src/api.ts", [])))

        sources["frontend/src/api.ts"] = (
            'const askedAt = asString(pick(record, "askedAt", "asked", "created_at"));\n'
            'const modifiedAt = asString(pick(record, "modifiedAt", "modified", "updated_at"));\n'
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

        # A property read (not only a quoted pick key) clears the diagnostic too.
        sources["frontend/src/api.ts"] = (
            "const askedAt = asString(raw.asked ?? raw.askedAt);\n"
            "const modifiedAt = asString(raw.modified ?? raw.modifiedAt);\n"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_vote_state_keys_exclude_collections_and_counts(self):
        bp = Plan("demo", "", [])
        sources = {
            "frontend/src/api.ts": "const untouched = 1;\n",
        }
        sources["backend/src/routes-questions.ts"] = (
            "const counts = { votes: 3, vote_count: 3 };\n"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

        sources["backend/src/routes-questions.ts"] = "const state = { my_vote: 1 };\n"
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("my_vote" in m for m in diags.get("frontend/src/api.ts", [])))

    def test_detail_comment_serializer_without_candelete_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "frontend/src/api.ts": "type Comment = { id: string; body: string; canDelete: boolean };\n",
            "backend/src/routes-questions.ts": (
                "const question = { comments: commentRows.map((row) => ({ id: String(row.id), "
                "body: row.body, author: getAuthor(row.author_id) })) };\n"
            ),
            "backend/src/routes-comments.ts": (
                "const comment = { id: String(row.id), body: row.body, "
                "canDelete: String(row.author_id) === String(viewerId) };\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("canDelete" in m for m in diags.get("backend/src/routes-questions.ts", []))
        )
        self.assertNotIn("backend/src/routes-comments.ts", diags)

        sources["backend/src/routes-questions.ts"] = (
            "const question = { comments: commentRows.map((row) => ({ id: String(row.id), "
            "body: row.body, author: getAuthor(row.author_id), "
            "canDelete: String(row.author_id) === String(viewerId) })) };\n"
        )
        self.assertNotIn("backend/src/routes-questions.ts", verify_plan_contracts(bp, sources))

    def test_hardcoded_tag_suggestion_list_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-tags.ts": 'app.get("/api/tags/suggestions", (req, res) => res.json({}));\n',
            "frontend/src/pages/AskQuestion.tsx": (
                "const NODE_JS_SUGGESTIONS: Tag[] = [\n"
                '  { name: "node.js", description: "node.js programming questions" },\n'
                '  { name: "http", description: "http programming questions" },\n'
                "];\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("hardcodes" in m for m in diags.get("frontend/src/pages/AskQuestion.tsx", []))
        )

        sources["frontend/src/pages/AskQuestion.tsx"] = (
            "const suggestions = await tagSuggestions(query);\n"
        )
        self.assertNotIn("frontend/src/pages/AskQuestion.tsx", verify_plan_contracts(bp, sources))

    def test_request_snake_key_sent_only_as_camel_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-questions.ts": (
                "app.put('/api/questions/:id', (req, res) => {\n"
                "  const raw = (req.body ?? {}) as Record<string, unknown>;\n"
                "  const summary = typeof raw.edit_summary === 'string' ? raw.edit_summary : '';\n"
                "  res.json({ id: req.params.id, summary });\n"
                "});\n"
            ),
            "frontend/src/api.ts": (
                "function updateQuestion(id: string, input: { title: string; editSummary: string }) {\n"
                "  return put(`/api/questions/${id}`, input);\n"
                "}\n"
            ),
            "frontend/src/pages/EditQuestion.tsx": (
                "api.updateQuestion(id, { title, body, tags, editSummary: editSummary });\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("edit_summary" in m for m in diags.get("frontend/src/api.ts", []))
        )

        # Reading the snake key off a response is not sending it.
        sources["frontend/src/api.ts"] = (
            "function normalize(record: any) { return { editSummary: record.edit_summary ?? '' }; }\n"
            "function updateQuestion(id: string, input: { title: string; editSummary: string }) {\n"
            "  return put(`/api/questions/${id}`, input);\n"
            "}\n"
        )
        self.assertTrue(
            any("edit_summary" in m for m in verify_plan_contracts(bp, sources).get("frontend/src/api.ts", []))
        )

        # Sending the spelling the server reads clears the finding.
        sources["frontend/src/api.ts"] = (
            "function updateQuestion(id: string, input: { title: string; editSummary: string }) {\n"
            "  return put(`/api/questions/${id}`, { title: input.title, edit_summary: input.editSummary });\n"
            "}\n"
        )
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_request_field_with_divergent_names_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-questions.ts": (
                "app.put('/api/questions/:id', (req, res) => {\n"
                "  const body = (req.body ?? {}) as Record<string, unknown>;\n"
                "  const title = text(body.title).trim();\n"
                "  const summary = text(body.summary);\n"
                "  res.json({ id: req.params.id, title, summary });\n"
                "});\n"
            ),
            "frontend/src/api.ts": (
                "export async function updateQuestion(id: number, input: QuestionEditInput) {\n"
                "  const data = await request(`${API_BASE}/questions/${id}`, {\n"
                "    method: 'PUT',\n"
                "    body: JSON.stringify({\n"
                "      title: input.title,\n"
                "      body: input.body,\n"
                "      tags: input.tags,\n"
                "      edit_summary: input.editSummary,\n"
                "    }),\n"
                "  });\n"
                "  return data;\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("summary" in m and "edit_summary" in m for m in diags.get("frontend/src/api.ts", []))
        )

        sources["frontend/src/api.ts"] = sources["frontend/src/api.ts"].replace(
            "      edit_summary: input.editSummary,", "      summary: input.editSummary,"
        )
        diags = verify_plan_contracts(bp, sources)
        self.assertFalse(
            any("edit_summary" in m or "`summary`" in m for m in diags.get("frontend/src/api.ts", []))
        )

    def test_request_field_no_backend_source_reads_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-passengers.ts": (
                "app.post('/api/passengers', (req, res) => {\n"
                "  const body = (req.body ?? {}) as Record<string, unknown>;\n"
                "  const name = text(body.name);\n"
                "  const dob = text(body.dob);\n"
                "  res.status(201).json({ name, dob });\n"
                "});\n"
            ),
            "frontend/src/api.ts": (
                "type Passenger = { name: string; birthday: string };\n"
                "type PassengerInput = Passenger;\n"
                "export async function createPassenger(input: PassengerInput) {\n"
                "  const body = { ...input };\n"
                "  const data = await request('/api/passengers', { method: 'POST', body });\n"
                "  return data;\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("`birthday`" in m for m in diags.get("frontend/src/api.ts", [])),
            diags,
        )

    def test_required_direct_body_read_missing_on_client_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-auth.ts": (
                "app.post('/api/auth/login', (req, res) => {\n"
                "  const body = (req.body ?? {}) as Record<string, unknown>;\n"
                "  const identifier = text(body.identifier).trim();\n"
                "  const password = text(body.password);\n"
                "  if (!identifier || !password) { res.status(400).json({ error: 'invalid' }); return; }\n"
                "  res.json({ ok: true });\n"
                "});\n"
            ),
            "frontend/src/api.ts": (
                "export async function login(username: string, password: string) {\n"
                "  return request('/api/auth/login', {\n"
                "    method: 'POST',\n"
                "    body: JSON.stringify({ username, password }),\n"
                "  });\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("`identifier`" in m for m in diags.get("frontend/src/api.ts", [])), diags
        )

    def test_inline_request_body_keys_are_recognized(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-auth.ts": (
                "app.post('/api/auth/login', (req, res) => {\n"
                "  const body = (req.body ?? {}) as Record<string, unknown>;\n"
                "  const email = text(body.email).trim();\n"
                "  const password = text(body.password);\n"
                "  if (!email || !password) { res.status(400).json({ error: 'invalid' }); return; }\n"
                "  res.json({ ok: true });\n"
                "});\n"
            ),
            "frontend/src/api.ts": (
                "export async function login(email: string, password: string) {\n"
                "  return request('/api/auth/login', {\n"
                "    method: 'POST',\n"
                "    body: {\n"
                "      email: email.trim(),\n"
                "      password,\n"
                "    },\n"
                "  });\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertFalse(
            any("`email`" in m or "`password`" in m for m in diags.get("frontend/src/api.ts", [])),
            diags,
        )

    def test_json_stringified_typed_input_keys_are_recognized(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-passengers.ts": (
                "app.post('/api/passengers', (req, res) => {\n"
                "  const body = (req.body ?? {}) as Record<string, unknown>;\n"
                "  const dateOfBirth = text(body.dateOfBirth).trim();\n"
                "  if (!dateOfBirth) { res.status(400).json({ error: 'missing' }); return; }\n"
                "  res.status(201).json({ dateOfBirth });\n"
                "});\n"
            ),
            "frontend/src/api.ts": (
                "type Passenger = { name: string; dateOfBirth: string };\n"
                "type PassengerInput = Omit<Passenger, 'id'>;\n"
                "export async function addPassenger(input: PassengerInput) {\n"
                "  const data = await request('/api/passengers', {\n"
                "    method: 'POST',\n"
                "    body: JSON.stringify(input),\n"
                "  });\n"
                "  return data;\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertFalse(
            any("`dateOfBirth`" in m for m in diags.get("frontend/src/api.ts", [])), diags
        )

    def test_text_field_without_placeholder_is_flagged(self):
        from appgen.harness import _text_input_placeholder_issues

        src = (
            "<label>From<input type=\"text\" aria-label=\"From\" value={from} "
            "onChange={(e) => setFrom(e.target.value)} /></label>"
        )
        issues = _text_input_placeholder_issues(src)
        self.assertTrue(any('"From"' in issue for issue in issues), issues)

    def test_text_field_with_placeholder_and_arrow_handler_is_clean(self):
        from appgen.harness import _text_input_placeholder_issues

        src = (
            '<textarea aria-label="Title" placeholder="Title" '
            "onChange={(e) => setTitle(e.target.value)} />"
        )
        self.assertFalse(_text_input_placeholder_issues(src))

    def test_menu_child_link_missing_from_navigation_is_flagged(self):
        from appgen.harness import _menu_child_link_issues

        plan = Plan(
            "demo",
            "",
            [Section("frontend/src/pages/Orders.tsx", [], "Order center leads to Ticket orders.")],
        )
        chrome = '<nav aria-label="Personal center menu"><Link href="/orders">Order center</Link></nav>'
        issues = _menu_child_link_issues(plan, {"frontend/src/components.tsx": chrome})
        self.assertTrue(any("Ticket orders" in message for message in issues["frontend/src/components.tsx"]))
        chrome += '<Link href="/orders">Ticket orders</Link>'
        self.assertFalse(
            _menu_child_link_issues(plan, {"frontend/src/components.tsx": chrome})
        )

    def test_missing_named_surface_region_is_flagged(self):
        path = "frontend/src/pages/Home.tsx"
        plan = Plan(
            "demo",
            "",
            [
                Section(
                    path,
                    [],
                    "Then: Please choose a valid date appears and Ticket search remains visible.",
                )
            ],
        )
        sources = {path: "<h1>Ticket search</h1>"}
        diags = verify_plan_contracts(plan, sources)
        self.assertTrue(
            any('"Ticket search"' in m for m in diags.get(path, [])), diags
        )
        sources[path] = '<section aria-label="Ticket search"><h1>Ticket search</h1></section>'
        diags = verify_plan_contracts(plan, sources)
        self.assertFalse(any('"Ticket search"' in m for m in diags.get(path, [])), diags)

    def test_role_table_with_gridcell_is_flagged(self):
        from appgen.harness import _role_table_cell_issues

        self.assertTrue(
            _role_table_cell_issues(
                '<div role="table"><div role="row"><div role="gridcell">G1001</div></div></div>'
            )
        )
        self.assertFalse(
            _role_table_cell_issues(
                '<div role="table"><div role="row"><div role="cell">G1001</div></div></div>'
            )
        )
        self.assertFalse(
            _role_table_cell_issues(
                '<div role="grid"><div role="row"><div role="gridcell">G1001</div></div></div>'
            )
        )

    def test_header_row_cells_must_be_columnheaders(self):
        from appgen.harness import _header_row_cell_issues

        self.assertTrue(
            _header_row_cell_issues(
                '<table><thead><tr><td role="gridcell">Name</td></tr></thead></table>'
            )
        )
        self.assertFalse(
            _header_row_cell_issues('<table><thead><tr><th>Name</th></tr></thead></table>')
        )

    def test_th_forced_to_gridcell_is_flagged(self):
        from appgen.harness import _header_gridcell_issues

        self.assertTrue(
            _header_gridcell_issues('<th role="gridcell">All</th>')
        )
        self.assertFalse(_header_gridcell_issues('<th scope="col">All</th>'))

    def test_normalizer_missing_the_camel_spelling_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-search.ts": (
                "const toStation = (row) => ({ nameEn: row.name_en, nameCn: row.name_cn });\n"
            ),
            "frontend/src/api.ts": 'const name = pick(raw, "name", "name_en");\n',
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("nameEn" in m for m in diags.get("frontend/src/api.ts", [])), diags
        )

        sources["frontend/src/api.ts"] = 'const name = pick(raw, "name", "name_en", "nameEn");\n'
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(bp, sources))

    def test_required_handler_field_absent_from_the_client_body_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "backend/src/routes-passengers.ts": (
                "app.post('/api/passengers', (req, res) => {\n"
                "  const body = (req.body ?? {}) as Record<string, unknown>;\n"
                '  const name = pick(body, "name");\n'
                '  const dob = pick(body, "dateOfBirth", "dob");\n'
                "  if (!name || !dob) {\n"
                '    res.status(400).json({ error: "Please fill in all required fields." });\n'
                "    return;\n"
                "  }\n"
                "  res.status(201).json({ name, dob });\n"
                "});\n"
            ),
            "frontend/src/api.ts": (
                "type Passenger = { name: string };\n"
                "export async function addPassenger(input: Passenger) {\n"
                "  const body = { ...input };\n"
                "  const data = await request('/passengers', { method: 'POST', body });\n"
                "  return data;\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("requires `dob`" in m for m in diags.get("frontend/src/api.ts", [])),
            diags,
        )

    def test_suggestions_filtering_out_the_typed_fragment_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "frontend/src/pages/AskQuestion.tsx": (
                "function parseTags(value: string): string[] {\n"
                "  return value.split(',').map((part) => part.trim()).filter(Boolean);\n"
                "}\n"
                "export default function AskQuestion() {\n"
                "  const [tagsInput, setTagsInput] = useState('');\n"
                "  const tags = useMemo(() => parseTags(tagsInput), [tagsInput]);\n"
                "  const tagSuggestions = useMemo(() => {\n"
                "    return suggestions.filter((suggestion) => {\n"
                "      const label = String(suggestion.label ?? '');\n"
                "      if (tags.includes(label)) return false;\n"
                "      return true;\n"
                "    });\n"
                "  }, [suggestions, tags]);\n"
                "  return <section role=\"region\" aria-label=\"Suggestions\">{tagSuggestions.length}</section>;\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("typed text" in m for m in diags.get("frontend/src/pages/AskQuestion.tsx", []))
        )

        sources["frontend/src/pages/AskQuestion.tsx"] = (
            "export default function AskQuestion() {\n"
            "  const tagSuggestions = useMemo(() => suggestions.filter((item) => item.type === 'tag'));\n"
            "  return <section role=\"region\" aria-label=\"Suggestions\">{tagSuggestions.length}</section>;\n"
            "}\n"
        )
        self.assertNotIn("frontend/src/pages/AskQuestion.tsx", verify_plan_contracts(bp, sources))

    def test_viewer_aware_record_serializer_missing_flags_is_flagged(self):
        bp = Plan("demo", "", [])
        sources = {
            "frontend/src/api.ts": (
                "interface QuestionDetail { id: string; title: string; canEdit: boolean; canDelete: boolean }\n"
            ),
            "backend/src/routes-questions.ts": (
                "function loadQuestionRow(db: Database.Database, id: number, viewerId: number | null) {\n"
                "  const row = db.prepare('SELECT 1').get(id) as any;\n"
                "  return {\n"
                "    id: String(id),\n"
                "    title: row.title,\n"
                "    body: row.body,\n"
                "    author: { display_name: row.display_name },\n"
                "  };\n"
                "}\n"
                "function loadSummary(row: any) {\n"
                "  return { id: String(row.id), title: row.title, author: { display_name: row.author } };\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        joined = "\n".join(diags.get("backend/src/routes-questions.ts", []))
        self.assertIn("loadQuestionRow", joined)
        self.assertIn("canDelete", joined)
        self.assertNotIn("loadSummary", joined)

        sources["backend/src/routes-questions.ts"] = sources["backend/src/routes-questions.ts"].replace(
            "    author: { display_name: row.display_name },\n",
            "    author: { display_name: row.display_name },\n"
            "    canEdit: viewerId !== null && viewerId === row.author_id,\n"
            "    canDelete: viewerId !== null && viewerId === row.author_id,\n",
        )
        self.assertNotIn("backend/src/routes-questions.ts", verify_plan_contracts(bp, sources))

    def test_date_status_name_only_in_aria_label_is_flagged(self):
        bp = Plan("demo", "", [])
        path = "frontend/src/pages/QuestionDetail.tsx"
        sources = {
            path: '<output role="status" aria-label="Asked">{formatDate(question.askedAt)}</output>\n'
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("Asked" in m for m in diags.get(path, [])))

        # A visible prefix inside the output makes the name readable text.
        sources[path] = (
            '<output role="status" aria-label="Asked">Asked {formatDate(question.askedAt)}</output>\n'
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

        # A visible sibling label also counts.
        sources[path] = (
            '<span>Asked</span>\n'
            '<output role="status" aria-label="Asked">{formatDate(question.askedAt)}</output>\n'
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_vote_toggle_falling_back_to_clicked_direction_is_flagged(self):
        bp = Plan("demo", "", [])
        path = "frontend/src/pages/QuestionDetail.tsx"
        sources = {path: "setQuestionVote(outcome.upvoted ? 1 : value);\n"}
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("pressed" in m for m in diags.get(path, [])))

        sources[path] = "setQuestionVote(outcome.voted ? 1 : 0);\n"
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_vote_delta_response_replacing_the_record_is_flagged(self):
        bp = Plan("demo", "", [])
        path = "frontend/src/pages/QuestionDetail.tsx"
        sources = {
            path: (
                "async function handleAnswerUpvote(answer: Answer) {\n"
                "  const updated = await voteAnswer(answer.id);\n"
                "  setAnswers((current) =>\n"
                "    current.map((item) =>\n"
                "      String(item.id) === String(updated.id) ? updated : item,\n"
                "    ),\n"
                "  );\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("delta" in m for m in diags.get(path, [])))

        sources[path] = (
            "async function handleAnswerUpvote(answer: Answer) {\n"
            "  const updated = await voteAnswer(answer.id);\n"
            "  setAnswers((current) =>\n"
            "    current.map((item) =>\n"
            "      String(item.id) === String(updated.id)\n"
            "        ? { ...item, score: updated.score, upvoted: updated.upvoted }\n"
            "        : item,\n"
            "    ),\n"
            "  );\n"
            "}\n"
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_display_name_derived_from_email_local_part_is_flagged(self):
        shared = 'Registration exposes "<registered email>" as the profile action when no display name was entered.'
        bp = Plan("demo", "", [Section("backend/src/routes-auth.ts", [], shared)])
        path = "backend/src/routes-auth.ts"
        sources = {
            path: (
                "const requestedName = stringValue(body.display_name).trim();\n"
                "const localPart = email.split('@')[0];\n"
                "const displayName = requestedName || localPart;\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("local part" in m for m in diags.get(path, [])))

        sources[path] = (
            "const requestedName = stringValue(body.display_name).trim();\n"
            "const displayName = requestedName;\n"
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_capability_flag_serialized_as_constant_false_is_flagged(self):
        bp = Plan("demo", "", [])
        path = "backend/src/routes-questions.ts"
        sources = {
            "frontend/src/api.ts": "type Answer = { id: string; canAccept: boolean };\n",
            path: "const answer = { id: String(row.id), canAccept: false };\n",
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("canAccept" in m for m in diags.get(path, [])))

        sources[path] = (
            "const answer = { id: String(row.id), "
            "canAccept: viewerId != null && String(row.author_id) === String(viewerId) };\n"
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_detail_count_where_client_reads_an_array_is_flagged(self):
        bp = Plan("demo", "", [])
        path = "backend/src/routes-questions.ts"
        sources = {
            "frontend/src/api.ts": (
                "type QuestionDetail = { answers: Answer[]; comments: Comment[] };\n"
            ),
            path: (
                "type QuestionDetail = { id: string; answers: number };\n"
                "const detail = { ...summary, answers: answerCountFor(db, row.id) };\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("count" in m for m in diags.get(path, [])))

        sources[path] = (
            "const detail = { id: String(row.id), "
            "answers: rows.map((row) => serializeAnswer(row)), comments: [] };\n"
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_suggestion_entries_rendered_as_static_text_are_flagged(self):
        bp = Plan("demo", "", [])
        path = "frontend/src/components.tsx"
        sources = {
            path: (
                '<div role="region" aria-label="Search suggestions">\n'
                "  <ul>{suggestions.map((item) => (\n"
                "    <li key={item.text}>{item.text}</li>\n"
                "  ))}</ul>\n"
                "</div>\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("interactive" in m for m in diags.get(path, [])))

        sources[path] = (
            '<div role="region" aria-label="Search suggestions">\n'
            "  {suggestions.map((item) => (\n"
            "    <button type=\"button\" key={item.text}>{item.text}</button>\n"
            "  ))}\n"
            "</div>\n"
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_numeric_status_with_a_unit_suffix_is_flagged(self):
        bp = Plan("demo", "", [])
        path = "frontend/src/pages/AskQuestion.tsx"
        sources = {
            path: (
                '<span role="status" aria-label="Title character count">\n'
                "  {title.length} characters\n"
                "</span>\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("unit word" in m for m in diags.get(path, [])))

        sources[path] = (
            '<span role="status" aria-label="Title character count">{title.length}</span>\n'
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_enter_navigation_dropping_the_query_is_flagged(self):
        bp = Plan("demo", "", [])
        path = "frontend/src/components.tsx"
        sources = {
            "frontend/src/pages/Search.tsx": (
                "const { search } = useLocation();\n"
                'const q = new URLSearchParams(search).get("q") ?? "";\n'
            ),
            path: (
                '<input type="search" aria-label="Search" />\n'
                'if (event.key === "Enter") navigate("/search");\n'
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(any("without the query" in m for m in diags.get(path, [])))

        sources[path] = (
            '<input type="search" aria-label="Search" />\n'
            'if (event.key === "Enter") navigate(`/search?q=${encodeURIComponent(query)}`);\n'
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

        # An empty-query branch beside a query-carrying branch is intentional.
        sources[path] = (
            '<input type="search" aria-label="Search" />\n'
            'if (event.key === "Enter") {\n'
            '  if (query.trim()) navigate(`/search?q=${encodeURIComponent(query.trim())}`);\n'
            '  else navigate("/search");\n'
            "}\n"
        )
        self.assertNotIn(path, verify_plan_contracts(bp, sources))

    def test_banner_searchbox_that_only_commits_on_enter_is_flagged(self):
        shared = 'Entering react state in the banner Search displays real-time "Search suggestions"(role=region).'
        bp = Plan(
            "demo",
            "",
            [Section("frontend/src/pages/Home.tsx", [], shared)],
        )
        sources = {
            "frontend/src/components.tsx": (
                "export function Layout() {\n"
                '  const [search, setSearch] = useState("");\n'
                "  return <input type=\"search\" aria-label=\"Search\" value={search} "
                "onChange={(event) => setSearch(event.target.value)} />;\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("local state" in m for m in diags.get("frontend/src/components.tsx", []))
        )

        sources["frontend/src/components.tsx"] = (
            "export function Layout() {\n"
            '  const [search, setSearch] = useState("");\n'
            "  return <input type=\"search\" aria-label=\"Search\" value={search} "
            "onChange={(event) => setQuery(event.target.value)} />;\n"
            "}\n"
        )
        self.assertNotIn("frontend/src/components.tsx", verify_plan_contracts(bp, sources))

        quiet = Plan("demo", "A plain page with a searchbox.", [])
        sources["frontend/src/components.tsx"] = (
            "export function Layout() {\n"
            '  const [search, setSearch] = useState("");\n'
            "  return <input type=\"search\" aria-label=\"Search\" value={search} "
            "onChange={(event) => setSearch(event.target.value)} />;\n"
            "}\n"
        )
        self.assertNotIn("frontend/src/components.tsx", verify_plan_contracts(quiet, sources))


    def test_page_repeating_the_layout_session_flash_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section("frontend/src/components.tsx", [], "Layout"),
                Section("frontend/src/pages/Home.tsx", [], "Home"),
            ],
        )
        sources = {
            "frontend/src/components.tsx": (
                '<div role="status" aria-label={session.flash}>{session.flash}</div>'
            ),
            "frontend/src/pages/Home.tsx": (
                '<div role="status" aria-label={flash}>{flash}</div>'
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("session flash" in m for m in diags.get("frontend/src/pages/Home.tsx", []))
        )

    def test_page_static_flash_label_duplicating_the_layout_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section("frontend/src/components.tsx", [], "Layout"),
                Section("frontend/src/pages/Home.tsx", [], "Home"),
            ],
        )
        sources = {
            "frontend/src/components.tsx": (
                '<p role="status" aria-label={session.notice}>{session.notice}</p>'
            ),
            "frontend/src/store.tsx": 'setNotice("Logout successful.");',
            "frontend/src/pages/Home.tsx": (
                '<p role="status" aria-label="Logout successful.">{flash}</p>'
            ),
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any("flash text" in m for m in diags.get("frontend/src/pages/Home.tsx", [])),
            diags,
        )

    def test_header_link_outside_the_navigation_landmark_is_flagged(self):
        bp = Plan(
            "demo",
            "",
            [
                Section(
                    "frontend/src/components.tsx",
                    [],
                    "The requirement says navigation exposes Booking, My 12306 and Sign Out.",
                )
            ],
        )
        sources = {
            "frontend/src/components.tsx": (
                "<header>"
                '<Link href="/tickets">Booking</Link>'
                '<nav aria-label="Personal center menu">'
                '<Link href="/orders">Orders</Link>'
                "</nav></header>"
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any(
                'link "Booking"' in m and "navigation landmark" in m
                for m in diags.get("frontend/src/components.tsx", [])
            ),
            diags,
        )

        sources["frontend/src/components.tsx"] = (
            "<header>"
            '<nav aria-label="Personal center menu">'
            '<Link href="/tickets">Booking</Link>'
            '<Link href="/orders">Orders</Link>'
            "</nav></header>"
        )
        self.assertNotIn(
            "frontend/src/components.tsx", verify_plan_contracts(bp, sources)
        )

    def test_two_alert_elements_rendering_the_same_state_are_flagged(self):
        bp = Plan(
            "demo",
            "",
            [Section("frontend/src/pages/Passengers.tsx", [], "Passengers")],
        )
        sources = {
            "frontend/src/pages/Passengers.tsx": (
                '{error ? <p role="alert" aria-label={error}>{error}</p> : null}\n'
                '{error ? <p role="alert" aria-label={error}>{error}</p> : null}\n'
            )
        }
        diags = verify_plan_contracts(bp, sources)
        self.assertTrue(
            any(
                "separate alert/status" in m
                for m in diags.get("frontend/src/pages/Passengers.tsx", [])
            )
        )


    def test_signature_normalization_preserves_contract_fragments(self):
        sig1 = normalize_failure_signature("at file:///tmp/abc/dist/seed.js?t=1796190001:42:10 | SqliteError: UNIQUE constraint failed: User.email")
        sig2 = normalize_failure_signature("at file:///tmp/xyz/dist/seed.js?t=1796199999:55:3 | SqliteError: UNIQUE constraint failed: User.email")
        self.assertEqual(sig1, sig2)

        cached_nm = _find_cached_node_modules()
        if cached_nm is not None and shutil.which("node"):
            with tempfile.TemporaryDirectory() as directory:
                ws = Path(directory)
                os.symlink(cached_nm, ws / "node_modules")
                contracts = extract_ts_contracts_batch(
                    ws,
                    {
                        "backend/src/routes-q.ts": (
                            'import type Database from "better-sqlite3";\n'
                            "type DB = Database.Database;\n"
                            "export function registerQ(db: DB) { return 1; }\n"
                        ),
                        "frontend/src/store.tsx": (
                            "interface StoreShape { user: string | null; ready: boolean; }\n"
                            "const Ctx = createContext<StoreShape>(null as any);\n"
                            "export function useStore() { return useContext(Ctx); }\n"
                        ),
                    },
                )
                self.assertIn("type DB = Database.Database;", contracts["backend/src/routes-q.ts"])
                self.assertIn("interface StoreShape", contracts["frontend/src/store.tsx"])
                self.assertIn("returns: useContext(Ctx)", contracts["frontend/src/store.tsx"])


class WireContractTest(unittest.TestCase):
    def _plan(self, contracts):
        return Plan("demo", "", [], contracts=contracts)

    def test_backend_only_wire_key_flags_the_client_normalizer(self):
        plan = self._plan({
            "entities": [],
            "endpoints": [{
                "method": "GET",
                "path": "/api/passengers",
                "file": "backend/src/routes-passengers.ts",
                "response_fields": ["id", "name", "id_number"],
                "request_fields": [],
            }],
        })
        sources = {
            "backend/src/routes-passengers.ts": (
                "function serialize(row: Row) {\n"
                "  return { id: String(row.id), name: row.name, id_number: row.passport };\n"
                "}\n"
            ),
            "frontend/src/api.ts": (
                "function normalizePassenger(raw: any) {\n"
                "  const passportNumber = asString(raw.passport_number, raw.passportNumber);\n"
                "  return { id: asString(raw.id), name: asString(raw.name), passportNumber };\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertIn("frontend/src/api.ts", diags)
        self.assertTrue(any("id_number" in m for m in diags["frontend/src/api.ts"]))

    def test_matching_wire_keys_on_both_sides_are_clean(self):
        plan = self._plan({
            "entities": [],
            "endpoints": [{
                "method": "POST",
                "path": "/api/passengers",
                "file": "backend/src/routes-passengers.ts",
                "response_fields": ["id", "name", "passport"],
                "request_fields": ["passport", "name"],
            }],
        })
        sources = {
            "backend/src/routes-passengers.ts": (
                "const passport = text(body.passport);\n"
                "const name = text(body.name);\n"
                "return { id: String(row.id), name: row.name, passport: row.passport };\n"
            ),
            "frontend/src/api.ts": (
                "const created = await request('POST', '/api/passengers', "
                "{ passport: input.passportNumber, name: input.name });\n"
                "const passport = asString(raw.passport, raw.passportNumber);\n"
            ),
        }
        self.assertNotIn("frontend/src/api.ts", verify_plan_contracts(plan, sources))
        self.assertNotIn("backend/src/routes-passengers.ts", verify_plan_contracts(plan, sources))

    def test_no_contracts_means_no_reconciliation(self):
        plan = self._plan({})
        sources = {
            "backend/src/routes.ts": "return { id_number: row.passport };\n",
            "frontend/src/api.ts": "const p = raw.passportNumber;\n",
        }
        self.assertEqual({}, verify_plan_contracts(plan, sources))

    def test_frontend_only_request_key_flags_the_backend_reader(self):
        plan = self._plan({
            "entities": [],
            "endpoints": [{
                "method": "PATCH",
                "path": "/api/orders/:id",
                "file": "backend/src/routes-orders.ts",
                "response_fields": [],
                "request_fields": ["seat_class"],
            }],
        })
        sources = {
            "backend/src/routes-orders.ts": "const seatClass = text(body.seatClass);\n",
            "frontend/src/api.ts": (
                "request(`/api/orders/${id}`, { method: 'PATCH', "
                "body: JSON.stringify({ seat_class: value }) });\n"
            ),
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertIn("backend/src/routes-orders.ts", diags)
        self.assertTrue(any("seat_class" in m for m in diags["backend/src/routes-orders.ts"]))


class DeclaredLinkRoleTest(unittest.TestCase):
    def _plan(self):
        body = 'Global navigation:\n- link "Booking"\n- link "Tickets"\n'
        return Plan("demo", "", [Section("frontend/src/components.tsx", [], body, ["all"])])

    def test_menu_option_rendered_as_menuitem_is_not_the_declared_link(self):
        sources = {
            "frontend/src/components.tsx": (
                '<nav aria-label="Global navigation">\n'
                '  <Link href="/trains">Booking</Link>\n'
                "  {menuOpen && (\n"
                '    <div role="menu">\n'
                '      <Link href="/trains" role="menuitem">Tickets</Link>\n'
                "    </div>\n"
                "  )}\n"
                "</nav>\n"
            ),
        }
        diags = verify_plan_contracts(self._plan(), sources)
        self.assertIn("frontend/src/components.tsx", diags)
        self.assertTrue(any("Tickets" in m and "menuitem" in m
                            for m in diags["frontend/src/components.tsx"]))

    def test_real_link_for_the_declared_name_is_clean(self):
        sources = {
            "frontend/src/components.tsx": (
                '<nav aria-label="Global navigation">\n'
                '  <Link href="/trains">Booking</Link>\n'
                '  <Link href="/trains">Tickets</Link>\n'
                "</nav>\n"
            ),
        }
        self.assertNotIn("frontend/src/components.tsx", verify_plan_contracts(self._plan(), sources))


class OwnerScopedUniqueTest(unittest.TestCase):
    def test_owner_scoped_table_with_a_global_unique_column_is_flagged(self):
        sources = {
            "backend/src/schema.sql": (
                'CREATE TABLE IF NOT EXISTS "Passenger" (\n'
                '  "id" INTEGER PRIMARY KEY AUTOINCREMENT,\n'
                '  "account_id" INTEGER NOT NULL,\n'
                '  "passport" TEXT NOT NULL UNIQUE\n'
                ");\n"
            ),
            "backend/src/routes-passengers.ts": (
                'const dup = db.prepare(`SELECT "id" FROM "Passenger" WHERE "passport" = ?`).get(p);\n'
            ),
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("passport" in m and "UNIQUE" in m
                            for m in diags.get("backend/src/schema.sql", [])))
        self.assertTrue(any("account_id" in m
                            for m in diags.get("backend/src/routes-passengers.ts", [])))

    def test_composite_uniqueness_and_scoped_duplicate_query_are_clean(self):
        sources = {
            "backend/src/schema.sql": (
                'CREATE TABLE IF NOT EXISTS "Passenger" (\n'
                '  "id" INTEGER PRIMARY KEY AUTOINCREMENT,\n'
                '  "account_id" INTEGER NOT NULL,\n'
                '  "passport" TEXT NOT NULL,\n'
                '  UNIQUE("account_id", "passport")\n'
                ");\n"
            ),
            "backend/src/routes-passengers.ts": (
                'const dup = db.prepare(`SELECT "id" FROM "Passenger" '
                'WHERE "account_id" = ? AND "passport" = ?`).get(a, p);\n'
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))

    def test_composite_schema_with_a_global_duplicate_probe_is_flagged(self):
        sources = {
            "backend/src/schema.sql": (
                'CREATE TABLE IF NOT EXISTS "Passenger" (\n'
                '  "id" INTEGER PRIMARY KEY AUTOINCREMENT,\n'
                '  "account_id" INTEGER NOT NULL,\n'
                '  "passport" TEXT NOT NULL,\n'
                '  UNIQUE("account_id", "passport")\n'
                ");\n"
            ),
            "backend/src/routes-passengers.ts": (
                'const dup = db.prepare(`SELECT id FROM "Passenger" '
                "WHERE lower(passport) = lower(?)`).get(p);\n"
            ),
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("account_id" in m and "passport" in m
                            for m in diags.get("backend/src/routes-passengers.ts", [])))


class ExactHeadingTest(unittest.TestCase):
    def test_requirement_heading_colon_is_kept_and_reconciled(self):
        from appgen.planner import (
            Digest,
            Requirement,
            _reconcile_exact_punctuation,
            requirement_controls,
        )

        req = Requirement(
            id="REQ-1",
            name="Booking",
            text="Train Information is a named region containing a Train Information: heading.",
            own_text="Train Information is a named region containing a Train Information: heading.",
        )
        self.assertIn(("heading", "Train Information:"), requirement_controls(req))
        architecture = {"pages": [{
            "route": "/booking",
            "file": "frontend/src/pages/Booking.tsx",
            "elements": [{"role": "heading", "name": "Train Information"}],
        }]}
        _reconcile_exact_punctuation(architecture, Digest("t", [req]))
        self.assertEqual(
            architecture["pages"][0]["elements"][0]["name"], "Train Information:"
        )

    def test_shortened_heading_fails_the_exact_text_check(self):
        plan = Plan("demo", "", [Section(
            "frontend/src/pages/Booking.tsx", [],
            'Page elements:\n- heading "Train Information:"\n', ["all"],
        )])
        sources = {
            "frontend/src/pages/Booking.tsx": (
                'export default function BookingPage() {\n'
                '  return <h1>Train Information</h1>;\n'
                "}\n"
            ),
        }
        diags = verify_plan_contracts(plan, sources)
        self.assertTrue(any("Train Information:" in m
                            for m in diags.get("frontend/src/pages/Booking.tsx", [])))

    def test_exact_heading_text_passes(self):
        plan = Plan("demo", "", [Section(
            "frontend/src/pages/Booking.tsx", [],
            'Page elements:\n- heading "Train Information:"\n', ["all"],
        )])
        sources = {
            "frontend/src/pages/Booking.tsx": (
                'export default function BookingPage() {\n'
                '  return <h1>Train Information:</h1>;\n'
                "}\n"
            ),
        }
        self.assertNotIn("frontend/src/pages/Booking.tsx", verify_plan_contracts(plan, sources))


class CatalogLabelTest(unittest.TestCase):
    def _plan(self):
        return Plan("demo", "", [], contracts={
            "entities": [],
            "endpoints": [],
            "labels": [{"key": "second", "label": "second-class seat"}],
        })

    def test_short_seed_key_without_the_label_is_flagged(self):
        sources = {
            "frontend/src/pages/TicketSearch.tsx": (
                'const seats = [{ class: "second", price: 576 }];\n'
                "return <td>{seat.class}</td>;\n"
            ),
        }
        diags = verify_plan_contracts(self._plan(), sources)
        self.assertTrue(any("second-class seat" in m and "second" in m
                            for m in diags.get("frontend/src/pages/TicketSearch.tsx", [])))

    def test_rendering_the_label_is_clean(self):
        sources = {
            "frontend/src/pages/TicketSearch.tsx": (
                'const seats = [{ class: "second", label: "Second-class seat" }];\n'
                "return <td>{seat.label}</td>;\n"
            ),
        }
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))


class ConstantRowLabelTest(unittest.TestCase):
    def test_literal_label_inside_a_record_map_is_flagged(self):
        sources = {
            "frontend/src/pages/Booking.tsx": (
                "export default function BookingPage() {\n"
                "  return <ul>{passengers.map((passenger) => (\n"
                "    <li key={passenger.id}>\n"
                "      <input type=\"checkbox\" aria-label=\"Passenger Example\" />\n"
                "      <span>{passenger.name}</span>\n"
                "    </li>\n"
                "  ))}</ul>;\n"
                "}\n"
            ),
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("Passenger Example" in m and "same accessible name" in m
                            for m in diags.get("frontend/src/pages/Booking.tsx", [])))

    def test_label_derived_from_the_row_is_clean(self):
        sources = {
            "frontend/src/pages/Booking.tsx": (
                "export default function BookingPage() {\n"
                "  return <ul>{passengers.map((passenger) => (\n"
                "    <li key={passenger.id}>\n"
                "      <input type=\"checkbox\" aria-label={passenger.name} />\n"
                "      <span>{passenger.name}</span>\n"
                "    </li>\n"
                "  ))}</ul>;\n"
                "}\n"
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))


class DetailIdentityTest(unittest.TestCase):
    def _sources(self, nav_field: str, lookup: str) -> dict[str, str]:
        return {
            "frontend/src/api.ts": (
                "export async function getTrain(id: number | string): Promise<Train> {\n"
                "  const data = await request<unknown>(\n"
                "    `/api/trains/${encodeURIComponent(String(id))}`,\n"
                "  );\n"
                "  return data as Train;\n"
                "}\n"
            ),
            "frontend/src/pages/Results.tsx": (
                "function book(train: Train) {\n"
                f'  navigate("/booking?train=" + encodeURIComponent(train.{nav_field}));\n'
                "}\n"
            ),
            "frontend/src/pages/Booking.tsx": (
                "export default function BookingPage() {\n"
                "  const params = new URLSearchParams(location.search);\n"
                '  const trainParam = params.get("train");\n'
                "  useEffect(() => { getTrain(trainParam); }, [trainParam]);\n"
                "  return <main />;\n"
                "}\n"
            ),
            "backend/src/routes-trains.ts": (
                "export function register(app, db) {\n"
                '  app.get("/api/trains/:id", (req, res) => {\n'
                f'    const row = db.prepare(\'SELECT * FROM "trains" WHERE "{lookup}" = ?\')'
                ".get(req.params.id);\n"
                "    res.json(row);\n"
                "  });\n"
                "}\n"
            ),
        }

    def test_public_code_navigation_into_an_id_endpoint_is_flagged(self):
        diags = verify_plan_contracts(Plan("demo", "", []), self._sources("number", "id"))
        self.assertTrue(any("number" in m and "/api/trains/:id" in m
                            for m in diags.get("frontend/src/pages/Results.tsx", [])))

    def test_matching_identifier_is_clean(self):
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), self._sources("id", "id")))
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), self._sources("number", "number")))

    def test_path_param_navigation_into_an_id_endpoint_is_flagged(self):
        sources = self._sources("number", "id")
        sources["frontend/src/pages/Results.tsx"] = (
            "function book(train: Train) {\n"
            "  navigate(`/booking/${encodeURIComponent(train.number)}`);\n"
            "}\n"
        )
        sources["frontend/src/pages/Booking.tsx"] = (
            "export default function BookingPage() {\n"
            "  const location = useLocation();\n"
            '  const match = matchRoute("/booking/:id", location.path);\n'
            '  const trainNumber = match?.id ?? "";\n'
            "  useEffect(() => { getTrain(trainNumber); }, [trainNumber]);\n"
            "  return <main />;\n"
            "}\n"
        )
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("number" in m and "/api/trains/:id" in m
                            for m in diags.get("frontend/src/pages/Results.tsx", [])))

    def test_url_search_params_public_code_is_flagged(self):
        sources = self._sources("number", "id")
        sources["frontend/src/pages/Results.tsx"] = (
            "function bookingHref(train: Train) {\n"
            "  const params = new URLSearchParams();\n"
            '  params.set("train", String(train.number));\n'
            "  return `/booking?${params.toString()}`;\n"
            "}\n"
        )
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("number" in m and "/api/trains/:id" in m
                            for m in diags.get("frontend/src/pages/Results.tsx", [])))

        sources["frontend/src/pages/Results.tsx"] = sources[
            "frontend/src/pages/Results.tsx"
        ].replace("String(train.number)", "String(train.id)")
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))

    def test_fetcher_with_a_query_suffix_still_counts_as_a_detail_fetch(self):
        sources = self._sources("number", "id")
        sources["frontend/src/api.ts"] = (
            "export async function getTrain(id: number | string, date: string): Promise<Train> {\n"
            "  const search = new URLSearchParams();\n"
            '  if (date !== "") search.set("date", date);\n'
            "  const qs = search.toString();\n"
            "  const data = await request<unknown>(\n"
            "    `/api/trains/${encodeURIComponent(String(id))}${qs ? `?${qs}` : \"\"}`,\n"
            "  );\n"
            "  return data as Train;\n"
            "}\n"
        )
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("number" in m and "/api/trains/:id" in m
                            for m in diags.get("frontend/src/pages/Results.tsx", [])))

    def test_nested_collection_fetcher_is_not_a_detail_fetch(self):
        sources = self._sources("number", "id")
        sources["frontend/src/api.ts"] = (
            "export async function listPages(bookId: number | string): Promise<Page[]> {\n"
            "  const data = await request<unknown>(\n"
            "    `/api/books/${encodeURIComponent(String(bookId))}/pages`,\n"
            "  );\n"
            "  return data as Page[];\n"
            "}\n"
        )
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))


class AmbiguousErrorStatusTest(unittest.TestCase):
    def test_two_failures_behind_one_status_with_a_client_status_map_is_flagged(self):
        sources = {
            "backend/src/routes-auth.ts": (
                'app.post("/api/auth/login", (req, res) => {\n'
                "  if (!row) { res.status(401).json({ error: ERR_USER_NOT_FOUND }); return; }\n"
                "  if (!ok) { res.status(401).json({ error: ERR_INCORRECT_PASSWORD }); return; }\n"
                "});\n"
            ),
            "frontend/src/pages/Login.tsx": (
                'if (code === 401) { setError("Incorrect password."); }\n'
            ),
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("401" in m and "different failures" in m
                            for m in diags.get("frontend/src/pages/Login.tsx", [])))

    def test_distinct_statuses_are_clean(self):
        sources = {
            "backend/src/routes-auth.ts": (
                'app.post("/api/auth/login", (req, res) => {\n'
                "  if (!row) { res.status(404).json({ error: ERR_USER_NOT_FOUND }); return; }\n"
                "  if (!ok) { res.status(401).json({ error: ERR_INCORRECT_PASSWORD }); return; }\n"
                "});\n"
            ),
            "frontend/src/pages/Login.tsx": (
                'if (code === 404) { setError("User not found."); }\n'
                'if (code === 401) { setError("Incorrect password."); }\n'
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))

    def test_status_the_handler_never_sends_is_flagged(self):
        sources = {
            "backend/src/auth.ts": (
                "export function authenticate(db: Database, id: string, password: string):\n"
                "  { user: User } | { error: string } {\n"
                "  if (!id) return { error: 'Missing credentials.' };\n"
                "  if (!row) return { error: 'User not found.' };\n"
                "  if (!ok) return { error: 'Incorrect password.' };\n"
                "  return { user: row };\n"
                "}\n"
            ),
            "backend/src/routes-auth.ts": (
                'app.post("/api/auth/login", (req, res) => {\n'
                "  const result = authenticate(db, identifier, password);\n"
                "  if ('error' in result) {\n"
                "    const status = result.error === 'Missing credentials.' ? 400 : 401;\n"
                "    res.status(status).json({ message: result.error });\n"
                "    return;\n"
                "  }\n"
                "  res.json(result.user);\n"
                "});\n"
            ),
            "frontend/src/pages/Login.tsx": (
                'if (err.status === 404) { setError("User not found."); }\n'
                'if (err.status === 401) { setError("Incorrect password."); }\n'
            ),
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        messages = diags.get("frontend/src/pages/Login.tsx", [])
        self.assertTrue(any("404" in m and "User not found." in m for m in messages))
        self.assertFalse(any("401" in m and "Incorrect password." in m for m in messages))


class DelayedNavigationTest(unittest.TestCase):
    PAGE = "frontend/src/pages/Login.tsx"

    def _verify(self, src: str):
        return verify_plan_contracts(Plan("demo", "", []), {self.PAGE: src})

    def test_navigation_on_an_uncancelled_timer_is_flagged(self):
        src = (
            "window.setTimeout(() => {\n"
            '  navigate("/");\n'
            "}, 1500);\n"
        )
        diags = self._verify(src)
        self.assertTrue(any("setTimeout" in m for m in diags.get(self.PAGE, [])))

    def test_timer_cancelled_on_unmount_is_clean(self):
        src = (
            "const id = useRef<number | null>(null);\n"
            "useEffect(() => () => { if (id.current) window.clearTimeout(id.current); }, []);\n"
            "id.current = window.setTimeout(() => {\n"
            '  navigate("/orders");\n'
            "}, 1200);\n"
        )
        self.assertEqual({}, self._verify(src))

    def test_settimeout_without_navigation_is_clean(self):
        src = "window.setTimeout(() => setStatus(null), 3000);\n"
        self.assertEqual({}, self._verify(src))


class TransientStatusTest(unittest.TestCase):
    def test_status_set_then_navigate_is_flagged(self):
        sources = {
            "frontend/src/pages/Login.tsx": (
                'const LOGIN_SUCCESS_MESSAGE = "Login successful";\n'
                "export default function Login() {\n"
                '  const [status, setStatus] = useState<string | null>(null);\n'
                "  const handleSubmit = async () => {\n"
                "    await signIn(identifier, password);\n"
                "    setStatus(LOGIN_SUCCESS_MESSAGE);\n"
                "    navigate(from, { replace: true });\n"
                "  };\n"
                '  return <div>{status !== null && <div role="status">{status}</div>}</div>;\n'
                "}\n"
            ),
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("page-local status" in m and "navigate" in m
                            for m in diags.get("frontend/src/pages/Login.tsx", [])))

    def test_status_without_navigation_is_clean(self):
        sources = {
            "frontend/src/pages/Login.tsx": (
                "export default function Login() {\n"
                '  const [status, setStatus] = useState<string | null>(null);\n'
                "  const handleSubmit = async () => {\n"
                "    await signIn(identifier, password);\n"
                '    setStatus("Login successful");\n'
                "  };\n"
                '  return <div>{status !== null && <div role="status">{status}</div>}</div>;\n'
                "}\n"
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))

    def test_store_published_flash_with_navigation_is_clean(self):
        sources = {
            "frontend/src/pages/Login.tsx": (
                "export default function Login() {\n"
                "  const { signIn, setFlash } = useSession();\n"
                "  const handleSubmit = async () => {\n"
                "    await signIn(identifier, password);\n"
                '    setFlash("Login successful");\n'
                "    navigate(from, { replace: true });\n"
                "  };\n"
                "  return <div />;\n"
                "}\n"
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))

    def test_local_status_is_clean_when_the_store_also_publishes_it(self):
        sources = {
            "frontend/src/pages/Login.tsx": (
                'const LOGIN_SUCCESS = "Login successful";\n'
                "export default function Login() {\n"
                "  const { signIn, setStatus } = useAuth();\n"
                '  const [statusMessage, setStatusMessage] = useState<string | null>(null);\n'
                "  const handleSubmit = async () => {\n"
                "    await signIn(identifier, password);\n"
                "    setStatus(LOGIN_SUCCESS);\n"
                "    setStatusMessage(LOGIN_SUCCESS);\n"
                '    navigate("/", { replace: true });\n'
                "  };\n"
                "  return <div>{statusMessage}</div>;\n"
                "}\n"
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))


class CompoundCopyTest(unittest.TestCase):
    SENTENCE = "Confirmation opens payment showing Seats are locked, Time remained to complete your payment: and the countdown."

    def _plan(self):
        return Plan("demo", "", [Section("frontend/src/pages/Payment.tsx", [], self.SENTENCE, [])])

    def test_split_sentence_is_flagged(self):
        sources = {
            "frontend/src/pages/Payment.tsx": (
                '<h2 className="x">Seats are locked</h2>\n'
                '<p className="y">Time remained to complete your payment:</p>\n'
            ),
        }
        diags = verify_plan_contracts(self._plan(), sources)
        self.assertTrue(any("one sentence" in m and "tail clause" in m
                            for m in diags.get("frontend/src/pages/Payment.tsx", [])))
        self.assertTrue(any("Seats are locked, Time remained to complete your payment:" in m
                            for m in diags.get("frontend/src/pages/Payment.tsx", [])))

    def test_contiguous_sentence_is_clean(self):
        sources = {
            "frontend/src/pages/Payment.tsx": (
                '<p className="y">Seats are locked, Time remained to complete your payment:</p>\n'
            ),
        }
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))


class InventoryCoercionTest(unittest.TestCase):
    def test_boolean_mapper_of_availability_is_flagged(self):
        sources = {
            "frontend/src/api.ts": (
                "function bool(value: unknown): boolean { return value === true || value === 1; }\n"
                'available: bool(pick(raw, "available", "remaining")),\n'
            ),
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("coerces `available`" in m
                            for m in diags.get("frontend/src/api.ts", [])))

    def test_raw_availability_passthrough_is_clean(self):
        sources = {
            "frontend/src/api.ts": (
                'available: pick(raw, "available", "remaining"),\n'
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))


class GatedMenuRouteTest(unittest.TestCase):
    CHROME = "frontend/src/components.tsx"

    def _verify(self, src: str):
        return verify_plan_contracts(Plan("demo", "", []), {self.CHROME: src})

    def test_menu_gated_to_one_route_linking_elsewhere_is_flagged(self):
        src = (
            '{user && location.path === "/personal" ? (\n'
            '<nav aria-label="Personal center menu">\n'
            '<Link href="/ticket-orders">Ticket orders</Link>\n'
            '<Link href="/passengers">My Passengers</Link>\n'
            "</nav>\n"
            ") : null}\n"
        )
        diags = self._verify(src)
        self.assertTrue(
            any("unmounts the menu" in m for m in diags.get(self.CHROME, [])), diags
        )

    def test_menu_covering_only_its_own_subroutes_is_clean(self):
        src = (
            '{user && location.path === "/personal" ? (\n'
            '<nav aria-label="Personal center menu">\n'
            '<Link href="/personal/orders">Ticket orders</Link>\n'
            "</nav>\n"
            ") : null}\n"
        )
        self.assertEqual({}, self._verify(src))


class NavigationLandmarkTest(unittest.TestCase):
    PAGE = "frontend/src/pages/PersonalCenter.tsx"

    def _plan(self):
        return Plan("demo", "", [Section(
            self.PAGE, [], "Personal center menu is a navigation landmark exposing links.", []
        )])

    def test_region_wrapped_differently_named_nav_is_flagged(self):
        sources = {self.PAGE: (
            '<section role="region" aria-label="Personal center menu">'
            '<nav aria-label="Personal center navigation"><a href="/x">X</a></nav></section>'
        )}
        diags = verify_plan_contracts(self._plan(), sources)
        self.assertTrue(any("navigation landmark" in m
                            for m in diags.get(self.PAGE, [])))

    def test_named_nav_is_clean(self):
        sources = {self.PAGE: (
            '<nav aria-label="Personal center menu"><a href="/x">X</a></nav>'
        )}
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))

    def test_nav_label_declared_as_a_constant_is_clean(self):
        sources = {
            "frontend/src/store.tsx": (
                'const MENU_LABEL = "Personal center menu";\n'
                "export function PersonalCenterNav({ children }: { children: ReactNode }) {\n"
                "  return <nav aria-label={MENU_LABEL}>{children}</nav>;\n"
                "}\n"
            ),
            "frontend/src/components.tsx": (
                "<PersonalCenterNav><a href=\"/x\">X</a></PersonalCenterNav>\n"
            ),
        }
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))


class RetainedRegionTest(unittest.TestCase):
    SENTENCE = (
        '"Order details"(role=region) and "Payment information"(role=region) retain the same '
        "selected train, passenger, passport, ticket class, and fare as confirmation, with "
        "Total: ￥xxxx.xx."
    )

    def _plan(self):
        return Plan("demo", "", [Section(
            "frontend/src/pages/Payment.tsx", [], self.SENTENCE, []
        )])

    def _sources(self, order_details: str, payment_info: str) -> dict[str, str]:
        return {
            "frontend/src/pages/Payment.tsx": (
                f'<section aria-label="Order details">{order_details}</section>\n'
                f'<section aria-label="Payment information">{payment_info}</section>\n'
            ),
        }

    def test_region_missing_retained_fields_is_flagged(self):
        sources = self._sources(
            "<dd>{order.train_number}</dd><dd>{order.departure_date}</dd>",
            "<dd>{order.passenger_name}</dd><dd>{order.passport_number}</dd>"
            "<dd>{order.seat_class}</dd><dd>{order.total}</dd>",
        )
        diags = verify_plan_contracts(self._plan(), sources)
        messages = diags.get("frontend/src/pages/Payment.tsx", [])
        self.assertTrue(any("retain the selected journey" in m and "passenger name" in m
                            for m in messages))
        self.assertTrue(any("passport number" in m for m in messages))

    def test_both_regions_rendering_every_field_is_clean(self):
        body = (
            "<dd>{order.train_number}</dd><dd>{order.passenger_name}</dd>"
            "<dd>{order.passport_number}</dd><dd>{order.seat_class}</dd>"
            "<dd>{order.total}</dd>"
        )
        sources = self._sources(body, body)
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))


    def test_fields_rendered_through_a_rows_array_are_clean(self):
        rows = (
            "const rows = order ? [\n"
            "  { label: 'Passenger', value: passengerName },\n"
            "  { label: 'Passport', value: passengerPassport },\n"
            "  { label: 'Ticket class', value: ticketClass },\n"
            "] : [];\n"
        )
        body = (
            "<dl>{rows.map((row) => (<div>{row.value}</div>))}</dl>"
            "<p>Total: {total}</p>"
        )
        sources = {
            "frontend/src/pages/Payment.tsx": (
                rows
                + f'<section aria-label="Order details">{body}</section>\n'
                + f'<section aria-label="Payment information">{body}</section>\n'
            ),
        }
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))


class DeadFlashTest(unittest.TestCase):
    def test_flash_key_nobody_reads_is_flagged(self):
        sources = {
            "frontend/src/pages/Booking.tsx": (
                'window.sessionStorage.setItem("orderFlash", "Order submitted successfully.");\n'
            ),
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("no source ever reads that key" in m
                            for m in diags.get("frontend/src/pages/Booking.tsx", [])))

    def test_flash_key_read_elsewhere_is_clean(self):
        sources = {
            "frontend/src/pages/Booking.tsx": (
                'window.sessionStorage.setItem("orderFlash", "Order submitted successfully.");\n'
            ),
            "frontend/src/pages/Payment.tsx": (
                'const flash = window.sessionStorage.getItem("orderFlash");\n'
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))


class OrderRowStatusTest(unittest.TestCase):
    PAGE = "frontend/src/pages/Orders.tsx"

    def _plan(self):
        return Plan("demo", "", [Section(
            self.PAGE,
            [],
            'Tabs "Uncompleted orders" and "Upcoming trips". Unpaid orders stay Unpaid; '
            "paid orders show Paid with Refund.",
            [],
        )])

    def test_row_without_status_word_is_flagged(self):
        sources = {self.PAGE: (
            "const unpaid = listOrders({ category: 'uncompleted' });\n"
            "<tr><td>{order.train_number}</td><td><button>Pay</button></td></tr>"
        )}
        diags = verify_plan_contracts(self._plan(), sources)
        self.assertTrue(any("status word" in m for m in diags.get(self.PAGE, [])))

    def test_row_rendering_status_word_is_clean(self):
        sources = {self.PAGE: (
            "const unpaid = listOrders({ category: 'uncompleted' });\n"
            '<tr><td>{order.train_number}</td>'
            '<td>{order.status === "paid" ? "Paid" : "Unpaid"}</td>'
            "<td><button>Pay</button></td></tr>"
        )}
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))


class OrderCategoryClockTest(unittest.TestCase):
    PAGE = "frontend/src/pages/Orders.tsx"

    def _plan(self):
        return Plan("demo", "", [Section(
            self.PAGE, [], 'Paid orders appear under "Upcoming trips".', []
        )])

    def test_date_comparison_against_client_clock_is_flagged(self):
        sources = {self.PAGE: (
            "const upcoming = orders.filter("
            '(o) => o.status === "paid" && o.departure_date >= today);\n'
        )}
        diags = verify_plan_contracts(self._plan(), sources)
        self.assertTrue(any("client clock" in m for m in diags.get(self.PAGE, [])))

    def test_status_only_classification_is_clean(self):
        sources = {self.PAGE: (
            "const upcoming = orders.filter((o) => o.status === 'paid');\n"
        )}
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))


class ReloadPersistentTabTest(unittest.TestCase):
    PAGE = "frontend/src/pages/TicketOrders.tsx"
    STORE = "frontend/src/store.tsx"

    def _plan(self, sentence: str = "Status and category survive reload."):
        return Plan("demo", "", [Section(self.PAGE, [], sentence, [])])

    def _sources(self, store_extra: str = "") -> dict[str, str]:
        return {
            self.STORE: (
                "export function AppProvider({ children }: { children: ReactNode }) {\n"
                '  const [category, setCategoryState] = useState<OrderCategory>("unpaid");\n'
                "  const setCategory = useCallback((next: OrderCategory) => {\n"
                "    setCategoryState(next);\n"
                "  }, []);\n"
                f"{store_extra}"
                "  return <OrderCategoryContext.Provider value={value}>{children}</OrderCategoryContext.Provider>;\n"
                "}\n"
            ),
            self.PAGE: (
                "export default function TicketOrders() {\n"
                "  const { category, setCategory } = useOrderCategory();\n"
                '  return <div role="tablist">\n'
                '    <button role="tab" aria-selected={category === "upcoming"}\n'
                '      onClick={() => setCategory("upcoming")}>Upcoming trips</button>\n'
                "  </div>;\n"
                "}\n"
            ),
        }

    def test_state_only_category_is_flagged(self):
        diags = verify_plan_contracts(self._plan(), self._sources())
        self.assertTrue(any("survives reload" in m and "`category`" in m
                            for m in diags.get(self.PAGE, [])))

    def test_storage_backed_category_is_clean(self):
        sources = self._sources(
            '  useEffect(() => {\n'
            '    setCategoryState((localStorage.getItem("orderCategory") as OrderCategory) ?? "unpaid");\n'
            "  }, []);\n"
        )
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))

    def test_persistence_phrase_about_something_else_is_clean(self):
        sources = self._sources()
        self.assertEqual(
            {},
            verify_plan_contracts(self._plan("The note survives reload."), sources),
        )


class CatalogLabelCaseTest(unittest.TestCase):
    PAGE = "frontend/src/pages/TrainResults.tsx"

    def _plan(self):
        return Plan("demo", "", [], contracts={
            "labels": [{
                "key": "second",
                "label": "second-class seat",
                "variants": ["second-class seat", "Second-class seat"],
            }],
        })

    def test_lowercase_label_in_a_row_is_flagged(self):
        sources = {self.PAGE: (
            'const SEAT_LABELS = { second: "second-class seat" };\n'
            "<tr><td>{SEAT_LABELS[seat.seat_class]}</td><td>CNY {seat.price}</td></tr>"
        )}
        diags = verify_plan_contracts(self._plan(), sources)
        self.assertTrue(any("standalone label" in m for m in diags.get(self.PAGE, [])))

    def test_capitalized_label_in_a_row_is_clean(self):
        sources = {self.PAGE: (
            'const SEAT_LABELS = { second: "Second-class seat" };\n'
            "<tr><td>{SEAT_LABELS[seat.seat_class]}</td><td>CNY {seat.price}</td></tr>"
        )}
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))

    def test_row_rendering_the_lowercase_label_through_a_helper_is_flagged(self):
        sources = {
            "frontend/src/api.ts": (
                "export function seatClassSentenceLabel(key: string): string {\n"
                "  const labels: Record<string, string> = { second: \"second-class seat\" };\n"
                "  return labels[key] ?? key;\n"
                "}\n"
            ),
            self.PAGE: (
                "<tr><td>{seatClassSentenceLabel(train.seat_class)}</td>"
                "<td>CNY {train.price}</td><td><button>Book</button></td></tr>"
            ),
        }
        diags = verify_plan_contracts(self._plan(), sources)
        self.assertTrue(any("standalone label" in m for m in diags.get(self.PAGE, [])))

    def test_row_rendering_the_capitalized_label_through_a_helper_is_clean(self):
        sources = {
            "frontend/src/api.ts": (
                "export function seatClassLabel(key: string): string {\n"
                "  const labels: Record<string, string> = { second: \"Second-class seat\" };\n"
                "  return labels[key] ?? key;\n"
                "}\n"
            ),
            self.PAGE: (
                "<tr><td>{seatClassLabel(train.seat_class)}</td>"
                "<td>CNY {train.price}</td></tr>"
            ),
        }
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))


class SendHelperRequestKeysTest(unittest.TestCase):
    def test_named_payload_passed_to_a_helper_is_recognized(self):
        sources = {
            "frontend/src/api.ts": (
                "async function send(method: string, path: string, payload?: unknown) {}\n"
                "export async function save(input: { name: string }) {\n"
                "  const payload = { name: input.name };\n"
                '  return send("POST", "/api/things", payload);\n'
                "}\n"
            ),
            "backend/src/routes-things.ts": (
                'app.post("/api/things", (req, res) => {\n'
                "  const body = req.body ?? {};\n"
                "  const name = String(body.name ?? '');\n"
                "  if (!name) return res.status(400).json({ error: 'Missing' });\n"
                "  res.json({ name });\n"
                "});\n"
            ),
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertFalse(any(
            "never sends that key" in message
            for messages in diags.values()
            for message in messages
        ))


class AutofixRequestKeysTest(unittest.TestCase):
    BACKEND = (
        'app.post("/api/passengers", (req, res) => {\n'
        "  const body = (req.body ?? {}) as Record<string, unknown>;\n"
        "  const birthDate = text(body.birth_date);\n"
        "  const name = text(body.name);\n"
        "});\n"
    )

    def test_unread_body_key_is_renamed_to_the_read_key(self):
        client = (
            "export async function createPassenger(input: PassengerInput) {\n"
            "  const birthDate = input.birth_date ?? '';\n"
            "  await apiFetch('/api/passengers', {\n"
            "    method: 'POST',\n"
            "    body: JSON.stringify({\n"
            "      name: input.name,\n"
            "      date: birthDate,\n"
            "    }),\n"
            "  });\n"
            "}\n"
        )
        fixed = autofix_request_keys({
            "backend/src/routes-passengers.ts": self.BACKEND,
            "frontend/src/api.ts": client,
        })
        self.assertIn("birth_date: birthDate", fixed["frontend/src/api.ts"])
        self.assertNotIn("\n      date: birthDate", fixed["frontend/src/api.ts"])

    def test_matching_body_is_untouched(self):
        client = (
            "  await apiFetch('/api/passengers', {\n"
            "    method: 'POST',\n"
            "    body: JSON.stringify({ name: input.name, birth_date: input.birth_date }),\n"
            "  });\n"
        )
        fixed = autofix_request_keys({
            "backend/src/routes-passengers.ts": self.BACKEND,
            "frontend/src/api.ts": client,
        })
        self.assertEqual({}, fixed)


class PlannedLinkTest(unittest.TestCase):
    PAGE = "frontend/src/components.tsx"

    def _plan(self):
        return Plan("demo", "", [Section(
            self.PAGE, [], 'Header: `<Link to="/trains">Booking</Link>`.', []
        )])

    def test_missing_link_entry_is_flagged(self):
        sources = {self.PAGE: (
            '<nav aria-label="Global navigation">\n'
            '<Link href="/trains" onFocus={() => setOpen(true)}>\n  Tickets\n</Link>\n'
            "</nav>\n"
        )}
        diags = verify_plan_contracts(self._plan(), sources)
        self.assertTrue(any("`<Link>Booking</Link>`" in m
                            for m in diags.get(self.PAGE, [])))

    def test_rendered_link_entry_is_clean(self):
        sources = {self.PAGE: (
            '<nav aria-label="Global navigation">\n'
            '<Link\n  href="/trains"\n  onFocus={() => setOpen(true)}\n>\n  Booking\n</Link>\n'
            "</nav>\n"
        )}
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))


class SharedStatusLabelTest(unittest.TestCase):
    def test_flash_rendered_by_layout_satisfies_the_declared_status(self):
        plan = Plan("demo", "", [Section(
            "frontend/src/pages/Home.tsx", [], '- status "Logout successful."', []
        )])
        sources = {
            "frontend/src/store.tsx": "setStatus('Logout successful.');\n",
            "frontend/src/components.tsx": (
                'const { status } = useAuth();\n'
                '<div role="status" aria-label={status}>{status}</div>\n'
            ),
        }
        self.assertEqual({}, verify_plan_contracts(plan, sources))


class GluedLocalIdentifierTest(unittest.TestCase):
    PAGE = "frontend/src/pages/Results.tsx"

    def _verify(self, cell_body: str):
        sources = {self.PAGE: (
            "export default function Results() {\n"
            "  const number = String(train.train_id ?? train.train_code ?? '');\n"
            "  return <table><tbody><tr>\n"
            f"    <td>{cell_body}</td>\n"
            "  </tr></tbody></table>;\n"
            "}\n"
        )}
        return verify_plan_contracts(Plan("demo", "", []), sources).get(self.PAGE, [])

    def test_local_binding_glued_to_a_sibling_is_flagged(self):
        messages = self._verify(
            '<span className="block">{number}</span>\n'
            '<span className="block">{train.from_station}</span>'
        )
        self.assertTrue(any("glues the identifier" in m for m in messages))

    def test_identifier_in_its_own_cell_is_clean(self):
        self.assertEqual([], self._verify('<span className="block">{number}</span>'))


class DuplicateNavLinkTest(unittest.TestCase):
    LAYOUT = (
        '<nav aria-label="Global navigation">\n'
        '<Link href="/login">Login</Link>\n'
        '<Link href="/register">Register</Link>\n'
        "</nav>\n"
    )

    def test_page_repeating_a_header_link_is_flagged(self):
        page = "frontend/src/pages/Home.tsx"
        sources = {
            "frontend/src/components.tsx": self.LAYOUT,
            page: '<p>New here? <Link href="/register">Register</Link></p>\n',
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any('link "Register"' in m for m in diags.get(page, [])))

    def test_page_own_navigation_may_reuse_a_label(self):
        page = "frontend/src/pages/Detail.tsx"
        sources = {
            "frontend/src/components.tsx": self.LAYOUT,
            page: '<nav aria-label="Breadcrumb"><Link href="/login">Login</Link></nav>\n',
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))


class ImageAccessibleNameTest(unittest.TestCase):
    SENTENCE = (
        "Notice is a region showing the correct account name and a Notice image."
    )

    def _plan(self):
        return Plan("demo", "", [Section(
            "frontend/src/pages/Center.tsx", [], self.SENTENCE, []
        )])

    def test_alt_prefixing_the_name_is_flagged(self):
        sources = {
            "frontend/src/pages/Center.tsx": '<img src={notice} alt="Notice image" />\n',
        }
        diags = verify_plan_contracts(self._plan(), sources)
        self.assertTrue(any('image with alt "Notice image"' in m for m in
                            diags.get("frontend/src/pages/Center.tsx", [])))

    def test_alt_equal_to_the_name_is_clean(self):
        sources = {
            "frontend/src/pages/Center.tsx": '<img src={notice} alt="Notice" />\n',
        }
        self.assertEqual({}, verify_plan_contracts(self._plan(), sources))


class ReusedSummaryCopyTest(unittest.TestCase):
    PAGE = "frontend/src/pages/Payment.tsx"

    def test_summary_component_rendered_twice_is_flagged(self):
        sources = {self.PAGE: (
            "function OrderSummary({ order }: { order: Order }) {\n"
            "  return (<p>Total: ￥{formatMoney(order.total)}</p>);\n"
            "}\n"
            "export default function Payment() {\n"
            '  return (<div><section aria-label="Order details"><OrderSummary order={order} /></section>\n'
            '    <section aria-label="Payment information"><OrderSummary order={order} /></section></div>);\n'
            "}\n"
        )}
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("prints the exact total line" in m
                            for m in diags.get(self.PAGE, [])))

    def test_summary_component_rendered_once_is_clean(self):
        sources = {self.PAGE: (
            "function OrderSummary({ order }: { order: Order }) {\n"
            "  return (<p>Total: ￥{formatMoney(order.total)}</p>);\n"
            "}\n"
            "export default function Payment() {\n"
            '  return (<section aria-label="Order details"><OrderSummary order={order} /></section>);\n'
            "}\n"
        )}
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))


class UnroutedNavigationTest(unittest.TestCase):
    APP = (
        "const params = matchRoute('/orders/:orderId', path);\n"
        "if (path === '/') return <Home />;\n"
        "if (path === '/orders') return <Orders />;\n"
    )

    def _verify(self, page_src: str):
        page = "frontend/src/pages/Orders.tsx"
        sources = {
            "frontend/src/App.tsx": self.APP,
            page: page_src,
        }
        return verify_plan_contracts(Plan("demo", "", []), sources).get(page, [])

    def test_invented_navigation_prefix_is_flagged(self):
        messages = self._verify("navigate(`/payment?order=${order.id}`);\n")
        self.assertTrue(any('navigates to "/payment' in m for m in messages))

    def test_navigation_to_a_routed_param_path_is_clean(self):
        self.assertEqual([], self._verify("navigate(`/orders/${order.id}`);\n"))

    def test_navigation_with_query_to_a_routed_path_is_clean(self):
        self.assertEqual([], self._verify("navigate('/orders?tab=upcoming');\n"))


class CurrencySurfaceTest(unittest.TestCase):
    SENTENCE = (
        'The row shows the Second-class seat price as CNY 576 (the same fare displayed '
        "as ￥576.0 on its booking form)."
    )
    PAGE = "frontend/src/pages/Results.tsx"

    def _verify(self, src: str):
        plan = Plan("demo", "", [Section(self.PAGE, [], self.SENTENCE, [])])
        sources = {self.PAGE: src}
        return verify_plan_contracts(plan, sources).get(self.PAGE, [])

    def test_missing_currency_code_is_flagged(self):
        messages = self._verify(
            "function formatPrice(price: number) { return `￥${price.toFixed(1)}`; }\n"
        )
        self.assertTrue(any("CNY" in m and "currency token" in m for m in messages))

    def test_rendered_currency_code_is_clean(self):
        self.assertEqual([], self._verify(
            "function formatPrice(price: number) { return `CNY ${price.toFixed(0)}`; }\n"
        ))


class EsmRequireTest(unittest.TestCase):
    PATH = "backend/src/routes-auth.ts"

    def _verify(self, src: str):
        sources = {self.PATH: src}
        return verify_plan_contracts(Plan("demo", "", []), sources).get(self.PATH, [])

    def test_require_inside_es_module_is_flagged(self):
        messages = self._verify(
            'import { app } from "./routes.js";\n'
            'const { createSession } = require("./auth.js");\n'
        )
        self.assertTrue(any("`require(...)`" in m for m in messages))

    def test_static_import_is_clean(self):
        self.assertEqual([], self._verify(
            'import { createSession } from "./auth.js";\n'
            "const token = createSession(db, 1);\n"
        ))


class EarlyReturnErrorTest(unittest.TestCase):
    def test_three_early_returns_through_one_slot_are_flagged(self):
        page = "frontend/src/pages/Home.tsx"
        sources = {page: (
            "function search() {\n"
            '  if (!from) { setError("Please enter a valid departure place."); return; }\n'
            '  if (!to) { setError("Please enter a valid arrival place."); return; }\n'
            '  if (!ok) { setError("Please choose a departure date from 2026-07-21 through '
            '2026-08-04."); return; }\n'
            "}\n"
        )}
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("funnels 3" in m for m in diags.get(page, [])))

    def test_two_exclusive_outcomes_are_clean(self):
        page = "frontend/src/pages/Login.tsx"
        sources = {page: (
            "function login() {\n"
            '  if (!account) { setErrorMessage("Enter your account and password."); return; }\n'
            '  if (!agree) { setErrorMessage("Agree to terms is required."); return; }\n'
            "}\n"
        )}
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))


class OptionalSetterTest(unittest.TestCase):
    def test_optional_call_to_an_undefined_setter_is_flagged(self):
        page = "frontend/src/pages/Booking.tsx"
        sources = {page: (
            "const flashCapable = booking as unknown as { setFlash?: (m: string) => void };\n"
            'flashCapable.setFlash?.("Order submitted successfully.");\n'
        )}
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("no store, provider or context" in m for m in diags.get(page, [])))

    def test_optional_call_to_a_defined_setter_is_clean(self):
        sources = {
            "frontend/src/store.tsx": (
                "export function Provider({ children }) {\n"
                "  const setFlash = useCallback((m: string) => setF(m), []);\n"
                "  return <Ctx.Provider value={{ setFlash }}>{children}</Ctx.Provider>;\n"
                "}\n"
            ),
            "frontend/src/pages/Booking.tsx": (
                'booking.setFlash?.("Order submitted successfully.");\n'
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))


class SeededOrdersTest(unittest.TestCase):
    PLAN_TEXT = "Each scenario account starts with no other frequent passengers/current orders initially."

    def _verify(self, seed: str):
        plan = Plan("demo", "", [Section("backend/src/seed.ts", [], self.PLAN_TEXT, [])])
        return verify_plan_contracts(plan, {"backend/src/seed.ts": seed})

    def test_seeded_orders_are_flagged(self):
        diags = self._verify('db.prepare(`INSERT INTO "orders" ("id") VALUES (?)`);\n')
        self.assertTrue(any("inserts into \"orders\"" in m
                            for m in diags.get("backend/src/seed.ts", [])))

    def test_catalog_only_seed_is_clean(self):
        self.assertEqual({}, self._verify('db.prepare(`INSERT INTO "train_services" ("id") VALUES (?)`);\n'))


class SharedCaseMobileTest(unittest.TestCase):
    PLAN_TEXT = (
        '{"accounts": [{"username": "center_user__a1", "display_name": "center_user"}]}\n'
        '{"accounts": [{"username": "center_user__b2", "display_name": "center_user"}]}\n'
        '"specific_identity": {"center_user": {"mobile": "13800000020"}}\n'
    )

    def _verify(self, schema: str):
        plan = Plan("demo", "", [Section("backend/src/schema.sql", [], self.PLAN_TEXT, [])])
        return verify_plan_contracts(plan, {"backend/src/schema.sql": schema})

    def test_unique_shared_mobile_is_flagged(self):
        schema = (
            'CREATE TABLE IF NOT EXISTS "users" (\n'
            '  "username" TEXT NOT NULL UNIQUE,\n'
            '  "email" TEXT NOT NULL UNIQUE,\n'
            '  "mobile" TEXT UNIQUE\n'
            ");\n"
        )
        diags = self._verify(schema)
        self.assertTrue(any("table-wide UNIQUE" in m
                            for m in diags.get("backend/src/schema.sql", [])))

    def test_non_unique_mobile_is_clean(self):
        schema = (
            'CREATE TABLE IF NOT EXISTS "users" (\n'
            '  "username" TEXT NOT NULL UNIQUE,\n'
            '  "mobile" TEXT\n'
            ");\n"
        )
        self.assertEqual({}, self._verify(schema))


class NestedLookupKeyTest(unittest.TestCase):
    def test_missing_entry_id_is_flagged(self):
        sources = {
            "backend/src/routes-orders.ts": (
                "const passengerRow = item.id\n"
                '  ? (db.prepare(`SELECT * FROM "passengers" WHERE "id" = ?`).get(item.id) as Row)\n'
                "  : undefined;\n"
            ),
            "frontend/src/api.ts": (
                "passengers: input.passengers.map((passenger) => ({\n"
                "  name: passenger.name,\n"
                "  passport_number: passenger.passport_number,\n"
                "})),\n"
            ),
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("never `id`" in m for m in diags.get("frontend/src/api.ts", [])))

    def test_entry_with_id_is_clean(self):
        sources = {
            "backend/src/routes-orders.ts": (
                'const row = (db.prepare(`SELECT * FROM "passengers" WHERE "id" = ?`).get(item.id));\n'
            ),
            "frontend/src/api.ts": (
                "passengers: input.passengers.map((passenger) => ({\n"
                "  id: passenger.id,\n"
                "  name: passenger.name,\n"
                "  passport_number: passenger.passport_number,\n"
                "})),\n"
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))

    def test_seed_module_lookup_is_not_a_request_entry(self):
        sources = {
            "backend/src/seed.ts": (
                "const userRow = db\n"
                '  .prepare(`SELECT "id" FROM "users" WHERE "email" = ?`)\n'
                "  .get(account.email) as { id: number } | undefined;\n"
            ),
            "frontend/src/api.ts": (
                "items: input.items.map((item) => ({\n"
                "  name: item.name,\n"
                "  passport_number: item.passport_number,\n"
                "})),\n"
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))


class SeedInventoryTextTest(unittest.TestCase):
    def _verify(self, seed: str):
        return verify_plan_contracts(Plan("demo", "", []), {"backend/src/seed.ts": seed})

    def test_display_text_inventory_is_flagged(self):
        diags = self._verify('{ inventory: "None left" }\n')
        self.assertTrue(any("display text" in m for m in diags.get("backend/src/seed.ts", [])))

    def test_raw_inventory_is_clean(self):
        self.assertEqual({}, self._verify('{ available: 0, standing: "Enough" }\n'))


class BooleanAvailabilityLabelTest(unittest.TestCase):
    PAGE = "frontend/src/pages/Booking.tsx"
    PARSER = (
        "function parseAvailability(\n"
        "  value: unknown,\n"
        "  fallbackLabel?: unknown,\n"
        "): { available: boolean; label: string } {\n"
        '  if (typeof value === "boolean") {\n'
        "    return { available: value, label: value ? \"Enough left\" : \"None left\" };\n"
        "  }\n"
        "  const labelText = asText(fallbackLabel).trim();\n"
        '  return { available: false, label: "None left" };\n'
        "}\n"
    )
    CALL = (
        "function row(fare: Fare) {\n"
        "  return parseAvailability(fare.available, fare.inventory_label).label;\n"
        "}\n"
    )

    def _verify(self, src: str):
        return verify_plan_contracts(Plan("demo", "", []), {self.PAGE: src})

    def test_boolean_branch_ignoring_the_numeric_label_is_flagged(self):
        diags = self._verify(self.PARSER + self.CALL)
        self.assertTrue(any("`1 left`" in m and "Enough left" in m
                            for m in diags.get(self.PAGE, [])))

    def test_boolean_branch_reading_the_numeric_label_is_clean(self):
        parser = self.PARSER.replace(
            'value ? "Enough left" : "None left"',
            'value ? asText(fallbackLabel) : "None left"',
        )
        self.assertEqual({}, self._verify(parser + self.CALL))


class OrderRowTableStatusTest(unittest.TestCase):
    PLAN = 'Tabs "Uncompleted orders" and "Upcoming trips". Unpaid orders stay Unpaid; paid orders show Paid.'

    def _verify(self, src: str):
        plan = Plan("demo", "", [Section("frontend/src/pages/Orders.tsx", [], self.PLAN, [])])
        return verify_plan_contracts(plan, {"frontend/src/pages/Orders.tsx": src})

    def test_action_table_without_status_is_flagged(self):
        src = (
            "<table><tbody>{orders.map((order) => (<tr><td>{order.train_no}</td>"
            "<td><button>Pay</button></td></tr>))}</tbody></table>\n"
        )
        diags = self._verify(src)
        self.assertTrue(any("never render the status word" in m
                            for m in diags.get("frontend/src/pages/Orders.tsx", [])))

    def test_helper_status_cell_is_clean(self):
        src = (
            "function statusWord(value: string) { return value === 'paid' ? 'Paid' : 'Unpaid'; }\n"
            "<table><tbody>{orders.map((order) => (<tr><td>{order.train_no}</td>"
            "<td>{statusWord(order.status)}</td><td><button>Pay</button></td></tr>))}</tbody></table>\n"
        )
        self.assertEqual({}, self._verify(src))


class LayoutFlashChannelTest(unittest.TestCase):
    def test_page_setting_the_layout_flash_text_is_flagged(self):
        sources = {
            "frontend/src/components.tsx": (
                '<nav aria-label="Global navigation">\n'
                '<div role="status" aria-label={flash}>{flash}</div>\n'
                'publishFlash("Logout successful.");\n'
                "</nav>\n"
            ),
            "frontend/src/pages/Login.tsx": 'setStatus("Logout successful.");\n',
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("own status channel" in m
                            for m in diags.get("frontend/src/pages/Login.tsx", [])))

    def test_page_with_distinct_message_is_clean(self):
        sources = {
            "frontend/src/components.tsx": (
                '<nav aria-label="Global navigation">\n'
                '<div role="status" aria-label={flash}>{flash}</div>\n'
                'publishFlash("Logout successful.");\n'
                "</nav>\n"
            ),
            "frontend/src/pages/Login.tsx": 'setStatus("Login successful");\n',
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))

    def test_a_backend_response_literal_is_not_the_layout_flash(self):
        sources = {
            "frontend/src/components.tsx": (
                '<div role="status" aria-label={message}>{message}</div>\n'
            ),
            "frontend/src/pages/Login.tsx": (
                "function submit() { setAlertMessage("
                '"Please enter your username/email/phone number and password."); }\n'
            ),
            "backend/src/routes-auth.ts": (
                'res.status(400).json({ error: "x", message: '
                '"Please enter your username/email/phone number and password." });\n'
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))

    def test_shared_store_setter_is_not_a_page_local_channel(self):
        sources = {
            "frontend/src/components.tsx": (
                '<nav aria-label="Global navigation">\n'
                '<div role="status" aria-label={flash}>{flash}</div>\n'
                'publishFlash("Logout successful.");\n'
                "</nav>\n"
            ),
            "frontend/src/store.tsx": 'setFlashState("Logout successful.");\n',
            "frontend/src/pages/Booking.tsx": (
                "const { setFlash } = useSession();\n"
                'setFlash("Order submitted successfully.");\n'
            ),
        }
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))

    def test_publisher_duplicating_the_destination_status_is_flagged(self):
        sources = {
            "frontend/src/components.tsx": (
                '<div role="status" aria-label={flash}>{flash}</div>\n'
            ),
            "frontend/src/pages/Booking.tsx": (
                "const { setFlash } = useSession();\n"
                'setFlash("Order submitted successfully.");\n'
            ),
            "frontend/src/pages/Payment.tsx": (
                '<p role="status" aria-label="Order submitted successfully.">'
                "Order submitted successfully.</p>\n"
            ),
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(
            any("two nodes" in m and "Payment.tsx" in m
                for m in diags.get("frontend/src/pages/Booking.tsx", [])),
            diags,
        )

    def test_store_flash_setter_with_suffix_is_seen_by_the_layout(self):
        sources = {
            "frontend/src/components.tsx": (
                '<div role="status" aria-label={flash}>{flash}</div>\n'
            ),
            "frontend/src/store.tsx": 'setFlashState("Logout successful.");\n',
            "frontend/src/pages/Home.tsx": (
                '<p role="status" aria-label="Logout successful.">Logout successful.</p>\n'
            ),
        }
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(
            any("flash text" in m for m in diags.get("frontend/src/pages/Home.tsx", [])),
            diags,
        )


class WrappedSelectLabelTest(unittest.TestCase):
    PAGE = "frontend/src/pages/Passengers.tsx"

    def test_select_inside_wrapping_label_is_flagged(self):
        sources = {self.PAGE: (
            '<label className="flex flex-col">'
            '<span>Nationality</span>'
            '<select value={form.nationality}>'
            '<option value="China">China</option>'
            "</select></label>\n"
        )}
        diags = verify_plan_contracts(Plan("demo", "", []), sources)
        self.assertTrue(any("getByLabel" in m for m in diags.get(self.PAGE, [])))

    def test_explicit_html_for_is_clean(self):
        sources = {self.PAGE: (
            '<label htmlFor="passenger-nationality">Nationality</label>'
            '<select id="passenger-nationality"><option>China</option></select>\n'
        )}
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))

    def test_wrapped_select_with_aria_label_is_clean(self):
        sources = {self.PAGE: (
            "<label><span>Nationality</span>"
            '<select aria-label="Nationality"><option>China</option></select></label>\n'
        )}
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))

    def test_wrapping_label_around_text_input_is_clean(self):
        sources = {self.PAGE: (
            '<label><span>Name</span><input type="text" value={form.name} /></label>\n'
        )}
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), sources))


class NumberedSqlPlaceholderTest(unittest.TestCase):
    FILE = "backend/src/auth.ts"

    def _verify(self, src: str):
        return verify_plan_contracts(Plan("demo", "", []), {self.FILE: src})

    def test_numbered_placeholder_is_flagged(self):
        src = (
            "const row = db\n"
            "  .prepare(\n"
            '    `SELECT "id" FROM "User" WHERE "username" = ?1 OR "email" = ?1`\n'
            "  )\n"
            "  .get(value);\n"
        )
        diags = self._verify(src)
        self.assertTrue(any("numbered SQL placeholder" in m
                            for m in diags.get(self.FILE, [])))

    def test_ternary_and_plain_placeholders_are_clean(self):
        src = (
            "const flag = count ? 1 : 0;\n"
            'db.prepare(`SELECT "id" FROM "User" WHERE "username" = ? OR "email" = ?`);\n'
        )
        self.assertEqual({}, self._verify(src))


class UnattachedMiddlewareDbTest(unittest.TestCase):
    AUTH = "backend/src/auth.ts"
    ROUTES = "backend/src/routes.ts"

    def _verify(self, sources):
        return verify_plan_contracts(Plan("demo", "", []), sources)

    def test_guard_reading_unattached_db_is_flagged(self):
        sources = {
            self.AUTH: (
                "export function requireAuth(req: Request, res: Response, next: NextFunction) {\n"
                "  const db = (res.locals?.db ?? (req as Request & { db?: Db }).db) as Db | undefined;\n"
                "  const user = db ? getCurrentUser(req, db) : null;\n"
                "  if (!user) { res.status(401).json({ error: 'Please log in to continue.' }); return; }\n"
                "  next();\n"
                "}\n"
            ),
        }
        diags = self._verify(sources)
        self.assertTrue(any("never attaches it" in m for m in diags.get(self.AUTH, [])))

    def test_registrar_attaching_locals_is_clean(self):
        sources = {
            self.AUTH: (
                "export function requireAuth(req: Request, res: Response, next: NextFunction) {\n"
                "  const db = res.locals?.db as Db | undefined;\n"
                "  if (!db) { res.status(401).json({ error: 'Please log in.' }); return; }\n"
                "  next();\n"
                "}\n"
            ),
            self.ROUTES: (
                "export function registerRoutes(app: Express, db: Db) {\n"
                "  app.use((_req, res, next) => { res.locals.db = db; next(); });\n"
                "}\n"
            ),
        }
        self.assertEqual({}, self._verify(sources))

    def test_factory_closing_over_db_is_clean(self):
        sources = {
            self.AUTH: (
                "export function requireAuth(db: Db) {\n"
                "  return (req: Request, res: Response, next: NextFunction) => {\n"
                "    const user = getCurrentUser(req, db);\n"
                "    if (!user) { res.status(401).json({ error: 'Please log in.' }); return; }\n"
                "    next();\n"
                "  };\n"
                "}\n"
            ),
        }
        self.assertEqual({}, self._verify(sources))


class UnattachedAuthTokenTest(unittest.TestCase):
    AUTH = "backend/src/auth.ts"
    ROUTES = "backend/src/routes-auth.ts"
    HTTP = "frontend/src/http.ts"
    API = "frontend/src/api.ts"

    def _verify(self, sources):
        return verify_plan_contracts(Plan("demo", "", []), sources)

    def _sources(self, helper: str, backend_extra: str = "") -> dict[str, str]:
        return {
            self.AUTH: (
                "export function tokenFromAuthorization(header: string | undefined) {\n"
                "  return header ?? null;\n"
                "}\n"
            ),
            self.ROUTES: (
                "export function registerAuthRoutes(app: Express, db: Db) {\n"
                "  app.get('/api/auth/me', (req, res) => {\n"
                "    const token = tokenFromAuthorization(req.headers.authorization);\n"
                "    const user = token ? getCurrentUser(db, token) : null;\n"
                "    if (!user) { res.status(401).json({ user: null }); return; }\n"
                "    res.status(200).json({ user });\n"
                "  });\n"
                + backend_extra
                + "}\n"
            ),
            self.HTTP: helper,
            self.API: (
                "export async function login(identity: string, password: string) {\n"
                "  const result = await post('/api/auth/login', { identity, password });\n"
                "  return { user: result.data.user, token: result.data.token };\n"
                "}\n"
            ),
        }

    def test_token_stored_but_never_sent_is_flagged(self):
        helper = (
            "export async function request(method: string, path: string) {\n"
            "  const response = await fetch(path, { method, credentials: 'same-origin' });\n"
            "  return response.json();\n"
            "}\n"
        )
        diags = self._verify(self._sources(helper))
        self.assertTrue(
            any("never travels with later requests" in m for m in diags.get(self.HTTP, []))
        )

    def test_helper_attaching_bearer_token_is_clean(self):
        helper = (
            "export async function request(method: string, path: string) {\n"
            "  const token = localStorage.getItem('token');\n"
            "  const headers: Record<string, string> = { Authorization: `Bearer ${token}` };\n"
            "  const response = await fetch(path, { method, headers });\n"
            "  return response.json();\n"
            "}\n"
        )
        self.assertEqual({}, self._verify(self._sources(helper)))

    def test_login_setting_cookie_is_clean(self):
        helper = (
            "export async function request(method: string, path: string) {\n"
            "  const response = await fetch(path, { method, credentials: 'same-origin' });\n"
            "  return response.json();\n"
            "}\n"
        )
        backend_extra = "  app.post('/api/auth/login', (req, res) => { res.cookie('session', token); });\n"
        self.assertEqual({}, self._verify(self._sources(helper, backend_extra)))


class NormalizerDroppedFieldTest(unittest.TestCase):
    API = "frontend/src/api.ts"
    PAGE = "frontend/src/pages/SearchResults.tsx"
    ROUTES = "backend/src/routes-search.ts"

    def _sources(self, type_body: str, page: str) -> dict[str, str]:
        return {
            self.ROUTES: (
                "function serializeTrain(row: TrainRow) {\n"
                "  return {\n"
                "    id: row.id,\n"
                "    train_no: row.train_no,\n"
                "    fares: faresForTrain(row.id),\n"
                "  };\n"
                "}\n"
            ),
            self.API: (
                "export type Train = {\n"
                f"{type_body}"
                "};\n"
                "function normalizeTrain(value: any): Train {\n"
                "  return { id: value.id, train_no: value.train_no };\n"
                "}\n"
            ),
            self.PAGE: page,
        }

    def test_field_the_dto_drops_is_flagged(self):
        sources = self._sources(
            "  id: number | string;\n  train_no: string;\n",
            "return <td>{train.fares.map((fare) => fare.label)}</td>;\n",
        )
        diags = self._verify(sources)
        self.assertTrue(
            any("rebuilds the row without `fares`" in m for m in diags.get(self.API, []))
        )

    def test_field_kept_in_the_dto_is_clean(self):
        sources = self._sources(
            "  id: number | string;\n  train_no: string;\n  fares: Fare[];\n",
            "return <td>{train.fares.map((fare) => fare.label)}</td>;\n",
        )
        self.assertEqual({}, self._verify(sources))

    def test_field_the_backend_does_not_send_is_clean(self):
        sources = self._sources(
            "  id: number | string;\n  train_no: string;\n",
            "return <td>{train.seats.map((seat) => seat.label)}</td>;\n",
        )
        self.assertEqual({}, self._verify(sources))

    def _verify(self, sources):
        return verify_plan_contracts(Plan("demo", "", []), sources)


class DisplayLabelLookupColumnTest(unittest.TestCase):
    SEED = "backend/src/seed.ts"
    ROUTE = "backend/src/routes-search.ts"

    def _sources(self, from_value: str) -> dict[str, str]:
        return {
            self.SEED: (
                f'const SHANGHAI = "{from_value}";\n'
                "const TRAINS = [{ fromCity: SHANGHAI }];\n"
                "for (const train of TRAINS) {\n"
                "  db.prepare('INSERT INTO \"trains\" (\"train_no\", \"from_city\") "
                "VALUES (?, ?)').run(train.number, train.fromCity);\n"
                "}\n"
            ),
            self.ROUTE: (
                "function canonicalCity(input: string): string | null {\n"
                "  return input.toLowerCase() === 'shanghai' ? 'Shanghai' : null;\n"
                "}\n"
                "app.get('/api/trains', (req, res) => {\n"
                "  const rows = db.prepare('SELECT * FROM trains WHERE "
                "lower(\"from_city\") = lower(?)').all(from);\n"
                "  res.json({ trains: rows });\n"
                "});\n"
            ),
        }

    def test_display_label_in_lookup_column_is_flagged(self):
        diags = verify_plan_contracts(
            Plan("demo", "", []), self._sources("Shanghai (上海)")
        )
        self.assertTrue(
            any("never matches" in m for m in diags.get(self.SEED, []))
        )

    def test_canonical_token_in_lookup_column_is_clean(self):
        diags = verify_plan_contracts(
            Plan("demo", "", []), self._sources("Shanghai")
        )
        self.assertEqual({}, diags)


class DeclaredNumericStatusTest(unittest.TestCase):
    PAGE = "frontend/src/pages/Results.tsx"

    def _verify(self, src: str) -> dict[str, list[str]]:
        return verify_plan_contracts(
            Plan("demo", "", [Section(self.PAGE, [], 'Required: status "3 results".', [])]),
            {self.PAGE: src},
        )

    def test_count_status_rendered_dynamically_is_clean(self):
        src = (
            "const rows = trains;\n"
            "return <p role=\"status\" aria-label={`${rows.length} results`}>"
            "{rows.length} results</p>;\n"
        )
        self.assertEqual({}, self._verify(src))

    def test_hardcoded_zero_only_count_still_flags(self):
        src = (
            "return <p role=\"status\" aria-label=\"0 results\">0 results</p>;\n"
        )
        diags = self._verify(src)
        self.assertTrue(any('declares status "3 results"' in m
                            for m in diags.get(self.PAGE, [])))


class FieldPickerCoverageTest(unittest.TestCase):
    PAGE = "frontend/src/pages/Home.tsx"

    def _issues(self, src: str):
        from appgen.harness import _field_picker_coverage_issues

        return _field_picker_coverage_issues({self.PAGE: src})

    def test_a_second_place_field_without_the_picker_is_flagged(self):
        src = (
            "export default function Home() {\n"
            "  const [from, setFrom] = useState(\"\");\n"
            "  const [to, setTo] = useState(\"\");\n"
            "  const [fromOpen, setFromOpen] = useState(false);\n"
            "  const stations = [{ name: \"Shanghai (上海)\" }, { name: \"Beijing (北京)\" }];\n"
            "  const suggestions = stations.filter((s) => s.name.includes(from));\n"
            "  return <form>\n"
            "    <input placeholder=\"From\" value={from} onChange={(e) => { setFrom(e.target.value); setFromOpen(true); }} />\n"
            "    {fromOpen ? (<ul>{suggestions.map((s) => (\n"
            "      <li key={s.name}><button type=\"button\">{s.name}</button></li>\n"
            "    ))}</ul>) : null}\n"
            "    <input placeholder=\"To\" value={to} onChange={(e) => setTo(e.target.value)} />\n"
            "  </form>;\n"
            "}\n"
        )
        diags = self._issues(src)
        self.assertTrue(
            any("`To`" in message and "choice list" in message for message in diags.get(self.PAGE, [])),
            diags,
        )

    def test_both_place_fields_with_pickers_are_clean(self):
        src = (
            "export default function Home() {\n"
            "  const [from, setFrom] = useState(\"\");\n"
            "  const [to, setTo] = useState(\"\");\n"
            "  const [fromOpen, setFromOpen] = useState(false);\n"
            "  const [toOpen, setToOpen] = useState(false);\n"
            "  const stations = [{ name: \"Shanghai (上海)\" }, { name: \"Beijing (北京)\" }];\n"
            "  return <form>\n"
            "    <input placeholder=\"From\" value={from} onChange={(e) => { setFrom(e.target.value); setFromOpen(true); }} />\n"
            "    {fromOpen ? (<ul>{stations.map((s) => (\n"
            "      <li key={s.name}><button type=\"button\">{s.name}</button></li>\n"
            "    ))}</ul>) : null}\n"
            "    <input placeholder=\"To\" value={to} onChange={(e) => { setTo(e.target.value); setToOpen(true); }} />\n"
            "    {toOpen ? (<ul>{stations.map((s) => (\n"
            "      <li key={s.name}><button type=\"button\">{s.name}</button></li>\n"
            "    ))}</ul>) : null}\n"
            "  </form>;\n"
            "}\n"
        )
        self.assertEqual(self._issues(src), {})

    def test_a_lone_calendar_popup_does_not_demand_choices_on_search(self):
        src = (
            "export default function Home() {\n"
            "  const [date, setDate] = useState(\"\");\n"
            "  const [dateOpen, setDateOpen] = useState(false);\n"
            "  return <form>\n"
            "    <input placeholder=\"Date\" value={date} onChange={(e) => { setDate(e.target.value); setDateOpen(true); }} />\n"
            "    {dateOpen ? (<ul>{[\"2026-07-21\", \"2026-07-22\"].map((day) => (\n"
            "      <li key={day}><button type=\"button\">{day}</button></li>\n"
            "    ))}</ul>) : null}\n"
            "    <input placeholder=\"Search\" />\n"
            "  </form>;\n"
            "}\n"
        )
        self.assertEqual(self._issues(src), {})


class ExclusiveCheckboxTest(unittest.TestCase):
    PAGE = "frontend/src/pages/Passengers.tsx"

    def _verify(self, src: str, plan_text: str = ""):
        return verify_plan_contracts(
            Plan("demo", plan_text, []), {self.PAGE: src}
        )

    def test_single_value_options_as_checkboxes_are_flagged(self):
        src = (
            '<input type="checkbox" aria-label="Male" checked={form.gender === "Male"} />\n'
            '<input type="checkbox" aria-label="Female" checked={form.gender === "Female"} />\n'
        )
        diags = self._verify(src)
        self.assertTrue(any("radio group" in m for m in diags.get(self.PAGE, [])))

    def test_gender_attribute_is_radios_even_if_plan_says_checkbox(self):
        src = (
            '<input type="checkbox" aria-label="Male" checked={form.gender === "Male"} />\n'
            '<input type="checkbox" aria-label="Female" checked={form.gender === "Female"} />\n'
        )
        diags = self._verify(src, 'checkbox "Male"; checkbox "Female".')
        self.assertTrue(any("radio group" in m for m in diags.get(self.PAGE, [])))

    def test_options_declared_as_checkboxes_by_the_plan_are_clean(self):
        src = (
            '<input type="checkbox" aria-label="G/C/D" checked={typeFilter === "gcd"} />\n'
            '<input type="checkbox" aria-label="Other" checked={typeFilter === "other"} />\n'
        )
        self.assertEqual(
            {}, self._verify(src, 'Filter: checkbox "G/C/D"; checkbox "Other".')
        )

    def test_single_value_options_as_radios_are_clean(self):
        src = (
            '<input type="radio" name="gender" checked={form.gender === "Male"} />\n'
            '<input type="radio" name="gender" checked={form.gender === "Female"} />\n'
        )
        self.assertEqual({}, self._verify(src))

    def test_independent_filter_checkboxes_are_clean(self):
        src = (
            '<input type="checkbox" checked={filters.gcd} />\n'
            '<input type="checkbox" checked={filters.other} />\n'
        )
        self.assertEqual({}, self._verify(src))

    def test_plan_checkbox_rendered_as_a_radio_is_flagged(self):
        src = (
            '<label htmlFor="gcd"><input id="gcd" type="radio" name="type" value="gcd" />'
            "G/C/D</label>\n"
        )
        diags = self._verify(src, 'Filter: checkbox "G/C/D".')
        self.assertTrue(
            any("checkbox-role lookup" in m for m in diags.get(self.PAGE, [])), diags
        )

    def test_plan_checkbox_rendered_as_a_checkbox_is_clean(self):
        src = (
            '<label htmlFor="gcd"><input id="gcd" type="checkbox" checked={filters.gcd} />'
            "G/C/D</label>\n"
        )
        self.assertEqual({}, self._verify(src, 'Filter: checkbox "G/C/D".'))

    def test_plan_declaring_the_same_name_as_a_radio_is_clean(self):
        src = (
            '<label htmlFor="one-way"><input id="one-way" type="radio" name="trip" />'
            "One way</label>\n"
        )
        plan_text = '"One way"(role=radio) is initially selected. checkbox "One way".'
        self.assertEqual({}, self._verify(src, plan_text))


class SharedAllocationTest(unittest.TestCase):
    ROUTE = "backend/src/routes-orders.ts"

    def _verify(self, src: str, plan_text: str):
        return verify_plan_contracts(
            Plan("demo", plan_text, []), {self.ROUTE: src}
        )

    def test_shared_row_decrement_with_per_account_allocation_is_flagged(self):
        src = (
            "db.prepare(`UPDATE \"fares\" SET \"seats_left\" = ? WHERE \"id\" = ?`)"
            ".run(next, fare.id);\n"
        )
        diags = self._verify(
            src, "One independent business seat per scenario account."
        )
        self.assertTrue(
            any("independent seat" in m for m in diags.get(self.ROUTE, []))
        )

    def test_no_per_account_allocation_is_clean(self):
        src = (
            "db.prepare(`UPDATE \"fares\" SET \"seats_left\" = ? WHERE \"id\" = ?`)"
            ".run(next, fare.id);\n"
        )
        self.assertEqual({}, self._verify(src, "Seats are limited."))


class ProviderLandmarkWrapperTest(unittest.TestCase):
    PATH = "frontend/src/store.tsx"

    def _issues(self, src: str):
        from appgen.harness import _provider_landmark_wrapper_issues

        return _provider_landmark_wrapper_issues({self.PATH: src})

    def test_children_wrapped_in_a_labeled_region_by_a_provider_are_flagged(self):
        src = (
            "export function AppProvider({ children }: { children: ReactNode }) {\n"
            "  return (\n"
            "    <SessionContext.Provider value={value}>\n"
            '      <section aria-label="Ticket search">{children}</section>\n'
            "    </SessionContext.Provider>\n"
            "  );\n"
            "}\n"
        )
        diags = self._issues(src)
        self.assertTrue(
            any("Ticket search" in m and "Providers render context only" in m
                for m in diags.get(self.PATH, [])),
            diags,
        )

    def test_provider_that_only_nests_context_is_clean(self):
        src = (
            "export function AppProvider({ children }: { children: ReactNode }) {\n"
            "  return (\n"
            "    <SessionContext.Provider value={value}>{children}</SessionContext.Provider>\n"
            "  );\n"
            "}\n"
        )
        self.assertEqual(self._issues(src), {})


class UnscopedDuplicateLookupTest(unittest.TestCase):
    SCHEMA = "backend/src/schema.sql"
    ROUTE = "backend/src/routes-passengers.ts"
    SCHEMA_SQL = (
        'CREATE TABLE IF NOT EXISTS "Passenger" (\n'
        '  "id" INTEGER PRIMARY KEY,\n'
        '  "user_id" INTEGER NOT NULL,\n'
        '  "passport_number" TEXT NOT NULL,\n'
        '  UNIQUE ("user_id", "passport_number")\n'
        ");\n"
    )

    def _issues(self, route: str, schema: str | None = None):
        from appgen.harness import _unscoped_duplicate_lookup_issues

        sources = {self.ROUTE: route, self.SCHEMA: schema or self.SCHEMA_SQL}
        return _unscoped_duplicate_lookup_issues(sources)

    def test_duplicate_probe_without_the_owner_is_flagged(self):
        route = (
            "db.prepare(`SELECT 1 FROM \"Passenger\" WHERE lower(\"passport_number\") "
            "= lower(?) LIMIT 1`).get(passportNumber);\n"
        )
        diags = self._issues(route)
        self.assertTrue(any("unique per account" in m for m in diags.get(self.ROUTE, [])))

    def test_duplicate_probe_scoped_to_the_owner_is_clean(self):
        route = (
            "db.prepare(`SELECT 1 FROM \"Passenger\" WHERE \"user_id\" = ? AND "
            "lower(\"passport_number\") = lower(?) LIMIT 1`).get(user.id, passportNumber);\n"
        )
        self.assertEqual(self._issues(route), {})

    def test_a_secret_lookup_by_value_is_not_a_duplicate_probe(self):
        schema = (
            'CREATE TABLE IF NOT EXISTS "Session" (\n'
            '  "owner_id" INTEGER NOT NULL,\n'
            '  "token" TEXT NOT NULL,\n'
            '  UNIQUE ("owner_id", "token")\n'
            ");\n"
        )
        route = 'db.prepare(`SELECT "id" FROM "Session" WHERE "token" = ?`).get(token);\n'
        self.assertEqual(self._issues(route, schema), {})


class FormattedMoneySeedTest(unittest.TestCase):
    SEED = "backend/src/seed.ts"

    def _verify(self, src: str):
        return verify_plan_contracts(Plan("demo", "", []), {self.SEED: src})

    def test_currency_formatted_price_literal_is_flagged(self):
        src = 'const FARE = { business_price: "￥1870.0", business_left: "1" };\n'
        diags = self._verify(src)
        self.assertTrue(any("numeric field" in m for m in diags.get(self.SEED, [])))

    def test_numeric_price_and_percent_discount_are_clean(self):
        src = (
            'const FARE = { business_price: 1870, business_discount: "32% off", '
            'second_price: "576" };\n'
        )
        self.assertEqual({}, self._verify(src))

    def test_unrelated_label_is_clean(self):
        src = 'const copy = { priceNote: "CNY prices include tax" };\n'
        self.assertEqual({}, self._verify(src))


class DiscountMultiplierTest(unittest.TestCase):
    ROUTE = "backend/src/routes-booking.ts"

    def _verify(self, src: str):
        return verify_plan_contracts(Plan("demo", "", []), {self.ROUTE: src})

    def test_price_times_one_minus_discount_is_flagged(self):
        src = (
            "function computeTotal(price: number, discount: number): number {\n"
            "  return Math.round(price * (1 - discount) * 100) / 100;\n"
            "}\n"
        )
        diags = self._verify(src)
        self.assertTrue(any("price * (1 - discount)" in m
                            for m in diags.get(self.ROUTE, [])))

    def test_price_times_quantity_is_clean(self):
        src = "const total = Math.round(price * quantity * 100) / 100;\n"
        self.assertEqual({}, self._verify(src))


class UnrenderedProviderStatusTest(unittest.TestCase):
    STORE = "frontend/src/store.tsx"

    def _verify(self, sources):
        return verify_plan_contracts(Plan("demo", "", []), sources)

    def test_status_set_in_provider_without_reader_is_flagged(self):
        sources = {
            self.STORE: (
                "function SessionProvider({ children }: { children: ReactNode }) {\n"
                "  const [status, setStatus] = useState<string | null>(null);\n"
                "  setStatus('Login successful');\n"
                "  const value = { status, setStatus };\n"
                "  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;\n"
                "}\n"
                "function BookingProvider({ children }: { children: ReactNode }) {\n"
                "  const [status, setStatus] = useState<string | null>(null);\n"
                "  setStatus('Order submitted successfully.');\n"
                "  const value = { status, setStatus };\n"
                "  return <BookingContext.Provider value={value}>{children}</BookingContext.Provider>;\n"
                "}\n"
                "export function useSession() { return useContext(SessionContext); }\n"
                "export function useBooking() { return useContext(BookingContext); }\n"
            ),
            "frontend/src/components.tsx": (
                "const { user, status, logout } = useSession();\n"
                "return <p role=\"status\">{status}</p>;\n"
            ),
            "frontend/src/pages/Booking.tsx": (
                "const booking = useBooking();\n"
                "return <button onClick={booking.confirmOrder}>Confirm</button>;\n"
            ),
        }
        diags = self._verify(sources)
        messages = diags.get(self.STORE, [])
        self.assertTrue(any("Order submitted successfully." in m for m in messages))
        self.assertFalse(any("Login successful" in m for m in messages))

    def test_status_read_in_destination_page_is_clean(self):
        sources = {
            self.STORE: (
                "function BookingProvider({ children }: { children: ReactNode }) {\n"
                "  const [status, setStatus] = useState<string | null>(null);\n"
                "  setStatus('Order submitted successfully.');\n"
                "  const value = { status, setStatus };\n"
                "  return <BookingContext.Provider value={value}>{children}</BookingContext.Provider>;\n"
                "}\n"
                "export function useBooking() { return useContext(BookingContext); }\n"
            ),
            "frontend/src/pages/Payment.tsx": (
                "const { status } = useBooking();\n"
                "return <p role=\"status\">{status}</p>;\n"
            ),
        }
        self.assertEqual({}, self._verify(sources))

    def test_nested_flash_exposed_through_a_session_hook_is_clean(self):
        sources = {
            self.STORE: (
                "export function AppProvider({ children }: { children: ReactNode }) {\n"
                "  const [flash, setFlash] = useState<string | null>(null);\n"
                "  setFlash('Logout successful.');\n"
                "  const value = { session: { flash, clearFlash } };\n"
                "  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;\n"
                "}\n"
                "export function useAppContext() { return useContext(AppContext); }\n"
                "export function useSession() { return useAppContext().session; }\n"
            ),
            "frontend/src/components.tsx": (
                "const { user, flash } = useSession();\n"
                "return <p role=\"status\">{flash}</p>;\n"
            ),
        }
        self.assertEqual({}, self._verify(sources))

    def test_nested_flash_no_one_reads_is_flagged(self):
        sources = {
            self.STORE: (
                "export function AppProvider({ children }: { children: ReactNode }) {\n"
                "  const [flash, setFlash] = useState<string | null>(null);\n"
                "  setFlash('Logout successful.');\n"
                "  const value = { session: { flash, clearFlash } };\n"
                "  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;\n"
                "}\n"
                "export function useAppContext() { return useContext(AppContext); }\n"
                "export function useSession() { return useAppContext().session; }\n"
            ),
            "frontend/src/pages/Home.tsx": (
                "const { user } = useSession();\n"
                "return <p>{user?.username}</p>;\n"
            ),
        }
        diags = self._verify(sources)
        self.assertTrue(any("Logout successful." in m and "`flash`" in m
                            for m in diags.get(self.STORE, [])))


    def test_status_through_a_memoized_value_without_reader_is_flagged(self):
        sources = {
            self.STORE: (
                "export function AppProvider({ children }: { children: ReactNode }) {\n"
                "  const [authMessage, setAuthMessage] = useState<string | null>(null);\n"
                "  setAuthMessage('Logout successful.');\n"
                "  const value = useMemo<AppContextValue>(\n"
                "    () => ({ user, authMessage }),\n"
                "    [user, authMessage]\n"
                "  );\n"
                "  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;\n"
                "}\n"
                "export function useApp() { return useContext(AppContext); }\n"
            ),
            "frontend/src/components.tsx": (
                "const { user } = useApp();\n"
                "return <span>{user?.username}</span>;\n"
            ),
        }
        diags = self._verify(sources)
        self.assertTrue(any("Logout successful." in m and "`authMessage`" in m
                            for m in diags.get(self.STORE, [])))

    def test_status_through_a_memoized_value_with_reader_is_clean(self):
        sources = {
            self.STORE: (
                "export function AppProvider({ children }: { children: ReactNode }) {\n"
                "  const [authMessage, setAuthMessage] = useState<string | null>(null);\n"
                "  setAuthMessage('Logout successful.');\n"
                "  const value = useMemo<AppContextValue>(\n"
                "    () => ({ user, authMessage }),\n"
                "    [user, authMessage]\n"
                "  );\n"
                "  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;\n"
                "}\n"
                "export function useApp() { return useContext(AppContext); }\n"
            ),
            "frontend/src/components.tsx": (
                "const { user, authMessage } = useApp();\n"
                "return <p role=\"status\">{authMessage}</p>;\n"
            ),
        }
        self.assertEqual({}, self._verify(sources))


class LabelTokenLookupTest(unittest.TestCase):
    SEED = "backend/src/seed.ts"
    ROUTES = "backend/src/routes-orders.ts"

    def test_label_seed_against_token_normalizer_is_flagged(self):
        from appgen.harness import _label_token_lookup_issues

        sources = {
            self.SEED: (
                'const BUSINESS = "Business-class seat";\n'
                "const FARES = [{ class_name: BUSINESS, price: \"1870.0\" }];\n"
            ),
            self.ROUTES: (
                "const normalizeTicketClass = (value: string): string => {\n"
                "  const normalized = value.trim().toLowerCase();\n"
                "  if (normalized.startsWith(\"business\")) return \"business\";\n"
                "  return normalized;\n"
                "};\n"
                "const sql = `SELECT * FROM fares WHERE class_name = ?`;\n"
            ),
        }
        diags = _label_token_lookup_issues(sources)
        self.assertTrue(any("`business`" in m for m in diags.get(self.SEED, [])))

    def test_token_seed_is_clean(self):
        from appgen.harness import _label_token_lookup_issues

        sources = {
            self.SEED: 'const FARES = [{ class_name: "business", price: "1870.0" }];\n',
            self.ROUTES: (
                "const normalizeTicketClass = (value: string): string => {\n"
                "  if (value.startsWith(\"business\")) return \"business\";\n"
                "  return value;\n"
                "};\n"
                "const sql = `SELECT * FROM fares WHERE class_name = ?`;\n"
            ),
        }
        self.assertEqual({}, _label_token_lookup_issues(sources))

    def test_label_seed_without_normalizer_is_clean(self):
        from appgen.harness import _label_token_lookup_issues

        sources = {
            self.SEED: (
                'const BUSINESS = "Business-class seat";\n'
                "const FARES = [{ class_name: BUSINESS }];\n"
            ),
        }
        self.assertEqual({}, _label_token_lookup_issues(sources))


class PreseededUiValueTest(unittest.TestCase):
    SEED = "backend/src/seed.ts"

    def _plan(self, text: str):
        from appgen.planner import Plan

        return Plan("demo", text, [])

    def test_seeded_ui_created_passenger_is_flagged(self):
        from appgen.harness import _preseeded_ui_value_issues

        plan = self._plan(
            '"Passenger Example" is created through My Passengers before entering booking, '
            'not preseeded.'
        )
        sources = {
            self.SEED: (
                "const insertPassenger = db.prepare(\n"
                '  `INSERT INTO "passengers" ("user_id", "name") VALUES (?, ?)`\n'
                ");\n"
                'insertPassenger.run(userId, "Passenger Example");\n'
            ),
        }
        diags = _preseeded_ui_value_issues(plan, sources)
        self.assertTrue(any("Passenger Example" in m for m in diags.get(self.SEED, [])))

    def test_unrelated_seeded_passenger_is_clean(self):
        from appgen.harness import _preseeded_ui_value_issues

        plan = self._plan(
            '"Passenger Example" is created through My Passengers before entering booking, '
            'not preseeded.'
        )
        sources = {
            self.SEED: (
                "const insertPassenger = db.prepare(\n"
                '  `INSERT INTO "passengers" ("user_id", "name") VALUES (?, ?)`\n'
                ");\n"
                'insertPassenger.run(userId, "Account Holder");\n'
            ),
        }
        self.assertEqual({}, _preseeded_ui_value_issues(plan, sources))


class UnroutedLinkTest(unittest.TestCase):
    APP = "frontend/src/App.tsx"
    CHROME = "frontend/src/components.tsx"

    def _sources(self, target: str):
        return {
            self.APP: (
                "export function App() {\n"
                "  if (matchRoute(\"/results\", path)) return <Results />;\n"
                "  if (matchRoute(\"/login\", path)) return <Login />;\n"
                "  return <NotFound />;\n"
                "}\n"
            ),
            self.CHROME: (
                "<nav aria-label=\"Global navigation\">\n"
                f'  <Link to="{target}">Tickets</Link>\n'
                "</nav>\n"
            ),
        }

    def test_link_to_unrouted_path_is_flagged(self):
        from appgen.harness import _unrouted_navigation_issues

        diags = _unrouted_navigation_issues(
            self._sources("/search?from=Beijing&to=Shanghai")
        )
        self.assertTrue(any("/search" in m for m in diags.get(self.CHROME, [])))

    def test_link_to_declared_route_is_clean(self):
        from appgen.harness import _unrouted_navigation_issues

        self.assertEqual(
            {}, _unrouted_navigation_issues(self._sources("/results?from=Beijing"))
        )


class DeclaredLinkTargetTest(unittest.TestCase):
    def test_declared_link_target_mismatch_is_flagged(self):
        from appgen.harness import _declared_link_target_issues
        from appgen.planner import Plan, Section

        plan = Plan("demo", "", [
            Section("frontend/src/pages/Product.tsx", [],
                    '<Link to="/cart">Proceed to checkout</Link>')
        ])
        sources = {
            "frontend/src/pages/Product.tsx": (
                '<Link href={`/product/${slug}`}>Proceed to checkout</Link>'
            )
        }
        diags = _declared_link_target_issues(plan, sources)
        self.assertTrue(any("/cart" in m for m in diags.get("frontend/src/pages/Product.tsx", [])))

    def test_declared_link_target_more_specific_route_is_clean(self):
        from appgen.harness import _declared_link_target_issues
        from appgen.planner import Plan, Section

        plan = Plan("demo", "", [
            Section("frontend/src/pages/Cart.tsx", [],
                    '<Link to="/checkout">Proceed to checkout</Link>')
        ])
        sources = {
            "frontend/src/pages/Cart.tsx": (
                '<Link href="/checkout/personal-information">Proceed to checkout</Link>'
            )
        }
        self.assertEqual({}, _declared_link_target_issues(plan, sources))

    def test_declared_link_target_match_is_clean(self):
        from appgen.harness import _declared_link_target_issues
        from appgen.planner import Plan, Section

        plan = Plan("demo", "", [
            Section("frontend/src/pages/Cart.tsx", [],
                    '<Link to="/cart">Proceed to checkout</Link>')
        ])
        sources = {
            "frontend/src/pages/Cart.tsx": '<Link href="/cart">Proceed to checkout</Link>'
        }
        self.assertEqual({}, _declared_link_target_issues(plan, sources))


class SeedAccountIdentityTest(unittest.TestCase):
    SEED = "backend/src/seed.ts"

    def test_shortened_username_is_flagged(self):
        from appgen.harness import _seed_account_identity_issues

        sources = {
            self.SEED: (
                "const ACCOUNTS = [\n"
                "  {\n"
                '    username: "personal_center_user",\n'
                '    email: "personal_center_user__e029177424@example.com",\n'
                '    mobile: "13800000020",\n'
                "  },\n"
                "];\n"
            ),
        }
        diags = _seed_account_identity_issues(sources)
        self.assertTrue(any("e029177424" in m for m in diags.get(self.SEED, [])))

    def test_full_identity_username_is_clean(self):
        from appgen.harness import _seed_account_identity_issues

        sources = {
            self.SEED: (
                "const ACCOUNTS = [\n"
                "  {\n"
                '    username: "personal_center_user__e029177424",\n'
                '    email: "personal_center_user__e029177424@example.com",\n'
                "  },\n"
                "];\n"
            ),
        }
        self.assertEqual({}, _seed_account_identity_issues(sources))


class SeedServiceDateTest(unittest.TestCase):
    SEED = "backend/src/seed.ts"
    BODY = (
        "- `Shanghai`–`Beijing` on `2026-07-21` includes `G1001`, `G1002`, `K1003`; "
        "`Shanghai`–`Beijing` on `2026-07-22` includes `G1001`, `G1002`, `K1003`, `G2002`."
    )

    def _plan(self, body: str | None = None):
        from appgen.planner import Plan, Section

        return Plan("demo", "", [Section("backend/src/seed.ts", [], body or self.BODY)])

    def test_service_listed_for_a_date_but_seeded_for_another_is_flagged(self):
        from appgen.harness import _seed_service_date_issues

        sources = {
            self.SEED: (
                "const TRAINS = [\n"
                '  { trainNo: "G1001", date: "2026-07-21" },\n'
                '  { trainNo: "G1002", date: "2026-07-21" },\n'
                '  { trainNo: "K1003", date: "2026-07-21" },\n'
                '  { trainNo: "G2002", date: "2026-07-22" },\n'
                "];\n"
            ),
        }
        diags = _seed_service_date_issues(self._plan(), sources)
        messages = diags.get(self.SEED, [])
        self.assertTrue(any("the plan states 2026-07-22 includes" in m and "`G1001`" in m
                            for m in messages))
        self.assertFalse(any("the plan states 2026-07-21 includes" in m for m in messages))

    def test_every_listed_service_seeded_for_each_date_is_clean(self):
        from appgen.harness import _seed_service_date_issues

        body = (
            "- `Shanghai`–`Beijing` on `2026-07-22` includes `G1001`, `G2002`."
        )
        sources = {
            self.SEED: (
                "const TRAINS = [\n"
                '  { trainNo: "G1001", date: "2026-07-22" },\n'
                '  { trainNo: "G2002", date: "2026-07-22" },\n'
                "];\n"
            ),
        }
        self.assertEqual({}, _seed_service_date_issues(self._plan(body), sources))


class RouteSummaryLabelTest(unittest.TestCase):
    RESULTS = "frontend/src/pages/Results.tsx"

    def _plan(self, text: str):
        from appgen.planner import Plan

        return Plan("demo", text, [])

    def test_canonical_summary_is_flagged(self):
        from appgen.harness import _route_summary_label_issues

        plan = self._plan(
            "The results preserve the route summary Shanghai (上海) - Beijing (北京)."
        )
        sources = {
            self.RESULTS: (
                "const { from, to } = parseSearch(location.search);\n"
                "return <h1>{from} - {to}</h1>;\n"
            ),
        }
        diags = _route_summary_label_issues(plan, sources)
        self.assertTrue(any("Shanghai (上海) - Beijing (北京)" in m
                            for m in diags.get(self.RESULTS, [])))

    def test_mapped_summary_is_clean(self):
        from appgen.harness import _route_summary_label_issues

        plan = self._plan(
            "The results preserve the route summary Shanghai (上海) - Beijing (北京)."
        )
        sources = {
            self.RESULTS: (
                "const { from, to } = parseSearch(location.search);\n"
                "return <h1>{cityLabel(from)} - {cityLabel(to)}</h1>;\n"
            ),
        }
        self.assertEqual({}, _route_summary_label_issues(plan, sources))

    def test_helper_mapped_summary_variables_are_clean(self):
        from appgen.harness import _route_summary_label_issues

        plan = self._plan(
            "The results preserve the route summary Shanghai (上海) - Beijing (北京)."
        )
        sources = {
            self.RESULTS: (
                "function stationLabel(value: string, stations: Station[]): string {\n"
                "  const found = stations.find((station) => station.local_name === value);\n"
                "  return found ? `${found.name} (${found.local_name})` : value;\n"
                "}\n"
                "const fromLabel = stationLabel(criteria.from, stations);\n"
                "const toLabel = stationLabel(criteria.to, stations);\n"
                "return <h1>{`${fromLabel} - ${toLabel}`}</h1>;\n"
            ),
        }
        self.assertEqual({}, _route_summary_label_issues(plan, sources))

    def test_summary_not_declared_is_clean(self):
        from appgen.harness import _route_summary_label_issues

        plan = self._plan("The results page lists the trains.")
        sources = {
            self.RESULTS: (
                "const { from, to } = parseSearch(location.search);\n"
                "return <h1>{from} - {to}</h1>;\n"
            ),
        }
        self.assertEqual({}, _route_summary_label_issues(plan, sources))

    def test_time_range_is_not_a_route_summary(self):
        from appgen.harness import _route_summary_label_issues

        plan = self._plan(
            "The results preserve the route summary Shanghai (上海) - Beijing (北京)."
        )
        sources = {
            "frontend/src/pages/Booking.tsx": (
                "return <p>{train.departure_time} - {train.arrival_time}</p>;\n"
            ),
        }
        self.assertEqual({}, _route_summary_label_issues(plan, sources))

    def test_compact_route_key_declared_by_the_plan_is_clean(self):
        from appgen.harness import _route_summary_label_issues

        plan = self._plan(
            '"Shanghai-Beijing" is the published route; the summary is '
            "Shanghai (上海) - Beijing (北京)."
        )
        sources = {
            "frontend/src/pages/Results.tsx": (
                "const { from, to } = shortCities(train);\n"
                "return <p>{from}-{to}</p>;\n"
            ),
        }
        self.assertEqual({}, _route_summary_label_issues(plan, sources))


class MissingApiPrefixTest(unittest.TestCase):
    API = "frontend/src/api.ts"

    def _verify(self, sources):
        return verify_plan_contracts(Plan("demo", "", []), sources)

    def test_unprefixed_request_path_is_flagged(self):
        sources = {
            self.API: (
                "export async function searchTrains(query: string) {\n"
                "  return request<any>(`/trains?${query}`);\n"
                "}\n"
            ),
        }
        diags = self._verify(sources)
        self.assertTrue(any("without the `/api` prefix" in m
                            for m in diags.get(self.API, [])))

    def test_prefixed_request_path_is_clean(self):
        sources = {
            self.API: (
                "export async function searchTrains(query: string) {\n"
                "  return request<any>(`/api/trains?${query}`);\n"
                "}\n"
                "export async function health() { return fetch('/api/health'); }\n"
            ),
        }
        self.assertEqual({}, self._verify(sources))

    def test_external_url_and_root_are_clean(self):
        sources = {
            self.API: (
                "export async function ping() { return fetch('https://example.com/status'); }\n"
                "export async function home() { return fetch('/'); }\n"
            ),
        }
        self.assertEqual({}, self._verify(sources))


class AllOptionFilterTest(unittest.TestCase):
    PAGE = "frontend/src/pages/Results.tsx"

    BROKEN = (
        "export default function Results() {\n"
        "  const [types, setTypes] = useState<Record<string, boolean>>({ All: true, 'G/C/D': false, Other: false });\n"
        "  const restrict = !types.All && (types['G/C/D'] || types.Other);\n"
        "  const rows = restrict ? results.filter((row) => match(row)) : results;\n"
        "  function toggle(option: string) {\n"
        "    setTypes((previous) => ({ ...previous, [option]: !previous[option] }));\n"
        "  }\n"
        "  return <div>{OPTIONS.map((option) => (\n"
        "    <label key={option}><input type=\"checkbox\" checked={types[option]} onChange={() => toggle(option)} />{option}</label>\n"
        "  ))}</div>;\n"
        "}\n"
    )

    def test_all_left_checked_by_a_specific_option_is_flagged(self):
        diags = verify_plan_contracts(Plan("demo", "", []), {self.PAGE: self.BROKEN})
        self.assertTrue(
            any("stays true" in m or "`All` true" in m
                for m in diags.get(self.PAGE, [])),
            diags,
        )

    def test_exclusive_toggle_is_clean(self):
        exclusive = self.BROKEN.replace(
            "setTypes((previous) => ({ ...previous, [option]: !previous[option] }));",
            "setTypes((previous) => option === 'All'\n"
            "      ? { All: true, 'G/C/D': false, Other: false }\n"
            "      : { All: false, 'G/C/D': option === 'G/C/D', Other: option === 'Other' });",
        )
        self.assertEqual({}, verify_plan_contracts(Plan("demo", "", []), {self.PAGE: exclusive}))


if __name__ == "__main__":
    unittest.main()
