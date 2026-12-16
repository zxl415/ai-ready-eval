# 贡献指南

## 快速开始

```bash
git clone <repo> && cd ai-ready-eval
python3 tests/run_tests.py      # 50 个回归场景，应全绿
```

零第三方依赖，只用标准库。不需要 `pip install` 任何东西。

## 三条硬约束

改动前先确认你的修改不会破坏这三条——它们是这个 skill 的可信度基础。

### 1. 脚本不硬编码指标编号

指标、锚点、否决项、适用性条件全部在 `frameworks/*.json`。脚本里出现具体编号
（`12`、`41`、`S1`）就是违规。判断标准：换一个框架，脚本不改一行能不能跑。

### 2. 探针只产出证据，不产出结论

探针给的是测量值与证据文本，判定由人复核后填写。

- 建议判定写入 `probe_hint`，`judgment` 默认留空
- `--apply` 才写入 `judgment`，且必须打「探针建议·待复核」标记
- PII 与内容安全类项的建议上限是 `待核实`——正则既不能证明干净，也不能证明有毒

**特别小心**：任何为了「降低噪音」而扩大排除范围的改动，都可能造成真实 PII 漏报。
判定排除规则时，只认数值形态，不认关键词——「示例」「例如」这类词不能作为排除依据。

### 3. 不判级框架不造等级

官方没有分级模型的框架（如 FAIR）置 `graded: false`，只出维度概览与整改清单。
给这类框架硬造 L0–L4 不是操作化映射，是编造口径。

## 常见贡献

### 新增一个评估框架

1. 读 [`frameworks/README.md`](frameworks/README.md) 的格式规范
2. 写 `frameworks/<id>.json`：
   - 每项指标必须有 `definition`，且**可核验到原文**
   - 锚点只声明该级增量要求，不要求逐级包含（连续性由判定算法保证）
   - 合规项若允许判不适用，必须声明 `na_requires_meta`（只允许条件豁免）
   - 官方无分级模型则置 `graded: false` 并写 `ungraded_note`
3. 在 `frameworks/registry.json` 登记
4. 写 `references/indicators-<id>.md` 人读文档
5. 跑校验：

```bash
python3 scripts/validate_framework.py --check-docs
```

校验器会检查：维度引用、锚点引用、否决项 cap、补充检查项是否成为死条目、
文档与框架是否漂移。

### 新增探针规则

写 `probes/<id>.json`，规则把测量值映射成指标级证据。字段见现有规则文件。

```json
{
  "id": "12",
  "probe": "格式解析与 schema 一致性",
  "requires": ["data.parse_success_rate"],
  "all": [{"key": "data.parse_success_rate", "op": ">=", "value": 100}],
  "pass": {"suggest": "符合", "confidence": "high", "evidence": "…{key}…"},
  "fail": {"suggest": "不符合", "confidence": "medium", "evidence": "…"},
  "needs_human": ["该建议成立前必须由人确认的前提"]
}
```

`needs_human` 是必填的——写清楚「这个建议在什么前提下才成立」。

规则与框架必须匹配：把 A 框架的规则用在 B 框架上，脚本会直接报错退出。

### 新增场景 profile

写 `profiles/<id>.json`，预填该场景天然不适用的项：

```json
{
  "id": "text-corpus",
  "framework": "caict-2026",
  "na_defaults": {"11": "目标任务不涉及外部工具、API 或软件环境调用"},
  "review_note": "哪些项本 profile 不预填、需逐项判断"
}
```

预填只是起点，评估时必须逐项复核理由是否成立。

## 测试

```bash
python3 tests/run_tests.py              # 全部
python3 tests/run_tests.py grading      # 指定套件
```

| 套件 | 覆盖 |
| --- | --- |
| `grading` | 维度归属、不适用机制、合规封顶、L0 细分、整改排序、旧格式兼容 |
| `fair` | 不判级模式、维度短板、违规框架被拒、caict 未被破坏 |
| `probe` | PII 三类分类、窄窗口隔离、许可冲突检出、判定上限纪律 |

测试数据由 `tests/run_tests.py` 合成，**不含任何真实数据**。
新增行为时同步加场景——回归测试是防止「修一个坏两个」的唯一屏障。

CI 还会跑两个守卫：

- `tests/check_skill_spec.py` — SKILL.md frontmatter 合规（未知字段会让 skill 传不上去）
- `tests/check_no_deps.py` — 零第三方依赖

## 提交前自查

- [ ] `python3 tests/run_tests.py` 全绿
- [ ] `python3 scripts/validate_framework.py --check-docs` 通过
- [ ] 脚本里没有硬编码指标编号
- [ ] 探针改动没有扩大 PII 排除范围
- [ ] 新增框架的指标定义可核验到原文
- [ ] CHANGELOG 记了一笔

## 口径纪律

写文档、报告、对外材料时：

- 等级锚点映射、补充检查项与否决项是**操作化映射，非发布口径**，必须标注
- 不得宣称评估已获「全国互认」或等同国家/行业测评结论
- 示例数据必须标注为演示数据，不得使用未脱敏的客户生产数据
- 引用指标数值、检测结论、模型验证结果必须可复算——引用不存在的证据等于伪造
