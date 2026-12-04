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
) -> tuple[str, str, dict[str, str]]:
    """Assemble (system, user, included_editable) for repair.

    Preserves the exact Lane-1 byte prefix whenever prompt_chars comfortably fits
    shared context; falls back to strict cap-first packing under tiny test budgets.
    """
    system = UNIFIED_SYSTEM_RULES
    budget = max(0, prompt_chars - len(system))
    lane1 = lane1_prefix(shared)
    footer_body = PATCH_FOOTER if use_patch else FULL_REPAIR_FOOTER
    footer = f"\n# Output format\n{footer_body}\n"

    if budget >= len(lane1) + 2500:
        problem_cap = min(8000, max(600, (budget - len(lane1) - len(footer)) // 3))
        problem_section = f"\n# Problems to fix\n{problem[:problem_cap]}\n"
        lane2_budget = budget - len(lane1) - len(problem_section) - len(footer)
        lane2 = ""
        editable: dict[str, str] = {}
        for path, body, content in editable_sections:
            block = f"## Editable file: {path}\n{body[:4000]}\n```\n{content}\n```\n\n"
            if len(lane2) + len(block) <= lane2_budget:
                lane2 += block
                editable[path] = content
            elif not editable:
                shrunk_problem = f"\n# Problems to fix\n{problem[:min(len(problem), 1200)]}\n"
                alt_budget = budget - len(lane1) - len(shrunk_problem) - len(footer)
                if len(block) <= alt_budget:
                    problem_section = shrunk_problem
                    lane2_budget = alt_budget
                    lane2 += block
                    editable[path] = content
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
        block = f"\n## Editable file: {path}\n{body[:4000]}\n```\n{content}\n```\n"
        if len(user) + len(block) <= usable:
            user += block
            editable[path] = content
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
        if val and val not in aria_labels:
            aria_labels.append(val)

    placeholders: list[str] = []
    for match in re.finditer(r"""placeholder=["']([^"'$`{}\r\n]+)["']""", body):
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

    return {
        "exports": exports,
        "aria_labels": aria_labels,
        "placeholders": placeholders,
        "routes": routes,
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


def verify_plan_contracts(plan, sources: dict[str, str]) -> dict[str, list[str]]:
    """Zero-token static check for exports, ARIA labels, placeholders, routes, single-<Layout>, and API alignment."""
    diagnostics: dict[str, list[str]] = {}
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
            if label not in src:
                missing.append(f'{path}: missing required aria-label="{label}" declared in the plan.')
        for ph in spec["placeholders"]:
            if ph not in src:
                missing.append(f'{path}: missing required placeholder="{ph}" declared in the plan.')
        for route in spec["routes"]:
            if route not in src:
                missing.append(f"{path}: missing required API route '{route}' declared in the plan.")
        if missing:
            diagnostics.setdefault(path, []).extend(missing)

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
        if providers and consumers:
            rendered = {
                name
                for name in providers
                if any(re.search(rf"<\s*{re.escape(name)}(?:\s|/|>)", src) for src in sources.values())
            }
            for name in sorted(providers - rendered):
                diagnostics.setdefault("frontend/src/App.tsx", []).append(
                    f"frontend/src/App.tsx: does not render <{name}> from frontend/src/store.tsx, but "
                    f"{consumers[0]} calls a store hook; the first render throws and the page stays blank. "
                    f"Import {name} and wrap the routed page in it."
                )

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
