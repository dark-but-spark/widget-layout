# 现状与待办

> 更新：2026-12-08 · 101 tests OK · 已发布 <https://github.com/dark-but-spark/widget-layout>

## 已完成

| 模块 | 内容 |
|---|---|
| 结构层 | `save.py`：棋盘/组件/教义/口袋/蓝图注入 |
| 公式层 | `model.py`：基础×等级×Mark×升级×教义×(1+邻接)×加热×天气 + 辐射 + 占候仪相位爆发 + 宝石；Flow 邻接形态 |
| 参数标定 | kappa（按组）+ 相位间隔，用观察占比交替拟合；观察口径默认最近一天日线 |
| 收入层 | `interaction.py`：实测每次收益 × 事件频率；老虎机蒙特卡洛；天气/拾取率期望 |
| 交互层 | `active.py`（主动意愿预算分配）、`participation.py`（参与强度四分类） |
| 变体层 | `variants.py`：邻接形态 synergy/flow、幻境染色 plain/brand |
| 能力开关 | `flags.py`：covenantScale、宝石、全局输入、自动光标、幻境全局 |
| 转生 | `ascension.py`：skilled_hands ×1.1/级、warp_echo、trip_obols；12 个 blueprint 注入 specials |
| 优化器 | `optimizer.py`：拼法枚举 + 槽位分配 + 纯随机 EA 起点 + 退火 + best-improvement 爬山；约束/偏好/auto-pocket/park-idle |
| 决策 | `upgrade`（ROI，含转生蓝图）、`advice`（一页汇总）、`variants --compare` |
| 验证 | `validate`（MAE + Spearman）、`localcheck`（局部最优）、`segments`（按跳变分段） |
| 习惯 | `usage`（生涯总量/光标移动/时段分布/停留时长/组件计数器）、`watch`（后台采样器） |
| 自检 | `tools/check.py`（单测 + 14 条命令冒烟） |

## 待办（按价值排序）

### P1 · 建模精度
1. **老虎机符号权重**：目前是配置表，用 `watch` 采到足够 `pulls + biggestWin/Loss` 后可反解。
2. **Flow 拥挤惩罚系数**：源码只有定性描述，当前用 0.05 估计。
3. **蓝图机制型收益**：12 个 blueprint 里有 10 个是"改变产出手段"，`interaction.UNLOCK_EFFECTS`
   只覆盖 3 个（复印/机器/恐龙），其余等实测。
4. **Chamber 标定互斥组**：`exclusiveWith` 语义已在 `variants` 预留，但标定模块的数据还没接。

### P2 · 功能
5. `usage --json` 导出习惯时间序列（目前只有单点统计）。
6. `watch` 采样率 → 自动回填 `Inputs`（现在要手动 `python -m wlayout.cli watch`）。
7. `advice` 里加入"转生路线"：用 `blueprint_roi` 的 Δ 排序推荐下一个转生目标。
8. 布局对比可视化：当前 vs 推荐并排渲染。

### P3 · 工程
9. `pyproject.toml` + 打包成 `pip install -e .`（现在只能 `python -m wlayout.cli`）。
10. GitHub Actions：`python tools/check.py --fast`。
11. 数据校验：`data/*.json` 的 schema 检查（防止提取脚本改坏）。
