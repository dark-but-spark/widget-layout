# -*- coding: utf-8 -*-
"""python -m wlayout [命令...]  —— 也给 PyInstaller 当入口脚本用"""
from __future__ import annotations

import sys

from wlayout.cli import main

if __name__ == "__main__":
    sys.exit(main())
