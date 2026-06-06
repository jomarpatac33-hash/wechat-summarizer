"""
微信每日总结 - 数据库直读版（新主入口）

替代旧版 UI Automation 方案，直接从本地加密数据库读取消息。

每天 21:00 自动运行：
  1. 从本地 DB 读取目标群的聊天记录
  2. 用 DeepSeek AI 生成结构化摘要
  3. 保存 HTML + JSON 到本地

优势：
  - 不需要微信窗口在前台
  - 不需要电脑不锁屏
  - 读取速度快（直接 SQL 查询）
  - 消息完整（不受屏幕可见范围限制）
"""

import sys
import os
import json
import time
from datetime import datetime
from pathlib import Path

# Fix Windows terminal encoding
sys.stdout.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parent
os.chdir(str(PROJECT_ROOT))

print(f"\n{'=' * 60}")
print(f"  WeChat Daily Summary (DB Mode)")
print(f"  Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
print(f"{'=' * 60}\n")

# Load config
config_path = PROJECT_ROOT / "config.json"
if not config_path.exists():
    print("[!] config.json not found")
    sys.exit(1)

with open(config_path, "r", encoding="utf-8") as f:
    config = json.load(f)

target_groups = config.get("target_groups", [])
if not target_groups:
    print("[!] No target_groups in config.json")
    sys.exit(1)

output_dir = config.get("output_dir", str(PROJECT_ROOT.parent / "wechat-summaries"))
lookback_hours = config.get("lookback_hours", 24)
os.makedirs(output_dir, exist_ok=True)

# Step 1: Read messages from local DB
print("[Step 1/2] Reading messages from local WeChat database...\n")

try:
    from src.wechat_reader_db import get_recent, list_groups
except ImportError as e:
    print(f"[!] Import failed: {e}")
    print("[!] Make sure you're in the project root and dependencies are installed")
    sys.exit(1)

# Check if keys exist
keys_file = PROJECT_ROOT / "wechat_keys.json"
if not keys_file.exists():
    print("[!] wechat_keys.json not found!")
    print("[*] You need to extract the database encryption key first:")
    print(f"    cd {PROJECT_ROOT / 'tools'}")
    print("    python extract_wechat_key_win.py")
    print("\n[*] Falling back to old UI Automation reader...")
    from wechat_reader import main as read_messages
    raw_path = read_messages()
    if not raw_path:
        print("[!] UI Automation reader also failed")
        sys.exit(1)
    # Continue with summarizer
    print(f"\n[Step 2/2] Generating AI summary...\n")
    from summarizer import main as summarize
    summarize(raw_path)
    print(f"\n{'=' * 60}")
    print(f"  Task Complete - {datetime.now().strftime('%H:%M:%S')}")
    print(f"{'=' * 60}")
    sys.exit(0)

# Use DB reader
today = datetime.now().strftime("%Y-%m-%d")
all_data = {}

for group_name in target_groups:
    print(f"[*] Reading group: {group_name}")
    try:
        messages = get_recent(group_name, since_hours=lookback_hours, key_file=keys_file)
    except RuntimeError as e:
        print(f"  [!] Error: {e}")
        # Try to list available groups for debugging
        try:
            available = list_groups(key_file=keys_file)
            print(f"  [*] Available groups in DB ({len(available)}):")
            for g in available[:20]:
                marker = " <<<" if group_name in g or any(
                    kw in g for kw in group_name.split() if len(kw) >= 2
                ) else ""
                print(f"      - {g}{marker}")
        except Exception:
            pass
        messages = []

    print(f"  -> Read {len(messages)} messages")
    # Convert ReaderMsg to dict format (compatible with summarizer)
    all_data[group_name] = [
        {
            "text": f"[{m.sender_name}] {m.content}",
            "time": datetime.fromtimestamp(m.ts_ms / 1000).isoformat(),
        }
        for m in messages
    ]

# Save raw data
raw_path = os.path.join(output_dir, f"raw_{today}.json")
with open(raw_path, "w", encoding="utf-8") as f:
    json.dump(all_data, f, ensure_ascii=False, indent=2)
print(f"\n[*] Raw data saved: {raw_path}")
total = sum(len(v) for v in all_data.values())
print(f"[*] Total: {total} messages from {len(all_data)} groups")

# Step 2: AI Summary
print(f"\n[Step 2/2] Generating AI summary...\n")
from summarizer import main as summarize
summarize(raw_path)

print(f"\n{'=' * 60}")
print(f"  Task Complete - {datetime.now().strftime('%H:%M:%S')}")
print(f"{'=' * 60}")
