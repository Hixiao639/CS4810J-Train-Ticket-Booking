"""Real-app browser checks and executable E2E RED/GREEN gates."""

from hashlib import sha256
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from infrastructure.stages.frontend.triggers.e2e_runtime import RUNNER
from infrastructure.stages.frontend.ui.testing import FrontendChecks, parse_playwright_result, require_green, require_red
from infrastructure.shared.project.entrypoints import selected_path


def test_path(rid, output=None):
    """Return a safe, stable E2E spec path for one requirement."""
    chosen = selected_path(output, "e2e_test", rid) if output is not None else None
    if chosen:
        return chosen
    slug = rid if re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", rid) else "requirement-" + sha256(rid.encode()).hexdigest()[:12]
    return f"frontend/tests/e2e/{slug}.spec.ts"


def require_behavioral_red(result):
    """Require observable behavioral assertion failures and reject server, browser, or runtime failures."""
    try:
        require_red(result)
    except ValueError as error:
        raise ValueError(f"Expected behavioral assertion RED, not server/browser/runtime failure: {result}") from error


# Text matching used by the guards below. A string argument to `hasText` or `getByText`
# is a case-insensitive substring match, so one entry's text also matches a longer
# sibling entry that contains it. A regular expression uses `test`, and `exact: true`
# compares the normalized full text; both keep the two entries distinct.
STRING_LITERAL = r'''(?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`[^`$]*`)'''
IDENTIFIER = r"[A-Za-z_$][\w$]*"
REGEX_LITERAL = r"/(?:[^/\\\n]|\\.)+/[a-z]*"
ARGUMENT = r"(?:" + REGEX_LITERAL + r"|" + STRING_LITERAL + "|" + IDENTIFIER + ")"
CONSTANT = re.compile(r"\bconst\s+(" + IDENTIFIER + r")\s*=\s*(" + STRING_LITERAL + r")\s*;")
TEST_BLOCK = re.compile(r"^[ \t]*test\(", re.MULTILINE)
TEXT_MATCH = re.compile(
    r'filter\(\s*\{\s*hasText:\s*(?P<filter>' + ARGUMENT + r')\s*[,}]'
    r"|getByText\(\s*(?P<text>" + ARGUMENT + r')\s*(?P<exact>,\s*\{\s*exact:\s*(?P<flag>true|false)\s*\})?\s*\)')
TEST_ID = re.compile(r'getByTestId\(\s*(' + STRING_LITERAL + r')\s*\)')


def literal(argument):
    """Decode a JavaScript string literal; return None for a regular expression or identifier."""
    if not argument or argument[0] == "/":
        return None
    if argument[0] in "\"'`":
        body = argument[1:-1]
        return body.replace("\\n", "\n").replace('\\"', '"').replace("\\'", "'").replace("\\`", "`")
    return None


def text_claims(source):
    """List the substring text claims one test makes, with subject, value and polarity.

    Only retry assertions that describe list membership are reported: a subject
    `data-testid` filter or a page-wide text lookup, followed by an absence or presence
    assertion. Regular expressions and `exact: true` lookups are dropped because they
    cannot collide on substrings.
    """
    constants = {match.group(1): literal(match.group(2)) for match in CONSTANT.finditer(source)}
    blocks = [match.start() for match in TEST_BLOCK.finditer(source)] + [len(source)]
    claims = []
    for index, (start, end) in enumerate(zip(blocks, blocks[1:])):
        block = source[start:end]
        for match in TEXT_MATCH.finditer(block):
            argument = match.group("filter") if match.group("filter") is not None else match.group("text")
            if (match.group("flag") or "false") == "true":
                continue
            value = literal(argument)
            if value is None:
                value = constants.get(argument)
            if not value:
                continue
            if match.group("filter") is not None:
                found = [*TEST_ID.finditer(block, 0, match.start())]
                subject = literal(found[-1].group(1)) if found else ""
            else:
                subject = "page text"
            if not subject:
                continue
            tail = block[match.end():]
            tail = tail[:tail.index(";")] if ";" in tail else tail
            assertion = re.search(r"\.(not\.)?(toBeVisible|toBeHidden|toHaveCount|toHaveText|toContainText)\s*\(([^)]*)", tail)
            if assertion is None:
                continue
            negated, name, argument = assertion.group(1), assertion.group(2), assertion.group(3).strip()
            # An element must be absent only when the assertion forbids it outright.
            # A text or count assertion on an existing element makes no removal claim.
            absent = (name == "toHaveCount" and not negated and argument == "0") \
                or (name == "toBeVisible" and bool(negated))
            claims.append({"test": index, "subject": subject, "text": value,
                "polarity": "absent" if absent else "present"})
    return claims


def unsatisfiable_assertions(source):
    """Report absence assertions that a presence assertion in the same test makes unreachable.

    Stage 12 generates one requirement's suite and then freezes it while a separate
    agent repairs the application. When an absence claim is already satisfied by a
    longer sibling entry that another assertion requires to stay visible, no application
    edit can converge: the implementation agent spends every round, the requirement
    fails, and the failure is charged to the application. Detect it while the suite is
    still writable.
    """
    claims = text_claims(source)
    problems = []
    for absent in (claim for claim in claims if claim["polarity"] == "absent"):
        for kept in claims:
            if kept["polarity"] != "present" or kept["test"] != absent["test"] \
                    or kept["subject"] != absent["subject"]:
                continue
            if absent["text"].lower() not in kept["text"].lower():
                continue
            problems.append(f"No element on {absent['subject']!r} can have text {absent['text']!r} while "
                f"{kept['text']!r} must stay visible there: Playwright matches filter text as a substring, "
                f"and {kept['text']!r} contains {absent['text']!r}. Give the removed entry a value that no "
                "other asserted text contains, or anchor this assertion with a regular expression such as "
                "/^" + re.escape(absent["text"]) + "/.")
    return sorted(set(problems))


class E2EChecks(FrontendChecks):
    """Real-app Playwright checks with isolated test data."""
    def __init__(self, output, maximum=2):
        """Reuse the ten-minute frontend command timeout and a per-requirement test-count hint."""
        super().__init__(output)
        self.maximum = maximum

    def typecheck(self, files, full_source=True):
        """Compile UI and E2E tests, optionally restricting application sources during test generation."""
        return super().typecheck(files, test_roots=("frontend/tests/ui", "frontend/tests/e2e"),
            source_files=("src/**/*.ts", "src/**/*.tsx") if full_source else ("src/main.tsx",))

    def tests(self, files):
        """Run only selected E2E specs with an owned temporary database, clean it up, ."""
        if not files:
            raise ValueError("Do not run empty E2E suites")
        for relative in files:
            if not (self.output / relative).resolve().is_relative_to(self.output / "frontend/tests/e2e"):
                raise ValueError("Run only the selected E2E test suites")
        # The Node runner creates a child directory here. Python also removes
        # it after timeout/interruption, so test databases never persist.
        with TemporaryDirectory(prefix="arc-e2e-owner-") as temporary:
            env = {**os.environ, "ARC_E2E_TEMP_ROOT": temporary}
            print("Playwright E2E | real backend + isolated database | " + ", ".join(files), flush=True)
            result = self.execute([RUNNER, *files], env=env)
        result = parse_playwright_result(result, include_files=True)
        return result
