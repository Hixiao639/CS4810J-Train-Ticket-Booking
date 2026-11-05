"""Replay automatic truncation salvage on the saved finish_reason=length response.

Usage: truncation_salvage_replay.py <model_calls.jsonl> <recovered-edit-provenance.json> <result.json>
Compares salvaged edits with the hashes of the files recovered manually; no model calls.
"""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from infrastructure.shared.agent.loop import complete_edits  # noqa: E402

calls, provenance, result_path = (Path(arg) for arg in sys.argv[1:4])
manual = json.loads(provenance.read_text())
content = next(record["response"]["choices"][0]["message"]["content"]
    for record in map(json.loads, calls.read_text().splitlines())
    if record.get("call_id") == manual["call_id"] and record.get("event") == "response")
salvaged = {edit["path"]: sha256(edit["content"].encode()).hexdigest() for edit in complete_edits(content)}
result = {"call_id": manual["call_id"], "response_characters": len(content),
    "paths_in_response": re.findall(r'"path":"([^"]+)"', content), "salvaged": salvaged,
    "matches_manual_recovery": salvaged == manual["complete_files"]}
result_path.write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
