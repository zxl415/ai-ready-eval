# -*- coding: utf-8 -*-
"""FAIR 框架与不判级模式的回归测试。"""
import json, os, subprocess, sys

SK, W = sys.argv[1], sys.argv[2]
PY = sys.executable
INIT = os.path.join(SK, "scripts", "init_assessment.py")
SCORE = os.path.join(SK, "scripts", "score_readiness.py")
sys.path.insert(0, os.path.join(SK, "scripts"))
from _stdio import enable_utf8_stdio  # noqa: E402
enable_utf8_stdio()
results = []

def check(name, cond, detail=""):
    results.append((name, cond, detail))
    print("%s %-52s %s" % ("✓" if cond else "✗", name, detail))

def run(*args):
    return subprocess.run([PY] + list(args), capture_output=True, text=True,
                          encoding="utf-8", errors="replace")

def fresh(name):
    p = os.path.join(W, name)
    r = run(INIT, "--out", p, "--framework", "fair", "--dataset", "t", "--target-task", "SFT")
    assert r.returncode == 0, r.stderr
    return json.load(open(p, encoding="utf-8")), p

def score(path, extra=()):
    rj = path.replace(".json", ".res.json")
    r = run(SCORE, path, "--json", rj, *extra)
    return json.load(open(rj, encoding="utf-8")), r

def setj(doc, mapping, default="符合"):
    for it in doc["items"]:
        it["judgment"] = mapping.get(it["id"], default)
        it["evidence"] = "测试证据"
        if it["judgment"] == "不适用":
            it["na_reason"] = mapping.get("na:%s" % it["id"], "测试理由")

# U1: 骨架结构
doc, p = fresh("f1.json")
check("U1 FAIR 骨架 15 项 / 4 维度", len(doc["items"]) == 15 and len({i["dimension"] for i in doc["items"]}) == 4,
      "items=%d dims=%d" % (len(doc["items"]), len({i["dimension"] for i in doc["items"]})))
ids = [i["id"] for i in doc["items"]]
expect = ["F1","F2","F3","F4","A1","A1.1","A1.2","A2","I1","I2","I3","R1","R1.1","R1.2","R1.3"]
check("U2 15 条原则 id 与原文一致", ids == expect, "ids=%s" % ",".join(ids))

# U3: 全符合 -> 不判级
setj(doc, {})
json.dump(doc, open(p, "w", encoding="utf-8"), ensure_ascii=False)
res, _ = score(p)
check("U3 全符合也不产出等级", res["level"] is None and res["graded"] is False,
      "level=%r graded=%s" % (res["level"], res["graded"]))
check("U4 报告写明不判级原因", "不判级" in res["level_name"] and res.get("level_name") == "不判级",
      "level_name=%s" % res["level_name"])

# U5: 无锚点无否决
doc, p = fresh("f2.json")
setj(doc, {"R1.2": "不符合", "R1.3": "不符合"})
json.dump(doc, open(p, "w", encoding="utf-8"), ensure_ascii=False)
res, _ = score(p)
check("U5 不符合项不触发任何封顶", not res["applied_caps"] and res["level"] is None,
      "caps=%d" % len(res["applied_caps"]))
check("U6 整改清单按判定态排序（不合规→P1）",
      all(r["priority"] in ("P0", "P1", "P2") for r in res["remediation"])
      and any(r["priority"] == "P1" for r in res["remediation"]),
      "P0=%d P1=%d P2=%d" % (sum(1 for r in res["remediation"] if r["priority"] == "P0"),
                              sum(1 for r in res["remediation"] if r["priority"] == "P1"),
                              sum(1 for r in res["remediation"] if r["priority"] == "P2")))

# U7: 维度级短板仍要识别
doc, p = fresh("f3.json")
setj(doc, {i: "不符合" for i in ["F1", "F2", "F3", "F4"]})
json.dump(doc, open(p, "w", encoding="utf-8"), ensure_ascii=False)
res, _ = score(p)
check("U7 整维度全不符合仍识别短板", "Findable（可发现）" in res["blocked_dims"],
      "blocked=%s" % res["blocked_dims"])

# U8: 不适用项处理
doc, p = fresh("f4.json")
setj(doc, {"A1.2": "不适用", "I2": "不适用", "I3": "不适用", "R1.3": "不适用"})
json.dump(doc, open(p, "w", encoding="utf-8"), ensure_ascii=False)
res, _ = score(p)
na = sum(s["na"] for s in res["dimensions"].values())
check("U8 4 项不适用全部生效（框架允许）", na == 4 and not res["na_downgrades"],
      "na=%d downgrades=%d" % (na, len(res["na_downgrades"])))

# U9: 不适用项缺 na_reason 被降级
doc, p = fresh("f5.json")
setj(doc, {"A1.2": "不适用"})
for it in doc["items"]:
    if it["id"] == "A1.2":
        it["na_reason"] = ""
json.dump(doc, open(p, "w", encoding="utf-8"), ensure_ascii=False)
res, _ = score(p)
check("U9 缺 na_reason 被强制降级", len(res["na_downgrades"]) == 1,
      "downgrades=%s" % [d["id"] for d in res["na_downgrades"]])

# U10: 框架校验器拒绝自造等级
r = run(os.path.join(SK, "scripts", "validate_framework.py"))
check("U10 两个框架均通过校验", r.returncode == 0 and "fair" in r.stdout,
      r.stdout.strip().replace("\n", " | ")[:110])

# U11: 违规框架被拒（graded=false 却声明 levels）
import shutil
bad = os.path.join(W, "bad-fair.json")
shutil.copy(os.path.join(SK, "frameworks", "fair.json"), bad)
d = json.load(open(bad, encoding="utf-8"))
d["levels"] = [{"level": 0, "name": "L0"}]
d["anchors"] = {"1": ["F1"]}
json.dump(d, open(bad, "w", encoding="utf-8"), ensure_ascii=False)
sys.path.insert(0, os.path.join(SK, "scripts"))
from framework import Framework
probs = Framework(d).validate()
check("U11 graded=false 却声明等级被拒",
      any("levels" in x for x in probs) and any("anchors" in x for x in probs),
      "problems=%d" % len(probs))

# U12: caict-2026 仍判级（未被破坏）
p2 = os.path.join(W, "a.json")
res2, _ = score(p2)
check("U12 caict-2026 仍正常判级", res2["graded"] is True and res2["level"] is not None,
      "level=%s graded=%s" % (res2["level_name"], res2["graded"]))

# U13: design 模式在不判级框架下不产出"支撑上限"
doc, p = fresh("f6.json")
setj(doc, {})
json.dump(doc, open(p, "w", encoding="utf-8"), ensure_ascii=False)
res, _ = score(p, ("--mode", "design"))
check("U13 design 模式也不产出支撑上限", res["level"] is None and "设计态支撑上限" not in res["status"],
      "status=%s" % res["status"])

ok = sum(1 for _, c, _ in results if c)
print("\n通过 %d/%d" % (ok, len(results)))
sys.exit(0 if ok == len(results) else 1)
