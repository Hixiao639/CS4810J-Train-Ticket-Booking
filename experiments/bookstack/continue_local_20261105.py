"""Explicit continuation using unchanged schema/UI/trigger design and a new approved window."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from infrastructure.compiler import Compiler
from infrastructure.utils.files import save_json
root=Path(__file__).resolve().parents[2]
out=root/'outputs/bookstack-lite-continued-20261105'
c=Compiler(root.parent/'materials/bookstack/arc-bench-lite--bookstack',out,model_log=True,port=33000)
c.report=json.loads((c.arc_dir/'compilation.json').read_text())
assert c.report['stages']['11_design_frontend_triggers']['status']=='GREEN'
c.report['status']='RUNNING'
c.report['continuation']='2026-11-05: approved additional 1M tokens / 50 calls; reuse unchanged stage-11 design; old snapshot preserved.'
save_json(c.arc_dir/'compilation.json',c.report)
c._run('10_implement_ui','implement_frontend_ui',c.input_dir,c.arc_dir,max_turns=3)
c._run('12_implement_frontend_tdd','implement_frontend_triggers',c.input_dir,c.arc_dir,max_turns=3,max_tests=2)
c.report['status']='COMPLETED_WITH_FAILURES' if any(x['status'] in {'FAILED','COMPLETED_WITH_FAILURES','INTERRUPTED'} for x in c.report['stages'].values()) else 'GREEN'
save_json(c.arc_dir/'compilation.json',c.report)
raise SystemExit(c.report['status']!='GREEN')
