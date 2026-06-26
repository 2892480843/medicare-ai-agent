# 医审星云 黄金集评测报告

运行时间: 2026-06-26 20:27:01

## 一、整体指标

| 指标 | 值 |
|---|---|
| 总用例数 | 100 |
| 评测错误 | 0 |
| TP（真违规 & 检出） | 0 |
| FP（合规 & 误判违规） | 36 |
| FN（真违规 & 漏判） | 0 |
| TN（合规 & 正确放行） | 64 |
| **二元召回率** | **0.0%** |
| **二元精确率** | **0.0%** |
| **二元 F1** | **0.0%** |
| **按类型召回率** | **0.0%** |
| P50 耗时 | 6916 ms |
| P95 耗时 | 17785 ms |

## 二、按违规类型分项

| 类型 | 用例 | 任意检出 | 类型命中 | 类型召回 |
|---|---|---|---|---|

## 三、误判清单（FP）

| case_id | 期望 | 预测类型 |
|---|---|---|
| NEG-005 | compliant | not_first_line; wrong_frequency |
| NEG-009 | compliant | not_first_line |
| NEG-012 | compliant | lack_of_evidence |
| NEG-013 | compliant | not_first_line |
| NEG-016 | compliant | not_first_line |
| NEG-017 | compliant | not_first_line; off_label_use |
| NEG-019 | compliant | off_label_use |
| NEG-020 | compliant | duration_too_short |
| NEG-023 | compliant | not_first_line |
| NEG-025 | compliant | duration_too_long; lack_of_evidence; not_first_line |
| NEG-034 | compliant | not_first_line |
| NEG-035 | compliant | duration_too_short |
| NEG-036 | compliant | not_first_line |
| NEG-037 | compliant | not_first_line; wrong_frequency |
| NEG-038 | compliant | duration_too_short; lack_of_evidence |
| NEG-039 | compliant | duration_too_short |
| NEG-044 | compliant | overdose |
| NEG-045 | compliant | wrong_frequency; duration_too_long |
| NEG-054 | compliant | duration_too_short |
| NEG-055 | compliant | not_first_line; overdose |
| NEG-059 | compliant | not_first_line |
| NEG-063 | compliant | not_first_line; lack_of_evidence; off_label_use |
| NEG-064 | compliant | duration_too_long |
| NEG-066 | compliant | off_label_use |
| NEG-067 | compliant | not_first_line; off_label_use |
| NEG-069 | compliant | off_label_use |
| NEG-072 | compliant | not_first_line |
| NEG-073 | compliant | not_first_line |
| NEG-075 | compliant | duration_too_long |
| NEG-079 | compliant | duration_too_short |
| NEG-086 | compliant | not_first_line |
| NEG-088 | compliant | duration_too_short; not_first_line |
| NEG-095 | compliant | wrong_frequency; duration_too_short |
| NEG-096 | compliant | duration_too_long; lack_of_evidence |
| NEG-098 | compliant | not_first_line |
| NEG-100 | compliant | not_first_line |

