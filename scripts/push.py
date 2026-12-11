#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
推送器：把匹配岗位组装成企业微信 markdown 卡片，通过 Webhook 下发。

- Webhook 从环境变量 WECOM_WEBHOOK 读取（在 GitHub Actions Secrets 中配置）。
- 本地未设置环境变量时进入 dry-run 模式，只打印不发送，方便调试。
- 企业微信 markdown 上限 4096 字节，内容自动截断保护。
"""
import os
import sys
import json
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
from utils import read_json, now_cn


def build_markdown(data):
    jobs = data.get("jobs", [])
    major = data.get("major", "")
    if not jobs:
        return None

    high = [j for j in jobs if j["score"] >= 0.85]
    mid = [j for j in jobs if 0.70 <= j["score"] < 0.85]
    watch = [j for j in jobs if j["score"] < 0.70]

    lines = [f"# 📌 本周新增匹配岗位（{len(jobs)}）", f"> 专业方向：{major}", ""]
    if high:
        lines.append(f"**🎯 高匹配 · {len(high)} 个**")
        for i, j in enumerate(high[:8], 1):
            lines.append(f"{i}. [{j['company']} · {j['title']}]({j['url']})  <font color=\"warning\">{j['score']}</font>")
        lines.append("")
    if mid:
        lines.append(f"**📋 值得关注 · {len(mid)} 个**")
        for j in mid[:8]:
            lines.append(f"· [{j['company']} · {j['title']}]({j['url']})  <font color=\"comment\">{j['score']}</font>")
        lines.append("")
    if watch:
        lines.append(f"**👀 其他匹配 · {len(watch)} 个**")
        for j in watch[:8]:
            lines.append(f"· [{j['company']} · {j['title']}]({j['url']})")
        lines.append("")
    lines.append("> 点击岗位名直达官方投递 · 投递前请核对官网")
    return "\n".join(lines)


def send_wecom(webhook, markdown):
    payload = json.dumps({
        "msgtype": "markdown",
        "markdown": {"content": markdown[:4000]},
    }).encode("utf-8")
    req = urllib.request.Request(
        webhook, data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode("utf-8")


def main():
    data = read_json(os.path.join(BASE, "data", "jobs.json"), {"jobs": []})
    markdown = build_markdown(data)
    if not markdown:
        print("无新增岗位，跳过推送。")
        return

    webhook = os.environ.get("WECOM_WEBHOOK", "").strip()
    if not webhook:
        print("未配置 WECOM_WEBHOOK，dry-run 预览：\n")
        print(markdown)
        return

    try:
        result = send_wecom(webhook, markdown)
        print("企业微信返回：", result)
    except Exception as exc:
        print(f"推送失败：{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
