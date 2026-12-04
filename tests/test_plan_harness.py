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


if __name__ == "__main__":
    unittest.main()
