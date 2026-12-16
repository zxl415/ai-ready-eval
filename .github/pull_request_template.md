## 改了什么

## 为什么

## 自查清单

- [ ] `python3 tests/run_tests.py` 全绿（50 场景）
- [ ] `python3 tests/check_no_deps.py` 通过（零第三方依赖）
- [ ] 改了框架文件：`python3 scripts/validate_framework.py --check-docs` 通过
- [ ] 改了 `SKILL.md`：`python3 tests/check_skill_spec.py` 通过
- [ ] 新增行为已补回归场景（「修一个坏两个」只能靠回归拦住）
- [ ] 文档已同步（README / CHANGELOG / `references/`）

## 口径影响

- [ ] 不影响判级口径
- [ ] 影响判级口径，已在下方说明并更新 CHANGELOG

<!-- 若影响口径，请说明：哪些数据集的判级结果会变、为什么这个改变是对的。
     判级口径的改变会让已有评估结论失效，不能静默发生。 -->

## 证据来源

新增或修改的指标定义必须可核验到原文。校验器会拒绝没有 `definition` 的指标。

- 原文出处：
- 哪些是操作化映射（非原文口径）：
