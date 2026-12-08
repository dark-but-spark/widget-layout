# 交互 / 概率 / 主动意愿：组件收入建模

> 代码：`wlayout/interaction.py`（输入接口、概率、实测）、`wlayout/active.py`（主动意愿）
> 命令：`python -m wlayout.cli interaction` / `... active`

## 1. 收入从哪来（16 个组件）

| 组件 | 收入来源 | 关键接口 |
|---|---|---|
| 冲压 nut_cutter | 点击（**背景可触发**） | `click_unit = Jle()`；实测 `platesCut` |
| 时钟 clock | 被动 + 对齐事件 | 被动在 `sim`；事件 `minuteAlignments` |
| 粉碎机 char_crusher | 打字（**背景可触发**） | `k_t()` 结算；实测 `charsCrushed` |
| 音乐盒 jukebox | 被动 | 播放时长 `listenedMs` |
| 滑杆 thermal_slider | 主动甩动 | `uk`/`iRt()` 速度→功率（1~2） |
| 水族箱 water | 被动 | 喂食 `pellets`、下潜 `dives` |
| 番茄钟 pomodoro | 主动回收 | `tripsCompleted` |
| 复印 clipboard | 自动节拍 + 墨水通道 | `pageCadenceMs`、`permanentPageMult` |
| 负载 load | 被动 + 负荷事件 | `load_duty_cycle` ×3 |
| 恐龙 dino | 主动跳跃 | `dino_jump_bounty` 20/80 分 |
| 熵灯 screen_time | 被动 + 反应事件 | `collects` |
| 天气 weather | 被动 | `catches` |
| 进度条 loading_bar | 被动 | `loadsFinished` |
| 织机 warp_machine | 概率（老虎机） | `machine_*` 升级 |
| 占候仪 warp_augur | 相位爆发 | `cDs()`（见 README 幻境符系统） |
| 灵膏 warp_salve | 兑换器（消耗产出换 obol） | `qCe()` |

**被动部分**由 `sim` 的静态 × 协同 × 加热算；**交互部分**由本模块算。

## 2. 输入速度接口（`Inputs`）

```python
Inputs(clicks_per_hour=1200, keys_per_hour=6000, slide_px_per_ms=1.0,
       slide_seconds_per_hour=120, spins_per_hour=240, jumps_per_hour=600,
       tricks_ratio=0.5, obol_catch_ratio=0.205)   # 拾取率默认用存档实测
```

源码对应常量：

| 常量 | 值 | 作用 |
|---|---|---|
| `uk.startPxPerMs` | 0.3 | 滑动速度低于此无加成 |
| `uk.capPxPerMs` / `capRatio` | 2.0 / 2.0 | 速度到 2px/ms 时功率 ×2 |
| `uk.cruiseMaxPxPerS` | 900 | 巡航速度基准（`ECs()`） |
| `pageCadenceMs` | 6000→2000（servo） | 复印节拍 |
| `dino_jump_bounty` | 20 / 80 | 跳跃 / 空中特技分数 |

## 3. 能力解锁接口

`UNLOCK_EFFECTS`：升级 id → 它改哪个交互参数（12 条，覆盖复印/老虎机/恐龙/负载/滑杆）。
`unlock_effects(owned)` 给出**当前生效**的参数；`locked_unlocks(kind, owned)` 列出
「还没买但条件已满足」的升级。`upgrade` 命令再用成本曲线算 ROI。

实测当前已解锁：复印节拍 1500ms、每页 ×2、4 墨道、无限墨；恐龙特技 +80、额外一命；负载 ×3；滑杆上限 ×2 + 后台跟踪。

## 4. 概率

| 机制 | 方法 | 实现 |
|---|---|---|
| 老虎机三连（Eye/Water/Shell/Bolt/Blank，权重 3/4/5/6/8）+ jackpot ×30 | **蒙特卡洛** | `machine_ev_mc()`；解析解 `machine_ev_analytic()` 交叉验证 |
| 幻境天气分布 | **期望** | `measured_weather_mix()`：存档 `sky:*` 计数，实测 0.450/0.302/0.159/0.074/0.014 ≈ 源码 `vzt` 0.45/0.30/0.17/0.07/0.01 |
| 幻境符拾取率 | **期望** | `obolsCaught / obolsGained`，实测 20.5% |
| 复印 CMYK 通道 / 卡纸 | 期望 | 节拍 × 通道数 |

MC 与解析的一致性有测试保证（4 万次，误差 < 5×标准误）。

## 5. 实测接口（最硬的一层）

存档 `statsWidgetStats` / `statsLifetimeWidgetStats` 给每个组件的事件计数，
`statsIncome.byWidget` 给累计收入，于是：

```
每次收益 = 累计收入 ÷ 事件计数          （measured_units）
事件频率 = 事件计数 ÷ 总活跃小时        （historic_rate，活跃小时来自 historyLongTerm.activeMs）
每小时产出 = 每次收益 × 事件频率
```

实测每个事件的价值（当前存档）：水族箱 2.48e43/pellet、复印 4.7e42/page、
熵灯 2.3e42/collect、冲压 3.8e40/cut、粉碎机 3.5e40/char、织机 1.7e40/pull。

> 这套口径自洽：所有组件加起来 ≈ 累计收入 ÷ 活跃小时。改输入速度时，
> 交互型组件会额外给一列「假设输入后」的值（其余组件频率来自历史，不受影响）。

**注意**：`per_event` 是跨整个存档历史的平均值（WpS 涨了几十个数量级），
所以在 `active` 里会换算成"当前量级"：
`per_event_now = 该组件当前产出 ÷ 历史事件频率`，这样主动收益才能和现在的全盘产出直接比。

## 6. 主动意愿模型

**只有必须盯着做的操作才进表**；冲压点击、粉碎机打字属于「背景可触发」，被排除：

| 动作 | 时间成本 | 收益来源 |
|---|---|---|
| 滑杆甩动 | 0.8s | 功率倍率 × 自身秒产出 |
| 老虎机转动 | 3.0s | 实测每次收益 / EV |
| 幻境符拾取 | 1.2s | 实测命中率 |
| 占候仪喂 Obol | 6.0s | 拨到 Incursion 的爆发差 |
| 番茄钟回收 | 2.0s | 实测 tripsCompleted |
| 恐龙跳跃 | 0.35s | 实测 jumps |

模型：给定 **每小时愿意投入的注意力分钟数** 和 **耐心系数**，
按「单位注意力收益」贪心分配，输出：

- 每个动作做几次、占多少分钟、贡献多少（收益按当前量级归一）；
- 总收益与 **边际换算率**（再多 1 分钟注意力值多少）——这就是"主动意愿价格"；
- 注意力-收益曲线（`willingness_curve`），用来看拐点。

## 7. 已知限制

- 老虎机的符号权重是**可配置表**（`MACHINE_SYMBOLS`），不是从打包代码里抠出来的精确权重；
  有实测 `pulls / biggestWin` 后可以直接替换。
- 滑杆没有独立计数器，`whatif` 只能给功率倍率，不能给"每小时甩多少次"的绝对值。
- `pagesPrinted` 与 `faxesSent` 口径不同，复印的每次收益可能含传真分量。

## 8. 参与强度（participation）

`wlayout/participation.py` 把「玩家有多肝」做成一个标量 `Participation(intensity)`：

- `intensity = 1.0` = 存档里的日常强度（各机制频率 = 实测历史频率）
- `active` 类线性缩放（要盯着做，肝就多）
- `background` 类半量（顺手做，状态影响小）：`1 + (i-1)×0.5`
- `idle` 类不受影响

```bash
python -m wlayout.cli participation                 # 机制清单 + 强度曲线
python -m wlayout.cli participation --intensity 2   # 假设肝两倍
```

### 机制清单（★必须主动 / ○后台可触发 / ·纯挂机）

| 触发 | 机制 | 组件 | 单位 | 存档计数器 |
|---|---|---|---|---|
| ○ | 冲压点击 | nut_cutter | 次 | `platesCut` |
| ★ | 送料/热规 | nut_cutter | 次 | `feedHits` / `heatGauges` |
| ○ | 粉碎机打字 | char_crusher | 键 | `charsCrushed` |
| ○ | 乱码事件 | char_crusher | 次 | `mojibake` / `heavyMojibake` |
| ★ | 滑杆甩动 | thermal_slider | 秒 | （无，用功率公式） |
| ★ | 时钟对齐 | clock | 次 | `minuteAlignments` / `hourAlignments` |
| ★ | 过卷 | clock | 次 | `overwinds` / `overwindMs` |
| ★ | 喂食/抚摸 | water | 次 | `pellets` / `petted` / `treatsEaten` |
| ★ | 下潜 | water | 次 | `dives` / `deepestDiveM` |
| ★ | 番茄钟出行 | pomodoro | 次 | `tripsCompleted` |
| · | 复印自动节拍 | clipboard | 页 | `pagesPrinted` |
| ★ | 传真 | clipboard | 次 | `faxesSent` / `bestFaxMult` |
| ★ | 负载偏离 | load | 次 | `deviations` / `peakLoad` |
| ★ | 恐龙跳跃 | dino | 次 | `jumps` / `obstacles` / `coins` |
| ★ | 熵灯反应 | screen_time | 次 | `collects` / `reactionsIgnited` |
| ★ | 天气收集 | weather | 次 | `catches` / `balloonPokes` |
| ★ | 进度条卡顿 | loading_bar | 次 | `stalls` / `loadsFinished` |
| ★ | 老虎机转动 | warp_machine | 次 | `pulls` |
| ★ | 幻境符拾取 | warp_augur | 次 | `warp.obolsCaught` |
| ★ | 喂 Obol 引导天气 | warp_augur | 次 | `warp.sky:*` |
| ★ | 灵膏兑换 | warp_salve | 次 | `cures` |
| · | 音乐盒播放 | jukebox | 分钟 | `listenedMs` |
| ★ | Chamber 合成 | chamber | 次 | `merges` |

> 每次收益优先用实测（累计收入 ÷ 事件数），再按「当前产出 ÷ 历史频率」归一到现在的量级，
> 所以强度曲线可以直接和当前全盘产出相加。

## 9. 后台采样器：读真实操作频率

游戏把每种交互的事件计数写进存档（`statsWidgetStats`），存档周期刷新 —— 所以
**定时读存档求差** 就能得到真实频率，完全不碰游戏进程：

```bash
python tools/watch.py --interval 20          # 每 20 秒采一次 → out/watch.csv + out/watch_latest.json
python tools/watch.py --once                 # 只采一次（给计划任务用）
python -m wlayout.cli watch                  # 看最近窗口的中位数频率 + 映射成 Inputs
python -m wlayout.cli watch --json out/rates.json
```

实测一次（12 秒窗口）：

```
nut_cutter.platesCut    599 ~ 1198 次/小时
warp.touches           2097 次/小时
chamber.merges          300 次/小时
warp.obolsGained        300 次/小时（obolsCaught 同样 300 → 该窗口拾取率 100%）
nut_cutter.heatGauges     36 次/小时
```

`watch.to_inputs()` 会把这些频率映射成 `interaction.Inputs`，于是
`sim / interaction / active / participation` 都能用**实测输入速度**而不是我给的假设值。

> 采样器只读 `%APPDATA%\widget-idle-save-data\...\slot-1.json`，不注入、不改游戏；
> 想长期跑可以用 `pythonw tools/watch.py &` 或 Windows 计划任务。
