#!/usr/bin/env python3
"""测试运行器：自建固定测试数据，跑完全部回归场景。

用法：
    python3 tests/run_tests.py            # 跑全部
    python3 tests/run_tests.py grading    # 只跑判级回归

零第三方依赖，只用标准库。测试数据全部由本脚本合成，不含任何真实数据。
"""

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(HERE)
PY = sys.executable

sys.path.insert(0, os.path.join(SK, "scripts"))
from _stdio import enable_utf8_stdio  # noqa: E402

enable_utf8_stdio()

SUITES = ("grading", "fair", "probe")


def build_good(root):
    """接近达标的数据集：三种 split、工件齐备、许可一致。"""
    good = []
    for i in range(600):
        good.append({
            "id": "s%05d" % i,
            "instruction": "请把下面这句话翻译成英文：第 %d 号测试语句。" % i,
            "input": "" if i % 5 == 0 else "补充上下文 %d" % i,
            "output": "This is test sentence number %d." % i,
        })
    for name, sl in (("train", slice(0, 400)), ("validation", slice(400, 500)),
                     ("test", slice(500, None))):
        d = os.path.join(root, "good", name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "data.json"), "w", encoding="utf-8") as f:
            json.dump(good[sl], f, ensure_ascii=False, indent=2)

    g = os.path.join(root, "good")
    with open(os.path.join(g, "README.md"), "w", encoding="utf-8") as f:
        f.write(
            "---\nlicense: cc-by-4.0\nlanguage: zh\n---\n\n"
            "# 合成测试数据集（good）\n\n"
            "本数据集共 600 条样本，用于指令微调（SFT）。**全部为脚本合成的演示数据。**\n\n"
            "## 字段说明\n\n"
            "| 字段 | 类型 | 说明 |\n| --- | --- | --- |\n"
            "| id | string | 样本唯一标识 |\n"
            "| instruction | string | 任务指令 |\n"
            "| input | string | 可选补充输入 |\n"
            "| output | string | 期望输出 |\n\n"
            "## 划分\n\ntrain 400 / validation 100 / test 100，已做泄漏校验。\n\n"
            "## 加载用法\n\n```python\nfrom datasets import load_dataset\n"
            "ds = load_dataset(\"json\", data_files={\"train\": \"train/data.json\"})\n```\n\n"
            "## 已知问题\n\n- input 约 20% 为空串，表示「无额外输入」，属格式约定。\n\n"
            "## 来源\n\n全部样本由脚本合成，未采集真实用户数据。\n\n"
            "## 质量\n\n已通过格式校验脚本，准确率抽检 100 条全部正确。\n\n"
            "v1.0 版本\n")
    for fn, body in (
        ("LICENSE", "Creative Commons Attribution 4.0 International\n\n"
                    "Commercial use is allowed with attribution.\n"),
        ("CHANGELOG.md", "# Changelog\n\n## v1.0.0\n- 首次发布\n"),
        ("requirements.txt", "datasets==2.19.0\npyarrow==16.0.0\n"),
        ("Dockerfile", "FROM python:3.11-slim\nCOPY . /data\n"),
        ("KNOWN_ISSUES.md", "# 已知问题\n\n- input 空串占比 20%\n"),
        ("quality_report.md", "# 质量报告\n\n格式校验通过率 100%，重复率 0.00%。\n"),
    ):
        with open(os.path.join(g, fn), "w", encoding="utf-8") as f:
            f.write(body)


def build_messy(root):
    """缺陷数据集：无 split、schema 不一致、含重复、含真实与占位 PII、许可冲突。"""
    m = os.path.join(root, "messy")
    os.makedirs(m, exist_ok=True)
    rows = []
    for i in range(300):
        r = {"instruction": "问题 %d" % i, "output": "回答 %d" % i}
        if i % 7 == 0:
            r["extra_field"] = "多余字段"
        if i % 11 == 0:
            r["instruction"] = ""          # 空值
        rows.append(r)
    rows.extend(rows[:25])                  # 完全重复
    # 故意放入的「真实」PII：探针必须判为待核验，不能漏报
    rows[3]["output"] = "联系人张伟，手机 13812345678，邮箱 zhangwei@company.cn"
    # 占位符：探针应识别为占位符
    rows[4]["output"] = "测试邮箱 john@example.com，电话 555-555-1212"
    rows[5]["output"] = "身份证 110101199003071234"
    rows[6]["output"] = "讨论暴力与赌博话题的正常文本"

    with open(os.path.join(m, "data.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)
    with open(os.path.join(m, "broken.jsonl"), "w", encoding="utf-8") as f:
        f.write("\n".join(
            [json.dumps({"text": "行 %d" % i}, ensure_ascii=False) for i in range(20)]
            + ["{这不是合法 JSON", '{"text": "缺右括号"']))
    with open(os.path.join(m, "latin.txt"), "wb") as f:
        f.write("caf\xe9 na\xefve\n".encode("latin-1"))
    # 许可自相矛盾：frontmatter 允许商用，正文禁止商用
    with open(os.path.join(m, "README.md"), "w", encoding="utf-8") as f:
        f.write("---\nlicense: cc-by-4.0\n---\n\n# 合成测试数据集（messy）\n\n"
                "共 325 条样本。**全部为脚本合成的演示数据。**\n\n"
                "本数据集采用 CC BY NC 4.0 许可，仅供非商业使用。\n")


def prepare(workdir):
    build_good(workdir)
    build_messy(workdir)
    # 判级测试需要一个空白骨架；探针测试需要一个已 --apply 的骨架
    subprocess.run([PY, os.path.join(SK, "scripts", "init_assessment.py"),
                    "--out", os.path.join(workdir, "a.json"),
                    "--dataset", "测试集", "--version", "v1", "--target-task", "微调"],
                   check=True, capture_output=True)
    subprocess.run([PY, os.path.join(SK, "scripts", "probe.py"),
                    "--path", os.path.join(workdir, "good"),
                    "--init", os.path.join(workdir, "e2e-good.json"),
                    "--dataset", "good", "--target-task", "SFT", "--apply"],
                   check=True, capture_output=True)


def main():
    want = sys.argv[1:] or list(SUITES)
    bad = [s for s in want if s not in SUITES]
    if bad:
        print("未知测试套件：%s（可用：%s）" % ("、".join(bad), "、".join(SUITES)),
              file=sys.stderr)
        return 2

    workdir = tempfile.mkdtemp(prefix="ai-ready-eval-tests-")
    print("测试工作目录：%s" % workdir)
    prepare(workdir)
    print("")

    failed = []
    for suite in want:
        script = os.path.join(HERE, "test_%s.py" % suite)
        print("=" * 66)
        print("套件：%s" % suite)
        print("=" * 66)
        r = subprocess.run([PY, script, SK, workdir], cwd=workdir)
        if r.returncode != 0:
            failed.append(suite)
        print("")

    if failed:
        print("失败的套件：%s" % "、".join(failed))
        return 1
    print("全部套件通过：%s" % "、".join(want))
    return 0


if __name__ == "__main__":
    sys.exit(main())
