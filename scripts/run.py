#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""主编排：采集 → 匹配 → 推送"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
import fetch
import match
import push
from utils import now_cn


def main():
    print(f"===== 招聘情报助手运行 @ {now_cn().strftime('%Y-%m-%d %H:%M')} =====")
    fetch.main()
    print()
    match.main()
    print()
    push.main()
    print("\n===== 全部完成 =====")


if __name__ == "__main__":
    main()
