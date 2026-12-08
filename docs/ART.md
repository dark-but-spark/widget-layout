# 游戏美术是怎么画的（以及为什么拿不到）

> **本仓库 `assets/tiles/` 里的 16 张图是 AI 生成的替代图，不是游戏原图。**
> 游戏原图烘焙在加密的 `assets.pak` 里（见下文），拿不到；这里的图按
> `docs/PROMPTS.md` 的提示词生成，仅用于本工具渲染演示。

## 结论

组件棋子的图**不是程序化绘制**，而是**烘焙好的 PNG**：

```
assets/baked-widget-chips/<配色板>/<组件>.png
```

- 旧版 `game.js` 里有 481 条映射，例如
  `/assets/char_crusher-B3HVl5Ru.png`、`/assets/clipboard-BWqnkRJ3.png`；
  运行时通过 `wmt(widgetId, palette, dark, unit, brand)` → `tUn(...)` 挑图，
  深层目录形如 `../../../assets/baked-widget-chips/mako/nut_cutter.png`。
- 新版（`.jsc` 代码缓存里可读到字符串表）是**同一套结构**：
  **24 套配色 × 20 个美术 id = 480 张**。

```
配色板（12 套 × 亮/暗）：mako rocket cividis sakura mono arabica
                        cyanotype verdigris lichen tangerine nocturne oxide
美术 id（20 个）：char_crusher clipboard clock dino jukebox load loading_bar
                 nut_cutter pomodoro screen_time thermal_slider warp_augur
                 warp_machine warp_salve water weather
                 + warp_augur-brand warp_machine-brand warp_salve-brand weather-f
```

程序化 **SVG** 绘制只用在别处：宠物/天气收集品（`Rls`/`eq`/`g9t` 三套，
id 如 `balloon`、`kite`、`lantern`、`scarf`…）、房间美术、以及一部分印章纹样。

## 为什么拿不到像素

| 位置 | 状态 |
|---|---|
| `assets.pak`（新旧版本） | `WIPAK002` + 熵 8.0；全盘扫描 389 MB：`PNG/RIFF/WEBP` 命中 **0**，无明文目录/文件尾随机 |
| `bundle.pak`（JS） | `WIBUN001`，同样是 AEAD 密文 |
| 运行中进程内存 | 扫 1.4 GB，PNG/WebP 命中 0（只有 215 个 `FF D8 FF` 假阳性）——引擎解出来的是**解码后的位图/纹理**，不是 PNG 字节 |
| 新版的 `.jsc` 代码缓存 | 内联了 **70 张** base64 PNG，但都是**印章纹样/装饰**，没有组件 chip |

## 两条可行路线

1. **截图切片**（已实现，零逆向）
   ```bash
   python tools/grab_window.py --out assets/shot.png --maximize
   python tools/slice_board.py --shot assets/shot.png --rect x,y,w,h --grid-preview assets/grid_overlay.png
   python tools/slice_board.py --shot assets/shot.png --rect x,y,w,h   # → assets/tiles/<组件>.png
   ```
   要求：截图里能看全 4×7 棋盘（当前窗口 514×899 只露出约 2 列）。
2. **解 pak**（要逆向 exe 拿 AEAD key，工作量大，暂不做）

## 拿不到贴图时的渲染

`render.py` 会按**存档里的配色板**（`settings.colorPalette`，你当前是 `sakura`）画
「白色圆角卡片 + 配色板强调色图标 + 占比」，配色取自游戏自己的
`Wme[palette].colors` / `colorsDark`（见 `data/palettes.json`），所以看起来和游戏同一色系。

`--palette mako` 可以换配色预览；`--no-sprites` 强制用卡片样式。
