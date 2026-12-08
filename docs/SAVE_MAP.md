# 存档字段 → 解析器 → 建模阶段（映射表）

存档位置：自动识别（`python -m wlayout.cli whereis` 查看）。

候选顺序：`WIDGET_IDLE_SAVE_DIR` 环境变量 → `%APPDATA%` / `%LOCALAPPDATA%` /
`%USERPROFILE%\AppData\Roaming` → `~/.config` / `~/Library/Application Support` →
Steam Proton 前缀 → 当前目录；目录名兼容 `widget-idle-save-data` / `widget-idle`，
多个候选取 `slot-1` 最新修改的那个，找不到则回落到 `data/sample_save.json`。

文件名是 base64url(key)：`game-storage-new-active-slot` 指向当前槽位，
`game-storage-new-slot-1.json` 就是该槽位存档（明文 JSON）。

## 0. 一条命令看全部接入情况

```bash
python -m wlayout.cli inspect      # 字段体积 + 摘要 + 组件 customData
python -m wlayout.cli usage        # 时长/时段/停留/生涯总量/布局预设
python -m wlayout.cli flags        # 能力开关
```

## 1. 已解析并接入模型的字段（核心 20 个）

| 存档字段 | 解析位置 | 进入哪个阶段 | 用途 |
|---|---|---|---|
| `placedWidgets[]`（widgetId/level/mark/specialUpgrades/position/customData） | `save.load_board` | **① 结构层** | 当前棋盘、等级、刻印、升级、位置 |
| `riftWidgets[]` | `save.load_board` | ① 结构层 | Warp Pocket 里的候选组件 |
| `upgrades.gridRows` | `save.load_board` | ① 结构层 | 棋盘行数（容量 4×rows） |
| `upgrades.doctrineLevels` | `save.load_board` | **② 公式层** | Workshop 输出倍率、Synergy 连边强度、Attunement covenantScale、Flow 邻接形态 |
| `upgrades.purchasedGlobals` | `flags.derive` | ② 公式层 | 13 个幻境全局（warp_coins/rift/communion/slingshot/dead_letter/eldritch/tincture/bad_batch/mojibake/…） |
| `upgrades.jewelAttachedTo` / `widgetJewelPlus4` | `flags.derive` → `Params.jewel_iid` | ② 公式层 | 宝石：挂载组件 `final×1.04+21` |
| `upgrades.autoCursorOwned` / `autoCursorGrantedPlaytimeMs` | `flags.derive` → `Inputs` | **④ 交互层** | 自动光标（累计 169h）→ 点击率地板 |
| `upgrades.ownedAgitators` | `flags.derive` | ⑤ 待接 | conveyor / attractor |
| `settings.globalInputEnabled` | `flags.derive` → `Inputs` | ④ 交互层 | 关掉后点击/打字只算窗口内 |
| `settings.colorPalette` / `darkMode` | `save.load_board` | **⑥ 渲染层** | 配色（sakura）与暗色 |
| `historyDaily[]`（1557 条：timestamp/wps/wpsPassive/wpsActive） | `history.load` → `usage.windows` | **⑦ 验证层** | 1h/6h/24h 窗口 PPS、区间产出、主动占比 |
| `historyLongTerm[]`（21 条日线，含 `avgWpsByWidget`） | `history.load` | ② 标定 + ⑦ 验证 | **观察占比默认口径**、逐日时长、按跳变分段 |
| `statsWidgetStats{组件: 计数器}` | `interaction.measured_units` / `usage` | ③ 收入层 + ⑦ | 每次事件收益、事件频率、使用习惯 |
| `statsLifetimeWidgetStats` | 同上（生涯口径） | ③ 收入层 | 长线频率 |
| `statsIncome.byWidget`（{mantissa,exponent}） | `history.load` | ③ 收入层 | 每个组件累计收入（备选口径） |
| `statsSlotTenure{instanceId: banked{cell:ms}}` | `usage.slot_tenure` | ⑦ 习惯层 | 每台组件在每个格子的停留时长 |
| `statsPlaytimeMs` / `statsLifetimeProduced` / `statsPeakWps` | `usage.lifetime` | ⑦ 习惯层 | 生涯时长 207.8h / 累计产出 1.4e81 / 峰值 2.28e79 |
| `cursorSweepPx` | `usage.lifetime` | ⑦ 习惯层 | **光标移动 211.2M px（1016k px/h）** |
| `lifetimeCutterClicks` / `lifetimePlatesCut` / `lifetimeCharsCrushed` | `usage.lifetime` | ③ 收入层 | 76574 次点击 / 181538 板 / 163786 字符 |
| `statsWidgetStats.warp["sky:*"]` | `interaction.measured_weather_mix` | ③ 概率层 | 幻境天气实测分布 0.451/0.302/0.159/0.074/0.014 |
| `warp.obolsCaught` / `obolsGained` | `interaction.measured_catch_rate` | ③ 概率层 | 拾取率 20.5% |
| `settings.debugMode` 等调试开关 | 未接入 | — | 只影响调试热键，不进模型 |
| `boardLoadouts.slots[].layout` | `usage.loadouts` | ⑦ 习惯层 | 存档里的布局预设 |
| `chamberTreat` | `variants.groups` | ⑤ 变体层 | Chamber 零食/标定（互斥组） |
| `cursorSweepPx` | `usage.lifetime` | ⑦ 习惯层 | **光标移动距离**（211M px / 1016k px/h） |
| `statsWidgetStats.*`（冲压/时钟/粉碎机/音乐盒/熵灯/进度条/复印/负载/幻境/织机/水族箱/天气） | `usage.habits` + `participation` | ③ 收入层 + ⑦ 习惯层 | 板材/送料/过卷/字符/乱码/订单/异频/反应/加载成败/复印页+任务+传真/峰值负载/接住与错过/拉杆/饲料珍馐下潜/找回失物 |
| `ascension.salvageLevels` / `recoveries` | `ascension.derive` | **② 公式层** | `skilled_hands` 每级 ×1.1 → `Params.ascension_mult`；`warp_echo` 每级 +0.1 → `Params.warp_echo_mult`；`trip_obols` → 出行 obol |
| `ascension` + `data/ascension.json`（jC 表） | `ascension.blueprints` → `save.load_board(apply_blueprints)` | **② 公式层 + ③ 收入层** | 12 个「转生解锁的组件升级」（改变产出手段）：copier_ink→无限墨、entropy_pressure/waste_heat→熵灯、water_symbiosis→共生、load_bus→共享总线… 已解锁的会直接注入该组件的 `specials` |

## 2. 尚未接入的字段（77 个，按价值排序）

| 字段 | 内容 | 可用来做什么 |
|---|---|---|
| `mostExpensiveSession` = 1.30e81 | 最赚的一次会话产出 | 峰值校验（对应 `statsPeakWps`） |
| `greyBurn.heat` = 93.06 | 灰烬热度 | 可能是一个全局乘数（未验证） |
| `flowGold.golds[]` / `meters` | Flow 黄金产物 | 若开 Flow 教义，评率会变 |
| `operatorWeather` / `operatorForecast` | 操作员天气预报（off） | 影响天气分布，可当 ⑦ 校验 |
| `warpSong` / `warpSongEndMs` / `timeStrandKnots` | 音乐盒 eldritch 曲目与时间链 | 祝福（Bless）覆盖率 |
| `wishlist*` / `wantListChapter` | 愿望单 | 你的目标组件（策略偏好） |
| `worksTutorial` / `commissioning` | 教程与开工进度 | 新手保护期判断 |
| `pomodoroAdvance` / `tripObolsEndMs` | 番茄钟 / 出行 obol | 番茄钟实际收益 |
| `savedTotalWpS` = 7.19e40 / `savedSteadyWpS` = 3.90e40 | 最后一次保存的 WpS | 比历史采样更"当下"的量级 |
| `statsChamberPlayMs` / `statsChamberBackgroundMs` | Chamber 交互时长 | 判断 Chamber 使用强度 |
| `verbLog`（26 键） | 操作日志 | 玩法习惯（何时合成/兑换） |
| `notes`（43 项） | 游戏内笔记（任务/引导） | 引导进度 |

## 3. 字段 → 阶段的对照图

```
存档 JSON
  │
  ├─ placedWidgets/riftWidgets/gridRows ─────────────┐
  │                                                  ▼
  │                                          ① 结构层 Board
  │                                                  │
  ├─ doctrineLevels/purchasedGlobals/jewel ──────────┤
  │                                                  ▼
  │                                          ② 公式层 model.solve()
  │                                          （静态×Mark×升级×教义×邻接×加热×天气）
  │                                                  │
  ├─ statsWidgetStats/statsIncome/lifetime ──────────┤
  │                                                  ▼
  │                                          ③ 收入层 interaction.py
  │                                          （实测每次收益 × 事件频率）
  │                                                  │
  ├─ autoCursorOwned/globalInputEnabled ────────────┤
  │                                                  ▼
  │                                          ④ 交互层 Inputs / active / participation
  │                                                  │
  ├─ chamberTreat/salvageLevels ────────────────────┤
  │                                                  ▼
  │                                          ⑤ 变体层 variants.py（互斥组）
  │                                                  │
  ├─ colorPalette/darkMode ─────────────────────────┤
  │                                                  ▼
  │                                          ⑥ 渲染层 render.py
  │
  └─ historyDaily/historyLongTerm/statsSlotTenure ──▶ ⑦ 验证与习惯层
                                                     （validate / segments / usage）
```

## 4. 自检：字段有没有被引用

`inspect` 会自动扫描 `wlayout/*.py` 里是否出现该字段名，输出「已接入 / 未接入」。
改代码后重跑即可，不需要手工维护本文档的“解析位置”列。
