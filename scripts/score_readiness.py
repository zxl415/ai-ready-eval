#!/usr/bin/env python3
"""汇总 AI-Ready 就绪度判定：维度达标、等级判定、整改清单、报告草稿。

用法：
    python3 score_readiness.py assessment.json --out report.md --json result.json
    python3 score_readiness.py assessment.json --mode design --out report.md

口径说明：
- 指标体系、等级锚点、否决项、适用性条件全部来自框架文件（frameworks/*.json），
  本脚本不硬编码任何指标编号。
- 不做加权总分（指南明确各维度并联，加权会掩盖单维问题）。
- 等级 = 锚点全中（逐级）+ 否决项封顶 + 维度级短板封顶。
- 判定五态：符合 / 部分符合 / 不符合 / 待核实 / 不适用。
  「不适用」仅限框架声明了 na_eligible 的项，且必须填 na_reason；
  声明了 na_requires_meta 的项还要求 meta 满足对应条件，否则强制降级为「待核实」。
- 一次运行只出一条评估态结论；交付态与设计态不可混用。
"""

import argparse
import json
import os
import sys
from collections import OrderedDict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _stdio import enable_utf8_stdio  # noqa: E402
from framework import (  # noqa: E402
    FrameworkError, load_framework, normalize_id, sort_key,
    PASS, PARTIAL, FAIL, UNKNOWN, NA, UNJUDGED, JUDGMENTS,
)

enable_utf8_stdio()


def normalize(raw):
    s = (raw or "").strip()
    if not s:
        return UNJUDGED
    for j in JUDGMENTS:
        if s == j:
            return j
    # 容忍 "符合（是）" / "partially" 之类的写法
    for j in JUDGMENTS:
        if s.startswith(j):
            return j
    if s in ("是", "Y", "yes", "符合项"):
        return PASS
    if s in ("否", "N", "no"):
        return FAIL
    if s in ("部分", "partially"):
        return PARTIAL
    if s in ("N/A", "n/a", "NA", "na", "不涉及", "无需评估"):
        return NA
    return UNKNOWN


def load(path, fw):
    """读取评估表并按框架归一化。返回 (meta, by_id, na_downgrades, unknown_ids)。"""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    items = doc.get("items") or []
    meta = doc.get("meta") or {}
    by_id = {}
    na_downgrades = []
    unknown_ids = []
    for it in items:
        try:
            iid = normalize_id(it.get("id"))
        except FrameworkError:
            unknown_ids.append(repr(it.get("id")))
            continue
        spec = fw.items.get(iid)
        if spec is None:
            unknown_ids.append(str(iid))
            continue
        judgment = normalize(it.get("judgment"))
        note = (it.get("note") or "").strip()
        na_reason = (it.get("na_reason") or "").strip()
        if judgment == NA:
            allowed, why = fw.na_allowed(iid, meta)
            if not allowed:
                judgment = UNKNOWN
                reason = "%s，已强制降级为「待核实」" % why
                note = (note + "；" + reason).strip("；")
                na_downgrades.append({"id": iid, "indicator": spec["name"], "reason": reason})
            elif not na_reason:
                judgment = UNKNOWN
                reason = "判「不适用」但未填 na_reason，已强制降级为「待核实」"
                note = (note + "；" + reason).strip("；")
                na_downgrades.append({"id": iid, "indicator": spec["name"], "reason": reason})
        by_id[iid] = {
            "id": iid,
            "kind": spec["kind"],
            "dimension": spec["dimension"],
            "dimension_name": fw.dimension_name.get(spec["dimension"], ""),
            "indicator": spec["name"],
            "judgment": judgment,
            "evidence": (it.get("evidence") or "").strip(),
            "note": note,
            "na_reason": na_reason if judgment == NA else "",
        }
    for iid in fw.items:
        if iid not in by_id:
            spec = fw.items[iid]
            by_id[iid] = {
                "id": iid, "kind": spec["kind"], "dimension": spec["dimension"],
                "dimension_name": fw.dimension_name.get(spec["dimension"], ""),
                "indicator": spec["name"], "judgment": UNJUDGED,
                "evidence": "", "note": "评估表未包含该项", "na_reason": "",
            }
    return meta, by_id, na_downgrades, unknown_ids


def dimension_stats(fw, by_id):
    """维度达标统计（只统计指标，不含补充检查项）。

    「不适用」项不计入分母（applicable），因此不影响维度达标率，
    也不会因为整维度都不适用而误触发「维度级短板封顶 L1」。
    """
    stats = OrderedDict()
    for dim in fw.dimensions:
        ids = fw.dimension_items(dim["id"])
        counts = {PASS: 0, PARTIAL: 0, FAIL: 0, UNKNOWN: 0, NA: 0, UNJUDGED: 0}
        for i in ids:
            counts[by_id[i]["judgment"]] += 1
        applicable = len(ids) - counts[NA]
        stats[dim["id"]] = {
            "name": dim["name"],
            "total": len(ids),
            "applicable": applicable,
            "na": counts[NA],
            "pass": counts[PASS], "partial": counts[PARTIAL], "fail": counts[FAIL],
            "gap": counts[UNKNOWN] + counts[UNJUDGED],
            # 全部不适用（applicable == 0）时该维度不参与短板判定
            "blocked": applicable > 0 and counts[PASS] == 0,
        }
    return stats


def anchor_status(fw, by_id, level, mode="delivery"):
    """锚点命中情况。

    mode=delivery：锚点须全部判为"符合"才达成该级（部分符合不算命中）。
    mode=design  ：锚点"符合"或"部分符合"即视为设计覆盖；"待核实"与"不符合"仍阻断。

    「不适用」锚点视为豁免：不阻断该级，但计入 exempt 清单强制披露；
    豁免占比超过 rules.max_anchor_exempt_ratio 时该级不可达。
    """
    ids = fw.anchors.get(level, [])
    exempt = [i for i in ids if by_id[i]["judgment"] == NA]
    effective = [i for i in ids if i not in exempt]
    fail = [i for i in effective if by_id[i]["judgment"] == FAIL]
    gap = [i for i in effective if by_id[i]["judgment"] in (UNKNOWN, UNJUDGED)]
    weak = [i for i in effective if by_id[i]["judgment"] == PARTIAL]
    ratio_limit = fw.rules.get("max_anchor_exempt_ratio", 0.5)
    over_exempt = bool(ids) and (len(exempt) / len(ids)) > ratio_limit
    if over_exempt or not effective:
        ok = False
    elif mode == "design":
        ok = not fail and not gap
    else:
        ok = not fail and not gap and not weak
    return {"ok": ok, "fail": fail, "gap": gap, "weak": weak,
            "exempt": exempt, "effective": effective, "over_exempt": over_exempt}


def apply_vetoes(fw, by_id, meta):
    """返回生效的否决封顶列表：[(cap, reason, hit_ids)]。"""
    caps = []
    contains_pii = meta.get("contains_pii")
    for v in fw.vetoes:
        ids = [normalize_id(x) for x in v.get("ids") or []]
        hit = [i for i in ids if by_id[i]["judgment"] == FAIL]
        if not hit:
            continue
        if v.get("requires_pii") and contains_pii is not True:
            continue
        caps.append((int(v["cap"]), v.get("reason", ""), hit))
    return caps


def _determine_ungraded(fw, by_id, meta, mode="delivery"):
    """不判级框架的判定结果：只出维度概览与短板，不产出等级。

    官方无分级模型的框架（如 FAIR）若硬造 L0–L4，会让读者误以为存在官方分级口径。
    这里保留维度级短板识别（某个维度完全没做到仍然要显式指出），
    但不把它折算成等级。
    """
    reasons = []
    stats = dimension_stats(fw, by_id)
    if mode == "design":
        blocked_dims = [d for d, s in stats.items()
                        if s["applicable"] > 0 and (s["pass"] + s["partial"]) == 0]
        blocked_desc = "无任何符合或部分符合项"
    else:
        blocked_dims = [d for d, s in stats.items() if s["blocked"]]
        blocked_desc = "无任何符合项"
    if blocked_dims:
        reasons.append("维度级短板：%s 维度%s" % (
            "、".join(stats[d]["name"] for d in blocked_dims), blocked_desc))

    total_applicable = sum(s["applicable"] for s in stats.values())
    total_pass = sum(s["pass"] for s in stats.values())
    return {
        "level": None,
        "level_name": "不判级",
        "status": "不判级（框架官方无分级模型）",
        "reasons": reasons,
        "pending_upgrade": None,
        "weak_at_level": [],
        "exempt_at_level": [],
        "applied_caps": [],
        "l0_substatus": None,
        "blocked_dims": [stats[d]["name"] for d in blocked_dims],
        "mode": mode,
        "graded": False,
        "ungraded_note": fw.ungraded_note,
        "pass_count": total_pass,
        "applicable_count": total_applicable,
    }


def determine_level(fw, by_id, meta, mode="delivery"):
    """返回等级判定结果字典。

    fw.graded 为 False 时（官方无分级模型的框架，如 FAIR）不判级：
    返回 level=None，只给维度短板与整改依据，不产出任何等级。
    """
    if not fw.graded:
        return _determine_ungraded(fw, by_id, meta, mode)

    reasons = []
    level = 0
    weak_at = {}
    exempt_at = {}
    ratio_limit = fw.rules.get("max_anchor_exempt_ratio", 0.5)
    for lv in sorted(fw.anchors):
        st = anchor_status(fw, by_id, lv, mode)
        if st["exempt"]:
            exempt_at[lv] = st["exempt"]
        if st["ok"]:
            level = lv
            if st["weak"]:
                weak_at[lv] = st["weak"]
        else:
            if st["over_exempt"]:
                reasons.append("L%d 锚点豁免占比超过 %d%%（豁免 %d/%d 项），该级不可达" % (
                    lv, int(ratio_limit * 100), len(st["exempt"]), len(fw.anchors[lv])))
            if st["fail"]:
                reasons.append("L%d 锚点未达标：%s" % (lv, "、".join(
                    fw.label(i) for i in st["fail"])))
            if st["gap"]:
                reasons.append("L%d 锚点证据不足（待核实）：%s" % (lv, "、".join(
                    fw.label(i) for i in st["gap"])))
            if st["weak"]:
                reasons.append("L%d 锚点仅部分符合，尚未判为符合：%s" % (lv, "、".join(
                    fw.label(i) for i in st["weak"])))
            break

    # 否决项封顶
    caps = apply_vetoes(fw, by_id, meta)
    applied_caps = []
    for cap, reason, hit in caps:
        if level > cap:
            reasons.append("合规否决封顶：%s（触发指标 %s）" % (
                reason, "、".join(fw.label(i) for i in hit)))
            level = cap
            applied_caps.append({"cap": cap, "reason": reason, "ids": hit})
        elif level == cap:
            applied_caps.append({"cap": cap, "reason": reason, "ids": hit})

    # 维度级并联短板
    stats = dimension_stats(fw, by_id)
    shortfall_cap = int(fw.rules.get("parallel_shortfall_cap", 1))
    if mode == "design":
        blocked_dims = [d for d, s in stats.items()
                        if s["applicable"] > 0 and (s["pass"] + s["partial"]) == 0]
        blocked_desc = "无任何符合或部分符合项"
    else:
        blocked_dims = [d for d, s in stats.items() if s["blocked"]]
        blocked_desc = "无任何符合项"
    if blocked_dims and level > shortfall_cap:
        reasons.append("维度级短板封顶：%s 维度%s，按并联规则封顶 L%d" % (
            "、".join(stats[d]["name"] for d in blocked_dims), blocked_desc, shortfall_cap))
        level = shortfall_cap
    elif blocked_dims:
        reasons.append("维度级短板：%s 维度%s（等级不高于 L%d）" % (
            "、".join(stats[d]["name"] for d in blocked_dims), blocked_desc, shortfall_cap))

    # L0 细分：区分「完全没做」与「已启动加工但未达 L1」
    # 指南 L0 定义是「未进行任何面向 AI 应用的系统化加工处理」，
    # 若 L1 锚点中已有符合/部分符合项，说明加工已启动，不应与「完全没做」同级呈现。
    l0_substatus = None
    if level == 0:
        l1_ids = fw.anchors.get(1, [])
        touched = [i for i in l1_ids if by_id[i]["judgment"] in (PASS, PARTIAL)]
        if touched:
            l0_substatus = {
                "code": "processing_started",
                "label": "已启动加工，未达 L1",
                "detail": "L1 基础治理要素中已有 %d 项达到符合或部分符合（%s），"
                          "说明面向 AI 的加工已启动，不属于指南 L0 定义的"
                          "「未进行任何面向 AI 应用的系统化加工处理」；"
                          "但 L1 锚点未全部达标，仍不判 L1。"
                          % (len(touched), "、".join(fw.label(i) for i in touched)),
            }
        else:
            l0_substatus = {
                "code": "no_processing",
                "label": "未启动面向 AI 的系统化加工",
                "detail": "L1 基础治理要素无任何符合或部分符合项，"
                          "符合指南 L0「原始采集状态，未进行任何面向 AI 应用的系统化加工处理」。",
            }

    # pending_upgrade 按最终等级重算（否决封顶后仍要给出升阶指引）
    pending_upgrade = None
    if level < fw.max_level:
        nxt = level + 1
        st = anchor_status(fw, by_id, nxt, mode)
        blocking = sorted(set(st["fail"]) | set(st["gap"]) | set(st["weak"]), key=fw.key_of)
        cap_blockers = []
        for c in applied_caps:
            if c["cap"] <= level:
                cap_blockers.append({
                    "cap": c["cap"], "reason": c["reason"],
                    "items": [{"id": i, "indicator": fw.name_of(i)} for i in c["ids"]],
                })
        if blocking or cap_blockers:
            pending_upgrade = {
                "level": nxt,
                "items": [{"id": i, "indicator": fw.name_of(i),
                           "judgment": by_id[i]["judgment"]} for i in blocking],
                "cap_blockers": cap_blockers,
            }

    if mode == "design":
        status = "设计态支撑上限" if level > 0 else "设计态未达 L1"
    else:
        status = "正式" if level > 0 else "暂定"
    return {
        "level": level,
        "level_name": fw.level_name(level),
        "status": status,
        "reasons": reasons,
        "pending_upgrade": pending_upgrade,
        "weak_at_level": [{"level": lv, "items": ids} for lv, ids in sorted(weak_at.items())],
        # 用列表而非 {level: items} 字典：JSON 会把 int 键序列化成字符串，下游读取易踩坑
        "exempt_at_level": [
            {"level": lv, "items": [{"id": i, "indicator": fw.name_of(i),
                                     "na_reason": by_id[i]["na_reason"]} for i in ids]}
            for lv, ids in sorted(exempt_at.items())
        ],
        "applied_caps": applied_caps,
        "l0_substatus": l0_substatus,
        "blocked_dims": [stats[d]["name"] for d in blocked_dims],
        "mode": mode,
        "graded": True,
    }


def build_remediation(fw, by_id, level, track):
    """整改清单：按「解除封顶 → 升到下一级 → 更高级 → 非锚点」排序。

    每条带 unlock 字段，说明补齐它能解锁什么，避免「L0 数据集列出一堆 L4 锚点」
    导致读者不知道先补哪个。
    """
    veto_ids = fw.veto_ids()
    cap_ids = set()
    for c in track.get("applied_caps") or []:
        cap_ids.update(c["ids"])
    compliance_ids = fw.compliance_ids()
    graded = bool(track.get("graded", True))
    rows = []
    for i in fw.sorted_ids():
        it = by_id[i]
        j = it["judgment"]
        if j in (PASS, NA):
            # 符合项无需整改；不适用项已豁免，不进整改清单（在报告豁免章节披露）
            continue
        anchor_levels = [lv for lv in fw.anchor_levels_of(i) if lv > (level or 0)]
        unlock_level = min(anchor_levels) if anchor_levels else None
        is_cap_blocker = i in cap_ids
        is_veto = i in veto_ids
        is_compliance = i in compliance_ids

        if not graded:
            # 不判级框架没有锚点与等级：按判定态与合规性排优先级
            if j == FAIL and is_compliance:
                pri, issue, unlock = "P0", "不符合·合规项", "解除合规风险"
            elif j == FAIL:
                pri, issue, unlock = "P1", "不符合", "—"
            elif j in (UNKNOWN, UNJUDGED) and is_compliance:
                pri, issue, unlock = "P0", "证据不足·合规项", "解除潜在合规风险"
            elif j == PARTIAL:
                pri, issue, unlock = "P2", "部分符合，尚未达标", "—"
            else:
                pri, issue, unlock = "P2", "证据缺口", "—"
        elif is_cap_blocker:
            pri = "P0"
            issue = "不符合·合规否决项（正在封顶）"
            unlock = "解除封顶"
        elif unlock_level == level + 1:
            pri = "P0"
            issue = ("不符合·L%d 锚点" % unlock_level if j == FAIL else
                     "证据不足，阻断升 L%d" % unlock_level if j in (UNKNOWN, UNJUDGED) else
                     "部分符合·L%d 锚点，尚未判为符合" % unlock_level)
            unlock = "升 L%d" % unlock_level
        elif j in (UNKNOWN, UNJUDGED) and is_compliance:
            # 合规项证据不足同样是 P0：否决项不允许靠"没证据"蒙混过关
            pri = "P0"
            issue = "证据不足·合规否决项"
            unlock = "解除潜在封顶"
        elif unlock_level is not None:
            pri = "P1"
            issue = ("不符合·L%d 锚点" % unlock_level if j == FAIL else
                     "证据不足·L%d 锚点" % unlock_level if j in (UNKNOWN, UNJUDGED) else
                     "部分符合·L%d 锚点" % unlock_level)
            unlock = "升 L%d" % unlock_level
        elif j == FAIL:
            pri = "P1"
            issue = "不符合"
            unlock = "—"
        elif j == PARTIAL:
            pri = "P2"
            issue = "部分符合，尚未达标"
            unlock = "—"
        else:
            pri = "P2"
            issue = "证据缺口"
            unlock = "—"

        action = (fw.items[i].get("remediation")
                  or fw.dimension_actions.get(it["dimension"])
                  or "补齐证据并完成整改")
        if j in (UNKNOWN, UNJUDGED):
            action = "取得证据并回填 evidence：" + action
        rows.append({
            "priority": pri, "id": i, "kind": it["kind"],
            "dimension": it["dimension_name"] or "补充检查项",
            "indicator": it["indicator"], "issue": issue, "action": action,
            "unlock": unlock,
            "unlock_level": unlock_level,
            "cap_blocker": is_cap_blocker,
            "evidence": it["evidence"], "note": it["note"],
        })
    order = {"P0": 0, "P1": 1, "P2": 2}
    rows.sort(key=lambda r: (order[r["priority"]],
                             0 if r["cap_blocker"] else 1,
                             r["unlock_level"] if r["unlock_level"] is not None else 99,
                             fw.key_of(r["id"])))
    return rows


def md_cell(s):
    return (s or "").replace("|", "／").replace("\n", " ")


def render_report(fw, meta, by_id, stats, track, remediation, na_downgrades=None,
                  unknown_ids=None):
    """渲染报告草稿。

    刻意不接收另一评估态的结论：交付态与设计态结论不可混用。
    需要另一轨结论时，用 --mode 另行运行一次。
    """
    level = track["level"]
    status = track["status"]
    reasons = track["reasons"]
    pending_upgrade = track["pending_upgrade"]
    mode = track["mode"]
    na_downgrades = na_downgrades or []
    unknown_ids = unknown_ids or []
    m = meta
    name = m.get("dataset") or "（未填写数据集名称）"
    lines = []
    A = lines.append

    A("# %s AI-Ready 就绪度评估报告" % name)
    A("")
    A("> 评估框架：%s（%s，v%s）。%s" % (
        fw.name, fw.source.get("publisher", ""), fw.version, fw.disclaimer))
    A("")
    A("## 1. 评估对象与范围")
    A("")
    A("- **数据集**：%s（版本 %s）" % (name, m.get("version") or "待核实"))
    A("- **目标 AI 任务**：%s" % (m.get("target_task") or "待核实"))
    A("- **适用场景**：%s" % ("、".join(m.get("scenarios") or []) or "待核实"))
    A("- **含个人信息**：%s；含客户生产数据：%s" % (
        {True: "是", False: "否", None: "待核实"}.get(m.get("contains_pii"), "待核实"),
        {True: "是", False: "否", None: "待核实"}.get(m.get("contains_customer_data"), "待核实")))
    A("- **评估人 / 日期**：%s / %s" % (m.get("evaluator") or "待核实", m.get("date") or "待核实"))
    if m.get("profile"):
        A("- **场景 profile**：%s" % m["profile"])
    n_ind = sum(1 for v in by_id.values() if v["kind"] == "indicator")
    n_sup = sum(1 for v in by_id.values() if v["kind"] == "supplemental")
    A("- **评估范围**：指标 %d 项 + 补充检查项 %d 项；适用 %d 项、不适用 %d 项；"
      "已判定 %d 项，待核实/未判定 %d 项。" % (
          n_ind, n_sup,
          sum(s["applicable"] for s in stats.values()),
          sum(s["na"] for s in stats.values()),
          sum(1 for v in by_id.values() if v["judgment"] in (PASS, PARTIAL, FAIL)),
          sum(1 for v in by_id.values() if v["judgment"] in (UNKNOWN, UNJUDGED))))
    A("- **评估态**：%s" % (
        "设计态——评估对象为产品/方案，尚无已交付数据集实体；本次判定的是产品机制对目标数据集就绪度的"
        "支撑与保障能力，不代表任何已交付数据集的实测就绪度。" if mode == "design" else
        "交付态——评估对象为已交付数据集实体，判定依据为该数据集的实测证据。"))
    if unknown_ids:
        A("- **⚠ 评估表含框架外条目**：%s（已忽略，请核对框架版本）"
          % "、".join(unknown_ids))
    A("")
    A("## 2. 结论摘要")
    A("")
    if not track.get("graded", True):
        n_pass = track.get("pass_count", 0)
        n_app = track.get("applicable_count", 0)
        A("- **本框架不判级**：%s" % (track.get("ungraded_note") or "框架官方无分级模型"))
        A("- **达标情况**：适用项 %d 项中 %d 项判为符合%s。" % (
            n_app, n_pass,
            "（另有 %d 项部分符合）" % sum(s["partial"] for s in stats.values())
            if sum(s["partial"] for s in stats.values()) else ""))
        A("- **各维度达标数**：%s" % "；".join(
            "%s %d/%d" % (s["name"], s["pass"], s["applicable"]) for s in stats.values()))
        if track.get("blocked_dims"):
            A("- **维度级短板**：%s 无任何符合项" % "、".join(track["blocked_dims"]))
    elif mode == "design":
        A("- **设计态支撑上限**：%s（%s）" % (fw.level_name(level), status))
        A("- **交付态等级**：不可评——本次评估对象无已交付数据集实体，"
          "%d 项判定均为设计态证据，不产出交付态等级。" % len(by_id))
    else:
        A("- **建议等级**：%s（%s结论）" % (fw.level_name(level), status))
    sub = track.get("l0_substatus")
    if sub:
        A("- **L0 细分**：%s——%s" % (sub["label"], sub["detail"]))
    if track.get("graded", True):
        A("- **适用边界**：%s" % (fw.level_boundary(level) or "—"))
    if sub and sub["code"] == "processing_started":
        A("  - 指南 L0 的适用边界是「%s」，但本数据集已启动面向 AI 的加工（见上），"
          "实际可用性高于纯归档状态；判断能否投入训练请以「距下一级的差距」为依据，"
          "不要仅凭等级数字下结论。"
          % (fw.level_boundary(level) or "仅适用于数据归档存档"))
    top = [r for r in remediation if r["priority"] == "P0"][:3]
    if top:
        A("- **关键短板**：%s" % "；".join(
            "%s（%s）" % (fw.label(r["id"]), r["issue"]) for r in top))
    gap_total = sum(s["gap"] for s in stats.values())
    if gap_total:
        A("- **证据缺口**：%d 项，集中在 %s" % (
            gap_total, "、".join(s["name"] for s in stats.values() if s["gap"])))
    else:
        A("- **证据缺口**：无")
    if pending_upgrade:
        parts = []
        if pending_upgrade["items"]:
            parts.append("锚点缺口 %s" % "、".join(
                "%s（%s）" % (fw.label(i["id"]), i["judgment"]) for i in pending_upgrade["items"]))
        for cb in pending_upgrade.get("cap_blockers") or []:
            parts.append("封顶未解除：%s（%s）" % (
                "、".join(fw.label(i["id"]) for i in cb["items"]), cb["reason"]))
        A("- **距 %s 的差距**：%s" % (fw.level_name(pending_upgrade["level"]), "；".join(parts)))
    exempt_all = track.get("exempt_at_level") or []
    if exempt_all:
        # 按指标去重：同一指标可能同时是多个等级的锚点
        n_ex = len({it["id"] for e in exempt_all for it in e["items"]})
        A("- **锚点豁免**：%d 项锚点因不适用被豁免，详见第 6.1 节" % n_ex)
    if na_downgrades:
        A("- **不适用降级**：%d 项被判「不适用」但不满足豁免条件，已强制降级为「待核实」"
          % len(na_downgrades))
    A("")
    A("## 3. 维度达标概览")
    A("")
    A("| 一级维度 | 指标数 | 适用 | 不适用 | 符合 | 部分符合 | 不符合 | 待核实/未判定 |")
    A("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for dim in fw.dimensions:
        s = stats[dim["id"]]
        A("| %s | %d | %d | %d | %d | %d | %d | %d |" % (
            s["name"], s["total"], s["applicable"], s["na"],
            s["pass"], s["partial"], s["fail"], s["gap"]))
    A("")
    A("各维度为并联关系，不做加权总分（指南明确加权会掩盖单维度问题）。"
      "「不适用」项不计入分母，不影响维度达标率。" if track.get("graded", True) else
      "各维度为并联关系，不做加权总分。「不适用」项不计入分母，不影响维度达标率。"
      "本框架不判级，故不给等级数字。")
    A("")
    A("## 4. 补充检查项")
    A("")
    sup_ids = [i for i in fw.sorted_ids() if fw.items[i]["kind"] == "supplemental"]
    if sup_ids:
        A("下列要素在等级定义中明确要求，但指标表未覆盖，须单独确认：")
        A("")
        A("| 编号 | 检查项 | 所属等级 | 判定 | 证据/说明 |")
        A("| --- | --- | --- | --- | --- |")
        for i in sup_ids:
            it = by_id[i]
            A("| %s | %s | L%s | %s | %s |" % (
                i, md_cell(it["indicator"]), fw.items[i].get("level"),
                it["judgment"],
                md_cell(it["evidence"] or it["na_reason"] or it["note"] or "—")))
        A("")
    else:
        A("本框架未声明补充检查项。")
        A("")
    A("## 5. 中试验证记录")
    A("")
    mt = m.get("mid_trial") or {}
    if mt.get("performed") is True:
        A("- **基准模型**：%s" % (mt.get("base_model") or "待核实"))
        A("- **标准化推理任务**：%s" % (mt.get("task") or "待核实"))
        A("- **验证日志**：%s" % (mt.get("log_ref") or "待核实"))
        tax = mt.get("error_taxonomy") or {}
        if tax:
            A("- **错误类型分布**：%s" % "、".join("%s %s" % (k, v) for k, v in tax.items()))
        acts = mt.get("actions") or []
        if acts:
            A("- **优化动作**：%s" % "；".join(acts))
    else:
        A("未开展中试验证，本报告结论仅基于静态指标，就绪度适配性与集成度未被模型行为验证。")
    A("")
    A("## 6. 等级判定说明")
    A("")
    if not track.get("graded", True):
        A("本框架官方无分级模型，**不产出等级**。%s" % (track.get("ungraded_note") or ""))
        A("")
        A("判定依据：逐条原则的判定结果，见第 3 节维度概览与第 8 节证据索引。")
        if reasons:
            A("")
            A("判定过程：")
            for r in reasons:
                A("- %s" % r)
        A("")
    else:
        for lv in sorted(fw.anchors):
            st = anchor_status(fw, by_id, lv, mode)
            if st["ok"]:
                mark = "达标"
            elif st["over_exempt"]:
                mark = "不可达（锚点豁免超限）"
            elif st["fail"]:
                mark = "未达标"
            elif st["gap"]:
                mark = "证据不足"
            else:
                mark = "仅部分符合"
            detail = ""
            if st["fail"]:
                detail += "（不符合：%s）" % "、".join(fw.label(i) for i in st["fail"])
            if st["gap"]:
                detail += "（待核实：%s）" % "、".join(fw.label(i) for i in st["gap"])
            if st["weak"]:
                detail += "（仅部分符合：%s）" % "、".join(fw.label(i) for i in st["weak"])
            if st["exempt"]:
                detail += "（豁免 %d/%d 项：%s）" % (
                    len(st["exempt"]), len(fw.anchors[lv]),
                    "、".join(fw.label(i) for i in st["exempt"]))
            A("- **L%d 锚点**：%s%s" % (lv, mark, detail))
        if reasons:
            A("")
            A("判定过程：")
            for r in reasons:
                A("- %s" % r)
        A("")
    A("### 6.1 不适用项与锚点豁免")
    A("")
    na_items = [by_id[i] for i in fw.sorted_ids() if by_id[i]["judgment"] == NA]
    if na_items:
        A("下列项判为「不适用」，不计入维度分母、不进整改清单。适用条件见框架文件。")
        A("")
        A("| 项 | 维度 | 不适用理由 | 是否为锚点 |")
        A("| --- | --- | --- | --- |")
        for it in na_items:
            lv = fw.anchor_levels_of(it["id"])
            A("| %s | %s | %s | %s |" % (
                fw.label(it["id"]), md_cell(it["dimension_name"] or "补充检查项"),
                md_cell(it["na_reason"] or "—"),
                "、".join("L%d" % x for x in lv) or "否"))
        A("")
    else:
        A("本次评估无生效的「不适用」项%s。" % (
            "（下列 %d 项被判「不适用」但已被强制降级）" % len(na_downgrades)
            if na_downgrades else ""))
        A("")
    if na_downgrades:
        A("下列项被判「不适用」但不满足豁免条件，已强制降级为「待核实」并计入证据缺口：")
        A("")
        for d in na_downgrades:
            A("- %s：%s" % (fw.label(d["id"]), d["reason"]))
        A("")
    A("## 7. 整改清单")
    A("")
    if not remediation:
        A("无待整改项。")
    else:
        if track.get("graded", True):
            A("排序口径：先「解除封顶」，再「升到下一级」，再「更高级锚点」，最后「非锚点项」。")
        else:
            A("排序口径：本框架不判级，按「合规项 → 不符合 → 部分符合/证据缺口」排序。")
        A("")
        A("| 优先级 | 项 | 问题 | 解锁 | 整改动作 | 证据/备注 |")
        A("| --- | --- | --- | --- | --- | --- |")
        for r in remediation:
            A("| %s | %s | %s | %s | %s | %s |" % (
                r["priority"], fw.label(r["id"]), r["issue"], r["unlock"],
                md_cell(r["action"]), md_cell(r["evidence"] or r["note"] or "—")))
    A("")
    A("## 8. 证据索引与复算留痕")
    A("")
    A("| 项 | 判定 | 证据位置 |")
    A("| --- | --- | --- |")
    for i in fw.sorted_ids():
        it = by_id[i]
        if it["judgment"] == NA:
            A("| %s | %s | %s |" % (
                fw.label(i), it["judgment"],
                md_cell("不适用理由：" + (it["na_reason"] or "—"))))
        elif it["judgment"] == PASS or it["evidence"]:
            A("| %s | %s | %s |" % (
                fw.label(i), it["judgment"], md_cell(it["evidence"] or "待核实")))
    A("")
    A("## 9. 声明")
    A("")
    if track.get("graded", True):
        A("- 本报告为内部评估口径；等级锚点映射、补充检查项与否决项为操作化映射，非发布口径。")
        A("- 本结论不等同于国家或行业测评结果；指南提出的“一次测评、全国互认”机制仍在建设中。")
    else:
        A("- 本框架**不产出等级**：官方只发布原则，未定义分级模型；硬造等级会让读者误以为存在官方分级口径。")
        A("- 本结论不等同于任何认证或测评结果。")
    A("- 报告仅含统计量与判定结论，不含真实客户生产数据。")
    A("")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="汇总 AI-Ready 就绪度判定并出报告草稿")
    p.add_argument("assessment", help="assessment.json 路径")
    p.add_argument("--framework", default=None,
                   help="框架 id；默认取评估表 meta.framework，再退回注册表 default")
    p.add_argument("--out", help="输出 Markdown 报告路径")
    p.add_argument("--json", dest="json_out", help="输出结果 JSON 路径")
    p.add_argument("--mode", choices=["delivery", "design"], default=None,
                   help="评估态；默认取 assessment.json 中 meta.assessment_mode（缺省 delivery）")
    args = p.parse_args()

    # 框架优先用命令行参数，其次用评估表里记录的，最后用注册表默认
    fw_id = args.framework
    if not fw_id:
        try:
            with open(args.assessment, encoding="utf-8") as f:
                fw_id = (json.load(f).get("meta") or {}).get("framework")
        except (OSError, ValueError):
            fw_id = None
    try:
        fw = load_framework(fw_id)
    except FrameworkError as e:
        print("错误：%s" % e, file=sys.stderr)
        sys.exit(2)

    meta, by_id, na_downgrades, unknown_ids = load(args.assessment, fw)
    mode = args.mode or (meta.get("assessment_mode") or "delivery")
    stats = dimension_stats(fw, by_id)
    # 只算当前评估态一条轨。交付态与设计态结论不可混用，
    # 需要另一轨结论时用 --mode 另行运行一次。
    track = determine_level(fw, by_id, meta, mode)
    level = track["level"]
    remediation = build_remediation(fw, by_id, level, track)

    report = render_report(fw, meta, by_id, stats, track, remediation,
                           na_downgrades, unknown_ids)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(report)
        print("报告草稿已写出：%s" % args.out)
    else:
        print(report)

    result = {
        "framework": fw.id,
        "framework_version": fw.version,
        "graded": bool(track.get("graded", True)),
        "assessment_mode": mode,
        "level": level,
        "level_name": track["level_name"],
        "status": track["status"],
        "l0_substatus": track["l0_substatus"],
        "reasons": track["reasons"],
        "pending_upgrade": track["pending_upgrade"],
        "weak_at_level": track["weak_at_level"],
        "exempt_at_level": track["exempt_at_level"],
        "applied_caps": [
            {"cap": c["cap"], "reason": c["reason"],
             "ids": [{"id": i, "indicator": fw.name_of(i)} for i in c["ids"]]}
            for c in track["applied_caps"]
        ],
        "blocked_dims": track["blocked_dims"],
        "na_downgrades": na_downgrades,
        "unknown_ids": unknown_ids,
        "dimensions": stats,
        "remediation": remediation,
        "disclaimer": fw.disclaimer,
    }
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print("结果 JSON 已写出：%s" % args.json_out)

    print("框架：%s v%s%s" % (fw.id, fw.version,
                             "" if track.get("graded", True) else "（不判级）"))
    if track.get("graded", True):
        print("评估态：%s；结论等级：%s（%s）" % (mode, track["level_name"], track["status"]))
    else:
        print("评估态：%s；本框架不判级：适用 %d 项中 %d 项符合" % (
            mode, track.get("applicable_count", 0), track.get("pass_count", 0)))
        print("  原因：%s" % (track.get("ungraded_note") or "框架官方无分级模型"))
    if track["l0_substatus"]:
        print("L0 细分：%s" % track["l0_substatus"]["label"])
    na_total = sum(s["na"] for s in stats.values())
    if na_total:
        print("不适用项：%d（已从维度分母剔除）" % na_total)
    if na_downgrades:
        print("不适用降级：%d 项被强制降级为待核实" % len(na_downgrades))
    if unknown_ids:
        print("⚠ 框架外条目：%s（已忽略）" % "、".join(unknown_ids))
    print("P0 整改项：%d；P1：%d；P2：%d" % (
        sum(1 for r in remediation if r["priority"] == "P0"),
        sum(1 for r in remediation if r["priority"] == "P1"),
        sum(1 for r in remediation if r["priority"] == "P2")))


if __name__ == "__main__":
    main()
