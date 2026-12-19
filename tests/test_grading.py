# -*- coding: utf-8 -*-
"""阶段二回归测试：阶段一 11 场景 + 阶段二新增行为。"""
import json, os, subprocess, sys

PY = sys.executable
SK = sys.argv[1]
W = sys.argv[2]
SCORE = os.path.join(SK, "scripts", "score_readiness.py")
sys.path.insert(0, os.path.join(SK, "scripts"))
from _stdio import enable_utf8_stdio  # noqa: E402
enable_utf8_stdio()

base = json.load(open(os.path.join(W, "a.json"), encoding="utf-8"))
ALL = [it["id"] for it in base["items"]]

def mk(name, mods, **meta):
    d = json.loads(json.dumps(base))
    by = {it["id"]: it for it in d["items"]}
    for it in d["items"]:
        it["judgment"] = "符合"
        it["evidence"] = "x"
        it["na_reason"] = "" if it["na_reason"] is not None else None
    for k, v in mods.items():
        iid = k if isinstance(k, int) else (int(k) if str(k).isdigit() else str(k))
        by[iid]["judgment"] = v
        if v == "不适用":
            by[iid]["na_reason"] = "测试理由"
    d["meta"].update(meta)
    p = os.path.join(W, name)
    json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    return p

def run(path, extra=None):
    rj = path.replace(".json", ".res.json")
    cmd = [PY, SCORE, path, "--json", rj] + (extra or [])
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if p.returncode != 0:
        return {"ERROR": p.stderr.strip() or p.stdout.strip()}
    return json.load(open(rj, encoding="utf-8"))

results = []
def check(label, cond, detail=""):
    results.append((label, cond, detail))
    print("%s %-52s %s" % ("✓" if cond else "✗", label, detail))

# ---------- 阶段一回归 ----------
# A: 7-11 全不符合, 12 符合 -> AI 任务适配维度无符合项 -> 封顶 L1
r = run(mk("tA.json", {i: "不符合" for i in (7, 8, 9, 10, 11)}))
check("A 维度归属修正仍生效（7-11 全不符合→封顶 L1）",
      r["level"] == 1 and "AI 任务适配就绪度" in r["blocked_dims"],
      "level=%s blocked=%s" % (r["level_name"], r["blocked_dims"]))

# B: 纯文本 6 项不适用 -> 不产生 P1 污染
r = run(mk("tB.json", {i: "不适用" for i in (10, 11, 16, 18, 19, 24)}))
p1_na = [x for x in r["remediation"] if x["id"] in (10, 11, 16, 18, 19, 24)]
check("B 不适用项不进整改清单", not p1_na, "污染项=%d" % len(p1_na))

# C: 合规项判不适用 -> 强制降级
r = run(mk("tC.json", {41: "不适用", 44: "不适用"}))
ids = {d["id"] for d in r["na_downgrades"]}
check("C 合规项判不适用被强制降级", {41, 44} <= ids, "downgrades=%s" % sorted(ids))

# D: 总是适用项判不适用 -> 强制降级
r = run(mk("tD.json", {29: "不适用"}))
check("D 总是适用项判不适用被降级", {29} <= {d["id"] for d in r["na_downgrades"]})

# E: 不适用但无 na_reason -> 降级
d = json.loads(json.dumps(base))
for it in d["items"]:
    it["judgment"] = "符合"; it["evidence"] = "x"
for it in d["items"]:
    if it["id"] == 24:
        it["judgment"] = "不适用"; it["na_reason"] = ""
p = os.path.join(W, "tE.json"); json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
r = run(p)
check("E 无 na_reason 的不适用被降级", {24} <= {x["id"] for x in r["na_downgrades"]})

# G: 43 商用授权不符合 -> 封顶 L2
r = run(mk("tG.json", {43: "不符合"}))
check("G 商用授权不符合→封顶 L2", r["level"] == 2, r["level_name"])

# H: 41 不符合 -> 封顶 L1
r = run(mk("tH.json", {41: "不符合"}))
check("H 来源合法性不符合→封顶 L1", r["level"] == 1, r["level_name"])

# J: 全不符合 -> L0 且为「未启动加工」
r = run(mk("tJ.json", {i: "不符合" for i in ALL}))
check("J 全不符合→L0 未启动加工",
      r["level"] == 0 and r["l0_substatus"]["code"] == "no_processing",
      r["l0_substatus"]["label"])

# K: 锚点全中 L4 + 48 不符合 + 含 PII -> 封顶 L2
r = run(mk("tK.json", {48: "不符合"}, contains_pii=True))
check("K 含PII+48不符合→封顶 L2", r["level"] == 2, r["level_name"])

# ---------- 阶段二新增 ----------
# L: 48 在 contains_pii=false 时可判不适用（缺陷 C）
r = run(mk("tL.json", {48: "不适用"}, contains_pii=False))
check("L 48 在 contains_pii=false 时可豁免（缺陷 C）",
      not r["na_downgrades"] and r["level"] == 4,
      "level=%s downgrades=%d" % (r["level_name"], len(r["na_downgrades"])))

# M: 48 在 contains_pii 未声明时判不适用 -> 降级
r = run(mk("tM.json", {48: "不适用"}))
check("M 48 在 contains_pii 未声明时仍降级",
      {48} <= {x["id"] for x in r["na_downgrades"]})

# N: L0 细分——L1 锚点部分符合 vs 全不符合（缺陷 A/B）
mods = {i: "不符合" for i in ALL}
mods[12] = "部分符合"; mods[29] = "部分符合"
mods["S1"] = "符合"
r = run(mk("tN.json", mods))
check("N L0 细分：已启动加工（缺陷 A/B）",
      r["level"] == 0 and r["l0_substatus"]["code"] == "processing_started",
      r["l0_substatus"]["label"])

# O: pending_upgrade 在否决封顶后保留（遗留 P1）
r = run(mk("tO.json", {48: "不符合"}, contains_pii=True))
pu = r["pending_upgrade"]
check("O 封顶后 pending_upgrade 保留封顶未解除项",
      pu is not None and pu.get("cap_blockers"),
      "level=%s cap_blockers=%d" % (r["level_name"], len(pu.get("cap_blockers") or [])))

# P: 整改清单按等级排序（遗留 P1）
r = run(mk("tP.json", {i: "不符合" for i in ALL}))
rem = r["remediation"]
lvl_seq = [x["unlock_level"] for x in rem if x["unlock_level"] is not None]
ok = lvl_seq == sorted(lvl_seq)
first = rem[0]
check("P 整改清单按解锁等级排序", ok,
      "首项=%s(%s) unlock序列前5=%s" % (first["id"], first["unlock"], lvl_seq[:5]))

# Q: 补充检查项参与 L1 锚点
mods = {i: "不符合" for i in ALL}
for k in (12, 29, "S1", "S2", "S3"):
    mods[k] = "符合"
r = run(mk("tQ.json", mods, contains_pii=False))
check("Q 补充检查项计入 L1 锚点（L1 可达）", r["level"] == 1, r["level_name"])

# Q2: 缺 S2 时 L1 不可达
mods2 = dict(mods); mods2["S2"] = "不符合"
r = run(mk("tQ2.json", mods2, contains_pii=False))
check("Q2 缺 S2 异常值过滤→L1 不可达", r["level"] == 0, r["level_name"])

# R: design 模式
r = run(mk("tR.json", {i: "部分符合" for i in ALL}), ["--mode", "design"])
check("R design 模式输出支撑上限",
      r["assessment_mode"] == "design" and r["status"].startswith("设计态"),
      "%s / %s" % (r["level_name"], r["status"]))

# S: 框架外条目
d = json.loads(json.dumps(base))
for it in d["items"]:
    it["judgment"] = "符合"; it["evidence"] = "x"
d["items"].append({"id": 999, "dimension": "x", "indicator": "框架外",
                   "judgment": "符合", "evidence": "", "note": "", "na_reason": None})
p = os.path.join(W, "tS.json"); json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False)
r = run(p)
check("S 框架外条目被忽略并告警", r["unknown_ids"] == ["999"], "unknown=%s" % r["unknown_ids"])

# T: 旧评估表（int id、无补充项）仍可跑
old = {"meta": {"dataset": "旧表", "assessment_mode": "delivery"},
       "items": [{"id": i, "dimension": "", "indicator": "", "judgment": "符合",
                  "evidence": "x", "note": "", "na_reason": None} for i in range(1, 49) if i != 38]}
p = os.path.join(W, "tT.json"); json.dump(old, open(p, "w", encoding="utf-8"), ensure_ascii=False)
r = run(p)
check("T 旧格式评估表向后兼容",
      "ERROR" not in r and sum(1 for x in r["remediation"] if x["id"] in ("S1", "S2", "S3")) == 3,
      "缺失补充项进整改清单=%d" % sum(1 for x in r["remediation"] if x["id"] in ("S1", "S2", "S3")))

print()
bad = [x for x in results if not x[1]]
print("通过 %d/%d" % (len(results) - len(bad), len(results)))
if bad:
    print("失败：")
    for label, _, detail in bad:
        print("  - %s %s" % (label, detail))
    sys.exit(1)
