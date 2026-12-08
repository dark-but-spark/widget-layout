#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从运行中的游戏进程里「捞」贴图（Windows，只读内存，不注入、不改游戏）

背景：新版/旧版的 assets.pak 都是 WIPAK002 加密容器（熵 8.0，无明文目录），
但运行时引擎会把贴图解出来放在堆里，所以可以从进程内存里把 PNG/WebP/JPEG 抠出来。

用法：
    python tools/carve_textures.py --pid 24712 --out assets/carved
    python tools/carve_textures.py --name "Widget Idle.exe" --out assets/carved
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import os
import struct
import sys
from ctypes import wintypes

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
MEM_COMMIT = 0x1000
PAGE_NOACCESS = 0x01
PAGE_GUARD = 0x100
READ_CHUNK = 4 << 20
SKIP_TYPE = {0x1000000}          # MEM_IMAGE：这些来自磁盘上的 dll/exe，不用扫


class MEMORY_BASIC_INFORMATION64(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_ulonglong),
        ("AllocationBase", ctypes.c_ulonglong),
        ("AllocationProtect", wintypes.DWORD),
        ("__alignment1", wintypes.DWORD),
        ("RegionSize", ctypes.c_ulonglong),
        ("State", wintypes.DWORD),
        ("Protect", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("__alignment2", wintypes.DWORD),
    ]


k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.OpenProcess.restype = wintypes.HANDLE
k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
k32.VirtualQueryEx.restype = ctypes.c_size_t
k32.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p,
                               ctypes.POINTER(MEMORY_BASIC_INFORMATION64), ctypes.c_size_t]
k32.ReadProcessMemory.restype = wintypes.BOOL
k32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                  ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.CloseHandle.argtypes = [wintypes.HANDLE]


def find_pid(name: str) -> int:
    import subprocess
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, encoding="gbk", errors="replace").stdout
    pids = []
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) >= 2 and parts[0].lower() == name.lower():
            try:
                pids.append((int(parts[1]), int(parts[4].replace(",", "").replace(" K", "") or 0)))
            except Exception:
                pass
    if not pids:
        raise SystemExit(f"没找到进程 {name}")
    pids.sort(key=lambda t: -t[1])
    return pids[0][0]


def regions(handle):
    addr = 0
    mbi = MEMORY_BASIC_INFORMATION64()
    max_addr = 0x7FFFFFFFFFFF
    while addr < max_addr:
        if not k32.VirtualQueryEx(handle, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            break
        if (mbi.State == MEM_COMMIT and mbi.Type not in SKIP_TYPE
                and not (mbi.Protect & PAGE_NOACCESS) and not (mbi.Protect & PAGE_GUARD)):
            yield mbi.BaseAddress, mbi.RegionSize
        addr = mbi.BaseAddress + mbi.RegionSize
        if mbi.RegionSize == 0:
            break


def read_region(handle, base, size):
    buf = ctypes.create_string_buffer(size)
    got = ctypes.c_size_t(0)
    if k32.ReadProcessMemory(handle, ctypes.c_void_p(base), buf, size, ctypes.byref(got)):
        return buf.raw[:got.value]
    return b""


def extract_images(data: bytes):
    """在内存块里找 PNG/WebP/JPEG 并返回完整字节"""
    out = []
    i = 0
    n = len(data)
    while True:
        i = data.find(b"\x89PNG\r\n\x1a\n", i)
        if i < 0:
            break
        j = data.find(b"IEND", i)
        if j > 0:
            blob = data[i:j + 8]
            if 200 < len(blob) < 8 << 20:
                out.append(("png", blob))
        i += 8
    i = 0
    while True:
        i = data.find(b"RIFF", i)
        if i < 0 or i + 12 > n:
            break
        if data[i + 8:i + 12] == b"WEBP":
            size = struct.unpack("<I", data[i + 4:i + 8])[0] + 8
            if 200 < size < 8 << 20 and i + size <= n:
                out.append(("webp", data[i:i + size]))
        i += 4
    i = 0
    while True:
        i = data.find(b"\xff\xd8\xff", i)
        if i < 0:
            break
        j = data.find(b"\xff\xd9", i)
        if j > 0 and 200 < j + 2 - i < 8 << 20:
            out.append(("jpg", data[i:j + 2]))
        i += 3
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int)
    ap.add_argument("--name", default="Widget Idle.exe")
    ap.add_argument("--out", default="assets/carved")
    ap.add_argument("--max-mb", type=int, default=1600, help="最多扫多少 MB 内存")
    args = ap.parse_args()

    pid = args.pid or find_pid(args.name)
    os.makedirs(args.out, exist_ok=True)
    h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
    if not h:
        raise SystemExit(f"OpenProcess 失败（pid={pid}），试试用管理员权限运行")
    print(f"扫描 pid={pid}")
    seen, saved, scanned = set(), 0, 0
    try:
        for base, size in regions(h):
            if scanned > args.max_mb << 20:
                break
            off = 0
            while off < size:
                chunk = min(READ_CHUNK, size - off)
                data = read_region(h, base + off, chunk)
                scanned += len(data)
                for kind, blob in extract_images(data):
                    h5 = hashlib.sha1(blob).hexdigest()[:16]
                    if h5 in seen:
                        continue
                    seen.add(h5)
                    path = os.path.join(args.out, f"{h5}.{kind}")
                    with open(path, "wb") as fh:
                        fh.write(blob)
                    saved += 1
                off += chunk
    finally:
        k32.CloseHandle(h)
    print(f"扫描 {scanned / 1e6:.0f} MB，抠出 {saved} 张图 → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
