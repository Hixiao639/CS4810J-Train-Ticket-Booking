"""Step 10 orchestration: UI existence tests -> component repair -> regression.

Tests are rendered deterministically from the complete step 09 design. A shared
file agent implements one page at a time, with previously accepted page tests
included in its checks. Tests and compiler-owned wiring are supplied as read-only files."""

import json
from pathlib import Path

from infrastructure.shared.agent.context import SourceFiles
from infrastructure.shared.agent.loop import run_file_agent
from infrastructure.shared.agent.recovery import implementation_task, final_checks, complete_report
from infrastructure.shared.project.entrypoints import selected_path
from infrastructure.stages.frontend.ui.design import owners, page_context
from infrastructure.stages.frontend.ui.runtime import prepare_frontend, sync_pages
from infrastructure.stages.frontend.ui.testing import FrontendChecks, existence_suite, require_green, presentation_run_status, test_path
from infrastructure.shared.project.dependencies import install_dependencies
from infrastructure.utils.files import save_json, save_text

INSTRUCTIONS = """Implement the current page from its UI/data design, requirement uses and visual_references.
Create the task.new_file target or update implementation_path. Export a named React
component Page accepting UiPageProps, imported from frontend/src/ui-runtime.ts using
a relative import. The compiler owns routing, initial data and display fixtures.

Render layout, style, labels, controls, lists and conditional content from data[var]
and static element props. Use the configured Tailwind utilities with complete class
strings; use installed React/ReactDOM without new dependencies. Reproduce visual
references through real elements, not a screenshot background in place of controls.
Put data-testid=ELEMENT_ID on each actual designed element, including the page root.
Use associated labels, specified input types/options, and role="alert" for alert elements.
Honour the designed landmark roles: a container with prop.role="navigation" renders as the
page's single navigation landmark (with aria-label=prop.label when it has one), a
container with prop.role="banner" renders as <header>, "main" as <main> and
"contentinfo" as <footer>, each a direct landmark not nested in another one, and any element with another prop.role (region, dialog,
status, group, timer, ...) renders role=prop.role with aria-label=prop.label, resolving a
{field} template from its data. Those roles take their accessible name only from
aria-label, never from their text, so the label is required even when the visible text
says the same words. Designed states render as attributes in both values:
prop.pressed -> aria-pressed, prop.expanded -> aria-expanded, prop.current ->
aria-current, prop.selected -> aria-selected, prop.checked -> aria-checked; a
{var: NAME} state reads data[NAME]. A container without prop.role is an ordinary div. Do not promote a breadcrumb, a toolbar or a card to a
navigation landmark because it happens to hold links: a page with two navigation
landmarks makes every locator that filters the navigation match two elements.
Respect prop.visible booleans, equals and not_equals variable rules, and original visible text.
Copy the designed placeholder onto every input that specifies one. An input without its
placeholder is located by a different query than the design promises, and a page that
shows a label instead is not a substitute.
Never duplicate a designed string to satisfy a check. Hidden text such as an sr-only span
carrying the same value as a visible paragraph makes a text locator resolve to two
elements, which fails the assertion it was meant to pass; the duplicate is the defect,
not a help. Render each designed value once, in the element the design gives it to.
A {name} in props is a template: inside an item element it is a field of the current
array record (render one item per record); elsewhere it is the scalar variable in the
element's data whose name ends with that segment. Render the value, not the braces.
A designed visible container or alert may have empty fixture content. Preserve a
visible layout area (for example min-height) without inventing error text or data.
This is not optional for a list region: a region whose collection is empty has no
content box, so the element is present in the DOM yet has zero height and fails a
visibility assertion. Give every list region a reserved minimum height so it stays
visible when nothing is listed.

Build an href from a record value with encodeURIComponent: `/questions/${encodeURIComponent(title)}`.
A raw title containing "?" or "#" otherwise ends the path early.
A form's primary action (Post, Save, Sign up, Log in) is a <button type="submit"> inside
that <form>: the form's submit trigger fires only when the form submits, and a
type="button" control inside it does nothing when clicked. Secondary actions such as
Cancel are type="button".
Use defaultValue/defaultChecked for native editable controls. The host captures native
input/change events for user_write bindings: checkbox values become booleans and other
values remain strings. Do not add duplicate input handlers. This presentation task has
no business API calls, guards, session restoration or state transitions; triggers supply
those later. Native form submission is suppressed; structural links can use designed hrefs.
Render fixture data through the ordinary data prop, without inspecting test globals.

Repair supplied writable frontend dependencies when needed, preserving other pages
and behavior. Use the files map for permissions. The compiler runs TypeScript, current
and accepted page display tests, then a build. Implement the design without modifying
tests or compiler wiring to bypass failures.
"""

def implement_page(output: Path, design: dict, model, console, pid: str, *,
        max_turns: int = 10, accepted=(), selection=None, images=None,
        requirement_contexts=None, label=None, entry=None, save=None, task_label=None,
        regenerate_suite: bool = False) -> dict:
    """Implement one designed page through its existence tests and return its report entry.

    The existence suite is compiler-owned and regenerated here, so this function is the
    one place that can bring a page into existence and make its own check pass. A later
    stage that finds a page missing — because its implementation task failed and the
    baseline was restored — calls this instead of editing page sources without a target.

    `regenerate_suite` rewrites the frozen spec before the task. A repaired page must not
    be accepted or rejected against a spec an earlier build wrote: that file is read-only
    for the model, so a defect in it becomes a failure no step in the task can clear.

    The caller owns progress persistence: `save` runs after each status change so an
    interrupted run keeps the statuses it already reached.
    """
    output = Path(output).resolve()
    selection = selection if selection is not None else SourceFiles(output, design)
    entry = {} if entry is None else entry
    save = save or (lambda: None)
    label = label or pid
    checks = FrontendChecks(output)
    uses = entry.get("requirements") or owners(design, pid)
    relative = entry.get("test_path") or test_path(pid)
    if regenerate_suite:
        save_text(output / relative, existence_suite(design, pid))
    files = [test_path(key) for key in [*accepted, pid]]

    def implementation_checks():
        """Refresh page registration and check selected page tests plus the frontend TypeScript sources."""
        sync_pages(output, design)
        compiled = checks.typecheck(files)
        if compiled["returncode"]:
            return {"typecheck": compiled, "tests": None}
        tested = checks.tests(files)
        return {"typecheck": compiled, "tests": tested}

    def implementation_gate():
        """Accept the current page only after compilation and presence tests pass."""
        result = implementation_checks()
        for kind in ("typecheck",):
            if result[kind] and result[kind]["returncode"]:
                raise ValueError(f"{kind} failed: {result[kind]['output']}")
        require_green(result["tests"])
        return result

    with implementation_task(output, entry, console, task_label or "10 / " + pid):
        # Compile tests separately before deciding whether browser failure is RED.
        current = implementation_checks()
        if current["tests"] is not None:
            entry["status"] = presentation_run_status(current["tests"])
            console.show(label + " | " + entry["status"], current["tests"]["output"])
        save()
        if current["tests"] and current["tests"]["returncode"] == 0:
            agent = {"turns": 0, "checks": current}
        else:
            context = {"page": page_context(design, pid),
                "requirements": [{key: value for key, value in (requirement_contexts or {}).get(rid, {"id": rid}).items() if key != "images"} for rid in uses],
                "visual_references": {iid: (images or {})[iid] for iid in design["pages"][pid]["images"]},
                "implementation_path": selected_path(output, "page", pid)}
            workspace = selection.workspace(target=("page", pid),
                references=["frontend/src/ui-runtime.ts", relative, "frontend/package.json", "frontend/tsconfig.json"])
            entry["status"] = "IMPLEMENTING"
            save()
            agent = run_file_agent(model, INSTRUCTIONS, context, workspace, implementation_gate,
                max_turns, console, label + " / Implementation", feedback=current,
                feedback_filter=lambda value: selection.feedback(workspace, value))
        # The task boundary swallows acceptance failures after recording them, so the
        # GREEN update belongs inside it: moving it out would overwrite a rollback with
        # success and register a page whose source was just deleted.
        entry.update({"status": "GREEN", "turns": agent["turns"],
            "implementation_path": selected_path(output, "page", pid),
            "checks": {key: value for key, value in agent["checks"]["tests"].items() if key != "output"}})
        save()
        console.show(label + " | GREEN", agent["checks"]["tests"]["output"])
    return entry


def implement_ui(arc_dir: Path, design: dict, model, console, report: dict, max_turns: int = 10,
        images: dict | None = None, requirement_contexts: dict | None = None) -> dict:
    """Implement the complete saved UI/data design through component-existence TDD.

    Prepare the project and browser, generate and freeze presence tests, then
    repair model-selected page components until checks pass. Update the caller's
    report; runtime wiring remains compiler-owned."""
    output = arc_dir.parent.resolve()
    prepare_frontend(output)
    sync_pages(output, design)
    console.show("UI TDD preparation | Dependencies", "Install workspace dependencies and Playwright Chromium. No backend is started.")
    install_dependencies(output)
    checks = FrontendChecks(output)
    checks.install_browser()
    accepted = []
    selection = SourceFiles(output, design)
    report["status"] = "IMPLEMENTING"
    save_json(arc_dir / "ui_checks.json", report)
    for number, pid in enumerate(design["pages"], 1):
        relative = test_path(pid)
        save_text(output / relative, existence_suite(design, pid))
        report["pages"][pid] = {"status": "TESTS_READY", "requirements": owners(design, pid), "test_path": relative}
        save_json(arc_dir / "ui_checks.json", report)
        console.show(f"UI {number}/{len(design['pages'])} {pid} | Existence tests before implementation",
            existence_suite(design, pid))
        implement_page(output, design, model, console, pid, max_turns=max_turns, accepted=accepted,
            selection=selection, images=images, requirement_contexts=requirement_contexts,
            label=f"UI {number}/{len(design['pages'])} {pid}", entry=report["pages"][pid],
            save=lambda: save_json(arc_dir / "ui_checks.json", report))
        # A rolled-back page has no source left, so its frozen spec must not join the
        # regression set: it would fail every later page for a page that is not there.
        if report["pages"][pid].get("status") == "GREEN":
            accepted.append(pid)
        save_json(arc_dir / "ui_checks.json", report)
    console.show("UI final verification", "All page tasks were attempted. Run display regression and build, retaining any failures.")
    files = [test_path(pid) for pid in design["pages"]]
    verification = final_checks(console,
        typecheck=(lambda: checks.typecheck(files), None),
        tests=(lambda: checks.tests(files), require_green),
        build=(checks.build, None))
    final = verification["tests"].get("result") or {}
    report["summary"] = {"pages": len(accepted), "tests": final.get("passed", 0), "failed": final.get("failed", 0)}
    complete_report(report, report["pages"].values(), verification)
    save_json(arc_dir / "ui_checks.json", report)
    return report
