"""Outer Harness primitives for the application compiler.

Provides deterministic context construction, TypeScript AST contract projection,
zero-token SQLite/contract gates, surgical SEARCH/REPLACE patch application,
and provider circuit-breaking.
"""

from __future__ import annotations

import json
from pathlib import Path
import posixpath
import re
import subprocess

TEMPLATE_OWNED = {
    "backend/src/server.ts",
    "frontend/src/main.tsx",
    "frontend/src/router.tsx",
    "frontend/src/http.ts",
}

UNIFIED_SYSTEM_RULES = (
    "You implement and maintain source files of a web application strictly as specified by its plan.\n"
    "Follow the plan's identifiers, ARIA roles, accessible names, routes, SQLite schema and API shapes exactly.\n"
    "TypeScript is strict; import local modules with relative paths (backend imports end in .js, frontend imports have no extension).\n"
    "Use only react, react-dom, express, better-sqlite3 and Node built-ins. Never edit template-owned files: "
    + ", ".join(sorted(TEMPLATE_OWNED))
    + ".\nFollow the output format at the end of the user prompt with no surrounding prose."
)

GEN_FOOTER = (
    "Output only the complete file content inside a single fenced code block. "
    "Do not include prose or explanations outside the code fence."
)

PATCH_FOOTER = (
    "Reply with one or more surgical patch blocks for changed files only:\n"
    "=== PATCH: <relative path> ===\n"
    "<<<<<<< SEARCH\n"
    "<exact existing lines>\n"
    "=======\n"
    "<replacement lines>\n"
    ">>>>>>> REPLACE\n"
    "Keep untouched lines unchanged. Only if a file requires a near-complete rewrite, "
    "you may use `=== FILE: <relative path> ===` followed by a single fenced code block."
)

FULL_REPAIR_FOOTER = (
    "Reply with one or more blocks for changed files only, each starting with "
    "`=== FILE: <relative path> ===` followed by the complete new file content in a single fenced code block."
)


def lane1_prefix(shared: str) -> str:
    """Sacred Lane-1 byte prefix shared across generation, retry, and repair."""
    return f"# Application plan (shared context)\n{shared}\n\n"


def build_generation_prompt(
    shared: str,
    section_path: str,
    section_body: str,
    dependency_blocks: list[str],
    *,
    compact: bool = False,
) -> tuple[str, str]:
    """Assemble (system, user) for file generation with Sacred Lane-1 prefix."""
    lane1 = lane1_prefix(shared)
    context = "\n\n".join(dependency_blocks) or "(none)"
    lane2 = (
        f"# File to write: {section_path}\n{section_body}\n\n"
        f"# Dependencies and their contracts\n{context}\n\n"
    )
    retry_notice = (
        "IMPORTANT RETRY NOTICE: The previous reply was incomplete or had invalid syntax. "
        "Keep the implementation concise, return a complete valid file, and treat dependency contracts as exact.\n\n"
        if compact
        else ""
    )
    lane3 = f"{retry_notice}# Output format\n{GEN_FOOTER}\nWrite {section_path} now."
    return UNIFIED_SYSTEM_RULES, lane1 + lane2 + lane3


def build_repair_prompt(
    shared: str,
    problem: str,
    editable_sections: list[tuple[str, str, str]],
    dependency_contracts: dict[str, str],
    editable_depends: dict[str, list[str]],
    *,
    prompt_chars: int = 90000,
    use_patch: bool = False,
    omit_content: bool = False,
) -> tuple[str, str, dict[str, str]]:
    """Assemble (system, user, included_editable) for repair.

    Preserves the exact Lane-1 byte prefix whenever prompt_chars comfortably fits
    shared context; falls back to strict cap-first packing under tiny test budgets.

    `omit_content` regenerates a file from its plan alone: a file whose current
    source is too large to include can still be rewritten whole, so a large
    `api.ts` no longer stalls repair at `no-editable-file-fits-prompt`.
    """
    system = UNIFIED_SYSTEM_RULES
    budget = max(0, prompt_chars - len(system))
    lane1 = lane1_prefix(shared)
    footer_body = PATCH_FOOTER if use_patch else FULL_REPAIR_FOOTER
    footer = f"\n# Output format\n{footer_body}\n"

    def _block(path: str, body: str, content: str, room: int) -> tuple[str, str]:
        block = f"## Editable file: {path}\n{body[:4000]}\n```\n{content}\n```\n\n"
        if len(block) <= room or not omit_content:
            return block, content
        # The current source does not fit; regenerate the file from its plan alone.
        header = (
            f"## Editable file: {path}\n"
            "Regenerate this file completely from its plan; the previous version is not "
            "shown and must not be preserved.\n"
        )
        available = max(0, room - len(header) - 2)
        return header + body[:available] + "\n\n", ""

    if budget >= len(lane1) + 2500:
        problem_cap = min(8000, max(600, (budget - len(lane1) - len(footer)) // 3))
        problem_section = f"\n# Problems to fix\n{problem[:problem_cap]}\n"
        lane2_budget = budget - len(lane1) - len(problem_section) - len(footer)
        lane2 = ""
        editable: dict[str, str] = {}
        for path, body, content in editable_sections:
            block, value = _block(path, body, content, lane2_budget - len(lane2))
            if len(lane2) + len(block) <= lane2_budget:
                lane2 += block
                editable[path] = value
            elif not editable:
                shrunk_problem = f"\n# Problems to fix\n{problem[:min(len(problem), 1200)]}\n"
                alt_budget = budget - len(lane1) - len(shrunk_problem) - len(footer)
                if len(block) <= alt_budget:
                    problem_section = shrunk_problem
                    lane2_budget = alt_budget
                    lane2 += block
                    editable[path] = value
        if not editable:
            return system, "", {}
        seen_deps: set[str] = set()
        for path in editable:
            for dep in editable_depends.get(path, []):
                if dep in editable or dep in seen_deps or dep not in dependency_contracts:
                    continue
                seen_deps.add(dep)
                block = f"## Read-only dependency: {dep}\n{dependency_contracts[dep][:4000]}\n\n"
                if len(lane2) + len(block) <= lane2_budget:
                    lane2 += block
        user = lane1 + lane2 + problem_section + footer
        return system, user, editable

    # Extreme low-budget fallback (e.g. unit tests setting PLAN_PROMPT_CHARS=1200).
    short_footer = footer if budget >= 600 else "\nReply with `=== FILE: <path> ===` blocks.\n"
    usable = max(0, budget - len(short_footer))
    user = f"# Problems to fix\n{problem[:min(8000, max(0, usable // 3))]}\n"
    editable = {}
    for path, body, content in editable_sections:
        block, value = _block(path, body, content, usable - len(user))
        if len(user) + len(block) <= usable:
            user += block
            editable[path] = value
    if not editable:
        return system, "", {}
    seen_deps = set()
    for path in editable:
        for dep in editable_depends.get(path, []):
            if dep in editable or dep in seen_deps or dep not in dependency_contracts:
                continue
            seen_deps.add(dep)
            header = f"\n## Read-only dependency: {dep}\n"
            avail = usable - len(user) - len(header) - 1
            if avail > 20:
                snippet = dependency_contracts[dep][:min(2000, avail)]
                block = f"{header}{snippet}\n"
                if len(user) + len(block) <= usable:
                    user += block
    room = usable - len(user)
    label = "\n## Shared requirements\n"
    if room > len(label) and shared:
        user += label + shared[:min(6000, room - len(label))]
    user += short_footer
    return system, user, editable


# ------------------------------------------- Stage 3: TS-AST & Tier-0 Autofix

TS_CONTRACT_SCRIPT = r"""
const ts = require('typescript');
const fs = require('node:fs');

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = {};

function hasModifier(node, kind) {
  return Boolean(node.modifiers && node.modifiers.some((m) => m.kind === kind));
}

function summarizeReturns(bodyNode, sf) {
  if (!bodyNode) return '';
  if (!ts.isBlock(bodyNode)) {
    const expr = bodyNode.getText(sf).replace(/\s+/g, ' ').trim();
    return expr.length <= 200 ? expr : expr.slice(0, 197) + '...';
  }
  const returns = [];
  function walk(n) {
    if (n !== bodyNode && (ts.isFunctionLike(n) || ts.isClassLike(n))) return;
    if (ts.isReturnStatement(n) && n.expression) {
      const txt = n.expression.getText(sf).replace(/\s+/g, ' ').trim();
      if (txt && txt !== 'null' && txt !== 'undefined' && !returns.includes(txt)) {
        returns.push(txt.length <= 160 ? txt : txt.slice(0, 157) + '...');
      }
    }
    ts.forEachChild(n, walk);
  }
  walk(bodyNode);
  if (!returns.length) return '';
  const joined = returns.slice(0, 2).join(' | ');
  return joined.length <= 220 ? joined : joined.slice(0, 217) + '...';
}

for (const [filePath, content] of Object.entries(input)) {
  const kind = filePath.endsWith('.tsx') ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
  const sf = ts.createSourceFile(filePath, content, ts.ScriptTarget.Latest, true, kind);
  const exportedLocal = new Set();
  const localTypes = new Map();
  const importDecls = [];
  const contextTypes = new Set();

  const rawContextMatches = content.matchAll(/\bcreateContext\s*<\s*([A-Za-z_$][\w$]*)/g);
  for (const m of rawContextMatches) contextTypes.add(m[1]);

  for (const stmt of sf.statements) {
    if (ts.isImportDeclaration(stmt)) {
      importDecls.push(content.slice(stmt.getStart(sf), stmt.getEnd()).trim());
    } else if (ts.isExportDeclaration(stmt) && !stmt.moduleSpecifier && stmt.exportClause && ts.isNamedExports(stmt.exportClause)) {
      for (const el of stmt.exportClause.elements) {
        exportedLocal.add((el.propertyName || el.name).getText(sf));
      }
    } else if (ts.isExportAssignment(stmt) && ts.isIdentifier(stmt.expression)) {
      exportedLocal.add(stmt.expression.getText(sf));
    }
  }

  const lines = [];
  for (const stmt of sf.statements) {
    const isExported = hasModifier(stmt, ts.SyntaxKind.ExportKeyword);
    const isDefault = hasModifier(stmt, ts.SyntaxKind.DefaultKeyword);
    const prefix = isExported ? '' : 'export ';

    if (ts.isInterfaceDeclaration(stmt) || ts.isTypeAliasDeclaration(stmt) || ts.isEnumDeclaration(stmt)) {
      const name = stmt.name ? stmt.name.getText(sf) : '';
      const rawDecl = content.slice(stmt.getStart(sf), stmt.getEnd()).trim();
      if (isExported || exportedLocal.has(name)) {
        lines.push(prefix + rawDecl);
      } else if (name) {
        localTypes.set(name, rawDecl);
      }
    } else if (ts.isFunctionDeclaration(stmt)) {
      const name = stmt.name ? stmt.name.getText(sf) : '';
      if (isExported || isDefault || exportedLocal.has(name)) {
        if (stmt.body) {
          const sig = prefix + content.slice(stmt.getStart(sf), stmt.body.getStart(sf)).trimEnd() + ';';
          const retHint = !stmt.type ? summarizeReturns(stmt.body, sf) : '';
          lines.push(retHint ? `${sig} /* returns: ${retHint} */` : sig);
        } else {
          lines.push(prefix + content.slice(stmt.getStart(sf), stmt.getEnd()).trim());
        }
      }
    } else if (ts.isClassDeclaration(stmt)) {
      const name = stmt.name ? stmt.name.getText(sf) : '';
      if (isExported || isDefault || exportedLocal.has(name)) {
        const members = [];
        for (const m of stmt.members) {
          if (hasModifier(m, ts.SyntaxKind.PrivateKeyword)) continue;
          if (ts.isMethodDeclaration(m) || ts.isConstructorDeclaration(m)) {
            const head = m.body ? content.slice(m.getStart(sf), m.body.getStart(sf)).trimEnd() + ';' : m.getText(sf);
            members.push('  ' + head);
          } else if (ts.isPropertyDeclaration(m)) {
            const propType = m.type ? `: ${m.type.getText(sf)}` : '';
            members.push(`  ${m.name.getText(sf)}${m.questionToken ? '?' : ''}${propType};`);
          }
        }
        const heritage = stmt.heritageClauses ? ' ' + stmt.heritageClauses.map((h) => h.getText(sf)).join(' ') : '';
        const clsHead = `export ${isDefault ? 'default ' : ''}class ${name}${heritage}`;
        lines.push(members.length ? `${clsHead} {\n${members.join('\n')}\n}` : `${clsHead} {}`);
      }
    } else if (ts.isVariableStatement(stmt)) {
      const kw = (stmt.declarationList.flags & ts.NodeFlags.Const) ? 'const' : (stmt.declarationList.flags & ts.NodeFlags.Let) ? 'let' : 'var';
      for (const decl of stmt.declarationList.declarations) {
        const name = decl.name.getText(sf);
        if (!isExported && !exportedLocal.has(name)) continue;
        if (decl.type) {
          lines.push(`export ${kw} ${name}: ${decl.type.getText(sf)};`);
        } else if (decl.initializer && (ts.isArrowFunction(decl.initializer) || ts.isFunctionExpression(decl.initializer))) {
          const fn = decl.initializer;
          const asyncKw = hasModifier(fn, ts.SyntaxKind.AsyncKeyword) ? 'async ' : '';
          const typeParams = fn.typeParameters ? `<${fn.typeParameters.map((p) => p.getText(sf)).join(', ')}>` : '';
          const params = fn.parameters.map((p) => p.getText(sf)).join(', ');
          const ret = fn.type ? `: ${fn.type.getText(sf)}` : '';
          const retHint = !fn.type ? summarizeReturns(fn.body, sf) : '';
          const baseLine = `export ${kw} ${name}: ${asyncKw}${typeParams}(${params}) => ${ret ? ret.slice(2) : 'unknown'};`;
          lines.push(retHint ? `${baseLine} /* returns: ${retHint} */` : baseLine);
        } else if (decl.initializer) {
          const raw = decl.initializer.getText(sf).replace(/\s+/g, ' ').trim();
          const preview = raw.length <= 1200 ? raw : raw.slice(0, 1197) + '...';
          lines.push(`export ${kw} ${name} = ${preview};`);
        } else {
          lines.push(`export ${kw} ${name};`);
        }
      }
    } else if (ts.isExportDeclaration(stmt) || ts.isExportAssignment(stmt)) {
      lines.push(content.slice(stmt.getStart(sf), stmt.getEnd()).trim());
    }
  }

  // Include local helper types/interfaces referenced by exported signatures or React contexts
  let bodyText = lines.join('\n');
  const prependedTypes = [];
  let added = true;
  while (added) {
    added = false;
    for (const [name, declText] of localTypes.entries()) {
      const re = new RegExp(`\\b${name}\\b`);
      if (contextTypes.has(name) || re.test(bodyText)) {
        prependedTypes.push(declText);
        bodyText = declText + '\n' + bodyText;
        localTypes.delete(name);
        added = true;
      }
    }
  }
  const referencedImports = importDecls.filter((imp) => {
    const ids = [...imp.matchAll(/\b([A-Za-z_$][\w$]*)\b/g)].map((m) => m[1])
      .filter((w) => !['import', 'type', 'from', 'as'].includes(w));
    return ids.some((id) => new RegExp(`\\b${id}\\b`).test(bodyText));
  });

  out[filePath] = [...referencedImports, ...prependedTypes, ...lines].join('\n');
}

process.stdout.write(JSON.stringify(out));
"""


def _scan_balanced_end(text: str, start: int, open_ch: str, close_ch: str) -> int:
    """Return index right after the matching close_ch starting from open_ch at/after start."""
    depth = 0
    i = start
    n = len(text)
    in_str: str | None = None
    in_line_comment = False
    in_block_comment = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
            else:
                i += 1
            continue
        if in_str is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            i += 1
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def _scan_statement_end(text: str, start: int) -> int:
    """Scan until ';' or newline at bracket depth 0."""
    brace = paren = bracket = 0
    i = start
    n = len(text)
    in_str: str | None = None
    in_line_comment = False
    in_block_comment = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                if brace == 0 and paren == 0 and bracket == 0:
                    return i
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
            else:
                i += 1
            continue
        if in_str is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            i += 1
            continue
        if ch == "{":
            brace += 1
        elif ch == "}":
            brace = max(0, brace - 1)
        elif ch == "(":
            paren += 1
        elif ch == ")":
            paren = max(0, paren - 1)
        elif ch == "[":
            bracket += 1
        elif ch == "]":
            bracket = max(0, bracket - 1)
        elif ch == ";" and brace == 0 and paren == 0 and bracket == 0:
            return i + 1
        elif ch == "\n" and brace == 0 and paren == 0 and bracket == 0:
            rest = text[i + 1 :].lstrip(" \t")
            if not rest.startswith(("|", "&", "?", ":")):
                return i
        i += 1
    return n


def extract_ts_contract_py(content: str) -> str:
    """Pure-Python balanced-bracket fallback for extracting exported TS contracts."""
    results: list[str] = []
    pos = 0
    n = len(content)
    export_re = re.compile(r"(?m)^[ \t]*export\b")
    while pos < n:
        match = export_re.search(content, pos)
        if not match:
            break
        start = match.start()
        tail = content[start:].lstrip()
        if re.match(r"^export\s+(?:declare\s+)?(?:interface|enum)\b", tail):
            brace_idx = content.find("{", start)
            if brace_idx == -1:
                end = _scan_statement_end(content, start)
            else:
                end = _scan_balanced_end(content, brace_idx, "{", "}")
            results.append(content[start:end].strip())
            pos = max(end, start + 6)
        elif re.match(r"^export\s+(?:declare\s+)?type\s+[A-Za-z_$][\w$]*", tail):
            end = _scan_statement_end(content, start)
            stmt = content[start:end].strip()
            results.append(stmt if stmt.endswith(";") else stmt + ";")
            pos = max(end, start + 6)
        elif re.match(r"^export\s+(?:default\s+)?(?:async\s+)?function\b", tail):
            paren_idx = content.find("(", start)
            if paren_idx == -1:
                end = _scan_statement_end(content, start)
                results.append(content[start:end].strip())
                pos = max(end, start + 6)
                continue
            after_params = _scan_balanced_end(content, paren_idx, "(", ")")
            # Find function body '{' at depth 0 (skipping object return types like ': { a: number }')
            i = after_params
            angle = paren = 0
            body_brace = -1
            while i < n:
                c = content[i]
                if c == "<":
                    angle += 1
                elif c == ">" and angle > 0:
                    angle -= 1
                elif c == "(":
                    paren += 1
                elif c == ")":
                    paren = max(0, paren - 1)
                elif c == "{" and angle == 0 and paren == 0:
                    prev = content[after_params:i].rstrip()
                    if prev.endswith(":"):
                        # Return type is an inline object literal type `{ ... }`, skip over it
                        i = _scan_balanced_end(content, i, "{", "}")
                        continue
                    body_brace = i
                    break
                elif c == ";" and angle == 0 and paren == 0:
                    body_brace = -2
                    end = i + 1
                    break
                i += 1
            if body_brace >= 0:
                sig = content[start:body_brace].strip()
                results.append(sig + ";")
                pos = _scan_balanced_end(content, body_brace, "{", "}")
            else:
                end = i + 1 if body_brace == -2 else _scan_statement_end(content, start)
                sig = content[start:end].strip()
                results.append(sig if sig.endswith(";") else sig + ";")
                pos = max(end, start + 6)
        elif re.match(r"^export\s+(?:const|let|var)\b", tail):
            end = _scan_statement_end(content, start)
            raw_stmt = content[start:end].strip().rstrip(";")
            eq_idx = raw_stmt.find("=")
            if eq_idx != -1:
                lhs = raw_stmt[:eq_idx].strip()
                rhs = re.sub(r"\s+", " ", raw_stmt[eq_idx + 1 :]).strip()
                if ":" in lhs:
                    results.append(f"{lhs};")
                else:
                    preview = rhs if len(rhs) <= 1200 else rhs[:1197] + "..."
                    results.append(f"{lhs} = {preview};")
            else:
                results.append(f"{raw_stmt};")
            pos = max(end, start + 6)
        else:
            end = _scan_statement_end(content, start)
            stmt = content[start:end].strip()
            if stmt:
                results.append(stmt if stmt.endswith((";", "}")) else stmt + ";")
            pos = max(end, start + 6)
    return "\n".join(results)


def extract_ts_contracts_batch(output: Path, files: dict[str, str]) -> dict[str, str]:
    """Extract `.d.ts`-style exported contracts for a batch of TS/TSX files.

    Uses Node's `typescript` compiler AST when `node_modules/typescript` exists,
    falling back to `extract_ts_contract_py` in offline unit tests.
    """
    ts_files = {p: c for p, c in files.items() if p.endswith((".ts", ".tsx"))}
    if not ts_files:
        return {}
    ts_dir = output / "node_modules" / "typescript"
    if ts_dir.is_dir():
        try:
            proc = subprocess.run(
                ["node", "-e", TS_CONTRACT_SCRIPT],
                cwd=output,
                input=json.dumps(ts_files),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                check=True,
            )
            parsed = json.loads(proc.stdout)
            if isinstance(parsed, dict):
                return {str(k): str(v) for k, v in parsed.items()}
        except Exception:  # noqa: BLE001 - fall back safely to Python parser
            pass
    return {p: extract_ts_contract_py(c) for p, c in ts_files.items()}


def _rewrite_module_specifiers(content: str, transform) -> str:
    """Apply `transform(specifier) -> specifier` to static/dynamic import/export module paths."""
    content = re.sub(
        r"(\b(?:from|import)\s+['\"])(\.\.?/[^'\"\r\n]+)(['\"])",
        lambda m: f"{m.group(1)}{transform(m.group(2))}{m.group(3)}",
        content,
    )
    content = re.sub(
        r"(\bimport\s*\(\s*['\"])(\.\.?/[^'\"\r\n]+)(['\"]\s*\))",
        lambda m: f"{m.group(1)}{transform(m.group(2))}{m.group(3)}",
        content,
    )
    return content


def autofix_generated_source(path: str, content: str, known_paths: set[str]) -> str:
    """Tier-0 zero-token import path normalization for NodeNext backend and Vite frontend."""
    if path in TEMPLATE_OWNED:
        return content
    all_known = set(known_paths) | TEMPLATE_OWNED
    directory = posixpath.dirname(path)

    if path.startswith("backend/src/") and path.endswith(".ts"):
        def fix_backend(spec: str) -> str:
            if spec.endswith((".sql", ".json", ".css", ".mjs", ".cjs")):
                return spec
            resolved = posixpath.normpath(posixpath.join(directory, spec))
            if spec.endswith(".js"):
                return spec
            stem_spec = spec[:-3] if spec.endswith(".ts") else spec
            stem_resolved = resolved[:-3] if resolved.endswith(".ts") else resolved
            if f"{stem_resolved}.ts" in all_known:
                return f"{stem_spec}.js"
            if f"{stem_resolved}/index.ts" in all_known:
                return f"{stem_spec.rstrip('/')}/index.js"
            return spec

        return _rewrite_module_specifiers(content, fix_backend)

    if path.startswith("frontend/src/") and path.endswith((".ts", ".tsx")):
        def fix_frontend(spec: str) -> str:
            if spec.endswith((".css", ".svg", ".png", ".jpg", ".json")):
                return spec
            if spec.endswith(".tsx"):
                return spec[:-4]
            if spec.endswith(".ts"):
                return spec[:-3]
            if spec.endswith((".js", ".jsx")):
                ext_len = 4 if spec.endswith(".jsx") else 3
                stem_spec = spec[:-ext_len]
                stem_resolved = posixpath.normpath(posixpath.join(directory, stem_spec))
                if f"{stem_resolved}.ts" in all_known or f"{stem_resolved}.tsx" in all_known:
                    return stem_spec
            return spec

        return _rewrite_module_specifiers(content, fix_frontend)

    return content


# ------------------------------------ Stage 4: Zero-Token SQLite & Contract Gate

SQLITE_GATE_SCRIPT = r"""
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const Database = require('better-sqlite3');
const ts = require('typescript');

const diags = {};
function addDiag(file, msg) {
  if (!diags[file]) diags[file] = [];
  if (!diags[file].includes(msg)) diags[file].push(msg);
}

function collectTsFiles(dir, relPrefix = 'src') {
  const out = [];
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    const rel = path.posix.join(relPrefix, entry.name);
    if (entry.isDirectory()) {
      out.push(...collectTsFiles(full, rel));
    } else if (entry.isFile() && entry.name.endsWith('.ts') && rel !== 'src/server.ts') {
      out.push({ full, rel });
    }
  }
  return out;
}

const db = new Database(':memory:');
db.pragma('foreign_keys = ON');

const schemaPath = path.resolve('src/schema.sql');
if (fs.existsSync(schemaPath)) {
  const schemaSql = fs.readFileSync(schemaPath, 'utf8');
  if (schemaSql.trim()) {
    try {
      db.exec(schemaSql);
    } catch (err) {
      addDiag('backend/src/schema.sql', `SQLite schema.sql error: ${err.message}`);
      db.close();
      process.stdout.write(JSON.stringify(diags));
      process.exit(0);
    }
  }
}

for (const { full, rel } of collectTsFiles(path.resolve('src'))) {
  const text = fs.readFileSync(full, 'utf8');
  if (!text.trim() || text.trim() === 'export {};') continue;
  const sf = ts.createSourceFile(rel, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);
  const visit = (node) => {
    if (
      ts.isCallExpression(node) &&
      ts.isPropertyAccessExpression(node.expression) &&
      node.expression.name.text === 'prepare' &&
      node.arguments.length >= 1
    ) {
      const arg0 = node.arguments[0];
      if (ts.isStringLiteral(arg0) || ts.isNoSubstitutionTemplateLiteral(arg0)) {
        const sql = arg0.text.trim();
        if (sql) {
          try {
            db.prepare(sql);
          } catch (err) {
            const lc = sf.getLineAndCharacterOfPosition(arg0.getStart(sf));
            const compactSql = sql.replace(/\s+/g, ' ').slice(0, 180);
            addDiag(
              `backend/${rel}`,
              `backend/${rel}(${lc.line + 1},${lc.character + 1}): SQLite prepare error: ${err.message} [SQL: ${compactSql}]`
            );
          }
        }
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
}

const distSeed = path.resolve('dist/seed.js');
const srcSeed = path.resolve('src/seed.ts');
if (!diags['backend/src/seed.ts']) {
  let seedMod = null;
  try {
    if (fs.existsSync(distSeed)) {
      seedMod = await import(`${pathToFileURL(distSeed).href}?t=${Date.now()}`);
    } else if (fs.existsSync(srcSeed)) {
      const srcText = fs.readFileSync(srcSeed, 'utf8').trim();
      if (srcText && srcText !== 'export {};') {
        const { tsImport } = require('tsx/esm/api');
        seedMod = await tsImport('./src/seed.ts', import.meta.url);
      }
    }
    if (seedMod && typeof seedMod.seed === 'function') {
      seedMod.seed(db);
      seedMod.seed(db);
    }
  } catch (err) {
    const msg = err && err.stack ? String(err.stack).split('\n').slice(0, 4).join(' | ') : String(err);
    addDiag('backend/src/seed.ts', `SQLite seed(:memory:) runtime error: ${msg}`);
  }
}

db.close();
process.stdout.write(JSON.stringify(diags));
"""


def verify_sqlite_and_sql(output: Path) -> dict[str, list[str]]:
    """Run in-memory SQLite schema + static `db.prepare` + `seed` precheck."""
    backend_dir = output / "backend"
    if not backend_dir.is_dir():
        return {}
    has_sqlite = (output / "node_modules" / "better-sqlite3").is_dir() or (
        backend_dir / "node_modules" / "better-sqlite3"
    ).is_dir()
    has_ts = (output / "node_modules" / "typescript").is_dir() or (
        backend_dir / "node_modules" / "typescript"
    ).is_dir()
    if not (has_sqlite and has_ts):
        return {}
    try:
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", SQLITE_GATE_SCRIPT],
            cwd=backend_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            parsed = json.loads(proc.stdout)
            if isinstance(parsed, dict):
                return {str(k): [str(m) for m in v] for k, v in parsed.items() if v}
    except Exception:  # noqa: BLE001 - precheck must never crash compilation
        return {}
    return {}


def _example_clause(body: str, position: int) -> bool:
    """The text before ``position`` is an illustrative example, not an instruction."""
    line_start = body.rfind("\n", 0, position) + 1
    clause = body[line_start:position]
    return bool(re.search(r"\b(?:e\.g\.|for example|for instance|such as|example:)", clause, re.I))


def extract_section_contracts(path: str, body: str) -> dict[str, list[str]]:
    """Extract deterministic export names, ARIA labels, placeholders, and static API routes."""
    exports: list[str] = []
    for match in re.finditer(r"(?:^[ \t]*|`)\bexport\s+(?:async\s+)?function\s+([A-Za-z_]\w*)", body, flags=re.M):
        if match.group(1) not in exports:
            exports.append(match.group(1))
    for match in re.finditer(r"(?:^[ \t]*|`)\bexport\s+const\s+([A-Za-z_]\w*)", body, flags=re.M):
        if match.group(1) not in exports:
            exports.append(match.group(1))

    aria_labels: list[str] = []
    for match in re.finditer(r"""aria-label=["']([^"'$`{}\r\n]+)["']""", body):
        val = match.group(1).strip()
        if _example_clause(body, match.start()):
            # `<input aria-label="Passenger Example">` inside "e.g." illustrates the rule
            # (the name comes from the row); it is not a literal this file must contain.
            continue
        if val and val not in {"...", "…"} and val not in aria_labels:
            aria_labels.append(val)

    placeholders: list[str] = []
    for match in re.finditer(r"""placeholder=["']([^"'$`{}\r\n]+)["']""", body):
        if _example_clause(body, match.start()):
            continue
        val = match.group(1).strip()
        if val and val not in placeholders:
            placeholders.append(val)

    routes: list[str] = []
    if path.startswith("backend/src/routes"):
        for match in re.finditer(
            r"`?(?:GET|POST|PUT|PATCH|DELETE)\s+(/api/[A-Za-z0-9_/-]+)(?=[\s`?,.)]|$)",
            body,
        ):
            route = match.group(1)
            if route not in routes:
                routes.append(route)

    controls: list[tuple[str, str]] = []
    for match in re.finditer(
        r"\b(link|button|textbox|searchbox|combobox|checkbox|tab|menuitem|heading|region|dialog|list|listitem|navigation|alert|status)\s+\"([^\"\r\n`]{1,80})\"",
        body,
    ):
        pair = (match.group(1).lower(), match.group(2).strip())
        if pair[1] and pair not in controls:
            controls.append(pair)

    return {
        "exports": exports,
        "aria_labels": aria_labels,
        "placeholders": placeholders,
        "routes": routes,
        "controls": controls,
    }


def _has_exported_symbol(source: str, name: str) -> bool:
    escaped = re.escape(name)
    if re.search(
        rf"\bexport\s+(?:default\s+)?(?:async\s+)?(?:function|const|let|var|class|interface|type|enum)\s+{escaped}\b",
        source,
    ):
        return True
    if re.search(rf"\bexport\s*(?:type\s*)?\{{[^}}]*\b{escaped}\b[^}}]*\}}", source):
        return True
    return False


def _extract_express_routes_from_source(source: str) -> list[tuple[str, str, str]]:
    """Return `(METHOD, path, handler_slice)` tuples for Express `/api/...` registrations."""
    route_re = re.compile(
        r"\b(?:app|router)\.(get|post|put|patch|delete)\s*\(\s*['\"`](/api[^'\"`\r\n]*)['\"`]",
    )
    matches = list(route_re.finditer(source))
    out: list[tuple[str, str, str]] = []
    for idx, m in enumerate(matches):
        method = m.group(1).upper()
        route_path = m.group(2).strip()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else min(len(source), m.end() + 3500)
        out.append((method, route_path, source[m.end() : end]))
    return out


def extract_backend_wire_contract(sources: dict[str, str]) -> str:
    """Summarize implemented backend Express routes, request fields, and `res.json` shapes."""
    lines: list[str] = []
    for path in sorted(p for p in sources if p.startswith("backend/src/routes") and p.endswith(".ts")):
        src = sources[path]
        if not src.strip() or src.strip() == "export {};":
            continue
        for method, route_path, body in _extract_express_routes_from_source(src):
            q_keys: list[str] = []
            for d in re.finditer(r"(?:const|let|var)\s*\{([^}{;]+)\}\s*=\s*(?:\(?\s*req\.query\b)", body):
                for part in d.group(1).split(","):
                    key = part.split(":")[0].split("=")[0].strip()
                    if re.fullmatch(r"[A-Za-z_]\w*", key) and key not in q_keys:
                        q_keys.append(key)
            for p in re.finditer(r"\breq\.query\.([A-Za-z_]\w*)", body):
                if p.group(1) not in q_keys:
                    q_keys.append(p.group(1))

            b_keys: list[str] = []
            for d in re.finditer(r"(?:const|let|var)\s*\{([^}{;]+)\}\s*=\s*(?:\(?\s*req\.body\b)", body):
                for part in d.group(1).split(","):
                    key = part.split(":")[0].split("=")[0].strip()
                    if re.fullmatch(r"[A-Za-z_]\w*", key) and key not in b_keys:
                        b_keys.append(key)
            for p in re.finditer(r"\breq\.body\.([A-Za-z_]\w*)", body):
                if p.group(1) not in b_keys:
                    b_keys.append(p.group(1))

            ok_shapes: list[str] = []
            for jm in re.finditer(r"\bres(?:\.status\(\s*(\d+)\s*\))?\.json\s*\(", body):
                status = int(jm.group(1)) if jm.group(1) else 200
                if status >= 400:
                    continue
                open_paren = jm.end() - 1
                close_paren = _scan_balanced_end(body, open_paren, "(", ")")
                arg = re.sub(r"\s+", " ", body[open_paren + 1 : close_paren - 1]).strip()
                if arg and "{ error:" not in arg and "{error:" not in arg:
                    preview = arg if len(arg) <= 140 else arg[:137] + "..."
                    if preview not in ok_shapes:
                        ok_shapes.append(preview)

            parts = [f"- {method} {route_path}"]
            if q_keys:
                parts.append(f"query={{{', '.join(q_keys[:8])}}}")
            if b_keys:
                parts.append(f"body={{{', '.join(b_keys[:10])}}}")
            if ok_shapes:
                parts.append(f"returns {' | '.join(ok_shapes[:2])}")
            lines.append("  ".join(parts))
    return "\n".join(lines)[:5000]


def _compile_express_route_regex(route_pattern: str) -> re.Pattern[str]:
    segments = [seg for seg in route_pattern.strip().split("/") if seg]
    regex_parts = []
    for seg in segments:
        if seg.startswith(":"):
            regex_parts.append(r"[^/?#]+")
        elif seg.startswith("{*") or seg == "*":
            regex_parts.append(r".*")
        else:
            regex_parts.append(re.escape(seg))
    return re.compile("^/" + "/".join(regex_parts) + "/?$")


def _split_call_arguments(source: str, start: int) -> list[str]:
    """Top-level arguments of a call whose opening parenthesis is at `start`."""
    args: list[str] = []
    depth = 0
    quote = ""
    current: list[str] = []
    index = start
    while index < len(source):
        char = source[index]
        if quote:
            current.append(char)
            if char == "\\":
                index += 1
                if index < len(source):
                    current.append(source[index])
            elif char == quote:
                quote = ""
        elif char in "\"'`":
            quote = char
            current.append(char)
        elif char in "([{":
            depth += 1
            current.append(char)
        elif char in ")]}":
            depth -= 1
            if depth == 0:
                text = "".join(current).strip()
                if text:
                    args.append(text)
                return args
            current.append(char)
        elif char == "," and depth == 1:
            args.append("".join(current).strip())
            current = []
        else:
            current.append(char)
        index += 1
    return args


_SQL_PLACEHOLDER_RE = re.compile(r"\?|[:@$][A-Za-z_][A-Za-z0-9_]*")

_ID_NUMBER_DECL_RE = re.compile(
    r"\b(?:id|[a-z][A-Za-z0-9]*(?:[A-Z]Id|_id))\s*\??\s*:\s*number(?=\s*[;,}\)\n])"
)
_ID_NUMERIC_COERCION_RE = re.compile(
    r"\b(?:toNumber|Number|parseInt|parseFloat)\s*\(\s*"
    r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*|\[[^\]]*\])*"
    r"\.(?:id|[a-z][A-Za-z0-9]*(?:[A-Z]Id|_id))\b"
)


def _backend_declares_text_ids(sources: dict[str, str]) -> bool:
    """True when the backend schema or seed data shows record ids that are not all-numeric.

    A TEXT primary key or a slug-like seed id (`"q-retry"`, `"u-stack"`) is the decisive
    evidence: the wire form is a string, so a frontend that types ids as `number` turns
    every link into `/record/0`. A DTO that merely declares `id: string` is not evidence —
    an INTEGER schema with a string-typed DTO is that file's inconsistency, not proof that
    the stored ids are non-numeric.
    """
    for path, src in sources.items():
        if not path.startswith("backend/"):
            continue
        if re.search(r"""["`\[]?id["`\]]?\s+TEXT\b""", src, re.I):
            return True
        if "seed" not in path.lower():
            continue
        for value in re.findall(r"""\bid\s*:\s*['"]([^'"]+)['"]""", src):
            if value and not value.isdigit():
                return True
    return False


def _text_id_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag record ids coerced or typed as numbers when backend ids are strings."""
    if not _backend_declares_text_ids(sources):
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith(("backend/src/", "frontend/src/")) and path.endswith((".ts", ".tsx"))):
            continue
        declared = (
            sorted({m.group(0).strip() for m in _ID_NUMBER_DECL_RE.finditer(src)})
            if path.startswith("frontend/")
            else []
        )
        coerced = sorted({m.group(0).strip() for m in _ID_NUMERIC_COERCION_RE.finditer(src)})
        messages: list[str] = []
        if declared:
            messages.append(
                f"{path}: types record id(s) as number ({', '.join(declared[:3])}) while backend ids are "
                f"strings; declare them as string so a detail link keeps the record's own id."
            )
        if coerced:
            messages.append(
                f"{path}: converts record id(s) to numbers ({', '.join(coerced[:3])}); a string id "
                f"becomes 0/NaN, so links and lookups open a nonexistent record. Keep ids as strings."
            )
        if messages:
            issues[path] = messages
    return issues


def _capability_flag_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag owner-only controls whose capability flag the API never serializes or nests elsewhere."""
    frontend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("frontend/src/")
    )
    flags = sorted(set(re.findall(r"\b(canEdit|canDelete|canAccept|canVote)\b", frontend_text)))
    if not flags:
        return {}
    backend = {
        path: src
        for path, src in sources.items()
        if path.startswith("backend/src/") and path.endswith(".ts")
    }
    backend_text = "\n".join(backend.values())
    issues: dict[str, list[str]] = {}

    nested_permissions = bool(
        re.search(r"permissions\s*:\s*\{[^}]*\b(?:canEdit|canDelete|canAccept)\b", backend_text, re.S)
    )
    if nested_permissions and "permissions" not in frontend_text:
        issues.setdefault("frontend/src/api.ts", []).append(
            "frontend/src/api.ts: reads canEdit/canDelete from the response root, but the backend "
            "serializes them under a `permissions` object; read `value.permissions?.canEdit` and "
            "`value.permissions?.canDelete`, otherwise the owner-only controls never render."
        )

    missing = [flag for flag in flags if flag not in backend_text]
    if missing:
        for path, src in backend.items():
            if not re.search(r"\bapp\.delete\s*\(", src):
                continue
            issues.setdefault(path, []).append(
                f"{path}: the client renders owner-only controls from {', '.join(missing)}, but no "
                f"backend response serializes that flag; include it on every record the client renders, "
                f"computed server-side from the current viewer."
            )

    # Per-route serializers: routes-comments.ts must return the flag the client declares on Comment.
    for path, src in backend.items():
        name = re.search(r"routes-([a-z]+)\.ts$", path)
        if not name:
            continue
        plural = name.group(1)
        entity = plural[:-1] if plural.endswith("s") else plural
        declares = re.search(
            rf"(?:interface|type)\s+{entity}\w*\b[^{{;]*\{{[^}}]*\bcanDelete\b",
            frontend_text,
            re.S | re.I,
        )
        if declares and "canDelete" not in src:
            issues.setdefault(path, []).append(
                f"{path}: the client's {entity.capitalize()} type declares canDelete, but this serializer "
                f"never returns it; render the Delete control only when the payload carries the flag, so "
                f"compute and serialize canDelete for the current viewer here."
            )

    # Record builders: the object a detail/list response returns must carry the same
    # capability flags the client's record type declares, not only the flag a sibling
    # serializer happens to emit for comments or answers.
    declared_question_flags = [
        flag
        for flag in ("canEdit", "canDelete")
        if re.search(
            rf"(?:interface|type)\s+[A-Za-z_$]*Question[A-Za-z_$]*\b[^{{;]*\{{[^}}]*\b{flag}\b",
            frontend_text,
            re.S,
        )
    ]
    if declared_question_flags:
        for path, src in backend.items():
            builders = list(
                re.finditer(
                    r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*(?::[^{]+)?\{", src
                )
            )
            builders += list(
                re.finditer(
                    r"\b(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?"
                    r"(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::[^=]+)?=>\s*\{",
                    src,
                )
            )
            spans = [(m, m.end() - 1, _scan_balanced_end(src, m.end() - 1, "{", "}")) for m in builders]
            for match, brace, end in spans:
                # A route-registration wrapper contains every serializer inside it; attribute
                # the finding to the innermost builder that returns the record.
                if any(brace < other_brace < end for other, other_brace, _ in spans):
                    continue
                body = src[brace:end]
                # Only a viewer-aware serializer can compute per-viewer capability flags;
                # a public list summary that has no viewer legitimately omits them.
                signature = src[match.start() : brace]
                if not re.search(r"\b(viewer|viewerId|currentUser|sessionUser|req)\b", signature):
                    continue
                if not (re.search(r"\bauthor\s*:", body) and re.search(r"\btitle\s*:", body)):
                    continue
                if "permissions" in body:
                    continue
                absent = [
                    flag
                    for flag in declared_question_flags
                    if flag not in body and _snake_from_camel(flag) not in body
                ]
                if not absent:
                    continue
                issues.setdefault(path, []).append(
                    f"{path}: {match.group(1)} serializes a record with title/author but never computes "
                    f"{', '.join(absent)}, while the client's question type declares "
                    f"{', '.join(declared_question_flags)}; the owner's Edit/Delete controls never render. "
                    f"Compute every declared capability flag from the current viewer on the record this "
                    f"response returns, including the detail GET."
                )
                break
    return issues


def _mixed_id_comparison_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag strict equality between an INTEGER database id and a stringified session id."""
    schema = next((src for path, src in sources.items() if path.endswith("schema.sql")), "")
    backend = {
        path: src
        for path, src in sources.items()
        if path.startswith("backend/src/") and path.endswith(".ts")
    }
    backend_text = "\n".join(backend.values())
    integer_pk = bool(re.search(r"""["']?id["']?\s+INTEGER\s+PRIMARY KEY""", schema, re.IGNORECASE))
    stringified_session = bool(re.search(r"\bid\s*:\s*String\(", backend_text))
    if not (integer_pk and stringified_session):
        return {}
    comparison = re.compile(
        r"\b\w+(?:\.\w+)?_id\b\s*(?:===|!==|==|!=)\s*"
        r"(?:user|viewer|account|currentUser|sessionUser)\.id\b"
        r"|(?:user|viewer|account|currentUser|sessionUser)\.id\s*(?:===|!==|==|!=)\s*\w+(?:\.\w+)?_id\b"
    )
    issues: dict[str, list[str]] = {}
    for path, src in backend.items():
        for line in src.splitlines():
            if "String(" in line or "Number(" in line:
                continue
            if comparison.search(line):
                issues.setdefault(path, []).append(
                    f"{path}: compares a numeric database id with the string session id under strict equality "
                    f"(`{line.strip()[:120]}`); the comparison is always false. Compare `String(a) === String(b)`."
                )
                break
    return issues


def _vote_state_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag vote/detail responses whose active-state key the frontend never reads."""
    backend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("backend/src/") and path.endswith(".ts")
    )
    frontend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("frontend/src/")
    )
    # Any key that carries the viewer's own vote/press state, including
    # viewer-prefixed spellings such as `currentUserVotePressed`. Collections and counts
    # (`votes`, `vote_count`) are not viewer state.
    key_re = re.compile(r"\b((?:[A-Za-z_$][\w$]*)?(?:[Vv]ot|Pressed|pressed)[A-Za-z_$]*)\s*:")
    keys = sorted(
        {
            match.group(1)
            for match in key_re.finditer(backend_text)
            if re.search(r"(?:ed|Pressed|pressed|vote|Vote)$", match.group(1))
            or re.match(r"(?:my|user|viewer|current)", match.group(1), re.I)
        }
    )
    missing = [key for key in keys if key not in frontend_text]
    if not keys or not missing:
        return {}
    return {
        "frontend/src/api.ts": [
            f"frontend/src/api.ts: backend vote/detail responses serialize {', '.join(missing)} as the "
            f"viewer's active-vote state, but the client never reads it; read every vote/press key the "
            f"endpoint emits (including viewer-prefixed names) in the normalizer, otherwise aria-pressed "
            f"stays false for the current user's vote."
        ]
    }


def _session_middleware_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag `req.session` / `request.session` usage when no cookie or session middleware exists."""
    backend = {
        path: src
        for path, src in sources.items()
        if path.startswith("backend/src/") and path.endswith(".ts")
    }
    users = [
        path
        for path, src in backend.items()
        if re.search(r"\b[A-Za-z_$][\w$]*\.session\b", src)
    ]
    if not users:
        return {}
    backend_text = "\n".join(backend.values())
    backed = re.search(
        r"\bres\.cookie\s*\(|['\"]Set-Cookie['\"]|\bexpress-session\b|\bmemoryStore\b",
        backend_text,
    )
    if backed:
        return {}
    return {
        path: [
            f"{path}: uses `req.session`, but no server code sets an HTTP cookie or mounts session "
            f"middleware, so req.session is empty on every request and login never persists. Store the "
            f"session server-side and set/read a cookie (`res.cookie` / `Set-Cookie`) on each request."
        ]
        for path in users
    }


def _record_region_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A page that scopes per-record actions to `${record.title}` must expose the record's own
    title as the record container's accessible name; a heading inside an anonymous <article>
    leaves a region-scoped lookup with nothing to find."""
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        scoped = set(
            re.findall(
                r"aria-label=\{\s*`[^`$]*\$\{\s*([A-Za-z_$][\w$]*)(?:\?\.|\.)title\s*\}[^`]*`\s*\}",
                src,
            )
        )
        for var in sorted(scoped):
            if re.search(
                rf"aria-label=\{{\s*{re.escape(var)}\s*\??\.\s*title\s*\}}", src
            ):
                continue
            issues.setdefault(path, []).append(
                f"{path}: scopes per-record actions to `${{{var}.title}}` but never exposes the "
                f"record's own title as an accessible name, so a lookup scoped to the record "
                f"(getByRole('region', {{ name: title }})) resolves to nothing. Wrap each record "
                f"entry in <section aria-label={{{var}.title}}> (a labelled section is a region) "
                f"or give the entry role=\"region\" and the same aria-label."
            )
    return issues


def _duplicate_dialog_label_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """The same dialog rendered by two frontend files resolves to two elements whenever both
    are open; a role+name locator then fails in strict mode."""
    owners: dict[str, set[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        for tag in re.findall(r"<[A-Za-z][^>]*\brole=\"dialog\"[^>]*>", src, re.S):
            label = re.search(r'aria-label="([^"]+)"', tag)
            if label:
                owners.setdefault(label.group(1), set()).add(path)
    issues: dict[str, list[str]] = {}
    for label, paths in owners.items():
        if len(paths) < 2:
            continue
        for path in sorted(paths):
            if "/pages/" not in path:
                continue
            others = sorted(p for p in paths if p != path)
            issues.setdefault(path, []).append(
                f'{path}: renders role="dialog" named "{label}" while '
                f'{", ".join(others)} renders the same dialog; when both are open, a '
                f'getByRole(\'dialog\', {{ name: "{label}" }}) lookup resolves two elements and '
                f"fails in strict mode. One component owns the dialog: pages trigger the "
                f"persistent one through shared state/events, or the Layout stops opening a second "
                f"copy of the page's editor."
            )
    return issues


def _wrapped_select_label_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A `<select>` inside its `<label>` gives the label element every option's text.

    Playwright's getByLabel matches the label element's text content, not the control's
    accessible name, so an anchored ``getByLabel(/^Nationality$/)`` resolves nothing once the
    label wraps a select whose options read "China", "Japan", …. A wrapping `<label>` is only
    safe around text-free controls (inputs, radios), or when the control carries its own
    ``aria-label``/``aria-labelledby`` (which takes precedence over the label text).
    """
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        for match in re.finditer(r"<label\b([^>]*)>(.*?)</label>", src, re.S):
            body = match.group(2)
            controls = re.findall(r"<(select|textarea)\b([^>]*)>", body, re.S)
            if not controls:
                continue
            if all(
                re.search(r"\baria-label(?:ledby)?\s*=", attrs) for _tag, attrs in controls
            ):
                continue
            name = re.search(r"<span\b[^>]*>\s*([^<{}]{2,60}?)\s*</span>", body)
            label = name.group(1) if name else "this field"
            issues.setdefault(path, []).append(
                f'the control for "{label}" sits inside its wrapping `<label>`, so the label '
                f"element's text is the field name followed by every option text; a "
                f"`getByLabel(/^{label}$/)` lookup reads label text (not the combobox's "
                f'accessible name) and resolves nothing. Move the control beside the label and '
                f'associate them with `id`/`htmlFor`, or put `aria-label="{label}"` on the '
                f"control itself."
            )
            break
    return issues


def _static_region_labels(src: str) -> set[str]:
    """Static accessible names of elements this source renders as regions."""
    labels: set[str] = set()
    for match in re.finditer(r"<([A-Za-z][\w.]*)\b([^>]*)>", src, re.S):
        tag, attrs = match.group(1).lower(), match.group(2)
        if tag != "section" and not re.search(r"""\brole\s*=\s*['"]region['"]""", attrs):
            continue
        label = re.search(r"""\baria-label\s*=\s*["']([^"'{}]+)["']""", attrs)
        if label:
            labels.add(label.group(1).strip())
    return labels


def _duplicate_layout_region_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A region the persistent Layout and a page both render stays mounted twice on that
    page's route; every region+name lookup then resolves two elements."""
    chrome = sources.get("frontend/src/components.tsx", "")
    if not chrome:
        return {}
    plan_text = "\n".join(section.body for section in plan.sections)
    allowed = {
        match.group(1).strip()
        for match in re.finditer(
            r'banner[’\']?s?\s+"[^"]{1,40}"\s*\(\s*role\s*=\s*searchbox\s*\).{0,200}?'
            r'real-time\s+"([^"]{1,60})"\s*\(\s*role\s*=\s*region\s*\)',
            plan_text,
            re.I,
        )
    }
    layout_labels = _static_region_labels(chrome)
    if not layout_labels:
        return {}
    issues: dict[str, list[str]] = {}
    layout_owned: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/pages/") and path.endswith(".tsx")):
            continue
        labels = _static_region_labels(src) & layout_labels
        for label in sorted(labels & allowed):
            issues.setdefault(path, []).append(
                f'{path}: renders region "{label}", which the persistent Layout already renders '
                f"in the banner; both stay mounted on this route, so getByRole('region', "
                f'{{ name: "{label}" }}) resolves two elements and region-scoped lookups fail in '
                f"strict mode. The banner owns the live region: this page renders only its own "
                f"results region."
            )
        for label in labels - allowed:
            layout_owned.setdefault(label, []).append(path)
    for label, pages in layout_owned.items():
        issues.setdefault("frontend/src/components.tsx", []).append(
            f'frontend/src/components.tsx: renders region "{label}", which '
            + ", ".join(sorted(pages))
            + f" also renders; both stay mounted on that route, so getByRole('region', "
            f'{{ name: "{label}" }}) resolves two elements and region-scoped lookups fail in '
            f"strict mode. The page owns the region; the persistent header renders only the "
            f"banner's real-time suggestions region."
        )
    return issues


def _json_object_keys(literal: str) -> set[str]:
    """Top-level keys of an object literal body (templates and nested calls tolerated)."""
    parts: list[str] = []
    depth = 0
    quote = ""
    start = 0
    index = 0
    while index < len(literal):
        char = literal[index]
        if quote:
            if char == "\\":
                index += 2
                continue
            if char == quote:
                quote = ""
            index += 1
            continue
        if char in "\"'`":
            quote = char
            index += 1
            continue
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(literal[start:index])
            start = index + 1
        index += 1
    parts.append(literal[start:])
    keys: set[str] = set()
    for part in parts:
        part = part.strip()
        if not part or part.startswith("..."):
            continue
        match = re.match(r"([A-Za-z_$][\w$]*)\s*:", part)
        if match:
            keys.add(match.group(1))
        elif re.fullmatch(r"[A-Za-z_$][\w$]*", part):
            keys.add(part)
    return keys


def _function_return_keys(src: str, name: str) -> set[str] | None:
    """Top-level keys of the object literal a function returns, or None if unreadable."""
    fn = re.search(rf"(?:export\s+)?function\s+{re.escape(name)}\s*\(", src)
    if not fn:
        return None
    params_end = _match_paren(src, fn.end() - 1)
    search_from = params_end
    typed = re.match(r"\s*:\s*", src[params_end:])
    if typed:
        type_start = params_end + typed.end()
        if type_start < len(src) and src[type_start] == "{":
            search_from = _match_brace(src, type_start)
    open_brace = src.find("{", search_from)
    if open_brace < 0:
        return None
    body = src[open_brace : _match_brace(src, open_brace)]
    keys: set[str] = set()
    seen = False
    for ret in re.finditer(r"\breturn\s*\{", body):
        obj_start = open_brace + ret.end() - 1
        keys |= _json_object_keys(src[obj_start + 1 : _match_brace(src, obj_start) - 1])
        seen = True
    return keys if seen else None


def _detail_response_keys(src: str) -> set[str] | None:
    """Top-level keys the `GET /api/.../:id` responses in one backend file serialize."""
    keys: set[str] = set()
    found = False
    for route in re.finditer(r"app\.get\(\s*(['\"`])(/api/[^'\"`]+/:id)\1", src):
        arrow = re.match(r"[\s\S]{0,200}?=>\s*\{", src[route.end() :])
        if not arrow:
            continue
        open_brace = route.end() + arrow.end() - 1
        body = src[open_brace : _match_brace(src, open_brace)]
        for call in re.finditer(r"\.json\(\s*", body):
            pos = open_brace + call.end()
            found = True
            if pos < len(src) and src[pos] == "{":
                literal = src[pos + 1 : _match_brace(src, pos) - 1]
                keys |= _json_object_keys(literal)
                # An envelope nests the record under `question: buildQuestion(...)`.
                for nested in re.finditer(
                    r"[A-Za-z_$][\w$]*\s*:\s*([A-Za-z_$][\w$]*)\s*\(", literal
                ):
                    sub = _function_return_keys(src, nested.group(1))
                    if sub:
                        keys |= sub
                continue
            ident = re.match(r"([A-Za-z_$][\w$]*)", src[pos:])
            if not ident:
                return None
            var = ident.group(1)
            build = re.search(
                rf"(?:const|let|var)\s+{re.escape(var)}\s*=\s*([A-Za-z_$][\w$]*)", body
            )
            if build:
                sub = _function_return_keys(src, build.group(1))
                if sub is None:
                    return None
                keys |= sub
                continue
            literal = re.search(rf"(?:const|let|var)\s+{re.escape(var)}\s*=\s*\{{", body)
            if not literal:
                return None
            obj_start = open_brace + literal.end() - 1
            keys |= _json_object_keys(src[obj_start + 1 : _match_brace(src, obj_start) - 1])
    if not found or keys <= {"error", "message"}:
        return None  # the success payload is built elsewhere (a helper), so the shape is unknown
    return keys


def _api_route_methods(src: str) -> dict[str, set[str]]:
    """Map a route's final segment to the client methods that fetch it."""
    mapping: dict[str, set[str]] = {}
    for match in re.finditer(
        r"(?m)^[ \t]*(?:export\s+)?(?:async\s+)?(?:function\s+)?([A-Za-z_$][\w$]*)\s*\(([^)]*)\)"
        r"\s*(?::\s*[^{\n]*(?:\{[^{}]*\}[^{\n]*)*)?\s*\{",
        src,
    ):
        open_brace = match.end() - 1
        body = src[open_brace : _match_brace(src, open_brace)]
        if "/api/" not in body:
            continue
        for suffix in re.findall(r"/api/[^`'\"\n]*?/([A-Za-z][A-Za-z0-9_-]*)(?=[`'\"])", body):
            mapping.setdefault(suffix, set()).add(match.group(1))
    return mapping


def _detail_key_dropped_by_client_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """The detail GET serializes a field a page reads, but the client normalizer in api.ts
    never mentions it, so the record the page receives silently drops it."""
    detail_keys: set[str] = set()
    for path, src in sources.items():
        if path.startswith("backend/src/") and path.endswith(".ts"):
            keys = _detail_response_keys(src)
            if keys:
                detail_keys |= keys
    if not detail_keys:
        return {}
    api = sources.get("frontend/src/api.ts", "")
    if not api:
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/pages/") and path.endswith(".tsx")):
            continue
        reads = set(
            re.findall(
                r"\b(?:question|detail|record)\b[^\n;]{0,80}?\??\.\s*([A-Za-z_$][\w$]*)",
                src,
            )
        )
        for field in sorted((reads & detail_keys) - {"error", "question"}):
            if re.search(rf"\b{re.escape(field)}\b", api):
                continue
            issues.setdefault("frontend/src/api.ts", []).append(
                f"{path} reads `{field}` from the detail record the backend serializes, but "
                f"frontend/src/api.ts never maps that key, so the normalized record the page "
                f"receives drops it. Add `{field}` to the detail normalizer (and its type)."
            )
    return issues


def _accessible_name_present(src: str, name: str) -> bool:
    """True when a control in `src` exposes `name` as its accessible name."""
    escaped = re.escape(name)
    return bool(
        re.search(rf"""aria-label\s*=\s*["']{escaped}["']""", src)
        or re.search(rf"""placeholder\s*=\s*["']{escaped}["']""", src)
        or re.search(rf"<label\b[^>]*>\s*{escaped}\s*</label>", src)
    )


# Roles whose accessible name a `getByRole(role, { name })` lookup resolves to the text a
# user sees or the label the element carries. A declared static control of one of these
# kinds that no source renders is unreachable for every scenario that begins by finding it.
# Only buttons and tabs are checked: checkbox/radio/option/menuitem and link names are
# frequently per-record values the page renders from data (a seeded passenger, a date, a
# product title), so requiring those literals in source would flag correct data-driven pages.
_TEXT_CONTROL_ROLES = frozenset({"button", "tab"})


def _text_control_name_present(src: str, name: str) -> bool:
    """True when `src` renders a text/label control whose accessible name is `name`."""
    if _accessible_name_present(src, name):
        return True
    escaped = re.escape(name)
    if re.search(rf">\s*{escaped}\s*<", src):
        return True
    # A name chosen in an expression (`{active ? "List view" : "Grid view"}`) or built as a
    # child (`{expanded && "Take a note"}`) still appears as one quoted literal.
    return bool(re.search(rf"""["'`]{escaped}["'`]""", src))


def _detail_collection_unfetched_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A detail page reads a collection from the detail envelope that the detail endpoint
    never serializes and never calls the dedicated collection endpoint."""
    detail_keys: set[str] = set()
    collections: set[str] = set()
    for path, src in sources.items():
        if not (path.startswith("backend/src/") and path.endswith(".ts")):
            continue
        keys = _detail_response_keys(src)
        if keys:
            detail_keys |= keys
        for match in re.finditer(r"app\.(?:get|post|put|delete)\(\s*(['\"`])(/api/[^'\"`]+)\1", src):
            last = match.group(2).rstrip("/").rsplit("/", 1)[-1]
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", last):
                collections.add(last)
    if not detail_keys or not collections:
        return {}
    api_methods: dict[str, set[str]] = {}
    for path, src in sources.items():
        if path == "frontend/src/api.ts":
            api_methods = _api_route_methods(src)
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/pages/") and path.endswith(".tsx")):
            continue
        fields: set[str] = set()
        for pattern in (
            r"Array\.isArray\(\s*(?:detail|record)\s*\.\s*([A-Za-z_$][\w$]*)\s*\)",
            r"\b(?:detail|record)\s*\??\.\s*([A-Za-z_$][\w$]*)\s*(?:\?\?|\|\|)\s*\[\]",
            r"\b(?:detail|record)\s*\??\.\s*([A-Za-z_$][\w$]*)\.map\(",
        ):
            fields |= set(re.findall(pattern, src))
        for field in sorted(fields & collections):
            if field in detail_keys:
                continue
            methods = api_methods.get(field, set())
            if methods and any(
                re.search(rf"\.\s*{re.escape(method)}\s*\(", src) for method in methods
            ):
                continue
            issues.setdefault(path, []).append(
                f"{path}: reads `{field}` from the detail envelope, but the "
                f"GET /api/.../:id response never serializes `{field}` (it returns "
                f"{', '.join(sorted(detail_keys))})"
                + (
                    f" and the page never calls {', '.join(sorted(methods))}() for the dedicated "
                    f"`/{field}` endpoint"
                    if methods
                    else ""
                )
                + f"; the region stays empty forever. Fetch the `/{field}` endpoint after the "
                f"detail load (or add the `{field}` array to the detail response) and set the "
                f"region's state from it."
            )
    return issues


def _author_id_ownership_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Owner-only controls compare the viewer's id to `author.id`, but every author object the
    backend serializes omits an id, so the comparison is always false."""
    pages_compare_owner = [
        path
        for path, src in sources.items()
        if path.startswith("frontend/src/")
        and path.endswith(".tsx")
        and re.search(r"\.author\s*(?:\?\.|\.)\s*id\b", src)
        and re.search(r"\b(?:isOwner|isQuestionOwner|owns\w*|canDelete|canAccept)\b", src)
    ]
    if not pages_compare_owner:
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("backend/src/") and path.endswith(".ts")):
            continue
        missing = False
        for fn in re.finditer(r"function\s+([A-Za-z_$][\w$]*)\s*\(", src):
            if "author" not in fn.group(1).lower():
                continue
            params_end = _match_paren(src, fn.end() - 1)
            open_brace = src.find("{", params_end)
            if open_brace < 0:
                continue
            body = src[open_brace : _match_brace(src, open_brace)]
            if not (
                re.search(r"\bdisplayName\b|\bdisplay_name\b", body)
                and re.search(r"\breputation\b", body)
            ):
                continue
            if re.search(r"\bid\s*:|\bid\s*,|\buserId\b|\buser_id\b", body):
                continue
            missing = True
            break
        if not missing:
            continue
        issues.setdefault(path, []).append(
            f"{path}: serializes author objects with only displayName/reputation and no id, but "
            f"the client gates owner-only controls (Delete, Accept answer) by comparing "
            f"`author.id` to the current user's id, so the comparison is always false and those "
            f"controls never render for the owner. Include the author's id (the row's "
            f"author_id) in every author object this module serializes."
        )
    return issues


def _live_suggestions_gated_by_submit_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A URL-driven search page that clears suggestions behind a submitted-query ref keeps the
    live suggestions region empty while the banner writes each keystroke into the URL."""
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        if "setSuggestions" not in src:
            continue
        if "location.search" not in src:
            continue
        gated = False
        for m in re.finditer(r"useEffect\s*\(", src):
            end = _match_paren(src, m.end() - 1)
            block = src[m.end() - 1 : end]
            if not re.search(r"setSuggestions\(\s*\[\s*\]\s*\)", block):
                continue
            if re.search(
                r"\b[A-Za-z_$][\w$]*(?:[Ss]ubmit|[Cc]ommit|[Ee]nter)[A-Za-z_$][\w$]*\.current\b",
                block,
            ):
                gated = True
                break
        if not gated:
            continue
        issues.setdefault(path, []).append(
            f"{path}: the suggestions effect clears the list whenever the query is considered "
            f"submitted (a submit/commit ref equals the term), but this page reads the query from "
            f"the URL and the banner writes every keystroke into the URL, so typing arrives as a "
            f"submitted query and the live suggestions region stays empty until Enter. Fetch "
            f"suggestions for the live query regardless of submitted state; only Enter commits "
            f"the results."
        )
    return issues


def _ts_type_end(src: str, start: int) -> int:
    """End of a TypeScript return-type expression (`{a: X} | {b: Y}`), skipping literals."""
    index = start
    while True:
        while index < len(src) and src[index].isspace():
            index += 1
        if index >= len(src):
            return index
        char = src[index]
        if char == "{":
            index = _match_brace(src, index)
        elif char == "(":
            index = _matching_paren(src, index)
        elif char == "<":
            depth = 0
            while index < len(src):
                if src[index] == "<":
                    depth += 1
                elif src[index] == ">":
                    depth -= 1
                    if depth == 0:
                        index += 1
                        break
                index += 1
        else:
            match = re.match(r"[A-Za-z_$][\w$.]*", src[index:])
            if not match:
                return index
            index += match.end()
        while index < len(src) and src[index].isspace():
            index += 1
        if index < len(src) and src[index] in "|&":
            index += 1
            continue
        return index


def _function_body(src: str, name: str) -> str | None:
    for fn in re.finditer(
        rf"(?:function\s+{re.escape(name)}\s*\(|"
        rf"(?:const|let|var)\s+{re.escape(name)}\s*=\s*(?:async\s*)?\()",
        src,
    ):
        params_end = _match_paren(src, fn.end() - 1)
        after = src[params_end:]
        typed = re.match(r"\s*:\s*", after)
        search_from = params_end
        if typed:
            type_start = params_end + typed.end()
            search_from = _ts_type_end(src, type_start)
            if src[search_from:].lstrip().startswith("=>"):
                # An arrow with a block body: the `{` after `=>` opens the body.
                search_from += src[search_from:].find("=>") + 2
        open_brace = src.find("{", search_from)
        if open_brace < 0:
            return None
        return src[open_brace : _match_brace(src, open_brace)]
    return None


def _vote_response_key_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """The vote route serializes the viewer's current vote as `vote`, but the vote response
    mapper the client installs on the endpoint only checks boolean keys, so aria-pressed never
    turns on after a vote."""
    backend = {
        path: src
        for path, src in sources.items()
        if path.startswith("backend/src/") and path.endswith(".ts")
    }
    backend_text = "\n".join(backend.values())
    if not re.search(r"""/upvote['"`]""", backend_text):
        return {}
    if not re.search(r"\bvote\s*:", backend_text):
        return {}
    api = sources.get("frontend/src/api.ts", "")
    if not api:
        return {}
    mappers = {
        match.group(1)
        for match in re.finditer(
            r"""read\(\s*post\([\s\S]{0,200}?/(?:up|down)vote[\s\S]{0,200}?\)\s*,\s*([A-Za-z_$][\w$]*)""",
            api,
        )
    }
    if not mappers:
        return {}
    bodies: list[str] = []
    for name in mappers:
        body = _function_body(api, name)
        if body is None:
            continue
        bodies.append(body)
        for call in re.finditer(r"\b([A-Za-z_$][\w$]*)\s*\(", body):
            callee = _function_body(api, call.group(1))
            if callee is not None:
                bodies.append(callee)
    text = "\n".join(bodies)
    if re.search(
        r"""\b(?:r|raw|res|value|data|payload|response)\s*(?:\?\.|\.|\[\s*['"])vote\b""",
        text,
    ):
        return {}
    return {
        "frontend/src/api.ts": [
            "frontend/src/api.ts: the vote route serializes the viewer's current vote as `vote` "
            "(1/0/-1), but the vote response mapper the client installs on that endpoint only "
            "checks boolean keys (`voted`, `upvoted`, `pressed`), so aria-pressed stays false "
            "after a vote. Read `raw.vote` (and numeric `my_vote`/`viewer_vote` fallbacks) in "
            "the vote response mapper."
        ]
    }


def _default_filtered_list_client_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A page that splits one list response into a boolean flag and its complement
    ("archived" and not) expects the complete collection; a list route whose absent
    query defaults to one state returns only half of it."""
    backend = {
        path: src
        for path, src in sources.items()
        if path.startswith("backend/src/") and path.endswith(".ts")
    }
    frontend = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))
    }
    if not backend or not frontend:
        return {}

    candidates: list[tuple[str, str]] = []  # (route, flag column)
    for src in backend.values():
        for route in re.finditer(r"""app\.get\(\s*["'`]([^"'`:]+)["'`]""", src):
            route_path = route.group(1)
            if not route_path.startswith("/api/"):
                continue
            block_start = src.find("{", route.end())
            if block_start < 0:
                continue
            block = src[block_start : _match_brace(src, block_start)]
            has_default = False
            for query in re.finditer(r"req\.query\.([A-Za-z_]\w*)", block):
                stmt_start = block.rfind(";", 0, query.start()) + 1
                stmt_end = block.find(";", query.start())
                if stmt_end < 0:
                    continue
                stmt = block[stmt_start:stmt_end]
                if re.search(r"\|\||\?\?", stmt) or re.search(r"(?<![?])\?(?![?.])", stmt):
                    has_default = True
                    break
            if not has_default:
                continue
            columns = set(re.findall(r"""["'`]([A-Za-z_]\w*)["'`]\s*=\s*\?""", block))
            columns |= set(
                re.findall(
                    r"""lower\(\s*(?:[A-Za-z_]\w*\.)?["'`]?([A-Za-z_]\w*)["'`]?\s*\)\s*=\s*\?""",
                    block,
                    re.I,
                )
            )
            for col in set(
                re.findall(r"""["'`]([A-Za-z_]\w*)["'`]\s*=\s*[01]\b""", block)
            ):
                states = set(
                    re.findall(
                        rf"""["'`]{re.escape(col)}["'`]\s*=\s*([01])\b""", block
                    )
                )
                if len(states) > 1:
                    columns.add(col)
            for col in columns:
                candidates.append((route_path, col))
    if not candidates:
        return {}

    # Helpers whose body reaches the list route, directly or through a path constant.
    helpers: dict[str, set[str]] = {}
    for src in frontend.values():
        constants = {
            name: value
            for name, value in re.findall(
                r"""(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*["'`](/api/[^"'`]+)["'`]""",
                src,
            )
        }
        for fn in re.finditer(
            r"(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(", src
        ):
            params_end = _match_paren(src, fn.end() - 1)
            open_brace = src.find("{", params_end)
            if open_brace < 0:
                continue
            body = src[open_brace : _match_brace(src, open_brace)]
            for route_path, _ in candidates:
                reached = route_path in body or any(
                    value == route_path and name in body
                    for name, value in constants.items()
                )
                if reached:
                    helpers.setdefault(route_path, set()).add(fn.group(1))
    if not helpers:
        return {}

    issues: dict[str, list[str]] = {}
    for path, src in frontend.items():
        if not path.endswith(".tsx"):
            continue
        for route_path, col in candidates:
            names = helpers.get(route_path, set())
            if not names:
                continue
            positive = re.search(
                rf"\.filter\(\s*\(?\s*([A-Za-z_$][\w$]*)\s*\)?\s*=>\s*\1\.{re.escape(col)}\b",
                src,
            )
            negative = re.search(
                rf"\.filter\(\s*\(?\s*([A-Za-z_$][\w$]*)\s*\)?\s*=>\s*!\s*\1\.{re.escape(col)}\b",
                src,
            )
            if not (positive and negative):
                # The page may route the field through a helper (`statusOf(order) === "paid"`
                # and `statusOf(order) !== "paid"`); the same split still needs the full list.
                status_fns = {
                    fn.group(1)
                    for fn in re.finditer(
                        r"(?:export\s+)?function\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)[^{]*\{",
                        src,
                    )
                    if re.search(
                        rf"\.{re.escape(col)}\b", _function_body(src, fn.group(1)) or ""
                    )
                }
                uses_in_filter = any(
                    re.search(rf"\.filter\([^;]{{0,240}}\b{re.escape(fn)}\(", src)
                    for fn in status_fns
                )
                comparisons = set(
                    re.findall(r"""===?\s*["']([A-Za-z][A-Za-z ]{1,40})["']""", src)
                ) | set(
                    re.findall(r"""!==?\s*["']([A-Za-z][A-Za-z ]{1,40})["']""", src)
                )
                if not (uses_in_filter and len(comparisons) >= 2):
                    continue
            unfiltered_calls = [
                name
                for name in names
                if re.search(rf"\b{re.escape(name)}\s*\(\s*\)", src)
            ]
            if not unfiltered_calls:
                continue
            # A helper the page also calls with a filter argument fetches the other
            # collection explicitly, so splitting the unfiltered response is fine.
            unfiltered_calls = [
                name
                for name in unfiltered_calls
                if not re.search(rf"\b{re.escape(name)}\s*\(\s*[^)\s]", src)
            ]
            if not unfiltered_calls:
                continue
            call = unfiltered_calls[0]
            issues.setdefault(path, []).append(
                f"{path}: splits one {route_path} response into `{col}` and not-`{col}` "
                f"collections, but calls {call}() without the filter and the route "
                f"defaults to one state, so the other collection is always empty. Load the "
                f"complete collection before splitting it, or pass the query that selects "
                f"each state explicitly."
            )
    return issues


def _field_picker_coverage_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A form where one text field opens a catalog picker and a sibling field of the
    same form only accepts free text: the catalog choices are unreachable there."""
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/pages/") and path.endswith(".tsx")):
            continue
        # Openers are conditional blocks that list catalog choices as buttons.
        gates: dict[str, str] = {}
        for match in re.finditer(r"\{([A-Za-z_$][\w$]*)\s*\?\s*\(", src):
            open_paren = match.end() - 1
            body = src[open_paren : _match_paren(src, open_paren)]
            if len(re.findall(r"<button\b", body)) < 1:
                continue
            if not re.search(r"\.map\s*\(|\.filter\s*\(|matches", body):
                continue
            gates[match.group(1)] = body
        if not gates:
            continue

        def opened_states(attrs: str) -> set[str]:
            states: set[str] = set()
            for setter in re.findall(r"\b(set[A-Za-z0-9_$]+)\s*\(\s*true\s*\)", attrs):
                for state in gates:
                    expected = "set" + state[0].upper() + state[1:]
                    if setter == expected:
                        states.add(state)
            return states

        open_fields: dict[str, set[str]] = {}
        plain_fields: list[str] = []
        for tag in re.finditer(r"<input\b", src):
            attrs = src[tag.end() : _jsx_tag_end(src, tag.end())]
            placeholder = re.search(r"""\bplaceholder\s*=\s*["']([^"']{1,60})["']""", attrs)
            if not placeholder:
                continue
            if re.search(
                r"""\btype\s*=\s*["'](?:password|hidden|checkbox|radio|date|number|email)["']""",
                attrs,
                re.I,
            ):
                continue
            states = opened_states(attrs)
            if states:
                open_fields[placeholder.group(1)] = states
            else:
                plain_fields.append(placeholder.group(1))
        if not open_fields or not plain_fields:
            continue
        if all(
            re.search(r"date|time|day", name, re.I) for name in open_fields
        ):
            # A lone calendar popup says nothing about the form's text lookups.
            continue
        opener = sorted(open_fields)
        opener_text = (
            f"`{opener[0]}` exposes"
            if len(opener) == 1
            else " and ".join(f"`{name}`" for name in opener) + " expose"
        )
        for name in plain_fields:
            issues.setdefault(path, []).append(
                f"{path}: `{name}` only accepts typed text while {opener_text} a choice "
                f"list on the same form; a value the page expects from its catalog cannot be "
                f"picked here, so a lookup by that name never matches. Give `{name}` the same "
                f"choice list."
            )
    return issues


def _suggestion_shape_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a client that expects grouped suggestions while the endpoint returns a flat list."""
    backend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("backend/src/") and path.endswith(".ts")
    )
    frontend = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))
    }
    if "suggestion" not in backend_text.lower():
        return {}
    flat = re.search(
        r"\bsuggestions\b[^;\n]*\bpush\s*\(|suggestions\s*:\s*\[|res\.json\(\s*\{\s*suggestions\b\s*\}",
        backend_text,
    )
    expects_grouped = any(
        re.search(r"suggestions\s*\.\s*(?:questions|tags)\b", src)
        for src in frontend.values()
    )
    handles_flat = re.search(
        r"""read\(\s*\w+\s*,\s*["']suggestions["']\s*\)|\.\s*suggestions\b""",
        "\n".join(frontend.values()),
    )
    if not (flat and expects_grouped) or handles_flat:
        return {}
    return {
        "frontend/src/api.ts": [
            "frontend/src/api.ts: expects suggestions grouped as `{ questions, tags }`, but the backend "
            "returns a flat `suggestions: [{ kind, id, label }]` list; split entries by `kind` "
            "(question/tag) instead, otherwise the suggestions region stays empty."
        ]
    }


def _tag_shape_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a tag normalizer that reads only record fields while the API sends plain names."""
    backend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("backend/src/") and path.endswith(".ts")
    )
    frontend_text = "\n".join(
        src
        for path, src in sources.items()
        if path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))
    )
    if "normalizetag" not in frontend_text.lower():
        return {}
    string_tags = re.search(
        r"\btags\s*\??\s*:\s*(?:string\s*\[\]|Array<\s*string\s*>)", backend_text
    ) or re.search(r'"tags"\s*:\s*\[[^\]"\\]*"', backend_text)
    if not string_tags:
        return {}
    normalizer = re.search(r"(?:const|function)\s+normalizeTag\b[\s\S]{0,900}?\n\};", frontend_text)
    body = normalizer.group(0) if normalizer else frontend_text
    if re.search(r"typeof\s+[A-Za-z_$][\w$]*\s*===\s*['\"]string['\"]", body):
        return {}
    return {
        "frontend/src/api.ts": [
            "frontend/src/api.ts: the backend serializes tags as plain names (`tags: string[]`), but "
            "normalizeTag reads only object fields (`raw.name`), so every tag action renders with an "
            "empty name. Accept both shapes — `typeof value === 'string' ? { name: value } : ...` — so "
            "tag links and `Tag <name>` regions carry the tag text."
        ]
    }


def _raw_response_shape_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag API clients that return raw snake_case payloads while pages read camelCase fields."""
    backend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("backend/src/") and path.endswith(".ts")
    )
    if not re.search(r"\bdisplay_name\b|\banswer_count\b|\bcreated_at\b|\bupdated_at\b", backend_text):
        return {}
    camel_re = re.compile(r"\.(?:displayName|answerCount|askedAt|modifiedAt|createdAt|authorReputation)\b")
    func_re = re.compile(r"export\s+(?:async\s+)?function\s+\w+[\s\S]*?\n\}")
    frontend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("frontend/src/")
    )
    if not camel_re.search(frontend_text):
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        raw_functions: list[str] = []
        for match in func_re.finditer(src):
            body = match.group(0)
            raw_return = re.search(
                r"return\s+data\.[A-Za-z_$][\w$]*\s*;|return\s+data\.[A-Za-z_$][\w$]*\s*\?\?",
                body,
            )
            if raw_return and not re.search(r"\bnormalize[A-Za-z0-9_$]*\s*\(", body):
                name = re.search(r"function\s+(\w+)", body)
                if name:
                    raw_functions.append(name.group(1))
        if raw_functions:
            issues.setdefault(path, []).append(
                f"{path}: the backend serializes snake_case fields (`display_name`, `answer_count`, "
                f"`created_at`), but {', '.join(raw_functions)} return the payload envelope raw while "
                f"pages read camelCase fields (`author.displayName`, `askedAt`, `answerCount`). Map each "
                f"response through a normalizer that accepts both spellings before returning it, "
                f"otherwise records render undefined values and the detail view can crash."
            )
    return issues


def _display_name_mapping_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a mapper that fills displayName only from the camelCase wire field."""
    backend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("backend/src/") and path.endswith(".ts")
    )
    if "display_name" not in backend_text:
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        for match in re.finditer(
            r"\bdisplayName\s*:\s{0,80}(?:record|raw|row|data|value|payload|item)\.displayName\b", src
        ):
            window = src[max(0, match.start() - 200) : match.end() + 200]
            if "display_name" in window:
                continue
            issues.setdefault(path, []).append(
                f"{path}: maps `displayName` only from the camelCase field, but the backend "
                f"serializes snake_case `display_name`; the mapped name stays null and the profile "
                f"action falls back to the email instead of showing the declared display name. Read "
                f"both spellings (`record.display_name ?? record.displayName`)."
            )
            break
    return issues


def _missing_vote_state_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a detail GET that never serializes the viewer's vote state the client binds."""
    backend = {
        path: src
        for path, src in sources.items()
        if path.startswith("backend/src/") and path.endswith(".ts")
    }
    if not re.search(r"""/upvote['"`]""", "\n".join(backend.values())):
        return {}
    frontend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("frontend/src/")
    )
    if not re.search(r"\.upvoted\b|\.currentUserVotePressed\b|aria-pressed", frontend_text):
        return {}
    vote_key = re.compile(r"\b(?:[A-Za-z_$][\w$]*)?(?:[Vv]ot|Pressed|pressed)[A-Za-z_$]*\s*:")
    issues: dict[str, list[str]] = {}
    for path, src in backend.items():
        detail_get = re.search(r"""\.get\(\s*['"`]/api/\w+/:id['"`]""", src)
        if detail_get and not vote_key.search(src):
            issues.setdefault(path, []).append(
                f"{path}: serves the record detail route but never serializes the viewer's vote "
                f"state (no `upvoted`/`currentUserVotePressed`), while the client binds aria-pressed "
                f"from it; after a reload the pressed state resets to false. Compute the viewer's vote "
                f"boolean server-side and include it in the detail payload."
            )
    return issues


def _date_wire_key_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a client that maps dates only from camelCase keys the backend never sends."""
    backend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("backend/src/") and path.endswith(".ts")
    )
    if not (
        re.search(r'"?\basked\b"?\s*:', backend_text)
        and re.search(r'"?\bmodified\b"?\s*:', backend_text)
    ):
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        if not re.search(r"\baskedAt\b|\bmodifiedAt\b", src):
            continue
        if "pick(" not in src and "record." not in src and "raw." not in src:
            continue  # a page consuming normalized records, not the wire mapper
        if re.search(r"""["']asked["']|\.\s*asked\b""", src):
            continue
        issues.setdefault(path, []).append(
            f"{path}: the backend serializes dates as `asked`/`modified`, but the client maps them only "
            f"from `askedAt`/`modifiedAt`; the detail renders blank dates and an edited record never "
            f"shows its edited marker. Read `asked`/`modified` (and their snake variants) as fallbacks."
        )
    return issues


def _comment_flag_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a comment serializer that omits canDelete while the client renders an owner action."""
    frontend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("frontend/src/")
    )
    if not re.search(r"\bcanDelete\b", frontend_text):
        return {}
    issues: dict[str, list[str]] = {}
    message = (
        "serializes comments (body + author) without canDelete, but the client renders the owner's "
        "Delete control from that flag; pass the viewer to the comment builder and serialize canDelete "
        "computed for the current viewer, or the Delete control never appears."
    )
    for path, src in sources.items():
        if not (path.startswith("backend/src/") and path.endswith(".ts")):
            continue
        builder = re.search(
            r"function\s+(buildComment\w*)\s*\([^)]*\)\s*(?::[^{]+)?\{([\s\S]*?)\n\}", src
        )
        if (
            builder
            and re.search(r"(?<![.\w$])body\s*:", builder.group(2))
            and re.search(r"(?<![.\w$])author\s*:", builder.group(2))
        ):
            if not re.search(r"\bcanDelete\b|\bcan_delete\b", builder.group(2)):
                issues.setdefault(path, []).append(f"{path}: {message}")
            continue
        callback = re.search(
            r"comments?\s*:\s*[\w.]+\.map\(\s*\(?\s*\w+\s*\)?\s*=>", src
        )
        if callback:
            segment = src[callback.end() : callback.end() + 500]
            if re.search(r"(?<![.\w$])body\s*:", segment) and not re.search(
                r"\bcanDelete\b|\bcan_delete\b", segment
            ):
                issues.setdefault(path, []).append(f"{path}: {message}")
    return issues


def _hardcoded_suggestion_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a client that hardcodes suggestion entries instead of rendering the API catalog."""
    backend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("backend/src/") and path.endswith(".ts")
    )
    if not re.search(r"""['"`]/api/[^'"`]*tags""", backend_text):
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        for match in re.finditer(
            r"(?:const|let|var)\s+([A-Z0-9_$]*SUGGEST[A-Z0-9_$]*)\s*(?::[^=]+)?=\s*\[", src
        ):
            window = src[match.end() : match.end() + 1600]
            names = re.findall(r"\bname\s*:\s*['\"][^'\"]+['\"]", window)
            if len(names) >= 2:
                issues.setdefault(path, []).append(
                    f"{path}: hardcodes suggestion entries in {match.group(1)} instead of rendering "
                    f"the tag catalog the API returns; remove the literal list — the suggestions "
                    f"region lists every tag the endpoint supplies, ranked, so no client-side tag "
                    f"names are needed."
                )
                break
    return issues


def _camel_from_snake(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(part[:1].upper() + part[1:] for part in rest if part)


def _snake_from_camel(name: str) -> str:
    return re.sub(r"(?<!^)([A-Z])", r"_\1", name).lower()


def _type_literal_fields(body: str) -> set[str]:
    """Field names declared directly in a TypeScript object type body."""
    names: set[str] = set()
    depth = 0
    quote = ""
    segment = ""
    for char in body:
        if quote:
            segment += char
            if char == quote:
                quote = ""
            continue
        if char in "\"'`":
            quote = char
            segment += char
            continue
        if char in "{[<(":
            depth += 1
            segment += char
            continue
        if char in "}]>)":
            depth -= 1
            segment += char
            continue
        if depth == 0 and char in ";,\n":
            match = re.match(r"\s*([A-Za-z_$][\w$]*)\??\s*:", segment)
            if match:
                names.add(match.group(1))
            segment = ""
            continue
        segment += char
    match = re.match(r"\s*([A-Za-z_$][\w$]*)\??\s*:", segment)
    if match:
        names.add(match.group(1))
    return names


def _ts_type_fields(src: str, type_expr: str, depth: int = 0) -> set[str]:
    """Resolve the field names of a TypeScript type expression (`Omit<X, "y">`, `X`, `{…}`)."""
    if depth > 4:
        return set()
    type_expr = type_expr.strip()
    intersection = [part.strip() for part in type_expr.split("&")]
    if len(intersection) > 1:
        fields: set[str] = set()
        for part in intersection:
            fields.update(_ts_type_fields(src, part, depth + 1))
        return fields
    omit = re.match(r"Omit<\s*([A-Za-z_$][\w$]*)\s*,\s*(.+?)>", type_expr)
    if omit:
        fields = _ts_type_fields(src, omit.group(1), depth + 1)
        omitted = set(re.findall(r"[\"']([^\"']+)[\"']", omit.group(2)))
        return fields - omitted
    if type_expr.startswith("{"):
        end = _match_brace(type_expr, 0)
        return _type_literal_fields(type_expr[1 : end - 1])
    match = re.fullmatch(r"[A-Za-z_$][\w$]*", type_expr)
    if not match:
        return set()
    name = type_expr
    for decl in re.finditer(rf"(?:export\s+)?(?:type|interface)\s+{re.escape(name)}\b\s*", src):
        rest = src[decl.end() :]
        stripped = rest.lstrip()
        offset = decl.end() + (len(rest) - len(stripped))
        if stripped.startswith("="):
            value = stripped[1:].lstrip()
            value_start = offset + 1 + (len(stripped) - 1 - len(value))
            if value.startswith("{"):
                body = src[value_start : _match_brace(src, value_start)]
                return _type_literal_fields(body[1:-1])
            end = src.find(";", value_start)
            if end == -1:
                return set()
            return _ts_type_fields(src, src[value_start:end].strip(), depth + 1)
        if stripped.startswith("{"):
            body = src[offset : _match_brace(src, offset)]
            return _type_literal_fields(body[1:-1])
    return set()


def _typed_parameter_fields(src: str, parameter: str, position: int | None = None) -> set[str]:
    signatures: list[tuple[int, int]] = []
    for fn in re.finditer(
        r"(?:export\s+)?(?:async\s+)?function\s+[A-Za-z_$][\w$]*\s*\(", src
    ):
        if position is not None and fn.start() > position:
            break
        signatures.append((fn.start(), _match_paren(src, fn.end() - 1)))
    for start, end in reversed(signatures):
        params = src[src.find("(", start) + 1 : end - 1]
        match = re.search(
            rf"\b{re.escape(parameter)}\s*:\s*([A-Za-z_$][\w$]*(?:<[^>]*>)?)", params
        )
        if match:
            return _ts_type_fields(src, match.group(1))
        if position is not None:
            break
    if position is not None:
        alias = None
        for match in re.finditer(
            rf"\bconst\s+{re.escape(parameter)}\s*=\s*[^;]*?\bas\s+([^;]+);", src[:position]
        ):
            alias = match
        if alias:
            return _ts_type_fields(src, alias.group(1).strip())
    return set()


def _matching_paren(src: str, start: int) -> int:
    """Index of the `)` matching the `(` at `start` (string-aware); len(src) if unbalanced."""
    depth = 0
    quote = ""
    escaped = False
    for index in range(start, len(src)):
        char = src[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
            continue
        if char in "\"'`":
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index
    return len(src)


def _argument_object(src: str, open_paren: int, commas_before: int) -> int | None:
    """Start index of a `{…}` argument after `commas_before` commas, or None."""
    end = _matching_paren(src, open_paren)
    if end <= open_paren:
        return None
    depth = 0
    quote = ""
    escaped = False
    commas = 0
    index = open_paren + 1
    while index < end:
        char = src[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
        elif char in "\"'`":
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "," and depth == 0:
            commas += 1
            if commas == commas_before:
                rest = src[index + 1 : end]
                stripped = rest.lstrip()
                if stripped.startswith("{"):
                    return index + 1 + (len(rest) - len(stripped))
                # A named payload (`send('POST', path, payload)`) resolves to its literal.
                ident = re.match(r"\s*([A-Za-z_$][\w$]*)\s*(?:[,)]|$)", rest)
                if ident:
                    declared = re.search(
                        rf"\b(?:const|let)\s+{re.escape(ident.group(1))}\b[^=]*=\s*\{{", src
                    )
                    if declared:
                        return declared.end() - 1
                return None
        index += 1
    return None


def _third_argument_object(src: str, open_paren: int) -> int | None:
    """Start index of a `{…}` third argument, or None when the call has another shape."""
    return _argument_object(src, open_paren, 2)


def _body_object_keys(src: str) -> set[str]:
    """Keys of request payload object literals (`const body = {…}` or inline `body: {…}`)."""
    keys: set[str] = set()
    declared = r"\bconst\s+body\s*(?::[^=]+)?=\s*\{"
    inline = r"\bbody\s*:\s*(?:JSON\s*\.\s*stringify\s*\(\s*)?\{"
    for match in re.finditer(f"(?:{declared}|{inline})", src):
        if match.group(0).lstrip().startswith("body"):
            window = src[max(0, match.start() - 400) : match.start()]
            if not re.search(
                r"\b\w*(?:[Ff]etch|[Rr]equest)\w*\s*(?:<[^>]*>)?\s*\(", window
            ):
                continue
        start = match.end() - 1
        literal = src[start : _match_brace(src, start)]
        keys.update(_json_object_keys(literal[1:-1]))
        for spread in re.finditer(r"\.\.\.\s*([A-Za-z_$][\w$]*)", literal):
            keys.update(_typed_parameter_fields(src, spread.group(1), start + spread.start()))
    for call in re.finditer(
        r"\bbody\s*:\s*JSON\s*\.\s*stringify\s*\(\s*([A-Za-z_$][\w$]*)\s*[,)]", src
    ):
        keys.update(_typed_parameter_fields(src, call.group(1), call.start()))
    # A JSON wrapper takes the payload as its second argument:
    # `postJson('/api/x', { key: value })` — the wrapper stringifies it.
    for call in re.finditer(r"\b([A-Za-z_$][\w$]*(?:Json|JSON))\s*(?:<[^>]*>)?\s*\(", src):
        start = _argument_object(src, call.end() - 1, 1)
        if start is None:
            continue
        literal = src[start : _match_brace(src, start)]
        keys.update(_json_object_keys(literal[1:-1]))
        for spread in re.finditer(r"\.\.\.\s*([A-Za-z_$][\w$]*)", literal):
            keys.update(_typed_parameter_fields(src, spread.group(1), start + spread.start()))
    # The template helper takes the payload as the third argument:
    # `request('POST', '/api/x', { key: value })`. `fetch`/`request` wrappers whose
    # second or third argument is an init/options object are not payloads.
    for call in re.finditer(
        r"\b(request|send|post|put|patch|del)\s*(?:<[^>]*>)?\s*\(", src
    ):
        start = _third_argument_object(src, call.end() - 1)
        if start is None:
            continue
        literal = src[start : _match_brace(src, start)]
        keys.update(_json_object_keys(literal[1:-1]))
        for spread in re.finditer(r"\.\.\.\s*([A-Za-z_$][\w$]*)", literal):
            keys.update(_typed_parameter_fields(src, spread.group(1), start + spread.start()))
    return keys


def _menu_child_link_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A two-level menu ("Order center → Ticket orders") exposes both links in the same nav."""
    chrome = sources.get("frontend/src/components.tsx", "")
    if not chrome:
        return {}
    plan_text = "\n".join(section.body for section in plan.sections)
    children: set[str] = set()
    for match in re.finditer(
        r"([A-Z][A-Za-z0-9]*(?: [A-Za-z][A-Za-z0-9]*){0,3}?)\s*leads?\s+to\s*"
        r"([A-Z][A-Za-z0-9]*(?: [A-Za-z][A-Za-z0-9]*){0,3}?)"
        r"(?=\s+(?:opens|shows|exposes|is|are|and|then|renders|contains|with|for|selects?|follows?)\b"
        r"|[.,;:()\n]|$)",
        plan_text,
    ):
        child = match.group(2).strip()
        if 2 <= len(child) <= 30 and not child.endswith(("s the", "the")):
            children.add(child)
    issues: list[str] = []
    for child in sorted(children):
        link = re.compile(
            rf"<Link\b[^>]*>\s*{re.escape(child)}\s*</Link>"
            rf"|<Link\b[^>]*aria-label=[\"']{re.escape(child)}[\"']"
        )
        found = list(link.finditer(chrome))
        if found:
            continue
        issues.append(
            f'frontend/src/components.tsx: the plan\'s menu leads to "{child}", but the navigation '
            f'landmark exposes no link with that name; a scenario follows the parent and child '
            f'inside the named navigation. Render both levels as links inside the same <nav>.'
        )
    return {"frontend/src/components.tsx": issues} if issues else {}


def _gated_menu_route_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A named menu rendered only on one route but linking to others unmounts on its own links."""
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        for nav in re.finditer(r"<nav\b[^>]*aria-label\s*=\s*[\"']([^\"']+)[\"'][^>]*>", src):
            name = nav.group(1)
            end = src.find("</nav>", nav.end())
            block = src[nav.end() : end if end != -1 else len(src)]
            prefix = src[max(0, nav.start() - 600) : nav.start()]
            gate = re.search(
                r"""(?:\blocation\.)?path(?:name)?\s*===?\s*["'](/[^"']*)["']""", prefix
            ) or re.search(r"""\bpath\s*===?\s*["'](/[^"']*)["']""", prefix)
            if not gate:
                continue
            mount = gate.group(1)
            targets = {
                match.group(1)
                for match in re.finditer(
                    r"""<Link\b[^>]*\b(?:href|to)\s*=\s*["'](/[^"'#?]*)["']""", block
                )
            }
            outside = sorted(
                target
                for target in targets
                if target != mount and not target.startswith(mount.rstrip("/") + "/")
            )
            if not outside:
                continue
            issues.setdefault(path, []).append(
                f'the "{name}" menu is mounted only when `location.path === "{mount}"`, but '
                f"it links to {', '.join(f'`{target}`' for target in outside)}; following that "
                f"link unmounts the menu, so a scenario that follows the parent and then looks "
                f"for the child inside the menu finds nothing. Render the menu on every route "
                f"it links to (or keep it mounted for the whole personal-center section)."
            )
            break
    return issues


def _named_surface_missing_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A surface a requirement says "remains visible" must be a named region on its page."""
    diagnostics: dict[str, list[str]] = {}
    pattern = re.compile(
        r"(?<![\w\"“])(?!The\b|A\b|An\b|This\b|Its\b|It\b|Each\b|Neither\b|Please\b)"
        r"([A-Z][A-Za-z0-9]*(?: [A-Za-z][A-Za-z0-9]*)+)\s+remains?\s+visible"
    )
    for section in plan.sections:
        src = sources.get(section.path, "")
        if not src or not section.path.endswith(".tsx"):
            continue
        for match in pattern.finditer(section.body):
            name = match.group(1).strip()
            region = re.compile(
                rf"<section\b[^>]*aria-label=[\"']{re.escape(name)}[\"']"
                rf"|<[A-Za-z][\w.]*\b[^>]*role=[\"']region[\"'][^>]*aria-label=[\"']{re.escape(name)}[\"']"
                rf"|<[A-Za-z][\w.]*\b[^>]*aria-label=[\"']{re.escape(name)}[\"'][^>]*role=[\"']region[\"']"
            )
            if region.search(src):
                continue
            diagnostics.setdefault(section.path, []).append(
                f'{section.path}: the requirement says "{name}" remains visible, but the page '
                f'renders no region with that accessible name; a heading alone is not a region. '
                f'Wrap the surface in <section aria-label="{name}">.'
            )
    return diagnostics


def _navigation_component_names(sources: dict[str, str]) -> set[str]:
    """Components whose definition renders a `<nav>`, used as layout wrappers."""
    names: set[str] = set()
    for src in sources.values():
        for match in re.finditer(r"(?:export\s+)?function\s+([A-Z][A-Za-z0-9_$]*)\s*\(", src):
            body = _function_body(src, match.group(1))
            if body and re.search(r"<nav\b", body):
                names.add(match.group(1))
    return names


def _navigation_landmark_spans(
    src: str, sources: dict[str, str]
) -> list[tuple[int, int]]:
    """Spans of literal `<nav>` elements and of layout wrappers that render one."""
    spans = [
        (match.start(), match.end())
        for match in re.finditer(r"<nav\b[\s\S]*?</nav>", src)
    ]
    for name in _navigation_component_names(sources):
        for match in re.finditer(rf"<{re.escape(name)}\b", src):
            close = src.find(f"</{name}>", match.end())
            if close >= 0:
                spans.append((match.start(), close + len(name) + 3))
    return spans


def _header_navigation_scope_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A header link the requirement says navigation exposes must live inside a nav landmark."""
    chrome = sources.get("frontend/src/components.tsx", "")
    if not chrome:
        return {}
    plan_text = "\n".join(section.body for section in plan.sections)
    names: set[str] = set()
    for match in re.finditer(
        r"\bnavigation\s+(?:exposes?|reveals?|shows?)\s+([^.;\n]+)", plan_text, re.I
    ):
        for part in re.split(r",|\band\b", match.group(1)):
            part = part.strip().strip('"“”')
            if 2 <= len(part) <= 30 and re.fullmatch(r"[A-Z][A-Za-z0-9 ]*", part):
                names.add(part)
    if not names:
        return {}
    nav_spans = _navigation_landmark_spans(chrome, sources)
    issues: list[str] = []
    for name in sorted(names):
        link = re.compile(
            rf"<Link\b[^>]*>\s*{re.escape(name)}\s*</Link>"
            rf"|<Link\b[^>]*aria-label=[\"']{re.escape(name)}[\"']"
        )
        if any(
            not any(start <= match.start() < end for start, end in nav_spans)
            for match in link.finditer(chrome)
        ):
            issues.append(
                f'frontend/src/components.tsx: renders the header link "{name}" outside the '
                f"navigation landmark; the requirement says navigation exposes it, so "
                f"getByRole('navigation').getByRole('link', {{ name: \"{name}\" }}) misses it. "
                f"Render the header links inside a <nav> element."
            )
    return {"frontend/src/components.tsx": issues} if issues else {}


def _response_alias_pair_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A normalizer that pairs `name_en` but not `nameEn` reads nothing from a camelCase API."""
    backend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("backend/src/")
    )
    if not backend_text.strip():
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        for call in re.finditer(r"\bpick\s*\(([^)]*)\)", src, re.S):
            aliases = set(re.findall(r"[\"']([^\"']+)[\"']", call.group(1)))
            if not aliases:
                continue
            # A presence guard (`pick(r, "class_name") !== undefined || pick(r, "className")
            # !== undefined`) pairs the spellings across two calls.
            window = src[max(0, call.start() - 300) : call.end() + 300]
            for alias in sorted(aliases):
                if not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", alias):
                    continue
                pair = _camel_from_snake(alias)
                if (
                    pair == alias
                    or pair in aliases
                    or f'"{pair}"' in window
                    or f"'{pair}'" in window
                    or not re.search(rf"\b{re.escape(pair)}\b", backend_text)
                ):
                    continue
                message = (
                    f"{path}: the normalizer's `pick` list pairs `{alias}` but not `{pair}`, "
                    f"which the backend serializes; a response carrying only `{pair}` is read "
                    f"as empty. List both spellings of the field."
                )
                bucket = issues.setdefault(path, [])
                if message not in bucket:
                    bucket.append(message)
    return issues


def _request_body_key_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a request field the backend reads as snake_case while the client sends only camelCase."""
    backend = {
        path: src
        for path, src in sources.items()
        if path.startswith("backend/src/") and path.endswith(".ts")
    }
    frontend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("frontend/src/")
    )
    issues: dict[str, list[str]] = {}

    def read_keys(src: str) -> set[str]:
        keys = set(
            re.findall(r"\b(?:raw|payload|body)\.([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b", src)
        )
        for match in re.finditer(r"const\s*\{([^}]*)\}\s*=\s*(?:req\.)?body\b", src):
            for item in match.group(1).split(","):
                key = item.split(":")[0].strip()
                if re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", key):
                    keys.add(key)
        return keys

    def read_all_keys(src: str) -> set[str]:
        keys = set(re.findall(r"\b(?:raw|payload|body)\.([A-Za-z_$][\w$]*)", src))
        for match in re.finditer(r"const\s*\{([^}]*)\}\s*=\s*(?:req\.)?body\b", src):
            for item in match.group(1).split(","):
                key = item.split(":")[0].strip()
                if re.fullmatch(r"[A-Za-z_$][\w$]*", key):
                    keys.add(key)
        return keys

    def sent_body_keys(src: str) -> set[str]:
        keys: set[str] = set()
        for match in re.finditer(r"JSON\.stringify\(\s*\{", src):
            brace = match.end() - 1
            end = _scan_balanced_end(src, brace, "{", "}")
            obj = src[brace:end]
            keys.update(re.findall(r"(?:^|[{,]\s*)([A-Za-z_$][\w$]*)\s*:", obj))
            keys.update(re.findall(r"(?:^|[{,]\s*)([A-Za-z_$][\w$]*)\s*(?=[,}])", obj))
        keys.update(_body_object_keys(src))
        return keys

    for path, src in backend.items():
        for key in sorted(read_keys(src)):
            camel = _camel_from_snake(key)
            if not camel or camel == key:
                continue
            # A match only when the client sends the camelCase twin as an object property
            # and never sends the snake_case key; reading `record.edit_summary` off a
            # response is not sending it.
            if re.search(rf"\b{re.escape(key)}\s*:", frontend_text) or camel not in frontend_text:
                continue
            if camel in src:  # the server also accepts the camelCase spelling
                continue
            if not re.search(rf"\b{re.escape(camel)}\s*[:,]", frontend_text):
                continue
            target = "frontend/src/api.ts" if "frontend/src/api.ts" in sources else next(iter(backend), path)
            message = (
                f"{target}: {path} reads the request field `{key}` from the body, but the client only "
                f"defines `{camel}`; that server-side field is always empty (or undefined). Send the value "
                f"under the exact key the server reads (`{key}`) on this request — map it in the client API "
                f"call instead of assuming the camelCase name crosses the wire."
            )
            bucket = issues.setdefault(target, [])
            if message not in bucket:
                bucket.append(message)

    # Same field, different names on each side: the client sends `edit_summary` while the
    # handler reads `body.summary`. The value is dropped before it reaches the server,
    # which is how revision reasons end up blank even though both forms exist.
    frontend = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))
    }
    sent: set[str] = set()
    senders: dict[str, str] = {}
    for path, src in frontend.items():
        keys = sent_body_keys(src)
        sent.update(keys)
        for key in keys:
            senders.setdefault(key, path)
    # A two-argument request helper (`post('/api/x', {…})`) posts its payload as the second
    # argument; those keys still answer the handlers' required-field checks even though the
    # generic "declared nowhere" scan above only follows the shared third-argument helper.
    posted: set[str] = set()
    for path, src in frontend.items():
        for call in re.finditer(r"\b(?:post|put|patch|del)\s*(?:<[^>]*>)?\s*\(", src):
            start = _argument_object(src, call.end() - 1, 1)
            if start is not None:
                posted.update(_json_object_keys(src[start + 1 : _match_brace(src, start) - 1]))
    if sent:
        for path, src in backend.items():
            if not re.search(r"\bapp\.(?:put|patch|post)\s*\(", src):
                continue
            reads = read_all_keys(src)
            for sent_key in sorted(sent):
                snake = _snake_from_camel(sent_key)
                if sent_key in reads or snake in reads:
                    continue
                for read_key in sorted(reads):
                    if len(read_key) < 4 or read_key == sent_key:
                        continue
                    lower_sent, lower_read = sent_key.lower(), read_key.lower()
                    if not lower_sent.endswith(lower_read):
                        continue
                    boundary = lower_sent[: -len(lower_read)]
                    if not boundary or boundary[-1] != "_":
                        continue
                    target = "frontend/src/api.ts" if "frontend/src/api.ts" in sources else senders.get(sent_key, path)
                    message = (
                        f"{target}: the client sends the request field `{sent_key}`, but {path} reads "
                        f"`{read_key}` from the body; the value never reaches the server, so the stored "
                        f"record keeps an empty value. Send the exact key the server reads (`{read_key}`) "
                        f"or read the key the client sends — use one spelling on both sides of this request."
                    )
                    bucket = issues.setdefault(target, [])
                    if message not in bucket:
                        bucket.append(message)
                    break

    # A key the client sends that no backend source declares at all: the handler cannot read
    # it, so a required form field arrives missing and the request is rejected.
    backend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("backend/src/")
    )
    for sent_key in sorted(sent) if backend_text.strip() else []:
        if re.search(rf"\b{re.escape(sent_key)}\b", backend_text):
            continue
        target = (
            "frontend/src/api.ts"
            if "frontend/src/api.ts" in sources
            else senders.get(sent_key, "")
        )
        if not target:
            continue
        message = (
            f"{target}: the client sends the request field `{sent_key}`, but no backend source "
            f"reads or declares that key; the server sees that field as missing even when the "
            f"form is complete. Send the exact key the handler reads (the server-side model's "
            f"own field name) or read `{sent_key}` in the handler."
        )
        bucket = issues.setdefault(target, [])
        if message not in bucket:
            bucket.append(message)

    # A required field the handler reads through aliases that the client sends under none of:
    # every complete submission reaches the 400 branch, so the form can never succeed.
    sent_lower = {key.lower() for key in sent} | {key.lower() for key in posted}
    for path, src in backend.items():
        for match in re.finditer(
            r"\bconst\s+([A-Za-z_$][\w$]*)\s*=\s*pick\s*\(\s*(?:req\.)?body\s*,\s*([^)]*)\)",
            src,
            re.S,
        ):
            name, arguments = match.group(1), match.group(2)
            if not re.search(rf"!\s*{re.escape(name)}\b", src):
                continue
            aliases = {
                alias.lower() for alias in re.findall(r"[\"']([^\"']+)[\"']", arguments)
            }
            if not aliases or aliases & sent_lower:
                continue
            target = "frontend/src/api.ts" if "frontend/src/api.ts" in sources else path
            message = (
                f"{target}: {path} requires `{name}` but reads it only from "
                f"{', '.join(f'`{alias}`' for alias in sorted(aliases))}; the client request "
                f"body sends none of those keys, so every complete submission is rejected as "
                f"missing a required field. Send one of those exact keys from the client (or "
                f"read the client's key) — the form's own field name must be on this list."
            )
            bucket = issues.setdefault(target, [])
            if message not in bucket:
                bucket.append(message)

    # A required field read directly from the body under a key the client never sends: the
    # handler's required check always trips (for example `body.identifier` while the client
    # posts `username`).
    for path, src in backend.items():
        required_reads: dict[str, str] = {}
        for match in re.finditer(
            r"\bconst\s+([A-Za-z_$][\w$]*)\s*=\s*[^;\n]*?\bbody\.([A-Za-z_$][\w$]*)", src
        ):
            required_reads.setdefault(match.group(1), match.group(2))
        for match in re.finditer(r"const\s*\{([^}]*)\}\s*=\s*(?:req\.)?body\b", src):
            for item in match.group(1).split(","):
                key = item.split(":")[0].strip()
                if re.fullmatch(r"[A-Za-z_$][\w$]*", key):
                    required_reads.setdefault(key, key)
        for name, key in sorted(required_reads.items()):
            if not re.search(rf"!\s*{re.escape(name)}\b", src):
                continue
            if key.lower() in sent_lower:
                continue
            target = "frontend/src/api.ts" if "frontend/src/api.ts" in sources else path
            message = (
                f"{target}: {path} requires the request field `{key}` (read as `body.{key}`) "
                f"but the client request body never sends that key; every submission fails the "
                f"required check. Send `{key}` from the client or read the key the client sends."
            )
            bucket = issues.setdefault(target, [])
            if message not in bucket:
                bucket.append(message)
    return issues


def _route_body_key_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a client request body whose field names differ from the route's declared body."""
    api = sources.get("frontend/src/api.ts")
    if not api:
        return {}
    contracts: dict[tuple[str, str], set[str]] = {}
    route_bullet = re.compile(r"(?m)^\s*-\s*`?(GET|POST|PUT|PATCH)\s+(/\S+?)`?\s*$")
    for section in plan.sections:
        body = section.body
        bullets = list(route_bullet.finditer(body))
        for index, match in enumerate(bullets):
            end = bullets[index + 1].start() if index + 1 < len(bullets) else len(body)
            block = body[match.end() : end]
            declared = re.search(r"Body:\s*`?\{([^}]*)`?", block)
            if not declared:
                continue
            keys: set[str] = set()
            for part in declared.group(1).split(","):
                name = re.split(r"[?:]", part.strip(), maxsplit=1)[0].strip()
                if re.fullmatch(r"[A-Za-z_$][\w$]*", name):
                    keys.add(name)
            if keys:
                path = re.sub(r":[\w$]+", ":x", match.group(2)).split("?", 1)[0]
                contracts[(match.group(1).upper(), path)] = keys
    if not contracts:
        return {}
    issues: dict[str, list[str]] = {}
    for call in re.finditer(r"\b(?:requestJson|request)\s*\(", api):
        start = call.end() - 1
        text = api[start : _scan_balanced_end(api, start, "(", ")")]
        url = re.match(r"\s*\(\s*([`'\"])((?:(?!\1).)*)\1", text, re.S)
        if not url:
            continue
        method_match = re.search(r"\bmethod\s*:\s*[\"'](get|post|put|patch)\b", text, re.I)
        method = (method_match.group(1) if method_match else "get").upper()
        if method not in {"POST", "PUT", "PATCH"}:
            continue
        sent: set[str] = set()
        for match in re.finditer(r"JSON\.stringify\(\s*\{", text):
            brace = match.end() - 1
            obj = text[brace : _scan_balanced_end(text, brace, "{", "}")]
            sent.update(re.findall(r"(?:^|[{,]\s*)([A-Za-z_$][\w$]*)\s*:", obj))
        if not sent:
            continue
        path = re.sub(r"\$\{[^}]*\}", ":x", url.group(2)).split("?", 1)[0].split("#", 1)[0]
        path = re.sub(r":[\w$]+", ":x", path)
        declared = contracts.get((method, path))
        if not declared:
            continue
        extra = sent - declared
        missing = declared - sent
        if not extra or not missing:
            continue
        issues.setdefault("frontend/src/api.ts", []).append(
            f"frontend/src/api.ts: this {method} request sends `{', '.join(sorted(extra))}`, but the "
            f"route contract for {path} declares the body `{{ {', '.join(sorted(declared))} }}`. The "
            f"mismatched value never reaches the handler, so the stored record keeps an empty field. "
            f"Send each value under the key the route declares (for example "
            f"`{next(iter(sorted(missing)))}: input.{next(iter(sorted(extra)))}`)."
        )
        break
    return issues


def _suggestion_self_filter_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a suggestions list that filters against the fragment being typed, hiding its own match."""
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        if "uggestion" not in src:
            continue
        helpers = set()
        for match in re.finditer(r"function\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)[^{]*\{", src):
            end = _scan_balanced_end(src, match.end() - 1, "{", "}")
            body = src[match.end() - 1 : end]
            if re.search(r"\.split\(\s*['\"]?\s*,\s*['\"]?\s*\)", body):
                helpers.add(match.group(1))
        fragment_vars: set[str] = set()
        for match in re.finditer(
            r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*[\w$]*Memo\(\s*\(\)\s*=>\s*([A-Za-z_$][\w$]*)\s*\(",
            src,
        ):
            if match.group(2) in helpers:
                fragment_vars.add(match.group(1))
        for match in re.finditer(
            r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*[\w$.]*\.split\(\s*['\"]?\s*,\s*['\"]?\s*\)",
            src,
        ):
            fragment_vars.add(match.group(1))
        if not fragment_vars:
            continue
        for match in re.finditer(r"(?:const|let)\s+([A-Za-z_$]*[Ss]uggest[A-Za-z_$]*)\s*=", src):
            start = src.find("{", match.end())
            if start == -1:
                continue
            end = _scan_balanced_end(src, start, "{", "}")
            block = src[start:end]
            hidden = sorted(
                name
                for name in fragment_vars
                if re.search(rf"\b{re.escape(name)}\.includes\(", block)
            )
            if not hidden:
                continue
            issues.setdefault(path, []).append(
                f"{path}: {match.group(1)} filters suggestions against {', '.join(hidden)}, which is built "
                f"from every comma-separated fragment including the text currently being typed; the tag "
                f"that equals the typed text therefore disappears from its own suggestion list. Offer the "
                f"matches for the active fragment and filter out only the already-committed tags (the "
                f"entries before the last comma)."
            )
            break
    return issues


def _jsx_element_spans(src: str, label: str) -> list[tuple[int, int]]:
    """Return the [start, end) spans of every JSX element whose aria-label is `label`."""
    spans: list[tuple[int, int]] = []
    for attr in re.finditer(
        rf"""aria-label\s*=\s*(?:"{re.escape(label)}"|'{re.escape(label)}'|\{{['"]{re.escape(label)}['"]\}})""",
        src,
    ):
        start = src.rfind("<", 0, attr.start())
        if start == -1:
            continue
        tag_match = re.match(r"<([A-Za-z][\w.-]*)", src[start:])
        if not tag_match:
            continue
        tag = tag_match.group(1)
        depth = 0
        for token in re.finditer(rf"</?{re.escape(tag)}\b[^>]*>", src[start:]):
            text = token.group(0)
            if text.startswith("</"):
                depth -= 1
                if depth == 0:
                    spans.append((start, start + token.end()))
                    break
            elif text.endswith("/>"):
                if depth == 0:
                    spans.append((start, start + token.end()))
                    break
            else:
                depth += 1
        else:
            spans.append((start, len(src)))
    return spans


def _provider_landmark_wrapper_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A provider that wraps `{children}` in a labeled landmark mounts that region on every
    route, on top of whatever region the page itself renders."""
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        if "Provider" not in src:
            continue
        for fn in re.finditer(r"(?:export\s+)?function\s+([A-Z][A-Za-z0-9_$]*)\s*\(", src):
            body = _function_body(src, fn.group(1)) or ""
            if "Provider" not in body or "{children}" not in body:
                continue
            for tag in re.finditer(r"<(section|nav|main|aside|header|footer|form)\b", body):
                attrs = body[tag.end() : _jsx_tag_end(body, tag.end())]
                label = re.search(r"""aria-label\s*=\s*["']([^"']{1,80})["']""", attrs)
                if not label:
                    continue
                close = body.find(f"</{tag.group(1)}>", tag.end())
                if close < 0 or "{children}" not in body[tag.end() : close]:
                    continue
                issues.setdefault(path, []).append(
                    f'{path}: `{fn.group(1)}` wraps `{{children}}` in '
                    f'`<{tag.group(1)} aria-label="{label.group(1)}">`; the provider sits above '
                    f"every route, so that region contains the header and the whole page on "
                    f"every screen and duplicates the page's own region of the same name — a "
                    f"region lookup then resolves several elements. Providers render context "
                    f"only; move the labeled region into the page that owns that surface."
                )
    return issues


def _region_control_nesting_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a control the plan reaches inside a named region but the page renders outside it."""
    issues: dict[str, list[str]] = {}
    for section in plan.sections:
        path = section.path
        if not path.endswith(".tsx") or path in TEMPLATE_OWNED or path not in sources:
            continue
        body = section.body
        regions = {
            name.strip()
            for name in re.findall(r"\bregion\s+[\"“]([^\"”]{2,60})[\"”]", body, re.I)
        }
        controls = {
            name.strip()
            for name in re.findall(
                r"\b(?:button|link|textbox|tab|dialog)\s+[\"“]([^\"”]{2,80})[\"”]", body, re.I
            )
        }
        if not regions or not controls:
            continue
        src = sources[path]
        for region in sorted(regions):
            spans = _jsx_element_spans(src, region)
            if not spans:
                continue
            for control in sorted(controls):
                if control in region:
                    continue
                # A name that appears as a seed/record value is rendered from data at
                # runtime, so its absence as a literal is not a defect.
                if re.search(rf'(?::|\[)\s*["“]{re.escape(control)}["”]', body):
                    continue
                if not re.search(
                    rf"{re.escape(control)}\s+(?:in|inside|within)\s+{re.escape(region)}\b",
                    body,
                    re.I,
                ) and not (
                    len(control.split()) >= 2
                    and re.search(
                        rf"{re.escape(region)}\b[^.\n]{{0,40}}?\b(?:exposes|offers)\b"
                        rf"[^.\n]{{0,40}}?{re.escape(control)}",
                        body,
                        re.I,
                    )
                ):
                    continue
                if any(src[start:end].count(control) > 0 for start, end in spans):
                    continue
                rendered = control in src
                issues.setdefault(path, []).append(
                    f'{path}: the scenario reaches "{control}" inside region "{region}", but this '
                    + (
                        "page renders that control outside the region element"
                        if rendered
                        else "page never renders that control inside it (a control in the "
                        "persistent header cannot satisfy a region-scoped lookup)"
                    )
                    + f'; move it inside the element that carries role="region" '
                    f'aria-label="{region}".'
                )
    return issues


def _named_outputs(text: str) -> set[str]:
    names: set[str] = set()
    for match in re.finditer(r"<[^>]*>", text):
        tag = match.group(0)
        if not re.search(r"""role\s*=\s*["'](?:status|alert)["']""", tag):
            continue
        label = re.search(r"""aria-label\s*=\s*["']([^"']+)["']""", tag)
        if label:
            names.add(label.group(1).strip())
    return names


def _nested_region_output_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a region nested in another that repeats the outer region's named status outputs."""
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        region_names = {
            name.strip()
            for name in re.findall(
                r"""role\s*=\s*["']region["'][^>]*?aria-label\s*=\s*["']([^"']+)["']""",
                src,
            )
        }
        region_names.update(
            name.strip()
            for name in re.findall(
                r"""aria-label\s*=\s*["']([^"']+)["'][^>]*?role\s*=\s*["']region["']""",
                src,
            )
        )
        if not region_names:
            continue
        spans: list[tuple[int, int, str]] = []
        for name in region_names:
            for start, end in _jsx_element_spans(src, name):
                spans.append((start, end, name))
        for outer_start, outer_end, outer_name in spans:
            for inner_start, inner_end, inner_name in spans:
                if inner_name == outer_name:
                    continue
                if not (outer_start < inner_start and inner_end < outer_end):
                    continue
                inner = src[inner_start:inner_end]
                outer_only = src[outer_start:inner_start] + src[inner_end:outer_end]
                shared = sorted(_named_outputs(outer_only) & _named_outputs(inner))
                if not shared:
                    continue
                issues.setdefault(path, []).append(
                    f'{path}: region "{inner_name}" renders inside region "{outer_name}" and both '
                    f'contain a {shared[0]!r} status; a lookup scoped to "{outer_name}" now matches '
                    f"two elements. Render the child-record list beside the parent region, not inside it."
                )
                break
            if path in issues:
                break
    return issues


def _body_block_split_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a record body split into sibling elements, which drops the whitespace between blocks."""
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".tsx", ".ts"))):
            continue
        if not re.search(r"\b(?:question|record|post|answer|comment|item|entry)\.body\b", src):
            continue
        if not re.search(r"\.split\(\s*/\s*\\n\{2,\}\s*/\s*\)|\.split\(\s*['\"]\\n\\n['\"]\s*\)", src):
            continue
        issues.setdefault(path, []).append(
            f"{path}: splits the record body on blank lines and renders the pieces as sibling "
            f"elements; a scoped text lookup reads the region's concatenated text, where the "
            f"whitespace between blocks disappears, so the seeded body string no longer appears. "
            f"Render the body as one pre-wrapped text node (or keep the original separator as text "
            f"between the blocks)."
        )
    return issues


def _gated_listed_control_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a control the requirements list for every reader but the page hides behind canEdit."""
    issues: dict[str, list[str]] = {}
    for section in plan.sections:
        path = section.path
        if not path.endswith(".tsx") or path in TEMPLATE_OWNED or path not in sources:
            continue
        src = sources[path]
        prose = [
            line
            for line in section.body.splitlines()
            if line.strip() and not line.lstrip().startswith("-")
        ]
        for match in re.finditer(
            r"\{[^{}\n]{0,120}?\b(?:canEdit|can_edit|isOwner|is_owner)\b[^{}\n]{0,120}?&&\s*\(?",
            src,
        ):
            window = src[match.end() : match.end() + 700]
            name = None
            for tag in ("button", "a", "Link"):
                hit = re.search(rf">\s*([A-Z][^<>{{}}]{{1,50}}?)\s*</{tag}>", window)
                if hit:
                    name = re.sub(r"\s+", " ", hit.group(1)).strip()
                    break
            if not name:
                continue
            if not re.search(
                rf"""\b(?:Button|Link)\s+["“]{re.escape(name)}["”]""", section.body
            ):
                continue
            for line in prose:
                for sentence in re.split(r"(?<=[.;])\s+", line):
                    if name.lower() not in sentence.lower():
                        continue
                    if re.search(r"\bowners?\b", sentence, re.I):
                        continue
                    issues.setdefault(path, []).append(
                        f"{path}: renders {name!r} only when the viewer owns the record, but the "
                        f"requirement lists that control in the record region for every reader "
                        f"({sentence.strip()[:120]}…). Render the listed control in every runtime "
                        f"state; a capability flag disables or redirects the action, it never "
                        f"removes the control the scenario looks up."
                    )
                    break
                if path in issues:
                    break
            if path in issues:
                break
    return issues


def _date_output_label_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a date status whose field name exists only as aria-label, never as visible text."""
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        for match in re.finditer(r"<(output|span|p|div)\b[^>]*>", src):
            tag = match.group(0)
            if not re.search(r"""role\s*=\s*["']status["']""", tag):
                continue
            label = re.search(r"""aria-label\s*=\s*["']([^"']{1,40})["']""", tag)
            if not label:
                continue
            name = label.group(1).strip()
            closing = src.find(f"</{match.group(1)}>", match.end())
            content = src[match.end() : closing] if closing != -1 else ""
            if not re.search(r"format|Date\(|createdAt|askedAt|modifiedAt|updatedAt", content):
                continue
            visible = re.sub(r"\{[^{}]*\}", "", content)
            if name.lower() in visible.lower():
                continue
            prefix = src[max(0, match.start() - 220) : match.start()]
            prefix_text = re.sub(r"\{[^{}]*\}", " ", prefix)
            prefix_text = re.sub(r"<[^>]*>", " ", prefix_text)
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", prefix_text):
                continue
            issues.setdefault(path, []).append(
                f"{path}: the date output for {name!r} has that name only as aria-label; a reader "
                f"looking for the visible label cannot find it. Render {name!r} as visible text next "
                f"to the date (a sibling label or a prefix inside the output), because a name that "
                f"exists only in an attribute is not readable text."
            )
            break
    return issues


def _vote_cancel_value_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag an upvote control that sends -1 to cancel its vote when -1 means a downvote."""
    issues: dict[str, list[str]] = {}
    call = re.compile(
        r"\b[A-Za-z_$]*[vV]ote[A-Za-z0-9_$]*\s*\([^()]{0,80}?"
        r"\.(?:voted|upvoted|myVote|viewerVote)\s*\?\s*-\s*1\s*:\s*1\b"
    )
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        if 'Down vote' not in src and "Down vote" not in src:
            continue
        if not call.search(src):
            continue
        issues.setdefault(path, []).append(
            f"{path}: the upvote control sends `-1` when the viewer has already upvoted, but this "
            f"page also has a Down vote control, so `-1` names the downvote direction: the endpoint "
            f"either records a downvote (score falls by two) or rejects it (score stays), and the "
            f"second click never restores the original score. A vote endpoint toggles the value it "
            f"receives; click Up vote again with `1` to remove the upvote, and send `-1` only for "
            f"Down vote."
        )
    return issues


def _field_name_paraphrase_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a field whose accessible name paraphrases the control name the plan requires."""
    issues: dict[str, list[str]] = {}
    for section in plan.sections:
        path = section.path
        if not path.endswith(".tsx") or path in TEMPLATE_OWNED or path not in sources:
            continue
        body = section.body
        required = re.search(
            r"Required controls for this page[^\n]*\n((?:- `[^`]+`:[^\n]*\n?)+)", body
        )
        if not required:
            continue
        layout = re.search(r"The persistent Layout owns ([^.\n]*?)\.", body)
        layout_names = (
            {name.strip() for name in re.findall(r'"([^"]{2,80})"', layout.group(1))}
            if layout else set()
        )
        src = sources[path]
        reported: set[str] = set()
        for match in re.finditer(r'(textbox|searchbox)\s+"([^"]{2,80})"', required.group(1)):
            role, name = match.group(1), match.group(2).strip()
            if name in layout_names or name in reported or any(ch in name for ch in "<>{}$"):
                continue
            exact = (
                re.search(rf'aria-label\s*=\s*["\']{re.escape(name)}["\']', src)
                or re.search(rf'\blabel\s*=\s*["\']{re.escape(name)}["\']', src)
                or re.search(rf">\s*{re.escape(name)}\s*</label>", src)
            )
            if exact:
                continue
            near: str | None = None
            for label in re.finditer(
                r"<(?:input|textarea|select)\b[^>]*aria-label\s*=\s*[\"']([^\"']+)[\"']", src
            ):
                if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", label.group(1), re.I):
                    near = label.group(1)
                    break
            if near is None:
                continue
            reported.add(name)
            issues.setdefault(path, []).append(
                f'{path}: the plan requires {role} "{name}", but this page labels the field '
                f'"{near}". The scenario looks the field up by its exact accessible name, so the '
                f'lookup finds nothing. Give the field `aria-label="{name}"`.'
            )
    return issues


def _single_error_slot_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag one error string reused for two messages the plan says appear together."""
    issues: dict[str, list[str]] = {}
    for section in plan.sections:
        path = section.path
        if not path.endswith(".tsx") or path in TEMPLATE_OWNED or path not in sources:
            continue
        body = section.body
        src = sources[path]
        calls: dict[str, list[str]] = {}
        for match in re.finditer(
            r"\b(set[A-Z][A-Za-z0-9_$]*)\s*\(\s*([\"'])([^\"'\n]{4,120})\2\s*\)", src
        ):
            messages = calls.setdefault(match.group(1), [])
            if match.group(3) not in messages:
                messages.append(match.group(3))
        for setter, messages in calls.items():
            if len(messages) < 2:
                continue
            pair = None
            for index, first in enumerate(messages):
                for second in messages[index + 1 :]:
                    if re.search(
                        rf"{re.escape(first)}\s+and\s+{re.escape(second)}"
                        rf"|{re.escape(second)}\s+and\s+{re.escape(first)}",
                        body,
                    ):
                        pair = (first, second)
                        break
                if pair:
                    break
            if not pair:
                continue
            issues.setdefault(path, []).append(
                f"{path}: the plan says the form shows both {pair[0]!r} and {pair[1]!r} together, "
                f"but both messages are written through the same single-value {setter}, so each "
                f"validation replaces the previous one and only one message is visible. Keep a "
                f"per-field error map (or render each message from its own state) so every failed "
                f"field message is shown at once."
            )
    return issues


def _revision_body_missing_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a revision history that renders only the summary, not the old/new body."""
    plan_text = (plan.shared + "\n" + "\n".join(s.body for s in plan.sections)).lower()
    if not (
        "old/new body" in plan_text
        or ("old body" in plan_text and "new body" in plan_text)
    ):
        return {}
    body_field = re.compile(
        r"\b(?:old_body|new_body|oldBody|newBody|bodyBefore|bodyAfter|previousBody|proposedBody)\b"
    )
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        if "revision" not in src.lower():
            continue
        spans = _jsx_element_spans(src, "Revision history")
        if not spans:
            continue
        if any(body_field.search(src[start:end]) for start, end in spans):
            continue
        issues.setdefault(path, []).append(
            f"{path}: the plan requires the revision history to show the reason and the old/new "
            f"body, but the rendered revisions inside region \"Revision history\" never read a body "
            f"field (oldBody/newBody/old_body/new_body). Render each revision's previous and current "
            f"body next to its summary and timestamp, because the scenario checks that history "
            f"contains both bodies."
        )
    return issues


def _vote_toggle_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a vote control whose pressed state falls back to the clicked direction."""
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        if not re.search(
            r"\b(?:outcome|result|payload|response|state)\.(?:upvoted|voted|pressed)\s*\?\s*1\s*:\s*value\b",
            src,
        ):
            continue
        issues.setdefault(path, []).append(
            f"{path}: sets the vote control's active state to `outcome.upvoted ? 1 : value`, so when "
            f"the server removes the vote (upvoted=false) the control falls back to the clicked "
            f"direction and stays pressed. Set the active state from the vote value the response "
            f"carries (`voted ? 1 : 0`, or a numeric userVote), never from the clicked direction."
        )
    return issues


def _delta_vote_replacement_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a list entry replaced wholesale by a vote response that may carry only the delta."""
    issues: dict[str, list[str]] = {}
    assignment = re.compile(
        r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*await\s+([A-Za-z_$][\w$]*)\s*\("
    )
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        for match in assignment.finditer(src):
            if "vote" not in match.group(2).lower():
                continue
            variable = match.group(1)
            window = src[match.end() : match.end() + 700]
            if not re.search(rf"\?\s*{re.escape(variable)}\s*:\s*[A-Za-z_$]", window):
                continue
            issues.setdefault(path, []).append(
                f"{path}: replaces a list entry with the whole `{variable}` returned by a vote call. A "
                f"vote endpoint often returns only the delta (score, voted, author reputation), so "
                f"replacing the record drops its body, author and capabilities, and the answer region "
                f"loses its accessible name. Merge the changed fields into the existing record — score, "
                f"pressed state, and the author reputation the response reports (`authorReputation` into "
                f"the entry's embedded `author.reputation`, which drives the visible Reputation status) — "
                f"or serialize the full record in the vote response."
            )
            break
    return issues


def _absolute_aggregate_overwrite_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a vote route that replaces a seeded aggregate column with a child-table SUM."""
    issues: dict[str, list[str]] = {}
    seed = sources.get("backend/src/seed.ts", "")
    if not seed:
        return issues
    update = re.compile(
        r'UPDATE\s+["\'`]?(\w+)["\'`]?\s+SET\s+["\'`]?(\w+)["\'`]?\s*=\s*\?',
        re.I,
    )
    for path, src in sources.items():
        if not (path.startswith("backend/src/") and path.endswith(".ts")):
            continue
        for match in update.finditer(src):
            table, column = match.group(1), match.group(2)
            window = src[max(0, match.start() - 800) : match.start()]
            if not re.search(r"\bSUM\s*\(", window, re.I):
                continue
            if not re.search(rf"\b{re.escape(column)}\s*:\s*-?[1-9]\d*\b", seed):
                continue
            issues.setdefault(path, []).append(
                f'{path}: `UPDATE "{table}" SET "{column}" = ?` stores the result of a `SUM(...)` '
                f"over a child table, so the seeded base {column} is discarded the first time anyone "
                f'votes (the seed already sets "{column}" to a non-zero value that has no child rows). '
                f'Adjust the stored value relative to itself (`SET "{column}" = "{column}" + ?`) or add '
                f"the seeded base to the aggregate."
            )
            break
    return issues


def _field_error_envelope_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a client that drops the per-field `errors` object a backend sends."""
    backend_text = "\n".join(
        src for path, src in sources.items() if path.startswith("backend/src/") and path.endswith(".ts")
    )
    field_messages: set[str] = set()
    for match in re.finditer(r"\berrors\s*:\s*\{([^}]*)\}", backend_text):
        for message in re.findall(r":\s*[\"'`]([^\"'`]{10,})[\"'`]", match.group(1)):
            field_messages.add(message)
    if not field_messages:
        return {}
    top_errors = set(
        re.findall(r'\berror\s*:\s*["\'`]([^"\'`]{4,})["\'`]', backend_text)
    )
    frontend = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))
    }
    if any(
        re.search(
            r"(?:data|body|response|payload|raw|json|result)\s*\.\s*errors\b"
            r"|\[\s*[\"']errors[\"']\s*\]"
            r"|\{\s*errors\s*(?::\s*\w+)?\s*\}\s*=",
            src,
        )
        for src in frontend.values()
    ):
        return {}  # the client already reads the field errors
    keyed: dict[str, str] = {}
    for path, src in frontend.items():
        if not path.endswith(".tsx"):
            continue
        for comparison in re.finditer(
            r"\.(?:includes|startsWith)\(\s*([\"'`])([^\"'`]{8,})\1\s*\)"
            r"|===\s*([\"'`])([^\"'`]{8,})\3",
            src,
        ):
            probe = comparison.group(2) or comparison.group(4)
            if (
                probe
                and any(probe in message for message in field_messages)
                and not any(probe in message for message in top_errors)
            ):
                keyed[path] = probe
                break
    if not keyed:
        return {}
    issues: dict[str, list[str]] = {}
    mapper = next(
        (
            path
            for path, src in frontend.items()
            if path.endswith(".ts")
            and re.search(r"throw new \w*Error\(message", src)
            and re.search(r"\.error\b", src)
        ),
        None,
    )
    probe = next(iter(keyed.values()))
    message = (
        "builds the thrown error from the response's top-level `error` text only, but the backend "
        f"also sends per-field messages under `errors` (the page keys on {probe!r}), so that branch "
        "never runs and the form shows the generic message. Read the `errors` object's string values "
        "into the thrown message (before falling back to `error`)."
    )
    if mapper:
        issues[mapper] = [f"{mapper}: {message}"]
    else:
        path = next(iter(keyed))
        issues[path] = [f"{path}: {message}"]
    return issues


def _detail_delta_guard_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a detail guard that accepts a vote delta, so the vote replaces the loaded record."""
    issues: dict[str, list[str]] = {}
    frontend = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))
    }
    for path, src in frontend.items():
        for guard in re.finditer(
            r"function\s+(is\w+)\s*\(\s*value\s*:\s*unknown\s*\)\s*:\s*value\s+is\s+[^{]+\{([\s\S]*?)\n\}",
            src,
        ):
            name, body = guard.group(1), guard.group(2)
            fragment = next(
                (found for found in re.findall(r"return\s*([\s\S]*?);", body) if "Array.isArray(" in found),
                "",
            ).strip()
            if fragment.startswith("(") and fragment.endswith(")"):
                fragment = fragment[1:-1]
            parts = [part.strip() for part in fragment.split("&&") if part.strip()]
            if not parts or not all("Array.isArray(" in part for part in parts):
                continue
            for use in re.finditer(rf"\b{re.escape(name)}\s*\(\s*\w+\s*\)", src):
                window = src[max(0, use.start() - 500) : use.start()]
                if not re.search(r"await\s+[\w$.]*[Vv]ote[\w$.]*\s*\(", window):
                    continue
                issues.setdefault(path, []).append(
                    f"{path}: `{name}` accepts any normalized detail because it only tests arrays "
                    f"the normalizer always fills, but the vote handler uses it to decide that the "
                    f"vote response is a full record and replaces the loaded one. The delta carries no "
                    f"id/title, so the record no longer matches the route id and the page renders "
                    f"empty. Require the identity fields (`id` and `title`) in the guard, or merge the "
                    f"vote response into the loaded record instead of replacing it."
                )
                break
    return issues


def _subresource_collection_unfetched_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A page renders a sub-resource collection from a detail record the detail endpoint
    never serializes, and never calls the dedicated collection endpoint."""
    detail_keys: set[str] = set()
    parsed = False
    collections: set[str] = set()
    for path, src in sources.items():
        if not (path.startswith("backend/src/") and path.endswith(".ts")):
            continue
        keys = _detail_response_keys(src)
        if keys and ({"id", "title", "name"} & keys):
            detail_keys |= keys
            parsed = True
        for match in re.finditer(
            r"app\.(?:get|post|put|patch|delete)\(\s*(['\"`])(/api/[^'\"`]+)\1", src
        ):
            route = match.group(2).rstrip("/")
            if not re.search(r"/:[A-Za-z_]\w*/", route + "/"):
                continue  # a list route, not a sub-resource of a detail route
            last = route.rsplit("/", 1)[-1]
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", last):
                collections.add(last)
    if not parsed or not collections:
        return {}
    api_methods: dict[str, set[str]] = {}
    if "frontend/src/api.ts" in sources:
        api_methods = _api_route_methods(sources["frontend/src/api.ts"])
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/pages/") and path.endswith(".tsx")):
            continue
        fields: set[str] = set()
        for pattern in (
            r"Array\.isArray\(\s*[A-Za-z_$][\w$]*\s*\.\s*([A-Za-z_$][\w$]*)\s*\)",
            r"\b[A-Za-z_$][\w$]*\s*\??\.\s*([A-Za-z_$][\w$]*)\s*(?:\?\?|\|\|)\s*\[\]",
            r"\b[A-Za-z_$][\w$]*\s*\??\.\s*([A-Za-z_$][\w$]*)\.map\(",
        ):
            fields |= set(re.findall(pattern, src))
        for field in sorted(fields & collections):
            if field in detail_keys:
                continue
            methods = api_methods.get(field, set())
            if methods and any(
                re.search(rf"\.\s*{re.escape(method)}\s*\(", src) for method in methods
            ):
                continue
            issues.setdefault(path, []).append(
                f"{path}: renders `{field}` from the loaded record, but the detail response does "
                f"not serialize `{field}` and the page never calls "
                + (
                    f"{', '.join(sorted(methods))}() for the dedicated `/{field}` endpoint"
                    if methods
                    else f"the `/{field}` endpoint"
                )
                + f"; the region stays empty. Fetch `/{field}` after the detail load (or add "
                f"`{field}` to the detail response) and render it from that result."
            )
    return issues


def _edited_marker_missing_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """The page keys the edited marker on `edited`, but the detail payload never serializes it."""
    detail_keys: set[str] = set()
    parsed = False
    for path, src in sources.items():
        if path.startswith("backend/src/") and path.endswith(".ts"):
            keys = _detail_response_keys(src)
            if keys:
                detail_keys |= keys
                parsed = True
    if not parsed or {"edited", "isEdited", "is_edited"} & detail_keys:
        return {}
    if not ({"revisions", "timeline", "history"} & detail_keys):
        return {}
    pages = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/pages/") and path.endswith(".tsx")
    }
    if not any(re.search(r"\b[\w$]+\.(?:edited|isEdited|is_edited)\b", src) for src in pages.values()):
        return {}
    api = sources.get("frontend/src/api.ts", "")
    if not api:
        return {}
    mappings = re.findall(r"\bedited\s*:[^,;\n{}]*", api)
    if not mappings:
        return {}
    if any("revision" in mapping.lower() for mapping in mappings):
        return {}
    return {
        "frontend/src/api.ts": [
            "frontend/src/api.ts: maps `edited` only from a raw field, but the detail payload never "
            "serializes it (it serializes the revisions), so a page's edited marker never renders "
            "after an edit. Derive it from the serialized revisions (`edited: revisions.length > 0`) "
            "or serialize `edited` in the detail response."
        ]
    }


def _detail_vote_state_missing_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """The page renders a persisted pressed vote state, but the detail payload omits it."""
    plan_text = "\n".join(section.body for section in plan.sections).lower()
    if "up vote" not in plan_text and "aria-pressed" not in plan_text:
        return {}
    detail_keys: set[str] = set()
    parsed = False
    owner: str | None = None
    for path, src in sources.items():
        if not (path.startswith("backend/src/") and path.endswith(".ts")):
            continue
        keys = _detail_response_keys(src)
        if keys:
            detail_keys |= keys
            parsed = True
            owner = path
    if not parsed:
        return {}
    vote_keys = {
        "upvoted",
        "voted",
        "pressed",
        "myVote",
        "my_vote",
        "userVote",
        "user_vote",
        "viewerVote",
        "viewer_vote",
        "votes",
        "vote",
    }
    if detail_keys & vote_keys:
        return {}
    pressed = re.compile(
        r"aria-pressed\s*=\s*\{[^}]*\.(?:myVote|my_vote|userVote|user_vote|upvoted|voted)\b"
    )
    page = next(
        (
            path
            for path, src in sources.items()
            if path.startswith("frontend/src/pages/")
            and path.endswith(".tsx")
            and pressed.search(src)
        ),
        None,
    )
    if page is None or owner is None:
        return {}
    return {
        owner: [
            f"{owner}: the page renders the viewer's pressed vote state from the loaded record, "
            f"but the GET /api/.../:id response serializes no vote state "
            f"({page} binds aria-pressed to the record's vote field). After a reload every vote "
            f"control resets to unpressed. Include the viewer's vote in the detail response, "
            f"computed for the current session (e.g. `upvoted`)."
        ]
    }


def _tag_catalog_filtered_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """The tag suggestion endpoint filters by the typed text, but the plan requires the catalog."""
    plan_text = (plan.shared + "\n" + "\n".join(section.body for section in plan.sections)).lower()
    if "tag catalog" not in plan_text:
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("backend/src/") and path.endswith(".ts")):
            continue
        for route in re.finditer(
            r"""app\.get\(\s*(['"`])(/api/[^'"`]*tags[^'"`]*)\1[^)]*\)\s*=>\s*\{""", src
        ):
            open_brace = route.end() - 1
            body = src[open_brace : _match_brace(src, open_brace)]
            if not re.search(r"req\.query", body):
                continue
            if not re.search(r"instr\s*\(\s*lower\(|LIKE\s+lower\(", body, re.I):
                continue
            issues.setdefault(path, []).append(
                f"{path}: the {route.group(2)} suggestion endpoint filters the tag list by the "
                f"typed text, but the plan requires the tag suggestion region to list the tag "
                f"catalog (all seeded tag names, best matches first). Returning only matches for "
                f"the current text hides the other tags from the suggestion list. Return every tag "
                f"ranked; let the client filter out only already-committed fragments."
            )
            break
    return issues


def _email_derived_name_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a registration that synthesizes a display name from the email local part."""
    plan_text = "\n".join(section.body for section in plan.sections)
    if not (
        re.search(r"registered email", plan_text, re.I)
        and re.search(r"display[ _]?name", plan_text, re.I)
    ):
        return {}
    issues: dict[str, list[str]] = {}
    local_part = re.compile(r"""split\(\s*['"]@['"]\s*\)\s*\[0\]""")
    for path, src in sources.items():
        if not path.startswith("backend/src/"):
            continue
        for match in local_part.finditer(src):
            statement = src[max(0, match.start() - 120) : match.end() + 120]
            derives_display = re.search(
                r"display[ _]?name\s*[:=][^\n;]{0,80}\blocalPart\b", statement, re.I
            ) or re.search(
                r"display[ _]?name\s*[:=][^\n;]{0,80}split\(\s*['\"]@", statement, re.I
            )
            if not derives_display:
                continue
            issues.setdefault(path, []).append(
                f"{path}: derives the profile name from the email local part. The requirement shows the "
                f"registered email as the profile action when no display name was entered, so store an "
                f"empty display name on registration (`''`) and let the UI fall back to the email; never "
                f"synthesize a name from the address."
            )
            break
    return issues


def _hardcoded_false_capability_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a viewer capability flag serialized as the constant false."""
    flags: set[str] = set()
    for path, src in sources.items():
        if path.startswith("frontend/src/") and path.endswith((".ts", ".tsx")):
            flags.update(
                re.findall(r"\b(can[A-Z][A-Za-z0-9]*|is[A-Z][A-Za-z0-9]*)\s*:\s*boolean", src)
            )
    issues: dict[str, list[str]] = {}
    for flag in sorted(flags):
        names = {flag, _snake_from_camel(flag)}
        occurrences: list[tuple[str, str]] = []
        for path, src in sources.items():
            if not path.startswith("backend/src/"):
                continue
            for match in re.finditer(
                r"\b(?:" + "|".join(map(re.escape, names)) + r")\s*:\s*([^,\n}]+)", src
            ):
                occurrences.append((path, match.group(1).strip()))
        if not occurrences:
            continue
        if any(value not in {"false", "true", "0", "1"} for _, value in occurrences):
            continue
        for path, value in occurrences:
            if value not in {"false", "0"}:
                continue
            issues.setdefault(path, []).append(
                f"{path}: serializes {flag} as the constant false, so no viewer ever gets the control "
                f"it gates. Compute the flag for the current viewer (the record's owner) instead of "
                f"hardcoding it, and emit it on the object the client reads it from — when pages read "
                f"`question.{flag}`, the question payload carries it too, not only each answer."
            )
            break
    return issues


def _search_navigation_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag Enter navigation to the results route without the query the page reads from the URL."""
    reads_url_query = any(
        re.search(r"URLSearchParams\(", src) and re.search(r"""\.get\(\s*["']q["']\s*\)""", src)
        for path, src in sources.items()
        if path.startswith("frontend/src/")
    )
    if not reads_url_query:
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        if not (re.search(r"""type\s*=\s*["']search["']|role\s*=\s*["']searchbox["']""", src)
                and re.search(r"""["']Enter["']""", src)):
            continue
        query_targets = [
            group
            for match in re.finditer(
                r"""navigate\(\s*(?:`([^`]*)`|["']([^"']*)["'])""", src
            )
            for group in match.groups()
            if group and "?" in group
        ]
        for match in re.finditer(
            r"""navigate\(\s*(?:`([^`]*?(?:search|results)[^`]*)`|["']([^"']*?(?:search|results)[^"']*)["'])""",
            src,
            re.I,
        ):
            target = match.group(1) or match.group(2) or ""
            if "?" in target:
                continue
            # A query-less target is the intentional empty-query branch when the same
            # file also navigates to that route with the committed query.
            if any(q.split("?", 1)[0] == target and q.split("?", 1)[1] for q in query_targets):
                continue
            issues.setdefault(path, []).append(
                f"{path}: pressing Enter in the searchbox navigates to `{target}` without the query. "
                f"The results page reads the term from the URL (`?q=`), so it opens the unfiltered "
                f"list and stops matching the committed search. Navigate to `{target}?q=<encoded query>`."
            )
            break
    return issues


def _map_callback_may_be_interactive(span: str, src: str) -> bool:
    """True when the suggestion map delegates to a component or render function."""
    if re.search(r"=>\s*\(?\s*<[A-Z]", span):
        return True
    reference = re.search(r"\.map\(\s*([A-Za-z_$][\w$]*)\s*\)", span)
    if not reference:
        return False
    name = reference.group(1)
    definition = re.search(
        rf"(?:function\s+{re.escape(name)}\b|(?:const|let)\s+{re.escape(name)}\s*=)", src
    )
    if not definition:
        return True
    body = src[definition.start() : definition.start() + 1500]
    return bool(re.search(r"<button\b|<Link\b|<a\b|role\s*=\s*[\"'](?:button|link)", body))


def _noninteractive_suggestion_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a suggestions region whose entries are not buttons or links."""
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        labels = {
            match.group(1).strip()
            for match in re.finditer(r"""aria-label\s*=\s*["']([^"']*suggest[^"']*)["']""", src, re.I)
        }
        for label in sorted(labels):
            for start, end in _jsx_element_spans(src, label):
                span = src[start:end]
                if ".map(" not in span:
                    continue
                if re.search(r"<button\b|<Link\b|<a\b|role\s*=\s*[\"'](?:button|link)", span):
                    continue
                if _map_callback_may_be_interactive(span, src):
                    continue
                issues.setdefault(path, []).append(
                    f'{path}: region "{label}" renders its suggestion entries as static text. Each '
                    f"suggestion entry is an interactive control — a `<button type=\"button\">` or "
                    f"`<Link>` whose accessible name is exactly the suggestion text — because the "
                    f"requirement clicks the suggestion by name."
                )
                break
    return issues


def _unit_suffixed_status_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a numeric status that renders a unit word inside its visible text."""
    issues: dict[str, list[str]] = {}
    numeric_name = re.compile(r"count|score|reputation|views|length|total|votes|answers|comments", re.I)
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        labels = {
            match.group(1).strip()
            for match in re.finditer(r"""aria-label\s*=\s*["']([^"']+)["']""", src)
            if numeric_name.search(match.group(1))
        }
        for label in sorted(labels):
            for start, end in _jsx_element_spans(src, label):
                content = src[start:end]
                if not re.search(
                    r"\}\s*(?:characters?|chars?|views|times|points|votes|words|answers|comments)\b"
                    r"|\d+\s*(?:characters?|chars?|views|times|points|votes|words)\b",
                    content,
                    re.I,
                ):
                    continue
                issues.setdefault(path, []).append(
                    f'{path}: the numeric status "{label}" renders a unit word inside its visible '
                    f"text. The status shows the number alone; the metric name stays in `aria-label` "
                    f'(`<span role="status" aria-label="{label}">{{count}}</span>`), because a '
                    f"reader compares the status text to the number."
                )
                break
    return issues


def _detail_collection_shape_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a detail payload that carries a count where the client reads an array."""
    keys: set[str] = set()
    for path, src in sources.items():
        if path.startswith("frontend/src/") and path.endswith((".ts", ".tsx")):
            keys.update(
                re.findall(r"\b(answers|comments|revisions)\s*:\s*[A-Z]\w*\[\s*\]", src)
            )
    issues: dict[str, list[str]] = {}
    for key in sorted(keys):
        array_like = re.compile(
            rf"\b{key}\s*:\s*(?:\[|[\w$.]+\.map\(|(?:serialize|list|load)\w*\(|rows\b|items\b)"
        )
        count_like = re.compile(
            rf"\b{key}\s*:\s*(?:number\b|Number\(|[\w$.]*[Cc]ount\w*|[\w$.]+\.length\b)"
        )
        backend = {
            path: src for path, src in sources.items() if path.startswith("backend/src/")
        }
        if any(array_like.search(src) for src in backend.values()):
            continue
        for path, src in backend.items():
            if not count_like.search(src):
                continue
            issues.setdefault(path, []).append(
                f"{path}: the detail payload carries {key} as a count while the client reads it as an "
                f"array, so after a reload the {key} list is empty. Serialize the records under {key} "
                f"in the detail response (move the count to a distinct key such as {key}_count)."
            )
            break
    return issues


def _edited_metadata_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a detail view that never shows the edited marker its requirement asks for."""
    plan_text = "\n".join(section.body for section in plan.sections)
    if not re.search(r"edited metadata", plan_text, re.I):
        return {}
    frontend = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))
    }
    if any(re.search(r"\bedited\b", src, re.I) for src in frontend.values()):
        return {}
    targets = [
        section.path
        for section in plan.sections
        if section.path.startswith("frontend/src/pages/")
        and re.search(r"edited metadata", section.body, re.I)
    ] or ["frontend/src/api.ts"]
    # The marker is shown by the detail view the save returns to, not by the edit
    # form itself: add the page section that owns that route.
    page_sections = [s for s in plan.sections if s.path.startswith("frontend/src/pages/")]
    for section in page_sections:
        if section.path not in targets:
            continue
        for nav in re.finditer(
            r"navigate\(\s*`([^`]+)`|navigate\(\s*['\"]([^'\"]+)['\"]", section.body
        ):
            route = re.sub(r"\$\{[^}]+\}", ":param", nav.group(1) or nav.group(2))
            if ":param" not in route:
                continue
            for other in page_sections:
                owned = re.sub(r":[A-Za-z_$][\w$]*", ":param", other.body)
                if re.search(re.escape(route) + r"(?![\w:])", owned) and other.path not in targets:
                    targets.append(other.path)
    message = (
        'the requirement asks the saved record\'s detail view to show edited metadata, but no frontend '
        'file renders a visible "edited" marker; after a successful save, show the word "edited" (with '
        'the edit summary or time) inside the record\'s detail region and have the API serialize the '
        'edited flag/time so a reload keeps it. The marker belongs to the detail view, not the edit form.'
    )
    return {path: [f"{path}: {message}"] for path in targets}


def _live_search_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a banner searchbox that only commits on Enter although the plan requires live results."""
    paragraphs = "\n".join(section.body for section in plan.sections).split("\n\n")
    if not any(re.search(r"real[- ]time", para, re.I) and "suggest" in para.lower() for para in paragraphs):
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not path.startswith("frontend/src/") or not path.endswith((".ts", ".tsx")):
            continue
        local = set(
            re.findall(r"const\s*\[\s*\w+\s*,\s*(set[A-Za-z0-9_$]*)\s*\]\s*=\s*useState", src)
        )
        for match in re.finditer(
            r"""type\s*=\s*['"]search['"]|role\s*=\s*['"]searchbox['"]""", src
        ):
            window = src[max(0, match.start() - 400) : match.start() + 900]
            handler = re.search(r"onChange=\{((?:[^{}]|\{[^{}]*\})*)\}", window)
            if not handler:
                continue
            body = handler.group(1)
            if re.search(r"\b(?:navigate|setSearchParams|dispatch|onSearch)\s*\(|\.replaceState\b", body):
                continue
            calls = re.findall(r"\b([A-Za-z_$][\w$]*)\s*\(", body)
            if calls and all(call in local for call in calls):
                issues.setdefault(path, []).append(
                    f"{path}: the banner searchbox updates only local state in onChange, so a page that "
                    f"reads the query from the URL or shared state never sees the typed value and the "
                    f"real-time suggestions region stays empty until Enter. Publish the value on every "
                    f"change to state the page reads (a shared store/context query or the URL query); "
                    f"keep Enter for the results region."
                )
                break
    return issues


def _native_validation_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a custom-validating form that the browser's native constraints block from submitting."""
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        if not re.search(r"<form\b", src) or re.search(r"\bnoValidate\b", src):
            continue
        if not re.search(r"""role\s*=\s*['"](?:alert|status)['"]""", src):
            continue
        if not re.search(r"""type\s*=\s*['"]email['"]|\brequired\b""", src):
            continue
        issues[path] = [
            f"{path}: renders its own alert/status validation messages but the <form> has no "
            f"`noValidate`; native constraint validation on type=\"email\"/`required` stops the submit "
            f"event, so clicking the submit button never runs the handler that renders the quoted message."
        ]
    return issues


_SQL_BAD_ESCAPE_RE = re.compile(r"ESCAPE\s+'\\(?!\\)'")


def _sql_escape_issues(source: str) -> list[str]:
    """Catch `ESCAPE '\\'` in a template literal: JS eats the backslash, SQLite receives an empty escape."""
    if not _SQL_BAD_ESCAPE_RE.search(source):
        return []
    return [
        "SQL LIKE clause writes `ESCAPE '\\'` inside a template/JS string; the backslash escapes the "
        "closing quote, so SQLite receives an invalid escape and every search throws "
        "`ESCAPE expression must be a single character`. Write `ESCAPE '\\\\'` so SQL sees one backslash."
    ]


_API_CALL_RE = re.compile(
    r"\b(?:request|fetch)\s*(?:<[^;\n{}]{1,100}>)?\s*\(\s*(['\"`])(/[^'\"`\r\n]*)\1"
)


def _missing_api_prefix_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A client request path that omits the ``/api`` prefix never reaches the backend.

    The template mounts every generated route under ``/api`` and serves the SPA from every
    other path, so ``request("/trains?…")`` resolves to index.html and the caller silently
    renders an empty list instead of JSON.
    """
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (
            path.startswith("frontend/src/")
            and (path.endswith(".ts") or path.endswith(".tsx"))
        ):
            continue
        for match in _API_CALL_RE.finditer(src):
            url = match.group(2)
            if url.startswith("/api/") or url.startswith("//") or url in {"/", "/api"}:
                continue
            line = src.count("\n", 0, match.start()) + 1
            issues.setdefault(path, []).append(
                f"line {line} requests `{url}` without the `/api` prefix; the backend mounts every "
                f"generated route under `/api` and serves the SPA from every other path, so this call "
                f"returns index.html and the page silently renders an empty list. Prefix the path "
                f"with `/api`."
            )
    return issues


_MONEY_FIELD_ASSIGN_RE = re.compile(
    r"([A-Za-z0-9_$]*(?:price|fare|amount|total|cost|fee|balance)[A-Za-z0-9_$]*)"
    r"\s*[:=]\s*[\"'`]([^\"'`\r\n]{1,60})[\"'`]",
    re.I,
)
_CURRENCY_PREFIX_RE = re.compile(r"^\s*(?:[￥¥$€£]|CNY|RMB|USD|EUR|GBP)\s*-?\d")


def _formatted_money_seed_issues(source: str) -> list[str]:
    """A numeric money field seeded as display text breaks every arithmetic read.

    ``Number("￥1870.0")`` and ``Number("CNY 576")`` are ``NaN``, so a price, total or
    balance computed from the stored value silently renders 0. Store the numeric part and
    add the currency token at the display layer.
    """
    issues: list[str] = []
    for match in _MONEY_FIELD_ASSIGN_RE.finditer(source):
        field, value = match.groups()
        if not _CURRENCY_PREFIX_RE.match(value):
            continue
        line = source.count("\n", 0, match.start()) + 1
        numeric = re.sub(r"[^0-9.\-]", "", value) or "the number"
        issues.append(
            f"line {line} stores the display string `{value}` in the numeric field "
            f"`{field}`; `Number()` on it yields NaN, so every price/total computed or "
            f"formatted from it renders 0. Seed the numeric part (`{numeric}`) and render "
            f"the currency token at the display layer, or strip non-numeric characters "
            f"before `Number()`."
        )
    return issues


_DISCOUNT_MULTIPLIER_RE = re.compile(
    r"\(\s*1\s*-\s*\w*discount\w*\s*\)", re.I
)


def _discount_multiplier_issues(source: str) -> list[str]:
    """A ``price × (1 − discount)`` total contradicts a fare the requirement states in full.

    When the requirement's discount is display copy (``32% off``) beside a fare that is already
    the amount charged, subtracting it from that fare produces a total the requirement never
    states. The discount text decorates the price line; the total is the fare times quantity.
    """
    match = _DISCOUNT_MULTIPLIER_RE.search(source)
    if not match:
        return []
    line = source.count("\n", 0, match.start()) + 1
    return [
        f"line {line} computes a total as `price * (1 - discount)`; the requirement's discount "
        f"text (`32% off`) decorates the price line, while the declared price is the amount the "
        f"order charges. Set the total to `price * quantity` (or apply a discount only when the "
        f"requirement declares a numeric discounted amount)."
    ]


def _numbered_placeholder_issues(source: str) -> list[str]:
    """A numbered SQL placeholder (``?1``) is a named parameter in better-sqlite3.

    Positional binding (``.get(value)``) then throws "Missing named parameters" or
    "Too many parameter values" at request time, so the route answers Internal server error
    while the typecheck stays green.
    """
    match = None
    for literal in re.finditer(
        r"`([^`]{0,4000}?)`|\"([^\"\\]{0,4000}?)\"|'([^'\\]{0,4000}?)'", source, re.S
    ):
        text = next(group for group in literal.groups() if group is not None)
        if not re.search(r"\b(?:SELECT|INSERT|UPDATE|DELETE)\b", text, re.I):
            continue
        found = re.search(r"(?<![\w?])\?[1-9]\d*\b", text)
        if found:
            match = found
            offset = literal.start() + 1 + found.start()
            break
    if not match:
        return []
    line = source.count("\n", 0, offset) + 1
    return [
        f"line {line} uses the numbered SQL placeholder `{match.group(0)}`; better-sqlite3 "
        f"binds numbered placeholders as named parameters, so a positional `.get(value)`/"
        f"`.run(value)` throws `Missing named parameters` or `Too many parameter values` at "
        f"request time. Use plain `?` with one value per occurrence, or bind an object keyed "
        f"by the number ({{ 1: value }})."
    ]


def _sql_parameter_issues(source: str) -> list[str]:
    """Catch a prepared statement called with fewer bindings than it declares.

    better-sqlite3 throws `RangeError: Too few parameter values were provided` at
    request time, so the typecheck and boot probe never see it. The pattern is
    static: `const stmt = db.prepare("... ? ...")` followed by `stmt.run(x)`, or a
    factory that returns the prepared statement and a variable built from it.
    """
    issues: list[str] = []
    statements: list[tuple[str, str, int]] = []

    def direct(pattern: str) -> None:
        for match in re.finditer(pattern, source, re.S):
            statements.append((match.group(1), match.group(3), match.start()))

    direct(r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*[\w$.]*\.prepare\(\s*([`\"'])(.*?)\2")
    direct(r"function\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{[^}]*?return\s+[\w$.]*\.prepare\(\s*([`\"'])(.*?)\2")
    direct(r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*[\w$.]*\.prepare\(\s*([`\"'])(.*?)\2")

    # A factory call returns a prepared statement: `const pin = setPinned(1)`.
    factories = {name: sql for name, sql, _ in statements}
    for match in re.finditer(
        r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*([A-Za-z_$][\w$]*)\s*\(", source
    ):
        if match.group(2) in factories:
            statements.append((match.group(1), factories[match.group(2)], match.start()))

    # The same local name (`insert`, `exists`) is redeclared in several seed helpers. A call
    # belongs only to the declaration in scope: pair it with the nearest preceding declaration
    # of that name and stop at the next one.
    ordered = sorted(statements, key=lambda item: item[2])
    for index, (name, sql, start) in enumerate(ordered):
        limit = len(source)
        for other_name, _, other_start in ordered[index + 1 :]:
            if other_name == name:
                limit = other_start
                break
        body = source[start:limit]
        if "${" in sql:
            continue  # interpolated SQL: the placeholder count is not knowable statically
        # Strip SQL string literals before counting placeholders.
        cleaned = re.sub(r"'([^'\\]|\\.)*'", "''", sql)
        placeholders = _SQL_PLACEHOLDER_RE.findall(cleaned)
        if not placeholders or any(p[:1] in ":@$" for p in placeholders):
            continue
        for call in re.finditer(rf"\b{re.escape(name)}\s*\.\s*(?:run|get|all|iterate|pluck)\s*\(", body):
            args = _split_call_arguments(body, call.end() - 1)
            if len(args) == 1 and (args[0].startswith(("{", "[")) or args[0].endswith(")")):
                continue  # object/array binding or an expression we cannot count safely
            if len(args) < len(placeholders):
                issues.append(
                    f"{name} declares {len(placeholders)} SQL placeholders but is called with "
                    f"{len(args)} value(s); better-sqlite3 throws at request time. Pass one value "
                    f"per placeholder (or bind an object/array)."
                )
                break
            if len(args) > len(placeholders):
                issues.append(
                    f"{name} declares {len(placeholders)} SQL placeholder(s) but is called with "
                    f"{len(args)} value(s); better-sqlite3 throws `RangeError: Too many parameter "
                    f"values were provided` at request time. Remove the extra value or add the "
                    f"placeholder it was meant to bind."
                )
                break
    return issues


def _jsx_element_end(src: str, start: int, tag: str) -> int:
    """End offset of the JSX element whose opening tag starts at `start`."""
    depth = 0
    for match in re.finditer(rf"<{tag}\b|</{tag}\s*>", src[start:], re.I):
        if match.group(0).startswith("</"):
            depth -= 1
            if depth <= 0:
                return start + match.end()
        else:
            depth += 1
    return len(src)


def _main_inside_header_issues(src: str) -> list[str]:
    """A banner landmark that wraps <main> contains the whole page it frames."""
    issues: list[str] = []
    for match in re.finditer(r"<header\b", src):
        line_start = src.rfind("\n", 0, match.start()) + 1
        if src[line_start : match.start()].lstrip().startswith(("*", "//", "/*")):
            continue
        body = src[match.start() : _jsx_element_end(src, match.start(), "header")]
        if re.search(r"<main\b", body):
            issues.append(
                "nests <main> inside the <header> banner landmark; close </header> before <main>. "
                'A getByRole("banner") lookup then also matches page controls inside <main>.'
            )
            break
    return issues


def _empty_vote_body_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A vote route that reads body.value cannot be called with an empty POST body."""
    requires_value = False
    for path, src in sources.items():
        if not (path.startswith("backend/src/") and path.endswith(".ts")):
            continue
        for match in re.finditer(
            r"""app\.(?:post|put|patch)\s*\(\s*['"`]([^'"`]*vote[^'"`]*)['"`]""", src, re.I
        ):
            tail = src[match.end() : match.end() + 6000]
            if re.search(r"\bbody\s*\.\s*value\b|\braw\s*\.\s*value\b", tail):
                requires_value = True
                break
        if requires_value:
            break
    if not requires_value:
        return {}

    api = sources.get("frontend/src/api.ts", "")
    if not api:
        return {}
    issues: dict[str, list[str]] = {}
    for match in re.finditer(r"request\s*(?:<[^>]*>)?\s*\(([^;]{0,600}?)\)\s*[;\n]", api, re.S):
        call = match.group(1)
        if "/vote" not in call:
            continue
        if not re.search(r"\bmethod\s*:\s*['\"](?:POST|PUT|PATCH)['\"]", call, re.I):
            continue
        if re.search(r"\bbody\s*:", call):
            continue
        message = (
            "frontend/src/api.ts: sends a vote request with no body, but the vote route reads "
            "body.value; send the direction (`{ value: 1 }` for Up vote, `{ value: -1 }` for Down vote)."
        )
        bucket = issues.setdefault("frontend/src/api.ts", [])
        if message not in bucket:
            bucket.append(message)
    return issues


_REGION_DECLARATION_RES = (
    re.compile(r"\bregion\s+named\s+`([^`\r\n]{1,80})`"),
    re.compile(r'"([^"\r\n]{1,80})"\s*\(\s*role\s*=\s*region\s*\)'),
)


def _match_brace(src: str, start: int) -> int:
    depth = 0
    for index in range(start, len(src)):
        char = src[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index + 1
    return len(src)


def _onchange_navigates_unconditionally(chrome: str) -> bool:
    """True when typing in a controlled input navigates with the query on every change."""
    handlers: list[str] = []
    for match in re.finditer(r"onChange\s*=\s*\{", chrome):
        start = match.end() - 1
        handlers.append(chrome[start : _match_brace(chrome, start)])
    if not handlers:
        return False
    bodies = list(handlers)
    for handler in handlers:
        for name in set(re.findall(r"\b([A-Za-z_$][\w$]*)\b", handler)):
            for definition in re.finditer(
                rf"(?:function\s+{re.escape(name)}\b|(?:const|let|var)\s+{re.escape(name)}\s*=\s*)",
                chrome,
            ):
                start = definition.end()
                bodies.append(chrome[start : start + 1500])
    for body in bodies:
        if not re.search(r"navigate\s*\([^;]{0,200}\?q=", body):
            continue
        if re.search(r"\b(?:path|pathname)\s*[!=]==?\s*['\"]", body):
            continue
        return True
    return False


def _named_surface_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a named surface the plan says stays visible but no source exposes as a region."""
    issues: dict[str, list[str]] = {}
    for section in plan.sections:
        path = section.path
        if not path.endswith(".tsx") or path in TEMPLATE_OWNED or path not in sources:
            continue
        block = re.search(
            r"Named surfaces this page keeps visible[^\n]*\n((?:- region \"[^\n]+\"\n?)+)",
            section.body,
        )
        if not block:
            continue
        names = [
            match.group(1).strip()
            for match in re.finditer(r'- region "([^"\n]{2,80})"', block.group(1))
            if not re.search(r"[<>$]", match.group(1))
        ]
        for name in names:
            label = re.compile(rf'aria-label\s*=\s*["\']{re.escape(name)}["\']')
            if any(
                label.search(src)
                for source_path, src in sources.items()
                if source_path.startswith("frontend/src/")
            ):
                continue
            issues.setdefault(path, []).append(
                f'{path}: the requirement says "{name}" stays visible, but no source exposes a '
                f'region with that exact accessible name. Wrap the surface in '
                f'`<section aria-label="{name}">` (region role) in addition to any heading; a '
                f'heading alone does not satisfy a region lookup.'
            )
    return issues


def _home_link_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Flag a navigation without the `Home` link the requirements return to by name."""
    plan_text = plan.shared + "\n" + "\n".join(section.body for section in plan.sections)
    if "return to Home by that name" not in plan_text:
        return {}
    navs: list[tuple[str, str]] = []
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        for start, end in _navigation_landmark_spans(src, sources):
            navs.append((path, src[start:end]))
    home_link = re.compile(
        r""">\s*Home\s*</(?:Link|a|button)"""
        r"""|aria-label\s*=\s*["'{]Home["'}]"""
        r"""|title\s*=\s*["']Home["']"""
    )
    if any(home_link.search(block) for _, block in navs):
        return {}
    target = (
        "frontend/src/components.tsx"
        if "frontend/src/components.tsx" in sources
        else (navs[0][0] if navs else "frontend/src/components.tsx")
    )
    return {
        target: [
            f'{target}: the requirements return to Home by name, but no navigation landmark renders '
            f'a link whose accessible name is exactly "Home"; the logo or a differently named link '
            f'does not match. Add a `Home` link (for example `<Link href="/">Home</Link>`) inside the '
            f"persistent navigation."
        ]
    }


def _region_role_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A name the plan calls a region must expose the region role, not article/div/form."""
    issues: dict[str, list[str]] = {}
    for section in plan.sections:
        path = section.path
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")) or path not in sources:
            continue
        declared: list[str] = []
        for pattern in _REGION_DECLARATION_RES:
            for match in pattern.finditer(section.body):
                name = match.group(1).strip().strip("`\"'")
                if name and name not in declared:
                    declared.append(name)
        if not declared:
            continue
        src = sources[path]
        for name in declared:
            prefix = name.split("<", 1)[0].strip()
            for tag in re.finditer(
                r"<([A-Za-z][\w.]*)([^>]*?)aria-label\s*=\s*(?:\"([^\"]*)\"|\{\`([^`]*)\`\})",
                src,
                re.S,
            ):
                element, attrs = tag.group(1), tag.group(2)
                label = (tag.group(3) or tag.group(4) or "").strip()
                if "<" in name:
                    if not prefix or not label.startswith(prefix):
                        continue
                elif label != name:
                    continue
                if re.search(r"""\brole\s*=\s*['"]region['"]""", attrs):
                    continue
                if element.lower() == "section" and not re.search(r"\brole\s*=", attrs):
                    continue
                issues.setdefault(path, []).append(
                    f'{path}: renders the plan\'s region "{name}" as <{element}> without '
                    f'role="region"; that element does not expose the region role, so a '
                    f"getByRole('region', {{ name }}) lookup finds nothing. Render it as <section "
                    f'aria-label="..."> or add role="region".'
                )
                break
    return issues


def _dropped_vote_state_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """The detail route serializes the viewer's vote, but the client DTO drops it."""
    plan_text = "\n".join(section.body for section in plan.sections).lower()
    if "up vote" not in plan_text and "aria-pressed" not in plan_text:
        return {}
    backend_keys: set[str] = set()
    for path, src in sources.items():
        if path.startswith("backend/src/") and path.endswith(".ts"):
            for match in re.finditer(r"\b(myVote|my_vote|userVote|user_vote|viewerVote|viewer_vote|upvoted|voted)\s*:", src):
                backend_keys.add(match.group(1))
    if not backend_keys:
        return {}
    api = sources.get("frontend/src/api.ts", "")
    if not api:
        return {}
    interface = re.search(r"(?:interface|type)\s+QuestionDetail\b[^{]*\{([^{}]*)\}", api)
    if interface is None:
        return {}
    body = interface.group(1)
    if re.search(r"\b(myVote|my_vote|userVote|user_vote|viewerVote|viewer_vote|upvoted|voted)\b", body):
        return {}
    return {
        "frontend/src/api.ts": [
            "frontend/src/api.ts: the detail route serializes the viewer's vote state "
            f"({', '.join(sorted(backend_keys))}), but QuestionDetail never carries it, so the "
            "pressed state resets after reload. Add the vote field to QuestionDetail and copy it "
            "from the response in the detail normalizer."
        ]
    }


def _nested_vote_state_dropped_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """The detail route nests the viewer's vote under `votes`, but the client reads flat keys."""
    flat_keys = {
        "upvoted",
        "voted",
        "pressed",
        "myVote",
        "my_vote",
        "userVote",
        "user_vote",
        "viewerVote",
        "viewer_vote",
    }
    detail_keys: set[str] = set()
    for path, src in sources.items():
        if path.startswith("backend/src/") and path.endswith(".ts"):
            keys = _detail_response_keys(src)
            if keys:
                detail_keys |= keys
    if not ({"votes", "vote"} & detail_keys):
        return {}
    if detail_keys & flat_keys:
        return {}
    api = sources.get("frontend/src/api.ts", "")
    if not api:
        return {}
    if not re.search(r"[\"']upvoted[\"']|[\"']voted[\"']", api):
        return {}
    if re.search(r"\.\s*vot(?:e|es)\b|\[\s*[\"']vot(?:e|es)[\"']\s*\]", api):
        return {}
    return {
        "frontend/src/api.ts": [
            "frontend/src/api.ts: the detail route serializes the viewer's vote as a nested "
            "`votes` object (`votes: { upvoted }`), but the normalizer reads vote state only from "
            "the record's top-level keys, so the pressed state and `myVote` reset after a reload. "
            "Merge the nested `votes` object into the record before reading the vote keys (or pass "
            "it as another candidate to the vote-state reader)."
        ]
    }


def _match_paren(src: str, start: int) -> int:
    depth = 0
    for index in range(start, len(src)):
        char = src[index]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index + 1
    return len(src)


def _stale_session_layout_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A Layout that fetches the user once on mount cannot see an in-app sign-in."""
    chrome = sources.get("frontend/src/components.tsx", "")
    if not chrome:
        return {}
    auth_pages = [
        path
        for path, src in sources.items()
        if path.startswith("frontend/src/pages/")
        and re.search(r"\b(?:login|signup|logout|signIn|signOut)\s*\(", src)
        and "navigate(" in src
    ]
    if not auth_pages:
        return {}
    session_fetch = re.compile(
        r"\b(?:getCurrentUser|fetchCurrentUser|getMe|fetchMe|getSession|fetchSession|loadSession)\s*\("
    )
    for effect in re.finditer(r"useEffect\s*\(", chrome):
        span = chrome[effect.start() : _match_paren(chrome, effect.start() + len("useEffect"))]
        if not session_fetch.search(span):
            continue
        if not re.search(r",\s*\[\s*\]\s*\)\s*;?\s*$", span):
            continue
        return {
            "frontend/src/components.tsx": [
                "frontend/src/components.tsx: loads the current user once on mount "
                "(`useEffect(..., [])`), but a page signs in/out and navigates without a full "
                "reload, so the banner stays on the previous session. Share the session through a "
                "context/store the auth pages update, or re-fetch it whenever the route changes."
            ]
        }
    return {}


def _url_param_reads(src: str) -> tuple[set[str], set[str]]:
    """URL-param keys a source reads, split into committed flags and plain params."""
    params = {
        match.group(1)
        for match in re.finditer(
            r"""\.get\(\s*["']([A-Za-z0-9_-]{1,20})["']\s*\)""", src
        )
    }
    flags = {
        match.group(1)
        for match in re.finditer(
            r"""\.get\(\s*["']([A-Za-z0-9_-]{1,20})["']\s*\)\s*===?\s*["'](?:1|true|yes)["']""",
            src,
            re.I,
        )
    }
    # `const submitted = params.get("submitted");` compared later against "1".
    for match in re.finditer(
        r"""(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*[\w$.]*\.get\(\s*["']([A-Za-z0-9_-]{1,20})["']\s*\)""",
        src,
    ):
        variable, key = match.group(1), match.group(2)
        if re.search(
            rf"\b{re.escape(variable)}\s*===?\s*[\"'](?:1|true|yes)[\"']", src, re.I
        ):
            flags.add(key)
    return flags, params - flags


def _unset_url_flag_gate_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A page that gates required content on a URL flag no navigation sets renders nothing."""
    frontend = {
        path: src for path, src in sources.items() if path.startswith("frontend/src/")
    }
    whole = "\n".join(frontend.values())
    issues: dict[str, list[str]] = {}
    for path, src in frontend.items():
        for key in sorted(_url_param_reads(src)[0]):
            if re.search(rf"[?&]{re.escape(key)}=", whole):
                continue
            issues.setdefault(path, []).append(
                f'{path}: gates required content on the URL flag `{key}` '
                f'(`get("{key}")`), but no link or navigate() ever adds `{key}=` to a URL, so '
                "the gated content never renders. Set the flag when the action that should "
                "reveal it navigates, or render the content whenever its data is present."
            )

    # A committed-state flag must be written by the submit handler that commits the search:
    # a submit navigation carrying only the query never reveals the gated results.
    for path, src in frontend.items():
        flags, params = _url_param_reads(src)
        if not flags or not params:
            continue
        for file_path, file_src in frontend.items():
            for submit in re.finditer(r"onSubmit\s*=\s*\{", file_src):
                start = submit.end() - 1
                block = file_src[start : _match_brace(file_src, start)]
                reference = re.fullmatch(r"\{\s*([A-Za-z_$][\w$]*)\s*\}", block)
                handler = block
                if reference:
                    body = _function_body(file_src, reference.group(1))
                    if body is None:
                        continue
                    handler = body
                # An inline handler may delegate to a local function that navigates.
                for called in set(re.findall(r"\b([A-Za-z_$][\w$]*)\s*\(", handler)):
                    if called in {
                        "event",
                        "preventDefault",
                        "stopPropagation",
                        "navigate",
                        "setQuery",
                        "trim",
                        "encodeURIComponent",
                        "get",
                        "set",
                        "delete",
                        "toString",
                    }:
                        continue
                    called_body = _function_body(file_src, called)
                    if called_body:
                        handler += "\n" + called_body
                urls = [
                    url
                    for url in re.findall(r"[`'\"]([^`'\"]*/[^`'\"]*)[`'\"]", handler)
                    if any(re.search(rf"[?&]{re.escape(param)}=", url) for param in params)
                ]
                if not urls:
                    continue
                missing = sorted(
                    flag
                    for flag in flags
                    if all(not re.search(rf"[?&]{re.escape(flag)}=", url) for url in urls)
                )
                for flag in missing:
                    issues.setdefault(file_path, []).append(
                        f"{file_path}: its form submit handler navigates with "
                        f"`{', '.join(sorted(params))}=` but never adds `{flag}=`, while {path} "
                        f"renders its committed content only when `{flag}` is set, so pressing "
                        f"Enter leaves the page in its pre-submit state. Add `&{flag}=1` to the "
                        f"submit navigation; the live typing navigation may omit it."
                    )
    return issues


_SUCCESS_FLAG_RE = re.compile(r"[?&]([A-Za-z0-9_-]{2,24})=(?:1|true|yes)\b", re.I)
_SUCCESS_FLAG_KEY_RE = re.compile(
    r"submit|succes|saved|created|updated|done|confirm|complet|flash", re.I
)
_FLAG_READ_RE = re.compile(r"""\.(?:get|has)\(\s*["']([A-Za-z0-9_-]{2,24})["']""")
_PUBLISHED_SUCCESS_RE = re.compile(
    r"""set[A-Z]\w*\(\s*(?:
        ["'`][^"'`]{0,160}(?:success|submit|saved|created|updated|confirmed|complete)
        |
        (?:result|response|payload|data|created|res|order|record)\w*\s*\.\s*message\b
    )""",
    re.I | re.X,
)
_DESTRUCTURED_MESSAGE_RE = re.compile(
    r"const\s*\{\s*message\b|const\s+message\s*=\s*[^;\n]*\bawait\b"
)


def _unread_success_flag_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A submit navigation carries a success flag no page ever reads.

    The submit handler navigates with ``?submitted=1`` as its success signal, but the
    destination page only fetches the record: it never reads the flag, so the declared
    success status (``Order submitted successfully.``) never renders. The message is lost
    even though the order was created.
    """
    frontend = {
        path: src for path, src in sources.items() if path.startswith("frontend/src/")
    }
    whole = "\n".join(frontend.values())
    read_keys = {m.group(1) for m in _FLAG_READ_RE.finditer(whole)}
    read_keys |= {
        m.group(1)
        for m in re.finditer(r"""searchParams\.(?:get|has|getAll)\(\s*["']([^"']{1,30})["']""", whole)
    }
    plan_text = "\n".join([plan.shared] + [section.body for section in plan.sections])
    declared = [
        message
        for message in re.findall(r'''status\s+"([^"]{3,160})"''', plan_text)
        if re.search(r"success|submit|saved|created|updated|confirm|complete", message, re.I)
    ]
    issues: dict[str, list[str]] = {}
    for path, src in frontend.items():
        if _PUBLISHED_SUCCESS_RE.search(src) or _DESTRUCTURED_MESSAGE_RE.search(src):
            # The message is published to shared state the Layout renders before navigating.
            continue
        for match in _SUCCESS_FLAG_RE.finditer(src):
            key = match.group(1)
            if not _SUCCESS_FLAG_KEY_RE.search(key) or key in read_keys:
                continue
            # Any other frontend file mentioning the key (search.includes, a helper argument,
            # a regex) counts as a reader; only a flag that lives in one navigate() is dead.
            if any(key in other for other_path, other in frontend.items() if other_path != path):
                continue
            if re.search(rf"""["']{re.escape(key)}["']""", whole):
                continue
            detail = ""
            if declared:
                detail = (
                    " The plan declares the success status "
                    + ", ".join(f'"{message}"' for message in declared[:2])
                    + ";"
                )
            issues.setdefault(path, []).append(
                f"the submit navigation carries `?{key}=1` as its success signal, but no page "
                f"reads `{key}` and nothing renders the success message, so it never "
                f"appears.{detail} read the flag on the destination and render the status "
                f"on first paint (or publish the returned `message` through the shared store "
                f"before navigating) instead of navigating with a flag that dies with the URL."
            )
            break
    return issues


def _detail_comments_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """The detail payload the client reads `comments` from must serialize them."""
    plan_text = "\n".join(section.body for section in plan.sections)
    if '"Comments"' not in plan_text or '"Comment ' not in plan_text and "Comment <body>" not in plan_text:
        return {}
    frontend = "\n".join(src for path, src in sources.items() if path.startswith("frontend/src/"))
    maps_detail_comments = re.search(
        r"""comments\s*:\s*[A-Za-z_$][\w$]*\s*\(\s*pick\(\s*raw\s*,\s*["']comments["']""",
        frontend,
    )
    reads_detail_comments = re.search(
        r"\b(?:detail|question|data|payload)\.comments\b", frontend
    )
    if not (maps_detail_comments and reads_detail_comments):
        return {}
    backend = {
        path: src
        for path, src in sources.items()
        if path.startswith("backend/src/") and path.endswith(".ts")
    }
    for path, src in backend.items():
        for route in re.finditer(r"""app\.get\(\s*["'`]([^"'`]+)["'`]""", src):
            route_path = route.group(1)
            if not re.search(r"/:id$", route_path):
                continue
            block_start = src.find("{", route.end())
            if block_start < 0:
                continue
            block = src[block_start : _match_brace(src, block_start)]
            calls = list(re.finditer(r"\bjson\s*\(", block))
            if not calls:
                continue
            arg_open = calls[-1].end() - 1
            arg = block[arg_open + 1 : _match_paren(block, arg_open) - 1]
            if re.search(r"\bcomments?\b", arg, re.I):
                continue
            name = None
            target = re.search(
                r"\b(?:question|detail|item|record)\s*:\s*([A-Za-z_$][\w$]*)\s*\(", arg
            )
            if target:
                name = target.group(1)
            else:
                bare = re.fullmatch(r"\s*([A-Za-z_$][\w$]*)\s*", arg)
                if bare:
                    assigned = re.search(
                        rf"(?:const|let|var)\s+{re.escape(bare.group(1))}\s*=\s*"
                        r"([A-Za-z_$][\w$]*)\s*\(",
                        block,
                    )
                    if assigned:
                        name = assigned.group(1)
            if not name:
                continue
            definition = None
            definition_src = ""
            for candidate in backend.values():
                definition = re.search(
                    rf"(?:const|let|var)\s+{re.escape(name)}\s*=\s*(?:async\s*)?\(|"
                    rf"function\s+{re.escape(name)}\s*\(",
                    candidate,
                )
                if definition:
                    definition_src = candidate
                    break
            if not definition:
                continue
            paren_end = _match_paren(definition_src, definition.end() - 1)
            fn_start = definition_src.find("{", paren_end)
            if fn_start < 0:
                continue
            fn_body = definition_src[fn_start : _match_brace(definition_src, fn_start)]
            if re.search(r"\bcomments?\b", fn_body, re.I):
                continue
            return {
                path: [
                    f"GET {route_path} serializes the question through {name} without its comments, "
                    "but the client reads `comments` from that payload and the plan requires a "
                    'Comments region with "Comment <body>"; include the question\'s comments in '
                    "the detail response so a posted comment stays visible after submission and reload."
                ]
            }
    return {}


def _filtered_catalog_suggestions_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A region the plan says lists named entries together must not filter them out."""
    plan_text = "\n".join(section.body for section in plan.sections)
    enumerated = re.search(
        r"displays?\s+[`\"']([^`\"']+)[`\"']\s*\(\s*role\s*=\s*region\s*\)\s*including\s+([^;\n]+)",
        plan_text,
        re.I,
    )
    if not enumerated:
        return {}
    region_name = enumerated.group(1).strip()
    names = [
        name.strip().strip("`\"'.")
        for name in re.split(r",\s*and\s+|,\s*|\s+and\s+", enumerated.group(2))
        if name.strip().strip("`\"'.")
    ]
    if len(names) < 2 or len(region_name) < 2:
        return {}
    for path, src in sources.items():
        if not path.startswith("frontend/src/") or not path.endswith((".ts", ".tsx")):
            continue
        if region_name not in src:
            continue
        filtering = re.search(
            r"\.filter\s*\([\s\S]{0,200}?\.includes\s*\(\s*(?:fragment|query|search|prefix|term|lower)",
            src,
            re.I,
        )
        if not filtering:
            continue
        listed = ", ".join(names[:5])
        return {
            path: [
                f"{path}: the plan's \"{region_name}\" region must list {listed} together, but this "
                "page filters the catalog down to entries matching the typed fragment, so the other "
                "entries disappear. Render the whole catalog in the region (matching entries may come "
                "first) instead of filtering entries out."
            ]
        }
    return {}


def _parent_accept_flag_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Accept is per answer; a question-level flag defaults false and hides every Accept button."""
    plan_text = "\n".join(section.body for section in plan.sections)
    if '"Accept answer"' not in plan_text:
        return {}
    for path, src in sources.items():
        if not path.startswith("frontend/src/pages/") or not path.endswith((".ts", ".tsx")):
            continue
        parent = re.search(
            r"\b(?:question|detail)\s*\??\.\s*canAccept\s*!==\s*false"
            r"|Boolean\(\s*(?:question|detail)\s*\??\.\s*canAccept\b",
            src,
        )
        if not parent:
            continue
        return {
            path: [
                f"{path}: reads `{parent.group(0).strip()}` - a question-level flag the detail "
                "response does not send (the load normalizer defaults it to false), so the Accept "
                "answer control never renders. Acceptance is a per-answer capability: read each "
                "answer's own `canAccept` (or gate the control on the question owner) instead."
            ]
        }
    return {}


def _banner_live_region_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A banner searchbox that shows a named suggestions region in real time renders it in the Layout."""
    plan_text = "\n".join(section.body for section in plan.sections)
    pairs = {
        (match.group(1).strip(), match.group(2).strip())
        for match in re.finditer(
            r'banner[’\']?s?\s+"([^"]{1,40})"\s*\(\s*role\s*=\s*searchbox\s*\).{0,200}?'
            r'real-time\s+"([^"]{1,60})"\s*\(\s*role\s*=\s*region\s*\)',
            plan_text,
            re.I,
        )
    }
    chrome = sources.get("frontend/src/components.tsx", "")
    if not pairs or not chrome:
        return {}
    issues: dict[str, list[str]] = {}
    navigates_on_change = _onchange_navigates_unconditionally(chrome)
    for search, region in sorted(pairs):
        if f'aria-label="{region}"' in chrome or f"aria-label='{region}'" in chrome:
            continue
        if navigates_on_change:
            continue
        issues.setdefault("frontend/src/components.tsx", []).append(
            f'the requirement says the banner "{search}" searchbox shows region "{region}" in '
            f'real time, but the persistent Layout never renders that region while typing; a region '
            f'rendered only on the results page is invisible on other routes. Render '
            f'`<section aria-label="{region}">` in the header while the query is non-empty.'
        )
    return issues


def _location_pathname_issues(src: str) -> list[str]:
    """The template location exposes `path`, not the DOM `pathname` field."""
    if "pathname" not in src:
        return []
    if not re.search(r"\buseLocation\s*\(\s*\)", src):
        return []
    if not re.search(r"(?<!window\.location)\.pathname\b", src) and not re.search(
        r"(?:const|let|var)\s*\{[^}]*\bpathname\b[^}]*\}\s*=\s*useLocation\s*\(\s*\)", src
    ):
        return []
    return [
        'reads `.pathname` from the useLocation() value; the router exposes `path`, `search` and '
        "`hash`, so `.pathname` is undefined and `matchRoute(pattern, undefined)` throws on render. "
        "Use `location.path`."
    ]


def _status_label_expressions(src: str) -> set[str]:
    """Identifiers bound to a role="status" element's aria-label, normalized to the value name."""
    found: set[str] = set()
    for tag in re.finditer(r"<([A-Za-z][\w.]*)([^>]*?)>", src, re.S):
        attrs = tag.group(2)
        if not re.search(r"""\brole\s*=\s*['"]status['"]""", attrs):
            continue
        label = re.search(r"aria-label\s*=\s*\{\s*([^}]+?)\s*\}", attrs)
        if label:
            expression = label.group(1).strip()
            found.add(expression.rsplit(".", 1)[-1])
    return found


def _static_status_labels(src: str) -> set[str]:
    """Static aria-labels of role="status" elements."""
    found: set[str] = set()
    for tag in re.finditer(r"<([A-Za-z][\w.]*)([^>]*?)>", src, re.S):
        attrs = tag.group(2)
        if not re.search(r"""\brole\s*=\s*['"]status['"]""", attrs):
            continue
        label = re.search(r"""aria-label\s*=\s*["']([^"']{2,120})["']""", attrs)
        if label:
            found.add(label.group(1).strip())
    return found


def _status_value_literals(sources: dict[str, str], expression: str) -> set[str]:
    """String values assigned to a status expression through its setter or state initializer."""
    names = {expression, expression[:1].upper() + expression[1:]}
    literals: set[str] = set()
    for path, src in sources.items():
        if not path.startswith("frontend/"):
            # A backend response literal never becomes the value of a client hook.
            continue
        for name in names:
            for match in re.finditer(
                rf"\bset{re.escape(name)}\w*\s*\(\s*[\"']([^\"']{{2,120}})[\"']", src
            ):
                literals.add(match.group(1))
            for match in re.finditer(
                rf"\b{re.escape(name)}\s*[:=]\s*[\"']([^\"']{{2,120}})[\"']", src
            ):
                literals.add(match.group(1))
    return literals


def _shared_store_setters(src: str) -> set[str]:
    """Setter names a source destructures from a shared store/context hook."""
    found: set[str] = set()
    for match in re.finditer(
        r"const\s*\{([^}]*)\}\s*=\s*(?:useSession|useAppStore|use\w+Store)\s*\(", src
    ):
        for part in match.group(1).split(","):
            name = part.split(":")[0].strip()
            if re.fullmatch(r"set[A-Z]\w*", name):
                found.add(name)
    return found


def _duplicate_flash_status_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A page that re-renders the Layout's session flash mounts the message twice on its route."""
    chrome = sources.get("frontend/src/components.tsx", "")
    if not chrome:
        return {}
    layout = _status_label_expressions(chrome)
    if not layout:
        return {}
    flash_values: set[str] = set()
    for expression in layout:
        flash_values |= _status_value_literals(sources, expression)
    # A Layout flash published through a helper or a module variable is still the same message.
    flash_values |= set(
        re.findall(r"\b(?:publishFlash|setFlash)\s*\(\s*[\"']([^\"']{4,160})[\"']", chrome)
    )
    flash_values |= set(re.findall(r"\bflashMessage\s*=\s*[\"']([^\"']{4,160})[\"']", chrome))
    issues: dict[str, list[str]] = {}
    pages = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/pages/") and path.endswith(".tsx")
    }
    # A page that publishes a flow message into the shared flash while its destination page
    # renders the same message in its own status mounts two copies on that route.
    for path, src in pages.items():
        shared = _shared_store_setters(src)
        for setter in sorted(shared):
            for match in re.finditer(
                rf"\b{re.escape(setter)}\s*\(\s*[\"']([^\"']{{4,160}})[\"']", src
            ):
                label = match.group(1)
                hosts = [
                    other
                    for other, other_src in pages.items()
                    if other != path
                    and label in other_src
                    and re.search(r"""\brole\s*=\s*['"]status['"]""", other_src)
                ]
                if not hosts:
                    continue
                issues.setdefault(path, []).append(
                    f'publishes "{label}" into the shared flash, but {hosts[0]} already renders '
                    f"the same message in its own status element; both are live on that route "
                    f"and a text lookup resolves two nodes. Pick one owner: keep the message on "
                    f"the destination page and do not publish it to the flash, or publish it and "
                    f"remove the destination's own status copy."
                )
    for path, src in pages.items():
        page_sets = {
            match.group(1)
            for match in re.finditer(
                r"\bset(?:[A-Z][\w$]*)?(?:Status|Flash|Notice|Message|Alert)\w*\s*\(\s*"
                r"[\"']([^\"']{4,160})[\"']\s*\)",
                src,
            )
        }
        # A setter destructured from the shared store publishes the one Layout-owned flash;
        # only a page-local state setter mounts a second copy.
        page_sets = {
            label
            for label in page_sets
            if not any(
                re.search(rf"\b{re.escape(setter)}\s*\(\s*[\"']{re.escape(label)}[\"']", src)
                for setter in _shared_store_setters(src)
            )
        }
        for label in sorted(page_sets & flash_values):
            issues.setdefault(path, []).append(
                f'{path}: keeps its own status channel for "{label}", which the persistent '
                f"Layout already publishes as the session flash; both elements can be mounted "
                f'on this route and a text lookup for the message resolves two nodes. The Layout '
                f"owns the session flash; this page renders only its own content."
            )
        repeated = sorted(_status_label_expressions(src) & layout)
        for expression in repeated:
            issues.setdefault(path, []).append(
                f"{path}: renders the persistent Layout's status `{expression}` again; both "
                f"elements stay mounted on this route, so a text lookup for the flash resolves "
                f"two nodes. The Layout owns the session flash; this page renders only its own "
                f"content."
            )
        for label in sorted(_static_status_labels(src) & flash_values):
            issues.setdefault(path, []).append(
                f'{path}: renders a status with the persistent Layout\'s flash text "{label}" '
                f"again; both elements stay mounted on this route, so getByText(\"{label}\") "
                f"resolves two nodes. The Layout owns the session flash; this page renders only "
                f"its own content."
            )
    return issues


def _duplicate_live_message_issues(src: str) -> list[str]:
    """One state variable rendered in two alert/status elements duplicates its visible text.

    A second occurrence guarded by a negated condition (``!confirmOpen``) belongs to the other
    side of a dialog/page switch, so the two are never live together.
    """
    guards: dict[str, list[bool]] = {}
    for tag in re.finditer(r"<([A-Za-z][\w.]*)([^>]*?)>", src, re.S):
        attrs = tag.group(2)
        if not re.search(r"""\brole\s*=\s*['"](?:alert|status)['"]""", attrs):
            continue
        label = re.search(r"""aria-label\s*=\s*\{\s*([A-Za-z_$][\w$]*)\s*\}""", attrs)
        if not label:
            continue
        brace = src.rfind("{", 0, tag.start())
        guard = src[brace : tag.start()] if brace != -1 else ""
        negated = bool(re.search(r"!\s*[A-Za-z_$][\w$.]*", guard))
        guards.setdefault(label.group(1), []).append(negated)
    return [
        f"renders `{name}` in {len(occurrences)} separate alert/status elements; both are live "
        f"at once, so an unscoped text lookup resolves multiple nodes. Render the message in "
        f"exactly one element (the element that owns it) instead of repeating it."
        for name, occurrences in sorted(guards.items())
        if len(occurrences) > 1 and not any(occurrences)
    ]


def _jsx_tag_end(src: str, start: int) -> int:
    """Index of the `>` that closes a JSX tag, ignoring arrows and braces in attributes."""
    quote = ""
    depth = 0
    index = start
    while index < len(src):
        char = src[index]
        if quote:
            if char == "\\":
                index += 2
                continue
            if char == quote:
                quote = ""
            index += 1
            continue
        if char in "\"'`":
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        elif char == ">" and depth == 0:
            return index
        index += 1
    return len(src)


def _text_input_placeholder_issues(src: str) -> list[str]:
    """A text field labelled only by aria-label also carries that name as its placeholder."""
    issues: list[str] = []
    for tag in re.finditer(r"<(input|textarea)\b", src):
        attrs = src[tag.end() : _jsx_tag_end(src, tag.end())]
        label = re.search(r"""aria-label\s*=\s*["']([^"']{1,80})["']""", attrs)
        if not label:
            continue
        if re.search(r"\bplaceholder\s*=", attrs):
            continue
        if tag.group(1) == "input":
            kind = re.search(r"""\btype\s*=\s*["']([^"']+)["']""", attrs)
            if kind and kind.group(1).lower() not in {"text"}:
                continue
        name = label.group(1).strip()
        issues.append(
            f'renders a text field named "{name}" without placeholder="{name}"; '
            f"getByPlaceholder(\"{name}\") then misses the field. Use the accessible name as "
            f"the placeholder when the field has no other placeholder."
        )
    return issues


def _header_gridcell_issues(src: str) -> list[str]:
    """A <th> forced to gridcell loses the columnheader role every header lookup uses."""
    if not re.search(r"""<th\b[^>]*\brole\s*=\s*['"]gridcell['"]""", src):
        return []
    return [
        'renders a <th> as role="gridcell", which removes its columnheader role; '
        "getByRole('columnheader', { name }) then misses the header. Keep <th> without an "
        "explicit gridcell role — gridcell belongs to data cells."
    ]


def _role_table_cell_issues(src: str) -> list[str]:
    """A role="table" exposes cell/columnheader; gridcell belongs to role="grid" only."""
    if not re.search(r"""\brole\s*=\s*['"]table['"]""", src):
        return []
    if not re.search(r"""\brole\s*=\s*['"]gridcell['"]""", src):
        return []
    return [
        'builds a role="table" whose cells are role="gridcell"; a table exposes `cell` for '
        "body cells and `columnheader` for header cells, so getByRole('cell') and "
        "getByRole('columnheader') miss every cell. Use role=\"cell\"/\"columnheader\", or "
        'declare role="grid" if the table really needs gridcells.'
    ]


def _header_row_cell_issues(src: str) -> list[str]:
    """Header-row cells need the columnheader role; td/gridcell inside <thead> loses it."""
    for head in re.finditer(r"<thead\b[^>]*>(.*?)</thead>", src, re.S):
        body = head.group(1)
        if re.search(r"""\brole\s*=\s*['"]gridcell['"]""", body) or re.search(r"<td\b", body):
            return [
                "declares its header-row cells with <td>/gridcell; header cells must expose the "
                "columnheader role, so getByRole('columnheader') finds nothing. Render header "
                "cells as <th> without an explicit gridcell role."
            ]
    return []


def _static_grid_issues(src: str) -> list[str]:
    """A static data table rendered as role="grid" loses the cell role every row lookup uses."""
    if not re.search(r"""\brole\s*=\s*['"]grid['"]""", src) and not re.search(
        r"""\brole\s*=\s*['"]gridcell['"]""", src
    ):
        return []
    if re.search(r"aria-activedescendant|onKeyDown|onkeydown", src):
        return []
    return [
        'renders a static table as role="grid"/"gridcell"; a grid is an interactive composite '
        "widget, and its cells expose the gridcell role, so getByRole('cell') and "
        "getByRole('columnheader') miss the rows. Render tabular data with table semantics: "
        'role="table" with columnheader/cell, or a native <table> with <th>/<td>.'
    ]


def _duplicate_status_text_issues(src: str) -> list[str]:
    """A status element's visible name repeated as another visible prefix breaks unscoped text lookups."""
    names: set[str] = set()
    for tag in re.finditer(r"<([A-Za-z][\w.]*)([^>]*?)>", src, re.S):
        attrs = tag.group(2)
        if not re.search(r"""\brole\s*=\s*['"]status['"]""", attrs):
            continue
        label = re.search(r"""aria-label\s*=\s*['"]([^'"]{2,40})['"]""", attrs)
        if label:
            names.add(label.group(1).strip())
    issues: list[str] = []
    for name in sorted(names):
        for match in re.finditer(rf"""(?<!-)\b([a-z][A-Za-z0-9]*)\s*=\s*['"]{re.escape(name)}['"]""", src):
            before = src[max(0, match.start() - 14) : match.start()]
            if re.search(r"aria-label\s*$", before):
                continue
            tag_start = src.rfind("<", 0, match.start())
            tag_end = src.find(">", match.end())
            if tag_start != -1 and tag_end != -1 and re.search(
                r"""\brole\s*=\s*['"]status['"]""", src[tag_start:tag_end]
            ):
                continue
            issues.append(
                f'renders "{name}" again as the "{match.group(1)}" prop outside the status '
                f'element; an unscoped getByText(/^{name}/) then resolves to multiple nodes. '
                f'Use a different visible prefix there (for example "member since").'
            )
            break
    return issues


def _spelled_limit_issues(src: str) -> list[str]:
    """A numeric limit written as a word does not scan as the value."""
    issues: list[str] = []
    for match in re.finditer(
        r"\b(?:minimum|at least)\b[^.\n\"']{0,24}?\b"
        r"(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b"
        r"[^.\n\"']{0,12}?\b(characters?|chars?|letters?|words?)\b",
        src,
        re.I,
    ):
        digits = {
            "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
            "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
        }[match.group(1).lower()]
        issues.append(
            f'writes the limit as "{match.group(1)} {match.group(2)}"; render it as '
            f'"{digits} {match.group(2)}" so the value scans as a number.'
        )
        break
    if not issues:
        # "minimum of 8 characters" does not contain the phrase "minimum 8 characters".
        match = re.search(
            r"\b(?:minimum|at least)\s+of\s+(\d+)\s+(characters?|chars?|letters?|words?)\b",
            src,
            re.I,
        )
        if match:
            issues.append(
                f'writes the limit as "minimum of {match.group(1)} {match.group(2)}"; render it as '
                f'"minimum {match.group(1)} {match.group(2)}" (or "at least {match.group(1)} '
                f'{match.group(2)}") so the phrase scans as the stated value.'
            )
    return issues


def _aria_label_present(src: str, label: str) -> bool:
    """A literal label, or a template literal whose static head is the label minus its last word.

    Per-item regions (`aria-label={`Tag ${tag.name}`}`) satisfy a plan that enumerates the
    rendered names (`Tag python`, `Tag node.js`) without hand-writing one element per item.
    A plan that lists alternatives (`Asked|Modified|View count`) is satisfied when every
    alternative has its own labelled element.
    """
    if label in src:
        return True
    if "|" in label:
        parts = [part.strip() for part in label.split("|") if part.strip()]
        if parts and all(_aria_label_present(src, part) for part in parts):
            return True
    minus_last = label.rsplit(" ", 1)[0].rstrip()
    for head in re.findall(r"aria-label=\{\s*`([^`$]*)", src):
        static = head.strip()
        if not static:
            continue
        if static == minus_last:
            return True
        if len(static.split()) >= 2 and label.startswith(static):
            return True
        # A plan that spells out a seeded record ("Comment Can you share what you
        # tried so far?") is satisfied by a per-item template whose static head
        # names the kind; the remaining words are record data rendered at runtime.
        if (
            len(label.split()) - len(static.split()) >= 3
            and label.startswith(static + " ")
        ):
            return True
    return False


def _wire_key_present(src: str, key: str) -> bool:
    """True when `key` appears as a wire key: object-literal key, quoted string, or member read."""
    if not src or not key:
        return False
    if re.search(rf"""["']{re.escape(key)}["']""", src):
        return True
    if re.search(rf"(?<![\w$.]){re.escape(key)}\s*\??\s*:", src):
        return True
    # `text(body.passport)`, `raw.passport_number`, `row.holder_name`.
    if re.search(rf"\.\s*{re.escape(key)}\b", src):
        return True
    # Object shorthand: `res.json({ count, trains })` writes the key with no colon.
    return re.search(rf"(?<![\w$.]){re.escape(key)}(?![\w$])", src) is not None


def _wire_contract_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Reconcile the plan's machine-readable wire contract against the generated code.

    The planner records, per endpoint, the exact request/response keys both sides share.
    A key that one side implements and the other never mentions is the drift this check
    exists for: the passenger endpoint serializing `id_number` while the client
    normalizer only accepts `passport_number` leaves every passenger row blank. Fields
    absent from both sides are left to the type/build gates (they are not drift).
    """
    contracts = getattr(plan, "contracts", None) or {}
    endpoints = [e for e in contracts.get("endpoints") or [] if isinstance(e, dict)]
    if not endpoints:
        return {}
    api = sources.get("frontend/src/api.ts", "")
    backend_files = {
        path: src
        for path, src in sources.items()
        if path.startswith("backend/src/routes") and path.endswith(".ts") and src.strip()
    }
    if not api.strip() or not backend_files:
        return {}
    issues: dict[str, list[str]] = {}
    seen: set[tuple[str, str, str]] = set()
    backend_text = "\n".join(
        src
        for path, src in sources.items()
        if path.startswith("backend/src/") and path.endswith(".ts")
    )
    for endpoint in endpoints:
        route = f"{endpoint.get('method')} {endpoint.get('path')}"
        owner = str(endpoint.get("file") or "")
        for kind, fields in (
            ("response", endpoint.get("response_fields") or []),
            ("request", endpoint.get("request_fields") or []),
        ):
            for field in fields:
                field = str(field)
                # Short keys (`id`, `q`) are too common to attribute to one side.
                if len(field) < 3:
                    continue
                in_api = _wire_key_present(api, field)
                in_backend = _wire_key_present(backend_text, field)
                if in_api == in_backend:
                    continue
                if in_backend:
                    target = "frontend/src/api.ts"
                    message = (
                        f'{target}: wire contract `{route}` declares {kind} key "{field}", and the '
                        f"backend serializes it, but the client never reads it; the normalizer's "
                        f'alias list must include "{field}" verbatim (or the client sends it under '
                        f"that exact key), or the field renders empty."
                    )
                else:
                    target = owner if owner in backend_files else sorted(backend_files)[0]
                    message = (
                        f'{target}: wire contract `{route}` declares {kind} key "{field}", and the '
                        f"client uses it, but no backend file emits or reads it under that "
                        f'spelling; serialize/read "{field}" exactly, mapping any differently named '
                        f"column to the wire key."
                    )
                if (target, route, field) in seen:
                    continue
                seen.add((target, route, field))
                issues.setdefault(target, []).append(message)
    return {path: messages[:12] for path, messages in issues.items()}


def _matching_brace(src: str, start: int) -> int:
    """Index of the `}` matching the `{` at `start` (string-aware); len(src) if unbalanced."""
    depth = 0
    quote = ""
    escaped = False
    for index in range(start, len(src)):
        char = src[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
            continue
        if char in "\"'`":
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
    return len(src)


def _request_body_entries(inner: str) -> list[tuple[str, int, int]]:
    """Top-level `key: value` entries of an object literal body as (key, key_start, value_start)."""
    entries: list[tuple[str, int, int]] = []
    depth = 0
    quote = ""
    index = 0
    expect_key = True
    while index < len(inner):
        char = inner[index]
        if quote:
            if char == "\\":
                index += 2
                continue
            if char == quote:
                quote = ""
            index += 1
            continue
        if char in "\"'`":
            quote = char
            index += 1
            continue
        if depth == 0 and expect_key:
            if char in " \t\r\n,":
                index += 1
                continue
            match = re.match(r"([A-Za-z_$][\w$]*)\s*:", inner[index:])
            if match:
                colon = index + match.end() - 1
                entries.append((match.group(1), index, colon + 1))
                index = colon + 1
            expect_key = False
            continue
        if char in "{([":
            depth += 1
        elif char in "})]":
            depth -= 1
        elif char == "," and depth == 0:
            expect_key = True
        index += 1
    return entries


def _backend_body_keys(sources: dict[str, str], method: str, path: str) -> set[str] | None:
    """Request-body keys one backend handler reads, or None when the handler is not found."""
    pattern = re.compile(rf"""app\.{method.lower()}\(\s*["'`]{re.escape(path)}["'`]""")
    for source_path, src in sources.items():
        if not (source_path.startswith("backend/src/routes") and source_path.endswith(".ts")):
            continue
        match = pattern.search(src)
        if not match:
            continue
        following = src.find("app.", match.end())
        body = src[match.end(): following if following != -1 else len(src)]
        return set(re.findall(r"\bbody\.([A-Za-z_$][\w$]*)", body))
    return None


def _value_reads_input_field(src: str, value: str, key: str) -> bool:
    """The entry's value comes from `input.<key>` directly or through a local constant."""
    if re.search(rf"\binput\.{re.escape(key)}\b", value):
        return True
    identifier = value.strip()
    if re.fullmatch(r"[A-Za-z_$][\w$]*", identifier):
        declaration = re.search(
            rf"\bconst\s+{re.escape(identifier)}\s*(?::[^=]+)?=\s*([^;]+);", src
        )
        if declaration and re.search(rf"\binput\.{re.escape(key)}\b", declaration.group(1)):
            return True
    return False


def autofix_request_keys(sources: dict[str, str]) -> dict[str, str]:
    """Rename a request-body key the backend never reads to the key the backend requires.

    The client may send a value under a spelling nobody reads (`date` for the passenger
    handler's `birth_date`), so every submission fails a required-field check while the
    value is present. When the entry's value comes from the model field the backend names,
    the key is renamed deterministically; no model call is spent on it.
    """
    changed: dict[str, str] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        updated = src
        replacements: list[tuple[int, int, str]] = []
        for call in re.finditer(r"""\bapiFetch\b[^(]*\(\s*(["'`])([^"'`$]+)\1""", src):
            method_match = re.search(
                r"""\bmethod\s*:\s*["'`]([A-Za-z]+)["'`]""", src[call.end(): call.end() + 400]
            )
            if not method_match or method_match.group(1).lower() not in {"post", "put", "patch"}:
                continue
            body_match = re.search(
                r"body\s*:\s*JSON\.stringify\(\s*\{", src[call.end(): call.end() + 1200]
            )
            if not body_match:
                continue
            literal_start = call.end() + body_match.end() - 1
            literal_end = _matching_brace(src, literal_start)
            inner = src[literal_start + 1: literal_end]
            entries = _request_body_entries(inner)
            if not entries:
                continue
            backend_keys = _backend_body_keys(sources, method_match.group(1), call.group(2))
            if not backend_keys:
                continue
            client_keys = {key for key, _, _ in entries}
            missing = [key for key in sorted(backend_keys) if key not in client_keys and len(key) >= 3]
            extras = [entry for entry in entries if entry[0] not in backend_keys]
            for key in missing:
                candidate = None
                for entry_name, key_start, value_start in extras:
                    later = [other_start for other_key, other_start, _ in entries if other_start > key_start]
                    value_end = min(later) if later else len(inner)
                    value = inner[value_start:value_end].strip().rstrip(",").strip()
                    if _value_reads_input_field(src, value, key):
                        candidate = (entry_name, key_start)
                        break
                if candidate is None:
                    for entry_name, key_start, value_start in extras:
                        if key.lower().endswith(entry_name.lower()) or entry_name.lower().endswith(key.lower()):
                            candidate = (entry_name, key_start)
                            break
                if candidate is None:
                    continue
                extras = [entry for entry in extras if entry[0] != candidate[0]]
                replacements.append((literal_start + 1 + candidate[1], literal_start + 1 + candidate[1] + len(candidate[0]), key))
        for start, end, key in sorted(replacements, reverse=True):
            updated = updated[:start] + key + updated[end:]
        if updated != src:
            changed[path] = updated
    return changed


def _link_role_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A plan `link "X"` rendered only as a menuitem/button is not the declared link.

    Requirement role annotations outrank generic menu semantics; a menu option the
    requirement calls a link must expose the link role, or a `getByRole('link')`
    lookup waits forever.
    """
    declared: set[str] = set()
    for section in plan.sections:
        for role, name in extract_section_contracts(section.path, section.body).get("controls", []):
            if role == "link" and name and not re.search(r"[{}<>$]", name):
                declared.add(name)
    if not declared:
        return {}
    text = "\n".join(sources.values())

    def has_link(name: str) -> bool:
        pattern = re.compile(
            rf"<(?:Link|a)\b([^>]*)>(?:(?!</(?:Link|a)>)[\s\S]){{0,300}}?{re.escape(name)}"
        )
        for match in pattern.finditer(text):
            attrs = match.group(1)
            if re.search(r"role\s*=\s*[\"'](?:menuitem|button|tab|option)[\"']", attrs):
                continue  # an explicit role replaces the implicit link role
            labelled = re.search(r"aria-label\s*=\s*[\"']([^\"']*)[\"']", attrs)
            if labelled and labelled.group(1) != name:
                continue  # the accessible name is the label, not the text
            return True
        return False

    issues: dict[str, list[str]] = {}
    for name in sorted(declared):
        if has_link(name):
            continue
        other = re.search(
            rf"role=[\"'](?:menuitem|button)['\"][^>]*>(?:(?!</)[\s\S]){{0,200}}?{re.escape(name)}",
            text,
        )
        if not other:
            continue
        owner = "frontend/src/components.tsx" if "frontend/src/components.tsx" in sources else ""
        if not owner:
            owner = next((path for path, src in sources.items()
                          if re.search(rf">{re.escape(name)}<", src)), "")
        if not owner:
            continue
        issues.setdefault(owner, []).append(
            f'{owner}: the plan declares link "{name}", but it renders only as a '
            f'menuitem/button; the requirement\'s role annotation outranks menu semantics, so '
            f'render it as a <Link>/<a> with that accessible name.'
        )
    return issues


_OWNER_COLUMN_RE = re.compile(
    r"^(?:[a-z][a-z0-9]*_)?(?:user|account|owner|author|customer|member|client|buyer|"
    r"traveler|profile|student|employee|household)_id$",
    re.I,
)
# Credentials and opaque identifiers are globally unique by construction.
_GLOBAL_UNIQUE_BY_NATURE_RE = re.compile(
    r"(?:token|secret|hash|salt|uuid|nonce|session|otp|code)$", re.I
)


def _split_sql_columns(body: str) -> list[str]:
    """Split a CREATE TABLE body on top-level commas."""
    parts: list[str] = []
    depth = 0
    quote = ""
    start = 0
    for index, char in enumerate(body):
        if quote:
            if char == quote:
                quote = ""
            continue
        if char in "\"'`":
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(body[start:index])
            start = index + 1
    parts.append(body[start:])
    return [part.strip() for part in parts if part.strip()]


def _owner_scoped_unique_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A per-owner value marked table-global UNIQUE rejects another owner's value.

    Scenario accounts are isolated but reuse the same test values (a fresh passport,
    a contact handle). A column-level `UNIQUE("passport")` on a table scoped by
    `account_id`, or a duplicate query that filters only on the value, makes the
    second account's legitimate create fail with the requirement's duplicate error.
    """
    schema = sources.get("backend/src/schema.sql", "")
    if not schema.strip():
        return {}
    issues: dict[str, list[str]] = {}
    scoped: dict[tuple[str, str], str] = {}  # (table, column) -> owner for composite keys
    for match in re.finditer(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"']?([A-Za-z_][\w]*)[\"']?\s*\(([\s\S]*?)\)\s*;",
        schema,
        re.I,
    ):
        table, body = match.group(1), match.group(2)
        columns: dict[str, str] = {}
        composites: list[set[str]] = []
        for part in _split_sql_columns(body):
            composite = re.match(r"UNIQUE\s*\(([^)]*)\)", part, re.I)
            if composite:
                composites.append({
                    name.strip().strip("\"'`").lower()
                    for name in composite.group(1).split(",")
                })
                continue
            column = re.match(r"[\"']?([A-Za-z_][\w]*)[\"']?\s+([\s\S]+)", part)
            if column:
                columns[column.group(1)] = column.group(2)
        owner = next((name for name in columns if _OWNER_COLUMN_RE.match(name)), "")
        if not owner:
            continue
        for composite in composites:
            for name in composite:
                if name != owner.lower() and owner.lower() in composite:
                    scoped[(table.lower(), name)] = owner
        for name, definition in columns.items():
            if name == owner or re.search(r"\bPRIMARY\s+KEY\b", definition, re.I):
                continue
            if _GLOBAL_UNIQUE_BY_NATURE_RE.search(name):
                continue
            if not re.search(r"\bUNIQUE\b", definition, re.I):
                continue
            if any({owner.lower(), name.lower()} <= composite for composite in composites):
                continue
            scoped[(table.lower(), name.lower())] = owner
            issues.setdefault("backend/src/schema.sql", []).append(
                f'backend/src/schema.sql: table "{table}" scopes rows by "{owner}", but "{name}" '
                f'is UNIQUE across the whole table; two accounts may legitimately use the same '
                f'value and the second create fails. Declare UNIQUE("{owner}", "{name}") and drop '
                f"the column-level UNIQUE."
            )
    # The schema can be right while a duplicate probe still filters on the value alone;
    # the probe then enforces the global uniqueness the composite key removes.
    reported: set[tuple[str, str, str]] = set()
    for path, src in sources.items():
        if not path.startswith("backend/src/") or not path.endswith(".ts"):
            continue
        for probe in re.finditer(
            r"SELECT\s+[\"']?id[\"']?\s+FROM\s+[\"']?([A-Za-z_][\w]*)[\"']?([^;]{0,300})",
            src,
            re.I,
        ):
            table = probe.group(1).lower()
            where = re.search(r"WHERE([^;]{0,300})", probe.group(2), re.I)
            if not where:
                continue
            columns = re.findall(
                r"(?:lower\s*\(\s*)?[\"']?([A-Za-z_][\w]*)[\"']?\s*\)?\s*=", where.group(1), re.I
            )
            for column in columns:
                owner = scoped.get((table, column.lower()))
                if not owner:
                    continue
                if any(name.lower() == owner.lower() for name in columns):
                    continue
                if (path, table, column) in reported:
                    continue
                reported.add((path, table, column))
                issues.setdefault(path, []).append(
                    f'{path}: the duplicate check on "{table}"."{column}" filters by that value '
                    f"alone; another account's row matches and a fresh value is rejected. Scope "
                    f'the query with "{owner}" = the current account.'
                )
    return issues


def _catalog_label_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A catalog entry the requirement labels must render that label, not the seed key.

    The plan records key→label pairs derived from the requirement's own prose and seed
    prices. When no generated source contains the label at all, the catalog entry can
    only render by its short seed key, which is not the phrase the requirement names.
    """
    labels = [
        item for item in ((getattr(plan, "contracts", None) or {}).get("labels") or [])
        if isinstance(item, dict) and item.get("key") and item.get("label")
    ]
    if not labels:
        return {}
    pages = {
        path: src for path, src in sources.items()
        if path.startswith("frontend/src/pages/") and path.endswith(".tsx") and src.strip()
    }
    if not pages:
        return {}
    issues: dict[str, list[str]] = {}
    for item in labels:
        key = str(item["key"])
        label = str(item["label"])
        if any(label.lower() in src.lower() for src in sources.values()):
            continue
        owners = [path for path, src in pages.items()
                  if re.search(rf"\b{re.escape(key)}\b", src, re.I)] or [sorted(pages)[0]]
        target = owners[0]
        issues.setdefault(target, []).append(
            f'{target}: the requirement labels catalog entry "{key}" as "{label}", but no '
            f'generated source renders that label; render "{label}" verbatim wherever the entry '
            f'appears (row, cell, option, detail panel) instead of the bare key "{key}".'
        )
    return issues


def _catalog_label_case_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A catalog label with a capitalized variant renders that variant where it stands alone.

    The requirement's row copy names the entry ``Second-class seat``; a page that renders
    only the lowercase variant in its data rows is a different (case-sensitive) string. The
    lowercase form belongs only to the requirement's own price-and-availability sentence.
    """
    labels = [
        item for item in ((getattr(plan, "contracts", None) or {}).get("labels") or [])
        if isinstance(item, dict) and item.get("key") and item.get("label")
    ]
    if not labels:
        return {}
    pages = {
        path: src for path, src in sources.items()
        if path.startswith("frontend/src/pages/") and path.endswith(".tsx") and src.strip()
    }
    combined = "\n".join(sources.values())
    helper_cache: dict[tuple[str, str], bool] = {}

    def helper_renders(name: str, form: str, seen: frozenset[str] = frozenset()) -> bool:
        """The helper's body spells the label, directly or through another helper."""
        key = (name, form)
        if key in helper_cache:
            return helper_cache[key]
        if name in seen:
            return False
        body = _function_body(combined, name)
        if body is None:
            helper_cache[key] = False
            return False
        found = bool(re.search(rf"""["']\s*{re.escape(form)}\s*["']""", body))
        if not found:
            # A helper that returns an entry of a module label map carries the spelling in
            # that map. Only maps the returned expression draws from count: a helper that
            # mentions several maps still returns one spelling.
            loop_sources: dict[str, str] = {}
            for loop in re.finditer(
                r"for\s*\(\s*(?:const|let|var)\s*\[?([^\]\)]*?)\]?\s+(?:of|in)\s+"
                r"(?:Object\.(?:entries|keys|values)\(\s*)?([A-Z][A-Z0-9_]{2,})",
                body,
            ):
                for var in re.split(r",\s*", loop.group(1)):
                    # The first loop that returns early decides the spelling; a later
                    # fallback loop must not mask it.
                    loop_sources.setdefault(var.strip(), loop.group(2))
            returned: set[str] = set()
            for expr in re.findall(r"\breturn\b([^;]{0,200})", body):
                returned |= set(re.findall(r"\b([A-Z][A-Z0-9_]{2,})\b", expr))
                for var in re.findall(r"\b([a-z][A-Za-z0-9_]*)\b", expr):
                    if var in loop_sources:
                        returned.add(loop_sources[var])
            for ident in returned:
                definition = re.search(
                    rf"\b{re.escape(ident)}\b\s*(?::[^=\n]+)?=\s*[\[{{]", combined
                )
                if definition and re.search(
                    rf"""["']\s*{re.escape(form)}\s*["']""",
                    combined[definition.start():definition.start() + 900],
                ):
                    found = True
                    break
        if not found:
            inner_seen = seen | {name}
            for inner in re.findall(r"\b([A-Za-z_$][\w$]*)\s*\(", body):
                if helper_renders(inner, form, inner_seen):
                    found = True
                    break
        helper_cache[key] = found
        return found

    def rendered_in(block: str, form: str, src: str) -> bool:
        if re.search(rf"""["'>]\s*{re.escape(form)}\s*["'<]""", block):
            return True
        # A row that renders the label through a helper or a constant carries the string in
        # that helper/constant, not in the row markup.
        for call in re.finditer(r"\b([A-Za-z_$][\w$]*)\s*\(", block):
            if helper_renders(call.group(1), form):
                return True
        for name in set(re.findall(r"\b([A-Za-z_$][\w$]*)\b", block)):
            if re.search(
                rf"""\b{re.escape(name)}\b[^;\n]{{0,200}}["']\s*{re.escape(form)}\s*["']""",
                src,
            ):
                return True
        return False

    issues: dict[str, list[str]] = {}
    for item in labels:
        label = str(item["label"])
        variants = [str(form) for form in item.get("variants") or []]
        caps = [form for form in variants if form[:1].isupper() and form[1:] == label[1:]]
        if not caps or "<tr" not in "".join(pages.values()):
            continue
        for path, src in pages.items():
            if "<tr" not in src:
                continue
            rows = re.findall(r"<tr\b.*?</tr>", src, re.S) or [src]
            deficient = any(
                rendered_in(row, label, src)
                and not any(rendered_in(row, form, src) for form in caps)
                for row in rows
            )
            if not deficient:
                continue
            issues.setdefault(path, []).append(
                f'{path}: renders the catalog label in lowercase as "{label}" inside its data '
                f'rows; the standalone label is "{caps[0]}" (a case-sensitive text lookup on the '
                f'row does not match "{label}"). Keep the lowercase form only inside the '
                f'price-and-availability sentence that spells it that way.'
            )
    return issues


def _constant_row_label_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A control rendered once per row must not carry the same literal accessible name.

    `items.map((item) => …<input aria-label="Example…">…)` gives every row an identical
    name; the scenario's row lookup then resolves several elements and strict mode fails
    even though the intended row is visible. The label belongs to the row's own data.
    """
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        for match in re.finditer(
            r"\.map\(\s*(?:async\s*)?\(?\s*([A-Za-z_$][\w$]*)\s*(?:,[^)]*)?\)?\s*=>", src
        ):
            param = match.group(1)
            open_paren = src.find("(", match.start())
            close_paren = _matching_paren(src, open_paren)
            if close_paren <= open_paren:
                continue
            span = src[match.end():close_paren]
            label = ""
            for tag in re.finditer(r"<[A-Za-z][\w.]*[^>]{0,500}>", span):
                opening = tag.group(0)
                literal = re.search(r"""aria-label\s*=\s*["']([^"']{2,})["']""", opening)
                if not literal:
                    continue
                # A per-row action button keeps its action name ("Up vote", "Accepted
                # answer"); the defect is a selection control whose name is the row's
                # identity — a checkbox/radio named after the example record.
                if re.match(r"<input\b", opening):
                    if not re.search(r"""type\s*=\s*["'](?:checkbox|radio)["']""", opening):
                        continue
                elif not re.search(r"""role\s*=\s*["'](?:checkbox|radio)["']""", opening):
                    continue
                label = literal.group(1).strip()
                break
            if not label:
                continue
            # Only a callback that renders its mapped record is a per-record list; a map
            # over static config renders no row data.
            if not re.search(rf"\{{\s*[^}}]*\b{re.escape(param)}\b", span):
                continue
            issues.setdefault(path, []).append(
                f'{path}: every row rendered by this `.map(...)` carries the same literal '
                f'aria-label "{label}", so two rows expose the same accessible name and a '
                f"role/name lookup matches more than one. Derive the control's label from the "
                f"row's own `{param}` value (for example `aria-label={{{param}.name}}`) instead "
                f"of a constant."
            )
            break
    return issues


def _fetcher_resources(api_src: str) -> dict[str, str]:
    """Client fetcher name -> resource segment, for fetchers interpolating a parameter."""
    out: dict[str, str] = {}
    for match in re.finditer(
        r"export\s+(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)", api_src
    ):
        name = match.group(1)
        params = [
            part.split(":")[0].split("=")[0].strip()
            for part in match.group(2).split(",")
            if part.strip()
        ]
        if not params:
            continue
        body = api_src[match.end():match.end() + 900]
        for param in params:
            # Only a fetcher whose URL ends at the interpolation addresses one record by
            # that value; `/api/books/${bookId}/pages` is a nested collection, not a detail.
            target = re.search(
                r"(?:/api)?/([A-Za-z0-9_-]+)/\$\{[^}]{0,80}\b" + re.escape(param)
                + r"\b[^}]{0,20}\}(?=\s*[`'\"?&$#]|\s*\Z)",
                body,
            )
            if target:
                out[name] = target.group(1)
                break
    return out


def _detail_identity_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A detail navigation must carry the key the detail endpoint resolves.

    Clicking a row opens the detail view with the record's public code while
    `/api/<resource>/:id` looks the row up by `id`; the fetch then 404s and the detail
    view stays on its loading state. The navigation and the endpoint must agree on one
    identifier.
    """
    api = sources.get("frontend/src/api.ts", "")
    fetchers = _fetcher_resources(api) if api.strip() else {}
    if not fetchers:
        return {}
    details: dict[str, list[tuple[str, str, set[str], str]]] = {}
    for path, src in sources.items():
        if not (path.startswith("backend/src/routes") and path.endswith(".ts")):
            continue
        for match in re.finditer(
            r"""app\.(?:get|post|put|patch|delete)\(\s*["'`](/api/[^"'`]+)["'`]""", src
        ):
            route = match.group(1)
            if not re.search(r"/:[A-Za-z_]\w*", route):
                continue
            resource = route.split("/api/", 1)[1].split("/")[0]
            following = src.find("app.", match.end())
            body = src[match.end(): following if following != -1 else len(src)]
            lookup = re.search(r"""WHERE\s+["']?([A-Za-z_][\w]*)["']?\s*=\s*\?""", body, re.I)
            if lookup:
                accepted = {
                    col.lower()
                    for col in re.findall(
                        r"""WHERE\s+["']?([A-Za-z_][\w]*)["']?\s*=""", body, re.I
                    )
                }
                details.setdefault(resource, []).append(
                    (route, lookup.group(1), accepted, path)
                )
    if not details:
        return {}
    # A URL key a page reads from the location, and the fetcher it feeds that value to.
    reads: dict[str, set[str]] = {}
    path_reads: dict[str, set[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        for match in re.finditer(
            r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*[^;\n]*\.get\(\s*[\"']([A-Za-z0-9_-]+)[\"']",
            src,
        ):
            variable, key = match.group(1), match.group(2)
            for call in re.finditer(r"\b([A-Za-z_$][\w$]*)\(\s*" + re.escape(variable) + r"\b", src):
                if call.group(1) in fetchers:
                    reads.setdefault(key, set()).add(fetchers[call.group(1)])
        # A page addressed by path params (`matchRoute("/booking/:id", …)`) fetches the
        # record with the value it extracts from the match.
        for route in re.finditer(r"""matchRoute\(\s*["'](/[^"']*)["']""", src):
            pattern = route.group(1)
            prefix = pattern.split("/:")[0]
            if not prefix or prefix == "/":
                continue
            match_var = re.search(
                r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*matchRoute\(", src
            )
            if not match_var:
                continue
            values = re.findall(
                r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*"
                + re.escape(match_var.group(1)) + r"\??\.[A-Za-z_$][\w$]*",
                src,
            )
            for value in values:
                for call in re.finditer(r"\b([A-Za-z_$][\w$]*)\(\s*" + re.escape(value) + r"\b", src):
                    if call.group(1) in fetchers:
                        path_reads.setdefault(prefix, set()).add(fetchers[call.group(1)])
    issues: dict[str, list[str]] = {}
    seen: set[tuple[str, str, str]] = set()

    def report(path, key, field, resources) -> None:
        for resource in sorted(resources):
            for route, column, accepted, _owner in details.get(resource, []):
                if field.lower() == column.lower() or field.lower() in accepted:
                    continue
                marker = (path, key, field)
                if marker in seen:
                    continue
                seen.add(marker)
                issues.setdefault(path, []).append(
                    f'{path}: this navigation puts the record\'s "{field}" into the "{key}" '
                    f'URL value, but `{route}` resolves rows by "{column}"; the detail page '
                    f"fetches with that value and gets 404, so it never leaves its loading "
                    f'state. Pass the record\'s "{column}" in the URL, or make the endpoint '
                    f'resolve "{field}" (`WHERE "{field}" = ?`).'
                )

    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        for match in re.finditer(
            r"[?&]([A-Za-z0-9_-]{2,20})=[^;]{0,120}?\b([A-Za-z_$][\w$]*)\.([A-Za-z_$][\w$]*)",
            src,
        ):
            key, _obj, field = match.group(1), match.group(2), match.group(3)
            report(path, key, field, reads.get(key) or set())
        for match in re.finditer(
            r"`(/[A-Za-z0-9_\-/]*?)/\$\{[^}]{0,120}?\b([A-Za-z_$][\w$]*)\.([A-Za-z_$][\w$]*)",
            src,
        ):
            prefix, _obj, field = match.group(1), match.group(2), match.group(3)
            report(path, prefix, field, path_reads.get(prefix) or set())
        # A query built through URLSearchParams carries the field too:
        # `params.set("train", String(train.train_no))`.
        for match in re.finditer(
            r"""\.(?:set|append)\(\s*["']([A-Za-z0-9_-]{2,20})["']\s*,\s*"""
            r"""(?:String\(\s*)?([A-Za-z_$][\w$]*)\.([A-Za-z_$][\w$]*)""",
            src,
        ):
            key, _obj, field = match.group(1), match.group(2), match.group(3)
            report(path, key, field, reads.get(key) or set())
    return issues


def _ambiguous_error_status_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """One status for two different failures cannot carry two different messages.

    A sign-in handler that answers an unknown account and a wrong password with the
    same status exposes only one status to the client, which maps statuses to the
    requirement's distinct messages; one of them then never renders.
    """
    frontend = {
        path: src for path, src in sources.items() if path.startswith("frontend/src/")
    }
    status_maps: dict[int, list[str]] = {}
    status_literals: list[tuple[int, str, str]] = []
    for path, src in frontend.items():
        for match in re.finditer(r"(?:status|code|res\.status|response\.status)\s*===\s*(\d{3})\b", src):
            # Only a status that selects a literal message is a message map; a status
            # check that clears a session selects no copy.
            window = src[match.end():match.end() + 240]
            literal = re.search(r"""["']([^"']{4,120})["']""", window)
            if not literal or " " not in literal.group(1):
                continue
            status = int(match.group(1))
            status_maps.setdefault(status, []).append(path)
            status_literals.append((status, literal.group(1), path))
    if not status_maps:
        return {}
    issues: dict[str, list[str]] = {}
    # A client that tells failures apart by status is only right when the endpoint answers
    # that status. The handler may compute one status and send the distinguishing copy as
    # the message; the mapped code then never arrives and the client renders another branch.
    backend = {
        path: src for path, src in sources.items() if path.startswith("backend/src/")
    }
    handlers: list[tuple[str, str, str]] = []
    for bpath, bsrc in backend.items():
        if not bpath.startswith("backend/src/routes"):
            continue
        for handler in re.finditer(
            r"""app\.(get|post|put|patch|delete)\(\s*["'`]([^"'`]+)["'`]""", bsrc
        ):
            following = bsrc.find("app.", handler.end())
            handlers.append(
                (bpath, handler.group(2), bsrc[handler.end() : following if following != -1 else len(bsrc)])
            )
    for status, message, target in status_literals:
        message_helpers = {
            fn.group(1)
            for bpath, bsrc in backend.items()
            for fn in re.finditer(r"(?:export\s+)?(?:async\s+)?function\s+(\w+)", bsrc)
            if message in (_function_body(bsrc, fn.group(1)) or "")
        }
        for bpath, route, body in handlers:
            if message not in body and not any(
                re.search(rf"\b{re.escape(helper)}\s*\(", body) for helper in message_helpers
            ):
                continue
            possible = set(re.findall(r"\.status\(\s*(\d{3})\s*\)", body))
            for branch in re.finditer(r"\?\s*(\d{3})\s*:\s*(\d{3})|:\s*(\d{3})\s*\?\s*(\d{3})", body):
                possible |= {value for value in branch.groups() if value}
            if not possible or str(status) in possible:
                continue
            issues.setdefault(target, []).append(
                f"{target}: the client maps HTTP {status} to \"{message}\", but "
                f"`{route}` in {bpath} can only answer {', '.join(sorted(possible))} — it "
                f"sends that text under one computed status. The client therefore renders "
                f"the wrong branch and \"{message}\" never appears. Distinguish the failures "
                f"by the response's message/error code, or return a distinct numeric status "
                f"per condition."
            )
            break
    for path, src in sources.items():
        if not (path.startswith("backend/src/routes") and path.endswith(".ts")):
            continue
        for handler in re.finditer(
            r"""app\.(get|post|put|patch|delete)\(\s*["'`]([^"'`]+)["'`]""", src
        ):
            following = src.find("app.", handler.end())
            body = src[handler.end(): following if following != -1 else len(src)]
            codes_by_status: dict[int, set[str]] = {}
            for branch in re.finditer(
                r"""\.status\(\s*(\d{3})\s*\)\s*\.(?:json|jsonp|send)\(\s*\{\s*(?:error|message)\s*:\s*"""
                r"""([A-Za-z_$][\w$]*|["'][^"']+["'])""",
                body,
            ):
                status = int(branch.group(1))
                code = branch.group(2)
                if code.startswith(("\"", "'")):
                    code = code[1:-1]
                codes_by_status.setdefault(status, set()).add(code)
            for status, codes in codes_by_status.items():
                if len(codes) < 2:
                    continue
                for target in status_maps.get(status, []):
                    issues.setdefault(target, []).append(
                        f"{target}: the client maps HTTP {status} to one message, but "
                        f"`{handler.group(2)}` in {path} returns {status} for "
                        f"{len(codes)} different failures ({', '.join(sorted(map(str, codes)))}); "
                        f"the requirement's distinct messages cannot be told apart. Return a "
                        f"distinct status per condition or map the response's error code to the "
                        f"message instead of the status."
                    )
                    break
    return {path: list(dict.fromkeys(messages)) for path, messages in issues.items()}


_SETTIMEOUT_NAVIGATE_RE = re.compile(r"\b(?:window\s*\.\s*)?setTimeout\s*\(")


def _delayed_navigation_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A navigation scheduled on a timer keeps running after the page is left.

    A sign-in handler that calls ``setTimeout(() => navigate('/'), 1500)`` redirects later,
    so any step the user (or a scenario) performs in that window is undone: the timer fires
    on whatever view is current and pushes it back to the destination. Navigate in the same
    tick as the state change, or let the destination render the confirmation.
    """
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".tsx", ".ts"))):
            continue
        # A timer whose id is cancelled on unmount cannot fire on the next view.
        if re.search(r"\bclearTimeout\s*\(", src):
            continue
        for call in _SETTIMEOUT_NAVIGATE_RE.finditer(src):
            end = _matching_paren(src, src.find("(", call.start()))
            if end <= call.start():
                continue
            block = src[call.end() : end]
            navigation = re.search(r"\bnavigate\s*\(\s*([^)\n]*)", block)
            if not navigation:
                continue
            issues.setdefault(path, []).append(
                f"this page schedules `navigate({navigation.group(1).strip()[:40]})` inside a "
                f"`setTimeout`; the timer keeps running after the user leaves this page, so a "
                f"step performed in that window is undone — the timer fires on the next view "
                f"and pushes it back. Navigate in the same tick as the state change, or let "
                f"the destination render the confirmation."
            )
    return issues


_TRANSIENT_CONST_RE = re.compile(
    r"""^\s*const\s+([A-Za-z_$][\w$]*)\s*(?::\s*[^=]+)?=\s*(["'`])([^"'`\\]*)\2\s*;?\s*$""",
    re.M,
)


def _transient_status_issues(src: str) -> list[str]:
    """A status set in page-local state and then unmounted by navigation never renders.

    A handler that sets a success message through a local ``useState`` setter and then calls
    ``navigate(...)`` drops the message with the page: the requirement's status lookup finds
    nothing on the destination. The message has to live in shared state the persistent
    Layout renders, or on the destination page.
    """
    setters = {}
    for match in re.finditer(
        r"\bconst\s*\[\s*([A-Za-z_$][\w$]*)\s*,\s*(set[A-Z][\w$]*)\s*\]\s*=\s*useState", src
    ):
        setters[match.group(2)] = match.group(1)
    if not setters or "navigate" not in src:
        return []
    constants = {m.group(1): m.group(3) for m in _TRANSIENT_CONST_RE.finditer(src)}
    live_regions = [
        (m.start(), src[m.start(): m.end() + 160])
        for m in re.finditer(
            r"""<[A-Za-z][\w.]*[^<>]*\brole\s*=\s*['"](?:status|alert)['"][^<>]*>""", src
        )
    ]
    issues: list[str] = []
    seen: set[str] = set()
    for setter, state in sorted(setters.items()):
        for call in re.finditer(rf"\b{re.escape(setter)}\(\s*([^()\n]{{0,120}})\)", src):
            raw = call.group(1).strip()
            quoted = re.fullmatch(r"""(["'`])((?:(?!\1)[\s\S]){0,120})\1""", raw)
            literal = quoted.group(2) if quoted else constants.get(raw, "")
            if not literal or "${" in literal or len(literal) < 3:
                continue
            if not any(
                state in region or raw in region or literal in region
                for _, region in live_regions
            ):
                continue
            closes = [
                index for index in (
                    src.find("\n  };", call.end(), call.end() + 900),
                    src.find("\n  }", call.end(), call.end() + 900),
                ) if index != -1
            ]
            end = min(closes) if closes else call.end() + 900
            window = src[call.end(): end]
            navigation = re.search(r"\bnavigate\s*\(", window)
            if not navigation or re.search(r"\breturn\b", window[: navigation.start()]):
                continue
            if "setTimeout" in window[: navigation.start()]:
                continue
            if any(
                other != setter
                and (
                    (other_arg[1:-1] if other_arg[0] in "\"'`" else constants.get(other_arg)) == literal
                )
                for other, other_arg in re.findall(
                    rf"""\b(set[A-Z][\w$]*)\(\s*([A-Za-z_$][\w$]*|["'`][^"'`]*["'`])\s*\)""", src
                )
            ):
                continue
            key = f"{setter}:{literal}"
            if key in seen:
                continue
            seen.add(key)
            issues.append(
                f"`{setter}(\"{literal}\")` sets a page-local status and the same handler then "
                f"calls `navigate(...)`; the page unmounts, so the status never renders. Publish "
                f"the message to the shared store the persistent Layout renders before navigating "
                f"(or render it on the destination page) instead of state that disappears with "
                f"this page."
            )
    return issues


_COMPOUND_COPY_RE = re.compile(r"([A-Z][^.;\n\"“”]{6,140},\s+[A-Z][^.;\n\"“”]{6,140}:)")


def _compound_copy_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A compound requirement sentence split into a heading plus a paragraph loses its comma.

    The requirement writes the sentence on one line (clauses joined by a comma, ending in a
    colon). A page that renders the tail clause in its own element and the earlier words in a
    heading leaves no element carrying the full sentence, so a text lookup finds nothing.
    """
    plan_text = (getattr(plan, "shared", "") or "") + "\n" + "\n".join(
        section.body for section in plan.sections
    )
    sentences = sorted({m.group(1) for m in _COMPOUND_COPY_RE.finditer(plan_text)})
    if not sentences:
        return {}
    text_nodes: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".tsx", ".jsx"))):
            continue
        nodes = [
            re.sub(r"\s+", " ", m.group(1)).strip()
            for m in re.finditer(r">([^<>{}]{4,200})<", src)
        ]
        if nodes:
            text_nodes[path] = nodes
    if not text_nodes:
        return {}
    issues: dict[str, list[str]] = {}
    for sentence in sentences:
        if any(sentence in src for src in sources.values()):
            continue
        for comma in re.finditer(r",\s+", sentence):
            tail = sentence[comma.end():].strip()
            if len(tail) < 12:
                continue
            left_words = sentence[: comma.start()].split()
            anchor = " ".join(left_words[-3:])
            for path, nodes in text_nodes.items():
                if anchor not in sources[path]:
                    continue
                if not any(node == tail for node in nodes):
                    continue
                left_node = next((node for node in nodes if anchor in node), "")
                display = f"{left_node}, {tail}" if left_node else sentence
                issues.setdefault(path, []).append(
                    f'{path}: the requirement gives "{sentence}" as one sentence; this file '
                    f'renders only its tail clause "{tail}" in its own element. Render '
                    f'"{display}" verbatim in a single element (keeping the comma and the '
                    f'colon) instead of splitting it across a heading and a paragraph.'
                )
                break
    return issues


def _aria_label_resolves(src: str, name: str) -> bool:
    """An aria-label carries the message as a literal, a constant, or the state it renders."""
    if re.search(
        rf"""aria-label\s*=\s*(?:["']{re.escape(name)}["']|\{{[^}}]*{re.escape(name)})""",
        src,
    ):
        return True
    constants = {
        ident: value
        for ident, value in re.findall(
            r"""\bconst\s+([A-Za-z_$][\w$]*)\s*=\s*["']([^"']+)["']""", src
        )
    }
    for ident, value in constants.items():
        if value == name and re.search(
            rf"aria-label\s*=\s*\{{\s*{re.escape(ident)}\s*\}}", src
        ):
            return True
    for match in re.finditer(r"aria-label\s*=\s*\{\s*([A-Za-z_$][\w$]*)\s*\}", src):
        ident = match.group(1)
        definition = re.search(
            rf"\b(?:const|let)\s+{re.escape(ident)}\b[^=]*=\s*(.*?);", src, re.S
        )
        if definition and re.search(
            rf"""["'`][^"'`]*{re.escape(name)}[^"'`]*["'`]""", definition.group(1)
        ):
            return True
    for match in re.finditer(r"aria-label\s*=\s*\{\s*([A-Za-z_$][\w$]*)\s*\}", src):
        ident = match.group(1)
        setter = "set" + ident[:1].upper() + ident[1:]
        # The region's accessible name is the state it renders; a state set anywhere in
        # the source carries the message at runtime (for example a flash read into state).
        if re.search(rf"\b{re.escape(setter)}\s*\(", src):
            return True
        for assigned in re.finditer(
            rf"""\b{re.escape(setter)}\(\s*([A-Za-z_$][\w$]*|["'`][^"'`]*["'`])\s*\)""", src
        ):
            value = assigned.group(1)
            literal = value[1:-1] if value[0] in "\"'`" else constants.get(value)
            if literal == name:
                return True
    return False


_INVENTORY_COERCION_RE = re.compile(
    r"""\b(available|availability|stock|inventory|remaining|remaining_count|seats_left)\s*:\s*"""
    r"""(?:bool|toBool|asBool|Boolean|Number|numeric|parseInt|parseFloat)\s*\("""
)


def _inventory_coercion_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Boolean/numeric coercion of an inventory field erases the seeded value's meaning.

    A count of 1 and a non-numeric sentinel both collapse to ``true`` (or 0), so the row can
    no longer render the requirement's distinct strings — ``1 left`` for a single seat,
    ``Enough left`` for the sentinel. The raw value travels through the response mapper.
    """
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".ts")):
            continue
        for match in _INVENTORY_COERCION_RE.finditer(src):
            issues.setdefault(path, []).append(
                f"{path}: the response mapper coerces `{match.group(1)}` to a boolean/number; "
                f"a count of 1 and a non-numeric sentinel then both read as the same value, so "
                f"the page cannot render the requirement's distinct availability strings. Keep "
                f"the seeded value (number or sentinel string) unchanged and let the renderer "
                f"distinguish zero, single, larger counts and the sentinel."
            )
            break
    return issues


_NAV_LANDMARK_RE = re.compile(r"([A-Z][A-Za-z0-9 ()'’/&-]{2,60}?)\s+is a navigation landmark")


def _navigation_landmark_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A surface the requirement calls a navigation landmark must be the named <nav> itself."""
    plan_text = (getattr(plan, "shared", "") or "") + "\n" + "\n".join(
        section.body for section in plan.sections
    )
    names: list[str] = []
    for match in _NAV_LANDMARK_RE.finditer(plan_text):
        name = match.group(1).strip()
        if len(name) >= 3 and name not in names:
            names.append(name)
    if not names:
        return {}
    tags = [
        (match.group(1).lower(), match.group(2))
        for path, src in sources.items()
        if path.startswith("frontend/src/")
        for match in re.finditer(r"<([A-Za-z][\w.]*)([^<>]*)>", src)
    ]
    constants: dict[str, str] = {}
    for path, src in sources.items():
        if path.startswith("frontend/src/"):
            constants.update(
                re.findall(
                    r"""\b(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=\s*["']([^"']+)["']""",
                    src,
                )
            )
    issues: dict[str, list[str]] = {}
    for name in names:
        label_re = re.compile(rf"""aria-label\s*=\s*["']{re.escape(name)}["']""")

        def landmark_named(attrs: str) -> bool:
            if label_re.search(attrs):
                return True
            dynamic = re.search(r"aria-label\s*=\s*\{\s*([A-Za-z_$][\w$]*)\s*\}", attrs)
            return bool(dynamic and constants.get(dynamic.group(1)) == name)

        if any(
            (tag == "nav" or re.search(r"""role\s*=\s*["']navigation["']""", attrs))
            and landmark_named(attrs)
            for tag, attrs in tags
        ):
            continue
        target = next(
            (
                section.path
                for section in plan.sections
                if section.path.endswith(".tsx")
                and section.path not in TEMPLATE_OWNED
                and name in sources.get(section.path, "")
            ),
            None,
        )
        if target is None:
            target = next(
                (
                    section.path
                    for section in plan.sections
                    if name in section.body
                    and section.path.endswith(".tsx")
                    and section.path not in TEMPLATE_OWNED
                ),
                None,
            )
        if target is None:
            target = next(
                (
                    path
                    for path, src in sources.items()
                    if path.startswith("frontend/src/") and name in src
                ),
                None,
            )
        if target is None:
            continue
        issues.setdefault(target, []).append(
            f'{target}: the requirement calls "{name}" a navigation landmark, but no source '
            f'renders a navigation with that accessible name (`<nav aria-label="{name}">` or '
            f'`role="navigation"` with that name). A region wrapper around a differently named '
            f'navigation exposes no navigation of that name; put the name on the `<nav>` itself.'
        )
    return issues


_PLAN_LINK_RE = re.compile(r"<Link\b[^>]*>\s*([^<>{}\n]{2,60}?)\s*</Link>")


def _link_texts(src: str) -> set[str]:
    """Accessible names of simple `<Link>text</Link>` / `<a>text</a>` elements in one source."""
    texts: set[str] = set()
    for match in re.finditer(r"<(?:Link|a)\b", src):
        tag_end = _jsx_tag_end(src, match.end())
        if tag_end >= len(src):
            continue
        close = re.search(r"</(?:Link|a)>", src[tag_end + 1: tag_end + 401])
        if not close:
            continue
        inner = src[tag_end + 1: tag_end + 1 + close.start()]
        if re.search(r"[<>{}]", inner):
            continue
        text = re.sub(r"\s+", " ", inner).strip()
        if 2 <= len(text) <= 80:
            texts.add(text)
    return texts


def _link_targets(src: str) -> dict[str, str]:
    """Lowercased accessible name -> href of each `<Link href="…">Name</Link>` in one source."""
    targets: dict[str, str] = {}
    for match in re.finditer(r"<Link\b", src):
        tag_end = _jsx_tag_end(src, match.end())
        if tag_end >= len(src):
            continue
        attrs = src[match.end(): tag_end]
        href = re.search(r"\bhref\s*=\s*\{?\s*(?:[\"']([^\"']+)[\"']|`([^`]+)`)", attrs)
        if not href:
            continue
        close = re.search(r"</Link>", src[tag_end + 1: tag_end + 401])
        if not close:
            continue
        inner = src[tag_end + 1: tag_end + 1 + close.start()]
        if re.search(r"[<>{}]", inner):
            continue
        name = re.sub(r"\s+", " ", inner).strip()
        if 2 <= len(name) <= 60:
            targets[name.lower()] = href.group(1) or href.group(2)
    return targets


def _declared_link_target_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A plan section that names a link's static target (`<Link to="/cart">Name</Link>`) is
    the contract; a generated link of the same name navigating elsewhere breaks the flow."""
    issues: dict[str, list[str]] = {}
    for section in plan.sections:
        if not (section.path.startswith("frontend/src/") and section.path.endswith(".tsx")):
            continue
        src = sources.get(section.path, "")
        if not src:
            continue
        declared: dict[str, str] = {}
        for match in re.finditer(
            r"<Link\b[^>]*\b(?:to|href)\s*=\s*[\"']([^\"']+)[\"'][^>]*>\s*([^<>{}]{1,60}?)\s*</Link>",
            section.body,
        ):
            target = match.group(1).strip().rstrip("/")
            name = " ".join(match.group(2).split())
            if target and name and "{" not in target:
                declared[name.lower()] = target
        if not declared:
            continue
        generated = _link_targets(src)
        for name, want in declared.items():
            got = generated.get(name)
            if got is None:
                continue
            got = got.rstrip("/")
            # A more specific destination under the declared route (e.g. the checkout
            # landing step `/checkout/personal-information` for `/checkout`) is the same
            # view, not a contradiction.
            if got == want or got.startswith(want + "/"):
                continue
            issues.setdefault(section.path, []).append(
                f'the plan renders `<Link to="{want}">{name}</Link>`, but the page renders '
                f'"{name}" with `href="{got}"`; following it lands on the wrong view. '
                f'Point "{name}" at `{want}`.'
            )
    return issues


def _planned_link_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A `<Link>Name</Link>` the plan writes verbatim must exist as a link with that name.

    A header entry the plan spells as a Link element (a menu parent beside its child entry)
    is a link-role contract: rendering the name as plain text, a heading, or dropping it
    leaves a navigation-scoped link lookup unresolved.
    """
    rendered: set[str] = set()
    for path, src in sources.items():
        if path.startswith("frontend/src/"):
            rendered.update(_link_texts(src))
    issues: dict[str, list[str]] = {}
    for section in plan.sections:
        if not (section.path.startswith("frontend/src/") and section.path.endswith(".tsx")):
            continue
        names = {
            re.sub(r"\s+", " ", match.group(1)).strip()
            for match in _PLAN_LINK_RE.finditer(section.body)
        }
        for name in sorted(names):
            if not name or name in rendered or re.search(r"[{}$]", name):
                continue
            issues.setdefault(section.path, []).append(
                f'{section.path}: the plan renders `<Link>{name}</Link>`, but no source exposes '
                f'a link with that accessible name. Render it as a `<Link>` with exactly that '
                f'text; a heading or plain text with the name does not carry the link role.'
            )
    return issues


_GLUED_IDENTIFIER_FIELD = (
    r"[A-Za-z_$][\w$]*\.[\w$]*(?:_id|id|number|train_number|trainNumber|code|no|ref|slug)"
)


def _code_identifier_names(src: str) -> set[str]:
    """Local bindings that resolve to a record identifier (``const number = train.train_id``).

    A page often formats the row's public code once and renders the local name in the cell;
    the rendered text still glues to a sibling element, so the local name has to take part in
    the glue check alongside direct field access.
    """
    names: set[str] = set()
    for match in re.finditer(
        r"\b(?:const|let)\s+([A-Za-z_$][\w$]*)\s*(?::[^=;]+)?=\s*([^;]{0,240});",
        src,
    ):
        if re.search(
            r"\.[\w$]*(?:_id|id|number|train_number|trainNumber|code|no|ref|slug)\b",
            match.group(2),
        ):
            names.add(match.group(1))
    return names


def _glued_identifier_issues(src: str) -> list[str]:
    """A cell that glues a record identifier to the following copy loses the word boundary.

    ``<div>{train.number}</div><div>Shanghai …</div>`` inside one cell yields the text
    ``K1003Shanghai``: an identifier lookup on the row's cells (a word-boundary match) finds
    nothing. The identifier travels in its own cell or is separated by explicit whitespace.
    """
    alternatives = [_GLUED_IDENTIFIER_FIELD, r"[A-Za-z_$][\w$]*_id"]
    local_names = _code_identifier_names(src)
    if local_names:
        alternatives.append("(?:" + "|".join(re.escape(name) for name in sorted(local_names)) + ")")
    glued_identifier_re = re.compile(
        r"<(?P<tag>[A-Za-z][\w.]*)[^>]*>\s*"
        r"\{(?P<expr>" + "|".join(alternatives) + r")\}\s*"
        r"</(?P=tag)>\s*<(?P<next>[A-Za-z][\w.]*)"
    )
    issues: list[str] = []
    for cell in re.finditer(r"<td\b", src):
        end = src.find("</td>", cell.end())
        if end == -1:
            continue
        body = src[cell.end(): end]
        match = glued_identifier_re.search(body)
        if not match:
            continue
        issues.append(
            f"a table cell renders `{{{match.group('expr')}}}` in its own element immediately "
            f"followed by more text (`<{match.group('next')}>`) in the same cell; the cell's text "
            f"glues the identifier to the next word, so a word-boundary lookup on the row's cells "
            f"finds nothing. Give the identifier its own column/cell or separate it with "
            f"whitespace."
        )
        break
    return issues


_LINK_TEXT_RE = re.compile(r"<Link\b[^>]*>\s*([^<>{}\n][^<>{}]{1,80}?)\s*</Link>")


def _duplicate_nav_link_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A page that repeats a link the persistent Layout already renders breaks strict lookups.

    The Layout owns the header navigation; when a page body also renders a ``<Link>`` with the
    same visible text, a link lookup by accessible name resolves to two elements and every
    strict assertion on it fails.
    """
    issues: dict[str, list[str]] = {}
    layout = sources.get("frontend/src/components.tsx", "")
    if "<nav" not in layout:
        return issues
    nav_labels = {
        match.group(1).strip()
        for match in _LINK_TEXT_RE.finditer(layout)
        if re.search(r"[A-Za-z]", match.group(1))
    }
    if not nav_labels:
        return issues
    for path, src in sources.items():
        if not (path.startswith("frontend/src/pages/") and path.endswith(".tsx")):
            continue
        inner_navs = [
            (match.start(), match.end())
            for match in re.finditer(r"<nav\b[^>]*>.*?</nav>", src, re.S)
        ]
        repeats = sorted(
            {
                match.group(1).strip()
                for match in _LINK_TEXT_RE.finditer(src)
                if match.group(1).strip() in nav_labels
                and not any(start <= match.start() < end for start, end in inner_navs)
            }
        )
        if repeats:
            joined = ", ".join(f'"{name}"' for name in repeats)
            issues.setdefault(path, []).append(
                f"the page renders the link {joined}, which the persistent Layout header "
                f"already exposes; a link lookup by that accessible name resolves to two "
                f"elements. Keep header navigation links in the Layout only and use a button "
                f"for a page-level action."
            )
    return issues


def _image_accessible_name_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """An image the requirement names must expose that exact name, not "<name> image".

    The requirement says a region shows a "Notice image"; a lookup by role img with the
    accessible name "Notice" then misses ``alt="Notice image"``. The alt text is the name.
    """
    plan_text = "\n".join([plan.shared] + [section.body for section in plan.sections])
    names = {
        match.group(1).strip()
        for match in re.finditer(r"\b(?:a|an) ([A-Z][\w]*(?: [A-Z][\w]*){0,3}) image\b", plan_text)
        if re.search(r"[A-Za-z]", match.group(1))
    }
    if not names:
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        for match in re.finditer(r"<img\b[^>]*\balt=\"([^\"]*)\"", src):
            alt = match.group(1).strip()
            for name in names:
                if name.lower() in alt.lower() and alt != name:
                    issues.setdefault(path, []).append(
                        f'renders an image with alt "{alt}"; the requirement names the image '
                        f'"{name}", so an image lookup by that accessible name misses it. Use '
                        f'alt="{name}" exactly.'
                    )
                    break
    return issues


_SUMMARY_AMOUNT_RE = re.compile(r"\b(?:Total|Subtotal|Amount due|Grand total)\s*:\s*[￥¥$]?\{?")


def _component_span(src: str, start: int, stops: list[int]) -> str:
    end = min([stop for stop in stops if stop > start] or [len(src)])
    return src[start:end]


def _reused_summary_copy_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A summary component that prints the exact total line must not render twice on a page.

    When both regions render the same helper, ``Total: ￥1870.00`` appears twice and an
    exact-text lookup cannot resolve; the second region repeats the individual values instead.
    """
    issues: dict[str, list[str]] = {}
    definition = re.compile(
        r"(?:\bfunction\s+([A-Z][\w$]*)\s*\(|\b(?:const|let)\s+([A-Z][\w$]*)\s*=\s*(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>)"
    )
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        matches = list(definition.finditer(src))
        starts = [match.end() for match in matches]
        for index, match in enumerate(matches):
            name = match.group(1) or match.group(2)
            body = _component_span(src, match.end(), starts)
            if not _SUMMARY_AMOUNT_RE.search(body):
                continue
            uses = len(re.findall(rf"<{re.escape(name)}\b", src))
            if uses >= 2:
                issues.setdefault(path, []).append(
                    f"renders `<{name} />` {uses} times on one page and that component prints "
                    f"the exact total line, so an exact-text lookup on the total resolves to "
                    f"several elements. Render the total sentence once and repeat the "
                    f"individual values in the other region."
                )
                break
    return issues


def _route_pattern_re(pattern: str) -> re.Pattern[str]:
    rebuilt = "/".join(
        "[^/]+" if part.startswith(":") else re.escape(part) for part in pattern.split("/")
    )
    return re.compile("^" + rebuilt + "/?$")


_TEMPLATE_FRONTEND_FILES = frozenset(
    {
        "frontend/src/http.ts",
        "frontend/src/main.tsx",
        "frontend/src/router.tsx",
        "frontend/src/style.css",
    }
)
_NON_CODE_IMPORT_SUFFIXES = (
    ".css",
    ".scss",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".json",
)


def _unresolved_frontend_import_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A relative import of a file neither the plan nor the template provides breaks the build."""
    issues: dict[str, list[str]] = {}
    known = set(sources) | _TEMPLATE_FRONTEND_FILES
    candidates = ("", ".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.tsx", "/index.js", "/index.jsx")
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        imports = {
            match.group(1)
            for pattern in (
                r"""(?:from\s+|import\s*\(\s*|import\s+)["'](\.[^"']+)["']""",
            )
            for match in re.finditer(pattern, src)
        }
        for spec in sorted(imports):
            if spec.split("?")[0].endswith(_NON_CODE_IMPORT_SUFFIXES):
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
            if any(target + suffix in known for suffix in candidates):
                continue
            # TS ESM style: `from "../api.js"` resolves to `api.ts` under node16 resolution.
            if target.endswith(".js") and target[:-3] + ".ts" in known:
                continue
            if target.endswith(".jsx") and target[:-4] + ".tsx" in known:
                continue
            issues.setdefault(path, []).append(
                f'{path}: imports "{spec}" but no planned or template file resolves to '
                f"{target}*. The generated bundle fails to build (vite cannot resolve the "
                f'module), so every page importing this file never mounts. Define the module '
                f"under `frontend/src/` as a planned section, or move the code it needs into "
                f"this file."
            )
    return issues


def _unrouted_navigation_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A ``navigate(...)`` to a path ``App.tsx`` never routes lands on the not-found branch.

    The router matches ``useLocation().path`` against the ``matchRoute`` patterns in ``App.tsx``;
    any other path renders not-found, so the page the action meant to open never mounts and its
    regions never render.
    """
    app = sources.get("frontend/src/App.tsx", "")
    routes = {
        match.group(1) for match in re.finditer(r"""matchRoute\(\s*["'](/[^"']*)["']""", app)
    }
    exact = {
        match.group(1)
        for match in re.finditer(
            r"""(?:\bpath|\bpathname)\s*(?:===|==)\s*["'](/[^"']*)["']""", app
        )
    }
    exact |= {
        match.group(1)
        for match in re.finditer(
            r"""["'](/[^"']*)["']\s*(?:===|==)\s*(?:\w+\.)?(?:path|pathname)\b""", app
        )
    }
    prefixes = {
        match.group(1)
        for match in re.finditer(
            r"""(?:\bpath|\bpathname)\.startsWith\(\s*["'](/[^"']*)["']""", app
        )
    }
    if not (routes or exact or prefixes):
        return {}
    matchers = [_route_pattern_re(route) for route in routes | exact if route]
    matchers.extend(re.compile("^" + re.escape(prefix)) for prefix in prefixes if prefix)
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".tsx", ".ts"))):
            continue
        if path == "frontend/src/App.tsx":
            continue
        targets = {
            match.group(1)
            for match in re.finditer(r"""navigate\(\s*[`"']([^`"']+)[`"']""", src)
        }
        for pattern in (
            r"""<Link\b[^>]*\b(?:to|href)\s*=\s*["']([^"']+)["']""",
            r"""<Link\b[^>]*\b(?:to|href)\s*=\s*\{\s*`([^`]+)`\s*\}""",
            r"""<a\b[^>]*\bhref\s*=\s*["']([^"']+)["']""",
            r"""<a\b[^>]*\bhref\s*=\s*\{\s*`([^`]+)`\s*\}""",
        ):
            targets.update(match.group(1) for match in re.finditer(pattern, src))
        constants = dict(
            re.findall(r"\bconst\s+([A-Za-z_$][\w$]*)\s*=\s*\"([^\"\n]+)\"", src)
        )
        for pattern in (
            r"""<Link\b[^>]*\b(?:to|href)\s*=\s*\{\s*([A-Za-z_$][\w$]*)\s*\}""",
            r"""<a\b[^>]*\bhref\s*=\s*\{\s*([A-Za-z_$][\w$]*)\s*\}""",
        ):
            for match in re.finditer(pattern, src):
                value = constants.get(match.group(1))
                if value:
                    targets.add(value)
        for target in sorted(targets):
            route = target.split("?", 1)[0].split("#", 1)[0]
            route = re.sub(r"\$\{.*$", "", route)
            if not route.startswith("/") or route.startswith(("//", "/api/", "/assets/", "/reference/")):
                continue
            if re.search(r"\{[A-Za-z_$]", route):
                continue
            if any(matcher.match(route) for matcher in matchers):
                continue
            if route.endswith("/") and any(matcher.match(route + "segment") for matcher in matchers):
                continue
            rendered = ", ".join(
                f"`{name}`"
                for name in sorted(routes | exact | {prefix + "…" for prefix in prefixes})
            )
            issues.setdefault(path, []).append(
                f'links/navigates to "{target}", but App.tsx routes only {rendered}; the path '
                f'falls through to not-found, so the page this action opens never renders its '
                f"regions. Point it at the route the plan declares (pass ids as that route's own "
                f"segment)."
            )
    return issues


_PRICE_SURFACE_RE = re.compile(
    r"(?:shows?|renders?|displays?)\s+(?:the\s+)?"
    r"(?P<label>[A-Za-z][\w-]*(?:[- ][A-Za-z][\w-]*)*?)\s+price\s+as\s+"
    r"(?P<currency>CNY|RMB|USD|EUR|GBP|JPY|HKD|SGD|AUD|CAD|CHF)\s*"
    r"(?P<amount>\d[\d,]*(?:\.\d+)?)",
)


def _currency_surface_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A price the requirement writes with a currency code must render that code somewhere.

    When the plan says a row shows ``CNY 576`` (and the booking form the same fare as
    ``￥576.0``), a page that formats every price through one ``￥`` helper never renders the
    coded amount, so the row lookup for ``CNY 576`` finds nothing.
    """
    plan_text = "\n".join([plan.shared] + [section.body for section in plan.sections])
    required = {
        match.group("currency").upper()
        for match in _PRICE_SURFACE_RE.finditer(plan_text)
    }
    if not required:
        return {}
    sources_text = "\n".join(sources.values())
    missing = sorted(
        currency for currency in required
        if not re.search(rf"""["'`][^"'`]*\b{currency}\b""", sources_text)
    )
    if not missing:
        return {}
    codes = ", ".join(f'"{currency}"' for currency in missing)
    issues: dict[str, list[str]] = {}
    for section in plan.sections:
        path = section.path
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        if path not in sources or not _PRICE_SURFACE_RE.search(section.body):
            continue
        issues.setdefault(path, []).append(
            f"{path}: the plan states a price in {codes} on this surface, but no price formatting "
            f"in the app renders that currency token; the requirement's coded amount (for example "
            f"`CNY 576`) never appears, so its row lookup misses. Render this surface's price with "
            f"the requirement's currency code and keep the booking form's own format where the "
            f"requirement states it."
        )
    return issues


_DB_FROM_REQUEST_RE = re.compile(
    r"res\.locals\s*\??\.\s*db\b|(?<![\w$.])locals\s*\??\.\s*db\b|"
    r"\(\s*req\s+as\s+[^)]*\)\s*\.\s*db\b|(?<![\w$.])req\.db\b"
)
_DB_ASSIGN_RE = re.compile(
    r"(?:res\.locals|(?<![\w$.])locals\s*\??|(?<![\w$.])req|"
    r"\(\s*req\s+as\s+[^)]*\))\s*(?:\.\s*db|\[\s*[\"']db[\"']\s*\])\s*=(?!=)"
)


def _unattached_middleware_db_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A guard middleware that reads the database off ``res.locals.db``/``req.db``.

    The template's ``registerRoutes(app, db)`` never attaches the connection to the request
    or the response, so such a guard sees no database, resolves no session user and answers
    401 "Please log in to continue." on every guarded route even after a successful login.
    """
    backend = {
        path: src for path, src in sources.items() if path.startswith("backend/src/")
    }
    if any(_DB_ASSIGN_RE.search(src) for src in backend.values()):
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in backend.items():
        match = _DB_FROM_REQUEST_RE.search(src)
        if not match:
            continue
        issues.setdefault(path, []).append(
            f"reads the database from `{match.group(0)}`, but the template's "
            f"`registerRoutes(app, db)` never attaches it to the request or `res.locals`, so "
            f"the guard always resolves no user and every guarded route answers 401 "
            f'"Please log in to continue." after a successful login. Close over the `db` the '
            f"registrar receives (a `requireAuth(db)` factory, or `getCurrentUser(req, db)` in "
            f"each handler), or attach `res.locals.db = db` in a middleware mounted by "
            f"`registerRoutes`."
        )
    return issues


_BACKEND_AUTHORIZATION_RE = re.compile(
    r"tokenFromAuthorization\s*\(|"
    r"headers\s*(?:\.\s*authorization|\[\s*[\"']authorization[\"']\s*\])",
    re.I,
)
_BACKEND_COOKIE_RE = re.compile(
    r"res\.cookie\s*\(|setHeader\s*\(\s*[\"']Set-Cookie", re.I
)
_FRONTEND_AUTHORIZATION_RE = re.compile(
    r"[\"']?[Aa]uthorization[\"']?\s*:", re.I
)
_FRONTEND_LOGIN_RE = re.compile(r"\b(?:signIn|login)\s*\(")


_LOOKUP_COLUMN_RE = re.compile(r'lower\("(\w+)"\)\s*=\s*lower\(\?\)', re.I)
_INSERT_STATEMENT_RE = re.compile(
    r'INSERT\s+INTO\s+"(\w+)"\s*\(([^)]*)\)\s*VALUES\s*\(([^)]*)\)', re.I
)
_DISPLAY_LABEL_SEED_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 .&'_-]*\s*\([^)]+\)$")


def _split_top_level(text: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    quote = ""
    escaped = False
    start = 0
    for index, char in enumerate(text):
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
            continue
        if char in "\"'`":
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(text[start:index])
            start = index + 1
    parts.append(text[start:])
    return parts


def _seed_arg_label(expr: str, seed: str) -> str | None:
    """Resolve a run() argument to the string a seed row stores (identifier chain/const)."""
    current = expr.strip()
    for _ in range(6):
        literal = re.search(r'^(["\'])(.*)\1$', current, re.S)
        if literal:
            return literal.group(2)
        property_match = re.match(r"^[A-Za-z_$][\w$]*\.(\w+)$", current)
        if property_match:
            prop = re.escape(property_match.group(1))
            selected = None
            for found in re.finditer(rf"\b{prop}\s*:\s*([^,\n;}}]+)", seed):
                candidate = found.group(1).strip()
                if candidate in {
                    "string", "number", "boolean", "any", "unknown", "null",
                    "undefined", "void", "object",
                }:
                    continue
                selected = candidate
                break
            if selected is None:
                return None
            current = selected
            continue
        constant = re.match(r"^([A-Za-z_$][\w$]*)$", current)
        if constant:
            found = re.search(
                rf"\b(?:const|let|var)\s+{re.escape(constant.group(1))}\s*=\s*([\"'])([^\"']*)\1",
                seed,
            )
            return found.group(2) if found else None
        return None
    return None


_INPUT_TAG_RE = re.compile(r"<input\b.*?/>", re.S | re.I)
_CHECKED_EQ_RE = re.compile(
    r"checked\s*=\s*\{\s*([A-Za-z_$][\w$.]*)\s*===\s*[\"'][^\"']*[\"']\s*\}"
)


_INVENTORY_DECREMENT_RE = re.compile(
    r"UPDATE\s+\"(?P<table>\w+)\"[^;]{0,200}?SET\s+(?P<set>[^;]{0,200})", re.I
)


def _all_option_filter_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """An "All" checkbox left checked while a specific filter box is ticked.

    The filter only narrows when ``!state.All``, but the group's handler flips just the
    clicked key: checking ``G/C/D`` leaves ``All`` true, so every row stays visible.
    """
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/pages/") and path.endswith(".tsx")):
            continue
        for match in re.finditer(
            r"""const\s*\[\s*([A-Za-z_$][\w$]*)\s*,\s*(set[A-Z][\w$]*)\s*\]\s*=\s*useState"""
            r"""[^;]{0,200}?\(\s*\{\s*["']?All["']?\s*:\s*true""",
            src,
            re.I,
        ):
            state, setter = match.group(1), match.group(2)
            if not re.search(rf"!\s*{re.escape(state)}\.All\b", src):
                continue
            if not re.search(rf"checked\s*=\s*\{{\s*{re.escape(state)}\s*\[", src):
                continue
            windows: list[str] = []
            for call in re.finditer(rf"\b{re.escape(setter)}\s*\(", src):
                close = _matching_paren(src, call.end() - 1)
                window = src[call.end() : close] if close > 0 else src[call.end() : call.end() + 400]
                windows.append(window)
            if not windows or any(re.search(r"All\s*:", window) for window in windows):
                continue
            issues.setdefault(path, []).append(
                f"the checkbox group behind `{state}` starts with `All: true` and the toggle "
                f"only flips the clicked key, while the filter applies only when "
                f"`!{state}.All`; ticking a specific option such as `G/C/D` leaves `All` true, so "
                f"every row stays visible. Make the options exclusive: checking a specific "
                f"option sets `All` false and clears the others, and checking `All` clears the "
                f"subset — or derive the filter from the subset flags and ignore `All`. Keep "
                f"the controls as checkboxes (`type=\"checkbox\"`); the plan declares the "
                f"checkbox role, so exclusivity belongs in the toggle handler, never in "
                f"switching the input to a radio."
            )
            break
    return issues


def _shared_allocation_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A per-account seat allocation decremented from one shared catalog row.

    The plan grants each scenario account its own seat in a class ("One independent business
    seat per scenario account"). Scenarios run sequentially against one database, so an order
    route that decrements the single shared fare row's ``seats_left``/``inventory`` exhausts
    the class for every later account: the first booking takes the last seat and every
    subsequent confirmation answers "no tickets available". Count availability per account
    (the account's own orders) or seed one allocation row per account.
    """
    plan_text = "\n".join([plan.shared] + [section.body for section in plan.sections])
    if not (
        re.search(r"per\s+scenario\s+account", plan_text, re.I)
        and re.search(r"\bindependent\b", plan_text, re.I)
    ):
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not path.startswith("backend/src/"):
            continue
        for match in _INVENTORY_DECREMENT_RE.finditer(src):
            if not re.search(
                r"seats?_left|inventory|remaining|stock|available", match.group("set"), re.I
            ):
                continue
            issues.setdefault(path, []).append(
                f'decrements the shared `{match.group("table")}` row on every order '
                f"(`{match.group('set').strip()[:90]}…`), but the plan gives each scenario "
                f"account one independent seat in the class. Scenarios run sequentially "
                f"against one database: the first account's order takes the last unit and "
                f"every later confirmation answers that the class is unavailable. Count "
                f"availability per account (that account's own orders) or seed one allocation "
                f"row per account instead of mutating the single catalog row."
            )
            break
    return issues


def _exclusive_checkbox_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Options that clear each other rendered as checkboxes instead of radios.

    A gender/seat/title choice keeps one value: each input's ``checked`` is
    ``form.field === "Option"``. When the plan itself declares those options as checkboxes
    (a multi-select filter such as ``Train type``), checkboxes are the declared role and stay
    clean; otherwise the single-choice group is a radio group.
    """
    plan_text = "\n".join([plan.shared] + [section.body for section in plan.sections])
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        counts: dict[str, int] = {}
        labels: dict[str, set[str]] = {}
        for tag_match in _INPUT_TAG_RE.finditer(src):
            tag = tag_match.group(0)
            if not re.search(r"type\s*=\s*[\"']checkbox[\"']", tag, re.I):
                continue
            label = re.search(r"aria-label\s*=\s*[\"']([^\"']+)[\"']", tag)
            label_text = label.group(1) if label else ""
            control_id = re.search(r"\bid\s*=\s*[\"']([^\"']+)[\"']", tag)
            if not label_text and control_id:
                associated = re.search(
                    rf"<label[^>]*htmlFor\s*=\s*[\"']{re.escape(control_id.group(1))}"
                    rf"[\"'][^>]*>(.*?)</label>",
                    src,
                    re.S,
                )
                if associated:
                    cleaned = _INPUT_TAG_RE.sub(" ", associated.group(1))
                    label_text = re.sub(r"<[^>]+>", "", cleaned).strip()
            if not label_text:
                opened = src.rfind("<label", 0, tag_match.start())
                closed = src.find("</label>", tag_match.end())
                if opened >= 0 and closed >= 0 and src.find(">", opened) < tag_match.start():
                    block = _INPUT_TAG_RE.sub(" ", src[opened:closed])
                    label_text = re.sub(r"<[^>]+>", " ", block)
                    label_text = " ".join(label_text.split())
            for match in _CHECKED_EQ_RE.finditer(tag):
                field = match.group(1)
                counts[field] = counts.get(field, 0) + 1
                if label_text:
                    labels.setdefault(field, set()).add(label_text)
        exclusive = [field for field, count in counts.items() if count >= 2]
        for field in exclusive:
            if not re.search(r"gender|sex|salutation|honorific", field, re.I) and any(
                f'checkbox "{name}"' in plan_text for name in labels.get(field, set())
            ):
                continue
            issues.setdefault(path, []).append(
                f"renders the mutually exclusive `{field}` options as `type=\"checkbox\"` "
                f"inputs (each one's `checked` is `{field} === …`, so selecting one clears the "
                f"others). A single-choice group is a radio group: render "
                f'`<input type="radio" name="{field.split(".")[-1]}" …>` for every option, or a '
                f"lookup by the radio role finds no control."
            )
            break
    return issues


def _declared_checkbox_rendered_as_radio_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A control the plan declares as a checkbox rendered as a radio loses its role.

    The requirement ticks `G/C/D` as a checkbox; a `<input type="radio">` exposes the radio
    role, so `getByRole('checkbox', { name })` finds nothing.
    """
    plan_text = "\n".join([plan.shared] + [section.body for section in plan.sections])
    declared = {
        name.strip()
        for name in re.findall(r'checkbox\s+"([^"]{1,40})"', plan_text)
    }
    declared |= {
        name.strip()
        for name in re.findall(r'"([^"]{1,40})"\s*\(\s*role\s*=\s*checkbox\s*\)', plan_text)
    }
    declared |= {
        name.strip() for name in re.findall(r'checkbox\s+"([^"]{1,40})"', plan_text)
    }
    # A plan that also declares the same name as a radio is internally inconsistent: the
    # requirement prose that names the role wins, and the page's radio is already right.
    declared_as_radio = {
        name.strip()
        for name in re.findall(r'"([^"]{1,40})"\s*\(\s*role\s*=\s*radio\s*\)', plan_text)
    }
    declared_as_radio |= {
        name.strip() for name in re.findall(r'radio\s+"([^"]{1,40})"', plan_text)
    }
    declared -= declared_as_radio
    if not declared:
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith(".tsx")):
            continue
        for tag_match in _INPUT_TAG_RE.finditer(src):
            tag = tag_match.group(0)
            if not re.search(r"type\s*=\s*[\"']radio[\"']", tag, re.I):
                continue
            label_text = ""
            label = re.search(r"aria-label\s*=\s*[\"']([^\"']+)[\"']", tag)
            if label:
                label_text = label.group(1)
            control_id = re.search(r"\bid\s*=\s*[\"']([^\"']+)[\"']", tag)
            if not label_text and control_id:
                associated = re.search(
                    rf"<label[^>]*htmlFor\s*=\s*[\"']{re.escape(control_id.group(1))}"
                    rf"[\"'][^>]*>(.*?)</label>",
                    src,
                    re.S,
                )
                if associated:
                    cleaned = _INPUT_TAG_RE.sub(" ", associated.group(1))
                    label_text = re.sub(r"<[^>]+>", "", cleaned).strip()
            if not label_text:
                opened = src.rfind("<label", 0, tag_match.start())
                closed = src.find("</label>", tag_match.end())
                if opened >= 0 and closed >= 0 and src.find(">", opened) < tag_match.start():
                    block = _INPUT_TAG_RE.sub(" ", src[opened:closed])
                    label_text = " ".join(re.sub(r"<[^>]+>", " ", block).split())
            label_text = " ".join(label_text.split())
            if label_text not in declared:
                continue
            issues.setdefault(path, []).append(
                f'renders "{label_text}" as `<input type="radio">`, but the plan declares '
                f'`checkbox "{label_text}"`; a checkbox-role lookup finds no control. Render '
                f"every option of this group as a checkbox and keep the mutual exclusion in "
                f"the toggle handler instead of changing the input type."
            )
            break
    return issues


def _display_label_in_lookup_column_issues(
    sources: dict[str, str],
) -> dict[str, list[str]]:
    """A lookup column seeded with a catalog display label the route compares to a token.

    ``backend/src/seed.ts`` stores ``from_city = "Shanghai (上海)"`` while
    ``GET /api/trains`` canonicalizes the request to ``Shanghai`` and keeps rows with
    ``lower("from_city") = lower(?)``. No seeded row matches, so every search answers with an
    empty list even though the timetable is seeded. Store the canonical token in the lookup
    column (and render the display label at the response/client layer).
    """
    equality_columns: dict[str, set[str]] = {}
    for path, src in sources.items():
        if not path.startswith("backend/src/"):
            continue
        columns = set(_LOOKUP_COLUMN_RE.findall(src))
        if columns:
            equality_columns[path] = columns
    if not equality_columns:
        return {}
    issues: dict[str, list[str]] = {}
    for seed_path, seed in sources.items():
        if not seed_path.startswith("backend/src/") or seed_path in equality_columns:
            continue
        for insert in _INSERT_STATEMENT_RE.finditer(seed):
            columns = [
                item.strip().strip('"') for item in insert.group(2).split(",")
            ]
            previous = seed[: insert.start()]
            prepared = None
            for assignment in re.finditer(
                r"(\w+)\s*=\s*db\.prepare\s*\(\s*[\"'`]?\s*$", previous[-200:]
            ):
                prepared = assignment.group(1)
            run_pattern = (
                rf"\b{re.escape(prepared)}\.run\s*\(" if prepared else r"\.run\s*\("
            )
            run = re.search(run_pattern, seed[insert.end():])
            if not run:
                continue
            open_paren = insert.end() + run.end() - 1
            close_paren = _matching_paren(seed, open_paren)
            if close_paren < 0:
                continue
            args = _split_top_level(seed[open_paren + 1:close_paren])
            if len(args) < len(columns):
                continue
            for column, arg in zip(columns, args):
                label = _seed_arg_label(arg, seed)
                if not label or not _DISPLAY_LABEL_SEED_RE.match(label):
                    continue
                for route_path, route_columns in equality_columns.items():
                    if column not in route_columns:
                        continue
                    base = re.split(r"\s*\(", label, maxsplit=1)[0].strip()
                    if not re.search(rf'["\']{re.escape(base)}["\']', sources[route_path]):
                        continue
                    issues.setdefault(seed_path, []).append(
                        f'stores `{label}` in `{column}`, but the request handler in '
                        f"`{route_path}` canonicalizes the input to `{base}` and keeps rows "
                        f'with `lower("{column}") = lower(?)`; the seeded row never matches, '
                        f"so the list stays empty. Store the canonical token (`{base}`) in the "
                        f"lookup column and render the display label at the response/client "
                        f"layer."
                    )
                    break
                if seed_path in issues:
                    break
    return issues


def _unattached_auth_token_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A session token the client stores but never sends in the ``Authorization`` header.

    The backend authenticates every protected route from
    ``tokenFromAuthorization(req.headers.authorization)``. If the login response carries a
    token that the client keeps in memory/localStorage but its request helper attaches no
    header (and the backend sets no cookie), every later call answers 401 "Please log in to
    continue." — the UI shows a signed-in state briefly, then the first guarded request fails.
    """
    backend = {
        path: src for path, src in sources.items() if path.startswith("backend/src/")
    }
    auth_paths = [
        path for path, src in backend.items() if _BACKEND_AUTHORIZATION_RE.search(src)
    ]
    if not auth_paths:
        return {}
    if any(_BACKEND_COOKIE_RE.search(src) for src in backend.values()):
        return {}
    frontend = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/")
    }
    if any(_FRONTEND_AUTHORIZATION_RE.search(src) for src in frontend.values()):
        return {}
    if not any(_FRONTEND_LOGIN_RE.search(src) for src in frontend.values()):
        return {}
    helper = next(
        (
            path
            for path, src in frontend.items()
            if re.search(r"export\s+(?:async\s+)?function\s+request\b", src)
            or re.search(r"\bfunction\s+request\b", src)
        ),
        None,
    )
    if helper is None:
        helper = next(
            (
                path
                for path, src in frontend.items()
                if re.search(r"\bfetch\s*\(", src) and "api/" in src
            ),
            None,
        )
    path = helper or auth_paths[0]
    consumer = auth_paths[0]
    if path == consumer:
        path = "frontend/src/http.ts"
    return {
        path: [
            f"the backend resolves every session from the `Authorization` header "
            f"(`{consumer}` calls `tokenFromAuthorization(req.headers.authorization)`), but the "
            f"client's shared request helper sends no `Authorization` header and login sets no "
            f"cookie; the token returned by the login response is kept on the client and never "
            f"travels with later requests, so the first guarded call answers 401 \"Please log in "
            f"to continue.\" after an apparently successful sign-in. Attach "
            f"`Authorization: \"Bearer \" + storedToken` in the shared request helper (read the "
            f"stored token at call time), or set and read an httpOnly cookie on login."
        ]
    }


_API_TYPE_RE = re.compile(
    r"export\s+type\s+(\w+)\s*=\s*\{(?P<body>[^}]*)\}", re.S
)
_SERIALIZER_FN_RE = re.compile(
    r"(?:export\s+)?function\s+("
    r"\w*[Ss]erialize\w*|to[A-Z]\w*|(?:map|shape|present)\w*"
    r")\s*\([^)]*\)[^{]*\{"
)
_OBJECT_KEY_LINE_RE = re.compile(r"^\s*([A-Za-z_$][\w$]*)\s*:", re.M)
_ROW_ACCESS_RE = re.compile(r"\b([a-z][A-Za-z0-9_$]*)\.([A-Za-z_$][\w$]*)\b")


def _normalizer_dropped_field_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """The shared API normalizer drops a field its serializer sends and a page renders.

    ``backend/src/routes-search.ts`` serializes each train with ``fares: …``, the page maps
    ``train.fares`` into its rows, but the shared ``api.ts`` DTO/``normalizeTrain`` rebuilds
    the row with only the travel columns. The page then receives rows whose ``fares`` is
    undefined and the per-class fare lines never render. Keep every field a page reads in the
    DTO and the normalizer, or return the raw row so the page's own mapper sees it.
    """
    backend_fields: set[str] = set()
    for path, src in sources.items():
        if not path.startswith("backend/src/"):
            continue
        for match in _SERIALIZER_FN_RE.finditer(src):
            body_start = src.find("{", match.end() - 1)
            if body_start < 0:
                continue
            body_end = _match_brace(src, body_start)
            if body_end is None:
                continue
            backend_fields.update(_OBJECT_KEY_LINE_RE.findall(src[body_start:body_end]))
    if not backend_fields:
        return {}
    types: dict[str, tuple[str, set[str]]] = {}
    for path, src in sources.items():
        if not path.startswith("frontend/src/"):
            continue
        for match in _API_TYPE_RE.finditer(src):
            keys = set(
                re.findall(
                    r"(?:^|[;,{])\s*([A-Za-z_$][\w$]*)\s*[?]?\s*:",
                    match.group("body"),
                    re.M,
                )
            )
            types.setdefault(match.group(1).lower(), (path, keys))
    if not types:
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        for match in _ROW_ACCESS_RE.finditer(src):
            field = match.group(2)
            declared = types.get(match.group(1).lower())
            if not declared or field in declared[1] or field not in backend_fields:
                continue
            # Only a field the page treats as a collection (the row's nested fare/class
            # list); a scalar access may belong to a page-local record type.
            if not re.match(
                r"\s*\.\s*(?:map|filter|forEach|some|every|reduce|slice|length)\b",
                src[match.end():match.end() + 24],
            ) and not re.search(
                rf"Array\.isArray\(\s*{re.escape(match.group(0))}\s*\)",
                src,
            ):
                continue
            api_path, keys = declared
            if api_path == path:
                continue
            issues.setdefault(api_path, []).append(
                f"the page reads `{match.group(0)}`, but the shared normalizer's "
                f"`{match.group(1)}` DTO in this file rebuilds the row without `{field}` even "
                f"though the backend serializer sends it; the property is undefined at render "
                f"time and the page's per-row content for it never appears. Keep every field "
                f"the page renders in the DTO and the normalizer, or return the raw row so the "
                f"page's own mapper sees it."
            )
            break
    return issues


def _esm_require_issues(src: str) -> list[str]:
    """``require(...)`` inside the backend's ES modules throws at request time.

    The backend package declares ``"type": "module"``; a CommonJS ``require`` is not defined
    there, so the line raises ReferenceError and the handler answers Internal server error
    while typecheck stays green (``@types/node`` still types ``require``).
    """
    if "createRequire" in src:
        return []
    match = re.search(r"(?<![\w$.])require\s*\(", src)
    if not match:
        return []
    line = src.count("\n", 0, match.start()) + 1
    return [
        f"line {line} calls `require(...)` inside the backend's ES module (`\"type\": "
        f"\"module\"`), where `require` is not defined: every request that reaches it throws "
        f"ReferenceError and answers Internal server error. Import the helper statically at the "
        f"top (`import {{ name }} from \"./module.js\";`)."
    ]


_EARLY_RETURN_ERROR_RE = re.compile(
    r"\b(set\w*(?:Error|Alert|Message|Notice|Status|Feedback)\w*)\s*\(\s*"
    r"([\"'])(?P<msg>[^\"']{4,200})\2\s*\)\s*;\s*return\s*;"
)


def _early_return_error_issues(src: str) -> list[str]:
    """A submit handler that returns after the first field error hides every later message.

    Three early returns through one ``setError`` slot report only the first failing field;
    a scenario that leaves the places empty and enters an out-of-window date still expects the
    date message, so each field's failure is collected and rendered in its own alert.
    """
    messages: dict[str, set[str]] = {}
    for match in _EARLY_RETURN_ERROR_RE.finditer(src):
        messages.setdefault(match.group(1), set()).add(match.group("msg"))
    issues: list[str] = []
    for setter, found in sorted(messages.items()):
        if len(found) < 3:
            continue
        issues.append(
            f"the submit handler funnels {len(found)} different field failures through one "
            f"`{setter}` slot and returns after the first; a scenario that leaves other fields "
            f"empty or invalid still expects each declared message. Collect every failing "
            f"field's message and render each in its own alert instead of returning early."
        )
        break
    return issues


def _definition_of_setter(name: str, sources: dict[str, str]) -> bool:
    escaped = re.escape(name)
    value_patterns = (
        rf"\bfunction\s+{escaped}\b",
        rf"\b(?:const|let|var)\s+{escaped}\b",
        rf"\b(?:const|let|var)\s*[\{{\[]\s*[^}}\]]*?\b{escaped}\b",
        rf"\b{escaped}\s*:\s*(?!(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*(?:void|undefined)\b)"
        rf"(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>",
        rf"\b{escaped}\s*:\s*[A-Za-z_$][\w$]*\s*[,}}]",
        rf"\b{escaped}\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>",
    )
    return any(
        re.search(pattern, src)
        for src in sources.values()
        for pattern in value_patterns
    )


def _optional_setter_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Publishing through ``booking.setFlash?.(...)`` where no store defines ``setFlash``.

    The optional call compiles and silently does nothing, so the message the destination page
    reads never exists. The setter is added to the shared store, or the message travels in the
    URL / a storage key the destination actually reads.
    """
    calls = re.compile(r"\.\s*(set[A-Z][\w$]*)\s*\?\.\s*\(")
    issues: dict[str, list[str]] = {}
    names: dict[str, set[str]] = {}
    for path, src in sources.items():
        if not path.startswith("frontend/src/"):
            continue
        for match in calls.finditer(src):
            names.setdefault(match.group(1), set()).add(path)
    for name, paths in sorted(names.items()):
        if _definition_of_setter(name, sources):
            continue
        for path in sorted(paths):
            issues.setdefault(path, []).append(
                f"publishes through `{name}` with an optional call, but no store, provider or "
                f"context in the app defines `{name}`: the call compiles and silently does "
                f"nothing, so the message it carries never reaches the destination page. Add the "
                f"setter to the shared store the destination reads, or pass the message in the "
                f"URL / a storage key the destination page actually reads."
            )
    return issues


_LABEL_COLUMN_KEY_RE = re.compile(
    r"class|type|status|category|kind|role|tier|level|state", re.I
)
_NORMALIZER_START_RE = re.compile(
    r"(?:function\s+(\w*(?:normaliz|canonical|resolv)\w*)\s*\([^)]*\)[^{]*\{"
    r"|(?:const|let)\s+(\w*(?:normaliz|canonical|resolv)\w*)\s*=\s*\([^)]*\)[^=]*=>\s*\{)",
    re.I,
)


def _label_token_lookup_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A column seeded with display labels never matches a route that canonicalizes to a token.

    The seed stores ``class_name: "Business-class seat"`` while the route turns the request
    value into ``business`` and compares it to that column; ``"business" != "Business-class
    seat"``, so the lookup finds nothing and every request fails the not-found/not-available
    branch. Store the token the routes canonicalize to, and render the label in the client.
    """
    seed_path = "backend/src/seed.ts"
    seed = sources.get(seed_path)
    if not seed:
        return {}
    constants = dict(
        re.findall(r"\bconst\s+([A-Za-z_$][\w$]*)\s*=\s*\"([^\"\n]+)\"", seed)
    )
    columns: dict[str, set[str]] = {}
    for match in re.finditer(
        r"(?<![\w$])([A-Za-z_$][\w$]*)\s*:\s*(?:\"([^\"\n]+)\"|([A-Za-z_$][\w$]*))",
        seed,
    ):
        column = match.group(1)
        literal = match.group(2) or constants.get(match.group(3) or "", "")
        if not literal or not _LABEL_COLUMN_KEY_RE.search(column):
            continue
        if not re.search(r"[A-Z ]", literal):
            continue
        columns.setdefault(column, set()).add(literal)
    if not columns:
        return {}
    for path, src in sources.items():
        if not path.startswith("backend/src/") or path.endswith((".sql",)) or path == seed_path:
            continue
        if not path.endswith(".ts"):
            continue
        tokens: set[str] = set()
        for start in _NORMALIZER_START_RE.finditer(src):
            body = src[start.end():start.end() + 900]
            tokens.update(
                re.findall(r"return\s+[\"']([a-z][a-z0-9_-]{2,})[\"']", body)
            )
        if not tokens:
            continue
        for column, literals in columns.items():
            if not re.search(rf"[\"'`]?{re.escape(column)}\b", src):
                continue
            for literal in literals:
                lowered = literal.lower()
                for token in tokens:
                    if lowered == token or not lowered.startswith(token):
                        continue
                    return {
                        seed_path: [
                            f'stores the display label `{literal}` in `{column}`, while '
                            f"{path} canonicalizes the request value to `{token}` and compares "
                            f"that token to the column; the stored label never equals the token, "
                            f"so the lookup misses every seeded row. Store `{token}` in `{column}` "
                            f"and render the display label in the client."
                        ]
                    }
    return {}


def _preseeded_ui_value_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A value the plan says comes from the UI must not also be seeded under that name.

    A scenario adds ``Passenger Example`` through the passenger form; when the seed also
    inserts a passenger under that exact name, the added row sits beside it and every checkbox
    or row lookup by that name resolves two elements.
    """
    plan_text = "\n".join([plan.shared] + [section.body for section in plan.sections])
    names = {
        (match.group(1) or match.group(2)).strip()
        for match in re.finditer(
            r'(?:"([^"\n]{2,60})"|\b([A-Z][A-Za-z0-9_-]*(?: [A-Za-z0-9_-]+){0,5}?))'
            r"\s+is created through[^.\n]{0,160}?not\s+(?:an\s+extra\s+)?(?:preseeded|preloaded)",
            plan_text,
        )
    }
    if not names:
        return {}
    seed_path = "backend/src/seed.ts"
    seed = sources.get(seed_path, "")
    if not re.search(r"INSERT\s+(?:OR\s+IGNORE\s+)?INTO", seed, re.I):
        return {}
    for name in names:
        if not re.search(rf"[\"']{re.escape(name)}[\"']", seed):
            continue
        return {
            seed_path: [
                f"the plan says `{name}` is created through the UI and not "
                f"preseeded/preloaded, but the seed inserts a row carrying that literal; the "
                f"UI-created row then sits beside the seeded one, so a lookup by that name "
                f"resolves two elements and the flow stalls. Do not seed `{name}`: create it "
                f"only through the UI the scenario uses (the plan's own creation behaviour)."
            ]
        }
    return {}


def _seeded_orders_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Seeding orders while the plan says every current order comes from the UI."""
    plan_text = "\n".join([plan.shared] + [section.body for section in plan.sections])
    if not re.search(
        r"no (?:other )?(?:frequent passengers|current orders)[^.\n]{0,40}initially"
        r"|no additional passengers/current orders",
        plan_text,
        re.I,
    ):
        return {}
    seed = sources.get("backend/src/seed.ts", "")
    match = re.search(
        r'INSERT\s+(?:OR\s+IGNORE\s+)?INTO\s+"?(orders|order_passengers|order_items|bookings?)"?',
        seed,
        re.I,
    )
    if not match:
        return {}
    return {
        "backend/src/seed.ts": [
            f'the plan says each scenario account starts with no current orders and every order '
            f'is created through the booking UI, but the seed inserts into "{match.group(1)}". '
            f'A scenario that then creates its own order shows two identical rows, so every row '
            f'lookup resolves two elements and the flow stalls. Seed only the published '
            f'services, station directory and account directory.'
        ]
    }


def _shared_case_mobile_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A table-wide UNIQUE on the shared case-account mobile drops the other case accounts."""
    plan_text = "\n".join([plan.shared] + [section.body for section in plan.sections])
    identities = dict(
        re.findall(r'"([^"]+)":\s*\{\s*"mobile":\s*"([^"]+)"', plan_text)
    )
    if not identities:
        return {}
    accounts: list[tuple[str, str]] = []
    for block in re.finditer(r"\{[^{}]*\}", plan_text):
        body = block.group(0)
        username = re.search(r'"username":\s*"([^"]+)"', body)
        display = re.search(r'"display_name":\s*"([^"]+)"', body)
        if username and display:
            accounts.append((username.group(1), display.group(1)))
    shared = {
        display
        for display in identities
        if len({username for username, name in accounts if name == display}) >= 2
    }
    if not shared:
        return {}
    schema = sources.get("backend/src/schema.sql", "")
    table = re.search(r'CREATE TABLE[^;]*?"?users"?[^;]*?;', schema, re.S | re.I)
    if not table:
        return {}
    block = table.group(0)
    if not re.search(r'"mobile"\s+(?:TEXT|VARCHAR[^,)]*)\s+UNIQUE|UNIQUE\s*\(\s*"mobile"\s*\)', block, re.I):
        return {}
    sample = sorted(shared)[0]
    return {
        "backend/src/schema.sql": [
            f'the account directory gives every "{sample}" case account the same mobile number, '
            f'but `users.mobile` is table-wide UNIQUE: seeding the second case account is '
            f'silently dropped and its login answers "User not found.". Drop the UNIQUE on '
            f'mobile (username and email stay unique), or seed every case account with a '
            f'distinct mobile.'
        ]
    }


def _unscoped_duplicate_lookup_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A per-account unique value is looked up without its owner, so another account's row
    answers the duplicate branch."""
    schema = sources.get("backend/src/schema.sql", "")
    if not schema:
        return {}
    owner_columns = {"user_id", "owner_id", "account_id"}
    scoped: list[tuple[str, set[str]]] = []
    for table in re.finditer(
        r"CREATE TABLE(?:\s+IF NOT EXISTS)?\s+[\"`]?(\w+)[\"`]?\s*\(", schema
    ):
        open_paren = table.end() - 1
        block = schema[open_paren : _match_paren(schema, open_paren)]
        for unique in re.finditer(r"UNIQUE\s*\(([^)]*)\)", block):
            columns = {part.strip().strip('"`') for part in unique.group(1).split(",")}
            owners = columns & owner_columns
            if len(columns) > 1 and owners:
                scoped.append((table.group(1), columns - owner_columns))
    if not scoped:
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("backend/src/") and path.endswith(".ts")):
            continue
        for literal in re.finditer(r"`([^`]*)`", src):
            text = literal.group(1)
            for table, values in scoped:
                if not re.search(r"SELECT\s+1\b", text, re.I):
                    # Only an existence probe is a duplicate check; a lookup by a secret
                    # (session token) legitimately filters on that value alone.
                    continue
                if not re.search(
                    rf"""FROM\s+["`]?{re.escape(table)}["`]?\b""", text, re.I
                ):
                    continue
                hit = next(
                    (
                        column
                        for column in sorted(values)
                        if re.search(
                            rf"""lower\(\s*["`]?{re.escape(column)}["`]?\s*\)\s*=\s*lower\s*\(""",
                            text,
                            re.I,
                        )
                        or re.search(
                            rf"""["`]?{re.escape(column)}["`]?\s*=\s*\?""", text, re.I
                        )
                    ),
                    None,
                )
                if hit is None:
                    continue
                if not any(
                    re.search(
                        rf"""\b{re.escape(owner)}["`]?\s*=\s*\?""", text, re.I
                    )
                    for owner in owner_columns
                ):
                    issues.setdefault(path, []).append(
                        f"{path}: `{table}` is unique per account "
                        f"(`UNIQUE(owner, {hit})`), but this lookup filters on `{hit}` alone; "
                        f"another account's saved value then answers the duplicate branch even "
                        f"though the acting account's row is new. Scope the lookup to the acting "
                        f"account (`WHERE owner_id = ? AND lower(\"{hit}\") = lower(?)`)."
                    )
                    break
    return issues


def _nested_lookup_key_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A create endpoint joins a stored row by ``item.id``; the client's entry must carry it.

    When the request entry only carries display fields, the server's lookup finds nothing and
    the created record's joined columns (passenger name, passport, …) stay blank.
    """
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not path.startswith("backend/src/"):
            continue
        if path.rsplit("/", 1)[-1].lower().startswith("seed"):
            # A seeding module looks up rows it just inserted; that request entry
            # never exists, so it cannot be a client-supplied key.
            continue
        for match in re.finditer(
            r"prepare\(\s*`[^`]*?FROM\s+\"?(\w+)\"?[^`]*?WHERE\s+\"?(\w+)\"?\s*=\s*\?"
            r"[^`]*`\s*\)\s*\.get\(\s*([A-Za-z_$][\w$]*)\.([A-Za-z_$][\w$]*)\s*\)",
            src,
            re.S,
        ):
            table, column, _variable, key = match.groups()
            if re.search(r"lastinsert|lastid|rowid", key, re.I):
                # A rowid the server generated itself is not a field the client can send.
                continue
            for fpath, fsrc in sources.items():
                if not fpath.startswith("frontend/src/"):
                    continue
                flagged = False
                for entry in re.finditer(r"\{[^{}]{10,600}\}", fsrc):
                    body = entry.group(0)
                    if not re.search(r"\bname\s*:", body):
                        continue
                    if not re.search(r"\bpassport_number\s*:", body):
                        continue
                    if re.search(rf"\b{re.escape(key)}\s*:", body):
                        continue
                    issues.setdefault(fpath, []).append(
                        f"the backend resolves each `{table}` row by `{column}` from the "
                        f"request entry (`SELECT … WHERE {column} = ?` fed by the entry's "
                        f"`{key}`), but the client entry carries only display fields and never "
                        f"`{key}`; the stored lookup finds nothing, so the created record's "
                        f"joined columns render blank. Include the record's `{key}` in every "
                        f"entry the client sends."
                    )
                    flagged = True
                    break
                if flagged:
                    break
    return issues


def _seed_presentation_inventory_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """Inventory seeded as formatted display text instead of the raw availability value."""
    seed = sources.get("backend/src/seed.ts", "")
    match = re.search(r"""["'](?:None|Enough|\d+)\s+left["']""", seed)
    if not match:
        return {}
    return {
        "backend/src/seed.ts": [
            f'seeds the inventory as display text ({match.group(0)}); availability logic parses '
            f'numeric counts and the "Enough" sentinel, so an unrecognized string such as '
            f'"None left" reads as available and an unavailable class proceeds to confirmation. '
            f'Seed the raw availability value (0, the count, or "Enough") and format the '
            f'"left" copy in the UI.'
        ]
    }


_AVAILABILITY_WORD_RE = re.compile(
    r"""["'`]\s*(?:Enough|Available)\s+(?:left|tickets?)?\s*["'`]""", re.I
)


def _boolean_availability_label_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A boolean availability gate cannot also carry the rendered count.

    The API serializes availability as a boolean (``Boolean(row.available)``) while the row
    also carries the numeric ``inventory_label``. A parser whose boolean branch returns
    ``Enough left`` renders the sentinel for every available class, so ``1 left`` and
    ``Enough left`` look the same; the call that passes the numeric label alongside the
    boolean has to render the label's own count.
    """
    frontend = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/") and src.strip()
    }
    issues: dict[str, list[str]] = {}
    for path, src in frontend.items():
        for fn in re.finditer(
            r"(?:function\s+([A-Za-z_$][\w$]*)|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*)"
            r"\s*\(?([^)]*)\)?\s*(?::[^={\n]+)?(?:=>\s*)?\{",
            src,
        ):
            name = fn.group(1) or fn.group(2)
            params = [p.split(":")[0].split("=")[0].strip() for p in fn.group(3).split(",")]
            params = [p for p in params if p]
            if len(params) < 2 or not name:
                continue
            body = _function_body(src, name)
            if not body:
                continue
            type_check = re.search(
                rf"""typeof\s+{re.escape(params[0])}\s*===\s*["']boolean["']""", body
            )
            if not type_check:
                continue
            brace = body.find("{", type_check.end())
            if brace < 0:
                continue
            end = _match_brace(body, brace)
            branch = body[brace:end]
            if not _AVAILABILITY_WORD_RE.search(branch):
                continue
            if params[1] in branch:
                continue
            literal = _AVAILABILITY_WORD_RE.search(branch).group(0).strip("\"'`")
            for call in re.finditer(
                rf"\b{re.escape(name)}\s*\(\s*([^,()]+?\.available)\s*,\s*([^,()]*(?:inventory|label)\w*)",
                "\n".join(frontend.values()),
                re.I,
            ):
                issues.setdefault(path, []).append(
                    f"`{name}` maps a boolean availability flag to the fixed label "
                    f"`{literal}` without "
                    f"reading the second argument, but its call passes "
                    f"`{call.group(2).strip()}` alongside `{call.group(1).strip()}`. Every "
                    f"available class then reads the same sentinel, so the requirement's "
                    f"`1 left` renders as `Enough left`. The boolean only decides available; "
                    f"the rendered count comes from the numeric label (`1 left`, `2 left`, "
                    f"`None left`), and only the literal `Enough` renders `Enough left`."
                )
                break
            break
    return issues


_RETAIN_CLAUSE_RE = re.compile(    r'"([^"]{2,80})"\s*\(role=region\)\s+and\s+"([^"]{2,80})"\s*\(role=region\)\s+'
    r"retain\s+([^.\n]{4,300})"
)

_RETAIN_REQUIREMENTS = (
    ("passenger name", "passenger", re.compile(r"passenger|Passenger|holder", re.I)),
    ("passport number", "passport", re.compile(r"passport|Passport", re.I)),
    (
        "ticket class",
        "class",
        re.compile(
            r"seat_class|ticket_class|seatClass|ticketClass|classLabel|CLASS_LABELS|Ticket class",
            re.I,
        ),
    ),
    (
        "fare and total",
        "fare",
        re.compile(r"\btotal\b|\bfare\b|\bamount\b|\bprice\b|￥|Total:", re.I),
    ),
)


def _jsx_region_content(src: str, start: int, end: int, sources: dict[str, str]) -> str:
    """The region body plus the bodies of any components it renders."""
    root = src[start:end]
    parts = [root]
    for match in re.finditer(r"(?<![\w$.])(\w+)\s*\.map\s*\(", root):
        declaration = re.search(
            rf"\b(?:const|let|var)\s+{re.escape(match.group(1))}\b", src
        )
        if declaration:
            parts.append(src[declaration.start():declaration.start() + 3000])
    for match in re.finditer(r"<([A-Z][\w.]*)\b", root):
        name = match.group(1).split(".")[0]
        for path, text in sources.items():
            if not path.startswith("frontend/src/"):
                continue
            definition = re.search(rf"(?:function|const)\s+{re.escape(name)}\b", text)
            if definition:
                parts.append(text[definition.start(): definition.start() + 4000])
                break
    return "\n".join(parts)


def _retained_region_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A region that the requirement says retains a journey's fields renders all of them itself.

    When the plan states that two named regions retain the same train, passenger, passport,
    ticket class and fare, splitting the data so that only one region shows the passenger
    leaves the other region's content contract unmet.
    """
    plan_text = "\n".join(section.body for section in plan.sections)
    wanted: list[tuple[str, str, re.Pattern[str]]] = []
    seen: set[tuple[str, str]] = set()
    for match in _RETAIN_CLAUSE_RE.finditer(plan_text):
        clause = match.group(3).lower()
        fields = [
            (field, pattern)
            for field, word, pattern in _RETAIN_REQUIREMENTS
            if word in clause
        ]
        if not fields:
            continue
        for region in (match.group(1), match.group(2)):
            for field, pattern in fields:
                if (region, field) in seen:
                    continue
                seen.add((region, field))
                wanted.append((region, field, pattern))
    issues: dict[str, list[str]] = {}
    for region, field, pattern in wanted:
        spans_by_path = [
            (path, _jsx_element_spans(src, region))
            for path, src in sources.items()
            if path.startswith("frontend/src/") and path.endswith(".tsx")
        ]
        spans_by_path = [(path, spans) for path, spans in spans_by_path if spans]
        if not spans_by_path:
            continue
        rendered = False
        for path, spans in spans_by_path:
            text = sources[path]
            if any(
                pattern.search(_jsx_region_content(text, start, end, sources))
                for start, end in spans
            ):
                rendered = True
                break
        if rendered:
            continue
        path, _ = spans_by_path[0]
        issues.setdefault(path, []).append(
            f'region "{region}" is required to retain the selected journey\'s {field}, but '
            f"its content never renders it. The requirement states this region and its "
            f"companion both carry the same train, passenger, passport, ticket class and fare; "
            f"render every one of those fields inside the region itself."
        )
    return issues


_FLASH_WRITE_RE = re.compile(
    r"""sessionStorage\.setItem\(\s*["'](?P<key>[^"']+)["']\s*,\s*(?P<value>[^)]*)\)"""
)


def _unrendered_provider_status_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A provider that stores a status message nothing outside it reads never shows it.

    The shared ``store.tsx`` keeps the flash/status message of each workflow in its
    context value. A message stored in a field no page or Layout consumes is lost as soon
    as the action navigates away, so the destination never displays the confirmation.
    """
    store_path = "frontend/src/store.tsx"
    store = sources.get(store_path)
    if not store:
        return {}
    frontend = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/") and path != store_path
    }
    starts = [
        match
        for match in re.finditer(
            r"^(?:export\s+)?function\s+(\w+)Provider\b", store, re.M
        )
    ]
    if not starts:
        return {}
    hook_defs = list(
        re.finditer(r"^(?:export\s+)?function\s+(use\w+)\s*\(", store, re.M)
    )
    if not hook_defs:
        return {}
    hooks = [match.group(1) for match in hook_defs]

    # Which context each hook reads: directly (`useContext(SessionContext)`), or
    # through another hook (`useAppContext().session`).
    direct: dict[str, str] = {}
    indirect: dict[str, str] = {}
    for index, match in enumerate(hook_defs):
        end = (
            hook_defs[index + 1].start() if index + 1 < len(hook_defs) else len(store)
        )
        body = store[match.end():min(end, match.end() + 900)]
        context = re.search(r"useContext\(\s*(\w+)", body)
        if context:
            direct[match.group(1)] = context.group(1)
            continue
        delegated = re.search(r"\breturn\s+(use\w+)\s*\(", body)
        if delegated:
            indirect[match.group(1)] = delegated.group(1)

    def hook_context(hook: str, seen: set[str] | None = None) -> str | None:
        seen = seen or set()
        if hook in seen:
            return None
        seen.add(hook)
        if hook in direct:
            return direct[hook]
        if hook in indirect:
            return hook_context(indirect[hook], seen)
        return None

    contexts_by_hook = {hook: hook_context(hook) for hook in hooks}

    def provider_hooks(block: str) -> list[str]:
        contexts = set(re.findall(r"<(\w+)\.Provider\b", block))
        if not contexts:
            return []
        return [hook for hook, ctx in contexts_by_hook.items() if ctx in contexts]

    def consumed(field: str, hooks_for_provider: list[str]) -> bool:
        for src in frontend.values():
            for hook in hooks_for_provider:
                for destructure in re.finditer(
                    rf"const\s*\{{([^}}]*)\}}\s*=\s*{re.escape(hook)}\s*\(", src
                ):
                    if re.search(rf"\b{re.escape(field)}\b", destructure.group(1)):
                        return True
                for assigned in re.finditer(
                    rf"const\s+(\w+)\s*=\s*{re.escape(hook)}\s*\(", src
                ):
                    if re.search(
                        rf"\b{re.escape(assigned.group(1))}\.{re.escape(field)}\b", src
                    ):
                        return True
                if re.search(
                    rf"{re.escape(hook)}\s*\(\s*\)\s*\.\s*{re.escape(field)}\b", src
                ):
                    return True
        return False

    def exposed_fields(block: str) -> set[str]:
        """Fields the provider puts in its context value; local state stays internal."""
        def value_name(name: str) -> bool:
            lowered = name.lower()
            return lowered in {"value", "ctx", "context"} or lowered.endswith("value")

        plain = [
            match
            for match in re.finditer(
                r"const\s+(\w+)\s*(?::[^=\n]+)?=\s*\{", block
            )
            if value_name(match.group(1))
        ]
        if plain:
            open_brace = block.find("{", plain[0].start())
        else:
            memo = next(
                (
                    match
                    for match in re.finditer(
                        r"const\s+(\w+)\s*(?::[^=\n]+)?=\s*useMemo\b", block
                    )
                    if value_name(match.group(1))
                ),
                None,
            )
            if not memo:
                return set()
            arrow = block.find("=>", memo.end())
            open_brace = block.find("{", arrow if arrow >= 0 else memo.end())
        depth = 0
        quote = ""
        escaped = False
        for index in range(open_brace, len(block)):
            char = block[index]
            if quote:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = ""
                continue
            if char in "\"'`":
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    literal = block[open_brace : index + 1]
                    return set(re.findall(r"\b([a-z][A-Za-z0-9_]*)\b", literal))
        return set()

    issues: dict[str, list[str]] = {}
    for start in starts:
        close = re.search(r"^\}\s*$", store[start.end():], re.M)
        end = start.end() + close.end() if close else len(store)
        block = store[start.start():end]
        exposed = exposed_fields(block)
        if not exposed:
            continue
        hooks_for_provider = provider_hooks(block)
        for match in re.finditer(
            r"\b(set[A-Z]\w*)\s*\(\s*(['\"`])([^'\"`\r\n]{4,140})\2", block
        ):
            setter, message = match.group(1), match.group(3)
            field = setter[3].lower() + setter[4:]
            if field not in exposed or consumed(field, hooks_for_provider):
                continue
            issues.setdefault(store_path, []).append(
                f'stores the status message `{message}` in the {start.group(1)}Provider, '
                f"but no page or persistent Layout reads that provider's `{field}` field, "
                f"so the message disappears when the action navigates away and the "
                f"destination never shows it. Render the provider's `{field}` in the "
                f"destination page or the Layout, or carry the message in the URL/storage "
                f"the destination reads."
            )
    return issues


_SEED_SERVICE_DATE_RE = re.compile(
    r"`?(\d{4}-\d{2}-\d{2})`?[^.;\n]{0,160}?\bincludes\b([^.;\n]+)"
)


def _seed_service_date_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A plan that lists a service for a date must seed that service for that date.

    Section plans enumerate which services a date exposes ("`Shanghai`–`Beijing` on
    `2026-07-22` includes `G1001`, `G1002`"). The seed follows the architect's summary,
    which can list the service for only one date; switching to the other date then shows
    an empty list even though the plan promises rows.
    """
    seed_path = "backend/src/seed.ts"
    seed = sources.get(seed_path)
    if not seed:
        return {}
    plan_text = "\n".join(section.body for section in plan.sections)
    expected: dict[str, list[str]] = {}
    for match in _SEED_SERVICE_DATE_RE.finditer(plan_text):
        date = match.group(1)
        for code in re.findall(r"`([^`\n]{2,24})`", match.group(2)):
            if " " in code or not re.search(r"[A-Za-z0-9]", code):
                continue
            bucket = expected.setdefault(date, [])
            if code not in bucket:
                bucket.append(code)
    if not expected:
        return {}
    rows_by_date: dict[str, list[str]] = {}
    for block in re.finditer(r"\{[^{}]*\}", seed):
        body = block.group(0)
        for date in re.findall(r"\d{4}-\d{2}-\d{2}", body):
            rows_by_date.setdefault(date, []).extend(
                re.findall(r"""["'`]([^"'`\n]+)["'`]""", body)
            )
    issues: list[str] = []
    for date, codes in expected.items():
        present = set(rows_by_date.get(date, []))
        for code in codes:
            if code in present:
                continue
            other_dates = [
                other
                for other, values in rows_by_date.items()
                if other != date and code in values
            ]
            if other_dates:
                detail = (
                    f"it is seeded only for {', '.join(sorted(other_dates))}"
                )
            else:
                detail = "no row carries that value"
            issues.append(
                f"the plan states {date} includes `{code}`, but the seed has no `{code}` "
                f"row for that date ({detail}); a scenario that switches to {date} then "
                f"finds an empty list even though the plan promises the service. Seed "
                f"every service the plan lists for each date it exposes."
            )
    return {seed_path: issues} if issues else {}


def _seed_account_identity_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A seeded account whose username is only the base of its case identity cannot sign in.

    Scenarios type the identity the requirement declares (the email local part, including any
    case suffix). The login resolves that string as the username, so a seed that stores the
    shortened base name answers "User not found." for every scenario that signs in.
    """
    seed_path = "backend/src/seed.ts"
    seed = sources.get(seed_path)
    if not seed:
        return {}
    issues: list[str] = []
    for block in re.finditer(r"\{[^{}]*\}", seed):
        body = block.group(0)
        username = re.search(r"""\busername\s*:\s*["']([^"']+)["']""", body)
        email = re.search(r"""\bemail\s*:\s*["']([^"']+)["']""", body)
        if not username or not email:
            continue
        identity = email.group(1).split("@", 1)[0]
        short = username.group(1)
        if identity == short or not identity.startswith(short + "__"):
            continue
        issues.append(
            f"seeds the account username `{short}` but its email local part is `{identity}`; "
            f"scenarios sign in by typing that identity, and the login resolves it as the "
            f"username, so this account answers `User not found.` and every signed-in flow "
            f"stalls. Store `username: \"{identity}\"` (the full local part) for the account."
        )
    return {seed_path: issues[:3]} if issues else {}


_ROUTE_SUMMARY_PAIR_RE = re.compile(
    r"\b([A-Z][A-Za-z]*(?: [A-Z][A-Za-z]*)*) \(([^)]{1,20})\)"
    r"\s*-\s*"
    r"\b([A-Z][A-Za-z]*(?: [A-Z][A-Za-z]*)*) \(([^)]{1,20})\)"
)
_SUMMARY_VAR_RE = re.compile(
    r"\$\{\s*([A-Za-z_$][\w$.]*)\s*\}\s*-\s*\$\{\s*([A-Za-z_$][\w$.]*)\s*\}"
    r"|\{\s*([A-Za-z_$][\w$.]*)\s*\}\s*-\s*\{\s*([A-Za-z_$][\w$.]*)\s*\}"
)
_STATION_VAR_RE = re.compile(r"from|to|origin|destination|departure|arrival", re.I)


def _route_value_mapped_to_label(name: str, src: str) -> bool:
    """A summary variable computed by a helper that resolves the catalog display label.

    ``const fromLabel = stationLabel(criteria.from, stations)`` already renders
    ``English (Local)``; the join ``${fromLabel} - ${toLabel}`` is the declared summary even
    though the variable names still contain the canonical value.
    """
    assign = re.search(
        rf"\b(?:const|let|var)\s+{re.escape(name)}\s*=\s*(\w+)\s*\(", src
    )
    if not assign:
        return False
    helper = re.escape(assign.group(1))
    definition = re.search(
        rf"(?:function\s+{helper}\b[^{{]*\{{|"
        rf"(?:const|let|var)\s+{helper}\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>\s*\{{)",
        src,
    )
    if not definition:
        return False
    body = src[definition.end():definition.end() + 2000]
    return bool(
        re.search(r"local_?[Nn]ame|[Dd]isplay|\.label\b|\blabel\b", body)
    )


def _route_summary_label_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A route summary composed from canonical names omits the display label the plan states.

    The plan declares the results heading as ``Shanghai (上海) - Beijing (北京)``; rendering
    ``${from} - ${to}`` with the canonical values produces ``Shanghai - Beijing``, and an exact
    text lookup for the declared summary finds nothing. Map each endpoint through the station
    directory's display label before joining them.
    """
    plan_text = "\n".join([plan.shared] + [section.body for section in plan.sections])
    if not _ROUTE_SUMMARY_PAIR_RE.search(plan_text):
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not (path.startswith("frontend/src/") and path.endswith((".ts", ".tsx"))):
            continue
        for match in _SUMMARY_VAR_RE.finditer(src):
            left = match.group(1) or match.group(3) or ""
            right = match.group(2) or match.group(4) or ""
            if not (_STATION_VAR_RE.search(left) or _STATION_VAR_RE.search(right)):
                continue
            # `departure_time - arrival_time` is a time range, not a route summary.
            time_side = re.compile(r"time|date|hour|minute|clock|duration", re.I)
            place_side = re.compile(r"station|city|place|location|from|to|origin|destination", re.I)
            if (time_side.search(left) or time_side.search(right)) and not (
                place_side.search(left) or place_side.search(right)
            ):
                continue
            # A compact join (`${from}-${to}`) renders the plan's own route key
            # (`Shanghai-Beijing`), not the display summary that carries the local names.
            declared = _ROUTE_SUMMARY_PAIR_RE.search(plan_text)
            compact = f"{declared.group(1)}-{declared.group(3)}"
            if re.search(r"\}-\{|\}-\$\{", match.group(0)) and compact in plan_text:
                continue
            if any(
                re.search(rf"\b\w*(?:[Ll]abel|[Dd]isplay)\w*\s*\(\s*{re.escape(name)}\b", src)
                for name in (left, right)
            ):
                continue
            if all(_route_value_mapped_to_label(name, src) for name in (left, right) if name):
                continue
            declared = _ROUTE_SUMMARY_PAIR_RE.search(plan_text)
            sample = f"{declared.group(1)} ({declared.group(2)}) - {declared.group(3)} ({declared.group(4)})"
            issues.setdefault(path, []).append(
                f'renders the route summary as `${{{left}}} - ${{{right}}}` from the canonical '
                f'station names, but the plan states `{sample}`. Map each endpoint through the '
                f"station directory's display label (`name (local)`) before joining, or a text "
                f"lookup for the declared summary finds nothing."
            )
            break
    return issues


def _dead_flash_issues(sources: dict[str, str]) -> dict[str, list[str]]:
    """A flash message stored under a key no source reads can never render."""
    frontend = {
        path: src for path, src in sources.items() if path.startswith("frontend/src/")
    }
    text = "\n".join(frontend.values())
    # A handler that enumerates storage keys reads keys dynamically; a literal-count
    # heuristic cannot tell which keys it consumes.
    if re.search(r"\.key\(\s*[A-Za-z_$][\w$]*\s*\)|Object\.keys\(\s*(?:window\.)?(?:session|local)Storage", text):
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in frontend.items():
        for match in _FLASH_WRITE_RE.finditer(src):
            key = match.group("key")
            if text.count(f'"{key}"') + text.count(f"'{key}'") > 1:
                continue
            issues.setdefault(path, []).append(
                f'stores the flash message `{match.group("value").strip()}` under the key '
                f'"{key}", but no source ever reads that key, so the message never renders. '
                f"Read the stored value on the destination page, or publish it through the "
                f"shared store the persistent Layout renders before navigating."
            )
            break
    return issues


def _order_tab_gate(plan_text: str) -> bool:
    quoted_uncompleted = (
        '"Uncompleted orders"' in plan_text or "'Uncompleted orders'" in plan_text
    )
    quoted_upcoming = '"Upcoming trips"' in plan_text or "'Upcoming trips'" in plan_text
    return quoted_uncompleted and quoted_upcoming


_DATE_FILTER_RE = re.compile(
    r"(?:departure_date|departureDate|travel_date|travelDate|journey_date)\b[^;\n]{0,80}?"
    r"(?:>=|>)\s*[A-Za-z_$(]"
)


_PAY_ACTION_RE = re.compile(r"<button\b[^>]*>\s*[^<]*\b(?:Pay|Refund)\b|>\s*Pay\s*<")


def _order_row_status_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """An order row renders its status word beside the action the requirement names."""
    plan_text = "\n".join(section.body for section in plan.sections)
    if not _order_tab_gate(plan_text):
        return {}
    labels = [word for word in ("Unpaid", "Paid") if word in plan_text]
    if len(labels) < 2:
        return {}
    frontend = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/pages/") and path.endswith(".tsx")
    }
    target = next(
        (
            path
            for path, src in frontend.items()
            if "<table" in src and re.search(r"\b(?:Pay|Refund)\b", src)
        ),
        None,
    )
    if target is None:
        target = next(
            (
                path
                for path, src in frontend.items()
                if "Uncompleted orders" in src
                or path.rsplit("/", 1)[-1].lower().startswith("orders")
            ),
            None,
        )
    if target is None:
        return {}
    src = sources[target]
    tables = [match.group(0) for match in re.finditer(r"<table\b.*?</table>", src, re.S)]
    blocks = tables or [match.group(0) for match in re.finditer(r"<tr\b.*?</tr>", src, re.S)]
    missing_status = False
    missing_words: list[str] = []
    for block in blocks:
        if not _PAY_ACTION_RE.search(block):
            continue
        renders_pay = bool(re.search(r"\bPay\b", block))
        renders_refund = bool(re.search(r"\bRefund\b", block))
        # A row that offers both actions switches on the order's state, so it must print
        # both state words; a table for a single state only prints its own word.
        required = labels if renders_pay and renders_refund else [labels[0]]
        missing = [label for label in required if not re.search(rf"\b{label}\b", block)]
        if not missing:
            continue
        # A helper call is enough when its definition renders every missing status word.
        helper_ok = False
        for call in re.finditer(r"\b([A-Za-z_$][\w$]*)\s*\(", block):
            body = _function_body(src, call.group(1))
            if body and all(re.search(rf"\b{label}\b", body) for label in missing):
                helper_ok = True
                break
        if not helper_ok:
            missing_status = True
            missing_words = missing
            break
    if missing_status:
        return {
            target: [
                f"the order rows never render the status word the requirement states "
                f'("{labels[0]}"/"{labels[1]}"): this row renders its actions for both states '
                f"but never prints {', '.join(f'`{word}`' for word in missing_words)}, so the "
                f"row text carries no status. Each row must show its own status text beside "
                f"the Pay/Refund action, not only the action button."
            ]
        }
    return {}


_SURVIVE_RELOAD_RE = re.compile(
    r"\b(?:survive|persist)\w*\s+(?:a\s+)?(?:page\s+)?(?:reload|refresh)\b", re.I
)


def _reload_persistent_tab_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """A tab selection the requirement keeps across reload cannot live in component state.

    ``Status and category survive reload`` means the selected order tab (and the status
    word) is restored after a refresh. A category held in ``useState`` and written by the
    tab click resets to the default on reload, so the reloaded page shows the wrong tab
    and a row lookup in the previously selected category finds nothing.
    """
    requiring: set[str] = set()
    for section in plan.sections:
        for sentence in re.split(r"(?<=[.!?])\s+", section.body):
            if not _SURVIVE_RELOAD_RE.search(sentence):
                continue
            if re.search(r"\b(?:tab|category|filter|selection|panel|view)\b", sentence, re.I):
                requiring.add(section.path)
                break
    if not requiring:
        return {}
    frontend = {
        path: src
        for path, src in sources.items()
        if path.startswith("frontend/src/") and path.endswith((".tsx", ".ts"))
    }
    issues: dict[str, list[str]] = {}
    state_re = re.compile(
        r"const\s*\[\s*(\w*(?:[Tt]ab|[Cc]ategory|[Ss]ection|[Vv]iew)\w*)\s*,\s*set\w+\s*\]"
    )
    for path, src in frontend.items():
        if path not in requiring:
            continue
        if not path.endswith(".tsx"):
            continue
        if not re.search(r"""role\s*=\s*["']tab(?:list)?["']""", src):
            continue
        names = set(state_re.findall(src))
        declaring = path
        if not names:
            for other, other_src in frontend.items():
                names = set(state_re.findall(other_src))
                if names:
                    declaring = other
                    break
        if not names:
            continue
        declared_src = frontend.get(declaring, "")
        relevant = {declaring, path}
        persisted = any(
            re.search(r"localStorage|sessionStorage|URLSearchParams|searchParams|history\.(?:push|replace)State",
                      frontend.get(item, ""))
            for item in relevant
        )
        if persisted:
            continue
        issues.setdefault(path, []).append(
            f"the requirement says the selected category survives reload, but this page keeps "
            f"the tab selection ({', '.join(f'`{name}`' for name in sorted(names))}) in component "
            f"state only; after a refresh it resets to the default tab, so a row lookup in the "
            f"category the scenario selected finds nothing. Initialise the selection from the URL "
            f"search or `localStorage` and write it back when a tab is chosen."
        )
    return issues


def _order_category_clock_issues(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Order tabs classify by persisted status, not by comparing dates to the client clock."""
    plan_text = "\n".join(section.body for section in plan.sections)
    if '"Upcoming trips"' not in plan_text and "'Upcoming trips'" not in plan_text:
        return {}
    issues: dict[str, list[str]] = {}
    for path, src in sources.items():
        if not path.startswith("frontend/src/") or "upcoming" not in src.lower():
            continue
        match = _DATE_FILTER_RE.search(src)
        if not match:
            continue
        issues[path] = [
            f"classifies Upcoming trips by comparing `{match.group(0)}…` against the client "
            f"clock; the benchmark clock need not equal the wall clock, so a paid order for the "
            f"benchmark date drops out of Upcoming. Classify by persisted status instead "
            f"(paid → Upcoming trips, unpaid → Uncompleted orders, cancelled → History orders)."
        ]
    return issues


def verify_plan_contracts(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Zero-token static check for exports, ARIA labels, placeholders, routes, single-<Layout>, and API alignment."""
    diagnostics: dict[str, list[str]] = {}
    # The persistent header (components.tsx) owns the global controls the plan names for it in
    # prose ("the persistent Layout renders ... button \"Take a note\""). When such a control is
    # missing, attribute it to components.tsx so repair fixes the Layout instead of a page the
    # plan tells to leave global header controls alone.
    layout_owner = "frontend/src/components.tsx"
    layout_body = next((s.body for s in plan.sections if s.path == layout_owner), "")
    plan_text = plan.shared + "\n" + "\n".join(section.body for section in plan.sections)
    for section in plan.sections:
        path = section.path
        if path in TEMPLATE_OWNED or path not in sources:
            continue
        src = sources[path]
        if not src.strip() or src.strip() == "export {};":
            continue
        spec = extract_section_contracts(path, section.body)
        missing: list[str] = []
        if path.endswith((".ts", ".tsx")):
            for name in spec["exports"]:
                if not _has_exported_symbol(src, name):
                    missing.append(f"{path}: missing required export '{name}' declared in the plan.")
        for label in spec["aria_labels"]:
            if not _aria_label_present(src, label):
                missing.append(f'{path}: missing required aria-label="{label}" declared in the plan.')
        for ph in spec["placeholders"]:
            if ph not in src:
                missing.append(f'{path}: missing required placeholder="{ph}" declared in the plan.')
        for route in spec["routes"]:
            if route not in src:
                missing.append(f"{path}: missing required API route '{route}' declared in the plan.")
        for role, name in spec.get("controls", []):
            if role == "searchbox" and not any(
                re.search(r"""type\s*=\s*['"]search['"]|role\s*=\s*['"]searchbox['"]""", text)
                for text in sources.values()
            ):
                missing.append(
                    f'{path}: declares searchbox "{name}" but no frontend file renders '
                    f'<input type="search"> or role="searchbox".'
                )
            if role in {"alert", "status"} and not re.search(r"[{}<>$]", name):
                numeric = re.match(r"^\d+\s+(.+)$", name)
                dynamic = bool(
                    numeric
                    and re.search(
                        rf"(?:\{{[^{{}}]+\}}|\$\{{[^{{}}]+\}})\s*"
                        rf"{re.escape(numeric.group(1))}\b",
                        "\n".join(sources.values()),
                    )
                )
                if dynamic:
                    continue
                if not any(name in text for text in sources.values()):
                    if numeric:
                        missing.append(
                            f'{path}: declares {role} "{name}" but no source renders that count; '
                            f'render the number from the current result list '
                            f'(`{{visible.length}} results`), so three matching rows read '
                            f'`3 results` and an empty set reads `0 results` — a single '
                            f'hardcoded `0 results` never shows the populated count.'
                        )
                    else:
                        missing.append(
                            f'{path}: declares {role} "{name}" but no source contains that exact message; '
                            f'render the quoted copy verbatim instead of a paraphrase or merged message.'
                        )
                elif role == "status" and not any(
                    _aria_label_resolves(text, name) for text in sources.values()
                ) and not _aria_label_resolves("\n".join(sources.values()), name):
                    missing.append(
                        f'{path}: declares {role} "{name}" but no source gives that element '
                        f'aria-label="{name}"; a live region\'s visible text is not its accessible name, '
                        f'so a role/name lookup cannot find it.'
                    )
            if (
                role == "textbox"
                and path.startswith("frontend/")
                and not re.search(r"[{}<>$]", name)
                and not any(_accessible_name_present(text, name) for text in sources.values())
            ):
                missing.append(
                    f'{path}: declares textbox "{name}" but no source exposes that '
                    f'accessible name (aria-label, placeholder, or a <label> with that exact '
                    f'text); a getByLabel("{name}") lookup then resolves to nothing.'
                )
            if (
                role in _TEXT_CONTROL_ROLES
                and name.isascii()
                and not re.search(r"[{}<>$]", name)
                and not re.search(r"\d", name)
                # A name the plan's seed JSON carries as a record field is data the page
                # renders from the row, not a fixed control label it must spell out.
                and not re.search(rf'"[\w.-]+"\s*:\s*"{re.escape(name)}"', plan_text)
                and not re.search(rf"(?m)^\s*\d+\.\s*`?{re.escape(name)}`?\s*[—-]", plan_text)
                and not any(
                    _text_control_name_present(text, name)
                    for source_path, text in sources.items()
                    if source_path.startswith("frontend/")
                )
            ):
                owner = layout_owner if (
                    path != layout_owner and layout_owner in sources and name in layout_body
                ) else path
                message = (
                    f'{owner}: the plan requires {role} "{name}" but no frontend source '
                    f'renders a control whose accessible name is "{name}"; a getByRole('
                    f'{role!r}, {{ name: "{name}" }}) lookup waits forever, and every '
                    f'scenario that starts by finding this control fails. Render it verbatim '
                    f'as the control text or aria-label.'
                )
                if owner == path:
                    if message not in missing:
                        missing.append(message)
                elif message not in diagnostics.setdefault(owner, []):
                    diagnostics[owner].append(message)
            if (
                role == "navigation"
                and name.isascii()
                and not re.search(r"[{}<>$]", name)
                and not re.search(r"\d", name)
                and 2 <= len(name) <= 40
                and not any(
                    name in text
                    for source_path, text in sources.items()
                    if source_path.startswith("frontend/")
                )
            ):
                missing.append(
                    f'{path}: the plan declares navigation "{name}" but no frontend source '
                    f'renders a landmark with that accessible name; render '
                    f'`<nav aria-label="{name}">` verbatim so a navigation lookup by that name '
                    f'resolves instead of waiting for a landmark that never mounts.'
                )
            if (
                role == "heading"
                and name.endswith((":", "."))
                and not re.search(r"[{}<>$]", name)
                and not any(name in text for text in sources.values())
            ):
                missing.append(
                    f'{path}: declares heading "{name}" but no source renders that exact text; '
                    f'a heading lookup matches the visible text, so a shortened or re-punctuated '
                    f'caption is a different heading.'
                )
        if missing:
            diagnostics.setdefault(path, []).extend(missing)

    # Prepared-statement binding arity: a statement with missing bindings throws only
    # when its route is called, which neither typecheck nor the boot probe exercises.
    for path, src in sources.items():
        if path.endswith(".tsx") and path.startswith("frontend/src/"):
            for message in _main_inside_header_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _location_pathname_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _duplicate_status_text_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _duplicate_live_message_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _transient_status_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _glued_identifier_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _header_gridcell_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _role_table_cell_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _header_row_cell_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _static_grid_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _text_input_placeholder_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
        if path.startswith(("frontend/src/", "backend/src/")) and path.endswith((".ts", ".tsx")):
            for message in _spelled_limit_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
        if path.startswith("backend/src/") and path.endswith(".ts"):
            for message in _sql_parameter_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _numbered_placeholder_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _formatted_money_seed_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _discount_multiplier_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _sql_escape_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
            for message in _esm_require_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")

    for path, messages in _unresolved_frontend_import_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _region_role_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _named_surface_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _home_link_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _empty_vote_body_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _dropped_vote_state_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _nested_vote_state_dropped_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _stale_session_layout_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _banner_live_region_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _duplicate_layout_region_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _duplicate_flash_status_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _header_navigation_scope_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _named_surface_missing_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _menu_child_link_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _gated_menu_route_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _response_alias_pair_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _detail_comments_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _parent_accept_flag_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _filtered_catalog_suggestions_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _unset_url_flag_gate_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _unread_success_flag_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _wire_contract_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _link_role_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _owner_scoped_unique_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _catalog_label_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _catalog_label_case_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _constant_row_label_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _detail_identity_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _ambiguous_error_status_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _compound_copy_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _inventory_coercion_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _navigation_landmark_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _planned_link_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _declared_link_target_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _retained_region_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _dead_flash_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _unrendered_provider_status_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _order_row_status_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _order_category_clock_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _duplicate_nav_link_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _image_accessible_name_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _reused_summary_copy_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _unrouted_navigation_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _currency_surface_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _optional_setter_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, src in sources.items():
        if path.endswith(".tsx") and path.startswith("frontend/src/"):
            for message in _early_return_error_issues(src):
                diagnostics.setdefault(path, []).append(f"{path}: {message}")
    for path, messages in _seeded_orders_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _preseeded_ui_value_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _label_token_lookup_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _seed_account_identity_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _seed_service_date_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _reload_persistent_tab_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _route_summary_label_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _shared_case_mobile_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _unscoped_duplicate_lookup_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _nested_lookup_key_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _seed_presentation_inventory_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _unattached_middleware_db_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _boolean_availability_label_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _delayed_navigation_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _unattached_auth_token_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _normalizer_dropped_field_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _display_label_in_lookup_column_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _exclusive_checkbox_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _declared_checkbox_rendered_as_radio_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _shared_allocation_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)
    for path, messages in _all_option_filter_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    # A saved edit that the requirement says displays edited metadata marks the record region
    # itself; an edit log rendered elsewhere on the page is outside a region-scoped lookup.
    plan_text = "\n".join(section.body for section in plan.sections).lower()
    if "edited metadata" in plan_text and "save edits" in plan_text:
        for section in plan.sections:
            path = section.path
            if not (path.startswith("frontend/src/") and path.endswith(".tsx")) or path not in sources:
                continue
            tag = re.search(r'<section\s+aria-label="([^"]*[Pp]ost[^"]*)"', section.body)
            if not tag:
                continue
            label = tag.group(1)
            spans = _jsx_element_spans(sources[path], label)
            if spans and not any(
                re.search(r"\bedited\b", sources[path][start:end], re.I) for start, end in spans
            ):
                diagnostics.setdefault(path, []).append(
                    f'{path}: the requirement says a saved edit shows edited metadata, but the '
                    f'"{label}" region never renders the word "edited"; render a visible edited '
                    f'marker (with the edit time) inside that region, not only in a revision list.'
                )

    # Anti-double-<Layout> check: if App.tsx wraps routes in <Layout>, page files must not render <Layout> again.
    app_src = sources.get("frontend/src/App.tsx", "")
    if re.search(r"<Layout\b", app_src):
        for section in plan.sections:
            path = section.path
            if (
                not path.startswith("frontend/src/")
                or not path.endswith(".tsx")
                or path in TEMPLATE_OWNED
                or path in {"frontend/src/App.tsx", "frontend/src/components.tsx"}
                or path not in sources
            ):
                continue
            src = sources[path]
            if re.search(r"\bfunction\s+Layout\b|\bconst\s+Layout\b", src):
                continue
            if re.search(r"<Layout\b", src):
                diagnostics.setdefault(path, []).append(
                    f"{path}: renders <Layout>, which is already wrapped around routes in frontend/src/App.tsx "
                    f"and duplicates header/navigation landmarks (strict-mode violation). Remove <Layout> from {path}."
                )

    # Global navigation belongs to the persistent Layout. A page that renders a second
    # landmark with the same accessible name makes every named lookup ambiguous.
    chrome_src = sources.get("frontend/src/components.tsx", "")
    shared_navs = {
        name.strip()
        for name in re.findall(r"""<nav\b[^>]*\baria-label\s*=\s*['"]([^'"]+)['"]""", chrome_src)
    }
    if shared_navs:
        for path, src in sources.items():
            if not (path.startswith("frontend/src/pages/") and path.endswith(".tsx")):
                continue
            if not re.search(r"<nav\b|role\s*=\s*['\"]navigation['\"]", src):
                continue
            duplicates = sorted(name for name in shared_navs if f'aria-label="{name}"' in src or f"aria-label='{name}'" in src)
            for name in duplicates:
                diagnostics.setdefault(path, []).append(
                    f'{path}: renders a second navigation landmark "{name}" that the persistent Layout '
                    f"already renders once; remove the page-level copy."
                )

    # Context-provider check: a page that calls a hook from store.tsx must be rendered inside the
    # provider store.tsx exports; otherwise React throws on the first render and the SPA is blank.
    store_src = sources.get("frontend/src/store.tsx", "")
    if store_src.strip():
        providers: set[str] = set(
            re.findall(r"export\s+(?:function|const)\s+([A-Za-z_$][\w$]*Provider)\b", store_src)
        )
        providers.update(
            re.findall(r"export\s+default\s+(?:function\s+)?([A-Za-z_$][\w$]*Provider)\b", store_src)
        )
        for block in re.findall(r"export\s*\{([^}]*)\}", store_src):
            for item in block.split(","):
                name = item.strip().split(" as ")[-1].strip()
                if name.endswith("Provider"):
                    providers.add(name)
        consumers = [
            path
            for path, src in sources.items()
            if path.startswith("frontend/src/")
            and path != "frontend/src/store.tsx"
            and re.search(
                r"import\s*\{[^}]*\buse[A-Z][\w$]*\b[^}]*\}\s*from\s*['\"](?:\./|\.\./)+store['\"]",
                src,
            )
        ]
        umbrellas: set[str] = set(
            re.findall(r"export\s+(?:function|const)\s+([A-Za-z_$][\w$]*Providers)\b", store_src)
        )
        if providers and consumers:
            umbrella_at = min(
                (
                    app_src.find(f"<{name}")
                    for name in umbrellas
                    if app_src.find(f"<{name}") >= 0
                ),
                default=-1,
            )
            rendered = {
                name
                for name in providers
                if umbrella_at >= 0
                or any(re.search(rf"<\s*{re.escape(name)}(?:\s|/|>)", src) for src in sources.values())
            }
            for name in sorted(providers - rendered):
                diagnostics.setdefault("frontend/src/App.tsx", []).append(
                    f"frontend/src/App.tsx: does not render <{name}> from frontend/src/store.tsx, but "
                    f"{consumers[0]} calls a store hook; the first render throws and the page stays blank. "
                    f"Import {name} and wrap the routed page in it."
                )
            # The persistent Layout consumes store hooks too; a provider rendered inside <Layout>
            # still leaves Layout outside the context, and the first render throws a blank page.
            if "frontend/src/components.tsx" in consumers and "<Layout" in app_src:
                layout_at = app_src.find("<Layout")
                provider_at = min(
                    (
                        app_src.find(f"<{name}")
                        for name in (*providers, *umbrellas)
                        if app_src.find(f"<{name}") >= 0
                    ),
                    default=-1,
                )
                if provider_at == -1 or provider_at > layout_at:
                    diagnostics.setdefault("frontend/src/App.tsx", []).append(
                        "frontend/src/App.tsx: <Layout> calls a store hook, but the provider is rendered "
                        "inside <Layout>; render `<Provider><Layout>...</Layout></Provider>` so the "
                        "persistent chrome renders inside the context, otherwise the page stays blank."
                    )

    # Credential seed consistency: when auth verifies hashed passwords, seed.ts must hash too.
    # A plaintext seed value never matches a salt:hash verifier, so every login fails.
    auth_src = sources.get("backend/src/auth.ts", "")
    seed_src = sources.get("backend/src/seed.ts", "")
    if auth_src and seed_src:
        hashed_auth = re.search(r"\b(?:scryptSync|pbkdf2Sync|bcrypt|createHash)\b", auth_src)
        split_check = re.search(r"""(?:indexOf|split)\(\s*['"]:['"]""", auth_src)
        plain_seed = [
            value
            for value in re.findall(r"\bpassword\s*:\s*['\"]([^'\"]+)['\"]", seed_src)
            if ":" not in value
        ]
        hashed_seed = re.search(r"\b(?:hashPassword|scryptSync|pbkdf2Sync|bcrypt)\b", seed_src)
        if (hashed_auth or split_check) and plain_seed and not hashed_seed:
            diagnostics.setdefault("backend/src/seed.ts", []).append(
                "backend/src/seed.ts: stores plaintext password values while backend/src/auth.ts verifies "
                "hashed credentials; hash each seeded password with the same function and salt:hash format, "
                "otherwise the seeded account can never sign in."
            )

    # String-id consistency: the seed shows slug ids (`"q-retry"`), so a frontend that types
    # ids as number turns every detail link into `/record/0` although the route works by direct URL.
    for path, messages in _text_id_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _native_validation_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _capability_flag_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _mixed_id_comparison_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _vote_state_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _field_error_envelope_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _absolute_aggregate_overwrite_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _session_middleware_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _detail_collection_unfetched_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _subresource_collection_unfetched_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _detail_key_dropped_by_client_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _edited_marker_missing_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _detail_vote_state_missing_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _tag_catalog_filtered_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _record_region_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _author_id_ownership_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _live_suggestions_gated_by_submit_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _vote_response_key_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _default_filtered_list_client_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _duplicate_dialog_label_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _wrapped_select_label_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _field_picker_coverage_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _suggestion_shape_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _tag_shape_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _raw_response_shape_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _display_name_mapping_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _missing_vote_state_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _date_wire_key_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _comment_flag_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _hardcoded_suggestion_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _suggestion_self_filter_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _request_body_key_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _route_body_key_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _edited_metadata_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _provider_landmark_wrapper_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _region_control_nesting_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _gated_listed_control_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _nested_region_output_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _body_block_split_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _date_output_label_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _vote_toggle_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _vote_cancel_value_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _field_name_paraphrase_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _single_error_slot_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _revision_body_missing_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _delta_vote_replacement_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _detail_delta_guard_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _email_derived_name_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _hardcoded_false_capability_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _detail_collection_shape_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _noninteractive_suggestion_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _unit_suffixed_status_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _search_navigation_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _live_search_issues(plan, sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    for path, messages in _missing_api_prefix_issues(sources).items():
        diagnostics.setdefault(path, []).extend(messages)

    # Frontend <-> Backend /api/ static route alignment check when backend routes are implemented.
    backend_routes: list[tuple[str, str, re.Pattern[str]]] = [
        ("GET", "/api/health", re.compile(r"^/api/health/?$"))
    ]
    for path, src in sources.items():
        if path.startswith("backend/src/routes") and path.endswith(".ts") and src.strip() != "export {};":
            for method, rpath, _ in _extract_express_routes_from_source(src):
                backend_routes.append((method, rpath, _compile_express_route_regex(rpath)))

    if len(backend_routes) > 1:
        method_map = {"get": "GET", "post": "POST", "put": "PUT", "patch": "PATCH", "del": "DELETE"}
        call_re = re.compile(
            r"\b(get|post|put|patch|del)\s*(?:<[^>;\n]*>)?\s*\(\s*(['\"`])(/api/[^'\"`\r\n]*)\2"
        )
        for section in plan.sections:
            path = section.path
            if not path.startswith("frontend/src/") or path in TEMPLATE_OWNED or path not in sources:
                continue
            src = sources[path]
            for cm in call_re.finditer(src):
                verb = method_map[cm.group(1)]
                raw_url = cm.group(3)
                # Normalize template `${...}` segments into concrete placeholder tokens before stripping query strings.
                normalized_url = re.sub(r"\$\{[^}]+\}", "1", raw_url).split("?", 1)[0].split("#", 1)[0]
                if not normalized_url.startswith("/api/"):
                    continue
                matched = any(
                    b_method == verb and b_regex.match(normalized_url)
                    for b_method, _, b_regex in backend_routes
                )
                if not matched:
                    known_for_verb = [rp for bm, rp, _ in backend_routes if bm == verb]
                    msg = (
                        f"{path}: calls {verb} '{raw_url}', which matches no registered backend {verb} route "
                        f"(known {verb} routes: {', '.join(known_for_verb[:12]) or 'none'})."
                    )
                    bucket = diagnostics.setdefault(path, [])
                    if msg not in bucket:
                        bucket.append(msg)

            # A generic request helper defaults to GET; a refresh that calls a route the
            # server never registers silently resolves to nothing and leaves stale state.
            generic_re = re.compile(
                r"\brequest\s*(?:<[^;\n{}]{1,100}>)?\s*\(\s*(['\"`])(/api/[^'\"`\r\n]*)\1"
            )
            for cm in generic_re.finditer(src):
                # The second argument carries the method. Read it from the text right
                # after the URL literal instead of balancing the call: the URL may be a
                # template literal whose `${...}` parentheses would end the scan early.
                tail = src[cm.end() : cm.end() + 240]
                if (
                    re.match(r"\s*,\s*\{[^;]{0,200}?\bmethod\s*:", tail)
                    or re.match(r"\s*,\s*['\"`]\s*(?:get|post|put|patch|delete)\b", tail, re.I)
                    or re.match(r"\s*,\s*[A-Za-z_$][\w$]*\s*[,)]", tail)
                ):
                    continue
                raw_url = cm.group(2)
                normalized_url = re.sub(r"\$\{[^}]+\}", "1", raw_url).split("?", 1)[0].split("#", 1)[0]
                if any(bm == "GET" and breg.match(normalized_url) for bm, _, breg in backend_routes):
                    continue
                known_get = [rp for bm, rp, _ in backend_routes if bm == "GET"]
                msg = (
                    f"{path}: calls GET '{raw_url}' through the request helper, which matches no "
                    f"registered backend GET route (known GET routes: {', '.join(known_get[:12]) or 'none'}). "
                    f"Register that GET route or read the data from a response the server already returns; "
                    f"a swallowed 404 leaves the page showing stale state."
                )
                bucket = diagnostics.setdefault(path, [])
                if msg not in bucket:
                    bucket.append(msg)

    return diagnostics


# ------------------------------- Plan gate

def verify_plan(plan, digest) -> dict[str, list[str]]:
    """Zero-token gate on a runtime-derived plan against its requirement digest.

    Unlike `verify_plan_contracts`, this needs only the plan and the digest — no
    generated source — so it can run before (or without) code generation. It returns a
    `{file: [message]}` map shaped like the other diagnostics so the caller can feed it
    straight into the repair loop (`extra_diagnostics`) and the same failure-signature
    normalization applies to its messages.
    """
    # Import lazily to keep harness independent of planner's model-call surface.
    from appgen.planner import lint_plan  # noqa: PLC0415

    problems = lint_plan(plan, digest)
    diagnostics: dict[str, list[str]] = {}
    sections = {s.path: s for s in plan.sections}

    for problem in problems:
        # Attribute each problem to the most plausible section, defaulting to the first
        # editable section so the message is still actionable.
        target = None
        for path, section in sections.items():
            if path in problem:
                target = path
                break
        if target is None and sections:
            target = next(iter(sections))
        if target is None:
            target = "plan"
        diagnostics.setdefault(target, []).append(f"plan gate: {problem}")

    return diagnostics


# ------------------------------- Stage 5: Surgical Patch Engine & Stall Fuse

def normalize_failure_signature(text: str) -> str:
    """Normalize transient line numbers, ports, query timestamps, temp paths, and hex values for stall detection."""
    cleaned = re.sub(r"\x1b\[[0-9;]*m", "", text)
    cleaned = re.sub(r"\?t=\d+", "?t=#", cleaned)
    cleaned = re.sub(r"\(\d+,\d+\)", "(#,#)", cleaned)
    cleaned = re.sub(r":\d+:\d+", ":#:#", cleaned)
    cleaned = re.sub(r"localhost:\d+", "localhost:#", cleaned)
    cleaned = re.sub(r"/(?:private/)?(?:tmp|var/folders)/[^\s:)'\"]+", "/tmp/#", cleaned)
    cleaned = re.sub(r"\b0x[0-9a-fA-F]+\b", "0x#", cleaned)
    lines: list[str] = []
    seen: set[str] = set()
    for raw in cleaned.splitlines():
        norm = re.sub(r"\s+", " ", raw).strip()
        if norm and norm not in seen:
            seen.add(norm)
            lines.append(norm)
    return "\n".join(lines)[:2000]


def _extract_strict_file_block(body: str) -> str | None:
    text = body.strip()
    if not text:
        return None
    fenced = re.fullmatch(r"```[\w.+-]*\r?\n(.*?)^```[ \t]*$", text, flags=re.S | re.M)
    if re.search(r"(?m)^```", text) and (not fenced or re.search(r"(?m)^```", fenced[1])):
        return None
    content = (fenced[1] if fenced else text).rstrip()
    if not content.strip():
        return None
    return content + "\n"


def _unwrap_optional_patch_fence(body: str) -> str:
    text = body.strip()
    fenced = re.fullmatch(r"```[\w.+-]*\r?\n(.*?)^```[ \t]*$", text, flags=re.S | re.M)
    if fenced and "<<<<<<< SEARCH" in fenced.group(1):
        return fenced.group(1)
    return text


def _apply_single_hunk(source: str, search_text: str, replace_text: str) -> tuple[str | None, str | None]:
    """Apply one SEARCH/REPLACE hunk using 3-tier matching. Returns (new_source, error)."""
    src_norm = source.replace("\r\n", "\n")
    had_trailing_nl = src_norm.endswith("\n")
    src_lines = src_norm.splitlines()

    s_norm = search_text.replace("\r\n", "\n")
    if s_norm.endswith("\n"):
        s_norm = s_norm[:-1]
    r_norm = replace_text.replace("\r\n", "\n")
    if r_norm.endswith("\n"):
        r_norm = r_norm[:-1]

    s_lines = s_norm.split("\n") if s_norm else []
    r_lines = r_norm.split("\n") if r_norm != "" else []
    if not s_lines or all(not ln.strip() for ln in s_lines):
        return None, "empty SEARCH block"

    m = len(s_lines)
    n = len(src_lines)

    # Tier 1: Exact full-line sequence match
    exact_hits = [i for i in range(n - m + 1) if src_lines[i : i + m] == s_lines]
    if len(exact_hits) > 1:
        return None, f"ambiguous exact SEARCH match ({len(exact_hits)} occurrences)"
    if len(exact_hits) == 1:
        idx = exact_hits[0]
        updated = src_lines[:idx] + r_lines + src_lines[idx + m :]
        return "\n".join(updated) + ("\n" if had_trailing_nl or updated else ""), None

    # Exact inline substring fallback when search is single-line snippet within a line
    if len(s_lines) == 1:
        sub_count = src_norm.count(s_norm)
        if sub_count > 1:
            return None, f"ambiguous inline SEARCH match ({sub_count} occurrences)"
        if sub_count == 1:
            replaced = src_norm.replace(s_norm, r_norm, 1)
            return replaced, None

    # Tier 2: Trailing-whitespace-insensitive line sequence match
    s_rstrip = [ln.rstrip() for ln in s_lines]
    rstrip_hits = [
        i
        for i in range(n - m + 1)
        if [ln.rstrip() for ln in src_lines[i : i + m]] == s_rstrip
    ]
    if len(rstrip_hits) > 1:
        return None, f"ambiguous rstrip SEARCH match ({len(rstrip_hits)} occurrences)"
    if len(rstrip_hits) == 1:
        idx = rstrip_hits[0]
        updated = src_lines[:idx] + r_lines + src_lines[idx + m :]
        return "\n".join(updated) + ("\n" if had_trailing_nl or updated else ""), None

    # Tier 3: Trim surrounding blank lines and align minimum common indentation
    start_trim = 0
    end_trim = len(s_lines)
    while start_trim < end_trim and not s_lines[start_trim].strip():
        start_trim += 1
    while end_trim > start_trim and not s_lines[end_trim - 1].strip():
        end_trim -= 1
    s_core = s_lines[start_trim:end_trim]
    k = len(s_core)
    if not s_core or k > n:
        return None, "SEARCH block not found"

    s_indents = [len(ln) - len(ln.lstrip(" ")) for ln in s_core if ln.strip()]
    s_min = min(s_indents) if s_indents else 0
    s_rel = [ln[s_min:].rstrip() if ln.strip() else "" for ln in s_core]

    indent_hits: list[tuple[int, int]] = []
    for i in range(n - k + 1):
        win = src_lines[i : i + k]
        w_indents = [len(ln) - len(ln.lstrip(" ")) for ln in win if ln.strip()]
        w_min = min(w_indents) if w_indents else 0
        w_rel = [ln[w_min:].rstrip() if ln.strip() else "" for ln in win]
        if w_rel == s_rel:
            indent_hits.append((i, w_min))

    if len(indent_hits) > 1:
        return None, f"ambiguous indent-normalized SEARCH match ({len(indent_hits)} occurrences)"
    if len(indent_hits) == 1:
        idx, w_min = indent_hits[0]
        delta = w_min - s_min
        adjusted_r = []
        for rl in r_lines:
            if not rl.strip():
                adjusted_r.append("")
            else:
                cur_indent = len(rl) - len(rl.lstrip(" "))
                new_indent = max(0, cur_indent + delta)
                adjusted_r.append((" " * new_indent) + rl.lstrip(" "))
        updated = src_lines[:idx] + adjusted_r + src_lines[idx + k :]
        return "\n".join(updated) + ("\n" if had_trailing_nl or updated else ""), None

    return None, "SEARCH block not found"


def apply_repair_reply(
    reply: str,
    editable: dict[str, str],
    known_paths: set[str],
) -> tuple[dict[str, str], list[str]]:
    """Parse `=== PATCH: <path> ===` and `=== FILE: <path> ===` blocks safely.

    Returns `(changes, rejections)`. Any file with a failed or ambiguous hunk is
    rejected atomically without partial modification.
    """
    headers = list(
        re.finditer(r"^=+ ?(PATCH|FILE): ?`?([^\s`=]+)`? ?=*[ \t]*$", reply, flags=re.M)
    )
    pending: dict[str, str] = {}
    failed: set[str] = set()
    rejections: list[str] = []

    for index, header in enumerate(headers):
        kind = header.group(1)
        path = header.group(2).strip().removeprefix("./")
        end = headers[index + 1].start() if index + 1 < len(headers) else len(reply)
        body = reply[header.end() : end].strip("\n")
        if not body.strip() or path not in editable or path in TEMPLATE_OWNED or path in failed:
            continue

        if kind == "FILE":
            extracted = _extract_strict_file_block(body)
            if extracted is None:
                failed.add(path)
                pending.pop(path, None)
                rejections.append(f"{path}: malformed or incomplete FILE block")
                continue
            pending[path] = autofix_generated_source(path, extracted, known_paths)
            continue

        # kind == "PATCH"
        unwrapped = _unwrap_optional_patch_fence(body)
        open_count = len(re.findall(r"(?m)^<<<<<<< SEARCH[ \t]*$", unwrapped))
        close_count = len(re.findall(r"(?m)^>>>>>>> REPLACE[ \t]*$", unwrapped))
        hunks = list(
            re.finditer(
                r"^<<<<<<< SEARCH[ \t]*\r?\n(.*?)^=======[ \t]*\r?\n(.*?)^>>>>>>> REPLACE[ \t]*$",
                unwrapped,
                flags=re.M | re.S,
            )
        )
        if open_count == 0 or open_count != close_count or len(hunks) != open_count:
            failed.add(path)
            pending.pop(path, None)
            rejections.append(f"{path}: malformed or truncated SEARCH/REPLACE markers")
            continue

        working = pending.get(path, editable[path])
        hunk_failed = False
        for hunk_idx, hunk in enumerate(hunks, start=1):
            updated, err = _apply_single_hunk(working, hunk.group(1), hunk.group(2))
            if updated is None:
                failed.add(path)
                pending.pop(path, None)
                rejections.append(f"{path} (hunk {hunk_idx}): {err}")
                hunk_failed = True
                break
            working = updated
        if not hunk_failed:
            pending[path] = autofix_generated_source(path, working, known_paths)

    changes = {
        path: content
        for path, content in pending.items()
        if path not in failed and content != editable[path]
    }
    return changes, rejections


class FatalProviderError(RuntimeError):
    """Raised on non-recoverable provider auth/model errors or dead endpoints."""


def redact_secrets(text: str) -> str:
    """Strip bearer tokens or API-key-shaped strings before logging."""
    redacted = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+", r"\1[REDACTED]", text)
    return re.sub(r"\bsk-[A-Za-z0-9_\-]{8,}\b", "[REDACTED]", redacted)


def classify_reasoning_tier(
    path: str,
    body: str,
    *,
    phase: str,
    repeat_count: int = 0,
    compact: bool = False,
) -> str:
    """Select reasoning effort tier ('fast' | 'standard' | 'deep') for a call."""
    if compact:
        return "fast"
    if phase == "repair":
        return "deep" if repeat_count >= 1 else "standard"
    if path.endswith(".css") or (path == "backend/src/routes.ts" and len(body) < 250):
        return "fast"
    return "standard"
