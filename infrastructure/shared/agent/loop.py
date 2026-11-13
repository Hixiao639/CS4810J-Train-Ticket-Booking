"""Bounded JSON edit -> fixed acceptance check -> repair loop."""

import json
import re

from infrastructure.shared.models.text import TruncatedOutput
from infrastructure.shared.agent.files import FileWorkspace
from infrastructure.shared.agent.protocol import FILE_EDIT_RULES
from infrastructure.shared.agent.proposals import RESPONSE_ERRORS, response_feedback

# Stop only after this many consecutive rounds reproduce the identical check signature.
# At two, a single unproductive attempt ended the task before the model could act on the
# correction: the first failing round supplies the diagnosis, and the second is often a
# partial fix that has not yet moved the assertion. Stopping at three still bounds cost
# while leaving room for one correction attempt after the diagnosis.
REPEAT_LIMIT = 3


def complete_edits(content: str) -> list[dict]:
    """Return the edits whose JSON objects closed before a truncated response ended."""
    opening = re.match(r'\s*\{\s*"edits"\s*:\s*\[', content)
    if not opening:
        return []
    decoder, position, edits = json.JSONDecoder(), opening.end(), []
    while True:
        while position < len(content) and content[position] in " \t\r\n,":
            position += 1
        try:
            edit, position = decoder.raw_decode(content, position)
        except json.JSONDecodeError:
            return edits
        if not (isinstance(edit, dict) and isinstance(edit.get("path"), str) and isinstance(edit.get("content"), str)):
            return edits
        edits.append({"path": edit["path"], "content": edit["content"]})


def salvage_truncated(error: TruncatedOutput, files: FileWorkspace) -> dict:
    """Keep complete whole-file edits so the next round only writes what was cut off."""
    feedback = {"error": str(error), "error_type": type(error).__name__}
    edits = complete_edits(error.content)
    try:
        if edits:
            files.apply({"edits": edits})
    except ValueError as rejected:
        edits = []
        feedback["salvage_rejected"] = str(rejected)
    feedback["applied_from_truncated_response"] = [edit["path"] for edit in edits]
    feedback["repair"] = ("Files listed in applied_from_truncated_response were complete and are now saved; "
        "files shows their new content, so do not resend them. Return only the remaining edits, "
        "the most important file first. Keep each file concise; if several large files remain, "
        "return one or two per response and continue in the next round.")
    return feedback


def check_signature(feedback) -> tuple:
    """Identify a check result across rounds; empty only when no failure was reported."""
    checks = feedback.get("checks", {}) if isinstance(feedback, dict) else {}
    report = checks.get("e2e") if isinstance(checks.get("e2e"), dict) else checks
    clean = lambda text: re.sub(r"\x1b\[[0-9;]*m", "", text)
    failures = tuple(clean(item.split("Call log:")[0]).strip() for item in report.get("failures", []))
    if failures:
        return failures
    errors = [error.get("message", "") if isinstance(error, dict) else str(error)
        for error in report.get("errors", [])]
    if errors:
        # Global errors (webServer did not start) carry no test failures; the crash
        # output is their cause. Ports, timings and Vite's hashed temp config names
        # change per run, so mask digit-bearing hex runs.
        return ("errors", *(re.sub(r"[0-9a-f]*\d[0-9a-f]*", "#", clean(text)).strip()
            for text in [*errors, report.get("stderr", "")]))
    # Rejections raised before any browser report reached us — a write to a path
    # outside the task's writable set, an unrequested or stale file, a response that
    # could not be read — repeat verbatim while the model resends the same batch.
    # Without a signature here they consumed every remaining round, because only
    # Playwright failures were compared. Mask numbers so a per-round identifier in
    # the message does not read as a changed cause.
    message = feedback.get("error") if isinstance(feedback, dict) else None
    if isinstance(message, str) and message.strip():
        return ("response", *(re.sub(r"\d+", "#", clean(line)).strip()
            for line in message.strip().splitlines() if line.strip()))
    return ()


class AgentExhausted(ValueError):
    """A recoverable task failure with the last real repair feedback.

    `stalled` distinguishes the two ways this ends: the model kept producing the same
    failing check signature, or it used every round while the reported failure changed.
    Only the first is evidence that more rounds would not help; the second means the
    budget was too small for a converging repair.
    """

    def __init__(self, label, turns, feedback, cause=None, stalled=False):
        super().__init__(f"Agent exhausted {turns} rounds for {label}"
            + (" while the acceptance check kept reporting the same failure" if stalled else ""))
        self.turns = turns
        self.feedback = feedback
        self.cause = cause
        self.stalled = stalled


def run_file_agent(model, instructions: str, task: dict, files: FileWorkspace, gate,
        max_turns: int, console, label: str, feedback=None, feedback_filter=None) -> dict:
    """Refresh files and paths; optionally select failure-related files before repair.

    The stage-owned feedback filter may add writable sources/read-only references
    and condense check reports. It cannot change the acceptance gate or its result.
    """
    if max_turns < 1:
        raise ValueError("--max-turns must be positive")
    feedback = [] if feedback is None else [feedback_filter(feedback) if feedback_filter else feedback]
    previous_failure, repeated = None, 0
    for turn in range(1, max_turns + 1):
        console.show(f"{label} | Edit round {turn}/{max_turns}",
            "Generate file edits, then run the stage's compilation and test acceptance checks.")
        response, applied = None, False
        try:
            response = model.generate_json(instructions + "\n\n" + FILE_EDIT_RULES,
                {"task": files.task_state(task), "files": files.state(), "feedback": feedback})
            files.apply(response)
            applied = True
            if files.new_file is not None:
                raise ValueError("Create the target file in the first edit before running acceptance checks")
            console.show(f"{label} | Edit round {turn}/{max_turns}",
                str([edit["path"] for edit in response["edits"]]))
            return {"turns": turn, "checks": gate()}
        except (*RESPONSE_ERRORS, RuntimeError) as error:
            message = str(error)
            console.show(f"{label} | Repair feedback", message)
            rejected = (getattr(error, "feedback", {"error": message}) if applied
                else salvage_truncated(error, files) if isinstance(error, TruncatedOutput)
                else response_feedback(error, response))
            feedback = [feedback_filter(rejected) if feedback_filter else rejected]
            # Compare what the model was told, not the exception's own attribute: a plain
            # rejection such as a write outside the writable set carries none, and an
            # empty signature meant those rounds were never compared at all.
            signature = check_signature(rejected)
            if signature:
                repeated = repeated + 1 if signature == previous_failure else 1
                previous_failure = signature
                if repeated >= REPEAT_LIMIT:
                    raise AgentExhausted(label, turn, feedback, cause=error, stalled=True) from error
            else:
                previous_failure, repeated = None, 0
    raise AgentExhausted(label, max_turns, feedback)
