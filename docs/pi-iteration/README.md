# Pi agent 迭代记录

- [`ITERATION_LOG.md`](ITERATION_LOG.md)：每轮的成功率、改动、是否有效、是否回退，以及官网/本地证据。Practice 阶段从 R0 到 R9。
- [`LOW_SCORE_ANALYSIS.md`](LOW_SCORE_ANALYSIS.md)：几次掉分与本地/官网不一致的分析过程（方法、证据、结论、复现命令）。
- [`TOKEN_REDUCTION_PLAN.md`](TOKEN_REDUCTION_PLAN.md)：降低 token 消耗的方案（T1–T5）及本地 A/B 结果。
- [`LITE_EXPERIMENTS.md`](LITE_EXPERIMENTS.md)：Lite 阶段（182 例）的提示词与框架实验、官网校准。
- [`analysis/`](analysis/)：失败分类、逐题对比、需求契约覆盖率和数据导出脚本。
- [`data/local/`](data/local/)：239 次本地评测的汇总与逐题失败分类；[`data/official/`](data/official/)：官网运行与提交记录。

代码位置：

- 最好成绩版本（R4 `pi-t90-probe`，420/515）：[`agents/pi-arcbench/`](../../agents/pi-arcbench/)
- 历次版本：[`agents/pi-arcbench/versions/`](../../agents/pi-arcbench/versions/)
- 当前开发版与本地工具（`run-local.mjs`、`evaluate-local.py`、`Dockerfile`）：[`agents/pi-arcbench-dev/`](../../agents/pi-arcbench-dev/)

日志中提到的 `runs/…`、`pi-lite/…` 等本地运行产物（生成的应用、Playwright 报告和 trace，约 9.7G）没有收录；`data/local/` 是从中导出的汇总。
