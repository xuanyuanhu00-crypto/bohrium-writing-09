# methods-experiments-writer：方法与实验章节写作 Skill

把散落的实验材料（代码、配置、日志、数据说明、实验笔记）整理成**要素齐全、参数可溯源、可复现**的论文方法与实验章节。机制是"抽取事实 → 对齐正文 → 机检溯源 → 缺口追问"：正文每个数值都能回到具体材料的具体位置（文件:行），材料给不出的地方显式标注 `[待作者确认]` 并生成追问清单，绝不为段落顺畅补数值。

## 组成

| 文件 | 作用 |
|---|---|
| `SKILL.md` | Skill 本体：触发条件、八步工作流、诚实性规则 |
| `scripts/scan_materials.py` | 材料目录盘点与分类（config/code/log/data_doc/doc），缺类告警 |
| `scripts/extract_facts.py` | 从结构化配置、argparse 默认值、CLI 参数、日志键值对抽取"名称—取值—来源"候选事实（JSONL） |
| `scripts/check_consistency.py` | 机检：正文数值溯源（UNSOURCED）、同名参数冲突（CONFLICT，并置后自动判已处置）、六要素覆盖检查 |
| `assets/` | 章节骨架、参数表、追问清单三个模板 |
| `references/` | 六要素必填子项清单、来源优先级与冲突并置规则、边缘情况处置、result.json 规范 |
| `examples/` | 最小调用示例（合成材料，非正式测试结果） |

## 依赖

- Python 3.8+，仅标准库；装有 PyYAML 时 YAML 解析更完整，无则自动回退内置简化解析。
- 无网络依赖，不调用外部 API。

## 使用

1. 将 Skill 目录置于 Agent 的 Skill 扫描路径（Harbor 评测安装于 `/skills/weekly-skill`）。
2. 输入实验材料目录（与任务说明；Harbor 为 `/input/case.json` + `/input/task.md`）。
3. Agent 按 SKILL.md 工作流执行：识别输入 → 盘点 → 抽取＋人工核对 → 骨架 → 填充（冲突并置、缺口进追问清单）→ 机检 → 输出。
4. 输出（Harbor 为 `/app/output`）：`methods_experiments.md` 章节成稿、`gap_questions.md` 追问清单、`evidence_map.json` 事实—来源映射、`result.json`（状态＋机检计数＋未决项）。

调用示例见 `examples/run-walkthrough.md`。

## 关键方法

- **事实抽取**：结构化配置按键路径展开（training.learning_rate），代码取 argparse/CLI 默认值，日志取行内 key=value；全部为"候选事实"，Agent 抽样核对后才可入正文。
- **数值溯源**：草稿中每个数值与 facts 做容差 1e-9 的数值比对（兼容 0.001 与 1e-3）；标题编号、`文件:行` 引用先行掩蔽，避免误报。
- **冲突并置**：同名参数多个取值时，参数表按来源逐行并置并在正文标 `[待作者确认]`；机检识别并置行后判定冲突已处置。
- **增量保存**：每完成一要素即落盘，适应有限的模型请求与时间预算。

## 适用范围与限制

- 适用：有实际材料支撑的 AI/计算类论文方法与实验章节撰写、补写、校对；中英文材料。
- 限制：无材料时只交付带 `[待作者确认]` 的骨架（状态 partial/cannot_judge）；扫描件图表数值需 OCR/渲染工具配合；散文材料的提取质量依赖 Agent 人工核对环节。
- 脚本已在本机（Windows，Python 3，无 PyYAML 环境）对合成玩具项目完成端到端验证：扫描 4 文件、抽取 20 条候选事实、机检先报 2 个无来源数值＋5 个缺失要素＋1 个未处置冲突，修复后全部通过（退出码 0）。

## 维护

- 版本：v1.0（2026-12-03）。
- 脚本以退出码报告结果（0 通过 / 1 存在未决项 / 2 输入或环境错误），可纳入自动回归；要素关键词表见 `check_consistency.py` 顶部 `ELEMENTS`，可按学科扩展。
