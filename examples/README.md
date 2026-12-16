# 示例

一份完整的评估产出，数据全部由脚本合成——**不含任何真实数据或个人信息**。

| 文件 | 说明 |
| --- | --- |
| `demo-data/` | 120 条合成样本 + 数据卡 |
| `assessment.json` | 54 项判定表，含探针证据与 `probe_hint` |
| `report.md` | 九段结构报告初稿 |
| `result.json` | 机器可读结果 |

## 复现

```bash
python3 scripts/probe.py --path examples/demo-data --init examples/assessment.json \
  --dataset "演示数据集（合成）" --version v1.0 \
  --target-task "指令微调（SFT）" --evaluator "示例" --apply

python3 scripts/score_readiness.py examples/assessment.json \
  --out examples/report.md --json examples/result.json
```

## 这个示例展示什么

**探针只产出证据，不产出结论。** `assessment.json` 里 25 项有 `probe_hint`
（探针建议），全部带「探针建议·待复核」标记——`--apply` 写入了 `judgment`，
但评估人必须逐项复核。

**证据缺口显式列出。** 这个数据集只有 120 条样本和一个 README，
探针测不到的项一律判 `待核实`（40 项），不进「不符合」。报告写明
「待核实/未判定 43 项」而不是把它们记 0 分。

**L0 细分。** 结论是 L0，但报告区分了「已启动加工，未达 L1」与
「未启动面向 AI 的系统化加工」——指南 L0 的定义是后者，这个数据集显然不是那种状态。
等级数值不变（不虚高），但避免读者只看数字下结论。

**整改清单按解锁排序。** P0 全部是 L1 锚点，读者知道先补哪几项就能到 L1。

## 换框架跑

```bash
python3 scripts/init_assessment.py --out fair.json --framework fair \
  --dataset "演示数据集（合成）" --target-task "SFT"
python3 scripts/score_readiness.py fair.json --framework fair --out fair-report.md
```

FAIR 框架**不判级**——只出维度达标概览与整改清单。
