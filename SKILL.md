---
name: methods-experiments-writer
description: 把散落的实验材料（代码、配置文件、训练日志、数据说明、实验记录）整理成要素齐全、参数可溯源、可复现的论文"方法与实验"章节，并对材料缺口生成追问清单。当用户要求撰写、补写、修改或校对论文的方法、实验设置、实验章节，或输入为项目代码仓库、配置、日志、实验笔记并要求成稿时使用。不适用于：脱离材料凭记忆写作、撰写引言/相关工作/结果分析章节、非科研实验类文体。
---

# methods-experiments-writer：方法与实验章节写作

将零散的科研实验材料转化为一节可投稿的方法与实验章节，覆盖六类要素：**方法步骤、实验设置、参数与来源、数据集与划分、对照实验、可复现性与限制条件**。核心机制是"抽取事实 → 对齐正文 → 机检溯源 → 缺口追问"，而不是套用填空模板：正文中的每个数值都要能回到具体材料的具体位置，材料给不出的地方显式标注并交作者确认。

## 工作流程（必须按序执行）

### 0. 识别输入与任务边界
- 读取任务说明（Harbor 运行时为 `/input/task.md` 与 `/input/case.json`；交互使用时为用户给出的材料目录与写作要求）。
- 确认：材料位置、目标体裁与语言、篇幅、受众。**不凭文件名或领域标签假设材料内容**，以实际读到的文件为准。
- 若 case.json 含 output_contract，其字段必须原样出现在最终 `result.json` 中，并附 `case_id`。
- 在输出目录（Harbor：`/app/output`；交互：用户指定目录）先落一份最小 `result.json`（状态 `partial`），随后每完成一个要素就地更新，防止中断丢稿。

### 1. 盘点材料
运行 `scripts/scan_materials.py <材料目录> <work/materials.json>`（Harbor 工作目录为 `/app/work`）。
- 按 config / code / log / data_doc / doc 分类；缺失的类别记入 `warnings`，并在最终缺口清单中体现。
- 材料为空或全部不可读 → 状态 `cannot_judge`，说明原因，不编造章节。
- 超大仓库：优先读入口脚本、配置文件、最新日志与 README；抽样范围写入 result.json 的 uncertainty。

### 2. 抽取事实
运行 `scripts/extract_facts.py <材料目录> <work/facts.jsonl> --evidence-table <work/methods-evidence.md>`。
先按题目要求从证据表取样本、方法、参数、对照和测量指标，再组织章节。配置和代码默认值分别标明来源，确认日志或实参属于同一次运行后才写为实际使用值。多份材料的冲突并列原值和定位。
- 脚本从配置、代码默认值、命令行参数、日志键值对中抽取"名称—取值—来源(文件:行)"候选事实。
- **Agent 必须抽样人工核对**：每个来源文件至少核对 3 条，剔除误抽（注释、示例值、被覆盖的旧值），核对结论写入 result.json 的 verification。
- 论文 PDF、实验笔记等散文材料由 Agent 直接阅读提取，同样按"名称/取值/来源"格式补入 facts.jsonl（source 写页码或行号）。

### 3. 建立章节骨架
以 `assets/methods-section.template.md` 为骨架，包含六要素全部小节。要素的必填子项见 `references/element-checklist.md`；任务说明另有结构要求时以任务说明为准，但六要素覆盖检查仍然执行。

### 4. 填充正文与参数表
- 正文中的每个数值、版本号、划分比例、随机种子、重复次数必须来自 facts.jsonl 或材料原文；参数表（`assets/parameter-table.template.md`）逐条登记"名称/取值/单位/作用对象/来源/状态"。
- 材料冲突（如同一参数在配置与日志中取值不同）按 `references/source-priority.md` 处理：并置双方及来源、标注待确认，**不得为段落顺畅任选一个值**。
- 材料未给出的必填项写入追问清单（`assets/gap-questions.template.md`），正文对应位置标注 `[待作者确认]`，不得推测填补。
- 主张强度沿用材料证据层级：日志/实测结果用"表明"，单次运行用"初步表明"，作者计划用"拟"。

### 5. 机检一致性与覆盖度

正式交付有参数表时，最后一次为一致性命令加 `--parameter-table <实际Markdown参数表>`，核对表中已核对或冲突行的具体材料，以及正文所有 `[@file:line]` 参数是否在表中。先读 `parameter_table.issues` 再决定交付状态。用现有六列模板填写，每条冲突来源单独一行。

当默认值、配置、命令行与运行记录给出不同值，把来源词写在参数名前，每项单独成句或成行，例如「代码默认学习率为 0.001」「配置学习率为 0.002」「实际运行学习率为 0.003」。机检按 `code_default`、`config`、`cli_arg`、`log_kv` 分别核对带这类前缀的量值，发现来源错配时给出材料类型。实际运行值回查运行记录；只有命令或配置时，按材料所示写明意图或设置。不同运行之间的差异按运行条件分别记录。
若多次运行在同一参数给出不同数值，在核对稿或参数表中每行写一条带参数名的量值，在同行用 `[@logs/run-a.log:4]` 指定证据表里的原文件和行。检查器要求该行的参数、数值、单位和已标明的材料类型均与指定出处一致，并在 `pinned_evidence_matches` 返回映射。不同来源明确记录不同取值时可并列；同一文件内出现冲突、或来源无法核实的，保留待确认。用通过核验的映射填成稿证据表和 `evidence_map.json`。
运行 `scripts/check_consistency.py <章节.md> <work/facts.jsonl> <work/report.json>`。
正文或参数表中明确命名的参数必须与该参数的原始取值一致。对报告中的 `value_only_matches_needing_review` 回查参数名、来源与所属实验条件，并在参数表保留文件及行号。
- `UNSOURCED`（正文数值找不到来源）→ 回到材料溯源；确认无来源的数值必须删除或标注 `[待作者确认]`（该行视为已处置，不计失败）。
- `CONFLICT`（同名参数多个取值）→ 按第 4 步并置处理。
- `element_coverage` 六要素有缺 → 补写或在缺口清单说明材料不足。
- 退出码非 0 时逐条修复，直至通过；确实无法修复的项写入 result.json 的 uncertainties 并说明原因。

### 6. 输出
写入输出目录：
- `methods_experiments.md`：章节成稿（可编辑）。
- `gap_questions.md`：追问清单（含已查范围与建议补充材料）。
- `evidence_map.json`：正文事实 → 来源映射。
- `result.json`：结构见 `references/output-contract.md`；状态取值 `success / partial / cannot_judge / refused`，附未决项、不确定性、需人工确认项与修改记录。

### 7. 预算与增量保存
模型请求与时间预算有限：每个要素成稿后立即落盘，再回头润色；优先级为 参数表与来源 > 复现清单 > 数据集与对照 > 步骤行文。

## 诚实性硬规则
1. 材料未报告 → 标注 `[待作者确认]` 并列入追问清单；材料冲突 → 并置双方及出处；无法判断 → 写明原因。三者不得写成事实。
2. 正文数值逐项回查名称、来源和实验条件，并在参数表保留出处。机检仅按数值命中的条目须完成复核后再标为已有来源。
3. 部分完成也必须产出可用的部分稿，并标明覆盖范围与缺口。
4. 不编造软件版本、硬件型号、数据集规模、随机种子或运行命令；无法提取时写"材料未提供，需人工确认"。

## 异常处理速查
材料只有论文 PDF 无代码、只有代码无日志、配置文件相互冲突、扫描件、中英文混合材料、加密或权限不足、超大仓库、材料为空：见 `references/edge-cases.md`。

## 资源清单
- `scripts/scan_materials.py`：材料目录盘点与分类（stdlib）。
- `scripts/extract_facts.py`：从配置/代码/日志抽取参数候选事实（stdlib；YAML 有 pyyaml 则用之，否则内置简化解析）；结构化配置（JSON/YAML/TOML/INI）的每个键尽力回定位原始行号，定位不到记 0。
- `scripts/check_consistency.py`：正文数值溯源（命名参数按"名+值"匹配，批大小/种子等对调可检出）、参数冲突（同一参数在不同运行配置取值不同，保留名称、取值、来源文件与行号）、字符串事实核对（仪器型号、设备名等：草稿提到参数名但取值与事实不符时列入 `string_conflicts`，带 `[待作者确认]` 标记降级为已处置）、六要素覆盖机检。数值按物理量归一比较：时间单位（s/min/h/d、毫秒/秒/分钟/小时/天）折算为秒，百分比折算为分数（80% ≡ 0.8）；等量不同写法（48 h 与 2 d）溯源成功且不判冲突，不同值（48 h 与 3 d）照常判失败。`cuda:0` 等设备序号与 `文件:行` 引用不计入数值扫描。
- `assets/methods-section.template.md`、`assets/parameter-table.template.md`、`assets/gap-questions.template.md`：章节、参数表、追问清单模板。
- `references/element-checklist.md`：六要素必填子项清单。
- `references/source-priority.md`：来源优先级、冲突并置与数值引用规则。
- `references/edge-cases.md`：异常与边缘情况处置。
- `references/output-contract.md`：result.json 规范。
- `examples/`：最小调用示例（合成材料演示，非正式测试结果）。
