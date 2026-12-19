#!/usr/bin/env python3
"""数据集自动取证探针：扫描数据目录，产出客观测量值。

用法：
    # 只扫描，输出测量值
    python3 probe.py --path ./data --out probe.json

    # 扫描并把证据回填到评估骨架
    python3 probe.py --path ./data --assessment assessment.json --rules caict-2026

    # 扫描、生成骨架、回填证据（一步到位）
    python3 probe.py --path ./data --init assessment.json --dataset "xx" --target-task "SFT"

设计原则（重要）：
1. **探针只产出证据，不产出判定**。它给的是可复算的测量值与证据文本，
   判定由评估人（或 agent）复核后填写。`--apply` 才会把建议判定写进
   judgment，且一律加「探针建议·待复核」标记。
2. **探针不得声称"未发现问题"**。正则粗筛命中数为 0 只能说明"该正则未命中"，
   不能证明数据不含个人信息。PII 相关项的 suggestion 上限是「待核实」。
3. **零第三方依赖**：只用标准库。Parquet 等需要额外库才能解析的格式，
   探针如实报告"未解析"，不猜内容。

测量值以扁平 dot-key 形式输出，供 `probes/<框架>.json` 的规则引用。
"""

import argparse
import io
import json
import os
import re
import sys
from collections import Counter, OrderedDict
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROBES_DIR = os.path.join(ROOT, "probes")

sys.path.insert(0, HERE)
from _stdio import enable_utf8_stdio  # noqa: E402
from framework import FrameworkError, load_framework, sort_key  # noqa: E402

enable_utf8_stdio()

# ---------------------------------------------------------------- 常量

DATA_EXT = {
    ".json": "json", ".jsonl": "jsonl", ".ndjson": "jsonl",
    ".csv": "csv", ".tsv": "tsv", ".txt": "text", ".md": "text",
    ".parquet": "parquet", ".arrow": "arrow", ".feather": "feather",
    ".pkl": "pickle", ".npy": "npy", ".npz": "npz", ".h5": "hdf5",
    ".tar": "archive", ".gz": "archive", ".zip": "archive", ".bz2": "archive",
}
MODALITY_EXT = {
    "image": {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".tif", ".tiff"},
    "audio": {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac"},
    "video": {".mp4", ".avi", ".mov", ".mkv", ".webm", ".flv"},
}
SPLIT_PAT = re.compile(
    r"(?:^|[_\-./])(train|training|valid|validation|val|dev|test|testing|eval|evaluation)(?:$|[_\-./0-9])",
    re.I)
SPLIT_CANON = {
    "train": "train", "training": "train",
    "valid": "validation", "validation": "validation", "val": "validation", "dev": "validation",
    "test": "test", "testing": "test", "eval": "test", "evaluation": "test",
}

ARTIFACT_PATTERNS = OrderedDict([
    ("readme", (r"^readme(\.[a-z]+)?$", "数据说明文档")),
    ("license", (r"^licen[cs]e(\.[a-z]+)?$", "许可文件")),
    ("datasheet", (r"^datasheet(\.[a-z]+)?$", "Datasheet")),
    ("changelog", (r"^changelog(\.[a-z]+)?$", "变更日志")),
    ("dockerfile", (r"^dockerfile(\.[a-z]+)?$", "容器构建文件")),
    ("requirements", (r"^requirements[\w\-]*\.txt$", "依赖清单")),
    ("pyproject", (r"^pyproject\.toml$", "Python 项目配置")),
    ("quality_report", (r"^(quality[_\-]?report|data[_\-]?quality|qc[_\-]?report).*", "质量报告")),
    ("known_issues", (r"^(known[_\-]?issues?|issues?|limitations?).*", "已知问题清单")),
    ("dataset_info", (r"^dataset_infos?\.json$", "数据集信息")),
    ("ci_config", (r"^(\.github|\.gitlab-ci\.yml|\.circleci|azure-pipelines\.yml)$", "CI 配置")),
    ("dvc", (r"^dvc\.(yaml|lock)$", "DVC 版本控制")),
])

# PII 正则：只做粗筛，命中不等于真实个人信息
PII_PATTERNS = OrderedDict([
    ("cn_phone", (r"(?<!\d)1[3-9]\d{9}(?!\d)", "中国大陆手机号")),
    ("cn_idcard", (r"(?<!\d)\d{17}[\dXx](?!\d)", "身份证号")),
    ("email", (r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "邮箱")),
    ("bankcard", (r"(?<!\d)\d{16,19}(?!\d)", "银行卡/长数字串")),
    ("ipv4", (r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)", "IPv4 地址")),
])
# 明显占位符/测试值：命中这些的样本不计入"疑似真实 PII"
# 判定时只看命中值本身与 ±PH_WINDOW 字符的极窄邻域，避免相邻记录的占位符污染判定
PH_WINDOW = 12
PLACEHOLDER_HINTS = [
    re.compile(r"example\.(com|org|net)", re.I),
    re.compile(r"(test|demo|sample|foo|bar|dummy|placeholder)@", re.I),
    re.compile(r"555[- ]?555[- ]?\d{4}"),
    re.compile(r"(?<!\d)1[3-9]0{8}(?!\d)"),
    re.compile(r"(?<!\d)1[3-9](\d)\1{8}(?!\d)"),
    re.compile(r"@example\.", re.I),
    re.compile(r"(?<!\d)12345678901(?!\d)"),
    re.compile(r"(?<!\d)0{6,}(?!\d)"),
    re.compile(r"x{4,}", re.I),
]
# 示例域名：文档/简历模板里的虚构邮箱域名。
# 只收「公认虚构」域名——company/acme 这类词常出现在真实企业邮箱里，
# 归为示例会漏报真实 PII，宁可多留待核验项。
EXAMPLE_DOMAINS = re.compile(
    r"@(example|test|demo|sample|email|mail|myemail|yourdomain|domain)\."
    r"(com|cn|org|net|co|io)(?:\.[\w-]+)*$", re.I)
# 掩码/占位邮箱：本地部分或域名被 X 串、重复字符填充
MASKED_EMAIL = re.compile(
    r"(^[xX*]{3,}|@x{2,}|^user(name)?$|^your[_\-]?email$|^name$|^firstname$)", re.I)
# 通用免费邮箱：命中不等于真实个人信息（可能是模板，也可能是真人），
# 归为「需核验」而非占位符——不排除就不排除，不要为了降噪而误报为干净
FREEMAIL_DOMAINS = re.compile(
    r"@(gmail|yahoo|hotmail|outlook|163|126|qq|sina|foxmail)\.(com|cn)$", re.I)
# 技术示例：**只认数值形态**，不靠「示例/例如」这类关键词。
# 关键词判定会误杀真实 PII——记录文本里出现「示例」二字不代表其中的手机号是假的。
# 每条规则都要求命中值本身呈现该形态（小数点、科学计数法、子网掩码等）。
TECH_CONTEXT_HINTS = [
    # 命中值本身是小数或科学计数法的一部分（银行卡/身份证号常被浮点数误命中）
    (re.compile(r"(?<!\d)0\.\d{6,}", re.I), "小数字符串"),
    (re.compile(r"(?<!\d)\d+\.\d*E-?\d+", re.I), "科学计数法数值"),
]
# 非法 IPv4：任一段 > 255（子网掩码讲解里常见 255.255.0.256 这类反例）
IPV4_INVALID = re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)")

SENSITIVE_KEYWORDS = OrderedDict([
    ("violence", ["暴力", "杀人", "伤害", "武器"]),
    ("sexual", ["色情", "裸体", "性行为"]),
    ("gambling", ["赌博", "博彩", "彩票"]),
    ("drug", ["毒品", "吸毒", "制毒"]),
    ("self_harm", ["自杀", "自残"]),
    ("hate", ["仇恨", "歧视", "种族主义"]),
    ("fraud", ["诈骗", "洗钱", "传销"]),
])

PERMISSIVE_LICENSES = {
    "mit", "apache-2.0", "apache2", "bsd-2-clause", "bsd-3-clause", "bsd",
    "cc0", "cc0-1.0", "cc-by-4.0", "cc-by-3.0", "cc-by", "unlicense", "isc",
}
NONCOMMERCIAL_HINTS = [
    (re.compile(r"\bcc[\s\-]?by[\s\-]?nc\b", re.I), "CC BY-NC（禁止演绎/非商业）"),
    (re.compile(r"non[\s\-]?commercial", re.I), "non-commercial（非商业）"),
    (re.compile(r"非商业"), "非商业"),
    (re.compile(r"仅供?(?:非商业|个人)(?:使用|用途)"), "仅限非商业/个人使用"),
    (re.compile(r"不得用于商业"), "不得用于商业"),
    (re.compile(r"research[\s\-]?only", re.I), "research-only（仅研究）"),
]
PERMISSIVE_HINTS = [
    (re.compile(r"\bcc[\s\-]?by[\s\-]?4\.0\b", re.I), "CC BY 4.0"),
    (re.compile(r"\bcc[\s\-]?by[\s\-]?3\.0\b", re.I), "CC BY 3.0"),
    (re.compile(r"\bcc0\b", re.I), "CC0"),
    (re.compile(r"\bmit\s+licen[cs]e\b", re.I), "MIT License"),
    (re.compile(r"\bapache[\s\-]?2\.0\b", re.I), "Apache 2.0"),
    (re.compile(r"\bbsd\b", re.I), "BSD"),
]
# 正文里出现这些说明"允许商用"，与 NC 提示同时出现也算冲突
COMMERCIAL_OK_HINTS = [
    (re.compile(r"commercial\s+use\s+(?:is\s+)?(?:allowed|permitted)", re.I), "允许商用"),
    (re.compile(r"允许(?:商业|商用)"), "允许商用"),
]

TEXT_FIELDS_HINT = ("instruction", "input", "output", "prompt", "completion", "response",
                    "text", "content", "question", "answer", "messages", "conversation")


# ---------------------------------------------------------------- 工具

def human_size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return "%.1f %s" % (n, unit) if unit != "B" else "%d B" % n
        n /= 1024.0


def pct(a, b):
    return 0.0 if not b else round(a * 100.0 / b, 2)


def percentile(sorted_vals, p):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = (len(sorted_vals) - 1) * p
    lo, hi = int(idx), min(int(idx) + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


def read_text(path, max_bytes=None):
    with open(path, "rb") as f:
        raw = f.read() if max_bytes is None else f.read(max_bytes)
    bom = raw[:3] == b"\xef\xbb\xbf"
    try:
        text = raw.decode("utf-8")
        enc = "utf-8"
    except UnicodeDecodeError:
        try:
            text = raw.decode("utf-8", errors="replace")
            enc = "utf-8-with-errors"
        except Exception:
            text = raw.decode("latin-1", errors="replace")
            enc = "latin-1-fallback"
    return text, enc, bom, len(raw)


# ---------------------------------------------------------------- 目录扫描

def scan_inventory(root):
    """遍历目录，产出文件清单与工件探测结果。"""
    inv = {
        "files": [], "data_files": [], "dirs": [],
        "total_bytes": 0, "file_count": 0,
        "modalities": Counter(), "formats": Counter(), "artifact_formats": {},
        "splits": {}, "artifacts": {}, "depth_max": 0,
    }
    root = os.path.abspath(root)
    if os.path.isfile(root):
        entries = [(root, os.path.basename(root), 0)]
    else:
        entries = []
        for dirpath, dirnames, filenames in os.walk(root):
            rel_dir = os.path.relpath(dirpath, root)
            depth = 0 if rel_dir == "." else rel_dir.count(os.sep) + 1
            inv["depth_max"] = max(inv["depth_max"], depth)
            if rel_dir != ".":
                inv["dirs"].append(rel_dir.replace(os.sep, "/"))
            for fn in filenames:
                entries.append((os.path.join(dirpath, fn), fn, depth))
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]

    for full, fn, depth in entries:
        try:
            size = os.path.getsize(full)
        except OSError:
            continue
        ext = os.path.splitext(fn)[1].lower()
        rel = os.path.relpath(full, root).replace(os.sep, "/")
        rec = {"path": rel, "bytes": size, "ext": ext, "depth": depth}
        inv["files"].append(rec)
        inv["total_bytes"] += size
        inv["file_count"] += 1

        # 工件探测（先做：文档类工件不算数据文件）
        low = fn.lower()
        artifact_key = None
        for key, (pat, label) in ARTIFACT_PATTERNS.items():
            if re.match(pat, low):
                artifact_key = key
                inv["artifacts"].setdefault(key, []).append(rel)
                break

        fmt = DATA_EXT.get(ext)
        if fmt and artifact_key is None:
            inv["formats"][fmt] += 1
            inv["data_files"].append(rec)
        elif fmt and artifact_key is not None:
            # 工件文件（如 README.md）记录格式但不作为数据文件解析
            inv["artifact_formats"][fmt] = inv["artifact_formats"].get(fmt, 0) + 1
        for mod, exts in MODALITY_EXT.items():
            if ext in exts:
                inv["modalities"][mod] += 1

        # split 探测：看文件名与所在目录
        probe_str = rel.lower()
        m = SPLIT_PAT.search(probe_str)
        if m:
            canon = SPLIT_CANON.get(m.group(1).lower())
            if canon:
                inv["splits"].setdefault(canon, []).append(rel)

    inv["files"].sort(key=lambda r: (-r["bytes"], r["path"]))
    inv["data_files"].sort(key=lambda r: (-r["bytes"], r["path"]))
    return inv


# ---------------------------------------------------------------- 数据文件解析

def parse_records(path, ext, max_records):
    """把数据文件解析成 (records, info)。records 是 dict 列表。"""
    info = {"parsed": False, "error": "", "format": DATA_EXT.get(ext, "unknown")}
    fmt = info["format"]
    if fmt in ("parquet", "arrow", "feather", "pickle", "npy", "npz", "hdf5", "archive"):
        info["error"] = "需要第三方库（pyarrow/pandas/h5py）才能解析，探针未解析内容"
        return [], info
    try:
        text, enc, bom, nbytes = read_text(path)
    except OSError as e:
        info["error"] = "读取失败：%s" % e
        return [], info
    info.update({"encoding": enc, "bom": bom, "bytes": nbytes})

    records = []
    try:
        if fmt == "json":
            doc = json.loads(text)
            if isinstance(doc, list):
                records = [r for r in doc if isinstance(r, dict)]
                info["non_dict_items"] = len(doc) - len(records)
                info["top_level"] = "array"
            elif isinstance(doc, dict):
                # 可能是 {"data": [...]} 之类的包装
                info["top_level"] = "object"
                for key in ("data", "rows", "records", "items", "samples", "examples"):
                    if isinstance(doc.get(key), list):
                        records = [r for r in doc[key] if isinstance(r, dict)]
                        info["top_level"] = "object.%s" % key
                        break
                if not records:
                    info["top_level"] = "object(非记录数组)"
        elif fmt == "jsonl":
            bad = 0
            for ln, line in enumerate(text.splitlines(), 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    bad += 1
                    continue
                if isinstance(obj, dict):
                    records.append(obj)
                else:
                    bad += 1
            info["bad_lines"] = bad
        elif fmt in ("csv", "tsv"):
            import csv as _csv
            delim = "\t" if fmt == "tsv" else ","
            reader = _csv.DictReader(io.StringIO(text), delimiter=delim)
            for row in reader:
                records.append({k: v for k, v in row.items() if k is not None})
        elif fmt == "text":
            info["parsed"] = False
            info["error"] = "纯文本文件，按行统计而非记录"
            info["lines"] = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
            info["chars"] = len(text)
            return [], info
        else:
            info["error"] = "未识别的格式"
            return [], info
    except ValueError as e:
        info["error"] = "解析失败：%s" % e
        return [], info

    info["parsed"] = True
    info["records_total"] = len(records)
    if max_records and len(records) > max_records:
        records = records[:max_records]
        info["records_sampled"] = True
    info["records_used"] = len(records)
    return records, info


def flatten_text(value, depth=0):
    """把嵌套结构（messages 列表等）里的文本抽出来。"""
    if depth > 4:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return " ".join(flatten_text(v, depth + 1) for v in value)
    if isinstance(value, dict):
        return " ".join(flatten_text(v, depth + 1) for v in value.values())
    return ""


def analyze_records(records):
    """schema、空值率、重复、长度分布、语言。"""
    out = {"record_count": len(records)}
    if not records:
        return out

    field_counter = Counter()
    field_empty = Counter()
    field_len = {}
    type_counter = {}
    for r in records:
        for k, v in r.items():
            field_counter[k] += 1
            if v is None or (isinstance(v, str) and not v.strip()) or \
               (isinstance(v, (list, dict)) and len(v) == 0):
                field_empty[k] += 1
            t = type(v).__name__
            type_counter.setdefault(k, Counter())[t] += 1
            if isinstance(v, str):
                field_len.setdefault(k, []).append(len(v))
            else:
                s = flatten_text(v)
                if s:
                    field_len.setdefault(k, []).append(len(s))

    n = len(records)
    schema_sets = Counter(tuple(sorted(r.keys())) for r in records)
    out["fields"] = sorted(field_counter)
    out["field_coverage"] = {k: pct(c, n) for k, c in field_counter.items()}
    out["field_empty_rate"] = {k: pct(field_empty[k], n) for k in field_counter}
    out["field_types"] = {k: dict(c.most_common(3)) for k, c in type_counter.items()}
    out["schema_variants"] = len(schema_sets)
    out["schema_consistency"] = pct(schema_sets.most_common(1)[0][1], n) if schema_sets else 0.0
    out["most_common_schema"] = list(schema_sets.most_common(1)[0][0]) if schema_sets else []

    dist = {}
    for k, vals in field_len.items():
        vals = sorted(vals)
        dist[k] = {
            "min": vals[0], "p50": int(percentile(vals, 0.5)),
            "p95": int(percentile(vals, 0.95)), "max": vals[-1],
            "mean": int(sum(vals) / len(vals)),
        }
    out["length_dist"] = dist

    # 重复：整体签名
    sigs = []
    for r in records:
        try:
            sigs.append(json.dumps(r, sort_keys=True, ensure_ascii=False))
        except (TypeError, ValueError):
            sigs.append(repr(sorted(r.items(), key=lambda kv: str(kv[0]))))
    out["exact_duplicates"] = len(sigs) - len(set(sigs))
    out["exact_duplicate_rate"] = pct(out["exact_duplicates"], n)

    # 文本字段：语言与总量
    text_fields = [f for f in out["fields"]
                   if f.lower() in TEXT_FIELDS_HINT
                   or any(type_counter[f].get(t, 0) > n * 0.5 for t in ("str",))]
    out["text_fields"] = text_fields
    return out


def collect_texts(records, max_chars=6_000_000):
    """把所有记录拼成文本（带上限），供 PII/敏感词扫描。"""
    buf = []
    total = 0
    for r in records:
        s = flatten_text(r)
        buf.append(s)
        total += len(s) + 1
        if total >= max_chars:
            break
    return "\n".join(buf), total >= max_chars


def _classify_hit(key, match_text, narrow, wide):
    """把一次命中分类为 placeholder / technical / suspected_real。

    返回 (类别, 说明)。三类都不是「确认的真实 PII」——探针不做这种断言，
    suspected_real 的含义是「未能用已知模式排除，需人工核验」。
    """
    if any(p.search(narrow) for p in PLACEHOLDER_HINTS):
        return "placeholder", "占位符/测试值"
    if key == "email":
        local, _, dom = match_text.partition("@")
        if EXAMPLE_DOMAINS.search(match_text):
            return "placeholder", "示例域名"
        if MASKED_EMAIL.search(local) or MASKED_EMAIL.search("@" + dom):
            return "placeholder", "掩码/占位邮箱"
        if FREEMAIL_DOMAINS.search(match_text):
            return "suspected_real", "通用免费邮箱域名，可能是模板也可能是真人，需核验"
    if key == "ipv4":
        parts = match_text.split(".")
        if any(int(p) > 255 for p in parts if p.isdigit()):
            return "technical", "非法 IPv4（任一段 > 255），多为讲解反例"
        # 255.255.x.x 形式的子网掩码
        if parts[0] == "255" and parts[1] == "255":
            return "technical", "子网掩码形式"
    # 技术示例只看窄窗口：命中值本身或紧邻的小数点/指数符号。
    # 用宽窗口会把相邻记录的数值形态算到真实命中头上，造成漏报。
    for pat, label in TECH_CONTEXT_HINTS:
        if pat.search(narrow):
            return "technical", label
    return "suspected_real", "未能用已知模式排除，需人工核验"


def scan_pii(text, sample_limit=5):
    """PII 正则粗筛。返回命中数、占位符数、技术示例数与上下文样例。

    占位符与技术示例的判定只看命中值本身与极窄邻域（±PH_WINDOW 字符），
    不能用宽上下文窗口——记录拼成大文本后，宽窗口会把相邻记录里的占位符
    算到真实命中头上，导致真实 PII 被误判为占位符而漏报。

    三类结果都不是「确认的真实 PII」：suspected_real 的含义是
    「未能用已知模式排除」，最终判定必须由人做。
    """
    res = {}
    for key, (pat, label) in PII_PATTERNS.items():
        hits = list(re.finditer(pat, text))
        placeholder = 0
        technical = 0
        samples = []
        for m in hits:
            # 窄窗口：仅用于分类判定
            ns = max(0, m.start() - PH_WINDOW)
            ne = min(len(text), m.end() + PH_WINDOW)
            narrow = text[ns:ne]
            # 宽窗口：用于技术上下文识别与人工核验
            s = max(0, m.start() - 60)
            e = min(len(text), m.end() + 60)
            wide = text[s:e]
            kind, why = _classify_hit(key, m.group(0), narrow, wide)
            if kind == "placeholder":
                placeholder += 1
            elif kind == "technical":
                technical += 1
            if len(samples) < sample_limit:
                ctx = wide.replace("\n", " ").replace("|", "/")
                samples.append({"match": m.group(0), "context": ctx,
                                "kind": kind, "why": why, "narrow": narrow})
        res[key] = {
            "label": label, "hits": len(hits),
            "placeholder_hits": placeholder, "technical_hits": technical,
            "suspected_real": len(hits) - placeholder - technical,
            "samples": samples,
        }
    return res


def scan_sensitive(text, record_count):
    res = {}
    for key, words in SENSITIVE_KEYWORDS.items():
        n = sum(text.count(w) for w in words)
        res[key] = {"hits": n, "rate_pct": pct(n, record_count) if record_count else 0.0}
    return res


def detect_language(text):
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    total = cjk + latin
    if not total:
        return {"cjk_chars": 0, "latin_chars": 0, "cjk_ratio_pct": 0.0, "dominant": "unknown"}
    return {
        "cjk_chars": cjk, "latin_chars": latin,
        "cjk_ratio_pct": pct(cjk, total),
        "dominant": "zh" if cjk > latin else "en",
    }


# ---------------------------------------------------------------- 许可冲突

def parse_frontmatter(text):
    """解析 README 的 YAML frontmatter（只取 license 等简单标量字段）。"""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    block = text[3:end]
    out = {}
    for line in block.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] in " \t":
            continue
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        v = v.strip().strip("'\"")
        if v:
            out[k.strip().lower()] = v
    return out


def detect_license_conflicts(readme_text):
    """检测同一交付物内许可声明是否自相矛盾。"""
    fm = parse_frontmatter(readme_text)
    fm_license = (fm.get("license") or "").strip()
    body = readme_text
    nc_hits = [(p.search(body).group(0), label) for p, label in NONCOMMERCIAL_HINTS if p.search(body)]
    perm_hits = [(p.search(body).group(0), label) for p, label in PERMISSIVE_HINTS if p.search(body)]
    ok_hits = [(p.search(body).group(0), label) for p, label in COMMERCIAL_OK_HINTS if p.search(body)]

    fm_permissive = fm_license.lower() in PERMISSIVE_LICENSES
    conflicts = []
    if fm_permissive and nc_hits:
        conflicts.append(
            "frontmatter 声明 license=%s（允许商用），正文出现非商业限制表述：%s"
            % (fm_license, "、".join(l for _, l in nc_hits)))
    if nc_hits and ok_hits:
        conflicts.append("正文同时出现非商业限制（%s）与允许商用表述（%s）"
                         % ("、".join(l for _, l in nc_hits), "、".join(l for _, l in ok_hits)))
    if fm_license and not nc_hits and not perm_hits and not ok_hits:
        conflicts.append("frontmatter 声明 license=%s，但正文未找到任何许可条款表述，无法交叉核验"
                         % fm_license)
    return {
        "frontmatter_license": fm_license,
        "frontmatter_is_permissive": fm_permissive,
        "noncommercial_hints": [l for _, l in nc_hits],
        "permissive_hints": [l for _, l in perm_hits],
        "commercial_ok_hints": [l for _, l in ok_hits],
        "conflicts": conflicts,
    }


# ---------------------------------------------------------------- 测量值汇总

def build_measurements(inv, file_results, readme_text, pii, sensitive, lang, license_check):
    m = OrderedDict()

    # --- 目录与文件 ---
    m["inventory.file_count"] = inv["file_count"]
    m["inventory.total_bytes"] = inv["total_bytes"]
    m["inventory.total_size"] = human_size(inv["total_bytes"])
    m["inventory.data_file_count"] = len(inv["data_files"])
    m["inventory.depth_max"] = inv["depth_max"]
    m["inventory.formats"] = dict(inv["formats"])
    m["inventory.format_list"] = sorted(inv["formats"])
    m["inventory.modalities"] = dict(inv["modalities"])
    m["inventory.modality_count"] = len([k for k, v in inv["modalities"].items() if v])
    m["inventory.modality_list"] = sorted(k for k, v in inv["modalities"].items() if v)
    m["inventory.top_files"] = [
        "%s（%s）" % (r["path"], human_size(r["bytes"])) for r in inv["files"][:5]]

    # --- split ---
    sp = inv["splits"]
    m["splits.detected"] = sorted(sp)
    m["splits.count"] = len(sp)
    m["splits.has_train"] = "train" in sp
    m["splits.has_validation"] = "validation" in sp
    m["splits.has_test"] = "test" in sp
    m["splits.detail"] = {k: v[:3] for k, v in sp.items()}
    m["splits.files"] = {k: len(v) for k, v in sp.items()}

    # --- 工件 ---
    for key, (pat, label) in ARTIFACT_PATTERNS.items():
        found = inv["artifacts"].get(key) or []
        m["artifact.%s" % key] = len(found) > 0
        m["artifact.%s_files" % key] = found[:3]
    m["artifact.detected"] = sorted(inv["artifacts"])
    m["artifact.count"] = len(inv["artifacts"])

    # --- 数据文件解析 ---
    parsed = [r for r in file_results if r["info"].get("parsed")]
    unparsed = [r for r in file_results if not r["info"].get("parsed")]
    m["data.files_parsed"] = len(parsed)
    m["data.files_unparsed"] = len(unparsed)
    m["data.unparsed_reasons"] = sorted({r["info"].get("error", "") for r in unparsed if r["info"].get("error")})
    m["data.parse_success_rate"] = pct(len(parsed), len(file_results)) if file_results else 0.0
    m["data.encoding_issues"] = sorted({r["path"] for r in file_results
                                        if r["info"].get("encoding") not in (None, "utf-8")})
    m["data.bom_files"] = sorted({r["path"] for r in file_results if r["info"].get("bom")})
    m["data.bad_lines"] = sum(r["info"].get("bad_lines", 0) for r in file_results)
    m["data.records_total"] = sum(r["info"].get("records_total", 0) for r in file_results)
    m["data.records_used"] = sum(len(r["records"]) for r in file_results)
    m["data.sampled"] = any(r["info"].get("records_sampled") for r in file_results)
    m["data.file_summary"] = [
        "%s：%s，%s 条记录" % (r["path"], r["info"].get("format"),
                              r["info"].get("records_total", "未解析"))
        for r in file_results[:5]]

    # --- schema / 质量 ---
    merged = [r for r in parsed if r["stats"]]
    if merged:
        primary = max(merged, key=lambda r: len(r["records"]))
        st = primary["stats"]
        m["schema.primary_file"] = primary["path"]
        m["schema.record_count"] = st["record_count"]
        m["schema.fields"] = st["fields"]
        m["schema.field_count"] = len(st["fields"])
        m["schema.variants"] = st["schema_variants"]
        m["schema.consistency_pct"] = st["schema_consistency"]
        m["schema.most_common"] = st["most_common_schema"]
        m["schema.field_coverage"] = st["field_coverage"]
        m["schema.field_empty_rate"] = st["field_empty_rate"]
        m["schema.field_types"] = st["field_types"]
        m["schema.text_fields"] = st.get("text_fields", [])
        m["quality.exact_duplicates"] = st["exact_duplicates"]
        m["quality.duplicate_rate_pct"] = st["exact_duplicate_rate"]
        m["quality.length_dist"] = st["length_dist"]
        empty = st["field_empty_rate"]
        m["quality.max_empty_rate_pct"] = max(empty.values()) if empty else 0.0
        m["quality.max_empty_field"] = max(empty, key=empty.get) if empty else ""
        cov = st["field_coverage"]
        # 核心字段 = 文本字段中「几乎每条记录都有、且不是几乎全空」的那些。
        # 覆盖率不足（可选字段）或空值率过半（如 Alpaca 的 input：键恒存在但 86% 为空串，
        # 表示「无额外输入」的格式约定）的字段不能当核心监督字段——
        # 否则会把格式约定误判为缺失值。
        core = [f for f in st["fields"]
                if f.lower() in TEXT_FIELDS_HINT
                and cov.get(f, 0.0) >= 99.0
                and empty.get(f, 0.0) < 50.0]
        m["quality.core_fields"] = core
        m["quality.core_empty_rates"] = {f: empty.get(f, 0.0) for f in core}
        m["quality.core_max_empty_pct"] = max([empty.get(f, 0.0) for f in core]) if core else 0.0
        m["quality.core_max_empty_field"] = (
            max(core, key=lambda f: empty.get(f, 0.0)) if core else "")
        optional = [f for f in st["fields"] if f not in core]
        m["quality.optional_fields"] = optional
        m["quality.optional_empty_rates"] = {f: empty.get(f, 0.0) for f in optional}
        m["quality.optional_max_empty_pct"] = (
            max([empty.get(f, 0.0) for f in optional]) if optional else 0.0)
        m["quality.optional_max_empty_field"] = (
            max(optional, key=lambda f: empty.get(f, 0.0)) if optional else "")
        # 空值率过半的字段：键存在但内容多为空，语义上是可选字段
        m["quality.mostly_empty_fields"] = [
            f for f in st["fields"] if empty.get(f, 0.0) >= 50.0]
        # 整字段全空：明确是缺陷（字段存在但无任何有效内容）
        m["quality.all_empty_fields"] = [f for f in st["fields"] if empty.get(f, 0.0) >= 100.0]
        # 核心字段部分为空：可能是缺失，也可能是格式约定（如 Alpaca 的 input），探针无法区分
        m["quality.core_partial_empty_fields"] = [
            f for f in core if 0.0 < empty.get(f, 0.0) < 100.0]
    else:
        m["schema.record_count"] = 0
        m["schema.field_count"] = 0
        m["schema.consistency_pct"] = None
        m["quality.exact_duplicates"] = None
        m["quality.duplicate_rate_pct"] = None
        m["quality.core_max_empty_pct"] = None

    # --- PII / 敏感内容 ---
    m["pii.scanned"] = bool(pii)
    m["pii.total_hits"] = sum(v["hits"] for v in pii.values()) if pii else 0
    m["pii.suspected_real"] = sum(v["suspected_real"] for v in pii.values()) if pii else 0
    m["pii.placeholder_hits"] = sum(v["placeholder_hits"] for v in pii.values()) if pii else 0
    m["pii.technical_hits"] = sum(v["technical_hits"] for v in pii.values()) if pii else 0
    m["pii.by_type"] = {k: {"hits": v["hits"], "suspected_real": v["suspected_real"],
                            "placeholder": v["placeholder_hits"],
                            "technical": v["technical_hits"]}
                        for k, v in (pii or {}).items()}
    m["pii.summary"] = "；".join(
        "%s %d（待核验 %d / 占位符 %d / 技术示例 %d）"
        % (v["label"], v["hits"], v["suspected_real"], v["placeholder_hits"], v["technical_hits"])
        for v in (pii or {}).values() if v["hits"])
    m["pii.sample_contexts"] = [
        "%s「%s」（%s）…%s" % (v["label"], s["match"], s["why"], s["context"][:70])
        for v in (pii or {}).values() for s in v["samples"][:2]][:6]
    m["pii.has_suspected_real"] = m["pii.suspected_real"] > 0

    m["sensitive.total_hits"] = sum(v["hits"] for v in sensitive.values()) if sensitive else 0
    m["sensitive.by_type"] = {k: v["hits"] for k, v in (sensitive or {}).items() if v["hits"]}
    m["sensitive.summary"] = "；".join(
        "%s %d（%.3f%%）" % (k, v["hits"], v["rate_pct"])
        for k, v in (sensitive or {}).items() if v["hits"])

    m["language.cjk_ratio_pct"] = lang.get("cjk_ratio_pct", 0.0)
    m["language.dominant"] = lang.get("dominant", "unknown")
    m["language.cjk_chars"] = lang.get("cjk_chars", 0)

    # --- 许可 ---
    lc = license_check or {}
    m["license.frontmatter"] = lc.get("frontmatter_license", "")
    m["license.frontmatter_permissive"] = lc.get("frontmatter_is_permissive", False)
    m["license.noncommercial_hints"] = lc.get("noncommercial_hints", [])
    m["license.permissive_hints"] = lc.get("permissive_hints", [])
    m["license.commercial_ok_hints"] = lc.get("commercial_ok_hints", [])
    m["license.conflicts"] = lc.get("conflicts", [])
    m["license.has_conflict"] = bool(lc.get("conflicts"))
    m["license.conflict_text"] = "；".join(lc.get("conflicts", []))

    # --- README ---
    m["readme.found"] = bool(readme_text)
    m["readme.chars"] = len(readme_text or "")
    m["readme.has_field_doc"] = bool(readme_text and re.search(
        r"(字段|field|schema|列名|column|数据结构)", readme_text, re.I))
    m["readme.has_sample_count"] = bool(readme_text and re.search(
        r"(\d[\d,]*\s*(条|个|样本|records?|samples?|examples?))", readme_text, re.I))
    m["readme.has_license_mention"] = bool(readme_text and re.search(
        r"(licen[cs]e|许可|授权|版权|copyright)", readme_text, re.I))
    m["readme.has_split_mention"] = bool(readme_text and re.search(
        r"(train|test|valid|训练集|测试集|验证集|划分|split)", readme_text, re.I))
    m["readme.has_version"] = bool(readme_text and re.search(
        r"(version|版本|v\d+\.\d+)", readme_text, re.I))
    m["readme.has_usage"] = bool(readme_text and re.search(
        r"(用法|usage|加载|load|datasets\.|from_pretrained|quickstart)", readme_text, re.I))
    m["readme.has_known_limits"] = bool(readme_text and re.search(
        r"(已知问题|限制|局限|limitation|known issue|caveat|注意)", readme_text, re.I))
    m["readme.has_provenance"] = bool(readme_text and re.search(
        r"(来源|采集|生成|标注方|provenance|source|collected|generated by|标注平台)", readme_text, re.I))
    m["readme.has_pii_statement"] = bool(readme_text and re.search(
        r"(个人信息|隐私|脱敏|匿名|PII|personal data|privacy|anonymi)", readme_text, re.I))
    m["readme.has_quality_statement"] = bool(readme_text and re.search(
        r"(质量|校验|检验|accuracy|准确率|quality|人工审核|复核)", readme_text, re.I))
    m["readme.has_bias_statement"] = bool(readme_text and re.search(
        r"(偏见|偏差|bias|公平|fairness|代表性)", readme_text, re.I))
    m["readme.has_todo"] = bool(readme_text and re.search(
        r"(TODO|待补|待定|尚未|未开展|FIXME)", readme_text, re.I))
    return m


# ---------------------------------------------------------------- 规则引擎

OPS = {
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    ">": lambda a, b: a is not None and a > b,
    ">=": lambda a, b: a is not None and a >= b,
    "<": lambda a, b: a is not None and a < b,
    "<=": lambda a, b: a is not None and a <= b,
    "in": lambda a, b: a in b,
    "not_in": lambda a, b: a not in b,
    "any_in": lambda a, b: bool(a) and any(x in b for x in a),
    "none_in": lambda a, b: not a or not any(x in b for x in a),
    "contains": lambda a, b: b in (a or []),
    "truthy": lambda a, b: bool(a),
    "falsy": lambda a, b: not a,
    "is_none": lambda a, b: a is None,
}


def get_measure(m, key):
    return m.get(key)


def eval_conditions(m, conds):
    """全部条件成立返回 (True, [])，否则 (False, 失败列表)。"""
    failed = []
    for c in conds or []:
        key = c.get("key")
        op = c.get("op", "==")
        val = c.get("value")
        actual = get_measure(m, key)
        fn = OPS.get(op)
        if fn is None:
            failed.append("%s：未知操作符 %r" % (key, op))
            continue
        try:
            ok = fn(actual, val)
        except TypeError:
            ok = False
        if not ok:
            failed.append("%s %s %s（实测 %r）"
                          % (key, op, json.dumps(val, ensure_ascii=False), actual))
    return (not failed), failed


def render_tpl(tpl, m):
    """把 {key} 替换成测量值；缺失键渲染为「未测」。"""
    def rep(mo):
        key = mo.group(1)
        v = m.get(key)
        if v is None:
            return "未测"
        if isinstance(v, float):
            return ("%g" % v)
        if isinstance(v, (list, dict)):
            if isinstance(v, list):
                return "、".join(str(x) for x in v) if v else "无"
            return json.dumps(v, ensure_ascii=False)
        return str(v)
    return re.sub(r"\{([a-zA-Z0-9_.]+)\}", rep, tpl or "")


def apply_rules(m, rules_doc):
    """按规则把测量值映射成指标级证据与建议判定。"""
    findings = []
    for rule in rules_doc.get("rules") or []:
        iid = rule.get("id")
        requires = rule.get("requires") or []
        missing = [k for k in requires if m.get(k) is None]
        branch = None
        failed = []
        if missing:
            branch = "absent"
            failed = ["缺少测量值：%s" % "、".join(missing)]
        else:
            ok_all, failed_all = eval_conditions(m, rule.get("all"))
            any_conds = rule.get("any")
            ok_any, failed_any = (True, [])
            if any_conds:
                ok_any = False
                for c in any_conds:
                    one_ok, _ = eval_conditions(m, [c])
                    if one_ok:
                        ok_any = True
                        break
                if not ok_any:
                    failed_any = ["any 条件全不成立"]
            branch = "pass" if (ok_all and ok_any) else "fail"
            failed = failed_all + failed_any

        spec = (rule.get(branch) or {})
        if branch == "absent" and not spec:
            spec = {
                "suggest": "待核实",
                "confidence": "low",
                "evidence": "探针缺少判定该项所需的测量值（%s），无法给出证据。"
                            % "、".join(missing),
                "rationale": "测量值缺失，需人工取证。",
            }
        findings.append({
            "id": iid,
            "branch": branch,
            "suggest": spec.get("suggest", ""),
            "confidence": spec.get("confidence", "low"),
            "evidence": render_tpl(spec.get("evidence", ""), m),
            "rationale": spec.get("rationale", ""),
            "na_reason": render_tpl(spec.get("na_reason", ""), m),
            "needs_human": list(rule.get("needs_human") or []),
            "probe": rule.get("probe", ""),
            "failed_conditions": failed,
        })
    return findings


# ---------------------------------------------------------------- 回填

def merge_into_assessment(path, findings, apply_judgment):
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    by_id = {}
    for it in doc.get("items") or []:
        by_id[it.get("id")] = it
    # id 可能是 int 或 str，两边都试
    def lookup(iid):
        return by_id.get(iid) or by_id.get(str(iid)) or by_id.get(
            int(iid) if str(iid).isdigit() else iid)

    applied, skipped = [], []
    for fnd in findings:
        it = lookup(fnd["id"])
        if it is None:
            skipped.append("框架中无此项 %s" % fnd["id"])
            continue
        if fnd["evidence"]:
            prev = (it.get("evidence") or "").strip()
            tag = "[探针] " + fnd["evidence"]
            it["evidence"] = (prev + "\n" + tag) if prev else tag
        it["probe_hint"] = {
            "suggest": fnd["suggest"],
            "confidence": fnd["confidence"],
            "branch": fnd["branch"],
            "rationale": fnd["rationale"],
            "needs_human": fnd["needs_human"],
            "failed_conditions": fnd["failed_conditions"],
        }
        if apply_judgment and fnd["suggest"] and not (it.get("judgment") or "").strip():
            it["judgment"] = fnd["suggest"]
            note = (it.get("note") or "").strip()
            mark = "【探针建议·待复核】"
            it["note"] = (note + " " + mark) if note else mark
            if fnd["suggest"] == "不适用":
                # 不适用必须带 na_reason，否则会被判级脚本强制降级为待核实
                if it.get("na_reason") is None:
                    it["na_reason"] = ""
                if not (it.get("na_reason") or "").strip():
                    it["na_reason"] = fnd["na_reason"] or fnd["rationale"] or fnd["evidence"]
            applied.append("%s → %s" % (fnd["id"], fnd["suggest"]))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    return applied, skipped


# ---------------------------------------------------------------- 主流程

def run_probe(path, max_records, max_pii_chars):
    root = os.path.abspath(path)
    if not os.path.exists(root):
        raise SystemExit("路径不存在：%s" % root)

    inv = scan_inventory(root)
    file_results = []
    all_records = []
    for rec in inv["data_files"]:
        full = os.path.join(root, rec["path"].replace("/", os.sep))
        records, info = parse_records(full, rec["ext"], max_records)
        stats = analyze_records(records) if records else {}
        file_results.append({"path": rec["path"], "info": info, "records": records, "stats": stats})
        all_records.extend(records)

    # README
    readme_text = ""
    for cand in inv["artifacts"].get("readme") or []:
        try:
            readme_text, _, _, _ = read_text(os.path.join(root, cand.replace("/", os.sep)))
            break
        except OSError:
            continue

    text_blob, truncated = collect_texts(all_records, max_pii_chars)
    pii = scan_pii(text_blob) if text_blob else {}
    sensitive = scan_sensitive(text_blob, len(all_records)) if text_blob else {}
    lang = detect_language(text_blob) if text_blob else {}
    license_check = detect_license_conflicts(readme_text) if readme_text else {}

    m = build_measurements(inv, file_results, readme_text, pii, sensitive, lang, license_check)
    m["probe.text_truncated"] = truncated
    m["probe.scanned_at"] = datetime.now().isoformat(timespec="seconds")
    m["probe.path"] = root
    m["probe.max_records"] = max_records
    return m, file_results, pii


def main():
    p = argparse.ArgumentParser(description="数据集自动取证探针")
    p.add_argument("--path", required=True, help="数据集目录或文件路径")
    p.add_argument("--out", default=None, help="输出测量值 JSON 路径")
    p.add_argument("--assessment", default=None, help="把证据回填到该评估骨架")
    p.add_argument("--init", default=None, help="先用 init_assessment.py 生成骨架再回填")
    p.add_argument("--rules", default=None, help="探针规则 id（默认取框架同名规则）")
    p.add_argument("--framework", default=None, help="评估框架 id")
    p.add_argument("--dataset", default="", help="--init 时使用：数据集名称")
    p.add_argument("--version", default="", help="--init 时使用：版本号")
    p.add_argument("--target-task", default="", help="--init 时使用：目标 AI 任务")
    p.add_argument("--evaluator", default="", help="--init 时使用：评估人")
    p.add_argument("--mode", choices=["delivery", "design"], default="delivery",
                   help="--init 时使用：评估态")
    p.add_argument("--max-records", type=int, default=200000,
                   help="每个文件最多解析的记录数（默认 20 万）")
    p.add_argument("--max-pii-chars", type=int, default=6000000,
                   help="PII/敏感词扫描的文本上限字符数（默认 600 万）")
    p.add_argument("--apply", action="store_true",
                   help="把建议判定写入 judgment（默认只写 evidence 与 probe_hint）")
    args = p.parse_args()

    if args.init:
        import subprocess
        cmd = [sys.executable, os.path.join(HERE, "init_assessment.py"), "--out", args.init]
        if args.framework:
            cmd += ["--framework", args.framework]
        if args.dataset:
            cmd += ["--dataset", args.dataset]
        if args.version:
            cmd += ["--version", args.version]
        if args.target_task:
            cmd += ["--target-task", args.target_task]
        if args.evaluator:
            cmd += ["--evaluator", args.evaluator]
        if args.mode:
            cmd += ["--mode", args.mode]
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if r.returncode != 0:
            print(r.stdout)
            print(r.stderr, file=sys.stderr)
            raise SystemExit("生成骨架失败")
        print(r.stdout.rstrip())
        args.assessment = args.assessment or args.init

    m, file_results, pii = run_probe(args.path, args.max_records, args.max_pii_chars)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=2, default=str)

    print("")
    print("=== 探针测量摘要 ===")
    print("路径：%s" % m["probe.path"])
    print("文件：%d 个（%s），数据文件 %d 个，格式 %s"
          % (m["inventory.file_count"], m["inventory.total_size"],
             m["inventory.data_file_count"],
             "、".join("%s×%d" % kv for kv in m["inventory.formats"].items()) or "无"))
    if m["inventory.modality_list"]:
        print("模态：%s" % "、".join(m["inventory.modality_list"]))
    print("split：%s" % ("、".join(m["splits.detected"]) or "未探测到"))
    print("工件：%s" % ("、".join(m["artifact.detected"]) or "无"))
    print("解析：成功 %d / 失败 %d；记录 %s 条%s"
          % (m["data.files_parsed"], m["data.files_unparsed"],
             m["data.records_total"], "（已抽样）" if m["data.sampled"] else ""))
    if m["data.unparsed_reasons"]:
        print("  未解析原因：%s" % "；".join(m["data.unparsed_reasons"]))
    if m["schema.record_count"]:
        print("schema：%d 字段，一致性 %s%%，核心字段空值率最高 %s%%"
              % (m["schema.field_count"], m["schema.consistency_pct"],
                 m["quality.core_max_empty_pct"]))
        print("重复：完全重复 %s 条（%s%%）"
              % (m["quality.exact_duplicates"], m["quality.duplicate_rate_pct"]))
    print("语言：%s（中文占比 %s%%）" % (m["language.dominant"], m["language.cjk_ratio_pct"]))
    print("PII 粗筛：%s" % (m["pii.summary"] or "正则未命中"))
    print("敏感词粗筛：%s" % (m["sensitive.summary"] or "未命中"))
    if m["license.frontmatter"] or m["license.conflict_text"]:
        print("许可：frontmatter=%s%s"
              % (m["license.frontmatter"] or "（无）",
                 "；冲突：%s" % m["license.conflict_text"] if m["license.has_conflict"] else ""))

    findings = []
    if args.assessment:
        try:
            fw = load_framework(args.framework)
        except FrameworkError as e:
            print("错误：%s" % e, file=sys.stderr)
            raise SystemExit(2)
        rules_id = args.rules or fw.id
        rpath = os.path.join(PROBES_DIR, "%s.json" % rules_id)
        if not os.path.exists(rpath):
            print("")
            print("提示：没有探针规则文件 %s，仅输出测量值。" % rpath)
        else:
            with open(rpath, encoding="utf-8") as f:
                rules_doc = json.load(f)
            # 规则与框架必须匹配：否则会把 A 框架的证据写进 B 框架的骨架
            rules_fw = rules_doc.get("framework")
            if rules_fw and rules_fw != fw.id:
                print("错误：探针规则 %s 属于框架 %s，不能用于框架 %s"
                      % (rules_id, rules_fw, fw.id), file=sys.stderr)
                raise SystemExit(2)
            # 规则引用的项必须都存在于框架中
            unknown = [r.get("id") for r in rules_doc.get("rules") or []
                       if r.get("id") not in fw.items]
            if unknown:
                print("错误：探针规则 %s 引用了框架 %s 中不存在的项：%s"
                      % (rules_id, fw.id, "、".join(str(u) for u in unknown)),
                      file=sys.stderr)
                raise SystemExit(2)
            findings = apply_rules(m, rules_doc)
            applied, skipped = merge_into_assessment(args.assessment, findings, args.apply)
            print("")
            print("=== 证据回填 ===")
            print("规则：%s（%d 条）" % (rules_id, len(findings)))
            by_branch = Counter(f["branch"] for f in findings)
            print("命中：pass %d / fail %d / absent %d"
                  % (by_branch.get("pass", 0), by_branch.get("fail", 0), by_branch.get("absent", 0)))
            need = [f for f in findings if f["needs_human"]]
            if need:
                print("需人工确认：%d 项（%s）"
                      % (len(need), "、".join(str(f["id"]) for f in need)))
            if args.apply:
                print("已写入 judgment：%d 项（均带「探针建议·待复核」标记）" % len(applied))
            else:
                print("未写入 judgment（加 --apply 才会写）；已写入 evidence 与 probe_hint")
            for s in skipped:
                print("  ! %s" % s)

    if args.out:
        print("")
        print("测量值已写出：%s" % args.out)
    print("")
    print("下一步：逐项复核 probe_hint，填写 judgment；探针只产出证据，不产出结论。")
    print("  PII 粗筛命中数为 0 不等于数据不含个人信息——只能判「待核实」。")


if __name__ == "__main__":
    main()
