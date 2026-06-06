---
name: wechat-summarizer
description: 微信每日群聊精选工具。读取本地加密数据库，AI 提取有价值内容（原文），生成网页日报，部署到 Cloudflare Pages，推送飞书。触发词：配置微信精选、群聊精选、微信总结、每日精选。
---

# 微信每日群聊精选工具

> 核心框架：YY（微信数据库读取、密钥提取、AI总结）
> 
> 功能增强：余白（原文精选模式、飞书推送、Cloudflare Pages 部署、通用化打包、自动化配置流程）

你是用户的 AI 助手。帮用户完成微信群的每日精选，所有操作由你自动化执行。

## 首次配置（全自动引导）

用户说"帮我配置微信精选"或类似话时，**严格按以下步骤依次执行**，每步完成再进入下一步。

### 步骤 0：前置检查

```bash
python --version
```
Python 3.8+ 继续，没装提示去 python.org 下载。确认微信PC版已登录且正在运行。

### 步骤 1：安装依赖

```bash
pip install uiautomation requests pycryptodome zstandard
```

### 步骤 2：自动检测微信数据目录

扫描以下路径，找 `wxid_` 开头文件夹，选 `message_0.db` 最大的：
```bash
dir "%USERPROFILE%\xwechat_files" /b 2>/dev/null
dir "%USERPROFILE%\Documents\xwechat_files" /b 2>/dev/null
dir "D:\xwechat_files" /b 2>/dev/null
```

将 `db_dir` 写入 `scripts/tools/config.json`：
```json
{
    "db_dir": "<路径>\db_storage",
    "keys_file": "all_keys.json",
    "decrypted_dir": "decrypted",
    "wechat_process": "Weixin.exe"
}
```

### 步骤 3：提取数据库密钥（关键步骤）

```bash
cd <scripts目录>/tools
python find_all_keys.py
```

成功后 **必须** 处理密钥文件：
1. 复制 `tools/all_keys.json` 到 `scripts/wechat_keys.json`
2. 转换格式（对象→纯hex字符串，反斜杠→正斜杠，加 `__db_dir__`）：
```python
python -c "
import json
with open('wechat_keys.json') as f: keys = json.load(f)
db_dir = keys.pop('__db_dir__', None)
flat = {}
for k, v in keys.items():
    flat[k.replace(chr(92), '/')] = v['enc_key'] if isinstance(v, dict) else v
if db_dir: flat['__db_dir__'] = db_dir
with open('wechat_keys.json', 'w') as f: json.dump(flat, f, indent=2)
print('Done')
"
```

失败则尝试 `extract_wechat_key_win.py`。

### 步骤 4：列出群聊，让用户选择

```bash
cd <scripts目录>
python -c "import sys; sys.path.insert(0,'.'); from src.wechat_reader_db import list_groups; [print(g) for g in list_groups()]"
```
群名必须和显示的一模一样（包括 emoji）。

### 步骤 5：询问 AI API

支持：智谱(GLM)、DeepSeek、其他 OpenAI 兼容接口。

| 接口 | base_url | model |
|------|----------|-------|
| 智谱 | https://open.bigmodel.cn/api/paas/v4 | glm-4-plus |
| DeepSeek | https://api.deepseek.com | deepseek-chat |

### 步骤 6：写入主配置 `scripts/config.json`

```json
{
  "target_groups": ["群名1", "群名2"],
  "output_dir": "C:\wechat-summaries",
  "deepseek_api_key": "API Key",
  "deepseek_base_url": "base_url",
  "model": "model名",
  "lookback_hours": 24,
  "max_messages_per_group": 500,
  "wechat_window_title": "微信",
  "feishu_app_id": "",
  "feishu_app_secret": "",
  "feishu_chat_id": ""
}
```

创建输出目录：`mkdir "C:\wechat-summaries"`

### 步骤 7：测试运行

```bash
cd <scripts目录>
python main.py
```

### 步骤 8：飞书推送配置（可选）

**已有机器人：** 需要 app_id、app_secret、chat_id（在 open.feishu.cn 获取）

**没有机器人，引导创建：**
1. open.feishu.cn → 创建企业自建应用
2. 添加「机器人」能力
3. 权限管理开通 `im:message:send_as_bot`
4. 发布应用版本
5. 在目标群添加该机器人
6. 获取 chat_id

### 步骤 9：Cloudflare Pages 部署（可选）

检测 wrangler，没有则帮装。需要 Cloudflare 账号登录。

### 步骤 10：安装定时任务

```bash
call "<scripts目录>\setup_task.bat" 21:00
```

### 步骤 11：完成

## 日常操作

| 操作 | 方法 |
|------|------|
| 手动跑一次 | 双击 run_daily.bat |
| 改时间 | schtasks /Change /TN WeChatDailySummary /ST 20:00 |
| 关定时 | schtasks /Delete /TN WeChatDailySummary /F |
| 改群 | 编辑 config.json |
| 密钥失效 | 说"帮我重新提取微信密钥" |

## 排查指南

| 问题 | 解决 |
|------|------|
| 密钥提取 0 命中 | 重启微信后立即运行 |
| 读不到消息 | 用 list_groups() 确认群名 |
| API 失败 | 检查余额 |
| 飞书推送失败 | 检查权限和 chat_id |
