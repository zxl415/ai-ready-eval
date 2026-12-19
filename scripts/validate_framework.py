#!/usr/bin/env python3
"""校验评估框架与 profile 的自洽性。

新增框架或改动框架文件后跑一遍，避免把坏框架发出去。

用法：
    python3 validate_framework.py                      # 校验注册表里所有框架
    python3 validate_framework.py caict-2026           # 校验单个框架
    python3 validate_framework.py --check-docs         # 顺带检查 references/indicators.md 是否与框架漂移
    python3 validate_framework.py path/to/my.json      # 校验未注册的框架文件

退出码：0 = 通过；1 = 有问题；2 = 框架文件读不出来。
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _stdio import enable_utf8_stdio  # noqa: E402
from framework import (  # noqa: E402
    FrameworkError, Framework, load_framework, list_frameworks,
    resolve_framework_path, ROOT, sort_key, normalize_id, _read_json,
)

enable_utf8_stdio()

PROFILES_DIR = os.path.join(ROOT, "profiles")


def check_framework(fw):
    """框架自洽性 + 结构性问题。"""
    problems = list(fw.validate())

    if not fw.disclaimer:
        problems.append("缺少 disclaimer：对外报告必须声明锚点映射非发布口径")
    if not fw.source.get("title"):
        problems.append("source.title 缺失：框架必须可溯源到原始出处")
    if not fw.rules:
        problems.append("缺少 rules")

    # 锚点与适用性的交叉检查
    for lv, ids in fw.anchors.items():
        exemptable = [i for i in ids if fw.items[i]["na_eligible"]]
        ratio_limit = fw.rules.get("max_anchor_exempt_ratio", 0.5)
        if ids and len(exemptable) / len(ids) > ratio_limit:
            problems.append(
                "L%d 锚点中可豁免项占比 %d/%d 超过 max_anchor_exempt_ratio=%s，"
                "该级在理论上不可达" % (lv, len(exemptable), len(ids), ratio_limit))

    # 合规项不应成为「靠豁免就能绕过」的锚点
    for lv, ids in fw.anchors.items():
        for i in ids:
            it = fw.items[i]
            if it["compliance"] and it["na_eligible"] and not it.get("na_requires_meta"):
                problems.append(
                    "L%d 锚点 %s 既是合规项又可无条件豁免，存在绕开合规门禁的路径"
                    % (lv, fw.label(i)))

    # 补充检查项应至少被某级锚点引用，否则是死条目
    for i, it in fw.items.items():
        if it["kind"] == "supplemental" and not fw.anchor_levels_of(i):
            problems.append("补充检查项 %s 未被任何等级锚点引用，是死条目" % fw.label(i))

    # 否决项封顶等级不应高于锚点可达等级
    for v in fw.vetoes:
        cap = int(v.get("cap", 0))
        if cap not in fw.levels:
            problems.append("否决项 cap=%s 不是已声明的等级" % cap)

    return problems


def check_profiles(fw):
    """profile 与框架的一致性。"""
    problems = []
    if not os.path.isdir(PROFILES_DIR):
        return problems
    for fn in sorted(os.listdir(PROFILES_DIR)):
        if not fn.endswith(".json"):
            continue
        path = os.path.join(PROFILES_DIR, fn)
        try:
            pf = _read_json(path)
        except FrameworkError as e:
            problems.append("profile %s 读不出来：%s" % (fn, e))
            continue
        pid = pf.get("id") or fn[:-5]
        if pid != fn[:-5]:
            problems.append("profile %s 的 id（%r）与文件名不一致" % (fn, pid))
        if pf.get("framework") and pf["framework"] != fw.id:
            continue  # 属于别的框架，本框架不校验
        if not pf.get("name"):
            problems.append("profile %s 缺少 name" % pid)
        if not pf.get("applies_when"):
            problems.append("profile %s 缺少 applies_when：必须写明适用边界" % pid)
        for raw_id, reason in (pf.get("na_defaults") or {}).items():
            iid = normalize_id(raw_id)
            if iid not in fw.items:
                problems.append("profile %s 引用了不存在的指标 %r" % (pid, raw_id))
                continue
            if not fw.items[iid]["na_eligible"]:
                problems.append("profile %s 试图把总是适用的 %s 判为不适用"
                                % (pid, fw.label(iid)))
            if not (reason or "").strip():
                problems.append("profile %s 的 %s 不适用理由为空" % (pid, fw.label(iid)))
    return problems


def doc_path_for(fw):
    """框架对应的人读指标文档：优先 indicators-<id>.md，回落 indicators.md。

    indicators.md 历史上只服务 caict-2026；多框架下必须按 id 区分，
    否则第二个框架会被判成「文档缺全部指标」。
    """
    specific = os.path.join(ROOT, "references", "indicators-%s.md" % fw.id)
    if os.path.exists(specific):
        return specific
    return os.path.join(ROOT, "references", "indicators.md")


def check_docs(fw):
    """检查 references/ 下的指标文档是否与框架漂移。"""
    problems = []
    path = doc_path_for(fw)
    if not os.path.exists(path):
        return ["找不到指标文档（%s）；若本框架无需人读文档可忽略，"
                "否则应新增 references/indicators-%s.md"
                % (os.path.relpath(path, ROOT), fw.id)]
    rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
    with open(path, encoding="utf-8") as f:
        md = f.read()

    # 维度小节标题。按框架里的维度名去前缀匹配，不猜哪个括号是编号区间——
    # caict 是「## 1. 场景适配就绪度（1–6）」，FAIR 是「## 1. Findable（可发现）（F1–F4）」，
    # 维度名本身可能含括号，靠正则猜括号归属必然出错。
    headings = []
    for m in re.finditer(r'^## \d+\.\s+(.+?)\s*$', md, re.M):
        headings.append(m.group(1))

    dim_ranges = {}
    for d in fw.dimensions:
        dname = d["name"]
        for h in headings:
            if h == dname or h.startswith(dname + "（") or h.startswith(dname + " ("):
                rest = h[len(dname):].strip()
                dim_ranges[dname] = rest.strip("（）() ")
                break

    # 表格行：数字编号（caict）或字母编号（FAIR 的 F1/A1.2）
    rows = {}
    for m in re.finditer(
            r'^\| ([A-Za-z]*\d+(?:\.\d+)?) \| ([^|]+?) \| ([^|]*?) \| ([^|]*?) \| ([^|]*?) \|$',
            md, re.M):
        raw = m.group(1).strip()
        key = int(raw) if raw.isdigit() else raw
        rows[key] = m.group(2).strip()

    for i, it in fw.items.items():
        if it["kind"] != "indicator":
            continue
        if i not in rows:
            problems.append("指标 %s 在 %s 中缺失" % (fw.label(i), rel))
        elif rows[i] != it["name"]:
            problems.append("指标 %s 名称漂移：框架 %r vs 文档 %r" % (i, it["name"], rows[i]))

    for i in rows:
        if i in fw.missing_ids:
            continue  # 原表缺号的占位行，框架已声明
        if i not in fw.items:
            problems.append("%s 中的指标 %s 未在框架中声明" % (rel, i))

    # 维度归属：文档小节声明的编号应与框架一致
    for d in fw.dimensions:
        ids = fw.dimension_items(d["id"])
        rng = dim_ranges.get(d["name"])
        if rng is None:
            problems.append("%s 缺少维度小节：%s" % (rel, d["name"]))
            continue
        if not rng:
            continue  # 标题无编号区间，跳过归属校验
        # 解析「1–6」「F1、F2、F3、F4」「1–48，缺 38」等写法
        declared = set()
        for part in re.split(r'[、,，]', rng):
            part = part.strip()
            if not part:
                continue
            rngm = re.match(r'^([A-Za-z]*)(\d+)\s*[–\-]\s*([A-Za-z]*)(\d+)$', part)
            if rngm:
                pfx = rngm.group(1) or rngm.group(3)
                lo, hi = int(rngm.group(2)), int(rngm.group(4))
                for n in range(lo, hi + 1):
                    declared.add(int(n) if not pfx else "%s%d" % (pfx, n))
                continue
            single = re.match(r'^([A-Za-z]*)(\d+(?:\.\d+)?)$', part)
            if single:
                raw = single.group(2)
                declared.add(int(raw) if (not single.group(1) and raw.isdigit())
                             else "%s%s" % (single.group(1), raw))
        if not declared:
            continue
        # 框架声明了 missing_ids 的占位编号不算缺失
        expected = {i for i in ids if i not in fw.missing_ids}
        missing = expected - declared
        extra = declared - expected - fw.missing_ids
        if missing:
            problems.append("维度 %s 的指标 %s 未出现在文档小节声明的编号中（%s）"
                            % (d["name"], sorted(missing, key=str), rng))
        if extra:
            problems.append("文档小节 %s 声明了框架中不属于该维度的编号 %s"
                            % (d["name"], sorted(extra, key=str)))

    return problems


def main():
    p = argparse.ArgumentParser(description="校验评估框架与 profile")
    p.add_argument("target", nargs="?", default=None,
                   help="框架 id 或文件路径；省略则校验注册表里所有框架")
    p.add_argument("--check-docs", action="store_true",
                   help="顺带检查 references/indicators.md 是否与框架漂移")
    args = p.parse_args()

    try:
        if args.target:
            targets = [args.target]
        else:
            targets = [e["id"] for e in list_frameworks()]
    except FrameworkError as e:
        print("错误：%s" % e, file=sys.stderr)
        return 2
    if not targets:
        print("错误：注册表里没有框架", file=sys.stderr)
        return 2

    failed = False
    for t in targets:
        try:
            path = resolve_framework_path(t)
            fw = Framework(_read_json(path), path=path)
        except FrameworkError as e:
            print("✗ %s：%s" % (t, e))
            failed = True
            continue

        problems = check_framework(fw)
        problems += check_profiles(fw)
        if args.check_docs:
            problems += check_docs(fw)

        n_ind = sum(1 for x in fw.items.values() if x["kind"] == "indicator")
        n_sup = sum(1 for x in fw.items.values() if x["kind"] == "supplemental")
        head = "%s v%s（指标 %d + 补充 %d，锚点 %d 级，否决 %d 条）" % (
            fw.id, fw.version, n_ind, n_sup, len(fw.anchors), len(fw.vetoes))
        if problems:
            failed = True
            print("✗ %s" % head)
            for pr in problems:
                print("    - %s" % pr)
        else:
            print("✓ %s" % head)

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
