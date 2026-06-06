# ✨ 微信每日群聊精选

> 核心框架：YY | 功能增强：余白

每天自动从微信群里提取有价值的内容，整理成精选日报，推送到飞书。

## 它能做什么

1. 📖 **原文收录** — 不是 AI 编的总结，是群友分享的原话（prompt、链接、步骤直接搬）
2. 🌐 **网页日报** — 生成漂亮的 HTML 页面，部署到公网，手机随时看
3. 📱 **飞书推送** — 每天定时推送到飞书群，点链接看完整内容
4. ⏰ **全自动运行** — Windows 定时任务，每天晚上自动跑

## 快速开始

### 你需要准备

- Windows 电脑 + 微信 PC 版（已登录）
- Python 3.8+
- AI API Key（智谱 / DeepSeek 任选一个）

### 3 步搞定

```bash
# 1. 下载这个仓库，放到 Claude Code 的 skills 目录
git clone https://github.com/jomarpatac33-hash/wechat-summarizer.git
# 移动到 skills 目录
mv wechat-summarizer ~/.claude/skills/

# 2. 打开 Claude Code，说一句话
claude
> 帮我配置微信每日精选

# 3. AI 全自动完成，你只需要：
#    - 选要监控的群
#    - 提供 API Key
#    -（可选）配置飞书推送
```

## 配置完成后

每天自动运行，输出：
| 文件 | 说明 |
|------|------|
| `daily_日期.html` | 网页精选，浏览器打开 |
| `daily_日期.txt` | 纯文本精选 |
| 飞书群消息 | 链接 + 预览 |
| Cloudflare Pages | 公网页面 |

## 项目结构

```
wechat-summarizer/
├── SKILL.md                    # Claude Code 自动配置指南
├── README.md                   # 就是你现在看的这个
├── 发给对方的安装教程.md          # 简明安装说明
└── scripts/
    ├── main.py                 # 主入口
    ├── summarizer.py           # AI 精选提取 + HTML 生成
    ├── feishu_push.py          # 飞书推送
    ├── deploy.py               # Cloudflare Pages 部署
    ├── config.json             # 主配置（API Key、群名等）
    ├── run_daily.bat           # 定时任务执行脚本
    ├── setup_task.bat          # 一键创建定时任务
    ├── src/
    │   └── wechat_reader_db.py # 微信数据库读取核心
    └── tools/
        ├── find_all_keys.py    # 密钥提取
        └── ...
```

## 支持的 AI 接口

| 接口 | 注册地址 | 说明 |
|------|----------|------|
| 智谱 GLM | open.bigmodel.cn | 国内直连，推荐 |
| DeepSeek | platform.deepseek.com | 便宜好用 |
| 其他 | 任何 OpenAI 兼容接口 | 需提供 base_url |

## 常见问题

**Q: 微信重装后密钥失效？**
A: 对 Claude Code 说"帮我重新提取微信密钥"就行。

**Q: 不用飞书可以吗？**
A: 可以，飞书推送是可选的。只用本地 HTML 也完全没问题。

**Q: 不部署到 Cloudflare 可以吗？**
A: 可以，网页部署也是可选的。生成 HTML 在本地看就行。

## 致谢

- **YY** — 核心框架（微信数据库读取、密钥提取、AI 总结）
- **余白** — 功能增强（原文精选模式、飞书推送、Cloudflare 部署、通用化打包）

## License

MIT
