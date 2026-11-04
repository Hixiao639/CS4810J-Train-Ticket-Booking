"""Explicit stage-08 continuation of this experiment, not general automatic resume."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from infrastructure.compiler import Compiler
from infrastructure.utils.files import save_json

root = Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser()
parser.add_argument('--from-stage',type=int,default=8,choices=[8,10])
parser.add_argument('--output',default='outputs/bookstack-lite-node22')
options=parser.parse_args()
c = Compiler(root.parent / 'materials/bookstack/arc-bench-lite--bookstack', root / options.output, model_log=True, port=33000)
c.report = json.loads((c.arc_dir / 'compilation.json').read_text())
assert all(c.report['stages'][name]['status'] == 'GREEN' for name in (
    '00_project_initialization', '01_explore_requirement', '02_build_db_schema',
    '03_infer_db_obligations', '04_check_db_obligations', '05_implement_db',
    '06_design_backend_apis', '07_check_backend_apis'))
c.report['continuation'] = 'Manual Node 22 continuation after Node 26 dependency failure; upstream artifacts copied unchanged.'
c.report['status'] = 'RUNNING'
if options.from_stage == 8:
    c.report['stages'].pop('08_implement_backend_tdd', None)
save_json(c.arc_dir / 'compilation.json', c.report)
for module, function, args in [
    ('08_implement_backend_tdd', 'implement_backend_tdd', (c.arc_dir,)),
    ('09_design_ui', 'design_frontend_ui', (c.input_dir, c.arc_dir)),
    ('10_implement_ui', 'implement_frontend_ui', (c.input_dir, c.arc_dir)),
    ('11_design_frontend_triggers', 'design_frontend_triggers', (c.input_dir, c.arc_dir)),
    ('12_implement_frontend_tdd', 'implement_frontend_triggers', (c.input_dir, c.arc_dir)),
]:
    if int(module[:2]) >= options.from_stage:
        c._run(module, function, *args)
c.report['status'] = 'COMPLETED_WITH_FAILURES' if any(x['status'] in {'FAILED','COMPLETED_WITH_FAILURES'} for x in c.report['stages'].values()) else 'GREEN'
save_json(c.arc_dir / 'compilation.json', c.report)
raise SystemExit(0 if c.report['status'] == 'GREEN' else 1)
