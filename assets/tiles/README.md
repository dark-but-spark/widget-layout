# assets/tiles

> **来源：AI 生成图，不是游戏原图。**
> 游戏把组件贴图烘焙在加密的 `assets.pak`（`WIPAK002`）里，拿不到；
> 这里 16 张是按 `docs/PROMPTS.md` 的提示词**用文生图模型生成的替代图**
> （风格统一、按占格比例出图）。它们只用于本工具的渲染，与游戏厂商无关。
> 想换成别的图，按 `<组件id>.png` 命名覆盖即可；`render --no-sprites` 可关掉贴图走卡片样式。

渲染时优先用这里的贴图：文件名 = 组件 id + `.png`（如 `nut_cutter.png`、`water.png`）。
每个文件会被铺到该组件在棋盘上的格子里（cover 裁切，不拉伸）。

## 处理（必须做一次）

生成的原图是 1536~2660px、暖白底、每张约 2MB。渲染前处理一遍：

```bash
python tools/prepare_tiles.py                # 抠背景 + 缩到 512 长边（原件备份到 assets/tiles_orig）
python tools/prepare_tiles.py --keep-bg      # 不抠背景，只缩放
python tools/prepare_tiles.py --size 768     # 想更清晰就把长边调大
```

处理规则：
- **抠背景**：从四角泛洪填充近白背景 → alpha=0（透明区 RGB 刷白，避免预乘渲染发黑），边缘 0.6px 羽化；
- **缩放**：长边 512（33.9 MB → 2.5 MB，渲染也快）；
- 原件留在 `assets/tiles_orig/`（已 gitignore）。

## 怎么生成（编辑器/文生图）

游戏贴图在加密的 `assets.pak`（`WIPAK002`，熵 8.0）里，静态解不出来，
所以走「截游戏窗口 → 按棋盘网格切片」：

```bash
# 1) 抓游戏窗口（--maximize 会临时最大化，截完自动还原）
python tools/grab_window.py --out assets/shot.png --maximize

# 2) 先看网格对齐（把蓝色网格画在截图上）
python tools/slice_board.py --shot assets/shot.png --rect x,y,w,h --grid-preview assets/grid_overlay.png

# 3) 对齐后正式切片：按存档的「位置→组件」自动命名
python tools/slice_board.py --shot assets/shot.png --rect x,y,w,h
```

`--rect` 是棋盘在截图中的像素区域 `x,y,w,h`，行列数默认 4×7（来自存档 `upgrades.gridRows`）。

## 比例与裁切

渲染按 `--fit` 处理贴图，**默认 `cover`：保持比例、裁掉多余边缘，绝不拉伸**：

| 模式 | 行为 | 什么时候用 |
|---|---|---|
| `cover`（默认） | 以内容中心取「最大的目标比例矩形」，比例已匹配时等于不裁 | 生成图比例正确（推荐） |
| `contain` | 整体缩进格子，四边留白 | 生成图比例不确定，怕裁掉主体 |
| `stretch` | 直接拉伸 | 只在图严重缺边时用，会变形 |

`--sprite-inset 0.06` 控制内缩（0 = 铺满格子）。

## 没有贴图时

回退到「白色圆角卡片 + 通道色图标 + 占比」，视觉上贴近游戏原风格。
`render --no-sprites` 可以强制用回退样式。
