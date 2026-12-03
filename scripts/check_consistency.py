#!/usr/bin/env python3
"""机检方法与实验章节草稿: 数值溯源、参数冲突、六要素覆盖。

用法: python check_consistency.py <章节.md> <facts.jsonl> <报告.json>
退出码: 0 全部通过; 1 存在 UNSOURCED / CONFLICT / 要素缺失; 2 输入或环境错误。

判定规则:
- 草稿中每个数值（含百分号、科学计数）若在 facts 中存在等值取值（数值容差
  1e-9 相对误差，兼容 1e-3 与 0.001 写法）则判 SOURCED，否则 UNSOURCED。
- 数值所在行含 "[待作者确认]" 标记时降级为 ACKNOWLEDGED，不计失败。
- 同一归一化参数名对应多个不同取值时判 CONFLICT。
- 六要素（方法步骤/实验设置/参数/数据集/对照实验/复现与限制）按中英文
  关键词检测覆盖，缺失要素计入 missing_elements。
"""
import json
import math
import re
import sys

RE_NUM = re.compile(r"(?<![\w.\-])(\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?)(?![\w.\-])")
RE_ACK = re.compile(r"待作者确认|待确认|TOCONFIRM", re.I)
# 扫描前掩蔽: 标题编号（## 1 / ## 1.2）与 文件:行 引用（train.py:5）
RE_HEADING_NUM = re.compile(r"^\s*#{1,6}\s*\d+(?:\.\d+)*[、.]?\s*")
RE_CITATION = re.compile(r"[\w\-./\\]{2,}\.[A-Za-z]{1,5}:\d+")

ELEMENTS = {
    "方法步骤": ["方法步骤", "实验步骤", "方法概述", "实验流程", "method",
                 "procedure", "pipeline"],
    "实验设置": ["实验设置", "实验环境", "硬件", "setup", "environment",
                 "implementation", "随机种子", "seed"],
    "参数": ["参数", "parameter", "hyperparameter", "超参数"],
    "数据集与划分": ["数据集", "划分", "训练集", "验证集", "测试集",
                     "dataset", "split", "train/val", "train/test"],
    "对照实验": ["对照", "基线", "baseline", "ablation", "消融", "对比实验"],
    "复现性与限制": ["复现", "reproducib", "限制", "limitation", "失效"],
}


def to_float(token):
    try:
        return float(token.rstrip("%"))
    except ValueError:
        return None


def load_facts(path):
    facts = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    facts.append(json.loads(line))
                except ValueError:
                    pass
    return facts


def value_matches(token, facts_by_val):
    """token 与 facts 中任一取值数值相等（容差 1e-9 相对误差）即命中。"""
    tv = to_float(token)
    if tv is None:
        return None
    if tv in facts_by_val:
        return facts_by_val[tv]
    for fv, flist in facts_by_val.items():
        if fv == 0 and tv == 0:
            return flist
        if fv != 0 and math.isclose(tv, fv, rel_tol=1e-9, abs_tol=1e-12):
            return flist
    return None


def main(argv):
    if len(argv) != 4:
        sys.stderr.write("usage: check_consistency.py <draft.md> <facts.jsonl> <report.json>\n")
        return 2
    draft_path, facts_path, report_path = argv[1], argv[2], argv[3]
    try:
        with open(draft_path, "r", encoding="utf-8") as fh:
            draft_lines = fh.readlines()
    except OSError as exc:
        sys.stderr.write("error: cannot read draft: %s\n" % exc)
        return 2
    try:
        facts = load_facts(facts_path)
    except OSError as exc:
        sys.stderr.write("error: cannot read facts: %s\n" % exc)
        return 2

    facts_by_val = {}
    for f in facts:
        fv = to_float(str(f.get("value", "")))
        if fv is not None:
            facts_by_val.setdefault(fv, []).append(f)

    sourced, unsourced, acknowledged = [], [], []
    for i, line in enumerate(draft_lines, 1):
        if RE_ACK.search(line):
            bucket = acknowledged
        else:
            bucket = None
        scan = RE_CITATION.sub("", RE_HEADING_NUM.sub("", line))
        for m in RE_NUM.finditer(scan):
            token = m.group(1)
            hit = value_matches(token, facts_by_val)
            rec = {"token": token, "line": i,
                   "context": line.strip()[:160]}
            if hit:
                rec["source"] = ["%s:%s (%s=%s)" % (h["source"], h["line"],
                                                    h["name"], h["value"])
                                 for h in hit[:3]]
                sourced.append(rec)
            elif bucket is acknowledged:
                acknowledged.append(rec)
            else:
                unsourced.append(rec)

    by_norm = {}
    for f in facts:
        by_norm.setdefault(f["norm"], {}).setdefault(f["value"], []).append(f)
    conflicts = []
    re_addr = re.compile(r"待作者确认|待确认|冲突|conflict", re.I)
    for norm, vals in sorted(by_norm.items()):
        if len(vals) <= 1:
            continue
        # 草稿中同一行同时提到该参数名与并置/待确认标记 → 视为已处置
        names = {norm, norm.replace("_", " "), norm.replace("_", "-")}
        names |= {f["name"].lower() for v in vals.values() for f in v}
        addressed = any(
            any(n in line.lower() for n in names) and re_addr.search(line)
            for line in draft_lines)
        conflicts.append({
            "name": norm,
            "values": {v: ["%s:%s" % (f["source"], f["line"])
                           for f in flists[:4]]
                       for v, flists in vals.items()},
            "addressed": addressed,
        })
    open_conflicts = [c for c in conflicts if not c["addressed"]]

    draft_text = "".join(draft_lines).lower()
    coverage, missing = {}, []
    for elem, keywords in ELEMENTS.items():
        hit = [k for k in keywords if k.lower() in draft_text]
        coverage[elem] = {"covered": bool(hit), "matched": hit[:3]}
        if not hit:
            missing.append(elem)

    report = {
        "draft": draft_path,
        "facts_count": len(facts),
        "numbers": {"sourced": len(sourced), "unsourced": len(unsourced),
                    "acknowledged": len(acknowledged)},
        "unsourced_numbers": unsourced,
        "acknowledged_numbers": acknowledged[:50],
        "conflicts": conflicts,
        "open_conflicts": len(open_conflicts),
        "element_coverage": coverage,
        "missing_elements": missing,
    }
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    sys.stdout.write(
        "sourced=%d unsourced=%d acknowledged=%d conflicts=%d (open=%d) missing=%s\n"
        % (len(sourced), len(unsourced), len(acknowledged), len(conflicts),
           len(open_conflicts), ",".join(missing) if missing else "none"))
    return 1 if (unsourced or open_conflicts or missing) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
