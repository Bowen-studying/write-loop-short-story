#!/usr/bin/env python3
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from loop_short_story.model import (
    CLAIM_CONTRACT_VERSION,
    COLD_READER_INPUT_CONTRACT_VERSION,
    CONTENT_ROLES,
    COPYEDIT_ROLES,
    SCHEMA_VERSION,
)
from loop_short_story.evidence import analyze_content_bundle
from loop_short_story.agent_dx import cold_reader_input_contract, cold_reader_input_name
from loop_short_story.schemas import validate_concepts, validate_impact
from loop_short_story.storage import (
    body_paragraphs,
    body_sentence_count,
    content_hash,
    paragraph_sentences,
    read_json,
    load_state,
    value_hash,
    write_json,
)
from loop_short_story.workflow import (
    _validate_candidate_against_lock,
    approve,
    decide,
    init_project,
    record_content_review,
    record_copyedit_review,
    record_draft,
    release,
    status,
    validate_project,
)


def sample_concepts() -> dict:
    candidates = []
    for index in range(1, 4):
        candidates.append({
            "id": f"C{index}",
            "opening_image": f"候选{index}开篇中会自行变化的墙面编号",
            "protagonist_pressure": f"候选{index}主角必须在记录失真前行动",
            "central_choice": f"候选{index}选择相信权威还是主动证据",
            "reader_promise": (
                "一份会改写现实的记录迫使主角验证自己"
                if index == 1 else f"候选{index}的独立阅读承诺"
            ),
            "expected_payoff": f"候选{index}用主动证据排除最强替代解释",
            "feasibility": f"候选{index}只需五场、两人和一个地点即可完成",
            "risks": [f"候选{index}可能过早暴露机制"],
            "reviewer": {
                "instance_id": f"concept-instance-{index}",
                "run_id": f"concept-run-{index}",
                "independence": "host_verified",
            },
        })
    quote_field = {
        "hook_clarity": "opening_image",
        "differentiation": "reader_promise",
        "emotional_pressure": "protagonist_pressure",
        "visual_specificity": "opening_image",
        "short_form_feasibility": "feasibility",
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "candidates": candidates,
        "comparison": {
            "criteria": list(quote_field),
            "scores": {
                item["id"]: {
                    criterion: {"score": 5 if item["id"] == "C1" else 4, "evidence_quote": item[field]}
                    for criterion, field in quote_field.items()
                }
                for item in candidates
            },
            "recommendation": "C1",
            "rationale": "C1的画面、压力和短篇兑现路径最具体。",
        },
        "selection": {
            "selected_id": "C1",
            "selected_by": "author",
            "rationale": "作者选择C1，并接受机制可能提前暴露的风险。",
        },
    }


def sample_architecture() -> dict:
    scenes = []
    shares = [0.15, 0.20, 0.30, 0.25, 0.10]
    phases = ["hook", "pressure", "escalation", "decisive_payoff", "aftertaste"]
    for index in range(5):
        scene_id = f"S{index + 1}"
        scenes.append({
            "id": scene_id,
            "phases": [phases[index]],
            "pre_state": {
                "knowledge": f"进入场景前已知信息{index + 1}",
                "relationship": f"进入场景前关系状态{index + 1}",
                "risk": f"进入场景前风险状态{index + 1}",
            },
            "goal": f"主角完成阶段目标{index + 1}",
            "obstacle": f"阻碍迫使主角改变方案{index + 1}",
            "alternative_actions": [f"主角可以放弃核验方案{index + 1}"],
            "choice": f"主角作出有代价的选择{index + 1}",
            "choice_basis": f"基于前场认知和核心欲望选择方案{index + 1}",
            "counterfactual_without_choice": f"删除选择后无法产生后果{index + 1}",
            "consequence": f"选择造成下一阶段后果{index + 1}",
            "promise_action": f"本场推进阅读承诺{index + 1}",
            "loop_ids": ["L1", "L2"],
            "continuity_refs": ["K1"],
            "state_delta": {"knowledge": f"获得认知{index + 1}", "relationship": "", "risk": ""},
            "next_pull": "下一场必须处理新增后果" if index < 4 else "",
            "target_share": shares[index],
        })
    test = {
        "required_conclusion": "主角的选择造成了最终结果",
        "strongest_alternative": "外力偶然造成结果",
        "decisive_support": "主角主动留下的证据排除了偶然解释",
        "support_scene": "S4",
        "remaining_uncertainty": "结果的长期影响仍可开放",
    }
    loop = lambda identifier, setup, revisit: {
        "id": identifier,
        "question": f"问题{identifier}",
        "progression": [{
            "scene": revisit,
            "evidence_or_pressure": f"{identifier}获得新证据",
            "resulting_action": f"{identifier}证据触发新行动",
            "cost": f"{identifier}行动造成代价",
            "knowledge_delta": f"{identifier}改变主角认知",
        }],
        "resolution": f"解决{identifier}",
        "setup_scene": setup,
        "payoff_scene": "S4",
        "decisive_test": dict(test),
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "promise": {
            "hook": "主角发现只有自己能看见的错误记录",
            "proof": {"scene": "S2", "content": "错误记录确实改变现实"},
            "payoff": {"scene": "S4", "content": "主角用主动证据迫使真相显现"},
            "overdelivery": {"scene": "S5", "content": "选择同时完成情绪结算"},
            "forbidden_drift": ["不得用新幕后人物解释全部异常"],
            "decisive_test": dict(test),
        },
        "loops": [loop("L1", "S1", "S2"), loop("L2", "S2", "S3")],
        "character": {
            "inertia_choice": "继续相信既有记录",
            "inertia_scene": "S2",
            "cost_escalation": [
                {"scene": "S2", "choice": "继续服从错误记录", "cost": "失去第一次核验机会"},
                {"scene": "S3", "choice": "仍拒绝主动证据", "cost": "失去对自身记忆的信任"},
            ],
            "climax_alternatives": ["服从被改写的记录", "承担风险留下主动证据"],
            "decisive_choice": "主动留下不依赖记忆的证据",
            "decisive_choice_scene": "S4",
            "counterfactual_result": "若不作此选择，外力仍会改写记录且真相无法成立",
            "settlement": "接受身份不确定但承担选择后果",
            "emotional_evidence_scene": "S5",
        },
        "continuity": [{
            "id": "K1",
            "category": "time",
            "subject": "事件日期",
            "states": [
                {"scene": "S1", "value": "第一天", "reason": "故事起点"},
                {"scene": "S4", "value": "第四天", "reason": "明确经过三天"},
            ],
        }],
        "scenes": scenes,
    }


def sample_draft() -> str:
    paragraphs = []
    for index in range(1, 46):
        paragraphs.append(
            f"第{index}次灯光掠过门框，他确认墙上的编号仍是{index}。"
            f"他把第{index}轮选择和后果逐字写下，又沿着第{index}段走廊向前，准备核对下一处记录。"
        )
    return "# 墙上的编号\n\n" + "\n\n".join(paragraphs) + "\n"


def make_claim(
    identifier: str,
    dimension: str,
    test_id: str | None,
    layer: str,
    paragraph: int,
    sentence: int,
    quote: str,
) -> dict:
    return {
        "id": identifier,
        "rule_id": f"RULE-{identifier}",
        "dimension": dimension,
        "test_id": test_id,
        "verdict": "supports",
        "severity": "none",
        "location": {"paragraph": paragraph, "sentence": sentence},
        "exact_quote": quote,
        "diagnosis": "当前完整句提供了可定位且可复核的正向证据",
        "counterexample": "若删除这处具体信息，首次阅读者将无法得出同一结论",
        "minimal_action": "保留该证据句及其在因果顺序中的现有位置",
        "confidence": "high",
        "layer": layer,
        "safe_to_attempt": False,
        "regression_risk": "low",
        "gap_to_five": None,
        "expected_gain": 0,
    }


def make_report(project: Path, phase: str, role: str, run: int) -> tuple[dict, list[str]]:
    contracts = CONTENT_ROLES if phase == "content" else COPYEDIT_ROLES
    contract = contracts[role]
    draft_rel = "drafts/v0.md"
    draft = project / draft_rel
    text = draft.read_text(encoding="utf-8")
    paragraphs = body_paragraphs(text)
    claims = []
    dimensions = list(contract["dimensions"])
    tests = list(contract["tests"])
    layer = contract.get("layers", ("prose",))[0]
    content_positions = {
        "causal_logic": [(10, 1), (20, 1), (25, 1)],
        "information_progression": [(5, 2), (35, 2), (38, 2)],
        "topic_differentiation": [(1, 1), (2, 1)],
        "opening_conversion": [(3, 1), (4, 1)],
        "promise_payoff": [(30, 1), (31, 1)],
        "protagonist_agency": [(32, 1), (34, 1)],
        "emotional_impact": [(36, 1), (40, 1)],
        "prose_naturalness": [(12, 2), (22, 2)],
        "ending_aftertaste": [(45, 1), (45, 2)],
    }
    generic_start = 1 + (run - 1) * 8
    positions = {
        dimension: (
            list(content_positions[dimension])
            if phase == "content"
            else [(generic_start + offset * 2, 1), (generic_start + offset * 2 + 1, 2)]
        )
        for offset, dimension in enumerate(dimensions)
    }
    dimension_counts = {dimension: 0 for dimension in dimensions}
    for index, test_id in enumerate(tests):
        dimension = dimensions[index % len(dimensions)]
        pos_index = dimension_counts[dimension]
        if pos_index >= len(positions[dimension]):
            base = positions[dimension][-1][0]
            positions[dimension].append((min(44, base + pos_index), 2))
        paragraph, sentence = positions[dimension][pos_index]
        quote = paragraph_sentences(paragraphs[paragraph - 1])[sentence - 1]
        claims.append(make_claim(
            f"{phase}-{role}-T{index + 1}", dimension, test_id, layer,
            paragraph, sentence, quote,
        ))
        dimension_counts[dimension] += 1
    for dimension in dimensions:
        while dimension_counts[dimension] < 2:
            paragraph, sentence = positions[dimension][dimension_counts[dimension]]
            quote = paragraph_sentences(paragraphs[paragraph - 1])[sentence - 1]
            claims.append(make_claim(
                f"{phase}-{role}-D-{dimension}-{dimension_counts[dimension] + 1}",
                dimension, None, layer, paragraph, sentence, quote,
            ))
            dimension_counts[dimension] += 1
    coverage_anchors = [
        {"paragraph": index, "sentence": 1, "exact_quote": paragraph_sentences(paragraph)[0]}
        for index, paragraph in enumerate(paragraphs, start=1)
    ]
    report = {
        "schema_version": SCHEMA_VERSION,
        "claim_contract_version": CLAIM_CONTRACT_VERSION,
        "phase": phase,
        "role": role,
        "reviewer": {"instance_id": f"{phase}-{role}-instance", "run_id": f"{phase}-run-{run}", "independence": "host_verified"},
        "draft": draft_rel,
        "draft_fingerprint": content_hash(draft),
        "input_scope": list(contract.get("input_scope", ("draft", "copyedit.lock"))),
        "coverage": {"paragraphs": list(range(1, len(body_paragraphs(text)) + 1)), "sentence_count": body_sentence_count(text)},
        "coverage_anchors": coverage_anchors,
        "scores": {dimension: 5 for dimension in dimensions},
        "tests": {test: True for test in tests},
        "claims": claims,
        "summary": "该角色已逐段核对全文，并为每个负责维度提供两处不同位置的完整句证据。",
    }
    return report, [claim["id"] for claim in claims]


def _location(text: str, paragraph: int, sentence: int) -> dict:
    return {
        "paragraph": paragraph,
        "sentence": sentence,
        "exact_quote": paragraph_sentences(body_paragraphs(text)[paragraph - 1])[sentence - 1],
    }


def write_literary_bundle(project: Path, directory: Path, tag: str | None = None) -> None:
    """Create a semantically clean fixture; production reports remain Agent-authored."""
    tag = tag or directory.name
    state = load_state(project)
    draft_rel = state["current_draft"]
    draft = project / draft_rel
    text = draft.read_text(encoding="utf-8")
    spec = read_json(project / "story_spec.json")
    architecture = read_json(project / "architecture.json")
    claims = []
    for role in CONTENT_ROLES:
        report = read_json(directory / f"{role}.json")
        claims.extend(report["claims"])

    events = [
        {
            "id": f"E{index}",
            "sequence": index,
            "location": _location(text, index, 1),
            "description": f"正文第{index}个可定位事件按叙述顺序发生",
        }
        for index in range(1, 4)
    ]
    no_approval = {
        "approved": False,
        "source": None,
        "source_pointer": None,
        "source_value": None,
    }
    drift_sources = [
        ("number", "architecture", "/continuity/0/states/0/value", architecture["continuity"][0]["states"][0]["value"]),
        ("time", "architecture", "/continuity/0/states/1/value", architecture["continuity"][0]["states"][1]["value"]),
        ("identity", "story_spec", "/protagonist/identity", spec["protagonist"]["identity"]),
        ("key_event", "architecture", "/promise/payoff/content", architecture["promise"]["payoff"]["content"]),
        ("choice_order", "architecture", "/character/decisive_choice_scene", architecture["character"]["decisive_choice_scene"]),
        ("decisive_evidence", "architecture", "/promise/decisive_test/decisive_support", architecture["promise"]["decisive_test"]["decisive_support"]),
        ("ending_meaning", "architecture", "/character/settlement", architecture["character"]["settlement"]),
        ("object_state", "architecture", "/continuity/0/subject", architecture["continuity"][0]["subject"]),
    ]
    alternatives = []
    for offset, target_id in enumerate(["promise"] + [item["id"] for item in architecture["loops"]], start=1):
        source = architecture["promise"]["decisive_test"] if target_id == "promise" else next(
            item["decisive_test"] for item in architecture["loops"] if item["id"] == target_id
        )
        alternatives.append({
            "target_id": target_id,
            "mechanism": source["required_conclusion"],
            "strongest_alternative": source["strongest_alternative"],
            "draft_support": [_location(text, 8 + offset, 1)],
            "disposition": "weakened",
            "affected_dimension": None,
            "rationale": "当前完整句提供了主动行动和后果，因此竞争解释不再与核心解释同等合理",
        })
    literary = {
        "schema_version": SCHEMA_VERSION,
        "literary_gate_contract_version": 1,
        "phase": "content",
        "role": "literary_auditor",
        "reviewer": {
            "instance_id": f"{tag}-literary-auditor-instance",
            "run_id": f"{tag}-literary-auditor-run",
            "independence": "host_verified" if state["execution_mode"] == "multi_agent" else "self_declared",
        },
        "draft": draft_rel,
        "draft_fingerprint": content_hash(draft),
        "story_spec": "story_spec.json",
        "story_spec_fingerprint": value_hash(spec),
        "architecture": "architecture.json",
        "architecture_fingerprint": value_hash(architecture),
        "input_scope": ["draft", "story_spec", "architecture", "content_role_reports"],
        "timeline": {
            "events": events,
            "choices": [{
                "id": "CHOICE-1",
                "event_id": "E2",
                "location": _location(text, 2, 1),
                "known_event_ids": ["E1", "E2"],
                "basis_event_ids": ["E1"],
                "causal_status": "supported",
                "diagnosis": "关键选择只使用选择发生前已经出现的正文事件作为依据",
            }],
            "summary": "事件与关键选择已按正文顺序重建，没有使用后发信息解释先发选择。",
        },
        "drift": {
            "checks": [
                {
                    "category": category,
                    "source": source,
                    "source_pointer": pointer,
                    "source_value": source_value,
                    "draft_evidence": [_location(text, 3 + index, 1)],
                    "status": "aligned",
                    "semantic_comparison": "正文关系和因果功能与批准源值一致，不只依赖关键词重合",
                    "approval": dict(no_approval),
                }
                for index, (category, source, pointer, source_value) in enumerate(drift_sources)
            ],
            "summary": "八类架构事实已逐项核对，未发现改变关键因果或结尾含义的漂移。",
        },
        "alternatives": {
            "tests": alternatives,
            "summary": "核心承诺和每条故事Loop均有竞争解释及当前正文削弱证据。",
        },
        "claim_bindings": [
            {
                "claim_id": claim["id"],
                "exact_quote": claim["exact_quote"],
                "quote_exists": True,
                "diagnosis_supported": True,
                "action_applicable": claim["verdict"] in {"fails", "opportunity"},
                "action_targets_quote": True if claim["verdict"] in {"fails", "opportunity"} else None,
                "rationale": "完整引文与诊断语义一致，适用的修改动作明确针对该引文。",
            }
            for claim in claims
        ],
        "opportunity_checks": [
            {
                "claim_id": claim["id"],
                "actual_action": claim["minimal_action"],
                "expected_gain": claim["expected_gain"],
                "regression_risk": claim["regression_risk"],
                "expected_effect": "对当前引文执行局部修改，使对应4分维度获得一项新增支撑。",
                "executable": True,
            }
            for claim in claims if claim["safe_to_attempt"] is True
        ],
        "summary": "五项聚合文学门已完成结构化证据核对，当前结果允许进入冷读门。",
    }
    write_json(directory / "literary-gates.json", literary)

    for index in range(1, 3):
        review_role = f"cold_reader_{index}"
        input_contract = cold_reader_input_contract(state, review_role, draft)
        confusion_ids = [item["id"] for item in input_contract["reserved_confusions"]]
        write_json(directory / cold_reader_input_name(review_role), input_contract)
        cold = {
            "schema_version": SCHEMA_VERSION,
            "cold_reader_contract_version": 1,
            "cold_reader_input_contract_version": COLD_READER_INPUT_CONTRACT_VERSION,
            "phase": "content",
            "role": "cold_reader",
            "reviewer": {
                "instance_id": f"{tag}-cold-reader-{index}-instance",
                "run_id": f"{tag}-cold-reader-{index}-run",
                "independence": "host_verified" if state["execution_mode"] == "multi_agent" else "self_declared",
            },
            "draft": draft_rel,
            "draft_fingerprint": content_hash(draft),
            "input_scope": ["draft"],
            "review_input": cold_reader_input_name(review_role),
            "review_input_fingerprint": value_hash(input_contract),
            "reading_promise": {
                "statement": "主角必须用自己留下的记录确认不断变化的现实",
                "evidence": [_location(text, 1, 1)],
            },
            "key_choices": [{
                "choice": "主角继续记录并主动核对下一处变化",
                "location": _location(text, 20 + index, 2),
                "consequence": "记录累积为后续选择提供可见依据",
            }],
            "causal_chain": [{
                "cause": _location(text, 5 + index, 1),
                "effect": _location(text, 20 + index, 2),
                "link": "先发现编号变化，后采取记录和核对行动，顺序可由正文直接重建",
            }],
            "strongest_alternative": {
                "explanation": "编号变化只是主角的主观错觉",
                "evidence": [_location(text, 30 + index, 2)],
                "disposition": "weakened",
                "rationale": "跨段累积的主动记录使单次错觉解释明显变弱，但不抹除开放余味",
            },
            "top_confusions": [
                {
                    "id": confusion_ids[0], "rank": 1, "kind": "number",
                    "location": _location(text, 10 + index, 1),
                    "description": "数字递进密集但顺序稳定，首次阅读仍能跟随", "blocking": False,
                },
                {
                    "id": confusion_ids[1], "rank": 2, "kind": "space",
                    "location": _location(text, 12 + index, 2),
                    "description": "走廊被压缩描写但移动方向清楚，不需要回读", "blocking": False,
                },
                {
                    "id": confusion_ids[2], "rank": 3, "kind": "dialogue",
                    "location": _location(text, 14 + index, 1),
                    "description": "本稿对白很少但行动主体持续明确，不构成归属问题", "blocking": False,
                },
            ],
            "issue_scan": {
                "numbers": [confusion_ids[0]],
                "space": [confusion_ids[1]],
                "objects": [],
                "dialogue": [confusion_ids[2]],
            },
            "lock_recommendation": "pass",
            "summary": "只读正文完成独立重建，未发现因果断裂或首次阅读必须回读的问题。",
        }
        write_json(directory / f"cold-reader-{index}.json", cold)


def write_review_bundle(project: Path, directory: Path, phase: str) -> None:
    directory.mkdir()
    roles = CONTENT_ROLES if phase == "content" else COPYEDIT_ROLES
    all_claims: list[str] = []
    for run, role in enumerate(roles, start=1):
        report, claim_ids = make_report(project, phase, role, run)
        write_json(directory / f"{role}.json", report)
        all_claims.extend(claim_ids)
    if phase == "content":
        write_literary_bundle(project, directory)
    if phase == "copyedit":
        draft = project / "drafts" / "v0.md"
        write_json(directory / "adjudication.json", {
            "schema_version": SCHEMA_VERSION,
            "phase": "copyedit",
            "role": "adjudicator",
            "reviewer": {"instance_id": "adjudicator-instance", "run_id": "copyedit-run-4", "independence": "host_verified"},
            "draft": "drafts/v0.md",
            "draft_fingerprint": content_hash(draft),
            "decisions": [
                {"claim_id": claim_id, "disposition": "rejected", "reason": "这是正向证据，不构成待修问题"}
                for claim_id in all_claims
            ],
            "content_lock": {
                "identity": True, "timeline": True, "continuity": True, "loop_conclusions": True,
                "decisive_evidence": True, "character_choice": True, "ending_meaning": True, "paragraph_order": True,
            },
            "new_regressions": [],
            "summary": "未确认病句，内容锁全部保持。",
        })


def run() -> None:
    with tempfile.TemporaryDirectory(prefix="loop-short-story-v3-") as temporary:
        root = Path(temporary)
        project = root / "project"
        assert init_project(str(project), "multi_agent")["ok"]
        write_json(project / "concepts.json", sample_concepts())
        assert validate_concepts(project / "concepts.json", "multi_agent")["ok"]
        spec = read_json(project / "story_spec.json")
        spec["premise"] = {
            "genre": "悬疑",
            "audience": "中文网络短篇读者",
            "theme": "承担选择比确认身份更重要",
            "reader_promise": "一份会改写现实的记录迫使主角验证自己",
            "central_conflict": "主角必须在自我怀疑中留下可信证据",
            "target_emotion": "冷峻后的释然",
            "ending_strategy": "证据揭示与人物选择共同结算",
        }
        spec["protagonist"] = {"identity": "记录员陈明", "desire": "确认自身记忆", "flaw": "过度依赖权威记录"}
        spec["constraints"] = {
            "forbidden_tropes": ["不得用梦境解释一切"],
            "style_constraints": ["语言克制"],
            "credibility_constraints": ["时间和编号保持一致"],
        }
        write_json(project / "story_spec.json", spec)
        assert approve(str(project), "spec")["ok"]
        write_json(project / "architecture.json", sample_architecture())
        assert approve(str(project), "architecture")["ok"]
        draft_source = root / "candidate.md"
        draft_source.write_text(sample_draft(), encoding="utf-8")
        draft_result = record_draft(str(project), str(draft_source), "author-instance", "author-run")
        assert draft_result["ok"], draft_result

        bad_bundle = root / "bad-review"
        write_review_bundle(project, bad_bundle, "content")
        bad = read_json(bad_bundle / "causality.json")
        bad["claims"][0]["exact_quote"] = "不存在的原文"
        write_json(bad_bundle / "causality.json", bad)
        assert not record_content_review(str(project), str(bad_bundle))["ok"]

        shallow_bundle = root / "shallow-review"
        write_review_bundle(project, shallow_bundle, "content")
        for role in CONTENT_ROLES:
            shallow = read_json(shallow_bundle / f"{role}.json")
            for claim in shallow["claims"]:
                claim["exact_quote"] = "第"
                claim["location"] = {"paragraph": 1, "sentence": 1}
                claim["diagnosis"] = "X"
                claim["counterexample"] = "X"
                claim["minimal_action"] = "X"
            shallow["summary"] = "X"
            write_json(shallow_bundle / f"{role}.json", shallow)
        assert not record_content_review(str(project), str(shallow_bundle))["ok"]

        # Coordinators may not translate semantic fields to make an Agent report importable.
        semantic_bad_bundle = root / "semantic-bad-review"
        write_review_bundle(project, semantic_bad_bundle, "content")
        semantic_bad = read_json(semantic_bad_bundle / "causality.json")
        semantic_bad["claims"][0]["verdict"] = "pass"
        semantic_bad["claims"][0]["confidence"] = 0.95
        semantic_bad["claims"][0]["test_id"] = "coordinator-remapped-test"
        write_json(semantic_bad_bundle / "causality.json", semantic_bad)
        assert not record_content_review(str(project), str(semantic_bad_bundle))["ok"]
        assert not any((project / "reviews").iterdir())

        content_bundle = root / "content-review"
        write_review_bundle(project, content_bundle, "content")
        content_draft = project / "drafts" / "v0.md"
        reused_instance = analyze_content_bundle(
            content_bundle, "drafts/v0.md", content_draft, "multi_agent",
            read_json(project / "story_spec.json")["quality_policy"],
            forbidden_comparison_provenance={("content-causality-instance", "unrelated-old-run")},
        )
        assert not reused_instance["ok"]
        reused_run = analyze_content_bundle(
            content_bundle, "drafts/v0.md", content_draft, "multi_agent",
            read_json(project / "story_spec.json")["quality_policy"],
            forbidden_comparison_provenance={("unrelated-old-instance", "content-run-1")},
        )
        assert not reused_run["ok"]
        content_result = record_content_review(str(project), str(content_bundle))
        assert content_result["ok"] and content_result["stage"] == "copyedit_reviewing"

        locked_state = load_state(project)
        lock = read_json(project / "copyedit" / "lock.json")
        locked_source = project / locked_state["current_draft"]
        anchor = lock["protected_anchors"][0]
        changed_anchor = anchor["exact_quote"].replace("。", "，但结论被反向改写。", 1)
        if changed_anchor == anchor["exact_quote"]:
            changed_anchor = anchor["exact_quote"] + "结论被反向改写"
        tampered_candidate = root / "tampered-copyedit.md"
        tampered_candidate.write_text(
            locked_source.read_text(encoding="utf-8").replace(anchor["exact_quote"], changed_anchor, 1),
            encoding="utf-8",
        )
        assert not _validate_candidate_against_lock(project, locked_state, tampered_candidate)["ok"]

        copyedit_bundle = root / "copyedit-review"
        write_review_bundle(project, copyedit_bundle, "copyedit")
        reused_copyedit = root / "reused-copyedit-review"
        write_review_bundle(project, reused_copyedit, "copyedit")
        reused_report = read_json(reused_copyedit / "syntax.json")
        reused_report["reviewer"]["instance_id"] = "content-causality-instance"
        write_json(reused_copyedit / "syntax.json", reused_report)
        assert not record_copyedit_review(str(project), str(reused_copyedit))["ok"]
        copyedit_result = record_copyedit_review(str(project), str(copyedit_bundle))
        assert copyedit_result["ok"] and copyedit_result["stage"] == "publication_ready"

        metadata = root / "metadata.json"
        write_json(metadata, {
            "titles": ["墙上的编号", "记录之外", "第四天的门"],
            "recommended_title": "墙上的编号",
            "hook": "一份会改写现实的记录，迫使记录员验证自己。",
            "synopsis": "陈明发现墙上编号与自己的记录同时变化，只能用主动留下的证据确认选择。",
        })
        bad_metadata = root / "bad-metadata.json"
        write_json(bad_metadata, {
            "titles": ["甲", "乙", "丙"], "recommended_title": "甲", "hook": "X", "synopsis": "X",
        })
        assert not release(str(project), str(bad_metadata))["ok"]
        release_result = release(str(project), str(metadata))
        assert release_result["ok"] and status(str(project))["stage"] == "complete"

        # Revision impact must reconstruct the candidate exactly and reject hidden edits.
        source = project / "drafts" / "v0.md"
        source_text = source.read_text(encoding="utf-8")
        before = body_paragraphs(source_text)[0]
        after = before.replace("下一处记录", "下一条记录")
        candidate = root / "copyedit-candidate.md"
        candidate.write_text(source_text.replace(before, after, 1), encoding="utf-8")
        impact = root / "impact.json"
        protected = {
            "identity": True, "timeline": True, "continuity": True, "loop_conclusions": True,
            "decisive_evidence": True, "character_choice": True, "ending_meaning": True, "paragraph_order": True,
        }
        write_json(impact, {
            "schema_version": SCHEMA_VERSION,
            "kind": "copyedit",
            "layer": "prose",
            "target_dimension": "grammar_integrity",
            "source": "v0.md",
            "source_fingerprint": content_hash(source),
            "candidate_fingerprint": content_hash(candidate),
            "resolved_claim_ids": ["F001"],
            "changes": [{"before": before, "after": after, "claim_ids": ["F001"]}],
            "protected_invariants": protected,
        })
        assert validate_impact(impact, source, candidate, "copyedit", "prose", "grammar_integrity")["ok"]
        hidden = root / "hidden-edit.md"
        hidden.write_text(candidate.read_text(encoding="utf-8").replace("第2轮选择", "第二轮选择", 1), encoding="utf-8")
        hidden_value = read_json(impact)
        hidden_value["candidate_fingerprint"] = content_hash(hidden)
        write_json(root / "hidden-impact.json", hidden_value)
        assert not validate_impact(root / "hidden-impact.json", source, hidden, "copyedit", "prose", "grammar_integrity")["ok"]

        # state.json is only a cache and can be rebuilt from the append-only ledger.
        stale_state = read_json(project / "state.json")
        stale_state["stage"] = "tampered"
        write_json(project / "state.json", stale_state)
        assert not status(str(project))["ok"]
        assert status(str(project), True)["stage"] == "complete"

        # Every imported report remains byte-identical and ledger-backed by a manifest.
        state_after_release = load_state(project)
        review_directories = sorted(path for path in (project / "reviews").iterdir() if path.is_dir())
        assert len(review_directories) == 2
        assert all((path / "manifest.json").is_file() for path in review_directories)
        assert validate_project(str(project))["ok"]
        content_destination = project / state_after_release["best_review"]
        assert (content_bundle / "causality.json").read_bytes() == (content_destination / "causality.json").read_bytes()

        # Tampering any historical role report, adjudication, manifest, or content lock is fatal.
        tamper_targets = [
            content_destination / "causality.json",
            content_destination / "literary-gates.json",
            content_destination / "cold-reader-1.json",
            project / state_after_release["copyedit_best_review"] / "adjudication.json",
            content_destination / "manifest.json",
            project / "copyedit" / "lock.json",
        ]
        for target in tamper_targets:
            original = target.read_bytes()
            target.write_bytes(original + b" ")
            assert not validate_project(str(project))["ok"], target
            target.write_bytes(original)
            assert validate_project(str(project))["ok"], target

        # Fallback execution must require author approval even after a 45-point copyedit review.
        fallback = root / "fallback-project"
        assert init_project(str(fallback), "single_agent_fallback", "existing_material")["ok"]
        write_json(fallback / "story_spec.json", read_json(project / "story_spec.json"))
        assert approve(str(fallback), "spec")["ok"]
        write_json(fallback / "architecture.json", read_json(project / "architecture.json"))
        assert approve(str(fallback), "architecture")["ok"]
        assert record_draft(str(fallback), str(draft_source), "fallback-author", "fallback-run")["ok"]
        fallback_content = root / "fallback-content"
        write_review_bundle(fallback, fallback_content, "content")
        assert record_content_review(str(fallback), str(fallback_content))["stage"] == "copyedit_reviewing"
        fallback_copyedit = root / "fallback-copyedit"
        write_review_bundle(fallback, fallback_copyedit, "copyedit")
        assert record_copyedit_review(str(fallback), str(fallback_copyedit))["stage"] == "copyedit_approval_required"
        assert decide(str(fallback), "approve-fallback")["stage"] == "publication_ready"

        # A revision may only resolve eligible claims from its current baseline review.
        link_project = root / "claim-link-project"
        assert init_project(str(link_project), "multi_agent")["ok"]
        write_json(link_project / "concepts.json", sample_concepts())
        write_json(link_project / "story_spec.json", read_json(project / "story_spec.json"))
        assert approve(str(link_project), "spec")["ok"]
        write_json(link_project / "architecture.json", sample_architecture())
        assert approve(str(link_project), "architecture")["ok"]
        assert record_draft(str(link_project), str(draft_source), "link-author", "link-author-run")["ok"]
        link_review = root / "link-review"
        write_review_bundle(link_project, link_review, "content")
        prose_report = read_json(link_review / "prose.json")
        for offset, dimension in enumerate(("prose_naturalness", "ending_aftertaste"), start=1):
            prose_report["scores"][dimension] = 4
            paragraph = 24 + offset if dimension == "prose_naturalness" else 45
            sentence = 1 if dimension == "prose_naturalness" else 2
            quote = paragraph_sentences(body_paragraphs(sample_draft())[paragraph - 1])[sentence - 1]
            opportunity = make_claim(
                f"opportunity-{dimension}", dimension, None, "prose", paragraph, sentence, quote,
            )
            opportunity.update({
                "verdict": "opportunity", "severity": "minor", "safe_to_attempt": True,
                "confidence": "high", "regression_risk": "low",
                "diagnosis": "当前句清楚可读，但仍存在一项可定位的低风险节奏提升",
                "counterexample": "若继续保留重复节拍，朗读时会出现可避免的局部停顿",
                "minimal_action": "只调整该完整句内部一个重复词组，不改变信息、数字或人物选择",
                "gap_to_five": "该完整句仍有一个重复词组造成轻微节奏停顿",
                "expected_gain": 1,
            })
            prose_report["claims"].append(opportunity)
        write_json(link_review / "prose.json", prose_report)
        write_literary_bundle(link_project, link_review, "link-review-updated")
        link_result = record_content_review(str(link_project), str(link_review))
        assert link_result["ok"] and link_result["stage"] == "revision_required", link_result
        link_state = load_state(link_project)
        link_source = link_project / link_state["current_draft"]
        link_before = body_paragraphs(link_source.read_text(encoding="utf-8"))[0]
        link_after = link_before.replace("下一处记录", "下一条记录")
        link_candidate = root / "link-candidate.md"
        link_candidate.write_text(
            link_source.read_text(encoding="utf-8").replace(link_before, link_after, 1), encoding="utf-8"
        )
        link_impact = root / "link-impact.json"
        write_json(link_impact, {
            "schema_version": SCHEMA_VERSION,
            "kind": link_state["next_revision_kind"],
            "layer": link_state["next_layer"],
            "target_dimension": link_state["target_dimension"],
            "source": link_source.name,
            "source_fingerprint": content_hash(link_source),
            "candidate_fingerprint": content_hash(link_candidate),
            "resolved_claim_ids": ["DOES-NOT-EXIST"],
            "changes": [{"before": link_before, "after": link_after, "claim_ids": ["DOES-NOT-EXIST"]}],
            "protected_invariants": protected,
        })
        assert not record_draft(
            str(link_project), str(link_candidate), "link-reviser", "link-reviser-run", str(link_impact)
        )["ok"]
        print(json.dumps({"ok": True, "self_test": "passed", "schema_version": SCHEMA_VERSION}, ensure_ascii=False))


if __name__ == "__main__":
    run()
