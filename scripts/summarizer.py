"""
群聊精选整理器 - 从聊天记录中提取原文，整理成精选集 + HTML 日报
"""

import json
import os
import sys
import re
import requests
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8")


def load_raw_messages(filepath):
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def build_summary_prompt(group_name, messages):
    """构建精选整理 prompt"""
    today = datetime.now().strftime("%Y年%m月%d日")

    texts = []
    for msg in messages:
        text = msg.get("text", "").strip()
        if text and len(text) > 1:
            texts.append(text)

    if not texts:
        return None, "该群今日无消息"

    conversation = "\n".join(texts[-500:])

    prompt = f"""你是一个信息整理助手。你的任务是：从以下微信群「{group_name}」{today}的聊天记录中，把所有有价值、可复刻的内容**原封不动地提取出来**，整理成一个精选集。

【核心原则】
1. **不要总结，不要改写，不要概括**。你要做的是"精选+归类"，不是"读后感"
2. **原文照搬**：prompt、教程步骤、工具用法、网址链接、代码片段等，全部用原文，一个字不改
3. **宁可多收，不要漏掉**：只要有人分享了方法、工具、经验、prompt、网址，都要收进来

聊天记录：
{conversation}

请严格按以下 JSON 格式输出（只输出 JSON，不要其他内容）：

{{
  "group_name": "{group_name}",
  "date": "{today}",
  "summary": "一句话说今天群里最有价值的几个点（不超过80字）",
  "highlights": [
    {{
      "title": "给这条精选内容起个标题（如：用Claude做高考备考手册网站）",
      "who": "分享人昵称",
      "raw_quotes": [
        "原文第1条（直接复制聊天记录中的原话，包含prompt、步骤、工具名等关键信息）",
        "原文第2条（如果同一个人连着发了几条相关的，都收进来）"
      ],
      "links": ["聊天中出现的网址链接"],
      "tools": ["提到的工具名"],
      "category": "归类：AI工具使用 / 网站制作 / 视频制作 / 内容运营 / 变现方法 / 其他"
    }}
  ],
  "notices": [
    {{
      "content": "通知/决定/任务分配的原文",
      "from": "谁说的"
    }}
  ]
}}

【highlights 提取标准——这是最重要的部分】
什么样的内容要收进 highlights：
- 有人分享了一个 prompt（把 prompt 原文复制到 raw_quotes）
- 有人分享了怎么做某个东西的方法/流程（把步骤原文复制进来）
- 有人发了一个有用的网址/工具（把链接原文复制到 links）
- 有人展示了作品并说了怎么做的（把做法原文复制进来）
- 有人分享了经验/教训/踩坑记录（把关键经验原文复制进来）

什么样的内容不要收：
- 纯闲聊、打招呼、表情包
- "好的""收到""谢谢"这类无信息量回复
- 没有具体内容的感叹（"AI太强了"这种）
- 引用了视频/图片/语音但没有文字说明的内容（如"看看这个视频"但没有描述视频里是什么）——因为聊天记录里看不到视频/图片，收录了也没用
- 只有提问没有回答的（比如"有没有人知道xxx怎么弄"但没人回答）

raw_quotes 字段要求：
- 必须是原文，不能改写、概括、精简
- 如果是 prompt，完整复制
- 如果是步骤，逐条复制
- 如果包含链接、代码、参数，完整复制
- 同一个分享者的连续相关发言，全部收集

【notices 字段】
收集群里的通知、任务分配、重要决定，同样用原文。

所有文字用中文。"""

    return prompt, None


def summarize_with_deepseek(prompt, config):
    """调用 AI API"""
    api_key = config.get("deepseek_api_key", "")
    base_url = config.get("deepseek_base_url", "https://api.deepseek.com")

    payload = {
        "model": config.get("model", "deepseek-chat"),
        "messages": [
            {"role": "system", "content": "你是一个信息整理助手。你只输出 JSON，绝不输出其他内容。你的核心原则是：原文照搬，不要改写、概括、精简。"},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.3,
        "max_tokens": 8000,
        "response_format": {"type": "json_object"},
    }

    try:
        resp = requests.post(
            f"{base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=120,
        )
        data = resp.json()
        return data["choices"][0]["message"]["content"]
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)


def parse_summary_json(raw_text):
    """从 AI 返回中提取 JSON"""
    try:
        return json.loads(raw_text)
    except:
        pass
    m = re.search(r'\{[\s\S]*\}', raw_text)
    if m:
        try:
            return json.loads(m.group())
        except:
            pass
    return {"error": "JSON 解析失败", "raw": raw_text[:500]}


# ==================== CSS 样式 ====================

CSS = """
  *,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
  body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,"Noto Sans SC",sans-serif;background:#f9fafb;color:#1f2937;line-height:1.6;padding:20px}
  .container{max-width:860px;margin:0 auto}
  h1{font-size:1.5rem;margin-bottom:4px}
  .subtitle{color:#6b7280;font-size:.875rem;margin-bottom:24px}
  .summary-box{background:linear-gradient(135deg,#1e3a5f,#2563eb);border-radius:10px;padding:16px;margin-bottom:24px;box-shadow:0 2px 8px rgba(37,99,235,.2)}
  .summary-box h2{font-size:1rem;margin-bottom:8px;color:#93c5fd}
  .summary-box p{color:#fff;font-size:.9rem;line-height:1.7}
  .section-title{font-size:1.1rem;font-weight:700;margin-bottom:14px;display:flex;align-items:center;gap:6px;color:#1e3a5f}
  .group-section{margin-bottom:40px}
  .group-header{font-size:1.3rem;font-weight:700;color:#1e3a5f;margin-bottom:16px;padding-bottom:8px;border-bottom:3px solid #2563eb}
  .tl-speaker{color:#2563eb;font-weight:600}
  .important-list{list-style:none;padding:0}
  .important-list li{background:#fef2f2;border-left:4px solid #ef4444;padding:10px 14px;border-radius:0 6px 6px 0;margin-bottom:8px;font-size:.85rem}
  .empty-tip{background:#f3f4f6;border-radius:8px;padding:20px;text-align:center;color:#9ca3af;font-size:.9rem}
  .highlight-card{background:#fff;border-radius:10px;padding:18px;margin-bottom:16px;box-shadow:0 1px 4px rgba(0,0,0,.08);border-left:4px solid #10b981;transition:box-shadow .2s}
  .highlight-card:hover{box-shadow:0 4px 12px rgba(0,0,0,.12)}
  .hl-header{display:flex;align-items:center;gap:10px;margin-bottom:10px;flex-wrap:wrap}
  .hl-num{background:#10b981;color:#fff;font-size:.75rem;font-weight:700;padding:2px 10px;border-radius:999px}
  .hl-title{font-size:1rem;font-weight:700;color:#065f46;flex:1}
  .hl-who{font-size:.8rem;color:#6b7280;background:#f3f4f6;padding:3px 12px;border-radius:999px}
  .hl-cat{font-size:.7rem;padding:2px 10px;border-radius:999px;margin-bottom:10px;display:inline-block}
  .hl-body{margin-bottom:8px}
  .raw-quote{background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:12px 14px;font-size:.85rem;line-height:1.7;white-space:pre-wrap;word-break:break-all;margin-bottom:8px;color:#334155;font-family:inherit}
  .hl-links{margin-top:8px}
  .hl-link{display:inline-block;background:#eff6ff;color:#2563eb;font-size:.78rem;padding:4px 12px;border-radius:6px;margin:2px 4px 2px 0;text-decoration:none;word-break:break-all}
  .hl-link:hover{background:#dbeafe}
  .hl-tools{margin-top:8px}
  .hl-tool{display:inline-block;background:#f0fdf4;color:#15803d;font-size:.72rem;padding:2px 10px;border-radius:999px;margin:2px}
  .toc{background:#fff;border-radius:10px;padding:16px;margin-bottom:24px;box-shadow:0 1px 3px rgba(0,0,0,.08)}
  .toc h2{font-size:.95rem;margin-bottom:8px;color:#374151}
  .toc a{color:#2563eb;text-decoration:none;font-size:.9rem}
  .toc a:hover{text-decoration:underline}
  @media(max-width:600px){body{padding:12px}.hl-header{gap:6px}}
"""


# ==================== HTML 渲染 ====================

def _render_group_section(g):
    """渲染单个群的 HTML 片段"""
    gname = g.get("group_name", "")
    summary = g.get("summary", "")
    highlights = g.get("highlights", [])
    notices = g.get("notices", [])

    highlights_html = ""
    for i, h in enumerate(highlights, 1):
        quotes_html = ""
        for q in h.get("raw_quotes", []):
            # HTML 转义
            q_safe = q.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            quotes_html += f'<pre class="raw-quote">{q_safe}</pre>\n'
        links_html = ""
        for link in h.get("links", []):
            link_safe = link.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            links_html += f'<a href="{link_safe}" class="hl-link" target="_blank">{link_safe}</a>\n'
        tools_badge = "".join(f'<span class="hl-tool">{t}</span>' for t in h.get("tools", []))
        category = h.get("category", "")
        cat_colors = {
            "AI工具使用": "#7c3aed",
            "网站制作": "#2563eb",
            "视频制作": "#dc2626",
            "内容运营": "#059669",
            "变现方法": "#d97706",
        }
        cat_color = cat_colors.get(category, "#6b7280")

        highlights_html += f"""<div class="highlight-card">
  <div class="hl-header">
    <span class="hl-num">#{i}</span>
    <span class="hl-title">{h.get('title', '')}</span>
    <span class="hl-who">@{h.get('who', '')}</span>
  </div>
  {f'<span class="hl-cat" style="background:{cat_color}20;color:{cat_color};border:1px solid {cat_color}40">{category}</span>' if category else ''}
  <div class="hl-body">
    {quotes_html}
  </div>
  {f'<div class="hl-links">{links_html}</div>' if links_html else ''}
  {f'<div class="hl-tools">{tools_badge}</div>' if tools_badge else ''}
</div>"""

    notices_html = ""
    for n in notices:
        fr = n.get("from", "")
        notices_html += f'<li>{n.get("content", "")} <span class="tl-speaker">—— {fr}</span></li>' if fr else f'<li>{n.get("content", "")}</li>'

    parts = [f"""
  <div class="group-section">
    <div class="group-header">{gname}</div>

    <div class="summary-box">
      <h2>📋 今日速览</h2>
      <p>{summary}</p>
    </div>"""]

    if highlights_html:
        parts.append(f"""
    <div style="margin-bottom:20px">
      <div class="section-title">✨ 今日精选（原文收录）</div>
      {highlights_html}
    </div>""")
    else:
        parts.append('<div class="empty-tip">今日无精选内容</div>')

    if notices_html:
        parts.append(f"""
    <div style="margin-bottom:20px">
      <div class="section-title">📢 群通知</div>
      <ul class="important-list">{notices_html}</ul>
    </div>""")

    parts.append("  </div>")
    return "\n".join(parts)


def generate_combined_html(all_summaries, gen_time):
    """将所有群的精选合并到一个 HTML 文件中"""
    date = datetime.now().strftime("%Y年%m月%d日")

    sections = []
    group_names = []

    for gname, data in all_summaries.items():
        if "error" in data:
            sections.append(f'<div class="group-section"><div class="group-header">{gname}</div><p style="color:#ef4444">⚠️ {data["error"]}</p></div>')
            continue
        group_names.append(gname)
        sections.append(_render_group_section(data))

    groups_label = "、".join(group_names)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>微信群聊精选 · {date}</title>
<style>{CSS}</style>
</head>
<body>
<div class="container">
  <h1>✨ 微信群聊精选</h1>
  <p class="subtitle">{date} · {gen_time} · {groups_label}</p>

  <div class="toc">
    <h2>📑 目录</h2>
    {''.join(f'<div style="padding:4px 0">🔹 <a href="#g{i}">{gname}</a></div>' for i, gname in enumerate(group_names))}
  </div>

  {''.join(f'<div id="g{i}">{s}</div>' for i, s in enumerate(sections))}
</div>
</body>
</html>"""

    return html


# ==================== 纯文本输出 ====================

def generate_text(all_summaries, gen_time):
    """将所有群的精选输出为纯文本"""
    date = datetime.now().strftime("%Y年%m月%d日")

    lines = []
    sep = "=" * 50

    lines.append(sep)
    lines.append(f"  微信群聊精选")
    lines.append(f"  日期：{date}  生成时间：{gen_time}")
    lines.append(sep)

    for gname, data in all_summaries.items():
        lines.append("")
        lines.append(f"【{gname}】")

        if "error" in data:
            lines.append(f"  [错误] {data['error']}")
            continue

        summary = data.get("summary", "")
        highlights = data.get("highlights", [])
        notices = data.get("notices", [])

        lines.append(f"  📋 {summary}")
        lines.append("")

        if highlights:
            lines.append(f"  ✨ 今日精选（原文收录）")
            for i, h in enumerate(highlights, 1):
                lines.append(f"    #{i} {h.get('title', '')}  @{h.get('who', '')}  [{h.get('category', '')}]")
                for q in h.get("raw_quotes", []):
                    lines.append(f"    ┌───────────────────")
                    for line in q.split("\n"):
                        lines.append(f"    │ {line}")
                    lines.append(f"    └───────────────────")
                for link in h.get("links", []):
                    lines.append(f"    🔗 {link}")
                if h.get("tools"):
                    lines.append(f"    🛠 {'、'.join(h['tools'])}")
                lines.append("")

        if notices:
            lines.append(f"  📢 群通知")
            for n in notices:
                fr = f"（{n.get('from', '')}）" if n.get("from") else ""
                lines.append(f"    - {n.get('content', '')} {fr}")
            lines.append("")

        lines.append(f"  ---")

    lines.append("")
    lines.append(f"由微信每日精选工具自动生成")

    return "\n".join(lines)


# ==================== 主流程 ====================

def main(raw_filepath=None):
    config = json.load(open("config.json", "r", encoding="utf-8"))

    if not raw_filepath:
        today = datetime.now().strftime("%Y-%m-%d")
        raw_filepath = os.path.join(config["output_dir"], f"raw_{today}.json")

    if not os.path.exists(raw_filepath):
        print(f"[!] 原始数据文件不存在: {raw_filepath}")
        return

    print(f"[*] 加载原始数据: {raw_filepath}")
    all_data = load_raw_messages(raw_filepath)

    today = datetime.now().strftime("%Y-%m-%d")
    gen_time = datetime.now().strftime("%H:%M")
    all_summaries = {}

    for group_name, messages in all_data.items():
        print(f"\n[*] 正在整理: {group_name} ({len(messages)}条)")

        prompt, error = build_summary_prompt(group_name, messages)

        if error:
            print(f"  [!] {error}")
            all_summaries[group_name] = {"error": error}
            continue

        print(f"  -> 调用 AI 提取精选内容...")
        raw_json = summarize_with_deepseek(prompt, config)
        data = parse_summary_json(raw_json)

        if "error" in data:
            print(f"  [!] {data['error']}")
        else:
            hl_count = len(data.get("highlights", []))
            print(f"  -> 提取到 {hl_count} 条精选内容")

        all_summaries[group_name] = data

    # 输出 HTML
    combined_html = generate_combined_html(all_summaries, f"{today} {gen_time}")
    html_path = os.path.join(config["output_dir"], f"daily_{today}.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(combined_html)
    print(f"\n[OK] HTML 精选: {html_path}")

    # 输出 TXT
    txt_content = generate_text(all_summaries, f"{today} {gen_time}")
    txt_path = os.path.join(config["output_dir"], f"daily_{today}.txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(txt_content)
    print(f"[OK] 文本精选: {txt_path}")

    # 部署到 Cloudflare Pages + 推送飞书链接
    try:
        from deploy import deploy_to_cloudflare, send_feishu_link
        report_url = deploy_to_cloudflare(html_path, today)
        if report_url:
            send_feishu_link(config, report_url, all_summaries, f"{today} {gen_time}")
    except Exception as e:
        print(f"[!] 部署/推送出错: {e}")
        # 回退：直接推文本到飞书
        try:
            from feishu_push import push_to_feishu
            push_to_feishu(all_summaries, f"{today} {gen_time}", config)
        except Exception as e2:
            print(f"[!] 飞书推送也失败: {e2}")

    return html_path


if __name__ == "__main__":
    main()
