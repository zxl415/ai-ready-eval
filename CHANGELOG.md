## v1.4.1 — Windows 输出编码与 CI 矩阵

### 修复：Windows 管道下输出中文与 ✓/✗ 直接崩溃

Windows 上 Python 的 stdout 接真控制台时是 UTF-8，但**被重定向到管道或文件时
退化成 locale 代码页（cp1252 / cp936）**。本项目输出大量中文与 `✓` / `✗`，
在 cp1252 下 `print` 直接抛：

```
UnicodeEncodeError: 'charmap' codec can't encode character '\u2713' in position 0
```

这不是逻辑缺陷，但用户看到的是崩溃——CI 的 5 个 Windows job 全部因此失败。

新增 `scripts/_stdio.py`，在每个入口调用一次 `enable_utf8_stdio()`，把
stdout/stderr 重配为 UTF-8。该函数**任何情况下都不抛异常**：没有 `reconfigure`
的流（`io.StringIO`、Python < 3.7）、已关闭或已 detach 的流一律静默跳过——
它只负责让输出别成为失败原因，不改变任何评估逻辑。

不靠 `PYTHONIOENCODING=utf-8` 环境变量，是因为那要求每个用户、每个 CI、
每个 agent 在调用前都记得设变量；skill 会装到各种环境，入口自己兜住更可靠。

同时给跨进程调用补上显式 `encoding="utf-8", errors="replace"`
（`probe.py` 调 `init_assessment.py`、三个测试套件调脚本），避免父进程用
locale 解码子进程的 UTF-8 输出。

### 修复：ubuntu-latest 已无 Python 3.8 / 3.9

`ubuntu-latest` 已推进到 26.04，而 `actions/python-versions` 不提供 26.04 的
3.8 / 3.9 构建，setup-python 直接报
`The version '3.9' with architecture 'x64' was not found for Ubuntu 26.04`。

CI 矩阵用 `exclude` + `include` 把这两格改到 `ubuntu-24.04`，其余版本仍在
最新镜像上验证——矩阵仍是 15 格，覆盖面不变。

### 验证

50 个回归场景、框架校验、SKILL 规范校验、零第三方依赖（扫描范围 16 个文件）、
导出的 skill 脱离 pip 包独立运行、pip 形态 CLI 子命令，全部通过。

## v1.4.0 — PyPI 双形态

### 新增：pip 形态

`pip install ai-ready-eval` 后提供单一命令 + 五个子命令：

| 子命令 | 对应脚本 |
| --- | --- |
| `probe` | `scripts/probe.py` |
| `init` | `scripts/init_assessment.py` |
| `score` | `scripts/score_readiness.py` |
| `validate` | `scripts/validate_framework.py` |
| `export-skill` | `scripts/export_skill.py` |

子命令只把参数原样转交给脚本，不重新实现任何逻辑，两种形态因此不会漂移。

**打包方案（现有脚本零改动）**：`pyproject.toml` 用 `package-dir` 把仓库根映射为包
`ai_ready_eval`，`frameworks/`、`probes/`、`profiles/`、`references/`、`scripts/`、
`SKILL.md`、`LICENSE` 全部用 `package-data` 挂载——**不需要往数据目录塞 `__init__.py`**，
skill 形态的仓库结构保持干净。

包内 `scripts/` 与 `frameworks/` 仍是兄弟目录，所以 `framework.py` 里
`ROOT = dirname(scripts/)` 的数据定位逻辑在两种形态下都成立，无需区分形态。
脚本里的顶层 import（`from framework import ...`）由 `__init__.py` 把 `scripts/`
加入 `sys.path` 解决，同样无需改成相对 import。

### 新增：`export-skill`——双形态的落地点

`ai-ready-eval export-skill ./my-skill` 把 skill 运行所需的 23 个文件整套导出：
`SKILL.md`、`LICENSE`（MIT 要求分发时保留版权与许可声明）、`scripts/`、`frameworks/`、
`probes/`、`profiles/`、`references/`。`examples/`、`tests/`、CI 配置属于仓库工程，不随 skill 分发。

pip 包是唯一事实源，skill 是它的导出物。目标目录非空时拒绝写入，需 `--force`；
`--dry-run` 只列出将复制的文件。

### 修复：`.gitignore` 误伤源文件

`report*.md` 规则不带前导斜杠，会命中任意层级，因此 **`references/report-template.md`
（6.0K，评估报告模板，skill 运行时需要）一直被忽略，从未进入仓库**。已把产出忽略规则
收窄到仓库根（`/report*.md` 等），并补上 `build/`、`dist/`。

### 变更

- `tests/check_no_deps.py` 扫描范围从 `scripts/` + `tests/` 扩到仓库根
  （12 → 15 个文件），pip 形态与 skill 形态守同一条零依赖约束。
- README「安装」改写为两种形态；Python 版本要求从 3.7+ 统一为 **3.8+**
  （与 CI 矩阵、`requires-python` 一致）。
- CI 新增 `package` job：构建 wheel → 安装 → 跑 `validate --check-docs` →
  `export-skill` → 用导出的 skill 独立跑一次校验，并上传 wheel 产物。

---

## v1.3.0 — 自动取证探针 + FAIR 框架

### 新增：自动取证探针（`scripts/probe.py`）

零第三方依赖（只用标准库），扫描数据目录产出客观测量值：

- 格式解析与 schema 一致性、字段空值率、重复率、长度分布、语言分布
- split 探测（train/validation/test）、工件探测（README/LICENSE/Dockerfile/质量报告/已知问题清单等 12 类）
- PII 正则粗筛（5 类模式）、敏感词粗筛（7 类）
- **许可声明交叉核验**：frontmatter / 许可文件 / 正文三处是否自相矛盾

**三条硬纪律**：

1. 探针只产出证据，不产出结论——建议写入 `probe_hint`，`judgment` 默认留空，
   `--apply` 才写入且一律打「探针建议·待复核」标记。
2. PII 与内容安全类项的建议上限是「待核实」——正则命中数为 0 不能证明数据干净。
3. 探针对「本目录内未发现」一律给「待核实」——产物可能在数据平台、Wiki、CI 里。

探针规则在 `probes/<框架>.json`，与框架解耦：给新框架加自动取证不改代码。

### 新增：FAIR 框架（`frameworks/fair.json`）

4 维度 15 原则，原文逐条取自 Wilkinson et al. 2016（doi:10.1038/sdata.2016.18）。

**FAIR 官方没有分级模型**，故置 `graded: false`——只出维度达标概览、维度级短板与整改清单，
不产出等级。给这类框架硬造 L0–L4 会让读者误以为存在官方分级口径。
校验器会拒绝 `graded=false` 却声明 `levels`/`anchors`/`vetoes` 的框架。

### 修复

- **PII 分类误报**：占位符判定原先用 ±60 字符窗口，记录拼成大文本后，
  相邻记录的占位符会污染真实命中，导致真实 PII 被误判为占位符而**漏报**。
  改为 ±12 字符窄窗口，并把命中分为「待核验 / 占位符 / 技术示例」三类
  （技术示例只认数值形态，不靠「示例」这类关键词——关键词会误杀真实 PII）。
- **核心字段定义**：`input` 这类键恒存在但空值率过半的字段（Alpaca 格式约定）
  原被算作核心字段，会把格式约定误判为缺失值。现在空值率 ≥ 50% 的字段归为可选。
- **排序尊重维度声明顺序**：FAIR 按 F→A→I→R 排，纯字母序会排成 A→F→I→R。
  新增 `Framework.key_of()`。
- **`--check-docs` 多框架支持**：原先硬编码 `references/indicators.md`，
  第二个框架会被判成「文档缺全部指标」。现在按 `indicators-<id>.md` 查找。
  维度小节按框架维度名匹配，不猜括号归属（维度名本身可能含括号）。
- **`init_assessment.py --list`** 不再强制 `--out`。

### 校验器增强

- 合规项禁止无条件豁免（`compliance + na_eligible` 但无 `na_requires_meta` 直接拒绝）
- 指标必须写 `definition`（定义须可核验到原文）
- 否决项 `cap` 必须引用已声明的等级
- 补充检查项必须是某级锚点，否则报死条目

### 验证

50 个回归场景全通过：阶段二 19 + FAIR 13 + 探针 18。
另验证校验器能真正检出 4 类文档漂移（改名、删行、小节编号不符、维度小节缺失），
无漂移时不误报。

真实数据集（shibing624/alpaca-zh，48818 条）实跑：
探针独立检出许可声明自相矛盾（frontmatter `cc-by-4.0` vs 正文 CC BY-NC），
判级结论与人工评估一致（L0 已启动加工）。

---

# Changelog

本文件记录评估口径与脚本行为的变更。**口径变更会影响判级结果**，升级前请读对应条目。

版本号约定：主版本 = 口径变更（判级结果可能变）；次版本 = 能力新增但口径不变；修订号 = 缺陷修复。

## [1.2.0] — 2026-12-16

架构重构 + 修复实跑暴露的 3 个判级缺陷。**判级口径有变更，升级后需复评。**

### 架构：框架注册表（单一事实源）

指标体系此前散在 3 个 Python 常量 + 1 份 markdown 里，改一处要同步三处，已经因此产生过事实错误。
现在全部收敛到 `frameworks/*.json`：

- `scripts/framework.py` — 框架加载与校验，零第三方依赖（用 JSON 而非 YAML，裸 `python3` 可跑）
- `frameworks/registry.json` — 框架清单与默认框架
- `frameworks/caict-2026.json` — 47 项指标 + 7 项补充检查项 + 锚点 + 否决项 + 适用性条件
- `frameworks/README.md` — 框架文件格式规范与贡献指南
- `scripts/validate_framework.py` — 框架/profile/文档漂移校验
- `profiles/*.json` — 4 个场景基线（纯文本语料库、Agent 轨迹、RAG 知识库、纯评测基准）

脚本不再硬编码任何指标编号。新增评估框架（NIH 七维度、YD/T 6486-2025、FAIR 等）
只需新增一个 JSON 并在 `registry.json` 登记，不需要改代码。

### 修复：L1 锚点漏了原文要求的三个要素（判级错误）

L1 原文要求「已完成基础数据治理，包括**缺失值处理、异常值过滤、格式统一转换、个人标识脱敏**等」。
表 3 的 47 项里，「格式统一转换」对应 12、「基础文档」对应 29，但「缺失值处理」「异常值过滤」
grep 零命中，「个人标识脱敏」只能对上 48——而 48 要求 K-匿名/差分隐私加重识别攻击测试，
语义远重于 L1 的脱敏要求，不能替代。

原 L1 锚点只有 `[12, 29]`。实测后果：一个 4.9 万条、字段集合 100% 一致、核心字段零缺失、
无真实 PII、被广泛用于 SFT 的数据集被判成 L0，与指南 L0「未进行任何面向 AI 应用的
系统化加工处理」的定义明显不符。

修复：新增 7 项**补充检查项**，与指标同等参与锚点判定。

| 编号 | 检查项 | 等级 |
| --- | --- | --- |
| S1 | 缺失值处理 | L1 |
| S2 | 异常值过滤 | L1 |
| S3 | 个人标识脱敏 | L1 |
| S4 | 训练/验证/测试集分层与测试集隔离 | L3 |
| S5 | 已知问题清单 | L3 |
| S6 | 容器化部署方案与镜像预装 | L4 |
| S7 | 全链路自动化与持续进化能力 | L4 |

新锚点：L1 `[12, 29, S1, S2, S3]`、L3 增 `S4, S5`、L4 增 `S6, S7`。

### 修复：L0 不区分「完全没做」与「已启动加工」

判定算法是「L1 锚点未全部达标 → L0」，这会把两类完全不同的数据集压成同一级。
新增 `l0_substatus`：

| code | 标签 | 触发条件 |
| --- | --- | --- |
| `no_processing` | 未启动面向 AI 的系统化加工 | L1 锚点中无任何符合/部分符合项 |
| `processing_started` | 已启动加工，未达 L1 | L1 锚点中至少有一项符合/部分符合 |

**等级数值不变**（L0 仍是 L0，不虚高），只消除信息丢失。报告同时写明
「距下一级的差距」，避免读者只看等级数字下结论。

### 修复：指标 48 对不含 PII 的数据集语义错位

48 要求「采用 K-匿名/L-多样性/差分隐私等匿名化技术，且经重识别攻击测试」。
数据集**不含个人信息**时这个动作没有对象——判「不符合」在语义上是错的
（它并没有"没做"，而是"不需要做"）。v1.1.0 的「41–48 一律不可豁免」迫使它只能判不符合。

修复：48 改为**条件豁免**，`na_requires_meta: {contains_pii: false}`。

- `meta.contains_pii = false` → 可判不适用，否决封顶的 `requires_pii` 保护同步生效
- `contains_pii` 为 `true` 或未核实 → 判不适用仍被强制降级为待核实

不知道有没有个人信息，就不能声称不需要匿名化。41–47 仍一律不可豁免。

### 修复：整改清单不按等级排序

`build_remediation(by_id, level)` 的 `level` 参数此前从未被使用，实测一个 L0 数据集
列出 16 条 P0，其中 10 条是 L3/L4 锚点——读者不知道先补哪个。

修复：每条整改项带 `unlock` 字段（解除封顶 / 升 Lx / —），排序改为
**解除封顶 → 升下一级 → 更高级锚点 → 非锚点**。P0 永远是「补齐就能升一级或解除封顶」的项。

### 修复：否决封顶后 `pending_upgrade` 丢失

实测锚点全中 L4 + 48 不符合 + 含 PII：等级正确降到 L2，但 `pending_upgrade` 为 `None`，
报告没告诉用户「补齐 48 就能回到 L4」。

修复：`pending_upgrade` 按最终等级重算，同时包含锚点缺口与**未解除的封顶项**
（`cap_blockers`）。

### 其他

- `init_assessment.py` 新增 `--profile` / `--framework` / `--list`
- `score_readiness.py` 新增 `--framework`；框架优先取命令行，其次取评估表 `meta.framework`，
  最后退回注册表默认——保证复算口径一致
- 评估表含框架外条目时告警并忽略，不再静默丢弃
- 旧格式评估表（int id、无补充检查项）向后兼容：缺失的补充项按「未判定」进整改清单

## [1.1.0] — 2026-12-16

修复 4 个 P0 缺陷。

### 修复：指标 12 的维度归属与指南原文不符（事实错误）

核对信通院指南 PDF 第 55 页表 3（续 1）：序号 **12「格式规范性」的一级指标是
「模型交互就绪度」**，序号 11 才是「AI 任务适配就绪度」的最后一项。
原实现三处硬编码都把 12 归到了 AI 任务适配。

实测影响：7–11 全部不符合、12 符合、13–20 全部符合 → 脚本判 L4 卓越级；
正确结果是 AI 任务适配维度无任何符合项 → 并联短板封顶 L1。
**一个只做文本分类、完全没有任务映射的数据集被判成了 L4。**

### 新增：第五判定态「不适用」

原四态（符合/部分符合/不符合/待核实）下，纯文本语料库只能把 Agent 轨迹、跨模态对齐
这些天然不适用的项判成「不符合」，污染整改清单，且整维度不适用时会误触发短板封顶。

规则：仅框架声明 `na_eligible` 的项可判不适用；必须填 `na_reason`；不计入维度分母、
不进整改清单；整维度全不适用时不触发短板封顶；锚点豁免强制披露；
单级豁免占比 > 50% 该级不可达。

### 修复：交付态报告里混入设计态结论

`score_readiness.py` 无条件计算 `other` 轨，并在交付态报告里输出
「设计态支撑上限（参考口径）」，违反 SKILL.md 自己写的「两轨结论不可混用」。
现在一次运行只出一条评估态结论，另一轨需 `--mode` 另行运行。

### 修复：frontmatter 含非法字段 `label`

Agent Skills 规范只允许 6 个字段（name/description/license/compatibility/metadata/allowed-tools）。
未知字段在 Claude.ai 上传和 Skills API 上是硬报错不是忽略——原 skill 传不上去。

### 其他

- `init_assessment.py` docstring「48 项」实为 47 项（原表缺 38）
- `weak_at_level` / `exempt_at_level` 由 int 键字典改为列表（JSON 会把 int 键序列化成字符串）
- 合规项证据不足从 P2 提为 P0——原先只有锚点项待核实才 P0，43/48 这类非锚点否决项会掉到 P2
- 报告摘要的锚点豁免计数按指标去重（25 同时属 L3/L4 锚点会重复计数）

## [1.0.0]

初始版本：47 项指标判定、L0–L4 锚点判级、否决项封顶、并联短板、交付态/设计态双轨、
中试验证闭环、整改清单与报告生成。
