from __future__ import annotations

from pathlib import Path
from typing import Any

from .model import (
    COLD_READER_CONTRACT_VERSION,
    COLD_READER_INPUT_CONTRACT_VERSION,
    LITERARY_GATE_CONTRACT_VERSION,
    SCHEMA_VERSION,
    result,
)
from .schemas import nonempty
from .storage import content_hash, draft_sentence, read_json, value_hash
from .agent_dx import cold_reader_input_contract, cold_reader_input_name


SOP_FIELDS = (
    "trigger",
    "inputs",
    "steps",
    "evidence_required",
    "pass_condition",
    "failure_action",
    "allowed_exceptions",
)

# These are executable contracts, not project-specific prompt prose.  Every
# imported literary gate report names this version and supplies only results.
LITERARY_SOPS: dict[str, dict[str, Any]] = {
    "timeline": {
        "trigger": "每次完整内容稿进入审稿，及任何结构修订后",
        "inputs": ["当前完整正文"],
        "steps": [
            "按正文位置重建事件顺序",
            "为每个关键选择列出当时已发生且可知的事件",
            "把选择依据回指到事件ID并检查先后",
        ],
        "evidence_required": ["事件与选择的完整句位置", "选择依据事件ID"],
        "pass_condition": "没有选择依赖其后才发生的信息，且没有未决因果",
        "failure_action": "标记structure阻断；逆因果时causal_logic最高3分",
        "allowed_exceptions": ["明确写成预知且其规则已在选择前由正文建立"],
    },
    "architecture_drift": {
        "trigger": "完整正文首次审稿、结构修订或准备内容锁时",
        "inputs": ["当前完整正文", "已批准StorySpec", "已批准Architecture"],
        "steps": [
            "逐项核对数字、时间、身份、关键事件、选择顺序、决定性证据、结尾含义和物件状态",
            "从批准产物读取源值并引用正文完整句",
            "比较关系与含义，不以关键词重合代替判断",
        ],
        "evidence_required": ["源JSON指针和值", "正文完整句", "语义比较理由"],
        "pass_condition": "无未批准关键漂移；轻微变化不改变因果、承诺或结尾含义",
        "failure_action": "标记structure阻断并退回架构或正文修订",
        "allowed_exceptions": ["批准产物明确记录的例外", "不影响因果的轻微措辞或场景压缩"],
    },
    "strongest_alternative": {
        "trigger": "核心机制、反转或任一故事Loop声称闭合时",
        "inputs": ["当前完整正文", "Architecture的promise与loops"],
        "steps": [
            "为promise和每条Loop写出最强竞争解释",
            "定位正文中排除或显著削弱它的证据",
            "区分核心结论与允许开放的剩余不确定性",
        ],
        "evidence_required": ["竞争解释", "正文完整句", "排除、削弱或同等合理的判断"],
        "pass_condition": "每个核心目标的替代解释已被排除或显著削弱",
        "failure_action": "标记structure阻断；相同合理时causal_logic或promise_payoff最高3分",
        "allowed_exceptions": ["Architecture明确允许且不动摇核心结论的开放部分"],
    },
    "evidence_binding": {
        "trigger": "内容角色报告准备导入时",
        "inputs": ["当前完整正文", "四份内容角色原始报告"],
        "steps": [
            "逐claim核对完整引文与位置",
            "判断引文是否支持诊断",
            "对失败和机会检查动作是否针对该引文",
        ],
        "evidence_required": ["claim_id", "完整引文", "语义支持与动作绑定判断"],
        "pass_condition": "全部claim存在、语义支持诊断，且适用动作绑定引文",
        "failure_action": "使对应claim及评分无效，退回原审稿Agent重答",
        "allowed_exceptions": ["supports结论没有修改动作，action_targets_quote使用null"],
    },
    "safe_opportunity": {
        "trigger": "任一4分维度或safe_to_attempt=true机会出现时",
        "inputs": ["当前完整正文", "机会claim"],
        "steps": [
            "复核当前证据与距5分差距",
            "确认最小动作会实际改变引文",
            "记录预期增益和回归风险",
        ],
        "evidence_required": ["claim_id", "实际动作", "预期增益", "回归风险"],
        "pass_condition": "动作可执行、非空操作、预期增益为1且风险与claim一致",
        "failure_action": "使机会无效且不得据此停止或推进优化",
        "allowed_exceptions": ["没有安全机会时提交空数组"],
    },
    "cold_reader": {
        "trigger": "任何内容稿准备建立内容锁时",
        "inputs": ["仅当前完整正文"],
        "steps": [
            "启动2至3个全新隔离实例",
            "各自重建阅读承诺、关键选择、因果链与最强替代解释",
            "各自列前三个首次阅读困惑并扫描数字、空间、物件和对白",
        ],
        "evidence_required": ["2至3份原始报告", "正文指纹", "独立provenance", "完整句位置"],
        "pass_condition": "全部冷读者建议通过，且无明确因果断裂或需要回读的问题",
        "failure_action": "标记structure阻断并禁止建立内容锁",
        "allowed_exceptions": ["方言、省略、节奏重复和开放结尾仅在不造成首次阅读失败时允许"],
    },
}


DRIFT_CATEGORIES = (
    "number",
    "time",
    "identity",
    "key_event",
    "choice_order",
    "decisive_evidence",
    "ending_meaning",
    "object_state",
)
DRIFT_STATUSES = ("aligned", "minor_noncausal", "critical_drift")
ALTERNATIVE_DISPOSITIONS = ("excluded", "weakened", "equally_plausible")
CONFUSION_KINDS = (
    "number",
    "space",
    "object",
    "dialogue",
    "causal_break",
    "requires_reread",
    "ellipsis",
    "dialect",
    "intentional_repetition",
    "open_ending",
    "other",
)


def validate_sop_contracts() -> dict[str, Any]:
    errors: list[str] = []
    if set(LITERARY_SOPS) != {
        "timeline", "architecture_drift", "strongest_alternative",
        "evidence_binding", "safe_opportunity", "cold_reader",
    }:
        errors.append("literary SOP inventory is incomplete")
    for name, contract in LITERARY_SOPS.items():
        if tuple(contract) != SOP_FIELDS:
            errors.append(f"{name} SOP must contain exactly {list(SOP_FIELDS)} in order")
        if any(not value for value in contract.values()):
            errors.append(f"{name} SOP fields must be non-empty")
    return result(not errors, errors, sop_version=LITERARY_GATE_CONTRACT_VERSION)


def _reviewer(value: Any, prefix: str, errors: list[str]) -> dict[str, str]:
    keys = {"instance_id", "run_id", "independence"}
    if not isinstance(value, dict) or set(value) != keys:
        errors.append(f"{prefix}.reviewer must contain exactly {sorted(keys)}")
        return {}
    if any(not nonempty(value.get(key)) for key in ("instance_id", "run_id")):
        errors.append(f"{prefix} reviewer ids must be non-empty")
    if value.get("independence") not in {"host_verified", "self_declared"}:
        errors.append(f"{prefix} reviewer independence is invalid")
    return value


def _location(value: Any, text: str, prefix: str, errors: list[str]) -> bool:
    keys = {"paragraph", "sentence", "exact_quote"}
    if not isinstance(value, dict) or set(value) != keys:
        errors.append(f"{prefix} must contain exactly {sorted(keys)}")
        return False
    paragraph = value.get("paragraph")
    sentence = value.get("sentence")
    quote = value.get("exact_quote")
    if (
        not isinstance(paragraph, int) or isinstance(paragraph, bool)
        or not isinstance(sentence, int) or isinstance(sentence, bool)
        or not nonempty(quote)
    ):
        errors.append(f"{prefix} has invalid paragraph, sentence, or quote")
        return False
    actual = draft_sentence(text, paragraph, sentence)
    if actual is None or "".join(actual.split()) != "".join(quote.split()):
        errors.append(f"{prefix}.exact_quote must reproduce the complete cited sentence")
        return False
    return True


def _json_pointer(document: Any, pointer: Any) -> tuple[bool, Any]:
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        return False, None
    current = document
    for raw in pointer.split("/")[1:]:
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            try:
                index = int(token)
            except ValueError:
                return False, None
            if index < 0 or index >= len(current):
                return False, None
            current = current[index]
        elif isinstance(current, dict) and token in current:
            current = current[token]
        else:
            return False, None
    return True, current


def literary_bundle_names(directory: Path) -> tuple[str, ...]:
    cold = sorted(path.name for path in directory.glob("cold-reader-[0-9].json"))
    inputs = tuple(
        cold_reader_input_name(f"cold_reader_{name.removeprefix('cold-reader-').removesuffix('.json')}")
        for name in cold
    )
    return ("literary-gates.json", *cold, *inputs)


def _validate_timeline(value: Any, text: str, scores: dict[str, int], errors: list[str]) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    if not isinstance(value, dict) or set(value) != {"events", "choices", "summary"}:
        errors.append("literary-gates.timeline shape is invalid")
        return blockers
    events = value.get("events")
    if not isinstance(events, list) or not events:
        errors.append("timeline.events must be a non-empty array")
        events = []
    event_map: dict[str, dict[str, Any]] = {}
    sequences: list[int] = []
    for index, event in enumerate(events, start=1):
        prefix = f"timeline event {index}"
        if not isinstance(event, dict) or set(event) != {"id", "sequence", "location", "description"}:
            errors.append(f"{prefix} shape is invalid")
            continue
        if not nonempty(event.get("id")) or not nonempty(event.get("description")):
            errors.append(f"{prefix} id and description must be non-empty")
        sequence = event.get("sequence")
        if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1:
            errors.append(f"{prefix}.sequence must be a positive integer")
        else:
            sequences.append(sequence)
        _location(event.get("location"), text, f"{prefix}.location", errors)
        if nonempty(event.get("id")):
            if event["id"] in event_map:
                errors.append("timeline event ids must be unique")
            event_map[event["id"]] = event
    if sequences and sorted(sequences) != list(range(1, len(sequences) + 1)):
        errors.append("timeline event sequence must be contiguous from 1")

    choices = value.get("choices")
    if not isinstance(choices, list) or not choices:
        errors.append("timeline.choices must be a non-empty array")
        choices = []
    choice_ids: set[str] = set()
    for index, choice in enumerate(choices, start=1):
        prefix = f"timeline choice {index}"
        keys = {
            "id", "event_id", "location", "known_event_ids", "basis_event_ids",
            "causal_status", "diagnosis",
        }
        if not isinstance(choice, dict) or set(choice) != keys:
            errors.append(f"{prefix} shape is invalid")
            continue
        identifier = choice.get("id")
        if not nonempty(identifier) or identifier in choice_ids:
            errors.append("timeline choice ids must be unique non-empty strings")
        else:
            choice_ids.add(identifier)
        event_id = choice.get("event_id")
        if event_id not in event_map:
            errors.append(f"{prefix}.event_id does not exist")
            choice_sequence = -1
        else:
            choice_sequence = event_map[event_id].get("sequence", -1)
        _location(choice.get("location"), text, f"{prefix}.location", errors)
        known = choice.get("known_event_ids")
        basis = choice.get("basis_event_ids")
        if not isinstance(known, list) or not known or len(set(known)) != len(known) or any(item not in event_map for item in known):
            errors.append(f"{prefix}.known_event_ids must reference distinct reconstructed events")
            known = []
        if not isinstance(basis, list) or not basis or len(set(basis)) != len(basis) or any(item not in event_map for item in basis):
            errors.append(f"{prefix}.basis_event_ids must reference distinct reconstructed events")
            basis = []
        if any(event_map[item].get("sequence", -1) > choice_sequence for item in known if item in event_map):
            errors.append(f"{prefix} claims later information was already known at the choice")
        late_basis = [
            item for item in basis
            if item in event_map and event_map[item].get("sequence", -1) > choice_sequence
        ]
        status = choice.get("causal_status")
        if status not in {"supported", "reverse_causality", "uncertain"}:
            errors.append(f"{prefix}.causal_status is invalid")
        if late_basis and status != "reverse_causality":
            errors.append(f"{prefix} uses later evidence and must be marked reverse_causality")
        if not late_basis and status == "reverse_causality":
            errors.append(f"{prefix} marks reverse_causality without a later basis event")
        if not nonempty(choice.get("diagnosis")):
            errors.append(f"{prefix}.diagnosis must be non-empty")
        if status in {"reverse_causality", "uncertain"}:
            blockers.append({
                "id": f"LIT-TIMELINE-{identifier or index}",
                "rule_id": "P2-TIMELINE",
                "layer": "structure",
                "reason": "reverse_causality" if status == "reverse_causality" else "unresolved_causality",
            })
    if blockers and scores.get("causal_logic", 6) > 3:
        errors.append("causal_logic must be at most 3 when timeline has reverse or unresolved causality")
    if not nonempty(value.get("summary")):
        errors.append("timeline.summary must be non-empty")
    return blockers


def _validate_drift(
    value: Any,
    text: str,
    story_spec: Any,
    architecture: Any,
    errors: list[str],
) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    if not isinstance(value, dict) or set(value) != {"checks", "summary"}:
        errors.append("literary-gates.drift shape is invalid")
        return blockers
    checks = value.get("checks")
    if not isinstance(checks, list):
        errors.append("drift.checks must be an array")
        checks = []
    categories: list[str] = []
    for index, check in enumerate(checks, start=1):
        prefix = f"drift check {index}"
        keys = {
            "category", "source", "source_pointer", "source_value", "draft_evidence",
            "status", "semantic_comparison", "approval",
        }
        if not isinstance(check, dict) or set(check) != keys:
            errors.append(f"{prefix} shape is invalid")
            continue
        category = check.get("category")
        categories.append(category)
        if category not in DRIFT_CATEGORIES:
            errors.append(f"{prefix}.category is invalid")
        source = check.get("source")
        document = story_spec if source == "story_spec" else architecture if source == "architecture" else None
        if document is None:
            errors.append(f"{prefix}.source must be story_spec or architecture")
        else:
            found, source_value = _json_pointer(document, check.get("source_pointer"))
            if not found or source_value != check.get("source_value"):
                errors.append(f"{prefix} source JSON pointer or value is stale")
        evidence = check.get("draft_evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{prefix}.draft_evidence must be non-empty")
        else:
            for item_index, item in enumerate(evidence, start=1):
                _location(item, text, f"{prefix}.draft_evidence {item_index}", errors)
        status = check.get("status")
        if status not in DRIFT_STATUSES:
            errors.append(f"{prefix}.status is invalid")
        if not nonempty(check.get("semantic_comparison")):
            errors.append(f"{prefix}.semantic_comparison must compare meaning, not keywords")
        approval = check.get("approval")
        approval_keys = {"approved", "source", "source_pointer", "source_value"}
        approved = False
        if not isinstance(approval, dict) or set(approval) != approval_keys:
            errors.append(f"{prefix}.approval shape is invalid")
        elif not isinstance(approval.get("approved"), bool):
            errors.append(f"{prefix}.approval.approved must be boolean")
        elif approval["approved"]:
            approved = True
            approval_source = approval.get("source")
            approval_document = story_spec if approval_source == "story_spec" else architecture if approval_source == "architecture" else None
            found, actual = _json_pointer(approval_document, approval.get("source_pointer")) if approval_document is not None else (False, None)
            if not found or actual != approval.get("source_value") or not nonempty(str(actual)):
                errors.append(f"{prefix} approved exception must point to an exact approved source value")
        elif any(approval.get(key) is not None for key in ("source", "source_pointer", "source_value")):
            errors.append(f"{prefix} unapproved drift must not claim an approval source")
        if status == "critical_drift" and not approved:
            blockers.append({
                "id": f"LIT-DRIFT-{category or index}",
                "rule_id": "P2-DRIFT",
                "layer": "structure",
                "reason": "unapproved_critical_drift",
            })
    if categories != list(DRIFT_CATEGORIES):
        errors.append(f"drift.checks must cover categories exactly in order: {list(DRIFT_CATEGORIES)}")
    if not nonempty(value.get("summary")):
        errors.append("drift.summary must be non-empty")
    return blockers


def _validate_alternatives(
    value: Any,
    text: str,
    architecture: Any,
    scores: dict[str, int],
    errors: list[str],
) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    expected_targets = ["promise"] + [
        item.get("id") for item in architecture.get("loops", []) if isinstance(item, dict)
    ]
    if not isinstance(value, dict) or set(value) != {"tests", "summary"}:
        errors.append("literary-gates.alternatives shape is invalid")
        return blockers
    tests = value.get("tests")
    if not isinstance(tests, list):
        errors.append("alternatives.tests must be an array")
        tests = []
    targets: list[str] = []
    for index, item in enumerate(tests, start=1):
        prefix = f"alternative test {index}"
        keys = {
            "target_id", "mechanism", "strongest_alternative", "draft_support",
            "disposition", "affected_dimension", "rationale",
        }
        if not isinstance(item, dict) or set(item) != keys:
            errors.append(f"{prefix} shape is invalid")
            continue
        targets.append(item.get("target_id"))
        if not all(nonempty(item.get(key)) for key in ("target_id", "mechanism", "strongest_alternative", "rationale")):
            errors.append(f"{prefix} text fields must be non-empty")
        support = item.get("draft_support")
        if not isinstance(support, list) or not support:
            errors.append(f"{prefix}.draft_support must contain current-draft evidence")
        else:
            for support_index, location in enumerate(support, start=1):
                _location(location, text, f"{prefix}.draft_support {support_index}", errors)
        disposition = item.get("disposition")
        dimension = item.get("affected_dimension")
        if disposition not in ALTERNATIVE_DISPOSITIONS:
            errors.append(f"{prefix}.disposition is invalid")
        elif disposition == "equally_plausible":
            if dimension not in {"causal_logic", "promise_payoff"}:
                errors.append(f"{prefix}.affected_dimension must cap causal_logic or promise_payoff")
            elif scores.get(dimension, 6) > 3:
                errors.append(f"{dimension} must be at most 3 while an equally plausible alternative remains")
            blockers.append({
                "id": f"LIT-ALT-{item.get('target_id') or index}",
                "rule_id": "P2-ALT",
                "layer": "structure" if dimension == "causal_logic" else "promise",
                "reason": "equally_plausible_alternative",
            })
        elif dimension is not None:
            errors.append(f"{prefix}.affected_dimension must be null when the alternative is excluded or weakened")
    if targets != expected_targets:
        errors.append(f"alternatives.tests must cover exactly {expected_targets} in order")
    if not nonempty(value.get("summary")):
        errors.append("alternatives.summary must be non-empty")
    return blockers


def _validate_bindings(value: Any, claims: list[dict[str, Any]], errors: list[str]) -> None:
    if not isinstance(value, list):
        errors.append("literary-gates.claim_bindings must be an array")
        return
    claim_map = {claim["id"]: claim for claim in claims}
    seen: list[str] = []
    keys = {
        "claim_id", "exact_quote", "quote_exists", "diagnosis_supported",
        "action_applicable", "action_targets_quote", "rationale",
    }
    for index, binding in enumerate(value, start=1):
        prefix = f"claim binding {index}"
        if not isinstance(binding, dict) or set(binding) != keys:
            errors.append(f"{prefix} shape is invalid")
            continue
        claim_id = binding.get("claim_id")
        seen.append(claim_id)
        claim = claim_map.get(claim_id)
        if claim is None:
            errors.append(f"{prefix}.claim_id does not exist")
            continue
        if binding.get("exact_quote") != claim.get("exact_quote"):
            errors.append(f"{prefix}.exact_quote does not match the original claim")
        if binding.get("quote_exists") is not True:
            errors.append(f"{prefix} invalidates the claim because its quote does not exist")
        if binding.get("diagnosis_supported") is not True:
            errors.append(f"{prefix} invalidates the claim because the quote does not support its diagnosis")
        applicable = claim.get("verdict") in {"fails", "opportunity"}
        if binding.get("action_applicable") is not applicable:
            errors.append(f"{prefix}.action_applicable conflicts with the claim verdict")
        if applicable and binding.get("action_targets_quote") is not True:
            errors.append(f"{prefix} invalidates the claim because its action is not bound to the quote")
        if not applicable and binding.get("action_targets_quote") is not None:
            errors.append(f"{prefix}.action_targets_quote must be null for a supports claim")
        if not nonempty(binding.get("rationale")):
            errors.append(f"{prefix}.rationale must be non-empty")
    if seen != list(claim_map):
        errors.append("claim_bindings must cover every content claim exactly once and in report order")


def _validate_opportunities(value: Any, claims: list[dict[str, Any]], errors: list[str]) -> None:
    if not isinstance(value, list):
        errors.append("literary-gates.opportunity_checks must be an array")
        return
    safe = [claim for claim in claims if claim.get("safe_to_attempt") is True]
    safe_map = {claim["id"]: claim for claim in safe}
    seen: list[str] = []
    keys = {
        "claim_id", "actual_action", "expected_gain", "regression_risk",
        "expected_effect", "executable",
    }
    for index, check in enumerate(value, start=1):
        prefix = f"opportunity check {index}"
        if not isinstance(check, dict) or set(check) != keys:
            errors.append(f"{prefix} shape is invalid")
            continue
        claim_id = check.get("claim_id")
        seen.append(claim_id)
        claim = safe_map.get(claim_id)
        if claim is None:
            errors.append(f"{prefix}.claim_id is not a safe opportunity")
            continue
        if check.get("actual_action") != claim.get("minimal_action"):
            errors.append(f"{prefix}.actual_action must preserve the Agent's exact minimal_action")
        if check.get("expected_gain") != claim.get("expected_gain") or check.get("expected_gain") != 1:
            errors.append(f"{prefix}.expected_gain must equal the claim's 4-to-5 gain of 1")
        if check.get("regression_risk") != claim.get("regression_risk"):
            errors.append(f"{prefix}.regression_risk must equal the claim")
        if check.get("executable") is not True:
            errors.append(f"{prefix} is not an executable safe opportunity")
        if not nonempty(check.get("expected_effect")):
            errors.append(f"{prefix}.expected_effect must be non-empty")
    if seen != list(safe_map):
        errors.append("opportunity_checks must cover every safe opportunity exactly once and in report order")


def _validate_cold_reader(
    report: Any,
    name: str,
    directory: Path,
    draft_rel: str,
    draft_path: Path,
) -> dict[str, Any]:
    errors: list[str] = []
    keys = {
        "schema_version", "cold_reader_contract_version", "cold_reader_input_contract_version", "phase", "role", "reviewer",
        "draft", "draft_fingerprint", "input_scope", "review_input", "review_input_fingerprint", "reading_promise", "key_choices",
        "causal_chain", "strongest_alternative", "top_confusions", "issue_scan",
        "lock_recommendation", "summary",
    }
    if not isinstance(report, dict) or set(report) != keys:
        return result(False, [f"{name} must contain exactly {sorted(keys)}"])
    if (
        report.get("schema_version") != SCHEMA_VERSION
        or report.get("cold_reader_contract_version") != COLD_READER_CONTRACT_VERSION
        or report.get("cold_reader_input_contract_version") != COLD_READER_INPUT_CONTRACT_VERSION
        or report.get("phase") != "content"
        or report.get("role") != "cold_reader"
    ):
        errors.append(f"{name} schema, contract, phase, or role is invalid")
    reviewer = _reviewer(report.get("reviewer"), name, errors)
    if report.get("draft") != draft_rel or report.get("draft_fingerprint") != content_hash(draft_path):
        errors.append(f"{name} targets a stale draft snapshot")
    if report.get("input_scope") != ["draft"]:
        errors.append(f"{name}.input_scope must equal ['draft']; cold readers may not read planning or old reports")
    suffix = name.removeprefix("cold-reader-").removesuffix(".json")
    review_role = f"cold_reader_{suffix}"
    input_name = cold_reader_input_name(review_role)
    if report.get("review_input") != input_name:
        errors.append(f"{name}.review_input must reference its published task contract")
    input_path = directory / input_name
    if not input_path.is_file():
        errors.append(f"{name} is missing immutable review input contract")
        input_contract: dict[str, Any] = {}
    else:
        input_contract = read_json(input_path)
        expected_contract = cold_reader_input_contract({"current_draft": draft_rel}, review_role, draft_path)
        if input_contract != expected_contract:
            errors.append(f"{name}.review_input does not match the public contract for this draft and role")
        if report.get("review_input_fingerprint") != value_hash(input_contract):
            errors.append(f"{name}.review_input_fingerprint is stale")
    text = draft_path.read_text(encoding="utf-8")

    promise = report.get("reading_promise")
    if not isinstance(promise, dict) or set(promise) != {"statement", "evidence"} or not nonempty(promise.get("statement")):
        errors.append(f"{name}.reading_promise shape is invalid")
    else:
        evidence = promise.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{name}.reading_promise.evidence must be non-empty")
        else:
            for index, item in enumerate(evidence, start=1):
                _location(item, text, f"{name}.reading_promise.evidence {index}", errors)

    choices = report.get("key_choices")
    if not isinstance(choices, list) or not choices:
        errors.append(f"{name}.key_choices must be non-empty")
    else:
        for index, item in enumerate(choices, start=1):
            if not isinstance(item, dict) or set(item) != {"choice", "location", "consequence"}:
                errors.append(f"{name}.key_choices {index} shape is invalid")
                continue
            if not nonempty(item.get("choice")) or not nonempty(item.get("consequence")):
                errors.append(f"{name}.key_choices {index} text must be non-empty")
            _location(item.get("location"), text, f"{name}.key_choices {index}.location", errors)

    chain = report.get("causal_chain")
    if not isinstance(chain, list) or not chain:
        errors.append(f"{name}.causal_chain must be non-empty")
    else:
        for index, item in enumerate(chain, start=1):
            if not isinstance(item, dict) or set(item) != {"cause", "effect", "link"}:
                errors.append(f"{name}.causal_chain {index} shape is invalid")
                continue
            _location(item.get("cause"), text, f"{name}.causal_chain {index}.cause", errors)
            _location(item.get("effect"), text, f"{name}.causal_chain {index}.effect", errors)
            if not nonempty(item.get("link")):
                errors.append(f"{name}.causal_chain {index}.link must be non-empty")

    alternative = report.get("strongest_alternative")
    alt_keys = {"explanation", "evidence", "disposition", "rationale"}
    if not isinstance(alternative, dict) or set(alternative) != alt_keys:
        errors.append(f"{name}.strongest_alternative shape is invalid")
    else:
        if not nonempty(alternative.get("explanation")) or not nonempty(alternative.get("rationale")):
            errors.append(f"{name}.strongest_alternative text must be non-empty")
        if alternative.get("disposition") not in ALTERNATIVE_DISPOSITIONS:
            errors.append(f"{name}.strongest_alternative.disposition is invalid")
        evidence = alternative.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{name}.strongest_alternative.evidence must be non-empty")
        else:
            for index, item in enumerate(evidence, start=1):
                _location(item, text, f"{name}.strongest_alternative.evidence {index}", errors)

    confusions = report.get("top_confusions")
    blocking_ids: list[str] = []
    confusion_ids: list[str] = []
    reserved_confusions = input_contract.get("reserved_confusions", []) if isinstance(input_contract, dict) else []
    reserved_ids = [item.get("id") for item in reserved_confusions if isinstance(item, dict)]
    if not isinstance(confusions, list) or len(confusions) != 3:
        errors.append(f"{name}.top_confusions must contain exactly three ranked first-read observations")
        confusions = []
    for index, item in enumerate(confusions, start=1):
        prefix = f"{name}.top_confusions {index}"
        keys = {"id", "rank", "kind", "location", "description", "blocking"}
        if not isinstance(item, dict) or set(item) != keys:
            errors.append(f"{prefix} shape is invalid")
            continue
        confusion_ids.append(item.get("id"))
        if not nonempty(item.get("id")) or not nonempty(item.get("description")):
            errors.append(f"{prefix} id and description must be non-empty")
        if item.get("id") != (reserved_ids[index - 1] if index <= len(reserved_ids) else None):
            errors.append(f"{prefix}.id must use the prefilled task-contract ID")
        if item.get("rank") != index:
            errors.append(f"{prefix}.rank must equal {index}")
        if item.get("kind") not in CONFUSION_KINDS:
            errors.append(f"{prefix}.kind is invalid")
        _location(item.get("location"), text, f"{prefix}.location", errors)
        if not isinstance(item.get("blocking"), bool):
            errors.append(f"{prefix}.blocking must be boolean")
        if item.get("kind") in {"causal_break", "requires_reread"} and item.get("blocking") is not True:
            errors.append(f"{prefix} explicit causal break or reread must be blocking")
        if item.get("blocking") is True:
            blocking_ids.append(item.get("id"))
    if len(confusion_ids) != len(set(confusion_ids)) or any(not nonempty(item) for item in confusion_ids):
        errors.append(f"{name} confusion ids must be unique non-empty strings")

    scan = report.get("issue_scan")
    if not isinstance(scan, dict) or set(scan) != {"numbers", "space", "objects", "dialogue"}:
        errors.append(f"{name}.issue_scan shape is invalid")
    else:
        referenced: list[str] = []
        by_id = {item.get("id"): item for item in confusions if isinstance(item, dict)}
        for category, ids in scan.items():
            rules = input_contract.get("issue_scan_categories", {}) if isinstance(input_contract, dict) else {}
            allowed_kinds = rules.get(category, []) if isinstance(rules, dict) else []
            if not isinstance(ids, list) or any(item not in reserved_ids for item in ids):
                errors.append(f"{name}.issue_scan.{category} must reference confusion ids")
            elif any(by_id[item].get("kind") not in allowed_kinds for item in ids if item in by_id):
                errors.append(f"{name}.issue_scan.{category} must follow the published category rules")
            else:
                referenced.extend(ids)
        if len(referenced) != len(set(referenced)):
            errors.append(f"{name}.issue_scan must not duplicate a confusion across categories")
    recommendation = report.get("lock_recommendation")
    if recommendation not in {"pass", "block"}:
        errors.append(f"{name}.lock_recommendation is invalid")
    elif (recommendation == "block") != bool(blocking_ids):
        errors.append(f"{name}.lock_recommendation must be derived from blocking confusions")
    if not nonempty(report.get("summary")):
        errors.append(f"{name}.summary must be non-empty")
    return result(
        not errors,
        errors,
        reviewer=reviewer,
        blocking_ids=blocking_ids,
        recommendation=recommendation,
    )


def _validate_provenance(
    reviewers: list[dict[str, str]],
    content_reviewers: list[dict[str, str]],
    execution_mode: str,
    forbidden: set[tuple[str, str]],
    errors: list[str],
) -> None:
    all_reviewers = [*content_reviewers, *reviewers]
    runs = [item.get("run_id") for item in all_reviewers]
    if len(runs) != len(set(runs)):
        errors.append("literary auditor, cold readers, and content roles must use distinct run_ids")
    if any(item.get("run_id") in {run for _, run in forbidden} for item in reviewers):
        errors.append("literary auditor and cold readers must use run_ids unseen in author or history provenance")
    if execution_mode == "multi_agent":
        instances = [item.get("instance_id") for item in all_reviewers]
        if len(instances) != len(set(instances)):
            errors.append("multi_agent literary audit and cold reads need entirely distinct instances")
        if any(item.get("instance_id") in {instance for instance, _ in forbidden} for item in reviewers):
            errors.append("multi_agent literary auditor and cold readers must use instances unseen in author or history provenance")
        if any(item.get("independence") != "host_verified" for item in reviewers):
            errors.append("multi_agent literary auditor and cold readers require host_verified provenance")
    elif any(item.get("independence") != "self_declared" for item in reviewers):
        errors.append("single_agent_fallback literary audit and cold reads require self_declared provenance")


def validate_literary_bundle(
    directory: Path,
    draft_rel: str,
    draft_path: Path,
    scores: dict[str, int],
    claims: list[dict[str, Any]],
    content_reviewers: list[dict[str, str]],
    execution_mode: str,
    forbidden_provenance: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    blockers: list[dict[str, Any]] = []
    sop_check = validate_sop_contracts()
    errors.extend(sop_check["errors"])
    project = draft_path.parent.parent
    story_spec_path = project / "story_spec.json"
    architecture_path = project / "architecture.json"
    if not story_spec_path.is_file() or not architecture_path.is_file():
        return result(False, ["literary gates require current StorySpec and Architecture snapshots"])
    story_spec = read_json(story_spec_path)
    architecture = read_json(architecture_path)
    text = draft_path.read_text(encoding="utf-8")

    path = directory / "literary-gates.json"
    if not path.is_file():
        return result(False, ["content review is missing literary-gates.json"])
    report = read_json(path)
    keys = {
        "schema_version", "literary_gate_contract_version", "phase", "role", "reviewer",
        "draft", "draft_fingerprint", "story_spec", "story_spec_fingerprint",
        "architecture", "architecture_fingerprint", "input_scope", "timeline", "drift",
        "alternatives", "claim_bindings", "opportunity_checks", "summary",
    }
    if not isinstance(report, dict) or set(report) != keys:
        return result(False, [f"literary-gates.json must contain exactly {sorted(keys)}"])
    if (
        report.get("schema_version") != SCHEMA_VERSION
        or report.get("literary_gate_contract_version") != LITERARY_GATE_CONTRACT_VERSION
        or report.get("phase") != "content"
        or report.get("role") != "literary_auditor"
    ):
        errors.append("literary-gates schema, contract, phase, or role is invalid")
    auditor = _reviewer(report.get("reviewer"), "literary-gates", errors)
    if report.get("draft") != draft_rel or report.get("draft_fingerprint") != content_hash(draft_path):
        errors.append("literary-gates targets a stale draft snapshot")
    if report.get("story_spec") != "story_spec.json" or report.get("story_spec_fingerprint") != value_hash(story_spec):
        errors.append("literary-gates targets a stale StorySpec snapshot")
    if report.get("architecture") != "architecture.json" or report.get("architecture_fingerprint") != value_hash(architecture):
        errors.append("literary-gates targets a stale Architecture snapshot")
    if report.get("input_scope") != ["draft", "story_spec", "architecture", "content_role_reports"]:
        errors.append("literary-gates.input_scope is invalid")

    blockers.extend(_validate_timeline(report.get("timeline"), text, scores, errors))
    blockers.extend(_validate_drift(report.get("drift"), text, story_spec, architecture, errors))
    blockers.extend(_validate_alternatives(report.get("alternatives"), text, architecture, scores, errors))
    _validate_bindings(report.get("claim_bindings"), claims, errors)
    _validate_opportunities(report.get("opportunity_checks"), claims, errors)
    if not nonempty(report.get("summary")):
        errors.append("literary-gates.summary must be non-empty")

    cold_names = sorted(path.name for path in directory.glob("cold-reader-*.json"))
    expected_names = [f"cold-reader-{index}.json" for index in range(1, len(cold_names) + 1)]
    if len(cold_names) not in {2, 3} or cold_names != expected_names:
        errors.append("content review must contain exactly 2-3 contiguous cold-reader-N.json reports")
    cold_results: list[dict[str, Any]] = []
    for name in cold_names:
        check = _validate_cold_reader(read_json(directory / name), name, directory, draft_rel, draft_path)
        cold_results.append(check)
        errors.extend(check["errors"])
        for confusion_id in check.get("blocking_ids", []):
            blockers.append({
                "id": f"LIT-COLD-{name}-{confusion_id}",
                "rule_id": "P2-COLD",
                "layer": "structure",
                "reason": "cold_reader_first_read_blocker",
            })
    literary_reviewers = [auditor] + [check.get("reviewer", {}) for check in cold_results]
    if all(literary_reviewers):
        _validate_provenance(
            literary_reviewers,
            content_reviewers,
            execution_mode,
            forbidden_provenance or set(),
            errors,
        )
    return result(
        not errors,
        errors,
        semantic_source="agent_judgment",
        gate_passed=not blockers and not errors,
        blockers=blockers,
        cold_readers=len(cold_names),
        sop_version=LITERARY_GATE_CONTRACT_VERSION,
        reviewers=literary_reviewers,
    )
