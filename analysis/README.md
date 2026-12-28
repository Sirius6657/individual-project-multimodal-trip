# 分析目录

当前包含：

- `collect_flyai.py`：通过旅行规划器 `run.sh` 调用 FlyAI CLI，按日期与线路采集航班/火车快照；
- `normalize_flyai.py`：从 `raw/*.json` 抽取直达行程，生成多日期 `segments.csv` 与 `collection_manifest.json`。

后续可继续放 EDA、指标计算、敏感性和可复现实验的 notebook/脚本。

约定：

- 直接读取 `data/routes/shenyang_chengdu/` 下的数据包；
- 图表中的每个数字都能回溯到 `segments.csv` 或分析输出；
- 不在这里写死 Key、API 响应或临时抓取结果。
