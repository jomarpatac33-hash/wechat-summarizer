#!/usr/bin/env python3
"""
Windows 版微信 SQLCipher 密钥提取器

用 pymem + ctypes (VirtualQueryEx) 扫描微信进程内存，
实现 salt锚定 + 对齐爆破 两种策略，提取 AES 解密密钥。

等效于 Mac 版的 extract_wechat_key_raw.py。

依赖：pip install pymem pycryptodome
"""

import sys
import os
import glob
import json
import struct
import hashlib
import hmac as hmac_mod
import ctypes
from ctypes import wintypes
import time

import pymem

PAGE_SZ = 4096
KEY_SZ = 32
SALT_SZ = 16
SALT_WINDOW = 4096
BRUTE_ALIGN = 8
CHUNK_SZ = 8 * 1024 * 1024  # 8MB per read
MAX_REGION = 600 * 1024 * 1024  # skip huge mappings

WE_CHAT_DATA_GLOBS = [
    os.path.expandvars("%USERPROFILE%/xwechat_files/*/db_storage"),
    "D:/xwechat_files/*/db_storage",
    os.path.expandvars("%USERPROFILE%/Documents/WeChat Files/*/Msg"),
]

OUTPUT_FILE = "wechat_keys.json"

# Windows API definitions
kernel32 = ctypes.windll.kernel32

MEM_COMMIT = 0x1000
PAGE_READWRITE = 0x04
PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400

class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", wintypes.DWORD),
        ("PartitionId", wintypes.WORD),
        ("RegionSize", ctypes.c_size_t),
        ("State", wintypes.DWORD),
        ("Protect", wintypes.DWORD),
        ("Type", wintypes.DWORD),
    ]


def find_db_dir():
    for pattern in WE_CHAT_DATA_GLOBS:
        candidates = glob.glob(pattern)
        scored = []
        for c in candidates:
            msg_db = os.path.join(c, "message", "message_0.db")
            if os.path.exists(msg_db):
                scored.append((os.path.getsize(msg_db), c))
        if scored:
            scored.sort(reverse=True)
            return scored[0][1]
    raise RuntimeError(f"找不到微信数据库。搜索: {WE_CHAT_DATA_GLOBS}")


def collect_db_files(db_dir):
    db_files, salt_to_dbs = [], {}
    for root, _, files in os.walk(db_dir):
        for f in files:
            if not f.endswith(".db") or f.endswith("-wal") or f.endswith("-shm"):
                continue
            path = os.path.join(root, f)
            if os.path.getsize(path) < PAGE_SZ:
                continue
            rel = os.path.relpath(path, db_dir).replace("\\", "/")
            with open(path, "rb") as fh:
                page1 = fh.read(PAGE_SZ)
            salt = page1[:SALT_SZ].hex()
            db_files.append((rel, path, salt, page1))
            salt_to_dbs.setdefault(salt, []).append(rel)
    return db_files, salt_to_dbs


def verify_key_for_db(enc_key, db_page1):
    salt = db_page1[:SALT_SZ]
    mac_salt = bytes(b ^ 0x3A for b in salt)
    mac_key = hashlib.pbkdf2_hmac("sha512", enc_key, mac_salt, 2, dklen=KEY_SZ)
    hmac_data = db_page1[SALT_SZ:PAGE_SZ - 80 + 16]
    stored = db_page1[PAGE_SZ - 64:PAGE_SZ]
    h = hmac_mod.new(mac_key, hmac_data, hashlib.sha512)
    h.update(struct.pack("<I", 1))
    return h.digest() == stored


def record(enc_key_bytes, p1map, key_map, remaining, salt_to_dbs, note=""):
    hit = [s for s in list(remaining) if verify_key_for_db(enc_key_bytes, p1map[s])]
    for s in hit:
        key_map[s] = enc_key_bytes.hex()
        remaining.discard(s)
        print(f"  [FOUND] {note} salt={s}")
        print(f"          key={enc_key_bytes.hex()}")
        print(f"          dbs: {', '.join(salt_to_dbs[s])}")
    return bool(hit)


def find_wechat_processes():
    procs = []
    for p in pymem.process.list_processes():
        name = p.szExeFile.decode() if isinstance(p.szExeFile, bytes) else str(p.szExeFile)
        if name.lower() in ("wechatappex.exe", "wechat.exe"):
            procs.append(p.th32ProcessID)
    return procs


def enum_regions(pm):
    """用 VirtualQueryEx 枚举已提交可读写区域"""
    regions = []
    addr = 0x10000
    h_process = pm.process_handle
    mbi = MEMORY_BASIC_INFORMATION()
    size = ctypes.sizeof(mbi)

    while True:
        ret = kernel32.VirtualQueryEx(
            ctypes.c_void_p(h_process),
            ctypes.c_void_p(addr),
            ctypes.byref(mbi),
            size,
        )
        if ret == 0:
            break

        base = mbi.BaseAddress
        region_size = mbi.RegionSize
        end = base + region_size

        if (end > base and
                mbi.State == MEM_COMMIT and
                mbi.Protect & 0xFF in (PAGE_READWRITE, 0x08, 0x40, 0x80) and  # rw, rw+copy, rw+execute, rw+guard
                region_size < MAX_REGION and
                region_size > 0):
            regions.append((base, region_size))

        addr = end
        if addr == 0 or addr > 0x7FFFFFFFFFFF:
            break
    return regions


def scan_regions(pm, regions, salt_bytes, p1map, remaining, salt_to_dbs, key_map):
    """扫描所有区域：先在每个区域里找 salt，再在 salt 附近找 key"""
    total = sum(s for _, s in regions) or 1
    scanned = 0
    last_pct = 0

    for base, size in regions:
        off = 0
        while off < size and remaining:
            chunk_sz = min(CHUNK_SZ, size - off)
            addr = base + off
            try:
                data = pm.read_bytes(addr, chunk_sz)
            except Exception:
                off += max(0, chunk_sz - (SALT_WINDOW + KEY_SZ))
                scanned += chunk_sz
                continue
            scanned += chunk_sz
            n = len(data)

            for salt in list(remaining):
                sb = salt_bytes[salt]
                i = data.find(sb)
                while i != -1 and salt in remaining:
                    lo = max(0, i - SALT_WINDOW)
                    hi = min(n - KEY_SZ, i + SALT_WINDOW)
                    for j in range(lo, hi + 1):
                        if verify_key_for_db(data[j:j + KEY_SZ], p1map[salt]):
                            record(data[j:j + KEY_SZ], p1map, key_map,
                                   remaining, salt_to_dbs,
                                   f"salt@0x{addr + i:012x}")
                            break
                    i = data.find(sb, i + 1)

            off += max(0, chunk_sz - (SALT_WINDOW + KEY_SZ))

        pct = min(100.0, scanned / total * 100)
        if pct - last_pct >= 15:
            last_pct = pct
            print(f"    [{pct:5.1f}%] {len(key_map)}/{len(salt_to_dbs)} keys found")


def scan_brute(pm, regions, probe_salt, p1map, key_map, remaining, salt_to_dbs):
    """Pass B：对齐爆破 - 按 8 字节对齐扫描所有 32 字节窗口"""
    probe_p1 = p1map[probe_salt]
    total = sum(s for _, s in regions) or 1
    scanned = 0
    last_pct = 0

    for base, size in regions:
        off = 0
        while off < size and remaining:
            chunk_sz = min(CHUNK_SZ, size - off)
            addr = base + off
            try:
                data = pm.read_bytes(addr, chunk_sz)
            except Exception:
                off += max(0, chunk_sz - KEY_SZ)
                scanned += chunk_sz
                continue
            scanned += chunk_sz
            n = len(data)

            # 对齐起始位置
            actual_addr = addr
            align_offset = (-actual_addr) % BRUTE_ALIGN
            for j in range(align_offset, n - KEY_SZ, BRUTE_ALIGN):
                if verify_key_for_db(data[j:j + KEY_SZ], probe_p1):
                    record(data[j:j + KEY_SZ], p1map, key_map,
                           remaining, salt_to_dbs,
                           f"brute@0x{actual_addr + j:012x}")
                    if remaining:
                        probe_salt2 = next(
                            (s for s in remaining if s == "d3d359f50f4e960346f10ea04025fbc4"),
                            next(iter(remaining))
                        )
                        probe_p1 = p1map[probe_salt2]
                    else:
                        break

            off += max(0, chunk_sz - KEY_SZ)

        pct = min(100.0, scanned / total * 100)
        if pct - last_pct >= 10:
            last_pct = pct
            print(f"    [{pct:5.1f}%] {len(key_map)}/{len(salt_to_dbs)} keys")


def main():
    print("=" * 60)
    print("  Windows WeChat SQLCipher Key Extractor")
    print("  (pymem + VirtualQueryEx memory scanner)")
    print("=" * 60)

    db_dir = find_db_dir()
    print(f"\n[*] DB dir: {db_dir}")
    db_files, salt_to_dbs = collect_db_files(db_dir)
    p1map = {salt: page1 for (_, _, salt, page1) in db_files}
    salt_bytes = {salt: bytes.fromhex(salt) for salt in salt_to_dbs}
    print(f"[*] {len(db_files)} databases, {len(salt_to_dbs)} unique salts")
    for salt_hex, dbs in sorted(salt_to_dbs.items()):
        print(f"    salt {salt_hex}: {', '.join(dbs)}")

    pids = find_wechat_processes()
    if not pids:
        sys.exit("[-] No WeChat process found. Start WeChat first.")

    # Sort by memory: try higher-PID processes first (usually newer=more active)
    print(f"\n[*] Found {len(pids)} WeChat processes")

    key_map = {}
    remaining = set(salt_to_dbs.keys())
    msg_salt = next(
        (s for s, dbs in salt_to_dbs.items() if any(d == "message/message_0.db" for d in dbs)),
        None,
    )

    for pid in pids:
        if not remaining:
            break
        print(f"\n[*] Trying PID={pid} ...")
        try:
            pm = pymem.Pymem(pid)
        except Exception as e:
            print(f"  [!] Cannot open: {e}")
            continue

        regions = enum_regions(pm)
        total_mb = sum(s for _, s in regions) / 1048576
        print(f"  [*] {len(regions)} writable regions ({total_mb:.0f} MB)")

        if not regions:
            continue

        # Pass A: Salt-anchored
        print(f"  [Pass A] Salt-anchored scan...")
        scan_regions(pm, regions, salt_bytes, p1map, remaining, salt_to_dbs, key_map)

        if not remaining:
            print(f"\n  [+] PID={pid} all keys found in Pass A!")
            break

        # Pass B: Brute force
        probe = msg_salt if msg_salt in remaining else next(iter(remaining))
        print(f"  [Pass B] Aligned brute force (remaining={len(remaining)}, probe={probe[:8]}...)...")
        scan_brute(pm, regions, probe, p1map, key_map, remaining, salt_to_dbs)

        if not remaining:
            print(f"\n  [+] PID={pid} all keys found!")
            break

    # Save results
    result = {}
    output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), OUTPUT_FILE)
    if os.path.exists(output_path):
        try:
            with open(output_path) as f:
                result = json.load(f)
        except Exception:
            result = {}

    for rel, _, salt, _ in db_files:
        if salt in key_map:
            result[rel] = key_map[salt]

    result["__db_dir__"] = db_dir
    result["__mode__"] = "pymem-windows"

    with open(output_path, "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    print(f"\n{'=' * 60}")
    found_count = len(key_map)
    total_salts = len(salt_to_dbs)
    print(f"Result: {found_count}/{total_salts} salts have keys")

    for rel, _, salt, _ in db_files:
        flag = "OK" if salt in key_map else "XX"
        size_mb = os.path.getsize(os.path.join(db_dir, rel)) / 1048576
        print(f"  [{flag}] {rel} ({size_mb:.1f} MB)")

    print(f"\n[*] Keys saved to: {output_path}")

    missing = [rel for rel, _, salt, _ in db_files if salt not in key_map]
    if missing:
        print(f"\n[!] Missing {len(missing)} keys:")
        for m in missing:
            print(f"    XX {m}")
        print(f"\n[!] Try scrolling through chats in WeChat and re-run this script.")
        print(f"[!] The key must be in memory during database decryption operations.")
    else:
        print(f"\n[OK] All keys extracted successfully!")


if __name__ == "__main__":
    main()
