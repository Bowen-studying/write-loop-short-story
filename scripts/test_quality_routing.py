#!/usr/bin/env python3
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from loop_short_story.model import CONTENT_ROLES, SCHEMA_VERSION
from loop_short_story.storage import (
    body_paragraphs,
    body_sentence_count,
    content_hash,
    draft_sentence,
    load_state,
    paragraph_sentences,
    read_json,
    write_json,
)
from loop_short_story.workflow import approve, decide, init_project, record_content_review, record_draft
from self_test import (
    make_claim,
    make_report,
    sample_architecture,
    sample_concepts,
    sample_draft,
    write_literary_bundle,
)


PROTECTED = {
    "identity": True,
    "timeline": True,
    "continuity": True,
    "loop_conclusions": True,
    "decisive_evidence": True,
    "character_choice": True,
    "ending_meaning": True,
    "paragraph_order": True,
}


def bootstrap(root: Path, name: str) -> Path:
    project = root / name
    assert init_project(str(project), "multi_agent")["ok"]
    write_json(project / "concepts.json", sample_concepts())
    spec = read_json(project / "story_spec.json")
    spec["premise"] = {
        "genre": "悬疑",
        "audience": "中文网络短篇读者",
        "theme": "承担选择比确认身份更重要",
        "reader_promise": sample_concepts()["candidates"][0]["reader_promise"],
        "central_conflict": "主角必须在记录失真前留下可信证据",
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
    candidate = root / f"{name}-v0.md"
    candidate.write_text(sample_draft(), encoding="utf-8")
    assert record_draft(str(project), str(candidate), f"{name}-author", f"{name}-author-run")["ok"]
    return project


def write_content_bundle(
    project: Path,
    directory: Path,
    tag: str,
    four_dimensions: set[str],
    unsafe_dimensions: set[str] | None = None,
    comparison_preference: str | None = None,
    comparison_regressions: list[str] | None = None,
) -> None:
    unsafe_dimensions = unsafe_dimensions or set()
    state = load_state(project)
    draft_rel = state["current_draft"]
    draft = project / draft_rel
    text = draft.read_text(encoding="utf-8")
    paragraphs = body_paragraphs(text)
    directory.mkdir()

    for run, (role, contract) in enumerate(CONTENT_ROLES.items(), start=1):
        report, _ = make_report(project, "content", role, run)
        report["reviewer"] = {
            "instance_id": f"{tag}-{role}-instance",
            "run_id": f"{tag}-{role}-run",
            "independence": "host_verified",
        }
        report["draft"] = draft_rel
        report["draft_fingerprint"] = content_hash(draft)
        report["coverage"] = {
            "paragraphs": list(range(1, len(paragraphs) + 1)),
            "sentence_count": body_sentence_count(text),
        }
        report["coverage_anchors"] = [
            {"paragraph": index, "sentence": 1, "exact_quote": paragraph_sentences(paragraph)[0]}
            for index, paragraph in enumerate(paragraphs, start=1)
        ]
        for claim in report["claims"]:
            location = claim["location"]
            claim["exact_quote"] = draft_sentence(text, location["paragraph"], location["sentence"])

        for dimension in contract["dimensions"]:
            report["scores"][dimension] = 4 if dimension in four_dimensions else 5
            if dimension not in four_dimensions:
                continue
            support = next(item for item in report["claims"] if item["dimension"] == dimension)
            location = support["location"]
            opportunity = make_claim(
                f"{tag}-opportunity-{dimension}",
                dimension,
                None,
                support["layer"],
                location["paragraph"],
                location["sentence"],
                support["exact_quote"],
            )
            opportunity.update({
                "verdict": "opportunity",
                "severity": "minor",
                "diagnosis": "当前表达已经清楚，但这处证据仍有一个可定位的低风险强化空间",
                "counterexample": "若维持现状，读者仍能理解，只是目标维度少一层明确支撑",
                "minimal_action": "仅替换该完整句中的一个说明词组，并保持事实、数字和人物选择不变",
                "confidence": "high",
                "safe_to_attempt": dimension not in unsafe_dimensions,
                "regression_risk": "medium" if dimension in unsafe_dimensions else "low",
                "gap_to_five": "该完整句的说明词组尚未给目标维度提供最明确的支撑",
                "expected_gain": 1,
            })
            report["claims"].append(opportunity)
        write_json(directory / f"{role}.json", report)

    write_literary_bundle(project, directory, f"{tag}-literary")

    if comparison_preference is not None:
        baseline = project / state["best_draft"]
        baseline_quote = body_paragraphs(baseline.read_text(encoding="utf-8"))[0]
        candidate_quote = body_paragraphs(text)[0]
        votes = []
        for role in CONTENT_ROLES:
            votes.append({
                "role": role,
                "instance_id": f"{tag}-blind-{role}-instance",
                "run_id": f"{tag}-blind-{role}-run",
                "independence": "host_verified",
                "preference": comparison_preference,
                "baseline_quote": baseline_quote,
                "candidate_quote": candidate_quote,
                "regressions": list(comparison_regressions or []),
                "reason": "匿名比较后依据目标维度的可见变化和非目标维度回归作出独立判断",
            })
        write_json(directory / "comparison.json", {
            "schema_version": SCHEMA_VERSION,
            "phase": "content",
            "baseline": {"draft": baseline.name, "fingerprint": content_hash(baseline)},
            "candidate": {"draft": draft.name, "fingerprint": content_hash(draft)},
            "target_dimension": state["target_dimension"],
            "votes": votes,
            "overall_preference": comparison_preference,
        })


def record_scheduled_candidate(project: Path, root: Path, tag: str) -> None:
    state = load_state(project)
    assert state["stage"] == "revision_required"
    opportunity_id = state["target_opportunity_id"]
    assert opportunity_id and opportunity_id in state["attempted_opportunity_ids"]
    claim_id = opportunity_id.rsplit("#", 1)[1]
    review = project / state["current_review"]
    claim = None
    for role in CONTENT_ROLES:
        report = read_json(review / f"{role}.json")
        claim = next((item for item in report["claims"] if item["id"] == claim_id), claim)
    assert claim is not None
    source = project / state["current_draft"]
    source_text = source.read_text(encoding="utf-8")
    before = claim["exact_quote"]
    after = before + "补强"
    assert source_text.count(before) == 1
    candidate = root / f"{tag}.md"
    candidate.write_text(source_text.replace(before, after, 1), encoding="utf-8")
    impact = root / f"{tag}-impact.json"
    write_json(impact, {
        "schema_version": SCHEMA_VERSION,
        "kind": "optimization",
        "layer": state["next_layer"],
        "target_dimension": state["target_dimension"],
        "source": source.name,
        "source_fingerprint": content_hash(source),
        "candidate_fingerprint": content_hash(candidate),
        "resolved_claim_ids": [claim_id],
        "changes": [{"before": before, "after": after, "claim_ids": [claim_id]}],
        "protected_invariants": dict(PROTECTED),
    })
    outcome = record_draft(str(project), str(candidate), f"{tag}-author", f"{tag}-author-run", str(impact))
    assert outcome["ok"], outcome


def test_43_continues_and_stops(root: Path) -> None:
    project = bootstrap(root, "continues")
    initial = root / "continues-review"
    write_content_bundle(project, initial, "continues-r0", {"ending_aftertaste", "prose_naturalness"})
    outcome = record_content_review(str(project), str(initial))
    assert outcome["stage"] == "revision_required", outcome
    state = load_state(project)
    assert state["best_score"] == 43 and len(state["attempted_opportunity_ids"]) == 1

    reached = bootstrap(root, "reached")
    reached_review = root / "reached-review"
    write_content_bundle(reached, reached_review, "reached-r0", {"ending_aftertaste"})
    outcome = record_content_review(str(reached), str(reached_review))
    assert outcome["stage"] == "copyedit_reviewing"
    assert load_state(reached)["quality_stop_reason"] == "stretch_target_reached"

    no_safe = bootstrap(root, "no-safe")
    no_safe_review = root / "no-safe-review"
    dims = {"ending_aftertaste", "prose_naturalness"}
    write_content_bundle(no_safe, no_safe_review, "no-safe-r0", dims, unsafe_dimensions=dims)
    outcome = record_content_review(str(no_safe), str(no_safe_review))
    assert outcome["stage"] == "copyedit_reviewing"
    assert load_state(no_safe)["quality_stop_reason"] == "no_safe_optimization_opportunity"


def test_reject_and_hard_failure_try_next(root: Path) -> None:
    for mode in ("human-reject", "hard-failure"):
        project = bootstrap(root, mode)
        initial = root / f"{mode}-review-0"
        write_content_bundle(project, initial, f"{mode}-r0", {"ending_aftertaste", "prose_naturalness"})
        assert record_content_review(str(project), str(initial))["stage"] == "revision_required"
        first_id = load_state(project)["target_opportunity_id"]
        record_scheduled_candidate(project, root, f"{mode}-candidate")
        candidate_review = root / f"{mode}-review-1"
        if mode == "human-reject":
            write_content_bundle(
                project,
                candidate_review,
                f"{mode}-r1",
                {"prose_naturalness", "emotional_impact"},
                comparison_preference="candidate",
                comparison_regressions=["emotional_impact"],
            )
            assert record_content_review(str(project), str(candidate_review))["stage"] == "human_decision_required"
            outcome = decide(str(project), "reject")
        else:
            write_content_bundle(
                project,
                candidate_review,
                f"{mode}-r1",
                {"ending_aftertaste", "prose_naturalness"},
                comparison_preference="baseline",
            )
            outcome = record_content_review(str(project), str(candidate_review))
        assert outcome["stage"] == "revision_required", outcome
        state = load_state(project)
        assert first_id in state["failed_opportunity_ids"]
        assert state["target_opportunity_id"] != first_id
        assert len(state["attempted_opportunity_ids"]) == 2


def test_accept_continues(root: Path) -> None:
    project = bootstrap(root, "human-accept")
    initial = root / "human-accept-review-0"
    write_content_bundle(project, initial, "human-accept-r0", {"ending_aftertaste", "prose_naturalness"})
    assert record_content_review(str(project), str(initial))["stage"] == "revision_required"
    record_scheduled_candidate(project, root, "human-accept-candidate")
    candidate_review = root / "human-accept-review-1"
    write_content_bundle(
        project,
        candidate_review,
        "human-accept-r1",
        {"prose_naturalness", "emotional_impact"},
        comparison_preference="candidate",
        comparison_regressions=["emotional_impact"],
    )
    assert record_content_review(str(project), str(candidate_review))["stage"] == "human_decision_required"
    outcome = decide(str(project), "accept")
    assert outcome["stage"] == "revision_required", outcome
    state = load_state(project)
    assert state["best_score"] == 43
    assert state["best_review"].endswith("content-r2-v1")
    assert len(state["attempted_opportunity_ids"]) == 2


def test_budget_stop(root: Path) -> None:
    project = bootstrap(root, "budget")
    current_fours = {"ending_aftertaste", "prose_naturalness", "emotional_impact"}
    initial = root / "budget-review-0"
    write_content_bundle(project, initial, "budget-r0", current_fours)
    assert record_content_review(str(project), str(initial))["stage"] == "revision_required"
    regressions = ["topic_differentiation", "information_progression"]
    for round_number, regression in enumerate(regressions, start=1):
        target = load_state(project)["target_dimension"]
        record_scheduled_candidate(project, root, f"budget-candidate-{round_number}")
        current_fours = (current_fours - {target}) | {regression}
        review = root / f"budget-review-{round_number}"
        write_content_bundle(
            project,
            review,
            f"budget-r{round_number}",
            current_fours,
            comparison_preference="candidate",
            comparison_regressions=[regression],
        )
        assert record_content_review(str(project), str(review))["stage"] == "human_decision_required"
        outcome = decide(str(project), "accept")
        if round_number == 1:
            assert outcome["stage"] == "revision_required", outcome
        else:
            assert outcome["stage"] == "copyedit_reviewing", outcome
    state = load_state(project)
    assert state["optimization_count"] == 2
    assert state["quality_stop_reason"] == "optimization_budget_exhausted"


def run() -> None:
    with tempfile.TemporaryDirectory(prefix="loop-short-story-quality-routing-") as temporary:
        root = Path(temporary)
        test_43_continues_and_stops(root)
        test_reject_and_hard_failure_try_next(root)
        test_accept_continues(root)
        test_budget_stop(root)
    print(json.dumps({"ok": True, "quality_routing": "passed", "schema_version": SCHEMA_VERSION}))


if __name__ == "__main__":
    run()
