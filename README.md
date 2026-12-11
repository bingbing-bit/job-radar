# 求职小助手 1.0

> 按你的专业、学历、关注方向自动巡航官方招聘渠道，**只挑还来得及报名的岗位**，按设定频度推送到企业微信 / 飞书 / 钉钉 / 邮件。零成本、无需服务器。

**换画像不用改代码**——所有个性化设置都在 `config.json` 里。

## 三步上手

| 步骤 | 操作 |
|---|---|
| ① 配置画像 | 打开 [`frontend/builder.html`](./frontend/builder.html) 勾选，复制生成的 JSON 替换 `config.json`；也可以直接手改 config.json |
| ② 配密钥 | 仓库 `Settings → Secrets and variables → Actions`，按所选通道添加密钥（见下表） |
| ③ 验证 | `Actions → 求职小助手 1.0 · 定时巡航推送 → Run workflow` |

之后按你设定的频度自动运行，无需干预。

## 报名时限：过期的不推

招聘最怕"看到时已经截止了"。小助手在推送前会先判断报名通道是否还开着：

| 情况 | 处理 |
|---|---|
| 公告写明截止日（`报名截止：2026年3月31日`、`3月31日截止`、`报名截至 2026/04/05`） | 早于今天 → **丢弃** |
| 公告写明报名区间（`2026年3月1日至3月20日`、`11月1日-11月15日`） | 取右端点作截止日，过期 → **丢弃** |
| 标题看不出，但正文写了（多数央企/事业单位公告都这样） | 打开详情页，**只读「报名时间」附近的日期**，过期 → **丢弃** |
| 标题是往年招聘（`2024年度…`、`2025届…`） | **丢弃** |
| 公告没写日期 | 看列表页发布日期，超过 `max_age_days`（默认 120 天）→ **丢弃** |
| 实在判断不出 | 保留，不误杀 |

详情页核验有三条自我约束：每轮最多 15 条（`detail_max`）、只挑近 60 天发布的公告、同一 URL 7 天内不重复请求；核验结果按 URL 存进 `data/deadlines.json`，下轮采集到同一批公告直接回填。

推送里会给每条岗位标上 `截止 3-31`；剩余 3 天以内标 `⏰ 剩 2 天` 并用警示色。看板端会再按浏览器当前日期算一遍，页面放着不刷新也不会把过期岗位当成可投。

关闭方式：`config.json → match.filter_expired: false`；只想关详情页核验：`match.check_detail: false`。

## 画像配置（config.json）

```json
{
  "profile": { "major": "cs", "degree": "master", "graduation_year": "2027", "cities": [] },
  "focus":   { "directions": ["bigtech", "soe"], "companies": ["腾讯", "国家电网"] },
  "push":    { "channel": "wecom", "freq": "weekly", "weekday": 1, "day_of_month": 1, "hour": 9 },
  "match":   { "min_score": 0.6, "filter_expired": true, "max_age_days": 120,
               "respect_robots": true, "exclude_companies": [] }
}
```

| 字段 | 可选值 | 说明 |
|---|---|---|
| `profile.major` | `cs` `ee` `finance` `engineering` `liberal` `medical` | 专业方向，决定关键词体系 |
| `profile.degree` | `bachelor` `master` `phd` `any` | 学历，与岗位标注的门槛对比评分 |
| `focus.directions` | `bigtech` `soe` `foreign` `startup` `institution` `guokao` `shengkao` `rencai` | 关注方向，决定采集哪些信息源 |
| `focus.companies` | 单位名称数组 | 重点关注单位，命中额外加分；留空不启用 |
| `push.channel` | `wecom` `feishu` `dingtalk` `email` | 推送通道 |
| `push.freq` | `daily` `weekly` `monthly` | 推送频度 |
| `push.weekday` / `day_of_month` / `hour` | 数字 | 周几 / 几号 / 几点（北京时间） |
| `match.min_score` | 0.5 ~ 0.85 | 匹配阈值，越低越多但噪音大 |
| `match.filter_expired` | `true` / `false` | 是否过滤已过报名时间的岗位（默认 true） |
| `match.max_age_days` | 30 ~ 365 | 公告没写截止日时的最大时效，`0` 表示不限制 |
| `match.check_detail` | `true` / `false` | 标题看不出截止日时，是否去详情页确认（默认 true） |
| `match.detail_max` | 数字 | 每轮最多核验多少条详情页，默认 15，控制请求量 |

**频度怎么生效**：定时任务每天触发一次，由脚本读取 `push.freq` 判断今天该不该跑。所以改频度只改配置，不用动 workflow。

## 推送通道需要的密钥

| 通道 | Secrets | 获取方式 |
|---|---|---|
| 企业微信 | `WECOM_WEBHOOK` | 群 → 右上角「…」→ 消息推送 → 添加机器人 |
| 飞书 | `FEISHU_WEBHOOK` | 群设置 → 群机器人 → 自定义机器人 |
| 钉钉 | `DINGTALK_WEBHOOK`（可选 `DINGTALK_SECRET`） | 群设置 → 智能群助手 → 自定义机器人 |
| 邮件 | `SMTP_HOST` `SMTP_PORT` `SMTP_USER` `SMTP_PASS` `MAIL_TO` | 邮箱服务商的 SMTP 服务 |

## 评分模型

```
选定关注单位：0.40·方向 + 0.25·技能 + 0.20·学历 + 0.10·单位 + 0.05·时效
未选关注单位：0.45·方向 + 0.30·技能 + 0.20·学历 + 0.05·时效
```

- **学历**：岗位标注门槛高于你的学历时降权（差一级 0.4，差两级 0.15），避免给本科生推博士岗
- **关注单位**：命中 1.0，未命中 0.5（轻微降权，不作惩罚性过滤）
- **公告保底**：国考/省考/央国企等公告类，即使不含专业词也保底 0.62，避免漏掉报名入口
- **名额**：每轮最多推送 50 条，按分数降序

## 文件结构

```
config.json            画像配置（你要改的只有这个）
keywords.json          各专业关键词库
sources.json           官方信息源清单
scripts/fetch.py       采集（robots 实检 + 脱敏 + 提取标题/列表页日期）
scripts/deadline.py    报名时限判定（截止日、报名区间、往年公告）
scripts/detail.py      详情页核验报名时间（只取日期，不存正文）
scripts/match.py       评分、去重与过期过滤
scripts/push.py        四个推送通道的格式化与发送
scripts/run.py         编排：频度判断 → 采集 → 核验 → 匹配 → 推送
frontend/index.html    岗位看板（GitHub Pages）
frontend/builder.html  画像配置生成器
.github/workflows/weekly.yml  定时任务
data/jobs.json         匹配结果（看板读取）
data/deadlines.json    详情页核验缓存（按 URL 记截止日，避免重复请求）
```

## 合规

- 采集前实检 `robots.txt`，被禁止则整源跳过，不做任何绕过
- User-Agent 如实标识（`JobHelper/1.0`），不伪装浏览器
- 手机号 / 邮箱 / 身份证号统一脱敏为占位符，零个人信息入库
- 只取标题与链接；详情页核验**只提取报名日期**，正文读完即丢弃，不落盘不转发
- 单线程低频，无并发

详见 [上线操作手册.md](./上线操作手册.md) 第六节。

## 成本

GitHub Actions + Pages + 各 IM 机器人 = **0 元/月**。

---

*岗位信息以官方渠道实时发布为准 · 投递前请核对官网*
