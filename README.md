# 多模式城际出行方案的比较与推荐

> 个人数据分析项目 · 以沈阳—成都为案例
> 西南财经大学《数据分析与可视化》2026–2027 学年第一学期

## 项目定位

把"直飞不一定最值"变成一个可计算、可解释的决策问题：

- 枚举城市间多方式出行组合（直飞、高铁、空铁/双飞中转等）；
- 比较总价、总时长、换乘风险与用户心理价位/时间价值；
- 给出可追溯的方案、指标和数据来源，而不是旅游攻略或订票系统。

沈阳—成都作为当前案例路线；代码和数据包按"路线包"组织，后续可配置其他路线，但不承诺全国覆盖。

## 当前状态

这是**仓库骨架版本**：

- `app.py`：Streamlit 页面占位，已替换旧复利计算器演示；
- `core/`：数据模型、加载器、指标骨架；
- `data/routes/shenyang_chengdu/`：已接入 **1 个出发日（2027-01-10）** 的小范围真实快照：89 条直达交通记录（50 条航班、39 条火车），原始 JSON 和采集清单均已保存；
- `tests/`：基础冒烟测试；
- `analysis/normalize_flyai.py`：把 FlyAI 原始 JSON 标准化为 `segments.csv` 的脚本。

下一步先评估是否扩展到 5 个未来出发日，再实现方案生成、评分和图表。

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
│   ├── generator.py     # 候选方案生成（待数据接入后实现）
│   ├── metrics.py       # 直飞基线与时间价值指标
│   ├── charts.py        # 图表（待实现）
│   └── explain.py       # 规则/可选 LLM 解释（待实现）
├── data/
│   └── routes/
│       └── shenyang_chengdu/
│           ├── route.json
│           ├── segments.csv          # 标准化交通记录
│           ├── price_reference.csv   # 公开参考价/趋势
│           ├── forum_notes.csv       # 定性记录
│           └── raw/                  # 原始快照
├── analysis/
├── tests/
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

当前没有 API Key 也能启动页面；数据接入后通过环境变量/Streamlit Secrets 读取密钥，不把 Key 写入仓库。

## 路线包约定

`route.json` 保存路线、起终点、候选枢纽、日期和最大段数；`segments.csv` 是标准化交通记录。关键字段：

`segment_id, travel_date, origin, origin_code, origin_type, destination, destination_code, destination_type, mode, carrier, service_no, depart_time, arrive_time, duration_min, price_cny, source, source_url, collected_at, notes`

缺失价格保留为空，不用 0 代替；每条记录都要能追溯到来源和采集时间。

## 不在当前范围

- 地图导航、自动购票、支付、酒店/景点；
- 全国城市全覆盖；
- 复杂 AHP/TOPSIS、价格预测或黑箱排序；
- 地图作为主视觉（高德仅可在后台做位置/换乘校核）。

## 完成标准（先版本）

- 5 个未来出发日的路线证据可复现；
- 网站可展示直飞基线、候选方案、额外耗时—节省金额图、方案详情与数据来源；
- 每条推荐都能说明数字来源和局限。
