#!/usr/bin/env python3
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from loop_short_story.evidence import analyze_content_bundle
from loop_short_story.literary_gates import validate_literary_bundle, validate_sop_contracts
from loop_short_story.model import CONTENT_ROLES
from loop_short_story.storage import load_state, read_json, write_json
from loop_short_story.workflow import record_content_review
from test_quality_routing import bootstrap, write_content_bundle


def make_case(root: Path, name: str, four_dimensions: set[str] | None = None) -> tuple[Path, Path]:
    project = bootstrap(root, name)
    directory = root / f"{name}-review"
    write_content_bundle(project, directory, name, four_dimensions or set())
    return project, directory


def context(project: Path, directory: Path) -> tuple[Path, str, dict, list[dict], list[dict]]:
    state = load_state(project)
    draft_rel = state["current_draft"]
    draft = project / draft_rel
    scores: dict[str, int] = {}
    claims: list[dict] = []
    reviewers: list[dict] = []
    for role in CONTENT_ROLES:
        report = read_json(directory / f"{role}.json")
        scores.update(report["scores"])
        claims.extend(report["claims"])
        reviewers.append(report["reviewer"])
    return draft, draft_rel, scores, claims, reviewers


def validate_gate(project: Path, directory: Path, score_overrides: dict[str, int] | None = None) -> dict:
    draft, draft_rel, scores, claims, reviewers = context(project, directory)
    scores.update(score_overrides or {})
    return validate_literary_bundle(
        directory, draft_rel, draft, scores, claims, reviewers, "multi_agent", set()
    )


def test_negative_contracts(root: Path) -> None:
    input_project, input_directory = make_case(root, "cold-reader-input-contract")
    unknown_reference = read_json(input_directory / "cold-reader-1.json")
    unknown_reference["issue_scan"]["numbers"] = ["CR1-99"]
    write_json(input_directory / "cold-reader-1.json", unknown_reference)
    unknown_outcome = validate_gate(input_project, input_directory)
    assert not unknown_outcome["ok"]
    assert any("issue_scan.numbers" in error for error in unknown_outcome["errors"])

    tampered_project, tampered_directory = make_case(root, "cold-reader-input-tamper")
    task_input = read_json(tampered_directory / "review-input-cold-reader-1.json")
    task_input["reserved_confusions"][0]["id"] = "CR1-99"
    write_json(tampered_directory / "review-input-cold-reader-1.json", task_input)
    tampered_outcome = validate_gate(tampered_project, tampered_directory)
    assert not tampered_outcome["ok"]
    assert any("review_input" in error for error in tampered_outcome["errors"])

    missing_project, missing_directory = make_case(root, "cold-reader-input-missing")
    (missing_directory / "review-input-cold-reader-1.json").unlink()
    missing_outcome = validate_gate(missing_project, missing_directory)
    assert not missing_outcome["ok"]
    assert any("missing immutable review input contract" in error for error in missing_outcome["errors"])

    reverse_project, reverse = make_case(root, "reverse-time")
    report = read_json(reverse / "literary-gates.json")
    choice = report["timeline"]["choices"][0]
    choice["basis_event_ids"] = ["E3"]
    choice["causal_status"] = "reverse_causality"
    choice["diagnosis"] = "选择依据来自正文后续才发生的事件，构成逆时间因果"
    write_json(reverse / "literary-gates.json", report)
    high_score = validate_gate(reverse_project, reverse)
    assert not high_score["ok"]
    assert any("causal_logic must be at most 3" in error for error in high_score["errors"])
    capped = validate_gate(reverse_project, reverse, {"causal_logic": 3})
    assert capped["ok"] and not capped["gate_passed"]
    assert any(item["rule_id"] == "P2-TIMELINE" for item in capped["blockers"])

    object_project, object_drift = make_case(root, "torn-bag-cap")
    report = read_json(object_drift / "literary-gates.json")
    check = next(item for item in report["drift"]["checks"] if item["category"] == "object_state")
    check["status"] = "critical_drift"
    check["semantic_comparison"] = "正文先写袋装物已被撕开，后文却写拧回盖子，物件状态无法连续"
    write_json(object_drift / "literary-gates.json", report)
    outcome = validate_gate(object_project, object_drift)
    assert outcome["ok"] and not outcome["gate_passed"]
    assert any(item["id"] == "LIT-DRIFT-object_state" for item in outcome["blockers"])

    order_project, order_drift = make_case(root, "choice-order-drift")
    report = read_json(order_drift / "literary-gates.json")
    check = next(item for item in report["drift"]["checks"] if item["category"] == "choice_order")
    check["status"] = "critical_drift"
    check["semantic_comparison"] = "正文把决定性选择移到后果之后，改变了批准架构中的关键选择顺序"
    write_json(order_drift / "literary-gates.json", report)
    outcome = validate_gate(order_project, order_drift)
    assert outcome["ok"] and not outcome["gate_passed"]

    coincidence_project, coincidence = make_case(root, "coincidence-mechanism")
    report = read_json(coincidence / "literary-gates.json")
    alternative = report["alternatives"]["tests"][0]
    alternative["disposition"] = "equally_plausible"
    alternative["affected_dimension"] = "promise_payoff"
    alternative["rationale"] = "正文没有排除外力巧合，竞争解释与承诺机制同样合理"
    write_json(coincidence / "literary-gates.json", report)
    high_score = validate_gate(coincidence_project, coincidence)
    assert not high_score["ok"]
    assert any("promise_payoff must be at most 3" in error for error in high_score["errors"])
    capped = validate_gate(coincidence_project, coincidence, {"promise_payoff": 3})
    assert capped["ok"] and not capped["gate_passed"]
    assert any(item["rule_id"] == "P2-ALT" for item in capped["blockers"])

    binding_project, binding = make_case(root, "misbound-evidence")
    report = read_json(binding / "literary-gates.json")
    report["claim_bindings"][0]["diagnosis_supported"] = False
    report["claim_bindings"][0]["rationale"] = "引文真实存在，但语义不能支持该诊断，属于证据错绑"
    write_json(binding / "literary-gates.json", report)
    outcome = validate_gate(binding_project, binding)
    assert not outcome["ok"]
    assert any("does not support its diagnosis" in error for error in outcome["errors"])

    noop_project, noop = make_case(root, "noop-safe", {"prose_naturalness"})
    prose = read_json(noop / "prose.json")
    opportunity = next(item for item in prose["claims"] if item["verdict"] == "opportunity")
    opportunity["minimal_action"] = "无需修改，保持当前完整句不变即可"
    write_json(noop / "prose.json", prose)
    state = load_state(noop_project)
    analyzed = analyze_content_bundle(
        noop,
        state["current_draft"],
        noop_project / state["current_draft"],
        "multi_agent",
        read_json(noop_project / "story_spec.json")["quality_policy"],
    )
    assert not analyzed["ok"]
    assert any("no-op" in error for error in analyzed["errors"])


def test_cold_reader_lock_gate(root: Path) -> None:
    project, directory = make_case(root, "cold-reader-break")
    cold = read_json(directory / "cold-reader-2.json")
    issue = cold["top_confusions"][0]
    issue["kind"] = "causal_break"
    issue["description"] = "选择与后果之间缺少可见桥梁，首次阅读无法重建因果链"
    issue["blocking"] = True
    cold["lock_recommendation"] = "block"
    cold["issue_scan"] = {"numbers": [], "space": [], "objects": [], "dialogue": []}
    write_json(directory / "cold-reader-2.json", cold)
    gate = validate_gate(project, directory)
    assert gate["ok"] and not gate["gate_passed"]
    assert any(item["rule_id"] == "P2-COLD" for item in gate["blockers"])
    outcome = record_content_review(str(project), str(directory))
    assert outcome["ok"] and outcome["stage"] == "revision_required", outcome
    assert not (project / "copyedit" / "lock.json").exists()


def test_normal_controls(root: Path) -> None:
    project, directory = make_case(root, "normal-controls")
    literary = read_json(directory / "literary-gates.json")
    number_check = next(item for item in literary["drift"]["checks"] if item["category"] == "number")
    number_check["status"] = "minor_noncausal"
    number_check["semantic_comparison"] = "场景压缩改变了非关键数字的呈现方式，但不改变事件顺序、选择或结尾含义"
    literary["alternatives"]["tests"][0]["disposition"] = "weakened"
    literary["alternatives"]["tests"][0]["rationale"] = "核心结论有行动证据，结尾只保留不影响该结论的合理开放余韵"
    write_json(directory / "literary-gates.json", literary)

    cold = read_json(directory / "cold-reader-1.json")
    kinds = ("ellipsis", "dialect", "intentional_repetition")
    descriptions = (
        "省略句的主语可由紧邻动作恢复，首次阅读不需要回读",
        "方言对白与人物身份一致，归属和实际含义都清楚",
        "重复句式承担节奏和证据累积功能，不是无意复写",
    )
    for item, kind, description in zip(cold["top_confusions"], kinds, descriptions):
        item["kind"] = kind
        item["description"] = description
        item["blocking"] = False
    cold["issue_scan"] = {"numbers": [], "space": [], "objects": [], "dialogue": []}
    cold["strongest_alternative"]["disposition"] = "weakened"
    cold["strongest_alternative"]["rationale"] = "正文削弱竞争解释，同时保留不影响核心因果的开放性结尾"
    cold["issue_scan"] = {"numbers": [], "space": [], "objects": [], "dialogue": []}
    write_json(directory / "cold-reader-1.json", cold)

    gate = validate_gate(project, directory)
    assert gate["ok"] and gate["gate_passed"], gate
    state = load_state(project)
    analyzed = analyze_content_bundle(
        directory,
        state["current_draft"],
        project / state["current_draft"],
        "multi_agent",
        read_json(project / "story_spec.json")["quality_policy"],
    )
    assert analyzed["ok"] and analyzed["qualified"], analyzed


def run() -> None:
    sop = validate_sop_contracts()
    assert sop["ok"], sop
    with tempfile.TemporaryDirectory(prefix="loop-short-story-literary-gates-") as temporary:
        root = Path(temporary)
        test_negative_contracts(root)
        test_cold_reader_lock_gate(root)
        test_normal_controls(root)
    print(json.dumps({
        "ok": True,
        "literary_gates": "passed",
        "negative_cases": 7,
        "normal_controls": 5,
        "sop_contracts": 6,
    }, ensure_ascii=False))


if __name__ == "__main__":
    run()
