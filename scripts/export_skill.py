"""把 skill 形态整套导出到指定目录。

pip 包是唯一事实源，skill 是它的导出物——这样两种形态不会随时间漂移。

导出内容是 skill 运行所需的全部文件：SKILL.md、scripts/、frameworks/、probes/、
profiles/、references/，以及 LICENSE（MIT 要求分发时保留版权与许可声明）。
examples/、tests/、CI 配置属于仓库工程，不随 skill 分发。
"""

import argparse
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

sys.path.insert(0, HERE)
from _stdio import enable_utf8_stdio  # noqa: E402

enable_utf8_stdio()

ITEMS = ("SKILL.md", "LICENSE", "scripts", "frameworks", "probes", "profiles", "references")
SKIP_DIRS = {"__pycache__"}
SKIP_SUFFIX = (".pyc", ".pyo")


def _collect():
    """返回 [(源绝对路径, 相对 ROOT 的路径)]，按相对路径排序。"""
    out = []
    missing = []
    for item in ITEMS:
        src = os.path.join(ROOT, item)
        if os.path.isfile(src):
            out.append((src, item))
        elif os.path.isdir(src):
            for dirpath, dirnames, filenames in os.walk(src):
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
                for fn in filenames:
                    if fn.endswith(SKIP_SUFFIX):
                        continue
                    full = os.path.join(dirpath, fn)
                    out.append((full, os.path.relpath(full, ROOT)))
        else:
            missing.append(item)
    out.sort(key=lambda pair: pair[1])
    return out, missing


def main():
    p = argparse.ArgumentParser(
        description="把 ai-ready-eval 的 skill 形态导出到指定目录")
    p.add_argument("dest", help="目标目录（不存在则创建）")
    p.add_argument("--force", action="store_true",
                   help="目标目录非空时仍写入。只覆盖同名文件，不删除目标里已有的其他文件")
    p.add_argument("--dry-run", action="store_true",
                   help="只列出将复制的文件，不实际写入")
    args = p.parse_args()

    dest = os.path.abspath(args.dest)

    if os.path.exists(dest) and not os.path.isdir(dest):
        print("目标已存在且不是目录：%s" % dest, file=sys.stderr)
        return 2

    if os.path.isdir(dest) and os.listdir(dest) and not args.force and not args.dry_run:
        print("目标目录非空：%s" % dest, file=sys.stderr)
        print("已有内容（前 5 项）：%s" % "、".join(sorted(os.listdir(dest))[:5]),
              file=sys.stderr)
        print("确认要写入请加 --force，或换一个空目录。", file=sys.stderr)
        return 2

    files, missing = _collect()
    if missing:
        print("源不完整，缺少：%s" % "、".join(missing), file=sys.stderr)
        print("这通常说明包安装不完整，请重装 ai-ready-eval。", file=sys.stderr)
        return 1

    if args.dry_run:
        print("将导出 %d 个文件到 %s：" % (len(files), dest))
        for _src, rel in files:
            print("  " + rel)
        return 0

    for src, rel in files:
        target = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(src, target)

    print("已导出 %d 个文件到 %s" % (len(files), dest))
    print()
    print("下一步：")
    print("  cd %s" % dest)
    print("  python3 scripts/probe.py --path <数据目录> --init assessment.json")
    print("  python3 scripts/score_readiness.py assessment.json --out report.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
