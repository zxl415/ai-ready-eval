"""ai-ready-eval：数据集 AI-Ready 就绪度评估。

两种使用形态共用同一份源：

- **skill 形态**（仓库直用）：`python3 scripts/probe.py ...`，裸 python3 即可，
  零第三方依赖。SKILL.md 描述评估纪律与流程。
- **pip 形态**（本包）：`pip install ai-ready-eval` 后用 `ai-ready-eval <子命令>`。

`scripts/` 里的模块用顶层 import（`from framework import ...`）并自行把所在目录
加入 `sys.path`，这样每个脚本都能被单独直接执行。打包后 `scripts/` 位于包内，
本模块把该目录再次加入 `sys.path`，使两种形态下 `from framework import ...`
都能解析到同一份文件——现有脚本因此无需任何改动。

`frameworks/`、`probes/`、`profiles/`、`references/` 通过 package-data 原样装入包内，
与 `scripts/` 保持兄弟关系，`framework.py` 里 `ROOT = dirname(scripts/)` 的数据定位
逻辑在两种形态下都成立。
"""

import os
import sys

__version__ = "1.4.1"

_SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

__all__ = ["__version__"]
