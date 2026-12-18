# Pi agent 历次版本

每个子目录是当时上传或本地评测用的 agent 包原样解压（`index.ts` 等），按时间排序。详细改动、证据与判定见 [`docs/pi-iteration/ITERATION_LOG.md`](../../../docs/pi-iteration/ITERATION_LOG.md)，Lite 阶段的细节见 [`docs/pi-iteration/LITE_EXPERIMENTS.md`](../../../docs/pi-iteration/LITE_EXPERIMENTS.md)。

所有版本都以 pi.dev `v1.10.0`（`@earendil-works/pi-coding-agent` 1.10.0）为基础，模型为 `deepseek-flash`。“本地”指公开 runner 测试，“官网”指 ARC-Bench 平台评分；两者口径不同，判定以官网为准。

## Lite 阶段（12-14 至 12-15，182 例）

| 版本 | 主要改动 | 结果 |
|---|---|---|
| `v1` | 原始 Pi 工具加部署提示 | 本地 91/181，起点 |
| `browser` | 增加第二个会话，用 Chromium 检查生产构建的页面 | Keep 8/11、BookStack 10/12（本地） |
| `browser-contract` | 浏览器检查对照需求核对控件名称、角色和目标页面 | Keep 11/11、BookStack 12/12；五个任务合计 99/132（本地） |
| `entry-flows` | 优先检查共享入口交互 | 见 Lite 记录 |
| `acceptance-first` / `acceptance-tsx` | 编码前先按需求写浏览器验收检查，实现后运行 | 见 Lite 记录 |
| `node22` | 部署依赖加入 `undici` 版本覆盖，兼容平台 Node 22.12 | 部署修复 |
| `incremental` | 先建可运行的最小前后端，再小步写文件，避免单次工具调用超出输出上限 | 见 Lite 记录 |
| `timeout` | 到达时间预算时保留已生成的应用，而不是直接报错退出 | 见 Lite 记录 |
| `shared-first` | 先建共享基础再做模块 | 本地 122/181 |
| `landmarks` | 在浏览器中核对控件所在区域、角色与名称 | 本地 144/181，官网 107/182 |
| `scenario-index` | 从需求抽取场景名称和行号，供实现和审查使用 | 本地 134/181 |
| `scenario-recovery` | 网关 EOF 重试，恢复前检查上一步，优先审查共享入口 | 本地 156/181，官网 101/182 |

## Practice 阶段（12-15 起，515 例，六任务）

| 版本 | 主要改动 | 官网结果 | 判定 |
|---|---|---|---|
| `practice-profile-v1` | Practice 版提示（profile），low，30 分钟时限 | 328/514（63.8%） | 基线 |
| `practice-all-high` | 与 profile 只差推理强度 high | 12306 89、BookStack 35、Ctrip 67、Keep 29、PrestaShop 21 | 放弃全 high |
| **`practice-t90`**（R4） | profile + 残留进程清理 + 网络重试 + 时限 90 分钟 | **420/515（81.6%），¥20.96，100.42 分** | **最好成绩**，即 `../` 中的版本 |
| `practice-t150-high-ctrip-presta`（R6） | Ctrip、PrestaShop 用 high，时限 150 分钟 | Ctrip 114、PrestaShop 24（只跑这两项） | PrestaShop 放弃 high；Ctrip 撞上时限 |
| `practice-r8-t1-affinity`（R8） | 按进度结束 + bash 输出上限 8000 字符 + 缓存亲和 + 重试修复 | 407/515（79.0%），¥18.80 | 缓存失效降到 0%，但 Ctrip −15，不替换 |
| `practice-t90-ctrip-high`（R9） | R4 + 仅 Ctrip 用 high，high 时限 240 分钟 | 416/515（80.8%），¥23.38 | Ctrip +15，但 SO −16（波动），不替换 |

另有 `practice-t150-high-ctrip-presta.badlimit`：默认时限超过旧校验上限，官网 20 秒内报错，未收录。

当前开发版（R8 基础上加入 DOM 结构静态扫描，尚未上官网）和本地运行/评测工具在 [`../../pi-arcbench-dev/`](../../pi-arcbench-dev/)。
