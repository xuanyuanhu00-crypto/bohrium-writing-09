# 最小调用示例（合成材料演示，非正式测试结果）

> 说明：本示例使用**人工合成**的玩具材料（一个 4 文件迷你项目），仅用于演示接口与完整流程；不代表平台正式案例的结果。所有输出为示例。

## 输入材料（合成）

```
materials/
├── config/train.yaml     # model/training/dataset 三段配置（hidden_dim=256, lr=0.001, batch_size=32, epochs=50, seed=42, 划分 0.8/0.1）
├── train.py              # argparse 默认值（--lr 0.001, --batch-size 32, --weight-decay 1e-4）
├── logs/run_20261101.log # 实际运行记录（batch_size=64 —— 与配置冲突；A100 40GB×2, torch 2.1.0, test accuracy=0.913）
└── README.md             # 基线 official ResNet-18 (torchvision 0.16)，3 次重复取 accuracy
```

## 调用方式

```bash
# 1. 盘点材料
python scripts/scan_materials.py materials work/materials.json
# → scanned 4 files; categories: {"config":1,"code":1,"log":1,"data_doc":1}; warnings: 0

# 2. 抽取候选事实
python scripts/extract_facts.py materials work/facts.jsonl
# → extracted 20 candidate facts (pyyaml: no)

# 2b. Agent 抽样人工核对：剔除误抽（如 "p = argparse.ArgumentParser()" 被抽成
#     参数 p；"Baseline: official" 值截断），并从散文材料补入手工事实
#     （gpu_count=2、torch_version=2.1.0、cuda_version=12.1、repeats=3 等，
#     source 记 logs/run_20261101.log:2 与 README.md:2）。

# 3–4. Agent 按 assets/methods-section.template.md 成稿 draft.md，
#      冲突并置：batch_size 配置 32 / 日志 64 [待作者确认]

# 5. 机检
python scripts/check_consistency.py work/draft.md work/facts.jsonl work/report.json
```

## 示意输出（示例）

未修复草稿（含无来源的 dropout 0.35、缺要素小节）：

```
sourced=4 unsourced=2 acknowledged=0 conflicts=1 (open=1) missing=方法步骤,参数,数据集与划分,对照实验,复现性与限制
exit=1
```

修复后草稿（六要素齐备、冲突并置、待确认项显式标注）：

```
sourced=26 unsourced=0 acknowledged=2 conflicts=1 (open=0) missing=none
exit=0
```

report.json 节选（示例）：

```json
{
  "numbers": {"sourced": 26, "unsourced": 0, "acknowledged": 2},
  "conflicts": [{"name": "batch_size",
                 "values": {"32": ["config/train.yaml:0", "train.py:4"],
                            "64": ["logs/run_20261101.log:1"]},
                 "addressed": true}],
  "missing_elements": []
}
```

## 结果落盘

成稿 `methods_experiments.md`、追问清单 `gap_questions.md`（含 batch_size 冲突、数据获取方式缺失两条）、`evidence_map.json`、`result.json`（status=partial，因存在 2 条待作者确认项）——结构见 references/output-contract.md。
