"""No-model full verification of the continued application; persist each check immediately."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from infrastructure.stages.frontend.triggers.testing import E2EChecks
from infrastructure.stages.frontend.ui.testing import FrontendChecks, existence_suite
from infrastructure.stages.backend.testing import BackendChecks
root=Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path)
options=parser.parse_args();p=options.output.resolve() if options.output else root/'outputs/bookstack-lite-continued-20261105';r=p/'.arc'
ui=json.loads((r/'ui_design.json').read_text());rep=json.loads((r/'frontend_e2e.json').read_text());files=[v['test_path'] for v in rep['requirements'].values() if 'test_path' in v]
for pid in ui['pages']:(p/'frontend/tests/ui'/f'{pid}.spec.ts').write_text(existence_suite(ui,pid))
ufiles=['frontend/tests/ui/'+pid+'.spec.ts' for pid in ui['pages']];bfiles=[str(x.relative_to(p)) for x in sorted((p/'backend/tests').glob('*.test.ts'))]
e=E2EChecks(p);u=FrontendChecks(p);b=BackendChecks(p);result={}
for name,check in [('typecheck',lambda:e.typecheck(files)),('e2e',lambda:e.tests(files)),('ui',lambda:u.tests(ufiles)),('backend_typecheck',lambda:b.typecheck(bfiles)),('backend_tests',lambda:b.tests(bfiles)),('build',u.build)]:
    result[name]=check();(p/'verified-local-result.json').write_text(json.dumps(result,indent=2))
    print(name,{k:v for k,v in result[name].items() if k in ['returncode','passed','failed','pass','fail','tests','errors']},flush=True)
raise SystemExit(any(x['returncode'] for x in result.values()))
