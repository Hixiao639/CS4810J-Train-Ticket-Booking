# 低分与回退分析汇总

本文把迭代中几次掉分的分析过程集中起来，给出方法、证据和结论，以及复现所用的脚本和数据。原始时间线与更多细节见 [`ITERATION_LOG.md`](ITERATION_LOG.md)。

## 数据与脚本

| 路径 | 内容 |
|---|---|
| [`data/official/official-runs.csv`](data/official/official-runs.csv) | 团队全部官网运行（228 条）：分数、费用、时长、失败原因 |
| [`data/official/official-submissions.csv`](data/official/official-submissions.csv) | 官网提交记录（62 条） |
| [`data/local/index.csv`](data/local/index.csv) | 本地评测汇总：239 个评测目录的通过数、失败数、评测时钟 |
| [`data/local/failures/`](data/local/failures/) | 每次本地评测的逐题失败列表（测试文件、标题、等待的定位器分类、出错位置、错误首行） |
| [`data/local/categories.csv`](data/local/categories.csv) | 每次本地评测按定位器聚类的失败计数 |
| [`data/local/extra/`](data/local/extra/) | `review-delta.json`（检查前后配对结果）、`suite-collection.json`（测试收集计数） |
| [`analysis/failure_categories.py`](analysis/failure_categories.py) | 按“等待的定位器/断言”对失败题聚类 |
| [`analysis/compare_runs.py`](analysis/compare_runs.py) | 两次评测逐题对比：丢分题、新增通过题 |
| [`analysis/contract_coverage.py`](analysis/contract_coverage.py) | 需求中 `"名称"(role=…)` 字符串在生成源码中的覆盖率 |
| [`analysis/export_local_results.py`](analysis/export_local_results.py) | 从本地证据目录导出上述 `data/local` |
| [`analysis/export_official_runs.py`](analysis/export_official_runs.py) | 用 cookie 文件从官网 API 导出上述 `data/official`（不写出凭据） |

本地评测用公开 runner（`arc-bench-upstream`，修订 `09d8bda`）和 [`agents/pi-arcbench-dev/evaluate-local.py`](../../agents/pi-arcbench-dev/evaluate-local.py)。生成的应用和 Playwright trace 约 9.7G，没有收录；`data/local/index.csv` 中 `official-r4/stackoverflow/score-clock` 是评测进程中途退出后的不完整结果。

## 1. 为什么“越迭代越低”（R0，12-16）

- 现象：官网 Pi 最好成绩曾是 `pi-v1-practice-profile` 328/515（63.7%），之后的版本越改越低。
- 方法：对比当时 worktree 的 `index.ts` 与官网 63.7% 那版。
- 证据：worktree 版已涨到 1065 行、61.7KB，提示词约为 profile 版的 2.5 倍，还夹带任务专用提示；后续改动都叠在这一版上。官网日志显示四个大任务的输出都封顶在约 9–10 万 token，实现阶段占满 90–98% 的时间，复查只剩几十秒到 3 分钟。
- 结论：瓶颈是 30 分钟时限内的产出量，补提示词反而挤占产出。以 profile 为基线重新开始，并在 R4 把时限放到 90 分钟（R4 达到 420/515）。

## 2. 为什么全 high 比 low 低（12-16）

- 方法：逐任务读官网日志，看实现阶段是自然结束还是被预算截断。
- 证据：除 BookStack 外，high 和 low 都在 30 分钟预算处被截断；high 把更多输出 token 花在推理上，同样时间写出的代码更少，连 Keep 都在刚开始搭骨架时被截断（29 vs 33）。
- 结论：全 high 掉分主要是 30 分钟截断放大的；12306 例外（截断下 high 仍 +19）。

## 3. 为什么 PrestaShop 开 high 后反而下降（R6，12-16）

- 证据：`e3ee4c0fcdc2` 24/86（90 分钟 low 为 61/86）。实现阶段 37 分钟自然结束；检查阶段 2 分钟后遇到上游 `abnormal or unreachable` 错误中断，agent 自称自写测试全部通过。
- 本地复测显示同一配置 PrestaShop 波动 24–82（`r7-t-batch` 82、`r7-t-batch-rep2` 24）。
- 结论：PrestaShop 回到 low；单次样本差异里有很大的波动成分。

## 4. R8 Ctrip −15 的根因（12-17）

- 方法：官网不提供逐题结果（`traceability` 为空），改为下载官网生成的源码（`/api/runs/<id>/workspace/template-bundle`）在本地用公开测试评测，再用 `compare_runs.py` 逐题对比。
- 证据：R4→R8 丢 22 题、多过 5 题，集中在命名区域与记录计数。R8 把每页包在 `<section class="page">` 里、内部面板用 `<div role="region">`；官方 Ctrip `region()` 也匹配“含该标题、内部没有更深 section 的 section”，于是外层整页也被命中，导致 strict mode 冲突，或把侧边栏 `li` 算进记录。
- 验证：只把 29 个外层 `section` 改成 `div`（`official-r8-wrapfix`），本地 60→75，丢分题恢复 17 道。
- 复现：

  ```sh
  python3 analysis/compare_runs.py runs/official-r4/ctrip/score/playwright.json runs/official-r8/ctrip/score/playwright.json   # lost 22, gained 5
  python3 analysis/compare_runs.py runs/official-r8/ctrip/score/playwright.json runs/official-r8-wrapfix/ctrip/score/playwright.json   # lost 4, gained 19
  ```

- 处理：开发版加入提示约束与 `structureFindings()` 静态扫描（R8 源码报 7 个文件，修复版报 0 个）。这只能止损，不能提分。

## 5. 本地评测为什么和官网对不上（12-17）

- **时钟**：R4 Ctrip 本地 75 道失败中 48 道卡在 `chooseDate()` 的月份标题。需求规定评测时钟为 `2026-07-19T08:00+08:00`（12306 为 `2026-07-21 00:00`），应用照此显示 2026 年 8 月，公开测试却用真实日期。`evaluate-local.py --clock` 修正后 R4 Ctrip 77→116（官网 103），丢 0、多过 39。
- **测试版本不同**：带时钟重评后，12306 有 37 道失败都在“Add new passengers”对话框：需求写的是 `"Determine"(role=button)`，公开测试点击 `Confirm`，而官网给了 130 分。PrestaShop 本地 80、官网 61，方向相反。
- 结论：公开 runner 与官网评测不是同一版本，本地逐题结果只能做方向参考，接受与回退以官网为准。

## 6. 继续补提示词还有多少空间（12-17）

- 方法：`contract_coverage.py` 统计需求里明确引用的控件名称是否出现在 R4 源码中。
- 证据：12306 130/132、Ctrip 173/177、PrestaShop 118/123、Stack Overflow 110/118，缺的基本是运行时拼接的动态名称。12-16 的角色错配检查结果为 0 处。
- 结论：名称与角色层面已基本覆盖，剩余丢分主要是交互和行为错误，靠增加提示条目提分空间很小。

## 7. 费用与缓存（12-16 至 12-17）

- R4 官网日志中未缓存输入有 27–54% 来自缓存失效；R8 开启 `promptCacheKeyMode` 与会话亲和头后，6 个任务的缓存失效降到 0%。
- R8 的检查阶段 3 轮每轮都改源码、从不提前停止，调用次数增加（Ctrip 198→364），抵消了节省。
- 本地 T3 提前压缩每次都清空缓存，未缓存输入暴涨，判定有害；T1（bash 输出上限 8000 字符）分数持平、费用约 −26%，保留。

## 8. 单次官网运行的波动（R9，12-18）

- R9 只把 Ctrip 改为 high：Ctrip 103→118，但配置与 R4 完全相同的 Stack Overflow 58→42、PrestaShop 61→56，总分 416，未超过 R4 的 420。
- 结论：同配置单次官网运行波动约 ±15 分，单次对比不足以判定小改动的效果。
