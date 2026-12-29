# 多模式城际出行方案推荐系统（MMITR）

> Multi-Modal Intercity Travel Recommendation
> 个人数据分析项目 · 以沈阳—成都为案例
> 西南财经大学《数据分析与可视化》2026–2027 学年第一学期

## 项目定位

把"直飞不一定最值"变成一个可计算、可解释的决策问题：

- 枚举城市间多方式出行组合（直飞、高铁、空铁/双飞中转等）；
- 比较总价、总时长、换乘风险与用户心理价位/时间价值；综合值首选按「总价 + 时间价值 × 总耗时」选择，并提供相对直飞的净节省与临界时间价值；
- 给出可追溯的方案、指标和数据来源，而不是旅游攻略或订票系统。

默认示例仍为沈阳—成都；侧栏可以从 60 个省会/直辖市及非省会重点城市中自由选择始终点，换乘城市默认按始终点自动选择，需要修改时勾选「手动调整换乘城市」后再增删。自选路线没有预置快照，查询时动态调用 FlyAI 在线数据；代码和数据包仍按"路线包"组织，但不承诺全国所有城市覆盖。

## 当前状态

这是**可运行的 MVP 看板，并带在线查询框架**：

- `app.py`：Streamlit 决策看板，先展示三个主要可选方案（省时首选、综合值首选、路过旅游城市），综合值首选按「总价 + 时间价值 × 总耗时」选择；主推卡片先展示总价/总耗时指标和 3 条核心推荐理由，完整理由在展开区查看，行程与换乘明细也在展开区中；次选方案表精简为 6 列（方案、总价、总耗时、较直飞、换乘点、建议），完整理由在展开区查看；页面顶部显示当前条件摘要；侧栏按行程范围、日期与在线查询、预算与时间价值、换乘设置分组，数据版本说明放在折叠区；总体数据图高亮三个主推方案；每个推荐附查询链接（铁路为 12306，航班显示来源页）；侧栏可自由选择始终点城市（默认沈阳—成都）；换乘城市默认自动选择，勾选「手动调整换乘城市」后最多可选 6 个；还可在「已有快照」与「在线查询任意日期」之间切换；在线查询时显示等待提示；时间价值参与综合值与净节省计算，预算仍是独立条件；
- `core/online.py`：在线查询编排层，按「静态快照 → 本地缓存 → provider」解析日期；本地使用 FlyAI CLI，云端使用 Node/npx provider；支持内存中动态路线配置，无需为新始终点预先建路线包；
- `core/cities.py`：始终点城市目录（60 个省会/直辖市及非省会重点城市）、换乘枢纽/旅游城市目录，以及动态路线与查询路段生成；
- `core/recommend.py`：按不同出行侧重点选三个主推方案，并生成可核查推荐理由（角色依据、第二快/第二名对比、直飞基准、时间价值、预算、换乘风险、行程与数据来源）；`core/` 其他模块包含数据模型、加载器、候选生成、换乘缓冲、指标、图表与规则解释；
- `data/routes/shenyang_chengdu/`：已接入 **5 个出发日（2027-01-01、01-02、01-04、01-08、01-10）** 的 FlyAI 查询快照：486 条交通记录（航班直达 247、铁路直达 159、铁路中转 80，含高铁/动车），原始 JSON 和采集清单均已保存；
- `data/cache/`：在线查询缓存目录（运行时生成，已为 git 忽略）；
- `tests/`：加载、指标、换乘、候选生成，以及在线查询的静态优先/缓存/provider 测试；
- `analysis/collect_flyai.py`：通过 `run.sh` 调用 FlyAI CLI 批量采集航班/火车快照，查询路段从 `route.json` 的 `query_legs` 读取；
- `analysis/normalize_flyai.py`：把 FlyAI 原始 JSON 标准化为多日期 `segments.csv` 的脚本；
- `docs/online-query.md`：在线查询数据流、配置、云端 Node provider 和扩展方式；
- `packages.txt`：Streamlit Cloud 安装 Node/npm 的系统依赖声明；`.streamlit/secrets.toml.example`：云端 Secrets 格式示例。

下一步可补充用户测试、参考价/论坛定性和报告/PPT 材料。

## 数据口径

- 主数据：出行日期的航班/火车**快照**，记录来源、采集时间、价格口径与缺失；
- 参考数据：公开月度/星期均价、行业报告、节假日与燃油公告；
- 定性数据：公开论坛帖子，仅作辅助，不和交通价格混在一起；
- 不做历史逐日价格断言，不调用 LLM 编造价格；
- 不绕过验证码、不批量抓取 OTA/12306、不保存个人信息或密钥到仓库。

## 仓库结构

```text
.
├── app.py
├── core/
│   ├── models.py        # Segment / Scheme / UserProfile
│   ├── loader.py        # 路线包与 CSV 加载
│   ├── online.py        # 在线查询编排、缓存和 provider 接口
│   ├── cities.py        # 始终点/换乘城市目录与动态路线配置
│   ├── generator.py     # 直达/一次换乘候选与换乘缓冲规则
│   ├── metrics.py       # 直飞基线与相对节省/额外耗时
│   ├── recommend.py     # 三个主推角色与推荐理由
│   ├── charts.py        # 总体数据图（总价—总耗时）与历史图表
│   └── explain.py       # 规则解释（不编造数字）
├── data/
│   ├── cache/           # 在线查询缓存（git 忽略）
│   └── routes/
│       └── shenyang_chengdu/
│           ├── route.json
│           ├── segments.csv          # 标准化交通记录
│           ├── price_reference.csv   # 公开参考价/趋势
│           ├── forum_notes.csv       # 定性记录
│           └── raw/                  # 原始快照
├── docs/
│   └── online-query.md  # 在线查询框架说明
├── .streamlit/
│   ├── config.toml          # 页面主题配色
│   └── secrets.toml.example
├── analysis/
├── tests/
├── packages.txt         # Streamlit Cloud 的 Node/npm 系统依赖
├── README.md
└── requirements.txt
```

## 怎么跑

在仓库根目录：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run app.py
```

运行测试：

```powershell
python -m unittest discover -s tests -v
```

当前没有 API Key 也能启动页面并使用已有快照；「在线查询任意日期」在本地需要 FlyAI CLI、Git Bash 和旅行规划器的 `run.sh`，在 Streamlit Cloud 上使用 Node/npx provider。云端 Key 放在 Streamlit Cloud 的 **Settings → Secrets**（`FLYAI_API_KEY`），不写入仓库；具体步骤见 `docs/online-query.md`。高德为可选功能：在 Secrets 增加 `AMAP_WEB_KEY`（高德控制台单独的「Web服务」Key，不是 JS API Key），配置后跨站/跨机场换乘会显示文字接驳建议；未配置或请求失败时回退到规则缓冲。

## 路线包约定

`route.json` 保存路线、起终点、候选枢纽、日期、最大段数和在线查询路段 `query_legs`；`segments.csv` 是标准化交通记录。关键字段：

`segment_id, travel_date, origin, origin_code, origin_type, origin_name, origin_term, destination, destination_code, destination_type, destination_name, destination_term, mode, carrier, service_no, depart_time, arrive_time, duration_min, price_cny, source, source_url, collected_at, notes`

缺失价格保留为空，不用 0 代替；每条记录都要能追溯到来源和采集时间。

## 不在当前范围

- 地图导航、自动购票、支付、酒店/景点；
- 全国所有城市/全部路线预置快照（当前提供 60 个始终点候选和动态在线查询）；
- 复杂 AHP/TOPSIS、价格预测或黑箱排序；
- 地图作为主视觉（高德 Web 服务仅用于跨站/跨机场的文字换乘建议和位置校核，不作为页面主视图）。

## 完成标准（先版本）

- 页面先展示三个主推方案（省时、综合值、路过旅游城市），三张卡片不重复：综合值首选指在省时首选之外按 `总价 + 时间价值 × 总耗时` 最低的方案；之后展示次选方案，再展示总体数据图；
- 每条推荐都能说明具体理由、机场/车站名称、时间与换乘信息，并保留数据来源和局限；
- 已扩展到 5 个未来出发日，并支持对无快照日期按需在线查询与缓存；
- 支持 60 个始终点城市自选；换乘城市默认自动选择，手动调整时最多 6 个；自选路线的在线查询结果会写入缓存；
- 后续目标：补充用户测试与报告/PPT 材料。
