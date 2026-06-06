"""
部署精选 HTML 到 Cloudflare Pages + 发送飞书链接
"""

import json
import os
import shutil
import subprocess
from datetime import datetime

SITE_DIR = r"C:\Users\23385\wechat-daily-site"
WRANGLER = r"C:\Users\23385\cf-pages-tools\node_modules\.bin\wrangler.cmd"
PROJECT_NAME = "wechat-daily"


def deploy_to_cloudflare(html_path, date_str):
    """部署 HTML 到 Cloudflare Pages"""
    # 把 HTML 复制到站点目录
    filename = os.path.basename(html_path)
    dest = os.path.join(SITE_DIR, filename)
    shutil.copy2(html_path, dest)

    # 更新 index.html 中的报告列表
    update_index()

    # 部署
    print(f"[*] 部署到 Cloudflare Pages...")
    result = subprocess.run(
        [WRANGLER, "pages", "deploy", SITE_DIR,
         "--project-name", PROJECT_NAME,
         "--branch", "main",
         "--commit-dirty=true"],
        shell=True, capture_output=True, timeout=120
    )

    stdout = result.stdout.decode("utf-8", errors="replace") if result.stdout else ""
    stderr = result.stderr.decode("utf-8", errors="replace") if result.stderr else ""

    if result.returncode != 0:
        print(f"  [!] 部署失败: {stderr[:300]}")
        return None

    # 从输出中提取 URL
    url = None
    for line in stdout.split("\n"):
        if "https://" in line and "pages.dev" in line:
            # 提取 URL
            import re
            match = re.search(r'(https://[^\s]+\.pages\.dev)', line)
            if match:
                url = match.group(1)
                break

    if not url:
        url = f"https://{PROJECT_NAME}.pages.dev"

    report_url = f"{url}/{filename}"
    print(f"  -> 部署成功: {report_url}")
    return report_url


def update_index():
    """更新首页的报告列表"""
    # 收集所有精选 HTML 文件
    reports = []
    for f in sorted(os.listdir(SITE_DIR), reverse=True):
        if f.startswith("精选_") and f.endswith(".html"):
            date_part = f.replace("精选_", "").replace(".html", "")
            reports.append({"file": f, "date": date_part})

    # 读取 index.html
    index_path = os.path.join(SITE_DIR, "index.html")
    with open(index_path, "r", encoding="utf-8") as f:
        content = f.read()

    # 替换报告列表
    import re
    reports_json = json.dumps(reports, ensure_ascii=False)
    content = re.sub(
        r'const reports = REPORTS_LIST;',
        f'const reports = {reports_json};',
        content
    )

    with open(index_path, "w", encoding="utf-8") as f:
        f.write(content)


def send_feishu_link(config, report_url, all_summaries, gen_time):
    """发送精选链接 + 简短预览到飞书"""
    from feishu_push import get_tenant_token, send_rich_text_message

    app_id = config.get("feishu_app_id", "")
    app_secret = config.get("feishu_app_secret", "")
    chat_id = config.get("feishu_chat_id", "")

    date = datetime.now().strftime("%Y年%m月%d日")

    # 统计
    total = sum(
        len(d.get("highlights", []))
        for d in all_summaries.values()
        if "error" not in d
    )

    # 构建简短预览（只取前3条精选的标题）
    preview_lines = []
    for gname, data in all_summaries.items():
        if "error" in data:
            continue
        for h in data.get("highlights", [])[:3]:
            title = h.get("title", "")
            who = h.get("who", "")
            preview_lines.append(f"• {title} @{who}")
        if len(data.get("highlights", [])) > 3:
            preview_lines.append(f"  ...还有{len(data['highlights'])-3}条")

    preview = "\n".join(preview_lines)

    sections = [
        [{"tag": "text", "text": f"✨ 微信群聊精选 {date}"}],
        [{"tag": "text", "text": f"共 {total} 条精选内容"}],
        [{"tag": "text", "text": ""}],
        [{"tag": "a", "text": "🔗 点击查看完整精选（网页版）", "href": report_url}],
        [{"tag": "text", "text": ""}],
        [{"tag": "text", "text": "预览："}],
        [{"tag": "text", "text": preview}],
    ]

    content = {"zh_cn": {"title": f"✨ 微信群聊精选 {date}", "content": sections}}

    token = get_tenant_token(app_id, app_secret)
    send_rich_text_message(token, chat_id, content)
    print(f"  -> 飞书推送成功（含网页链接）")
