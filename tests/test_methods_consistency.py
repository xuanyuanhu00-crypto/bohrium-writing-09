# -*- coding: utf-8 -*-
"""writing-09 方法与实验一致性回归。

验收点（对应任务）：
  * 批大小与随机种子取值互换 -> 检出（参数名级匹配，值虽在库中但挂错名）；
  * 同一参数在两个运行配置中取值不同 -> CONFLICT，报告保留参数名、值、
    运行条件（来源文件）与原始文件行号；
  * 只匹配到数字的结果列入 value_only_matches_needing_review 待复核；
  * 正确案例退出码 0；
  * 结构化配置抽取的事实保留原始行号与单位。

运行：python -m pytest tests/ -v   （仅依赖标准库）
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)

import w09_fixture as fb  # noqa: E402


def run_pipeline(tmp_path, draft_text, with_run_b=False):
    materials = fb.build_materials(tmp_path / "materials", with_run_b=with_run_b)
    facts = tmp_path / "facts.jsonl"
    draft = fb.write_draft(tmp_path / "draft.md", draft_text)
    report = tmp_path / "report.json"

    p1 = subprocess.run([sys.executable,
                         os.path.join(SCRIPTS, "extract_facts.py"),
                         materials, str(facts)],
                        capture_output=True, text=True)
    assert p1.returncode == 0, p1.stderr
    p2 = subprocess.run([sys.executable,
                         os.path.join(SCRIPTS, "check_consistency.py"),
                         str(draft), str(facts), str(report)],
                        capture_output=True, text=True)
    fact_list = [json.loads(l) for l in
                 facts.read_text(encoding="utf-8").splitlines() if l.strip()]
    return p2, json.loads(report.read_text(encoding="utf-8")), fact_list


def test_correct_case_passes(tmp_path):
    proc, rep, _ = run_pipeline(tmp_path, fb.DRAFT_OK)
    assert proc.returncode == 0, (proc.stdout, rep.get("unsourced_numbers"))
    assert rep["numbers"]["unsourced"] == 0
    assert rep["missing_elements"] == []


def test_run_claim_cannot_use_only_a_config_value(tmp_path):
    proc, report, _ = run_pipeline(tmp_path, fb.DRAFT_OK.replace("训练轮数设为 100", "实际运行训练轮数设为 100"))
    assert proc.returncode == 1
    assert any(item["parameter"] == "训练轮数" and item["available_source_kinds"] == ["config"]
               for item in report["source_role_mismatches"])


def test_distinct_logged_value_and_config_are_preserved_without_open_conflict(tmp_path):
    base = fb.build_materials(tmp_path / "materials")
    (tmp_path / "materials/logs/train.log").write_text(fb.TRAIN_LOG + "epochs=80\n", encoding="utf-8")
    facts, draft, report = (tmp_path / name for name in ("facts.jsonl", "draft.md", "report.json"))
    draft.write_text(fb.DRAFT_OK.replace("训练轮数设为 100。", "配置训练轮数设为 100。\n实际运行训练轮数为 80。"),
                     encoding="utf-8")
    proc = subprocess.run([sys.executable, os.path.join(SCRIPTS, "extract_facts.py"), base, str(facts)],
                          capture_output=True)
    assert proc.returncode == 0, proc.stderr
    proc = subprocess.run([sys.executable, os.path.join(SCRIPTS, "check_consistency.py"), str(draft), str(facts), str(report)],
                          capture_output=True)
    checked = json.loads(report.read_text(encoding="utf-8"))
    assert proc.returncode == 0, checked
    assert any(row["name"] == "epochs" and row["distinguished_by_source_role"] for row in checked["conflicts"])


def test_distinct_runs_can_be_reported_by_correct_source_and_reject_swapped_sources(tmp_path):
    correct = fb.DRAFT_OK.replace("批大小设为 32，", "运行 A 的配置批大小为 32 [@configs/run-a.yaml:2]。\n"
                                "运行 B 的配置批大小为 64 [@configs/run-b.yaml:2]。\n")
    clean, report, _ = run_pipeline(tmp_path, correct, with_run_b=True)
    assert clean.returncode == 0, report
    assert [claim["source"] for claim in report["pinned_evidence_matches"]] == ["configs/run-a.yaml", "configs/run-b.yaml"]
    assert next(item for item in report["conflicts"] if item["name"] == "batch_size")["distinguished_by_pinned_sources"]
    swapped = correct.replace("32 [@configs/run-a", "64 [@configs/run-a").replace("64 [@configs/run-b", "32 [@configs/run-b")
    rejected, report, _ = run_pipeline(tmp_path, swapped, with_run_b=True)
    assert rejected.returncode == 1
    assert [item["token"] for item in report["source_pin_issues"]] == ["64", "32"]
    assert report["source_role_matches"] == []


def test_evidence_table_retains_both_configuration_sources(tmp_path):
    materials = fb.build_materials(tmp_path / "materials", with_run_b=True)
    table, facts = tmp_path / "evidence.md", tmp_path / "facts.jsonl"
    proc = subprocess.run([sys.executable, os.path.join(SCRIPTS, "extract_facts.py"), materials,
                           str(facts), "--evidence-table", str(table)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    rows = table.read_text(encoding="utf-8").splitlines()
    options = [row for row in rows if "batch_size |" in row and "| config |" in row]
    assert any("| 32 |" in row and "run-a" in row for row in options)
    assert any("| 64 |" in row and "run-b" in row for row in options)


def test_batch_size_seed_swap_detected(tmp_path):
    proc, rep, _ = run_pipeline(tmp_path, fb.DRAFT_SWAPPED)
    assert proc.returncode == 1
    bad = {(u.get("parameter"), u["token"]) for u in rep["unsourced_numbers"]}
    assert ("批大小", "42") in bad, rep["unsourced_numbers"]
    assert ("随机种子", "32") in bad, rep["unsourced_numbers"]


def test_same_parameter_two_run_configs_conflict(tmp_path):
    """run-a 与 run-b 的 batch_size 取值不同：必须报 CONFLICT，并保留
    参数名、两个取值、运行条件（来源文件）与原始行号。"""
    proc, rep, facts = run_pipeline(tmp_path, fb.DRAFT_OK, with_run_b=True)
    assert proc.returncode == 1
    conflicts = {c["name"]: c for c in rep["conflicts"]}
    assert "batch_size" in conflicts, rep["conflicts"]
    c = conflicts["batch_size"]
    assert set(c["values"]) == {"32", "64"}
    locs = [loc for locs in c["values"].values() for loc in locs]
    assert any("run-a.yaml" in l for l in locs), locs
    assert any("run-b.yaml" in l for l in locs), locs
    for loc in locs:
        line_no = int(loc.rsplit(":", 1)[1])
        assert line_no > 0, "结构化配置的事实必须回定位原始行号: %s" % loc
    assert rep["open_conflicts"] >= 1


def test_value_only_match_listed_for_review(tmp_path):
    proc, rep, _ = run_pipeline(tmp_path, fb.DRAFT_VALUE_ONLY)
    review = rep["value_only_matches_needing_review"]
    assert any(r["token"] == "50000" for r in review), review


# 仪器事实：质谱型号写在配置里，草稿写错型号必须报 string_conflicts。
INSTRUMENT_CFG = "instrument: QExactiveHF\nmode: full-scan\n"


def run_with_instrument(tmp_path, draft_text, instrument_cfg=INSTRUMENT_CFG):
    materials = fb.build_materials(tmp_path / "materials")
    with open(tmp_path / "materials" / "configs" / "instrument.yaml", "w",
              encoding="utf-8") as fh:
        fh.write(instrument_cfg)
    facts = tmp_path / "facts.jsonl"
    draft = fb.write_draft(tmp_path / "draft.md", draft_text)
    report = tmp_path / "report.json"
    p1 = subprocess.run([sys.executable,
                         os.path.join(SCRIPTS, "extract_facts.py"),
                         materials, str(facts)], capture_output=True, text=True)
    assert p1.returncode == 0, p1.stderr
    p2 = subprocess.run([sys.executable,
                         os.path.join(SCRIPTS, "check_consistency.py"),
                         str(draft), str(facts), str(report)],
                        capture_output=True, text=True)
    return p2, json.loads(report.read_text(encoding="utf-8"))


def test_instrument_mismatch_flagged(tmp_path):
    """事实 instrument=QExactiveHF，草稿写 Agilent6545 -> string_conflicts。"""
    draft = fb.DRAFT_OK.replace(
        "实验环境：cuda:0，随机种子设为 42。",
        "实验环境：cuda:0，随机种子设为 42。仪器为 Agilent6545。")
    proc, rep = run_with_instrument(tmp_path, draft)
    assert proc.returncode == 1
    sc = [c for c in rep["string_conflicts"] if c["name"] == "instrument"]
    assert sc and not sc[0]["addressed"], rep["string_conflicts"]
    assert sc[0]["expected_values"] == ["QExactiveHF"]
    assert sc[0]["draft_line"] > 0


def test_instrument_correct_value_passes(tmp_path):
    """草稿写对型号（大小写/空白差异容忍）-> 不报字符串冲突。"""
    draft = fb.DRAFT_OK.replace(
        "实验环境：cuda:0，随机种子设为 42。",
        "实验环境：cuda:0，随机种子设为 42。仪器为 QExactive HF。")
    proc, rep = run_with_instrument(tmp_path, draft)
    sc = [c for c in rep["string_conflicts"] if c["name"] == "instrument"]
    assert not sc, rep["string_conflicts"]
    assert proc.returncode == 0, (proc.stdout, rep.get("unsourced_numbers"))


def test_instrument_mismatch_addressed_is_acknowledged(tmp_path):
    """同一行带待确认标记 -> addressed，不计失败。"""
    draft = fb.DRAFT_OK.replace(
        "实验环境：cuda:0，随机种子设为 42。",
        "实验环境：cuda:0，随机种子设为 42。仪器为 Agilent6545。[待作者确认]")
    proc, rep = run_with_instrument(tmp_path, draft)
    sc = [c for c in rep["string_conflicts"] if c["name"] == "instrument"]
    assert sc and sc[0]["addressed"]
    assert rep["open_string_conflicts"] == 0


def test_unit_normalization_equivalent_durations_no_conflict(tmp_path):
    """48 h 与 2 d 等量不同写法：草稿写 2 d 应溯源成功，不判冲突。"""
    log = "[t] duration=48h\n[t] dataset_size=50000\n"
    materials = fb.build_materials(tmp_path / "materials")
    with open(tmp_path / "materials" / "logs" / "extra.log", "w",
              encoding="utf-8") as fh:
        fh.write(log)
    draft = fb.DRAFT_OK.replace(
        "批大小设为 32，学习率设为 0.001，训练轮数设为 100。",
        "批大小设为 32，学习率设为 0.001，训练轮数设为 100，平衡时长为 2 d。")
    facts = tmp_path / "facts.jsonl"
    draft_p = fb.write_draft(tmp_path / "draft.md", draft)
    report = tmp_path / "report.json"
    p1 = subprocess.run([sys.executable, os.path.join(SCRIPTS, "extract_facts.py"),
                         materials, str(facts)], capture_output=True, text=True)
    assert p1.returncode == 0, p1.stderr
    p2 = subprocess.run([sys.executable, os.path.join(SCRIPTS, "check_consistency.py"),
                         str(draft_p), str(facts), str(report)],
                        capture_output=True, text=True)
    rep = json.loads(report.read_text(encoding="utf-8"))
    assert p2.returncode == 0, (p2.stdout, rep.get("unsourced_numbers"),
                                rep.get("conflicts"))
    # 等量不同写法不应在 facts 侧产生冲突
    assert not [c for c in rep["conflicts"] if c["name"] == "duration"]
    # 3 d 与事实 48 h 不同值：必须报 unsourced
    draft_bad = draft.replace("平衡时长为 2 d", "平衡时长为 3 d")
    fb.write_draft(draft_p, draft_bad)
    p3 = subprocess.run([sys.executable, os.path.join(SCRIPTS, "check_consistency.py"),
                         str(draft_p), str(facts), str(report)],
                        capture_output=True, text=True)
    rep = json.loads(report.read_text(encoding="utf-8"))
    assert p3.returncode == 1
    assert any(u["token"] == "3" for u in rep["unsourced_numbers"]), \
        rep["unsourced_numbers"]


def test_percentage_fraction_equivalence(tmp_path):
    """80% 与 0.8 等价；0.5 与 80% 不等价。"""
    materials = fb.build_materials(tmp_path / "materials")
    with open(tmp_path / "materials" / "logs" / "ratio.log", "w",
              encoding="utf-8") as fh:
        fh.write("[t] coverage=80%\n[t] dataset_size=50000\n")
    facts = tmp_path / "facts.jsonl"
    subprocess.run([sys.executable, os.path.join(SCRIPTS, "extract_facts.py"),
                    materials, str(facts)], capture_output=True, text=True,
                   check=True)
    for text, expect_pass in (("覆盖率为 0.8。", True), ("覆盖率为 0.5。", False)):
        draft = fb.DRAFT_OK.replace(
            "批大小设为 32，学习率设为 0.001，训练轮数设为 100。",
            "批大小设为 32，学习率设为 0.001，训练轮数设为 100，" + text)
        draft_p = fb.write_draft(tmp_path / "draft.md", draft)
        report = tmp_path / "report.json"
        p = subprocess.run([sys.executable,
                            os.path.join(SCRIPTS, "check_consistency.py"),
                            str(draft_p), str(facts), str(report)],
                           capture_output=True, text=True)
        rep = json.loads(report.read_text(encoding="utf-8"))
        if expect_pass:
            assert p.returncode == 0, (text, rep.get("unsourced_numbers"))
        else:
            assert p.returncode == 1
            assert any(u["token"] == "0.5" for u in rep["unsourced_numbers"]), \
                rep["unsourced_numbers"]


def test_facts_preserve_line_numbers_and_units(tmp_path):
    _, _, facts = run_pipeline(tmp_path, fb.DRAFT_OK)
    by_name = {f["name"]: f for f in facts}
    assert by_name["batch_size"]["line"] > 0
    assert by_name["batch_size"]["value"] == "32"
    assert by_name["seed"]["value"] == "42"
    # 带单位的取值原样保留（单位不丢）
    timeout = [f for f in facts if f["name"] == "timeout"]
    assert timeout and timeout[0]["value"] == "30s"
    assert timeout[0]["line"] > 0
    # 原始文件行号与来源可回溯
    for f in facts:
        assert f["source"] and "line" in f and "context" in f
def test_final_parameter_table_checks_exact_source_and_shared_body_pins(tmp_path):
    from pathlib import Path

    materials = fb.build_materials(tmp_path / "materials")
    facts = tmp_path / "facts.jsonl"
    draft = fb.write_draft(tmp_path / "draft.md", fb.DRAFT_OK.replace(
        "批大小设为 32，学习率设为 0.001，训练轮数设为 100。",
        "批大小设为 32 [@configs/run-a.yaml:2]。\n学习率设为 0.001，训练轮数设为 100。"))
    report, table = tmp_path / "report.json", tmp_path / "parameters.md"
    subprocess.run([sys.executable, str(Path(SCRIPTS) / "extract_facts.py"), materials, str(facts)], check=True)
    header = "| 参数 | 取值 | 单位 | 作用对象 | 来源（文件:行） | 状态 |\n|---|---|---|---|---|---|\n"
    command = [sys.executable, str(Path(SCRIPTS) / "check_consistency.py"), str(draft), str(facts),
               str(report), "--parameter-table", str(table)]
    table.write_text(header + "| batch_size | 32 | — | train | configs/run-a.yaml:2 | 已核对 |\n", encoding="utf-8")
    subprocess.run(command, check=True)
    table.write_text(header + "| batch_size | 42 | — | train | configs/run-a.yaml:2 | 已核对 |\n", encoding="utf-8")
    assert subprocess.run(command).returncode == 1
    assert json.loads(report.read_text(encoding="utf-8"))["parameter_table"]["issues"]
