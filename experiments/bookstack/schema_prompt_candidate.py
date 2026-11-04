"""Single-factor stage-02 prompt experiment; acceptance logic remains unchanged."""
import importlib
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from infrastructure.compiler import Compiler

root = Path(__file__).resolve().parents[2]
c = Compiler(root.parent / 'materials/bookstack/arc-bench-lite--bookstack', root / 'outputs/bookstack-lite-schema-prompt', model_log=True, port=33002)
module = importlib.import_module('02_build_db_schema')
module.INSTRUCTIONS += '\nEvery response MUST include both top-level keys: entities and related_fields. Even when entities={} or no fields change, related_fields must be present as an array of qualified existing fields relevant to this requirement (or [] when none). Before responding verify these two top-level keys are present.\n'
c._run('02_build_db_schema', 'build_db_schema', c.arc_dir)
