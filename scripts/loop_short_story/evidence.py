from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .model import (
    CLAIM_CONTRACT_VERSION,
    CONFIDENCE,
    CONTENT_CRITICAL,
    CONTENT_DIMENSIONS,
    CONTENT_ROLES,
    COPYEDIT_DIMENSIONS,
    COPYEDIT_ROLES,
    ProjectError,
    REGRESSION_RISKS,
    SCHEMA_VERSION,
    SEVERITIES,
    VERDICTS,
    result,
)
from .schemas import nonempty
from .literary_gates import validate_literary_bundle
from .storage import (
    body_paragraphs,
    body_sentence_count,
    content_hash,
    draft_location,
    draft_sentence,
    read_json,
)
from .agent_dx import expand_reference_report


CLAIM_KEYS = {
    "id", "rule_id", "dimension", "test_id", "verdict", "severity", "location",
    "exact_quote", "diagnosis", "counterexample", "minimal_action", "confidence", "layer",
    "safe_to_attempt", "regression_risk", "gap_to_five", "expected_gain",
}
REVIEWER_KEYS = {"instance_id", "run_id", "independence"}


_NO_OP_PATTERNS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    r"保持(?:当前|原有|现有|原样|不变)",
    r"维持(?:当前|原有|现有|原样|现状)",
    r"(?:无需|无须|不需|不用|不必)(?:进行|作|做|任何|进一步)?(?:修改|调整|改动|优化)",
    r"(?:不作|不做|不要|不得)(?:任何)?(?:修改|调整|改动)",
    r"保留现状",
    r"\b(?:no\s+(?:change|changes|revision|revisions|edit|edits|modification|modifications)(?:\s+(?:is|are)\s+needed)?|"
    r"keep\s+(?:it\s+)?unchanged|leave\s+(?:it\s+)?unchanged|maintain\s+as\s+is|keep\s+as\s+is|"
    r"do\s+not\s+(?:modify|change|revise|edit))\b",
))

_REVISION_VERBS = (
    "修改", "改写", "重写", "替换", "换成", "改成", "调整", "压缩", "补充", "新增", "增加",
    "删除", "删去", "前移", "后移", "重排", "拆分", "合并", "缩短", "扩写", "明确", "重构", "重建",
    "退回", "replace", "remove", "delete", "rewrite", "shorten", "add", "insert", "move", "clarify",
    "merge", "split", "change", "revise", "reorder", "condense", "rebuild", "return",
)

_PRESERVATION_PREFIXES = (
    "无需", "无须", "不需", "不用", "不必", "不要", "不得", "避免", "禁止",
    "do not", "don't", "avoid", "without",
)

_QUOTE_BINDING_TERMS = (
    "该句", "此句", "本句", "原句", "引文", "句中", "完整句", "对应句", "这句话",
    "sentence", "quoted line", "quote", "cited line", "this line",
)

_MATERIAL_DEFECT_PATTERNS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    r"(?<!不)(?<!未)(?:仍然?|尚)?存在.{0,12}(?:问题|缺陷|不足|矛盾|歧义|断裂|错误)",
    r"(?:需要|需|迫使)(?:读者)?回读",
    r"(?:无法|不能|难以).{0,12}(?:理解|成立|辨认|确认|跟上)",
    r"(?:指代|因果|语序|搭配|逻辑|衔接|对白).{0,8}(?:不清|不明|错误|矛盾|断裂|混乱)",
    r"(?:不清楚|不清晰|不自然|不一致|不连贯|不可信|赘余|拖沓|突兀)",
    r"\b(?:has|contains|creates|causes|leaves)\s+(?:an?\s+)?(?:problem|defect|flaw|error|ambiguity|contradiction)\b",
    r"\b(?:remains?|is)\s+(?:unclear|ambiguous|confusing|awkward|inconsistent|redundant)\b",
    r"\bneeds?\s+(?:a\s+)?(?:reread|revision|rewrite|clarification)\b",
))


def _compact_length(value: str) -> int:
    return len("".join(value.split()))


def _normalized(value: str) -> str:
    return "".join(value.split())


def _is_no_op_action(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    return any(pattern.search(value) for pattern in _NO_OP_PATTERNS)


def _has_revision_directive(value: Any) -> bool:
    """Require an actual operation, while ignoring explicitly negated operations."""
    if not isinstance(value, str):
        return False
    lowered = value.casefold()
    for verb in _REVISION_VERBS:
        start = 0
        verb_lower = verb.casefold()
        while True:
            position = lowered.find(verb_lower, start)
            if position < 0:
                break
            prefix = lowered[max(0, position - 12):position].strip()
            if not any(prefix.endswith(item) for item in _PRESERVATION_PREFIXES):
                return True
            start = position + len(verb_lower)
    return False


def _action_is_bound_to_quote(action: Any, exact_quote: Any) -> bool:
    if not isinstance(action, str) or not isinstance(exact_quote, str):
        return False
    lowered = action.casefold()
    if any(term in lowered for term in _QUOTE_BINDING_TERMS):
        return True
    # A quoted replacement target copied from the cited sentence is also an
    # explicit binding and avoids forcing one natural-language wording.
    quoted_parts = re.findall(r"[‘“\"']([^’”\"']{2,})[’”\"']", action)
    normalized_quote = _normalized(exact_quote).casefold()
    return any(_normalized(part).casefold() in normalized_quote for part in quoted_parts)


def _contains_material_defect(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    return any(pattern.search(value) for pattern in _MATERIAL_DEFECT_PATTERNS)


def _claim_position(claim: dict[str, Any]) -> tuple[int, int] | None:
    location = claim.get("location")
    if not isinstance(location, dict):
        return None
    paragraph = location.get("paragraph")
    sentence = location.get("sentence")
    if not isinstance(paragraph, int) or isinstance(paragraph, bool):
        return None
    if not isinstance(sentence, int) or isinstance(sentence, bool):
        return None
    return paragraph, sentence


def _report_contract(phase: str, role: str) -> dict[str, Any]:
    contracts = CONTENT_ROLES if phase == "content" else COPYEDIT_ROLES
    if role not in contracts:
        raise KeyError(role)
    contract = dict(contracts[role])
    if phase == "copyedit":
        contract["layers"] = ("prose",)
        contract["input_scope"] = ("draft", "copyedit.lock")
    return contract


def validate_role_report(
    report: Any,
    phase: str,
    role: str,
    draft_rel: str,
    draft_path: Path,
) -> dict[str, Any]:
    errors: list[str] = []
    diagnostics: list[dict[str, Any]] = []
    contract = _report_contract(phase, role)
    if isinstance(report, dict) and "extensions" in report:
        if not isinstance(report["extensions"], dict):
            return result(False, [f"{role}.extensions must be an object"])
        report = {key: value for key, value in report.items() if key != "extensions"}
    try:
        report = expand_reference_report(report, draft_path)
    except ProjectError as exc:
        return result(False, [str(exc)], diagnostics=[exc.diagnostic])
    keys = {
        "schema_version", "claim_contract_version", "phase", "role", "reviewer", "draft", "draft_fingerprint",
        "input_scope", "coverage", "coverage_anchors", "scores", "tests", "claims", "summary",
    }
    if isinstance(report, dict) and set(report) - keys:
        return result(False, [
            f"{role} report has unknown root property: {name}"
            for name in sorted(set(report) - keys)
        ])
    if not isinstance(report, dict) or not keys.issubset(report):
        return result(False, [f"{role} report must contain exactly {sorted(keys)}"])
    if report.get("schema_version") != SCHEMA_VERSION or report.get("phase") != phase or report.get("role") != role:
        errors.append(f"{role} report schema, phase, or role is invalid")
    if report.get("claim_contract_version") != CLAIM_CONTRACT_VERSION:
        errors.append(
            f"{role}.claim_contract_version must equal {CLAIM_CONTRACT_VERSION}; "
            "older claim shapes must be regenerated, not normalized by a coordinator"
        )
    if report.get("draft") != draft_rel or report.get("draft_fingerprint") != content_hash(draft_path):
        errors.append(f"{role} report targets a stale draft snapshot")
    if tuple(report.get("input_scope", [])) != tuple(contract["input_scope"]):
        errors.append(f"{role} input_scope must equal {contract['input_scope']}")
    reviewer = report.get("reviewer")
    if not isinstance(reviewer, dict) or set(reviewer) != REVIEWER_KEYS:
        errors.append(f"{role}.reviewer must contain exactly {sorted(REVIEWER_KEYS)}")
        reviewer = {}
    else:
        if any(not nonempty(reviewer.get(key)) for key in ("instance_id", "run_id")):
            errors.append(f"{role} reviewer ids must be non-empty")
        if reviewer.get("independence") not in {"host_verified", "self_declared"}:
            errors.append(f"{role} reviewer independence is invalid")

    text = draft_path.read_text(encoding="utf-8")
    paragraph_count = len(body_paragraphs(text))
    sentence_count = body_sentence_count(text)
    coverage = report.get("coverage")
    if not isinstance(coverage, dict) or set(coverage) != {"paragraphs", "sentence_count"}:
        errors.append(f"{role}.coverage shape is invalid")
    else:
        if coverage.get("paragraphs") != list(range(1, paragraph_count + 1)):
            errors.append(f"{role} report must attest coverage of every paragraph")
        if coverage.get("sentence_count") != sentence_count:
            errors.append(f"{role} report sentence coverage is stale")
    anchors = report.get("coverage_anchors")
    if not isinstance(anchors, list) or len(anchors) != paragraph_count:
        errors.append(f"{role}.coverage_anchors must contain one checked sentence per paragraph")
    else:
        anchor_keys = {"paragraph", "sentence", "exact_quote"}
        anchor_paragraphs: list[int] = []
        for index, anchor in enumerate(anchors, start=1):
            if not isinstance(anchor, dict) or set(anchor) != anchor_keys:
                errors.append(f"{role} coverage anchor {index} shape is invalid")
                continue
            paragraph = anchor.get("paragraph")
            sentence = anchor.get("sentence")
            quote = anchor.get("exact_quote")
            anchor_paragraphs.append(paragraph)
            source_sentence = draft_sentence(text, paragraph, sentence) if isinstance(paragraph, int) and isinstance(sentence, int) else None
            if source_sentence is None or not nonempty(quote) or _normalized(quote) != _normalized(source_sentence):
                errors.append(f"{role} coverage anchor {index} must quote one complete sentence exactly")
        if anchor_paragraphs != list(range(1, paragraph_count + 1)):
            errors.append(f"{role}.coverage_anchors must advance through every paragraph exactly once")

    dimensions = tuple(contract["dimensions"])
    tests_expected = tuple(contract["tests"])
    scores = report.get("scores")
    clean_scores: dict[str, int] = {}
    if not isinstance(scores, dict) or set(scores) != set(dimensions):
        errors.append(f"{role}.scores must contain exactly {sorted(dimensions)}")
    else:
        for dimension, score in scores.items():
            if not isinstance(score, int) or isinstance(score, bool) or not 0 <= score <= 5:
                errors.append(f"{role}.{dimension} score must be an integer from 0 to 5")
            else:
                clean_scores[dimension] = score
    tests = report.get("tests")
    clean_tests: dict[str, bool] = {}
    if not isinstance(tests, dict) or set(tests) != set(tests_expected):
        errors.append(f"{role}.tests must contain exactly {sorted(tests_expected)}")
    else:
        for test_id, value in tests.items():
            if not isinstance(value, bool):
                errors.append(f"{role}.{test_id} must be boolean")
            else:
                clean_tests[test_id] = value

    claims = report.get("claims")
    clean_claims: list[dict[str, Any]] = []
    if not isinstance(claims, list) or not claims:
        errors.append(f"{role}.claims must be a non-empty array")
        claims = []
    claim_ids: list[str] = []
    for index, claim in enumerate(claims, start=1):
        prefix = f"{role} claim {index}"
        pointer = f"/claims/{index - 1}"
        if not isinstance(claim, dict):
            message = f"{prefix} must be an object"
            errors.append(message)
            diagnostics.append({
                "code": "SCHEMA_TYPE_INVALID", "json_pointer": pointer,
                "expected": "object", "actual": claim,
                "hint": "Regenerate this claim from schema content-review or copyedit-review.",
            })
            continue
        unknown = sorted(set(claim) - CLAIM_KEYS)
        missing = sorted(CLAIM_KEYS - set(claim))
        for field in unknown:
            message = f"{prefix} has unknown property: {field}"
            errors.append(message)
            diagnostics.append({
                "code": "SCHEMA_SHAPE_INVALID", "json_pointer": f"{pointer}/{field}",
                "expected": "no additional property", "actual": claim[field],
                "hint": "Remove this field; claim-level extensions are forbidden.",
            })
        for field in missing:
            message = f"{prefix} is missing required property: {field}"
            errors.append(message)
            diagnostics.append({
                "code": "REQUIRED_VALUE_MISSING", "json_pointer": f"{pointer}/{field}",
                "expected": "required property", "actual": None,
                "hint": "Return the structured error to the same Agent and regenerate the claim without coordinator completion.",
            })
        if unknown or missing:
            continue
        claim_ids.append(claim.get("id"))
        for key in ("id", "rule_id", "exact_quote", "diagnosis", "counterexample", "minimal_action"):
            if not nonempty(claim.get(key)):
                errors.append(f"{prefix}.{key} must be non-empty")
        explanatory = [claim.get(key, "") for key in ("diagnosis", "counterexample", "minimal_action")]
        if any(_compact_length(value) < 8 for value in explanatory if isinstance(value, str)):
            errors.append(f"{prefix} diagnosis, counterexample, and minimal_action must each contain at least 8 non-whitespace characters")
        if len({_normalized(value) for value in explanatory if isinstance(value, str)}) != 3:
            errors.append(f"{prefix} diagnosis, counterexample, and minimal_action must contain different information")
        if claim.get("dimension") not in dimensions:
            errors.append(f"{prefix}.dimension is outside the {role} responsibility")
        if claim.get("test_id") is not None and claim.get("test_id") not in tests_expected:
            errors.append(f"{prefix}.test_id is outside the {role} responsibility")
        if claim.get("verdict") not in VERDICTS:
            message = f"{prefix}.verdict is invalid"
            errors.append(message)
            diagnostics.append({
                "code": "ENUM_INVALID", "json_pointer": f"{pointer}/verdict",
                "expected": list(VERDICTS), "actual": claim.get("verdict"),
                "hint": "Use the exact enum emitted by prepare-review; do not translate or map it.",
            })
        if claim.get("severity") not in SEVERITIES:
            errors.append(f"{prefix}.severity is invalid")
        if claim.get("confidence") not in CONFIDENCE or claim.get("regression_risk") not in REGRESSION_RISKS:
            errors.append(f"{prefix} confidence or regression risk is invalid")
        if claim.get("layer") not in contract["layers"]:
            errors.append(f"{prefix}.layer is outside the {role} responsibility")
        if not isinstance(claim.get("safe_to_attempt"), bool):
            errors.append(f"{prefix}.safe_to_attempt must be boolean")
        safe_eligible = (
            claim.get("verdict") == "opportunity"
            and claim.get("confidence") in {"medium", "high"}
            and claim.get("regression_risk") == "low"
        )
        if isinstance(claim.get("safe_to_attempt"), bool) and claim.get("safe_to_attempt") != safe_eligible:
            errors.append(
                f"{prefix}.safe_to_attempt must exactly reflect opportunity verdict, "
                "medium/high confidence, and low regression risk"
            )
        location = claim.get("location")
        if not isinstance(location, dict) or set(location) != {"paragraph", "sentence"}:
            errors.append(f"{prefix}.location shape is invalid")
        else:
            source_sentence = draft_sentence(text, location.get("paragraph", 0), location.get("sentence", 0))
            if source_sentence is None or _normalized(claim.get("exact_quote", "")) != _normalized(source_sentence):
                errors.append(f"{prefix} exact_quote must reproduce the complete cited sentence")
        if claim.get("verdict") == "fails" and claim.get("severity") not in {"major", "blocker"}:
            errors.append(f"{prefix} failing claim must be major or blocker")
        if claim.get("verdict") == "supports" and claim.get("severity") not in {"none", "minor"}:
            errors.append(f"{prefix} supporting claim cannot be major or blocker")
        if claim.get("verdict") == "opportunity" and claim.get("severity") != "minor":
            errors.append(f"{prefix} opportunity must be minor")
        verdict = claim.get("verdict")
        gap = claim.get("gap_to_five")
        expected_gain = claim.get("expected_gain")
        if not isinstance(expected_gain, int) or isinstance(expected_gain, bool):
            errors.append(f"{prefix}.expected_gain must be an integer")
        if verdict == "opportunity":
            if not nonempty(gap) or _compact_length(gap) < 8:
                errors.append(f"{prefix}.gap_to_five must identify a specific current-draft gap")
            if expected_gain != 1:
                errors.append(f"{prefix}.expected_gain must equal 1 for a 4-to-5 opportunity")
            if isinstance(gap, str) and _normalized(gap) in {
                _normalized(claim.get("diagnosis", "")), _normalized(claim.get("minimal_action", ""))
            }:
                errors.append(f"{prefix}.gap_to_five must add information beyond diagnosis and minimal_action")
            if _is_no_op_action(claim.get("minimal_action")):
                errors.append(f"{prefix}.minimal_action is a no-op and cannot be an improvement opportunity")
            if not _has_revision_directive(claim.get("minimal_action")):
                errors.append(f"{prefix}.minimal_action must specify an executable minimal revision")
            if not _action_is_bound_to_quote(claim.get("minimal_action"), claim.get("exact_quote")):
                errors.append(f"{prefix}.minimal_action must bind its revision to exact_quote")
        elif verdict in {"supports", "fails"}:
            if gap is not None:
                errors.append(f"{prefix}.gap_to_five must be null unless verdict is opportunity")
            if expected_gain != 0:
                errors.append(f"{prefix}.expected_gain must equal 0 unless verdict is opportunity")
            if claim.get("safe_to_attempt") is not False:
                errors.append(f"{prefix}.safe_to_attempt must be false unless verdict is opportunity")
        if verdict == "supports":
            if _contains_material_defect(claim.get("diagnosis")):
                errors.append(f"{prefix}.diagnosis describes a substantive defect but verdict is supports")
            if _has_revision_directive(claim.get("minimal_action")):
                errors.append(f"{prefix}.minimal_action requests a substantive revision but verdict is supports")
        if verdict == "fails" and not _has_revision_directive(claim.get("minimal_action")):
            errors.append(f"{prefix}.minimal_action must specify an executable repair when verdict is fails")
        clean_claims.append(claim)
    if any(not nonempty(item) for item in claim_ids) or len(claim_ids) != len(set(claim_ids)):
        errors.append(f"{role} claim ids must be unique non-empty strings")

    for dimension, score in clean_scores.items():
        related = [claim for claim in clean_claims if claim["dimension"] == dimension]
        supports = [claim for claim in related if claim["verdict"] == "supports"]
        failures = [claim for claim in related if claim["verdict"] == "fails"]
        opportunities = [claim for claim in related if claim["verdict"] == "opportunity"]
        if not related:
            errors.append(f"{role}.{dimension} needs at least one evidence claim")
        if score >= 4 and not supports:
            errors.append(f"{role}.{dimension} score {score} needs supporting evidence")
        if score == 5 and len({position for claim in supports if (position := _claim_position(claim))}) < 2:
            errors.append(f"{role}.{dimension} score 5 needs two supporting sentences from distinct locations")
        if score < 4 and not failures:
            errors.append(f"{role}.{dimension} score below 4 needs a failing claim")
        if failures and score > 3:
            errors.append(f"{role}.{dimension} cannot exceed 3 while a major/blocker claim fails")
        if score == 4 and len(opportunities) != 1:
            errors.append(f"{role}.{dimension} score 4 needs exactly one improvement opportunity")
        if score != 4 and opportunities:
            errors.append(f"{role}.{dimension} may have an opportunity only when scored 4")
        other_locations = {
            position for claim in clean_claims
            if claim["dimension"] != dimension and (position := _claim_position(claim))
        }
        own_locations = {
            position for claim in related if (position := _claim_position(claim))
        }
        if own_locations and not (own_locations - other_locations):
            errors.append(f"{role}.{dimension} needs at least one evidence sentence not reused by another dimension")
    for test_id, value in clean_tests.items():
        related = [claim for claim in clean_claims if claim["test_id"] == test_id]
        wanted = "supports" if value else "fails"
        if not any(claim["verdict"] == wanted for claim in related):
            errors.append(f"{role}.{test_id} needs a matching {wanted} evidence claim")
    if not nonempty(report.get("summary")) or _compact_length(report.get("summary", "")) < 12:
        errors.append(f"{role}.summary must contain at least 12 non-whitespace characters")
    if phase == "content" and paragraph_count:
        dimension_locations = {
            dimension: [
                position[0] for claim in clean_claims
                if claim["dimension"] == dimension and claim["verdict"] == "supports"
                and (position := _claim_position(claim))
            ]
            for dimension in dimensions
        }
        opening_limit = max(1, (paragraph_count + 4) // 5)
        for dimension in ("topic_differentiation", "opening_conversion"):
            if dimension in dimension_locations and dimension_locations[dimension] and min(dimension_locations[dimension]) > opening_limit:
                errors.append(f"{role}.{dimension} needs supporting evidence in the opening 20%")
        if "ending_aftertaste" in dimension_locations and dimension_locations["ending_aftertaste"]:
            if paragraph_count not in dimension_locations["ending_aftertaste"]:
                errors.append(f"{role}.ending_aftertaste needs supporting evidence in the final paragraph")
        for dimension in ("promise_payoff", "protagonist_agency", "emotional_impact"):
            if dimension in dimension_locations and dimension_locations[dimension]:
                if max(dimension_locations[dimension]) <= paragraph_count // 2:
                    errors.append(f"{role}.{dimension} needs at least one supporting sentence in the latter half")
        if "information_progression" in dimension_locations and dimension_locations["information_progression"]:
            positions = dimension_locations["information_progression"]
            if min(positions) > paragraph_count // 2 or max(positions) <= paragraph_count // 2:
                errors.append(f"{role}.information_progression evidence must span both halves of the draft")
    output = result(
        not errors,
        errors,
        scores=clean_scores,
        tests=clean_tests,
        claims=clean_claims,
        reviewer=reviewer,
    )
    if diagnostics and errors:
        output["diagnostics"] = diagnostics
    return output


def _independence(reviewers: list[dict[str, Any]], execution_mode: str) -> tuple[bool, list[str]]:
    warnings: list[str] = []
    instance_ids = [item.get("instance_id") for item in reviewers]
    run_ids = [item.get("run_id") for item in reviewers]
    distinct = len(instance_ids) == len(set(instance_ids)) and len(run_ids) == len(set(run_ids))
    verified = (
        execution_mode == "multi_agent"
        and distinct
        and all(item.get("independence") == "host_verified" for item in reviewers)
    )
    if execution_mode == "multi_agent" and not distinct:
        warnings.append("review roles do not have distinct instance_id and run_id values")
    if not verified:
        warnings.append("review independence is not host-verified; human approval is required before release")
    return verified, warnings


def _validate_comparison(
    directory: Path,
    phase: str,
    roles: tuple[str, ...],
    baseline_path: Path,
    candidate_path: Path,
    target_dimension: str | None,
    report_reviewers: list[dict[str, Any]],
    execution_mode: str,
    forbidden_provenance: set[tuple[str, str]] | None,
) -> dict[str, Any]:
    path = directory / "comparison.json"
    if not path.is_file():
        return result(False, ["optimization/copyedit candidate review needs comparison.json"])
    value = read_json(path)
    keys = {
        "schema_version", "phase", "baseline", "candidate", "target_dimension", "votes", "overall_preference"
    }
    if not isinstance(value, dict) or set(value) != keys:
        return result(False, [f"comparison must contain exactly {sorted(keys)}"])
    errors: list[str] = []
    if value.get("schema_version") != SCHEMA_VERSION or value.get("phase") != phase:
        errors.append("comparison schema or phase is invalid")
    for key, expected in (("baseline", baseline_path), ("candidate", candidate_path)):
        item = value.get(key)
        if not isinstance(item, dict) or set(item) != {"draft", "fingerprint"}:
            errors.append(f"comparison.{key} shape is invalid")
        elif item.get("draft") != expected.name or item.get("fingerprint") != content_hash(expected):
            errors.append(f"comparison.{key} snapshot is stale")
    if value.get("target_dimension") != target_dimension:
        errors.append("comparison target_dimension is stale")
    votes = value.get("votes")
    if not isinstance(votes, list) or len(votes) != len(roles):
        errors.append("comparison must contain one vote per role")
        votes = []
    clean_votes: list[dict[str, Any]] = []
    seen_roles: list[str] = []
    seen_instances: list[str] = []
    seen_runs: list[str] = []
    baseline_text = baseline_path.read_text(encoding="utf-8")
    candidate_text = candidate_path.read_text(encoding="utf-8")
    vote_keys = {
        "role", "instance_id", "run_id", "independence", "preference",
        "baseline_quote", "candidate_quote", "regressions", "reason",
    }
    disallowed = set(forbidden_provenance or set()) | {
        (item.get("instance_id"), item.get("run_id")) for item in report_reviewers
    }
    disallowed_instances = {item[0] for item in disallowed}
    disallowed_runs = {item[1] for item in disallowed}
    allowed_regressions = set(CONTENT_DIMENSIONS if phase == "content" else COPYEDIT_DIMENSIONS)
    for index, vote in enumerate(votes, start=1):
        if not isinstance(vote, dict) or set(vote) != vote_keys:
            errors.append(f"comparison vote {index} shape is invalid")
            continue
        seen_roles.append(vote.get("role"))
        seen_instances.append(vote.get("instance_id"))
        seen_runs.append(vote.get("run_id"))
        if vote.get("role") not in roles or not nonempty(vote.get("instance_id")) or not nonempty(vote.get("run_id")):
            errors.append(f"comparison vote {index} role or provenance is invalid")
        if vote.get("independence") not in {"host_verified", "self_declared"}:
            errors.append(f"comparison vote {index} independence is invalid")
        if execution_mode == "multi_agent" and vote.get("independence") != "host_verified":
            errors.append(f"comparison vote {index} must be host_verified in multi_agent mode")
        if vote.get("run_id") in disallowed_runs:
            errors.append(f"comparison vote {index} must use a new run_id")
        if execution_mode == "multi_agent" and vote.get("instance_id") in disallowed_instances:
            errors.append(f"comparison vote {index} must use a new instance_id")
        if vote.get("preference") not in {"baseline", "candidate", "tie"}:
            errors.append(f"comparison vote {index} preference is invalid")
        if not nonempty(vote.get("baseline_quote")) or vote["baseline_quote"] not in baseline_text:
            errors.append(f"comparison vote {index} baseline quote is invalid")
        if not nonempty(vote.get("candidate_quote")) or vote["candidate_quote"] not in candidate_text:
            errors.append(f"comparison vote {index} candidate quote is invalid")
        if not nonempty(vote.get("reason")):
            errors.append(f"comparison vote {index} reason is required")
        regressions = vote.get("regressions")
        if (
            not isinstance(regressions, list)
            or len(regressions) != len(set(regressions))
            or any(item not in allowed_regressions for item in regressions)
        ):
            errors.append(f"comparison vote {index} regressions must be unique")
        clean_votes.append(vote)
    if set(seen_roles) != set(roles) or len(seen_runs) != len(set(seen_runs)):
        errors.append("comparison roles must be complete and run ids distinct")
    if execution_mode == "multi_agent" and len(seen_instances) != len(set(seen_instances)):
        errors.append("multi_agent comparison instance ids must be distinct")
    candidate_votes = sum(vote.get("preference") == "candidate" for vote in clean_votes)
    baseline_votes = sum(vote.get("preference") == "baseline" for vote in clean_votes)
    derived = "candidate" if candidate_votes > baseline_votes else "baseline" if baseline_votes > candidate_votes else "tie"
    if value.get("overall_preference") != derived:
        errors.append("comparison overall_preference must be derived from role votes")
    regressions = sorted({item for vote in clean_votes for item in vote.get("regressions", [])})
    return result(not errors, errors, comparison=value, preference=derived, regressions=regressions)


def analyze_content_bundle(
    directory: Path,
    draft_rel: str,
    draft_path: Path,
    execution_mode: str,
    policy: dict[str, int],
    baseline_path: Path | None = None,
    target_dimension: str | None = None,
    forbidden_comparison_provenance: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    scores: dict[str, int] = {}
    tests: dict[str, bool] = {}
    claims: list[dict[str, Any]] = []
    reviewers: list[dict[str, Any]] = []
    claim_ids: list[str] = []
    for role in CONTENT_ROLES:
        path = directory / f"{role}.json"
        if not path.is_file():
            errors.append(f"content review is missing {role}.json")
            continue
        check = validate_role_report(read_json(path), "content", role, draft_rel, draft_path)
        if not check["ok"]:
            errors.extend(check["errors"])
            continue
        scores.update(check["scores"])
        tests.update(check["tests"])
        claims.extend(check["claims"])
        reviewers.append(check["reviewer"])
        claim_ids.extend(claim["id"] for claim in check["claims"])
    if set(scores) != set(CONTENT_DIMENSIONS):
        errors.append("content role reports must cover all nine dimensions exactly once")
    if len(claim_ids) != len(set(claim_ids)):
        errors.append("claim ids must be unique across the content bundle")
    independence_verified, warnings = _independence(reviewers, execution_mode)
    if execution_mode == "multi_agent" and not independence_verified:
        errors.append("multi_agent content review needs distinct host-verified reviewer instances and runs")
    if forbidden_comparison_provenance:
        old_instances = {item[0] for item in forbidden_comparison_provenance}
        old_runs = {item[1] for item in forbidden_comparison_provenance}
        if any(item.get("run_id") in old_runs for item in reviewers):
            errors.append("content re-review must use run_ids not seen in author or prior review provenance")
        if execution_mode == "multi_agent" and any(item.get("instance_id") in old_instances for item in reviewers):
            errors.append("multi_agent content re-review must use entirely new reviewer instances")
    literary = result(False, ["content role reports must pass before literary gates"])
    if not errors:
        literary = validate_literary_bundle(
            directory,
            draft_rel,
            draft_path,
            scores,
            claims,
            reviewers,
            execution_mode,
            forbidden_comparison_provenance,
        )
        if not literary["ok"]:
            errors.extend(literary["errors"])
    comparison = None
    if baseline_path is not None:
        comparison = _validate_comparison(
            directory, "content", tuple(CONTENT_ROLES), baseline_path, draft_path, target_dimension,
            reviewers + literary.get("reviewers", []), execution_mode, forbidden_comparison_provenance,
        )
        if not comparison["ok"]:
            errors.extend(comparison["errors"])
    if errors:
        return result(False, errors, warnings, semantic_source="agent_judgment")
    total = sum(scores.values())
    blockers = [claim for claim in claims if claim["verdict"] == "fails" and claim["severity"] in {"major", "blocker"}]
    blockers.extend(literary.get("blockers", []))
    qualified = (
        total >= policy["qualification_floor"]
        and all(score >= 4 for score in scores.values())
        and all(tests.values())
        and not blockers
        and literary.get("gate_passed") is True
    )
    safe = [
        claim for claim in claims
        if claim["verdict"] == "opportunity" and claim["safe_to_attempt"]
    ]
    safe.sort(key=lambda claim: (claim["layer"], claim["dimension"], claim["id"]))
    failed_layers = [claim["layer"] for claim in blockers]
    layer_order = ["premise", "structure", "promise", "character", "prose"]
    route = min(failed_layers, key=layer_order.index) if failed_layers else None
    return result(
        True,
        [],
        warnings,
        semantic_source="agent_judgment",
        scores=scores,
        tests=tests,
        claims=claims,
        total_score=total,
        qualified=qualified,
        target_reached=total >= policy["quality_target"],
        stretch_reached=total >= policy["stretch_target"],
        blockers=blockers,
        literary_gates={
            "passed": literary.get("gate_passed", False),
            "cold_readers": literary.get("cold_readers", 0),
            "sop_version": literary.get("sop_version"),
        },
        safe_opportunities=safe,
        route=route,
        independence_verified=independence_verified,
        comparison=comparison,
        critical_regressions=(
            [item for item in comparison["regressions"] if item in CONTENT_CRITICAL]
            if comparison else []
        ),
    )


def _validate_adjudication(
    path: Path,
    draft_rel: str,
    draft_path: Path,
    claims: list[dict[str, Any]],
    reviewer_runs: set[str],
) -> dict[str, Any]:
    value = read_json(path)
    keys = {
        "schema_version", "phase", "role", "reviewer", "draft", "draft_fingerprint",
        "decisions", "content_lock", "new_regressions", "summary",
    }
    if not isinstance(value, dict) or set(value) != keys:
        return result(False, [f"adjudication must contain exactly {sorted(keys)}"])
    errors: list[str] = []
    if value.get("schema_version") != SCHEMA_VERSION or value.get("phase") != "copyedit" or value.get("role") != "adjudicator":
        errors.append("adjudication schema, phase, or role is invalid")
    if value.get("draft") != draft_rel or value.get("draft_fingerprint") != content_hash(draft_path):
        errors.append("adjudication targets a stale draft")
    reviewer = value.get("reviewer")
    if not isinstance(reviewer, dict) or set(reviewer) != REVIEWER_KEYS:
        errors.append("adjudication reviewer shape is invalid")
        reviewer = {}
    elif reviewer.get("run_id") in reviewer_runs:
        errors.append("adjudicator must use a distinct run_id")
    decisions = value.get("decisions")
    if not isinstance(decisions, list):
        errors.append("adjudication.decisions must be an array")
        decisions = []
    decision_keys = {"claim_id", "disposition", "reason"}
    mapped: dict[str, str] = {}
    for index, decision in enumerate(decisions, start=1):
        if not isinstance(decision, dict) or set(decision) != decision_keys:
            errors.append(f"adjudication decision {index} shape is invalid")
            continue
        if decision.get("disposition") not in {
            "confirmed_must_fix", "optional_style", "meaning_sensitive", "rejected"
        } or not nonempty(decision.get("reason")):
            errors.append(f"adjudication decision {index} disposition or reason is invalid")
        mapped[decision.get("claim_id")] = decision.get("disposition")
    claim_ids = {claim["id"] for claim in claims}
    if set(mapped) != claim_ids or len(mapped) != len(decisions):
        errors.append("adjudication must decide every reported claim exactly once")
    lock_keys = {
        "identity", "timeline", "continuity", "loop_conclusions", "decisive_evidence",
        "character_choice", "ending_meaning", "paragraph_order",
    }
    content_lock = value.get("content_lock")
    if not isinstance(content_lock, dict) or set(content_lock) != lock_keys or any(item is not True for item in (content_lock or {}).values()):
        errors.append("adjudication content_lock must explicitly pass every invariant")
    regressions = value.get("new_regressions")
    if not isinstance(regressions, list) or len(regressions) != len(set(regressions)) or any(item not in COPYEDIT_DIMENSIONS for item in regressions):
        errors.append("adjudication new_regressions are invalid")
        regressions = []
    if not nonempty(value.get("summary")):
        errors.append("adjudication summary must be non-empty")
    return result(not errors, errors, decisions=mapped, reviewer=reviewer, content_lock=content_lock, new_regressions=regressions)


def analyze_copyedit_bundle(
    directory: Path,
    draft_rel: str,
    draft_path: Path,
    execution_mode: str,
    policy: dict[str, int],
    baseline_path: Path | None = None,
    target_dimension: str | None = None,
    forbidden_comparison_provenance: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    scores: dict[str, int] = {}
    tests: dict[str, bool] = {}
    claims: list[dict[str, Any]] = []
    reviewers: list[dict[str, Any]] = []
    claim_ids: list[str] = []
    for role in COPYEDIT_ROLES:
        path = directory / f"{role}.json"
        if not path.is_file():
            errors.append(f"copyedit review is missing {role}.json")
            continue
        check = validate_role_report(read_json(path), "copyedit", role, draft_rel, draft_path)
        if not check["ok"]:
            errors.extend(check["errors"])
            continue
        scores.update(check["scores"])
        tests.update(check["tests"])
        claims.extend(check["claims"])
        reviewers.append(check["reviewer"])
        claim_ids.extend(claim["id"] for claim in check["claims"])
    if set(scores) != set(COPYEDIT_DIMENSIONS):
        errors.append("copyedit reports must cover all nine dimensions exactly once")
    if len(claim_ids) != len(set(claim_ids)):
        errors.append("claim ids must be unique across the copyedit bundle")
    reviewer_runs = {item.get("run_id") for item in reviewers}
    adjudication = None
    adjudication_path = directory / "adjudication.json"
    if not adjudication_path.is_file():
        errors.append("copyedit bundle is missing adjudication.json")
    elif not errors:
        adjudication = _validate_adjudication(adjudication_path, draft_rel, draft_path, claims, reviewer_runs)
        if not adjudication["ok"]:
            errors.extend(adjudication["errors"])
    all_reviewers = reviewers + ([adjudication["reviewer"]] if adjudication and adjudication["ok"] else [])
    independence_verified, warnings = _independence(all_reviewers, execution_mode)
    if execution_mode == "multi_agent" and not independence_verified:
        errors.append("multi_agent copyedit needs distinct host-verified reviewer and adjudicator instances and runs")
    if forbidden_comparison_provenance:
        old_instances = {item[0] for item in forbidden_comparison_provenance}
        old_runs = {item[1] for item in forbidden_comparison_provenance}
        if any(item.get("run_id") in old_runs for item in all_reviewers):
            errors.append("copyedit re-review must use run_ids not seen in author or prior review provenance")
        if execution_mode == "multi_agent" and any(item.get("instance_id") in old_instances for item in all_reviewers):
            errors.append("multi_agent copyedit re-review must use entirely new reviewer and adjudicator instances")
    comparison = None
    if baseline_path is not None:
        comparison = _validate_comparison(
            directory, "copyedit", tuple(COPYEDIT_ROLES), baseline_path, draft_path, target_dimension,
            all_reviewers, execution_mode, forbidden_comparison_provenance,
        )
        if not comparison["ok"]:
            errors.extend(comparison["errors"])
    if errors:
        return result(False, errors, warnings, semantic_source="agent_judgment")
    decisions = adjudication["decisions"]
    confirmed = [claim for claim in claims if decisions[claim["id"]] == "confirmed_must_fix"]
    optional = [claim for claim in claims if decisions[claim["id"]] == "optional_style"]
    meaning_sensitive = [claim for claim in claims if decisions[claim["id"]] == "meaning_sensitive"]
    total = sum(scores.values())
    qualified = (
        total >= policy["qualification_floor"]
        and all(score >= 4 for score in scores.values())
        and all(tests.values())
        and not confirmed
        and len(optional) <= 2
        and not adjudication["new_regressions"]
    )
    safe = [
        claim for claim in claims
        if claim["verdict"] == "opportunity"
        and claim["safe_to_attempt"]
        and decisions[claim["id"]] != "rejected"
    ]
    safe.sort(key=lambda claim: (claim["dimension"], claim["id"]))
    return result(
        True,
        [],
        warnings,
        semantic_source="agent_judgment",
        scores=scores,
        tests=tests,
        claims=claims,
        total_score=total,
        qualified=qualified,
        target_reached=total >= policy["quality_target"],
        stretch_reached=total >= policy["stretch_target"],
        confirmed_must_fix=confirmed,
        optional_style=optional,
        meaning_sensitive=meaning_sensitive,
        safe_opportunities=safe,
        independence_verified=independence_verified,
        content_lock=adjudication["content_lock"],
        new_regressions=adjudication["new_regressions"],
        comparison=comparison,
    )
