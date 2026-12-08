#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键自检：单元测试 + 关键命令冒烟

    python tools/check.py            # 全跑（约 40 秒）
    python tools/check.py --fast     # 跳过优化类重活

退出码 0 = 全绿。
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

SMOKE = [
    ("flags", ["-m", "wlayout.cli", "flags"], "covenantScale"),
    ("ascension", ["-m", "wlayout.cli", "ascension"], "skilled_hands"),
    ("variants", ["-m", "wlayout.cli", "variants"], "adjacency"),
    ("history", ["-m", "wlayout.cli", "history", "--days", "2"], "WpS"),
    ("usage", ["-m", "wlayout.cli", "usage", "--top", "2"], "生涯总量"),
    ("sim", ["-m", "wlayout.cli", "sim"], "总产出"),
    ("expect", ["-m", "wlayout.cli", "expect", "--top", "3"], "按类型汇总"),
    ("participation", ["-m", "wlayout.cli", "participation"], "参与强度"),
    ("salve", ["-m", "wlayout.cli", "salve"], "灵膏"),
    ("segments", ["-m", "wlayout.cli", "segments", "--top", "0"], "段"),
    ("inspect", ["-m", "wlayout.cli", "inspect", "--top", "3"], "achievements"),
    ("validate", ["-m", "wlayout.cli", "validate", "--days", "1"], "Spearman"),
    ("localcheck", ["-m", "wlayout.cli", "localcheck", "--cold-runs", "0"], "单步"),
    ("upgrade", ["-m", "wlayout.cli", "upgrade", "--top", "3", "--min-pct", "0"], "mark+1"),
]
HEAVY = [
    ("opt", ["-m", "wlayout.cli", "opt", "--packings", "10", "--iters", "80",
             "--runs", "1"], "推荐布局", 90),
    ("advice", ["-m", "wlayout.cli", "advice", "--packings", "10", "--iters", "80"],
     "收入总览", 90),
]


def run(name, cmd, expect, timeout=60):
    t0 = time.time()
    try:
        r = subprocess.run([PY] + cmd, cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return name, False, f"超时 >{timeout}s"
    dt = time.time() - t0
    ok = r.returncode == 0 and expect in (r.stdout + r.stderr)
    detail = "ok" if ok else (f"exit={r.returncode} 缺 '{expect}'"
                              + f" | {(r.stderr or r.stdout)[-160:]}")
    return name, ok, f"{detail}  ({dt:.1f}s)"


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    fast = "--fast" in sys.argv
    print("=" * 60)
    print("1) 单元测试")
    print("=" * 60)
    r = subprocess.run([PY, "-m", "unittest", "discover", "-s", "tests"],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    tail = (r.stderr or r.stdout).strip().splitlines()[-3:]
    print("\n".join(tail))
    tests_ok = r.returncode == 0

    print("")
    print("=" * 60)
    print("2) 命令冒烟")
    print("=" * 60)
    cases = SMOKE + ([] if fast else HEAVY)
    fails = []
    for name, cmd, expect, *rest in cases:
        timeout = rest[0] if rest else 60
        n, ok, detail = run(name, cmd, expect, timeout)
        print(f"  {'PASS' if ok else 'FAIL'}  {n:14}{detail}")
        if not ok:
            fails.append(n)

    print("")
    ok = tests_ok and not fails
    print("结果：" + ("全部通过" if ok else f"失败 {len(fails)} 项：{fails}"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
