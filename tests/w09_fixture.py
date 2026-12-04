# -*- coding: utf-8 -*-
"""writing-09 回归夹具：小型实验材料目录 + 方法与实验章节草稿。

材料构成：
  configs/run-a.yaml   运行配置 A（batch_size=32, seed=42, lr=0.001, epochs=100）
  configs/run-b.yaml   运行配置 B（batch_size=64 —— 与 A 冲突，供双配置用例）
  train.py             argparse 默认值（weight_decay=5e-4, num_workers=4）
  logs/train.log       运行日志 kv（dataset_size=50000, timeout=30s 带单位）
"""
import os

RUN_A = """\
# run configuration A
batch_size: 32
seed: 42
learning_rate: 0.001
epochs: 100
"""

RUN_B = """\
# run configuration B (larger batch)
batch_size: 64
seed: 42
learning_rate: 0.001
epochs: 100
"""

TRAIN_PY = """\
import argparse

def build_parser():
    p = argparse.ArgumentParser()
    p.add_argument("--weight-decay", type=float, default=5e-4)
    p.add_argument("--num-workers", type=int, default=4)
    return p
"""

TRAIN_LOG = """\
[2024-05-01 09:00:00] dataset_size=50000 split=train/val/test
[2024-05-01 09:00:01] timeout=30s device=cuda:0
[2024-05-01 09:00:02] batch_size=32 seed=42
"""

# 正确草稿：所有参数值可溯源，六要素齐全，仅取运行配置 A 的取值。
DRAFT_OK = """\
## 1 方法步骤

方法概述：先进行界面钝化，再蒸镀电极，实验流程与文献一致。

## 2 实验设置

实验环境：cuda:0，随机种子设为 42。

## 3 参数

批大小设为 32，学习率设为 0.001，训练轮数设为 100。

## 4 数据集与划分

数据集规模为 50000，按 train/val/test 划分训练集、验证集、测试集。

## 5 对照实验

以未钝化器件为 baseline 对照。

## 6 复现性与限制

复现材料见 configs/ 与 logs/；限制：未评估光照耦合。
"""

# 批大小与随机种子取值互换：两个数字都在事实库中，但挂错参数名。
DRAFT_SWAPPED = DRAFT_OK.replace("批大小设为 32，学习率设为 0.001",
                                 "批大小设为 42，学习率设为 0.001").replace(
                                 "随机种子设为 42", "随机种子设为 32")

# 只匹配到数字、无参数名：需在报告中列为待复核项。
DRAFT_VALUE_ONLY = DRAFT_OK.replace(
    "数据集规模为 50000，", "样本总量约 50000，")


def build_materials(root, with_run_b=False):
    root = str(root)
    for sub in ("configs", "logs"):
        os.makedirs(os.path.join(root, sub), exist_ok=True)
    with open(os.path.join(root, "configs", "run-a.yaml"), "w",
              encoding="utf-8") as fh:
        fh.write(RUN_A)
    if with_run_b:
        with open(os.path.join(root, "configs", "run-b.yaml"), "w",
                  encoding="utf-8") as fh:
            fh.write(RUN_B)
    with open(os.path.join(root, "train.py"), "w", encoding="utf-8") as fh:
        fh.write(TRAIN_PY)
    with open(os.path.join(root, "logs", "train.log"), "w",
              encoding="utf-8") as fh:
        fh.write(TRAIN_LOG)
    return root


def write_draft(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path
