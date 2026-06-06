"""
微信每日总结 - 主入口（DB 直读优先）

每天 21:00 自动运行：
  1. 从本地加密数据库直接读取群聊消息（无需 UI 自动化）
  2. 用 DeepSeek AI 生成结构化摘要
  3. 保存 HTML + JSON 到本地

如果数据库密钥不可用，自动回退到旧的 UI Automation 方式。
"""

import sys
import os
import json
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parent
os.chdir(str(PROJECT_ROOT))


def run_db_mode():
    """DB 直读模式（推荐）"""
    from src.wechat_reader_db import get_recent

    print(f"\n{'=' * 60}")
    print(f"  WeChat Daily Summary (DB Mode)")
    print(f"  Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'=' * 60}\n")

    config = json.load(open("config.json", "r", encoding="utf-8"))
    target_groups = config.get("target_groups", [])
    output_dir = config.get("output_dir", str(PROJECT_ROOT.parent / "wechat-summaries"))
    lookback_hours = config.get("lookback_hours", 24)
    os.makedirs(output_dir, exist_ok=True)

    keys_file = PROJECT_ROOT / "wechat_keys.json"

    print("[Step 1/2] Reading messages from local WeChat database...\n")

    today = datetime.now().strftime("%Y-%m-%d")
    all_data = {}
    total = 0

    for group_name in target_groups:
        print(f"[*] {group_name}")
        try:
            messages = get_recent(group_name, since_hours=lookback_hours, key_file=keys_file)
        except RuntimeError as e:
            print(f"  [!] {e}")
            messages = []

        print(f"  -> {len(messages)} messages")
        total += len(messages)

        all_data[group_name] = [
            {
                "text": f"[{m.sender_name}] {m.content}",
                "time": datetime.fromtimestamp(m.ts_ms / 1000).isoformat(),
            }
            for m in messages
        ]

    raw_path = os.path.join(output_dir, f"raw_{today}.json")
    with open(raw_path, "w", encoding="utf-8") as f:
        json.dump(all_data, f, ensure_ascii=False, indent=2)
    print(f"\n[*] Raw data: {raw_path} ({total} messages)")

    # Step 2: AI Summary
    print(f"\n[Step 2/2] Generating AI summary...\n")
    from summarizer import main as summarize
    summarize(raw_path)

    print(f"\n{'=' * 60}")
    print(f"  Task Complete - {datetime.now().strftime('%H:%M:%S')}")
    print(f"{'=' * 60}")


def run_ui_mode():
    """UI Automation 回退模式"""
    print(f"\n{'=' * 60}")
    print(f"  微信群聊每日总结 (UI Automation Fallback)")
    print(f"  Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'=' * 60}\n")

    from wechat_reader import main as read_messages
    raw_path = read_messages()
    if not raw_path:
        print("[!] 消息读取失败")
        sys.exit(1)

    print(f"\n[Step 2/2] Generating AI summary...\n")
    from summarizer import main as summarize
    summarize(raw_path)

    print(f"\n{'=' * 60}")
    print(f"  Task Complete - {datetime.now().strftime('%H:%M:%S')}")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    keys_file = PROJECT_ROOT / "wechat_keys.json"
    if keys_file.exists():
        try:
            run_db_mode()
        except KeyboardInterrupt:
            raise
        except Exception as e:
            print(f"\n[!] DB mode failed: {e}")
            print("[*] Falling back to UI Automation mode...")
            run_ui_mode()
    else:
        print("[!] wechat_keys.json not found. Using UI Automation mode.")
        print("[*] Run 'python tools/extract_wechat_key_win.py' to get DB keys first.")
        run_ui_mode()
