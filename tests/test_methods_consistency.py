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
