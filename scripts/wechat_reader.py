"""
微信消息读取器 - 借鉴 wxauto 的 LoadMoreMessage 逻辑，循环加载直到顶部
"""

import uiautomation as auto
import sys
import time
import json
import os
import re
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8")

SKIP_KEYWORDS = [
    "通讯录", "发现", "朋友圈", "视频号", "小程序",
    "看一看", "搜一搜", "文件传输助手", "订阅号", "服务通知",
    "搜索", "设置", "聊天信息", "群公告",
    "收藏", "更多功能",
    "视频通话", "音频通话", "直播",
    "MMUIRenderSubWindow", "WeChat", "wechat",
]


def find_wechat_window():
    w = auto.WindowControl(searchDepth=1, Name="微信")
    if not w.Exists(maxSearchSeconds=3):
        w = auto.WindowControl(searchDepth=1, RegexName="微信")
    return w if w.Exists(maxSearchSeconds=3) else None


def activate_wechat(wechat_window):
    wechat_window.SetActive()
    wechat_window.SetTopmost()
    time.sleep(0.3)
    wechat_window.SetTopmost(False)


def navigate_to_chat(wechat_window, group_name):
    """在会话列表中查找并点击群聊"""
    session_list = None
    for depth in range(5, 20):
        sl = wechat_window.ListControl(searchDepth=depth, Name="会话")
        if sl.Exists(maxSearchSeconds=0.5):
            session_list = sl
            break

    if not session_list:
        best, best_n = None, 0
        for depth in range(3, 15):
            try:
                sl = wechat_window.ListControl(searchDepth=depth)
                if sl.Exists(maxSearchSeconds=0.3):
                    n = len(sl.GetChildren())
                    if n > best_n:
                        best_n, best = n, sl
            except:
                pass
        session_list = best

    if not session_list:
        return False

    for item in session_list.GetChildren():
        try:
            if group_name in (item.Name or ""):
                item.Click()
                time.sleep(0.3)
                return True
        except:
            continue

    # 往下翻找
    for _ in range(5):
        try:
            session_list.WheelDown(wheelTimes=8, waitTime=0.03)
        except:
            pass
        time.sleep(0.2)
        for item in session_list.GetChildren():
            try:
                if group_name in (item.Name or ""):
                    item.Click()
                    time.sleep(0.3)
                    return True
            except:
                continue

    return False


def _find_message_list(wechat_window):
    """定位消息列表 ListControl"""
    for depth in range(5, 20):
        ml = wechat_window.ListControl(searchDepth=depth, Name="消息")
        if ml.Exists(maxSearchSeconds=0.3):
            return ml
    return None


def _collect_texts(control):
    """递归收集叶子文本"""
    results = []
    try:
        children = control.GetChildren()
    except:
        children = []
    if not children:
        try:
            name = control.Name
            if name and isinstance(name, str) and len(name.strip()) > 1:
                results.append(name.strip())
        except:
            pass
        return results
    for child in children:
        results.extend(_collect_texts(child))
    return results


def _is_valid_message(text):
    if len(text) <= 1 or len(text) > 2000:
        return False
    if "查看更多" in text or "加载更多" in text:
        return False
    if "折叠置顶聊天" in text:
        return False
    if any(kw in text for kw in SKIP_KEYWORDS):
        return False
    if re.match(r'^[\d\s\-:/\.年月日时分秒]+$', text):
        return False
    return True


def _load_more_messages(msg_list, wechat_window):
    """
    借鉴 wxauto 的 LoadMoreMessage 逻辑：
    循环检测并点击"查看更多消息"按钮，直到没有新消息加载。
    """
    loaded = 0
    for attempt in range(20):
        # 向上滚
        try:
            msg_list.WheelUp(wheelTimes=10, waitTime=0.05)
        except:
            msg_list = _find_message_list(wechat_window)
            if msg_list:
                try:
                    msg_list.WheelUp(wheelTimes=10, waitTime=0.05)
                except:
                    pass
        time.sleep(0.15)

        # 检查是否有"查看更多消息"
        try:
            children = msg_list.GetChildren()
        except:
            continue

        found_more = False
        for item in children:
            try:
                name = item.Name or ""
                if "查看更多" in name or "加载更多" in name:
                    item.Click()
                    found_more = True
                    loaded += 1
                    time.sleep(0.3)
                    break
            except:
                continue

        if not found_more:
            # 再滚几轮确认
            if attempt > 3:
                break
        else:
            # 重新定位消息列表（控件可能变了）
            time.sleep(0.2)
            new_list = _find_message_list(wechat_window)
            if new_list:
                msg_list = new_list

    return loaded


def _convert_voice_to_text(wechat_window):
    """尝试将语音消息转为文字"""
    converted = 0
    msg_list = _find_message_list(wechat_window)
    if not msg_list:
        return 0

    try:
        children = msg_list.GetChildren()
    except:
        return 0

    voice_pattern = re.compile(r"^\d+['′]?\d*\s*[″\"]$")

    for item in children:
        try:
            name = (item.Name or "").strip()
        except:
            continue

        if not voice_pattern.match(name) and len(name) > 5:
            continue

        try:
            item.RightClick()
        except:
            continue
        time.sleep(0.3)

        found = False
        for depth in range(3, 15):
            try:
                menu = auto.MenuItemControl(searchDepth=depth, Name="转文字")
                if menu.Exists(maxSearchSeconds=0.5):
                    menu.Click()
                    converted += 1
                    time.sleep(1.0)
                    found = True
                    break
            except:
                continue

        if not found:
            try:
                auto.Click(item.BoundingRectangle.left - 10, item.BoundingRectangle.top - 10)
            except:
                pass

    return converted


def _read_merged_popups_now(wechat_window, msg_list):
    """在当前可见消息中找合并聊天记录，点击打开弹窗读取"""
    fresh = _find_message_list(wechat_window)
    if fresh:
        msg_list = fresh

    merged_items = []
    try:
        children = msg_list.GetChildren()
    except:
        return []
    for item in children:
        try:
            if "聊天记录" in (item.Name or ""):
                merged_items.append(item)
        except:
            pass

    if not merged_items:
        return []

    print(f"    弹窗读取: {len(merged_items)} 条合并记录...")
    all_popup_texts = []

    for item in merged_items[:3]:  # 最多3条
        try:
            item.Click()
        except:
            continue
        time.sleep(1.0)

        popup = auto.WindowControl(searchDepth=1, Name="群聊的聊天记录")
        if not popup.Exists(maxSearchSeconds=2):
            auto.SendKeys("{Esc}")
            time.sleep(0.2)
            continue

        for d in range(3, 10):
            plist = popup.ListControl(searchDepth=d)
            if plist.Exists(maxSearchSeconds=0.5):
                try:
                    for it in plist.GetChildren():
                        name = it.Name or ""
                        if name.strip():
                            all_popup_texts.append(f"[转发·弹窗] {name.strip()}")
                except:
                    pass
                break

        auto.SendKeys("{Esc}")
        time.sleep(0.2)

    if all_popup_texts:
        print(f"    弹窗内 {len(all_popup_texts)} 条消息")

    return all_popup_texts


def read_chat_messages(wechat_window, max_messages=500):
    """
    读取当前聊天消息。
    1. 先处理可见的合并聊天记录弹窗
    2. 循环点击"查看更多消息"加载完整历史（wxauto 风格）
    3. 逐批向下滚读
    """
    all_msgs = {}

    time.sleep(0.3)

    msg_list = _find_message_list(wechat_window)
    if not msg_list:
        print(f"    [!] 未找到消息列表")
        return []

    # 1. 先处理可见的合并聊天记录（趁它们还在屏幕上）
    popup_msgs = _read_merged_popups_now(wechat_window, msg_list)
    for pm in popup_msgs:
        if pm not in all_msgs:
            all_msgs[pm] = len(all_msgs)

    # 2. 循环加载更多消息（wxauto 风格）
    print(f"    加载历史消息...")
    loaded = _load_more_messages(msg_list, wechat_window)
    if loaded:
        print(f"    点击了 {loaded} 次'查看更多'")

    # 重新定位消息列表
    time.sleep(0.3)
    msg_list = _find_message_list(wechat_window)
    if not msg_list:
        msg_list = _find_message_list(wechat_window)

    # 2.5 语音转文字（在历史加载后，可见范围内扫语音消息）
    voice_count = _convert_voice_to_text(wechat_window)
    if voice_count > 0:
        print(f"    语音转文字: {voice_count} 条")

    # 3. 逐批向下滚读
    print(f"    逐批读取...")
    max_rounds = 150
    stale_rounds = 0

    for r in range(max_rounds):
        # 每20轮重新定位控件
        if r > 0 and r % 20 == 0:
            new_list = _find_message_list(wechat_window)
            if new_list:
                msg_list = new_list

        try:
            children = msg_list.GetChildren()
        except:
            msg_list = _find_message_list(wechat_window)
            if not msg_list:
                break
            try:
                children = msg_list.GetChildren()
            except:
                children = []

        new_in_round = 0
        for item in children:
            try:
                text = item.Name
            except:
                continue
            if not text or not isinstance(text, str):
                continue
            text = text.strip()
            if not text:
                continue

            if not _is_valid_message(text):
                continue

            if text not in all_msgs:
                all_msgs[text] = len(all_msgs)
                new_in_round += 1

        # 向下滚
        try:
            msg_list.WheelDown(wheelTimes=2, waitTime=0.05)
        except:
            msg_list = _find_message_list(wechat_window)
            if msg_list:
                try:
                    msg_list.WheelDown(wheelTimes=2, waitTime=0.05)
                except:
                    pass
        time.sleep(0.08)

        if new_in_round == 0:
            stale_rounds += 1
        else:
            stale_rounds = 0

        if (r + 1) % 30 == 0:
            print(f"      轮次{r+1}: 可见{len(children)}条 新增{new_in_round} 累计{len(all_msgs)}")

        if stale_rounds > 20:
            break

    # 排序
    sorted_msgs = sorted(all_msgs.items(), key=lambda x: x[1])
    messages = [{"text": t, "time": datetime.now().isoformat()} for t, _ in sorted_msgs]

    # 拆分合并聊天记录
    messages = _expand_merged_chats(messages)

    if len(messages) > max_messages:
        messages = messages[:max_messages]

    return messages


def _expand_merged_chats(messages):
    """拆分合并聊天记录为独立消息"""
    import re
    expanded = []
    merge_re = re.compile(r'^聊天记录(.+?)的聊天记录')

    for msg in messages:
        text = msg["text"]
        m = merge_re.match(text)
        if not m:
            expanded.append(msg)
            continue

        participants = m.group(1)
        content = text[m.end():]
        before = len(expanded)

        current_sender = None
        current_parts = []

        for line in content.split("\n"):
            line = line.strip()
            if not line:
                continue
            sm = re.match(r'^(.+?)[：:](.*)', line)
            if sm:
                if current_sender:
                    body = " ".join(current_parts).strip()
                    if body:
                        expanded.append({
                            "text": f"[转发·{participants}] {current_sender}: {body}",
                            "time": msg["time"]
                        })
                current_sender = sm.group(1).strip()
                current_parts = [sm.group(2).strip()] if sm.group(2).strip() else []
            else:
                if current_sender:
                    current_parts.append(line)

        if current_sender:
            body = " ".join(current_parts).strip()
            if body:
                expanded.append({
                    "text": f"[转发·{participants}] {current_sender}: {body}",
                    "time": msg["time"]
                })

        if len(expanded) == before:
            expanded.append(msg)

    return expanded


def _load_state(config):
    state_path = os.path.join(config["output_dir"], "state.json")
    if os.path.exists(state_path):
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            pass
    return {}


def _save_state(config, all_data):
    state = {}
    for group_name, messages in all_data.items():
        if messages:
            state[group_name] = {
                "last_texts": [m["text"] for m in messages[-20:]],
                "last_date": datetime.now().strftime("%Y-%m-%d"),
            }
    state_path = os.path.join(config["output_dir"], "state.json")
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def _deduplicate_cross_day(messages, group_name, state):
    if group_name not in state:
        return messages
    prev = state[group_name].get("last_texts", [])
    if not prev or len(prev) < 5:
        return messages
    window = len(prev)
    new_texts = [m["text"] for m in messages]
    for i in range(len(new_texts) - window + 1):
        if new_texts[i:i + window] == prev:
            fresh = messages[i + window:]
            if fresh:
                print(f"    跨天去重: 跳过 {i + window} 条")
            return fresh
    return messages


def read_group(wechat_window, group_name, max_messages=500, state=None):
    print(f"  -> 进入群聊: {group_name}")
    if not navigate_to_chat(wechat_window, group_name):
        print(f"  [!] 无法找到群聊: {group_name}")
        return []
    time.sleep(0.5)
    messages = read_chat_messages(wechat_window, max_messages)
    if state:
        messages = _deduplicate_cross_day(messages, group_name, state)
    print(f"  -> 读取到 {len(messages)} 条消息")
    return messages


def main():
    config = json.load(open("config.json", "r", encoding="utf-8"))
    print("=" * 50)
    print(f"微信消息读取器 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 50)

    print("[*] 查找微信窗口...")
    wechat = find_wechat_window()
    if not wechat:
        print("[!] 未找到微信窗口")
        return
    print("[✓] 找到微信窗口")
    activate_wechat(wechat)

    all_data = {}
    os.makedirs(config["output_dir"], exist_ok=True)
    state = _load_state(config)

    for group_name in config["target_groups"]:
        print(f"\n[*] 读取群聊: {group_name}")
        messages = read_group(wechat, group_name, config["max_messages_per_group"], state)
        all_data[group_name] = messages

    _save_state(config, all_data)

    today = datetime.now().strftime("%Y-%m-%d")
    output_path = os.path.join(config["output_dir"], f"raw_{today}.json")
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(all_data, f, ensure_ascii=False, indent=2)

    print(f"\n[✓] 原始数据已保存到: {output_path}")
    total = sum(len(v) for v in all_data.values())
    print(f"[✓] 总共读取 {total} 条消息，来自 {len(all_data)} 个群")
    return output_path


if __name__ == "__main__":
    main()
