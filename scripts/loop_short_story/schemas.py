from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any

from .model import (
    CONCEPT_CRITERIA,
    CONTINUITY_CATEGORIES,
    DEFAULT_POLICY,
    LAYERS,
    PHASES,
    REVISION_KINDS,
    SCHEMA_VERSION,
    result,
)
from .storage import (
    body_paragraphs,
    body_sentence_count,
    content_hash,
    exact_duplicate_ratio,
    extract_numbers,
    nonspace_characters,
    read_json,
    replace_exact_changes,
    story_body,
    value_hash,
)


def nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _nonempty_list(value: Any, minimum: int = 0) -> bool:
    return isinstance(value, list) and len(value) >= minimum and all(nonempty(item) for item in value)


def _pointer_token(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def _add_diagnostic(
    errors: list[str],
    diagnostics: list[dict[str, Any]],
    message: str,
    *,
    code: str,
    pointer: str,
    expected: Any,
    actual: Any,
    hint: str,
) -> None:
    errors.append(message)
    diagnostics.append({
        "code": code,
        "json_pointer": pointer,
        "expected": expected,
        "actual": actual,
        "hint": hint,
    })


def _object_shape(
    value: Any,
    keys: set[str],
    pointer: str,
    label: str,
    errors: list[str],
    diagnostics: list[dict[str, Any]],
) -> bool:
    if not isinstance(value, dict):
        _add_diagnostic(
            errors, diagnostics, f"{label} must be an object",
            code="SCHEMA_TYPE_INVALID", pointer=pointer, expected="object", actual=value,
            hint="Regenerate this object from schema <artifact>.",
        )
        return False
    unknown = sorted(set(value) - keys)
    missing = sorted(keys - set(value))
    for name in unknown:
        _add_diagnostic(
            errors, diagnostics, f"{label} has unknown property: {name}",
            code="SCHEMA_SHAPE_INVALID", pointer=f"{pointer}/{_pointer_token(name)}",
            expected="no unknown property", actual=value[name],
            hint="Remove this field; host-only metadata belongs in the root extensions object.",
        )
    for name in missing:
        _add_diagnostic(
            errors, diagnostics, f"{label} is missing required property: {name}",
            code="REQUIRED_VALUE_MISSING", pointer=f"{pointer}/{_pointer_token(name)}",
            expected="required property", actual=None,
            hint="Regenerate the artifact from its current schema or scaffold.",
        )
    return not unknown and not missing


def concepts_template() -> dict[str, Any]:
    candidate = lambda identifier: {
        "id": identifier,
        "opening_image": "待填写",
        "protagonist_pressure": "待填写",
        "central_choice": "待填写",
        "reader_promise": "待填写",
        "expected_payoff": "待填写",
        "feasibility": "待填写",
        "risks": ["待填写"],
        "reviewer": {
            "instance_id": "待填写",
            "run_id": "待填写",
            "independence": "host_verified",
        },
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "candidates": [candidate("C1"), candidate("C2"), candidate("C3")],
        "comparison": {
            "criteria": list(CONCEPT_CRITERIA),
            "scores": {
                identifier: {
                    criterion: {"score": 0, "evidence_quote": "待填写"}
                    for criterion in CONCEPT_CRITERIA
                }
                for identifier in ("C1", "C2", "C3")
            },
            "recommendation": "待填写",
            "rationale": "待填写",
        },
        "selection": {
            "selected_id": "待填写",
            "selected_by": "author",
            "rationale": "待填写",
        },
    }


def validate_concepts(path: Path, execution_mode: str | None = None) -> dict[str, Any]:
    errors: list[str] = []
    try:
        concepts = read_json(path)
    except Exception as exc:
        return result(False, [str(exc)])
    keys = {"schema_version", "candidates", "comparison", "selection"}
    if isinstance(concepts, dict) and set(concepts) - keys - {"extensions"}:
        return result(False, [
            f"concepts has unknown root property: {name}"
            for name in sorted(set(concepts) - keys - {"extensions"})
        ])
    if not isinstance(concepts, dict) or not keys.issubset(concepts):
        return result(False, [f"concepts must contain exactly {sorted(keys)} plus optional extensions"])
    if "extensions" in concepts and not isinstance(concepts["extensions"], dict):
        errors.append("concepts.extensions must be an object")
    if concepts.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"concepts.schema_version must equal {SCHEMA_VERSION}")
    candidates = concepts.get("candidates")
    if not isinstance(candidates, list) or len(candidates) != 3:
        errors.append("concepts must contain exactly three candidates")
        candidates = []
    candidate_keys = {
        "id", "opening_image", "protagonist_pressure", "central_choice", "reader_promise",
        "expected_payoff", "feasibility", "risks", "reviewer",
    }
    ids: list[str] = []
    searchable: dict[str, str] = {}
    instance_ids: list[str] = []
    run_ids: list[str] = []
    for index, candidate in enumerate(candidates, start=1):
        prefix = f"candidate {index}"
        if not isinstance(candidate, dict) or set(candidate) != candidate_keys:
            errors.append(f"{prefix} shape is invalid")
            continue
        identifier = candidate.get("id")
        if not nonempty(identifier):
            errors.append(f"{prefix}.id must be non-empty")
        else:
            ids.append(identifier)
        text_keys = candidate_keys - {"id", "risks", "reviewer"}
        if any(not nonempty(candidate.get(key)) or candidate.get(key) == "待填写" for key in text_keys):
            errors.append(f"{prefix} card fields must be completed")
        if not _nonempty_list(candidate.get("risks"), 1) or "待填写" in candidate.get("risks", []):
            errors.append(f"{prefix}.risks must contain at least one concrete risk")
        reviewer = candidate.get("reviewer")
        if not isinstance(reviewer, dict) or set(reviewer) != {"instance_id", "run_id", "independence"}:
            errors.append(f"{prefix}.reviewer shape is invalid")
        else:
            if any(not nonempty(reviewer.get(key)) or reviewer.get(key) == "待填写" for key in ("instance_id", "run_id")):
                errors.append(f"{prefix}.reviewer provenance must be completed")
            if reviewer.get("independence") not in {"host_verified", "self_declared"}:
                errors.append(f"{prefix}.reviewer independence is invalid")
            instance_ids.append(reviewer.get("instance_id"))
            run_ids.append(reviewer.get("run_id"))
        if nonempty(identifier):
            searchable[identifier] = "\n".join(
                str(candidate.get(key, "")) for key in text_keys
            )
    if len(ids) != len(candidates) or len(set(ids)) != len(ids):
        errors.append("candidate ids must be unique non-empty strings")
    if execution_mode == "multi_agent":
        if len(set(instance_ids)) != 3 or len(set(run_ids)) != 3:
            errors.append("multi_agent concepts require three distinct instance_id and run_id values")
        if any(candidate.get("reviewer", {}).get("independence") != "host_verified" for candidate in candidates if isinstance(candidate, dict)):
            errors.append("multi_agent concepts require host_verified independence")
    elif execution_mode == "single_agent_fallback":
        if len(set(run_ids)) != 3:
            errors.append("single_agent_fallback concepts still require three distinct run_id values")
        if any(candidate.get("reviewer", {}).get("independence") != "self_declared" for candidate in candidates if isinstance(candidate, dict)):
            errors.append("single_agent_fallback concepts require self_declared independence")

    comparison = concepts.get("comparison")
    comparison_keys = {"criteria", "scores", "recommendation", "rationale"}
    if not isinstance(comparison, dict) or set(comparison) != comparison_keys:
        errors.append("concept comparison shape is invalid")
    else:
        if comparison.get("criteria") != list(CONCEPT_CRITERIA):
            errors.append("concept comparison criteria must use the fixed five criteria in order")
        scores = comparison.get("scores")
        if not isinstance(scores, dict) or set(scores) != set(ids):
            errors.append("concept comparison scores must cover every candidate exactly once")
        else:
            for identifier, candidate_scores in scores.items():
                if not isinstance(candidate_scores, dict) or set(candidate_scores) != set(CONCEPT_CRITERIA):
                    errors.append(f"comparison scores for {identifier} must cover all criteria")
                    continue
                for criterion, item in candidate_scores.items():
                    if not isinstance(item, dict) or set(item) != {"score", "evidence_quote"}:
                        errors.append(f"comparison {identifier}.{criterion} shape is invalid")
                        continue
                    score = item.get("score")
                    quote = item.get("evidence_quote")
                    if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 5:
                        errors.append(f"comparison {identifier}.{criterion}.score must be 1-5")
                    if not nonempty(quote) or quote == "待填写" or quote not in searchable.get(identifier, ""):
                        errors.append(f"comparison {identifier}.{criterion}.evidence_quote must quote that candidate exactly")
        if comparison.get("recommendation") not in ids:
            errors.append("comparison.recommendation must reference a candidate")
        if not nonempty(comparison.get("rationale")) or comparison.get("rationale") == "待填写":
            errors.append("comparison.rationale must be completed")
    selection = concepts.get("selection")
    if not isinstance(selection, dict) or set(selection) != {"selected_id", "selected_by", "rationale"}:
        errors.append("concept selection shape is invalid")
    else:
        if selection.get("selected_id") not in ids:
            errors.append("selection.selected_id must reference a candidate")
        if selection.get("selected_by") != "author":
            errors.append("selection.selected_by must equal author")
        if not nonempty(selection.get("rationale")) or selection.get("rationale") == "待填写":
            errors.append("selection.rationale must record the author's reason")
    return result(
        not errors,
        errors,
        artifact=str(path),
        fingerprint=value_hash(concepts) if not errors else None,
        selected_id=selection.get("selected_id") if isinstance(selection, dict) and not errors else None,
    )


def spec_template() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "premise": {
            "genre": "待填写",
            "audience": "待填写",
            "theme": "待填写",
            "reader_promise": "待填写",
            "central_conflict": "待填写",
            "target_emotion": "待填写",
            "ending_strategy": "待填写",
        },
        "protagonist": {"identity": "待填写", "desire": "待填写", "flaw": "待填写"},
        "constraints": {
            "forbidden_tropes": ["待填写"],
            "style_constraints": [],
            "credibility_constraints": [],
        },
        "quality_policy": dict(DEFAULT_POLICY),
    }


def architecture_template() -> dict[str, Any]:
    scenes = []
    for index, phase in enumerate(PHASES, start=1):
        scenes.append({
            "id": f"S{index}",
            "phases": [phase],
            "pre_state": {"knowledge": "待填写", "relationship": "待填写", "risk": "待填写"},
            "goal": "待填写",
            "obstacle": "待填写",
            "alternative_actions": ["待填写"],
            "choice": "待填写",
            "choice_basis": "待填写",
            "counterfactual_without_choice": "待填写",
            "consequence": "待填写",
            "promise_action": "待填写",
            "loop_ids": ["L1", "L2"],
            "continuity_refs": ["K1"],
            "state_delta": {"knowledge": "待填写", "relationship": "", "risk": ""},
            "next_pull": "待填写" if index < len(PHASES) else "",
            "target_share": 0.2,
        })

    def loop_template(identifier: str, revisit: str) -> dict[str, Any]:
        return {
            "id": identifier,
            "question": "待填写",
            "progression": [{
                "scene": revisit,
                "evidence_or_pressure": "待填写",
                "resulting_action": "待填写",
                "cost": "待填写",
                "knowledge_delta": "待填写",
            }],
            "resolution": "待填写",
            "setup_scene": "S1",
            "payoff_scene": "S4",
            "decisive_test": {
                "required_conclusion": "待填写",
                "strongest_alternative": "待填写",
                "decisive_support": "待填写",
                "support_scene": "S4",
                "remaining_uncertainty": "无",
            },
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "promise": {
            "hook": "待填写",
            "proof": {"scene": "S2", "content": "待填写"},
            "payoff": {"scene": "S4", "content": "待填写"},
            "overdelivery": {"scene": "S5", "content": "待填写"},
            "forbidden_drift": ["待填写"],
            "decisive_test": {
                "required_conclusion": "待填写",
                "strongest_alternative": "待填写",
                "decisive_support": "待填写",
                "support_scene": "S4",
                "remaining_uncertainty": "无",
            },
        },
        "loops": [loop_template("L1", "S2"), loop_template("L2", "S3")],
        "character": {
            "inertia_choice": "待填写",
            "inertia_scene": "S2",
            "cost_escalation": [{"scene": "S2", "choice": "待填写", "cost": "待填写"}],
            "climax_alternatives": ["待填写", "待填写"],
            "decisive_choice": "待填写",
            "decisive_choice_scene": "S4",
            "counterfactual_result": "待填写",
            "settlement": "待填写",
            "emotional_evidence_scene": "S5",
        },
        "continuity": [
            {
                "id": "K1",
                "category": "time",
                "subject": "待填写",
                "states": [{"scene": "S1", "value": "待填写", "reason": "故事起点"}],
            }
        ],
        "scenes": scenes,
    }


def validate_spec(path: Path) -> dict[str, Any]:
    errors: list[str] = []
    diagnostics: list[dict[str, Any]] = []
    try:
        spec = read_json(path)
    except Exception as exc:
        return result(False, [str(exc)])
    keys = {"schema_version", "premise", "protagonist", "constraints", "quality_policy"}
    if isinstance(spec, dict) and set(spec) - keys - {"extensions"}:
        return result(False, [
            f"StorySpec has unknown root property: {name}"
            for name in sorted(set(spec) - keys - {"extensions"})
        ])
    if not isinstance(spec, dict) or not keys.issubset(spec):
        return result(False, [f"StorySpec must contain exactly {sorted(keys)} plus optional extensions"])
    if "extensions" in spec and not isinstance(spec["extensions"], dict):
        _add_diagnostic(
            errors,
            diagnostics,
            "StorySpec.extensions must be an object",
            code="SCHEMA_TYPE_INVALID",
            pointer="/extensions",
            expected="object",
            actual=spec["extensions"],
            hint="Move host-only tracking fields into an object at the root extensions property.",
        )
    if spec.get("schema_version") != SCHEMA_VERSION:
        errors.append("StorySpec.schema_version must equal 3")
    premise_keys = {
        "genre", "audience", "theme", "reader_promise", "central_conflict", "target_emotion", "ending_strategy"
    }
    premise = spec.get("premise")
    premise_ok = _object_shape(premise, premise_keys, "/premise", "premise", errors, diagnostics)
    if premise_ok and any(not nonempty(premise[key]) or premise[key] == "待填写" for key in premise_keys):
        errors.append("all premise fields must be completed")
    protagonist = spec.get("protagonist")
    protagonist_keys = {"identity", "desire", "flaw"}
    protagonist_ok = _object_shape(
        protagonist, protagonist_keys, "/protagonist", "protagonist", errors, diagnostics
    )
    if protagonist_ok and any(not nonempty(value) or value == "待填写" for value in protagonist.values()):
        errors.append("all protagonist fields must be completed")
    constraints = spec.get("constraints")
    constraint_keys = {"forbidden_tropes", "style_constraints", "credibility_constraints"}
    constraints_ok = _object_shape(
        constraints, constraint_keys, "/constraints", "constraints", errors, diagnostics
    )
    if constraints_ok:
        if not _nonempty_list(constraints["forbidden_tropes"], 1) or "待填写" in constraints["forbidden_tropes"]:
            errors.append("forbidden_tropes must contain at least one completed item")
        for key in ("style_constraints", "credibility_constraints"):
            if not _nonempty_list(constraints[key]):
                errors.append(f"{key} must be an array of non-empty strings")
    policy = spec.get("quality_policy")
    policy_ok = _object_shape(
        policy, set(DEFAULT_POLICY), "/quality_policy", "quality_policy", errors, diagnostics
    )
    if policy_ok and policy != DEFAULT_POLICY:
        errors.append(f"quality_policy must equal {DEFAULT_POLICY}")
    extra = {"diagnostics": diagnostics} if diagnostics else {}
    return result(
        not errors, errors, artifact=str(path),
        fingerprint=value_hash(spec) if not errors else None,
        **extra,
    )


def _decisive_test_errors(value: Any, prefix: str, scenes: dict[str, int], payoff_index: int) -> list[str]:
    keys = {
        "required_conclusion", "strongest_alternative", "decisive_support", "support_scene", "remaining_uncertainty"
    }
    if not isinstance(value, dict) or set(value) != keys:
        return [f"{prefix} must contain exactly {sorted(keys)}"]
    errors = [f"{prefix}.{key} must be completed" for key in keys if not nonempty(value.get(key)) or value.get(key) == "待填写"]
    support = value.get("support_scene")
    if support not in scenes:
        errors.append(f"{prefix}.support_scene does not exist")
    elif scenes[support] > payoff_index:
        errors.append(f"{prefix}.support_scene cannot occur after its payoff")
    return errors


def validate_architecture(path: Path, spec_path: Path) -> dict[str, Any]:
    errors: list[str] = []
    diagnostics: list[dict[str, Any]] = []
    spec_check = validate_spec(spec_path)
    if not spec_check["ok"]:
        return result(False, ["StorySpec must pass before architecture"] + spec_check["errors"])
    architecture = read_json(path)
    keys = {"schema_version", "promise", "loops", "character", "continuity", "scenes"}
    if isinstance(architecture, dict) and set(architecture) - keys - {"extensions"}:
        return result(False, [
            f"architecture has unknown root property: {name}"
            for name in sorted(set(architecture) - keys - {"extensions"})
        ])
    if not isinstance(architecture, dict) or not keys.issubset(architecture):
        return result(False, [f"architecture must contain exactly {sorted(keys)} plus optional extensions"])
    if "extensions" in architecture and not isinstance(architecture["extensions"], dict):
        errors.append("architecture.extensions must be an object")
    if architecture.get("schema_version") != SCHEMA_VERSION:
        errors.append("architecture.schema_version must equal 3")
    scenes_value = architecture.get("scenes")
    if not isinstance(scenes_value, list) or not 4 <= len(scenes_value) <= 8:
        errors.append("architecture must contain 4-8 scenes")
        scenes_value = []
    scene_ids = [scene.get("id") for scene in scenes_value if isinstance(scene, dict)]
    if len(scene_ids) != len(scenes_value) or any(not nonempty(item) for item in scene_ids) or len(set(scene_ids)) != len(scene_ids):
        errors.append("scene ids must be unique non-empty strings")
    scene_index = {scene_id: index for index, scene_id in enumerate(scene_ids)}

    loops = architecture.get("loops")
    if not isinstance(loops, list) or not 2 <= len(loops) <= 4:
        errors.append("architecture must contain 2-4 story loops")
        loops = []
    loop_ids = [item.get("id") for item in loops if isinstance(item, dict)]
    if len(loop_ids) != len(loops) or len(set(loop_ids)) != len(loop_ids) or any(not nonempty(item) for item in loop_ids):
        errors.append("loop ids must be unique non-empty strings")
    loop_keys = {
        "id", "question", "progression", "resolution", "setup_scene", "payoff_scene", "decisive_test"
    }
    for index, loop in enumerate(loops, start=1):
        prefix = f"loop {index}"
        if not isinstance(loop, dict) or set(loop) != loop_keys:
            errors.append(f"{prefix} shape is invalid")
            continue
        for key in loop_keys - {"decisive_test", "progression"}:
            if not nonempty(loop.get(key)) or loop.get(key) == "待填写":
                errors.append(f"{prefix}.{key} must be completed")
        setup = loop.get("setup_scene")
        payoff = loop.get("payoff_scene")
        if setup not in scene_index or payoff not in scene_index:
            errors.append(f"{prefix} scene references do not exist")
        elif scene_index[setup] >= scene_index[payoff]:
            errors.append(f"{prefix} must be set up before payoff")
        else:
            errors.extend(_decisive_test_errors(loop.get("decisive_test"), f"{prefix}.decisive_test", scene_index, scene_index[payoff]))
        progression = loop.get("progression")
        if not isinstance(progression, list) or not progression:
            errors.append(f"{prefix}.progression must contain at least one revisit")
        else:
            progression_positions: list[int] = []
            progression_keys = {"scene", "evidence_or_pressure", "resulting_action", "cost", "knowledge_delta"}
            for step_index, step in enumerate(progression, start=1):
                step_prefix = f"{prefix}.progression {step_index}"
                if not isinstance(step, dict) or set(step) != progression_keys:
                    errors.append(f"{step_prefix} shape is invalid")
                    continue
                if any(not nonempty(step.get(key)) or step.get(key) == "待填写" for key in progression_keys - {"scene"}):
                    errors.append(f"{step_prefix} evidence, action, cost, and delta must be completed")
                scene_id = step.get("scene")
                if scene_id not in scene_index:
                    errors.append(f"{step_prefix}.scene does not exist")
                else:
                    position = scene_index[scene_id]
                    progression_positions.append(position)
                    if setup in scene_index and position <= scene_index[setup]:
                        errors.append(f"{step_prefix} must occur after setup")
                    if payoff in scene_index and position > scene_index[payoff]:
                        errors.append(f"{step_prefix} cannot occur after payoff")
            if progression_positions != sorted(progression_positions) or len(progression_positions) != len(set(progression_positions)):
                errors.append(f"{prefix}.progression scenes must advance without duplicates")

    continuity = architecture.get("continuity")
    if not isinstance(continuity, list) or not 1 <= len(continuity) <= 12:
        errors.append("continuity must contain 1-12 facts")
        continuity = []
    continuity_ids = [item.get("id") for item in continuity if isinstance(item, dict)]
    if len(continuity_ids) != len(continuity) or len(set(continuity_ids)) != len(continuity_ids):
        errors.append("continuity ids must be unique")
    continuity_keys = {"id", "category", "subject", "states"}
    for index, fact in enumerate(continuity, start=1):
        prefix = f"continuity {index}"
        fact_pointer = f"/continuity/{index - 1}"
        if not _object_shape(fact, continuity_keys, fact_pointer, prefix, errors, diagnostics):
            continue
        if fact.get("category") not in CONTINUITY_CATEGORIES:
            _add_diagnostic(
                errors, diagnostics, f"{prefix} category is invalid",
                code="ENUM_INVALID", pointer=f"{fact_pointer}/category",
                expected=list(CONTINUITY_CATEGORIES), actual=fact.get("category"),
                hint="Use one category exactly as emitted by schema architecture.",
            )
        if not nonempty(fact.get("subject")):
            errors.append(f"{prefix} subject is invalid")
        states = fact.get("states")
        if not isinstance(states, list) or not states:
            errors.append(f"{prefix}.states must be non-empty")
            continue
        positions: list[int] = []
        for state in states:
            if not isinstance(state, dict) or set(state) != {"scene", "value", "reason"}:
                errors.append(f"{prefix} state shape is invalid")
                continue
            if state.get("scene") not in scene_index or any(not nonempty(state.get(key)) for key in ("value", "reason")):
                errors.append(f"{prefix} state reference or text is invalid")
            else:
                positions.append(scene_index[state["scene"]])
        if positions != sorted(positions) or len(positions) != len(set(positions)):
            errors.append(f"{prefix} states must advance through unique scenes")

    phase_indexes: list[int] = []
    total_share = 0.0
    scene_keys = {
        "id", "phases", "pre_state", "goal", "obstacle", "alternative_actions", "choice",
        "choice_basis", "counterfactual_without_choice", "consequence", "promise_action",
        "loop_ids", "continuity_refs", "state_delta", "next_pull", "target_share",
    }
    for index, scene in enumerate(scenes_value, start=1):
        prefix = f"scene {index}"
        scene_pointer = f"/scenes/{index - 1}"
        if not _object_shape(scene, scene_keys, scene_pointer, prefix, errors, diagnostics):
            continue
        for key in (
            "goal", "obstacle", "choice", "choice_basis", "counterfactual_without_choice",
            "consequence", "promise_action",
        ):
            if not nonempty(scene.get(key)) or scene.get(key) == "待填写":
                errors.append(f"{prefix}.{key} must be completed")
        pre_state = scene.get("pre_state")
        if not isinstance(pre_state, dict) or set(pre_state) != {"knowledge", "relationship", "risk"}:
            errors.append(f"{prefix}.pre_state shape is invalid")
        elif any(not nonempty(value) or value == "待填写" for value in pre_state.values()):
            errors.append(f"{prefix}.pre_state must record knowledge, relationship, and risk")
        alternatives = scene.get("alternative_actions")
        if not _nonempty_list(alternatives, 1) or "待填写" in (alternatives or []):
            errors.append(f"{prefix}.alternative_actions must contain at least one real alternative")
        phases = scene.get("phases")
        if not isinstance(phases, list) or not phases:
            _add_diagnostic(
                errors, diagnostics, f"{prefix}.phases are invalid",
                code="SCHEMA_TYPE_INVALID", pointer=f"{scene_pointer}/phases",
                expected="non-empty array", actual=phases,
                hint="Provide one or more ordered phase enum values.",
            )
        else:
            invalid_phases = [(offset, item) for offset, item in enumerate(phases) if item not in PHASES]
            for offset, item in invalid_phases:
                _add_diagnostic(
                    errors, diagnostics, f"{prefix}.phases contains an invalid enum",
                    code="ENUM_INVALID", pointer=f"{scene_pointer}/phases/{offset}",
                    expected=list(PHASES), actual=item,
                    hint="Use a phase exactly as emitted by schema architecture.",
                )
            if not invalid_phases:
                phase_indexes.extend(PHASES.index(item) for item in phases)
        refs = scene.get("loop_ids")
        if not isinstance(refs, list) or not refs or any(item not in loop_ids for item in refs):
            errors.append(f"{prefix}.loop_ids are invalid")
        continuity_refs = scene.get("continuity_refs")
        if not isinstance(continuity_refs, list) or any(item not in continuity_ids for item in continuity_refs):
            errors.append(f"{prefix}.continuity_refs are invalid")
        delta = scene.get("state_delta")
        if not isinstance(delta, dict) or set(delta) != {"knowledge", "relationship", "risk"}:
            errors.append(f"{prefix}.state_delta shape is invalid")
        elif not any(nonempty(value) for value in delta.values()):
            errors.append(f"{prefix} must change knowledge, relationship, or risk")
        if index < len(scenes_value) and not nonempty(scene.get("next_pull")):
            errors.append(f"{prefix}.next_pull must be non-empty")
        share = scene.get("target_share")
        if not isinstance(share, (int, float)) or isinstance(share, bool) or share <= 0:
            errors.append(f"{prefix}.target_share must be positive")
        else:
            total_share += float(share)
    if phase_indexes != sorted(phase_indexes) or set(phase_indexes) != set(range(len(PHASES))):
        errors.append("expanded scene phases must cover all five phases without moving backwards")
    if scenes_value and not 0.98 <= total_share <= 1.02:
        errors.append("scene target_share values must total approximately 1.0")
    for loop in loops:
        if isinstance(loop, dict):
            progression_scenes = [
                step.get("scene") for step in loop.get("progression", []) if isinstance(step, dict)
            ]
            for scene_id in (loop.get("setup_scene"), *progression_scenes, loop.get("payoff_scene")):
                if scene_id in scene_index:
                    scene = scenes_value[scene_index[scene_id]]
                    if loop.get("id") not in scene.get("loop_ids", []):
                        errors.append(f"loop {loop.get('id')} must be referenced by every setup, progression, and payoff scene")

    character = architecture.get("character")
    character_keys = {
        "inertia_choice", "inertia_scene", "cost_escalation", "climax_alternatives",
        "decisive_choice", "decisive_choice_scene", "counterfactual_result", "settlement",
        "emotional_evidence_scene",
    }
    if not isinstance(character, dict) or set(character) != character_keys:
        errors.append("character loop shape is invalid")
    else:
        text_fields = {
            "inertia_choice", "inertia_scene", "decisive_choice", "decisive_choice_scene",
            "counterfactual_result", "settlement", "emotional_evidence_scene",
        }
        if any(not nonempty(character.get(key)) or character.get(key) == "待填写" for key in text_fields):
            errors.append("character loop text and scene fields must be completed")
        for key in ("inertia_scene", "decisive_choice_scene", "emotional_evidence_scene"):
            if character.get(key) not in scene_index:
                errors.append(f"character.{key} does not exist")
        if (
            character.get("inertia_scene") in scene_index
            and character.get("decisive_choice_scene") in scene_index
            and scene_index[character["inertia_scene"]] >= scene_index[character["decisive_choice_scene"]]
        ):
            errors.append("character inertia must precede the decisive choice")
        if (
            character.get("decisive_choice_scene") in scene_index
            and character.get("emotional_evidence_scene") in scene_index
            and scene_index[character["decisive_choice_scene"]] > scene_index[character["emotional_evidence_scene"]]
        ):
            errors.append("character emotional evidence cannot precede the decisive choice")
        alternatives = character.get("climax_alternatives")
        if not _nonempty_list(alternatives, 2) or len(set(alternatives or [])) < 2 or "待填写" in (alternatives or []):
            errors.append("character.climax_alternatives must contain at least two distinct choices")
        escalation = character.get("cost_escalation")
        if not isinstance(escalation, list) or not escalation:
            errors.append("character.cost_escalation must be non-empty")
        else:
            escalation_positions: list[int] = []
            for step_index, step in enumerate(escalation, start=1):
                if not isinstance(step, dict) or set(step) != {"scene", "choice", "cost"}:
                    errors.append(f"character.cost_escalation {step_index} shape is invalid")
                    continue
                if any(not nonempty(step.get(key)) or step.get(key) == "待填写" for key in ("choice", "cost")):
                    errors.append(f"character.cost_escalation {step_index} must be completed")
                if step.get("scene") not in scene_index:
                    errors.append(f"character.cost_escalation {step_index}.scene does not exist")
                else:
                    escalation_positions.append(scene_index[step["scene"]])
            if escalation_positions != sorted(escalation_positions) or len(escalation_positions) != len(set(escalation_positions)):
                errors.append("character.cost_escalation scenes must advance without duplicates")
    promise = architecture.get("promise")
    promise_keys = {"hook", "proof", "payoff", "overdelivery", "forbidden_drift", "decisive_test"}
    if not isinstance(promise, dict) or set(promise) != promise_keys:
        errors.append("promise shape is invalid")
    else:
        if not nonempty(promise.get("hook")) or promise.get("hook") == "待填写":
            errors.append("promise.hook must be completed")
        if not _nonempty_list(promise.get("forbidden_drift"), 1):
            errors.append("promise.forbidden_drift must be non-empty")
        last = -1
        for key in ("proof", "payoff", "overdelivery"):
            item = promise.get(key)
            if not isinstance(item, dict) or set(item) != {"scene", "content"} or item.get("scene") not in scene_index or not nonempty(item.get("content")):
                errors.append(f"promise.{key} is invalid")
                continue
            position = scene_index[item["scene"]]
            if position < last:
                errors.append("promise proof, payoff, and overdelivery cannot move backwards")
            last = position
        payoff = promise.get("payoff")
        if isinstance(payoff, dict) and payoff.get("scene") in scene_index:
            errors.extend(_decisive_test_errors(promise.get("decisive_test"), "promise.decisive_test", scene_index, scene_index[payoff["scene"]]))
    extra = {"diagnostics": diagnostics} if diagnostics else {}
    return result(
        not errors,
        errors,
        artifact=str(path),
        fingerprint=value_hash(architecture) if not errors else None,
        scenes=len(scenes_value),
        loops=len(loops),
        **extra,
    )


def validate_draft(path: Path) -> dict[str, Any]:
    errors: list[str] = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return result(False, [f"cannot read draft: {exc}"])
    body, has_title = story_body(text)
    count = nonspace_characters(text)
    if not has_title:
        errors.append("draft first line must be a Markdown level-one title")
    if not 1000 <= count <= 3000:
        errors.append(f"draft body must contain 1000-3000 non-whitespace characters, got {count}")
    ratio = exact_duplicate_ratio(text)
    if ratio > 0.15:
        errors.append(f"exact duplicate sentence ratio exceeds 0.15: {ratio:.4f}")
    if not body:
        errors.append("draft body must be non-empty")
    return result(not errors, errors, artifact=str(path), fingerprint=content_hash(path), body_characters=count, duplicate_ratio=ratio)


def validate_impact(
    impact_path: Path,
    source_path: Path,
    candidate_path: Path,
    expected_kind: str,
    expected_layer: str,
    expected_target: str | None,
) -> dict[str, Any]:
    errors: list[str] = []
    impact = read_json(impact_path)
    keys = {
        "schema_version", "kind", "layer", "target_dimension", "source", "source_fingerprint",
        "candidate_fingerprint", "resolved_claim_ids", "changes", "protected_invariants",
    }
    if isinstance(impact, dict) and set(impact) - keys - {"extensions"}:
        return result(False, [
            f"revision impact has unknown root property: {name}"
            for name in sorted(set(impact) - keys - {"extensions"})
        ])
    if not isinstance(impact, dict) or not keys.issubset(impact):
        return result(False, [f"revision impact must contain exactly {sorted(keys)} plus optional extensions"])
    if "extensions" in impact and not isinstance(impact["extensions"], dict):
        errors.append("revision impact.extensions must be an object")
    if impact.get("schema_version") != SCHEMA_VERSION:
        errors.append("revision impact schema_version must equal 3")
    if impact.get("kind") != expected_kind or impact.get("kind") not in REVISION_KINDS:
        errors.append("revision impact kind does not match the scheduled revision")
    if impact.get("layer") != expected_layer or impact.get("layer") not in LAYERS:
        errors.append("revision impact layer does not match the scheduled layer")
    if impact.get("target_dimension") != expected_target:
        errors.append("revision impact target_dimension does not match the scheduled target")
    if impact.get("source") != source_path.name or impact.get("source_fingerprint") != content_hash(source_path):
        errors.append("revision impact source snapshot is stale")
    if impact.get("candidate_fingerprint") != content_hash(candidate_path):
        errors.append("revision impact candidate snapshot is stale")
    ids = impact.get("resolved_claim_ids")
    if not isinstance(ids, list) or not ids or len(ids) != len(set(ids)) or any(not nonempty(item) for item in ids):
        errors.append("resolved_claim_ids must contain at least one unique non-empty id")
    changes = impact.get("changes")
    if not isinstance(changes, list) or not changes:
        errors.append("revision impact must list every exact change")
    else:
        for index, change in enumerate(changes, start=1):
            if not isinstance(change, dict) or set(change) != {"before", "after", "claim_ids"}:
                errors.append(f"change {index} must contain before, after, and claim_ids")
                continue
            change_ids = change.get("claim_ids")
            if (
                not isinstance(change_ids, list) or not change_ids
                or len(change_ids) != len(set(change_ids))
                or any(item not in (ids or []) for item in change_ids)
            ):
                errors.append(f"change {index}.claim_ids must reference resolved_claim_ids")
        try:
            source_text = source_path.read_text(encoding="utf-8")
            candidate_text = candidate_path.read_text(encoding="utf-8")
            rebuilt = replace_exact_changes(source_text, changes)
            if rebuilt.replace("\r\n", "\n") != candidate_text.replace("\r\n", "\n"):
                errors.append("changes do not exactly reconstruct the candidate draft")
            similarity = difflib.SequenceMatcher(None, source_text, candidate_text).ratio()
            edit_ratio = 1.0 - similarity
            if expected_kind == "copyedit" and edit_ratio > 0.10:
                errors.append(f"copyedit changes exceed 10%: {edit_ratio:.4f}")
            if expected_kind == "copyedit":
                if len(body_paragraphs(source_text)) != len(body_paragraphs(candidate_text)):
                    errors.append("copyedit must preserve paragraph count")
                if body_sentence_count(source_text) != body_sentence_count(candidate_text):
                    errors.append("copyedit must preserve sentence count")
                if extract_numbers(source_text) != extract_numbers(candidate_text):
                    errors.append("copyedit must preserve numeric expressions")
        except (OSError, Exception) as exc:
            errors.append(str(exc))
            edit_ratio = None
    protected = impact.get("protected_invariants")
    protected_keys = {
        "identity", "timeline", "continuity", "loop_conclusions", "decisive_evidence",
        "character_choice", "ending_meaning", "paragraph_order",
    }
    if not isinstance(protected, dict) or set(protected) != protected_keys or any(value is not True for value in (protected or {}).values()):
        errors.append("all protected_invariants must be explicitly true")
    if expected_kind == "copyedit" and expected_layer != "prose":
        errors.append("copyedit may only use the prose layer")
    return result(not errors, errors, impact=impact, edit_ratio=locals().get("edit_ratio"))


def architecture_fingerprint(spec_path: Path, architecture_path: Path) -> str:
    return value_hash({"spec": read_json(spec_path), "architecture": read_json(architecture_path)})
