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
