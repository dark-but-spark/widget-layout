# 项目整体算法

> 目标：**从存档复现游戏的产出计算 → 用它做布局/升级/玩法决策**，并且每一步都能用存档数据验证。

## 0. 一句话

```
存档 → (结构/公式/收入/交互/变体) 五层模型 → 优化器 → 建议 + 验证
```

不是"拟合一个黑箱"，而是**把游戏的公式逐条搬过来**，只对无法从存档还原的部分做参数标定。

## 1. 五层模型

### ① 结构层（`save.py`）
- 读 `placedWidgets` / `riftWidgets` / `gridRows` → `Board`
- 每台组件带 `kind / level / mark / specials / x / y / 尺寸`
- 合法性：`overlaps()` / `out_of_bounds()`，棋盘 `4 × rows`（28 格）

### ② 公式层（`model.py`）—— 产出怎么算

```
final = base × level × Mark(m) × ∏specials × workshop(L)
      × (1 + Σ邻接耦合) × 加热 × 天气因子
      + 辐射项（冲压/粉碎机/滑杆：Σ 邻居产出 × rate）
      + 占候仪相位爆发（boardWpS × 秒数 / 相位间隔）
```

- `Mark(m) = 100^(m-1)`、`workshop = (1+0.01L)×∏milestone×2^tail`
- 邻接：按 w×h 占格，斜向由 synergy≥198 决定；**Flow 教义**改成"只算最强 3 个 + 拥挤惩罚"
- 加热：滑杆→水族箱 ×1.45；幻境组件 ×天气因子（实测分布）
- 参数 `kappa`（按组）与 `epoch_seconds` 用观察占比**交替拟合 3 轮**

### ③ 收入层（`interaction.py`）—— 事件怎么变钱

```
每次收益 = 累计收入 ÷ 事件计数        （实测，来自 statsIncome / statsWidgetStats）
事件频率 = 事件计数 ÷ 活跃小时        （历史）或输入假设（交互类）
产出/小时 = 每次收益 × 事件频率
```

- 输入速度接口：`clicks/h`、`keys/h`、`slide px/ms`、`spins/h`、`jumps/h`
- 概率：老虎机 **蒙特卡洛**（与解析期望交叉验证）、天气分布/拾取率走**期望**
- 能力解锁：`UNLOCK_EFFECTS`（13 条）→ 当前生效的交互参数

### ④ 交互层（`active.py` / `participation.py`）
- **主动意愿**：只收"必须盯着做"的动作（滑杆/老虎机/拾取/喂 Obol/番茄钟/恐龙），
  按"每分钟收益"做贪心分配注意力预算，输出边际换算率
- **参与强度**：把"有多肝"做成一维标量，`active` 线性、`semi` 0.7 次方、
  `background` 半量、`idle` 恒定

### ⑤ 变体层（`variants.py`）
- 互斥组：`adjacency`（synergy / flow）、`skin`（plain / brand）
- 每组只能选一个；`--compare` 枚举组合各跑一次优化

## 2. 优化器（`optimizer.py`）

**问题**：4×7 棋盘、16 台组件（29 格 > 28 格）→ 既要**选**（放哪几台）又要**摆**（放哪格）。

**算法**（三个阶段，WireMask-BBO 思路 + 装箱约束）：

```
1) 拼法枚举（enumerate_packings）
   把"形状多重集合"在 4×7 上用位掩码回溯枚举出合法拼法（去重，限 200 种）

2) 槽位分配（assign_to_packing）
   同形状槽位之间做交换爬山，决定"哪台进哪个槽"

3) 合法步搜索（anneal + hill_climb）
   · 初值：纯随机布局 EA(100) 取优（论文 s0）→ 用它的顺序跑 wire-mask 贪心解码
   · 退火：交换两块 / 挪到空锚点，每步校验重叠与越界
   · 爬山：**best-improvement**（扫完所有单步再走最优）
```

**约束与策略**（`Constraints`，以罚分注入统一打分）：
- `--must-include` 必须上盘、`--forbid` 不许上盘
- `--must-adjacent "water:clipboard"` 必须相邻（以形补形/无限墨）
- `--prefer "warp_:2.0"` 策略偏好（幻境收集手段尽量多）
- `--auto-pocket` 装不下时自动决定留哪台在 Pocket
- `--park-idle` 收走零产出组件（灵膏除外）

**目标函数**：
- `idle/click/typing/obol`：按通道加权（各自归一化）
- `income`：权重 = **实测真实收入占比 ÷ 被动产出占比**（中位数归一，夹 [0.05,100]）
- 天花板：`upgrades.headroom()` 给出"贴满最强协同"的理论上限（×1.1~1.8）

## 3. 决策与验证

| 命令 | 作用 |
|---|---|
| `opt` | 布局优化（含约束/冷启动/auto-pocket） |
| `advice` | 一页汇总：布局 / 升级 ROI / Pocket / 灵膏 / 主动玩法 |
| `upgrade` | 等级 / Mark / 特殊 / 教义的 ROI 排序 |
| `variants --compare` | 互斥变体组合寻优 |
| `expect` | 当前放置下的期望触发频率（自动/半自动/主动| `participation` | 参与强度 → 收入曲线 |
| `validate` | 用日线分项产出验证：逐组件 MAE + Spearman ρ |
| `localcheck` | 当前布局是不是局部最优（枚举所有单步） |
| `usage` / `segments` / `inspect` / `flags` / `history` / `watch` | 存档解析与习惯分析 |

## 4. 已知边界

1. **老虎机符号权重**是配置表（`MACHINE_SYMBOLS`），不是从打包代码抠出来的精确值。
2. `ascension.salvageLevels`（转生永久加成）只列出、未接数值。
3. Flow 的拥挤惩罚系数（0.05）是估计值，源码只给了定性描述。
4. `historyDaily` 只是最近 24h 的滚动缓冲；长线用 `historyLongTerm`。
5. 模型对"同一摆法"是确定性的；随机性只在优化器（多种子）。
6. **变体不是"每个组件一个互斥版本"**：目前只有全局/教义级的两组
   （邻接形态 synergy/flow、幻境染色 plain/brand），组件级互斥在旧版源码里没有字段。
