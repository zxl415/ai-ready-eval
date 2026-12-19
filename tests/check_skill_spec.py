#!/usr/bin/env python3
"""校验 SKILL.md 符合 Agent Skills 规范。

规范只允许 6 个 frontmatter 字段：name / description / license /
compatibility / metadata / allowed-tools。未知字段在 Claude.ai 上传和
Skills API 上是**硬报错**而非忽略——多写一个字段 skill 就传不上去。
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                os.pardir, "scripts"))
from _stdio import enable_utf8_stdio  # noqa: E402

enable_utf8_stdio()

ALLOWED = {"name", "description", "license", "compatibility",
           "metadata", "allowed-tools"}
MAX_DESC = 1024
MAX_LINES = 500

path = "SKILL.md"
if not os.path.exists(path):
    print("✗ 找不到 %s" % path)
    sys.exit(1)

with open(path, encoding="utf-8") as f:
    s = f.read()

problems = []
if not s.startswith("---"):
    problems.append("缺少 frontmatter（文件必须以 --- 开头）")
else:
    # 用行匹配取 frontmatter，不用 split('---')——正文里的分隔线会把块切碎
    lines_all = s.splitlines()
    end_i = None
    for i in range(1, len(lines_all)):
        if lines_all[i].strip() == "---":
            end_i = i
            break
    if end_i is None:
        problems.append("frontmatter 未闭合")
    else:
        fm = "\n".join(lines_all[1:end_i])
        fields = [l.split(":")[0].strip() for l in fm.splitlines()
                  if l.strip() and not l.startswith((" ", "\t", "#"))]
        bad = [f for f in fields if f not in ALLOWED]
        if bad:
            problems.append("frontmatter 含非法字段 %s（规范只允许 %s）"
                            % (bad, sorted(ALLOWED)))
        m = re.search(r"^name:[ \t]*(.+)$", fm, re.M)
        if not m:
            problems.append("缺少 name")
        else:
            name = m.group(1).strip()
            if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
                problems.append("name %r 不合规（只能小写字母、数字与连字符）" % name)
        m = re.search(r"^description:[ \t]*(.+)$", fm, re.M)
        if not m:
            problems.append("缺少 description")
        else:
            desc = m.group(1).strip()
            if len(desc) > MAX_DESC:
                problems.append("description 超长：%d/%d 字符" % (len(desc), MAX_DESC))
            elif len(desc) < 40:
                problems.append("description 过短（%d 字符）："
                                "应说明何时该用这个 skill" % len(desc))

lines = len(s.splitlines())
if lines > MAX_LINES:
    problems.append("SKILL.md 超长：%d/%d 行（细节应下沉到 references/）"
                    % (lines, MAX_LINES))

if problems:
    print("✗ SKILL.md 不符合规范：")
    for p in problems:
        print("  - %s" % p)
    sys.exit(1)

print("✓ SKILL.md 合规：字段 %s，%d/%d 行" % (fields, lines, MAX_LINES))
