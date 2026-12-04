#!/usr/bin/env python3
"""从实验材料中抽取参数候选事实，输出 facts.jsonl。

每行一个 JSON 对象:
  {"name": 原始名称, "norm": 归一化名称, "value": 取值字符串,
   "kind": config|code_default|cli_arg|log_kv|doc_kv,
   "source": 相对路径, "line": 行号, "context": 原始行片段}

用法: python extract_facts.py <材料目录> <输出.jsonl>
退出码: 0 成功; 2 输入或环境错误。
仅依赖标准库; 若环境装有 PyYAML 则用于 .yaml/.yml，否则使用内置简化解析。
脚本输出为候选事实，Agent 必须抽样人工核对后再写入正文。
"""
import json
import os
import re
import sys

from scan_materials import CATEGORIES, SKIP_DIRS, classify

MAX_TEXT_BYTES = 2 * 1024 * 1024
TEXT_CATS = ("config", "code", "log", "data_doc")

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None

RE_CLI = re.compile(r"--?([A-Za-z][\w\-]{1,40})\s*[= ]\s*([^\s,;'\"]+)")
RE_KV = re.compile(r"^\s*([A-Za-z_][\w.\-]{0,60})\s*[=:]\s*([^\s#;,'\"][^\s#;,]*)")
RE_ARGPARSE = re.compile(
    r"add_argument\(\s*['\"](--?[\w\-]+)['\"](.*?)default\s*=\s*([^,)]+)", re.S)
RE_KV_SEARCH = re.compile(r"([A-Za-z_][\w.\-]{1,40})\s*=\s*([^\s,;\)\]]{1,80})")
RE_COMMENT = re.compile(r"^\s*(#|//|%)")


def norm_name(name):
    return re.sub(r"[\-.\s]+", "_", name.strip().lower()).strip("_")


def clean_value(val):
    return val.strip().strip(",").strip("'\"")


def emit(facts, seen, name, value, kind, rel, lineno, context):
    name = name.strip()
    value = clean_value(value)
    if not name or value == "" or len(value) > 120:
        return
    key = (norm_name(name), value, rel, lineno)
    if key in seen:
        return
    seen.add(key)
    facts.append({
        "name": name, "norm": norm_name(name), "value": value,
        "kind": kind, "source": rel, "line": lineno,
        "context": context.strip()[:200],
    })


def flatten(obj, prefix, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            flatten(v, "%s.%s" % (prefix, k) if prefix else str(k), out)
    elif isinstance(obj, list):
        if len(obj) <= 8 and all(not isinstance(x, (dict, list)) for x in obj):
            out.append((prefix, ",".join(str(x) for x in obj)))
    else:
        out.append((prefix, obj))


def parse_yaml_fallback(text):
    """简化 YAML 解析: 仅处理缩进式 key: value（标量），忽略列表与多行块。"""
    pairs = []
    stack = []  # (indent, key)
    for raw in text.splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        m = re.match(r"^(\s*)([A-Za-z0-9_.\-]+)\s*:\s*(.*)$", raw)
        if not m:
            continue
        indent = len(m.group(1).replace("\t", "    "))
        key, val = m.group(2), m.group(3).strip()
        while stack and stack[-1][0] >= indent:
            stack.pop()
        full = ".".join([s[1] for s in stack] + [key])
        if val:
            pairs.append((full, val))
        else:
            stack.append((indent, key))
    return pairs


def parse_structured(path, rel, facts, seen):
    ext = os.path.splitext(path)[1].lower()
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return False
    pairs = []
    if ext == ".json":
        try:
            flatten(json.loads(text), "", pairs)
        except ValueError:
            return False
    elif ext in (".yaml", ".yml"):
        if yaml is not None:
            try:
                flatten(yaml.safe_load(text), "", pairs)
            except Exception:
                pairs = parse_yaml_fallback(text)
        else:
            pairs = parse_yaml_fallback(text)
    elif ext == ".toml":
        try:
            import tomllib
            flatten(tomllib.loads(text), "", pairs)
        except Exception:
            pairs = []
            for raw in text.splitlines():
                m = re.match(r"^\s*([A-Za-z0-9_.\-]+)\s*=\s*(.+?)\s*$", raw)
                if m and not raw.strip().startswith("#"):
                    pairs.append((m.group(1), m.group(2)))
    elif ext in (".ini", ".cfg", ".conf", ".properties"):
        import configparser
        parser = configparser.ConfigParser()
        try:
            parser.read_string(text)
            for sec in parser.sections():
                for k, v in parser.items(sec):
                    pairs.append(("%s.%s" % (sec, k), v))
        except Exception:
            for raw in text.splitlines():
                m = re.match(r"^\s*([A-Za-z0-9_.\-]+)\s*[=:]\s*(.+?)\s*$", raw)
                if m and not raw.strip().startswith(("#", ";", "[")):
                    pairs.append((m.group(1), m.group(2)))
    else:
        return False

    # 尽力回定位每个键在源文件中的行号（结构化解析本身不带行号）；
    # 定位不到保持 0，并在调用方如实可见。
    lines = text.splitlines()
    used_lines = set()

    def find_lineno(key, val):
        last = re.escape(key.rsplit(".", 1)[-1])
        pat = re.compile(r"^\s*[\"']?%s[\"']?\s*[:=]" % last)
        vstr = str(val)
        for i, raw in enumerate(lines, 1):
            if i in used_lines:
                continue
            if pat.search(raw) and (not vstr or vstr in raw):
                used_lines.add(i)
                return i
        return 0

    for key, val in pairs:
        emit(facts, seen, key, str(val), "config", rel, find_lineno(key, val),
             "%s = %s" % (key, val))
    return True


def scan_lines(path, rel, cat, facts, seen):
    kind = {"code": "code_default", "log": "log_kv", "data_doc": "doc_kv",
            "config": "config"}.get(cat, "doc_kv")
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()
    except OSError:
        return
    text = "".join(lines)
    if cat == "code" and path.endswith(".py"):
        for m in RE_ARGPARSE.finditer(text):
            lineno = text[:m.start(2)].count("\n") + 1
            emit(facts, seen, m.group(1), m.group(3), "code_default", rel,
                 lineno, lines[lineno - 1] if lineno <= len(lines) else m.group(0)[:200])
    for i, raw in enumerate(lines, 1):
        line = raw.rstrip("\n")
        if not line.strip() or RE_COMMENT.match(line):
            continue
        for m in RE_CLI.finditer(line):
            emit(facts, seen, m.group(1), m.group(2), "cli_arg", rel, i, line)
        if cat == "log":
            for m in RE_KV_SEARCH.finditer(line):
                emit(facts, seen, m.group(1), m.group(2), kind, rel, i, line)
        else:
            m = RE_KV.match(line)
            if m:
                emit(facts, seen, m.group(1), m.group(2), kind, rel, i, line)


def write_evidence_table(path, facts):
    """Put each candidate value next to its source and source category."""
    def cell(value):
        return " ".join(str(value).split()).replace("|", r"\|")

    rows = ["# 方法参数证据表", "", "| 参数 | 原始取值 | 材料类型 | 定位 |",
            "| --- | --- | --- | --- |"]
    for fact in sorted(facts, key=lambda item: (item["norm"], item["source"], item["line"], item["value"])):
        locator = f"{fact['source']}:{fact['line']}" if fact["line"] else f"{fact['source']}（行号未定位）"
        rows.append("| " + " | ".join(map(cell, (fact["name"], fact["value"], fact["kind"], locator))) + " |")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(rows) + "\n")


def main(argv):
    if len(argv) not in (3, 5) or (len(argv) == 5 and argv[3] != "--evidence-table"):
        sys.stderr.write("usage: extract_facts.py <materials_dir> <out.jsonl> [--evidence-table <table.md>]\n")
        return 2
    root, out_path = argv[1], argv[2]
    table_path = argv[4] if len(argv) == 5 else None
    if table_path and os.path.normcase(os.path.realpath(table_path)) == os.path.normcase(os.path.realpath(out_path)):
        sys.stderr.write("error: evidence table and JSONL output need different paths\n")
        return 2
    if not os.path.isdir(root):
        sys.stderr.write("error: not a directory: %s\n" % root)
        return 2

    facts, seen = [], set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root)
            cat = classify(full)
            if cat not in TEXT_CATS:
                continue
            try:
                if os.path.getsize(full) > MAX_TEXT_BYTES:
                    continue
            except OSError:
                continue
            if cat == "config" and parse_structured(full, rel, facts, seen):
                continue
            scan_lines(full, rel, cat, facts, seen)

    with open(out_path, "w", encoding="utf-8") as fh:
        for f in facts:
            fh.write(json.dumps(f, ensure_ascii=False) + "\n")
    if table_path:
        write_evidence_table(table_path, facts)
    sys.stdout.write("extracted %d candidate facts (pyyaml: %s)\n"
                     % (len(facts), "yes" if yaml else "no"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
