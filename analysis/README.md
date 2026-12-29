# 分析目录

当前包含：

- `collect_flyai.py`：通过旅行规划器 `run.sh` 调用 FlyAI CLI，按日期与 `route.json` 中的 `query_legs` 采集航班/火车快照；
- `normalize_flyai.py`：从 `raw/*.json` 抽取航班直达与铁路直达/中转行程，生成多日期 `segments.csv` 与 `collection_manifest.json`。

在线网页的单日期按需查询实现在 `core/online.py`，缓存写入 `data/cache/`（git 忽略），说明见 `docs/online-query.md`。

后续可继续放 EDA、指标计算、敏感性和可复现实验的 notebook/脚本。

约定：

- 直接读取 `data/routes/shenyang_chengdu/` 下的数据包；
- 图表中的每个数字都能回溯到 `segments.csv` 或分析输出；
- 不在这里写死 Key、API 响应或临时抓取结果。
