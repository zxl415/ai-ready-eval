# ai-ready-eval

**简体中文** | [English](https://github.com/zxl415/ai-ready-eval/blob/main/README_EN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Zero dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](tests/check_no_deps.py)
[![CI](https://github.com/zxl415/ai-ready-eval/actions/workflows/ci.yml/badge.svg)](https://github.com/zxl415/ai-ready-eval/actions/workflows/ci.yml)

<!-- 上面 CI 徽章里的 zxl415 需换成你的 GitHub 用户名。
     发布到 PyPI 后可再加：
     [![PyPI](https://img.shields.io/pypi/v/ai-ready-eval.svg)](https://pypi.org/project/ai-ready-eval/)
-->

**数据集 AI-Ready 就绪度评估**：自动取证探针 + 可插拔评估框架 + 判级与整改清单。

回答一个问题：**这个数据集能不能直接投入 AI 训练与部署？差在哪？先补什么？**

```bash
# 扫描数据目录 → 生成评估骨架 → 回填证据
python3 scripts/probe.py --path ./data --init assessment.json \
  --dataset "我的数据集" --target-task "指令微调"

# 判级出报告
python3 scripts/score_readiness.py assessment.json --out report.md --json result.json
```

## 跑完得到什么

节选自 [`examples/report.md`](examples/report.md)（120 条合成样本，探针自动跑完、未经人工复核）：

```
## 结论摘要

- 建议等级：L0 原始级（暂定结论）
- L0 细分：已启动加工，未达 L1——L1 基础治理要素中已有 2 项达到符合或部分符合
  （12 格式规范性、29 数据说明文档完备性），说明面向 AI 的加工已启动，不属于指南 L0
  定义的「未进行任何面向 AI 应用的系统化加工处理」；但 L1 锚点未全部达标，仍不判 L1。
- 关键短板：29 数据说明文档完备性（部分符合·L1 锚点）；S1 缺失值处理（证据不足，
  阻断升 L1）；S2 异常值过滤（证据不足，阻断升 L1）
- 证据缺口：40 项
- 距 L1 的差距：锚点缺口 29、S1、S2、S3

## 维度达标概览

| 一级维度       | 适用 | 符合 | 部分符合 | 不符合 | 待核实 |
| -------------- | ---- | ---- | -------- | ------ | ------ |
| 场景适配就绪度 | 6    | 0    | 0        | 0      | 6      |
| 模型交互就绪度 | 9    | 1    | 0        | 0      | 8      |
| 交付可理解就绪度 | 5  | 0    | 2        | 0      | 3      |
| 即时可用就绪度 | 6    | 0    | 0        | 2      | 4      |
| 合规可信就绪度 | 8    | 0    | 0        | 1      | 7      |

各维度为并联关系，不做加权总分。

## 整改清单（按解锁排序）

| 优先级 | 项                     | 问题                       | 解锁         | 整改动作                                   |
| ------ | ---------------------- | -------------------------- | ------------ | ------------------------------------------ |
| P0     | 29 数据说明文档完备性  | 部分符合·L1 锚点           | 升 L1        | 补齐全字段数据字典与采集规范，回溯到采集批次 |
| P0     | S1 缺失值处理          | 证据不足，阻断升 L1        | 升 L1        | 输出各字段缺失率统计与处理规则，留前后样本数对比 |
| P0     | 41 来源合法性          | 证据不足·合规否决项        | 解除潜在封顶 | 逐来源补齐合法授权链条                     |
```

三点值得注意：

- **报告不只给一个等级数字**——同时说明「为什么是这个等级」「离下一级差什么」
  「哪些是证据不足而非没做」。
- **大量「待核实」是设计使然**，不是缺陷：探针只产出证据、不产出结论，
  上例是未经人工复核的初始状态。人工回填 `judgment` 后待核实项才会收敛。
- **整改清单按解锁排序**，不按编号——先「解除封顶」再「升下一级」，
  一个 L0 数据集若按编号排，前几条可能是 L4 锚点，读者不知道先补哪个。

**零第三方依赖**——只用 Python 标准库，裸 `python3` 就能跑。框架与探针规则用 JSON 而非 YAML，
不为了读配置文件引入依赖（skill 会装到各种环境，「装不上」是最常见的失败模式）。

也可以当命令行工具装：`pip install ai-ready-eval` 后用 `ai-ready-eval probe ...`，
子命令参数与脚本完全一致，详见[安装](#安装)。两种形态共用同一份源，不会漂移。

---

## 它和同类工具的区别

先说清楚：**这是设计取向的差异，不是能力高下。** 三者解决的问题不同，
本项目也有明显短板（见下表最后一行）。

| | [AIDRIN](https://aidrin.org/) | [Snowflake AI-Ready Data](https://github.com/Snowflake-Labs/ai-ready-data) | **ai-ready-eval** |
|---|---|---|---|
| 形态 | PyPI 包 + Web + CLI + MCP + Claude Code skill | 开源 agent skill + 平台内 SQL 检查 | Agent skill + 脚本 + PyPI 包 |
| 度量方式 | 七维度量化打分 | 6 因素 62 要求，每项 0–1 打分 | **锚点 + 否决项，不打分** |
| 证据不足时 | 记为低分 | 记为低分 | **不判级，出「暂定」** |
| 交付态 / 设计态 | 不区分 | 不区分 | **双轨，结论不可混用** |
| 修复 | 内置 remediation | agent 引导修复（逐步审批） | 只出整改清单，不改数据 |
| 口径来源 | 学术发表（2024–2025） | 厂商开源标准 | **信通院指南 + FAIR 原文，逐条标注哪些是操作化映射** |
| 数据格式 | CSV / Excel / JSON / Parquet / HDF5 / Zarr / ROOT | 数仓内 schema / table / column | JSON / JSONL / CSV / TSV / text |
| **本项目短板** | — | — | **不支持二进制格式（探针如实报「未解析」）；不做 remediation；无 Web UI** |

> 上表据三者公开文档核验于 2026-12-16。竞品在持续演进，若有出入请提 issue 修正。

三条与上述两者**取向不同**的选择：

1. **锚点 + 否决项替代打分**。信通院指南明确各维度是并联关系，加权总分会掩盖单维度问题——
   一个合规维度拿 0 分、其余拿满分的数据集，加权后仍可能及格。
   AIDRIN 与 Snowflake 都采用连续打分制，这是路线差异，不是它们做错了。
2. **证据不足不判级**。锚点项拿不到证据时只能出「暂定等级」，不得声称已达该级。
   打分制天然要把「没证据」折算成分数，本项目认为「没查」和「没做」不该混为一谈。
3. **交付态与设计态双轨**。评估已交付的数据集实体，和评估尚无交付实体的产品方案，
   是两件事。设计态只能出「支撑上限」，不得写成「数据集达到 Lx」。

---

## 内置框架

### `caict-2026` — 中国信通院《人工智能高质量数据集建设指南（2026 年）》

7 个一级维度 / 47 项指标 + 7 项补充检查项 / L0–L4 五级。**判级。**

原文表 3 序号编到 48 但缺 38，实有 47 项。维度归属严格按原文——
序号 12「格式规范性」属**模型交互就绪度**，不是 AI 任务适配就绪度。

补充检查项 S1–S7 是等级定义明确要求、但表 3 未覆盖的要素（缺失值处理、异常值过滤、
个人标识脱敏、训练/验证/测试分层、已知问题清单、容器化部署、全链路自动化），
与指标同等参与锚点判定。

> **口径边界**：L0–L4 的等级定义与等级总览是信通院发布口径；
> 「指标→等级锚点映射」「补充检查项」与「否决项」是**操作化映射，非信通院发布口径**，
> 报告与对外材料中必须如此标注。指南提出的「一次测评、全国互认」机制仍在建设中，
> 不得宣称评估已获全国互认。

### `fair` — FAIR Guiding Principles（Wilkinson et al. 2016）

4 个维度 / 15 条原则，原文逐条取自 [doi:10.1038/sdata.2016.18](https://doi.org/10.1038/sdata.2016.18)。**不判级。**

FAIR 官方只发布原则，**没有定义任何分级模型**。本框架因此不产出等级——
给这类框架硬造 L0–L4 会让读者误以为存在官方分级口径。输出的是维度达标概览、
维度级短板与整改清单。

FAIR 衡量可发现/可访问/可互操作/可重用性，与「能否直接投入 AI 训练」是两个不同问题。
两者可以同时跑，结论不可互相替代。

### 加一个框架

新增 `frameworks/<id>.json` 并在 `registry.json` 登记，**不改任何代码**。
给它加自动取证只需再加 `probes/<id>.json`。格式规范见 [`frameworks/README.md`](frameworks/README.md)。

```bash
python3 scripts/validate_framework.py --check-docs   # 校验自洽性与文档漂移
```

---

## 自动取证探针

```bash
python3 scripts/probe.py --path ./data --out measurements.json
```

扫描数据目录，产出**客观测量值**：

- 格式解析与 schema 一致性、字段空值率、重复率、长度分布、语言分布
- split 探测（train / validation / test）、12 类工件探测（README、LICENSE、Dockerfile、质量报告、已知问题清单…）
- PII 正则粗筛（5 类模式）、敏感词粗筛（7 类）
- **许可声明交叉核验**：frontmatter / 许可文件 / 正文三处是否自相矛盾

### 三条硬纪律

**1. 探针只产出证据，不产出结论。** 建议判定写入 `probe_hint`，`judgment` 默认留空；
`--apply` 才写入，且一律打「探针建议·待复核」标记。

**2. PII 与内容安全类项的建议上限是「待核实」。**
正则命中数为 0 不能证明数据干净（只覆盖 5 类固定模式，姓名、地址、间接标识符都不在内），
命中数大于 0 也不能证明是真实个人信息。命中分三类：

| 类别 | 含义 |
| --- | --- |
| 待核验 | 未能用已知模式排除，**需人工核验** |
| 占位符 | `john@example.com`、`555-555-1212`、`XXXXXXX@XXX.com` 等 |
| 技术示例 | 子网掩码、浮点数字符串、非法 IPv4 等数值形态 |

技术示例**只认数值形态，不靠「示例/例如」这类关键词**——关键词判定会误杀真实 PII。
宁可多留待核验项，也不能漏报。

**3. 探针对「本目录内未发现」一律给「待核实」。**
产物可能在数据平台、Wiki、CI 里。人工确认目录外确无产物后才判「不符合」。

### 真实数据集实跑

对象：`shibing624/alpaca-zh`（HuggingFace 公开中文指令微调集，48818 条 / 33.5 MB）。

探针检出一处许可声明自相矛盾：

```
frontmatter:  license: cc-by-4.0              ← 允许商用
正文:         "CC BY NC 4.0 (allowing          ← 禁止商用
               only non-commercial use)"
```

**背景**：该矛盾继承自上游 [GPT-4-LLM](https://github.com/Instruction-Tuning-with-GPT-4/GPT-4-LLM)
项目的数据卡，`alpaca-zh` 的 README 自 2023-05 起未再更新（核验于 2026-12-16）。
这类「机器读的 frontmatter 与人读的正文各说各话」在公开数据集里并不罕见——
两者本来就服务不同读者，不一致时不会自动报错。**点名不是为了批评该项目，
而是因为它是探针能独立发现真实问题的可核验实例。**

PII 粗筛 81 次命中，经分类后仅 17 项待核验（占位符 53 / 技术示例 11），
逐条核验均为 `john@example.com`、子网掩码、浮点数字符串等，**无真实个人信息**。

> 该次实跑的完整产出未随仓库提交（含数据集细节）。可复现的示例见
> [`examples/`](examples/)——120 条合成样本 + 完整评估报告。

---

## 工作流

| 步骤 | 做什么 | 命令 |
| --- | --- | --- |
| 0 | 探针扫描 + 取证 | `probe.py --path ./data --init assessment.json` |
| 1 | 建表（可选用 profile 预填不适用项） | `init_assessment.py --profile text-corpus` |
| 2 | 逐项判定（五态） | 人工 / agent 填写 `judgment` + `evidence` |
| 3 | 中试验证 | 基准模型 + 标准化推理任务 + 错误样本归集 |
| 4 | 判级出报告 | `score_readiness.py assessment.json --out report.md` |
| 5 | 校验框架（改框架时） | `validate_framework.py --check-docs` |

### 判定五态

`符合` / `部分符合` / `不符合` / `待核实` / `不适用`

判 `不适用` 只允许用于框架声明 `na_eligible=true` 的项，且必须填 `na_reason`。三条硬约束：

- 总是适用项与合规否决项判 `不适用` → 强制降级为 `待核实`
- 条件豁免项（如 48 匿名化有效性）要求 `meta.contains_pii = false` 才成立，否则强制降级
- `na_reason` 留空 → 强制降级

**不适用不是逃逸口**：合规项只允许条件豁免，不允许无条件豁免（校验器会拒绝这种框架）。

### 场景 profile

`profiles/` 下有 4 个场景基线，预填该场景天然不适用的项，省掉重复判断：

`text-corpus`（纯文本语料库）/ `agent-trajectory`（Agent 轨迹）/ `rag-knowledge`（RAG 知识库）/ `eval-benchmark`（纯评测基准）

预填只是起点，必须逐项复核理由是否成立。

---

## 判级纪律

1. **不做加权总分**——各维度并联，加权会掩盖单维度问题。
2. **判级靠锚点 + 否决项**，不靠平均分；锚点未全中即不达该级。
3. **并联短板显性化**——某维度无任何 `符合` 项则封顶 L1；全判 `不适用` 的维度不参与短板判定。
4. **合规一票否决**（保守档）——来源合法性 `不符合` → 封顶 L1；版权/商用授权/可溯源/偏见/毒化/对抗任一 `不符合` → 封顶 L2；含个人信息且匿名化有效性 `不符合` → 封顶 L2。
5. **证据不足不判级**——锚点必须全部 `符合` 才算达成（`部分符合` 不算命中）。
6. **评估态必须声明**——交付态与设计态结论不可混用；一次运行只出一条评估态结论。
7. **L0 必须细分**——区分「未启动加工」与「已启动加工未达 L1」。指南 L0 的定义是「未进行任何面向 AI 应用的系统化加工处理」，已启动加工的数据集不是那种状态，不能与「完全没做」同级呈现。等级数值不变（不虚高），但报告必须写明细分与「距 L1 的差距」。
8. **整改清单按解锁排序**——先「解除封顶」，再「升到下一级」，再「更高级锚点」，最后「非锚点项」。一个 L0 数据集若按编号排，前几条可能是 L4 锚点，读者不知道先补哪个。
9. **不判级框架不造等级**——官方无分级模型的框架置 `graded=false`。
10. **不编造**——指标数值、检测结论、模型验证结果都必须可复算。

---

## 目录结构

```
ai-ready-eval/
├── SKILL.md                    # skill 入口（Agent Skills 规范）
├── pyproject.toml              # pip 形态打包配置（零依赖声明）
├── __init__.py                 # 包入口：把 scripts/ 加入 sys.path
├── cli.py                      # ai-ready-eval 命令：子命令分发
├── __main__.py                 # python -m ai_ready_eval
├── frameworks/                 # 指标体系唯一事实源
│   ├── registry.json           # 框架清单与默认框架
│   ├── caict-2026.json         # 信通院 2026（判级 L0–L4）
│   ├── fair.json               # FAIR 15 原则（不判级）
│   └── README.md               # 框架文件格式规范
├── probes/                     # 探针规则：测量值 → 指标级证据
│   ├── caict-2026.json         # 25 条规则
│   └── fair.json               # 15 条规则
├── profiles/                   # 场景基线：预填「不适用」项
├── references/                 # 人读文档
│   ├── indicators.md           # 信通院 47 项指标全表
│   ├── indicators-fair.md      # FAIR 15 原则
│   ├── grading.md              # 等级定义、锚点、否决项
│   ├── intake.md               # 取证清单
│   └── report-template.md      # 报告结构与写作口径
├── scripts/
│   ├── framework.py            # 框架加载与校验
│   ├── init_assessment.py      # 生成评估骨架
│   ├── probe.py                # 自动取证探针
│   ├── score_readiness.py      # 判级与报告
│   ├── validate_framework.py   # 框架/profile/文档漂移校验
│   └── export_skill.py         # 导出 skill 形态
└── tests/
    ├── run_tests.py            # 自建测试数据，跑全部回归
    ├── test_grading.py         # 判级回归（19 场景）
    ├── test_fair.py            # FAIR 与不判级模式（13 场景）
    ├── test_probe.py           # 探针纪律（18 场景）
    ├── check_no_deps.py        # 零第三方依赖守卫（覆盖 scripts/、tests/ 与根）
    └── check_skill_spec.py     # SKILL.md frontmatter 规范校验
```

**脚本不硬编码任何指标编号**——指标、锚点、否决项、适用性条件全部从框架文件读取。

---

## 测试

```bash
python3 tests/run_tests.py              # 全部（50 场景）
python3 tests/run_tests.py grading      # 只跑判级回归
```

测试数据全部由脚本合成，不含任何真实数据。

| 套件 | 场景数 | 覆盖 |
| --- | --- | --- |
| `grading` | 19 | 维度归属、不适用机制、合规封顶、L0 细分、整改排序、封顶后升阶指引、旧格式兼容 |
| `fair` | 13 | 不判级模式、15 原则 id、维度短板、不适用降级、违规框架被拒、caict 未被破坏 |
| `probe` | 18 | PII 三类分类、窄窗口隔离、许可冲突检出、框架匹配校验、判定上限纪律 |

---

## 安装

两种形态共用同一份源，按场景选。要求 Python 3.8+，**无其他依赖**。

**pip 形态**——本地命令行：

```bash
pip install ai-ready-eval        # PyPI
# 或从仓库装
pip install .

ai-ready-eval probe --path ./data --init assessment.json
ai-ready-eval score assessment.json --out report.md --json result.json
```

子命令与脚本一一对应：`probe` / `init` / `score` / `validate` / `export-skill`，
参数完全一致，`ai-ready-eval probe --help` 逐个查看。

> 子命令的 `--version` 指**评估对象（数据集）的版本号**，不是包版本；
> 包版本用 `ai-ready-eval --version`。

**skill 形态**——Agent 平台，把整个目录放进 skills 目录即可（`SKILL.md` 遵循
[Agent Skills 规范](https://agentskills.io/specification)，frontmatter 只含 `name` 与 `description`）。

```bash
# skills.sh 生态：CLI 自动识别本机 agent 并装到对应目录
npx skills add <owner>/ai-ready-eval

# 或从 pip 包一键导出
ai-ready-eval export-skill ./ai-ready-eval
```

或直接 clone 仓库：

```bash
git clone <repo> && cd ai-ready-eval
python3 scripts/probe.py --help
```

两种形态不会漂移：pip 包只是把仓库原样装进 `site-packages`，`scripts/` 与
`frameworks/` 保持兄弟目录，脚本里的数据定位逻辑无需区分形态。

---

## 贡献

- **新增框架**：写 `frameworks/<id>.json` + 在 `registry.json` 登记 + 跑 `validate_framework.py --check-docs`
- **新增探针规则**：写 `probes/<id>.json`，规则只产出证据与建议判定，不产出结论
- **新增 profile**：写 `profiles/<id>.json`，预填该场景天然不适用的项

指标定义必须可核验到原文——校验器会拒绝没有 `definition` 的指标。

---

## 许可

MIT，见 [LICENSE](LICENSE)。

## 参考

- 中国信通院《人工智能高质量数据集建设指南（2026 年）》，2026-12 发布
  [PDF](https://www.caict.ac.cn/kxyj/qwfb/ztbg/202612/P020261208387426129978.pdf)
- Wilkinson, M. D. et al. (2016). *The FAIR Guiding Principles for scientific data management
  and stewardship*. Scientific Data 3:160018. [doi:10.1038/sdata.2016.18](https://doi.org/10.1038/sdata.2016.18)
