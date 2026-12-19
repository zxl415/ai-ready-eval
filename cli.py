"""ai-ready-eval 命令行入口：单一命令 + 子命令。

子命令只是把参数原样转交给 `scripts/` 下对应的脚本，不重新实现任何逻辑——
脚本形态与 pip 形态因此不会漂移。`scripts/` 目录已由 `__init__.py` 加入 `sys.path`，
所以这里用顶层模块名导入。
"""

import importlib
import sys

from . import __version__
from _stdio import enable_utf8_stdio

enable_utf8_stdio()

# (子命令名, scripts/ 下的模块名, 一句话说明)
COMMANDS = (
    ("probe", "probe", "扫描数据目录，产出测量值与指标级证据（不产出结论）"),
    ("init", "init_assessment", "生成空白评估骨架 JSON"),
    ("score", "score_readiness", "汇总判定，出等级、报告与整改清单"),
    ("validate", "validate_framework", "校验框架与 profile 自洽性、检查文档漂移"),
    ("export-skill", "export_skill", "把 skill 形态整套导出到指定目录"),
)

_HELP = """ai-ready-eval v{ver} — 数据集 AI-Ready 就绪度评估

用法：
  ai-ready-eval <子命令> [参数...]

子命令：
{rows}

示例：
  ai-ready-eval probe --path ./data --init assessment.json
  ai-ready-eval score assessment.json --out report.md --json result.json
  ai-ready-eval validate --check-docs
  ai-ready-eval export-skill ./my-skill

各子命令的参数与脚本形态完全一致，逐个查看：
  ai-ready-eval probe --help

注意：子命令的 --version 指「评估对象（数据集）的版本号」；
      包自身版本请用 ai-ready-eval --version。
"""


def _help_text():
    width = max(len(c[0]) for c in COMMANDS)
    rows = "\n".join(
        "  %-*s  %s" % (width, name, desc) for name, _mod, desc in COMMANDS)
    return _HELP.format(ver=__version__, rows=rows)


def _run(module_name, prog, rest):
    """加载脚本模块并以子命令名义执行它。

    脚本内部用 argparse 读 sys.argv，所以这里替换 argv[0] 让 --help 显示
    `ai-ready-eval <子命令>` 而不是脚本文件名。argparse 的 --help / 参数错误
    会抛 SystemExit，转成返回码交给入口统一处理。
    """
    mod = importlib.import_module(module_name)
    saved = sys.argv
    sys.argv = [prog] + list(rest)
    try:
        rc = mod.main()
    except SystemExit as exc:
        if exc.code is None:
            return 0
        return exc.code if isinstance(exc.code, int) else 1
    finally:
        sys.argv = saved
    return rc if isinstance(rc, int) else 0


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)

    if not args or args[0] in ("-h", "--help", "help"):
        print(_help_text())
        return 0

    # 只有顶层 --version 归本命令处理；子命令自己的 --version 是数据集版本号，
    # 必须原样透传给脚本。
    if args[0] in ("-V", "--version"):
        print(__version__)
        return 0

    name, rest = args[0], args[1:]
    for cmd, module_name, _desc in COMMANDS:
        if cmd == name:
            return _run(module_name, "ai-ready-eval " + cmd, rest)

    print("未知子命令：%s\n" % name, file=sys.stderr)
    print(_help_text(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
