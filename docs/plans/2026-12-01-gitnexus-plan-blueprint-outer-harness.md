# GitNexus Engineering Plan

> Task: 在保证 Blueprint 规范匹配精度不下降（并消除修复期回退）的前提下，为 `blueprint/` 编译器设计并落地五层轻量 Outer Harness，系统性降低输入/输出 Token 消耗与修复耗时。
> Evidence verified at commit 9227a6ab3ce69585175927b3b28d65ed12edbe80; GitNexus index fresh at HEAD 9227a6a (no `--pdg` layer present; unstaged worktree edits verified directly from source).
> Evidence provenance schema 2; global dirty digest ad6717c36b35e8fec6693e75df15d4bec0dcf59bf87b0df94e86d812753dea91; cited-path manifest 20 sorted entries; exact generated plan path excluded.

## 1. Objective

在不改变各任务 `blueprint/tasks/<task>/blueprint.md` 高精度业务规约表达力的前提下，吸收 **DeepSeek Harness (`dsh`)、Claude Code、OpenAI Codex CLI、Pi (`pi-mono`) 与 Hermes Agent** 的核心工程机制，在 `blueprint/compiler.py` 外围包裹一层确定性 **Outer Harness**（新增 `blueprint/harness.py` 并精细改造 `blueprint/compiler.py`），达成两个核心目标：

1. **精确度不降反升**：消除修复阶段因 `blueprint.shared[:6000]` 截断、多行 `export interface` 字段丢失、整文件重写误伤已有 ARIA/文案契约、以及前端构建失败掩盖后端 SQLite `seed` 错误导致的失分。
2. **Token 与耗时显著下降**：在相同任务与模型下，通过**三车道 Sacred Prefix Cache**、**TS-AST `.d.ts` 接口投影**、**零 Token 解耦静态/内存库门禁**、**`SEARCH/REPLACE` 局部补丁修复**与**按复杂度分级推理**，将单任务未缓存输入 Token 降低 `40% ~ 60%`、修复阶段输出 Completion Tokens 降低 `75% ~ 90%`。

## 2. Current Behaviour

当前编译主入口 `main.py:57-73` `[verified]` 默认启用 `BlueprintCompiler`：当 `blueprint/compiler.py:71-88` (`match_task`) 匹配到任务蓝图后，由 `Compiler.compile` (`blueprint/compiler.py:570-636`) 执行“拷贝模板 → 按拓扑并行逐文件生成 → `npm install` → 最多 3 轮（24 次调用预算）的 `tsc` + 生产构建冷启动探针修复 → 最优快照恢复” `[verified]`。

结合源码核查与本地实验账单（`outputs/web-github-sheet-contracts-20261127-213916/github/.arc/blueprint-report.json`，总计 `348,850` prompt tokens + `151,831` completion tokens），当前实现存在五个具体的代码级瓶颈：

1. **生成期注入全量依赖源码，重试前缀破坏缓存**（`blueprint/compiler.py:400-416` `[verified]`）：
```python
        for path in section.depends:
            if path not in done:
                continue
            content = done[path]
            if compact or not content.strip() or content == "export {};\n":
                exports = "\n".join(line.strip() for line in content.splitlines() if line.lstrip().startswith("export "))
                content = f"{sections[path].body}\n\nKnown exports:\n{exports[:2000]}"
            dependencies.append(f"--- {path} ---\n{content}")
        context = "\n\n".join(dependencies) or "(none)"
        retry = ("The previous reply was incomplete. Keep the implementation concise and return a complete file. "
                 "Dependency descriptions are contracts for imports.\n\n") if compact else ""
        user = (f"{retry}# Application blueprint (shared context)\n{blueprint.shared}\n\n# File to write: {section.path}\n{section.body}\n\n"
                f"# Dependencies and their contracts\n{context}\n\nWrite {section.path} now.")
```
   - 默认 `compact=False` 时，`done[path]` 将上游依赖的**完整实现代码**原样塞入下游提示词（实测 `routes.ts` 仅输出 156 tokens 却输入 24,523 tokens）`[verified]`；
   - `compact=True` 重试时将 `retry` 拼在 `# Application blueprint` **之前**，直接破坏第 0 字节起的 KV Prefix Cache `[verified]`。

2. **修复期倒置上下文顺序 + 截断共享蓝图 + 单行正则丢失多行接口体**（`blueprint/compiler.py:521-552` `[verified]`）：
```python
        budget = max(0, int(os.getenv("BLUEPRINT_PROMPT_CHARS", "60000"))) - len(REPAIR_RULES)
        user = f"# Problems to fix\n{problem[:min(8000, max(0, budget // 3))]}\n"
        ...
                exports = "\n".join(line.strip() for line in sources[path].splitlines()
                                    if line.lstrip().startswith("export "))[:2000]
        ...
        if room > len(label):
            user += label + blueprint.shared[:min(6000, room - len(label))]
```
   - 动态变化的 `# Problems to fix` 位于开头且 `System` 切换为 `REPAIR_RULES`，导致实测 12 次修复请求中 11 次 `cached_tokens = 0` `[verified]`；
   - `line.lstrip().startswith("export ")` 仅截取 `export interface IssueData {` 首行而丢弃花括号内的全部属性定义，导致依赖方连续 3 轮报 `TS2353/TS2339` 无法收敛 `[verified]`；
   - `blueprint.shared[:6000]` 截断了蓝图后半部分的精确错误消息与 ARIA 契约 `[verified]`。

3. **修复强制整文件重写（`=== FILE ===`）**（`blueprint/compiler.py:245-249, 262-275` `[verified]`）：哪怕只改 1 行类型标注，模型也必须重新输出数千行完整文件（单次高达 `11,533` completion tokens），既昂贵又极易在重写时遗漏蓝图细节 `[inferred]`。
4. **验证时序耦合**（`blueprint/compiler.py:440-477, 582-583` `[verified]`）：`self.install()` 在 `self.generate()` 之后执行，导致生成期无法调用 TypeScript AST；`check_candidate` 调用根 `npm run build`（`blueprint/template/package.json:9` 为 `npm run build -w @arc/frontend && npm run build -w @arc/backend` `[verified]`），前端构建失败直接阻断后端编译与 SQLite `seed` 检查。
5. **全局鉴权错误未熔断**（`blueprint/compiler.py:208, 391-398` `[verified]`）：遇到 `401/403/404` 时，`Model.ask` 虽抛出异常，但被外层 `Compiler.write_file` 的 `except Exception:` 吞掉并写成 `export {};` 空桩，继续跑完所有文件与构建。

## 3. Relevant Architecture

### 3.1 仓库模块边界与打包契约
- **双轨隔离**：`blueprint/` 与 `infrastructure/`（13 阶段编译器）仅在 `main.py:57-79` 汇合 `[verified]`。改造 `blueprint/` 完全不影响 13 阶段回退编译器。
- **上传包自动收录规则**：`scripts/package_agent.py:12-14` `[verified]` 按前缀筛选 `n.startswith(("infrastructure/", "blueprint/")) and n != "blueprint/check.py"`。因此新建 `blueprint/harness.py` 会被自动打入提交 `agent.zip`，而离线校验增强写入 `blueprint/check.py` 则自动排除在上传包之外。
- **模板预置工具链**：`blueprint/template/backend/package.json:9-19` `[verified]` 已内置 `better-sqlite3@12.2.0`、`typescript@5.9.2` 与 `tsx@4.20.5`；`blueprint/template/backend/src/server.ts:10-14` `[verified]` 原生支持 `DATABASE_URL=":memory:"`，无需新增任何第三方 npm 或 Python 依赖即可实现 AST 提取与内存库快检。

### 3.2 主流 Agent Harness 机制在本项目中的工程映射
| 借鉴来源 | 核心机制 | 落地到本项目的具体模块 |
| :--- | :--- | :--- |
| **DeepSeek (`dsh`) & Hermes** | **Sacred Byte-Prefix Caching + 三车道分区** | **Stage 2**：生成与修复统一 `UNIFIED_SYSTEM_RULES + common.md + 完整 blueprint.shared` 头部前缀；动态指令与报错一律置尾；首波 1 文件同步预热缓存 |
| **Pi (`pi-mono`)** | **持久源码与最小契约视图分离** | **Stage 3**：磁盘保存完整源码，但上下文仅投影 TS Compiler AST 提取的 `.d.ts` 完整类型/接口/函数签名 |
| **SWE-agent / Codex Sandboxes** | **毫秒级确定性快检先于重型端到端构建** | **Stage 4**：0 Token 并行执行 `:memory:` SQLite `schema + seed + db.prepare` 预编译校验与蓝图字面量静态核对，前后端构建解耦 |
| **Claude Code & Codex CLI** | **局部手术刀替换 (`Edit` / `apply_patch`)** | **Stage 5**：非空桩文件采用 `=== PATCH ===` (`SEARCH/REPLACE`) 局部补丁，保住未修改行 100% 蓝图精度并削减 85%+ 输出 Token |
| **DeepSeek R1/V3 Hybrid** | **按任务难度路由思考预算 + 重复签名熔断** | **Stage 1 & 5**：`fast`（关思考）/ `standard`（低思考）/ `deep`（单点重复卡壳升级一次后熔断）+ `401/403` 即刻终止 |

## 4. GitNexus Findings

> 注：沙箱内通过 `GITNEXUS_HOME=/tmp/gitnexus-reg node .gitnexus/run.cjs index .` 绑定本仓库既有索引（`981 files, 6920 symbols, 18659 edges`，对应 `HEAD` `9227a6a`）；因沙箱限制访问 `~/.lbdb` FTS 扩展，采用精确符号工具 `context`、`impact` 与 `cypher` 完成图谱核查。

- **主类全貌** — `context("Compiler", file="blueprint/compiler.py")` `[graph]`：
  - 结果摘要：`incoming.imports = [blueprint/check.py, main.py, tests/test_blueprint_submission.py]`，包含 15 个方法（`compile`, `generate`, `write_file`, `write_file_once`, `install`, `typecheck`, `check_candidate`, `relevant`, `repair`, `repair_once`, `source_files`, `snapshot`, `restore`, `stage`, `__init__`）。
- **文件级上游影响** — `impact("blueprint/compiler.py", direction="upstream", depth=3)` `[graph]`：
  - 结果摘要：`"risk": "LOW", "impactedCount": 2, "byDepth": {"1": ["File:blueprint/check.py", "File:main.py"]}`（另由 `context` 确认未跟踪单测 `tests/test_blueprint_submission.py` 直接导入该模块 `[verified]`）。
- **核心入口方法影响** — `impact("Method:blueprint/compiler.py:Compiler.compile#0", direction="upstream", depth=3)` `[graph]`：
  - 结果摘要：`"risk": "LOW", "byDepth": {"1": ["Function:main.py:main"], "2": ["File:main.py"]}`。保持 `Compiler(requirement_dir, output).compile() -> int` 签名不变即可对 `main.py` 零破坏。
- **模型调用层影响** — `impact("Method:blueprint/compiler.py:Model.ask#5", direction="upstream", depth=3)` `[graph]`：
  - 结果摘要：`"risk": "LOW", "byDepth": {"1": ["Compiler.repair_once", "Compiler.write_file_once"], "2": ["Compiler.repair", "Compiler.write_file"], "3": ["Compiler.compile", "Compiler.generate"]}`。所有 LLM 请求均收敛于 `Model.ask` 单一窄腰接口（与 Hermes "Narrow Waist" 架构完全吻合），在此处加分级推理与缓存遥测可覆盖 100% 调用。
- **修复定位器影响** — `context("repair_targets", file="blueprint/compiler.py")` `[graph]`：
  - 结果摘要：`incoming.calls = [Compiler.compile, BlueprintSubmissionTest.test_missing_export_targets_provider_before_consumer]`。扩展其可选参数时需保持现有 `(blueprint, errors, problem, stubs)` 位置参数向后兼容，确保现有单测直接通过。
- **打包器影响** — `impact("Function:scripts/package_agent.py:package", direction="upstream", depth=3)` `[graph]`：
  - 结果摘要：`"risk": "LOW", "impactedCount": 1`（CLI 入口与 `test_archive_only_contains_runtime_files_from_revision` 单测调用）。

## 5. Statement-Level PDG Findings

通过 `cypher("MATCH (b:BasicBlock) WHERE b.filePath = 'blueprint/compiler.py' RETURN count(b)")` 核查，当前索引返回 `COUNT(b._ID) = 0`（仓库未构建 `--pdg` 语句级控制/数据流层）`[graph]`。由于当前工作树在 `blueprint/compiler.py` 等文件上存在未暂存修改，为避免在规划期用混合工作树覆盖 `HEAD` 索引，本次跳过 `analyze --index-only --pdg`，所有控制流守卫与状态变更约束均已通过 `blueprint/compiler.py` 全文精确源码阅读（`[verified]`）完成核实。若后续在干净提交上需要语句级图查询，可执行 `node .gitnexus/run.cjs analyze --index-only --pdg`。

## 6. Proposed Changes

所有改动聚焦于 **新建 `blueprint/harness.py`**（承载全部可独立单测的纯函数/AST/SQLite/Patch 原语）与 **精准改造 `blueprint/compiler.py`、`blueprint/check.py`、`main.py`**。以下逐阶段给出精确到函数签名、提示词结构与改动行位置的实施细则：

---

### 阶段一（Stage 1 / P0-A）：全局致命错误熔断与混合推理分级路由

- **涉及文件与符号**：
  - 新建 `blueprint/harness.py`：`FatalProviderError`、`classify_reasoning_tier(path: str, body: str, *, phase: str, repeat_count: int = 0, compact: bool = False) -> str`
  - 修改 `blueprint/compiler.py`：`Model.ask` (`187-236`)、`Compiler.write_file` (`381-398`)、`Compiler.repair` (`508-514`)
  - 修改 `main.py`：`main` (`64-72`)
- **应该怎么改（具体实施指南）**：
  1. **定义 `FatalProviderError` 与熔断规则**：
     - 在 `blueprint/harness.py` 定义 `class FatalProviderError(RuntimeError): pass`。
     - 在 `blueprint/compiler.py:Model.ask`（第 `208` 行附近）：当 `status_code in {401, 403, 404}` 时，记录请求错误日志后直接 `raise FatalProviderError(f"Provider rejected model {self.name} ({status_code}): {error}") from error`；同时统计连续网络失败次数，若在 `self.usage["calls"] == 0`（尚未有任何一笔成功调用）时连续 3 次请求全部超时/连接失败，同样抛出 `FatalProviderError`，防止无网或错误 `base_url` 空转。
     - 在 `Compiler.write_file`（第 `391` 行 `except Exception` 之前）和 `Compiler.repair`（第 `511` 行 `except Exception` 之前）各加一行：`except FatalProviderError: raise`。
     - 在 `main.py:66` 增加 `except FatalProviderError as error: print(f"Blueprint fatal provider error: {error}", file=sys.stderr, flush=True); raise SystemExit(1)`，避免无意义的 `salvage(args.output_dir)`。
  2. **实现三档混合思考路由（`classify_reasoning_tier` + `Model.ask` 扩展）**：
     - 在 `blueprint/harness.py` 实现分级函数：
       ```python
       def classify_reasoning_tier(path: str, body: str, *, phase: str, repeat_count: int = 0, compact: bool = False) -> str:
           if compact:
               return "fast"  # 截断重试必须关掉思考链，把全部 max_completion_tokens 留给代码正文
           if phase == "repair":
               return "deep" if repeat_count >= 1 else "fast"  # 首轮补丁快修关思考，重复卡壳才开深度思考
           if path.endswith((".sql", ".css")) or path in {"frontend/src/api.ts", "backend/src/routes.ts"} and len(body) < 500:
               return "fast"
           return "standard"
       ```
     - 在 `Model.ask(self, system: str, user: str, *, phase: str, target: str, compact: bool = False, tier: str | None = None)` 中：
       - 若 `tier is None`：保持原有逻辑（`compact=True` 为 `"none"`，否则为 `self.reasoning`），确保现有单测 100% 原样通过；
       - 若传入 `tier`：`"fast"` 映射为 `reasoning = "none"`（DeepSeek 下发送 `extra_body={"thinking": {"type": "disabled"}}`）；`"standard"` 映射为 `self.reasoning`（默认 `"low"`）；`"deep"` 映射为 `"medium"`（DeepSeek 下发送 `extra_body={"thinking": {"type": "enabled"}}` + `reasoning_effort="medium"`）。

---

### 阶段二（Stage 2 / P0-B）：三车道 Sacred Prefix Cache 架构 + 单文件预热 + `install()` 并行前移

- **涉及文件与符号**：
  - 新建 `blueprint/harness.py`：`UNIFIED_SYSTEM_RULES`、`GEN_FOOTER`、`PATCH_FOOTER`、`FULL_REPAIR_FOOTER`、`build_generation_prompt(...)`、`build_repair_prompt(...)`
  - 修改 `blueprint/compiler.py`：`FILE_RULES` / `REPAIR_RULES` (`239-249`)、`Compiler.compile` (`580-585`)、`Compiler.generate` (`366-380`)、`Compiler.write_file_once` (`400-420`)、`Compiler.repair_once` (`515-560`)
- **应该怎么改（具体实施指南）**：
  1. **合并 System 提示词，消除生成与修复的第 0 段差异**：
     - 在 `blueprint/harness.py` 定义 `UNIFIED_SYSTEM_RULES`（提炼自现有 `FILE_RULES` 与 `REPAIR_RULES` 的公共不变契约：严格 TS、NodeNext 后端 `.js` 导入 / 前端无后缀、仅限预装库、严格对齐 Blueprint 的名称/ARIA/路由/API、禁止编辑 `TEMPLATE_OWNED`），而在 `blueprint/compiler.py` 令 `FILE_RULES = REPAIR_RULES = UNIFIED_SYSTEM_RULES` 以兼容外部导入。
     - 将“返回单个代码块”或“返回 `=== PATCH ===` / `=== FILE ===`”的格式要求移入 User 消息最末尾的 `GEN_FOOTER` / `PATCH_FOOTER` / `FULL_REPAIR_FOOTER`。
  2. **锁定 User 消息三车道顺序**：
     - **Lane 1（字节级恒定前缀）**：`f"# Application blueprint (shared context)\n{blueprint.shared}\n\n"`。
       - 在 `build_generation_prompt` 中：**删掉**原本拼在头部的 `f"{retry}# Application blueprint..."`，将 `retry` 警告移至 Lane 3 末尾！
       - 在 `build_repair_prompt` 中：**删掉**原本把 `# Problems to fix` 放开头、`blueprint.shared[:6000]` 放末尾的反缓存写法！改为：当 `budget >= len(lane1) + 2500`（默认将 `BLUEPRINT_PROMPT_CHARS` 提升至 `90000`，因缓存命中部分仅按 ~10% 计费）时，头部 **100% 完整放置 `lane1`**，随后在剩余 `budget` 内依次装入 `## Editable file`、只读依赖 `.d.ts` 契约与 `# Problems to fix`；仅当 `budget < len(lane1) + 2500`（例如单测显式设置 `BLUEPRINT_PROMPT_CHARS="1200"`）时，才回退到紧凑裁剪模式以严格满足 `len(system) + len(user) <= budget` 单测不变量！
  3. **`install()` 与首文件缓存预热并行化**：
     - 修改 `Compiler.compile`（第 `581-584` 行）与 `Compiler.generate`（第 `366-380` 行）：
       ```python
       shutil.copytree(TEMPLATE, self.output, dirs_exist_ok=True)
       # 启动后台线程执行 npm install，同时主线程用第 1 个零依赖文件（优先 schema.sql）预热服务端 Prefix Cache
       install_error: list[Exception] = []
       installer = threading.Thread(target=lambda: self._install_into(install_error), daemon=True)
       installer.start()
       warmup_done = self.warmup_first_section(blueprint)  # 同步生成 1 个文件建立 KV 缓存
       installer.join()
       if install_error:
           raise install_error[0]
       self.generate(blueprint, initial_done=warmup_done)  # 此时 node_modules 已就绪，6 线程全部命中缓存且可用 TS AST！
       ```

---

### 阶段三（Stage 3 / P0-C）：基于 TypeScript AST 的 `.d.ts` 契约投影与 Tier-0 规则自愈

- **涉及文件与符号**：
  - 新建 `blueprint/harness.py`：`TS_CONTRACT_SCRIPT`、`extract_ts_contracts_batch(output: Path, files: dict[str, str]) -> dict[str, str]`、`extract_ts_contract_py(content: str) -> str`、`autofix_generated_source(path: str, content: str, known_paths: set[str]) -> str`
  - 修改 `blueprint/compiler.py`：`Compiler.generate` (`370-380`)、`Compiler.write_file_once` (`400-420`)、`Compiler.repair_once` (`538-548`)
- **应该怎么改（具体实施指南）**：
  1. **每波批量 Node TS-AST 契约提取（`extract_ts_contracts_batch`）**：
     - 在 `blueprint/harness.py` 内置一段 30 行 Node 脚本，调用 `require('typescript')`：对传入的 `{path: source}` JSON 字典，通过 `ts.createSourceFile` 遍历顶层语句（`sourceFile.statements`），筛选带 `ExportKeyword` 修饰符的节点或 `ExportDeclaration` / `ExportAssignment`：
       - 若为 `InterfaceDeclaration`、`TypeAliasDeclaration`、`EnumDeclaration`：直接切片保留完整源码文本（包含多行字段！）；
       - 若为 `FunctionDeclaration`：切片从 `node.getStart()` 到 `node.body.getStart()` 之前并补 `;`（保留完整泛型、参数名、类型与返回类型，剥离整个函数体！）；
       - 若为 `VariableStatement`：对每个 `declaration` 输出 `export const <name>: <type>;`（无显式类型时保留右侧字面量头部至多 120 字符，如 `COOKIE = "rail_session"`）。
     - **纯 Python 平衡括号回退（`extract_ts_contract_py`）**：当 `node_modules/typescript` 不存在（离线单测）时，用字符级状态机跟踪 `{}`、`()`、`[]` 深度与字符串字面量，完整截取 `export interface ... { ... }` 与 `export function ...(...)` 签名。
     - **接入点**：在 `Compiler.generate` 每一波 `pool.map` 完成后，主线程调用一次 `contracts.update(extract_ts_contracts_batch(self.output, new_ts_files))`（无线程竞争，每波仅启动 1 次 Node 进程 `< 50ms`）。在 `write_file_once` 和 `repair_once` 中，对所有 `.ts/.tsx` 依赖统一传入 `f"{sections[dep].body}\n\nExported contracts:\n{contracts[dep]}"`（对 `.sql` 依赖仍传完整建表语句）。
  2. **Tier-0 零成本代码自愈与生成期语法门禁**：
     - 在 `autofix_generated_source(path, content, known_paths)` 中：
       - 若 `path.startswith("backend/src/") and path.endswith(".ts")`：用正则匹配 `((?:from|import)\s*\(?['"])(\.\.?/[^'"]+)(['"]\)?)`，当相对路径不含扩展名（或以 `.ts` 结尾）且解析后的目标在 `known_paths` 或 `TEMPLATE_OWNED` 中存在 `.ts` 文件时，自动将后缀规范化为 `.js`。
       - 若 `path.startswith("frontend/src/")`：将相对导入末尾误写的 `.tsx` / `.ts` 后缀剥离。
     - 在 `write_file_once` 拿到代码并执行 `autofix_generated_source` 后，落盘前调用 `if invalid_typescript(self.output, {section.path: content}): raise IncompleteReply("typescript syntax error")`，使坏语法文件当场走一次 `compact=True` 重试而非带病进入后续轮次。

---

### 阶段四（Stage 4 / P1-A）：零 Token 前后端解耦快检门禁与蓝图契约字面量核对

- **涉及文件与符号**：
  - 新建 `blueprint/harness.py`：`SQLITE_GATE_SCRIPT`、`verify_sqlite_and_sql(output: Path) -> dict[str, list[str]]`、`verify_blueprint_contracts(blueprint: Blueprint, sources: dict[str, str]) -> dict[str, list[str]]`
  - 修改 `blueprint/compiler.py`：`Compiler.check_candidate` (`438-485`)、`repair_targets` (`278-325`)、`Compiler.compile` (`593-625`)
  - 修改 `blueprint/check.py`：`main` (`25-56`)
- **应该怎么改（具体实施指南）**：
  1. **内存 SQLite + 静态 SQL 预编译快检（`verify_sqlite_and_sql`）**：
     - 在 `blueprint/harness.py` 编写 Node 脚本（在 `cwd=output / "backend"` 下运行，直接复用 `better-sqlite3` 与 `typescript`）：
       1. `const db = new Database(":memory:"); db.pragma("foreign_keys = ON");`
       2. 读取并 `db.exec` `src/schema.sql` —— 若抛错，归因到 `backend/src/schema.sql`；
       3. 用 `typescript` AST 遍历 `backend/src/*.ts` 中所有 `CallExpression`：凡形如 `*.prepare(<StringLiteral | NoSubstitutionTemplateLiteral>)` 的纯静态 SQL 字符串，调用 `db.prepare(sqlText)`（只编译查询计划、不执行写入，毫秒级抓出所有拼错的表名/列名，如 `no such column: parent`！）；
       4. 若后端 `dist/seed.js` 已构建生成，动态 `await import("./dist/seed.js")` 并在事务中执行 `seed(db)`（连跑两次顺便验证幂等性！），捕获运行时异常归因到 `backend/src/seed.ts`。
  2. **零 Token 蓝图硬契约核对器（`verify_blueprint_contracts`）**：
     - 仅扫描每个 `Section.body` 明确写给该文件的确定性符号：
       - 代码块中顶层声明的 `export (?:async\s+)?function\s+([A-Za-z_]\w*)` 与 `export const\s+([A-Za-z_]\w*)` → 检查目标文件导出契约中是否包含该标识符；
       - 正文中显式双引号/反引号声明的 `aria-label="([^"$`{]+)"`、`placeholder="([^"$`{]+)"` → 检查目标文件源码是否包含该精确字符串。
     - 先在 `blueprint/check.py` 中对 `reference/<task>` 全量运行此函数，确保在全部参考实现上**零误报**。
  3. **前后端构建解耦（改造 `Compiler.check_candidate` 与 `repair_targets`）**：
     - 将 `check_candidate` 中的 `npm run build` 拆分为分别调用 `npm run build -w @arc/backend` 与 `npm run build -w @arc/frontend`：
       - 若后端构建成功但前端构建失败：依然执行一次后端冷启动探针（测试 `/api/health` 与 `seed` 日志），若发现后端启动或 `seed` 报错，将其与前端构建报错拼接一同返回（`rank` 仍为 `0`），使第 0 轮同时修好前端组件与后端数据库！
     - 为 `repair_targets` 增加可选参数 `extra_diagnostics: dict[str, list[str]] | None = None`，将 `verify_sqlite_and_sql` 与 `verify_blueprint_contracts` 产出的按文件诊断并入 `diagnostics` 字典参与拓扑排序。

---

### 阶段五（Stage 5 / P1-B）：`SEARCH/REPLACE` 局部补丁修复协议与单文件故障熔断

- **涉及文件与符号**：
  - 新建 `blueprint/harness.py`：`apply_repair_reply(reply: str, editable: dict[str, str], known_paths: set[str]) -> tuple[dict[str, str], list[str]]`、`normalize_failure_signature(text: str) -> str`
  - 修改 `blueprint/compiler.py`：`Compiler.repair` (`508-514`)、`Compiler.repair_once` (`515-560`)、`Compiler.compile` (`590-635`)
- **应该怎么改（具体实施指南）**：
  1. **实现 `=== PATCH: <path> ===` 局部补丁协议与三级容错匹配**：
     - 当目标文件 `only` 不在 `stubs` 中、当前源码行数 `> 60` 且 `force_full_file=False` 时，`build_repair_prompt` 使用 `PATCH_FOOTER`：要求模型只输出 1 到多个局部替换块：
       ```text
       === PATCH: backend/src/routes-issues.ts ===
       <<<<<<< SEARCH
       const data: IssueData = { title: row.title };
       =======
       const data: IssueData = { id: row.id, labels: [], milestone: null, assignees: [], timeline: [] };
       >>>>>>> REPLACE
       ```
     - `apply_repair_reply` 同时识别 `=== PATCH: <path> ===`（按块依次应用 `<<<<<<< SEARCH ... ======= ... >>>>>>> REPLACE`）与 `=== FILE: <path> ===`（整文件兜底）：
       - 对每个 Hunk 依次尝试：① 精确唯一子串匹配（`count == 1`）；② 按行 `rstrip()` 唯一匹配；③ 剥离首尾空行并按最小公共缩进对齐后唯一匹配。
       - 任何 Hunk 未找到或匹配多于 1 处则拒绝该文件的本次补丁（返回未修改原因供日志记录），绝不写入半成品；匹配成功后调用 `autofix_generated_source` + `invalid_typescript` 校验语法。
  2. **单文件故障签名升级与止损状态机**：
     - 在 `Compiler.compile` 修复循环外初始化 `target_attempts: dict[tuple[str, str], int] = {}`（键为 `(target_path, normalize_failure_signature(evidence))`）：
       - `count == 0`（首次遇到该报错）：调用 `self.repair(..., tier="fast", force_full_file=False)`；
       - `count == 1`（同一文件同一报错第 2 次出现）：自动升级调用 `self.repair(..., tier="deep", force_full_file=not last_changed)`（开启深度思考，若上次补丁未能应用则允许整文件重写一次）；
       - `count >= 2`（同一文件同一报错已修 2 次仍未动）：记录 `self.stage("repair-target-stalled", file=target)` 并直接 `continue` 跳过该文件，保护剩余 `repair_budget` 不被死循环耗尽！

## 7. Implementation Sequence

每一步均可独立运行测试并保持代码树可工作，按严格依赖顺序推进：

1. **Step 1 — 创建 `blueprint/harness.py` 基础骨架与 Stage 1 错误熔断 / 分级路由**：
   - 实现 `FatalProviderError`、`UNIFIED_SYSTEM_RULES`、`classify_reasoning_tier`；
   - 在 `blueprint/compiler.py` (`Model.ask`, `Compiler.write_file`, `Compiler.repair`) 与 `main.py` 中接入 `FatalProviderError` 快速失败与 `tier` 参数（默认保持向后兼容）。
2. **Step 2 — 在 `blueprint/harness.py` 实现 Stage 2 三车道提示词组装器与缓存预热**：
   - 实现 `build_generation_prompt` 与 `build_repair_prompt`（锁死 Lane 1 前缀，处理极端小预算回退）；
   - 在 `Compiler.compile` 中将 `self.install()` 与首个零依赖文件（如 `schema.sql`）并行执行，完成冷启动缓存预热与 `node_modules` 前置准备。
3. **Step 3 — 实现 Stage 3 TS-AST `.d.ts` 批量提取器、Python 回退提取器与 Tier-0 自动修复**：
   - 在 `blueprint/harness.py` 中实现 `extract_ts_contracts_batch`（Node `typescript` AST 打印器 + `extract_ts_contract_py` 括号平衡回退）与 `autofix_generated_source`（后端 `.js` 导入补全）；
   - 在 `Compiler.generate`、`Compiler.write_file_once` 与 `Compiler.repair_once` 中替换原有的全量源码拼接和 `startswith("export ")` 单行过滤，并在生成落盘前启用 `invalid_typescript` 校验。
4. **Step 4 — 实现 Stage 4 零 Token 内存 SQLite 预检、蓝图契约核对与前后端解耦探针**：
   - 在 `blueprint/harness.py` 中实现 `verify_sqlite_and_sql` 与 `verify_blueprint_contracts`；
   - 更新 `blueprint/check.py`，在全部 `reference/` 任务上运行静态核对，调优提取规则直至 `reference/` 误报严格为 0；
   - 改造 `Compiler.check_candidate` 与 `repair_targets`，实现前后端构建解耦与第 0 轮数据库/契约诊断直通。
5. **Step 5 — 实现 Stage 5 `SEARCH/REPLACE` 局部补丁引擎与单文件故障熔断**：
   - 在 `blueprint/harness.py` 中实现 `apply_repair_reply` 与 `normalize_failure_signature`；
   - 在 `Compiler.repair_once` 与 `Compiler.compile` 中接入局部补丁模式与单文件 `fast -> deep -> skip` 升级熔断状态机，丰富 `.arc/blueprint-report.json` 遥测字段。
6. **Step 6 — 补齐离线单元测试套件**：
   - 新建 `tests/test_blueprint_harness.py` 覆盖全部 5 层机制；更新 `tests/test_blueprint_submission.py` 适配新提示词结构并确保既有回归断言 100% 通过。
7. **Step 7 — 小任务与大任务 A/B 实测对比及打包边界校验**：
   - 先用小任务（`keep` 或 `bookstack`）跑通完整生成 + 独立评估副本 `scripts/run_official_tests.py`，核查 `cached_tokens` 命中率、补丁应用率与用例通过数；
   - 再在大任务（`12306` 或 `ctrip`）上对比改造前后总 Token、修复轮次与通过率；最后校验 `scripts/package_agent.py` 产物清单。

## 8. Test Strategy

### 8.1 新增测试文件：`tests/test_blueprint_harness.py`
全部为纯离线、零 API 消耗的确定性单元测试（Mock 模型客户端，真实调用本地 Node `typescript` 与 `better-sqlite3`）：
- `test_lane1_prefix_is_byte_identical_across_generation_retry_and_repair`：给定同一 `Blueprint`，断言普通生成、`compact=True` 重试、局部补丁修复、整文件修复四类调用生成的 `system` 完全相等，且 `user` 的前 `len("# Application blueprint (shared context)\n" + bp.shared)` 个字符字节级 100% 一致。
- `test_ts_contract_extractor_preserves_multiline_interfaces_and_strips_bodies`：输入含多行 `export interface IssueData { id: number; labels: string[]; }` 与 50 行函数体的 TS 源码，断言 Node AST 提取器与 Python 回退提取器均完整保留 `labels: string[]` 等全部属性，且不包含函数内部实现语句。
- `test_autofix_rewrites_backend_relative_imports_to_js_only`：断言 `backend/src/routes.ts` 中的 `import { seed } from "./seed"` 自动修正为 `"./seed.js"`，而 `"express"`、`"node:crypto"` 及 `frontend/src/App.tsx` 中的 `"./components"` 保持不变。
- `test_search_replace_patch_handles_exact_and_whitespace_variants_safely`：测试单 hunk、多 hunk、行尾空格差异匹配成功且文件其余 200 行零变动；重复歧义匹配块或产生 TS 语法错误的补丁被安全拒绝且原文件不被篡改。
- `test_sqlite_memory_gate_catches_bad_column_when_frontend_is_broken`：构造前端含语法错误但后端含 `schema.sql` 与引用不存在列名 `parent` 的 `seed.ts` / `routes.ts`，断言 `verify_sqlite_and_sql` 直接返回指向问题文件的精确 SQLite 报错。
- `test_blueprint_contract_linter_flags_missing_aria_and_exports_with_zero_false_positives`：断言漏写 `section.body` 中声明的 `aria-label="BookStack home"` 或导出函数时被检出，且对 `reference/bookstack` 等参考实现返回空字典。
- `test_fatal_provider_error_aborts_immediately_without_writing_stubs`：模拟 `Model.ask` 收到 `status_code=403`，断言 `Compiler.compile` 立即抛出 `FatalProviderError`，输出目录不产生 `export {};` 桩文件。

### 8.2 更新现有测试：`tests/test_blueprint_submission.py`
- 保留全部既有测试场景（截断响应拒绝、重试不写半截文件、缺失导出优先定位提供者、单目标无改动继续修复下一目标、打包白名单、`BLUEPRINT_PROMPT_CHARS` 硬上限、语法错误拒绝写入、修复劣化回滚至可启动版本、冷启动区分 `seed-failed` 与 `ready`）`[verified]`。
- 适配点：`test_repair_prompt_has_a_hard_character_cap_and_only_edits_target`（第 `112-129` 行）中保持 `REPAIR_RULES = UNIFIED_SYSTEM_RULES` 导出兼容，验证在小预算 `1200` 与默认大预算下均受上限约束且只允许修改 `editable` 目标文件。

### 8.3 验证命令（均已在仓库中核实存在）
```bash
# 1. 运行 Blueprint 提交与 Harness 全部离线单元测试
uv run python -B -m unittest discover -s tests -p "test_blueprint_*.py" -v

# 2. 运行官方套件评估器单元测试
uv run python -B -m unittest discover -s tests -p "test_official_suite.py" -v

# 3. 运行离线蓝图结构、测试名称覆盖与 Reference 契约零误报核查
uv run python blueprint/check.py

# 4. 单任务本地生成与隔离副本验收评分（需有效 .env 模型凭据）
uv run main.py ../benchmark/web/arc-bench-web--bookstack --output-dir outputs/ab-harness-bookstack
cp -R outputs/ab-harness-bookstack outputs/ab-harness-bookstack-eval
uv run scripts/run_official_tests.py outputs/ab-harness-bookstack-eval --task arc-bench-web--bookstack --suite input/official/arc-bench-web--bookstack.tests.json --expected-count 35
```

## 9. Risk and Impact Analysis

### 9.1 直接依赖（`d=1` Dependents）逐项影响核对
| 被修改目标 | `d=1` 直接依赖方（来自 GitNexus `impact`/`context`） | 兼容性保障措施 |
| :--- | :--- | :--- |
| `blueprint/compiler.py` 模块导出 | `main.py`、`blueprint/check.py`、`tests/test_blueprint_submission.py` | 保留 `Compiler`、`Blueprint`、`Section`、`Model`、`IncompleteReply`、`REPAIR_RULES`、`TEMPLATE_OWNED`、`TASKS`、`match_task`、`parse_blueprint`、`extract_code`、`repair_targets`、`describe_environment`、`salvage`、`record_inputs` 全部符号名与兼容签名 |
| `Compiler.compile` | `main.py:65` (`blueprint.compile()`) | 返回值契约保持 `int`（`0` 可评估，`1` 不可构建，`-1` 未匹配），`FatalProviderError` 由 `main.py` 显式快速退出 |
| `Model.ask` | `Compiler.write_file_once`、`Compiler.repair_once`、`BlueprintSubmissionTest` | 新增 `tier: str | None = None` 为可选关键字参数，旧调用方式 `model.ask(system, user, phase=..., target=..., compact=...)` 行为 100% 兼容 |
| `repair_targets` | `Compiler.compile`、`BlueprintSubmissionTest.test_missing_export_targets_provider_before_consumer` | 新增 `extra_diagnostics: dict[str, list[str]] | None = None` 默认 `None`，原 4 参数调用结果完全不变 |

### 9.2 性能、并发与平台兼容性风险
1. **并发线程安全（Concurrency）**：`Compiler.generate` 使用 `ThreadPoolExecutor(max_workers=6)` `[verified]`。采用“每波 `pool.map` 结束后在主线程统一调用一次 `extract_ts_contracts_batch` 更新只读契约字典”的模式，既消除了多线程共享可变状态锁竞争，又将 Node 子进程启动次数从 `O(边数)` 降为 `O(拓扑层数)`（每任务仅 3~5 次）。
2. **蓝图静态契约误报风险**：若 `section.body` 中包含示意性伪代码，过宽提取会产生假阳性修复。因此 `verify_blueprint_contracts` 仅核对顶层 `export` 标识符与带引号的精确 `aria-label` / `placeholder`，并在 Step 4 强制以 8 套 `reference/` 实现 0 误报作为准入门槛。
3. **跨平台与沙箱打包兼容**：`node -e` 脚本仅使用 Node 标准库与模板自带的 `typescript` / `better-sqlite3`，不依赖 POSIX 专属 shell 管道，兼容 macOS、Linux 与 Windows。

## 10. Files Expected to Change

| File | Symbols | Reason |
| ---- | ------- | ------ |
| `blueprint/harness.py` *(新建)* | `FatalProviderError`, `UNIFIED_SYSTEM_RULES`, `classify_reasoning_tier`, `build_generation_prompt`, `build_repair_prompt`, `extract_ts_contracts_batch`, `extract_ts_contract_py`, `autofix_generated_source`, `verify_sqlite_and_sql`, `verify_blueprint_contracts`, `apply_repair_reply`, `normalize_failure_signature` | 集中实现五层 Outer Harness 全部核心原语，保持高内聚与纯离线可测性，并由 `package_agent.py` 自动纳入提交包 |
| `blueprint/compiler.py` | `Model.ask`, `REPAIR_RULES`, `repair_targets`, `Compiler.generate`, `Compiler.write_file`, `Compiler.write_file_once`, `Compiler.check_candidate`, `Compiler.repair`, `Compiler.repair_once`, `Compiler.compile` | 接入三车道缓存提示词、单文件预热、`install()` 并行前移、每波批量 `.d.ts` 契约投影、前后端解耦快检、局部 Patch 修复与单文件签名升级熔断 |
| `blueprint/check.py` | `main` | 增加 `verify_blueprint_contracts` 对各任务 `blueprint.md` 与 `reference/<task>` 的离线一致性校验 |
| `main.py` | `main` | 捕获 `FatalProviderError` 时直接快速失败退出，跳过无意义的 `salvage` 构建 |
| `tests/test_blueprint_harness.py` *(新建)* | `BlueprintHarnessTest` | 覆盖五层 Harness 的缓存前缀不变性、TS AST 提取、局部补丁、内存 SQLite 门禁、蓝图字面量核对与 403 熔断测试 |
| `tests/test_blueprint_submission.py` | `BlueprintSubmissionTest` | 对齐统一系统规则常量并新增补丁模式及单文件熔断回归验证 |

## 11. Reusable Implementation Context

```json
{
  "implementation_context": {
    "task_summary": "在不降低 Blueprint 契约匹配精度的前提下，为 blueprint/ 编译器构建五层轻量 Outer Harness（三车道 Prefix Cache、TS-AST .d.ts 契约投影、零 Token 内存 SQLite/蓝图字面量解耦快检、局部 SEARCH/REPLACE 补丁修复、分级推理与全局错误熔断），降低输入/输出 Token 与修复耗时。",
    "acceptance_criteria": [
      "生成与修复共用字节级一致的 Lane 1 前缀（UNIFIED_SYSTEM_RULES + common.md + 完整 blueprint.shared），修复阶段不再截断 blueprint.shared[:6000]，单任务冷启动通过 1 文件预热提升缓存命中率",
      "通过 Node TypeScript AST（含纯 Python 平衡括号回退）按波次提取上游依赖的完整导出类型/接口/函数签名（.d.ts 视图），替代生成阶段的全量实现源码注入与修复阶段残缺的 startswith('export ') 单行过滤",
      "新增零 Token 前后端解耦门禁：Round 0 在 :memory: SQLite 上校验 schema.sql、seed.ts 与所有静态 db.prepare SQL 语句，并静态核对 blueprint.md 声明的导出名、路由与 ARIA 字面量，前端构建失败不阻塞后端诊断",
      "非空桩且超过 60 行的文件在修复阶段默认采用 === PATCH: <path> === 的 SEARCH/REPLACE 局部补丁协议，仅空桩或极短文件采用整文件重写，通过 invalid_typescript 语法门禁后落盘",
      "Model.ask 对 401/403/404 及连续鉴权失败抛出 FatalProviderError 立即终止整轮运行（禁止批量写空桩），并支持 fast/standard/deep 三档推理强度按文件复杂度与重复故障签名逐级升级",
      "scripts/package_agent.py 打包的 agent.zip 自动包含 blueprint/harness.py 且继续排除 blueprint/check.py、官方测试套件与本地密钥；全部离线单元测试通过"
    ],
    "evidence_provenance": {
      "schema_version": 2,
      "head_commit": "9227a6ab3ce69585175927b3b28d65ed12edbe80",
      "generated_plan_path": "docs/plans/2026-12-01-gitnexus-plan-blueprint-outer-harness.md",
      "global_dirty_digest": {
        "algorithm": "sha256",
        "canonicalization": "gitnexus-evidence-provenance-v2 NUL-framed UTF-8 records",
        "value": "ad6717c36b35e8fec6693e75df15d4bec0dcf59bf87b0df94e86d812753dea91"
      },
      "cited_path_manifest": [
        {
          "path": "blueprint/check.py",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "unstaged",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:0da48a0bdf69e0c9bad1ac38c2b718c3a5152cccc4bdd94e51201abe958924e7",
          "index_digest": "sha256:0da48a0bdf69e0c9bad1ac38c2b718c3a5152cccc4bdd94e51201abe958924e7",
          "worktree_digest": "sha256:f44592c513212881dd3483b8e1ceb648cfdd1bccebb6d294a6428c2ed259ba86",
          "untracked_digest": "absent"
        },
        {
          "path": "blueprint/common.md",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "unstaged",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:209c49d7a63aaf08146eaef1f294ad17709d2674cf0661beb22efccbbf6b3c2c",
          "index_digest": "sha256:209c49d7a63aaf08146eaef1f294ad17709d2674cf0661beb22efccbbf6b3c2c",
          "worktree_digest": "sha256:c2bf5776ecc0315d7ecc12e378c142f795bd9fb461c783439e9fa1057b3734f3",
          "untracked_digest": "absent"
        },
        {
          "path": "blueprint/compiler.py",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "unstaged",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:ba2e792357c8768f0dedcda523172b8ba21124885c999dadeea59f7b1c8aa6e8",
          "index_digest": "sha256:ba2e792357c8768f0dedcda523172b8ba21124885c999dadeea59f7b1c8aa6e8",
          "worktree_digest": "sha256:09dd6717635417982a4ada838de884bf1976db7141891644efcf689cd9a5aeef",
          "untracked_digest": "absent"
        },
        {
          "path": "blueprint/harness.py",
          "object_kind": {
            "head": "absent",
            "index": "absent",
            "worktree": "absent",
            "untracked": "absent"
          },
          "state": "absent",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "absent",
          "index_digest": "absent",
          "worktree_digest": "absent",
          "untracked_digest": "absent"
        },
        {
          "path": "blueprint/tasks/12306/blueprint.md",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "clean",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:d4c9d2595d2584d8782421ac7e58f9557d866425c95b2f523908535f114ee528",
          "index_digest": "sha256:d4c9d2595d2584d8782421ac7e58f9557d866425c95b2f523908535f114ee528",
          "worktree_digest": "sha256:d4c9d2595d2584d8782421ac7e58f9557d866425c95b2f523908535f114ee528",
          "untracked_digest": "absent"
        },
        {
          "path": "blueprint/tasks/bookstack/blueprint.md",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "clean",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:90c27f56efc60e8f1c5bee70cad52517bb782326c639232334e2e653e6334dba",
          "index_digest": "sha256:90c27f56efc60e8f1c5bee70cad52517bb782326c639232334e2e653e6334dba",
          "worktree_digest": "sha256:90c27f56efc60e8f1c5bee70cad52517bb782326c639232334e2e653e6334dba",
          "untracked_digest": "absent"
        },
        {
          "path": "blueprint/template/backend/package.json",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "clean",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:d75c401ab797e6f8ca39ab99a7ce94a187949ff6d33ef5a26ea037ea2ffe93d2",
          "index_digest": "sha256:d75c401ab797e6f8ca39ab99a7ce94a187949ff6d33ef5a26ea037ea2ffe93d2",
          "worktree_digest": "sha256:d75c401ab797e6f8ca39ab99a7ce94a187949ff6d33ef5a26ea037ea2ffe93d2",
          "untracked_digest": "absent"
        },
        {
          "path": "blueprint/template/backend/src/server.ts",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "unstaged",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:7f0af28a66b38ca9a955aa8fc2f08524a0eea6af56657a6ce9b6388b7715c920",
          "index_digest": "sha256:7f0af28a66b38ca9a955aa8fc2f08524a0eea6af56657a6ce9b6388b7715c920",
          "worktree_digest": "sha256:ee67abd7a46ee491649b206347e942e65d6cca3766e6c89a9281d00a409b9636",
          "untracked_digest": "absent"
        },
        {
          "path": "blueprint/template/frontend/package.json",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "clean",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:61ed76ca984620d01f7ea5c5fa4dd08250b6b0e185a8e994928a3115c1c61112",
          "index_digest": "sha256:61ed76ca984620d01f7ea5c5fa4dd08250b6b0e185a8e994928a3115c1c61112",
          "worktree_digest": "sha256:61ed76ca984620d01f7ea5c5fa4dd08250b6b0e185a8e994928a3115c1c61112",
          "untracked_digest": "absent"
        },
        {
          "path": "blueprint/template/package.json",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "clean",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:b88a8f7b6eb00b04b11bdbed78fa866d9569f734aa8e1d336dd78194aeda814a",
          "index_digest": "sha256:b88a8f7b6eb00b04b11bdbed78fa866d9569f734aa8e1d336dd78194aeda814a",
          "worktree_digest": "sha256:b88a8f7b6eb00b04b11bdbed78fa866d9569f734aa8e1d336dd78194aeda814a",
          "untracked_digest": "absent"
        },
        {
          "path": "docs/plans/2026-11-27-gitnexus-plan-arc-bench-web-iteration.md",
          "object_kind": {
            "head": "absent",
            "index": "absent",
            "worktree": "absent",
            "untracked": "regular"
          },
          "state": "untracked",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "absent",
          "index_digest": "absent",
          "worktree_digest": "absent",
          "untracked_digest": "sha256:6efc6e13ddd6d53611a0c2407cf10bc1844c3b2f14db796e761dc1955f9dc1c3"
        },
        {
          "path": "docs/plans/2026-11-27-web8-experiment-and-next-iteration.md",
          "object_kind": {
            "head": "absent",
            "index": "absent",
            "worktree": "absent",
            "untracked": "regular"
          },
          "state": "untracked",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "absent",
          "index_digest": "absent",
          "worktree_digest": "absent",
          "untracked_digest": "sha256:66ba4e1704ace876e1a1edd9e0a63def1fbd58c0d328203e89c7c4d6f746bc07"
        },
        {
          "path": "infrastructure/shared/agent/loop.py",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "clean",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:62b41352284ee317a40bcf8239fa5bd1e4733744b72e1445985b4cddc0b554c8",
          "index_digest": "sha256:62b41352284ee317a40bcf8239fa5bd1e4733744b72e1445985b4cddc0b554c8",
          "worktree_digest": "sha256:62b41352284ee317a40bcf8239fa5bd1e4733744b72e1445985b4cddc0b554c8",
          "untracked_digest": "absent"
        },
        {
          "path": "infrastructure/utils/budget.py",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "clean",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:8871af8860845f81d889d6414d25c1e18bb33255b96c8ed9b36fa8092206b12c",
          "index_digest": "sha256:8871af8860845f81d889d6414d25c1e18bb33255b96c8ed9b36fa8092206b12c",
          "worktree_digest": "sha256:8871af8860845f81d889d6414d25c1e18bb33255b96c8ed9b36fa8092206b12c",
          "untracked_digest": "absent"
        },
        {
          "path": "main.py",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "clean",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:b1f7ca1480cde2958d33a640365d842581b90153ce17f753b3766586e376b1d6",
          "index_digest": "sha256:b1f7ca1480cde2958d33a640365d842581b90153ce17f753b3766586e376b1d6",
          "worktree_digest": "sha256:b1f7ca1480cde2958d33a640365d842581b90153ce17f753b3766586e376b1d6",
          "untracked_digest": "absent"
        },
        {
          "path": "milestones/2026-11-20-lite-blueprint-147of182.md",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "clean",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:6b0b1bbd5feb32c910f33190fb110a6b018302615e75d7cb2c125424ff68ade2",
          "index_digest": "sha256:6b0b1bbd5feb32c910f33190fb110a6b018302615e75d7cb2c125424ff68ade2",
          "worktree_digest": "sha256:6b0b1bbd5feb32c910f33190fb110a6b018302615e75d7cb2c125424ff68ade2",
          "untracked_digest": "absent"
        },
        {
          "path": "pyproject.toml",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "clean",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:b4c898d07e8bd76fe354e4230bcacabda7d96f8ea9565d9cfddb128b3de1de5d",
          "index_digest": "sha256:b4c898d07e8bd76fe354e4230bcacabda7d96f8ea9565d9cfddb128b3de1de5d",
          "worktree_digest": "sha256:b4c898d07e8bd76fe354e4230bcacabda7d96f8ea9565d9cfddb128b3de1de5d",
          "untracked_digest": "absent"
        },
        {
          "path": "scripts/package_agent.py",
          "object_kind": {
            "head": "regular",
            "index": "regular",
            "worktree": "regular",
            "untracked": "absent"
          },
          "state": "unstaged",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "sha256:265a6ccd4ae0694fc2d9e62062b6ffc9556dcb9c0d415c1b46ad1846c2edd6d4",
          "index_digest": "sha256:265a6ccd4ae0694fc2d9e62062b6ffc9556dcb9c0d415c1b46ad1846c2edd6d4",
          "worktree_digest": "sha256:2803ad46d3126fa860b0e539311688d8ba350491fac5e16ce2b8a574e4e0d1ab",
          "untracked_digest": "absent"
        },
        {
          "path": "tests/test_blueprint_harness.py",
          "object_kind": {
            "head": "absent",
            "index": "absent",
            "worktree": "absent",
            "untracked": "absent"
          },
          "state": "absent",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "absent",
          "index_digest": "absent",
          "worktree_digest": "absent",
          "untracked_digest": "absent"
        },
        {
          "path": "tests/test_blueprint_submission.py",
          "object_kind": {
            "head": "absent",
            "index": "absent",
            "worktree": "absent",
            "untracked": "regular"
          },
          "state": "untracked",
          "rename_from": null,
          "rename_to": null,
          "head_digest": "absent",
          "index_digest": "absent",
          "worktree_digest": "absent",
          "untracked_digest": "sha256:2ca4b0baea44c84eb14516d8cb05ab97f46ce02c1d8ec039ce4323e1fc8c44cc"
        }
      ]
    },
    "primary_symbols": [
      {
        "symbol": "Compiler.compile",
        "file": "blueprint/compiler.py",
        "lines": "570-636",
        "role": "Blueprint 编译主循环：负责模板拷贝、依赖安装、并行生成、候选检查、多轮有界修复与最优快照回滚"
      },
      {
        "symbol": "Compiler.write_file_once",
        "file": "blueprint/compiler.py",
        "lines": "400-420",
        "role": "单文件初次/紧凑重试生成：组装共享蓝图、当前文件规约与上游依赖内容并调用 Model.ask"
      },
      {
        "symbol": "Compiler.repair_once",
        "file": "blueprint/compiler.py",
        "lines": "515-560",
        "role": "单轮修复提示组装与结果解析：按字符预算拼接报错、可编辑文件、只读依赖摘要并写回通过语法检查的变更"
      },
      {
        "symbol": "Compiler.check_candidate",
        "file": "blueprint/compiler.py",
        "lines": "438-485",
        "role": "候选产物分级验证：串行执行 npm run build 与后端冷启动 /api/health、首页 HTML 及 seed 日志探针"
      },
      {
        "symbol": "Model.ask",
        "file": "blueprint/compiler.py",
        "lines": "187-236",
        "role": "OpenAI 兼容聊天补全封装：管理 DeepSeek thinking/reasoning_effort 参数、重试、截断判定与 token 统计"
      }
    ],
    "related_symbols": [
      {
        "symbol": "Compiler.generate",
        "relationship": "CALLS",
        "relevance": "按拓扑波次通过 ThreadPoolExecutor 并行调度 write_file，需加入首波单文件缓存预热与每波批量 .d.ts 契约提取"
      },
      {
        "symbol": "Compiler.write_file",
        "relationship": "CALLS",
        "relevance": "捕获生成异常并回退写入 export {}; 空桩，需放行 FatalProviderError 避免无效空桩风暴"
      },
      {
        "symbol": "repair_targets",
        "relationship": "CALLS",
        "relevance": "将缺失导出错误路由至提供者文件并按依赖拓扑排序修复目标，需扩展接收 SQLite 预检与蓝图契约缺失诊断"
      },
      {
        "symbol": "invalid_typescript",
        "relationship": "CALLS",
        "relevance": "通过 node -e 调用 typescript createSourceFile 检查语法诊断，需复用于生成阶段与局部补丁落盘前校验"
      },
      {
        "symbol": "extract_files",
        "relationship": "CALLS",
        "relevance": "解析 === FILE: path === 整文件块，需与新增的 === PATCH: path === 局部补丁解析器协同工作"
      },
      {
        "symbol": "main",
        "relationship": "CALLS",
        "relevance": "main.py:54 调用 BlueprintCompiler.compile 并在非 Fatal 异常时调用 salvage 保底构建"
      },
      {
        "symbol": "package",
        "relationship": "IMPORTS",
        "relevance": "scripts/package_agent.py:9 自动打包 blueprint/ 下除 blueprint/check.py 外的所有跟踪文件"
      },
      {
        "symbol": "check_signature",
        "relationship": "REFERENCE_PATTERN",
        "relevance": "infrastructure/shared/agent/loop.py:55 的报错签名归一化与 REPEAT_LIMIT 熔断模式可迁移至单文件修复循环"
      }
    ],
    "execution_path": [
      "main.py:57 检测到未指定 --resume-from 且 BLUEPRINT!=0 时实例化 blueprint.compiler.Compiler",
      "Compiler.compile (blueprint/compiler.py:570) 解析 blueprint.md，拷贝 blueprint/template 到输出目录",
      "调整后并行启动 Compiler.install 安装 node_modules 与首个零依赖文件（如 backend/src/schema.sql）同步生成，重叠 npm 耗时并预热服务端 KV Prefix Cache",
      "Compiler.generate 按依赖拓扑波次 6 线程并行调用 write_file -> write_file_once，每波结束后主线程批量提取一次新增 .ts/.tsx 文件的 .d.ts 契约",
      "write_file_once 通过 blueprint/harness.py 构造三车道提示词（Lane 1 固定前缀 + Lane 2 TS-AST .d.ts 契约 + Lane 3 生成指令），经 Tier-0 自动修复与 TS 语法门禁后落盘",
      "进入有界修复循环：并行执行 typecheck、SQLite :memory: Schema+Seed+SQL 预检、蓝图字面量契约核对，以及前后端解耦构建与冷启动探针",
      "repair_targets 汇总全部诊断并按依赖提供者优先排序；Compiler.repair_once 复用同一 Lane 1 缓存前缀，对非空桩文件优先使用 === PATCH === 局部补丁修复，按单文件签名分级升级或熔断",
      "循环结束后恢复 best 快照，清理 dist 产物，写入 .arc/blueprint-report.json（含分阶段/分车道缓存命中与补丁统计）"
    ],
    "pdg_constraints": [],
    "architectural_patterns": [
      {
        "pattern": "Template-Owned Boundary Protection",
        "example_location": "blueprint/compiler.py:31 (TEMPLATE_OWNED)",
        "usage_guidance": "任何生成、自动修复或局部补丁严禁修改 server.ts、main.tsx、router.tsx、http.ts"
      },
      {
        "pattern": "Salvage-First Platform Exit Semantics",
        "example_location": "main.py:64-72 & blueprint/compiler.py:107-120",
        "usage_guidance": "除全局鉴权/配置错误（401/403/404）外，局部修复耗尽仍保留可构建快照并返回 0，确保平台执行评测"
      },
      {
        "pattern": "Failure Signature Deduplication",
        "example_location": "infrastructure/shared/agent/loop.py:55-81 & blueprint/compiler.py:606-610",
        "usage_guidance": "去除行号与十六进制瞬态值后比对报错签名，在全局与单文件两个粒度阻止重复无效调用"
      }
    ],
    "files_to_modify": [
      {
        "file": "blueprint/harness.py",
        "symbols": [
          "FatalProviderError",
          "UNIFIED_SYSTEM_RULES",
          "build_generation_prompt",
          "build_repair_prompt",
          "classify_reasoning_tier",
          "extract_ts_contracts_batch",
          "extract_ts_contract_py",
          "autofix_generated_source",
          "verify_sqlite_and_sql",
          "verify_blueprint_contracts",
          "apply_repair_reply",
          "normalize_failure_signature"
        ],
        "intended_change": "新增独立 Harness 核心模块，封装三车道缓存提示组装、Node TS-AST 声明批量提取与纯 Python 回退、Tier-0 规则自愈、内存 SQLite + 静态 SQL 校验、蓝图字面量静态核对与 SEARCH/REPLACE 局部补丁引擎"
      },
      {
        "file": "blueprint/compiler.py",
        "symbols": [
          "Model.ask",
          "REPAIR_RULES",
          "repair_targets",
          "Compiler.generate",
          "Compiler.write_file",
          "Compiler.write_file_once",
          "Compiler.check_candidate",
          "Compiler.repair",
          "Compiler.repair_once",
          "Compiler.compile"
        ],
        "intended_change": "接入 blueprint/harness.py：install() 与首文件预热并行前移、401/403/404 快速熔断、分档推理控制、前后端解耦快检门禁接入、局部补丁修复与单文件重复签名升级/停止及细粒度 token 遥测"
      },
      {
        "file": "blueprint/check.py",
        "symbols": [
          "main"
        ],
        "intended_change": "扩展离线检查脚本，校验各任务 blueprint.md 的静态契约字面量提取在 reference/ 对照实现上 0 误报"
      },
      {
        "file": "main.py",
        "symbols": [
          "main"
        ],
        "intended_change": "对 FatalProviderError 直接输出清晰诊断并以非零码快速退出，不触发耗时的无效 npm install salvage"
      }
    ],
    "tests": [
      {
        "file": "tests/test_blueprint_harness.py",
        "scenarios": [
          "三车道提示词前缀一致性测试：同一 Blueprint 的生成请求、紧凑重试请求与修复请求共享完全相同的 system 与 user 前缀字节",
          "TS-AST 与回退提取器测试：包含多行 export interface IssueData { labels: string[]; ... } 与复杂函数实现时，完整保留全部接口字段并剥离函数体",
          "SEARCH/REPLACE 补丁引擎测试：精确匹配、行尾空白差异匹配、缩进归一化匹配成功替换且未触碰行零改动；歧义匹配或语法损坏补丁被拒绝",
          "内存 SQLite 与静态 SQL 预检测试：前端代码存在语法错误时，仍能独立捕获 seed.ts 中 table Team has no column named parent 错误",
          "蓝图契约字面量核对测试：生成文件漏写 section.body 中声明的 export 函数、aria-label 或 /api 路由时返回精确缺失列表，且 reference/ 实现零误报",
          "Tier-0 自动修复测试：backend/src 下无扩展名的相对导入自动补齐 .js，frontend/src 保持无扩展名",
          "FatalProviderError 熔断测试：模拟 403 PermissionDeniedError 时首文件即刻中止，不向磁盘写入任何 export {}; 空桩"
        ]
      },
      {
        "file": "tests/test_blueprint_submission.py",
        "scenarios": [
          "更新现有修复提示词单测以适配统一三车道前缀与 === PATCH === / === FILE === 双模解析，保持硬字符预算与模板文件只读保护断言全部通过",
          "验证 install() 前移以及单文件重复报错签名在升级一次后精准停止并保留其他目标继续修复"
        ]
      }
    ],
    "verification_commands": [
      "uv run python -B -m unittest discover -s tests -p 'test_blueprint_*.py' -v",
      "uv run python -B -m unittest discover -s tests -p 'test_official_suite.py' -v",
      "uv run python blueprint/check.py"
    ],
    "risks": [
      "若蓝图契约静态核对器正则过宽，可能将蓝图中的说明性自然语言误判为代码必需字面量，导致额外修复轮次；必须先在 8 个任务的 reference/ 满分实现上验证零误报率",
      "install() 前移至全量 TS 生成之前在冷目录需要执行 npm install；通过在后台线程跑 install() 同时在主线程同步跑 schema.sql 首文件缓存预热，完全掩盖安装耗时",
      "局部 SEARCH/REPLACE 补丁在大跨度重构时可能因模型抄错上下文行而匹配失败；保留匹配失败时对该单文件降级一次整文件重写的兜底路径",
      "部分第三方 OpenAI 兼容代理可能不支持 extra_body.thinking 字段；Model.ask 已有的异常捕获自动剥离回退逻辑必须完整保留"
    ],
    "assumptions": [
      "假设评测与本地运行使用的模型代理（如 DeepSeek 兼容端点）支持基于连续字节前缀的自动 KV Prefix Caching；可在运行后通过 .arc/blueprint-report.json 的 cached_tokens / prompt_tokens 比值直接验证",
      "假设 reference/ 下现有各任务实现代表蓝图契约的正确上界；在启用 verify_blueprint_contracts 前运行 uv run python blueprint/check.py 核对所有 reference 任务 0 误报"
    ],
    "open_questions": [
      "平台正式评测环境对 deepseek-flash（或团队白名单内其他模型）的输入、缓存命中输入、输出（含思维链）精确计费权重分别是多少？",
      "课程方对任务级 blueprint.md 的合规边界裁定如何（若后续要求完全从 requirements.yaml 动态生成蓝图，本外层 Harness 仍可直接复用）？"
    ],
    "avoid": [
      "Do not repeat full repository discovery",
      "Do not replace established patterns without evidence",
      "严禁将任何官方测试文件（input/official/*.tests.json）、测试快照或评测脚本打入 agent.zip 或注入模型提示词",
      "严禁修改 TEMPLATE_OWNED 模板文件（backend/src/server.ts, frontend/src/main.tsx, frontend/src/router.tsx, frontend/src/http.ts）",
      "严禁在生成或修复提示词的 Lane 1 前缀之前插入时间戳、随机 ID、重试警告或动态报错文本，以免破坏字节级前缀缓存"
    ]
  }
}
```

## 12. Assumptions and Open Questions

### 已核实事实 vs 待验证假设（Assumptions）
- **`[assumed]` 平台代理端 Prefix Cache 计费与命中机制**：本地 `outputs/` 报告已证实 `deepseek-flash` 返回非零 `cached_tokens`（在 `github` 生成阶段稳定命中 `7,552 ~ 9,600` tokens）`[verified]`；假设平台评测网关同样透传并按折扣计费前缀缓存。落地后通过检查 `.arc/blueprint-report.json` 中修复阶段的 `cached_tokens` 是否从 `0` 升至 `> 60%` 直接验证。
- **`[assumed]` `reference/` 作为静态契约核对器的零误报基准**：假设 `reference/` 下已通过 514/514 测试的手写实现满足 `blueprint.md` 的全部硬契约；Step 4 通过运行 `uv run python blueprint/check.py` 在本地 100% 证实后再开启运行期契约诊断。

### 开放问题（Open Questions）
1. 团队当前允许列表内除 `deepseek-flash` 外是否还有更高阶推理模型（如 `deepseek-chat` / `deepseek-reasoner`）可用于 Stage 1 的 `"deep"` 档单点升级，以及各自在平台上的精确单价权重是多少？
2. 课程方对任务级 `blueprint.md` 的最终评分政策是否有限制？（注：本方案构建的 `blueprint/harness.py` 五层机制完全与蓝图来源解耦——即便未来改为由 LLM 从 `requirements.yaml` 动态编译出 `blueprint.md`，这套 Harness 依然原封不动生效。）

### 明确延后的相邻工作（Explicitly Deferred Follow-ups）
- **从 `requirements.yaml` 自动合成 `blueprint.md` 的前端编译器**：不属于本次“在现有 Blueprint 外包裹省 Token 保精度 Harness”的范围，留作独立演进课题。
- **自动生成独立于官方测试的 Playwright 浏览器级业务 Smoke 脚本**：本次先用零成本、毫秒级的 `:memory:` SQLite 预检 + 静态契约核对 + 冷启动 HTTP 探针解决 80%+ 结构与契约问题，避免在提交运行期引入缓慢的浏览器渲染开销。

## 13. Definition of Done

1. `blueprint/harness.py`、`blueprint/compiler.py`、`blueprint/check.py`、`main.py` 按 §6/§7 全部落地，且工作树不含任何官方测试数据泄漏。
2. `uv run python -B -m unittest discover -s tests -p "test_blueprint_*.py" -v` 与 `test_official_suite.py` 全部绿色通过；`uv run python blueprint/check.py` 退出码为 `0` 且在 `reference/` 上契约误报数为 `0`。
3. 在至少 1 个小型任务（`keep` 或 `bookstack`）和 1 个复杂任务（`12306` 或 `ctrip`）的同模型、同输入 A/B 对照实验中：
   - 官方验收套件本地独立副本得分 **不低于（≥）** 当前 `blueprint/compiler.py` 基线；
   - `.arc/blueprint-report.json` 显示修复阶段 `cached_tokens / prompt_tokens` 命中率 **≥ 60%**（基线接近 `0%`）；
   - 单任务总模型计费等效成本（或未缓存输入 Token + 输出 Completion Tokens 总量）相比基线 **下降 ≥ 35%**，修复阶段单次局部补丁平均输出 Token **下降 ≥ 70%**。
4. 执行 `gitnexus detect-changes` 完成变更集图谱影响复核，`scripts/package_agent.py` 生成的压缩包通过纯净度检查。
