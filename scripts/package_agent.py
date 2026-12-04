"""Export only tracked runtime source from a fixed commit; never include local secrets."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import zipfile

# Root files that describe how to install and run the agent.
ROOT_FILES = {"requirements.txt", "pyproject.toml", "uv.lock"}
# The only runtime roots: the entry point and the compiler package.
RUNTIME_ROOTS = ("appgen/",)


def select(names):
    """Keep main.py, the compiler package and install metadata; drop everything else."""
    selected = [n for n in names if n == "main.py" or n in ROOT_FILES or n.startswith(RUNTIME_ROOTS)]
    selected = [n for n in selected if "__pycache__/" not in n and not n.endswith((".pyc", ".pyo"))]
    return sorted(selected)


def package(commit, destination):
    revision = subprocess.check_output(['git', 'rev-parse', commit], text=True).strip()
    names = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', revision], text=True).splitlines()
    selected = select(names)
    assert {'main.py', 'requirements.txt'} <= set(selected)
    # Nothing task-specific, staged, evaluator-related or secret may ride along.
    forbidden_prefixes = ("blueprint/", "appgen/tasks/", "infrastructure/", "input/", "tests/",
                          "scripts/", "reference/", "docs/", "milestones/")
    forbidden = [n for n in selected if n.startswith(forbidden_prefixes) or n == ".env"]
    assert not forbidden, f"forbidden members selected: {forbidden}"
    assert not any(n.endswith("/blueprint.md") for n in selected)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in selected:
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
