"""
飞书推送模块 - 用飞书机器人 API 发送每日精选到群聊
"""

import json
import requests
import os
import re
from datetime import datetime

FEISHU_BASE = "https://open.feishu.cn/open-apis"


def get_tenant_token(app_id, app_secret):
    """获取飞书 tenant_access_token"""
    resp = requests.post(
        f"{FEISHU_BASE}/auth/v3/tenant_access_token/internal",
        json={"app_id": app_id, "app_secret": app_secret},
        timeout=10,
    )
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(f"获取 token 失败: {data.get('msg')}")
    return data["tenant_access_token"]


def send_text_message(token, chat_id, text):
    """发送纯文本消息到群"""
    resp = requests.post(
        f"{FEISHU_BASE}/im/v1/messages",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        params={"receive_id_type": "chat_id"},
        json={
            "receive_id": chat_id,
            "msg_type": "text",
            "content": json.dumps({"text": text}),
        },
        timeout=10,
    )
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(f"发送失败: {data.get('msg')}")
    return data


def send_rich_text_message(token, chat_id, content):
    """发送富文本消息到群"""
    resp = requests.post(
        f"{FEISHU_BASE}/im/v1/messages",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        params={"receive_id_type": "chat_id"},
        json={
            "receive_id": chat_id,
            "msg_type": "post",
            "content": json.dumps(content),
        },
        timeout=10,
    )
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(f"发送失败: {data.get('msg')}")
    return data


def build_rich_text_content(all_summaries, gen_time):
    """把精选内容构建成飞书富文本格式"""
    date = datetime.now().strftime("%Y年%m月%d日")
    total_highlights = sum(
        len(d.get("highlights", []))
        for d in all_summaries.values()
        if "error" not in d
    )

    # 富文本内容
    sections = []

    # 标题
    sections.append([
        {"tag": "text", "text": "✨ 微信群聊精选"},
    ])
    sections.append([
        {"tag": "text", "text": f"{date}  {gen_time}  共{total_highlights}条精选"},
    ])
    sections.append([
        {"tag": "text", "text": "━━━━━━━━━━━━━━━━"},
    ])

    for gname, data in all_summaries.items():
        if "error" in data:
            continue

        summary = data.get("summary", "")
        highlights = data.get("highlights", [])
        notices = data.get("notices", [])

        # 群名 + 速览
        sections.append([
            {"tag": "text", "text": f"\n📢 {gname}"},
        ])
        sections.append([
            {"tag": "text", "text": f"📋 {summary}"},
        ])

        # 精选内容
        for i, h in enumerate(highlights, 1):
            title = h.get("title", "")
            who = h.get("who", "")
            category = h.get("category", "")
            quotes = h.get("raw_quotes", [])
            links = h.get("links", [])
            tools = h.get("tools", "")

            # 标题行
            cat_str = f" [{category}]" if category else ""
            sections.append([
                {"tag": "text", "text": f"\n#{i} {title}  @{who}{cat_str}"},
            ])

            # 原文
            for q in quotes:
                # 截断过长的引用（飞书消息有长度限制）
                if len(q) > 500:
                    q = q[:500] + "..."
                sections.append([
                    {"tag": "text", "text": f"  {q}"},
                ])

            # 链接
            for link in links:
                sections.append([
                    {"tag": "a", "text": f"  🔗 {link}", "href": link},
                ])

            # 工具
            if tools:
                tools_str = "、".join(tools) if isinstance(tools, list) else tools
                sections.append([
                    {"tag": "text", "text": f"  🛠 {tools_str}"},
                ])

        # 群通知
        if notices:
            sections.append([
                {"tag": "text", "text": "\n📢 群通知:"},
            ])
            for n in notices:
                fr = f"（{n.get('from', '')}）" if n.get("from") else ""
                sections.append([
                    {"tag": "text", "text": f"  ⚠️ {n.get('content', '')} {fr}"},
                ])

        sections.append([
            {"tag": "text", "text": "───────────────────"},
        ])

    sections.append([
        {"tag": "text", "text": "由微信每日精选工具自动生成"},
    ])

    return {
        "zh_cn": {
            "title": "✨ 微信群聊精选",
            "content": sections,
        }
    }


def push_to_feishu(all_summaries, gen_time, config):
    """主入口：推送精选到飞书群"""
    app_id = config.get("feishu_app_id", "")
    app_secret = config.get("feishu_app_secret", "")
    chat_id = config.get("feishu_chat_id", "")

    if not all([app_id, app_secret, chat_id]):
        print("[!] 飞书配置不完整，跳过推送")
        return

    print(f"[*] 推送到飞书群...")

    try:
        token = get_tenant_token(app_id, app_secret)
        print(f"  -> token 获取成功")

        content = build_rich_text_content(all_summaries, gen_time)

        # 飞书富文本内容不能太大，检查一下
        content_str = json.dumps(content, ensure_ascii=False)
        if len(content_str) > 30000:
            # 太长了，拆分发送
            print(f"  -> 内容较长({len(content_str)}字符)，分批发送")
            _send_in_batches(token, chat_id, all_summaries, gen_time)
        else:
            send_rich_text_message(token, chat_id, content)
            print(f"  -> 推送成功")

    except Exception as e:
        print(f"  [!] 推送失败: {e}")


def _send_in_batches(token, chat_id, all_summaries, gen_time):
    """内容太长时分批发送"""
    date = datetime.now().strftime("%Y年%m月%d日")

    # 先发总览
    summary_parts = []
    for gname, data in all_summaries.items():
        if "error" in data:
            continue
        s = data.get("summary", "")
        hl_count = len(data.get("highlights", []))
        summary_parts.append(f"{gname}: {s}（{hl_count}条精选）")

    overview = "\n".join(summary_parts)
    send_text_message(token, chat_id, f"✨ 微信群聊精选 {date}\n\n{overview}\n\n👇 以下是详细内容")

    # 按群发送
    for gname, data in all_summaries.items():
        if "error" in data:
            continue

        highlights = data.get("highlights", [])
        notices = data.get("notices", [])

        sections = []
        sections.append([{"tag": "text", "text": f"📢 {gname}"}])

        for i, h in enumerate(highlights, 1):
            title = h.get("title", "")
            who = h.get("who", "")
            quotes = h.get("raw_quotes", [])
            links = h.get("links", [])
            tools = h.get("tools", "")

            sections.append([{"tag": "text", "text": f"\n#{i} {title}  @{who}"}])

            for q in quotes:
                if len(q) > 500:
                    q = q[:500] + "..."
                sections.append([{"tag": "text", "text": f"  {q}"}])

            for link in links:
                sections.append([{"tag": "a", "text": f"  🔗 {link}", "href": link}])

            if tools:
                tools_str = "、".join(tools) if isinstance(tools, list) else tools
                sections.append([{"tag": "text", "text": f"  🛠 {tools_str}"}])

        if notices:
            sections.append([{"tag": "text", "text": "\n📢 群通知:"}])
            for n in notices:
                fr = f"（{n.get('from', '')}）" if n.get("from") else ""
                sections.append([{"tag": "text", "text": f"  ⚠️ {n.get('content', '')} {fr}"}])

        content = {"zh_cn": {"title": f"📢 {gname}", "content": sections}}
        send_rich_text_message(token, chat_id, content)

    print(f"  -> 分批推送完成")
