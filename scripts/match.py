#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
匹配引擎：
- 按专业关键词对候选岗位加权评分
- 用指纹去重，只保留本周新增
- 达到阈值的岗位写入 data/jobs.json

评分模型（与方案书一致）：
  score = 0.5·方向 + 0.3·技能 + 0.15·身份 + 0.05·时效
"""
import os
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
from utils import read_json, write_json, fingerprint, now_cn


#  saturating 映射：命中 1 个关键词即给较高分（避免长词表稀释命中率）
#  0 命中→0，1 命中→0.8，2 命中→0.95，3+ 命中→1.0
HIT_SCORE = [0.0, 0.8, 0.95, 1.0]

# 公告类方向：用户已主动勾选，公告本身即有价值，设保底分
ANNOUNCEMENT_DIRS = {"soe", "guokao", "shengkao", "rencai", "institution"}

# 各专业明显不符的负向词：命中负向词且核心方向零命中时直接淘汰
NEGATIVE = {
    "cs": ["财务", "会计", "审计", "土木", "建筑", "临床", "护理", "药学", "法学", "中文", "历史", "机械", "电气", "材料"],
    "ee": ["财务", "会计", "临床", "护理", "法学", "中文", "历史", "药学"],
    "finance": ["算法", "大模型", "嵌入式", "临床", "机械", "土木"],
    "engineering": ["财务", "会计", "临床", "护理", "法学", "中文"],
    "liberal": ["算法", "大模型", "嵌入式", "临床", "机械", "电气"],
    "medical": ["算法", "大模型", "土木", "机械", "会计", "法学"],
}


def keyword_score(text, keywords):
    hits = sum(1 for k in keywords if k and k.lower() in (text or "").lower())
    return HIT_SCORE[min(hits, 3)]

def score_job(job, kw, major):
    text = " ".join([
        job.get("title", ""),
        job.get("company", ""),
        job.get("direction", ""),
    ])
    core_hits = [k for k in kw.get("core", []) if k.lower() in text.lower()]
    # 负向过滤：明显其他专业且核心零命中
    if not core_hits and any(w in text for w in NEGATIVE.get(major, [])):
        return 0.0, {"过滤": "专业明显不符"}

    s_dir = keyword_score(text, kw.get("core", []))
    s_skill = keyword_score(text, kw.get("skill", []))
    s_id = keyword_score(text, kw.get("plus", []))
    s_fresh = 1.0
    score = 0.5 * s_dir + 0.3 * s_skill + 0.15 * s_id + 0.05 * s_fresh

    # 公告类方向保底，确保用户勾选的官方公告不被漏掉
    if job.get("direction") in ANNOUNCEMENT_DIRS:
        before = score
        score = max(score, 0.62)
        if score > before:
            s_dir = max(s_dir, 0.62)

    return round(score, 3), {
        "方向": round(s_dir, 2),
        "技能": round(s_skill, 2),
        "身份": round(s_id, 2),
        "时效": round(s_fresh, 2),
    }


def main():
    config = read_json(os.path.join(BASE, "config.json"))
    kw_all = read_json(os.path.join(BASE, "keywords.json"))
    kw = kw_all.get(config["major"], kw_all["cs"])
    raw = read_json(os.path.join(BASE, "data", "raw_jobs.json"), {"jobs": []})
    seen = set(read_json(os.path.join(BASE, "data", "seen.json"), {"ids": []}).get("ids", []))

    candidates = raw.get("jobs", [])
    if not candidates:
        print("无候选岗位（采集阶段未抓到数据），跳过匹配。")
        write_json(os.path.join(BASE, "data", "jobs.json"), {
            "updated_at": now_cn().isoformat(), "count": 0, "jobs": []
        })
        return

    matched = []
    new_seen = list(seen)
    for job in candidates:
        fp = fingerprint(job)
        if fp in seen:
            continue
        score, detail = score_job(job, kw, config["major"])
        if score >= config.get("min_score", 0.6):
            job["score"] = score
            job["score_detail"] = detail
            job["fingerprint"] = fp
            job["matched_at"] = now_cn().isoformat()
            matched.append(job)
            new_seen.append(fp)

    matched.sort(key=lambda x: x["score"], reverse=True)
    write_json(os.path.join(BASE, "data", "jobs.json"), {
        "updated_at": now_cn().isoformat(),
        "major": config["major"],
        "count": len(matched),
        "jobs": matched[:50],  # 单次最多 50 条，防止推送超长
    })
    # 去重库只保留最近 5000 条，避免无限膨胀
    write_json(os.path.join(BASE, "data", "seen.json"), {"ids": new_seen[-5000:]})
    print(f"匹配完成：{len(matched)} 条达到阈值 → data/jobs.json")


if __name__ == "__main__":
    main()
