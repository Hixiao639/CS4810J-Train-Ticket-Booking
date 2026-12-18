"""Compare Pi implementation checkpoints or six-task Practice runs."""

from argparse import ArgumentParser
import json
from pathlib import Path, PurePosixPath


def load_json(path):
    return json.loads(path.read_text())


def outcomes(report, hashes):
    results = {}

    def visit(suite, titles):
        for spec in suite.get("specs", []):
            path = PurePosixPath(spec["file"])
            # Playwright paths include a random evaluator scratch directory.
            matches = [
                name for name in hashes
                if path.parts[-len(PurePosixPath(name).parts):] == PurePosixPath(name).parts
            ]
            if not matches:
                raise ValueError(f"Playwright report contains a file outside the suite manifest: {path}")
            source = max(matches, key=lambda name: len(PurePosixPath(name).parts))
            for test in spec["tests"]:
                case = (source, spec["line"], spec["column"], *titles, spec["title"], test["projectName"])
                if case in results:
                    raise ValueError(f"Duplicate Playwright case: {case}")
                results[case] = test["status"]
        for child in suite.get("suites", []):
            visit(child, (*titles, child["title"]))

    for suite in report["suites"]:
        visit(suite, ())
    return results


def compare_scores(task, before_dir, after_dir):
    hashes = load_json(before_dir / "suite-sha256.json")
    if hashes != load_json(after_dir / "suite-sha256.json"):
        raise ValueError(f"{task}: test suite hashes differ")
    before = outcomes(load_json(before_dir / "playwright.json"), hashes)
    after = outcomes(load_json(after_dir / "playwright.json"), hashes)
    if not before or before.keys() != after.keys():
        raise ValueError(f"{task}: collected Playwright cases differ or are empty")
    return {
        "task": task,
        "collected": len(before),
        "before_passed": sum(status == "expected" for status in before.values()),
        "after_passed": sum(status == "expected" for status in after.values()),
        "recovered": [case for case in before if before[case] != "expected" and after[case] == "expected"],
        "regressed": [case for case in before if before[case] == "expected" and after[case] != "expected"],
    }


PRACTICE_COUNTS = {
    "12306": 142, "bookstack": 35, "ctrip": 152,
    "keep": 33, "prestashop": 86, "stackoverflow": 67,
}


def compare_practice(baseline, candidate):
    tasks = []
    settings = set()
    for task, expected in PRACTICE_COUNTS.items():
        entry = {"task": task, "catalog_expected": expected}
        try:
            before = baseline / task / "score"
            after = candidate / task / "score"
            delta = compare_scores(task, before, after)
            allowed_counts = (expected, 66) if task == "stackoverflow" else (expected,)
            if delta["collected"] not in allowed_counts:
                raise ValueError(f"Unexpected collection count: {delta['collected']}/{expected}")
            for directory, key in [(before, "before_passed"), (after, "after_passed")]:
                summary = load_json(directory / "summary.json")
                if (summary.get("task") != f"arc-bench-web--{task}"
                    or summary.get("expected") != expected
                    or summary.get("passed") != delta[key]
                    or summary.get("collected") != delta["collected"]
                    or summary.get("stats", {}).get("skipped", 0)
                    or summary.get("error")):
                    raise ValueError(f"Invalid Practice score summary in {directory}")
            generation = load_json(candidate / task / "generation-result.json")
            if (generation.get("task") != task or generation.get("code") != 0
                or generation.get("competition") != "arc-bench-web"
                or generation.get("thinkingLevel") != "high"):
                raise ValueError("Candidate must have a successful High Practice generation")
            config = tuple(generation[key] for key in (
                "imageId", "model", "modelHost", "maxMinutes", "maxOutputTokens",
            ))
            settings.add(config)
            entry.update(delta, generation=generation,
                         score_decreased=delta["after_passed"] < delta["before_passed"])
        except (OSError, ValueError, KeyError) as error:
            entry["error"] = str(error)
        tasks.append(entry)
    passed = sum(task.get("after_passed", 0) for task in tasks)
    collected = sum(task.get("collected", 0) for task in tasks)
    expected = sum(PRACTICE_COUNTS.values())
    complete = all("error" not in task for task in tasks)
    return {
        "tasks": tasks, "passed": passed, "collected": collected, "catalog_expected": expected,
        "comparable": complete, "candidate_settings_match": len(settings) == 1 and complete,
        "ready": complete and len(settings) == 1 and passed * 5 > expected * 4
        and all(not task["score_decreased"] for task in tasks),
    }


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--practice", type=Path, nargs=2, metavar=("BASELINE", "CANDIDATE"))
    parser.add_argument("tasks", type=Path, nargs="*", help="Task directories containing both score reports")
    args = parser.parse_args()
    if args.practice and not args.tasks:
        report = compare_practice(*args.practice)
        print(json.dumps(report, indent=2))
        raise SystemExit(0 if report["ready"] else 1)
    if not args.tasks or args.practice:
        parser.error("provide task directories or --practice BASELINE CANDIDATE")
    print(json.dumps([
        compare_scores(task.name, task / "score-implementation", task / "score")
        for task in args.tasks
    ], indent=2))
