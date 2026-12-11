#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
推送器（通用版）：支持企业微信 / 飞书 / 钉钉 / 邮件四个通道。

配置决定走哪个通道（config.push.channel）：
  wecom    → 环境变量 WECOM_WEBHOOK
  feishu   → 环境变量 FEISHU_WEBHOOK
  dingtalk → 环境变量 DINGTALK_WEBHOOK（可选 DINGTALK_SECRET 加签）
  email    → 环境变量 SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASS / MAIL_TO

本地未配置对应环境变量时自动进入 dry-run，只打印不发送。
"""
import os
import sys
import json
import time
import hmac
import base64
import hashlib
import smtplib
import urllib.parse
import urllib.request
from email.mime.text import MIMEText
from email.header import Header

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
from utils import (
    read_json, load_config, freq_text, now_cn,
    MAJOR_CN, DEGREE_CN, DIR_CN,
)

PERIOD = {"daily": "今日", "weekly": "本周", "monthly": "本月"}

BRAND = "求职小助手 1.0"


def _split(jobs):
    high = [j for j in jobs if j["score"] >= 0.85]
    mid = [j for j in jobs if 0.70 <= j["score"] < 0.85]
    watch = [j for j in jobs if j["score"] < 0.70]
    return high, mid, watch


def _filter_note(data):
    """把"已过滤多少条过期岗位"透出来，让用户知道时限规则在工作"""
    n = data.get("expired_filtered") or 0
    return f"已自动跳过 {n} 条报名已截止的岗位" if n else ""


def _header_line(cfg, data):
    jobs = data.get("jobs", [])
    profile = cfg["profile"]
    push = cfg["push"]
    parts = [
        MAJOR_CN.get(profile.get("major"), profile.get("major", "")),
        DEGREE_CN.get(profile.get("degree"), ""),
    ]
    tag = " / ".join(p for p in parts if p)
    sub = [tag, freq_text(push)]
    note = _filter_note(data)
    if note:
        sub.append(note)
    return (f"# 📌 {BRAND} · {PERIOD.get(push.get('freq'), '最新')}"
            f"新增匹配岗位（{len(jobs)}）\n"
            f"> {' · '.join(p for p in sub if p)}\n")


def _title_tag(job):
    """综合公告加标记，避免用户误以为是精准岗位"""
    if job.get("score_detail", {}).get("备注") == "综合公告":
        return "【综合公告】"
    return ""


def _ddl(job):
    """报名截止提示；临近截止的用警示色，避免用户看到时已经错过"""
    tag = job.get("deadline_tag") or ""
    if not tag:
        return ""
    color = "warning" if tag.startswith("⏰") else "comment"
    return f'  <font color="{color}">{tag}</font>'


def _ddl_html(job):
    tag = job.get("deadline_tag") or ""
    if not tag:
        return ""
    color = "#c2410c" if tag.startswith("⏰") else "#888"
    return f'<span style="color:{color};font-size:12px;margin-left:8px">{tag}</span>'



# --------------------------- 企业微信 / 钉钉 ---------------------------
def build_markdown(cfg, data):
    jobs = data.get("jobs", [])
    if not jobs:
        return None
    high, mid, watch = _split(jobs)
    lines = [_header_line(cfg, data)]

    if high:
        lines.append(f"**🎯 高匹配 · {len(high)} 个**")
        for i, j in enumerate(high[:8], 1):
            lines.append(
                f"{i}. [{_title_tag(j)}{j['company']} · {j['title']}]({j['url']})  "
                f"<font color=\"warning\">{j['score']}</font>{_ddl(j)}")
        lines.append("")
    if mid:
        lines.append(f"**📋 值得关注 · {len(mid)} 个**")
        for j in mid[:8]:
            lines.append(
                f"· [{_title_tag(j)}{j['company']} · {j['title']}]({j['url']})  "
                f"<font color=\"comment\">{j['score']}</font>{_ddl(j)}")
        lines.append("")
    if watch:
        lines.append(f"**👀 其他匹配 · {len(watch)} 个**")
        for j in watch[:8]:
            lines.append(f"· [{_title_tag(j)}{j['company']} · {j['title']}]"
                         f"({j['url']}){_ddl(j)}")
        lines.append("")
    lines.append("> 点击岗位名直达官方投递 · 报名已截止的岗位不会推送 · 投递前请核对官网")
    return "\n".join(lines)


def send_wecom(webhook, markdown):
    payload = json.dumps({
        "msgtype": "markdown",
        "markdown": {"content": markdown[:4000]},
    }).encode("utf-8")
    return _post(webhook, payload)


def send_dingtalk(webhook, markdown, secret=""):
    url = webhook
    if secret:
        ts = str(round(time.time() * 1000))
        string_to_sign = "{}\n{}".format(ts, secret)
        code = hmac.new(secret.encode("utf-8"),
                        string_to_sign.encode("utf-8"),
                        digestmod=hashlib.sha256).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(code))
        url = f"{webhook}&timestamp={ts}&sign={sign}"
    payload = json.dumps({
        "msgtype": "markdown",
        "markdown": {"title": BRAND, "text": markdown[:18000]},
    }).encode("utf-8")
    return _post(url, payload)


# ------------------------------- 飞书 -------------------------------
def build_feishu_post(cfg, data):
    """飞书 post 富文本：content 是二维数组，每个子数组是一行"""
    jobs = data.get("jobs", [])
    if not jobs:
        return None
    high, mid, watch = _split(jobs)
    rows = []

    profile = cfg["profile"]
    tag = " / ".join(p for p in [
        MAJOR_CN.get(profile.get("major"), ""),
        DEGREE_CN.get(profile.get("degree"), ""),
    ] if p)
    meta = f"{tag} · {freq_text(cfg['push'])}"
    note = _filter_note(data)
    if note:
        meta += f" · {note}"
    rows.append([{"tag": "text", "text": meta}])

    def add_group(label, arr, limit):
        if not arr:
            return
        rows.append([{"tag": "text", "text": f"\n{label} · {len(arr)} 个",
                      "style": "bold"}])
        for j in arr[:limit]:
            rows.append([
                {"tag": "text", "text": f"· {_title_tag(j)}{j['company']} · "},
                {"tag": "a", "text": j["title"], "href": j["url"]},
                {"tag": "text",
                 "text": f"  {j['score']}" + (f"  {j['deadline_tag']}"
                                              if j.get("deadline_tag") else "")},
            ])

    add_group("🎯 高匹配", high, 8)
    add_group("📋 值得关注", mid, 8)
    add_group("👀 其他匹配", watch, 8)
    rows.append([{"tag": "text",
                  "text": "\n点击岗位名直达官方投递 · 报名已截止的岗位不会推送"}])

    return {
        "msg_type": "post",
        "content": {"post": {"zh_cn": {
            "title": f"{BRAND} · {PERIOD.get(cfg['push'].get('freq'), '最新')}"
                     f"新增匹配岗位（{len(jobs)}）",
            "content": rows,
        }}},
    }


def send_feishu(webhook, body):
    return _post(webhook, json.dumps(body, ensure_ascii=False).encode("utf-8"))


# ------------------------------- 邮件 -------------------------------
def build_email_html(cfg, data):
    jobs = data.get("jobs", [])
    if not jobs:
        return None, None
    high, mid, watch = _split(jobs)
    profile = cfg["profile"]
    tag = " / ".join(p for p in [
        MAJOR_CN.get(profile.get("major"), ""),
        DEGREE_CN.get(profile.get("degree"), ""),
    ] if p)

    subject = (f"[求职小助手] {PERIOD.get(cfg['push'].get('freq'), '最新')}"
               f"新增 {len(jobs)} 个匹配岗位")

    def block(title, arr):
        if not arr:
            return ""
        rows = "".join(
            f'<tr><td style="padding:8px 6px;border-bottom:1px solid #eee">'
            f'<a href="{j["url"]}" style="color:#1a56db;text-decoration:none">'
            f'{_title_tag(j)}{j["company"]} · {j["title"]}</a>{_ddl_html(j)}'
            f'<div style="color:#888;font-size:12px">{j.get("reason","")}</div></td>'
            f'<td style="padding:8px 6px;border-bottom:1px solid #eee;color:#c2410c;'
            f'font-weight:600;text-align:right">{j["score"]}</td></tr>'
            for j in arr[:20])
        return (f'<h3 style="font-size:15px;margin:18px 0 6px">{title}'
                f'（{len(arr)}）</h3><table style="width:100%;border-collapse:collapse">'
                f'{rows}</table>')

    meta = f"{tag} · {freq_text(cfg['push'])}"
    note = _filter_note(data)
    if note:
        meta += f" · {note}"

    html = f"""<div style="font-family:-apple-system,'PingFang SC',sans-serif;max-width:680px">
<h2 style="font-size:18px;margin:0 0 4px">📌 {BRAND} · {PERIOD.get(cfg['push'].get('freq'), '最新')}新增匹配岗位</h2>
<p style="color:#666;font-size:13px;margin:0 0 8px">{meta}</p>
{block("🎯 高匹配", high)}
{block("📋 值得关注", mid)}
{block("👀 其他匹配", watch)}
<p style="color:#999;font-size:12px;margin-top:20px">点击岗位名直达官方投递 · 报名已截止的岗位不会推送 · 投递前请核对官网</p>
</div>"""
    return subject, html


def send_email(subject, html):
    host = os.environ.get("SMTP_HOST", "").strip()
    port = int(os.environ.get("SMTP_PORT", "465"))
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASS", "").strip()
    to = [x.strip() for x in os.environ.get("MAIL_TO", "").split(",") if x.strip()]
    if not (host and user and password and to):
        return None

    msg = MIMEText(html, "html", "utf-8")
    msg["Subject"] = Header(subject, "utf-8")
    msg["From"] = user
    msg["To"] = ", ".join(to)

    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=20)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
        server.starttls()
    try:
        server.login(user, password)
        server.sendmail(user, to, msg.as_string())
    finally:
        server.quit()
    return "email sent to " + ", ".join(to)


# ------------------------------- 公共 -------------------------------
def _post(url, payload):
    req = urllib.request.Request(
        url, data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8")


ENV_KEY = {
    "wecom": "WECOM_WEBHOOK",
    "feishu": "FEISHU_WEBHOOK",
    "dingtalk": "DINGTALK_WEBHOOK",
    "email": "SMTP_HOST",
}


def main():
    cfg = load_config(os.path.join(BASE, "config.json"))
    channel = (cfg["push"].get("channel") or "wecom").lower()
    data = read_json(os.path.join(BASE, "data", "jobs.json"), {"jobs": []})

    if not data.get("jobs"):
        print("无新增岗位，跳过推送。")
        return

    env_name = ENV_KEY.get(channel, "WECOM_WEBHOOK")
    configured = bool(os.environ.get(env_name, "").strip())

    if not configured:
        print(f"未配置 {env_name}，dry-run 预览（通道：{channel}）：\n")
        if channel == "email":
            subject, html = build_email_html(cfg, data)
            print(subject)
        elif channel == "feishu":
            print(json.dumps(build_feishu_post(cfg, data), ensure_ascii=False, indent=2))
        else:
            print(build_markdown(cfg, data))
        return

    try:
        if channel == "wecom":
            result = send_wecom(os.environ["WECOM_WEBHOOK"].strip(),
                                build_markdown(cfg, data))
        elif channel == "feishu":
            result = send_feishu(os.environ["FEISHU_WEBHOOK"].strip(),
                                 build_feishu_post(cfg, data))
        elif channel == "dingtalk":
            result = send_dingtalk(os.environ["DINGTALK_WEBHOOK"].strip(),
                                   build_markdown(cfg, data),
                                   os.environ.get("DINGTALK_SECRET", "").strip())
        elif channel == "email":
            subject, html = build_email_html(cfg, data)
            result = send_email(subject, html)
        else:
            print(f"未知通道 {channel}，支持 wecom/feishu/dingtalk/email")
            return
        print(f"[{channel}] 返回：", result)
    except Exception as exc:
        print(f"推送失败：{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
