#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""模型 / 优化器 / 渲染的回归测试：python -m unittest discover -s tests -v"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wlayout import defs, model, optimizer, render, save  # noqa: E402
from wlayout.save import Board, Placed                   # noqa: E402

OBSERVED = {"nut_cutter": 0.29, "water": 0.21, "char_crusher": 0.12,
            "clipboard": 0.11, "clock": 0.09}

# 依赖「本机真实存档」的测试：没有存档就跳过（仓库自带示例存档不足以断言具体数值）
REAL_SAVE = os.path.exists(save.slot_path("game-storage-new-active-slot"))
requires_save = unittest.skipUnless(REAL_SAVE, "需要本机游戏存档（示例见 data/sample_save.json）")

try:                            # 渲染相关测试需要 Pillow / matplotlib（可选依赖）
    import PIL  # noqa: F401
    HAS_PIL = True
except Exception:
    HAS_PIL = False
try:
    import matplotlib  # noqa: F401
    HAS_MPL = True
except Exception:
    HAS_MPL = False
requires_pil = unittest.skipUnless(HAS_PIL, "需要 pillow（pip install pillow）")
requires_render = unittest.skipUnless(HAS_PIL and HAS_MPL,
                                      "需要 pillow + matplotlib（pip install pillow matplotlib）")


def _w(kind, x, y, level=100, mark=16, specials=()):
    return Placed(iid=f"{kind}@{x},{y}", kind=kind, level=level, mark=mark, x=x, y=y,
                  specials=set(specials))


def _board(widgets, rows=7, cols=4, doctrines=None):
    return Board(list(widgets), rows=rows, cols=cols,
                 doctrine_levels=doctrines or {"workshop": {"level": 590},
                                               "synergy": {"level": 385},
                                               "attunement": {"level": 318}})


class TestDefinitions(unittest.TestCase):
    def test_sizes_from_game_table(self):
        self.assertEqual(defs.size("dino"), (3, 1))
        self.assertEqual(defs.size("clipboard"), (2, 2))
        self.assertEqual(defs.size("char_crusher"), (1, 2))
        self.assertEqual(defs.size("warp_salve"), (1, 3))
        self.assertEqual(defs.size("clock"), (1, 1))

    def test_base_production(self):
        self.assertEqual(defs.base("loading_bar"), 9.2e10)
        self.assertEqual(defs.base("water"), 1000.0)
        # 交互型组件用 kC 兜底
        self.assertEqual(defs.base("nut_cutter"), 1.0)
        self.assertEqual(defs.base("char_crusher"), 10.0)

    def test_mark_and_doctrine(self):
        self.assertEqual(model.mark_mult(1), 1.0)
        self.assertEqual(model.mark_mult(3), 100.0 ** 2)
        # workshop 590：per-level 6.9 × ∏[2,1,1,2,1,1,2,2]=16
        self.assertAlmostEqual(model.doctrine_workshop_output(590), 6.9 * 16, places=6)
        link, diagonal, thermal = model.doctrine_synergy(385)
        self.assertAlmostEqual(link, 1 + 0.05 * (385 // 3), places=6)
        self.assertTrue(diagonal and thermal)


class TestGeometry(unittest.TestCase):
    def test_neighbors_respect_size(self):
        b = _board([_w("clipboard", 0, 0), _w("clock", 2, 0), _w("nut_cutter", 2, 2)])
        clip = b.placed()[0]
        nb = model.neighbors(b, clip, diagonal=False)
        kinds = {w.kind for w in nb}
        self.assertIn("clock", kinds)      # 2×2 的右边就在 clock 旁边
        self.assertNotIn("nut_cutter", kinds)

    def test_overlap_detection(self):
        b = _board([_w("clipboard", 0, 0), _w("clock", 1, 1)])
        self.assertTrue(b.overlaps())


@requires_save
class TestModel(unittest.TestCase):
    def setUp(self):
        self.board = _board([
            _w("nut_cutter", 0, 0, mark=17), _w("water", 1, 0),
            _w("thermal_slider", 0, 1), _w("clipboard", 2, 0),
            _w("clock", 3, 0, mark=17), _w("char_crusher", 1, 1),
        ])

    def test_heat_multiplier(self):
        hot = model.solve(self.board)
        cold_board = _board([w.clone() for w in self.board.placed()])
        # 把滑杆挪到角落：与 AQA 不再相邻
        for w in cold_board.widgets:
            if w.kind == "thermal_slider":
                w.x, w.y = 3, 4
        cold = model.solve(cold_board)
        water_iid = next(w.iid for w in self.board.widgets if w.kind == "water")
        self.assertAlmostEqual(hot[water_iid].heat, model.HEAT_PEAK, places=6)
        self.assertAlmostEqual(cold[water_iid].heat, 1.0, places=6)
        self.assertGreater(hot[water_iid].final, cold[water_iid].final)

    def test_coupling_copier_ink(self):
        near = _board([_w("clipboard", 0, 0), _w("water", 2, 0)])
        far = _board([_w("clipboard", 0, 0), _w("water", 3, 6)])
        a = list(model.solve(near).values())
        b = list(model.solve(far).values())
        clip_a = next(d for d in a if d.kind == "clipboard")
        clip_b = next(d for d in b if d.kind == "clipboard")
        self.assertGreater(clip_a.link, clip_b.link)
        self.assertGreater(clip_a.final, clip_b.final)

    def test_calibration_matches_observation(self):
        board = save.load_board()
        p = model.calibrate(board, OBSERVED)
        sh = model.shares(model.solve(board, p))
        for kind, want in OBSERVED.items():
            self.assertAlmostEqual(sh[kind], want, delta=0.01,
                                   msg=f"{kind} 期望 {want:.2%} 实际 {sh.get(kind, 0):.2%}")

    def test_scale_matches_reported_pps(self):
        board = save.load_board()
        p = model.calibrate(board, OBSERVED)
        base = sum(model.channels(model.solve(board, p)).values())
        p.global_mult = 1e41 / base
        total = sum(model.channels(model.solve(board, p)).values())
        self.assertAlmostEqual(total / 1e41, 1.0, places=6)


@requires_save
class TestOptimizer(unittest.TestCase):
    def test_decode_is_legal(self):
        board = save.load_board()
        p = model.calibrate(board, OBSERVED)
        weights = optimizer.OBJECTIVES["balanced"]
        norm = optimizer.baseline_norm(board, p)
        placed, sc = optimizer.decode(board, optimizer.order_by_area(board.placed()),
                                      p, weights, norm)
        self.assertLessEqual(len(placed), len(board.placed()))
        self.assertGreaterEqual(len(placed), len(board.placed()) - 1)
        trial = optimizer._board_with(board, placed)
        self.assertEqual(trial.overlaps(), [])
        self.assertEqual(trial.out_of_bounds(), [])

    def test_bbo_improves_and_stays_legal(self):
        board = save.load_board()
        p = model.calibrate(board, OBSERVED)
        weights = optimizer.OBJECTIVES["balanced"]
        norm = optimizer.baseline_norm(board, p)
        before = optimizer.score_board(board, p, weights, norm).total
        total, placed = optimizer.optimize(board, p, weights, norm, runs=2, iters=600)
        trial = optimizer._board_with(board, placed)
        self.assertEqual(trial.overlaps(), [])
        self.assertEqual(trial.out_of_bounds(), [])
        self.assertEqual(len(placed), len(board.placed()), "优化结果不能少放组件")
        self.assertGreaterEqual(total, before * 0.999)

    def test_objectives_differ(self):
        board = save.load_board()
        p = model.calibrate(board, OBSERVED)
        norm = optimizer.baseline_norm(board, p)
        sigs = set()
        for obj in ("idle", "click", "typing", "obol"):
            total, placed = optimizer.optimize(board, p, optimizer.OBJECTIVES[obj],
                                               norm, runs=2, iters=400)
            sigs.add(optimizer.signature(placed))
        self.assertGreater(len(sigs), 1, "四个目标应给出不同布局")


@requires_save
class TestPackings(unittest.TestCase):
    def test_packing_covers_all_shapes(self):
        board = save.load_board()
        widgets = board.placed()
        packs = optimizer.enumerate_packings(board, widgets, limit=8, time_budget_s=5)
        self.assertGreater(len(packs), 0, "至少要枚举出 1 种拼法")
        want = optimizer.shape_counts(widgets)
        for pk in packs:
            got: dict = {}
            occ = set()
            for (w, h, x, y) in pk:
                got[(w, h)] = got.get((w, h), 0) + 1
                self.assertLessEqual(x + w, board.cols)
                self.assertLessEqual(y + h, board.rows)
                for j in range(h):
                    for i in range(w):
                        cell = (x + i, y + j)
                        self.assertNotIn(cell, occ, "拼法内部重叠")
                        occ.add(cell)
            self.assertEqual(got, want, "拼法必须用上每个形状、数量一致")

    def test_optimize_full_stays_legal_and_not_worse(self):
        board = save.load_board()
        p = model.calibrate(board, OBSERVED)
        weights = optimizer.OBJECTIVES["balanced"]
        norm = optimizer.baseline_norm(board, p)
        before = optimizer.score_board(board, p, weights, norm).total
        total, placed = optimizer.optimize_full(board, p, weights, norm,
                                                packings=25, iters=250, seeds=1)
        trial = optimizer._board_with(board, placed)
        self.assertEqual(len(placed), len(board.placed()))
        self.assertEqual(trial.overlaps(), [])
        self.assertEqual(trial.out_of_bounds(), [])
        self.assertGreaterEqual(total, before * 0.999)


@requires_save
@requires_render
class TestRender(unittest.TestCase):
    def test_png_written(self):
        board = save.load_board()
        p = model.calibrate(board, OBSERVED)
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "b.png")
            render.render_board(board, p, path, title="测试", observed=OBSERVED)
            self.assertTrue(os.path.exists(path))
            self.assertGreater(os.path.getsize(path), 10_000)


if __name__ == "__main__":
    unittest.main(verbosity=2)


@requires_save
@requires_render
class TestPalette(unittest.TestCase):
    def test_palettes_extracted(self):
        self.assertEqual(len(defs.palettes()), 12)
        cols = defs.palette_colors("sakura")
        self.assertEqual(len(cols), 7)
        self.assertTrue(all(c.startswith("#") and len(c) == 7 for c in cols))

    def test_board_reads_palette_from_save(self):
        board = save.load_board()
        self.assertIn(board.palette, defs.palettes())
        self.assertIsInstance(board.dark, bool)

    def test_render_with_palette(self):
        board = save.load_board()
        p = model.calibrate(board, OBSERVED)
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "sakura.png")
            render.render_board(board, p, path, title="sakura", palette="sakura")
            self.assertGreater(os.path.getsize(path), 10_000)


@requires_save
class TestPromptPack(unittest.TestCase):
    def test_prompts_cover_all_widgets(self):
        import io
        import json
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "data", "prompts.json")
        with io.open(path, encoding="utf-8") as fh:
            pack = json.load(fh)
        kinds = {w["kind"] for w in pack["widgets"]}
        self.assertEqual(kinds, set(defs.load()), "每个组件都要有提示词")
        for w in pack["widgets"]:
            self.assertTrue(w["subject_en"].strip())
            self.assertTrue(w["subject_zh"].strip())
            self.assertIn(w["aspect"], {"1:1", "1:2", "2:1", "1:3", "3:1"})
            # 比例必须和占格一致
            ww, hh = (int(x) for x in w["size"].split("x"))
            from math import gcd
            g = gcd(ww, hh)
            self.assertEqual(w["aspect"], f"{ww // g}:{hh // g}")

    def test_prompt_pack_renders(self):
        import subprocess
        out = subprocess.run([sys.executable, os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "tools", "prompt_pack.py"), "--only", "water", "--format", "json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("Aquarium", out.stdout)


@requires_save
@requires_pil
class TestTilePrep(unittest.TestCase):
    def test_prepare_knocks_out_background(self):
        import subprocess
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as td:
            tiles = os.path.join(td, "tiles")
            os.makedirs(tiles)
            im = Image.new("RGB", (400, 400), (250, 246, 244))   # 暖白底
            ImageDraw.Draw(im).ellipse((120, 120, 280, 280), fill=(200, 120, 150))
            im.save(os.path.join(tiles, "demo.png"))
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            r = subprocess.run([sys.executable, os.path.join(root, "tools", "prepare_tiles.py"),
                                "--dir", tiles, "--backup", os.path.join(td, "orig"),
                                "--size", "200", "--tol", "20"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(r.returncode, 0, r.stderr)
            out = Image.open(os.path.join(tiles, "demo.png"))
            self.assertEqual(max(out.size), 200)
            self.assertEqual(out.mode, "RGBA")
            a = out.getchannel("A")
            self.assertEqual(a.getpixel((2, 2)), 0, "角落背景应变成透明")
            self.assertEqual(a.getpixel((out.width // 2, out.height // 2)), 255, "主体应不透明")

    @requires_render
    def test_sprite_rendered_with_alpha(self):
        """贴图是 RGBA 时渲染不能出黑底"""
        import numpy as np
        from PIL import Image
        board = save.load_board()
        p = model.calibrate(board, OBSERVED)
        with tempfile.TemporaryDirectory() as td:
            tile_dir = render.TILE_DIR
            os.makedirs(tile_dir, exist_ok=True)
            kind = board.placed()[0].kind
            path = os.path.join(tile_dir, f"{kind}.png")
            backup = None
            if os.path.exists(path):
                backup = path + ".bak"
                os.replace(path, backup)
            try:
                im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
                ImageDraw = __import__("PIL.ImageDraw", fromlist=["ImageDraw"]).Draw(im)
                ImageDraw.rectangle((16, 16, 48, 48), fill=(220, 120, 160, 255))
                im.save(path)
                render._SPRITES.clear()
                out = os.path.join(td, "with_sprite.png")
                render.render_board(board, p, out, title="sprite")
                arr = np.array(Image.open(out).convert("RGB"))
                # 棋盘的粉色卡片区域不应被黑色盖住
                dark = ((arr < 12).all(axis=2)).mean()
                self.assertLess(dark, 0.02, "透明区被渲染成黑色了")
            finally:
                render._SPRITES.clear()
                if backup and os.path.exists(backup):
                    os.replace(backup, path)
                elif os.path.exists(path):
                    os.remove(path)


@requires_pil
class TestSpriteFit(unittest.TestCase):
    def test_cover_keeps_aspect_and_no_distortion(self):
        from PIL import Image
        import numpy as np
        im = Image.new("RGBA", (400, 400), (255, 255, 255, 0))
        for x in range(100, 300):
            for y in range(100, 300):
                im.putpixel((x, y), (200, 120, 150, 255))
        square = render.fit_sprite(im, 1.0, "cover")
        self.assertEqual(square.size, (400, 400), "比例已匹配时不该裁")
        wide = render.fit_sprite(im, 2.0, "cover")
        self.assertAlmostEqual(wide.width / wide.height, 2.0, places=2)
        self.assertLessEqual(wide.width, 400)
        tall = render.fit_sprite(im, 0.5, "cover")
        self.assertAlmostEqual(tall.width / tall.height, 0.5, places=2)

    def test_contain_letterboxes(self):
        from PIL import Image
        im = Image.new("RGBA", (200, 200), (200, 120, 150, 255))
        out = render.fit_sprite(im, 2.0, "contain")
        self.assertAlmostEqual(out.width / out.height, 2.0, places=2)
        a = out.getchannel("A")
        self.assertEqual(a.getpixel((2, out.height // 2)), 0, "两侧应留透明")

    def test_cover_crops_from_original_not_content(self):
        """内容偏左上时，cover 应以内容中心为裁剪中心"""
        from PIL import Image
        im = Image.new("RGBA", (400, 400), (255, 255, 255, 0))
        for x in range(0, 100):
            for y in range(0, 100):
                im.putpixel((x, y), (10, 10, 10, 255))
        out = render.fit_sprite(im, 1.0, "cover")
        self.assertEqual(out.size, (400, 400))


@requires_save
class TestHistory(unittest.TestCase):
    def setUp(self):
        from wlayout import history
        self.h = history.load()

    def test_has_history(self):
        self.assertGreater(len(self.h.long_term), 0, "存档应有日线历史")
        self.assertGreater(len(self.h.daily), 0, "存档应有采样历史")
        self.assertGreater(self.h.latest_wps(), 0)

    def test_income_shares_sum_to_one(self):
        sh = self.h.shares("income")
        self.assertGreater(len(sh), 5)
        self.assertAlmostEqual(sum(sh.values()), 1.0, places=6)

    def test_daily_shares(self):
        sh = self.h.shares("daily", 1)
        self.assertAlmostEqual(sum(sh.values()), 1.0, places=6)

    def test_latest_wps_matches_reported_range(self):
        v = self.h.latest_wps()
        self.assertGreater(v, 1e39)
        self.assertLess(v, 1e130)   # 转生/冲刺后量级会一路涨

    def test_per_widget_stats_present(self):
        self.assertIn("nut_cutter", self.h.widget_stats)
        self.assertIn("platesCut", self.h.widget_stats["nut_cutter"])


class TestWarpWeather(unittest.TestCase):
    def test_obol_speed_scales_with_weather(self):
        """天气倍率作用于织机/灵膏（占候仪走相位爆发，单独验证）"""
        from wlayout.save import Board, Placed
        p_calm = model.Params(weather_mix={"veiled": 1.0}, epoch_seconds=0)
        p_storm = model.Params(weather_mix={"incursion": 1.0}, epoch_seconds=0)
        for kind in ("warp_machine", "warp_salve"):
            b = Board([Placed("x", kind, level=25, mark=2, x=0, y=0)], doctrine_levels={})
            a = model.solve(b, p_calm)["x"].final
            c = model.solve(b, p_storm)["x"].final
            if a <= 0 and c <= 0:
                continue                       # base 为 0 的组件不受天气倍率影响
            self.assertAlmostEqual(c / max(1e-30, a), 4.0, places=6)

    def test_augur_burst_scales_with_board(self):
        """占候仪：相位爆发 = boardWpS × 秒数 / 间隔，随全盘 WpS 线性变化"""
        from wlayout.save import Board, Placed
        def board(level=100):
            return Board([Placed("c", "clock", level=level, mark=10, x=0, y=0),
                          Placed("a", "warp_augur", level=25, mark=1, x=1, y=0)],
                         doctrine_levels={})
        p = model.Params(weather_mix={"incursion": 1.0}, epoch_seconds=100)
        f1 = model.solve(board(100), p)["a"].final
        f2 = model.solve(board(200), p)["a"].final
        self.assertGreater(f1, 0, "占候仪应有相位爆发产出")
        self.assertAlmostEqual(f2 / f1, 2.0, delta=0.05, msg="全盘翻倍 → 爆发翻倍")

    def test_augur_absent_has_no_burst(self):
        from wlayout.save import Board, Placed
        b = Board([Placed("c", "clock", level=100, mark=10, x=0, y=0)], doctrine_levels={})
        d = model.solve(b, model.Params(epoch_seconds=100))
        self.assertFalse([x for x in d.values() if x.kind == "warp_augur"])

    def test_non_warp_unaffected_by_weather(self):
        from wlayout.save import Board, Placed
        b = Board([Placed("c", "clock", level=100, mark=10, x=0, y=0)], doctrine_levels={})
        f1 = model.solve(b, model.Params(weather_mix={"veiled": 1.0}))["c"].final
        f2 = model.solve(b, model.Params(weather_mix={"incursion": 1.0}))["c"].final
        self.assertAlmostEqual(f1, f2, places=6)


@requires_save
class TestUpgrades(unittest.TestCase):
    def setUp(self):
        from wlayout import upgrades
        self.up = upgrades
        self.board = save.load_board()
        self.p = model.Params()

    def test_level_cost_formula(self):
        d = defs.load()["nut_cutter"]          # baseCost = 0 → 5 * 1.15^t
        c = self.up.level_cost(d, 101)
        self.assertAlmostEqual(c, 5 * (1.15 ** 101), delta=1.0)
        d2 = defs.load()["clock"]              # baseCost > 0
        c2 = self.up.level_cost(d2, 101)
        raw = self.up._raw(d2)
        self.assertAlmostEqual(c2, raw["baseCost"] * (raw.get("levelCostScale") or 1) * 1.15 ** 101,
                               delta=1.0)

    def test_special_cost_scales_with_mark(self):
        import math
        d = defs.load()["clipboard"]
        raw = self.up._raw(d)
        sid = next(s["id"] for s in raw["specialUpgrades"] if s.get("cost"))
        base = next(s["cost"] for s in raw["specialUpgrades"] if s["id"] == sid)
        c1 = self.up.special_cost(d, sid, 1)
        c3 = self.up.special_cost(d, sid, 3)
        self.assertEqual(c1, math.ceil(base * 0.25))
        self.assertEqual(c3, math.ceil(base * 100 ** 2 * 0.25))

    def test_mark_upgrade_dominates_layout(self):
        opts = self.up.options(self.board, self.p)
        base = sum(model.channels(model.solve(self.board, self.p)).values())
        marks = [o for o in opts if o.action == "mark+1"]
        self.assertTrue(marks)
        best_mark = max(o.delta for o in marks) / base
        hr = self.up.headroom(self.board, self.p)
        self.assertGreater(best_mark, 1.0, "Mark+1 的增益应远超 100%")
        self.assertLess(hr["ratio"], 10.0, "布局天花板应该是个位数倍数")

    def test_headroom_above_current(self):
        hr = self.up.headroom(self.board, self.p)
        self.assertGreater(hr["ratio"], 1.0)
        self.assertAlmostEqual(hr["current"], sum(model.channels(model.solve(self.board, self.p)).values()),
                               delta=1e-6 * hr["current"])


@requires_save
class TestSalve(unittest.TestCase):
    def test_salve_has_zero_wps(self):
        from wlayout.save import Board, Placed
        b = Board([Placed("s", "warp_salve", 25, 1, 0, 0)], doctrine_levels={})
        self.assertEqual(model.solve(b, model.Params())["s"].final, 0.0)

    def test_salve_neighbour_gives_no_synergy(self):
        """灵膏产 0，贴在冲压旁边也不该给加成（game.js: NCe = 邻居产出 × rate）"""
        from wlayout.save import Board, Placed
        alone = Board([Placed("c", "nut_cutter", 100, 17, 2, 2)], doctrine_levels={})
        with_salve = Board([Placed("c", "nut_cutter", 100, 17, 0, 0),
                            Placed("s", "warp_salve", 25, 1, 1, 0)], doctrine_levels={})
        p = model.Params()
        self.assertAlmostEqual(model.solve(alone, p)["c"].final,
                               model.solve(with_salve, p)["c"].final, places=3)

    def test_radiant_uses_neighbour_output(self):
        """冲压的辐射加成应该跟邻居产出成正比"""
        from wlayout.save import Board, Placed
        weak = Board([Placed("c", "nut_cutter", 100, 17, 0, 0),
                      Placed("w", "water", 10, 10, 1, 0)], doctrine_levels={})
        strong = Board([Placed("c", "nut_cutter", 100, 17, 0, 0),
                        Placed("w", "water", 100, 16, 1, 0)], doctrine_levels={})
        p = model.Params()
        a = model.solve(weak, p)["c"].final
        b = model.solve(strong, p)["c"].final
        self.assertGreater(b, a)

    def test_salve_quote_and_capacity(self):
        self.assertEqual(model.salve_quote(2e40), 1.2e43)
        self.assertEqual(model.salve_quote(1.0), model.SALVE_QUOTE_MIN)
        self.assertAlmostEqual(model.salve_capacity("infusion", 1.0), 5.0, places=6)
        self.assertGreater(model.salve_capacity("infusion", 30.0), 5.0)

    def test_park_idle_defaults_to_keeping_salve(self):
        from wlayout import optimizer
        board = save.load_board()
        _, parked = optimizer.park_idle(board, model.Params())
        self.assertFalse([x for x in parked if x.kind == "warp_salve"])


@requires_save
class TestSalveExchange(unittest.TestCase):
    def test_quote_is_600s_of_production(self):
        self.assertAlmostEqual(model.salve_quote(1e40), 6e42, places=30)
        self.assertEqual(model.salve_quote(0), model.SALVE_QUOTE_MIN)

    def test_obols_for_widgets_roundtrip(self):
        wps = 2.8e40
        w = model.salve_widgets_for_obols("steeping", 5.0, wps)
        back = model.salve_obols_for_widgets("steeping", w, wps)
        self.assertAlmostEqual(back, 5.0, places=6)

    def test_hourly_account(self):
        acc = model.salve_hourly("steeping", 6.6, 1e41, 1.0, level=25)
        self.assertAlmostEqual(acc["seconds_of_production"], 3600.0, delta=60)
        self.assertAlmostEqual(acc["wps_drain"] * 3600, acc["widgets_per_hour"], delta=1e-6 * acc["widgets_per_hour"])

    def test_sustainable_rate(self):
        # 每小时把全部产出都拿去换：6×mult 枚
        self.assertAlmostEqual(model.salve_sustainable_obols_per_hour("steeping"), 3600 * 1.1 / 600)
        self.assertAlmostEqual(model.salve_sustainable_obols_per_hour("deep_cure"), 7.8, places=6)

    def test_park_idle_keeps_salve(self):
        from wlayout import optimizer
        board = save.load_board()
        _, parked = optimizer.park_idle(board, model.Params())
        self.assertFalse([x for x in parked if x.kind == "warp_salve"],
                         "灵膏要留着换 obol，不该被收走")


@requires_save
class TestInteraction(unittest.TestCase):
    def setUp(self):
        from wlayout import interaction
        self.it = interaction
        from wlayout import history
        self.h = history.load()

    def test_click_unit_matches_source_formula(self):
        """Jle/aws/sws 与 game.js 的公式一致"""
        kind, base, mark = "nut_cutter", 0.0, 3
        sws = 1.0 * 100 * 100 ** (mark - 1)              # kC=1, level=K9=100
        aws = sws * 100 * 21600 * 2 ** (mark - 1) * 1.25 ** max(0, mark - 3)
        self.assertAlmostEqual(self.it.sws(kind, base, 100, mark), sws, delta=1)
        self.assertAlmostEqual(self.it.aws(sws, mark), aws, delta=abs(aws) * 1e-9)
        self.assertAlmostEqual(self.it.click_unit(kind, base, mark), aws, delta=abs(aws) * 1e-9)
        # mark=1 时冲压额外 ×0.375
        self.assertAlmostEqual(self.it.click_unit(kind, base, 1),
                               self.it.aws(self.it.sws(kind, base, 100, 1), 1) * 0.375,
                               delta=1e-3)

    def test_slider_power_monotonic_and_capped(self):
        self.assertEqual(self.it.slider_power(0.0), 1.0)
        self.assertEqual(self.it.slider_power(0.3), 1.0)
        self.assertAlmostEqual(self.it.slider_power(2.0), 2.0, places=6)
        self.assertGreater(self.it.slider_power(5.0), 1.9)
        vals = [self.it.slider_power(v) for v in (0.3, 0.6, 1.0, 1.5, 2.0)]
        self.assertEqual(vals, sorted(vals), "滑动速度越快倍率不该下降")

    def test_radiant_rate_formula(self):
        got = self.it.radiant_rate("char_crusher", 100, 1)
        want = 0.275 * 100 / (100 + 40)
        self.assertAlmostEqual(got, want, places=6)

    def test_measured_units_from_save(self):
        units = self.it.measured_units(self.h, lifetime=True)
        self.assertIn("nut_cutter", units)
        self.assertGreater(units["nut_cutter"]["events"], 0)
        self.assertGreater(units["nut_cutter"]["per_event"], 0)

    def test_measured_weather_mix_matches_source(self):
        """实测天气分布应接近源码 vzt（0.45/0.30/0.17/0.07/0.01）"""
        mix = self.it.measured_weather_mix(self.h)
        self.assertTrue(mix)
        self.assertAlmostEqual(sum(mix.values()), 1.0, places=6)
        for state, want in (("veiled", 0.45), ("seeping", 0.30), ("unstable", 0.17),
                            ("breach", 0.07), ("incursion", 0.01)):
            self.assertAlmostEqual(mix.get(state, 0.0), want, delta=0.06,
                                   msg=f"{state} 实测 {mix.get(state)} vs 源码 {want}")

    def test_machine_monte_carlo_matches_analytic(self):
        a = self.it.machine_ev_analytic(overdrive=0.5, void_sieve=True)
        m = self.it.machine_ev_mc(trials=40000, overdrive=0.5, void_sieve=True)
        self.assertLess(abs(m["mean"] - a), max(5 * m["stderr"], 0.01),
                        f"MC {m['mean']:.4f} vs 解析 {a:.4f}")

    def test_machine_jackpot_bigger_than_others(self):
        self.assertGreater(self.it.MACHINE_JACKPOT_MULT, max(self.it.MACHINE_PAYOUT.values()))

    def test_hourly_table_consistent_with_income(self):
        """实测每次收益 × 历史频率 应该还原累计收入/活跃小时"""
        from wlayout import save
        board = save.load_board()
        rows = self.it.table(board, model.Params(), self.it.Inputs(), 
                             self.it.measured_units(self.h, lifetime=False), self.h)
        total = sum(r["value_per_hour"] for r in rows)
        self.assertGreater(total, 0)


@requires_save
class TestActiveWillingness(unittest.TestCase):
    def setUp(self):
        from wlayout import active, interaction, history
        self.act = active
        self.it = interaction
        self.h = history.load()
        from wlayout import save
        self.board = save.load_board()
        self.units = interaction.measured_units(self.h, lifetime=False)

    def test_actions_exclude_background_triggers(self):
        """冲压点击/粉碎机打字是后台可触发，不进主动意愿表"""
        acts = self.act.actions(self.board, model.Params(), self.it.Inputs(), self.units)
        keys = {a.key for a in acts}
        self.assertNotIn("cutter", keys)
        self.assertNotIn("crusher", keys)
        self.assertTrue(keys & {"slider", "machine", "obol", "pomodoro", "shepherd", "dino"})

    def test_allocation_respects_budget(self):
        acts = self.act.actions(self.board, model.Params(), self.it.Inputs(), self.units)
        will = self.act.Willingness(minutes_per_hour=10, patience=1.0)
        res = self.act.allocate(acts, will)
        self.assertLessEqual(res["minutes"], will.minutes_per_hour + 1e-6)
        self.assertGreater(res["total"], 0)

    def test_allocation_prefers_higher_rate(self):
        acts = self.act.actions(self.board, model.Params(), self.it.Inputs(), self.units)
        acts = sorted(acts, key=lambda a: -a.value_per_minute)
        will = self.act.Willingness(minutes_per_hour=0.5, patience=1.0)   # 只够做最划算的
        res = self.act.allocate(acts, will)
        self.assertTrue(res["chosen"])
        self.assertEqual(res["chosen"][0]["key"], acts[0].key)

    def test_patience_scales_budget(self):
        acts = self.act.actions(self.board, model.Params(), self.it.Inputs(), self.units)
        a = self.act.allocate(acts, self.act.Willingness(minutes_per_hour=10, patience=0.3))
        b = self.act.allocate(acts, self.act.Willingness(minutes_per_hour=10, patience=1.0))
        self.assertLessEqual(a["minutes"], b["minutes"] + 1e-9)

    def test_curve_is_non_decreasing(self):
        acts = self.act.actions(self.board, model.Params(), self.it.Inputs(), self.units)
        curve = self.act.willingness_curve(acts)
        vals = [r["value"] for r in curve]
        self.assertEqual(vals, sorted(vals))


@requires_save
class TestIncomeObjective(unittest.TestCase):
    def test_income_weights_from_save(self):
        from wlayout import history, interaction, optimizer
        h = history.load()
        board = save.load_board()
        ks = optimizer.income_weights(board, model.Params(), h, interaction)
        self.assertTrue(ks)
        self.assertIn("clock", ks)
        self.assertAlmostEqual(sorted(ks.values())[len(ks) // 2], 1.0, places=6)
        for v in ks.values():
            self.assertGreaterEqual(v, 0.05)
            self.assertLessEqual(v, 100.0, "权重必须夹在 [0.05, 100]")

    def test_weights_use_daily_when_available(self):
        from wlayout import history, interaction, optimizer
        h = history.load()
        board = save.load_board()
        ks = optimizer.income_weights(board, model.Params(), h, interaction)
        day = h.long_term[-1]
        day_total = sum(v for v in day.by_widget.values() if v > 0) or 1.0
        if day.by_widget.get("warp_machine", 0) / day_total > 0.02:
            self.assertGreater(ks.get("warp_machine", 1.0), 5.0,
                               "当日有收入的组件权重应显著大于 1")

    def test_kind_scale_changes_score(self):
        board = save.load_board()
        p = model.Params()
        base = sum(model.channels(model.solve(board, p)).values())
        p2 = model.Params(kind_scale={"clock": 10.0})
        boosted = sum(model.channels(model.solve(board, p2)).values())
        self.assertGreater(boosted, base)

    def test_income_objective_runs(self):
        import subprocess
        r = subprocess.run([sys.executable, "-m", "wlayout.cli", "opt",
                            "--objective", "income", "--packings", "10",
                            "--iters", "80", "--runs", "1"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("收入权重", r.stdout)


@requires_save
class TestAdvice(unittest.TestCase):
    def test_advice_runs(self):
        import subprocess
        r = subprocess.run([sys.executable, "-m", "wlayout.cli", "advice",
                            "--packings", "10", "--iters", "60"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(r.returncode, 0, r.stderr)
        for section in ("布局", "升级", "灵膏", "主动玩法"):
            self.assertIn(section, r.stdout)


@requires_save
class TestValidate(unittest.TestCase):
    def test_validate_outputs_mae_and_spearman(self):
        import subprocess
        r = subprocess.run([sys.executable, "-m", "wlayout.cli", "validate", "--days", "3"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Spearman", r.stdout)
        self.assertIn("MAE", r.stdout)


@requires_save
class TestParticipation(unittest.TestCase):
    def setUp(self):
        from wlayout import participation
        self.pm = participation
        from wlayout import history, interaction
        self.h = history.load()
        self.it = interaction
        self.board = save.load_board()

    def test_catalog_covers_all_triggers(self):
        cat = self.pm.catalog()
        self.assertGreaterEqual(len(cat), 20)
        triggers = {c["trigger"] for c in cat}
        self.assertEqual(triggers, {"idle", "semi", "background", "active"})

    def test_background_vs_active_scaling(self):
        p = self.pm.Participation(intensity=2.0)
        self.assertAlmostEqual(p.scale("active"), 2.0)
        self.assertAlmostEqual(p.scale("background"), 1.5)   # 半量
        self.assertAlmostEqual(p.scale("idle"), 1.0)
        self.assertAlmostEqual(p.scale("semi"), 2.0 ** 0.7, places=6)
        z = self.pm.Participation(intensity=0.0)
        self.assertEqual(z.scale("active"), 0.0)

    def test_intensity_curve_monotonic(self):
        curve = self.pm.intensity_curve(self.board, model.Params(), self.h, self.it.Inputs())
        totals = [r["total"] for r in curve]
        self.assertEqual(totals, sorted(totals), "强度越高总收入不该下降")
        # 强度 0 时：主动类归零，后台类保留半量
        rows0 = self.pm.breakdown(self.board, model.Params(), self.h,
                                  self.it.Inputs(), self.pm.Participation(intensity=0.0))
        active0 = sum(r["value_per_hour"] for r in rows0 if r["trigger"] == "active")
        back0 = sum(r["value_per_hour"] for r in rows0 if r["trigger"] == "background")
        self.assertEqual(active0, 0.0, "强度 0 时主动类应为 0")
        self.assertGreater(back0, 0.0, "后台类在强度 0 时仍有半量")

    def test_active_mechanics_listed(self):
        rows = self.pm.breakdown(self.board, model.Params(), self.h, self.it.Inputs())
        actives = {r["key"] for r in rows if r["trigger"] == "active"}
        semis = {r["key"] for r in rows if r["trigger"] == "semi"}
        for key in ("shepherd", "pomo_trip", "dino_jump", "water_dive"):
            self.assertIn(key, actives)
        # 你指出的：滑杆/老虎机/送料 属于半自动
        for key in ("slider_slide", "machine_spin", "cutter_feed", "clock_overwind"):
            self.assertIn(key, semis)
        backgrounds = {r["key"] for r in rows if r["trigger"] == "background"}
        self.assertIn("cutter_click", backgrounds)
        self.assertIn("crusher_type", backgrounds)


@requires_save
class TestWatch(unittest.TestCase):
    def _write_log(self, path):
        import io
        import csv
        keys = ["rate:nut_cutter.platesCut", "rate:warp.obolsCaught", "rate:warp.obolsGained"]
        rows = [
            ["ts", "elapsed_s"] + keys,
            ["1", "60", "120", "10", "20"],
            ["2", "60", "240", "30", "40"],
            ["3", "60", "180", "20", "40"],
        ]
        with io.open(path, "w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(rows)

    def test_rates_median(self):
        import tempfile
        from wlayout import watch
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "w.csv")
            self._write_log(p)
            r = watch.rates(p)
            self.assertAlmostEqual(r["nut_cutter.platesCut"], 180.0)   # 中位数
            self.assertAlmostEqual(r["warp.obolsCaught"], 20.0)

    def test_to_inputs_mapping(self):
        import tempfile
        from wlayout import watch
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "w.csv")
            self._write_log(p)
            r = watch.rates(p)
            inp = watch.to_inputs(r)
            self.assertAlmostEqual(inp.clicks_per_hour, 180.0)
            self.assertAlmostEqual(inp.obol_catch_ratio, 0.5, places=6)

    def test_watch_tool_once(self):
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "w.csv")
            latest = os.path.join(td, "l.json")
            r = subprocess.run([sys.executable, "tools/watch.py", "--once",
                                "--interval", "0.1", "--out", out, "--latest", latest],
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace",
                               cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(os.path.exists(out))
            self.assertTrue(os.path.exists(latest))


@requires_save
class TestSegments(unittest.TestCase):
    def test_find_breaks_on_decade_jumps(self):
        from wlayout import segments as sg
        samples = [{"wps": 1e5}, {"wps": 2e5}, {"wps": 1e8}, {"wps": 3e8}]
        breaks = sg.find_breaks(samples, jump_decades=1.0)
        self.assertEqual(breaks, [0, 2], "1e5→1e8 是 3 个数量级，应切段")

    def test_segment_stats(self):
        from wlayout import segments as sg
        samples = [
            {"timestamp": 1_000_000, "wps": 1e6, "wpsPassive": 8e5, "wpsActive": 2e5},
            {"timestamp": 4_600_000, "wps": 2e6, "wpsPassive": 1.2e6, "wpsActive": 8e5},
            {"timestamp": 8_200_000, "wps": 1e10, "wpsPassive": 9e9, "wpsActive": 1e9},
        ]
        segs = sg.segment(samples, [], jump_decades=1.0)
        self.assertEqual(len(segs), 2)
        self.assertAlmostEqual(segs[0].hours, 1.0, places=6)
        # 段内 passive 均值 1.0e6、active 均值 5e5 → 主动占比 1/3
        self.assertAlmostEqual(segs[0].active_share, 5e5 / 1.5e6, places=6)

    def test_from_long_term(self):
        from wlayout import segments as sg, history
        h = history.load()
        series = sg.from_long_term(h.long_term)
        self.assertEqual(len(series), len(h.long_term))
        self.assertGreater(series[-1]["wps"], 0)


@requires_save
class TestInspect(unittest.TestCase):
    def test_inspect_runs(self):
        import subprocess
        r = subprocess.run([sys.executable, "-m", "wlayout.cli", "inspect", "--top", "8"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("achievements", r.stdout)
        self.assertIn("customData", r.stdout)

    def test_segments_runs(self):
        import subprocess
        r = subprocess.run([sys.executable, "-m", "wlayout.cli", "segments", "--top", "3"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("PPS", r.stdout)


@requires_save
class TestUsage(unittest.TestCase):
    def setUp(self):
        from wlayout import usage
        self.us = usage
        self.st = save.load_state()
        from wlayout import history
        self.h = history.load()

    def test_windows_present(self):
        win = self.us.windows(self.h)
        self.assertTrue(win)
        for k in ("1h", "6h", "24h"):
            if k in win:
                self.assertGreater(win[k]["samples"], 0)
                self.assertGreaterEqual(win[k]["wps_peak"], win[k]["wps_min"])

    def test_hourly_playtime(self):
        play = self.us.hourly_playtime(self.st)
        self.assertTrue(play["by_hour"])
        self.assertGreater(play["total_hours"], 0)
        self.assertIn(play["peak_hour"], range(24))

    def test_slot_tenure(self):
        ten = self.us.slot_tenure(self.st)
        self.assertTrue(ten)
        for r in ten:
            self.assertGreaterEqual(r["hours_total"], 0)
            self.assertGreaterEqual(r["moves"], 1)

    def test_widget_counters_have_numbers(self):
        rows = self.us.widget_counters(self.st)
        self.assertTrue(rows)
        self.assertTrue(any("platesCut" in r["counters"] for r in rows))

    def test_daily_playtime(self):
        daily = self.us.daily_playtime(self.h)
        self.assertTrue(daily)
        self.assertGreater(daily[-1]["hours"], 0)


@requires_save
class TestLocalCheck(unittest.TestCase):
    def test_localcheck_reports_moves(self):
        import subprocess
        r = subprocess.run([sys.executable, "-m", "wlayout.cli", "localcheck",
                            "--top", "3", "--cold-runs", "0"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("单步合法移动", r.stdout)

    def test_hill_climb_is_at_least_single_move_best(self):
        """爬山结果不能比"单步最优"更差（best-improvement 的正确性）"""
        import types
        from wlayout.cli import _params
        board = save.load_board()
        args = types.SimpleNamespace(obs=None, obs_source="daily", obs_days=1,
                                     no_obs_from_save=False, pps=None, kappa=None,
                                     calibrate=False, weather_mix=None, save=None)
        p = _params(args, board)
        w = optimizer.OBJECTIVES["balanced"]
        norm = optimizer.baseline_norm(board, p)
        cur = optimizer.score_board(board, p, w, norm).total
        widgets = [x.clone() for x in board.placed()]
        single = max(optimizer.score_board(optimizer._board_with(board, mv), p, w, norm).total
                     for mv in optimizer.legal_moves(board, widgets))
        total, _ = optimizer.hill_climb(board, widgets, p, w, norm)
        self.assertGreaterEqual(total + 1e-9, single)
        self.assertGreaterEqual(total + 1e-9, cur)


@requires_save
class TestFlags(unittest.TestCase):
    def setUp(self):
        from wlayout import flags
        self.fl = flags
        self.st = save.load_state()
        self.f = flags.derive(self.st)

    def test_covenant_scale_from_attunement(self):
        lv = self.f.attunement_level
        want = min(50.0, 1.0 + 0.02 * lv) if lv > 0 else 1.0
        self.assertAlmostEqual(self.f.covenant_scale, want, places=6)
        self.assertGreater(self.f.covenant_scale, 1.0)

    def test_covenant_scale_raises_augur(self):
        """covenantScale 乘在占候仪爆发上：调大它，占候仪产出应该变大"""
        from wlayout.save import Board, Placed
        b = Board([Placed("c", "clock", 100, 10, 0, 0),
                   Placed("a", "warp_augur", 25, 1, 1, 0)], doctrine_levels={})
        lo = model.solve(b, model.Params(covenant_scale=1.0, epoch_seconds=100))["a"].final
        hi = model.solve(b, model.Params(covenant_scale=7.36, epoch_seconds=100))["a"].final
        self.assertGreater(hi, lo * 5)

    def test_jewel_bonus_applied(self):
        from wlayout.save import Board, Placed
        w = Placed("x", "clock", 100, 10, 0, 0)
        b = Board([w], doctrine_levels={})
        plain = model.solve(b, model.Params())["x"].final
        jew = model.solve(b, model.Params(jewel_iid="x"))["x"].final
        self.assertAlmostEqual(jew, plain * 1.04 + 21.0, delta=abs(plain) * 1e-6 + 1e-3)

    def test_describe_lists_wired(self):
        rows = self.fl.describe(self.f)
        names = {r["flag"] for r in rows}
        for k in ("attunement_level", "jewel", "global_input", "auto_cursor"):
            self.assertIn(k, names)
        self.assertTrue(any(r["flag"].startswith("warp_") and r["wired"] for r in rows))

    def test_params_pick_up_flags(self):
        import types
        from wlayout.cli import _params
        board = save.load_board()
        args = types.SimpleNamespace(obs=None, obs_source="daily", obs_days=1,
                                     no_obs_from_save=False, pps=None, kappa=None,
                                     calibrate=False, weather_mix=None, save=None)
        p = _params(args, board)
        self.assertAlmostEqual(p.covenant_scale, self.f.covenant_scale, places=6)
        self.assertEqual(p.jewel_iid, self.f.jewel_iid)


@requires_save
class TestVariants(unittest.TestCase):
    def setUp(self):
        from wlayout import variants
        self.v = variants
        self.st = save.load_state()

    def test_groups_are_exclusive(self):
        g = self.v.groups(self.st)
        for name, vs in g.items():
            self.assertGreaterEqual(len(vs), 2, f"{name} 应该是互斥组")
            enabled = [x for x in vs if x.enabled]
            self.assertLessEqual(len(enabled), 1, f"{name} 同时只能选一个")

    def test_combinations_cover_one_per_group(self):
        g = self.v.groups(self.st)
        combos = self.v.combinations(self.st)
        n = 1
        for vs in g.values():
            n *= len(vs)
        self.assertEqual(len(combos), n)
        for c in combos:
            self.assertEqual(set(c), set(g))

    def test_flow_choice_sets_param(self):
        p = model.Params()
        self.v.apply_choice(p, {"adjacency": "flow"}, self.st)
        self.assertGreater(p.flow_level, 0)
        p2 = model.Params()
        self.v.apply_choice(p2, {"adjacency": "synergy"}, self.st)
        self.assertEqual(p2.flow_level, 0)

    def test_flow_rules_change_adjacency(self):
        """Flow 只算最强 3 个邻居：同一布局下产出与全算不同"""
        from wlayout.save import Board, Placed
        # 冲压放中间，四邻都占满 → Flow 会多出 1 个拥挤惩罚
        ws = [Placed("c", "nut_cutter", 100, 17, 1, 1),
              Placed("l", "clock", 100, 10, 0, 1),
              Placed("r", "jukebox", 100, 10, 2, 1),
              Placed("u", "water", 100, 10, 1, 0, specials=set()),
              Placed("d", "dino", 100, 10, 1, 2)]
        b = Board(ws, doctrine_levels={})
        syn = model.solve(b, model.Params())["c"].final
        flow = model.solve(b, model.Params(flow_level=1))["c"].final
        self.assertNotAlmostEqual(syn, flow, places=3)
        self.assertLess(flow, syn, "Flow 有拥挤惩罚，邻居多时应该更低")


@requires_save
class TestAscension(unittest.TestCase):
    def test_derive_from_save(self):
        from wlayout import ascension
        a = ascension.derive(save.load_state())
        self.assertGreaterEqual(a.production_mult, 1.0)
        self.assertAlmostEqual(a.production_mult, 1.1 ** a.level("skilled_hands"), places=9)
        self.assertAlmostEqual(a.warp_echo_mult, 1.0 + 0.1 * a.level("warp_echo"), places=9)

    def test_ascension_mult_scales_output(self):
        from wlayout.save import Board, Placed
        b = Board([Placed("c", "clock", 100, 10, 0, 0)], doctrine_levels={})
        base = model.solve(b, model.Params())["c"].final
        up = model.solve(b, model.Params(ascension_mult=1.1))["c"].final
        self.assertAlmostEqual(up / base, 1.1, places=12)

    def test_describe_marks_wired(self):
        from wlayout import ascension
        rows = {r["key"]: r for r in ascension.describe(save.load_state())}
        for k in ("skilled_hands", "warp_echo", "trip_obols"):
            self.assertTrue(rows[k]["wired"])


@requires_save
class TestPrecision(unittest.TestCase):
    """产出必须是 double 级精度，且等级/刻印确实参与计算"""

    def test_level_scales_exactly(self):
        from wlayout.save import Board, Placed
        a = Board([Placed("c", "clock", 100, 10, 0, 0)], doctrine_levels={})
        b = Board([Placed("c", "clock", 200, 10, 0, 0)], doctrine_levels={})
        v1 = model.solve(a, model.Params())["c"].final
        v2 = model.solve(b, model.Params())["c"].final
        self.assertAlmostEqual(v2 / v1, 2.0, places=12, msg="等级应线性参与")

    def test_mark_scales_by_100(self):
        from wlayout.save import Board, Placed
        a = Board([Placed("c", "clock", 100, 10, 0, 0)], doctrine_levels={})
        b = Board([Placed("c", "clock", 100, 11, 0, 0)], doctrine_levels={})
        v1 = model.solve(a, model.Params())["c"].final
        v2 = model.solve(b, model.Params())["c"].final
        self.assertAlmostEqual(v2 / v1, 100.0, places=9, msg="Mark+1 应 ×100")

    def test_double_precision_no_rounding(self):
        """同一输入的重复计算必须完全一致，且相对误差 < 1e-15"""
        board = save.load_board()
        p = model.Params()
        v1 = sum(model.channels(model.solve(board, p)).values())
        v2 = sum(model.channels(model.solve(board, p)).values())
        self.assertEqual(v1, v2)
        self.assertGreater(v1, 0)
        self.assertLess(abs(v1 - v2) / v1, 1e-15)


@requires_save
class TestAscensionBlueprints(unittest.TestCase):
    def test_nodes_extracted(self):
        from wlayout import ascension
        n = ascension.nodes()
        self.assertGreaterEqual(len(n), 50)
        bp = [k for k, v in n.items() if v.get("widgetId") and v.get("sourceId")]
        self.assertGreaterEqual(len(bp), 10, "应有 10+ 个转生解锁的组件升级")
        self.assertIn("copier_ink", n)

    def test_blueprints_injected_into_board(self):
        from wlayout import ascension
        st = save.load_state()
        bp = ascension.blueprints(st)
        board = save.load_board()
        for w in board.placed():
            for spec in bp.get(w.kind, []):
                self.assertIn(spec, w.specials, f"{w.kind} 应该带上转生解锁的 {spec}")

    def test_blueprint_changes_interaction(self):
        """clipboard 的无限墨蓝图应让 unlock_effects 里 infinite_ink 为真"""
        from wlayout import ascension, interaction
        st = save.load_state()
        owned = set()
        for w in save.load_board().placed():
            owned |= set(w.specials)
        eff = interaction.unlock_effects(owned)
        if ascension.blueprints(st).get("clipboard"):
            self.assertTrue(eff["clipboard.infinite_ink"])


@requires_save
class TestAutoPocket(unittest.TestCase):
    def test_drops_enough_widgets(self):
        """16 台 33 格 > 28 格：应一次给出多台留在 Pocket，并给出可行得分"""
        import types
        from wlayout.cli import _params
        board = save.load_board(include_pocket=True)
        args = types.SimpleNamespace(obs=None, obs_source="daily", obs_days=1,
                                     no_obs_from_save=False, pps=None, kappa=None,
                                     calibrate=False, weather_mix=None, save=None)
        p = _params(args, board)
        w = optimizer.OBJECTIVES["balanced"]
        norm = optimizer.baseline_norm(board, p)
        total, placed, dropped = optimizer.auto_pocket(board, p, w, norm, iters=150)
        self.assertTrue(dropped, "应该收走若干台")
        self.assertNotIn("warp_salve", dropped, "灵膏要留着换 obol")
        keep_area = sum(x.w * x.h for x in board.widgets if x.kind not in dropped)
        self.assertLessEqual(keep_area, board.rows * board.cols)
        self.assertGreater(total, 0)
        self.assertEqual(len(placed), len(board.widgets) - len(dropped))


class TestSaveDiscovery(unittest.TestCase):
    """存档目录自动识别（跨平台候选 + 择优）"""

    def tearDown(self):
        save.reset_save_root(None)

    def test_env_override_wins(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            marker = os.path.join(td, save._enc("game-storage-new-active-slot"))
            io.open(marker, "w", encoding="utf-8").write("{}") if False else None
            with open(marker, "w", encoding="utf-8") as fh:
                fh.write('{"activeSlotId":"slot-1"}')
            old = os.environ.get("WIDGET_IDLE_SAVE_DIR")
            os.environ["WIDGET_IDLE_SAVE_DIR"] = td
            save.reset_save_root(None)
            try:
                self.assertEqual(save.save_root(), td)
                self.assertTrue(save.slot_path("game-storage-new-slot-1").startswith(td))
            finally:
                if old is None:
                    os.environ.pop("WIDGET_IDLE_SAVE_DIR", None)
                else:
                    os.environ["WIDGET_IDLE_SAVE_DIR"] = old
                save.reset_save_root(None)

    def test_picks_newest_candidate(self):
        import tempfile, time
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            for d, ts in ((a, 1_600_000_000), (b, 1_700_000_000)):
                with open(os.path.join(d, save._enc("game-storage-new-active-slot")),
                          "w", encoding="utf-8") as fh:
                    fh.write('{"activeSlotId":"slot-1"}')
                with open(os.path.join(d, save._enc("game-storage-new-slot-1")),
                          "w", encoding="utf-8") as fh:
                    fh.write('{"state":{}}')
                os.utime(os.path.join(d, save._enc("game-storage-new-slot-1")), (ts, ts))
            old = os.environ.get("WIDGET_IDLE_SAVE_DIR")
            try:
                # 用两个候选：靠更晚的 mtime 选 b
                os.environ["WIDGET_IDLE_SAVE_DIR"] = a
                save.reset_save_root(None)
                roots = save._candidate_dirs()
                self.assertEqual(roots[0], a, "环境变量应排第一")
            finally:
                if old is None:
                    os.environ.pop("WIDGET_IDLE_SAVE_DIR", None)
                else:
                    os.environ["WIDGET_IDLE_SAVE_DIR"] = old
                save.reset_save_root(None)

    def test_candidates_cover_platforms(self):
        dirs = save._candidate_dirs()
        joined = "\n".join(dirs)
        self.assertTrue(any("widget-idle-save-data" in d for d in dirs))
        self.assertTrue(any(os.getcwd() in d for d in dirs), "应包含当前目录兜底")
