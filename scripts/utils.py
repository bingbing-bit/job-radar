#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用工具函数"""
import json
import os
import re
import hashlib
from datetime import datetime, timezone, timedelta


def read_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def now_cn():
    """北京时间"""
    return datetime.now(timezone(timedelta(hours=8)))


def clean_text(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def fingerprint(job):
    """岗位去重指纹：公司 + 标题 + URL"""
    key = "{}|{}|{}".format(
        job.get("company", ""), job.get("title", ""), job.get("url", "")
    )
    return hashlib.md5(key.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 个人信息保护（合规兜底）
#
# 招聘公告详情页常带有 HR 姓名、手机号、邮箱。本工具的定位是"只看岗位、
# 不碰人"，因此对任何进入数据链路的文本统一做脱敏处理：
#   - 采集阶段：标题脱敏后才写入 raw_jobs.json
#   - 详情页核验：只提取日期字段，正文不入库
#
# 这既是《个人信息保护法》最小必要原则的落地，也避免公开仓库意外泄露
# 他人个人信息（本仓库为公开仓库，data/*.json 对外可见）。
# ---------------------------------------------------------------------------
RE_IDCARD = re.compile(
    r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])"
    r"(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)
RE_MOBILE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def contains_personal_info(text):
    """判断文本是否含身份证号 / 手机号 / 邮箱"""
    t = text or ""
    return bool(
        RE_IDCARD.search(t) or RE_MOBILE.search(t) or RE_EMAIL.search(t)
    )


def scrub_personal_info(text):
    """把身份证号、手机号、邮箱替换为占位符（先长后短，避免误伤）"""
    t = text or ""
    t = RE_IDCARD.sub("[身份证号已隐藏]", t)
    t = RE_MOBILE.sub("[手机号已隐藏]", t)
    t = RE_EMAIL.sub("[邮箱已隐藏]", t)
    return t


# ---------------------------------------------------------------------------
# 配置加载：统一成嵌套结构，同时兼容旧版扁平配置
# ---------------------------------------------------------------------------

DEFAULT_CONFIG = {
    "profile": {"major": "cs", "degree": "any", "graduation_year": "", "cities": []},
    "focus": {"directions": ["bigtech", "soe"], "companies": []},
    "push": {
        "channel": "wecom",
        "freq": "weekly",
        "weekday": 1,
        "day_of_month": 1,
        "hour": 9,
    },
    "match": {
        "min_score": 0.6,
        "respect_robots": True,
        "exclude_companies": [],
        "filter_expired": True,
        "max_age_days": 120,
        "check_detail": True,
        "detail_max": 15,
    },
}


def load_config(path):
    """读取配置并归一化成新结构；旧版扁平配置自动升级，不会报错。"""
    raw = read_json(path, {}) or {}

    if "profile" in raw or "push" in raw:
        cfg = raw
    else:
        # 旧版扁平结构 → 新结构
        cfg = {
            "profile": {
                "major": raw.get("major", "cs"),
                "degree": raw.get("degree", "any"),
                "graduation_year": raw.get("graduation_year", ""),
                "cities": raw.get("city", []),
            },
            "focus": {
                "directions": raw.get("directions", []),
                "companies": raw.get("focus_companies", []),
            },
            "push": {
                "channel": raw.get("channel", "wecom"),
                "freq": raw.get("freq", "weekly"),
                "weekday": raw.get("weekday", 1),
                "day_of_month": raw.get("day_of_month", 1),
                "hour": raw.get("hour", 9),
            },
            "match": {
                "min_score": raw.get("min_score", 0.6),
                "respect_robots": raw.get("respect_robots", True),
                "exclude_companies": raw.get("exclude_companies", []),
                "filter_expired": raw.get("filter_expired", True),
                "max_age_days": raw.get("max_age_days", 120),
                "check_detail": raw.get("check_detail", True),
                "detail_max": raw.get("detail_max", 15),
            },
        }

    # 补齐缺失字段，并剔除以下划线开头的说明性字段（如 _major、_readme）
    cfg = {k: v for k, v in cfg.items() if not str(k).startswith("_")}
    for section, defaults in DEFAULT_CONFIG.items():
        cfg.setdefault(section, {})
        cfg[section] = {k: v for k, v in cfg[section].items()
                        if not str(k).startswith("_")}
        for key, val in defaults.items():
            cfg[section].setdefault(key, val)
    return cfg


def should_run_now(push_cfg, force=False, now=None):
    """按 config.push.freq 判断今天该不该推送。

    workflow 每天触发一次，由本函数决定实际执行频率，
    因此用户只改配置文件即可切换频度，无需改 workflow。
    """
    if force:
        return True
    now = now or now_cn()
    freq = (push_cfg.get("freq") or "weekly").lower()

    if freq == "daily":
        return True
    if freq == "monthly":
        return now.day == int(push_cfg.get("day_of_month", 1))
    # 默认 weekly
    return now.isoweekday() == int(push_cfg.get("weekday", 1))


FREQ_LABEL = {
    "daily": "每天",
    "weekly": "每周",
    "monthly": "每月",
}

WEEKDAY_CN = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "日"}

# ---- 展示用中文映射（推送、看板共用，避免各处重复定义）----
MAJOR_CN = {
    "cs": "计算机 / 软件 / AI",
    "ee": "电子信息 / 通信",
    "finance": "经管 / 财务 / 金融",
    "engineering": "理工 / 机械 / 材料",
    "liberal": "文科 / 社科",
    "medical": "医学 / 生物",
}
DEGREE_CN = {"bachelor": "本科", "master": "硕士", "phd": "博士", "any": "学历不限"}
DIR_CN = {
    "bigtech": "互联网大厂", "soe": "央国企", "foreign": "外企",
    "startup": "创业公司", "institution": "事业编/高校",
    "guokao": "国考/选调", "shengkao": "省考/事业单位", "rencai": "人才引进",
}
CHANNEL_CN = {
    "wecom": "企业微信", "feishu": "飞书",
    "dingtalk": "钉钉", "email": "邮件",
}


def display_profile(cfg):
    """生成给前端看板直接渲染的配置摘要，避免前端重复实现逻辑"""
    p, push_cfg = cfg["profile"], cfg["push"]
    return {
        "major": MAJOR_CN.get(p.get("major"), p.get("major", "")),
        "degree": DEGREE_CN.get(p.get("degree"), p.get("degree", "")),
        "directions": [DIR_CN.get(d, d) for d in cfg["focus"].get("directions", [])],
        "companies": cfg["focus"].get("companies", []),
        "channel": CHANNEL_CN.get(push_cfg.get("channel"), push_cfg.get("channel", "")),
        "freq": freq_text(push_cfg),
    }



def freq_text(push_cfg):
    """把频度配置翻译成人话，用于推送标题和看板展示"""
    freq = (push_cfg.get("freq") or "weekly").lower()
    hour = push_cfg.get("hour", 9)
    if freq == "daily":
        return f"每天 {hour}:00"
    if freq == "monthly":
        return f"每月 {push_cfg.get('day_of_month', 1)} 日 {hour}:00"
    return f"每周{WEEKDAY_CN.get(int(push_cfg.get('weekday', 1)), '一')} {hour}:00"
