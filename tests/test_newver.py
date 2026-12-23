#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""新版（Dec-2025 构建）公式的回归测试：python -m unittest tests.test_newver -v

验证 `wlayout/newver.py` 的 Python 翻译数值（mark 倍率 / 协同系数 / 巡航与滴水石基准 /
调谐 / 余响曲线 / 合券 / Piecework 阈值）。
"""
from __future__ import annotations

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wlayout import newver as nv  # noqa: E402


class TestTranslateCore(unittest.TestCase):
    def test_mark_mult(self):
        self.assertEqual(nv.mark_mult(1), 1)
        self.assertEqual(nv.mark_mult(5), 1e8)
        self.assertEqual(nv.mark_mult(33), 100.0 ** 32)

    def test_Q_(self):
        # 游戏原函数返回：Q_("nut_cutter",100,33) = 7.917666279507227（手算 .375·1.1^32）
        self.assertAlmostEqual(nv.Q_("nut_cutter", 100, 33), 0.375 * 1.1 ** 32, places=9)
        self.assertAlmostEqual(nv.Q_("char_crusher", 100, 33), 0.275 * 100 / 140 * 1.1 ** 32, places=9)
        self.assertAlmostEqual(nv.Q_("thermal_slider", 100, 33), 0.12 * 100 / 160 * 1.1 ** 32, places=9)
        self.assertAlmostEqual(nv.Q_("dino", 100, 30), 0.06 * 100 / 140 * 1.1 ** 29, places=9)
        self.assertEqual(nv.Q_("nope", 100, 1), 0.0)
        self.assertEqual(nv.Q_("nut_cutter", 0, 1), 0.0)

    def test_link_strength_and_diag(self):
        self.assertEqual(nv.link_strength(0), 1.0)
        self.assertEqual(nv.link_strength(3), 1.05)
        self.assertEqual(nv.link_strength(781), 14.0)      # 781//3=260 → 1+13

    def test_attunement_mult(self):
        self.assertEqual(nv.attunement_mult(0), 1.0)
        self.assertAlmostEqual(nv.attunement_mult(744), 15.88)
        self.assertEqual(nv.attunement_mult(10 ** 6), 50.0)

    def test_slider_cruise_constants(self):
        self.assertEqual(nv.iVe(["thermal_slider_internal_combustion"]), 1200)
        self.assertEqual(nv.iVe(["thermal_slider_two_stroke"]), 675)
        self.assertEqual(nv.iVe([]), 300)
        self.assertEqual(nv.Ggo(["thermal_slider_internal_combustion"]), 3.0)
        self.assertEqual(nv.Ggo(["thermal_slider_two_stroke"]), 2.0)
        self.assertEqual(nv.Ggo([]), 0.75)
        self.assertEqual(nv.Fpo(["thermal_slider_cvt"], 1.68), 1.68)
        self.assertEqual(nv.Fpo(["thermal_slider_cvt"], 3.0), 2.0)    # capRatio=2
        self.assertEqual(nv.Fpo([], 1.68), 1.0)
        self.assertEqual(nv.Fpo(["thermal_slider_cvt"], None), 1.0)

    def test_crusher_variants(self):
        self.assertEqual(nv.crusher_variant([]), "standard")
        self.assertEqual(nv.crusher_variant(["char_crusher_dripstone"]), "dripstone")
        self.assertEqual(nv.crusher_variant(["char_crusher_downpour"]), "downpour")
        self.assertEqual(nv.crusher_variant(["char_crusher_dripstone", "char_crusher_downpour"]), "dripstone")
        self.assertAlmostEqual(nv.bSo(False), 11.2)
        self.assertAlmostEqual(nv.bSo(True), 22.4)
        self.assertAlmostEqual(nv.ySo(False), 0.4)
        self.assertAlmostEqual(nv.ySo(True), 0.8)


class TestEchoMath(unittest.TestCase):
    def test_NXo_table(self):
        self.assertEqual(nv.NXo(1), 8)
        self.assertEqual(nv.NXo(5), 18)
        self.assertEqual(nv.NXo(10), 30)
        self.assertEqual(nv.NXo(15), 42)
        self.assertEqual(nv.NXo(25), 65)
        self.assertEqual(nv.NXo(40), 100)
        self.assertEqual(nv.NXo(50), 136)
        self.assertEqual(nv.NXo(83), 347)
        self.assertEqual(nv.NXo(95), 586)
        self.assertEqual(nv.NXo(99), 902)
        self.assertEqual(nv.NXo(100), 1500)

    def test_coupon_echo(self):
        self.assertEqual(nv.coupon_echo({"type": "premium", "pct": 99, "siteId": "reissue"}), 1353)
        self.assertEqual(nv.coupon_echo({"type": "basic", "pct": 99, "siteId": "reissue"}), 902)
        self.assertEqual(nv.coupon_echo({"type": "premium", "pct": 100, "siteId": "x"}), 2250)
        self.assertEqual(nv.coupon_echo({"type": "basic", "pct": 100, "siteId": "x"}), 1500)
        self.assertEqual(nv.coupon_echo({"type": "premium", "pct": 1, "siteId": "splice"}), 35)
        self.assertEqual(nv.coupon_echo({"type": "premium", "pct": 50, "forItem": "x"}), 0)
        self.assertEqual(nv.coupon_echo({"type": "premium", "pct": 50, "siteId": "promo"}), 0)

    def test_czt(self):
        self.assertEqual(nv.czt(92, 80), 95)
        self.assertEqual(nv.czt(83, 80), 90)
        self.assertEqual(nv.czt(25, 48), 55)     # JS Math.round 54.5 → 55
        self.assertEqual(nv.czt(97, 48), 98)
        self.assertEqual(nv.czt(98, 67), 99)
        self.assertIsNone(nv.czt(83, 5))         # 结果不大于 83 → 不能合
        self.assertIsNone(nv.czt(98, 48))
        self.assertIsNone(nv.czt(99, 99))

    def test_piecework_threshold(self):
        self.assertTrue(nv.piecework_worth(80, False))
        self.assertTrue(nv.piecework_worth(54, False))
        self.assertFalse(nv.piecework_worth(50, False))
        self.assertTrue(nv.piecework_worth(40, True))
        self.assertTrue(nv.piecework_worth(99, False))          # 99 → 100
        self.assertEqual(nv.PIECEWORK_THRESHOLD, {"basic": 54, "premium": 38})

    def test_boost_ev(self):
        # 99 → 100 必成：basic 902→1500
        self.assertEqual(nv.boost_ev(99, False), 1500)
        # 95 → 98..99 的平均 (766+902)/2 附近
        ev = nv.boost_ev(95, False)
        self.assertTrue(586 < ev < 902)


class TestSolveSmoke(unittest.TestCase):
    """solve() 的冒烟测试（不依赖真实存档）"""

    def test_dripstone_crusher_gets_final_but_cutter_is_zero(self):
        from wlayout.save import Board, Placed
        ws = [
            Placed("c", "nut_cutter", 100, 33, 1, 1, {"nut_cutter_synergy"}),
            Placed("r", "char_crusher", 100, 33, 0, 1, {"char_crusher_dripstone",
                                                       "char_crusher_synergy"}),
            Placed("clk", "clock", 100, 33, 1, 2, set()),
        ]
        b = Board(ws, rows=7, cols=4,
                  doctrine_levels={"workshop": {"level": 0}, "synergy": {"level": 0},
                                   "attunement": {"level": 0}})
        st = {"upgrades": b.doctrine_levels, "placedWidgets": [], "ascension": {}}
        sol = nv.solve(b, st)
        det = sol["details"]
        self.assertEqual(det["c"]["final"], 0.0)          # 冲压机 baseProduction=0 → final=0
        self.assertGreater(det["r"]["own"], 0.0)          # 滴水石粉碎机有自身产出
        self.assertGreater(det["r"]["final"], det["r"]["own"])   # 且它接协同
        cut = nv.cut_synergy(b, st)["c"]
        self.assertGreater(cut["per_cut_bonus"], 0.0)
        kinds = dict(cut["parts"])
        self.assertEqual(kinds.get("char_crusher"), det["r"]["final"])


if __name__ == "__main__":
    unittest.main()
