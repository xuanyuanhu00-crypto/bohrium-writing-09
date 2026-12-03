# result.json 规范

Harbor 运行时写入 `/app/output/result.json`；交互使用写入用户指定输出目录。

## 必填字段

```json
{
  "case_id": "<来自 case.json；无则写 null>",
  "status": "success | partial | cannot_judge | refused",
  "outputs": {
    "section": "methods_experiments.md",
    "gap_questions": "gap_questions.md",
    "evidence_map": "evidence_map.json"
  },
  "verification": {
    "facts_extracted": 0,
    "facts_manually_checked": 0,
    "numbers_sourced": 0,
    "numbers_unsourced": 0,
    "numbers_acknowledged": 0,
    "conflicts": 0,
    "missing_elements": [],
    "checker_exit_code": 0
  },
  "gaps": ["材料缺失项，与 gap_questions.md 对应"],
  "uncertainties": ["无法判断项及原因，如超大仓库的抽样范围"],
  "human_confirmations": ["需作者确认项清单"],
  "change_records": ["相对输入材料的修改记录，如并置的冲突值"],
  "notes": "其他说明"
}
```

## 规则

1. `case.json` 含 `output_contract` 时，其全部字段原样并入 result.json，不得改名或省略。
2. `status` 取值：
   - `success`：六要素齐备、机检通过（退出码 0）、无未决冲突；
   - `partial`：部分要素完成或存在已标注的待确认项（须在 gaps/human_confirmations 中逐条对应）；
   - `cannot_judge`：材料缺失或不可读导致无法成稿；
   - `refused`：任务超出范围（如要求编造数据），说明理由。
3. `verification` 中的计数来自 check_consistency.py 的 report.json，不得手工填写漂亮数字。
4. 部分完成必须交付：已完成的章节文件、当前机检报告、未决项清单三者齐备。
