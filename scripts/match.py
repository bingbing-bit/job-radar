#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
匹配引擎（通用版）：
- 按「专业 + 学历 + 关注企业」三维度对候选岗位加权评分
- 先过报名时限（过期不推），再用指纹去重，只保留新增
- 达到阈值的岗位写入 data/jobs.json

评分模型（权重随配置自适应）：
  选定关注企业时：0.40·方向 + 0.25·技能 + 0.20·学历 + 0.10·企业 + 0.05·时效
  未选关注企业时：0.45·方向 + 0.30·技能 + 0.20·学历 + 0.05·时效
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "scripts"))
from utils import (
    read_json, write_json, fingerprint, now_cn, load_config,
    display_profile, DEGREE_CN,
)
from deadline import judge as judge_deadline, deadline_tag


# saturating 映射：命中 1 个关键词即给较高分（避免长词表稀释命中率）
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

# 学历等级与识别词
DEGREE_LEVEL = {"bachelor": 1, "master": 2, "phd": 3}
DEGREE_TERMS = {
    1: ["本科", "学士", "大专"],
    2: ["硕士", "研究生"],
    3: ["博士", "博士后"],
}
DEGREE_CN = {"bachelor": "本科", "master": "硕士", "phd": "博士", "any": "不限"}


def keyword_score(text, keywords):
    hits = sum(1 for k in keywords if k and k.lower() in (text or "").lower())
    return HIT_SCORE[min(hits, 3)]


def job_degree_requirement(text):
    """识别岗位标注的学历门槛，返回等级；识别不到返回 0。

    同时出现多个学历词时取最低值——"硕士、博士均可"应为硕士门槛。
    """
    levels = {lvl for lvl, terms in DEGREE_TERMS.items()
              if any(t in text for t in terms)}
    return min(levels) if levels else 0


def degree_score(job_req, user_degree):
    """学历匹配度：达标 1.0，差一级 0.4，差两级 0.15，未标明 0.75（中性）"""
    if user_degree in ("any", "", None):
        return 1.0
    u = DEGREE_LEVEL.get(user_degree, 2)
    if job_req == 0:
        return 0.75
    if u >= job_req:
        return 1.0
    return 0.4 if (job_req - u) == 1 else 0.15


def focus_score(text, companies):
    """关注企业命中度；未配置关注企业时返回 None（该维度不参与评分）"""
    if not companies:
        return None
    for c in companies:
        if c and c in text:
            return 1.0
    return 0.5


def score_job(job, kw, major, degree="any", companies=None):
    companies = companies or []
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
    s_deg = degree_score(job_degree_requirement(text), degree)
    s_focus = focus_score(text, companies)
    s_fresh = 1.0

    if s_focus is None:
        score = 0.45 * s_dir + 0.30 * s_skill + 0.20 * s_deg + 0.05 * s_fresh
    else:
        score = (0.40 * s_dir + 0.25 * s_skill + 0.20 * s_deg
                 + 0.10 * s_focus + 0.05 * s_fresh)

    detail = {
        "方向": round(s_dir, 2),
        "技能": round(s_skill, 2),
        "学历": round(s_deg, 2),
        "时效": round(s_fresh, 2),
    }
    if s_focus is not None:
        detail["企业"] = round(s_focus, 2)

    # 公告类方向保底：用户勾选了该类，官方公告本身有价值。
    # 但学历严重不符（差两级）时不保底，避免给本科推博士岗。
    if job.get("direction") in ANNOUNCEMENT_DIRS and s_deg >= 0.4:
        if score < 0.62:
            score = 0.62
            s_dir = max(s_dir, 0.62)
            detail["方向"] = round(s_dir, 2)
            detail["备注"] = "综合公告"

    return round(score, 3), detail


def match_reason(detail):
    """把评分明细翻译成一句人话，推送给用户看"""
    if detail.get("过滤"):
        return detail["过滤"]
    parts = []
    if detail.get("方向", 0) >= 0.8:
        parts.append("专业对口")
    if detail.get("技能", 0) >= 0.8:
        parts.append("技能命中")
    # 学历分：1.0 达标 / 0.75 岗位未标明（中性，不作表述）
    #        0.4 差一级 / 0.15 差两级
    deg = detail.get("学历", 1)
    if deg >= 1.0:
        parts.append("学历达标")
    elif deg < 0.7 and deg >= 0.4:
        parts.append("岗位要求更高学历")
    elif deg < 0.4:
        parts.append("岗位学历门槛偏高")
    if detail.get("企业", 0) >= 1.0:
        parts.append("重点关注单位")
    return " · ".join(parts) if parts else "综合匹配"


def main():
    cfg = load_config(os.path.join(BASE, "config.json"))
    profile = cfg["profile"]
    match_cfg = cfg["match"]

    kw_all = read_json(os.path.join(BASE, "keywords.json"))
    major = profile.get("major", "cs")
    kw = kw_all.get(major, kw_all["cs"])
    degree = profile.get("degree", "any")
    companies = cfg["focus"].get("companies", [])

    raw = read_json(os.path.join(BASE, "data", "raw_jobs.json"), {"jobs": []})
    seen = set(read_json(os.path.join(BASE, "data", "seen.json"), {"ids": []}).get("ids", []))

    candidates = raw.get("jobs", [])
    if not candidates:
        print("无候选岗位（采集阶段未抓到数据），跳过匹配。")
        write_json(os.path.join(BASE, "data", "jobs.json"), {
            "updated_at": now_cn().isoformat(),
            "profile": profile, "display": display_profile(cfg),
            "count": 0, "expired_filtered": 0, "jobs": [],
        })
        return

    matched = []
    new_seen = list(seen)
    expired = []          # 已过报名时间的，单独记账便于审计
    today = now_cn().date()
    filter_expired = match_cfg.get("filter_expired", True)
    max_age_days = int(match_cfg.get("max_age_days", 120) or 0)

    for job in candidates:
        fp = fingerprint(job)
        if fp in seen:
            continue

        # 报名时限：已过截止日 / 往年公告 / 公告过于陈旧的，一律不推送
        if filter_expired:
            verdict = judge_deadline(job, today, max_age_days)
            if verdict["status"] == "expired":
                job["expired_reason"] = verdict["reason"]
                expired.append(job)
                continue          # 不写入 seen，日后若有新批次仍可重新评估
            job["deadline"] = (verdict["deadline"].isoformat()
                               if verdict["deadline"] else job.get("deadline"))
            job["days_left"] = verdict["days_left"]
            job["deadline_tag"] = deadline_tag(job, today)

        score, detail = score_job(job, kw, major, degree, companies)
        if score >= match_cfg.get("min_score", 0.6):
            job["score"] = score
            job["score_detail"] = detail
            job["reason"] = match_reason(detail)
            job["fingerprint"] = fp
            job["matched_at"] = now_cn().isoformat()
            matched.append(job)
            new_seen.append(fp)

    matched.sort(key=lambda x: x["score"], reverse=True)
    write_json(os.path.join(BASE, "data", "jobs.json"), {
        "updated_at": now_cn().isoformat(),
        "profile": profile,
        "display": display_profile(cfg),
        "count": len(matched),
        "expired_filtered": len(expired),
        "jobs": matched[:50],
    })
    write_json(os.path.join(BASE, "data", "seen.json"), {"ids": new_seen[-5000:]})

    print(f"匹配完成：{len(matched)} 条达到阈值 → data/jobs.json")
    if expired:
        print(f"  已过滤 {len(expired)} 条过期岗位（报名已截止/往年公告）")
        for j in expired[:5]:
            print(f"    × {j.get('company','')} · {j.get('title','')} —— "
                  f"{j.get('expired_reason','')}")
    print(f"  专业={major} 学历={DEGREE_CN.get(degree, degree)} "
          f"关注企业={companies or '未设置'}")


if __name__ == "__main__":
    main()
