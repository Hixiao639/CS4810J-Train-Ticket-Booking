"""Check whether the quoted role names in a task's requirements appear in the generated source.

The requirements quote controls as "Name"(role=...). Names that never appear in the frontend
or backend source are reported; dynamic names built at runtime show up as false positives.

Usage: python3 contract_coverage.py <generated app directory containing requirements/, frontend/, backend/>
"""

import pathlib
import re
import sys

SOURCE_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".html", ".vue", ".json", ".mjs", ".cjs"}


def main():
    app = pathlib.Path(sys.argv[1])
    requirements = (app / "requirements" / "requirements.yaml").read_text()
    names = {name for name in re.findall(r'"([^"\n]{2,60})"\(role=[a-z]+\)', requirements) if "{" not in name}
    source = []
    for part in ("frontend", "backend"):
        for path in (app / part).rglob("*"):
            if path.is_file() and path.suffix in SOURCE_SUFFIXES and not {"node_modules", "dist"} & set(path.parts):
                source.append(path.read_text(errors="ignore"))
    text = "".join(source)
    missing = sorted(name for name in names if name not in text and name.replace("\\", "") not in text)
    print(f"{app}: {len(names) - len(missing)}/{len(names)} quoted names present")
    for name in missing:
        print("  missing:", name)


if __name__ == "__main__":
    main()
