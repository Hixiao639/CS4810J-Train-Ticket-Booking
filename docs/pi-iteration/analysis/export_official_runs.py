"""Export the team's official ARC-Bench runs and submissions to CSV.

Reads a Netscape cookie file for authentication and writes only run metadata and scores.

Usage: python3 export_official_runs.py <cookie file> <output directory>
"""

import csv
import http.cookiejar
import json
import pathlib
import sys
import urllib.request

BASE = "https://arc-bench.com"
RUN_FIELDS = [
    "id", "submission_id", "display_name", "requirement_id", "status", "passed_count", "failed_count",
    "test_pass_rate", "token_cost_usd", "token_cost_currency", "token_count", "run_duration_seconds",
    "created_at", "started_at", "finished_at", "failure_reason", "original_filename",
]
SUBMISSION_FIELDS = ["id", "display_name", "original_filename", "competition_id", "runtime", "created_at"]


def fetch(opener, path):
    with opener.open(BASE + path, timeout=60) as response:
        return json.load(response)


def write(path, fields, rows):
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main():
    jar = http.cookiejar.MozillaCookieJar(sys.argv[1])
    jar.load(ignore_discard=True, ignore_expires=True)
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    output = pathlib.Path(sys.argv[2])
    output.mkdir(parents=True, exist_ok=True)
    runs = fetch(opener, "/api/runs?include_team=true")
    submissions = fetch(opener, "/api/submissions")
    submissions = submissions if isinstance(submissions, list) else submissions.get("submissions", [])
    names = {submission["id"]: submission.get("display_name") for submission in submissions}
    for run in runs:
        run.setdefault("display_name", names.get(run.get("submission_id")))
    write(output / "official-runs.csv", RUN_FIELDS, sorted(runs, key=lambda run: run.get("created_at") or ""))
    write(output / "official-submissions.csv", SUBMISSION_FIELDS, sorted(submissions, key=lambda item: item.get("created_at") or ""))
    print(f"{len(runs)} runs and {len(submissions)} submissions exported")


if __name__ == "__main__":
    main()
