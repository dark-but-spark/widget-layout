# widget-layout

Widget Idle 棋盘布局的**模拟 + 优化**小工具：读存档 → 用游戏自己的公式算产出 → 搜索更好的摆法 → 出图。

- 模型不是拍脑袋的参数表：基础产出、组件尺寸、升级倍率、Mark 倍率、教义、相邻判定**全部按游戏源码的公式翻译**（旧版 3.13.37 的明文 `game.js`，见 `tools/extract_defs.py`）。
- 用你观察到的产出占比（冲压 29% / 水族箱 21% / 粉碎机 12% / 复印 11% / 时钟 9%）校准，**拟合误差 0.0pp**（`tests/` 里有断言）。
- 优化器在**合法布局空间**内搜索（棋盘 4×7，14 台组件占 27 格），结果永远不重叠、不越界、不少放组件。

## 支持的版本（口径）

| 模块 / 命令 | 游戏版本 | 口径 |
|---|---|---|
| `wlayout/model.py`（`sim`/`opt`/`upgrade`/`strategy`/…） | **旧版 3.13.37**（明文 `game.js`） | 经典模型；交互三件套 mark=×1.1、kC 兜底产出、COUPLING/kappa 校准 |
| `wlayout/newver.py`（`newsolve`/`echo`） | **新版 Dec-2025 构建**（新架构，`game_new.js`） | 新版公式的 Python 翻译：所有组件 mark=×100；滑杆巡航 / 滴水石粉碎机 才有「自身产出」；协同接收 `rate=协系数·linkStrength·rate_scale`；券→余响（Echoes） |

新版要点（详见 `wlayout/newver.py` 头部）：
- mark 倍率 = `100^(mark-1)`；协同系数 `maxFraction·lv/(lv+half)·1.1^(mark-1)`，含 `dino .06/40`；
  调谐倍率 `min(50, 1+0.02·L)`、linkStrength `1+0.05·⌊L/3⌋`。
- 滑杆巡航基准 = `75 × {4/9/16}`（普通/two_stroke/内燃）× `min(2, slingshotCvt)`；
  粉碎机滴水石基准 = `0.4·(被时间驱动?2:1)·10·2.8`。
- 冲压机每次切割协同 = `(Σ邻居 final)·linkStrength·fp(nut_cutter, lv, mk)`。
- 余响：`echo_base(pct)` 分段线性（≤40）/ 对数（>40）/ 100→1500；premium ×1.5；Piecework 固定 35；
  scrap 5、obol 8、灰域抽一次 60；Piecework 喂给目标券的阈值 basic 54% / premium 38%。

> `newver.py` 是对游戏公式的 **Python 翻译**（项目内不携带游戏源码片段）；
> 公式出处标注在新版 `docs/` 里，数值断言见 `tests/test_newver.py`。

### 打包 / 发布（Windows exe）

- 版本号单一来源：`wlayout/__init__.py` 的 `__version__`（**= 游戏版本号 3.13.37**），`pyproject.toml` 动态读取它。
- GitHub Action：`.github/workflows/release.yml`（`Release (Windows exe)`）
  - push tag `v*`（tag 必须等于 `v<__version__>`） 或 Actions 页面手动 Run workflow
  - `windows-latest` + PyInstaller `--onefile` → `widget-layout-<游戏版本>.exe`
  - 冒烟（`--version` / `sim` / `newsolve` / `echo`）→ artifact + GitHub Release
- 本地打包：`pyinstaller --onefile --name widget-layout-3.13.37 --add-data "data;data" --add-data "assets/tiles;assets/tiles" wlayout/__main__.py`

## 快速开始

```bash
# 只跑模拟/优化：标准库即可
python -m wlayout.cli sim
python -m wlayout.cli opt --objective balanced

# 需要出图：用带 matplotlib 的 Python（本机是 miniconda 的 3.14）
python -m wlayout.cli render --out out/board.png
python tools/make_report.py
```

### 存档位置：自动识别

```bash
python -m wlayout.cli whereis      # 看识别到哪个目录、还有哪些候选
```

识别顺序（多个候选同时存在时取 `slot-1` **修改时间最新**的）：

1. 环境变量 `WIDGET_IDLE_SAVE_DIR`（手动指定目录）
2. `%APPDATA%` / `%LOCALAPPDATA%` / `%USERPROFILE%\AppData\Roaming`
3. `~/.config`、`~/Library/Application Support`（macOS）
4. **Steam Proton 前缀**：`…/steamapps/compatdata/*/pfx/drive_c/users/*/AppData/{Roaming,Local}`
5. 当前工作目录

目录名候选：`widget-idle-save-data` / `widget-idle` / `Widget Idle` / `widget_idle`，
兼容 `game-saves-v1` 子目录与外层目录两种布局。都找不到就回落到 `data/sample_save.json`。
文件名是 base64url 编码的 key（`game-storage-new-slot-1.json` 就是槽位 1）。

## 命令

| 命令 | 作用 |
|---|---|
| `sim` | 打印当前布局的逐组件产出、协同倍率、占比、以及存档里的观察占比；`--json` 存文件 |
| `usage` | 使用习惯：逐日时长 / 24h 时段分布 / 组件停留时长 / 1h-6h-24h 窗口 |
| `localcheck` | 当前布局是不是局部最优（枚举所有单步移动） |
| `segments` | 历史按跳变分段（不跨跳变混算），分段看 PPS 构成 |
| `inspect` | 盘点存档里还能解析什么（成就/笔记/票券/教程/customData…） |
| `validate` | 用日线分项产出验证模型：逐组件 MAE 与 Spearman 排序一致性 |
| `strategy` | **跑一个完整最优策略**：变体 → 布局 → 升级 → 转生 → Pocket → 灵膏 → 玩法 |
| `advice` | **一眼看完**：收入权重 / 布局能改多少 / 升级 ROI / 灵膏账 / 主动玩法 |
| `interaction` | 每组件收入建模：实测每次收益 × 事件频率、输入速度、能力解锁、概率 |
| `active` | 主动意愿：注意力预算的最优分配与边际换算率 |
| `history` | 打印存档里的历史：最近采样 WpS、日线表（avgWps/peak/active 小时/totalEarned）、按组件占比 |
| `calibrate --obs "..."` | 用观察占比重新拟合 `kappa` |
| `render --out x.png` | 渲染棋盘 + 占比条形图（含观察值红点）；配色取自存档 `settings.colorPalette`；`--fit cover/contain/stretch` 控制贴图适配 |
| `opt --objective idle\|click\|typing\|obol\|balanced\|income` | 优化并给移动清单；`income` 用实测「真实收入 ÷ 被动产出」加权；`--render` 出图 |
| `tools/make_report.py` | 一次生成 `out/report.md` + 五张图 |

`opt` 参数：`--packings`（枚举多少种形状拼法，默认 200）、`--iters`（退火步数，默认 1600）、
`--runs`（细调起点数）、`--topk`。

## 优化器：两段式

1. **拼法枚举**：把「形状多重集合」（5×1×1、3×1×2、3×2×1、1×2×2、1×3×1、1×1×3）在 4×7 棋盘上
   回溯枚举合法拼法（位掩码 + 去重，约 1 秒出 200 种）。棋盘 27/28 格几乎满盘，
   这一步才是真正的自由度来源。
2. **槽位分配 + 细调**：同形状槽位之间做爬山交换；再对最好的几组做**合法步模拟退火**
   （交换两块 / 挪到空锚点，每步校验重叠与越界），最后保留最优。

## 模型：哪些是游戏原样，哪些是近似

### 直接来自源码（数值可在 `data/widgets.json` 核对）

| 项 | 公式 | 源码位置 |
|---|---|---|
| 基础产出 | `baseProduction`（0 的交互型用 `kC`：cutter 1 / slider 75 / crusher 10） | `ZJ` 定义表、`kC` |
| 组件尺寸 | `width × height`（dino 3×1、clipboard 2×2、char_crusher 1×2、warp_salve 1×3…） | `ZJ` |
| 等级 | `× max(1, level)` | `_Cs`：`F.baseProduction*W*G*V*…` |
| Mark | `× 100^(mark-1)` | `Wvt=100`、`qO()` |
| 升级 | `× ∏ effectValue` | `specialUpgrades[].effectValue` |
| 教义 Workshop | `(1+0.01L) × ∏milestone × 2^尾段` | `$O()` |
| 教义 Synergy | `1+0.05·⌊L/3⌋`；L≥198 斜向连边；L≥117 热共振 | `Sg()`、`dOt/AOt/fOt` |
| 相邻判定 | 按 w×h 占格取邻域（斜向教义开启时八邻） | `Gl()/EOt()/Uws()` |
| 加热 | 滑杆 → 相邻水族箱 ×1.45 | `cool-running` 温度曲线 |

### 近似（明确标注，可调）

- **协同是事件式结算**（`k_t()` 里用累加器 × `fp()` 速率）。静态建模用 `model.COUPLING` 的
  **每邻居等效权重**（按 `fp()` 的 `maxFraction × Tws` 量级给初值）。
- **手动点击/打字、幻境天气、灵膏、操作员**等动态全局乘数不在存档里，统一吸收进
  **按组 `kappa`**（`data/kappa.json`），用观察占比拟合。
- `warp_*` 的幻境符产出不在存档里，用标称值 + 幻境簇耦合建模（只用于 `obol` 目标排序）。

## 校准效果（`sim` 默认即用 `data/kappa.json`）

| 组件 | 观察 | 模型 |
|---|---:|---:|
| 冲压 | 29.0% | 29.0% |
| 水族箱 | 21.0% | 21.0% |
| 粉碎机 | 12.0% | 12.0% |
| 复印 | 11.0% | 11.0% |
| 时钟 | 9.0% | 9.0% |
| 其余 | 18.0% | 18.0% |

绝对量级用 `--pps` 对齐（默认 1e41，和你报的 9e40~1e42 一致）：`p.global_mult = pps / 模型总量`。

**观察值从哪来**：默认**直接读存档**（`wlayout/history.py`）：

| 存档字段 | 内容 |
|---|---|
| `statsIncome.byWidget` | 每个组件的累计收入（mantissa/exponent）→ 默认占比口径 `--obs-source income` |
| `historyLongTerm[].avgWpsByWidget` | 每天的平均 WpS 分项 → `--obs-source daily --obs-days N` |
| `historyDaily`（1499 条） | 采样序列：`timestamp / widgets / wps / wpsPassive / wpsActive`，最后一个采样的 `wps` 就是当前 PPS |
| `statsWidgetStats` / `statsLifetimeWidgetStats` | 交互计数（`platesCut`、`heatGauges`、`feedHits`、`longestStreak`…） |

```bash
python -m wlayout.cli history --days 7          # 看历史与两种口径的占比
python -m wlayout.cli sim                       # 占比/PPS 都从存档读
python -m wlayout.cli sim --obs "冲压=31,水族箱=20,粉碎机=12"    # 手动覆盖
python -m wlayout.cli sim --obs-source daily --obs-days 3       # 用最近三天日线
python -m wlayout.cli sim --no-obs-from-save --pps 1e41         # 退回内建默认
```

### 幻境符系统（`warp_machine` / `warp_augur` / `warp_salve`）

这三台的 `baseProduction` 都是 0，产出完全来自幻境符机制，模型按源码分三种处理：

| 组件 | 机制 | 公式（game.js） |
|---|---|---|
| **占候仪** | **相位变化时一次性爆发** | `burst = boardWpS × min(5000, oDs[新天气] × (1+0.11·ln(level)) × covenantScale) × warpEcho`，`oDs = {veiled .34, seeping 1.35, unstable 5.06, breach 16.87, incursion 40.49}`（秒数），每变一次发一次，记到 `warp_augur` 名下 |
| 织机 | obol 生成速度 | `Fq[state].obolSpeedMultiplier`：`veiled/seeping ×1`、`unstable ×2`、`breach/incursion ×4` |
| **灵膏** | **兑换器，WpS 产出恒为 0，但会消耗产出换 obol** | `widgets_to_obols`：`obols = widgets / max(WpS×600, 1e6) × mult`；档位 `_C = {infusion 30min×1.05, steeping 1h×1.10, cure 2h×1.18, deep_cure 4h×1.30}`；容量 `maxObols×(1+0.4·ln level)` |

天气自然分布 `vzt = {veiled .45, seeping .30, unstable .17, breach .07, incursion .01}`（源码常量）。

```bash
python -m wlayout.cli sim                                     # 默认用 vzt 分布
python -m wlayout.cli sim --weather-mix "incursion=1"          # 假设一直 Incursion
python -m wlayout.cli sim --weather-mix "breach=.3,unstable=.4,seeping=.3"
```

占候仪的相位间隔无法从存档读到，用观察占比反解（二分）：当前拟合结果 **≈107 秒（1.8 分钟）**，
即 `epoch_seconds`；改 `--obs` 时会自动重解。

另外，冲压/粉碎机/滑杆的邻接协同是 **`加邻居产出 × rate`**（`NCe = neighbor.final × rate`），
不是"乘自己"。所以把零产出的灵膏贴到冲压旁边**一点收益都没有**。

### 灵膏兑换账（每小时 1 次）

```bash
python -m wlayout.cli salve --tier steeping            # 档位/容量/每小时账
python -m wlayout.cli salve --obols 6.6 --per-hour 1   # 指定每次换多少
```

换算关系（每枚 obol = `max(WpS×600, 1e6) / mult` 的产出）：

| 档位 | 时长 | 倍率 | 容量(obol) | 每小时能"白嫖"多少 obol |
|---|---|---:|---:|---:|
| infusion | 30min | 1.05 | 5×(1+0.4ln n) | 6.30 |
| steeping | 60min | 1.10 | 7×(1+0.4ln n) | 6.60 |
| cure | 120min | 1.18 | 10×(1+0.4ln n) | 7.08 |
| deep_cure | 240min | 1.30 | 14×(1+0.4ln n) | 7.80 |

> "白嫖"= 把这一小时的产出全部拿去换。超过这个数就是净亏损（吃老本）。
> 灵膏要留着换 obol，所以 `--park-idle` **不会**收走它。

## 布局能涨多少 vs 升级能涨多少

```bash
python -m wlayout.cli upgrade            # 升级 ROI 表 + 布局天花板
```

实测量级（当前存档）：

| 手段 | 幅度 | 说明 |
|---|---|---|
| 重新摆位（本工具） | **+10% ~ +26%** | 只改邻接协同那一项（每邻居 +0.10~+0.45） |
| 布局理论天花板 | **×1.77** | 假设每台都贴满最强协同（实际做不到这么多） |
| 等级 +1 | +0.1% ~ +0.3% | 成本 `baseCost×levelCostScale×1.15^level`，冲压只要 6.7e6 |
| 特殊升级 | 视 `effectValue` | 成本随 Mark 缩放：`ceil(cost×100^(mark-1)×0.25)` |
| **Mark +1** | **+700% ~ +2400%** | `qO(mark)=100^(mark-1)`，单个组件直接 ×100 |

⇒ **大产出变化几乎全来自升级（尤其 Mark）**，布局是二阶杠杆，天花板就是 ×1.77。
`opt` 开头会打印这个天花板，`upgrade` 会把两条路放在同一张表里比。

## 优化结果（`out/report.md`，`--packings 200 --iters 1600`）

| 目标 | 优化前 | 优化后 | 提升 |
|---|---:|---:|---:|
| idle | 1.150 | 1.270 | **+10.5%** |
| click | 1.200 | 1.462 | **+21.9%** |
| typing | 1.200 | 1.511 | **+25.9%** |
| obol | 1.150 | 1.372 | **+19.3%** |
| balanced | 2.900 | 3.228 | **+11.3%** |

> 分数是「各通道 / 基线值」的加权和，无量纲；提升幅度即产出提升幅度。
> 只靠挪动/交换（不换拼法）时 click 只有 +1.3%，加入拼法枚举后到 +21.9%——满盘下"换拼法"才是关键。

## 贴图渲染（用游戏里的贴图）

`render` 会自动使用 `assets/tiles/<组件>.png` —— **仓库里这 16 张是 AI 生成的替代图**
（游戏原图在加密的 `assets.pak` 里拿不到，见 `docs/ART.md`），
没有贴图时回退到「白色圆角卡片 + 通道色图标 + 占比」
（视觉上贴近游戏原风格）；`--no-sprites` 可强制回退样式。

### 生成贴图 → 处理 → 渲染

```bash
# 1) 生成（提示词见 docs/PROMPTS.md / data/prompts.json），按 <kind>.png 命名
# 2) 处理：抠掉暖白背景 + 缩到 512 长边（33.9 MB → 2.5 MB）
python tools/prepare_tiles.py
# 3) 渲染：有 assets/tiles/<kind>.png 就自动贴图，透明区会露出卡片底色
python -m wlayout.cli render --out out/board.png          # 贴图默认 cover（裁切填满，不变形）
```

**游戏本体的画法**（详见 `docs/ART.md`）：组件棋子是**烘焙 PNG**，路径
`assets/baked-widget-chips/<配色板>/<组件>.png`（新版 24 套配色 × 20 个美术 id = 480 张）；
程序化 SVG 只用于宠物/印章。这些 PNG 在加密的 `assets.pak`（`WIPAK002`，熵 8.0）里，
全盘扫描 389 MB 无任何 PNG/RIFF/WEBP 命中，内存里也只有解码后的位图，所以贴图只能从**截图**切：

```bash
python tools/grab_window.py --out assets/shot.png --maximize       # 抓窗口（临时最大化，截完还原）
python tools/slice_board.py --shot assets/shot.png --rect x,y,w,h        --grid-preview assets/grid_overlay.png                      # 先看网格对齐
python tools/slice_board.py --shot assets/shot.png --rect x,y,w,h   # 对齐后正式切片
```

> 当前游戏窗口是 514×899，只露出棋盘的一部分，所以默认图仍是卡片样式；
> 拿到一张能看全 4×7 棋盘的截图后跑上面两条命令，全部渲染图就会换成真实贴图。

## 生成贴图（按模块含义出图）

拿不到游戏内的烘焙 PNG，那就按每个组件的**含义**自己生成一套（风格统一、比例匹配占格）：

```bash
python tools/prompt_pack.py                       # 打印全部提示词
python tools/prompt_pack.py --only water          # 只看某一个
python tools/prompt_pack.py --sheet               # 4×4 总览图提示词（一次出 16 个，风格最一致）
python tools/prompt_pack.py --format csv --out assets/prompts.csv   # 批量出图用
```

- 提示词源：`data/prompts.json`（每条 = 该组件的游戏内描述 → 画面主体 + 统一风格块 + 负面词）
- 成品文档：`docs/PROMPTS.md`（含画布比例表：1×1 → 1:1、1×2 → 1:2、3×1 → 3:1、1×3 → 1:3）
- 生成后按 id 命名丢进 `assets/tiles/<id>.png`，`render` 自动使用；建议透明背景、不要带卡片边框

## 使用习惯（存档能读出来的"你怎么玩"）

```bash
python -m wlayout.cli usage            # 时长/时段/停留/窗口份额/组件特色统计
python -m wlayout.cli localcheck       # 当前布局是不是局部最优
```

| 数据 | 来源 | 当前实测 |
|---|---|---|
| 1h / 6h / 24h 窗口 PPS | `historyDaily`（滚动 24h 缓冲） | 1.22e42 / 5.58e41 / 2.99e41，主动占比 76%/70%/65% |
| 游玩时段分布 | `statsWidgetStats.desk["hour:0..23"]` | 峰值 17 点（3.98h），累计 43.7h |
| 最长单次会话 | `desk.longestSessionMs` | 13.5h |
| 逐日时长 | `historyLongTerm[].activeMs` | 8.6 ~ 14.6 h/天 |
| 每台组件在每个格子的停留 | `statsSlotTenure[].banked` | 冲压换过 10 个格子、水族箱 76.7h 没动 |
| 组件特色计数 | `statsWidgetStats` | 板材切割/击键/下潜/传真/合成… |
| 最近事件份额 | `out/watch.csv`（采样器） | 需要先跑 `tools/watch.py` |

> 光标移动距离：存档没有全局光标计数。相关的只有 `dino.distance`（跑动距离）、
> `warp.touches`（幻境触碰次数）；滑杆的 `distance`（Distance dragged）只在用过滑杆后才会出现。

## 互斥变体（幻境/教义形态）：也能当优化目标

```bash
python -m wlayout.cli variants              # 列出互斥组与当前选择
python -m wlayout.cli variants --compare    # 每种组合各跑一次优化，比得分
```

| 组 | 变体 | 来源 | 效果 |
|---|---|---|---|
| `adjacency` | `synergy`（默认密度） | `doctrineLevels.flow = 0` | 邻居全算，越挤越强 |
| `adjacency` | `flow` | `doctrineLevels.flow > 0` | **只算最强 3 个邻居 + 拥挤惩罚**（源码原话） |
| `skin` | `plain` / `brand` | `purchasedGlobals: warp_tincture` | 幻境染色品牌变体 |

实测组合对比（当前存档）：

| 组合 | 得分 |
|---|---|
| synergy + plain | 3.6029 |
| **synergy + brand（你现在）** | 3.6029 |
| flow + plain | **3.6307** |
| flow + brand | 3.6307 |

→ 若把 Flow 打开，当前布局下模型分反而略高（+0.8%），因为 Flow 会惩罚拥挤、奖励留白。

## 存档里的能力开关（会影响计算）

```bash
python -m wlayout.cli flags
```

| 开关 | 存档位置 | 影响 | 状态 |
|---|---|---|---|
| Attunement 等级 | `doctrineLevels.attunement` | `covenantScale = min(50, 1+0.02·L)`，乘占候仪爆发与复印产出 | ✅ 已接入（当前 **318 → ×7.36**） |
| 宝石 | `jewelAttachedTo` / `widgetJewelPlus4` | 挂载组件 `final×1.04+21` | ✅ 已接入（当前挂在**时钟**上） |
| 全局输入 | `settings.globalInputEnabled` | 关掉后点击/打字只在窗口内算 | ✅ 已接入（当前**开**） |
| 自动光标 | `autoCursorOwned` + `autoCursorGrantedPlaytimeMs` | 自动点击，不需要人操作也出板材 | ✅ 已接入（累计 **169h**，给点击率加地板 300/h） |
| 幻境系全局 | `purchasedGlobals` | `warp_coins/rift/communion/slingshot/dead_letter_office/eldritch_tincture/bad_batch/mojibake/20000_leagues` 各开一套机制 | ✅ 列出（当前全开） |
| 转生 salvage | `ascension.salvageLevels` | 永久加成（covenant 2、obols 3、luck 2…） | ⚠ 仅列出，未接数值 |
| 搅拌器 | `ownedAgitators` | `conveyor` / `attractor` | ⚠ 未接入 |

## 口径与验证

- 观察占比默认取**最近一天**的 `historyLongTerm.avgWpsByWidget`（`--obs-source daily`）：
  用日线校准比用累计收入 `statsIncome` 更贴近当前布局（`validate` 实测 MAE 1.9pp vs 5.2pp）。
- `python -m wlayout.cli validate --days 5` 会给出每天逐组件 MAE 与 Spearman ρ
  （当前最新一天：**1.9pp / ρ 0.669**）。

## 交互 / 概率 / 主动意愿

详见 `docs/INTERACTIONS.md`。三条命令：

```bash
python -m wlayout.cli interaction              # 每次收益 × 事件频率 + 能力解锁 + 概率
python -m wlayout.cli interaction --clicks-per-hour 3000 --slide-px-per-ms 1.5
python -m wlayout.cli active --minutes 10      # 10 分钟注意力怎么分配最划算
python -m wlayout.cli advice                   # 汇总：布局 / 升级 / 灵膏 / 主动玩法
python -m wlayout.cli opt --objective income   # 用实测「真实收入 ÷ 被动产出」给组件加权再优化
```

- **概率**：老虎机走蒙特卡洛（并和解析期望交叉验证），天气分布/拾取率走期望（都从存档实测）。
- **主动意愿**：只统计必须盯着做的操作（滑杆、老虎机、拾取、喂 Obol、番茄钟、恐龙），
  冲压点击 / 粉碎机打字属于背景可触发，不算；输出每动作次数、边际换算率与收益曲线。


## 给别人测试（不需要装游戏）

仓库自带一份**脱敏的示例存档** `data/sample_save.json`：没有本机存档时会自动用它
（stderr 会打一行提示），所以直接 clone 就能跑通全部命令。

```bash
git clone https://github.com/dark-but-spark/widget-layout
cd widget-layout

python -m wlayout.cli sim            # 产出拆解（会自动加载示例存档）
python -m wlayout.cli strategy       # 一条命令跑完整最优策略
python -m wlayout.cli advice         # 一页汇总
python -m wlayout.cli validate       # 用日线数据验证模型（示例档也有 6 天日线）
python tools/check.py --fast         # 自检：单测 + 14 条命令冒烟
```

有真实存档时用 `--save` 指过去（或直接放默认位置，工具会自动找到）：

```bash
python -m wlayout.cli sim --save "path/to/game-storage-new-slot-1.json"
```

**希望帮忙测的点**

| # | 场景 | 怎么算通过 |
|---|---|---|
| 1 | 任意 Python 3.10+ 环境 | `python -m unittest discover -s tests` 不报错（无存档时多数用例 skip 属正常） |
| 2 | 你的存档能解析 | `python -m wlayout.cli sim` 打印出逐组件产出、占比、观察占比两列 |
| 3 | 模型是否贴近实际 | `python -m wlayout.cli validate --days 3` 的 MAE / Spearman 是否在你可接受范围 |
| 4 | 布局建议是否可操作 | `python -m wlayout.cli opt --objective balanced` 的移动清单能否在游戏里照做 |
| 5 | 交互/概率接口是否合理 | `python -m wlayout.cli interaction`、`expect`、`participation` 的数字是否符合你的体感 |
| 6 | 渲染 | `pip install matplotlib pillow` 后 `python -m wlayout.cli render --out out/board.png` |

反馈时请附：`python --version`、出问题的命令 + 报错、以及（可选）你的存档里
`upgrades.doctrineLevels` 与 `historyLongTerm` 的形状（不要贴完整存档）。

## 文档

| 文档 | 内容 |
|---|---|
| `docs/ARCHITECTURE.md` | **整体算法**：五层模型 + 优化器三阶段 + 决策/验证命令 |
| `docs/SAVE_MAP.md` | **存档字段映射**：每个字段解析到哪、进了哪个建模阶段、哪些还没接 |
| `docs/INTERACTIONS.md` | 交互/概率/主动意愿/参与强度/后台采样器 |
| `docs/ART.md` | 美术来源（烘焙 PNG、配色板）与为什么拿不到贴图 |
| `docs/PROMPTS.md` | 生成贴图的提示词 |

## 目录

```
wlayout/
  defs.py        组件定义（尺寸/基础产出/升级倍率）+ 通道映射
  save.py        存档读取 → Board（含 Pocket 组件、教义等级）
  model.py       产出计算：源码公式 + 相邻/加热/耦合 + kappa 校准
  optimizer.py   wire-mask 贪心解码 + 合法步退火/爬山
  render.py      matplotlib 渲染（棋盘 + 协同连线 + 占比对比）
  cli.py         命令行入口
data/
  widgets.json   从 game.js 提取的 16 个组件定义
  doctrines.json 四条教义配置
  kappa.json     校准系数
tools/
  extract_defs.py / extract_doctrines.py   提取脚本（只读旧版 game.js）
  make_report.py                           一键出报告
tests/test_model.py                        13 项回归测试
out/                                        报告与渲染图
```

## 测试

```bash
python -m unittest discover -s tests -v      # 15 passed
```

覆盖：组件尺寸/基础产出、Mark 与教义公式、尺寸感知的相邻判定、重叠检测、加热倍率、
复印墨水耦合、**校准拟合误差 <1pp**、PPS 量级对齐、解码合法性、拼法枚举正确性（形状数量一致、
无内部重叠、不越界）、优化结果合法性（不少放）、四个目标给出不同布局、PNG 渲染。

## 已知限制

- 协同用等效权重近似；若你希望更准，把某次改动前后的实际占比给我，可以反解 `COUPLING`。
- 只有一个存档槽位、单一棋盘尺寸（4×7，来自 `upgrades.gridRows`）。
- 不考虑组件朝向、锁定/不可移动标记。
