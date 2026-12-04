#!/usr/bin/env python3
"""机检方法与实验章节草稿: 数值溯源、参数冲突、六要素覆盖。

用法: python check_consistency.py <章节.md> <facts.jsonl> <报告.json>
退出码: 0 全部通过; 1 存在 UNSOURCED / CONFLICT / 要素缺失; 2 输入或环境错误。

判定规则:
- 明确命名的参数按名称和值匹配；无名称的数值只能得到弱匹配，需核对上下文。
- 数值所在行含 "[待作者确认]" 标记时降级为 ACKNOWLEDGED，不计失败。
- 同一归一化参数名对应多个不同取值时判 CONFLICT。
- 数值按物理量归一后比较：时间单位（s/min/h/d 等）换算为秒，百分比与
  小数分数等价（80% ≡ 0.8）；等量不同写法（48 h 与 2 d）不判冲突，
  不同值（48 h 与 3 d）照常判冲突。
- 非数值事实（仪器型号、设备名等字符串取值）：草稿中出现该参数名但全文
  找不到该取值时判 string_conflicts（如事实 QExactiveHF、草稿写 Agilent6545）。
- 六要素（方法步骤/实验设置/参数/数据集/对照实验/复现与限制）按中英文
  关键词检测覆盖，缺失要素计入 missing_elements。
"""
import argparse
import json
import math
from pathlib import Path, PurePosixPath
import re
import sys

RE_ACK = re.compile(r"待作者确认|待确认|TOCONFIRM", re.I)
# 扫描前掩蔽: 标题编号（## 1 / ## 1.2）、文件:行 引用（train.py:5）
# 与 GPU 设备序号（cuda:0）——这些数字不是参数取值
RE_HEADING_NUM = re.compile(r"^\s*#{1,6}\s*\d+(?:\.\d+)*[、.]?\s*")
RE_CITATION = re.compile(r"[\w\-./\\]{2,}\.[A-Za-z]{1,5}:\d+|cuda:\d+", re.I)
PIN_TOKEN = re.compile(r"\[@[^\]\r\n]*(?:\]|$)")
PIN_LOCATOR = re.compile(r"\[@([^:\]\r\n]+):([1-9][0-9]*)\]")
PARAMETER_LINK = re.compile(r"(?:[\s|\x60=：:]*|[\s|\x60]*(?:was set to|set to|was|is|were|设为|设置为|为)[\s|:=：\x60]*)", re.I)
SOURCE_ROLES = {
    "code_default": r"\b(?:code default|default)\b|代码默认|默认",
    "config": r"\b(?:configured|configuration|config file)\b|配置文件中(?:的)?|配置(?:中的)?",
    "log_kv": r"\b(?:actual run|run log|logged|measured)\b|实际运行(?:中|的)?|运行日志(?:中|的)?|实测",
    "cli_arg": r"\b(?:command-line|command line|cli)\b|命令行(?:中的)?",
}
ROLE_PREFIX = re.compile(r"(?:" + "|".join(f"(?P<{key}>{pattern})" for key, pattern in SOURCE_ROLES.items())
                         + r")[\s:：`|]*$", re.I)
ALIASES = {"learning_rate": ("学习率", "lr"), "batch_size": ("批大小", "批次大小"),
           "epochs": ("训练轮数", "轮数"), "seed": ("随机种子",),
           "instrument": ("仪器", "型号", "仪器型号"), "device": ("设备", "装置"),
           "model": ("型号",), "dataset": ("数据集",), "optimizer": ("优化器",),
           "mass_spec": ("质谱",), "temperature": ("温度",), "duration": ("时长", "时长"),
           "time": ("时间",), "ratio": ("比例",), "coverage": ("覆盖率",)}

# 时间单位 → 秒的换算；数值按 (量纲, 归一值) 比较
TIME_UNITS = {"ms": 1e-3, "s": 1.0, "sec": 1.0, "secs": 1.0,
              "second": 1.0, "seconds": 1.0, "min": 60.0, "mins": 60.0,
              "minute": 60.0, "minutes": 60.0, "h": 3600.0, "hr": 3600.0,
              "hrs": 3600.0, "hour": 3600.0, "hours": 3600.0,
              "d": 86400.0, "day": 86400.0, "days": 86400.0,
              "毫秒": 1e-3, "秒": 1.0, "分钟": 60.0, "小时": 3600.0,
              "天": 86400.0, "日": 86400.0}
PHYSICAL_UNITS = {"Pa": ("pressure_pa", 1.0), "kPa": ("pressure_pa", 1e3),
                  "MPa": ("pressure_pa", 1e6), "GPa": ("pressure_pa", 1e9),
                  "mPa": ("pressure_pa", 1e-3), "°C": ("celsius", 1.0),
                  "℃": ("celsius", 1.0), "K": ("kelvin", 1.0)}
_UNIT_ALT = ("|".join(map(re.escape, sorted(PHYSICAL_UNITS, key=len, reverse=True))) +
             r"|(?i:ms|secs?|seconds?|mins?|minutes?|hrs?|hours?|h|s|days?|d|毫秒|秒|分钟|小时|天|日)")
RE_UNIT = re.compile(r"\s*(" + _UNIT_ALT + r")(?![A-Za-z])")
RE_QTY = re.compile(r"^\s*([+\-−]?\d+(?:\.\d+)?(?:[eE][+\-−]?\d+)?)(%?)\s*"
                    r"(" + _UNIT_ALT + r")?\s*$")
RE_NUM = re.compile(r"(?<![A-Za-z0-9_.])([+\-−]?\d+(?:\.\d+)?(?:[eE][+\-−]?\d+)?%?)"
                    r"(?:(?=(?:" + _UNIT_ALT + r")(?![A-Za-z]))|(?![A-Za-z0-9_-]|\.\d))")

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
        return float(token.rstrip("%").replace("−", "-"))
    except ValueError:
        return None


def norm_qty(value, pct=False, unit=None):
    """归一数值为 (量纲, 值)：时间换算为秒；百分比折为分数 (80% -> 0.8)。

    返回 None 表示无法解析（按字符串事实处理）。
    """
    if value is None:
        return None
    v = float(value)
    if unit in PHYSICAL_UNITS:
        dimension, factor = PHYSICAL_UNITS[unit]
        return (dimension, v * factor)
    if unit is not None:
        unit = unit.lower()
    if pct:
        # 百分比折算为分数后与无单位小数同量纲比较（80% ≡ 0.8）
        return ("plain", v / 100.0)
    if unit in TIME_UNITS:
        return ("time_s", v * TIME_UNITS[unit])
    return ("plain", v)


def parse_qty(text):
    """解析 '48h' / '2 d' / '80%' / '0.001' 形式的取值；失败返回 None。"""
    m = RE_QTY.match(str(text))
    if not m:
        return None
    try:
        return norm_qty(m.group(1).replace("−", "-"),
                        pct=bool(m.group(2)), unit=m.group(3))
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


def value_matches(token, unit, facts_by_val):
    """按归一物理量比较：时间折算为秒，百分比折算为分数。

    facts_by_val 以 norm_qty 返回的 (量纲, 值) 为键；匹配用相对容差。
    """
    tv = to_float(token)
    if tv is None:
        return []
    qty = norm_qty(tv, pct=token.endswith("%"), unit=unit)
    if qty in facts_by_val:
        return facts_by_val[qty]
    return [fact for (dim, value), facts in facts_by_val.items()
            if dim == qty[0] and math.isclose(qty[1], value, rel_tol=1e-9, abs_tol=1e-12)
            for fact in facts]


def norm_text_value(text):
    """字符串取值的宽松比较键：忽略大小写与空白。"""
    return re.sub(r"\s+", "", str(text)).casefold()


def relative_source(path):
    path = path.replace("\\", "/")
    parts = PurePosixPath(path)
    if not path.strip() or parts.is_absolute() or ".." in parts.parts or ":" in path or parts.as_posix() == ".":
        return None
    return parts.as_posix()


def pending_pin(pins, numbers):
    if len(pins) != 1 or len(numbers) != 1:
        return None, "one pinned, named numeric parameter per line is required"
    marker = PIN_LOCATOR.fullmatch(pins[0])
    source = relative_source(marker[1]) if marker else None
    if source is None:
        return None, "expected a relative file and positive line in [@file:line]"
    return (source, int(marker[2])), None


def parameter_keys(name):
    normalized = re.sub(r"[\s_\-]+", "_", name.rsplit(".", 1)[-1].casefold())
    canonical = "learning_rate" if normalized == "lr" else normalized
    return {canonical, *ALIASES.get(canonical, ())}


def audit_parameter_table(path, facts, pins):
    index = {}
    for fact in facts:
        key = (relative_source(fact["source"]), fact["line"])
        index.setdefault(key, []).append(fact)
    verified, issues = [], []
    active = False
    for lineno, raw in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not raw.strip().startswith("|"):
            active = False
            continue
        fields = [part.strip().strip("`") for part in raw.strip().strip("|").split("|")]
        if fields[:3] == ["参数", "取值", "单位"] and len(fields) == 6:
            active = True
            continue
        if not active or all(re.fullmatch(r":?-+:?", field) for field in fields):
            continue
        if len(fields) != 6:
            issues.append({"line": lineno, "reason": "parameter row must contain six cells"})
            continue
        name, value, unit, subject, source, state = fields
        if state == "待作者确认":
            continue
        filename, _, source_line = source.rpartition(":")
        source = relative_source(filename)
        factual = index.get((source, int(source_line)), []) if source and source_line.isdecimal() else []
        recognized_unit = unit if RE_UNIT.fullmatch(unit) else ""
        qty = parse_qty(f"{value} {recognized_unit}")
        matches = [fact for fact in factual if parameter_keys(fact["name"]) & parameter_keys(name)
                   and (parse_qty(fact["value"]) == qty if qty is not None
                        else norm_text_value(fact["value"]) == norm_text_value(value))]
        if not matches or not subject or state not in {"已核对", "冲突"}:
            issues.append({"line": lineno, "parameter": name, "reason": "table row lacks matching evidence or status"})
            continue
        verified.append({"line": lineno, "parameter": name, "source": source, "source_line": int(source_line),
                         "quantity": qty})
    if not verified:
        issues.append({"reason": "no verified rows in the submitted parameter table"})
    for pin in pins:
        if not any(pin["source"] == row["source"] and pin["source_line"] == row["source_line"]
                   and pin["quantity"] == row["quantity"]
                   and parameter_keys(pin["parameter"]) & parameter_keys(row["parameter"]) for row in verified):
            issues.append({"draft_line": pin["line"], "parameter": pin["parameter"],
                           "reason": "pinned manuscript parameter is absent from the verified table"})
    return {"verified_rows": verified, "issues": issues}


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("draft")
    parser.add_argument("facts")
    parser.add_argument("report")
    parser.add_argument("--parameter-table", help="verify the final six-column Markdown parameter table")
    args = parser.parse_args(argv[1:])
    draft_path, facts_path, report_path = args.draft, args.facts, args.report
    inputs = [Path(path).resolve() for path in (draft_path, facts_path, args.parameter_table) if path]
    if Path(report_path).resolve() in inputs:
        parser.error("Report must differ from inputs")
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

    facts_by_val, by_alias, string_facts = {}, {}, []
    for f in facts:
        raw = str(f.get("value", "")).strip()
        qty = parse_qty(raw)
        if qty is None:
            # 非数值事实（仪器型号、设备名等）：按参数名核对草稿中取值是否一致
            string_facts.append(f)
            continue
        facts_by_val.setdefault(qty, []).append(f)
        name = re.sub(r"[\s_\-]+", "_", f["name"].rsplit(".", 1)[-1].casefold())
        if name == "lr":
            name = "learning_rate"
        for alias in (name, *ALIASES.get(name, ())):
            if alias:
                by_alias.setdefault(alias, {}).setdefault(qty, []).append(f)
    if by_alias:
        choices = [r"[\s_-]+".join(map(re.escape, name.split("_")))
                   for name in sorted(by_alias, key=len, reverse=True)]
        parameter = re.compile(r"(?<![A-Za-z0-9_])(?:" + "|".join(choices) + r")(?![A-Za-z0-9_])", re.I)
    else:
        parameter = None

    sourced, unsourced, acknowledged, value_only = [], [], [], []
    scoped_matches, scoped_conflicts = [], []
    scoped_fact_keys = set()
    pinned_matches, pin_issues = [], []
    pinned_fact_keys = set()
    for i, line in enumerate(draft_lines, 1):
        if RE_ACK.search(line):
            bucket = acknowledged
        else:
            bucket = None
        pins = PIN_TOKEN.findall(line.rstrip("\r\n"))
        scan = RE_CITATION.sub("", RE_HEADING_NUM.sub("", PIN_TOKEN.sub("", line)))
        names = list(parameter.finditer(scan)) if parameter else []
        numbers = list(RE_NUM.finditer(scan))
        pin = None
        if pins:
            pin, issue = pending_pin(pins, numbers)
            if issue:
                pin_issues.append({"line": i, "reason": issue, "markers": pins})
                continue
        for m in numbers:
            token = m.group(1)
            unit_m = None if token.endswith("%") else RE_UNIT.match(scan, m.end())
            unit = unit_m.group(1) if unit_m else None
            label = next((name for name in reversed(names) if name.end() <= m.start()
                          and PARAMETER_LINK.fullmatch(scan[name.end():m.start()])), None)
            key = re.sub(r"[\s_\-]+", "_", label[0].casefold()) if label else None
            hit = value_matches(token, unit, by_alias[key] if key else facts_by_val)
            rec = {"token": token, "line": i,
                   "context": line.strip()[:160]}
            if unit:
                rec["unit"] = unit
            prefix = ROLE_PREFIX.search(scan[:label.start()]) if label else None
            if prefix:
                role = prefix.lastgroup
                rec.update(parameter=label[0], required_source_kind=role)
                allowed = [fact for fact in hit if fact.get("kind") == role]
                if hit and not allowed and bucket is None:
                    rec["available_source_kinds"] = sorted({fact.get("kind", "unknown") for fact in hit})
                    scoped_conflicts.append(rec)
                hit = allowed
            if pin:
                exact = [fact for fact in hit if label is not None and
                         (relative_source(fact["source"]), fact["line"]) == pin]
                if not exact:
                    pin_issues.append({"line": i, "parameter": label[0] if label else None,
                                       "token": token, "source": pin[0], "source_line": pin[1],
                                       "reason": "pinned source does not attest this named value and source role"})
                    continue
                hit = exact
                pinned_matches.append({"line": i, "parameter": label[0], "token": token,
                                       "source": pin[0], "source_line": pin[1],
                                       "quantity": norm_qty(to_float(token), pct=token.endswith("%"), unit=unit)})
                pinned_fact_keys.update((fact["norm"], pin[0], parse_qty(fact["value"])) for fact in exact)
            if hit:
                if prefix:
                    scoped_matches.append(rec)
                    scoped_fact_keys.update((fact["norm"], role, parse_qty(fact["value"])) for fact in hit)
                rec["source"] = ["%s:%s (%s=%s)" % (h["source"], h["line"],
                                                    h["name"], h["value"])
                                 for h in hit[:3]]
                sourced.append(rec)
                if label is None:
                    value_only.append(rec)
            elif bucket is acknowledged:
                acknowledged.append(rec)
            else:
                if label is not None:
                    rec["parameter"] = label[0]
                unsourced.append(rec)

    by_norm = {}
    for f in facts:
        # 冲突聚类以归一物理量为键：48 h 与 2 d 同值不冲突，48 h 与 3 d 冲突
        qty = parse_qty(f.get("value", ""))
        cluster = "qty:%s:%r" % qty if qty else "raw:%s" % norm_text_value(f.get("value", ""))
        by_norm.setdefault(f["norm"], {}).setdefault(cluster, []).append(f)
    conflicts = []
    re_addr = re.compile(r"待作者确认|待确认|冲突|conflict", re.I)
    for norm, clusters in sorted(by_norm.items()):
        vals = {}
        for cluster, flist in clusters.items():
            for f in flist:
                vals.setdefault(str(f["value"]), []).append(f)
        if len(clusters) <= 1:
            continue
        # 草稿中同一行同时提到该参数名与并置/待确认标记 → 视为已处置
        names = {norm, norm.replace("_", " "), norm.replace("_", "-")}
        names |= {f["name"].lower() for v in vals.values() for f in v}
        explicitly_unresolved = any(
            any(n in line.lower() for n in names) and re_addr.search(line)
            for line in draft_lines)
        by_kind = {}
        for group in vals.values():
            for fact in group:
                by_kind.setdefault(fact.get("kind"), set()).add(parse_qty(fact["value"]))
        scoped = len(by_kind) > 1 and all(
            kind in SOURCE_ROLES and len(values) == 1
            and all(value is not None and (norm, kind, value) in scoped_fact_keys for value in values)
            for kind, values in by_kind.items())
        values_by_file = {}
        for flists in vals.values():
            for fact in flists:
                filepath = relative_source(fact["source"])
                if filepath:
                    values_by_file.setdefault(filepath, set()).add(parse_qty(fact["value"]))
        pinned_values = {next(iter(values)) for filepath, values in values_by_file.items()
                         if len(values) == 1 and (norm, filepath, next(iter(values))) in pinned_fact_keys}
        pinned = len(pinned_values) == len(clusters)
        conflicts.append({
            "name": norm,
            "values": {v: ["%s:%s" % (f["source"], f["line"])
                           for f in flists[:4]]
                       for v, flists in vals.items()},
            "addressed": explicitly_unresolved or scoped or pinned,
            "distinguished_by_source_role": scoped,
            "distinguished_by_pinned_sources": pinned,
        })
    open_conflicts = [c for c in conflicts if not c["addressed"]]

    # --- 字符串事实核对：草稿提到参数名但取值与事实不符 ---
    # 例：事实 instrument=QExactiveHF，草稿写"仪器为 Agilent6545" -> 冲突。
    draft_norm = norm_text_value("".join(draft_lines))
    string_conflicts = []
    by_str_name = {}
    for f in string_facts:
        name = re.sub(r"[\s_\-]+", "_", f["name"].rsplit(".", 1)[-1].casefold())
        if name == "lr":
            name = "learning_rate"
        by_str_name.setdefault(name, []).append(f)
    for name, flist in sorted(by_str_name.items()):
        variants = {name, name.replace("_", " "), name.replace("_", "-"),
                    *(a for a in ALIASES.get(name, ()) if a)}
        mentioned = any(v and v.casefold() in "".join(draft_lines).casefold()
                        for v in variants)
        if not mentioned:
            continue
        values = {norm_text_value(f["value"]) for f in flist}
        if values & {draft_norm} or any(v in draft_norm for v in values):
            continue
        hit_line = next((i for i, line in enumerate(draft_lines, 1)
                         if any(v and v.casefold() in line.casefold()
                                for v in variants)), 0)
        addressed = bool(hit_line and re_addr.search(draft_lines[hit_line - 1]))
        string_conflicts.append({
            "name": name,
            "expected_values": sorted({str(f["value"]) for f in flist}),
            "source": ["%s:%s (%s=%s)" % (f["source"], f["line"], f["name"], f["value"])
                       for f in flist[:4]],
            "draft_line": hit_line,
            "addressed": addressed,
        })
    open_string_conflicts = [c for c in string_conflicts if not c["addressed"]]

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
        "value_only_matches_needing_review": value_only,
        "source_role_matches": scoped_matches,
        "source_role_mismatches": scoped_conflicts,
        "pinned_evidence_matches": pinned_matches,
        "source_pin_issues": pin_issues,
        "acknowledged_numbers": acknowledged[:50],
        "conflicts": conflicts,
        "open_conflicts": len(open_conflicts),
        "string_conflicts": string_conflicts,
        "open_string_conflicts": len(open_string_conflicts),
        "element_coverage": coverage,
        "missing_elements": missing,
    }
    table_issues = []
    if args.parameter_table:
        try:
            report["parameter_table"] = audit_parameter_table(args.parameter_table, facts, pinned_matches)
        except (OSError, ValueError) as error:
            parser.exit(2, f"Could not review parameter table: {error}\n")
        table_issues = report["parameter_table"]["issues"]
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    sys.stdout.write(
        "sourced=%d unsourced=%d acknowledged=%d conflicts=%d (open=%d) "
        "string_conflicts=%d (open=%d) missing=%s\n"
        % (len(sourced), len(unsourced), len(acknowledged), len(conflicts),
           len(open_conflicts), len(string_conflicts), len(open_string_conflicts),
           ",".join(missing) if missing else "none"))
    return 1 if (unsourced or pin_issues or open_conflicts or open_string_conflicts or missing or table_issues) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
