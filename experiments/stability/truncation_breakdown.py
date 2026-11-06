"""Split finish_reason=length responses into reasoning tokens and visible content.

Usage: python truncation_breakdown.py <run dir> [...]
Reads model_calls.jsonl when present; otherwise reads the usage lines of compiler.log
(full main.py runs) and counts responses whose output reached the configured cap.
"""
import json
import re
import sys
from pathlib import Path


def from_calls(path):
    for line in path.open():
        event = json.loads(line)
        if event.get("event") != "response":
            continue
        response = event.get("response") or {}
        choice = (response.get("choices") or [{}])[0]
        if choice.get("finish_reason") != "length":
            continue
        usage = response.get("usage") or {}
        reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
        stage = re.match(r"Stage (\d+)", event.get("stage", ""))
        yield (stage.group(1) if stage else "?", reasoning, usage.get("completion_tokens", 0) - reasoning,
               event.get("activity", "")[:50])


def from_log(path, cap):
    stage = "?"
    for line in path.open():
        found = re.search(r"Stage (\d\d)", line)
        if found:
            stage = found.group(1)
        found = re.search(r"Reasoning tokens: ([\d,]+) \| Non-reasoning output: ([\d,]+)", line)
        if found:
            reasoning, content = (int(value.replace(",", "")) for value in found.groups())
            if reasoning + content >= cap - 100:
                yield stage, reasoning, content, ""


def main():
    rows = []
    for argument in sys.argv[1:]:
        run = Path(argument)
        calls = run / "model_calls.jsonl"
        source = from_calls(calls) if calls.exists() else from_log(run / "compiler.log", 8192)
        rows += [(run.name, *row) for row in source]
    for row in rows:
        print(*row, sep="\t")
    total = len(rows)
    empty = sum(1 for row in rows if row[3] <= 20)
    dominant = sum(1 for row in rows if row[2] >= 0.8 * (row[2] + row[3]))
    print(f"truncated={total} empty_content={empty} reasoning>=80%={dominant}")


if __name__ == "__main__":
    main()
