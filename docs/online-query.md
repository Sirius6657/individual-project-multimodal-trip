# 在线查询框架

本项目的目标是为课程实验提供一套可扩展的“路线包 + 在线查询”骨架，不追求商业化、高并发或全国覆盖。

## 目标与边界

- 用户在网页里选择一个未来出发日期；
- 如果该日期已有快照，直接使用快照；
- 如果没有快照，先查本地缓存，再按需调用数据 provider；
- 查询结果只用于方案发现和比较，不保证库存、退改签或出票；
- 不调用地图作为主视图，不自动购票。

## 数据流

```text
Streamlit 日期输入
  -> QueryService.get_segments(date)
     -> 已有静态快照（data/routes/<route>/segments.csv）
     -> 本地查询缓存（data/cache/<route_id>/<date>/）
     -> provider（当前为 FlyAI CLI）
        -> raw JSON + segments.csv + collection_manifest.json
  -> generator（直飞 / 一次换乘）
  -> metrics + charts
```

核心实现在 `core/online.py`：

- `TravelProvider`：数据源接口，方法 `available()` 与 `fetch(kind, origin, destination, travel_date, label=...)`；
- `FlyAICliProvider`：本地 FlyAI CLI 适配器，通过旅行规划器的 `run.sh` 注入环境变量后调用；
- `QueryService`：静态快照 → 缓存 → 在线查询的解析顺序；
- `parse_flyai_payload()`：把 FlyAI JSON 标准化为 `Segment`，只保留 `journeyType == 直达` 的单段行程；
- `ProviderResponse` / `QueryOutcome`：返回值对象。

## 查询配置

路线文件 `data/routes/shenyang_chengdu/route.json` 中的 `query_legs` 定义了在线查询要覆盖的 OD：

- 航班：沈阳→成都、沈阳→北京、北京→成都、沈阳→武汉、武汉→成都、沈阳→西安、西安→成都；
- 火车：沈阳→北京、沈阳→成都、沈阳→武汉、沈阳→西安、西安→成都。

增加路线或枢纽时，先扩展路线包和 `query_legs`，再让 `QueryService` 读取配置；不要把城市和 OD 写死在页面里。

## 本地运行在线查询

Windows 本地需要 Git Bash、旅行规划器的 `run.sh` 和 FlyAI 环境。默认路径可通过环境变量覆盖：

```powershell
$env:TRAVEL_PLANNER_RUN_SH = "/c/Users/<user>/.dsh/preset-assets/travel-planner/run.sh"
$env:FLYAI_BASH_EXE = "C:\Program Files\Git\bin\bash.exe"
```

默认代码使用当前机器的路径；换机器时请改环境变量或 `FlyAICliProvider` 参数。页面侧栏选择「在线查询任意日期」，选日期后点击「查询并生成方案」。

注意：

- FlyAI 覆盖与 12306 预售期会影响可查询日期；查询失败会在页面显示错误，不会生成假数据；
- 当前 provider 会按路线包中的 `query_legs` 逐个查询，12 个 OD 全部成功后才会写入缓存；
- 同一个日期第二次打开会优先读缓存，不会重复调用数据源。

## 云端限制

Streamlit Cloud 运行在云端，不能直接调用本机的 Git Bash / `run.sh`。当前实现默认在云端没有快照/缓存时显示“在线查询不可用”。

如果课程演示需要云端在线查询，下一步应实现一个 HTTP provider：

- 在服务端保存 API Key（Streamlit Secrets 或独立后端），不写入仓库；
- 把 `TravelProvider` 换成调用 HTTP API 的实现；
- 保留同样的 `QueryService`、生成、指标和图表流程。

不要把本机 `run.sh` 路径写进云端部署说明，也不要把真实 Key 提交到 GitHub。

## 测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

`tests/test_online.py` 使用 fake provider 验证：静态快照优先、在线查询写缓存、第二次读缓存、缺失价格保留为空、provider 不可用时报错。测试不会访问真实 API。

## 当前限制

- 在线查询只保留直达单段记录；一次换乘由 `core/generator.py` 根据这些段组合；
- 在线结果写入 `data/cache/`，该目录已加入 `.gitignore`；
- 缓存没有自动过期；需要重新查询时可在代码中传 `refresh=True` 或清理对应日期缓存；
- 查询失败或中途异常不会写入部分缓存，避免把不完整的快照当成完整结果；
- 价格是查询时点参考价，不是实时库存或历史价格预测。
