"""Continue only stage 12 with the approved additional window and recorded usage."""
import json
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from infrastructure.compiler import Compiler
from infrastructure.stages.backend.runtime import sync_implementations
from infrastructure.utils.files import save_json
root=Path(__file__).resolve().parents[2];out=root/'outputs/bookstack-lite-continued-20261105'
records=out/'model_calls.jsonl';events=[json.loads(x) for x in records.read_text().splitlines()];requests=[x for x in events if x['event']=='request'];responses=[x for x in events if x['event']=='response'];returned={x['call_id'] for x in responses}
tokens=sum((x['response'].get('usage') or {}).get('total_tokens',0) for x in responses)
reserve=sum(len(json.dumps(x['arguments']['messages'],ensure_ascii=False).encode())+int(x['arguments'].get('max_completion_tokens',8192)) for x in requests if x['call_id'] not in returned)
os.environ.update(MODEL_REASONING='none',MAX_OUTPUT_TOKENS='8192',MODEL_INITIAL_CALLS=str(len(requests)),MODEL_INITIAL_TOKENS=str(tokens+reserve),MODEL_MAX_CALLS='50',MODEL_MAX_TOTAL_TOKENS='1000000')
print(json.dumps({'window_calls':len(requests),'window_returned_tokens':tokens,'reserve':reserve}),flush=True)
c=Compiler(root.parent/'materials/bookstack/arc-bench-lite--bookstack',out,model_log=True,port=33000);c.report=json.loads((c.arc_dir/'compilation.json').read_text());assert c.report['stages']['10_implement_ui']['status']=='GREEN';assert c.report['stages']['11_design_frontend_triggers']['status']=='GREEN'
sync_implementations(out,json.loads((c.arc_dir/'backend_apis.json').read_text())['apis'])
c.report['status']='RUNNING';save_json(c.arc_dir/'compilation.json',c.report)
c._run('12_implement_frontend_tdd','implement_frontend_triggers',c.input_dir,c.arc_dir,max_turns=3,max_tests=2,reuse_tests=True)
c.report['status']='COMPLETED_WITH_FAILURES' if any(v['status'] in {'FAILED','INTERRUPTED','COMPLETED_WITH_FAILURES'} for v in c.report['stages'].values()) else 'GREEN';save_json(c.arc_dir/'compilation.json',c.report)
raise SystemExit(c.report['status']!='GREEN')
