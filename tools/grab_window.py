#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""截图：把游戏窗口抓成 PNG（Win32 PrintWindow，只读，不注入）

    python tools/grab_window.py --out assets/shot.png [--title "Widget Idle"]
"""
from __future__ import annotations

import argparse
import ctypes
import os
import sys
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def find_window(title_part: str):
    result = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if title_part.lower() in buf.value.lower() and user32.IsWindowVisible(hwnd):
                r = RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                result.append((hwnd, buf.value, (r.left, r.top, r.right, r.bottom)))
        return True

    user32.EnumWindows(cb, 0)
    return result


def capture(hwnd, path: str) -> str:
    from PIL import Image
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = user32.GetWindowDC(hwnd)
    memdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(memdc, bmp)
    ok = user32.PrintWindow(hwnd, memdc, 2)          # PW_RENDERFULLCONTENT
    if not ok:
        ok = user32.PrintWindow(hwnd, memdc, 0)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long),
                    ("biHeight", ctypes.c_long), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth, bi.biHeight = w, -h
    bi.biPlanes, bi.biBitCount, bi.biCompression = 1, 32, 0
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(memdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    img.save(path)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(hwnd, hdc)
    return path


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT),
                ("showCmd", wintypes.UINT), ("ptMinPosition", wintypes.POINT),
                ("ptMaxPosition", wintypes.POINT), ("rcNormalPosition", RECT)]


def resize_capture(hwnd, path: str, delay: float = 0.7) -> str:
    """临时最大化窗口 → 截图 → 还原（不动游戏内容）"""
    import time
    wp = WINDOWPLACEMENT()
    wp.length = ctypes.sizeof(WINDOWPLACEMENT)
    ok = user32.GetWindowPlacement(hwnd, ctypes.byref(wp))
    try:
        user32.ShowWindow(hwnd, 3)          # SW_MAXIMIZE
        user32.SetForegroundWindow(hwnd)
        time.sleep(delay)
        return capture(hwnd, path)
    finally:
        if ok:
            user32.SetWindowPlacement(hwnd, ctypes.byref(wp))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", default="Widget Idle")
    ap.add_argument("--out", default="assets/shot.png")
    ap.add_argument("--maximize", action="store_true", help="临时最大化再截，截完还原")
    args = ap.parse_args()
    wins = find_window(args.title)
    if not wins:
        print("没找到窗口；候选：")
        for hwnd, title, rect in find_window("")[:15]:
            print(f"  {hwnd} {title!r} {rect}")
        return 1
    wins.sort(key=lambda t: -((t[2][2] - t[2][0]) * (t[2][3] - t[2][1])))
    hwnd, title, rect = wins[0]
    print(f"窗口 {hwnd} {title!r} rect={rect}")
    if args.maximize:
        print("已保存", resize_capture(hwnd, args.out))
    else:
        print("已保存", capture(hwnd, args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
