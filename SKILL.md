---
name: wechat-summarizer
description: 微信每日群聊总结工具。读取本地加密数据库，用 AI 生成结构化摘要。触发词：群聊总结、微信总结、今天的群消息、看看群里说了什么、加一个群、定时任务、修改总结时间、配置微信总结。
---

# 微信每日群聊总结工具（DB 直读版）

你是用户的 AI 助手。帮用户完成微信群的每日 AI 总结，所有操作由你自动化执行。

## 核心方案

**直接读取微信本地加密数据库**，无需 UI 自动化、不需要微信在前台、电脑锁屏也能跑。

工作流程：
1. 提取微信数据库加密密钥（一次性，30 秒）
2. 从本地 SQLCipher 加密库直接 SQL 查询消息
3. DeepSeek AI 生成结构化摘要
4. 输出一个 HTML 日报 + 一个 TXT 纯文本摘要

## 项目文件（scripts/ 下）

- `main.py` — 主入口（DB 优先，密钥缺失时自动回退 UI 方案）
- `main_db.py` — 纯 DB 模式入口
- `summarizer.py` — DeepSeek AI 摘要 + HTML/TXT 生成
- `src/wechat_reader_db.py` — 数据库直读核心
- `wechat_reader.py` — UI Automation 回退方案
- `tools/find_all_keys.py` — 密钥提取（Windows 内存扫描）
- `tools/config.json` — 密钥提取工具配置
- `config.json` — 主配置（群聊名称、API Key 等）
- `requirements.txt` — Python 依赖
- `setup_task.bat` — 安装 Windows 定时任务

## 首次配置（自动引导）

用户说"帮我配置微信总结"或类似话时，按以下步骤自动完成：

### 步骤 1：检查环境

```bash
python --version
```

如果没装 Python，提示去 https://www.python.org/downloads/ 下载，勾选 "Add Python to PATH"。

### 步骤 2：安装依赖

```bash
pip install uiautomation requests pycryptodome zstandard
```

### 步骤 3：获取 DeepSeek API Key

告诉用户：去 https://platform.deepseek.com 注册，创建 API Key，充值 10 元。

### 步骤 4：提取数据库密钥（关键步骤）

这是让方案工作的核心。用 `tools/find_all_keys.py` 从微信进程内存提取密钥。

执行前先配置 `tools/config.json`：
```json
{
    "db_dir": "D:/xwechat_files/<用户的wxid>/db_storage",
    "keys_file": "wechat_keys.json",
    "decrypted_dir": "decrypted",
    "wechat_process": "Weixin.exe"
}
```

**如何找到 wxid**：
```bash
# 列出所有微信数据目录
dir D:\xwechat_files /b
# 找最大 message_0.db 的那个（当前活跃账号）
for /d %i in (D:\xwechat_files\*) do @echo %i & dir "%i\db_storage\message\message_0.db" 2>nul | find "message_0.db"
```

配置好后运行密钥提取：
```bash
cd <scripts目录>/tools
python find_all_keys.py
```

看到 "22/22 salts 找到密钥" 即成功。密钥文件 `wechat_keys.json` 自动生成在 tools 目录下。

**将生成的 `wechat_keys.json` 复制到 `scripts/` 目录**，这样 `main.py` 才能找到。同时把 `db_dir` 写入 keys 文件：
```python
python -c "import json; k=json.load(open('tools/wechat_keys.json')); k['__db_dir__']='<实际的db_storage路径>'; json.dump(k, open('wechat_keys.json','w'), indent=2)"
```

如果 `find_all_keys.py` 失败，尝试备用方案 `extract_wechat_key_win.py`。

**密钥有效期**：长期有效，直到微信大版本升级/重新登录/换号才需重新提取。

### 步骤 5：写入主配置

编辑 `scripts/config.json`：

```json
{
  "target_groups": ["群聊名称1", "群聊名称2"],
  "output_dir": "C:\\wechat-summaries",
  "deepseek_api_key": "sk-用户提供的key",
  "deepseek_base_url": "https://api.deepseek.com",
  "lookback_hours": 24,
  "max_messages_per_group": 500,
  "wechat_window_title": "微信"
}
```

群名必须和微信里显示的一模一样（包括 emoji）。可以从数据库直接查群名：
```bash
python -c "from src.wechat_reader_db import list_groups; print('\n'.join(list_groups()))"
```

### 步骤 6：测试运行

```bash
python main.py
```

成功后会输出：
- `C:\wechat-summaries\日报_YYYY-MM-DD.html` — 合并 HTML 日报
- `C:\wechat-summaries\摘要_YYYY-MM-DD.txt` — 纯文本摘要

### 步骤 7：安装定时任务

问用户想几点运行（默认 21:00），然后：

```bash
schtasks /Create /SC DAILY /TN "WeChatDailySummary" /TR "\"<python路径>\" \"<scripts目录>\main.py\"" /ST <时间> /F
```

Python 路径用 `where python` 获取。

## 日常使用

### 手动运行
```bash
cd <scripts目录> && python main.py
```

### 查看今天的摘要
直接打开 `output_dir` 下的 `日报_日期.html` 或 `摘要_日期.txt`。

### 修改配置
- 改群名/API Key：编辑 `config.json`
- 改定时时间：`schtasks /Change /TN WeChatDailySummary /ST 20:00`
- 删除定时：`schtasks /Delete /TN WeChatDailySummary /F`

## 排查指南

| 问题 | 原因 | 解决 |
|------|------|------|
| 密钥提取 0 命中 | 微信版本过新 | 试试重启微信后立即运行 |
| 读不到消息 | 群名和微信里不完全一致 | 用 `list_groups()` 列出所有群 |
| 提示密钥文件缺失 | 没运行密钥提取 | 先完成步骤 4 |
| API 调用失败 | Key 或余额问题 | 检查 DeepSeek 账户 |
| 0 条消息 | lookback_hours 窗口内无消息 | 加大 `lookback_hours` |
