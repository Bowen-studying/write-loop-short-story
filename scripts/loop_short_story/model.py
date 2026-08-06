from __future__ import annotations

from typing import Any


SCHEMA_VERSION = 3
CLAIM_CONTRACT_VERSION = 2
REFERENCE_CLAIM_CONTRACT_VERSION = 3
TEXT_INDEX_VERSION = 1
MACHINE_CONTRACT_VERSION = 1
LITERARY_GATE_CONTRACT_VERSION = 1
COLD_READER_CONTRACT_VERSION = 1
COLD_READER_INPUT_CONTRACT_VERSION = 1


class ProjectError(RuntimeError):
    """Raised when a project artifact or transition is invalid."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "PROJECT_ERROR",
        json_pointer: str = "",
        expected: Any = None,
        actual: Any = None,
        hint: str = "Read state.json and run the command shown by next --machine.",
    ) -> None:
        super().__init__(message)
        self.diagnostic = {
            "code": code,
            "json_pointer": json_pointer,
            "expected": expected,
            "actual": actual if actual is not None else message,
            "hint": hint,
        }


CONTENT_ROLES = {
    "causality": {
        "dimensions": ("causal_logic", "information_progression"),
        "tests": (
            "actions_follow_causes",
            "continuity_is_consistent",
            "story_loops_close",
            "closure_excludes_stronger_alternative",
            "payoff_uses_prepared_elements",
        ),
        "layers": ("structure",),
        "input_scope": ("draft", "architecture.continuity"),
    },
    "conversion": {
        "dimensions": ("topic_differentiation", "opening_conversion", "promise_payoff"),
        "tests": ("opening_makes_promise_clear", "early_proof_supports_promise"),
        "layers": ("premise", "promise"),
        "input_scope": ("draft", "story_spec.reader_promise"),
    },
    "character": {
        "dimensions": ("protagonist_agency", "emotional_impact"),
        "tests": ("protagonist_choice_drives_result", "ending_delivers_target_emotion"),
        "layers": ("character",),
        "input_scope": ("draft", "story_spec.protagonist", "story_spec.target_emotion"),
    },
    "prose": {
        "dimensions": ("prose_naturalness", "ending_aftertaste"),
        "tests": ("domain_and_spatial_language_is_credible",),
        "layers": ("prose",),
        "input_scope": ("draft", "story_spec.style_constraints", "story_spec.credibility_constraints"),
    },
}

COPYEDIT_ROLES = {
    "syntax": {
        "dimensions": ("grammar_integrity", "collocation_word_order", "precision_concision"),
        "tests": ("sentences_parse_on_first_read", "wording_is_idiomatic", "no_avoidable_redundancy"),
    },
    "coherence": {
        "dimensions": ("referential_clarity", "sentence_logic", "local_transition"),
        "tests": ("references_are_unambiguous", "dialogue_speakers_are_clear", "local_logic_needs_no_reread"),
    },
    "readaloud": {
        "dimensions": ("rhythm_readability", "repetition_naturalness", "punctuation_dialogue_flow"),
        "tests": ("rhythm_reads_aloud", "repetition_is_intentional", "punctuation_supports_voice"),
    },
}

CONTENT_DIMENSIONS = tuple(
    dimension for contract in CONTENT_ROLES.values() for dimension in contract["dimensions"]
)
CONTENT_TESTS = tuple(test for contract in CONTENT_ROLES.values() for test in contract["tests"])
COPYEDIT_DIMENSIONS = tuple(
    dimension for contract in COPYEDIT_ROLES.values() for dimension in contract["dimensions"]
)
COPYEDIT_TESTS = tuple(test for contract in COPYEDIT_ROLES.values() for test in contract["tests"])

DIMENSION_LAYER = {
    "topic_differentiation": "premise",
    "opening_conversion": "promise",
    "promise_payoff": "promise",
    "causal_logic": "structure",
    "information_progression": "structure",
    "protagonist_agency": "character",
    "emotional_impact": "character",
    "prose_naturalness": "prose",
    "ending_aftertaste": "prose",
}

CONTENT_CRITICAL = ("opening_conversion", "causal_logic", "promise_payoff")
PHASES = ("hook", "pressure", "escalation", "decisive_payoff", "aftertaste")
CONTINUITY_CATEGORIES = (
    "time", "count", "location", "identity", "relationship", "object", "rule", "knowledge"
)
SEVERITIES = ("none", "minor", "major", "blocker")
VERDICTS = ("supports", "fails", "opportunity")
CONFIDENCE = ("low", "medium", "high")
REGRESSION_RISKS = ("low", "medium", "high")
LAYERS = ("premise", "structure", "promise", "character", "prose")
REVISION_KINDS = ("repair", "optimization", "copyedit")
EXECUTION_MODES = ("multi_agent", "single_agent_fallback")
ENTRY_MODES = ("new_idea", "existing_material")
CONCEPT_CRITERIA = (
    "hook_clarity",
    "differentiation",
    "emotional_pressure",
    "visual_specificity",
    "short_form_feasibility",
)

DEFAULT_POLICY = {
    "qualification_floor": 40,
    "quality_target": 42,
    "stretch_target": 44,
    "max_repair_rounds": 3,
    "max_optimization_rounds": 2,
    "max_copyedit_rounds": 2,
}

INITIAL_STATE = {
    "schema_version": SCHEMA_VERSION,
    "stage": "initialized",
    "execution_mode": "multi_agent",
    "entry_mode": "new_idea",
    "revision": -1,
    "review_round": 0,
    "repair_count": 0,
    "optimization_count": 0,
    "copyedit_count": 0,
    "current_draft": None,
    "current_draft_kind": None,
    "current_review": None,
    "best_draft": None,
    "best_review": None,
    "best_score": None,
    "best_scores": None,
    "copyedit_lock": None,
    "copyedit_best_draft": None,
    "copyedit_best_review": None,
    "copyedit_best_score": None,
    "copyedit_best_scores": None,
    "next_layer": None,
    "next_revision_kind": None,
    "target_dimension": None,
    "target_opportunity_id": None,
    "attempted_opportunity_ids": [],
    "failed_opportunity_ids": [],
    "pending_decision": None,
    "quality_stop_reason": None,
    "copyedit_stop_reason": None,
    "approvals": {"concepts": None, "spec": None, "architecture": None},
    "final_file": None,
}


def _diagnostic(message: str) -> dict[str, Any]:
    lowered = message.casefold()
    if "unknown root property:" in lowered:
        property_name = message.split(":", 1)[1].strip() if ":" in message else ""
        code = "SCHEMA_SHAPE_INVALID"
        pointer = f"/{property_name}" if property_name else ""
        expected: Any = "no unknown root property; put host metadata under /extensions"
        hint = "Remove the property or move host-only metadata into the root extensions object."
        return {
            "code": code,
            "json_pointer": pointer,
            "expected": expected,
            "actual": property_name,
            "hint": hint,
        }
    if "must contain exactly" in lowered or "shape is invalid" in lowered:
        code = "SCHEMA_SHAPE_INVALID"
        pointer = ""
        expected = "canonical fields only; put host metadata under /extensions"
        hint = "Run schema <artifact> and regenerate the artifact from the published canonical schema."
    elif "schema_version" in lowered or "schema version" in lowered:
        code = "SCHEMA_VERSION_UNSUPPORTED"
        pointer = "/schema_version"
        expected: Any = SCHEMA_VERSION
        hint = f"Regenerate the artifact with schema_version {SCHEMA_VERSION}; do not normalize an older Agent answer."
    elif "missing" in lowered or "must be non-empty" in lowered or "required" in lowered:
        code = "REQUIRED_VALUE_MISSING"
        pointer = ""
        expected = "required non-empty value"
        hint = "Use prepare-review or next --machine so deterministic fields are prefilled."
    elif "one of" in lowered or " is invalid" in lowered or "outside" in lowered:
        code = "ENUM_INVALID"
        pointer = ""
        expected = "one of the enum values published by schema <artifact>"
        hint = "Copy an enum value exactly; the coordinator must not translate or map it."
    elif "stale" in lowered or "fingerprint" in lowered:
        code = "FINGERPRINT_MISMATCH"
        pointer = ""
        expected = "current immutable artifact fingerprint"
        hint = "Discard the stale response and prepare a new task from the current project state."
    else:
        code = "VALIDATION_ERROR"
        pointer = ""
        expected = "artifact satisfying the current contract"
        hint = "Inspect the message and the schema; correct the originating artifact without semantic coordinator repair."
    return {
        "code": code,
        "json_pointer": pointer,
        "expected": expected,
        "actual": message,
        "hint": hint,
    }


def result(ok: bool, errors: list[str] | None = None, warnings: list[str] | None = None, **extra: Any) -> dict[str, Any]:
    messages = errors or []
    value: dict[str, Any] = {
        "ok": ok,
        "errors": messages,
        "warnings": warnings or [],
        "diagnostics": [] if ok else [_diagnostic(message) for message in messages],
    }
    value.update(extra)
    return value
