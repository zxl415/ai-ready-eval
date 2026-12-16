"""支持 `python -m ai_ready_eval`，与 `ai-ready-eval` 命令等价。"""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
