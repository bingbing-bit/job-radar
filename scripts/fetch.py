#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
采集器：从 sources.json 中配置的官方 URL 抓取公告/岗位标题，
提取"标题 + 链接"，输出原始候选到 data/raw_jobs.json。

设计要点：
- 遵守 robots.txt 的君子协议：低频、串行、带 UA。
- 每一步异常都降级跳过，不让单个源拖垮全流程。
- URL 为空的占位源直接跳过。
"""
import json
import os
import sys
import time
import random
from datetime import datetime, timezone, timedelta
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
from utils import read_json, write_json, now_cn, clean_text

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/122.0 Safari/537.36"),
    "Accept-Language": "zh-CN,zh;q=0.9",
}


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


def parse_announcements(html, base_url, hints, limit=30):
    """从 HTML 中提取包含招聘意向关键词的链接文本。"""
    soup = BeautifulSoup(html, "lxml")
    results = []
    for a in soup.find_all("a", href=True):
        text = clean_text(a.get_text(" ", strip=True))
        if len(text) < 6 or len(text) > 120:
            continue
        if not any(h in text for h in hints):
            continue
        href = urljoin(base_url, a["href"])
        if not href.startswith("http"):
            continue
        results.append({"title": text, "url": href})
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
    config = read_json(os.path.join(BASE, "config.json"))
    sources = read_json(os.path.join(BASE, "sources.json"))
    directions = config.get("directions", [])
    exclude = config.get("exclude_companies", [])

    raw_jobs = []
    for d in directions:
        src_list = sources.get(d, [])
        for src in src_list:
            url = src.get("url", "").strip()
            if not url:
                print(f"  [跳过占位源] {src['name']}")
                continue
            if src["name"] in exclude:
                print(f"  [按配置排除] {src['name']}")
                continue
            print(f"  抓取 [{d}] {src['name']} ...")
            html = fetch_html(url)
            if html:
                items = parse_announcements(html, url, src.get("hints", ["招聘"]))
                print(f"    提取 {len(items)} 条候选")
                for it in items:
                    it.update({
                        "company": src["name"],
                        "direction": d,
                        "source_url": url,
                        "fetched_at": now_cn().isoformat(),
                    })
                raw_jobs.extend(items)
            time.sleep(random.uniform(0.6, 1.4))  # 低频友好

    out = {
        "fetched_at": now_cn().isoformat(),
        "count": len(raw_jobs),
        "jobs": raw_jobs,
    }
    write_json(os.path.join(BASE, "data", "raw_jobs.json"), out)
    print(f"\n采集完成：{len(raw_jobs)} 条候选 → data/raw_jobs.json")
    return out


if __name__ == "__main__":
    main()
