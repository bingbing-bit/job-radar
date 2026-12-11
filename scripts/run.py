#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
主编排：频度判断 → 采集 → 核验 → 匹配 → 推送

workflow 每天触发一次，由 should_run_now() 按 config.push.freq 决定今天是否真跑。
所以用户改配置文件就能切换"每天/每周/每月"，不需要动 workflow。

命令行参数：
  --force   忽略频度判断立即执行（手动验证时用）
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
import fetch
import detail
import match
import push
from utils import load_config, should_run_now, freq_text, now_cn


def main():
    cfg = load_config(os.path.join(BASE, "config.json"))
    push_cfg = cfg["push"]

    # 手动触发（Actions 的 Run workflow）视为强制运行，方便验证
    force = ("--force" in sys.argv
             or os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch")

    print("===== 求职小助手 1.0 =====")
    print(f"运行时间：{now_cn().strftime('%Y-%m-%d %H:%M')}（北京时间）")
    print(f"专业：{cfg['profile'].get('major')} · 学历：{cfg['profile'].get('degree')}")
    print(f"通道：{push_cfg.get('channel')} · 计划频度：{freq_text(push_cfg)}")
    print(f"报名时限：{'已开启，过期岗位不推送' if cfg['match'].get('filter_expired', True) else '已关闭'}")

    if not should_run_now(push_cfg, force=force):
        print("\n今天不在推送计划内，跳过本次执行。")
        print("（如需立即运行，可在 Actions 页面手动 Run workflow）")
        return

    print("\n开始执行")
    fetch.main()
    print()
    detail.main()
    print()
    match.main()
    print()
    push.main()
    print("\n===== 全部完成 =====")


if __name__ == "__main__":
    main()
