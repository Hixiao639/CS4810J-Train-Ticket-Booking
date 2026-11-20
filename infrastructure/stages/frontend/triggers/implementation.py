"""Step 12 orchestration: scenario test generation -> trigger repair -> regression.

For each leaf requirement, one agent generates key E2E cases and another repairs
the trigger implementation. Complete that requirement before advancing; include
accepted functional smoke scenarios in regression checks."""

import json
import re

from infrastructure.shared.agent.context import SourceFiles
from infrastructure.shared.agent.loop import run_file_agent
from infrastructure.shared.agent.recovery import implementation_task, final_checks, complete_report
from infrastructure.shared.project.entrypoints import selected_path
from infrastructure.stages.frontend.triggers.e2e_runtime import FIXTURE, prepare_e2e
from infrastructure.stages.frontend.triggers.testing import E2EChecks, require_behavioral_red, test_path, unsatisfiable_assertions
from infrastructure.stages.frontend.triggers.runtime import sync_triggers, prepare_trigger_paths, write_compiler_triggers
from infrastructure.stages.frontend.ui.runtime import prepare_frontend
from infrastructure.stages.frontend.ui.testing import FrontendChecks, existence_suite, require_green, test_path as ui_test_path
from infrastructure.stages.frontend.ui.implementation import implement_page
from infrastructure.stages.frontend.ui.design import owners
from infrastructure.stages.backend.testing import BackendChecks, require_green as require_backend_green
from infrastructure.stages.backend.context import related_schema
from infrastructure.stages.frontend.triggers.design import api_ids, trigger_obligations, relevant_pages
from infrastructure.stages.frontend.triggers.scope import TriggerCheckFailure, model_context
from infrastructure.shared.project.dependencies import install_dependencies
from infrastructure.utils.files import save_json, save_text
from infrastructure.stages.frontend.ui.design import page_context, page_elements


FOCUS_CALL = re.compile(r"\.focus\s*\(")


def focus_moves(output, paths):
    """Trigger sources that move keyboard focus.

    A trigger runs after the click that fires it, and a deferred focus() (in
    requestAnimationFrame or a timer) runs later still. By then a user, or a test, may
    already be typing in the next field; the focus jumps back and the following text
    lands in the wrong one. In a Keep Lite run, opening the editor focused Title one
    frame late and a note was saved as "Groceries ...Milk and bread" with empty content
    in 2 of 8 repeats. Focus belongs to the person typing, so triggers never set it.
    """
    return sorted(path for path in paths if path.startswith("frontend/src/")
        and (output / path).is_file() and FOCUS_CALL.search((output / path).read_text()))


def navigation_triggers(ui, design, pages):
    """Pure page transitions between pages the requirement itself works on.

    A requirement's scenario can pass through a transition that another requirement
    owns: REQ-2.3 ends by reopening Edit, while the trigger that opens the editor belongs
    to REQ-2.4. Without it the task contains both pages and a test that clicks Edit, but
    no way to get from one to the other, and the model invents one — in a real run it
    turned the designed Edit button into an anchor with a hand-written href, which then
    cost repair rounds once the structure check rejected it.

    The selection is deliberately narrow, because every trigger in scope becomes work
    the current requirement must implement. `pages` is the requirement's own pages, not
    the closure the context grows to. A trigger qualifies only when its source is on one
    of them, it is not a mount, and every action is a UI transition whose target is
    another of them. A trigger that also calls an API (save, cancel-and-persist) is
    business behavior of its owning requirement and stays there.
    """
    roots = {ui["pages"][pid]["root"] for pid in pages}
    elements = {uid for pid in pages for uid in page_elements(ui, pid)}
    return {tid for tid, trigger in design["triggers"].items()
        if trigger["event"] != "mount" and trigger["source"] in elements and trigger["action"]
        and all(action.get("kind") == "ui" and action.get("ui") in roots for action in trigger["action"])}


def scenario_context(ui, design, rid):
    """Include direct requirement triggers, page-entry lifecycle behavior and the
    transitions between the requirement's own pages."""
    own = set(relevant_pages(ui, rid))
    transitions = navigation_triggers(ui, design, own)
    pages = set(own)
    while True:
        elements = {uid for pid in pages for uid in page_elements(ui, pid)}
        tids = set(design["requirements"].get(rid, [])) | {
            tid for tid, trigger in design["triggers"].items()
            if trigger["source"] in elements and trigger["event"] == "mount"} | transitions
        targets = {action.get("ui") for tid in tids for action in design["triggers"][tid]["action"] if action["kind"] == "ui"}
        destinations = {pid for pid, page in ui["pages"].items() if page["root"] in targets}
        hrefs = {ui["elements"][uid]["prop"].get("href") for uid in elements}
        destinations.update(pid for pid, page in ui["pages"].items() if page["route"] in hrefs)
        if destinations.issubset(pages):
            return {"page_subtrees": {pid: page_context(ui, pid) for pid in sorted(pages)},
                "triggers": {tid: design["triggers"][tid] for tid in sorted(tids)}}
        pages.update(destinations)


def test_run_status(result):
    """Route existing frontend runtime failures to code repair, not to test rewriting or valid RED."""
    if result["returncode"] == 0:
        require_green(result)
        return "GREEN"
    headlines = [error.split("\n", 1)[0] for error in result.get("failures", [])]
    if not result.get("errors") and not result.get("skipped") and not result.get("flaky") and result.get("failed") and any("E2E_RUNTIME_ERROR:" in error for error in headlines) and not any("E2E_BACKEND_ERROR:" in error or "E2E_NETWORK_ERROR:" in error or "browserType.launch" in error for error in headlines):
        return "REPAIR_REQUIRED"
    require_behavioral_red(result)
    return "RED_CONFIRMED"


TEST_INSTRUCTIONS = """Write a small Playwright functional smoke suite for the CURRENT requirement.
The goal is to verify that real UI input reaches the backend API and its result is
reflected in the application. Backend contract details were already tested in step 08;
UI presentation was already tested in step 10.

Normally write one primary successful workflow. Add a second case only for a critical
business rejection or anonymous state required by this requirement. Stay within max_tests;
do not fill the quota with field combinations or exhaustive branches. A successful
workflow may include navigation and reload when those are part of this requirement.
Destination pages and their mount triggers are supporting context, not instructions
to test other requirements' registration, login or logout workflows in this suite.

Create the .spec.ts target using task.new_file or update test_path. Import test and
expect from frontend/tests/e2e/support/context.ts with a relative .js import. Tests use
async ({page,database}) callbacks. Use the supplied test utility definitions and actual
backend source to understand fixture signatures and stored-data conventions. The fixture
resets a real isolated SQLite database before each case. Seed only necessary Given rows
with parameterized SQL and valid values; bind booleans as 0/1. Do not use another API to
manufacture Given state.

Open each page through its route from page_subtrees with page.goto(route), then wait
for the page root's data-testid before interacting. If a supplied page does not render
its root test id, keep that expectation as application feedback instead of choosing a
different selector. Use setup values distinct from default frontend sample values so missing API loads cannot pass accidentally. Cover every supplied scenario, including cancellation and reopening an editor where present.
Drive actions through the browser, without mocks or injected UI state. Prefer supplied
UI IDs for stable selectors. Assert the visible business result with retrying Playwright
assertions, then check a small persisted business outcome only when necessary. Do not
assert every DB field, full-table snapshots, exact cookie/hash encodings, generated IDs,
timestamps, decorative text, styling or intermediate loading states. If deletion versus
soft invalidation is not specified, assert the observable session behavior instead of
choosing one database strategy. Do not invent wording or storage policies.

Playwright matches a string argument to filter({hasText}) or getByText as a
case-insensitive substring, not as a whole value. Seed every Given entry with values that
no other asserted entry contains, and never assert that text X is absent while also
requiring text that contains X to be visible. When a retained control entry must stay
visible, give it a value that does not contain the removed entry's value.

Tests still need real assertions and must not be skipped or weakened to pass. During
test generation, fix test syntax, fixtures or invalid selectors. Missing application
behavior is valid RED; retain that case for implementation. Runtime failures in supplied
application sources are implementation feedback, not a reason to rewrite the expected
business result. Compilation and a real browser run check the suite before code repair.
"""

IMPLEMENT_INSTRUCTIONS = """Implement the requirement's frontend triggers together against its E2E tests.
The task supplies the current requirement's triggers, supporting page-entry behavior,
actual frontend/backend source files. Application sources are writable according to
files; runtime wiring, schema and frozen tests are references. You may update multiple
pages, API handlers and helpers in the same edits list. Complete the functional path:
UI event -> frontend values -> API params/query/body -> real backend response -> shared
frontend state -> visible result and navigation. Use the actual supplied source and API
contract to resolve field names, types, status branches and stored-data conventions.
Implement this requirement's behavior; supporting page context does not require building
unrelated workflows early. Keep responses short by editing only files that need changes.
implementation_paths maps each trigger to its supplied writable file; null file content
means that file must be created. Every listed trigger file must exist before acceptance.
Order the edits so that each required trigger file is complete before you start optional
extras such as page repairs. A response that hits the output budget is cut off at the end,
so a file written last is lost while earlier ones are kept; returning five short files one
at a time across rounds is cheaper than one oversized response that must be repeated.
Keep each file focused on the behavior this requirement needs.
Export handle(context: UiTriggerContext): void | Promise<void> from
one source file per trigger, importing UiTriggerContext from frontend/src/ui-runtime.ts.
Ordinary helper functions may be shared through supplied writable sources.

The compiler captures native events, synchronizes UI input, registers handlers, owns
central frontend data and provides routing/API access. UiTriggerContext contains:
- data: current frontend variable values, exposed as a readonly record.
- params: decoded parameters of the current URL. Use these to load persisted data on direct navigation or reload; initial frontend sample values are not persisted identity.
- input: optional value (string), checked (boolean) and key (string). For clicks, value uses the trigger source data-value, button value, or visible source text; native input values remain unchanged.
- trigger: {id, source, event}.
- update(patch): merge frontend variable values into shared state.
- api(apiId, {params, query, body, headers, credentials}): perform the canonical HTTP call
  and return {status, body:unknown, headers}.
- navigate(pageId): navigate using a PAGE ID from page_subtrees, not its root ELEMENT ID.
  Pass explicit route parameters as the optional second navigate argument when state binding names differ.
  Resolve a navigation action's target root to its owning page through page_subtrees.

Implement the guard, ordered action conditions, request construction, response handling,
value conversion, UI updates and navigation in ordinary code. read and write describe frontend
data dependencies; obligations describes DB effects derived from API calls, not another
field mapping to implement literally. Native checkbox values are booleans and other input
values are strings; convert numbers explicitly when the API requires them.
Use context.api for business requests. For cookie-based contracts, the browser handles
cookies automatically; do not manually set Cookie or read HttpOnly credentials. Preserve
specified comparisons and failure-without-writes. Handle expected failures visibly and
surface unexpected errors rather than fabricating successful responses.

Pages remain presentational; avoid duplicate handlers or test detection. Repair any
supplied writable frontend source needed for actual behavior, preserving existing UI IDs,
styles and accepted workflows. Files permissions define editable sources; tests,
SQL, designs and compiler wiring remain references. Related API handlers and helpers
are supplied writable for integration fixes; backend tests remain read-only. Compilation,
functional smoke regressions and the final build accept the requirement implementation. Use their feedback to repair code
without weakening tests or hardcoding fixture values.

A click target that changes the current record must be a button element; a navigation
entry must stay a link. The host preventDefault()s a click whose source has a registered
trigger, so an anchor carrying both an href and a trigger never follows the link. That
does not make the entry a button: a navigation trigger whose source is designed as a
link still renders an anchor and performs context.navigate(pageId, params) from the
handler, because a test reaches the page through getByRole("link", { name }). Converting
a navigation entry to a button breaks every test that navigates through it, and it is
the more damaging mistake of the two.

Do not move keyboard focus from a trigger: no element.focus(), immediate or deferred.
The user, or a test, may already be typing in the next field when it runs, and the
caret jumps back so the following text lands in the wrong input. The compiler rejects
trigger files that call focus().

A page-entry trigger that loads persisted values must not overwrite what the user has
already typed. The request is asynchronous, so a slow response can arrive after the
first keystroke and restore the values the page was opened with; the visible fields
then disagree with the submitted body. Capture the target variables before the request
and write each one only if it still holds its captured value. Resolve a route parameter
by its literal value first: the URL carries the encoded title, not a slug, and
converting hyphens back to spaces before the first lookup costs a failing request and a
list-all fallback on every mount.
"""


def restore_missing_pages(output, ui, model, console, contexts, images, max_turns):
    """Bring back pages whose implementation task failed and restored the baseline.

    A page that fails in step 10 is rolled back: its source is deleted and its path
    is dropped from .arc/implementation_paths.json. Step 10 has finished by now, so
    nothing would recreate it. Every requirement that navigates to that page then
    fails on its own missing root element, and the stage-owned writable set for a
    requirement contains only pages with a registered path — the model cannot write
    an unregistered file, so it repeats "File is not writable" until the rounds end.

    The page's own existence suite is compiler-owned and regenerated here, so the
    step 10 page task can be rerun as a target rather than approximated from the
    trigger side. A page that still cannot be implemented keeps its failure entry
    and the run continues: an unmet requirement is a quality result, not a crash.
    """
    restored, failures = [], []
    for pid in ui.get("pages", {}):
        relative = selected_path(output, "page", pid)
        if relative is not None and (output / relative).is_file():
            continue
        entry = {"status": "IMPLEMENTING", "requirements": owners(ui, pid)}
        console.show("E2E preparation | Missing page " + pid,
            "Step 10 rolled this page back, so requirements that navigate to it cannot pass. "
            "Reimplement it from its design before the requirement loop starts.")
        try:
            entry = implement_page(output, ui, model, console, pid, max_turns=max_turns,
                selection=SourceFiles(output, ui), requirement_contexts=contexts, images=images,
                regenerate_suite=True,
                label="E2E preparation | Restore page " + pid, entry=entry,
                task_label="12 / restore page / " + pid)
        except Exception as error:
            # The page task reports acceptance failures through the entry, so reaching
            # here means an unreadable response or a check that could not run. Neither
            # is a reason to abandon the requirements that do not need this page.
            entry["status"] = "FAILED"
            failures.append({"page": pid, "error": str(error)})
            console.show("E2E preparation | Page " + pid + " | FAILED; continuing", str(error))
            continue
        # The task boundary records a rolled-back page as FAILED and does not raise, so
        # the entry, not the call returning, decides whether the page exists again.
        if entry.get("status") == "GREEN" and (output / (selected_path(output, "page", pid) or "\0")).is_file():
            restored.append(pid)
        else:
            failures.append({"page": pid, "error": entry.get("error") or "Page was not implemented"})
    if restored or failures:
        console.show("E2E preparation | Pages",
            "Restored: " + (", ".join(restored) or "none")
            + "\nUnavailable: " + (", ".join(item["page"] for item in failures) or "none"))
    return {"restored": restored, "failures": failures}


def changed_pages(output, ui, paths):
    """Return the designed pages whose registered source file is among the changed paths."""
    changed = set(paths)
    return sorted(pid for pid in ui.get("pages", {})
        if (relative := selected_path(output, "page", pid)) and relative in changed)


def page_regression(output, ui, pages):
    """Re-run step 10's existence suite for pages a step 12 task rewrote.

    Step 12 may edit page sources to wire behavior, and its own gate runs only the
    functional E2E suite. That suite is written by the same model from the requirement
    text and checks behavior, not the designed structure, so a rewrite that changes an
    element's role — a navigation link turned into a button — passes it and is accepted.
    The existence suite is the check that knows the design: it asserts every designed
    element, its text and its role. Regenerate it from the design (so it reflects the
    current assertion set rather than a file written earlier) and require it green.
    """
    if not pages:
        return None
    checks = FrontendChecks(output)
    files = []
    for pid in pages:
        relative = ui_test_path(pid)
        save_text(output / relative, existence_suite(ui, pid))
        files.append(relative)
    return checks.tests(files)


def run_trigger_tdd(arc_dir, tree, schema, backend, ui, design, images, contexts,
        model, console, report, max_turns=10, max_tests=2, reuse_tests=False):
    """Implement design one requirement at a time through real-app E2E TDD.

    Prepare dependencies/runtime, generate and freeze key scenario tests, then
    activate and repair the current trigger implementations before advancing. Regress
    accepted smoke scenarios, build the app, and update the caller's report."""
    output = arc_dir.parent.resolve()
    prepare_frontend(output)
    prepare_e2e(output, backend)
    sync_triggers(output, ui, design, backend, [])
    console.show("E2E preparation | Dependencies", "Install workspace dependencies and Chromium. Each browser run owns a new real test database; production data is not used.")
    install_dependencies(output)
    checks = E2EChecks(output, max_tests)
    checks.install_browser()
    accepted, implemented = [], set()
    # Navigation the design already determines is written by the compiler and active
    # from the start, so no requirement has to rediscover a header link.
    implemented |= write_compiler_triggers(output, design)
    selection = SourceFiles(output, ui, design=design)
    backend_selection = SourceFiles(output, root="backend/src", tests_root="backend/tests")
    report["status"] = "IMPLEMENTING"
    save_json(arc_dir / "frontend_e2e.json", report)
    restore_missing_pages(output, ui, model, console, contexts, images, max_turns)
    for number, rid in enumerate(tree.leaves, 1):
        tids = set(design["requirements"][rid])
        steps = tree.own_steps[rid]
        label = f"E2E requirement {number}/{len(tree.leaves)} {rid}"
        context = scenario_context(ui, design, rid)
        pages = context["page_subtrees"]
        if not pages and not tids:
            report["requirements"][rid] = {"status": "NO_TRIGGERS", "triggers": []}
            save_json(arc_dir / "frontend_e2e.json", report)
            continue
        context_tids = set(context["triggers"])
        targets = tids | (context_tids - implemented)
        active = implemented | context_tids
        relative = test_path(rid, output)
        called = {aid for trigger in context["triggers"].values() for aid in api_ids(trigger)}
        context["obligations"] = {tid: trigger_obligations(trigger, backend) for tid, trigger in context["triggers"].items()}
        context.update({"requirement": contexts[rid], "target_trigger_ids": sorted(targets),
            "backend_apis": {aid: backend["apis"][aid] for aid in sorted(called)}})
        console.show(label + " | Scenario context", json.dumps(context, ensure_ascii=False, indent=2))
        report["requirements"][rid] = {"status": "GENERATING_TESTS", "triggers": sorted(tids),
            "target_triggers": sorted(targets), "test_path": relative}
        save_json(arc_dir / "frontend_e2e.json", report)
        # Every file workspace this requirement opens records its edits here, so the
        # page-structure check sees edits from test generation and implementation alike.
        workspaces = []

        def task_changes():
            return {path for item in workspaces for path in item.changed_paths}

        def salvage_partial():
            """Keep a failed task only when the app still compiles, earlier suites pass and
            every page the task rewrote still matches its design."""
            if report["requirements"][rid].get("status") != "IMPLEMENTING":
                return False
            sync_triggers(output, ui, design, backend, active)
            prior = [path for key in accepted if (path := test_path(key, output)) and (output / path).is_file()]
            if prior:
                regression = checks.tests(prior)
                if regression["returncode"] or regression.get("failed"):
                    return False
            structure = page_regression(output, ui, changed_pages(output, ui, task_changes()))
            if structure is not None and (structure["returncode"] or structure.get("failed")):
                return False
            return checks.build()["returncode"] == 0

        with implementation_task(output, report["requirements"][rid], console, "12 / " + rid,
                salvage=salvage_partial):
            regression_files = [test_path(key, output) for key in [*accepted, rid]]
            sync_triggers(output, ui, design, backend, active)

            def generation_checks():
                """Typecheck selected tests; test_gate also runs the real application."""
                nonlocal relative, regression_files
                relative = test_path(rid, output)
                regression_files = [test_path(key, output) for key in [*accepted, rid]]
                return checks.typecheck(regression_files, full_source=False)

            def test_gate():
                """Accept generated tests only when their structure and compilation pass; allow behavioral RED before implementation."""
                compiled = generation_checks()
                if compiled["returncode"]:
                    raise ValueError(compiled["output"])
                # Reject self-contradicting text expectations while the suite is still
                # writable. The suite is frozen for implementation, so an absence claim
                # that a sibling presence claim defeats has no repair the model can make,
                # and the run ends by blaming the application for an impossible test.
                contradictions = unsatisfiable_assertions(
                    (output / relative).read_text(encoding="utf-8-sig") if (output / relative).is_file() else "")
                if contradictions:
                    raise ValueError("Correct these unsatisfiable assertions in " + relative + ":\n"
                        + "\n".join(contradictions))
                behavior = checks.tests([relative])
                try:
                    status = test_run_status(behavior)
                except ValueError as error:
                    raise TriggerCheckFailure("Repair invalid E2E tests or affected application sources", behavior) from error
                return {"typecheck": compiled, "behavior": behavior, "status": status}

            test_context = {**model_context(context),
                "schema": related_schema(schema, [backend["apis"][aid] for aid in sorted(called)]),
                "test_path": relative if (output / relative).is_file() else None,
                "max_tests": max_tests}
            # Supply only the current requirement's pages and the APIs those triggers call.
            # Earlier versions sent every frontend/backend source on each round, which
            # dominated token usage without adding context the model could not infer.
            scoped_pages = [path for pid in sorted(pages) if (path := selected_path(output, "page", pid))]
            scoped_apis = [path for aid in sorted(called) if (path := selected_path(output, "api", aid))]
            test_workspace = selection.workspace(target=("e2e_test", rid), existing=relative,
                references=["frontend/src/ui-runtime.ts", FIXTURE, "backend/tests/support/context.ts",
                    *scoped_pages, *scoped_apis])
            workspaces.append(test_workspace)
            agent = None
            if reuse_tests and test_workspace.new_file is None and (output / relative).is_file():
                try:
                    agent = {"turns": 0, "checks": test_gate()}
                    report["requirements"][rid]["reused_test"] = True
                except (ValueError, RuntimeError):
                    pass
            if agent is None:
                agent = run_file_agent(model, TEST_INSTRUCTIONS, test_context,
                    test_workspace, test_gate, max_turns, console, label + " / Test Generation",
                    feedback_filter=lambda value: selection.feedback(test_workspace, value))
            report["requirements"][rid]["test_turns"] = agent["turns"]
            report["requirements"][rid]["test_path"] = relative

            workspace = None

            def implementation_checks():
                """Compile sources and run accepted functional scenarios; regress APIs if edited."""
                sync_triggers(output, ui, design, backend, active)
                compiled = checks.typecheck(regression_files)
                result = {"typecheck": compiled, "e2e": None}
                if compiled["returncode"]:
                    return result
                if workspace and any(path.startswith("backend/src/") for path in workspace.changed_paths):
                    api_checks = BackendChecks(output)
                    result["backend_typecheck"] = api_checks.typecheck()
                    if result["backend_typecheck"]["returncode"]:
                        return result
                    suites = [path for aid in backend["apis"]
                        if (path := selected_path(output, "backend_test", aid))]
                    if suites:
                        result["backend_tests"] = api_checks.tests(suites)
                        if result["backend_tests"]["returncode"]:
                            return result
                result["e2e"] = checks.tests(regression_files)
                if result["e2e"]["returncode"] == 0:
                    touched = changed_pages(output, ui, task_changes())
                    if touched:
                        result["pages"] = touched
                        result["ui"] = page_regression(output, ui, touched)
                return result

            def implementation_gate():
                """Require actual implementations, compilation, functional smoke results and the
                designed structure of every page this task rewrote."""
                absent = [tid for tid in sorted(targets)
                    if not (path := selected_path(output, "trigger", tid)) or not (output / path).is_file()]
                if absent:
                    # Ask for a few at a time. Demanding every file in one response pushes
                    # the model to overshoot the output budget, and a response cut off at
                    # the end loses the last file while keeping earlier ones.
                    raise ValueError(
                        "Create these trigger files; one or two complete files per response is enough, "
                        "and the remaining names stay listed until they exist: " + ", ".join(absent))
                moved = focus_moves(output, {path for tid in sorted(targets)
                    if (path := selected_path(output, "trigger", tid))})
                if moved:
                    raise ValueError(
                        "Remove the focus() calls from " + ", ".join(moved) + ". A trigger runs after "
                        "the click, and a focus moved then (or one frame later) pulls the caret out of the "
                        "field the user is already typing in, so the next text lands in the wrong input. "
                        "Leave focus to the user; set state only.")
                result = implementation_checks()
                try:
                    for kind in ("typecheck", "backend_typecheck"):
                        if result.get(kind) and result[kind]["returncode"]:
                            raise ValueError(result[kind]["output"])
                    if "backend_tests" in result:
                        require_backend_green(result["backend_tests"])
                    require_green(result["e2e"])
                except ValueError as error:
                    raise TriggerCheckFailure("Functional integration or compilation failed", result) from error
                if result.get("ui") is not None:
                    try:
                        require_green(result["ui"])
                    except ValueError as error:
                        raise TriggerCheckFailure(
                            "A page this task edited no longer matches its design. Restore the designed "
                            "element types, roles and text on " + ", ".join(result["pages"]) + "; wire "
                            "behavior through triggers instead of changing what the element is. A "
                            "designed link stays an anchor and navigates from its handler.", result) from error
                return result

            generated = agent["checks"]
            missing = [tid for tid in sorted(targets)
                if not (path := selected_path(output, "trigger", tid)) or not (output / path).is_file()]
            application_changed = any(path.startswith("frontend/src/") for path in test_workspace.changed_paths)
            current = {"typecheck": generated["typecheck"], "e2e": generated["behavior"]}
            report["requirements"][rid]["status"] = generated["status"]
            save_json(arc_dir / "frontend_e2e.json", report)
            # Reuse passing smoke results when test generation did not change application sources.
            if not missing and not application_changed and generated["status"] == "GREEN":
                agent = {"turns": 0, "checks": current}
            else:
                needs_implementation = bool(missing) or generated["status"] != "GREEN"
                feedback = current
                if not needs_implementation:
                    try:
                        agent = {"turns": 0, "checks": implementation_gate()}
                    except ValueError as error:
                        needs_implementation = True
                        feedback = getattr(error, "feedback", {"error": str(error)})
                if needs_implementation:
                    report["requirements"][rid]["status"] = "IMPLEMENTING"
                    task = {**model_context(context),
                        "implementation_paths": prepare_trigger_paths(output, context_tids)}
                    # Supply only pages reachable from this requirement, the APIs these
                    # triggers call, and those APIs' DB tables. Local imports expand the
                    # writable set, and acceptance failures add the sources they name.
                    scoped_pages = [path for pid in sorted(pages)
                        if (path := selected_path(output, "page", pid))]
                    called_apis = {aid: backend["apis"][aid] for aid in sorted(called)}
                    scoped_apis = [path for aid in sorted(called)
                        if (path := selected_path(output, "api", aid))]
                    tables = [path for name in related_schema(schema, called_apis.values())
                        if (path := f"backend/src/db/tables/{name}.sql") and (output / path).is_file()]
                    workspace = selection.workspace(triggers=context_tids,
                        paths=[*scoped_pages, "frontend/src/style.css"],
                        references=[relative, "backend/tests/support/context.ts",
                            "frontend/src/ui-runtime.ts", "backend/src/api/types.ts",
                            "backend/src/db/client.ts", *tables])
                    backend_selection.include(workspace, scoped_apis)
                    workspaces.append(workspace)

                    def repair_feedback(value):
                        return selection.feedback(workspace, backend_selection.feedback(workspace, value))
                    agent = run_file_agent(model, IMPLEMENT_INSTRUCTIONS, task, workspace,
                        implementation_gate, max_turns, console, label + " / Trigger Implementation",
                        feedback=feedback,
                        feedback_filter=repair_feedback)
            accepted.append(rid)
            reused = tids & implemented
            implemented.update(targets)
            result = agent["checks"]["e2e"]
            report["requirements"][rid].update({"status": "GREEN", "implementation_turns": agent["turns"],
                "steps": list(steps), "passed": result["passed"], "reused_triggers": sorted(reused)})
            save_json(arc_dir / "frontend_e2e.json", report)
            console.show(label + " | GREEN", result["output"])
        save_json(arc_dir / "frontend_e2e.json", report)
    # Register every designed trigger, not only the accepted ones. sync_triggers already
    # skips identities whose source is absent, so a restored baseline stays unregistered
    # while a salvaged partial implementation stays reachable. Activating only the accepted
    # set silently deleted handlers a failed task had written and verified to compile,
    # leaving dead UI that no remaining test could attribute back to the failure.
    sync_triggers(output, ui, design, backend, set(design["triggers"]))
    console.show("Final frontend verification", "All requirements were attempted. Run available functional suites, UI regression and both builds.")
    files = [test_path(rid, output) for rid in tree.leaves
        if report["requirements"].get(rid, {}).get("status") != "NO_TRIGGERS"
        and (output / test_path(rid, output)).is_file()]
    from infrastructure.stages.frontend.ui.testing import FrontendChecks, test_path as ui_test_path
    ui_checks = FrontendChecks(output)
    ui_files = [ui_test_path(pid) for pid in ui["pages"] if (output / ui_test_path(pid)).is_file()]
    api_checks = BackendChecks(output)
    api_files = [path for aid in backend["apis"]
        if (path := selected_path(output, "backend_test", aid)) and (output / path).is_file()]
    verification = final_checks(console,
        typecheck=(lambda: checks.typecheck(files), None),
        e2e=(lambda: checks.tests(files), require_green)) if files else final_checks(console,
            typecheck=(lambda: checks.typecheck([]), None))
    if ui_files:
        verification.update(final_checks(console, ui=(lambda: ui_checks.tests(ui_files), require_green)))
    verification.update(final_checks(console,
        backend_typecheck=(api_checks.typecheck, None),
        backend_tests=(lambda: api_checks.tests(api_files), require_backend_green if api_files else None),
        build=(checks.build, None)))
    final = verification.get("e2e", {}).get("result") or {}
    ui_final = verification.get("ui", {}).get("result") or {}
    report["summary"] = {"requirements": len(accepted), "triggers": len(implemented),
        "e2e_tests": final.get("passed", 0), "ui_tests": ui_final.get("passed", 0),
        "failed": final.get("failed", 0) + ui_final.get("failed", 0)}
    complete_report(report, report["requirements"].values(), verification)
    save_json(arc_dir / "frontend_e2e.json", report)
    return report
