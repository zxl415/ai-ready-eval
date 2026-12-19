#!/usr/bin/env python3
"""把 stdout/stderr 统一到 UTF-8，避免 Windows 管道下输出中文与 ✓/✗ 时炸掉。

## 为什么需要

Windows 上 Python 的 stdout 默认用 locale 代码页编码：接真控制台时是 UTF-8，
但**被重定向到管道或文件时退化成 cp1252 / cp936**。本项目输出大量中文与
`✓` / `✗`，在 cp1252 下 `print` 会直接抛

    UnicodeEncodeError: 'charmap' codec can't encode character '\\u2713'

脚本逻辑本身没问题，是终端编码不支持——但用户看到的是崩溃。

## 做什么

在每个入口调用一次 `enable_utf8_stdio()`，把两个流重配为 UTF-8。
已具备 `reconfigure` 的流才动；被替换成 `io.StringIO` 之类的流、
Python 3.6 及以下（无 `reconfigure`）、已关闭的流一律静默跳过，
**本模块任何情况下都不抛异常**——它只是让输出别成为失败原因。

## 为什么不靠环境变量

`PYTHONIOENCODING=utf-8` 能解决，但要求每个用户、每个 CI、每个 agent
在调用前记得设环境变量。skill 会装到各种环境，靠入口自己兜住更可靠。

零第三方依赖，只用标准库。
"""

import sys

__all__ = ["enable_utf8_stdio"]


def enable_utf8_stdio():
    """把 sys.stdout / sys.stderr 重配为 UTF-8。失败一律静默跳过。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            # io.StringIO、被测试替换的流、Python < 3.7：没有 reconfigure，不动
            continue
        try:
            reconfigure(encoding="utf-8", errors="backslashreplace")
        except (ValueError, OSError, AttributeError):
            # 流已关闭、已被 detach、或底层不支持重配：保持原样
            pass
