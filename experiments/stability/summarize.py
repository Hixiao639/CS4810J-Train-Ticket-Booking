"""Summarize repeated front-half runs: per-run repairs and cost, per-task cross-run variance."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

HEADER = re.compile(r"^--- Stage (\d+) \| [^|]+ \| (.+?) \| Repair feedback \(full content\) ---$")
PROPOSAL = re.compile(r"^(.*?) \| Model proposal (\d+)/\d+")


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def repairs(log_path):
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines() if log_path.exists() else []
    found = []
    for index, line in enumerate(lines):
        match = HEADER.match(line)
        if not match:
            continue
        if index + 1 < len(lines) and not lines[index + 1].startswith("{"):
            found.append({"stage": match.group(1), "label": match.group(2), "error_type": "text",
                "error": lines[index + 1][:240], "detail_keys": []})
            continue
        body = []
        for following in lines[index + 1:]:
            body.append(following)
            if following == "}":
                break
        try:
            feedback = json.loads("\n".join(body))
        except ValueError:
            feedback = {}
        details = feedback.get("details") or {}
        found.append({"stage": match.group(1), "label": match.group(2),
            "error_type": feedback.get("error_type", "?"), "error": feedback.get("error", "")[:240],
            "detail_keys": sorted(details) if isinstance(details, dict) else []})
    return found


def reasoning_fallbacks(log):
    """Count retries without reasoning; main.py runs log them only to compiler.log."""
    if not log.exists():
        return 0
    return log.read_text(errors="replace").count("retrying once with reasoning disabled")


def run_summary(out):
    arc = out / ".arc"
    report = load(arc / "compilation.json") or {}
    calls, tokens, attempts = Counter(), Counter(), defaultdict(int)
    events = [json.loads(line) for line in (out / "model_calls.jsonl").read_text().splitlines()] \
        if (out / "model_calls.jsonl").exists() else []
    for event in events:
        stage = event.get("stage", "?").split(" |")[0]
        if event["event"] == "request":
            calls[stage] += 1
            match = PROPOSAL.match(event.get("activity", ""))
            if match:
                attempts[(stage, match.group(1))] = max(attempts[(stage, match.group(1))], int(match.group(2)))
        elif event["event"] == "response":
            tokens[stage] += ((event.get("response") or {}).get("usage") or {}).get("total_tokens", 0)
    failed = [name for name, value in report.get("stages", {}).items() if value["status"] != "GREEN"]
    return {"run": out.name, "status": report.get("status", "MISSING"), "failed_stage": failed[0] if failed else None,
        "error": report.get("stages", {}).get(failed[0], {}).get("error", "")[:300] if failed else "",
        "calls": dict(calls), "tokens": dict(tokens), "total_calls": sum(calls.values()),
        "total_tokens": sum(tokens.values()),
        "multi_attempt": {f"{stage} | {label}": n for (stage, label), n in sorted(attempts.items()) if n > 1},
        "repairs": repairs(out / "compiler.log"),
        "reasoning_fallbacks": reasoning_fallbacks(out / "compiler.log"),
        "schema": load(arc / "db_schema.json"), "obligations": load(arc / "db_obligations.json"),
        "apis": load(arc / "backend_apis.json")}


def task_variance(runs):
    """Count distinct per-requirement records across runs; 1 means every run agreed."""
    schemas = [r["schema"] for r in runs if r["schema"]]
    obligations = [r["obligations"] for r in runs if r["obligations"]]
    apis = [r["apis"] for r in runs if r["apis"]]
    result = {"schema_entity_sets": len({tuple(sorted(s["entities"])) for s in schemas}),
        "schema_field_sets": len({tuple(sorted(f"{e}.{f}" for e, v in s["entities"].items() for f in v["fields"]))
            for s in schemas}), "requirements": {}}
    leaves = sorted({rid for o in obligations for rid, rec in o["requirements"].items() if rec["read"] or rec["write"]})
    for rid in leaves:
        records = [json.dumps(o["requirements"].get(rid), sort_keys=True) for o in obligations]
        writes = [tuple(o["requirements"].get(rid, {}).get("write", [])) for o in obligations]
        bound = [len(a["requirements"].get(rid, [])) for a in apis]
        result["requirements"][rid] = {"distinct_obligations": len(set(records)),
            "distinct_writes": len(set(writes)), "write_counts": [len(w) for w in writes], "api_counts": bound}
    result["api_totals"] = [len(a["apis"]) for a in apis]
    return result


def main():
    root = Path(sys.argv[1])
    tasks = defaultdict(list)
    for out in sorted(p for p in root.iterdir() if p.is_dir()):
        tasks[out.name.rsplit("-r", 1)[0]].append(run_summary(out))
    summary = {}
    for task, runs in tasks.items():
        summary[task] = {"runs": [{k: v for k, v in r.items() if k not in {"schema", "obligations", "apis"}}
            for r in runs], "variance": task_variance(runs)}
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
