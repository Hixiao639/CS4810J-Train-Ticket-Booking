"""Export compact local evaluation results from the pi-lite evidence directory.

Writes index.csv (one row per evaluated run/task/score directory), failures/*.tsv (each failed test
with its locator category), categories.csv (failure counts by category) and copies small analysis
files such as review-delta.json. Generated applications and Playwright traces are not copied.

Usage: python3 export_local_results.py <pi-lite root> <output directory>
"""

import collections
import csv
import json
import pathlib
import shutil
import sys

from failure_categories import failures


def main():
    root, output = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    runs = root / "runs"
    (output / "failures").mkdir(parents=True, exist_ok=True)
    index_rows, category_rows = [], []
    for report in sorted(runs.rglob("playwright.json")):
        if "node_modules" in report.parts:
            continue
        score = report.parent
        relative = score.relative_to(runs)
        parts = relative.parts
        run = parts[0]
        task = parts[1] if len(parts) > 2 else ""
        summary_path = score / "summary.json"
        summary = json.loads(summary_path.read_text()) if summary_path.is_file() else {}
        try:
            data = json.loads(report.read_text())
        except (json.JSONDecodeError, UnicodeDecodeError):
            index_rows.append({"run": run, "task": task, "score_dir": score.name, "error": "unreadable report"})
            continue
        stats = data.get("stats", {})
        rows = list(failures(data))
        generation = score.parent / "generation-result.json"
        generation_data = json.loads(generation.read_text()) if generation.is_file() else {}
        index_rows.append({
            "run": run,
            "task": task,
            "score_dir": score.name,
            "passed": stats.get("expected"),
            "failed": stats.get("unexpected"),
            "flaky": stats.get("flaky"),
            "skipped": stats.get("skipped"),
            "catalog_expected": summary.get("expected"),
            "evaluator_clock": summary.get("evaluator_clock") or "",
            "error": summary.get("error", ""),
            "generation_seconds": generation_data.get("durationSeconds") or generation_data.get("duration_seconds") or "",
        })
        name = "__".join(relative.parts)
        with (output / "failures" / f"{name}.tsv").open("w", newline="") as handle:
            writer = csv.DictWriter(handle, ["spec", "title", "status", "category", "location", "error"], delimiter="\t")
            writer.writeheader()
            writer.writerows(rows)
        for key, count in collections.Counter(row["category"] for row in rows).most_common():
            category_rows.append({"run": run, "task": task, "score_dir": score.name, "count": count, "category": key})
    fields = ["run", "task", "score_dir", "passed", "failed", "flaky", "skipped", "catalog_expected", "evaluator_clock", "error", "generation_seconds"]
    with (output / "index.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        writer.writerows(index_rows)
    with (output / "categories.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, ["run", "task", "score_dir", "count", "category"])
        writer.writeheader()
        writer.writerows(category_rows)
    for name in ("review-delta.json", "suite-collection.json"):
        for path in runs.rglob(name):
            if "node_modules" in path.parts or path.stat().st_size > 2_000_000:
                continue
            target = output / "extra" / path.relative_to(runs)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    print(f"{len(index_rows)} score directories exported to {output}")


if __name__ == "__main__":
    main()
