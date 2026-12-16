---
license: cc-by-4.0
---

# 演示数据集

> **全部为脚本合成的演示数据，不含任何真实数据或个人信息。**

共 120 条样本，用于指令微调。

## 字段说明

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | string | 样本唯一标识 |
| instruction | string | 任务指令 |
| input | string | 可选补充输入，空串表示无额外输入 |
| output | string | 期望输出 |

## 加载用法

```python
from datasets import load_dataset
ds = load_dataset("json", data_files={"train": "train/data.json"})
```

v1.0
