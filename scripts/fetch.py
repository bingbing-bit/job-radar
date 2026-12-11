#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
采集器：从 sources.json 中配置的官方 URL 抓取公告/岗位标题，
提取"标题 + 链接 + 时间线索"，输出原始候选到 data/raw_jobs.json。

合规设计（本文件的每条都真实生效，不是口号）：
1. robots.txt 实检：请求前先读取目标站点的 robots.txt，
   被禁止则整个源直接跳过，不做任何绕过。
2. 如实标识身份：User-Agent 明示本工具名称与用途，不伪装成浏览器。
   若某站点因此拒绝访问，视为其真实意愿，尊重并跳过。
3. 个人信息零采集：进入数据链路的文本统一经 scrub_personal_info() 脱敏，
   手机号 / 邮箱 / 身份证号一律替换为占位符。
4. 低频串行：单线程、每条之间随机间隔 0.6~1.4 秒，不做并发压站。
5. 只取列表页的标题与链接，不存正文内容（规避著作权风险）。
6. 任一步异常降级跳过，不让单个源拖垮全流程。
"""
import os
import sys
import time
import random
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
from utils import (
    read_json,
    write_json,
    now_cn,
    clean_text,
    scrub_personal_info,
    load_config,
)
from deadline import guess_deadline, guess_published

# 如实标识：产品名 + 用途 + 可追溯地址。不伪装浏览器。
UA = ("JobHelper/1.0 (personal job-search assistant; "
      "https://github.com/bingbing-bit/job-radar)")

HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

# robots.txt 按域名缓存，避免重复请求
_ROBOTS_CACHE = {}


def fetch_html(url, timeout=12):
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        resp.encoding = resp.apparent_encoding or resp.encoding or "utf-8"
        if resp.status_code == 200:
            return resp.text
        print(f"    [跳过] HTTP {resp.status_code}")
    except Exception as exc:
        print(f"    [跳过] 请求失败: {type(exc).__name__}")
    return None


def robots_allows(url, timeout=10):
    """检查目标站点 robots.txt 是否允许抓取该 URL。

    返回 True 表示允许，False 表示明确禁止（调用方必须跳过）。
    取不到 robots.txt（404 / 超时）时按 RFC 9309 的业界惯例视为允许，
    但会在日志中注明，保持可追溯。
    """
    from urllib.robotparser import RobotFileParser

    parts = urlparse(url)
    origin = "{}://{}".format(parts.scheme, parts.netloc)

    if origin in _ROBOTS_CACHE:
        rp = _ROBOTS_CACHE[origin]
    else:
        rp = RobotFileParser()
        rp.set_url(origin + "/robots.txt")
        try:
            resp = requests.get(
                origin + "/robots.txt", headers=HEADERS, timeout=timeout
            )
            if resp.status_code == 200:
                rp.parse(resp.text.splitlines())
                print(f"    [robots] 已读取 {origin}/robots.txt")
            elif resp.status_code in (401, 403):
                # 站点拒绝提供 robots.txt，保守视为全站禁止
                rp.disallow_all = True
                print(f"    [robots] {origin}/robots.txt 返回 "
                      f"{resp.status_code}，保守视为禁止")
            else:
                rp.allow_all = True
                print(f"    [robots] 无 robots.txt（HTTP "
                      f"{resp.status_code}），视为允许")
        except Exception as exc:
            rp.allow_all = True
            print(f"    [robots] 读取失败({type(exc).__name__})，视为允许")
        _ROBOTS_CACHE[origin] = rp

    return rp.can_fetch(UA, url)


def _sibling_text(tag, title, limit=300):
    """取条目所在行的文本（列表页右侧通常有一列发布日期）。

    返回去掉标题后的剩余文本；过长说明定位到了外层容器，放弃。
    """
    for name in ("li", "tr", "dd", "div"):
        parent = tag.find_parent(name)
        if parent is None:
            continue
        text = clean_text(parent.get_text(" ", strip=True))
        if not text or len(text) > limit:
            continue
        if title and title in text:
            rest = clean_text(text.replace(title, " ", 1))
            if rest:
                return rest
        elif text != title:
            return text
    return ""


def parse_announcements(html, base_url, hints, limit=30):
    """从 HTML 中提取包含招聘意向关键词的链接文本（仅标题 + 链接）。

    附带两个时间字段，供报名时限过滤使用：
      deadline  —— 标题或同行文本里能确认的报名截止日
      list_date —— 列表页展示的发布日期（用于判定陈旧公告）
    """
    soup = BeautifulSoup(html, "lxml")
    today = now_cn().date()
    results = []
    for a in soup.find_all("a", href=True):
        # 脱敏：标题里若混入手机号/邮箱，先替换再入库
        text = scrub_personal_info(clean_text(a.get_text(" ", strip=True)))
        if len(text) < 6 or len(text) > 120:
            continue
        if not any(h in text for h in hints):
            continue
        href = urljoin(base_url, a["href"])
        if not href.startswith("http"):
            continue

        deadline = guess_deadline(text, today)
        list_date = None
        # 标题里没有报名时间时，看同行文本：有"截止"字样优先当截止日，
        # 否则把同行日期当发布日期
        if not deadline:
            rest = _sibling_text(a, text)
            if rest:
                if any(w in rest for w in ("截止", "截至")):
                    deadline = guess_deadline(rest, today)
                if not deadline:
                    list_date = guess_published(rest, today)

        results.append({
            "title": text,
            "url": href,
            "deadline": deadline.isoformat() if deadline else None,
            "list_date": list_date.isoformat() if list_date else None,
        })
        if len(results) >= limit:
            break
    # 去重
    seen = set()
    uniq = []
    for r in results:
        if r["url"] in seen:
            continue
        seen.add(r["url"])
        uniq.append(r)
    return uniq


def main():
    cfg = load_config(os.path.join(BASE, "config.json"))
    sources = read_json(os.path.join(BASE, "sources.json"))
    directions = cfg["focus"].get("directions", [])
    exclude = cfg["match"].get("exclude_companies", [])
    # 合规开关：设为 false 可显式关闭 robots 检查（默认必须为 true）
    respect_robots = cfg["match"].get("respect_robots", True)

    raw_jobs = []
    skipped = []  # 记录被跳过的源及原因，便于审计

    for d in directions:
        for src in sources.get(d, []):
            url = src.get("url", "").strip()
            name = src.get("name", "")
            if not url:
                print(f"  [跳过占位源] {name}")
                continue
            if name in exclude:
                print(f"  [按配置排除] {name}")
                skipped.append({"name": name, "reason": "配置排除"})
                continue

            if respect_robots and not robots_allows(url):
                print(f"  [robots 禁止] {name} —— 尊重站点意愿，跳过")
                skipped.append({"name": name, "reason": "robots.txt 禁止抓取"})
                continue

            print(f"  抓取 [{d}] {name} ...")
            html = fetch_html(url)
            if html:
                items = parse_announcements(html, url, src.get("hints", ["招聘"]))
                print(f"    提取 {len(items)} 条候选")
                for it in items:
                    it.update({
                        "company": name,
                        "direction": d,
                        "source_url": url,
                        "fetched_at": now_cn().isoformat(),
                    })
                raw_jobs.extend(items)
            else:
                skipped.append({"name": name, "reason": "页面获取失败"})
            time.sleep(random.uniform(0.6, 1.4))  # 低频友好

    out = {
        "fetched_at": now_cn().isoformat(),
        "count": len(raw_jobs),
        "jobs": raw_jobs,
        "skipped": skipped,
    }
    write_json(os.path.join(BASE, "data", "raw_jobs.json"), out)
    print(f"\n采集完成：{len(raw_jobs)} 条候选 → data/raw_jobs.json")
    if skipped:
        print(f"跳过 {len(skipped)} 个源（详见 raw_jobs.json 的 skipped 字段）")
    return out


if __name__ == "__main__":
    main()
