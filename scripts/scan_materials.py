#!/usr/bin/env python3
"""盘点实验材料目录，按类别输出 materials.json。

用法: python scan_materials.py <材料目录> <输出.json>
退出码: 0 成功; 2 输入或环境错误。
仅依赖 Python 标准库。
"""
import json
import os
import sys

CATEGORIES = {
    "config": {".yaml", ".yml", ".json", ".ini", ".cfg", ".toml", ".conf", ".properties"},
    "code": {".py", ".sh", ".bash", ".r", ".m", ".ipynb", ".js", ".ts", ".java", ".cpp", ".c", ".h", ".go"},
    "log": {".log", ".out", ".err"},
    "data_doc": {".csv", ".tsv", ".md", ".txt", ".rst"},
    "doc": {".pdf", ".docx", ".doc", ".tex", ".pptx"},
}
SPECIAL_NAMES = {
    "readme": "data_doc", "license": "data_doc", "dockerfile": "config",
    "makefile": "config", "requirements": "config", "environment": "config",
}
SKIP_DIRS = {".git", ".svn", "node_modules", "__pycache__", ".idea", ".vscode", "venv", ".venv", "env"}
MAX_TEXT_BYTES = 2 * 1024 * 1024  # 超过则只记元信息，不统计行数


def classify(path):
    name = os.path.basename(path).lower()
    stem = os.path.splitext(name)[0]
    if stem in SPECIAL_NAMES:
        return SPECIAL_NAMES[stem]
    ext = os.path.splitext(name)[1]
    for cat, exts in CATEGORIES.items():
        if ext in exts:
            return cat
    return "other"


def main(argv):
    if len(argv) != 3:
        sys.stderr.write("usage: scan_materials.py <materials_dir> <out.json>\n")
        return 2
    root, out_path = argv[1], argv[2]
    if not os.path.isdir(root):
        sys.stderr.write("error: not a directory: %s\n" % root)
        return 2

    files = []
    warnings = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root)
            try:
                size = os.path.getsize(full)
            except OSError as exc:
                warnings.append("unreadable: %s (%s)" % (rel, exc))
                continue
            cat = classify(full)
            entry = {"path": rel, "category": cat, "size_bytes": size}
            if cat in ("config", "code", "log", "data_doc") and size <= MAX_TEXT_BYTES:
                try:
                    with open(full, "r", encoding="utf-8", errors="replace") as fh:
                        entry["lines"] = sum(1 for _ in fh)
                except OSError as exc:
                    warnings.append("read failed: %s (%s)" % (rel, exc))
            files.append(entry)

    by_cat = {}
    for e in files:
        by_cat[e["category"]] = by_cat.get(e["category"], 0) + 1
    for cat in ("config", "code", "log"):
        if by_cat.get(cat, 0) == 0:
            warnings.append("category missing: %s" % cat)
    if not files:
        warnings.append("no readable files found")

    result = {
        "root": os.path.abspath(root),
        "file_count": len(files),
        "by_category": by_cat,
        "files": files,
        "warnings": warnings,
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    sys.stdout.write("scanned %d files; categories: %s; warnings: %d\n"
                     % (len(files), json.dumps(by_cat, ensure_ascii=False), len(warnings)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
