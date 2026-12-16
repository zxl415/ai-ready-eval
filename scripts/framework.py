#!/usr/bin/env python3
"""框架注册表：加载与校验评估框架。

框架文件（`frameworks/*.json`）是指标体系的**唯一事实源**——指标定义、适用性条件、
等级锚点、否决项、补充检查项全部声明在框架里，脚本不再硬编码任何指标编号。
新增评估框架（NIH 七维度、YD/T 6486-2025、FAIR 等）只需新增一个 JSON 文件，
不需要改脚本。

零第三方依赖：框架用 JSON 而非 YAML，保证裸 python3 可跑。

用法（通常由 init_assessment.py / score_readiness.py 调用）：
    from framework import load_framework
    fw = load_framework("caict-2026")
"""

import json
import os
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FRAMEWORKS_DIR = os.path.join(ROOT, "frameworks")
REGISTRY_PATH = os.path.join(FRAMEWORKS_DIR, "registry.json")

DEFAULT_FRAMEWORK = "caict-2026"

# 判定五态 + 未判定
PASS = "符合"
PARTIAL = "部分符合"
FAIL = "不符合"
UNKNOWN = "待核实"
NA = "不适用"
UNJUDGED = "未判定"

JUDGMENTS = (PASS, PARTIAL, FAIL, UNKNOWN, NA)


class FrameworkError(Exception):
    """框架文件缺失、损坏或不自洽。"""


def sort_key(item_id):
    """独立排序键：数字编号在前按数值升序，其余按字典序。

    框架感知的排序请用 Framework.key_of()——它会额外尊重维度声明顺序
    （FAIR 必须按 F→A→I→R 排，字母序会排成 A→F→I→R）。
    """
    if isinstance(item_id, int):
        return (0, item_id, "")
    s = str(item_id)
    if s.isdigit():
        return (0, int(s), "")
    return (1, 0, s)


def normalize_id(raw):
    """assessment.json 里的 id 可能是 int 或 str，统一成 int（数字）或 str（补充项）。"""
    if isinstance(raw, bool):
        raise FrameworkError("指标 id 不能是布尔值：%r" % raw)
    if isinstance(raw, int):
        return raw
    s = str(raw).strip()
    return int(s) if s.isdigit() else s


class Framework(object):
    """一个评估框架的只读视图。"""

    def __init__(self, data, path=None):
        self.data = data
        self.path = path
        self.id = data.get("id") or ""
        self.name = data.get("name") or ""
        self.short_name = data.get("short_name") or self.id
        self.version = data.get("version") or "0.0.0"
        self.source = data.get("source") or {}
        # 原表缺号（如表 3 序号编到 48 但缺 38）：文档里的占位行不算指标
        self.missing_ids = set(normalize_id(x) for x in (data.get("missing_ids") or []))
        self.disclaimer = data.get("disclaimer") or ""

        # 是否判级。官方无分级模型的框架（如 FAIR 15 原则）置 false：
        # 只出维度达标概览与整改清单，不产出等级——硬造等级等于编造口径。
        self.graded = bool(data.get("graded", True))
        self.ungraded_note = data.get("ungraded_note") or ""

        self.levels = OrderedDict()
        for lv in data.get("levels") or []:
            self.levels[int(lv["level"])] = lv

        self.dimensions = list(data.get("dimensions") or [])
        self.dimension_name = OrderedDict(
            (d["id"], d["name"]) for d in self.dimensions)
        # 维度声明顺序：用于 key_of()，让报告按框架自身的体系顺序排列
        self._dim_order = OrderedDict(
            (d["id"], d.get("order", n + 1)) for n, d in enumerate(self.dimensions))

        # 指标与补充检查项合并成统一的 item 表
        self.items = OrderedDict()
        for ind in data.get("indicators") or []:
            iid = normalize_id(ind["id"])
            self.items[iid] = {
                "id": iid,
                "kind": "indicator",
                "dimension": ind.get("dimension") or "",
                "name": ind.get("name") or "",
                "definition": ind.get("definition") or "",
                "evidence_hints": ind.get("evidence_hints") or "",
                "common_pitfalls": ind.get("common_pitfalls") or "",
                "na_eligible": bool(ind.get("na_eligible")),
                "na_condition": ind.get("na_condition") or "",
                "na_requires_meta": ind.get("na_requires_meta"),
                "compliance": bool(ind.get("compliance")),
                "remediation": ind.get("remediation") or "",
            }
        for sup in data.get("supplemental_checks") or []:
            iid = normalize_id(sup["id"])
            if iid in self.items:
                raise FrameworkError("补充检查项 id 与指标冲突：%r" % iid)
            self.items[iid] = {
                "id": iid,
                "kind": "supplemental",
                "dimension": "",
                "name": sup.get("name") or "",
                "definition": sup.get("check") or "",
                "rationale": sup.get("rationale") or "",
                "evidence_hints": sup.get("evidence_hints") or "",
                "common_pitfalls": sup.get("common_pitfalls") or "",
                "na_eligible": bool(sup.get("na_eligible")),
                "na_condition": sup.get("na_condition") or "",
                "na_requires_meta": sup.get("na_requires_meta"),
                "compliance": False,
                "remediation": sup.get("remediation") or "",
                "level": sup.get("level"),
            }

        self.anchors = OrderedDict()
        for lv, ids in (data.get("anchors") or {}).items():
            self.anchors[int(lv)] = [normalize_id(x) for x in ids]

        self.vetoes = list(data.get("vetoes") or [])
        self.rules = dict(data.get("rules") or {})

        raw_actions = data.get("dimension_actions") or {}
        self.dimension_actions = {}
        for key, val in raw_actions.items():
            # 兼容按维度名或按维度 id 两种写法
            self.dimension_actions[key] = val
        for did, dname in self.dimension_name.items():
            if dname in raw_actions and did not in self.dimension_actions:
                self.dimension_actions[did] = raw_actions[dname]

    # ---------- 查询 ----------

    @property
    def max_level(self):
        return max(self.levels) if self.levels else 0

    def key_of(self, item_id):
        """框架感知的排序键：先按维度声明顺序，再按编号。

        维度顺序优先于字母序——FAIR 的 F→A→I→R 是缩略词顺序，
        纯字母序会排成 A→F→I→R，报告读起来与原则体系不对应。
        补充检查项无维度，排在所有指标之后。
        """
        it = self.items.get(item_id)
        if it is None:
            return (2, 999, sort_key(item_id))
        if it["kind"] == "supplemental":
            return (1, 0, sort_key(item_id))
        order = self._dim_order.get(it["dimension"], 999)
        return (0, order, sort_key(item_id))

    def sorted_ids(self):
        return sorted(self.items, key=self.key_of)

    def name_of(self, item_id):
        it = self.items.get(item_id)
        return it["name"] if it else str(item_id)

    def dimension_of(self, item_id):
        it = self.items.get(item_id)
        return it["dimension"] if it else ""

    def label(self, item_id):
        """报告里统一的显示标签：`12 格式规范性` / `S1 缺失值处理`。"""
        return "%s %s" % (item_id, self.name_of(item_id))

    def anchor_levels_of(self, item_id):
        """该 item 是哪些等级的锚点。"""
        return sorted(lv for lv, ids in self.anchors.items() if item_id in ids)

    def is_anchor(self, item_id):
        return any(item_id in ids for ids in self.anchors.values())

    def veto_ids(self):
        out = set()
        for v in self.vetoes:
            out.update(normalize_id(x) for x in v.get("ids") or [])
        return out

    def compliance_ids(self):
        return {i for i, it in self.items.items() if it["compliance"]}

    def na_eligible_ids(self):
        return {i for i, it in self.items.items() if it["na_eligible"]}

    def dimension_items(self, dim_id):
        return [i for i in self.sorted_ids()
                if self.items[i]["kind"] == "indicator"
                and self.items[i]["dimension"] == dim_id]

    def level_name(self, level):
        lv = self.levels.get(level)
        return lv["name"] if lv else "L%d" % level

    def level_boundary(self, level):
        lv = self.levels.get(level)
        return (lv or {}).get("applicable_boundary") or ""

    def level_definition(self, level):
        lv = self.levels.get(level)
        return (lv or {}).get("definition") or ""

    # ---------- 适用性 ----------

    def na_allowed(self, item_id, meta):
        """判断某项能否判「不适用」。返回 (allowed, reason)。

        规则：
        - 框架未声明 na_eligible 的项，总是适用 → 不允许
        - 声明了 na_requires_meta 的项，meta 必须满足该条件 → 否则不允许
        """
        it = self.items.get(item_id)
        if not it:
            return False, "框架中不存在该指标"
        if not it["na_eligible"]:
            if it["compliance"]:
                return False, "合规否决项不允许判「不适用」"
            return False, "该指标总是适用，不允许判「不适用」"
        req = it.get("na_requires_meta")
        if req:
            for key, expected in req.items():
                actual = (meta or {}).get(key)
                if actual != expected:
                    return False, ("该指标仅在 meta.%s = %s 时可判「不适用」"
                                   "（当前为 %r）" % (key, json.dumps(expected, ensure_ascii=False), actual))
        return True, ""

    # ---------- 校验 ----------

    def validate(self):
        """框架自洽性检查，返回问题列表（空列表表示通过）。"""
        problems = []
        if not self.id:
            problems.append("缺少 id")
        if not self.items:
            problems.append("缺少 indicators")

        if not self.graded:
            # 不判级框架：不得声明等级、锚点与否决项（否则会输出无来源的等级）
            if self.levels:
                problems.append("graded=false 的框架不应声明 levels")
            if self.anchors:
                problems.append("graded=false 的框架不应声明 anchors")
            if self.vetoes:
                problems.append("graded=false 的框架不应声明 vetoes（否决项依赖等级封顶）")
            if not self.ungraded_note:
                problems.append("graded=false 必须写 ungraded_note 说明为什么不判级")
            for i, it in self.items.items():
                if it.get("level") is not None:
                    problems.append("graded=false 的框架不应给补充检查项 %s 声明 level" % i)
        else:
            if not self.levels:
                problems.append("缺少 levels（若框架官方无分级模型，请置 graded=false 并写 ungraded_note）")

        dim_ids = {d["id"] for d in self.dimensions}
        for i, it in self.items.items():
            if it["kind"] == "indicator" and it["dimension"] not in dim_ids:
                problems.append("指标 %s 的 dimension %r 未在 dimensions 中声明"
                                % (i, it["dimension"]))
            if it["na_eligible"] and not it["na_condition"]:
                problems.append("指标 %s 声明 na_eligible 但未写 na_condition" % i)
            if not it["name"]:
                problems.append("指标 %s 缺少 name" % i)
            if not it["definition"]:
                problems.append("指标 %s 缺少 definition（指标定义必须可核验到原文）" % i)
            # 合规锚点禁止无条件豁免：堵死「用不适用绕开合规门禁」的路径
            if it["compliance"] and it["na_eligible"] and not it.get("na_requires_meta"):
                problems.append(
                    "指标 %s 是合规项且允许判不适用，但未声明 na_requires_meta——"
                    "合规项只允许条件豁免，不允许无条件豁免" % i)

        for lv, ids in self.anchors.items():
            if lv not in self.levels:
                problems.append("anchors 引用了未声明的等级 L%d" % lv)
            for i in ids:
                if i not in self.items:
                    problems.append("L%d 锚点引用了不存在的指标 %r" % (lv, i))
        for lv in self.levels:
            if lv > 0 and lv not in self.anchors:
                problems.append("等级 L%d 未声明锚点" % lv)

        # 补充检查项必须参与判定：不是某级锚点就会成为永不生效的死条目
        for i, it in self.items.items():
            if it["kind"] == "supplemental" and self.graded and not self.is_anchor(i):
                problems.append("补充检查项 %s 不是任何等级的锚点，永远不会影响判定" % i)

        for v in self.vetoes:
            for i in v.get("ids") or []:
                if normalize_id(i) not in self.items:
                    problems.append("否决项引用了不存在的指标 %r" % i)
            if "cap" not in v:
                problems.append("否决项缺少 cap：%r" % v)
            elif self.levels and int(v["cap"]) not in self.levels:
                problems.append("否决项 cap=%s 引用了未声明的等级" % v["cap"])

        # 注：不要求 L(n+1) 锚点包含 L(n) 锚点。判定算法是「从 L1 起逐级检查、
        # 首个未达标的等级即止」，连续性由算法保证，锚点只需声明该级的增量要求。
        return problems


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise FrameworkError("找不到框架文件：%s" % path)
    except ValueError as e:
        raise FrameworkError("框架文件不是合法 JSON（%s）：%s" % (path, e))


def load_registry():
    """读取框架注册表。"""
    if not os.path.exists(REGISTRY_PATH):
        raise FrameworkError("缺少框架注册表：%s" % REGISTRY_PATH)
    return _read_json(REGISTRY_PATH)


def list_frameworks():
    """返回注册表里的框架清单。"""
    reg = load_registry()
    return list(reg.get("frameworks") or [])


def resolve_framework_path(framework_id):
    """把框架 id 解析成文件路径；也接受直接给文件路径。"""
    if not framework_id:
        framework_id = DEFAULT_FRAMEWORK
    if os.path.sep in framework_id or framework_id.endswith(".json"):
        return framework_id
    reg = load_registry()
    for entry in reg.get("frameworks") or []:
        if entry.get("id") == framework_id:
            return os.path.join(ROOT, entry["path"])
    known = "、".join(e.get("id", "?") for e in reg.get("frameworks") or [])
    raise FrameworkError("未注册的框架 %r（已注册：%s）" % (framework_id, known or "无"))


def load_framework(framework_id=None, strict=True):
    """加载框架。strict=True 时自洽性问题直接抛错。"""
    path = resolve_framework_path(framework_id)
    fw = Framework(_read_json(path), path=path)
    problems = fw.validate()
    if problems and strict:
        raise FrameworkError("框架 %s 不自洽：\n  - %s"
                             % (fw.id, "\n  - ".join(problems)))
    return fw
