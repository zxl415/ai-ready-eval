#!/usr/bin/env python3
"""生成 AI-Ready 就绪度评估骨架。

用法：
    python3 init_assessment.py --out assessment.json \
        --dataset "数据集名称" --version "v1.0" --target-task "指令微调"

    # 用场景 profile 预填「不适用」项
    python3 init_assessment.py --out assessment.json --profile text-corpus

    # 换评估框架
    python3 init_assessment.py --out assessment.json --framework caict-2026

骨架只含指标编号、维度、指标名与空白判定位；指标定义、取证线索、适用性条件
全部在框架文件 `frameworks/<id>.json` 里，脚本不硬编码任何指标编号。

判定五态：符合 / 部分符合 / 不符合 / 待核实 / 不适用
判「不适用」必须填 na_reason，且仅限框架里声明了 na_eligible 的项。
"""

import argparse
import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _stdio import enable_utf8_stdio  # noqa: E402
from framework import (  # noqa: E402
    FrameworkError, load_framework, list_frameworks, ROOT, sort_key,
)

enable_utf8_stdio()

PROFILES_DIR = os.path.join(ROOT, "profiles")


def load_profile(profile_id):
    path = os.path.join(PROFILES_DIR, "%s.json" % profile_id)
    if not os.path.exists(path):
        known = "、".join(
            sorted(f[:-5] for f in os.listdir(PROFILES_DIR) if f.endswith(".json"))
        ) if os.path.isdir(PROFILES_DIR) else "无"
        raise FrameworkError("找不到 profile %r（已有：%s）" % (profile_id, known or "无"))
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build_items(fw, profile, warnings):
    na_defaults = dict((profile or {}).get("na_defaults") or {})
    items = []
    for iid in fw.sorted_ids():
        it = fw.items[iid]
        na_reason = "" if it["na_eligible"] else None
        judgment = ""
        if iid in na_defaults or str(iid) in na_defaults:
            reason = na_defaults.get(iid, na_defaults.get(str(iid)))
            allowed, why = fw.na_allowed(iid, (profile or {}).get("meta_defaults") or {})
            if allowed:
                judgment = "不适用"
                na_reason = reason
            else:
                warnings.append("profile 试图把 %s 判为「不适用」但框架不允许（%s），已跳过"
                                % (fw.label(iid), why))
        items.append({
            "id": iid,
            "kind": it["kind"],
            "dimension": fw.dimension_name.get(it["dimension"], ""),
            "indicator": it["name"],
            "judgment": judgment,
            "evidence": "",
            "note": "",
            "na_reason": na_reason,
        })
    items.sort(key=lambda x: fw.key_of(x["id"]))
    return items


def build_meta(fw, args, profile):
    meta = {
        "framework": fw.id,
        "framework_version": fw.version,
        "dataset": args.dataset,
        "version": args.version,
        "target_task": args.target_task,
        "scenarios": [],
        "contains_pii": None,
        "contains_customer_data": None,
        "owner": "",
        "evaluator": args.evaluator,
        "date": args.date,
        "mid_trial": {
            "performed": None,
            "base_model": "",
            "task": "",
            "log_ref": "",
            "error_taxonomy": {},
            "actions": [],
        },
        "basis": {
            "guideline": "%s（%s）" % (fw.source.get("title", fw.name),
                                     fw.source.get("publisher", "")),
            "locator": fw.source.get("locator", ""),
            "anchor_mapping": "操作化映射（非发布口径）",
        },
        "assessment_mode": args.mode,
    }
    if profile:
        meta["profile"] = profile.get("id")
        for k, v in (profile.get("meta_defaults") or {}).items():
            meta.setdefault(k, v)
    return meta


def main():
    p = argparse.ArgumentParser(description="生成 AI-Ready 评估骨架 JSON")
    p.add_argument("--out", help="输出 JSON 路径（--list 时可省略）")
    p.add_argument("--framework", default=None, help="评估框架 id（默认取注册表 default）")
    p.add_argument("--profile", default=None, help="场景 profile id，预填「不适用」项")
    p.add_argument("--dataset", default="", help="数据集名称")
    p.add_argument("--version", default="", help="版本号")
    p.add_argument("--target-task", default="", help="目标 AI 任务")
    p.add_argument("--evaluator", default="", help="评估人")
    p.add_argument("--date", default=date.today().isoformat(), help="评估日期 YYYY-MM-DD")
    p.add_argument("--mode", choices=["delivery", "design"], default="delivery",
                   help="评估态：delivery=交付态（已交付数据集），design=设计态（产品/方案，输出支撑上限）")
    p.add_argument("--list", action="store_true", help="列出可用框架与 profile 后退出")
    args = p.parse_args()

    if args.list:
        print("可用框架：")
        for e in list_frameworks():
            print("  %-14s %s（%s）%s" % (
                e.get("id"), e.get("name"), e.get("version"),
                "  [不判级]" if e.get("graded") is False else ""))
        print("可用 profile：")
        if os.path.isdir(PROFILES_DIR):
            for fn in sorted(os.listdir(PROFILES_DIR)):
                if fn.endswith(".json"):
                    with open(os.path.join(PROFILES_DIR, fn), encoding="utf-8") as f:
                        pf = json.load(f)
                    print("  %-16s %s（框架 %s）" % (
                        pf.get("id", fn[:-5]), pf.get("name", ""), pf.get("framework", "?")))
        return

    if not args.out:
        print("错误：需要 --out 指定输出路径（或用 --list 查看可用框架）", file=sys.stderr)
        sys.exit(2)

    try:
        fw = load_framework(args.framework)
        profile = load_profile(args.profile) if args.profile else None
    except FrameworkError as e:
        print("错误：%s" % e, file=sys.stderr)
        sys.exit(2)

    if profile and profile.get("framework") and profile["framework"] != fw.id:
        print("错误：profile %s 属于框架 %s，不能用于框架 %s"
              % (profile.get("id"), profile["framework"], fw.id), file=sys.stderr)
        sys.exit(2)

    warnings = []
    doc = {"meta": build_meta(fw, args, profile), "items": build_items(fw, profile, warnings)}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)

    n_ind = sum(1 for x in doc["items"] if x["kind"] == "indicator")
    n_sup = sum(1 for x in doc["items"] if x["kind"] == "supplemental")
    n_na = sum(1 for x in doc["items"] if x["judgment"] == "不适用")
    print("已生成评估骨架：%s" % args.out)
    print("框架：%s %s（%s）" % (fw.id, fw.version, fw.short_name))
    if profile:
        print("profile：%s（%s）" % (profile.get("id"), profile.get("name")))
    print("指标项：%d 项 + 补充检查项 %d 项" % (n_ind, n_sup))
    print("可判「不适用」的项：%d 项" % len(fw.na_eligible_ids()))
    if n_na:
        print("已按 profile 预填「不适用」：%d 项（请逐项复核理由是否成立）" % n_na)
    for w in warnings:
        print("  ! %s" % w)
    print("下一步：按 references/indicators.md 与框架文件逐项填写 judgment 与 evidence。")
    print("  判定五态：符合 / 部分符合 / 不符合 / 待核实 / 不适用")
    print("填写完成后运行：python3 score_readiness.py %s --out report.md --json result.json" % args.out)


if __name__ == "__main__":
    main()
