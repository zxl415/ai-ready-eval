#!/usr/bin/env python3
"""验证 scripts/ 与 tests/ 零第三方依赖（只用标准库）。

这是可移植性的硬约束：skill 会装到各种环境，为了读配置文件或跑测试引入依赖，
会让「装不上」成为最常见的失败模式。

兼容 Python 3.7+：3.10 之前没有 sys.stdlib_module_names，用内置清单兜底。
"""
import ast
import os
import sys

# Python 3.10+ 有权威清单；更早版本用保守白名单
if hasattr(sys, "stdlib_module_names"):
    STDLIB = set(sys.stdlib_module_names)
    SOURCE = "sys.stdlib_module_names"
else:
    STDLIB = {
        "argparse", "ast", "collections", "csv", "datetime", "functools",
        "io", "itertools", "json", "math", "os", "pathlib", "random", "re",
        "shutil", "statistics", "string", "subprocess", "sys", "tempfile",
        "textwrap", "time", "typing", "unicodedata", "uuid", "warnings",
        "importlib", "copy", "hashlib", "base64", "glob", "platform",
    }
    SOURCE = "内置白名单（Python < 3.10）"

# 本仓库内部模块
LOCAL = {"framework", "probe", "validate_framework",
         "init_assessment", "score_readiness",
         "test_grading", "test_fair", "test_probe", "run_tests",
         "check_no_deps"}

problems = []
scanned = 0
for d in ("scripts", "tests"):
    if not os.path.isdir(d):
        continue
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".py"):
            continue
        p = os.path.join(d, fn)
        scanned += 1
        with open(p, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue  # 相对导入是仓库内部
                if node.module:
                    mods = [node.module.split(".")[0]]
            for m in mods:
                if m in LOCAL or m in STDLIB:
                    continue
                problems.append("%s: 第三方依赖 %r" % (p.replace(os.sep, "/"), m))

if scanned == 0:
    print("✗ 没有扫描到任何文件——检查是否在仓库根目录运行")
    sys.exit(1)

if problems:
    print("发现第三方依赖（违反零依赖约束）：")
    for x in problems:
        print("  - %s" % x)
    sys.exit(1)

print("✓ 已扫描 %d 个文件，零第三方依赖（清单来源：%s）" % (scanned, SOURCE))
