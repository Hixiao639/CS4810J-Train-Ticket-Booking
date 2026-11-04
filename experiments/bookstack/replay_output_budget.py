"""Replay one exact failed UI request with only the output ceiling changed."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from infrastructure.shared.models.text import TextModel, read_json_object
from infrastructure.shared.agent.files import FileWorkspace
from infrastructure.stages.frontend.ui.runtime import sync_pages
from infrastructure.stages.frontend.ui.testing import FrontendChecks
from infrastructure.utils.presentation.logging import console_log

root = Path(__file__).resolve().parents[2]
source = root / 'outputs/bookstack-lite-node22'
parser=argparse.ArgumentParser()
parser.add_argument('--reasoning-off',action='store_true')
options=parser.parse_args()
output = root / ('outputs/bookstack-lite-reasoning-off' if options.reasoning_off else 'outputs/bookstack-lite-output16384')
events = [json.loads(x) for x in (source/'model_calls.jsonl').read_text().splitlines()]
responses = [x for x in events if x['event']=='response']
failed = [x for x in responses if 'UI 2/9 books' in x['activity'] and x['response']['choices'][0]['finish_reason']=='length'][-1]
request = next(x for x in events if x['event']=='request' and x['call_id']==failed['call_id'])
arguments = request['arguments']
payload = json.loads(arguments['messages'][-1]['content'])
shutil.copytree(source, output, ignore=shutil.ignore_patterns('node_modules','model_calls.jsonl','compiler.log','model_logs'))
(output/'node_modules').symlink_to(source/'node_modules', target_is_directory=True)
for name, item in payload['files'].items():
    p = output/name
    if item['content'] is not None:
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(item['content'])
new = payload['task'].get('new_file')
workspace = FileWorkspace(output,[k for k,v in payload['files'].items() if v['writable']], [k for k,v in payload['files'].items() if not v['writable']], new_file=(new['kind'],new['target']) if new else None)
assert workspace.state()==payload['files']
known = 168693 + sum((x['response'].get('usage') or {}).get('total_tokens',0) for x in responses)
# Interrupted request has no usage envelope; reserve its input plus the output ceiling.
missing = len([x for x in events if x['event']=='request'])-len(responses)
reserve = missing * (len(arguments['messages'][-1]['content'].encode()) + 8192)
prior = json.loads((root/'outputs/bookstack-lite-output16384/comparison.json').read_text()) if options.reasoning_off else {}
known += (prior.get('usage') or {}).get('total_tokens',0)
os.environ.update(MODEL_INITIAL_CALLS=str(41+len([x for x in events if x['event']=='request'])+bool(prior)), MODEL_INITIAL_TOKENS=str(known+reserve), MODEL_MAX_CALLS='200',MODEL_MAX_TOTAL_TOKENS='1000000')
result = {'baseline_call_id':failed['call_id'],'baseline_finish_reason':'length','baseline_usage':failed['response']['usage'],'known_cumulative_tokens_before':known,'unknown_usage_reserved_tokens':reserve,'only_changed_request_field':'max_completion_tokens: 8192 -> 16384'}
with console_log(output,stage='output-budget-replay',model_log=True,debug_model_io=True):
    model=TextModel(); model.max_output_tokens=8192 if options.reasoning_off else 16384
    if options.reasoning_off:
        arguments.pop('reasoning_effort',None)
        arguments['extra_body']={'thinking':{'type':'disabled'}}
        result['only_changed_request_field']='thinking enabled / reasoning_effort low -> thinking disabled; output cap remains 8192'
    response=model._request(**arguments)
    result['finish_reason']=response.choices[0].finish_reason; result['usage']=response.model_dump(mode='json').get('usage')
    if result['finish_reason']!='length':
        workspace.apply(read_json_object(response.choices[0].message.content))
        design=json.loads((output/'.arc/ui_design.json').read_text()); sync_pages(output,design)
        checks=FrontendChecks(output);files=['frontend/tests/ui/home.spec.ts','frontend/tests/ui/books.spec.ts']
        result['typecheck']=checks.typecheck(files)
        result['tests']=checks.tests(files)
        result['build']=checks.build()
(output/'comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,ensure_ascii=False,indent=2))
