#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
报名时间核验（可选步骤）：标题里看不出截止日时，去公告详情页确认一次。

为什么需要这一步：
  央企/国企/事业单位的公告标题大多只写"2027年第一批招聘高校毕业生公告"，
  真正的报名时间写在正文里（"报名时间：2026年11月19日至12月5日"）。
  只看标题的话，这类岗位永远判不出时限，只能长期挂着。

为什么要有 data/deadlines.json：
  raw_jobs.json 每轮采集都会被覆盖，只存在里面的截止日活不过一天。
  核验结果按 URL 存进独立缓存，下次采集同一批公告时直接回填，不用重复请求。

合规边界（每条都真实生效）：
  1. 仍然先查 robots.txt，被禁止就放弃，不绕过；
  2. 如实 UA，单线程、每条间隔 0.6~1.4 秒；
  3. **只提取"报名时间"附近的日期**，正文读完即丢弃，绝不落盘、绝不转发；
     落地到 data/*.json 的只有一个 ISO 日期字段；
  4. 限量：每轮最多核验 detail_max 条，且只挑最近 60 天内发布、标题像正经公告的；
  5. 同一 URL 7 天内不重复核验，避免对同一页面反复请求。
"""
import os
import re
import sys
import time
import random
from datetime import date

from bs4 import BeautifulSoup

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
from utils import read_json, write_json, load_config, now_cn
from deadline import guess_deadline, is_stale_year
from fetch import fetch_html, robots_allows

# 报名时间的常见说法，命中后只看它后面 90 个字符的窗口
HINTS = ("报名时间", "报名截止", "截止时间", "报名期限",
         "投递时间", "简历投递时间", "网上报名", "报名日期")

# 标题必须像一条正经公告，避免去追导航页/专题页
JOB_WORDS = ("招聘", "招录", "招考", "选调", "引进", "公告", "遴选")

# 栏目页/导航页没有报名时间，不值得发请求
SKIP_URL_HINTS = ("/column/", "/list", "/zhaopinhui", "/topic", "/index.",
                  "/search", "/tag/")

CACHE_FILE = "deadlines.json"
RECHECK_DAYS = 7
KEEP_DAYS = 90


def extract_deadline(html):
    """从公告正文里找报名截止日；找不到返回 None。

    只看关键词附近的窗口，比全文正则更准——正文里的"面试时间""体检时间"
    都在关键词窗口之外，不会被误当成报名截止。
    """
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))

    for w in HINTS:
        for m in re.finditer(w, text):
            window = text[m.start(): m.start() + 90]
            dl = guess_deadline(window)
            if dl:
                return dl
    return None


def _days_since(iso, today):
    try:
        return (today - date.fromisoformat(str(iso)[:10])).days
    except (ValueError, TypeError):
        return None


def _recent(job, today, days=60):
    """只核验近期发布的公告，老公告不值得再发请求"""
    gap = _days_since(job.get("list_date"), today)
    return gap is None or gap <= days


def main():
    cfg = load_config(os.path.join(BASE, "config.json"))
    match_cfg = cfg["match"]
    if not match_cfg.get("check_detail", True):
        print("详情页核验已关闭（match.check_detail=false），跳过。")
        return

    path = os.path.join(BASE, "data", "raw_jobs.json")
    data = read_json(path, {"jobs": []})
    jobs = data.get("jobs", [])
    today = now_cn().date()
    limit = int(match_cfg.get("detail_max", 15) or 0)

    cache_path = os.path.join(BASE, "data", CACHE_FILE)
    cache = read_json(cache_path, {}) or {}

    backfilled = done = filled = 0
    for job in jobs:
        url = (job.get("url") or "").strip()
        if job.get("deadline") or not url:
            continue

        # 1. 先用缓存回填（上一轮核验过的结果）
        hit = cache.get(url) or {}
        if hit.get("deadline"):
            job["deadline"] = hit["deadline"]
            job["deadline_from"] = "详情页(缓存)"
            backfilled += 1
            continue

        if limit and done >= limit:
            continue

        title = job.get("title", "")
        # 栏目页（如"军队武警招聘""双一流院校人才招聘"）不是公告，跳过
        if len(title) < 10 or any(h in url for h in SKIP_URL_HINTS):
            continue
        if not any(w in title for w in JOB_WORDS):
            continue
        if is_stale_year(title, today) or not _recent(job, today):
            continue
        if not url.startswith("http"):
            continue

        # 2. 近期核验过且确认没有报名时间，就不再打扰对方站点
        gap = _days_since(hit.get("checked_at"), today)
        if gap is not None and gap < RECHECK_DAYS:
            job["detail_note"] = hit.get("note") or "近期已核验"
            continue

        if match_cfg.get("respect_robots", True) and not robots_allows(url):
            job["detail_note"] = "robots 禁止抓取"
            continue

        print(f"  核验 {title[:36]} ...")
        html = fetch_html(url)
        done += 1
        entry = {"checked_at": today.isoformat()}
        if not html:
            entry["note"] = "详情页获取失败"
            job["detail_note"] = entry["note"]
        else:
            dl = extract_deadline(html)
            if dl:
                entry["deadline"] = dl.isoformat()
                job["deadline"] = dl.isoformat()
                job["deadline_from"] = "详情页"
                filled += 1
                print(f"    报名截止 {dl.isoformat()}")
            else:
                entry["note"] = "详情页未写明报名时间"
                job["detail_note"] = entry["note"]
        cache[url] = entry
        time.sleep(random.uniform(0.6, 1.4))

    write_json(path, data)
    # 清理 90 天前的旧记录，防止文件无限增长
    cache = {k: v for k, v in cache.items()
             if (_days_since(v.get("checked_at"), today) or 0) <= KEEP_DAYS}
    write_json(cache_path, cache)
    print(f"详情页核验：回填 {backfilled} 条，新核验 {done} 条，"
          f"新补全截止日 {filled} 条")


if __name__ == "__main__":
    main()
