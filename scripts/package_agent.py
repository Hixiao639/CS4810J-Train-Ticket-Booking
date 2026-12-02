"""Export only tracked runtime source from a fixed commit; never include local secrets."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import zipfile

# Hand-written blueprint directories that must never ship in the agent package. Their
# content is derived at runtime instead, so shipping them would leak task specifics.
EXCLUDED_TASK_DIRS = {"github", "sheet"}


def package(commit, destination):
    revision = subprocess.check_output(['git', 'rev-parse', commit], text=True).strip()
    names = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', revision], text=True).splitlines()
    selected = [n for n in names if (n.startswith(("infrastructure/", "blueprint/"))
                    and n != "blueprint/check.py") or
                ("/" not in n and (n.endswith(".py") or n in {"requirements.txt", "pyproject.toml", "uv.lock"}))]
    # Drop any excluded task directories defensively, even if a stray commit reintroduces one.
    excluded_prefixes = tuple(f"blueprint/tasks/{name}/" for name in sorted(EXCLUDED_TASK_DIRS))
    selected = [n for n in selected if not n.startswith(excluded_prefixes)]
    assert {'main.py', 'requirements.txt'} <= set(selected)
    # Assert the blueprint/tasks directory holds exactly the six remaining tasks.
    task_dirs = sorted({n.split("/")[2] for n in selected if n.startswith("blueprint/tasks/")})
    assert len(task_dirs) == 6, f"expected 6 blueprint/tasks directories, got {task_dirs}"
    assert not (set(task_dirs) & EXCLUDED_TASK_DIRS), f"excluded task directories present: {set(task_dirs) & EXCLUDED_TASK_DIRS}"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(selected):
            archive.writestr(name, subprocess.check_output(['git', 'show', f'{revision}:{name}']))
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix('.sha256').write_text(f'{digest}  {destination.name}\n')
    print(f'commit={revision}\nsha256={digest}\nfiles={len(selected)}\ntasks={task_dirs}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit', default='HEAD')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    package(args.commit, args.output)
