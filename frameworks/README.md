# 评估框架注册表

框架文件是指标体系的**唯一事实源**。`scripts/` 下的脚本不硬编码任何指标编号、
锚点或否决项——全部从框架文件读取。新增一个评估框架不需要改代码。

```
frameworks/
├── registry.json        # 框架清单与默认框架
├── caict-2026.json      # 信通院《人工智能高质量数据集建设指南（2026 年）》
└── README.md            # 本文件
```

## 为什么是 JSON 不是 YAML

裸 `python3` 即可运行，零第三方依赖。skill 会被装到各种环境里，
为了读配置文件引入 PyYAML 会让「装不上」成为常见失败模式。

## registry.json

```json
{
  "default": "caict-2026",
  "frameworks": [
    {
      "id": "caict-2026",
      "name": "框架全名",
      "short_name": "短名",
      "version": "1.0.0",
      "status": "stable",
      "path": "frameworks/caict-2026.json",
      "coverage": "7 个一级维度 / 47 项指标 + 7 项补充检查项 / L0–L4 五级"
    }
  ]
}
```

`path` 相对 skill 根目录。`status` 建议用 `stable` / `draft` / `deprecated`。

## 框架文件结构

```jsonc
{
  "id": "my-framework",
  "name": "框架全名",
  "short_name": "短名",
  "version": "1.0.0",

  // 必填：可溯源到原始出处，否则报告无法声明依据
  "source": {
    "title": "原始文件标题",
    "publisher": "发布方",
    "date": "2026-12",
    "locator": "表 3（PDF 第 54–58 页）",
    "note": "原文标注为（部分），序号编到 48 但缺 38"
  },

  // 必填：对外报告的免责口径
  "disclaimer": "等级锚点映射与否决项为操作化映射，非发布口径；未采用加权总分。",

  // 原表缺号：文档里的占位行不算指标，校验器据此跳过
  "missing_ids": [38],

  // 等级定义，level 从 0 起连续
  "levels": [
    {
      "level": 0,
      "name": "L0 原始级",
      "en": "Not Ready",
      "definition": "等级原文定义",
      "applicable_boundary": "该等级适用的场景"
    }
  ],

  // 一级维度
  "dimensions": [
    { "id": "scene", "name": "场景适配就绪度", "order": 1 }
  ],

  // 指标
  "indicators": [
    {
      "id": 12,                        // 数字编号
      "dimension": "model-interaction",// 指向 dimensions[].id
      "name": "格式规范性",
      "definition": "指标定义原文",
      "evidence_hints": "取证线索",
      "common_pitfalls": "常见失分点",
      "na_eligible": false,            // 是否允许判「不适用」
      "na_condition": "",              // na_eligible=true 时必填：客观适用条件
      "na_requires_meta": null,        // 可选：豁免成立所需的前置 meta 条件
      "compliance": false,             // 是否合规否决项（影响证据不足的优先级）
      "remediation": "整改动作"         // 留空则回落到 dimension_actions
    }
  ],

  // 补充检查项：等级定义要求但指标表未覆盖的要素
  "supplemental_checks": [
    {
      "id": "S1",                      // 字符串编号，与数字指标不冲突
      "name": "缺失值处理",
      "level": 1,                      // 属于哪一级的要素
      "rationale": "为什么指标表覆盖不到",
      "check": "检查什么",
      "evidence_hints": "取证线索",
      "common_pitfalls": "常见失分点",
      "na_eligible": false,
      "na_condition": "",
      "na_requires_meta": null,
      "remediation": "整改动作"
    }
  ],

  // 等级锚点：key 是等级，value 是该级必须全部达标的项
  "anchors": {
    "1": [12, 29, "S1", "S2", "S3"],
    "2": [26, 27, 31, 41, 42, 47]
  },

  // 否决项封顶
  "vetoes": [
    {
      "ids": [41],
      "cap": 1,                        // 封顶到哪一级
      "requires_pii": false,           // true 时仅在 meta.contains_pii=true 时生效
      "reason": "封顶理由"
    }
  ],

  // 判定规则参数
  "rules": {
    "max_anchor_exempt_ratio": 0.5,    // 某级锚点豁免占比超过此值则该级不可达
    "parallel_shortfall_cap": 1        // 维度级短板封顶等级
  },

  // 维度级整改动作模板（指标未写 remediation 时回落）
  "dimension_actions": {
    "scene": "补齐场景清单与各场景样本分布声明……"
  }
}
```

## 关键语义

**锚点不要求逐级包含。** 判定算法是「从 L1 起逐级检查，首个未达标的等级即止」，
连续性由算法保证，锚点只需声明该级的增量要求。

**`na_requires_meta` 是条件豁免。** 用于「只在特定 meta 条件下才不适用」的项。
例如指标 48「匿名化有效性」在 `meta.contains_pii = false` 时无对象可匿名化：

```json
{
  "id": 48,
  "na_eligible": true,
  "na_condition": "数据集不含个人信息，匿名化动作无对象",
  "na_requires_meta": { "contains_pii": false }
}
```

`meta` 不满足条件时判「不适用」会被强制降级为「待核实」。这条机制让豁免有客观依据，
而不是评估人主观声明。

**合规项不要无条件豁免。** 校验器会拒绝「既是合规项、`na_eligible=true`、
又没写 `na_requires_meta`」的锚点——那等于留了一条绕开合规门禁的路径。

## 校验

改完框架或新增框架后必须跑：

```bash
python3 scripts/validate_framework.py --check-docs
```

校验内容：

- 结构完整性：id / levels / indicators / disclaimer / source 齐备
- 引用一致性：锚点、否决项、维度引用都指向已声明的条目
- 适用性自洽：`na_eligible=true` 必须写 `na_condition`
- 豁免可达性：某级锚点中可豁免项占比超过 `max_anchor_exempt_ratio` 会告警
- 合规门禁：合规锚点不允许无条件豁免
- 死条目：补充检查项必须被某级锚点引用
- profile 一致性：profile 不能把总是适用的项判为不适用
- 文档漂移（`--check-docs`）：`references/indicators.md` 的指标名与维度归属是否与框架一致

退出码 0 = 通过，1 = 有问题，2 = 框架文件读不出来。

## 新增一个框架

1. 复制 `caict-2026.json` 改 id / source / 指标 / 锚点 / 否决项
2. 在 `registry.json` 里登记
3. `python3 scripts/validate_framework.py <你的 id> --check-docs` 直到通过
4. 若指标定义与 `references/indicators.md` 不同，另建 `references/indicators-<id>.md`
   并在框架里加 `"docs": "references/indicators-<id>.md"`

脚本通过 `--framework <id>` 切换，评估表里也会记录 `meta.framework`，
`score_readiness.py` 优先读评估表记录的框架，保证复算时口径一致。

## 新增一个 profile

profile 是场景基线，声明「这类数据集天然不适用的项」，让同类评估不必重复判断。

```
profiles/<id>.json
```

```json
{
  "id": "text-corpus",
  "name": "纯文本静态语料库",
  "framework": "caict-2026",
  "description": "这类数据集是什么",
  "applies_when": "什么情况下该用这个 profile",
  "na_defaults": {
    "10": "数据集为静态语料，目标任务非过程型"
  },
  "meta_defaults": {},
  "review_note": "哪些项本 profile 不预填、需要评估人逐项判断"
}
```

用法：`python3 scripts/init_assessment.py --out a.json --profile text-corpus`

profile 只做**预填**，评估人必须逐项复核。理由不成立的项应改回适用。
校验器会拦截「把总是适用的项判为不适用」和「不适用理由为空」。
