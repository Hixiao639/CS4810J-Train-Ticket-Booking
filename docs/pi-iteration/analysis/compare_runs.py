"""Compare two Playwright reports test by test.

Usage: python3 compare_runs.py <baseline playwright.json> <candidate playwright.json>
"""

import json
import sys

from failure_categories import failure_detail, test_results


def outcomes(path):
    return {
        (file.split("/")[-1], title): result
        for file, title, result in test_results(json.load(open(path)))
    }


def main():
    baseline, candidate = outcomes(sys.argv[1]), outcomes(sys.argv[2])
    passed = lambda result: result is not None and result.get("status") == "passed"
    keys = sorted(set(baseline) | set(candidate))
    lost = [key for key in keys if passed(baseline.get(key)) and not passed(candidate.get(key))]
    gained = [key for key in keys if not passed(baseline.get(key)) and passed(candidate.get(key))]
    print(f"baseline {sum(map(passed, baseline.values()))}, candidate {sum(map(passed, candidate.values()))}")
    print(f"lost {len(lost)}, gained {len(gained)}")
    for key in lost:
        first, waiting, _ = failure_detail(candidate[key]) if key in candidate else ("missing", "", "")
        print("- lost", key[0], "|", key[1][:70], "|", (waiting or first)[:160])
    for key in gained:
        print("+ gained", key[0], "|", key[1][:70])


if __name__ == "__main__":
    main()
