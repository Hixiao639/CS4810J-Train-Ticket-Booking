# deepseek-flash 重复运行与网关故障

## 目的与范围

2026-11-05 23:03 起，团队密钥请求 `deepseek-v4-flash` 返回 `403 Model is not in the team allowed list`，前一份记录（`2026-11-05-前半程重复运行稳定性实验.md`）的 web 任务与两个完整运行因此中断。本实验改用仍可调用的 `deepseek-flash`，检验三件事：

1. 前一份记录在 `deepseek-v4-flash` 上得到的前半程结果（Lite 与 ticket 每个需求首次提案即通过）换模型后是否保持。
2. 前一份记录的待验证项 1：Lite 与 ticket 从空目录完整运行阶段 00–12 是否通过。
3. 前一份记录的待验证项 2：web 任务的阶段 03–07 是否通过。

运行中出现的网关故障两次终止整个运行，本记录同时给出故障的分类与修复。

## 方法

起始源码为 `0a2d1f4`（与 `736b0a3` 的代码相同，只多了文档）。环境变量为 `MODEL=deepseek-flash VISUAL_MODEL=deepseek-flash`，其余设置与前一份记录一致：`MODEL_REASONING=low`，`MAX_OUTPUT_TOKENS=8192`，不设 temperature 与 seed。所有运行在 `caffeinate -i` 下并行启动，输出目录为 `outputs/flash-20261106`。

| 运行 | 范围 | 阶段 01 | 源码 | 结果 |
| --- | --- | --- | --- | --- |
| lite-r1、ticket-r1 | 阶段 00–12（`main.py`） | 重新运行 | `0a2d1f4` | GREEN |
| lite-r2/r3、ticket-r2/r3 | 阶段 00–07 | 重新运行 | `0a2d1f4` | GREEN |
| web-r1 首次 | 阶段 00–07 | 重新运行 | `0a2d1f4` | 阶段 06 因网关 `proxy_error` 终止 |
| web-r1 重跑 | 阶段 02–07 | 复用首次运行的产物 | `fff768a` | GREEN |
| web-r2 首次 | 阶段 00–07 | 重新运行 | `0a2d1f4` | 阶段 03 因网关 `proxy_error` 终止 |
| web-r2 重跑 | 阶段 02–07 | 复用首次运行的产物 | `bec625b` | GREEN |

两个首次 web 运行保留为 `_web-r1-proxy-error` 与 `_web-r2-proxy-error`。重跑复用各自的 `requirements.json`，所以 web-r1 与 web-r2 的需求树不同，两者之间不比较产物差异。`main.py` 不写 `model_calls.jsonl`，完整运行的调用数与 token 取自 `compiler.log` 的用量行；前半程运行取自 `model_calls.jsonl`。汇总保存在 `experiments/stability/results/flash-20261106.json`，各运行的源码记录在 `flash-20261106-commit.txt`。

## 结果

### 前半程与 v4-flash 的 C 批一致

下表比较阶段 02–07 的调用数与 token（`usage.total_tokens`，含输入）。C 批是前一份记录中 `deepseek-v4-flash` 在 `736b0a3` 上的运行；lite-r1 与 ticket-r1 是完整运行，没有逐调用记录，不列入。

| 任务 | 模型 | 运行数 | 调用 | token | 修复轮 |
| --- | --- | ---: | --- | --- | ---: |
| Lite | v4-flash（C 批） | 3 | 26、26、26 | 82,757、89,636、97,692 | 0 |
| Lite | deepseek-flash | 2 | 26、26 | 86,327、90,239 | 0 |
| ticket | v4-flash（C 批） | 3 | 14、14、14 | 56,433、50,837、58,421 | 0 |
| ticket | deepseek-flash | 2 | 14、14 | 54,134、60,125 | 0 |

两个模型在 Lite 与 ticket 上都是每个需求第一次提案即被接受，token 落在同一范围内。Lite 三次运行（含 lite-r1）的阶段 02 字段集合完全相同，ticket 三次有 2 种。C 批 Lite 与 ticket 各有 2 种，3 次样本不足以说明 deepseek-flash 的命名更稳定。

网关响应中的 `model` 字段只回显请求的名称，`deepseek-flash` 与 `deepseek-v4-flash` 是否为同一底层模型没有证据。

### 完整运行：Lite 与 ticket 阶段 00–12 通过

| 运行 | 调用 | token | 后端测试 | 前端（需求 / 触发器 / E2E / UI 测试 / 失败） | 修复轮 |
| --- | ---: | ---: | --- | --- | ---: |
| lite-r1 | 约 118 | 1,571,621 | 28/28 | 8 / 23 / 12 / 25 / 0 | 24 |
| ticket-r1 | 约 58 | 828,522 | 13/13 | 4 / 10 / 7 / 8 / 0 | 14 |

调用数按 `compiler.log` 中的 `[MODEL CALL]` 计，包含少数失败的调用。前一份记录给出的 v4-flash Lite 完整运行（11-05，修复前的源码）约 110 次调用、139 万 token。lite-r1 的调用多约 7%，token 多约 13%；两者源码和模型都不同，这个差别不能归因于其中一项。

lite-r1 用掉默认 token 预算 `MODEL_MAX_TOTAL_TOKENS=2000000` 的 79%，调用预算 `MODEL_MAX_CALLS=200` 的约 59%。

两次完整运行的修复轮全部出现在阶段 08–12，前半程没有修复轮：

| 修复原因 | Lite | ticket | 出现阶段 |
| --- | ---: | ---: | --- |
| 输出截断（`finish_reason=length`） | 14 | 7 | Lite 09、10、12；ticket 08、09、10、12 |
| TypeScript 编译错误 | 5 | 2 | 08、10 |
| 网关故障 | 4 | 1 | 08、10、11 |
| UI 检查未通过 | 1 | 0 | 10 |
| E2E 测试失败 | 0 | 4 | 12 |
| 合计 | 24 | 14 | |

输出截断占 38 轮中的 21 轮，是后半程最主要的修复来源。所有修复都在各自的重试上限内完成。

### web：阶段 02–07 两次通过

| 运行 | 调用（阶段 02–07） | token | 阶段 06 调用 | API 数 | 修复轮 |
| --- | ---: | ---: | ---: | ---: | ---: |
| web-r1 | 85 | 526,223 | 27 | 38 | 4 |
| web-r2 | 87 | 577,231 | 30 | 38 | 7 |

web 有 24 个叶子需求，阶段 02–07 的 token 约为 Lite 的 6 倍。11 个修复轮的构成如下：

1. 输出截断 6 次，全部在阶段 06（web-r1 的 REQ-3.1、REQ-6.1；web-r2 的 REQ-3.1、REQ-6.1 两次、REQ-8.2）。其中 3 次推理 token 用满 8192，返回内容为空。
2. `ObligationCoverageError` 3 次。web-r1 设计 REQ-5.6 时，提案修改了与 REQ-5.3 共享的 API，使已接受的 REQ-5.3 不再满足义务覆盖，第 2 次提案修复。这与 11-05 平台运行在阶段 06 耗尽 10 次提案的失败属于同一类，这次一轮修好。另外 2 次是 web-r2 的 REQ-4.1 与 REQ-6.1，API 的读集合与义务不一致。
3. `StepWriteSupportError` 1 次。web-r2 阶段 03 的 REQ-8.1（收藏）把 `Favorite.chapter_id`、`Favorite.page_id`、`Favorite.shelf_id` 列为写义务，但该需求自己的步骤不写这三个字段，第 2 次提案修复。这是 `2b6ac77` 加入的写义务检查第一次在真实运行中触发，前一份记录的 9 次 Lite 运行中它没有触发过。
4. JSON 解析错误 1 次（web-r1 阶段 02 的 REQ-8.1），第 2 次提案修复。

`de85630` 加入的 `UndefinedRelatedFieldError` 在本批 10 个运行目录中都没有触发，它的实际修复效果仍待观察。

截断集中在 web 阶段 06，原因是推理变长还是任务变大，目前不能区分。在阶段 02、03、06，Lite 与 ticket 上两个模型的推理 token 分布接近，都没有截断：

| 任务 | 模型 | 调用 | 推理 token 中位数 | P90 | 最大 |
| --- | --- | ---: | ---: | ---: | ---: |
| Lite | v4-flash | 229 | 589 | 2,197 | 5,516 |
| Lite | deepseek-flash | 48 | 674 | 1,989 | 2,842 |
| ticket | v4-flash | 104 | 963 | 2,755 | 5,016 |
| ticket | deepseek-flash | 24 | 1,402 | 3,052 | 4,696 |
| web | deepseek-flash | 149 | 1,142 | 5,061 | 8,192 |

v4-flash 的 web 运行没有到达阶段 06，没有同一阶段的对照数据。

### 网关故障

前半程运行中共记录到 7 次网关异常，都发生在 01:39–02:17（UTC）这 38 分钟内，分三种：

| 时间（UTC） | 运行 | 响应 | 当时的处理 |
| --- | --- | --- | --- |
| 01:39:56 | web-r2 首次 | 502（数据库连接池超时） | SDK 自动重试，成功 |
| 01:39:57 | web-r1 首次 | 200，响应体为空 | `AttributeError` 作为修复反馈发给模型 |
| 01:40:40 | web-r1 首次 | 200，响应体为空 | 同上 |
| 01:48:52 | web-r2 首次 | 400 `proxy_error`（上游 connection reset） | 阶段 03 终止 |
| 02:03:43 | web-r1 首次 | 502 | SDK 自动重试，成功 |
| 02:17:05 | web-r1 首次 | 400 `proxy_error` | 阶段 06 终止 |
| 02:17:05 | web-r2 重跑 | 400 `proxy_error` | 新代码重试，成功 |

两个完整运行另有 5 次网关故障（2 次空响应体、3 次 `proxy_error`），阶段 08、10、11 把它们当作修复反馈发给模型。完整运行没有逐调用记录，时间没有统计。

OpenAI SDK 只重试连接错误、408、409、429 与 5xx。网关把上游连接重置包装成 HTTP 400，SDK 不重试；`TextModel` 把它转成 `RuntimeError`，阶段 02–07 的 `propose_json` 不对 `RuntimeError` 做修复，整个运行终止。网关返回空响应体的 HTTP 200 时，SDK 把响应体作为 `str` 返回，`invoke()` 调用 `model_dump` 时抛出 `AttributeError`。这个异常属于 `RESPONSE_ERRORS`，于是被当作模型提案错误，一条与模型无关的修复反馈被发给了模型。

两个修复都在 `infrastructure/utils/presentation/model_io.py` 的 `invoke()` 中：

1. `bec625b`：对 `BadRequestError` 且 `code == "proxy_error"` 的响应最多重试 2 次，间隔 5 秒与 10 秒。
2. `0bfd717`：对非 JSON 的 200 响应体按同样方式重试；重试耗尽后抛出 `RuntimeError`，作为传输失败报告，不再进入模型修复。

重试在同一次预算调用内进行，不另计 `MODEL_MAX_CALLS`，与 SDK 内部对 5xx 的重试计法一致。每次重试在 `model_calls.jsonl` 中写一条 `retry` 事件。其他 400 错误仍然直接失败。单元测试 `test_gateway_faults_are_retried_but_other_bad_requests_are_not` 覆盖两种故障各一次后成功、空响应体连续 3 次后失败，以及普通 400 不重试。02:17:05 的同一次故障中，运行旧代码的 web-r1 终止，运行 `bec625b` 的 web-r2 重跑记录了一次 `retry` 后继续，直到 GREEN。

## 结论

1. 换用 deepseek-flash 后，Lite 与 ticket 的前半程结果与 v4-flash 的 C 批一致：每个需求首次提案通过，调用数相同，token 在同一范围。
2. Lite 与 ticket 从空目录完整运行阶段 00–12 各一次，全部 GREEN，前一份记录的待验证项 1 在 deepseek-flash 上完成。v4-flash 上的完整运行因 403 无法补做。
3. web 阶段 02–07 两次通过。阶段 03 的写义务检查和阶段 06 的共享 API 覆盖检查在真实运行中触发，并都在第 2 次提案修复。
4. 本批运行仅有的两次终止都来自网关故障，与编译器逻辑无关；`bec625b` 与 `0bfd717` 修复后，同类故障在真实运行中被重试越过。
5. 剩余修复轮的最大来源是输出截断：完整运行 38 轮中占 21 轮，web 前半程 11 轮中占 6 轮。

## 后续方向

1. 输出截断。可以提高 `MAX_OUTPUT_TOKENS`，也可以缩小单次输出（阶段 06 按 API 拆分提案，阶段 09、10、12 减少一次生成的文件数）。前者是否可行取决于平台对这个变量的设置，平台设置目前不知道。决定前应先统计截断响应中推理与内容各占多少，区分推理过长与内容过长。
2. 预算。Lite 完整运行已用默认 token 预算的 79%。web 的前半程 token 约为 Lite 的 6 倍；如果后半程按相同比例增长，web 完整运行会超出 200 万 token 与 200 次调用的默认预算。这是推算，需要一次 web 完整运行确认。
3. 阶段 08–12 在重试耗尽后仍会把传输失败作为修复反馈发给模型，与阶段 02–07 的处理不一致。修复后这种情况少见，暂不修改。
4. 源码默认模型仍为 `deepseek-v4-flash`。如果平台密钥受同一名单限制，平台运行会在阶段 01 失败。是否改默认值需要与组长确认平台的模型设置。

## 待验证

1. web 从空目录完整运行阶段 00–12 至少一次，确认后半程与预算是否足够。
2. `UndefinedRelatedFieldError` 在真实运行中触发后，模型能否按反馈修正。
3. 平台复跑需由组长用包含 `bec625b`、`0bfd717` 的提交重新打包。

## 复现

```bash
export PATH=/opt/homebrew/opt/node@22/bin:$PATH
set -a; . ./.env; set +a
export TMPDIR=/private/tmp MODEL=deepseek-flash VISUAL_MODEL=deepseek-flash
# 完整运行
caffeinate -i .venv/bin/python main.py ../materials/bookstack/arc-bench-lite--bookstack -o outputs/<batch>/lite-r1
# 前半程；web 复用已有阶段 01 产物
caffeinate -i .venv/bin/python experiments/stability/run_front_half.py input outputs/<batch>/ticket-r2
caffeinate -i .venv/bin/python experiments/stability/run_front_half.py --reuse-requirements <requirements.json> x outputs/<batch>/web-r1
.venv/bin/python experiments/stability/summarize.py outputs/<batch>
```
