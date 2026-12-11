#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
报名时限识别：只推送"报名通道还开着"的岗位。

招聘公告的标题/列表页文本里常见这些写法，本模块负责把它们翻译成截止日期：
  1. 明确截止   —— "报名截止：2025年12月31日" / "简历投递截至 2025-12-01"
  2. 报名区间   —— "2025年11月1日至11月20日" / "11月1日-11月15日"
  3. 只给一个带年份的日期 —— 视为截止日
  4. 完全没有日期 —— 不判过期（宁可不推，也不误杀），
                    改用列表页的发布日期做"陈旧公告"兜底

判定原则是"保守剔除"：
  - 只有拿到可信日期才判过期，避免把正常岗位误杀；
  - 无年份的日期一律补成"未来"，因为标题里写"12月31日"的多是本届报名期。
"""
import re
from datetime import date

# 2025年12月31日 / 12月31日
CN_DATE = re.compile(r"(?:(20\d{2})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*日")
# 2025-12-31 / 2025/12/31 / 2025.12.31
ISO_DATE = re.compile(r"(20\d{2})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{1,2})")

# 区间连接符：2025年11月1日 至 11月20日
RANGE_SEP = re.compile(r"^\s*(?:至|到|—|–|-|~|～|－|--)\s*$")

# "截止"类关键词，命中后取其后的第一个日期
CUT_WORDS = ("报名截止", "投递截止", "截止", "截至", "截止日期", "截止时间")


def _safe_date(y, m, d):
    try:
        return date(int(y), int(m), int(d))
    except (ValueError, TypeError):
        return None


def dates_in(text):
    """按出现顺序返回文本中的日期。

    每项是 dict：start/end（原文位置）、value（date 或 None）、
    exact（是否带年份）、month、day（无年份时用于推算）。
    """
    text = text or ""
    found = []

    for m in ISO_DATE.finditer(text):
        val = _safe_date(m.group(1), m.group(2), m.group(3))
        if val:
            found.append({"start": m.start(), "end": m.end(), "value": val,
                          "exact": True, "month": val.month, "day": val.day})

    for m in CN_DATE.finditer(text):
        y, mo, d = m.group(1), m.group(2), m.group(3)
        if y:
            val = _safe_date(y, mo, d)
            if not val:
                continue
            found.append({"start": m.start(), "end": m.end(), "value": val,
                          "exact": True, "month": val.month, "day": val.day})
        else:
            mo, d = int(mo), int(d)
            if not (1 <= mo <= 12 and 1 <= d <= 31):
                continue
            found.append({"start": m.start(), "end": m.end(), "value": None,
                          "exact": False, "month": mo, "day": d})

    found.sort(key=lambda x: x["start"])
    return found


def _resolve(item, today, prefer_future=True, base_year=None):
    """把日期解析成 date。

    base_year 用于"区间右端点省略年份"的情况：
    "2025年11月1日-11月15日" 的右端点应落在 2025 年，而不是今天所在的年份。
    """
    if item["exact"]:
        return item["value"]
    if base_year:
        return _safe_date(base_year, item["month"], item["day"])
    val = _safe_date(today.year, item["month"], item["day"])
    if not val:
        return None
    # 无年份日期若已过去较多，说明是下一届报名期，往后推一年
    if prefer_future and (today - val).days > 30:
        nxt = _safe_date(today.year + 1, item["month"], item["day"])
        if nxt:
            return nxt
    return val


def guess_deadline(text, today=None):
    """从一段文本里推测报名截止日；拿不准时返回 None。"""
    today = today or date.today()
    items = dates_in(text)
    if not items:
        return None

    # 1. "截止/截至" 之后最近的那个日期；没有则取它前面最近的那个
    #    （中文两种写法都常见："截止：3月31日" / "3月31日截止"）
    for w in CUT_WORDS:
        idx = (text or "").find(w)
        if idx < 0:
            continue
        after = [it for it in items if it["start"] >= idx]
        if after:
            val = _resolve(after[0], today)
            if val:
                return val
        before = [it for it in items if it["end"] <= idx]
        if before:
            base = before[-1]["value"].year if before[-1]["exact"] else None
            val = _resolve(before[-1], today, base_year=base)
            if val:
                return val

    # 2. 形如 "A 至 B" 的区间，取右端点；右端省略年份时沿用左端年份
    for a, b in zip(items, items[1:]):
        gap = (text or "")[a["end"]:b["start"]]
        if RANGE_SEP.match(gap):
            base = a["value"].year if a["exact"] else None
            val = _resolve(b, today, base_year=base)
            if not val:
                continue
            # 跨年区间："12月20日-1月5日"
            if base and not b["exact"] and \
                    (b["month"], b["day"]) < (a["value"].month, a["value"].day):
                val = _safe_date(base + 1, b["month"], b["day"]) or val
            return val

    # 3. 只有一个日期且带年份 → 当作截止日
    if len(items) == 1 and items[0]["exact"]:
        return items[0]["value"]

    # 4. 多个带年份的日期、又认不出截止 → 取最晚的（保守，不易误杀）
    exacts = [it["value"] for it in items if it["exact"]]
    return max(exacts) if exacts else None


def guess_published(text, today=None):
    """列表页条目旁的日期通常是发布日期，取文本里第一个日期。"""
    today = today or date.today()
    items = dates_in(text)
    if not items:
        return None
    return _resolve(items[0], today, prefer_future=False)


STALE_PAT = re.compile(r"(20\d{2})\s*(?:年|年度|届)")
JOB_WORDS = ("招聘", "招录", "招考", "选调", "引进", "公告", "遴选")


def is_stale_year(title, today=None):
    """标题写死"2024年/2024届"这类往年招聘 → 视为过期。

    只判到"上一年及更早"，因为当届（2026届在2026年）仍在补录期内。
    """
    today = today or date.today()
    text = (title or "")
    # 先把形如 2025年12月31日 的日期串剔掉，避免把日期当招聘年度
    text = CN_DATE.sub(" ", text)
    text = ISO_DATE.sub(" ", text)
    if not any(w in text for w in JOB_WORDS):
        return False
    for m in STALE_PAT.finditer(text):
        year = int(m.group(1))
        if year <= today.year - 1:
            return True
    return False


def judge(job, today=None, max_age_days=120):
    """判断一条岗位是否还能报名。

    返回 {"status": open|expired|unknown, "deadline": date|None,
          "days_left": int|None, "reason": str}
    """
    today = today or date.today()
    title = job.get("title", "")

    if is_stale_year(title, today):
        return {"status": "expired", "deadline": None, "days_left": None,
                "reason": "往年招聘公告"}

    dl = job.get("deadline")
    if isinstance(dl, str) and dl:
        try:
            dl = date.fromisoformat(dl[:10])
        except ValueError:
            dl = None
    if not dl:
        dl = guess_deadline(title, today)

    if dl:
        left = (dl - today).days
        if left < 0:
            return {"status": "expired", "deadline": dl, "days_left": left,
                    "reason": f"报名已于 {dl.isoformat()} 截止"}
        return {"status": "open", "deadline": dl, "days_left": left, "reason": ""}

    # 没有截止日 → 用列表页发布日期兜底，太久没动静的公告不再推送
    pub = job.get("list_date")
    if isinstance(pub, str) and pub:
        try:
            pub = date.fromisoformat(pub[:10])
        except ValueError:
            pub = None
    if pub and max_age_days and (today - pub).days > max_age_days:
        return {"status": "expired", "deadline": None, "days_left": None,
                "reason": f"公告发布于 {pub.isoformat()}，已超过 {max_age_days} 天"}

    return {"status": "unknown", "deadline": None, "days_left": None, "reason": ""}


def deadline_tag(job, today=None):
    """给推送/看板用的短标签：截止 12-31 · 剩 5 天"""
    today = today or date.today()
    dl = job.get("deadline")
    if isinstance(dl, str) and dl:
        try:
            dl = date.fromisoformat(dl[:10])
        except ValueError:
            dl = None
    if not dl:
        return ""
    left = (dl - today).days
    if left < 0:
        return "已截止"
    if left <= 3:
        return f"⏰ 剩 {left} 天（{dl.month}-{dl.day} 截止）"
    return f"截止 {dl.month}-{dl.day}"
