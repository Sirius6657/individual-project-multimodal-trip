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
     -> provider（本地 FlyAI CLI；云端为 Node/npx + FlyAI CLI）
        -> raw JSON + segments.csv + collection_manifest.json
  -> generator（直飞 / 一次换乘）
  -> metrics + charts
```

核心实现在 `core/online.py`：

- `TravelProvider`：数据源接口，方法 `available()` 与 `fetch(kind, origin, destination, travel_date, label=...)`；
- `FlyAICliProvider`：本地 FlyAI CLI 适配器，通过旅行规划器的 `run.sh` 注入环境变量后调用；
- `FlyAINodeProvider`：云端 Node 适配器，通过 `flyai` 或 `npx --yes @fly-ai/flyai-cli@1.0.16` 调用同一 CLI，API Key 只注入子进程环境变量；
- `QueryService`：静态快照 → 缓存 → 在线查询的解析顺序；
- `parse_flyai_payload()`：把 FlyAI JSON 标准化为 `Segment`；航班保留 `journeyType == 直达` 的单段行程，铁路保留直达及中转行程（中转合并为一条铁路段并在 `notes` 记录内部换乘车次）；
- `ProviderResponse` / `QueryOutcome`：返回值对象。

## 查询配置

路线文件 `data/routes/shenyang_chengdu/route.json` 中的 `query_legs` 定义了在线查询要覆盖的 OD：

- 航班：沈阳→成都、沈阳→北京、北京→成都、沈阳→武汉、武汉→成都、沈阳→西安、西安→成都；
- 火车：沈阳→北京、沈阳→成都、沈阳→武汉、沈阳→西安、西安→成都。

增加路线或枢纽时，先扩展路线包和 `query_legs`，再让 `QueryService` 读取配置；不要把城市和 OD 写死在页面里。

页面侧栏的「出发城市 / 到达城市」从 `core/cities.py` 的 60 个省会/直辖市及非省会重点城市中选择；换乘城市默认按始终点自动选择，只有勾选「手动调整换乘城市」后才显示综合交通枢纽/知名旅游城市的多选框（最多 6 个）。自选始终点或不在默认快照覆盖内的组合会在内存中生成动态路线配置（`build_online_route`），没有 `travel_dates` 快照，首次查询会逐段调用 FlyAI 并写入该组合自己的缓存目录，不需要事先手工创建路线包。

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

## 云端在线查询（方案 A）

Streamlit Cloud 运行在 Linux 容器中，不能调用本机 Windows 的 Git Bash / `run.sh`。仓库根目录的 `packages.txt` 用于让 Streamlit Cloud 安装系统级 `nodejs` 和 `npm`：

```text
nodejs
npm
```

页面启动时会自动选择 provider：

- 本机存在 Git Bash、`run.sh`：使用 `FlyAICliProvider`；
- 云端或本地没有 `run.sh`：使用 `FlyAINodeProvider`，通过 `flyai` 或 `npx` 调用 FlyAI CLI。

云端配置：

1. 在 Streamlit Cloud 对应应用的 **Settings → Secrets** 中填写：

   ```toml
   FLYAI_API_KEY = "你的飞猪 Key"
   # 可选：高德控制台单独的「Web服务」Key，用于跨站/跨机场文字换乘建议
   AMAP_WEB_KEY = "你的高德 Web 服务 Key"
   ```

2. 重新部署/Reboot 应用，使依赖和 Secrets 生效。
3. 进入「在线查询任意日期」，选择日期并查询。首次查询可能需要 `npx` 下载 CLI，之后会使用缓存。

注意：

- 不把 Key 写入仓库；`.streamlit/secrets.toml` 已被 `.gitignore` 忽略，`.streamlit/secrets.toml.example` 只是格式示例；
- 如果 Streamlit Cloud 未成功安装 Node/npm，或 `npx` 无法访问 npm，页面会提示云端 provider 不可用，不会生成假数据；
- 默认沈阳—成都快照路线仍按 `route.json` 的 `query_legs` 执行；自选始终点/换乘组合会按页面选择动态生成 `query_legs`（直达 + 每个换乘城市的往返两段 × 航班/火车），全部成功后写入缓存；
- 不要把本机 `run.sh` 路径写进云端部署说明，也不要把真实 Key 提交到 GitHub。
- `AMAP_WEB_KEY` 是可选的接驳辅助；高德 Web 服务只提供地点/路线估算，不替代航班火车查询，失败或未配置时继续使用规则缓冲。

## 测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

`tests/test_online.py` 使用 fake provider 验证：静态快照优先、在线查询写缓存、第二次读缓存、缺失价格保留为空、provider 不可用时报错。`tests/test_cities.py` 验证城市目录数量/去重、始终点排除与换乘城市数量上限、动态路线查询路段和默认快照路线筛选。测试不会访问真实 API。

## 当前限制

- 航班在线结果只保留直达单段记录；铁路保留直达及中转行程（中转作为一条整体铁路段）；跨方式的一次换乘由 `core/generator.py` 根据这些段组合；
- 在线结果写入 `data/cache/`，该目录已加入 `.gitignore`；
- 缓存没有自动过期；需要重新查询时可在代码中传 `refresh=True` 或清理对应日期缓存；
- 查询失败或中途异常不会写入部分缓存，避免把不完整的快照当成完整结果；
- 价格是查询时点参考价，不是实时库存或历史价格预测。
