"""
Windows 版微信消息读取器 — 直接读取本地加密数据库

等效于 Mac 版 src/wechat_reader.py，适配 Windows 路径和密钥格式。

数据源：
  message/message_0.db  群聊/单聊消息（每会话一张 Msg_<md5(username)> 表）
  contact/contact.db    联系人昵称 + 群名映射

使用方法：
  python -m src.wechat_reader_db                     # 读取 config.json 中的群聊
  python -m src.wechat_reader_db "<群名>" [小时数]    # 读取指定群
"""

from __future__ import annotations

import glob
import hashlib
import hmac
import json
import os
import sqlite3
import struct
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from Crypto.Cipher import AES

PAGE = 4096
SALT = 16
IV = 16
HMAC_SZ = 64
RESERVE = IV + HMAC_SZ  # 80
HDR = b"SQLite format 3\x00"

# --- Path resolution ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent
KEYS_FILE_DEFAULT = PROJECT_ROOT / "wechat_keys.json"
CONFIG_FILE = PROJECT_ROOT / "config.json"


@dataclass
class ReaderMsg:
    sender_name: str
    content: str
    ts_ms: int


# ===== Key & DB discovery =====

def _find_db_dir():
    """自动定位微信数据库目录（优先从 key 文件读取，其次搜索磁盘）"""
    # 先尝试从 wechat_keys.json 读取
    for key_file in [KEYS_FILE_DEFAULT, Path("wechat_keys.json")]:
        if key_file.exists():
            try:
                with open(key_file) as f:
                    data = json.load(f)
                db_dir = data.get("__db_dir__")
                if db_dir and os.path.isdir(db_dir):
                    return db_dir
            except Exception:
                pass

    # 回退：搜索常见路径
    candidates = []
    for pattern in [
        os.path.expandvars("%USERPROFILE%/xwechat_files/*/db_storage"),
        "D:/xwechat_files/*/db_storage",
        os.path.expandvars("%USERPROFILE%/Documents/WeChat Files/*/Msg"),
    ]:
        for c in glob.glob(pattern):
            msg = os.path.join(c, "message", "message_0.db")
            if os.path.exists(msg):
                candidates.append((os.path.getsize(msg), c))
    if candidates:
        candidates.sort(reverse=True)
        return candidates[0][1]

    raise RuntimeError("找不到微信数据库目录。请先运行 tools/extract_wechat_key_win.py")


def _load_keys(key_file: Optional[Path] = None) -> dict:
    """加载 wechat_keys.json"""
    kf = key_file or KEYS_FILE_DEFAULT
    if not kf.exists():
        # 也尝试当前目录和 tools 目录
        for alt in [Path("wechat_keys.json"), Path("tools/wechat_keys.json")]:
            if alt.exists():
                kf = alt
                break
        else:
            raise RuntimeError(
                f"找不到 {kf}。请先运行 tools/extract_wechat_key_win.py 提取密钥"
            )
    with open(kf) as f:
        return json.load(f)


# ===== SQLCipher 解密 =====

def _decrypt(path: str, key_hex: str) -> bytes:
    """SQLCipher4 加密库 → 明文 SQLite 字节流（校验首页 HMAC）"""
    key = bytes.fromhex(key_hex)
    with open(path, "rb") as f:
        blob = f.read()
    if len(blob) < PAGE or len(blob) % PAGE:
        raise RuntimeError(f"数据库文件大小异常: {path}")
    salt = blob[:SALT]
    mac_salt = bytes(b ^ 0x3A for b in salt)
    mac_key = hashlib.pbkdf2_hmac("sha512", key, mac_salt, 2, dklen=32)

    p0 = blob[:PAGE]
    h = hmac.new(mac_key, p0[SALT:PAGE - RESERVE + IV], hashlib.sha512)
    h.update(struct.pack("<I", 1))
    if h.digest() != p0[PAGE - HMAC_SZ:PAGE]:
        raise RuntimeError(
            f"{os.path.basename(path)} 首页 HMAC 校验失败——key 已失效"
            f"（微信重装/重登会换 key）。请重新运行 tools/extract_wechat_key_win.py"
        )

    n = len(blob) // PAGE
    out = bytearray(HDR)
    for i in range(n):
        page = blob[i * PAGE:(i + 1) * PAGE]
        start = SALT if i == 0 else 0
        iv = page[PAGE - RESERVE:PAGE - RESERVE + IV]
        out += AES.new(key, AES.MODE_CBC, iv).decrypt(page[start:PAGE - RESERVE])
        out += b"\x00" * RESERVE
    return bytes(out)


def _open_db(data: bytes) -> tuple[sqlite3.Connection, str]:
    """解密后的明文写入临时文件并打开"""
    tf = tempfile.NamedTemporaryFile(prefix="wxdec_", suffix=".db", delete=False)
    tf.write(data)
    tf.close()
    con = sqlite3.connect(tf.name)
    con.text_factory = lambda b: b.decode("utf-8", "replace")
    return con, tf.name


def _close_db(con: sqlite3.Connection, path: str) -> None:
    con.close()
    try:
        os.unlink(path)
    except OSError:
        pass


# ===== WCDB 压缩解压 =====

def _zstd(data: bytes):
    for mod, fn in (("zstandard", "decompress"), ("zstd", "decompress")):
        try:
            m = __import__(mod)
            if mod == "zstandard":
                return m.ZstdDecompressor().decompress(data)
            return m.decompress(data)
        except Exception:
            continue
    return None


def _to_text(content, ctflag) -> str:
    """message_content → str，处理 WCDB 压缩列"""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, (bytes, bytearray)):
        data = bytes(content)
        if ctflag:  # WCDB 压缩列
            dec = _zstd(data)
            if dec is None:
                return ""
            data = dec
        try:
            return data.decode("utf-8")
        except Exception:
            return ""
    return ""


def _clean(s: str) -> str:
    if not s:
        return ""
    s = "".join(ch for ch in s if ch == "\n" or ch >= " ").strip()
    if not s:
        return ""
    printable = sum(1 for ch in s if ch.isprintable() or ch == "\n")
    if printable / len(s) < 0.6:
        return ""
    return s


# ===== 消息查询 =====

def _find_chatroom(con_c: sqlite3.Connection, name: str) -> str:
    """在 contact.db 中按显示名查找群的 @chatroom username"""
    for sql, args in (
        ("SELECT username FROM contact WHERE username LIKE '%@chatroom' "
         "AND (nick_name=? OR remark=?)", (name, name)),
        ("SELECT username FROM contact WHERE username LIKE '%@chatroom' "
         "AND nick_name LIKE ?", (f"%{name.strip()}%",)),
    ):
        row = con_c.execute(sql, args).fetchone()
        if row:
            return row[0]
    raise RuntimeError(f"contact.db 中找不到群「{name}」")


def _msg_table(username: str) -> str:
    return "Msg_" + hashlib.md5(username.encode()).hexdigest()


def get_recent(
    group_display_name: str,
    since_hours: int = 24,
    key_file: Optional[Path] = None,
) -> list[ReaderMsg]:
    """读取某微信群最近 N 小时内的文本消息"""
    import time
    until_ms = int(time.time() * 1000)
    since_ms = until_ms - since_hours * 3600 * 1000
    return get_recent_range(group_display_name, since_ms, until_ms, key_file)


def get_recent_range(
    group_display_name: str,
    since_ms: int,
    until_ms: int,
    key_file: Optional[Path] = None,
) -> list[ReaderMsg]:
    """读取某微信群在 [since_ms, until_ms] 窗口内的文本消息"""
    keys = _load_keys(key_file)
    db_dir = _find_db_dir()

    # 打开 contact.db
    ckey = keys.get("contact/contact.db")
    if not ckey:
        raise RuntimeError("wechat_keys.json 中缺少 contact/contact.db 的 key")

    cc_path = os.path.join(db_dir, "contact", "contact.db")
    if not os.path.exists(cc_path):
        # 兼容旧路径结构
        cc_path = os.path.join(db_dir, "contact.db") if "db_storage" not in db_dir else cc_path

    con_c, tmp_c = _open_db(_decrypt(cc_path, ckey))
    chatroom = _find_chatroom(con_c, group_display_name)
    name_map = {
        u: (remark or nick or u)
        for u, nick, remark in con_c.execute(
            "SELECT username, nick_name, remark FROM contact")
    }
    _close_db(con_c, tmp_c)

    # 打开 message_0.db
    mkey = keys.get("message/message_0.db")
    if not mkey:
        raise RuntimeError("wechat_keys.json 中缺少 message/message_0.db 的 key")

    msg_path = os.path.join(db_dir, "message", "message_0.db")
    if not os.path.exists(msg_path):
        msg_path = os.path.join(db_dir, "message_0.db") if "db_storage" not in db_dir else msg_path

    con_m, tmp_m = _open_db(_decrypt(msg_path, mkey))
    table = _msg_table(chatroom)

    if not con_m.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone():
        _close_db(con_m, tmp_m)
        raise RuntimeError(f"消息库中没有群表 {table}（{chatroom}）——该群可能无本地消息")

    id2wxid = {
        rid: uname
        for rid, uname in con_m.execute("SELECT rowid, user_name FROM Name2Id")
    }

    since_s, until_s = since_ms // 1000, until_ms // 1000
    rows = con_m.execute(
        f'SELECT create_time, real_sender_id, message_content, WCDB_CT_message_content '
        f'FROM "{table}" '
        f"WHERE (local_type & 4294967295)=1 AND create_time BETWEEN ? AND ? "
        f"ORDER BY create_time ASC",
        (since_s, until_s),
    ).fetchall()
    _close_db(con_m, tmp_m)

    out: list[ReaderMsg] = []
    for ct, sid, content, ctflag in rows:
        text = _to_text(content, ctflag)
        if not text:
            continue
        wxid = id2wxid.get(sid, "")
        # 群消息正文形如 "<wxid>:\n正文"，剥掉发送者前缀
        if wxid and text.startswith(wxid + ":"):
            text = text[len(wxid) + 1:].lstrip("\r\n")
        else:
            head, sep, tail = text.partition("\n")
            if sep and head.endswith(":") and ("@" in head or "_" in head or head[:-1].isalnum()):
                text = tail
        text = _clean(text)
        if not text:
            continue
        out.append(ReaderMsg(
            sender_name=name_map.get(wxid, wxid or "?"),
            content=text,
            ts_ms=ct * 1000,
        ))
    return out


def list_groups(key_file: Optional[Path] = None) -> list[str]:
    """列出本地数据库中所有群聊的显示名"""
    keys = _load_keys(key_file)
    db_dir = _find_db_dir()
    ckey = keys.get("contact/contact.db")
    if not ckey:
        raise RuntimeError("wechat_keys.json 中缺少 contact/contact.db 的 key")

    cc_path = os.path.join(db_dir, "contact", "contact.db")
    con_c, tmp_c = _open_db(_decrypt(cc_path, ckey))
    rows = con_c.execute(
        "SELECT nick_name FROM contact WHERE username LIKE '%@chatroom' "
        "ORDER BY nick_name"
    ).fetchall()
    _close_db(con_c, tmp_c)
    return [r[0] for r in rows if r[0]]


def get_recent_private(since_ms: int, until_ms: int, max_chats: int = 30,
                       key_file: Optional[Path] = None) -> list[ReaderMsg]:
    """读取所有私聊文本消息（最多 max_chats 个活跃会话）"""
    keys = _load_keys(key_file)
    db_dir = _find_db_dir()

    # Load contacts
    ckey = keys.get("contact/contact.db")
    if not ckey:
        raise RuntimeError("wechat_keys.json 中缺少 contact/contact.db 的 key")
    cc_path = os.path.join(db_dir, "contact", "contact.db")
    con_c, tmp_c = _open_db(_decrypt(cc_path, ckey))
    name_map = {
        u: (remark or nick or u)
        for u, nick, remark in con_c.execute(
            "SELECT username, nick_name, remark FROM contact")
        if u
    }
    chatrooms = {
        u for (u,) in con_c.execute(
            "SELECT username FROM contact WHERE username LIKE '%@chatroom'")
        if u
    }
    _close_db(con_c, tmp_c)

    # Open message DB
    mkey = keys.get("message/message_0.db")
    if not mkey:
        raise RuntimeError("wechat_keys.json 中缺少 message/message_0.db 的 key")
    msg_path = os.path.join(db_dir, "message", "message_0.db")
    con_m, tmp_m = _open_db(_decrypt(msg_path, mkey))

    id2wxid = {
        rid: uname
        for rid, uname in con_m.execute("SELECT rowid, user_name FROM Name2Id")
    }
    all_tables = {
        name for (name,) in con_m.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'Msg_%'"
        )
    }

    since_s, until_s = since_ms // 1000, until_ms // 1000
    out: list[ReaderMsg] = []
    chat_counts: dict[str, int] = {}

    usernames = [
        uname for _, uname in sorted(id2wxid.items())
        if uname and uname not in chatrooms and not uname.endswith("@chatroom")
    ]
    usernames = [u for u in usernames if not u.startswith("gh_")]

    for peer in usernames:
        table = _msg_table(peer)
        if table not in all_tables:
            continue
        try:
            rows = con_m.execute(
                f'SELECT create_time, real_sender_id, message_content, WCDB_CT_message_content '
                f'FROM "{table}" '
                f"WHERE (local_type & 4294967295)=1 AND create_time BETWEEN ? AND ? "
                f"ORDER BY create_time ASC",
                (since_s, until_s),
            ).fetchall()
        except sqlite3.Error:
            continue
        if not rows:
            continue

        chat_name = name_map.get(peer, peer)
        chat_counts[chat_name] = len(rows)
        for ct, sid, content, ctflag in rows:
            text = _to_text(content, ctflag)
            if not text:
                continue
            wxid = id2wxid.get(sid, "")
            if wxid and text.startswith(wxid + ":"):
                text = text[len(wxid) + 1:].lstrip("\r\n")
            text = _clean(text)
            if not text:
                continue
            sender = name_map.get(wxid, wxid or "?")
            out.append(ReaderMsg(
                sender_name=f"{chat_name} / {sender}",
                content=text,
                ts_ms=ct * 1000,
            ))

    _close_db(con_m, tmp_m)

    # 只保留最活跃的 max_chats 个会话
    active = set(
        name for name, _ in sorted(chat_counts.items(), key=lambda kv: kv[1], reverse=True)[:max_chats]
    )
    out = [m for m in out if m.sender_name.split(" / ", 1)[0] in active]
    out.sort(key=lambda m: m.ts_ms)
    return out


# ===== CLI =====

def main():
    """命令行入口"""
    import time

    # 加载配置获取群名列表
    groups = []
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                config = json.load(f)
            groups = config.get("target_groups", [])
        except Exception:
            pass

    if len(sys.argv) > 1:
        group_name = sys.argv[1]
        hours = int(sys.argv[2]) if len(sys.argv) > 2 else 24
    elif groups:
        group_name = groups[0]
        hours = 24
    else:
        print("用法: python -m src.wechat_reader_db <群名> [小时数]")
        print("或在 config.json 中配置 target_groups")
        sys.exit(1)

    until = int(time.time() * 1000)
    since = until - hours * 3600 * 1000

    try:
        msgs = get_recent_range(group_name, since, until)
    except RuntimeError as e:
        print(f"[!] {e}")
        print("\n[*] 尝试列出可用群聊...")
        try:
            gs = list_groups()
            print(f"  本地数据库中的群聊 ({len(gs)} 个):")
            for g in gs:
                print(f"    - {g}")
        except Exception as e2:
            print(f"  [!] {e2}")
        sys.exit(1)

    print(f"群「{group_name}」最近 {hours}h：{len(msgs)} 条文本消息")
    for m in msgs:
        ts = datetime.fromtimestamp(m.ts_ms / 1000).strftime("%m-%d %H:%M")
        print(f"  [{ts}] {m.sender_name}: {m.content[:80]}")


if __name__ == "__main__":
    main()
