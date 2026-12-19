# -*- coding: utf-8 -*-
"""探针回归测试：PII 分类纪律、许可冲突检测、框架匹配、判定上限。"""
import json, os, subprocess, sys

SK, W = sys.argv[1], sys.argv[2]
PY = sys.executable
PROBE = os.path.join(SK, "scripts", "probe.py")
sys.path.insert(0, os.path.join(SK, "scripts"))
from _stdio import enable_utf8_stdio  # noqa: E402
enable_utf8_stdio()
from probe import scan_pii, collect_texts, _classify_hit, detect_license_conflicts
results = []

def check(name, cond, detail=""):
    results.append((name, cond, detail))
    print("%s %-54s %s" % ("✓" if cond else "✗", name, detail))

def run(*args):
    return subprocess.run([PY, PROBE] + list(args), capture_output=True, text=True,
                          encoding="utf-8", errors="replace")

def classify(text, key, pat):
    import re
    out = []
    for m in re.finditer(pat, text):
        ns, ne = max(0, m.start()-12), min(len(text), m.end()+12)
        ws, we = max(0, m.start()-60), min(len(text), m.end()+60)
        out.append(_classify_hit(key, m.group(0), text[ns:ne], text[ws:we]))
    return out

PH = r"(?<!\d)1[3-9]\d{9}(?!\d)"
ID = r"(?<!\d)\d{17}[\dXx](?!\d)"
EM = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
BC = r"(?<!\d)\d{16,19}(?!\d)"
IP = r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)"

# V1: 真实 PII 必须待核验（不能被"示例"关键词误杀）
c = classify("联系人张伟，手机 13812345678，邮箱 zhangwei@corp.cn", "cn_phone", PH)
check("V1 真实手机号判待核验", all(k == "suspected_real" for k, _ in c), str(c))

# V2: 占位符必须被识别
c = classify("测试邮箱 john@example.com，电话 555-555-1212", "email", EM)
check("V2 example.com 判占位符", all(k == "placeholder" for k, _ in c), str(c))

# V3: 相邻记录的占位符不能污染真实命中（阶段三修的严重缺陷）
text = "问题 3 手机 13812345678\n问题 4 测试邮箱 john@example.com"
c = classify(text, "cn_phone", PH)
check("V3 窄窗口隔离：相邻占位符不污染真实命中",
      all(k == "suspected_real" for k, _ in c), str(c))

# V4: 宽窗口关键词不再误杀（"示例"二字不使手机号变假）
c = classify("示例：联系人手机 13812345678", "cn_phone", PH)
check("V4 「示例」关键词不误杀真实手机号",
      all(k == "suspected_real" for k, _ in c), str(c))

# V5: company 域名不再被当示例
c = classify("邮箱 zhangwei@company.cn", "email", EM)
check("V5 company.cn 不被误判为示例域名",
      all(k == "suspected_real" for k, _ in c), str(c))

# V6: 浮点数字符串判技术示例
c = classify("每月还款额为 P*0.005598339763962736/(1-(1+0.00559", "bankcard", BC)
check("V6 浮点数字符串判技术示例", all(k == "technical" for k, _ in c), str(c))

# V7: 子网掩码判技术示例
c = classify("有效的子网掩码示例包括：255.255.255.0", "ipv4", IP)
check("V7 子网掩码判技术示例", all(k == "technical" for k, _ in c), str(c))

# V8: 非法 IPv4 判技术示例
c = classify("无效的子网掩码可能包括：255.255.0.256", "ipv4", IP)
check("V8 非法 IPv4（段>255）判技术示例", all(k == "technical" for k, _ in c), str(c))

# V9: 掩码邮箱判占位符
c = classify("邮箱 XXXXXXX@XXX.com", "email", EM)
check("V9 掩码邮箱判占位符", all(k == "placeholder" for k, _ in c), str(c))

# V10: 免费邮箱不排除（宁可待核验）
c = classify("联系邮箱 katiejohnson@gmail.com", "email", EM)
check("V10 免费邮箱判待核验（不排除）",
      all(k == "suspected_real" for k, _ in c), str(c))

# V11: 许可冲突检测
lc = detect_license_conflicts("---\nlicense: cc-by-4.0\n---\n\n本数据集采用 CC BY NC 4.0 许可，仅供非商业使用。")
check("V11 frontmatter 与正文许可冲突被检出",
      lc["has_conflict"] if "has_conflict" in lc else bool(lc["conflicts"]),
      "conflicts=%d" % len(lc["conflicts"]))

lc2 = detect_license_conflicts("---\nlicense: cc-by-4.0\n---\n\n本数据集采用 CC BY 4.0 许可。")
check("V12 一致许可不误报冲突", not lc2["conflicts"], "conflicts=%d" % len(lc2["conflicts"]))

# V13: 规则与框架不匹配必须报错
r = run("--path", os.path.join(W, "good"), "--rules", "fair",
        "--assessment", os.path.join(W, "e2e-good.json"))
check("V13 规则与框架不匹配报错退出", r.returncode == 2 and "不能用于框架" in r.stderr,
      "exit=%d" % r.returncode)

# V14: 文档类工件不算数据文件
r = run("--path", os.path.join(W, "good"), "--out", os.path.join(W, "pg.json"))
m = json.load(open(os.path.join(W, "pg.json"), encoding="utf-8"))
check("V14 README/LICENSE 不计入数据文件",
      m["inventory.data_file_count"] == 3 and m["data.files_parsed"] == 3,
      "data_files=%d parsed=%d" % (m["inventory.data_file_count"], m["data.files_parsed"]))

# V15: split 探测
check("V15 三种 split 全部探测到",
      set(m["splits.detected"]) == {"train", "validation", "test"},
      str(m["splits.detected"]))

# V16: 不适用建议必须带 na_reason（否则被判级脚本降级）
r = run("--path", os.path.join(W, "good"), "--init", os.path.join(W, "v16.json"),
        "--dataset", "t", "--target-task", "SFT", "--apply")
doc = json.load(open(os.path.join(W, "v16.json"), encoding="utf-8"))
na = [it for it in doc["items"] if it.get("judgment") == "不适用"]
check("V16 不适用项均带 na_reason",
      bool(na) and all((it.get("na_reason") or "").strip() for it in na),
      "na=%d 缺理由=%d" % (len(na), sum(1 for it in na if not (it.get("na_reason") or "").strip())))

# V17: --apply 全部带待复核标记
filled = [it for it in doc["items"] if it.get("judgment")]
check("V17 --apply 判定均带待复核标记",
      all("探针建议" in (it.get("note") or "") for it in filled),
      "filled=%d" % len(filled))

# V18: PII 类项判定上限是待核实
by = {str(it["id"]): it for it in doc["items"]}
pii_items = ["45", "48", "S3"]
check("V18 PII/内容安全类项判定上限为待核实",
      all(by[i]["judgment"] == "待核实" for i in pii_items if i in by),
      ", ".join("%s=%s" % (i, by[i]["judgment"]) for i in pii_items if i in by))

ok = sum(1 for _, c, _ in results if c)
print("\n通过 %d/%d" % (ok, len(results)))
sys.exit(0 if ok == len(results) else 1)
