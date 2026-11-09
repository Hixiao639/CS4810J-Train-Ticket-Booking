"""Regression checks for scoped file edits, repair feedback and fixed registrations."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from infrastructure.shared.agent.files import FileWorkspace, source_paths, editable_sources
from infrastructure.shared.agent.loop import run_file_agent
from infrastructure.shared.project.entrypoints import remember_path, selected_path
from infrastructure.shared.project.initialize import initialize_project
from infrastructure.stages.backend.runtime import prepare_runtime, sync_implementations
from infrastructure.stages.frontend.ui.runtime import prepare_frontend, sync_pages
from infrastructure.stages.frontend.triggers.runtime import sync_triggers
from infrastructure.utils.files import read_source, save_text


class FileAgentTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_repeated_write_rejection_stops_without_waiting_for_a_browser_report(self):
        """A path outside the writable set repeats verbatim; it must not consume every round."""
        from infrastructure.shared.agent.loop import AgentExhausted, REPEAT_LIMIT
        workspace=Mock(); workspace.new_file=None; workspace.task_state.return_value={}; workspace.state.return_value={}
        workspace.apply.side_effect=ValueError("File is not writable: frontend/src/books.tsx")
        model=Mock(); model.generate_json.return_value={"edits":[]}
        gate=Mock()
        with self.assertRaises(AgentExhausted) as raised:
            run_file_agent(model,"",{},workspace,gate,10,Mock(),"not-writable")
        self.assertEqual(raised.exception.turns,REPEAT_LIMIT)
        self.assertTrue(raised.exception.stalled)
        gate.assert_not_called()

    def test_a_different_write_rejection_is_allowed_to_continue(self):
        """A new rejected path is new information, so the task keeps its remaining rounds."""
        from infrastructure.shared.agent.loop import REPEAT_LIMIT
        workspace=Mock(); workspace.new_file=None; workspace.task_state.return_value={}; workspace.state.return_value={}
        workspace.apply.side_effect=[ValueError("File is not writable: frontend/src/a.tsx"),
            *[ValueError(f"File is not writable: frontend/src/{name}.tsx") for name in ("b", "c")],
            None]
        model=Mock(); model.generate_json.return_value={"edits":[]}
        gate=Mock(return_value={"green": True})
        result=run_file_agent(model,"",{},workspace,gate,REPEAT_LIMIT+1,Mock(),"varying")
        self.assertEqual(result["turns"],REPEAT_LIMIT+1)

    def test_identical_structured_failures_stop_after_two_calls(self):
        from infrastructure.shared.agent.loop import AgentExhausted
        from infrastructure.stages.frontend.ui.testing import UICheckFailure
        workspace=Mock(); workspace.new_file=None; workspace.task_state.return_value={}; workspace.state.return_value={}
        model=Mock(); model.generate_json.return_value={"edits":[]}
        gate=Mock(side_effect=UICheckFailure({"failures":["Error: visible\nLocator: item\nExpected: 8\nReceived: 1\nCall log: retry detail"]}))
        with self.assertRaises(AgentExhausted) as raised:
            run_file_agent(model,"",{},workspace,gate,10,Mock(),"repeat")
        from infrastructure.shared.agent.loop import REPEAT_LIMIT
        self.assertEqual(raised.exception.turns,REPEAT_LIMIT)
        self.assertEqual(model.generate_json.call_count,REPEAT_LIMIT)
        self.assertTrue(raised.exception.stalled)

    def test_one_unproductive_repair_attempt_does_not_end_the_task(self):
        """The diagnosis arrives on round one; round two must be allowed to act on it."""
        from infrastructure.shared.agent.loop import AgentExhausted
        from infrastructure.stages.frontend.ui.testing import UICheckFailure
        workspace=Mock(); workspace.new_file=None; workspace.task_state.return_value={}; workspace.state.return_value={}
        model=Mock(); model.generate_json.return_value={"edits":[]}
        same=UICheckFailure({"failures":["Expected: 8\nReceived: 1"]})
        gate=Mock(side_effect=[same,same,{"ok":True}])
        result=run_file_agent(model,"",{},workspace,gate,10,Mock(),"correction")
        self.assertEqual(result["turns"],3)
        self.assertEqual(gate.call_count,3)

    def test_budget_exhaustion_without_a_repeated_signature_is_not_reported_as_stalled(self):
        """A converging repair that runs out of rounds is distinguishable from a stall."""
        from infrastructure.shared.agent.loop import AgentExhausted
        from infrastructure.stages.frontend.ui.testing import UICheckFailure
        workspace=Mock(); workspace.new_file=None; workspace.task_state.return_value={}; workspace.state.return_value={}
        model=Mock(); model.generate_json.return_value={"edits":[]}
        gate=Mock(side_effect=[UICheckFailure({"failures":[f"Expected: 8\nReceived: {value}"]})
            for value in range(4)])
        with self.assertRaises(AgentExhausted) as raised:
            run_file_agent(model,"",{},workspace,gate,3,Mock(),"converging")
        self.assertEqual(raised.exception.turns,3)
        self.assertFalse(raised.exception.stalled)

    def test_changed_failure_is_allowed_to_continue(self):
        from infrastructure.stages.frontend.ui.testing import UICheckFailure
        workspace=Mock(); workspace.new_file=None; workspace.task_state.return_value={}; workspace.state.return_value={}
        model=Mock(); model.generate_json.return_value={"edits":[]}
        gate=Mock(side_effect=[UICheckFailure({"failures":["Expected: 8\nReceived: 1"]}),UICheckFailure({"failures":["Expected: 8\nReceived: 2"]}),{"ok":True}])
        result=run_file_agent(model,"",{},workspace,gate,10,Mock(),"improving")
        self.assertEqual(result['turns'],3)

    def test_repeated_web_server_crash_stops_but_a_new_cause_continues(self):
        from infrastructure.shared.agent.loop import AgentExhausted
        from infrastructure.stages.frontend.triggers.scope import TriggerCheckFailure
        workspace=Mock(); workspace.new_file=None; workspace.task_state.return_value={}; workspace.state.return_value={}
        model=Mock(); model.generate_json.return_value={"edits":[]}
        def crash(port, nested, cause="SqliteError: no such table: book"):
            report={"returncode":1,"passed":0,"failed":0,"failures":[],
                "errors":[{"message":"Error: Process from config.webServer was not able to start. Exit code: 1"}],
                "stderr":f"[WebServer] {cause}\n[WebServer]     at listen (127.0.0.1:{port})"}
            # Test generation reports Playwright directly; implementation nests it under e2e.
            return TriggerCheckFailure("failed",{"typecheck":{"returncode":0},"e2e":report} if nested else report)
        for nested in (False, True):
            with self.subTest(nested=nested):
                from infrastructure.shared.agent.loop import REPEAT_LIMIT
                gate=Mock(side_effect=[crash(51234,nested),crash(51877,nested)]*REPEAT_LIMIT)
                with self.assertRaises(AgentExhausted) as raised:
                    run_file_agent(model,"",{},workspace,gate,10,Mock(),"server")
                self.assertEqual(raised.exception.turns,REPEAT_LIMIT)
                self.assertTrue(raised.exception.stalled)
                gate=Mock(side_effect=[crash(51234,nested),crash(51877,nested,"Error: Cannot find module './db'"),{"ok":True}])
                self.assertEqual(run_file_agent(model,"",{},workspace,gate,10,Mock(),"server")["turns"],3)

    def test_scope_and_batch_validation_precede_all_writes(self):
        writable, reference = "src/current.ts", "src/frozen.ts"
        save_text(self.root / writable, "original")
        save_text(self.root / reference, "frozen")
        workspace = FileWorkspace(self.root, {writable}, [reference])
        workspace.state()
        for invalid in (reference, "src/unlisted.ts", "../escape.ts"):
            with self.subTest(path=invalid), self.assertRaises(ValueError):
                workspace.apply({"edits": [{"path": writable, "content": "changed"},
                    {"path": invalid, "content": "invalid"}]})
            self.assertEqual(read_source(self.root / writable), "original")
            self.assertEqual(read_source(self.root / reference), "frozen")
        workspace.apply({"edits": [{"path": writable, "content": "one"},
            {"path": writable, "content": "two", "explanation": "allowed metadata"}]})
        self.assertEqual(read_source(self.root / writable), "two")
        save_text(self.root / writable, "external change")
        with self.assertRaisesRegex(ValueError, "changed since"):
            workspace.apply({"edits": [{"path": writable, "content": "stale"}]})

    def test_symlink_parent_is_rejected(self):
        with TemporaryDirectory() as outside:
            try:
                (self.root / "linked").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("Symlink creation is unavailable")
            with self.assertRaisesRegex(ValueError, "Symlink"):
                FileWorkspace(self.root, {"linked/source.ts"})

    def test_empty_edits_run_checks_and_failures_refresh_files(self):
        relative = "src/new.ts"
        workspace = FileWorkspace(self.root, {relative})
        model = Mock()
        model.generate_json.side_effect = [
            {"edits": []}, {"edits": [{"path": relative, "content": "bad"}]},
            {"edits": [{"path": relative, "content": "good"}]}]
        gate = Mock(side_effect=[ValueError("Missing implementation"), ValueError("Behavior failed"), {"green": True}])
        result = run_file_agent(model, "Implement the task", {"id": "example"}, workspace,
            gate, 3, Mock(), "example", feedback={"initial": "RED"})
        self.assertEqual(result, {"turns": 3, "checks": {"green": True}})
        requests = [call.args[1] for call in model.generate_json.call_args_list]
        self.assertEqual(set(requests[0]), {"task", "files", "feedback"})
        self.assertEqual(requests[0]["files"][relative], {"content": None, "writable": True})
        self.assertEqual(requests[2]["files"][relative]["content"], "bad")
        self.assertEqual(requests[2]["feedback"], [{"error": "Behavior failed"}])
        self.assertEqual(gate.call_count, 3)
        self.assertEqual(read_source(self.root / relative), "good")

    def test_malformed_edit_records_receive_original_response_feedback(self):
        relative = "src/current.ts"
        save_text(self.root / relative, "original")
        workspace = FileWorkspace(self.root, {relative})
        model = Mock()
        malformed = [{"edit": []}, {"edits": None},
            {"edits": [{"path": relative, "content": []}]}]
        model.generate_json.side_effect = [*malformed,
            {"edits": [{"path": relative, "content": "fixed"}]}]
        gate = Mock(return_value={"green": True})
        result = run_file_agent(model, "Implement", {}, workspace, gate, 4, Mock(), "Example")
        self.assertEqual(result["turns"], 4)
        self.assertEqual(gate.call_count, 1)
        requests = [call.args[1] for call in model.generate_json.call_args_list]
        for index, request in enumerate(requests[1:]):
            self.assertEqual(request["feedback"][0]["previous_response"], malformed[index])
            self.assertEqual(request["files"][relative]["content"], "original")
        self.assertEqual(read_source(self.root / relative), "fixed")

    def test_truncated_response_keeps_only_closed_edits_and_asks_for_the_rest(self):
        from infrastructure.shared.models.text import TruncatedOutput
        first, second, frozen = "src/a.ts", "src/b.ts", "src/frozen.ts"
        for path in (first, second, frozen):
            save_text(self.root / path, "original")
        partial = '{"edits":[{"path":"src/a.ts","content":"A done\\n"} , {"path":"src/b.ts","content":"B par'
        cases = {"salvaged": (partial, {first: "A done\n", second: "original"}, [first]),
            "frozen": (partial.replace("src/a.ts", frozen), {first: "original", frozen: "original"}, [])}
        for name, (content, expected, applied) in cases.items():
            with self.subTest(name):
                for path in (first, second, frozen):
                    save_text(self.root / path, "original")
                workspace = FileWorkspace(self.root, {first, second}, [frozen])
                model = Mock()
                model.generate_json.side_effect = [TruncatedOutput(content, "truncated"),
                    {"edits": [{"path": second, "content": "B done"}]}]
                gate = Mock(return_value={"green": True})
                result = run_file_agent(model, "Implement", {}, workspace, gate, 2, Mock(), "Example")
                self.assertEqual(result["turns"], 2)
                retry = model.generate_json.call_args_list[1].args[1]
                self.assertEqual(retry["feedback"][0]["applied_from_truncated_response"], applied)
                for path, text in expected.items():
                    self.assertEqual(retry["files"][path]["content"], text)
                self.assertEqual(read_source(self.root / second), "B done")

    def test_complete_edits_reads_only_an_edits_array_prefix(self):
        from infrastructure.shared.agent.loop import complete_edits
        self.assertEqual(complete_edits('{"edits":[{"path":"a","content":"x"}]}'), [{"path": "a", "content": "x"}])
        self.assertEqual(complete_edits('{"edits":[{"path":"a","content":"x"},{"path":"b"},{"path":"c","content":"y"}'),
            [{"path": "a", "content": "x"}])
        self.assertEqual(complete_edits('{"other":[{"path":"a","content":"x"}]'), [])
        self.assertEqual(complete_edits('{"edits":[{"path":"a","content":"x'), [])
    def test_fixed_paths_and_runtime_registration_need_no_index(self):
        initialize_project(self.root)
        api = {"API-EXAMPLE": {"signature": {"name": "example", "method": "GET", "path": "/api/example"}}}
        prepare_runtime(self.root, api)
        self.assertIn("status: 501", read_source(self.root / "backend/src/api/register.ts"))
        api_path = "backend/src/handlers/example.ts"
        page_path = "frontend/src/pages/example.tsx"
        event_path = "frontend/src/triggers/example.ts"
        save_text(self.root / api_path, "export async function handle() {}")
        save_text(self.root / page_path, "export function Page() {}")
        save_text(self.root / event_path, "export function handle() {}")
        for kind, identity, path in (("api", "API-EXAMPLE", api_path), ("page", "PAGE-EXAMPLE", page_path), ("trigger", "EVENT-EXAMPLE", event_path)):
            remember_path(self.root, kind, identity, path)
        sync_implementations(self.root, api)
        self.assertIn("handle as handler0", read_source(self.root / "backend/src/api/register.ts"))
        self.assertIn("handle as example", read_source(self.root / "backend/tests/support/apis.ts"))
        ui = {"pages": {"PAGE-EXAMPLE": {"route": "/", "root": "UI-ROOT"}}, "bindings": {}, "elements": {}}
        prepare_frontend(self.root)
        sync_pages(self.root, ui)
        self.assertIn("Page as Page0", read_source(self.root / "frontend/src/App.tsx"))
        interactions = {"triggers": {"EVENT-EXAMPLE": {"source": "UI-ROOT", "event": "mount", "action": [], "read": [], "write": []}}}
        sync_triggers(self.root, ui, interactions, {"apis": api}, [])
        self.assertNotIn("handle as trigger0", read_source(self.root / "frontend/src/ui-triggers.ts"))
        sync_triggers(self.root, ui, interactions, {"apis": api}, ["EVENT-EXAMPLE"])
        self.assertIn("handle as trigger0", read_source(self.root / "frontend/src/ui-triggers.ts"))
        self.assertFalse((self.root / ".arc/file_index.json").exists())


    def test_model_selects_new_path_and_repairs_it_without_response_metadata(self):
        workspace = FileWorkspace.for_target(self.root, "api", "API-CREATE")
        model = Mock()
        relative = "backend/src/account/register-user.ts"
        model.generate_json.side_effect = [
            {"edits": [{"path": relative, "content": "first version"}]},
            {"edits": [{"path": relative, "content": "repaired version"}]},
        ]
        gate = Mock(side_effect=[ValueError("Behavior failed"), {"green": True}])
        result = run_file_agent(model, "Implement the API", {"api_id": "API-CREATE"}, workspace,
            gate, 2, Mock(), "Create API")
        requests = [call.args[1] for call in model.generate_json.call_args_list]
        self.assertEqual(requests[0]["files"], {})
        self.assertEqual(requests[0]["task"]["new_file"]["target"], "API-CREATE")
        self.assertNotIn("new_file", requests[1]["task"])
        self.assertTrue(requests[1]["files"][relative]["writable"])
        self.assertEqual(selected_path(self.root, "api", "API-CREATE"), relative)
        self.assertEqual(result["turns"], 2)
        resumed = FileWorkspace.for_target(self.root, "api", "API-CREATE")
        self.assertEqual(resumed.creation_task(), {})
        self.assertEqual(resumed.state()[relative]["content"], "repaired version")

    def test_retry_refreshes_target_path_hints_for_all_model_created_files(self):
        cases = [
            ("api", "API-CREATE", "backend/src/register.ts", {"implementation_path": None}, "implementation_path"),
            ("page", "PAGE-CREATE", "frontend/src/register.tsx", {"implementation_path": None}, "implementation_path"),
            ("backend_test", "API-CREATE", "backend/tests/register.test.ts", {"test_path": None}, "test_path"),
            ("e2e_test", "REQ-CREATE", "frontend/tests/e2e/register.spec.ts", {"test_path": None}, "test_path"),
            ("trigger", "TR-CREATE", "frontend/src/register-event.ts", {"implementation_paths": {"TR-CREATE": None}}, "implementation_paths"),
        ]
        for kind, identity, relative, task, key in cases:
            with self.subTest(kind=kind):
                workspace = FileWorkspace.for_target(self.root, kind, identity)
                model = Mock()
                model.generate_json.side_effect = [
                    {"edits": [{"path": relative, "content": "first version"}]},
                    {"edits": [{"path": relative, "content": "repaired version"}]},
                ]
                gate = Mock(side_effect=[ValueError("Acceptance failed"), {"green": True}])
                run_file_agent(model, "Implement target", task, workspace, gate, 2, Mock(), identity)
                first, retry = [call.args[1] for call in model.generate_json.call_args_list]
                self.assertIn("new_file", first["task"])
                self.assertNotIn("new_file", retry["task"])
                self.assertEqual(retry["task"][key], {identity: relative} if kind == "trigger" else relative)
                self.assertEqual(first["task"][key], {identity: None} if kind == "trigger" else None)
                self.assertEqual(task[key], {identity: None} if kind == "trigger" else None)
                self.assertEqual(retry["files"][relative], {"content": "first version", "writable": True})
                self.assertEqual(retry["feedback"], [{"error": "Acceptance failed"}])

    def test_empty_creation_response_requests_creation_without_running_gate(self):
        relative = "backend/src/created.ts"
        workspace = FileWorkspace.for_target(self.root, "api", "API-CREATE")
        model = Mock()
        model.generate_json.side_effect = [{"edits": []}, {"edits": [{"path": relative, "content": "created"}]}]
        gate = Mock(return_value={"green": True})
        run_file_agent(model, "Create target", {}, workspace, gate, 2, Mock(), "Create")
        gate.assert_called_once()
        retry = model.generate_json.call_args_list[1].args[1]
        self.assertIn("new_file", retry["task"])
        self.assertIn("Create the target file", retry["feedback"][0]["error"])

    def test_test_generation_can_repair_application_sources_but_not_frozen_files(self):
        initialize_project(self.root)
        page = "frontend/src/screens/home.tsx"
        previous = "frontend/tests/e2e/accepted.spec.ts"
        current = "frontend/tests/e2e/current.spec.ts"
        save_text(self.root / page, "broken page")
        save_text(self.root / previous, "accepted assertions")
        save_text(self.root / "frontend/src/ui-runtime.ts", "compiler runtime")
        workspace = FileWorkspace.for_target(self.root, "e2e_test", "REQ-CURRENT",
            references=[*source_paths(self.root, "frontend/src"), previous],
            writable=editable_sources(self.root, "frontend/src"))
        model = Mock()
        model.generate_json.side_effect = [
            {"edits": [{"path": current, "content": "new assertions"}]},
            {"edits": [{"path": page, "content": "fixed page"}]},
        ]
        def gate():
            if read_source(self.root / page) != "fixed page":
                raise ValueError(f"{page}: TypeScript error")
            return {"green": True}
        result = run_file_agent(model, "Generate tests; repair supplied writable sources", {},
            workspace, gate, 2, Mock(), "Tests and source repair")
        first = model.generate_json.call_args_list[0].args[1]
        self.assertTrue(first["files"][page]["writable"])
        self.assertFalse(first["files"]["frontend/src/ui-runtime.ts"]["writable"])
        self.assertFalse(first["files"]["frontend/src/App.tsx"]["writable"])
        self.assertFalse(first["files"][previous]["writable"])
        self.assertEqual(result["turns"], 2)
        self.assertEqual(read_source(self.root / previous), "accepted assertions")
        self.assertEqual(read_source(self.root / current), "new assertions")

    def test_backend_repair_scope_preserves_database_and_compiler_owned_sources(self):
        initialize_project(self.root)
        own = "backend/src/features/accounts.ts"
        save_text(self.root / own, "application code")
        save_text(self.root / "backend/src/db/tables/Account.sql", "schema")
        save_text(self.root / "backend/src/api/register.ts", "compiler routes")
        self.assertEqual(editable_sources(self.root, "backend/src"), [own])

    def test_creation_rejects_overwrite_and_rolls_back_failed_registration(self):
        frozen = "backend/src/compiler.ts"
        save_text(self.root / frozen, "compiler-owned")
        workspace = FileWorkspace.for_target(self.root, "api", "API-CREATE", references=[frozen])
        workspace.state()
        for invalid in (frozen, "frontend/src/other.ts", "../escape.ts"):
            with self.subTest(path=invalid), self.assertRaises(ValueError):
                workspace.apply({"edits": [{"path": invalid, "content": "new"}]})
        from unittest.mock import patch
        with patch("infrastructure.shared.agent.files.remember_path", side_effect=OSError("Disk failure")):
            with self.assertRaisesRegex(OSError, "Disk failure"):
                workspace.apply({"edits": [{"path": "backend/src/new.ts", "content": "new"}]})
        self.assertFalse((self.root / "backend/src/new.ts").exists())
        self.assertEqual(read_source(self.root / frozen), "compiler-owned")
        self.assertIsNone(selected_path(self.root, "api", "API-CREATE"))

    def test_custom_paths_are_registered_for_backend_pages_and_events(self):
        initialize_project(self.root)
        api = {"API-CUSTOM": {"signature": {"name": "custom", "method": "GET", "path": "/api/custom"}}}
        prepare_runtime(self.root, api)
        paths = {"api": ("API-CUSTOM", "backend/src/features/account/read.ts", "export async function handle() {}"),
            "page": ("PAGE-CUSTOM", "frontend/src/screens/account.tsx", "export function Page() {}"),
            "trigger": ("TR-CUSTOM", "frontend/src/behavior/account/load.ts", "export function handle() {}")}
        for kind, (identity, path, content) in paths.items():
            workspace = FileWorkspace.for_target(self.root, kind, identity)
            workspace.state()
            workspace.apply({"edits": [{"path": path, "content": content}]})
        sync_implementations(self.root, api)
        self.assertIn("../features/account/read.js", read_source(self.root / "backend/src/api/register.ts"))
        ui = {"pages": {"PAGE-CUSTOM": {"route": "/", "root": "UI-ROOT"}}, "bindings": {}, "elements": {}}
        prepare_frontend(self.root)
        sync_pages(self.root, ui)
        self.assertIn("./screens/account", read_source(self.root / "frontend/src/App.tsx"))
        interactions = {"triggers": {"TR-CUSTOM": {"source": "UI-ROOT", "event": "mount", "action": [], "write": [], "read": []}}}
        sync_triggers(self.root, ui, interactions, {"apis": api}, ["TR-CUSTOM"])
        self.assertIn("./behavior/account/load", read_source(self.root / "frontend/src/ui-triggers.ts"))

    def test_new_test_file_paths_are_chosen_by_model(self):
        from infrastructure.stages.frontend.triggers.testing import test_path
        relative = "frontend/tests/e2e/accounts/register-flow.spec.ts"
        workspace = FileWorkspace.for_target(self.root, "e2e_test", "REQ-REGISTER")
        workspace.state()
        workspace.apply({"edits": [{"path": relative, "content": "test source"}]})
        self.assertEqual(test_path("REQ-REGISTER", self.root), relative)


if __name__ == "__main__":
    unittest.main()
