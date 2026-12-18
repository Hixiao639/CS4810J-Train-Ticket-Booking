"""Classify failed Playwright tests by the locator or assertion they were waiting on.

Usage: python3 failure_categories.py <playwright.json> [--list]
"""

import collections
import json
import re
import sys

ANSI = re.compile(r"\x1b\[[0-9;]*m")


def test_results(report):
    def walk(suite, file):
        file = suite.get("file", file)
        for spec in suite.get("specs", []):
            for test in spec.get("tests", []):
                results = test.get("results", [])
                if results:
                    yield file, spec["title"], results[-1]
        for child in suite.get("suites", []):
            yield from walk(child, file)

    for suite in report.get("suites", []):
        yield from walk(suite, "")


def failure_detail(result):
    messages = [ANSI.sub("", error.get("message", "")) for error in result.get("errors", [])]
    text = " ".join(messages)
    first = " || ".join(message.split("\n")[0] for message in messages)
    waiting = re.findall(r"waiting for (.{0,160})", text)
    stack = ANSI.sub("", " ".join(error.get("stack", "") or "" for error in result.get("errors", [])))
    location = re.findall(r"(helpers\.ts:\d+|ui\.ts:\d+|REQ-[\w.]+\.spec\.ts:\d+)", stack)
    return first, (waiting[0] if waiting else ""), (location[0] if location else "")


def category(first, waiting):
    key = waiting or first
    return re.sub(r"\d+", "_", key)[:120]


def failures(report):
    for file, title, result in test_results(report):
        if result.get("status") in ("passed", "skipped"):
            continue
        first, waiting, location = failure_detail(result)
        yield {
            "spec": file.split("/")[-1],
            "title": title,
            "status": result.get("status"),
            "category": category(first, waiting),
            "location": location,
            "error": first[:300],
        }


def main():
    report = json.load(open(sys.argv[1]))
    rows = list(failures(report))
    print("failed", len(rows))
    for key, count in collections.Counter(row["category"] for row in rows).most_common(40):
        print(count, key)
    if "--list" in sys.argv:
        for row in rows:
            print("--", row["spec"], "|", row["title"][:80], "|", row["location"], "|", row["error"][:200])


if __name__ == "__main__":
    main()
