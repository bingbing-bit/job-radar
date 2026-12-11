# 招聘情报小助手 · 1.0

> 自动巡航大厂与央国企官方招聘渠道，按你的专业与关注方向智能匹配岗位，每周一推送到企业微信。零成本、无需服务器。

## 架构

```
信息源 → GitHub Actions 定时采集 → 智能匹配评分 → 企业微信推送
                                      ↓
                             GitHub Pages 网页看板
```

## 完成上线（还差 2 步）

代码已全部就位，还需在 GitHub 网页上完成两项配置：

### ① 配置 Webhook 密钥

`Settings` → `Secrets and variables` → `Actions` → `New repository secret`

- Name：`WECOM_WEBHOOK`
- Value：企业微信群机器人的 Webhook 地址

> ⚠️ Webhook 地址绝不要写进代码或提交，只存 Secrets。

### ② 开启网页看板

`Settings` → `Pages` → Source 选 `Deploy from a branch` → 分支 `main` / 目录 `/ (root)` → Save

看板地址：`https://bingbing-bit.github.io/job-radar/frontend/`

### ③ 手动验证一次

`Actions` → 「招聘情报小助手 · 每周推送」→ `Run workflow` → 去企业微信群确认收到卡片。

之后每周一 09:00（北京时间）自动运行，无需人工干预。

## 自定义配置

- `config.json`：专业、关注方向、推送阈值（`min_score`）、排除公司
- `sources.json`：招聘信息源（按 `{name, url, hints}` 格式添加）
- `keywords.json`：各专业的匹配关键词体系
- `.github/workflows/weekly.yml`：定时规则（cron `0 1 * * 1` = 北京时间周一 09:00）

完整说明见 [上线操作手册.md](./上线操作手册.md)。

## 成本

GitHub Actions + Pages + 企业微信机器人 = **0 元/月**。

---

*岗位信息以官方渠道实时发布为准 · 投递前请核对官网*
