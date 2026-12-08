# 组件贴图提示词（按模块含义生成）

> 目标：生成 16 张棋子图，文件名即组件 id，放进 `assets/tiles/<id>.png`，`render` 就会自动使用（见 `assets/tiles/README.md`）。

## 统一风格块（每条提示词都已包含，改风格只改这里）

- **风格**：`soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting`
- **负面**：`text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed`
- **配色**：`sakura`（游戏内 12 套之一，和存档 `settings.colorPalette` 一致）
- 统一风格：柔和粉彩、哑光、圆角卡片、单一主体居中、四角留白。所有图都按此风格生成，保证放到棋盘上颜色一致。

## 画布比例（必须匹配组件占格，否则贴上去会变形）

| 组件 | 占格 | 生成比例 | 建议分辨率 |
|---|---|---|---|
| Product Cutter（冲压） | 1x1 | 1:1 | 1024×1024 |
| Clock（时钟） | 1x1 | 1:1 | 1024×1024 |
| Char Crusher（粉碎机） | 1x2 | 1:2 | 768×1536 |
| Music Box（音乐盒） | 1x2 | 1:2 | 768×1536 |
| Thermal Slider（滑杆） | 2x1 | 2:1 | 1536×768 |
| Aquarium（水族箱） | 1x2 | 1:2 | 768×1536 |
| Pomodoro Machine（番茄钟） | 2x2 | 1:1 | 1024×1024 |
| Photocopier（复印） | 2x2 | 1:1 | 1024×1024 |
| Load Monitor（负载） | 2x1 | 2:1 | 1536×768 |
| Bubbles MK-I（恐龙） | 3x1 | 3:1 | 1536×512 |
| Entropy Lamp（熵灯） | 1x1 | 1:1 | 1024×1024 |
| Weather Station（天气） | 1x1 | 1:1 | 1024×1024 |
| Loading Bar（进度条） | 2x1 | 2:1 | 1536×768 |
| The Machine（织机） | 2x1 | 2:1 | 1536×768 |
| The Augur（占侯仪） | 1x1 | 1:1 | 1024×1024 |
| The Salve（灵膏） | 1x3 | 1:3 | 512×1536 |

## 逐条提示词

### 1. `nut_cutter` — Product Cutter（冲压，1x1，1:1）
> 点击就是“压下去”，所以画面要有压杆落下的动势感。

**中文主体**

`一台小小的台式冲压机：亮钢色压杆、砧床上放着半颗坚果壳，旁边已经压出两块整齐的小产品方块`

**英文提示词（直接粘贴）**

```text
a tiny tabletop die-cut press with a bright steel lever, a nut-shell half resting on its cutting bed, two small neat product cubes already stamped out beside it. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 1:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 2. `clock` — Clock（时钟，1x1，1:1）
> 秒针停在“刚要动”的位置，暗示时间在推进。

**中文主体**

`一只圆润友好的台式座钟：奶油色表盘、玫瑰金秒针正走到一半、小窗口里露出齿轮`

**英文提示词（直接粘贴）**

```text
a friendly round desk clock with a cream face, slim rose-gold second hand mid-tick, tiny gears visible through a small window. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 1:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 3. `char_crusher` — Char Crusher（粉碎机，1x2，1:2）
> 画幅是竖的，构图从上往下：料斗 → 辊子 → 出料口。

**中文主体**

`一台竖高的研磨机：顶部料斗倒出小小的圆角字符块，两枚带纹路的钢辊在下面对碾，辊缝处有细小火星与粉尘`

**英文提示词（直接粘贴）**

```text
a tall vertical grinding mill with two ribbed steel rollers, a hopper on top spilling tiny rounded character blocks, small sparks and dust puffs at the rollers. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 1:2. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 4. `jukebox` — Music Box（音乐盒，1x2，1:2）
> 竖向构图：唱片在上、格栅在下。

**中文主体**

`一台小巧的黑胶唱机：唱片正在旋转、纤细唱臂搭在纹路上、下方是柔软的扬声器格栅，飘出几个小音符`

**英文提示词（直接粘贴）**

```text
a compact record player with a spinning vinyl disc, a slim tonearm resting on the groove, and a soft speaker grille beneath, tiny musical notes floating out. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 1:2. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 5. `thermal_slider` — Thermal Slider（滑杆，2x1，2:1）
> 横向构图，重心偏右（滑块被推到底）。

**中文主体**

`一支横向滑杆：黄铜滑块推到右侧，下方加热条发出琥珀红的光，表面浮起细小的热浪`

**英文提示词（直接粘贴）**

```text
a horizontal slider with a brass thumb knob pushed to the right, a glowing amber-red heating bar underneath, small heat-shimmer waves rising from the surface. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 2:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 6. `water` — Aquarium（水族箱，1x2，1:2）
> 竖向构图；水里要有“正在被加热”的暗示（细小白汽泡）。

**中文主体**

`一只小玻璃水族箱：淡蓝色水中悬着一枚小小的鹦鹉螺壳，几颗气泡，内壁挂着一根细加热管`

**英文提示词（直接粘贴）**

```text
a small glass aquarium tank with pale blue water, a tiny nautilus shell floating at mid-height, a few soft bubbles, a thin heater coil visible inside. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 1:2. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 7. `pomodoro` — Pomodoro Machine（番茄钟，2x2，1:1）
> 最大的一格里，主体要够饱满。

**中文主体**

`一只圆胖的番茄红厨房计时器：大旋钮、小窗口里透着柔光、正面有一枚小小番茄徽记`

**英文提示词（直接粘贴）**

```text
a chunky tomato-red kitchen timer with a big twist dial and a small window showing a soft glow, a tiny tomato emblem on the front. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 1:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 8. `clipboard` — Photocopier（复印，2x2，1:1）
> 要有“正在复印”的动态：纸刚出来。

**中文主体**

`一台小型复印机：盖子半开、纸盘里正滑出一张纸、玻璃下方有一道细长的发光扫描条`

**英文提示词（直接粘贴）**

```text
a small office photocopier with its lid slightly open, a sheet of paper sliding out of the tray, a thin glowing scan bar moving under the glass. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 1:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 9. `load` — Load Monitor（负载，2x1，2:1）
> 横向构图；指针要接近红区但不进红区。

**中文主体**

`一块小型台面仪表盘：指针接近刻度顶端，旁边一枚小 CPU 芯片图标，三条微微发光的 LED 条`

**英文提示词（直接粘贴）**

```text
a compact desktop gauge panel with an analog needle near the top of the scale, a small CPU chip icon beside it, three tiny LED strips glowing softly. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 2:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 10. `dino` — Bubbles MK-I（恐龙，3x1，3:1）
> 3:1 很长，构图横向铺开：左传送带 → 中间机器人 → 右边气泡。

**中文主体**

`一条矮长的工作台：上面是一台用废料拼起来的友善小恐龙机器人，旁边小传送带送来螺栓，几颗肥皂泡飘着`

**英文提示词（直接粘贴）**

```text
a long low workbench carrying a friendly scrap-built dinosaur robot made of recycled parts, a small conveyor belt feeding it bolts, a few soap bubbles drifting around. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 3:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 11. `screen_time` — Entropy Lamp（熵灯，1x1，1:1）
> 发光主体，注意别过曝。

**中文主体**

`一盏小小的熔岩灯：暖橙色团块正缓缓上浮，底座透出柔光，顶部是圆润的软木盖`

**英文提示词（直接粘贴）**

```text
a small lava lamp with warm orange blobs slowly rising inside, a soft glow at the base, a rounded cork cap. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 1:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 12. `weather` — Weather Station（天气，1x1，1:1）

**中文主体**

`一座迷你屋顶气象站：细杆上的风杯风速计、一枚小风向标，后面一朵蓬松的云和一枚小太阳`

**英文提示词（直接粘贴）**

```text
a tiny rooftop weather station: a cup anemometer on a slim mast, a small weather vane, one puffy cloud and a tiny sun behind it. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 1:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 13. `loading_bar` — Loading Bar（进度条，2x1，2:1）
> 横向；不要出现百分比数字。

**中文主体**

`一台实体进度条装置：长圆角凹槽里填了约三分之二的薄荷色光，边缘有分段刻度，右端一枚小小的“还在转”的指示环`

**英文提示词（直接粘贴）**

```text
a physical progress bar device: a long rounded slot filled about two-thirds with soft mint light, small segment ticks along the edge, a tiny impatient spinner at the right end. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 2:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 14. `warp_machine` — The Machine（织机，2x1，2:1）
> 幻境系，冷紫光 + 黄铜，和常规组件区分开。

**中文主体**

`一台神秘的黄铜老虎机：两枚柔光的“眼睛”刻度盘、侧面一个小摇柄、接缝处漏出淡紫色幻境光`

**英文提示词（直接粘贴）**

```text
a mysterious brass slot machine with two softly glowing eye-like dials, a small crank on the side, faint violet warp light leaking from the seams. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 2:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 15. `warp_augur` — The Augur（占侯仪，1x1，1:1）
> 符号只用抽象几何形，不要写成真实文字。

**中文主体**

`一枚悬浮的水晶摆锤：多面紫晶吊在细黄铜环上，周围环绕六个小小的“预兆”符号，微微发光`

**英文提示词（直接粘贴）**

```text
a floating crystal pendulum reading omens: a faceted violet crystal hanging from a thin brass ring, six tiny omen symbols arranged in a circle around it, soft glow. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 1:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

### 16. `warp_salve` — The Salve（灵膏，1x3，1:3）
> 1:3 很窄很高，主体要瘦长；标签上不要写字。

**中文主体**

`一只细高的药剂瓶：装着淡玫瑰色糖浆、插着玻璃搅拌棒，一滴糖浆正滴进下方小碟，标签上是一个抽象漩涡`

**英文提示词（直接粘贴）**

```text
a tall slim apothecary bottle of pale rose syrup with a glass stirrer, a drop of syrup falling from the stirrer into a tiny dish, a soft label with an abstract swirl. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 1:3. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

## 一次生成全部（总览图）

想保证 16 张风格完全一致，可以先出一张 4×4 总览图再切：

```text
a tidy 4x4 grid of 16 separate object illustrations on individual rounded white cards, even spacing, identical lighting and camera angle for every card, no borders between cells. The 16 objects, left-to-right, top-to-bottom: 1) a tiny tabletop die-cut press with a bright steel lever, a nut-shell half resting on its cutting bed, two small neat product cubes already stamped out beside it; 2) a friendly round desk clock with a cream face, slim rose-gold second hand mid-tick, tiny gears visible through a small window; 3) a tall vertical grinding mill with two ribbed steel rollers, a hopper on top spilling tiny rounded character blocks, small sparks and dust puffs at the rollers; 4) a compact record player with a spinning vinyl disc, a slim tonearm resting on the groove, and a soft speaker grille beneath, tiny musical notes floating out; 5) a horizontal slider with a brass thumb knob pushed to the right, a glowing amber-red heating bar underneath, small heat-shimmer waves rising from the surface; 6) a small glass aquarium tank with pale blue water, a tiny nautilus shell floating at mid-height, a few soft bubbles, a thin heater coil visible inside; 7) a chunky tomato-red kitchen timer with a big twist dial and a small window showing a soft glow, a tiny tomato emblem on the front; 8) a small office photocopier with its lid slightly open, a sheet of paper sliding out of the tray, a thin glowing scan bar moving under the glass; 9) a compact desktop gauge panel with an analog needle near the top of the scale, a small CPU chip icon beside it, three tiny LED strips glowing softly; 10) a long low workbench carrying a friendly scrap-built dinosaur robot made of recycled parts, a small conveyor belt feeding it bolts, a few soap bubbles drifting around; 11) a small lava lamp with warm orange blobs slowly rising inside, a soft glow at the base, a rounded cork cap; 12) a tiny rooftop weather station: a cup anemometer on a slim mast, a small weather vane, one puffy cloud and a tiny sun behind it; 13) a physical progress bar device: a long rounded slot filled about two-thirds with soft mint light, small segment ticks along the edge, a tiny impatient spinner at the right end; 14) a mysterious brass slot machine with two softly glowing eye-like dials, a small crank on the side, faint violet warp light leaking from the seams; 15) a floating crystal pendulum reading omens: a faceted violet crystal hanging from a thin brass ring, six tiny omen symbols arranged in a circle around it, soft glow; 16) a tall slim apothecary bottle of pale rose syrup with a glass stirrer, a drop of syrup falling from the stirrer into a tiny dish, a soft label with an abstract swirl. soft pastel 3D illustration, matte clay-and-paper material, gentle ambient occlusion, three-quarter isometric view, single object centered on a plain warm-white rounded-square card, generous empty padding, soft contact shadow, muted sakura colour palette (dusty rose, warm cream, pale mint, soft charcoal accents), clean rounded shapes, toy-like proportions, product-shot lighting. Aspect ratio 1:1. text, letters, numbers, logo, watermark, signature, photorealistic, harsh shadows, dark background, busy background, clutter, extra objects, blurry, low contrast, deformed
```

## 安装

```bash
# 把生成的图按组件 id 命名放进 assets/tiles/
cp ~/Downloads/nut_cutter.png assets/tiles/nut_cutter.png
# 然后正常渲染（有贴图就自动用贴图）
python -m wlayout.cli render --out out/board.png
```

> 透明背景优先（PNG alpha）；卡片底本身由渲染器画，所以图里不要带白色卡片边框。
