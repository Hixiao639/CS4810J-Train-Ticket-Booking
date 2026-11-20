"""Export only tracked runtime source from a fixed commit; never include local secrets."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import zipfile


def package(commit, destination):
    revision = subprocess.check_output(['git', 'rev-parse', commit], text=True).strip()
    names = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', revision], text=True).splitlines()
    selected = [n for n in names if n.startswith(('infrastructure/', 'blueprint/')) or
                (n.startswith('input/official/arc-bench-web--') and n.endswith('.tests.json')) or
                n == 'scripts/run_official_tests.py' or
                ('/' not in n and (n.endswith('.py') or n in {'requirements.txt', 'pyproject.toml', 'uv.lock'}))]
    assert {'main.py', 'requirements.txt'} <= set(selected)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(selected):
            archive.writestr(name, subprocess.check_output(['git', 'show', f'{revision}:{name}']))
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix('.sha256').write_text(f'{digest}  {destination.name}\n')
    print(f'commit={revision}\nsha256={digest}\nfiles={len(selected)}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit', default='HEAD')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    package(args.commit, args.output)
