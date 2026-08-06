from __future__ import annotations

import copy
import hashlib
from pathlib import Path
from typing import Any

from .model import (
    CLAIM_CONTRACT_VERSION,
    COLD_READER_CONTRACT_VERSION,
    COLD_READER_INPUT_CONTRACT_VERSION,
    CONFIDENCE,
    CONTENT_ROLES,
    COPYEDIT_ROLES,
    MACHINE_CONTRACT_VERSION,
    LITERARY_GATE_CONTRACT_VERSION,
    ProjectError,
    REFERENCE_CLAIM_CONTRACT_VERSION,
    REGRESSION_RISKS,
    SCHEMA_VERSION,
    SEVERITIES,
    TEXT_INDEX_VERSION,
    VERDICTS,
    result,
)
from .schemas import architecture_template, validate_draft
from .storage import (
    body_paragraphs,
    content_hash,
    draft_sentence,
    load_state,
    paragraph_sentences,
    project_path,
    read_json,
    relative_to_project,
    replay_ledger,
    resolve_inside,
    value_hash,
    write_json,
)


SCHEMA_BASE = "https://schemas.local/loop-short-story/v3"
SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
SUPPORTED_SCHEMA_ARTIFACTS = (
    "story-spec",
    "architecture",
    "draft",
    "content-review",
    "copyedit-review",
    "literary-gates",
    "cold-reader",
    "cold-reader-input",
    "adjudication",
    "revision-impact",
    "copyedit-exceptions",
    "next-machine",
    "text-index",
)


def _strict_object(
    properties: dict[str, Any],
    required: list[str] | tuple[str, ...] | None = None,
    *,
    extensions: bool = False,
) -> dict[str, Any]:
    values = dict(properties)
    if extensions:
        values["extensions"] = {"type": "object", "additionalProperties": True}
    return {
        "type": "object",
        "properties": values,
        "required": list(required if required is not None else properties),
        "additionalProperties": False,
    }


def _string(minimum: int = 1) -> dict[str, Any]:
    return {"type": "string", "minLength": minimum}


def _enum(values: tuple[str, ...] | list[str]) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}


def _root(identifier: str, body: dict[str, Any]) -> dict[str, Any]:
    return {"$schema": SCHEMA_DIALECT, "$id": f"{SCHEMA_BASE}/{identifier}.schema.json", **body}


def _reviewer_schema() -> dict[str, Any]:
    return _strict_object({
        "instance_id": _string(),
        "run_id": _string(),
        "independence": _enum(("host_verified", "self_declared")),
    })


def _story_spec_schema() -> dict[str, Any]:
    text = _string()
    premise = _strict_object({key: text for key in (
        "genre", "audience", "theme", "reader_promise", "central_conflict",
        "target_emotion", "ending_strategy",
    )})
    protagonist = _strict_object({key: text for key in ("identity", "desire", "flaw")})
    text_array = {"type": "array", "items": text}
    constraints = _strict_object({
        "forbidden_tropes": {**text_array, "minItems": 1},
        "style_constraints": text_array,
        "credibility_constraints": text_array,
    })
    policy = _strict_object({
        "qualification_floor": {"const": 40},
        "quality_target": {"const": 42},
        "stretch_target": {"const": 44},
        "max_repair_rounds": {"const": 3},
        "max_optimization_rounds": {"const": 2},
        "max_copyedit_rounds": {"const": 2},
    }, extensions=False)
    return _root("story-spec", _strict_object({
        "schema_version": {"const": SCHEMA_VERSION},
        "premise": premise,
        "protagonist": protagonist,
        "constraints": constraints,
        "quality_policy": policy,
    }, extensions=True))


def _architecture_schema() -> dict[str, Any]:
    text = _string()
    scene_ref = _strict_object({"scene": text, "content": text})
    decisive = _strict_object({key: text for key in (
        "required_conclusion", "strongest_alternative", "decisive_support",
        "support_scene", "remaining_uncertainty",
    )})
    promise = _strict_object({
        "hook": text,
        "proof": scene_ref,
        "payoff": scene_ref,
        "overdelivery": scene_ref,
        "forbidden_drift": {"type": "array", "minItems": 1, "items": text},
        "decisive_test": decisive,
    })
    progression = _strict_object({key: text for key in (
        "scene", "evidence_or_pressure", "resulting_action", "cost", "knowledge_delta",
    )})
    loop = _strict_object({
        "id": text,
        "question": text,
        "progression": {"type": "array", "minItems": 1, "items": progression},
        "resolution": text,
        "setup_scene": text,
        "payoff_scene": text,
        "decisive_test": decisive,
    })
    character = _strict_object({
        "inertia_choice": text,
        "inertia_scene": text,
        "cost_escalation": {"type": "array", "minItems": 1, "items": _strict_object({
            "scene": text, "choice": text, "cost": text,
        })},
        "climax_alternatives": {"type": "array", "minItems": 2, "items": text},
        "decisive_choice": text,
        "decisive_choice_scene": text,
        "counterfactual_result": text,
        "settlement": text,
        "emotional_evidence_scene": text,
    })
    continuity = _strict_object({
        "id": text,
        "category": _enum(("time", "count", "location", "identity", "relationship", "object", "rule", "knowledge")),
        "subject": text,
        "states": {"type": "array", "minItems": 1, "items": _strict_object({
            "scene": text, "value": text, "reason": text,
        })},
    })
    state = _strict_object({"knowledge": {"type": "string"}, "relationship": {"type": "string"}, "risk": {"type": "string"}})
    scene = _strict_object({
        "id": text,
        "phases": {"type": "array", "minItems": 1, "items": _enum(("hook", "pressure", "escalation", "decisive_payoff", "aftertaste"))},
        "pre_state": state,
        "goal": text,
        "obstacle": text,
        "alternative_actions": {"type": "array", "minItems": 1, "items": text},
        "choice": text,
        "choice_basis": text,
        "counterfactual_without_choice": text,
        "consequence": text,
        "promise_action": text,
        "loop_ids": {"type": "array", "minItems": 1, "items": text},
        "continuity_refs": {"type": "array", "items": text},
        "state_delta": state,
        "next_pull": {"type": "string"},
        "target_share": {"type": "number", "exclusiveMinimum": 0},
    })
    return _root("architecture", _strict_object({
        "schema_version": {"const": SCHEMA_VERSION},
        "promise": promise,
        "loops": {"type": "array", "minItems": 2, "maxItems": 4, "items": loop},
        "character": character,
        "continuity": {"type": "array", "minItems": 1, "maxItems": 12, "items": continuity},
        "scenes": {"type": "array", "minItems": 4, "maxItems": 8, "items": scene},
    }, extensions=True))


def _draft_schema() -> dict[str, Any]:
    return _root("draft", {
        "type": "string",
        "minLength": 1001,
        "maxLength": 12000,
        "pattern": "^#\\s+\\S",
        "description": "UTF-8 Markdown full draft; deterministic validation additionally enforces 1000-3000 non-whitespace body characters.",
    })


def _location_schema() -> dict[str, Any]:
    return _strict_object({
        "paragraph": {"type": "integer", "minimum": 1},
        "sentence": {"type": "integer", "minimum": 1},
        "exact_quote": _string(),
    })


def _claim_schema(dimensions: tuple[str, ...], tests: tuple[str, ...], layers: tuple[str, ...]) -> dict[str, Any]:
    return _strict_object({
        "id": _string(),
        "rule_id": _string(),
        "dimension": _enum(dimensions),
        "test_id": {"oneOf": [_enum(tests), {"type": "null"}]},
        "verdict": _enum(VERDICTS),
        "severity": _enum(SEVERITIES),
        "citation_id": _string(),
        "diagnosis": _string(8),
        "counterexample": _string(8),
        "minimal_action": _string(8),
        "confidence": _enum(CONFIDENCE),
        "layer": _enum(layers),
        "safe_to_attempt": {"type": "boolean"},
        "regression_risk": _enum(REGRESSION_RISKS),
        "gap_to_five": {"oneOf": [_string(8), {"type": "null"}]},
        "expected_gain": {"type": "integer", "minimum": 0, "maximum": 1},
    })


def _review_schema(phase: str, role: str, contract: dict[str, Any]) -> dict[str, Any]:
    dimensions = tuple(contract["dimensions"])
    tests = tuple(contract["tests"])
    layers = tuple(contract.get("layers", ("prose",)))
    return _strict_object({
        "schema_version": {"const": SCHEMA_VERSION},
        "claim_contract_version": {"const": REFERENCE_CLAIM_CONTRACT_VERSION},
        "phase": {"const": phase},
        "role": {"const": role},
        "reviewer": _reviewer_schema(),
        "draft": _string(),
        "draft_fingerprint": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "text_index": _string(),
        "text_index_fingerprint": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "input_scope": {"const": list(contract["input_scope"])},
        "coverage": _strict_object({
            "paragraph_ids": {"type": "array", "minItems": 1, "items": _string()},
            "sentence_count": {"type": "integer", "minimum": 1},
        }, extensions=False),
        "coverage_anchor_ids": {"type": "array", "minItems": 1, "items": _string()},
        "scores": _strict_object({key: {"type": "integer", "minimum": 0, "maximum": 5} for key in dimensions}, extensions=False),
        "tests": _strict_object({key: {"type": "boolean"} for key in tests}, extensions=False),
        "claims": {"type": "array", "minItems": 1, "items": _claim_schema(dimensions, tests, layers)},
        "summary": _string(12),
    }, extensions=True)


def _review_root(phase: str) -> dict[str, Any]:
    contracts = CONTENT_ROLES if phase == "content" else COPYEDIT_ROLES
    schemas = []
    for role, source in contracts.items():
        contract = dict(source)
        if phase == "copyedit":
            contract["layers"] = ("prose",)
            contract["input_scope"] = ("draft", "copyedit.lock")
        schemas.append(_review_schema(phase, role, contract))
    return _root(f"{phase}-review", {"oneOf": schemas})


def _literary_schema() -> dict[str, Any]:
    location = _location_schema()
    event = _strict_object({
        "id": _string(), "sequence": {"type": "integer", "minimum": 1},
        "location": location, "description": _string(),
    })
    choice = _strict_object({
        "id": _string(), "event_id": _string(), "location": location,
        "known_event_ids": {"type": "array", "minItems": 1, "items": _string()},
        "basis_event_ids": {"type": "array", "minItems": 1, "items": _string()},
        "causal_status": _enum(("supported", "reverse_causality", "uncertain")),
        "diagnosis": _string(),
    })
    timeline = _strict_object({
        "events": {"type": "array", "minItems": 1, "items": event},
        "choices": {"type": "array", "minItems": 1, "items": choice},
        "summary": _string(),
    })
    approval = _strict_object({
        "approved": {"type": "boolean"},
        "source": {"oneOf": [_enum(("story_spec", "architecture")), {"type": "null"}]},
        "source_pointer": {"oneOf": [_string(), {"type": "null"}]},
        "source_value": {},
    })
    drift_check = _strict_object({
        "category": _enum((
            "number", "time", "identity", "key_event", "choice_order",
            "decisive_evidence", "ending_meaning", "object_state",
        )),
        "source": _enum(("story_spec", "architecture")),
        "source_pointer": _string(),
        "source_value": {},
        "draft_evidence": {"type": "array", "minItems": 1, "items": location},
        "status": _enum(("aligned", "minor_noncausal", "critical_drift")),
        "semantic_comparison": _string(),
        "approval": approval,
    })
    drift = _strict_object({
        "checks": {"type": "array", "minItems": 8, "maxItems": 8, "items": drift_check},
        "summary": _string(),
    })
    alternative = _strict_object({
        "target_id": _string(), "mechanism": _string(), "strongest_alternative": _string(),
        "draft_support": {"type": "array", "minItems": 1, "items": location},
        "disposition": _enum(("excluded", "weakened", "equally_plausible")),
        "affected_dimension": {"oneOf": [_enum(("causal_logic", "promise_payoff")), {"type": "null"}]},
        "rationale": _string(),
    })
    alternatives = _strict_object({
        "tests": {"type": "array", "minItems": 1, "items": alternative},
        "summary": _string(),
    })
    binding = _strict_object({
        "claim_id": _string(), "exact_quote": _string(), "quote_exists": {"type": "boolean"},
        "diagnosis_supported": {"type": "boolean"}, "action_applicable": {"type": "boolean"},
        "action_targets_quote": {"oneOf": [{"type": "boolean"}, {"type": "null"}]},
        "rationale": _string(),
    })
    opportunity = _strict_object({
        "claim_id": _string(), "actual_action": _string(), "expected_gain": {"const": 1},
        "regression_risk": _enum(REGRESSION_RISKS), "expected_effect": _string(),
        "executable": {"type": "boolean"},
    })
    return _root("literary-gates", _strict_object({
        "schema_version": {"const": SCHEMA_VERSION},
        "literary_gate_contract_version": {"const": LITERARY_GATE_CONTRACT_VERSION},
        "phase": {"const": "content"},
        "role": {"const": "literary_auditor"},
        "reviewer": _reviewer_schema(),
        "draft": _string(),
        "draft_fingerprint": _string(),
        "story_spec": {"const": "story_spec.json"},
        "story_spec_fingerprint": _string(),
        "architecture": {"const": "architecture.json"},
        "architecture_fingerprint": _string(),
        "input_scope": {"const": ["draft", "story_spec", "architecture", "content_role_reports"]},
        "timeline": timeline,
        "drift": drift,
        "alternatives": alternatives,
        "claim_bindings": {"type": "array", "items": binding},
        "opportunity_checks": {"type": "array", "items": opportunity},
        "summary": _string(),
    }, extensions=True))


def _cold_reader_schema() -> dict[str, Any]:
    location = _location_schema()
    return _root("cold-reader", _strict_object({
        "schema_version": {"const": SCHEMA_VERSION},
        "cold_reader_contract_version": {"const": COLD_READER_CONTRACT_VERSION},
        "cold_reader_input_contract_version": {"const": COLD_READER_INPUT_CONTRACT_VERSION},
        "phase": {"const": "content"},
        "role": {"const": "cold_reader"},
        "reviewer": _reviewer_schema(),
        "draft": _string(),
        "draft_fingerprint": _string(),
        "input_scope": {"const": ["draft"]},
        "review_input": _string(),
        "review_input_fingerprint": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "reading_promise": _strict_object({
            "statement": _string(), "evidence": {"type": "array", "minItems": 1, "items": location},
        }),
        "key_choices": {"type": "array", "minItems": 1, "items": _strict_object({
            "choice": _string(), "location": location, "consequence": _string(),
        })},
        "causal_chain": {"type": "array", "minItems": 1, "items": _strict_object({
            "cause": location, "effect": location, "link": _string(),
        })},
        "strongest_alternative": _strict_object({
            "explanation": _string(), "evidence": {"type": "array", "minItems": 1, "items": location},
            "disposition": _enum(("excluded", "weakened", "equally_plausible")), "rationale": _string(),
        }),
        "top_confusions": {"type": "array", "minItems": 3, "maxItems": 3, "items": _strict_object({
            "id": _string(), "rank": {"type": "integer", "minimum": 1, "maximum": 3},
            "kind": _enum((
                "number", "space", "object", "dialogue", "causal_break", "requires_reread",
                "ellipsis", "dialect", "intentional_repetition", "open_ending", "other",
            )),
            "location": location, "description": _string(), "blocking": {"type": "boolean"},
        })},
        "issue_scan": _strict_object({
            key: {"type": "array", "items": _string()} for key in ("numbers", "space", "objects", "dialogue")
        }),
        "lock_recommendation": _enum(("pass", "block")),
        "summary": _string(),
    }, extensions=True))


def _cold_reader_input_schema() -> dict[str, Any]:
    reserved = _strict_object({
        "id": {"type": "string", "pattern": "^CR[1-3]-0[1-3]$"},
        "rank": {"type": "integer", "minimum": 1, "maximum": 3},
    })
    categories = _strict_object({
        "numbers": {"type": "array", "items": {"const": "number"}},
        "space": {"type": "array", "items": {"const": "space"}},
        "objects": {"type": "array", "items": {"const": "object"}},
        "dialogue": {"type": "array", "items": {"const": "dialogue"}},
    })
    return _root("cold-reader-input", _strict_object({
        "schema_version": {"const": SCHEMA_VERSION},
        "cold_reader_input_contract_version": {"const": COLD_READER_INPUT_CONTRACT_VERSION},
        "review_role": _enum(("cold_reader_1", "cold_reader_2", "cold_reader_3")),
        "draft": _string(),
        "draft_fingerprint": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "reserved_confusions": {"type": "array", "minItems": 3, "maxItems": 3, "items": reserved},
        "issue_scan_categories": categories,
    }, extensions=True))


def _adjudication_schema() -> dict[str, Any]:
    return _root("adjudication", _strict_object({
        "schema_version": {"const": SCHEMA_VERSION},
        "phase": {"const": "copyedit"},
        "role": {"const": "adjudicator"},
        "reviewer": _reviewer_schema(),
        "draft": _string(),
        "draft_fingerprint": _string(),
        "decisions": {"type": "array", "items": _strict_object({
            "claim_id": _string(),
            "disposition": _enum(("confirmed_must_fix", "optional_style", "meaning_sensitive", "rejected")),
            "reason": _string(),
        })},
        "content_lock": _strict_object({key: {"const": True} for key in PROTECTED_INVARIANTS}),
        "new_regressions": {"type": "array", "uniqueItems": True, "items": _enum((
            "grammar", "syntax", "reference", "collocation", "redundancy",
            "rhythm", "readaloud", "dialogue", "paragraph_flow",
        ))},
        "summary": _string(),
    }, extensions=True))


def _impact_schema() -> dict[str, Any]:
    change = _strict_object({
        "before": _string(), "after": _string(),
        "claim_ids": {"type": "array", "minItems": 1, "items": _string()},
    })
    invariants = _strict_object({key: {"const": True} for key in (
        "identity", "timeline", "continuity", "loop_conclusions", "decisive_evidence",
        "character_choice", "ending_meaning", "paragraph_order",
    )}, extensions=False)
    return _root("revision-impact", _strict_object({
        "schema_version": {"const": SCHEMA_VERSION},
        "kind": _enum(("repair", "optimization", "copyedit")),
        "layer": _enum(("premise", "structure", "promise", "character", "prose")),
        "target_dimension": {"oneOf": [_string(), {"type": "null"}]},
        "source": _string(),
        "source_fingerprint": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "candidate_fingerprint": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "resolved_claim_ids": {"type": "array", "minItems": 1, "items": _string()},
        "changes": {"type": "array", "minItems": 1, "items": change},
        "protected_invariants": invariants,
    }, extensions=True))


def _copyedit_exceptions_schema() -> dict[str, Any]:
    item = _strict_object({
        "claim_id": _string(),
        "rationale": _string(),
        "style_constraint": _string(),
    })
    return _root("copyedit-exceptions", _strict_object({
        "schema_version": {"const": SCHEMA_VERSION},
        "items": {"type": "array", "minItems": 1, "items": item},
    }, extensions=True))


def _next_schema() -> dict[str, Any]:
    return _root("next-machine", _strict_object({
        "machine_contract_version": {"const": MACHINE_CONTRACT_VERSION},
        "stage": _string(),
        "state_fingerprint": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "role": {"oneOf": [_string(), {"type": "array", "items": _string()}]},
        "allowed_next_actions": {"type": "array", "minItems": 1, "items": _string()},
        "inputs": {"type": "array", "items": {"type": "object"}},
        "output": {"type": "object"},
        "schema": {"type": "object"},
        "forbidden_provenance": {"type": "object"},
        "resume": {"type": "object"},
    }, extensions=True))


def _text_index_schema() -> dict[str, Any]:
    sentence = _strict_object({
        "paragraph_id": _string(),
        "paragraph": {"type": "integer", "minimum": 1},
        "sentence": {"type": "integer", "minimum": 1},
        "text": _string(),
        "fingerprint": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
    }, extensions=False)
    paragraph = _strict_object({
        "id": _string(),
        "paragraph": {"type": "integer", "minimum": 1},
        "sentence_ids": {"type": "array", "minItems": 1, "items": _string()},
    }, extensions=False)
    return _root("text-index", _strict_object({
        "schema_version": {"const": SCHEMA_VERSION},
        "text_index_version": {"const": TEXT_INDEX_VERSION},
        "draft": _string(),
        "draft_fingerprint": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "paragraphs": {"type": "array", "minItems": 1, "items": paragraph},
        "sentences": {"type": "object", "minProperties": 1, "additionalProperties": sentence},
    }, extensions=True))


def artifact_schema(artifact: str) -> dict[str, Any]:
    normalized = artifact.strip().casefold().replace("_", "-")
    aliases = {"spec": "story-spec", "impact": "revision-impact", "next": "next-machine"}
    normalized = aliases.get(normalized, normalized)
    builders = {
        "story-spec": _story_spec_schema,
        "architecture": _architecture_schema,
        "draft": _draft_schema,
        "content-review": lambda: _review_root("content"),
        "copyedit-review": lambda: _review_root("copyedit"),
        "literary-gates": _literary_schema,
        "cold-reader": _cold_reader_schema,
        "cold-reader-input": _cold_reader_input_schema,
        "adjudication": _adjudication_schema,
        "revision-impact": _impact_schema,
        "copyedit-exceptions": _copyedit_exceptions_schema,
        "next-machine": _next_schema,
        "text-index": _text_index_schema,
    }
    if normalized not in builders:
        raise ProjectError(
            f"unknown schema artifact: {artifact}",
            code="SCHEMA_ARTIFACT_UNKNOWN",
            json_pointer="/artifact",
            expected=list(SUPPORTED_SCHEMA_ARTIFACTS),
            actual=artifact,
            hint="Use one of the published artifact names without translating it.",
        )
    return builders[normalized]()


def _stable_id(prefix: str, text: str, occurrence: int) -> str:
    digest = hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()[:16]
    return f"{prefix}-{digest}-{occurrence:02d}"


def build_text_index(project: Path, draft_rel: str, draft_path: Path) -> dict[str, Any]:
    text = draft_path.read_text(encoding="utf-8")
    paragraph_seen: dict[str, int] = {}
    sentence_seen: dict[str, int] = {}
    paragraphs: list[dict[str, Any]] = []
    sentences: dict[str, dict[str, Any]] = {}
    for paragraph_number, paragraph in enumerate(body_paragraphs(text), start=1):
        paragraph_seen[paragraph] = paragraph_seen.get(paragraph, 0) + 1
        paragraph_id = _stable_id("p", paragraph, paragraph_seen[paragraph])
        sentence_ids: list[str] = []
        for sentence_number, sentence in enumerate(paragraph_sentences(paragraph), start=1):
            sentence_seen[sentence] = sentence_seen.get(sentence, 0) + 1
            sentence_id = _stable_id("s", sentence, sentence_seen[sentence])
            sentence_ids.append(sentence_id)
            sentences[sentence_id] = {
                "paragraph_id": paragraph_id,
                "paragraph": paragraph_number,
                "sentence": sentence_number,
                "text": sentence,
                "fingerprint": value_hash(sentence),
            }
        paragraphs.append({"id": paragraph_id, "paragraph": paragraph_number, "sentence_ids": sentence_ids})
    return {
        "schema_version": SCHEMA_VERSION,
        "text_index_version": TEXT_INDEX_VERSION,
        "draft": draft_rel,
        "draft_fingerprint": content_hash(draft_path),
        "paragraphs": paragraphs,
        "sentences": sentences,
    }


def text_index_path(draft_path: Path) -> Path:
    return draft_path.with_suffix(".text.json")


def ensure_text_index(project: Path, draft_rel: str, draft_path: Path) -> tuple[Path, dict[str, Any]]:
    expected = build_text_index(project, draft_rel, draft_path)
    path = text_index_path(draft_path)
    if path.exists():
        current = read_json(path)
        if current != expected:
            raise ProjectError(
                f"immutable text index is stale: {path}",
                code="TEXT_INDEX_STALE",
                json_pointer="",
                expected=value_hash(expected),
                actual=value_hash(current),
                hint="Restore the immutable draft/index pair; do not regenerate over modified history.",
            )
    else:
        write_json(path, expected)
    return path, expected


def _contract(phase: str, role: str) -> dict[str, Any]:
    contracts = CONTENT_ROLES if phase == "content" else COPYEDIT_ROLES
    if role not in contracts:
        raise ProjectError(
            f"unknown {phase} review role: {role}",
            code="REVIEW_ROLE_INVALID",
            json_pointer="/role",
            expected=sorted(contracts),
            actual=role,
            hint="Use the role emitted by next --machine.",
        )
    contract = dict(contracts[role])
    if phase == "copyedit":
        contract["layers"] = ("prose",)
        contract["input_scope"] = ("draft", "copyedit.lock")
    return contract


def _claim_slots(role: str, contract: dict[str, Any]) -> list[dict[str, Any]]:
    dimensions = tuple(contract["dimensions"])
    tests = tuple(contract["tests"])
    layers = tuple(contract.get("layers", ("prose",)))
    slots: list[tuple[str, str | None]] = []
    for index, test_id in enumerate(tests):
        slots.append((dimensions[index % len(dimensions)], test_id))
    for dimension in dimensions:
        while sum(item[0] == dimension for item in slots) < 2:
            slots.append((dimension, None))
    output: list[dict[str, Any]] = []
    for index, (dimension, test_id) in enumerate(slots, start=1):
        output.append({
            "id": f"{role.upper()}-{index:03d}",
            "rule_id": f"{role.upper()}-EVIDENCE-{index:02d}",
            "dimension": dimension,
            "test_id": test_id,
            "verdict": "__FILL_ENUM__",
            "severity": "__FILL_ENUM__",
            "citation_id": "__FILL_CITATION_ID__",
            "diagnosis": "__FILL_JUDGMENT__",
            "counterexample": "__FILL_JUDGMENT__",
            "minimal_action": "__FILL_ACTION__",
            "confidence": "__FILL_ENUM__",
            "layer": layers[0],
            "safe_to_attempt": False,
            "regression_risk": "__FILL_ENUM__",
            "gap_to_five": None,
            "expected_gain": 0,
        })
    return output


def _reviewer_binding(state: dict[str, Any], instance_id: str | None, run_id: str | None) -> dict[str, str]:
    if bool(instance_id) != bool(run_id):
        raise ProjectError(
            "instance-id and run-id must be supplied together",
            code="PROVENANCE_INCOMPLETE",
            json_pointer="/reviewer",
            expected="both instance_id and run_id",
            actual={"instance_id": instance_id, "run_id": run_id},
            hint="Let the host bind both values before dispatching the Agent task.",
        )
    independence = "host_verified" if state["execution_mode"] == "multi_agent" else "self_declared"
    return {
        "instance_id": instance_id or "__HOST_BIND_INSTANCE_ID__",
        "run_id": run_id or "__HOST_BIND_RUN_ID__",
        "independence": independence,
    }


def _template_location(index: dict[str, Any]) -> dict[str, Any]:
    first = next(iter(index["sentences"].values()))
    return {
        "paragraph": first["paragraph"],
        "sentence": first["sentence"],
        "exact_quote": first["text"],
    }


def _bundle_reports(
    project: Path,
    bundle_raw: str | None,
    phase: str,
    draft_path: Path,
) -> list[dict[str, Any]]:
    if not bundle_raw:
        raise ProjectError(
            f"{phase} aggregate preparation requires --bundle",
            code="REVIEW_BUNDLE_REQUIRED",
            json_pointer="/bundle",
            expected="absolute directory emitted by next --machine",
            actual=bundle_raw,
            hint="Complete the independent role reports in that directory, then rerun this prepare command.",
        )
    bundle = resolve_inside(project, bundle_raw)
    roles = CONTENT_ROLES if phase == "content" else COPYEDIT_ROLES
    reports: list[dict[str, Any]] = []
    for role_name in roles:
        path = bundle / f"{role_name}.json"
        if not path.is_file():
            raise ProjectError(
                f"aggregate preparation is missing {path.name}",
                code="REVIEW_BUNDLE_INCOMPLETE",
                json_pointer=f"/bundle/{path.name}",
                expected="completed prepared role report",
                actual=None,
                hint="Run the role's prepare command, let that isolated Agent fill it, then retry.",
            )
        reports.append(expand_reference_report(read_json(path), draft_path))
    return reports


def _literary_template(
    project: Path,
    state: dict[str, Any],
    reviewer: dict[str, str],
    index: dict[str, Any],
    bundle_raw: str | None,
) -> dict[str, Any]:
    draft_rel = state["current_draft"]
    draft_path = resolve_inside(project, draft_rel)
    reports = _bundle_reports(project, bundle_raw, "content", draft_path)
    claims = [claim for report in reports for claim in report.get("claims", []) if isinstance(claim, dict)]
    location = _template_location(index)
    architecture = read_json(project / "architecture.json")
    targets = ["promise", *[
        item["id"] for item in architecture.get("loops", [])
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    ]]
    drift_checks = []
    for category in (
        "number", "time", "identity", "key_event", "choice_order",
        "decisive_evidence", "ending_meaning", "object_state",
    ):
        drift_checks.append({
            "category": category,
            "source": "__FILL_ENUM__",
            "source_pointer": "__FILL_JSON_POINTER__",
            "source_value": "__FILL_EXACT_SOURCE_VALUE__",
            "draft_evidence": [dict(location)],
            "status": "__FILL_ENUM__",
            "semantic_comparison": "__FILL_JUDGMENT__",
            "approval": {"approved": False, "source": None, "source_pointer": None, "source_value": None},
        })
    return {
        "schema_version": SCHEMA_VERSION,
        "literary_gate_contract_version": LITERARY_GATE_CONTRACT_VERSION,
        "phase": "content",
        "role": "literary_auditor",
        "reviewer": reviewer,
        "draft": draft_rel,
        "draft_fingerprint": content_hash(draft_path),
        "story_spec": "story_spec.json",
        "story_spec_fingerprint": value_hash(read_json(project / "story_spec.json")),
        "architecture": "architecture.json",
        "architecture_fingerprint": value_hash(architecture),
        "input_scope": ["draft", "story_spec", "architecture", "content_role_reports"],
        "timeline": {
            "events": [{"id": "E1", "sequence": 1, "location": dict(location), "description": "__FILL_JUDGMENT__"}],
            "choices": [{
                "id": "CHOICE-1", "event_id": "E1", "location": dict(location),
                "known_event_ids": ["E1"], "basis_event_ids": ["E1"],
                "causal_status": "__FILL_ENUM__", "diagnosis": "__FILL_JUDGMENT__",
            }],
            "summary": "__FILL_JUDGMENT__",
        },
        "drift": {"checks": drift_checks, "summary": "__FILL_JUDGMENT__"},
        "alternatives": {
            "tests": [{
                "target_id": target, "mechanism": "__FILL_JUDGMENT__",
                "strongest_alternative": "__FILL_JUDGMENT__", "draft_support": [dict(location)],
                "disposition": "__FILL_ENUM__", "affected_dimension": None,
                "rationale": "__FILL_JUDGMENT__",
            } for target in targets],
            "summary": "__FILL_JUDGMENT__",
        },
        "claim_bindings": [{
            "claim_id": claim.get("id"), "exact_quote": claim.get("exact_quote"),
            "quote_exists": "__FILL_BOOLEAN__", "diagnosis_supported": "__FILL_BOOLEAN__",
            "action_applicable": claim.get("verdict") in {"fails", "opportunity"},
            "action_targets_quote": None if claim.get("verdict") == "supports" else "__FILL_BOOLEAN__",
            "rationale": "__FILL_JUDGMENT__",
        } for claim in claims],
        "opportunity_checks": [{
            "claim_id": claim.get("id"), "actual_action": claim.get("minimal_action"),
            "expected_gain": claim.get("expected_gain"), "regression_risk": claim.get("regression_risk"),
            "expected_effect": "__FILL_JUDGMENT__", "executable": "__FILL_BOOLEAN__",
        } for claim in claims if claim.get("safe_to_attempt") is True],
        "summary": "__FILL_JUDGMENT__",
    }


def cold_reader_input_contract(state: dict[str, Any], role: str, draft_path: Path) -> dict[str, Any]:
    if role not in {"cold_reader_1", "cold_reader_2", "cold_reader_3"}:
        raise ProjectError(f"unsupported cold-reader role: {role}")
    suffix = role.rsplit("_", 1)[-1]
    return {
        "schema_version": SCHEMA_VERSION,
        "cold_reader_input_contract_version": COLD_READER_INPUT_CONTRACT_VERSION,
        "review_role": role,
        "draft": state["current_draft"],
        "draft_fingerprint": content_hash(draft_path),
        "reserved_confusions": [
            {"id": f"CR{suffix}-{rank:02d}", "rank": rank}
            for rank in range(1, 4)
        ],
        "issue_scan_categories": {
            "numbers": ["number"],
            "space": ["space"],
            "objects": ["object"],
            "dialogue": ["dialogue"],
        },
    }


def cold_reader_input_name(role: str) -> str:
    if role not in {"cold_reader_1", "cold_reader_2", "cold_reader_3"}:
        raise ProjectError(f"unsupported cold-reader role: {role}")
    return f"review-input-cold-reader-{role.rsplit('_', 1)[-1]}.json"


def _cold_reader_template(
    state: dict[str, Any],
    reviewer: dict[str, str],
    index: dict[str, Any],
    role: str,
    draft_path: Path,
    review_input: str,
    review_input_fingerprint: str,
    input_contract: dict[str, Any],
) -> dict[str, Any]:
    location = _template_location(index)
    reserved = input_contract["reserved_confusions"]
    return {
        "schema_version": SCHEMA_VERSION,
        "cold_reader_contract_version": COLD_READER_CONTRACT_VERSION,
        "cold_reader_input_contract_version": COLD_READER_INPUT_CONTRACT_VERSION,
        "phase": "content",
        "role": "cold_reader",
        "reviewer": reviewer,
        "draft": state["current_draft"],
        "draft_fingerprint": content_hash(draft_path),
        "input_scope": ["draft"],
        "review_input": review_input,
        "review_input_fingerprint": review_input_fingerprint,
        "reading_promise": {"statement": "__FILL_JUDGMENT__", "evidence": [dict(location)]},
        "key_choices": [{"choice": "__FILL_JUDGMENT__", "location": dict(location), "consequence": "__FILL_JUDGMENT__"}],
        "causal_chain": [{"cause": dict(location), "effect": dict(location), "link": "__FILL_JUDGMENT__"}],
        "strongest_alternative": {
            "explanation": "__FILL_JUDGMENT__", "evidence": [dict(location)],
            "disposition": "__FILL_ENUM__", "rationale": "__FILL_JUDGMENT__",
        },
        "top_confusions": [{
            "id": identifier, "rank": rank, "kind": "__FILL_ENUM__", "location": dict(location),
            "description": "__FILL_JUDGMENT__", "blocking": "__FILL_BOOLEAN__",
        } for item in reserved for rank, identifier in [(item["rank"], item["id"])]],
        "issue_scan": {"numbers": [], "space": [], "objects": [], "dialogue": []},
        "lock_recommendation": "__FILL_ENUM__",
        "summary": "__FILL_JUDGMENT__",
    }


def _adjudication_template(
    project: Path,
    state: dict[str, Any],
    reviewer: dict[str, str],
    bundle_raw: str | None,
) -> dict[str, Any]:
    draft_rel = state["current_draft"]
    draft_path = resolve_inside(project, draft_rel)
    reports = _bundle_reports(project, bundle_raw, "copyedit", draft_path)
    claim_ids = [
        claim.get("id") for report in reports for claim in report.get("claims", [])
        if isinstance(claim, dict)
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "phase": "copyedit",
        "role": "adjudicator",
        "reviewer": reviewer,
        "draft": draft_rel,
        "draft_fingerprint": content_hash(draft_path),
        "decisions": [{
            "claim_id": claim_id, "disposition": "__FILL_ENUM__", "reason": "__FILL_JUDGMENT__",
        } for claim_id in claim_ids],
        "content_lock": {key: "__FILL_BOOLEAN__" for key in PROTECTED_INVARIANTS},
        "new_regressions": [],
        "summary": "__FILL_JUDGMENT__",
    }


def prepare_review(
    phase: str,
    project_raw: str,
    role: str,
    instance_id: str | None = None,
    run_id: str | None = None,
    output_raw: str | None = None,
    bundle_raw: str | None = None,
) -> dict[str, Any]:
    project = project_path(project_raw)
    state = load_state(project)
    expected_stage = "content_reviewing" if phase == "content" else "copyedit_reviewing"
    if state.get("stage") != expected_stage:
        raise ProjectError(
            f"prepare-review {phase} requires {expected_stage}, got {state.get('stage')}",
            code="STAGE_MISMATCH",
            json_pointer="/stage",
            expected=expected_stage,
            actual=state.get("stage"),
            hint="Run next --machine and prepare only the role requested for the current stage.",
        )
    special = (
        (phase == "content" and (role == "literary_auditor" or role in {"cold_reader_1", "cold_reader_2", "cold_reader_3"}))
        or (phase == "copyedit" and role == "adjudicator")
    )
    contract = None if special else _contract(phase, role)
    draft_rel = state.get("current_draft")
    draft_path = resolve_inside(project, draft_rel)
    index_path, index = ensure_text_index(project, draft_rel, draft_path)
    reviewer = _reviewer_binding(state, instance_id, run_id)
    if role == "literary_auditor":
        report = _literary_template(project, state, reviewer, index, bundle_raw)
        schema_artifact = "literary-gates"
    elif role.startswith("cold_reader_"):
        input_contract = cold_reader_input_contract(state, role, draft_path)
        if output_raw:
            input_path = Path(output_raw).expanduser().resolve().parent / cold_reader_input_name(role)
        else:
            input_path = project / ".agent-outbox" / "review-inputs" / cold_reader_input_name(role)
        if input_path.exists():
            if read_json(input_path) != input_contract:
                raise ProjectError(
                    f"refusing to overwrite immutable cold-reader input contract: {input_path}",
                    code="IMMUTABLE_OUTPUT_EXISTS",
                    json_pointer="/review_input",
                    expected=value_hash(input_contract),
                    actual=value_hash(read_json(input_path)),
                    hint="Use a new review output directory; do not alter the published task contract.",
                )
        else:
            write_json(input_path, input_contract)
        report = _cold_reader_template(
            state, reviewer, index, role, draft_path, input_path.name,
            value_hash(input_contract), input_contract,
        )
        schema_artifact = "cold-reader"
    elif role == "adjudicator":
        report = _adjudication_template(project, state, reviewer, bundle_raw)
        schema_artifact = "adjudication"
    else:
        assert contract is not None
        report = {
        "schema_version": SCHEMA_VERSION,
        "claim_contract_version": REFERENCE_CLAIM_CONTRACT_VERSION,
        "phase": phase,
        "role": role,
        "reviewer": reviewer,
        "draft": draft_rel,
        "draft_fingerprint": content_hash(draft_path),
        "text_index": relative_to_project(project, index_path),
        "text_index_fingerprint": value_hash(index),
        "input_scope": list(contract["input_scope"]),
        "coverage": {
            "paragraph_ids": [item["id"] for item in index["paragraphs"]],
            "sentence_count": len(index["sentences"]),
        },
        "coverage_anchor_ids": [item["sentence_ids"][0] for item in index["paragraphs"]],
        "scores": {dimension: None for dimension in contract["dimensions"]},
        "tests": {test_id: None for test_id in contract["tests"]},
        "claims": _claim_slots(role, contract),
        "summary": "__FILL_JUDGMENT__",
        }
        schema_artifact = f"{phase}-review"
    written = None
    idempotent = False
    if output_raw:
        output = Path(output_raw).expanduser().resolve()
        if output.exists():
            if read_json(output) != report:
                raise ProjectError(
                    f"refusing to overwrite prepared review artifact: {output}",
                    code="IMMUTABLE_OUTPUT_EXISTS",
                    json_pointer="/output",
                    expected=value_hash(report),
                    actual=value_hash(read_json(output)),
                    hint="Choose a new output path or reuse the byte-identical prepared artifact.",
                )
            idempotent = True
        else:
            write_json(output, report)
        written = str(output)
    schema = artifact_schema(schema_artifact)
    allowed_enums: dict[str, Any]
    editable_fields: tuple[str, ...]
    if contract is not None:
        allowed_enums = {
            "verdict": list(VERDICTS),
            "severity": list(SEVERITIES),
            "confidence": list(CONFIDENCE),
            "regression_risk": list(REGRESSION_RISKS),
            "dimension": list(contract["dimensions"]),
            "test_id": list(contract["tests"]),
            "layer": list(contract.get("layers", ("prose",))),
        }
        editable_fields = (
            "scores", "tests", "claims[].verdict", "claims[].severity", "claims[].citation_id",
            "claims[].diagnosis", "claims[].counterexample", "claims[].minimal_action",
            "claims[].confidence", "claims[].regression_risk", "claims[].gap_to_five",
            "claims[].expected_gain", "claims[].safe_to_attempt", "summary",
        )
    else:
        allowed_enums = {
            "schema": schema["$id"],
            "note": "Use only enum values published by schema; do not translate or map them.",
        }
        editable_fields = tuple(
            key for key in report
            if key not in {"schema_version", "phase", "role", "reviewer", "draft", "draft_fingerprint", "input_scope"}
        )
    return result(
        True,
        phase=phase,
        role=role,
        ready_for_agent=bool(instance_id and run_id),
        report=report,
        output=written,
        idempotent=idempotent,
        schema={"artifact": schema_artifact, "$id": schema["$id"]},
        allowed_enums=allowed_enums,
        agent_editable_fields=editable_fields,
    )


def scaffold_architecture(project_raw: str, output_raw: str | None = None) -> dict[str, Any]:
    project = project_path(project_raw)
    spec_path = project / "story_spec.json"
    if not spec_path.is_file():
        raise ProjectError(
            f"missing StorySpec artifact: {spec_path}",
            code="STORY_SPEC_FORMAT_MIGRATION_REQUIRED",
            json_pointer="/story_spec",
            expected="story_spec.json",
            actual="story_spec.yaml" if (project / "story_spec.yaml").exists() else None,
            hint="Rename JSON content to story_spec.json and reapprove it; do not guess legacy YAML semantics.",
        )
    scaffold = architecture_template()
    written = None
    idempotent = False
    if output_raw:
        output = Path(output_raw).expanduser().resolve()
        if output.exists():
            if read_json(output) != scaffold:
                raise ProjectError(f"refusing to overwrite architecture scaffold: {output}")
            idempotent = True
        else:
            write_json(output, scaffold)
        written = str(output)
    return result(
        True,
        artifact="architecture",
        scaffold=scaffold,
        output=written,
        idempotent=idempotent,
        schema={"artifact": "architecture", "$id": artifact_schema("architecture")["$id"]},
        note="The scaffold is canonical and strict but must be completed before approve architecture.",
    )


PROTECTED_INVARIANTS = {
    "identity": True,
    "timeline": True,
    "continuity": True,
    "loop_conclusions": True,
    "decisive_evidence": True,
    "character_choice": True,
    "ending_meaning": True,
    "paragraph_order": True,
}


def _eligible_revision_claims(project: Path, state: dict[str, Any]) -> list[dict[str, Any]]:
    review_rel = state.get("current_review")
    if not review_rel:
        raise ProjectError(
            "revision handoff requires current_review",
            code="REVISION_REVIEW_MISSING",
            json_pointer="/current_review",
            expected="an immutable baseline review bundle",
            actual=review_rel,
            hint="Restore the baseline review before preparing a revision.",
        )
    review = resolve_inside(project, review_rel)
    if not review.is_dir():
        raise ProjectError(f"revision baseline review is missing: {review}")
    decisions: dict[str, str] = {}
    adjudication_path = review / "adjudication.json"
    if adjudication_path.is_file():
        adjudication = read_json(adjudication_path)
        decisions = {
            item.get("claim_id"): item.get("disposition")
            for item in adjudication.get("decisions", [])
            if isinstance(item, dict)
        }
    kind = state.get("next_revision_kind")
    layer = state.get("next_layer")
    target = state.get("target_dimension")
    output: list[dict[str, Any]] = []
    for path in sorted(review.glob("*.json")):
        raw = read_json(path)
        if not isinstance(raw, dict) or not isinstance(raw.get("claims"), list):
            continue
        raw_by_id = {
            claim.get("id"): claim for claim in raw["claims"]
            if isinstance(claim, dict) and isinstance(claim.get("id"), str)
        }
        expanded = raw
        if raw.get("claim_contract_version") == REFERENCE_CLAIM_CONTRACT_VERSION:
            expanded = expand_reference_report(raw, resolve_inside(project, raw.get("draft")))
        for claim in expanded.get("claims", []):
            if not isinstance(claim, dict):
                continue
            identifier = claim.get("id")
            if kind == "repair":
                permitted = claim.get("verdict") == "fails" and claim.get("layer") == layer
            elif kind == "optimization":
                permitted = (
                    claim.get("verdict") == "opportunity"
                    and claim.get("safe_to_attempt") is True
                    and claim.get("dimension") == target
                )
            elif kind == "copyedit":
                disposition = decisions.get(identifier)
                permitted = claim.get("dimension") == target and (
                    disposition == "confirmed_must_fix"
                    or (
                        claim.get("verdict") == "opportunity"
                        and claim.get("safe_to_attempt") is True
                        and disposition == "optional_style"
                    )
                )
            else:
                permitted = False
            if not permitted:
                continue
            raw_claim = raw_by_id.get(identifier, {})
            output.append({
                "claim_id": identifier,
                "role": raw.get("role"),
                "dimension": claim.get("dimension"),
                "verdict": claim.get("verdict"),
                "citation_id": raw_claim.get("citation_id"),
                "evidence": {
                    "location": claim.get("location"),
                    "exact_quote": claim.get("exact_quote"),
                    "diagnosis": claim.get("diagnosis"),
                    "minimal_action": claim.get("minimal_action"),
                    "regression_risk": claim.get("regression_risk"),
                },
            })
    output.sort(key=lambda item: (str(item["role"]), str(item["claim_id"])))
    return output


def _single_exact_change(
    source: str,
    candidate: str,
    claim_ids: list[str],
    evidence_quotes: list[str] | None = None,
) -> dict[str, Any]:
    if source.replace("\r\n", "\n") == candidate.replace("\r\n", "\n"):
        raise ProjectError(
            "revision candidate is unchanged",
            code="REVISION_CANDIDATE_UNCHANGED",
            json_pointer="/candidate",
            expected="a candidate with an actual scoped change",
            actual="same normalized content as source",
            hint="Modify the eligible evidence before preparing the impact artifact.",
        )
    if evidence_quotes and len(evidence_quotes) == 1:
        quote = evidence_quotes[0]
        if isinstance(quote, str) and source.count(quote) == 1:
            position = source.index(quote)
            prefix = source[:position]
            suffix = source[position + len(quote):]
            if candidate.startswith(prefix) and candidate.endswith(suffix):
                candidate_end = len(candidate) - len(suffix) if suffix else len(candidate)
                return {
                    "before": quote,
                    "after": candidate[len(prefix):candidate_end],
                    "claim_ids": claim_ids,
                }
    start = 0
    maximum_prefix = min(len(source), len(candidate))
    while start < maximum_prefix and source[start] == candidate[start]:
        start += 1
    source_end = len(source)
    candidate_end = len(candidate)
    while source_end > start and candidate_end > start and source[source_end - 1] == candidate[candidate_end - 1]:
        source_end -= 1
        candidate_end -= 1
    left = start
    right_source = source_end
    right_candidate = candidate_end
    before = source[left:right_source]
    while (not before or source.count(before) != 1) and (left > 0 or right_source < len(source)):
        if left > 0:
            left -= 1
        elif right_source < len(source):
            right_source += 1
            right_candidate += 1
        before = source[left:right_source]
    if not before or source.count(before) != 1:
        raise ProjectError("could not derive a unique exact revision span")
    after = candidate[left:right_candidate]
    return {"before": before, "after": after, "claim_ids": claim_ids}


def prepare_revision(
    project_raw: str,
    candidate_raw: str,
    claim_ids: list[str],
    output_raw: str | None = None,
) -> dict[str, Any]:
    project = project_path(project_raw)
    state = load_state(project)
    if state.get("stage") not in {"revision_required", "copyedit_revision_required"}:
        raise ProjectError(
            f"prepare-revision requires a revision stage, got {state.get('stage')}",
            code="STAGE_MISMATCH",
            json_pointer="/stage",
            expected=["revision_required", "copyedit_revision_required"],
            actual=state.get("stage"),
            hint="Run next --machine and prepare the artifact only from its requested revision stage.",
        )
    if not claim_ids or len(claim_ids) != len(set(claim_ids)):
        raise ProjectError("prepare-revision needs one or more unique --claim-id values")
    eligible = _eligible_revision_claims(project, state)
    eligible_ids = {item["claim_id"] for item in eligible}
    unknown = sorted(set(claim_ids) - eligible_ids)
    if unknown:
        raise ProjectError(
            f"claim ids are not eligible for the scheduled revision: {unknown}",
            code="REVISION_CLAIM_INELIGIBLE",
            json_pointer="/resolved_claim_ids",
            expected=sorted(eligible_ids),
            actual=unknown,
            hint="Choose claim IDs exactly from next --machine eligible_claims.",
        )
    source_rel = state.get("current_draft")
    source_path = resolve_inside(project, source_rel)
    candidate_path = Path(candidate_raw).expanduser().resolve()
    candidate_check = validate_draft(candidate_path)
    if not candidate_check["ok"]:
        return candidate_check
    source_text = source_path.read_text(encoding="utf-8")
    candidate_text = candidate_path.read_text(encoding="utf-8")
    selected_evidence = [
        item["evidence"]["exact_quote"] for item in eligible
        if item["claim_id"] in claim_ids and isinstance(item.get("evidence", {}).get("exact_quote"), str)
    ]
    impact = {
        "schema_version": SCHEMA_VERSION,
        "kind": state.get("next_revision_kind"),
        "layer": state.get("next_layer"),
        "target_dimension": state.get("target_dimension"),
        "source": source_path.name,
        "source_fingerprint": content_hash(source_path),
        "candidate_fingerprint": content_hash(candidate_path),
        "resolved_claim_ids": claim_ids,
        "changes": [_single_exact_change(source_text, candidate_text, claim_ids, selected_evidence)],
        "protected_invariants": dict(PROTECTED_INVARIANTS),
    }
    output = Path(output_raw).expanduser().resolve() if output_raw else candidate_path.with_suffix(".impact.json")
    idempotent = False
    if output.exists():
        if read_json(output) != impact:
            raise ProjectError(f"refusing to overwrite prepared revision impact: {output}")
        idempotent = True
    else:
        write_json(output, impact)
    return result(
        True,
        impact=impact,
        output=str(output),
        idempotent=idempotent,
        eligible_claims=eligible,
        schema={"artifact": "revision-impact", "$id": artifact_schema("revision-impact")["$id"]},
    )


def _exceptions_template(claim_ids: list[str]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "items": [
            {"claim_id": identifier, "rationale": "", "style_constraint": ""}
            for identifier in claim_ids
        ],
    }


def prepare_exceptions(project_raw: str, output_raw: str | None = None) -> dict[str, Any]:
    project = project_path(project_raw)
    state = load_state(project)
    pending = state.get("pending_decision")
    if state.get("stage") != "human_decision_required" or not isinstance(pending, dict) or pending.get("kind") != "meaning_sensitive":
        raise ProjectError(
            "prepare-exceptions requires a pending meaning_sensitive decision",
            code="STAGE_MISMATCH",
            json_pointer="/pending_decision/kind",
            expected="meaning_sensitive",
            actual=pending.get("kind") if isinstance(pending, dict) else None,
            hint="Use the action emitted by next --machine for the current human decision.",
        )
    claim_ids = pending.get("claim_ids")
    if not isinstance(claim_ids, list) or not claim_ids:
        raise ProjectError("meaning_sensitive decision has no claim_ids")
    template = _exceptions_template(claim_ids)
    output = Path(output_raw).expanduser().resolve() if output_raw else project / "copyedit" / "exceptions.json"
    current = read_json(output) if output.exists() else None
    initial = {"schema_version": SCHEMA_VERSION, "items": []}
    idempotent = current == template
    if current not in (None, initial, template):
        raise ProjectError(f"refusing to overwrite non-empty copyedit exceptions: {output}")
    if not idempotent:
        write_json(output, template)
    style_constraints = read_json(project / "story_spec.json")["constraints"]["style_constraints"]
    return result(
        True,
        template=template,
        output=str(output),
        idempotent=idempotent,
        pending_claim_ids=claim_ids,
        allowed_style_constraints=style_constraints,
        schema={"artifact": "copyedit-exceptions", "$id": artifact_schema("copyedit-exceptions")["$id"]},
        next_action="Fill rationale and one approved style_constraint for every item, then run decide accept.",
    )


def _path_input(project: Path, relative: str | None, scope: str) -> dict[str, Any] | None:
    if not relative:
        return None
    path = resolve_inside(project, relative)
    return {
        "scope": scope,
        "path": relative,
        "absolute_path": str(path),
        "fingerprint": content_hash(path) if path.suffix == ".md" else value_hash(read_json(path)),
    }


def _all_provenance(project: Path) -> dict[str, list[str]]:
    instances: set[str] = set()
    runs: set[str] = set()
    _, events = replay_ledger(project)
    for event in events:
        details = event.get("details", {})
        for instance_key, run_key in (("author_instance_id", "author_run_id"),):
            if details.get(instance_key):
                instances.add(str(details[instance_key]))
            if details.get(run_key):
                runs.add(str(details[run_key]))
        manifest_rel = details.get("manifest")
        if manifest_rel:
            manifest = read_json(resolve_inside(project, manifest_rel))
            for item in manifest.get("provenance", []):
                if item.get("instance_id"):
                    instances.add(str(item["instance_id"]))
                if item.get("run_id"):
                    runs.add(str(item["run_id"]))
    return {"instance_ids": sorted(instances), "run_ids": sorted(runs)}


def next_machine(project_raw: str) -> dict[str, Any]:
    project = project_path(project_raw)
    state = load_state(project)
    stage = state["stage"]
    mapping: dict[str, dict[str, Any]] = {
        "initialized": {
            "role": "story_spec_author",
            "actions": ["validate spec", "approve spec"],
            "artifact": "story-spec",
            "output": "story_spec.json",
        },
        "spec_approved": {
            "role": "architect",
            "actions": ["scaffold architecture", "validate architecture", "approve architecture"],
            "artifact": "architecture",
            "output": "architecture.json",
        },
        "architecture_approved": {
            "role": "story_author",
            "actions": ["record-draft"],
            "artifact": "draft",
            "output": ".agent-outbox/candidate.md",
        },
        "content_reviewing": {
            "role": list(CONTENT_ROLES),
            "actions": ["prepare-review content", "record-review content"],
            "artifact": "content-review",
            "output": ".agent-outbox/content-review",
        },
        "revision_required": {
            "role": "revision_author",
            "actions": ["record-draft --impact"],
            "artifact": "revision-impact",
            "output": ".agent-outbox/revision-impact.json",
        },
        "human_decision_required": {
            "role": "author",
            "actions": ["decide accept", "decide reject"],
            "artifact": "next-machine",
            "output": "state transition only",
        },
        "copyedit_reviewing": {
            "role": list(COPYEDIT_ROLES),
            "actions": ["prepare-review copyedit", "record-review copyedit"],
            "artifact": "copyedit-review",
            "output": ".agent-outbox/copyedit-review",
        },
        "copyedit_revision_required": {
            "role": "copyeditor",
            "actions": ["record-draft --impact"],
            "artifact": "revision-impact",
            "output": ".agent-outbox/copyedit-impact.json",
        },
        "copyedit_approval_required": {
            "role": "author",
            "actions": ["decide approve-fallback"],
            "artifact": "next-machine",
            "output": "state transition only",
        },
        "publication_ready": {
            "role": "release_editor",
            "actions": ["release"],
            "artifact": "next-machine",
            "output": ".agent-outbox/release-metadata.json",
        },
        "complete": {
            "role": "none",
            "actions": ["validate project"],
            "artifact": "next-machine",
            "output": "final.md",
        },
        "stopped": {
            "role": "author",
            "actions": ["inspect blocking diagnostics"],
            "artifact": "next-machine",
            "output": "no automatic output",
        },
    }
    if stage not in mapping:
        raise ProjectError(f"next --machine does not recognize stage {stage}")
    route = dict(mapping[stage])
    pending = state.get("pending_decision")
    if stage == "human_decision_required":
        pending_kind = pending.get("kind") if isinstance(pending, dict) else None
        if pending_kind == "meaning_sensitive":
            route.update({
                "actions": ["prepare-exceptions", "decide accept"],
                "artifact": "copyedit-exceptions",
                "output": "copyedit/exceptions.json",
            })
        elif pending_kind not in {"content_tradeoff", "copyedit_tradeoff"}:
            route.update({
                "actions": ["inspect pending_decision"],
                "artifact": "next-machine",
                "output": "state transition only",
            })
    inputs: list[dict[str, Any]] = []
    for relative, scope in (
        ("story_spec.json", "story_spec"),
        ("architecture.json", "architecture"),
        (state.get("current_draft"), "draft"),
        (state.get("current_review"), "current_review"),
        (state.get("copyedit_lock"), "copyedit.lock"),
    ):
        if not relative:
            continue
        path = project / relative
        if path.is_file():
            item = _path_input(project, relative, scope)
            if item:
                inputs.append(item)
        elif path.is_dir():
            inputs.append({"scope": scope, "path": relative, "absolute_path": str(path)})
    schema = artifact_schema(route["artifact"]) if route["artifact"] in SUPPORTED_SCHEMA_ARTIFACTS else None
    output_value: dict[str, Any]
    eligible: list[dict[str, Any]] = []
    source_info: dict[str, Any] | None = None
    if stage in {"revision_required", "copyedit_revision_required"}:
        eligible = _eligible_revision_claims(project, state)
        source_info = _path_input(project, state.get("current_draft"), "source")
        candidate_rel = ".agent-outbox/revision-candidate.md"
        impact_rel = ".agent-outbox/revision-impact.json"
        output_value = {
            "candidate": {"path": candidate_rel, "absolute_path": str((project / candidate_rel).resolve())},
            "impact": {"path": impact_rel, "absolute_path": str((project / impact_rel).resolve())},
        }
    else:
        output_value = {
            "path": route["output"],
            "absolute_path": str((project / route["output"]).resolve()) if not route["output"].endswith("only") else None,
        }
    machine = {
        "machine_contract_version": MACHINE_CONTRACT_VERSION,
        "stage": stage,
        "state_fingerprint": value_hash(state),
        "role": route["role"],
        "allowed_next_actions": route["actions"],
        "inputs": inputs,
        "output": output_value,
        "schema": {
            "artifact": route["artifact"],
            "$id": schema.get("$id") if schema else None,
            "command": f"python scripts/loop_project.py schema {route['artifact']}",
        },
        "forbidden_provenance": _all_provenance(project),
        "resume": {
            "ledger_tail_hash": state.get("ledger_tail_hash"),
            "idempotency_key": value_hash({"stage": stage, "tail": state.get("ledger_tail_hash"), "output": output_value}),
            "cache_repair_command": f"python scripts/loop_project.py status \"{project}\" --repair-cache",
        },
    }
    if stage == "spec_approved":
        architecture_output = (project / "architecture.json").resolve()
        scaffold_argv = [
            "python", "scripts/loop_project.py", "scaffold", "architecture",
            str(project), "--output", str(architecture_output),
        ]
        machine["scaffold"] = {
            "argv": scaffold_argv,
            "command": " ".join(f'"{item}"' if " " in item else item for item in scaffold_argv),
            "output": {"path": "architecture.json", "absolute_path": str(architecture_output)},
            "schema": {
                "artifact": "architecture",
                "$id": artifact_schema("architecture")["$id"],
                "command": "python scripts/loop_project.py schema architecture",
            },
        }
    if stage == "architecture_approved":
        candidate = (project / route["output"]).resolve()
        record_argv = [
            "python", "scripts/loop_project.py", "record-draft", str(project), str(candidate),
            "--author-instance-id", "<instance-id>", "--author-run-id", "<run-id>",
        ]
        machine["record_draft"] = {
            "argv": record_argv,
            "command": " ".join(f'"{item}"' if " " in item else item for item in record_argv),
            "output": {"path": route["output"], "absolute_path": str(candidate)},
            "schema": {
                "artifact": "draft", "$id": artifact_schema("draft")["$id"],
                "command": "python scripts/loop_project.py schema draft",
            },
        }
    if stage in {"revision_required", "copyedit_revision_required"}:
        machine.update({
            "next_revision_kind": state.get("next_revision_kind"),
            "next_layer": state.get("next_layer"),
            "target_dimension": state.get("target_dimension"),
            "source": source_info,
            "eligible_claim_ids": [item["claim_id"] for item in eligible],
            "eligible_claims": eligible,
            "protected_invariants": dict(PROTECTED_INVARIANTS),
            "revision_enums": {
                "kind": [state.get("next_revision_kind")],
                "layer": [state.get("next_layer")],
                "target_dimension": [state.get("target_dimension")],
            },
            "prepare_command": (
                f"python scripts/loop_project.py prepare-revision \"{project}\" "
                f"\"{output_value['candidate']['absolute_path']}\" --claim-id <eligible-claim-id> "
                f"--output \"{output_value['impact']['absolute_path']}\""
            ),
        })
    if stage in {"content_reviewing", "copyedit_reviewing"}:
        phase = "content" if stage == "content_reviewing" else "copyedit"
        review_directory = (project / route["output"]).resolve()
        role_commands: list[dict[str, Any]] = []
        aggregate_roles = (
            ["literary_auditor", "cold_reader_1", "cold_reader_2"]
            if phase == "content" else ["adjudicator"]
        )
        for role in [*route["role"], *aggregate_roles]:
            if role == "literary_auditor":
                filename = "literary-gates.json"
                schema_artifact = "literary-gates"
            elif role.startswith("cold_reader_"):
                filename = f"cold-reader-{role.rsplit('_', 1)[-1]}.json"
                schema_artifact = "cold-reader"
            elif role == "adjudicator":
                filename = "adjudication.json"
                schema_artifact = "adjudication"
            else:
                filename = f"{role}.json"
                schema_artifact = f"{phase}-review"
            role_output = review_directory / filename
            argv = [
                "python", "scripts/loop_project.py", "prepare-review", phase,
                str(project), role,
                "--instance-id", "<instance-id>",
                "--run-id", "<run-id>",
                "--output", str(role_output),
            ]
            if role in {"literary_auditor", "adjudicator"}:
                argv.extend(["--bundle", str(review_directory)])
            role_commands.append({
                "role": role,
                "output": {"path": f"{route['output']}/{filename}", "absolute_path": str(role_output)},
                "schema": {
                    "artifact": schema_artifact,
                    "$id": artifact_schema(schema_artifact)["$id"],
                    "command": f"python scripts/loop_project.py schema {schema_artifact}",
                },
                "prepare_review": {
                    "argv": argv,
                    "command": " ".join(f'\"{item}\"' if " " in item else item for item in argv),
                },
            })
            if role.startswith("cold_reader_"):
                input_contract = cold_reader_input_contract(
                    state, role, resolve_inside(project, state["current_draft"])
                )
                role_commands[-1]["review_input"] = {
                    "path": f"{route['output']}/{cold_reader_input_name(role)}",
                    "absolute_path": str((review_directory / cold_reader_input_name(role)).resolve()),
                    "fingerprint": value_hash(input_contract),
                    "contract": input_contract,
                    "schema": {
                        "artifact": "cold-reader-input",
                        "$id": artifact_schema("cold-reader-input")["$id"],
                        "command": "python scripts/loop_project.py schema cold-reader-input",
                    },
                }
        record_argv = [
            "python", "scripts/loop_project.py", "record-review", phase,
            str(project), str(review_directory),
        ]
        machine.update({
            "prepare_review_commands": [item for item in role_commands if item["role"] in route["role"]],
            "aggregate_prepare_commands": [item for item in role_commands if item["role"] in aggregate_roles],
            "record_review": {
                "argv": record_argv,
                "command": " ".join(f'\"{item}\"' if " " in item else item for item in record_argv),
                "directory": {"path": route["output"], "absolute_path": str(review_directory)},
            },
        })
    if stage == "human_decision_required" and isinstance(pending, dict) and pending.get("kind") == "meaning_sensitive":
        claim_ids = pending.get("claim_ids", [])
        machine.update({
            "pending_decision": pending,
            "exceptions_template": _exceptions_template(claim_ids),
            "allowed_style_constraints": read_json(project / "story_spec.json")["constraints"]["style_constraints"],
            "prepare_command": f"python scripts/loop_project.py prepare-exceptions \"{project}\"",
            "accept_command": f"python scripts/loop_project.py decide \"{project}\" accept",
        })
    return result(True, **machine, machine=machine)


def expand_reference_report(report: dict[str, Any], draft_path: Path) -> dict[str, Any]:
    """Expand v3 citation IDs in memory; never rewrite the raw Agent artifact."""
    if report.get("claim_contract_version") != REFERENCE_CLAIM_CONTRACT_VERSION:
        return report
    index_path = text_index_path(draft_path)
    if not index_path.is_file():
        raise ProjectError(
            f"reference report requires immutable text index: {index_path}",
            code="TEXT_INDEX_MISSING",
            json_pointer="/text_index",
            expected=str(index_path),
            actual=None,
            hint="Prepare the review again from the current recorded draft.",
        )
    index = read_json(index_path)
    expected_rel = str(index_path.relative_to(draft_path.parent.parent)).replace("\\", "/")
    if report.get("text_index") != expected_rel or report.get("text_index_fingerprint") != value_hash(index):
        raise ProjectError(
            "reference report targets a stale text index",
            code="TEXT_INDEX_FINGERPRINT_MISMATCH",
            json_pointer="/text_index_fingerprint",
            expected=value_hash(index),
            actual=report.get("text_index_fingerprint"),
            hint="Discard the report and use prepare-review against the current draft.",
        )
    sentences = index.get("sentences", {})
    paragraphs = index.get("paragraphs", [])
    expanded = copy.deepcopy(report)
    expanded["claim_contract_version"] = CLAIM_CONTRACT_VERSION
    expanded.pop("text_index", None)
    expanded.pop("text_index_fingerprint", None)
    paragraph_ids = expanded.get("coverage", {}).pop("paragraph_ids", None)
    expected_paragraph_ids = [item.get("id") for item in paragraphs]
    if paragraph_ids != expected_paragraph_ids:
        raise ProjectError("reference report paragraph coverage is stale")
    expanded["coverage"]["paragraphs"] = list(range(1, len(paragraphs) + 1))
    anchor_ids = expanded.pop("coverage_anchor_ids", None)
    expanded["coverage_anchors"] = []
    for anchor_index, citation_id in enumerate(anchor_ids if isinstance(anchor_ids, list) else []):
        sentence = sentences.get(citation_id)
        if not isinstance(sentence, dict):
            raise ProjectError(
                f"unknown coverage citation_id: {citation_id}",
                code="CITATION_ID_UNKNOWN",
                json_pointer=f"/coverage_anchor_ids/{anchor_index}",
                expected="an ID from the immutable text index",
                actual=citation_id,
                hint="Choose a coverage ID emitted by prepare-review.",
            )
        expanded["coverage_anchors"].append({
            "paragraph": sentence["paragraph"],
            "sentence": sentence["sentence"],
            "exact_quote": sentence["text"],
        })
    for claim_index, claim in enumerate(expanded.get("claims", [])):
        citation_id = claim.pop("citation_id", None)
        sentence = sentences.get(citation_id)
        if not isinstance(sentence, dict):
            raise ProjectError(
                f"unknown claim citation_id: {citation_id}",
                code="CITATION_ID_UNKNOWN",
                json_pointer=f"/claims/{claim_index}/citation_id",
                expected="an ID from the immutable text index",
                actual=citation_id,
                hint="Choose a citation_id emitted by prepare-review; do not paste or reconstruct the quote.",
            )
        claim["location"] = {"paragraph": sentence["paragraph"], "sentence": sentence["sentence"]}
        claim["exact_quote"] = sentence["text"]
    return expanded
