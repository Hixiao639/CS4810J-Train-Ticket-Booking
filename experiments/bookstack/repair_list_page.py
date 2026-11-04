"""Bounded local repair against corrected collection assertions; not full Lite evaluation."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from infrastructure.shared.agent.context import SourceFiles
from infrastructure.shared.agent.loop import run_file_agent
from infrastructure.shared.models.text import TextModel
from infrastructure.stages.frontend.ui.implementation import INSTRUCTIONS
from infrastructure.stages.frontend.ui.runtime import sync_pages
from infrastructure.stages.frontend.ui.testing import FrontendChecks, require_green
from infrastructure.utils.presentation.console import DemoConsole
from infrastructure.utils.presentation.logging import console_log

root=Path(__file__).resolve().parents[2];output=root/'outputs/bookstack-lite-list-aware';design=json.loads((output/'.arc/ui_design.json').read_text())
events=[json.loads(x) for x in (root/'outputs/bookstack-lite-reasoning-off/model_calls.jsonl').read_text().splitlines()]
request=next(x for x in events if x['event']=='request' and 'UI 2/9 books' in x['activity'])
task=json.loads(request['arguments']['messages'][-1]['content'])['task'];task.pop('new_file',None)
selection=SourceFiles(output,design);workspace=selection.workspace(target=('page','books'),references=['frontend/src/ui-runtime.ts','frontend/tests/ui/books.spec.ts','frontend/package.json','frontend/tsconfig.json'])
checks=FrontendChecks(output);files=['frontend/tests/ui/home.spec.ts','frontend/tests/ui/books.spec.ts']
def gate():
    sync_pages(output,design)
    result={'typecheck':checks.typecheck(files),'tests':checks.tests(files)}
    if result['typecheck']['returncode']:raise ValueError(result['typecheck']['output'])
    require_green(result['tests']);return result
with console_log(output,stage='list-aware-local-repair',model_log=True,debug_model_io=True):
    try:
        result=run_file_agent(TextModel(),INSTRUCTIONS,task,workspace,gate,2,DemoConsole(),'List-aware page repair',feedback=json.loads((output/'list-aware-comparison.json').read_text()),feedback_filter=lambda x:selection.feedback(workspace,x))
        result['status']='GREEN';result['build']=checks.build()
    except Exception as error:
        result={'status':'FAILED','error':str(error)}
(output/'local-repair-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False,indent=2))
