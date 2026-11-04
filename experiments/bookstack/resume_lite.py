"""Account for all recorded attempts, then explicitly rerun remaining stages."""
import json
import os
from pathlib import Path
import runpy
import sys
root=Path(__file__).resolve().parents[2]
names=['bookstack-lite-node22','bookstack-lite-output16384','bookstack-lite-reasoning-off','bookstack-lite-list-aware']
calls=41;tokens=168693;reserve=0
for name in names:
    path=root/'outputs'/name/'model_calls.jsonl'
    if not path.exists():continue
    events=[json.loads(line) for line in path.read_text().splitlines()]
    returned={x['call_id'] for x in events if x['event']=='response'}
    requests=[x for x in events if x['event']=='request']
    calls+=len(requests)
    tokens+=sum((x['response'].get('usage') or {}).get('total_tokens',0) for x in events if x['event']=='response')
    for request in requests:
        if request['call_id'] not in returned:
            reserve+=len(json.dumps(request['arguments']['messages'],ensure_ascii=False).encode())+int(request['arguments'].get('max_completion_tokens',8192))
print(json.dumps({'known_calls':calls,'known_returned_tokens':tokens,'unknown_usage_reserve':reserve},indent=2),flush=True)
os.environ.update(MODEL_INITIAL_CALLS=str(calls),MODEL_INITIAL_TOKENS=str(tokens+reserve),MODEL_MAX_CALLS='200',MODEL_MAX_TOTAL_TOKENS='2000000',MODEL_REASONING='none',MAX_OUTPUT_TOKENS='8192')
sys.argv=['continue_after_environment_check.py','--from-stage','10','--output','outputs/bookstack-lite-list-aware']
runpy.run_path(str(root/'experiments/bookstack/continue_after_environment_check.py'),run_name='__main__')
